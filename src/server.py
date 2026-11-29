"""Serveur de l'appli Crossfade : la maquette, ses données et les actions Deezer. python server.py"""
import hmac
import json
import os
import urllib.request
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_from_directory

from deezer import actions

ROOT = Path(__file__).parent
CACHE = ROOT / 'data' / 'demo.json'
PASSWORD = os.environ.get('APP_PASSWORD', '')
DONE = {}
app = Flask(__name__, static_folder=None)


@app.before_request
def gate():
    if not PASSWORD or request.path == '/health':
        return None
    auth = request.authorization
    if auth and hmac.compare_digest((auth.password or '').encode(), PASSWORD.encode()):
        return None
    return 'Mot de passe requis.', 401, {'WWW-Authenticate': 'Basic realm="Crossfade", charset="UTF-8"'}


@app.get('/api/demo')
def demo():
    if request.args.get('refresh') or not CACHE.is_file():
        try:
            from build import build
            data = build()
        except Exception as e:
            return jsonify(error=f'régénération impossible : {e}'), 503
        CACHE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    return app.response_class(CACHE.read_text(encoding='utf-8'), mimetype='application/json')


@app.post('/api/cta/<int:i>')
def cta(i):
    data = json.loads(CACHE.read_text(encoding='utf-8')) if CACHE.is_file() else {'texte': {'cta': []}}
    ctas = data['texte']['cta']
    if not 0 <= i < len(ctas):
        return jsonify(error='call to action inconnu'), 404
    key = json.dumps(ctas[i], sort_keys=True)
    if key not in DONE:
        try:
            DONE[key] = actions.run(ctas[i], tuple(data[k]['features'].get('prenom') or k.upper() for k in 'ab'))
        except actions.Refused as e:
            return jsonify(error=str(e)), 502
        except (RuntimeError, OSError) as e:
            return jsonify(error=str(e)), 503
    return jsonify(DONE[key])


@app.get('/api/preview/<track_id>')
def preview(track_id):
    if not track_id.isdigit():
        return jsonify(error='id invalide'), 400
    with urllib.request.urlopen(f'https://api.deezer.com/track/{track_id}', timeout=10) as r:
        url = json.load(r).get('preview')
    return redirect(url) if url else (jsonify(error="pas d'extrait"), 404)


@app.get('/health')
def health():
    return 'ok'


@app.get('/')
@app.get('/<path:path>')
def static_files(path='index.html'):
    return send_from_directory(ROOT / 'static', path)


if __name__ == '__main__':
    app.run(host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', 5050)), debug=False)
