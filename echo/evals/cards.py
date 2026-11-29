"""Banc d'essai des Data Cards : N générations sur les vrais profils, notées par le code.

    cd echo && ../starter/.venv/bin/python -m evals.cards 4 sortie.json
"""
import json
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cards import generate as gen
from listening.profile import concerts, profile


def run_once(pa, pb, shows, history):
    out, metrics = gen.generate(pa, pb, shows, history=history)
    first = [c for c in out['insights'] if c.get('appel', 0) == 0]
    return {'cartes': [{'section': c['section'], 'card': c['card'], 'ouverture': c['ouverture'], 'reaction': c['reaction']}
                       for c in out['insights']],
            'cta': [{'type': c['type'], 'texte': c['texte']} for c in out['cta']],
            'rejets': [{'section': c['section'], 'card': c['card'], 'rejet': c['rejet']} for c in out['rejetes']],
            'premier_appel': len(first), 'final': len(out['insights']), **metrics}


def summary(runs):
    n = len(runs)
    words = [len(c['card'].split()) for r in runs for c in r['cartes']]
    opens = [len(c['ouverture'].split()) for r in runs for c in r['cartes']]
    reasons = Counter(x for r in runs for j in r['rejets'] for x in j['rejet'])
    return {'runs': n, 'premier_appel_sur_5': round(sum(r['premier_appel'] for r in runs) / n, 2),
            'final_sur_5': round(sum(r['final'] for r in runs) / n, 2), 'appels': round(sum(r['appels'] for r in runs) / n, 2),
            'cout_usd': round(sum(r['cout_usd'] for r in runs) / n, 4), 'secondes_llm': round(sum(r['secondes'] for r in runs) / n, 1),
            'mots_carte': round(sum(words) / max(1, len(words)), 1), 'mots_ouverture': round(sum(opens) / max(1, len(opens)), 1),
            'rejets': dict(reasons.most_common())}


def main(reps, out_path):
    pa, pb = profile('a'), profile('b')
    shows = concerts(pa, pb)
    with tempfile.TemporaryDirectory() as tmp:
        histories = [Path(tmp) / f'h{i}.json' for i in range(reps)]
        with ThreadPoolExecutor(reps) as ex:
            runs = list(ex.map(lambda h: run_once(pa, pb, shows, h), histories))
    result = {'resume': summary(runs), 'runs': runs}
    Path(out_path).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(result['resume'], ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main(int(sys.argv[1]), sys.argv[2])
