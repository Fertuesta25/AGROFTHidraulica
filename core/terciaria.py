"""Redimensionar una terciaria (portalateral) ya dibujada.

Puro Python: no importa nada de QGIS.

Al dibujar, el portalateral se dimensiona con lo que se sabe en ese momento.
Después cambian cosas: se alargan laterales, se cambia el emisor, se parte la
subunidad, sube el precio de un diámetro. Aquí se toma el portalateral tal
como está en la red, con el caudal que de verdad cuelga de cada tramo, y se le
vuelve a poner tubería: telescópico óptimo, un diámetro único, o lo que se
elija tramo a tramo.

**Qué tramos.** El camino de tramos de portalateral que pasa por el tramo
elegido: hacia arriba hasta la cabecera (donde llega por algo que no es
portalateral) y hacia abajo mientras no se bifurque. Si se bifurca, la rama
que sigue no se toca y se avisa; su caudal sí cuenta en los tramos de arriba.

**Qué caudal.** El nominal de todo lo que cuelga de cada tramo: emisores
(con su agrupación) y demandas. Es el mismo criterio que al dibujar.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import emisores as em
from .catalogo import CatalogoTuberias, Emisor, Tuberia
from .dimensionado import (
    ResultadoTelescopico,
    SegmentoPortalateral,
    _hf_seg,
    dimensionar_portalateral,
)
from .hidraulica import presion_admisible_20pct
from .red import ParametrosProyecto, Red, TipoNodo, TipoTramo
from .i18n import tr as traducir
from .i18n import tr as traducir


@dataclass
class Terciaria:
    cabecera: str
    tramos: List[str]                       # de aguas arriba a aguas abajo
    segmentos: List[SegmentoPortalateral]   # uno por tramo, con su id
    actuales: List[Optional[Tuberia]]
    emisor: Optional[Emisor] = None         # el modelo más numeroso aguas abajo
    n_emisores: int = 0
    ramas: List[str] = field(default_factory=list)   # tramos que siguen y no se tocan
    avisos: List[str] = field(default_factory=list)

    @property
    def longitud(self) -> float:
        return sum(s.longitud for s in self.segmentos)

    @property
    def caudal_m3s(self) -> float:
        return self.segmentos[0].caudal_m3s if self.segmentos else 0.0

    @property
    def dz(self) -> float:
        return sum(s.dz for s in self.segmentos)


def _hijos(padre) -> Dict[str, List[Tuple[str, str]]]:
    hijos: Dict[str, List[Tuple[str, str]]] = {}
    for nid, enlace in padre.items():
        if enlace is not None:
            hijos.setdefault(enlace[0], []).append((enlace[1], nid))
    return hijos


def extraer(red: Red, id_tramo: str, padre=None,
            solo_camino: bool = False) -> Tuple[Optional[Terciaria], str]:
    """La terciaria que pasa por el tramo dado, o (None, por qué no).

    Con `solo_camino` se queda en los tramos, sin caudales ni emisores: es lo
    que necesita el resaltado bajo el cursor. `padre` (el árbol de la red)
    se puede dar ya hecho.
    """
    t = red.tramos.get(id_tramo)
    if t is None:
        return None, traducir("El tramo {id_tramo} no está en la red.").format(id_tramo=id_tramo)
    if t.tipo != TipoTramo.PORTALATERAL:
        return None, (
            traducir("El tramo {id_tramo} es {t_tipo_value}, no portalateral. Haga clic sobre la terciaria.").format(id_tramo=id_tramo, t_tipo_value=t.tipo.value)
        )
    padre = padre if padre is not None else red.arbol()
    # el extremo de aguas abajo es el que tiene este tramo como enlace al padre
    if padre.get(t.nodo_fin) and padre[t.nodo_fin][1] == id_tramo:
        abajo = t.nodo_fin
    elif padre.get(t.nodo_ini) and padre[t.nodo_ini][1] == id_tramo:
        abajo = t.nodo_ini
    else:
        return None, (
            traducir("El tramo {id_tramo} no cuelga de ninguna fuente: revise la topología con «Sanear topología».").format(id_tramo=id_tramo)
        )

    def es_porta(tid) -> bool:
        x = red.tramos.get(tid)
        return x is not None and x.tipo == TipoTramo.PORTALATERAL

    # hacia arriba, hasta la cabecera
    camino = [id_tramo]
    arriba = padre[abajo][0]
    while padre.get(arriba) is not None and es_porta(padre[arriba][1]):
        camino.insert(0, padre[arriba][1])
        arriba = padre[arriba][0]
    cabecera = arriba
    # hacia abajo, mientras no se bifurque
    hijos = _hijos(padre)
    ramas: List[str] = []
    nodo = abajo
    while True:
        siguen = [(tid, h) for tid, h in hijos.get(nodo, ()) if es_porta(tid)]
        if len(siguen) != 1:
            ramas.extend(tid for tid, _h in siguen)
            break
        camino.append(siguen[0][0])
        nodo = siguen[0][1]

    if solo_camino:
        return Terciaria(cabecera, camino, [], [], None, 0, ramas), ""

    # Un solo recorrido de lo que cuelga de la cabecera: el caudal nominal de
    # cada nodo con todo lo de abajo, y los emisores. Recorrerlo de nuevo para
    # cada tramo hacía que una terciaria de cien salidas tardara un tercio de
    # segundo, y el resaltado lo pide a cada movimiento del ratón.
    orden, pila = [], [cabecera]
    while pila:
        n = pila.pop()
        orden.append(n)
        pila.extend(h for _t, h in hijos.get(n, ()))
    colgado: Dict[str, float] = {}
    cuenta: Counter = Counter()
    modelos: Dict[str, Emisor] = {}
    n_emis = 0
    for n in reversed(orden):
        nodo = red.nodos[n]
        colgado[n] = nodo.caudal_nominal_m3s + sum(colgado[h] for _t, h in hijos.get(n, ()))
        if nodo.tipo == TipoNodo.EMISOR and nodo.emisor is not None:
            k = em.n_emisores(nodo)
            n_emis += k
            cuenta[nodo.emisor.nombre] += k
            if nodo.emisor.nombre not in modelos:
                e = nodo.emisor
                modelos[e.nombre] = e.escalado(e.q_nom_lh / k) if k > 1 else e
    emisor = modelos[cuenta.most_common(1)[0][0]] if cuenta else None

    segmentos, actuales = [], []
    previo = cabecera
    for tid in camino:
        tr = red.tramos[tid]
        sig = tr.nodo_fin if tr.nodo_ini == previo else tr.nodo_ini
        dz = (red.nodos[sig].cota or 0.0) - (red.nodos[previo].cota or 0.0)
        segmentos.append(SegmentoPortalateral(tid, tr.longitud, colgado.get(sig, 0.0), dz))
        actuales.append(tr.tuberia)
        previo = sig

    ter = Terciaria(cabecera, camino, segmentos, actuales, emisor, n_emis, ramas)
    if ramas:
        ter.avisos.append(
            traducir("El portalateral se bifurca al final del tramo {camino_1}: {join_ramas} no se redimensiona{n_if_len_ramas_1_e} aquí, aunque su caudal sí cuenta en los tramos de arriba.").format(camino_1=camino[-1], join_ramas=', '.join(ramas), n_if_len_ramas_1_e='n' if len(ramas) > 1 else '')
        )
    if any(s.caudal_m3s <= 0 for s in segmentos):
        ter.avisos.append(traducir("Algún tramo no lleva caudal: no tiene emisores aguas abajo."))
    return ter, ""


def carga_admisible(ter: Terciaria, parametros: ParametrosProyecto) -> float:
    """La parte del portalateral en la variación de presión de la subunidad."""
    e = ter.emisor
    if e is None:
        return 0.0
    total = presion_admisible_20pct(
        e.p_nom_mca, e.exponente_local(), parametros.tolerancia_caudal,
        e.p_min_mca, e.p_max_mca)
    reparto = min(0.95, max(0.05, getattr(parametros, "reparto_lateral", 0.55) or 0.55))
    return (1.0 - reparto) * total


def proponer(ter: Terciaria, catalogo: CatalogoTuberias, dh_admisible: float,
             parametros: ParametrosProyecto, material: Optional[str] = None,
             pn_bar: Optional[float] = None, telescopico: bool = True,
             max_diametros: int = 3) -> ResultadoTelescopico:
    """El diseño de menor costo que cumple la carga y la velocidad."""
    return dimensionar_portalateral(
        ter.segmentos, catalogo, dh_admisible, parametros=parametros,
        material=material, telescopico=telescopico, max_diametros=max_diametros,
        pn_bar=pn_bar,
    )


def evaluar(ter: Terciaria, tuberias: Sequence[Optional[Tuberia]], dh_admisible: float,
            parametros: ParametrosProyecto) -> ResultadoTelescopico:
    """Cómo queda la terciaria con la tubería que se le dé tramo a tramo."""
    p = parametros
    if len(tuberias) != len(ter.segmentos) or any(t is None for t in tuberias):
        return ResultadoTelescopico(False, [], 0.0, ter.dz, 0.0, dh_admisible, 0.0, 0,
                                    [traducir("Falta la tubería de algún tramo.")])
    asignacion = list(zip(ter.segmentos, tuberias))
    hf = sum(_hf_seg(s, t, p.metodo_perdida) for s, t in asignacion)
    dh = hf + ter.dz
    costo = sum(t.costo * s.longitud for s, t in asignacion)
    mensajes = []
    rapidos = [s.id for s, t in asignacion if t.velocidad(s.caudal_m3s) > p.v_max + 1e-9]
    if rapidos:
        mensajes.append(
            traducir("Velocidad por encima de {p_v_max:g} m/s en {len_rapidos} tramo(s): {join_rapidos_5}{if_len_rapidos_5_e}.").format(p_v_max=p.v_max, len_rapidos=len(rapidos), join_rapidos_5=', '.join(rapidos[:5]), if_len_rapidos_5_e='…' if len(rapidos) > 5 else '')
        )
    if dh > dh_admisible + 1e-9:
        mensajes.append(
            traducir("Pierde {hf:.2f} m y el desnivel suma {ter_dz:+.2f} m: {dh:.2f} m de {dh_admisible:.2f} m admisibles.").format(hf=hf, ter_dz=ter.dz, dh=dh, dh_admisible=dh_admisible)
        )
    crece = [s2.id for (s1, t1), (s2, t2) in zip(asignacion, asignacion[1:])
             if t2.di_mm > t1.di_mm + 1e-9]
    if crece:
        mensajes.append(
            traducir("El diámetro crece aguas abajo en {join_crece_3}: no es un error hidráulico, pero en obra no tiene sentido.").format(join_crece_3=', '.join(crece[:3]))
        )
    distintos = len({(t.material, t.clase, t.nominal) for t in tuberias})
    return ResultadoTelescopico(
        ok=not rapidos and dh <= dh_admisible + 1e-9,
        asignacion=asignacion, hf_total=hf, dz_total=ter.dz, dh_total=dh,
        dh_admisible=dh_admisible, costo=costo, n_diametros=distintos, mensajes=mensajes,
    )


def cambios(ter: Terciaria, tuberias: Sequence[Optional[Tuberia]]) -> Dict[str, Tuberia]:
    """{tramo: tubería} solo de los tramos que cambian."""
    salida = {}
    for tid, actual, nueva in zip(ter.tramos, ter.actuales, tuberias):
        if nueva is None:
            continue
        if actual is None or (actual.material, actual.clase, actual.nominal,
                              round(actual.di_mm, 3)) != (nueva.material, nueva.clase,
                                                          nueva.nominal, round(nueva.di_mm, 3)):
            salida[tid] = nueva
    return salida
