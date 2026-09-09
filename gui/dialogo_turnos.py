"""Ventana de los turnos de riego.

Arriba, los datos de operación —caudal disponible, jornada, hora de arranque y
tiempo de cambio—. A la izquierda, la tabla de sectores con su turno, que se
puede cambiar a mano. A la derecha, el cronograma que sale de ese reparto y
los avisos.

La tabla de sectores es editable a propósito: el reparto automático no sabe
que el sector 7 está al otro lado del río ni que la caseta de válvulas de los
sectores 2 y 3 es la misma. Se propone, y el proyectista decide. Cada cambio
recalcula el cronograma al momento, para que se vea enseguida qué cuesta.

El cálculo está en `core.turnos`; aquí solo se recogen datos y se pintan
resultados.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum, qt
from ..core import turnos as nucleo

#: En Qt6 estos viven en `QDialogButtonBox.StandardButton`, no en la clase.
BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")

COLUMNAS = ["Sector", "Área (ha)", "Caudal (L/s)", "Turno"]
COL_TURNO = 3

CRONOGRAMA = ["Turno", "Sectores", "Área (ha)", "Caudal (L/s)", "Horas", "Horario"]


class DialogoTurnos(QDialog):
    """Reparte los sectores en turnos y enseña el cronograma que sale."""

    def __init__(
        self,
        padre,
        sectores: List[nucleo.SectorRiego],
        caudal_max: float = 0.0,
        jornada: float = 20.0,
        tiempo_cambio: float = 0.0,
        emisores_sin_sector: Optional[List[str]] = None,
    ):
        super().__init__(padre)
        self.setWindowTitle("Turnos de riego por sectores")
        self.setMinimumSize(920, 560)
        self.sectores = list(sectores)
        self._sin_sector = list(emisores_sin_sector or [])
        self.plan: Optional[nucleo.Plan] = None
        self._pintando = False

        raiz = QVBoxLayout(self)
        raiz.addWidget(self._caja_datos(caudal_max, jornada, tiempo_cambio))

        divisor = QSplitter(qt("Horizontal"))
        divisor.addWidget(self._panel_sectores())
        divisor.addWidget(self._panel_cronograma())
        divisor.setStretchFactor(0, 3)
        divisor.setStretchFactor(1, 4)
        raiz.addWidget(divisor, 1)

        self.chk_calcular = QCheckBox(
            "Calcular la red turno por turno (cierra los sectores que no riegan)"
        )
        self.chk_calcular.setChecked(True)
        self.chk_calcular.setToolTip(
            "Un cálculo por turno con la red recortada a los sectores que riegan. "
            "Es lo que revela si un turno deja sin presión a un sector lejano."
        )
        raiz.addWidget(self.chk_calcular)

        self.chk_color = QCheckBox("Pintar la capa de sectores por turno")
        self.chk_color.setChecked(True)
        raiz.addWidget(self.chk_color)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.button(BOTON_OK).setText("Aplicar")
        botones.button(BOTON_CANCELAR).setText("Cancelar")
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)

        self.repartir()

    # ------------------------------------------------------------------
    # construcción
    # ------------------------------------------------------------------

    def _caja_datos(self, caudal_max, jornada, tiempo_cambio) -> QWidget:
        caja = QGroupBox("Operación")
        fila = QHBoxLayout(caja)

        izq = QFormLayout()
        self.spn_caudal = QDoubleSpinBox()
        self.spn_caudal.setRange(0.0, 100000.0)
        self.spn_caudal.setDecimals(2)
        self.spn_caudal.setSuffix(" L/s")
        self.spn_caudal.setValue(float(caudal_max))
        self.spn_caudal.setSpecialValueText("sin límite")
        self.spn_caudal.setToolTip(
            "El que puede dar la fuente o la bomba. Es el que decide cuántos "
            "turnos hacen falta."
        )
        izq.addRow("Caudal disponible", self.spn_caudal)

        self.spn_jornada = QDoubleSpinBox()
        self.spn_jornada.setRange(1.0, 24.0)
        self.spn_jornada.setDecimals(1)
        self.spn_jornada.setSuffix(" h")
        self.spn_jornada.setValue(float(jornada))
        izq.addRow("Jornada de riego", self.spn_jornada)
        fila.addLayout(izq)

        med = QFormLayout()
        self.hora_inicio = QTimeEdit()
        self.hora_inicio.setDisplayFormat("HH:mm")
        _poner_hora(self.hora_inicio, 5, 0)
        med.addRow("Hora de arranque", self.hora_inicio)

        self.spn_cambio = QDoubleSpinBox()
        self.spn_cambio.setRange(0.0, 12.0)
        self.spn_cambio.setDecimals(2)
        self.spn_cambio.setSuffix(" h")
        self.spn_cambio.setValue(float(tiempo_cambio))
        self.spn_cambio.setToolTip(
            "Lo que se tarda entre un turno y el siguiente: maniobra de "
            "válvulas o cambio de postura."
        )
        med.addRow("Tiempo de cambio", self.spn_cambio)
        fila.addLayout(med)

        der = QFormLayout()
        self.chk_fijar = QCheckBox("Fijar el número de turnos")
        self.chk_fijar.setToolTip(
            "Sin marcar, salen los turnos que hagan falta para no pasarse del "
            "caudal. Marcado, se reparte en los que usted diga y el caudal "
            "solo se equilibra."
        )
        der.addRow(self.chk_fijar)
        self.spn_turnos = QSpinBox()
        self.spn_turnos.setRange(1, 99)
        self.spn_turnos.setValue(2)
        self.spn_turnos.setEnabled(False)
        der.addRow("Número de turnos", self.spn_turnos)
        self.chk_fijar.toggled.connect(self.spn_turnos.setEnabled)
        fila.addLayout(der)

        self.btn_repartir = QPushButton("Repartir automáticamente")
        self.btn_repartir.clicked.connect(self.repartir)
        fila.addWidget(self.btn_repartir)
        return caja

    def _panel_sectores(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 6, 0)
        v.addWidget(QLabel("Sectores. Cambie el turno si quiere otro reparto:"))
        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(COLUMNAS)
        self.tabla.verticalHeader().setVisible(False)
        _estirar(self.tabla, 0)
        self.tabla.cellChanged.connect(self._al_editar)
        v.addWidget(self.tabla, 1)
        return w

    def _panel_cronograma(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 0, 0, 0)
        self.lbl_resumen = QLabel()
        self.lbl_resumen.setWordWrap(True)
        v.addWidget(self.lbl_resumen)

        self.tabla_crono = QTableWidget(0, len(CRONOGRAMA))
        self.tabla_crono.setHorizontalHeaderLabels(CRONOGRAMA)
        self.tabla_crono.verticalHeader().setVisible(False)
        _estirar(self.tabla_crono, 1)
        v.addWidget(self.tabla_crono, 1)

        self.lbl_avisos = QLabel()
        self.lbl_avisos.setWordWrap(True)
        self.lbl_avisos.setStyleSheet("color:#b45309;")
        v.addWidget(self.lbl_avisos)
        return w

    # ------------------------------------------------------------------
    # cálculo
    # ------------------------------------------------------------------

    def _comunes(self) -> dict:
        hora = self.hora_inicio.time()
        return dict(
            caudal_max=self.spn_caudal.value(),
            jornada=self.spn_jornada.value(),
            hora_inicio=hora.hour() + hora.minute() / 60.0,
            tiempo_cambio=self.spn_cambio.value(),
            emisores_sin_sector=self._sin_sector,
        )

    def repartir(self, *_a):
        """Reparto automático: se tira lo que hubiera en la columna «Turno»."""
        self.plan = nucleo.planificar(
            self.sectores,
            turnos_fijos=self.spn_turnos.value() if self.chk_fijar.isChecked() else 0,
            **self._comunes(),
        )
        self._pintar_todo()

    def recalcular(self, *_a):
        """Recalcula respetando los turnos que hay ahora mismo en la tabla."""
        self.plan = nucleo.planificar(
            self.sectores, asignacion=self._asignacion_de_la_tabla(), **self._comunes()
        )
        self._pintar_cronograma()

    def _asignacion_de_la_tabla(self) -> Dict[str, int]:
        salida: Dict[str, int] = {}
        for fila in range(self.tabla.rowCount()):
            celda = self.tabla.item(fila, COL_TURNO)
            if celda is None:
                continue
            texto = "".join(c for c in celda.text() if c.isdigit())
            salida[self.sectores[fila].id] = int(texto) if texto else 0
        return salida

    def _al_editar(self, _fila, columna):
        if self._pintando or columna != COL_TURNO:
            return
        self.recalcular()

    # ------------------------------------------------------------------
    # pintado
    # ------------------------------------------------------------------

    def _pintar_todo(self):
        self._pintando = True
        try:
            asignacion = self.plan.asignacion() if self.plan else {}
            self.tabla.setRowCount(len(self.sectores))
            for fila, s in enumerate(self.sectores):
                self._celda(fila, 0, s.etiqueta, editable=False)
                self._celda(fila, 1, f"{s.area_ha:.2f}", editable=False)
                self._celda(fila, 2, f"{s.caudal_ls:.2f}", editable=False)
                numero = asignacion.get(s.id, 0)
                self._celda(fila, COL_TURNO, str(numero) if numero else "")
        finally:
            self._pintando = False
        self._pintar_cronograma()

    def _celda(self, fila, columna, texto, editable=True):
        item = QTableWidgetItem(texto)
        if not editable:
            marca = buscar_enum(QTableWidgetItem, "ItemIsEditable")
            if marca is not None:
                try:
                    item.setFlags(item.flags() & ~marca)
                except (TypeError, AttributeError):
                    pass
        self.tabla.setItem(fila, columna, item)

    def _pintar_cronograma(self):
        plan = self.plan
        if plan is None:
            return
        filas = plan.filas()
        self.tabla_crono.setRowCount(len(filas))
        for i, fila in enumerate(filas):
            for j, texto in enumerate(fila):
                self.tabla_crono.setItem(i, j, QTableWidgetItem(texto))

        self.lbl_resumen.setText(
            f"<b>{plan.resumen()}</b><br>"
            + "<br>".join(plan.mensajes)
        )
        self.lbl_avisos.setText("<br>".join(f"⚠ {a}" for a in plan.alertas))

    # ------------------------------------------------------------------
    # lo que se lleva el plugin
    # ------------------------------------------------------------------

    def asignacion(self) -> Dict[str, int]:
        return self.plan.asignacion() if self.plan else {}

    def calcular_por_turno(self) -> bool:
        return self.chk_calcular.isChecked()

    def pintar_por_turno(self) -> bool:
        return self.chk_color.isChecked()


def _poner_hora(widget, hora: int, minuto: int) -> None:
    from qgis.PyQt.QtCore import QTime

    widget.setTime(QTime(hora, minuto))


def _estirar(tabla: QTableWidget, columna: int) -> None:
    """La columna que lleva el texto largo se estira; el resto, al contenido."""
    cabecera = tabla.horizontalHeader()
    estirar = buscar_enum(type(cabecera), "Stretch")
    contenido = buscar_enum(type(cabecera), "ResizeToContents")
    if estirar is None or contenido is None:
        return
    try:
        cabecera.setStretchLastSection(False)
        for i in range(tabla.columnCount()):
            cabecera.setSectionResizeMode(i, estirar if i == columna else contenido)
    except (AttributeError, TypeError):
        pass
