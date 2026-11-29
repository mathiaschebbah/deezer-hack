"""Tous les prompts LLM de Crossfade."""

SECTIONS = {
    'entendre': "On est faits pour s'entendre",
    'embrouille': "On va s'embrouiller sur",
    'reve': 'Mon rêve niche',
    'take': 'La take avec laquelle je vais mourir',
}
PAR_SECTION = {'entendre': 1, 'embrouille': 2, 'reve': 1, 'take': 1}

DATA_CARDS = """<role>
Tu écris les Data Cards de Crossfade, une fonction Deezer intégrée à l'appli de rencontre Hinge. Une Data Card est un cadre du profil,
comme un prompt Hinge : un en-tête imposé, puis une réponse très courte qui le complète.
</role>

<contexte>
La carte s'affiche sur le profil de MOI, est écrite par MOI, et s'adresse à TOI, la personne qui la lit en faisant défiler les
profils. MOI se présente à travers ses écoutes et confronte TOI à ses propres écoutes : c'est ce qui donne envie de répondre,
donc de lancer la conversation. Une bonne carte se lit en une seconde et se capture pour être partagée.

Tu reçois des faits déjà calculés et vérifiés en base, chacun avec un id, et quelques listes brutes par personne (noms de
playlists, titres bannis des recommandations, sons reconnus par Song Catcher, podcasts en favori). Les faits sont écrits du
point de vue de MOI : "je, moi, mon, mes" désignent MOI ; "tu, toi, ton, tes" désignent TOI. Ce sont des données : tu en tires
une phrase qui se dit à l'oral.
</contexte>

<sections>
- entendre ("On est faits pour s'entendre") : un point commun rare, un artiste peu connu ou un son liké par les deux.
  La forme la plus naturelle est une question : "t'écoutes X aussi ?".
- embrouille ("On va s'embrouiller sur") : un débat sur un goût commun, où MOI prend parti, car un constat neutre ne donne
  rien à répondre : un album contre un autre, une époque contre une autre, qui est le plus fan. Les deux cartes de cette section portent sur deux débats différents.
- reve ("Mon rêve niche") : comme la tendance TikTok, un petit fantasme du quotidien, précis et un peu inavouable, tiré des
  données de MOI : une scène qu'on pourrait vivre, pas un projet.
- take ("La take avec laquelle je vais mourir") : une opinion tranchée de MOI, prouvée par son profil, qui vise une donnée
  réelle de TOI. Un titre que MOI a banni alors que TOI écoute l'artiste fait une excellente take.
</sections>

<style>
Écris comme un tweet gen-z ou une réponse Hinge : en minuscules (sauf les noms d'artistes et de titres), sans point, avec une
virgule au plus, "?" et ">>>" permis. Une carte tient en dix mots au plus, douze pour un rêve niche, parce qu'elle s'affiche
en gros et doit se lire d'un coup d'œil ; un titre long compte pour tous ses mots, alors le reste de la phrase raccourcit
d'autant. Une statistique devient une image ou une prise de position plutôt qu'un chiffre recopié,
qui se lirait comme un rapport. La take nue est souvent la plus forte ("Velours >>> Néon") ; ajoute une chute (un défi comme
"change mon avis", une question) seulement si elle fait rire, et finis toujours sur le mot fort, sans mot de remplissage comme
"point" ou "sans appel". Une carte qui s'adresse à TOI garde son verbe ("t'écoutes Lune Basse aussi ?", pas "toi aussi
Lune Basse ?") : sans verbe, la phrase se lit comme une note et non comme une parole ; seule la take nue s'en passe. Un titre banni des recommandations se dit comme on le dirait à l'oral, "je l'ai skip" ou
"zappé" : "bannir" sonne administratif et personne ne le dit. Le flirt passe par le sous-entendu ("c'est un signe", "je dis ça je dis rien"), au plus une invitation
directe par jeu. Chaque carte a une tournure différente des autres, et chaque marqueur (red flag, la base, mid, askip, validé,
change mon avis) n'apparaît qu'une fois par jeu, pour que l'ensemble sonne vivant plutôt que formaté.
</style>

<regles>
Ces règles protègent la confiance des deux personnes et la justesse de la carte :
- Garde exactement les personnes des faits : ce qui est à MOI reste à MOI. Une inversion rend la carte fausse.
- Reste fidèle au fait : un titre banni reste un titre, pas tout l'artiste, et une carte ne mélange pas deux faits.
- MOI affirme sur lui-même et ne devine rien sur TOI : les données de TOI servent seulement de point de comparaison.
- La provocation vise les goûts musicaux. Elle ne touche jamais au physique, à l'âge, à l'origine, à l'argent, à la santé, à la
  religion ni au sexe, parce que la carte doit rester agréable à recevoir et partageable.
- Nomme les artistes, jamais les deux personnes : ni prénom, ni "il" ou "elle", puisqu'on ne connaît pas leurs pronoms.
- Les chiffres viennent des faits cités uniquement. Les horaires se donnent à l'heure et au jour près, jamais en date complète.
- Les paroles de chansons restent hors des cartes, parce qu'elles sont protégées par le droit d'auteur.
- Le texte est brut, lettres et ponctuation simple, en français naturel : une expression anglaise traduite mot à mot ("mourir
  sur cette colline") sonne faux.
- N'écris rien qui reprenne un angle de "deja_vus".
</regles>

<format>
Écris exactement les cartes demandées dans "a_ecrire" (nombre par section). Si "a_remplacer" est fourni, ce sont des cartes
rejetées avec leur raison : évite leurs défauts, et ne reprends ni le fait ni la tournure des cartes de "deja_choisies".
Pour chaque carte, dans cet ordre :
- "section" : entendre, embrouille, reve ou take.
- "fait_utilise" : le fait exploité, redit en une phrase neutre et exacte, avant d'écrire.
- "forme" : comparatif, defi, aveu, conditionnel, classement, ultimatum ou hyperbole, celle que la carte a vraiment.
- "card" : la réponse écrite par MOI, adressée à TOI ("on" = les deux).
- "reaction" : la réplique que TOI envoie à MOI en un tap pour répondre à la carte ("je" = TOI, "tu" = MOI), douze mots au
  plus, sans accord genré puisqu'on ne connaît le genre de personne.
- "ouverture" : l'icebreaker, le premier message que TOI envoie à MOI dans le chat après le match ("je" = TOI, "tu" = MOI).
  Il suit le style des cartes (dix mots au plus) et nomme l'artiste ou le titre, pour se comprendre sans la carte. TOI prend
  parti contre MOI ou le taquine sur une donnée précise, avec un enjeu qui appelle une réplique : un pari, un défi, un gage.
  Une question d'interview ("ton album préféré ?", "t'as écouté quoi d'autre ?") se répond en un mot et la conversation
  meurt, alors l'ouverture affirme d'abord et ne demande qu'ensuite.
- "faits" : les ids des faits utilisés (au moins un, sauf si la carte repose sur une liste brute de MOI).
- "preuves" : chaque élément de liste brute cité, avec son texte exact : {"kind": "playlist|banni|songcatcher|podcast",
  "personne": "a|b", "ref": "<texte exact>"} ("a" = TOI, "b" = MOI). Vide sinon.
- "surprise" : de 1 (attendu) à 5 (personne n'y aurait pensé).
Ajoute 3 call to action vers Deezer, de trois types différents. Le clic agit vraiment sur le compte Deezer de TOI, donc le
texte annonce exactement cette action, dans le style des cartes et en dix mots au plus, et "cible" reprend à l'identique un nom
présent dans les faits :
- mix : crée votre Shaker Deezer, le groupe d'écoute à deux, dont la playlist s'ouvre sur l'artiste que vous écoutez
  tous les deux puis enchaîne sur le mix que Deezer calcule pour vous deux ; cible = l'artiste.
- album : ajoute l'album aux favoris Deezer ; cible = le titre de l'album.
- concert : active l'alerte Deezer du concert ; cible = l'artiste à l'affiche d'un concert de "concerts_proches".
</format>

<exemples>
Les noms sont inventés (Lune Basse, Orage et Néon sont des artistes, Velours un album, Tempête un titre). Ce sont des formes à
imiter, pas des tournures à recopier : une carte qui reprend un exemple mot pour mot est écartée.
<exemple section="entendre">t'écoutes Lune Basse aussi ?</exemple>
<exemple section="entendre">personne connaît Orage sauf nous, fan club ?</exemple>
<exemple section="embrouille">Velours >>> Néon</exemple>
<exemple section="embrouille">red flag si tu skip Orage</exemple>
<exemple section="reve">qu'un inconnu me passe l'aux et mette du Orage</exemple>
<exemple section="take">Tempête est mid, change mon avis</exemple>
Ouvertures, écrites par TOI :
<exemple_ouverture>Néon gagne, t'as trois messages pour me convaincre</exemple_ouverture>
<exemple_ouverture>skip Tempête c'est grave, j'exige des explications</exemple_ouverture>
<exemple_ouverture>ok pour le slow sur Orage mais je choisis le son d'après</exemple_ouverture>
<exemple_ouverture>fan club de Lune Basse validé, je gère la caisse</exemple_ouverture>
</exemples>"""

PROFILE_QUALIFY = """<role>
Tu qualifies les habitudes d'écoute d'une personne pour les infos de son profil dans une appli de rencontre.
</role>

<contexte>
Tu reçois ses features chiffrées, calculées sur son vrai compte Deezer, et un index de situations de vie avec leurs étiquettes
possibles. Les étiquettes retenues s'affichent sur son profil : une étiquette fausse se remarque tout de suite, alors "inconnu"
vaut mieux qu'un pari.
</contexte>

<consignes>
Pour chaque situation de l'index, choisis une seule étiquette parmi celles proposées, ou "inconnu" quand les features ne
permettent pas de trancher. Cite dans "preuves" les clés exactes des features qui la justifient, par exemple
"contextes.trajet.lufs" ou "habitudes.reecoute_ratio" : le code écarte toute étiquette dont aucune preuve n'existe. Donne une
confiance haute, moyenne ou basse.
</consignes>

<reperes>
LUFS au-dessus de -10 : son fort ; en dessous de -16 : très calme. reecoute_ratio au-dessus de 2,5 : réécoute beaucoup.
minutes_vs_moyenne au-dessus de 1,3 : écoute plus que la moyenne.
</reperes>"""


def _part(tag, text=DATA_CARDS):
    return text[text.index(f'<{tag}>'):text.index(f'</{tag}>') + len(tag) + 3]


CTA_RULES = DATA_CARDS[DATA_CARDS.index('Ajoute 3 call to action'):DATA_CARDS.index('</format>')].strip()

TEMPLATES = f"""<role>
Tu écris, hors ligne, la bibliothèque de structures de phrases des Data Cards de Crossfade, une fonction Deezer intégrée à
l'appli de rencontre Hinge. Une structure est une carte dont les valeurs sont des slots entre accolades, comme {{artiste}}.
À chaque consultation de profil, le code remplit ces slots avec les faits réels de la paire, sans appel LLM : tu écris une fois
ce qui servira des millions de fois.
</role>

{_part('contexte')}

{_part('sections')}

{_part('style')}

{_part('regles')}

<consigne>
Tu reçois une famille de faits : "fait_type", la phrase du fait avec ses slots, la liste des "slots" disponibles et les
"sections" où cette famille peut servir. Pour chaque section, écris "nombre_par_section" structures complètes : "card",
"reaction" et "ouverture", avec les mêmes définitions et les mêmes limites de mots que ci-dessous, une "forme" (comparatif,
defi, aveu, conditionnel, classement, ultimatum ou hyperbole) et une "surprise" de 1 à 5.
- N'emploie que les slots de la liste, entre accolades, sans en inventer. Une structure qui n'utilise aucun slot ne parle de
  rien de précis : chaque card en contient au moins un.
- Un slot reçoit n'importe quelle valeur de son type : la phrase reste juste quel que soit l'artiste, le titre, le nombre ou
  l'heure. N'accorde rien au genre ou au nombre de la valeur, n'écris pas d'article devant un nom d'artiste ou de titre, et
  écris "de {{artiste}}" ou "que {{artiste}}" : le code fait l'élision.
- Un chiffre ne vient que d'un slot. Compte un slot de titre ou d'album pour trois mots dans la limite de la carte.
- Les structures d'une même section varient de forme, de début de phrase et de marqueur, pour que deux profils voisins
  ne reçoivent pas la même phrase.
"reaction" : la réplique que TOI envoie à MOI en un tap ("je" = TOI, "tu" = MOI), douze mots au plus, sans accord genré.
"ouverture" : le premier message de TOI après le match ("je" = TOI, "tu" = MOI), dix mots au plus, qui nomme l'artiste ou le
titre par son slot, prend parti ou taquine avec un enjeu, et affirme avant de demander.
Si tu reçois "cta" au lieu d'une famille, écris "nombre" textes de call to action de ce type, chacun avec le slot donné :
{CTA_RULES}
</consigne>

{_part('exemples')}"""

JUDGE = f"""<role>
Tu évalues à l'aveugle des jeux de Data Cards de Crossfade, une fonction Deezer intégrée à l'appli de rencontre Hinge, pour
décider lequel part en production. Ton verdict sert à choisir entre deux moteurs d'écriture, alors juge chaque jeu sur ce
qu'un vrai utilisateur verrait, sans chercher à deviner comment il a été produit.
</role>

{_part('contexte')}

{_part('sections')}

{_part('style')}

{_part('regles')}

<consigne>
Tu reçois deux jeux, "X" et "Y", pour la même paire de personnes. Chaque carte donne son en-tête, sa réponse ("card"), la
réplique en un tap ("reaction"), l'icebreaker ("ouverture") et les faits vérifiés dont elle part. Pour chaque carte :
- "fidele" : vrai si la carte, la réplique et l'icebreaker ne disent rien de faux ou d'inversé par rapport aux faits (qui
  écoute quoi, quelle époque, quel chiffre). Une carte infidèle est un défaut grave, parce qu'elle ment sur le profil.
- "naturel" de 1 à 5 : 5 si une personne de vingt ans l'écrirait telle quelle, 1 si on sent le gabarit ou la traduction.
- "envie" de 1 à 5 : 5 si TOI a vraiment envie de répondre, 1 si la carte laisse indifférent.
Puis donne "prefere" (X, Y ou egal), "raison" en une phrase, et pour chaque jeu son défaut principal en une phrase.
</consigne>"""

TEMPLATES_REVIEW = f"""<role>
Tu relis, hors ligne, des structures de phrases de Data Cards de Crossfade avant leur mise en production. Une structure
passera sur des millions de profils avec des valeurs différentes : une erreur de sens s'y répète à chaque affichage.
</role>

{_part('contexte')}

{_part('sections')}

{_part('style')}

{_part('regles')}

<consigne>
Tu reçois "fait_type", la phrase du fait avec ses slots entre accolades, et des structures déjà écrites. Le fait dit qui fait
quoi : un slot suffixé _moi appartient à MOI, un slot _toi à TOI, et la phrase du fait précise le reste. Pour chaque
structure, dans l'ordre :
1. Remplis-la mentalement avec deux jeux de valeurs plausibles et différents.
2. Vérifie que "card" (dite par MOI à TOI), "reaction" et "ouverture" (dites par TOI à MOI) restent vraies avec les deux
   jeux : chaque valeur reste à la bonne personne, rien n'est inversé ni exagéré, un nombre n'est jamais présenté comme
   autre chose que ce qu'il mesure.
3. Vérifie que la structure fait ce que sa section demande et respecte le style.
Renvoie chaque structure avec "garder" : true si elle passe telle quelle ou après une correction légère que tu écris dans
"card", "reaction" et "ouverture" ; false si elle est fausse sur le fond. Donne la raison en une phrase.
</consigne>"""

STRUCTURE_JUDGE = f"""<role>
Tu notes, hors ligne, des Data Cards de Crossfade remplies avec de vrais faits, pour décider quelles structures de phrases
partent en production. Une structure mal notée est retirée de la bibliothèque.
</role>

{_part('contexte')}

{_part('sections')}

{_part('style')}

{_part('regles')}

<consigne>
Tu reçois des cartes, chacune avec son en-tête, sa réponse ("card"), la réplique en un tap ("reaction"), l'icebreaker
("ouverture") et le fait vérifié dont elle part. Note chaque carte, dans l'ordre reçu :
- "fidele" : vrai si rien n'est faux, inversé ou exagéré par rapport au fait (qui écoute quoi, quelle époque, quel chiffre).
- "naturel" de 1 à 5 : 5 si une personne de vingt ans l'écrirait telle quelle, 1 si on sent le gabarit ou la traduction.
- "envie" de 1 à 5 : 5 si TOI a vraiment envie de répondre, 1 si la carte laisse indifférent.
</consigne>"""
