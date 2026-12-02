"""Importación de la disponibilidad desde el CSV de un Google Form. Sin dependencias de Flask.

Pasos: `leer` el fichero → `autodetectar` y `validar_mapeo` las columnas → `analizar`
(vista previa: no escribe) → `aplicar` (dentro de la transacción de quien llama).
Entre pasos, el CSV se guarda en UPLOAD_DIR con `guardar_fichero`.
"""

import csv
import io
import re
import secrets
import sqlite3
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import disponibilidad
from .texto import limpiar, normalizar
from .tokens import nuevo_token
from .validacion import MAX_NOMBRE, MOMENTOS, email_valido

MAX_FILAS = 5000
MAX_TEXTO = 100
DELIMITADORES = ",;\t"
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre")


class ErrorCSV(ValueError):
    """El fichero no se puede usar; el mensaje es para el administrador."""


# --- Fichero entre pasos ----------------------------------------------------

_NOMBRE_FICHERO = re.compile(r"[0-9a-f]{32}", re.ASCII)


def guardar_fichero(directorio: Path, contenido: bytes) -> str:
    """Guarda el CSV con un nombre aleatorio y lo devuelve. Borra de paso los de más de un día."""
    directorio.mkdir(parents=True, exist_ok=True)
    limite = time.time() - 24 * 3600
    for viejo in directorio.glob("*.csv"):
        if _NOMBRE_FICHERO.fullmatch(viejo.stem) and viejo.stat().st_mtime < limite:
            viejo.unlink(missing_ok=True)
    nombre = secrets.token_hex(16)
    (directorio / f"{nombre}.csv").write_bytes(contenido)
    return nombre


def ruta_fichero(directorio: Path, nombre: str) -> Path | None:
    """Ruta del CSV guardado, o None si el nombre no es válido o ya no existe."""
    if not _NOMBRE_FICHERO.fullmatch(nombre):
        return None
    ruta = directorio / f"{nombre}.csv"
    return ruta if ruta.is_file() else None


# --- Lectura ------------------------------------------------------------------


@dataclass(frozen=True)
class Tabla:
    cabeceras: tuple[str, ...]
    filas: tuple[tuple[str, ...], ...]  # sin filas vacías; todas del ancho de la cabecera

    def valores(self, columna: int, maximo: int = 5) -> list[str]:
        """Primeros valores distintos (no vacíos) de una columna, para orientar el mapeo."""
        vistos: dict[str, None] = {}
        for fila in self.filas:
            valor = limpiar(fila[columna])
            if valor:
                vistos.setdefault(valor[:60], None)
                if len(vistos) == maximo:
                    break
        return list(vistos)


def leer(contenido: bytes) -> Tabla:
    """CSV en UTF-8 (con o sin BOM) y delimitador detectado con csv.Sniffer."""
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ErrorCSV(
            "El fichero no está en UTF-8. Descárgalo de Google Sheets con "
            "Archivo › Descargar › Valores separados por comas (.csv)."
        ) from None
    if not texto.strip():
        raise ErrorCSV("El fichero está vacío.")
    try:
        dialecto = csv.Sniffer().sniff(texto[:16384], delimiters=DELIMITADORES)
    except csv.Error:
        # Sin pistas suficientes: el delimitador que más aparece en la cabecera.
        cabecera = texto.splitlines()[0]
        delimitador = max(DELIMITADORES, key=cabecera.count)
        dialecto = type("Dialecto", (csv.excel,), {"delimiter": delimitador})
    try:
        filas = list(csv.reader(io.StringIO(texto, newline=""), dialecto))
    except csv.Error as error:
        raise ErrorCSV(f"No se puede leer el CSV: {error}.") from None

    cabeceras = tuple(limpiar(c) for c in filas[0]) if filas else ()
    if not any(cabeceras):
        raise ErrorCSV("La primera fila tiene que ser la de los títulos de las preguntas.")
    ancho = len(cabeceras)
    datos = tuple(
        tuple(f[:ancho]) + ("",) * (ancho - len(f))
        for f in filas[1:]
        if any(c.strip() for c in f)
    )
    if not datos:
        raise ErrorCSV("El fichero no tiene ninguna respuesta.")
    if len(datos) > MAX_FILAS:
        raise ErrorCSV(f"Demasiadas filas: el máximo es {MAX_FILAS}.")
    return Tabla(cabeceras, datos)


def marca(celda: str, texto: str) -> bool:
    """¿La celda contiene `texto` como palabras completas, sin mirar mayúsculas ni tildes?

    «Mañana» marca «Mañana, Tarde»; «Sí» marca «Sí» pero no «Sin coche».
    """
    buscado = normalizar(texto)
    return bool(buscado) and re.search(
        rf"(?<!\w){re.escape(buscado)}(?!\w)", normalizar(celda)
    ) is not None


# --- Mapeo de columnas -------------------------------------------------------


@dataclass(frozen=True)
class Turno:
    id: int
    fecha: str
    momento: str


@dataclass(frozen=True)
class Mapeo:
    email: int
    municipio: int
    nombre: int | None  # solo para dar nombre a las altas
    turnos: dict[int, tuple[int, str]]  # turno_id -> (columna, texto que significa «disponible»)


def _busca(cabeceras: Sequence[str], exactas: Sequence[str], parciales: Sequence[str],
           excluir: set[int] = frozenset()) -> int | None:
    normal = [normalizar(c) for c in cabeceras]
    for i, c in enumerate(normal):
        if i not in excluir and c in exactas:
            return i
    for i, c in enumerate(normal):
        if i not in excluir and any(p in c for p in parciales):
            return i
    return None


def _menciona_fecha(cabecera: str, fecha: str) -> bool:
    d = date.fromisoformat(fecha)
    patrones = (
        rf"(?<!\d)0?{d.day}\s*[/-]\s*0?{d.month}(?!\d)",
        rf"(?<!\d)0?{d.day} de {MESES[d.month - 1]}\b",
        re.escape(fecha),
    )
    return any(re.search(p, cabecera) for p in patrones)


def autodetectar(tabla: Tabla, turnos: Sequence[Turno]) -> dict:
    """Propuesta de mapeo para rellenar el formulario: índices de columna o None.

    Devuelve {"email", "municipio", "nombre", "turnos": {turno_id: (columna, texto)}}.
    """
    cab = tabla.cabeceras
    email = _busca(cab, ("direccion de correo electronico", "email", "correo electronico",
                         "correo", "e-mail", "email address"), ("correo", "email"))
    usadas = {email} - {None}
    municipio = _busca(cab, (), ("municipio", "localidad", "residencia", "pueblo"), usadas)
    usadas |= {municipio} - {None}
    nombre = _busca(cab, ("nombre", "nombre y apellidos", "nombre completo"), ("nombre",), usadas)

    normal = [normalizar(c) for c in cab]
    propuestas = {}
    for t in turnos:
        candidatas = [i for i, c in enumerate(normal) if _menciona_fecha(c, t.fecha)]
        momento = normalizar(MOMENTOS[t.momento])
        otro = next(normalizar(v) for k, v in MOMENTOS.items() if k != t.momento)
        # Una pregunta por turno («Sábado 19/12, mañana»): se responde «Sí».
        propia = [i for i in candidatas if momento in normal[i] and otro not in normal[i]]
        if propia:
            propuestas[t.id] = (propia[0], "Sí")
        elif candidatas:
            # Una pregunta por día con casillas «Mañana» / «Tarde»; o una de Sí/No si el día
            # solo tiene ese turno.
            i = candidatas[0]
            respuestas = {normalizar(v) for v in tabla.valores(i, 20)}
            texto = "Sí" if respuestas and respuestas <= {"si", "no"} else MOMENTOS[t.momento]
            propuestas[t.id] = (i, texto)
        else:
            propuestas[t.id] = (None, "Sí")
    return {"email": email, "municipio": municipio, "nombre": nombre, "turnos": propuestas}


def valores_de(propuesta: dict) -> dict[str, str]:
    """La propuesta de `autodetectar` como campos del formulario de mapeo."""
    valores = {
        campo: "" if propuesta[campo] is None else str(propuesta[campo])
        for campo in ("email", "municipio", "nombre")
    }
    for turno_id, (columna, texto) in propuesta["turnos"].items():
        valores[f"col_{turno_id}"] = "" if columna is None else str(columna)
        valores[f"texto_{turno_id}"] = texto
    return valores


def validar_mapeo(
    formulario: Mapping, columnas: int, turnos_ids: list[int]
) -> tuple[Mapeo | None, dict, dict]:
    """Campos `email`, `municipio`, `nombre`, `col_<turno>` y `texto_<turno>`.

    Devuelve (mapeo o None, errores, valores tal como llegaron).
    """
    valores: dict[str, str] = {}
    errores: dict[str, str] = {}

    def columna(campo: str, obligatoria: bool) -> int | None:
        texto = limpiar(formulario.get(campo))
        valores[campo] = texto
        if not texto:
            if obligatoria:
                errores[campo] = "Elige una columna."
            return None
        if not texto.isdigit() or int(texto) >= columnas:
            errores[campo] = "Columna no válida."
            return None
        return int(texto)

    if formulario.get("turnos") != ",".join(map(str, turnos_ids)):
        errores["turnos"] = "Los turnos de la competición han cambiado. Vuelve a hacer el mapeo."
        return None, errores, valores

    email = columna("email", True)
    municipio = columna("municipio", True)
    nombre = columna("nombre", False)
    if email is not None and email in (municipio, nombre):
        errores["email"] = "La columna del email no puede ser también la del municipio o el nombre."
    if municipio is not None and municipio == nombre:
        errores["nombre"] = "La columna del nombre no puede ser la del municipio."

    turnos = {}
    for turno_id in turnos_ids:
        col = columna(f"col_{turno_id}", False)
        texto = limpiar(formulario.get(f"texto_{turno_id}"))
        valores[f"texto_{turno_id}"] = texto
        if col is None:
            continue
        if not texto:
            errores[f"texto_{turno_id}"] = "Escribe qué respuesta significa «disponible»."
        elif len(texto) > MAX_TEXTO:
            errores[f"texto_{turno_id}"] = f"Como mucho {MAX_TEXTO} caracteres."
        elif col in (email, municipio, nombre):
            errores[f"col_{turno_id}"] = "Esa columna ya es la del email, el municipio o el nombre."
        else:
            turnos[turno_id] = (col, texto)
    if not turnos and not any(k.startswith(("col_", "texto_")) for k in errores):
        errores["turnos"] = "Elige la columna de al menos un turno."

    if errores:
        return None, errores, valores
    return Mapeo(email, municipio, nombre, turnos), errores, valores


# --- Análisis (vista previa) y aplicación -------------------------------------


@dataclass(frozen=True)
class Respuesta:
    """Última respuesta válida de un email."""

    fila: int  # número de fila en la hoja (la cabecera es la 1)
    email: str
    crono_id: int | None  # None = alta
    nombre: str  # el del crono o, en las altas, el provisional
    municipio_id: int
    valores: dict[int, int]  # turno_id -> disponible


@dataclass(frozen=True)
class CambioMunicipio:
    nombre: str
    email: str
    antes: str
    despues: str


@dataclass(frozen=True)
class ErrorFila:
    fila: int
    email: str
    mensaje: str


@dataclass(frozen=True)
class Analisis:
    respuestas: tuple[Respuesta, ...]
    cambios_municipio: tuple[CambioMunicipio, ...]
    errores: tuple[ErrorFila, ...]
    sustituidas: int  # filas descartadas por haber una respuesta posterior del mismo email
    inactivos: tuple[str, ...]  # nombres de cronos inactivos que vienen en el CSV
    cambios: int  # celdas de disponibilidad que cambian
    disponibles: dict[int, tuple[int, int]]  # turno_id -> («Sí» antes, «Sí» después), activos

    @property
    def altas(self) -> list[Respuesta]:
        return [r for r in self.respuestas if r.crono_id is None]


def analizar(db: sqlite3.Connection, tabla: Tabla, mapeo: Mapeo) -> Analisis:
    """Qué haría la importación con lo que hay ahora en la base. No escribe."""
    municipios = {
        normalizar(nombre): (id_, nombre)
        for id_, nombre in db.execute("SELECT id, nombre FROM municipios")
    }
    nombre_municipio = {id_: nombre for id_, nombre in municipios.values()}
    cronos = {
        f[0]: f[1:]  # email -> (id, nombre, municipio_id, activo)
        for f in db.execute("SELECT email, id, nombre, municipio_id, activo FROM cronos WHERE email IS NOT NULL")
    }

    errores: list[ErrorFila] = []
    ultimas: dict[str, tuple[int, tuple[str, ...]]] = {}
    sustituidas = 0
    for n, fila in enumerate(tabla.filas, start=2):
        email = limpiar(fila[mapeo.email]).lower()
        if not email:
            errores.append(ErrorFila(n, "", "Sin email."))
        elif not email_valido(email):
            errores.append(ErrorFila(n, email, "El email no tiene un formato válido."))
        else:
            if email in ultimas:
                sustituidas += 1
            ultimas[email] = (n, fila)  # el CSV va en orden cronológico: gana la última

    respuestas: list[Respuesta] = []
    cambios_municipio: list[CambioMunicipio] = []
    inactivos: list[str] = []
    for email, (n, fila) in sorted(ultimas.items(), key=lambda e: e[1][0]):
        escrito = limpiar(fila[mapeo.municipio])
        municipio = municipios.get(normalizar(escrito))
        if municipio is None:
            mensaje = f"Municipio «{escrito}» no encontrado." if escrito else "Falta el municipio."
            errores.append(ErrorFila(n, email, mensaje))
            continue
        valores = {
            turno_id: int(marca(fila[col], texto))
            for turno_id, (col, texto) in mapeo.turnos.items()
        }
        existente = cronos.get(email)
        if existente is None:
            nombre = limpiar(fila[mapeo.nombre]) if mapeo.nombre is not None else ""
            if not nombre or len(nombre) > MAX_NOMBRE or not nombre.isprintable():
                nombre = email.split("@")[0]
            respuestas.append(Respuesta(n, email, None, nombre, municipio[0], valores))
            continue
        crono_id, nombre, municipio_id, activo = existente
        if municipio_id != municipio[0]:
            cambios_municipio.append(
                CambioMunicipio(nombre, email, nombre_municipio[municipio_id], municipio[1])
            )
        if not activo:
            inactivos.append(nombre)
        respuestas.append(Respuesta(n, email, crono_id, nombre, municipio[0], valores))
    errores.sort(key=lambda e: e.fila)

    # Disponibilidad actual de los turnos importados, para contar cambios y «Sí».
    turnos = list(mapeo.turnos)
    actual: dict[tuple[int, int], int] = {}
    if turnos:
        marcas = ",".join("?" * len(turnos))
        actual = {
            (c, t): d
            for c, t, d in db.execute(
                f"SELECT crono_id, turno_id, disponible FROM disponibilidad WHERE turno_id IN ({marcas})",
                turnos,
            )
        }
    activos = {id_ for id_, _, _, activo in cronos.values() if activo}
    activos |= {
        id_ for id_, activo in db.execute("SELECT id, activo FROM cronos WHERE email IS NULL") if activo
    }
    en_csv = {r.crono_id for r in respuestas if r.crono_id is not None}
    cambios = 0
    disponibles = {}
    for t in turnos:
        antes = sum(1 for c in activos if actual.get((c, t)) == 1)
        despues = sum(1 for c in activos - en_csv if actual.get((c, t)) == 1)
        for r in respuestas:
            nuevo = r.valores[t]
            if r.crono_id is None or r.crono_id in activos:
                despues += nuevo
            if r.crono_id is None or actual.get((r.crono_id, t)) != nuevo:
                cambios += 1
        disponibles[t] = (antes, despues)

    return Analisis(
        respuestas=tuple(respuestas),
        cambios_municipio=tuple(cambios_municipio),
        errores=tuple(errores),
        sustituidas=sustituidas,
        inactivos=tuple(sorted(inactivos, key=normalizar)),
        cambios=cambios,
        disponibles=disponibles,
    )


def aplicar(db: sqlite3.Connection, analisis: Analisis) -> None:
    """Da de alta, actualiza municipios y guarda la disponibilidad de los cronos del CSV."""
    cambios: list[disponibilidad.Cambio] = []
    for r in analisis.respuestas:
        crono_id = r.crono_id
        if crono_id is None:
            crono_id = db.execute(
                "INSERT INTO cronos (nombre, email, municipio_id, token) VALUES (?, ?, ?, ?)",
                (r.nombre, r.email, r.municipio_id, nuevo_token()),
            ).lastrowid
        else:
            db.execute(
                "UPDATE cronos SET municipio_id = ? WHERE id = ? AND municipio_id != ?",
                (r.municipio_id, crono_id, r.municipio_id),
            )
        cambios.extend((crono_id, t, v) for t, v in r.valores.items())
    disponibilidad.guardar(db, cambios)
