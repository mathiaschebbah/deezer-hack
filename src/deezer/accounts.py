"""Jetons Deezer des comptes A et B, gardés dans le .env racine et renouvelés automatiquement.

Usage :
    from deezer.accounts import pipe
    pipe('a', '{ me { user { name } } }')

En prod, DEEZER_TOKENS_FILE désigne le fichier du volume persistant, et les variables DEEZER_* l'initialisent.

Le jeton d'accès expire vite. Le jeton de renouvellement, valable environ un mois, sert à en obtenir un nouveau, puis
les deux sont réécrits dans .env, que lisent la connexion (connect/) et les scripts.
"""
import base64
import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

ENV = Path(os.environ.get('DEEZER_TOKENS_FILE') or (Path(os.environ['NERDIT_DATA_DIR']) / 'deezer.env' if os.environ.get('NERDIT_DATA_DIR')
                                                     else Path(__file__).resolve().parents[2] / '.env'))
TOKEN_URL = 'https://oauth.deezer.com/token'
PIPE_URL = 'https://pipe.deezer.com/api'
SLOTS = ('a', 'b')


def jwt_exp(token):
    """Renvoie la date d'expiration inscrite dans le jeton (claim exp), ou None si le jeton n'est pas un JWT lisible.
    C'est elle qui compte : Deezer annonce environ une heure dans expires_in, mais le jeton ne vit que six minutes."""
    try:
        payload = token.split('.')[1]
        payload += '=' * (-len(payload) % 4)
        return float(json.loads(base64.urlsafe_b64decode(payload))['exp'])
    except (IndexError, ValueError, KeyError, TypeError):
        return None


def key(slot, field):
    return f'DEEZER_SLOT_{slot.upper()}_{field}'


def read_env(path=ENV):
    values = {k: v for k, v in os.environ.items() if k.startswith('DEEZER_')}
    if Path(path).is_file():
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = (part.strip() for part in line.split('=', 1))
                if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
                    v = v[1:-1]
                values[k] = v
    return values


def write_env(updates, path=ENV):
    """Remplace ou ajoute les clés données sans toucher au reste du fichier. L'écriture est atomique, et seul le propriétaire peut lire le fichier."""
    path = Path(path)
    lines = path.read_text(encoding='utf-8').splitlines() if path.is_file() else []
    left = dict(updates)
    for i, line in enumerate(lines):
        match = re.match(r'\s*([A-Za-z_][A-Za-z0-9_]*)\s*=', line)
        if match and match.group(1) in left:
            lines[i] = f'{match.group(1)}={left.pop(match.group(1))}'
    lines += [f'{k}={v}' for k, v in left.items()]
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.env.')
    with os.fdopen(fd, 'w', encoding='utf-8') as out:
        out.write('\n'.join(lines).rstrip('\n') + '\n')
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def save_slot(slot, name, access, refresh, expires_at, path=ENV):
    write_env({key(slot, 'NAME'): name, key(slot, 'ACCESS_TOKEN'): access,
               key(slot, 'REFRESH_TOKEN'): refresh, key(slot, 'TOKEN_EXPIRES_AT'): str(int(expires_at))}, path)


def _post(url, payload, headers=None):
    req = Request(url, data=json.dumps(payload).encode(), method='POST',
                  headers={'Content-Type': 'application/json', 'Accept': 'application/json', **(headers or {})})
    with urlopen(req, timeout=30) as response:
        return json.load(response)


def access_token(slot, path=ENV, now=time.time, post=_post, force=False):
    """Renvoie un jeton d'accès valide pour le compte A ou B, après l'avoir renouvelé et réécrit dans .env s'il expire dans moins de 30 s."""
    if slot not in SLOTS:
        raise ValueError('compte inconnu : ' + slot)
    env = read_env(path)
    access, refresh = env.get(key(slot, 'ACCESS_TOKEN'), ''), env.get(key(slot, 'REFRESH_TOKEN'), '')
    if not refresh:
        raise RuntimeError(f'Compte {slot.upper()} non connecté : connecte-le depuis http://localhost:3000')
    expires = float(env.get(key(slot, 'TOKEN_EXPIRES_AT') or 0))
    if jwt_exp(access):
        expires = min(expires, jwt_exp(access))
    if access and not force and expires > now() + 30:
        return access
    data = post(TOKEN_URL, {'grant_type': 'refresh_token', 'client_id': env.get('DEEZER_CLIENT_ID', ''), 'refresh_token': refresh})
    if not data.get('access_token') or not data.get('expires_in'):
        raise RuntimeError(f'Renouvellement refusé pour le compte {slot.upper()} : reconnecte-le depuis http://localhost:3000')
    expires = now() + float(data['expires_in'])
    if jwt_exp(data['access_token']):
        expires = min(expires, jwt_exp(data['access_token']))
    save_slot(slot, env.get(key(slot, 'NAME'), ''), data['access_token'], data.get('refresh_token') or refresh, expires, path)
    return data['access_token']


def pipe(slot, query, variables=None, path=ENV):
    """Envoie une requête GraphQL à Pipe au nom du compte A ou B."""
    return _post(PIPE_URL, {'query': query, 'variables': variables or {}},
                 {'Authorization': 'Bearer ' + access_token(slot, path)})
