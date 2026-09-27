"""Golpe de ariete: una estimación de diseño, no una simulación de transitorios.

Puro Python: no importa nada de QGIS.

Cuando el agua de una conducción se frena de golpe, su energía cinética se
convierte en presión. La sobrepresión depende de lo rápido que se frene
comparado con lo que tarda la onda en ir y volver por la tubería:

* **Cierre rápido** (T < 2L/a): la onda vuelve cuando la maniobra ya terminó y
  la sobrepresión es la máxima posible, la de Joukowsky/Allievi:
  ΔH = a·v/g.
* **Cierre lento** (T ≥ 2L/a): la onda reflejada alivia a tiempo, y vale la de
  Michaud: ΔH = 2·L·v/(g·T).

Dos maniobras se estiman:

* **Parada de la bomba** (un corte de luz). El tiempo de parada no lo decide
  nadie: sale de la inercia del agua frente a la altura de la bomba, por la
  fórmula de Mendiluce, T = C + K·L·v/(g·Hm), que es la de uso corriente en
  proyectos de riego en el Perú y en España.
* **Cierre de una válvula** al final de la conducción, con el tiempo de cierre
  que se indique.

La celeridad `a` sale de Korteweg: a = √(K/ρ) / √(1 + (K/E)·(D/e)). Con el
PVC ronda los 350-450 m/s y con el polietileno, 200-300: por eso las tuberías
plásticas amortiguan tanto el golpe frente al acero (más de 1000 m/s).

Es una estimación del lado seguro para decidir la clase de la tubería y si
hacen falta válvulas de alivio o de aire. Una conducción larga, con perfil
accidentado o con bombas de mucha potencia merece un análisis de transitorios
de verdad.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .presiones import pn_mca
from .red import Red, TipoTramo

G = 9.81
#: Módulo de compresibilidad del agua, Pa (20 °C).
K_AGUA = 2.19e9
#: Densidad del agua, kg/m³ (20 °C).
RHO_AGUA = 998.2

#: Módulo de elasticidad del material de la pared, Pa. Valores de corta
#: duración, que son los que cuentan en un transitorio.
MODULO_ELASTICIDAD: Dict[str, float] = {
    "PVC": 3.0e9,
    "PE 100": 1.1e9,
    "PE 80": 0.8e9,
    "HDPE": 1.0e9,
    "PE RIEGO": 0.3e9,     # polietileno de baja densidad de las mangueras
    "PE": 0.9e9,
    "HG": 2.07e11,         # acero galvanizado
    "ACERO": 2.07e11,
    "FIERRO": 1.0e11,
    "FIBROCEMENTO": 2.4e10,
}

#: Tipos de tramo que forman la conducción principal que se analiza.
TIPOS_CONDUCCION = (TipoTramo.IMPULSION, TipoTramo.MATRIZ)


def modulo_material(material: str) -> Optional[float]:
    """E del material, buscando primero el nombre exacto y luego el prefijo."""
    m = (material or "").strip().upper()
    if m in MODULO_ELASTICIDAD:
        return MODULO_ELASTICIDAD[m]
    for clave in sorted(MODULO_ELASTICIDAD, key=len, reverse=True):
        if m.startswith(clave):
            return MODULO_ELASTICIDAD[clave]
    return None


def relacion_d_e(tub) -> Optional[float]:
    """D/e con el diámetro interior: de la pared, del SDR o de los diámetros."""
    if tub is None or tub.di_mm <= 0:
        return None
    if getattr(tub, "espesor_mm", 0) > 0:
        return tub.di_mm / tub.espesor_mm
    if getattr(tub, "sdr", 0) > 2:
        return tub.sdr - 2.0        # di = de − 2e  →  di/e = SDR − 2
    if tub.de_mm > tub.di_mm:
        return tub.di_mm / ((tub.de_mm - tub.di_mm) / 2.0)
    return None


def celeridad(tub) -> Optional[float]:
    """Celeridad de la onda en la tubería, m/s (Korteweg, pared delgada)."""
    if tub is None:
        return None
    e_mod = modulo_material(tub.material)
    d_e = relacion_d_e(tub)
    if e_mod is None or d_e is None:
        return None
    return math.sqrt(K_AGUA / RHO_AGUA) / math.sqrt(1.0 + (K_AGUA / e_mod) * d_e)


def joukowsky(a: float, dv: float) -> float:
    """Sobrepresión de un cierre rápido, m."""
    return a * abs(dv) / G


def michaud(largo: float, v: float, t: float) -> float:
    """Sobrepresión de un cierre lento, m."""
    if t <= 0:
        return float("inf")
    return 2.0 * largo * abs(v) / (G * t)


def _k_mendiluce(largo: float) -> float:
    if largo < 500.0:
        return 2.0
    if largo < 1500.0:
        return 1.5
    return 1.0


def _c_mendiluce(pendiente: float) -> float:
    """C en función de Hm/L: 1 hasta 0.20, 0.6 en 0.30, 0 desde 0.40."""
    if pendiente <= 0.20:
        return 1.0
    if pendiente <= 0.30:
        return 1.0 - 4.0 * (pendiente - 0.20)
    if pendiente < 0.40:
        return 0.6 - 6.0 * (pendiente - 0.30)
    return 0.0


def tiempo_parada_mendiluce(largo: float, v: float, hm: float) -> float:
    """Tiempo de parada de una bomba, s: T = C + K·L·v/(g·Hm)."""
    if hm <= 0 or largo <= 0:
        return 0.0
    return _c_mendiluce(hm / largo) + _k_mendiluce(largo) * largo * abs(v) / (G * hm)


# ---------------------------------------------------------------------------
# La conducción
# ---------------------------------------------------------------------------


def _hijos(red: Red) -> Dict[str, List[Tuple[str, str]]]:
    """nodo → [(tramo, hijo)] en el sentido del agua."""
    hijos: Dict[str, List[Tuple[str, str]]] = {}
    for nid, enlace in red.arbol().items():
        if enlace is None:
            continue
        padre, tid = enlace
        hijos.setdefault(padre, []).append((tid, nid))
    return hijos


def conduccion(red: Red, desde: str, hijos=None) -> List[str]:
    """Tramos de la conducción principal que sale de `desde`.

    Se sigue, en cada nudo, el tramo de impulsión o de matriz que lleva más
    caudal, hasta que ya no queda ninguno. Es la línea donde un golpe hace
    daño: la que lleva el agua de todo el sistema.
    """
    hijos = hijos if hijos is not None else _hijos(red)
    camino: List[str] = []
    actual = desde
    visitados = {desde}
    while True:
        candidatos = [
            (tid, nid)
            for tid, nid in hijos.get(actual, [])
            if red.tramos[tid].tipo in TIPOS_CONDUCCION
            and red.tramos[tid].tuberia is not None
            and nid not in visitados
        ]
        if not candidatos:
            return camino
        tid, nid = max(candidatos, key=lambda c: abs(red.tramos[c[0]].caudal_m3s or 0.0))
        camino.append(tid)
        visitados.add(nid)
        actual = nid


@dataclass
class EscenarioAriete:
    """Una maniobra sobre una conducción, con su resultado."""

    maniobra: str                  # «parada de bomba P1», «cierre de válvula»
    tramos: List[str]
    largo: float                   # m
    celeridad: float               # m/s, equivalente de la serie
    velocidad: float               # m/s, media ponderada por longitud
    tiempo: float                  # s, de parada o de cierre
    tiempo_critico: float          # s, 2L/a
    sobrepresion: float            # m
    rapido: bool                   # True si T < 2L/a (Joukowsky)
    p_trabajo_max: float           # m, la mayor presión de la conducción en marcha
    p_trabajo_min: float           # m, la menor
    pn_min: Optional[float]        # m, la clase más débil de la conducción
    tramo_debil: str = ""
    altura_bomba: Optional[float] = None
    avisos: List[str] = field(default_factory=list)

    @property
    def p_max(self) -> float:
        return self.p_trabajo_max + self.sobrepresion

    @property
    def p_min(self) -> float:
        return self.p_trabajo_min - self.sobrepresion

    @property
    def excede_pn(self) -> bool:
        return self.pn_min is not None and self.p_max > self.pn_min + 1e-6

    @property
    def depresion_peligrosa(self) -> bool:
        """Por debajo de −8 m el agua se acerca a la tensión de vapor."""
        return self.p_min < -8.0

    @property
    def largo_critico(self) -> float:
        """Hasta dónde llega el golpe completo: Lc = a·T/2."""
        return self.celeridad * self.tiempo / 2.0


def _serie(red: Red, ids: List[str]) -> Optional[Tuple[float, float, float]]:
    """(largo, celeridad equivalente, velocidad media) de una serie de tramos."""
    largo = 0.0
    tiempo_onda = 0.0
    lv = 0.0
    for tid in ids:
        t = red.tramos[tid]
        a = celeridad(t.tuberia)
        if a is None or t.longitud <= 0:
            return None
        largo += t.longitud
        tiempo_onda += t.longitud / a
        lv += t.longitud * abs(t.velocidad or 0.0)
    if largo <= 0 or tiempo_onda <= 0:
        return None
    return largo, largo / tiempo_onda, lv / largo


def _presiones_de(red: Red, ids: List[str]) -> List[float]:
    salida = []
    for tid in ids:
        t = red.tramos[tid]
        for nid in (t.nodo_ini, t.nodo_fin):
            n = red.nodos.get(nid)
            if n is not None and n.presion is not None:
                salida.append(n.presion)
    return salida


def _escenario(red, maniobra, ids, tiempo, altura=None) -> Optional[EscenarioAriete]:
    serie = _serie(red, ids)
    if serie is None:
        return None
    largo, a, v = serie
    t_crit = 2.0 * largo / a
    rapido = tiempo < t_crit
    dh = joukowsky(a, v) if rapido else michaud(largo, v, tiempo)
    presiones = _presiones_de(red, ids) or [0.0]
    debiles = [(pn_mca(red.tramos[tid]), tid) for tid in ids]
    debiles = [(p, tid) for p, tid in debiles if p is not None]
    pn_min, tramo_debil = min(debiles) if debiles else (None, "")
    return EscenarioAriete(
        maniobra=maniobra,
        tramos=list(ids),
        largo=largo,
        celeridad=a,
        velocidad=v,
        tiempo=tiempo,
        tiempo_critico=t_crit,
        sobrepresion=dh,
        rapido=rapido,
        p_trabajo_max=max(presiones),
        p_trabajo_min=min(presiones),
        pn_min=pn_min,
        tramo_debil=tramo_debil,
        altura_bomba=altura,
    )


def analizar(red: Red, tiempo_cierre_valvula: float = 10.0) -> List[EscenarioAriete]:
    """Los escenarios de la red ya calculada.

    Por cada bomba, su parada sobre la conducción que alimenta; por cada
    conducción (salga de una bomba o de un depósito), el cierre de la válvula
    del extremo en `tiempo_cierre_valvula` segundos.
    """
    if not any(t.velocidad for t in red.tramos.values()):
        return []
    hijos = _hijos(red)
    salida: List[EscenarioAriete] = []
    vistas = set()

    for b in red.bombas():
        ids = conduccion(red, b.nodo_fin, hijos)
        if not ids:
            continue
        altura = -(b.hf or 0.0) if b.hf is not None else 0.0
        serie = _serie(red, ids)
        if serie is None:
            continue
        largo, _a, v = serie
        t_parada = tiempo_parada_mendiluce(largo, v, altura)
        if altura > 0:
            esc = _escenario(red, f"parada de la bomba {b.id}", ids, t_parada, altura)
            if esc is not None:
                salida.append(esc)
        vistas.add(tuple(ids))

    for f in red.fuentes():
        ids = conduccion(red, f.id, hijos)
        if ids:
            vistas.add(tuple(ids))

    for ids in sorted(vistas):
        esc = _escenario(red, "cierre de válvula al final", list(ids), tiempo_cierre_valvula)
        if esc is not None:
            salida.append(esc)
    return salida


def mensajes(escenarios: List[EscenarioAriete]) -> List[str]:
    """Avisos para el panel: solo lo que hay que mirar."""
    salida: List[str] = []
    for e in escenarios:
        if e.excede_pn:
            salida.append(
                f"Golpe de ariete por {e.maniobra}: {e.p_max:.1f} m en la "
                f"conducción ({e.p_trabajo_max:.1f} en marcha + {e.sobrepresion:.1f} "
                f"de sobrepresión) frente a {e.pn_min:.1f} m de la clase más débil, "
                f"en {e.tramo_debil}. Suba de clase, alargue la maniobra o ponga "
                f"una válvula de alivio."
            )
        if e.depresion_peligrosa:
            salida.append(
                f"Golpe de ariete por {e.maniobra}: la onda de depresión baja a "
                f"{e.p_min:.1f} m. Riesgo de separación de columna y de aplastar "
                f"tubería plástica: ponga ventosas en los puntos altos."
            )
    return salida


def tabla_html(escenarios: List[EscenarioAriete]) -> str:
    if not escenarios:
        return (
            "<p>No hay conducción que analizar: calcule la red y compruebe que "
            "la impulsión o la matriz tengan tubería con material conocido.</p>"
        )
    cab = (
        "<tr><th align='left'>Maniobra</th><th>L (m)</th><th>a (m/s)</th>"
        "<th>v (m/s)</th><th>T (s)</th><th>2L/a (s)</th><th>ΔH (m)</th>"
        "<th>P máx (m)</th><th>P mín (m)</th><th>PN (m)</th></tr>"
    )
    filas = []
    for e in escenarios:
        estilo = " style='color:#b91c1c'" if (e.excede_pn or e.depresion_peligrosa) else ""
        formula = "Joukowsky" if e.rapido else "Michaud"
        pn = f"{e.pn_min:.1f}" if e.pn_min is not None else "·"
        filas.append(
            f"<tr{estilo}><td>{e.maniobra}<br><small>{formula}</small></td>"
            f"<td align='right'>{e.largo:.0f}</td>"
            f"<td align='right'>{e.celeridad:.0f}</td>"
            f"<td align='right'>{e.velocidad:.2f}</td>"
            f"<td align='right'>{e.tiempo:.1f}</td>"
            f"<td align='right'>{e.tiempo_critico:.1f}</td>"
            f"<td align='right'>{e.sobrepresion:.1f}</td>"
            f"<td align='right'>{e.p_max:.1f}</td>"
            f"<td align='right'>{e.p_min:.1f}</td>"
            f"<td align='right'>{pn}</td></tr>"
        )
    return "<table cellspacing='0' cellpadding='3'>" + cab + "".join(filas) + "</table>"
