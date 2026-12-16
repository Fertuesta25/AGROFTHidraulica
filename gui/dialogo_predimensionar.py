"""Qué tuberías se predimensionan por velocidad.

En goteo los laterales son manguera de 16 o 17 mm, elegida antes de dibujar:
predimensionarlos por velocidad daría el diámetro más pequeño del catálogo,
porque llevan el caudal de unos pocos goteros, y además son miles de tramos.
Lo que sí se dimensiona es la conducción y los portalaterales. En aspersión el
lateral es una tubería de verdad, con caudales de metros cúbicos por hora, y
ahí sí conviene dimensionarlo.
"""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
)

from ..compat import buscar_enum
from . import estilo
from ..core.i18n import tr

#: (clave del grupo, título, explicación)
GRUPOS = (
    ("conduccion", "Tubería de conducción", "matriz, secundaria e impulsión"),
    ("portalateral", "Portalaterales", ""),
    ("lateral", "Laterales", ""),
)


class DialogoPredimensionar(QDialog):
    def __init__(self, padre, cuantos: dict, materiales: dict, marcados, sistema: str = ""):
        """`cuantos` y `materiales` van por grupo; `marcados`, los que salen marcados."""
        super().__init__(padre)
        self.setWindowTitle(tr("Predimensionar por velocidad"))
        v = QVBoxLayout(self)
        self.setMinimumWidth(460)
        intro = QLabel(
            tr("Asigna a cada tramo el menor diámetro del catálogo que no pasa de la "
            "velocidad máxima del proyecto. Elija qué tuberías se dimensionan; las "
            "demás conservan la que tienen.")
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.casillas = {}
        for clave, titulo, detalle in GRUPOS:
            n = cuantos.get(clave, 0)
            texto = tr("{titulo} ({n} tramo{s_if_n_1_else})").format(titulo=titulo, n=n, s_if_n_1_else='s' if n != 1 else '')
            material = materiales.get(clave)
            if material:
                texto += f" · {material}"
            c = QCheckBox(texto)
            if detalle:
                c.setToolTip(detalle)
            c.setChecked(clave in marcados and n > 0)
            c.setEnabled(n > 0)
            v.addWidget(c)
            self.casillas[clave] = c
        nota = QLabel(
            tr("En goteo y microaspersión los laterales suelen ser manguera de 16 o "
            "17 mm elegida de antemano: déjelos sin marcar y el cálculo irá mucho "
            "más rápido. En aspersión el lateral es una tubería de mayor diámetro "
            "y sí conviene dimensionarlo.")
            + (tr(" Sistema del proyecto: {sistema}.").format(sistema=sistema) if sistema else "")
        )
        nota.setWordWrap(True)
        nota.setMinimumHeight(nota.sizeHint().height())
        nota.setStyleSheet(estilo.css("secundario"))
        v.addWidget(nota)
        botones = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel")
        )
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        v.addWidget(botones)

    def grupos(self):
        return [c for c, casilla in self.casillas.items() if casilla.isChecked()]
