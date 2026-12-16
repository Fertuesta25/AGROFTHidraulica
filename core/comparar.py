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
se reparte por subunidad para saber dónde. Es más informativo que una presión
negativa, que solo dice que algo falla.

Lo que se compara es el caudal **pedido** (el nominal de cada emisor, la
demanda de cada hidrante) con el **entregado** en cada modelo.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .red import Red
from .i18n import tr
from .i18n import tr

SIN_SECTOR = "(sin subunidad)"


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
            salida.mensajes.append(tr("El cálculo en {modelo} no terminó.").format(modelo=modelo))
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
        salida.mensajes.append(tr("La red no tiene emisores ni hidrantes: no hay nada que comparar."))
    elif salida.holgada:
        salida.mensajes.append(
            tr("DDA y PDA coinciden: todos los consumos tienen presión suficiente y la "
            "red entrega lo que se le pide.")
        )
    else:
        peores = [f for f in salida.filas if f.deficit_pct >= 0.5]
        salida.mensajes.append(
            tr("En PDA la red entrega {total_pda_ls:.3f} de los {total_pedido_ls:.3f} L/s pedidos: falta el {total_deficit_pct:.1f} %. ").format(total_pda_ls=total.pda_ls, total_pedido_ls=total.pedido_ls, total_deficit_pct=total.deficit_pct)
            + (
                tr("La subunidad más afectada es «{peores_0_sector}», con un {peores_0_deficit_p:.1f} % menos.").format(peores_0_sector=peores[0].sector, peores_0_deficit_p=peores[0].deficit_pct)
                if peores else ""
            )
        )
    return salida


# ---------------------------------------------------------------------------
# Por turnos
# ---------------------------------------------------------------------------


@dataclass
class ComparacionTurnos:
    """DDA contra PDA turno por turno: cada turno con solo sus unidades abiertas.

    Con turnos, comparar la red con todo abierto no dice nada del diseño: pide
    la suma de los turnos a una bomba y una matriz hechas para uno, y sale un
    déficit que en campo no existe (0.112.0)."""

    por_turno: List[tuple] = field(default_factory=list)     # (número, Comparacion)
    mensajes: List[str] = field(default_factory=list)
    ok: bool = True

    @property
    def critico(self):
        """(número, Comparacion) del turno que más falta o, si a ninguno le falta,
        el de la presión más baja en DDA."""
        validos = [(n, c) for n, c in self.por_turno if c.ok and c.total is not None]
        if not validos:
            return None

        def clave(item):
            _n, c = item
            p = c.total.p_min_dda if c.total.p_min_dda is not None else 1e9
            return (-round(c.total.deficit_pct, 1), p)

        return min(validos, key=clave)

    @property
    def holgada(self) -> bool:
        return bool(self.por_turno) and all(c.holgada for _n, c in self.por_turno)


def comparar_por_turnos(red: Red, simular: Callable[[Red], object],
                        sector_nodo: Optional[Dict[str, str]], plan, mapa) -> ComparacionTurnos:
    """Cada turno recortado como en el cálculo por turnos (con lo que riega a la
    misma hora en otros fundos) y comparado en DDA y en PDA."""
    from . import turnos as turnos_mod

    salida = ComparacionTurnos()
    exclusivos = turnos_mod.nodos_exclusivos(red, mapa)
    for turno in plan.turnos:
        abiertos = list(turno.sectores)
        for otro in plan.turnos:
            if otro.numero in plan.simultaneos(turno.numero):
                abiertos += otro.sectores
        recorte = turnos_mod.podar(red, abiertos, exclusivos)
        c = comparar(recorte, simular, sector_nodo)
        salida.por_turno.append((turno.numero, c))
        if not c.ok:
            salida.mensajes.append(tr("Turno {turno_numero}: ").format(turno_numero=turno.numero) + " ".join(c.mensajes))
    if not salida.por_turno or not any(c.ok for _n, c in salida.por_turno):
        salida.ok = False
        return salida
    if salida.holgada:
        salida.mensajes.insert(0, (
            tr("DDA y PDA coinciden en los {len_salida_por_tur} turnos: en cada uno todos los consumos tienen presión suficiente y la red entrega lo que se le pide.").format(len_salida_por_tur=len(salida.por_turno))))
    else:
        malos = [(n, c) for n, c in salida.por_turno if c.ok and not c.holgada]
        texto = "; ".join(f"turno {n}, falta el {c.total.deficit_pct:.1f} %" for n, c in malos)
        salida.mensajes.insert(0, tr("En PDA no alcanza en {len_malos} turno(s): {texto}.").format(len_malos=len(malos), texto=texto))
    return salida


def tabla_turnos_html(ct: ComparacionTurnos) -> str:
    """Un renglón por turno y, debajo, el detalle por subunidad del turno crítico."""
    if not ct.ok:
        return "<p>" + "<br>".join(ct.mensajes) + "</p>"

    def num(x, dec=2):
        return "·" if x is None else f"{x:,.{dec}f}"

    cab = (tr("<tr><th>Turno</th><th>Subunidades</th><th>Pedido (L/s)</th><th>PDA (L/s)</th>"
           "<th>Falta en PDA</th><th>P mín DDA (m)</th><th>P mín PDA (m)</th>"
           "<th align='left'>La más baja</th></tr>"))
    critico = ct.critico
    filas = []
    for n, c in ct.por_turno:
        if not c.ok or c.total is None:
            filas.append(tr("<tr><td align='center'>{n}</td><td colspan='7'>no terminó</td></tr>").format(n=n))
            continue
        unidades = [f for f in c.filas if f.sector != SIN_SECTOR]
        baja = min((f for f in c.filas if f.p_min_dda is not None),
                   key=lambda f: f.p_min_dda, default=None)
        estilo = " style='color:#b91c1c'" if c.total.deficit_pct >= 0.5 else ""
        marca = " ★" if critico is not None and critico[0] == n else ""
        filas.append(
            f"<tr{estilo}><td align='center'><b>{n}{marca}</b></td>"
            f"<td align='right'>{len(unidades)}</td>"
            f"<td align='right'>{num(c.total.pedido_ls)}</td>"
            f"<td align='right'>{num(c.total.pda_ls)}</td>"
            f"<td align='right'>{c.total.deficit_pct:.1f} %</td>"
            f"<td align='right'>{num(c.total.p_min_dda)}</td>"
            f"<td align='right'>{num(c.total.p_min_pda)}</td>"
            f"<td>{baja.sector if baja is not None else '·'}</td></tr>")
    partes = [tr("<p>Cada turno se calcula con solo sus subunidades abiertas, como en el cálculo "
              "por turnos.</p>"),
              "<table cellspacing='0' cellpadding='3'>" + cab + "".join(filas) + "</table>"]
    partes += [f"<p>{m}</p>" for m in ct.mensajes]
    if critico is not None:
        n, c = critico
        partes.append(tr("<h4>Turno {n} ★, por subunidad</h4>").format(n=n))
        detalle = tabla_html(c)
        # los mensajes y la nota ya van una vez arriba y abajo
        partes.append(detalle.split("</table>")[0] + "</table>")
    partes.append(
        tr("<p><small>En PDA cada consumo entrega su caudal completo por encima de su "
        "presión mínima y lo reduce por debajo. Una presión negativa en DDA no existe en campo: "
        "es la forma del modelo de decir que no alcanza. ★: el turno que más falta o, si "
        "todos entregan lo pedido, el de la presión más baja.</small></p>"))
    return "".join(partes)


def tabla_html(c) -> str:
    if hasattr(c, "por_turno"):
        return tabla_turnos_html(c)
    if not c.ok:
        return "<p>" + "<br>".join(c.mensajes) + "</p>"
    if c.total is None or c.total.consumos == 0:
        return tr("<p>No hay consumos que comparar.</p>")

    def num(x, dec=2):
        return "·" if x is None else f"{x:,.{dec}f}"

    def caudal(x):
        # con goteros los caudales de una subunidad son de centésimas de L/s
        return num(x, 3 if abs(x) < 10 else 2)

    cab = (
        tr("<tr><th align='left'>Subunidad</th><th>Consumos</th><th>Pedido (L/s)</th>"
        "<th>DDA (L/s)</th><th>PDA (L/s)</th><th>Falta en PDA</th>"
        "<th>P mín DDA (m)</th><th>P mín PDA (m)</th></tr>")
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
        tr("<p><small>En PDA cada consumo entrega su caudal completo por encima de su "
        "presión mínima y lo reduce por debajo. Una presión negativa en DDA no existe en campo: es la "
        "forma del modelo de decir que no alcanza.</small></p>")
    )
    return ("<table cellspacing='0' cellpadding='3'>" + cab + "".join(filas)
            + "</table>" + "".join(f"<p>{m}</p>" for m in c.mensajes) + nota)
