import pytest

from app import asignacion
from app.asignacion import codificar_turno
from tests.test_matriz import alta
from tests.test_portal import nueva_competicion

# La sede del fixture está en (37.39, -5.98) y tiene 8 calles.


@pytest.fixture
def competicion(db, sede):
    """Un día con mañana y tarde. Devuelve (id, [turno mañana, turno tarde])."""
    id_, turnos = nueva_competicion(db, sede, "Trofeo")
    return id_, [turnos[3, "manana"], turnos[3, "tarde"]]


@pytest.fixture
def cronos(db):
    """Cuatro cronos de más cerca a más lejos de la sede."""
    return [
        alta(db, "Mario", 37.40, -5.99),
        alta(db, "Berta", 37.20, -5.90),
        alta(db, "Carla", 37.00, -5.80),
        alta(db, "Zoe", 36.50, -6.30),
    ]


def disponible(db, crono, turno, valor=1):
    db.execute(
        "INSERT INTO disponibilidad (crono_id, turno_id, disponible) VALUES (?, ?, ?)",
        (crono, turno, valor),
    )


def asignar(db, turno, calle, crono, bloqueada=0):
    db.execute(
        "INSERT INTO asignaciones (turno_id, calle, crono_id, bloqueada) VALUES (?, ?, ?, ?)",
        (turno, calle, crono, bloqueada),
    )


def guardado(db, turno):
    filas = db.execute(
        "SELECT calle, crono_id, bloqueada FROM asignaciones WHERE turno_id = ?", (turno,)
    )
    return {f["calle"]: (f["crono_id"], bool(f["bloqueada"])) for f in filas}


def url(competicion):
    return f"/admin/competiciones/{competicion[0]}/cuadrante"


def formulario(db, competicion, **cambios):
    """Lo que envía el navegador con el cuadrante tal como está guardado."""
    id_, turnos = competicion
    actual = asignacion.leer_cuadrante(db, id_)
    calles = 8
    datos = {"turnos": ",".join(map(str, turnos)), "calles": str(calles)}
    for t in turnos:
        celdas = actual.get(t, {})
        datos[f"orig_{t}"] = codificar_turno(celdas, calles)
        for calle in range(1, calles + 1):
            crono, bloqueada = celdas.get(calle, ("", False))
            datos[f"a_{t}_{calle}"] = str(crono)
            if bloqueada:
                datos[f"b_{t}_{calle}"] = "1"
    for clave, valor in cambios.items():
        if valor is None:
            datos.pop(clave, None)
        else:
            datos[clave] = valor
    return datos


# --- aplicar / guardar_turnos (sin Flask) ----------------------------------


def test_aplicar_sustituye_las_no_bloqueadas_y_conserva_las_bloqueadas(db, competicion, cronos):
    id_, (manana, tarde) = competicion
    mario, berta, carla, zoe = cronos
    for c in (mario, berta):
        disponible(db, c, manana)
    asignar(db, manana, 5, zoe, bloqueada=1)
    asignar(db, manana, 1, carla)  # no bloqueada: desaparece
    asignar(db, tarde, 2, carla)  # tarde sin disponibles: se vacía

    asignacion.aplicar(db, asignacion.proponer_asignacion(db, id_))

    assert guardado(db, manana) == {1: (mario, False), 2: (berta, False), 5: (zoe, True)}
    assert guardado(db, tarde) == {}


def test_aplicar_dos_veces_da_lo_mismo(db, competicion, cronos):
    id_, (manana, _) = competicion
    for c in cronos:
        disponible(db, c, manana)
    for _ in range(2):
        asignacion.aplicar(db, asignacion.proponer_asignacion(db, id_))
    assert [c for c, _ in guardado(db, manana).values()] == cronos


def test_guardar_turnos_deja_el_turno_tal_cual_e_intercambia_sin_choques(db, competicion, cronos):
    _, (manana, tarde) = competicion
    mario, berta, *_ = cronos
    asignar(db, manana, 1, mario)
    asignar(db, manana, 2, berta, bloqueada=1)
    asignar(db, tarde, 1, mario)
    asignacion.guardar_turnos(db, {manana: {1: (berta, True), 2: (mario, False)}})
    assert guardado(db, manana) == {1: (berta, True), 2: (mario, False)}
    assert guardado(db, tarde) == {1: (mario, False)}


# --- rutas ----------------------------------------------------------------


def test_exige_sesion_de_administrador(anonimo, competicion):
    assert "/admin/login" in anonimo.get(url(competicion)).headers["Location"]
    assert anonimo.post(url(competicion), {}).status_code == 302
    assert anonimo.post(url(competicion) + "/automatica").status_code == 302


def test_competicion_inexistente(admin):
    assert admin.get("/admin/competiciones/999/cuadrante").status_code == 404
    assert admin.post("/admin/competiciones/999/cuadrante", {}).status_code == 404
    assert admin.post("/admin/competiciones/999/cuadrante/automatica").status_code == 404


def test_enlaces(admin, competicion):
    assert url(competicion) in admin.get("/admin/competiciones/").text
    assert url(competicion) in admin.get(url(competicion).replace("cuadrante", "disponibilidad")).text


def test_muestra_calles_vacias_y_avisos(admin, db, competicion, cronos):
    _, (manana, tarde) = competicion
    mario, berta, carla, zoe = cronos
    disponible(db, mario, manana)
    disponible(db, berta, manana, 0)
    asignar(db, manana, 1, mario, bloqueada=1)
    asignar(db, manana, 2, berta)
    asignar(db, manana, 3, carla)
    db.execute("UPDATE cronos SET activo = 0 WHERE id = ?", (zoe,))
    asignar(db, tarde, 1, zoe)

    html = admin.get(url(competicion)).text
    assert 'name="a_%d_8"' % tarde in html
    assert "Dijo que no" in html
    assert "Sin responder" in html
    assert "Zoe (inactivo)" in html
    assert f'name="b_{manana}_1" value="1" checked' in html
    assert "5 / 8" in html and "7 / 8" in html  # vacías por turno


def test_automatica_rellena_y_avisa_de_las_vacias(admin, db, competicion, cronos):
    _, (manana, tarde) = competicion
    mario, berta, carla, _ = cronos
    for c in (mario, berta):
        disponible(db, c, manana)
        disponible(db, c, tarde)
    disponible(db, carla, manana)

    respuesta = admin.post(url(competicion) + "/automatica", follow_redirects=True)

    assert "11 calles quedan vacías" in respuesta.text  # 5 + 6 de 16
    assert guardado(db, manana) == {1: (mario, False), 2: (berta, False), 3: (carla, False)}
    assert guardado(db, tarde) == {1: (mario, False), 2: (berta, False)}


def test_automatica_todas_cubiertas(admin, db, sede, cronos):
    db.execute("UPDATE sedes SET calles = 2 WHERE id = ?", (sede,))
    id_, turnos = nueva_competicion(db, sede, "Corta", momentos=("manana",))
    for c in cronos[:2]:
        disponible(db, c, turnos[3, "manana"])
    respuesta = admin.post(f"/admin/competiciones/{id_}/cuadrante/automatica", follow_redirects=True)
    assert "todas las calles cubiertas" in respuesta.text


def test_guardar_cambia_y_bloquea(admin, db, competicion, cronos):
    _, (manana, tarde) = competicion
    mario, berta, carla, _ = cronos
    asignar(db, manana, 1, mario)
    asignar(db, tarde, 1, mario)
    datos = formulario(
        db, competicion,
        **{f"a_{manana}_1": str(berta), f"a_{manana}_4": str(carla), f"b_{manana}_4": "1"},
    )
    respuesta = admin.post(url(competicion), datos, follow_redirects=True)
    assert "1 turno cambiado" in respuesta.text
    assert guardado(db, manana) == {1: (berta, False), 4: (carla, True)}
    assert guardado(db, tarde) == {1: (mario, False)}


def test_vaciar_y_desbloquear(admin, db, competicion, cronos):
    _, (manana, _) = competicion
    mario, berta, *_ = cronos
    asignar(db, manana, 1, mario, bloqueada=1)
    asignar(db, manana, 2, berta, bloqueada=1)
    datos = formulario(db, competicion, **{f"a_{manana}_1": "", f"b_{manana}_2": None})
    admin.post(url(competicion), datos)
    assert guardado(db, manana) == {2: (berta, False)}


def test_bloquear_una_calle_vacia_no_hace_nada(admin, db, competicion):
    _, (manana, _) = competicion
    respuesta = admin.post(url(competicion), formulario(db, competicion, **{f"b_{manana}_3": "1"}), follow_redirects=True)
    assert "No había cambios" in respuesta.text
    assert guardado(db, manana) == {}


def test_intercambiar_dos_cronos(admin, db, competicion, cronos):
    _, (manana, _) = competicion
    mario, berta, *_ = cronos
    asignar(db, manana, 1, mario)
    asignar(db, manana, 2, berta)
    datos = formulario(db, competicion, **{f"a_{manana}_1": str(berta), f"a_{manana}_2": str(mario)})
    admin.post(url(competicion), datos)
    assert guardado(db, manana) == {1: (berta, False), 2: (mario, False)}


def test_crono_repetido_en_un_turno_no_se_guarda_y_conserva_lo_escrito(admin, db, competicion, cronos):
    _, (manana, tarde) = competicion
    mario, berta, carla, _ = cronos
    asignar(db, manana, 1, mario)
    datos = formulario(
        db, competicion,
        **{f"a_{manana}_3": str(mario), f"a_{tarde}_2": str(carla)},
    )
    respuesta = admin.post(url(competicion), datos)
    assert respuesta.status_code == 200
    assert "Mario no puede estar en dos calles del mismo turno" in respuesta.text
    # Lo que el admin había puesto sigue en el formulario...
    assert f'name="a_{tarde}_2"' in respuesta.text
    assert f'<option value="{carla}" selected>' in respuesta.text
    # ...pero no se ha guardado nada, ni siquiera el turno sin errores.
    assert guardado(db, manana) == {1: (mario, False)}
    assert guardado(db, tarde) == {}


def test_el_mismo_crono_en_dos_turnos_si_vale(admin, db, competicion, cronos):
    _, (manana, tarde) = competicion
    mario = cronos[0]
    datos = formulario(db, competicion, **{f"a_{manana}_1": str(mario), f"a_{tarde}_1": str(mario)})
    admin.post(url(competicion), datos)
    assert guardado(db, manana) == guardado(db, tarde) == {1: (mario, False)}


def test_no_pisa_un_turno_cambiado_entretanto(admin, db, competicion, cronos):
    _, (manana, tarde) = competicion
    mario, berta, carla, _ = cronos
    datos = formulario(db, competicion, **{f"a_{manana}_1": str(mario)})
    asignar(db, manana, 2, berta)  # p. ej., la asignación automática en otra pestaña
    respuesta = admin.post(url(competicion), datos, follow_redirects=True)
    assert "el turno ha cambiado desde que abriste el cuadrante" in respuesta.text
    assert guardado(db, manana) == {2: (berta, False)}


def test_un_turno_cambiado_entretanto_no_impide_nada_si_no_se_toca(admin, db, competicion, cronos):
    _, (manana, tarde) = competicion
    mario, berta, *_ = cronos
    datos = formulario(db, competicion, **{f"a_{tarde}_1": str(mario)})
    asignar(db, manana, 2, berta)
    admin.post(url(competicion), datos)
    assert guardado(db, tarde) == {1: (mario, False)}
    assert guardado(db, manana) == {2: (berta, False)}


@pytest.mark.parametrize("campo", ["turnos", "calles"])
def test_rechaza_si_cambian_los_turnos_o_las_calles(admin, db, competicion, cronos, campo):
    _, (manana, _) = competicion
    datos = formulario(db, competicion, **{f"a_{manana}_1": str(cronos[0]), campo: "1"})
    respuesta = admin.post(url(competicion), datos, follow_redirects=True)
    assert "El cuadrante ha cambiado desde que lo abriste" in respuesta.text
    assert guardado(db, manana) == {}


@pytest.mark.parametrize("valor", ["abc", "999", "-1"])
def test_crono_inexistente_o_basura(admin, db, competicion, valor):
    _, (manana, _) = competicion
    respuesta = admin.post(url(competicion), formulario(db, competicion, **{f"a_{manana}_1": valor}), follow_redirects=True)
    assert "El formulario no es válido" in respuesta.text
    assert guardado(db, manana) == {}


def test_portal_muestra_la_calle_guardada_si_esta_publicada(admin, anonimo, db, competicion, cronos):
    id_, (manana, _) = competicion
    mario = cronos[0]
    admin.post(url(competicion), formulario(db, competicion, **{f"a_{manana}_6": str(mario)}))
    assert "calle 6" not in anonimo.get("/c/Mario").text
    db.execute("UPDATE competiciones SET publicada = 1 WHERE id = ?", (id_,))
    assert "calle 6" in anonimo.get("/c/Mario").text
