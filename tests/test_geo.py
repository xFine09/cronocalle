import pytest

from app.formato import fecha_con_dia, km_es
from app.geo import haversine

CADIZ = (36.5271, -6.2886)
SEVILLA = (37.3891, -5.9845)


def test_distancia_cadiz_sevilla():
    assert haversine(*CADIZ, *SEVILLA) == pytest.approx(99.6, abs=0.5)  # en línea recta


def test_la_distancia_es_simetrica_y_nula_en_el_mismo_punto():
    assert haversine(*CADIZ, *SEVILLA) == haversine(*SEVILLA, *CADIZ)
    assert haversine(*CADIZ, *CADIZ) == 0


def test_formato():
    assert km_es(12.345) == "12,3 km"
    assert fecha_con_dia("2027-01-16") == "sábado 16/01/2027"
