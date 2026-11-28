"""Briques LLM partagées : appel OpenRouter, qualification par situation de vie (infos du profil), casse des noms propres.

Le code fixe les étiquettes possibles et vérifie chaque preuve citée : le LLM choisit et formule, il n'invente pas de fait.
"""
import json
import os
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

from prompts import PROFILE_QUALIFY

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


def endpoint():
    """Sur Nerdit, la passerelle IA de la box injecte OPENAI_* (la clé reste sur la machine) ; en local, OpenRouter direct."""
    if os.environ.get('OPENAI_BASE_URL'):
        return (os.environ['OPENAI_BASE_URL'].rstrip('/') + '/chat/completions',
                os.environ['OPENAI_API_KEY'], os.environ.get('OPENAI_MODEL', MODEL))
    return URL, api_key(), MODEL


def llm(system, user, schema, max_tokens=3000, temperature=0.5, model=None, effort=None):
    url, key, default = endpoint()
    model = model or default
    effort = effort or os.environ.get('INSIGHTS_EFFORT')
    body = {'model': model, 'max_tokens': max_tokens, 'usage': {'include': True},
            # sans effort demandé, pas de réflexion : sinon Haiku épuise les tokens à réfléchir et ne répond rien
            'reasoning': {'effort': effort} if effort else {'enabled': False},
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'out', 'strict': True, 'schema': schema}}}
    if temperature is not None:  # Haiku 5.5 refuse une température non par défaut : None la laisse au modèle
        body['temperature'] = temperature
    req = Request(url, data=json.dumps(body).encode(), method='POST',
                  headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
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


def qualify(feat):
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['labels'], 'properties': {'labels': {
        'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                                   'required': ['situation', 'etiquette', 'preuves', 'confiance'],
                                   'properties': {'situation': {'type': 'string', 'enum': [s['id'] for s in SITUATIONS]},
                                                  'etiquette': {'type': 'string'}, 'preuves': {'type': 'array', 'items': {'type': 'string'}},
                                                  'confiance': {'type': 'string', 'enum': ['haute', 'moyenne', 'basse']}}}}}}
    user = 'Index :\n' + json.dumps(SITUATIONS, ensure_ascii=False) + '\n\nFeatures :\n' + json.dumps(feat, ensure_ascii=False)
    out, metrics = llm(PROFILE_QUALIFY, user, schema)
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


def fix_case(text, names):
    """Le ton met les phrases en minuscules : on rend leur casse exacte aux noms propres connus, puis la minuscule initiale."""
    for n in (n for n in names if len(n) >= 3):  # "T" ou "L" comme nom d'artiste casserait t'a, l'écoutes
        text = re.sub(r'(?<![\w])' + re.escape(n) + r'(?![\w])', n, text, flags=re.IGNORECASE)
    return text
