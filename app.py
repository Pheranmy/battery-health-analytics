import sqlite3
from itertools import cycle
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

DB = Path(__file__).parent / 'data' / 'battery.db'
SERIES = {'B0005': '#2563EB', 'B0006': '#9333EA', 'B0007': '#0891B2'}
FALLBACK = cycle(['#DB2777', '#4F46E5', '#0D9488', '#CA8A04'])
STATUS = {'Healthy': '#16A34A', 'Warning': '#D97706', 'Worn out': '#DC2626'}
BAND_ORDER = ['90 to 100%', '80 to 90%', 'Below 80%']
FONT = 'IBM Plex Sans, system-ui, sans-serif'

st.set_page_config(page_title='Battery ageing dashboard', page_icon='\U0001F50B', layout='wide')

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&display=swap');
.stApp, .stApp p, .stApp li, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp button, .stApp input {font-family:'IBM Plex Sans',system-ui,sans-serif;}
.block-container {padding-top:2.4rem; max-width:1180px;}
footer {visibility:hidden;}
h1 {font-weight:600 !important; letter-spacing:-0.02em;}
h2, h3 {font-weight:600 !important; letter-spacing:-0.01em;}
.lede {max-width:70ch; font-size:1.05rem; line-height:1.55; opacity:.9; margin-bottom:1.2rem;}
.bcard {border:1px solid rgba(128,128,128,.3); border-radius:10px; padding:16px 18px 14px;}
.bhead {display:flex; justify-content:space-between; align-items:baseline; margin-bottom:10px;}
.bname {font-weight:600; font-size:1.05rem;}
.bstate {font-weight:600; font-size:.95rem;}
.bgauge {display:flex; align-items:center; margin-bottom:10px;}
.btrack {flex:1; height:30px; border:2px solid rgba(128,128,128,.55); border-radius:6px; padding:3px; box-sizing:border-box;}
.bfill {height:100%; border-radius:3px;}
.bnub {width:5px; height:12px; background:rgba(128,128,128,.55); border-radius:0 3px 3px 0; margin-left:2px;}
.bpct {font-size:2rem; font-weight:600; letter-spacing:-.02em; font-variant-numeric:tabular-nums; line-height:1.1;}
.bsub {font-size:.9rem; font-weight:400; opacity:.7; letter-spacing:0;}
.bfacts {margin-top:10px; font-size:.92rem; line-height:1.55; opacity:.9;}
.finding {border-left:3px solid #2563EB; padding:2px 0 2px 14px; margin:8px 0; max-width:75ch; line-height:1.5;}
.note {max-width:75ch; opacity:.85; font-size:.95rem; line-height:1.5; margin:4px 0 14px;}
</style>
""", unsafe_allow_html=True)


@st.cache_data
def load(db_modified):
    # db_modified is only here so the cache refreshes when the database is rebuilt
    with sqlite3.connect(DB) as con:
        dis = pd.read_sql_query('SELECT * FROM discharge_cycles', con)
        imp = pd.read_sql_query('SELECT * FROM impedance', con)
        summ = pd.read_sql_query('SELECT * FROM battery_summary', con)
        bat = pd.read_sql_query('SELECT * FROM batteries', con)
        chg = pd.read_sql_query('SELECT * FROM charge_cycles', con)
    dis = dis.sort_values(['battery_id', 'cycle_no']).reset_index(drop=True)
    # The 5-cycle average is calculated once, in 01_extract.py, and stored as soh_smooth_pct
    dis['soh_smooth'] = dis['soh_smooth_pct']
    return dis, imp, summ, bat, chg


if not DB.exists():
    st.error('The database was not found. Run python src/01_extract.py first, '
             'then start this page again.')
    st.stop()

try:
    dis, imp, summ, bat, chg_all = load(DB.stat().st_mtime)
except (pd.errors.DatabaseError, KeyError):
    st.error('The database is from an older version of the project. '
             'Run python src/01_extract.py again, then refresh this page.')
    st.stop()
sm = summ.set_index('battery_id')
all_cells = sorted(dis.battery_id.unique())
colours = {b: SERIES.get(b) or next(FALLBACK) for b in all_cells}

# ---------- sidebar ----------
st.sidebar.header('Settings')
cells = st.sidebar.multiselect('Batteries to show', all_cells, default=all_cells)
eol_line = st.sidebar.slider(
    'Worn-out line (health %)', 60, 90, 80,
    help='A battery counts as worn out when its health falls below this level. 80% is a common rule of thumb.')
margin = st.sidebar.slider(
    'Early warning: points above the worn-out line', 1, 15, 5,
    help='The early warning fires this many points before the worn-out line, so there is time to act.')
warn_line = eol_line + margin

if not cells:
    st.warning('Pick at least one battery in the sidebar to see results.')
    st.stop()

d = dis[dis.battery_id.isin(cells)]
n_cells, n_cycles = len(all_cells), int(dis.cycle_no.max())

# ---------- header ----------
st.title('Battery ageing dashboard')
st.markdown(
    f'<div class="lede">NASA charged and emptied {n_cells} lithium-ion batteries up to {n_cycles} times each '
    'and recorded what happened. A battery holds less charge the more it is used, so its health falls. '
    'This page shows how fast each battery wore out, how much warning an early alert would have given, '
    'and what else changed along the way.</div>', unsafe_allow_html=True)

with st.expander('What do these terms mean?'):
    st.markdown(
        '- **Health (State of Health):** the charge the battery holds now, as a percentage of what it held when new. 100% is like new.\n'
        '- **Worn-out line:** the health level where we treat the battery as at the end of its useful life.\n'
        '- **Early warning:** an alert set a few points above the worn-out line.\n'
        '- **Cycle:** one full discharge of the battery in the test.\n'
        '- **Internal resistance (Re and Rct):** how strongly the battery resists current flowing through it. Re is the electrolyte resistance and Rct is the charge-transfer resistance.\n'
        '- **Peak temperature:** the hottest reading during one discharge.')

# ---------- per-battery numbers ----------
summary = {}
for b, g in d.groupby('battery_id'):
    g = g.sort_values('cycle_no')
    warn_c = g.loc[g.soh_smooth < warn_line, 'cycle_no'].min()
    eol_c = g.loc[g.soh_smooth < eol_line, 'cycle_no'].min()
    latest = g.soh_smooth.iloc[-1]
    state = 'Worn out' if latest < eol_line else 'Warning' if latest < warn_line else 'Healthy'
    summary[b] = dict(
        health=latest, state=state,
        warn=None if pd.isna(warn_c) else int(warn_c),
        eol=None if pd.isna(eol_c) else int(eol_c),
        net=float(sm.loc[b, 'net_soh_loss_per_100_cycles']),
        fit=float(sm.loc[b, 'fit_soh_loss_per_100_cycles']))


def gauge_card(name, s):
    colour = STATUS[s['state']]
    width = max(0.0, min(100.0, s['health']))
    warn_txt = f"cycle {s['warn']}" if s['warn'] is not None else 'not reached'
    eol_txt = f"cycle {s['eol']}" if s['eol'] is not None else 'not reached'
    facts = (f'<div>Early warning (below {warn_line}%): <b>{warn_txt}</b></div>'
             f'<div>Worn out (below {eol_line}%): <b>{eol_txt}</b></div>')
    if s['warn'] is not None and s['eol'] is not None:
        facts += f"<div>Notice before worn out: <b>{s['eol'] - s['warn']} cycles</b></div>"
    return (f'<div class="bcard"><div class="bhead"><span class="bname">{name}</span>'
            f'<span class="bstate" style="color:{colour}">{s["state"]}</span></div>'
            f'<div class="bgauge"><div class="btrack"><div class="bfill" '
            f'style="width:{width:.1f}%;background:{colour}"></div></div><div class="bnub"></div></div>'
            f'<div class="bpct">{s["health"]:.1f}%<span class="bsub"> health (last 5 cycles)</span></div>'
            f'<div class="bfacts">{facts}</div></div>')


cols = st.columns(len(summary))
for col, (b, s) in zip(cols, summary.items()):
    col.markdown(gauge_card(b, s), unsafe_allow_html=True)

# ---------- resistance bands (used in findings and in the last tab) ----------
m = imp.merge(dis[['battery_id', 'cycle_no', 'soh_smooth_pct']],
              left_on=['battery_id', 'after_discharge_no'], right_on=['battery_id', 'cycle_no'])
m = m[m.battery_id.isin(cells)].copy()
m['Health band'] = pd.cut(m.soh_smooth_pct, bins=[-np.inf, 80, 90, np.inf],
                          labels=['Below 80%', '80 to 90%', '90 to 100%'], right=False)
bands = (m.groupby(['battery_id', 'Health band'], observed=True)[['re_ohm', 'rct_ohm']]
         .mean().reset_index())
rises = []
for b, g in bands.groupby('battery_id'):
    s = g.set_index('Health band')['re_ohm'].to_dict()
    if '90 to 100%' in s and 'Below 80%' in s:
        rises.append((s['Below 80%'] / s['90 to 100%'] - 1) * 100)

# ---------- findings, computed from the data ----------
findings = []
if len(summary) > 1:
    ordered = sorted(summary.items(), key=lambda kv: kv[1]['net'], reverse=True)
    (fb, fs), (sb, ss) = ordered[0], ordered[-1]
    text = (f"{fb} lost health fastest, with a net loss of {fs['net']:.1f} points per 100 cycles "
            f"(fitted trend {fs['fit']:.1f}). {sb} was slowest, at {ss['net']:.1f} ({ss['fit']:.1f}).")
    spread = bat[bat.battery_id.isin(cells)].cutoff_v_median
    if spread.max() - spread.min() > 0.1:
        text += (' The cells were discharged to different cutoff voltages, so read this as a '
                 'description, not a ranking of cell quality.')
    findings.append(text)
else:
    b, s = next(iter(summary.items()))
    findings.append(f"{b} had a net loss of {s['net']:.1f} points of health per 100 cycles "
                    f"(fitted trend {s['fit']:.1f}).")
notices = {b: s['eol'] - s['warn'] for b, s in summary.items()
           if s['warn'] is not None and s['eol'] is not None}
if notices:
    short = min(notices, key=notices.get)
    findings.append(f'With the early warning at {warn_line}%, the alert came {min(notices.values())} to '
                    f'{max(notices.values())} cycles before the worn-out line. The shortest notice was '
                    f'{short} ({notices[short]} cycles).')
if rises:
    if min(rises) > 0:
        findings.append(f'Internal resistance (Re) was {min(rises):.0f}% to {max(rises):.0f}% higher when '
                        'batteries were worn (below 80% health) than when healthy (90 to 100%).')
    else:
        findings.append('Internal resistance (Re) did not rise consistently between healthy and worn batteries.')
findings.append(f'Peak discharge temperature stayed between {d.max_temp_c.min():.1f} and '
                f'{d.max_temp_c.max():.1f} \u00b0C. That does not show that heat caused the wear.')

st.subheader('What the data shows')
for f in findings:
    st.markdown(f'<div class="finding">{f}</div>', unsafe_allow_html=True)


# ---------- charts ----------
def style(fig, height=400, hover='x unified'):
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=30, b=10), font=dict(family=FONT, size=13),
        paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', hovermode=hover,
        legend=dict(orientation='h', yanchor='bottom', y=1.02, x=0, title_text=''))
    fig.update_xaxes(showgrid=False, linecolor='rgba(128,128,128,.4)')
    fig.update_yaxes(gridcolor='rgba(128,128,128,.2)', zeroline=False)
    return fig


tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ['Health over time', 'Wear rate', 'Temperature', 'Internal resistance', 'Charging behaviour'])

with tab1:
    st.markdown('<div class="note">Each line is one battery. The higher the line, the more capacity it still has. '
                'The diamonds mark the early warning and the crosses mark the worn-out line. '
                'The upward jumps are most likely capacity recovering after rest periods in the test. '
                'Because of them, the warning points use a 5-cycle average.</div>', unsafe_allow_html=True)
    fig = go.Figure()
    for b, g in d.groupby('battery_id'):
        g = g.sort_values('cycle_no')
        fig.add_trace(go.Scatter(x=g.cycle_no, y=g.soh_pct, mode='lines', name=b,
                                 line=dict(color=colours[b], width=2.4),
                                 hovertemplate='%{y:.1f}%'))
        s = summary[b]
        for key, symbol, label, colour in (('warn', 'diamond', 'early warning', STATUS['Warning']),
                                           ('eol', 'x', 'worn out', STATUS['Worn out'])):
            if s[key] is not None:
                y = g.loc[g.cycle_no == s[key], 'soh_smooth'].iloc[0]
                fig.add_trace(go.Scatter(
                    x=[s[key]], y=[y], mode='markers', showlegend=False,
                    marker=dict(symbol=symbol, size=11, color=colour, line=dict(width=1.5, color='white')),
                    hovertemplate=f'{b} {label}, cycle {s[key]}<extra></extra>'))
    fig.add_hrect(y0=0, y1=eol_line, fillcolor='rgba(220,38,38,0.07)', line_width=0)
    fig.add_hline(y=eol_line, line_dash='dash', line_color='rgba(220,38,38,.7)',
                  annotation_text=f'Worn out ({eol_line}%)', annotation_position='bottom right')
    fig.add_hline(y=warn_line, line_dash='dot', line_color='rgba(217,119,6,.8)',
                  annotation_text=f'Early warning ({warn_line}%)', annotation_position='top right')
    fig.update_yaxes(range=[min(50, d.soh_pct.min() - 3), 104], title_text='Health (%)')
    fig.update_xaxes(title_text='Discharge cycle')
    st.plotly_chart(style(fig, 440))

with tab2:
    st.markdown('<div class="note">Two different measures of how fast health fell, both in points of health per 100 cycles. '
                'The <b>solid bar</b> is the net loss: the start of the test compared with the end, ignoring what happened in between. '
                'The <b>hatched bar</b> is the fitted trend: the slope of a straight line through every cycle, which is pulled by '
                'the shape of the curve and by the recovery jumps. They agree when a battery fades steadily and differ when '
                'the fade speeds up or slows down. The end-of-test values include a recovery after a long rest, '
                'so the net loss is probably a little understated.</div>', unsafe_allow_html=True)
    wear = pd.DataFrame(
        [{'Battery': b, 'Measure': 'Net loss', 'Points per 100 cycles': s['net']} for b, s in summary.items()] +
        [{'Battery': b, 'Measure': 'Fitted trend', 'Points per 100 cycles': s['fit']} for b, s in summary.items()])
    fig = px.bar(wear, x='Battery', y='Points per 100 cycles', color='Battery', pattern_shape='Measure',
                 pattern_shape_sequence=['', '/'], color_discrete_map=colours, barmode='group',
                 text=wear['Points per 100 cycles'].round(1))
    fig.update_traces(textposition='outside', cliponaxis=False)
    fig.update_layout(showlegend=False)
    st.plotly_chart(style(fig, 400, hover='closest'))

with tab3:
    st.markdown('<div class="note">The hottest reading during each discharge. Temperature varied within a narrow '
                'band. Read it as context, not as a cause of the wear.</div>', unsafe_allow_html=True)
    fig = px.line(d, x='cycle_no', y='max_temp_c', color='battery_id', color_discrete_map=colours,
                  labels={'cycle_no': 'Discharge cycle', 'max_temp_c': 'Peak temperature (\u00b0C)',
                          'battery_id': ''})
    fig.update_traces(line=dict(width=2.2))
    st.plotly_chart(style(fig, 400))

with tab4:
    st.markdown('<div class="note">Internal resistance, averaged within three health bands. '
                'Taller bars mean the battery resists current more. Compare the bars from left to right: '
                'healthy, partly worn, worn.</div>', unsafe_allow_html=True)
    if bands.empty:
        st.info('No resistance measurements match the selected batteries.')
    else:
        c1, c2 = st.columns(2)
        for col, field, title in ((c1, 're_ohm', 'Re, electrolyte resistance (ohm)'),
                                  (c2, 'rct_ohm', 'Rct, charge-transfer resistance (ohm)')):
            fig = px.bar(bands, x='Health band', y=field, color='battery_id', barmode='group',
                         color_discrete_map=colours, category_orders={'Health band': BAND_ORDER},
                         labels={field: title, 'battery_id': ''})
            col.plotly_chart(style(fig, 380, hover='closest'))

with tab5:
    cc_all = chg_all[chg_all.battery_id.isin(cells)].copy()
    clean = cc_all[cc_all.is_suspect == 0].copy()
    clean['cc_min'] = clean['cc_time_s'] / 60
    clean['duration_min'] = clean['duration_s'] / 60
    has_active = 'charge_active_s' in clean.columns
    if has_active:
        clean['active_min'] = clean['charge_active_s'] / 60

    # Is the logged duration the same for every selected cell at every charge?
    wide = clean.pivot(index='charge_no', columns='battery_id', values='duration_s').dropna()
    same_duration = (len(cells) > 1 and len(wide) > 0
                     and np.allclose(wide.to_numpy(), wide.to_numpy()[:, [0]]))

    def first_last(g, col):
        parts = np.array_split(g.sort_values('charge_no')[col].dropna().to_numpy(), 3)
        return parts[0].mean(), parts[-1].mean()

    st.markdown('<div class="note">Positive current means charging in these files. Each charge holds a constant '
                'current of about 1.5 A until the cell reaches its full voltage, then the current tapers off. '
                'Records flagged as implausible are left out of the charts and listed at the bottom.</div>',
                unsafe_allow_html=True)

    notes = []
    if same_duration:
        notes.append('The logged charge duration is identical for every selected cell at every charge, so it describes '
                     'how the test was run, not how the cells behaved. The charts below use measures taken from each '
                     'cell\'s own voltage and current traces.')
    moves = {b: first_last(g, 'cc_min') for b, g in clean.groupby('battery_id')}
    if moves:
        fell = all(l < f for f, l in moves.values())
        detail = ', '.join(f'{b} {f:.0f} to {l:.0f} min' for b, (f, l) in moves.items())
        text = (f"The time to reach full voltage {'fell' if fell else 'changed'} between the first and last third "
                f'of each cell\'s life: {detail}.')
        if fell:
            text += (' This is consistent with the rising internal resistance on the Internal resistance tab, '
                     'but this data does not prove the link.')
        notes.append(text)
        lvl = clean.groupby('battery_id')['cc_current_a'].median()
        notes.append(f'The constant-current level stayed at about {lvl.min():.2f} to {lvl.max():.2f} A in every cell.')
        below = clean.max_temp_c.max() < d.max_temp_c.min()
        notes.append(f'Peak charge temperature stayed between {clean.max_temp_c.min():.1f} and '
                     f'{clean.max_temp_c.max():.1f} \u00b0C, '
                     f"{'below' if below else 'compared with'} the {d.max_temp_c.min():.0f} to "
                     f'{d.max_temp_c.max():.0f} \u00b0C seen during discharge.')
    n_flag = int(cc_all.is_suspect.sum())
    if n_flag:
        notes.append(f'{n_flag} charge records were flagged as implausible (voltage above 4.3 V or shorter than '
                     '1,000 s) and are excluded from the charts.')
    for t in notes:
        st.markdown(f'<div class="finding">{t}</div>', unsafe_allow_html=True)

    def cell_line(df, y, ylabel, yrange=None):
        fig = px.line(df, x='charge_no', y=y, color='battery_id', color_discrete_map=colours,
                      labels={'charge_no': 'Charge number', y: ylabel, 'battery_id': ''})
        fig.update_traces(line=dict(width=2))
        if yrange:
            fig.update_yaxes(range=yrange)
        return style(fig, 340)

    st.markdown('#### Measured from each cell\'s own traces')
    a, b_ = st.columns(2)
    a.markdown('**Time to reach full voltage (min)**')
    a.plotly_chart(cell_line(clean, 'cc_min', 'Minutes'))
    b_.markdown('**Charge delivered (Ah)**')
    b_.plotly_chart(cell_line(clean, 'charged_ah', 'Ah'))
    c_, d_ = st.columns(2)
    c_.markdown('**Peak temperature during charge (\u00b0C)**')
    c_.plotly_chart(cell_line(clean, 'max_temp_c', '\u00b0C'))
    d_.markdown('**Constant-current level (A)**')
    d_.plotly_chart(cell_line(clean, 'cc_current_a', 'Amps', yrange=[0, 2]))

    st.markdown('#### Charge duration')
    e, f_ = st.columns(2)
    e.markdown('**Logged duration (min)**' + (' - identical for every cell' if same_duration else ''))
    fig = go.Figure()
    for k, (b, g) in enumerate(clean.sort_values('charge_no').groupby('battery_id')):
        fig.add_trace(go.Scatter(x=g.charge_no, y=g.duration_min, mode='lines', name=b,
                                 line=dict(color=colours[b], width=[7, 4, 2][k % 3])))
    fig.update_xaxes(title_text='Charge number')
    fig.update_yaxes(title_text='Minutes')
    e.plotly_chart(style(fig, 340))
    if has_active:
        f_.markdown('**Time the charging current stayed above 50 mA (min)**')
        f_.plotly_chart(cell_line(clean, 'active_min', 'Minutes'))
    else:
        f_.info('Run python src/01_extract.py again to add the per-cell charging time.')

    with st.expander('Charge records to investigate'):
        med_ah = clean.charged_ah.median()
        typical_cc = clean.cc_current_a.median()
        odd_cc = clean[(clean.cc_current_a - typical_cc).abs() > 0.25].index
        rec = (cc_all[(cc_all.is_suspect == 1) | (cc_all.charge_no == 1) | cc_all.index.isin(odd_cc)]
               .sort_values(['battery_id', 'charge_no']))

        def reason(r):
            if r.is_suspect == 1:
                return 'Flagged: ' + r.suspect_reason
            if r.charge_no == 1:
                return (f'First record of the test: {r.charged_ah:.2f} Ah delivered against a median of '
                        f'{med_ah:.2f} Ah. Not flagged by the rules.')
            return (f'Constant-current level {r.cc_current_a:.2f} A against a typical {typical_cc:.2f} A. '
                    'Not flagged by the rules.')

        table = pd.DataFrame({
            'Battery': rec.battery_id, 'Charge no': rec.charge_no,
            'Logged duration (s)': rec.duration_s.round(1), 'Max voltage (V)': rec.max_voltage_v.round(2),
            'Time to full voltage (s)': rec.cc_time_s.round(0), 'Charge delivered (Ah)': rec.charged_ah.round(3),
            'Why it is listed': [reason(r) for r in rec.itertuples()]})
        st.dataframe(table, hide_index=True,
                     column_config={'Why it is listed': st.column_config.TextColumn('Why it is listed', width='large')})
        st.markdown('<div class="note">Two rules flag a record as implausible: a voltage above 4.3 V, or a duration '
                    'under 1,000 s. Voltages above 4.3 V cannot come from a single lithium-ion cell, so those records '
                    'are most likely recording errors. That is a likely explanation, not a confirmed one. '
                    'The table also lists the first record and any record whose constant-current level is more than '
                    '0.25 A from the typical level. Those are listed but not excluded. All of these limits are my '
                    'choices, and every record is kept in the database.</div>', unsafe_allow_html=True)

with st.expander('Data notes and limits'):
    ambient = ', '.join(f'{a:g}' for a in sorted(dis.ambient_c.unique()))
    cutoffs = ', '.join(f'{r.battery_id} {r.cutoff_v_median:.2f} V' for r in bat.itertuples())
    st.markdown(
        '- **Source:** NASA Prognostics Center of Excellence Battery Data Set (Saha and Goebel, 2007). '
        'The files used here came from a public copy of that data set.\n'
        f'- **Scope:** {n_cells} cells, all tested at {ambient} \u00b0C ambient. This is small lab data, '
        'so it does not represent a real battery fleet, and the effect of ambient temperature cannot be tested.\n'
        '- **Health:** capacity divided by the average of each cell\'s first three discharges.\n'
        '- **Status, warning cycles and health bands** use a 5-cycle average of health. '
        'The line chart shows the raw values, so cycle numbers can differ slightly from a raw-curve count.\n'
        '- **Logged times:** charge and discharge durations were identical across all cells even though capacities differ, '
        'so they are not used as measures of cell behaviour.\n'
        f'- **Cutoff voltages:** the lowest discharge voltage reached differed by cell ({cutoffs}), '
        'so differences between cells need care.\n'
        '- **Cycling schedule:** the cells were cycled together, so they share rest periods and conditions. '
        'They are not independent repeats.\n'
        '- **Charging:** time to full voltage, charge delivered and the current level are taken from each cell\'s own traces. '
        'The time the current stayed above 50 mA is a descriptive threshold of mine, not a NASA definition.')
