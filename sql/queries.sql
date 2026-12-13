-- Q1. Battery summary: two different measures of how fast health fell (points of SoH per 100 cycles)
SELECT battery_id, n_discharges, ROUND(initial_ah, 3) AS initial_ah, ROUND(final_ah, 3) AS final_ah,
       ROUND(final_soh_pct, 1) AS final_soh_raw, ROUND(final_soh_smooth_pct, 1) AS final_soh_5cycle_avg,
       ROUND(net_soh_loss_per_100_cycles, 2) AS net_loss_per_100,
       ROUND(fit_soh_loss_per_100_cycles, 2) AS fitted_rate_per_100,
       ROUND(fit_r2, 3) AS fit_r2
FROM battery_summary
ORDER BY net_soh_loss_per_100_cycles DESC;

-- Q2. Threshold crossings: raw curve against 5-cycle average, and how often the average came back above the line
WITH c AS (
  SELECT battery_id,
         MIN(CASE WHEN soh_pct < 85 THEN cycle_no END) AS raw_below_85,
         MIN(CASE WHEN soh_smooth_pct < 85 THEN cycle_no END) AS avg_below_85,
         MIN(CASE WHEN soh_pct < 80 THEN cycle_no END) AS raw_below_80,
         MIN(CASE WHEN soh_smooth_pct < 80 THEN cycle_no END) AS avg_below_80
  FROM discharge_cycles
  GROUP BY battery_id
)
SELECT c.battery_id, c.raw_below_85, c.avg_below_85,
       SUM(CASE WHEN d.cycle_no > c.avg_below_85 AND d.soh_smooth_pct >= 85 THEN 1 ELSE 0 END) AS cycles_back_above_85,
       c.raw_below_80, c.avg_below_80,
       SUM(CASE WHEN d.cycle_no > c.avg_below_80 AND d.soh_smooth_pct >= 80 THEN 1 ELSE 0 END) AS cycles_back_above_80
FROM discharge_cycles d
JOIN c ON d.battery_id = c.battery_id
GROUP BY c.battery_id;

-- Q3. Largest capacity increases between consecutive discharges, with the rest gap before each
WITH c AS (
  SELECT battery_id, cycle_no,
         ROUND(gap_h, 1) AS gap_before_h,
         ROUND(capacity_ah - LAG(capacity_ah) OVER (PARTITION BY battery_id ORDER BY cycle_no), 3) AS change_ah
  FROM discharge_cycles
)
SELECT battery_id, cycle_no, gap_before_h, change_ah
FROM c
WHERE change_ah IS NOT NULL
ORDER BY change_ah DESC
LIMIT 12;

-- Q4. Average capacity change between consecutive discharges, by length of the rest gap before the discharge
WITH c AS (
  SELECT gap_h,
         capacity_ah - LAG(capacity_ah) OVER (PARTITION BY battery_id ORDER BY cycle_no) AS change_ah
  FROM discharge_cycles
)
SELECT CASE WHEN gap_h < 6 THEN '1. under 6 h'
            WHEN gap_h < 24 THEN '2. 6 to 24 h'
            ELSE '3. 24 h or more' END AS gap_before_discharge,
       COUNT(*) AS discharges,
       ROUND(AVG(change_ah), 4) AS avg_capacity_change_ah
FROM c
WHERE change_ah IS NOT NULL AND gap_h IS NOT NULL
GROUP BY 1
ORDER BY 1;

-- Q5. Peak discharge temperature by health band (5-cycle average SoH), healthiest band first
SELECT battery_id,
       CASE WHEN soh_smooth_pct >= 90 THEN '90 to 100%'
            WHEN soh_smooth_pct >= 80 THEN '80 to 90%'
            ELSE 'Below 80%' END AS health_band,
       COUNT(*) AS cycles,
       ROUND(AVG(max_temp_c), 2) AS avg_peak_temp_c
FROM discharge_cycles
GROUP BY battery_id, health_band
ORDER BY battery_id, MIN(cycle_no);

-- Q6. Internal resistance by health band (5-cycle average SoH), healthiest band first
SELECT i.battery_id,
       CASE WHEN d.soh_smooth_pct >= 90 THEN '90 to 100%'
            WHEN d.soh_smooth_pct >= 80 THEN '80 to 90%'
            ELSE 'Below 80%' END AS health_band,
       COUNT(*) AS measurements,
       ROUND(AVG(i.re_ohm), 4) AS avg_re_ohm,
       ROUND(AVG(i.rct_ohm), 4) AS avg_rct_ohm
FROM impedance i
JOIN discharge_cycles d
  ON d.battery_id = i.battery_id AND d.cycle_no = i.after_discharge_no
GROUP BY i.battery_id, health_band
ORDER BY i.battery_id, MIN(d.cycle_no);

-- Q7. Charging overview per cell, flagged records excluded. Duration is shown for context only: it was identical across cells.
SELECT c.battery_id,
       (SELECT COUNT(*) FROM charge_cycles x WHERE x.battery_id = c.battery_id) AS records,
       (SELECT SUM(is_suspect) FROM charge_cycles x WHERE x.battery_id = c.battery_id) AS flagged,
       ROUND(AVG(c.duration_s) / 60.0, 1) AS avg_duration_min,
       ROUND(100.0 * SUM(CASE WHEN c.duration_s >= 10700 THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_near_3h,
       ROUND(AVG(c.cc_time_s) / 60.0, 1) AS avg_time_to_full_voltage_min,
       ROUND(AVG(c.cc_current_a), 3) AS avg_cc_current_a,
       ROUND(AVG(c.end_current_a), 3) AS avg_end_current_a,
       ROUND(AVG(c.charged_ah), 3) AS avg_charged_ah,
       ROUND(AVG(c.max_temp_c), 1) AS avg_peak_charge_temp_c
FROM charge_clean c
GROUP BY c.battery_id;

-- Q8. Charging across each cell's life, in three equal stages (flagged records excluded)
SELECT battery_id, life_third,
       COUNT(*) AS records,
       ROUND(AVG(cc_time_s) / 60.0, 1) AS time_to_full_voltage_min,
       ROUND(AVG(cc_current_a), 3) AS cc_current_a,
       ROUND(AVG(end_current_a), 3) AS end_current_a,
       ROUND(AVG(charged_ah), 3) AS charged_ah,
       ROUND(AVG(max_temp_c), 1) AS peak_charge_temp_c
FROM (
  SELECT *, NTILE(3) OVER (PARTITION BY battery_id ORDER BY charge_no) AS life_third
  FROM charge_clean
)
GROUP BY battery_id, life_third
ORDER BY battery_id, life_third;

-- Q9. Charge records to investigate: flagged by a rule, or the voltage never reached the full-charge level
SELECT battery_id, charge_no,
       ROUND(duration_s, 1) AS duration_s,
       ROUND(max_voltage_v, 2) AS max_voltage_v,
       ROUND(cc_time_s, 0) AS time_to_full_voltage_s,
       ROUND(charged_ah, 3) AS charged_ah,
       suspect_reason
FROM charge_cycles
WHERE is_suspect = 1 OR cc_time_s IS NULL
ORDER BY battery_id, charge_no;

-- Q10. The five shortest charge records per cell that were not flagged
WITH r AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY battery_id ORDER BY duration_s) AS rk
  FROM charge_clean
)
SELECT battery_id, charge_no,
       ROUND(duration_s, 0) AS duration_s,
       ROUND(max_voltage_v, 2) AS max_voltage_v,
       ROUND(cc_time_s, 0) AS time_to_full_voltage_s,
       ROUND(charged_ah, 3) AS charged_ah
FROM r
WHERE rk <= 5
ORDER BY battery_id, duration_s;

-- Q11. Time the charging current stayed above 50 mA, across each cell's life (each cell's own measurement)
SELECT battery_id, life_third,
       ROUND(AVG(charge_active_s) / 60.0, 1) AS avg_minutes_above_50ma,
       ROUND(MIN(charge_active_s) / 60.0, 1) AS min_minutes,
       ROUND(MAX(charge_active_s) / 60.0, 1) AS max_minutes
FROM (
  SELECT *, NTILE(3) OVER (PARTITION BY battery_id ORDER BY charge_no) AS life_third
  FROM charge_clean
)
GROUP BY battery_id, life_third
ORDER BY battery_id, life_third;
