"""Válvula de alivio: dónde ponerla y a cuánto tararla (0.129.0).

Con la red parada y la bomba todavía girando, la presión sube a la de cierre de
la bomba y en la parte baja de la finca puede pasar la clase de la tubería. Hay
dos salidas: subir de clase esos tramos, o poner una válvula de alivio que se
abra antes y descargue. Este módulo propone la segunda y dice cuánto resuelve.

Una válvula de alivio en un nudo no deja que su presión pase del tarado: aguas
abajo de ella, con el caudal en cero, la carga queda en la del nudo. Aguas
arriba se supone, del lado seguro, que sigue la de cierre de la bomba.

El tarado no se elige: lo manda la marcha. Tiene que quedar por encima de la
mayor presión de trabajo del nudo en cualquier turno, con margen, o la válvula
se abriría regando. Por eso no sirve de mucho junto a la bomba, donde la
presión de marcha ya es casi la de cierre, y sí en un nudo de la conducción al
que la marcha llega con poca presión y la parada con mucha.

Las válvulas elegidas se escriben en los parámetros del proyecto como
«nudo=tarado; nudo=tarado» y `presiones.cargas_estaticas` las tiene en cuenta
en todas las verificaciones. No entran en la simulación del golpe de ariete.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Sequence, Tuple

from .presiones import (alivios_de, pn_mca, presiones_estaticas, texto_alivios,
                        velocidades_de_cierre)
from .red import TipoNodo, TipoTramo
from .i18n import tr
from .i18n import tr

#: margen del tarado sobre la presión de marcha: el mayor de los dos
MARGEN = 0.10          # fracción
MARGEN_MINIMO = 3.0    # m
#: tramos de conducción: en sus nudos se puede poner una válvula de alivio
CONDUCCION = (TipoTramo.IMPULSION, TipoTramo.MATRIZ, TipoTramo.SECUNDARIA)


@dataclass
class Alivio:
    nodo: str
    tarado: float            # m c.a., presión de apertura
    p_marcha: float          # la mayor de trabajo del nudo en cualquier turno
    p_parada: float          # la que tendría con la red parada, sin la válvula
    cota: float = 0.0
    x: float = 0.0
    y: float = 0.0
    tramo: str = ""          # la tubería de la conducción que llega al nudo


@dataclass
class Balance:
    """Tuberías que pasan su clase con la red parada."""
    tramos: int = 0
    longitud: float = 0.0
    peor: float = 0.0        # el mayor exceso, m


@dataclass
class ResultadoAlivio:
    valvulas: List[Alivio] = field(default_factory=list)
    antes: Balance = field(default_factory=Balance)
    despues: Balance = field(default_factory=Balance)
    #: el balance tras cada válvula, en el orden en que se eligieron
    pasos: List[Balance] = field(default_factory=list)
    candidatos: int = 0
    mensajes: List[str] = field(default_factory=list)

    @property
    def texto(self) -> str:
        """Como va en los parámetros del proyecto."""
        return texto_alivios({v.nodo: v.tarado for v in self.valvulas})

    @property
    def resuelve_todo(self) -> bool:
        return bool(self.valvulas) and self.despues.tramos == 0


def tarado_minimo(p_marcha: float, margen: float = MARGEN,
                  minimo: float = MARGEN_MINIMO) -> float:
    """El tarado más bajo que no se abre regando, redondeado a medio metro."""
    t = max(p_marcha * (1.0 + margen), p_marcha + minimo)
    return math.ceil(t * 2.0 - 1e-9) / 2.0


def _marcha(red, turnos) -> Dict[str, float]:
    """{nudo: la mayor presión de trabajo} entre los turnos (o la de `red`)."""
    salida: Dict[str, float] = {}
    for _et, r in (turnos or [("", red)]):
        for nid, n in r.nodos.items():
            if n.presion is not None and n.presion > salida.get(nid, float("-inf")):
                salida[nid] = float(n.presion)
    return salida


def _con(red, alivios: Dict[str, float]):
    """Una copia ligera de `red` con esas válvulas en sus parámetros."""
    copia = replace(red.parametros, valvulas_alivio=texto_alivios(alivios))
    return _RedCon(red, copia)


class _RedCon:
    """La misma red con otros parámetros, sin copiar nodos ni tramos."""

    def __init__(self, red, parametros):
        self._red = red
        self.parametros = parametros

    def __getattr__(self, nombre):
        return getattr(self._red, nombre)


def balance(red, turnos=None, alivios: Optional[Dict[str, float]] = None) -> Balance:
    """Cuántas tuberías pasan su clase con la red parada, con esas válvulas
    (None: las que ya lleve el proyecto)."""
    r = red if alivios is None else _con(red, alivios)
    est = presiones_estaticas(r, velocidades_de_cierre(turnos) or None)
    b = Balance()
    for t in red.tuberias():
        pn = pn_mca(t)
        if pn is None:
            continue
        ps = [est[n] for n in (t.nodo_ini, t.nodo_fin) if n in est]
        if ps and max(ps) > pn + 1e-6:
            b.tramos += 1
            b.longitud += float(t.longitud or 0.0)
            b.peor = max(b.peor, max(ps) - pn)
    return b


def candidatos(red, turnos=None, margen: float = MARGEN, minimo: float = MARGEN_MINIMO,
               puestos: Optional[Dict[str, float]] = None) -> List[Alivio]:
    """Los nudos de la conducción donde una válvula de alivio bajaría algo:
    aquellos donde el tarado mínimo queda por debajo de la presión de parada."""
    marcha = _marcha(red, turnos)
    base = _con(red, dict(puestos or {}))
    parada = presiones_estaticas(base, velocidades_de_cierre(turnos) or None)
    vistos, salida = set(puestos or {}), []
    for t in red.tuberias():
        if t.tipo not in CONDUCCION:
            continue
        for nid in (t.nodo_fin, t.nodo_ini):
            if nid in vistos:
                continue
            vistos.add(nid)
            n = red.nodos.get(nid)
            if n is None or n.tipo in (TipoNodo.EMISOR,) or nid not in marcha \
                    or nid not in parada or getattr(n, "carga_fija", None) is not None:
                continue
            tarado = tarado_minimo(marcha[nid], margen, minimo)
            if tarado >= parada[nid] - 0.25:
                continue                 # no se abriría antes que la bomba en cierre
            salida.append(Alivio(nid, tarado, marcha[nid], parada[nid],
                                 float(n.cota or 0.0), n.x, n.y, t.id))
    return salida


def del_proyecto(red, turnos=None) -> List[Alivio]:
    """Las válvulas de alivio que llevan los parámetros, con la cota, la presión
    de marcha y la de la red parada sin ellas: lo que se dibuja y se rotula."""
    puestas = alivios_de(red)
    if not puestas:
        return []
    marcha = _marcha(red, turnos)
    parada = presiones_estaticas(_con(red, {}), velocidades_de_cierre(turnos) or None)
    salida = []
    for nid, tarado in puestas.items():
        n = red.nodos[nid]
        tramo = next((t.id for t in red.tuberias() if t.nodo_fin == nid), "") or \
            next((t.id for t in red.tuberias() if t.nodo_ini == nid), "")
        salida.append(Alivio(nid, tarado, marcha.get(nid, 0.0), parada.get(nid, 0.0),
                             float(n.cota or 0.0), n.x, n.y, tramo))
    return salida


def se_abre_regando(v: Alivio) -> bool:
    """El tarado no deja margen sobre la presión de marcha del nudo."""
    return v.tarado < tarado_minimo(v.p_marcha) - 0.26


def proponer(red, turnos=None, margen: float = MARGEN, minimo: float = MARGEN_MINIMO,
             max_valvulas: int = 2) -> ResultadoAlivio:
    """Las válvulas de alivio que más metros de tubería sacan de apuros.

    Se eligen de una en una: cada vez, el nudo que deja menos metros sobre su
    clase con la red parada. Se para cuando no queda nada que resolver, cuando
    una válvula más no mejora o al llegar a `max_valvulas`. Parte de la red sin
    válvulas de alivio en los parámetros: propone el juego completo.
    """
    res = ResultadoAlivio()
    res.antes = balance(red, turnos, {})
    res.despues = res.antes
    if res.antes.tramos == 0:
        res.mensajes.append(tr("Con la red parada ninguna tubería pasa su clase: no hace "
                            "falta válvula de alivio."))
        return res
    puestos: Dict[str, float] = {}
    for _k in range(max(1, int(max_valvulas))):
        cand = candidatos(red, turnos, margen, minimo, puestos)
        if not puestos:
            res.candidatos = len(cand)
        mejor: Optional[Tuple[Tuple[float, int, float], Alivio, Balance]] = None
        for c in cand:
            b = balance(red, turnos, dict(puestos, **{c.nodo: c.tarado}))
            clave = (round(b.longitud, 3), b.tramos, round(b.peor, 3))
            if mejor is None or clave < mejor[0]:
                mejor = (clave, c, b)
        if mejor is None or mejor[2].longitud >= res.despues.longitud - 0.5:
            break
        _clave, c, b = mejor
        puestos[c.nodo] = c.tarado
        res.valvulas.append(c)
        res.pasos.append(b)
        res.despues = b
        if b.tramos == 0:
            break
    if not res.valvulas:
        res.mensajes.append(
            tr("Ninguna válvula de alivio en la conducción baja la presión de la red parada: "
            "donde las tuberías pasan su clase, la presión de marcha ya está tan cerca de "
            "la de parada que el tarado no cabe entre las dos. Queda subir de clase."))
    elif res.despues.tramos:
        res.mensajes.append(
            tr("Con {len_res_valvulas} válvula(s) quedan {res_despues_tramos} tubería(s) sobre su clase ({res_despues_longit:.0f} m): súbalas de clase.").format(len_res_valvulas=len(res.valvulas), res_despues_tramos=res.despues.tramos, res_despues_longit=res.despues.longitud))
    return res


def tabla_html(res: ResultadoAlivio, moneda: str = "", ahorro: Optional[float] = None,
               nota_velocidad: str = "") -> str:
    partes = [tr("<h3>Válvula de alivio</h3>")]
    a = res.antes
    if a.tramos == 0:
        partes.append(tr("<p>Con la red parada ninguna tubería pasa su clase: no hace falta.</p>"))
        return "".join(partes)
    partes.append(
        tr("<p>Con la red parada y la bomba en cierre, <b>{a_tramos} tubería(s) pasan su clase</b> ({a_longitud:.0f} m, hasta {a_peor:.1f} m de más).</p>").format(a_tramos=a.tramos, a_longitud=a.longitud, a_peor=a.peor))
    if not res.valvulas:
        partes += [f"<p>{m}</p>" for m in res.mensajes]
        return "".join(partes)
    filas = []
    previo = a
    for v, b in zip(res.valvulas, res.pasos):
        filas.append(
            f"<tr><td>{v.nodo}</td><td align='right'>{v.cota:.1f}</td>"
            f"<td align='right'>{v.p_marcha:.1f}</td>"
            f"<td align='right'><b>{v.tarado:.1f}</b></td>"
            f"<td align='right'>{v.p_parada:.1f}</td>"
            f"<td align='right'>{previo.tramos} → {b.tramos}</td>"
            f"<td align='right'>{previo.longitud:.0f} → {b.longitud:.0f}</td></tr>")
        previo = b
    partes.append(
        tr("<table border='1' cellspacing='0' cellpadding='3'><tr><th>Nudo</th>"
        "<th>Cota (m)</th><th>Marcha (m)</th><th>Tarado (m)</th><th>Parada sin ella (m)</th>"
        "<th>Tuberías sobre su clase</th><th>Metros</th></tr>") + "".join(filas) + "</table>")
    d = res.despues
    if d.tramos == 0:
        partes.append(tr("<p><b>Con eso ninguna tubería pasa su clase con la red parada.</b></p>"))
    else:
        partes.append(tr("<p>Quedan {d_tramos} tubería(s) sobre su clase ({d_longitud:.0f} m, hasta {d_peor:.1f} m de más): esas hay que subirlas de clase.</p>").format(d_tramos=d.tramos, d_longitud=d.longitud, d_peor=d.peor))
    if ahorro:
        partes.append(tr("<p>Tubería que ya no hay que subir de clase: unos {ahorro:,.0f}{moneda_if_moneda_e}, a cambio de las válvulas.</p>").format(ahorro=ahorro, moneda_if_moneda_e=(' ' + moneda) if moneda else '').replace(",", " "))
    partes.append(
        tr("<p><small>El tarado es el más bajo que no se abre regando: la mayor presión de marcha del nudo más el {margen_100:.0f} por ciento (o {margen_minimo:g} m). La válvula descarga agua mientras está abierta: llévela a un desagüe o de vuelta al reservorio, y dimensiónela con el fabricante para el caudal de la bomba a esa presión. Aguas arriba de ella se supone, del lado seguro, la presión de cierre de la bomba. No entra en la simulación del golpe de ariete.").format(margen_100=MARGEN * 100, margen_minimo=MARGEN_MINIMO)
        + (" " + nota_velocidad if nota_velocidad else "") + "</small></p>")
    return "".join(partes)
