"""Ajustar una geometría al tipo de la capa antes de escribirla.

Un GeoPackage de polígonos SIMPLES rechaza al guardar (no al añadir) lo que no
sea exactamente un polígono 2D: un MultiPolygon de dos partes, un PolygonZ, una
colección con un segmento suelto. QGIS deja meterlos en el búfer de edición y
el error aparece al pulsar Guardar, cuando ya no se sabe qué elemento era:
«no se añadieron 12 objetos: el tipo de geometría no es compatible». Eso salía
al sectorizar un predio que venía de un plano con cotas (Z) o cuando un camino
partía un sector en dos trozos.

`partes_para(geometria, capa)` devuelve la lista de geometrías que esa capa sí
acepta: sin Z ni M si la capa no las tiene, solo las piezas de la dimensión de
la capa, y partida en piezas si la capa es de tipo simple.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import List, Optional

from qgis.core import QgsGeometry


def _wkb(capa) -> Optional[int]:
    try:
        return capa.wkbType()
    except (AttributeError, RuntimeError):
        return None


def _es_multi(tipo) -> bool:
    try:
        from qgis.core import QgsWkbTypes

        return bool(QgsWkbTypes.isMultiType(tipo))
    except Exception:  # noqa: BLE001
        silenciado()
        return False


def _tiene(tipo, que: str) -> bool:
    try:
        from qgis.core import QgsWkbTypes

        return bool(getattr(QgsWkbTypes, que)(tipo))
    except Exception:  # noqa: BLE001
        silenciado()
        return True  # sin saberlo, no se toca nada


def _dimension(capa) -> Optional[int]:
    """0 punto, 1 línea, 2 superficie (el mismo número en QGIS 3 y en 4)."""
    try:
        return int(capa.geometryType())
    except (AttributeError, RuntimeError, TypeError, ValueError):
        try:
            return int(getattr(capa.geometryType(), "value"))
        except Exception:  # noqa: BLE001
            silenciado()
            return None


def _tipo_de(g: QgsGeometry) -> Optional[int]:
    try:
        return int(g.type())
    except (TypeError, ValueError):
        try:
            return int(getattr(g.type(), "value"))
        except Exception:  # noqa: BLE001
            silenciado()
            return None


def partes_para(geometria: Optional[QgsGeometry], capa) -> List[QgsGeometry]:
    """Las geometrías que `capa` acepta a partir de `geometria` (puede ser [])."""
    if geometria is None or geometria.isEmpty():
        return []
    try:
        return _partes_para(geometria, capa)
    except Exception:  # noqa: BLE001 - mejor escribir tal cual que no escribir
        return [geometria]


def _partes_para(geometria: QgsGeometry, capa) -> List[QgsGeometry]:
    g = QgsGeometry(geometria)
    tipo = _wkb(capa)
    if tipo is None:
        return [g]
    # 1. sin Z ni M si la capa no las tiene
    try:
        abstracta = g.constGet().clone()
        cambio = False
        if not _tiene(tipo, "hasZ") and abstracta.is3D():
            abstracta.dropZValue()
            cambio = True
        if not _tiene(tipo, "hasM") and abstracta.isMeasure():
            abstracta.dropMValue()
            cambio = True
        if cambio:
            g = QgsGeometry(abstracta)
    except Exception:  # noqa: BLE001 - si no se puede, se intenta igual
        silenciado()
        pass
    # 2. solo las piezas de la dimensión de la capa (una colección puede traer
    #    un segmento suelto del recorte)
    dimension = _dimension(capa)
    piezas = [g]
    if g.isMultipart() or _tipo_de(g) != dimension:
        try:
            piezas = [QgsGeometry(p) for p in g.asGeometryCollection()
                      if p is not None and not p.isEmpty()]
        except Exception:  # noqa: BLE001
            piezas = [g]
    if dimension is not None:
        piezas = [p for p in piezas if _tipo_de(p) == dimension]
    if dimension == 2:
        piezas = [p for p in piezas if p.area() > 0]
    if not piezas:
        return []
    # 3. multi en una capa multi; partido en una simple
    if _es_multi(tipo):
        unida = piezas[0] if len(piezas) == 1 else QgsGeometry.collectGeometry(piezas)
        unida.convertToMultiType()
        return [unida]
    for p in piezas:
        if p.isMultipart():
            p.convertToSingleType()
    return piezas
