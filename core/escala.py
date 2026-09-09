"""¿Los metros del mapa son metros del suelo?

Un sistema de coordenadas proyectado da coordenadas en metros, y eso invita a
creer que la distancia entre dos puntos es la distancia real. No lo es: toda
proyección deforma, y cuánto depende de dónde se esté.

Con **UTM en su zona** la deformación llega como mucho al 0.1 % —de 0.9996 en el
meridiano central a 1.0010 en el borde— y no se nota en un proyecto de riego.
Con **Web Mercator (EPSG:3857)**, que es el sistema de los mapas base de Google
y OpenStreetMap y por eso el que sale por omisión en muchos proyectos, la
deformación es **1/cos(latitud)** y crece con la latitud: en Tarapoto, a 6.6°S,
son 1000 metros de mapa por cada 993.5 metros de suelo, un 0.65 % de más. En
Lima, a 12°S, un 2.2 %. En Madrid, a 40°N, un 30 %.

Eso importa aquí más que en un SIG normal, porque en riego la longitud no se
mira: se calcula con ella. La pérdida de carga es proporcional a la longitud, la
dosis lo es a la superficie del sector, y un dibujo hecho en Web Mercator da
tuberías largas de más y hectáreas de más sin que nada parezca mal.

Este módulo no depende de QGIS: recibe las coordenadas ya convertidas a
geográficas y devuelve el factor. La comprobación es **medida, no una lista de
sistemas prohibidos**: se compara la distancia plana con la distancia real sobre
el elipsoide, de modo que también caza una zona UTM equivocada o una proyección
rara que nadie haya previsto.
"""

from __future__ import annotations

import math
from typing import Optional, Tuple

#: WGS 84, que es el elipsoide de EPSG:4326 y de todos los CRS que usa el plugin.
A = 6378137.0
F = 1 / 298.257223563
B = A * (1 - F)

#: Por debajo de esto no se dice nada: la propia UTM llega al 0.1 % y avisar de
#: eso sería ruido en todos los proyectos bien hechos.
UMBRAL = 0.002


def distancia_geodesica(lon1: float, lat1: float, lon2: float, lat2: float) -> Optional[float]:
    """Distancia real sobre el elipsoide, en metros. Inversa de Vincenty.

    Devuelve None si no converge, que en la práctica solo ocurre con puntos casi
    antipodales: aquí se usa sobre un kilómetro, así que converge en tres o
    cuatro vueltas.
    """
    if lat1 == lat2 and lon1 == lon2:
        return 0.0
    u1 = math.atan((1 - F) * math.tan(math.radians(lat1)))
    u2 = math.atan((1 - F) * math.tan(math.radians(lat2)))
    dl = math.radians(lon2 - lon1)
    sin_u1, cos_u1 = math.sin(u1), math.cos(u1)
    sin_u2, cos_u2 = math.sin(u2), math.cos(u2)

    lam = dl
    for _ in range(200):
        sin_lam, cos_lam = math.sin(lam), math.cos(lam)
        sin_sigma = math.sqrt(
            (cos_u2 * sin_lam) ** 2
            + (cos_u1 * sin_u2 - sin_u1 * cos_u2 * cos_lam) ** 2
        )
        if sin_sigma == 0:
            return 0.0
        cos_sigma = sin_u1 * sin_u2 + cos_u1 * cos_u2 * cos_lam
        sigma = math.atan2(sin_sigma, cos_sigma)
        sin_alfa = cos_u1 * cos_u2 * sin_lam / sin_sigma
        cos2_alfa = 1 - sin_alfa**2
        cos_2sm = cos_sigma - 2 * sin_u1 * sin_u2 / cos2_alfa if cos2_alfa != 0 else 0.0
        c = F / 16 * cos2_alfa * (4 + F * (4 - 3 * cos2_alfa))
        anterior = lam
        lam = dl + (1 - c) * F * sin_alfa * (
            sigma + c * sin_sigma * (cos_2sm + c * cos_sigma * (-1 + 2 * cos_2sm**2))
        )
        if abs(lam - anterior) < 1e-12:
            break
    else:
        return None

    u2_ = cos2_alfa * (A**2 - B**2) / B**2
    aa = 1 + u2_ / 16384 * (4096 + u2_ * (-768 + u2_ * (320 - 175 * u2_)))
    bb = u2_ / 1024 * (256 + u2_ * (-128 + u2_ * (74 - 47 * u2_)))
    d_sigma = (
        bb
        * sin_sigma
        * (
            cos_2sm
            + bb
            / 4
            * (
                cos_sigma * (-1 + 2 * cos_2sm**2)
                - bb / 6 * cos_2sm * (-3 + 4 * sin_sigma**2) * (-3 + 4 * cos_2sm**2)
            )
        )
    )
    return B * aa * (sigma - d_sigma)


def factor_de_escala(
    plana: float, geograficas: Tuple[Tuple[float, float], Tuple[float, float]]
) -> Optional[float]:
    """Metros de mapa por metro de suelo, entre dos puntos.

    `plana` es la distancia medida en el CRS del mapa y `geograficas` son los
    mismos dos puntos en longitud/latitud. Mayor que 1 significa que el mapa
    alarga: una tubería «de 1000 m» mide menos en el campo.
    """
    (lon1, lat1), (lon2, lat2) = geograficas
    real = distancia_geodesica(lon1, lat1, lon2, lat2)
    if not real or plana <= 0:
        return None
    return plana / real


def aceptable(factor: Optional[float], umbral: float = UMBRAL) -> bool:
    return factor is None or abs(factor - 1.0) <= umbral


def explicacion(factor: float, codigo: str = "") -> str:
    """Lo que hay que decirle a quien está diseñando con ese sistema."""
    pct = (factor - 1.0) * 100.0
    largo_real = 1000.0 / factor
    donde = f" ({codigo})" if codigo else ""
    if pct > 0:
        cuenta = (
            f"1000 m dibujados son {largo_real:,.1f} m de terreno, y una hectárea "
            f"dibujada son {10000.0 / factor**2:,.0f} m² reales"
        )
    else:
        cuenta = (
            f"1000 m dibujados son {largo_real:,.1f} m de terreno, y una hectárea "
            f"dibujada son {10000.0 / factor**2:,.0f} m² reales"
        )
    return (
        f"El sistema de coordenadas de la red{donde} deforma las distancias un "
        f"{pct:+.2f} % en esta zona: {cuenta}. Como la pérdida de carga va con la "
        "longitud y la dosis con la superficie, el cálculo saldrá sesgado en esa "
        "misma proporción. Use la zona UTM que le corresponda."
    )


def zona_utm(lon: float, lat: float) -> str:
    """La zona UTM que toca en ese punto, como código EPSG.

    Es lo que hay que ofrecer cuando se avisa de que el sistema no sirve: decir
    «use UTM» sin decir cuál obliga a buscarlo fuera.
    """
    zona = int((lon + 180.0) / 6.0) + 1
    zona = min(60, max(1, zona))
    base = 32700 if lat < 0 else 32600
    return f"EPSG:{base + zona}"
