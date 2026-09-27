"""Muestreo de cotas desde un MDE y perfiles longitudinales."""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from qgis.core import (
    QgsCoordinateTransform,
    QgsPointXY,
    QgsProject,
    QgsRaster,
    QgsRasterLayer,
    QgsVectorLayer,
)

from ..compat import buscar_enum
from .deshacer import escritura

FORMATO_VALOR = buscar_enum(QgsRaster, "IdentifyFormatValue")
if FORMATO_VALOR is None:  # QGIS 4: Qgis.RasterIdentifyFormat.Value
    from qgis.core import Qgis

    FORMATO_VALOR = Qgis.RasterIdentifyFormat.Value


class MuestreadorDEM:
    """Muestrea cotas de un raster, transformando el CRS cuando hace falta."""

    def __init__(self, dem: QgsRasterLayer, crs_origen=None, banda: int = 1):
        self.dem = dem
        self.banda = banda
        self.provider = dem.dataProvider()
        self._transform = None
        if crs_origen is not None and crs_origen != dem.crs():
            self._transform = QgsCoordinateTransform(
                crs_origen, dem.crs(), QgsProject.instance()
            )

    def cota(self, punto: QgsPointXY) -> Optional[float]:
        p = self._transform.transform(punto) if self._transform else punto
        res = self.provider.identify(p, FORMATO_VALOR)
        if not res.isValid():
            return None
        valor = res.results().get(self.banda)
        if valor is None:
            return None
        try:
            v = float(valor)
        except (TypeError, ValueError):
            return None
        if v != v:  # NaN
            return None
        return v

    def cotas(self, puntos: Sequence[QgsPointXY]) -> List[Optional[float]]:
        return [self.cota(p) for p in puntos]

    def perfil(
        self, puntos: Sequence[QgsPointXY], paso: float = 5.0
    ) -> List[Tuple[float, float]]:
        """Perfil (distancia acumulada, cota) densificando la polilínea."""
        salida: List[Tuple[float, float]] = []
        acum = 0.0
        for i in range(len(puntos) - 1):
            a, b = puntos[i], puntos[i + 1]
            dx, dy = b.x() - a.x(), b.y() - a.y()
            largo = (dx * dx + dy * dy) ** 0.5
            n = max(1, int(largo // paso))
            for k in range(n):
                t = k / n
                p = QgsPointXY(a.x() + dx * t, a.y() + dy * t)
                z = self.cota(p)
                if z is not None:
                    salida.append((acum + largo * t, z))
            acum += largo
        z = self.cota(puntos[-1]) if puntos else None
        if z is not None:
            salida.append((acum, z))
        return salida

    def pendiente_pct(self, a: QgsPointXY, b: QgsPointXY) -> Optional[float]:
        za, zb = self.cota(a), self.cota(b)
        if za is None or zb is None:
            return None
        dx, dy = b.x() - a.x(), b.y() - a.y()
        largo = (dx * dx + dy * dy) ** 0.5
        if largo == 0:
            return 0.0
        return 100.0 * (zb - za) / largo


def actualizar_cotas(
    capa_nodos: QgsVectorLayer, dem: QgsRasterLayer, solo_vacias: bool = False
) -> Tuple[int, int]:
    """Rellena el campo 'cota' de la capa de nodos desde el MDE.

    Devuelve (actualizados, sin_dato).
    """
    muestreador = MuestreadorDEM(dem, capa_nodos.crs())
    idx = capa_nodos.fields().indexOf("cota")
    if idx < 0:
        raise ValueError("La capa de nodos no tiene el campo 'cota'.")

    cambios = {}
    sin_dato = 0
    for f in capa_nodos.getFeatures():
        if solo_vacias and f["cota"] not in (None, 0):
            continue
        geom = f.geometry()
        if geom.isEmpty():
            continue
        z = muestreador.cota(geom.asPoint())
        if z is None:
            sin_dato += 1
            continue
        cambios[f.id()] = {idx: round(z, 3)}

    if cambios:
        escritura(capa_nodos).changeAttributeValues(cambios)
        capa_nodos.triggerRepaint()
    return len(cambios), sin_dato


def buscar_dem() -> Optional[QgsRasterLayer]:
    """Primer raster de una sola banda del proyecto: candidato a MDE."""
    for capa in QgsProject.instance().mapLayers().values():
        if isinstance(capa, QgsRasterLayer) and capa.bandCount() == 1:
            return capa
    return None
