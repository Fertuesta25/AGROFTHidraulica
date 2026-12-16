"""El informe de la autoprueba: qué pasó, qué falló y cómo enviarlo."""

from __future__ import annotations

from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ..compat import buscar_enum
from . import estilo
from ..core.i18n import tr


class DialogoAutoprueba(QDialog):

    def __init__(self, padre, informe):
        super().__init__(padre)
        self.setWindowTitle(tr("Autoprueba de AGROFT Riego"))
        self.setMinimumSize(860, 520)
        self.informe = informe
        v = QVBoxLayout(self)
        if informe.fallos:
            texto = (tr("{informe_fallos} paso(s) fallaron. Copie el informe y envíelo: lleva la versión de QGIS y la traza de cada fallo.").format(informe_fallos=informe.fallos))
            color = "error"
        else:
            texto = "Todo pasó: el plugin funciona en esta versión de QGIS."
            color = "ok"
        lbl = QLabel(texto)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(estilo.css(color, "font-weight: bold"))
        v.addWidget(lbl)
        self.texto = QPlainTextEdit(informe.texto())
        self.texto.setReadOnly(True)
        fuente = QFont("Consolas")
        monoespaciada = buscar_enum(QFont, "Monospace")
        if monoespaciada is not None:
            fuente.setStyleHint(monoespaciada)
        self.texto.setFont(fuente)
        v.addWidget(self.texto, 1)
        h = QHBoxLayout()
        b_copiar = QPushButton(tr("Copiar el informe"))
        b_copiar.clicked.connect(self.copiar)
        b_guardar = QPushButton(tr("Guardar…"))
        b_guardar.clicked.connect(self.guardar)
        b_cerrar = QPushButton(tr("Cerrar"))
        b_cerrar.clicked.connect(self.accept)
        h.addWidget(b_copiar)
        h.addWidget(b_guardar)
        h.addStretch(1)
        h.addWidget(b_cerrar)
        v.addLayout(h)

    def copiar(self):
        QApplication.clipboard().setText(self.informe.texto())

    def guardar(self):
        ruta, _ = QFileDialog.getSaveFileName(self, tr("Guardar el informe"), "autoprueba_agroft.txt",
                                              tr("Texto (*.txt)"))
        if ruta:
            with open(ruta, "w", encoding="utf-8") as fh:
                fh.write(self.informe.texto())
