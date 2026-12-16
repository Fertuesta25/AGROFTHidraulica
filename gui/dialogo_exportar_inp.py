"""Lo que se pregunta antes de exportar el .INP: qué parte de la red y qué turno."""

from __future__ import annotations

from typing import Sequence, Tuple

from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QRadioButton,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core import inp_niveles as niv
from . import estilo
from ..core.i18n import tr

#: en el desplegable de turnos: todos en un archivo, como período extendido
TODOS = -1

AYUDA = {
    niv.COMPLETA: "Todos los nodos y tramos, con cada emisor. Es lo que calcula el plugin.",
    niv.PORTALATERALES: "Matriz, válvulas y portalaterales (terciarias). Cada lateral se "
                        "quita y su caudal queda como consumo en el nodo donde arranca.",
    niv.MATRIZ: "Matriz y válvulas. Cada subunidad se quita y su caudal queda como consumo "
                "en la salida de su válvula, que conserva su consigna.",
}


class DialogoExportarInp(QDialog):
    def __init__(self, padre=None, nivel: str = niv.COMPLETA,
                 turnos: Sequence[Tuple[int, str]] = (), turno: int = 0,
                 hay_calculo: bool = False, calculado: bool = True,
                 nodos: int = 0):
        super().__init__(padre)
        self.setWindowTitle(tr("Exportar .INP de EPANET"))
        self.setMinimumWidth(480)
        v = QVBoxLayout(self)
        intro = QLabel(tr("Elija qué parte de la red va al archivo")
                       + (tr(" (la red completa tiene {nodos} nodos).").format(nodos=nodos) if nodos else "."))
        intro.setWordWrap(True)
        v.addWidget(intro)

        self.grupo = QButtonGroup(self)
        self.radios = {}
        for clave, texto in niv.NIVELES:
            rb = QRadioButton(texto)
            rb.setToolTip(AYUDA[clave])
            self.grupo.addButton(rb)
            self.radios[clave] = rb
            v.addWidget(rb)
        self.radios.get(niv.nivel_valido(nivel), self.radios[niv.COMPLETA]).setChecked(True)
        self.lbl_ayuda = QLabel()
        self.lbl_ayuda.setWordWrap(True)
        self.lbl_ayuda.setStyleSheet(estilo.css("tenue"))
        v.addWidget(self.lbl_ayuda)

        f = QFormLayout()
        self.cmb_turno = QComboBox()
        self.cmb_turno.addItem("Todas las subunidades a la vez", 0)
        if turnos:
            self.cmb_turno.addItem("Todos los turnos en un archivo (período extendido)", TODOS)
        for numero, texto in turnos:
            self.cmb_turno.addItem(texto, int(numero))
        i = self.cmb_turno.findData(int(turno or 0))
        self.cmb_turno.setCurrentIndex(max(0, i))
        self.cmb_turno.setEnabled(bool(turnos))
        self.cmb_turno.setToolTip(
            tr("Con un turno, el archivo lleva solo las subunidades que riegan en él, como lo "
            "calcula el plugin. Con «Todos los turnos», una simulación de período extendido "
            "con la jornada de la programación: cada turno riega a su hora y en EPANET se "
            "elige la hora para ver cada uno.") if turnos else tr("No hay turnos repartidos."))
        f.addRow(tr("Subunidades abiertas:"), self.cmb_turno)
        self.chk_calculado = QCheckBox(tr("Consumos con el caudal calculado de los emisores"))
        self.chk_calculado.setChecked(calculado and hay_calculo)
        self.chk_calculado.setEnabled(hay_calculo)
        self.chk_calculado.setToolTip(
            tr("Al concentrar laterales o subunidades, suma lo que entrega cada emisor con su "
            "presión. Sin marcar (o sin calcular la red), suma el caudal nominal.")
            if hay_calculo else tr("La red no está calculada: se suma el caudal nominal."))
        f.addRow(self.chk_calculado)
        v.addLayout(f)

        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel"))
        caja.accepted.connect(self.accept)
        caja.rejected.connect(self.reject)
        v.addWidget(caja)
        for rb in self.radios.values():
            rb.toggled.connect(self._actualizar)
        self._actualizar()

    def nivel(self) -> str:
        for clave, rb in self.radios.items():
            if rb.isChecked():
                return clave
        return niv.COMPLETA

    def _actualizar(self, *_):
        nivel = self.nivel()
        self.lbl_ayuda.setText(AYUDA[nivel])
        self.chk_calculado.setVisible(nivel != niv.COMPLETA)

    def opciones(self) -> dict:
        return {
            "nivel": self.nivel(),
            "turno": int(self.cmb_turno.currentData() or 0),
            "calculado": self.chk_calculado.isChecked() and self.chk_calculado.isEnabled(),
        }


def nombre_sugerido(base: str, nivel: str, turno: int) -> str:
    sufijo = {niv.PORTALATERALES: "_portalaterales", niv.MATRIZ: "_matriz"}.get(nivel, "")
    if turno == TODOS:
        return f"{base}{sufijo}_turnos.inp"
    return f"{base}{sufijo}{f'_T{turno}' if turno else ''}.inp"
