"""Ediciones masivas sobre las capas: emisores por sector y longitud de tramos.

Son las dos operaciones que en una red de riego se hacen a mano una y otra vez:
cambiar el emisor de un sector entero y ajustar un tramo a la longitud que de
verdad mide en campo. Las dos tocan muchos registros a la vez, así que cada
función devuelve un `ResultadoEdicion` con la cuenta de lo que cambió y por qué.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Sequence, Tuple

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsSpatialIndex,
    QgsVectorLayer,
)

from ..core import geometria as geo
from ..core.catalogo import CatalogoEmisores, Emisor
from ..core.red import Red, TipoNodo, TipoTramo
from .deshacer import escritura


@dataclass
class ResultadoEdicion:
    ok: bool = False
    nodos_cambiados: int = 0
    nodos_movidos: int = 0
    tramos_ajustados: int = 0
    tramos_trasladados: int = 0
    emisores_creados: int = 0
    emisores_borrados: int = 0
    # traza resultante de la cadena ajustada, por si hay que rehacer el lateral
    polilinea: List[geo.Punto] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Emisores por sector
# ---------------------------------------------------------------------------


def emisores_en(capa_nodos: QgsVectorLayer, geometria: Optional[QgsGeometry]) -> List[int]:
    """fid de los nodos de tipo emisor dentro de la geometría (todos si es None)."""
    if geometria is None or geometria.isEmpty():
        return [f.id() for f in capa_nodos.getFeatures() if f["tipo"] == TipoNodo.EMISOR.value]
    indice = QgsSpatialIndex(capa_nodos.getFeatures())
    dentro: List[int] = []
    for fid in indice.intersects(geometria.boundingBox()):
        f = capa_nodos.getFeature(fid)
        if not f.isValid() or f["tipo"] != TipoNodo.EMISOR.value:
            continue
        g = f.geometry()
        if g is not None and not g.isEmpty() and geometria.contains(g):
            dentro.append(fid)
    return dentro


def _factor_agrupacion(f: QgsFeature, catalogo: CatalogoEmisores) -> float:
    """Cuántos emisores representa el nodo.

    Los laterales de goteo se esqueletizan agrupando N emisores en un nodo, con
    caudal N veces mayor. Al cambiar de modelo hay que conservar esa relación o
    el sector pasaría de golpe a N veces menos agua.
    """
    actual = catalogo.buscar(str(f["emisor"] or "").strip())
    if actual is None or actual.q_nom_lh <= 0:
        return 1.0
    try:
        q = float(f["q_nom_lh"] or 0.0)
    except (TypeError, ValueError):
        return 1.0
    if q <= 0:
        return 1.0
    factor = q / actual.q_nom_lh
    return factor if factor > 0 else 1.0


def cambiar_emisores(
    capa_nodos: QgsVectorLayer,
    fids: Sequence[int],
    catalogo: CatalogoEmisores,
    emisor: Optional[Emisor] = None,
    q_nom_lh: Optional[float] = None,
) -> ResultadoEdicion:
    """Cambia el modelo o el caudal de los emisores indicados.

    Con `emisor` se reemplaza el modelo completo —nombre, caudal y presión
    nominal—, que es lo coherente porque la curva q = k·H^x viaja con él. Con
    `q_nom_lh` se cambia solo el caudal: el cálculo escala la curva del modelo,
    de modo que sigue siendo el mismo emisor con otra boquilla.
    """
    res = ResultadoEdicion()
    if not fids:
        res.mensajes.append("No hay emisores a los que aplicar el cambio.")
        return res
    if emisor is None and (q_nom_lh is None or q_nom_lh <= 0):
        res.mensajes.append("Indique un modelo del catálogo o un caudal positivo.")
        return res

    campos = capa_nodos.fields()
    i_emisor, i_q, i_p = (
        campos.indexOf("emisor"),
        campos.indexOf("q_nom_lh"),
        campos.indexOf("p_req"),
    )
    if i_q < 0:
        res.mensajes.append("La capa de nodos no tiene el campo «q_nom_lh».")
        return res

    cambios: Dict[int, Dict[int, object]] = {}
    agrupados = 0
    for fid in fids:
        f = capa_nodos.getFeature(fid)
        if not f.isValid():
            continue
        factor = _factor_agrupacion(f, catalogo)
        if abs(factor - 1.0) > 1e-6:
            agrupados += 1
        atributos: Dict[int, object] = {}
        if emisor is not None:
            atributos[i_q] = round(emisor.q_nom_lh * factor, 4)
            if i_emisor >= 0:
                atributos[i_emisor] = emisor.nombre
            if i_p >= 0:
                atributos[i_p] = emisor.p_nom_mca
        else:
            atributos[i_q] = round(q_nom_lh * factor, 4)
        cambios[fid] = atributos

    if not cambios:
        res.mensajes.append("Ninguno de los nodos indicados es un emisor.")
        return res

    if not escritura(capa_nodos).changeAttributeValues(cambios):
        res.mensajes.append("El proveedor de la capa rechazó el cambio.")
        return res
    capa_nodos.triggerRepaint()

    res.ok = True
    res.nodos_cambiados = len(cambios)
    if emisor is not None:
        res.mensajes.append(
            f"{len(cambios)} emisor(es) pasaron a «{emisor.nombre}» "
            f"({emisor.q_nom_lh:g} L/h a {emisor.p_nom_mca:g} m)."
        )
    else:
        res.mensajes.append(
            f"{len(cambios)} emisor(es) pasaron a {q_nom_lh:g} L/h. El modelo se "
            "conserva y su curva se escala en proporción."
        )
    if agrupados:
        res.mensajes.append(
            f"{agrupados} de ellos agrupan varios emisores en un nodo: se respetó "
            "esa proporción, así que su caudal es un múltiplo del indicado."
        )
    res.mensajes.append("Vuelva a calcular para ver el efecto en presiones y caudales.")
    return res


# ---------------------------------------------------------------------------
# Longitud de tramos
# ---------------------------------------------------------------------------


def _por_id(capa: QgsVectorLayer) -> Dict[str, QgsFeature]:
    return {str(f["id"]): f for f in capa.getFeatures() if f["id"]}


def _puntos(geometria: QgsGeometry) -> List[geo.Punto]:
    """Vértices de la geometría, sea línea o punto.

    Sirve para las dos porque aquí se llama con las dos: la traza de un tramo
    y la posición de un nodo se escalan igual, con la misma homotecia. Cuando
    solo leía polilíneas, `ajustar_longitud` reventaba en su primera línea útil
    con «Point geometry cannot be converted to a polyline» en cuanto tocaba el
    nodo de arranque.

    Se prueba lector a lector en vez de preguntar el tipo: los enumerados de
    geometría se movieron de sitio entre QGIS 3 y 4, y una lista de puntos no
    merece depender de eso.
    """
    if geometria is None or geometria.isEmpty():
        return []
    if geometria.isMultipart():
        for lector, primera_parte in (("asMultiPolyline", True), ("asMultiPoint", False)):
            metodo = getattr(geometria, lector, None)
            if metodo is None:
                continue
            try:
                partes = metodo()
            except (TypeError, ValueError):
                continue
            if not partes:
                continue
            trozo = partes[0] if primera_parte else partes
            return [(p.x(), p.y()) for p in trozo]
        return []
    try:
        return [(p.x(), p.y()) for p in geometria.asPolyline()]
    except (TypeError, ValueError):
        pass
    try:
        p = geometria.asPoint()
    except (TypeError, ValueError):
        return []
    return [(p.x(), p.y())]


def _punto(geometria: QgsGeometry) -> Optional[geo.Punto]:
    """La posición de un nodo, o None si no tiene geometría utilizable."""
    pts = _puntos(geometria)
    return pts[0] if pts else None


def _linea(puntos: Sequence[geo.Punto]) -> QgsGeometry:
    return QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in puntos])


def longitud_de(capa_tramos: QgsVectorLayer, ids: Sequence[str]) -> float:
    """Longitud real de los tramos, medida sobre la geometría."""
    features = _por_id(capa_tramos)
    total = 0.0
    for tid in ids:
        f = features.get(tid)
        if f is not None:
            total += geo.longitud(_puntos(f.geometry()))
    return total


class Anclaje(str, Enum):
    """Qué extremo se queda quieto al estirar o acortar, y qué arrastra.

    Ajustar un tramo es escalarlo por su propio eje: uno de los dos extremos
    tiene que quedarse fijo y el otro moverse. Cuál de los dos no es un detalle
    —decide qué parte de la red se mueve con él— y en campo hacen falta las dos.

    ARRIBA          El extremo de aguas arriba se queda; se mueve el de abajo y
                    con él todo lo que cuelga. Es lo natural cuando el tramo
                    arranca de un sitio que no se toca —una salida del
                    portalateral, un hidrante— y lo que sobra o falta está al
                    final del lateral.

    ABAJO_BLOQUE    El extremo de aguas abajo se queda; se mueve el de arriba y,
                    con él, toda la red hacia la fuente. Es el reflejo exacto
                    del anterior: ninguna tubería cambia de longitud sin
                    haberla pedido. A cambio, la fuente se desplaza en el mapa.

    ABAJO_ABSORBE   El extremo de aguas abajo se queda, se mueve el de arriba y
                    **la tubería inmediatamente aguas arriba se estira o se
                    acorta** para seguirlo. Nada más se mueve: la fuente, el
                    portalateral y los demás laterales quedan donde están. El
                    precio es que cambia de longitud una tubería que no se
                    seleccionó, así que el resultado dice cuál y cuánto.
    """

    ARRIBA = "arriba"
    ABAJO_BLOQUE = "abajo_bloque"
    ABAJO_ABSORBE = "abajo_absorbe"

    @property
    def ancla_arriba(self) -> bool:
        return self is Anclaje.ARRIBA


#: Etiquetas para la interfaz, en el orden en que conviene ofrecerlas.
ETIQUETAS_ANCLAJE = (
    (Anclaje.ARRIBA, "Anclar el extremo de aguas arriba (mover el final)"),
    (Anclaje.ABAJO_BLOQUE, "Anclar el final y mover la red hacia la fuente"),
    (Anclaje.ABAJO_ABSORBE, "Anclar el final y que la tubería de arriba absorba"),
)


def _mover_extremo(
    puntos: Sequence[geo.Punto], viejo: geo.Punto, nuevo: geo.Punto
) -> Optional[Tuple[List[geo.Punto], bool]]:
    """Lleva a `nuevo` el extremo de la polilínea que estaba en `viejo`.

    Devuelve (puntos nuevos, se_pasó_de_largo), o None si ninguno de los dos
    extremos estaba en `viejo` —la geometría y la topología no están de acuerdo
    y aquí no toca adivinar—.

    Se miran los dos extremos porque una tubería puede estar dibujada en el
    sentido contrario al del agua: `nodo_ini` no es siempre el primer vértice.

    **Se pasó de largo** quiere decir que el extremo cruzó al otro lado de su
    vértice vecino: la tubería se dobla sobre sí misma y vuelve hacia atrás. No
    se detecta por la longitud, que sigue saliendo positiva —una tubería de 0 a
    −5 mide 5 m igual que una de 0 a 5—, sino por el signo del producto
    escalar: si la dirección del último tramo se invierte, se pasó.
    """
    pts = list(puntos)
    if len(pts) < 2:
        return None
    tolerancia = 1e-6
    for extremo, vecino in ((0, 1), (-1, -2)):
        if geo.distancia(pts[extremo], viejo) > tolerancia:
            continue
        ancla = pts[vecino]
        pts[extremo] = nuevo
        antes = (viejo[0] - ancla[0], viejo[1] - ancla[1])
        ahora = (nuevo[0] - ancla[0], nuevo[1] - ancla[1])
        se_paso = antes[0] * ahora[0] + antes[1] * ahora[1] <= 0
        return pts, se_paso
    return None


def ajustar_longitud(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    red: Red,
    ids_tramos: Sequence[str],
    nueva_longitud: float,
    anclaje: Anclaje = Anclaje.ARRIBA,
) -> ResultadoEdicion:
    """Estira o acorta una cadena de tramos hasta la longitud indicada.

    La cadena se escala por su propio eje desde el extremo anclado, de modo que
    el trazado se conserva aunque tenga quiebres, y la red no se rompe: lo que
    colgaba del extremo que se mueve se traslada en bloque, o lo absorbe la
    tubería de arriba, según el `anclaje` (ver esa enumeración).
    """
    res = ResultadoEdicion()
    if nueva_longitud <= 0:
        res.mensajes.append("La longitud debe ser positiva.")
        return res

    cadena = red.cadena(ids_tramos)
    if cadena is None:
        res.mensajes.append(
            "Los tramos seleccionados no forman un tramo continuo colgado de la "
            "fuente. Seleccione un tramo, o varios consecutivos, y compruebe con "
            "«Sanear topología» que estén bien conectados."
        )
        return res
    orden, inicio, fin = cadena

    nodos = _por_id(capa_nodos)
    tramos = _por_id(capa_tramos)
    if inicio not in nodos or fin not in nodos:
        res.mensajes.append("No encuentro en la capa los nodos extremos del tramo.")
        return res

    actual = longitud_de(capa_tramos, orden)
    if actual <= 0:
        res.mensajes.append("Los tramos seleccionados no tienen longitud medible.")
        return res
    factor = nueva_longitud / actual
    if abs(factor - 1.0) < 1e-9:
        res.ok = True
        res.mensajes.append(f"Ya medían {actual:.3f} m: no hubo nada que cambiar.")
        return res

    # --- 0. quién se queda quieto y quién se mueve -------------------------
    padre = red.arbol()
    ancla_id, movil_id = (inicio, fin) if anclaje.ancla_arriba else (fin, inicio)
    ancla = _punto(nodos[ancla_id].geometry())
    viejo_movil = _punto(nodos[movil_id].geometry())
    if ancla is None or viejo_movil is None:
        res.mensajes.append(
            f"El nodo {ancla_id if ancla is None else movil_id} no tiene geometría."
        )
        return res

    enlace_arriba = padre.get(inicio)
    if anclaje is Anclaje.ABAJO_ABSORBE and enlace_arriba is None:
        res.mensajes.append(
            f"El extremo de aguas arriba ({inicio}) es la fuente: no hay ninguna "
            "tubería por encima que pueda absorber el cambio. Ancle el extremo de "
            "aguas arriba, o elija trasladar la red en bloque."
        )
        return res

    nuevo_movil = geo.escalar([viejo_movil], ancla, factor)[0]
    dx, dy = nuevo_movil[0] - viejo_movil[0], nuevo_movil[1] - viejo_movil[1]

    # --- 1. escalar la cadena ---------------------------------------------
    geom_tramos: Dict[int, QgsGeometry] = {}
    largo_tramos: Dict[int, Dict[int, object]] = {}
    i_long = capa_tramos.fields().indexOf("longitud")
    nodos_cadena = []
    for tid in orden:
        f = tramos.get(tid)
        if f is None:
            res.mensajes.append(f"El tramo {tid} no está en la capa.")
            return res
        puntos = geo.escalar(_puntos(f.geometry()), ancla, factor)
        geom_tramos[f.id()] = _linea(puntos)
        for p in puntos:
            if not res.polilinea or geo.distancia(res.polilinea[-1], p) > 1e-9:
                res.polilinea.append(p)
        if i_long >= 0:
            largo_tramos[f.id()] = {i_long: round(geo.longitud(puntos), 3)}
        nodos_cadena.append(red.tramos[tid].nodo_fin)
        nodos_cadena.append(red.tramos[tid].nodo_ini)

    geom_nodos: Dict[int, QgsGeometry] = {}
    for nid in set(nodos_cadena):
        if nid == ancla_id or nid not in nodos:
            continue
        pt = _punto(nodos[nid].geometry())
        if pt is None:
            continue
        nuevo = geo.escalar([pt], ancla, factor)[0]
        geom_nodos[nodos[nid].id()] = QgsGeometry.fromPointXY(QgsPointXY(*nuevo))

    # --- 2. lo que se va con el extremo que se mueve -----------------------
    #
    # Anclando arriba se arrastra lo que cuelga del final. Anclando abajo se
    # arrastra lo contrario: todo lo que hay del arranque hacia la fuente, que
    # es la red menos el subárbol que cuelga del arranque.
    if anclaje is Anclaje.ARRIBA:
        arrastrados = set(red.aguas_abajo(fin, padre))
    elif anclaje is Anclaje.ABAJO_BLOQUE:
        arrastrados = set(padre) - set(red.aguas_abajo(inicio, padre)) - {inicio}
    else:
        arrastrados = set()

    for nid in arrastrados:
        f = nodos.get(nid)
        if f is None:
            continue
        pt = _punto(f.geometry())
        if pt is None:
            continue
        geom_nodos[f.id()] = QgsGeometry.fromPointXY(QgsPointXY(pt[0] + dx, pt[1] + dy))

    # Una tubería se traslada entera cuando sus dos extremos se mueven lo
    # mismo; si solo se moviera uno habría que estirarla, y eso no es
    # trasladar. El nodo móvil cuenta: se desplaza justo (dx, dy).
    trasladados = arrastrados | {movil_id}
    for tid, t in red.tramos.items():
        f = tramos.get(tid)
        if f is None or f.id() in geom_tramos:
            continue
        if t.nodo_ini in trasladados and t.nodo_fin in trasladados:
            geom_tramos[f.id()] = _linea(geo.trasladar(_puntos(f.geometry()), dx, dy))
            res.tramos_trasladados += 1

    # --- 2b. la tubería de arriba absorbe ----------------------------------
    absorbe_id = ""
    absorbe_antes = absorbe_ahora = 0.0
    if anclaje is Anclaje.ABAJO_ABSORBE:
        f = tramos.get(enlace_arriba[1])
        if f is None:
            res.mensajes.append(
                f"El tramo {enlace_arriba[1]}, que está por encima, no aparece en "
                "la capa."
            )
            return res
        movido = _mover_extremo(_puntos(f.geometry()), viejo_movil, nuevo_movil)
        if movido is None:
            res.mensajes.append(
                f"La geometría del tramo {enlace_arriba[1]} no llega hasta el nodo "
                f"{inicio}. Pase «Sanear topología» antes de ajustar."
            )
            return res
        pts, se_paso = movido
        absorbe_antes = geo.longitud(_puntos(f.geometry()))
        absorbe_ahora = geo.longitud(pts)
        if se_paso:
            res.mensajes.append(
                f"El cambio se come entero el tramo {enlace_arriba[1]}, que mide "
                f"{absorbe_antes:.2f} m: el nodo {inicio} tendría que pasarse al "
                "otro lado y la tubería se doblaría sobre sí misma. Ancle el "
                "extremo de aguas arriba, traslade la red en bloque, o ajuste "
                "también el tramo de arriba seleccionando los dos."
            )
            return res
        absorbe_id = enlace_arriba[1]
        geom_tramos[f.id()] = _linea(pts)
        if i_long >= 0:
            largo_tramos[f.id()] = {i_long: round(absorbe_ahora, 3)}

    # --- 3. escribir -------------------------------------------------------
    prov_n, prov_t = escritura(capa_nodos), escritura(capa_tramos)
    if geom_nodos and not prov_n.changeGeometryValues(geom_nodos):
        res.mensajes.append("No se pudieron mover los nodos.")
        return res
    if geom_tramos and not prov_t.changeGeometryValues(geom_tramos):
        res.mensajes.append("No se pudo cambiar la geometría de los tramos.")
        return res
    if largo_tramos:
        prov_t.changeAttributeValues(largo_tramos)
    capa_nodos.updateExtents()
    capa_tramos.updateExtents()
    capa_nodos.triggerRepaint()
    capa_tramos.triggerRepaint()

    res.ok = True
    res.nodos_movidos = len(geom_nodos)
    res.tramos_ajustados = len(orden)
    verbo = "alargó" if factor > 1 else "acortó"
    extremo = "aguas arriba" if anclaje.ancla_arriba else "aguas abajo"
    res.mensajes.append(
        f"Se {verbo} de {actual:.2f} a {nueva_longitud:.2f} m "
        f"({len(orden)} tramo(s), factor {factor:.4f}), anclado por el extremo de "
        f"{extremo} ({ancla_id})."
    )
    if absorbe_id:
        res.mensajes.append(
            f"El tramo {absorbe_id}, que está aguas arriba, absorbió el cambio: "
            f"pasó de {absorbe_antes:.2f} a {absorbe_ahora:.2f} m. Ningún otro "
            "elemento se movió."
        )
    elif res.tramos_trasladados:
        hacia = "colgaban del final" if anclaje.ancla_arriba else "quedan hacia la fuente"
        res.mensajes.append(
            f"{res.tramos_trasladados} tramo(s) y {len(arrastrados)} nodo(s) que "
            f"{hacia} se movieron en bloque para no romper la red."
        )
    return res


def borrar_cadena(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    red: Red,
    ids_tramos: Sequence[str],
    conservar_inicio: bool = True,
) -> Tuple[int, int]:
    """Borra los tramos de la cadena y los nodos interiores. (nodos, tramos)."""
    tramos = _por_id(capa_tramos)
    nodos = _por_id(capa_nodos)
    fids_t = [tramos[t].id() for t in ids_tramos if t in tramos]
    a_borrar = set()
    for tid in ids_tramos:
        t = red.tramos.get(tid)
        if t is None:
            continue
        a_borrar.update((t.nodo_ini, t.nodo_fin))
    if conservar_inicio:
        cadena = red.cadena(ids_tramos)
        if cadena is not None:
            a_borrar.discard(cadena[1])
    fids_n = [nodos[n].id() for n in a_borrar if n in nodos]
    if fids_t:
        escritura(capa_tramos).deleteFeatures(fids_t)
    if fids_n:
        escritura(capa_nodos).deleteFeatures(fids_n)
    capa_nodos.triggerRepaint()
    capa_tramos.triggerRepaint()
    return len(fids_n), len(fids_t)


def es_lateral(red: Red, ids_tramos: Sequence[str]) -> bool:
    return bool(ids_tramos) and all(
        red.tramos[t].tipo == TipoTramo.LATERAL for t in ids_tramos if t in red.tramos
    )
