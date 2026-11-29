import unittest
from unittest import mock

from cards.checks import OFF_LIMITS, check
from cards.cta import targets
from deezer import actions

FACTS = {'f1': {'famille': 'debat', 'genre': 'team_album', 'fait': "team album sur Josman : toi c'est J.000.$ (4 titres), moi c'est J.O.$ (6 titres)",
                'force': 2, 'preuves': [{'kind': 'artiste', 'personne': 'a', 'ref': 'Josman'}, {'kind': 'album', 'personne': 'b', 'ref': 'J.O.$'}]}}
RAW = {'a': {'playlists': [], 'bannis_des_recos': [], 'song_catcher': [], 'podcasts': []},
       'b': {'playlists': [], 'bannis_des_recos': [], 'song_catcher': [], 'podcasts': []}}


def card(text, section='embrouille', ouverture='J.000.$ gagne, le perdant choisit le son', reaction='je maintiens J.000.$'):
    return {'section': section, 'card': text, 'reaction': reaction, 'ouverture': ouverture, 'faits': ['f1'], 'preuves': []}


class Checks(unittest.TestCase):
    def test_short_faithful_card_passes(self):
        self.assertEqual(check(card('J.O.$ >>> J.000.$'), FACTS, RAW, {'nawilo', 'kiddy'}), [])

    def test_rejections(self):
        cases = {'trop long': card('J.O.$ ' + 'vraiment ' * 12),
                 'troisième personne': card('elle préfère J.000.$'),
                 'chiffre hors des faits': card('J.O.$ 12 fois mieux'),
                 'sujet interdit': card('J.O.$ >>> J.000.$', ouverture="J.000.$ c'est pour ton âge"),
                 'section sans le bon type de fait': card('J.O.$ >>> J.000.$', section='entendre')}
        for reason, c in cases.items():
            with self.subTest(reason):
                self.assertIn(reason, check(c, FACTS, RAW, {'nawilo', 'kiddy'}))

    def test_musical_words_are_not_off_limits(self):
        for ok in ('gros classique', "2004 c'est l'âge d'or", 'un gros fan'):
            self.assertIsNone(OFF_LIMITS.search(ok), ok)
        for bad in ("t'es gros", 'quel âge tu as'):
            self.assertIsNotNone(OFF_LIMITS.search(bad), bad)


class Cta(unittest.TestCase):
    PA = {'tracks': {'1': {'album': 'IGOR', 'album_id': '97140952', 'artistes': ['Tyler, The Creator']},
                     '2': {'album': 'J.O.$', 'album_id': '9', 'artistes': ['Josman']}}}
    PB = {'tracks': {'3': {'album': 'J.000.$', 'album_id': '8', 'artistes': ['Josman']}}}

    def test_targets_resolve_real_ids_and_drop_unknown(self):
        cta = [{'type': 'album', 'cible': 'IGOR', 'texte': ''}, {'type': 'mix', 'cible': 'Josman', 'texte': ''},
               {'type': 'concert', 'cible': 'PLK', 'texte': ''}, {'type': 'album', 'cible': 'Inconnu', 'texte': ''}]
        shows = [{'id': '11208741', 'name': 'PLK at Zénith', 'artistes': ['plk']}]
        out = {c['cible']: c for c in targets(cta, self.PA, self.PB, shows)}
        self.assertEqual(out['IGOR']['url'], 'https://www.deezer.com/album/97140952')
        self.assertEqual(out['Josman']['track_ids'], ['2', '3'])
        self.assertEqual(out['PLK']['live_event_id'], '11208741')
        self.assertNotIn('Inconnu', out)

    def test_started_concert_is_refused(self):
        refused = {'data': {'subscribeToLiveEventNotification': {'status': False}}}
        with mock.patch('deezer.accounts.pipe', return_value=refused):
            with self.assertRaises(actions.Refused):
                actions.run({'type': 'concert', 'live_event_id': '1'})

    MIX = {'type': 'mix', 'cible': 'Josman', 'texte': 'duel', 'track_ids': ['2', '3']}

    @staticmethod
    def fake_pipe(create, added):
        group = {'id': 'g1', 'name': 'Nawilo & Kiddy', 'curatedTracklist': {'id': '77', 'estimatedTracksCount': 0}}

        def pipe(slot, query, variables=None):
            if 'musicTogetherGroups' in query:
                return {'data': {'me': {'musicTogetherGroups': {'edges': []}}}}
            if 'musicTogetherCreateGroup' in query:
                return {'data': {'musicTogetherCreateGroup': {'group': group} if create else {'hasReachedGroupsLimit': True}}}
            if 'musicTogetherJoinGroup' in query:
                return {'data': {'musicTogetherJoinGroup': {'group': {'id': 'g1'}}}}
            if 'musicTogetherGroup(' in query:
                return {'data': {'musicTogetherGroup': {'suggestedTracklist': {'isRefreshing': False, 'tracklist': {
                    'mediaList': [{'id': '3', 'type': 'TRACK'}, {'id': '9', 'type': 'TRACK'}, {'id': 'e', 'type': 'EPISODE'}]}}}}}
            if 'createPlaylist' in query:
                return {'data': {'createPlaylist': {'playlist': {'id': '42'}}}}
            added.append((variables['in']['playlistId'], variables['in']['trackIds']))
            return {'data': {'addTracksToPlaylist': {'addedTrackIds': variables['in']['trackIds']}}}
        return pipe

    def test_shaker_is_created_joined_then_filled_with_deezer_mix(self):
        added = []
        with mock.patch('deezer.accounts.pipe', side_effect=self.fake_pipe(True, added)):
            out = actions.run(self.MIX, ('Nawilo', 'Kiddy'))
        self.assertEqual(out['url'], 'https://www.deezer.com/playlist/77')
        self.assertEqual(added, [('77', ['2', '3', '9'])])

    def test_refused_shaker_falls_back_to_a_playlist(self):
        added = []
        with mock.patch('deezer.accounts.pipe', side_effect=self.fake_pipe(False, added)):
            out = actions.run(self.MIX, ('Nawilo', 'Kiddy'))
        self.assertEqual(out['url'], 'https://www.deezer.com/playlist/42')
        self.assertEqual(added, [('42', ['2', '3'])])


if __name__ == '__main__':
    unittest.main()
