"""Compte rendu du dump Pipe en page HTML (ressources/rapport-pipe.html), chiffres lus dans demo/data/pipe/deezer.sqlite.

    starter/.venv/bin/python demo/pipe_artifact.py

La page ne contient que des volumes, des statuts et des noms d'endpoints : aucun contenu des comptes (titres, paroles,
historique) n'y est recopié.
"""
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
import db  # noqa: E402
con = db.connect()
q = lambda sql, *p: con.execute(sql, p).fetchall()  # noqa: E731
one = lambda sql, *p: (q(sql, *p) or [(0,)])[0][0] or 0  # noqa: E731
con.executescript('''CREATE TABLE IF NOT EXISTS mutation_tests(account TEXT, mutation TEXT, strategy TEXT, step TEXT, variables TEXT,
    http INT, ok INT, data TEXT, errors TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS lyrics(track_id TEXT PRIMARY KEY, lyrics_id TEXT, text TEXT, synchronized_lines TEXT, word_by_word TEXT,
    writers TEXT, copyright TEXT, licence TEXT);''')

CHANGES = [
    {'tag': 'Données réelles', 't': 'Les profils synthétiques laissent la place aux vrais',
     'p': "Léa et Selim deviennent mimi et Fensh : playlists, favoris, statistiques mensuelles et historique horodaté sortent de Pipe, au format que nos profils synthétiques imitaient déjà. Le pipeline features, exploration LLM, cartes tourne tel quel : on change seulement la source."},
    {'tag': 'Croisement natif', 't': 'Deezer croise déjà les deux comptes',
     'p': "favoriteTracksFromUser donne les coups de cœur de l'autre que Deezer recommande à celui qui regarde, compatibilityScore le score du Shaker, trackMix et artistMix un mix à partir des titres et artistes des deux. Les Data Cards peuvent s'appuyer sur ces signaux Deezer plutôt que sur nos approximations."},
    {'tag': 'Moments d\u2019écoute', 't': 'Les rythmes de vie deviennent mesurables',
     'p': "L'historique horodaté et les périodes d'écoute de chaque mois donnent les vrais moments : l'heure, le jour, la saison. La carte de Fabio, elle écoute avant de dormir et lui au réveil, repose alors sur des faits, plus sur des noms de playlists."},
    {'tag': 'Call-to-action', 't': 'Les CTA du pitch se branchent pour de vrai',
     'p': "createPlaylist et addTracksToPlaylist créent la playlist à deux dans le Deezer de chacun, quickAccessAppendItem l'épingle sur leur accueil, bookmarkLiveEvent et subscribeToLiveEventNotification posent un rappel de concert, liveEventsRecommended donne les concerts autour de Paris avec leurs liens de billetterie."},
    {'tag': 'Feature fun', 't': 'Un blind test à deux comme brise-glace',
     'p': "blindTestStartSession lance une partie sur une playlist et renvoie les questions avec leurs choix, blindTestMakeAGuess enregistre une réponse. C'est la feature qui crée du lien que Fabio voulait développer : un blind test sur une playlist commune, proposé dans le chat."},
    {'tag': 'Profondeur', 't': 'Fandom, découvertes, humeurs',
     'p': "usageStats donne mois par mois le rang de fan (fanScore, rankInFanbase), les artistes découverts avec leur date, les humeurs et les genres. De quoi écrire « tu fais partie des plus grands fans de X » ou « il a découvert Y en mars » sans rien inventer."},
    {'tag': 'Paroles', 't': 'Les thèmes des chansons, en interne',
     'p': "Les paroles sont dans la base locale, texte et lignes synchronisées : utiles pour repérer des thèmes communs entre les deux bibliothèques. À ne pas afficher dans la démo publique ni recopier dans les cartes."},
    {'tag': 'Confiance', 't': 'Ce qu\u2019on ne doit jamais montrer',
     'p': "Historique de recherche, écoutes horodatées, e-mail, membres de la famille : Pipe les donne. Une app de rencontre ne doit en montrer que des déductions, jamais le brut, et seulement avec l'accord des deux personnes. C'est une contrainte, et un argument de pitch."},
]
LIMITS = [
    {'t': 'Un jeton qui vit 6 minutes', 'p': "Deezer annonce environ une heure dans expires_in, mais le jeton n'en vit que six. starter/accounts.py et le starter lisent désormais l'expiration inscrite dans le jeton et renouvellent seuls."},
    {'t': 'Une complexité plafonnée à 25 000', 'p': "Le coût d'une requête se multiplie par la taille des pages imbriquées. Le dumper lit le chiffre renvoyé dans l'erreur et réduit la taille des pages, puis la profondeur, jusqu'à passer."},
    {'t': 'Un champ qui fait tout tomber', 'p': "Artist.highlight renvoie une erreur opaque qui annule la requête entière : il est écarté. Les champs calculés à la volée (titres liés, recommandations par titre, assistant de playlist) sont réservés à la passe profonde."},
    {'t': 'La Simple API refuse notre jeton', 'p': "Ses endpoints utilisateur (historique, Flow, abonnements) répondent « Invalid OAuth access token » avec le jeton du hackathon. Le personnel passe donc par Pipe, la Simple API ne sert qu'au catalogue public, pour les genres des albums."},
    {'t': 'Le catalogue éditorial laissé de côté', 'p': "Les playlists recommandées appartiennent à des comptes éditoriaux Deezer qui en publient plus de 10 000. Les aspirer n'apprend rien sur les deux personnes, et la doc demande de coordonner les gros traitements avec le staff : le dump s'arrête à ce qui touche les deux comptes."},
    {'t': 'Les mutations qu\u2019on n\u2019exécute pas', 'p': "Création de groupe d'écoute (ses playlists ne se suppriment pas), changement d'e-mail, signalement, concours qui demandent nom et téléphone, appareils distants : validées par le serveur sans exécution, jamais lancées."},
]


def rel(acc, like, typ=None):
    sql = 'SELECT count(DISTINCT child_id) FROM relations WHERE account=? AND relation LIKE ?'
    return one(sql + (' AND child_type=?' if typ else ''), acc, like, *([typ] if typ else []))


def domains(acc):
    own = "SELECT child_id FROM relations WHERE account=? AND relation='PrivateUser.playlists'"
    months = one("SELECT count(*) FROM endpoint_status WHERE account=? AND endpoint='me.usageStats.month' AND ok=1 AND items>0", acc)
    lyr = one(f"""SELECT count(*) FROM lyrics WHERE text IS NOT NULL AND track_id IN (SELECT child_id FROM relations WHERE account=?
              AND child_type='Track' AND (relation LIKE 'PrivateUser.%' OR (relation='Playlist.rawTracks' AND parent_id IN ({own}))))""", acc, acc)
    return [
        ('Playlists créées', rel(acc, 'PrivateUser.playlists')),
        ('Titres dans ces playlists', one(f"SELECT count(DISTINCT child_id) FROM relations WHERE account=? AND relation='Playlist.rawTracks' AND parent_id IN ({own})", acc, acc)),
        ('Titres favoris', rel(acc, 'PrivateUser.userFavorites.rawTracks')),
        ('Albums favoris', rel(acc, 'PrivateUser.userFavorites.rawAlbums')),
        ('Artistes favoris', rel(acc, 'PrivateUser.userFavorites.rawArtists')),
        ('Historique d’écoute horodaté', rel(acc, 'PrivateUser.listeningHistoryRawTracks')),
        ('Écoutes récentes', rel(acc, 'PrivateUser.recentlyPlayed%')),
        ('Mois de statistiques', months),
        ('Artistes les plus écoutés (tous mois)', rel(acc, 'PrivateUser.usageStats.%mostStreamedArtists%', 'Artist')),
        ('Recommandations Deezer', rel(acc, 'PrivateUser.recommendations%')),
        ('Coups de cœur de l’autre recommandés', rel(acc, 'PrivateUser.recommendations.favoriteTracksFromUser%')),
        ('Titres du Flow (12 tirages)', rel(acc, 'PrivateUser.flow%', 'Track')),
        ('Concerts repérés', one("SELECT count(*) FROM entities WHERE type='LiveEvent' AND accounts LIKE ?", f'%{acc}%')),
        ('Historique de recherche', rel(acc, 'PrivateUser.searchHistory%')),
        ('Paroles récupérées', lyr),
    ]


def compat(acc, other_id):
    row = q("SELECT data FROM raw WHERE account=? AND endpoint='user' AND variant=? ORDER BY call_id DESC LIMIT 1", acc, other_id)
    if not row:
        return None
    return (json.loads(row[0][0]).get('user') or {}).get('compatibilityScore')


def main():
    users = {a: one("SELECT id FROM entities WHERE type IN ('PrivateUser','User') AND accounts LIKE ? ORDER BY length(data) DESC LIMIT 1", f'%{a}%') for a in 'ab'}
    data = {
        'totaux': {
            'appels': one('SELECT count(*) FROM calls'), 'reussis': one('SELECT count(*) FROM calls WHERE ok=1'),
            'objets': one('SELECT count(*) FROM entities'), 'types': one('SELECT count(DISTINCT type) FROM entities'),
            'liens': one('SELECT count(*) FROM relations'), 'paroles': one('SELECT count(text) FROM lyrics'),
            'albums_simple': one('SELECT count(*) FROM simple_album') if q("SELECT 1 FROM sqlite_master WHERE name='simple_album'") else 0,
            'requetes': one("SELECT count(*) FROM schema_index WHERE kind='query'"),
            'mutations': one("SELECT count(*) FROM schema_index WHERE kind='mutation'"),
            'champs': one("SELECT count(*) FROM schema_index"),
        },
        'domaines': {a: domains(a) for a in 'ab'},
        'compat': {'a_vers_b': compat('a', str(users['b'])), 'b_vers_a': compat('b', str(users['a']))},
        'endpoints': {a: {'requetes': q("SELECT count(DISTINCT endpoint), count(DISTINCT CASE WHEN ok=1 THEN endpoint END) FROM endpoint_status WHERE account=? AND endpoint NOT LIKE 'me.%'", a)[0],
                          'profil': q("SELECT count(DISTINCT endpoint), count(DISTINCT CASE WHEN ok=1 THEN endpoint END) FROM endpoint_status WHERE account=? AND endpoint LIKE 'me.%'", a)[0]}
                      for a in 'ab'},
    }
    tests = defaultdict(lambda: defaultdict(list))
    for acc, mut, strat, ok, err in q("SELECT account, mutation, strategy, ok, errors FROM mutation_tests WHERE mutation NOT LIKE '(%'"):
        msg = ''
        if err:
            try:
                msg = (json.loads(err) or [{}])[0].get('message', '')[:90]
            except ValueError:
                msg = err[:90]
        tests[mut][acc].append((strat, ok, msg))
    muts = []
    for (name,) in q("SELECT name FROM schema_index WHERE kind='mutation' ORDER BY name"):
        t = tests.get(name, {})
        strat = Counter(s for acc in t.values() for s, _, _ in acc if s != 'vérification').most_common(1)
        res = {}
        for acc in 'ab':
            rows = [r for r in t.get(acc, []) if r[0] != 'vérification']
            res[acc] = None if not rows else {'ok': sum(r[1] for r in rows), 'n': len(rows),
                                              'err': next((r[2] for r in rows if not r[1] and r[2]), '')}
        muts.append({'nom': name, 'strategie': strat[0][0] if strat else 'non testée', 'a': res['a'], 'b': res['b']})
    data['mutations'] = muts
    data['empreinte'] = {acc: {'ok': ok, 'diff': d} for acc, ok, d in q("SELECT account, ok, data FROM mutation_tests WHERE mutation='(empreinte du compte)'")}
    html = (HERE / 'pipe_artifact.html').read_text(encoding='utf-8').replace('/*DATA*/null', json.dumps(data, ensure_ascii=False)) \
        .replace('/*CHANGES*/[]', json.dumps(CHANGES, ensure_ascii=False)).replace('/*LIMITS*/[]', json.dumps(LIMITS, ensure_ascii=False))
    out = HERE.parent / 'ressources' / 'rapport-pipe.html'
    out.write_text(html, encoding='utf-8')
    print(out, json.dumps(data['totaux'], ensure_ascii=False))


if __name__ == '__main__':
    main()
