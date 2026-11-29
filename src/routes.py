"""Routes de l'API : cartes, générations, actions Deezer, extraits audio."""
import json
import urllib.request

from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse

import generations
from deezer import actions

router = APIRouter(prefix='/api')


@router.get('/demo')
def demo():
    return generations.latest()[1]


@router.post('/generations', status_code=202)
def create_generation(tasks: BackgroundTasks):
    generation_id = generations.start()
    tasks.add_task(generations.run, generation_id)
    return {'id': generation_id, 'status': 'running'}


@router.get('/generations/{generation_id}')
def generation_status(generation_id: int):
    row = generations.get(generation_id)
    if row is None:
        raise HTTPException(404, 'génération inconnue')
    return {'id': row.id, 'status': row.status, 'error': row.error}


@router.post('/cta/{position}')
def cta(position: int):
    generation_id, payload = generations.latest()
    ctas = payload['texte']['cta']
    if not 0 <= position < len(ctas):
        raise HTTPException(404, 'call to action inconnu')
    done = generations.cta_result(generation_id, position)
    if done:
        return done
    names = tuple(payload[k]['features'].get('prenom') or k.upper() for k in 'ab')
    try:
        result = actions.run(ctas[position], names)
    except actions.Refused as e:
        return JSONResponse({'error': str(e)}, 502)
    except (RuntimeError, OSError) as e:
        return JSONResponse({'error': str(e)}, 503)
    generations.save_cta(generation_id, position, ctas[position]['type'], result)
    return result


@router.get('/preview/{track_id}')
def preview(track_id: str):
    if not track_id.isdigit():
        raise HTTPException(400, 'id invalide')
    with urllib.request.urlopen(f'https://api.deezer.com/track/{track_id}', timeout=10) as r:
        url = json.load(r).get('preview')
    if not url:
        raise HTTPException(404, "pas d'extrait")
    return RedirectResponse(url)
