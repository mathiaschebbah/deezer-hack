"""Appel LLM en sortie structurée (OpenRouter en local, passerelle IA de Nerdit en prod) et casse des noms propres."""
import json
import os
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).parent
URL = 'https://openrouter.ai/api/v1/chat/completions'
MODEL = os.environ.get('INSIGHTS_MODEL', 'anthropic/claude-haiku-5.5')


def api_key():
    key = os.environ.get('OPENROUTER_API_KEY', '')
    env = ROOT.parent / 'starter' / '.env'
    if not key and env.is_file():
        key = next((l.split('=', 1)[1].strip() for l in env.read_text(encoding='utf-8').splitlines()
                    if l.startswith('OPENROUTER_API_KEY=')), '')
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY manquante (variable d'environnement ou starter/.env)")
    return key


def llm(system, user, schema, max_tokens=3000, temperature=None, model=None, effort=None):
    url, key = URL, api_key()
    model = model or MODEL
    effort = effort or os.environ.get('INSIGHTS_EFFORT')
    body = {'model': model, 'max_tokens': max_tokens, 'usage': {'include': True},
            'reasoning': {'effort': effort} if effort else {'enabled': False},
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'out', 'strict': True, 'schema': schema}}}
    if temperature is not None:
        body['temperature'] = temperature
    req = Request(url, data=json.dumps(body).encode(), method='POST',
                  headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    t = time.time()
    with urlopen(req, timeout=90) as r:
        res = json.load(r)
    text = res['choices'][0]['message']['content']
    return json.loads(text[text.find('{'):text.rfind('}') + 1]), {
        'secondes': round(time.time() - t, 1), 'cout_usd': res.get('usage', {}).get('cost')}


def fix_case(text, names):
    """Le ton met les phrases en minuscules : on rend leur casse exacte aux noms propres connus, puis la minuscule initiale."""
    for n in (n for n in names if len(n) >= 3):
        text = re.sub(r'(?<![\w])' + re.escape(n) + r'(?![\w])', n, text, flags=re.IGNORECASE)
    return text
