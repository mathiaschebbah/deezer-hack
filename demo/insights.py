"""Features -> (LLM) qualification par situation de vie -> (LLM) Data Cards, icebreakers, call to action.

Le code fixe les étiquettes possibles et vérifie chaque preuve citée : le LLM choisit et formule, il n'invente pas de fait.
"""
import json
import os
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).parent
SITUATIONS = json.loads((ROOT / 'situations.json').read_text(encoding='utf-8'))
URL = 'https://openrouter.ai/api/v1/chat/completions'
MODEL = os.environ.get('INSIGHTS_MODEL', 'anthropic/claude-haiku-5.5')  # bench du 28/11 : meilleur compromis fidélité et latence


def api_key():
    key = os.environ.get('OPENROUTER_API_KEY', '')
    env = ROOT.parent / 'starter' / '.env'
    if not key and env.is_file():
        key = next((l.split('=', 1)[1].strip() for l in env.read_text(encoding='utf-8').splitlines()
                    if l.startswith('OPENROUTER_API_KEY=')), '')
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY manquante (variable d'environnement ou starter/.env)")
    return key


def llm(system, user, schema, max_tokens=3000):
    body = {'model': MODEL, 'temperature': 0.5, 'max_tokens': max_tokens, 'usage': {'include': True},
            'reasoning': {'enabled': False},  # sinon le modèle épuise les tokens à réfléchir et ne répond rien
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'out', 'strict': True, 'schema': schema}}}
    req = Request(URL, data=json.dumps(body).encode(), method='POST',
                  headers={'Authorization': 'Bearer ' + api_key(), 'Content-Type': 'application/json'})
    t = time.time()
    with urlopen(req, timeout=90) as r:
        res = json.load(r)
    text = res['choices'][0]['message']['content']
    return json.loads(text[text.find('{'):text.rfind('}') + 1]), {
        'secondes': round(time.time() - t, 1), 'cout_usd': res.get('usage', {}).get('cost')}


def flat_keys(d, prefix=''):
    keys = set()
    for k, v in d.items():
        p = f'{prefix}.{k}' if prefix else k
        keys.add(p)
        if isinstance(v, dict):
            keys |= flat_keys(v, p)
    return keys


QUALIFY_SYSTEM = """Tu qualifies les habitudes d'écoute d'une personne pour une appli de rencontre.
Tu reçois ses features chiffrées (déjà calculées) et un index de situations de vie.
Pour chaque situation de l'index :
- choisis UNE étiquette parmi celles proposées, ou "inconnu" si les features ne permettent pas de trancher ;
- cite dans "preuves" les clés exactes des features qui la justifient (ex. "contextes.trajet.lufs", "habitudes.reecoute_ratio") ;
- donne une confiance : haute, moyenne ou basse.
Repères : LUFS au-dessus de -10 = son fort, en dessous de -16 = très calme. sub_pct au-dessus de 40 = basses lourdes.
reecoute_ratio au-dessus de 2,5 = réécoute beaucoup. minutes_vs_moyenne au-dessus de 1,3 = écoute beaucoup.
N'utilise que les features fournies."""


def qualify(feat):
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['labels'], 'properties': {'labels': {
        'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                                   'required': ['situation', 'etiquette', 'preuves', 'confiance'],
                                   'properties': {'situation': {'type': 'string', 'enum': [s['id'] for s in SITUATIONS]},
                                                  'etiquette': {'type': 'string'}, 'preuves': {'type': 'array', 'items': {'type': 'string'}},
                                                  'confiance': {'type': 'string', 'enum': ['haute', 'moyenne', 'basse']}}}}}}
    user = 'Index :\n' + json.dumps(SITUATIONS, ensure_ascii=False) + '\n\nFeatures :\n' + json.dumps(feat, ensure_ascii=False)
    out, metrics = llm(QUALIFY_SYSTEM, user, schema)
    allowed = {s['id']: set(s['etiquettes']) | {'inconnu'} for s in SITUATIONS}
    keys = flat_keys(feat)
    kept, rejected = [], []
    for lab in out['labels']:
        ok_label = lab['etiquette'] in allowed.get(lab['situation'], set())
        lab['preuves'] = [p for p in lab['preuves'] if p in keys]
        if ok_label and lab['etiquette'] != 'inconnu' and lab['preuves']:
            kept.append(lab)
        else:
            rejected.append(lab)
    return kept, rejected, metrics


WRITE_SYSTEM = """Tu écris les textes d'une appli de rencontre qui lit les écoutes Deezer de deux personnes, A et B, qui ne se connaissent pas.

Ta voix, inspirée d'Alma : une pote chaleureuse, curieuse, taquine avec tact, drôle par la situation. Ton gen-z,
façon twitter et appli de rencontre : phrases qui commencent en minuscules, français courant et décontracté.
Les prénoms, artistes, albums, genres de Deezer et lieux gardent leur casse exacte : Léa, Aya Nakamura, Discovery, Paris.
Tu peux glisser "lowkey", "green flag", "ça valide", "on en parle ?", "le vibe" quand ça sonne juste, sans en mettre partout.
Pas de parler "street" forcé, pas de flatterie, pas d'emoji, pas de hashtag, jamais de tiret cadratin. Une vanne reste courte.

Ce que tu écris :
- cards_a et cards_b : le profil de A est lu par B, et inversement. Pour chaque personne, 4 cards courtes (16 mots max) :
  2 cards sur ce qui la singularise dans le duo (situations de vie et singularites_x),
  2 cards "ce qu'elle ou il peut t'apprendre", tirées de x_peut_ouvrir_y : nomme le style et l'artiste porte d'entrée
  (ex. "elle peut t'introduire au r&b, en commençant par aya nakamura"). S'il n'y a qu'une ouverture, fais-en une seule.
  À la troisième personne pour la personne du profil, et "tu" pour la personne qui lit. Pas de chiffre.
- icebreakers : UNE question par sujet fourni, dans l'ordre, en gardant son "id". "moi" = la personne qui envoie,
  "toi" = celle qui reçoit. Première personne pour moi, deuxième pour toi, n'échange jamais les rôles, ne nomme personne.
  22 mots max, termine par un point d'interrogation. Évite les accords de genre à la première personne.
- cta : 3 call to action courts qui ouvrent Deezer (mix à deux, concert, album, abonnement).
- "base" cite les situations ou les clés du commun utilisées.

N'utilise que les faits fournis : aucun artiste, horaire, lieu ou détail imagé en plus. Écris en français."""


def sujets(la, lb, common):
    """Sujets d'icebreakers construits par le code : les rôles moi et toi sont résolus ici, pas par le LLM."""
    by = lambda labs: {l['situation']: l['etiquette'] for l in labs if l['confiance'] != 'basse'}
    A, B = by(la), by(lb)
    out = []
    for sit in [s['id'] for s in SITUATIONS]:
        if sit in A and sit in B and A[sit] != B[sit]:
            out.append({'situation': sit, 'a': A[sit], 'b': B[sit]})
    for o in common.get('a_peut_ouvrir_b', [])[:1]:  # phrases déjà à la bonne personne : moi = A qui envoie, toi = B
        out.append({'situation': 'ouverture', 'a': f"je peux te faire découvrir {o['genre']}, en commençant par {o['via'][0]}",
                    'b': f"tu connais peu {o['genre']}"})
    for o in common.get('b_peut_ouvrir_a', [])[:1]:
        out.insert(0, {'situation': 'ouverture', 'a': f"je connais peu {o['genre']}",
                       'b': f"tu peux me faire découvrir {o['genre']}, en commençant par {o['via'][0]}"})
    for alb in common.get('meme_artiste_album_different', []):
        out.insert(0, {'situation': 'album', 'a': f"préfère {alb['a']} de {alb['artiste']}", 'b': f"préfère {alb['b']} de {alb['artiste']}"})
    items = []
    for i, s in enumerate(out[:5]):
        de, to = 'a', 'b'  # la démo montre le chat de A ; côté B on appelle la même fonction avec les rôles inversés
        items.append({'id': i, 'de': de, 'situation': s['situation'], 'moi': s[de], 'toi': s[to]})
    return items


def write(fa, la, fb, lb, common):
    item = lambda extra: {'type': 'object', 'additionalProperties': False, 'required': list(extra) + ['base'],
                          'properties': {**extra, 'base': {'type': 'array', 'items': {'type': 'string'}}}}
    ice = {'type': 'object', 'additionalProperties': False, 'required': ['id', 'question'],
           'properties': {'id': {'type': 'integer'}, 'question': {'type': 'string'}}}
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['cards_a', 'cards_b', 'icebreakers', 'cta'],
              'properties': {'cards_a': {'type': 'array', 'items': item({'titre': {'type': 'string'}, 'texte': {'type': 'string'}})},
                             'cards_b': {'type': 'array', 'items': item({'titre': {'type': 'string'}, 'texte': {'type': 'string'}})},
                             'icebreakers': {'type': 'array', 'items': ice},
                             'cta': {'type': 'array', 'items': item({'type': {'type': 'string', 'enum': ['mix', 'concert', 'album', 'abonnement']},
                                                                     'texte': {'type': 'string'}})}}}
    pick = lambda labs: [{k: l[k] for k in ('situation', 'etiquette', 'confiance')} for l in labs if l['confiance'] != 'basse']
    subjects = sujets(la, lb, common)
    user = json.dumps({'A': {'prenom': fa['prenom'], 'etiquettes': pick(la)}, 'B': {'prenom': fb['prenom'], 'etiquettes': pick(lb)},
                       'commun': common, 'sujets_icebreakers': [{k: s[k] for k in ('id', 'moi', 'toi')} for s in subjects]},
                      ensure_ascii=False)
    out, metrics = llm(WRITE_SYSTEM, user + '\n\nProduis 4 cards par personne, une question par sujet et 3 call to action.', schema)
    names = proper_names(fa, fb, common)
    for key in ('cards_a', 'cards_b', 'cta'):
        for x in out[key]:
            x['texte'] = fix_case(x['texte'], names)
            if 'titre' in x:
                x['titre'] = fix_case(x['titre'], names)
    for q in out['icebreakers']:
        q['question'] = fix_case(q['question'], names)
    by_id = {s['id']: s for s in subjects}
    out['icebreakers'] = [{**by_id[q['id']], 'question': q['question'].strip()} for q in out['icebreakers']
                          if q['id'] in by_id and q['question'].strip().endswith('?')]
    assert '—' not in json.dumps(out, ensure_ascii=False), 'tiret cadratin'
    assert out['cards_a'] and out['cards_b'] and out['icebreakers'], 'sortie incomplète'
    return out, metrics


def proper_names(fa, fb, common):
    names = {fa['prenom'], fb['prenom'], 'Deezer'}
    for f in (fa, fb):
        names |= set(f['top_artistes']) | set(f['albums_favoris']) | set(f['genres'])
        for g in f['genres'].values():
            names |= set(g['artistes'])
    names |= set(common.get('artistes_en_commun', []))
    for c in common.get('concerts', []):
        names |= {c['cityName'], c['venue']}
    return sorted((n for n in names if n), key=len, reverse=True)


def fix_case(text, names):
    """Le ton met les phrases en minuscules : on rend leur casse exacte aux noms propres connus, puis la minuscule initiale."""
    for n in names:
        text = re.sub(r'(?<![\w])' + re.escape(n) + r'(?![\w])', n, text, flags=re.IGNORECASE)
    return text
