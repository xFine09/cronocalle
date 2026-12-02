"""Cálculos geográficos. Sin dependencias de Flask."""

from math import asin, cos, radians, sin, sqrt

RADIO_TIERRA_KM = 6371.0088


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia en km sobre la esfera terrestre entre dos puntos (grados decimales)."""
    f1, f2 = radians(lat1), radians(lat2)
    a = sin((f2 - f1) / 2) ** 2 + cos(f1) * cos(f2) * sin(radians(lon2 - lon1) / 2) ** 2
    return 2 * RADIO_TIERRA_KM * asin(min(1.0, sqrt(a)))
