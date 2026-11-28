"""Vrais profils Deezer -> features chiffrées, et ce qui est commun à deux personnes.

La source est le dump Pipe des deux comptes connectés (data/pipe/deezer.sqlite, rempli par pipe_dump.py) : playlists et
leurs titres, favoris, statistiques mois par mois, top perso, Flow, concerts. Seules des déductions sortent d'ici :
ni historique de recherche, ni horodatage brut, ni e-mail, ni famille.
Son : Pipe donne gain et bpm par titre ; volume estimé = -18 - gain (écart moyen 1,6 dB avec nos mesures LUFS sur
15 titres) ; un bpm à 0 veut dire inconnu.
"""
import json
import os
import re
import statistics as st
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import db  # noqa: E402  (base du dump : Postgres)
# prénom affiché et pronoms (« elle », « il »...) : donnés par l'équipe, jamais devinés à partir du prénom
PERSONNES = {'a': {'prenom': os.environ.get('ECHO_PRENOM_A', 'Nawilo'), 'pronoms': os.environ.get('ECHO_PRONOMS_A', '')},
             'b': {'prenom': os.environ.get('ECHO_PRENOM_B', 'Kiddy'), 'pronoms': os.environ.get('ECHO_PRONOMS_B', '')}}

CONTEXTES = {  # mot dans le nom de la playlist -> contexte
    'trajet': r'm[ée]tro|trajet|transport|rer|bus|commute',
    'voiture': r'voiture|car\b|route|road',
    'sport': r'sport|gym|muscu|run|workout',
    'sommeil': r'dodo|dormir|sleep|asmr|nuit calme',
    'travail': r'taf|travail|boulot|focus|work|study|révis',
    'soiree': r'soir[ée]e|f[êe]te|party|apéro',
    'reveil': r'r[ée]veil|matin|morning',
    'decouverte': r'p[ée]pite|d[ée]couverte|new|nouveaut',
    'nostalgie': r'd[ée]but|forever|old|souvenir|ann[ée]es',
}


def contexts_of(title):
    return [c for c, rx in CONTEXTES.items() if re.search(rx, (title or '').lower())] or ['autre']


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(st.mean(xs), 1) if xs else None


def volume(gain):
    return round(-18 - gain, 1) if isinstance(gain, (int, float)) and not isinstance(gain, bool) else None


def chunks(xs, n=500):
    return [xs[i:i + n] for i in range(0, len(xs), n)]


def profile(account):
    """Tout ce qu'on sait d'un compte, lu dans la base : playlists, titres, favoris, mois de stats, top perso, Flow."""
    con = db.connect()
    q = lambda sql, *p: con.execute(sql, p).fetchall()  # noqa: E731

    def raw(endpoint, variant=None):
        sql = 'SELECT variant, data FROM raw WHERE account=? AND endpoint=?' + (' AND variant=?' if variant is not None else '')
        return [(v, json.loads(d)) for v, d in q(sql + ' ORDER BY call_id', account, endpoint, *([variant] if variant is not None else []))]

    def ents(typ, ids):
        out = {}
        for c in chunks([str(i) for i in ids if i]):
            for i, d in q(f"SELECT id, data FROM entities WHERE type=? AND id IN ({','.join('?' * len(c))})", typ, *c):
                out[i] = json.loads(d)
        return out

    def rel(relation, child_type):
        return q('SELECT min(parent_id), child_id, min(position), min(meta) FROM relations WHERE relation=? AND account=? AND child_type=? '
                 'GROUP BY child_id ORDER BY min(position)', relation, account, child_type)

    me = next((d['me'] for _, d in reversed(raw('me'))), {})
    user = next((d['me']['user'] for _, d in reversed(raw('me.user'))), {})
    pl_ids = list(dict.fromkeys(c for _, c, _, _ in rel('PrivateUser.playlists', 'Playlist')))
    pls = ents('Playlist', pl_ids)
    content = defaultdict(list)
    for c in chunks(pl_ids):
        for parent, child, _, _ in q(f"SELECT parent_id, child_id, min(position), min(meta) FROM relations WHERE relation='Playlist.rawTracks' "
                                     f"AND parent_id IN ({','.join('?' * len(c))}) GROUP BY parent_id, child_id ORDER BY parent_id, min(position)", *c):
            content[parent].append(child)
    fav = {k: [c for _, c, _, _ in rel(f'PrivateUser.userFavorites.{k}', t)] for k, t in (('rawTracks', 'Track'), ('rawAlbums', 'Album'), ('rawArtists', 'Artist'))}
    top = {k: [c for _, c, _, _ in rel(f'PrivateUser.charts.{k}', t)] for k, t in (('tracks', 'Track'), ('artists', 'Artist'))}
    track_ids = list(dict.fromkeys([t for p in pl_ids for t in content[p]] + fav['rawTracks'] + top['tracks']))
    tracks = ents('Track', track_ids)
    contributors = defaultdict(list)
    for c in chunks(list(tracks)):
        for parent, child in q(f"SELECT parent_id, child_id FROM relations WHERE relation LIKE 'Track.contributors%' "
                               f"AND parent_id IN ({','.join('?' * len(c))}) GROUP BY parent_id, child_id ORDER BY min(position)", *c):
            contributors[parent].append(child)
    artists = ents('Artist', {a for xs in contributors.values() for a in xs} | set(fav['rawArtists']) | set(top['artists']))
    album_ids = {(t.get('album') or {}).get('$ref', [None, None])[1] for t in tracks.values()} | set(fav['rawAlbums'])
    albums = ents('Album', album_ids)
    name = lambda aid: (artists.get(aid) or {}).get('name')  # noqa: E731

    def track(tid):
        t = tracks.get(tid) or {}
        arts = [name(a) for a in contributors.get(tid, []) if name(a)]
        if not arts and t.get('contributorNames'):  # passe profonde allégée (limite de complexité) : noms seuls, le premier est l'interprète
            arts = t['contributorNames'][:1]
        alb = albums.get((t.get('album') or {}).get('$ref', [None, None])[1]) or {}
        return {'id': tid, 'titre': t.get('title'), 'artiste': arts[0] if arts else None, 'artistes': arts,
                'album': alb.get('displayTitle'), 'annee': (t.get('releaseDate') or '')[:4] or None,
                'popularite': t.get('popularity'), 'volume': volume(t.get('gain')), 'bpm': round(t['bpm']) if t.get('bpm') else None,
                'duree_s': t.get('duration'), 'explicite': t.get('isExplicit')}

    months = []
    for variant, d in raw('me.usageStats.month'):
        m = ((d.get('me') or {}).get('usageStats') or {}).get('month')
        if m and m.get('listenedMinutes'):
            months.append({'mois': variant, **m})
    # dans les stats mensuelles, un artiste arrive souvent sous forme de référence (id seul) : on résout son nom
    refs = set()
    for m in months:
        for key in ('mostStreamedArtists', 'discoveredArtists'):
            refs |= {str((x.get('artist') or {}).get('id')) for x in m.get(key) or [] if isinstance(x, dict)}
        fd = m.get('fandom') or []
        refs |= {str((f.get('artist') or {}).get('id')) for f in (fd if isinstance(fd, list) else [fd]) if isinstance(f, dict)}
        refs |= {str(a.get('id')) for g in m.get('mostStreamedGenres') or [] for a in g.get('artists') or [] if isinstance(a, dict)}
    noms = {i: d.get('name') for i, d in ents('Artist', refs - {'None'}).items() if d.get('name')}
    flow = {k: [(ents('FlowConfig', [c]).get(c) or {}).get('title') for _, c, _, _ in rel(f'PrivateUser.flowConfigs.{k}', 'FlowConfig')] for k in ('moods', 'genres')}
    con.close()
    return {
        'compte': account, 'prenom': PERSONNES[account]['prenom'] or user.get('name'), 'pronoms': PERSONNES[account]['pronoms'],
        'nom_deezer': user.get('name'), 'age': me.get('age'),
        'playlists': [{'id': p, 'titre': (pls.get(p) or {}).get('title'), 'titres': content[p]} for p in pl_ids if content[p]],
        'tracks': {t: track(t) for t in track_ids if t in tracks},
        'favoris': {'titres': fav['rawTracks'], 'albums': [(albums.get(a) or {}).get('displayTitle') for a in fav['rawAlbums'] if albums.get(a)],
                    'artistes': [name(a) for a in fav['rawArtists'] if name(a)]},
        'top_perso': {'titres': top['tracks'], 'artistes': [name(a) for a in top['artists'] if name(a)]},
        'mois': sorted(months, key=lambda m: m['mois']),
        'noms_artistes': noms,
        'flow': {'humeurs': [x for x in flow['moods'] if x], 'genres': [x for x in flow['genres'] if x]},
    }


def stats(p):
    """Statistiques cumulées sur tous les mois disponibles : artistes, genres, humeurs, moments, découvertes, fandom."""
    noms = p.get('noms_artistes') or {}

    def _name(o):
        return (o.get('name') or noms.get(str(o.get('id')))) if isinstance(o, dict) else None
    arts, genres, gart, moods, periods, disc, fandom = Counter(), Counter(), defaultdict(Counter), defaultdict(list), Counter(), [], {}
    mins, avgs, streams, distinct = [], [], [], []
    for m in p['mois']:
        mins.append(m.get('listenedMinutes') or 0)
        avgs.append(m.get('globalAverageListenedMinutes') or 0)
        streams.append(m.get('nbStreams') or 0)
        distinct.append(m.get('nbStreamedTracks') or 0)
        for x in m.get('mostStreamedArtists') or []:
            if _name(x.get('artist')):
                arts[_name(x['artist'])] += x.get('listenedMinutes') or 0
        for g in m.get('mostStreamedGenres') or []:
            genres[g.get('genre')] += g.get('listenedMinutes') or 0
            for a in g.get('artists') or []:
                if _name(a):
                    gart[g.get('genre')][_name(a)] += 1
        for x in m.get('mostStreamedMoods') or []:
            moods[x.get('mood')].append(x.get('totalPercentage') or 0)
        for x in m.get('mostStreamedPeriods') or []:
            periods[x.get('period')] += x.get('listenedMinutes') or 0
        for x in m.get('discoveredArtists') or []:
            if _name(x.get('artist')):
                disc.append({'artiste': _name(x['artist']), 'date': (x.get('discoveryDate') or '')[:10]})
        fd = m.get('fandom') or []
        for f in (fd if isinstance(fd, list) else [fd]):       # Pipe renvoie une liste d'artistes dont la personne est fan
            if isinstance(f, dict) and _name(f.get('artist')):
                a = _name(f['artist'])
                if a not in fandom or (f.get('rankInFanbase') or 10 ** 9) < (fandom[a]['rang'] or 10 ** 9):
                    fandom[a] = {'artiste': a, 'rang': f.get('rankInFanbase'), 'fans_total': f.get('totalFans'), 'score': f.get('fanScore')}
    per_total = sum(periods.values()) or 1
    g_total = sum(genres.values()) or 1
    return {
        'mois_couverts': len(p['mois']), 'minutes_par_mois': round(st.mean(mins)) if mins else None,
        'moyenne_globale_minutes': round(st.mean(avgs)) if avgs else None,
        'reecoute_ratio': round(sum(streams) / max(1, sum(distinct)), 1) if streams else None,
        'top_artistes_minutes': dict(arts.most_common(15)),
        'genres_pct': {g: round(100 * v / g_total) for g, v in genres.most_common(10) if g},
        'genres_artistes': {g: [a for a, _ in gart[g].most_common(4)] for g, _ in genres.most_common(10) if g},
        'moods_pct': {k: round(st.mean(v)) for k, v in moods.items() if k},
        'periodes_pct': {k: round(100 * v / per_total) for k, v in periods.items() if k},
        'decouvertes': sorted({d['artiste']: d for d in disc}.values(), key=lambda d: d['date'], reverse=True)[:20],
        'fandom': sorted(fandom.values(), key=lambda f: f['rang'] or 10 ** 9)[:8],
    }


def features(p):
    s = stats(p)
    ctx = {}
    for pl in p['playlists']:
        tr = [p['tracks'][t] for t in pl['titres'] if t in p['tracks']]
        for c in contexts_of(pl['titre']):
            if c not in ctx or len(tr) > ctx[c]['titres']:
                ctx[c] = {'playlist': pl['titre'], 'titres': len(tr), 'lufs': mean(t['volume'] for t in tr),
                          'tempo_bpm': mean(t['bpm'] for t in tr)}
    all_t = list(p['tracks'].values())
    years = sorted(int(t['annee']) for t in all_t if (t['annee'] or '').isdigit())
    ctx_lufs = [c['lufs'] for c in ctx.values() if c['lufs'] is not None]
    bpms = [t['bpm'] for t in all_t if t['bpm']]
    best_fan = s['fandom'][0] if s['fandom'] else {}
    return {
        'prenom': p['prenom'],
        'age': p['age'],
        'contextes': ctx,
        'son': {'lufs_moyen': mean(t['volume'] for t in all_t), 'tempo_median_bpm': round(st.median(bpms)) if bpms else None,
                'ecart_lufs_contextes': round(max(ctx_lufs) - min(ctx_lufs), 1) if ctx_lufs else None,
                'annee_mediane': years[len(years) // 2] if years else None,
                'part_avant_2015_pct': round(100 * sum(y < 2015 for y in years) / len(years)) if years else None},
        'habitudes': {'reecoute_ratio': s['reecoute_ratio'],
                      'artistes_decouverts_mois': round(len(s['decouvertes']) / max(1, s['mois_couverts']), 1),
                      'minutes_vs_moyenne': round(s['minutes_par_mois'] / s['moyenne_globale_minutes'], 2)
                      if s['minutes_par_mois'] and s['moyenne_globale_minutes'] else None,
                      'fandom_rang': best_fan.get('rang'), 'fandom_artiste': best_fan.get('artiste'),
                      'mois_couverts': s['mois_couverts'], 'playlists': len(p['playlists']), 'titres_favoris': len(p['favoris']['titres'])},
        'periodes': {k + '_pct': v for k, v in s['periodes_pct'].items()},
        'moods': {k + '_pct': v for k, v in s['moods_pct'].items()},
        'top_artistes': list(s['top_artistes_minutes']) or p['top_perso']['artistes'],
        'genres': {g: {'part_pct': v, 'artistes': s['genres_artistes'].get(g, [])} for g, v in s['genres_pct'].items()},
        'albums_favoris': p['favoris']['albums'][:30],
        'fandom': s['fandom'],
        'flow': p['flow'],
    }


def artists_by_album(p):
    out = {}
    for t in p['tracks'].values():
        for a in t['artistes']:
            if t['album']:
                out.setdefault(a, set()).add(t['album'])
    return out


def concerts(pa, pb, today=None):
    """Concerts à venir repérés par Pipe dont l'affiche porte un artiste écouté par l'un des deux."""
    today = (today or date.today()).isoformat()
    con = db.connect()
    rows = [json.loads(d) for (d,) in con.execute("SELECT data FROM entities WHERE type='LiveEvent'")]
    con.close()
    names = {a.lower() for p in (pa, pb) for a in list(artists_by_album(p)) + p['favoris']['artistes'] + p['top_perso']['artistes']}
    out = []
    for e in rows:
        if (e.get('startDate') or '')[:10] < today or not e.get('name'):
            continue
        hit = sorted(n for n in names if len(n) > 2 and re.search(r'(?<!\w)' + re.escape(n) + r'(?!\w)', e['name'].lower()))
        if hit:
            out.append({'name': e['name'], 'cityName': e.get('cityName'), 'startDate': e['startDate'], 'venue': e.get('venue'),
                        'artistes': hit})
    return sorted(out, key=lambda e: e['startDate'])[:20]


def commun(pa, pb, fa, fb, concerts_list):
    arts_a, arts_b = artists_by_album(pa), artists_by_album(pb)
    shared = sorted(set(arts_a) & set(arts_b))
    favs = defaultdict(dict)
    for key, p in (('a', pa), ('b', pb)):
        fav_albums = set(p['favoris']['albums'])
        for t in p['tracks'].values():
            if t['album'] in fav_albums:
                for a in t['artistes'][:1]:
                    favs[a].setdefault(key, t['album'])
    same_artist_diff_album = [{'artiste': art, 'a': v['a'], 'b': v['b']} for art, v in favs.items()
                              if {'a', 'b'} <= set(v) and v['a'] != v['b']]
    best = None  # pont sonore : la paire de contextes (un chez chacun) la plus proche en son
    for xa in fa['contextes'].values():
        for xb in fb['contextes'].values():
            if None in (xa['lufs'], xb['lufs']) or xa['playlist'] == xb['playlist']:
                continue
            d = abs(xa['lufs'] - xb['lufs']) / 3 + (abs(xa['tempo_bpm'] - xb['tempo_bpm']) / 15 if xa['tempo_bpm'] and xb['tempo_bpm'] else 1)
            if best is None or d < best[0]:
                best = (round(d, 2), xa, xb)
    pont = {'a': best[1], 'b': best[2], 'distance': best[0]} if best else None
    return {'artistes_en_commun': shared[:40], 'meme_artiste_album_different': same_artist_diff_album[:10], 'pont_sonore': pont,
            'a_peut_ouvrir_b': ouvertures(fa, fb, arts_b), 'b_peut_ouvrir_a': ouvertures(fb, fa, arts_a),
            'singularites_a': singularites(fa, fb, arts_a, arts_b), 'singularites_b': singularites(fb, fa, arts_b, arts_a),
            'concerts': concerts_list}


def ouvertures(f_from, f_to, arts_to, min_pct=10, max_pct=5):
    """Genres forts chez l'un et quasi absents chez l'autre, avec les artistes qui servent de porte d'entrée."""
    out = []
    for g, x in f_from['genres'].items():
        other = f_to['genres'].get(g, {}).get('part_pct', 0)
        via = [a for a in x['artistes'] if a not in arts_to]
        if x['part_pct'] >= min_pct and other <= max_pct and via:
            out.append({'genre': g, 'part_chez_lui_ou_elle_pct': x['part_pct'], 'part_chez_l_autre_pct': other, 'via': via[:2]})
    return out


def singularites(f_self, f_other, arts_self, arts_other):
    """Ce qui n'appartient qu'à cette personne dans le duo : artistes, contextes d'écoute, époque."""
    return {'artistes_rien_qu_a_elle_ou_lui': [a for a in f_self['top_artistes'] if a not in arts_other][:3],
            'contextes_absents_chez_l_autre': [c for c in f_self['contextes'] if c not in f_other['contextes'] and c != 'autre'],
            'ecart_annee_mediane': (f_self['son']['annee_mediane'] or 0) - (f_other['son']['annee_mediane'] or 0)}
