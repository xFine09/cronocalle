import pytest

from app.resumen import resumir
from tests.test_cuadrante import asignar, disponible
from tests.test_matriz import alta
from tests.test_portal import nueva_competicion

# La sede del fixture está en (37.39, -5.98) y tiene 8 calles.


@pytest.fixture
def competicion(db, sede):
    """Un día con mañana y tarde. Devuelve (id, [turno mañana, turno tarde])."""
    id_, turnos = nueva_competicion(db, sede, "Trofeo")
    return id_, [turnos[3, "manana"], turnos[3, "tarde"]]


@pytest.fixture
def escenario(db, competicion):
    """
    Mario:  Sí/Sí, calle 1 en ambos.     Berta: Sí/No, calle 2 por la tarde (dijo que no).
    Carla:  —/Sí, calle 3 por la mañana.  Zoe: inactiva, Sí/Sí, calle 4 por la mañana.
    Hugo:   inactivo, sin calle.          Iker: activo, sin responder nada.
    """
    _, (manana, tarde) = competicion
    c = {
        "mario": alta(db, "Mario", 37.40, -5.99),
        "berta": alta(db, "Berta", 37.20, -5.90),
        "carla": alta(db, "Carla", 37.00, -5.80),
        "zoe": alta(db, "Zoe", 36.50, -6.30, activo=0),
        "hugo": alta(db, "Hugo", 36.60, -6.20, activo=0),
        "iker": alta(db, "Iker", 37.10, -5.85),
    }
    db.execute("UPDATE cronos SET telefono = '600 111 222' WHERE id = ?", (c["mario"],))
    for crono, valores in [("mario", (1, 1)), ("berta", (1, 0)), ("carla", (None, 1)),
                           ("zoe", (1, 1)), ("hugo", (1, 1))]:
        for turno, valor in zip((manana, tarde), valores):
            if valor is not None:
                disponible(db, c[crono], turno, valor)
    asignar(db, manana, 1, c["mario"], bloqueada=1)
    asignar(db, tarde, 1, c["mario"])
    asignar(db, tarde, 2, c["berta"])
    asignar(db, manana, 3, c["carla"])
    asignar(db, manana, 4, c["zoe"])
    return c


# --- resumir (sin Flask) ---------------------------------------------------


def test_cifras_por_turno(db, competicion, escenario):
    id_, (manana, tarde) = competicion
    r = resumir(db, id_)
    m, t = r.turnos
    assert (m.id, t.id) == (manana, tarde)
    # Solo activos: Mario, Berta, Carla, Iker.
    assert (m.si, m.no, m.sin_responder) == (2, 0, 2)
    assert (t.si, t.no, t.sin_responder) == (2, 1, 1)
    assert (m.vacias, m.bloqueadas) == (5, 1)
    assert (t.vacias, t.bloqueadas) == (6, 0)
    assert r.total_calles == 16 and r.vacias == 11


def test_asignados_por_nombre_con_su_calle_por_turno(db, competicion, escenario):
    id_, (manana, tarde) = competicion
    asignados = resumir(db, id_).asignados
    assert [c.nombre for c in asignados] == ["Berta", "Carla", "Mario", "Zoe"]
    mario = asignados[2]
    assert mario.calles == {manana: 1, tarde: 1}
    assert mario.telefono == "600 111 222"
    assert not asignados[3].activo


def test_inactivos_sin_calle_no_aparecen(db, competicion, escenario):
    assert escenario["hugo"] not in resumir(db, competicion[0]).cronos


def test_dudosas(db, competicion, escenario):
    dudosas = resumir(db, competicion[0]).dudosas
    assert [(d.crono.nombre, d.calle, d.motivo) for d in dudosas] == [
        ("Carla", 3, "Sin responder"),
        ("Zoe", 4, "Está inactivo"),
        ("Berta", 2, "Dijo que no"),
    ]


def test_pendientes_solo_activos_de_mas_cerca_a_mas_lejos(db, competicion, escenario):
    pendientes = resumir(db, competicion[0]).pendientes
    assert [(c.nombre, n) for c, n in pendientes] == [("Iker", 2), ("Carla", 1)]


def test_competicion_vacia(db, competicion):
    r = resumir(db, competicion[0])
    assert r.vacias == r.total_calles == 16
    assert r.asignados == [] and r.dudosas == [] and r.pendientes == []


def test_competicion_inexistente(db):
    with pytest.raises(LookupError):
        resumir(db, 999)


# --- rutas ----------------------------------------------------------------


def url(competicion, sufijo=""):
    return f"/admin/competiciones/{competicion[0]}{sufijo}"


@pytest.mark.parametrize("sufijo", ["", "/imprimir"])
def test_exige_sesion_de_administrador(anonimo, competicion, sufijo):
    assert "/admin/login" in anonimo.get(url(competicion, sufijo)).headers["Location"]


@pytest.mark.parametrize("ruta", ["/admin/competiciones/999", "/admin/competiciones/999/imprimir",
                                  "/admin/competiciones/99999999999999999999"])
def test_inexistente(admin, ruta):
    assert admin.get(ruta).status_code == 404


def test_enlaces(admin, competicion):
    assert f'href="{url(competicion)}"' in admin.get("/admin/competiciones/").text
    for pagina in ("/cuadrante", "/disponibilidad"):
        assert f'href="{url(competicion)}"' in admin.get(url(competicion, pagina)).text
    assert url(competicion, "/imprimir") in admin.get(url(competicion)).text


def test_pagina_de_resumen(admin, competicion, escenario):
    html = admin.get(url(competicion)).text
    assert "<strong>5 de 16</strong> calles cubiertas: faltan 11" in html
    assert "Asignaciones a revisar" in html and "Dijo que no" in html
    assert "Cronometradores asignados (4)" in html
    assert "Sin responder (2)" in html and "iker@example.com" in html


def test_resumen_todo_cubierto_y_respondido(admin, db, sede):
    db.execute("UPDATE sedes SET calles = 1 WHERE id = ?", (sede,))
    id_, turnos = nueva_competicion(db, sede, "Corta", momentos=("manana",))
    mario = alta(db, "Mario", 37.40, -5.99)
    disponible(db, mario, turnos[3, "manana"])
    asignar(db, turnos[3, "manana"], 1, mario)
    html = admin.get(f"/admin/competiciones/{id_}").text
    assert "Todas las calles cubiertas" in html
    assert "Todos los cronos activos han respondido" in html
    assert "Asignaciones a revisar" not in html


def test_imprimible(admin, db, competicion, escenario):
    html = admin.get(url(competicion, "/imprimir")).text
    assert "Borrador: sin publicar" in html
    assert html.count("— vacía —") == 11
    assert "600 111 222" in html
    assert "<td>Mario</td>" in html and "<th scope=\"row\">Zoe</th>" in html
    db.execute("UPDATE competiciones SET publicada = 1 WHERE id = ?", (competicion[0],))
    assert "Borrador" not in admin.get(url(competicion, "/imprimir")).text
