"""Catálogo de electrobombas Pedrollo serie F (EN 733), 60 Hz.

Transcripción de las **tablas de prestaciones** del catálogo del fabricante:
electrobombas centrífugas monobloque normalizadas EN 733, a 3450 min⁻¹, con
HS = 0 m. Son 63 modelos en seis cuerpos —F 32, F 40, F 50, F 65, F 80 y
F 100— y de cada uno se guarda la curva H-Q punto a punto, tal como viene
impresa, más la potencia del motor y el diámetro de las bocas.

**Lo que NO trae, y por qué.** Pedrollo publica el rendimiento y el NPSH
requerido solo como gráficos: curvas de isorrendimiento sobre la H-Q y una
curva de NPSH sin tabular. Leer puntos de un gráfico con una regla y meterlos
aquí daría números que parecen medidos y no lo son, así que no se hace. De cada
familia sí se guarda el **rendimiento máximo**, que va impreso como número
(«η = 62%»), y sirve para una comprobación honesta: si ni siquiera en su mejor
punto el motor da la potencia que pide el punto de trabajo, la bomba no vale.
Para el NPSH hay que ir a la ficha del fabricante.

El caudal se guarda en **litros por minuto**, que es como lo imprime el
catálogo, y se pasa a m³/s al construir las curvas. El catálogo da además la
misma fila en m³/h; las dos se transcriben y una prueba comprueba que
concuerden, que es lo que caza un error de tecleo en el eje de caudales.

Dos modelos tienen el caudal máximo distinto en la tabla resumen y en la de
detalle —F 32/250A y F 65/200A—; manda la de detalle, que es la que trae la
curva. Está anotado abajo.

Fuente: Pedrollo, «Electrobombas centrífugas normalizadas EN733», 60 Hz.
Contraste siempre con la ficha vigente del proveedor antes de firmar: los
fabricantes revisan las curvas.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from .bomba import CatalogoBombas, CurvaBomba

FUENTE = "Pedrollo F · EN 733 · 60 Hz"
RPM = 3450

#: Modelos que además existen en versión monofásica 220 V (serie Fm).
MONOFASICAS = {
    "F 32/160C", "F 32/160B",
    "F 40/125C", "F 40/125B", "F 40/160C",
    "F 50/125C",
}


@dataclass(frozen=True)
class Modelo:
    """Una curva del catálogo: nombre, motor y las alturas de la tabla."""

    nombre: str
    kw: float
    hp: float
    #: altura en m, en el mismo orden que los caudales de la familia. Puede ser
    #: más corta: cada modelo termina donde termina su curva.
    alturas: Tuple[float, ...]


@dataclass(frozen=True)
class Familia:
    """Un cuerpo de bomba: comparte eje de caudales, bocas y rendimiento máximo."""

    nombre: str
    dn_aspiracion: int          # DN1, mm
    dn_impulsion: int           # DN2, mm
    rendimiento_max: float      # fracción; el mayor impreso en el gráfico
    q_m3h: Tuple[float, ...]
    q_lmin: Tuple[float, ...]
    modelos: Tuple[Modelo, ...]


def _f(nombre, kw, hp, *alturas) -> Modelo:
    return Modelo(nombre=nombre, kw=kw, hp=hp, alturas=tuple(alturas))


# ---------------------------------------------------------------------------
# Las tablas
# ---------------------------------------------------------------------------

FAMILIAS: Tuple[Familia, ...] = (
    Familia(
        "F 32/160", 50, 32, 0.62,
        (0, 6, 9, 12, 15, 18, 21, 24, 27),
        (0, 100, 150, 200, 250, 300, 350, 400, 450),
        (
            _f("F 32/160C", 1.5, 2, 25, 24, 23.5, 22, 20.5, 18, 14),
            _f("F 32/160B", 2.2, 3, 31, 30, 29, 28, 26, 23.5, 20.5, 17),
            _f("F 32/160A", 3, 4, 38, 37, 36, 35, 33.5, 31.5, 30, 27.5, 24),
        ),
    ),
    Familia(
        "F 32/200", 50, 32, 0.55,
        (0, 6, 9, 12, 15, 18, 21, 24, 27, 30),
        (0, 100, 150, 200, 250, 300, 350, 400, 450, 500),
        (
            _f("F 32/200C", 4, 5.5, 46, 44, 43, 41.5, 40, 38, 36, 34, 31.5),
            _f("F 32/200B", 5.5, 7.5, 52, 51, 50.5, 49, 47, 45, 43, 41, 38.5, 36),
            _f("F 32/200A", 7.5, 10, 60, 57, 56.5, 56, 55, 53.5, 52, 50, 47, 44),
        ),
    ),
    Familia(
        "F 32/200H", 50, 32, 0.535,
        (0, 6, 9, 12, 15, 18, 19.2),
        (0, 100, 150, 200, 250, 300, 320),
        (
            _f("F 32/200BH", 3, 4, 47, 45, 44.5, 43, 40.5, 37),
            _f("F 32/200AH", 4, 5.5, 57, 55, 54, 52.5, 50, 46, 44),
        ),
    ),
    Familia(
        "F 32/250", 50, 32, 0.485,
        (0, 6, 9, 12, 15, 18, 21, 24, 27, 30),
        (0, 100, 150, 200, 250, 300, 350, 400, 450, 500),
        (
            _f("F 32/250C", 9.2, 12.5, 76, 75, 74.5, 73, 71.5, 69.5, 67, 64, 60),
            _f("F 32/250B", 11, 15, 88, 87, 86, 85, 83, 81, 79, 76.5, 73.5, 70),
            # la tabla resumen le da 550 l/min de caudal máximo; la de detalle,
            # que es la que trae la curva, termina en 500 con los mismos 80 m
            _f("F 32/250A", 15, 20, 98, 97, 96, 95, 93, 91, 89, 86.5, 83.5, 80),
        ),
    ),
    Familia(
        "F 40/125", 65, 40, 0.69,
        (0, 6, 12, 18, 24, 30, 33, 36, 39, 42),
        (0, 100, 200, 300, 400, 500, 550, 600, 650, 700),
        (
            _f("F 40/125C", 1.1, 1.5, 16, 16, 15.5, 14, 11.5, 8, 6),
            _f("F 40/125B", 1.5, 2, 20.5, 20.5, 19.8, 18.5, 16, 12.8, 11, 9),
            _f("F 40/125A", 2.2, 3, 26, 26, 25.5, 24, 22, 18.5, 17, 14.5, 12.5, 10),
        ),
    ),
    Familia(
        "F 40/160", 65, 40, 0.68,
        (0, 6, 9, 12, 15, 18, 24, 30, 36, 42),
        (0, 100, 150, 200, 250, 300, 400, 500, 600, 700),
        (
            _f("F 40/160C", 2.2, 3, 27, 27, 26.5, 26, 25.5, 25, 22.5, 19, 14),
            _f("F 40/160B", 3, 4, 32, 32, 31.5, 31, 30.5, 30, 27.5, 24, 20),
            _f("F 40/160A", 4, 5.5, 38, 38, 37.8, 37, 36.5, 36, 33.5, 30, 26, 20),
        ),
    ),
    Familia(
        "F 40/200", 65, 40, 0.64,
        (0, 6, 9, 12, 15, 18, 24, 30, 36, 42),
        (0, 100, 150, 200, 250, 300, 400, 500, 600, 700),
        (
            _f("F 40/200B", 5.5, 7.5, 48, 47, 46.5, 46, 45.5, 44.5, 42, 38, 34, 28),
            _f("F 40/200A", 7.5, 10, 56, 55, 55, 55, 54.5, 54, 52.5, 49.5, 46, 41),
        ),
    ),
    Familia(
        "F 40/250", 65, 40, 0.53,
        (0, 6, 9, 12, 15, 18, 24, 30, 36, 42),
        (0, 100, 150, 200, 250, 300, 400, 500, 600, 700),
        (
            _f("F 40/250C", 9.2, 12.5, 64, 64, 63.5, 63, 62.5, 62, 60, 56.5, 52.5, 47),
            _f("F 40/250B", 11, 15, 71, 71, 70.5, 70, 69.5, 69, 67, 64, 60, 55),
            _f("F 40/250A", 15, 20, 88, 88, 87.5, 87, 86.5, 86, 84, 81, 77, 72),
        ),
    ),
    Familia(
        "F 50/125", 65, 50, 0.75,
        (0, 18, 24, 30, 36, 42, 48, 54, 60, 66, 72),
        (0, 300, 400, 500, 600, 700, 800, 900, 1000, 1100, 1200),
        (
            _f("F 50/125C", 2.2, 3, 18.5, 17.5, 17, 16, 15, 14, 12.5, 10.5, 8.5, 6),
            _f("F 50/125B", 3, 4,
               21.5, 20.7, 20, 19.5, 18.8, 17.8, 16.5, 15, 13.5, 11.2, 9),
            _f("F 50/125A", 4, 5.5,
               24.5, 23.5, 23, 22.5, 21.8, 20.8, 19.5, 18.3, 16.8, 15, 13),
        ),
    ),
    Familia(
        "F 50/160", 65, 50, 0.72,
        (0, 18, 24, 30, 36, 42, 48, 54, 60, 66, 72, 81),
        (0, 300, 400, 500, 600, 700, 800, 900, 1000, 1100, 1200, 1350),
        (
            _f("F 50/160C", 4, 5.5, 27, 27, 26.5, 25, 24.5, 23, 20, 18.5, 16),
            _f("F 50/160B", 5.5, 7.5,
               33, 32, 31.7, 31, 30, 29, 27.4, 25.7, 23.5, 21, 18),
            _f("F 50/160A", 7.5, 10,
               38, 37.5, 37, 36.5, 36, 35, 33.7, 32, 30.2, 28, 25, 20),
        ),
    ),
    Familia(
        "F 50/200", 65, 50, 0.70,
        (24, 36, 48, 60, 72, 84, 96, 102, 108),
        (400, 600, 800, 1000, 1200, 1400, 1600, 1700, 1800),
        (
            _f("F 50/200C", 11, 15, 44, 44, 44, 42, 39, 36, 33, 30),
            _f("F 50/200B", 15, 20, 52, 52, 52, 50, 47, 44, 40, 38),
            _f("F 50/200A", 18.5, 25, 61, 61, 60.5, 60, 57, 54, 50, 48, 45),
            _f("F 50/200AR", 22, 30, 69, 69, 68.5, 68, 65, 62, 58, 56, 53),
        ),
    ),
    Familia(
        # el gráfico lleva dos rendimientos impresos, 60.7% y 60%: se guarda el
        # mayor, que es lo que dice ser, el máximo de la familia
        "F 50/250", 65, 50, 0.607,
        (0, 18, 24, 30, 36, 42, 48, 54, 60),
        (0, 300, 400, 500, 600, 700, 800, 900, 1000),
        (
            _f("F 50/250D", 9.2, 12.5, 51, 50.5, 49.5, 48, 45.5, 43, 40, 37),
            _f("F 50/250C", 11, 15, 59, 59, 58, 56.5, 55, 53, 50, 47, 43),
            _f("F 50/250B", 15, 20, 72, 72, 71, 70, 69, 67, 65, 62, 59),
            _f("F 50/250A", 18.5, 25, 85, 85, 84, 83, 82, 80, 78, 76, 73),
            _f("F 50/250AR", 22, 30, 95, 95, 94, 93, 92, 90, 88, 86, 83),
        ),
    ),
    Familia(
        "F 65/125", 80, 65, 0.81,
        (0, 36, 48, 60, 72, 84, 96, 108, 120, 132),
        (0, 600, 800, 1000, 1200, 1400, 1600, 1800, 2000, 2200),
        (
            _f("F 65/125C", 4, 5.5, 16, 16, 16, 15.5, 14.5, 13.5, 12.5, 11),
            _f("F 65/125B", 5.5, 7.5, 18, 18, 18, 18, 17, 16.5, 15.5, 14.5, 13),
            _f("F 65/125A", 7.5, 10, 23, 23, 23, 23, 22.5, 22.5, 22, 21, 19.5, 18),
        ),
    ),
    Familia(
        "F 65/160", 80, 65, 0.81,
        (0, 36, 48, 60, 72, 84, 96, 108, 120, 132, 144),
        (0, 600, 800, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2400),
        (
            _f("F 65/160C", 9.2, 12.5, 32, 32, 32, 32, 32, 30, 29, 27, 25, 22),
            _f("F 65/160B", 11, 15,
               37, 36.5, 36.5, 36, 35.5, 34, 33, 31, 29, 26, 23),
            _f("F 65/160A", 15, 20,
               41, 40.5, 40.5, 40, 39.5, 39, 37.5, 36, 34, 31, 28),
        ),
    ),
    Familia(
        "F 65/200", 80, 65, 0.82,
        (12, 36, 48, 60, 72, 84, 96, 108, 120, 132, 144, 150, 156),
        (200, 600, 800, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2400, 2500, 2600),
        (
            _f("F 65/200B", 15, 20,
               44, 43.5, 43.3, 43, 42.5, 41.5, 40, 38.5, 36.5, 34, 30.5),
            # la tabla resumen le da 2600 l/min; la de detalle termina en 2500,
            # con los mismos 36.5 m
            _f("F 65/200A", 18.5, 25,
               50, 50, 50, 49.5, 49, 48, 46.5, 45, 43, 41, 38, 36.5),
            _f("F 65/200AR", 22, 30,
               57, 57, 57, 56, 55.5, 54.5, 53.5, 52, 50, 48, 45.5, 43.5, 42),
        ),
    ),
    Familia(
        "F 65/250", 80, 65, 0.73,
        (24, 40, 60, 80, 100, 120, 141, 150, 156),
        (400, 667, 1000, 1333, 1667, 2000, 2350, 2500, 2600),
        (
            _f("F 65/250C", 30, 40, 76, 76, 75.5, 72.5, 68, 61.5, 53),
            _f("F 65/250B", 37, 50, 87, 87, 86, 84, 80, 74, 66.5, 62),
            _f("F 65/250A", 45, 60, 95, 95, 94, 92, 88, 82.5, 75, 71, 68),
        ),
    ),
    Familia(
        "F 80/160", 100, 80, 0.84,
        (0, 30, 60, 90, 120, 150, 180, 210, 240),
        (0, 500, 1000, 1500, 2000, 2500, 3000, 3500, 4000),
        (
            _f("F 80/160D", 11, 15, 25, 25, 25, 24.5, 23.5, 21, 18, 14.5, 10),
            _f("F 80/160C", 15, 20, 30, 30, 30, 29.5, 28.5, 26, 23, 19.5, 15),
            _f("F 80/160B", 18.5, 25, 35, 35, 35, 34.5, 33.5, 31, 28.5, 24.5, 20),
            _f("F 80/160A", 22, 30, 40, 40, 40, 39.5, 38.5, 36, 33, 29.5, 25),
        ),
    ),
    Familia(
        "F 80/200", 100, 80, 0.82,
        (30, 50, 100, 150, 200, 219, 234),
        (500, 833, 1667, 2500, 3333, 3650, 3900),
        (
            _f("F 80/200B", 30, 40, 56, 56, 54, 49, 41, 34.5),
            _f("F 80/200A", 37, 50, 62, 62, 61, 57, 50, 45.5, 40),
        ),
    ),
    Familia(
        # las dos curvas suben antes de bajar: el máximo no está en el cierre
        "F 80/250", 100, 80, 0.77,
        (36, 50, 100, 150, 200, 216, 234),
        (600, 833, 1667, 2500, 3333, 3600, 3900),
        (
            _f("F 80/250B", 45, 60, 77, 77.5, 76, 70.5, 58.5, 54),
            _f("F 80/250A", 55, 75, 88.5, 89.5, 89, 83, 72, 68, 60),
        ),
    ),
    Familia(
        "F 100/160", 125, 100, 0.80,
        (60, 90, 120, 150, 180, 210, 240, 270, 300, 312, 330),
        (1000, 1500, 2000, 2500, 3000, 3500, 4000, 4500, 5000, 5200, 5500),
        (
            _f("F 100/160A", 22, 30,
               38, 37, 36, 34, 32, 30, 27.5, 24.5, 21, 20, 17.5),
        ),
    ),
    Familia(
        "F 100/200", 125, 100, 0.81,
        (0, 50, 96, 150, 180, 210, 240, 279, 294, 300, 315),
        (0, 833, 1600, 2500, 3000, 3500, 4000, 4650, 4900, 5000, 5250),
        (
            _f("F 100/200C", 30, 40, 51, 51, 50, 47, 44, 40.5, 35.5, 28),
            _f("F 100/200B", 37, 50, 57, 57, 56, 53, 50.5, 47, 42.5, 36, 33),
            _f("F 100/200A", 45, 60,
               63, 63, 62.5, 60, 58, 55, 51.5, 45, 42.5, 41.5, 38),
        ),
    ),
    Familia(
        "F 100/250", 125, 100, 0.80,
        (48, 96, 150, 180, 210, 240, 300, 309, 345),
        (800, 1600, 2500, 3000, 3500, 4000, 5000, 5150, 5750),
        (
            _f("F 100/250B", 55, 75, 75, 75, 73, 71, 68, 64, 50.5, 48),
            _f("F 100/250A", 75, 100, 89, 89, 87.5, 86, 83.5, 80.5, 70, 68, 58),
        ),
    ),
)


# ---------------------------------------------------------------------------
# De la tabla a las curvas
# ---------------------------------------------------------------------------


def ficha_de(familia: Familia, modelo: Modelo) -> str:
    """La línea que identifica la bomba en la interfaz."""
    partes = [
        f"Pedrollo {modelo.nombre}",
        f"{modelo.kw:g} kW ({modelo.hp:g} HP)",
        f"{RPM} min⁻¹",
        f"DN {familia.dn_aspiracion}/{familia.dn_impulsion}",
        f"η máx. de la familia {familia.nombre}: {familia.rendimiento_max * 100:g} %",
    ]
    if modelo.nombre in MONOFASICAS:
        partes.append("hay versión monofásica 220 V (Fm)")
    return " · ".join(partes)


def curva_de(familia: Familia, modelo: Modelo) -> CurvaBomba:
    """La `CurvaBomba` de un modelo, con el caudal ya en m³/s."""
    puntos = [
        (familia.q_lmin[i] / 60000.0, float(h))
        for i, h in enumerate(modelo.alturas)
    ]
    return CurvaBomba(
        puntos=puntos,
        nombre=modelo.nombre,
        ficha=ficha_de(familia, modelo),
        potencia_kw=float(modelo.kw),
        rendimiento_max=float(familia.rendimiento_max),
        fuente=FUENTE,
    )


def curvas() -> List[CurvaBomba]:
    """Las 63 curvas del catálogo, en el orden en que las imprime Pedrollo."""
    return [curva_de(f, m) for f in FAMILIAS for m in f.modelos]


def catalogo() -> CatalogoBombas:
    return CatalogoBombas(bombas=curvas())


def familia_de(nombre_modelo: str) -> Optional[Familia]:
    for f in FAMILIAS:
        for m in f.modelos:
            if m.nombre == nombre_modelo:
                return f
    return None


def por_potencia(kw_max: float) -> List[CurvaBomba]:
    """Las que caben en una acometida de tantos kW. Útil para preseleccionar."""
    return [c for c in curvas() if c.potencia_kw <= kw_max + 1e-9]
