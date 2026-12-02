"""Rutas de la importación del Google Form (el módulo se prueba en test_importacion.py)."""

import io
import re

import pytest

from tests.test_importacion import base, csv_de  # noqa: F401  (fixture)

FORM = csv_de(
    "1/12 10:00,ana@x.es,Ana,Cádiz,Sí,No,Mañana",
    "1/12 10:05,nuevo@x.es,Pedro Sanz,Rota,No,Sí,\"Mañana, Tarde\"",
    "1/12 10:10,lejos@x.es,Lejos,Sevilla,Sí,Sí,",
)


def url(base, sufijo=""):
    return f"/admin/competiciones/{base['comp']}/importar{sufijo}"


def subir(cliente, base, contenido=FORM):
    return cliente.post(url(base), {"fichero": (io.BytesIO(contenido), "respuestas.csv")})


@pytest.fixture
def fichero(admin, base):
    respuesta = subir(admin, base)
    assert respuesta.status_code == 302
    return re.search(r"/importar/([0-9a-f]{32})$", respuesta.headers["Location"]).group(1)


def campos(base, **cambios):
    """El mapeo que autodetecta el Form de prueba, tal como lo envía el navegador."""
    t1, t2, t3 = base["turnos"]
    datos = {"turnos": f"{t1},{t2},{t3}", "email": "1", "nombre": "2", "municipio": "3",
             f"col_{t1}": "4", f"texto_{t1}": "Sí", f"col_{t2}": "5", f"texto_{t2}": "Sí",
             f"col_{t3}": "6", f"texto_{t3}": "Mañana"}
    datos.update(cambios)
    return datos


def disponibilidad(db):
    return db.execute("SELECT count(*) FROM disponibilidad").fetchone()[0]


def test_exige_sesion_de_administrador(anonimo, base):
    for sufijo in ("", "/" + "a" * 32):
        assert "/admin/login" in anonimo.get(url(base, sufijo)).headers["Location"]
    assert anonimo.post(url(base, "/" + "a" * 32 + "/confirmar"), {}).status_code == 302


def test_competicion_inexistente(admin):
    assert admin.get("/admin/competiciones/999/importar").status_code == 404
    assert admin.get("/admin/competiciones/999/importar/" + "a" * 32).status_code == 404


def test_enlaces(admin, base):
    comp = base["comp"]
    assert url(base) in admin.get(f"/admin/competiciones/{comp}").text
    assert url(base) in admin.get(f"/admin/competiciones/{comp}/disponibilidad").text


def test_subir_sin_fichero(admin, base):
    respuesta = admin.post(url(base), {})
    assert "Elige el fichero CSV" in respuesta.text


def test_subir_fichero_que_no_es_utf8(admin, base, app):
    respuesta = subir(admin, base, "Email;Cádiz\n".encode("latin-1"))
    assert respuesta.status_code == 200
    assert "no está en UTF-8" in respuesta.text
    assert not list(app.config["UPLOAD_DIR"].glob("*.csv"))  # glob de un directorio inexistente: []


def test_subir_guarda_el_fichero(app, fichero):
    assert (app.config["UPLOAD_DIR"] / f"{fichero}.csv").read_bytes() == FORM


@pytest.mark.parametrize("nombre", ["a" * 32, "no-vale"])
def test_fichero_inexistente_vuelve_a_subir(admin, base, nombre):
    respuesta = admin.get(url(base, f"/{nombre}"), follow_redirects=True)
    assert "Súbelo de nuevo" in respuesta.text
    assert 'type="file"' in respuesta.text


def test_mapeo_autodetectado(admin, base, fichero):
    html = admin.get(url(base, f"/{fichero}")).text
    assert "3 respuestas y 7 columnas" in html
    assert '<option value="1" selected>B · Dirección de correo electrónico</option>' in html
    assert '<option value="3" selected>D · Municipio de residencia</option>' in html
    assert f'name="texto_{base["turnos"][2]}" value="Mañana"' in html


def test_mapeo_con_errores_se_vuelve_a_mostrar(admin, base, fichero):
    respuesta = admin.post(url(base, f"/{fichero}"), campos(base, email=""))
    assert "Elige una columna." in respuesta.text
    assert "Ver vista previa" in respuesta.text


def test_vista_previa_no_escribe(admin, db, base, fichero):
    html = admin.post(url(base, f"/{fichero}"), campos(base)).text
    assert "Todavía no se ha guardado nada" in html
    assert "Pedro Sanz" in html and "nuevo@x.es" in html
    assert "Municipio «Sevilla» no encontrado." in html
    assert "Confirmar importación" in html
    assert disponibilidad(db) == 0
    assert db.execute("SELECT count(*) FROM cronos").fetchone()[0] == 2


def test_cambiar_columnas_desde_la_vista_previa(admin, base, fichero):
    t1 = base["turnos"][0]
    html = admin.post(url(base, f"/{fichero}"), campos(base, editar="1", **{f"texto_{t1}": "Vale"})).text
    assert "Ver vista previa" in html
    assert f'name="texto_{t1}" value="Vale"' in html


def test_sin_respuestas_validas_no_se_puede_confirmar(admin, base):
    respuesta = subir(admin, base, csv_de("x,lejos@x.es,Lejos,Sevilla,Sí,Sí,"))
    fichero = respuesta.headers["Location"].rsplit("/", 1)[1]
    html = admin.post(url(base, f"/{fichero}"), campos(base)).text
    assert "No hay ninguna respuesta que importar" in html
    assert "Confirmar importación" not in html


def test_confirmar_importa_y_borra_el_fichero(admin, app, db, base, fichero):
    respuesta = admin.post(url(base, f"/{fichero}/confirmar"), campos(base), follow_redirects=True)
    assert "Importación hecha: 2 respuestas importadas, 1 alta de cronometrador, 6 celdas cambiadas." in respuesta.text
    assert "1 fila no se ha importado por errores." in respuesta.text
    assert "Disponibilidad:" in respuesta.text  # la matriz
    assert disponibilidad(db) == 6
    assert db.execute("SELECT nombre FROM cronos WHERE email = 'nuevo@x.es'").fetchone()[0] == "Pedro Sanz"
    assert not (app.config["UPLOAD_DIR"] / f"{fichero}.csv").exists()

    # Repetir la confirmación (p. ej., con «atrás» en el navegador) no vuelve a importar.
    otra = admin.post(url(base, f"/{fichero}/confirmar"), campos(base), follow_redirects=True)
    assert "Súbelo de nuevo" in otra.text


def test_confirmar_con_turnos_cambiados_no_escribe(admin, db, base, fichero):
    db.execute("DELETE FROM turnos WHERE id = ?", (base["turnos"][1],))
    respuesta = admin.post(url(base, f"/{fichero}/confirmar"), campos(base), follow_redirects=True)
    assert "Los turnos de la competición han cambiado" in respuesta.text
    assert disponibilidad(db) == 0


def test_mapeo_con_turnos_cambiados_vuelve_a_autodetectar(admin, db, base, fichero):
    db.execute("DELETE FROM turnos WHERE id = ?", (base["turnos"][1],))
    respuesta = admin.post(url(base, f"/{fichero}"), campos(base))
    assert "Los turnos de la competición han cambiado" in respuesta.text
    assert "Ver vista previa" in respuesta.text
