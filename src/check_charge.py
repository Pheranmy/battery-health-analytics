import sqlite3
import pandas as pd

with sqlite3.connect('data/battery.db') as con:
    print(pd.read_sql_query(
        'SELECT battery_id, COUNT(*) AS n, MIN(duration_s) AS min_s, '
        'MAX(duration_s) AS max_s, COUNT(DISTINCT duration_s) AS distinct_values '
        'FROM charge_cycles GROUP BY battery_id', con))
    print(pd.read_sql_query(
        'SELECT battery_id, duration_s, COUNT(*) AS n FROM charge_cycles '
        'GROUP BY battery_id, duration_s ORDER BY n DESC LIMIT 12', con))
    