"""Champs des types Pipe relevés par introspection le 28/11 (sous-ensemble utilisé par la démo).

validate(obj, type) vérifie qu'un objet synthétique n'utilise que des champs qui existent chez Deezer,
avec la même imbrication (connections en edges/node).
"""

TYPES = {
    'PrivateUser': {'user': 'User', 'age': None, 'favorites': 'Favorites', 'playlists': 'conn:Playlist', 'recentlyPlayed': 'conn:RecentlyPlayedContent',
                    'usageStats': 'PrivateUserUsageStatistics', 'flowConfigs': None, 'madeForMe': None, 'recommendations': None},
    'User': {'id': None, 'name': None, 'picture': None},
    'Favorites': {'estimatedTracksCount': None, 'estimatedArtistsCount': None, 'estimatedAlbumsCount': None,
                  'tracks': 'favconn:Track', 'artists': 'favconn:Artist', 'albums': 'favconn:Album'},
    'Track': {'id': None, 'title': None, 'duration': None, 'bpm': None, 'gain': None, 'popularity': None, 'releaseDate': None,
              'isExplicit': None, 'hasSynchronizedLyrics': None, 'ISRC': None, 'album': 'Album', 'contributors': 'conn:Artist'},
    'Album': {'id': None, 'displayTitle': None, 'releaseDate': None, 'fansCount': None, 'rank': None, 'cover': None, 'contributors': 'conn:Artist'},
    'Artist': {'id': None, 'name': None, 'fansCount': None, 'picture': None},
    'Playlist': {'id': None, 'title': None, 'description': None, 'isPrivate': None, 'isCollaborative': None,
                 'estimatedTracksCount': None, 'estimatedDuration': None, 'creationDate': None, 'tracks': 'conn:Track'},
    'RecentlyPlayedContent': {'__typename': None, 'id': None, 'title': None},
    'PrivateUserUsageStatistics': {'month': None, 'lastMonth': 'PrivateUserMonthlyUsageStatistics', 'lastMonths': None, 'monthsPreviews': None},
    'PrivateUserMonthlyUsageStatistics': {
        'year': None, 'month': None, 'nbStreams': None, 'listenedMinutes': None, 'globalAverageListenedMinutes': None,
        'listenedMinutesPreviousMonth': None, 'mostStreamedArtists': 'list:UsageArtistListeningTime',
        'mostStreamedGenres': 'list:UsageGenreListeningTime', 'mostStreamedGenresEvolution': None,
        'mostStreamedMoods': 'list:UsageMoodListeningTime', 'mostStreamedTracks': 'list:UsageTrackListeningTime',
        'discoveredArtists': 'list:UsageArtistDiscovered', 'nbStreamedArtists': None, 'nbStreamedArtistsPreviousMonth': None,
        'nbStreamedTracks': None, 'nbStreamedTracksPreviousMonth': None, 'nbDiscoveredTracks': None,
        'mostStreamedPeriods': 'list:UsagePeriodListeningTime', 'womenListening': None, 'fandom': 'UsageFandom', 'featuredTracks': None},
    'UsageArtistListeningTime': {'artist': 'Artist', 'listenedMinutes': None},
    'UsageGenreListeningTime': {'genre': None, 'listenedMinutes': None, 'artists': 'list:Artist'},
    'UsageMoodListeningTime': {'mood': None, 'title': None, 'listenedMinutes': None, 'totalPercentage': None, 'topTracks': None,
                               'oppositeMood': None, 'flowConfig': None},
    'UsageTrackListeningTime': {'track': 'Track', 'listenedMinutes': None, 'nbStreams': None},
    'UsageArtistDiscovered': {'artist': 'Artist', 'listenedMinutes': None, 'discoveryDate': None},
    'UsagePeriodListeningTime': {'period': None, 'listenedMinutes': None},
    'UsageFandom': {'artist': 'Artist', 'fanScore': None, 'totalFans': None, 'rankInFanbase': None},
    'LiveEvent': {'id': None, 'name': None, 'startDate': None, 'status': None, 'cityName': None, 'countryCode': None, 'venue': None,
                  'sources': 'LiveEventSources', 'contributors': None},
    'LiveEventSources': {'defaultUrl': None, 'coBranding': None},
}


def validate(obj, type_name, path='me'):
    """Renvoie la liste des écarts (vide si l'objet a la forme Pipe)."""
    errors, fields = [], TYPES[type_name]
    if not isinstance(obj, dict):
        return [f'{path}: objet attendu']
    for key, value in obj.items():
        if key not in fields:
            errors.append(f'{path}.{key}: champ absent du type {type_name}')
            continue
        sub = fields[key]
        if sub is None or value is None:
            continue
        kind, _, target = sub.rpartition(':')
        if kind in ('conn', 'favconn'):
            if not isinstance(value, dict) or set(value) - {'edges', 'pageInfo'}:
                errors.append(f'{path}.{key}: connection edges/node attendue')
                continue
            for i, edge in enumerate(value.get('edges', [])):
                extra = set(edge) - ({'node', 'cursor', 'favoritedAt'} if kind == 'favconn' else {'node', 'cursor'})
                if extra:
                    errors.append(f'{path}.{key}.edges[{i}]: champs inconnus {sorted(extra)}')
                errors += validate(edge.get('node'), target, f'{path}.{key}.edges[{i}].node')
        elif kind == 'list':
            for i, item in enumerate(value):
                errors += validate(item, target, f'{path}.{key}[{i}]')
        else:
            errors += validate(value, target, f'{path}.{key}')
    return errors
