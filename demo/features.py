"""Profil au format Pipe + mesures audio -> features chiffrées (déterministes), et ce qui est commun à deux profils."""
import re
import statistics as st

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
    return [c for c, rx in CONTEXTES.items() if re.search(rx, title.lower())] or ['autre']


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(st.mean(xs), 1) if xs else None


def features(me, audio):
    pls, ctx, all_ids = me['playlists']['edges'], {}, []
    for e in pls:
        pl = e['node']
        ids = [t['node']['id'] for t in pl['tracks']['edges']]
        all_ids += ids
        a = [audio[i] for i in ids if 'lufs' in audio.get(i, {})]
        for c in contexts_of(pl['title']):
            ctx[c] = {'playlist': pl['title'], 'titres': len(ids), 'lufs': mean(x['lufs'] for x in a),
                      'tempo_bpm': mean(x['tempo_bpm'] for x in a)}
    tracks = {t['node']['id']: t['node'] for e in pls for t in e['node']['tracks']['edges']}
    a = [audio[i] for i in tracks if 'lufs' in audio.get(i, {})]
    years = sorted(int(t['releaseDate'][:4]) for t in tracks.values() if t.get('releaseDate'))
    s = me['usageStats']['lastMonth']
    per_total = sum(p['listenedMinutes'] for p in s['mostStreamedPeriods']) or 1
    ctx_lufs = [c['lufs'] for c in ctx.values() if c['lufs'] is not None]
    return {
        'prenom': me['user']['name'],
        'age': me.get('age'),
        'contextes': ctx,
        'son': {'lufs_moyen': mean(x['lufs'] for x in a), 'tempo_median_bpm': round(st.median(x['tempo_bpm'] for x in a)),
                'ecart_lufs_contextes': round(max(ctx_lufs) - min(ctx_lufs), 1) if ctx_lufs else None,
                'annee_mediane': years[len(years) // 2] if years else None,
                'part_avant_2015_pct': round(100 * sum(y < 2015 for y in years) / len(years)) if years else None},
        'habitudes': {'reecoute_ratio': round(s['nbStreams'] / max(1, s['nbStreamedTracks']), 1),
                      'artistes_decouverts_mois': len(s['discoveredArtists']),
                      'minutes_vs_moyenne': round(s['listenedMinutes'] / s['globalAverageListenedMinutes'], 2),
                      'fandom_rang': s['fandom']['rankInFanbase'], 'fandom_artiste': s['fandom']['artist']['name']},
        'periodes': {p['period'] + '_pct': round(100 * p['listenedMinutes'] / per_total) for p in s['mostStreamedPeriods']},
        'moods': {m['mood'] + '_pct': m['totalPercentage'] for m in s['mostStreamedMoods']},
        'top_artistes': [x['artist']['name'] for x in s['mostStreamedArtists']],
        'genres': {g['genre']: {'part_pct': round(100 * g['listenedMinutes'] / s['listenedMinutes']),
                                'artistes': [x['name'] for x in g['artists']]} for g in s.get('mostStreamedGenres', [])},
        'albums_favoris': [e['node']['displayTitle'] for e in me['favorites']['albums']['edges']],
    }


def artists_by_album(me):
    out = {}
    for e in me['playlists']['edges']:
        for t in e['node']['tracks']['edges']:
            n = t['node']
            out.setdefault(n['contributors']['edges'][0]['node']['name'], set()).add(n['album']['displayTitle'])
    return out


def commun(me_a, me_b, fa, fb, concerts):
    arts_a, arts_b = artists_by_album(me_a), artists_by_album(me_b)
    shared = sorted(set(arts_a) & set(arts_b))
    favs = {}
    for key, me in (('a', me_a), ('b', me_b)):
        for e in me['favorites']['albums']['edges']:
            n = e['node']
            for c in n.get('contributors', {}).get('edges', []):
                favs.setdefault(c['node']['name'], {})[key] = n['displayTitle']
    same_artist_diff_album = [{'artiste': art, 'a': v['a'], 'b': v['b']} for art, v in favs.items()
                              if {'a', 'b'} <= set(v) and v['a'] != v['b']]
    # pont sonore : la paire de contextes (un chez chacun) la plus proche en son, avec des artistes différents
    best = None
    for ca, xa in fa['contextes'].items():
        for cb, xb in fb['contextes'].items():
            if None in (xa['lufs'], xb['lufs']) or xa['playlist'] == xb['playlist']:
                continue
            d = abs(xa['lufs'] - xb['lufs']) / 3 + abs(xa['tempo_bpm'] - xb['tempo_bpm']) / 15
            if best is None or d < best[0]:
                best = (round(d, 2), xa, xb)
    pont = {'a': best[1], 'b': best[2], 'distance': best[0]} if best else None
    tops = set(fa['top_artistes']) | set(fb['top_artistes'])
    return {'artistes_en_commun': shared, 'meme_artiste_album_different': same_artist_diff_album, 'pont_sonore': pont,
            'a_peut_ouvrir_b': ouvertures(fa, fb, arts_b), 'b_peut_ouvrir_a': ouvertures(fb, fa, arts_a),
            'singularites_a': singularites(fa, fb, arts_a, arts_b), 'singularites_b': singularites(fb, fa, arts_b, arts_a),
            'concerts': [c for c in concerts if any(a in c['name'] for a in tops | set(arts_a) | set(arts_b))]}


def ouvertures(f_from, f_to, arts_to, min_pct=10, max_pct=5):
    """Genres forts chez l'un et quasi absents chez l'autre, avec les artistes qui servent de porte d'entrée."""
    out = []
    for g, x in f_from['genres'].items():
        other = f_to['genres'].get(g, {}).get('part_pct', 0)
        # porte d'entrée = artiste du top de la personne : écarte les genres d'album bruités (ASMR classé Pop chez Deezer)
        via = [a for a in x['artistes'] if a not in arts_to and a in f_from['top_artistes']]
        if x['part_pct'] >= min_pct and other <= max_pct and via:
            out.append({'genre': g, 'part_chez_lui_ou_elle_pct': x['part_pct'], 'part_chez_l_autre_pct': other, 'via': via[:2]})
    return out


def singularites(f_self, f_other, arts_self, arts_other):
    """Ce qui n'appartient qu'à cette personne dans le duo : artistes, contextes d'écoute, époque."""
    return {'artistes_rien_qu_a_elle_ou_lui': [a for a in f_self['top_artistes'] if a not in arts_other][:3],
            'contextes_absents_chez_l_autre': [c for c in f_self['contextes'] if c not in f_other['contextes'] and c != 'autre'],
            'ecart_annee_mediane': (f_self['son']['annee_mediane'] or 0) - (f_other['son']['annee_mediane'] or 0)}
