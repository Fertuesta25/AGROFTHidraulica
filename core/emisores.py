"""Cómo trabaja cada emisor: su estado frente a su banda de presión y la
uniformidad de emisión de la subunidad.

Puro Python: no importa nada de QGIS.

**Estado.** Todo emisor tiene una banda de presión de trabajo, [P mín, P máx].
Por debajo, un autocompensante deja de regular y el caudal cae; por encima, la
regulación ya no está garantizada y la membrana trabaja forzada. En un emisor
normal (no autocompensante) la banda es la del fabricante: fuera de ella el
caudal se aleja del de catálogo y el tamaño de gota cambia. Se clasifica cada
emisor en «bajo mínimo», «en rango» o «sobre máximo», y se calcula qué
porcentaje de su caudal nominal entrega de verdad.

**Uniformidad de emisión.** Con autocompensantes, el coeficiente de
Christiansen hidráulico sale 100 % casi siempre: todos entregan lo mismo porque
para eso están hechos. Lo que manda entonces es la variación de fabricación del
propio emisor, que es la que recoge la fórmula de Keller y Karmeli (1974):

    UE = 100 · (1 − 1.27 · CV / √n) · q_mín / q_medio

con CV el coeficiente de variación de fabricación, n los emisores que mojan
cada planta y q_mín / q_medio la relación entre el caudal del emisor más
desfavorecido y el medio. Es el valor de diseño que se exige en riego
localizado (más de 90 % excelente, 80 a 90 % bueno, 70 a 80 % aceptable).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .red import Red, TipoNodo

BAJO = "bajo mínimo"
EN_RANGO = "en rango"
SOBRE = "sobre máximo"
ESTADOS = (BAJO, EN_RANGO, SOBRE)

#: Holgura para no marcar un emisor por centésimas de metro.
TOLERANCIA_M = 0.05

#: Tipos de emisor a los que se aplica la uniformidad de Keller y Karmeli. En
#: aspersión la uniformidad es la de la superficie mojada (CU de Christiansen
#: con pluviómetros), que no sale de aquí.
TIPOS_LOCALIZADO = ("gotero", "microaspersor")


def estado(nodo) -> Optional[str]:
    """«bajo mínimo», «en rango» o «sobre máximo»; None si no aplica."""
    if nodo.tipo != TipoNodo.EMISOR or nodo.emisor is None or nodo.presion is None:
        return None
    e = nodo.emisor
    if e.p_min_mca > 0 and nodo.presion < e.p_min_mca - TOLERANCIA_M:
        return BAJO
    if e.p_max_mca > 0 and nodo.presion > e.p_max_mca + TOLERANCIA_M:
        return SOBRE
    return EN_RANGO


def pct_nominal(nodo) -> Optional[float]:
    """Caudal entregado como porcentaje del nominal."""
    if nodo.tipo != TipoNodo.EMISOR or nodo.emisor is None:
        return None
    if nodo.caudal_emitido_m3s is None or nodo.emisor.q_nom_lh <= 0:
        return None
    return 100.0 * nodo.caudal_emitido_lh / nodo.emisor.q_nom_lh


@dataclass
class ResumenEstados:
    cuenta: Dict[str, int] = field(default_factory=lambda: {e: 0 for e in ESTADOS})
    ids: Dict[str, List[str]] = field(default_factory=lambda: {e: [] for e in ESTADOS})
    peor_bajo: Optional[tuple] = None      # (id, presión, mínimo)
    peor_sobre: Optional[tuple] = None     # (id, presión, máximo)

    @property
    def total(self) -> int:
        return sum(self.cuenta.values())


def resumir(red: Red) -> ResumenEstados:
    r = ResumenEstados()
    for n in red.emisores():
        est = estado(n)
        if est is None:
            continue
        r.cuenta[est] += 1
        r.ids[est].append(n.id)
        if est == BAJO:
            falta = n.emisor.p_min_mca - n.presion
            if r.peor_bajo is None or falta > r.peor_bajo[3]:
                r.peor_bajo = (n.id, n.presion, n.emisor.p_min_mca, falta)
        elif est == SOBRE:
            sobra = n.presion - n.emisor.p_max_mca
            if r.peor_sobre is None or sobra > r.peor_sobre[3]:
                r.peor_sobre = (n.id, n.presion, n.emisor.p_max_mca, sobra)
    return r


def _muestra(ids, n: int = 6) -> str:
    ids = list(ids)
    return ", ".join(ids[:n]) + (f" (+{len(ids) - n} más)" if len(ids) > n else "")


def mensaje_sobre_maximo(r: ResumenEstados) -> Optional[str]:
    if not r.cuenta[SOBRE]:
        return None
    nid, p, pmax, _ = r.peor_sobre
    return (
        f"{r.cuenta[SOBRE]} emisor(es) por encima de su presión máxima; el peor es "
        f"{nid} con {p:.1f} m (máximo {pmax:.1f} m). Fuera de la banda la regulación "
        "no está garantizada y la membrana trabaja forzada: baje la presión de "
        "entrada a la subunidad con una reductora, o parta la subunidad donde el "
        f"desnivel sea mayor. Afectados: {_muestra(r.ids[SOBRE])}."
    )


# ---------------------------------------------------------------------------
# Uniformidad de emisión (Keller y Karmeli)
# ---------------------------------------------------------------------------


@dataclass
class Uniformidad:
    ue: float               # %
    cv: float               # coeficiente de variación de fabricación usado
    n: int                  # emisores por planta
    q_min_lh: float
    q_med_lh: float
    emisores: int
    varios_cv: bool = False

    @property
    def factor_fabricacion(self) -> float:
        return 1.0 - 1.27 * self.cv / math.sqrt(max(1, self.n))

    @property
    def calificacion(self) -> str:
        if self.ue >= 90:
            return "excelente"
        if self.ue >= 80:
            return "buena"
        if self.ue >= 70:
            return "aceptable"
        return "deficiente"


def uniformidad_emision(red: Red, emisores_por_planta: int = 1) -> Optional[Uniformidad]:
    """UE de diseño sobre los emisores de riego localizado ya calculados.

    Si hay modelos con CV distinto se toma el mayor, que es el criterio del
    lado seguro, y se marca `varios_cv`.
    """
    caudales = []
    cvs = set()
    for n in red.emisores():
        e = n.emisor
        if e is None or n.caudal_emitido_m3s is None:
            continue
        if (e.tipo or "").lower() not in TIPOS_LOCALIZADO:
            continue
        caudales.append(n.caudal_emitido_lh)
        cvs.add(round(max(0.0, e.cv), 4))
    if not caudales:
        return None
    q_med = sum(caudales) / len(caudales)
    if q_med <= 0:
        return None
    q_min = min(caudales)
    cv = max(cvs) if cvs else 0.0
    n = max(1, int(emisores_por_planta or 1))
    factor = 1.0 - 1.27 * cv / math.sqrt(n)
    return Uniformidad(
        ue=100.0 * factor * q_min / q_med,
        cv=cv,
        n=n,
        q_min_lh=q_min,
        q_med_lh=q_med,
        emisores=len(caudales),
        varios_cv=len(cvs) > 1,
    )
