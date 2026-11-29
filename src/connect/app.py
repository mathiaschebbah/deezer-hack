"""Connexion OAuth PKCE des comptes A et B sur localhost:3000. python src/connect/app.py"""
import base64
import hashlib
import json
import logging
import math
import os
import secrets
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from flask import Flask, g, jsonify, redirect, request, send_file
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deezer import accounts

ORIGIN = 'http://localhost:3000'
CALLBACK = ORIGIN + '/callback'
TOKEN_URL = 'https://oauth.deezer.com/token'
PIPE_URL = 'https://pipe.deezer.com/api'
COOKIE = 'crossfade_connect'
SESSION_TTL = 3600
PENDING_TTL = 600
MAX_RESPONSE = 1024 * 1024
MAX_SESSIONS = 100
PUBLIC = Path(__file__).resolve().parent / 'public'
ASSETS = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/styles.css': ('styles.css', 'text/css')}


class UpstreamError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def upstream_transport(url, payload, headers):
    if url not in (TOKEN_URL, PIPE_URL):
        raise UpstreamError()
    req = Request(url, data=json.dumps(payload).encode(), method='POST',
                  headers={'Content-Type': 'application/json', 'Accept': 'application/json', **headers})
    try:
        with build_opener(NoRedirect()).open(req, timeout=20) as response:
            return response.status, response.read(MAX_RESPONSE + 1)
    except Exception:
        raise UpstreamError() from None


def create_app(config=None, *, transport=upstream_transport, now=time.time, env=None):
    settings = os.environ if config is None else config
    client_id = settings.get('DEEZER_CLIENT_ID', '').strip()
    client_id = '' if client_id.startswith('YOUR_') else client_id
    env = Path(env) if env is not None else accounts.ENV
    app = Flask(__name__, static_folder=None)
    app.config['MAX_CONTENT_LENGTH'] = 4096
    sessions, guard, lock = {}, threading.RLock(), threading.RLock()

    def error(name, status):
        return jsonify(error=name), status

    def call(url, payload, headers=None):
        try:
            status, raw = transport(url, payload, headers or {})
            result = json.loads(raw)
            if not 200 <= status < 300 or len(raw) > MAX_RESPONSE or not isinstance(result, dict):
                raise UpstreamError()
            return result
        except Exception:
            raise UpstreamError() from None

    def tokens(data):
        access, refresh, expiry = data.get('access_token'), data.get('refresh_token'), data.get('expires_in')
        if (not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh
                or isinstance(expiry, bool) or not isinstance(expiry, (int, float)) or not math.isfinite(expiry) or expiry <= 0):
            raise UpstreamError()
        expires = now() + expiry
        return access, refresh, min(expires, accounts.jwt_exp(access) or expires)

    def slots():
        values = accounts.read_env(env)
        return {s: {'connected': bool(values.get(accounts.key(s, 'REFRESH_TOKEN'))), 'name': values.get(accounts.key(s, 'NAME'), '')}
                for s in accounts.SLOTS}

    @app.before_request
    def protect():
        if request.host != 'localhost:3000':
            return error('forbidden', 403)
        g.cookie = None
        with guard:
            for sid in [k for k, v in sessions.items() if v['expires'] <= now()]:
                del sessions[sid]
            g.session = sessions.get(request.cookies.get(COOKIE, ''))
        if request.method == 'POST':
            request.get_data()
            csrf = request.headers.get('X-CSRF-Token') or request.form.get('csrf', '')
            if (request.headers.get('Origin') != ORIGIN or g.session is None
                    or not secrets.compare_digest(csrf.encode(), g.session['csrf'].encode())):
                return error('forbidden', 403)

    @app.after_request
    def headers(response):
        response.headers.update({
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY',
            'Referrer-Policy': 'no-referrer' if request.path == '/callback' else 'same-origin',
            'Content-Security-Policy': ("default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                                        "form-action 'self' https://oauth.deezer.com https://account.deezer.com; "
                                        "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")})
        if getattr(g, 'cookie', None):
            response.set_cookie(COOKIE, g.cookie, httponly=True, samesite='Lax', path='/', max_age=SESSION_TTL)
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_exc):
        return error('body_too_large', 413)

    @app.errorhandler(BadRequest)
    def bad_request(_exc):
        return error('invalid_request', 400)

    @app.get('/')
    @app.get('/app.js')
    @app.get('/styles.css')
    def asset():
        name, mimetype = ASSETS[request.path]
        return send_file(PUBLIC / name, mimetype=mimetype)

    @app.get('/api/session')
    def session_info():
        if g.session is None:
            with guard:
                if len(sessions) >= MAX_SESSIONS:
                    return error('session_capacity', 503)
                g.cookie = secrets.token_urlsafe(32)
                g.session = sessions[g.cookie] = {'expires': now() + SESSION_TTL, 'csrf': secrets.token_urlsafe(32), 'pending': None}
        return jsonify(csrf=g.session['csrf'], configured=bool(client_id), slots=slots())

    @app.post('/login')
    def login():
        slot = request.form.get('slot', '')
        if not client_id or slot not in accounts.SLOTS:
            return error('invalid_request', 400)
        verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(32)
        g.session['pending'] = {'state': state, 'verifier': verifier, 'expires': now() + PENDING_TTL, 'slot': slot}
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        return redirect('https://oauth.deezer.com/authorize?' + urlencode({
            'response_type': 'code', 'client_id': client_id, 'redirect_uri': CALLBACK, 'scope': 'all',
            'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'}), code=303)

    @app.get('/callback')
    def callback():
        if g.session is None or any(len(request.args.getlist(k)) != 1 or not request.args[k] for k in ('state', 'code')):
            return error('invalid_callback', 400)
        pending, g.session['pending'] = g.session['pending'], None
        if (not pending or pending['expires'] <= now()
                or not secrets.compare_digest(pending['state'].encode(), request.args['state'].encode())):
            return error('invalid_callback', 400)
        try:
            access, refresh, expires = tokens(call(TOKEN_URL, {
                'grant_type': 'authorization_code', 'client_id': client_id, 'redirect_uri': CALLBACK,
                'code': request.args['code'], 'code_verifier': pending['verifier']}))
        except UpstreamError:
            return error('upstream_failed', 502)
        try:
            me = call(PIPE_URL, {'query': '{ me { user { name } } }'}, {'Authorization': 'Bearer ' + access})
            name = str(me['data']['me']['user']['name'])[:80]
        except Exception:
            name = ''
        with lock:
            accounts.save_slot(pending['slot'], name, access, refresh, expires, env)
        return redirect('/', code=303)

    @app.post('/api/slot/<slot>/logout')
    def logout(slot):
        if slot not in accounts.SLOTS:
            return error('invalid_request', 400)
        with lock:
            accounts.save_slot(slot, '', '', '', 0, env)
        return jsonify(slots=slots())

    return app


if __name__ == '__main__':
    for k, v in accounts.read_env().items():
        os.environ.setdefault(k, v)
    logging.getLogger('werkzeug').disabled = True
    create_app().run(host='127.0.0.1', port=3000, debug=False, use_reloader=False, threaded=True, load_dotenv=False)
