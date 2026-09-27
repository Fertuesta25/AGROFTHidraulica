"""Sectores de riego: puente entre la capa de polígonos de QGIS y `core.geometria`.

Un sector es la unidad de riego que se opera junta: su lindero define hasta
dónde llegan los laterales y, cuando el portalateral se traza por el borde, de
qué lado quedan. Aquí se leen los polígonos de la capa y se convierten en los
objetos `Poligono` de Python puro con los que trabaja el resto del cálculo.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from qgis.core import (
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsSpatialIndex,
    QgsVectorLayer,
)

from ..core import geometria as geo
from .deshacer import escritura


def transformacion(crs_origen, crs_destino):
    """Transformación entre dos CRS, o None si no hace falta.

    El sector puede venir de una capa que el usuario ya tenía, en otro sistema
    de coordenadas que el de la red. Sin esto el lindero caería a kilómetros de
    los laterales y el recorte no encontraría nada.
    """
    if crs_origen is None or crs_destino is None:
        return None
    try:
        if crs_origen == crs_destino:
            return None
        return QgsCoordinateTransform(crs_origen, crs_destino, QgsProject.instance())
    except Exception:  # noqa: BLE001
        return None


def transformar_punto(punto: QgsPointXY, ct) -> QgsPointXY:
    if ct is None:
        return punto
    try:
        return ct.transform(punto)
    except Exception:  # noqa: BLE001
        return punto


def transformar_puntos(coords, ct):
    if ct is None:
        return [tuple(p) for p in coords]
    salida = []
    for p in coords:
        q = transformar_punto(QgsPointXY(*p), ct)
        salida.append((q.x(), q.y()))
    return salida


def _anillos_de(geometria: QgsGeometry, punto: Optional[QgsPointXY] = None):
    """Anillos (exterior, huecos) del polígono, en coordenadas de la capa.

    Con multipolígonos se toma la parte que contiene `punto`; si no se indica
    ninguno, o ninguna lo contiene, la de mayor área — que es la que el usuario
    entiende como «el sector».
    """
    if geometria is None or geometria.isEmpty():
        return None
    if geometria.isMultipart():
        partes = geometria.asMultiPolygon()
    else:
        partes = [geometria.asPolygon()]
    partes = [p for p in partes if p and len(p[0]) >= 4]
    if not partes:
        return None
    if punto is not None:
        for parte in partes:
            if geo.punto_en_anillo(
                (punto.x(), punto.y()), [(p.x(), p.y()) for p in parte[0]]
            ):
                return parte
    return max(partes, key=lambda p: geo.area_poligono([(q.x(), q.y()) for q in p[0]]))


def poligono_de(
    feature: QgsFeature, punto: Optional[QgsPointXY] = None, ct=None
) -> Optional[geo.Poligono]:
    """Convierte un registro de la capa de sectores en un `Poligono`.

    `ct` transforma del CRS de la capa de sectores al de la red; `punto` viene
    en el CRS de la capa, no en el de la red.
    """
    if feature is None:
        return None
    geometria = feature.geometry()
    if ct is not None and geometria is not None:
        try:
            geometria = QgsGeometry(geometria)
            geometria.transform(ct)
            punto = None          # el punto ya no sirve: esta en el otro CRS
        except Exception:  # noqa: BLE001
            geometria = feature.geometry()
    parte = _anillos_de(geometria, punto)
    if parte is None:
        return None
    exterior = [(p.x(), p.y()) for p in parte[0]]
    huecos = [[(p.x(), p.y()) for p in anillo] for anillo in parte[1:] if len(anillo) >= 4]
    return geo.Poligono(exterior=exterior, huecos=huecos, nombre=etiqueta_de(feature))


def nombres_campos(feature: QgsFeature) -> set:
    """Los campos que trae la feature. Vacío si no se puede preguntar.

    Se usa desde fuera del módulo —los turnos leen «turno» y «area_ha» de la
    misma capa— porque una capa de sectores que el usuario ya tenía puede no
    traer todos los campos del esquema del plugin.
    """
    try:
        return {f.name() for f in feature.fields()}
    except (AttributeError, TypeError):
        return set()


#: Nombre anterior, todavía usado dentro de este módulo.
_nombres_campos = nombres_campos


def etiqueta_de(feature: QgsFeature) -> str:
    campos = _nombres_campos(feature)
    for campo in ("nombre", "id"):
        if campo in campos:
            valor = feature[campo]
            if valor not in (None, ""):
                return str(valor)
    return f"sector {feature.id()}"


def retiro_de(feature: QgsFeature, por_defecto: float = 0.0) -> float:
    """Retiro contra el lindero guardado en el propio sector, si lo tiene."""
    if feature is None or "retiro_m" not in _nombres_campos(feature):
        return por_defecto
    valor = feature["retiro_m"]
    try:
        valor = float(valor)
    except (TypeError, ValueError):
        return por_defecto
    return valor if valor > 0 else por_defecto


def listar(capa: QgsVectorLayer) -> List[Tuple[int, str]]:
    """(fid, etiqueta) de cada sector, ordenados por etiqueta."""
    if capa is None:
        return []
    filas = [(f.id(), etiqueta_de(f)) for f in capa.getFeatures()]
    return sorted(filas, key=lambda t: t[1])


def por_fid(capa: QgsVectorLayer, fid: int) -> Optional[QgsFeature]:
    if capa is None or fid is None:
        return None
    f = capa.getFeature(fid)
    return f if f.isValid() else None


def sector_en(capa: QgsVectorLayer, punto: QgsPointXY) -> Optional[QgsFeature]:
    """Sector que contiene el punto (el primero que lo contenga)."""
    if capa is None:
        return None
    indice = QgsSpatialIndex(capa.getFeatures())
    geom = QgsGeometry.fromPointXY(punto)
    for fid in indice.intersects(geom.boundingBox()):
        f = capa.getFeature(fid)
        if f.isValid() and f.geometry() is not None and f.geometry().intersects(geom):
            return f
    return None


def sector_del_trazo(capa: QgsVectorLayer, polilinea) -> Optional[QgsFeature]:
    """Sector bajo la línea dibujada.

    Se prueba con el punto medio y con los extremos: un portalateral trazado
    justo por el lindero puede caer sobre el borde o un palmo afuera, y aun así
    el sector que el usuario quiere es evidente. Si ninguno acierta, se devuelve
    el sector más cercano al punto medio dentro de una tolerancia corta.
    """
    if capa is None or len(polilinea) < 2:
        return None
    medio = geo.interpolar(polilinea, geo.longitud(polilinea) / 2.0)
    candidatos = [medio, polilinea[0], polilinea[-1]]
    for p in candidatos:
        f = sector_en(capa, QgsPointXY(*p))
        if f is not None:
            return f
    return _mas_cercano(capa, QgsPointXY(*medio), tolerancia=5.0)


def _mas_cercano(
    capa: QgsVectorLayer, punto: QgsPointXY, tolerancia: float
) -> Optional[QgsFeature]:
    geom = QgsGeometry.fromPointXY(punto)
    mejor, mejor_d = None, tolerancia
    for f in capa.getFeatures():
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        d = g.distance(geom)
        if d <= mejor_d:
            mejor, mejor_d = f, d
    return mejor


def siguiente_id(capa: QgsVectorLayer, prefijo: str = "S") -> str:
    usados = {str(f["id"]) for f in capa.getFeatures()} if capa is not None else set()
    i = 1
    while f"{prefijo}{i}" in usados:
        i += 1
    return f"{prefijo}{i}"


def crear_sector(
    capa: QgsVectorLayer,
    anillo,
    nombre: str = "",
    cultivo: str = "",
    retiro: float = 0.0,
    ct=None,
) -> Tuple[Optional[str], List[str]]:
    """Añade un sector a la capa a partir de los vértices dibujados.

    `ct` transforma del CRS del lienzo al de la capa de sectores.
    """
    mensajes: List[str] = []
    if capa is None:
        return None, ["No hay capa de sectores."]
    pts = [transformar_punto(QgsPointXY(*p), ct) for p in anillo]
    if len(pts) < 3:
        return None, ["Un sector necesita al menos tres vértices."]
    geometria = QgsGeometry.fromPolygonXY([pts])
    if geometria is None or geometria.isEmpty():
        return None, ["No se pudo construir el polígono del sector."]
    if not geometria.isGeosValid():
        arreglada = geometria.makeValid()
        if arreglada is not None and not arreglada.isEmpty():
            geometria = arreglada
            mensajes.append("El polígono se cruzaba a sí mismo: se corrigió.")
        else:
            return None, ["El polígono se cruza a sí mismo y no se pudo corregir."]

    sid = siguiente_id(capa)
    f = QgsFeature(capa.fields())
    f.setGeometry(geometria)
    valores = {
        "id": sid,
        "nombre": nombre or sid,
        "cultivo": cultivo,
        "retiro_m": round(float(retiro), 2),
        "area_ha": round(geometria.area() / 10000.0, 4),
    }
    for clave, valor in valores.items():
        if capa.fields().indexOf(clave) >= 0:
            f[clave] = valor
    ok, _ = escritura(capa).addFeatures([f])
    if not ok:
        return None, ["No se pudo escribir el sector en la capa."]
    capa.updateExtents()
    capa.triggerRepaint()
    mensajes.insert(
        0, f"Sector {valores['nombre']}: {valores['area_ha']:.3f} ha, {len(pts)} vértices."
    )
    return sid, mensajes


def actualizar_areas(capa: QgsVectorLayer) -> int:
    """Rellena `area_ha` en todos los sectores. Devuelve cuántos se tocaron."""
    if capa is None:
        return 0
    idx = capa.fields().indexOf("area_ha")
    if idx < 0:
        return 0
    cambios = {}
    for f in capa.getFeatures():
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        cambios[f.id()] = {idx: round(g.area() / 10000.0, 4)}
    if cambios:
        escritura(capa).changeAttributeValues(cambios)
        capa.triggerRepaint()
    return len(cambios)
