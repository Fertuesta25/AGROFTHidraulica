"""Los fundos: la base para dividir el terreno en subunidades.

El fundo es el polígono que delimita el proyecto; puede haber más de uno, cada
uno con su caudal disponible. Dentro de él están las subunidades de riego, cada
una con una válvula y un portalateral con sus laterales; un turno de riego
agrupa subunidades que se riegan a la vez. Dividir el fundo en subunidades NO
lo borra, y cada subunidad guarda en su campo `lote` de qué fundo salió: así se
puede volver a dividir cambiando la rejilla, y los turnos se pueden repartir
fundo por fundo.

Aquí solo está lo que toca capas de QGIS; los turnos viven en `core.turnos`.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import Dict, List, Optional, Tuple

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsSpatialIndex, QgsVectorLayer

from . import capas as capas_mod
from . import sectores as sectores_mod
from .deshacer import escritura

LOTE = "lote"
#: prefijo de los identificadores que se ponen solos
PREFIJO = "L"


def buscar_lotes() -> Optional[QgsVectorLayer]:
    return capas_mod.buscar_capa_por_nombre(capas_mod.CAPA_LOTES)


def nombre_de(feature: Optional[QgsFeature]) -> str:
    return sectores_mod.etiqueta_de(feature) if feature is not None else ""


def geometria_en(feature: QgsFeature, crs_origen, crs_destino) -> Optional[QgsGeometry]:
    """Copia de la geometría del elemento, pasada a otro CRS si hace falta."""
    g = feature.geometry() if feature is not None else None
    if g is None or g.isEmpty():
        return None
    g = QgsGeometry(g)
    ct = sectores_mod.transformacion(crs_origen, crs_destino)
    if ct is not None:
        try:
            g.transform(ct)
        except Exception:  # noqa: BLE001
            silenciado()
            return None
    return g


def elemento_en(capa: Optional[QgsVectorLayer], punto: QgsPointXY, crs_punto=None):
    """El fundo que contiene el punto, dado en `crs_punto`."""
    if capa is None:
        return None
    ct = sectores_mod.transformacion(crs_punto, capa.crs()) if crs_punto is not None else None
    return sectores_mod.sector_en(capa, sectores_mod.transformar_punto(punto, ct))


def que_contiene(capa: Optional[QgsVectorLayer], geometria: QgsGeometry, crs_geometria=None) -> str:
    """Nombre del fundo donde cae la geometría (por un punto interior)."""
    if capa is None or geometria is None or geometria.isEmpty():
        return ""
    try:
        punto = geometria.pointOnSurface().asPoint()
    except Exception:  # noqa: BLE001
        punto = geometria.centroid().asPoint()
    return nombre_de(elemento_en(capa, QgsPointXY(punto.x(), punto.y()), crs_geometria))


def sectores_del_lote(capa_sectores: Optional[QgsVectorLayer], lote: str) -> List[int]:
    """fid de las subunidades que salieron de ese fundo (por su campo `lote`)."""
    if capa_sectores is None or not lote or capa_sectores.fields().indexOf("lote") < 0:
        return []
    return [f.id() for f in capa_sectores.getFeatures() if str(f["lote"] or "") == lote]


def crear(
    capa: QgsVectorLayer,
    anillo,
    ct=None,
    nombre: str = "",
    cultivo: str = "",
) -> Tuple[Optional[str], List[str]]:
    """Añade un fundo dibujado. Devuelve (id, mensajes)."""
    if capa is None:
        return None, ["No hay capa de fundos."]
    pts = [sectores_mod.transformar_punto(QgsPointXY(*p), ct) for p in anillo]
    if len(pts) < 3:
        return None, ["El fundo necesita al menos tres vértices."]
    geometria = QgsGeometry.fromPolygonXY([pts])
    mensajes: List[str] = []
    if not geometria.isGeosValid():
        arreglada = geometria.makeValid()
        if arreglada is None or arreglada.isEmpty():
            return None, ["El polígono se cruza a sí mismo y no se pudo corregir."]
        geometria = arreglada
        mensajes.append("El polígono se cruzaba a sí mismo: se corrigió.")
    from .geometria_capa import partes_para

    partes = partes_para(geometria, capa)
    if not partes:
        return None, ["El polígono no tiene superficie."]
    geometria = max(partes, key=lambda p: p.area())
    ident = sectores_mod.siguiente_id(capa, PREFIJO)
    f = QgsFeature(capa.fields())
    f.setGeometry(geometria)
    valores = {
        "id": ident,
        "nombre": nombre or ident,
        "cultivo": cultivo,
        "area_ha": round(geometria.area() / 10000.0, 4),
        "orden": capa.featureCount() + 1,
    }
    for clave, valor in valores.items():
        if capa.fields().indexOf(clave) >= 0:
            f[clave] = valor
    ok, _ = escritura(capa).addFeatures([f])
    if not ok:
        return None, ["No se pudo escribir el fundo en la capa."]
    capa.updateExtents()
    capa.triggerRepaint()
    mensajes.insert(0, f"Fundo {valores['nombre']}: {valores['area_ha']:.3f} ha.")
    return ident, mensajes


class LocalizadorLotes:
    """A qué fundo pertenece una subunidad, por su posición (para las que no lo dicen)."""

    def __init__(self, capa: Optional[QgsVectorLayer], crs_destino=None):
        self._indice = QgsSpatialIndex()
        self._lotes: Dict[int, Tuple[str, QgsGeometry]] = {}
        if capa is None:
            return
        for f in capa.getFeatures():
            g = geometria_en(f, capa.crs(), crs_destino) if crs_destino is not None else (
                QgsGeometry(f.geometry()) if f.geometry() is not None else None)
            if g is None or g.isEmpty():
                continue
            caja = QgsFeature(f.id())
            caja.setGeometry(g)
            self._indice.addFeature(caja)
            self._lotes[f.id()] = (nombre_de(f), g)

    @property
    def vacio(self) -> bool:
        return not self._lotes

    def lote_de(self, geometria: Optional[QgsGeometry]) -> str:
        if geometria is None or geometria.isEmpty() or self.vacio:
            return ""
        try:
            punto = geometria.pointOnSurface()
        except Exception:  # noqa: BLE001
            punto = geometria.centroid()
        for fid in self._indice.intersects(punto.boundingBox()):
            nombre, g = self._lotes[fid]
            if g.intersects(punto):
                return nombre
        return ""


def lotes_de_sectores(capa_sectores: Optional[QgsVectorLayer],
                      capa_lotes: Optional[QgsVectorLayer]) -> Dict[int, str]:
    """{fid de la subunidad: fundo}: el campo `lote` y, si está vacío, la posición."""
    if capa_sectores is None:
        return {}
    tiene_campo = capa_sectores.fields().indexOf("lote") >= 0
    loc = LocalizadorLotes(capa_lotes, capa_sectores.crs()) if capa_lotes is not None else None
    salida = {}
    for f in capa_sectores.getFeatures():
        lote = str(f["lote"] or "").strip() if tiene_campo else ""
        if not lote and loc is not None and not loc.vacio:
            lote = loc.lote_de(f.geometry())
        salida[f.id()] = lote
    return salida
