"""Exploration quasi agentique : le LLM lit les deux dossiers complets et propose ses propres insights,
le code vérifie chaque preuve, puis classe et fait tourner ce qui a déjà été montré.

A = l'utilisatrice qui lit (Nawilo). B = la personne découverte : ses cartes sont écrites par B au "je", adressées à A en "tu".
"""
import hashlib
import json
import re
from pathlib import Path

from features import stats
from insights import llm, fix_case

COLS = ('titre', 'artiste', 'album', 'annee', 'popularite', 'volume', 'bpm')
# Chaque appel fouille un angle différent, en parallèle : un seul gros appel sur tout le dossier rendait 5 insights génériques.
FOCUS = ["decouverte : ce que LUI_OU_ELLE peut faire découvrir à TOI. Des artistes, albums ou titres qu'il ou elle garde en favori, en top ou en playlist, absents chez TOI, en partant d'un goût que TOI a déjà",
         "ecart : le même artiste vu par deux portes différentes. Un album que l'un garde en entier et que l'autre ignore, des titres différents du même artiste, une époque différente du même artiste",
         "moment : les moments et rituels d'écoute comparés. Périodes de la journée (stats.periodes_pct), réécoute (stats.reecoute_ratio), découvertes, Flow : quand et comment chacun écoute",
         "habitude : la signature sonore traduite en mode de vie. Époques, volume, tempo, tubes ou niche (bloc signature), ce que ça dit du quotidien de LUI_OU_ELLE face à TOI"]
# Les cartes ressemblent aux prompts Hinge : une question imposée en en-tête, la réponse écrite par LUI_OU_ELLE.
PROMPTS = {'decouverte': ["Laisse-moi te convertir à", "Change mon avis sur"],
           'ecart': ["On va s'embrouiller sur", "Mon avis controversé"],
           'moment': ["Toi et moi, pas à la même heure", "Mon rituel d'écoute"],
           'habitude': ["Red flag ou green flag ?", "Ce que mes écoutes disent de moi"],
           'commun': ["Le son sur lequel on va s'entendre"]}
HISTORY = Path(__file__).parent / 'data' / 'history.json'


def dossier(p):
    """Le profil réel en entier, sous une forme compacte et citable : table des titres (une fois), toutes les playlists
    avec tous leurs ids, favoris, top perso, statistiques cumulées, Flow. Que des déductions : ni recherche, ni horodatage, ni paroles."""
    s = stats(p)
    ids = lambda tids: [str(t) for t in tids if t in p['tracks']]  # noqa: E731
    return {
        'prenom': p['prenom'], 'age': p['age'],
        'colonnes_titres': list(COLS),
        'titres': {str(tid): [round(t[k], 1 if k != 'popularite' else 2) if isinstance(t.get(k), float) else (t.get(k) or None) for k in COLS]
                   for tid, t in p['tracks'].items()},
        'playlists': [{'titre': pl['titre'], 'titres': ids(pl['titres'])} for pl in p['playlists']],
        'favoris': {'titres': ids(p['favoris']['titres']), 'albums': p['favoris']['albums'], 'artistes': p['favoris']['artistes']},
        'top_perso': {'titres': ids(p['top_perso']['titres']), 'artistes': p['top_perso']['artistes']},
        'flow': p['flow'],
        'signature': signature(p),
        'stats': {k: s[k] for k in ('mois_couverts', 'minutes_par_mois', 'moyenne_globale_minutes', 'reecoute_ratio',
                                    'top_artistes_minutes', 'genres_pct', 'moods_pct', 'periodes_pct', 'decouvertes', 'fandom')},
    }


def signature(p):
    """Médianes de la bibliothèque : de quoi parler de mode de vie (époque, volume, tempo) sans montrer l'historique brut."""
    from statistics import median
    ts = list(p['tracks'].values())
    years = [int(t['annee']) for t in ts if str(t.get('annee') or '').isdigit()]
    vol = [t['volume'] for t in ts if isinstance(t.get('volume'), (int, float))]
    bpm = [t['bpm'] for t in ts if isinstance(t.get('bpm'), (int, float)) and t['bpm'] > 0]   # 0 = tempo inconnu
    dec = {}
    for y in years:
        dec[f"{y // 10 * 10}s"] = dec.get(f"{y // 10 * 10}s", 0) + 1
    return {'nb_titres': len(ts), 'annee_mediane': median(years) if years else None,
            'part_avant_2015_pct': round(100 * sum(y < 2015 for y in years) / len(years)) if years else None,
            'decennies_pct': {k: round(100 * v / len(years)) for k, v in sorted(dec.items())} if years else {},
            'volume_median_db': round(median(vol), 1) if vol else None,
            'tempo_median_bpm': round(median(bpm)) if bpm else None,
            'part_rapide_pct': round(100 * sum(b >= 120 for b in bpm) / len(bpm)) if bpm else None}


def _tracks(d):
    return [{'id': tid, **dict(zip(COLS, row))} for tid, row in d['titres'].items()]


SYSTEM = """Tu écris les Data Cards d'une appli de rencontre branchée sur Deezer.
Tu reçois les dossiers d'écoute COMPLETS de deux personnes : chaque titre de leur bibliothèque (table "titres" : id -> ligne dont
les colonnes sont dans "colonnes_titres"), chaque playlist avec tous ses titres, leurs favoris, leur top perso, leurs stats cumulées,
leur Flow et leur "signature" (médianes d'époque, de volume, de tempo). "croisements" donne des intersections déjà calculées.
TOI est l'utilisatrice qui lit l'écran. LUI_OU_ELLE est la personne dont elle regarde le profil.

Une Data Card est un cadre du profil, comme un prompt Hinge, qui croise les deux dossiers pour mieux cerner LUI_OU_ELLE.
Elle ne s'arrête PAS à ce qu'ils ont en commun : elle montre ce qui les SINGULARISE. Ce que l'un peut faire découvrir à
l'autre sur un artiste, un album que l'un adore et que l'autre zappe, des moments d'écoute différents (l'un écoute avant de
dormir, l'autre en se levant), une habitude qui dit quelque chose du quotidien ("écoute tout le temps la même musique").
Le but : que TOI ait envie de réagir tout de suite, par une blague ou une accroche.

Pour chaque carte :
- "type" : decouverte, ecart, moment, habitude ou commun (commun : une seule carte au plus, et seulement si l'objet partagé est rare).
- "prompt" : l'en-tête de la carte, choisi dans la liste de son type :
  decouverte : "Laisse-moi te convertir à" | "Change mon avis sur"
  ecart : "On va s'embrouiller sur" | "Mon avis controversé"
  moment : "Toi et moi, pas à la même heure" | "Mon rituel d'écoute"
  habitude : "Red flag ou green flag ?" | "Ce que mes écoutes disent de moi"
  commun : "Le son sur lequel on va s'entendre"
- "card" : la réponse, écrite PAR LUI_OU_ELLE, à la première personne, adressée à TOI. "je" = LUI_OU_ELLE, "tu" = TOI,
  "on" = les deux. Jamais de il, elle ou lui (même pour un artiste : nomme-le), jamais leurs prénoms.
  C'est un HOT TAKE façon tweet : court, gen-z, un peu provocant, le genre de phrase qu'on capture pour la poster.
  Un avis tranché sur la musique, un défi, une pique taquine sur les goûts de TOI, qui donne envie de répondre "euh non".
  Elle cite au moins un objet précis (artiste, album, titre, playlist) ou un moment précis de la journée.
  18 mots MAX (compte-les : au-delà, la carte est jetée). Aucun chiffre sauf une année.
  Registre : minuscules, "jsp", "frr", "askip", "c'est un red flag", "je mourrai sur cette colline", "aucun débat", "dis-moi que".
  Formes possibles (n'en reprends jamais les mots tels quels) :
  "<album> de <artiste> > tout ce que t'as en favori. aucun débat."
  "si t'as jamais écouté <titre> en entier, on peut pas être ensemble frr"
  "<artiste> <année> > <artiste> <autre année> et je mourrai sur cette colline"
  "toi c'est le matin, moi la nuit. red flag ou complémentarité ?"
  La provocation vise les GOÛTS MUSICAUX, jamais la personne : pas d'insulte, pas de moquerie sur le physique, l'âge,
  l'origine, le genre, la religion, l'argent ou la santé.
- "reaction" : la réplique que TOI peut envoyer en un tap pour relever le défi, aussi courte et taquine. Écrite par TOI :
  "je" = TOI, "tu" = LUI_OU_ELLE. 15 mots max.
- "constat" : le fait brut, neutre, une phrase.
- "preuves" : TOUTES les données citées, avec la référence exacte :
  {"kind": "titre", "personne": "a|b", "ref": "<id du titre>"}
  {"kind": "playlist", "personne": "a|b", "ref": "<nom exact de la playlist>"}
  {"kind": "artiste", "personne": "a|b", "ref": "<nom exact>"}
  {"kind": "album", "personne": "a|b", "ref": "<titre exact>"}
  {"kind": "stat", "personne": "a|b", "ref": "<chemin exact, ex. stats.periodes_pct.NIGHT, stats.reecoute_ratio ou signature.annee_mediane>", "valeur": <valeur exacte>}
  {"kind": "concert", "personne": "b", "ref": "<nom exact du concert dans concerts_proches>"}
  "personne" vaut "a" pour TOI et "b" pour LUI_OU_ELLE. Une carte qui compare cite les deux.
- "surprise" : de 1 (attendu) à 5 (personne n'y aurait pensé).

Interdit : les cartes bâties seulement sur les humeurs ou les genres (happy, party, chill, rap...), elles valent pour tout le monde.
Interdit : le générique ("goûts variés", "ça peut matcher", "même énergie"). Pas de score de compatibilité.

Ajoute 3 call to action qui renvoient vers Deezer (type mix, concert, album ou abonnement), sur des artistes, albums ou
concerts réellement présents dans l'entrée.

Ton : gen-z, twitter, provocant mais complice, phrases en minuscules. Pas d'emoji, pas de tiret cadratin, pas de flatterie. Ne cite pas de paroles de chansons.
N'invente rien : chaque fait doit avoir sa preuve. Ne déduis jamais santé, religion, orientation, origine ou argent.
Ne refais PAS les angles listés dans "deja_vus", même reformulés.
Produis au moins 6 cartes. Français."""

SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['insights', 'cta'],
    'properties': {
        'insights': {'type': 'array', 'minItems': 6, 'items': {
            'type': 'object', 'additionalProperties': False,
            'required': ['type', 'prompt', 'constat', 'card', 'reaction', 'preuves', 'surprise'],
            'properties': {
                'type': {'type': 'string', 'enum': list(PROMPTS)},
                'prompt': {'type': 'string', 'enum': [x for v in PROMPTS.values() for x in v]},
                'constat': {'type': 'string'}, 'card': {'type': 'string'}, 'reaction': {'type': 'string'},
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
    tracks = _tracks(d)
    if p['kind'] == 'titre':
        return any(str(t['id']) == ref for t in tracks)
    if p['kind'] == 'playlist':
        return ref in {pl['titre'].lower() for pl in d['playlists'] if pl['titre']}
    if p['kind'] == 'artiste':
        st_ = d['stats']
        names = {t['artiste'] for t in tracks if t.get('artiste')} | set(d['favoris']['artistes']) | set(d['top_perso']['artistes']) \
            | set(st_['top_artistes_minutes']) | {x['artiste'] for x in st_['decouvertes']} | {x['artiste'] for x in st_['fandom']}
        return ref in {n.lower() for n in names if n}
    if p['kind'] == 'album':
        return ref in {t['album'].lower() for t in tracks if t.get('album')} | {a.lower() for a in d['favoris']['albums'] if a}
    if p['kind'] == 'stat':
        node = d
        for k in p['ref'].split('.'):
            if isinstance(node, list) and k.isdigit() and int(k) < len(node):
                node = node[int(k)]
            elif isinstance(node, dict) and k in node:
                node = node[k]
            else:
                return False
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


MOOD_ONLY = ('stats.moods_pct', 'stats.genres_pct')
# la provocation porte sur la musique : ces sujets visent la personne et font jeter la carte
OFF_LIMITS = re.compile(r"\b(carte bancaire|argent|fric|thune|salaire|riche|pauvre|gros|grosse|moche|vieux|vieille|âge|religion|"
                        r"dieu|origine|pays|race|malade|santé|poids|physique|régime)\b", re.I)


def library_artists(d):
    st = d['stats']
    return {n.lower() for n in ({t['artiste'] for t in _tracks(d) if t.get('artiste')} | set(d['favoris']['artistes'])
            | set(d['top_perso']['artistes']) | set(st['top_artistes_minutes']) | {x['artiste'] for x in st['fandom']}) if n}


def anchors(i):
    """Ce sur quoi repose la carte : objets cités et chemins de stats. Deux cartes qui partagent un ancrage disent la même chose."""
    return {f"{p['kind']}:{str(p['ref']).lower()}" for p in i['preuves'] if p['kind'] != 'stat'} | \
        {str(p['ref']).split('.')[1] if p['ref'].count('.') else p['ref'] for p in i['preuves'] if p['kind'] == 'stat'}


def rank(valid, dossiers, seen, seen_refs=frozenset(), n=6):
    """Score = surprise + niche + croisement des deux dossiers, puis sélection gloutonne : deux cartes au plus par type,
    une seule "commun", jamais deux cartes sur le même ancrage."""
    pop = {str(t['id']): t.get('popularite') or 1 for d in dossiers.values() for t in _tracks(d)}
    def score(i):
        niche = any(p['kind'] == 'titre' and pop.get(p['ref'], 1) < 0.35 for p in i['preuves'])
        both = len({p['personne'] for p in i['preuves']}) == 2
        reused = any(r in seen_refs for r in refs(i))
        return i['surprise'] + (1 if niche else 0) + (0.5 if both else 0) - (3 if key(i) in seen else 0) - (2 if reused else 0)
    picked = []
    for i in sorted(valid, key=score, reverse=True):
        same_type = sum(p['type'] == i['type'] for p in picked)
        if len(picked) == n or same_type >= (1 if i['type'] == 'commun' else 2) or any(anchors(i) & anchors(p) for p in picked):
            continue
        picked.append(i)
    return picked


def explore(pa, pb, concerts, croisements=None):
    dossiers = {'a': dossier(pa), 'b': dossier(pb)}
    history = {'seen': [], 'constats': [], 'refs': [], **(json.loads(HISTORY.read_text()) if HISTORY.is_file() else {})}
    shared = sorted(set(dossiers['a']['titres']) & set(dossiers['b']['titres']))
    user = json.dumps({'TOI': dossiers['a'], 'LUI_OU_ELLE': dossiers['b'],
                       'croisements': {**{k: v for k, v in (croisements or {}).items() if k != 'concerts'}, 'titres_en_commun': shared},
                       'concerts_proches': [{'nom': c['name'], 'ville': c.get('cityName'), 'date': (c.get('startDate') or '')[:10]}
                                            for c in concerts],
                       'deja_vus': history['constats'][-30:]}, ensure_ascii=False)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(len(FOCUS)) as ex:
        runs = list(ex.map(lambda f: llm(SYSTEM + "\nAngle à fouiller en priorité pour cet appel : " + f + ".", user, SCHEMA,
                                         max_tokens=6000, temperature=0.9), FOCUS))
    out = {'insights': [i for o, _ in runs for i in o['insights']], 'cta': runs[0][0]['cta']}
    metrics = {'secondes': max(m['secondes'] for _, m in runs), 'cout_usd': round(sum(m['cout_usd'] or 0 for _, m in runs), 4), 'appels': len(runs)}
    names_ab = {dossiers[k]['prenom'].lower() for k in 'ab'}
    a_arts = library_artists(dossiers['a'])
    valid, rejected = [], []
    for ins in out['insights']:
        bad = [p for p in ins['preuves'] if not check(p, dossiers, concerts)]
        card = ins['card'].lower()
        # la carte est écrite par LUI_OU_ELLE au "je" : un prénom ou un il/elle/lui trahit la troisième personne
        named = any(n in card for n in names_ab) or bool(re.search(r"\b(il|elle|lui|ils|elles)\b", ins['card'].lower()))
        stats_only = all(p['kind'] == 'stat' and str(p['ref']).startswith(MOOD_ONLY) for p in ins['preuves'])  # humeurs seules : vaut pour tous
        if ins['prompt'] not in PROMPTS[ins['type']]:
            ins['prompt'] = PROMPTS[ins['type']][0]
        too_long = len(ins['card'].split()) > 22 or len(ins['reaction'].split()) > 18
        off = bool(OFF_LIMITS.search(ins['card'] + ' ' + ins['reaction']))
        # une découverte n'en est pas une si TOI a déjà l'artiste proposé
        known = ins['type'] == 'decouverte' and any(p['kind'] == 'artiste' and p['personne'] == 'b' and str(p['ref']).lower() in a_arts
                                                    for p in ins['preuves'])
        raw_number = bool(re.search(r"\d", re.sub(r"\b(19|20)\d\d\b", '', ins['card'])))  # seule une année est permise
        (rejected if (bad or not ins['preuves'] or named or stats_only or too_long or raw_number or off or known or not ins['reaction'].strip()) else valid).append(
            {**ins, 'preuves_rejetees': bad})
    picked = rank(valid, dossiers, set(history['seen']), frozenset(history['refs']))
    # casse exacte rendue aux seuls noms cités en preuve : tous les noms de la bibliothèque recasaient des mots courants ("Pari")
    for i in picked:
        rows = {str(t['id']): t for d in dossiers.values() for t in _tracks(d)}
        cited = {str(p['ref']) for p in i['preuves'] if p['kind'] in ('artiste', 'album', 'playlist')}
        cited |= {x for p in i['preuves'] if p['kind'] == 'titre' for x in (rows.get(str(p['ref'])) or {}).values()
                  if isinstance(x, str) and len(x) > 2 and not x.isdigit()}   # titre, artiste et album des titres cités
        cited = sorted(cited, key=len, reverse=True)
        for f in ('card', 'reaction'):
            i[f] = fix_case(i[f], cited)
    seen = set(history['seen']) | {key(i) for i in picked}
    if len(seen) > 200:  # tout a été vu : on repart de zéro
        seen = {key(i) for i in picked}
    history = {'seen': sorted(seen), 'constats': (history['constats'] + [i['constat'] for i in picked])[-60:],
               'refs': sorted(set(history['refs']) | {r for i in picked for r in refs(i)})[-150:]}
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'insights': picked, 'rejetes': rejected, 'cta': out['cta'], 'nb_proposes': len(out['insights'])}, metrics
