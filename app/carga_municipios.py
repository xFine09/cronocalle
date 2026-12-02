"""Carga de municipios desde un CSV `nombre,lat,lon`. Sin dependencias de Flask.

Como `python init_db.py --municipios`, añade los que falten; además, si se pide,
actualiza las coordenadas de los que ya existen. Los nombres se comparan sin
mayúsculas ni tildes, igual que en el alta a mano.
"""

import sqlite3
from dataclasses import dataclass

from .importacion import ErrorCSV, Tabla
from .texto import normalizar
from .validacion import validar_municipio

COLUMNAS = {
    "nombre": ("nombre", "municipio"),
    "lat": ("lat", "latitud", "latitude"),
    "lon": ("lon", "lng", "long", "longitud", "longitude"),
}
TOLERANCIA = 1e-7  # grados: por debajo, las coordenadas se consideran iguales


@dataclass(frozen=True)
class ErrorFila:
    fila: int  # número de fila en el fichero (la cabecera es la 1)
    nombre: str
    mensaje: str


@dataclass(frozen=True)
class Nuevo:
    fila: int
    nombre: str
    lat: float
    lon: float


@dataclass(frozen=True)
class Cambio:
    fila: int
    id: int
    nombre: str
    antes: tuple[float, float]
    despues: tuple[float, float]


@dataclass(frozen=True)
class Carga:
    nuevos: tuple[Nuevo, ...]
    cambios: tuple[Cambio, ...]  # existentes con otras coordenadas
    iguales: int  # existentes sin cambios
    errores: tuple[ErrorFila, ...]


def columnas(tabla: Tabla) -> dict[str, int]:
    """Posición de nombre, lat y lon en la cabecera. Lanza ErrorCSV si falta alguna."""
    cabeceras = [normalizar(c) for c in tabla.cabeceras]
    posiciones = {}
    for campo, nombres in COLUMNAS.items():
        encontrada = next((i for i, c in enumerate(cabeceras) if c in nombres), None)
        if encontrada is None:
            raise ErrorCSV(
                "La primera fila tiene que tener las columnas nombre, lat y lon "
                f"(falta «{campo}»)."
            )
        posiciones[campo] = encontrada
    return posiciones


def analizar(db: sqlite3.Connection, tabla: Tabla) -> Carga:
    """Qué haría la carga con lo que hay ahora en la base. No escribe."""
    pos = columnas(tabla)
    existentes = {
        normalizar(nombre): (id_, nombre, lat, lon)
        for id_, nombre, lat, lon in db.execute("SELECT id, nombre, lat, lon FROM municipios")
    }
    nuevos, cambios, errores = [], [], []
    iguales = 0
    vistos: dict[str, int] = {}
    for n, fila in enumerate(tabla.filas, start=2):
        datos, fallos = validar_municipio({campo: fila[i] for campo, i in pos.items()})
        if fallos:
            errores.append(ErrorFila(n, fila[pos["nombre"]].strip(), " ".join(fallos.values())))
            continue
        clave = normalizar(datos["nombre"])
        if clave in vistos:
            errores.append(ErrorFila(n, datos["nombre"], f"Repetido: ya está en la fila {vistos[clave]}."))
            continue
        vistos[clave] = n
        existente = existentes.get(clave)
        if existente is None:
            nuevos.append(Nuevo(n, datos["nombre"], datos["lat"], datos["lon"]))
            continue
        id_, nombre, lat, lon = existente
        if abs(lat - datos["lat"]) < TOLERANCIA and abs(lon - datos["lon"]) < TOLERANCIA:
            iguales += 1
        else:
            cambios.append(Cambio(n, id_, nombre, (lat, lon), (datos["lat"], datos["lon"])))
    return Carga(tuple(nuevos), tuple(cambios), iguales, tuple(errores))


def aplicar(db: sqlite3.Connection, carga: Carga, actualizar: bool) -> tuple[int, int]:
    """Inserta los nuevos y, si `actualizar`, corrige coordenadas. Devuelve (añadidos, actualizados)."""
    db.executemany(
        "INSERT INTO municipios (nombre, lat, lon) VALUES (?, ?, ?)",
        [(m.nombre, m.lat, m.lon) for m in carga.nuevos],
    )
    if actualizar:
        db.executemany(
            "UPDATE municipios SET lat = ?, lon = ? WHERE id = ?",
            [(*c.despues, c.id) for c in carga.cambios],
        )
    return len(carga.nuevos), len(carga.cambios) if actualizar else 0
