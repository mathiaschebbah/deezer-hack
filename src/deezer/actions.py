"""Les call to action exécutés au nom de TOI (compte A), avec des mutations Pipe validées sur les vrais comptes."""
import time

from deezer import accounts

FAVORITE_ALBUM = 'mutation($id: String!) { addAlbumToFavorite(albumId: $id) { favoritedAt } }'
CONCERT_ALERT = 'mutation($id: String!) { subscribeToLiveEventNotification(liveEventId: $id) { status } }'
CREATE_PLAYLIST = 'mutation($in: PlaylistCreateMutationInput!) { createPlaylist(input: $in) { playlist { id } } }'
ADD_TRACKS = ('mutation($in: PlaylistAddTracksMutationInput!) { addTracksToPlaylist(input: $in) { '
              '... on PlaylistAddTracksOutput { addedTrackIds } ... on PlaylistAddTracksError { isNotAllowed } } }')
GROUPS = 'query { me { musicTogetherGroups(first: 50) { edges { node { id name curatedTracklist { id estimatedTracksCount } } } } } }'
CREATE_SHAKER = ('mutation($in: MusicTogetherCreateGroupInput) { musicTogetherCreateGroup(input: $in) { '
                 '... on MusicTogetherCreateGroupOutput { group { id name curatedTracklist { id estimatedTracksCount } } } '
                 '... on MusicTogetherCreateGroupError { hasReachedGroupsLimit isInvalidGroupName } } }')
JOIN_SHAKER = ('mutation($in: MusicTogetherJoinGroupInput!) { musicTogetherJoinGroup(input: $in) { '
               '... on MusicTogetherJoinGroupOutput { group { id } } ... on MusicTogetherJoinGroupError { isGroupFull } } }')
SHAKER_MIX = ('query($id: ID!) { musicTogetherGroup(musicTogetherGroupId: $id) { '
              'suggestedTracklist(mood: NONE) { isRefreshing tracklist { mediaList { id type } } } } }')


class Refused(Exception):
    pass


def _data(res, field):
    if res.get('errors') or not (res.get('data') or {}).get(field):
        raise Refused((res.get('errors') or [{}])[0].get('message', "Deezer a refusé l'action"))
    return res['data'][field]


def _fill(pid, track_ids):
    if _data(accounts.pipe('a', ADD_TRACKS, {'in': {'playlistId': pid, 'trackIds': track_ids}}), 'addTracksToPlaylist').get('isNotAllowed'):
        raise Refused("Deezer n'a pas autorisé l'ajout des titres")


def _groups(slot):
    return [e['node'] for e in _data(accounts.pipe(slot, GROUPS), 'me')['musicTogetherGroups']['edges']]


def _shaker_mix(gid, tries=10, wait=2):
    for _ in range(tries):
        s = _data(accounts.pipe('a', SHAKER_MIX, {'id': gid}), 'musicTogetherGroup').get('suggestedTracklist') or {}
        tracks = [m['id'] for m in (s.get('tracklist') or {}).get('mediaList') or [] if m['type'] == 'TRACK']
        if tracks and not s.get('isRefreshing'):
            return tracks
        time.sleep(wait)
    return []


def shaker(cta, name):
    group = next((g for g in _groups('a') if g['name'] == name), None)
    if not group:
        out = _data(accounts.pipe('a', CREATE_SHAKER, {'in': {'name': name}}), 'musicTogetherCreateGroup')
        if not out.get('group'):
            raise Refused('Deezer refuse de créer le Shaker' + (' : limite de groupes atteinte' if out.get('hasReachedGroupsLimit') else ''))
        group = out['group']
    if group['id'] not in {g['id'] for g in _groups('b')}:
        joined = _data(accounts.pipe('b', JOIN_SHAKER, {'in': {'musicTogetherGroupId': group['id'], 'doRefreshSuggestedTracklist': True}}),
                       'musicTogetherJoinGroup')
        if not joined.get('group'):
            raise Refused('Le Shaker est complet')
    playlist = group['curatedTracklist']
    if not playlist['estimatedTracksCount']:
        _fill(playlist['id'], list(dict.fromkeys(cta['track_ids'] + _shaker_mix(group['id'])))[:100])
    return {'url': f"https://www.deezer.com/playlist/{playlist['id']}", 'etat': 'Shaker créé sur Deezer'}


def run(cta, names=('TOI', 'MOI')):
    if cta['type'] == 'mix':
        try:
            return shaker(cta, ' & '.join(names))
        except (Refused, RuntimeError):
            pass
    if cta['type'] == 'album':
        _data(accounts.pipe('a', FAVORITE_ALBUM, {'id': cta['album_id']}), 'addAlbumToFavorite')
        return {'url': cta['url'], 'etat': 'Ajouté aux favoris'}
    if cta['type'] == 'concert':
        if not _data(accounts.pipe('a', CONCERT_ALERT, {'id': cta['live_event_id']}), 'subscribeToLiveEventNotification')['status']:
            raise Refused('Deezer refuse les alertes pour un concert déjà commencé')
        return {'url': None, 'etat': 'Alerte concert activée'}
    created = _data(accounts.pipe('a', CREATE_PLAYLIST, {'in': {
        'title': f"{cta['cible']} · Crossfade", 'description': cta['texte'], 'isPrivate': False, 'isCollaborative': True}}), 'createPlaylist')
    pid = created['playlist']['id']
    _fill(pid, cta['track_ids'])
    return {'url': f'https://www.deezer.com/playlist/{pid}', 'etat': 'Playlist créée sur Deezer'}
