import pytest

from app.validacion import codificar_fila, validar_matriz
from tests.test_portal import en, nueva_competicion, respuestas


@pytest.fixture
def competicion(db, sede):
    return nueva_competicion(db, sede, "Trofeo")


def alta(db, nombre, lat, lon, activo=1):
    """Crono en un municipio nuevo, con el token igual al nombre."""
    municipio = db.execute(
        "INSERT INTO municipios (nombre, lat, lon) VALUES (?, ?, ?)", (f"Pueblo de {nombre}", lat, lon)
    ).lastrowid
    return db.execute(
        "INSERT INTO cronos (nombre, email, municipio_id, activo, token) VALUES (?, ?, ?, ?, ?)",
        (nombre, f"{nombre.lower()}@example.com", municipio, activo, nombre),
    ).lastrowid


def formulario(competicion, filas, **cambios):
    """Lo que envía el navegador: `filas` es {crono: [valor por turno]} con 1, 0 o None."""
    id_, turnos = competicion
    ids = [turnos[k] for k in sorted(turnos, key=lambda k: (k[0], k[1]))]
    datos = {"turnos": ",".join(map(str, ids))}
    for crono, valores in filas.items():
        datos[f"orig_{crono}"] = codificar_fila(valores)
        for turno, valor in zip(ids, valores):
            datos[f"d_{crono}_{turno}"] = codificar_fila([valor])
    return {**datos, **cambios}, ids


def url(competicion):
    return f"/admin/competiciones/{competicion[0]}/disponibilidad"


def test_exige_sesion_de_administrador(anonimo, competicion):
    respuesta = anonimo.get(url(competicion))
    assert respuesta.status_code == 302
    assert "/admin/login" in respuesta.headers["Location"]
    assert anonimo.post(url(competicion), {}).status_code == 302


def test_competicion_inexistente(admin):
    assert admin.get("/admin/competiciones/999/disponibilidad").status_code == 404
    assert admin.post("/admin/competiciones/999/disponibilidad", {}).status_code == 404


def test_la_lista_enlaza_con_la_matriz(admin, competicion):
    assert url(competicion) in admin.get("/admin/competiciones/").text


def test_muestra_cronos_ordenados_por_distancia_con_km(admin, db, sede, competicion):
    # La sede está en (37.39, -5.98).
    lejos = alta(db, "Zoe", 36.5, -6.3)
    cerca = alta(db, "Mario", 37.4, -5.99)
    medio = alta(db, "Berta", 37.0, -5.8)
    html = admin.get(url(competicion)).text
    posiciones = [html.index(f'name="orig_{c}"') for c in (cerca, medio, lejos)]
    assert posiciones == sorted(posiciones)
    for km in ("1,4 km", "46,2 km", "103,0 km"):
        assert km in html
    assert "Pueblo de Zoe" in html


def test_empate_de_distancia_por_nombre(admin, db, competicion):
    b = alta(db, "Berta", 37.0, -5.8)
    a = alta(db, "Álvaro", 37.0, -5.8)
    html = admin.get(url(competicion)).text
    assert html.index(f'name="orig_{a}"') < html.index(f'name="orig_{b}"')


def test_preselecciona_la_respuesta_guardada(admin, db, crono, competicion):
    _, turnos = competicion
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 1)", (crono, turnos[3, "manana"]))
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 0)", (crono, turnos[3, "tarde"]))
    html = admin.get(url(competicion)).text
    assert f'name="orig_{crono}" value="10"' in html
    assert f'name="d_{crono}_{turnos[3, "manana"]}"' in html


def test_las_respuestas_de_otra_competicion_no_aparecen(admin, db, sede, crono, competicion):
    _, ajenos = nueva_competicion(db, sede, "Otra", dias=(9,))
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 1)", (crono, ajenos[9, "manana"]))
    html = admin.get(url(competicion)).text
    assert f'name="orig_{crono}" value="--"' in html


def test_cuenta_los_si_de_los_activos_frente_a_las_calles(admin, db, sede, crono, competicion):
    _, turnos = competicion
    inactivo = alta(db, "Inés", 37.0, -5.9, activo=0)
    for c in (crono, inactivo):
        db.execute("INSERT INTO disponibilidad VALUES (?, ?, 1)", (c, turnos[3, "manana"]))
    html = admin.get(url(competicion)).text
    assert "1 / 8" in html  # solo cuenta el activo; la sede tiene 8 calles
    assert "faltan 7" in html
    assert "(inactivo)" in html


def test_sin_cronos(admin, competicion):
    assert "Todavía no hay cronometradores" in admin.get(url(competicion)).text


def test_guardar_aplica_si_no_y_sin_respuesta(admin, db, crono, competicion):
    datos, (manana, tarde) = formulario(competicion, {crono: [None, 1]})
    datos[f"d_{crono}_{manana}"] = "1"
    datos[f"d_{crono}_{tarde}"] = "0"
    respuesta = admin.post(url(competicion), datos, follow_redirects=True)
    assert "Disponibilidad guardada: 2 cambios" in respuesta.text
    assert respuestas(db, crono) == {manana: 1, tarde: 0}

    datos, _ = formulario(competicion, {crono: [1, 0]})
    datos[f"d_{crono}_{manana}"] = "-"
    admin.post(url(competicion), datos)
    assert respuestas(db, crono) == {tarde: 0}  # «—» borra la fila: vuelve a no haber respondido


def test_sin_cambios(admin, db, crono, competicion):
    datos, _ = formulario(competicion, {crono: [None, None]})
    respuesta = admin.post(url(competicion), datos, follow_redirects=True)
    assert "No había cambios" in respuesta.text
    assert respuestas(db, crono) == {}


def test_solo_se_escriben_las_celdas_que_el_admin_ha_cambiado(admin, db, crono, competicion):
    # Al abrir la matriz el crono no había respondido; mientras tanto responde «Sí» en el portal.
    datos, (manana, tarde) = formulario(competicion, {crono: [None, None]})
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 1)", (crono, manana))
    datos[f"d_{crono}_{tarde}"] = "0"  # el admin solo toca la tarde
    admin.post(url(competicion), datos)
    assert respuestas(db, crono) == {manana: 1, tarde: 0}


def test_cronos_creados_despues_de_abrir_la_matriz_no_se_tocan(admin, db, crono, competicion):
    datos, _ = formulario(competicion, {crono: [None, None]})
    nuevo = alta(db, "Nuevo", 37.0, -5.9)
    assert admin.post(url(competicion), datos).status_code == 302
    assert respuestas(db, nuevo) == {}


def test_turnos_cambiados_rechazan_todo(admin, db, crono, competicion):
    datos, (manana, tarde) = formulario(competicion, {crono: [None, None]})
    datos[f"d_{crono}_{manana}"] = "1"
    db.execute("DELETE FROM turnos WHERE id = ?", (tarde,))
    respuesta = admin.post(url(competicion), datos, follow_redirects=True)
    assert "Los turnos han cambiado" in respuesta.text
    assert respuestas(db, crono) == {}


@pytest.mark.parametrize("valor", ["2", "si", ""])
def test_valor_de_celda_invalido(admin, db, crono, competicion, valor):
    datos, (manana, _) = formulario(competicion, {crono: [None, None]})
    datos[f"d_{crono}_{manana}"] = valor
    respuesta = admin.post(url(competicion), datos, follow_redirects=True)
    assert "El formulario no es válido" in respuesta.text
    assert respuestas(db, crono) == {}


@pytest.mark.parametrize("original", ["", "1", "1-0", "x-"])
def test_original_invalido(admin, db, crono, competicion, original):
    datos, (manana, _) = formulario(competicion, {crono: [None, None]})
    datos[f"orig_{crono}"] = original
    datos[f"d_{crono}_{manana}"] = "1"
    respuesta = admin.post(url(competicion), datos, follow_redirects=True)
    assert "El formulario no es válido" in respuesta.text
    assert respuestas(db, crono) == {}


def test_exige_csrf(admin, db, crono, competicion):
    datos, _ = formulario(competicion, {crono: [None, None]})
    assert admin.http.post(url(competicion), data=datos).status_code == 400


def test_validar_matriz_ignora_cronos_ausentes():
    cambios, errores = validar_matriz({"turnos": "5,6"}, [1, 2], [5, 6])
    assert (cambios, errores) == ([], {})


def test_aviso_en_singular(admin, crono, competicion):
    datos, (manana, _) = formulario(competicion, {crono: [None, None]})
    datos[f"d_{crono}_{manana}"] = "1"
    assert "guardada: 1 cambio." in admin.post(url(competicion), datos, follow_redirects=True).text
