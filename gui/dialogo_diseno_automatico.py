"""Diseño automático: qué subunidades, desde qué fuente y con qué matriz.

Los laterales y portalaterales salen con el emisor, los marcos y el material
del panel Diseño, como en «Diseñar subunidades…»; aquí se eligen las
subunidades (las que ya tienen laterales vienen sin marcar), la fuente, el
material de la matriz y el caudal disponible, que decide los turnos.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..compat import buscar_enum
from . import estilo
from ..core.i18n import tr

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")
_MARCADO = buscar_enum(Qt, "Checked")
_SIN_MARCAR = buscar_enum(Qt, "Unchecked")
_ROL = buscar_enum(Qt, "UserRole") or 256


@dataclass
class FilaSubunidad:
    fid: int
    nombre: str
    emisores: int = 0              # ya dibujados dentro
    turno: int = 0                 # el del campo «turno» de la capa (0 = sin turno)


@dataclass
class OpcionesAutomatico:
    subunidades: List[int]
    fuente: str
    material: str
    pn_bar: Optional[float]
    caudal_max_ls: float
    bombeado: bool
    turnos_de_la_capa: bool = False
    max_franjas: int = 8
    max_subunidades: int = 8


class DialogoDisenoAutomatico(QDialog):

    def __init__(self, padre, filas: Sequence[FilaSubunidad], fuentes: Sequence[Tuple[str, str]],
                 materiales: Sequence[Tuple[str, Optional[float], str]], resumen: str,
                 seleccionadas: Sequence[int] = (), bombeado: bool = True):
        super().__init__(padre)
        self.setWindowTitle(tr("Diseño automático"))
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Diseña de una vez las subunidades marcadas: en cada una, los "
            "portalaterales y laterales (la mejor opción de «Diseñar subunidades», "
            "con el hidrante del lado de la fuente), y la <b>matriz</b> que los une a "
            "la fuente por los linderos, con sus diámetros. Un solo Ctrl+Z lo deshace."))
        intro.setWordWrap(True)
        v.addWidget(intro)
        res = QLabel(resumen)
        res.setWordWrap(True)
        res.setStyleSheet(estilo.css("secundario"))
        v.addWidget(res)

        g = QGroupBox(tr("Subunidades"))
        vg = QVBoxLayout(g)
        self.lista = QListWidget()
        self.lista.setMinimumHeight(140)
        marcable = buscar_enum(Qt, "ItemIsUserCheckable")
        marcadas = set(int(x) for x in seleccionadas)
        for f in filas:
            texto = (f.nombre + (f"  · T{f.turno}" if f.turno else "")
                     + (f"  (ya tiene {f.emisores} emisores)" if f.emisores else ""))
            item = QListWidgetItem(texto)
            item.setData(_ROL, int(f.fid))
            if marcable is not None:
                item.setFlags(item.flags() | marcable)
            marcar = (int(f.fid) in marcadas) if marcadas else not f.emisores
            item.setCheckState(_MARCADO if marcar else _SIN_MARCAR)
            self.lista.addItem(item)
        vg.addWidget(self.lista)
        fila = QHBoxLayout()
        for texto, accion in (("Todas", lambda: self._marcar(lambda _i: True)),
                              ("Ninguna", lambda: self._marcar(lambda _i: False)),
                              ("Sin laterales", lambda: self._marcar(
                                  lambda i: "(ya tiene" not in self.lista.item(i).text())),
                              ("Las seleccionadas en el mapa", lambda: self._marcar(
                                  lambda i: self.lista.item(i).data(_ROL) in marcadas))):
            b = QPushButton(texto)
            b.clicked.connect(accion)
            fila.addWidget(b)
        fila.addStretch(1)
        vg.addLayout(fila)
        nota = QLabel(tr("Las que ya tienen laterales vienen sin marcar: diseñarlas otra vez "
                      "dibujaría encima."))
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        vg.addWidget(nota)
        v.addWidget(g)

        g2 = QGroupBox(tr("Matriz"))
        f2 = QFormLayout(g2)
        self.cmb_fuente = QComboBox()
        for nid, texto in fuentes:
            self.cmb_fuente.addItem(texto, nid)
        f2.addRow(tr("Fuente:"), self.cmb_fuente)
        self.cmb_material = QComboBox()
        for material, pn, texto in materiales:
            self.cmb_material.addItem(texto, (material, pn))
        f2.addRow(tr("Tubería:"), self.cmb_material)
        self.spn_caudal = QDoubleSpinBox()
        self.spn_caudal.setRange(0.0, 100000.0)
        self.spn_caudal.setDecimals(2)
        self.spn_caudal.setSuffix(" L/s")
        self.spn_caudal.setSpecialValueText(tr("sin límite (un turno)"))
        self.spn_caudal.setToolTip(
            tr("El caudal que da la fuente o la bomba. Las subunidades se reparten en "
            "turnos sin pasarse de él, y cada tramo de la matriz se diseña con el "
            "mayor caudal que lleva en algún turno."))
        f2.addRow(tr("Caudal disponible:"), self.spn_caudal)
        con_turno = sum(1 for f in filas if f.turno)
        self.chk_turnos = QCheckBox(
            tr("Usar los turnos del campo «turno» de las subunidades ({con_turno} lo tienen)").format(con_turno=con_turno))
        self.chk_turnos.setToolTip(
            tr("Si editó los turnos a mano en QGIS, la matriz se dimensiona con ellos: cada "
            "hidrante riega en el turno de su subunidad. Las que no tengan turno se "
            "reparten aparte con el caudal disponible."))
        self.chk_turnos.setEnabled(con_turno > 0)
        self.chk_turnos.setChecked(con_turno > 0)
        f2.addRow(self.chk_turnos)
        self.chk_bombeo = QCheckBox(tr("Con bombeo: diámetro económico (tubería + energía)"))
        self.chk_bombeo.setChecked(bombeado)
        self.chk_bombeo.setToolTip(
            tr("Con bombeo y precios en el catálogo, cada tramo lleva el diámetro de menor "
            "costo anual: la tubería anualizada más la energía de su pérdida de carga "
            "en cada turno. Sin bombeo o sin precios, el menor que no pasa la "
            "velocidad máxima."))
        f2.addRow(self.chk_bombeo)
        v.addWidget(g2)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        v.addWidget(botones)

    def _marcar(self, criterio):
        for i in range(self.lista.count()):
            self.lista.item(i).setCheckState(_MARCADO if criterio(i) else _SIN_MARCAR)

    def marcadas(self) -> List[int]:
        return [self.lista.item(i).data(_ROL) for i in range(self.lista.count())
                if self.lista.item(i).checkState() == _MARCADO]

    def opciones(self) -> OpcionesAutomatico:
        material, pn = self.cmb_material.currentData() or ("PVC", None)
        return OpcionesAutomatico(
            subunidades=self.marcadas(), fuente=self.cmb_fuente.currentData() or "",
            material=material, pn_bar=pn, caudal_max_ls=self.spn_caudal.value(),
            bombeado=self.chk_bombeo.isChecked(),
            turnos_de_la_capa=self.chk_turnos.isChecked() and self.chk_turnos.isEnabled())
