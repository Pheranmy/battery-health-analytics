import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

# Run every query in sql/queries.sql, or only some:  python src/03_run_sql.py Q7 Q8
text = Path('sql/queries.sql').read_text(encoding='utf-8')
blocks = [b for b in re.split(r'(?m)^(?=-- Q\d)', text) if b.strip()]
wanted = {a.upper() for a in sys.argv[1:]}

with sqlite3.connect('data/battery.db') as con:
    # Re-create the views first, so changes to views.sql apply without rebuilding the data
    con.executescript(Path('sql/views.sql').read_text(encoding='utf-8'))
    for block in blocks:
        title = block.strip().splitlines()[0]
        match = re.match(r'-- (Q\d+)\.', title)
        if wanted and (not match or match.group(1) not in wanted):
            continue
        print(title)
        print(pd.read_sql_query(block.strip().rstrip(';'), con).to_string(index=False))
        print()
