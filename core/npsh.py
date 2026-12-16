"""NPSH disponible y comprobación de cavitación.

El NPSH requerido lo da la ficha de la bomba; el disponible lo pone la
instalación, y es lo único que el proyectista controla:

    NPSHd = h_atm − h_v − z_s − hf_s

con la presión atmosférica y la de vapor expresadas en metros de columna de
agua, `z_s` la altura del eje de la bomba **sobre** el nivel del agua —positiva
cuando la bomba aspira, negativa cuando está ahogada— y `hf_s` la pérdida de
carga en la succión.

Importa aquí y no en un manual porque las dos correcciones que más se olvidan
son locales: la altitud y la temperatura del agua. A 3 000 m.s.n.m. se pierde
más de 3 m de NPSH disponible frente al nivel del mar, y en la selva, con agua a
30 °C, otro medio metro. Una bomba elegida con las tablas al nivel del mar
caviteará en la sierra sin que la ficha tenga la culpa.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

# una sola gravedad para todo el plugin: si la potencia de la bomba usara 9.81 y
# la pérdida de carga 9.80665, dos cálculos del mismo proyecto no cuadrarían
from .hidraulica import G, RHO   # noqa: F401
from .i18n import tr

#: presión atmosférica al nivel del mar, en pascales
P0 = 101325.0


def presion_atmosferica_kpa(altitud_m: float = 0.0) -> float:
    """Atmósfera estándar internacional (troposfera, hasta 11 000 m)."""
    z = max(0.0, float(altitud_m))
    return P0 * (1.0 - 2.25577e-5 * z) ** 5.25588 / 1000.0


def presion_atmosferica_mca(altitud_m: float = 0.0) -> float:
    return presion_atmosferica_kpa(altitud_m) * 1000.0 / (RHO * G)


def presion_vapor_kpa(temperatura_c: float = 20.0) -> float:
    """Presión de vapor del agua (Tetens, la misma fórmula que la FAO-56).

    Se usa la de la FAO y no una tabla de vapor a propósito: es la que aparece
    en el cálculo de la ETo, así que el proyectista de riego ya la conoce y
    puede comprobarla. Entre 0 y 50 °C se aparta menos del 0.1% de las tablas.
    """
    t = float(temperatura_c)
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def presion_vapor_mca(temperatura_c: float = 20.0) -> float:
    return presion_vapor_kpa(temperatura_c) * 1000.0 / (RHO * G)


def atmosfera_de(red) -> tuple:
    """(presión atmosférica, presión de vapor manométrica), en m, del sitio.

    La altitud es la cota de la fuente de la red, la misma que usa el NPSH, y
    la temperatura la del agua del proyecto. A nivel del mar y 20 °C,
    (10.33, −10.09); a 3 000 m, (7.15, −6.91): la columna se separa antes.
    """
    altitud = 0.0
    try:
        fuentes = red.fuentes()
        if fuentes and fuentes[0].cota:
            altitud = max(0.0, min(6000.0, float(fuentes[0].cota)))
    except (AttributeError, TypeError, ValueError):
        altitud = 0.0
    t = getattr(getattr(red, "parametros", None), "temperatura_agua", 20.0)
    try:
        t = float(t)
    except (TypeError, ValueError):
        t = 20.0
    p_atm = presion_atmosferica_mca(altitud)
    return p_atm, -(p_atm - presion_vapor_mca(t))


@dataclass
class Cavitacion:
    """El balance de NPSH de una instalación concreta."""

    npsh_disponible: float = 0.0
    npsh_requerido: float = 0.0
    atmosferica: float = 0.0
    vapor: float = 0.0
    altura_succion: float = 0.0
    perdida_succion: float = 0.0
    altitud: float = 0.0
    temperatura: float = 20.0
    caudal_m3s: float = 0.0
    mensajes: List[str] = field(default_factory=list)

    @property
    def margen(self) -> float:
        """Metros de sobra. Negativo significa cavitación."""
        return self.npsh_disponible - self.npsh_requerido

    @property
    def hay_dato(self) -> bool:
        return self.npsh_requerido > 0

    @property
    def veredicto(self) -> str:
        if not self.hay_dato:
            return "sin_dato"
        if self.margen < 0:
            return "cavita"
        if self.margen < max(0.5, 0.3 * self.npsh_requerido):
            return "justo"
        return "ok"

    def desglose(self) -> List[str]:
        """Cómo se llegó al NPSH disponible, término a término."""
        return [
            tr("Presión atmosférica a {altitud:.0f} m.s.n.m.: +{atmosferica:.2f} m").format(altitud=self.altitud, atmosferica=self.atmosferica),
            tr("Presión de vapor del agua a {temperatura:.0f} °C: −{vapor:.2f} m").format(temperatura=self.temperatura, vapor=self.vapor),
            tr("Altura de aspiración (eje sobre el nivel del agua): {altura_succion:+.2f} m").format(altura_succion=-self.altura_succion),
            tr("Pérdida de carga en la succión: −{perdida_succion:.2f} m").format(perdida_succion=self.perdida_succion),
            f"NPSH disponible: {self.npsh_disponible:.2f} m",
        ]


def npsh_disponible(
    altura_succion_m: float = 0.0,
    perdida_succion_m: float = 0.0,
    altitud_m: float = 0.0,
    temperatura_c: float = 20.0,
) -> float:
    """NPSHd en metros. `altura_succion_m` positiva si la bomba aspira."""
    return (
        presion_atmosferica_mca(altitud_m)
        - presion_vapor_mca(temperatura_c)
        - float(altura_succion_m)
        - abs(float(perdida_succion_m))
    )


def comprobar(
    npshr_m: float,
    altura_succion_m: float = 0.0,
    perdida_succion_m: float = 0.0,
    altitud_m: float = 0.0,
    temperatura_c: float = 20.0,
    caudal_m3s: float = 0.0,
) -> Cavitacion:
    """Compara el NPSH requerido con el disponible y explica el resultado."""
    res = Cavitacion(
        npsh_requerido=max(0.0, float(npshr_m or 0.0)),
        atmosferica=presion_atmosferica_mca(altitud_m),
        vapor=presion_vapor_mca(temperatura_c),
        altura_succion=float(altura_succion_m),
        perdida_succion=abs(float(perdida_succion_m)),
        altitud=float(altitud_m),
        temperatura=float(temperatura_c),
        caudal_m3s=float(caudal_m3s),
    )
    res.npsh_disponible = (
        res.atmosferica - res.vapor - res.altura_succion - res.perdida_succion
    )

    if not res.hay_dato:
        res.mensajes.append(
            tr("La ficha no trae el NPSH requerido, así que no se puede comprobar la cavitación. El disponible en esta instalación es {res_npsh_disponibl:.2f} m.").format(res_npsh_disponibl=res.npsh_disponible)
        )
        return res

    if res.veredicto == "cavita":
        res.mensajes.append(
            tr("CAVITA: el NPSH disponible ({res_npsh_disponibl:.2f} m) no llega al requerido ({res_npsh_requerido:.2f} m); faltan {res_margen:.2f} m. Baje la bomba, acorte o engorde la succión, o elija un modelo con menos NPSHr.").format(res_npsh_disponibl=res.npsh_disponible, res_npsh_requerido=res.npsh_requerido, res_margen=-res.margen)
        )
    elif res.veredicto == "justo":
        res.mensajes.append(
            tr("Margen justo: {res_margen:.2f} m entre el NPSH disponible ({res_npsh_disponibl:.2f} m) y el requerido ({res_npsh_requerido:.2f} m). Se recomienda dejar al menos 0.5 m, o un 30% del requerido, porque el NPSHr de catálogo corresponde a una caída del 3% de la altura: ahí la bomba ya está cavitando un poco.").format(res_margen=res.margen, res_npsh_disponibl=res.npsh_disponible, res_npsh_requerido=res.npsh_requerido)
        )
    else:
        res.mensajes.append(
            tr("NPSH correcto: {res_npsh_disponibl:.2f} m disponibles frente a {res_npsh_requerido:.2f} m requeridos ({res_margen:+.2f} m de margen).").format(res_npsh_disponibl=res.npsh_disponible, res_npsh_requerido=res.npsh_requerido, res_margen=res.margen)
        )

    if res.altitud >= 1500:
        res.mensajes.append(
            tr("A {res_altitud:.0f} m.s.n.m. la presión atmosférica aporta solo {res_atmosferica:.2f} m, frente a {presion_atmosferic:.2f} m al nivel del mar.").format(res_altitud=res.altitud, res_atmosferica=res.atmosferica, presion_atmosferic=presion_atmosferica_mca(0))
        )
    if res.temperatura >= 28:
        res.mensajes.append(
            tr("Con el agua a {res_temperatura:.0f} °C la presión de vapor descuenta {res_vapor:.2f} m; a 20 °C serían {presion_vapor_mca:.2f} m.").format(res_temperatura=res.temperatura, res_vapor=res.vapor, presion_vapor_mca=presion_vapor_mca(20))
        )
    return res


def altura_maxima_de_aspiracion(
    npshr_m: float,
    perdida_succion_m: float = 0.0,
    altitud_m: float = 0.0,
    temperatura_c: float = 20.0,
    margen_m: float = 0.5,
) -> float:
    """Hasta dónde puede subir el eje sobre el agua sin cavitar, en metros.

    Es la pregunta que se hace en campo —«¿a qué altura la pongo?»— y sale de
    despejar la misma ecuación.
    """
    return (
        presion_atmosferica_mca(altitud_m)
        - presion_vapor_mca(temperatura_c)
        - abs(float(perdida_succion_m))
        - max(0.0, float(npshr_m or 0.0))
        - max(0.0, float(margen_m))
    )


def npshr_en(curva, caudal_m3s: float, velocidad: float = 1.0) -> Optional[float]:
    """NPSHr de la curva en ese caudal, o None si la ficha no lo trae."""
    if curva is None or not getattr(curva, "npshr", None):
        return None
    return curva.npsh_requerido(caudal_m3s, velocidad)
