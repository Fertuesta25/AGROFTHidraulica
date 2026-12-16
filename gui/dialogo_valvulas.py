"""Elegir qué válvula va a la entrada de cada subunidad, con su consigna.

Una fila por subunidad, con la presión que le llega y la que necesita. Las que
propuso «Reguladoras» salen marcadas como reductoras (PRV) con su consigna; el
resto, sin marcar. El tipo y la consigna se cambian en la misma fila.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core.red import TipoValvula
from ..core.reguladoras import MARGEN_M, _consigna
from . import estilo
from ..core.i18n import tr


def consigna_con_margen(p: float, autocompensante: bool = False) -> float:
    """La de «Reguladoras»: sin margen extra si el emisor compensa (ya lo lleva)."""
    return _consigna(p, 0.0 if autocompensante else MARGEN_M)

#: Las que tienen sentido a la entrada de una subunidad, con su consigna.
TIPOS = (TipoValvula.PRV, TipoValvula.PSV, TipoValvula.PBV, TipoValvula.FCV)

AYUDA_TIPOS = {
    TipoValvula.PRV: "Reductora: no deja pasar más presión que la consigna aguas abajo. "
                     "La de siempre en un hidrante con presión de más.",
    TipoValvula.PSV: "Sostenedora: no deja bajar la presión aguas arriba de la consigna. "
                     "Protege a las subunidades de más arriba cuando esta tira mucho.",
    TipoValvula.PBV: "Rompedora: se come siempre la consigna, en metros.",
    TipoValvula.FCV: "Limitadora de caudal: no deja pasar más de la consigna, en L/s.",
}


@dataclass
class FilaValvula:
    subunidad: str
    hidrante: str
    sector: str
    p_entrada: Optional[float]
    p_necesaria: Optional[float]
    caudal_ls: float = 0.0
    propuesta: Optional[float] = None    # consigna de «Reguladoras», si la propuso
    autocompensante: bool = False        # la necesaria ya lleva el margen del proyecto


def _item(texto) -> QTableWidgetItem:
    item = QTableWidgetItem("" if texto is None else str(texto))
    editable = buscar_enum(type(item.flags()), "ItemIsEditable")
    try:
        if editable is not None:
            item.setFlags(item.flags() & ~editable)
    except TypeError:
        pass
    return item


class DialogoValvulas(QDialog):
    COLUMNAS = ("", "Subunidad", "Hidrante", "P llega (m)", "Necesita (m)", "Tipo", "Consigna")

    def __init__(self, padre, filas: List[FilaValvula]):
        super().__init__(padre)
        self.setWindowTitle(tr("Ubicar válvulas en las subunidades"))
        self.setMinimumWidth(720)
        self.filas = list(filas)
        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Cada válvula va a la entrada de su subunidad, en el primer medio metro de "
            "su portalateral: con un hidrante que sirve a dos subunidades, una delante "
            "de cada una. Las marcadas son las que propuso «Reguladoras»; cambie el tipo "
            "o la consigna en la fila. Al aceptar se vuelve a calcular con EPANET."))
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.tabla = QTableWidget(len(self.filas), len(self.COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(list(self.COLUMNAS))
        self.casillas, self.tipos, self.consignas = [], [], []
        for i, f in enumerate(self.filas):
            chk = QCheckBox()
            chk.setChecked(f.propuesta is not None)
            self.tabla.setCellWidget(i, 0, chk)
            self.casillas.append(chk)
            self.tabla.setItem(i, 1, _item(f.subunidad))
            self.tabla.setItem(i, 2, _item(f.hidrante))
            self.tabla.setItem(i, 3, _item("" if f.p_entrada is None else f"{f.p_entrada:.1f}"))
            self.tabla.setItem(i, 4, _item("" if f.p_necesaria is None
                                           else f"{f.p_necesaria:.1f}"))
            cmb = QComboBox()
            for t in TIPOS:
                cmb.addItem(t.etiqueta, t)
                cmb.setItemData(cmb.count() - 1, AYUDA_TIPOS[t],
                                buscar_enum(type(cmb), "ToolTipRole") or 3)
            spn = QDoubleSpinBox()
            spn.setDecimals(1)
            spn.setRange(0.0, 200.0)
            cmb.currentIndexChanged.connect(lambda _i, k=i: self._al_cambiar_tipo(k))
            self.tabla.setCellWidget(i, 5, cmb)
            self.tabla.setCellWidget(i, 6, spn)
            self.tipos.append(cmb)
            self.consignas.append(spn)
            self._al_cambiar_tipo(i)
        try:
            self.tabla.resizeColumnsToContents()
            self.tabla.horizontalHeader().setStretchLastSection(True)
        except (AttributeError, RuntimeError):
            pass
        v.addWidget(self.tabla, 1)
        nota = QLabel(
            tr("La consigna va en m.c.a. en la reductora y en la sostenedora (presión aguas "
            "abajo y aguas arriba), en metros en la rompedora y en L/s en la limitadora "
            "de caudal. Ctrl+Z deshace la colocación."))
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        v.addWidget(nota)
        botones = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel"))
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        v.addWidget(botones)

    def _al_cambiar_tipo(self, i: int) -> None:
        """Una consigna con sentido para el tipo: la de la propuesta, la que necesita
        la subunidad o su caudal."""
        f, tipo, spn = self.filas[i], self.tipos[i].currentData(), self.consignas[i]
        if tipo == TipoValvula.PRV:
            # la de «Reguladoras», o lo que necesita más el mismo margen que usa ella:
            # con la consigna justa, el emisor crítico queda en su mínimo sin holgura
            valor = f.propuesta if f.propuesta is not None else (
                consigna_con_margen(f.p_necesaria, f.autocompensante) if f.p_necesaria else 0.0)
            spn.setSuffix(" m.c.a.")
        elif tipo == TipoValvula.PSV:
            valor = consigna_con_margen(f.p_necesaria, f.autocompensante) if f.p_necesaria else 0.0
            spn.setSuffix(" m.c.a.")
        elif tipo == TipoValvula.PBV:
            sobra = (f.p_entrada or 0.0) - (f.p_necesaria or 0.0)
            valor = max(0.0, sobra)
            spn.setSuffix(" m")
        else:
            valor = f.caudal_ls
            spn.setSuffix(" L/s")
        spn.setValue(round(valor, 1))

    def elegidas(self):
        """[(fila, tipo, consigna)] de las marcadas."""
        return [(f, self.tipos[i].currentData(), self.consignas[i].value())
                for i, f in enumerate(self.filas) if self.casillas[i].isChecked()]
