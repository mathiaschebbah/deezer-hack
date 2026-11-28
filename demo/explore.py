"""Exploration quasi agentique : le LLM lit les deux dossiers complets et propose ses propres insights,
le code vérifie chaque preuve, puis classe et fait tourner ce qui a déjà été montré.

A = l'utilisatrice (la lectrice, "tu"), B = la personne qu'elle découvre.
"""
import hashlib
import json
import re
from pathlib import Path

from insights import llm, fix_case

HISTORY = Path(__file__).parent / 'data' / 'history.json'


def dossier(me, audio):
    """Tout le profil, sous une forme compacte et citable (ids, titres exacts, chemins de stats)."""
    s = me['usageStats']['lastMonth']
    total = sum(p['listenedMinutes'] for p in s['mostStreamedPeriods']) or 1
    playlists = []
    for e in me['playlists']['edges']:
        pl = e['node']
        tracks = []
        for t in pl['tracks']['edges']:
            n, a = t['node'], audio.get(t['node']['id'], {})
            tracks.append({'id': n['id'], 'titre': n['title'], 'artiste': n['contributors']['edges'][0]['node']['name'],
                           'album': n['album']['displayTitle'], 'annee': (n.get('releaseDate') or '')[:4],
                           'popularite': n.get('popularity'), 'lufs': a.get('lufs'), 'tempo': a.get('tempo_bpm')})
        playlists.append({'titre': pl['title'], 'titres': tracks})
    return {
        'prenom': me['user']['name'], 'age': me.get('age'), 'playlists': playlists,
        'albums_favoris': [e['node']['displayTitle'] for e in me['favorites']['albums']['edges']],
        'artistes_favoris': [e['node']['name'] for e in me['favorites']['artists']['edges']],
        'stats': {'minutes_mois': s['listenedMinutes'], 'moyenne_globale_minutes': s['globalAverageListenedMinutes'],
                  'streams': s['nbStreams'], 'titres_distincts': s['nbStreamedTracks'],
                  'moods_pct': {m['mood']: m['totalPercentage'] for m in s['mostStreamedMoods']},
                  'periodes_pct': {p['period']: round(100 * p['listenedMinutes'] / total) for p in s['mostStreamedPeriods']},
                  'genres_minutes': {g['genre']: g['listenedMinutes'] for g in s.get('mostStreamedGenres', [])},
                  'decouvertes': [{'artiste': d['artist']['name'], 'date': d['discoveryDate']} for d in s['discoveredArtists']],
                  'fandom': {'artiste': s['fandom']['artist']['name'], 'rang': s['fandom']['rankInFanbase'],
                             'fans_total': s['fandom']['totalFans']}},
    }


SYSTEM = """Tu es l'explorateur musical d'une appli de rencontre branchée sur Deezer.
Tu reçois les dossiers d'écoute complets de deux personnes. TOI est l'utilisatrice qui lit l'écran : tu lui parles en "tu".
LUI_OU_ELLE est la personne qu'elle découvre : tu en parles avec ses pronoms (champ "pronoms"). Ne confonds jamais les deux :
un fait du dossier TOI se dit avec "tu", un fait du dossier LUI_OU_ELLE avec il ou elle.
Fouille TOUT : noms de playlists, titres, artistes, albums, années de sortie, popularité, volume (lufs) et tempo par titre,
favoris, découvertes datées, moods, horaires, genres, fandom. Croise les deux dossiers.

Cherche ce qui est spécifique et surprenant, pas l'évident : une playlist au nom révélateur, un artiste de niche,
un écart d'époque, le même artiste par deux portes différentes, un rituel d'écoute, un contraste de volume entre deux moments,
ce que l'un peut faire découvrir à l'autre. Évite le générique ("aime la musique", "a des goûts variés").

Pour chaque insight :
- "type" : singularite, pont, contraste, ouverture ou detail.
- "sujet" : b (un fait sur LUI_OU_ELLE) ou duo (un fait qui croise les deux dossiers).
- "constat" : le fait brut, neutre, une phrase.
- "titre" : accroche de 2 à 5 mots.
- "card" : ce que TOI lit sur le profil de LUI_OU_ELLE. "tu" = TOI (jamais son prénom), il ou elle = LUI_OU_ELLE.
  Exemple de forme : "il lance X au taf, toi tu gardes ça pour tes nuits." 18 mots max, sans chiffre brut.
- "question" : ce que TOI écrit à LUI_OU_ELLE. "je" = TOI, "tu" = LUI_OU_ELLE. 22 mots max, finit par "?".
- "preuves" : TOUTES les données citées, avec la référence exacte :
  {"kind": "titre", "personne": "a|b", "ref": "<id du titre>"}
  {"kind": "playlist", "personne": "a|b", "ref": "<nom exact de la playlist>"}
  {"kind": "artiste", "personne": "a|b", "ref": "<nom exact>"}
  {"kind": "album", "personne": "a|b", "ref": "<titre exact>"}
  {"kind": "stat", "personne": "a|b", "ref": "<chemin exact sous stats, ex. stats.moods_pct.chill>", "valeur": <valeur exacte>}
  {"kind": "concert", "personne": "b", "ref": "<nom exact du concert dans concerts_proches>"}
  "personne" vaut "a" pour TOI et "b" pour LUI_OU_ELLE.
- "surprise" : de 1 (attendu) à 5 (personne n'y aurait pensé).

Ajoute 3 call to action qui renvoient vers Deezer (type mix, concert, album ou abonnement), sur des artistes, albums ou
concerts réellement présents dans l'entrée.

Ton : pote chaleureuse et taquine, gen-z façon twitter et appli de rencontre, phrases en minuscules, "lowkey", "green flag",
"ça valide" quand ça sonne juste. Pas d'emoji, pas de tiret cadratin, pas de flatterie. Ne cite pas de paroles de chansons.
N'invente rien : chaque fait doit avoir sa preuve. Ne déduis jamais santé, religion, orientation, origine ou argent.
Ne refais PAS les angles listés dans "deja_vus", même reformulés : trouve d'autres titres, playlists ou stats.
Produis 15 insights variés. Français."""

SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['insights', 'cta'],
    'properties': {
        'insights': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False,
            'required': ['type', 'sujet', 'constat', 'titre', 'card', 'question', 'preuves', 'surprise'],
            'properties': {
                'type': {'type': 'string', 'enum': ['singularite', 'pont', 'contraste', 'ouverture', 'detail']},
                'sujet': {'type': 'string', 'enum': ['b', 'duo']},
                'constat': {'type': 'string'}, 'titre': {'type': 'string'}, 'card': {'type': 'string'}, 'question': {'type': 'string'},
                'surprise': {'type': 'integer'},
                'preuves': {'type': 'array', 'items': {
                    'type': 'object', 'additionalProperties': False, 'required': ['kind', 'personne', 'ref', 'valeur'],
                    'properties': {'kind': {'type': 'string', 'enum': ['titre', 'playlist', 'artiste', 'album', 'stat', 'concert']},
                                   'personne': {'type': 'string', 'enum': ['a', 'b']}, 'ref': {'type': 'string'},
                                   'valeur': {'type': ['string', 'number', 'null']}}}}}}},
        'cta': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False, 'required': ['type', 'texte'],
            'properties': {'type': {'type': 'string', 'enum': ['mix', 'concert', 'album', 'abonnement']}, 'texte': {'type': 'string'}}}},
    },
}


def check(p, dossiers, concerts=()):
    """Vrai si la preuve existe vraiment dans le dossier de la personne citée."""
    d, ref = dossiers.get(p['personne']), str(p['ref']).strip().lower()
    if p['kind'] == 'concert':
        return any(c['name'].lower() == ref for c in concerts)
    if not d or not ref:
        return False
    tracks = [t for pl in d['playlists'] for t in pl['titres']]
    if p['kind'] == 'titre':
        return any(t['id'] == ref for t in tracks)
    if p['kind'] == 'playlist':
        return any(pl['titre'].lower() == ref for pl in d['playlists'])
    if p['kind'] == 'artiste':
        names = {t['artiste'] for t in tracks} | set(d['artistes_favoris']) | {x['artiste'] for x in d['stats']['decouvertes']} \
            | {d['stats']['fandom']['artiste']}
        return ref in {n.lower() for n in names}
    if p['kind'] == 'album':
        return ref in {t['album'].lower() for t in tracks} | {a.lower() for a in d['albums_favoris']}
    if p['kind'] == 'stat':
        node = d
        for k in p['ref'].split('.'):
            if not isinstance(node, dict) or k not in node:
                return False
            node = node[k]
        v = p.get('valeur')
        if isinstance(node, (int, float)) and isinstance(v, (int, float)):
            return abs(node - v) <= max(1, 0.05 * abs(node))
        return v is None or str(v).strip().lower() == str(node).strip().lower()
    return False


def refs(ins):
    """Titres, playlists et albums cités : ce qui fait l'angle d'un insight (un artiste seul est trop large)."""
    return {f"{p['kind']}:{str(p['ref']).lower()}" for p in ins['preuves'] if p['kind'] in ('titre', 'playlist', 'album')}


def key(ins):
    refs = sorted(f"{p['kind']}:{p['personne']}:{str(p['ref']).lower()}" for p in ins['preuves'])
    return hashlib.sha1((ins['type'] + '|' + '|'.join(refs)).encode()).hexdigest()[:12]


def rank(valid, dossiers, seen, seen_refs=frozenset(), n=6):
    """Score = surprise + bonus de niche (titre peu populaire cité), puis sélection gloutonne qui varie les types."""
    pop = {t['id']: t.get('popularite') or 1 for d in dossiers.values() for pl in d['playlists'] for t in pl['titres']}
    def score(i):
        niche = any(p['kind'] == 'titre' and pop.get(p['ref'], 1) < 0.35 for p in i['preuves'])
        reused = any(r in seen_refs for r in refs(i))
        return i['surprise'] + (1 if niche else 0) + (0.5 if i['sujet'] == 'duo' else 0) - (3 if key(i) in seen else 0) - (2 if reused else 0)
    pool, picked = sorted(valid, key=score, reverse=True), []
    while pool and len(picked) < n:
        best = max(pool, key=lambda i: score(i) - 1.5 * sum(p['type'] == i['type'] for p in picked))
        picked.append(best)
        pool.remove(best)
    return picked


def explore(me_a, me_b, audio, concerts, pronoms=('elle', 'il')):
    dossiers = {'a': dossier(me_a, audio), 'b': dossier(me_b, audio)}
    history = {'seen': [], 'constats': [], 'refs': [], **(json.loads(HISTORY.read_text()) if HISTORY.is_file() else {})}
    user = json.dumps({'TOI': {**dossiers['a'], 'pronoms': pronoms[0]}, 'LUI_OU_ELLE': {**dossiers['b'], 'pronoms': pronoms[1]},
                       'concerts_proches': [
        {'nom': c['name'], 'ville': c['cityName'], 'date': c['startDate'][:10]} for c in concerts],
        'deja_vus': history['constats'][-30:]}, ensure_ascii=False)
    out, metrics = llm(SYSTEM, user, SCHEMA, max_tokens=7000, temperature=0.9)
    reader = dossiers['a']['prenom'].lower()
    valid, rejected = [], []
    for ins in out['insights']:
        bad = [p for p in ins['preuves'] if not check(p, dossiers, concerts)]
        named = reader in (ins['card'] + ins['titre']).lower()
        wrong = {'il': 'elle', 'elle': 'il'}[pronoms[1]]  # la card parle de LUI_OU_ELLE : l'autre pronom trahit une confusion
        named = named or bool(re.search(rf"\b{wrong}\b", ins['card'].lower()))
        (rejected if (bad or not ins['preuves'] or named or not ins['question'].strip().endswith('?')) else valid).append(
            {**ins, 'preuves_rejetees': bad})
    picked = rank(valid, dossiers, set(history['seen']), frozenset(history['refs']))
    names = sorted({t['artiste'] for d in dossiers.values() for pl in d['playlists'] for t in pl['titres']}
                   | {t['album'] for d in dossiers.values() for pl in d['playlists'] for t in pl['titres']}
                   | {pl['titre'] for d in dossiers.values() for pl in d['playlists']} | {'Deezer'}, key=len, reverse=True)
    for i in picked + out['cta']:
        for f in ('card', 'question', 'titre', 'texte'):
            if f in i:
                i[f] = fix_case(i[f], names)
    seen = set(history['seen']) | {key(i) for i in picked}
    if len(seen) > 200:  # tout a été vu : on repart de zéro
        seen = {key(i) for i in picked}
    history = {'seen': sorted(seen), 'constats': (history['constats'] + [i['constat'] for i in picked])[-60:],
               'refs': sorted(set(history['refs']) | {r for i in picked for r in refs(i)})[-150:]}
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'insights': picked, 'rejetes': rejected, 'cta': out['cta'], 'nb_proposes': len(out['insights'])}, metrics
