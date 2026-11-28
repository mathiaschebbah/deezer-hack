"""Backend de la démo : profils synthétiques -> features -> LLM -> JSON pour la maquette. python demo/server.py"""
import json
import sys
import urllib.request
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_from_directory

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
from features import commun, features  # noqa: E402
import insights  # noqa: E402
from explore import explore  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402

DATA, CACHE = ROOT / 'data' / 'profiles.json', ROOT / 'data' / 'demo.json'
A, B = 'synth-lea', 'synth-sami'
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
    d = json.loads(DATA.read_text(encoding='utf-8'))
    me_a, me_b = d['profiles'][A]['me'], d['profiles'][B]['me']
    fa, fb = features(me_a, d['audio']), features(me_b, d['audio'])
    common = commun(me_a, me_b, fa, fb, d['concerts'])
    with ThreadPoolExecutor(2) as ex:  # l'exploration (gros appel) et les infos du profil tournent en parallèle
        fut_x = ex.submit(explore, me_a, me_b, d['audio'], d['concerts'])
        fut_q = ex.submit(insights.qualify, fb)
        (x, mx), (lb, rb, mb) = fut_x.result(), fut_q.result()
    text = {'cards_b': [{'titre': i['titre'], 'texte': i['card'], 'type': i['type'],
                         'base': [proof_label(d, p) for p in i['preuves'][:3]]}
                        for i in x['insights'][:4]],
            'icebreakers': [{'question': i['question'], 'situation': i['type']} for i in x['insights']],
            'cta': x['cta']}
    pool = []
    for key, me in (('a', me_a), ('b', me_b)):
        for e in me['playlists']['edges']:
            for t in e['node']['tracks']['edges']:
                n = t['node']
                pool.append({'id': n['id'], 'titre': n['title'], 'artiste': n['contributors']['edges'][0]['node']['name'],
                             'de': key, 'playlist': e['node']['title'], **d['audio'].get(n['id'], {})})
    return {'note': d['_note'], 'a': {'features': fa}, 'b': {'features': fb, 'labels': lb, 'rejets': rb},
            'commun': common, 'texte': text, 'mix': pool, 'exploration': x,
            'metriques': {'modele': insights.MODEL, 'exploration': mx, 'infos_profil': mb}}


STAT_WORDS = {'NIGHT': 'écoute la nuit', 'MORNING': 'écoute le matin', 'AFTERNOON': "écoute l'après-midi",
              'EVENING': 'écoute le soir', 'moods_pct': 'humeurs', 'periodes_pct': "moments d'écoute",
              'genres_minutes': 'genres', 'decouvertes': 'découvertes', 'fandom': 'fandom'}


def proof_label(d, p):
    if p['kind'] == 'titre':
        return f"titre « {title_of(d, p['ref'])} »"
    if p['kind'] == 'stat':  # clé brute type stats.periodes_pct.NIGHT -> mot lisible
        last = p['ref'].split('.')[-1]
        return f"stat « {STAT_WORDS.get(last, last.replace('_', ' ').lower())} »"
    return f"{p['kind']} « {p['ref']} »"


def title_of(d, track_id):
    for p in d['profiles'].values():
        for e in p['me']['playlists']['edges']:
            for t in e['node']['tracks']['edges']:
                if t['node']['id'] == track_id:
                    return t['node']['title']
    return track_id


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
