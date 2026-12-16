"""Edición topológica de la red: partir, unir, invertir y repetir.

Son las cuatro operaciones que en una red de riego no se pueden hacer con las
herramientas de digitalización de QGIS sin romper algo, porque el dibujo y la
topología van por separado: mover una línea no reescribe `nodo_ini`/`nodo_fin`,
y borrar un vértice no borra el nodo que había encima.

  invertir_tramos   cambia el sentido: geometría y extremos a la vez
  partir_tramo      inserta un nodo en medio de una tubería y la parte en dos
  unir_en_nodo      funde los dos tramos que se tocan en un nodo de paso
  repetir_cadena    replica un lateral N veces, colgándolo del portalateral

Todas escriben por el proveedor de la capa —igual que el resto del plugin— y
devuelven un `ResultadoTopologia` con la cuenta de lo que cambió y los avisos.
Ninguna toca la red en memoria: quien llama vuelve a construirla después.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from qgis.core import (
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsRectangle,
    QgsSpatialIndex,
    QgsVectorLayer,
)

from ..core import geometria as geo
from ..core import zanja as zanja_mod
from ..core.red import Red, TipoNodo, TipoTramo, TIPOS_FUENTE
from .deshacer import escritura

# Campos que son resultado del cálculo: al copiar un elemento no se copian,
# porque pertenecen a una simulación que ya no describe a la red nueva.
RESULTADOS = ("presion", "carga", "q_emit_lh", "q_ls", "v_ms", "hf_m", "j_mkm")

# Claves primarias del proveedor. NUNCA se copian: un GeoPackage lleva su `fid`
# como columna, QGIS lo expone como un campo más, y duplicar un elemento
# arrastrando esa clave hace que el proveedor rechace la inserción con
# «UNIQUE constraint failed: <capa>.fid». Vaciarlo deja que la asigne él.
TECNICOS = ("fid", "ogc_fid", "objectid")


@dataclass
class ResultadoTopologia:
    ok: bool = False
    nodos_creados: int = 0
    nodos_borrados: int = 0
    tramos_creados: int = 0
    tramos_borrados: int = 0
    tramos_modificados: int = 0
    ids: List[str] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)

    def fallo(self, mensaje: str) -> "ResultadoTopologia":
        self.mensajes.append(mensaje)
        return self


# ---------------------------------------------------------------------------
# utilidades sobre las capas
# ---------------------------------------------------------------------------


def _puntos(geometria) -> List[geo.Punto]:
    if geometria is None or geometria.isEmpty():
        return []
    if geometria.isMultipart():
        partes = geometria.asMultiPolyline()
        return [(p.x(), p.y()) for p in partes[0]] if partes else []
    return [(p.x(), p.y()) for p in geometria.asPolyline()]


def _punto(geometria) -> Optional[geo.Punto]:
    if geometria is None or geometria.isEmpty():
        return None
    p = geometria.asPoint()
    return (p.x(), p.y())


def _linea(puntos: Sequence[geo.Punto]) -> QgsGeometry:
    return QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in puntos])


def _punto_geom(p: geo.Punto) -> QgsGeometry:
    return QgsGeometry.fromPointXY(QgsPointXY(*p))


def _por_id(capa: QgsVectorLayer) -> Dict[str, QgsFeature]:
    return {str(f["id"]): f for f in capa.getFeatures() if f["id"]}


def _valor(f: QgsFeature, nombre: str, defecto=None):
    try:
        v = f[nombre]
    except (KeyError, IndexError):
        return defecto
    return defecto if v is None else v


class Numerador:
    """Reparte identificadores libres con un prefijo dado.

    `siguiente_id_disponible` relee la capa entera en cada llamada, lo que al
    replicar cuarenta laterales significa releerla cientos de veces. Este lleva
    los usados en memoria y además recuerda los que acaba de entregar, de modo
    que sirve para una tanda de altas seguidas.
    """

    def __init__(self, *capas: QgsVectorLayer):
        self.usados = set()
        for capa in capas:
            if capa is None:
                continue
            for f in capa.getFeatures():
                v = str(_valor(f, "id", "") or "").strip()
                if v:
                    self.usados.add(v)
        self._contadores: Dict[str, int] = {}

    def nuevo(self, prefijo: str) -> str:
        i = self._contadores.get(prefijo, 0)
        while True:
            i += 1
            cand = f"{prefijo}{i}"
            if cand not in self.usados:
                self._contadores[prefijo] = i
                self.usados.add(cand)
                return cand


def _indice(capa: QgsVectorLayer) -> QgsSpatialIndex:
    return QgsSpatialIndex(capa.getFeatures())


def tramo_bajo(
    capa_tramos: QgsVectorLayer, punto: geo.Punto, tolerancia: float, indice=None
) -> Optional[QgsFeature]:
    """Tramo más cercano al punto, si está dentro de la tolerancia.

    El índice espacial ordena por la caja envolvente, que en una línea diagonal
    larga puede estar muy lejos de la línea misma; por eso se piden varios
    candidatos y la distancia se mide luego sobre la geometría real.
    """
    return _mas_cercano(capa_tramos, punto, tolerancia, linea=True, indice=indice)


def indice_de(capa) -> Optional[QgsSpatialIndex]:
    """El índice espacial de la capa, para reutilizarlo mientras no cambie.

    Construirlo recorre la capa entera: en el resaltado bajo el cursor, que
    se pide a cada movimiento del ratón, eso era casi todo el tiempo.
    """
    try:
        return _indice(capa)
    except (AttributeError, RuntimeError):
        return None


def nodo_bajo(
    capa_nodos: QgsVectorLayer, punto: geo.Punto, tolerancia: float
) -> Optional[QgsFeature]:
    """Nodo más cercano al punto, si está dentro de la tolerancia."""
    return _mas_cercano(capa_nodos, punto, tolerancia, linea=False)


def mas_cercano_con_distancia(capa, punto, linea: bool = True):
    """(feature, distancia) del elemento más cercano, SIN límite de tolerancia.

    Sirve para explicar el «no hay nada bajo el clic»: saber que la tubería más
    cercana está a 800 km y no a 80 cm convierte un mensaje inútil en un
    diagnóstico —casi siempre, que el proyecto y las capas no están en el mismo
    sistema de coordenadas—.
    """
    return _mas_cercano(capa, punto, float("inf"), linea, con_distancia=True)


def _mas_cercano(capa, punto, tolerancia, linea: bool, con_distancia: bool = False,
                 indice=None):
    vacio = (None, None) if con_distancia else None
    if capa is None:
        return vacio
    try:
        candidatos = (indice or _indice(capa)).nearestNeighbor(QgsPointXY(*punto), 8)
    except (AttributeError, RuntimeError):
        candidatos = []
    if not candidatos:
        # El índice puede no devolver nada —una versión de QGIS que construya
        # distinto, una capa recién abierta—, y entonces callaba: sin candidatos
        # no hay elemento y el clic parecía caer en el vacío. Con pocas
        # geometrías recorrerlas todas no cuesta nada.
        candidatos = [f.id() for f in capa.getFeatures()]
    mejor, mejor_d = None, tolerancia
    for fid in candidatos:
        f = capa.getFeature(fid)
        if not f.isValid():
            continue
        if linea:
            pts = _puntos(f.geometry())
            if len(pts) < 2:
                continue
            _, d = geo.punto_mas_cercano_en(pts, punto)
        else:
            p = _punto(f.geometry())
            if p is None:
                continue
            d = geo.distancia(p, punto)
        if d <= mejor_d:
            mejor, mejor_d = f, d
    if con_distancia:
        return mejor, (None if mejor is None else mejor_d)
    return mejor


# ---------------------------------------------------------------------------
# cadenas
# ---------------------------------------------------------------------------


def cadena_de(red: Red, id_tramo: str, mismo_tipo: bool = True) -> List[str]:
    """El lateral entero al que pertenece un tramo, en orden.

    Se extiende por los dos extremos mientras el nodo sea de paso —exactamente
    dos tuberías— y el vecino sea del mismo tipo. Así, partiendo de cualquier
    tramo de un lateral se llega al lateral completo y se para justo en el
    portalateral, donde el nodo tiene tres tuberías.
    """
    t = red.tramos.get(id_tramo)
    if t is None:
        return []
    adj = red.adyacencia()
    orden = [id_tramo]
    vistos = {id_tramo}
    for extremo, hacia_atras in ((t.nodo_ini, True), (t.nodo_fin, False)):
        nodo, tid = extremo, id_tramo
        while True:
            vecinos = [par for par in adj.get(nodo, []) if par[0] != tid]
            if len(vecinos) != 1:
                break
            sig_tid, sig_nodo = vecinos[0]
            if sig_tid in vistos:
                break
            sig = red.tramos.get(sig_tid)
            if sig is None or (mismo_tipo and sig.tipo != t.tipo):
                break
            vistos.add(sig_tid)
            if hacia_atras:
                orden.insert(0, sig_tid)
            else:
                orden.append(sig_tid)
            nodo, tid = sig_nodo, sig_tid
    return orden


def _recorrer(red: Red, orden: Sequence[str], inicio: str) -> List[str]:
    """Nodos de la cadena, de aguas arriba a aguas abajo, incluido el inicio."""
    nodos = [inicio]
    actual = inicio
    for tid in orden:
        t = red.tramos[tid]
        actual = t.nodo_fin if t.nodo_ini == actual else t.nodo_ini
        nodos.append(actual)
    return nodos


# ---------------------------------------------------------------------------
# invertir
# ---------------------------------------------------------------------------


def invertir_tramos(
    capa_tramos: QgsVectorLayer, ids_tramos: Sequence[str]
) -> ResultadoTopologia:
    """Cambia el sentido de los tramos: extremos y geometría a la vez.

    El sentido no es cosmético: el solver reparte el caudal siguiendo el árbol
    que sale de la fuente, y el dimensionamiento telescópico reduce el diámetro
    hacia aguas abajo. Un tramo dibujado al revés deja esa parte de la red
    colgando de la nada.
    """
    res = ResultadoTopologia()
    if not ids_tramos:
        return res.fallo("Seleccione al menos un tramo.")
    campos = capa_tramos.fields()
    i_ini, i_fin = campos.indexOf("nodo_ini"), campos.indexOf("nodo_fin")
    if i_ini < 0 or i_fin < 0:
        return res.fallo("La capa de tramos no tiene «nodo_ini» / «nodo_fin».")

    features = _por_id(capa_tramos)
    atributos: Dict[int, Dict[int, object]] = {}
    geometrias: Dict[int, QgsGeometry] = {}
    for tid in ids_tramos:
        f = features.get(tid)
        if f is None:
            res.mensajes.append(f"El tramo {tid} no está en la capa.")
            continue
        atributos[f.id()] = {i_ini: _valor(f, "nodo_fin", ""), i_fin: _valor(f, "nodo_ini", "")}
        pts = _puntos(f.geometry())
        if len(pts) >= 2:
            geometrias[f.id()] = _linea(list(reversed(pts)))
        res.ids.append(tid)

    if not atributos:
        return res.fallo("Ninguno de los tramos indicados está en la capa.")
    prov = escritura(capa_tramos)
    if not prov.changeAttributeValues(atributos):
        return res.fallo("El proveedor de la capa rechazó el cambio de extremos.")
    if geometrias:
        prov.changeGeometryValues(geometrias)
    capa_tramos.triggerRepaint()

    res.ok = True
    res.tramos_modificados = len(atributos)
    res.mensajes.append(
        f"{len(atributos)} tramo(s) invertidos: {', '.join(res.ids[:6])}"
        + (" …" if len(res.ids) > 6 else "")
        + ". Vuelva a calcular para ver el nuevo reparto de caudales."
    )
    return res


# ---------------------------------------------------------------------------
# partir
# ---------------------------------------------------------------------------


def _resto(polilinea: Sequence[geo.Punto], s: float) -> List[geo.Punto]:
    """Trozo de la polilínea desde la distancia `s` hasta el final."""
    total = geo.longitud(polilinea)
    return list(reversed(geo.recortar(list(reversed(polilinea)), total - s)))


@dataclass(frozen=True)
class Corte:
    """Dónde se va a partir una tubería, y por qué ahí."""

    x: float
    y: float
    #: "cruce" | "nodo" | "vertice" | "libre"
    razon: str = "libre"
    #: nombre del elemento que justificó el enganche (el otro tramo, el nodo…)
    con: str = ""

    @property
    def punto(self) -> geo.Punto:
        return (self.x, self.y)

    @property
    def enganchado(self) -> bool:
        return self.razon != "libre"

    def explicacion(self) -> str:
        if self.razon == "cruce":
            return f"en el cruce con «{self.con}»"
        if self.razon == "nodo":
            return f"sobre el nodo «{self.con}»"
        if self.razon == "vertice":
            return "en el codo de la tubería"
        return "en el punto señalado"


def corte_sugerido(
    capa_tramos: QgsVectorLayer,
    capa_nodos: Optional[QgsVectorLayer],
    tramo: QgsFeature,
    punto: geo.Punto,
    tolerancia: float,
    minimo: float = 0.05,
) -> Corte:
    """Dónde conviene cortar `tramo` si el usuario pinchó en `punto`.

    Partir a mano tiene un problema que el enganche normal del plugin no
    resuelve: ahí manda el vértice, así que el clic se iría al nodo del extremo
    y partir en un extremo no parte nada. Por eso el enganche de partir es otro,
    y solo mira **puntos que están sobre esta misma tubería**:

      · el **cruce** con otra tubería o con el lindero de una subunidad, que es
        donde de verdad hace falta el nodo: una línea que cruza a otra sin nodo
        en el cruce no está conectada, aunque en el mapa se vean tocarse;
      · un **nodo suelto** que quedó encima de la línea sin ser suyo —cortar
        justo ahí es lo que los conecta—;
      · un **codo** de la propia tubería, para partir sin inventar un vértice
        nuevo a un palmo del que ya había.

    Los extremos se descartan: están a menos de `minimo` del arranque o del
    final, y ahí `partir_tramo` se niega igualmente. Gana el candidato más
    cercano al clic; en empate manda el cruce, luego el nodo y luego el codo.
    Si no hay ninguno dentro de la tolerancia, se corta donde se pinchó.
    """
    pts = _puntos(tramo.geometry()) if tramo is not None else []
    libre = geo.punto_mas_cercano_en(pts, punto)[0] if len(pts) >= 2 else punto
    if len(pts) < 2 or tolerancia <= 0:
        return Corte(libre[0], libre[1])

    total = geo.longitud(pts)
    mio = str(_valor(tramo, "id", ""))
    extremos = {str(_valor(tramo, "nodo_ini", "")), str(_valor(tramo, "nodo_fin", ""))}

    candidatos: List[tuple] = []          # (distancia, prioridad, Corte)

    def proponer(q, prioridad: int, razon: str, con: str):
        s = _abscisa(pts, q)
        if s <= minimo or s >= total - minimo:
            return                        # sería un extremo: no parte nada
        if geo.punto_mas_cercano_en(pts, q)[1] > tolerancia:
            return                        # ni siquiera está sobre esta tubería
        d = geo.distancia(punto, q)
        if d <= tolerancia:
            candidatos.append((d, prioridad, Corte(q[0], q[1], razon, con)))

    for otro in _cerca_de(capa_tramos, punto, tolerancia):
        if str(_valor(otro, "id", "")) == mio:
            continue
        for q in geo.intersecciones(pts, _puntos(otro.geometry())):
            proponer(q, 0, "cruce", str(_valor(otro, "id", "")) or "otra tubería")

    # el nodo puede estar a una tolerancia de la línea y la línea a otra del
    # clic, así que el cerco para los nodos es del doble
    for nodo in _cerca_de(capa_nodos, punto, tolerancia * 2.0):
        nid = str(_valor(nodo, "id", ""))
        if nid in extremos:
            continue                      # es uno de mis propios extremos
        g = nodo.geometry()
        if g is None or g.isEmpty():
            continue
        try:
            p = g.asPoint()
        except (AttributeError, TypeError, ValueError):
            continue
        sobre, d = geo.punto_mas_cercano_en(pts, (p.x(), p.y()))
        if d <= tolerancia:
            proponer(sobre, 1, "nodo", nid or "nodo suelto")

    for q in pts[1:-1]:
        proponer(q, 2, "vertice", mio)

    if not candidatos:
        return Corte(libre[0], libre[1])
    candidatos.sort(key=lambda c: (round(c[0], 9), c[1]))
    return candidatos[0][2]


def _cerca_de(capa, punto: geo.Punto, tolerancia: float) -> List[QgsFeature]:
    """Elementos cuya envolvente toca el entorno del punto.

    Se filtra por el índice espacial antes de medir nada: cruzar todas las
    tuberías con todas sería cuadrático y el resaltado se consulta en cada
    movimiento del ratón.
    """
    if capa is None:
        return []
    try:
        caja = QgsRectangle(
            punto[0] - tolerancia,
            punto[1] - tolerancia,
            punto[0] + tolerancia,
            punto[1] + tolerancia,
        )
    except (TypeError, ValueError):
        return []
    try:
        ids = _indice(capa).intersects(caja)
        return [f for f in capa.getFeatures(QgsFeatureRequest().setFilterFids(ids))]
    except (AttributeError, RuntimeError, TypeError):
        pass
    try:
        return [f for f in capa.getFeatures()]
    except (AttributeError, RuntimeError):
        return []


def partir_tramo(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    id_tramo: str,
    punto: geo.Punto,
    tipo_nodo: str = TipoNodo.UNION.value,
    numerador: Optional[Numerador] = None,
    minimo: float = 0.05,
    nodo_existente: Optional[str] = None,
    reusar: bool = True,
) -> ResultadoTopologia:
    """Inserta un nodo en el punto dado y parte el tramo en dos.

    `reusar=False` crea siempre un nodo nuevo, aunque haya otro en el punto:
    es lo que hace falta cuando ese otro es de otra tubería que va al lado
    (dos portalaterales que salen juntos del mismo hidrante, cada uno con su
    válvula).

    Si en el punto de corte ya hay un nodo (uno que quedó encima de la línea
    sin ser su extremo), se parte ahí y se usa ESE nodo: crear otro encima
    dejaría dos nodos en el mismo sitio, y lo que colgaba del viejo seguiría
    sin conectar. `nodo_existente` lo fuerza; si no se da, se busca a menos
    de `minimo` del corte.

    Es lo que hace falta para colgar un hidrante, una válvula o un lateral de
    una tubería ya dibujada: en EPANET no existe la conexión «a media línea»,
    así que la tubería tiene que partirse de verdad.

    La cota del nodo nuevo se interpola entre las de los extremos, que es mejor
    aproximación que dejarla en cero; si hay MDE, «Muestrear cotas» la corrige.
    """
    res = ResultadoTopologia()
    tramos, nodos = _por_id(capa_tramos), _por_id(capa_nodos)
    f = tramos.get(id_tramo)
    if f is None:
        return res.fallo(f"El tramo {id_tramo} no está en la capa.")
    if str(_valor(f, "tipo", "")) == TipoTramo.BOMBA.value:
        return res.fallo(
            "Una bomba no se puede partir: en EPANET es un elemento entre dos "
            "nodos, no una tubería con longitud."
        )
    pts = _puntos(f.geometry())
    if len(pts) < 2:
        return res.fallo(f"El tramo {id_tramo} no tiene geometría de línea.")

    corte, _ = geo.punto_mas_cercano_en(pts, punto)
    total = geo.longitud(pts)
    s = _abscisa(pts, corte)
    if s <= minimo or s >= total - minimo:
        return res.fallo(
            f"El punto cae sobre un extremo del tramo (a {min(s, total - s):.2f} m). "
            "Haga clic más al centro, o use «Unir tramos» si lo que quiere es lo "
            "contrario."
        )

    extremos = {str(_valor(f, "nodo_ini", "")), str(_valor(f, "nodo_fin", ""))}
    existente = None
    if nodo_existente:
        if str(nodo_existente) in extremos:
            return res.fallo(f"{nodo_existente} ya es un extremo de {id_tramo}.")
        existente = nodos.get(str(nodo_existente))
    elif reusar:
        for cand in _cerca_de(capa_nodos, corte, minimo):
            q = _punto(cand.geometry())
            if q is not None and geo.distancia(q, corte) <= minimo \
                    and str(_valor(cand, "id", "")) not in extremos:
                existente = cand
                break
    if existente is not None:
        q = _punto(existente.geometry())
        if q is not None:
            corte = q                     # el tramo termina justo en el nodo
            s = _abscisa(pts, corte)

    primera, segunda = geo.recortar(pts, s), _resto(pts, s)
    if existente is not None and _punto(existente.geometry()) is not None:
        primera = list(primera[:-1]) + [corte]
        segunda = [corte] + list(segunda[1:])
    num = numerador or Numerador(capa_nodos, capa_tramos)

    if existente is not None:
        nid = str(_valor(existente, "id", ""))
        return _partir_con(capa_nodos, capa_tramos, f, id_tramo, nid, primera, segunda,
                           num, res, nuevo=False)

    # --- nodo nuevo --------------------------------------------------------
    nid = num.nuevo("N")
    nuevo_nodo = _limpiar_clave(QgsFeature(capa_nodos.fields()), capa_nodos.fields())
    nuevo_nodo.setGeometry(_punto_geom(corte))
    nuevo_nodo["id"] = nid
    nuevo_nodo["tipo"] = tipo_nodo
    nuevo_nodo["cota"] = _cota_interpolada(nodos, f, s / total)
    if capa_nodos.fields().indexOf("etiqueta") >= 0:
        nuevo_nodo["etiqueta"] = f"Derivación en {id_tramo}"
    if capa_nodos.fields().indexOf("subunidad") >= 0:
        nuevo_nodo["subunidad"] = _valor(f, "subunidad", "")
    ok, agregados = escritura(capa_nodos).addFeatures([nuevo_nodo])
    if not (ok and agregados):
        return res.fallo("No se pudo crear el nodo de la derivación.")
    res.nodos_creados = 1
    return _partir_con(capa_nodos, capa_tramos, f, id_tramo, nid, primera, segunda, num, res,
                       nuevo=True)


def _partir_con(capa_nodos, capa_tramos, f, id_tramo, nid, primera, segunda, num, res,
                nuevo: bool) -> ResultadoTopologia:
    """Las dos mitades del tramo, unidas en el nodo `nid` (nuevo o ya existente)."""
    # --- segunda mitad -----------------------------------------------------
    tid = num.nuevo(_prefijo(_valor(f, "id", "T")))
    copia = _copiar(f, capa_tramos.fields(), id_nuevo=tid)
    copia.setGeometry(_linea(segunda))
    copia["nodo_ini"] = nid
    copia["nodo_fin"] = _valor(f, "nodo_fin", "")
    if capa_tramos.fields().indexOf("longitud") >= 0:
        copia["longitud"] = round(geo.longitud(segunda), 3)
    ok, agregados = escritura(capa_tramos).addFeatures([copia])
    if not (ok and agregados):
        return res.fallo("No se pudo crear la segunda mitad del tramo.")
    res.tramos_creados = 1

    # --- primera mitad -----------------------------------------------------
    campos = capa_tramos.fields()
    cambios = {campos.indexOf("nodo_fin"): nid}
    if campos.indexOf("longitud") >= 0:
        cambios[campos.indexOf("longitud")] = round(geo.longitud(primera), 3)
    prov = escritura(capa_tramos)
    prov.changeGeometryValues({f.id(): _linea(primera)})
    prov.changeAttributeValues({f.id(): cambios})
    res.tramos_modificados = 1

    capa_nodos.updateExtents()
    capa_tramos.updateExtents()
    capa_nodos.triggerRepaint()
    capa_tramos.triggerRepaint()

    res.ok = True
    res.ids = [nid, id_tramo, tid]
    res.mensajes.append(
        f"Tramo {id_tramo} partido en el nodo {nid}"
        + ("" if nuevo else " (el que ya estaba encima)")
        + f": {geo.longitud(primera):.2f} m + {geo.longitud(segunda):.2f} m "
        f"(la segunda mitad es el tramo {tid})."
    )
    return res


# ---------------------------------------------------------------------------
# nodos encima de una tubería sin partirla
# ---------------------------------------------------------------------------

#: Tramos que NO se parten: una bomba o una válvula son un elemento entre dos
#: nodos y no tienen «en medio». Todo lo demás es tubería.
_NO_PARTIBLES = {TipoTramo.BOMBA.value, TipoTramo.VALVULA.value}


@dataclass(frozen=True)
class NodoEncima:
    """Un nodo que está sobre una tubería sin ser uno de sus extremos."""

    nodo: str
    tramo: str
    abscisa: float          # m desde el inicio del tramo
    distancia: float        # m de la línea


def _rumbo_en(pts: Sequence[geo.Punto], q: geo.Punto) -> Optional[float]:
    """Rumbo (0-180) del segmento de la línea más cercano a q."""
    mejor, rumbo = None, None
    for a, b in zip(pts, pts[1:]):
        _p, d = geo.punto_mas_cercano_en([a, b], q)
        if mejor is None or d < mejor:
            mejor, rumbo = d, zanja_mod.rumbo(a, b)
    return rumbo


def _tramos_por_nodo(capa_tramos: QgsVectorLayer) -> Dict[str, list]:
    """{nodo: [(tipo, "ini"|"fin", rumbo saliendo del nodo)]} de toda la capa."""
    salida: Dict[str, list] = {}
    for t in capa_tramos.getFeatures():
        tipo = str(_valor(t, "tipo", "") or "")
        pts = _puntos(t.geometry())
        for campo, rol in (("nodo_ini", "ini"), ("nodo_fin", "fin")):
            nid = str(_valor(t, campo, "") or "")
            if not nid:
                continue
            r = None
            if len(pts) >= 2:
                r = (zanja_mod.rumbo(pts[0], pts[1]) if rol == "ini"
                     else zanja_mod.rumbo(pts[-1], pts[-2]))
            salida.setdefault(nid, []).append((tipo, rol, r))
    return salida


def nodos_sobre_tramos(capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer,
                       tolerancia: float = 0.05, minimo: float = 0.05,
                       solo_conexiones: bool = True,
                       paralelos: Optional[List[NodoEncima]] = None) -> List[NodoEncima]:
    """Nodos dibujados sobre una tubería que no está partida en ellos.

    En el mapa se ven conectados, pero en EPANET una tubería solo se une a la
    red por sus extremos: lo que cuelga de ese nodo (un hidrante, un ramal) se
    queda sin agua. Es la causa más común de «nodos no conectados a la fuente»
    cuando la matriz se dibujó de un tirón y las derivaciones después.

    Con `solo_conexiones` (desde la 0.99) quedan fuera los que son de otra
    tubería que va al lado, por la misma zanja (ver `core.zanja`): una matriz
    junto al portalateral, con sus uniones y los finales de los laterales
    vecinos encima. Esos van a `paralelos`, si se pasa una lista.
    """
    if capa_nodos is None or capa_tramos is None:
        return []
    try:
        indice = _indice(capa_nodos)
    except (AttributeError, RuntimeError):
        return []
    del_nodo = _tramos_por_nodo(capa_tramos) if solo_conexiones else {}
    salida: List[NodoEncima] = []
    for t in capa_tramos.getFeatures():
        if str(_valor(t, "tipo", "")) in _NO_PARTIBLES:
            continue
        pts = _puntos(t.geometry())
        if len(pts) < 2:
            continue
        total = geo.longitud(pts)
        if total <= 2 * minimo:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        caja = QgsRectangle(min(xs) - tolerancia, min(ys) - tolerancia,
                            max(xs) + tolerancia, max(ys) + tolerancia)
        extremos = {str(_valor(t, "nodo_ini", "")), str(_valor(t, "nodo_fin", ""))}
        tid = str(_valor(t, "id", ""))
        for fid in indice.intersects(caja):
            n = capa_nodos.getFeature(fid)
            nid = str(_valor(n, "id", "") or "")
            if not nid or nid in extremos:
                continue
            q = _punto(n.geometry())
            if q is None:
                continue
            _sobre, d = geo.punto_mas_cercano_en(pts, q)
            if d > tolerancia:
                continue
            s = _abscisa(pts, q)
            if s <= minimo or s >= total - minimo:
                continue                  # está en un extremo: no es «en medio»
            encima = NodoEncima(nid, tid, s, d)
            if solo_conexiones and not zanja_mod.falta_conexion(
                    str(_valor(t, "tipo", "") or ""), str(_valor(n, "tipo", "") or ""),
                    del_nodo.get(nid, []), _rumbo_en(pts, q)):
                if paralelos is not None:
                    paralelos.append(encima)
                continue
            salida.append(encima)
    salida.sort(key=lambda e: (e.tramo, e.abscisa))
    return salida


def partir_en_nodos_encima(capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer,
                           tolerancia: float = 0.05) -> ResultadoTopologia:
    """Parte cada tubería en los nodos que tiene encima, usando esos nodos.

    Se parte del final hacia el inicio: `partir_tramo` deja la primera mitad
    con el id original, así que los nodos que quedan por cortar siguen estando
    en ese mismo tramo.
    """
    total = ResultadoTopologia(ok=True)
    encima = nodos_sobre_tramos(capa_nodos, capa_tramos, tolerancia)
    if not encima:
        return total
    num = Numerador(capa_nodos, capa_tramos)
    por_tramo: Dict[str, List[NodoEncima]] = {}
    for e in encima:
        por_tramo.setdefault(e.tramo, []).append(e)
    for tid, lista in por_tramo.items():
        partes = []
        for e in sorted(lista, key=lambda e: -e.abscisa):
            punto = _punto(capa_nodos.getFeature(_fid_de(capa_nodos, e.nodo)).geometry())
            if punto is None:
                continue
            r = partir_tramo(capa_nodos, capa_tramos, tid, punto, numerador=num,
                             nodo_existente=e.nodo)
            if r.ok:
                total.tramos_creados += r.tramos_creados
                total.tramos_modificados += r.tramos_modificados
                partes.append(e.nodo)
            else:
                total.mensajes.extend(r.mensajes)
        if partes:
            total.ids.append(tid)
            total.mensajes.append(
                f"{tid} partido en {', '.join(reversed(partes))}, que estaban encima sin "
                "conectar.")
    return total


def _fid_de(capa, nid: str) -> int:
    for f in capa.getFeatures():
        if str(_valor(f, "id", "")) == nid:
            return f.id()
    return -1


def nodo_para_conectar(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    punto: geo.Punto,
    tolerancia: float,
    tipo_nodo: str = TipoNodo.HIDRANTE.value,
) -> ResultadoTopologia:
    """El nodo de la red en ese punto, partiendo la tubería si hace falta.

    Para colgar algo nuevo (un portalateral) de la red ya dibujada: si en el
    punto hay un nodo se usa ese; si el punto cae a media tubería, la tubería
    se parte allí (en EPANET no hay conexiones a media línea). Sin nada cerca,
    `ok` queda en falso, sin mensajes: no es un error, solo que no hay a qué
    conectarse. `ids[0]` es el nodo y, si se partió, siguen los dos tramos.
    """
    res = ResultadoTopologia()
    tol_nodo = max(tolerancia, 0.06)
    f = nodo_bajo(capa_nodos, punto, tol_nodo)
    if f is not None:
        nid = str(_valor(f, "id", "") or "")
        if nid:
            # una unión pasa a ser la cabecera; un tanque o una válvula, no
            idx = capa_nodos.fields().indexOf("tipo")
            if idx >= 0 and str(_valor(f, "tipo", "")) == TipoNodo.UNION.value \
                    and tipo_nodo != TipoNodo.UNION.value:
                escritura(capa_nodos).changeAttributeValues({f.id(): {idx: tipo_nodo}})
                res.mensajes.append(f"El nodo {nid} pasa de unión a {tipo_nodo}.")
            res.ok = True
            res.ids = [nid]
            return res
    t = tramo_bajo(capa_tramos, punto, tolerancia)
    if t is None:
        return res
    tid = str(_valor(t, "id", "") or "")
    if not tid:
        return res
    return partir_tramo(capa_nodos, capa_tramos, tid, punto, tipo_nodo=tipo_nodo)


def _abscisa(polilinea: Sequence[geo.Punto], punto: geo.Punto) -> float:
    """Distancia desde el inicio de la polilínea hasta el punto, medida sobre ella.

    No basta con la distancia recta al primer vértice: una tubería con codos
    puede pasar dos veces cerca del mismo sitio, y lo que se busca es la
    abscisa del punto donde de verdad se va a cortar.
    """
    mejor_d, mejor_s = float("inf"), 0.0
    acum = 0.0
    for i in range(len(polilinea) - 1):
        a, b = polilinea[i], polilinea[i + 1]
        d = geo.distancia(a, b)
        if d == 0:
            continue
        # proyectar_en_segmento devuelve el punto y su DISTANCIA, no el
        # parámetro: la abscisa hay que medirla desde el arranque del segmento
        proyectado, dist = geo.proyectar_en_segmento(punto, a, b)
        if dist < mejor_d:
            mejor_d, mejor_s = dist, acum + geo.distancia(a, proyectado)
        acum += d
    return mejor_s


def _cota_interpolada(nodos: Dict[str, QgsFeature], tramo: QgsFeature, t: float) -> float:
    a = nodos.get(str(_valor(tramo, "nodo_ini", "")))
    b = nodos.get(str(_valor(tramo, "nodo_fin", "")))
    try:
        za, zb = float(_valor(a, "cota", 0.0) or 0.0), float(_valor(b, "cota", 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return round(za + (zb - za) * t, 3)


def _copiar(f: QgsFeature, campos, id_nuevo: str) -> QgsFeature:
    """Copia el elemento con id nuevo, sin resultados y sin clave primaria."""
    copia = QgsFeature(campos)
    for i in range(campos.count()):
        nombre = campos.at(i).name()
        if nombre in RESULTADOS or nombre.lower() in TECNICOS:
            continue
        try:
            copia[nombre] = f[nombre]
        except (KeyError, IndexError):
            continue
    copia["id"] = id_nuevo
    return copia


def _limpiar_clave(feature: QgsFeature, campos) -> QgsFeature:
    """Vacía la clave primaria para que la asigne el proveedor."""
    for i in range(campos.count()):
        if campos.at(i).name().lower() in TECNICOS:
            feature.setAttribute(i, None)
    return feature


# ---------------------------------------------------------------------------
# unir
# ---------------------------------------------------------------------------


def unir_en_nodo(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    red: Red,
    id_nodo: str,
) -> ResultadoTopologia:
    """Funde en uno los dos tramos que se tocan en un nodo de paso.

    Se niega a hacerlo si el nodo consume agua —emisor o hidrante— porque
    fundir los tramos lo borraría, y con él su caudal: la red seguiría
    calculando, con menos agua y sin decir por qué.
    """
    res = ResultadoTopologia()
    nodo = red.nodos.get(id_nodo)
    if nodo is None:
        return res.fallo(f"El nodo {id_nodo} no está en la red.")
    if nodo.tipo in TIPOS_FUENTE:
        return res.fallo(
            f"{id_nodo} es la fuente de la red: no se puede fundir con nada."
        )
    if nodo.es_consumo:
        return res.fallo(
            f"El nodo {id_nodo} es un {nodo.tipo.value} y consume agua. Unir los "
            "tramos lo borraría y la red perdería ese caudal sin avisar. "
            "Cámbielo antes a «unión» si de verdad ya no riega."
        )

    incidentes = red.adyacencia().get(id_nodo, [])
    if len(incidentes) != 2:
        return res.fallo(
            f"En {id_nodo} se juntan {len(incidentes)} tuberías. Solo se pueden "
            "unir dos: es un nodo de paso lo que sobra, no un cruce."
        )
    (tid_a, _), (tid_b, _) = incidentes
    ta, tb = red.tramos[tid_a], red.tramos[tid_b]
    if TipoTramo.BOMBA in (ta.tipo, tb.tipo):
        return res.fallo("Una bomba no se puede fundir con una tubería.")

    # el que viene de aguas arriba manda: conserva su id y sus atributos
    padre = red.arbol().get(id_nodo)
    if padre is not None and padre[1] == tid_b:
        tid_a, tid_b = tid_b, tid_a
        ta, tb = tb, ta

    tramos, nodos = _por_id(capa_tramos), _por_id(capa_nodos)
    fa, fb = tramos.get(tid_a), tramos.get(tid_b)
    if fa is None or fb is None:
        return res.fallo("No encuentro en la capa los dos tramos a unir.")
    pa, pb = _puntos(fa.geometry()), _puntos(fb.geometry())
    p_nodo = _punto(nodos[id_nodo].geometry()) if id_nodo in nodos else None
    if len(pa) < 2 or len(pb) < 2 or p_nodo is None:
        return res.fallo("Falta geometría en el nodo o en alguno de los tramos.")

    if geo.distancia(pa[-1], p_nodo) > geo.distancia(pa[0], p_nodo):
        pa = list(reversed(pa))
    if geo.distancia(pb[0], p_nodo) > geo.distancia(pb[-1], p_nodo):
        pb = list(reversed(pb))
    fundida = pa + [p for p in pb[1:]]

    lejano_a = ta.nodo_ini if ta.nodo_fin == id_nodo else ta.nodo_fin
    lejano_b = tb.nodo_fin if tb.nodo_ini == id_nodo else tb.nodo_ini

    campos = capa_tramos.fields()
    cambios = {
        campos.indexOf("nodo_ini"): lejano_a,
        campos.indexOf("nodo_fin"): lejano_b,
    }
    if campos.indexOf("longitud") >= 0:
        cambios[campos.indexOf("longitud")] = round(geo.longitud(fundida), 3)
    prov_t = escritura(capa_tramos)
    prov_t.changeGeometryValues({fa.id(): _linea(fundida)})
    prov_t.changeAttributeValues({fa.id(): cambios})
    prov_t.deleteFeatures([fb.id()])
    if id_nodo in nodos:
        escritura(capa_nodos).deleteFeatures([nodos[id_nodo].id()])
        res.nodos_borrados = 1
    capa_tramos.updateExtents()
    capa_tramos.triggerRepaint()
    capa_nodos.triggerRepaint()

    res.ok = True
    res.tramos_borrados = 1
    res.tramos_modificados = 1
    res.ids = [tid_a]
    res.mensajes.append(
        f"{tid_a} y {tid_b} son ahora un solo tramo de {geo.longitud(fundida):.2f} m "
        f"({lejano_a} → {lejano_b}); el nodo {id_nodo} se borró."
    )
    da, db = _valor(fa, "di_mm", 0), _valor(fb, "di_mm", 0)
    if da and db and abs(float(da) - float(db)) > 1e-6:
        res.mensajes.append(
            f"Ojo: tenían distinto diámetro interior ({float(da):g} y {float(db):g} mm). "
            f"El tramo fundido se quedó con {float(da):g} mm, el de {tid_a}."
        )
    return res


# ---------------------------------------------------------------------------
# repetir
# ---------------------------------------------------------------------------


def repetir_cadena(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    red: Red,
    ids_tramos: Sequence[str],
    copias: int,
    separacion: float,
    azimut: Optional[float] = None,
    poligono: Optional[geo.Poligono] = None,
    retiro: float = 0.0,
    tolerancia: float = 0.05,
) -> ResultadoTopologia:
    """Repite un lateral N veces a un espaciamiento dado.

    Cada copia se cuelga del portalateral partiéndolo en el punto que le toca,
    porque en EPANET no hay conexión a media línea: el nodo tiene que existir y
    la tubería tiene que estar partida ahí. Como cada copia parte el tramo que
    la anterior dejó, la búsqueda se rehace en cada vuelta.

    La dirección por defecto es la del tramo que alimenta el lateral —el
    portalateral—, de modo que las copias avanzan a lo largo de él. Si se pasa
    una subunidad, cada copia se recorta a su lindero, que es lo que hace utilizable
    la herramienta en parcelas que no son rectángulos.
    """
    res = ResultadoTopologia()
    if copias < 1:
        return res.fallo("Indique al menos una copia.")
    if abs(separacion) < 1e-9:
        return res.fallo("El espaciamiento no puede ser cero.")

    cadena = red.cadena(ids_tramos)
    if cadena is None:
        return res.fallo(
            "Los tramos seleccionados no forman un lateral continuo colgado de la "
            "fuente. Seleccione el lateral entero y compruebe con «Sanear "
            "topología» que esté bien conectado."
        )
    orden, inicio, _fin = cadena
    ids_nodos = _recorrer(red, orden, inicio)

    nodos, tramos = _por_id(capa_nodos), _por_id(capa_tramos)
    faltan = [n for n in ids_nodos if n not in nodos] + [t for t in orden if t not in tramos]
    if faltan:
        return res.fallo(f"No encuentro en las capas: {', '.join(faltan[:5])}.")

    p_inicio = _punto(nodos[inicio].geometry())
    if p_inicio is None:
        return res.fallo(f"El nodo {inicio} no tiene geometría.")

    rumbo = azimut if azimut is not None else _rumbo_de_avance(red, nodos, tramos, inicio, orden)
    if rumbo is None:
        return res.fallo(
            "No puedo deducir hacia dónde repetir: el lateral no cuelga de un "
            "portalateral. Indique el azimut a mano."
        )

    numerador = Numerador(capa_nodos, capa_tramos)
    hechas = 0
    for k in range(1, copias + 1):
        destino = geo.desplazar(p_inicio, rumbo, separacion * k)
        parcial = _una_copia(
            capa_nodos,
            capa_tramos,
            red,
            orden,
            ids_nodos,
            nodos,
            tramos,
            p_inicio,
            destino,
            numerador,
            poligono,
            retiro,
            tolerancia,
        )
        res.mensajes.extend(parcial.mensajes)
        res.nodos_creados += parcial.nodos_creados
        res.tramos_creados += parcial.tramos_creados
        res.tramos_modificados += parcial.tramos_modificados
        if not parcial.ok:
            res.mensajes.append(f"La copia {k} no se pudo crear; me detengo aquí.")
            break
        hechas += 1

    res.ok = hechas > 0
    if res.ok:
        res.mensajes.insert(
            0,
            f"{hechas} copia(s) del lateral a {separacion:g} m, "
            f"{res.tramos_creados} tramo(s) y {res.nodos_creados} nodo(s) nuevos.",
        )
    return res


def _rumbo_de_avance(red, nodos, tramos, inicio, orden) -> Optional[float]:
    """Dirección del portalateral en el punto donde cuelga el lateral.

    Si el lateral no cuelga de nada —arranca en la fuente— se cae a la
    perpendicular de su propio primer tramo, que es la única dirección con
    sentido en ese caso.
    """
    enlace = red.arbol().get(inicio)
    if enlace is not None:
        f = tramos.get(enlace[1])
        if f is not None:
            pts = _puntos(f.geometry())
            p0 = _punto(nodos[inicio].geometry())
            if len(pts) >= 2 and p0 is not None:
                # el portalateral apunta hacia aguas abajo; puede venir dibujado
                # en cualquier sentido, así que se mira por qué extremo llega
                if geo.distancia(pts[-1], p0) <= geo.distancia(pts[0], p0):
                    return geo.azimut(pts[-2], pts[-1])
                return geo.azimut(pts[1], pts[0])
    f = tramos.get(orden[0])
    if f is None:
        return None
    pts = _puntos(f.geometry())
    if len(pts) < 2:
        return None
    return geo.azimut(pts[0], pts[1]) + math.pi / 2.0


def _una_copia(
    capa_nodos,
    capa_tramos,
    red,
    orden,
    ids_nodos,
    nodos,
    tramos,
    p_inicio,
    destino,
    numerador,
    poligono,
    retiro,
    tolerancia,
) -> ResultadoTopologia:
    res = ResultadoTopologia()
    dx, dy = destino[0] - p_inicio[0], destino[1] - p_inicio[1]

    # --- de dónde cuelga la copia ------------------------------------------
    existente = nodo_bajo(capa_nodos, destino, tolerancia)
    if existente is not None:
        ancla = str(_valor(existente, "id", ""))
        p_ancla = _punto(existente.geometry()) or destino
    else:
        anfitrion = tramo_bajo(capa_tramos, destino, max(tolerancia, 0.5))
        if anfitrion is None:
            return res.fallo(
                "La copia caería fuera del portalateral: no hay tubería en ese "
                "punto. Compruebe el espaciamiento y el número de copias."
            )
        parcial = partir_tramo(
            capa_nodos,
            capa_tramos,
            str(_valor(anfitrion, "id", "")),
            destino,
            numerador=numerador,
        )
        if not parcial.ok:
            res.mensajes.extend(parcial.mensajes)
            return res
        ancla = parcial.ids[0]
        p_ancla, _ = geo.punto_mas_cercano_en(_puntos(anfitrion.geometry()), destino)
        res.nodos_creados += parcial.nodos_creados
        res.tramos_creados += parcial.tramos_creados
        res.tramos_modificados += parcial.tramos_modificados

    # --- hasta dónde llega --------------------------------------------------
    traza = _traza(red, orden, ids_nodos, nodos, dx, dy)
    limite = geo.longitud(traza)
    if poligono is not None and poligono.valido():
        dentro = geo.recortar_al_poligono(traza, poligono, retiro)
        limite = geo.longitud(dentro)
        if limite <= tolerancia:
            return res.fallo("La copia queda fuera de la subunidad: no se creó.")

    # --- nodos --------------------------------------------------------------
    equivalencia = {ids_nodos[0]: ancla}
    nuevos_nodos, s_de = [], _distancias(red, orden, ids_nodos, nodos)
    campos_n = capa_nodos.fields()
    for nid in ids_nodos[1:]:
        if s_de[nid] > limite + tolerancia:
            continue
        origen = nodos[nid]
        p = _punto(origen.geometry())
        copia = _copiar(origen, campos_n, numerador.nuevo(_prefijo(nid)))
        copia.setGeometry(_punto_geom((p[0] + dx, p[1] + dy)))
        equivalencia[nid] = str(copia["id"])
        nuevos_nodos.append(copia)
    ok, _ = escritura(capa_nodos).addFeatures(nuevos_nodos) if nuevos_nodos else (True, [])
    if not ok:
        return res.fallo("El proveedor rechazó los nodos de la copia.")
    res.nodos_creados += len(nuevos_nodos)

    # --- tramos -------------------------------------------------------------
    campos_t = capa_tramos.fields()
    i_long = campos_t.indexOf("longitud")
    nuevos_tramos = []
    actual = ids_nodos[0]
    for tid in orden:
        t = red.tramos[tid]
        siguiente = t.nodo_fin if t.nodo_ini == actual else t.nodo_ini
        if siguiente not in equivalencia:
            break
        pts = geo.trasladar(_puntos(tramos[tid].geometry()), dx, dy)
        if geo.distancia(pts[0], _pos(nodos, actual, dx, dy)) > geo.distancia(
            pts[-1], _pos(nodos, actual, dx, dy)
        ):
            pts = list(reversed(pts))
        if actual == ids_nodos[0]:
            # el nodo de enganche está sobre el portalateral, que no tiene por
            # qué pasar exactamente por el punto teórico: manda el nodo
            pts[0] = p_ancla
        copia = _copiar(tramos[tid], campos_t, numerador.nuevo(_prefijo(tid)))
        copia.setGeometry(_linea(pts))
        copia["nodo_ini"] = equivalencia[actual]
        copia["nodo_fin"] = equivalencia[siguiente]
        if i_long >= 0:
            copia["longitud"] = round(geo.longitud(pts), 3)
        nuevos_tramos.append(copia)
        actual = siguiente
    if not nuevos_tramos:
        return res.fallo("La copia no conservó ningún tramo dentro de la subunidad.")
    ok, _ = escritura(capa_tramos).addFeatures(nuevos_tramos)
    if not ok:
        return res.fallo("El proveedor rechazó los tramos de la copia.")
    res.tramos_creados += len(nuevos_tramos)

    capa_nodos.updateExtents()
    capa_tramos.updateExtents()
    capa_nodos.triggerRepaint()
    capa_tramos.triggerRepaint()
    res.ok = True
    if len(nuevos_tramos) < len(orden):
        res.mensajes.append(
            f"Una copia se recortó al lindero: {len(nuevos_tramos)} de "
            f"{len(orden)} tramos."
        )
    return res


def _prefijo(identificador: str) -> str:
    """Letras iniciales del id, para que las copias sigan la misma familia."""
    letras = "".join(c for c in str(identificador) if not c.isdigit())
    return letras or "X"


def _pos(nodos, nid, dx, dy) -> geo.Punto:
    p = _punto(nodos[nid].geometry())
    return (p[0] + dx, p[1] + dy)


def _traza(red, orden, ids_nodos, nodos, dx, dy) -> List[geo.Punto]:
    """Traza de la copia como la línea que une sus nodos, ya desplazada.

    Se mide de nodo a nodo, no vértice a vértice, para que la abscisa con la
    que se decide qué nodos entran en la subunidad y la longitud recortada estén
    medidas sobre la misma línea.
    """
    puntos: List[geo.Punto] = []
    for nid in ids_nodos:
        p = _punto(nodos[nid].geometry())
        if p is None:
            continue
        puntos.append((p[0] + dx, p[1] + dy))
    return puntos


def _distancias(red, orden, ids_nodos, nodos) -> Dict[str, float]:
    """Distancia acumulada de cada nodo de la cadena desde su inicio."""
    salida, acum = {ids_nodos[0]: 0.0}, 0.0
    for i in range(1, len(ids_nodos)):
        a = _punto(nodos[ids_nodos[i - 1]].geometry())
        b = _punto(nodos[ids_nodos[i]].geometry())
        if a is not None and b is not None:
            acum += geo.distancia(a, b)
        salida[ids_nodos[i]] = acum
    return salida
