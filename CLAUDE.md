# Cronos Natación: disponibilidad y asignación de cronometradores

App web para organizar qué cronometradores cubren cada calle en cada turno de las competiciones de natación.

## Stack y principios

- **Python + Flask + SQLite**, plantillas **Jinja**. Nada de ORM: `sqlite3` de la stdlib con SQL a mano.
- **Sin JS pesado.** Formularios HTML normales; HTMX opcional y servido como fichero estático (sin CDN, sin build).
- **Sin dependencias innecesarias.** `requirements.txt` solo lleva Flask (trae Jinja2 y Werkzeug); `requirements-prod.txt` añade gunicorn (solo producción). CSV con el módulo `csv` de la stdlib. Antes de añadir una dependencia, justifícala.
- **Todo en español**: interfaz, mensajes, nombres de tablas, columnas, rutas y, en lo posible, identificadores de dominio en el código (`crono`, `sede`, `turno`, `asignacion`...). Las palabras propias de Python/Flask se quedan en inglés.
- Configuración solo por **variables de entorno** (ver `config.py`). Nada de secretos en el repositorio.

## Alcance actual

- Solo la **provincia de Cádiz**: el seed trae sus 45 municipios (coordenadas aproximadas).
- Se trabaja en local; el despliegue (Docker + gunicorn detrás de un proxy con HTTPS) está en `README.md`.

## Dominio

- **Administrador**: un único usuario, entra con contraseña (hash en `ADMIN_PASSWORD_HASH`). Puede ver y editar todo.
- **Cronometrador (crono)**: no tiene contraseña. Se identifica por su **email**.
- Un crono cubre **una calle por turno**. No hay roles distintos entre cronos.
- Cada **sede** tiene un número de **calles**.
- Una **competición** dura **uno o varios días** (no necesariamente seguidos). Cada día tiene turno de **mañana**, de **tarde** o ambos; no hay otros turnos ni nombres editables. Las fechas de la competición son las de sus turnos.
- Al **quitar un turno** se borran su disponibilidad y sus asignaciones. Al **cambiar la fecha** de un día, sus turnos conservan ambas. Al **cambiar la sede** de una competición se borran las asignaciones (bloqueadas incluidas) de calles que la nueva sede no tiene; la disponibilidad se conserva.
- **Disponibilidad** por crono y turno: `disponible = 1/0`; **sin fila = no ha respondido**.
- **Asignación por cercanía**: distancia Haversine entre el municipio del crono y la sede. El administrador puede cambiar cualquier asignación y **bloquearla**; las bloqueadas nunca las toca el algoritmo.

### v1: disponibilidad por Google Forms

En la v1 la disponibilidad **no** la introducen los cronos en la app: se recoge con **un Google Form por competición** (con “recoger direcciones de correo” activado) y el admin **sube el CSV** exportado desde Google Sheets. No se usa la API de Google.

Flujo en la página de la competición: **subir → mapear columnas → vista previa → confirmar**.

- Lectura con `csv`, codificación `utf-8-sig`, delimitador con `csv.Sniffer`. Entre pasos el fichero vive en `UPLOAD_DIR` con nombre aleatorio; se borra al confirmar.
- Mapeo: columna de email (autodetectar “Dirección de correo electrónico” / “Email”), columna de municipio, columna de nombre opcional (solo para las altas) y, para cada turno, columna + texto que significa “disponible” (“Sí”, o “Mañana” en preguntas de casillas). Un turno sin columna no se importa. Se autodetecta lo que se puede: email, municipio, nombre y las columnas cuyo título menciona la fecha del turno (19/12 o «19 de diciembre»).
- `disponible = 1` si la celda contiene ese texto como palabras completas (sin distinguir mayúsculas ni tildes: «Sí» no marca «Sin coche»), si no `0`.
- Varias respuestas del mismo email: gana la última (el CSV viene en orden cronológico); si esa última tiene un error, ese email no se importa.
- Email desconocido → alta de crono (nombre = columna de nombre si se ha elegido; si no, provisional = parte local del email). Email conocido con otro municipio → se actualiza y se avisa en la vista previa.
- Municipio no encontrado (nombre normalizado) → error en esa fila, no se importa.
- Reimportar es idempotente: upsert de `disponibilidad` solo para los cronos presentes en el CSV.
- La vista previa muestra altas, cambios, errores y disponibles por turno frente a nº de calles.
- Al confirmar se vuelve a analizar el fichero dentro de la transacción (`BEGIN IMMEDIATE`), con lo que haya en la base en ese momento; si los turnos han cambiado se rechaza. Luego se va a la matriz de disponibilidad.
- Código: `app/importacion.py` (sin Flask: `leer`, `autodetectar`, `validar_mapeo`, `analizar`, `aplicar` y el fichero entre pasos, que caduca a las 24 h) y `app/admin/importacion.py` (rutas `/admin/competiciones/<id>/importar[/<fichero>[/confirmar]]`).

### Carga de municipios por CSV (admin)

`/admin/municipios/cargar`: subir un CSV `nombre,lat,lon` (también `;` y coma decimal; cabeceras `latitud`/`longitud`/`municipio` valen) → vista previa → confirmar. Lógica en `app/carga_municipios.py` (sin Flask; reutiliza `leer` y el fichero entre pasos de `importacion.py`).

- Nombres comparados sin mayúsculas ni tildes: los nuevos se añaden; los existentes con otras coordenadas solo se actualizan si se marca «Actualizar también las coordenadas»; nunca se renombra ni se borra nada.
- Cada fila se valida como en el alta a mano (`validar_municipio`); las erróneas y las repetidas dentro del fichero se listan y no se cargan.
- Al confirmar se vuelve a analizar dentro de la transacción y se borra el fichero.

### Portal del crono: `/c/<token>`

Página pública pensada para móvil; el **token** del crono (columna `cronos.token`) es la única llave, sin sesión.

- Muestra las competiciones con algún turno de hoy en adelante y un selector Sí/No por turno (sin elegir = no se toca; no se puede volver a «sin responder» desde aquí, sí desde la matriz del admin). Solo se responden los turnos que quedan.
- Permite cambiar el municipio de residencia.
- Muestra su calle por turno **solo si `competiciones.publicada = 1`**.
- Respuestas con `Cache-Control: no-store`, `Referrer-Policy: no-referrer` y `X-Robots-Tag: noindex`, porque la URL lleva el token. Token desconocido → 404. Regenerar el token (en la ficha del crono) invalida el enlace anterior.
- El admin ve y copia el enlace en la ficha del crono (`BASE_URL` + `/c/<token>`).

### Matriz de disponibilidad (admin)

`/admin/competiciones/<id>/disponibilidad`: cronos × turnos con —/Sí/No editable, distancia Haversine a la sede (de más cerca a más lejos) y, al pie, los «Sí» de los cronos activos frente a las calles.

- Solo se guardan las celdas que el admin ha cambiado respecto a lo que mostró la matriz al abrirse (campo oculto `orig_<crono>`), para no pisar respuestas que lleguen entretanto por el portal o el CSV.
- Si los turnos de la competición cambian mientras tanto, se rechaza el guardado (campo `turnos`).
- «—» borra la fila: vuelve a «no ha respondido».

### Reglas de asignación automática (por turno)

`app/asignacion.py`: `calcular(...)` es pura (datos en memoria) y `proponer_asignacion(db, competicion_id)` lee la base y la llama. Devuelven una `Propuesta` y **no escriben**; `aplicar(db, propuesta)` la guarda (dentro de la transacción de quien llama).

1. Se conservan las asignaciones `bloqueada = 1`.
2. Se borran las no bloqueadas del turno (al aplicar la propuesta; la propuesta las ignora).
3. Candidatos: cronos `activo = 1`, con `disponible = 1` en ese turno y no asignados ya en ese turno (en una calle bloqueada).
4. Orden: primero los disponibles en **todos** los turnos de la competición (ahorra desplazamientos); luego distancia Haversine (km) a la sede; empate → nombre normalizado (sin tildes ni mayúsculas) → id.
5. Se rellenan las calles libres de 1 a `sedes.calles` en orden.
6. Si faltan cronos, las calles quedan vacías: `PropuestaTurno.vacias` y el total en `Propuesta.calles_vacias`.

### Cuadrante (admin)

`/admin/competiciones/<id>/cuadrante`: calles × turnos, con un desplegable por celda (cronos activos agrupados en Disponibles / Sin responder / No disponibles, con km) y una casilla «Bloqueada».

- **Asignación automática** (`POST .../cuadrante/automatica`): propone y aplica en la misma transacción; avisa de cuántas calles quedan vacías.
- **Guardar**: solo se reescriben (enteros) los turnos que el admin ha tocado respecto a lo que vio (campo oculto `orig_<turno>`, codificado con `codificar_turno`). Si ese turno ha cambiado en la base entretanto, se rechaza; si cambian los turnos o las calles de la sede (campos `turnos`, `calles`), también.
- Un crono repetido en un turno no se guarda (nada del envío) y se vuelve a mostrar el formulario con lo que el admin había puesto.
- «Bloqueada» en una calle vacía se ignora. Las celdas avisan si el crono dijo que no, no ha respondido o está inactivo.

### Resumen e imprimible (admin)

Datos en `app/resumen.py` (`resumir(db, competicion_id)`, sin Flask); el nombre de la competición en la lista enlaza al resumen.

- `/admin/competiciones/<id>`: calles cubiertas/vacías; por turno, Sí/No/sin responder (solo cronos activos), cubiertas, vacías y bloqueadas; asignaciones a revisar (el crono dijo que no, no respondió o está inactivo); cronos asignados con su calle por turno; cronos activos con turnos sin responder y su contacto.
- `/admin/competiciones/<id>/imprimir`: una rejilla calle × turno por día y, en página aparte, la tabla por cronometrador (teléfono y calle por turno). Marca «Borrador» si no está publicada. Se imprime con el navegador (sin JS); `@media print` en `estilo.css` oculta la cabecera y los avisos y fuerza colores claros.

### Seguridad

- `create_app` no arranca fuera de `debug`/`testing` si `SECRET_KEY` es la de desarrollo o tiene menos de 32 caracteres; avisa si el hash del admin no tiene la forma `metodo$sal$hash` o si `BASE_URL` no es https.
- Cookie de sesión `HttpOnly`, `SameSite=Lax`; con `BASE_URL` https, `Secure` y nombre `__Host-sesion` (si no, `sesion`).
- Cabeceras en toda respuesta (`setdefault`, el portal conserva las suyas): CSP estricta (sin JS ni estilos en línea: no los añadas), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`, HSTS si la petición es https. El blueprint del admin añade `Cache-Control: no-store`.
- `TRUSTED_PROXIES` > 0 activa `ProxyFix` (IP real y esquema).
- Límite de login en `app/limite_login.py` (sin Flask): 5 intentos por IP (IPv6: /64) en 15 min, en la tabla `intentos_login`. El intento se anota *antes* de comprobar la contraseña con `BEGIN IMMEDIATE` (sin carreras entre procesos de gunicorn); bloqueada → 429 con `Retry-After`; login correcto → se borran los de esa IP.
- `MAX_FORM_PARTS = 50_000` (la matriz envía un campo por crono y turno); el tope real es `MAX_CONTENT_LENGTH`.
- gunicorn sin registro de accesos: las URL del portal llevan el token.

### Copias de seguridad

`copia_seguridad.py` (stdlib): `Connection.backup` desde la base abierta en solo lectura → fichero temporal `600` → `PRAGMA integrity_check` → `os.replace` a `BACKUP_DIR/cronos-AAAA-MM-DD.sqlite3`; conserva las `BACKUP_KEEP` más recientes. `--diario` no termina: copia al arrancar si falta la de hoy y luego cada día a `BACKUP_TIME`. En Docker lo corre el servicio `copias` de `compose.yaml`.

## Modelo de datos

```
municipios(id, nombre, lat, lon)
cronos(id, nombre, email, telefono, municipio_id, activo, token)
sedes(id, nombre, lat, lon, calles)
competiciones(id, nombre, sede_id, publicada)
turnos(id, competicion_id, fecha, momento)         -- momento: 'manana' o 'tarde'
disponibilidad(crono_id, turno_id, disponible)     -- sin fila = no ha respondido
asignaciones(turno_id, calle, crono_id, bloqueada) -- UNIQUE(turno_id, calle)
intentos_login(ip, momento)                         -- límite de login; se purga sola
```

Restricciones en `app/schema.sql`:
- `cronos.email UNIQUE`, siempre en minúsculas. `cronos.token UNIQUE NOT NULL`.
- `UNIQUE(competicion_id, fecha, momento)` + `CHECK(momento IN ('manana','tarde'))` → como mucho 2 turnos por día. Al menos un turno por competición y máximo de días: en la aplicación.
- `UNIQUE(turno_id, crono_id)` en asignaciones → un crono, una calle por turno.
- `calle <= sedes.calles` no se puede expresar con CHECK en SQLite: se valida en la aplicación.
- `ON DELETE CASCADE` desde turnos, disponibilidad y asignaciones; `RESTRICT` al borrar municipios, sedes o cronos en uso. `PRAGMA foreign_keys = ON` en cada conexión.
- Booleanos como `INTEGER` 0/1; fechas como texto ISO `AAAA-MM-DD`.
- Todo el esquema con `IF NOT EXISTS`: `init_db.py --actualizar` lo reaplica a una base existente. Solo sirve para cambios que **añaden** tablas o índices; cambiar columnas exige una migración a mano.

## Estructura

```
config.py            # Config leída de variables de entorno (sin importar Flask)
init_db.py           # Crea la base (app/schema.sql) y carga los municipios; --actualizar
copia_seguridad.py   # Copia diaria de la base (sin Flask)
gunicorn.conf.py     # gunicorn: 2 procesos gthread, sin access log
Dockerfile           # Imagen de producción (usuario sin privilegios, volúmenes /datos y /copias)
compose.yaml         # Servicios web + copias; variables en .env (ver .env.example)
README.md            # Instalación y despliegue
requirements.txt
requirements-dev.txt # + pytest
requirements-prod.txt # + gunicorn
app/
  __init__.py        # create_app()
  db.py              # conexión sqlite por petición (g)
  schema.sql
  csrf.py            # token CSRF en sesión, comprobado en todo POST
  validacion.py      # validación de formularios (sin Flask)
  geo.py             # distancia Haversine (sin Flask)
  formato.py         # fechas y km para mostrar (sin Flask)
  disponibilidad.py  # guardar respuestas de disponibilidad (sin Flask)
  texto.py           # normalizar nombres (sin tildes ni mayúsculas)
  tokens.py          # token aleatorio de cada crono
  limite_login.py    # límite de intentos de login por IP (sin Flask)
  asignacion.py      # propuesta de asignación automática (sin Flask)
  resumen.py         # cifras y listados del resumen de una competición (sin Flask)
  importacion.py     # importación del CSV del Google Form (sin Flask)
  carga_municipios.py # carga de municipios desde CSV (sin Flask)
  datos/             # municipios_cadiz.csv (seed: nombre,lat,lon)
  admin/             # blueprint del administrador (/admin): auth, CRUD, matriz, cuadrante, resumen, imprimible e importación
  publico/           # blueprint del portal del crono (/c/<token>)
  templates/
  static/
instance/            # base de datos y CSV subidos (ignorado por git)
tests/
```


## Comandos

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python init_db.py            # crea instance/cronos.sqlite3 y carga municipios (--force para recrearla)
python init_db.py --municipios  # añade a una base existente los municipios del seed que falten
python init_db.py --actualizar  # crea la base si falta; si existe, añade las tablas nuevas
python copia_seguridad.py       # copia de seguridad ahora (--diario: proceso que copia cada día)
flask --app app run --debug
pytest
```

Generar el hash de la contraseña de administrador:

```bash
python -c "from werkzeug.security import generate_password_hash as g; print(g(input('Contraseña: ')))"
```

## Variables de entorno

| Variable | Uso | Por defecto |
|---|---|---|
| `SECRET_KEY` | Firma de la sesión de Flask; ≥ 32 caracteres fuera de `--debug` | valor de desarrollo (solo vale con `--debug`) |
| `DATABASE_PATH` | Ruta del fichero SQLite | `instance/cronos.sqlite3` |
| `ADMIN_PASSWORD_HASH` | Hash Werkzeug de la contraseña del admin | vacío: login desactivado |
| `UPLOAD_DIR` | CSV subidos entre pasos de la importación | `instance/importaciones` |
| `BASE_URL` | URL pública (enlaces del portal; con https, cookie `Secure`) | `http://localhost:5000` |
| `TRUSTED_PROXIES` | Proxies inversos delante (`ProxyFix`) | `0` |
| `BACKUP_DIR` | Carpeta de las copias de seguridad | `instance/copias` |
| `BACKUP_KEEP` | Copias diarias que se conservan | `30` |
| `BACKUP_TIME` | Hora de la copia con `--diario` (`HH:MM`, hora local) | `03:30` |
| `WEB_CONCURRENCY` | Procesos de gunicorn | `2` |

## Hoja de ruta

1. Login admin + layout (CSRF propio en sesión, flash).
2. Catálogos: municipios (+ carga CSV `nombre,lat,lon`), sedes, cronos.
3. Competiciones y turnos; publicar/despublicar.
4. Importación del Google Form.
5. Asignación automática + cuadrante editable con bloqueos.
6. Resumen por competición y cuadrante imprimible.
7. Tests con `pytest` (`requirements-dev.txt`): ampliarlos con cada fase.

Hechos: 1 a 6; la 7 se amplía con cada fase. Además: endurecimiento de seguridad, copias de seguridad, Docker y README. Además, fuera de la hoja de ruta: portal del crono y matriz de disponibilidad (ver arriba). Publicar/despublicar: botón en la lista de competiciones (`POST /admin/competiciones/<id>/publicar` con `publicada=1|0`, explícito para que un doble clic no lo deshaga).

## Convenciones

- SQL siempre parametrizado (`?`), nunca con f-strings.
- Formularios con protección CSRF propia (token en sesión), sin Flask-WTF.
- Toda ruta de `/admin` exige sesión de administrador (salvo `/admin/login`).
- Lógica de dominio (importación, asignación, geo) en módulos sin dependencia de Flask.
- Tests con `pytest` sobre una base SQLite temporal.
