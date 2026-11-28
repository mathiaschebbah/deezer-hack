"""Backend de la démo : vrais comptes Deezer (dump Pipe) -> features -> LLM -> JSON pour l'appli. python demo/server.py"""
import json
import sys
import urllib.request
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_from_directory

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
from features import commun, concerts, features, profile  # noqa: E402
import insights  # noqa: E402
from explore import explore  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402

CACHE = ROOT / 'data' / 'demo.json'
app = Flask(__name__, static_folder=None)

# Mot de passe devant le site : APP_PASSWORD vient des secrets Nerdit, jamais du dépôt.
# En prod (Nerdit pose NERDIT_DATA_DIR) le site reste fermé tant qu'il n'est pas défini ; en local, pas de mot de passe sauf si on le définit.
# Auth HTTP Basic et pas de cookie : le proxy hébergé de Nerdit retire les Set-Cookie de l'app (vérifié le 28/11).
# Il transmet Authorization grâce à forward_authorization = true dans nerdit.toml.
import hmac, os  # noqa: E402,E401
PASSWORD, ON_NERDIT = os.environ.get('APP_PASSWORD', ''), bool(os.environ.get('NERDIT_DATA_DIR'))


@app.before_request
def gate():
    if request.path == '/health':  # la sonde de santé Nerdit doit passer sans mot de passe
        return None
    if not PASSWORD:
        return None if not ON_NERDIT else ('Mot de passe pas encore configuré (secret APP_PASSWORD).', 503)
    auth = request.authorization
    if auth and hmac.compare_digest((auth.password or '').encode(), PASSWORD.encode()):
        return None
    return ('Mot de passe requis.', 401, {'WWW-Authenticate': 'Basic realm="Echo", charset="UTF-8"'})


def build():
    pa, pb = profile('a'), profile('b')
    fa, fb = features(pa), features(pb)
    shows = concerts(pa, pb)
    common = commun(pa, pb, fa, fb, shows)
    with ThreadPoolExecutor(2) as ex:  # l'exploration (gros appel) et les infos du profil tournent en parallèle
        fut_x = ex.submit(explore, pa, pb, shows, common)
        fut_q = ex.submit(insights.qualify, fb)
        (x, mx), (lb, rb, mb) = fut_x.result(), fut_q.result()
    text = {'cards_b': [{'titre': i['prompt'], 'texte': i['card'], 'type': i['type'], 'reaction': i['reaction']} for i in x['insights']],
            'icebreakers': [{'question': i['reaction'], 'situation': i['type']} for i in x['insights']],
            'cta': x['cta']}
    pool = []
    for key, p in (('a', pa), ('b', pb)):
        seen = set()
        for pl in p['playlists'][:40]:
            for tid in pl['titres'][:12]:
                t = p['tracks'].get(tid)
                if t and tid not in seen:
                    seen.add(tid)
                    pool.append({'id': tid, 'titre': t['titre'], 'artiste': t['artiste'], 'de': key, 'playlist': pl['titre'],
                                 'lufs': t['volume'], 'tempo_bpm': t['bpm']})
    note = (f"Vrais comptes Deezer : {pa['prenom']} ({len(pa['playlists'])} playlists, {fa['habitudes']['mois_couverts']} mois de stats) "
            f"et {pb['prenom']} ({len(pb['playlists'])} playlists, {fb['habitudes']['mois_couverts']} mois de stats), lus dans le dump Pipe.")
    return {'note': note, 'a': {'features': fa}, 'b': {'features': fb, 'labels': lb, 'rejets': rb},
            'commun': common, 'texte': text, 'mix': pool, 'exploration': x,
            'metriques': {'modele': insights.MODEL, 'exploration': mx, 'infos_profil': mb}}


@app.get('/api/demo')
def demo():
    if request.args.get('refresh') or not CACHE.is_file():
        CACHE.write_text(json.dumps(build(), ensure_ascii=False, indent=1), encoding='utf-8')
    return app.response_class(CACHE.read_text(encoding='utf-8'), mimetype='application/json')


@app.get('/api/preview/<track_id>')
def preview(track_id):
    """Les liens d'extraits expirent : on redemande un lien frais à la Simple API."""
    if not track_id.isdigit():
        return jsonify(error='id invalide'), 400
    with urllib.request.urlopen(f'https://api.deezer.com/track/{track_id}', timeout=10) as r:
        url = json.load(r).get('preview')
    return redirect(url) if url else (jsonify(error='pas d\'extrait'), 404)


@app.get('/health')
def health():
    return 'ok'


@app.get('/version')
def version():
    return 'autodeploy-test-1'  # marqueur pour vérifier que le push sur main redéploie la box


@app.get('/')
@app.get('/<path:path>')
def static_files(path='index.html'):
    return send_from_directory(ROOT / 'static', path)


if __name__ == '__main__':
    import os
    # Nerdit donne PORT et demande d'écouter sur 0.0.0.0 ; en local on garde 127.0.0.1:5050
    app.run(host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', 5050)), debug=False)
