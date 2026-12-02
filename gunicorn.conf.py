"""Configuración de gunicorn (la carga sola al arrancar desde este directorio)."""

import os

bind = os.environ.get("GUNICORN_BIND", "0.0.0.0:8000")
# SQLite admite un solo escritor a la vez: pocos procesos y algunos hilos bastan.
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
worker_class = "gthread"
threads = 4
timeout = 60
graceful_timeout = 20

# Sin registro de accesos: las URL del portal llevan el token del crono (/c/<token>).
accesslog = None
errorlog = "-"
loglevel = "info"

proc_name = "cronos-natacion"
