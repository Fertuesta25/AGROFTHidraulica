"""Diagnóstico de compatibilidad. Ejecútelo en la consola de Python de QGIS:

    ruta = r"C:\\Users\\Usuario\\AppData\\Roaming\\QGIS\\QGIS4\\profiles\\QGIS 4.0\\python\\plugins\\agroft_hidraulica\\diagnostico.py"
    exec(open(ruta, encoding="utf-8").read())

Comprueba, uno por uno, todos los nombres de Qt y de QGIS que usa el plugin, e
informa cuáles no se resuelven en esta versión. Si algo falla, el listado dice
exactamente qué, sin necesidad de cargar el plugin.
"""

from __future__ import annotations


def diagnosticar() -> int:
    resultados = []
    fallos = 0

    def probar(etiqueta, funcion):
        nonlocal fallos
        try:
            valor = funcion()
            resultados.append(("OK ", etiqueta, repr(valor)[:70]))
        except Exception as exc:  # noqa: BLE001
            fallos += 1
            resultados.append(("FALLA", etiqueta, f"{type(exc).__name__}: {exc}"))

    # --- versiones --------------------------------------------------------
    import sys

    from qgis.core import Qgis

    print(f"QGIS   : {Qgis.QGIS_VERSION}")
    print(f"Python : {sys.version.split()[0]}")
    try:
        from qgis.PyQt.QtCore import PYQT_VERSION_STR, QT_VERSION_STR

        print(f"Qt     : {QT_VERSION_STR}   PyQt: {PYQT_VERSION_STR}")
    except ImportError:
        print("Qt     : no se pudo determinar")
    print()

    # --- capa de compatibilidad ------------------------------------------
    try:
        from .compat import buscar_enum, crear_campo, tipo_geometria, wkb
        from . import compat
    except ImportError:
        import importlib.util
        import os

        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compat.py")
        spec = importlib.util.spec_from_file_location("agroft_compat", ruta)
        compat = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compat)
        buscar_enum = compat.buscar_enum
        crear_campo = compat.crear_campo
        tipo_geometria = compat.tipo_geometria
        wkb = compat.wkb

    for nombre in (
        "DOCK_IZQUIERDA",
        "DOCK_DERECHA",
        "CURSOR_CRUZ",
        "LINEA_DISCONTINUA",
        "BOTON_IZQUIERDO",
        "BOTON_DERECHO",
        "TECLA_ESC",
        "TECLA_RETROCESO",
        "TECLA_SUPRIMIR",
        "TECLA_ENTER",
        "TECLA_ENTER_NUM",
    ):
        probar(f"Qt.{nombre}", lambda n=nombre: getattr(compat, n))

    probar("QAction", lambda: compat.QAction.__module__)

    # --- geometría y campos ----------------------------------------------
    probar("wkb Point", lambda: wkb("Point"))
    probar("wkb LineString", lambda: wkb("LineString"))
    probar("geometría Point", lambda: tipo_geometria("Point"))
    probar("geometría Line", lambda: tipo_geometria("Line"))
    probar("campo texto", lambda: crear_campo("prueba", "str", 20, 0).typeName())
    probar("campo real", lambda: crear_campo("prueba", "double", 12, 3).typeName())
    probar("campo entero", lambda: crear_campo("prueba", "int", 4, 0).typeName())

    # --- enumerados de QGIS ----------------------------------------------
    from qgis.core import (
        QgsGraduatedSymbolRenderer,
        QgsRaster,
        QgsSymbolLayer,
        QgsVectorFileWriter,
    )
    from qgis.gui import QgsVertexMarker

    def exigir(clase, nombre, alternativa=None):
        valor = buscar_enum(clase, nombre)
        if valor is None and alternativa is not None:
            valor = alternativa()
        if valor is None:
            raise AttributeError(f"no se encontró {nombre}")
        return valor

    probar(
        "QgsVectorFileWriter.CreateOrOverwriteFile",
        lambda: exigir(QgsVectorFileWriter, "CreateOrOverwriteFile"),
    )
    probar(
        "QgsVectorFileWriter.CreateOrOverwriteLayer",
        lambda: exigir(QgsVectorFileWriter, "CreateOrOverwriteLayer"),
    )
    probar(
        "QgsRaster.IdentifyFormatValue",
        lambda: exigir(
            QgsRaster, "IdentifyFormatValue", lambda: Qgis.RasterIdentifyFormat.Value
        ),
    )
    probar(
        "QgsGraduatedSymbolRenderer.Custom",
        lambda: exigir(QgsGraduatedSymbolRenderer, "Custom"),
    )
    probar(
        "QgsSymbolLayer.PropertyStrokeWidth",
        lambda: exigir(
            QgsSymbolLayer, "PropertyStrokeWidth", lambda: Qgis.Property.StrokeWidth
        ),
    )
    probar("QgsVertexMarker.ICON_CROSS", lambda: exigir(QgsVertexMarker, "ICON_CROSS"))

    # --- autoensamblado ----------------------------------------------------
    from qgis.core import QgsSnappingConfig

    def modo(nombre):
        valor = buscar_enum(QgsSnappingConfig, nombre)
        if valor is None:
            valor = getattr(getattr(Qgis, "SnappingMode", None), nombre, None)
        if valor is None:
            raise AttributeError(f"no se encontró SnappingMode.{nombre}")
        return valor

    def tipos():
        combinado = None
        for viejo, nuevo in (("VertexFlag", "Vertex"), ("SegmentFlag", "Segment")):
            valor = getattr(QgsSnappingConfig, viejo, None)
            if valor is None:
                valor = getattr(getattr(Qgis, "SnappingType", None), nuevo, None)
            if valor is None:
                raise AttributeError(f"no se encontró SnappingType.{nuevo}")
            combinado = valor if combinado is None else combinado | valor
        return combinado

    def unidades():
        try:
            from qgis.core import QgsTolerance

            valor = buscar_enum(QgsTolerance, "Pixels")
        except ImportError:
            valor = None
        if valor is None:
            valor = getattr(getattr(Qgis, "MapToolUnit", None), "Pixels", None)
        if valor is None:
            raise AttributeError("no se encontró la unidad Pixels")
        return valor

    probar("SnappingMode.AdvancedConfiguration", lambda: modo("AdvancedConfiguration"))
    probar("SnappingMode.AllLayers", lambda: modo("AllLayers"))
    probar("SnappingTypes vértice|segmento", tipos)
    probar("unidad Pixels", unidades)
    probar(
        "IndividualLayerSettings (6 argumentos)",
        lambda: QgsSnappingConfig.IndividualLayerSettings(
            True, tipos(), 12.0, unidades(), 0.0, 0.0
        ).enabled(),
    )

    def constructor_de_copia():
        """Debe FALLAR: PyQGIS no lo expone. Aquí se comprueba, no se usa."""
        from qgis.core import QgsProject

        try:
            QgsSnappingConfig(QgsProject.instance().snappingConfig())
        except TypeError:
            return "no existe (correcto: se piden dos copias con snappingConfig())"
        return "existe en esta versión"

    probar("QgsSnappingConfig(copia)", constructor_de_copia)

    def estado_enganche():
        import os
        import sys

        raiz = os.path.dirname(os.path.abspath(__file__))
        if raiz not in sys.path:
            sys.path.insert(0, raiz)
        from gis.enganche import Enganche

        return Enganche().estado().replace("\n", " | ")

    probar("autoensamblado del proyecto", estado_enganche)

    # --- núcleo de cálculo (no depende de QGIS) ---------------------------
    def probar_nucleo():
        import os
        import sys

        raiz = os.path.dirname(os.path.abspath(__file__))
        if raiz not in sys.path:
            sys.path.insert(0, raiz)
        from core import hidraulica as hyd
        from core.catalogo import catalogo_por_defecto

        cat = catalogo_por_defecto()
        h = hyd.hf_hazen_williams(0.050, 1000.0, 0.200, 150.0)
        return f"{len(cat.tuberias)} diámetros, hf prueba = {h:.2f} m"

    probar("núcleo de cálculo", probar_nucleo)

    # --- motor EPANET ------------------------------------------------------
    def probar_motor():
        import os
        import sys

        raiz = os.path.dirname(os.path.abspath(__file__))
        if raiz not in sys.path:
            sys.path.insert(0, raiz)
        from core.epanet import detectar_motor

        info = detectar_motor()
        return info.detalle

    probar("motor EPANET", probar_motor)

    # --- salida ------------------------------------------------------------
    ancho = max(len(e) for _, e, _ in resultados)
    for estado, etiqueta, valor in resultados:
        print(f"  {estado:5s} {etiqueta:<{ancho}}  {valor}")
    print()
    if fallos:
        print(f"*** {fallos} comprobación(es) fallaron. Envíe este listado completo. ***")
    else:
        print("Todo resuelto: el plugin debería cargar en esta versión de QGIS.")
    return fallos


diagnosticar()
