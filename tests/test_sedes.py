import pytest

DATOS = {"nombre": "Centro Acuático", "lat": "37.41", "lon": "-6.00", "calles": "10"}


def contar(db):
    return db.execute("SELECT COUNT(*) FROM sedes").fetchone()[0]


def test_crear_editar_y_borrar(admin, db):
    assert admin.post("/admin/sedes/nueva", DATOS).status_code == 302
    id_ = db.execute("SELECT id FROM sedes").fetchone()[0]
    assert "Centro Acuático" in admin.get("/admin/sedes/").text

    assert admin.post(f"/admin/sedes/{id_}/editar", {**DATOS, "calles": "6"}).status_code == 302
    assert db.execute("SELECT calles FROM sedes").fetchone()[0] == 6

    assert admin.post(f"/admin/sedes/{id_}/borrar").status_code == 302
    assert contar(db) == 0


@pytest.mark.parametrize("calles", ["", "0", "-1", "2.5", "21", "ocho", "9" * 30])
def test_calles_no_validas(admin, db, calles):
    respuesta = admin.post("/admin/sedes/nueva", {**DATOS, "calles": calles})
    assert 'id="error-calles"' in respuesta.text
    assert contar(db) == 0


def test_nombre_repetido(admin, db, sede):
    respuesta = admin.post("/admin/sedes/nueva", {**DATOS, "nombre": "piscina municipal"})
    assert "Ya existe una sede" in respuesta.text
    assert contar(db) == 1


def test_no_reduce_calles_por_debajo_de_las_asignadas(admin, db, sede, asignacion):
    url = f"/admin/sedes/{sede}/editar"
    respuesta = admin.post(url, {**DATOS, "calles": "5"})
    assert "hasta la calle 6" in respuesta.text
    assert db.execute("SELECT calles FROM sedes").fetchone()[0] == 8
    assert admin.post(url, {**DATOS, "calles": "6"}).status_code == 302


def test_no_borra_una_sede_con_competiciones(admin, db, sede, asignacion):
    respuesta = admin.post(f"/admin/sedes/{sede}/borrar", follow_redirects=True)
    assert "No se puede borrar" in respuesta.text
    assert contar(db) == 1
