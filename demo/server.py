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

DATA, CACHE = ROOT / 'data' / 'profiles.json', ROOT / 'data' / 'demo.json'
A, B = 'synth-lea', 'synth-sami'
app = Flask(__name__, static_folder=None)


def build():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    me_a, me_b = d['profiles'][A]['me'], d['profiles'][B]['me']
    fa, fb = features(me_a, d['audio']), features(me_b, d['audio'])
    common = commun(me_a, me_b, fa, fb, d['concerts'])
    la, ra, ma = insights.qualify(fa)
    lb, rb, mb = insights.qualify(fb)
    text, mw = insights.write(fa, la, fb, lb, common)
    pool = []
    for key, me in (('a', me_a), ('b', me_b)):
        for e in me['playlists']['edges']:
            for t in e['node']['tracks']['edges']:
                n = t['node']
                pool.append({'id': n['id'], 'titre': n['title'], 'artiste': n['contributors']['edges'][0]['node']['name'],
                             'de': key, 'playlist': e['node']['title'], **d['audio'].get(n['id'], {})})
    return {'note': d['_note'], 'a': {'features': fa, 'labels': la, 'rejets': ra}, 'b': {'features': fb, 'labels': lb, 'rejets': rb},
            'commun': common, 'texte': text, 'mix': pool,
            'metriques': {'modele': insights.MODEL, 'qualif_a': ma, 'qualif_b': mb, 'redaction': mw}}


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


@app.get('/')
@app.get('/<path:path>')
def static_files(path='index.html'):
    return send_from_directory(ROOT / 'static', path)


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5050, debug=False)
