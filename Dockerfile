# SIE Tender Intelligence — image de l'application (serveur Linux, base PostgreSQL)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SIE_DATA_DIR=/data \
    TZ=Europe/Paris

# pg_dump/pg_restore pour la sauvegarde depuis l'application ; tzdata pour l'heure de Paris
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client tzdata curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-serveur.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-serveur.txt

COPY . .
RUN useradd --uid 1000 --create-home sie && mkdir -p /data && chown -R sie:sie /data /app
USER sie

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1
# Un seul processus : l'application garde des verrous et des caches en mémoire (largement suffisant pour SIE).
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
