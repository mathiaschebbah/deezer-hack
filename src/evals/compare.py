"""Comparatif à l'aveugle : cartes écrites par le LLM à chaque profil (générations en base) contre cartes du moteur à gabarits.

Un juge LLM note chaque carte (fidélité, naturel, envie de répondre) et choisit un jeu, dans les deux ordres pour neutraliser
la position. Avec --learn, la note de chaque structure ajuste son prior dans data/templates.json.

    cd src && ../.venv/bin/python -m evals.compare sortie.json [--learn] [--seed 100]
"""
import json
import statistics as st
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import select

from cards.facts import mine
from cards.templates import LIBRARY, load, render
from database import Session
from listening.profile import concerts, profile
from llm import llm
from models import Generation
from prompts import JUDGE, SECTIONS

JUDGE_MODEL = 'anthropic/claude-opus-5.5'
CARD = {'type': 'object', 'additionalProperties': False, 'required': ['fidele', 'naturel', 'envie'],
        'properties': {'fidele': {'type': 'boolean'}, 'naturel': {'type': 'integer'}, 'envie': {'type': 'integer'}}}
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['X', 'Y', 'prefere', 'raison', 'defaut_X', 'defaut_Y'],
          'properties': {'X': {'type': 'array', 'items': CARD}, 'Y': {'type': 'array', 'items': CARD},
                         'prefere': {'type': 'string', 'enum': ['X', 'Y', 'egal']}, 'raison': {'type': 'string'},
                         'defaut_X': {'type': 'string'}, 'defaut_Y': {'type': 'string'}}}


def show(cards):
    return [{'en_tete': SECTIONS[c['section']], 'card': c['card'], 'reaction': c['reaction'], 'ouverture': c['ouverture'],
             'faits': c.get('faits_texte', [])} for c in cards]


def llm_sets():
    """Les jeux écrits par le LLM, tels qu'ils ont été servis : la table generations."""
    with Session() as s:
        rows = s.scalars(select(Generation).where(Generation.status == 'done').order_by(Generation.id)).all()
        return [(f'llm#{g.id}', g.payload['exploration']['insights']) for g in rows if g.payload]


def judge(x, y):
    out, m = llm(JUDGE, json.dumps({'X': show(x), 'Y': show(y)}, ensure_ascii=False), SCHEMA, max_tokens=3000,
                 model=JUDGE_MODEL, effort='low')
    return out, m


def duel(a, b):
    """Juge (a, b) dans les deux ordres. Renvoie le score de b (1 gagne, 0,5 égal, 0 perd) et les notes par carte."""
    (o1, m1), (o2, m2) = judge(a[1], b[1]), judge(b[1], a[1])
    s1 = {'Y': 1, 'egal': 0.5, 'X': 0}[o1['prefere']]
    s2 = {'X': 1, 'egal': 0.5, 'Y': 0}[o2['prefere']]
    notes = {'a': o1['X'] + o2['Y'], 'b': o1['Y'] + o2['X']}
    return {'llm': a[0], 'gabarits': b[0], 'score_gabarits': (s1 + s2) / 2, 'raisons': [o1['raison'], o2['raison']],
            'defauts_llm': [o1['defaut_X'], o2['defaut_Y']], 'defauts_gabarits': [o1['defaut_Y'], o2['defaut_X']],
            'notes': notes, 'cout_usd': (m1['cout_usd'] or 0) + (m2['cout_usd'] or 0)}


def notes_of(x, resume):
    """Signal d'apprentissage d'une carte : écart à la note moyenne, -10 si elle est infidèle."""
    return -10 if not x['fidele'] else x['note'] - resume['gabarits']['note_sur_10']


def card_scores(cards, notes):
    """Moyenne des notes de chaque carte sur ses deux passages (le juge la voit une fois dans chaque ordre)."""
    n = len(cards)
    out = []
    for i, c in enumerate(cards):
        ns = [notes[i], notes[i + n]] if len(notes) == 2 * n else []
        out.append({'card': c, 'fidele': all(x['fidele'] for x in ns),
                    'note': st.mean(x['naturel'] + x['envie'] for x in ns) if ns else None})
    return out


def main(out_path, learn=False, seeds=4, seed0=0):
    pa, pb = profile('a'), profile('b')
    shows = concerts(pa, pb)
    with Session() as s:
        facts, raw = mine(pa, pb, s)
    lib = load()
    tpl = [(f'gabarits#{k}', render(pa, pb, facts, raw, shows, seed=k, lib=lib)[0]['insights'])
           for k in range(seed0, seed0 + seeds)]
    base = llm_sets()
    pairs = [(base[i % len(base)], tpl[i]) for i in range(max(len(base), seeds))]
    with ThreadPoolExecutor(8) as ex:
        duels = list(ex.map(lambda p: duel(*p), pairs))
    sides = defaultdict(list)
    for (a, b), d in zip(pairs, duels):
        sides['llm'] += card_scores(a[1], d['notes']['a'])
        sides['gabarits'] += card_scores(b[1], d['notes']['b'])
    resume = {'taux_victoire_gabarits': round(st.mean(d['score_gabarits'] for d in duels), 3), 'duels': len(duels),
              'cout_juge_usd': round(sum(d['cout_usd'] for d in duels), 3)}
    for k, v in sides.items():
        resume[k] = {'fidelite': round(st.mean(x['fidele'] for x in v), 2),
                     'note_sur_10': round(st.mean(x['note'] for x in v if x['note'] is not None), 2)}
    if learn:
        notes = defaultdict(list)
        for x in sides['gabarits']:
            notes[x['card']['structure']].append(notes_of(x, resume))
        fam = defaultdict(list)
        for x in sides['gabarits']:
            fam[f"{x['card']['structure'].rsplit('.', 2)[0]}|{x['card']['section']}"].append(notes_of(x, resume))
        ps = lib.setdefault('priors_section', {})
        for k, v in fam.items():
            ps[k] = round(0.5 * ps.get(k, 0) + 0.5 * st.mean(v) / 2, 2)
        for s in lib['structures']:
            if s['id'] in notes:
                s['prior'] = round(0.5 * s['prior'] + 0.5 * st.mean(notes[s['id']]) / 2, 2)
        Path(LIBRARY).write_text(json.dumps(lib, ensure_ascii=False, indent=1), encoding='utf-8')
    Path(out_path).write_text(json.dumps({'resume': resume, 'duels': duels,
                                          'cartes': {k: [{'id': x['card'].get('structure'), 'card': x['card']['card'],
                                                          'fidele': x['fidele'], 'note': x['note']} for x in v]
                                                     for k, v in sides.items()}}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(resume, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    seed0 = int(sys.argv[sys.argv.index('--seed') + 1]) if '--seed' in sys.argv else 0
    main(sys.argv[1], '--learn' in sys.argv, seed0=seed0)
