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


#: Lado de las teselas que se leen de una vez, en píxeles.
TESELA = 256
#: Cuántas teselas se guardan: 64 de 256×256 son unos 16 MB en float32.
TESELAS_EN_MEMORIA = 64


class MuestreadorDEM:
    """Muestrea cotas de un raster, transformando el CRS cuando hace falta.

    **Por bloques.** Preguntar al proveedor píxel a píxel (`identify`) cuesta
    una llamada por punto, y un perfil cada 5 m de una conducción de 10 km o
    las cotas de 50 000 nodos son decenas de miles de llamadas. Aquí el MDE se
    lee en teselas de 256×256 píxeles que se guardan en memoria: los puntos
    vecinos, que es lo que se pide siempre, caen casi todos en la misma tesela.
    El valor es el del píxel que contiene el punto, el mismo que da
    `identify`; si el proveedor no sabe leer bloques, se vuelve a `identify`.
    """

    def __init__(self, dem: QgsRasterLayer, crs_origen=None, banda: int = 1):
        self.dem = dem
        self.banda = banda
        self.provider = dem.dataProvider()
        self._transform = None
        if crs_origen is not None and crs_origen != dem.crs():
            self._transform = QgsCoordinateTransform(
                crs_origen, dem.crs(), QgsProject.instance()
            )
        self._teselas = {}
        self._por_bloques = True
        try:
            self._ext = dem.extent()
            self._rx = float(dem.rasterUnitsPerPixelX())
            self._ry = float(dem.rasterUnitsPerPixelY())
            self._ancho = int(dem.width())
            self._alto = int(dem.height())
            if self._rx <= 0 or self._ry <= 0 or self._ancho <= 0 or self._alto <= 0:
                self._por_bloques = False
        except Exception:  # noqa: BLE001  un raster raro: píxel a píxel
            self._por_bloques = False

    def _tesela(self, tx: int, ty: int):
        clave = (tx, ty)
        bloque = self._teselas.get(clave)
        if bloque is not None:
            return bloque
        from qgis.core import QgsRectangle

        c0, r0 = tx * TESELA, ty * TESELA
        c1, r1 = min(self._ancho, c0 + TESELA), min(self._alto, r0 + TESELA)
        x0 = self._ext.xMinimum() + c0 * self._rx
        x1 = self._ext.xMinimum() + c1 * self._rx
        y0 = self._ext.yMaximum() - r0 * self._ry
        y1 = self._ext.yMaximum() - r1 * self._ry
        bloque = self.provider.block(self.banda, QgsRectangle(x0, y1, x1, y0), c1 - c0, r1 - r0)
        if bloque is None or not bloque.isValid():
            raise RuntimeError("el proveedor no devolvió el bloque")
        if len(self._teselas) >= TESELAS_EN_MEMORIA:
            self._teselas.pop(next(iter(self._teselas)))
        self._teselas[clave] = bloque
        return bloque

    def _cota_por_bloque(self, p) -> Optional[float]:
        import math

        col = math.floor((p.x() - self._ext.xMinimum()) / self._rx)
        fila = math.floor((self._ext.yMaximum() - p.y()) / self._ry)
        if col < 0 or fila < 0 or col >= self._ancho or fila >= self._alto:
            return None
        bloque = self._tesela(col // TESELA, fila // TESELA)
        c, f = col % TESELA, fila % TESELA
        if bloque.isNoData(f, c):
            return None
        v = float(bloque.value(f, c))
        if v != v:
            return None
        return v

    def cota(self, punto: QgsPointXY) -> Optional[float]:
        p = self._transform.transform(punto) if self._transform else punto
        if self._por_bloques:
            try:
                return self._cota_por_bloque(p)
            except Exception:  # noqa: BLE001  se vuelve a identify y no se insiste
                self._por_bloques = False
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
