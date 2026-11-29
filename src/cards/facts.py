"""Faits tirés des deux profils. Le code compte, croise, compare et date, et le LLM n'invente aucun fait."""
import json
import math
import re
import statistics as st
from collections import Counter, defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import BigInteger, cast, func, select
from sqlalchemy.dialects.postgresql import JSONB

from listening.profile import stats
from models import Entity, Relation

PARIS = ZoneInfo('Europe/Paris')
JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
GENERIC_PL = re.compile(r"^(favorite tracks|loved tracks|coups de c|mon top|top \d|\d+$)", re.I)
LIFE = re.compile(r"car\b|ride|drive|road|voiture|run\b|gym|sport|muscu|morning|matin|nuit|night|dodo|sleep|chill|love|amour|sad|triste|"
                  r"soir|party|f[eê]te|zumba|setlist|bday|anniv|taf|work|study|focus|douche|summer|été|sunset|apéro|vacances", re.I)
PERIODS = {'morning': 'le matin', 'afternoon': "l'après-midi", 'evening': 'le soir', 'lateNight': 'la nuit', 'lunchBreak': 'à la pause déj'}
CAPS = {'commun': 6, 'debat': 16, 'moi': 12, 'insolite': 8}
SUBCAPS = {'plus_fan': 4, 'epoque': 4, 'team_album': 4, 'meme_son': 4, 'playlist': 5, 'banni': 4, 'podcast': 1, 'catcher': 2}
RAW_KIND = {'playlist': 'playlists', 'banni': 'bannis_des_recos', 'songcatcher': 'song_catcher', 'podcast': 'podcasts'}


def fact(famille, texte, force, preuves, genre=None, slots=None):
    """slots : les valeurs du fait, que le moteur à gabarits injecte dans ses structures de phrases."""
    return {'famille': famille, 'genre': genre or famille, 'fait': texte, 'force': round(force, 2), 'preuves': preuves, 'slots': slots or {}}


def proof(kind, who, ref):
    return {'kind': kind, 'personne': who, 'ref': str(ref)}


def paris(ts):
    return datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone(PARIS)


def _index(p):
    arts = defaultdict(lambda: {'albums': defaultdict(int), 'tracks': [], 'years': []})
    where = defaultdict(set)
    for pl in p['playlists']:
        if pl['titre']:
            for t in pl['titres']:
                where[t].add(pl['titre'])
    for tid, t in p['tracks'].items():
        if t.get('artiste'):
            a = arts[t['artiste']]
            a['tracks'].append(tid)
            if t.get('album'):
                a['albums'][t['album']] += 1
            if str(t.get('annee') or '').isdigit():
                a['years'].append(int(t['annee']))
    return arts, where


def commun(pa, pb, s):
    """Points communs rares : un artiste peu suivi sur Deezer que les deux écoutent, ou un même titre liké par les deux."""
    A, _ = _index(pa)
    B, _ = _index(pb)
    data = cast(Entity.data, JSONB)
    name = data['name'].astext
    fans = {n: int(f) for n, f in s.execute(
        select(name, func.max(cast(data['fansCount'].astext, BigInteger))).where(Entity.type == 'Artist', data['fansCount'].astext.is_not(None))
        .group_by(name)).all() if n and f}
    out = []
    for x in sorted((x for x in A if x in B and fans.get(x, 10 ** 9) < 500_000 and x.lower() != 'remastered'), key=lambda x: fans[x])[:5]:
        out.append(fact('commun', f"on a tous les deux {x} ({len(A[x]['tracks'])} titres chez toi, {len(B[x]['tracks'])} chez moi), "
                                  f"{fans[x]} fans sur tout Deezer", 3.5 - math.log10(fans[x]) / 2,
                        [proof('artiste', 'a', x), proof('artiste', 'b', x)], 'artiste_rare',
                        {'artiste': x, 'fans': fans[x], 'n_toi': len(A[x]['tracks']), 'n_moi': len(B[x]['tracks'])}))
    liked_a = set(pa['favoris']['titres'])
    for t in [t for t in pb['favoris']['titres'] if t in liked_a and t in pb['tracks']][:20]:
        tr = pb['tracks'][t]
        rare = fans.get(tr.get('artiste'), 10 ** 9)
        out.append(fact('commun', f"même son liké par les deux : « {tr['titre']} » de {tr['artiste']}"
                                  + (f" ({rare} fans sur Deezer)" if rare < 10 ** 9 else ''),
                        2 + (1 if rare < 200_000 else 0), [proof('titre', 'a', t), proof('titre', 'b', t)], 'meme_like',
                        {'titre': tr['titre'], 'artiste': tr['artiste'], **({'fans': rare} if rare < 10 ** 9 else {})}))
    return out


def debats(pa, pb):
    """Désaccords dans un goût commun : album préféré, époque, qui est le plus fan, même titre écouté dans deux contextes."""
    A, wa = _index(pa)
    B, wb = _index(pb)
    out, sons = [], []
    for x in (x for x in A if x in B and len(A[x]['tracks']) >= 2 and len(B[x]['tracks']) >= 2):
        both = [proof('artiste', 'a', x), proof('artiste', 'b', x)]
        fa = max(A[x]['albums'].items(), key=lambda kv: kv[1], default=(None, 0))
        fb = max(B[x]['albums'].items(), key=lambda kv: kv[1], default=(None, 0))
        if fa[0] and fb[0] and fa[0] != fb[0] and min(fa[1], fb[1]) >= 2:
            out.append(fact('debat', f"team album sur {x} : toi c'est {fa[0]} ({fa[1]} titres), moi c'est {fb[0]} ({fb[1]} titres)",
                            1 + min(fa[1], fb[1]) / 3, both + [proof('album', 'a', fa[0]), proof('album', 'b', fb[0])], 'team_album',
                            {'artiste': x, 'album_toi': fa[0], 'album_moi': fb[0], 'n_toi': fa[1], 'n_moi': fb[1]}))
        if A[x]['years'] and B[x]['years']:
            ya, yb = round(st.median(A[x]['years'])), round(st.median(B[x]['years']))
            if abs(ya - yb) >= 5:
                out.append(fact('debat', f"même artiste, autre époque : {x}, toi tu écoutes surtout ses titres de {ya}, moi ceux de {yb}",
                                1 + abs(ya - yb) / 5, both, 'epoque', {'artiste': x, 'annee_toi': ya, 'annee_moi': yb}))
        na, nb = len(A[x]['tracks']), len(B[x]['tracks'])
        if max(na, nb) >= 6 and max(na, nb) >= 3 * min(na, nb):
            txt = f"toi tu as {na} titres de {x}, moi seulement {nb}" if na > nb else f"moi j'ai {nb} titres de {x}, toi seulement {na}"
            out.append(fact('debat', f"qui est le plus fan de {x} : {txt}", 1 + max(na, nb) / (3 * min(na, nb)), both, 'plus_fan',
                            {'artiste': x, 'n_toi': na, 'n_moi': nb, 'sens': 'toi' if na > nb else 'moi'}))
    for t in set(pa['tracks']) & set(pb['tracks']):
        la = sorted(n for n in wa.get(t, ()) if not GENERIC_PL.search(n))
        lb = sorted(n for n in wb.get(t, ()) if not GENERIC_PL.search(n))
        if la and lb and not set(la) & set(lb):
            tr = pa['tracks'][t]
            na_, nb_ = next((n for n in la if LIFE.search(n)), la[0]), next((n for n in lb if LIFE.search(n)), lb[0])
            sons.append(fact('debat', f"même son, autre vie : « {tr['titre']} » de {tr['artiste']} est dans ta playlist « {na_} » "
                                      f"et dans ma playlist « {nb_} »", 1 + bool(LIFE.search(na_)) + bool(LIFE.search(nb_)),
                             [proof('titre', 'a', t), proof('titre', 'b', t), proof('playlist', 'a', na_), proof('playlist', 'b', nb_)],
                             'meme_son', {'titre': tr['titre'], 'artiste': tr['artiste'], 'playlist_toi': na_, 'playlist_moi': nb_}))
    return out + sorted(sons, key=lambda f: -f['force'])[:6]


def signature(p):
    ts = list(p['tracks'].values())
    years = [int(t['annee']) for t in ts if str(t.get('annee') or '').isdigit()]
    bpm = [t['bpm'] for t in ts if isinstance(t.get('bpm'), (int, float)) and t['bpm'] > 0]
    return {'annee_mediane': st.median(years) if years else None, 'tempo_median_bpm': round(st.median(bpm)) if bpm else None,
            'part_explicite_pct': round(100 * sum(bool(t.get('explicite')) for t in ts) / len(ts)) if ts else 0}


def moi(pa, pb):
    """Ce que MOI montre de lui face à TOI : playlists, rang de fan, moments d'écoute, réécoute, époque, tempo."""
    out = []
    sa, sb = stats(pa), stats(pb)
    for pl in pb['playlists']:
        n = pl['titre']
        if n and LIFE.search(n) and not GENERIC_PL.search(n):
            out.append(fact('moi', f"j'ai une playlist « {n} » ({len(pl['titres'])} titres)", 1.5, [proof('playlist', 'b', n)], 'playlist',
                            {'playlist': n, 'n': len(pl['titres'])}))
    for f in sb['fandom']:
        if f.get('rang') and f['rang'] <= 100 and f['artiste'].lower() not in ('remastered', 'various artists'):
            out.append(fact('moi', f"je suis classé·e {f['rang']}e fan de {f['artiste']} sur tout Deezer", 3.5 - f['rang'] / 50,
                            [proof('artiste', 'b', f['artiste'])], 'fan', {'artiste': f['artiste'], 'rang': f['rang']}))
    for k, mot in PERIODS.items():
        x, y = sa['periodes_pct'].get(k, 0), sb['periodes_pct'].get(k, 0)
        if abs(x - y) >= 15:
            out.append(fact('moi', f"moment d'écoute : moi j'écoute {mot} pour {y} % de mon temps, toi pour {x} %", 1 + abs(x - y) / 15,
                            [proof('stat', 'a', f'stats.periodes_pct.{k}'), proof('stat', 'b', f'stats.periodes_pct.{k}')], 'moment',
                            {'moment': mot, 'pct_moi': y, 'pct_toi': x, 'sens': 'moi' if y > x else 'toi'}))
    ra, rb = sa['reecoute_ratio'], sb['reecoute_ratio']
    if ra and rb and abs(ra - rb) >= 0.2:
        txt = "tu réécoutes plus tes sons que moi" if ra > rb else "je réécoute plus mes sons que toi"
        out.append(fact('moi', f"réécoute : {txt} ({max(ra, rb)} écoutes par titre contre {min(ra, rb)})", 2, [], 'reecoute',
                        {'sens': 'toi' if ra > rb else 'moi', 'ratio_haut': max(ra, rb), 'ratio_bas': min(ra, rb)}))
    ga, gb = signature(pa), signature(pb)
    if ga['annee_mediane'] and gb['annee_mediane'] and abs(ga['annee_mediane'] - gb['annee_mediane']) >= 3:
        out.append(fact('moi', f"époque : la moitié de mes titres sont sortis après {gb['annee_mediane']:.0f}, des tiens après {ga['annee_mediane']:.0f}",
                        1.5, [], 'epoque_globale', {'annee_moi': f"{gb['annee_mediane']:.0f}", 'annee_toi': f"{ga['annee_mediane']:.0f}",
                                                 'sens': 'moi' if gb['annee_mediane'] > ga['annee_mediane'] else 'toi'}))
    if ga['tempo_median_bpm'] and gb['tempo_median_bpm'] and abs(ga['tempo_median_bpm'] - gb['tempo_median_bpm']) >= 5:
        txt = "j'écoute des sons plus rapides que toi" if gb['tempo_median_bpm'] > ga['tempo_median_bpm'] else "tu écoutes des sons plus rapides que moi"
        out.append(fact('moi', f"tempo : {txt} ({gb['tempo_median_bpm']} bpm de tempo médian pour moi, {ga['tempo_median_bpm']} pour toi)", 1.2, [], 'tempo', {'bpm_moi': gb['tempo_median_bpm'], 'bpm_toi': ga['tempo_median_bpm'],
                                           'sens': 'moi' if gb['tempo_median_bpm'] > ga['tempo_median_bpm'] else 'toi'}))
    if abs(ga['part_explicite_pct'] - gb['part_explicite_pct']) >= 10:
        out.append(fact('moi', f"paroles crues : {gb['part_explicite_pct']} % de mes titres sont explicites, {ga['part_explicite_pct']} % des tiens",
                        1.3, [], 'explicite', {'pct_moi': gb['part_explicite_pct'], 'pct_toi': ga['part_explicite_pct'],
                                               'sens': 'moi' if gb['part_explicite_pct'] > ga['part_explicite_pct'] else 'toi'}))
    return out


def horodatages(pa, pb, s):
    """Quand chacun écoute et like : part de nuit, heure de pointe, dernière écoute nocturne de MOI. Jamais la date, seulement l'heure et le jour."""
    def stamps(account, etype, field):
        rows = s.execute(select(Entity.id, Entity.data).join(Relation, Relation.child_id == Entity.id)
                         .where(Entity.type == etype, Relation.account == account)).all()
        out = {}
        for tid, d in rows:
            d = json.loads(d) if isinstance(d, str) else d
            if d.get(field):
                out[str(tid)] = paris(d[field])
        return out
    titles = {tid: t for p in (pa, pb) for tid, t in p['tracks'].items()}
    out = []
    night = lambda xs: round(100 * sum(1 for d in xs if d.hour < 5) / len(xs)) if xs else 0
    for kind, recent, etype, field, verbe in (('écoutes', 'récentes', 'RawHistoryTrack', 'listenedAt', 'écouté'),
                                              ('likes', 'récents', 'PrivateUserRawTrackFavorite', 'favoritedAt', 'liké')):
        sa, sb = stamps('a', etype, field), stamps('b', etype, field)
        na, nb = night(list(sa.values())), night(list(sb.values()))
        if max(na, nb) >= 8 and abs(na - nb) >= 5:
            out.append(fact('moi', f"la nuit (entre minuit et 5h) : {nb} % de mes {kind} {recent}, {na} % des {'tiennes' if kind == 'écoutes' else 'tiens'}", 1.5 + abs(na - nb) / 10,
                            [], f'nuit_{kind}', {'pct_moi': nb, 'pct_toi': na, 'sens': 'moi' if nb > na else 'toi'}))
        ha, hb = Counter(d.hour for d in sa.values()), Counter(d.hour for d in sb.values())
        if ha and hb:
            pa_h, pb_h = ha.most_common(1)[0][0], hb.most_common(1)[0][0]
            if abs(pa_h - pb_h) >= 3:
                out.append(fact('moi', f"heure de pointe de mes {kind} : {pb_h}h, des {'tiennes' if kind == 'écoutes' else 'tiens'} : {pa_h}h", 1.6, [], f'pointe_{kind}', {'h_moi': f'{pb_h}h', 'h_toi': f'{pa_h}h'}))
        late = sorted(((d, t) for t, d in sb.items() if 1 <= d.hour < 5 and t in titles), key=lambda x: x[0])
        if late:
            d, t = late[-1]
            tr = titles[t]
            out.append(fact('moi', f"j'ai {verbe} « {tr['titre']} » de {tr.get('artiste') or 'un artiste inconnu'} à {d.hour}h un {JOURS[d.weekday()]}",
                            2.3, [proof('titre', 'b', t)], f'tard_{kind}',
                            {'titre': tr['titre'], 'artiste': tr.get('artiste') or 'un artiste inconnu', 'heure': f'{d.hour}h', 'jour': JOURS[d.weekday()]}))
    return out


def raw_lists(account, p, s):
    """Petites listes brutes (playlists, titres skip, Song Catcher, podcasts) que le LLM reçoit telles quelles pour y trouver l'insolite."""
    def tracks(rel):
        rows = s.execute(select(Entity.data).join(Relation, Relation.child_id == Entity.id)
                         .where(Entity.type == 'Track', Relation.account == account, Relation.relation == rel).order_by(Relation.position)).all()
        out = []
        for (d,) in rows:
            d = json.loads(d) if isinstance(d, str) else d
            name = (d.get('contributorNames') or [None])[0]
            item = f"{d.get('title')} ({name})" if name else d.get('title')
            if item and item not in out:
                out.append(item)
        return out
    pods = s.execute(select(Entity.data).distinct().join(Relation, Relation.child_id == Entity.id)
                     .where(Entity.type == 'Podcast', Relation.account == account, Relation.relation.like('PrivateUser.userFavorites%'))).all()
    return {'playlists': [pl['titre'] for pl in p['playlists'] if pl['titre'] and not GENERIC_PL.search(pl['titre'])][:90],
            'bannis_des_recos': tracks('PrivateUser.bannedFromRecommendation.tracks')[:30],
            'song_catcher': tracks('PrivateUser.songCatcherHistory.tracks')[:20],
            'podcasts': [(json.loads(d) if isinstance(d, str) else d).get('displayTitle') for (d,) in pods][:10]}


def insolite(pa, pb, raw):
    """Aveux de MOI : un titre retiré de ses recommandations alors que TOI écoute l'artiste, son plus vieux favori, ses podcasts, ses titres reconnus."""
    out = []
    arts_a = {t['artiste'].lower() for t in pa['tracks'].values() if t.get('artiste')}
    for item in raw['b']['bannis_des_recos']:
        m = re.search(r"\(([^)]+)\)$", item)
        if m and m.group(1).lower() in arts_a:
            out.append(fact('insolite', f"j'ai banni de mes recommandations « {item} », alors que {m.group(1)} est dans ta bibliothèque",
                            3, [proof('banni', 'b', item), proof('artiste', 'a', m.group(1))], 'banni',
                            {'titre': item[:m.start()].strip(), 'artiste': m.group(1)}))
    favs = [pb['tracks'][t] for t in pb['favoris']['titres'] if t in pb['tracks'] and str(pb['tracks'][t].get('annee') or '').isdigit()
            and int(pb['tracks'][t]['annee']) >= 1920]
    if favs:
        old = min(favs, key=lambda t: int(t['annee']))
        if int(old['annee']) <= 2000:
            out.append(fact('insolite', f"mon plus vieux son en favori : « {old['titre']} » de {old['artiste']} ({old['annee']})", 1.8,
                            [proof('titre', 'b', old['id'])], 'vieux', {'titre': old['titre'], 'artiste': old['artiste'], 'annee': old['annee']}))
    if raw['b']['podcasts']:
        out.append(fact('insolite', "j'ai en favori les podcasts : " + ', '.join(f"« {x} »" for x in raw['b']['podcasts'][:5]), 2.2,
                        [proof('podcast', 'b', x) for x in raw['b']['podcasts'][:5]], 'podcast',
                        {'podcast': raw['b']['podcasts'][0], 'autres': ', '.join(f'« {x} »' for x in raw['b']['podcasts'][1:5])}))
    for item in raw['b']['song_catcher'][:2]:
        out.append(fact('insolite', f"un des derniers sons que j'ai reconnus avec Song Catcher (le Shazam de Deezer) : « {item} »", 1.6,
                        [proof('songcatcher', 'b', item)], 'catcher', _title_artist(item)))
    return out


def _title_artist(item):
    m = re.search(r"\s*\(([^)]+)\)$", item)
    return {'titre': item[:m.start()], 'artiste': m.group(1)} if m else {'titre': item, 'artiste': ''}


def shortlist(facts):
    keep = []
    for fam, cap in CAPS.items():
        per = Counter()
        for f in sorted((f for f in facts if f['famille'] == fam), key=lambda f: -f['force']):
            if sum(k['famille'] == fam for k in keep) < cap and per[f['genre']] < SUBCAPS.get(f['genre'], 3):
                keep.append(f)
                per[f['genre']] += 1
    return {f'f{i}': f for i, f in enumerate(keep, 1)}


def mine(pa, pb, s):
    """Renvoie les faits retenus pour le LLM et les listes brutes de chaque compte."""
    raw = {'a': raw_lists('a', pa, s), 'b': raw_lists('b', pb, s)}
    facts = shortlist(commun(pa, pb, s) + debats(pa, pb) + moi(pa, pb) + horodatages(pa, pb, s) + insolite(pa, pb, raw))
    return facts, raw
