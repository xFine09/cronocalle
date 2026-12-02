"""Validación de los formularios del administrador. Sin dependencias de Flask.

Cada función recibe los campos del formulario y devuelve `(datos, errores)`:
`datos` ya limpios y convertidos, `errores` como {campo: mensaje}.
Las comprobaciones que necesitan la base de datos (duplicados, referencias)
se hacen en las rutas.
"""

import re
from collections.abc import Iterable, Mapping
from datetime import date

from .asignacion import Cuadrante, codificar_turno
from .disponibilidad import Cambio
from .texto import limpiar

MAX_NOMBRE = 100
MAX_EMAIL = 254
MAX_CALLES = 20
MAX_DIAS = 14  # por competición
MOMENTOS = {"manana": "Mañana", "tarde": "Tarde"}  # en orden cronológico
ANIOS = range(2000, 2101)  # descarta erratas como el año 0027

_DECIMAL = re.compile(r"[+-]?\d{1,3}(\.\d+)?", re.ASCII)
_ENTERO = re.compile(r"\d{1,18}", re.ASCII)  # 18 cifras caben en un INTEGER de SQLite
_EMAIL = re.compile(r"[^@\s,;<>]+@[^@\s,;<>.]+(\.[^@\s,;<>.]+)+")
_TELEFONO = re.compile(r"\+?[\d ()-]+", re.ASCII)
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)


def _nombre(formulario: Mapping, datos: dict, errores: dict) -> None:
    nombre = limpiar(formulario.get("nombre"))
    datos["nombre"] = nombre
    if not nombre:
        errores["nombre"] = "El nombre es obligatorio."
    elif len(nombre) > MAX_NOMBRE:
        errores["nombre"] = f"El nombre no puede superar {MAX_NOMBRE} caracteres."
    elif not nombre.isprintable():
        errores["nombre"] = "El nombre contiene caracteres no permitidos."


def _coordenada(
    formulario: Mapping, campo: str, etiqueta: str, limite: int, datos: dict, errores: dict
) -> None:
    texto = limpiar(formulario.get(campo)).replace(",", ".")
    if not texto:
        errores[campo] = f"La {etiqueta} es obligatoria."
    elif not _DECIMAL.fullmatch(texto):
        errores[campo] = f"La {etiqueta} debe ser un número decimal, por ejemplo 36.5298."
    elif not -limite <= float(texto) <= limite:
        errores[campo] = f"La {etiqueta} debe estar entre -{limite} y {limite}."
    else:
        datos[campo] = float(texto)


def _coordenadas(formulario: Mapping, datos: dict, errores: dict) -> None:
    _coordenada(formulario, "lat", "latitud", 90, datos, errores)
    _coordenada(formulario, "lon", "longitud", 180, datos, errores)


def validar_municipio(formulario: Mapping) -> tuple[dict, dict]:
    datos, errores = {}, {}
    _nombre(formulario, datos, errores)
    _coordenadas(formulario, datos, errores)
    return datos, errores


def validar_sede(formulario: Mapping) -> tuple[dict, dict]:
    datos, errores = {}, {}
    _nombre(formulario, datos, errores)
    _coordenadas(formulario, datos, errores)

    calles = limpiar(formulario.get("calles"))
    if _ENTERO.fullmatch(calles) and 1 <= int(calles) <= MAX_CALLES:
        datos["calles"] = int(calles)
    else:
        errores["calles"] = f"El número de calles debe ser un entero entre 1 y {MAX_CALLES}."
    return datos, errores


def email_valido(email: str) -> bool:
    """¿Formato de email aceptable? Espera el texto ya limpio y en minúsculas."""
    return len(email) <= MAX_EMAIL and email.isprintable() and bool(_EMAIL.fullmatch(email))


def validar_crono(formulario: Mapping) -> tuple[dict, dict]:
    datos, errores = {}, {}
    _nombre(formulario, datos, errores)

    email = limpiar(formulario.get("email")).lower()
    datos["email"] = email
    if not email:
        errores["email"] = "El email es obligatorio."
    elif not email_valido(email):
        errores["email"] = "El email no tiene un formato válido."

    telefono = limpiar(formulario.get("telefono"))
    datos["telefono"] = telefono or None
    if telefono:
        cifras = sum(c.isdigit() for c in telefono)
        if not _TELEFONO.fullmatch(telefono) or not 6 <= cifras <= 15:
            errores["telefono"] = (
                "El teléfono debe tener entre 6 y 15 cifras (admite +, espacios, guiones y paréntesis)."
            )

    municipio = limpiar(formulario.get("municipio_id"))
    if _ENTERO.fullmatch(municipio):
        datos["municipio_id"] = int(municipio)
    else:
        errores["municipio_id"] = "Elige un municipio."

    datos["activo"] = 1 if formulario.get("activo") else 0
    return datos, errores


def numero_de_dias(formulario: Mapping) -> int:
    """Cuántas filas de días trae el formulario, entre 1 y MAX_DIAS."""
    texto = limpiar(formulario.get("num_dias"))
    return min(max(int(texto), 1), MAX_DIAS) if _ENTERO.fullmatch(texto) else 1


def _fecha_valida(texto: str) -> bool:
    if not _FECHA.fullmatch(texto):
        return False
    try:
        return date.fromisoformat(texto).year in ANIOS
    except ValueError:
        return False


def _dias(formulario: Mapping, datos: dict, errores: dict) -> None:
    """Una fila por día: `diaN_fecha` y, por cada momento, la casilla `diaN_<momento>`
    y `diaN_<momento>_id` (vacío si ese turno no existe todavía).

    Deja en `datos["turnos"]` una lista de {id, momento, fecha}. `fecha` es None
    en los turnos existentes que se han desmarcado y hay que borrar.
    """
    turnos, fechas = [], set()
    for n in range(1, numero_de_dias(formulario) + 1):
        campo = f"dia{n}_fecha"
        fecha = limpiar(formulario.get(campo))
        existe = marcado = False
        for momento in MOMENTOS:
            id_texto = limpiar(formulario.get(f"dia{n}_{momento}_id"))
            id_ = int(id_texto) if _ENTERO.fullmatch(id_texto) else None
            existe = existe or id_ is not None
            if formulario.get(f"dia{n}_{momento}"):
                marcado = True
                turnos.append({"id": id_, "momento": momento, "fecha": fecha})
            elif id_ is not None:
                turnos.append({"id": id_, "momento": momento, "fecha": None})

        if marcado:
            if not fecha:
                errores[campo] = "Pon la fecha de este día o desmarca sus turnos."
            elif not _fecha_valida(fecha):
                errores[campo] = "La fecha no es válida."
            elif fecha in fechas:
                errores[campo] = "Ese día ya está en otra fila."
            fechas.add(fecha)
        elif fecha and not existe:
            errores[f"dia{n}_turnos"] = "Marca mañana, tarde o las dos."

    datos["turnos"] = turnos
    if all(t["fecha"] is None for t in turnos):
        errores["turnos"] = "La competición necesita al menos un turno."


def validar_competicion(formulario: Mapping) -> tuple[dict, dict]:
    datos, errores = {}, {}
    _nombre(formulario, datos, errores)

    sede = limpiar(formulario.get("sede_id"))
    if _ENTERO.fullmatch(sede):
        datos["sede_id"] = int(sede)
    else:
        errores["sede_id"] = "Elige una sede."

    _dias(formulario, datos, errores)
    return datos, errores


def validar_residencia(formulario: Mapping) -> tuple[dict, dict]:
    """Cambio de municipio desde el portal del crono."""
    datos, errores = {}, {}
    municipio = limpiar(formulario.get("municipio_id"))
    if _ENTERO.fullmatch(municipio):
        datos["municipio_id"] = int(municipio)
    else:
        errores["municipio_id"] = "Elige un municipio."
    return datos, errores


def validar_respuestas(formulario: Mapping, turnos_ids: Iterable[int]) -> tuple[dict, dict]:
    """Respuestas del portal: un campo `t<id>` con «1» (sí) o «0» (no) por turno.

    Los turnos sin campo no se tocan. Devuelve {turno_id: 0 | 1} de los respondidos.
    Cualquier otro valor no sale de los botones del formulario, así que se rechaza.
    """
    respuestas, errores = {}, {}
    for id_ in turnos_ids:
        valor = formulario.get(f"t{id_}")
        if valor is None:
            continue
        if valor not in ("1", "0"):
            errores["respuestas"] = "Alguna respuesta no es válida."
        else:
            respuestas[id_] = int(valor)
    return respuestas, errores


_CELDA = {"1": 1, "0": 0, "-": None}  # «-» = sin respuesta
_ORIGINAL = {1: "1", 0: "0", None: "-"}


def codificar_fila(valores: Iterable[int | None]) -> str:
    """Valores de una fila de la matriz tal como viajan en el campo oculto `orig_<crono>`."""
    return "".join(_ORIGINAL[v] for v in valores)


def validar_matriz(
    formulario: Mapping, cronos_ids: Iterable[int], turnos_ids: list[int]
) -> tuple[list[Cambio], dict]:
    """Matriz crono × turno del administrador: campos `d_<crono>_<turno>` con «1», «0» o «-».

    Solo devuelve las celdas que difieren de lo que el formulario mostró al abrirse
    (`orig_<crono>`), para no pisar respuestas que han llegado entretanto. Los cronos que
    no están en el formulario (altas posteriores) no se tocan.
    """
    cambios, errores = [], {}
    if formulario.get("turnos") != ",".join(map(str, turnos_ids)):
        errores["turnos"] = (
            "Los turnos han cambiado desde que abriste la matriz. Revísala y vuelve a guardar."
        )
        return cambios, errores
    for crono_id in cronos_ids:
        original = formulario.get(f"orig_{crono_id}")
        if original is None:
            continue
        if len(original) != len(turnos_ids) or any(c not in "10-" for c in original):
            errores["datos"] = "El formulario no es válido."
            continue
        for turno_id, antes in zip(turnos_ids, original):
            valor = formulario.get(f"d_{crono_id}_{turno_id}")
            if valor is None:
                continue
            if valor not in _CELDA:
                errores["datos"] = "El formulario no es válido."
            elif valor != antes:
                cambios.append((crono_id, turno_id, _CELDA[valor]))
    return cambios, errores


CUADRANTE_CAMBIADO = (
    "El cuadrante ha cambiado desde que lo abriste (turnos o calles de la sede). "
    "Revísalo y vuelve a guardar."
)


def validar_cuadrante(
    formulario: Mapping,
    turnos_ids: list[int],
    calles: int,
    cronos: Mapping[int, str],
    actual: Cuadrante,
    etiquetas: Mapping[int, str],
) -> tuple[Cuadrante, dict, Cuadrante]:
    """Cuadrante del administrador: `a_<turno>_<calle>` (crono o vacío) y `b_<turno>_<calle>`.

    `cronos` es id -> nombre; `actual`, lo guardado ahora; `etiquetas`, el nombre de cada
    turno para los mensajes. Devuelve (cambios, errores, enviado): `cambios` trae solo
    los turnos que el admin ha tocado respecto a lo que vio (`orig_<turno>`), enteros;
    `enviado`, todo lo recibido, para volver a mostrar el formulario.

    Claves de error: `turnos`, `calles` y `datos` (recargar), `conflicto_<turno>` (otro
    guardado entretanto) y `repetido_<turno>` (el mismo crono en dos calles).
    """
    cambios: Cuadrante = {}
    enviado: Cuadrante = {}
    errores: dict = {}
    if formulario.get("turnos") != ",".join(map(str, turnos_ids)):
        errores["turnos"] = CUADRANTE_CAMBIADO
    if formulario.get("calles") != str(calles):
        errores["calles"] = CUADRANTE_CAMBIADO
    if errores:
        return cambios, errores, enviado

    for turno_id in turnos_ids:
        celdas: dict = {}
        for calle in range(1, calles + 1):
            valor = limpiar(formulario.get(f"a_{turno_id}_{calle}"))
            if not valor:
                continue  # vacía; «bloqueada» sin crono no tiene sentido y se ignora
            if not _ENTERO.fullmatch(valor) or int(valor) not in cronos:
                errores["datos"] = "El formulario no es válido."
                continue
            celdas[calle] = (int(valor), formulario.get(f"b_{turno_id}_{calle}") == "1")
        enviado[turno_id] = celdas

        repetidos = sorted(
            {c for c, _ in celdas.values() if sum(1 for o, _ in celdas.values() if o == c) > 1},
            key=lambda c: cronos[c],
        )
        if repetidos:
            nombres = ", ".join(cronos[c] for c in repetidos)
            errores[f"repetido_{turno_id}"] = (
                f"{etiquetas[turno_id]}: {nombres} no puede estar en dos calles del mismo turno."
            )

        original = formulario.get(f"orig_{turno_id}")
        if original is None:
            errores["datos"] = "El formulario no es válido."
            continue
        if codificar_turno(celdas, calles) == original:
            continue
        if codificar_turno(actual.get(turno_id, {}), calles) != original:
            errores[f"conflicto_{turno_id}"] = (
                f"{etiquetas[turno_id]}: el turno ha cambiado desde que abriste el cuadrante "
                "(otra pestaña o la asignación automática). Revísalo y vuelve a guardar."
            )
        elif not repetidos:
            cambios[turno_id] = celdas
    return cambios, errores, enviado
