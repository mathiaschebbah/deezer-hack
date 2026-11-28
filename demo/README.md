# Démo Écho

Maquette web de l'équipe 08 : profils, match, chat et mix à deux, construits sur des profils synthétiques au format de l'API Deezer.

## Lancer

Depuis la racine du repo, avec ffmpeg installé :

```sh
uv pip install --python starter/.venv/bin/python -r demo/requirements.txt
starter/.venv/bin/python demo/synth.py     # régénère demo/data/profiles.json (catalogue et audio réels)
starter/.venv/bin/python demo/server.py    # http://localhost:5050
```

La clé `OPENROUTER_API_KEY` est lue dans l'environnement ou dans `starter/.env`. Le modèle se change avec `INSIGHTS_MODEL`.

## Ce que fait chaque fichier

- `pipe_types.py` : les champs des types Pipe relevés par introspection, et `validate()` qui vérifie la forme des profils synthétiques.
- `synth.py` : deux profils synthétiques. Titres, artistes, albums et extraits audio viennent du vrai catalogue Deezer. Playlists, statistiques d'écoute, favoris et concert sont inventés.
- `audio.py` : LUFS, part de basses, tenue de la 808 et tempo mesurés sur l'extrait de 30 s.
- `features.py` : features chiffrées par personne et ce qui est commun au duo.
- `situations.json` : l'index des situations de vie et leurs étiquettes possibles.
- `insights.py` : le LLM qualifie chaque situation avec des preuves vérifiées par le code, puis écrit les cards, les icebreakers et les call to action.
- `server.py` et `static/` : le backend Flask et la maquette.
