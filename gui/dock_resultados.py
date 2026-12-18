"""Resultados: lo calculado, en páginas y con tablas que llevan al mapa.

Desde la 0.85 no es un panel aparte: sus páginas van en las pestañas de etapa
del panel AGROFT Riego.

    Cálculo:       Resumen · Emisores · Tramos · Subunidades · Turnos · Bomba
    Verificación:  Válvulas · Verificaciones
    Salidas:       Costos · Informes (junto a Presentación, que pone el panel)

Hasta la 0.25 los resultados eran texto: un resumen en HTML y la salida de la
ADT en letra de máquina. Aquí son tablas que se ordenan por cualquier columna,
se filtran («solo problemas», por subunidad, por texto) y llevan al elemento con
un doble clic. Lo que se exporta a CSV es exactamente lo que se ve.

Las filas las arma `core/tablas.py`; este módulo solo las pinta. El panel no
sabe calcular ni tocar capas: emite señales (`irA`, `seleccionar`,
`pedirAccion`, `usarBomba`) y el plugin las atiende.
"""

from __future__ import annotations
from .estilo import filas_alternas

from typing import List, Optional, Sequence

from qgis.PyQt.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, pyqtSignal
from qgis.PyQt.QtGui import QColor, QPainter, QPen
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableView,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum, qt, vivo
from ..core import tablas as tb
from . import estilo
from ..core.i18n import tr

ROL_MOSTRAR = qt("DisplayRole")
HORIZONTAL = qt("Horizontal")
A_LA_DERECHA = qt("AlignRight") | qt("AlignVCenter")
FILAS = buscar_enum(QAbstractItemView, "SelectRows")
SIN_EDITAR = buscar_enum(QAbstractItemView, "NoEditTriggers")

#: Color del texto de una fila con problema: ámbar oscuro, que se lee sobre
#: blanco y sobre el gris alterno sin gritar.

#: Las páginas, por nombre: las acciones dicen adónde va lo suyo.
PESTANAS = ("resumen", "emisores", "tramos", "subunidades", "turnos", "valvulas", "bomba", "costos",
            "verificaciones", "informes")

#: En qué grupo de pestañas va cada página (el panel pone el grupo en su etapa)
PAGINAS_CALCULO = ("resumen", "emisores", "tramos", "subunidades", "turnos", "bomba")
PAGINAS_VERIFICACION = ("valvulas", "verificaciones")
PAGINAS_SALIDAS = ("costos", "informes")
TITULOS = {
    "resumen": "Resumen", "emisores": "Emisores", "tramos": "Tramos",
    "subunidades": "Subunidades", "turnos": "Turnos", "valvulas": "Válvulas",
    "bomba": "Bomba", "costos": "Costos", "verificaciones": "Verificaciones",
    "informes": "Informes",
}


def _rol(nombre):
    """ItemDataRole con el nombre que tenga en esta versión de Qt, como entero."""
    valor = qt(nombre)
    try:
        return int(valor)
    except TypeError:
        return valor.value


# ---------------------------------------------------------------------------
# tablas
# ---------------------------------------------------------------------------


class ModeloFilas(QAbstractTableModel):
    """Una lista de filas de `core.tablas` vista como tabla de Qt.

    Ordena él mismo, en Python y de una vez (`list.sort` con las claves ya
    calculadas), en vez de dejar que el proxy de Qt lo haga comparando celda a
    celda: con 50 000 emisores eso eran millones de llamadas a `data()` y un
    clic en la cabecera tardaba segundos.
    """

    def __init__(self, columnas: Sequence[tb.Columna], parent=None):
        super().__init__(parent)
        self.columnas = list(columnas)
        self.filas: List[dict] = []
        self._busqueda: List[str] = []
        # ámbar oscuro sobre fondo claro, claro sobre fondo oscuro
        self._color_problema = QColor(estilo.color("alerta"))

    def poner(self, filas):
        self.beginResetModel()
        self.filas = list(filas)
        self._indexar()
        self.endResetModel()

    def _indexar(self):
        # el texto donde busca el filtro, en minúsculas, calculado una vez
        self._busqueda = [
            " ".join(str(f.get(c, "")) for c in ("id", "sector", "estado")).lower()
            for f in self.filas
        ]

    def ordenar(self, columna: int, descendente: bool):
        if not 0 <= columna < len(self.columnas):
            return
        col = self.columnas[columna]
        if col.decimales is None:
            clave = lambda f: tb.clave_natural(f.get(col.clave))  # noqa: E731
        else:
            def clave(f):
                v = f.get(col.clave)
                try:
                    return (0, float(v))
                except (TypeError, ValueError):
                    return (-1, 0.0)        # los vacíos, al principio
        self.beginResetModel()
        self.filas.sort(key=clave, reverse=descendente)
        self._indexar()
        self.endResetModel()

    def rowCount(self, padre=QModelIndex()):
        return 0 if padre.isValid() else len(self.filas)

    def columnCount(self, padre=QModelIndex()):
        return 0 if padre.isValid() else len(self.columnas)

    def data(self, indice, rol=ROL_MOSTRAR):
        if not indice.isValid():
            return None
        rol = _entero(rol)
        if rol == _MOSTRAR:
            fila = self.filas[indice.row()]
            col = self.columnas[indice.column()]
            texto = col.texto(fila.get(col.clave))
            # el dato se queda en español (es el de la capa); se ve traducido
            return tr(texto) if col.decimales is None else texto
        if rol == _ALINEAR:
            if self.columnas[indice.column()].decimales is not None:
                return A_LA_DERECHA
            return None
        if rol == _COLOR and self.filas[indice.row()].get("problema"):
            return self._color_problema
        return None

    def headerData(self, seccion, orientacion, rol=ROL_MOSTRAR):
        if _entero(rol) == _MOSTRAR and orientacion == HORIZONTAL:
            return tr(self.columnas[seccion].titulo)
        return None


def _entero(rol):
    try:
        return int(rol)
    except TypeError:
        return rol.value


# los roles, resueltos una sola vez: buscarlos en cada celda recorría todo
# `dir(Qt)` en PyQt6 y hacía la tabla inservible con miles de filas
_MOSTRAR = _rol("DisplayRole")
_ALINEAR = _rol("TextAlignmentRole")
_COLOR = _rol("ForegroundRole")
_DESCENDENTE = _entero(qt("DescendingOrder"))


class FiltroFilas(QSortFilterProxyModel):
    """Texto, subunidad y «solo problemas»; el orden lo pone el modelo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.texto = ""
        self.sector = None
        self.solo_problemas = False

    def poner_filtro(self, texto=None, sector=..., solo_problemas=None):
        if texto is not None:
            self.texto = (texto or "").strip().lower()
        if sector is not ...:
            self.sector = sector
        if solo_problemas is not None:
            self.solo_problemas = bool(solo_problemas)
        self.invalidateFilter()

    def filterAcceptsRow(self, fila, _padre):
        m = self.sourceModel()
        f = m.filas[fila]
        if self.solo_problemas and not f.get("problema"):
            return False
        if self.sector and f.get("sector") != self.sector:
            return False
        if self.texto and self.texto not in m._busqueda[fila]:
            return False
        return True

    def sort(self, columna, orden=None):
        """La cabecera pide ordenar: lo hace el modelo, el proxy no reordena."""
        if columna is None or columna < 0:
            return
        self.sourceModel().ordenar(columna, _entero(orden) == _DESCENDENTE)


class TablaFiltrable(QWidget):
    """Búsqueda, subunidad, «solo problemas», la tabla y sus dos botones."""

    irA = pyqtSignal(object, object)          # nodos, tramos
    seleccionar = pyqtSignal(object, object)

    def __init__(self, columnas, que: str, parent=None, con_filtros: bool = True):
        super().__init__(parent)
        self.que = que
        self.columnas = list(columnas)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)

        self.txt_buscar = QLineEdit()
        self.txt_buscar.setPlaceholderText(tr("Buscar id, subunidad o estado"))
        self.txt_buscar.setClearButtonEnabled(True)
        self.cmb_sector = QComboBox()
        self.chk_problemas = QCheckBox(tr("Solo problemas"))
        self.lbl_cuenta = QLabel()
        self.lbl_cuenta.setStyleSheet(estilo.css("secundario"))
        if con_filtros:
            fila = QHBoxLayout()
            fila.addWidget(self.txt_buscar, 1)
            fila.addWidget(self.cmb_sector)
            v.addLayout(fila)
            fila = QHBoxLayout()
            fila.addWidget(self.chk_problemas)
            fila.addStretch()
            fila.addWidget(self.lbl_cuenta)
            v.addLayout(fila)

        self.modelo = ModeloFilas(self.columnas, self)
        self.filtro = FiltroFilas(self)
        self.filtro.setSourceModel(self.modelo)
        self.vista = QTableView()
        self.vista.setModel(self.filtro)
        # sin orden de partida: las filas llegan ya en el que importa (los
        # emisores de menor presión primero, las bombas de menor potencia)
        self.vista.horizontalHeader().setSortIndicator(-1, qt("AscendingOrder"))
        self.vista.setSortingEnabled(True)
        filas_alternas(self.vista)
        self.vista.setSelectionBehavior(FILAS)
        self.vista.setEditTriggers(SIN_EDITAR)
        self.vista.verticalHeader().setVisible(False)
        self.vista.verticalHeader().setDefaultSectionSize(22)
        self.vista.horizontalHeader().setStretchLastSection(True)
        self.vista.doubleClicked.connect(self._al_doble_clic)
        v.addWidget(self.vista, 1)

        self.lbl_ayuda = QLabel(tr("Doble clic en una fila: acerca el mapa y la selecciona."))
        self.lbl_ayuda.setStyleSheet(estilo.css("secundario"))
        self.lbl_ayuda.setWordWrap(True)
        v.addWidget(self.lbl_ayuda)
        if con_filtros:
            fila = QHBoxLayout()
            self.btn_seleccionar = QPushButton(tr("Seleccionar en el mapa"))
            self.btn_seleccionar.setToolTip(tr("Selecciona en el mapa las filas que se ven y acerca a ellas."))
            self.btn_seleccionar.clicked.connect(self._seleccionar_visibles)
            self.btn_csv = QPushButton(tr("Exportar CSV…"))
            self.btn_csv.clicked.connect(self.exportar_csv)
            fila.addWidget(self.btn_seleccionar)
            fila.addWidget(self.btn_csv)
            v.addLayout(fila)

        self.txt_buscar.textChanged.connect(lambda t: self._filtrar(texto=t))
        self.cmb_sector.currentIndexChanged.connect(
            lambda _i: self._filtrar(sector=self.cmb_sector.currentData())
        )
        self.chk_problemas.toggled.connect(lambda b: self._filtrar(solo_problemas=b))
        self._actualizar_cuenta()

    # ------------------------------------------------------------------

    def poner(self, filas):
        anterior = self.cmb_sector.currentData()
        self.modelo.poner(filas)
        self.cmb_sector.blockSignals(True)
        self.cmb_sector.clear()
        self.cmb_sector.addItem("Todas las subunidades", None)
        for s in tb.sectores_de(filas):
            self.cmb_sector.addItem(s, s)
        i = self.cmb_sector.findData(anterior) if anterior is not None else 0
        self.cmb_sector.setCurrentIndex(max(0, i))
        self.cmb_sector.blockSignals(False)
        self.filtro.poner_filtro(sector=self.cmb_sector.currentData())
        # el ancho se ajusta una vez mirando las primeras filas; en modo
        # «ajustar al contenido» Qt mediría las 50 000 en cada cambio
        cabecera = self.vista.horizontalHeader()
        cabecera.setResizeContentsPrecision(200)
        self.vista.resizeColumnsToContents()
        self._actualizar_cuenta()

    def _filtrar(self, **kw):
        self.filtro.poner_filtro(**kw)
        self._actualizar_cuenta()

    def _actualizar_cuenta(self):
        total = len(self.modelo.filas)
        visibles = self.filtro.rowCount()
        self.lbl_cuenta.setText(
            tr("{visibles} de {total} {que}").format(visibles=visibles, total=total, que=self.que) if visibles != total else f"{total} {self.que}"
        )

    def visibles(self) -> List[dict]:
        """Las filas que pasan el filtro, en el orden en que se ven."""
        salida = []
        for r in range(self.filtro.rowCount()):
            origen = self.filtro.mapToSource(self.filtro.index(r, 0))
            salida.append(self.modelo.filas[origen.row()])
        return salida

    def fila_de(self, indice) -> Optional[dict]:
        origen = self.filtro.mapToSource(indice)
        if not origen.isValid():
            return None
        return self.modelo.filas[origen.row()]

    def _al_doble_clic(self, indice):
        fila = self.fila_de(indice)
        if fila is not None:
            self.irA.emit(tuple(fila.get("nodos", ())), tuple(fila.get("tramos", ())))

    def _seleccionar_visibles(self):
        nodos, tramos = [], []
        for f in self.visibles():
            nodos.extend(f.get("nodos", ()))
            tramos.extend(f.get("tramos", ()))
        self.seleccionar.emit(nodos, tramos)

    def exportar_csv(self, ruta: str = ""):
        if not ruta:
            ruta, _ = QFileDialog.getSaveFileName(
                self, tr("Exportar tabla"), f"{self.que}.csv", tr("CSV (*.csv)")
            )
        if not ruta:
            return None
        with open(ruta, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write(tb.a_csv(self.visibles(), self.columnas))
        return ruta


# ---------------------------------------------------------------------------
# piezas del resumen y de la bomba
# ---------------------------------------------------------------------------


class Tarjeta(QFrame):
    """Una cifra grande con su título y, si lleva elementos, un enlace a ellos."""

    irA = pyqtSignal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(buscar_enum(QFrame, "StyledPanel"))
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 6, 10, 6)
        v.setSpacing(1)
        self.lbl_titulo = QLabel()
        self.lbl_titulo.setStyleSheet(estilo.css("secundario", "font-size:11px"))
        self.lbl_valor = QLabel()
        self.lbl_valor.setStyleSheet("font-size:18px; font-weight:600")
        self.btn_detalle = QPushButton()
        self.btn_detalle.setFlat(True)
        self.btn_detalle.setStyleSheet(estilo.css("enlace", "text-align:left; padding:0"))
        self.btn_detalle.clicked.connect(self._ir)
        self.lbl_detalle = QLabel()
        self.lbl_detalle.setStyleSheet(estilo.css("secundario", "font-size:11px"))
        for w in (self.lbl_titulo, self.lbl_valor, self.btn_detalle, self.lbl_detalle):
            v.addWidget(w)
        self._nodos = ()

    def poner(self, t: tb.Tarjeta):
        self.lbl_titulo.setText(tr(t.titulo))
        self.lbl_valor.setText(tr(t.valor))
        self.lbl_valor.setStyleSheet(
            "font-size:18px; font-weight:600" + (f"; color:{estilo.color('alerta')}" if t.alerta else "")
        )
        self._nodos = tuple(t.nodos)
        con_enlace = bool(self._nodos)
        self.btn_detalle.setVisible(con_enlace)
        self.lbl_detalle.setVisible(not con_enlace)
        self.btn_detalle.setText(tr(t.detalle))
        self.lbl_detalle.setText(tr(t.detalle))
        # un lector de pantalla lee la tarjeta entera: «Presión mínima: 12.0 m, en E1633»
        nombre = f"{t.titulo}: {t.valor}" + (f", {t.detalle}" if t.detalle else "")
        self.setAccessibleName(nombre)
        self.btn_detalle.setAccessibleName(f"Ir a {t.detalle}" if t.detalle else "")

    def _ir(self):
        if self._nodos:
            self.irA.emit(self._nodos, ())


#: color de la curva del sistema de cada turno (se leen en claro y en oscuro)
COLORES_TURNO = ("#3b82f6", "#a855f7", "#14b8a6", "#e11d48", "#eab308", "#64748b")


def _paso_bonito(maximo: float, divisiones: int = 5) -> float:
    """1, 2, 2.5 o 5 × 10^k: las marcas de un eje que se leen sin pensar."""
    import math

    if maximo <= 0:
        return 1.0
    bruto = maximo / divisiones
    base = 10 ** math.floor(math.log10(bruto))
    for m in (1, 2, 2.5, 5, 10):
        if m * base >= bruto:
            return m * base
    return 10 * base


def _interpolar(pts, q):
    """H de una curva [(q, h)] en q (None fuera de su tramo)."""
    for (q0, h0), (q1, h1) in zip(pts, pts[1:]):
        if q0 <= q <= q1 and q1 > q0:
            return h0 + (h1 - h0) * (q - q0) / (q1 - q0)
    return None


class GraficoBomba(QWidget):
    """Curva de la bomba, curva del sistema de cada turno y los dos puntos.

    El punto de diseño (lo que pide la red: caudal del turno y ADT) y el de
    funcionamiento (donde la curva de la bomba corta la del sistema) van por
    separado: si no coinciden, la bomba da más o menos de lo pedido, y eso es
    justo lo que hay que ver. Ejes con marcas y rejilla, la curva del turno de
    diseño resaltada y, al pasar el ratón, las alturas a ese caudal.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(250)
        self.setMouseTracking(True)
        self.bombas = []          # [(nombre, [(q L/s, h m)])]
        self.sistemas = []        # [(nombre, [(q, h)])]
        self.punto = None         # (q, h) de funcionamiento
        self.diseno = None        # (q, h) que pide la red
        self.destacado = ""       # nombre de la curva del sistema que manda
        self.info_punto = ""      # «η 76 % · 63.5 kW»
        self.npsh_d = []          # [(q, m)] NPSH disponible de la instalación
        self.npsh_r = []          # [(q, m)] NPSH requerido de la bomba
        self._escala = None

    def poner(self, bombas=(), sistemas=(), punto=None, npsh_d=(), npsh_r=(),
              diseno=None, destacado="", info_punto=""):
        self.bombas = [(n, list(p)) for n, p in bombas if p]
        self.sistemas = [(n, list(p)) for n, p in sistemas if p]
        self.punto = punto
        self.diseno = diseno
        self.destacado = destacado or ""
        self.info_punto = info_punto or ""
        self.npsh_d = list(npsh_d or ())
        self.npsh_r = list(npsh_r or ())
        self.setAccessibleName(self._resumen())
        self.update()

    def eje_q(self):
        """(paso, final) del eje de caudal: el NPSH lo usa para quedar alineado."""
        import math

        qs = [q for _n, pts in self.bombas + self.sistemas for q, _h in pts]
        qs += [pt[0] for pt in (self.punto, self.diseno) if pt]
        if not qs:
            return 0.0, 0.0
        paso = _paso_bonito(max(qs) * 1.02)
        return paso, paso * math.ceil(max(qs) * 1.02 / paso)

    def titulo(self) -> str:
        """El nombre de la bomba (o de las bombas) para el título del gráfico."""
        nombres = [n for n, _p in self.bombas if n]
        return " · ".join(dict.fromkeys(nombres))

    def _resumen(self) -> str:
        partes = []
        if self.diseno:
            partes.append(tr("diseño {diseno_0:.1f} L/s a {diseno_1:.1f} m").format(diseno_0=self.diseno[0], diseno_1=self.diseno[1]))
        if self.punto:
            partes.append(f"funcionamiento {self.punto[0]:.1f} L/s a {self.punto[1]:.1f} m")
        return "Curvas de la bomba y del sistema: " + (", ".join(partes) or "sin datos")

    def paintEvent(self, _evento):
        p = QPainter(self)
        try:
            self._pintar(p)
        finally:
            p.end()

    # --- dibujo ----------------------------------------------------------

    def _pintar(self, p):
        from qgis.PyQt.QtCore import QPointF, QRectF
        from qgis.PyQt.QtGui import QFontMetrics

        ancho, alto = self.width(), self.height()
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
        except AttributeError:
            p.setRenderHint(getattr(QPainter, "Antialiasing"))
        fm = QFontMetrics(p.font())
        alto_txt = fm.height()
        # 0.104: el nombre de la bomba va de título, arriba: al final de la curva
        # se montaba con las del sistema
        titulo = self.titulo()
        alto_titulo = (alto_txt + 6) if titulo else 0
        izq, der = 8 + fm.horizontalAdvance("000"), 34
        arr, aba = 8 + alto_txt + alto_titulo, 10 + 2 * alto_txt
        p.fillRect(0, 0, ancho, alto, QColor(estilo.color("fondo_grafico")))
        if titulo:
            from qgis.PyQt.QtGui import QFont

            fuente = QFont(p.font())
            fuente.setBold(True)
            p.save()
            p.setFont(fuente)
            fmt = QFontMetrics(fuente)
            p.setPen(QColor(estilo.color("bomba")))
            visible = fmt.elidedText(titulo, qt("ElideRight"), max(40, ancho - 16))
            p.drawText(QPointF((ancho - fmt.horizontalAdvance(visible)) / 2,
                               4 + fmt.ascent()), tr(visible))
            p.restore()
        # el NPSH va en su propio gráfico (0.105): aquí aplastaba la escala y
        # se confundía con las curvas
        todos = [pt for _n, pts in self.bombas + self.sistemas for pt in pts]
        for pt in (self.punto, self.diseno):
            if pt:
                todos.append(pt)
        if not todos:
            p.setPen(QColor(estilo.color("tenue")))
            p.drawText(10, alto // 2, tr("Sin curvas: calcule la ADT."))
            self._escala = None
            return
        paso_q = _paso_bonito(max(q for q, _h in todos) * 1.02)
        paso_h = _paso_bonito(max(h for _q, h in todos) * 1.08)
        import math

        q_max = paso_q * math.ceil(max(q for q, _h in todos) * 1.02 / paso_q)
        h_max = paso_h * math.ceil(max(h for _q, h in todos) * 1.08 / paso_h)
        x0, x1, y0, y1 = izq, ancho - der, alto - aba, arr

        def x(q):
            return x0 + (x1 - x0) * q / q_max

        def y(h):
            return y0 - (y0 - y1) * max(0.0, h) / h_max

        self._escala = (x0, x1, q_max)

        # rejilla, marcas y títulos de los ejes
        rejilla = QColor(estilo.color("ejes"))
        rejilla.setAlpha(60)
        texto = QColor(estilo.color("secundario"))
        n = 0
        while n * paso_q <= q_max + 1e-9:
            xv = x(n * paso_q)
            p.setPen(QPen(rejilla))
            p.drawLine(QPointF(xv, y1), QPointF(xv, y0))
            p.setPen(texto)
            etq = f"{n * paso_q:g}"
            p.drawText(QPointF(xv - fm.horizontalAdvance(etq) / 2, y0 + alto_txt), tr(etq))
            n += 1
        n = 0
        while n * paso_h <= h_max + 1e-9:
            yv = y(n * paso_h)
            p.setPen(QPen(rejilla))
            p.drawLine(QPointF(x0, yv), QPointF(x1, yv))
            p.setPen(texto)
            etq = f"{n * paso_h:g}"
            p.drawText(QPointF(x0 - 4 - fm.horizontalAdvance(etq), yv + alto_txt / 3), tr(etq))
            n += 1
        p.setPen(QPen(QColor(estilo.color("ejes"))))
        p.drawLine(QPointF(x0, y1), QPointF(x0, y0))
        p.drawLine(QPointF(x0, y0), QPointF(x1, y0))
        p.setPen(texto)
        p.drawText(QPointF(x1 - fm.horizontalAdvance("Q (L/s)"), y0 + 2 * alto_txt), "Q (L/s)")
        p.drawText(QPointF(x0 + 6, y1 - 4), "H (m)")

        def trazar(pts, color, ancho_lapiz, trazo):
            lapiz = QPen(color)
            lapiz.setWidthF(ancho_lapiz)
            lapiz.setStyle(trazo)
            p.setPen(lapiz)
            for (qa, ha), (qb, hb) in zip(pts, pts[1:]):
                p.drawLine(QPointF(x(qa), y(ha)), QPointF(x(qb), y(hb)))

        # sistemas: el que manda, entero y grueso; los demás, discontinuos
        rotulos = []
        for i, (nombre, pts) in enumerate(self.sistemas):
            color = QColor(COLORES_TURNO[i % len(COLORES_TURNO)] if len(self.sistemas) > 1
                           else estilo.color("sistema"))
            manda = nombre == self.destacado or len(self.sistemas) == 1
            if not manda:
                color.setAlpha(170)
            trazar(pts, color, 2.6 if manda else 1.4,
                   qt("SolidLine") if manda else qt("DashLine"))
            qf, hf = pts[-1]
            rotulos.append([y(hf) + alto_txt / 3, x(qf), nombre, color])
        # el nombre al final de cada curva, de arriba abajo en el mismo orden
        # que terminan las curvas y sin pisarse
        rotulos.sort(key=lambda r: r[0])
        for k in range(1, len(rotulos)):
            if rotulos[k][0] - rotulos[k - 1][0] < alto_txt:
                rotulos[k][0] = rotulos[k - 1][0] + alto_txt
        for yt, xf, nombre, color in rotulos:
            p.setPen(color)
            p.drawText(QPointF(min(xf + 4, ancho - der + 4), yt), tr(nombre))

        # bomba
        for nombre, pts in self.bombas:
            trazar(pts, QColor(estilo.color("bomba")), 2.8, qt("SolidLine"))
            # el nombre va de título (ver `titulo`)

        # puntos: diseño (cuadrado hueco) y funcionamiento (círculo lleno)
        guia = QColor(estilo.color("ejes"))
        guia.setAlpha(140)
        rects = []
        for pt, lleno, rotulo in (
            (self.diseno, False, "Diseño"),
            (self.punto, True, "Funcionamiento"),
        ):
            if not pt:
                continue
            q, h = pt
            lapiz = QPen(guia)
            lapiz.setStyle(qt("DotLine"))
            p.setPen(lapiz)
            p.drawLine(QPointF(x(q), y(h)), QPointF(x(q), y0))
            p.drawLine(QPointF(x0, y(h)), QPointF(x(q), y(h)))
            color = QColor(estilo.color("punto"))
            p.setPen(QPen(color, 2))
            if lleno:
                p.setBrush(color)
                p.drawEllipse(QPointF(x(q), y(h)), 5, 5)
            else:
                p.setBrush(qt("NoBrush"))
                p.drawRect(QRectF(x(q) - 5, y(h) - 5, 10, 10))
            p.setBrush(qt("NoBrush"))
            lineas = [f"{rotulo}: {q:.1f} L/s · {h:.1f} m"]
            if lleno and self.info_punto:
                lineas.append(self.info_punto)
            w = max(fm.horizontalAdvance(t) for t in lineas) + 10
            hcaja = alto_txt * len(lineas) + 6
            # funcionamiento arriba a la izquierda (a la derecha terminan las
            # curvas del sistema con su nombre), diseño abajo a la derecha;
            # siempre dentro del gráfico
            if lleno:
                cx = x(q) - w - 10 if x(q) - w - 10 >= x0 else x(q) + 10
            else:
                cx = x(q) + 10 if x(q) + w + 10 <= x1 else x(q) - w - 10
            cy = y(h) - hcaja - 8 if lleno else y(h) + 8
            caja = QRectF(cx, max(y1, min(cy, y0 - hcaja)), w, hcaja)
            for otra in rects:
                if caja.intersects(otra):
                    caja.moveTop(otra.bottom() + 4 if not lleno else otra.top() - hcaja - 4)
            rects.append(caja)
            fondo = QColor(estilo.color("fondo_grafico"))
            fondo.setAlpha(225)
            p.fillRect(caja, fondo)
            p.setPen(QPen(guia))
            p.drawRect(caja)
            p.setPen(QColor(estilo.color("texto")))
            for k, t in enumerate(lineas):
                p.drawText(QPointF(caja.left() + 5, caja.top() + 3 + alto_txt * (k + 0.8)), tr(t))

    # --- ratón: las alturas al caudal del cursor ----------------------------

    def texto_en(self, q: float) -> str:
        filas = [f"Q = {q:.1f} L/s"]
        for nombre, pts in self.bombas:
            h = _interpolar(pts, q)
            if h is not None:
                filas.append(f"{nombre}: {h:.1f} m")
        for nombre, pts in self.sistemas:
            h = _interpolar(pts, q)
            if h is not None:
                filas.append(tr("Sistema {nombre}: {h:.1f} m").format(nombre=nombre, h=h))
        return "\n".join(filas)

    def mouseMoveEvent(self, evento):
        if self._escala is None:
            return
        x0, x1, q_max = self._escala
        try:
            px = evento.position().x()
        except AttributeError:
            px = evento.x()
        if not x0 <= px <= x1:
            self.setToolTip("")
            return
        self.setToolTip(self.texto_en(q_max * (px - x0) / (x1 - x0)))


class GraficoNPSH(QWidget):
    """NPSH disponible de la instalación y requerido por la bomba (0.105).

    Va debajo de las curvas de la bomba, con el mismo eje de caudal para leerlos
    juntos, y su propia escala de alturas: unos pocos metros que en el gráfico
    de la bomba quedaban aplastados contra el eje. Marca el caudal de
    funcionamiento y el margen que queda ahí (disponible − requerido).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.setMouseTracking(True)
        self.disponible = []      # [(q, m)]
        self.requerido = []       # [(q, m)]
        self.q_func = None        # caudal de funcionamiento
        self.q_tope = 0.0         # el final del eje de caudal (el de la bomba)
        self.paso_q = 0.0
        self._escala = None

    def poner(self, disponible=(), requerido=(), q_func=None, eje_q=(0.0, 0.0)):
        self.paso_q, self.q_tope = (float(v or 0.0) for v in eje_q)
        self.disponible = list(disponible or ())
        self.requerido = list(requerido or ())
        self.q_func = q_func
        self.setVisible(bool(self.disponible or self.requerido))
        self.setAccessibleName(self.texto_margen() or "NPSH")
        self.update()

    def margen(self):
        """(q, disponible, requerido) en el caudal de funcionamiento, o None."""
        if self.q_func is None:
            return None
        d = _interpolar(self.disponible, self.q_func)
        r = _interpolar(self.requerido, self.q_func)
        if d is None or r is None:
            return None
        return self.q_func, d, r

    def texto_margen(self) -> str:
        m = self.margen()
        if m is None:
            return ""
        q, d, r = m
        return (f"A {q:.1f} L/s: disponible {d:.1f} m, requerido {r:.1f} m, "
                f"margen {d - r:+.1f} m")

    def paintEvent(self, _evento):
        p = QPainter(self)
        try:
            self._pintar(p)
        finally:
            p.end()

    def _pintar(self, p):
        import math

        from qgis.PyQt.QtCore import QPointF
        from qgis.PyQt.QtGui import QFont, QFontMetrics

        ancho, alto = self.width(), self.height()
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
        except AttributeError:
            p.setRenderHint(getattr(QPainter, "Antialiasing"))
        fm = QFontMetrics(p.font())
        alto_txt = fm.height()
        p.fillRect(0, 0, ancho, alto, QColor(estilo.color("fondo_grafico")))
        todos = self.disponible + self.requerido
        if not todos:
            self._escala = None
            return
        # mismos márgenes que el gráfico de la bomba: los ejes de caudal coinciden
        izq, der = 8 + fm.horizontalAdvance("000"), 34
        arr, aba = 8 + 2 * alto_txt + 6, 10 + 2 * alto_txt
        x0, x1, y0, y1 = izq, ancho - der, alto - aba, arr
        q_max, paso_q = self.q_tope, self.paso_q
        if q_max <= 0 or paso_q <= 0:
            paso_q = _paso_bonito(max(q for q, _m in todos) * 1.02)
            q_max = paso_q * math.ceil(max(q for q, _m in todos) * 1.02 / paso_q)
        paso_h = _paso_bonito(max(m for _q, m in todos) * 1.15, 4)
        h_max = paso_h * math.ceil(max(m for _q, m in todos) * 1.15 / paso_h)

        def x(q):
            return x0 + (x1 - x0) * q / q_max

        def y(h):
            return y0 - (y0 - y1) * max(0.0, h) / h_max

        self._escala = (x0, x1, q_max)

        fuente = QFont(p.font())
        fuente.setBold(True)
        p.save()
        p.setFont(fuente)
        p.setPen(QColor(estilo.color("texto")))
        titulo = "NPSH"
        p.drawText(QPointF((ancho - QFontMetrics(fuente).horizontalAdvance(titulo)) / 2,
                           4 + QFontMetrics(fuente).ascent()), tr(titulo))
        p.restore()

        rejilla = QColor(estilo.color("ejes"))
        rejilla.setAlpha(60)
        texto = QColor(estilo.color("secundario"))
        n = 0
        while n * paso_q <= q_max + 1e-9:
            xv = x(n * paso_q)
            p.setPen(QPen(rejilla))
            p.drawLine(QPointF(xv, y1), QPointF(xv, y0))
            p.setPen(texto)
            etq = f"{n * paso_q:g}"
            p.drawText(QPointF(xv - fm.horizontalAdvance(etq) / 2, y0 + alto_txt), tr(etq))
            n += 1
        n = 0
        while n * paso_h <= h_max + 1e-9:
            yv = y(n * paso_h)
            p.setPen(QPen(rejilla))
            p.drawLine(QPointF(x0, yv), QPointF(x1, yv))
            p.setPen(texto)
            etq = f"{n * paso_h:g}"
            p.drawText(QPointF(x0 - 4 - fm.horizontalAdvance(etq), yv + alto_txt / 3), tr(etq))
            n += 1
        p.setPen(QPen(QColor(estilo.color("ejes"))))
        p.drawLine(QPointF(x0, y1), QPointF(x0, y0))
        p.drawLine(QPointF(x0, y0), QPointF(x1, y0))
        p.setPen(texto)
        p.drawText(QPointF(x1 - fm.horizontalAdvance("Q (L/s)"), y0 + 2 * alto_txt), "Q (L/s)")
        p.drawText(QPointF(x0 + 6, y1 - 4), tr("NPSH (m)"))

        def trazar(pts, color, trazo):
            lapiz = QPen(color)
            lapiz.setWidthF(2.2)
            lapiz.setStyle(trazo)
            p.setPen(lapiz)
            for (qa, ha), (qb, hb) in zip(pts, pts[1:]):
                p.drawLine(QPointF(x(qa), y(ha)), QPointF(x(qb), y(hb)))

        if self.disponible:
            trazar(self.disponible, QColor(estilo.color("npsh_d")), qt("SolidLine"))
        if self.requerido:
            trazar(self.requerido, QColor(estilo.color("npsh_r")), qt("DashLine"))

        m = self.margen()
        if m is not None:
            q, d, r = m
            guia = QColor(estilo.color("ejes"))
            guia.setAlpha(140)
            lapiz = QPen(guia)
            lapiz.setStyle(qt("DashLine"))
            p.setPen(lapiz)
            p.drawLine(QPointF(x(q), y1), QPointF(x(q), y0))
            color = QColor(estilo.color("error" if d - r < 0.5 else "texto"))
            p.setPen(QPen(color, 2))
            p.drawLine(QPointF(x(q), y(d)), QPointF(x(q), y(r)))
            t = f"margen {d - r:+.1f} m"
            p.drawText(QPointF(min(x(q) + 6, x1 - fm.horizontalAdvance(t)),
                               (y(d) + y(r)) / 2 + alto_txt / 3), tr(t))

    def mouseMoveEvent(self, evento):
        if self._escala is None:
            return
        x0, x1, q_max = self._escala
        try:
            px = evento.position().x()
        except AttributeError:
            px = evento.x()
        if not x0 <= px <= x1:
            self.setToolTip("")
            return
        q = q_max * (px - x0) / (x1 - x0)
        filas = [f"Q = {q:.1f} L/s"]
        d, r = _interpolar(self.disponible, q), _interpolar(self.requerido, q)
        if d is not None:
            filas.append(f"NPSH disponible: {d:.1f} m")
        if r is not None:
            filas.append(f"NPSH requerido: {r:.1f} m")
        if d is not None and r is not None:
            filas.append(tr("Margen: {d_r:+.1f} m").format(d_r=d - r))
        self.setToolTip("\n".join(filas))


def _desplazable(contenido: QWidget):
    from qgis.PyQt.QtWidgets import QScrollArea

    area = QScrollArea()
    area.setWidget(contenido)
    area.setWidgetResizable(True)
    area.setFrameShape(buscar_enum(QFrame, "NoFrame"))
    return area


def _navegador(minimo=120) -> QTextBrowser:
    t = QTextBrowser()
    t.setMinimumHeight(minimo)
    t.setOpenExternalLinks(True)
    t.document().setDefaultStyleSheet(f"a {{ color: {estilo.color('enlace')}; }}")
    return t


def _boton(texto, clave, destino, ayuda=""):
    b = QPushButton(texto)
    if ayuda:
        b.setToolTip(ayuda)
    b.clicked.connect(lambda: destino.emit(clave))
    b.setProperty("accion", clave)
    return b


# ---------------------------------------------------------------------------
# el panel
# ---------------------------------------------------------------------------


class DockResultados(QWidget):
    """Fábrica y dueño de las páginas de resultados.

    No se muestra: el panel coloca `tabs_calculo`, `tabs_verificacion`, la
    `caja_motor` y las páginas de Salidas en sus pestañas de etapa, y atiende
    `pedirPagina` para traer la que toca.
    """

    #: «traiga esta página al frente» (el panel cambia de pestaña y se muestra)
    pedirPagina = pyqtSignal(str)
    irA = pyqtSignal(object, object)
    seleccionar = pyqtSignal(object, object)
    pedirAccion = pyqtSignal(str)
    usarBomba = pyqtSignal(int)
    comprobarMotor = pyqtSignal()
    ayudaMotor = pyqtSignal()
    elegirEtiquetas = pyqtSignal()
    alternarFlechas = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AgroftResultados")
        # cada página se desplaza por dentro: sin esto el panel exigía toda
        # su altura y, acoplado bajo otros paneles, se salía por abajo
        self.tabla_emisores = TablaFiltrable(tb.COLUMNAS_EMISORES, "emisores")
        self.tabla_tramos = TablaFiltrable(tb.COLUMNAS_TRAMOS, "tramos")
        self.paginas = {
            "resumen": _desplazable(self._tab_resumen()),
            "emisores": self.tabla_emisores,
            "tramos": self.tabla_tramos,
            "subunidades": _desplazable(self._tab_subunidades()),
            "turnos": _desplazable(self._tab_turnos()),
            "valvulas": _desplazable(self._tab_valvulas()),
            "bomba": _desplazable(self._tab_bomba()),
            "costos": _desplazable(self._tab_costos()),
            "verificaciones": _desplazable(self._tab_verificaciones()),
            "informes": _desplazable(self._tab_informes()),
        }
        self.caja_motor = self._caja_motor()
        self.tabs_calculo = self._grupo(PAGINAS_CALCULO)
        self.tabs_verificacion = self._grupo(PAGINAS_VERIFICACION)
        # nombre de antes: el grupo de Cálculo es el que más se usaba
        self.tabs = self.tabs_calculo
        for tabla in (self.tabla_emisores, self.tabla_tramos, self.tabla_subunidades,
                      self.tabla_economico):
            tabla.irA.connect(self.irA.emit)
            tabla.seleccionar.connect(self.seleccionar.emit)
        self.limpiar()

    def _grupo(self, nombres) -> QTabWidget:
        t = QTabWidget()
        t.setDocumentMode(True)
        for n in nombres:
            t.addTab(self.paginas[n], TITULOS[n])
        return t

    def _caja_motor(self) -> QWidget:
        w = QWidget()
        fila = QHBoxLayout(w)
        fila.setContentsMargins(2, 0, 2, 0)
        self.lbl_motor = QLabel(tr("Motor: sin detectar"))
        self.lbl_motor.setWordWrap(True)
        self.lbl_motor.setStyleSheet(estilo.css("secundario"))
        fila.addWidget(self.lbl_motor, 1)
        self.btn_motor = QPushButton(tr("Comprobar"))
        self.btn_motor.setToolTip(tr("Vuelve a buscar el motor EPANET. Úselo tras instalarlo."))
        self.btn_motor.clicked.connect(self.comprobarMotor.emit)
        fila.addWidget(self.btn_motor)
        # 0.136.0: sin motor, un botón que explica para qué sirve y cómo instalarlo
        self.btn_ayuda_motor = QPushButton(tr("Instalar EPANET…"))
        self.btn_ayuda_motor.setToolTip(tr("EPANET es opcional: para qué sirve y cómo instalarlo, con el comando listo para copiar."))
        self.btn_ayuda_motor.clicked.connect(self.ayudaMotor.emit)
        self.btn_ayuda_motor.setVisible(False)
        fila.addWidget(self.btn_ayuda_motor)
        return w

    # --- pestañas -------------------------------------------------------

    def _tab_resumen(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.lbl_cabecera = QLabel()
        self.lbl_cabecera.setStyleSheet(estilo.css("secundario"))
        self.lbl_cabecera.setWordWrap(True)
        v.addWidget(self.lbl_cabecera)
        rejilla = QGridLayout()
        self.tarjetas = []
        for i in range(4):
            t = Tarjeta()
            t.irA.connect(self.irA.emit)
            rejilla.addWidget(t, i // 2, i % 2)
            self.tarjetas.append(t)
        v.addLayout(rejilla)
        v.addWidget(QLabel(tr("<b>Por subunidad</b>")))
        self.tabla_sectores = TablaFiltrable(tb.COLUMNAS_SECTORES, "sectores", con_filtros=False)
        self.tabla_sectores.lbl_ayuda.setText(tr("Doble clic: lleva al emisor de menor presión de la subunidad."))
        self.tabla_sectores.irA.connect(self.irA.emit)
        self.tabla_sectores.setMinimumHeight(140)
        v.addWidget(self.tabla_sectores, 1)
        fila = QHBoxLayout()
        fila.addWidget(_boton(tr("Calcular ADT"), "adt", self.pedirAccion))
        fila.addWidget(_boton(
            tr("Diagrama de presiones…"), "diagrama_presiones", self.pedirAccion,
            tr("Presión y caudal a lo largo del lateral y del portalateral críticos: "
            "P₀/γ a la entrada, Pₙ/γ al final y lo que se pierde entre ellos.")))
        fila.addWidget(_boton(
            tr("Perfil de la conducción…"), "perfil_conduccion", self.pedirAccion,
            tr("De la fuente al emisor del turno crítico: la piezométrica de cada turno, "
            "la red parada, el golpe de ariete, la clase de la tubería y las ventosas.")))
        fila.addWidget(_boton(tr("Memoria de cálculo…"), "memoria", self.pedirAccion))
        v.addLayout(fila)
        v.addWidget(QLabel(tr("<b>Detalle</b>")))
        self.resumen = _navegador()
        v.addWidget(self.resumen, 1)
        return w

    def _tab_subunidades(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.lbl_subunidades = QLabel()
        self.lbl_subunidades.setWordWrap(True)
        v.addWidget(self.lbl_subunidades)
        self.tabla_subunidades = TablaFiltrable(tb.COLUMNAS_SUBUNIDADES, "subunidades")
        self.tabla_subunidades.lbl_ayuda.setText(
            tr("ΔH: variación de presión dentro de la subunidad, contra la admisible y "
            "contra la parte del lateral y del portalateral. Doble clic: la subunidad "
            "en el mapa.")
        )
        self.tabla_subunidades.setMinimumHeight(180)
        self.tabla_subunidades.vista.selectionModel().selectionChanged.connect(
            lambda *_a: self._detalle_subunidad()
        )
        v.addWidget(self.tabla_subunidades, 1)
        fila = QHBoxLayout()
        fila.addWidget(_boton(tr("Revisar de nuevo"), "subunidades", self.pedirAccion,
                              tr("Con la tolerancia y el reparto que haya ahora en Parámetros.")))
        fila.addWidget(_boton(tr("Parámetros…"), "parametros", self.pedirAccion))
        v.addLayout(fila)
        self.detalle_subunidad = _navegador()
        v.addWidget(self.detalle_subunidad, 1)
        return w

    def _detalle_subunidad(self):
        filas = self.tabla_subunidades.vista.selectionModel().selectedRows()
        if not filas:
            return
        fila = self.tabla_subunidades.fila_de(filas[0])
        if fila is None:
            return
        notas = fila.get("notas") or ["Cumple sin observaciones."]
        cuerpo = "".join(f"<li>{n}</li>" for n in notas)
        self.detalle_subunidad.setHtml(f"<p><b>{fila['id']}</b> · {fila['estado']}</p><ul>{cuerpo}</ul>")

    def _tab_costos(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        rejilla = QGridLayout()
        self.tarjetas_costos = []
        for i in range(4):
            t = Tarjeta()
            rejilla.addWidget(t, i // 2, i % 2)
            self.tarjetas_costos.append(t)
        v.addLayout(rejilla)
        fila = QHBoxLayout()
        fila.addWidget(_boton(tr("Analizar costos"), "costos", self.pedirAccion,
                              tr("Inversión, energía y diámetro económico de la conducción.")))
        fila.addWidget(_boton(tr("Costos de tubería…"), "costos_tuberia", self.pedirAccion))
        fila.addWidget(_boton(tr("Revisar el cabezal…"), "revisar_cabezal", self.pedirAccion,
                              tr("Pérdida de cada equipo limpio y sucio, lo que cuesta al año "
                              "y la batería de filtros de arena.")))
        self.btn_aplicar_economicos = _boton(
            tr("Aplicar los económicos"), "aplicar_economicos", self.pedirAccion,
            tr("Pone en la capa de tramos el diámetro económico de los que ahorran. "
            "Ctrl+Z lo deshace."))
        fila.addWidget(self.btn_aplicar_economicos)
        v.addLayout(fila)
        v.addWidget(QLabel(tr("<b>Conducción: diámetro actual y económico</b>")))
        self.tabla_economico = TablaFiltrable(tb.COLUMNAS_ECONOMICO, "tramos", con_filtros=False)
        self.tabla_economico.lbl_ayuda.setText(
            tr("Costo anual = anualidad de la tubería + energía que su pérdida le cuesta a "
            "la bomba, solo en los turnos en que el tramo está en la ruta crítica.")
        )
        self.tabla_economico.setMinimumHeight(150)
        v.addWidget(self.tabla_economico, 1)
        self.informe_costos = _navegador()
        v.addWidget(self.informe_costos, 1)
        return w

    def _tab_turnos(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.tabla_turnos = TablaFiltrable(tb.COLUMNAS_TURNOS, "turnos", con_filtros=False)
        self.tabla_turnos.lbl_ayuda.setText(
            tr("El turno de diseño es el que más potencia le pide a la bomba.")
        )
        self.tabla_turnos.setMinimumHeight(140)
        v.addWidget(self.tabla_turnos, 1)
        fila = QHBoxLayout()
        fila.addWidget(_boton(tr("Turnos de riego…"), "turnos", self.pedirAccion))
        fila.addWidget(_boton(tr("Calcular ADT"), "adt", self.pedirAccion))
        v.addLayout(fila)
        self.informe_turnos = _navegador()
        v.addWidget(self.informe_turnos, 1)
        return w

    def _tab_valvulas(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.tabla_valvulas = TablaFiltrable(tb.COLUMNAS_VALVULAS, "válvulas", con_filtros=False)
        self.tabla_valvulas.lbl_ayuda.setText(
            tr("Cada válvula con la presión de su turno: aguas arriba, lo que llega de la "
            "matriz; aguas abajo, el ajuste con que entra a la subunidad. Doble clic la "
            "busca en el mapa."))
        self.tabla_valvulas.irA.connect(self.irA.emit)
        v.addWidget(self.tabla_valvulas, 1)
        return w

    def poner_valvulas(self, filas):
        self.tabla_valvulas.poner(filas)

    def _tab_bomba(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.lbl_adt = QLabel()
        self.lbl_adt.setStyleSheet("font-size:16px; font-weight:600")
        self.lbl_adt.setWordWrap(True)
        v.addWidget(self.lbl_adt)
        # lo que solo estaba en el texto de «Detalle» (retirado en la 0.87.4):
        # potencias y energía, y el aviso si la bomba no se ajusta al diseño
        self.lbl_potencia = QLabel()
        self.lbl_potencia.setWordWrap(True)
        self.lbl_potencia.setStyleSheet(estilo.css("secundario"))
        v.addWidget(self.lbl_potencia)
        self.lbl_aviso_bomba = QLabel()
        self.lbl_aviso_bomba.setWordWrap(True)
        self.lbl_aviso_bomba.setStyleSheet(estilo.css("aviso"))
        self.lbl_aviso_bomba.hide()
        v.addWidget(self.lbl_aviso_bomba)
        # la misma casilla que la de la herramienta Bomba (que solo se ve con
        # ella activa): el variador es del cálculo, aquí se encuentra
        self.chk_variador = QCheckBox(tr("Con variador de frecuencia: cada turno a la velocidad justa"))
        self.chk_variador.setToolTip(
            tr("Marcado, el cálculo por turnos busca para cada turno la velocidad con la que la "
            "bomba da justo su ADT (sin pasar de la nominal) y lo resuelve con ella: presiones, "
            "línea de cargas, informe de la bomba, energía y golpe de ariete salen con el "
            "variador. Vuelva a calcular los turnos después de cambiarlo."))
        v.addWidget(self.chk_variador)
        v.addWidget(_boton(
            tr("Escenario con variador: rpm, Hz y presiones por turno…"), "escenario_variador",
            self.pedirAccion,
            tr("Compara la bomba a velocidad fija y con variador en cada turno: giro, rpm, Hz y "
            "las presiones de trabajo que quedan. No cambia el cálculo del proyecto.")))
        fila_desglose = QHBoxLayout()
        fila_desglose.addWidget(QLabel(tr("Desglose:")))
        self.cmb_desglose = QComboBox()
        self.cmb_desglose.addItem("Por el emisor crítico (plugin)", "plugin")
        self.cmb_desglose.addItem("Desde la válvula (formato del curso)", "curso")
        self.cmb_desglose.setToolTip(
            tr("La misma ADT ordenada de dos formas: desde el emisor más exigente, o como "
            "en la hoja de cálculo del curso (presión de trabajo en la válvula, arco, "
            "matriz con sus locales, cabezal y desnivel de la válvula sobre el agua)."))
        self.cmb_desglose.currentIndexChanged.connect(self._poner_desglose)
        fila_desglose.addWidget(self.cmb_desglose, 1)
        v.addLayout(fila_desglose)
        self._desgloses = {"plugin": [], "curso": []}
        self.tabla_adt = TablaFiltrable(tb.COLUMNAS_ADT, "componentes", con_filtros=False)
        self.tabla_adt.lbl_ayuda.hide()
        self.tabla_adt.setMinimumHeight(150)
        self.tabla_adt.setMaximumHeight(240)
        v.addWidget(self.tabla_adt)
        self.grafico = GraficoBomba()
        v.addWidget(self.grafico)
        self.lbl_leyenda = QLabel(
            tr("<span style=\"color:{estilo_color_bomba}\">━ bomba</span> &nbsp; <span style=\"color:{estilo_color_siste}\">━ sistema del turno de diseño ╌ otros turnos</span> &nbsp; □ diseño &nbsp; ● funcionamiento<br><span style=\"font-size:11px\">Pase el ratón por el gráfico para leer las alturas a cada caudal.</span>").format(estilo_color_bomba=estilo.color("bomba"), estilo_color_siste=estilo.color("sistema"))
        )
        self.lbl_leyenda.setWordWrap(True)
        v.addWidget(self.lbl_leyenda)
        self.grafico_npsh = GraficoNPSH()
        self.grafico_npsh.hide()
        v.addWidget(self.grafico_npsh)
        self.lbl_leyenda_npsh = QLabel(
            tr("<span style=\"color:{estilo_color_npsh}\">━ NPSH disponible</span> &nbsp; <span style=\"color:{estilo_color_npsh2}\">╌ NPSH requerido</span> &nbsp; │ margen en el caudal de funcionamiento").format(estilo_color_npsh=estilo.color("npsh_d"), estilo_color_npsh2=estilo.color("npsh_r")))
        self.lbl_leyenda_npsh.setWordWrap(True)
        self.lbl_leyenda_npsh.hide()
        v.addWidget(self.lbl_leyenda_npsh)
        self.lbl_npsh = QLabel()
        self.lbl_npsh.setWordWrap(True)
        v.addWidget(self.lbl_npsh)
        v.addWidget(QLabel(tr("<b>Bombas del catálogo que cumplen en todos los turnos</b>")))
        self.tabla_bombas = TablaFiltrable(tb.COLUMNAS_CANDIDATAS, "bombas", con_filtros=False)
        self.tabla_bombas.lbl_ayuda.setText(
            tr("«Usar esta» pone la bomba en la red (si no hay ninguna, entre la fuente y "
            "la primera tubería, con el cabezal detrás), vuelve a calcular con EPANET y "
            "rehace la ADT con su punto de funcionamiento.")
        )
        self.tabla_bombas.setMinimumHeight(120)
        # sin tope, con una o dos candidatas se comía la pestaña en blanco
        self.tabla_bombas.setMaximumHeight(200)
        self.tabla_bombas.vista.doubleClicked.connect(lambda _i: self._usar_elegida())
        v.addWidget(self.tabla_bombas)
        self.btn_usar = QPushButton(tr("Usar esta bomba"))
        self.btn_usar.clicked.connect(self._usar_elegida)
        v.addWidget(self.btn_usar)
        # el informe en texto ya no ocupa la pestaña: repetía la tabla, el
        # gráfico (en ASCII), el NPSH y las candidatas. Se abre aparte, para
        # leerlo entero o copiarlo
        self.salida_adt = _navegador()
        self.salida_adt.setFontFamily("monospace")
        self.salida_adt.setParent(w)
        self.salida_adt.hide()
        self.btn_informe_adt = QPushButton(tr("Informe completo de la ADT…"))
        self.btn_informe_adt.setToolTip(
            tr("El informe en texto: ADT por turno, formato del curso, punto de funcionamiento, "
            "succión y NPSH por turno, y las bombas que sirven. Se puede copiar."))
        self.btn_informe_adt.clicked.connect(self.abrir_informe_adt)
        v.addWidget(self.btn_informe_adt)
        v.addStretch(1)
        self._ventana_informe = None
        return w

    def abrir_informe_adt(self):
        """El informe de la ADT en una ventana que no bloquea, con «Copiar»."""
        from qgis.PyQt.QtWidgets import QApplication, QDialog

        v = self._ventana_informe
        if v is None or not vivo(v):
            v = QDialog(self)
            v.setWindowTitle(tr("Informe de la ADT"))
            v.setModal(False)
            v.resize(720, 560)
            caja = QVBoxLayout(v)
            v.texto = QTextBrowser()
            v.texto.setFontFamily("monospace")
            caja.addWidget(v.texto)
            fila = QHBoxLayout()
            copiar = QPushButton(tr("Copiar"))
            copiar.clicked.connect(lambda: QApplication.clipboard().setText(v.texto.toPlainText()))
            cerrar = QPushButton(tr("Cerrar"))
            cerrar.clicked.connect(v.close)
            fila.addStretch(1)
            fila.addWidget(copiar)
            fila.addWidget(cerrar)
            caja.addLayout(fila)
            self._ventana_informe = v
        v.texto.setPlainText(self.salida_adt.toPlainText() or "Sin ADT todavía.")
        v.show()
        v.raise_()

    def _tab_verificaciones(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        rejilla = QGridLayout()
        botones = (
            _boton(tr("Verificar red"), "verificar", self.pedirAccion),
            _boton(tr("Presión nominal y ariete…"), "presiones", self.pedirAccion),
            _boton(tr("Ventosas y purgas…"), "ventosas", self.pedirAccion),
            _boton(tr("Simular el ariete…"), "simular_ariete", self.pedirAccion,
                   tr("Transitorio de la parada de la bomba por el método de las "
                   "características, con el calderín y las ventosas.")),
            _boton(tr("Comparar protecciones…"), "protecciones", self.pedirAccion,
                   tr("Más ventosas, tanque unidireccional y volante de inercia, simulados "
                   "turno por turno contra la parada de la bomba y comparados.")),
            _boton(tr("Lavado de laterales"), "lavado", self.pedirAccion),
            _boton(tr("Subir de clase…"), "clases", self.pedirAccion,
                   tr("La clase de tubería que pide cada tramo que hoy trabaja sobre la suya, "
                   "con el costo de más, y aplicarla.")),
            _boton(tr("Válvula de alivio…"), "alivio", self.pedirAccion,
                   tr("Dónde poner una válvula de alivio y a cuánto tararla para que la red "
                   "parada no pase la clase de las tuberías, y cuántas quedan por subir.")),
            _boton(tr("Reguladoras…"), "reguladoras", self.pedirAccion,
                   tr("Válvula reguladora y consigna para las subunidades con presión de más.")),
            _boton(tr("DDA y PDA"), "comparar", self.pedirAccion,
                   tr("Compara la red por demanda y dependiente de la presión.")),
            _boton(tr("Ubicar válvulas…"), "ubicar_valvulas", self.pedirAccion,
                   tr("Pone una válvula (reductora, sostenedora…) a la entrada de las "
                   "subunidades que elija, con su consigna, y vuelve a calcular.")),
        )
        self._rejilla_verificaciones = rejilla
        self._botones_verificaciones = list(botones)
        self.modo_avanzado(True)
        v.addLayout(rejilla)
        self.verificaciones = _navegador()
        v.addWidget(self.verificaciones, 1)
        return w

    def modo_avanzado(self, avanzado: bool) -> None:
        """En básico, Verificaciones lleva solo los botones de todos los días;
        los demás siguen en el menú. La rejilla se rehace para no dejar huecos."""
        from . import modo

        rejilla = getattr(self, "_rejilla_verificaciones", None)
        if rejilla is None:
            return
        for b in self._botones_verificaciones:
            rejilla.removeWidget(b)
        i = 0
        for b in self._botones_verificaciones:
            visible = avanzado or b.property("accion") not in modo.ACCIONES_AVANZADAS
            b.setVisible(visible)
            if visible:
                rejilla.addWidget(b, i // 3, i % 3)
                i += 1

    def _tab_informes(self) -> QWidget:
        """Etiquetas del plano y el último informe (metrado y otros).

        Hasta la 0.84 llevaba además una rejilla de botones con metrado,
        memoria, plano, exportar… que repetía el menú: ahora están solo en
        Salidas, en la barra y en el menú."""
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox(tr("Etiquetas del plano"))
        vg = QVBoxLayout(g)
        self.lbl_etiquetas = QLabel("")
        self.lbl_etiquetas.setWordWrap(True)
        self.lbl_etiquetas.setStyleSheet(estilo.css("secundario"))
        vg.addWidget(self.lbl_etiquetas)
        self.chk_flechas = QCheckBox(tr("Flecha del sentido del flujo"))
        self.chk_flechas.setToolTip(
            tr("Una punta de flecha en el medio de cada tramo, como el «Flow arrow» "
            "de EPANET. Se aplica al momento sobre el grupo «Resultados».")
        )
        self.chk_flechas.toggled.connect(self.alternarFlechas.emit)
        vg.addWidget(self.chk_flechas)
        self.btn_etiquetas = QPushButton(tr("Elegir qué se etiqueta…"))
        self.btn_etiquetas.clicked.connect(self.elegirEtiquetas.emit)
        vg.addWidget(self.btn_etiquetas)
        v.addWidget(g)

        self.informe = _navegador()
        v.addWidget(self.informe, 1)
        return w

    # --- poner datos ---------------------------------------------------

    def limpiar(self):
        self.lbl_cabecera.setText(tr("Sin cálculo todavía. Use Calcular en la barra."))
        for t in self.tarjetas:
            t.poner(tb.Tarjeta("", "", ""))
            t.hide()
        for tabla in (self.tabla_sectores, self.tabla_emisores, self.tabla_tramos,
                      self.tabla_turnos, self.tabla_valvulas, self.tabla_adt, self.tabla_bombas,
                      self.tabla_subunidades, self.tabla_economico):
            tabla.poner([])
        self.lbl_subunidades.setText(tr("Se revisan solas al calcular la red."))
        for t in self.tarjetas_costos:
            t.poner(tb.Tarjeta("", "", ""))
            t.hide()
        self.btn_aplicar_economicos.setEnabled(False)
        self.lbl_adt.setText(tr("Sin ADT todavía."))
        self.lbl_potencia.setText("")
        self.lbl_aviso_bomba.setText("")
        self.lbl_aviso_bomba.hide()
        self.grafico.poner()
        self.grafico_npsh.poner()
        self.lbl_leyenda_npsh.hide()
        self.lbl_npsh.setText("")
        self.btn_usar.setEnabled(False)
        for navegador in (self.resumen, self.informe_turnos, self.salida_adt,
                          self.verificaciones, self.informe, self.detalle_subunidad,
                          self.informe_costos):
            navegador.clear()

    def poner_calculo(self, cabecera: str, tarjetas, sectores, emisores, tramos):
        self.lbl_cabecera.setText(cabecera)
        for widget, dato in zip(self.tarjetas, tarjetas):
            widget.poner(dato)
            widget.show()
        self.tabla_sectores.poner(sectores)
        self.tabla_emisores.poner(emisores)
        self.tabla_tramos.poner(tramos)

    def poner_subunidades(self, filas, html: str = ""):
        self.tabla_subunidades.poner(filas)
        self.lbl_subunidades.setText(html)
        self.detalle_subunidad.clear()
        if filas:
            self.tabla_subunidades.vista.selectRow(0)

    def poner_costos(self, tarjetas, filas, html: str = "", hay_cambios: bool = False):
        for widget in self.tarjetas_costos:
            widget.hide()
        for widget, dato in zip(self.tarjetas_costos, tarjetas):
            widget.poner(dato)
            widget.show()
        self.tabla_economico.poner(filas)
        self.informe_costos.setHtml(html)
        self.btn_aplicar_economicos.setEnabled(bool(hay_cambios))

    def poner_turnos(self, filas, html: Optional[str] = None):
        self.tabla_turnos.poner(filas)
        if html is not None:
            self.informe_turnos.setHtml(html)

    def poner_bomba(self, titulo, filas_adt, bombas=(), sistemas=(), punto=None,
                    candidatas=(), npsh_d=(), npsh_r=(), npsh_texto="", npsh_nivel="ok",
                    filas_curso=(), diseno=None, destacado="", info_punto="",
                    potencia_texto="", aviso_texto=""):
        self.lbl_adt.setText(titulo)
        self.lbl_potencia.setText(potencia_texto)
        self.lbl_potencia.setVisible(bool(potencia_texto))
        self.lbl_aviso_bomba.setText(aviso_texto)
        self.lbl_aviso_bomba.setVisible(bool(aviso_texto))
        self._desgloses = {"plugin": list(filas_adt), "curso": list(filas_curso or ())}
        self.cmb_desglose.setEnabled(bool(filas_curso))
        if not filas_curso:
            self.cmb_desglose.setCurrentIndex(0)
        self._poner_desglose()
        self.grafico.poner(bombas, sistemas, punto, npsh_d, npsh_r,
                           diseno=diseno, destacado=destacado, info_punto=info_punto)
        self.grafico_npsh.poner(npsh_d, npsh_r, q_func=punto[0] if punto else None,
                                eje_q=self.grafico.eje_q())
        self.lbl_leyenda_npsh.setVisible(bool(npsh_d or npsh_r))
        color = {"cavita": "error", "justo": "aviso"}.get(npsh_nivel)
        self.lbl_npsh.setText(npsh_texto)
        self.lbl_npsh.setStyleSheet(estilo.css(color) if color else "")
        self.tabla_bombas.poner(candidatas)
        self.btn_usar.setEnabled(bool(candidatas))
        if candidatas:
            self.tabla_bombas.vista.selectRow(0)

    def _poner_desglose(self, *_a):
        clave = self.cmb_desglose.currentData() or "plugin"
        filas = self._desgloses.get(clave) or self._desgloses.get("plugin") or []
        self.tabla_adt.poner(filas)

    def _usar_elegida(self):
        filas = self.tabla_bombas.vista.selectionModel().selectedRows()
        if not filas:
            return
        fila = self.tabla_bombas.fila_de(filas[0])
        if fila is not None:
            self.usarBomba.emit(int(fila["indice"]))

    def mostrar_html(self, html: str, destino: str = "resumen", traer: bool = True):
        navegador = {
            "resumen": self.resumen,
            "turnos": self.informe_turnos,
            "bomba": self.salida_adt,
            "verificaciones": self.verificaciones,
            "informes": self.informe,
            "subunidades": self.detalle_subunidad,
            "costos": self.informe_costos,
        }.get(destino, self.resumen)
        navegador.setHtml(estilo.html_para_tema(html))
        if traer:
            self.ir_a(destino)

    def mostrar_texto_adt(self, texto: str):
        self.salida_adt.setPlainText(texto)
        self.ir_a("bomba")

    def ir_a(self, destino: str):
        """Pone la página delante en su grupo y pide al panel que la traiga."""
        pagina = self.paginas.get(destino)
        if pagina is None:
            return
        for grupo in (self.tabs_calculo, self.tabs_verificacion):
            i = grupo.indexOf(pagina)
            if i >= 0:
                grupo.setCurrentIndex(i)
        self.pedirPagina.emit(destino)
