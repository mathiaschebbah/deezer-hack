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
        fut_x = ex.submit(explore, pa, pb, shows)
        fut_q = ex.submit(insights.qualify, fb)
        (x, mx), (lb, rb, mb) = fut_x.result(), fut_q.result()
    text = {'cards_b': [{'titre': i['prompt'], 'texte': i['card'], 'type': i['section'], 'reaction': i['reaction']} for i in x['insights']],
            'icebreakers': [{'question': i['ouverture'], 'situation': i['section']} for i in x['insights']],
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


sys.path.insert(0, str(ROOT.parent / 'starter'))
import accounts  # noqa: E402
DONE = {}   # un call to action déjà exécuté renvoie son résultat : deux clics ne créent pas deux playlists


def act(c):
    """Exécute le call to action au nom de TOI (compte A) avec les mutations Pipe validées sur les vrais comptes."""
    if c['type'] == 'album':
        r = accounts.pipe('a', 'mutation($id: String!) { addAlbumToFavorite(albumId: $id) { favoritedAt } }', {'id': c['album_id']})
        return r, {'url': c['url'], 'etat': 'Ajouté aux favoris'}
    if c['type'] == 'concert':
        r = accounts.pipe('a', 'mutation($id: String!) { subscribeToLiveEventNotification(liveEventId: $id) { status } }',
                          {'id': c['live_event_id']})
        return r, {'url': None, 'etat': 'Alerte concert activée'}
    r = accounts.pipe('a', 'mutation($in: PlaylistCreateMutationInput!) { createPlaylist(input: $in) { playlist { id } } }',
                      {'in': {'title': f"{c['cible']} · Écho", 'description': c['texte'], 'isPrivate': False, 'isCollaborative': True}})
    pid = (((r.get('data') or {}).get('createPlaylist') or {}).get('playlist') or {}).get('id')
    if pid:
        r = accounts.pipe('a', 'mutation($in: PlaylistAddTracksMutationInput!) { addTracksToPlaylist(input: $in) { ... on PlaylistAddTracksOutput { addedTrackIds } ... on PlaylistAddTracksError { isNotAllowed } } }',
                          {'in': {'playlistId': pid, 'trackIds': c['track_ids']}})
    return r, {'url': pid and f'https://www.deezer.com/playlist/{pid}', 'etat': 'Playlist créée sur Deezer'}


@app.post('/api/cta/<int:i>')
def cta(i):
    ctas = json.loads(CACHE.read_text(encoding='utf-8'))['texte']['cta'] if CACHE.is_file() else []
    if not 0 <= i < len(ctas):
        return jsonify(error='call to action inconnu'), 404
    key = json.dumps(ctas[i], sort_keys=True)
    if key not in DONE:
        try:
            res, out = act(ctas[i])
        except (RuntimeError, OSError) as e:   # compte non connecté (aucun jeton Deezer en prod) ou Deezer injoignable
            return jsonify(error=str(e)), 503
        d = res.get('data') or {}
        refused = (d.get('addTracksToPlaylist') or {}).get('isNotAllowed') or (d.get('subscribeToLiveEventNotification') or {}).get('status') is False
        if res.get('errors') or not d or refused:   # Deezer répond status false à un concert déjà commencé
            return jsonify(error=(res.get('errors') or [{}])[0].get('message', 'Deezer a refusé l\'action')), 502
        DONE[key] = out
    return jsonify(DONE[key])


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
