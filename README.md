# Deezer Crossfade 🎧

Team 08, Unaite × Deezer hackathon, November 2026.

Crossfade is a Deezer feature inside a dating app (a Hinge mock-up). It turns two people's real listening into a reason
to talk.

- **Data Cards.** Each profile shows short cards written from real Deezer data, such as
  "t'écoutes General C'mamane aussi ? c'est un signe" or "USHER de 2014 >>> USHER de 2004". The cards compare the
  profile with the person reading it.
- **Icebreakers.** After a match, a first message that takes a side on a shared taste sits above the keyboard.
- **Deezer actions.** One tap creates a Shaker for the two of them, adds an album to favorites or turns on a concert
  alert. These run on the real Deezer accounts.

Everything comes from two real Deezer accounts, read through the Pipe GraphQL API.

## The engine

Writing every card set with an LLM costs about $0.06 per profile view. Crossfade uses template-based generation
instead, so the number of LLM calls grows with matches (O(M)), not with profile views (O(V)).

1. **Facts.** Code computes facts for the pair: rare shared artists, favorite album against favorite album, listening
   eras, late-night plays, tracks one of them skipped. Every number comes from the data, none from the LLM.
2. **Library, offline.** For each fact family, an LLM writes sentence structures with typed slots, reviews them against
   the fact, then a judge LLM scores them. The current library has 140 structures over 20 families and cost $4 to build.
3. **Rendering, per view.** Code picks the best structures for the pair's facts, fills the slots and checks each card.
   This takes 40 ms and calls no LLM.
4. **After a match.** A full LLM call can write personalized icebreakers, as in the original pipeline.

In a blind comparison on our two accounts, a judge LLM rated the template cards 7.6/10 and the cards an LLM wrote for
each view 7.7/10, over 16 duels.

## Stack

| Part | Technology |
|---|---|
| Data | Deezer Pipe GraphQL, dumped to PostgreSQL 16 |
| Back end | FastAPI, SQLAlchemy 2, Alembic, gunicorn |
| Front end | Vite |
| LLM | Claude Opus 5.5 through OpenRouter, offline and after a match only |
| Hosting | Docker, deployed on Nerdit |

In production at Deezer, Spark and Airflow would compute the fact sheets nightly from Kafka and BigQuery. Cassandra would
serve the fact sheets and the structure library, the way Daily Mix serves its LLM-written titles.

## Run it ⚙️

Python 3.12, Node 22, Docker.

```sh
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements-dev.txt
(cd frontend && npm ci && npm run build)
docker run -d --name echo-pg -p 127.0.0.1:54329:5432 -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=deezer postgres:16-alpine
cp .env.example .env && .venv/bin/alembic upgrade head
```

| Step | Command (from `src/`) |
|---|---|
| Connect the two Deezer accounts | `../.venv/bin/uvicorn connect.app:app --port 3000` |
| Dump both accounts | `../.venv/bin/python -m pipe.dump all` |
| Start the app on port 5050 | `../.venv/bin/uvicorn main:app --port 5050` |
| Rebuild the structure library | `../.venv/bin/python -m cards.templates write` |
| Blind comparison against LLM cards | `../.venv/bin/python -m evals.compare out.json` |
| Tests | `../.venv/bin/python -m unittest discover -s tests -t .` |

`CARDS_ENGINE=llm` switches the cards back to one LLM call per set. Without a database, the app serves the snapshot in
`src/data/demo.json`.

Never commit `.env`, the Deezer dump (`src/data/pipe/`), photos, or brand fonts and logos.
