"""Ubicar las válvulas de las subunidades en la red: una a la entrada de cada una.

Lo que propone «Reguladoras» (o lo que elija el usuario) se pone en el diseño
para calcularlo con EPANET: en el primer medio metro del portalateral de cada
subunidad, ese trozo pasa a ser la válvula. Con un hidrante que sirve a dos
subunidades salen dos válvulas, una delante de cada portalateral, que es como
se monta en campo.

El nodo que queda a la salida de la válvula se llama como el hidrante y la
subunidad («P02-S05»), así la subunidad que cuelga de él se sigue
reconociendo en las tablas («SU-P02-S05»).

Si la subunidad ya tiene una válvula a la entrada, se le cambian el tipo y la
consigna en vez de poner otra.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from qgis.core import QgsVectorLayer

from ..core import cabezal as cabezal_mod
from ..core.red import Red, TipoTramo, TipoValvula
from . import topologia as topo
from .insertar_bomba import _cambiar, _cortar_desde, _feature, _sin_tuberia

LARGO_VALVULA = 0.5        # m del portalateral que pasa a ser la válvula


@dataclass
class Eleccion:
    """Una válvula para una subunidad."""

    subunidad: str               # id de la subunidad («SU-P02-S05»)
    cabecera: str                # el hidrante del que sale
    tramos: List[str]            # sus tramos (para encontrar su portalateral)
    sector: str = ""             # el polígono («S05»)
    tipo: TipoValvula = TipoValvula.PRV
    consigna: float = 0.0


@dataclass
class ResultadoValvulas:
    puestas: List[str] = field(default_factory=list)       # ids de las válvulas nuevas
    cambiadas: List[str] = field(default_factory=list)     # las que ya estaban
    mensajes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.puestas or self.cambiadas)


def _entrada(red: Red, e: Eleccion) -> Optional[str]:
    """El tramo por el que el agua entra a la subunidad desde su cabecera."""
    suyos = set(e.tramos)
    for t in red.tramos.values():
        if t.id in suyos and e.cabecera in (t.nodo_ini, t.nodo_fin) \
                and t.tipo in (TipoTramo.PORTALATERAL, TipoTramo.LATERAL):
            return t.id
    return None


def _valvula_existente(red: Red, e: Eleccion) -> Optional[str]:
    """Una válvula que ya llega a la cabecera desde arriba, solo para esta subunidad."""
    padre = red.arbol()
    enlace = padre.get(e.cabecera)
    if enlace is None:
        return None
    t = red.tramos.get(enlace[1])
    if t is None or not t.es_valvula or cabezal_mod.es_tramo_cabezal(t):
        return None
    # que no sea el cabezal ni una válvula de la que cuelguen otras subunidades
    hijos = [x for x in red.tramos.values()
             if e.cabecera in (x.nodo_ini, x.nodo_fin) and x.id != t.id]
    if any(x.subunidad and e.sector and x.subunidad != e.sector for x in hijos):
        return None
    return t.id


def ubicar(capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer, red: Red,
           elecciones: List[Eleccion]) -> ResultadoValvulas:
    res = ResultadoValvulas()
    num = topo.Numerador(capa_nodos, capa_tramos)
    for e in elecciones:
        datos = {
            "tipo": TipoTramo.VALVULA.value,
            "valvula": e.tipo.value,
            "consigna": round(float(e.consigna), 3),
            "etiqueta": f"{e.tipo.value} {e.sector or e.subunidad}",
        }
        ya = _valvula_existente(red, e)
        if ya:
            _cambiar(capa_tramos, ya, datos)
            res.cambiadas.append(ya)
            continue
        tid = _entrada(red, e)
        if tid is None:
            res.mensajes.append(f"{e.subunidad}: no encontré el portalateral que sale de "
                                f"{e.cabecera}.")
            continue
        tubo = _feature(capa_tramos, tid)
        di = float(tubo["di_mm"] or 0.0) if tubo is not None and \
            capa_tramos.fields().indexOf("di_mm") >= 0 else 0.0
        # nodo nuevo siempre: con dos portalaterales que salen juntos del mismo
        # hidrante, el corte del segundo cae sobre la salida de la válvula del
        # primero, y reusarla (y renombrarla) dejaba a aquella válvula y a su
        # portalateral apuntando a un nodo que ya no existía (0.103)
        trozo, nuevo, resto, error = _cortar_desde(capa_nodos, capa_tramos, tid,
                                                   e.cabecera, LARGO_VALVULA, reusar=False)
        if error:
            res.mensajes.append(f"{e.subunidad}: {error}")
            continue
        vid = num.nuevo("V")
        _cambiar(capa_tramos, trozo, {
            **_sin_tuberia(capa_tramos), **datos, "id": vid,
            "diam_val": round(di, 2) if di > 0 else 50.0,
            "subunidad": e.sector,
        })
        # el portalateral conserva su id; la salida de la válvula, un nombre que
        # diga de qué subunidad es
        if resto != tid and _feature(capa_tramos, tid) is None:
            _cambiar(capa_tramos, resto, {"id": tid})
            resto = tid
        nombre = f"{e.cabecera}-{e.sector}" if e.sector else f"{e.cabecera}-V"
        if _feature(capa_nodos, nombre) is None:
            _cambiar(capa_nodos, nuevo, {"id": nombre, "etiqueta": f"salida de {vid}"})
            for t_id in (vid, resto):
                f = _feature(capa_tramos, t_id)
                if f is None:
                    continue
                cambios = {}
                if str(f["nodo_ini"]) == str(nuevo):
                    cambios["nodo_ini"] = nombre
                if str(f["nodo_fin"]) == str(nuevo):
                    cambios["nodo_fin"] = nombre
                if cambios:
                    _cambiar(capa_tramos, t_id, cambios)
        res.puestas.append(vid)
    capa_nodos.triggerRepaint()
    capa_tramos.triggerRepaint()
    if res.puestas:
        res.mensajes.insert(0, f"{len(res.puestas)} válvula(s) puestas a la entrada de su "
                               f"subunidad: {', '.join(res.puestas[:8])}"
                               + ("…" if len(res.puestas) > 8 else "") + ".")
    if res.cambiadas:
        res.mensajes.append(f"{len(res.cambiadas)} válvula(s) que ya estaban cambian de tipo "
                            f"o consigna: {', '.join(res.cambiadas[:8])}.")
    return res
