"""Dibujar con la digitalización de QGIS en vez de con las herramientas propias.

Las herramientas propias (`HerramientaPolilinea`, `HerramientaPunto`) capturan
los clics a mano. Estas dejan la captura a QGIS: el panel de digitalización
avanzada (distancia, ángulo, X/Y, paralela, perpendicular), el trazado sobre
otras capas, los arcos y el autoensamblado del proyecto. Al terminar emiten lo
mismo que las propias, `capturada(list)` con los vértices en el CRS del lienzo
o `colocado(x, y)` para un punto, así que el generador que viene después no se
entera de con qué se dibujó.

Es la forma en que trabaja AGROFT Caseta. La tubería llegó en la 0.137.0; el
resto de las herramientas de dibujo, en la 0.138.0.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple

from qgis.core import QgsGeometry, QgsPointXY
from qgis.gui import QgsMapToolCapture, QgsMapToolDigitizeFeature
from qgis.PyQt.QtCore import Qt, pyqtSignal

from ..core import geometria as geo
from ..core.i18n import tr

LINEA, POLIGONO, PUNTO = "linea", "poligono", "punto"
_MODOS = {LINEA: "CaptureLine", POLIGONO: "CapturePolygon", PUNTO: "CapturePoint"}


def modo_captura(tipo: str):
    """CaptureMode de QGIS para «linea», «poligono» o «punto» (Qt6 o QGIS 3)."""
    nombre = _MODOS[tipo]
    enumerado = getattr(QgsMapToolCapture, "CaptureMode", None)
    if enumerado is not None and hasattr(enumerado, nombre):
        return getattr(enumerado, nombre)
    return getattr(QgsMapToolCapture, nombre)


def _modo_linea():
    return modo_captura(LINEA)


def _tecla(nombre: str):
    clave = getattr(Qt, "Key", Qt)
    return getattr(clave, nombre)


def _sin_repetidos(coords):
    limpias: List[Tuple[float, float]] = []
    for c in coords:
        if not limpias or abs(c[0] - limpias[-1][0]) > 1e-9 or abs(c[1] - limpias[-1][1]) > 1e-9:
            limpias.append(c)
    return limpias


def vertices(geometria: Optional[QgsGeometry], poligono: bool = False) -> List[Tuple[float, float]]:
    """Los vértices de una línea o del anillo exterior de un polígono.

    Los arcos se pasan a tramos rectos. Una geometría múltiple se toma por su
    primera parte. El anillo se devuelve sin repetir el primer vértice al
    final, como lo entrega la herramienta propia. Sin geometría o con menos
    vértices de los que hacen falta (2 en una línea, 3 en un polígono), lista
    vacía.
    """
    if geometria is None or geometria.isEmpty():
        return []
    g = geometria                         # ya es una copia: la de elemento.geometry()
    try:
        g.convertToStraightSegment()      # los arcos, a tramos rectos; lo recto no cambia
    except (AttributeError, TypeError):
        pass
    if poligono:
        if g.isMultipart():
            partes = g.asMultiPolygon()
            anillos = partes[0] if partes else []
        else:
            anillos = g.asPolygon()
        puntos = anillos[0] if anillos else []
        coords = _sin_repetidos([(p.x(), p.y()) for p in puntos])
        if len(coords) > 1 and coords[0] == coords[-1]:
            coords = coords[:-1]
        return coords if len(coords) >= 3 else []
    if g.isMultipart():
        partes = g.asMultiPolyline()
        puntos = partes[0] if partes else []
    else:
        puntos = g.asPolyline()
    coords = _sin_repetidos([(p.x(), p.y()) for p in puntos])
    return coords if len(coords) >= 2 else []


class _BaseQgis(QgsMapToolDigitizeFeature):
    """Lo común: la capa, la salida en el CRS del lienzo, Esc y las teclas propias.

    No añade nada a la capa: QgsMapToolDigitizeFeature solo digitaliza (el que
    añade es QgsMapToolAddFeature). La capa tiene que estar en edición, porque
    QGIS no deja digitalizar sobre una que no lo está; el plugin la pone en
    edición igual al escribir el dibujo.
    """

    cancelada = pyqtSignal()
    #: Esc sin nada a medias: soltar la herramienta, como en las propias
    salir = pyqtSignal()

    #: lo que las herramientas propias reciben del plugin; aquí no se usan,
    #: pero el plugin los asigna a cualquier herramienta activa
    enganche_local = None
    tolerancia_px = 12.0
    mostrar_atajos = True
    seguir_borde = True
    enganchar_todo = False

    tipo = LINEA

    def __init__(self, canvas, cad_dock, capa, ayuda: str = "",
                 teclas: Optional[Dict[object, Callable[[], object]]] = None):
        super().__init__(canvas, cad_dock, modo_captura(self.tipo))
        self.canvas_ = canvas
        self.capa = capa
        self.ayuda = ayuda
        #: teclas propias de la herramienta (la H del portalateral)
        self.teclas = dict(teclas or {})
        self.setLayer(capa)
        self.digitizingCompleted.connect(self._al_terminar)

    def a_lienzo(self, coords: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
        """De las coordenadas de la capa a las del lienzo, que es lo que esperan
        los generadores (el plugin las pasa luego al CRS de la red)."""
        salida = []
        for x, y in coords:
            p = self.toMapCoordinates(self.capa, QgsPointXY(x, y))
            salida.append((p.x(), p.y()))
        return salida

    def _al_terminar(self, elemento) -> None:  # pragma: no cover - cada clase
        raise NotImplementedError

    def _vacia(self) -> bool:
        try:
            return self.size() == 0
        except (AttributeError, RuntimeError, TypeError):
            return True

    def keyPressEvent(self, evento):
        """Esc sin nada dibujado suelta la herramienta; con algo, QGIS lo cancela."""
        clave = evento.key()
        if clave in self.teclas:
            self.teclas[clave]()
            self._mostrar_estado()
            evento.accept()
            return
        if clave == _tecla("Key_Escape") and self._vacia():
            self.salir.emit()
            evento.accept()
            return
        super().keyPressEvent(evento)

    def activate(self):
        super().activate()
        self._mostrar_estado()
        try:
            self.canvas_.setFocus()
        except (AttributeError, RuntimeError):
            pass

    def _mostrar_estado(self) -> None:
        try:
            self.canvas_.window().statusBar().showMessage(self.mensaje_estado())
        except (AttributeError, RuntimeError):
            pass

    def mensaje_estado(self) -> str:
        return tr("{ayuda}: digitalización de QGIS. Panel de digitalización avanzada para distancia "
                  "y ángulo; clic derecho termina, Esc cancela.").format(ayuda=self.ayuda)


def resumen_por_omision(ayuda: str, coords, poligono: bool = False) -> str:
    """Lo que se lee mientras se dibuja: el largo, o el área si es un polígono."""
    if poligono:
        area = geo.area_poligono(list(coords)) if len(coords) >= 3 else 0.0
        return tr("{ayuda}: {n} vértices, {ha:.3f} ha").format(
            ayuda=ayuda, n=len(coords), ha=area / 10000.0)
    largo = geo.longitud(list(coords)) if len(coords) > 1 else 0.0
    return tr("{ayuda}: {largo:.1f} m").format(ayuda=ayuda, largo=largo)


class CapturaLineaQgis(_BaseQgis):
    """Una línea (o un polígono, en la subclase) entregada en `capturada`.

    Con `max_puntos` (2 en la bomba y la válvula) el trazo termina solo al
    poner el último vértice, como en las herramientas propias.

    Mientras se dibuja, `resumen(coords)` dice lo que va saliendo (el largo, las
    salidas y los laterales del portalateral, los emisores del lateral) en la
    barra de estado y en el recuadro junto al cursor, como en las propias.
    """

    capturada = pyqtSignal(list)
    tipo = LINEA

    def __init__(self, canvas, cad_dock, capa, ayuda: str = "", max_puntos: int = 0,
                 teclas: Optional[Dict[object, Callable[[], object]]] = None,
                 resumen: Optional[Callable[[list], str]] = None,
                 vista_previa: Optional[Callable[[list], tuple]] = None):
        super().__init__(canvas, cad_dock, capa, ayuda, teclas)
        self.max_puntos = max_puntos
        self.resumen = resumen
        #: (laterales, hidrante) en el CRS del lienzo para lo que se va dibujando
        self.vista_previa = vista_previa
        self._cuadro = None
        self._banda_previa = None
        self._marca_hidrante = None
        self.ultimo_resumen = ""
        self.ultima_vista = ([], None)

    # -- lo que se va dibujando -------------------------------------------------

    def vertices_en_curso(self, cursor=None) -> List[Tuple[float, float]]:
        """Los vértices ya puestos (en el CRS del lienzo) y, si se da, el cursor."""
        try:
            curva = self.captureCurve()
            puntos = [(p.x(), p.y()) for p in curva.points()] if curva is not None else []
        except (AttributeError, RuntimeError, TypeError):
            puntos = []
        coords = self.a_lienzo(puntos)
        if cursor is not None and coords:
            coords.append((cursor.x(), cursor.y()))
        return coords

    def texto_resumen(self, coords) -> str:
        texto = None
        if self.resumen is not None:
            try:
                texto = self.resumen(coords)
            except Exception:  # noqa: BLE001 - un resumen roto no impide dibujar
                texto = None
        if texto:
            return texto
        return resumen_por_omision(self.ayuda, coords, poligono=self.tipo == POLIGONO)

    def cadCanvasMoveEvent(self, evento):
        super().cadCanvasMoveEvent(evento)
        try:
            cursor = evento.mapPoint()
            pixel = evento.pos()
        except AttributeError:
            return
        coords = self.vertices_en_curso(cursor)
        if not coords:
            self._ocultar_cuadro()
            self._borrar_previa()
            return
        self._pintar_previa(coords)
        self.ultimo_resumen = self.texto_resumen(coords)
        try:
            self.canvas_.window().statusBar().showMessage(self.ultimo_resumen)
        except (AttributeError, RuntimeError):
            pass
        if not self.mostrar_atajos:
            self._ocultar_cuadro()
            return
        if self._cuadro is None:
            try:
                from .cuadro_medida import CuadroMedida

                self._cuadro = CuadroMedida(self.canvas_)
            except (RuntimeError, TypeError, AttributeError):
                return
        try:
            self._cuadro.mostrar([self.ultimo_resumen, self.atajos()], pixel)
        except (RuntimeError, TypeError, AttributeError):
            pass

    # -- la vista previa de los laterales --------------------------------------

    def _pintar_previa(self, coords) -> None:
        if self.vista_previa is None:
            return
        try:
            laterales, hidrante = self.vista_previa(coords)
        except Exception:  # noqa: BLE001 - la vista previa nunca impide dibujar
            laterales, hidrante = [], None
        self.ultima_vista = (laterales, hidrante)
        try:
            from qgis.core import QgsCoordinateReferenceSystem
            from qgis.gui import QgsRubberBand, QgsVertexMarker

            from qgis.PyQt.QtGui import QColor

            from .herramientas import GEOM_LINEA

            if self._banda_previa is None:
                self._banda_previa = QgsRubberBand(self.canvas_, GEOM_LINEA)
                # naranja casi opaco: se tiene que ver sobre una imagen de satélite
                self._banda_previa.setColor(QColor(255, 140, 0, 220))
                self._banda_previa.setWidth(2)
            self._banda_previa.reset(GEOM_LINEA)
            if laterales:
                geometria = QgsGeometry.fromMultiPolylineXY(
                    [[QgsPointXY(*p) for p in seg] for seg in laterales])
                self._banda_previa.addGeometry(geometria, QgsCoordinateReferenceSystem(), True)
            if hidrante is not None:
                if self._marca_hidrante is None:
                    self._marca_hidrante = QgsVertexMarker(self.canvas_)
                    caja = getattr(getattr(QgsVertexMarker, "IconType", QgsVertexMarker),
                                   "ICON_BOX", None)
                    if caja is not None:
                        self._marca_hidrante.setIconType(caja)
                    self._marca_hidrante.setIconSize(14)
                    self._marca_hidrante.setPenWidth(3)
                    from qgis.PyQt.QtGui import QColor

                    self._marca_hidrante.setColor(QColor(124, 58, 237))
                self._marca_hidrante.setCenter(QgsPointXY(*hidrante))
                self._marca_hidrante.show()
            elif self._marca_hidrante is not None:
                self._marca_hidrante.hide()
        except (RuntimeError, TypeError, AttributeError, ImportError):
            return

    def _borrar_previa(self) -> None:
        self.ultima_vista = ([], None)
        try:
            from .herramientas import GEOM_LINEA

            if self._banda_previa is not None:
                self._banda_previa.reset(GEOM_LINEA)
            if self._marca_hidrante is not None:
                self._marca_hidrante.hide()
        except (RuntimeError, TypeError, AttributeError, ImportError):
            return

    def atajos(self) -> str:
        texto = tr("Clic derecho: terminar · Esc: cancelar · panel CAD: d, a, x, y · T: trazado")
        if self.teclas:
            texto = tr("H: cambia el hidrante · ") + texto
        return texto

    def _ocultar_cuadro(self) -> None:
        if self._cuadro is not None:
            try:
                self._cuadro.ocultar()
            except (RuntimeError, AttributeError):
                pass

    def deactivate(self):
        self._borrar_previa()
        for nombre in ("_banda_previa", "_marca_hidrante"):
            objeto = getattr(self, nombre, None)
            if objeto is not None:
                try:
                    self.canvas_.scene().removeItem(objeto)
                except (RuntimeError, AttributeError, TypeError):
                    pass
                setattr(self, nombre, None)
        if self._cuadro is not None:
            try:
                self._cuadro.desmontar()
            except (RuntimeError, AttributeError):
                pass
            self._cuadro = None
        super().deactivate()

    def _al_terminar(self, elemento) -> None:
        try:
            geometria = elemento.geometry()
        except AttributeError:
            geometria = None
        coords = vertices(geometria, poligono=self.tipo == POLIGONO)
        if not coords:
            self.cancelada.emit()
            return
        self.capturada.emit(self.a_lienzo(coords))

    def cadCanvasReleaseEvent(self, evento):
        super().cadCanvasReleaseEvent(evento)
        if self.max_puntos and not self._vacia() and self.size() >= self.max_puntos:
            self.terminar_ya()
        if self._vacia():                  # terminado o cancelado con el clic derecho
            self._borrar_previa()
            self._ocultar_cuadro()

    def keyPressEvent(self, evento):
        super().keyPressEvent(evento)
        if self._vacia():                  # Esc: la captura se canceló
            self._borrar_previa()
            self._ocultar_cuadro()

    def terminar_ya(self) -> bool:
        """Cierra el trazo sin esperar al clic derecho. True si lo entregó."""
        try:
            curva = self.captureCurve()
            geometria = QgsGeometry(curva.clone())
        except (AttributeError, RuntimeError, TypeError):
            return False
        coords = vertices(geometria)
        try:
            self.stopCapturing()
        except (AttributeError, RuntimeError):
            pass
        if not coords:
            self.cancelada.emit()
            return False
        self.capturada.emit(self.a_lienzo(coords))
        return True


class CapturaPoligonoQgis(CapturaLineaQgis):
    """La subunidad y el fundo: el anillo, sin repetir el primer vértice."""

    tipo = POLIGONO


class CapturaPuntoQgis(_BaseQgis):
    """Un nodo de un clic (emisor, reservorio, tanque), entregado en `colocado`."""

    colocado = pyqtSignal(float, float)
    tipo = PUNTO

    def _al_terminar(self, elemento) -> None:
        try:
            geometria = elemento.geometry()
        except AttributeError:
            geometria = None
        if geometria is None or geometria.isEmpty():
            self.cancelada.emit()
            return
        try:
            punto = geometria.asPoint()
        except (AttributeError, TypeError, ValueError):
            self.cancelada.emit()
            return
        (x, y), = self.a_lienzo([(punto.x(), punto.y())])
        self.colocado.emit(x, y)

    def mensaje_estado(self) -> str:
        return tr("{ayuda}: digitalización de QGIS. Clic para colocarlo (con el panel de "
                  "digitalización avanzada, en coordenadas exactas); Esc suelta la herramienta."
                  ).format(ayuda=self.ayuda)


#: las herramientas de QGIS, para reconocerlas en el plugin
CLASES = (CapturaLineaQgis, CapturaPoligonoQgis, CapturaPuntoQgis)
