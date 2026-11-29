"""Génère les Data Cards. Le code tire les faits des deux profils, puis un seul appel LLM choisit les angles et écrit les cartes.

A est TOI, la personne qui lit (Nawilo). B est MOI, la personne du profil (Kiddy), qui se présente et confronte TOI.
Le LLM n'invente ni chiffre ni comparaison, et le code revérifie chaque carte. Les prompts sont dans prompts.py.
"""
import json
import re
import os
from pathlib import Path

from database import Session
from cards.checks import check, key, markers, opening
from cards.cta import targets
from cards.facts import RAW_KIND, mine
from prompts import DATA_CARDS, PAR_SECTION, SECTIONS
from llm import fix_case, llm

FORMES = ['comparatif', 'defi', 'aveu', 'conditionnel', 'classement', 'ultimatum', 'hyperbole']
HISTORY = Path(__file__).resolve().parents[1] / 'data' / 'history.json'
CARDS_MODEL = os.environ.get('CARDS_MODEL', 'anthropic/claude-opus-5.5')
CARDS_EFFORT = os.environ.get('CARDS_EFFORT', 'low')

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


def generate(pa, pb, concerts, history=HISTORY):
    with Session() as s:
        facts, raw = mine(pa, pb, s)
    path, history = Path(history), {'seen': [], 'cartes': []}
    if path.is_file():
        history.update(json.loads(path.read_text()))
    base = {'faits': [{'id': i, 'famille': f['famille'], 'fait': f['fait']} for i, f in facts.items()],
            'listes_brutes': {'TOI': raw['a'], 'MOI': raw['b']},
            'concerts_proches': [c['name'] for c in concerts][:8],
            'deja_vus': history['cartes'][-20:]}
    names = {pa['prenom'].lower(), pb['prenom'].lower()}
    seen = set(history['seen'])
    picked, rejected, used, cta, calls, written = [], [], set(), [], [], 0

    def prepare(c):
        header = SECTIONS[c['section']]
        if c['card'].lower().startswith(header.lower()):
            c['card'] = c['card'][len(header):].lstrip(' :,.-')
        for name in {p['ref'] for i in c['faits'] if i in facts for p in facts[i]['preuves'] if p['kind'] == 'artiste'}:
            c['card'] = re.sub(r"\b(?:l'|le |la )(?=" + re.escape(name) + r"\b)", '', c['card'], flags=re.I)
        c['card'] = re.sub(r"(?<=[a-zà-ÿ0-9)»])\.(?=\s|$)", '', c['card']).strip()
        main = max((facts[i] for i in c['faits'] if i in facts), key=lambda f: f['force'], default=None)
        c.update(prompt=header, genre=main['genre'] if main else 'liste', force=main['force'] if main else 2,
                 rejet=check(c, facts, raw, names))
        return c

    def anchors(c):
        return set(c['faits']) | {p['ref'] for p in c['preuves']}

    def fits(c):
        """Dit si la carte a sa place dans le jeu. Sa section n'est pas pleine, son fait est nouveau, son débat est d'un autre type,
        et ni son début de phrase ni ses marqueurs ("change mon avis"...) ne sont déjà pris."""
        same = [p for p in picked if p['section'] == c['section']]
        return (len(same) < PAR_SECTION[c['section']] and not anchors(c) & used and all(p['genre'] != c['genre'] for p in same)
                and all(opening(p) != opening(c) for p in picked) and not markers(c) & {m for p in picked for m in markers(p)})

    score = lambda c: c['surprise'] + min(c['force'], 3) - (3 if key(c) in seen else 0)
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
            c['appel'] = attempt
            picked.append(c)
            used |= anchors(c)
    picked.sort(key=lambda c: list(SECTIONS).index(c['section']))
    for c in picked:
        cited = {p['ref'] for i in c['faits'] if i in facts for p in facts[i]['preuves'] if p['kind'] in ('artiste', 'album', 'playlist')}
        cited = sorted(cited | {p['ref'] for p in c['preuves']}, key=len, reverse=True)
        for f in ('card', 'reaction', 'ouverture'):
            c[f] = fix_case(c[f], cited)
        c['faits_texte'] = [facts[i]['fait'] for i in c['faits'] if i in facts]
    seen |= {key(c) for c in picked}
    path.write_text(json.dumps({'seen': sorted(seen)[-300:], 'cartes': (history['cartes'] + [c['card'] for c in picked])[-40:]},
                                  ensure_ascii=False, indent=1), encoding='utf-8')
    metrics = {'secondes': round(sum(m['secondes'] for m in calls), 1), 'cout_usd': round(sum(m['cout_usd'] or 0 for m in calls), 4),
               'appels': len(calls)}
    return {'insights': picked, 'rejetes': rejected, 'cta': targets(cta, pa, pb, concerts), 'nb_proposes': written, 'nb_faits': len(facts)}, metrics
