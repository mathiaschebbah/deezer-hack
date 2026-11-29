"""Les call to action exécutés au nom de TOI (compte A), avec des mutations Pipe validées sur les vrais comptes."""
from deezer import accounts

FAVORITE_ALBUM = 'mutation($id: String!) { addAlbumToFavorite(albumId: $id) { favoritedAt } }'
CONCERT_ALERT = 'mutation($id: String!) { subscribeToLiveEventNotification(liveEventId: $id) { status } }'
CREATE_PLAYLIST = 'mutation($in: PlaylistCreateMutationInput!) { createPlaylist(input: $in) { playlist { id } } }'
ADD_TRACKS = ('mutation($in: PlaylistAddTracksMutationInput!) { addTracksToPlaylist(input: $in) { '
              '... on PlaylistAddTracksOutput { addedTrackIds } ... on PlaylistAddTracksError { isNotAllowed } } }')


class Refused(Exception):
    pass


def _data(res, field):
    if res.get('errors') or not (res.get('data') or {}).get(field):
        raise Refused((res.get('errors') or [{}])[0].get('message', "Deezer a refusé l'action"))
    return res['data'][field]


def run(cta):
    if cta['type'] == 'album':
        _data(accounts.pipe('a', FAVORITE_ALBUM, {'id': cta['album_id']}), 'addAlbumToFavorite')
        return {'url': cta['url'], 'etat': 'Ajouté aux favoris'}
    if cta['type'] == 'concert':
        if not _data(accounts.pipe('a', CONCERT_ALERT, {'id': cta['live_event_id']}), 'subscribeToLiveEventNotification')['status']:
            raise Refused('Deezer refuse les alertes pour un concert déjà commencé')
        return {'url': None, 'etat': 'Alerte concert activée'}
    created = _data(accounts.pipe('a', CREATE_PLAYLIST, {'in': {
        'title': f"{cta['cible']} · Écho", 'description': cta['texte'], 'isPrivate': False, 'isCollaborative': True}}), 'createPlaylist')
    pid = created['playlist']['id']
    if _data(accounts.pipe('a', ADD_TRACKS, {'in': {'playlistId': pid, 'trackIds': cta['track_ids']}}), 'addTracksToPlaylist').get('isNotAllowed'):
        raise Refused("Deezer n'a pas autorisé l'ajout des titres")
    return {'url': f'https://www.deezer.com/playlist/{pid}', 'etat': 'Playlist créée sur Deezer'}
