"""Presentación de la red: filtrar la red por turno y elegir qué se rotula.

Solo widgets y señales. Quien arma las capas es `acciones.presentacion`.
Desde la 0.85 es una página de la pestaña Salidas del panel, no un panel aparte.
"""

from __future__ import annotations

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core import presentacion as pres
from ..core.i18n import tr


class DockPresentacion(QWidget):
    """Modo (matriz / turnos), turno y rótulos. Cada cambio se aplica al momento."""

    cambiado = pyqtSignal(str)      # "todo" | "turno" | "rotulos" | "opciones"
    pedirCalculo = pyqtSignal()
    pedirZoom = pyqtSignal()
    pedirQuitar = pyqtSignal()
    pedirReleer = pyqtSignal()
    pedirImagen = pyqtSignal()
    #: una vista del proyecto («diseno», «res:<id>», «turno:<id>», «plano»)
    vistaElegida = pyqtSignal(str)
    pedirTemas = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AgroftHidraulicaPresentacion")
        cuerpo = QWidget()
        v = QVBoxLayout(cuerpo)

        # vistas del proyecto (0.87): navegar por los grupos de capas
        gv = QGroupBox(tr("Vistas del proyecto"))
        vv = QVBoxLayout(gv)
        fila = QHBoxLayout()
        self.btn_vista_ant = QPushButton("◀")
        self.btn_vista_ant.setToolTip(tr("Vista anterior"))
        self.btn_vista_ant.setAccessibleName("Vista anterior")
        self.btn_vista_ant.setMaximumWidth(34)
        self.cmb_vista = QComboBox()
        self.cmb_vista.setToolTip(
            tr("Enciende lo de la vista y apaga lo demás del plugin: el diseño, cada capa de "
            "resultados, cada turno o el plano de obra."))
        self.cmb_vista.setAccessibleName("Vista del proyecto")
        self.btn_vista_sig = QPushButton("▶")
        self.btn_vista_sig.setToolTip(tr("Vista siguiente"))
        self.btn_vista_sig.setAccessibleName("Vista siguiente")
        self.btn_vista_sig.setMaximumWidth(34)
        fila.addWidget(self.btn_vista_ant)
        fila.addWidget(self.cmb_vista, 1)
        fila.addWidget(self.btn_vista_sig)
        vv.addLayout(fila)
        self.chk_temas = QCheckBox(tr("Guardar cada vista como tema de mapa"))
        self.chk_temas.setChecked(True)
        self.chk_temas.setToolTip(
            tr("El tema queda en el proyecto con el nombre de la vista: se elige también desde "
            "el panel Capas, y el plano puede tener un mapa por tema."))
        vv.addWidget(self.chk_temas)
        self.btn_temas = QPushButton(tr("Crear los temas de todas las vistas"))
        self.btn_temas.setToolTip(
            tr("Un tema de mapa por vista, de una vez. Tras recalcular, vuelva a pulsarlo: "
            "las capas de resultados son nuevas."))
        vv.addWidget(self.btn_temas)
        v.addWidget(gv)

        g = QGroupBox(tr("Presentación rotulada (capas temporales)"))
        vg = QVBoxLayout(g)
        self.rb_matriz = QRadioButton(tr("Red matriz, con rótulos"))
        self.rb_turnos = QRadioButton(tr("Turnos de riego por color"))
        self.rb_matriz.setChecked(True)
        self._modos = QButtonGroup(self)
        self._modos.addButton(self.rb_matriz)
        self._modos.addButton(self.rb_turnos)
        vg.addWidget(self.rb_matriz)
        vg.addWidget(self.rb_turnos)
        fila = QHBoxLayout()
        fila.addWidget(QLabel(tr("Turno:")))
        self.cmb_turno = QComboBox()
        fila.addWidget(self.cmb_turno, 1)
        vg.addLayout(fila)
        v.addWidget(g)

        self.g_rotulos = QGroupBox(tr("Rótulos de la red matriz"))
        f = QFormLayout(self.g_rotulos)
        self.cmb_tuberias = QComboBox()
        for m in pres.MAGNITUDES_TRAMO:
            self.cmb_tuberias.addItem(m.titulo, m.clave)
        self.cmb_nudos = QComboBox()
        for m in pres.MAGNITUDES_NODO:
            self.cmb_nudos.addItem(m.titulo, m.clave)
        self.chk_unidad = QCheckBox(tr("Con la unidad (1.38 m/s)"))
        self.chk_unidad.setChecked(True)
        f.addRow(tr("Tuberías:"), self.cmb_tuberias)
        f.addRow(tr("Nudos:"), self.cmb_nudos)
        f.addRow("", self.chk_unidad)
        self.cmb_tuberias.setCurrentIndex(1)
        v.addWidget(self.g_rotulos)

        self.g_turnos = QGroupBox(tr("Turnos"))
        vt = QVBoxLayout(self.g_turnos)
        self.chk_red_riego = QCheckBox(tr("Colorear también portalaterales y laterales"))
        self.chk_red_riego.setChecked(True)
        self.chk_matriz = QCheckBox(tr("Mostrar la red matriz (gris, sin rótulos)"))
        self.chk_matriz.setChecked(True)
        self.chk_rotular_sub = QCheckBox(tr("Rotular las subunidades con su turno"))
        vt.addWidget(self.chk_red_riego)
        vt.addWidget(self.chk_matriz)
        vt.addWidget(self.chk_rotular_sub)
        v.addWidget(self.g_turnos)

        self.chk_ocultar = QCheckBox(tr("Ocultar las demás capas de la red mientras tanto"))
        self.chk_ocultar.setChecked(True)
        v.addWidget(self.chk_ocultar)

        botones = QHBoxLayout()
        self.btn_zoom = QPushButton("Zoom")
        self.btn_releer = QPushButton(tr("Releer la red"))
        self.btn_calcular = QPushButton(tr("Calcular turnos"))
        self.btn_quitar = QPushButton(tr("Quitar capas"))
        for b in (self.btn_zoom, self.btn_releer, self.btn_calcular, self.btn_quitar):
            botones.addWidget(b)
        v.addLayout(botones)
        self.btn_imagen = QPushButton(tr("Guardar imagen del mapa…"))
        self.btn_imagen.setToolTip(
            tr("Guarda lo que se ve en el mapa (con los rótulos) como PNG, a doble "
            "resolución, para la memoria o una presentación."))
        v.addWidget(self.btn_imagen)
        self.btn_calcular.setToolTip(
            tr("Calcula la red turno a turno con EPANET: hace falta para rotular presión, "
            "carga y pérdidas de cada turno."))
        self.btn_releer.setToolTip(tr("Vuelve a leer las capas de la red (tras editarla o calcular)."))
        self.btn_quitar.setToolTip(tr("Quita el grupo «Presentación» y vuelve a encender lo que se apagó."))

        self.lbl_estado = QLabel("")
        self.lbl_estado.setWordWrap(True)
        v.addWidget(self.lbl_estado)
        v.addStretch(1)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(cuerpo)
        fuera = QVBoxLayout(self)
        fuera.setContentsMargins(0, 0, 0, 0)
        fuera.addWidget(area)

        self.rb_matriz.toggled.connect(self._al_cambiar_modo)
        self.cmb_turno.currentIndexChanged.connect(lambda *_: self.cambiado.emit("turno"))
        for w in (self.cmb_tuberias, self.cmb_nudos):
            w.currentIndexChanged.connect(lambda *_: self.cambiado.emit("rotulos"))
        self.chk_unidad.toggled.connect(lambda *_: self.cambiado.emit("rotulos"))
        self.chk_rotular_sub.toggled.connect(lambda *_: self.cambiado.emit("rotulos"))
        self.chk_matriz.toggled.connect(lambda *_: self.cambiado.emit("opciones"))
        self.chk_red_riego.toggled.connect(lambda *_: self.cambiado.emit("todo"))
        self.chk_ocultar.toggled.connect(lambda *_: self.cambiado.emit("opciones"))
        self.btn_zoom.clicked.connect(self.pedirZoom.emit)
        self.btn_releer.clicked.connect(self.pedirReleer.emit)
        self.btn_calcular.clicked.connect(self.pedirCalculo.emit)
        self.btn_quitar.clicked.connect(self.pedirQuitar.emit)
        self.btn_imagen.clicked.connect(self.pedirImagen.emit)
        self.cmb_vista.activated.connect(lambda *_: self._emitir_vista())
        self.btn_vista_ant.clicked.connect(lambda: self._mover_vista(-1))
        self.btn_vista_sig.clicked.connect(lambda: self._mover_vista(1))
        self.btn_temas.clicked.connect(self.pedirTemas.emit)
        self._al_cambiar_modo(True, emitir=False)

    # ------------------------------------------------------------------
    def _al_cambiar_modo(self, *_args, emitir=True):
        matriz = self.rb_matriz.isChecked()
        self.g_rotulos.setEnabled(matriz)
        self.g_turnos.setEnabled(not matriz)
        if emitir:
            self.cambiado.emit("todo")

    def poner_vistas(self, vistas) -> None:
        """[(clave, título)]: rellena el selector conservando la elegida."""
        actual = self.cmb_vista.currentData()
        self.cmb_vista.blockSignals(True)
        self.cmb_vista.clear()
        for clave, titulo in vistas:
            self.cmb_vista.addItem(titulo, clave)
        i = self.cmb_vista.findData(actual)
        self.cmb_vista.setCurrentIndex(i if i >= 0 else 0)
        self.cmb_vista.blockSignals(False)
        hay = self.cmb_vista.count() > 1
        for w in (self.btn_vista_ant, self.btn_vista_sig):
            w.setEnabled(hay)

    def vista(self) -> str:
        return self.cmb_vista.currentData() or ""

    def guardar_temas(self) -> bool:
        return self.chk_temas.isChecked()

    def _emitir_vista(self) -> None:
        clave = self.vista()
        if clave:
            self.vistaElegida.emit(clave)

    def _mover_vista(self, paso: int) -> None:
        n = self.cmb_vista.count()
        if n == 0:
            return
        self.cmb_vista.setCurrentIndex((self.cmb_vista.currentIndex() + paso) % n)
        self._emitir_vista()

    def poner_turnos(self, turnos):
        actual = self.turno()
        self.cmb_turno.blockSignals(True)
        self.cmb_turno.clear()
        self.cmb_turno.addItem("Todos", pres.TODOS)
        for n in turnos:
            self.cmb_turno.addItem(tr("Turno {n}").format(n=n), int(n))
        i = self.cmb_turno.findData(actual)
        self.cmb_turno.setCurrentIndex(i if i >= 0 else 0)
        self.cmb_turno.blockSignals(False)

    # lo que eligió el usuario --------------------------------------------
    def modo(self) -> str:
        return pres.MODO_MATRIZ if self.rb_matriz.isChecked() else pres.MODO_TURNOS

    def turno(self) -> int:
        d = self.cmb_turno.currentData()
        try:
            return int(d or 0)
        except (TypeError, ValueError):
            return 0

    def rotulo_tuberias(self) -> str:
        return self.cmb_tuberias.currentData() or "ninguno"

    def rotulo_nudos(self) -> str:
        return self.cmb_nudos.currentData() or "ninguno"

    def estado(self, texto: str):
        self.lbl_estado.setText(texto)
