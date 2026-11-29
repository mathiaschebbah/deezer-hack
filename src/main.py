"""Application Crossfade : API FastAPI et frontend construit par Vite.

    cd src && ../.venv/bin/uvicorn main:app --reload --port 8000
    gunicorn -k uvicorn.workers.UvicornWorker -w 2 -b 0.0.0.0:8000 main:app
"""
import base64
import binascii
import hmac
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from routes import router

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s %(message)s')
PASSWORD = os.environ.get('APP_PASSWORD', '')
FRONTEND = Path(os.environ.get('FRONTEND_DIST') or Path(__file__).resolve().parents[1] / 'frontend' / 'dist')

app = FastAPI(title='Crossfade', docs_url=None, redoc_url=None)


@app.middleware('http')
async def gate(request: Request, call_next):
    if not PASSWORD or request.url.path == '/health':
        return await call_next(request)
    scheme, _, token = request.headers.get('authorization', '').partition(' ')
    try:
        password = base64.b64decode(token).decode().partition(':')[2] if scheme.lower() == 'basic' else ''
    except (binascii.Error, UnicodeDecodeError):
        password = ''
    if hmac.compare_digest(password.encode(), PASSWORD.encode()):
        return await call_next(request)
    return PlainTextResponse('Mot de passe requis.', 401, {'WWW-Authenticate': 'Basic realm="Crossfade", charset="UTF-8"'})


@app.get('/health', response_class=PlainTextResponse)
def health():
    return 'ok'


app.include_router(router)
if FRONTEND.is_dir():
    app.mount('/', StaticFiles(directory=FRONTEND, html=True), name='frontend')
