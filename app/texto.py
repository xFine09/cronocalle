"""Utilidades de texto. Sin dependencias de Flask."""

import unicodedata


def limpiar(valor: str | None) -> str:
    """Quita espacios sobrantes (extremos y repetidos)."""
    return " ".join((valor or "").split())


def normalizar(valor: str | None) -> str:
    """Forma comparable de un texto: sin tildes, sin mayúsculas y sin espacios sobrantes."""
    descompuesto = unicodedata.normalize("NFKD", limpiar(valor))
    sin_marcas = "".join(c for c in descompuesto if not unicodedata.combining(c))
    return sin_marcas.casefold()
