"""Pruebas de imagen: dibujar una capa como la dibuja QGIS y medir el resultado.

Las pruebas del desarrollo corren con dobles de QGIS, que no pintan nada: por
eso la capa de ventosas pudo publicarse vacía durante cuatro versiones sin que
ninguna prueba lo viera (0.120.0 a 0.120.3). Aquí se dibuja de verdad, fuera de
pantalla, y se mide la tinta: si hay símbolo, de qué color, cuánto ocupa y si
queda por encima de lo que debe. No se compara con imágenes guardadas, que
cambian con la versión de QGIS y el suavizado; se comprueban propiedades.

Lo usa la autoprueba del plugin, que corre en el QGIS del usuario.
"""

from __future__ import annotations

import contextlib

from typing import Optional, Sequence, Tuple

PPP = 96.0
BLANCO = (255, 255, 255)


def extension_a_escala(cx: float, cy: float, escala: float, ancho: int, alto: int):
    """El rectángulo que, dibujado en `ancho`×`alto` píxeles, queda a 1:`escala`
    (capas en metros)."""
    from qgis.core import QgsRectangle

    w = ancho / PPP * 0.0254 * escala
    h = alto / PPP * 0.0254 * escala
    return QgsRectangle(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def dibujar(capas: Sequence, centro: Tuple[float, float], escala: float,
            ancho: int = 400, alto: int = 300):
    """QImage del mapa con esas capas (la primera, encima), sobre blanco."""
    from qgis.core import QgsMapRendererParallelJob, QgsMapSettings
    from qgis.PyQt.QtCore import QSize
    from qgis.PyQt.QtGui import QColor

    ajustes = QgsMapSettings()
    ajustes.setLayers(list(capas))
    ajustes.setDestinationCrs(capas[0].crs())
    ajustes.setOutputSize(QSize(ancho, alto))
    ajustes.setOutputDpi(PPP)
    ajustes.setBackgroundColor(QColor(*BLANCO))
    ajustes.setExtent(extension_a_escala(centro[0], centro[1], escala, ancho, alto))
    # el lienzo de QGIS pone él este contexto; un trabajo suelto no, y sin él
    # @map_scale no existe y nada que dependa de la escala se puede probar
    with contextlib.suppress(Exception):
        from qgis.core import QgsExpressionContext, QgsExpressionContextUtils

        contexto = QgsExpressionContext()
        contexto.appendScope(QgsExpressionContextUtils.globalScope())
        contexto.appendScope(QgsExpressionContextUtils.mapSettingsScope(ajustes))
        ajustes.setExpressionContext(contexto)
    trabajo = QgsMapRendererParallelJob(ajustes)
    trabajo.start()
    trabajo.waitForFinished()
    return trabajo.renderedImage()


def _rgb(imagen, x: int, y: int) -> Tuple[int, int, int]:
    c = imagen.pixelColor(x, y)
    return c.red(), c.green(), c.blue()


def tinta(imagen, zona: Optional[Tuple[int, int, int, int]] = None, umbral: int = 24) -> int:
    """Píxeles que no son fondo, en la imagen o en `zona` (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = zona or (0, 0, imagen.width(), imagen.height())
    n = 0
    for y in range(max(0, y0), min(imagen.height(), y1)):
        for x in range(max(0, x0), min(imagen.width(), x1)):
            r, g, b = _rgb(imagen, x, y)
            if 255 - r > umbral or 255 - g > umbral or 255 - b > umbral:
                n += 1
    return n


def tinta_de(imagen, color: Tuple[int, int, int],
             zona: Optional[Tuple[int, int, int, int]] = None, tolerancia: int = 40) -> int:
    """Píxeles de un color (con tolerancia por canal)."""
    x0, y0, x1, y1 = zona or (0, 0, imagen.width(), imagen.height())
    n = 0
    for y in range(max(0, y0), min(imagen.height(), y1)):
        for x in range(max(0, x0), min(imagen.width(), x1)):
            r, g, b = _rgb(imagen, x, y)
            if abs(r - color[0]) <= tolerancia and abs(g - color[1]) <= tolerancia \
                    and abs(b - color[2]) <= tolerancia:
                n += 1
    return n


def oscuros(imagen, zona=None, limite: int = 90) -> int:
    """Píxeles casi negros: el relleno de una ventosa de admisión y expulsión."""
    x0, y0, x1, y1 = zona or (0, 0, imagen.width(), imagen.height())
    n = 0
    for y in range(max(0, y0), min(imagen.height(), y1)):
        for x in range(max(0, x0), min(imagen.width(), x1)):
            r, g, b = _rgb(imagen, x, y)
            if r < limite and g < limite and b < limite:
                n += 1
    return n


def caja(imagen, umbral: int = 24) -> Optional[Tuple[int, int, int, int]]:
    """(x0, y0, x1, y1) de lo dibujado, o None si la imagen está en blanco."""
    xs, ys = [], []
    for y in range(imagen.height()):
        for x in range(imagen.width()):
            r, g, b = _rgb(imagen, x, y)
            if 255 - r > umbral or 255 - g > umbral or 255 - b > umbral:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def alrededor(ancho: int, alto: int, radio: int) -> Tuple[int, int, int, int]:
    """La zona cuadrada de `radio` píxeles en torno al centro de la imagen."""
    cx, cy = ancho // 2, alto // 2
    return cx - radio, cy - radio, cx + radio, cy + radio
