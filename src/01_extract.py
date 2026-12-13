import sqlite3
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.io import loadmat

RAW = Path('data/raw')
DB = Path('data/battery.db')
BATTERIES = ['B0005', 'B0006', 'B0007']

CHARGE_FULL_V = 4.19     # voltage treated as 'full' when splitting a charge into phases
MAX_PLAUSIBLE_V = 4.3    # a single Li-ion cell should not be recorded above this
MIN_PLAUSIBLE_S = 1000   # charge records shorter than this are flagged for investigation
ACTIVE_CHARGE_A = 0.05   # 'still charging' = current above 50 mA (a descriptive threshold, not a NASA definition)

integrate = getattr(np, 'trapezoid', None) or np.trapz


def arr(x):
    return np.atleast_1d(np.asarray(x, dtype=float))


def start_time(c):
    try:
        t = arr(c['time'])
        sec = float(t[5])
        return datetime(int(t[0]), int(t[1]), int(t[2]), int(t[3]), int(t[4]),
                        int(sec), int((sec % 1) * 1e6))
    except Exception:
        return None


dis_rows, chg_rows, imp_rows = [], [], []

for b in BATTERIES:
    mat = loadmat(RAW / f'{b}.mat', simplify_cells=True)
    cycles = mat[b]['cycle']
    n_dis = n_chg = 0
    for step, c in enumerate(cycles, start=1):
        kind, d = c['type'], c['data']
        amb = float(c['ambient_temperature'])
        started = start_time(c)
        if kind == 'discharge':
            n_dis += 1
            t, v = arr(d['Time']), arr(d['Voltage_measured'])
            i, temp = arr(d['Current_measured']), arr(d['Temperature_measured'])
            capacity = float(arr(d['Capacity'])[0])
            coulomb = float(integrate(np.abs(i), t) / 3600)   # Ah counted from the current trace
            dis_rows.append(dict(
                battery_id=b, step=step, cycle_no=n_dis, start_time=started, ambient_c=amb,
                capacity_ah=capacity, coulomb_ah=coulomb, coulomb_ratio=coulomb / capacity,
                duration_s=float(t.max()), min_voltage_v=float(v.min()),
                mean_current_a=float(i.mean()),
                max_temp_c=float(temp.max()), mean_temp_c=float(temp.mean())))
        elif kind == 'charge':
            n_chg += 1
            t, v = arr(d['Time']), arr(d['Voltage_measured'])
            i, temp = arr(d['Current_measured']), arr(d['Temperature_measured'])
            duration, max_v = float(t.max()), float(v.max())
            reached = np.where(v >= CHARGE_FULL_V)[0]
            in_cc = v < CHARGE_FULL_V
            above = np.where(i > ACTIVE_CHARGE_A)[0]
            reasons = []
            if max_v > MAX_PLAUSIBLE_V:
                reasons.append(f'voltage above {MAX_PLAUSIBLE_V} V')
            if duration < MIN_PLAUSIBLE_S:
                reasons.append(f'duration under {MIN_PLAUSIBLE_S} s')
            chg_rows.append(dict(
                battery_id=b, step=step, charge_no=n_chg, start_time=started, ambient_c=amb,
                duration_s=duration, max_voltage_v=max_v,
                mean_current_a=float(i.mean()),
                max_temp_c=float(temp.max()), mean_temp_c=float(temp.mean()),
                cc_time_s=float(t[reached[0]]) if len(reached) else np.nan,
                cc_current_a=float(np.median(i[in_cc])) if in_cc.sum() >= 5 else np.nan,
                end_current_a=float(i[-5:].mean()),
                charge_active_s=float(t[above[-1]]) if len(above) else np.nan,
                charged_ah=float(integrate(np.clip(i, 0, None), t) / 3600),
                is_suspect=int(bool(reasons)), suspect_reason='; '.join(reasons)))
        elif kind == 'impedance':
            imp_rows.append(dict(
                battery_id=b, step=step, start_time=started, after_discharge_no=n_dis,
                re_ohm=float(arr(d['Re']).mean()),
                rct_ohm=float(arr(d['Rct']).mean())))

dis = pd.DataFrame(dis_rows).sort_values(['battery_id', 'cycle_no']).reset_index(drop=True)
chg = pd.DataFrame(chg_rows)
imp = pd.DataFrame(imp_rows)
for df in (dis, chg, imp):
    df['start_time'] = pd.to_datetime(df['start_time'])

# Hours since the previous discharge started: long gaps are rest periods
dis['gap_h'] = dis.groupby('battery_id')['start_time'].diff().dt.total_seconds() / 3600

# SoH: capacity relative to the mean of the cell's first 3 discharges.
# soh_smooth_pct is a trailing 5-cycle mean; every threshold and status in the project uses it.
dis['c0_ah'] = dis.groupby('battery_id')['capacity_ah'].transform(lambda s: s.iloc[:3].mean())
dis['soh_pct'] = 100 * dis['capacity_ah'] / dis['c0_ah']
dis['soh_smooth_pct'] = dis.groupby('battery_id')['soh_pct'].transform(
    lambda s: s.rolling(5, min_periods=1).mean())

bat = dis.groupby('battery_id').agg(
    ambient_c=('ambient_c', 'median'), n_discharges=('cycle_no', 'max'),
    c0_ah=('c0_ah', 'first'), cutoff_v_median=('min_voltage_v', 'median'),
    cutoff_v_min=('min_voltage_v', 'min')).reset_index()
bat['source_file'] = bat['battery_id'] + '.mat'

for df in (dis, chg, imp):
    df['start_time'] = df['start_time'].dt.strftime('%Y-%m-%d %H:%M:%S')

with sqlite3.connect(DB) as con:
    dis.to_sql('discharge_cycles', con, if_exists='replace', index=False)
    chg.to_sql('charge_cycles', con, if_exists='replace', index=False)
    imp.to_sql('impedance', con, if_exists='replace', index=False)
    bat.to_sql('batteries', con, if_exists='replace', index=False)
    con.executescript(
        'CREATE UNIQUE INDEX idx_dis ON discharge_cycles(battery_id, cycle_no);'
        'CREATE UNIQUE INDEX idx_chg ON charge_cycles(battery_id, charge_no);'
        'CREATE INDEX idx_imp ON impedance(battery_id, after_discharge_no);')
    con.executescript(Path('sql/views.sql').read_text(encoding='utf-8'))

# ---- Data checks: read these before moving on ----
print('Discharge cycles per cell')
print(dis.groupby('battery_id').agg(
    cycles=('cycle_no', 'max'), first_ah=('capacity_ah', 'first'),
    last_ah=('capacity_ah', 'last'), ambient=('ambient_c', 'unique')))
print('\ncharge cycles:', chg.groupby('battery_id').size().to_dict())
print('impedance rows:', imp.groupby('battery_id').size().to_dict())
print('\nCapacity check: Ah counted from the current trace divided by the recorded capacity')
print(dis.groupby('battery_id')['coulomb_ratio'].describe()[['min', '50%', 'max']].round(3))
print('\nCharge records flagged for investigation (kept in the database, not deleted)')
flagged = chg[chg.is_suspect == 1][['battery_id', 'charge_no', 'duration_s', 'max_voltage_v', 'suspect_reason']]
print(flagged.to_string(index=False) if len(flagged) else 'none')
print('\nCells (cutoff = lowest discharge voltage reached)')
print(bat.round(3).to_string(index=False))
