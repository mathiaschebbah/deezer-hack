import unittest

from cards.templates import _fill, _hides_moi, family, mask


class Gabarits(unittest.TestCase):
    def test_fill_elides_before_vowel(self):
        self.assertEqual(_fill("le fan de {artiste} c'est moi", {'artiste': 'Orelsan'}), "le fan d'Orelsan c'est moi")
        self.assertEqual(_fill('le fan de {artiste}', {'artiste': 'Dinos'}), 'le fan de Dinos')

    def test_mask_turns_a_real_fact_into_its_phrase(self):
        f = {'fait': "team album sur Josman : toi c'est J.000.$ (3 titres), moi c'est J.O.$ (12 titres)",
             'slots': {'artiste': 'Josman', 'album_toi': 'J.000.$', 'album_moi': 'J.O.$', 'n_toi': 3, 'n_moi': 12}}
        self.assertEqual(mask(f), "team album sur {artiste} : toi c'est {album_toi} ({n_toi} titres), moi c'est {album_moi} ({n_moi} titres)")
        self.assertIsNone(mask({'fait': 'a 2 b 2', 'slots': {'x': 2, 'y': 2}}))

    def test_debate_must_show_moi_side(self):
        f = {'slots': {'album_toi': 'A', 'album_moi': 'B'}}
        self.assertTrue(_hides_moi({'section': 'embrouille', 'card': "j'avoue {album_toi} je l'ai jamais compris"}, f))
        self.assertFalse(_hides_moi({'section': 'embrouille', 'card': '{album_moi} >>> {album_toi}'}, f))
        self.assertEqual(family({'genre': 'plus_fan', 'slots': {'sens': 'moi'}}), 'plus_fan.moi')


if __name__ == '__main__':
    unittest.main()
