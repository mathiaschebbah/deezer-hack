"""Data Cards d'Écho : le code mine les deux profils, un seul appel LLM choisit les angles et écrit les cartes.

A = TOI, la personne qui lit (Nawilo). B = MOI, la personne du profil (Kiddy), qui se présente et confronte TOI.
Le code compte, croise, compare et date ; le LLM n'invente ni chiffre ni comparaison, et le code revérifie tout.
Le prompt est dans prompts.py.
"""
import hashlib
import json
import math
import os
import re
import statistics as st
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import db
from features import stats
from insights import llm, fix_case
from prompts import DATA_CARDS, PAR_SECTION, SECTIONS

FORMES = ['comparatif', 'defi', 'aveu', 'conditionnel', 'classement', 'ultimatum', 'hyperbole']
# les exemples du prompt : une carte qui en recopie un bout (4 mots d'affilée) est rejetée
# les marqueurs permis ("change mon avis"...) sont retirés des exemples avant comparaison : les réutiliser est voulu
MARQUEURS = re.compile(r"\b(change mon avis|je dis ça je dis rien|je m'excuserai pas|red flag|green flag|la base|validé|askip|mid|banni de mes recos)\b", re.I)
EXEMPLES = [MARQUEURS.sub(' ', x.lower()) for x in re.findall(r"<exemple[^>]*>(.*?)</exemple\w*>", DATA_CARDS)]

HISTORY = Path(__file__).parent / 'data' / 'history.json'
# Sonnet 5.5 en effort low : Haiku inversait encore qui est "je" et qui est "tu" (test du 28/11), pour ~0,03 $ par génération
CARDS_MODEL = os.environ.get('CARDS_MODEL', 'anthropic/claude-opus-5.5')
CARDS_EFFORT = os.environ.get('CARDS_EFFORT', 'low')
PARIS = ZoneInfo('Europe/Paris')
JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
GENERIC_PL = re.compile(r"^(favorite tracks|loved tracks|coups de c|mon top|top \d|\d+$)", re.I)
LIFE = re.compile(r"car\b|ride|drive|road|voiture|run\b|gym|sport|muscu|morning|matin|nuit|night|dodo|sleep|chill|love|amour|sad|triste|"
                  r"soir|party|f[eê]te|zumba|setlist|bday|anniv|taf|work|study|focus|douche|summer|été|sunset|apéro|vacances", re.I)
# activités qu'une carte ne peut citer que si son fait les contient (LIFE est trop large : "été" dans "pas été imposé")
ACTIVITES = re.compile(r"zumba|\brun\b|running|gym|sport|muscu|voiture|\bcar\b|dodo|sleep|douche|\btaf\b|study|révis", re.I)
PERIODS = {'morning': 'le matin', 'afternoon': "l'après-midi", 'evening': 'le soir', 'lateNight': 'la nuit', 'lunchBreak': 'à la pause déj'}
# taille de la shortlist envoyée au LLM : par famille, puis par genre, sinon un seul genre remplit tout
CAPS = {'commun': 6, 'debat': 16, 'moi': 12, 'insolite': 8}
SUBCAPS = {'plus_fan': 4, 'epoque': 4, 'team_album': 4, 'meme_son': 4, 'playlist': 5, 'banni': 4, 'podcast': 1, 'catcher': 2}
OFF_LIMITS = re.compile(r"\b(carte bancaire|argent|fric|thune|salaire|riche|pauvre|grosse|moche|religion|dieu|origine|"
                        r"pays|race|malade|santé|poids|physique|régime|sexe|sexy|nu|nue|lit|âge(?! d'or)|gros(?! (classique|banger|son|tube|goût|morceau|fan|kif|débat)))\b", re.I)   # "gros classique", "l'âge d'or" : la musique, pas la personne
BANNED_PHRASES = re.compile(r"colline|je parie que tu|laisse-moi deviner|je devine|biblioth[eè]que|\b(frr|wsh|sah)\b", re.I)
RAW_KIND = {'playlist': 'playlists', 'banni': 'bannis_des_recos', 'songcatcher': 'song_catcher', 'podcast': 'podcasts'}


def fact(famille, texte, force, preuves, genre=None):
    return {'famille': famille, 'genre': genre or famille, 'fait': texte, 'force': round(force, 2), 'preuves': preuves}


def proof(kind, who, ref):
    return {'kind': kind, 'personne': who, 'ref': str(ref)}


def paris(ts):
    return datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone(PARIS)


def _index(p):
    arts = defaultdict(lambda: {'albums': defaultdict(int), 'tracks': [], 'years': []})
    where = defaultdict(set)                                  # titre -> noms des playlists qui le contiennent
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


def commun(pa, pb, con):
    """Points communs RARES : artiste peu suivi sur Deezer présent chez les deux, même son liké par les deux."""
    A, _ = _index(pa)
    B, _ = _index(pb)
    fans = {n: int(f) for n, f in con.execute(
        "SELECT json_extract(data,'$.name'), max(CAST(json_extract(data,'$.fansCount') AS BIGINT)) FROM entities WHERE type='Artist' "
        "AND json_extract(data,'$.fansCount') IS NOT NULL GROUP BY json_extract(data,'$.name')").fetchall() if n and f}
    out = []
    # max sur les homonymes : un doublon presque vide ne doit pas faire passer une star pour un artiste de niche
    for x in sorted((x for x in A if x in B and fans.get(x, 10 ** 9) < 500_000 and x.lower() != 'remastered'), key=lambda x: fans[x])[:5]:
        out.append(fact('commun', f"on a tous les deux {x} ({len(A[x]['tracks'])} titres chez toi, {len(B[x]['tracks'])} chez moi), "
                                  f"{fans[x]} fans sur tout Deezer", 3.5 - math.log10(fans[x]) / 2,
                        [proof('artiste', 'a', x), proof('artiste', 'b', x)], 'artiste_rare'))
    liked_a = set(pa['favoris']['titres'])
    for t in [t for t in pb['favoris']['titres'] if t in liked_a and t in pb['tracks']][:20]:
        tr = pb['tracks'][t]
        rare = fans.get(tr.get('artiste'), 10 ** 9)
        out.append(fact('commun', f"même son liké par les deux : « {tr['titre']} » de {tr['artiste']}"
                                  + (f" ({rare} fans sur Deezer)" if rare < 10 ** 9 else ''),
                        2 + (1 if rare < 200_000 else 0), [proof('titre', 'a', t), proof('titre', 'b', t)], 'meme_like'))
    return out


def debats(pa, pb):
    """Désaccords à l'intérieur d'un goût commun : team album, autre époque, qui est le plus fan, même son dans une autre vie."""
    A, wa = _index(pa)
    B, wb = _index(pb)
    out, sons = [], []
    for x in (x for x in A if x in B and len(A[x]['tracks']) >= 2 and len(B[x]['tracks']) >= 2):
        both = [proof('artiste', 'a', x), proof('artiste', 'b', x)]
        fa = max(A[x]['albums'].items(), key=lambda kv: kv[1], default=(None, 0))
        fb = max(B[x]['albums'].items(), key=lambda kv: kv[1], default=(None, 0))
        if fa[0] and fb[0] and fa[0] != fb[0] and min(fa[1], fb[1]) >= 2:
            out.append(fact('debat', f"team album sur {x} : toi c'est {fa[0]} ({fa[1]} titres), moi c'est {fb[0]} ({fb[1]} titres)",
                            1 + min(fa[1], fb[1]) / 3, both + [proof('album', 'a', fa[0]), proof('album', 'b', fb[0])], 'team_album'))
        if A[x]['years'] and B[x]['years']:
            ya, yb = round(st.median(A[x]['years'])), round(st.median(B[x]['years']))
            if abs(ya - yb) >= 5:
                out.append(fact('debat', f"même artiste, autre époque : {x}, toi tu écoutes surtout ses titres de {ya}, moi ceux de {yb}",
                                1 + abs(ya - yb) / 5, both, 'epoque'))
        na, nb = len(A[x]['tracks']), len(B[x]['tracks'])
        if max(na, nb) >= 6 and max(na, nb) >= 3 * min(na, nb):
            txt = f"toi tu as {na} titres de {x}, moi seulement {nb}" if na > nb else f"moi j'ai {nb} titres de {x}, toi seulement {na}"
            out.append(fact('debat', f"qui est le plus fan de {x} : {txt}", 1 + max(na, nb) / (3 * min(na, nb)), both, 'plus_fan'))
    for t in set(pa['tracks']) & set(pb['tracks']):
        la = sorted(n for n in wa.get(t, ()) if not GENERIC_PL.search(n))
        lb = sorted(n for n in wb.get(t, ()) if not GENERIC_PL.search(n))
        if la and lb and not set(la) & set(lb):
            tr = pa['tracks'][t]
            na_, nb_ = next((n for n in la if LIFE.search(n)), la[0]), next((n for n in lb if LIFE.search(n)), lb[0])
            sons.append(fact('debat', f"même son, autre vie : « {tr['titre']} » de {tr['artiste']} est dans ta playlist « {na_} » "
                                      f"et dans ma playlist « {nb_} »", 1 + bool(LIFE.search(na_)) + bool(LIFE.search(nb_)),
                             [proof('titre', 'a', t), proof('titre', 'b', t), proof('playlist', 'a', na_), proof('playlist', 'b', nb_)],
                             'meme_son'))
    return out + sorted(sons, key=lambda f: -f['force'])[:6]


def signature(p):
    ts = list(p['tracks'].values())
    years = [int(t['annee']) for t in ts if str(t.get('annee') or '').isdigit()]
    bpm = [t['bpm'] for t in ts if isinstance(t.get('bpm'), (int, float)) and t['bpm'] > 0]   # 0 = tempo inconnu
    return {'annee_mediane': st.median(years) if years else None, 'tempo_median_bpm': round(st.median(bpm)) if bpm else None,
            'part_explicite_pct': round(100 * sum(bool(t.get('explicite')) for t in ts) / len(ts)) if ts else 0}


def moi(pa, pb):
    """MOI se présente face à TOI : ses playlists, son rang de fan, ses moments, sa réécoute, son époque, son tempo."""
    out = []
    sa, sb = stats(pa), stats(pb)
    for pl in pb['playlists']:   # les playlists de TOI restent dans les listes brutes, pour la confrontation
        n = pl['titre']
        if n and LIFE.search(n) and not GENERIC_PL.search(n):
            out.append(fact('moi', f"j'ai une playlist « {n} » ({len(pl['titres'])} titres)", 1.5, [proof('playlist', 'b', n)], 'playlist'))
    for f in sb['fandom']:
        if f.get('rang') and f['rang'] <= 100 and f['artiste'].lower() not in ('remastered', 'various artists'):
            out.append(fact('moi', f"je suis classé·e {f['rang']}e fan de {f['artiste']} sur tout Deezer", 3.5 - f['rang'] / 50,
                            [proof('artiste', 'b', f['artiste'])], 'fan'))
    for k, mot in PERIODS.items():
        x, y = sa['periodes_pct'].get(k, 0), sb['periodes_pct'].get(k, 0)
        if abs(x - y) >= 15:
            out.append(fact('moi', f"moment d'écoute : moi j'écoute {mot} pour {y} % de mon temps, toi pour {x} %", 1 + abs(x - y) / 15,
                            [proof('stat', 'a', f'stats.periodes_pct.{k}'), proof('stat', 'b', f'stats.periodes_pct.{k}')], 'moment'))
    ra, rb = sa['reecoute_ratio'], sb['reecoute_ratio']
    if ra and rb and abs(ra - rb) >= 0.2:
        txt = "tu réécoutes plus tes sons que moi" if ra > rb else "je réécoute plus mes sons que toi"
        out.append(fact('moi', f"réécoute : {txt} ({max(ra, rb)} écoutes par titre contre {min(ra, rb)})", 2, [], 'reecoute'))
    ga, gb = signature(pa), signature(pb)
    if ga['annee_mediane'] and gb['annee_mediane'] and abs(ga['annee_mediane'] - gb['annee_mediane']) >= 3:
        out.append(fact('moi', f"époque : la moitié de mes titres sont sortis après {gb['annee_mediane']:.0f}, des tiens après {ga['annee_mediane']:.0f}",
                        1.5, [], 'epoque_globale'))
    if ga['tempo_median_bpm'] and gb['tempo_median_bpm'] and abs(ga['tempo_median_bpm'] - gb['tempo_median_bpm']) >= 5:
        txt = "j'écoute des sons plus rapides que toi" if gb['tempo_median_bpm'] > ga['tempo_median_bpm'] else "tu écoutes des sons plus rapides que moi"
        out.append(fact('moi', f"tempo : {txt} ({gb['tempo_median_bpm']} bpm de tempo médian pour moi, {ga['tempo_median_bpm']} pour toi)", 1.2, [], 'tempo'))
    if abs(ga['part_explicite_pct'] - gb['part_explicite_pct']) >= 10:
        out.append(fact('moi', f"paroles crues : {gb['part_explicite_pct']} % de mes titres sont explicites, {ga['part_explicite_pct']} % des tiens",
                        1.3, [], 'explicite'))
    return out


def horodatages(pa, pb, con):
    """Quand chacun écoute et like : la nuit, l'heure de pointe, la dernière écoute nocturne de MOI (heure et jour, jamais la date)."""
    def stamps(account, etype, field):
        rows = con.execute("SELECT e.id, e.data FROM relations r JOIN entities e ON e.type=? AND e.id=r.child_id WHERE r.account=?",
                           (etype, account)).fetchall()
        out = {}
        for tid, d in rows:
            d = json.loads(d) if isinstance(d, str) else d
            if d.get(field):
                out[str(tid)] = paris(d[field])
        return out
    titles = {tid: t for p in (pa, pb) for tid, t in p['tracks'].items()}
    out = []
    night = lambda xs: round(100 * sum(1 for d in xs if d.hour < 5) / len(xs)) if xs else 0  # noqa: E731
    for kind, recent, etype, field, verbe in (('écoutes', 'récentes', 'RawHistoryTrack', 'listenedAt', 'écouté'),
                                              ('likes', 'récents', 'PrivateUserRawTrackFavorite', 'favoritedAt', 'liké')):
        sa, sb = stamps('a', etype, field), stamps('b', etype, field)
        na, nb = night(list(sa.values())), night(list(sb.values()))
        if max(na, nb) >= 8 and abs(na - nb) >= 5:
            out.append(fact('moi', f"la nuit (entre minuit et 5h) : {nb} % de mes {kind} {recent}, {na} % des {'tiennes' if kind == 'écoutes' else 'tiens'}", 1.5 + abs(na - nb) / 10,
                            [], f'nuit_{kind}'))
        ha, hb = Counter(d.hour for d in sa.values()), Counter(d.hour for d in sb.values())
        if ha and hb:
            pa_h, pb_h = ha.most_common(1)[0][0], hb.most_common(1)[0][0]
            if abs(pa_h - pb_h) >= 3:
                out.append(fact('moi', f"heure de pointe de mes {kind} : {pb_h}h, des {'tiennes' if kind == 'écoutes' else 'tiens'} : {pa_h}h", 1.6, [], f'pointe_{kind}'))
        late = sorted(((d, t) for t, d in sb.items() if 1 <= d.hour < 5 and t in titles), key=lambda x: x[0])
        if late:
            d, t = late[-1]
            tr = titles[t]
            out.append(fact('moi', f"j'ai {verbe} « {tr['titre']} » de {tr.get('artiste') or 'un artiste inconnu'} à {d.hour}h un {JOURS[d.weekday()]}",
                            2.3, [proof('titre', 'b', t)], f'tard_{kind}'))
    return out


def raw_lists(account, p, con):
    """Les petites listes très parlantes, données telles quelles au LLM pour qu'il y trouve l'insolite."""
    def tracks(rel):
        rows = con.execute("SELECT e.data FROM relations r JOIN entities e ON e.type='Track' AND e.id=r.child_id "
                           "WHERE r.account=? AND r.relation=? ORDER BY r.position", (account, rel)).fetchall()
        out = []
        for (d,) in rows:
            d = json.loads(d) if isinstance(d, str) else d
            name = (d.get('contributorNames') or [None])[0]
            item = f"{d.get('title')} ({name})" if name else d.get('title')
            if item and item not in out:
                out.append(item)
        return out
    pods = con.execute("SELECT DISTINCT e.data FROM relations r JOIN entities e ON e.type='Podcast' AND e.id=r.child_id "
                       "WHERE r.account=? AND r.relation LIKE 'PrivateUser.userFavorites%'", (account,)).fetchall()
    return {'playlists': [pl['titre'] for pl in p['playlists'] if pl['titre'] and not GENERIC_PL.search(pl['titre'])][:90],
            'bannis_des_recos': tracks('PrivateUser.bannedFromRecommendation.tracks')[:30],
            'song_catcher': tracks('PrivateUser.songCatcherHistory.tracks')[:20],
            'podcasts': [(json.loads(d) if isinstance(d, str) else d).get('displayTitle') for (d,) in pods][:10]}


def insolite(pa, pb, raw):
    """Aveux de MOI : un son banni alors que TOI aime l'artiste, son plus vieux favori, ses podcasts, ses sons reconnus."""
    out = []
    arts_a = {t['artiste'].lower() for t in pa['tracks'].values() if t.get('artiste')}
    for item in raw['b']['bannis_des_recos']:
        m = re.search(r"\(([^)]+)\)$", item)
        if m and m.group(1).lower() in arts_a:
            out.append(fact('insolite', f"j'ai banni de mes recommandations « {item} », alors que {m.group(1)} est dans ta bibliothèque",
                            3, [proof('banni', 'b', item), proof('artiste', 'a', m.group(1))], 'banni'))
    favs = [pb['tracks'][t] for t in pb['favoris']['titres'] if t in pb['tracks'] and str(pb['tracks'][t].get('annee') or '').isdigit()
            and int(pb['tracks'][t]['annee']) >= 1920]   # 1900 = date factice du catalogue
    if favs:
        old = min(favs, key=lambda t: int(t['annee']))
        if int(old['annee']) <= 2000:
            out.append(fact('insolite', f"mon plus vieux son en favori : « {old['titre']} » de {old['artiste']} ({old['annee']})", 1.8,
                            [proof('titre', 'b', old['id'])], 'vieux'))
    if raw['b']['podcasts']:
        out.append(fact('insolite', "j'ai en favori les podcasts : " + ', '.join(f"« {x} »" for x in raw['b']['podcasts'][:5]), 2.2,
                        [proof('podcast', 'b', x) for x in raw['b']['podcasts'][:5]], 'podcast'))
    for item in raw['b']['song_catcher'][:2]:
        out.append(fact('insolite', f"un des derniers sons que j'ai reconnus avec Song Catcher (le Shazam de Deezer) : « {item} »", 1.6,
                        [proof('songcatcher', 'b', item)], 'catcher'))
    return out


def shortlist(facts):
    keep = []
    for fam, cap in CAPS.items():
        per = Counter()
        for f in sorted((f for f in facts if f['famille'] == fam), key=lambda f: -f['force']):
            if sum(k['famille'] == fam for k in keep) < cap and per[f['genre']] < SUBCAPS.get(f['genre'], 3):
                keep.append(f)
                per[f['genre']] += 1
    return {f'f{i}': f for i, f in enumerate(keep, 1)}


def targets(cta, pa, pb, shows):
    """Relie chaque call to action à un objet Deezer réel ; celui dont la cible ne se retrouve pas est retiré plutôt que simulé."""
    out = []
    for c in cta:
        t = c['cible'].strip().lower()
        if c['type'] == 'album':
            ids = {x['album_id'] for p in (pa, pb) for x in p['tracks'].values() if (x['album'] or '').lower() == t and x['album_id']}
            c['album_id'] = min(ids) if ids else None
            c['url'] = ids and f"https://www.deezer.com/album/{c['album_id']}"
        elif c['type'] == 'mix':   # titres de l'artiste chez l'un puis chez l'autre, en alternance, sans doublon
            lists = [[tid for tid, x in p['tracks'].items() if t in (a.lower() for a in x['artistes'])] for p in (pa, pb)]
            mixed = [tid for pair in zip(*lists) for tid in pair] + [tid for l in lists for tid in l[min(map(len, lists)):]]
            c['track_ids'] = list(dict.fromkeys(mixed))[:50]
            c['url'] = None
        elif c['type'] == 'concert':
            ev = next((e for e in shows if t in e['artistes'] or t == e['name'].lower()), None)
            c['live_event_id'], c['url'] = ev and ev['id'], None
        if c.get('album_id') or c.get('track_ids') or c.get('live_event_id'):
            out.append(c)
    return out


SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['cartes', 'cta'],
    'properties': {
        'cartes': {'type': 'array', 'minItems': 8, 'items': {
            'type': 'object', 'additionalProperties': False,
            'required': ['section', 'fait_utilise', 'forme', 'card', 'reaction', 'ouverture', 'faits', 'preuves', 'surprise'],
            'properties': {
                'section': {'type': 'string', 'enum': list(SECTIONS)},
                'fait_utilise': {'type': 'string'}, 'forme': {'type': 'string', 'enum': FORMES},
                'card': {'type': 'string'}, 'reaction': {'type': 'string'}, 'ouverture': {'type': 'string'},
                'faits': {'type': 'array', 'items': {'type': 'string'}},
                'preuves': {'type': 'array', 'items': {
                    'type': 'object', 'additionalProperties': False, 'required': ['kind', 'personne', 'ref'],
                    'properties': {'kind': {'type': 'string', 'enum': list(RAW_KIND)},
                                   'personne': {'type': 'string', 'enum': ['a', 'b']}, 'ref': {'type': 'string'}}}},
                'surprise': {'type': 'integer'}}}},
        'cta': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False, 'required': ['type', 'cible', 'texte'],
            'properties': {'type': {'type': 'string', 'enum': ['mix', 'concert', 'album']}, 'cible': {'type': 'string'},
                           'texte': {'type': 'string'}}}},
    },
}
# la section doit correspondre au fait : "s'entendre" s'appuie sur un point commun rare, "s'embrouiller" sur un débat
SECTION_NEEDS = {'entendre': {'commun'}, 'embrouille': {'debat'}}


def check(c, facts, raw, names):
    """Raisons de rejeter une carte ; liste vide si elle passe."""
    why = []
    used = [facts[i] for i in c['faits'] if i in facts]
    if len(used) < len(c['faits']):
        why.append('fait inconnu')
    if any(p['ref'] not in raw[p['personne']][RAW_KIND[p['kind']]] for p in c['preuves']):
        why.append('preuve absente des listes')
    if not used and not any(p['personne'] == 'b' for p in c['preuves']):
        why.append('ne parle pas de MOI')
    need = SECTION_NEEDS.get(c['section'])
    if need and not any(f['famille'] in need for f in used):
        why.append('section sans le bon type de fait')
    if any(n in c['card'].lower() for n in names) or re.search(r"\b(il|elle|lui|ils|elles)\b", c['card'].lower()):
        why.append('troisième personne')
    limit = 12 if c['section'] == 'reve' else 10   # cartes courtes : 8 mots demandés, 10 tolérés (12 pour une scène de rêve)
    if len(c['card'].split()) > limit or len(c['reaction'].split()) > 14 or len(c['ouverture'].split()) > 13:   # icebreaker : 10 mots demandés
        why.append('trop long')
    cited = ' '.join(f['fait'] for f in used)
    if any(n not in cited for t in (c['card'], c['reaction'], c['ouverture'])
           for n in re.findall(r"\d+", re.sub(r"\btop \d\b", '', t.lower()))):   # "top 1" est une forme, pas une donnée
        why.append('chiffre hors des faits')
    if OFF_LIMITS.search(' '.join((c['card'], c['reaction'], c['ouverture']))):
        why.append('sujet interdit')
    if BANNED_PHRASES.search(c['card']):
        why.append('tournure interdite')
    names = {p['ref'] for f in used for p in f['preuves']} | set(re.findall(r"« ([^»]+) »", ' '.join(f['fait'] for f in used)))
    bare = c['card']
    for n in sorted(names, key=len, reverse=True):   # une virgule dans "Tyler, The Creator" ne compte pas
        bare = re.sub(re.escape(n), 'X', bare, flags=re.I)
    if bare.count(',') > 2:
        why.append('trop de virgules')
    grams = set()
    for t in (c['card'], c['ouverture']):
        words = re.findall(r"\w+", MARQUEURS.sub(' ', t.lower()))
        grams |= {' '.join(words[i:i + 5]) for i in range(len(words) - 4)}   # 5 mots : 4 attrapaient des faits ("banni de mes recos")
    if any(g in ' '.join(re.findall(r"\w+", e)) for e in EXEMPLES for g in grams):
        why.append("recopie un exemple")
    if c['section'] != 'reve':   # un contexte de vie cité (zumba, soirée, matin...) doit venir des faits de la carte
        ctx = {m.group(0).lower() for m in ACTIVITES.finditer(bare)}
        source = (cited + ' ' + ' '.join(p['ref'] for p in c['preuves'])).lower()
        if any(w not in source for w in ctx):
            why.append('contexte emprunté à un autre fait')
    for f in used:   # fidélité : un titre banni ne doit pas devenir "j'ai banni l'artiste"
        for p in f['preuves']:
            title = re.sub(r"\s*\([^)]*\)$", '', p['ref']).lower()
            if p['kind'] == 'banni' and 'banni' in c['card'].lower() and title not in c['card'].lower():
                why.append('généralise le fait')
    return why


def markers(c):
    return {m.group(0).lower() for m in MARQUEURS.finditer(c['card'])} - {'banni de mes recos'}


def opening(c):
    """Les deux premiers mots de la carte, sans les noms : deux cartes qui démarrent pareil se ressemblent."""
    return ' '.join(re.findall(r"[a-zà-ÿ']+", c['card'].lower())[:2])


def key(c):
    return hashlib.sha1('|'.join(sorted(c['faits']) + sorted(p['ref'] for p in c['preuves'])).encode()).hexdigest()[:12]


def explore(pa, pb, concerts):
    con = db.connect()
    raw = {'a': raw_lists('a', pa, con), 'b': raw_lists('b', pb, con)}
    facts = shortlist(commun(pa, pb, con) + debats(pa, pb) + moi(pa, pb) + horodatages(pa, pb, con) + insolite(pa, pb, raw))
    con.close()
    history = {'seen': [], 'cartes': [], **(json.loads(HISTORY.read_text()) if HISTORY.is_file() else {})}
    base = {'faits': [{'id': i, 'famille': f['famille'], 'fait': f['fait']} for i, f in facts.items()],
            'listes_brutes': {'TOI': raw['a'], 'MOI': raw['b']},
            'concerts_proches': [c['name'] for c in concerts][:8],
            'deja_vus': history['cartes'][-20:]}
    names = {pa['prenom'].lower(), pb['prenom'].lower()}
    seen = set(history['seen'])
    picked, rejected, used, cta, calls, written = [], [], set(), [], [], 0

    def prepare(c):
        header = SECTIONS[c['section']]
        if c['card'].lower().startswith(header.lower()):   # en-tête répété : on le retire plutôt que de jeter la carte
            c['card'] = c['card'][len(header):].lstrip(' :,.-')
        # pas d'article devant un artiste cité : "USHER", pas "l'USHER"
        for name in {p['ref'] for i in c['faits'] if i in facts for p in facts[i]['preuves'] if p['kind'] == 'artiste'}:
            c['card'] = re.sub(r"\b(?:l'|le |la )(?=" + re.escape(name) + r"\b)", '', c['card'], flags=re.I)
        # pas de point : on retire les points de fin de phrase, pas ceux des noms ("Mary J. Blige", "T.O.K")
        c['card'] = re.sub(r"(?<=[a-zà-ÿ0-9)»])\.(?=\s|$)", '', c['card']).strip()
        main = max((facts[i] for i in c['faits'] if i in facts), key=lambda f: f['force'], default=None)
        c.update(prompt=header, genre=main['genre'] if main else 'liste', force=main['force'] if main else 2,
                 rejet=check(c, facts, raw, names))
        return c

    def anchors(c):
        return set(c['faits']) | {p['ref'] for p in c['preuves']}

    def fits(c):
        """La carte trouve sa place dans le jeu : section pas encore pleine, fait inédit, débat d'un autre genre,
        début de phrase et marqueurs ("change mon avis"...) pas déjà pris."""
        same = [p for p in picked if p['section'] == c['section']]
        return (len(same) < PAR_SECTION[c['section']] and not anchors(c) & used and all(p['genre'] != c['genre'] for p in same)
                and all(opening(p) != opening(c) for p in picked) and not markers(c) & {m for p in picked for m in markers(p)})

    score = lambda c: c['surprise'] + min(c['force'], 3) - (3 if key(c) in seen else 0)  # noqa: E731
    # exactement 5 cartes : une écriture, puis au plus deux reprises des seules sections encore vides, avec la raison des rejets
    for attempt in range(3):
        todo = {s: n - sum(p['section'] == s for p in picked) for s, n in PAR_SECTION.items()}
        todo = {s: n for s, n in todo.items() if n > 0}
        if not todo:
            break
        payload = {**base, 'a_ecrire': todo}
        if attempt:
            payload['deja_choisies'] = [p['card'] for p in picked]
            payload['a_remplacer'] = [{'section': r['section'], 'card': r['card'], 'rejet': r['rejet']} for r in rejected[-6:]]
        schema = json.loads(json.dumps(SCHEMA))
        schema['properties']['cartes'].update(minItems=sum(todo.values()), maxItems=sum(todo.values()))
        out, m = llm(DATA_CARDS, json.dumps(payload, ensure_ascii=False), schema, max_tokens=4000, temperature=None,
                     model=CARDS_MODEL, effort=CARDS_EFFORT)
        calls.append(m)
        cta = cta or out['cta']
        written += len(out['cartes'])
        for c in sorted((prepare(c) for c in out['cartes']), key=score, reverse=True):
            if not c['rejet'] and not fits(c):
                c['rejet'] = ['ne trouve pas sa place dans le jeu']
            if c['rejet']:
                rejected.append(c)
                continue
            picked.append(c)
            used |= anchors(c)
    picked.sort(key=lambda c: list(SECTIONS).index(c['section']))
    for c in picked:   # casse exacte rendue aux seuls noms cités : tous les noms de la bibliothèque recasaient des mots courants
        cited = {p['ref'] for i in c['faits'] if i in facts for p in facts[i]['preuves'] if p['kind'] in ('artiste', 'album', 'playlist')}
        cited = sorted(cited | {p['ref'] for p in c['preuves']}, key=len, reverse=True)
        for f in ('card', 'reaction', 'ouverture'):
            c[f] = fix_case(c[f], cited)
        c['faits_texte'] = [facts[i]['fait'] for i in c['faits'] if i in facts]
    seen |= {key(c) for c in picked}
    HISTORY.write_text(json.dumps({'seen': sorted(seen)[-300:], 'cartes': (history['cartes'] + [c['card'] for c in picked])[-40:]},
                                  ensure_ascii=False, indent=1), encoding='utf-8')
    metrics = {'secondes': round(sum(m['secondes'] for m in calls), 1), 'cout_usd': round(sum(m['cout_usd'] or 0 for m in calls), 4),
               'appels': len(calls)}
    return {'insights': picked, 'reserve': [], 'rejetes': rejected, 'cta': targets(cta, pa, pb, concerts), 'nb_proposes': written, 'nb_faits': len(facts)}, metrics
