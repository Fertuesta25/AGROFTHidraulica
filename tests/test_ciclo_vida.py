"""Prueba del ciclo de vida del plugin: cargar, descargar, recargar.

Simula `qgis.core` y `qgis.gui` sobre PyQt real, sin necesidad de QGIS, para
verificar que `unload()` deja el entorno limpio.

El error que motiva esta prueba:

    RuntimeError: wrapped C/C++ object of type QComboBox has been deleted

Aparecía al recargar el plugin. Las señales `layersAdded` / `layersRemoved` del
proyecto se conectaban a un lambda que nunca se desconectaba, así que la
instancia anterior seguía respondiendo y tocaba widgets ya destruidos.

    python3 tests/test_ciclo_vida.py
"""

from __future__ import annotations

import os
import sys
import types
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    from PyQt6 import QtCore, QtGui, QtWidgets, sip  # type: ignore

    QT = "PyQt6"
except ImportError:  # pragma: no cover
    try:
        from PyQt5 import QtCore, QtGui, QtWidgets, sip  # type: ignore

        QT = "PyQt5"
    except ImportError:  # pragma: no cover
        QT = None


def _enum(clase, *ruta):
    """Qt.X (Qt5) o Qt.Grupo.X (Qt6)."""
    obj = clase
    for nombre in ruta:
        siguiente = getattr(obj, nombre, None)
        if siguiente is None:
            continue
        obj = siguiente
    return obj


class _Auto(types.ModuleType):
    """Módulo que fabrica una clase vacía para cualquier nombre pedido."""

    def __getattr__(self, nombre):
        cls = type(nombre, (), {})
        setattr(self, nombre, cls)
        return cls


class _VistaDelPlugin:
    """El plugin repartido en `acciones/`, visto como un solo módulo.

    Desde la 0.21 las acciones viven en `agroft_hidraulica/acciones/*.py`, y
    cada archivo importa lo que usa. Una prueba que sustituye un diálogo
    («modulo.DialogoTurnos = Falso») tiene que hacerlo en el archivo donde se
    usa; esta vista lo hace en todos los que lo tengan, para que la prueba no
    dependa de en qué archivo cayó cada método.
    """

    def _modulos(self):
        import importlib
        import pkgutil

        import agroft_hidraulica.acciones as paquete
        from agroft_hidraulica import plugin

        mods = [plugin]
        for info in pkgutil.iter_modules(paquete.__path__):
            mods.append(importlib.import_module(f"agroft_hidraulica.acciones.{info.name}"))
        return mods

    def __getattr__(self, nombre):
        for m in self._modulos():
            if hasattr(m, nombre):
                return getattr(m, nombre)
        raise AttributeError(nombre)

    def __setattr__(self, nombre, valor):
        tocados = [m for m in self._modulos() if hasattr(m, nombre)]
        if not tocados:
            raise AttributeError(nombre)
        for m in tocados:
            setattr(m, nombre, valor)


def _modulo_plugin():
    return _VistaDelPlugin()


def _fuente_del_plugin() -> str:
    """plugin.py y las acciones de `acciones/`, como un solo texto.

    Las guardias de deriva buscan una línea dentro de un método; desde la 0.21
    el método puede estar en cualquiera de los archivos de `acciones/`.
    """
    import glob

    rutas = [os.path.join(RAIZ, "plugin.py")]
    rutas += sorted(glob.glob(os.path.join(RAIZ, "acciones", "*.py")))
    partes = []
    for ruta in rutas:
        with open(ruta, encoding="utf-8") as fh:
            partes.append(fh.read())
    return "\n".join(partes)


_ENTORNO = None


# la batería comprueba los textos en español, sea cual sea el idioma de la máquina
os.environ.setdefault("AGROFT_HIDRAULICA_IDIOMA", "es")


def _preparar_entorno():
    """Instala los módulos qgis.* simulados una sola vez.

    El resultado se guarda porque preparar el entorno dos veces crearía un
    `QgsProject` distinto del que el plugin ya importó: las conexiones de señal
    irían a una clase y las pruebas las contarían en otra.
    """
    global _ENTORNO
    if _ENTORNO is None:
        _ENTORNO = _construir_entorno()
    return _ENTORNO


def _construir_entorno():
    qt_mod = sys.modules[QT]

    qgis = types.ModuleType("qgis")
    qgis.__path__ = []
    qp = types.ModuleType("qgis.PyQt")
    qp.__path__ = []
    sys.modules["qgis"] = qgis
    sys.modules["qgis.PyQt"] = qp
    for m in ("QtCore", "QtGui", "QtWidgets"):
        mod = sys.modules[f"{QT}.{m}"]
        sys.modules[f"qgis.PyQt.{m}"] = mod
        setattr(qp, m, mod)
    sys.modules["qgis.PyQt.sip"] = sip
    qp.sip = sip
    qgis.PyQt = qp

    QObject = QtCore.QObject
    pyqtSignal = QtCore.pyqtSignal

    # --- qgis.core con la forma de QGIS 4 (enums dentro de Qgis) ------------
    core = _Auto("qgis.core")

    class _GeometryType:
        Point = 0
        Line = 1
        Polygon = 2

    class _RasterIdentifyFormat:
        Value = 1

    class _Property:
        StrokeWidth = 3
        Angle = 7

    class _RenderUnit:
        Points = "pt"
        Millimeters = "mm"

    class _LabelPlacement:
        Line = "linea"
        AroundPoint = "alrededor"

    class _MarkerLinePlacement:
        CentralPoint = "centro"

    class Qgis:
        QGIS_VERSION = "4.x-simulado"
        GeometryType = _GeometryType
        RasterIdentifyFormat = _RasterIdentifyFormat
        Property = _Property
        RenderUnit = _RenderUnit
        LabelPlacement = _LabelPlacement
        MarkerLinePlacement = _MarkerLinePlacement
        Point = 1
        LineString = 2
        Polygon = 3
        # las tablas del catálogo de tuberías no llevan geometría
        NoGeometry = 100

    core.Qgis = Qgis
    core.QgsWkbTypes = type("QgsWkbTypes", (), {})   # vacío: fuerza el camino de QGIS 4

    # Geometría de verdad: sin ella, cualquier prueba que toque coordenadas
    # —el enganche propio del plugin, por ejemplo— chocaría con una clase vacía.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import dobles_qgis

    dobles_qgis.poblar(core)

    class NodoCapaFalso:
        """Un nodo del árbol de capas: la capa y si está marcada."""

        def __init__(self, capa, padre=None):
            self._capa = capa
            self._visible = True
            self._padre = padre

        def parent(self):
            """`QgsLayerTreeLayer.parent()`: el grupo donde cuelga.

            Sin esto no se puede saber si una capa está dentro del grupo
            «Resultados», que es lo que distingue una vista de la capa de
            diseño."""
            return self._padre

        def layer(self):
            return self._capa

        def layerId(self):
            return getattr(self._capa, "_id", str(id(self._capa)))

        def setItemVisibilityChecked(self, valor):
            self._visible = bool(valor)

        def isVisible(self):
            return self._visible

    class GrupoFalso:
        """Un grupo del árbol de capas, con lo que el plugin le pide."""

        def __init__(self, nombre, padre=None):
            self._nombre = nombre
            self._padre = padre
            self.hijos = []
            self.expandido = False

        def name(self):
            return self._nombre

        def parent(self):
            return self._padre

        def addLayer(self, capa):
            nodo = NodoCapaFalso(capa, self)
            self.hijos.append(nodo)
            return nodo

        def insertLayer(self, indice, capa):
            """`QgsLayerTreeGroup.insertLayer`: la capa en una posición dada.

            La capa de flechas va la PRIMERA del grupo, encima de la vista que
            se esté mirando; con `addLayer` acabaría debajo de todo y no se
            vería.
            """
            nodo = NodoCapaFalso(capa, self)
            self.hijos.insert(max(0, int(indice)), nodo)
            return nodo

        def findLayer(self, cual):
            """`QgsLayerTreeRoot.findLayer`: el nodo de esa capa, o None.

            Recursivo, como el original, y acepta el id o la propia capa.
            Faltaba, y su ausencia hacía que la comprobación del grupo pasara
            de largo sin quejarse: el doble tiene que fallar donde falla QGIS,
            no callar donde QGIS responde."""
            clave = cual if isinstance(cual, str) else getattr(cual, "_id", None)
            for h in self.hijos:
                if isinstance(h, GrupoFalso):
                    encontrado = h.findLayer(cual)
                    if encontrado is not None:
                        return encontrado
                elif h.layerId() == clave or h.layer() is cual:
                    return h
            return None

        def addGroup(self, nombre):
            """Subgrupo, como `QgsLayerTreeGroup.addGroup`.

            Lo usan los resultados por turno: un subgrupo por turno.
            """
            grupo = GrupoFalso(nombre, self)
            self.hijos.append(grupo)
            return grupo

        def children(self):
            """Todos los nodos que cuelgan, capas y grupos, como el original."""
            return list(self.hijos)

        def findLayers(self):
            """Las capas, incluidas las de los subgrupos: `findLayers` es
            recursivo en QGIS, y de eso depende que quitar un grupo se lleve
            también las capas de sus subgrupos."""
            salida = []
            for h in self.hijos:
                if isinstance(h, GrupoFalso):
                    salida.extend(h.findLayers())
                else:
                    salida.append(h)
            return salida

        def removeChildNode(self, nodo):
            if nodo in self.hijos:
                self.hijos.remove(nodo)

        def setExpanded(self, valor):
            self.expandido = bool(valor)

    class RaizFalsa(GrupoFalso):
        def __init__(self):
            super().__init__("raiz")
            self.grupos = []

        def findGroup(self, nombre):
            for g in self.grupos:
                if g.name() == nombre:
                    return g
            return None

        def insertGroup(self, _indice, nombre):
            grupo = GrupoFalso(nombre, self)
            self.grupos.append(grupo)
            return grupo

        def removeChildNode(self, nodo):
            if nodo in self.grupos:
                self.grupos.remove(nodo)

        def children(self):
            return list(self.grupos) + list(self.hijos)

        def findLayer(self, cual):
            for g in self.grupos:
                encontrado = g.findLayer(cual)
                if encontrado is not None:
                    return encontrado
            return GrupoFalso.findLayer(self, cual)

    class ProyectoFalso(QObject):
        layersAdded = pyqtSignal(list)
        layersRemoved = pyqtSignal(list)
        # ciclo del proyecto: con estas se guardan los parámetros en el .qgz
        readProject = pyqtSignal(object)
        writeProject = pyqtSignal(object)
        cleared = pyqtSignal()
        _inst = None

        @classmethod
        def instance(cls):
            if cls._inst is None:
                cls._inst = cls()
            return cls._inst

        def __init__(self):
            super().__init__()
            self._capas = {}
            self._raiz = RaizFalsa()
            self.entradas = {}
            self.escrituras = 0

        def writeEntry(self, ambito, clave, valor):
            """Como QGIS: guarda y deja el proyecto con cambios."""
            self.entradas[(ambito, clave)] = valor
            self.escrituras += 1
            return True

        def readEntry(self, ambito, clave, por_omision=""):
            """PyQGIS devuelve la pareja (texto, encontrado)."""
            if (ambito, clave) in self.entradas:
                return self.entradas[(ambito, clave)], True
            return por_omision, False

        def mapLayers(self):
            return dict(self._capas)

        def layerTreeRoot(self):
            return self._raiz

        def addMapLayer(self, capa, al_arbol=True):
            identificador = f"capa_{len(self._capas)}_{id(capa)}"
            try:
                capa._id = identificador
            except AttributeError:
                pass
            self._capas[identificador] = capa
            return capa

        def removeMapLayer(self, identificador):
            self._capas.pop(identificador, None)

    core.QgsProject = ProyectoFalso
    sys.modules["qgis.core"] = core
    qgis.core = core

    # --- qgis.gui -----------------------------------------------------------
    gui = _Auto("qgis.gui")

    class _MapToolBase(QObject):
        def __init__(self, canvas=None):
            super().__init__()

        def setCursor(self, *a):
            pass

        def toMapCoordinates(self, *a):
            return None

        def activate(self):
            """`QgsMapTool` tiene activate() además de deactivate().

            Faltaba, y sin él cualquier herramienta que quisiera preparar algo al
            activarse —reclamar el foco del teclado, por ejemplo— reventaba solo
            dentro de las pruebas.
            """

        def deactivate(self):
            pass

    gui.QgsMapTool = _MapToolBase
    gui.QgsMapToolEmitPoint = _MapToolBase

    class _Capture(_MapToolBase):
        class CaptureMode:
            CapturePoint = 1
            CaptureLine = 2
            CapturePolygon = 3

    class _DigitizeFeature(_Capture):
        """Lo que usa `gui.captura_qgis`: la captura de QGIS (0.137.0)."""

        digitizingCompleted = pyqtSignal(object)

        def __init__(self, canvas=None, cad=None, modo=None):
            super().__init__(canvas)
            self.capa = None
            self.vertices = 0

        def setLayer(self, capa):
            self.capa = capa

        def size(self):
            return self.vertices

        def keyPressEvent(self, evento):
            pass

        def cadCanvasReleaseEvent(self, evento):
            self.vertices += 1

        def cadCanvasMoveEvent(self, evento):
            pass

        def captureCurve(self):
            return self.curva

        def stopCapturing(self):
            self.vertices = 0
            self.parado = True

        def toMapCoordinates(self, *a):
            return a[-1]

    gui.QgsMapToolCapture = _Capture
    gui.QgsMapToolDigitizeFeature = _DigitizeFeature

    class _RubberBand:
        def __init__(self, *a, **k):
            pass

        def __getattr__(self, _n):
            return lambda *a, **k: None

    gui.QgsRubberBand = _RubberBand

    class _VertexMarker:
        """El marcador real tiene setColor, setIconType, show, hide…"""

        ICON_CROSS = 1
        ICON_BOX = 2
        ICON_CIRCLE = 3
        ICON_TRIANGLE = 4
        ICON_INVERTED_TRIANGLE = 5
        ICON_X = 6
        ICON_RHOMBUS = 7
        ICON_DOUBLE_TRIANGLE = 8

        def __init__(self, *a, **k):
            pass

        def __getattr__(self, _n):
            return lambda *a, **k: None

    gui.QgsVertexMarker = _VertexMarker
    gui.QgsMapCanvas = type("QgsMapCanvas", (), {})
    sys.modules["qgis.gui"] = gui
    qgis.gui = gui

    # --- aplicación e iface -------------------------------------------------
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    ventana = QtWidgets.QMainWindow()

    class EscenaFalsa:
        """`QGraphicsScene` con lo que el plugin le pide: quitar elementos."""

        def __init__(self):
            self.quitados = []

        def removeItem(self, elemento):
            self.quitados.append(elemento)

        def addItem(self, elemento):
            pass

    class LienzoFalso(QtWidgets.QWidget):
        """`QgsMapCanvas` ES un QWidget, y de eso depende el cuadro flotante.

        Siendo un QObject a secas, cualquier widget que el plugin quisiera poner
        encima del lienzo fallaba al construirse —un QWidget no puede colgar de
        un QObject— y la prueba habría visto cómo el código se rinde en silencio.
        """

        mapToolSet = pyqtSignal(object, object)

        def __init__(self):
            super().__init__()
            self._tool = None
            self._escena = EscenaFalsa()

        def mapTool(self):
            return self._tool

        def setMapTool(self, t):
            anterior, self._tool = self._tool, t
            self.mapToolSet.emit(t, anterior)

        def unsetMapTool(self, t):
            anterior, self._tool = self._tool, None
            self.mapToolSet.emit(None, anterior)

        def mapSettings(self):
            return None

        def window(self):
            return ventana

        def scene(self):
            """`QgsMapCanvas.scene()` devuelve una escena, nunca None.

            Devolver None hacía reventar `limpiar()` en cuanto el trazo tenía
            marcadores, que es siempre: el doble tiene que contestar lo que
            contesta QGIS, no lo mínimo para que algo pase.
            """
            return self._escena

        def snappingUtils(self):
            return None

    class IfaceFalso:
        def __init__(self):
            self.canvas = LienzoFalso()
            self.menus = []

        def mapCanvas(self):
            return self.canvas

        def mainWindow(self):
            return ventana

        def addToolBar(self, nombre):
            barra = QtWidgets.QToolBar(nombre)
            ventana.addToolBar(barra)
            return barra

        def addDockWidget(self, area, dock):
            ventana.addDockWidget(area, dock)

        def removeDockWidget(self, dock):
            ventana.removeDockWidget(dock)

        def addPluginToMenu(self, menu, accion):
            self.menus.append((menu, accion))

        def cadDockWidget(self):
            return None

        def setActiveLayer(self, capa):
            self.capa_activa = capa

        def removePluginMenu(self, menu, accion):
            self.menus = [x for x in self.menus if x[1] is not accion]

    return app, ProyectoFalso, IfaceFalso


@unittest.skipIf(QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestCicloVida(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if RAIZ not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def _procesar_borrados(self):
        """Ejecuta los deleteLater pendientes.

        processEvents() por sí solo no despacha los DeferredDelete.
        """
        tipo = _enum(QtCore.QEvent, "Type", "DeferredDelete")
        self.app.sendPostedEvents(None, tipo)

    def _receptores(self, proyecto):
        return proyecto.receivers(proyecto.layersAdded)

    def test_unload_desconecta_las_senales_del_proyecto(self):
        proyecto = self.Proyecto.instance()
        base = self._receptores(proyecto)

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        self.assertEqual(self._receptores(proyecto), base + 1)

        plugin.unload()
        self.assertEqual(
            self._receptores(proyecto),
            base,
            "unload() dejó conexiones huérfanas a las señales del proyecto",
        )

    def test_la_senal_no_falla_con_el_plugin_descargado(self):
        """Este es el caso que producía el RuntimeError del QComboBox."""
        proyecto = self.Proyecto.instance()
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.unload()
        self._procesar_borrados()

        try:
            proyecto.layersAdded.emit([])
            proyecto.layersRemoved.emit([])
        except RuntimeError as exc:  # pragma: no cover
            self.fail(f"la señal tocó widgets destruidos: {exc}")

    def test_recarga_repetida_no_acumula_conexiones(self):
        proyecto = self.Proyecto.instance()
        base = self._receptores(proyecto)

        for _ in range(3):
            plugin = self.Plugin(self.Iface())
            plugin.initGui()
            self.assertEqual(self._receptores(proyecto), base + 1)
            proyecto.layersAdded.emit([])       # no debe fallar
            plugin.unload()
            self._procesar_borrados()

        self.assertEqual(self._receptores(proyecto), base)

    def test_unload_limpia_las_referencias(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.unload()
        self.assertIsNone(plugin.panel)
        self.assertIsNone(plugin.barra)
        self.assertIsNone(plugin.herramienta)
        self.assertEqual(plugin.acciones, [])

    def test_unload_dos_veces_no_falla(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.unload()
        plugin.unload()          # no debe lanzar

    def test_vivo_distingue_destruido_de_no_envuelto(self):
        """`vivo()` habla del lado de C++: un objeto de Python no está destruido.

        Devolvía False para cualquier objeto que no fuese de sip, y eso dejaba
        fuera capas perfectamente válidas al armar el enganche.
        """
        from agroft_hidraulica.compat import vivo

        self.assertFalse(vivo(None))
        self.assertTrue(vivo(object()), "un objeto de Python no está destruido")
        obj = QtCore.QObject()
        self.assertTrue(vivo(obj))
        obj.deleteLater()
        self._procesar_borrados()
        self.assertFalse(vivo(obj), "un objeto Qt ya destruido debe dar False")

    def test_panel_tolera_widgets_destruidos(self):
        """Aunque algo se salte la desconexión, el panel no debe reventar."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        panel = plugin.panel
        plugin.unload()
        self._procesar_borrados()

        self.assertIsNone(panel.dem_seleccionado())
        panel.recargar_dem()          # no debe lanzar
        panel.mensaje("prueba")       # no debe lanzar
        panel.recargar_sectores([])   # no debe lanzar

    def test_abrir_el_panel_es_instantaneo(self):
        """Abrir el panel no debe hacer trabajo pesado en el hilo de la interfaz."""
        import time

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        t = time.perf_counter()
        plugin.alternar_panel(True)      # aquí se comprueba el motor EPANET
        transcurrido = time.perf_counter() - t
        plugin.unload()
        self.assertLess(
            transcurrido,
            1.0,
            f"abrir el panel tardó {transcurrido:.2f} s; QGIS se vería congelado",
        )
        self.assertNotIn(
            "wntr", sys.modules, "abrir el panel importó wntr (arrastra pandas y scipy)"
        )

    # ------------------------------------------------------------------
    # panel lateral de mensajes
    # ------------------------------------------------------------------

    def _panel(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        return plugin, plugin.panel

    def test_los_mensajes_empiezan_ocultos(self):
        plugin, panel = self._panel()
        try:
            self.assertTrue(panel.caja_log.isHidden())
            self.assertIn("Mensajes", panel.btn_log.text())
        finally:
            plugin.unload()

    def test_el_boton_despliega_y_repliega(self):
        plugin, panel = self._panel()
        try:
            panel.alternar_mensajes(True)
            self.assertFalse(panel.caja_log.isHidden())
            panel.alternar_mensajes(False)
            self.assertTrue(panel.caja_log.isHidden())
            panel.alternar_mensajes()          # sin argumento: alterna
            self.assertFalse(panel.caja_log.isHidden())
        finally:
            plugin.unload()

    def test_un_error_abre_el_panel_solo(self):
        """Un error no puede quedar escondido detrás del panel plegado."""
        plugin, panel = self._panel()
        try:
            panel.alternar_mensajes(False)
            panel.mensaje("algo falló", "error")
            self.assertFalse(panel.caja_log.isHidden())
            self.assertIn("algo falló", panel.log.toPlainText())
        finally:
            plugin.unload()

    def test_los_mensajes_normales_no_abren_pero_se_cuentan(self):
        plugin, panel = self._panel()
        try:
            panel.alternar_mensajes(False)
            panel.mensaje("uno")
            panel.mensaje("dos", "ok")
            self.assertTrue(panel.caja_log.isHidden())
            self.assertIn("(2)", panel.btn_log.text())
            panel.alternar_mensajes(True)      # al abrir se ponen en cero
            self.assertNotIn("(", panel.btn_log.text())
        finally:
            plugin.unload()

    def test_limpiar_borra_y_reinicia_el_contador(self):
        plugin, panel = self._panel()
        try:
            panel.alternar_mensajes(False)
            panel.mensaje("uno")
            panel.limpiar_mensajes()
            self.assertEqual(panel.log.toPlainText(), "")
            self.assertNotIn("(", panel.btn_log.text())
        finally:
            plugin.unload()

    # ------------------------------------------------------------------
    # análisis completo a través del plugin
    # ------------------------------------------------------------------

    def _plugin_con_red(self):
        """Plugin listo para calcular, con las capas de QGIS sustituidas.

        Ejercita `correr_analisis` de principio a fin. Sin esta prueba, un fallo
        tan tonto como usar una variable de la otra rama del if solo aparece
        cuando el usuario pulsa el botón.
        """
        modulo = _modulo_plugin()
        from agroft_hidraulica.core.catalogo import (
            catalogo_emisores_por_defecto,
            catalogo_por_defecto,
        )
        from agroft_hidraulica.core.red import (
            ModoEmisor,
            Nodo,
            ParametrosProyecto,
            Red,
            TipoNodo,
            TipoTramo,
            Tramo,
        )

        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")
        tuberia = min(
            catalogo_por_defecto().por_material("PE riego"), key=lambda t: abs(t.di_mm - 17.0)
        )
        red = Red(parametros=ParametrosProyecto())
        red.add_nodo(Nodo("F1", TipoNodo.FUENTE, 0.0, 0.0, 100.0, carga_fija=125.0))
        anterior = "F1"
        for i in range(1, 21):
            nid = f"E{i}"
            red.add_nodo(Nodo(nid, TipoNodo.EMISOR, i * 2.0, 0.0, 100.0, emisor=emisor))
            red.add_tramo(Tramo(f"T{i}", TipoTramo.LATERAL, anterior, nid, 2.0, tuberia=tuberia))
            anterior = nid
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.capa_nodos = object()
        plugin.capa_tramos = object()

        originales = {
            "construir_red": modulo.constructor.construir_red,
            "volcar": modulo.res_mod.volcar_resultados,
            "presiones": modulo.res_mod.estilo_presiones,
            "velocidades": modulo.res_mod.estilo_velocidades,
            "resumen": modulo.res_mod.resumen_html,
        }
        modulo.constructor.construir_red = lambda *a, **k: (red, [])
        modulo.res_mod.volcar_resultados = lambda *a, **k: (0, 0)
        modulo.res_mod.estilo_presiones = lambda *a, **k: None
        modulo.res_mod.estilo_velocidades = lambda *a, **k: None
        modulo.res_mod.resumen_html = lambda *a, **k: "<p>ok</p>"

        def restaurar():
            modulo.constructor.construir_red = originales["construir_red"]
            modulo.res_mod.volcar_resultados = originales["volcar"]
            modulo.res_mod.estilo_presiones = originales["presiones"]
            modulo.res_mod.estilo_velocidades = originales["velocidades"]
            modulo.res_mod.resumen_html = originales["resumen"]

        return plugin, red, restaurar

    def test_analisis_con_solver_interno(self):
        plugin, _red, restaurar = self._plugin_con_red()
        try:
            plugin.correr_analisis("interno")
            self.assertIsNotNone(plugin.res_solver)
            self.assertTrue(plugin.res_solver.convergio)
            self.assertIn("Solver interno", plugin.panel.log.toPlainText())
        finally:
            restaurar()
            plugin.unload()

    def test_calcular_no_reestiliza_las_capas_de_diseno(self):
        """El mapa de diámetros tiene que sobrevivir al cálculo.

        Antes, calcular reescribía la simbología de red_nodos y red_tramos, así
        que había que elegir entre ver el diseño o ver el resultado. Ahora los
        resultados van a su propio grupo y estas capas no se tocan.
        """
        modulo = _modulo_plugin()
        plugin, _red, restaurar = self._plugin_con_red()
        recibidas = []
        modulo.res_mod.estilo_presiones = lambda capa, *a, **k: recibidas.append(capa)
        modulo.res_mod.estilo_velocidades = lambda capa, *a, **k: recibidas.append(capa)
        publicadas = []
        original = modulo.grupo_mod.publicar
        modulo.grupo_mod.publicar = lambda n, t, *a, **k: (
            publicadas.append((n, t)) or (len(modulo.grupo_mod.CAPAS), [])
        )
        try:
            plugin.correr_analisis("interno")
            self.assertNotIn(plugin.capa_nodos, recibidas)
            self.assertNotIn(plugin.capa_tramos, recibidas)
            self.assertEqual(
                publicadas, [(plugin.capa_nodos, plugin.capa_tramos)],
                "el cálculo no publicó el grupo de resultados",
            )
        finally:
            modulo.grupo_mod.publicar = original
            restaurar()
            plugin.unload()

    def test_analisis_con_epanet(self):
        from agroft_hidraulica.core import epanet as motor

        if not motor.detectar_motor().disponible:
            self.skipTest("no hay motor EPANET instalado")
        plugin, _red, restaurar = self._plugin_con_red()
        try:
            plugin.correr_analisis("epanet")
            self.assertIsNotNone(plugin.res_solver)
            texto = plugin.panel.log.toPlainText()
            self.assertIn("Simulación con", texto)
        finally:
            restaurar()
            plugin.unload()

    def test_analisis_con_epanet_en_pda(self):
        """Es la combinación que fallaba con AttributeError."""
        from agroft_hidraulica.core import epanet as motor

        if not motor.detectar_motor().disponible:
            self.skipTest("no hay motor EPANET instalado")
        plugin, red, restaurar = self._plugin_con_red()
        try:
            red.parametros.modelo_demanda = "PDA"
            plugin.correr_analisis("epanet")
            self.assertIsNotNone(plugin.res_solver)
        finally:
            restaurar()
            plugin.unload()

    def test_los_dos_motores_seguidos(self):
        """Calcular con uno y luego con el otro no debe dejar estado sucio."""
        from agroft_hidraulica.core import epanet as motor

        plugin, _red, restaurar = self._plugin_con_red()
        try:
            plugin.correr_analisis("interno")
            if motor.detectar_motor().disponible:
                plugin.correr_analisis("epanet")
            plugin.correr_analisis("interno")
            self.assertIsNotNone(plugin.res_solver)
        finally:
            restaurar()
            plugin.unload()

    # ------------------------------------------------------------------
    # sectores de riego
    # ------------------------------------------------------------------

    def test_el_combo_de_sectores_arranca_en_automatico(self):
        plugin, panel = self._panel()
        try:
            self.assertEqual(panel.sector_elegido(), "auto")
            panel.recargar_sectores([(7, "Lote A"), (3, "Lote B")])
            self.assertEqual(panel.cmb_sector.count(), 4)   # auto + ninguno + 2
            panel.cmb_sector.setCurrentIndex(panel.cmb_sector.findData(7))
            self.assertEqual(panel.sector_elegido(), 7)
        finally:
            plugin.unload()

    def test_sin_capa_de_sectores_no_se_dibuja_pero_no_revienta(self):
        plugin, panel = self._panel()
        try:
            plugin.activar_sector()
            self.assertIn("No hay capa de subunidades", panel.log.toPlainText())
            self.assertIsNone(plugin.herramienta)
        finally:
            plugin.unload()

    def test_sin_capa_de_sectores_el_dibujo_sigue_con_largo_fijo(self):
        """El modo automático no puede bloquear a quien no usa sectores."""
        plugin, panel = self._panel()
        try:
            poligono, retiro = plugin._sector_para([(0.0, 0.0), (10.0, 0.0)])
            self.assertIsNone(poligono)
            self.assertEqual(retiro, 0.0)
            self.assertEqual(panel.log.toPlainText(), "")
            cfg = plugin._con_sector(panel.config_portalateral(), [(0.0, 0.0), (10.0, 0.0)])
            self.assertIsNone(cfg.sector)
        finally:
            plugin.unload()

    # ------------------------------------------------------------------
    # autoensamblado
    # ------------------------------------------------------------------

    class _EngancheEspia:
        def __init__(self):
            self.llamadas = []
            self.restauros = 0
            self.activo = False

        def activar(self, capas, tolerancia=12.0, todas_las_capas=False, centros=False):
            self.centros = centros
            self.llamadas.append(([c for c in capas], tolerancia, todas_las_capas))
            self.activo = True
            return []

        def restaurar(self):
            self.restauros += 1
            self.activo = False

        def descripcion(self, capas, tolerancia):
            return "espía"

    def _plugin_con_capas(self):
        plugin, panel = self._panel()
        plugin.enganche = self._EngancheEspia()
        # objetos Qt reales: `vivo()` los reconoce como capas todavía existentes
        plugin.capa_nodos = QtCore.QObject()
        plugin.capa_tramos = QtCore.QObject()
        return plugin, panel

    def test_dibujar_activa_el_autoensamblado(self):
        plugin, panel = self._plugin_con_capas()
        try:
            panel.spn_tol_enganche.setValue(15.0)
            plugin.activar_lateral()
            self.assertEqual(len(plugin.enganche.llamadas), 1)
            capas, tolerancia, todas = plugin.enganche.llamadas[0]
            self.assertEqual(len(capas), 2)          # nodos y tramos; sin sectores
            self.assertEqual(tolerancia, 15.0)
            self.assertFalse(todas)
        finally:
            plugin.unload()

    def test_la_casilla_apagada_no_toca_la_configuracion(self):
        plugin, panel = self._plugin_con_capas()
        try:
            panel.chk_enganche.setChecked(False)
            plugin.activar_lateral()
            self.assertEqual(plugin.enganche.llamadas, [])
            self.assertGreaterEqual(plugin.enganche.restauros, 1)
        finally:
            plugin.unload()

    def test_cambiar_a_otra_herramienta_restaura_el_proyecto(self):
        """Si el usuario pulsa Desplazar, su autoensamblado debe volver."""
        plugin, _panel = self._plugin_con_capas()
        try:
            plugin.activar_lateral()
            self.assertEqual(plugin.enganche.restauros, 0)
            plugin.canvas.setMapTool(object())      # cualquier herramienta ajena
            self.assertEqual(plugin.enganche.restauros, 1)
        finally:
            plugin.unload()

    def test_cambiar_entre_herramientas_del_plugin_no_restaura(self):
        plugin, _panel = self._plugin_con_capas()
        try:
            plugin.activar_lateral()
            plugin.activar_portalateral()
            self.assertEqual(plugin.enganche.restauros, 0)
            self.assertEqual(len(plugin.enganche.llamadas), 2)
        finally:
            plugin.unload()

    def test_unload_devuelve_el_autoensamblado(self):
        plugin, _panel = self._plugin_con_capas()
        plugin.activar_lateral()
        espia = plugin.enganche
        plugin.unload()
        self.assertGreaterEqual(espia.restauros, 1)

    def test_cerrar_el_panel_devuelve_el_autoensamblado(self):
        plugin, _panel = self._plugin_con_capas()
        try:
            plugin.activar_lateral()
            plugin.alternar_panel(False)
            self.assertGreaterEqual(plugin.enganche.restauros, 1)
        finally:
            plugin.unload()

    # ------------------------------------------------------------------
    # bomba
    # ------------------------------------------------------------------

    def test_la_curva_de_un_punto_sale_del_panel(self):
        plugin, panel = self._panel()
        try:
            panel.spn_q_bomba.setValue(20.0)
            panel.spn_h_bomba.setValue(45.0)
            curva = panel.curva_bomba()
            self.assertAlmostEqual(curva.carga(0.020), 45.0, places=6)
            self.assertAlmostEqual(curva.carga(0.0), 1.33 * 45.0, places=6)
        finally:
            plugin.unload()

    def test_los_tres_puntos_se_leen_del_cuadro_de_texto(self):
        plugin, panel = self._panel()
        try:
            panel.cmb_modo_bomba.setCurrentIndex(panel.cmb_modo_bomba.findData("3p"))
            panel.txt_puntos_bomba.setText("0,52; 5,45; 12,20")
            curva = panel.curva_bomba()
            self.assertAlmostEqual(curva.carga(0.005), 45.0, places=6)
            self.assertIn("52", panel.lbl_curva.text())
        finally:
            plugin.unload()

    def test_una_curva_mala_se_avisa_en_el_panel(self):
        plugin, panel = self._panel()
        try:
            panel.cmb_modo_bomba.setCurrentIndex(panel.cmb_modo_bomba.findData("3p"))
            panel.txt_puntos_bomba.setText("0,20; 5,45")
            self.assertIn("decreciente", panel.lbl_curva.text())
        finally:
            plugin.unload()

    def test_no_se_activa_la_herramienta_con_una_curva_mala(self):
        plugin, panel = self._panel()
        plugin.capa_nodos = QtCore.QObject()
        plugin.capa_tramos = QtCore.QObject()
        try:
            panel.cmb_modo_bomba.setCurrentIndex(panel.cmb_modo_bomba.findData("3p"))
            panel.txt_puntos_bomba.setText("0,20; 5,45")
            plugin.activar_bomba()
            self.assertIsNone(plugin.herramienta)
            self.assertIn("decreciente", panel.log.toPlainText())
        finally:
            plugin.unload()

    def test_config_bomba_lleva_velocidad_y_eficiencia(self):
        plugin, panel = self._panel()
        try:
            panel.spn_vel_bomba.setValue(0.85)
            panel.spn_efic_bomba.setValue(0.72)
            panel.spn_prof_nivel.setValue(15.0)
            cfg = panel.config_bomba()
            self.assertAlmostEqual(cfg.velocidad, 0.85)
            self.assertAlmostEqual(cfg.eficiencia, 0.72)
            self.assertAlmostEqual(cfg.profundidad_nivel, 15.0)
        finally:
            plugin.unload()

    # ------------------------------------------------------------------
    # edición de la red
    # ------------------------------------------------------------------

    def test_ajustar_longitud_sin_seleccion_avisa(self):
        plugin, panel = self._panel()
        try:
            plugin.ajustar_longitud()
            texto = panel.log.toPlainText()
            self.assertTrue("Seleccione" in texto or "capas de la red" in texto)
            self.assertIsNone(plugin.red)
        finally:
            plugin.unload()

    def test_configurar_formularios_sin_capas_avisa(self):
        plugin, panel = self._panel()
        try:
            plugin.configurar_formularios()
            self.assertIn("capas de la red", panel.log.toPlainText())
        finally:
            plugin.unload()

    def test_los_materiales_salen_del_catalogo(self):
        plugin, _panel = self._panel()
        try:
            materiales = plugin._materiales()
            self.assertIn("PVC", materiales)
            self.assertIn("PE 80", materiales)
            self.assertIn("PE 100", materiales)
            self.assertIn("PE riego", materiales)
            self.assertEqual(len(materiales), len(set(materiales)), "hay repetidos")
        finally:
            plugin.unload()

    def test_el_catalogo_llega_al_formulario_de_atributos(self):
        """El eslabón entre el panel y el formulario nativo de QGIS.

        Sin él, el formulario se configura sin catálogo: los tres campos salen
        como texto libre y el diámetro interior deja de rellenarse solo. Ninguna
        prueba de `formularios` se entera, porque allí el catálogo llega como
        argumento.
        """
        modulo = _modulo_plugin()

        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa

        recibido = {}
        original_aseg = modulo.capas_mod.asegurar_catalogo

        def espia_catalogo(referencia, catalogo, rehacer=False):
            recibido["rehecho"] = rehacer
            return original_aseg(referencia, catalogo, rehacer)

        original = modulo.form_mod.configurar_todas

        def espia(nodos, tramos, sectores=None, catalogo=None, capas_catalogo=None):
            recibido["catalogo"] = catalogo
            recibido["capas"] = capas_catalogo
            return original(nodos, tramos, sectores, catalogo, capas_catalogo)

        plugin, _panel = self._panel()
        plugin.capa_nodos = Capa(CAMPOS_NODOS, "red_nodos")
        plugin.capa_tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
        modulo.form_mod.configurar_todas = espia
        modulo.capas_mod.asegurar_catalogo = espia_catalogo
        try:
            plugin.configurar_formularios()
        finally:
            modulo.form_mod.configurar_todas = original
            modulo.capas_mod.asegurar_catalogo = original_aseg
            plugin.unload()

        self.assertTrue(
            recibido.get("rehecho"),
            "el catálogo no se rehizo: un proyecto con las tablas de una versión "
            "anterior se quedaría con ellas",
        )
        catalogo = recibido.get("catalogo")
        self.assertIsNotNone(catalogo, "el formulario se configuró sin catálogo")
        self.assertGreater(len(catalogo.tuberias), 100)
        self.assertIn("PE 100", catalogo.materiales())
        # y las tablas, que son las que hacen encadenados los desplegables
        self.assertEqual(
            sorted(recibido.get("capas") or {}),
            ["cat_clases", "cat_materiales", "cat_tuberias"],
        )

    def test_el_panel_encadena_material_presion_y_diametro(self):
        """Cambiar de material rehace las presiones, y esas rehacen los diámetros."""
        plugin, panel = self._panel()
        try:
            i = panel.cmb_mat_lateral.findText("PE 100")
            self.assertGreaterEqual(i, 0, "el material no salió del catálogo")
            panel.cmb_mat_lateral.setCurrentIndex(i)

            presiones = [
                panel.cmb_pn_lateral.itemData(k)
                for k in range(panel.cmb_pn_lateral.count())
            ]
            self.assertIn(20.0, presiones, "PE 100 llega a PN 20")
            self.assertNotIn(3.2, presiones, "PE 100 no tiene PN 3.2")
            self.assertIn(None, presiones, "falta «Todas las clases»")

            # el diámetro elegido tiene que ser de esa clase, no de otra
            for k in range(1, panel.cmb_diam_lateral.count()):
                tub = panel.cmb_diam_lateral.itemData(k)
                self.assertEqual(tub.material, "PE 100")
                self.assertAlmostEqual(tub.pn_bar, panel.cmb_pn_lateral.currentData())
        finally:
            plugin.unload()

    def test_la_presion_elegida_llega_a_la_configuracion_de_dibujo(self):
        """Si no llegara, el desplegable filtraría y el automático no."""
        plugin, panel = self._panel()
        try:
            panel.cmb_mat_tuberia.setCurrentIndex(panel.cmb_mat_tuberia.findText("PVC"))
            i = panel.cmb_pn_tuberia.findData(15.0)
            self.assertGreaterEqual(i, 0)
            panel.cmb_pn_tuberia.setCurrentIndex(i)
            cfg = panel.config_tuberia()
            self.assertEqual(cfg.material, "PVC")
            self.assertAlmostEqual(cfg.pn_bar, 15.0)
        finally:
            plugin.unload()

    def test_todas_las_clases_deja_pasar_el_catalogo_entero(self):
        plugin, panel = self._panel()
        try:
            panel.cmb_mat_porta.setCurrentIndex(panel.cmb_mat_porta.findText("PVC"))
            panel.cmb_pn_porta.setCurrentIndex(panel.cmb_pn_porta.findData(None))
            self.assertIsNone(panel.config_portalateral().pn_bar)
        finally:
            plugin.unload()

    def test_dialogo_de_emisores_devuelve_lo_elegido(self):
        from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto
        from agroft_hidraulica.gui.dialogos import DialogoEmisores

        plugin, panel = self._panel()
        try:
            emisores = catalogo_emisores_por_defecto().emisores
            d = DialogoEmisores(panel, emisores, [(7, "Lote A")], lambda _a: 12)
            self.assertIn("12", d.lbl_cuenta.text())
            self.assertEqual(d.ambito(), 7)
            self.assertIsNotNone(d.emisor())
            self.assertIsNone(d.caudal())
            d.rb_caudal.setChecked(True)
            self.assertIsNone(d.emisor())
            self.assertIsNotNone(d.caudal())
            d.deleteLater()
        finally:
            plugin.unload()

    def test_configurar_emisores_por_tipo_de_riego(self):
        """Tipo de riego que filtra el catálogo, varias subunidades, las
        seleccionadas en el mapa, la selección y todo el proyecto."""
        from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto
        from agroft_hidraulica.gui.dialogos import DialogoEmisores

        plugin, panel = self._panel()
        try:
            emisores = catalogo_emisores_por_defecto().emisores
            vistos = []

            def contar(ambito):
                vistos.append(ambito)
                return 10

            d = DialogoEmisores(panel, emisores, [(1, "S01"), (2, "S02"), (3, "S03")],
                                contar, seleccionadas=[2, 3],
                                tipos=lambda _a: {"gotero": 10})
            # parte del tipo que ya hay y marca las seleccionadas en el mapa
            self.assertEqual(d.cmb_tipo.currentData(), "gotero")
            self.assertEqual(d.ambito(), (2, 3))
            self.assertTrue(all(d.cmb_emisor.itemData(i).tipo == "gotero"
                                for i in range(d.cmb_emisor.count())))
            # aspersión: solo aspersores, y avisa que cambia el tipo de riego
            d.cmb_tipo.setCurrentIndex(d.cmb_tipo.findData("aspersor"))
            self.assertGreater(d.cmb_emisor.count(), 0)
            self.assertTrue(all(d.cmb_emisor.itemData(i).tipo == "aspersor"
                                for i in range(d.cmb_emisor.count())))
            self.assertEqual(d.emisor().tipo, "aspersor")
            self.assertIn("Cambia el tipo de riego", d.lbl_cuenta.text())
            self.assertIn("L/h", d.lbl_ficha.text())
            # todas, ninguna, una
            d._marcar(True)
            self.assertEqual(d.ambito(), (1, 2, 3))
            d._marcar(False)
            self.assertEqual(d.ambito(), ())
            from agroft_hidraulica.gui import dialogos as dialogos_mod
            d.lst_subunidades.item(0).setCheckState(dialogos_mod._MARCADO)
            self.assertEqual(d.ambito(), 1)
            d.rb_seleccion.setChecked(True)
            self.assertEqual(d.ambito(), DialogoEmisores.SELECCION)
            d.rb_todo.setChecked(True)
            self.assertEqual(d.ambito(), DialogoEmisores.TODA_LA_RED)
            self.assertIn(DialogoEmisores.TODA_LA_RED, vistos)
            d.deleteLater()
            # sin capa de subunidades: todo el proyecto
            sin = DialogoEmisores(panel, emisores, [], lambda _a: 3)
            self.assertEqual(sin.ambito(), DialogoEmisores.TODA_LA_RED)
            sin.deleteLater()
            # el botón del panel lleva al diálogo
            self.assertTrue(hasattr(panel, "btn_configurar_emisores"))
        finally:
            plugin.unload()

    def test_dialogo_de_longitud_solo_ofrece_rehacer_en_un_lateral(self):
        from agroft_hidraulica.gui.dialogos import DialogoLongitud

        plugin, panel = self._panel()
        try:
            d = DialogoLongitud(panel, 42.5, 3, es_lateral=True, hoja=True)
            self.assertAlmostEqual(d.longitud(), 42.5, places=2)
            self.assertTrue(d.rehacer())
            d.deleteLater()

            otro = DialogoLongitud(panel, 10.0, 1, es_lateral=False, hoja=True)
            self.assertFalse(otro.rehacer())
            otro.deleteLater()

            colgado = DialogoLongitud(panel, 10.0, 1, es_lateral=True, hoja=False)
            self.assertFalse(colgado.rehacer())
            colgado.deleteLater()
        finally:
            plugin.unload()

    def test_calcular_avisa_de_un_gradiente_desbocado(self):
        """El aviso tiene que llegar al panel, no quedarse en el módulo."""
        from agroft_hidraulica.core.red import TipoTramo

        plugin, panel = self._panel()
        vistos = []
        original = panel.mensaje
        panel.mensaje = lambda t, n="info": (vistos.append(t), original(t, n))
        try:
            red = self._red_de_un_tramo(TipoTramo.MATRIZ, 100.0)
            plugin._avisar_gradiente(red)
        finally:
            plugin.unload()
        texto = " ".join(vistos)
        self.assertIn("gradiente", texto.lower())
        self.assertIn("C1", texto)

    def test_calcular_no_avisa_cuando_el_gradiente_es_normal(self):
        from agroft_hidraulica.core.red import TipoTramo

        plugin, panel = self._panel()
        vistos = []
        original = panel.mensaje
        panel.mensaje = lambda t, n="info": (vistos.append(t), original(t, n))
        try:
            plugin._avisar_gradiente(self._red_de_un_tramo(TipoTramo.MATRIZ, 12.0))
        finally:
            plugin.unload()
        self.assertEqual(vistos, [])

    def _red_de_un_tramo(self, tipo, j):
        from agroft_hidraulica.core.red import Nodo, Red, TipoNodo, Tramo

        red = Red()
        red.add_nodo(Nodo("F1", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=130))
        red.add_nodo(Nodo("N1", TipoNodo.UNION, 72, 0, 100))
        t = Tramo("C1", tipo, "F1", "N1", 72.0)
        t.grad_hidraulico, t.velocidad = j, 1.24
        red.add_tramo(t)
        return red

    def test_verificar_trae_los_resultados_del_ultimo_calculo(self):
        """Sin ellos «Verificar red» nunca podría revisar el gradiente.

        Pero solo los de los tramos que siguen siendo el mismo: si el usuario
        cambió el diámetro y no ha recalculado, revisar ese tramo con los
        números de antes sería dar un veredicto sobre un diseño que ya no existe.
        """
        from agroft_hidraulica.core.catalogo import catalogo_por_defecto
        from agroft_hidraulica.core.red import TipoTramo

        tubos = sorted(catalogo_por_defecto().por_material("PE riego"), key=lambda t: t.di_mm)
        plugin, _panel = self._panel()
        try:
            plugin.red = self._red_de_un_tramo(TipoTramo.MATRIZ, 100.0)
            plugin.red.tramos["C1"].tuberia = tubos[0]

            igual = self._red_de_un_tramo(TipoTramo.MATRIZ, None)
            igual.tramos["C1"].tuberia = tubos[0]
            self.assertEqual(plugin._traer_resultados(igual), 1)
            self.assertAlmostEqual(igual.tramos["C1"].grad_hidraulico, 100.0)

            cambiada = self._red_de_un_tramo(TipoTramo.MATRIZ, None)
            cambiada.tramos["C1"].tuberia = tubos[-1]
            self.assertEqual(plugin._traer_resultados(cambiada), 0)
            self.assertIsNone(cambiada.tramos["C1"].grad_hidraulico)
        finally:
            plugin.unload()

    def test_sin_calculo_previo_no_se_trae_nada(self):
        from agroft_hidraulica.core.red import TipoTramo

        plugin, _panel = self._panel()
        try:
            plugin.red = None
            self.assertEqual(
                plugin._traer_resultados(self._red_de_un_tramo(TipoTramo.MATRIZ, None)), 0
            )
        finally:
            plugin.unload()

    def test_el_anclaje_elegido_en_el_dialogo_llega_a_la_geometria(self):
        """El eslabón entre la ventana y la operación.

        Sin esta prueba, olvidar `anclaje=dialogo.anclaje()` en la llamada deja
        una ventana con tres opciones que siempre hacen lo mismo, y ninguna
        prueba de `edicion` se entera: allí el anclaje llega como argumento.
        """
        modulo = _modulo_plugin()
        from agroft_hidraulica.gis.edicion import Anclaje

        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY

        def escena():
            """F1(0) --T1-- E1(5) --T2-- E2(10), con T2 seleccionado."""
            nodos = Capa(CAMPOS_NODOS, "red_nodos")
            tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
            for nid, x, tipo in (("F1", 0.0, "reservorio"), ("E1", 5.0, "union"),
                                 ("E2", 10.0, "union")):
                f = Feature(nodos.fields())
                f.setGeometry(Geometria.fromPointXY(PuntoXY(x, 0.0)))
                f["id"], f["tipo"], f["cota"] = nid, tipo, 100.0
                if tipo == "reservorio":
                    f["carga_fija"] = 130.0
                nodos.dataProvider().addFeatures([f])
            for tid, a, b, x0, x1 in (("T1", "F1", "E1", 0.0, 5.0),
                                      ("T2", "E1", "E2", 5.0, 10.0)):
                f = Feature(tramos.fields())
                f.setGeometry(
                    Geometria.fromPolylineXY([PuntoXY(x0, 0.0), PuntoXY(x1, 0.0)])
                )
                f["id"], f["tipo"] = tid, "lateral"
                f["nodo_ini"], f["nodo_fin"] = a, b
                f["longitud"], f["di_mm"], f["c_hw"], f["abierto"] = 5.0, 21.0, 150.0, 1
                tramos.dataProvider().addFeatures([f])
                if tid == "T2":
                    tramos.seleccion = [f.id()]
            return nodos, tramos

        def posicion(capa, nid):
            for f in capa.getFeatures():
                if f["id"] == nid:
                    return f.geometry().asPoint().x()
            return None

        class DialogoFalso:
            """Como el de verdad, pero devolviendo el anclaje que toca probar."""

            modo = Anclaje.ARRIBA

            def __init__(self, *_a, **_k):
                pass

            def exec(self):
                return 1

            def longitud(self):
                return 8.0

            def anclaje(self):
                return DialogoFalso.modo

            def rehacer(self):
                return False

        original = modulo.DialogoLongitud
        modulo.DialogoLongitud = DialogoFalso
        try:
            # anclando arriba: F1 y E1 se quedan, E2 avanza
            plugin, _panel = self._panel()
            plugin.capa_nodos, plugin.capa_tramos = escena()
            DialogoFalso.modo = Anclaje.ARRIBA
            try:
                plugin.ajustar_longitud()
                self.assertAlmostEqual(posicion(plugin.capa_nodos, "E1"), 5.0, places=6)
                self.assertAlmostEqual(posicion(plugin.capa_nodos, "E2"), 13.0, places=6)
            finally:
                plugin.unload()

            # anclando abajo y absorbiendo: E2 se queda, E1 retrocede, F1 no se mueve
            plugin, _panel = self._panel()
            plugin.capa_nodos, plugin.capa_tramos = escena()
            DialogoFalso.modo = Anclaje.ABAJO_ABSORBE
            try:
                plugin.ajustar_longitud()
                self.assertAlmostEqual(posicion(plugin.capa_nodos, "E2"), 10.0, places=6)
                self.assertAlmostEqual(posicion(plugin.capa_nodos, "E1"), 2.0, places=6)
                self.assertAlmostEqual(posicion(plugin.capa_nodos, "F1"), 0.0, places=6)
            finally:
                plugin.unload()
        finally:
            modulo.DialogoLongitud = original

    def test_el_dialogo_de_longitud_ofrece_los_tres_anclajes(self):
        """Y el que absorbe se apaga cuando por encima solo está la fuente."""
        from agroft_hidraulica.gis.edicion import Anclaje
        from agroft_hidraulica.gui.dialogos import DialogoLongitud

        plugin, panel = self._panel()
        try:
            d = DialogoLongitud(panel, 20.0, 1, es_lateral=True, hoja=True)
            self.assertEqual(
                [r.modo for r in d._anclas],
                [Anclaje.ARRIBA, Anclaje.ABAJO_BLOQUE, Anclaje.ABAJO_ABSORBE],
            )
            self.assertEqual(d.anclaje(), Anclaje.ARRIBA, "el que manda no es el de siempre")
            d._anclas[1].setChecked(True)
            self.assertEqual(d.anclaje(), Anclaje.ABAJO_BLOQUE)
            d.deleteLater()

            sin_arriba = DialogoLongitud(
                panel, 20.0, 1, es_lateral=True, hoja=True, hay_tramo_arriba=False
            )
            self.assertFalse(sin_arriba._anclas[2].isEnabled())
            self.assertTrue(sin_arriba._anclas[1].isEnabled())
            self.assertEqual(sin_arriba.anclaje(), Anclaje.ARRIBA)
            sin_arriba.deleteLater()
        finally:
            plugin.unload()

    def _capas_falsas(self):
        """Capas con geometría de verdad, para el enganche propio del plugin."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY

        nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
        f = Feature(nodos.fields())
        f.setGeometry(Geometria.fromPointXY(PuntoXY(10.0, 20.0)))
        f["id"] = "N1"
        nodos.dataProvider().addFeatures([f])
        return nodos, tramos

    def test_todas_las_herramientas_reciben_el_enganche_del_plugin(self):
        """El enganche propio no puede depender de qué herramienta se use."""
        nodos, tramos = self._capas_falsas()
        activadores = (
            "activar_lateral",
            "activar_portalateral",
            "activar_tuberia",
            "activar_emisor",
            "activar_fuente",
        )
        for nombre in activadores:
            with self.subTest(herramienta=nombre):
                plugin, panel = self._panel()
                plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
                try:
                    getattr(plugin, nombre)()
                    self.assertIsNotNone(plugin.herramienta, "no se activó la herramienta")
                    self.assertIs(
                        plugin.herramienta.enganche_local, plugin.enganche_local
                    )
                    self.assertFalse(
                        plugin.enganche_local.vacio, "el índice quedó vacío"
                    )
                finally:
                    plugin.unload()

    def test_la_bomba_tambien_recibe_el_enganche(self):
        nodos, tramos = self._capas_falsas()
        plugin, panel = self._panel()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        try:
            plugin.activar_bomba()
            self.assertIsNotNone(plugin.herramienta)
            self.assertIs(plugin.herramienta.enganche_local, plugin.enganche_local)
        finally:
            plugin.unload()

    def test_el_enganche_se_relee_despues_de_dibujar(self):
        """Un lateral debe poder engancharse al nodo que acaba de crear el otro."""
        nodos, tramos = self._capas_falsas()
        plugin, panel = self._panel()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        try:
            plugin.activar_emisor()
            antes = len(plugin.enganche_local.puntos)
            from dobles_qgis import Feature, Geometria, PuntoXY

            f = Feature(nodos.fields())
            f.setGeometry(Geometria.fromPointXY(PuntoXY(80.0, 80.0)))
            f["id"] = "N2"
            nodos.dataProvider().addFeatures([f])
            plugin._refrescar_enganche_local()
            self.assertEqual(len(plugin.enganche_local.puntos), antes + 1)
        finally:
            plugin.unload()

    def test_el_clic_de_la_herramienta_se_engancha_al_nodo(self):
        """De punta a punta: mover el ratón cerca de un nodo devuelve el nodo."""
        from dobles_qgis import PuntoXY

        class Evento:
            def pos(self):
                return None

        nodos, tramos = self._capas_falsas()          # un nodo en (10, 20)
        plugin, _panel = self._panel()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        try:
            plugin.panel.chk_digitalizacion_qgis.setChecked(False)   # el enganche propio
            plugin.activar_lateral()
            h = plugin.herramienta
            h.canvas.mapUnitsPerPixel = lambda: 0.1   # 12 px -> 1.2 m
            h.toMapCoordinates = lambda _pos: PuntoXY(10.4, 20.3)
            p = h.punto_enganchado(Evento())
            self.assertAlmostEqual(p.x(), 10.0, places=6)
            self.assertAlmostEqual(p.y(), 20.0, places=6)

            h.toMapCoordinates = lambda _pos: PuntoXY(60.0, 60.0)
            lejos = h.punto_enganchado(Evento())
            self.assertAlmostEqual(lejos.x(), 60.0, places=6)
        finally:
            plugin.unload()

    def test_las_herramientas_no_llaman_al_enganche_de_qgis(self):
        """`snapToMap` cerraba QGIS 4.0 en seco, y eso no se puede atrapar.

        La traza era QgsSnappingUtils::prepareIndex → QgsPointLocator →
        QgsCoordinateTransform → QgsCoordinateReferenceSystem::operator==. Un
        cierre del lado de C++ no lanza excepción: la única defensa es no
        llamar, así que la constante tiene que seguir apagada.
        """
        from agroft_hidraulica.gui import herramientas as h

        self.assertFalse(h.USAR_ENGANCHE_DEL_PROYECTO)

        llamadas = []

        class LienzoEspia:
            def snappingUtils(self):
                llamadas.append(1)
                return None

        self.assertIsNone(h.buscar_enganche(LienzoEspia(), object()))
        self.assertEqual(llamadas, [], "se consultó el enganche de QGIS")

    def test_el_enganche_propio_manda_sobre_el_de_qgis(self):
        """El que conoce los nodos de la red es el que conecta la red."""
        from agroft_hidraulica.gis.enganche import Coincidencia
        from agroft_hidraulica.gui import herramientas as h
        from qgis.core import QgsPointXY

        class EngancheDePrueba:
            """Encuentra siempre el mismo nodo, como si la red estuviera ahí."""

            vacio = False

            def enganchar(self, x, y, tolerancia):
                return Coincidencia(500.0, 500.0, "red_nodos", True)

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            herramienta = h.HerramientaPunto(plugin.canvas, "prueba")
            herramienta.enganche_local = EngancheDePrueba()
            herramienta.toMapCoordinates = lambda _pos: QgsPointXY(501.0, 501.0)

            original = h.USAR_ENGANCHE_DEL_PROYECTO
            h.USAR_ENGANCHE_DEL_PROYECTO = True
            try:
                class Evento:
                    def pos(self):
                        return None

                p = herramienta.punto_enganchado(Evento())
                self.assertAlmostEqual(p.x(), 500.0, places=6)
            finally:
                h.USAR_ENGANCHE_DEL_PROYECTO = original
        finally:
            plugin.unload()

    def _escena_para_partir(self):
        """Portalateral de 0 a 100 cruzado por un lateral en x = 30."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY

        nodos = Capa(CAMPOS_NODOS, "red_nodos")
        tramos = Capa(CAMPOS_TRAMOS, "red_tramos")

        def punto(nid, x, y):
            f = Feature(nodos.fields())
            f.setGeometry(Geometria.fromPointXY(PuntoXY(x, y)))
            f["id"], f["tipo"], f["cota"] = nid, "union", 100.0
            nodos.dataProvider().addFeatures([f])

        def linea(tid, a, b, pts):
            f = Feature(tramos.fields())
            f.setGeometry(Geometria.fromPolylineXY([PuntoXY(*p) for p in pts]))
            f["id"], f["tipo"] = tid, "portalateral"
            f["nodo_ini"], f["nodo_fin"] = a, b
            f["di_mm"], f["c_hw"], f["abierto"] = 21.0, 150.0, 1
            tramos.dataProvider().addFeatures([f])

        punto("P0", 0.0, 0.0)
        punto("P1", 100.0, 0.0)
        punto("A", 30.0, -25.0)
        punto("B", 30.0, 25.0)
        linea("M1", "P0", "P1", [(0.0, 0.0), (100.0, 0.0)])
        linea("L9", "A", "B", [(30.0, -25.0), (30.0, 25.0)])
        return nodos, tramos

    def test_partir_lleva_su_propio_enganche(self):
        """El enganche general no vale aquí: llevaría el corte a un extremo."""
        plugin, _panel = self._panel()
        nodos, tramos = self._escena_para_partir()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        try:
            plugin.activar_partir()
            herramienta = plugin.herramienta
            self.assertFalse(herramienta.engancha, "usó el enganche general")
            self.assertIsNotNone(
                herramienta.enganche_propio, "partir se quedó sin enganche"
            )
        finally:
            plugin.unload()

    def test_la_vista_previa_de_partir_ve_el_mismo_punto_que_el_clic(self):
        """Si no, la cruz se pinta en un sitio y el nodo aparece en otro."""
        from qgis.core import QgsPointXY

        plugin, _panel = self._panel()
        nodos, tramos = self._escena_para_partir()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        try:
            plugin.activar_partir()
            h = plugin.herramienta
            h.canvas.mapUnitsPerPixel = lambda: 0.5      # 12 px -> 6 m
            h.toMapCoordinates = lambda _pos: QgsPointXY(28.0, 1.5)

            class Evento:
                def pos(self):
                    return None

            p = h.punto_del_evento(Evento())
            self.assertAlmostEqual(p.x(), 30.0, places=6)
            self.assertAlmostEqual(p.y(), 0.0, places=6)
        finally:
            plugin.unload()

    def test_partir_cerca_de_un_cruce_corta_en_el_cruce_y_lo_dice(self):
        plugin, panel = self._panel()
        nodos, tramos = self._escena_para_partir()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        plugin.canvas.mapUnitsPerPixel = lambda: 0.5     # tolerancia de 6 m
        vistos = []
        original = panel.mensajes
        panel.mensajes = lambda ms, nivel="info": (vistos.extend(ms), original(ms, nivel))
        try:
            plugin._al_señalar_partir(28.0, 1.5)
            nuevos = [
                f for f in nodos.getFeatures()
                if str(f["id"]) not in ("P0", "P1", "A", "B")
            ]
            self.assertEqual(len(nuevos), 1, "no se creó el nodo de la derivación")
            p = nuevos[0].geometry().asPoint()
            self.assertAlmostEqual(p.x(), 30.0, places=6)
            self.assertAlmostEqual(p.y(), 0.0, places=6)
            self.assertTrue(
                any("L9" in m for m in vistos),
                f"no dijo con qué se enganchó: {vistos}",
            )
        finally:
            plugin.unload()

    def test_partir_se_deshace_con_un_solo_ctrl_z(self):
        """Partir toca las dos capas; Ctrl+Z en la de tramos devuelve también
        el nodo, y en la pila queda un paso con el nombre de la acción."""
        plugin, _panel = self._panel()
        nodos, tramos = self._escena_para_partir()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        plugin.canvas.mapUnitsPerPixel = lambda: 0.5
        antes_n = sorted(str(f["id"]) for f in nodos.getFeatures())
        antes_t = sorted(str(f["id"]) for f in tramos.getFeatures())
        try:
            plugin._al_señalar_partir(28.0, 1.5)
            self.assertEqual(tramos.pila.count(), 1)
            self.assertEqual(tramos.pila.text(0), "Partir el tramo")
            self.assertNotEqual(sorted(str(f["id"]) for f in nodos.getFeatures()), antes_n)
            tramos.pila.undo()
            self.assertEqual(sorted(str(f["id"]) for f in nodos.getFeatures()), antes_n)
            self.assertEqual(sorted(str(f["id"]) for f in tramos.getFeatures()), antes_t)
        finally:
            plugin.unload()

    def test_calcular_guarda_antes_las_ediciones_pendientes(self):
        plugin, _panel = self._panel()
        nodos, tramos = self._escena_para_partir()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        plugin.canvas.mapUnitsPerPixel = lambda: 0.5
        try:
            plugin._al_señalar_partir(28.0, 1.5)
            self.assertTrue(nodos.isEditable())
            plugin.correr_analisis("interno")
            self.assertFalse(nodos.isEditable())
            self.assertFalse(tramos.isEditable())
            self.assertIn("Se guardaron las ediciones pendientes",
                          plugin.panel.log.toPlainText())
        finally:
            plugin.unload()

    def test_la_casilla_del_enganche_de_qgis_nace_apagada_y_manda(self):
        """La salida de emergencia existe, pero cerrada.

        Quien de verdad la necesite puede marcarla; lo que no puede pasar es
        que el plugin la traiga marcada de fábrica y cierre QGIS al primer
        movimiento del ratón.
        """
        from agroft_hidraulica.gui import herramientas as h

        original = h.USAR_ENGANCHE_DEL_PROYECTO
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            self.assertFalse(plugin.panel.chk_enganche_qgis.isChecked())
            self.assertFalse(plugin.panel.enganche_de_qgis())
            self.assertFalse(h.USAR_ENGANCHE_DEL_PROYECTO)

            plugin.panel.chk_enganche_qgis.setChecked(True)
            self.assertTrue(plugin.panel.enganche_de_qgis())
            self.assertTrue(
                h.USAR_ENGANCHE_DEL_PROYECTO,
                "marcar la casilla no encendió el enganche de QGIS",
            )

            plugin.panel.chk_enganche_qgis.setChecked(False)
            self.assertFalse(
                h.USAR_ENGANCHE_DEL_PROYECTO,
                "desmarcar la casilla no volvió a apagarlo",
            )
        finally:
            h.USAR_ENGANCHE_DEL_PROYECTO = original
            plugin.unload()

    def test_comprobar_enganche_explica_que_el_plugin_tiene_el_suyo(self):
        """Si el informe solo listara «apagado», parecería que no funciona.

        El usuario abre esto justamente cuando cree que el enganche no va, así
        que el informe tiene que decir que el dibujo engancha con el índice del
        plugin, no con la configuración del proyecto.
        """
        nodos, tramos = self._capas_falsas()
        plugin, panel = self._panel()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        vistos = []
        original = panel.mensaje

        def espia(texto, nivel="info"):
            vistos.append(texto)
            return original(texto, nivel)

        panel.mensaje = espia
        try:
            plugin.comprobar_enganche()
            todo = " ".join(vistos)
        finally:
            plugin.unload()

        self.assertIn("índice propio", todo)
        self.assertIn("red_nodos", todo)
        self.assertIn("0.8.2", todo)

    def test_el_panel_puede_encogerse(self):
        """Si el mínimo fuese alto, QGIS aplastaría los demás paneles."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        alto = plugin.panel.minimumSizeHint().height()
        plugin.unload()
        self.assertLessEqual(
            alto, 400, f"el panel exige {alto} px de alto como mínimo"
        )

    # --- el lienzo y las capas en distinto CRS ------------------------

    def _plugin_con_crs_distintos(self):
        """Proyecto en 3857 y capas en 32718, que es lo que rompía todo.

        El ratón da coordenadas del lienzo y la red está en las suyas. Mientras
        coinciden no se nota; en cuanto dejan de coincidir, cada clic cae a
        cientos de kilómetros de la tubería que tiene debajo y ninguna
        herramienta responde, sin un solo error: los dos números son válidos.
        """
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, SistemaReferencia

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.capa_nodos = Capa(CAMPOS_NODOS, "red_nodos", tipo_geom=0)
        plugin.capa_tramos = Capa(CAMPOS_TRAMOS, "red_tramos", tipo_geom=1)
        for capa in (plugin.capa_nodos, plugin.capa_tramos):
            capa.crs_valor = SistemaReferencia("EPSG:32718")

        class Ajustes:
            def destinationCrs(self):
                return SistemaReferencia("EPSG:3857")

        plugin.canvas.mapSettings = lambda: Ajustes()
        # (1 000 000, 2 000 000) en el lienzo == (0, 0) en la red
        return plugin

    def test_el_clic_llega_al_callback_en_el_crs_de_la_red(self):
        plugin = self._plugin_con_crs_distintos()
        try:
            recibido = []
            plugin._tras_dibujar(lambda x, y: recibido.append((x, y)))(
                1_000_000.0, 2_000_000.0
            )
            self.assertEqual(recibido, [(0.0, 0.0)])
        finally:
            plugin.unload()

    def test_la_polilinea_dibujada_tambien_se_convierte(self):
        """Si no, se dibujaría la tubería a cientos de kilómetros de donde se pinchó."""
        plugin = self._plugin_con_crs_distintos()
        try:
            recibido = []
            envuelta = plugin._tras_dibujar(lambda coords: recibido.append(list(coords)))
            envuelta([(1_000_000.0, 2_000_000.0), (1_000_100.0, 2_000_000.0)])
            self.assertEqual(recibido, [[(0.0, 0.0), (50.0, 0.0)]])
        finally:
            plugin.unload()

    def test_el_resaltado_vuelve_en_coordenadas_del_lienzo(self):
        """Se pinta sobre el mapa: si vuelve en las de la red, no se ve nada."""
        plugin = self._plugin_con_crs_distintos()
        try:
            envuelta = plugin._resaltado_en_crs_red(
                lambda x, y: [[(0.0, 0.0), (100.0, 0.0)]]
            )
            partes = envuelta(1_000_000.0, 2_000_000.0)
            self.assertEqual(
                partes, [[(1_000_000.0, 2_000_000.0), (1_000_200.0, 2_000_000.0)]]
            )
        finally:
            plugin.unload()

    def test_la_tolerancia_se_mide_en_unidades_de_la_red(self):
        """Con ella se compara contra la geometría de la capa, no contra el lienzo."""
        plugin = self._plugin_con_crs_distintos()
        try:
            plugin.canvas.mapUnitsPerPixel = lambda: 0.5
            plugin.canvas.extent = lambda: _CajaSimple(0.0, 0.0, 100.0, 100.0)
            # 14 px x 0.5 unidades del lienzo = 7, y el lienzo va al doble de
            # escala que la red: 3.5 en unidades de la red
            self.assertAlmostEqual(plugin._tolerancia_mapa(14.0), 3.5, places=6)
        finally:
            plugin.unload()

    def test_el_mensaje_del_clic_perdido_lleva_los_numeros(self):
        """«Acérquese un poco más» valía igual para un clic torpe y para esto."""
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import Feature, Geometria, PuntoXY

        plugin = self._plugin_con_crs_distintos()
        try:
            capa = plugin.capa_tramos
            f = Feature(capa.fields())
            f["id"] = "T1"
            f.setGeometry(
                Geometria.fromPolylineXY([PuntoXY(0.0, 0.0), PuntoXY(100.0, 0.0)])
            )
            capa.dataProvider().addFeatures([f])

            texto = plugin._por_que_no_hay_tramo((900_000.0, 0.0), 0.27)
            self.assertIn("T1", texto)
            self.assertIn("0.27", texto)
            self.assertIn("EPSG:3857", texto)
            self.assertIn("EPSG:32718", texto)
        finally:
            plugin.unload()

    def test_sin_tuberias_el_mensaje_lo_dice(self):
        plugin = self._plugin_con_crs_distintos()
        try:
            texto = plugin._por_que_no_hay_tramo((0.0, 0.0), 0.27)
            self.assertIn("ninguna tubería dibujada", texto)
        finally:
            plugin.unload()

    def test_un_clic_torpe_no_acusa_al_crs(self):
        """A medio metro de la línea el sistema de coordenadas no tiene la culpa."""
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import Feature, Geometria, PuntoXY

        plugin = self._plugin_con_crs_distintos()
        try:
            capa = plugin.capa_tramos
            f = Feature(capa.fields())
            f["id"] = "T1"
            f.setGeometry(
                Geometria.fromPolylineXY([PuntoXY(0.0, 0.0), PuntoXY(100.0, 0.0)])
            )
            capa.dataProvider().addFeatures([f])
            texto = plugin._por_que_no_hay_tramo((50.0, 0.5), 0.27)
            self.assertIn("Acérquese", texto)
            self.assertNotIn("EPSG:", texto)
        finally:
            plugin.unload()

    def test_con_el_mismo_crs_no_se_toca_ni_una_coordenada(self):
        """El caso normal no puede pagar nada por el arreglo."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            recibido = []
            plugin._tras_dibujar(lambda x, y: recibido.append((x, y)))(12.5, -3.25)
            self.assertEqual(recibido, [(12.5, -3.25)])
        finally:
            plugin.unload()

    # --- capas que QGIS ya destruyó -----------------------------------

    def _capa_destruida(self):
        """Un objeto sip de verdad, borrado de verdad. Sin imitaciones.

        Es la situación del usuario: se cierra el proyecto o se quita la capa
        del panel, C++ destruye el QgsVectorLayer y el plugin se queda con el
        envoltorio de Python. Cualquier uso de ese envoltorio —incluso
        preguntar por su verdad en un `if`— lanza «wrapped C/C++ object of type
        QgsVectorLayer has been deleted».
        """
        objeto = QtCore.QObject()
        sip.delete(objeto)
        return objeto

    def test_una_capa_destruida_no_tumba_la_herramienta(self):
        muerta = self._capa_destruida()
        self.assertTrue(sip.isdeleted(muerta), "el doble no está destruido")
        with self.assertRaises(RuntimeError):
            muerta.objectName()

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.capa_nodos = muerta
            plugin.capa_tramos = self._capa_destruida()
            # antes esto era un RuntimeError que mataba la herramienta entera
            plugin._asegurar_capas()
            self.assertIsNot(plugin.capa_nodos, muerta, "conservó la capa destruida")

            # el muestreador del MDE mira la misma capa para tomarle el CRS, y
            # comprobaba «is None», que una capa destruida no cumple
            plugin.capa_nodos = muerta
            plugin.panel.dem_seleccionado = lambda: object()
            self.assertIsNone(plugin._muestreador())
        finally:
            plugin.unload()

    def test_con_las_capas_vivas_no_se_vuelven_a_buscar(self):
        """El arreglo no puede convertirse en una búsqueda en cada clic."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.capa_nodos = Capa(CAMPOS_NODOS, "red_nodos")
            plugin.capa_tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
            vistas = (plugin.capa_nodos, plugin.capa_tramos)
            self.assertTrue(plugin._asegurar_capas())
            self.assertEqual((plugin.capa_nodos, plugin.capa_tramos), vistas)
        finally:
            plugin.unload()


class _CajaSimple:
    """Lo mínimo de `QgsRectangle` para preguntar por su centro."""

    def __init__(self, x0, y0, x1, y1):
        self._c = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)

    def center(self):
        from dobles_qgis import PuntoXY

        return PuntoXY(*self._c)


class TestGrupoResultados(unittest.TestCase):
    """El grupo «Resultados»: capas nuevas, capas de diseño intactas."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if RAIZ not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        from agroft_hidraulica.gis import grupo_resultados as grupo

        cls.grupo = grupo

    def setUp(self):
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa

        # con su geometría: el plugin distingue la capa de nodos de la de
        # tramos por el tipo geométrico, y un doble que conteste «punto» a todo
        # deja esa parte del código sin probar
        self.nodos = Capa(CAMPOS_NODOS, "red_nodos", tipo_geom=0)
        self.tramos = Capa(CAMPOS_TRAMOS, "red_tramos", tipo_geom=1)
        self.grupo.quitar_grupo()
        # el proyecto arranca vacío en cada caso: las vistas que dejó el
        # anterior seguirían registradas y falsearían las búsquedas
        proyecto = self.Proyecto.instance()
        for capa in list(proyecto.mapLayers().values()):
            proyecto.removeMapLayer(capa.id())

    def tearDown(self):
        self.grupo.quitar_grupo()

    def _publicar(self):
        return self.grupo.publicar(self.nodos, self.tramos)

    def test_crea_el_grupo_con_una_capa_por_magnitud(self):
        creadas, _mensajes = self._publicar()
        self.assertEqual(creadas, len(self.grupo.CAPAS))
        nodo_grupo = self.grupo.buscar_grupo()
        self.assertIsNotNone(nodo_grupo)
        nombres = [n.layer().name() for n in nodo_grupo.findLayers()]
        self.assertEqual(nombres, self.grupo.titulos())

    def test_las_capas_de_diseno_no_se_tocan(self):
        """Era la queja: al calcular se perdía el mapa de diámetros."""
        self.nodos.renderer = "estilo de diseño"
        self.tramos.renderer = "estilo de diseño"
        self._publicar()
        self.assertEqual(self.nodos.renderer, "estilo de diseño")
        self.assertEqual(self.tramos.renderer, "estilo de diseño")
        self.assertEqual(self.nodos.subsetString(), "")

    def _con_proyecto_de_esta_prueba(self):
        """Apunta `capas` al mismo proyecto que usa esta clase.

        `test_ciclo_vida` monta su propio `qgis.core` —con señales de Qt de
        verdad— y otras pruebas montan el de `dobles_qgis`. Según el orden, el
        `QgsProject` que importó `capas` puede no ser el de aquí, y entonces la
        búsqueda mira un registro vacío. Se apunta a mano y se deja como estaba.
        """
        from agroft_hidraulica.gis import capas as capas_mod

        anterior = capas_mod.QgsProject
        capas_mod.QgsProject = self.Proyecto
        return capas_mod, anterior

    def _publicar_y_registrar(self, renombrar=False):
        """Publica el grupo y solo DESPUÉS registra las capas de diseño.

        El orden importa para que la prueba pruebe: si las de diseño se
        registran primero, se las encuentra antes que a las vistas y la
        comprobación pasaría aunque no hubiera ninguna. Registrándolas al final,
        solo pasa si las vistas se descartan de verdad.
        """
        if renombrar:
            self.nodos.setName("nodos del proyecto viejo")
            self.tramos.setName("tuberías del proyecto viejo")
        self._publicar()
        proyecto = self.Proyecto.instance()
        proyecto.addMapLayer(self.nodos)
        proyecto.addMapLayer(self.tramos)
        return proyecto

    def test_una_vista_filtrada_no_puede_hacerse_pasar_por_red_nodos(self):
        """Lo que dejaba el plugin sin responder después de calcular.

        Las vistas del grupo apuntan al mismo GeoPackage y tienen los mismos
        campos, así que la búsqueda por firma de campos las tomaba por
        `red_nodos` o `red_tramos`. Da igual mientras el plugin conserve las
        capas que ya tenía; el día que las vuelve a buscar —porque QGIS destruyó
        las suyas al cambiar de proyecto— se queda con una vista. Y una de
        ellas, la de emisores por debajo de su presión, lleva filtro: en una red
        sin emisores no tiene ni un elemento, de modo que el plugin ve una red
        vacía, sin fuente, y ninguna herramienta responde ni resalta nada.
        """
        capas_mod, anterior = self._con_proyecto_de_esta_prueba()
        proyecto = self._publicar_y_registrar()
        try:
            filtradas = [
                n.layer() for n in self.grupo.buscar_grupo().findLayers()
                if n.layer().subsetString()
            ]
            self.assertTrue(filtradas, "ninguna vista lleva filtro: la prueba no prueba")
            n, t = capas_mod.buscar_capas()
            self.assertIs(n, self.nodos)
            self.assertIs(t, self.tramos)
        finally:
            capas_mod.QgsProject = anterior
            proyecto.removeMapLayer(self.nodos)
            proyecto.removeMapLayer(self.tramos)

    def test_ni_aunque_la_capa_de_diseno_se_llame_de_otra_forma(self):
        """El nombre es la primera regla, pero no puede ser la única.

        Con las de diseño renombradas, lo único que separa a la capa buena de
        sus vistas es que estas viven en el grupo del plugin.
        """
        capas_mod, anterior = self._con_proyecto_de_esta_prueba()
        proyecto = self._publicar_y_registrar(renombrar=True)
        try:
            n, t = capas_mod.buscar_capas()
            self.assertIs(n, self.nodos)
            self.assertIs(t, self.tramos)
        finally:
            capas_mod.QgsProject = anterior
            proyecto.removeMapLayer(self.nodos)
            proyecto.removeMapLayer(self.tramos)

    def test_una_copia_filtrada_fuera_del_grupo_tampoco_cuela(self):
        """El filtro se comprueba aparte del grupo, y hace falta.

        Basta con arrastrar una vista fuera del grupo, o guardar el proyecto con
        ella suelta, para que la comprobación del grupo no la vea.
        """
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import CAMPOS_NODOS, Capa

        capas_mod, anterior = self._con_proyecto_de_esta_prueba()
        suelta = Capa(CAMPOS_NODOS, "emisores flojos", tipo_geom=0)
        suelta.setSubsetString("\"tipo\" = 'emisor'")
        proyecto = self.Proyecto.instance()
        proyecto.addMapLayer(suelta)
        self.nodos.setName("nodos del proyecto viejo")
        proyecto.addMapLayer(self.nodos)
        try:
            n, _t = capas_mod.buscar_capas()
            self.assertIs(n, self.nodos)
        finally:
            capas_mod.QgsProject = anterior
            proyecto.removeMapLayer(suelta)
            proyecto.removeMapLayer(self.nodos)

    def test_los_nombres_de_los_grupos_no_se_han_separado(self):
        """`capas` los lista para descartarlos y `grupo_resultados` los crea."""
        from agroft_hidraulica.gis import capas as capas_mod

        self.assertEqual(
            set(capas_mod.GRUPOS_DERIVADOS),
            {self.grupo.NOMBRE_GRUPO, self.grupo.NOMBRE_GRUPO_TURNOS, self.grupo.NOMBRE_LEGADO},
        )

    def test_las_vistas_no_duplican_datos(self):
        """Salen del mismo origen: es la misma tabla vista de otra forma."""
        self._publicar()
        for nodo in self.grupo.buscar_grupo().findLayers():
            self.assertIn("red_", nodo.layer().source())

    def test_solo_la_primera_queda_encendida(self):
        self._publicar()
        estados = [n.isVisible() for n in self.grupo.buscar_grupo().findLayers()]
        self.assertEqual(estados, [True] + [False] * (len(self.grupo.CAPAS) - 1))

    def test_rehacerlo_no_lo_duplica(self):
        self._publicar()
        self._publicar()
        raiz = self.Proyecto.instance().layerTreeRoot()
        cuantos = sum(1 for g in raiz.grupos if g.name() == self.grupo.NOMBRE_GRUPO)
        self.assertEqual(cuantos, 1)
        self.assertEqual(
            len(self.grupo.buscar_grupo().findLayers()), len(self.grupo.CAPAS)
        )

    def test_al_rehacerlo_se_respeta_lo_que_estaba_encendido(self):
        self._publicar()
        for nodo in self.grupo.buscar_grupo().findLayers():
            nodo.setItemVisibilityChecked(True)
        self._publicar()
        estados = [n.isVisible() for n in self.grupo.buscar_grupo().findLayers()]
        self.assertTrue(all(estados), "se perdió lo que el usuario tenía encendido")

    def test_la_capa_de_estado_de_los_emisores_va_filtrada(self):
        self._publicar()
        capas = {n.layer().name(): n.layer() for n in self.grupo.buscar_grupo().findLayers()}
        estado = capas["Estado de los emisores"]
        self.assertIn("emisor", estado.subsetString())

    def test_quitarlo_no_deja_capas_sueltas_en_el_proyecto(self):
        self._publicar()
        proyecto = self.Proyecto.instance()
        antes = len(proyecto.mapLayers())
        quitadas = self.grupo.quitar_grupo()
        self.assertEqual(quitadas, len(self.grupo.CAPAS))
        self.assertEqual(len(proyecto.mapLayers()), antes - quitadas)
        self.assertIsNone(self.grupo.buscar_grupo())

    def test_quitarlo_dos_veces_no_falla(self):
        self._publicar()
        self.grupo.quitar_grupo()
        self.assertEqual(self.grupo.quitar_grupo(), 0)

    def test_sin_capas_de_red_lo_dice(self):
        creadas, mensajes = self.grupo.publicar(None, None)
        self.assertEqual(creadas, 0)
        self.assertTrue(mensajes)

    def test_cada_vista_apunta_a_su_capa_de_origen(self):
        for spec in self.grupo.CAPAS:
            self.assertIn(spec.origen, ("nodos", "tramos"), spec.titulo)

    def test_todas_las_simbologias_existen(self):
        from agroft_hidraulica.gis import resultados as res

        faltan = [c.estilo for c in self.grupo.CAPAS if not hasattr(res, c.estilo)]
        self.assertEqual(faltan, [])
        self.assertTrue(hasattr(res, self.grupo.FLECHAS.estilo))

    # --- etiquetas y flechas -------------------------------------------

    def _capas_del_grupo(self):
        return {n.layer().name(): n.layer() for n in self.grupo.buscar_grupo().findLayers()}

    def _opciones(self, **cambios):
        from agroft_hidraulica.core import etiquetas as et

        return et.Opciones(**cambios) if cambios else et.Opciones()

    def test_al_publicar_se_etiquetan_las_vistas(self):
        from agroft_hidraulica.core import etiquetas as et

        opciones = self._opciones()
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=opciones)
        capas = self._capas_del_grupo()
        presion = capas["Presión en los nodos (m.c.a.)"]
        velocidad = capas["Velocidad en las tuberías (m/s)"]
        self.assertTrue(presion.labelsEnabled())
        self.assertEqual(
            presion.labeling().settings().fieldName, et.expresion_de_nodos(opciones)
        )
        self.assertEqual(
            velocidad.labeling().settings().fieldName, et.expresion_de_tramos(opciones)
        )

    def test_los_nodos_no_se_etiquetan_con_campos_de_tuberia(self):
        """Sería el fallo silencioso: la expresión evalúa a nada y no se ve nada.

        La etiqueta de un nodo no puede llevar `v_ms`, que es un campo de los
        tramos: en la capa de nodos ese campo no existe y QGIS no protesta, deja
        la etiqueta vacía.
        """
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=self._opciones())
        expresion = self._capas_del_grupo()[
            "Presión en los nodos (m.c.a.)"
        ].labeling().settings().fieldName
        self.assertNotIn("v_ms", expresion)
        self.assertNotIn("q_ls", expresion)
        self.assertIn("presion", expresion)

    def test_las_capas_de_diseno_no_se_etiquetan(self):
        """El plano de diseño es el que se dibuja: se queda como estaba."""
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=self._opciones())
        self.assertFalse(self.nodos.labelsEnabled())
        self.assertIsNone(self.tramos.labeling())

    def test_las_flechas_van_en_su_capa_y_la_primera_del_grupo(self):
        """Encima de la vista que se esté mirando, como el «Flow arrow»."""
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=self._opciones())
        nombres = [n.layer().name() for n in self.grupo.buscar_grupo().findLayers()]
        self.assertEqual(nombres[0], self.grupo.FLECHAS.titulo)
        flechas = self._capas_del_grupo()[self.grupo.FLECHAS.titulo]
        self.assertIn("q_ls", flechas.subsetString())
        self.assertIsNone(flechas.labeling(), "la capa de flechas no lleva etiquetas")

    def test_sin_flechas_no_se_crea_esa_capa(self):
        self.grupo.publicar(
            self.nodos, self.tramos, etiquetas=self._opciones(flechas=False)
        )
        self.assertNotIn(self.grupo.FLECHAS.titulo, self._capas_del_grupo())

    def test_sin_etiquetas_el_grupo_sale_como_siempre(self):
        creadas, _m = self.grupo.publicar(self.nodos, self.tramos)
        self.assertEqual(creadas, len(self.grupo.CAPAS))
        self.assertNotIn(self.grupo.FLECHAS.titulo, self._capas_del_grupo())

    def test_cambiar_las_etiquetas_no_rehace_el_grupo(self):
        """Rehacerlo perdería lo que el usuario tenga encendido.

        Se comprueba por identidad de objetos: las capas del grupo tienen que ser
        las MISMAS después de cambiar una etiqueta.
        """
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=self._opciones())
        antes = self._capas_del_grupo()
        tocadas, _m = self.grupo.aplicar_etiquetas(
            self._opciones(nodos=("carga",), tramos=("longitud",)), self.tramos
        )
        self.assertTrue(tocadas)
        despues = self._capas_del_grupo()
        for nombre, capa in antes.items():
            self.assertIs(despues.get(nombre), capa, nombre)
        expresion = despues["Caudal (L/s)"].labeling().settings().fieldName
        self.assertIn("longitud", expresion)
        self.assertNotIn("q_ls", expresion)

    def test_las_flechas_se_encienden_y_se_apagan_sin_recalcular(self):
        self.grupo.publicar(
            self.nodos, self.tramos, etiquetas=self._opciones(flechas=False)
        )
        proyecto = self.Proyecto.instance()
        self.grupo.aplicar_etiquetas(self._opciones(flechas=True), self.tramos)
        self.assertIn(self.grupo.FLECHAS.titulo, self._capas_del_grupo())
        self.assertEqual(
            [n.layer().name() for n in self.grupo.buscar_grupo().findLayers()][0],
            self.grupo.FLECHAS.titulo,
        )
        con_flechas = len(proyecto.mapLayers())
        self.grupo.aplicar_etiquetas(self._opciones(flechas=False), self.tramos)
        self.assertNotIn(self.grupo.FLECHAS.titulo, self._capas_del_grupo())
        self.assertEqual(
            len(proyecto.mapLayers()), con_flechas - 1,
            "la capa de flechas se quitó del grupo pero sigue en el proyecto",
        )

    def test_encenderlas_dos_veces_no_las_duplica(self):
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=self._opciones())
        self.grupo.aplicar_etiquetas(self._opciones(), self.tramos)
        nombres = [n.layer().name() for n in self.grupo.buscar_grupo().findLayers()]
        self.assertEqual(nombres.count(self.grupo.FLECHAS.titulo), 1)

    def test_desmarcarlo_todo_quita_las_etiquetas(self):
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=self._opciones())
        self.grupo.aplicar_etiquetas(
            self._opciones(nodos=(), tramos=(), flechas=False), self.tramos
        )
        for nombre, capa in self._capas_del_grupo().items():
            self.assertFalse(capa.labelsEnabled(), nombre)

    def test_sin_grupo_publicado_lo_dice_en_vez_de_callar(self):
        self.grupo.quitar_grupo()
        tocadas, mensajes = self.grupo.aplicar_etiquetas(self._opciones(), self.tramos)
        self.assertEqual(tocadas, 0)
        self.assertTrue(any("Calcule" in m for m in mensajes))

    def test_las_etiquetas_sobreviven_a_un_recalculo(self):
        """Calcular rehace el grupo: las etiquetas tienen que volver a ponerse."""
        opciones = self._opciones(nodos=("carga",), tramos=("hf_m",))
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=opciones)
        self.grupo.publicar(self.nodos, self.tramos, etiquetas=opciones)
        expresion = self._capas_del_grupo()[
            "Pérdida de carga (m/km)"
        ].labeling().settings().fieldName
        self.assertIn("hf_m", expresion)

    def test_el_plugin_le_pasa_las_etiquetas_al_publicar(self):
        """Guardia de deriva: el cableado vive en plugin.py, que aquí no se corre."""
        texto = _fuente_del_plugin()
        cuerpo = texto.split("def publicar_resultados")[1].split("\n    def ")[0]
        self.assertIn("etiquetas=self.opciones_etiquetas()", cuerpo)


class TestBarra(unittest.TestCase):
    """La barra de herramientas: catálogo, construcción y desmontaje."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if RAIZ not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        from agroft_hidraulica.plugin import AgroftHidraulica
        from agroft_hidraulica.gui import barra as barra_mod

        cls.Plugin = AgroftHidraulica
        cls.barra_mod = barra_mod

    # --- catálogo ------------------------------------------------------

    def test_no_hay_claves_repetidas(self):
        claves = [a.clave for a in self.barra_mod.ACCIONES]
        self.assertEqual(len(claves), len(set(claves)), "hay una clave duplicada")

    def test_todos_los_iconos_existen_en_disco(self):
        faltan = [
            a.icono
            for a in self.barra_mod.ACCIONES
            if not os.path.exists(self.barra_mod.ruta_icono(a.icono))
        ]
        self.assertEqual(faltan, [], f"iconos que no están: {faltan}")

    # --- estilo de los iconos ------------------------------------------

    def _generador(self):
        import importlib.util

        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ruta = os.path.join(raiz, "agroft_hidraulica", "resources", "gen_iconos.py")
        if not os.path.exists(ruta):
            ruta = os.path.join(raiz, "resources", "gen_iconos.py")
        spec = importlib.util.spec_from_file_location("gen_iconos", ruta)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        return modulo

    def test_los_svg_del_disco_son_xml_valido(self):
        """Un SVG mal formado no da error: Qt lo descarta y el botón sale vacío.

        Pasó al generar el estilo tarjeta: repintar sin mirar dejaba dos
        `stroke-opacity` en el mismo elemento, que no es XML válido.
        """
        import xml.etree.ElementTree as ET

        for accion in self.barra_mod.ACCIONES:
            ruta = self.barra_mod.ruta_icono(accion.icono)
            with self.subTest(icono=accion.icono):
                ET.parse(ruta)

    def test_cada_icono_lleva_su_tarjeta(self):
        """Si alguno se quedara en estilo de línea, cantaría en la barra."""
        gen = self._generador()
        for accion in self.barra_mod.ACCIONES:
            with self.subTest(icono=accion.icono):
                with open(self.barra_mod.ruta_icono(accion.icono), encoding="utf-8") as fh:
                    svg = fh.read()
                self.assertIn("<rect", svg)
                self.assertIn(gen.TARJETA_POR_ICONO[accion.icono], svg)

    def test_ningun_icono_conserva_los_colores_del_estilo_de_linea(self):
        """El aplanado a un solo tono tiene que haber alcanzado a todos."""
        gen = self._generador()
        viejos = (gen.AZUL, gen.VERDE, gen.ROJO, gen.NARANJA, gen.MORADO, gen.GRIS)
        for accion in self.barra_mod.ACCIONES:
            with open(self.barra_mod.ruta_icono(accion.icono), encoding="utf-8") as fh:
                svg = fh.read()
            for color in viejos:
                with self.subTest(icono=accion.icono, color=color):
                    self.assertNotIn(color, svg)

    def test_el_color_de_tarjeta_esta_definido_para_todos(self):
        """Sin entrada, un icono nuevo saldría del verde por omisión y desentonaría."""
        gen = self._generador()
        nombres = {a.icono for a in self.barra_mod.ACCIONES}
        nombres |= set(self.barra_mod.ICONO_MENU.values())
        faltan = sorted(n for n in nombres if n not in gen.TARJETA_POR_ICONO)
        self.assertEqual(faltan, [], f"sin color de tarjeta: {faltan}")

    #: Lo que se decidió que debía medir un trazo en pantalla, con un icono de
    #: 24 px. Van escritos aquí y no leídos del generador **a propósito**: una
    #: prueba que compara el generador consigo mismo se mueve con el fallo. La
    #: primera versión de estas dos leía `gen.GRUESO_PX`, y devolver el trazo
    #: grueso de la 0.9.2 las dejaba en verde.
    GROSOR_MAXIMO_PX = 1.9
    GROSOR_FINO_PX = 1.15
    GROSOR_GRUESO_PX = 1.40

    def _grosores(self, gen):
        """Grosores de trazo de todos los iconos, en píxeles de pantalla."""
        import re

        vistos = set()
        for accion in self.barra_mod.ACCIONES:
            with open(self.barra_mod.ruta_icono(accion.icono), encoding="utf-8") as fh:
                svg = fh.read()
            for w in re.findall(r'stroke-width="([0-9.]+)"', svg):
                vistos.add(round(float(w) * gen.ESCALA, 2))
        return vistos

    def test_ningun_trazo_es_mas_gordo_de_la_cuenta(self):
        """El trazo se fija en píxeles de pantalla, no se hereda del dibujo.

        La primera tarjeta engordaba el trazo en la misma proporción en que
        encogía el dibujo, para que llegara con los 2 px del estilo de línea.
        Pero esos 2 px lo eran sobre un lienzo de 24, y dentro de la tarjeta el
        glifo mide 16: el trazo pasaba del 8% del dibujo al 13%, y la barra
        salía basta.
        """
        gordos = sorted(
            w for w in self._grosores(self._generador()) if w > self.GROSOR_MAXIMO_PX
        )
        self.assertEqual(
            gordos, [], f"trazos por encima de {self.GROSOR_MAXIMO_PX} px: {gordos}"
        )

    def test_hay_trazo_grueso_y_trazo_fino(self):
        """La jerarquía la hace el grosor: sujeto grueso, contexto fino.

        Si todo acabara con el mismo grosor, los iconos volverían a ser una
        mancha uniforme y la opacidad tendría que cargar sola con la
        diferencia, que sobre un color saturado se ve sucia.
        """
        vistos = self._grosores(self._generador())
        self.assertTrue(
            any(w <= self.GROSOR_FINO_PX for w in vistos),
            f"ningún trazo baja de {self.GROSOR_FINO_PX} px: {sorted(vistos)}",
        )
        self.assertTrue(
            any(w >= self.GROSOR_GRUESO_PX for w in vistos),
            f"ningún trazo llega a {self.GROSOR_GRUESO_PX} px: {sorted(vistos)}",
        )
        self.assertGreaterEqual(
            max(vistos) / min(vistos), 1.3,
            f"el grueso y el fino casi no se distinguen: {sorted(vistos)}",
        )

    def test_los_iconos_del_disco_son_los_que_genera_el_script(self):
        """Editar un SVG a mano no sirve: la próxima generación lo pisa.

        Esta prueba lo dice antes de que pase, y de paso vigila que nadie deje
        el generador y el disco en versiones distintas.
        """
        import tempfile

        gen = self._generador()
        with tempfile.TemporaryDirectory() as tmp:
            gen.escribir(destino=tmp)
            for accion in self.barra_mod.ACCIONES:
                esperado = os.path.join(tmp, f"{accion.icono}.svg")
                with self.subTest(icono=accion.icono):
                    with open(esperado, encoding="utf-8") as fh:
                        nuevo = fh.read()
                    with open(self.barra_mod.ruta_icono(accion.icono), encoding="utf-8") as fh:
                        disco = fh.read()
                    self.assertEqual(nuevo, disco)

    def test_cada_accion_va_a_un_grupo_que_existe(self):
        malos = [
            a.clave
            for a in self.barra_mod.ACCIONES
            if a.grupo not in self.barra_mod.BOTONES_ETAPA
        ]
        self.assertEqual(malos, [])

    def test_cada_accion_tiene_quien_la_atienda(self):
        """Una acción sin destinatario es un botón que no hace nada."""
        huerfanas = []
        for accion in self.barra_mod.ACCIONES:
            nombre = self.Plugin.DESPACHO.get(accion.clave)
            if nombre is None or not hasattr(self.Plugin, nombre):
                huerfanas.append(accion.clave)
        self.assertEqual(huerfanas, [], f"sin método que las atienda: {huerfanas}")

    def test_el_despacho_no_nombra_acciones_que_no_estan(self):
        sobran = set(self.Plugin.DESPACHO) - {a.clave for a in self.barra_mod.ACCIONES}
        self.assertEqual(sobran, set(), f"claves de más en DESPACHO: {sobran}")

    def test_las_herramientas_son_las_marcables(self):
        esperado = tuple(a.clave for a in self.barra_mod.ACCIONES if a.herramienta)
        self.assertEqual(self.barra_mod.HERRAMIENTAS, esperado)

    # --- construcción --------------------------------------------------

    def test_la_barra_lleva_todas_las_acciones(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            self.assertEqual(
                set(plugin.barra.acciones), {a.clave for a in self.barra_mod.ACCIONES}
            )
        finally:
            plugin.unload()

    def test_las_agrupadas_no_van_sueltas_en_la_barra(self):
        """Si estuvieran las dos veces, la barra ocuparía media pantalla."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            sueltas = {a.text() for a in plugin.barra.barra.actions()}
            en_disposicion = {p for p in self.barra_mod.DISPOSICION if isinstance(p, str)}
            for spec in self.barra_mod.ACCIONES:
                if spec.clave in en_disposicion:
                    self.assertIn(spec.titulo, sueltas, spec.clave)
                else:
                    self.assertNotIn(spec.titulo, sueltas, spec.clave)
        finally:
            plugin.unload()

    def test_hay_un_boton_de_menu_por_grupo(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            esperados = {t for _e, t, _c in self.barra_mod.ETAPAS}
            self.assertEqual(len(plugin.barra._menus), len(esperados))
            titulos = {m.title() for m in plugin.barra._menus}
            self.assertEqual(titulos, esperados)
        finally:
            plugin.unload()

    def test_solo_las_herramientas_son_marcables(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            for spec in self.barra_mod.ACCIONES:
                accion = plugin.barra.acciones[spec.clave]
                self.assertEqual(accion.isCheckable(), spec.herramienta, spec.clave)
        finally:
            plugin.unload()

    def test_pulsar_una_accion_pide_su_clave(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        pedidas = []
        plugin.barra.pedida.connect(pedidas.append)
        try:
            plugin.barra.acciones["verificar"].trigger()
            self.assertEqual(pedidas, ["verificar"])
        finally:
            plugin.unload()

    def test_marcar_deja_una_sola_herramienta_hundida(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.barra.marcar("lateral")
            plugin.barra.marcar("partir")
            hundidas = [
                clave
                for clave in self.barra_mod.HERRAMIENTAS
                if plugin.barra.acciones[clave].isChecked()
            ]
            self.assertEqual(hundidas, ["partir"])
            plugin.barra.marcar(None)
            self.assertEqual(
                [c for c in self.barra_mod.HERRAMIENTAS
                 if plugin.barra.acciones[c].isChecked()],
                [],
            )
        finally:
            plugin.unload()

    def test_una_accion_de_ventana_suelta_la_herramienta_en_curso(self):
        """Si no, se pide «Repetir lateral» y el clic siguiente lo atiende borrar."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.herramienta = object()
            plugin._clave_activa = "borrar_lateral"
            plugin.barra.marcar("borrar_lateral")
            plugin.despachar("verificar")           # acción de ventana
            self.assertIsNone(plugin.herramienta)
            self.assertIsNone(plugin._clave_activa)
            self.assertFalse(plugin.barra.acciones["borrar_lateral"].isChecked())
        finally:
            plugin.unload()

    def test_el_panel_no_suelta_la_herramienta(self):
        """Abrir el panel mientras se dibuja no puede cortar el dibujo."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            testigo = object()
            plugin.herramienta = testigo
            plugin._clave_activa = "lateral"
            plugin.despachar("panel")
            self.assertIs(plugin.herramienta, testigo)
        finally:
            plugin.unload()

    def test_pedir_otra_herramienta_no_pasa_por_soltar(self):
        """Entre herramientas manda el grupo exclusivo, no el soltado."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        llamadas = []
        plugin.soltar_herramienta = lambda: llamadas.append(1)
        try:
            plugin._clave_activa = "borrar_lateral"
            plugin.despachar("invertir")
            self.assertEqual(llamadas, [], "soltó la herramienta al pedir otra")
            plugin.despachar("verificar")
            self.assertEqual(len(llamadas), 1, "no soltó al pedir una ventana")
        finally:
            plugin.unload()

    def test_despachar_una_clave_desconocida_no_revienta(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.despachar("no_existe")      # no debe lanzar
        finally:
            plugin.unload()

    # --- desmontaje ----------------------------------------------------

    def test_unload_deja_la_barra_vacia(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        barra = plugin.barra
        plugin.unload()
        self.assertIsNone(plugin.barra)
        self.assertEqual(barra.acciones, {})

    def test_recargar_no_deja_acciones_de_la_instancia_vieja(self):
        """Al recargar, la barra anterior no debe seguir respondiendo."""
        iface = self.Iface()
        primero = self.Plugin(iface)
        primero.initGui()
        pedidas = []
        primero.barra.pedida.connect(pedidas.append)
        acciones_viejas = dict(primero.barra.acciones)
        primero.unload()
        self._procesar_borrados()

        segundo = self.Plugin(iface)
        segundo.initGui()
        try:
            from agroft_hidraulica.compat import vivo

            for accion in acciones_viejas.values():
                if vivo(accion):
                    accion.trigger()
            self.assertEqual(pedidas, [], "una acción vieja siguió disparando")
        finally:
            segundo.unload()

    def _procesar_borrados(self):
        tipo = _enum(QtCore.QEvent, "Type", "DeferredDelete")
        self.app.sendPostedEvents(None, tipo)

    # --- menú por etapas, atajos y buscador (0.83) ---------------------

    def test_cada_accion_esta_en_una_sola_etapa(self):
        vistas = [c for _e, _t, cs in self.barra_mod.ETAPAS for c in cs if c != "|"]
        repetidas = {c for c in vistas if vistas.count(c) > 1}
        self.assertEqual(repetidas, set(), f"en dos etapas: {repetidas}")
        faltan = {a.clave for a in self.barra_mod.ACCIONES} - set(vistas)
        self.assertEqual(faltan, set(), f"sin etapa: {faltan}")
        sobran = set(vistas) - {a.clave for a in self.barra_mod.ACCIONES}
        self.assertEqual(sobran, set(), f"etapas con claves inexistentes: {sobran}")

    def test_las_etapas_van_en_el_orden_del_curso(self):
        self.assertEqual(
            [e for e, _t, _c in self.barra_mod.ETAPAS],
            ["agronomia", "trazado", "elementos", "calculo", "verificacion", "salidas",
             "proyecto"])
        self.assertEqual(self.barra_mod.ETAPA_DE["costos"], "salidas")
        self.assertEqual(self.barra_mod.ETAPA_DE["optimizar"], "salidas")
        self.assertEqual(self.barra_mod.ETAPA_DE["verificar"], "calculo")

    def test_atajos_sin_repetir_y_sin_los_de_qgis(self):
        todos = list(self.barra_mod.ATAJOS.values()) + list(self.barra_mod.ATAJOS_ETAPA.values())
        self.assertEqual(len(todos), len(set(todos)))
        # ocupados en QGIS 4.2: Actualizar, consola de Python, medir áreas, Locator
        for ocupado in ("F5", "F6", "F7", "Ctrl+Alt+P", "Ctrl+Shift+A", "Ctrl+K",
                        "Ctrl+Shift+P", "Ctrl+Alt+R", "Ctrl+Alt+T", "Ctrl+Alt+A"):
            self.assertNotIn(ocupado, todos)
        self.assertLessEqual(set(self.barra_mod.ATAJOS), set(self.barra_mod.POR_CLAVE))
        self.assertLessEqual(set(self.barra_mod.ATAJOS_ETAPA),
                             {e for e, _t, _c in self.barra_mod.ETAPAS})

    def test_buscar_sin_tildes_y_por_nombre_primero(self):
        entradas = self.barra_mod.entradas_busqueda()
        r = self.barra_mod.buscar("perfil", entradas)
        self.assertEqual(r[0].clave, "perfil")
        self.assertIn("perfil_conduccion", [e.clave for e in r[:3]])
        r = self.barra_mod.buscar("calculo ADT", entradas)
        self.assertEqual(r[0].clave, "adt")
        r = self.barra_mod.buscar("golpe ariete", entradas)
        self.assertEqual({e.clave for e in r[:2]}, {"presiones", "simular_ariete"})
        self.assertEqual(self.barra_mod.buscar("zzzz", entradas), [])
        todas = self.barra_mod.buscar("", entradas, limite=0)
        self.assertEqual(len(todas), len(self.barra_mod.ACCIONES))
        self.assertEqual(todas[0].clave, "agronomia")

    def test_la_entrada_lleva_etapa_y_atajo(self):
        e = {x.clave: x for x in self.barra_mod.entradas_busqueda()}
        self.assertEqual(e["calcular_epanet"].atajo, "F9")
        self.assertEqual(e["calcular_epanet"].etapa, "4. Cálculo")
        self.assertEqual(e["turnos"].titulo, "Turnos de riego")

    def test_el_menu_principal_va_por_etapas(self):
        iface = self.Iface()
        plugin = self.Plugin(iface)
        plugin.initGui()
        try:
            textos = [a.text().replace("&", "") for _m, a in iface.menus]
            self.assertEqual(textos[0], "Buscar una herramienta…")
            self.assertEqual(textos[1:], [t.replace("&", "") for _e, t, _c in self.barra_mod.ETAPAS])
            menu = plugin.barra._menus_etapa["calculo"]
            nombres = [a.text() for a in menu.actions() if not a.isSeparator()]
            self.assertEqual(nombres[0], "Verificar red")
            self.assertEqual(plugin.barra.atajos["calcular_epanet"], "F9")
            self.assertEqual(plugin.barra.atajos["etapa:trazado"], "Alt+2")
            self.assertIn("(F9)", plugin.barra.acciones["calcular_epanet"].toolTip())
            pedidas = []
            plugin.barra.pedida.connect(pedidas.append)
            self.assertTrue(plugin.barra.ejecutar("adt"))
            self.assertEqual(pedidas, ["adt"])
            self.assertFalse(plugin.barra.ejecutar("no_existe"))
        finally:
            plugin.unload()
        self.assertEqual(iface.menus, [], "unload dejó entradas en el menú")


# ---------------------------------------------------------------------------
# Símbolos del mapa
# ---------------------------------------------------------------------------


class TestSectorizar(unittest.TestCase):
    """La herramienta nueva: botón, ventana y cableado."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if RAIZ not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def test_la_barra_la_ofrece_y_el_icono_existe(self):
        from agroft_hidraulica.gui import barra as barra_mod

        accion = [a for a in barra_mod.ACCIONES if a.clave == "sectorizar"]
        self.assertEqual(len(accion), 1)
        self.assertTrue(accion[0].herramienta, "tiene que ir en el grupo exclusivo")
        self.assertTrue(os.path.exists(barra_mod.ruta_icono(accion[0].icono)))

    def test_el_despacho_apunta_a_un_metodo_que_existe(self):
        """Una entrada que apunte a un método inexistente falla al pulsar el botón."""
        destino = self.Plugin.DESPACHO.get("sectorizar")
        self.assertIsNotNone(destino)
        self.assertTrue(hasattr(self.Plugin, destino), destino)

    def test_sin_capa_de_sectores_lo_dice_y_no_activa_nada(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.capa_sectores = None
            plugin.activar_sectorizar()
            self.assertIsNone(plugin.herramienta)
        finally:
            plugin.unload()

    def test_la_ventana_devuelve_lo_que_se_teclea(self):
        from agroft_hidraulica.core import sectorizar as sec
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=8.0)
        d.spn_numero.setValue(12)
        d.spn_retal.setValue(30)
        d.txt_prefijo.setText("T")
        opciones = d.opciones()
        self.assertEqual(opciones.numero, 12)
        self.assertAlmostEqual(opciones.fraccion_retal, 0.30)
        self.assertEqual(opciones.prefijo, "T")
        self.assertEqual(opciones.problemas(), [])
        self.assertEqual(opciones.criterio, sec.POR_NUMERO)

    def test_la_ventana_ensena_la_cuenta_antes_de_hacerla(self):
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=8.0)
        d.spn_numero.setValue(8)
        self.assertIn("8", d.lbl_cuenta.text())
        self.assertIn("1.00 ha", d.lbl_cuenta.text())
        # el número es un objetivo, no un contrato: la ventana no puede
        # prometer una cifra exacta que la forma puede obligar a mover
        self.assertIn("unas", d.lbl_cuenta.text())

    def test_la_ventana_trae_el_azimut_dibujado_y_deja_corregirlo(self):
        """La precisión de verdad no está en el pulso: está en poder teclearlo."""
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=8.0, azimut=37.42)
        self.assertAlmostEqual(d.azimut(), 37.42, places=2)
        d.spn_azimut.setValue(90.0)
        self.assertAlmostEqual(d.azimut(), 90.0, places=6)

    def test_la_cuenta_dice_el_tamano_del_sector_entero(self):
        """Con «superficie por sector», lo que se pide es lo que mide el entero."""
        from agroft_hidraulica.core import sectorizar as sec
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=45.44)
        d._elegir(d.cmb_criterio, sec.POR_SUPERFICIE)
        d.spn_area.setValue(1.5)
        texto = d.lbl_cuenta.text()
        self.assertIn("1.50 ha", texto)
        # 0.90.2: la promesa es la que se cumple, el tope al fundir
        self.assertIn("no pasa de un 15 % más", texto)

    def test_superficies_iguales_y_vista_previa(self):
        """0.90.2: «superficies iguales» no vale con separación, y la vista previa
        llama a quien abre la ventana con las opciones y el azimut."""
        from agroft_hidraulica.core import sectorizar as sec
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        llamadas = []

        def previa(opciones, azimut):
            llamadas.append((opciones, azimut))
            return f"Vista previa: {opciones.numero} subunidades"

        d = DialogoSectorizar(None, area_ha=6.0, azimut=30.0, previa=previa)
        d.chk_iguales.setChecked(True)
        d.spn_numero.setValue(8)
        d._previsualizar()
        self.assertIn("8 subunidades", d.lbl_previa.text())
        op, az = llamadas[-1]
        self.assertTrue(op.iguales)
        self.assertAlmostEqual(az, 30.0, places=6)
        self.assertIn("0.75 ha", d.lbl_cuenta.text())
        d.spn_tope.setValue(20)
        self.assertAlmostEqual(d.opciones().tope_fusion, 0.20)
        d._elegir(d.cmb_criterio, sec.POR_SEPARACION)
        self.assertFalse(d.chk_iguales.isEnabled())
        self.assertFalse(d.opciones().iguales)

    def test_propone_subunidades_por_turno(self):
        """0.92: turnos × subunidades por turno, por el caudal de la válvula."""
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=48.0, agronomia={"turnos": 4, "caudal_ha": 5.09},
                              proponer=True)
        # con 10 L/s por omisión, la propuesta ya está puesta al abrir
        self.assertEqual(d.spn_numero.value(), 28)
        self.assertTrue(d.chk_iguales.isChecked())
        d.spn_valvula.setValue(8.0)
        self.assertEqual(d.propuesta(), (32, 8))
        self.assertIn("32 subunidades", d.lbl_propuesta.text())
        d.usar_propuesta()
        self.assertEqual(d.spn_numero.value(), 32)
        self.assertTrue(d.chk_iguales.isChecked())
        self.assertAlmostEqual(d.opciones().caudal_valvula_ls, 8.0)
        sin = DialogoSectorizar(None, area_ha=48.0)
        self.assertFalse(sin.g_agro.isVisibleTo(sin))

    def test_largo_del_lateral_y_portalateral_al_centro(self):
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=6.0, largo_lateral=90.0, info_lateral="Calculado.")
        self.assertAlmostEqual(d.opciones().largo_max_u, 180.0)
        d.chk_centro.setChecked(False)
        self.assertAlmostEqual(d.opciones().largo_max_u, 90.0)
        d.spn_lateral.setValue(0.0)
        self.assertEqual(d.opciones().largo_max_u, 0.0)

    def test_direcciones_y_numeracion(self):
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=6.0, azimut=10.0,
                              direcciones=[("la línea dibujada", 10.0),
                                           ("el lado más largo del fundo", 97.5)])
        self.assertEqual(d.cmb_direccion.currentIndex(), 0)
        d.cmb_direccion.setCurrentIndex(1)
        self.assertAlmostEqual(d.azimut(), 97.5, places=6)
        # sin fuente no se puede numerar desde ella
        self.assertFalse(d.cmb_numeracion.model().item(1).isEnabled())
        con = DialogoSectorizar(None, area_ha=6.0, hay_fuente=True)
        con.cmb_numeracion.setCurrentIndex(1)
        self.assertEqual(con.opciones().numeracion, "fuente")

    def test_carreteras_desde_la_ventana(self):
        """0.92.1: las carreteras se ponen antes de aceptar y entran en la vista previa."""
        from agroft_hidraulica.gui import dialogo_sectorizar as dlg

        vistas = []

        def previa(opciones, azimut):
            vistas.append(list(d.trazas_carreteras()))
            return "ok"

        trazas = [[(0.0, 0.0), (10.0, 0.0)], [(5.0, -5.0), (5.0, 5.0)]]
        d = dlg.DialogoSectorizar(None, area_ha=6.0, previa=previa, pedir_capa=lambda: trazas)
        self.assertFalse(d.btn_carreteras.isVisibleTo(d))
        d._elegir(d.cmb_carretera, dlg.CARRETERA_DE_CAPA)
        self.assertTrue(d.btn_carreteras.isVisibleTo(d))
        self.assertEqual(d.btn_carreteras.text(), "Elegir…")
        d._poner_carreteras()
        self.assertEqual(d.trazas_carreteras(), trazas)
        self.assertIn("2 carretera(s)", d.lbl_carreteras.text())
        d._previsualizar()
        self.assertEqual(vistas[-1], trazas)
        # «Ninguna» las anula sin pedirlas de nuevo
        d._elegir(d.cmb_carretera, dlg.SIN_CARRETERA)
        self.assertEqual(d.trazas_carreteras(), [])
        # dibujar: la ventana se cierra con su código para volver luego
        d._elegir(d.cmb_carretera, dlg.CARRETERA_DIBUJADA)
        self.assertEqual(d.btn_carreteras.text(), "Dibujar…")
        d._poner_carreteras()
        self.assertEqual(d.result(), d.DIBUJAR)

    def test_turnos_al_partir_y_disenar_despues(self):
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=48.0, agronomia={"turnos": 4, "caudal_ha": 5.09},
                              proponer=True, hay_fuente=True)
        op = d.opciones()
        self.assertEqual(op.turnos, 4)
        self.assertEqual(op.modo_turnos, "consecutivos")
        self.assertTrue(d.disenar_despues())
        d.cmb_turnos.setCurrentIndex(0)
        self.assertEqual(d.opciones().turnos, 0)
        sin_fuente = DialogoSectorizar(None, area_ha=6.0)
        self.assertFalse(sin_fuente.disenar_despues())
        self.assertEqual(sin_fuente.opciones().turnos, 0)

    def test_sin_vista_previa_la_etiqueta_no_se_ve(self):
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=6.0)
        self.assertFalse(d.lbl_previa.isVisibleTo(d))

    def test_la_herramienta_ajusta_el_angulo_con_mayusculas(self):
        """Mayús clava el azimut al múltiplo de 15°, sin cambiar la longitud."""
        from agroft_hidraulica.core import geometria as geo
        from agroft_hidraulica.core import sectorizar as sec
        from agroft_hidraulica.gui import herramientas as h

        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import PuntoXY

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            herramienta = h.HerramientaLineaReferencia(plugin.canvas, lambda _c: None)
            herramienta.puntos = [PuntoXY(0.0, 0.0)]
            herramienta.enganche_local = None
            destino = sec.punto_con_azimut((0.0, 0.0), 37.0, 200.0)
            herramienta.toMapCoordinates = lambda _pos: PuntoXY(*destino)

            class Evento:
                def __init__(self, mayus):
                    self.mayus = mayus

                def pos(self):
                    return None

                def modifiers(self):
                    marca = h.buscar_enum(h.Qt, "ShiftModifier")
                    return marca if self.mayus else h.buscar_enum(h.Qt, "NoModifier")

            libre = herramienta.punto_enganchado(Evento(False))
            self.assertAlmostEqual(
                sec.azimut_de((0.0, 0.0), (libre.x(), libre.y())), 37.0, places=6
            )

            ajustado = herramienta.punto_enganchado(Evento(True))
            self.assertAlmostEqual(
                sec.azimut_de((0.0, 0.0), (ajustado.x(), ajustado.y())), 30.0, places=6
            )
            self.assertAlmostEqual(
                geo.distancia((0.0, 0.0), (ajustado.x(), ajustado.y())), 200.0, places=6
            )
        finally:
            plugin.unload()

    def test_el_flujo_del_plugin_usa_el_azimut_de_la_ventana(self):
        """Guardia de deriva: el arreglo vive en plugin.py, que aquí no se corre.

        Si alguien quita esa línea, el azimut tecleado se ignora en silencio y
        la rejilla vuelve a depender del pulso. Las pruebas del núcleo seguirían
        pasando todas.
        """
        texto = _fuente_del_plugin()
        # 0.92.1: las dos entradas (subunidad y fundo) pasan por _mostrar_dividir
        cuerpo = texto.split("def _mostrar_dividir")[1].split("\n    def ")[0]
        self.assertIn("linea_con_azimut", cuerpo)
        self.assertIn("dialogo.azimut()", cuerpo)

    def test_el_sector_bajo_el_trazo_se_busca_con_pares_de_numeros(self):
        """Guardia de deriva: `sector_del_trazo` mide el punto medio del trazo.

        Para eso lo indexa, y un QgsPointXY no se deja indexar: pasarle los
        puntos de QGIS reventaba con «object is not subscriptable» justo en el
        caso que esa rama existe para resolver, empezar la línea un palmo fuera
        del lindero. Estuvo así desde la 0.14.0 porque nadie empieza ahí a
        propósito. Las dos herramientas que la usan viven en plugin.py, que
        aquí no se ejecuta, así que se comprueba sobre el texto.
        """
        texto = _fuente_del_plugin()
        for metodo in ("_sectorizar_con_linea", "_sembrar_con_linea"):
            cuerpo = texto.split(f"def {metodo}")[1].split("\n    def ")[0]
            self.assertIn("sector_del_trazo", cuerpo, metodo)
            self.assertIn("transformar_puntos(coords", cuerpo, metodo)
            self.assertNotIn("transformar_punto(QgsPointXY(*p)", cuerpo, metodo)

    def test_la_ventana_devuelve_los_anchos_de_calle(self):
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=45.0)
        d.spn_calle_par.setValue(6.0)
        d.spn_calle_perp.setValue(8.0)
        op = d.opciones()
        self.assertAlmostEqual(op.calle_paralela, 6.0)
        self.assertAlmostEqual(op.calle_perpendicular, 8.0)
        self.assertTrue(op.hay_calles)
        self.assertEqual(op.problemas(), [])

    def test_sin_calles_ni_carretera_no_se_ofrece_la_capa(self):
        """Una casilla que no puede hacer nada no puede estar encendida."""
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=45.0)
        self.assertFalse(d.chk_capa_calles.isEnabled())
        self.assertFalse(d.guardar_calles())
        d.spn_calle_par.setValue(6.0)
        self.assertTrue(d.chk_capa_calles.isEnabled())
        self.assertTrue(d.guardar_calles())

    def test_el_ancho_de_carretera_solo_vale_si_hay_carretera(self):
        from agroft_hidraulica.gui import dialogo_sectorizar as dlg
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=45.0)
        self.assertEqual(d.carretera(), dlg.SIN_CARRETERA)
        self.assertFalse(d.spn_carretera.isEnabled())
        d._elegir(d.cmb_carretera, dlg.CARRETERA_DIBUJADA)
        self.assertTrue(d.spn_carretera.isEnabled())
        self.assertGreater(d.ancho_carretera(), 0.0)

    def test_la_cuenta_avisa_de_que_las_calles_quitan_sitio(self):
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=45.0)
        limpio = d.lbl_cuenta.text()
        d.spn_calle_par.setValue(8.0)
        self.assertNotEqual(d.lbl_cuenta.text(), limpio)
        self.assertIn("calles", d.lbl_cuenta.text())
        self.assertIn("sembradas", d.lbl_cuenta.text())

    def test_la_carretera_de_capa_toma_la_linea_seleccionada(self):
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY

        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoTrazaCarretera

        capa = Capa(CAMPOS_TRAMOS, "vias", tipo_geom=1)
        f = Feature(capa.fields())
        f["id"] = "V1"
        f.setGeometry(Geometria.fromPolylineXY([PuntoXY(0.0, 0.0), PuntoXY(100.0, 50.0)]))
        capa.dataProvider().addFeatures([f])
        capa.seleccion = [f.id()]

        d = DialogoTrazaCarretera(None, [capa])
        d.chk_solo_seleccion.setChecked(False)
        self.assertEqual(d.traza(), [(0.0, 0.0), (100.0, 50.0)])

    def test_una_capa_sin_lineas_no_da_carretera(self):
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import CAMPOS_TRAMOS, Capa

        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoTrazaCarretera

        d = DialogoTrazaCarretera(None, [Capa(CAMPOS_TRAMOS, "vacia", tipo_geom=1)])
        d.chk_solo_seleccion.setChecked(False)
        self.assertIsNone(d.traza())

    def test_el_flujo_del_plugin_pasa_la_carretera_al_sectorizado(self):
        """Guardia de deriva: el cableado vive en plugin.py, que aquí no corre."""
        texto = _fuente_del_plugin()
        cuerpo = texto.split("def _ejecutar_sectorizado")[1].split("\n    def ")[0]
        self.assertIn("carretera=", cuerpo)
        self.assertIn("ancho_carretera=", cuerpo)
        self.assertIn("escribir_calles", texto)

    def test_cada_criterio_habilita_solo_sus_casillas(self):
        """Teclear 150 m en un cuadro que no se está usando es un desconcierto."""
        from agroft_hidraulica.core import sectorizar as sec
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=8.0)
        for criterio, activos in (
            (sec.POR_NUMERO, (True, False, False)),
            (sec.POR_SUPERFICIE, (False, True, False)),
            (sec.POR_SEPARACION, (False, False, True)),
        ):
            d._elegir(d.cmb_criterio, criterio)
            self.assertEqual(
                (d.spn_numero.isEnabled(), d.spn_area.isEnabled(), d.spn_sep_v.isEnabled()),
                activos,
                criterio,
            )

    def test_las_franjas_apagan_la_separacion_que_no_se_usa(self):
        from agroft_hidraulica.core import sectorizar as sec
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, area_ha=8.0)
        d._elegir(d.cmb_criterio, sec.POR_SEPARACION)
        d._elegir(d.cmb_modo, sec.FRANJAS_PARALELAS)
        self.assertTrue(d.spn_sep_v.isEnabled())
        self.assertFalse(d.spn_sep_u.isEnabled())


class TestSimbolosDelMapa(unittest.TestCase):
    """Los SVG que se pintan sobre la ortofoto, y su respaldo."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    def test_cada_tipo_de_nodo_del_modelo_tiene_simbolo(self):
        """Si se añade un tipo y se olvida el símbolo, el nodo sale como «otros»."""
        from agroft_hidraulica.core.red import TipoNodo
        from agroft_hidraulica.gis import resultados as res

        self.assertEqual(
            {t.value for t in TipoNodo} - set(res.SIMBOLOS_NODO), set()
        )

    def test_los_svg_que_nombra_la_tabla_existen_en_disco(self):
        from agroft_hidraulica.gis import resultados as res

        faltan = [
            s.svg for s in res.SIMBOLOS_NODO.values()
            if s.svg and not res.ruta_simbolo(s.svg)
        ]
        self.assertEqual(faltan, [], "faltan SVG en resources/simbolos")

    def test_la_bomba_y_la_valvula_tambien(self):
        from agroft_hidraulica.gis import resultados as res

        self.assertTrue(res.ruta_simbolo("bomba"))
        self.assertTrue(res.ruta_simbolo("valvula"))

    def test_un_svg_que_no_esta_no_devuelve_ruta(self):
        from agroft_hidraulica.gis import resultados as res

        self.assertEqual(res.ruta_simbolo("no_existe"), "")
        self.assertEqual(res.ruta_simbolo(""), "")

    def test_el_tanque_conserva_su_icono_en_las_capas_de_resultados(self):
        """Si se pintara por presión como un nodo más, el origen del agua se
        perdería entre los emisores justo cuando hay que localizarlo."""
        from agroft_hidraulica.gis import resultados as res

        for tipo in ("reservorio", "tanque", "bombeo", "valvula"):
            self.assertIn(tipo, res.TIPOS_ESPECIALES)
        self.assertNotIn("emisor", res.TIPOS_ESPECIALES)

    def test_los_svg_llevan_los_parametros_que_qgis_sustituye(self):
        """Sin `param(fill)` el símbolo no se puede recolorear desde el código."""
        from agroft_hidraulica.gis import resultados as res

        for nombre in ("reservorio", "tanque", "bomba", "valvula", "flecha"):
            texto = open(res.ruta_simbolo(nombre), encoding="utf-8").read()
            self.assertIn("param(outline)", texto, nombre)
            self.assertIn("param(outline-width)", texto, nombre)
        # el relleno solo lo llevan los que tienen lámina de agua
        for nombre in ("reservorio", "tanque"):
            self.assertIn(
                "param(fill)", open(res.ruta_simbolo(nombre), encoding="utf-8").read()
            )

    def test_la_leyenda_nombra_los_elementos_como_epanet(self):
        """Para que el plano y el .INP se puedan revisar en paralelo."""
        from agroft_hidraulica.gis import resultados as res

        etiquetas = {t: s.etiqueta for t, s in res.SIMBOLOS_NODO.items()}
        self.assertIn("Reservoir", etiquetas["reservorio"])
        self.assertIn("Tank", etiquetas["tanque"])
        self.assertIn("Junction", etiquetas["union"])

    def test_el_generador_de_simbolos_rehace_lo_que_hay_en_disco(self):
        """Los SVG del zip tienen que ser los que produce el script.

        Sin esta prueba, un retoque a mano en un SVG se perdería en la siguiente
        regeneración sin que nadie se enterara.
        """
        import tempfile

        from agroft_hidraulica.gis import resultados as res
        from agroft_hidraulica.resources import gen_simbolos

        with tempfile.TemporaryDirectory() as d:
            gen_simbolos.escribir(d)
            for nombre in gen_simbolos.SIMBOLOS:
                nuevo = open(os.path.join(d, f"{nombre}.svg"), encoding="utf-8").read()
                guardado = open(res.ruta_simbolo(nombre), encoding="utf-8").read()
                self.assertEqual(nuevo, guardado, f"{nombre}.svg está desactualizado")


# ---------------------------------------------------------------------------
# El cuadro flotante de la medida
# ---------------------------------------------------------------------------


class TestLineasDeMedida(unittest.TestCase):
    """Lo que dice el cuadro, comprobado con números."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    def _lineas(self, **kwargs):
        from agroft_hidraulica.gui.cuadro_medida import lineas_de_medida

        return lineas_de_medida(**kwargs)

    def test_lo_que_se_teclea_va_lo_primero(self):
        """Es lo que se está mirando: tiene que estar en la línea grande."""
        lineas = self._lineas(tecleado="125", largo=47.0)
        self.assertIn("125", lineas[0])
        self.assertNotIn("47", lineas[0])

    def test_sin_teclear_manda_la_medida_fija(self):
        lineas = self._lineas(fija=100.0, largo=47.0)
        self.assertIn("100", lineas[0])
        self.assertIn("fijos", lineas[0])

    def test_a_pulso_se_ve_lo_que_mide_el_segmento(self):
        lineas = self._lineas(largo=47.346)
        self.assertIn("47.35", lineas[0])
        self.assertIn("m", lineas[0])

    def test_el_azimut_solo_sale_cuando_hay_direccion(self):
        """Con el cursor encima del vértice anterior no hay ángulo que leer."""
        self.assertTrue(any("Azimut" in x for x in self._lineas(azimut=37.4, largo=10)))
        self.assertFalse(any("Azimut" in x for x in self._lineas(largo=0.0)))

    def test_el_total_solo_con_mas_de_un_tramo(self):
        """Con un solo tramo, el total y la longitud serían el mismo número."""
        self.assertFalse(any("Total" in x for x in self._lineas(largo=50.0, tramos=1)))
        con_total = self._lineas(largo=50.0, total=350.0, tramos=3)
        self.assertTrue(any("350" in x and "3 tramos" in x for x in con_total))

    def test_la_ayuda_cambia_con_lo_que_se_puede_hacer(self):
        self.assertIn("Esc", self._lineas(tecleado="12")[-1])
        self.assertIn("Ctrl", self._lineas(fija=100.0)[-1])
        self.assertIn("Teclee", self._lineas(largo=10.0)[-1])

    def test_los_millares_se_separan_con_espacio_y_no_con_coma(self):
        """Una coma entre millares se leería como decimal en castellano."""
        lineas = self._lineas(largo=1234.5)
        self.assertIn("1 234.50", lineas[0])


class TestCuadroMedida(unittest.TestCase):
    """El cuadro como widget: dónde se coloca y qué no hace."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    def _cuadro(self, ancho=800, alto=600):
        from qgis.PyQt.QtWidgets import QWidget

        from agroft_hidraulica.gui.cuadro_medida import CuadroMedida

        lienzo = QWidget()
        lienzo.resize(ancho, alto)
        return CuadroMedida(lienzo), lienzo

    def test_no_se_queda_con_datos_viejos(self):
        """Al pasar de tres líneas a dos, la de en medio no puede sobrevivir."""
        cuadro, _lienzo = self._cuadro()
        cuadro.poner(["120 m", "Azimut 37.0°", "Total 300 m en 3 tramos", "ayuda"])
        self.assertIn("Total", cuadro.texto())
        cuadro.poner(["120 m", "Azimut 37.0°", "ayuda"])
        self.assertNotIn("Total", cuadro.texto())

    def test_se_coloca_junto_al_cursor(self):
        from qgis.PyQt.QtCore import QPoint

        cuadro, _lienzo = self._cuadro()
        cuadro.poner(["120 m", "ayuda"])
        cuadro.colocar(QPoint(100, 100))
        self.assertGreater(cuadro.x(), 100)
        self.assertGreater(cuadro.y(), 100)

    def test_junto_al_borde_se_da_la_vuelta(self):
        """Dibujando hacia el borde, el cuadro quedaría medio cortado."""
        from qgis.PyQt.QtCore import QPoint

        cuadro, lienzo = self._cuadro(ancho=400, alto=300)
        cuadro.poner(["1 234.50 m", "Azimut 37.0°", "ayuda larga de teclas"])
        cuadro.colocar(QPoint(395, 295))
        self.assertLessEqual(cuadro.x() + cuadro.width(), lienzo.width())
        self.assertLessEqual(cuadro.y() + cuadro.height(), lienzo.height())
        self.assertGreaterEqual(cuadro.x(), 0)
        self.assertGreaterEqual(cuadro.y(), 0)

    def test_no_se_queda_con_el_teclado(self):
        """Si robara el foco, Esc y Retroceso dejarían de llegar al dibujo."""
        from agroft_hidraulica.gui import herramientas as h

        cuadro, _lienzo = self._cuadro()
        sin_foco = h.buscar_enum(h.Qt, "NoFocus")
        self.assertEqual(cuadro.focusPolicy(), sin_foco)

    def test_desmontarlo_lo_saca_del_lienzo(self):
        cuadro, lienzo = self._cuadro()
        self.assertIn(cuadro, lienzo.children())
        cuadro.desmontar()
        self.assertNotIn(cuadro, lienzo.children())


# ---------------------------------------------------------------------------
# La ventana de etiquetas
# ---------------------------------------------------------------------------


class TestVentanaEtiquetas(unittest.TestCase):
    """Las casillas, lo que devuelven y lo que viene marcado."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    def _ventana(self, opciones=None):
        from agroft_hidraulica.gui.dialogo_etiquetas import DialogoEtiquetas

        return DialogoEtiquetas(None, opciones)

    def test_viene_marcado_lo_que_se_revisa_primero(self):
        d = self._ventana()
        self.assertTrue(d.chk_tramos["q_ls"].isChecked())
        self.assertTrue(d.chk_tramos["v_ms"].isChecked())
        self.assertTrue(d.chk_nodos["presion"].isChecked())
        self.assertFalse(d.chk_nodos["cota"].isChecked())
        self.assertAlmostEqual(d.spn_tamano.value(), 7.0)
        self.assertTrue(d.chk_halo.isChecked())
        self.assertTrue(d.chk_flechas.isChecked())

    def test_hay_una_casilla_por_campo_del_catalogo(self):
        from agroft_hidraulica.core import etiquetas as et

        d = self._ventana()
        self.assertEqual(set(d.chk_tramos), {c.clave for c in et.CAMPOS_TRAMO})
        self.assertEqual(set(d.chk_nodos), {c.clave for c in et.CAMPOS_NODO})

    def test_devuelve_lo_que_se_marca(self):
        d = self._ventana()
        d.chk_tramos["q_ls"].setChecked(False)
        d.chk_tramos["longitud"].setChecked(True)
        d.chk_nodos["cota"].setChecked(True)
        d.spn_tamano.setValue(9.0)
        d.chk_halo.setChecked(False)
        opciones = d.opciones()
        self.assertNotIn("q_ls", opciones.tramos)
        self.assertIn("longitud", opciones.tramos)
        self.assertIn("cota", opciones.nodos)
        self.assertAlmostEqual(opciones.tamano, 9.0)
        self.assertFalse(opciones.halo)

    def test_abre_con_lo_que_ya_estaba_puesto(self):
        from agroft_hidraulica.core import etiquetas as et

        d = self._ventana(et.Opciones(nodos=("carga",), tramos=(), flechas=False))
        self.assertTrue(d.chk_nodos["carga"].isChecked())
        self.assertFalse(d.chk_nodos["presion"].isChecked())
        self.assertFalse(d.chk_tramos["q_ls"].isChecked())
        self.assertFalse(d.chk_flechas.isChecked())

    def test_ensena_la_expresion_y_se_actualiza(self):
        """Poder copiarla al editor de QGIS es lo que permite afinarla."""
        d = self._ventana()
        self.assertIn("format_number", d.lbl_expresion.text())
        d.chk_tramos["q_ls"].setChecked(False)
        d.chk_tramos["v_ms"].setChecked(False)
        self.assertIn("sin etiquetas", d.lbl_expresion.text())

    def test_el_tamano_no_deja_teclear_un_absurdo(self):
        from agroft_hidraulica.core import etiquetas as et

        d = self._ventana()
        d.spn_tamano.setValue(0.5)
        self.assertGreaterEqual(d.opciones().tamano, et.TAMANO_MIN)
        d.spn_tamano.setValue(500.0)
        self.assertLessEqual(d.opciones().tamano, et.TAMANO_MAX)
        self.assertFalse(d.opciones().problemas())

    def test_la_barra_la_ofrece_en_el_menu_de_analisis(self):
        from agroft_hidraulica.gui import barra as barra_mod

        accion = barra_mod.POR_CLAVE["etiquetas"]
        self.assertEqual(accion.grupo, "salidas")
        self.assertFalse(accion.herramienta)
        self.assertTrue(os.path.exists(barra_mod.ruta_icono(accion.icono)))


class TestFlujoDeEtiquetasEnElPlugin(unittest.TestCase):
    """El botón, la ventana y lo que el plugin hace con la respuesta."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        modulo = _modulo_plugin()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica
        cls.modulo = modulo

    def setUp(self):
        from agroft_hidraulica.core import etiquetas as et

        self.et = et
        self.guardadas = []
        self.aplicadas = []
        self.publicado = []
        self.originales = {
            "dialogo": self.modulo.DialogoEtiquetas,
            "guardar": self.modulo.almacen_mod.guardar_etiquetas,
            "cargar": self.modulo.almacen_mod.cargar_etiquetas,
            "aplicar": self.modulo.grupo_mod.aplicar_etiquetas,
            "buscar": self.modulo.grupo_mod.buscar_grupo,
            "publicar": self.modulo.grupo_mod.publicar,
        }
        self.modulo.almacen_mod.guardar_etiquetas = lambda o: (
            self.guardadas.append(o) or (True, "guardado")
        )
        self.modulo.almacen_mod.cargar_etiquetas = lambda: et.Opciones(
            nodos=("cota",), tramos=("id",), tamano=8.0
        )
        self.modulo.grupo_mod.aplicar_etiquetas = lambda o, c=None: (
            self.aplicadas.append(o) or (3, ["hecho"])
        )
        self.modulo.grupo_mod.publicar = lambda n, t, *a, **k: (
            self.publicado.append(k.get("etiquetas")) or (5, ["publicado"])
        )

    def tearDown(self):
        self.modulo.DialogoEtiquetas = self.originales["dialogo"]
        self.modulo.almacen_mod.guardar_etiquetas = self.originales["guardar"]
        self.modulo.almacen_mod.cargar_etiquetas = self.originales["cargar"]
        self.modulo.grupo_mod.aplicar_etiquetas = self.originales["aplicar"]
        self.modulo.grupo_mod.buscar_grupo = self.originales["buscar"]
        self.modulo.grupo_mod.publicar = self.originales["publicar"]

    def _ventana_falsa(self, opciones, aceptar=True):
        class Ventana:
            def __init__(self, *_a, **_k):
                pass

            def exec(self):
                return 1 if aceptar else 0

            def opciones(self):
                return opciones

        self.modulo.DialogoEtiquetas = Ventana

    def _plugin(self, con_grupo=True):
        self.modulo.grupo_mod.buscar_grupo = lambda *_a, **_k: (
            "un grupo" if con_grupo else None
        )
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        return plugin

    def test_las_preferencias_se_leen_del_perfil_una_sola_vez(self):
        plugin = self._plugin()
        try:
            self.assertEqual(plugin.opciones_etiquetas().nodos, ("cota",))
            # se cachean: leer el archivo en cada dibujo sería absurdo
            self.modulo.almacen_mod.cargar_etiquetas = lambda: None
            self.assertEqual(plugin.opciones_etiquetas().nodos, ("cota",))
        finally:
            plugin.unload()

    def test_aceptar_guarda_y_aplica_sin_republicar(self):
        elegidas = self.et.Opciones(nodos=("carga",), tramos=("v_ms",), tamano=6.0)
        self._ventana_falsa(elegidas)
        plugin = self._plugin(con_grupo=True)
        try:
            plugin.configurar_etiquetas()
            self.assertEqual(self.aplicadas, [elegidas])
            self.assertEqual(self.guardadas, [elegidas])
            self.assertEqual(self.publicado, [])
            self.assertEqual(plugin.opciones_etiquetas(), elegidas)
            # y el panel enseña lo que quedó puesto, sin volver a abrir nada
            resumen = plugin.panel.lbl_etiquetas.text()
            self.assertIn("Velocidad", resumen)
            self.assertIn("Carga", resumen)
        finally:
            plugin.unload()

    def test_sin_grupo_publicado_se_publica(self):
        """Quien pide etiquetas sin haber publicado quiere ver el grupo."""
        elegidas = self.et.Opciones(tramos=("hf_m",))
        self._ventana_falsa(elegidas)
        plugin = self._plugin(con_grupo=False)
        try:
            plugin.capa_nodos = object()
            plugin.capa_tramos = object()
            plugin._asegurar_capas = lambda *a, **k: True
            plugin.configurar_etiquetas()
            self.assertEqual(self.publicado, [elegidas])
            self.assertEqual(self.aplicadas, [])
        finally:
            plugin.unload()

    def test_cancelar_no_toca_nada(self):
        self._ventana_falsa(self.et.Opciones(tramos=()), aceptar=False)
        plugin = self._plugin()
        try:
            plugin.configurar_etiquetas()
            self.assertEqual(self.guardadas, [])
            self.assertEqual(self.aplicadas, [])
            self.assertEqual(plugin.opciones_etiquetas().nodos, ("cota",))
        finally:
            plugin.unload()

    def test_una_eleccion_imposible_se_rechaza_antes_de_guardarla(self):
        self._ventana_falsa(self.et.Opciones(tamano=99.0))
        plugin = self._plugin()
        try:
            plugin.configurar_etiquetas()
            self.assertEqual(self.guardadas, [])
            self.assertEqual(self.aplicadas, [])
        finally:
            plugin.unload()

    # --- la puerta del panel -------------------------------------------

    def test_el_panel_tiene_el_grupo_y_esta_cableado(self):
        """Se pidieron «en la pestaña de análisis», y ahí es donde se buscan."""
        plugin = self._plugin()
        try:
            panel = plugin.panel
            self.assertTrue(panel.btn_etiquetas.isEnabled())
            self.assertTrue(panel.chk_flechas.isChecked())
            # el perfil simulado de esta prueba trae cota e identificador
            self.assertIn("Cota", panel.lbl_etiquetas.text())
        finally:
            plugin.unload()

    def test_el_boton_del_panel_abre_la_misma_ventana(self):
        elegidas = self.et.Opciones(tramos=("j_mkm",))
        self._ventana_falsa(elegidas)
        plugin = self._plugin()
        try:
            plugin.panel.btn_etiquetas.click()
            self.assertEqual(self.aplicadas, [elegidas])
        finally:
            plugin.unload()

    def test_la_casilla_del_panel_enciende_las_flechas_al_momento(self):
        """Es lo que más se enciende y se apaga: no puede costar una ventana."""
        plugin = self._plugin()
        try:
            plugin.panel.chk_flechas.setChecked(False)
            self.assertEqual(len(self.aplicadas), 1)
            self.assertFalse(self.aplicadas[-1].flechas)
            # y lo demás no se toca
            self.assertEqual(self.aplicadas[-1].nodos, ("cota",))
            plugin.panel.chk_flechas.setChecked(True)
            self.assertTrue(self.aplicadas[-1].flechas)
        finally:
            plugin.unload()

    def test_reflejar_lo_puesto_en_el_panel_no_reaplica_nada(self):
        """Si la casilla reemitiera al ponerla, cada cambio se aplicaría dos veces."""
        plugin = self._plugin()
        try:
            plugin.panel.mostrar_etiquetas(self.et.Opciones(flechas=False))
            self.assertFalse(plugin.panel.chk_flechas.isChecked())
            self.assertEqual(self.aplicadas, [])
        finally:
            plugin.unload()

    def test_el_resumen_del_panel_dice_lo_que_hay_puesto(self):
        plugin = self._plugin()
        try:
            plugin.panel.mostrar_etiquetas(
                self.et.Opciones(nodos=("carga",), tramos=("longitud",), flechas=False)
            )
            texto = plugin.panel.lbl_etiquetas.text()
            self.assertIn("Longitud", texto)
            self.assertIn("Carga", texto)
            self.assertNotIn("flechas", texto)
        finally:
            plugin.unload()


# ---------------------------------------------------------------------------
# Dibujo con longitud fija: replanteo sobre el plano
# ---------------------------------------------------------------------------


class TestLongitudFija(unittest.TestCase):
    """La tubería de conducción dibujada a medida exacta.

    Lo que se prueba aquí no es la cuenta —eso está en el núcleo— sino el
    cableado: que la herramienta lea la longitud del panel, que Ctrl la libere y
    que Mayús ajuste la dirección.
    """

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def _herramienta(self, plugin, longitud):
        from agroft_hidraulica.gui import herramientas as h

        class Config:
            longitud_fija = longitud
            tipo = None

        return h.HerramientaTuberia(plugin.canvas, lambda: Config(), lambda _c: None)

    @staticmethod
    def _evento(mayus=False, ctrl=False):
        from agroft_hidraulica.gui import herramientas as h

        marcas = h.buscar_enum(h.Qt, "NoModifier")
        if mayus:
            marcas = marcas | h.buscar_enum(h.Qt, "ShiftModifier")
        if ctrl:
            marcas = marcas | h.buscar_enum(h.Qt, "ControlModifier")

        class Evento:
            def pos(self):
                return None

            def modifiers(self):
                return marcas

        return Evento()

    def _preparar(self, plugin, longitud, destino, origen=(0.0, 0.0)):
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import PuntoXY

        herramienta = self._herramienta(plugin, longitud)
        herramienta.puntos = [PuntoXY(*origen)]
        herramienta.enganche_local = None
        herramienta.toMapCoordinates = lambda _pos: PuntoXY(*destino)
        return herramienta

    def test_el_vertice_cae_a_la_longitud_del_panel(self):
        from agroft_hidraulica.core import geometria as geo

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._preparar(plugin, 100.0, (37.0, 12.0))
            p = t.punto_enganchado(self._evento())
            self.assertAlmostEqual(
                geo.distancia((0.0, 0.0), (p.x(), p.y())), 100.0, places=6
            )
            self.assertAlmostEqual(
                geo.azimut_norte((0.0, 0.0), (p.x(), p.y())),
                geo.azimut_norte((0.0, 0.0), (37.0, 12.0)),
                places=6,
            )
        finally:
            plugin.unload()

    def test_sin_longitud_en_el_panel_se_dibuja_a_pulso(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._preparar(plugin, 0.0, (37.0, 12.0))
            p = t.punto_enganchado(self._evento())
            self.assertAlmostEqual(p.x(), 37.0)
            self.assertAlmostEqual(p.y(), 12.0)
        finally:
            plugin.unload()

    def test_control_libera_el_vertice(self):
        """Hace falta para cerrar en un nodo que ya existe.

        Un hidrante casi nunca cae a una distancia redonda del vértice anterior,
        y sin escape la conducción no se podría conectar.
        """
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._preparar(plugin, 100.0, (37.0, 12.0))
            p = t.punto_enganchado(self._evento(ctrl=True))
            self.assertAlmostEqual(p.x(), 37.0)
            self.assertAlmostEqual(p.y(), 12.0)
        finally:
            plugin.unload()

    def test_mayusculas_ajusta_la_direccion_sin_soltar_la_longitud(self):
        """El destino va a 50.2°: sin Mayús se respeta, con Mayús cae a 45.

        La dirección de prueba no puede ser ya un múltiplo de 15: con el cursor
        a 45° exactos, quitar el ajuste no cambiaría el resultado y la prueba
        pasaría igual.
        """
        from agroft_hidraulica.core import geometria as geo

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._preparar(plugin, 100.0, (60.0, 50.0))
            libre = t.punto_enganchado(self._evento())
            self.assertAlmostEqual(
                geo.azimut_norte((0.0, 0.0), (libre.x(), libre.y())), 50.194, places=3
            )
            p = t.punto_enganchado(self._evento(mayus=True))
            self.assertAlmostEqual(
                geo.azimut_norte((0.0, 0.0), (p.x(), p.y())), 45.0, places=6
            )
            self.assertAlmostEqual(
                geo.distancia((0.0, 0.0), (p.x(), p.y())), 100.0, places=6
            )
        finally:
            plugin.unload()

    def test_el_primer_vertice_es_libre(self):
        """Es el que ancla la conducción a la fuente: ahí manda el enganche."""
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import PuntoXY

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin, 100.0)
            t.puntos = []
            t.enganche_local = None
            t.toMapCoordinates = lambda _pos: PuntoXY(812345.0, 9234567.0)
            p = t.punto_enganchado(self._evento())
            self.assertAlmostEqual(p.x(), 812345.0)
            self.assertAlmostEqual(p.y(), 9234567.0)
        finally:
            plugin.unload()

    def test_la_barra_de_estado_dice_lo_que_esta_restringido(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._preparar(plugin, 100.0, (37.0, 12.0))
            texto = t.mensaje_estado(100.0)
            self.assertIn("100 m", texto)
            self.assertIn("Ctrl", texto)
            self.assertIn("Mayús", texto)
            libre = self._preparar(plugin, 0.0, (37.0, 12.0))
            self.assertNotIn("Ctrl", libre.mensaje_estado(40.0))
        finally:
            plugin.unload()

    def test_el_panel_entrega_la_longitud_en_la_configuracion(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.panel.spn_longitud_fija.setValue(120.0)
            self.assertAlmostEqual(plugin.panel.config_tuberia().longitud_fija, 120.0)
            plugin.panel.spn_longitud_fija.setValue(0.0)
            self.assertAlmostEqual(plugin.panel.config_tuberia().longitud_fija, 0.0)
        finally:
            plugin.unload()

    def test_solo_la_conduccion_la_restringe(self):
        """El lateral no: su medida sale de la separación de emisores.

        El sector sí, desde la 0.36: su lindero se replantea con cinta y azimut.
        """
        from agroft_hidraulica.gui import herramientas as h

        self.assertTrue(issubclass(h.HerramientaTuberia, h.MezclaLongitudFija))
        self.assertTrue(issubclass(h.HerramientaSector, h.MezclaLongitudFija))
        for clase in (h.HerramientaLateral, h.HerramientaPortalateral):
            self.assertFalse(issubclass(clase, h.MezclaLongitudFija), clase.__name__)

    def test_el_panel_lo_ofrece_en_su_propio_grupo_de_la_pestana_dibujo(self):
        """Enterrado al final del grupo de la conducción no lo encontraba nadie."""
        from qgis.PyQt.QtWidgets import QGroupBox

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            grupo = plugin.panel.spn_longitud_fija.parent()
            while grupo is not None and not isinstance(grupo, QGroupBox):
                grupo = grupo.parent()
            self.assertIsNotNone(grupo, "el control no está dentro de ningún grupo")
            self.assertIn("CAD", grupo.title())
        finally:
            plugin.unload()


class TestDistanciaTecleada(unittest.TestCase):
    """Teclear los metros sobre el mapa, como en un CAD.

    Es la forma de trabajar de quien viene de AutoCAD: se apunta la dirección
    con el ratón, se escribe la distancia y se pulsa Intro.
    """

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    @staticmethod
    def _tecla(texto="", clave=None):
        from agroft_hidraulica.gui import herramientas as h

        valor = clave if clave is not None else -1

        class Tecla:
            def text(self):
                return texto

            def key(self):
                return valor

            def modifiers(self):
                return h.buscar_enum(h.Qt, "NoModifier")

        return Tecla()

    def _intro(self):
        from agroft_hidraulica.gui import herramientas as h

        return self._tecla("\r", h.TECLA_ENTER)

    def _herramienta(self, plugin, longitud_panel=0.0, cursor=(60.0, 50.0),
                     origen=(0.0, 0.0)):
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import PuntoXY

        from agroft_hidraulica.gui import herramientas as h

        class Config:
            longitud_fija = longitud_panel
            tipo = None

        t = h.HerramientaTuberia(plugin.canvas, lambda: Config(), lambda _c: None)
        t.enganche_local = None
        t.toMapCoordinates = lambda _pos: PuntoXY(*cursor)
        t.puntos = [PuntoXY(*origen)]
        t.banda.addPoint(PuntoXY(*origen), True)
        # el cursor se registra al moverse, que es de donde sale la dirección
        t.punto_enganchado(self._mover())
        return t

    @staticmethod
    def _mover():
        from agroft_hidraulica.gui import herramientas as h

        class Evento:
            def pos(self):
                return None

            def modifiers(self):
                return h.buscar_enum(h.Qt, "NoModifier")

        return Evento()

    def test_teclear_e_intro_clava_el_vertice_a_esa_distancia(self):
        from agroft_hidraulica.core import geometria as geo

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin)
            for cifra in "125":
                t.keyPressEvent(self._tecla(cifra))
            self.assertEqual(len(t.puntos), 1)
            t.keyPressEvent(self._intro())
            self.assertEqual(len(t.puntos), 2)
            nuevo = (t.puntos[-1].x(), t.puntos[-1].y())
            self.assertAlmostEqual(geo.distancia((0.0, 0.0), nuevo), 125.0, places=6)
            # y en la dirección en la que estaba el cursor
            self.assertAlmostEqual(
                geo.azimut_norte((0.0, 0.0), nuevo),
                geo.azimut_norte((0.0, 0.0), (60.0, 50.0)),
                places=6,
            )
        finally:
            plugin.unload()

    def test_admite_decimales_con_coma_y_con_punto(self):
        from agroft_hidraulica.core import geometria as geo

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            for teclas in ("12,5", "12.5"):
                t = self._herramienta(plugin)
                for cifra in teclas:
                    t.keyPressEvent(self._tecla(cifra))
                t.keyPressEvent(self._intro())
                nuevo = (t.puntos[-1].x(), t.puntos[-1].y())
                self.assertAlmostEqual(
                    geo.distancia((0.0, 0.0), nuevo), 12.5, places=6, msg=teclas
                )
        finally:
            plugin.unload()

    def test_la_medida_tecleada_se_queda_para_los_clics_siguientes(self):
        from agroft_hidraulica.core import geometria as geo

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin)
            for cifra in "100":
                t.keyPressEvent(self._tecla(cifra))
            t.keyPressEvent(self._intro())
            p = t.punto_enganchado(self._mover())
            anterior = (t.puntos[-1].x(), t.puntos[-1].y())
            self.assertAlmostEqual(
                geo.distancia(anterior, (p.x(), p.y())), 100.0, places=6
            )
        finally:
            plugin.unload()

    def test_lo_tecleado_manda_sobre_el_panel(self):
        from agroft_hidraulica.core import geometria as geo

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin, longitud_panel=50.0)
            for cifra in "200":
                t.keyPressEvent(self._tecla(cifra))
            t.keyPressEvent(self._intro())
            nuevo = (t.puntos[-1].x(), t.puntos[-1].y())
            self.assertAlmostEqual(geo.distancia((0.0, 0.0), nuevo), 200.0, places=6)
        finally:
            plugin.unload()

    def test_teclear_cero_suelta_la_medida_sin_tocar_el_panel(self):
        """Es el escape rápido: se vuelve a dibujar a pulso y no se clava nada."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin, longitud_panel=80.0)
            t.keyPressEvent(self._tecla("0"))
            t.keyPressEvent(self._intro())
            self.assertEqual(len(t.puntos), 1, "con 0 no se clava ningún vértice")
            p = t.punto_enganchado(self._mover())
            self.assertAlmostEqual(p.x(), 60.0)
            self.assertAlmostEqual(p.y(), 50.0)
        finally:
            plugin.unload()

    def test_retroceso_borra_cifras_y_no_vertices(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            from agroft_hidraulica.gui import herramientas as h

            t = self._herramienta(plugin)
            for cifra in "159":
                t.keyPressEvent(self._tecla(cifra))
            t.keyPressEvent(self._tecla("\b", h.TECLA_RETROCESO))
            self.assertEqual(len(t.puntos), 1, "se borró un vértice, no una cifra")
            t.keyPressEvent(self._intro())
            from agroft_hidraulica.core import geometria as geo

            nuevo = (t.puntos[-1].x(), t.puntos[-1].y())
            self.assertAlmostEqual(geo.distancia((0.0, 0.0), nuevo), 15.0, places=6)
        finally:
            plugin.unload()

    def test_esc_con_algo_tecleado_descarta_solo_lo_tecleado(self):
        """Perder el trazo entero por borrar una cifra sería intolerable."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            from agroft_hidraulica.gui import herramientas as h

            cancelado = []
            t = self._herramienta(plugin)
            t.cancelada.connect(lambda: cancelado.append(True))
            for cifra in "75":
                t.keyPressEvent(self._tecla(cifra))
            t.keyPressEvent(self._tecla("\x1b", h.TECLA_ESC))
            self.assertEqual(cancelado, [])
            self.assertEqual(len(t.puntos), 1)
            # sin nada tecleado, Esc vuelve a cancelar el dibujo
            t.keyPressEvent(self._tecla("\x1b", h.TECLA_ESC))
            self.assertEqual(cancelado, [True])
        finally:
            plugin.unload()

    def test_intro_sin_nada_tecleado_termina_el_trazo(self):
        """Era el atajo de siempre para cerrar la línea: no puede desaparecer."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            from dobles_qgis import PuntoXY

            capturado = []
            t = self._herramienta(plugin)
            t.capturada.connect(lambda c: capturado.append(c))
            t.agregar_vertice(PuntoXY(10.0, 0.0))
            t.keyPressEvent(self._intro())
            self.assertEqual(len(capturado), 1)
            self.assertEqual(len(capturado[0]), 2)
        finally:
            plugin.unload()

    def test_al_terminar_se_olvida_lo_tecleado(self):
        """El siguiente trazo vuelve a mandarlo el panel, que es lo que se ve."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin, longitud_panel=0.0)
            for cifra in "300":
                t.keyPressEvent(self._tecla(cifra))
            t.keyPressEvent(self._intro())
            self.assertAlmostEqual(t.longitud_fija(), 300.0)
            t.limpiar()
            self.assertAlmostEqual(t.longitud_fija(), 0.0)
        finally:
            plugin.unload()

    def test_la_barra_de_estado_va_diciendo_lo_que_se_teclea(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin)
            for cifra in "45":
                t.keyPressEvent(self._tecla(cifra))
            texto = t.mensaje_estado(0.0)
            self.assertIn("45", texto)
            self.assertIn("Intro", texto)
        finally:
            plugin.unload()

    def test_el_cuadro_flotante_ensena_lo_que_se_teclea(self):
        """Es la entrada dinámica: el número se lee donde está mirando el ojo."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin)
            t.canvasMoveEvent(self._mover())
            cuadro = t.cuadro()
            self.assertIsNotNone(cuadro)
            # `isVisible()` sería False siempre: el lienzo de la prueba nunca se
            # llega a mostrar. Lo que importa es que el cuadro no esté oculto
            self.assertFalse(cuadro.isHidden())
            for cifra in "125":
                t.keyPressEvent(self._tecla(cifra))
            self.assertIn("125", cuadro.texto())
            self.assertIn("Intro", cuadro.texto())
        finally:
            plugin.unload()

    def test_al_activarla_el_teclado_va_al_lienzo(self):
        """Con el foco en el panel, teclear sobre el mapa no haría nada."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            pedidos = []
            plugin.canvas.setFocus = lambda *a, **k: pedidos.append(True)
            t = self._herramienta(plugin)
            t.activate()
            self.assertTrue(pedidos, "la herramienta no reclamó el foco del lienzo")
        finally:
            plugin.unload()

    def test_el_cuadro_lee_el_azimut_del_segmento_en_curso(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin, cursor=(60.0, 50.0))
            t.canvasMoveEvent(self._mover())
            self.assertIn("50.2", t.cuadro().texto())
        finally:
            plugin.unload()

    def test_con_el_cursor_sobre_el_vertice_no_hay_azimut_que_ensenar(self):
        """Sin dirección, un azimut sería un número inventado: 0° hacia el norte."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin, cursor=(0.0, 0.0))
            t.canvasMoveEvent(self._mover())
            self.assertNotIn("Azimut", t.cuadro().texto())
        finally:
            plugin.unload()

    def test_el_cuadro_suma_los_tramos_ya_puestos(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            from dobles_qgis import PuntoXY

            t = self._herramienta(plugin, cursor=(0.0, 300.0))
            t.agregar_vertice(PuntoXY(0.0, 100.0))
            t.canvasMoveEvent(self._mover())
            texto = t.cuadro().texto()
            self.assertIn("Total", texto)
            self.assertIn("300.00", texto)
            self.assertIn("2 tramos", texto)
        finally:
            plugin.unload()

    def test_al_terminar_el_trazo_el_cuadro_se_esconde(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin)
            t.canvasMoveEvent(self._mover())
            cuadro = t.cuadro()
            self.assertFalse(cuadro.isHidden())
            t.limpiar()
            self.assertTrue(cuadro.isHidden())
        finally:
            plugin.unload()

    def test_al_soltar_la_herramienta_el_cuadro_se_va_con_ella(self):
        """Un cuadro huérfano encima del mapa no se podría cerrar de ninguna forma."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            t = self._herramienta(plugin)
            t.canvasMoveEvent(self._mover())
            cuadro = t.cuadro()
            t.deactivate()
            self.assertNotIn(cuadro, plugin.canvas.children())
        finally:
            plugin.unload()

    def test_sin_haber_movido_el_cursor_no_se_inventa_un_vertice(self):
        """Antes del primer movimiento no hay dirección que seguir."""
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            from dobles_qgis import PuntoXY

            from agroft_hidraulica.gui import herramientas as h

            class Config:
                longitud_fija = 0.0
                tipo = None

            t = h.HerramientaTuberia(plugin.canvas, lambda: Config(), lambda _c: None)
            t.enganche_local = None
            t.puntos = [PuntoXY(0.0, 0.0)]
            for cifra in "100":
                t.keyPressEvent(self._tecla(cifra))
            t.keyPressEvent(self._intro())
            self.assertEqual(len(t.puntos), 1)
            self.assertAlmostEqual(t.longitud_fija(), 100.0)
        finally:
            plugin.unload()


# ---------------------------------------------------------------------------
# Grosor de línea: las expresiones que QGIS evalúa por cada tramo
# ---------------------------------------------------------------------------


class _Nulo:
    """Un NULL de QGIS: cualquier operación aritmética con él sigue siendo NULL."""

    def __truediv__(self, otro):
        return self

    def __rtruediv__(self, otro):
        return self

    def __abs__(self):
        return self


def _evaluar_qgis(expresion, **campos):
    """Evalúa una expresión de QGIS con la semántica documentada de sus funciones.

    No se le pregunta al código del plugin cuánto mide la línea: se toma la
    cadena que se le entrega a QGIS y se evalúa aparte, con `scale_linear`
    escrito según su documentación —interpolación lineal ACOTADA al dominio— y
    `coalesce` según la suya. Así las cifras que se comprueban abajo no salen de
    la misma cuenta que se quiere verificar.
    """

    def scale_linear(v, dmin, dmax, tmin, tmax):
        if isinstance(v, _Nulo):
            return None
        v = min(max(v, dmin), dmax)
        return tmin + (v - dmin) * (tmax - tmin) / (dmax - dmin)

    def coalesce(*valores):
        for v in valores:
            if v is not None and not isinstance(v, _Nulo):
                return v
        return None

    fuente = expresion
    for campo, valor in campos.items():
        fuente = fuente.replace(f'"{campo}"', f"__{campo}")
    def maximum(v):
        # El agregado de QGIS recorre la capa; aquí la capa tiene un solo tramo,
        # que es bastante para comprobar el camino del NULL.
        return v

    entorno = {
        "scale_linear": scale_linear,
        "coalesce": coalesce,
        "abs": abs,
        "maximum": maximum,
    }
    entorno.update({f"__{k}": v for k, v in campos.items()})
    return eval(fuente, entorno)                                   # noqa: S307


class TestGrosorDeLinea(unittest.TestCase):
    """El ancho de línea por diámetro, tal como se ve en el plano.

    El diámetro se divide entre 3 dentro de la expresión. Tiene dos efectos, y
    los dos se comprueban aquí: las líneas adelgazan, y el dominio 10..300 pasa
    a cubrir hasta 900 mm, así que los diámetros grandes del catálogo dejan de
    quedar todos pegados al grosor máximo.
    """

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    def _ancho(self, di_mm):
        from agroft_hidraulica.gis import resultados as res

        return _evaluar_qgis(res.EXPR_ANCHO_DIAMETRO, di_mm=di_mm)

    def test_el_grosor_de_un_diametro_concreto(self):
        """Cifras a mano: 0.3 + (di/3 − 10)·2.7/290 acotado al dominio."""
        self.assertAlmostEqual(self._ancho(63.0), 0.40241, places=4)
        self.assertAlmostEqual(self._ancho(110.0), 0.54828, places=4)
        self.assertAlmostEqual(self._ancho(300.0), 1.13793, places=4)

    def test_ninguna_tuberia_del_catalogo_llega_a_engordar_el_plano(self):
        """Sin la división, todo lo que pase de 300 mm sale a 3 mm de grosor.

        Es el motivo del cambio: 3 mm de línea sobre una ortofoto tapa la
        parcela que hay debajo.
        """
        from agroft_hidraulica.core.catalogo import catalogo_por_defecto

        anchos = [self._ancho(t.di_mm) for t in catalogo_por_defecto().tuberias]
        self.assertLess(max(anchos), 1.7)

    def test_los_diametros_grandes_se_distinguen_entre_si(self):
        """Con el diámetro en bruto, 315, 400 y 475 mm salían iguales.

        Justo en la matriz, que es donde interesa ver por dónde va el grueso del
        caudal, el grosor dejaba de decir nada.
        """
        from agroft_hidraulica.core.catalogo import catalogo_por_defecto

        grandes = sorted(
            {round(t.di_mm, 1) for t in catalogo_por_defecto().tuberias
             if t.di_mm > 300.0}
        )
        self.assertGreater(len(grandes), 3, "el catálogo debería llegar más allá")
        anchos = [round(self._ancho(d), 4) for d in grandes]
        self.assertEqual(len(set(anchos)), len(anchos), "grosores repetidos")

    def test_a_mas_diametro_nunca_menos_grosor(self):
        from agroft_hidraulica.core.catalogo import catalogo_por_defecto

        diametros = sorted({round(t.di_mm, 1) for t in catalogo_por_defecto().tuberias})
        anchos = [self._ancho(d) for d in diametros]
        self.assertEqual(anchos, sorted(anchos))

    def test_un_tramo_sin_diametro_sigue_viendose(self):
        """Una propiedad definida por datos que devuelve NULL pinta grosor cero.

        Una válvula no lleva diámetro interior, y sin el `coalesce` desaparecería
        del plano.
        """
        self.assertAlmostEqual(self._ancho(_Nulo()), 0.5)

    def test_el_caudal_tambien_tiene_su_red_de_seguridad(self):
        from agroft_hidraulica.gis import resultados as res

        self.assertAlmostEqual(
            _evaluar_qgis(res.EXPR_ANCHO_CAUDAL, q_ls=_Nulo()), 0.4
        )

    def test_las_expresiones_son_las_que_se_le_pasan_a_qgis(self):
        """El estilo tiene que usar la constante, no una copia suya en el código."""
        from agroft_hidraulica.gis import resultados as res

        fuente = open(res.__file__, encoding="utf-8").read()
        self.assertEqual(fuente.count('scale_linear("di_mm"'), 1)
        self.assertIn("QgsProperty.fromExpression(EXPR_ANCHO_DIAMETRO)", fuente)
        self.assertIn("QgsProperty.fromExpression(EXPR_ANCHO_CAUDAL)", fuente)


# ---------------------------------------------------------------------------
# Ventanas del tanque y de la válvula
# ---------------------------------------------------------------------------


class TestVentanasDeElementos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    def test_el_tanque_ensena_el_volumen_util_calculado(self):
        from agroft_hidraulica.core.red import Tanque
        from agroft_hidraulica.gui.dialogo_elementos import DialogoTanque

        d = DialogoTanque(None, Tanque(nivel_min=0.5, nivel_max=6.0, diametro=8.0))
        try:
            self.assertIn("276.5 m³", d.lbl_volumen.text())
            self.assertEqual(d.lbl_aviso.text(), "")
            # el nivel inicial es el que trae por defecto, 3 m: bajando el
            # máximo a 2 se queda fuera de la franja
            d.spn_max.setValue(2.0)
            self.assertIn("inicial", d.lbl_aviso.text())
        finally:
            d.deleteLater()

    def test_el_tanque_devuelve_lo_que_se_teclea(self):
        from agroft_hidraulica.gui.dialogo_elementos import DialogoTanque

        d = DialogoTanque(None)
        try:
            d.spn_ini.setValue(2.5)
            d.spn_diam.setValue(10.0)
            t = d.tanque()
            self.assertAlmostEqual(t.nivel_inicial, 2.5)
            self.assertAlmostEqual(t.diametro, 10.0)
        finally:
            d.deleteLater()

    def test_la_lista_usa_los_nombres_en_castellano_en_el_orden_de_epanet(self):
        from agroft_hidraulica.gui.dialogo_elementos import DialogoValvula

        d = DialogoValvula(None)
        try:
            textos = [d.cmb_tipo.itemText(i) for i in range(d.cmb_tipo.count())]
            self.assertEqual(textos, [
                "PRV (Válvula Reductora de Presión)",
                "PSV (Válvula de Mantenimiento de Presión)",
                "FCV (Válvula de Control de Caudal)",
                "PBV (Válvula Rompedora de Presión)",
                "TCV (Válvula de Regulación por Estrangulamiento)",
                "GPV (Válvula de Propósito General)",
                "PCV (Válvula de Control Posicional)",
            ])
        finally:
            d.deleteLater()

    def test_la_consigna_cambia_de_unidad_con_el_tipo(self):
        """Poner «m» fijo invitaría a teclear 20 metros donde tocan 20 L/s."""
        from agroft_hidraulica.core.red import TipoValvula
        from agroft_hidraulica.gui.dialogo_elementos import DialogoValvula

        d = DialogoValvula(None, tipo=TipoValvula.PRV)
        try:
            self.assertEqual(d.spn_consigna.suffix().strip(), "m.c.a.")
            d.cmb_tipo.setCurrentIndex(d.cmb_tipo.findData(TipoValvula.FCV))
            self.assertEqual(d.spn_consigna.suffix().strip(), "L/s")
            d.cmb_tipo.setCurrentIndex(d.cmb_tipo.findData(TipoValvula.TCV))
            self.assertEqual(d.spn_consigna.suffix().strip(), "K")
        finally:
            d.deleteLater()

    def test_la_ayuda_dice_cual_resuelve_el_solver_interno(self):
        from agroft_hidraulica.core.red import VALVULAS_RESUELTAS, TipoValvula
        from agroft_hidraulica.gui.dialogo_elementos import DialogoValvula

        d = DialogoValvula(None)
        try:
            for t in TipoValvula:
                d.cmb_tipo.setCurrentIndex(d.cmb_tipo.findData(t))
                texto = d.lbl_ayuda.text()
                self.assertTrue(texto, t.value)
                if t in VALVULAS_RESUELTAS:
                    self.assertIn("solver interno", texto, t.value)
                else:
                    self.assertIn("abierta", texto, t.value)
        finally:
            d.deleteLater()

    def test_estan_los_siete_tipos(self):
        from agroft_hidraulica.core.red import TipoValvula
        from agroft_hidraulica.gui.dialogo_elementos import DialogoValvula

        d = DialogoValvula(None)
        try:
            datos = {d.cmb_tipo.itemData(i) for i in range(d.cmb_tipo.count())}
            self.assertEqual(datos, set(TipoValvula))
            self.assertEqual(d.cmb_tipo.count(), 7)
        finally:
            d.deleteLater()

    def test_el_desplegable_del_formulario_trae_los_mismos(self):
        """El del formulario de atributos y el de la ventana no pueden diferir."""
        from agroft_hidraulica.core.red import TipoValvula
        from agroft_hidraulica.gis import formularios as form_mod

        self.assertEqual(
            {v for _e, v in form_mod.TIPOS_VALVULA}, {t.value for t in TipoValvula}
        )

    def test_la_curva_solo_se_habilita_donde_hace_falta(self):
        from agroft_hidraulica.core.red import VALVULAS_CON_CURVA, TipoValvula
        from agroft_hidraulica.gui.dialogo_elementos import DialogoValvula

        d = DialogoValvula(None)
        try:
            for t in TipoValvula:
                d.cmb_tipo.setCurrentIndex(d.cmb_tipo.findData(t))
                self.assertEqual(
                    d.txt_curva.isEnabled(), t in VALVULAS_CON_CURVA, t.value
                )
            # en la GPV la consigna no significa nada: la manda la curva
            d.cmb_tipo.setCurrentIndex(d.cmb_tipo.findData(TipoValvula.GPV))
            self.assertFalse(d.spn_consigna.isEnabled())
            d.cmb_tipo.setCurrentIndex(d.cmb_tipo.findData(TipoValvula.PCV))
            self.assertTrue(d.spn_consigna.isEnabled(), "la PCV sí usa la consigna")
        finally:
            d.deleteLater()


# ---------------------------------------------------------------------------
# Catálogo de bombas en la ventana de la ficha
# ---------------------------------------------------------------------------


class TestFichaConCatalogoDeFabrica(unittest.TestCase):
    """Las 63 Pedrollo tienen que poder elegirse desde la ventana."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    def _dialogo(self):
        from agroft_hidraulica.core.bomba import CatalogoBombas
        from agroft_hidraulica.gis import almacen
        from agroft_hidraulica.gui.dialogo_bomba import DialogoBomba

        catalogo = almacen.con_las_de_fabrica(CatalogoBombas())
        return DialogoBomba(None, catalogo=catalogo), catalogo

    def _nombres(self, dialogo):
        return [
            dialogo.cmb_catalogo.itemData(i)
            for i in range(dialogo.cmb_catalogo.count())
            if dialogo.cmb_catalogo.itemData(i)
        ]

    def test_estan_las_sesenta_y_tres(self):
        dialogo, _cat = self._dialogo()
        try:
            # 63 Pedrollo, 406 Hidrostal (0.89) y la motobomba
            self.assertEqual(len(self._nombres(dialogo)), 470)
            self.assertIn("F 50/200A", self._nombres(dialogo))
            self.assertIn("Honda MAPH-13/3G", self._nombres(dialogo))
        finally:
            dialogo.deleteLater()

    def test_el_filtro_reduce_la_lista(self):
        dialogo, _cat = self._dialogo()
        try:
            dialogo.txt_filtro.setText("F 50/250")
            nombres = self._nombres(dialogo)
            self.assertEqual(len(nombres), 5)
            self.assertTrue(all(n.startswith("F 50/250") for n in nombres))
        finally:
            dialogo.deleteLater()

    def test_el_filtro_busca_por_palabras_sueltas(self):
        """«65 30 kW» tiene que encontrar la F 65/250C, de 30 kW."""
        dialogo, _cat = self._dialogo()
        try:
            dialogo.txt_filtro.setText("65 30 kw")
            self.assertIn("F 65/250C", self._nombres(dialogo))
        finally:
            dialogo.deleteLater()

    def test_cargar_una_del_catalogo_llena_la_tabla(self):
        dialogo, _cat = self._dialogo()
        try:
            dialogo.txt_filtro.setText("F 32/160C")
            nombres = self._nombres(dialogo)
            self.assertEqual(nombres, ["F 32/160C"])
            indice = [
                i for i in range(dialogo.cmb_catalogo.count())
                if dialogo.cmb_catalogo.itemData(i) == "F 32/160C"
            ][0]
            dialogo.cmb_catalogo.setCurrentIndex(indice)
            dialogo.cargar_del_catalogo()
            curva = dialogo.curva()
            self.assertIsNotNone(curva)
            self.assertEqual(curva.nombre, "F 32/160C")
            self.assertEqual(len(curva.puntos), 7)
            self.assertAlmostEqual(curva.h0(), 25.0, places=6)
            self.assertIn("Pedrollo", curva.ficha)
        finally:
            dialogo.deleteLater()

    def test_la_curva_devuelta_conserva_potencia_y_procedencia(self):
        """Si no se toca, sigue siendo esa Pedrollo, con sus 1.5 kW."""
        dialogo, _cat = self._dialogo()
        try:
            dialogo.txt_filtro.setText("F 32/160C")
            indice = [
                i for i in range(dialogo.cmb_catalogo.count())
                if dialogo.cmb_catalogo.itemData(i) == "F 32/160C"
            ][0]
            dialogo.cmb_catalogo.setCurrentIndex(indice)
            dialogo.cargar_del_catalogo()
            curva = dialogo.curva()
            self.assertAlmostEqual(curva.potencia_kw, 1.5)
            self.assertAlmostEqual(curva.rendimiento_max, 0.62)
            self.assertTrue(curva.de_fabrica)
        finally:
            dialogo.deleteLater()

    def test_si_se_toca_un_numero_deja_de_ser_la_pedrollo(self):
        """Decir que sigue siendo la de 1.5 kW sería mentir sobre lo que se compra."""
        dialogo, _cat = self._dialogo()
        try:
            dialogo.txt_filtro.setText("F 32/160C")
            indice = [
                i for i in range(dialogo.cmb_catalogo.count())
                if dialogo.cmb_catalogo.itemData(i) == "F 32/160C"
            ][0]
            dialogo.cmb_catalogo.setCurrentIndex(indice)
            dialogo.cargar_del_catalogo()
            # se sube la altura del punto de cierre
            dialogo.tabla.item(0, 1).setText("40")
            curva = dialogo.curva()
            self.assertAlmostEqual(curva.h0(), 40.0, places=6)
            self.assertFalse(curva.de_fabrica, "siguió diciendo que es de fábrica")
            self.assertEqual(curva.potencia_kw, 0.0)
        finally:
            dialogo.deleteLater()

    def test_ninguna_de_las_sesenta_y_tres_se_rechaza_al_cargarla(self):
        """El validador tiene que aceptar las tablas del fabricante tal cual.

        Antes exigía que la altura bajase en todos los tramos, y una tabla
        redondeada a media unidad tiene tramos planos: media Pedrollo salía
        marcada como curva inválida.
        """
        from agroft_hidraulica.core import bombas_pedrollo as P

        malas = [(c.nombre, c.problemas()) for c in P.curvas() if c.problemas()]
        self.assertEqual(malas, [])


# ---------------------------------------------------------------------------
# Turnos de riego
# ---------------------------------------------------------------------------


class TestTurnosDeRiego(unittest.TestCase):
    """De pulsar el botón a la capa pintada, sin saltarse ningún eslabón."""

    #: Caudal de cada uno de los cuatro emisores de la red de prueba, L/h.
    Q_EMISOR_LH = 200.0

    @property
    def caudal_por_sector(self) -> float:
        """L/s que pide un sector: dos emisores."""
        return 2 * self.Q_EMISOR_LH / 3600.0

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        modulo = _modulo_plugin()

        cls.modulo = modulo
        cls.Plugin = modulo.AgroftHidraulica

    def _piezas(self):
        """Dos sectores con dos emisores cada uno, y la capa de sectores."""
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import (
            CAMPOS_NODOS,
            CAMPOS_SECTORES,
            CAMPOS_TRAMOS,
            Capa,
            Feature,
            Geometria,
            PuntoXY,
            poligono,
        )

        from agroft_hidraulica.core.catalogo import catalogo_por_defecto
        from agroft_hidraulica.core.red import (
            Nodo,
            ParametrosProyecto,
            Red,
            TipoNodo,
            TipoTramo,
            Tramo,
        )

        # microaspersores, no goteros: con 1.6 L/h la pérdida de carga de esta
        # red es de micras y las presiones de los dos turnos saldrían iguales
        # hasta el tercer decimal, con lo que la prueba que compara turnos no
        # podría distinguir un recorte correcto de no recortar nada
        from agroft_hidraulica.core.catalogo import Emisor

        emisor = Emisor(
            nombre="microaspersor 200 L/h", tipo="microaspersor", k=63.2, x=0.5,
            q_nom_lh=self.Q_EMISOR_LH, p_nom_mca=10.0, p_min_mca=5.0,
            p_max_mca=25.0, radio_m=2.0,
        )
        tuberia = min(
            catalogo_por_defecto().por_material("PE riego"),
            key=lambda t: abs(t.di_mm - 17.0),
        )
        red = Red(parametros=ParametrosProyecto())
        red.add_nodo(Nodo("F1", TipoNodo.FUENTE, -50.0, 0.0, 100.0, carga_fija=140.0))
        # dos ramales, uno por sector: A en x 0-10, B en x 20-30
        posiciones = {
            "A1": (2.0, 5.0), "A2": (8.0, 5.0),
            "B1": (22.0, 5.0), "B2": (28.0, 5.0),
        }
        red.add_nodo(Nodo("N_A", TipoNodo.UNION, 0.0, 5.0, 100.0))
        red.add_nodo(Nodo("N_B", TipoNodo.UNION, 20.0, 5.0, 100.0))
        red.add_tramo(Tramo("T_F_A", TipoTramo.MATRIZ, "F1", "N_A", 50.0, tuberia=tuberia))
        red.add_tramo(Tramo("T_A_B", TipoTramo.MATRIZ, "N_A", "N_B", 20.0, tuberia=tuberia))
        for nid, (x, y) in posiciones.items():
            red.add_nodo(Nodo(nid, TipoNodo.EMISOR, x, y, 100.0, emisor=emisor))
        for arriba, abajo in (
            ("N_A", "A1"), ("A1", "A2"), ("N_B", "B1"), ("B1", "B2")
        ):
            red.add_tramo(
                Tramo(f"T_{arriba}_{abajo}", TipoTramo.LATERAL, arriba, abajo,
                      6.0, tuberia=tuberia)
            )

        nodos = Capa(CAMPOS_NODOS, "red_nodos")
        fs = []
        for nid, n in red.nodos.items():
            f = Feature(nodos.campos)
            f["id"] = nid
            f["tipo"] = n.tipo.value
            f.setGeometry(Geometria.fromPointXY(PuntoXY(n.x, n.y)))
            fs.append(f)
        nodos.dataProvider().addFeatures(fs)

        tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
        fs = []
        for tid, t in red.tramos.items():
            f = Feature(tramos.campos)
            f["id"] = tid
            f["tipo"] = t.tipo.value
            a, b = red.nodos[t.nodo_ini], red.nodos[t.nodo_fin]
            f.setGeometry(
                Geometria.fromPolylineXY([PuntoXY(a.x, a.y), PuntoXY(b.x, b.y)])
            )
            fs.append(f)
        tramos.dataProvider().addFeatures(fs)

        sectores = Capa(CAMPOS_SECTORES, "riego_sectores")
        fs = []
        for sid, x0, x1 in (("SA", -1.0, 10.0), ("SB", 19.0, 31.0)):
            f = Feature(sectores.campos)
            f["id"] = sid
            f["nombre"] = f"Sector {sid[-1]}"
            f["turno"] = ""
            f.setGeometry(
                poligono([(x0, 0.0), (x1, 0.0), (x1, 10.0), (x0, 10.0), (x0, 0.0)])
            )
            fs.append(f)
        sectores.dataProvider().addFeatures(fs)
        return red, nodos, tramos, sectores

    def _plugin(self, red, nodos, tramos, sectores, respuesta):
        """El plugin con el diálogo sustituido por `respuesta`."""
        modulo = self.modulo
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.capa_nodos = nodos
        plugin.capa_tramos = tramos
        plugin.capa_sectores = sectores

        originales = {
            "construir": modulo.constructor.construir_red,
            "dialogo": modulo.DialogoTurnos,
            "buscar": modulo.capas_mod.buscar_capa_sectores,
        }
        modulo.constructor.construir_red = lambda *a, **k: (red, [])
        modulo.DialogoTurnos = respuesta
        modulo.capas_mod.buscar_capa_sectores = lambda *a, **k: sectores

        def restaurar():
            modulo.constructor.construir_red = originales["construir"]
            modulo.DialogoTurnos = originales["dialogo"]
            modulo.capas_mod.buscar_capa_sectores = originales["buscar"]
            modulo.grupo_mod.quitar_grupo(modulo.grupo_mod.NOMBRE_GRUPO_TURNOS)
            plugin.unload()

        return plugin, restaurar

    @staticmethod
    def _dialogo_falso(caudal_max, calcular=True, pintar=True):
        """Un doble del diálogo que acepta y reparte con el caudal dado."""
        from agroft_hidraulica.core import turnos as nucleo

        class DialogoFalso:
            visto = {}

            def __init__(self, _padre, sectores, **kwargs):
                DialogoFalso.visto = dict(kwargs, sectores=list(sectores))
                self.plan = nucleo.planificar(
                    sectores,
                    caudal_max=caudal_max,
                    jornada=kwargs.get("jornada", 20.0),
                    tiempo_cambio=kwargs.get("tiempo_cambio", 0.0),
                    emisores_sin_sector=kwargs.get("emisores_sin_sector"),
                )

            def exec(self):
                return 1

            def asignacion(self):
                return self.plan.asignacion()

            def calcular_por_turno(self):
                return calcular

            def pintar_por_turno(self):
                return pintar

        return DialogoFalso

    # --- las pruebas ---------------------------------------------------

    def test_dos_sectores_con_caudal_para_uno_dan_dos_turnos(self):
        red, nodos, tramos, sectores = self._piezas()
        # con caudal para uno y medio, los dos sectores no caben en un turno
        dialogo = self._dialogo_falso(self.caudal_por_sector * 1.5)
        plugin, restaurar = self._plugin(red, nodos, tramos, sectores, dialogo)
        try:
            plugin.abrir_turnos()
            self.assertIsNotNone(plugin.plan_turnos)
            self.assertEqual(len(plugin.plan_turnos.turnos), 2)
            escritos = {f["id"]: f["turno"] for f in sectores.getFeatures()}
            self.assertEqual(sorted(escritos.values()), ["T1", "T2"])
        finally:
            restaurar()

    def test_la_ventana_de_turnos_no_bloquea_el_mapa(self):
        """0.86: el diálogo de turnos es no modal; «Aceptar» sigue el reparto."""
        from qgis.PyQt.QtWidgets import QDialog

        falso = self._dialogo_falso(self.caudal_por_sector * 1.5)

        class NoModal(QDialog):
            def __init__(self, padre, sectores, **kw):
                super().__init__(None)
                self._f = falso(padre, sectores, **kw)
                self.plan = self._f.plan

            def asignacion(self):
                return self._f.asignacion()

            def calcular_por_turno(self):
                return False

            def pintar_por_turno(self):
                return True

        red, nodos, tramos, sectores = self._piezas()
        plugin, restaurar = self._plugin(red, nodos, tramos, sectores, NoModal)
        try:
            plugin.abrir_turnos()
            d = plugin._dialogo_turnos
            self.assertFalse(d.isModal())
            self.assertTrue(d.isVisible())
            self.assertIsNone(plugin.plan_turnos, "nada se aplica antes de aceptar")
            plugin.abrir_turnos()          # otra vez: trae la misma ventana
            self.assertIs(plugin._dialogo_turnos, d)
            d.accept()
            self.assertIsNotNone(plugin.plan_turnos)
            self.assertEqual(len(plugin.plan_turnos.turnos), 2)
        finally:
            restaurar()

    def test_con_caudal_de_sobra_riega_todo_en_un_turno(self):
        red, nodos, tramos, sectores = self._piezas()
        dialogo = self._dialogo_falso(100.0)
        plugin, restaurar = self._plugin(red, nodos, tramos, sectores, dialogo)
        try:
            plugin.abrir_turnos()
            self.assertEqual(len(plugin.plan_turnos.turnos), 1)
            escritos = {f["id"]: f["turno"] for f in sectores.getFeatures()}
            self.assertEqual(set(escritos.values()), {"T1"})
        finally:
            restaurar()

    def test_publica_un_subgrupo_por_turno(self):
        red, nodos, tramos, sectores = self._piezas()
        dialogo = self._dialogo_falso(self.caudal_por_sector * 1.5)
        plugin, restaurar = self._plugin(red, nodos, tramos, sectores, dialogo)
        try:
            plugin.abrir_turnos()
            grupo = self.modulo.grupo_mod.buscar_grupo(
                self.modulo.grupo_mod.NOMBRE_GRUPO_TURNOS
            )
            self.assertIsNotNone(grupo, "no se creó el grupo de turnos")
            subgrupos = [
                h for h in grupo.children() if hasattr(h, "findLayers")
            ]
            self.assertEqual(len(subgrupos), 2)
            self.assertEqual(
                [g.name() for g in subgrupos], ["Turno 1", "Turno 2"]
            )
        finally:
            restaurar()

    def test_cada_turno_lleva_solo_los_nodos_que_riegan(self):
        """La capa del turno 1 no puede traer los emisores del turno 2.

        Si trajera la red entera, las presiones de los dos turnos saldrían
        iguales y el cálculo por turnos no serviría para nada.
        """
        red, nodos, tramos, sectores = self._piezas()
        dialogo = self._dialogo_falso(self.caudal_por_sector * 1.5)
        plugin, restaurar = self._plugin(red, nodos, tramos, sectores, dialogo)
        try:
            plugin.abrir_turnos()
            grupo = self.modulo.grupo_mod.buscar_grupo(
                self.modulo.grupo_mod.NOMBRE_GRUPO_TURNOS
            )
            emisores_por_turno = []
            for sub in [h for h in grupo.children() if hasattr(h, "findLayers")]:
                for nodo in sub.findLayers():
                    capa = nodo.layer()
                    ids = {
                        str(f["id"])
                        for f in capa.getFeatures()
                        if str(f["id"]).startswith(("A", "B"))
                    }
                    if ids:
                        emisores_por_turno.append(ids)
                        break
            self.assertEqual(len(emisores_por_turno), 2)
            self.assertEqual(
                emisores_por_turno[0] & emisores_por_turno[1],
                set(),
                "los dos turnos traen los mismos emisores",
            )
            self.assertEqual(
                emisores_por_turno[0] | emisores_por_turno[1],
                {"A1", "A2", "B1", "B2"},
            )
        finally:
            restaurar()

    def test_cada_turno_lleva_sus_propias_presiones(self):
        """Dos capas de la misma tabla enseñarían el mismo número.

        Por eso cada turno se lleva una copia en memoria: si se hubieran
        duplicado vistas del GeoPackage, las presiones del turno 1 y las del 2
        serían idénticas aunque la red calculada fuese distinta.
        """
        red, nodos, tramos, sectores = self._piezas()
        dialogo = self._dialogo_falso(self.caudal_por_sector * 1.5)
        plugin, restaurar = self._plugin(red, nodos, tramos, sectores, dialogo)
        try:
            plugin.abrir_turnos()
            grupo = self.modulo.grupo_mod.buscar_grupo(
                self.modulo.grupo_mod.NOMBRE_GRUPO_TURNOS
            )
            presiones = []
            for sub in [h for h in grupo.children() if hasattr(h, "findLayers")]:
                for nodo in sub.findLayers():
                    capa = nodo.layer()
                    # solo los emisores: la fuente reporta presión 0 en los
                    # dos turnos y taparía la diferencia
                    valores = {
                        str(f["id"]): f["presion"]
                        for f in capa.getFeatures()
                        if f["presion"] is not None
                        and str(f["id"]).startswith(("A", "B"))
                    }
                    if valores:
                        presiones.append(valores)
                        break
            self.assertEqual(len(presiones), 2)
            for valores in presiones:
                self.assertTrue(valores, "un turno se publicó sin presiones")
            # el turno del sector B está más lejos de la fuente: su presión
            # mínima tiene que ser menor que la del sector A
            minimos = [min(v.values()) for v in presiones]
            self.assertNotAlmostEqual(
                minimos[0], minimos[1], places=6,
                msg="los dos turnos dan la misma presión: no se recortó la red",
            )
        finally:
            restaurar()

    def test_sin_capa_de_sectores_lo_dice_y_no_revienta(self):
        red, nodos, tramos, _sectores = self._piezas()
        modulo = self.modulo
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
        original_c = modulo.constructor.construir_red
        original_b = modulo.capas_mod.buscar_capa_sectores
        modulo.constructor.construir_red = lambda *a, **k: (red, [])
        modulo.capas_mod.buscar_capa_sectores = lambda *a, **k: None
        try:
            plugin.abrir_turnos()
            self.assertIn("subunidades", plugin.panel.log.toPlainText())
            self.assertIsNone(plugin.plan_turnos)
        finally:
            modulo.constructor.construir_red = original_c
            modulo.capas_mod.buscar_capa_sectores = original_b
            plugin.unload()

    def test_dialogo_de_turnos_con_objetivo(self):
        from agroft_hidraulica.core import turnos as nucleo
        from agroft_hidraulica.core.bomba import CurvaBomba
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        sectores = [
            nucleo.SectorRiego(id=f"S{i}", nombre=f"Sector {i}", area_ha=1.0,
                               caudal_ls=5.0, tiempo_h=2.0)
            for i in range(1, 5)
        ]
        curva = CurvaBomba(puntos=[(0.0, 40.0), (0.010, 35.0), (0.020, 25.0)],
                           rendimientos=[(0.010, 0.55), (0.020, 0.72), (0.030, 0.60)])
        dialogo = DialogoTurnos(None, sectores, caudal_max=0.0, jornada=20.0,
                                curva_bomba=curva)
        try:
            dialogo.cmb_objetivo.setCurrentIndex(
                dialogo.cmb_objetivo.findData(nucleo.OBJETIVO_MENOR_CAUDAL))
            self.assertEqual(len(dialogo.plan.turnos), 4)
            self.assertIn("menor caudal", dialogo.lbl_resumen.text())
            dialogo.cmb_objetivo.setCurrentIndex(
                dialogo.cmb_objetivo.findData(nucleo.OBJETIVO_BOMBA))
            # el mejor punto está en 20 L/s: un solo turno con los cuatro
            self.assertEqual(len(dialogo.plan.turnos), 1)
        finally:
            dialogo.deleteLater()

    def test_el_dialogo_de_turnos_reparte_y_deja_editar(self):
        """El diálogo de verdad, no el doble: se abre, reparte y recalcula.

        Es la parte que ninguna prueba del núcleo cubre y la que más se rompe
        con un descuido de Qt. Se comprueba además lo que el usuario pidió:
        que cambiar el turno de un sector a mano rehaga el cronograma.
        """
        from agroft_hidraulica.core import turnos as nucleo
        from agroft_hidraulica.gui.dialogo_turnos import COL_TURNO, DialogoTurnos

        sectores = [
            nucleo.SectorRiego(id=f"S{i}", nombre=f"Sector {i}", area_ha=1.0,
                               caudal_ls=5.0, tiempo_h=2.0)
            for i in range(1, 5)
        ]
        dialogo = DialogoTurnos(None, sectores, caudal_max=10.0, jornada=20.0)
        try:
            self.assertEqual(len(dialogo.plan.turnos), 2)
            self.assertEqual(dialogo.tabla.rowCount(), 4)
            self.assertEqual(dialogo.tabla_crono.rowCount(), 2)

            # el usuario manda los cuatro sectores al turno 1
            for fila in range(dialogo.tabla.rowCount()):
                dialogo.tabla.item(fila, COL_TURNO).setText("1")
            self.assertEqual(len(dialogo.plan.turnos), 1)
            self.assertEqual(dialogo.tabla_crono.rowCount(), 1)
            self.assertAlmostEqual(dialogo.plan.turnos[0].caudal_ls, 20.0)
            # y se le avisa de que ese turno no cabe en el caudal disponible
            self.assertTrue(dialogo.plan.alertas, "no avisó del exceso de caudal")

            # volver a repartir automáticamente deshace el cambio
            dialogo.repartir()
            self.assertEqual(len(dialogo.plan.turnos), 2)
        finally:
            dialogo.deleteLater()

    def test_el_dialogo_de_turnos_lee_los_de_la_capa(self):
        """Turnos editados a mano en QGIS: el diálogo arranca con ellos, «Repartir
        automáticamente» los rehace y «Leer los turnos de la capa» los vuelve a poner."""
        from agroft_hidraulica.core import turnos as nucleo
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        sectores = [
            nucleo.SectorRiego(id=f"S{i}", nombre=f"S{i}", caudal_ls=5.0, tiempo_h=2.0,
                               turno=t)
            for i, t in zip(range(1, 5), (3, 3, 1, 0))
        ]
        dialogo = DialogoTurnos(None, sectores, caudal_max=10.0, jornada=20.0)
        try:
            self.assertTrue(dialogo.btn_capa.isEnabled())
            self.assertEqual(dialogo.plan.asignacion(), {"S1": 3, "S2": 3, "S3": 1})
            self.assertEqual([t.numero for t in dialogo.plan.turnos], [1, 3])
            self.assertIn("campo «turno»", dialogo.plan.mensajes[0])
            self.assertTrue(any("sin turno" in a for a in dialogo.plan.alertas))
            dialogo.repartir()
            self.assertEqual(len(dialogo.plan.asignacion()), 4)          # todos con turno
            dialogo.leer_de_la_capa()
            self.assertEqual(dialogo.plan.asignacion()["S1"], 3)
        finally:
            dialogo.deleteLater()
        # sin turnos en la capa: el reparto de siempre y el botón apagado
        sin = DialogoTurnos(None, [nucleo.SectorRiego(id=f"S{i}", caudal_ls=5.0, tiempo_h=1.0)
                                   for i in range(1, 5)], caudal_max=10.0)
        try:
            self.assertFalse(sin.btn_capa.isEnabled())
            self.assertEqual(len(sin.plan.turnos), 2)
        finally:
            sin.deleteLater()

    def test_el_dialogo_de_turnos_respeta_el_numero_fijo(self):
        from agroft_hidraulica.core import turnos as nucleo
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        sectores = [
            nucleo.SectorRiego(id=f"S{i}", caudal_ls=5.0, tiempo_h=1.0)
            for i in range(1, 5)
        ]
        dialogo = DialogoTurnos(None, sectores, caudal_max=0.0, jornada=20.0)
        try:
            self.assertEqual(len(dialogo.plan.turnos), 1)   # sin límite
            dialogo.chk_fijar.setChecked(True)
            dialogo.spn_turnos.setValue(4)
            dialogo.repartir()
            self.assertEqual(len(dialogo.plan.turnos), 4)
        finally:
            dialogo.deleteLater()

    def test_el_dialogo_de_turnos_arranca_a_la_hora_puesta(self):
        from agroft_hidraulica.core import turnos as nucleo
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        sectores = [
            nucleo.SectorRiego(id="S1", caudal_ls=5.0, tiempo_h=3.0),
            nucleo.SectorRiego(id="S2", caudal_ls=5.0, tiempo_h=3.0),
        ]
        dialogo = DialogoTurnos(None, sectores, caudal_max=6.0, jornada=20.0)
        try:
            self.assertEqual(len(dialogo.plan.turnos), 2)
            self.assertAlmostEqual(dialogo.plan.turnos[0].inicio_h, 5.0)
            self.assertAlmostEqual(dialogo.plan.turnos[1].inicio_h, 8.0)
            self.assertIn("05:00", dialogo.tabla_crono.item(0, 5).text())
        finally:
            dialogo.deleteLater()

    def test_el_dialogo_recibe_los_sectores_con_su_caudal(self):
        red, nodos, tramos, sectores = self._piezas()
        dialogo = self._dialogo_falso(100.0)
        plugin, restaurar = self._plugin(red, nodos, tramos, sectores, dialogo)
        try:
            plugin.abrir_turnos()
            vistos = dialogo.visto["sectores"]
            self.assertEqual(sorted(s.id for s in vistos), ["SA", "SB"])
            for s in vistos:
                self.assertAlmostEqual(s.caudal_ls, self.caudal_por_sector, places=9)
                self.assertEqual(len(s.emisores), 2)
            self.assertEqual(dialogo.visto["emisores_sin_sector"], [])
        finally:
            restaurar()


class TestVentanaDeSiembra(unittest.TestCase):
    """La ventana del marco de plantación: lo que devuelve y lo que enseña."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    @staticmethod
    def _sectores(cuantos=1, lado=100.0, hueco=0.0, elegido=0, retiro=0.0,
                  cultivo="palma"):
        """Sectores en fila, cada uno con su marco ya medido.

        Van en el sistema de la línea de referencia, que es como se los pasa el
        plugin: `u` a lo largo de las filas y `v` a lo ancho.
        """
        from agroft_hidraulica.core import siembra as sb
        from agroft_hidraulica.core.sectorizar import Marco

        salida = []
        for i in range(cuantos):
            v0 = i * (lado + hueco)
            salida.append(
                sb.SectorElegible(
                    nombre=f"Sector {i + 1}",
                    area_ha=lado * lado / 10_000.0,
                    cultivo=cultivo,
                    retiro=retiro,
                    marco=Marco(u_min=0.0, u_max=lado, v_min=v0, v_max=v0 + lado),
                    elegido=(i == elegido),
                )
            )
        return salida

    def _ventana(self, **kwargs):
        from agroft_hidraulica.gui.dialogo_siembra import DialogoSiembra

        kwargs.setdefault("sectores", self._sectores())
        return DialogoSiembra(None, **kwargs)

    def test_devuelve_lo_que_se_teclea(self):
        from agroft_hidraulica.core import siembra as sb

        d = self._ventana()
        try:
            d._elegir(d.cmb_marco, sb.MARCO_TRESBOLILLO)
            d.spn_sep_lineas.setValue(7.8)
            d.spn_sep_plantas.setValue(9.0)
            d.spn_primera_linea.setValue(3.9)
            d.spn_primera_planta.setValue(4.5)
            d.txt_cultivo.setText("palma")
            op = d.opciones()
            self.assertEqual(op.marco, sb.MARCO_TRESBOLILLO)
            self.assertAlmostEqual(op.sep_lineas, 7.8)
            self.assertAlmostEqual(op.sep_plantas, 9.0)
            self.assertAlmostEqual(op.primera_linea, 3.9)
            self.assertAlmostEqual(op.primera_planta, 4.5)
            self.assertEqual(op.cultivo, "palma")
            self.assertEqual(op.problemas(), [])
        finally:
            d.deleteLater()

    def test_el_azimut_dibujado_se_puede_corregir(self):
        d = self._ventana(azimut=37.42)
        try:
            self.assertAlmostEqual(d.azimut(), 37.42, places=2)
            d.spn_azimut.setValue(120.0)
            self.assertAlmostEqual(d.azimut(), 120.0, places=6)
        finally:
            d.deleteLater()

    def test_el_boton_del_equilatero_pone_la_altura_del_triangulo(self):
        """sen(60°)·9 = 7.794, que es la cuenta que nadie recuerda."""
        from agroft_hidraulica.core import siembra as sb

        d = self._ventana()
        try:
            d.spn_sep_plantas.setValue(9.0)
            d._elegir(d.cmb_marco, sb.MARCO_TRESBOLILLO)
            d._equilatero()
            self.assertAlmostEqual(d.spn_sep_lineas.value(), 7.79, places=2)
            self.assertEqual(d.opciones().marco, sb.MARCO_TRESBOLILLO)
        finally:
            d.deleteLater()

    def test_el_equilatero_solo_se_ofrece_en_tresbolillo(self):
        """Un tresbolillo equilátero rectangular no existe: el botón se apaga."""
        from agroft_hidraulica.core import siembra as sb

        d = self._ventana()
        try:
            d._elegir(d.cmb_marco, sb.MARCO_RECTANGULAR)
            d._refrescar()
            self.assertFalse(d.btn_equilatero.isEnabled())
            d._elegir(d.cmb_marco, sb.MARCO_TRESBOLILLO)
            d._refrescar()
            self.assertTrue(d.btn_equilatero.isEnabled())
        finally:
            d.deleteLater()

    def test_ensena_la_cuenta_del_replanteo_antes_de_hacerlo(self):
        """Teniendo el marco del sector, la ventana cuenta líneas de verdad."""
        from agroft_hidraulica.core import siembra as sb

        d = self._ventana(sectores=self._sectores(lado=100.0))
        try:
            d.spn_sep_lineas.setValue(10.0)
            d.spn_sep_plantas.setValue(10.0)
            d.spn_primera_linea.setValue(5.0)
            d.spn_primera_planta.setValue(5.0)
            lineas, plantas = sb.cuenta_de_sectores(
                [d.sectores[0].marco], d.opciones()
            )
            self.assertEqual((lineas, plantas), (10, 100))
            self.assertIn("100 plantas", d.lbl_cuenta.text())
            self.assertIn("10 línea", d.lbl_cuenta.text())
        finally:
            d.deleteLater()

    def test_una_separacion_de_cero_no_deja_aceptar(self):
        """Dividir por cero no se avisa después: se impide antes."""
        from agroft_hidraulica.gui.dialogo_siembra import BOTON_OK

        d = self._ventana()
        try:
            d.spn_sep_lineas.setValue(0.0)
            self.assertFalse(d.botones.button(BOTON_OK).isEnabled())
            d.spn_sep_lineas.setValue(5.0)
            self.assertTrue(d.botones.button(BOTON_OK).isEnabled())
        finally:
            d.deleteLater()

    def test_sin_nada_que_dibujar_no_deja_aceptar(self):
        from agroft_hidraulica.gui.dialogo_siembra import BOTON_OK

        d = self._ventana()
        try:
            d.chk_lineas.setChecked(False)
            d.chk_plantas.setChecked(False)
            self.assertFalse(d.botones.button(BOTON_OK).isEnabled())
            d.chk_plantas.setChecked(True)
            self.assertTrue(d.botones.button(BOTON_OK).isEnabled())
        finally:
            d.deleteLater()

    def test_el_retiro_del_sector_viene_puesto(self):
        d = self._ventana(retiro=6.0)
        try:
            self.assertAlmostEqual(d.retiro(), 6.0)
        finally:
            d.deleteLater()

    def test_arranca_con_el_marco_que_se_le_pasa(self):
        """El puente con Agronomía: el marco no se teclea dos veces."""
        from agroft_hidraulica.core import siembra as sb

        base = sb.Opciones(sep_plantas=3.0, sep_lineas=2.5, cultivo="cacao")
        d = self._ventana(opciones=base)
        try:
            self.assertAlmostEqual(d.opciones().sep_plantas, 3.0)
            self.assertAlmostEqual(d.opciones().sep_lineas, 2.5)
            self.assertEqual(d.opciones().cultivo, "cacao")
        finally:
            d.deleteLater()

    # --- la lista de sectores ---------------------------------------------

    def test_la_lista_trae_todos_y_marca_el_del_clic(self):
        d = self._ventana(sectores=self._sectores(cuantos=4, elegido=2))
        try:
            self.assertEqual(d.tabla.rowCount(), 4)
            self.assertEqual(d.elegidos(), ["Sector 3"])
            self.assertIn("1 de 4", d.lbl_elegidos.text())
        finally:
            d.deleteLater()

    def test_los_botones_marcan_todos_y_ninguno(self):
        from agroft_hidraulica.gui.dialogo_siembra import BOTON_OK

        d = self._ventana(sectores=self._sectores(cuantos=4, elegido=0))
        try:
            d._marcar_todos(True)
            self.assertEqual(len(d.elegidos()), 4)
            self.assertAlmostEqual(d.area_ha, 4.0)
            d._marcar_todos(False)
            self.assertEqual(d.elegidos(), [])
            # sin sectores no hay nada que sembrar: no se puede aceptar
            self.assertFalse(d.botones.button(BOTON_OK).isEnabled())
            self.assertIn("ninguna subunidad", d.lbl_cuenta.text())
        finally:
            d.deleteLater()

    def test_marcar_a_mano_una_fila_cambia_la_cuenta(self):
        """La casilla de la tabla es la que manda, no una lista aparte."""
        from agroft_hidraulica.compat import qt

        d = self._ventana(sectores=self._sectores(cuantos=3, elegido=0))
        try:
            antes = d.lbl_cuenta.text()
            d.tabla.item(1, 0).setCheckState(qt("Checked"))
            self.assertEqual(d.elegidos(), ["Sector 1", "Sector 2"])
            self.assertNotEqual(d.lbl_cuenta.text(), antes)
            self.assertAlmostEqual(d.area_ha, 2.0)
        finally:
            d.deleteLater()

    def test_la_cuenta_suma_los_sectores_marcados(self):
        """Dos lotes iguales son el doble de plantas, no el doble de líneas."""
        from agroft_hidraulica.gui.dialogo_siembra import REJILLA_POR_SECTOR

        d = self._ventana(sectores=self._sectores(cuantos=2, elegido=0))
        try:
            d.spn_sep_lineas.setValue(10.0)
            d.spn_sep_plantas.setValue(10.0)
            d.spn_primera_linea.setValue(5.0)
            d.spn_primera_planta.setValue(5.0)
            d._elegir(d.cmb_rejilla, REJILLA_POR_SECTOR)
            uno = d.lbl_cuenta.text()
            self.assertIn("100 plantas", uno)
            d._marcar_todos(True)
            self.assertIn("200 plantas", d.lbl_cuenta.text())
            self.assertIn("20 línea", d.lbl_cuenta.text())
        finally:
            d.deleteLater()

    def test_la_cuenta_cambia_con_la_rejilla_elegida(self):
        """Con un camino de por medio, las dos rejillas no dan lo mismo.

        La continua sigue midiendo desde el borde del conjunto, así que en el
        segundo lote las filas caen donde las dejó el primero y le entra una
        más; la de cada sector vuelve a empezar en su lindero.
        """
        from agroft_hidraulica.gui.dialogo_siembra import (
            REJILLA_CONTINUA,
            REJILLA_POR_SECTOR,
        )

        d = self._ventana(sectores=self._sectores(cuantos=2, lado=100.0, hueco=5.0))
        try:
            d.spn_sep_lineas.setValue(10.0)
            d.spn_sep_plantas.setValue(10.0)
            d.spn_primera_linea.setValue(5.0)
            d.spn_primera_planta.setValue(5.0)
            d._marcar_todos(True)
            d._elegir(d.cmb_rejilla, REJILLA_CONTINUA)
            self.assertTrue(d.continua())
            self.assertIn("21 línea", d.lbl_cuenta.text())
            d._elegir(d.cmb_rejilla, REJILLA_POR_SECTOR)
            self.assertFalse(d.continua())
            self.assertIn("20 línea", d.lbl_cuenta.text())
        finally:
            d.deleteLater()

    def test_la_rejilla_solo_se_elige_con_varios_sectores(self):
        """Con un solo lote las dos opciones son la misma cosa."""
        d = self._ventana(sectores=self._sectores(cuantos=2, elegido=0))
        try:
            self.assertFalse(d.cmb_rejilla.isEnabled())
            d._marcar_todos(True)
            self.assertTrue(d.cmb_rejilla.isEnabled())
            self.assertTrue(d.continua())
        finally:
            d.deleteLater()

    def test_con_hueco_entre_lotes_la_rejilla_continua_cuenta_menos(self):
        """El hueco entre dos lotes no se siembra, y la cuenta no lo cuenta.

        Es la diferencia entre contar sobre el marco que los envuelve —que
        incluye el camino de por medio— y contar lo que le toca a cada uno.
        """
        from agroft_hidraulica.core import siembra as sb

        sectores = self._sectores(cuantos=2, lado=100.0, hueco=50.0, elegido=0)
        marcos = [s.marco for s in sectores]
        op = sb.Opciones(sep_lineas=10.0, sep_plantas=10.0,
                         primera_linea=5.0, primera_planta=5.0)
        juntos = sb.cuenta_de_sectores(marcos, op, continua=True)
        envolvente = sb.cuenta_aproximada(sb.marco_union(marcos), op)
        self.assertEqual(juntos, (20, 200))
        self.assertEqual(envolvente, (25, 250))     # incluiría el camino

    def test_cada_sector_con_su_rejilla_arranca_en_su_lindero(self):
        """Con un camino de por medio, las dos rejillas no caen en el mismo sitio.

        La continua sigue contando desde el borde del conjunto, así que dentro
        del segundo lote las filas van donde las dejó el primero; la de cada
        sector empieza a medir desde su propio lindero.
        """
        from agroft_hidraulica.core import siembra as sb

        sectores = self._sectores(cuantos=2, lado=100.0, hueco=5.0)
        marcos = [s.marco for s in sectores]
        op = sb.Opciones(sep_lineas=10.0, sep_plantas=10.0,
                         primera_linea=5.0, primera_planta=5.0)
        continua = [l.v for l in sb.trazar(sb.marco_union(marcos), op).lineas]
        propia = [l.v for l in sb.trazar(marcos[1], op).lineas]
        self.assertAlmostEqual(propia[0], 110.0)        # 105 de lindero + 5
        self.assertNotIn(110.0, continua)               # …que va en 105 y 115
        self.assertIn(115.0, continua)

    def test_dos_lotes_pegados_cuentan_como_uno_solo(self):
        """Sin camino de por medio, la rejilla continua es la del marco entero."""
        from agroft_hidraulica.core import siembra as sb

        marcos = [s.marco for s in self._sectores(cuantos=2, lado=100.0)]
        op = sb.Opciones(sep_lineas=10.0, sep_plantas=10.0,
                         primera_linea=5.0, primera_planta=5.0)
        self.assertEqual(
            sb.cuenta_de_sectores(marcos, op, continua=True),
            sb.cuenta_aproximada(sb.marco_union(marcos), op),
        )


try:
    import shapely.geometry  # noqa: F401  la geometría de los dobles de siembra
    HAY_SHAPELY = True
except ImportError:
    HAY_SHAPELY = False


@unittest.skipUnless(HAY_SHAPELY, "shapely no está instalado")
class TestSiembraEnElPlugin(unittest.TestCase):
    """De la línea dibujada a las dos capas escritas, pasando por la ventana."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        modulo = _modulo_plugin()

        cls.modulo = modulo
        cls.Plugin = modulo.AgroftHidraulica

    # --- piezas ---------------------------------------------------------

    def _sectores(self, lado=100.0, retiro=0.0, cultivo="palma", cuantos=1,
                  hueco=0.0):
        """La capa de sectores, con lotes cuadrados en fila y geometría de GEOS.

        La geometría es la de `test_sectorizar_gis`, que por dentro es shapely,
        o sea el mismo GEOS que usa QGIS: recortar el marco contra el lindero es
        lo que hace este flujo, y con una geometría de juguete la prueba diría
        que sí sin haber cortado nada.
        """
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import CAMPOS_SECTORES, Capa, Feature
        from shapely.geometry import Polygon
        from test_sectorizar_gis import GeomGEOS

        capa = Capa(CAMPOS_SECTORES, "riego_sectores")
        rasgos = []
        for i in range(cuantos):
            y0 = i * (lado + hueco)
            f = Feature(capa.campos)
            f["id"] = f"S{i + 1}"
            f["nombre"] = f"Sector {i + 1}"
            f["cultivo"] = cultivo
            f["retiro_m"] = retiro
            f.setGeometry(
                GeomGEOS(Polygon([
                    (0.0, y0), (lado, y0), (lado, y0 + lado), (0.0, y0 + lado),
                ]))
            )
            rasgos.append(f)
        capa.dataProvider().addFeatures(rasgos)
        return capa

    def _capas_de_siembra(self):
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import Capa

        from agroft_hidraulica.gis.capas import CAMPOS_LINEAS_SIEMBRA, CAMPOS_PLANTAS

        lineas = Capa([n for n, *_ in CAMPOS_LINEAS_SIEMBRA], "riego_lineas_siembra",
                      tipo_geom=1)
        plantas = Capa([n for n, *_ in CAMPOS_PLANTAS], "riego_plantas", tipo_geom=0)
        return lineas, plantas

    def _plugin(self, sectores, respuesta, capas=None):
        """El plugin con la ventana y la creación de capas sustituidas."""
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from test_sectorizar_gis import GeomGEOS

        from agroft_hidraulica.gis import sectores as sectores_gis
        from agroft_hidraulica.gis import siembra as siembra_gis

        modulo = self.modulo
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.capa_sectores = sectores
        self.creadas = capas or self._capas_de_siembra()
        self.registradas = []

        originales = {
            "dialogo": modulo.DialogoSiembra,
            "buscar": modulo.capas_mod.buscar_capa_sectores,
            "asegurar": modulo.capas_mod.asegurar_capas_de_siembra,
            "registrar": modulo.capas_mod.registrar,
            "geom_sectores": sectores_gis.QgsGeometry,
            "geom_siembra": siembra_gis.QgsGeometry,
        }
        sectores_gis.QgsGeometry = GeomGEOS
        siembra_gis.QgsGeometry = GeomGEOS
        modulo.DialogoSiembra = respuesta
        modulo.capas_mod.buscar_capa_sectores = lambda *a, **k: sectores
        modulo.capas_mod.asegurar_capas_de_siembra = lambda *a, **k: (
            self.creadas[0], self.creadas[1], []
        )
        modulo.capas_mod.registrar = lambda *a, **k: (
            self.registradas.extend(k.get("extra") or [])
        )

        def restaurar():
            modulo.DialogoSiembra = originales["dialogo"]
            modulo.capas_mod.buscar_capa_sectores = originales["buscar"]
            modulo.capas_mod.asegurar_capas_de_siembra = originales["asegurar"]
            modulo.capas_mod.registrar = originales["registrar"]
            sectores_gis.QgsGeometry = originales["geom_sectores"]
            siembra_gis.QgsGeometry = originales["geom_siembra"]
            plugin.unload()

        return plugin, restaurar

    @staticmethod
    def _ventana_falsa(aceptar=True, dibujar_lineas=True, dibujar_plantas=True,
                       elegidos=None, continua=True, **campos):
        """Un doble de la ventana que acepta con el marco que se le diga.

        Por omisión devuelve los sectores que vinieran ya marcados, que es lo
        que haría la ventana si el usuario acepta sin tocar la lista.
        """
        from agroft_hidraulica.core import siembra as sb

        class VentanaFalsa:
            visto = {}

            def __init__(self, _padre, **kwargs):
                VentanaFalsa.visto = dict(kwargs)
                base = kwargs.get("opciones") or sb.Opciones()
                self._op = sb.Opciones(
                    marco=campos.get("marco", base.marco),
                    sep_lineas=campos.get("sep_lineas", base.sep_lineas),
                    sep_plantas=campos.get("sep_plantas", base.sep_plantas),
                    primera_linea=campos.get("primera_linea", base.primera_linea),
                    primera_planta=campos.get("primera_planta", base.primera_planta),
                    cultivo=campos.get("cultivo", base.cultivo or kwargs.get("cultivo", "")),
                )
                self._azimut = campos.get("azimut", kwargs.get("azimut", 0.0))
                self._retiro = campos.get("retiro", kwargs.get("retiro", 0.0))
                self._elegidos = (
                    list(elegidos) if elegidos is not None
                    else [s.nombre for s in kwargs.get("sectores", ()) if s.elegido]
                )

            def exec(self):
                return 1 if aceptar else 0

            def opciones(self):
                return self._op

            def elegidos(self):
                return list(self._elegidos)

            def continua(self):
                return continua

            def azimut(self):
                return self._azimut

            def retiro(self):
                return self._retiro

            def dibujar_lineas(self):
                return dibujar_lineas

            def dibujar_plantas(self):
                return dibujar_plantas

        return VentanaFalsa

    @staticmethod
    def _marco_regular(**cambios):
        campos = dict(sep_lineas=10.0, sep_plantas=10.0,
                      primera_linea=5.0, primera_planta=5.0)
        campos.update(cambios)
        return campos

    # --- botón y cableado ------------------------------------------------

    def test_la_barra_la_ofrece_y_el_icono_existe(self):
        from agroft_hidraulica.gui import barra as barra_mod

        accion = [a for a in barra_mod.ACCIONES if a.clave == "siembra"]
        self.assertEqual(len(accion), 1)
        self.assertTrue(accion[0].herramienta, "tiene que ir en el grupo exclusivo")
        self.assertTrue(os.path.exists(barra_mod.ruta_icono(accion[0].icono)))

    def test_el_despacho_apunta_a_un_metodo_que_existe(self):
        destino = self.Plugin.DESPACHO.get("siembra")
        self.assertIsNotNone(destino)
        self.assertTrue(hasattr(self.Plugin, destino), destino)

    def test_sin_capa_de_sectores_lo_dice_y_no_activa_nada(self):
        modulo = self.modulo
        original = modulo.capas_mod.buscar_capa_sectores
        modulo.capas_mod.buscar_capa_sectores = lambda *a, **k: None
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.capa_sectores = None
            plugin.activar_siembra()
            self.assertIsNone(plugin.herramienta)
        finally:
            modulo.capas_mod.buscar_capa_sectores = original
            plugin.unload()

    def test_activar_deja_la_herramienta_de_linea_esperando(self):
        from agroft_hidraulica.gui.herramientas import HerramientaLineaReferencia

        plugin, restaurar = self._plugin(self._sectores(), self._ventana_falsa())
        try:
            plugin.activar_siembra()
            self.assertIsInstance(plugin.herramienta, HerramientaLineaReferencia)
        finally:
            restaurar()

    # --- el flujo entero --------------------------------------------------

    def test_de_la_linea_dibujada_a_las_dos_capas(self):
        ventana = self._ventana_falsa(azimut=90.0, **self._marco_regular())
        plugin, restaurar = self._plugin(self._sectores(lado=100.0), ventana)
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            lineas, plantas = self.creadas
            self.assertEqual(len(list(lineas.getFeatures())), 10)
            self.assertEqual(len(list(plantas.getFeatures())), 100)
            self.assertEqual(
                sorted(c.name() for c in self.registradas),
                ["riego_lineas_siembra", "riego_plantas"],
            )
            # el sector queda apuntado en cada planta: una capa sin dueño no
            # sirve para replantear dos lotes seguidos
            self.assertEqual(
                {f["sector"] for f in list(plantas.getFeatures())}, {"Sector 1"}
            )
            self.assertEqual(
                {f["cultivo"] for f in list(lineas.getFeatures())}, {"palma"}
            )
        finally:
            restaurar()

    def test_el_primer_clic_fuera_de_todo_sector_no_marca_ninguno(self):
        """La ventana se abre igual, pero sin nada marcado y sin sembrar."""
        ventana = self._ventana_falsa()
        ventana.visto = {}
        plugin, restaurar = self._plugin(self._sectores(lado=100.0), ventana)
        try:
            plugin._sembrar_con_linea([(500.0, 500.0), (600.0, 500.0)])
            self.assertTrue(ventana.visto, "la ventana debería abrirse igual")
            self.assertEqual(
                [s.nombre for s in ventana.visto["sectores"] if s.elegido], []
            )
            self.assertEqual(list(self.creadas[0].getFeatures()), [])
            self.assertEqual(list(self.creadas[1].getFeatures()), [])
        finally:
            restaurar()

    def test_cancelar_la_ventana_no_escribe_nada(self):
        ventana = self._ventana_falsa(aceptar=False)
        plugin, restaurar = self._plugin(self._sectores(), ventana)
        try:
            plugin._sembrar_con_linea([(10.0, 10.0), (90.0, 10.0)])
            self.assertEqual(list(self.creadas[0].getFeatures()), [])
            self.assertEqual(list(self.creadas[1].getFeatures()), [])
        finally:
            restaurar()

    def test_aceptar_sin_ningun_sector_marcado_no_escribe_nada(self):
        ventana = self._ventana_falsa(elegidos=[])
        plugin, restaurar = self._plugin(self._sectores(), ventana)
        try:
            plugin._sembrar_con_linea([(10.0, 10.0), (90.0, 10.0)])
            self.assertEqual(list(self.creadas[0].getFeatures()), [])
            self.assertEqual(list(self.creadas[1].getFeatures()), [])
        finally:
            restaurar()

    def test_las_casillas_deciden_que_capa_se_escribe(self):
        ventana = self._ventana_falsa(
            dibujar_lineas=False,
            **self._marco_regular(sep_lineas=20.0, sep_plantas=20.0,
                                  primera_linea=10.0, primera_planta=10.0),
        )
        plugin, restaurar = self._plugin(self._sectores(lado=100.0), ventana)
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            self.assertEqual(list(self.creadas[0].getFeatures()), [])
            self.assertEqual(len(list(self.creadas[1].getFeatures())), 25)
        finally:
            restaurar()

    def test_el_retiro_deja_sin_sembrar_la_franja_del_borde(self):
        """Con 20 m de retiro en un lote de 100, solo caben las líneas de dentro."""
        ventana = self._ventana_falsa(retiro=20.0, **self._marco_regular())
        plugin, restaurar = self._plugin(self._sectores(lado=100.0), ventana)
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            plantas = list(self.creadas[1].getFeatures())
            self.assertTrue(plantas)
            for f in plantas:
                p = f.geometry().asPoint()
                self.assertGreaterEqual(p.x(), 20.0 - 1e-6)
                self.assertLessEqual(p.x(), 80.0 + 1e-6)
                self.assertGreaterEqual(p.y(), 20.0 - 1e-6)
                self.assertLessEqual(p.y(), 80.0 + 1e-6)
        finally:
            restaurar()

    def test_el_retiro_guardado_en_el_sector_manda_sobre_el_de_la_ventana(self):
        """Si en la capa dice 20 m es porque allí hay un dren, y eso manda."""
        ventana = self._ventana_falsa(retiro=0.0, **self._marco_regular())
        plugin, restaurar = self._plugin(
            self._sectores(lado=100.0, retiro=20.0), ventana
        )
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            for f in list(self.creadas[1].getFeatures()):
                p = f.geometry().asPoint()
                self.assertGreaterEqual(p.x(), 20.0 - 1e-6)
                self.assertLessEqual(p.y(), 80.0 + 1e-6)
        finally:
            restaurar()

    def test_el_azimut_tecleado_manda_sobre_el_pulso(self):
        """Se dibuja torcido y se corrige a 90°: las líneas salen a 90°."""
        ventana = self._ventana_falsa(azimut=90.0, **self._marco_regular())
        plugin, restaurar = self._plugin(self._sectores(lado=100.0), ventana)
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (80.0, 37.0)])
            for f in list(self.creadas[0].getFeatures()):
                puntos = f.geometry().asPolyline()
                self.assertAlmostEqual(puntos[0].y(), puntos[-1].y(), places=6)
                self.assertAlmostEqual(abs(f["largo_m"]), 100.0, places=6)
        finally:
            restaurar()

    # --- uno, varios o todos ----------------------------------------------

    def test_la_ventana_recibe_todos_los_sectores_de_la_capa(self):
        ventana = self._ventana_falsa()
        plugin, restaurar = self._plugin(self._sectores(cuantos=3), ventana)
        try:
            plugin._sembrar_con_linea([(10.0, 10.0), (90.0, 10.0)])
            vistos = ventana.visto["sectores"]
            self.assertEqual(
                [s.nombre for s in vistos], ["Sector 1", "Sector 2", "Sector 3"]
            )
            # el del primer clic viene marcado, los demás no
            self.assertEqual([s.nombre for s in vistos if s.elegido], ["Sector 1"])
            for s in vistos:
                self.assertIsNotNone(s.marco, "cada sector trae su marco medido")
                self.assertAlmostEqual(s.area_ha, 1.0, places=6)
        finally:
            restaurar()

    def test_los_marcos_van_en_el_sistema_de_la_linea(self):
        """Medidos con la misma línea, dos lotes en fila salen uno tras otro.

        Es lo que permite que la ventana cuente y que la rejilla continua sea
        continua: si cada marco se midiera por su cuenta, todos arrancarían en
        cero y se pisarían.
        """
        ventana = self._ventana_falsa()
        plugin, restaurar = self._plugin(self._sectores(cuantos=2), ventana)
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            uno, dos = ventana.visto["sectores"]
            self.assertAlmostEqual(uno.marco.v_min, 0.0, places=6)
            self.assertAlmostEqual(uno.marco.v_max, 100.0, places=6)
            self.assertAlmostEqual(dos.marco.v_min, 100.0, places=6)
            self.assertAlmostEqual(dos.marco.v_max, 200.0, places=6)
        finally:
            restaurar()

    def test_se_siembran_los_sectores_que_se_marquen(self):
        ventana = self._ventana_falsa(
            elegidos=["Sector 1", "Sector 3"], **self._marco_regular()
        )
        plugin, restaurar = self._plugin(self._sectores(cuantos=3), ventana)
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            plantas = list(self.creadas[1].getFeatures())
            self.assertEqual(len(plantas), 200)
            self.assertEqual(
                sorted({f["sector"] for f in plantas}), ["Sector 1", "Sector 3"]
            )
        finally:
            restaurar()

    def test_con_todos_marcados_se_siembra_la_finca_entera(self):
        ventana = self._ventana_falsa(
            elegidos=["Sector 1", "Sector 2", "Sector 3"], **self._marco_regular()
        )
        plugin, restaurar = self._plugin(self._sectores(cuantos=3), ventana)
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            plantas = list(self.creadas[1].getFeatures())
            self.assertEqual(len(plantas), 300)
            self.assertEqual(len(list(self.creadas[0].getFeatures())), 30)
            cuenta = {}
            for f in plantas:
                cuenta[f["sector"]] = cuenta.get(f["sector"], 0) + 1
            self.assertEqual(cuenta, {f"Sector {i}": 100 for i in (1, 2, 3)})
        finally:
            restaurar()

    def test_los_identificadores_no_se_repiten_entre_sectores(self):
        ventana = self._ventana_falsa(
            elegidos=["Sector 1", "Sector 2"], **self._marco_regular()
        )
        plugin, restaurar = self._plugin(self._sectores(cuantos=2), ventana)
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            ids = [f["id"] for f in list(self.creadas[1].getFeatures())]
            self.assertEqual(len(set(ids)), len(ids))
            ids = [f["id"] for f in list(self.creadas[0].getFeatures())]
            self.assertEqual(len(set(ids)), len(ids))
        finally:
            restaurar()

    def test_la_rejilla_continua_alinea_las_filas_de_un_lote_al_otro(self):
        """Dos lotes con un camino de 5 m: las filas siguen la misma cuenta.

        Con rejilla continua las plantas del segundo lote caen en la
        prolongación de las del primero; con rejilla por sector, cada uno
        arranca de su lindero y quedan desfasadas.
        """
        marco = self._marco_regular()
        plugin, restaurar = self._plugin(
            self._sectores(cuantos=2, hueco=5.0),
            self._ventana_falsa(elegidos=["Sector 1", "Sector 2"], **marco),
        )
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            ys = sorted({round(f.geometry().asPoint().y(), 6)
                         for f in list(self.creadas[1].getFeatures())})
        finally:
            restaurar()
        # todas las filas caen en la misma cuadrícula de 10 m, camino incluido
        self.assertTrue(all(abs((y - ys[0]) % 10.0) < 1e-6 for y in ys))

        plugin, restaurar = self._plugin(
            self._sectores(cuantos=2, hueco=5.0),
            self._ventana_falsa(
                elegidos=["Sector 1", "Sector 2"], continua=False, **marco
            ),
        )
        try:
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            ys2 = sorted({round(f.geometry().asPoint().y(), 6)
                          for f in list(self.creadas[1].getFeatures())})
        finally:
            restaurar()
        # el segundo lote arranca de su propio lindero: 105 + 5 = 110, desfasado
        self.assertIn(110.0, ys2)
        self.assertNotIn(110.0, ys)

    # --- el puente con Agronomía ------------------------------------------

    def test_la_ventana_abre_con_el_marco_de_agronomia(self):
        from agroft_hidraulica.core import agronomia as ag

        ventana = self._ventana_falsa()
        plugin, restaurar = self._plugin(self._sectores(), ventana)
        try:
            plugin._datos_agronomia = ag.DatosAgronomicos(
                marco_plantas=9.0, marco_filas=7.8, cultivo="palma"
            )
            plugin._sembrar_con_linea([(10.0, 10.0), (90.0, 10.0)])
            base = ventana.visto["opciones"]
            self.assertAlmostEqual(base.sep_plantas, 9.0)
            self.assertAlmostEqual(base.sep_lineas, 7.8)
            # media separación al borde es lo que se replantea en campo
            self.assertAlmostEqual(base.primera_planta, 4.5)
            self.assertAlmostEqual(base.primera_linea, 3.9)
        finally:
            restaurar()

    def test_lo_sembrado_devuelve_a_agronomia_la_densidad_contada(self):
        """La cuenta del plano manda sobre la división del marco."""
        from agroft_hidraulica.core import agronomia as ag

        ventana = self._ventana_falsa(**self._marco_regular())
        plugin, restaurar = self._plugin(self._sectores(lado=100.0), ventana)
        try:
            plugin._datos_agronomia = ag.DatosAgronomicos(
                marco_plantas=9.0, marco_filas=9.0
            )
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            datos = plugin._datos_agronomia
            # 100 plantas en 1 ha, contadas; el marco de 10x10 daría lo mismo,
            # pero el marco que había puesto era 9x9 = 123 plantas/ha
            self.assertAlmostEqual(datos.densidad_real, 100.0, places=6)
            self.assertAlmostEqual(datos.plantas_por_ha, 100.0, places=6)
            self.assertAlmostEqual(datos.marco_plantas, 10.0)
            self.assertAlmostEqual(datos.marco_filas, 10.0)
            self.assertAlmostEqual(plugin._densidad_sembrada, 100.0, places=6)
        finally:
            restaurar()

    def test_con_varios_sectores_la_densidad_es_la_del_conjunto(self):
        """Plantas de todos entre hectáreas de todos, no la media de las medias."""
        ventana = self._ventana_falsa(
            elegidos=["Sector 1", "Sector 2"], **self._marco_regular()
        )
        # el segundo lote lleva 20 m de retiro, así que aporta muchas menos
        # plantas sobre la misma superficie
        plugin, restaurar = self._plugin(self._sectores(cuantos=2), ventana)
        try:
            capa = plugin.capa_sectores
            segundo = list(capa.getFeatures())[1]
            segundo["retiro_m"] = 20.0
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            plantas = list(self.creadas[1].getFeatures())
            cuenta = {}
            for f in plantas:
                cuenta[f["sector"]] = cuenta.get(f["sector"], 0) + 1
            self.assertEqual(cuenta["Sector 1"], 100)
            self.assertEqual(cuenta["Sector 2"], 36)
            # 136 plantas sobre 2 ha: la densidad del conjunto, no 100 ni 36
            self.assertAlmostEqual(plugin._densidad_sembrada, 68.0, places=6)
        finally:
            restaurar()

    def test_sin_haber_abierto_agronomia_la_densidad_se_guarda_igual(self):
        """No haber calculado todavía no puede perder la cuenta del plano."""
        ventana = self._ventana_falsa(**self._marco_regular())
        plugin, restaurar = self._plugin(self._sectores(lado=100.0), ventana)
        try:
            self.assertIsNone(plugin._datos_agronomia)
            plugin._sembrar_con_linea([(0.0, 0.0), (100.0, 0.0)])
            self.assertAlmostEqual(plugin._densidad_sembrada, 100.0, places=6)
        finally:
            restaurar()


class TestAgronomiaRecuerdaLoTecleado(unittest.TestCase):
    """Cerrar la ventana no puede borrar veinte campos, ni aceptando ni no."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        modulo = _modulo_plugin()

        cls.modulo = modulo
        cls.Plugin = modulo.AgroftHidraulica

    @staticmethod
    def _ventana_falsa(aceptar):
        from agroft_hidraulica.core import agronomia as ag

        class VentanaFalsa:
            visto = {}

            def __init__(self, _padre, **kwargs):
                VentanaFalsa.visto = dict(kwargs)

            def exec(self):
                return 1 if aceptar else 0

            def datos(self):
                return ag.DatosAgronomicos(cultivo="cacao", marco_plantas=3.0)

            def estado_clima(self):
                return {"latitud": -6.75, "celdas": {(0, "Kc"): "1.10"}}

            @property
            def resultado(self):
                return None

        return VentanaFalsa

    def _correr(self, aceptar):
        modulo = self.modulo
        original = modulo.DialogoAgronomia
        ventana = self._ventana_falsa(aceptar)
        modulo.DialogoAgronomia = ventana
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.abrir_agronomia()
            return plugin._datos_agronomia, plugin._clima_agronomia, ventana
        finally:
            modulo.DialogoAgronomia = original
            plugin.unload()

    def test_aceptando_se_guarda(self):
        datos, clima, _ = self._correr(True)
        self.assertEqual(datos.cultivo, "cacao")
        self.assertAlmostEqual(clima["latitud"], -6.75)

    def test_cancelando_tambien(self):
        """Se cancela para seguir mirando el plano, no para tirar los datos."""
        datos, clima, _ = self._correr(False)
        self.assertEqual(datos.cultivo, "cacao")
        self.assertAlmostEqual(clima["latitud"], -6.75)

    def test_la_segunda_vez_la_ventana_los_recibe(self):
        modulo = self.modulo
        original = modulo.DialogoAgronomia
        ventana = self._ventana_falsa(False)
        modulo.DialogoAgronomia = ventana
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            plugin.abrir_agronomia()
            plugin.abrir_agronomia()
            self.assertEqual(ventana.visto["datos"].cultivo, "cacao")
            self.assertAlmostEqual(ventana.visto["clima"]["latitud"], -6.75)
        finally:
            modulo.DialogoAgronomia = original
            plugin.unload()


class TestPuenteConAgronomia(unittest.TestCase):
    """Que la ventana de Agronomía recuerde y acepte la cuenta del plano."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if os.path.dirname(RAIZ) not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))

    def _ventana(self, **kwargs):
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        return DialogoAgronomia(None, **kwargs)

    def test_vuelve_a_abrirse_con_lo_que_se_tecleo(self):
        from agroft_hidraulica.core import agronomia as ag

        primera = self._ventana()
        try:
            primera.txt_cultivo.setText("cacao")
            primera.spn_sp.setValue(3.0)
            primera.spn_sf.setValue(3.0)
            primera.spn_q.setValue(2.5)
            primera.spn_n.setValue(2)
            primera.spn_jornada.setValue(12.0)
            datos = primera.datos()
        finally:
            primera.deleteLater()

        segunda = self._ventana(datos=datos)
        try:
            self.assertEqual(segunda.txt_cultivo.text(), "cacao")
            self.assertAlmostEqual(segunda.spn_sp.value(), 3.0)
            self.assertAlmostEqual(segunda.spn_sf.value(), 3.0)
            self.assertAlmostEqual(segunda.spn_q.value(), 2.5)
            self.assertEqual(segunda.spn_n.value(), 2)
            self.assertAlmostEqual(segunda.spn_jornada.value(), 12.0)
            self.assertIsInstance(segunda.datos(), ag.DatosAgronomicos)
        finally:
            segunda.deleteLater()

    def test_el_clima_tecleado_tambien_vuelve(self):
        """Doce meses de lluvia no se vuelven a teclear porque se cerró la ventana."""
        primera = self._ventana()
        try:
            primera.spn_lat.setValue(-6.75)
            for c in range(primera.tabla.columnCount()):
                cabecera = primera.tabla.horizontalHeaderItem(c)
                if cabecera is not None and cabecera.text() == "Kc":
                    primera.tabla.item(3, c).setText("1.15")
            estado = primera.estado_clima()
            datos = primera.datos()
        finally:
            primera.deleteLater()

        segunda = self._ventana(datos=datos, clima=estado)
        try:
            self.assertAlmostEqual(segunda.spn_lat.value(), -6.75, places=3)
            leido = segunda._celda(3, "Kc")
            self.assertAlmostEqual(leido, 1.15, places=3)
        finally:
            segunda.deleteLater()

    def test_la_densidad_contada_manda_en_el_caudal(self):
        from agroft_hidraulica.core import agronomia as ag

        marco = ag.DatosAgronomicos(marco_plantas=10.0, marco_filas=10.0)
        contada = ag.DatosAgronomicos(
            marco_plantas=10.0, marco_filas=10.0, densidad_real=86.0
        )
        self.assertAlmostEqual(marco.plantas_por_ha, 100.0)
        self.assertAlmostEqual(contada.plantas_por_ha, 86.0)
        # la dosis de una planta no cambia: su marco es el mismo
        self.assertAlmostEqual(contada.area_por_planta, marco.area_por_planta)
        r_marco = ag.calcular(marco)
        r_contada = ag.calcular(contada)
        self.assertAlmostEqual(r_contada.dosis_diaria_planta, r_marco.dosis_diaria_planta)
        self.assertAlmostEqual(
            r_contada.caudal_ha, r_marco.caudal_ha * 0.86, places=9
        )

    def test_la_ventana_la_ensena_y_dice_de_donde_sale(self):
        from agroft_hidraulica.core import agronomia as ag

        d = self._ventana(
            datos=ag.DatosAgronomicos(
                marco_plantas=10.0, marco_filas=10.0, densidad_real=86.0
            )
        )
        try:
            texto = d.lbl_marco.text()
            self.assertIn("86", texto)
            self.assertIn("contadas en el plano", texto)
            self.assertIn("100", texto)      # lo que daría el marco
        finally:
            d.deleteLater()

    def test_cambiar_el_marco_a_mano_anula_la_cuenta_del_plano(self):
        """Contadas con 10x10, no describen un 9x9: se vuelve al marco."""
        from agroft_hidraulica.core import agronomia as ag

        d = self._ventana(
            datos=ag.DatosAgronomicos(
                marco_plantas=10.0, marco_filas=10.0, densidad_real=86.0
            )
        )
        try:
            self.assertAlmostEqual(d.datos().densidad_real, 86.0)
            d.spn_sf.setValue(9.0)
            self.assertAlmostEqual(d.datos().densidad_real, 0.0)
            self.assertAlmostEqual(d.datos().plantas_por_ha, 10000.0 / 90.0, places=6)
            self.assertNotIn("contadas en el plano", d.lbl_marco.text())
        finally:
            d.deleteLater()


@unittest.skipIf(QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestInformesEnElPlugin(unittest.TestCase):
    """Presión nominal, golpe de ariete, metrado y memoria, desde la barra."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if RAIZ not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        from agroft_hidraulica.acciones import informes
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica
        cls.informes = informes

    _plugin_con_red = TestCicloVida._plugin_con_red

    def setUp(self):
        import tempfile
        from unittest import mock

        self.mock = mock
        self.dir = tempfile.mkdtemp()
        self.plugin, self.red, self._restaurar = self._plugin_con_red()

    def tearDown(self):
        self._restaurar()
        self.plugin.unload()

    def _dialogos(self, numero=5.0, aceptar=True, ruta="", filtro=""):
        """Sustituye las dos ventanas modales donde las usa el módulo."""
        entrada = self.mock.MagicMock()
        entrada.getDouble.return_value = (numero, aceptar)
        archivo = self.mock.MagicMock()
        archivo.getSaveFileName.return_value = (ruta, filtro)
        return (
            self.mock.patch.object(self.informes, "QInputDialog", entrada),
            self.mock.patch.object(self.informes, "QFileDialog", archivo),
        )

    def _log(self):
        return self.plugin.panel.log.toPlainText()

    def _resumen(self):
        """Todo lo que se ha escrito en el panel Resultados, pestaña que sea."""
        d = self.plugin.panel.dock_resultados
        return "\n".join(
            n.toPlainText()
            for n in (d.resumen, d.verificaciones, d.informe, d.informe_turnos)
        )

    # --- presión nominal y golpe de ariete -----------------------------

    def test_sin_calcular_pide_calcular(self):
        a, b = self._dialogos()
        with a, b:
            self.plugin.despachar("presiones")
        self.assertIn("Calcule primero", self._log())

    def test_tras_calcular_muestra_las_dos_tablas(self):
        self.plugin.correr_analisis("interno")
        a, b = self._dialogos(numero=4.0)
        with a, b:
            self.plugin.despachar("presiones")
        texto = self._resumen()
        self.assertIn("Presión nominal", texto)
        self.assertIn("Golpe de ariete", texto)
        self.assertEqual(self.plugin._tiempo_cierre_valvula, 4.0)

    def test_cancelar_no_cambia_nada(self):
        self.plugin.correr_analisis("interno")
        antes = self._resumen()
        a, b = self._dialogos(aceptar=False)
        with a, b:
            self.plugin.despachar("presiones")
        self.assertEqual(self._resumen(), antes)
        self.assertIsNone(self.plugin._tiempo_cierre_valvula)

    def test_calcular_avisa_de_la_clase_corta(self):
        from dataclasses import replace

        for t in self.red.tuberias():
            t.tuberia = replace(t.tuberia, pn_bar=1.0)     # 10 m: la fuente da 25
        self.plugin.correr_analisis("interno")
        self.assertIn("presión nominal", self._log())

    # --- metrado --------------------------------------------------------

    def test_metrado_en_excel(self):
        ruta = os.path.join(self.dir, "metrado.xlsx")
        a, b = self._dialogos(numero=5.0, ruta=ruta)
        with a, b:
            self.plugin.despachar("metrado")
        self.assertTrue(os.path.isfile(ruta))
        self.assertIn("Metrado guardado", self._log())
        self.assertAlmostEqual(
            self.plugin._metrado.totales()[0].cantidad, 40.0 * 1.05, places=6
        )
        self.assertEqual(self.plugin._desperdicio_metrado, 5.0)

    def test_metrado_en_csv_por_el_filtro(self):
        ruta = os.path.join(self.dir, "metrado")
        a, b = self._dialogos(ruta=ruta, filtro="CSV para Excel en español (*.csv)")
        with a, b:
            self.plugin.despachar("metrado")
        self.assertTrue(os.path.isfile(ruta + ".csv"))

    def test_metrado_sin_ruta_solo_lo_muestra(self):
        a, b = self._dialogos(ruta="")
        with a, b:
            self.plugin.despachar("metrado")
        self.assertIn("Metrado", self._resumen())
        self.assertEqual(os.listdir(self.dir), [])

    def test_metrado_con_capas_que_no_son_capas(self):
        """Las capas del doble no tienen getFeatures: no hay sectores, y ya."""
        self.assertEqual(self.plugin._sectores_de_capas(), ({}, {}))

    # --- memoria --------------------------------------------------------

    def test_memoria_en_pdf(self):
        self.plugin.correr_analisis("interno")
        ruta = os.path.join(self.dir, "memoria.pdf")
        a, b = self._dialogos(ruta=ruta)
        with a, b:
            self.plugin.despachar("memoria")
        with open(ruta, "rb") as fh:
            self.assertEqual(fh.read(5), b"%PDF-")
        self.assertIn("Memoria de cálculo guardada", self._log())

    def test_la_memoria_lleva_lo_calculado(self):
        self.plugin.correr_analisis("interno")
        html = self.plugin.componer_memoria()
        self.assertIn("Resultados hidráulicos", html)
        self.assertIn("solver interno", html)

    def test_adt_de_la_red_entera_sin_turnos(self):
        self.plugin.correr_analisis("interno")
        self.plugin.calcular_adt()
        texto = self.plugin.panel.salida_adt.toPlainText()
        self.assertNotIn("TURNO DE DISEÑO", texto)
        self.assertIn("BOMBAS QUE SIRVEN", texto)

    def test_adt_del_turno_mas_exigente(self):
        import copy

        from agroft_hidraulica.core import solver as solver_mod

        chico = copy.deepcopy(self.red)
        for nid in [f"E{i}" for i in range(11, 21)]:
            del chico.nodos[nid]
            del chico.tramos["T" + nid[1:]]
        grande = copy.deepcopy(self.red)
        solver_mod.resolver(chico)
        solver_mod.resolver(grande)
        self.plugin._redes_turnos = [(1, chico), (2, grande)]
        self.plugin.calcular_adt()
        texto = self.plugin.panel.salida_adt.toPlainText()
        self.assertIn("TURNO DE DISEÑO: T2", texto)
        self.assertIn("ADT POR TURNO", texto)
        self.assertEqual(self.plugin._turno_diseno, 2)
        self.assertAlmostEqual(self.plugin.res_adt.caudal_m3s,
                               sum(n.caudal_emitido_m3s or 0 for n in grande.nodos.values()
                                   if n.es_consumo))
        self.assertIn("ADT por turno", self.plugin.componer_memoria())

    def test_memoria_sin_calcular_avisa_y_sale_igual(self):
        ruta = os.path.join(self.dir, "memoria.odt")
        a, b = self._dialogos(ruta=ruta)
        with a, b:
            self.plugin.despachar("memoria")
        self.assertIn("no está calculada", self._log())
        self.assertTrue(os.path.isfile(ruta))


class _TareaFalsa:
    """`QgsTask.fromFunction` de mentira: no corre hasta que se le pide."""

    creadas = []

    def __init__(self, descripcion, funcion, on_finished=None):
        self.descripcion = descripcion
        self.funcion = funcion
        self.on_finished = on_finished
        _TareaFalsa.creadas.append(self)

    @classmethod
    def fromFunction(cls, descripcion, funcion, on_finished=None):
        return cls(descripcion, funcion, on_finished)

    def correr(self):
        try:
            resultado = self.funcion(self)
        except Exception as exc:  # noqa: BLE001
            self.on_finished(exc, None)
        else:
            self.on_finished(None, resultado)


class _GestorFalso:
    def __init__(self):
        self.tareas = []

    def addTask(self, tarea):
        self.tareas.append(tarea)
        return True


@unittest.skipIf(QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestCalculoEnSegundoPlano(unittest.TestCase):
    """EPANET corre en un QgsTask y el resto llega cuando la tarea termina."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = _preparar_entorno()
        if RAIZ not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        modulo = _modulo_plugin()
        from agroft_hidraulica.gis import tareas

        cls.Plugin = modulo.AgroftHidraulica
        cls.modulo = modulo
        cls.tareas = tareas

    _plugin_con_red = TestCicloVida._plugin_con_red

    def setUp(self):
        from unittest import mock

        self.plugin, self.red, self._restaurar = self._plugin_con_red()
        self.gestor = _GestorFalso()
        ep = self.modulo.epanet_mod
        solver = self.modulo.solver_mod

        def simular(red, *a, **k):
            solver.resolver(red)
            return ep.ResultadoEpanet(True, "epyt", [])

        self.parches = [
            mock.patch.object(self.tareas, "_gestor", lambda: self.gestor),
            mock.patch.object(sys.modules["qgis.core"], "QgsTask", _TareaFalsa,
                              create=True),
            mock.patch.object(ep, "simular", simular),
            mock.patch.object(ep, "detectar_motor",
                              lambda *a, **k: ep.MotorInfo(True, "epyt", "prueba")),
            mock.patch.object(ep, "version_del_motor", lambda *a, **k: "2.3.5"),
        ]
        for p in self.parches:
            p.start()

    def tearDown(self):
        for p in reversed(self.parches):
            p.stop()
        self._restaurar()
        if not self.plugin._descargado:
            self.plugin.unload()

    def _log(self):
        return self.plugin.panel.log.toPlainText()

    def test_lanzar_no_bloquea_y_terminar_publica(self):
        self.plugin.correr_analisis("epanet")
        self.assertEqual(len(self.gestor.tareas), 1, "no se lanzó la tarea")
        self.assertIsNone(self.plugin.res_solver, "calculó en el hilo de la interfaz")
        self.assertIn("segundo plano", self._log())
        self.gestor.tareas[0].correr()
        self.assertIsNotNone(self.plugin.res_solver)
        self.assertIsNone(self.plugin._tarea_calculo)
        self.assertIn("EPANET 2.3.5", self.plugin._etiqueta_motor)
        self.assertIn("Simulación con epyt", self._log())

    def test_no_se_lanzan_dos_a_la_vez(self):
        self.plugin.correr_analisis("epanet")
        self.plugin.correr_analisis("epanet")
        self.assertEqual(len(self.gestor.tareas), 1)
        self.assertIn("en curso", self._log())

    def test_un_error_del_motor_llega_al_panel(self):
        self.plugin.correr_analisis("epanet")
        tarea = self.gestor.tareas[0]
        tarea.funcion = lambda _t: (_ for _ in ()).throw(RuntimeError("DLL rota"))
        tarea.correr()
        self.assertIn("DLL rota", self._log())
        self.assertIsNone(self.plugin._tarea_calculo)

    def test_si_se_descarga_el_plugin_la_vuelta_no_toca_nada(self):
        self.plugin.correr_analisis("epanet")
        self.plugin.unload()
        self.gestor.tareas[0].correr()          # no debe reventar
        self.assertIsNone(self.plugin.res_solver)

    def test_un_resultado_viejo_no_pisa_uno_nuevo(self):
        self.plugin.correr_analisis("epanet")
        vieja = self.gestor.tareas[0]
        self.plugin.red = object()               # otro análisis tomó el relevo
        vieja.correr()
        self.assertIsNone(self.plugin.res_solver)

    def test_comparar_dda_y_pda_en_segundo_plano(self):
        self.plugin.despachar("comparar")
        self.assertEqual(len(self.gestor.tareas), 1)
        self.assertIsNone(self.plugin._comparacion)
        self.gestor.tareas[0].correr()
        self.assertIsNotNone(self.plugin._comparacion)
        self.assertTrue(self.plugin._comparacion.ok)
        self.assertIn(
            "DDA contra PDA", self.plugin.panel.dock_resultados.verificaciones.toPlainText()
        )
        self.assertIsNone(self.plugin._tarea_calculo)
        self.assertIn("Comparación DDA y PDA", self.plugin.componer_memoria())

    def test_comparar_sin_epanet_lo_dice(self):
        from unittest import mock

        ep = self.modulo.epanet_mod
        sin = ep.MotorInfo(False, "interno", "No se encontró EPANET.")
        with mock.patch.object(ep, "detectar_motor", lambda *a, **k: sin):
            self.plugin.despachar("comparar")
        self.assertEqual(self.gestor.tareas, [])
        self.assertIn("necesita EPANET", self._log())

    def test_sin_gestor_calcula_en_el_acto(self):
        with __import__("unittest").mock.patch.object(self.tareas, "_gestor", lambda: None):
            self.plugin.correr_analisis("epanet")
        self.assertEqual(self.gestor.tareas, [])
        self.assertIsNotNone(self.plugin.res_solver)


if __name__ == "__main__":
    unittest.main(verbosity=2)
