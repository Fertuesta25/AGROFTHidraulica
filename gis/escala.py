"""El puente entre QGIS y `core.escala`: medir cuánto deforma un CRS.

La cuenta está en el núcleo, que no depende de QGIS y se puede contrastar contra
otra implementación. Aquí solo se consigue lo que hace falta para hacerla: dos
puntos de la zona de trabajo, en el CRS de la capa y en geográficas.

Todo va envuelto en `try`: esto es un aviso, y un aviso que impida trabajar es
peor que no avisar.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import Optional, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsPointXY,
    QgsProject,
)

from ..core import escala as nucleo

#: Longitud del segmento con el que se mide. Un kilómetro es suficiente para que
#: el redondeo no pese y bastante corto para que el factor sea el de aquí.
PATRON = 1000.0


def _centro(capa) -> Optional[QgsPointXY]:
    """Un punto de la zona de trabajo: el centro de lo dibujado.

    Con la capa vacía no hay zona de trabajo que valga y se devuelve None: el
    factor se mide donde está la red, no en el origen de coordenadas.
    """
    try:
        extension = capa.extent()
        if extension is None or extension.isEmpty():
            return None
        centro = extension.center()
        return QgsPointXY(centro.x(), centro.y())
    except (AttributeError, RuntimeError, TypeError):
        return None


def factor_de(capa, punto: Optional[QgsPointXY] = None) -> Optional[float]:
    """Metros de mapa por metro de suelo en la zona de esa capa, o None."""
    try:
        crs = capa.crs()
    except (AttributeError, RuntimeError):
        return None
    return factor_de_crs(crs, punto if punto is not None else _centro(capa))


def factor_de_crs(crs, punto: Optional[QgsPointXY]) -> Optional[float]:
    if crs is None or punto is None:
        return None
    try:
        geograficas = QgsCoordinateReferenceSystem("EPSG:4326")
        if not geograficas.isValid() or crs == geograficas:
            return None
        ct = QgsCoordinateTransform(crs, geograficas, QgsProject.instance())
        a = ct.transform(punto)
        b = ct.transform(QgsPointXY(punto.x() + PATRON, punto.y()))
    except Exception:  # noqa: BLE001 - un aviso nunca puede impedir trabajar
        silenciado()
        return None
    return nucleo.factor_de_escala(PATRON, ((a.x(), a.y()), (b.x(), b.y())))


def revisar(capa) -> Tuple[Optional[float], str]:
    """(factor, aviso). El aviso es cadena vacía cuando no hay nada que decir."""
    factor = factor_de(capa)
    if factor is None or nucleo.aceptable(factor):
        return factor, ""
    try:
        codigo = capa.crs().authid()
    except (AttributeError, RuntimeError):
        codigo = ""
    return factor, nucleo.explicacion(factor, codigo)
