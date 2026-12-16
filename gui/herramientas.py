"""Herramientas de dibujo sobre el lienzo de QGIS.

  HerramientaPolilinea   captura genérica con banda elástica y enganche
  HerramientaLateral     dibuja un lateral y genera sus emisores
  HerramientaPortalateral dibuja un portalateral, sus salidas y sus laterales
  HerramientaSector      dibuja el polígono de la subunidad de riego
  HerramientaBomba       dibuja la bomba: succión, impulsión y su curva
  HerramientaEmisor      coloca un emisor suelto con un clic
  HerramientaFuente      coloca el reservorio (riego por gravedad)

Todas dibujan en tiempo real la longitud acumulada y el número de emisores que
resultaría, para que el usuario vea el efecto antes de soltar el clic.
"""

from __future__ import annotations

from ..core.registro import silenciado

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
    TECLA_H,
    TECLA_RETROCESO,
    TECLA_SUPRIMIR,
    buscar_enum,
    tipo_geometria,
    vivo,
)
from ..core import geometria as geo
from ..core import sectorizar as sec_mod
from .cuadro_medida import CuadroMedida, lineas_de_medida
from ..core.i18n import tr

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
        silenciado()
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
    #: el último enganche propio que se encontró (None si no se enganchó)
    ultima_coincidencia = None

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
        self.ultima_coincidencia = None
        if p is None or local is None or local.vacio:
            return self._enganche_de_qgis(evento) or p
        propia = local.enganchar(p.x(), p.y(), self._tolerancia_mapa())
        self.ultima_coincidencia = propia
        if propia is None:
            try:
                self.marcador_local.hide()
            except (AttributeError, RuntimeError):
                pass
            return self._enganche_de_qgis(evento) or p
        enganchado = QgsPointXY(propia.x, propia.y)
        try:
            # caja en vértices y bordes, triángulo en el centro de un segmento
            forma = "ICON_TRIANGLE" if getattr(propia, "clase", "") == "centro" else "ICON_BOX"
            tipo = buscar_enum(QgsVertexMarker, forma)
            if tipo is not None:
                self.marcador_local.setIconType(tipo)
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
    #: True = la dirección se ajusta siempre a `paso_azimut`, sin Mayús; Ctrl
    #: la suelta. Lo pone el panel en las herramientas que lo ofrecen.
    azimut_siempre = False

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
        control = con_control(evento)
        largo = 0.0 if control else max(0.0, self.longitud_fija())
        ajustar = con_mayusculas(evento) or (self.azimut_siempre and not control)
        paso = self.paso_azimut if ajustar and self.paso_azimut > 0 else 0.0
        #: el ajuste de ángulo que regía al mover el cursor: lo usa también la
        #: medida tecleada, que si no saldría en la dirección cruda del ratón
        self._paso_vigente = paso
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
            restringido = self._restringido(p, largo, paso)
            if geo.distancia((p.x(), p.y()), (restringido.x(), restringido.y())) > 1e-9:
                # el vértice ya no está donde se enganchó: no cuenta como enganche
                self.ultima_coincidencia = None
                try:
                    self.marcador_local.hide()
                except (AttributeError, RuntimeError):
                    pass
            p = restringido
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
        paso = getattr(self, "_paso_vigente", 0.0)
        self.agregar_vertice(self._restringido(self._cursor, self._tecleada, paso))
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
                tr("Tecleando {tecleado} m: Intro clava el vértice a esa distancia, Esc descarta lo tecleado.").format(tecleado=self._tecleado)
            )
        largo = max(0.0, self.longitud_fija())
        if self.azimut_siempre and self.paso_azimut > 0:
            azimut = (tr("La dirección va a múltiplos de {paso_azimut:g}° (Ctrl la suelta).").format(paso_azimut=self.paso_azimut))
        else:
            azimut = tr("Mayús ajusta la dirección a múltiplos de {paso_azimut:g}°.").format(paso_azimut=self.paso_azimut)
        if largo <= 0:
            return (
                tr("Teclee los metros y pulse Intro para clavar el vértice a esa distancia. {azimut}").format(azimut=azimut)
            )
        origen = "tecleada" if self._tecleada is not None else "del panel"
        return (
            tr("Longitud fija {largo:g} m por vértice ({origen}): Ctrl libera el vértice (y devuelve el enganche), Mayús ajusta a {paso_azimut:g}°, teclear otra medida e Intro la cambia.").format(largo=largo, origen=origen, paso_azimut=self.paso_azimut)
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
    #: Esc sin nada dibujado: soltar la herramienta, como «Terminar»
    salir = pyqtSignal()

    geom_banda = GEOM_LINEA
    min_puntos = 2
    max_puntos = 0            # 0 = sin límite; se cierra con clic derecho
    #: el recuadro con las teclas junto al cursor; lo apaga el panel
    mostrar_atajos = True

    def __init__(self, canvas: QgsMapCanvas, ayuda: str = ""):
        super().__init__(canvas)
        self.canvas = canvas
        self.ayuda = ayuda
        self._ayuda_cursor = None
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
        return tr("{ayuda} — {base}. Clic derecho para terminar, Esc para cancelar.").format(ayuda=self.ayuda, base=base)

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

    # -- el recuadro de las teclas junto al cursor ---------------------------

    def atajos(self) -> str:
        """Las teclas de esta herramienta, en una línea."""
        return ("Clic: vértice · Clic derecho o Intro: terminar · Retroceso: quitar el "
                "último · Esc: cancelar")

    def resumen_cursor(self, largo: float) -> str:
        """La primera línea del recuadro: lo que se está dibujando."""
        if not self.puntos:
            return tr("{ayuda}: clic para empezar").format(ayuda=self.ayuda)
        return f"{self.ayuda}: {largo:,.1f} m".replace(",", " ")

    def _refrescar_ayuda_cursor(self, pixel, largo: float) -> None:
        # las herramientas a medida ya tienen su propio cuadro, con estas teclas
        if hasattr(self, "datos_del_cuadro"):
            return
        if not self.mostrar_atajos:
            if self._ayuda_cursor is not None:
                self._ayuda_cursor.ocultar()
            return
        if self._ayuda_cursor is None and vivo(self.canvas):
            try:
                self._ayuda_cursor = CuadroMedida(self.canvas)
            except (RuntimeError, TypeError):  # pragma: no cover - lienzo raro
                return
        if self._ayuda_cursor is not None and vivo(self._ayuda_cursor):
            self._ayuda_cursor.mostrar([self.resumen_cursor(largo), self.atajos()], pixel)

    def _quitar_ayuda_cursor(self) -> None:
        if self._ayuda_cursor is not None:
            try:
                self._ayuda_cursor.desmontar()
            except RuntimeError:  # pragma: no cover
                pass
            self._ayuda_cursor = None

    def canvasMoveEvent(self, evento):
        # el enganche se calcula y se pinta siempre, también antes del primer
        # vértice: así el usuario ve a qué se va a pegar antes de hacer clic
        p = self.punto_enganchado(evento)
        try:
            pixel = evento.pos()
        except AttributeError:
            pixel = None
        if not self.puntos:
            self._refrescar_ayuda_cursor(pixel, 0.0)
            return
        self.banda_temp.reset(GEOM_LINEA)
        self.banda_temp.addPoint(self.puntos[-1], False)
        self.banda_temp.addPoint(p, True)
        largo = self.longitud_actual(p)
        self.mostrar_estado(self.mensaje_estado(largo))
        self._refrescar_ayuda_cursor(pixel, largo)

    def _tomar_foco(self) -> None:
        """El teclado al lienzo: Esc, Retroceso, Intro y H solo llegan ahí.

        Si se venía de tocar el panel (elegir el hidrante, por ejemplo), el foco
        se queda en el panel y las teclas no llegan a la herramienta. Pasaba en
        el portalateral y el lateral, que no lo tomaban; las de dibujo a medida
        ya lo hacían.
        """
        try:
            if not self.canvas.hasFocus():
                self.canvas.setFocus()
        except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
            pass

    def activate(self):
        super().activate()
        self._tomar_foco()

    def canvasPressEvent(self, evento):
        self._tomar_foco()

    def canvasReleaseEvent(self, evento):
        self._tomar_foco()
        if evento.button() == BOTON_IZQUIERDO:
            p = self.punto_enganchado(evento)
            self.agregar_vertice(p)
            if self.max_puntos and len(self.puntos) >= self.max_puntos:
                self.terminar()
        elif evento.button() == BOTON_DERECHO:
            self.terminar()

    def keyPressEvent(self, evento):
        if evento.key() == TECLA_ESC:
            habia = bool(self.puntos)
            self.limpiar()
            self.cancelada.emit()
            if not habia:
                # un segundo Esc, ya sin nada a medias, suelta la herramienta
                self.salir.emit()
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
        self._quitar_ayuda_cursor()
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
            tr("Lateral: {largo:.1f} m — {n} emisores — {q:.2f} m3/h. Clic derecho para terminar, Esc para cancelar.").format(largo=largo, n=n, q=q)
        )

    def _procesar(self, coords):
        self._al_generar(coords)


class HerramientaPortalateral(HerramientaPolilinea):
    """Dibuja un portalateral y llama al generador al terminar."""

    def __init__(self, canvas, obtener_config: Callable[[], object], al_generar: Callable,
                 al_cambiar_hidrante: Optional[Callable[[], object]] = None):
        super().__init__(canvas, "Portalateral")
        self.obtener_config = obtener_config
        self.capturada.connect(self._procesar)
        self._al_generar = al_generar
        #: la tecla H pasa el hidrante de inicio a centro y a final
        self._al_cambiar_hidrante = al_cambiar_hidrante

    def keyPressEvent(self, evento):
        if self._al_cambiar_hidrante is not None and evento.key() == TECLA_H:
            self._al_cambiar_hidrante()
            self.mostrar_estado(self.mensaje_estado(self.longitud_actual()))
            if self._ayuda_cursor is not None and vivo(self._ayuda_cursor):
                self._ayuda_cursor.poner([self.resumen_cursor(self.longitud_actual()),
                                          self.atajos()])
            return
        super().keyPressEvent(evento)

    def _hidrante(self) -> str:
        cfg = self.obtener_config()
        return {"final": "al final", "centro": "al centro"}.get(
            getattr(cfg, "hidrante", "inicio"), "al inicio")

    def resumen_cursor(self, largo: float) -> str:
        if not self.puntos:
            return tr("Portalateral, hidrante {hidrante}: clic para empezar").format(hidrante=self._hidrante())
        cfg = self.obtener_config()
        n = geo.n_puntos_espaciados(largo, getattr(cfg, "separacion_laterales", 1.0) or 1.0)
        return tr("Portalateral {largo:.1f} m · {n} salidas · hidrante {hidrante}").format(largo=largo, n=n, hidrante=self._hidrante())

    def atajos(self) -> str:
        texto = super().atajos()
        if self._al_cambiar_hidrante is not None:
            texto = "H: cambia el hidrante · " + texto
        return texto

    def mensaje_estado(self, largo: float) -> str:
        cfg = self.obtener_config()
        sep = getattr(cfg, "separacion_laterales", 1.0) or 1.0
        n = geo.n_puntos_espaciados(largo, sep)
        lados = getattr(cfg, "lados", "ambos")
        if lados == "auto":
            cuantos = tr("hasta {n_2} laterales (los decide la subunidad)").format(n_2=n * 2)
        else:
            cuantos = f"{n * (2 if lados == 'ambos' else 1)} laterales"
        hidrante = {"final": "al final", "centro": "al centro (dos ramas)"}.get(
            getattr(cfg, "hidrante", "inicio"), "al inicio")
        return (
            tr("Portalateral: {largo:.1f} m — {n} salidas — {cuantos}. Hidrante {hidrante} (H para cambiarlo). Clic derecho para terminar, Esc para cancelar.").format(largo=largo, n=n, cuantos=cuantos, hidrante=hidrante)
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
            detalle += tr(" en {vertices} tramo(s)").format(vertices=vertices)
        return (
            tr("{tipo_capitalize}: {detalle}. {nota_restriccion} Clic derecho para terminar, Esc para cancelar.").format(tipo_capitalize=tipo.capitalize(), detalle=detalle, nota_restriccion=self.nota_restriccion())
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
                tr(" — cierre {curva_carga_0_0_n:.1f} m, máximo {curva_q_max_n_1000:.2f} L/s").format(curva_carga_0_0_n=curva.carga(0.0, n), curva_q_max_n_1000=curva.q_max() * n * 1000)
            )
        if not self.puntos:
            return "Bomba: primer clic en la succión (pozo o reservorio)." + detalle
        return "Bomba: segundo clic donde arranca la red." + detalle

    def _procesar(self, coords):
        self._al_generar(coords)


class HerramientaSector(MezclaLongitudFija, HerramientaPolilinea):
    """Dibuja el polígono de una subunidad de riego.

    Es el lindero que después recorta los laterales, así que conviene trazarlo
    por el borde real de la parcela: calles, drenes, cerco.
    """

    geom_banda = GEOM_POLIGONO
    min_puntos = 3

    #: Si dos clics seguidos caen sobre el borde de la misma subunidad (o de la
    #: capa de referencia), se copian los vértices que hay entre ellos: así la
    #: subunidad nueva comparte el lindero exacto con el vecino, sin huecos ni
    #: solapes. Lo pone el panel.
    seguir_borde = True

    def __init__(self, canvas, al_generar: Callable,
                 obtener_longitud: Optional[Callable[[], float]] = None,
                 obtener_azimut: Optional[Callable[[], tuple]] = None,
                 nombre: str = "Subunidad de riego", corto: str = "Subunidad"):
        super().__init__(canvas, nombre)
        #: la misma herramienta dibuja el fundo y las subunidades: cada una se
        #: nombra en la barra de estado
        self._corto = corto
        self.capturada.connect(self._procesar)
        self._al_generar = al_generar
        self._obtener_longitud = obtener_longitud
        #: devuelve (ajustar siempre, paso en grados); se lee a cada movimiento
        #: para que un cambio en el panel valga sin soltar la herramienta
        self._obtener_azimut = obtener_azimut
        self._enganches = []          # la coincidencia de cada clic, o None

    def _leer_azimut(self) -> None:
        if self._obtener_azimut is None:
            return
        try:
            siempre, paso = self._obtener_azimut()
            self.azimut_siempre = bool(siempre)
            self.paso_azimut = max(0.0, float(paso or 0.0)) or geo.PASO_AZIMUT
        except (TypeError, ValueError):
            pass

    def punto_enganchado(self, evento) -> QgsPointXY:
        self._leer_azimut()
        return super().punto_enganchado(evento)

    def longitud_del_panel(self) -> float:
        """El largo de cada lado puesto en el panel; 0 = lo pone el ratón."""
        if self._obtener_longitud is None:
            return 0.0
        try:
            return max(0.0, float(self._obtener_longitud() or 0.0))
        except (TypeError, ValueError):
            return 0.0

    def mensaje_estado(self, largo: float) -> str:
        pts = [(p.x(), p.y()) for p in self.puntos]
        area = geo.area_poligono(pts) if len(pts) >= 3 else 0.0
        return (
            tr("{corto}: {len_pts} vértices, {area_10000_0:.3f} ha. {nota_restriccion} Dos clics seguidos sobre un mismo borde lo siguen. Clic derecho para cerrar el polígono, Esc para cancelar.").format(corto=self._corto, len_pts=len(pts), area_10000_0=area / 10000.0, nota_restriccion=self.nota_restriccion())
        )

    def confirmar_tecleado(self) -> bool:
        """El vértice tecleado no viene de un enganche: no sigue ningún borde."""
        antes = len(self.puntos)
        puesto = super().confirmar_tecleado()
        if len(self.puntos) > antes:
            self._enganches.append(None)
        return puesto

    def _seguir(self, desde, hasta) -> None:
        local = self.enganche_local
        if not self.seguir_borde or local is None or desde is None or hasta is None:
            return
        for x, y in local.camino(desde, hasta):
            HerramientaPolilinea.agregar_vertice(self, QgsPointXY(x, y))

    def canvasReleaseEvent(self, evento):
        if evento.button() == BOTON_IZQUIERDO:
            p = self.punto_enganchado(evento)
            actual = self.ultima_coincidencia
            if self._enganches:
                self._seguir(self._enganches[-1], actual)
            self.agregar_vertice(p)
            self._enganches.append(actual)
        elif evento.button() == BOTON_DERECHO:
            self.terminar()

    def keyPressEvent(self, evento):
        if (evento.key() in (TECLA_RETROCESO, TECLA_SUPRIMIR) and self._enganches
                and not self._tecleado):
            # tras borrar no se sabe si el anterior seguía un borde: se olvida
            self._enganches[-1] = None
        super().keyPressEvent(evento)

    def terminar(self):
        # el lado que cierra el polígono también sigue el borde, si toca
        if len(self._enganches) >= 2 and len(self.puntos) >= self.min_puntos:
            self._seguir(self._enganches[-1], self._enganches[0])
        self._enganches = []
        super().terminar()

    def limpiar(self) -> None:
        self._enganches = []
        super().limpiar()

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


class HerramientaElegirPunto(HerramientaPunto):
    """Un clic para elegir un punto (no coloca nada); Esc avisa con `cancelada`."""

    cancelada = pyqtSignal()

    def __init__(self, canvas, ayuda: str, color: QColor = QColor(37, 99, 235)):
        super().__init__(canvas, ayuda, forma="cruz", color=color, tamano=16, engancha=False)

    def activate(self):
        super().activate()
        try:
            if not self.canvas.hasFocus():
                self.canvas.setFocus()
        except (AttributeError, RuntimeError):
            pass

    def keyPressEvent(self, evento):
        if evento.key() == TECLA_ESC:
            self.cancelada.emit()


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
    """Dos clics que fijan la dirección de la rejilla al dividir el fundo en subunidades.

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

    def resumen_cursor(self, largo: float) -> str:
        if not self.puntos:
            return "Línea de referencia: clic para empezar"
        return tr("Azimut {azimut:.4f}° · {largo:.1f} m").format(azimut=self._azimut, largo=largo)

    def atajos(self) -> str:
        return (tr("Mayús: múltiplos de {paso_angulo:g}° · Clic derecho o Intro: terminar · Esc: cancelar").format(paso_angulo=self.paso_angulo))

    def mensaje_estado(self, largo: float) -> str:
        return (
            tr("Línea de referencia: azimut {azimut:.4f}°, {largo:.1f} m. Mantenga Mayús para ajustar a múltiplos de {paso_angulo:g}°. Dos clics en la dirección de las líneas de siembra o del camino.").format(azimut=self._azimut, largo=largo, paso_angulo=self.paso_angulo)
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
