"""Call to action : chaque proposition du LLM est reliée à un objet Deezer réel, ou retirée."""


def targets(cta, pa, pb, shows):
    """Relie chaque call to action à un objet Deezer réel ; celui dont la cible ne se retrouve pas est retiré plutôt que simulé."""
    out = []
    for c in cta:
        t = c['cible'].strip().lower()
        if c['type'] == 'album':
            ids = {x['album_id'] for p in (pa, pb) for x in p['tracks'].values() if (x['album'] or '').lower() == t and x['album_id']}
            c['album_id'] = min(ids) if ids else None
            c['url'] = ids and f"https://www.deezer.com/album/{c['album_id']}"
        elif c['type'] == 'mix':
            lists = [[tid for tid, x in p['tracks'].items() if t in (a.lower() for a in x['artistes'])] for p in (pa, pb)]
            mixed = [tid for pair in zip(*lists) for tid in pair] + [tid for l in lists for tid in l[min(map(len, lists)):]]
            c['track_ids'] = list(dict.fromkeys(mixed))[:50]
            c['url'] = None
        elif c['type'] == 'concert':
            ev = next((e for e in shows if t in e['artistes'] or t == e['name'].lower()), None)
            c['live_event_id'], c['url'] = ev and ev['id'], None
        if c.get('album_id') or c.get('track_ids') or c.get('live_event_id'):
            out.append(c)
    return out
