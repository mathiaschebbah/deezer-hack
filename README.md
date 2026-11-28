# Deezer Hackathon — Track 1 (Hyper-personnalisation)

Équipe 08 · Unaite × Deezer, 28–29 novembre 2026.

Base : le starter Python officiel (MIT) dans [`starter/`](starter/) — OAuth PKCE, relais GraphQL Pipe, lecteur SDK Web.

## Lancer

Python 3.10+ requis (le Python système macOS est en 3.9).

```sh
cd starter
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
# Mettre le .env de l'équipe (espace « Mes accès équipe ») à la racine de starter/
JFROG_TOKEN=<jeton> npm run sdk:install   # lecteur audio, optionnel
.venv/bin/python app.py                   # http://localhost:3000, playground sur /playground
```

Le callback OAuth n'accepte que `http://localhost:3000/callback`.

## Ne jamais committer

`.env`, `.npmrc`, le jeton JFrog, `node_modules/` (SDK Deezer privé). Voir `.gitignore`.
