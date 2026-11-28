"""Profils synthétiques au format Pipe, construits sur le vrai catalogue Deezer (Simple API) et mesurés à l'audio.

Ce qui est réel : titres, artistes, albums, dates, ISRC, popularité, extraits audio et leurs mesures.
Ce qui est synthétique : quelles playlists la personne a, ses statistiques d'écoute, ses favoris, les concerts.
Usage : python demo/synth.py  ->  demo/data/profiles.json
"""
import json
import random
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from audio import measure  # noqa: E402
from pipe_types import validate  # noqa: E402

OUT = Path(__file__).parent / 'data' / 'profiles.json'
API = 'https://api.deezer.com'

PERSONAS = [
    {'id': 'synth-lea', 'name': 'Léa', 'age': 25, 'seed': 1,
     'playlists': [('métro matin', ['Gazo', 'Tiakola', 'Freeze Corleone']), ('sport', ['Ninho', 'Werenoi']),
                   ('asmr dodo', ['ASMR Rain Sounds', 'Sleep Sounds']), ('soirée chez moi', ['Aya Nakamura', 'Tayc']),
                   ('daft punk forever', ['Daft Punk'])],
     'favorite_album': ('Daft Punk', 'Discovery'), 'replay': 3.4, 'discovered': 2, 'minutes': 2900,
     'periods': {'MORNING': 30, 'AFTERNOON': 10, 'EVENING': 15, 'NIGHT': 45},
     'moods': {'motivation': 38, 'party': 22, 'chill': 25, 'melancholy': 15}},
    {'id': 'synth-sami', 'name': 'Selim', 'age': 24, 'seed': 2,
     'playlists': [('taf focus', ['Lofi Girl', 'Nujabes']), ('voiture été', ['Justice', 'Daft Punk', 'Cassius']),
                   ('réveil doux', ['Parcels', 'L\'Impératrice']), ('pépites du mois', ['Polo & Pan', 'Bon Entendeur']),
                   ('rap des débuts', ['Mac Miller'])],
     'favorite_album': ('Daft Punk', 'Homework'), 'replay': 1.3, 'discovered': 9, 'minutes': 2100,
     'periods': {'MORNING': 45, 'AFTERNOON': 30, 'EVENING': 20, 'NIGHT': 5},
     'moods': {'focus': 40, 'happy': 30, 'chill': 20, 'party': 10}},
]
# shortcut: les valeurs de period (MORNING…) sont supposées, l'enum réel n'a pas été lu sur un compte rempli


def get(path):
    for attempt in range(5):  # la Simple API limite à 50 requêtes par 5 s et répond {"error": …}
        with urllib.request.urlopen(API + path, timeout=20) as r:
            data = json.load(r)
        if 'error' not in data:
            return data
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f'{path}: {data["error"]}')


def track_node(t):
    """Simple API /track/{id} -> nœud Track de Pipe."""
    return {'id': str(t['id']), 'title': t['title'], 'duration': t['duration'], 'bpm': t.get('bpm') or 0,
            'gain': t.get('gain'), 'popularity': round(t.get('rank', 0) / 1e6, 3), 'releaseDate': t.get('release_date'),
            'isExplicit': bool(t.get('explicit_lyrics')), 'ISRC': t.get('isrc'),
            'album': {'id': str(t['album']['id']), 'displayTitle': t['album']['title']},
            'contributors': {'edges': [{'node': {'id': str(t['artist']['id']), 'name': t['artist']['name']}}]}}


def tracks_for(artist, n, rng):
    """Top titres de l'artiste exact (la recherche plein texte ramène des homonymes)."""
    found = get('/search/artist?limit=5&q=' + urllib.parse.quote(artist))['data']
    exact = [a for a in found if a['name'].lower() == artist.lower()] or found[:1]
    if not exact:
        return []
    hits = [h for h in get(f'/artist/{exact[0]["id"]}/top?limit=15')['data'] if h.get('preview')]
    rng.shuffle(hits)
    return [h['id'] for h in hits[:n]]


def build(p):
    rng = random.Random(p['seed'])
    playlists, previews = [], {}
    for title, artists in p['playlists']:
        ids = [i for a in artists for i in tracks_for(a, 6 // len(artists) + 1, rng)][:6]
        with ThreadPoolExecutor(8) as ex:
            full = list(ex.map(lambda i: get(f'/track/{i}'), ids))
        for t in full:
            previews[str(t['id'])] = t['preview']
        playlists.append({'id': f'{p["id"]}-pl{len(playlists) + 1}', 'title': title, 'isPrivate': True, 'isCollaborative': False,
                          'estimatedTracksCount': len(full), 'tracks': {'edges': [{'node': track_node(t)} for t in full]}})
    tracks = {e['node']['id']: e['node'] for pl in playlists for e in pl['tracks']['edges']}
    artists = {}
    for t in tracks.values():
        a = t['contributors']['edges'][0]['node']
        artists[a['id']] = a
    top = sorted(artists.values(), key=lambda a: -sum(1 for t in tracks.values() if t['contributors']['edges'][0]['node']['id'] == a['id']))
    fav_artist, fav_title = p['favorite_album']
    album = next(({'id': t['album']['id'], 'displayTitle': t['album']['displayTitle']} for t in tracks.values()
                  if t['album']['displayTitle'].lower().startswith(fav_title.lower())), None)
    if album is None:
        hit = get('/search/album?limit=1&q=' + urllib.parse.quote(f'{fav_artist} {fav_title}'))['data'][0]
        album = {'id': str(hit['id']), 'displayTitle': hit['title']}
    album['contributors'] = {'edges': [{'node': {'name': fav_artist}}]}
    album_ids = {t['album']['id'] for t in tracks.values()}
    with ThreadPoolExecutor(4) as ex:
        genres_of = dict(zip(album_ids, ex.map(lambda a: [g['name'] for g in get(f'/album/{a}').get('genres', {}).get('data', [])], album_ids)))
    genre_tracks = {}
    for t in tracks.values():  # genres réels des albums (Simple API), pondérés par le nombre de titres
        for g in genres_of.get(t['album']['id'], [])[:1]:
            genre_tracks.setdefault(g, []).append(t['contributors']['edges'][0]['node'])
    nb_tracks = len(tracks) * 9
    minutes = p['minutes']
    stats = {
        'year': 2026, 'month': 10, 'listenedMinutes': minutes, 'globalAverageListenedMinutes': 1600,
        'nbStreamedTracks': nb_tracks, 'nbStreams': round(nb_tracks * p['replay']), 'nbStreamedArtists': len(artists) * 3,
        'nbDiscoveredTracks': p['discovered'] * 4,
        'mostStreamedArtists': [{'artist': a, 'listenedMinutes': round(minutes * w)} for a, w in zip(top[:5], (.22, .15, .1, .07, .05))],
        'mostStreamedGenres': [{'genre': g, 'listenedMinutes': round(p['minutes'] * len(arts) / len(tracks)),
                                'artists': list({a['id']: a for a in arts}.values())[:3]}
                               for g, arts in sorted(genre_tracks.items(), key=lambda kv: -len(kv[1]))],
        'mostStreamedMoods': [{'mood': m, 'title': m, 'listenedMinutes': round(minutes * v / 100), 'totalPercentage': v}
                              for m, v in p['moods'].items()],
        'mostStreamedPeriods': [{'period': k, 'listenedMinutes': round(minutes * v / 100)} for k, v in p['periods'].items()],
        'discoveredArtists': [{'artist': a, 'listenedMinutes': rng.randint(10, 90), 'discoveryDate': f'2026-10-{rng.randint(1, 28):02d}'}
                              for a in rng.sample(top, min(p['discovered'], len(top)))],
        'fandom': {'artist': top[0], 'fanScore': round(rng.uniform(.6, .95), 2), 'totalFans': rng.randint(200000, 3000000),
                   'rankInFanbase': rng.randint(800, 40000)},
    }
    me = {'user': {'id': p['id'], 'name': p['name']}, 'age': p['age'],
          'favorites': {'estimatedArtistsCount': len(top[:6]), 'estimatedAlbumsCount': 1, 'estimatedTracksCount': 8,
                        'artists': {'edges': [{'node': a, 'favoritedAt': f'2026-0{rng.randint(1, 9)}-15T21:00:00Z'} for a in top[:6]]},
                        'albums': {'edges': [{'node': album, 'favoritedAt': '2025-06-01T08:00:00Z'}]},
                        'tracks': {'edges': [{'node': t, 'favoritedAt': '2026-10-02T23:10:00Z'} for t in list(tracks.values())[:8]]}},
          'playlists': {'edges': [{'node': pl} for pl in playlists]},
          'recentlyPlayed': {'edges': [{'node': {'__typename': 'Playlist', 'id': pl['id'], 'title': pl['title']}} for pl in playlists[:3]]},
          'usageStats': {'lastMonth': stats}}
    errors = validate(me, 'PrivateUser')
    assert not errors, errors[:5]
    return me, previews


def main():
    out = {'_note': 'Profils synthétiques au format Pipe. Catalogue et audio réels, habitudes inventées.', 'profiles': {}, 'audio': {}, 'previews': {}}
    for p in PERSONAS:
        me, previews = build(p)
        out['profiles'][p['id']] = {'me': me}
        out['previews'].update(previews)
    def safe(item):
        try:
            return item[0], measure(item[1])
        except Exception as e:  # un extrait illisible ne bloque pas la génération
            return item[0], {'erreur': str(e)[:80]}
    with ThreadPoolExecutor(8) as ex:
        out['audio'] = dict(ex.map(safe, out['previews'].items()))
    out['concerts'] = [{'id': 'synth-live-1', 'name': 'Justice at Zénith Paris (December 16, 2026)', 'startDate': '2026-12-16T20:00:00Z',
                        'status': 'PENDING', 'cityName': 'Paris', 'countryCode': 'FR', 'venue': 'Zénith Paris',
                        'sources': {'defaultUrl': 'https://www.songkick.com/'}}]
    assert not validate(out['concerts'][0], 'LiveEvent')
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    ok = sum('lufs' in v for v in out['audio'].values())
    print(f'{OUT}: {len(out["profiles"])} profils, {len(out["audio"])} titres, {ok} mesurés')


if __name__ == '__main__':
    main()
