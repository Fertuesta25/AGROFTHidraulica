"""Copiar fundos de otra capa (catastro, plano general).

La copia la hace `gis.sectores.copiar_de`, la misma que trae subunidades; aquí
solo se elige desde qué campos.
"""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)

from . import estilo
from .dialogo_sectores import SIN_CAMPO, _botones, _campos
from ..core.i18n import tr


class DialogoCopiarLotes(QDialog):

    def __init__(self, padre, capas, hay_lotes: int = 0):
        super().__init__(padre)
        self.setWindowTitle(tr("Copiar fundos de otra capa"))
        self.setMinimumWidth(500)
        self._capas = [c for c in capas if c is not None]
        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Trae los fundos de otra capa: el catastro, el plano general, un "
            "shapefile del topógrafo. Se pasan al sistema de coordenadas del proyecto. "
            "Luego cada uno se parte en subunidades con «Dividir el fundo en subunidades»."))
        intro.setWordWrap(True)
        v.addWidget(intro)

        f = QFormLayout()
        self.cmb_capa = QComboBox()
        for c in self._capas:
            self.cmb_capa.addItem(c.name())
        f.addRow(tr("Capa de origen:"), self.cmb_capa)
        self.chk_seleccion = QCheckBox(tr("Solo los seleccionados"))
        f.addRow(self.chk_seleccion)
        self.cmb_nombre = QComboBox()
        self.cmb_nombre.setToolTip(tr("Sin campo, se numeran solos: L01, L02…"))
        f.addRow(tr("Nombre desde:"), self.cmb_nombre)
        self.cmb_cultivo = QComboBox()
        f.addRow(tr("Cultivo desde:"), self.cmb_cultivo)
        self.chk_partes = QCheckBox(tr("Uno por cada parte de un polígono múltiple"))
        self.chk_partes.setChecked(True)
        f.addRow(self.chk_partes)
        self.chk_reemplazar = QCheckBox(tr("Quitar los {hay_lotes} fundos que hay").format(hay_lotes=hay_lotes))
        self.chk_reemplazar.setHidden(hay_lotes <= 0)
        f.addRow(self.chk_reemplazar)
        v.addLayout(f)
        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet(estilo.css("secundario"))
        v.addWidget(self.lbl_info)
        v.addWidget(_botones(self, tr("Copiar")))

        self.cmb_capa.currentIndexChanged.connect(lambda _i: self._al_cambiar_capa())
        self.chk_seleccion.toggled.connect(lambda _b: self._informar())
        self._al_cambiar_capa()

    def capa(self):
        i = self.cmb_capa.currentIndex()
        return self._capas[i] if 0 <= i < len(self._capas) else None

    def _al_cambiar_capa(self):
        capa = self.capa()
        campos = _campos(capa) if capa is not None else []
        for combo, pistas in ((self.cmb_nombre, ("nombre", "name", "lote", "predio", "parcela")),
                              (self.cmb_cultivo, ("cultivo", "crop", "especie"))):
            combo.clear()
            combo.addItem(SIN_CAMPO, "")
            for c in campos:
                combo.addItem(c, c)
            i = next((k + 1 for p in pistas for k, c in enumerate(campos)
                      if c.lower().startswith(p)), 0)
            combo.setCurrentIndex(i)
        self._informar()

    def _informar(self):
        capa = self.capa()
        if capa is None:
            self.lbl_info.setText(tr("No hay capas de polígonos en el proyecto."))
            return
        try:
            total, elegidos = capa.featureCount(), capa.selectedFeatureCount()
        except Exception:  # noqa: BLE001
            total, elegidos = 0, 0
        self.chk_seleccion.setEnabled(elegidos > 0)
        if elegidos == 0:
            self.chk_seleccion.setChecked(False)
        cuantos = elegidos if self.chk_seleccion.isChecked() else total
        self.lbl_info.setText(tr("Se copiarán {cuantos} polígono(s) de «{capa_name}».").format(cuantos=cuantos, capa_name=capa.name()))

    def opciones(self) -> dict:
        return {
            "capa": self.capa(),
            "solo_seleccion": self.chk_seleccion.isChecked(),
            "campo_nombre": self.cmb_nombre.currentData() or "",
            "campo_cultivo": self.cmb_cultivo.currentData() or "",
            "separar_partes": self.chk_partes.isChecked(),
            "reemplazar": self.chk_reemplazar.isChecked() and not self.chk_reemplazar.isHidden(),
        }
