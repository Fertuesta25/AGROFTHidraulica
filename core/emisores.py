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
    p_min = nodo.presion if nodo.presion_min_lat is None else min(nodo.presion, nodo.presion_min_lat)
    p_max = nodo.presion if nodo.presion_max_lat is None else max(nodo.presion, nodo.presion_max_lat)
    if e.p_min_mca > 0 and p_min < e.p_min_mca - TOLERANCIA_M:
        return BAJO
    if e.p_max_mca > 0 and p_max > e.p_max_mca + TOLERANCIA_M:
        return SOBRE
    return EN_RANGO


def presion_minima(nodo) -> float:
    """La presión más baja del nodo; en un lateral equivalente, la del lateral."""
    if nodo.presion_min_lat is None:
        return nodo.presion
    return min(nodo.presion, nodo.presion_min_lat)


def presion_maxima(nodo) -> float:
    if nodo.presion_max_lat is None:
        return nodo.presion
    return max(nodo.presion, nodo.presion_max_lat)


def perfil_laterales_equivalentes(red: Red, puntos: int = 60) -> int:
    """Presión mínima y máxima a lo largo de cada lateral equivalente.

    El modelo da la presión a la entrada y al final. Por el camino, con salida
    uniforme el caudal baja linealmente y la pérdida acumulada hasta la
    fracción x del largo es hf·(1 − (1 − x)^(m+1)); la cota se toma lineal
    entre los dos extremos. De ahí

        P(x) = P_entrada + (z_entrada − z(x)) − hf·(1 − (1 − x)^(m+1))

    que en un lateral cuesta abajo tiene su mínimo a mitad de camino. Con
    Darcy-Weisbach no hay un m fijo (el factor de fricción cambia con el
    Reynolds, que baja a lo largo del lateral) y la forma de la curva se saca sumando la fórmula trozo a trozo. Devuelve
    cuántos laterales se perfilaron.
    """
    hechos = 0
    for t in red.tramos.values():
        valores = presiones_equivalente(red, t, puntos)
        if not valores:
            continue
        b = red.nodos[t.nodo_fin]
        b.presion_min_lat = min(p for _x, _z, p in valores)
        b.presion_max_lat = max(p for _x, _z, p in valores)
        hechos += 1
    return hechos


def presiones_equivalente(red: Red, t, puntos: int) -> Optional[List[tuple]]:
    """[(fracción del largo, cota, presión)] en x = i/puntos, i = 1…puntos, a lo
    largo de un lateral equivalente ya calculado. None si el tramo no lo es o
    falta el cálculo. La fórmula está en `perfil_laterales_equivalentes`."""
    from .hidraulica import exponente_caudal

    if not t.factor_salidas or t.factor_salidas >= 1.0 or t.hf is None or puntos < 1:
        return None
    a, b = red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)
    if a is None or b is None or b.presion is None:
        return None
    # se parte de la CARGA a la entrada, no de la presión: en un reservorio
    # la presión del nodo es cero y la carga es el nivel del agua
    h_in = a.carga if a.carga is not None else (
        (a.presion + a.cota) if a.presion is not None else None)
    if h_in is None:
        return None
    metodo = red.parametros.metodo_perdida
    m = exponente_caudal(metodo)
    # la cota del final se deduce de su carga y su presión, que es la que
    # usó el motor; la de la entrada, del nodo
    z_fin = (b.carga - b.presion) if b.carga is not None else b.cota
    hf = max(0.0, h_in - (b.carga if b.carga is not None else b.presion + b.cota))
    forma = _forma_darcy(t, puntos) if metodo == "DW" else None
    valores = []
    for i in range(1, puntos + 1):
        x = i / puntos
        z = a.cota + (z_fin - a.cota) * x
        g = forma[i - 1] if forma else 1.0 - (1.0 - x) ** (m + 1.0)
        valores.append((x, z, h_in - z - hf * g))
    return valores


def _forma_darcy(tramo, puntos: int) -> Optional[List[float]]:
    """Fracción de la pérdida acumulada en x = i/puntos, con Darcy-Weisbach.

    El caudal baja linealmente de Q a 0; cada trozo pierde con su caudal medio.
    None si falta el caudal o la tubería (se usa entonces el exponente fijo).

    La forma solo depende del caudal (por el Reynolds), del diámetro y de la
    rugosidad, y los laterales de una subunidad llevan casi el mismo caudal: se
    guarda con el caudal redondeado a cuatro cifras. Calcularla de nuevo para
    cada uno de los 2 752 laterales de un caso real se comía 5 s por cálculo.
    """
    tub, q = tramo.tuberia, abs(tramo.caudal_m3s or 0.0)
    if tub is None or q <= 0 or tub.di_m <= 0:
        return None
    clave = (float(f"{q:.4g}"), tub.di_m, tub.rug_mm, int(puntos))
    forma = _FORMAS.get(clave)
    if forma is None:
        if len(_FORMAS) > 20000:
            _FORMAS.clear()
        forma = _FORMAS[clave] = _forma_darcy_calculo(*clave)
    return list(forma) if forma is not None else None


_FORMAS: Dict[tuple, Optional[tuple]] = {}


def _forma_darcy_calculo(q: float, di_m: float, rug_mm: float, puntos: int):
    from .hidraulica import hf_darcy_weisbach

    sub = 8                                  # trozos por punto del perfil
    n = puntos * sub
    dx = 1.0 / n
    acumulado, total, salida = 0.0, [], []
    for j in range(n):
        q_medio = q * (1.0 - (j + 0.5) * dx)
        acumulado += hf_darcy_weisbach(q_medio, dx, di_m, rug_mm)
        total.append(acumulado)
    if acumulado <= 0:
        return None
    for i in range(1, puntos + 1):
        salida.append(total[i * sub - 1] / acumulado)
    return tuple(salida)


def pct_nominal(nodo) -> Optional[float]:
    """Caudal entregado como porcentaje del nominal."""
    if nodo.tipo != TipoNodo.EMISOR or nodo.emisor is None:
        return None
    if nodo.caudal_emitido_m3s is None or nodo.emisor.q_nom_lh <= 0:
        return None
    # el emisor del nodo ya está escalado a sus n emisores: la razón es la misma
    return 100.0 * nodo.caudal_emitido_lh / nodo.emisor.q_nom_lh


def n_emisores(nodo) -> int:
    """Emisores reales que representa el nodo (1 si no se agruparon)."""
    try:
        return max(1, int(getattr(nodo, "n_emisores", 1) or 1))
    except (TypeError, ValueError):
        return 1


def caudal_por_emisor_lh(nodo) -> Optional[float]:
    """El caudal de UN emisor del nodo, en L/h."""
    if nodo.caudal_emitido_m3s is None:
        return None
    return nodo.caudal_emitido_lh / n_emisores(nodo)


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
        r.cuenta[est] += n_emisores(n)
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
    return uniformidad_de(red.emisores(), emisores_por_planta)


def uniformidad_de(nodos, emisores_por_planta: int = 1) -> Optional[Uniformidad]:
    """La misma UE sobre un grupo de nodos: la de una subunidad, por ejemplo."""
    caudales = []
    cvs = set()
    for n in nodos:
        if n.tipo != TipoNodo.EMISOR:
            continue
        e = n.emisor
        if e is None or n.caudal_emitido_m3s is None:
            continue
        if (e.tipo or "").lower() not in TIPOS_LOCALIZADO:
            continue
        caudales.append((n.caudal_emitido_lh / n_emisores(n), n_emisores(n)))
        cvs.add(round(max(0.0, e.cv), 4))
    if not caudales:
        return None
    total = sum(peso for _q, peso in caudales)
    q_med = sum(q * peso for q, peso in caudales) / total
    if q_med <= 0:
        return None
    q_min = min(q for q, _p in caudales)
    cv = max(cvs) if cvs else 0.0
    n = max(1, int(emisores_por_planta or 1))
    factor = 1.0 - 1.27 * cv / math.sqrt(n)
    return Uniformidad(
        ue=100.0 * factor * q_min / q_med,
        cv=cv,
        n=n,
        q_min_lh=q_min,
        q_med_lh=q_med,
        emisores=total,
        varios_cv=len(cvs) > 1,
    )
