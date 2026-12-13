-- One definition of each degradation metric, shared by the analysis script and the dashboard.
-- SoH reference = mean of each cell's first 3 discharges, so the mean SoH of cycles 1-3 is 100 by construction.
DROP VIEW IF EXISTS battery_summary;
CREATE VIEW battery_summary AS
WITH n AS (
  SELECT battery_id,
         COUNT(*) AS n_cycles,
         MAX(cycle_no) AS last_cycle,
         SUM(cycle_no) AS sx,
         SUM(soh_pct) AS sy,
         SUM(cycle_no * 1.0 * cycle_no) AS sxx,
         SUM(cycle_no * soh_pct) AS sxy,
         SUM(soh_pct * soh_pct) AS syy
  FROM discharge_cycles
  GROUP BY battery_id
),
fit AS (
  -- Least-squares line through every raw SoH point (SQLite has no regression function,
  -- so the slope and R squared are written out from the sums above)
  SELECT battery_id, n_cycles, last_cycle,
         (n_cycles * sxy - sx * sy) / (n_cycles * sxx - sx * sx) AS slope,
         ((n_cycles * sxy - sx * sy) * (n_cycles * sxy - sx * sy)) /
         ((n_cycles * sxx - sx * sx) * (n_cycles * syy - sy * sy)) AS r2
  FROM n
),
head AS (
  SELECT battery_id, AVG(soh_pct) AS start_soh_mean
  FROM discharge_cycles
  WHERE cycle_no <= 3
  GROUP BY battery_id
),
tail AS (
  SELECT d.battery_id, AVG(d.soh_pct) AS end_soh_mean
  FROM discharge_cycles d
  JOIN n ON d.battery_id = n.battery_id
  WHERE d.cycle_no > n.last_cycle - 3
  GROUP BY d.battery_id
),
final AS (
  SELECT d.battery_id, d.capacity_ah, d.soh_pct, d.soh_smooth_pct
  FROM discharge_cycles d
  JOIN n ON d.battery_id = n.battery_id AND d.cycle_no = n.last_cycle
),
crossing AS (
  SELECT battery_id,
         MIN(CASE WHEN soh_smooth_pct < 85 THEN cycle_no END) AS first_cycle_below_85,
         MIN(CASE WHEN soh_smooth_pct < 80 THEN cycle_no END) AS first_cycle_below_80
  FROM discharge_cycles
  GROUP BY battery_id
)
SELECT b.battery_id,
       b.ambient_c,
       b.cutoff_v_median,
       f.n_cycles AS n_discharges,
       b.c0_ah AS initial_ah,
       fin.capacity_ah AS final_ah,
       fin.soh_pct AS final_soh_pct,
       fin.soh_smooth_pct AS final_soh_smooth_pct,
       -- Net loss: start-of-test mean minus end-of-test mean, over the cycle span between the two window centres
       (h.start_soh_mean - t.end_soh_mean) / (f.last_cycle - 3) * 100 AS net_soh_loss_per_100_cycles,
       -- Fitted rate: minus the slope of the straight line through every cycle
       -f.slope * 100 AS fit_soh_loss_per_100_cycles,
       f.r2 AS fit_r2,
       c.first_cycle_below_85,
       c.first_cycle_below_80
FROM batteries b
JOIN fit f ON b.battery_id = f.battery_id
JOIN head h ON b.battery_id = h.battery_id
JOIN tail t ON b.battery_id = t.battery_id
JOIN final fin ON b.battery_id = fin.battery_id
JOIN crossing c ON b.battery_id = c.battery_id;

-- Charge records that passed the plausibility rules in 01_extract.py (flagged records stay in charge_cycles)
DROP VIEW IF EXISTS charge_clean;
CREATE VIEW charge_clean AS
SELECT * FROM charge_cycles WHERE is_suspect = 0;
