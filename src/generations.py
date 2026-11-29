"""Générations de cartes : lancées en tâche de fond, rangées dans Postgres, avec demo.json comme instantané de secours."""
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from database import Session
from models import CtaAction, Generation

SEED = Path(__file__).parent / 'data' / 'demo.json'
STALE = timedelta(minutes=10)
log = logging.getLogger('crossfade.generations')


def now():
    return datetime.now(timezone.utc)


def latest():
    """La dernière génération réussie, ou l'instantané si la base est vide ou absente. Renvoie (id, contenu)."""
    try:
        with Session() as s:
            row = s.scalars(select(Generation).where(Generation.status == 'done').order_by(Generation.finished_at.desc()).limit(1)).first()
            if row:
                return row.id, row.payload
    except OperationalError:
        log.warning('base indisponible : instantané demo.json servi')
    return None, json.loads(SEED.read_text(encoding='utf-8'))


def start():
    with Session() as s:
        row = Generation(status='running')
        s.add(row)
        s.commit()
        return row.id


def run(generation_id):
    from build import build
    from cards.generate import CARDS_MODEL
    try:
        payload, status, error = build(), 'done', None
    except Exception as e:
        log.exception('génération %s en échec', generation_id)
        payload, status, error = None, 'failed', f'{type(e).__name__}: {e}'[:500]
    with Session() as s:
        row = s.get(Generation, generation_id)
        row.status, row.payload, row.error, row.model, row.finished_at = status, payload, error, CARDS_MODEL, now()
        row.cost_usd = ((payload or {}).get('metriques') or {}).get('cartes', {}).get('cout_usd')
        s.commit()


def get(generation_id):
    with Session() as s:
        row = s.get(Generation, generation_id)
        if row and row.status == 'running' and now() - row.started_at > STALE:
            row.status, row.error, row.finished_at = 'failed', 'génération interrompue', now()
            s.commit()
        return row


def cta_result(generation_id, position):
    if generation_id is None:
        return None
    with Session() as s:
        row = s.get(CtaAction, (generation_id, position))
        return row.result if row else None


def save_cta(generation_id, position, kind, result):
    if generation_id is None:
        return
    with Session() as s:
        s.merge(CtaAction(generation_id=generation_id, position=position, kind=kind, result=result))
        s.commit()
