"""Poner las etiquetas del núcleo sobre una capa de QGIS.

El QUÉ se escribe lo decide `core.etiquetas`, que es puro Python y se prueba sin
abrir QGIS. Aquí está el CÓMO: el tamaño, el halo, dónde se coloca la etiqueta
respecto del elemento y el trabajo de traducir todo eso a la API de etiquetado,
que cambió de sitio entre QGIS 3 y QGIS 4.

Nada de lo que hay aquí puede tumbar el plugin: una etiqueta es un adorno, y si
una versión de QGIS no entiende una de estas llamadas, lo que toca es quedarse
sin ese refinamiento y seguir. De ahí los `try` alrededor de lo accesorio y las
comprobaciones de `None` alrededor de cada enumerado.
"""

from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtGui import QColor
from qgis.core import QgsVectorLayer

from ..compat import buscar_enum
from ..core.etiquetas import HALO_MM, TAMANO

#: Gris muy oscuro, no negro: sobre una ortofoto el negro puro se confunde con
#: las sombras y el halo blanco no llega a separarlo.
COLOR_TEXTO = "#111827"
COLOR_HALO = "#ffffff"

#: Separación entre la etiqueta y el elemento, en milímetros.
DISTANCIA_MM = 1.0


# ---------------------------------------------------------------------------
# Enumerados que se mudaron entre QGIS 3 y 4
# ---------------------------------------------------------------------------


def _unidad(nombre: str):
    """Unidad de dibujo: 'Points' o 'Millimeters'."""
    try:
        from qgis.core import QgsUnitTypes

        valor = getattr(QgsUnitTypes, f"Render{nombre}", None)
        if valor is not None:
            return valor
    except ImportError:  # pragma: no cover
        pass
    try:
        from qgis.core import Qgis

        grupo = getattr(Qgis, "RenderUnit", None)
        return getattr(grupo, nombre, None) if grupo is not None else None
    except ImportError:  # pragma: no cover
        return None


def _colocacion(nombre: str):
    """Colocación de la etiqueta: 'Line' para tramos, 'AroundPoint' para nodos."""
    try:
        from qgis.core import QgsPalLayerSettings

        valor = getattr(QgsPalLayerSettings, nombre, None)
        if valor is not None:
            return valor
    except ImportError:  # pragma: no cover
        pass
    try:
        from qgis.core import Qgis

        grupo = getattr(Qgis, "LabelPlacement", None)
        return getattr(grupo, nombre, None) if grupo is not None else None
    except ImportError:  # pragma: no cover
        return None


# ---------------------------------------------------------------------------
# Formato y ajustes
# ---------------------------------------------------------------------------


def formato_texto(tamano: float = TAMANO, halo: bool = True):
    """Letra del tamaño pedido y halo blanco: lo que hace legible el plano."""
    from qgis.core import QgsTextBufferSettings, QgsTextFormat

    formato = QgsTextFormat()
    formato.setSize(float(tamano))
    unidad = _unidad("Points")
    if unidad is not None:
        formato.setSizeUnit(unidad)
    formato.setColor(QColor(COLOR_TEXTO))

    borde = QgsTextBufferSettings()
    borde.setEnabled(bool(halo))
    borde.setSize(HALO_MM)
    milimetros = _unidad("Millimeters")
    if milimetros is not None:
        borde.setSizeUnit(milimetros)
    borde.setColor(QColor(COLOR_HALO))
    formato.setBuffer(borde)
    return formato


def ajustes(expresion: str, tamano: float = TAMANO, halo: bool = True,
            linea: bool = False):
    """Los `QgsPalLayerSettings` de una capa, ya con la expresión dentro."""
    from qgis.core import QgsPalLayerSettings

    cfg = QgsPalLayerSettings()
    cfg.fieldName = expresion
    cfg.isExpression = True
    cfg.setFormat(formato_texto(tamano, halo))

    colocacion = _colocacion("Line" if linea else "AroundPoint")
    if colocacion is not None:
        cfg.placement = colocacion
    cfg.dist = DISTANCIA_MM
    milimetros = _unidad("Millimeters")
    if milimetros is not None:
        try:
            cfg.distUnits = milimetros
        except (AttributeError, TypeError):
            pass
    if linea:
        _encima_de_la_linea(cfg)
    return cfg


def _encima_de_la_linea(cfg) -> None:
    """La etiqueta de un tramo va ENCIMA de la línea, no sobre ella.

    Sobre la línea el trazo parte los números por la mitad justo cuando la
    tubería es gruesa, que es cuando más interesa leerlos.
    """
    try:
        from qgis.core import QgsLabeling

        marcas = getattr(QgsLabeling, "LinePlacementFlag", None)
        encima = getattr(marcas, "AboveLine", None) if marcas is not None else None
        if encima is None:
            encima = getattr(QgsLabeling, "AboveLine", None)
        orientacion = (
            getattr(marcas, "MapOrientation", None) if marcas is not None else None
        )
        if orientacion is None:
            orientacion = getattr(QgsLabeling, "MapOrientation", None)
        if encima is None:
            return
        banderas = encima if orientacion is None else encima | orientacion
        ajuste_linea = getattr(cfg, "lineSettings", None)
        if ajuste_linea is not None:
            ajuste_linea().setPlacementFlags(banderas)
        else:  # pragma: no cover - QGIS anteriores a 3.16
            cfg.placementFlags = banderas
    except (ImportError, AttributeError, TypeError):
        pass


# ---------------------------------------------------------------------------
# Aplicar y quitar
# ---------------------------------------------------------------------------


def aplicar(
    capa: QgsVectorLayer,
    expresion: str,
    tamano: float = TAMANO,
    halo: bool = True,
    linea: Optional[bool] = None,
) -> bool:
    """Etiqueta la capa con la expresión dada. Sin expresión, la deja sin etiquetas.

    `linea` decide la colocación; si no se dice, se deduce de la geometría de la
    capa, que es lo que hay que hacer cuando esto se llama sobre las vistas del
    grupo de resultados una por una.
    """
    if capa is None:
        return False
    if not expresion:
        return quitar(capa)
    try:
        from qgis.core import QgsVectorLayerSimpleLabeling
    except ImportError:  # pragma: no cover
        return False
    if linea is None:
        linea = es_de_lineas(capa)
    try:
        cfg = ajustes(expresion, tamano, halo, bool(linea))
        capa.setLabeling(QgsVectorLayerSimpleLabeling(cfg))
        capa.setLabelsEnabled(True)
        capa.triggerRepaint()
    except (AttributeError, RuntimeError, TypeError):
        return False
    return True


def quitar(capa: QgsVectorLayer) -> bool:
    """Deja la capa sin etiquetas, sin tocar su simbología."""
    if capa is None:
        return False
    try:
        capa.setLabelsEnabled(False)
        capa.setLabeling(None)
        capa.triggerRepaint()
    except (AttributeError, RuntimeError, TypeError):
        return False
    return True


def es_de_lineas(capa: QgsVectorLayer) -> bool:
    """True si la capa es de líneas: decide dónde se coloca la etiqueta."""
    from ..compat import tipo_geometria

    try:
        return capa.geometryType() == tipo_geometria("Line")
    except (AttributeError, RuntimeError, TypeError):
        return False


# ---------------------------------------------------------------------------
# La flecha del sentido del flujo
# ---------------------------------------------------------------------------


def forma_de_flecha():
    """La punta de flecha del marcador, o un triángulo si no la hay."""
    try:
        from qgis.core import QgsSimpleMarkerSymbolLayerBase as Formas
    except ImportError:  # pragma: no cover
        return None
    for nombre in ("ArrowHeadFilled", "ArrowHead", "Triangle"):
        valor = buscar_enum(Formas, nombre)
        if valor is not None:
            return valor
    return None


def colocacion_de_marcador():
    """Un solo marcador, en el punto medio del tramo: es como lo dibuja EPANET."""
    try:
        from qgis.core import QgsMarkerLineSymbolLayer
    except ImportError:  # pragma: no cover
        return None
    valor = getattr(QgsMarkerLineSymbolLayer, "CentralPoint", None)
    if valor is not None:
        return valor
    try:
        from qgis.core import Qgis

        grupo = getattr(Qgis, "MarkerLinePlacement", None)
        return getattr(grupo, "CentralPoint", None) if grupo is not None else None
    except ImportError:  # pragma: no cover
        return None


def propiedad_de_angulo():
    """La propiedad «ángulo» del marcador, que es la que da la vuelta a la flecha."""
    try:
        from qgis.core import QgsSymbolLayer
    except ImportError:  # pragma: no cover
        return None
    valor = buscar_enum(QgsSymbolLayer, "PropertyAngle")
    if valor is not None:
        return valor
    try:
        from qgis.core import Qgis

        grupo = getattr(Qgis, "Property", None)
        return getattr(grupo, "Angle", None) if grupo is not None else None
    except ImportError:  # pragma: no cover
        return None
