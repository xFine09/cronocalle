"""Arranque seguro, cabeceras, cookies, límite de login y tokens."""

import logging

import pytest

from app import create_app, limite_login
from app.db import conectar
from app.tokens import nuevo_token
from config import SECRET_KEY_DESARROLLO
from conftest import CONTRASENA, HASH, Cliente

CLAVE_BUENA = "x" * 40


# --- Arranque -----------------------------------------------------------------


@pytest.mark.parametrize("clave", [SECRET_KEY_DESARROLLO, "", "corta"])
def test_en_produccion_no_arranca_sin_secret_key(ruta_db, clave):
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app({"SECRET_KEY": clave, "DATABASE_PATH": ruta_db, "DEBUG": False})


def test_en_produccion_arranca_con_secret_key_larga(ruta_db):
    app = create_app({"SECRET_KEY": CLAVE_BUENA, "DATABASE_PATH": ruta_db, "ADMIN_PASSWORD_HASH": HASH})
    assert not app.debug and not app.testing


def test_en_desarrollo_vale_la_clave_de_desarrollo(ruta_db):
    create_app({"SECRET_KEY": SECRET_KEY_DESARROLLO, "DATABASE_PATH": ruta_db, "DEBUG": True})


def test_avisa_si_el_hash_ha_perdido_los_dolares(ruta_db, caplog):
    with caplog.at_level(logging.ERROR):
        create_app(
            {"SECRET_KEY": CLAVE_BUENA, "DATABASE_PATH": ruta_db, "ADMIN_PASSWORD_HASH": "scrypt:32768:8:1"}
        )
    assert "ADMIN_PASSWORD_HASH" in caplog.text


# --- Cabeceras y cookies --------------------------------------------------------


def test_cabeceras_de_seguridad(anonimo):
    cabeceras = anonimo.get("/admin/login").headers
    assert "frame-ancestors 'none'" in cabeceras["Content-Security-Policy"]
    assert cabeceras["X-Content-Type-Options"] == "nosniff"
    assert cabeceras["X-Frame-Options"] == "DENY"
    assert cabeceras["Referrer-Policy"] == "same-origin"
    assert cabeceras["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in cabeceras  # petición http


def test_el_portal_conserva_su_referrer_policy(anonimo, crono):
    cabeceras = anonimo.get("/c/token-inicial").headers
    assert cabeceras["Referrer-Policy"] == "no-referrer"
    assert "Content-Security-Policy" in cabeceras


def test_hsts_con_https(anonimo):
    respuesta = anonimo.get("/admin/login", base_url="https://localhost")
    assert respuesta.headers["Strict-Transport-Security"].startswith("max-age=")


def test_cookie_de_sesion_httponly_y_samesite(anonimo):
    cookie = anonimo.get("/admin/login").headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert "Secure" not in cookie  # la fixture usa http


def test_cookie_segura_con_https(ruta_db):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": CLAVE_BUENA,
            "DATABASE_PATH": ruta_db,
            "ADMIN_PASSWORD_HASH": HASH,
            "SESSION_COOKIE_SECURE": True,
            "SESSION_COOKIE_NAME": "__Host-sesion",
        }
    )
    cookie = app.test_client().get("/admin/login", base_url="https://localhost").headers["Set-Cookie"]
    assert cookie.startswith("__Host-sesion=")
    assert "Secure" in cookie and "Path=/" in cookie and "Domain" not in cookie


def test_proxy_de_confianza_da_la_ip_real(ruta_db):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": CLAVE_BUENA,
            "DATABASE_PATH": ruta_db,
            "ADMIN_PASSWORD_HASH": HASH,
            "TRUSTED_PROXIES": 1,
        }
    )
    cliente = Cliente(app)
    proxy = {
        "environ_base": {"REMOTE_ADDR": "10.0.0.1"},
        "headers": {"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"},
    }
    assert "Strict-Transport-Security" in cliente.get("/admin/login", **proxy).headers
    # Los intentos se cuentan con la IP del cliente, no con la del proxy.
    cliente.post("/admin/login", {"contrasena": "mala"}, **proxy)
    with conectar(ruta_db) as db:
        assert [f[0] for f in db.execute("SELECT ip FROM intentos_login")] == ["203.0.113.7"]


def test_sin_proxy_se_ignora_x_forwarded(anonimo):
    respuesta = anonimo.get("/admin/login", headers={"X-Forwarded-Proto": "https"})
    assert "Strict-Transport-Security" not in respuesta.headers


# --- Límite de intentos de login ----------------------------------------------------


def _fallar(cliente, veces, ip="192.0.2.1"):
    return [
        cliente.post("/admin/login", {"contrasena": "mala"}, environ_base={"REMOTE_ADDR": ip}).status_code
        for _ in range(veces)
    ]


def test_bloquea_tras_cinco_fallos(anonimo):
    assert _fallar(anonimo, limite_login.MAX_INTENTOS) == [401] * limite_login.MAX_INTENTOS
    respuesta = anonimo.post(
        "/admin/login", {"contrasena": CONTRASENA}, environ_base={"REMOTE_ADDR": "192.0.2.1"}
    )
    assert respuesta.status_code == 429
    assert int(respuesta.headers["Retry-After"]) > 0
    assert "Demasiados intentos" in respuesta.text
    assert anonimo.get("/admin/").status_code == 302  # ni con la contraseña buena


def test_el_bloqueo_es_por_ip(anonimo):
    _fallar(anonimo, limite_login.MAX_INTENTOS, ip="192.0.2.1")
    respuesta = anonimo.post(
        "/admin/login", {"contrasena": CONTRASENA}, environ_base={"REMOTE_ADDR": "192.0.2.2"}
    )
    assert respuesta.status_code == 302


def test_login_correcto_pone_el_contador_a_cero(anonimo):
    _fallar(anonimo, limite_login.MAX_INTENTOS - 1)
    anonimo.post("/admin/login", {"contrasena": CONTRASENA}, environ_base={"REMOTE_ADDR": "192.0.2.1"})
    anonimo.post("/admin/logout")
    assert _fallar(anonimo, limite_login.MAX_INTENTOS - 1) == [401] * (limite_login.MAX_INTENTOS - 1)


def test_ventana_deslizante(db):
    ip, t0 = "192.0.2.9", 1_000_000.0
    for i in range(limite_login.MAX_INTENTOS):
        assert limite_login.reservar_intento(db, ip, t0 + i) == 0
    espera = limite_login.reservar_intento(db, ip, t0 + 10)
    assert espera == limite_login.VENTANA - 10
    # Bloqueada, no anota: al salir el primero de la ventana vuelve a tener un intento.
    assert limite_login.reservar_intento(db, ip, t0 + limite_login.VENTANA + 0.5) == 0
    assert limite_login.reservar_intento(db, ip, t0 + limite_login.VENTANA + 0.6) > 0


def test_purga_intentos_viejos(db):
    limite_login.reservar_intento(db, "192.0.2.1", 0.0)
    limite_login.reservar_intento(db, "192.0.2.2", limite_login.VENTANA + 1)
    assert db.execute("SELECT COUNT(*) FROM intentos_login").fetchone()[0] == 1


@pytest.mark.parametrize(
    ("ip", "clave"),
    [
        ("192.0.2.1", "192.0.2.1"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:bbbb::9", "2001:db8:1:2::/64"),
        ("::ffff:192.0.2.1", "192.0.2.1"),
        (None, "desconocida"),
        ("basura", "desconocida"),
    ],
)
def test_clave_de_ip(ip, clave):
    assert limite_login.clave(ip) == clave


# --- Tokens -------------------------------------------------------------------------


def test_tokens_aleatorios_y_largos():
    tokens = {nuevo_token() for _ in range(200)}
    assert len(tokens) == 200
    assert all(len(t) >= 43 for t in tokens)  # 32 bytes en base64url


def test_formulario_grande_no_da_413(admin):
    """La matriz manda un campo por crono y turno: más de los 1000 que deja Flask por defecto."""
    datos = {f"x{i}": "1" for i in range(3000)}
    assert admin.post("/admin/municipios/nuevo", datos).status_code != 413
