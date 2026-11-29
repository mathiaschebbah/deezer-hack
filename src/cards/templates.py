"""Moteur à gabarits. Hors ligne, un LLM écrit des structures de phrases par famille de faits, avec des slots typés.
À la consultation, le code choisit les faits de la paire, remplit les structures et revérifie chaque carte, sans appel LLM.

    cd src && ../.venv/bin/python -m cards.templates write      # régénère data/templates.json (hors ligne, une fois)
"""
import hashlib
import json
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cards.checks import check, markers, opening
from cards.cta import targets
from llm import fix_case, llm
from prompts import PAR_SECTION, SECTIONS, STRUCTURE_JUDGE, TEMPLATES, TEMPLATES_REVIEW

LIBRARY = Path(__file__).resolve().parents[1] / 'data' / 'templates.json'
TEMPLATES_MODEL = 'anthropic/claude-opus-5.5'
PER_SECTION = 8

# Sections où chaque famille de faits peut servir, d'après les sections du prompt DATA_CARDS : un point commun pour
# "entendre", un débat pour "embrouille", et ce que MOI montre de lui pour le rêve niche et la take.
SECTIONS_OF = {'commun': ['entendre'], 'debat': ['embrouille', 'take'], 'moi': ['reve', 'take'], 'insolite': ['reve', 'take']}
CTA_SLOT = {'mix': 'artiste', 'album': 'album', 'concert': 'artiste'}

SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['structures'], 'properties': {'structures': {
    'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                               'required': ['section', 'forme', 'card', 'reaction', 'ouverture', 'surprise'],
                               'properties': {'section': {'type': 'string', 'enum': list(SECTIONS)}, 'forme': {'type': 'string'},
                                              'card': {'type': 'string'}, 'reaction': {'type': 'string'},
                                              'ouverture': {'type': 'string'}, 'surprise': {'type': 'integer'}}}}}}
REVIEW_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['structures'], 'properties': {'structures': {
    'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                               'required': ['index', 'garder', 'raison', 'card', 'reaction', 'ouverture'],
                               'properties': {'index': {'type': 'integer'}, 'garder': {'type': 'boolean'}, 'raison': {'type': 'string'},
                                              'card': {'type': 'string'}, 'reaction': {'type': 'string'},
                                              'ouverture': {'type': 'string'}}}}}}
CTA_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['textes'],
              'properties': {'textes': {'type': 'array', 'items': {'type': 'string'}}}}


def family(f):
    """Clé de la famille d'un fait : son genre, plus le sens de la comparaison quand il compte."""
    return f"{f['genre']}.{f['slots']['sens']}" if 'sens' in f['slots'] else f['genre']


# --- Hors ligne : un LLM compile la bibliothèque -------------------------------------------------------------------------

def mask(f):
    """Phrase type d'un fait réel : son texte, valeurs remplacées par leurs slots. None si deux slots se confondent."""
    text, vals = f['fait'], {k: str(v) for k, v in f['slots'].items() if k != 'sens' and v != ''}
    if len(set(vals.values())) < len(vals):
        return None
    for k, v in sorted(vals.items(), key=lambda kv: -len(kv[1])):
        text, n = re.subn(r'(?<![\w{])' + re.escape(v) + r'(?![\w}])', '{' + k + '}', text)
        if not n:
            return None
    return text


def families(facts):
    """Une phrase type par famille présente dans les faits, avec ses slots et ses sections."""
    out = {}
    for f in facts:
        key = family(f)
        phrase = key not in out and mask(f)
        if phrase:
            out[key] = {'fait_type': phrase, 'slots': sorted(k for k in f['slots'] if k not in ('sens', 'autres')),
                        'sections': SECTIONS_OF[f['famille']]}
    return out


def _write_family(key, fam):
    payload = {'famille': key, 'fait_type': fam['fait_type'], 'slots': fam['slots'],
               'sections': {s: SECTIONS[s] for s in fam['sections']}, 'nombre_par_section': PER_SECTION}
    out, m = llm(TEMPLATES, json.dumps(payload, ensure_ascii=False), SCHEMA, max_tokens=6000, model=TEMPLATES_MODEL, effort='low')
    drafts = [x for x in out['structures'] if x['section'] in fam['sections']]
    review = {'fait_type': fam['fait_type'], 'slots': fam['slots'],
              'structures': [{'index': i, **{k: d[k] for k in ('section', 'card', 'reaction', 'ouverture')}} for i, d in enumerate(drafts)]}
    rev, m2 = llm(TEMPLATES_REVIEW, json.dumps(review, ensure_ascii=False), REVIEW_SCHEMA, max_tokens=8000, model=TEMPLATES_MODEL,
                  effort='medium')
    keep, dropped = [], []
    for r in rev['structures']:
        if not 0 <= r['index'] < len(drafts):
            continue
        t = {**drafts[r['index']], **{k: r[k] for k in ('card', 'reaction', 'ouverture')}}
        used = set(re.findall(r'\{(\w+)\}', t['card'] + t['reaction'] + t['ouverture']))
        if r['garder'] and used <= set(fam['slots']) and re.search(r'\{\w+\}', t['card']):
            keep.append({'id': f"{key}.{t['section']}.{r['index']:02d}", 'famille': key, 'slots': sorted(used), **t, 'prior': 0.0})
        else:
            dropped.append({'card': drafts[r['index']]['card'], 'raison': r['raison']})
    return keep, {'cout_usd': (m['cout_usd'] or 0) + (m2['cout_usd'] or 0), 'ecartees': dropped}


def _write_cta(kind):
    payload = {'cta': kind, 'slot': CTA_SLOT[kind], 'nombre': PER_SECTION}
    out, m = llm(TEMPLATES, json.dumps(payload, ensure_ascii=False), CTA_SCHEMA, max_tokens=2000, model=TEMPLATES_MODEL, effort='low')
    return [{'id': f'cta.{kind}.{i:02d}', 'type': kind, 'texte': t} for i, t in enumerate(out['textes'])
            if set(re.findall(r'\{(\w+)\}', t)) <= {CTA_SLOT[kind]}], m


def write(facts, path=LIBRARY):
    """Compile la bibliothèque à partir des familles observées dans les faits. En prod, les faits viennent de toute la base."""
    t = time.time()
    fams = families(facts)
    with ThreadPoolExecutor(8) as ex:
        written = list(ex.map(lambda k: _write_family(k, fams[k]), fams))
        ctas = list(ex.map(_write_cta, CTA_SLOT))
    old = load(path) if Path(path).is_file() else {}
    priors = {(s['id'], s['card']): s['prior'] for s in old.get('structures', [])}  # un prior ne suit que la même phrase
    lib = {'version': hashlib.sha1(json.dumps([f for f, _ in written], ensure_ascii=False).encode()).hexdigest()[:8],
           'modele': TEMPLATES_MODEL, 'cout_usd': round(sum((m['cout_usd'] or 0) for _, m in written + ctas), 4),
           'secondes': round(time.time() - t, 1), 'familles': fams,
           'structures': [{**s, 'prior': priors.get((s['id'], s['card']), 0.0)} for f, _ in written for s in f],
           'ecartees_a_la_relecture': sum(len(m['ecartees']) for _, m in written),
           'cta': [c for f, _ in ctas for c in f]}
    Path(path).write_text(json.dumps(lib, ensure_ascii=False, indent=1), encoding='utf-8')
    return lib


JUDGE_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['notes'], 'properties': {'notes': {
    'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['fidele', 'naturel', 'envie'],
                               'properties': {'fidele': {'type': 'boolean'}, 'naturel': {'type': 'integer'}, 'envie': {'type': 'integer'}}}}}}
MIN_NOTE = 6


def _judge_family(structs, sample):
    cards = [{'en_tete': SECTIONS[s['section']], **{k: _fill(s[k], sample['slots']) for k in ('card', 'reaction', 'ouverture')},
              'fait': sample['fait']} for s in structs]
    out, m = llm(STRUCTURE_JUDGE, json.dumps({'cartes': cards}, ensure_ascii=False), JUDGE_SCHEMA, max_tokens=4000,
                 model=TEMPLATES_MODEL, effort='low')
    return out['notes'], m


def score(lib, samples, path=LIBRARY):
    """Note chaque structure remplie avec un vrai fait de sa famille, et garde celles qui passent MIN_NOTE sur 10 sans mentir."""
    groups = {}
    for s in lib['structures']:
        if s['famille'] in samples and set(s['slots']) <= set(samples[s['famille']]['slots']):
            groups.setdefault(s['famille'], []).append(s)
    with ThreadPoolExecutor(8) as ex:
        res = dict(zip(groups, ex.map(lambda k: _judge_family(groups[k], samples[k]), groups)))
    for k, (notes, _) in res.items():
        for s, n in zip(groups[k], notes):
            s['note'] = (n['naturel'] + n['envie']) if n['fidele'] else 0
    before = len(lib['structures'])
    lib['structures'] = [s for s in lib['structures'] if s.get('note', MIN_NOTE) >= MIN_NOTE]
    lib['notation'] = {'retirees': before - len(lib['structures']), 'seuil_sur_10': MIN_NOTE,
                       'cout_usd': round(sum(m['cout_usd'] or 0 for _, m in res.values()), 4)}
    Path(path).write_text(json.dumps(lib, ensure_ascii=False, indent=1), encoding='utf-8')
    return lib


def load(path=LIBRARY):
    return json.loads(Path(path).read_text(encoding='utf-8'))


# --- À la consultation : remplissage déterministe, sans LLM --------------------------------------------------------------

VOWEL = re.compile(r"^[aeiouyhàâéèêëîïôûœ]", re.I)


def _fill(text, slots):
    """Remplace les slots et fait l'élision devant une voyelle ("de Orage" devient "d'Orage")."""
    text = re.sub(r"\b(de|que) \{(\w+)\}", lambda m: (m.group(1)[:-1] + "'" if VOWEL.match(str(slots[m.group(2)])) else m.group(1) + ' ')
                  + str(slots[m.group(2)]), text)
    return re.sub(r"\{(\w+)\}", lambda m: str(slots[m.group(1)]), text)


def _hides_moi(s, f):
    """Un débat où MOI ne prend pas parti : la carte cite le camp de TOI (album_toi, annee_toi) sans le sien."""
    if s['section'] not in ('embrouille', 'take'):
        return False
    card = set(re.findall(r'\{(\w+)\}', s['card']))
    return any(k.endswith('_toi') and k[:-4] + '_moi' in f['slots'] and k[:-4] + '_moi' not in card for k in card)


def render(pa, pb, facts, raw, shows, seed=0, lib=None):
    """Écrit le jeu de cartes de la paire à partir de la bibliothèque. Même seed, même jeu ; une autre seed fait tourner les structures."""
    t = time.perf_counter()
    lib = lib or load()
    rng = random.Random(seed)
    names = {pa['prenom'].lower(), pb['prenom'].lower()}
    by_fam = {}
    for s in lib['structures']:
        by_fam.setdefault((s['famille'], s['section']), []).append(s)
    cands, rejected = [], []
    for fid, f in facts.items():
        key = family(f)
        for section in SECTIONS_OF[f['famille']]:
            for s in by_fam.get((key, section), []):
                if not set(s['slots']) <= set(f['slots']) or _hides_moi(s, f):
                    continue
                c = {'section': section, 'forme': s['forme'], 'faits': [fid], 'preuves': [], 'surprise': s['surprise'],
                     'structure': s['id'], 'genre': f['genre'], 'force': f['force'], 'prompt': SECTIONS[section],
                     **{k: _fill(s[k], f['slots']) for k in ('card', 'reaction', 'ouverture')}}
                cited = sorted({p['ref'] for p in f['preuves'] if p['kind'] in ('artiste', 'album', 'playlist')}
                               | {str(v) for v in f['slots'].values() if isinstance(v, str)}, key=len, reverse=True)
                for k in ('card', 'reaction', 'ouverture'):
                    c[k] = fix_case(c[k], cited)
                c['rejet'] = check(c, facts, raw, names)
                c['score'] = (s.get('note', MIN_NOTE) + min(f['force'], 3) / 2 + s['prior'] + lib.get('priors_section', {}).get(f'{key}|{section}', 0)
                              + rng.random() * 3)
                (rejected if c['rejet'] else cands).append(c)
    picked, used = [], set()
    for c in sorted(cands, key=lambda c: -c['score']):
        same = [p for p in picked if p['section'] == c['section']]
        if (len(same) < PAR_SECTION[c['section']] and c['faits'][0] not in used and all(p['genre'] != c['genre'] for p in same)
                and all(opening(p) != opening(c) for p in picked) and not markers(c) & {m for p in picked for m in markers(p)}
                and all(p['structure'].rsplit('.', 1)[0] != c['structure'].rsplit('.', 1)[0] or p['section'] != c['section'] for p in picked)):
            picked.append(c)
            used.add(c['faits'][0])
    picked.sort(key=lambda c: list(SECTIONS).index(c['section']))
    for c in picked:
        c['faits_texte'] = [facts[i]['fait'] for i in c['faits']]
    cta = _cta(picked, facts, lib, shows, rng)
    ms = round((time.perf_counter() - t) * 1000, 1)
    return {'insights': picked, 'rejetes': rejected[:30], 'cta': targets(cta, pa, pb, shows), 'nb_proposes': len(cands) + len(rejected),
            'nb_faits': len(facts)}, {'secondes': 0, 'cout_usd': 0, 'appels': 0, 'millisecondes': ms, 'bibliotheque': lib['version']}


def _concert(shows, facts):
    """L'artiste du premier concert proche qui apparaît dans un fait de la paire, sinon celui du premier concert."""
    named = {str(v).lower(): str(v) for f in facts.values() for k, v in f['slots'].items() if k == 'artiste'}
    for e in shows:
        for a in e['artistes']:
            if a in named:
                return named[a]
    if shows:
        e, a = shows[0], shows[0]['artistes'][0]
        i = e['name'].lower().find(a)
        return e['name'][i:i + len(a)] if i >= 0 else a
    return None


def _cta(picked, facts, lib, shows, rng):
    """Les trois CTA : Shaker sur l'artiste commun le plus rare, album préféré de MOI dans un débat, concert proche."""
    fs = sorted(facts.values(), key=lambda f: -f['force'])
    targets_ = {'mix': next((f['slots']['artiste'] for f in fs if f['genre'] in ('artiste_rare', 'meme_like')), None),
                'album': next((f['slots']['album_moi'] for f in fs if f['genre'] == 'team_album'), None),
                'concert': _concert(shows, facts)}
    out = []
    for kind, target in targets_.items():
        texts = [c for c in lib['cta'] if c['type'] == kind]
        if target and texts:
            out.append({'type': kind, 'cible': target, 'texte': _fill(rng.choice(texts)['texte'], {CTA_SLOT[kind]: target})})
    return out


def all_facts():
    """Les faits des deux sens de la paire (MOI lit TOI d'abord, puis TOI lit MOI) : toutes les familles observables ici.
    Le sens inverse passe en premier pour que la notation hors ligne serve des faits que la démo n'affiche pas."""
    from database import Session
    from cards.facts import mine
    from listening.profile import profile
    pa, pb = profile('a'), profile('b')
    with Session() as s:
        return list(mine(pb, pa, s)[0].values()) + list(mine(pa, pb, s)[0].values())


def samples(facts):
    out = {}
    for f in facts:
        out.setdefault(family(f), f)
    return out


if __name__ == '__main__' and sys.argv[1:2] in (['write'], ['score']):
    facts = all_facts()
    lib = write(facts) if sys.argv[1] == 'write' else load()
    lib = score(lib, samples(facts))
    print(len(lib['structures']), 'structures,', len(lib['cta']), 'CTA,', lib.get('cout_usd'), '$ écriture,', lib['notation'])
