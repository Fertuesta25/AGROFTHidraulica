"""Cómo instalar el motor EPANET (epyt), si se quiere (0.136.0)."""

from __future__ import annotations

from typing import Callable, Optional

from qgis.PyQt.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..core import motor_ayuda as ayuda
from ..core.i18n import tr
from . import estilo


class DialogoMotor(QDialog):
    """Explica que EPANET es opcional, para qué sirve y cómo instalarlo.

    No instala nada: el plugin no ejecuta programas ni `pip`. Da el comando
    listo para copiar y un botón para volver a buscar el motor.
    """

    def __init__(self, padre=None, estado: str = "",
                 comprobar: Optional[Callable[[], str]] = None):
        super().__init__(padre)
        self.setWindowTitle(tr("Motor EPANET (opcional)"))
        self.setMinimumWidth(560)
        self._comprobar = comprobar
        v = QVBoxLayout(self)

        self.lbl_estado = QLabel(estado or ayuda.resumen_sin_motor())
        self.lbl_estado.setWordWrap(True)
        self.lbl_estado.setStyleSheet(estilo.css("secundario", "font-weight: bold"))
        v.addWidget(self.lbl_estado)

        texto = QLabel(ayuda.html())
        texto.setWordWrap(True)
        v.addWidget(texto)

        fila = QHBoxLayout()
        self.txt_comando = QLineEdit(ayuda.comando())
        self.txt_comando.setReadOnly(True)
        self.txt_comando.setProperty("sin_traducir", True)
        fila.addWidget(self.txt_comando, 1)
        self.btn_copiar = QPushButton(tr("Copiar comando"))
        self.btn_copiar.clicked.connect(self.copiar)
        fila.addWidget(self.btn_copiar)
        v.addLayout(fila)

        self.lbl_copiado = QLabel("")
        self.lbl_copiado.setStyleSheet(estilo.css("ok"))
        v.addWidget(self.lbl_copiado)

        botones = QHBoxLayout()
        botones.addStretch(1)
        self.btn_comprobar = QPushButton(tr("Comprobar de nuevo"))
        self.btn_comprobar.setToolTip(tr("Vuelve a buscar el motor; úselo tras instalarlo y reiniciar QGIS."))
        self.btn_comprobar.clicked.connect(self.comprobar)
        self.btn_comprobar.setEnabled(comprobar is not None)
        botones.addWidget(self.btn_comprobar)
        cerrar = QPushButton(tr("Cerrar"))
        cerrar.clicked.connect(self.accept)
        botones.addWidget(cerrar)
        v.addLayout(botones)

    def copiar(self) -> None:
        QApplication.clipboard().setText(self.txt_comando.text())
        self.lbl_copiado.setText(tr("Comando copiado. Péguelo en la consola y pulse Intro."))

    def comprobar(self) -> None:
        if self._comprobar is not None:
            self.lbl_estado.setText(self._comprobar())
