import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

Path('figures').mkdir(exist_ok=True)
with sqlite3.connect('data/battery.db') as con:
    dis = pd.read_sql_query('SELECT * FROM discharge_cycles ORDER BY battery_id, cycle_no', con)
    imp = pd.read_sql_query('SELECT * FROM impedance', con)
    summary = pd.read_sql_query('SELECT * FROM battery_summary', con)

# 1. Cross-check: recompute both degradation measures in Python and compare with the SQL view
print('Cross-check of SQL view against pandas/numpy')
for _, row in summary.iterrows():
    g = dis[dis.battery_id == row.battery_id].sort_values('cycle_no')
    last = int(g.cycle_no.max())
    net = (g.soh_pct.iloc[:3].mean() - g.soh_pct.iloc[-3:].mean()) / (last - 3) * 100
    slope = np.polyfit(g.cycle_no, g.soh_pct, 1)[0]
    r2 = np.corrcoef(g.cycle_no, g.soh_pct)[0, 1] ** 2
    assert np.isclose(net, row.net_soh_loss_per_100_cycles, rtol=1e-6), f'net loss differs for {row.battery_id}'
    assert np.isclose(-slope * 100, row.fit_soh_loss_per_100_cycles, rtol=1e-6), f'fitted rate differs for {row.battery_id}'
    assert np.isclose(r2, row.fit_r2, rtol=1e-6), f'R squared differs for {row.battery_id}'
print('  net loss, fitted rate and R squared agree for all cells\n')

# 2. Summary table: two different measures, both in points of SoH per 100 cycles
table = summary[['battery_id', 'n_discharges', 'initial_ah', 'final_soh_pct', 'final_soh_smooth_pct',
                 'net_soh_loss_per_100_cycles', 'fit_soh_loss_per_100_cycles', 'fit_r2',
                 'first_cycle_below_85', 'first_cycle_below_80']].round(3)
print(table.to_string(index=False))
table.to_csv('figures/summary.csv', index=False)
print('\nnet loss    = (mean SoH of the first 3 cycles - mean SoH of the last 3) / cycle span x 100')
print('fitted rate = minus the slope of a straight line through every cycle x 100')
print('Crossings use the 5-cycle average of SoH (soh_smooth_pct).')

# 3. Figures
fig, ax = plt.subplots(figsize=(9, 5))
for b, g in dis.groupby('battery_id'):
    ax.plot(g.cycle_no, g.soh_pct, label=b)
ax.axhline(85, ls=':', c='grey')
ax.axhline(80, ls='--', c='grey')
ax.set_xlabel('Discharge cycle')
ax.set_ylabel('State of Health (%)')
ax.set_title('Capacity fade of three Li-ion cells (NASA PCoE)')
ax.legend()
fig.savefig('figures/soh_curves.png', dpi=150, bbox_inches='tight')
plt.close(fig)

fig, ax = plt.subplots(figsize=(9, 5))
for b, g in dis.groupby('battery_id'):
    ax.plot(g.cycle_no, g.capacity_ah, label=b)
ax.set_xlabel('Discharge cycle')
ax.set_ylabel('Capacity (Ah)')
ax.set_title('Discharge capacity per cycle')
ax.legend()
fig.savefig('figures/capacity_ah.png', dpi=150, bbox_inches='tight')
plt.close(fig)

fig, ax = plt.subplots(figsize=(9, 5))
for b, g in dis.groupby('battery_id'):
    ax.plot(g.cycle_no, g.max_temp_c, label=b)
ax.set_xlabel('Discharge cycle')
ax.set_ylabel('Peak cell temperature in discharge (deg C)')
ax.legend()
fig.savefig('figures/temperature.png', dpi=150, bbox_inches='tight')
plt.close(fig)

m = imp.merge(dis[['battery_id', 'cycle_no', 'soh_pct']],
              left_on=['battery_id', 'after_discharge_no'], right_on=['battery_id', 'cycle_no'])
fig, ax = plt.subplots(figsize=(9, 5))
for b, g in m.groupby('battery_id'):
    ax.scatter(g.re_ohm, g.soh_pct, label=b, s=14)
ax.set_xlabel('Re, electrolyte resistance (ohm)')
ax.set_ylabel('State of Health (%)')
ax.legend()
fig.savefig('figures/re_vs_soh.png', dpi=150, bbox_inches='tight')
plt.close(fig)
print('\nFigures saved in the figures folder.')
