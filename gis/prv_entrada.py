"""La reductora de presión (PRV) a la entrada de cada portalateral (0.141.0).

Al dibujar un portalateral, en vez de dejar solo el hidrante se pone la
válvula que en campo regula la subunidad. En EPANET una válvula es un tramo, así
que ocupa medio metro de tubería:

* Hidrante al inicio o al final (una rama): el primer medio metro del
  portalateral, como hace «Ubicar válvulas».
* Hidrante al centro (dos ramas): una sola válvula antes de que el agua se
  reparta. Si al hidrante llega una tubería, su último medio metro. Si no llega
  ninguna, un tramo corto perpendicular al portalateral, hacia afuera (el lado
  sin laterales): en su extremo queda la toma, donde engancha la tubería que se
  dibuje después, y las ramas no se tocan. Si el hidrante está en medio de una
  tubería que sigue, la válvula baja de ella hacia la subunidad y las dos ramas
  arrancan a su salida.

La consigna sale de la propia subunidad: se calcula sola, con su entrada a una
carga fija, y se pide la presión que necesita su entrada, con la misma regla
que «Reguladoras» (`reguladoras.consigna_de`). Después «Reguladoras» y
«Ubicar válvulas» la pueden ajustar con la red entera.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Set

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

from ..core import geometria as geo
from ..core.i18n import tr
from ..core.red import Nodo, Red, TipoNodo, TipoTramo, TipoValvula
from . import topologia as topo
from .deshacer import escritura
from .insertar_bomba import _cambiar, _feature, _sin_tuberia

LARGO = 0.5                 # m: lo que ocupa la válvula
CARGA_PRUEBA = 30.0         # m sobre la entrada para el primer cálculo de la subunidad


@dataclass
class ResultadoPRV:
    valvula: Optional[str] = None
    consigna: Optional[float] = None
    mensajes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# La consigna: la subunidad, sola
# ---------------------------------------------------------------------------


def consigna_local(red: Red, hidrante: str, tramos: Sequence[str]) -> Optional[float]:
    """La presión que necesita la entrada de la subunidad que cuelga de
    `hidrante` por `tramos`, con el margen de «Reguladoras». None si no sale.

    Se calcula la subunidad sola, con un reservorio en la entrada: dos pasadas,
    la segunda a la carga de la primera respuesta, para que un emisor no
    autocompensante dé su caudal a la presión que va a tener.
    """
    from ..core import reguladoras as reg_mod
    from ..core import solver as solver_mod
    from ..core import subunidades as su_mod

    if hidrante not in red.nodos:
        return None
    propios = [t for t in tramos if t in red.tramos]
    if not propios:
        return None
    sub = Red(parametros=red.parametros)
    for tid in propios:
        t = red.tramos[tid]
        sub.tramos[tid] = copy.deepcopy(t)
        for nid in (t.nodo_ini, t.nodo_fin):
            if nid in red.nodos and nid not in sub.nodos:
                sub.nodos[nid] = copy.deepcopy(red.nodos[nid])
    entrada = sub.nodos.get(hidrante)
    if entrada is None:
        return None
    entrada.carga_fija = None
    # la entrada, alimentada por un reservorio a través de un tubo cortísimo
    plantilla = next((sub.tramos[t] for t in propios
                      if hidrante in (sub.tramos[t].nodo_ini, sub.tramos[t].nodo_fin)
                      and sub.tramos[t].tuberia is not None), None)
    if plantilla is None:
        return None
    sub.nodos["__fuente"] = Nodo("__fuente", TipoNodo.RESERVORIO, entrada.x, entrada.y,
                                 cota=entrada.cota, carga_fija=entrada.cota + CARGA_PRUEBA)
    toma = copy.deepcopy(plantilla)
    toma.id, toma.tipo = "__toma", TipoTramo.MATRIZ
    toma.nodo_ini, toma.nodo_fin, toma.longitud = "__fuente", hidrante, 0.01
    toma.subunidad, toma.factor_salidas, toma.k_local = "", 1.0, 0.0
    sub.tramos["__toma"] = toma

    consigna = None
    for _pasada in range(2):
        try:
            solver_mod.resolver(sub)
            subunidades = su_mod.evaluar(sub)
        except Exception:  # noqa: BLE001 - sin consigna se avisa y se sigue
            return consigna
        su = next((s for s in subunidades if s.cabecera == hidrante), None)
        if su is None or getattr(su, "p_entrada_necesaria", None) is None:
            return consigna
        consigna = reg_mod.consigna_de(su)
        sub.nodos["__fuente"].carga_fija = entrada.cota + max(consigna, 0.5)
    return consigna


# ---------------------------------------------------------------------------
# Dónde va la válvula
# ---------------------------------------------------------------------------


def _extremos(f):
    return str(f["nodo_ini"] or ""), str(f["nodo_fin"] or "")


def tramos_que_tocan(capa_tramos: QgsVectorLayer, nodo: str, fuera_de: Set[str]):
    """Los tramos que llegan a `nodo` y no son del portalateral recién dibujado."""
    return [f for f in capa_tramos.getFeatures()
            if nodo in _extremos(f) and str(f["id"]) not in fuera_de]


def _datos(consigna: float, sector: str) -> dict:
    return {
        "tipo": TipoTramo.VALVULA.value,
        "valvula": TipoValvula.PRV.value,
        "consigna": round(float(consigna), 2),
        "etiqueta": f"{TipoValvula.PRV.value} {sector}".strip(),
        "subunidad": sector,
    }


def _di(f) -> float:
    try:
        return float(f["di_mm"] or 0.0)
    except (KeyError, TypeError, ValueError):
        return 0.0


def en_la_llegada(capa_nodos, capa_tramos, tid: str, hidrante: str, consigna: float,
                  sector: str) -> ResultadoPRV:
    """La válvula en el último medio metro de la tubería que llega al hidrante,
    orientada hacia él (el agua entra por su nodo de inicio)."""
    res = ResultadoPRV(consigna=consigna)
    f = _feature(capa_tramos, tid)
    if f is None:
        res.mensajes.append(tr("No encontré la tubería {tid}.").format(tid=tid))
        return res
    pts = topo._puntos(f.geometry())
    total = geo.longitud(pts)
    if total <= 3 * LARGO / 2:
        res.mensajes.append(tr("La tubería {tid} mide {total:.2f} m: no cabe la válvula.").format(
            tid=tid, total=total))
        return res
    llega_al_final = _extremos(f)[1] == hidrante
    corte = geo.recortar(pts, total - LARGO if llega_al_final else LARGO)[-1]
    di = _di(f)
    r = topo.partir_tramo(capa_nodos, capa_tramos, tid, corte, reusar=False)
    if not r.ok:
        res.mensajes.extend(r.mensajes)
        return res
    primera, segunda = r.ids[1], r.ids[2]
    junto, resto = (segunda, primera) if llega_al_final else (primera, segunda)
    if not llega_al_final:
        # el trozo va del hidrante al nodo nuevo: al revés del agua
        inv = topo.invertir_tramos(capa_tramos, [junto])
        if not inv.ok:
            res.mensajes.extend(inv.mensajes)
            return res
    vid = topo.Numerador(capa_nodos, capa_tramos).nuevo("V")
    _cambiar(capa_tramos, junto, {**_sin_tuberia(capa_tramos), **_datos(consigna, sector),
                                  "id": vid, "diam_val": round(di, 2) if di > 0 else 50.0})
    if resto != tid and _feature(capa_tramos, tid) is None:
        _cambiar(capa_tramos, resto, {"id": tid})
    res.valvula = vid
    return res


def lado_libre(capa_tramos, hidrante_xy, rumbo: float, tramos: Sequence[str]) -> str:
    """«izq» o «der»: el lado del portalateral hacia el que salen menos laterales.

    Ahí va la válvula: fuera de la subunidad, del lado por el que llega el agua
    (un portalateral por el lindero solo tiene laterales hacia adentro).
    """
    ux, uy = math.cos(rumbo), math.sin(rumbo)
    cuenta = {"izq": 0, "der": 0}
    suyos = set(tramos)
    for f in capa_tramos.getFeatures():
        if str(f["id"]) not in suyos or str(f["tipo"]) != TipoTramo.LATERAL.value:
            continue
        pts = topo._puntos(f.geometry())
        if not pts:
            continue
        x, y = pts[-1]
        cruz = ux * (y - hidrante_xy[1]) - uy * (x - hidrante_xy[0])
        if abs(cruz) > 1e-6:
            cuenta["izq" if cruz > 0 else "der"] += 1
    return "der" if cuenta["izq"] > cuenta["der"] else "izq"


def _rumbo_de_ramas(capa_tramos, hidrante: str, ramas) -> Optional[float]:
    for t in ramas:
        f = _feature(capa_tramos, t)
        if f is None or hidrante not in _extremos(f):
            continue
        pts = topo._puntos(f.geometry())
        if _extremos(f)[1] == hidrante:
            pts = list(reversed(pts))
        if len(pts) > 1:
            return math.atan2(pts[1][1] - pts[0][1], pts[1][0] - pts[0][0])
    return None


def con_toma(capa_nodos, capa_tramos, hidrante: str, ramas: Sequence[str],
             tramos: Sequence[str], consigna: float, sector: str) -> ResultadoPRV:
    """Hidrante al centro sin tubería que llegue: la válvula sale del hidrante
    hacia afuera, perpendicular al portalateral, por el lado sin laterales. Su
    otro extremo es la toma, donde engancha la tubería que se dibuje después.
    Las ramas no se tocan."""
    res = ResultadoPRV(consigna=consigna)
    nodo = _feature(capa_nodos, hidrante)
    rumbo = _rumbo_de_ramas(capa_tramos, hidrante, ramas)
    if nodo is None or rumbo is None:
        res.mensajes.append(tr("No encontré el hidrante {h} o sus ramas.").format(h=hidrante))
        return res
    p0 = nodo.geometry().asPoint()
    lado = lado_libre(capa_tramos, (p0.x(), p0.y()), rumbo, tramos)
    toma = geo.perpendicular((p0.x(), p0.y()), rumbo, LARGO, lado)
    tid = f"{hidrante}-T"
    if _feature(capa_nodos, tid) is not None:
        tid = topo.Numerador(capa_nodos, capa_tramos).nuevo("N")
    nuevo = QgsFeature(capa_nodos.fields())
    nuevo.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*toma)))
    for campo in capa_nodos.fields().names():
        if campo not in ("fid",):
            nuevo[campo] = nodo[campo]
    nuevo["id"] = tid
    nuevo["tipo"] = TipoNodo.UNION.value
    if capa_nodos.fields().indexOf("etiqueta") >= 0:
        nuevo["etiqueta"] = tr("toma de la reductora")
    escritura(capa_nodos).addFeatures([nuevo])
    di = max((_di(f) for f in (_feature(capa_tramos, t) for t in ramas) if f is not None),
             default=0.0)
    vid = topo.Numerador(capa_nodos, capa_tramos).nuevo("V")
    valvula = QgsFeature(capa_tramos.fields())
    valvula.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*toma), p0]))
    valores = {**_datos(consigna, sector), "id": vid, "nodo_ini": tid, "nodo_fin": hidrante,
               "longitud": LARGO, "abierto": 1, "diam_val": round(di, 2) if di > 0 else 50.0}
    for campo, valor in valores.items():
        if capa_tramos.fields().indexOf(campo) >= 0:
            valvula[campo] = valor
    escritura(capa_tramos).addFeatures([valvula])
    res.valvula = vid
    return res


def con_derivacion(capa_nodos, capa_tramos, hidrante: str, ramas: Sequence[str],
                   consigna: float, sector: str,
                   ramas_y_laterales: Sequence[str] = ()) -> ResultadoPRV:
    """La válvula en un tramo corto, perpendicular al portalateral: del hidrante
    sale la válvula y las ramas arrancan en su salida.

    Para el hidrante al centro cuando no llega ninguna tubería (la que se dibuje
    después engancha al hidrante, antes de la válvula) o cuando el hidrante está
    en medio de una tubería que sigue.
    """
    res = ResultadoPRV(consigna=consigna)
    nodo = _feature(capa_nodos, hidrante)
    primeras = [f for f in (_feature(capa_tramos, t) for t in ramas) if f is not None
                and hidrante in _extremos(f)]
    if nodo is None or not primeras:
        res.mensajes.append(tr("No encontré el hidrante {h} o sus ramas.").format(h=hidrante))
        return res
    p0 = nodo.geometry().asPoint()
    pts = topo._puntos(primeras[0].geometry())
    if _extremos(primeras[0])[1] == hidrante:
        pts = list(reversed(pts))
    rumbo = math.atan2(pts[1][1] - pts[0][1], pts[1][0] - pts[0][0]) if len(pts) > 1 else 0.0
    # hacia adentro: las ramas bajan de la tubería que sigue a su salida
    afuera = lado_libre(capa_tramos, (p0.x(), p0.y()), rumbo, ramas_y_laterales or ramas)
    salida = geo.perpendicular((p0.x(), p0.y()), rumbo, LARGO,
                               "der" if afuera == "izq" else "izq")
    sid = f"{hidrante}-{sector}" if sector else f"{hidrante}-V"
    if _feature(capa_nodos, sid) is not None:
        sid = topo.Numerador(capa_nodos, capa_tramos).nuevo("N")
    nuevo = QgsFeature(capa_nodos.fields())
    nuevo.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*salida)))
    for campo in capa_nodos.fields().names():
        if campo not in ("fid",):
            nuevo[campo] = nodo[campo]
    nuevo["id"] = sid
    nuevo["tipo"] = TipoNodo.HIDRANTE.value      # la cabecera de la subunidad
    if capa_nodos.fields().indexOf("etiqueta") >= 0:
        nuevo["etiqueta"] = tr("salida de la reductora")
    escritura(capa_nodos).addFeatures([nuevo])
    # el hidrante queda como la toma, antes de la válvula
    _cambiar(capa_nodos, hidrante, {"tipo": TipoNodo.UNION.value})
    # las ramas arrancan en la salida: su primer vértice se va con ella
    cambios_geo = {}
    for f in primeras:
        ini, fin = _extremos(f)
        vertices = topo._puntos(f.geometry())
        if ini == hidrante:
            vertices[0] = salida
            _cambiar(capa_tramos, str(f["id"]), {"nodo_ini": sid,
                                                 "longitud": round(geo.longitud(vertices), 3)})
        else:
            vertices[-1] = salida
            _cambiar(capa_tramos, str(f["id"]), {"nodo_fin": sid,
                                                 "longitud": round(geo.longitud(vertices), 3)})
        cambios_geo[f.id()] = QgsGeometry.fromPolylineXY([QgsPointXY(*v) for v in vertices])
    escritura(capa_tramos).changeGeometryValues(cambios_geo)
    di = max((_di(f) for f in primeras), default=0.0)
    vid = topo.Numerador(capa_nodos, capa_tramos).nuevo("V")
    valvula = QgsFeature(capa_tramos.fields())
    valvula.setGeometry(QgsGeometry.fromPolylineXY([p0, QgsPointXY(*salida)]))
    valores = {**_datos(consigna, sector), "id": vid, "nodo_ini": hidrante, "nodo_fin": sid,
               "longitud": LARGO, "abierto": 1, "diam_val": round(di, 2) if di > 0 else 50.0}
    for campo, valor in valores.items():
        if capa_tramos.fields().indexOf(campo) >= 0:
            valvula[campo] = valor
    escritura(capa_tramos).addFeatures([valvula])
    res.valvula = vid
    return res


def sin_hidrante(capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer,
                 valvula: Optional[str], hidrante: str) -> None:
    """Con la reductora puesta, la entrada ya no es un hidrante: sus nodos pasan
    a uniones. Lo que se ve es la válvula, y el metrado no cuenta además un
    hidrante en la misma toma."""
    ids = {hidrante}
    f = _feature(capa_tramos, valvula) if valvula else None
    if f is not None:
        ids.update(_extremos(f))
    for nid in ids:
        n = _feature(capa_nodos, nid)
        if n is not None and str(n["tipo"]) == TipoNodo.HIDRANTE.value:
            _cambiar(capa_nodos, nid, {"tipo": TipoNodo.UNION.value})


def poner(capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer, red: Red,
          hidrante: str, tramos: Sequence[str], sector: str, centro: bool) -> ResultadoPRV:
    """Pone la PRV del portalateral recién dibujado (`tramos`, que cuelgan de
    `hidrante`) con la consigna de su subunidad, y la entrada deja de ser un
    hidrante."""
    res = _poner(capa_nodos, capa_tramos, red, hidrante, tramos, sector, centro)
    if res.valvula:
        sin_hidrante(capa_nodos, capa_tramos, res.valvula, hidrante)
    return res


def ramas_en(capa_tramos: QgsVectorLayer, hidrante: str, tramos: Sequence[str]) -> List[str]:
    """Los tramos de portalateral de `tramos` que arrancan en el hidrante."""
    suyos = set(tramos)
    return [str(f["id"]) for f in capa_tramos.getFeatures()
            if str(f["id"]) in suyos and str(f["tipo"]) == TipoTramo.PORTALATERAL.value
            and hidrante in _extremos(f)]


def _poner(capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer, red: Red,
           hidrante: str, tramos: Sequence[str], sector: str, centro: bool) -> ResultadoPRV:
    from . import insertar_valvulas as iv

    consigna = consigna_local(red, hidrante, tramos)
    if consigna is None:
        return ResultadoPRV(mensajes=[
            tr("No se pudo calcular la consigna de la reductora de {h}: el portalateral "
               "queda con su hidrante. Póngala con Verificación ▸ Reguladoras y «Ubicar "
               "válvulas» cuando la red esté completa.").format(h=hidrante)])
    propios = set(tramos)
    # dos ramas del portalateral que salen del hidrante son el hidrante al
    # centro, lo diga quien llama o no: una válvula en el arranque de una sola
    # rama dejaría la otra sin regular (0.141.1)
    if not centro and len(ramas_en(capa_tramos, hidrante, tramos)) >= 2:
        centro = True
    if not centro:
        eleccion = iv.Eleccion(subunidad=f"SU-{hidrante}", cabecera=hidrante,
                               tramos=list(tramos), sector=sector, tipo=TipoValvula.PRV,
                               consigna=consigna)
        try:
            r = iv.ubicar(capa_nodos, capa_tramos, red, [eleccion])
        except Exception as exc:  # noqa: BLE001 - una red sin fuente todavía, por ejemplo
            return ResultadoPRV(consigna=consigna, mensajes=[
                tr("No se pudo poner la reductora de {h} ({exc}).").format(h=hidrante, exc=exc)])
        res = ResultadoPRV(valvula=(r.puestas or r.cambiadas or [None])[0], consigna=consigna)
        if not r.ok:
            res.mensajes.extend(r.mensajes)
        return res
    llegan = tramos_que_tocan(capa_tramos, hidrante, propios)
    ya = [f for f in llegan if str(f["tipo"]) == TipoTramo.VALVULA.value]
    if len(llegan) == 1 and ya:
        _cambiar(capa_tramos, str(ya[0]["id"]), {"valvula": TipoValvula.PRV.value,
                                                 "consigna": round(consigna, 2)})
        return ResultadoPRV(valvula=str(ya[0]["id"]), consigna=consigna)
    if len(llegan) == 1:
        return en_la_llegada(capa_nodos, capa_tramos, str(llegan[0]["id"]), hidrante,
                             consigna, sector)
    ramas = [t for t in tramos
             if (lambda f: f is not None and hidrante in _extremos(f))(_feature(capa_tramos, t))]
    if not llegan:
        return con_toma(capa_nodos, capa_tramos, hidrante, ramas, tramos, consigna, sector)
    return con_derivacion(capa_nodos, capa_tramos, hidrante, ramas, consigna, sector,
                          ramas_y_laterales=tramos)
