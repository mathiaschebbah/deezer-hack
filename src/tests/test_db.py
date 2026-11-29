import unittest

from db import Connection


class Translate(unittest.TestCase):
    def setUp(self):
        self.con = Connection.__new__(Connection)
        self.con.cols = {'entities': ['type', 'id', 'data', 'accounts']}

    def test_sqlite_json_and_params_become_postgres(self):
        sql = self.con.translate("SELECT json_extract(data,'$.album.\"$ref\"[1]') FROM entities WHERE id=?")
        self.assertEqual(sql, "SELECT (data::jsonb #>> '{album,$ref,1}') FROM entities WHERE id=%s")

    def test_insert_or_replace_becomes_upsert(self):
        sql = self.con.translate('INSERT OR REPLACE INTO entities VALUES (?,?,?,?)')
        self.assertIn('ON CONFLICT (type, id) DO UPDATE SET data=EXCLUDED.data, accounts=EXCLUDED.accounts', sql)


if __name__ == '__main__':
    unittest.main()
