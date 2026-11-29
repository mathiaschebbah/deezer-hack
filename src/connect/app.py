"""Connexion OAuth PKCE des comptes A et B sur localhost:3000.

    cd src && ../.venv/bin/uvicorn connect.app:app --port 3000
"""
import base64
import hashlib
import json
import math
import os
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request as UrlRequest, build_opener

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from deezer import accounts

ORIGIN = 'http://localhost:3000'
CALLBACK = ORIGIN + '/callback'
TOKEN_URL = 'https://oauth.deezer.com/token'
PIPE_URL = 'https://pipe.deezer.com/api'
COOKIE = 'crossfade_connect'
SESSION_TTL = 3600
PENDING_TTL = 600
MAX_RESPONSE = 1024 * 1024
MAX_BODY = 4096
MAX_SESSIONS = 100
PUBLIC = Path(__file__).resolve().parent / 'public'
ASSETS = {'/': 'index.html', '/app.js': 'app.js', '/styles.css': 'styles.css'}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
       "form-action 'self' https://oauth.deezer.com https://account.deezer.com; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")


class UpstreamError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def upstream_transport(url, payload, headers):
    if url not in (TOKEN_URL, PIPE_URL):
        raise UpstreamError()
    req = UrlRequest(url, data=json.dumps(payload).encode(), method='POST',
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
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    sessions, guard, lock = {}, threading.RLock(), threading.RLock()

    def error(name, status):
        return JSONResponse({'error': name}, status)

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

    def session_of(request):
        with guard:
            for sid in [k for k, v in sessions.items() if v['expires'] <= now()]:
                del sessions[sid]
            return sessions.get(request.cookies.get(COOKIE, ''))

    @app.middleware('http')
    async def protect(request: Request, call_next):
        if request.headers.get('host') != 'localhost:3000':
            return error('forbidden', 403)
        request.state.session, request.state.cookie = session_of(request), None
        if request.method == 'POST':
            body = await request.body()
            if len(body) > MAX_BODY:
                return error('body_too_large', 413)
            csrf = request.headers.get('x-csrf-token', '')
            if not csrf and request.headers.get('content-type', '').startswith('application/x-www-form-urlencoded'):
                csrf = (await request.form()).get('csrf', '')
            session = request.state.session
            if (request.headers.get('origin') != ORIGIN or session is None
                    or not secrets.compare_digest(str(csrf).encode(), session['csrf'].encode())):
                return error('forbidden', 403)
        response = await call_next(request)
        response.headers.update({
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Content-Security-Policy': CSP,
            'Referrer-Policy': 'no-referrer' if request.url.path == '/callback' else 'same-origin'})
        if request.state.cookie:
            response.set_cookie(COOKIE, request.state.cookie, httponly=True, samesite='lax', path='/', max_age=SESSION_TTL)
        return response

    @app.get('/')
    @app.get('/app.js')
    @app.get('/styles.css')
    def asset(request: Request):
        return FileResponse(PUBLIC / ASSETS[request.url.path])

    @app.get('/api/session')
    def session_info(request: Request):
        session = request.state.session
        if session is None:
            with guard:
                if len(sessions) >= MAX_SESSIONS:
                    return error('session_capacity', 503)
                request.state.cookie = secrets.token_urlsafe(32)
                session = sessions[request.state.cookie] = {'expires': now() + SESSION_TTL, 'csrf': secrets.token_urlsafe(32), 'pending': None}
        return {'csrf': session['csrf'], 'configured': bool(client_id), 'slots': slots()}

    @app.post('/login')
    def login(request: Request, slot: str = Form('')):
        if not client_id or slot not in accounts.SLOTS:
            return error('invalid_request', 400)
        verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(32)
        request.state.session['pending'] = {'state': state, 'verifier': verifier, 'expires': now() + PENDING_TTL, 'slot': slot}
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        return RedirectResponse('https://oauth.deezer.com/authorize?' + urlencode({
            'response_type': 'code', 'client_id': client_id, 'redirect_uri': CALLBACK, 'scope': 'all',
            'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'}), 303)

    @app.get('/callback')
    def callback(request: Request):
        session, args = request.state.session, request.query_params
        if session is None or any(len(args.getlist(k)) != 1 or not args[k] for k in ('state', 'code')):
            return error('invalid_callback', 400)
        pending, session['pending'] = session['pending'], None
        if (not pending or pending['expires'] <= now()
                or not secrets.compare_digest(pending['state'].encode(), args['state'].encode())):
            return error('invalid_callback', 400)
        try:
            access, refresh, expires = tokens(call(TOKEN_URL, {
                'grant_type': 'authorization_code', 'client_id': client_id, 'redirect_uri': CALLBACK,
                'code': args['code'], 'code_verifier': pending['verifier']}))
        except UpstreamError:
            return error('upstream_failed', 502)
        try:
            me = call(PIPE_URL, {'query': '{ me { user { name } } }'}, {'Authorization': 'Bearer ' + access})
            name = str(me['data']['me']['user']['name'])[:80]
        except Exception:
            name = ''
        with lock:
            accounts.save_slot(pending['slot'], name, access, refresh, expires, env)
        return RedirectResponse('/', 303)

    @app.post('/api/slot/{slot}/logout')
    def logout(slot: str):
        if slot not in accounts.SLOTS:
            return error('invalid_request', 400)
        with lock:
            accounts.save_slot(slot, '', '', '', 0, env)
        return {'slots': slots()}

    return app


def _app():
    for k, v in accounts.read_env().items():
        os.environ.setdefault(k, v)
    return create_app()


app = _app()
