"""Formato de fechas y cifras para mostrar en pantalla. Sin dependencias de Flask."""

from datetime import date

DIAS_SEMANA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def fecha_es(iso: str) -> str:
    """'2027-01-16' -> '16/01/2027'."""
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def fecha_con_dia(iso: str) -> str:
    """'2027-01-16' -> 'sábado 16/01/2027'."""
    return f"{DIAS_SEMANA[date.fromisoformat(iso).weekday()]} {fecha_es(iso)}"


def km_es(valor: float) -> str:
    """12.345 -> '12,3 km'."""
    return f"{valor:.1f}".replace(".", ",") + " km"
