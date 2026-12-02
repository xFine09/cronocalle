import pytest


def formulario(municipio, **cambios):
    return {
        "nombre": "Luis Prueba",
        "email": "luis@example.com",
        "telefono": "+34 600 000 000",
        "municipio_id": str(municipio),
        "activo": "1",
        **cambios,
    }


def contar(db):
    return db.execute("SELECT COUNT(*) FROM cronos").fetchone()[0]


def token_de(db, id_):
    return db.execute("SELECT token FROM cronos WHERE id = ?", (id_,)).fetchone()[0]


def test_crear_genera_token_y_normaliza_el_email(admin, db, municipio):
    datos = formulario(municipio, email="  Luis@Example.COM ", telefono="")
    assert admin.post("/admin/cronos/nuevo", datos).status_code == 302
    fila = db.execute("SELECT * FROM cronos").fetchone()
    assert fila["email"] == "luis@example.com"
    assert fila["telefono"] is None
    assert fila["activo"] == 1
    assert len(fila["token"]) >= 40
    assert "luis@example.com" in admin.get("/admin/cronos/").text


def test_cada_crono_tiene_un_token_distinto(admin, db, municipio):
    for n in range(3):
        admin.post("/admin/cronos/nuevo", formulario(municipio, email=f"c{n}@example.com"))
    tokens = {f[0] for f in db.execute("SELECT token FROM cronos")}
    assert len(tokens) == 3


def test_editar_no_cambia_el_token(admin, db, municipio, crono):
    datos = formulario(municipio, token="elegido-por-el-cliente")
    del datos["activo"]  # casilla desmarcada
    assert admin.post(f"/admin/cronos/{crono}/editar", datos).status_code == 302
    fila = db.execute("SELECT * FROM cronos").fetchone()
    assert (fila["nombre"], fila["activo"], fila["token"]) == ("Luis Prueba", 0, "token-inicial")


def test_regenerar_token(admin, db, crono):
    url = f"/admin/cronos/{crono}/token"
    assert admin.get(url).status_code == 405
    assert token_de(db, crono) == "token-inicial"

    assert admin.post(url).status_code == 302
    nuevo = token_de(db, crono)
    assert nuevo != "token-inicial"
    assert nuevo in admin.get(f"/admin/cronos/{crono}/editar").text


def test_regenerar_token_exige_csrf(admin, db, crono):
    assert admin.http.post(f"/admin/cronos/{crono}/token").status_code == 400
    assert token_de(db, crono) == "token-inicial"


def test_regenerar_token_de_un_crono_inexistente(admin):
    assert admin.post("/admin/cronos/999/token").status_code == 404


@pytest.mark.parametrize(
    "campo, valor",
    [
        ("nombre", ""),
        ("email", ""),
        ("email", "sin-arroba"),
        ("email", "a@sinpunto"),
        ("email", "a@b..com"),
        ("email", "dos@example.com, otro@example.com"),
        ("telefono", "123"),
        ("telefono", "seiscientos"),
        ("municipio_id", ""),
        ("municipio_id", "999"),
        ("municipio_id", "1 OR 1=1"),
        ("municipio_id", "9" * 30),
    ],
)
def test_datos_no_validos(admin, db, municipio, campo, valor):
    respuesta = admin.post("/admin/cronos/nuevo", formulario(municipio, **{campo: valor}))
    assert respuesta.status_code == 200
    assert f'id="error-{campo}"' in respuesta.text
    assert contar(db) == 0


def test_email_repetido(admin, db, municipio, crono):
    datos = formulario(municipio, email="ANA@example.com")
    respuesta = admin.post("/admin/cronos/nuevo", datos)
    assert "Ya hay un cronometrador" in respuesta.text
    assert contar(db) == 1


def test_borrar_elimina_tambien_su_disponibilidad(admin, db, crono, asignacion):
    db.execute("DELETE FROM asignaciones")
    db.execute(
        "INSERT INTO disponibilidad (crono_id, turno_id, disponible) "
        "SELECT ?, id, 1 FROM turnos",
        (crono,),
    )
    assert admin.post(f"/admin/cronos/{crono}/borrar").status_code == 302
    assert contar(db) == 0
    assert db.execute("SELECT COUNT(*) FROM disponibilidad").fetchone()[0] == 0


def test_no_borra_un_crono_asignado(admin, db, crono, asignacion):
    respuesta = admin.post(f"/admin/cronos/{crono}/borrar", follow_redirects=True)
    assert "No se puede borrar" in respuesta.text
    assert contar(db) == 1
