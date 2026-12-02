import pytest

DATOS = {"nombre": "Osuna", "lat": "37.2370", "lon": "-5.1025"}


def contar(db):
    return db.execute("SELECT COUNT(*) FROM municipios").fetchone()[0]


def test_crear_y_listar(admin, db):
    respuesta = admin.post(
        "/admin/municipios/nuevo", {"nombre": "  Osuna ", "lat": "37,2370", "lon": "-5,1025"}
    )
    assert respuesta.status_code == 302
    fila = db.execute("SELECT nombre, lat, lon FROM municipios").fetchone()
    assert tuple(fila) == ("Osuna", 37.237, -5.1025)
    assert "Osuna" in admin.get("/admin/municipios/").text


@pytest.mark.parametrize(
    "campo, valor",
    [
        ("nombre", "   "),
        ("nombre", "x" * 101),
        ("nombre", "Osu\x00na"),
        ("lat", ""),
        ("lat", "nan"),
        ("lat", "inf"),
        ("lat", "91"),
        ("lat", "3_7"),
        ("lon", "-181"),
        ("lon", "oeste"),
    ],
)
def test_datos_no_validos(admin, db, campo, valor):
    respuesta = admin.post("/admin/municipios/nuevo", {**DATOS, campo: valor})
    assert respuesta.status_code == 200
    assert f'id="error-{campo}"' in respuesta.text
    assert contar(db) == 0


def test_no_admite_duplicado_sin_tildes(admin, db, municipio):
    respuesta = admin.post("/admin/municipios/nuevo", {**DATOS, "nombre": "ECIJA"})
    assert "Ya existe un municipio" in respuesta.text
    assert contar(db) == 1


def test_editar_conservando_el_nombre(admin, db, municipio):
    url = f"/admin/municipios/{municipio}/editar"
    assert "Écija" in admin.get(url).text
    assert admin.post(url, {**DATOS, "nombre": "Écija"}).status_code == 302
    assert db.execute("SELECT lat FROM municipios").fetchone()[0] == 37.237


def test_borrar_pide_confirmacion(admin, db, municipio):
    url = f"/admin/municipios/{municipio}/borrar"
    assert admin.get(url).status_code == 200
    assert contar(db) == 1
    assert admin.post(url).status_code == 302
    assert contar(db) == 0


def test_no_borra_un_municipio_en_uso(admin, db, municipio, crono):
    respuesta = admin.post(f"/admin/municipios/{municipio}/borrar", follow_redirects=True)
    assert "No se puede borrar" in respuesta.text
    assert contar(db) == 1


@pytest.mark.parametrize("id_", [999, 10**30])
def test_id_inexistente(admin, id_):
    assert admin.get(f"/admin/municipios/{id_}/editar").status_code == 404


def test_el_nombre_se_escapa_y_no_se_ejecuta_como_sql(admin, db):
    nombre = "<script>'); DROP TABLE municipios;--"
    admin.post("/admin/municipios/nuevo", {**DATOS, "nombre": nombre})
    assert db.execute("SELECT nombre FROM municipios").fetchone()[0] == nombre
    html = admin.get("/admin/municipios/").text
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
