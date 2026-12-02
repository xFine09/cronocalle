"""Login, protección de rutas y CSRF."""

import pytest
from werkzeug.security import generate_password_hash

from conftest import CONTRASENA


def rutas_admin(app):
    for regla in app.url_map.iter_rules():
        if regla.endpoint.startswith("admin.") and regla.endpoint != "admin.login":
            url = regla.rule.replace("<int:id_>", "1")
            for metodo in regla.methods & {"GET", "POST"}:
                yield metodo, url


def test_todas_las_rutas_admin_exigen_sesion(app, anonimo):
    rutas = list(rutas_admin(app))
    assert len(rutas) > 15
    for metodo, url in rutas:
        enviar = anonimo.get if metodo == "GET" else anonimo.post
        respuesta = enviar(url)
        assert respuesta.status_code == 302, (metodo, url)
        assert respuesta.location == "/admin/login", (metodo, url)


def test_login_correcto_da_acceso(admin):
    assert admin.get("/admin/").status_code == 200


def test_login_incorrecto(anonimo):
    respuesta = anonimo.post("/admin/login", {"contrasena": "otra"})
    assert respuesta.status_code == 401
    assert "Contraseña incorrecta" in respuesta.text
    assert anonimo.get("/admin/").status_code == 302


@pytest.mark.parametrize("hash_", ["", "no-es-un-hash", "inventado$sal$resumen"])
def test_login_sin_hash_valido_no_entra(app, anonimo, hash_):
    app.config["ADMIN_PASSWORD_HASH"] = hash_
    respuesta = anonimo.post("/admin/login", {"contrasena": CONTRASENA})
    assert respuesta.status_code in (200, 401)
    assert anonimo.get("/admin/").status_code == 302


def test_cambiar_la_contrasena_cierra_las_sesiones(app, admin):
    app.config["ADMIN_PASSWORD_HASH"] = generate_password_hash("nueva")
    assert admin.get("/admin/").status_code == 302


def test_logout(admin):
    assert admin.post("/admin/logout").status_code == 302
    assert admin.get("/admin/").status_code == 302


def test_el_login_renueva_el_token_csrf(anonimo):
    anterior = anonimo.token()
    anonimo.post("/admin/login", {"contrasena": CONTRASENA})
    anonimo.get("/admin/")
    assert anonimo.token() != anterior


def test_el_formulario_incluye_el_token(anonimo):
    html = anonimo.get("/admin/login").text
    assert f'name="csrf_token" value="{anonimo.token()}"' in html


@pytest.mark.parametrize("datos", [{}, {"csrf_token": "falso"}, {"csrf_token": "ñ"}])
def test_post_sin_token_valido_se_rechaza(admin, db, datos):
    formulario = {"nombre": "Osuna", "lat": "37.2", "lon": "-5.1", **datos}
    respuesta = admin.http.post("/admin/municipios/nuevo", data=formulario)
    assert respuesta.status_code == 400
    assert db.execute("SELECT COUNT(*) FROM municipios").fetchone()[0] == 0


def test_login_sin_token_se_rechaza(app):
    respuesta = app.test_client().post("/admin/login", data={"contrasena": CONTRASENA})
    assert respuesta.status_code == 400


def test_token_csrf_por_cabecera(admin):
    cabeceras = {"X-CSRF-Token": admin.token()}
    assert admin.http.post("/admin/logout", headers=cabeceras).status_code == 302


def test_la_raiz_lleva_al_admin(anonimo):
    assert anonimo.get("/").location == "/admin/"
