# Image d'hébergement Nerdit, construite depuis la racine du dépôt : seule la démo Flask est servie
# (numpy ne sert qu'à demo/synth.py, lancé hors ligne)
FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir Flask==3.1.3
COPY demo/ .
RUN useradd -m app && chown -R app /app/data
USER app
ENV HOST=0.0.0.0 PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "server.py"]
