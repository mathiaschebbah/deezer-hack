import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

from connect.app import create_app
from deezer import accounts

ORIGIN = 'http://localhost:3000'


def jwt(exp):
    return 'h.' + base64.urlsafe_b64encode(json.dumps({'exp': exp}).encode()).decode().rstrip('=') + '.s'


class Connect(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.env = Path(self.dir.name) / '.env'
        self.env.write_text('SECRET=private\n')
        self.now, self.calls = 1000.0, []
        self.reply = {'access_token': 'access-1', 'refresh_token': 'refresh-1', 'expires_in': 60}
        environ = mock.patch.dict('os.environ', {}, clear=True)
        environ.start()
        self.addCleanup(environ.stop)
        self.app = create_app({'DEEZER_CLIENT_ID': 'cid'}, transport=self.transport, now=lambda: self.now, env=self.env)
        self.client = self.app.test_client()

    def transport(self, url, payload, headers):
        self.calls.append((url, payload, headers))
        body = {'data': {'me': {'user': {'name': 'mimi'}}}} if url.endswith('/api') else self.reply
        return 200, json.dumps(body).encode()

    def csrf(self):
        return self.client.get('/api/session', base_url=ORIGIN).get_json()['csrf']

    def login(self, slot='a'):
        response = self.client.post('/login', base_url=ORIGIN, data={'csrf': self.csrf(), 'slot': slot}, headers={'Origin': ORIGIN})
        self.assertEqual(response.status_code, 303)
        return parse_qs(urlparse(response.location).query)

    def test_pkce_login_saves_the_slot_without_exposing_tokens(self):
        params = self.login('b')
        self.assertEqual((params['scope'], params['code_challenge_method'], params['redirect_uri']), (['all'], ['S256'], [ORIGIN + '/callback']))
        self.assertEqual(self.client.get('/callback?state=' + params['state'][0] + '&code=c', base_url=ORIGIN).status_code, 303)
        self.assertNotIn('verifier', json.dumps(params))
        self.assertIn('code_verifier', self.calls[0][1])
        session = self.client.get('/api/session', base_url=ORIGIN)
        self.assertEqual(session.get_json()['slots']['b'], {'connected': True, 'name': 'mimi'})
        self.assertNotIn('access-1', session.get_data(as_text=True))
        values = accounts.read_env(self.env)
        self.assertEqual((values['DEEZER_SLOT_B_REFRESH_TOKEN'], values['SECRET']), ('refresh-1', 'private'))
        self.assertEqual(oct(self.env.stat().st_mode & 0o777), '0o600')

    def test_callback_state_is_single_use_bound_to_cookie_and_expires(self):
        state = self.login()['state'][0]
        callback = '/callback?state=' + state + '&code=c'
        self.assertEqual(self.app.test_client().get(callback, base_url=ORIGIN).status_code, 400)
        for query in ('', '?state=' + state, '?state=wrong&code=c', '?state=' + state + '&state=' + state + '&code=c'):
            self.assertEqual(self.client.get('/callback' + query, base_url=ORIGIN).status_code, 400)
        self.assertEqual(self.client.get(callback, base_url=ORIGIN).status_code, 400)
        state = self.login()['state'][0]
        self.now += 601
        self.assertEqual(self.client.get('/callback?state=' + state + '&code=c', base_url=ORIGIN).status_code, 400)
        self.assertEqual(self.calls, [])

    def test_host_origin_and_csrf_are_enforced(self):
        self.assertEqual(self.client.get('/api/session', base_url='http://evil.test:3000').status_code, 403)
        csrf = self.csrf()
        for headers in ({}, {'Origin': ORIGIN}, {'Origin': 'http://evil.test', 'X-CSRF-Token': csrf}, {'Origin': ORIGIN, 'X-CSRF-Token': 'x'}):
            self.assertEqual(self.client.post('/api/slot/a/logout', base_url=ORIGIN, headers=headers).status_code, 403)
        self.assertEqual(self.client.post('/api/slot/a/logout', base_url=ORIGIN, headers={'Origin': ORIGIN, 'X-CSRF-Token': csrf}).status_code, 200)

    def test_logout_clears_the_slot(self):
        params = self.login()
        self.client.get('/callback?state=' + params['state'][0] + '&code=c', base_url=ORIGIN)
        out = self.client.post('/api/slot/a/logout', base_url=ORIGIN, headers={'Origin': ORIGIN, 'X-CSRF-Token': self.csrf()})
        self.assertFalse(out.get_json()['slots']['a']['connected'])

    def test_malformed_token_reply_is_refused(self):
        self.reply = {'access_token': 'a', 'expires_in': 60}
        params = self.login()
        self.assertEqual(self.client.get('/callback?state=' + params['state'][0] + '&code=c', base_url=ORIGIN).status_code, 502)
        self.assertFalse(accounts.read_env(self.env).get('DEEZER_SLOT_A_REFRESH_TOKEN'))

    def test_only_the_page_assets_are_served_with_security_headers(self):
        for path in ('/', '/app.js', '/styles.css'):
            response = self.client.get(path, base_url=ORIGIN)
            self.assertEqual(response.status_code, 200, path)
            self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
            response.close()
        for path in ('/.env', '/app.py', '/public/../app.py'):
            self.assertEqual(self.client.get(path, base_url=ORIGIN).status_code, 404, path)


class Accounts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.env = Path(self.dir.name) / '.env'
        environ = mock.patch.dict('os.environ', {}, clear=True)
        environ.start()
        self.addCleanup(environ.stop)

    def test_expired_token_is_refreshed_and_rewritten(self):
        accounts.write_env({'DEEZER_CLIENT_ID': 'cid', 'SECRET': 'private'}, self.env)
        accounts.save_slot('a', 'mimi', 'old', 'refresh', 900, self.env)
        sent = []
        fake = lambda url, payload, headers=None: sent.append(payload) or {'access_token': 'new', 'expires_in': 3600}
        self.assertEqual(accounts.access_token('a', self.env, now=lambda: 1000, post=fake), 'new')
        self.assertEqual(accounts.access_token('a', self.env, now=lambda: 1000, post=fake), 'new')
        self.assertEqual(sent, [{'grant_type': 'refresh_token', 'client_id': 'cid', 'refresh_token': 'refresh'}])
        self.assertEqual(accounts.read_env(self.env)['SECRET'], 'private')

    def test_jwt_expiry_wins_over_expires_in(self):
        accounts.save_slot('a', 'mimi', jwt(1360), 'r', 4600, self.env)
        calls = []
        fake = lambda url, payload, headers=None: calls.append(1) or {'access_token': jwt(2000), 'expires_in': 3600}
        accounts.access_token('a', self.env, now=lambda: 1340, post=fake)
        self.assertEqual((len(calls), accounts.read_env(self.env)['DEEZER_SLOT_A_TOKEN_EXPIRES_AT']), (1, '2000'))


if __name__ == '__main__':
    unittest.main()
