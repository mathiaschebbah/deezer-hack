# Crossfade

Équipe 08 · Hackathon Unaite × Deezer, 28 et 29 novembre 2026 · track 1, hyper-personnalisation.

Crossfade est une couche Deezer dans une appli de rencontre (maquette fidèle de Hinge). Sur le profil d'une personne, des
**Data Cards** la présentent par ses vraies écoutes et confrontent la personne qui lit à ses propres goûts. Après le
match, des **icebreakers** prennent parti sur un goût commun, et des **call to action** agissent pour de vrai sur
Deezer : Shaker à deux, album en favori, alerte concert.

Tout vient de deux vrais comptes Deezer (Nawilo lit, Kiddy est le profil), lus par l'API GraphQL Pipe.

## Comment ça marche

```
Pipe (GraphQL Deezer) ──► pipe/dump.py ──► Postgres
                                              │
                    listening/profile.py ◄────┘  profils, stats mensuelles, favoris, historique
                              │
                    cards/facts.py               faits calculés par le code : communs, débats, horodatages, aveux
                              │
                    cards/generate.py ──► LLM    un appel écrit les 5 cartes, les icebreakers et les CTA en JSON strict
                              │
                    cards/checks.py              fidélité aux faits, voix, longueur, sujets interdits ; réécriture ciblée
                              │
                    cards/cta.py                 chaque CTA relié à un id Deezer réel, sinon retiré
                              │
                    build.py ──► table generations (tâche de fond) ──► FastAPI ──► frontend Vite (maquette)
                                                                       │
                                              deezer/actions.py   mutations Pipe au clic, gardées dans cta_actions :
                                                                  musicTogetherCreateGroup, musicTogetherJoinGroup,
                                                                  addTracksToPlaylist, addAlbumToFavorite,
                                                                  subscribeToLiveEventNotification
```

Le LLM ne calcule ni ne compare rien : il choisit un angle parmi des faits déjà vérifiés et l'écrit. Le code revérifie
chaque carte (chiffres, noms, personnes, longueur) et ne redemande que les sections rejetées, avec la raison du rejet.

## Arborescence

| Chemin | Rôle |
|---|---|
| `src/main.py` | application FastAPI : API, mot de passe optionnel (`APP_PASSWORD`), frontend construit |
| `src/routes.py` | `/api/demo`, `/api/generations`, `/api/cta/<i>`, `/api/preview/<id>` |
| `src/generations.py` | générations en tâche de fond dans Postgres ; `data/demo.json` sert d'instantané sans base |
| `src/database.py`, `src/models.py` | moteur SQLAlchemy et modèles des 10 tables |
| `src/migrations/` | migrations Alembic : tables du dump (0001), générations et actions CTA (0002) |
| `src/build.py` | assemble profils, cartes, infos du profil et mix |
| `src/prompts.py` | tous les prompts, en sections XML |
| `src/llm.py` | appel OpenRouter en sortie structurée |
| `src/cards/` | faits, génération, vérifications et CTA des Data Cards |
| `src/listening/` | profil d'écoute lu en base et qualification par situation de vie |
| `src/deezer/` | jetons OAuth des deux comptes et actions Deezer |
| `src/pipe/dump.py` | dump exhaustif des deux comptes via Pipe, vers Postgres |
| `src/evals/` | banc d'évaluation du prompt des cartes |
| `frontend/` | la maquette, construite par Vite (`npm run build` produit `frontend/dist`) |
| `src/tests/` | tests unitaires : cartes, connexion OAuth, jetons |
| `src/connect/` | connexion OAuth PKCE des comptes A et B sur `localhost:3000`, dérivée du kit du hackathon (MIT) |

## Lancer en local

Python 3.12, Node 22, Docker pour Postgres.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
(cd frontend && npm ci && npm run build)
docker run -d --name echo-pg -p 127.0.0.1:54329:5432 -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=deezer \
  -v echo-pg-data:/var/lib/postgresql/data postgres:16-alpine
```

1. Copier `.env.example` en `.env` à la racine et le remplir. Créer les tables : `.venv/bin/alembic upgrade head`.
2. Connecter les comptes A et B : `cd src && ../.venv/bin/uvicorn connect.app:app --port 3000`, puis
   http://localhost:3000.
3. Remplir la base : `cd src && ../.venv/bin/python -m pipe.dump all`.
4. Lancer l'appli : `cd src && ../.venv/bin/uvicorn main:app --port 8000`, puis http://localhost:8000. En
   développement du frontend, `cd frontend && npm run dev` relaie `/api` vers le port 8000. Le menu ⋯ d'Explorer
   lance une génération en tâche de fond (environ 70 s et 0,06 $ avec Opus 5.5) et suit son statut.

Tests : `cd src && ../.venv/bin/python -m unittest discover -s tests -t .`

## Évaluer le prompt

`cd src && ../.venv/bin/python -m evals.cards 4 sortie.json` génère 4 jeux en parallèle sur les vrais profils,
chacun avec un historique vierge, et les note par le code : cartes acceptées dès le premier appel, appels, coût, longueur,
raisons de rejet. Mesures du 29/11 avec Opus 5.5 en effort low, 4 jeux par version :

| Version | Acceptées au 1er appel (sur 5) | Appels par jeu | Coût par jeu | Rejets |
|---|---|---|---|---|
| Référence | 4,50 | 1,75 | 0,099 $ | trop long, recopie d'exemple, généralisation |
| Règles positives avec leur raison, longueur cohérente avec le code | 4,75 | 1,25 | 0,079 $ | trop long |
| Plus une consigne d'ancrage des icebreakers (annulée) | 3,25 | 2,00 | 0,111 $ | trop long ×5 |
| Version retenue : la 2e sans l'exemple cité, recopié tel quel | 4,25 | 1,75 | 0,097 $ | trop long ×3 |

Les écarts restent dans le bruit à 4 jeux (environ ±0,8 carte) : la version retenue s'aligne sur les recommandations
d'Anthropic sans régression mesurable, sans gain démontré. Chaque jeu finit à 5 cartes sur 5 grâce à la réécriture ciblée.

## Déployer sur Nerdit

L'app Nerdit garde son nom technique `echo`. Elle est construite depuis `main` et redéployée à chaque push.
Elle est publiée en partage hébergé privé sur https://echo--box-node-13277e7610e-8c2cee.nodes.nerdit.ai/ : seuls le
compte Nerdit propriétaire et les personnes qu'il autorise dans l'appli Nerdit l'ouvrent, les autres reçoivent un 403.
`APP_PASSWORD` ajoute un mot de passe HTTP Basic si besoin.

L'image sert la maquette et `data/demo.json`. Deux limites, à lever ensemble :

- **Base de données.** La base fait 2,9 Go de données personnelles des deux comptes, hors git. La box propose Postgres
  (`create_database`), mais aucun canal ne permet d'y verser la base depuis ce poste sans la passer par git. Il faudra
  soit lancer `nerdit deploy` depuis un poste du même réseau, soit exporter un instantané réduit aux tables que lit
  l'appli. Sans base, la régénération répond 503 en prod et reste locale.
- **CTA en prod.** Ils agissent au nom du compte A et ont besoin de son jeton :
  `nerdit secrets set echo --prompt DEEZER_SLOT_A_REFRESH_TOKEN`, puis `restart_service`. Le Shaker a aussi besoin de
  `DEEZER_SLOT_B_REFRESH_TOKEN` ; sans lui, le CTA mix crée une playlist. L'app recopie les jetons
  renouvelés dans `/data/deezer.env`. Deezer fait tourner le jeton de renouvellement : ne pas utiliser le même en
  local et en prod au même moment. Sans jeton, le bouton affiche « Réessayer » et la raison.

## Choix techniques

- **Modèle.** Opus 5.5 en effort low écrit les cartes (environ 20 s et 0,11 $ par jeu). Sonnet 5.5 coûte trois fois
  moins mais ses cartes ont moins de mordant ; Gemini 4 Neon est deux fois plus lent. Haiku 5.5 qualifie les infos du
  profil ; sur les cartes, il inversait « je » et « tu ».
- **Jetons Deezer.** Le jeton d'accès vit 6 minutes alors que `expires_in` annonce une heure : `deezer/accounts.py`
  lit l'expiration dans le JWT et renouvelle seul. Un seul processus écrit par compte, sinon les renouvellements se
  marchent dessus.
- **Pipe.** Limite de complexité de 25 000 par requête : le dump réduit profondeur et taille de page jusqu'à passer.
  `subscribeToLiveEventNotification` répond `status: false` pour un concert déjà commencé, d'où le filtre à l'heure près.
- **Shaker.** Le CTA mix crée le Shaker de TOI (`musicTogetherCreateGroup`, « Music Together » dans l'API), y fait
  entrer MOI avec son propre jeton, puis remplit la playlist du groupe : les titres de l'artiste commun d'abord, le mix
  que Deezer calcule pour le groupe ensuite. Un groupe ne se supprime pas : un second clic réutilise celui qui porte le
  même nom. Sans jeton du compte B, ou si Deezer refuse, le CTA retombe sur une playlist collaborative classique.
- **Vie privée.** Le dump (`src/data/pipe/`), les photos, les polices et logos de marque restent hors git. L'appli
  n'affiche ni date complète, ni recherche, ni e-mail : l'heure et le jour seulement.

## Ne jamais committer

`.env`, `.npmrc`, le jeton JFrog, `node_modules/` (SDK Deezer privé), `src/data/pipe/`. Voir `.gitignore`.
