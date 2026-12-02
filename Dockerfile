# Cronos Natación: Flask + gunicorn sobre SQLite.
#   docker build -t cronos-natacion .
# Más fácil con docker compose (compose.yaml): app + copia de seguridad diaria.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Europe/Madrid \
    DATABASE_PATH=/datos/cronos.sqlite3 \
    UPLOAD_DIR=/datos/importaciones \
    BACKUP_DIR=/copias

# tzdata: «hoy» (portal del crono) y la hora de la copia diaria en hora de Madrid.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --user-group --no-create-home --home-dir /app cronos \
 && mkdir -p /datos /copias \
 && chown cronos:cronos /datos /copias \
 && chmod 700 /datos /copias

WORKDIR /app
COPY requirements.txt requirements-prod.txt ./
RUN pip install -r requirements-prod.txt

COPY config.py init_db.py copia_seguridad.py gunicorn.conf.py ./
COPY app ./app

USER cronos
VOLUME ["/datos", "/copias"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/admin/login', timeout=4)"]

# Crea la base si falta (o le añade las tablas nuevas) y arranca gunicorn.
CMD ["sh", "-c", "python init_db.py --actualizar && exec gunicorn 'app:create_app()'"]
