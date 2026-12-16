"""Dimensionar la conducción por presión, con los turnos.

Puro Python: no importa nada de QGIS.

«Predimensionar» elige el diámetro de la conducción por velocidad. Con eso la
matriz puede perder tanto hasta una subunidad lejana que su emisor más
desfavorable no llegue a la presión que pide (el mínimo de compensación más el
margen, en un autocompensante), aunque la reductora de su entrada esté abierta
del todo. Caso real (uva, 48 ha): S26, S31 y S32, colgadas de P09 y P010,
se quedaban entre 7.5 y 8.9 m con 9 m pedidos, en el turno T3.

Aquí se agrandan los tramos de conducción del camino de cada subunidad que no
llega, el más rentable cada vez, hasta que todas lleguen:

* el **déficit** de cada subunidad es lo que le falta a su emisor más
  desfavorable (`-holgura` de `subunidades.evaluar`); con una reductora a la
  entrada, lo que falta antes de la válvula, porque si la válvula está
  rebajando la solución es subir la consigna, no el tubo;
* agrandar un tramo al diámetro siguiente de su mismo material y clase baja
  su pérdida, con el caudal que lleva **en el turno** de cada subunidad que
  cuelga de él, y esa presión la gana entera la subunidad: los emisores
  autocompensantes piden el mismo caudal y la bomba da la misma altura con el
  mismo caudal;
* se elige el agrandamiento que más déficit quita por cada sol (o, sin
  precios en el catálogo, por cada metro cúbico de tubería más), se aplica y
  se repite;
* al final, ningún tramo queda más chico que uno de aguas abajo.

Lo que la tubería más grande del catálogo no alcanza a dar se dice: es altura
de bomba que falta. Es una propuesta sobre la red calculada; después hay que
volver a calcular para confirmarla.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import hidraulica as hyd
from .red import Red, TipoTramo
from .i18n import tr
from .i18n import tr

CONDUCCION = (TipoTramo.MATRIZ, TipoTramo.SECUNDARIA, TipoTramo.IMPULSION)
#: lo que se da por cumplido, m
TOLERANCIA_M = 0.05
#: agrandamientos como máximo
MAX_PASOS = 500


@dataclass
class Cambio:
    tramo: str
    antes: object                 # Tuberia
    despues: object               # Tuberia
    longitud: float
    costo: float                  # de más, en moneda del proyecto (0 sin precios)
    por_telescopio: bool = False  # lo agrandó la regla de no ir de menos a más


@dataclass
class ResultadoPresion:
    cambios: List[Cambio] = field(default_factory=list)
    #: subunidad -> (turno, déficit antes, déficit después), m
    deficits: Dict[str, Tuple[int, float, float]] = field(default_factory=dict)
    costo_total: float = 0.0
    sin_precios: bool = False
    mensajes: List[str] = field(default_factory=list)

    @property
    def pendientes(self) -> Dict[str, float]:
        """Las que siguen sin llegar: subunidad -> lo que falta, m."""
        return {s: d for s, (_t, _a, d) in self.deficits.items() if d > TOLERANCIA_M}


def _hf(tramo, tub, q: float, parametros) -> float:
    """Pérdida del tramo con la tubería `tub` y el caudal `q`, como el solver."""
    if q <= 0 or tub is None or tub.di_mm <= 0:
        return 0.0
    perdida = hyd.hf(q, tramo.longitud_hidraulica, tub.di_m, parametros.metodo_perdida,
                     tub.c_hw, tub.rug_mm)
    if parametros.incluir_perdidas_locales:
        if tramo.k_local > 0:
            perdida += hyd.hf_local(q, tub.di_m, tramo.k_local)
        else:
            perdida *= 1.0 + parametros.factor_perdidas_locales
    return perdida


def _camino(red: Red, desde: str, arbol=None) -> List[str]:
    """Los tramos de conducción entre `desde` y la fuente."""
    arbol = arbol if arbol is not None else red.arbol()
    salida, actual, vistos = [], desde, set()
    while actual in arbol and arbol[actual] is not None and actual not in vistos:
        vistos.add(actual)
        padre, tid = arbol[actual]
        t = red.tramos.get(tid)
        if t is not None and t.tipo in CONDUCCION and t.tuberia is not None:
            salida.append(tid)
        actual = padre
    return salida


def _turno_de(su, redes_turnos) -> Tuple[Optional[int], Optional[Red]]:
    """El turno en que riega la subunidad: el de la red en que sus emisores dan agua."""
    for numero, r in redes_turnos or ():
        if su.cabecera not in r.nodos:
            continue
        consumo = [n for n in su.nodos if r.nodos.get(n) is not None
                   and r.nodos[n].es_consumo][:20]
        if any((r.nodos[n].caudal_emitido_m3s or 0) > 0 for n in consumo):
            return numero, r
    return None, None


def _reductora(red: Red, cabecera: str) -> Optional[Tuple[str, str]]:
    """(tramo, nodo de entrada) de la reductora que da a la cabecera, si la hay."""
    from .red import TipoValvula

    for t in red.tramos.values():
        if t.tipo == TipoTramo.VALVULA and t.valvula == TipoValvula.PRV \
                and cabecera in (t.nodo_ini, t.nodo_fin):
            return t.id, (t.nodo_ini if t.nodo_fin == cabecera else t.nodo_fin)
    return None


def deficit_de_conduccion(red: Red, su, r_turno: Red) -> Optional[float]:
    """Lo que le falta a la subunidad y que la conducción puede dar, m.

    Sin reductora, lo que le falta a su emisor más desfavorable (`-holgura`).
    Con reductora, lo que falta **antes** de la válvula: la entrada necesaria
    menos lo que le llega en su turno. Si la válvula está rebajando presión, a
    la subunidad no le falta conducción sino consigna, y eso lo arregla el
    reajuste de consignas, no un tubo más grueso.
    """
    holgura = getattr(su, "holgura", None)
    if holgura is None:
        return None
    prv = _reductora(red, su.cabecera)
    if prv is None or getattr(su, "p_entrada_necesaria", None) is None:
        return max(0.0, -holgura)
    _tid, entrada = prv
    nodo = r_turno.nodos.get(entrada) or red.nodos.get(entrada)
    if nodo is None or nodo.presion is None:
        return max(0.0, -holgura)
    return max(0.0, su.p_entrada_necesaria - nodo.presion)


def _siguiente(catalogo, tub):
    """El diámetro siguiente del mismo material y clase; None si es el mayor."""
    lista = catalogo.filtrar(tub.material, tub.pn_bar) or catalogo.filtrar(tub.material)
    for t in lista:
        if t.di_mm > tub.di_mm + 1e-6:
            return t
    return None


def _precio(catalogo, tub) -> float:
    """El precio por metro de `tub`: el suyo o, si no lo trae, el del catálogo."""
    if tub.costo > 0:
        return tub.costo
    for t in catalogo.filtrar(tub.material, tub.pn_bar) or catalogo.filtrar(tub.material):
        if abs(t.di_mm - tub.di_mm) < 0.05 or t.nominal == tub.nominal:
            return t.costo
    return 0.0


def _costo(tub_a, tub_b, largo: float, con_precios: bool, catalogo=None) -> float:
    if con_precios:
        return max((_precio(catalogo, tub_b) - _precio(catalogo, tub_a)) * largo, 1e-6)
    # sin precios: el volumen de tubería de más, que sigue al costo
    return max((tub_b.di_mm ** 2 - tub_a.di_mm ** 2) * largo * 1e-6, 1e-9)


def dimensionar(red: Red, subunidades, redes_turnos: Sequence, catalogo,
                tolerancia: float = TOLERANCIA_M) -> ResultadoPresion:
    """Agranda la conducción hasta que todas las subunidades lleguen a su presión.

    `red` es la red calculada (por turnos, compuesta), con sus tuberías; no se
    toca: el resultado dice qué cambiar. `subunidades`, las de
    `subunidades.evaluar` sobre ella. `redes_turnos`, [(turno, red del turno ya
    calculada)]; sin turnos, [(0, red)].
    """
    res = ResultadoPresion()
    redes_turnos = list(redes_turnos or ()) or [(0, red)]
    p = red.parametros
    arbol = red.arbol()

    # déficit, turno y camino de cada subunidad
    deficit: Dict[str, float] = {}
    caminos: Dict[str, List[str]] = {}
    caudal: Dict[str, Dict[str, float]] = {}       # subunidad -> tramo -> Q en su turno
    for su in subunidades or ():
        numero, r = _turno_de(su, redes_turnos)
        if r is None:
            continue
        d = deficit_de_conduccion(red, su, r)
        if d is None:
            continue
        res.deficits[su.id] = (numero, d, d)
        if d <= tolerancia:
            continue
        deficit[su.id] = d
        caminos[su.id] = _camino(red, su.cabecera, arbol)
        caudal[su.id] = {tid: abs(r.tramos[tid].caudal_m3s or 0.0)
                         for tid in caminos[su.id] if tid in r.tramos}
    if not deficit:
        res.mensajes.append(tr("Todas las subunidades llegan a su presión: no hace falta "
                            "agrandar la conducción."))
        return res

    actual = {tid: red.tramos[tid].tuberia for ids in caminos.values() for tid in ids}
    original = dict(actual)
    con_precios = all(_precio(catalogo, t) > 0 for t in actual.values()) and all(
        (_siguiente(catalogo, t) is None or _siguiente(catalogo, t).costo > 0)
        for t in actual.values())
    res.sin_precios = not con_precios

    # aguas arriba de cada tramo, por conducción, hasta la fuente
    arriba_de: Dict[str, List[str]] = {}
    for ids in caminos.values():
        for i, tid in enumerate(ids):
            arriba_de.setdefault(tid, ids[i + 1:])

    def _al_menos(tub, di_mm):
        while tub is not None and tub.di_mm + 1e-6 < di_mm:
            tub = _siguiente(catalogo, tub)
        return tub

    def plan_de(tid, nueva):
        """{tramo: tubería} de agrandar `tid` a `nueva`: con los de aguas arriba que
        quedarían más chicos, para no ir de menos a más. None si no se puede."""
        plan = {tid: nueva}
        for a in arriba_de.get(tid, []):
            if actual[a].material != nueva.material or actual[a].di_mm + 1e-6 >= nueva.di_mm:
                continue
            sube = _al_menos(actual[a], nueva.di_mm)
            if sube is None:
                return None
            plan[a] = sube
        return plan

    def ganancias(plan):
        salida = {}
        for s, d in deficit.items():
            if d <= tolerancia:
                continue
            g = 0.0
            for tid, tub in plan.items():
                if tid in caudal[s]:
                    q = caudal[s][tid]
                    g += _hf(red.tramos[tid], actual[tid], q, p) - _hf(red.tramos[tid], tub, q, p)
            if g:
                salida[s] = g
        return salida

    por_regla = set()              # agrandados para no ir de menos a más
    for _ in range(MAX_PASOS):
        if all(d <= tolerancia for d in deficit.values()):
            break
        mejor = None
        for tid in {t for s, ids in caminos.items() if deficit[s] > tolerancia for t in ids}:
            nueva = _siguiente(catalogo, actual[tid])
            if nueva is None:
                continue
            plan = plan_de(tid, nueva)
            if plan is None:
                continue
            g = ganancias(plan)
            util = sum(min(deficit[s], v) for s, v in g.items() if v > 0)
            if util <= 1e-6:
                continue
            costo = sum(_costo(actual[k], tub, red.tramos[k].longitud, con_precios, catalogo)
                        for k, tub in plan.items())
            ratio = util / costo
            if mejor is None or ratio > mejor[0]:
                mejor = (ratio, tid, plan, g)
        if mejor is None:
            break
        _r, elegido, plan, g = mejor
        actual.update(plan)
        por_regla |= set(plan) - {elegido}
        por_regla.discard(elegido)
        for s, v in g.items():
            deficit[s] = max(0.0, deficit[s] - v)

    # ningún tramo más chico que uno de aguas abajo
    telescopio = set()
    cambio = True
    while cambio:
        cambio = False
        for tid in list(actual):
            t = red.tramos[tid]
            arriba = None
            for abajo, otro in ((t.nodo_fin, t.nodo_ini), (t.nodo_ini, t.nodo_fin)):
                e = arbol.get(abajo)
                if e is not None and e[1] == tid:
                    arriba = otro
                    break
            enlace = arbol.get(arriba) if arriba is not None else None
            if not enlace:
                continue
            padre = red.tramos.get(enlace[1])
            if padre is None or padre.tipo not in CONDUCCION or padre.tuberia is None:
                continue
            tub_padre = actual.get(padre.id, padre.tuberia)
            if tub_padre.di_mm + 1e-6 < actual[tid].di_mm and \
                    tub_padre.material == actual[tid].material:
                # el padre sube hasta el diámetro del hijo, en su clase
                sube = tub_padre
                while sube is not None and sube.di_mm + 1e-6 < actual[tid].di_mm:
                    sube = _siguiente(catalogo, sube)
                if sube is None:
                    continue
                if padre.id not in original:
                    original[padre.id] = padre.tuberia
                actual[padre.id] = sube
                telescopio.add(padre.id)
                cambio = True
                # lo que gana cada subunidad que pasa por el padre
                for s in deficit:
                    if padre.id in caudal[s]:
                        q = caudal[s][padre.id]
                        deficit[s] = max(0.0, deficit[s] - (
                            _hf(padre, tub_padre, q, p) - _hf(padre, sube, q, p)))

    for tid, tub in actual.items():
        antes = original[tid]
        if tub is antes or abs(tub.di_mm - antes.di_mm) < 1e-6:
            continue
        largo = red.tramos[tid].longitud
        costo = ((_precio(catalogo, tub) - _precio(catalogo, antes)) * largo
                 if con_precios else 0.0)
        res.cambios.append(Cambio(tid, antes, tub, largo, costo,
                                  tid in telescopio or tid in por_regla))
    res.cambios.sort(key=lambda c: c.tramo)
    res.costo_total = sum(c.costo for c in res.cambios)
    for s, (numero, antes, _d) in list(res.deficits.items()):
        res.deficits[s] = (numero, antes, deficit.get(s, 0.0) if antes > tolerancia else antes)

    n = len([d for _t, d, _x in res.deficits.values() if d > tolerancia])
    largo = sum(c.longitud for c in res.cambios)
    if res.cambios:
        texto = (tr("{n} subunidad(es) no llegaban a su presión. Agrandando {len_res_cambios} tramo(s) de conducción ({largo:.0f} m)").format(n=n, len_res_cambios=len(res.cambios), largo=largo))
        texto += (tr(", con un costo de más de {res_costo_total:,.0f}").format(res_costo_total=res.costo_total).replace(",", " ")
                  if con_precios else tr(" (sin precios en el catálogo: se eligió por el "
                  "menor volumen de tubería de más)"))
        texto += tr(", llegan todas.") if not res.pendientes else "."
        res.mensajes.append(texto)
    pend = res.pendientes
    if pend:
        peor = max(pend.values())
        res.mensajes.append(
            tr("{len_pend} subunidad(es) siguen sin llegar aun con los diámetros mayores del catálogo en su camino (").format(len_pend=len(pend)) + ", ".join(f"{s}: faltan {d:.1f} m"
                                                  for s, d in sorted(pend.items())[:6])
            + tr("): hace falta unos {peor:.1f} m más de bomba en ese turno.").format(peor=peor))
    return res


def tabla_html(res: ResultadoPresion) -> str:
    filas = "".join(
        f"<tr><td>{c.tramo}</td><td align='right'>{c.longitud:.0f}</td>"
        f"<td>{c.antes.nominal} {c.antes.clase}</td><td><b>{c.despues.nominal}</b> "
        f"{c.despues.clase}</td>"
        f"<td align='right'>{c.costo:,.0f}</td>"
        f"<td>{'para no ir de menos a más' if c.por_telescopio else ''}</td></tr>"
        .replace(",", " ")
        for c in res.cambios
    )
    deficits = "".join(
        f"<tr><td>{s}</td><td>T{t}</td><td align='right'>{a:.2f}</td>"
        f"<td align='right'>{d:.2f}</td></tr>"
        for s, (t, a, d) in sorted(res.deficits.items()) if a > TOLERANCIA_M
    )
    partes = [tr("<h3>Conducción por presión</h3>")]
    partes += [f"<p>{m}</p>" for m in res.mensajes]
    if res.cambios:
        partes.append(
            tr("<table border='1' cellspacing='0' cellpadding='3'><tr><th>Tramo</th>"
            "<th>L (m)</th><th>Antes</th><th>Después</th><th>Costo de más</th><th></th></tr>")
            + filas + "</table>")
    if deficits:
        partes.append(
            tr("<p>Lo que le faltaba a cada subunidad y lo que le faltaría después, según la "
            "pérdida que se ahorra (confírmelo calculando de nuevo):</p>"
            "<table border='1' cellspacing='0' cellpadding='3'><tr><th>Subunidad</th>"
            "<th>Turno</th><th>Faltaba (m)</th><th>Faltaría (m)</th></tr>")
            + deficits + "</table>")
    return "".join(partes)
