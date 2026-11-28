"""Accès à la base du dump Pipe : Postgres (conteneur Docker echo-pg, port 54329, local seulement).

Les scripts écrivent leur SQL au format SQLite (?, INSERT OR REPLACE, json_extract, instr, group_concat, sum d'une
condition) : ce module le traduit pour Postgres. Plusieurs processus et threads peuvent écrire en même temps, sans verrou.

    docker run -d --name echo-pg -p 127.0.0.1:54329:5432 -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=deezer \\
        -v echo-pg-data:/var/lib/postgresql/data postgres:16-alpine
"""
import os
import re
import threading

import psycopg

URL = os.environ.get('ECHO_DB_URL', 'postgresql://postgres@127.0.0.1:54329/deezer')
PK = {'relations': ['account', 'relation', 'parent_id', 'child_type', 'child_id', 'position'],
      'endpoint_status': ['account', 'endpoint', 'variant'], 'simple_album': ['id'], 'entities': ['type', 'id'],
      'schema_index': ['kind', 'parent', 'name'], 'raw': ['call_id'], 'lyrics': ['track_id']}


def _json_path(p):
    """'$.album."$ref"[1]' -> '{album,$ref,1}'"""
    p = p[2:] if p.startswith('$.') else p.lstrip('$')
    return '{' + ','.join(a or b or c for a, b, c in re.findall(r'"([^"]+)"|\[(\d+)\]|([^.\[\]"]+)', p)) + '}'


class Cursor:
    def __init__(self, cur, lastrowid=None):
        self.cur, self.lastrowid = cur, lastrowid

    def fetchone(self):
        return self.cur.fetchone() if self.cur.description else None

    def fetchall(self):
        return self.cur.fetchall() if self.cur.description else []

    def __iter__(self):
        return iter(self.fetchall())


class Connection:
    def __init__(self, url=URL):
        self.pg = psycopg.connect(url, autocommit=True)
        self.lock = threading.RLock()
        self.cols = {}

    def columns(self, table):
        if table not in self.cols:
            self.cols[table] = [r[0] for r in self.pg.execute(
                'SELECT column_name FROM information_schema.columns WHERE table_name=%s ORDER BY ordinal_position', (table,)).fetchall()]
        return self.cols[table]

    def translate(self, sql):
        s = re.sub(r"json_extract\(\s*([\w.]+)\s*,\s*'([^']+)'\s*\)", lambda m: f"({m.group(1)}::jsonb #>> '{_json_path(m.group(2))}')", sql)
        s = re.sub(r'\binstr\(', 'strpos(', s)
        s = re.sub(r'group_concat\((DISTINCT\s+)?([^()]+)\)', lambda m: f"string_agg({m.group(1) or ''}({m.group(2)})::text, ',')", s)
        s = re.sub(r'\bsum\(([^()]*?(?:=|<>|!=|>=|<=|>|<)[^()]*?)\)', r'sum((\1)::int)', s)
        s = s.replace("FROM sqlite_master WHERE name=", "FROM information_schema.tables WHERE table_name=")
        m = re.match(r'\s*INSERT OR REPLACE INTO (\w+)', s)
        if m:
            table, pk = m.group(1), PK[m.group(1)]
            upd = ', '.join(f'{c}=EXCLUDED.{c}' for c in self.columns(table) if c not in pk)
            s = s.replace('INSERT OR REPLACE INTO', 'INSERT INTO', 1) + f" ON CONFLICT ({', '.join(pk)}) DO " + (f'UPDATE SET {upd}' if upd else 'NOTHING')
        return s.replace('%', '%%').replace('?', '%s')

    def execute(self, sql, params=()):
        s = self.translate(sql)
        returning = bool(re.match(r'\s*INSERT INTO calls\b', sql))
        cur = self.pg.cursor()
        cur.execute(s + (' RETURNING id' if returning else ''), tuple(params or ()))
        return Cursor(cur, cur.fetchone()[0] if returning else None)

    def executemany(self, sql, seq):
        rows = [tuple(r) for r in seq]
        if rows:
            self.pg.cursor().executemany(self.translate(sql), rows)
        return Cursor(self.pg.cursor())

    def executescript(self, script):
        for stmt in script.split(';'):
            st = stmt.strip()
            if not st or st.upper().startswith('PRAGMA'):
                continue
            st = re.sub(r'\bid INTEGER PRIMARY KEY\b', 'id BIGSERIAL PRIMARY KEY', st)
            self.pg.execute(st)

    def commit(self):
        pass                                  # autocommit : chaque instruction est validée tout de suite

    def close(self):
        self.pg.close()


def connect(url=URL):
    return Connection(url)
