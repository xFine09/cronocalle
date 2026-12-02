# Cronos Natación

App web para organizar qué cronometradores cubren cada calle en cada turno de las
competiciones de natación de la provincia de Cádiz: disponibilidad (importada de un
Google Form o respondida en el portal de cada crono), asignación automática por
cercanía, cuadrante editable con bloqueos, resumen e imprimible.

Python + Flask + SQLite, sin ORM ni JavaScript pesado. En producción, gunicorn en Docker
detrás de un proxy inverso con HTTPS.

## Instalación en local (desarrollo)

Requisitos: Python 3.11 o posterior.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python init_db.py
```

`init_db.py` crea `instance/cronos.sqlite3` con el esquema y los 45 municipios de Cádiz.
Otras opciones:

| Orden | Qué hace |
|---|---|
| `python init_db.py --actualizar` | Crea la base si falta; si existe, le añade las tablas nuevas sin tocar los datos. **Ejecútalo tras cada actualización del código.** |
| `python init_db.py --municipios` | Añade a una base existente los municipios del seed que falten. |
| `python init_db.py --force` | Borra la base y la crea de nuevo (**se pierden los datos**). |

Contraseña del administrador: genera su hash y pásalo en `ADMIN_PASSWORD_HASH`.

```bash
python -c "from werkzeug.security import generate_password_hash as g; print(g(input('Contraseña: ')))"
```

Arrancar en modo desarrollo (vale la `SECRET_KEY` de desarrollo):

```bash
ADMIN_PASSWORD_HASH='scrypt:32768:8:1$...' flask --app app run --debug
```

Abre <http://localhost:5000/admin/>. Tests:

```bash
pytest
```

## Variables de entorno

Toda la configuración va por variables de entorno (`config.py`); no hay secretos en el repositorio.

| Variable | Uso | Por defecto |
|---|---|---|
| `SECRET_KEY` | Firma de la cookie de sesión. **Obligatoria fuera de `--debug`**: con ≥ 32 caracteres; si no, la app no arranca. | clave de desarrollo |
| `ADMIN_PASSWORD_HASH` | Hash Werkzeug de la contraseña del admin. Cambiarlo cierra las sesiones abiertas. | vacío: login desactivado |
| `BASE_URL` | URL pública. Con `https://` la cookie de sesión es `Secure` y se llama `__Host-sesion`. También forma los enlaces del portal. | `http://localhost:5000` |
| `TRUSTED_PROXIES` | Nº de proxies inversos delante. Con 0 se ignoran las cabeceras `X-Forwarded-*`. | `0` |
| `DATABASE_PATH` | Fichero SQLite. | `instance/cronos.sqlite3` |
| `UPLOAD_DIR` | CSV subidos entre pasos de la importación. | `instance/importaciones` |
| `BACKUP_DIR` | Carpeta de las copias de seguridad. | `instance/copias` |
| `BACKUP_KEEP` | Nº de copias diarias que se conservan. | `30` |
| `BACKUP_TIME` | Hora local de la copia diaria (`HH:MM`). | `03:30` |
| `WEB_CONCURRENCY` | Procesos de gunicorn. | `2` |

Generar una `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Despliegue con Docker

La imagen (`Dockerfile`) lleva Python 3.14, la app y gunicorn; corre como usuario sin
privilegios y guarda la base en el volumen `/datos` y las copias en `/copias`. Al
arrancar ejecuta `init_db.py --actualizar`, así que la primera vez crea la base y en las
siguientes aplica los cambios de esquema.

`compose.yaml` levanta dos servicios con la misma imagen:

- `web`: gunicorn en el puerto 8000, publicado solo en `127.0.0.1` (delante va el proxy).
- `copias`: hace una copia de la base cada día a `BACKUP_TIME` (y otra al arrancar si falta la de hoy).

### 1. Configuración

```bash
cp .env.example .env
```

Rellena `.env`:

```ini
SECRET_KEY=pega-aquí-la-clave-generada
ADMIN_PASSWORD_HASH='scrypt:32768:8:1$sal$resumen'
BASE_URL=https://cronos.example.org
TRUSTED_PROXIES=1
```

El hash lleva `$`: ponlo **entre comillas simples**, o docker compose lo tomará por
variables y lo dejará cortado (la app avisa en el log si el hash no tiene la forma
`método$sal$hash`). Protege el fichero con `chmod 600 .env`.

### 2. Arrancar

```bash
docker compose up -d --build
```

```bash
docker compose logs -f web
```

### 3. Proxy inverso con HTTPS

La app no sirve HTTPS: ponle delante Caddy o nginx en el mismo servidor y deja
`TRUSTED_PROXIES=1`. Con Caddy basta un `Caddyfile` (obtiene el certificado solo):

```
cronos.example.org {
    reverse_proxy 127.0.0.1:8000
}
```

Con nginx, además del certificado (certbot):

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Host $host;
    access_log off;  # las URL del portal llevan el token del crono
}
```

`X-Forwarded-For` debe llevar la IP real: el límite de intentos de login cuenta por IP.

### 4. Actualizar

```bash
git pull
```

```bash
docker compose up -d --build
```

El esquema se pone al día solo al arrancar `web`.

## Copias de seguridad

`copia_seguridad.py` usa la API de copia de SQLite, que da una copia coherente aunque la
app esté escribiendo. Cada copia se comprueba con `PRAGMA integrity_check`, se escribe
con permisos `600` y se llama `cronos-AAAA-MM-DD.sqlite3`; se conservan las
`BACKUP_KEEP` más recientes.

- **Con Docker**: lo hace el servicio `copias`. Copia manual: `docker compose exec web python copia_seguridad.py`.
- **Sin Docker**: un cron diario, por ejemplo a las 03:30:

  ```cron
  30 3 * * * cd /srv/cronos-natacion && .venv/bin/python copia_seguridad.py
  ```

  O deja corriendo `python copia_seguridad.py --diario` como servicio (systemd).

Las copias están en el mismo servidor: llévate de vez en cuando una fuera (por ejemplo
con `docker compose cp web:/copias ./copias` y luego a otro equipo o almacenamiento).

### Restaurar

```bash
docker compose stop web copias
```

```bash
docker compose run --rm --no-deps web sh -c 'rm -f /datos/cronos.sqlite3-journal && cp /copias/cronos-2026-12-01.sqlite3 /datos/cronos.sqlite3'
```

```bash
docker compose up -d
```

Sin Docker: para la app, copia el fichero encima de `DATABASE_PATH` y arráncala.

## Seguridad

- **Secretos por entorno**: `SECRET_KEY` y `ADMIN_PASSWORD_HASH` nunca van en el
  repositorio. Fuera de `--debug` la app no arranca con la clave de desarrollo ni con una
  de menos de 32 caracteres. La contraseña solo existe como hash de Werkzeug (scrypt).
- **Sesión**: cookie firmada `HttpOnly`, `SameSite=Lax` y, con `BASE_URL` en https,
  `Secure` con prefijo `__Host-`; caduca a las 12 h. El login renueva la sesión (sin
  fijación) y cambiar el hash invalida las sesiones abiertas.
- **Límite de login**: 5 intentos por IP (o por /64 en IPv6) cada 15 minutos; después,
  `429` con `Retry-After`. Se guarda en SQLite, así que vale para todos los procesos de gunicorn.
- **CSRF**: token por sesión en todos los POST.
- **Portal del crono**: el enlace `/c/<token>` lleva 256 bits aleatorios (`secrets`); se
  puede regenerar desde la ficha del crono. Respuestas sin caché, sin `Referer` ni
  indexación. gunicorn no guarda registro de accesos para que el token no acabe en los logs.
- **Cabeceras**: CSP estricta (sin JS ni estilos en línea), `X-Frame-Options: DENY`,
  `nosniff`, `Referrer-Policy`, HSTS con https y `no-store` en las páginas del admin.
- **Entradas**: SQL siempre parametrizado; formularios validados en `app/validacion.py`;
  plantillas Jinja con autoescape; subidas de hasta 5 MB, guardadas con nombre aleatorio
  y borradas a las 24 h.
- **Contenedor**: usuario sin privilegios, sistema de ficheros de solo lectura, sin
  capacidades y con `no-new-privileges`.

## Estructura

Ver [CLAUDE.md](CLAUDE.md) para el dominio, el modelo de datos y las convenciones.
