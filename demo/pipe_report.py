"""Index lisible de Pipe et bilan du dump : demo/data/pipe/INDEX.md et demo/data/pipe/summary.json.

    starter/.venv/bin/python demo/pipe_report.py

Pour chaque requête racine, chaque champ du profil (me.*) et chaque mutation : arguments, type de retour, et ce que le
dump ou le test a donné pour les comptes A et B. Aucun contenu (paroles, titres...) n'est recopié ici, seulement des comptes.
"""
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

DIR = Path(__file__).resolve().parent / 'data' / 'pipe'
import db  # noqa: E402
con = db.connect()
q = lambda sql, *p: con.execute(sql, p).fetchall()  # noqa: E731
con.executescript('''CREATE TABLE IF NOT EXISTS mutation_tests(account TEXT, mutation TEXT, strategy TEXT, step TEXT, variables TEXT,
    http INT, ok INT, data TEXT, errors TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS simple_album(id TEXT PRIMARY KEY, data TEXT);''')


def status_of(endpoint_like):
    out = {}
    for acc in ('a', 'b'):
        rows = q('SELECT ok, pages, items, error FROM endpoint_status WHERE account=? AND (endpoint=? OR endpoint LIKE ?)',
                 acc, endpoint_like, endpoint_like + '.%')
        if not rows:
            out[acc] = None
            continue
        ok = sum(r[0] for r in rows)
        errs = sorted({(r[3] or '')[:90] for r in rows if not r[0] and r[3]})
        out[acc] = {'variantes': len(rows), 'ok': ok, 'pages': sum(r[1] or 0 for r in rows),
                    'objets': sum(r[2] or 0 for r in rows), 'erreurs': errs[:3]}
    return out


def cell(st):
    if not st:
        return '·'
    txt = f"{st['ok']}/{st['variantes']} ok"
    if st['objets']:
        txt += f", {st['objets']} objets"
    if st['pages'] > st['ok']:
        txt += f", {st['pages']} pages"
    if st['erreurs'] and st['ok'] < st['variantes']:
        txt += ' — ' + '; '.join(st['erreurs']).replace('|', '/')
    return txt


def main():
    idx = defaultdict(list)
    for kind, parent, name, args, typ, dep, desc in q('SELECT * FROM schema_index ORDER BY kind, parent, name'):
        idx[kind].append((parent, name, args, typ, dep, desc))
    queries = [r for r in idx['query']]
    mutations = [r for r in idx['mutation']]
    me_fields = [r for r in idx['field'] if r[0] == 'PrivateUser']
    mt = defaultdict(lambda: defaultdict(list))
    for acc, mut, strat, step, ok, err in q('SELECT account, mutation, strategy, step, ok, errors FROM mutation_tests'):
        msg = ''
        if err:
            try:
                msg = (json.loads(err) or [{}])[0].get('message', '')
            except ValueError:
                msg = err
        mt[mut][acc].append((strat, step, ok, msg))

    lines = ['# Index de Pipe (API GraphQL Deezer) et bilan du dump des comptes A et B', '',
             'Généré par `demo/pipe_report.py` depuis `deezer.sqlite`. Colonnes A / B : variantes réussies sur tentées, '
             'objets rangés, pages, et la première erreur le cas échéant. « · » : pas tenté pour ce compte.', '']
    totals = {
        'appels': q('SELECT count(*), sum(ok) FROM calls')[0],
        'entites': q('SELECT count(*) FROM entities')[0][0],
        'types_entites': q('SELECT count(DISTINCT type) FROM entities')[0][0],
        'relations': q('SELECT count(*) FROM relations')[0][0],
        'paroles': q("SELECT count(*), count(text), count(synchronized_lines) FROM lyrics")[0] if q(
            "SELECT 1 FROM sqlite_master WHERE name='lyrics'") else (0, 0, 0),
        'albums_simple_api': q('SELECT count(*) FROM simple_album')[0][0],
    }
    lines += ['## En chiffres', '',
              f"- {totals['appels'][0]} appels à Pipe, dont {totals['appels'][1]} réussis",
              f"- {totals['entites']} objets distincts de {totals['types_entites']} types, {totals['relations']} liens",
              f"- paroles : {totals['paroles'][0]} titres, {totals['paroles'][1]} avec texte, {totals['paroles'][2]} synchronisées",
              f"- {totals['albums_simple_api']} albums enrichis par la Simple API publique (genres, label)", '']
    lines += ['### Objets par type (30 premiers)', '', '| Type | Nombre | Vu par |', '|---|---|---|']
    for typ, n, accs in q("SELECT type, count(*), group_concat(DISTINCT accounts) FROM entities GROUP BY type ORDER BY 2 DESC LIMIT 30"):
        lines.append(f'| {typ} | {n} | {accs} |')
    lines += ['', '### Liens par relation (40 premiers)', '', '| Relation | Vers | A | B |', '|---|---|---|---|']
    for rel, ct, a, b in q("SELECT relation, child_type, sum(account='a'), sum(account='b') FROM relations GROUP BY 1, 2 ORDER BY count(*) DESC LIMIT 40"):
        lines.append(f'| {rel} | {ct} | {a} | {b} |')

    lines += ['', f'## Requêtes racine ({len(queries)})', '', '| Requête | Arguments | Retour | A | B |', '|---|---|---|---|---|']
    for _, name, args, typ, dep, _ in queries:
        st = status_of(name)
        lines.append(f"| `{name}`{' (dépréciée)' if dep else ''} | {args or ''} | `{typ}` | {cell(st['a'])} | {cell(st['b'])} |")
    lines += ['', f'## Champs du profil `me` ({len(me_fields)})', '', '| Champ | Arguments | Retour | A | B |', '|---|---|---|---|---|']
    for _, name, args, typ, dep, _ in me_fields:
        st = status_of('me.' + name)
        lines.append(f"| `me.{name}`{' (déprécié)' if dep else ''} | {args or ''} | `{typ}` | {cell(st['a'])} | {cell(st['b'])} |")

    lines += ['', f'## Mutations ({len(mutations)})', '',
              'Stratégies : aller-retour vérifié, objet à nous (playlist de test supprimée), même valeur, bascule puis remise, '
              'instantané et restauration, cible inexistante, sonde de validation (rejetée avant exécution).', '',
              '| Mutation | Arguments | Stratégie | A | B |', '|---|---|---|---|---|']
    for _, name, args, typ, dep, _ in mutations:
        strat = sorted({s for acc in mt[name].values() for s, *_ in acc if s != 'vérification'})
        cells = []
        for acc in ('a', 'b'):
            rows = mt[name].get(acc) or []
            if not rows:
                cells.append('·')
                continue
            calls = [r for r in rows if r[0] != 'vérification']
            checks = [r for r in rows if r[0] == 'vérification']
            ok = sum(r[2] for r in calls)
            txt = f'{ok}/{len(calls)} ok'
            bad = [r[3] for r in calls if not r[2] and r[3]]
            if bad:
                txt += ' — ' + bad[0][:80].replace('|', '/')
            if checks:
                txt += ' ; ' + '; '.join(c[1][:70] for c in checks)
            cells.append(txt)
        lines.append(f"| `{name}`{' (dépréciée)' if dep else ''} | {args or ''} | {', '.join(strat) or '·'} | {cells[0]} | {cells[1]} |")
    finals = q("SELECT account, ok, data FROM mutation_tests WHERE mutation='(empreinte du compte)'")
    if finals:
        lines += ['', '### Empreinte des comptes avant / après les tests', '']
        for acc, ok, data in finals:
            lines.append(f"- {acc.upper()} : {'identique' if ok else 'différences : ' + (data or '')[:400]}")
    (DIR / 'INDEX.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    summary = {'totaux': totals, 'requetes': len(queries), 'mutations': len(mutations), 'champs_me': len(me_fields)}
    (DIR / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
