import io
import re

import pytest

from app import carga_municipios as carga
from app.importacion import ErrorCSV, leer


@pytest.fixture
def existentes(db):
    for nombre, lat, lon in [("Cádiz", 36.5298, -6.2926), ("Rota", 36.6167, -6.35)]:
        db.execute("INSERT INTO municipios (nombre, lat, lon) VALUES (?, ?, ?)", (nombre, lat, lon))


def municipios(db):
    return {n: (lat, lon) for n, lat, lon in db.execute("SELECT nombre, lat, lon FROM municipios")}


CSV = (
    "nombre,lat,lon\n"
    "Jerez de la Frontera,36.6866,-6.1372\n"   # nuevo
    "cadiz,36.5298,-6.2926\n"                  # igual (sin mirar mayúsculas ni tildes)
    "ROTA,36.62,-6.36\n"                       # otras coordenadas
    ",36.1,-5.1\n"                             # sin nombre
    "Tarifa,abc,-5.6\n"                        # latitud no numérica
    "Barbate,36.19,-190\n"                     # longitud fuera de rango
    "Jérez de la Frontera,36.7,-6.1\n"         # repetido en el fichero
).encode()


# --- módulo -------------------------------------------------------------------


@pytest.mark.parametrize("cabecera, esperado", [
    ("nombre,lat,lon", {"nombre": 0, "lat": 1, "lon": 2}),
    ("Latitud;Longitud;Municipio", {"nombre": 2, "lat": 0, "lon": 1}),
])
def test_columnas(cabecera, esperado):
    assert carga.columnas(leer(f"{cabecera}\nx,1,2\n".encode())) == esperado


def test_falta_una_columna():
    with pytest.raises(ErrorCSV, match="falta «lon»"):
        carga.columnas(leer(b"nombre,lat\nCadiz,36\n"))


def test_analizar(db, existentes):
    c = carga.analizar(db, leer(CSV))
    assert [(m.fila, m.nombre, m.lat, m.lon) for m in c.nuevos] == [(2, "Jerez de la Frontera", 36.6866, -6.1372)]
    assert [(m.nombre, m.antes, m.despues) for m in c.cambios] == [("Rota", (36.6167, -6.35), (36.62, -6.36))]
    assert c.iguales == 1
    assert [(e.fila, e.nombre) for e in c.errores] == [(5, ""), (6, "Tarifa"), (7, "Barbate"), (8, "Jérez de la Frontera")]
    assert "nombre es obligatorio" in c.errores[0].mensaje
    assert "latitud" in c.errores[1].mensaje
    assert "longitud" in c.errores[2].mensaje
    assert "ya está en la fila 2" in c.errores[3].mensaje
    assert municipios(db) == {"Cádiz": (36.5298, -6.2926), "Rota": (36.6167, -6.35)}  # no escribe


def test_punto_y_coma_con_coma_decimal(db):
    c = carga.analizar(db, leer("nombre;lat;lon\nChipiona;36,7364;-6,4369\n".encode()))
    assert [(m.lat, m.lon) for m in c.nuevos] == [(36.7364, -6.4369)]


@pytest.mark.parametrize("actualizar, rota", [(False, (36.6167, -6.35)), (True, (36.62, -6.36))])
def test_aplicar(db, existentes, actualizar, rota):
    resultado = carga.aplicar(db, carga.analizar(db, leer(CSV)), actualizar)
    assert resultado == (1, 1 if actualizar else 0)
    assert municipios(db) == {
        "Cádiz": (36.5298, -6.2926), "Rota": rota, "Jerez de la Frontera": (36.6866, -6.1372),
    }


def test_cargar_dos_veces_no_duplica(db, existentes):
    for _ in range(2):
        carga.aplicar(db, carga.analizar(db, leer(CSV)), True)
    assert len(municipios(db)) == 3
    c = carga.analizar(db, leer(CSV))
    assert c.nuevos == () and c.cambios == () and c.iguales == 3


def test_el_seed_entero_carga_sin_errores(db):
    from init_db import MUNICIPIOS

    c = carga.analizar(db, leer(MUNICIPIOS.read_bytes()))
    assert len(c.nuevos) == 45 and c.errores == ()


# --- rutas --------------------------------------------------------------------


def subir(cliente, contenido=CSV):
    return cliente.post("/admin/municipios/cargar", {"fichero": (io.BytesIO(contenido), "municipios.csv")})


def test_exige_sesion_de_administrador(anonimo):
    assert "/admin/login" in anonimo.get("/admin/municipios/cargar").headers["Location"]
    assert "/admin/login" in anonimo.get("/admin/municipios/cargar/" + "a" * 32).headers["Location"]


def test_la_lista_enlaza_con_la_carga(admin):
    assert "/admin/municipios/cargar" in admin.get("/admin/municipios/").text


@pytest.mark.parametrize("contenido, mensaje", [
    (b"", "Elige el fichero CSV"),
    (b"nombre,lat\nCadiz,36\n", "falta «lon»"),
    ("nombre,lat,lon\nCádiz,1,2\n".encode("latin-1"), "UTF-8"),
])
def test_subida_rechazada(admin, contenido, mensaje):
    respuesta = subir(admin, contenido) if contenido else admin.post("/admin/municipios/cargar", {})
    assert respuesta.status_code == 200
    assert mensaje in respuesta.text


def test_fichero_inexistente(admin):
    respuesta = admin.get("/admin/municipios/cargar/" + "a" * 32, follow_redirects=True)
    assert "Súbelo de nuevo" in respuesta.text


def test_vista_previa_y_confirmar(admin, app, db, existentes):
    respuesta = subir(admin)
    assert respuesta.status_code == 302
    destino = respuesta.headers["Location"]
    fichero = re.search(r"([0-9a-f]{32})$", destino).group(1)

    html = admin.get(destino).text
    assert "Jerez de la Frontera" in html and "36.6866" in html
    assert "36.6167, -6.35" in html and "36.62, -6.36" in html
    assert "4 filas con errores no se cargan" in html
    assert 'name="actualizar"' in html
    assert len(municipios(db)) == 2

    final = admin.post(destino, {"actualizar": "1"}, follow_redirects=True)
    assert "Municipios añadidos: 1. Coordenadas actualizadas: 1." in final.text
    assert municipios(db)["Rota"] == (36.62, -6.36)
    assert not (app.config["UPLOAD_DIR"] / f"{fichero}.csv").exists()


def test_confirmar_sin_actualizar(admin, db, existentes):
    destino = subir(admin).headers["Location"]
    final = admin.post(destino, {}, follow_redirects=True)
    assert "Municipios añadidos: 1." in final.text and "Coordenadas" not in final.text
    assert municipios(db)["Rota"] == (36.6167, -6.35)


def test_nada_que_cargar(admin, db, existentes):
    destino = subir(admin, b"nombre,lat,lon\nCadiz,36.5298,-6.2926\n").headers["Location"]
    html = admin.get(destino).text
    assert "No hay nada que cargar" in html
    assert "Confirmar carga" not in html
