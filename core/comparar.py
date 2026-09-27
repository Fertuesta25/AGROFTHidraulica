"""DDA contra PDA: cuánta agua deja de entregar la red cuando no le alcanza.

Puro Python: no importa nada de QGIS.

La misma red se calcula dos veces con EPANET:

* **DDA** (por demanda): cada nodo recibe su caudal pase lo que pase, y la
  presión que haga falta sale como resultado, negativa si no hay con qué. Es la
  verificación de diseño.
* **PDA** (dependiente de la presión): cada nodo entrega lo que su presión le
  permite. Es lo que pasa en campo.

Si el diseño está holgado, las dos dan lo mismo: todos los nodos tienen presión
de sobra y entregan su caudal. Si no, la diferencia mide lo que falta, y aquí
se reparte por sector para saber dónde. Es más informativo que una presión
negativa, que solo dice que algo falla.

Lo que se compara es el caudal **pedido** (el nominal de cada emisor, la
demanda de cada hidrante) con el **entregado** en cada modelo.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .red import Red

SIN_SECTOR = "(sin sector)"


@dataclass
class FilaComparacion:
    sector: str
    consumos: int = 0
    pedido_ls: float = 0.0
    dda_ls: float = 0.0
    pda_ls: float = 0.0
    p_min_dda: Optional[float] = None
    p_min_pda: Optional[float] = None

    @property
    def deficit_ls(self) -> float:
        return max(0.0, self.pedido_ls - self.pda_ls)

    @property
    def deficit_pct(self) -> float:
        return 100.0 * self.deficit_ls / self.pedido_ls if self.pedido_ls > 0 else 0.0


@dataclass
class Comparacion:
    filas: List[FilaComparacion] = field(default_factory=list)
    total: Optional[FilaComparacion] = None
    mensajes: List[str] = field(default_factory=list)
    ok: bool = True
    presion_requerida: float = 0.0

    @property
    def holgada(self) -> bool:
        """True si PDA entrega prácticamente todo lo pedido."""
        return self.total is not None and self.total.deficit_pct < 0.5


def _p_min(valores):
    valores = [v for v in valores if v is not None]
    return min(valores) if valores else None


def comparar(
    red: Red,
    simular: Callable[[Red], object],
    sector_nodo: Optional[Dict[str, str]] = None,
) -> Comparacion:
    """Calcula copias de la red en DDA y en PDA y reparte el resultado.

    `simular(red)` es el motor: devuelve un objeto con `ok` y `mensajes`
    (`core.epanet.simular` en el plugin). La red original no se toca.
    """
    salida = Comparacion(presion_requerida=red.presion_requerida_pda())
    copias = {}
    for modelo in ("DDA", "PDA"):
        otra = copy.deepcopy(red)
        otra.parametros.modelo_demanda = modelo
        res = simular(otra)
        if not getattr(res, "ok", False):
            salida.ok = False
            salida.mensajes.append(f"El cálculo en {modelo} no terminó.")
            salida.mensajes.extend(getattr(res, "mensajes", []) or [])
            return salida
        copias[modelo] = otra

    por_sector: Dict[str, FilaComparacion] = {}
    total = FilaComparacion("Toda la red")
    presiones = {"DDA": {}, "PDA": {}}
    for nid, n in red.nodos.items():
        if not n.es_consumo:
            continue
        sector = SIN_SECTOR
        if sector_nodo and sector_nodo.get(nid):
            sector = str(sector_nodo[nid])
        fila = por_sector.setdefault(sector, FilaComparacion(sector))
        pedido = n.caudal_nominal_m3s * 1000.0
        dda = copias["DDA"].nodos[nid]
        pda = copias["PDA"].nodos[nid]
        for f in (fila, total):
            f.consumos += 1
            f.pedido_ls += pedido
            f.dda_ls += (dda.caudal_emitido_m3s or 0.0) * 1000.0
            f.pda_ls += (pda.caudal_emitido_m3s or 0.0) * 1000.0
        presiones["DDA"].setdefault(sector, []).append(dda.presion)
        presiones["PDA"].setdefault(sector, []).append(pda.presion)

    for sector, fila in por_sector.items():
        fila.p_min_dda = _p_min(presiones["DDA"][sector])
        fila.p_min_pda = _p_min(presiones["PDA"][sector])
    total.p_min_dda = _p_min(v for vs in presiones["DDA"].values() for v in vs)
    total.p_min_pda = _p_min(v for vs in presiones["PDA"].values() for v in vs)

    salida.filas = sorted(por_sector.values(), key=lambda f: (-f.deficit_pct, f.sector))
    salida.total = total
    if total.consumos == 0:
        salida.mensajes.append("La red no tiene emisores ni hidrantes: no hay nada que comparar.")
    elif salida.holgada:
        salida.mensajes.append(
            "DDA y PDA coinciden: todos los consumos tienen presión suficiente y la "
            "red entrega lo que se le pide."
        )
    else:
        peores = [f for f in salida.filas if f.deficit_pct >= 0.5]
        salida.mensajes.append(
            f"En PDA la red entrega {total.pda_ls:.3f} de los {total.pedido_ls:.3f} L/s "
            f"pedidos: falta el {total.deficit_pct:.1f} %. "
            + (
                f"El sector más afectado es «{peores[0].sector}», con un "
                f"{peores[0].deficit_pct:.1f} % menos."
                if peores else ""
            )
        )
    return salida


def tabla_html(c: Comparacion) -> str:
    if not c.ok:
        return "<p>" + "<br>".join(c.mensajes) + "</p>"
    if c.total is None or c.total.consumos == 0:
        return "<p>No hay consumos que comparar.</p>"

    def num(x, dec=2):
        return "·" if x is None else f"{x:,.{dec}f}"

    def caudal(x):
        # con goteros los caudales de un sector son de centésimas de L/s
        return num(x, 3 if abs(x) < 10 else 2)

    cab = (
        "<tr><th align='left'>Sector</th><th>Consumos</th><th>Pedido (L/s)</th>"
        "<th>DDA (L/s)</th><th>PDA (L/s)</th><th>Falta en PDA</th>"
        "<th>P mín DDA (m)</th><th>P mín PDA (m)</th></tr>"
    )
    filas = []
    for f in list(c.filas) + [c.total]:
        estilo = " style='color:#b91c1c'" if f.deficit_pct >= 0.5 else ""
        negrita = f is c.total
        celdas = (
            f"<td>{'<b>' if negrita else ''}{f.sector}{'</b>' if negrita else ''}</td>"
            f"<td align='right'>{f.consumos}</td>"
            f"<td align='right'>{caudal(f.pedido_ls)}</td>"
            f"<td align='right'>{caudal(f.dda_ls)}</td>"
            f"<td align='right'>{caudal(f.pda_ls)}</td>"
            f"<td align='right'>{f.deficit_pct:.1f} %</td>"
            f"<td align='right'>{num(f.p_min_dda)}</td>"
            f"<td align='right'>{num(f.p_min_pda)}</td>"
        )
        filas.append(f"<tr{estilo}>{celdas}</tr>")
    nota = (
        f"<p><small>En PDA cada consumo entrega su caudal completo por encima de "
        f"{c.presion_requerida:.1f} m (la mayor presión mínima de los emisores) y lo "
        "reduce por debajo. Una presión negativa en DDA no existe en campo: es la "
        "forma del modelo de decir que no alcanza.</small></p>"
    )
    return ("<table cellspacing='0' cellpadding='3'>" + cab + "".join(filas)
            + "</table>" + "".join(f"<p>{m}</p>" for m in c.mensajes) + nota)
