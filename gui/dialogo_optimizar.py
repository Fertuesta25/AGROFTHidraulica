"""Optimizar los diámetros de la conducción de toda la red.

El cálculo está en `core.optimizacion`; `calcular(tipos)` lo pone la acción.
"""

from __future__ import annotations

from typing import Callable, Dict, List

from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import CURSOR_ESPERA, buscar_enum
from ..core.catalogo import Tuberia
from ..core.red import TipoTramo
from . import estilo
from ..core.i18n import tr

COLUMNAS = ("Tramo", "Tipo", "L (m)", "Q (L/s)", "Actual", "Propuesta", "v (m/s)",
            "hf antes (m)", "hf después (m)")
TIPOS = ((TipoTramo.MATRIZ, "Matriz", True), (TipoTramo.SECUNDARIA, "Secundarias", True),
         (TipoTramo.IMPULSION, "Impulsión", True),
         (TipoTramo.PORTALATERAL, "Portalaterales (terciarias)", False))


class DialogoOptimizar(QDialog):

    def __init__(self, padre, calcular: Callable, intro: str = "", moneda: str = ""):
        super().__init__(padre)
        self.setWindowTitle(tr("Optimizar los diámetros de la red"))
        self.setMinimumSize(900, 560)
        self._calcular = calcular
        self._moneda = moneda
        self.resultado = None

        v = QVBoxLayout(self)
        lbl = QLabel(
            tr("Elige los diámetros de todos los tramos a la vez, con la presión que pide la "
            "entrada de cada subunidad en cada turno calculado. ") + intro)
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        h = QHBoxLayout()
        h.addWidget(QLabel(tr("Tramos:")))
        self.casillas: Dict[TipoTramo, QCheckBox] = {}
        for tipo, texto, marcado in TIPOS:
            chk = QCheckBox(texto)
            chk.setChecked(marcado)
            if tipo == TipoTramo.PORTALATERAL:
                chk.setToolTip(
                    tr("Los portalaterales se diseñan con la tolerancia de la subunidad: "
                    "cambiarlos aquí cambia también la presión que necesita su entrada, "
                    "que se toma del cálculo. Mejor redimensionarlos con «Redimensionar "
                    "terciaria» y dejar aquí la conducción."))
            self.casillas[tipo] = chk
            h.addWidget(chk)
        h.addStretch(1)
        self.btn_calcular = QPushButton(tr("Optimizar"))
        h.addWidget(self.btn_calcular)
        v.addLayout(h)
        self.lbl_resumen = QLabel()
        self.lbl_resumen.setWordWrap(True)
        v.addWidget(self.lbl_resumen)
        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(list(COLUMNAS))
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.setEditTriggers(buscar_enum(QAbstractItemView, "NoEditTriggers"))
        v.addWidget(self.tabla, 1)
        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel"))
        self.btn_ok = caja.button(buscar_enum(QDialogButtonBox, "Ok"))
        self.btn_ok.setText(tr("Aplicar a la red"))
        self.btn_ok.setEnabled(False)
        caja.accepted.connect(self.accept)
        caja.rejected.connect(self.reject)
        v.addWidget(caja)
        self.btn_calcular.clicked.connect(lambda: self.calcular())

    def tipos(self) -> List[TipoTramo]:
        return [t for t, chk in self.casillas.items() if chk.isChecked()]

    def calcular(self):
        QApplication.setOverrideCursor(CURSOR_ESPERA)
        try:
            self.resultado = self._calcular(self.tipos())
        finally:
            QApplication.restoreOverrideCursor()
        self._mostrar()
        return self.resultado

    def _mostrar(self):
        res = self.resultado
        if res is None:
            return
        from ..core import optimizacion as opt_mod

        texto = opt_mod.tabla_html(res, self._moneda).split("<table")[0]
        texto += "<p>" + " ".join(res.mensajes) + "</p>"
        self.lbl_resumen.setText(texto)
        self.lbl_resumen.setStyleSheet(estilo.css("ok" if res.cumple else "aviso"))
        self.tabla.setRowCount(len(res.cambios))
        for i, c in enumerate(res.cambios):
            valores = (c.tramo, c.tipo, f"{c.longitud:.0f}", f"{c.caudal_ls:.2f}",
                       c.actual.etiqueta() if c.actual else "", c.nueva.etiqueta(),
                       f"{c.velocidad:.2f}", f"{c.hf_actual:.2f}", f"{c.hf_nueva:.2f}")
            for col, t in enumerate(valores):
                self.tabla.setItem(i, col, QTableWidgetItem(t))
        self.tabla.resizeColumnsToContents()
        self.btn_ok.setEnabled(bool(res.cambios) and res.cumple)

    def cambios(self) -> Dict[str, Tuberia]:
        res = self.resultado
        return {c.tramo: c.nueva for c in res.cambios} if res is not None else {}
