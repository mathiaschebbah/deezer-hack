"""Infos du profil. Le LLM qualifie chaque situation de vie, et le code n'accepte que les étiquettes prévues et les preuves réelles."""
import json
from pathlib import Path

from llm import llm
from prompts import PROFILE_QUALIFY

SITUATIONS = json.loads((Path(__file__).parent / 'situations.json').read_text(encoding='utf-8'))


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
