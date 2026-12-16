"""Resumen de las pérdidas de carga por tipo de tubería.

Puro Python. Se arma después de calcular (con EPANET o con el solver interno)
y responde a la pregunta de diseño: ¿dónde se está yendo la presión?

Tres grupos, que son los de la regla clásica de reparto de la presión:

* **Laterales**;
* **Terciarias** (portalaterales);
* **Conducción**: secundarias, matriz e impulsión.

De cada grupo se da la pérdida **en el camino más exigente** (la mayor suma de
ese grupo entre la fuente y un emisor: en laterales es el lateral que más
pierde de su entrada a su final) y la pérdida **en la ruta crítica**, la que va
de la fuente al emisor con menos presión. Esta segunda suma, más el desnivel,
es la que explica la presión de ese emisor, y por eso se da su reparto en
porcentaje. Las pérdidas incluyen las locales si están activadas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional

from . import cabezal as cabezal_mod
from .red import Red, TipoTramo
from .i18n import tr
from .i18n import tr

LATERALES, TERCIARIAS, CONDUCCION = "laterales", "terciarias", "conduccion"
GRUPOS = (LATERALES, TERCIARIAS, CONDUCCION)
NOMBRES = {
    LATERALES: "Laterales",
    TERCIARIAS: "Terciarias (portalaterales)",
    CONDUCCION: "Conducción (secundaria, matriz, impulsión)",
}
_GRUPO_DE = {
    TipoTramo.LATERAL: LATERALES,
    TipoTramo.PORTALATERAL: TERCIARIAS,
    TipoTramo.SECUNDARIA: CONDUCCION,
    TipoTramo.MATRIZ: CONDUCCION,
    TipoTramo.IMPULSION: CONDUCCION,
}


@dataclass
class Grupo:
    clave: str
    tramos: int = 0
    longitud: float = 0.0            # m
    maxima: float = 0.0              # m, la mayor suma entre la fuente y un emisor
    nodo_maxima: str = ""            # el emisor de ese camino
    ruta_critica: float = 0.0        # m, en el camino al nodo crítico
    local: float = 0.0               # m, parte local de `ruta_critica`
    v_max: float = 0.0               # m/s
    j_max: float = 0.0               # m/km, gradiente de fricción

    @property
    def nombre(self) -> str:
        return NOMBRES[self.clave]


@dataclass
class ResumenPerdidas:
    grupos: Dict[str, Grupo] = field(default_factory=dict)
    nodo_critico: str = ""
    #: pérdida en el cabezal de riego de la ruta crítica (filtros, fertirriego…)
    cabezal: float = 0.0
    #: presión que quitan a propósito las válvulas de la ruta crítica
    #: (reductoras, sostenedoras…): no es una pérdida de la tubería
    valvulas: float = 0.0

    @property
    def total_ruta(self) -> float:
        return (sum(g.ruta_critica for g in self.grupos.values())
                + self.cabezal + self.valvulas)

    def porcentaje(self, clave: str) -> Optional[float]:
        total = self.total_ruta
        if total <= 0:
            return None
        return 100.0 * self.grupos[clave].ruta_critica / total

    def hay_datos(self) -> bool:
        return any(g.tramos for g in self.grupos.values())

    def frase(self) -> str:
        """Una línea para el registro de mensajes."""
        if not self.nodo_critico or self.total_ruta <= 0:
            return ""
        partes = []
        for clave in GRUPOS:
            g = self.grupos[clave]
            if g.tramos:
                pct = self.porcentaje(clave) or 0.0
                partes.append(f"{g.nombre.split(' (')[0].lower()} {g.ruta_critica:.2f} m "
                              f"({pct:.0f} %)")
        if self.cabezal > 0.005:
            partes.append(f"cabezal {self.cabezal:.2f} m")
        if self.valvulas > 0.005:
            partes.append(tr("válvulas reguladoras {valvulas:.2f} m (presión que quitan a propósito)").format(valvulas=self.valvulas))
        return (tr("Pérdidas de carga hasta {nodo_critico}: {total_ruta:.2f} m; ").format(nodo_critico=self.nodo_critico, total_ruta=self.total_ruta)
                + ", ".join(partes) + ".")


def _hf(tramo) -> float:
    return abs(tramo.hf) if tramo.hf is not None else 0.0


def resumir(red: Red, nodo_critico: Optional[str] = None) -> ResumenPerdidas:
    """Las pérdidas de la red calculada, por grupo.

    Los caminos se toman del árbol que sale de la fuente (`Red.arbol`): en una
    red ramificada, que es lo normal en riego, es el único camino. En una red
    con mallas es el de menos tramos, y la suma es una aproximación.
    """
    r = ResumenPerdidas(grupos={c: Grupo(c) for c in GRUPOS})
    for t in red.tramos.values():
        g = _GRUPO_DE.get(t.tipo)
        if g is None:
            continue
        grupo = r.grupos[g]
        grupo.tramos += 1
        grupo.longitud += t.longitud or 0.0
        if not getattr(t, "es_niple", False):
            grupo.v_max = max(grupo.v_max, abs(t.velocidad or 0.0))
        grupo.j_max = max(grupo.j_max, abs(t.grad_hidraulico or 0.0))

    padre = red.arbol()
    # suma por grupo desde la fuente hasta cada nodo, en orden de recorrido
    acumulado: Dict[str, Dict[str, float]] = {}
    valvulas: Dict[str, float] = {}
    cabezal: Dict[str, float] = {}
    for nid, enlace in padre.items():          # el árbol se llenó en anchura
        if enlace is None:
            acumulado[nid] = {c: 0.0 for c in GRUPOS}
            valvulas[nid] = 0.0
            cabezal[nid] = 0.0
            continue
        anterior, tid = enlace
        base = acumulado.get(anterior)
        if base is None:
            continue
        suma = dict(base)
        v = valvulas.get(anterior, 0.0)
        c = cabezal.get(anterior, 0.0)
        t = red.tramos.get(tid)
        if t is not None:
            g = _GRUPO_DE.get(t.tipo)
            if g is not None:
                suma[g] += _hf(t)
            elif cabezal_mod.es_tramo_cabezal(t):
                c += _hf(t)
            elif t.tipo == TipoTramo.VALVULA:
                v += _hf(t)
        acumulado[nid] = suma
        valvulas[nid] = v
        cabezal[nid] = c

    for n in red.nodos.values():
        if not n.es_consumo or n.id not in acumulado:
            continue
        for c in GRUPOS:
            if acumulado[n.id][c] > r.grupos[c].maxima:
                r.grupos[c].maxima = acumulado[n.id][c]
                r.grupos[c].nodo_maxima = n.id

    if nodo_critico and nodo_critico in acumulado:
        r.nodo_critico = nodo_critico
        for c in GRUPOS:
            r.grupos[c].ruta_critica = acumulado[nodo_critico][c]
        r.valvulas = valvulas.get(nodo_critico, 0.0)
        r.cabezal = cabezal.get(nodo_critico, 0.0)
        # la parte local, recorriendo el camino
        actual = nodo_critico
        while padre.get(actual) is not None:
            anterior, tid = padre[actual]
            t = red.tramos.get(tid)
            g = _GRUPO_DE.get(t.tipo) if t is not None else None
            if g is not None and t.hf_local_m:
                r.grupos[g].local += abs(t.hf_local_m)
            actual = anterior
    return r


CORTOS = {LATERALES: "Laterales", TERCIARIAS: "Terciarias", CONDUCCION: "Conducción"}


def tabla_html(r: ResumenPerdidas) -> str:
    """La sección del resumen del panel.

    El panel es angosto: encabezados cortos, cada celda en una línea, y las
    unidades y los nombres completos en la nota de abajo.
    """
    if not r.hay_datos():
        return ""
    celda = "style='padding:2px 8px 2px 0;white-space:nowrap'"
    der = "style='padding:2px 8px 2px 0;text-align:right;white-space:nowrap'"
    filas = [
        tr("<h4>Pérdidas de carga por tipo de tubería</h4>"),
        tr("<table><tr><th {celda}>Tubería</th><th {der}>L (m)</th><th {der}>Máx. (m)</th>").format(celda=celda, der=der)
        + (tr("<th {der}>Crít. (m)</th><th {der}>%</th>").format(der=der) if r.nodo_critico else "")
        + tr("<th {der}>V máx.</th><th {der}>J máx.</th></tr>").format(der=der),
    ]
    for c in GRUPOS:
        g = r.grupos[c]
        if not g.tramos:
            continue
        fila = (f"<tr><td {celda}>{CORTOS[c]}</td><td {der}>{g.longitud:.0f}</td>"
                f"<td {der}><b>{g.maxima:.2f}</b></td>")
        if r.nodo_critico:
            pct = r.porcentaje(c)
            fila += (f"<td {der}><b>{g.ruta_critica:.2f}</b></td>"
                     f"<td {der}>{'' if pct is None else f'{pct:.0f}'}</td>")
        fila += f"<td {der}>{g.v_max:.2f}</td><td {der}>{g.j_max:.1f}</td></tr>"
        filas.append(fila)
    if r.nodo_critico:
        for nombre, valor in (("Cabezal", r.cabezal), ("Reguladoras", r.valvulas)):
            if valor > 0.005:
                filas.append(f"<tr><td {celda}>{nombre}</td><td></td><td></td>"
                             f"<td {der}><b>{valor:.2f}</b></td><td {der}>"
                             f"{100 * valor / r.total_ruta:.0f}</td><td></td><td></td></tr>")
        filas.append(tr("<tr><td {celda}><b>Total</b></td><td></td><td></td><td {der}><b>{r_total_ruta:.2f}</b></td><td {der}>100</td><td></td><td></td></tr>").format(celda=celda, der=der, r_total_ruta=r.total_ruta))
    filas.append("</table>")
    notas = [tr("Terciarias: portalaterales. Conducción: secundaria, matriz e impulsión."),
             tr("<i>Máx.</i>: la mayor pérdida de ese tipo entre la fuente y un emisor "
             "(en laterales, el lateral que más pierde de su entrada a su final).")]
    if r.nodo_critico:
        texto = (tr("<i>Crít.</i>: en el camino al emisor con menos presión, {r_nodo_critico}; con el desnivel, explica su presión.").format(r_nodo_critico=r.nodo_critico))
        locales = sum(g.local for g in r.grupos.values())
        if locales > 0.005:
            texto += tr(" Incluye {locales:.2f} m de pérdidas locales.").format(locales=locales)
        if r.valvulas > 0.005:
            texto += (tr(" <i>Reguladoras</i>: la presión que quitan a propósito las "
                      "válvulas (reductoras, sostenedoras), no una pérdida de la tubería."))
        notas.append(texto)
    notas.append(tr("<i>V máx.</i> en m/s; <i>J máx.</i>, gradiente de fricción en m/km."))
    filas.append("<p style='font-size:small'>" + "<br>".join(notas) + "</p>")
    return "".join(filas)
