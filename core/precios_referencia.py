"""Precios referenciales de tubería de PVC para riego en el Perú.

Sirven para que el metrado, el diámetro económico y la propuesta de clase den
un orden de magnitud cuando todavía no hay cotización. No reemplazan la lista
del proveedor: son precio de lista al público de la tubería sola, en soles, sin
accesorios, zanja ni mano de obra.

De dónde salen
--------------
* Seis precios publicados por un distribuidor (Conecsa, tubería Pavco PVC-U
  de unión flexible NTP ISO 1452, tubo de 6 m), leídos en diciembre de 2026:
  63, 90 y 110 mm en PN 7.5 y PN 10.
* El peso por tubo de la tabla de un fabricante (Nicoll, NTP ISO 1452 UF).

Esos seis precios, divididos por su peso, dan entre 8.9 y 9.4 soles por kilo.
Con el promedio se estima el resto de diámetros y clases, que es como se cotiza
el PVC en la práctica: por peso de resina. Para un diámetro que no está en la
tabla de pesos, el peso sale de la geometría del tubo más la campana.
"""

from __future__ import annotations

import math
from typing import Dict, Optional, Tuple

MONEDA = "S/"
FECHA = "diciembre de 2026"
FUENTE = (
    "Precio de lista al público de tubería Pavco PVC-U UF (Conecsa, "
    f"{FECHA}) y pesos de la tabla Nicoll NTP ISO 1452"
)
LARGO_TUBO = 6.0
CLASES = ("C-5", "C-7.5", "C-10", "C-15")

#: kg por tubo de 6 m, por diámetro exterior (mm) y clase, en el orden de CLASES
PESO_TUBO: Dict[int, Tuple[float, float, float, float]] = {
    63: (3.016, 4.141, 5.317, 7.503),
    75: (4.190, 5.912, 7.590, 10.812),
    90: (5.869, 8.397, 10.859, 15.376),
    110: (8.642, 12.408, 16.038, 22.845),
    140: (14.162, 20.066, 25.993, 36.885),
    160: (18.523, 25.801, 34.054, 48.218),
    200: (27.969, 39.799, 52.961, 75.218),
    250: (44.273, 63.139, 81.838, 117.177),
    315: (68.825, 97.466, 130.110, 185.587),
    355: (87.491, 125.674, 164.642, 235.270),
    400: (107.914, 159.497, 209.878, 299.475),
}

#: soles por tubo de 6 m, tal como se publican
PRECIO_TUBO: Dict[Tuple[int, str], float] = {
    (63, "C-7.5"): 39.10,
    (63, "C-10"): 49.90,
    (90, "C-7.5"): 78.80,
    (90, "C-10"): 100.30,
    (110, "C-7.5"): 110.00,
    (110, "C-10"): 150.70,
}

DENSIDAD_PVC = 1420.0   # kg/m3
CAMPANA = 1.09          # peso real / peso del cilindro, de la tabla de pesos


def soles_por_kilo() -> float:
    """Promedio de los precios publicados entre su peso."""
    razones = [
        precio / PESO_TUBO[de][CLASES.index(clase)]
        for (de, clase), precio in PRECIO_TUBO.items()
    ]
    return sum(razones) / len(razones)


def _clase(texto) -> Optional[str]:
    limpio = str(texto or "").upper().replace(" ", "").replace(",", ".")
    for c in CLASES:
        if limpio in (c, c.replace("-", ""), "PN" + c[2:]):
            return c
    return None


def peso_por_metro(de_mm: float, di_mm: float, clase=None) -> float:
    """kg por metro: de la tabla si está, de la geometría si no."""
    c = _clase(clase)
    de = int(round(de_mm))
    if c and de in PESO_TUBO and abs(de - de_mm) < 0.6:
        return PESO_TUBO[de][CLASES.index(c)] / LARGO_TUBO
    e = (de_mm - di_mm) / 2.0
    if e <= 0:
        return 0.0
    return math.pi * (de_mm - e) * e * 1e-6 * DENSIDAD_PVC * CAMPANA


def es_cotizado(tuberia) -> bool:
    """True si el precio de esa tubería es uno de los publicados."""
    return (int(round(tuberia.de_mm)), _clase(tuberia.clase)) in PRECIO_TUBO


def precio(tuberia) -> Optional[float]:
    """Soles por metro de una tubería del catálogo; None si no es PVC."""
    if str(getattr(tuberia, "material", "")).strip().upper() != "PVC":
        return None
    clave = (int(round(tuberia.de_mm)), _clase(tuberia.clase))
    if clave in PRECIO_TUBO:
        return round(PRECIO_TUBO[clave] / LARGO_TUBO, 2)
    peso = peso_por_metro(tuberia.de_mm, tuberia.di_mm, tuberia.clase)
    if peso <= 0:
        return None
    return round(peso * soles_por_kilo(), 2)


def precios(catalogo, factor: float = 1.0) -> Dict[int, float]:
    """{índice en catalogo.tuberias: precio por metro} de lo que tiene referencia.

    ``factor`` deja pasar del precio de lista al instalado o aplicar un
    descuento de proveedor.
    """
    salida = {}
    for i, t in enumerate(catalogo.tuberias):
        p = precio(t)
        if p is not None:
            salida[i] = round(p * factor, 2)
    return salida


def nota(n: int, cotizados: int) -> str:
    return (
        f"{n} precio(s) referenciales en soles por metro, {cotizados} tomados de la "
        f"lista y el resto estimados por peso a {soles_por_kilo():.1f} S/ por kilo. "
        f"{FUENTE}. Es la tubería sola: sin accesorios, zanja ni mano de obra. "
        "Confírmelos con su proveedor."
    )
