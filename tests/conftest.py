import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.db import conectar
from init_db import crear_base

CONTRASENA = "contrasena-de-prueba"
HASH = generate_password_hash(CONTRASENA)


@pytest.fixture
def ruta_db(tmp_path):
    ruta = tmp_path / "prueba.sqlite3"
    crear_base(ruta)
    return ruta


@pytest.fixture
def app(ruta_db, tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "clave-de-prueba",
            "DATABASE_PATH": ruta_db,
            "UPLOAD_DIR": tmp_path / "importaciones",
            "ADMIN_PASSWORD_HASH": HASH,
            "SESSION_COOKIE_SECURE": False,
        }
    )


@pytest.fixture
def db(ruta_db):
    """Conexión aparte para preparar datos y comprobar resultados."""
    conexion = conectar(ruta_db)
    conexion.isolation_level = None  # autocommit
    yield conexion
    conexion.close()


class Cliente:
    """Cliente de pruebas que añade el token CSRF a los POST."""

    def __init__(self, app):
        self.http = app.test_client()

    def get(self, url, **kwargs):
        return self.http.get(url, **kwargs)

    def token(self) -> str:
        with self.http.session_transaction() as sesion:
            return sesion.setdefault("csrf_token", "token-de-prueba")

    def post(self, url, data=None, **kwargs):
        datos = {"csrf_token": self.token(), **(data or {})}
        return self.http.post(url, data=datos, **kwargs)


@pytest.fixture
def anonimo(app):
    return Cliente(app)


@pytest.fixture
def admin(app):
    cliente = Cliente(app)
    respuesta = cliente.post("/admin/login", {"contrasena": CONTRASENA})
    assert respuesta.status_code == 302
    return cliente


@pytest.fixture
def municipio(db):
    return db.execute(
        "INSERT INTO municipios (nombre, lat, lon) VALUES (?, ?, ?)",
        ("Écija", 37.5415, -5.0826),
    ).lastrowid


@pytest.fixture
def sede(db):
    return db.execute(
        "INSERT INTO sedes (nombre, lat, lon, calles) VALUES (?, ?, ?, ?)",
        ("Piscina Municipal", 37.39, -5.98, 8),
    ).lastrowid


@pytest.fixture
def crono(db, municipio):
    return db.execute(
        "INSERT INTO cronos (nombre, email, municipio_id, token) VALUES (?, ?, ?, ?)",
        ("Ana Prueba", "ana@example.com", municipio, "token-inicial"),
    ).lastrowid


@pytest.fixture
def asignacion(db, sede, crono):
    """Deja a `crono` asignado a la calle 6 de un turno en `sede`."""
    competicion = db.execute(
        "INSERT INTO competiciones (nombre, sede_id) VALUES (?, ?)",
        ("Trofeo", sede),
    ).lastrowid
    turno = db.execute(
        "INSERT INTO turnos (competicion_id, fecha, momento) VALUES (?, ?, ?)",
        (competicion, "2027-01-16", "manana"),
    ).lastrowid
    db.execute(
        "INSERT INTO asignaciones (turno_id, calle, crono_id) VALUES (?, ?, ?)",
        (turno, 6, crono),
    )
