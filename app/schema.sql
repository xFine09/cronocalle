-- Esquema de la base de datos. Booleanos como INTEGER 0/1; fechas ISO AAAA-MM-DD.
-- Requiere PRAGMA foreign_keys = ON en cada conexión (lo hace app/db.py).
-- Todo con IF NOT EXISTS: `init_db.py --actualizar` lo vuelve a ejecutar sobre una base
-- existente para añadir las tablas nuevas (solo sirve para cambios que añaden).

CREATE TABLE IF NOT EXISTS municipios (
    id      INTEGER PRIMARY KEY,
    nombre  TEXT    NOT NULL UNIQUE,
    lat     REAL    NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon     REAL    NOT NULL CHECK (lon BETWEEN -180 AND 180)
);

CREATE TABLE IF NOT EXISTS cronos (
    id            INTEGER PRIMARY KEY,
    nombre        TEXT    NOT NULL,
    email         TEXT    UNIQUE CHECK (email = lower(email)),
    telefono      TEXT,
    municipio_id  INTEGER NOT NULL REFERENCES municipios(id) ON DELETE RESTRICT,
    activo        INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
    token         TEXT    NOT NULL UNIQUE  -- llave del portal /c/<token> (secrets.token_urlsafe)
);
CREATE INDEX IF NOT EXISTS idx_cronos_municipio ON cronos(municipio_id);

CREATE TABLE IF NOT EXISTS sedes (
    id      INTEGER PRIMARY KEY,
    nombre  TEXT    NOT NULL UNIQUE,
    lat     REAL    NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon     REAL    NOT NULL CHECK (lon BETWEEN -180 AND 180),
    calles  INTEGER NOT NULL CHECK (calles > 0)
);

CREATE TABLE IF NOT EXISTS competiciones (
    id         INTEGER PRIMARY KEY,
    nombre     TEXT    NOT NULL,
    sede_id    INTEGER NOT NULL REFERENCES sedes(id) ON DELETE RESTRICT,
    publicada  INTEGER NOT NULL DEFAULT 0 CHECK (publicada IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_competiciones_sede ON competiciones(sede_id);

-- Una competición dura uno o varios días; cada día tiene turno de mañana, de tarde o ambos.
-- Las fechas de la competición son las de sus turnos.
CREATE TABLE IF NOT EXISTS turnos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,  -- no reutiliza ids de turnos borrados
    competicion_id  INTEGER NOT NULL REFERENCES competiciones(id) ON DELETE CASCADE,
    fecha           TEXT    NOT NULL CHECK (date(fecha) IS fecha),  -- IS: date() da NULL si no es ISO
    momento         TEXT    NOT NULL CHECK (momento IN ('manana', 'tarde')),
    UNIQUE (competicion_id, fecha, momento)
);

-- Sin fila = el crono no ha respondido para ese turno.
CREATE TABLE IF NOT EXISTS disponibilidad (
    crono_id    INTEGER NOT NULL REFERENCES cronos(id) ON DELETE CASCADE,
    turno_id    INTEGER NOT NULL REFERENCES turnos(id) ON DELETE CASCADE,
    disponible  INTEGER NOT NULL CHECK (disponible IN (0, 1)),
    PRIMARY KEY (crono_id, turno_id)
);
CREATE INDEX IF NOT EXISTS idx_disponibilidad_turno ON disponibilidad(turno_id);

-- Una calle, un crono; un crono, una calle por turno.
-- calle <= sedes.calles se valida en la aplicación.
CREATE TABLE IF NOT EXISTS asignaciones (
    turno_id   INTEGER NOT NULL REFERENCES turnos(id) ON DELETE CASCADE,
    calle      INTEGER NOT NULL CHECK (calle >= 1),
    crono_id   INTEGER NOT NULL REFERENCES cronos(id) ON DELETE RESTRICT,
    bloqueada  INTEGER NOT NULL DEFAULT 0 CHECK (bloqueada IN (0, 1)),
    PRIMARY KEY (turno_id, calle),
    UNIQUE (turno_id, crono_id)
);
CREATE INDEX IF NOT EXISTS idx_asignaciones_crono ON asignaciones(crono_id);

-- Intentos de login del administrador por IP (app/limite_login.py). Se purgan solos.
CREATE TABLE IF NOT EXISTS intentos_login (
    ip      TEXT NOT NULL,
    momento REAL NOT NULL  -- segundos desde 1970 (time.time())
);
CREATE INDEX IF NOT EXISTS idx_intentos_login_ip ON intentos_login(ip, momento);
