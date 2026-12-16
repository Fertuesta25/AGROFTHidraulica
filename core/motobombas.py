"""Catálogo de motobombas: bombas centrífugas movidas por motor de combustión.

Sirven donde no hay red eléctrica, que en riego es lo más común en parcelas
pequeñas. Dos diferencias con las electrobombas que importan al diseño:

* **El giro se regula con el acelerador.** La curva de la ficha está a las rpm
  nominales del motor (3600 en los Honda GX); bajando el acelerador la bomba
  sigue las leyes de semejanza como con un variador. Por eso la selección no
  descarta una motobomba que a plena marcha sobra: la evalúa al giro con el
  que el turno más exigente recibe justo su caudal y dice a cuántas rpm
  ponerla (`bomba.seleccionar_bombas`).
* **La ficha no trae el rendimiento.** Solo la potencia máxima del motor. La
  comprobación que queda es la potencia hidráulica del punto frente a la del
  motor (`bomba.carga_del_motor`): las bombas de este tamaño rinden entre 45 y
  55 %, así que por encima de un 50 % el motor va a plena carga o no llega.

**De dónde salen las curvas.** Las fichas de los proveedores dibujan la curva
H-Q como gráfico, sin tabla. Los puntos de abajo están leídos del gráfico, a
mano, sobre la cuadrícula impresa: es una lectura con ±1 m de altura y ±10
L/min de caudal, y así se dice en la ficha de cada modelo. Los extremos sí
coinciden con lo que la ficha da como número (altura de descarga máxima y
caudal máximo). Pida al proveedor la curva medida antes de comprar.

**Lo que no está.** La MCMH-13/2G multietapa de la misma casa no entra: su
gráfico tiene el eje de alturas mal rotulado (78, 80 y 93 donde la cuadrícula
da 78, 91 y 104) y termina en 500 L/min cuando la tabla dice 36 m³/h (600
L/min), así que no hay manera de leer una curva fiable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

from .bomba import CatalogoBombas, CurvaBomba

FUENTE = "Motobombas · ficha del proveedor"
HP_A_KW = 0.7457


@dataclass(frozen=True)
class Motobomba:
    nombre: str
    marca: str
    motor: str                  # «Honda GX390»
    hp: float                   # potencia máxima del motor, como la da la ficha
    rpm: float
    combustible: str            # «gasolina», «diésel»
    consumo_lh: float           # a plena carga
    bocas: str                  # succión/descarga, «3"/3"»
    succion_max_m: float
    proveedor: str
    #: (caudal en L/min, altura en m), leídos del gráfico de la ficha
    curva_lmin_m: Tuple[Tuple[float, float], ...]

    @property
    def potencia_kw(self) -> float:
        return self.hp * HP_A_KW


MODELOS: Tuple[Motobomba, ...] = (
    # Ficha técnica «Motobomba de alta presión MAPH-13/3G», Coronel Import
    # (Perú). La tabla da: descarga máx. 69 m, succión máx. 8 m, ADT máx. 77 m,
    # caudal máx. 58 m³/h (967 L/min), 3.7 L/h de gasolina, 46 kg. Gráfico
    # «Curvas de trabajo», cuadrícula de 138 L/min por 23 m.
    Motobomba(
        nombre="MAPH-13/3G",
        marca="Honda",
        motor="Honda GX390",
        hp=13.0,
        rpm=3600.0,
        combustible="gasolina",
        consumo_lh=3.7,
        bocas='3"/3"',
        succion_max_m=8.0,
        proveedor="Coronel Import",
        curva_lmin_m=(
            (0.0, 69.0), (139.0, 68.6), (276.0, 66.6), (414.0, 62.6),
            (553.0, 56.7), (690.0, 47.4), (828.0, 36.2), (913.0, 23.1),
            (967.0, 0.0),
        ),
    ),
)


def ficha_de(m: Motobomba) -> str:
    return " · ".join([
        f"Motobomba {m.marca} {m.nombre}",
        f"motor {m.motor} de {m.hp:g} HP a {m.rpm:g} rpm, {m.combustible}",
        f"bocas {m.bocas}",
        f"succión máx. {m.succion_max_m:g} m",
        f"consumo {m.consumo_lh:g} L/h a plena carga",
        f"curva leída del gráfico de la ficha de {m.proveedor} (±1 m)",
        "el giro se regula con el acelerador",
    ])


def curva_de(m: Motobomba) -> CurvaBomba:
    return CurvaBomba(
        puntos=[(q / 60000.0, float(h)) for q, h in m.curva_lmin_m],
        nombre=f"{m.marca} {m.nombre}",
        ficha=ficha_de(m),
        potencia_kw=round(m.potencia_kw, 2),
        fuente=FUENTE,
        combustible=m.combustible,
        rpm=m.rpm,
        consumo_lh=m.consumo_lh,
    )


def curvas() -> List[CurvaBomba]:
    return [curva_de(m) for m in MODELOS]


def catalogo() -> CatalogoBombas:
    return CatalogoBombas(bombas=curvas())
