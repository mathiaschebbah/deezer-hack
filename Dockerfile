FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini .
COPY src/ src/
COPY --from=frontend /frontend/dist frontend/dist
RUN useradd -m app && chown -R app /app
USER app
WORKDIR /app/src
ENV PYTHONUNBUFFERED=1 FRONTEND_DIST=/app/frontend/dist
EXPOSE 8000
CMD ["gunicorn", "-k", "uvicorn.workers.UvicornWorker", "-w", "2", "-b", "0.0.0.0:8000", "--access-logfile", "-", "main:app"]
