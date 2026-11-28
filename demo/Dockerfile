# Image d'hébergement Nerdit : seul Flask sert la démo (numpy ne sert qu'à synth.py, hors ligne)
FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir Flask==3.1.3
COPY . .
RUN useradd -m app && chown -R app /app/data
USER app
ENV HOST=0.0.0.0 PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "server.py"]
