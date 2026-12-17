"""Los rótulos del plano en el GeoPackage, con su estilo.

Dos tablas junto a la red: `plano_rotulos` (puntos con el texto, la clase,
el ángulo y el tamaño) y `plano_guias` (las flechas que señalan un lateral).
Están en el GeoPackage, no en memoria, para que el proyecto las guarde y se
puedan retocar a mano como cualquier capa: mover un rótulo que se monta con
otro es editar la capa y arrastrar el punto. Al volver a armar el plano se
rehacen; lo que se movió a mano se pierde, y así se avisa.

Los tamaños van en milímetros de papel: en el plano impreso cada rótulo sale
del tamaño pensado, sea cual sea la escala. Las posiciones las calculó
`core.rotulos_plano` con la escala del plano, así que en esa escala no se
montan entre sí.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import List, Optional, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsFeature,
    QgsGeometry,
    QgsPalLayerSettings,
    QgsPointXY,
    QgsProject,
    QgsProperty,
    QgsRuleBasedLabeling,
    QgsTextBackgroundSettings,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,  # noqa: F401  (se usa en QGIS 3.28 por compatibilidad)
)
from qgis.PyQt.QtGui import QColor, QFont

from ..compat import buscar_enum, crear_campo
from ..core import rotulos_plano as rp

TABLA_ROTULOS = "plano_rotulos"
TABLA_GUIAS = "plano_guias"
NOMBRE_ROTULOS = "Plano · rótulos"
NOMBRE_GUIAS = "Plano · flechas"
PROPIEDAD = "agroft_hidraulica/plano"

NEGRO = QColor(20, 20, 20)
AZUL = QColor(16, 70, 160)
ROJO = QColor(200, 30, 30)

CAMPOS_ROTULOS = (("clase", "str", 16, 0), ("texto", "str", 160, 0),
                  ("angulo", "double", 8, 2), ("tamano", "double", 6, 2),
                  ("subunidad", "str", 48, 0))
CAMPOS_GUIAS = (("clase", "str", 16, 0), ("subunidad", "str", 48, 0))


# ---------------------------------------------------------------------------
# Tablas
# ---------------------------------------------------------------------------


def _ruta_gpkg(capa) -> str:
    return (capa.source() or "").split("|")[0]


def _asegurar(ruta: str, crs, tabla: str, campos, geom: str) -> Tuple[Optional[QgsVectorLayer], str]:
    capa = QgsVectorLayer(f"{ruta}|layername={tabla}", tabla, "ogr")
    if capa.isValid():
        return capa, ""
    from qgis.core import QgsFields, QgsWkbTypes

    fs = QgsFields()
    for nombre, tipo, largo, prec in campos:
        fs.append(crear_campo(nombre, tipo, largo, prec))
    op = QgsVectorFileWriter.SaveVectorOptions()
    op.driverName = "GPKG"
    op.layerName = tabla
    op.fileEncoding = "UTF-8"
    op.actionOnExistingFile = buscar_enum(QgsVectorFileWriter, "CreateOrOverwriteLayer")
    tipo = QgsWkbTypes.parseType(geom)
    err = QgsVectorFileWriter.create(ruta, fs, tipo, crs, QgsCoordinateTransformContext(), op)
    if err.hasError():
        return None, err.errorMessage()
    del err
    capa = QgsVectorLayer(f"{ruta}|layername={tabla}", tabla, "ogr")
    return (capa, "") if capa.isValid() else (None, f"no se pudo abrir {tabla}")


def _reemplazar(capa: QgsVectorLayer, features: List[QgsFeature]) -> bool:
    prov = capa.dataProvider()
    ids = [f.id() for f in capa.getFeatures()]
    if ids:
        prov.deleteFeatures(ids)
    ok = prov.addFeatures(features)[0] if features else True
    capa.updateExtents()
    capa.triggerRepaint()
    return ok


def escribir(capa_red: QgsVectorLayer, rotulos: rp.RotulosPlano,
             proyecto=None) -> Tuple[Optional[QgsVectorLayer], Optional[QgsVectorLayer], List[str]]:
    """Guarda los rótulos y las flechas en el GeoPackage de la red y los pone en
    el proyecto (o rehace los que ya estaban)."""
    proyecto = proyecto or QgsProject.instance()
    ruta = _ruta_gpkg(capa_red)
    crs = capa_red.crs() if capa_red.crs().isValid() else QgsCoordinateReferenceSystem()
    msgs: List[str] = []
    capas = []
    for tabla, campos, geom, nombre in ((TABLA_ROTULOS, CAMPOS_ROTULOS, "Point", NOMBRE_ROTULOS),
                                        (TABLA_GUIAS, CAMPOS_GUIAS, "LineString", NOMBRE_GUIAS)):
        capa, error = _asegurar(ruta, crs, tabla, campos, geom)
        if capa is None:
            msgs.append(f"No se pudo crear la tabla {tabla} en {ruta}: {error}")
            return None, None, msgs
        capas.append((capa, nombre))

    (c_rot, n_rot), (c_gui, n_gui) = capas
    feats = []
    for r in rotulos.rotulos:
        f = QgsFeature(c_rot.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(r.x, r.y)))
        f.setAttribute("clase", r.clase)
        f.setAttribute("texto", r.texto)
        f.setAttribute("angulo", round(r.angulo, 2))
        f.setAttribute("tamano", r.tamano)
        f.setAttribute("subunidad", r.subunidad)
        feats.append(f)
    _reemplazar(c_rot, feats)
    feats = []
    for g in rotulos.guias:
        f = QgsFeature(c_gui.fields())
        f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in g.puntos]))
        f.setAttribute("clase", g.clase)
        f.setAttribute("subunidad", g.subunidad)
        feats.append(f)
    _reemplazar(c_gui, feats)

    # en el proyecto: la que ya está se refresca; si no, se añade arriba de todo
    salida = []
    raiz = proyecto.layerTreeRoot()
    for capa, nombre, tabla in ((c_gui, n_gui, TABLA_GUIAS), (c_rot, n_rot, TABLA_ROTULOS)):
        ya = _buscar(proyecto, tabla)
        if ya is None:
            capa.setName(nombre)
            capa.setCustomProperty(PROPIEDAD, tabla)
            proyecto.addMapLayer(capa, False)
            _grupo_del_plano(raiz).insertLayer(0, capa)
            ya = capa
        else:
            ya.reload()
            # de un plano armado con una versión anterior: al grupo del plano
            nodo = raiz.findLayer(ya.id())
            grupo = _grupo_del_plano(raiz)
            if nodo is not None and nodo.parent() is not grupo:
                grupo.insertChildNode(0, nodo.clone())
                (nodo.parent() or raiz).removeChildNode(nodo)
        estilo_rotulos(ya) if tabla == TABLA_ROTULOS else estilo_guias(ya)
        nodo = raiz.findLayer(ya.id())
        if nodo is not None:
            nodo.setItemVisibilityChecked(True)
        ya.triggerRepaint()
        salida.append(ya)
    c_gui, c_rot = salida
    msgs.append(f"{len(rotulos.rotulos)} rótulos y {len(rotulos.guias)} flechas en las capas "
                f"«{NOMBRE_ROTULOS}» y «{NOMBRE_GUIAS}» (tablas {TABLA_ROTULOS} y "
                f"{TABLA_GUIAS} del GeoPackage).")
    return c_rot, c_gui, msgs


GRUPO = "Plano de obra"


def _grupo_del_plano(raiz):
    """El grupo «Plano de obra», arriba de todo: ahí van los rótulos y las flechas."""
    from . import organizar

    grupo = organizar.buscar("plano", raiz) or raiz.findGroup(GRUPO)
    if grupo is None:
        grupo = organizar.asegurar("plano", raiz) or raiz.insertGroup(0, GRUPO)
    else:
        grupo = organizar.colocar(grupo, "plano", raiz)
    return grupo


def _buscar(proyecto, tabla: str):
    for capa in proyecto.mapLayers().values():
        try:
            if capa.customProperty(PROPIEDAD) == tabla:
                return capa
        except (AttributeError, RuntimeError):
            continue
    return None


def capas_del_plano(proyecto=None):
    proyecto = proyecto or QgsProject.instance()
    return _buscar(proyecto, TABLA_ROTULOS), _buscar(proyecto, TABLA_GUIAS)


# ---------------------------------------------------------------------------
# Estilo
# ---------------------------------------------------------------------------


def _mm():
    from qgis.core import Qgis
    try:
        return Qgis.RenderUnit.Millimeters
    except AttributeError:
        from qgis.core import QgsUnitTypes
        return getattr(QgsUnitTypes, "RenderMillimeters")      # QGIS 3


def _formato(color: QColor, negrita: bool = False, fondo: str = "", color_fondo: QColor = None,
             tamano: float = 2.5) -> QgsTextFormat:
    fmt = QgsTextFormat()
    fuente = QFont("Arial")
    fuente.setBold(negrita)
    fmt.setFont(fuente)
    fmt.setSize(tamano)
    fmt.setSizeUnit(_mm())
    fmt.setColor(color)
    # halo blanco fino: el texto se lee sobre las líneas de la red y la foto
    halo = QgsTextBufferSettings()
    halo.setEnabled(True)
    halo.setSize(0.5)
    halo.setSizeUnit(_mm())
    halo.setColor(QColor(255, 255, 255))
    halo.setOpacity(0.85)
    fmt.setBuffer(halo)
    if fondo:
        bg = QgsTextBackgroundSettings()
        bg.setEnabled(True)
        bg.setStrokeColor(color_fondo or color)
        bg.setStrokeWidth(0.3)
        bg.setStrokeWidthUnit(_mm())
        bg.setFillColor(QColor(255, 255, 255, 215))
        bg.setSizeUnit(_mm())
        bg.setOffsetUnit(_mm())
        forma = {"rectangulo": "ShapeRectangle", "circulo": "ShapeCircle",
                 "triangulo": "ShapeMarkerSymbol"}[fondo]
        valor = buscar_enum(QgsTextBackgroundSettings, forma)
        if fondo == "triangulo" and valor is not None:
            from qgis.core import QgsMarkerSymbol
            sim = QgsMarkerSymbol.createSimple({
                "name": "triangle", "angle": "180", "color": "255,255,255,215",
                "outline_color": f"{(color_fondo or color).red()},{(color_fondo or color).green()},"
                                 f"{(color_fondo or color).blue()},255",
                "outline_width": "0.3", "outline_width_unit": "MM",
                "size": "9.5", "size_unit": "MM"})
            bg.setMarkerSymbol(sim)
            bg.setType(valor)
            bg.setSizeType(buscar_enum(QgsTextBackgroundSettings, "SizeFixed"))
            from qgis.PyQt.QtCore import QSizeF, QPointF
            bg.setSize(QSizeF(9.5, 9.5))
            # el triángulo invertido tiene la parte ancha arriba: el texto va ahí
            bg.setOffset(QPointF(0.0, 1.1))
        elif valor is not None:
            bg.setType(valor)
            bg.setSizeType(buscar_enum(QgsTextBackgroundSettings, "SizeBuffer"))
            from qgis.PyQt.QtCore import QSizeF
            bg.setSize(QSizeF(1.4, 1.0) if fondo == "rectangulo" else QSizeF(1.6, 1.6))
        fmt.setBackground(bg)
    return fmt


ESTILOS = {
    # clase: (color, negrita, fondo)
    "tuberia": (NEGRO, False, ""),
    "valvula": (ROJO, True, ""),
    "presion": (NEGRO, True, "triangulo"),
    "turno": (AZUL, True, "rectangulo"),
    "area": (NEGRO, True, ""),
    "caudal": (AZUL, True, "circulo"),
    "laterales": (NEGRO, False, ""),
    "detalle": (NEGRO, False, ""),
}


def _ajustes(clase: str) -> QgsPalLayerSettings:
    color, negrita, fondo = ESTILOS[clase]
    s = QgsPalLayerSettings()
    s.fieldName = "texto"
    s.enabled = True
    s.setFormat(_formato(color, negrita, fondo, tamano=rp.TAMANOS.get(clase, 2.5)))
    try:
        s.placement = buscar_enum(QgsPalLayerSettings, "OverPoint")
    except Exception:  # noqa: BLE001
        silenciado()
        pass
    # los rótulos ya están puestos donde no se montan: que se muestren siempre
    try:
        from qgis.core import Qgis
        s.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.AllowOverlapAtNoCost)
        s.placementSettings().setAllowDegradedPlacement(True)
    except AttributeError:
        s.displayAll = True
    try:
        s.obstacleSettings().setIsObstacle(False)
    except AttributeError:
        pass
    multilinea = buscar_enum(QgsPalLayerSettings, "MultiCenter")
    if multilinea is not None:
        try:
            s.multilineAlign = multilinea
        except Exception:  # noqa: BLE001
            silenciado()
            pass
    # el ángulo del rótulo va en grados antihorarios; QGIS los quiere horarios
    props = s.dataDefinedProperties()
    clave = buscar_enum(QgsPalLayerSettings, "LabelRotation") or \
        buscar_enum(QgsPalLayerSettings, "Rotation")
    if clave is not None:
        props.setProperty(clave, QgsProperty.fromExpression('-"angulo"'))
    # el centro del texto justo en el punto, también girado: sin esto QGIS gira
    # el rótulo desde otra esquina y un texto largo queda corrido a lo largo
    for nombre, expr in (("PositionX", "$x"), ("PositionY", "$y"),
                         ("Hali", "'Center'"), ("Vali", "'Half'")):
        p = buscar_enum(QgsPalLayerSettings, nombre)
        if p is not None:
            props.setProperty(p, QgsProperty.fromExpression(expr))
    s.setDataDefinedProperties(props)
    return s


def estilo_rotulos(capa: QgsVectorLayer) -> None:
    """Sin símbolo para el punto: solo el texto, con su marco según la clase."""
    from qgis.core import QgsNullSymbolRenderer

    capa.setRenderer(QgsNullSymbolRenderer())
    raiz = QgsRuleBasedLabeling.Rule(None)
    for clase in ESTILOS:
        regla = QgsRuleBasedLabeling.Rule(_ajustes(clase))
        regla.setFilterExpression(f"\"clase\" = '{clase}'")
        regla.setDescription(clase)
        raiz.appendChild(regla)
    capa.setLabeling(QgsRuleBasedLabeling(raiz))
    capa.setLabelsEnabled(True)
    capa.triggerRepaint()


def estilo_guias(capa: QgsVectorLayer) -> None:
    """Línea fina con punta de flecha en el extremo que toca el lateral."""
    from qgis.core import (QgsLineSymbol, QgsMarkerLineSymbolLayer, QgsMarkerSymbol,
                           QgsSingleSymbolRenderer)

    sim = QgsLineSymbol.createSimple({"color": "20,20,20,255", "width": "0.25",
                                      "width_unit": "MM"})
    punta = QgsMarkerSymbol.createSimple({"name": "arrowhead", "color": "20,20,20,255",
                                          "outline_color": "20,20,20,255",
                                          "outline_width": "0.25", "size": "2.2",
                                          "size_unit": "MM"})
    linea = QgsMarkerLineSymbolLayer()
    try:
        from qgis.core import Qgis
        linea.setPlacements(Qgis.MarkerLinePlacement.LastVertex)
    except AttributeError:
        linea.setPlacement(buscar_enum(QgsMarkerLineSymbolLayer, "LastVertex"))
    linea.setRotateSymbols(True)
    linea.setSubSymbol(punta)
    sim.appendSymbolLayer(linea)
    capa.setRenderer(QgsSingleSymbolRenderer(sim))
    capa.triggerRepaint()
