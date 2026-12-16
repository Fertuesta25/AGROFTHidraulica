# -*- coding: utf-8 -*-
"""Qué clase de tubería pide cada tramo, y cuánto cuesta subirla (0.122.0).

Puro Python. «Presión nominal» dice qué tuberías trabajan por encima de su
clase; aquí se da el paso siguiente: para cada una, la clase más baja del
catálogo, en el mismo material y el mismo diámetro nominal, que sí aguanta, y
la cuenta de lo que cuesta el cambio.

Qué presión se le pide a cada tramo, a elegir (`CRITERIOS`):

* **marcha**: la mayor presión de trabajo de sus dos extremos, en el turno que
  más lo carga. Es lo mínimo: una tubería no puede trabajar sobre su clase.
* **parada**: además, la red parada con la bomba en cierre (la estática), que
  en una conducción que sube suele mandar aguas abajo.
* **ariete**: además, la presión máxima del golpe de ariete simulado en los
  tramos de la conducción, si se simuló.

Subir de clase engorda la pared hacia dentro: el diámetro interior baja y la
pérdida sube un poco. Por eso al aplicar hay que volver a calcular, y se dice
cuánto pierde de sección cada cambio.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .presiones import BAR_A_MCA, pn_mca, presiones_estaticas, velocidades_de_cierre
from .i18n import tr
from .i18n import tr

MARCHA, PARADA, ARIETE = "marcha", "parada", "ariete"
CRITERIOS = (
    (MARCHA, "En marcha (el turno que más carga cada tramo)"),
    (PARADA, "En marcha y con la red parada (bomba en cierre)"),
    (ARIETE, "En marcha, red parada y golpe de ariete simulado"),
)


@dataclass
class CambioClase:
    tramo: str
    longitud: float
    actual: object                    # catalogo.Tuberia
    propuesta: Optional[object]       # None si el catálogo no tiene una que aguante
    p_pedida: float                   # m: la mayor de las que cuentan
    motivo: str                       # «marcha T3», «red parada», «golpe de ariete»

    @property
    def exceso(self) -> float:
        return self.p_pedida - self.actual.pn_bar * BAR_A_MCA

    @property
    def costo_extra(self) -> float:
        if self.propuesta is None:
            return 0.0
        return (float(self.propuesta.costo or 0.0) - float(self.actual.costo or 0.0)) \
            * self.longitud

    @property
    def perdida_seccion_pct(self) -> float:
        """Lo que baja el área de paso con la pared más gruesa, por ciento."""
        if self.propuesta is None or self.actual.di_mm <= 0:
            return 0.0
        return 100.0 * (1.0 - (self.propuesta.di_mm / self.actual.di_mm) ** 2)


@dataclass
class ResultadoClases:
    cambios: List[CambioClase] = field(default_factory=list)
    criterio: str = MARCHA
    revisados: int = 0                # tramos con clase conocida
    longitud_revisada: float = 0.0
    mensajes: List[str] = field(default_factory=list)

    @property
    def con_solucion(self) -> List[CambioClase]:
        return [c for c in self.cambios if c.propuesta is not None]

    @property
    def sin_solucion(self) -> List[CambioClase]:
        return [c for c in self.cambios if c.propuesta is None]

    @property
    def longitud(self) -> float:
        return sum(c.longitud for c in self.con_solucion)

    @property
    def costo_extra(self) -> float:
        return sum(c.costo_extra for c in self.con_solucion)

    @property
    def sin_precio(self) -> bool:
        return any(not (c.propuesta.costo or 0.0) for c in self.con_solucion)

    def tuberias(self) -> Dict[str, object]:
        """{tramo: tubería propuesta}, para escribirlo en la capa."""
        return {c.tramo: c.propuesta for c in self.con_solucion}

    def grupos(self) -> List[Tuple[str, str, int, float, float, float]]:
        """[(actual, propuesta, tramos, longitud, costo extra, mayor exceso)],
        de mayor a menor longitud: el resumen que se compra."""
        suma: Dict[Tuple[str, str], List[float]] = {}
        for c in self.con_solucion:
            clave = (c.actual.etiqueta(), c.propuesta.etiqueta())
            g = suma.setdefault(clave, [0, 0.0, 0.0, 0.0])
            g[0] += 1
            g[1] += c.longitud
            g[2] += c.costo_extra
            g[3] = max(g[3], c.exceso)
        return sorted(((a, b, int(g[0]), g[1], g[2], g[3]) for (a, b), g in suma.items()),
                      key=lambda x: -x[3])


def _clase_que_aguanta(catalogo, actual, p_pedida: float):
    """La de menor clase del catálogo, mismo material y mismo diámetro
    nominal, cuya PN cubre `p_pedida`. None si no hay."""
    candidatas = [
        t for t in getattr(catalogo, "tuberias", ())
        if t.material == actual.material and t.nominal == actual.nominal
        and abs((t.de_mm or 0.0) - (actual.de_mm or 0.0)) < 0.6
        and (t.pn_bar or 0.0) > (actual.pn_bar or 0.0)
        and t.pn_bar * BAR_A_MCA >= p_pedida - 1e-6
    ]
    return min(candidatas, key=lambda t: t.pn_bar) if candidatas else None


def _con_precio_de_hoy(catalogo, actual):
    """La misma tubería tal como está hoy en el catálogo.

    El tramo guarda la tubería con el precio que tenía al calcular la red; si
    los precios se cargaron después, la diferencia de costo saldría contra
    cero y el cambio de clase parecería costar la tubería entera.
    """
    for t in getattr(catalogo, "tuberias", ()):
        if (t.material == actual.material and t.clase == actual.clase
                and t.nominal == actual.nominal
                and abs((t.di_mm or 0.0) - (actual.di_mm or 0.0)) < 0.05):
            return t
    return actual


def proponer(redes: Sequence[Tuple[str, object]], catalogo, criterio: str = MARCHA,
             red_parada=None, ariete: Optional[Dict[str, float]] = None,
             margen: float = 0.0) -> ResultadoClases:
    """La clase que pide cada tramo.

    `redes`: [(«T1», red calculada del turno)] o [(«la red», red)]: de ellas
    sale la presión de marcha, tomando para cada tramo el turno que más lo
    carga. `red_parada`: la red entera, para la estática (criterios `parada` y
    `ariete`). `ariete`: {tramo: presión máxima del golpe simulado, m}.
    `margen`: metros de holgura que se le piden a la clase.
    """
    res = ResultadoClases(criterio=criterio)
    pedida: Dict[str, Tuple[float, str]] = {}
    tramos: Dict[str, object] = {}

    def anotar(tid, presion, motivo):
        if presion is None:
            return
        if tid not in pedida or presion > pedida[tid][0]:
            pedida[tid] = (float(presion), motivo)

    for nombre, red in redes or ():
        for t in red.tuberias():
            if pn_mca(t) is None:
                continue
            tramos.setdefault(t.id, t)
            extremos = (red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin))
            presiones = [n.presion for n in extremos if n is not None and n.presion is not None]
            if presiones:
                anotar(t.id, max(presiones), f"marcha {nombre}" if nombre else "marcha")

    if criterio in (PARADA, ARIETE) and red_parada is not None:
        try:
            estatica = presiones_estaticas(
                red_parada, velocidades_de_cierre(redes) or None)
        except Exception:  # noqa: BLE001  sin estática se queda con la marcha
            estatica = {}
            res.mensajes.append(tr("No se pudo calcular la red parada: se propone solo con "
                                "la presión de marcha."))
        for t in red_parada.tuberias():
            if pn_mca(t) is None:
                continue
            tramos.setdefault(t.id, t)
            parada = [estatica[n] for n in (t.nodo_ini, t.nodo_fin) if n in estatica]
            if parada:
                anotar(t.id, max(parada), "red parada")
    if criterio == ARIETE:
        if ariete:
            for tid, presion in ariete.items():
                if tid in tramos:
                    anotar(tid, presion, "golpe de ariete")
        else:
            res.mensajes.append(tr("No hay golpe de ariete simulado: se propone con la marcha "
                                "y la red parada. Pase «Simular el ariete» y repita."))

    res.revisados = len(tramos)
    res.longitud_revisada = sum(float(t.longitud or 0.0) for t in tramos.values())
    for tid, t in tramos.items():
        if tid not in pedida:
            continue
        presion, motivo = pedida[tid]
        presion += max(0.0, margen)
        if presion <= pn_mca(t) + 1e-6:
            continue
        res.cambios.append(CambioClase(
            tramo=tid, longitud=float(t.longitud or 0.0),
            actual=_con_precio_de_hoy(catalogo, t.tuberia),
            propuesta=_clase_que_aguanta(catalogo, t.tuberia, presion),
            p_pedida=presion, motivo=motivo))
    res.cambios.sort(key=lambda c: -c.exceso)
    return res


def ariete_por_tramo(redes_y_simulaciones: Sequence[Tuple[object, object]]) -> Dict[str, float]:
    """{tramo: presión máxima del golpe simulado, m}, de [(red del turno,
    ResultadoTransitorio)]: la envolvente se reparte por los tramos de la
    conducción según su distancia a la bomba."""
    salida: Dict[str, float] = {}
    for red, sim in redes_y_simulaciones or ():
        if sim is None or not getattr(sim, "puntos", None):
            continue
        s = 0.0
        for tid in getattr(sim, "tramos", ()) or ():
            t = red.tramos.get(tid)
            if t is None:
                continue
            fin = s + float(t.longitud or 0.0)
            dentro = [e.p_max for e in sim.puntos if s - 1e-6 <= e.s <= fin + 1e-6]
            if dentro:
                salida[tid] = max(salida.get(tid, float("-inf")), max(dentro))
            s = fin
    return salida


def _dinero(valor: float, moneda: str) -> str:
    return (f"{valor:,.0f}".replace(",", " ") + (f" {moneda}" if moneda else "")).strip()


def tabla_html(res: ResultadoClases, moneda: str = "") -> str:
    titulo = tr("<h3>Clase de tubería que pide cada tramo</h3>")
    nombre = dict(CRITERIOS).get(res.criterio, res.criterio)
    cabeza = (tr("<p>Criterio: {nombre}. Revisados {res_revisados} tramos con clase conocida ({res_longitud_revis:,.0f} m).</p>").format(nombre=nombre, res_revisados=res.revisados, res_longitud_revis=res.longitud_revisada).replace(",", " "))
    notas = "".join(f"<p>{m}</p>" for m in res.mensajes)
    if not res.cambios:
        return (titulo + cabeza + notas
                + tr("<p><b>Ninguna tubería trabaja por encima de su clase.</b></p>"))
    partes = [titulo, cabeza, notas]
    if res.con_solucion:
        partes.append(
            tr("<p><b>{len_res_con_soluci} tramo(s), {res_longitud:,.0f} m, piden una clase mayor.</b></p>").format(len_res_con_soluci=len(res.con_solucion), res_longitud=res.longitud).replace(",", " "))
        partes.append(
            tr("<table border='1' cellspacing='0' cellpadding='3'><tr><th align='left'>Hoy</th>"
            "<th align='left'>Propuesta</th><th>Tramos</th><th>Longitud (m)</th>"
            "<th>Se pasa hasta (m)</th><th>Costo de más</th></tr>"))
        for actual, propuesta, n, largo, costo, exceso in res.grupos():
            partes.append(
                f"<tr><td>{actual}</td><td><b>{propuesta}</b></td><td align='right'>{n}</td>"
                f"<td align='right'>{largo:,.0f}</td>".replace(",", " ")
                + f"<td align='right'>{exceso:.1f}</td>"
                f"<td align='right'>{_dinero(costo, moneda) if costo else '·'}</td></tr>")
        partes.append("</table>")
        if res.sin_precio:
            partes.append(tr("<p><small>Hay tuberías sin precio en el catálogo: el costo de más "
                          "sale incompleto. Póngalos en «Costos de tubería…».</small></p>"))
        else:
            partes.append(tr("<p>Costo de más en tubería: <b>{dinero_res_costo_e}</b>.</p>").format(dinero_res_costo_e=_dinero(res.costo_extra, moneda)))
        peor = max(res.con_solucion, key=lambda c: c.perdida_seccion_pct)
        partes.append(
            tr("<p><small>La pared más gruesa va hacia dentro: el paso se estrecha hasta un {peor_perdida_secci:.0f} por ciento ({peor_actual_etique} → {peor_propuesta_eti}), la pérdida sube algo y hay que volver a calcular la red y la ADT después de aplicar.</small></p>").format(peor_perdida_secci=peor.perdida_seccion_pct, peor_actual_etique=peor.actual.etiqueta(), peor_propuesta_eti=peor.propuesta.etiqueta()))
        filas = "".join(
            f"<tr><td>{c.tramo}</td><td>{c.actual.etiqueta()}</td>"
            f"<td>{c.propuesta.etiqueta()}</td><td align='right'>{c.longitud:.0f}</td>"
            f"<td align='right'>{c.p_pedida:.1f}</td>"
            f"<td align='right'>{c.actual.pn_bar * BAR_A_MCA:.1f}</td>"
            f"<td>{c.motivo}</td></tr>" for c in res.con_solucion[:60])
        partes.append(
            tr("<table cellspacing='0' cellpadding='3'><tr><th align='left'>Tramo</th>"
            "<th align='left'>Hoy</th><th align='left'>Propuesta</th><th>L (m)</th>"
            "<th>Pide (m)</th><th>Aguanta (m)</th><th align='left'>Por</th></tr>")
            + filas + "</table>")
        if len(res.con_solucion) > 60:
            partes.append(tr("<p><small>… y {len_res_con_soluci} tramos más.</small></p>").format(len_res_con_soluci=len(res.con_solucion) - 60))
    if res.sin_solucion:
        peor = max(res.sin_solucion, key=lambda c: c.p_pedida)
        partes.append(
            tr("<p style='color:#b91c1c'>{len_res_sin_soluci} tramo(s) piden más de lo que aguanta cualquier clase del catálogo en su material y diámetro (hasta {peor_p_pedida:.1f} m en {peor_tramo}, {peor_actual_etique}): cambie de material o baje la presión (reguladora, variador, otra bomba).</p>").format(len_res_sin_soluci=len(res.sin_solucion), peor_p_pedida=peor.p_pedida, peor_tramo=peor.tramo, peor_actual_etique=peor.actual.etiqueta()))
    return "".join(partes)
