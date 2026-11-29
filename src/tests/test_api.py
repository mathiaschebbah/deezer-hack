import os
import unittest

os.environ['CROSSFADE_DB_URL'] = 'postgresql+psycopg://nobody@127.0.0.1:1/absente'

from fastapi.testclient import TestClient

from main import app


class SansBase(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_and_snapshot_are_served_without_database(self):
        self.assertEqual(self.client.get('/health').text, 'ok')
        demo = self.client.get('/api/demo')
        self.assertEqual(demo.status_code, 200)
        self.assertEqual(len(demo.json()['texte']['cards_b']), 5)

    def test_unknown_cta_and_bad_preview_are_rejected(self):
        self.assertEqual(self.client.post('/api/cta/99').status_code, 404)
        self.assertEqual(self.client.get('/api/preview/abc').status_code, 400)


if __name__ == '__main__':
    unittest.main()
