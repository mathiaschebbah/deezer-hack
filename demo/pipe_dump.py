"""Dump exhaustif de Pipe (API GraphQL Deezer) pour les comptes A et B, rangé dans demo/data/pipe/deezer.sqlite.

    starter/.venv/bin/python demo/pipe_dump.py index          # index du schéma (requêtes, mutations, champs)
    starter/.venv/bin/python demo/pipe_dump.py dump a b       # tout le profil, les requêtes racine, puis les combinaisons
    starter/.venv/bin/python demo/pipe_dump.py simple         # genres et métadonnées d'albums via la Simple API publique

Le schéma est parcouru automatiquement : chaque champ est demandé avec tous ses sous-champs (profondeur adaptée à la limite
de coût de l'API), chaque liste paginée jusqu'au bout. Les arguments obligatoires sont remplis avec les identifiants déjà
récupérés (titres, playlists, artistes, utilisateurs...). Tables : calls (journal), raw (réponses brutes), entities
(un objet par type et identifiant), relations (favoris, contenu des playlists, historique...), endpoint_status.
Les paroles sont récupérées dans la passe profonde (autorisation Deezer pour le hackathon) et restent dans cette base
locale, hors git ; jetons et signatures sont masqués avant stockage.
"""
import http.client
import json
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'starter'))
import accounts  # noqa: E402

DIR = HERE / 'data' / 'pipe'
SCHEMA = json.loads((DIR / 'schema.json').read_text(encoding='utf-8'))
T = {t['name']: t for t in SCHEMA['types']}
QUERY, MUTATION = SCHEMA['queryType']['name'], SCHEMA['mutationType']['name']
PIPE_URL = 'https://pipe.deezer.com/api'
SECRET = re.compile(r'token|secret|password|signature|cookie', re.I)   # licence média : son champ contient « Token »
SKIP_TYPE = re.compile(r'Lyrics')          # paroles : seulement dans la passe profonde (autorisation Deezer pour le hackathon)
SKIP_FIELD = {'lyrics'}
BAD = {('Artist', 'highlight')}           # renvoie une erreur opaque qui fait tomber toute la requête
HEAVY = {'recommendedTracks', 'relatedTracks', 'relatedAlbums', 'relatedArtist', 'playlistAssistant'}  # calculés à la volée
LADDER = [(3, 100, True), (2, 100, True), (2, 50, False), (1, 50, False), (0, 20, False)]  # profondeur, page, maximiser
MAX_PAGES = 200
WORKERS = 16                               # requêtes simultanées par processus (aucun 429 observé)
NOW = datetime.now(timezone.utc)


class NoValue(Exception):
    pass


OMIT = object()


def base(t):
    while t.get('ofType'):
        t = t['ofType']
    return t


def gtype(t):
    if t['kind'] == 'NON_NULL':
        return gtype(t['ofType']) + '!'
    if t['kind'] == 'LIST':
        return '[' + gtype(t['ofType']) + ']'
    return t['name']


def is_list(t):
    while t['kind'] == 'NON_NULL':
        t = t['ofType']
    return t['kind'] == 'LIST'


def required(a):
    return a['type']['kind'] == 'NON_NULL' and a['defaultValue'] is None


def is_conn(name):
    f = {x['name'] for x in (T[name].get('fields') or [])}
    return 'edges' in f and 'pageInfo' in f


def has_id(name):
    return T[name]['kind'] == 'OBJECT' and any(f['name'] == 'id' for f in T[name]['fields'])


def enum_values(name):
    return [e['name'] for e in T[name]['enumValues'] if not e['isDeprecated']]


def auto_arg(a, first, maximize):
    """Valeur automatique d'un argument ; OMIT pour laisser la valeur par défaut ; NoValue si une donnée est nécessaire."""
    name, b = a['name'], base(a['type'])
    if name == 'first':
        return first
    if b['name'] in ('PictureRequest', 'UIAssetRequest'):
        return {'width': 500, 'height': 500}
    if b['kind'] == 'ENUM' and is_list(a['type']) and (required(a) or maximize):
        return enum_values(b['name'])      # toutes les valeurs : types de contenu, statuts, rôles...
    if not required(a):
        return OMIT
    if b['kind'] == 'ENUM' and len(enum_values(b['name'])) == 1:
        return enum_values(b['name'])[0]
    raise NoValue(name)


class Builder:
    """Construit une requête avec variables typées ; la profondeur ne compte pas les niveaux edges/node."""

    def __init__(self, first, maximize, nested=10, heavy=False):
        self.first, self.maximize, self.nested, self.decl, self.vals = first, maximize, nested, {}, {}
        self.heavy = heavy                       # passe profonde : titres liés, recommandations, paroles
        self.count = 0

    def rollback(self, mark):
        for k in list(self.decl)[mark:]:
            del self.decl[k], self.vals[k]

    def var(self, t, value):
        n = f'v{self.count}'
        self.count += 1
        self.decl[n], self.vals[n] = gtype(t), value
        return '$' + n

    def args(self, f, first, overrides=None, after=None):
        parts = []
        for a in f['args']:
            if overrides and a['name'] in overrides:
                parts.append(f"{a['name']}: {self.var(a['type'], overrides[a['name']])}")
            elif after and a['name'] == 'after':
                parts.append(f'after: ${after}')
            else:
                v = auto_arg(a, first, self.maximize)
                if v is not OMIT:
                    parts.append(f"{a['name']}: {self.var(a['type'], v)}")
        return '(' + ', '.join(parts) + ')' if parts else ''

    def ids(self, name):
        t = T[name]
        if t['kind'] in ('UNION', 'INTERFACE'):
            return '__typename ' + ' '.join(f"... on {p['name']} {{ id }}" for p in t['possibleTypes'] or [] if has_id(p['name']))
        return '__typename id' if has_id(name) else None

    def sel(self, name, depth, path=()):
        t = T[name]
        if t['kind'] in ('UNION', 'INTERFACE'):
            frags = [f"... on {p['name']} {{ {self.sel(p['name'], depth - 1 if depth > 0 else 0, path + (name,))} }}"
                     for p in t['possibleTypes'] or []]
            return '__typename ' + ' '.join(frags)
        out, conn = ['__typename'], is_conn(name)
        edge = {'node', 'cursor'} <= {x['name'] for x in t['fields']}
        for f in t['fields']:
            b = base(f['type'])
            skip = f['name'] in SKIP_FIELD or SKIP_TYPE.search(b['name'])
            if f['isDeprecated'] or (skip and not self.heavy) or (name, f['name']) in BAD:
                continue
            if f['name'] in HEAVY and not self.heavy:
                continue
            mark = len(self.decl)
            try:
                a = self.args(f, self.nested)
            except NoValue:
                self.rollback(mark)
                continue
            if b['kind'] in ('SCALAR', 'ENUM'):
                out.append(f['name'] + a)
                continue
            free = (conn and f['name'] == 'edges') or (edge and f['name'] == 'node')   # edges/node ne coûtent pas de niveau
            d = depth if free else depth - 1
            if d >= 0 and b['name'] not in path:
                inner = self.sel(b['name'], d, path + (name,))
            else:
                inner = self.ids(b['name'])
            if inner and inner != '__typename':
                out.append(f"{f['name']}{a} {{ {inner} }}")
            else:
                self.rollback(mark)                     # champ écarté : ses variables aussi, sinon GraphQL refuse la requête
        return ' '.join(out)


# ---------------------------------------------------------------- stockage

DB_LOCK = threading.Lock()


def db():
    import db as dbm                              # Postgres (Docker echo-pg) : plusieurs écrivains, aucun verrou
    con = dbm.connect()
    con.executescript('''
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS schema_index(kind TEXT, parent TEXT, name TEXT, args TEXT, type TEXT, deprecated INT,
        description TEXT, PRIMARY KEY(kind, parent, name));
    CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY, account TEXT, endpoint TEXT, variant TEXT, page INT,
        variables TEXT, query TEXT, http INT, ok INT, errors TEXT, cost TEXT, ms INT, at TEXT);
    CREATE TABLE IF NOT EXISTS raw(call_id INT PRIMARY KEY, account TEXT, endpoint TEXT, variant TEXT, page INT, data TEXT);
    CREATE TABLE IF NOT EXISTS entities(type TEXT, id TEXT, data TEXT, accounts TEXT, PRIMARY KEY(type, id));
    CREATE TABLE IF NOT EXISTS relations(account TEXT, relation TEXT, parent_type TEXT, parent_id TEXT, child_type TEXT,
        child_id TEXT, position INT, meta TEXT, PRIMARY KEY(account, relation, parent_id, child_type, child_id, position));
    CREATE TABLE IF NOT EXISTS endpoint_status(account TEXT, endpoint TEXT, variant TEXT, ok INT, depth INT, pages INT,
        items INT, error TEXT, PRIMARY KEY(account, endpoint, variant));
    CREATE TABLE IF NOT EXISTS simple_album(id TEXT PRIMARY KEY, data TEXT);
    CREATE INDEX IF NOT EXISTS rel_child ON relations(child_type, child_id);
    CREATE INDEX IF NOT EXISTS rel_rel ON relations(account, relation);
    ''')
    return con


CON = None


def retry_locked(fn, *a):
    """Plusieurs processus écrivent dans la même base : un verrou fait attendre puis réessayer, jamais planter."""
    for attempt in range(30):
        try:
            return fn(*a)
        except sqlite3.OperationalError as e:
            if 'locked' not in str(e) or attempt == 29:
                raise
            time.sleep(2 + attempt)


def redact(o):
    if isinstance(o, dict):
        return {k: ('[masqué]' if SECRET.search(k) and isinstance(v, (str, int, float)) and not isinstance(v, bool)
                    else redact(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [redact(x) for x in o]
    return o


RAW_CHILD = {'listeningHistoryRawTracks': 'Track', 'rawInfiniteTrackMix': 'Track', 'rawTopTracks': 'Track',
             'rawPersonalTracks': 'Track', 'rawLatestPodcastEpisodes': 'PodcastEpisode',
             'rawPodcastEpisodeBookmarks': 'PodcastEpisode', 'rawPublicPlaylists': 'Playlist'}


def raw_child(key):
    if key in RAW_CHILD:
        return RAW_CHILD[key]
    m = re.match(r'(?:sortable)?[Rr]aw([A-Z]\w*?)s?$', key)
    if not m:
        return None
    word = m.group(1)
    for k in ('Track', 'Album', 'Artist', 'Playlist', 'PodcastEpisode', 'Podcast', 'Episode'):
        if word.endswith(k):
            return 'PodcastEpisode' if k == 'Episode' else k
    return None


def store(account, node, root=None, keep_entities=True, dry=False):
    return retry_locked(_store, account, node, root, keep_entities, dry)


def _store(account, node, root=None, keep_entities=True, dry=False):
    """Range chaque objet identifié dans entities et chaque lien (liste, connexion, liste brute) dans relations."""
    ents, rels = {}, []

    def ref(o):
        return {'$ref': [o['__typename'], str(o['id'])]}

    def walk(o, owner, path):
        if isinstance(o, list):
            for x in o:
                walk(x, owner, path)
            return
        if not isinstance(o, dict):
            return
        is_ent = '__typename' in o and o.get('id') is not None
        if is_ent:
            owner, path = (o['__typename'], str(o['id'])), ()
            flat = {}
        for k, v in o.items():
            p = path + (k,)
            rel = f'{owner[0]}.' + '.'.join(x for x in p if x not in ('edges', 'node')) if owner else None
            child_type = raw_child(k) if isinstance(v, list) else None
            if owner and child_type:
                for i, item in enumerate(v):
                    cid = item if isinstance(item, (str, int)) else (item.get('id') or item.get('trackId') or item.get('albumId'))
                    if cid is not None:
                        meta = {a: b for a, b in item.items() if a not in ('id', 'trackId', 'albumId')} if isinstance(item, dict) else {}
                        rels.append((account, rel, owner[0], owner[1], child_type, str(cid), i, json.dumps(meta, ensure_ascii=False)))
            if owner and isinstance(v, dict) and isinstance(v.get('edges'), list):
                for i, e in enumerate(v['edges']):
                    n = e.get('node') if isinstance(e, dict) else None
                    if isinstance(n, dict) and n.get('id') is not None and '__typename' in n:
                        meta = {a: b for a, b in e.items() if a not in ('node', 'cursor', '__typename')}
                        rels.append((account, rel, owner[0], owner[1], n['__typename'], str(n['id']), i, json.dumps(meta, ensure_ascii=False)))
            if owner and isinstance(v, list) and v and all(isinstance(x, dict) and '__typename' in x and x.get('id') is not None for x in v):
                for i, n in enumerate(v):
                    rels.append((account, rel, owner[0], owner[1], n['__typename'], str(n['id']), i, '{}'))
            if is_ent:
                if isinstance(v, dict) and '__typename' in v and v.get('id') is not None:
                    flat[k] = ref(v)
                elif isinstance(v, dict) and isinstance(v.get('edges'), list):
                    flat[k] = {'pageInfo': v.get('pageInfo'), 'count': len(v['edges'])}
                elif isinstance(v, list) and v and all(isinstance(x, dict) and '__typename' in x and x.get('id') is not None for x in v):
                    flat[k] = [ref(x) for x in v]
                else:
                    flat[k] = v
            walk(v, owner, p)
        if is_ent:
            key = (o['__typename'], str(o['id']))
            ents.setdefault(key, {}).update({k: v for k, v in flat.items() if v is not None})

    walk(node, root, ())
    if dry:
        return rels                                        # liens calculés sans toucher à la base
    with DB_LOCK:
        for (typ, eid), data in (ents.items() if keep_entities else ()):
            row = CON.execute('SELECT data, accounts FROM entities WHERE type=? AND id=?', (typ, eid)).fetchone()
            if row:
                merged = json.loads(row[0])
                merged.update(data)
                accs = ''.join(sorted(set(row[1]) | {account}))
                CON.execute('UPDATE entities SET data=?, accounts=? WHERE type=? AND id=?',
                            (json.dumps(merged, ensure_ascii=False), accs, typ, eid))
            else:
                CON.execute('INSERT INTO entities VALUES (?,?,?,?)', (typ, eid, json.dumps(data, ensure_ascii=False), account))
        CON.executemany('INSERT OR REPLACE INTO relations VALUES (?,?,?,?,?,?,?,?)', rels)
        CON.commit()
    return len(ents)


# ---------------------------------------------------------------- client Pipe

TOKEN_LOCK = threading.Lock()
TOKENS = {}


def token(slot, force=False):
    with TOKEN_LOCK:
        tok, exp = TOKENS.get(slot, ('', 0))
        if force or time.time() > exp - 60:
            tok = accounts.access_token(slot, force=force)
            exp = accounts.jwt_exp(tok) or time.time() + 240
            TOKENS[slot] = (tok, exp)
        return tok


def gql(slot, query, variables=None):
    body = json.dumps({'query': query, 'variables': variables or {}}).encode()
    for attempt in range(6):
        req = urllib.request.Request(PIPE_URL, data=body, method='POST', headers={
            'Content-Type': 'application/json', 'Accept': 'application/json', 'Authorization': 'Bearer ' + token(slot)})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                res = json.load(r)
            if any('token is not valid' in (e.get('message') or '') for e in res.get('errors') or []) and attempt < 5:
                token(slot, force=True)                     # jeton expiré entre-temps : on renouvelle et on rejoue
                continue
            return r.status, res
        except urllib.error.HTTPError as e:
            raw = e.read()
            if e.code in (429, 500, 502, 503, 504) and attempt < 5:
                time.sleep(2 ** attempt)
                continue
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, {'errors': [{'message': raw[:300].decode('utf-8', 'replace')}]}
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, OSError):
            time.sleep(2 ** attempt)   # IncompleteRead (réponse coupée) a tué le fil de B le 28/11 : on réessaie comme une erreur réseau
    return 0, {'errors': [{'message': 'réseau'}]}


def log_call(*a):
    return retry_locked(_log_call, *a)


def _log_call(account, endpoint, variant, page, variables, query, http, res, ms):
    errors = res.get('errors')
    ok = int(http == 200 and res.get('data') is not None)
    with DB_LOCK:
        cur = CON.execute('INSERT INTO calls(account, endpoint, variant, page, variables, query, http, ok, errors, cost, ms, at) '
                          'VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                          (account, endpoint, variant, page, json.dumps(variables, ensure_ascii=False), query, http, ok,
                           json.dumps(errors, ensure_ascii=False) if errors else None,
                           json.dumps(res.get('extensions')) if res.get('extensions') else None, ms,
                           datetime.now(timezone.utc).isoformat()))
        if res.get('data') is not None:
            CON.execute('INSERT INTO raw VALUES (?,?,?,?,?,?)', (cur.lastrowid, account, endpoint, variant, page,
                                                                json.dumps(redact(res['data']), ensure_ascii=False)))
        CON.commit()


def dig(data, path):
    for k in path:
        if not isinstance(data, dict):
            return None
        data = data.get(k)
    return data


COMPLEXITY = re.compile(r'maximum complexity of (\d+)\. Actual complexity is (\d+)')


def progress(account, msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {account.upper()} {msg}", flush=True)


def run(account, endpoint, variant, chain, overrides=None, ladder=LADDER, paginate=True, heavy=False):
    """chain : liste de (parent, champ) depuis la racine. Le dernier champ est sélectionné entièrement et paginé si c'est
    une connexion. overrides : {index_dans_chain: {arg: valeur}} pour les arguments obligatoires. La profondeur et la
    taille des pages s'ajustent à la complexité maximale de l'API (25 000), d'après le chiffre renvoyé dans l'erreur."""
    overrides = overrides or {}
    f_target = next(f for f in T[chain[-1][0]]['fields'] if f['name'] == chain[-1][1])
    if paginate and is_conn(base(f_target['type'])['name']) and ladder is LADDER:
        ladder = [(1, 100, True), (1, 100, False), (0, 100, False)]   # listes : pages de 100, le détail arrive par lots ensuite
    with DB_LOCK:
        prev = CON.execute('SELECT ok, error, pages FROM endpoint_status WHERE account=? AND endpoint=? AND variant=?',
                           (account, endpoint, variant)).fetchone()
    if prev and prev[0] == 1:
        return None                                        # déjà récupéré en entier lors d'un passage précédent
    resume_after, resume_page = None, 0
    if prev and (prev[1] or '').startswith('incomplet|'):  # liste coupée à la limite de pages : on reprend au curseur
        resume_after, resume_page = prev[1].split('|', 1)[1], prev[2] or 0
    depth, first, maximize = ladder[0]
    nested = 10 if depth >= 2 else 5
    last_err = None
    f_last = next(f for f in T[chain[-1][0]]['fields'] if f['name'] == chain[-1][1])
    conn = paginate and is_conn(base(f_last['type'])['name'])
    for _ in range(14):
        b = Builder(first, maximize, nested, heavy)
        try:
            parts = []
            for i, (parent, name) in enumerate(chain):
                f = next(x for x in T[parent]['fields'] if x['name'] == name)
                last = i == len(chain) - 1
                parts.append(name + b.args(f, first if last else nested, overrides.get(i), after='after' if last and conn else None))
        except NoValue as e:
            set_status(account, endpoint, variant, 0, None, 0, 0, f'argument sans valeur : {e}')
            return None
        kind = base(f_last['type'])['kind']
        inner = b.sel(base(f_last['type'])['name'], depth) if kind not in ('SCALAR', 'ENUM') else ''
        body = (' { ' + inner + ' }') if inner else ''
        for i in range(len(parts) - 1, -1, -1):
            body = parts[i] + body
            if i > 0:                                      # niveau intermédiaire : son type porte-t-il un identifiant ?
                t_prev = base(next(x for x in T[chain[i - 1][0]]['fields'] if x['name'] == chain[i - 1][1])['type'])['name']
                body = ('__typename id ' if has_id(t_prev) else '') + body
            body = ' { ' + body + ' }'
        decls = dict(b.decl)
        if conn:
            decls['after'] = 'String'
        op = 'mutation' if chain[0][0] == MUTATION else 'query'
        q = f"{op} Dump{('(' + ', '.join(f'${k}: {v}' for k, v in decls.items()) + ')') if decls else ''}{body}"
        variables, page, items, after = dict(b.vals), resume_page, 0, (resume_after if conn else None)
        fetched = 0                                        # requêtes de ce passage (la page globale peut reprendre plus loin)
        path = [name for _, name in chain]
        retry = False
        while True:
            if conn:
                variables['after'] = after
            t0 = time.time()
            http, res = gql(account, q, variables)
            log_call(account, endpoint, variant, page, variables, q, http, res, int((time.time() - t0) * 1000))
            val = dig(res.get('data'), path)
            fetched += 1
            if fetched == 1 and (http != 200 or val is None):
                errs = res.get('errors') or [{'message': f'HTTP {http}'}]
                last_err = errs[0].get('message', '')
                m = next((COMPLEXITY.search(e.get('message', '')) for e in errs if COMPLEXITY.search(e.get('message', ''))), None)
                if m:
                    ratio = int(m.group(2)) / int(m.group(1))
                    if conn and depth > 0 and first >= 50:
                        depth -= 1                             # on garde de grandes pages, on perd du détail imbriqué
                    elif conn and first > 10:
                        first = max(10, int(first / ratio * 0.8))
                    elif nested > 1:
                        nested = max(1, int(nested / max(ratio, 1.01) * 0.8))
                    elif conn and first > 1:
                        first = max(1, int(first / ratio * 0.8))
                    elif depth > 0:
                        depth -= 1
                    else:
                        break
                    retry = True
                    break
                if res.get('data') is not None and val is None and not res.get('errors'):
                    set_status(account, endpoint, variant, 1, depth, 1, 0, 'vide (null)')
                    return None
                if maximize:
                    maximize = False
                elif depth > 0:
                    depth -= 1
                else:
                    break
                retry = True
                break
            if val is not None:
                items += store(account, res['data'], ('Query', f'{endpoint}|{variant}'))
            page += 1
            info = val.get('pageInfo') if isinstance(val, dict) else None
            more = bool(conn and info and info.get('hasNextPage') and info.get('endCursor'))
            if more and fetched >= MAX_PAGES:              # limite atteinte avec une suite : incomplet, curseur gardé
                set_status(account, endpoint, variant, 0, depth, page, items, 'incomplet|' + info['endCursor'])
                return res['data']
            if not more:                                   # fin réelle de la liste (ou objet non paginé)
                errs = res.get('errors')
                set_status(account, endpoint, variant, 1, depth, page, items,
                           ('partiel : ' + errs[0].get('message', '')[:200]) if errs else None)
                return res['data']
            after = info['endCursor']
        if not retry:
            break
    set_status(account, endpoint, variant, 0, None, 0, 0, (last_err or 'erreur')[:300])
    return None


def set_status(*a):
    return retry_locked(_set_status, *a)


def _set_status(account, endpoint, variant, ok, depth, pages, items, error):
    with DB_LOCK:
        CON.execute('INSERT OR REPLACE INTO endpoint_status VALUES (?,?,?,?,?,?,?,?)',
                    (account, endpoint, variant, ok, depth, pages, items, error))
        CON.commit()


# ---------------------------------------------------------------- étapes

def satisfiable(f, overrides=None):
    try:
        Builder(10, False).args(f, 10, overrides)
        return True
    except NoValue:
        return False


def expand(parent, prefix_chain, level, out, overrides=None):
    """Tous les chemins vers une connexion ou un champ, jusqu'à 3 niveaux sous la racine."""
    for f in T[parent]['fields']:
        b = base(f['type'])
        if f['isDeprecated'] or f['name'] in SKIP_FIELD or SKIP_TYPE.search(b['name']) or b['kind'] in ('SCALAR', 'ENUM'):
            continue
        if not satisfiable(f):
            continue
        chain = prefix_chain + [(parent, f['name'])]
        out.append(chain)
        if not is_conn(b['name']) and level < 3 and b['kind'] == 'OBJECT' and not has_id(b['name']):
            expand(b['name'], chain, level + 1, out)
    return out


def chain_name(chain):
    return '.'.join(n for _, n in chain)


def stage_me(account):
    chains = expand('PrivateUser', [(QUERY, 'me')], 1, [])
    progress(account, f'profil : {len(chains)} chemins')
    run(account, 'me', 'champs simples', [(QUERY, 'me')], ladder=[(0, 20, True), (0, 20, False)])   # âge, réglages, compteurs
    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(lambda c: run(account, chain_name(c), '', c), chains))
    # contextes d'onboarding et mois de statistiques : combinaisons d'arguments
    for ctx in enum_values('OnboardingContextInput'):
        run(account, 'me.onboarding', ctx, [(QUERY, 'me'), ('PrivateUser', 'onboarding')], {1: {'context': ctx}})
    months = [((NOW.month - i - 1) % 12 + 1, NOW.year + ((NOW.month - i - 1) // 12)) for i in range(24)]
    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(lambda my: run(account, 'me.usageStats.month', f'{my[1]}-{my[0]:02d}',
                                   [(QUERY, 'me'), ('PrivateUser', 'usageStats'), ('PrivateUserUsageStatistics', 'month')],
                                   {2: {'month': my[0], 'year': my[1]}}), months))
        list(ex.map(lambda my: run(account, 'myDeezerStats.copies', f'{my[1]}-{my[0]:02d}',
                                   [(QUERY, 'myDeezerStats'), ('MyDeezerStats', 'copies')], {1: {'month': my[0], 'year': my[1]}}),
                    months[:12]))


def stage_root(account):
    chains = []
    for f in T[QUERY]['fields']:
        if f['name'] == 'me' or f['isDeprecated'] or SKIP_TYPE.search(base(f['type'])['name']):
            continue
        if satisfiable(f):
            b = base(f['type'])
            chains.append([(QUERY, f['name'])])
            if b['kind'] == 'OBJECT' and not is_conn(b['name']) and not has_id(b['name']):
                expand(b['name'], [(QUERY, f['name'])], 2, chains)
    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(lambda c: run(account, chain_name(c), '', c), chains))


def settle(job):
    """Attend une tâche ; une erreur (réseau coupé, DNS) est journalisée au lieu de tuer tout le fil du compte (B, 29/11)."""
    try:
        return job.result()
    except Exception as e:  # noqa: BLE001
        print(f"[{datetime.now().strftime('%H:%M:%S')}] tâche abandonnée : {type(e).__name__} {str(e)[:120]}", flush=True)


def ids(sql, *params):
    with DB_LOCK:
        return [r[0] for r in CON.execute(sql, params).fetchall()]


def batched(xs, n):
    return [xs[i:i + n] for i in range(0, len(xs), n)]


def one(account, root, variant, args, extra_chain=None, **kw):
    chain = [(QUERY, root)] + (extra_chain or [])
    return run(account, root + ('.' + '.'.join(n for _, n in extra_chain) if extra_chain else ''), variant, chain, {0: args}, **kw)


def stage_combos(account, other):
    q = lambda sql, *p: ids(sql, *p)  # noqa: E731
    me_ids = {s: q("SELECT id FROM entities WHERE type='User' AND accounts LIKE ? ORDER BY length(data) DESC LIMIT 1", f'%{s}%')
              for s in (account, other)}
    user_ids = [x[0] for x in me_ids.values() if x]
    pool = ThreadPoolExecutor(WORKERS)
    jobs = []
    # utilisateurs : soi-même et l'autre compte (compatibilité Deezer, profil public, favoris publics)
    for uid in user_ids:
        jobs.append(pool.submit(one, account, 'user', uid, {'userId': uid}))
        for c in expand('User', [(QUERY, 'user')], 2, []):
            if is_conn(base(next(f for f in T[c[-1][0]]['fields'] if f['name'] == c[-1][1])['type'])['name']):
                jobs.append(pool.submit(run, account, chain_name(c), uid, c, {0: {'userId': uid}}))
        jobs.append(pool.submit(one, account, 'ucpsData', uid, {'userId': uid}))
    if user_ids:
        jobs.append(pool.submit(one, account, 'usersByIds', 'A+B', {'ids': user_ids}))
    for j in jobs:
        settle(j)
    jobs = []
    # playlists de ce compte (les siennes, ses favoris, ses recommandations) : une requête chacune, avec la liste brute des titres
    scope_pl = ("SELECT DISTINCT child_id FROM relations WHERE account=? AND child_type='Playlist' AND (relation LIKE 'PrivateUser.%' "
                f"OR (relation = 'User.rawPublicPlaylists' AND parent_id IN ({','.join(repr(u) for u in user_ids) or "''"})))")
    pls = q(scope_pl, account)
    progress(account, f'combinaisons : {len(pls)} playlists')
    for pid in pls:
        jobs.append(pool.submit(one, account, 'playlist', pid, {'playlistId': pid}, ladder=[(1, 100, True), (0, 100, False)]))
    for j in jobs:
        settle(j)
    # contenus intelligents, Flow, mixes
    smart = ['discovery', 'monthly-top', 'yearly-top', 'new-releases', 'family'] + [f'inspired-by-{i}' for i in range(1, 11)]
    smart += q("SELECT DISTINCT id FROM entities WHERE type='SmartTracklist'")
    jobs = [pool.submit(one, account, 'smartTracklist', s, {'smartTracklistId': s}) for s in dict.fromkeys(smart)]
    jobs += [pool.submit(one, account, 'playlistFromSmartTracklist', s, {'smartTracklistId': s}, ladder=[(1, 100, True)])
             for s in dict.fromkeys(smart)]
    jobs += [pool.submit(one, account, 'flowConfig', f, {'flowConfigId': f})
             for f in q("SELECT DISTINCT id FROM entities WHERE type='FlowConfig'")]
    top_art = q("SELECT child_id FROM relations WHERE account=? AND relation LIKE 'PrivateUser.usageStats%mostStreamedArtists%' "
                "GROUP BY child_id ORDER BY min(position) LIMIT 5", account) or \
        q("SELECT child_id FROM relations WHERE account=? AND relation LIKE 'PrivateUser.userFavorites.rawArtists' LIMIT 5", account)
    other_art = q("SELECT child_id FROM relations WHERE account=? AND relation LIKE 'PrivateUser.usageStats%mostStreamedArtists%' "
                  "GROUP BY child_id ORDER BY min(position) LIMIT 3", other)
    fav_tr = q("SELECT child_id FROM relations WHERE account=? AND relation='PrivateUser.userFavorites.rawTracks' "
               "ORDER BY position LIMIT 5", account)
    other_tr = q("SELECT child_id FROM relations WHERE account=? AND relation='PrivateUser.userFavorites.rawTracks' "
                 "ORDER BY position LIMIT 3", other)
    for label, arts in (('soi', top_art), ('A+B', top_art[:3] + other_art)):
        if arts:
            jobs.append(pool.submit(one, account, 'artistMix', label, {'artistIds': arts}))
    for label, trs in (('soi', fav_tr), ('A+B', fav_tr[:3] + other_tr)):
        if trs:
            jobs.append(pool.submit(one, account, 'trackMix', label, {'trackIds': trs}))
            jobs.append(pool.submit(one, account, 'rawInfiniteTrackMix', label, {'trackIds': trs}))
    # concerts, charts par pays (marchés du brief), pages éditoriales, paywall, recherche
    for name, lat, lng in (('Paris', 48.8566, 2.3522), ('Lyon', 45.764, 4.8357), ('Marseille', 43.2965, 5.3698)):
        jobs.append(pool.submit(one, account, 'liveEventsRecommended', name, {'latitude': lat, 'longitude': lng}))
        jobs.append(pool.submit(one, account, 'liveEventsRecommendedClusters', name, {'latitude': lat, 'longitude': lng}))
    jobs.append(pool.submit(one, account, 'liveEventsFiltered', 'tous', {'types': enum_values('GraphLiveEventTypeInput'),
                                                                        'statuses': enum_values('GraphLiveEventStatusInput')}))
    country = next((f for f in T['Charts']['fields'] if f['name'] == 'country'), None)
    if country:
        ctype = base(country['type'])['name']
        for cc in ('FR', 'BR', 'DE', 'US', 'GB', 'BE'):
            for c in expand(ctype, [(QUERY, 'charts'), ('Charts', 'country')], 3, []):
                jobs.append(pool.submit(run, account, chain_name(c), cc, c, {1: {'countryCode': cc}}))
    for uri in ('home', 'explore', 'music', 'podcasts', 'channels/explore', 'kids', 'audiobooks', 'concerts', 'new-releases', 'charts'):
        jobs.append(pool.submit(one, account, 'dynamicPage', uri, {'uri': uri}))
    for ctx in enum_values('PaywallContextInput'):
        jobs.append(pool.submit(one, account, 'paywall', ctx, {'context': ctx, 'origin': 'hackathon'}))
    jobs.append(pool.submit(one, account, 'importMyLibraryRefreshInfo', '0%',
                            {'input': {'currentProgressPercentage': 0.0, 'estimatedRemainingSeconds': 0}}))
    names = q("SELECT json_extract(data,'$.name') FROM entities e JOIN relations r ON r.child_type='Artist' AND r.child_id=e.id "
              "AND e.type='Artist' WHERE r.account=? AND r.relation LIKE 'PrivateUser.usageStats%mostStreamedArtists%' "
              "GROUP BY e.id, e.data ORDER BY min(r.position) LIMIT 3", account)
    hist = q("SELECT json_extract(data,'$.query') FROM entities WHERE type LIKE 'SearchHistory%' LIMIT 3")
    for term in dict.fromkeys([n for n in names + hist if n]):
        jobs.append(pool.submit(one, account, 'search', term, {'query': term}))
        jobs.append(pool.submit(one, account, 'instantSearch', term, {'query': term}))
    for j in jobs:
        settle(j)
    jobs = []
    # sections et canaux découverts dans les pages, groupes, files d'écoute, concerts, clubs
    for sid in q("SELECT DISTINCT id FROM entities WHERE type LIKE '%Section'"):
        jobs.append(pool.submit(one, account, 'dynamicPageSection', sid, {'sectionId': sid}))
    for cid in q("SELECT DISTINCT id FROM entities WHERE type='Channel'"):
        jobs.append(pool.submit(one, account, 'channel', cid, {'channelId': cid}))
    for gid in q("SELECT DISTINCT child_id FROM relations WHERE account=? AND child_type='MusicTogetherGroup'", account):
        jobs.append(pool.submit(one, account, 'musicTogetherGroup', gid, {'musicTogetherGroupId': gid}))
        for mid in q("SELECT DISTINCT child_id FROM relations WHERE parent_id=? AND child_type='User'", gid):
            jobs.append(pool.submit(one, account, 'musicTogetherAffinity', f'{gid}/{mid}', {'musicTogetherGroupId': gid, 'memberId': mid}))
    for qid in q("SELECT DISTINCT id FROM entities WHERE type IN ('Queue', 'QueueContext')"):  # QueueMedia : ids de médias, pas de files (400 refus le 28/11)
        jobs.append(pool.submit(one, account, 'queueChunkByQueueId', qid, {'queueId': qid}))
    for eid in q("SELECT DISTINCT id FROM entities WHERE type='LiveEvent' LIMIT 60"):
        jobs.append(pool.submit(one, account, 'liveEvent', eid, {'liveEventId': eid}, ladder=[(2, 20, True), (1, 20, False)]))
    for did in q("SELECT DISTINCT id FROM entities WHERE type='DeezerClubItem'"):
        jobs.append(pool.submit(one, account, 'deezerClubItem', did, {'deezerClubItemId': did}))
    for typ, root, arg in (('Livestream', 'livestream', 'livestreamId'), ('Audiobook', 'audiobook', 'audiobookId'),
                           ('PromotionalVideo', 'promotionalVideo', 'videoId'), ('PromotedContent', 'promotedContent', 'promotedContentId')):
        for x in q('SELECT DISTINCT id FROM entities WHERE type=? LIMIT 20', typ):
            jobs.append(pool.submit(one, account, root, x, {arg: x}))
    blind = q("SELECT id FROM entities WHERE type='Playlist' AND json_extract(data,'$.blindTestable') IS NOT NULL "
              "AND accounts LIKE ? LIMIT 3", f'%{account}%')
    for pid in blind:
        jobs.append(pool.submit(one, account, 'blindTest', pid, {'id': pid, 'type': 'PLAYLIST'}))
    for tid in fav_tr[:3]:
        jobs.append(pool.submit(one, account, 'trackRemixConfig', tid, {'trackId': tid}))
    sample = {}
    for typ in ('Track', 'Artist', 'Album', 'Playlist', 'User', 'Podcast', 'LiveEvent'):
        x = q('SELECT id FROM entities WHERE type=? AND accounts LIKE ? LIMIT 1', typ, f'%{account}%')
        if x:
            sample[typ] = x[0]
    for typ, x in sample.items():
        jobs.append(pool.submit(one, account, 'node', typ, {'id': x}, ladder=[(1, 20, True)]))
    for j in jobs:
        settle(j)
    # catalogue en lots : titres, albums, artistes, podcasts, épisodes (une fois par identifiant, via le compte qui l'a vu)
    for typ, root, size, ladder in (('Track', 'tracksByIds', 50, [(2, 10, True), (1, 10, False)]),
                                    ('Album', 'albumsByIds', 50, [(1, 10, True), (0, 10, False)]),
                                    ('Artist', 'artistsByIds', 50, [(1, 10, True), (0, 10, False)]),
                                    ('Podcast', 'podcastsByIds', 50, [(1, 10, True)]),
                                    ('PodcastEpisode', 'podcastEpisodesByIds', 50, [(1, 10, True)])):
        # titres : ceux du compte (favoris, historique, stats, recos...) et ceux de ses playlists ; albums et artistes : ceux de ces titres
        core = ("SELECT child_id FROM relations WHERE account=? AND child_type='Track' AND (relation LIKE 'PrivateUser.%' "
                "OR relation LIKE 'SmartTracklist.%' OR relation LIKE 'FlowConfig.%' OR relation LIKE 'Flow.%' "
                f"OR (relation = 'Playlist.rawTracks' AND parent_id IN ({scope_pl.replace('?', repr(account))})))")
        if typ == 'Track':
            todo = q(core, account)
        elif typ == 'Album':
            todo = q(f"SELECT json_extract(data, '$.album.\"$ref\"[1]') FROM entities WHERE type='Track' AND id IN ({core.replace('?', repr(account))})")
            todo += q("SELECT child_id FROM relations WHERE account=? AND child_type='Album' AND relation LIKE 'PrivateUser.%'", account)
        elif typ == 'Artist':
            todo = q(f"SELECT child_id FROM relations WHERE child_type='Artist' AND relation LIKE 'Track.contributors%' AND parent_id IN ({core.replace('?', repr(account))})")
            todo += q("SELECT child_id FROM relations WHERE account=? AND child_type='Artist' AND relation LIKE 'PrivateUser.%'", account)
        else:
            todo = q("SELECT DISTINCT child_id FROM relations WHERE account=? AND child_type=?", account, typ)
        todo = [x for x in dict.fromkeys(todo) if x]
        progress(account, f'{root} : {len(todo)} identifiants')
        for chunk in batched(todo, size):
            jobs.append(pool.submit(one, account, root, ','.join(chunk), {'ids': chunk}, ladder=ladder, paginate=False))
        for j in jobs:
            settle(j)
        jobs = []
    # pages artistes détaillées : favoris et plus écoutés (top titres, discographie, artistes liés, concerts, playlists)
    deep = q("SELECT DISTINCT child_id FROM relations WHERE account=? AND child_type='Artist' AND "
             "(relation LIKE 'PrivateUser.userFavorites%' OR relation LIKE 'PrivateUser.usageStats%' OR relation LIKE 'PrivateUser.charts%')", account)
    for aid in deep[:200]:
        jobs.append(pool.submit(one, account, 'artist', aid, {'artistId': aid}, ladder=[(2, 25, True), (1, 25, False)],
                                paginate=False, heavy=True))
    for j in jobs:
        settle(j)
    pool.shutdown()


LIB_Q = """query Bibliotheque($ids: [String!]!) { tracksByIds(ids: $ids) { __typename id title releaseDate
  album { __typename id displayTitle releaseDate }
  contributors(first: 4, roles: [MAIN, FEATURED]) { edges { roles node { __typename ... on Artist { id name } } } }
  lyrics { __typename id text writers copyright } } }"""


def stage_library(account):
    """Bibliothèque du produit : artiste, album et paroles de chaque titre que lit profile() (playlists, favoris, top).
    Requête écrite à la main : la passe profonde générique dépassait la limite de complexité (25 000) et retombait sans liens."""
    from features import profile
    tids = list(profile(account)['tracks'])
    done = set(ids("SELECT variant FROM endpoint_status WHERE account=? AND endpoint='bibliotheque' AND ok=1", account))
    chunks = [c for c in batched(tids, 25) if 'lot ' + c[0] not in done]
    progress(account, f'bibliothèque : {len(tids)} titres, {len(chunks)} lots de 25 à faire')

    def go(chunk):
        variant, t0 = 'lot ' + chunk[0], time.time()
        http, res = gql(account, LIB_Q, {'ids': chunk})
        log_call(account, 'bibliotheque', variant, 0, {'ids': chunk}, LIB_Q, http, res, int((time.time() - t0) * 1000))
        n = store(account, res['data'], ('Query', f'bibliotheque|{variant}')) if res.get('data') else 0
        err = (res.get('errors') or [{}])[0].get('message')
        set_status(account, 'bibliotheque', variant, int(res.get('data') is not None), 1, 1, n, err[:200] if err else None)
    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(go, chunks))
    progress(account, 'bibliothèque : fini')


def stage_deep(account, other):
    """Passe profonde : ce qui coûte cher, sur ce qui compte le plus pour ce compte."""
    q = lambda sql, *p: ids(sql, *p)  # noqa: E731
    pool = ThreadPoolExecutor(WORKERS)
    other_id = q("SELECT id FROM entities WHERE type='User' AND accounts LIKE ? ORDER BY length(data) DESC LIMIT 1", f'%{other}%')
    jobs = []
    # favoris de l'autre compte recommandés à celui-ci, Flow échantillonné (6 titres calculés à chaque appel)
    if other_id:
        jobs.append(pool.submit(run, account, 'me.recommendations.favoriteTracksFromUser', other_id[0],
                                [(QUERY, 'me'), ('PrivateUser', 'recommendations'), ('PrivateUserRecommendations', 'favoriteTracksFromUser')],
                                {2: {'userId': other_id[0]}}, heavy=True))
    for i in range(12):
        jobs.append(pool.submit(run, account, 'me.flow', f'tirage {i + 1}', [(QUERY, 'me'), ('PrivateUser', 'flow')], heavy=True))
    for fid in q("SELECT DISTINCT id FROM entities WHERE type='FlowConfig'"):
        for i in range(3):
            jobs.append(pool.submit(one, account, 'flowConfig', f'{fid} tirage {i + 1}', {'flowConfigId': fid}, heavy=True))
    for j in jobs:
        settle(j)
    jobs = []
    # titres qui comptent : favoris, plus écoutés, historique récent -> titres liés, recommandations, paroles
    tracks = q("SELECT child_id FROM relations WHERE account=? AND child_type='Track' AND (relation LIKE 'PrivateUser.userFavorites%' "
               "OR relation LIKE 'PrivateUser.usageStats%' OR relation LIKE 'PrivateUser.listeningHistory%' OR relation LIKE 'PrivateUser.charts%' "
               "OR relation LIKE 'PrivateUser.recentlyPlayed%') GROUP BY child_id ORDER BY min(position)", account)
    progress(account, f'profond : {len(tracks)} titres')
    for chunk in batched(tracks, 10):
        jobs.append(pool.submit(one, account, 'tracksByIds', 'profond ' + ','.join(chunk), {'ids': chunk},
                                ladder=[(1, 10, True), (0, 10, False)], paginate=False, heavy=True))
    for j in jobs:
        settle(j)
    jobs = []
    # artistes : favoris, écoutés, puis les plus présents dans la bibliothèque ; albums favoris ; playlists du compte
    done = set(q("SELECT variant FROM endpoint_status WHERE account=? AND endpoint='artist' AND ok=1", account))
    arts = q("SELECT child_id FROM relations WHERE account=? AND child_type='Artist' GROUP BY child_id ORDER BY count(*) DESC", account)
    arts = [a for a in arts if a not in done][:150]
    progress(account, f'profond : {len(arts)} pages artistes')
    for aid in arts:
        jobs.append(pool.submit(one, account, 'artist', aid, {'artistId': aid}, ladder=[(2, 25, True), (1, 25, False)],
                                paginate=False, heavy=True))
    for alb in q("SELECT child_id FROM relations WHERE account=? AND child_type='Album' AND relation LIKE 'PrivateUser.userFavorites%'", account):
        jobs.append(pool.submit(one, account, 'album', alb, {'albumId': alb}, ladder=[(2, 50, True), (1, 50, False)],
                                paginate=False, heavy=True))
    for pid in q("SELECT child_id FROM relations WHERE account=? AND child_type='Playlist' AND relation='PrivateUser.playlists'", account):
        jobs.append(pool.submit(one, account, 'playlist', 'profond ' + pid, {'playlistId': pid}, ladder=[(1, 50, True), (0, 50, False)],
                                paginate=False, heavy=True))
    # recherches : artistes et genres préférés
    terms = q("SELECT json_extract(e.data,'$.name') FROM relations r JOIN entities e ON e.type='Artist' AND e.id=r.child_id "
              "WHERE r.account=? AND r.child_type='Artist' GROUP BY r.child_id, e.data ORDER BY count(*) DESC LIMIT 10", account)
    for row in CON.execute("SELECT data FROM raw WHERE account=? AND endpoint LIKE 'me.usageStats%' LIMIT 40", (account,)).fetchall():
        terms += re.findall(r'"genre": "([^"]+)"', row[0])
    for term in list(dict.fromkeys(t for t in terms if t))[:20]:
        jobs.append(pool.submit(one, account, 'search', 'profond ' + term, {'query': term}, ladder=[(2, 50, True), (1, 50, False)]))
    for j in jobs:
        settle(j)
    pool.shutdown()


def stage_lyrics():
    """Table lyrics : texte, lignes synchronisées, auteurs et copyright de chaque titre dont Pipe a renvoyé les paroles."""
    with DB_LOCK:
        CON.executescript('''CREATE TABLE IF NOT EXISTS lyrics(track_id TEXT PRIMARY KEY, lyrics_id TEXT, text TEXT,
            synchronized_lines TEXT, word_by_word TEXT, writers TEXT, copyright TEXT, licence TEXT);
            DELETE FROM lyrics;''')
        CON.execute('''INSERT INTO lyrics SELECT t.id, l.id, json_extract(l.data,'$.text'), json_extract(l.data,'$.synchronizedLines'),
            json_extract(l.data,'$.synchronizedWordByWordLines'), json_extract(l.data,'$.writers'), json_extract(l.data,'$.copyright'),
            json_extract(l.data,'$.licence') FROM entities t JOIN entities l ON l.type='Lyrics'
            AND l.id = json_extract(t.data, '$.lyrics."$ref"[1]') WHERE t.type='Track' ''')
        CON.commit()
        print('paroles :', CON.execute('SELECT count(*), count(text), count(synchronized_lines) FROM lyrics').fetchone(), flush=True)


def stage_reprocess():
    """Reconstruit relations (et complète entities) depuis la table raw, avec le propriétaire PrivateUser de chaque compte."""
    me_id = {}
    for acc in accounts.SLOTS:
        _, res = gql(acc, '{ me { id } }')
        me_id[acc] = str(((res.get('data') or {}).get('me') or {}).get('id'))
    with DB_LOCK:
        CON.execute('DELETE FROM relations')
        CON.commit()
        ids_ = [r[0] for r in CON.execute('SELECT call_id FROM raw ORDER BY call_id')]
    for chunk in batched(ids_, 300):
        with DB_LOCK:
            rows = CON.execute(f"SELECT account, endpoint, variant, data FROM raw WHERE call_id IN ({','.join(map(str, chunk))})").fetchall()
        for account, endpoint, variant, data in rows:
            d = json.loads(data)
            if isinstance(d, dict) and isinstance(d.get('me'), dict):
                d['me'].setdefault('__typename', 'PrivateUser')
                d['me'].setdefault('id', me_id[account])
            store(account, d, ('Query', f'{endpoint}|{variant}'), keep_entities=False)
    print('liens reconstruits :', CON.execute('SELECT count(*) FROM relations').fetchone()[0], flush=True)


def stage_relink(account_filter=None, prefix=None):
    """Recalcule les liens de toutes les réponses brutes en mémoire, puis les écrit par lots courts (INSERT OR REPLACE,
    rien n'est effacé) : les autres processus n'attendent jamais plus d'une seconde le verrou de la base."""
    me_id = {}
    for acc in accounts.SLOTS:
        _, res = gql(acc, '{ me { id } }')
        me_id[acc] = str(((res.get('data') or {}).get('me') or {}).get('id'))
    where, params = [], []
    if account_filter:
        where.append('account=?'); params.append(account_filter)
    if prefix:
        where.append('endpoint LIKE ?'); params.append(prefix + '%')
    with DB_LOCK:
        ids_ = [r[0] for r in CON.execute('SELECT call_id FROM raw' + (' WHERE ' + ' AND '.join(where) if where else '')
                                          + ' ORDER BY call_id', params)]
    buf, total = [], 0

    def flush():
        nonlocal buf, total
        for part in batched(buf, 3000):
            with DB_LOCK:
                CON.executemany('INSERT OR REPLACE INTO relations VALUES (?,?,?,?,?,?,?,?)', part)
                CON.commit()
        total += len(buf)
        buf = []
    for chunk in batched(ids_, 200):
        with DB_LOCK:
            rows = CON.execute(f"SELECT account, endpoint, variant, data FROM raw WHERE call_id IN ({','.join(map(str, chunk))})").fetchall()
        for account, endpoint, variant, data in rows:
            d = json.loads(data)
            if isinstance(d, dict) and isinstance(d.get('me'), dict):
                d['me'].setdefault('__typename', 'PrivateUser')
                d['me'].setdefault('id', me_id[account])
            buf += store(account, d, ('Query', f'{endpoint}|{variant}'), dry=True)
        if len(buf) > 60000:
            flush()
    flush()
    print('liens recalculés :', total, flush=True)


def stage_index():
    with DB_LOCK:
        CON.execute('DELETE FROM schema_index')
        for t in SCHEMA['types']:
            if t['name'].startswith('__') or not t.get('fields'):
                continue
            kind = 'query' if t['name'] == QUERY else 'mutation' if t['name'] == MUTATION else 'field'
            for f in t['fields']:
                args = ', '.join(f"{a['name']}: {gtype(a['type'])}" + (f" = {a['defaultValue']}" if a['defaultValue'] else '')
                                 for a in f['args'])
                CON.execute('INSERT INTO schema_index VALUES (?,?,?,?,?,?,?)', (kind, t['name'], f['name'], args,
                            gtype(f['type']), int(f['isDeprecated']), f.get('description')))
        CON.commit()
    print('index :', CON.execute("SELECT kind, count(*) FROM schema_index GROUP BY kind").fetchall())


def stage_simple():
    """Genres, label, type et nombre de titres de chaque album, via la Simple API publique (50 requêtes / 5 s)."""
    todo = ids("SELECT id FROM entities WHERE type='Album' AND id NOT IN (SELECT id FROM simple_album)")
    for i, aid in enumerate(todo):
        try:
            with urllib.request.urlopen(f'https://api.deezer.com/album/{aid}', timeout=20) as r:
                d = json.load(r)
        except Exception as e:  # noqa: BLE001
            d = {'error': str(e)}
        if isinstance(d.get('error'), dict) and d['error'].get('code') == 4:      # quota : on attend
            time.sleep(5)
            continue
        d.pop('tracks', None)
        with DB_LOCK:
            CON.execute('INSERT OR REPLACE INTO simple_album VALUES (?,?)', (aid, json.dumps(d, ensure_ascii=False)))
            if i % 50 == 0:
                CON.commit()
        time.sleep(0.12)
    CON.commit()
    print('albums Simple API :', len(todo))


def main():
    global CON
    CON = db()
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'dump'
    if cmd == 'index':
        stage_index()
    elif cmd == 'library':
        for acc in accounts.SLOTS:
            stage_library(acc)
        stage_lyrics()
    elif cmd == 'simple':
        stage_simple()
    elif cmd == 'all':                         # un seul processus, un seul écrivain : A et B en parallèle, sans verrou
        import threading as th

        def pipeline(s):
            other = next(o for o in accounts.SLOTS if o != s)
            for stage in (stage_me, stage_root):
                stage(s)
            stage_library(s)                       # d'abord ce que lit le produit : artiste, album et paroles de chaque titre
            stage_deep(s, other)
            stage_combos(s, other)
            progress(s, 'fini : ' + str(CON.execute('SELECT count(*), sum(ok) FROM endpoint_status WHERE account=?', (s,)).fetchone()))
        workers = [th.Thread(target=pipeline, args=(s,)) for s in accounts.SLOTS] + [th.Thread(target=stage_simple)]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        stage_relink()
        stage_lyrics()
        stage_simple()                             # albums apparus pendant la passe profonde
    elif cmd == 'relink':                      # relink [compte] [préfixe d'endpoint], ex. relink b me.
        stage_relink(*(sys.argv[2:4] + [None, None])[:2])
    elif cmd == 'reprocess':
        stage_reprocess()
    elif cmd == 'lyrics':
        stage_lyrics()
    elif cmd == 'deep':
        for s in [x for x in sys.argv[2:] if x in accounts.SLOTS] or list(accounts.SLOTS):
            stage_deep(s, next(o for o in accounts.SLOTS if o != s))
            stage_lyrics()
            print(s, 'profond :', CON.execute('SELECT count(*), sum(ok) FROM endpoint_status WHERE account=?', (s,)).fetchone(), flush=True)
    elif cmd in ('dump', 'me', 'root', 'combos'):
        slots = [s for s in sys.argv[2:] if s in accounts.SLOTS] or list(accounts.SLOTS)
        for s in slots:
            if cmd in ('dump', 'me'):
                stage_me(s)
                print(s, 'profil :', CON.execute('SELECT count(*), sum(ok) FROM endpoint_status WHERE account=?', (s,)).fetchone())
            if cmd in ('dump', 'root'):
                stage_root(s)
                print(s, 'racine :', CON.execute('SELECT count(*), sum(ok) FROM endpoint_status WHERE account=?', (s,)).fetchone())
        for s in slots:
            if cmd in ('dump', 'combos'):
                stage_combos(s, next(o for o in accounts.SLOTS if o != s))
                print(s, 'combinaisons :', CON.execute('SELECT count(*), sum(ok) FROM endpoint_status WHERE account=?', (s,)).fetchone())


if __name__ == '__main__':
    main()
