"""Herramientas de dibujo sobre el lienzo de QGIS.

  HerramientaPolilinea   captura genérica con banda elástica y enganche
  HerramientaLateral     dibuja un lateral y genera sus emisores
  HerramientaPortalateral dibuja un portalateral, sus salidas y sus laterales
  HerramientaSector      dibuja el polígono del sector de riego
  HerramientaBomba       dibuja la bomba: succión, impulsión y su curva
  HerramientaEmisor      coloca un emisor suelto con un clic
  HerramientaFuente      coloca el reservorio (riego por gravedad)

Todas dibujan en tiempo real la longitud acumulada y el número de emisores que
resultaría, para que el usuario vea el efecto antes de soltar el clic.
"""

from __future__ import annotations

from typing import Callable, List, Optional

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.core import QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapTool, QgsMapToolEmitPoint, QgsRubberBand, QgsVertexMarker

from ..compat import (
    BOTON_DERECHO,
    BOTON_IZQUIERDO,
    CURSOR_CRUZ,
    LINEA_DISCONTINUA,
    TECLA_ENTER,
    TECLA_ENTER_NUM,
    TECLA_ESC,
    TECLA_RETROCESO,
    TECLA_SUPRIMIR,
    buscar_enum,
    tipo_geometria,
    vivo,
)
from ..core import geometria as geo
from ..core import sectorizar as sec_mod
from .cuadro_medida import CuadroMedida, lineas_de_medida

GEOM_LINEA = tipo_geometria("Line")
GEOM_POLIGONO = tipo_geometria("Polygon")
ICONO_CRUZ = buscar_enum(QgsVertexMarker, "ICON_CROSS")


COLOR_LINEA = QColor(220, 30, 30, 200)
COLOR_TEMP = QColor(220, 120, 30, 140)
COLOR_BOMBA = QColor(190, 30, 190, 210)
COLOR_REFERENCIA = QColor(224, 138, 30, 230)   # el ámbar del icono
COLOR_VALVULA = QColor(180, 83, 9, 215)

# Cada elemento se dibuja con su icono: en una red con miles de puntos, la
# fuente y el bombeo tienen que distinguirse de un vistazo del resto.
ICONOS = {
    "cruz": "ICON_CROSS",
    "aspa": "ICON_X",
    "caja": "ICON_BOX",
    "circulo": "ICON_CIRCLE",
    "triangulo": "ICON_TRIANGLE",
    "triangulo_inv": "ICON_INVERTED_TRIANGLE",
    "rombo": "ICON_RHOMBUS",
    "doble_triangulo": "ICON_DOUBLE_TRIANGLE",
}


def icono(nombre: str):
    """Tipo de icono de QgsVertexMarker, o la cruz si esa forma no existe."""
    valor = buscar_enum(QgsVertexMarker, ICONOS.get(nombre, "ICON_CROSS"))
    return valor if valor is not None else ICONO_CRUZ


def crear_indicador(canvas):
    """Marcador de enganche de QGIS, el mismo que usan sus herramientas.

    Sin él el usuario no sabe si el vértice se pegó al nodo o quedó a un píxel,
    que es justo la diferencia entre una red conectada y una que no lo está.
    """
    try:
        from qgis.gui import QgsSnapIndicator

        return QgsSnapIndicator(canvas)
    except Exception:  # noqa: BLE001 - es solo ayuda visual
        return None


#: Si las herramientas del plugin consultan además el enganche de QGIS.
#:
#: Va apagado por omisión desde la 0.8.2. `snapToMap()` hace que QGIS construya
#: el índice de enganche del proyecto, y ahí se han visto cierres en seco —no
#: una excepción de Python, sino una violación de acceso en C++— con esta traza:
#:
#:     QgsSnappingUtils::prepareIndex
#:     QgsSnappingUtils::locatorForLayer
#:     QgsPointLocator::QgsPointLocator
#:     QgsCoordinateTransform::transformPolygon
#:     QgsCoordinateReferenceSystem::operator==
#:
#: Un `try/except` no sirve de nada contra eso: cuando el fallo es del lado de
#: C++, el intérprete ya no está para atraparlo. La única defensa es no llamar.
#:
#: El plugin no lo necesita: `gis.enganche.EngancheLocal` hace lo mismo sobre las
#: capas de la red con geometría de Python puro, sin transformaciones de CRS ni
#: punteros a capas que pueden haber dejado de existir.
USAR_ENGANCHE_DEL_PROYECTO = False


def buscar_enganche(canvas, evento):
    """Coincidencia de enganche de QGIS bajo el cursor, o None.

    Solo se consulta si `USAR_ENGANCHE_DEL_PROYECTO` está encendido; ver la nota
    de esa constante para saber por qué no lo está.
    """
    if not USAR_ENGANCHE_DEL_PROYECTO:
        return None
    try:
        utils = canvas.snappingUtils()
        if utils is None:
            return None
        return utils.snapToMap(evento.pos())
    except (AttributeError, RuntimeError):
        return None


class MezclaEnganche:
    """Enganche para las herramientas: el del plugin y, si se pide, el de QGIS.

    El del plugin va primero y es el que se usa siempre: depende solo de la
    geometría de las capas de la red, así que no puede fallar por la
    configuración del proyecto ni por una capa que ya no existe. El de QGIS
    queda detrás y apagado por omisión —ver `USAR_ENGANCHE_DEL_PROYECTO`—.
    """

    enganche_local = None          # lo asigna el plugin al activar la herramienta
    tolerancia_px = 12.0

    def _iniciar_enganche(self, canvas, color=QColor(200, 0, 200, 230)):
        self.indicador = crear_indicador(canvas)
        self.marcador_local = QgsVertexMarker(canvas)
        tipo = buscar_enum(QgsVertexMarker, "ICON_BOX")
        if tipo is not None:
            self.marcador_local.setIconType(tipo)
        self.marcador_local.setColor(color)
        self.marcador_local.setIconSize(14)
        self.marcador_local.setPenWidth(3)
        self.marcador_local.hide()

    def _ocultar_enganche(self):
        mostrar_enganche(self.indicador, None)
        try:
            self.marcador_local.hide()
        except (AttributeError, RuntimeError):
            pass

    def _quitar_marcadores_enganche(self):
        self._ocultar_enganche()
        try:
            self.canvas.scene().removeItem(self.marcador_local)
        except (AttributeError, RuntimeError):
            pass

    def _tolerancia_mapa(self) -> float:
        try:
            return float(self.canvas.mapUnitsPerPixel()) * self.tolerancia_px
        except (AttributeError, TypeError, ValueError):
            return 0.0

    def punto_enganchado(self, evento) -> QgsPointXY:
        """Punto del evento, enganchado al nodo o al segmento más cercano.

        Manda el enganche propio del plugin. El de QGIS solo se consulta si está
        encendido y el propio no encontró nada, nunca al revés: el que conecta
        la red es el que conoce sus nodos.
        """
        p = self.toMapCoordinates(evento.pos())
        local = self.enganche_local
        if p is None or local is None or local.vacio:
            return self._enganche_de_qgis(evento) or p
        propia = local.enganchar(p.x(), p.y(), self._tolerancia_mapa())
        if propia is None:
            try:
                self.marcador_local.hide()
            except (AttributeError, RuntimeError):
                pass
            return self._enganche_de_qgis(evento) or p
        enganchado = QgsPointXY(propia.x, propia.y)
        try:
            self.marcador_local.setCenter(enganchado)
            self.marcador_local.show()
        except (AttributeError, RuntimeError):
            pass
        return enganchado

    def _enganche_de_qgis(self, evento):
        """Punto enganchado por el proyecto, o None si no hay o está apagado."""
        coincidencia = buscar_enganche(self.canvas, evento)
        mostrar_enganche(self.indicador, coincidencia)
        if coincidencia is not None:
            try:
                if coincidencia.isValid():
                    return coincidencia.point()
            except (AttributeError, RuntimeError):
                return None
        return None


def con_mayusculas(evento) -> bool:
    """True si el evento llegó con Mayús pulsada."""
    return _con_modificador(evento, "ShiftModifier")


def con_control(evento) -> bool:
    """True si el evento llegó con Ctrl pulsada."""
    return _con_modificador(evento, "ControlModifier")


def _con_modificador(evento, nombre: str) -> bool:
    marca = buscar_enum(Qt, nombre)
    try:
        return bool(evento.modifiers() & marca)
    except (AttributeError, TypeError):
        return False


class MezclaLongitudFija:
    """Restringe cada vértice a una longitud fija desde el vértice anterior.

    Es el dibujo de replanteo: la dirección se apunta con el ratón, que es lo
    que el ratón sabe hacer, y la medida la pone el número. Con 100 m fijos,
    cinco clics dejan una matriz de 500 m exactos y el campo «longitud» sale de
    la geometría, sin corregir nada a mano después.

    Tres detalles que se decidieron pensando en el campo:

    * El PRIMER vértice es libre y se engancha. Es el que ancla la conducción a
      la fuente o al hidrante, y ahí no hay longitud que restringir todavía.
    * **Ctrl** libera el vértice: vuelve el enganche y la longitud la pone el
      ratón. Hace falta para cerrar el último tramo justo en el nodo que ya
      existe, que casi nunca cae a una distancia redonda.
    * **Mayús** ajusta la dirección a múltiplos de `paso_azimut` (15° de
      fábrica), con o sin longitud fija. Libre por omisión, porque el trazo de
      una zanja es el que es; ajustado cuando se busca el ángulo redondo.

    Con la restricción activa el enganche se descarta a propósito: si un nodo a
    12 píxeles pudiera ganarle a los 100 m pedidos, la longitud dejaría de ser
    fija sin que se viera en pantalla, y eso es peor que no tenerla.
    """

    paso_azimut = geo.PASO_AZIMUT

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        #: lo que se lleva tecleado en el mapa, sin confirmar
        self._tecleado = ""
        #: la longitud tecleada ya confirmada. None = manda la del panel
        self._tecleada = None
        #: dónde estaba el cursor la última vez, SIN restringir: de ahí sale la
        #: dirección cuando la distancia se teclea en vez de señalarse
        self._cursor = None
        #: el punto al que iría el vértice ahora mismo, ya restringido
        self._punto_final = None
        #: posición del cursor en píxeles, para colgar de ahí el cuadro
        self._pixel = None
        self._cuadro = None

    def longitud_del_panel(self) -> float:
        """Metros por vértice configurados en el panel. Las hijas la resuelven."""
        return 0.0

    def longitud_fija(self) -> float:
        """La que manda ahora: la tecleada en el mapa, si la hay, o la del panel."""
        if self._tecleada is not None:
            return self._tecleada
        return self.longitud_del_panel()

    def _restriccion(self, evento) -> tuple:
        """(longitud, paso de ángulo) que se aplican a este evento."""
        largo = 0.0 if con_control(evento) else max(0.0, self.longitud_fija())
        paso = self.paso_azimut if con_mayusculas(evento) else 0.0
        return largo, paso

    def punto_enganchado(self, evento) -> QgsPointXY:
        p = super().punto_enganchado(evento)
        if p is not None:
            self._cursor = p
        if p is None or not self.puntos:
            self._punto_final = p
            return p
        largo, paso = self._restriccion(evento)
        if largo > 0 or paso > 0:
            p = self._restringido(p, largo, paso)
        self._punto_final = p
        return p

    def _restringido(self, p: QgsPointXY, largo: float, paso: float) -> QgsPointXY:
        anterior = self.puntos[-1]
        x, y = geo.punto_restringido(
            (anterior.x(), anterior.y()), (p.x(), p.y()), largo, paso
        )
        return QgsPointXY(x, y)

    # -- el cuadro flotante --------------------------------------------------

    def canvasMoveEvent(self, evento):
        super().canvasMoveEvent(evento)
        try:
            self._pixel = evento.pos()
        except AttributeError:
            self._pixel = None
        self.refrescar_cuadro()

    def cuadro(self):
        """El cuadro flotante, creándolo la primera vez que hace falta.

        Se crea tarde y no en el constructor porque una herramienta puede vivir
        sin que nadie llegue a dibujar con ella, y porque así el cuadro nace con
        el lienzo ya montado.
        """
        if self._cuadro is None and vivo(self.canvas):
            try:
                self._cuadro = CuadroMedida(self.canvas)
            except (RuntimeError, TypeError):  # pragma: no cover - lienzo raro
                return None
        return self._cuadro if vivo(self._cuadro) else None

    def datos_del_cuadro(self) -> list:
        """Las líneas que toca enseñar ahora mismo."""
        largo = 0.0
        azimut = None
        if self.puntos and self._punto_final is not None:
            anterior = (self.puntos[-1].x(), self.puntos[-1].y())
            actual = (self._punto_final.x(), self._punto_final.y())
            largo = geo.distancia(anterior, actual)
            if largo > 0:
                azimut = geo.azimut_norte(anterior, actual)
        return lineas_de_medida(
            tecleado=self._tecleado,
            fija=max(0.0, self.longitud_fija()),
            largo=largo,
            azimut=azimut,
            total=self.longitud_actual() + largo,
            tramos=len(self.puntos),
            paso_azimut=self.paso_azimut,
        )

    def refrescar_cuadro(self) -> None:
        """Lo enseña junto al cursor, o lo esconde si no hay nada que decir."""
        cuadro = self.cuadro()
        if cuadro is None:
            return
        if not self.puntos and not self._tecleado:
            cuadro.ocultar()
            return
        cuadro.mostrar(self.datos_del_cuadro(), self._pixel)

    # -- teclear la distancia sobre el mapa ---------------------------------

    def keyPressEvent(self, evento):
        """Teclear la medida mientras se dibuja, como en un CAD.

        Se escriben los metros y se pulsa Intro: el vértice cae a esa distancia
        exacta en la dirección en la que esté el cursor. Es la forma de trabajar
        de quien viene de AutoCAD, y evita tener que fijar la longitud en el
        panel antes de empezar.

        Mientras hay algo tecleado, Retroceso borra cifras y Esc descarta lo
        tecleado; solo cuando no hay nada a medio escribir vuelven a hacer lo de
        siempre —quitar el último vértice y cancelar el dibujo—, que es lo que
        espera quien no está usando esto.
        """
        texto = (evento.text() or "").strip()
        if texto.isdigit() or (texto in (".", ",") and self._tecleado):
            self._tecleado += "." if texto == "," else texto
            self._refrescar_medida()
            return
        clave = evento.key()
        if self._tecleado:
            if clave in (TECLA_RETROCESO, TECLA_SUPRIMIR):
                self._tecleado = self._tecleado[:-1]
                self._refrescar_medida()
                return
            if clave == TECLA_ESC:
                self._tecleado = ""
                self._refrescar_medida()
                return
            if clave in (TECLA_ENTER, TECLA_ENTER_NUM):
                self.confirmar_tecleado()
                return
        super().keyPressEvent(evento)

    def confirmar_tecleado(self) -> bool:
        """Fija la distancia tecleada y, si se puede, clava ya el vértice.

        Devuelve True si el vértice quedó puesto. Teclear 0 suelta la
        restricción: se vuelve a dibujar a pulso sin tocar el panel.
        """
        try:
            valor = float(self._tecleado)
        except ValueError:
            self._tecleado = ""
            return False
        self._tecleado = ""
        self._tecleada = max(0.0, valor)
        if self._tecleada <= 0 or not self.puntos or self._cursor is None:
            self._refrescar_medida()
            return False
        self.agregar_vertice(self._restringido(self._cursor, self._tecleada, 0.0))
        self._punto_final = self.puntos[-1]
        self._refrescar_medida()
        return True

    def _refrescar_medida(self) -> None:
        """La barra de estado y el cuadro flotante dicen lo mismo, siempre."""
        self.mostrar_estado(self.mensaje_estado(self.longitud_actual()))
        self.refrescar_cuadro()

    def limpiar(self) -> None:
        """Al terminar o cancelar se olvida lo tecleado: manda otra vez el panel."""
        self._tecleado = ""
        self._tecleada = None
        self._cursor = None
        self._punto_final = None
        cuadro = self._cuadro if vivo(self._cuadro) else None
        if cuadro is not None:
            cuadro.ocultar()
        super().limpiar()

    def activate(self):
        """Al activarla, el teclado va al lienzo.

        Las teclas de la medida las recibe la herramienta del mapa, y eso solo
        pasa si el foco está en el lienzo. Si el usuario venía de teclear en el
        panel, el foco se queda allí y teclear sobre el mapa no haría nada: es
        el tipo de fallo que se achaca a que «no funciona».
        """
        super().activate()
        try:
            self.canvas.setFocus()
        except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
            pass

    def deactivate(self):
        """Al soltar la herramienta el cuadro se va con ella."""
        cuadro = self._cuadro if vivo(self._cuadro) else None
        if cuadro is not None:
            cuadro.desmontar()
        self._cuadro = None
        super().deactivate()

    def nota_restriccion(self) -> str:
        """Lo que se lee en la barra de estado sobre las restricciones en curso."""
        if self._tecleado:
            return (
                f"Tecleando {self._tecleado} m: Intro clava el vértice a esa "
                "distancia, Esc descarta lo tecleado."
            )
        largo = max(0.0, self.longitud_fija())
        if largo <= 0:
            return (
                "Teclee los metros y pulse Intro para clavar el vértice a esa "
                f"distancia. Mayús ajusta la dirección a múltiplos de {self.paso_azimut:g}°."
            )
        origen = "tecleada" if self._tecleada is not None else "del panel"
        return (
            f"Longitud fija {largo:g} m por vértice ({origen}): Ctrl libera el "
            f"vértice (y devuelve el enganche), Mayús ajusta a {self.paso_azimut:g}°, "
            "teclear otra medida e Intro la cambia."
        )


def mostrar_enganche(indicador, coincidencia) -> None:
    if indicador is None:
        return
    try:
        if coincidencia is None:
            indicador.setVisible(False)
        else:
            indicador.setMatch(coincidencia)
    except (AttributeError, RuntimeError, TypeError):
        pass


class HerramientaPolilinea(MezclaEnganche, QgsMapTool):
    """Captura una polilínea: clic izquierdo agrega vértice, derecho termina.

    Emite `capturada(list)` con una lista de tuplas (x, y) en el CRS del
    proyecto. Esc cancela.
    """

    capturada = pyqtSignal(list)
    cancelada = pyqtSignal()

    geom_banda = GEOM_LINEA
    min_puntos = 2
    max_puntos = 0            # 0 = sin límite; se cierra con clic derecho

    def __init__(self, canvas: QgsMapCanvas, ayuda: str = ""):
        super().__init__(canvas)
        self.canvas = canvas
        self.ayuda = ayuda
        self.puntos: List[QgsPointXY] = []
        self.banda = QgsRubberBand(canvas, self.geom_banda)
        self.banda.setColor(COLOR_LINEA)
        self.banda.setWidth(2)
        self.banda_temp = QgsRubberBand(canvas, GEOM_LINEA)
        self.banda_temp.setColor(COLOR_TEMP)
        self.banda_temp.setWidth(1)
        self.banda_temp.setLineStyle(LINEA_DISCONTINUA)
        self.marcadores: List[QgsVertexMarker] = []
        self._iniciar_enganche(canvas)
        self.setCursor(CURSOR_CRUZ)

    # -- utilidades ---------------------------------------------------------

    def _marcar(self, punto: QgsPointXY) -> None:
        m = QgsVertexMarker(self.canvas)
        m.setCenter(punto)
        if ICONO_CRUZ is not None:
            m.setIconType(ICONO_CRUZ)
        m.setColor(COLOR_LINEA)
        m.setIconSize(10)
        m.setPenWidth(2)
        self.marcadores.append(m)

    def limpiar(self) -> None:
        self.puntos = []
        self.banda.reset(self.geom_banda)
        self.banda_temp.reset(GEOM_LINEA)
        for m in self.marcadores:
            self.canvas.scene().removeItem(m)
        self.marcadores = []
        self._ocultar_enganche()

    def longitud_actual(self, extra: Optional[QgsPointXY] = None) -> float:
        pts = [(p.x(), p.y()) for p in self.puntos]
        if extra is not None:
            pts.append((extra.x(), extra.y()))
        return geo.longitud(pts) if len(pts) > 1 else 0.0

    def mensaje_estado(self, largo: float) -> str:
        base = f"{largo:.1f} m"
        return f"{self.ayuda} — {base}. Clic derecho para terminar, Esc para cancelar."

    def mostrar_estado(self, texto: str) -> None:
        """Escribe en la barra de estado de QGIS, si la hay."""
        try:
            self.canvas.window().statusBar().showMessage(texto)
        except AttributeError:
            pass

    def agregar_vertice(self, punto: QgsPointXY) -> None:
        """Clava un vértice: la lista, la banda elástica y su marca.

        Va aparte del clic porque el vértice también puede venir de teclear la
        distancia, y las dos formas tienen que dejar exactamente lo mismo.
        """
        self.puntos.append(punto)
        self.banda.addPoint(punto, True)
        self._marcar(punto)

    # -- eventos ------------------------------------------------------------

    def canvasMoveEvent(self, evento):
        # el enganche se calcula y se pinta siempre, también antes del primer
        # vértice: así el usuario ve a qué se va a pegar antes de hacer clic
        p = self.punto_enganchado(evento)
        if not self.puntos:
            return
        self.banda_temp.reset(GEOM_LINEA)
        self.banda_temp.addPoint(self.puntos[-1], False)
        self.banda_temp.addPoint(p, True)
        largo = self.longitud_actual(p)
        self.mostrar_estado(self.mensaje_estado(largo))

    def canvasReleaseEvent(self, evento):
        if evento.button() == BOTON_IZQUIERDO:
            p = self.punto_enganchado(evento)
            self.agregar_vertice(p)
            if self.max_puntos and len(self.puntos) >= self.max_puntos:
                self.terminar()
        elif evento.button() == BOTON_DERECHO:
            self.terminar()

    def keyPressEvent(self, evento):
        if evento.key() == TECLA_ESC:
            self.limpiar()
            self.cancelada.emit()
        elif evento.key() in (TECLA_RETROCESO, TECLA_SUPRIMIR) and self.puntos:
            self.puntos.pop()
            self.banda.reset(self.geom_banda)
            for p in self.puntos:
                self.banda.addPoint(p, True)
            if self.marcadores:
                self.canvas.scene().removeItem(self.marcadores.pop())
        elif evento.key() in (TECLA_ENTER, TECLA_ENTER_NUM):
            self.terminar()

    def terminar(self):
        if len(self.puntos) < self.min_puntos:
            self.limpiar()
            self.cancelada.emit()
            return
        coords = [(p.x(), p.y()) for p in self.puntos]
        self.limpiar()
        self.capturada.emit(coords)

    def deactivate(self):
        self.limpiar()
        self._quitar_marcadores_enganche()
        super().deactivate()


class HerramientaLateral(HerramientaPolilinea):
    """Dibuja un lateral y llama al generador al terminar."""

    def __init__(self, canvas, obtener_config: Callable[[], object], al_generar: Callable):
        super().__init__(canvas, "Lateral de riego")
        self.obtener_config = obtener_config
        self.capturada.connect(self._procesar)
        self._al_generar = al_generar

    def mensaje_estado(self, largo: float) -> str:
        cfg = self.obtener_config()
        n = geo.n_puntos_espaciados(largo, getattr(cfg, "separacion", 1.0) or 1.0)
        q = 0.0
        emisor = getattr(cfg, "emisor", None)
        if emisor is not None:
            q = n * emisor.q_nom_lh / 1000.0
        return (
            f"Lateral: {largo:.1f} m — {n} emisores — {q:.2f} m3/h. "
            "Clic derecho para terminar, Esc para cancelar."
        )

    def _procesar(self, coords):
        self._al_generar(coords)


class HerramientaPortalateral(HerramientaPolilinea):
    """Dibuja un portalateral y llama al generador al terminar."""

    def __init__(self, canvas, obtener_config: Callable[[], object], al_generar: Callable):
        super().__init__(canvas, "Portalateral")
        self.obtener_config = obtener_config
        self.capturada.connect(self._procesar)
        self._al_generar = al_generar

    def mensaje_estado(self, largo: float) -> str:
        cfg = self.obtener_config()
        sep = getattr(cfg, "separacion_laterales", 1.0) or 1.0
        n = geo.n_puntos_espaciados(largo, sep)
        lados = getattr(cfg, "lados", "ambos")
        if lados == "auto":
            cuantos = f"hasta {n * 2} laterales (los decide el sector)"
        else:
            cuantos = f"{n * (2 if lados == 'ambos' else 1)} laterales"
        return (
            f"Portalateral: {largo:.1f} m — {n} salidas — {cuantos}. "
            "Clic derecho para terminar, Esc para cancelar."
        )

    def _procesar(self, coords):
        self._al_generar(coords)


class HerramientaTuberia(MezclaLongitudFija, HerramientaPolilinea):
    """Dibuja una tubería de conducción (matriz, secundaria, impulsión).

    Es la única con longitud fija por vértice, porque es la que se replantea:
    una matriz se mide en tramos de la longitud del tubo o de la estaca, y el
    lateral en cambio sale de la separación de emisores, que ya la pone el panel.
    """

    def __init__(self, canvas, obtener_config: Callable[[], object], al_generar: Callable):
        super().__init__(canvas, "Tubería de conducción")
        self.obtener_config = obtener_config
        self.capturada.connect(self._procesar)
        self._al_generar = al_generar

    def longitud_del_panel(self) -> float:
        cfg = self.obtener_config()
        try:
            return float(getattr(cfg, "longitud_fija", 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def mensaje_estado(self, largo: float) -> str:
        cfg = self.obtener_config()
        tipo = getattr(getattr(cfg, "tipo", None), "value", "tubería")
        vertices = len(self.puntos)
        detalle = f"{largo:.1f} m"
        if self.longitud_fija() > 0 and vertices:
            detalle += f" en {vertices} tramo(s)"
        return (
            f"{tipo.capitalize()}: {detalle}. {self.nota_restriccion()} "
            "Clic derecho para terminar, Esc para cancelar."
        )

    def _procesar(self, coords):
        self._al_generar(coords)


class HerramientaBomba(HerramientaPolilinea):
    """Dibuja la bomba con dos clics: succión e impulsión.

    En EPANET la bomba es un tramo, no un nodo: va del punto del que aspira al
    punto del que arranca la red. Por eso no basta con un clic.
    """

    min_puntos = 2
    max_puntos = 2

    def __init__(self, canvas, obtener_config: Callable[[], object], al_generar: Callable):
        super().__init__(canvas, "Bomba")
        self.obtener_config = obtener_config
        self.capturada.connect(self._procesar)
        self._al_generar = al_generar
        self.banda.setColor(COLOR_BOMBA)
        self.banda.setWidth(4)

    def mensaje_estado(self, largo: float) -> str:
        cfg = self.obtener_config()
        curva = getattr(cfg, "curva", None)
        detalle = ""
        if curva is not None and not curva.vacia:
            n = getattr(cfg, "velocidad", 1.0) or 1.0
            detalle = (
                f" — cierre {curva.carga(0.0, n):.1f} m, "
                f"máximo {curva.q_max() * n * 1000:.2f} L/s"
            )
        if not self.puntos:
            return "Bomba: primer clic en la succión (pozo o reservorio)." + detalle
        return "Bomba: segundo clic donde arranca la red." + detalle

    def _procesar(self, coords):
        self._al_generar(coords)


class HerramientaSector(HerramientaPolilinea):
    """Dibuja el polígono de un sector de riego.

    Es el lindero que después recorta los laterales, así que conviene trazarlo
    por el borde real de la parcela: calles, drenes, cerco.
    """

    geom_banda = GEOM_POLIGONO
    min_puntos = 3

    def __init__(self, canvas, al_generar: Callable):
        super().__init__(canvas, "Sector de riego")
        self.capturada.connect(self._procesar)
        self._al_generar = al_generar

    def mensaje_estado(self, largo: float) -> str:
        pts = [(p.x(), p.y()) for p in self.puntos]
        area = geo.area_poligono(pts) if len(pts) >= 3 else 0.0
        return (
            f"Sector: {len(pts)} vértices — {area / 10000.0:.3f} ha. "
            "Clic derecho para cerrar el polígono, Esc para cancelar."
        )

    def _procesar(self, coords):
        self._al_generar(coords)


class HerramientaPunto(MezclaEnganche, QgsMapToolEmitPoint):
    """Coloca un nodo suelto con un clic, respetando el enganche.

    Lleva un marcador de vista previa bajo el cursor con la forma y el color del
    elemento que se va a colocar, para que no haya duda de si se está poniendo
    un emisor, un reservorio o la succión de la bomba.
    """

    colocado = pyqtSignal(float, float)

    def __init__(
        self,
        canvas: QgsMapCanvas,
        ayuda: str = "",
        forma: str = "cruz",
        color: QColor = COLOR_LINEA,
        tamano: int = 12,
        engancha: bool = True,
    ):
        super().__init__(canvas)
        self.canvas = canvas
        self.ayuda = ayuda
        self.engancha = engancha
        self._iniciar_enganche(canvas)
        self.vista_previa = QgsVertexMarker(canvas)
        tipo = icono(forma)
        if tipo is not None:
            self.vista_previa.setIconType(tipo)
        self.vista_previa.setColor(color)
        self.vista_previa.setFillColor(color)
        self.vista_previa.setIconSize(tamano)
        self.vista_previa.setPenWidth(3)
        self.setCursor(CURSOR_CRUZ)

    def _mover_vista_previa(self, punto):
        try:
            self.vista_previa.setCenter(punto)
        except (AttributeError, RuntimeError):
            pass

    def _quitar_vista_previa(self):
        try:
            self.canvas.scene().removeItem(self.vista_previa)
        except (AttributeError, RuntimeError):
            pass

    def punto_del_evento(self, evento) -> QgsPointXY:
        """Enganchado o crudo, según para qué sirva la herramienta.

        Señalar un tramo para partirlo es el caso que obliga a poder no usar el
        enganche general: ahí manda el vértice, así que el clic se iría al nodo
        del extremo y partir en un extremo no parte nada.

        Pero «sin el enganche general» no es lo mismo que «sin enganche». Quien
        crea la herramienta puede darle un `enganche_propio`, una función
        (x, y, tolerancia) que devuelve el punto al que engancharse según sus
        propias reglas —para partir, los cruces, los nodos sueltos y los codos
        que están sobre esa misma tubería—. La vista previa, el resaltado y el
        clic salen todos de aquí, así que los tres ven el mismo punto: lo que se
        ve bajo el cursor es exactamente donde se va a cortar.
        """
        if self.engancha:
            return self.punto_enganchado(evento)
        crudo = self.toMapCoordinates(evento.pos())
        propio = getattr(self, "enganche_propio", None)
        if propio is None or crudo is None:
            return crudo
        try:
            q = propio(crudo.x(), crudo.y(), self._tolerancia_mapa())
        except Exception:  # noqa: BLE001 - el enganche nunca puede romper el clic
            q = None
        if q is None:
            self._marcar_enganche(None)
            return crudo
        enganchado = QgsPointXY(q[0], q[1])
        self._marcar_enganche(enganchado)
        return enganchado

    def _marcar_enganche(self, punto):
        try:
            if punto is None:
                self.marcador_local.hide()
            else:
                self.marcador_local.setCenter(punto)
                self.marcador_local.show()
        except (AttributeError, RuntimeError):
            pass

    def canvasMoveEvent(self, evento):
        p = self.punto_del_evento(evento)
        if p is not None:
            self._mover_vista_previa(p)
        try:
            self.canvas.window().statusBar().showMessage(self.ayuda)
        except AttributeError:
            pass

    def canvasReleaseEvent(self, evento):
        if evento.button() != BOTON_IZQUIERDO:
            return
        p = self.punto_del_evento(evento)
        self._ocultar_enganche()
        self.colocado.emit(p.x(), p.y())

    def deactivate(self):
        self._quitar_marcadores_enganche()
        self._quitar_vista_previa()
        super().deactivate()


class HerramientaEmisor(HerramientaPunto):
    def __init__(self, canvas, al_colocar: Callable[[float, float], None]):
        super().__init__(
            canvas,
            "Emisor suelto: clic para colocarlo.",
            forma="aspa",
            color=QColor(20, 140, 60, 220),
            tamano=10,
        )
        self.colocado.connect(al_colocar)


class HerramientaSenalar(HerramientaPunto):
    """Señala un elemento que ya existe: no coloca nada, elige.

    La usan borrar, invertir, partir, unir y el perfil. Cada una llega con su
    forma y su color, para que se vea en el cursor qué se va a hacer con el
    siguiente clic.

    Y lleva **resaltado**: mientras el ratón se mueve pregunta a quien la creó
    qué geometría está debajo y la dibuja encima del mapa. Sin eso, señalar es a
    ciegas —no hay forma de saber qué lateral se va a borrar hasta después de
    borrarlo—, que es justo lo que se le pedía al enganche en las herramientas
    de dibujo.
    """

    def __init__(
        self,
        canvas,
        al_señalar: Callable[[float, float], None],
        ayuda: str,
        forma: str = "caja",
        color: QColor = COLOR_TEMP,
        engancha: bool = False,
        resaltar: Optional[Callable] = None,
        enganche_propio: Optional[Callable] = None,
    ):
        super().__init__(canvas, ayuda, forma=forma, color=color, tamano=14,
                         engancha=engancha)
        self.colocado.connect(al_señalar)
        #: función (x, y, tolerancia) -> (x, y) | None con reglas propias
        self.enganche_propio = enganche_propio
        #: función (x, y) -> lista de polilíneas [[(x, y), …], …] a resaltar
        self.resaltar = resaltar
        self._color_resalte = QColor(color)
        self._color_resalte.setAlpha(150)
        self.banda_resalte = QgsRubberBand(canvas, GEOM_LINEA)
        self.banda_resalte.setColor(self._color_resalte)
        self.banda_resalte.setWidth(7)
        self._ultimo_resalte = None

    def canvasMoveEvent(self, evento):
        super().canvasMoveEvent(evento)
        if self.resaltar is None:
            return
        p = self.punto_del_evento(evento)
        if p is None:
            return
        try:
            partes = self.resaltar(p.x(), p.y())
        except Exception:  # noqa: BLE001 - resaltar nunca puede romper el dibujo
            partes = None
        self._pintar_resalte(partes)

    def _pintar_resalte(self, partes):
        """Redibuja solo si cambió: repintar en cada píxel parpadea."""
        clave = None if not partes else tuple(tuple(p) for p in partes)
        if clave == self._ultimo_resalte:
            return
        self._ultimo_resalte = clave
        try:
            self.banda_resalte.reset(GEOM_LINEA)
            if not partes:
                return
            for i, parte in enumerate(partes):
                for punto in parte:
                    self.banda_resalte.addPoint(QgsPointXY(*punto), False, i)
                self.banda_resalte.addPoint(QgsPointXY(*parte[-1]), True, i)
        except (AttributeError, RuntimeError, TypeError, IndexError):
            pass

    def limpiar(self):
        self._ultimo_resalte = None
        try:
            self.banda_resalte.reset(GEOM_LINEA)
        except (AttributeError, RuntimeError):
            pass

    def canvasReleaseEvent(self, evento):
        super().canvasReleaseEvent(evento)
        # tras la operación la red cambió: lo resaltado ya no vale
        self.limpiar()

    def deactivate(self):
        self.limpiar()
        try:
            self.canvas.scene().removeItem(self.banda_resalte)
        except (AttributeError, RuntimeError):
            pass
        super().deactivate()


class HerramientaTanque(HerramientaPunto):
    """Depósito con nivel: se coloca de un clic, como el reservorio.

    Un tanque es un nodo, no un tramo: lo que lo separa del reservorio no es
    dónde está sino que tiene volumen, y eso son datos del formulario, no
    geometría.
    """

    def __init__(self, canvas, al_colocar: Callable[[float, float], None]):
        super().__init__(
            canvas,
            "Tanque: clic donde está el depósito.",
            forma="caja",
            color=QColor(14, 116, 144, 230),
            tamano=16,
        )
        self.colocado.connect(al_colocar)


class HerramientaLineaReferencia(HerramientaPolilinea):
    """Dos clics que fijan la dirección de la rejilla al sectorizar.

    No dibuja nada que se guarde: la línea es un dato de entrada que muere al
    aceptar la ventana. Se traza sobre lo que marque la dirección en el campo
    —una calle de palmas, el camino, el dren— y toda la rejilla sale paralela a
    ella. El primer clic manda además dónde se ancla, que es lo que importa
    cuando se corta por separación fija.
    """

    min_puntos = 2
    max_puntos = 2

    def __init__(self, canvas, al_generar: Callable):
        super().__init__(canvas, "Línea de referencia")
        self.capturada.connect(al_generar)
        self.banda.setColor(COLOR_REFERENCIA)
        self.banda.setWidth(3)
        self.paso_angulo = sec_mod.PASO_ANGULO
        self._azimut = 0.0

    def punto_enganchado(self, evento) -> QgsPointXY:
        """El enganche de siempre y, con Mayús, el ajuste por ángulo.

        Libre por omisión y ajustado con Mayús, y no al revés: la dirección de
        una calle de palmas es la que sea —37.4°, no 45°—, así que forzar el
        múltiplo por omisión estorbaría casi siempre. Cuando lo que se busca SÍ
        es un ángulo redondo, o el paralelo exacto a un lindero, Mayús lo clava.

        El ajuste conserva la longitud del trazo y solo gira el segundo punto,
        que es lo que hace que la línea siga saliendo de donde se pinchó.
        """
        p = super().punto_enganchado(evento)
        if p is not None and self.puntos:
            origen = (self.puntos[0].x(), self.puntos[0].y())
            actual = (p.x(), p.y())
            if self._con_mayusculas(evento) and self.paso_angulo > 0:
                largo = geo.distancia(origen, actual)
                if largo > 0:
                    az = sec_mod.ajustar_azimut(
                        sec_mod.azimut_de(origen, actual), self.paso_angulo
                    )
                    actual = sec_mod.punto_con_azimut(origen, az, largo)
                    p = QgsPointXY(*actual)
            self._azimut = sec_mod.azimut_de(origen, actual)
        return p

    @staticmethod
    def _con_mayusculas(evento) -> bool:
        return con_mayusculas(evento)

    @property
    def azimut(self) -> float:
        """El azimut del trazo, en grados desde el norte. Para quien lo lea."""
        return self._azimut

    def mensaje_estado(self, largo: float) -> str:
        return (
            f"Línea de referencia: azimut {self._azimut:.1f}°, {largo:.1f} m. "
            f"Mantenga Mayús para ajustar a múltiplos de {self.paso_angulo:g}°. "
            "Dos clics en la dirección de las líneas de siembra o del camino."
        )


class HerramientaValvula(HerramientaPolilinea):
    """Dibuja la válvula con dos clics, porque en EPANET es un tramo.

    Es lo mismo que pasa con la bomba: una válvula no está *en* un punto, va
    *entre* dos, y lo que hace es imponer una condición de uno a otro. Se dibuja
    corta, sobre la tubería que regula.
    """

    min_puntos = 2
    max_puntos = 2

    def __init__(self, canvas, obtener_config: Callable[[], object], al_generar: Callable):
        super().__init__(canvas, "Válvula")
        self.obtener_config = obtener_config
        self.capturada.connect(self._procesar)
        self._al_generar = al_generar
        self.banda.setColor(COLOR_VALVULA)
        self.banda.setWidth(4)

    def mensaje_estado(self, largo: float) -> str:
        cfg = self.obtener_config()
        tipo = getattr(cfg, "tipo_valvula", None)
        detalle = ""
        if tipo is not None:
            consigna = getattr(cfg, "consigna", 0.0)
            detalle = f" — {tipo.etiqueta}, consigna {consigna:g} {tipo.unidad_consigna}"
        if not self.puntos:
            return "Válvula: primer clic aguas arriba." + detalle
        return "Válvula: segundo clic aguas abajo." + detalle

    def _procesar(self, coords):
        self._al_generar(coords)


class HerramientaFuente(HerramientaPunto):
    """Reservorio, canal o cisterna: riego por gravedad, sin bomba."""

    def __init__(self, canvas, al_colocar: Callable[[float, float], None]):
        super().__init__(
            canvas,
            "Reservorio: clic donde está el espejo de agua.",
            forma="triangulo_inv",
            color=QColor(20, 90, 200, 230),
            tamano=16,
        )
        self.colocado.connect(al_colocar)
