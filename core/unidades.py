"""Conversión de unidades para los datos que vienen de una ficha técnica.

Las fichas de bomba no vienen en las unidades del modelo. Un fabricante europeo
da el caudal en m³/h y la altura en bar; uno americano, en gpm y pies; y la
norma peruana, en L/s y metros. Teclear la ficha convirtiendo a mano es
exactamente donde se cuelan los errores, así que la conversión se hace aquí.

Todo se guarda internamente en SI —caudal en m³/s y altura en metros de columna
de agua— porque es lo que usan el solver y el .INP.

Las equivalencias de presión se derivan de la misma `G` que usa el resto del
plugin, no de una constante copiada: así 1 bar son los mismos metros aquí que en
el cálculo hidráulico.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

# una sola gravedad para todo el plugin: si la potencia de la bomba usara 9.81 y
# la pérdida de carga 9.80665, dos cálculos del mismo proyecto no cuadrarían
from .hidraulica import G, RHO   # noqa: F401

#: metros de columna de agua por pascal
MCA_POR_PA = 1.0 / (RHO * G)

GALON_US_M3 = 3.785411784e-3
PIE_M = 0.3048
PSI_PA = 6894.757293168

#: unidad -> factor por el que hay que multiplicar para llegar a m³/s
CAUDAL: Dict[str, float] = {
    "L/s": 1.0e-3,
    "m³/h": 1.0 / 3600.0,
    "L/min": 1.0e-3 / 60.0,
    "L/h": 1.0e-3 / 3600.0,
    "gpm (US)": GALON_US_M3 / 60.0,
    "m³/s": 1.0,
}

#: unidad -> factor por el que hay que multiplicar para llegar a metros
ALTURA: Dict[str, float] = {
    "m": 1.0,
    "bar": 1.0e5 * MCA_POR_PA,
    "kPa": 1.0e3 * MCA_POR_PA,
    "mca": 1.0,
    "psi": PSI_PA * MCA_POR_PA,
    "pies": PIE_M,
}

#: unidad -> factor para llegar a metros (longitudes: NPSH, desniveles)
LONGITUD: Dict[str, float] = {
    "m": 1.0,
    "pies": PIE_M,
}


def nombres(tabla: Dict[str, float]) -> List[str]:
    return list(tabla)


def a_si(valor: float, unidad: str, tabla: Dict[str, float]) -> float:
    """Pasa un valor de la unidad indicada a la del sistema internacional."""
    return float(valor) * tabla.get(unidad, 1.0)


def desde_si(valor: float, unidad: str, tabla: Dict[str, float]) -> float:
    """Pasa un valor en SI a la unidad indicada."""
    factor = tabla.get(unidad, 1.0)
    return float(valor) / factor if factor else float(valor)


def convertir(valor: float, origen: str, destino: str, tabla: Dict[str, float]) -> float:
    return desde_si(a_si(valor, origen, tabla), destino, tabla)


def par_a_si(
    q: float, h: float, unidad_q: str, unidad_h: str
) -> Tuple[float, float]:
    """Un punto (caudal, altura) de la ficha, en m³/s y metros."""
    return a_si(q, unidad_q, CAUDAL), a_si(h, unidad_h, ALTURA)


def leer_numero(texto: str) -> float:
    """Número escrito como se escribe en una ficha: coma o punto decimal.

    Un fabricante escribe «12,5» y otro «12.5»; y las tablas pegadas desde Excel
    traen el separador de miles del sistema. Rechazar «12,5» por no ser un float
    de Python sería trasladarle al usuario un problema que no es suyo.
    """
    t = (texto or "").strip().replace(" ", "").replace(" ", "")
    if not t:
        raise ValueError("vacío")
    if "," in t and "." in t:
        # el último separador que aparece es el decimal
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    return float(t)
