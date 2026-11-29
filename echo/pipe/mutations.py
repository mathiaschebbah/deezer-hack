"""Test des 105 mutations Pipe sur un compte, en le laissant dans l'état où on l'a trouvé.

    cd echo && ../starter/.venv/bin/python -m pipe.mutations a

Stratégies, de la plus réelle à la plus prudente :
- aller-retour : l'action puis son inverse (favori ajouté puis retiré, bannissement puis levée, rappel de concert...),
  sur une cible qui n'était pas déjà dans cet état, avec vérification de l'état après chaque étape ;
- objets à nous : une playlist de test créée, modifiée de toutes les façons possibles, puis supprimée ;
- même valeur : un réglage (contenu explicite, consentement e-mail, palette, Flow, accès rapide...) est réécrit avec sa
  valeur actuelle, ou basculé puis remis ;
- instantané et restauration : l'historique de recherche est sauvegardé, vidé, puis remis dans le même ordre ;
- cible inexistante : l'action est réellement exécutée, mais sur un identifiant qui n'existe pas (groupes, concours...) ;
- sonde de validation : la mutation est envoyée avec une sélection invalide ; le serveur la rejette avant toute
  exécution. Réservée à ce qui contacterait d'autres personnes, engagerait des données personnelles ou ne se défait
  pas : signalement aux équipes Deezer, création de groupe d'écoute.
- file d'écoute : la file actuelle est renvoyée telle quelle avec une version périmée (conflit attendu), puis recopiée
  dans une nouvelle file ; la file active est relue pour vérifier qu'elle n'a pas bougé. Sautée si la file a servi
  dans la dernière demi-heure.
Chaque appel est journalisé dans la table mutation_tests de la base Postgres.
"""
import json
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from pipe import dump as P

MUT = {f['name']: f for f in P.T[P.MUTATION]['fields']}
CALLED = {}
ROWS = []
LOGFILE = None


class _Log:
    """Remplace la base pendant les tests : chaque ligne part dans un fichier JSONL, jamais dans SQLite (verrous)."""
    def execute(self, sql, row):
        ROWS.append(row)
        if LOGFILE:
            with open(LOGFILE, 'a', encoding='utf-8') as f:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')

    def commit(self):
        pass


CON = _Log()


def flush_to_db():
    """Verse le journal dans mutation_tests, en réessayant tant que la base est verrouillée par les dumps."""
    import db
    con = db.connect()
    con.execute('''CREATE TABLE IF NOT EXISTS mutation_tests(account TEXT, mutation TEXT, strategy TEXT, step TEXT, variables TEXT,
        http INT, ok INT, data TEXT, errors TEXT, at TEXT)''')
    for attempt in range(20):
        try:
            con.executemany('INSERT INTO mutation_tests VALUES (?,?,?,?,?,?,?,?,?,?)', ROWS)
            con.commit()
            return len(ROWS)
        except sqlite3.OperationalError:
            time.sleep(15)
    raise RuntimeError('base verrouillée : le journal reste dans ' + str(LOGFILE))
TITLE = 'Écho · test API (supprimée automatiquement)'
FAKE = 'echo-test-identifiant-inexistant'


def record(slot, name, strategy, step, variables, http, res):
    errs = res.get('errors')
    top = (res.get('data') or {}).get(name) if isinstance(res.get('data'), dict) else None
    ok = int(http == 200 and top is not None and not any(not e.get('path') for e in errs or []))
    CON.execute('INSERT INTO mutation_tests VALUES (?,?,?,?,?,?,?,?,?,?)',
                (slot, name, strategy, step, json.dumps(variables, ensure_ascii=False), http, ok,
                 json.dumps(P.redact(res.get('data')), ensure_ascii=False) if res.get('data') is not None else None,
                 json.dumps(errs, ensure_ascii=False) if errs else None, datetime.now(timezone.utc).isoformat()))
    CON.commit()
    CALLED.setdefault(name, []).append((strategy, step, ok, (errs or [{}])[0].get('message')))
    return ok


def verify(slot, name, text, ok):
    CON.execute('INSERT INTO mutation_tests VALUES (?,?,?,?,?,?,?,?,?,?)', (slot, name, 'vérification', text, '{}', 200, int(bool(ok)),
                None, None, datetime.now(timezone.utc).isoformat()))
    CON.commit()
    CALLED.setdefault(name, []).append(('vérification', text, int(bool(ok)), None))


def call(slot, name, args=None, strategy='aller-retour', step='', sel=None):
    """Exécute vraiment la mutation, avec des variables typées d'après le schéma."""
    f = MUT[name]
    b = P.Builder(10, False, 3)
    parts = [f"{a['name']}: {b.var(a['type'], args[a['name']])}" for a in f['args'] if args and a['name'] in args]
    rt = P.base(f['type'])
    scalar = rt['kind'] in ('SCALAR', 'ENUM')
    for attempt in ((sel,) if sel is not None else ((b.sel(rt['name'], 0) if not scalar else ''), '__typename')):
        decl = ', '.join(f'${k}: {v}' for k, v in b.decl.items() if f'${k}' in ' '.join(parts) + attempt)
        q = (f"mutation Test{('(' + decl + ')') if decl else ''} {{ {name}{('(' + ', '.join(parts) + ')') if parts else ''}"
             f"{(' { ' + attempt + ' }') if attempt else ''} }}")
        http, res = P.gql(slot, q, {k: v for k, v in b.vals.items() if f'${k}' in ' '.join(parts) + attempt})
        if not any('complexity' in (e.get('message') or '') for e in res.get('errors') or []):
            break
    record(slot, name, strategy, step, args, http, res)
    return (res.get('data') or {}).get(name), res


def probe(slot, name, why):
    """Sonde de validation : sélection invalide, le serveur rejette le document avant toute exécution."""
    q = f'mutation Sonde {{ {name} {{ __champ_inexistant_echo }} }}'
    http, res = P.gql(slot, q, {})
    rejected = res.get('data') is None and bool(res.get('errors'))
    CON.execute('INSERT INTO mutation_tests VALUES (?,?,?,?,?,?,?,?,?,?)',
                (slot, name, 'sonde de validation', why, '{}', http, int(rejected), None,
                 json.dumps(res.get('errors'), ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
    CON.commit()
    CALLED.setdefault(name, []).append(('sonde de validation', why, int(rejected), (res.get('errors') or [{}])[0].get('message')))


def read(slot, query, variables=None):
    http, res = P.gql(slot, query, variables or {})
    return res.get('data') or {}


def edges(conn):
    return [e['node'] for e in (conn or {}).get('edges') or [] if e.get('node')]


def state(slot):
    """Empreinte du compte : comptes de favoris, playlists, réglages, historique de recherche."""
    d = read(slot, '''query { me { estimatedPlaylistCount explicitLevel isQueueListUpNextEnabled
        settings { isFilterAIContentEnabled } emailTrackingConsent { isAvailable hasConsented } flowTuner { discoveryTuner }
        userFavorites { estimatedTracksCount estimatedAlbumsCount estimatedArtistsCount estimatedPlaylistsCount estimatedPodcastsCount }
        bannedFromRecommendation { __typename }
        rawPodcastEpisodeBookmarks { episodeId }
        quickAccess(context: HOMEPAGE) { pinnedItems(support: [ALBUM, ARTIST, FLOW_CONFIG, LIVESTREAM, PLAYLIST, PODCAST, SMART_TRACKLIST, TRACK]) {
            item { __typename ... on Album { id } ... on Artist { id } ... on Playlist { id } ... on Track { id } ... on Podcast { id }
                   ... on FlowConfig { id } ... on SmartTracklist { id } ... on Livestream { id } } } } }
      theming { palette { accentIdentifier colorMode } } }''')
    return d


def targets(slot):
    """Cibles hors de l'état du compte : titres du top FR, leurs albums et artistes, playlists et podcasts trouvés par recherche."""
    d = read(slot, '''query { charts { country(countryCode: "FR") { tracks(first: 80) { edges { node {
        id isFavorite isBannedFromRecommendation album { id isFavorite tracksCount }
        contributors(first: 1) { edges { node { ... on Artist { id isFavorite isBannedFromRecommendation } } } } } } } } } }''')
    tracks = edges((((d.get('charts') or {}).get('country')) or {}).get('tracks'))
    s = read(slot, '''query { hits: search(query: "top hits") { results { playlists(first: 30) { edges { node {
            id isFavorite estimatedTracksCount blindTestable { trackMode } } } } } }
        pod: search(query: "podcast") { results { podcasts(first: 25) { edges { node { id isFavorite rawEpisodes } } } } }
        radio: search(query: "radio") { results { livestreams(first: 5) { edges { node { id } } } } }
        liveEventsRecommended(latitude: 48.8566, longitude: 2.3522, first: 25) { edges { node { id hasSubscribedToNotification isBookmarked } } } }''')
    albums = {t['album']['id']: t['album'] for t in tracks if t.get('album')}
    artists = {}
    for t in tracks:
        for a in edges(t.get('contributors')):
            if a.get('id'):
                artists[a['id']] = a
    res = lambda key, kind: edges(((s.get(key) or {}).get('results') or {}).get(kind))
    return {
        'tracks': [t for t in tracks if not t['isFavorite'] and not t['isBannedFromRecommendation']],
        'albums': [a for a in albums.values() if not a.get('isFavorite')],
        'artists': [a for a in artists.values() if not a.get('isFavorite') and not a.get('isBannedFromRecommendation')],
        'playlists': [p for p in res('hits', 'playlists') if not p['isFavorite']],
        'podcasts': [p for p in res('pod', 'podcasts') if not p['isFavorite']],
        'livestreams': res('radio', 'livestreams'),
        'events': [e for e in edges(s.get('liveEventsRecommended')) if not e['hasSubscribedToNotification'] and not e.get('isBookmarked')],
    }


def flag(slot, typ, id_, field):
    root = {'Track': 'track(trackId: $id)', 'Album': 'album(albumId: $id)', 'Artist': 'artist(artistId: $id)',
            'Playlist': 'playlist(playlistId: $id)', 'Podcast': 'podcast(podcastId: $id)', 'LiveEvent': 'liveEvent(liveEventId: $id)'}[typ]
    d = read(slot, f'query($id: String!) {{ x: {root} {{ {field} }} }}', {'id': id_})
    return (d.get('x') or {}).get(field)


def round_trip(slot, typ, target, add, remove, field, arg, extra=None):
    """Ajout puis retrait, avec vérification de l'état à chaque étape ; le retrait a lieu même si une étape échoue."""
    before = flag(slot, typ, target, field)
    mid = None
    try:
        call(slot, add, {arg: target}, step=f'{typ} {target} : {field} {before} -> ?')
        mid = flag(slot, typ, target, field)
        if extra:
            extra(target)
    finally:
        call(slot, remove, {arg: target}, step=f'{typ} {target} : {field} {mid} -> ?')
    after = flag(slot, typ, target, field)
    verify(slot, add, f'{field} : {before} -> {mid} -> {after}', after == before and mid != before)
    return before, mid, after


def search_history(slot):
    """Requêtes et résultats retenus de l'historique de recherche, du plus récent au plus ancien."""
    queries, results, after = [], [], None
    while True:
        d = read(slot, '''query($a: String) { me { searchHistory { queries(first: 100, after: $a) {
            edges { node { query } } pageInfo { hasNextPage endCursor } } } } }''', {'a': after})
        conn = (((d.get('me') or {}).get('searchHistory') or {}).get('queries')) or {}
        queries += [n['query'] for n in edges(conn)]
        if not (conn.get('pageInfo') or {}).get('hasNextPage'):
            break
        after = conn['pageInfo']['endCursor']
    after = None
    while True:
        d = read(slot, '''query($a: String) { me { searchHistory { successResults(first: 100, after: $a) {
            edges { node { __typename ... on Album { id } ... on Artist { id } ... on Playlist { id } ... on Track { id }
              ... on Podcast { id } ... on PodcastEpisode { id } ... on Livestream { id } ... on Mix { id } } }
            pageInfo { hasNextPage endCursor } } } } }''', {'a': after})
        conn = (((d.get('me') or {}).get('searchHistory') or {}).get('successResults')) or {}
        results += [(n['__typename'], n['id']) for n in edges(conn)]
        if not (conn.get('pageInfo') or {}).get('hasNextPage'):
            break
        after = conn['pageInfo']['endCursor']
    return queries, results


SUCCESS = {'Album': ('addAlbumInSearchSuccessResult', 'albumId'), 'Artist': ('addArtistInSearchSuccessResult', 'artistId'),
           'Playlist': ('addPlaylistInSearchSuccessResult', 'playlistId'), 'Track': ('addTrackInSearchSuccessResult', 'trackId'),
           'Podcast': ('addPodcastInSearchSuccessResult', 'podcastId'), 'PodcastEpisode': ('addPodcastEpisodeInSearchSuccessResult', 'episodeId'),
           'Livestream': ('addLivestreamInSearchSuccessResult', 'livestreamId'), 'Mix': ('addMixInSearchSuccessResult', 'mixId')}


def guard(slot, label, fn):
    try:
        fn()
    except Exception as e:
        CON.execute('INSERT INTO mutation_tests VALUES (?,?,?,?,?,?,?,?,?,?)', (slot, '(bloc ' + label + ')', 'erreur du script',
                    type(e).__name__, '{}', 0, 0, None, json.dumps([{'message': str(e)[:300]}]), datetime.now(timezone.utc).isoformat()))
        CON.commit()
        print(slot.upper(), 'bloc', label, 'interrompu :', type(e).__name__, e, flush=True)


def test_playlist(slot, tr, al, pl):
    """Playlist de test : création, toutes les modifications possibles, vérification du contenu, suppression."""
    pid = None
    try:
        out, _ = call(slot, 'createPlaylist', {'input': {'title': TITLE, 'description': 'Test automatique, supprimée dans la minute.',
                                                         'isPrivate': True, 'isCollaborative': False}}, strategy='objet à nous')
        pid = ((out or {}).get('playlist') or {}).get('id')
        if pid:
            t4 = [t['id'] for t in tr[2:6]]
            call(slot, 'updatePlaylist', {'input': {'playlistId': pid, 'description': 'Test automatique (modifiée).'}}, strategy='objet à nous')
            call(slot, 'addTracksToPlaylist', {'input': {'playlistId': pid, 'trackIds': t4[:3]}}, strategy='objet à nous')
            call(slot, 'appendTracksToPlaylist', {'input': {'playlistId': pid, 'trackIds': t4[3:]}}, strategy='objet à nous')
            call(slot, 'moveTrackInPlaylist', {'input': {'playlistId': pid, 'trackId': t4[2]}}, strategy='objet à nous')
            call(slot, 'removeTracksFromPlaylist', {'input': {'playlistId': pid, 'trackIds': t4[3:]}}, strategy='objet à nous')
            small_album = min(al, key=lambda a: a.get('tracksCount') or 99)['id']
            call(slot, 'appendAlbumTracksToPlaylist', {'input': {'albumId': small_album, 'playlistId': pid}}, strategy='objet à nous')
            small_pl = min(pl, key=lambda p: p.get('estimatedTracksCount') or 999)['id']
            call(slot, 'appendPlaylistTracksToPlaylist', {'input': {'sourcePlaylistId': small_pl, 'destinationPlaylistId': pid}}, strategy='objet à nous')
            call(slot, 'resetDefaultPlaylistCover', {'input': {'playlistId': pid}}, strategy='objet à nous')
            d = read(slot, 'query($id: String!) { playlist(playlistId: $id) { estimatedTracksCount rawTracks { trackId } } }', {'id': pid})
            inside = {str(r['trackId']) for r in ((d.get('playlist') or {}).get('rawTracks') or [])}
            added, removed = set(t4[:3]), set(t4[3:])
            verify(slot, 'addTracksToPlaylist', f"{len(added & inside)}/3 titres ajoutés présents, {len(inside)} titres au total", added <= inside)
            verify(slot, 'removeTracksFromPlaylist', f"titre retiré absent : {not (removed & inside)}", removed and not (removed & inside))
    finally:
        if pid:
            call(slot, 'deletePlaylist', {'input': {'playlistId': pid}}, strategy='objet à nous', step='suppression')
            gone = read(slot, 'query($id: String!) { me { playlists(first: 1) { edges { node { id } } } } playlist(playlistId: $id) { id } }', {'id': pid})
            verify(slot, 'deletePlaylist', f"playlist de test encore lisible : {bool(gone.get('playlist'))}", not gone.get('playlist'))


def tests(slot, before, tg):
    print(slot.upper(), 'cibles :', {k: len(v) for k, v in tg.items()}, flush=True)
    tr, al, ar, pl = tg['tracks'], tg['albums'], tg['artists'], tg['playlists']

    round_trip(slot, 'Track', tr[0]['id'], 'addTrackToFavorite', 'removeTrackFromFavorite', 'isFavorite', 'trackId')
    round_trip(slot, 'Album', al[0]['id'], 'addAlbumToFavorite', 'removeAlbumFromFavorite', 'isFavorite', 'albumId')
    round_trip(slot, 'Artist', ar[0]['id'], 'addArtistToFavorite', 'removeArtistFromFavorite', 'isFavorite', 'artistId')
    round_trip(slot, 'Playlist', pl[0]['id'], 'addPlaylistToFavorite', 'removePlaylistFromFavorite', 'isFavorite', 'playlistId',
               extra=lambda pid: call(slot, 'updateFavoritePlaylistLastSeen', {'input': {'playlistId': pid}}, step='playlist en favori'))
    round_trip(slot, 'Track', tr[1]['id'], 'banTrackFromRecommendation', 'unbanTrackFromRecommendation', 'isBannedFromRecommendation', 'trackId')
    round_trip(slot, 'Artist', ar[1]['id'], 'banArtistFromRecommendation', 'unbanArtistFromRecommendation', 'isBannedFromRecommendation', 'artistId')
    if tg['podcasts']:
        pod = tg['podcasts'][0]['id']
        round_trip(slot, 'Podcast', pod, 'addPodcastToFavorite', 'removePodcastFromFavorite', 'isFavorite', 'podcastId')
        call(slot, 'addPodcastsToFavorite', {'podcastIds': [pod]}, step='ajout en lot')
        call(slot, 'removePodcastFromFavorite', {'podcastId': pod}, step='retrait après ajout en lot')
        verify(slot, 'addPodcastsToFavorite', 'podcast retiré après l’ajout en lot', flag(slot, 'Podcast', pod, 'isFavorite') is False)
    call(slot, 'album', {'albumId': al[0]['id']}, strategy='lecture seule', step='espace de noms', sel='__typename')
    call(slot, 'node', {'id': tr[0]['id']}, strategy='lecture seule', step='nœud', sel='__typename id')

    test_playlist(slot, tr, al, pl)
    for name, args in (('createExclusivityPlaylist', {'input': {'title': TITLE, 'isPrivate': True, 'isCollaborative': False}}),
                       ('createPlaylistFromSmartTracklist', {'input': {'smartTracklistId': 'discovery'}})):
        out, _ = call(slot, name, args, strategy='objet à nous')
        new = ((out or {}).get('playlist') or {}).get('id')
        if new:
            call(slot, 'deletePlaylist', {'input': {'playlistId': new}}, strategy='objet à nous', step=f'suppression après {name}')
    out, _ = call(slot, 'addTracksToPartnerPlaylist', {'input': {'trackIds': [tr[2]['id']]}}, strategy='objet à nous',
                  step='réservé aux partenaires : erreur attendue')
    call(slot, 'updateLovedTracksPlaylist', {'input': {}}, strategy='même valeur', step='aucun champ modifié')

    me = before.get('me') or {}
    if me.get('explicitLevel') and me['explicitLevel'] != 'UNKNOWN':
        call(slot, 'updateExplicitLevel', {'input': {'explicitLevel': me['explicitLevel']}}, strategy='même valeur')
    else:
        probe(slot, 'updateExplicitLevel', 'valeur actuelle illisible')
    consent = me.get('emailTrackingConsent') or {}
    if consent.get('isAvailable') and consent.get('hasConsented') is not None:
        call(slot, 'setEmailTrackingConsent', {'input': {'hasConsented': consent['hasConsented']}}, strategy='même valeur')
    else:
        probe(slot, 'setEmailTrackingConsent', 'consentement non défini : on ne le fixe pas à la place de la personne')
    ai = (me.get('settings') or {}).get('isFilterAIContentEnabled')
    seq = ['enableFilterAIContent', 'disableFilterAIContent', 'enableFilterAIContent'] if ai else \
          ['disableFilterAIContent', 'enableFilterAIContent', 'disableFilterAIContent']
    for i, n in enumerate(seq):
        call(slot, n, strategy='bascule puis remise', step=f'{i + 1}/3 (état initial : {ai})')
    up = me.get('isQueueListUpNextEnabled')
    seq = ['enableQueueListUpNext', 'disableQueueListUpNext', 'enableQueueListUpNext'] if up else \
          ['disableQueueListUpNext', 'enableQueueListUpNext', 'disableQueueListUpNext']
    for i, n in enumerate(seq):
        call(slot, n, strategy='bascule puis remise', step=f'{i + 1}/3 (état initial : {up})')
    pal = ((before.get('theming') or {}).get('palette')) or {}
    if pal.get('colorMode'):
        call(slot, 'updatePaletteColorMode', {'colorMode': pal['colorMode']}, strategy='même valeur')
    else:
        probe(slot, 'updatePaletteColorMode', 'mode actuel illisible')
    for n in ('updatePaletteAccentIdentifier', 'updatePalette'):
        if pal.get('accentIdentifier'):
            call(slot, n, {'accentIdentifier': pal['accentIdentifier']}, strategy='même valeur')
        else:
            probe(slot, n, "pas d'accent choisi : en fixer un changerait l'app")
    tuner = (me.get('flowTuner') or {}).get('discoveryTuner')
    if tuner:
        call(slot, 'setFlowDiscoveryTuner', {'discoveryTuner': tuner}, strategy='même valeur')
    fc = read(slot, '''query { me { flowConfigs { moods(first: 1) { edges { node { id hasCustomizableClusterConfigurations
        rawClusterConfigurations { id isEnabled isEditedByUser } } } } } } }''')
    cfg = (edges(((fc.get('me') or {}).get('flowConfigs') or {}).get('moods')) or [None])[0]
    if cfg and cfg.get('rawClusterConfigurations'):
        clusters = [{'clusterId': c['id'], 'isEnabled': c['isEnabled'], 'isEditedByUser': c['isEditedByUser']} for c in cfg['rawClusterConfigurations']]
        call(slot, 'updateFlowConfigClusters', {'input': {'flowConfigId': cfg['id'], 'clusters': clusters}}, strategy='même valeur')
        if not any(c['isEditedByUser'] for c in cfg['rawClusterConfigurations']):
            call(slot, 'resetFlowConfigClusters', {'input': {'flowConfigId': cfg['id']}}, strategy='même valeur', step='aucun réglage perso')
        else:
            call(slot, 'resetFlowConfigClusters', {'input': {'flowConfigId': FAKE}}, strategy='cible inexistante', step='réglages perso à préserver')
    else:
        call(slot, 'updateFlowConfigClusters', {'input': {'flowConfigId': FAKE, 'clusters': []}}, strategy='cible inexistante')
        call(slot, 'resetFlowConfigClusters', {'input': {'flowConfigId': FAKE}}, strategy='cible inexistante')
    qa = (me.get('quickAccess') or {}).get('pinnedItems')
    if qa is None:
        for n in ('quickAccessAppendItem', 'quickAccessUnpinItem', 'quickAccessReplaceItems'):
            probe(slot, n, 'épingles actuelles illisibles')
    else:
        snake = lambda t: re.sub(r'(?<!^)(?=[A-Z])', '_', t).upper()
        pinned = [(snake(e['item']['__typename']), e['item']['id']) for e in qa if (e.get('item') or {}).get('id')]
        cand = next((a['id'] for a in al if ('ALBUM', a['id']) not in pinned), None)
        if cand:
            try:
                call(slot, 'quickAccessAppendItem', {'input': {'id': cand, 'type': 'ALBUM', 'context': 'HOMEPAGE'}})
            finally:
                call(slot, 'quickAccessUnpinItem', {'input': {'id': cand, 'type': 'ALBUM', 'context': 'HOMEPAGE'}})
        call(slot, 'quickAccessReplaceItems', {'input': {'items': [{'id': i, 'type': t} for t, i in pinned], 'context': 'HOMEPAGE'}},
             strategy='même valeur', step=f'{len(pinned)} éléments épinglés remis tels quels')
    mp = read(slot, 'query { me { usageStats { monthsPreviews(first: 12) { month year isMonthAvailable isMonthSeen } } } }')
    months = (((mp.get('me') or {}).get('usageStats') or {}).get('monthsPreviews')) or []
    seen = next((m for m in months if m.get('isMonthSeen')), None) or (months[-1] if months else None)
    if seen:
        call(slot, 'markMonthUsageStatisticsAsSeen', {'input': {'year': seen['year'], 'month': seen['month']}},
             strategy='même valeur' if seen.get('isMonthSeen') else 'aller simple mineur', step=f"{seen['year']}-{seen['month']}")
    else:
        probe(slot, 'markMonthUsageStatisticsAsSeen', 'aucun mois disponible')
    favs = read(slot, 'query { me { userFavorites { rawArtists { id } } } }')
    fav_artists = [a['id'] for a in (((favs.get('me') or {}).get('userFavorites') or {}).get('rawArtists') or [])][:5]
    onb_before = read(slot, 'query { a: me { onboarding(context: WELCOME) { shouldBeOnboarded currentStep } } }')
    if len(fav_artists) >= 3:
        call(slot, 'validateOnboardingArtistsPickerStep', {'input': {'artistIds': fav_artists}, 'context': 'WELCOME'},
             strategy='même valeur', step='artistes déjà en favoris')
    else:
        probe(slot, 'validateOnboardingArtistsPickerStep', 'moins de 3 artistes favoris')
    call(slot, 'validateOnboardingImportLibraryStep', {'input': {'hasSkipped': True}, 'context': 'WELCOME'}, strategy='onboarding déjà fait',
         step=json.dumps(onb_before, ensure_ascii=False))
    call(slot, 'validateOnboardingImportLibraryCompletedStep', {'context': 'WELCOME'}, strategy='onboarding déjà fait')
    call(slot, 'validateOnboardingChooseNextStepStep', {'context': 'WELCOME'}, strategy='onboarding déjà fait')

    if tg['events']:
        ev = tg['events'][0]['id']
        round_trip(slot, 'LiveEvent', ev, 'subscribeToLiveEventNotification', 'unsubscribeFromLiveEventNotification',
                   'hasSubscribedToNotification', 'liveEventId')
        call(slot, 'subscribeToLiveEventNotification', {'liveEventId': ev}, step='pour tester la variante dépréciée')
        call(slot, 'unsubscribeToLiveEventNotification', {'liveEventId': ev})
        round_trip(slot, 'LiveEvent', ev, 'bookmarkLiveEvent', 'unbookmarkLiveEvent', 'isBookmarked', 'liveEventId')
    bookmarked = {b['episodeId'] for b in (me.get('rawPodcastEpisodeBookmarks') or []) if b}
    episode = next((e for p in tg['podcasts'][1:] for e in (p.get('rawEpisodes') or [])[:5] if e not in bookmarked), None)
    if episode:
        call(slot, 'bookmarkPodcastEpisode', {'episodeId': episode, 'offset': 0})
        call(slot, 'unbookmarkPodcastEpisode', {'episodeId': episode})
        call(slot, 'markAsPlayedPodcastEpisode', {'episodeId': episode}, step="épisode jamais écouté par le compte")
        call(slot, 'markAsNotPlayedPodcastEpisode', {'episodeId': episode})
    else:
        for n in ('bookmarkPodcastEpisode', 'unbookmarkPodcastEpisode', 'markAsPlayedPodcastEpisode', 'markAsNotPlayedPodcastEpisode'):
            call(slot, n, {'episodeId': FAKE, 'offset': 0} if n == 'bookmarkPodcastEpisode' else {'episodeId': FAKE}, strategy='cible inexistante')

    q0, r0 = search_history(slot)
    call(slot, 'addQueryInUserSearchHistory', {'query': 'écho test api'}, strategy='instantané et restauration')
    ids = {'Album': al[0]['id'], 'Artist': ar[0]['id'], 'Playlist': pl[0]['id'], 'Track': tr[0]['id'],
           'Podcast': tg['podcasts'][0]['id'] if tg['podcasts'] else FAKE, 'PodcastEpisode': episode or FAKE,
           'Livestream': tg['livestreams'][0]['id'] if tg['livestreams'] else FAKE, 'Mix': FAKE}
    for typ, (n, arg) in SUCCESS.items():
        call(slot, n, {arg: ids[typ]}, strategy='instantané et restauration')
    q_mid, r_mid = search_history(slot)
    can_restore_q = 'écho test api' in q_mid
    can_restore_r = any(i == ids['Track'] for t, i in r_mid if t == 'Track')
    verify(slot, 'addQueryInUserSearchHistory', f'requête de test visible : {can_restore_q}', can_restore_q)
    verify(slot, 'addTrackInSearchSuccessResult', f'résultat de test visible : {can_restore_r}', can_restore_r)
    if can_restore_q:
        call(slot, 'clearUserSearchHistory', strategy='instantané et restauration', step=f'{len(q0)} requêtes sauvegardées')
    else:
        probe(slot, 'clearUserSearchHistory', 'ajout non vérifié : vider risquerait de perdre l’historique')
    if can_restore_r:
        call(slot, 'clearSearchSuccessResult', strategy='instantané et restauration', step=f'{len(r0)} résultats sauvegardés')
    else:
        probe(slot, 'clearSearchSuccessResult', 'ajout non vérifié : vider risquerait de perdre les résultats retenus')
    for query in reversed(q0 if can_restore_q else []):
        call(slot, 'addQueryInUserSearchHistory', {'query': query}, strategy='instantané et restauration', step='restauration')
    for typ, id_ in reversed(r0 if can_restore_r else []):
        if typ in SUCCESS:
            n, arg = SUCCESS[typ]
            call(slot, n, {arg: id_}, strategy='instantané et restauration', step='restauration')
    q1, r1 = search_history(slot)
    verify(slot, 'clearUserSearchHistory', f'requêtes restaurées : {q1 == q0} ({len(q1)}/{len(q0)})', q1 == q0)
    verify(slot, 'clearSearchSuccessResult', f'résultats restaurés : {r1 == r0} ({len(r1)}/{len(r0)})', r1 == r0)

    call(slot, 'patchQueueState', {'input': {'clientDetails': {'localQueueID': FAKE, 'locallyUpdatedAt': datetime.now(timezone.utc).isoformat()},
                                             'queueEvents': [], 'position': 0, 'previousVersion': FAKE}},
         strategy='cible inexistante', step='version de file inconnue : rejet attendu')
    queue_tests(slot)
    call(slot, 'musicTogetherGenerateGroupName', strategy='sans effet', step='génère un nom')
    probe(slot, 'musicTogetherCreateGroup', "crée un groupe et des playlists qu'on ne peut pas supprimer (constaté ce matin)")
    for n, args in (('musicTogetherJoinGroup', {'input': {'musicTogetherGroupId': FAKE}}),
                    ('musicTogetherLeaveGroup', {'input': {'musicTogetherGroupId': FAKE}}),
                    ('musicTogetherRefreshSuggestedTracklist', {'input': {'musicTogetherGroupId': FAKE}}),
                    ('musicTogetherUpdateGroupSettings', {'input': {'musicTogetherGroupId': FAKE, 'name': 'test'}}),
                    ('musicTogetherTriggerEvent', {'input': {'event': {'trackAddedToFavorite': {'curatedBy': FAKE, 'trackId': tr[0]['id'], 'groupId': FAKE}}}})):
        call(slot, n, args, strategy='cible inexistante')
    blind = next((p['id'] for p in pl if (p.get('blindTestable') or {}).get('trackMode')), None)
    if blind:
        args = {'id': blind, 'type': 'PLAYLIST', 'questionType': 'TRACKS'}
        http, res = P.gql(slot, '''mutation($id: String!) { blindTestStartSession(id: $id, type: PLAYLIST, questionType: TRACKS) {
            token expiresAt questions { choices { id } response { id } } } }''', {'id': blind})
        record(slot, 'blindTestStartSession', 'session à nous', 'partie de blind test sur une playlist du top', args, http, res)
        sess = ((res.get('data') or {}).get('blindTestStartSession')) or {}
        if sess.get('token') and sess.get('questions'):
            q1 = sess['questions'][0]
            guess = ((q1.get('response') or (q1.get('choices') or [{}])[0]) or {}).get('id') or ''
            call(slot, 'blindTestMakeAGuess', {'token': sess['token'], 'guess': guess, 'value': guess, 'step': 0}, strategy='session à nous')
        else:
            call(slot, 'blindTestMakeAGuess', {'token': FAKE, 'guess': '0', 'value': '0', 'step': 0}, strategy='cible inexistante')
    else:
        call(slot, 'blindTestStartSession', {'id': FAKE, 'type': 'PLAYLIST', 'questionType': 'TRACKS'}, strategy='cible inexistante')
        call(slot, 'blindTestMakeAGuess', {'token': FAKE, 'guess': '0', 'value': '0', 'step': 0}, strategy='cible inexistante')
    for n, args in (('deezerClubRegister', {'contestId': FAKE}), ('deezerClubCancel', {'contestId': FAKE})):
        call(slot, n, args, strategy='cible inexistante')
    for n, a in (('addAudiobookToFavorite', {'audiobookId': FAKE, 'kidMode': False}), ('removeAudiobookFromFavorite', {'audiobookId': FAKE, 'kidMode': False}),
                 ('addAudiobookAuthorToFavorite', {'authorId': FAKE, 'kidMode': False}), ('removeAudiobookAuthorFromFavorite', {'authorId': FAKE, 'kidMode': False}),
                 ('storeAudiobookOnDeckChapterState', {'audiobookId': FAKE, 'chapterId': FAKE, 'elapsedSeconds': 1, 'kidMode': False}),
                 ('storeAudiobookOnDeckPlaybackSpeed', {'audiobookId': FAKE, 'playbackSpeed': 100, 'kidMode': False}),
                 ('markAudiobookOnDeckAsCompleted', {'audiobookId': FAKE, 'kidMode': False}), ('removeAudiobookFromDeck', {'audiobookId': FAKE, 'kidMode': False})):
        call(slot, n, a, strategy='cible inexistante', step='pas de livre audio au catalogue FR via Pipe')
    bus = {'type': FAKE, 'url': 'https://example.invalid', 'channel': FAKE, 'peer': FAKE}
    reg = {'fullName': 'Test Echo', 'email': 'test@example.invalid', 'phone': '0000000000', 'city': 'Test'}
    for n, a in (('getDeezerStorySocialData', {'campaignName': FAKE, 'metadata': {'type': FAKE, 'value': FAKE}}),
                 ('saveBlindTestScore', {'id': FAKE, 'type': 'PLAYLIST', 'score': 0}),
                 ('saveDeezerStoryQuizScore', {'token': FAKE, 'score': 0, 'playerName': 'Test Echo'}),
                 ('connectToRemoteTarget', {'input': {'bus': bus, 'deviceId': FAKE}}),
                 ('discoverRemoteTargets', {'input': {'session': FAKE, 'bus': bus}}),
                 ('deezerClubConfirm', {'contestId': FAKE, 'data': reg}), ('deezerClubWaitlist', {'contestId': FAKE, 'data': reg}),
                 ('participateToContest', {'input': {'contestId': FAKE, 'lastName': 'Echo', 'firstName': 'Test', 'email': reg['email'],
                                                     'phone': reg['phone'], 'age': 18, 'piiSharingOptin': False}}),
                 ('submitRemixContest', {'input': {'uploadId': FAKE, 'sourceTrackId': FAKE, 'trackTitle': 'Test Echo', 'trackPicture': FAKE,
                                                   'registrationData': {'fullName': 'Test Echo', 'email': reg['email'], 'age': 18}}}),
                 ('changeEmailAddressByInvoiceId', {'input': {'invoiceId': FAKE}})):
        call(slot, n, a, strategy='cible inexistante', step='exécution réelle sur un identifiant inexistant, données factices')
    probe(slot, 'reportCatalogIssue', 'envoie un signalement aux équipes Deezer')


QUEUE = '''query { me { lastKnownQueueState { version updatedAt position progressMS queueConfiguration repeatMode
  lastClientDetails { localQueueID locallyUpdatedAt }
  queue { id mediaList { id type contextId localQueueItemId } contexts { id content } } } } }'''


def queue_tests(slot):
    s = (read(slot, QUEUE).get('me') or {}).get('lastKnownQueueState')
    idle = s and (datetime.now(timezone.utc) - datetime.fromisoformat(s['updatedAt'].replace('Z', '+00:00'))).total_seconds() > 1800
    if not idle:
        for n in ('pushQueueState', 'createNewQueue'):
            probe(slot, n, "file absente ou utilisée dans la dernière demi-heure")
        return
    q = s['queue']
    media = [{k: m[k] for k in ('id', 'type', 'contextId', 'localQueueItemId') if m.get(k) is not None} for m in q['mediaList']]
    contexts = q['contexts'] or []
    call(slot, 'pushQueueState', {'input': {
        'clientDetails': s['lastClientDetails'], 'position': s['position'], 'progressMS': s['progressMS'], 'previousVersion': FAKE,
        'queueConfiguration': s['queueConfiguration'], 'repeatMode': s['repeatMode'], 'contexts': contexts,
        'mediaList': [dict(m, unshuffledPosition=i) for i, m in enumerate(media)]}},
        strategy='cible inexistante', step='file identique, version précédente inexistante',
        sel='__typename ... on PushQueueStateError { isBadRequest conflict { current { version } } } ... on PushQueueStateOutput { version }')
    after = read(slot, QUEUE)['me']['lastKnownQueueState']
    verify(slot, 'pushQueueState', f"version de la file : {s['version']} -> {after['version']}", after['version'] == s['version'])
    call(slot, 'createNewQueue', {'input': {'mediaList': media, 'contexts': contexts}}, strategy='même valeur',
         step='nouvelle file au contenu identique, file active vérifiée')
    after = read(slot, QUEUE)['me']['lastKnownQueueState']
    verify(slot, 'createNewQueue', f"file active : version {s['version']} -> {after['version']}, id {q['id']} -> {after['queue']['id']}",
           after['version'] == s['version'] and after['queue']['id'] == q['id'])


def main(slot):
    before = state(slot)
    tg = targets(slot)
    guard(slot, 'tests', lambda: tests(slot, before, tg))
    for n in MUT:
        if n not in CALLED:
            probe(slot, n, 'non couverte par une stratégie : sonde par prudence')
    after = state(slot)
    diff = {k: (before['me'].get(k), after['me'].get(k)) for k in before.get('me', {}) if before['me'].get(k) != after.get('me', {}).get(k)}
    if before.get('theming') != after.get('theming'):
        diff['theming'] = (before.get('theming'), after.get('theming'))
    CON.execute('INSERT INTO mutation_tests VALUES (?,?,?,?,?,?,?,?,?,?)',
                (slot, '(empreinte du compte)', 'vérification finale', 'avant / après', '{}', 200, int(not diff),
                 json.dumps(diff, ensure_ascii=False), None, datetime.now(timezone.utc).isoformat()))
    CON.commit()
    print(slot.upper(), 'mutations appelées :', len(CALLED), '/', len(MUT), '| différences avant/après :', json.dumps(diff, ensure_ascii=False)[:800], flush=True)


if __name__ == '__main__':
    slots = [x for x in sys.argv[1:] if not x.startswith('--')] or ['a']
    for s in slots:
        ROWS.clear()
        LOGFILE = P.DIR / f"mutations_{s}_{datetime.now().strftime('%H%M%S')}.jsonl"
        (P.DIR / f'etat_avant_{s}.json').write_text(json.dumps(state(s), ensure_ascii=False, indent=1), encoding='utf-8')
        if '--playlist' in sys.argv:
            tg = targets(s)
            guard(s, 'playlist', lambda: test_playlist(s, tg['tracks'], tg['albums'], tg['playlists']))
        else:
            main(s)
        print(s.upper(), 'journal versé en base :', flush_to_db(), 'lignes', flush=True)
