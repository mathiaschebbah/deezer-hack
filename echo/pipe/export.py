import json
import os
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import psycopg

import db

OUT = Path(__file__).resolve().parents[1] / 'data' / 'pipe' / 'deezer.sqlite'


def cell(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, bool):
        return int(v)
    return v


def main(out=OUT):
    tmp = Path(str(out) + '.tmp')
    tmp.unlink(missing_ok=True)
    lite = sqlite3.connect(tmp)
    lite.execute('PRAGMA journal_mode=OFF')
    lite.execute('PRAGMA synchronous=OFF')
    pg = psycopg.connect(db.URL)
    tables = [r[0] for r in pg.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY 1")]
    counts = {}
    for t in tables:
        cols = [r[0] for r in pg.execute('SELECT column_name FROM information_schema.columns WHERE table_name=%s ORDER BY ordinal_position', (t,))]
        pk = f", PRIMARY KEY ({', '.join(db.PK[t])})" if t in db.PK else ''
        lite.execute(f'CREATE TABLE "{t}" ({", ".join(chr(34) + c + chr(34) for c in cols)}{pk})')
        insert = f'INSERT OR REPLACE INTO "{t}" VALUES ({",".join("?" * len(cols))})'
        with pg.cursor(name=f'export_{t}') as cur:
            cur.execute(f'SELECT * FROM "{t}"')
            while rows := cur.fetchmany(20000):
                lite.executemany(insert, [tuple(cell(v) for v in r) for r in rows])
        lite.commit()
        counts[t] = lite.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
        print(t, counts[t], flush=True)
    lite.close()
    os.replace(tmp, out)
    return counts


if __name__ == '__main__':
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
