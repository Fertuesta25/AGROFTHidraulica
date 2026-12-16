"""Ventana «Exportar a AutoCAD»: qué capas van al DXF, de qué parte de la red
y a qué archivo."""

from __future__ import annotations

import os
from typing import List, Optional, Tuple

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core.exportar_cad import OpcionesCad
from . import estilo
from ..core.i18n import tr

BOTONES = (buscar_enum(QDialogButtonBox, "Ok") or 0) | (buscar_enum(QDialogButtonBox, "Cancel") or 0)


class DialogoCad(QDialog):
    """`turnos`: (clave, etiqueta) para el alcance; `cuentas`: lo que hay de
    cada cosa, para que se vea antes de exportar (p. ej. 5566 emisores)."""

    def __init__(self, padre, turnos: List[Tuple[str, str]], ruta: str,
                 cuentas: Optional[dict] = None, opciones: Optional[OpcionesCad] = None,
                 hay_curvas: bool = True, hay_subunidades: bool = True):
        super().__init__(padre)
        self.setWindowTitle(tr("Exportar a AutoCAD (.dxf)"))
        self.setMinimumWidth(520)
        o = opciones or OpcionesCad()
        c = cuentas or {}
        v = QVBoxLayout(self)

        g = QGroupBox(tr("Qué se exporta (cada cosa en su capa)"))
        gv = QVBoxLayout(g)

        def casilla(texto, marcada, cuenta=None, activa=True):
            cb = QCheckBox(texto + (f"  ({cuenta})" if cuenta else ""))
            cb.setChecked(marcada and activa)
            cb.setEnabled(activa)
            gv.addWidget(cb)
            return cb

        self.cb_tuberias = casilla(tr("Tuberías por tipo: conducción, matriz, portalaterales, laterales"),
                                   o.tuberias, c.get("tuberias"))
        fila = QHBoxLayout()
        fila.setContentsMargins(24, 0, 0, 0)
        self.cb_diametros = QCheckBox(tr("Rotular diámetros"))
        self.cb_diametros.setChecked(o.rotular_diametros)
        self.cb_laterales = QCheckBox(tr("también en los laterales"))
        self.cb_laterales.setChecked(o.rotular_laterales)
        fila.addWidget(self.cb_diametros)
        fila.addWidget(self.cb_laterales)
        fila.addStretch(1)
        gv.addLayout(fila)
        self.cb_valvulas = casilla(tr("Válvulas, bomba, cabezal y fuente (bloques con su nombre)"),
                                   o.valvulas, c.get("valvulas"))
        self.cb_subunidades = casilla(tr("Subunidades, una capa por turno, con su nombre"),
                                      o.subunidades, c.get("subunidades"), hay_subunidades)
        self.cb_emisores = casilla(tr("Emisores (goteros)"), o.emisores, c.get("emisores"))
        self.cb_curvas = casilla(tr("Curvas de nivel cada 1 m, maestras cada 5 m rotuladas"),
                                 o.curvas, None, hay_curvas)
        self.cb_tuberias.toggled.connect(self._activar)
        self.cb_diametros.toggled.connect(self._activar)
        v.addWidget(g)

        g2 = QGroupBox(tr("De qué parte de la red"))
        f2 = QFormLayout(g2)
        self.cmb_turno = QComboBox()
        self.cmb_turno.addItem("Toda la red", "")
        for clave, etiqueta in turnos:
            self.cmb_turno.addItem(etiqueta, clave)
        f2.addRow(tr("Alcance:"), self.cmb_turno)
        self.cb_seleccion = QCheckBox(tr("Solo lo seleccionado en el mapa (tramos, nudos y subunidades)"))
        f2.addRow("", self.cb_seleccion)
        v.addWidget(g2)

        g3 = QGroupBox(tr("Tamaños en el plano"))
        f3 = QFormLayout(g3)
        self.spn_texto = QDoubleSpinBox()
        self.spn_texto.setRange(0.1, 50.0)
        self.spn_texto.setDecimals(1)
        self.spn_texto.setSuffix(" m")
        self.spn_texto.setValue(o.altura_texto)
        self.spn_simbolo = QDoubleSpinBox()
        self.spn_simbolo.setRange(0.1, 50.0)
        self.spn_simbolo.setDecimals(1)
        self.spn_simbolo.setSuffix(" m")
        self.spn_simbolo.setValue(o.simbolo)
        f3.addRow(tr("Altura del texto:"), self.spn_texto)
        f3.addRow(tr("Tamaño de los símbolos:"), self.spn_simbolo)
        v.addWidget(g3)

        fila = QHBoxLayout()
        fila.addWidget(QLabel(tr("Archivo:")))
        self.txt_ruta = QLineEdit(ruta)
        fila.addWidget(self.txt_ruta, 1)
        b = QPushButton("…")
        b.setFixedWidth(32)
        b.clicked.connect(self._elegir)
        fila.addWidget(b)
        v.addLayout(fila)

        nota = QLabel(tr("DXF de AutoCAD R12: lo abren AutoCAD, BricsCAD, ZWCAD, LibreCAD y QCAD. "
                      "Coordenadas del proyecto, en metros."))
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        v.addWidget(nota)
        botones = QDialogButtonBox(BOTONES)
        ok = botones.button(buscar_enum(QDialogButtonBox, "Ok"))
        if ok is not None:
            ok.setText(tr("Exportar"))
        botones.accepted.connect(self._aceptar)
        botones.rejected.connect(self.reject)
        v.addWidget(botones)
        self._activar()

    def _activar(self, *_a):
        self.cb_diametros.setEnabled(self.cb_tuberias.isChecked())
        self.cb_laterales.setEnabled(self.cb_tuberias.isChecked() and self.cb_diametros.isChecked())

    def _elegir(self):
        ruta, _ = QFileDialog.getSaveFileName(self, tr("Guardar el DXF"), self.txt_ruta.text(),
                                              tr("AutoCAD DXF (*.dxf)"))
        if ruta:
            self.txt_ruta.setText(ruta)

    def _aceptar(self):
        ruta = self.txt_ruta.text().strip()
        if not ruta:
            self._elegir()
            ruta = self.txt_ruta.text().strip()
            if not ruta:
                return
        if not ruta.lower().endswith(".dxf"):
            self.txt_ruta.setText(ruta + ".dxf")
        self.accept()

    # --- lo elegido ------------------------------------------------------
    @property
    def ruta(self) -> str:
        return self.txt_ruta.text().strip()

    @property
    def turno(self) -> str:
        return self.cmb_turno.currentData() or ""

    @property
    def solo_seleccion(self) -> bool:
        return self.cb_seleccion.isChecked()

    def opciones(self) -> OpcionesCad:
        return OpcionesCad(
            tuberias=self.cb_tuberias.isChecked(),
            valvulas=self.cb_valvulas.isChecked(),
            subunidades=self.cb_subunidades.isChecked(),
            emisores=self.cb_emisores.isChecked(),
            curvas=self.cb_curvas.isChecked(),
            rotular_diametros=self.cb_diametros.isChecked(),
            rotular_laterales=self.cb_laterales.isChecked(),
            altura_texto=self.spn_texto.value(),
            simbolo=self.spn_simbolo.value(),
        )


def ruta_por_omision(proyecto: str) -> str:
    """Junto al proyecto de QGIS, con su nombre: «Uva48ha_CAD.dxf»."""
    if proyecto:
        base, _ext = os.path.splitext(proyecto)
        return base + ".dxf"
    return os.path.join(os.path.expanduser("~"), "red_riego.dxf")
