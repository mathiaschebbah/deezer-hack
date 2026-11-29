FROM python:3.12-slim
WORKDIR /app
COPY echo/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY echo/ .
RUN useradd -m app && chown -R app /app/data
USER app
ENV HOST=0.0.0.0 PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "server.py"]
