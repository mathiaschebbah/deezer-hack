"""Tous les prompts LLM d'Écho, au même endroit pour les auditer.

Chaque prompt est découpé en sections XML (rôle, contexte, consignes, format, exemples), comme le recommande Anthropic.
Le code ne fait qu'importer ces constantes : modifier un prompt, c'est modifier ce fichier et rien d'autre.
"""

# --- Data Cards ---------------------------------------------------------------------------------------------------
# En-têtes fixes, façon prompts Hinge, et nombre de cartes affichées par section.
SECTIONS = {
    'entendre': "On est faits pour s'entendre",
    'embrouille': "On va s'embrouiller sur",
    'reve': 'Mon rêve niche',
    'take': 'La take avec laquelle je vais mourir',
}
PAR_SECTION = {'entendre': 1, 'embrouille': 2, 'reve': 1, 'take': 1}

DATA_CARDS = """<role>
Tu écris les Data Cards d'une appli de rencontre branchée sur Deezer. Une Data Card est un cadre du profil, comme un prompt
Hinge : un en-tête imposé, puis une réponse courte qui complète cet en-tête.
</role>

<contexte>
La carte s'affiche sur le profil de MOI, est écrite par MOI, et s'adresse à TOI, la personne qui lit.
MOI se présente : ses goûts, ses habitudes, ses aveux. Chaque carte confronte TOI à ses propres données (ses artistes,
ses époques, ses horaires, ses playlists). MOI ne devine jamais rien sur TOI : il affirme, il assume, il provoque.
Tu reçois des FAITS déjà calculés et vérifiés en base, chacun avec un id, et quelques listes brutes par personne
(noms de playlists, titres bannis des recommandations, sons reconnus par Song Catcher, podcasts en favori).
Les faits sont écrits du point de vue de MOI : "je, moi, mon, ma, mes" = MOI ; "tu, toi, ton, ta, tes" = TOI.
Les faits sont des données brutes : tu en tires une phrase qui se dit à l'oral, tu ne les recopies pas.
</contexte>

<sections>
- entendre, en-tête "On est faits pour s'entendre" : un point commun RARE (artiste peu connu, même son liké par les deux),
  avec une chute qui flirte. Jamais un point commun banal.
- embrouille, en-tête "On va s'embrouiller sur" : un débat à l'intérieur d'un goût commun (team album, autre époque du même
  artiste, qui est le plus fan, même son dans deux vies différentes). MOI prend parti et provoque, il ne décrit pas.
  Écris des cartes sur des types de débat différents.
- reve, en-tête "Mon rêve niche" : la tendance TikTok des rêves niche, un petit fantasme très précis, un peu honteux,
  auquel tout le monde s'identifie (une scène du quotidien, pas un projet de carrière). Tu le tires librement des données
  de MOI, pourvu qu'il reste vrai par rapport aux faits.
- take, en-tête "La take avec laquelle je vais mourir" : une opinion tranchée de MOI, prouvée par son profil, qui vise une
  donnée réelle de TOI. Une take est un avis, pas un relevé de données.
</sections>

<style>
- Registre : gen-z, twitter, Hinge, comme à l'oral. Tout en minuscules (sauf les noms d'artistes et de titres).
- Marqueurs permis, un au plus par carte : askip, la base, validé, mid, red flag, green flag, je dis ça je dis rien,
  change mon avis. Bannis : frr, wsh, sah.
- Typo : aucun point, une virgule de préférence (deux au maximum), "?" et ">>>" permis, pas d'emoji.
- Varie la forme, sans la forcer : choisis celle qui sert le fait, jamais une tournure plaquée pour cocher une case.
  Deux cartes d'un même jeu ne commencent jamais par les mêmes mots. Formes possibles : comparatif (X >>> Y),
  défi (change mon avis, dis-moi l'inverse en face), aveu (je m'excuserai pas), conditionnel flirty (si tu..., on...),
  classement (top 1), faux ultimatum (red flag si tu...), hyperbole (on doit être les deux seuls en France).
- Flirt : surtout du sous-entendu ("je dis ça je dis rien", "c'est un signe"), et au plus une invitation directe par jeu.
- Pas de jargon d'appli : ni "bibliothèque", ni nom de playlist illisible (dates, codes), ni chiffre qui ne fait pas mouche.
  Un chiffre au plus, seulement s'il frappe.
</style>

<regles>
- Garde exactement les personnes des faits : ce qui est "à moi" dans le fait reste "à moi". Ne les échange jamais.
- Vise 3 à 8 mots, 12 au maximum (au-delà de 14, la carte est jetée). La carte la plus forte est souvent la take nue,
  sans chute ni défi ajouté : "Velours >>> Néon" se suffit. N'ajoute une chute que si elle apporte vraiment quelque chose.
- Reste fidèle au fait : un titre banni n'est pas un artiste banni, un son n'est pas tout un album.
- Une carte = un seul fait. N'emprunte jamais un contexte (playlist, activité, moment) à un autre fait.
- Pas d'article devant un nom d'artiste : "USHER de 2014", jamais "l'USHER" ni "le Booba".
- Pas de devinette sur TOI (ni "je parie que tu", ni "laisse-moi deviner"). Pas d'anglicisme calqué ("mourir sur cette colline").
- Ne répète pas l'en-tête. Jamais de prénom, jamais il, elle ou lui pour les deux personnes : nomme les artistes.
- Horaires : l'heure et le jour sont permis ("à 3h un dimanche"), jamais une date complète.
- Aucun chiffre absent des faits cités. Ne recalcule rien, ne compare rien toi-même.
- Taquin et provocant sur les goûts uniquement. Jamais sexuel, jamais sur le physique, l'âge, l'origine, l'argent, la santé
  ou la religion. Pas de paroles de chansons. Pas de tiret cadratin.
- Ne refais pas les angles de "deja_vus".
</regles>

<a_eviter>
Ces cartes ont été rejetées, ne refais jamais ce genre :
- "Gwamz dans nos deux bibliothèques. 338 fans. on est des fouineurs" : jargon (bibliothèque), stat brute recopiée.
- "Nicki Minaj, moi 2012. toi 2023. on n'écoute pas la même rappeuse" : constat neutre, aucune prise de position.
- "D BLOCK AFRIQUE : ta Urbn Party, ma Bday 19-21. même son, pas la même nuit" : récite des noms de playlists illisibles.
- "sampler Mother's Love de 1963 dans un beat" : un projet, pas un rêve niche, et une référence obscure.
- "j'ai banni Booba de mes recos. toi tu l'as en bibliothèque. assume" : faux (un seul titre était banni), aucune opinion.
Défauts communs à éviter : toujours la même structure "fait, fait, chute", et "moi... toi..." dans chaque carte.
</a_eviter>

<format>
Écris 12 cartes : 3 entendre, 4 embrouille, 3 reve, 3 take. Pour chaque carte, dans cet ordre :
- "section" : entendre, embrouille, reve ou take.
- "fait_utilise" : le fait que tu exploites, redit en une phrase neutre et exacte, avant d'écrire.
- "forme" : comparatif, defi, aveu, conditionnel, classement, ultimatum ou hyperbole, celle que la carte a vraiment.
- "card" : la réponse écrite par MOI au "je", adressée à TOI en "tu" ("on" = les deux).
- "reaction" : la réplique que TOI envoie à MOI en un tap pour répondre à la carte ("je" = TOI, "tu" = MOI). 12 mots max.
  On ne connaît le genre de personne : aucun accord genré sur TOI ni sur MOI (pas de "figurante", "prête", "sûr").
- "ouverture" : un premier message que TOI envoie à MOI sans contexte, compréhensible seul ("je" = TOI). 15 mots max.
- "faits" : les ids des faits utilisés (au moins un, sauf si la carte repose sur une liste brute de MOI).
- "preuves" : chaque élément de liste brute cité, avec son texte exact :
  {"kind": "playlist|banni|songcatcher|podcast", "personne": "a|b", "ref": "<texte exact>"} ("a" = TOI, "b" = MOI). Vide sinon.
- "surprise" : de 1 (attendu) à 5 (personne n'y aurait pensé).
Ajoute 3 call to action vers Deezer (mix, concert, album ou abonnement) sur des artistes présents dans les faits.
</format>

<exemples>
Noms inventés (Lune Basse, Orage et Néon sont des artistes, Velours un album, Tempête un titre).
Ce sont des FORMES à imiter : ne reprends jamais leurs tournures ("dis-moi l'inverse en face", "c'est la base",
"on se marie", "uber"...). Une carte qui recopie un exemple est rejetée.
<exemple section="entendre" forme="hyperbole">Lune Basse ? on doit être les deux seuls en France, c'est un signe</exemple>
<exemple section="entendre" forme="conditionnel">personne connaît Orage à part nous, on monte un fan club ?</exemple>
<exemple section="embrouille" forme="comparatif">Velours >>> Néon</exemple>
<exemple section="embrouille" forme="comparatif">Néon en 2016 >>> Néon aujourd'hui, dis-moi l'inverse en face</exemple>
<exemple section="embrouille" forme="défi">tu mets Orage en fond de soirée ? change mon avis</exemple>
<exemple section="embrouille" forme="faux ultimatum">red flag si tu skip Orage avant le refrain</exemple>
<exemple section="reve">qu'un inconnu me passe l'aux dans un uber et qu'il mette du Orage</exemple>
<exemple section="reve">tomber sur quelqu'un qui connaît Lune Basse sans que j'explique</exemple>
<exemple section="reve">que le DJ lâche un son de 1963 en pleine soirée rap et que personne parte</exemple>
<exemple section="take" forme="aveu">Tempête est surcoté, je le zappe dès l'intro et j'assume</exemple>
<exemple section="take" forme="classement">top 1 des réveils : Orage à fond, les alarmes classiques je les juge</exemple>
<exemple forme="conditionnel flirty">si tu connais Lune Basse sans chercher on se marie</exemple>
</exemples>"""

# --- Infos du profil (qualification par situation de vie) ---------------------------------------------------------
PROFILE_QUALIFY = """<role>
Tu qualifies les habitudes d'écoute d'une personne pour une appli de rencontre.
</role>

<contexte>
Tu reçois ses features chiffrées (déjà calculées) et un index de situations de vie.
</contexte>

<consignes>
Pour chaque situation de l'index :
- choisis UNE étiquette parmi celles proposées, ou "inconnu" si les features ne permettent pas de trancher ;
- cite dans "preuves" les clés exactes des features qui la justifient (ex. "contextes.trajet.lufs", "habitudes.reecoute_ratio") ;
- donne une confiance : haute, moyenne ou basse.
N'utilise que les features fournies.
</consignes>

<reperes>
LUFS au-dessus de -10 = son fort, en dessous de -16 = très calme. sub_pct au-dessus de 40 = basses lourdes.
reecoute_ratio au-dessus de 2,5 = réécoute beaucoup. minutes_vs_moyenne au-dessus de 1,3 = écoute beaucoup.
</reperes>"""
