"""Elegir la bomba e insertarla en la red.

La lista sale de la ADT: las bombas del catálogo que sirven, la curva del
panel (si hay una) y una bomba «a medida» por el punto de diseño, con la regla
de EPANET para una curva de un punto. De cada una se ve dónde trabajaría, para
elegir con el dato y no con el nombre.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import buscar_enum
from . import estilo
from ..core.i18n import tr


@dataclass
class OpcionBomba:
    nombre: str
    curva: object                   # core.bomba.CurvaBomba
    origen: str                     # «catálogo», «panel», «a medida»
    q_ls: float = 0.0               # caudal en el punto de funcionamiento
    h_m: float = 0.0                # altura en el punto de funcionamiento
    desvio: float = 0.0             # fracción respecto del caudal de diseño
    motor_kw: float = 0.0
    nota: str = ""
    velocidad: float = 1.0          # giro relativo: una motobomba, con el acelerador


def _item(texto) -> QTableWidgetItem:
    item = QTableWidgetItem(str(texto))
    editable = buscar_enum(type(item.flags()), "ItemIsEditable")
    try:
        if editable is not None:
            item.setFlags(item.flags() & ~editable)
    except TypeError:
        pass
    return item


def _giro(o: OpcionBomba) -> str:
    """«91 % (3290 rpm)» si hay que bajarle el acelerador; vacío a plena marcha."""
    v = getattr(o, "velocidad", 1.0) or 1.0
    if v >= 0.995:
        return ""
    rpm = getattr(o.curva, "rpm", 0.0) or 0.0
    return f"{100 * v:.0f} %" + (f" ({rpm * v:.0f} rpm)" if rpm else "")


class DialogoInsertarBomba(QDialog):
    COLUMNAS = ("Bomba", "De", "Caudal (L/s)", "Altura (m)", "Desvío", "Motor (kW)", "Giro")

    def __init__(self, padre, opciones: List[OpcionBomba], q_diseno_ls: float, adt_m: float,
                 hay_bomba: str = "", hay_cabezal: str = ""):
        super().__init__(padre)
        self.setWindowTitle(tr("Elegir e insertar la bomba"))
        self.setMinimumWidth(620)
        self.opciones = list(opciones)
        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Punto de diseño: <b>{q_diseno_ls:.2f} L/s a {adt_m:.1f} m</b> (la ADT). Caudal y altura son los del punto de funcionamiento de cada bomba con la curva de esta red; el desvío, cuánto se aparta del caudal de diseño.").format(q_diseno_ls=q_diseno_ls, adt_m=adt_m)
            + (tr(" La red ya tiene la bomba {hay_bomba}: se le cambiará la curva.").format(hay_bomba=hay_bomba)
               if hay_bomba else
               tr(" La bomba se pondrá entre la fuente y la primera tubería."))
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.tabla = QTableWidget(len(self.opciones), len(self.COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(list(self.COLUMNAS))
        filas = buscar_enum(QTableWidget, "SelectRows")
        if filas is not None:
            self.tabla.setSelectionBehavior(filas)
        una = buscar_enum(QTableWidget, "SingleSelection")
        if una is not None:
            self.tabla.setSelectionMode(una)
        for i, o in enumerate(self.opciones):
            datos = (o.nombre, o.origen, f"{o.q_ls:.2f}", f"{o.h_m:.1f}",
                     f"{100 * o.desvio:+.0f} %", f"{o.motor_kw:.1f}" if o.motor_kw else "",
                     _giro(o))
            for c, texto in enumerate(datos):
                item = _item(texto)
                if o.nota:
                    item.setToolTip(o.nota)
                self.tabla.setItem(i, c, item)
        try:
            self.tabla.resizeColumnsToContents()
            self.tabla.horizontalHeader().setStretchLastSection(True)
        except (AttributeError, RuntimeError):
            pass
        if self.opciones:
            self.tabla.selectRow(0)
        self.tabla.cellDoubleClicked.connect(lambda *_a: self.accept())
        v.addWidget(self.tabla, 1)

        self.chk_cabezal = QCheckBox(
            tr("Poner el cabezal en la red (válvula GPV con su curva de pérdida)")
            + (f": se actualiza {hay_cabezal}" if hay_cabezal else ""))
        self.chk_cabezal.setToolTip(
            tr("Filtros sucios, fertirriego, válvulas, medidor y succión, como una válvula de "
            "propósito general justo después de la bomba. Así EPANET ve lo mismo que la "
            "ADT y las presiones que da son las reales. Sin ella, EPANET no sabe que hay "
            "filtros y las presiones salen tan altas como la pérdida del cabezal."))
        self.chk_cabezal.setChecked(True)
        v.addWidget(self.chk_cabezal)
        self.chk_calcular = QCheckBox(tr("Calcular con EPANET al insertarla"))
        self.chk_calcular.setChecked(True)
        v.addWidget(self.chk_calcular)
        nota = QLabel(
            tr("La ADT lleva el margen de seguridad: con la bomba elegida para cumplirla, "
            "EPANET dará en el emisor crítico algo más que su presión de operación. "
            "Ctrl+Z deshace la inserción."))
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        v.addWidget(nota)
        botones = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel"))
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        v.addWidget(botones)

    def elegida(self) -> Optional[OpcionBomba]:
        fila = self.tabla.currentRow()
        if 0 <= fila < len(self.opciones):
            return self.opciones[fila]
        return None

    def con_cabezal(self) -> bool:
        return self.chk_cabezal.isChecked()

    def calcular(self) -> bool:
        return self.chk_calcular.isChecked()
