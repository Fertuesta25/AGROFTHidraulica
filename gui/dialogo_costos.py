"""Precio por metro de cada tubería del catálogo.

El catálogo de norma llega sin precios. Sin ellos el metrado sale sin costo y
el diámetro económico no se puede calcular: aquí se cargan, a mano o pegando
dos columnas (diámetro y precio) de la lista del proveedor.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Dict, List

from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import buscar_enum, qt
from ..core import precios_referencia as referencia
from ..core.catalogo import CatalogoTuberias
from . import estilo
from ..core.i18n import tr

COLUMNAS = ("Material", "Clase", "Nominal", "DI (mm)", "Costo por metro")
COL_COSTO = 4


def _normal(texto) -> str:
    """«2"», «2 pulg», «063 mm» y «63mm» se comparan por sus números."""
    numeros = re.findall(r"\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?", str(texto or ""))
    return " ".join(n.replace(" ", "").replace(",", ".").lstrip("0") or "0" for n in numeros)


def leer_precios(texto: str) -> List[tuple]:
    """[(nominal, precio)] de dos columnas pegadas. La última cifra es el precio."""
    salida = []
    for linea in (texto or "").splitlines():
        trozos = [t.strip() for t in re.split(r"[\t;]+", linea.strip()) if t.strip()]
        if len(trozos) < 2:
            continue
        try:
            precio = float(trozos[-1].replace(",", "."))
        except ValueError:
            continue
        salida.append((trozos[0], precio))
    return salida


class DialogoCostos(QDialog):
    def __init__(self, padre, catalogo: CatalogoTuberias):
        super().__init__(padre)
        self.setWindowTitle(tr("Costos de tubería"))
        self.setMinimumSize(560, 460)
        self.catalogo = catalogo
        #: índice en catalogo.tuberias -> costo nuevo
        self.cambiados: Dict[int, float] = {}
        self._filas: List[int] = []

        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Precio por metro instalado (tubería, accesorios y mano de obra) en la "
            "moneda del proyecto. Lo usan el metrado y el análisis de costos y "
            "energía. Puede pegar dos columnas de la lista del proveedor, diámetro "
            "y precio, sobre el material y la clase que se ven.")
        )
        intro.setWordWrap(True)
        v.addWidget(intro)

        fila = QHBoxLayout()
        self.cmb_material = QComboBox()
        self.cmb_clase = QComboBox()
        fila.addWidget(QLabel(tr("Material:")))
        fila.addWidget(self.cmb_material, 1)
        fila.addWidget(QLabel(tr("Clase:")))
        fila.addWidget(self.cmb_clase, 1)
        v.addLayout(fila)

        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(list(COLUMNAS))
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.tabla.itemChanged.connect(self._al_editar)
        v.addWidget(self.tabla, 1)

        fila = QHBoxLayout()
        b = QPushButton(tr("Pegar precios"))
        b.setToolTip(tr("Dos columnas: diámetro nominal y precio por metro."))
        b.clicked.connect(lambda: self.pegar())
        fila.addWidget(b)
        b = QPushButton(tr("Precios referenciales (Perú)"))
        b.setToolTip(
            tr("Llena el PVC con precios de lista al público en soles por metro: "
            "los publicados de 63 a 110 mm y el resto estimado por peso. "
            "Tubería sola, sin instalación. Se pueden corregir después.")
        )
        b.clicked.connect(lambda: self.poner_referenciales(self.spn_factor.value()))
        fila.addWidget(b)
        self.spn_factor = QDoubleSpinBox()
        self.spn_factor.setRange(0.10, 10.0)
        self.spn_factor.setDecimals(2)
        self.spn_factor.setSingleStep(0.05)
        self.spn_factor.setValue(1.0)
        self.spn_factor.setPrefix("× ")
        self.spn_factor.setToolTip(
            tr("Factor sobre el precio de lista de la tubería. 1.00 es la tubería sola; "
            "por encima, para acercarse al precio instalado (accesorios, zanja y mano "
            "de obra); por debajo, el descuento del proveedor."))
        fila.addWidget(self.spn_factor)
        b = QPushButton(tr("Poner a cero los visibles"))
        b.clicked.connect(self._a_cero)
        fila.addWidget(b)
        fila.addStretch()
        v.addLayout(fila)

        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet(estilo.css("secundario"))
        v.addWidget(self.lbl_info)

        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel")
        )
        caja.accepted.connect(self.accept)
        caja.rejected.connect(self.reject)
        v.addWidget(caja)

        for m in catalogo.materiales():
            self.cmb_material.addItem(m)
        self.cmb_material.currentTextChanged.connect(lambda _t: self._recargar_clases())
        self.cmb_clase.currentIndexChanged.connect(lambda _i: self._llenar())
        self._recargar_clases()

    # ------------------------------------------------------------------

    def _costo(self, i: int) -> float:
        return self.cambiados.get(i, self.catalogo.tuberias[i].costo)

    def _recargar_clases(self):
        material = self.cmb_material.currentText()
        clases = []
        for t in self.catalogo.tuberias:
            if t.material == material and t.clase not in clases:
                clases.append(t.clase)
        self.cmb_clase.blockSignals(True)
        self.cmb_clase.clear()
        self.cmb_clase.addItem("Todas", None)
        for c in sorted(clases, key=lambda c: (len(c), c)):
            self.cmb_clase.addItem(c, c)
        self.cmb_clase.blockSignals(False)
        self._llenar()

    def _llenar(self):
        material = self.cmb_material.currentText()
        clase = self.cmb_clase.currentData()
        self._filas = [
            i for i, t in sorted(enumerate(self.catalogo.tuberias), key=lambda p: p[1].di_mm)
            if t.material == material and (clase is None or t.clase == clase)
        ]
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(len(self._filas))
        solo_lectura = qt("ItemIsSelectable") | qt("ItemIsEnabled")
        for r, i in enumerate(self._filas):
            t = self.catalogo.tuberias[i]
            for c, texto in enumerate((t.material, t.clase, t.nominal, f"{t.di_mm:g}")):
                item = QTableWidgetItem(texto)
                item.setFlags(solo_lectura)
                self.tabla.setItem(r, c, item)
            self.tabla.setItem(r, COL_COSTO, QTableWidgetItem(f"{self._costo(i):g}"))
        self.tabla.blockSignals(False)
        self.tabla.resizeColumnsToContents()
        self._informar()

    def _al_editar(self, item):
        if item.column() != COL_COSTO or item.row() >= len(self._filas):
            return
        i = self._filas[item.row()]
        try:
            costo = max(0.0, float(item.text().replace(",", ".")))
        except ValueError:
            self.tabla.blockSignals(True)
            item.setText(f"{self._costo(i):g}")
            self.tabla.blockSignals(False)
            return
        self._poner(i, costo)
        self._informar()

    def _poner(self, i: int, costo: float):
        if abs(costo - self.catalogo.tuberias[i].costo) < 1e-12:
            self.cambiados.pop(i, None)
        else:
            self.cambiados[i] = costo

    def _a_cero(self):
        for i in self._filas:
            self._poner(i, 0.0)
        self._llenar()

    def pegar(self, texto=None) -> int:
        """Aplica los precios pegados a las filas visibles. Cuántas cambió."""
        if texto is None:
            texto = QApplication.clipboard().text()
        precios = leer_precios(texto)
        por_nominal = {}
        for i in self._filas:
            por_nominal.setdefault(_normal(self.catalogo.tuberias[i].nominal), []).append(i)
        puestos, sin_casar = 0, []
        for nominal, precio in precios:
            filas = por_nominal.get(_normal(nominal))
            if not filas:
                sin_casar.append(nominal)
                continue
            for i in filas:
                self._poner(i, precio)
                puestos += 1
        self._llenar()
        texto = f"{puestos} precio(s) pegados."
        if sin_casar:
            texto += tr(" Sin diámetro que case: {join_sin_casar_6}.").format(join_sin_casar_6=', '.join(sin_casar[:6]))
        self.lbl_info.setText(texto)
        return puestos

    def poner_referenciales(self, factor: float = 1.0) -> int:
        """Pone el precio referencial a todo el PVC del catálogo. Cuántos puso."""
        nuevos = referencia.precios(self.catalogo, factor)
        cotizados = 0
        for i, costo in nuevos.items():
            self._poner(i, costo)
            cotizados += referencia.es_cotizado(self.catalogo.tuberias[i])
        k = self.cmb_material.findText("PVC")
        if k >= 0 and self.cmb_material.currentIndex() != k:
            self.cmb_material.setCurrentIndex(k)
        else:
            self._llenar()
        if nuevos:
            texto = referencia.nota(len(nuevos), cotizados)
            if abs(factor - 1.0) > 1e-9:
                texto += tr(" Multiplicados por {factor:g}.").format(factor=factor)
            self.lbl_info.setText(texto)
        else:
            self.lbl_info.setText(tr("El catálogo no tiene tubería de PVC a la que poner precio."))
        return len(nuevos)

    def _informar(self):
        con = sum(1 for i in range(len(self.catalogo.tuberias)) if self._costo(i) > 0)
        self.lbl_info.setText(
            tr("{con} de {len_self_catalogo} diámetros del catálogo tienen precio; {len_self_cambiados} cambiado(s) en esta ventana.").format(con=con, len_self_catalogo=len(self.catalogo.tuberias), len_self_cambiados=len(self.cambiados))
        )

    def catalogo_nuevo(self) -> CatalogoTuberias:
        return CatalogoTuberias(
            nombre=self.catalogo.nombre,
            tuberias=[
                replace(t, costo=self.cambiados[i]) if i in self.cambiados else t
                for i, t in enumerate(self.catalogo.tuberias)
            ],
        )
