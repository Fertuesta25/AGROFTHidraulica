"""Presión nominal de las tuberías: la de trabajo y la de la red parada.

Puro Python: no importa nada de QGIS.

Una tubería se elige por diámetro y por clase, y la clase es una promesa de
presión: un PVC C-7.5 aguanta 7.5 bar de trabajo, ni uno más. El catálogo ya
trae esa presión (`Tuberia.pn_bar`), pero hasta ahora nada la comparaba con lo
que la red le pide al tubo. Aquí se comprueban dos situaciones:

* **En marcha.** La presión que dio el cálculo en los dos extremos del tramo.
* **Parada, con la bomba en cierre.** Es el caso que se olvida. Cuando se
  cierran las válvulas de los sectores con la bomba todavía girando, el caudal
  cae a cero, la bomba sube a su altura de cierre y ya no hay pérdidas que
  descuenten nada: la línea de carga se vuelve horizontal a la cota de la
  fuente más esa altura. En la parte baja de una finca con desnivel es, con
  mucho, la presión más alta que va a ver la tubería, y no la muestra ningún
  cálculo en régimen permanente. Una reductora (PRV) sí la limita aguas abajo,
  así que se tiene en cuenta.

Las dos salen como aviso y no como error: la red se puede calcular igual, pero
un tubo que trabaja por encima de su clase es un reventón esperando su día.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from .red import Red, TipoValvula

#: 1 bar en metros de columna de agua (agua a 20 °C, g = 9.81).
BAR_A_MCA = 10.197


def pn_mca(tramo) -> Optional[float]:
    """Presión nominal del tubo del tramo, en m.c.a., o None si no se sabe."""
    tub = getattr(tramo, "tuberia", None)
    if tub is None or not getattr(tub, "pn_bar", 0):
        return None
    return tub.pn_bar * BAR_A_MCA


# ---------------------------------------------------------------------------
# La red parada
# ---------------------------------------------------------------------------


def _carga_de_cierre(tramo) -> float:
    """Altura que da la bomba a caudal cero, con su ajuste de velocidad."""
    b = tramo.bomba
    if b is None or b.vacia:
        return 0.0
    try:
        h0 = b.h0()
    except Exception:  # noqa: BLE001  una curva rara no puede tumbar la revisión
        return 0.0
    n = tramo.velocidad_bomba if tramo.velocidad_bomba and tramo.velocidad_bomba > 0 else 1.0
    return max(0.0, h0) * n * n


def cargas_estaticas(red: Red) -> Dict[str, float]:
    """Carga (m.s.n.m.) de cada nodo con caudal cero y las bombas en cierre.

    Se recorre la red desde cada fuente: por una tubería la carga pasa igual,
    por una bomba sube su altura de cierre, y por una reductora baja a la cota
    del nodo de aguas abajo más su consigna si esa es menor. Una sostenedora o
    una limitadora no limitan nada con el caudal en cero, así que no cambian la
    carga. Si a un nodo se llega por dos caminos se queda la mayor, que es la
    que manda para la tubería.
    """
    adj = red.adyacencia()
    carga: Dict[str, float] = {}
    pila = []
    fuentes = red.fuentes()
    ids_fuente = {f.id for f in fuentes}
    for f in fuentes:
        h = f.carga_de_fuente
        if h > carga.get(f.id, float("-inf")):
            carga[f.id] = h
            pila.append(f.id)

    while pila:
        nid = pila.pop()
        h = carga[nid]
        for tid, vec in adj.get(nid, []):
            t = red.tramos[tid]
            h_vec = h
            if t.es_bomba:
                # la bomba solo empuja de su nodo inicial al final
                if nid != t.nodo_ini:
                    continue
                h_vec = h + _carga_de_cierre(t)
            elif t.es_valvula:
                if t.valvula == TipoValvula.PRV:
                    if nid != t.nodo_ini:
                        continue
                    abajo = red.nodos.get(vec)
                    if abajo is not None:
                        h_vec = min(h, abajo.cota + max(0.0, t.consigna))
                elif t.valvula == TipoValvula.PBV:
                    if nid == t.nodo_ini:
                        h_vec = h - max(0.0, t.consigna)
            nodo_vec = red.nodos.get(vec)
            if nodo_vec is None:
                continue
            # a un depósito no se le cambia la carga: la impone su nivel
            if vec in ids_fuente:
                continue
            if h_vec > carga.get(vec, float("-inf")) + 1e-9:
                carga[vec] = h_vec
                pila.append(vec)
    return carga


def presiones_estaticas(red: Red) -> Dict[str, float]:
    """Presión (m.c.a.) de cada nodo con la red parada y las bombas en cierre."""
    cargas = cargas_estaticas(red)
    return {nid: h - red.nodos[nid].cota for nid, h in cargas.items()}


# ---------------------------------------------------------------------------
# La comprobación
# ---------------------------------------------------------------------------


@dataclass
class FilaPN:
    """Una tubería comparada con su clase."""

    tramo: str
    etiqueta: str           # «PVC C-7.5 2"»
    pn_mca: float
    p_trabajo: Optional[float]   # mayor de las dos presiones calculadas
    p_estatica: Optional[float]  # mayor de las dos con la red parada

    @property
    def excede_trabajo(self) -> bool:
        return self.p_trabajo is not None and self.p_trabajo > self.pn_mca + 1e-6

    @property
    def excede_estatica(self) -> bool:
        return self.p_estatica is not None and self.p_estatica > self.pn_mca + 1e-6

    @property
    def uso_pct(self) -> float:
        """La peor de las dos presiones como porcentaje de la PN."""
        peor = max(
            x for x in (self.p_trabajo, self.p_estatica, 0.0) if x is not None
        )
        return 100.0 * peor / self.pn_mca if self.pn_mca > 0 else 0.0


def verificar_pn(red: Red, estatica: bool = True) -> List[FilaPN]:
    """Cada tubería con clase conocida, con sus dos presiones.

    Si la red no está calculada, `p_trabajo` queda en None y solo se compara
    la estática, que no necesita cálculo.
    """
    p_est = presiones_estaticas(red) if estatica else {}
    filas: List[FilaPN] = []
    for t in red.tuberias():
        pn = pn_mca(t)
        if pn is None:
            continue
        extremos = [red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)]
        trabajo = [n.presion for n in extremos if n is not None and n.presion is not None]
        parada = [p_est[n.id] for n in extremos if n is not None and n.id in p_est]
        filas.append(
            FilaPN(
                tramo=t.id,
                etiqueta=t.tuberia.etiqueta(),
                pn_mca=pn,
                p_trabajo=max(trabajo) if trabajo else None,
                p_estatica=max(parada) if parada else None,
            )
        )
    return filas


def tabla_html(filas: List[FilaPN], solo_problemas: bool = False) -> str:
    """Tabla para el panel y la memoria de cálculo."""
    elegidas = [f for f in filas if f.excede_trabajo or f.excede_estatica] if solo_problemas else filas
    if not elegidas:
        return "<p>Ninguna tubería pasa su presión nominal.</p>"
    cab = (
        "<tr><th align='left'>Tramo</th><th align='left'>Tubería</th>"
        "<th>PN (m)</th><th>Trabajo (m)</th><th>Parada (m)</th><th>Uso</th></tr>"
    )
    filas_html = []
    for f in sorted(elegidas, key=lambda f: -f.uso_pct):
        malo = f.excede_trabajo or f.excede_estatica
        estilo = " style='color:#b91c1c'" if malo else ""

        def num(x):
            return "·" if x is None else f"{x:.1f}"

        filas_html.append(
            f"<tr{estilo}><td>{f.tramo}</td><td>{f.etiqueta}</td>"
            f"<td align='right'>{f.pn_mca:.1f}</td>"
            f"<td align='right'>{num(f.p_trabajo)}</td>"
            f"<td align='right'>{num(f.p_estatica)}</td>"
            f"<td align='right'>{f.uso_pct:.0f} %</td></tr>"
        )
    return "<table cellspacing='0' cellpadding='3'>" + cab + "".join(filas_html) + "</table>"
