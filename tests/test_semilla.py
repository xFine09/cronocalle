import csv

from app.texto import normalizar
from app.validacion import validar_municipio
from init_db import MUNICIPIOS, cargar_municipios


def filas_semilla():
    with MUNICIPIOS.open(encoding="utf-8", newline="") as fichero:
        return list(csv.DictReader(fichero))


def test_la_semilla_cubre_la_provincia_de_cadiz():
    filas = filas_semilla()
    for fila in filas:
        datos, errores = validar_municipio(fila)
        assert not errores, fila
        assert datos["nombre"] == fila["nombre"]
        assert 36.0 <= datos["lat"] <= 37.1, fila
        assert -6.5 <= datos["lon"] <= -5.1, fila
    nombres = [normalizar(f["nombre"]) for f in filas]
    assert len(nombres) == len(set(nombres))
    assert len(nombres) == 45  # todos los municipios de la provincia


def test_cargar_es_idempotente_y_no_pisa_cambios(ruta_db, db):
    total = len(filas_semilla())
    assert cargar_municipios(ruta_db) == total

    db.execute("UPDATE municipios SET lat = ? WHERE nombre = ?", (36.0, "Rota"))
    db.execute("DELETE FROM municipios WHERE nombre = ?", ("Cádiz",))
    assert cargar_municipios(ruta_db) == 1

    assert db.execute("SELECT COUNT(*) FROM municipios").fetchone()[0] == total
    fila = db.execute("SELECT lat FROM municipios WHERE nombre = ?", ("Rota",)).fetchone()
    assert fila[0] == 36.0
