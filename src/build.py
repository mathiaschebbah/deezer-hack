"""Assemble les données de l'appli : profils lus en base, Data Cards, icebreakers, CTA, infos du profil et mix."""
import os
from concurrent.futures import ThreadPoolExecutor

from cards import templates
from cards.facts import mine
from cards.generate import CARDS_MODEL, generate
from database import Session
from listening.profile import commun, concerts, features, profile
from listening.qualify import qualify
from llm import MODEL


def mix_pool(pa, pb):
    pool = []
    for key, p in (('a', pa), ('b', pb)):
        seen = set()
        for pl in p['playlists'][:40]:
            for tid in pl['titres'][:12]:
                t = p['tracks'].get(tid)
                if t and tid not in seen:
                    seen.add(tid)
                    pool.append({'id': tid, 'titre': t['titre'], 'artiste': t['artiste'], 'de': key, 'playlist': pl['titre'],
                                 'lufs': t['volume'], 'tempo_bpm': t['bpm']})
    return pool


ENGINE = os.environ.get('CARDS_ENGINE', 'gabarits')


def cards(pa, pb, shows, seed=0):
    """Gabarits par défaut : aucun appel LLM à la consultation. CARDS_ENGINE=llm écrit les cartes avec un LLM, comme après un match."""
    if ENGINE == 'llm':
        return generate(pa, pb, shows)
    with Session() as s:
        facts, raw = mine(pa, pb, s)
    return templates.render(pa, pb, facts, raw, shows, seed=seed)


def engine_label():
    return CARDS_MODEL if ENGINE == 'llm' else f"gabarits {templates.load()['version']}"


def build(seed=0):
    pa, pb = profile('a'), profile('b')
    fa, fb = features(pa), features(pb)
    shows = concerts(pa, pb)
    with ThreadPoolExecutor(2) as ex:
        cards_job, qualify_job = ex.submit(cards, pa, pb, shows, seed), ex.submit(qualify, fb)
        (x, mx), (labels, rejected, mq) = cards_job.result(), qualify_job.result()
    text = {'cards_b': [{'titre': c['prompt'], 'texte': c['card'], 'type': c['section'], 'reaction': c['reaction']} for c in x['insights']],
            'icebreakers': [{'question': c['ouverture'], 'situation': c['section']} for c in x['insights']],
            'cta': x['cta']}
    note = (f"Vrais comptes Deezer : {pa['prenom']} ({len(pa['playlists'])} playlists, {fa['habitudes']['mois_couverts']} mois de stats) "
            f"et {pb['prenom']} ({len(pb['playlists'])} playlists, {fb['habitudes']['mois_couverts']} mois de stats), lus dans le dump Pipe.")
    return {'note': note, 'a': {'features': fa}, 'b': {'features': fb, 'labels': labels, 'rejets': rejected},
            'commun': commun(pa, pb, fa, fb, shows), 'texte': text, 'mix': mix_pool(pa, pb), 'exploration': x,
            'metriques': {'modeles': {'cartes': engine_label(), 'infos_profil': MODEL}, 'cartes': mx, 'infos_profil': mq}}
