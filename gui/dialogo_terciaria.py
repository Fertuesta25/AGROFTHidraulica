"""Redimensionar una terciaria (portalateral) ya dibujada.

Arriba, la carga admisible y el material; en medio, un tramo por fila con su
caudal, la tubería que tiene y la que se le va a poner; abajo, cómo queda. Los
botones proponen un telescópico óptimo o un diámetro único, y cualquier fila se
puede cambiar a mano después: es la forma de ajustar el telescópico a los
largos de tubo que se compran, o de dejar un tramo como está.

El cálculo está en `core.terciaria`; aquí solo se recogen las opciones.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core import terciaria as ter_mod
from ..core.catalogo import CatalogoTuberias, Tuberia
from ..core.dimensionado import _hf_seg
from ..core.red import ParametrosProyecto
from . import estilo
from ..core.i18n import tr

COLUMNAS = ("Tramo", "L (m)", "Q (L/s)", "Δz (m)", "Tubería actual", "Tubería nueva",
            "v (m/s)", "hf (m)", "hf acum. (m)")
COL_NUEVA = 5


def _clave(t: Optional[Tuberia]):
    return None if t is None else (t.material, t.clase, t.nominal, round(t.di_mm, 3))


class DialogoTerciaria(QDialog):

    def __init__(self, padre, terciaria: "ter_mod.Terciaria", catalogo: CatalogoTuberias,
                 parametros: ParametrosProyecto, material: str = "", pn_bar=None):
        super().__init__(padre)
        self.setWindowTitle(tr("Redimensionar la terciaria"))
        self.setMinimumSize(860, 560)
        self.ter = terciaria
        self.catalogo = catalogo
        self.parametros = parametros
        self.resultado = None
        self._llenando = False

        v = QVBoxLayout(self)
        e = terciaria.emisor
        intro = QLabel(
            tr("Portalateral desde <b>{terciaria_cabecera}</b>: {len_terciaria_tram} tramo(s), {terciaria_longitud:.1f} m, {terciaria_caudal_m:.2f} L/s en cabecera, desnivel {terciaria_dz:+.2f} m").format(terciaria_cabecera=terciaria.cabecera, len_terciaria_tram=len(terciaria.tramos), terciaria_longitud=terciaria.longitud, terciaria_caudal_m=terciaria.caudal_m3s * 1000, terciaria_dz=terciaria.dz)
            + (f", {terciaria.n_emisores} emisores ({e.nombre})." if e else ".")
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        for aviso in terciaria.avisos:
            lbl = QLabel(aviso)
            lbl.setWordWrap(True)
            lbl.setStyleSheet(estilo.css("aviso"))
            v.addWidget(lbl)

        g = QGroupBox(tr("Criterio"))
        f = QFormLayout(g)
        self.spn_adm = QDoubleSpinBox()
        self.spn_adm.setRange(0.01, 200.0)
        self.spn_adm.setDecimals(2)
        self.spn_adm.setSuffix(" m")
        self.spn_adm.setValue(max(0.01, ter_mod.carga_admisible(terciaria, parametros) or 1.0))
        reparto = getattr(parametros, "reparto_lateral", 0.55) or 0.55
        self.spn_adm.setToolTip(
            tr("Por defecto, el {x1_reparto:.0%} de la variación de presión admisible de la subunidad: la parte del portalateral. Incluye el desnivel.").format(x1_reparto=1 - reparto)
        )
        f.addRow(tr("Carga admisible (hf + Δz):"), self.spn_adm)
        h = QHBoxLayout()
        self.cmb_material = QComboBox()
        for m in catalogo.materiales():
            self.cmb_material.addItem(m)
        actual = next((t for t in terciaria.actuales if t is not None), None)
        material = material or (actual.material if actual else "")
        if material:
            self.cmb_material.setCurrentText(material)
        self.cmb_pn = QComboBox()
        h.addWidget(self.cmb_material, 1)
        h.addWidget(QLabel("PN"))
        h.addWidget(self.cmb_pn)
        f.addRow(tr("Material:"), h)
        self._llenar_pn(pn_bar if pn_bar is not None else (actual.pn_bar if actual else None))
        self.spn_max = QSpinBox()
        self.spn_max.setRange(1, 6)
        self.spn_max.setValue(3)
        f.addRow(tr("Diámetros distintos, como mucho:"), self.spn_max)
        fila = QHBoxLayout()
        self.btn_telescopico = QPushButton(tr("Telescópico óptimo"))
        self.btn_telescopico.setToolTip(
            tr("El de menor costo (o menos material, sin precios) que cumple la carga y "
            "la velocidad, con diámetros que no crecen aguas abajo."))
        self.btn_unico = QPushButton(tr("Diámetro único"))
        self.btn_unico.setToolTip(tr("El menor diámetro que, en todo el portalateral, cumple."))
        self.btn_actual = QPushButton(tr("Volver a lo que tiene"))
        for b in (self.btn_telescopico, self.btn_unico, self.btn_actual):
            fila.addWidget(b)
        fila.addStretch(1)
        f.addRow(fila)
        v.addWidget(g)

        self.tabla = QTableWidget(len(terciaria.segmentos), len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(list(COLUMNAS))
        self.tabla.verticalHeader().setVisible(False)
        v.addWidget(self.tabla, 1)
        self.lbl_resumen = QLabel()
        self.lbl_resumen.setWordWrap(True)
        v.addWidget(self.lbl_resumen)

        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel"))
        self.btn_ok = caja.button(buscar_enum(QDialogButtonBox, "Ok"))
        self.btn_ok.setText(tr("Aplicar a la red"))
        caja.accepted.connect(self.accept)
        caja.rejected.connect(self.reject)
        v.addWidget(caja)

        self._combos: List[QComboBox] = []
        self._llenar_tabla(list(terciaria.actuales))
        self.cmb_material.currentIndexChanged.connect(lambda _i: self._al_cambiar_material(True))
        self.cmb_pn.currentIndexChanged.connect(lambda _i: self._al_cambiar_material(False))
        self.spn_adm.valueChanged.connect(lambda _v: self._refrescar())
        self.btn_telescopico.clicked.connect(lambda: self.proponer(True))
        self.btn_unico.clicked.connect(lambda: self.proponer(False))
        self.btn_actual.clicked.connect(lambda: self.poner(list(self.ter.actuales)))
        self._refrescar()

    # ------------------------------------------------------------------

    def _llenar_pn(self, preferida=None):
        self.cmb_pn.blockSignals(True)
        self.cmb_pn.clear()
        self.cmb_pn.addItem("todas", None)
        for pn in self.catalogo.presiones(self.cmb_material.currentText()):
            self.cmb_pn.addItem(f"{pn:g}", pn)
        i = self.cmb_pn.findData(preferida) if preferida is not None else 0
        self.cmb_pn.setCurrentIndex(max(0, i))
        self.cmb_pn.blockSignals(False)

    def material(self) -> str:
        return self.cmb_material.currentText()

    def pn(self):
        return self.cmb_pn.currentData()

    def candidatas(self) -> List[Tuberia]:
        return self.catalogo.filtrar(self.material() or None, self.pn())

    def _al_cambiar_material(self, material: bool):
        if material:
            self._llenar_pn()
        self.poner(self.tuberias())

    def _llenar_tabla(self, tuberias):
        self._llenando = True
        try:
            self._combos = []
            for i, (seg, actual) in enumerate(zip(self.ter.segmentos, self.ter.actuales)):
                valores = (seg.id, f"{seg.longitud:.1f}", f"{seg.caudal_m3s * 1000:.3f}",
                           f"{seg.dz:+.2f}", actual.etiqueta() if actual else "(sin tubería)")
                for c, texto in enumerate(valores):
                    item = QTableWidgetItem(texto)
                    self.tabla.setItem(i, c, item)
                combo = QComboBox()
                combo.currentIndexChanged.connect(lambda _k: self._refrescar())
                self.tabla.setCellWidget(i, COL_NUEVA, combo)
                self._combos.append(combo)
            self.poner(tuberias)
        finally:
            self._llenando = False
        self.tabla.resizeColumnsToContents()

    def poner(self, tuberias):
        """Elige en cada fila la tubería dada; si no está en la lista, la añade."""
        lista = self.candidatas()
        self._llenando = True
        try:
            for combo, tub, actual in zip(self._combos, tuberias, self.ter.actuales):
                combo.blockSignals(True)
                combo.clear()
                opciones = list(lista)
                for extra in (actual, tub):
                    if extra is not None and _clave(extra) not in {_clave(t) for t in opciones}:
                        opciones.append(extra)
                opciones.sort(key=lambda t: t.di_mm)
                for t in opciones:
                    combo.addItem(t.etiqueta(), t)
                objetivo = _clave(tub)
                k = next((j for j, t in enumerate(opciones) if _clave(t) == objetivo), -1)
                combo.setCurrentIndex(k)
                combo.blockSignals(False)
        finally:
            self._llenando = False
        self._refrescar()

    def tuberias(self) -> List[Optional[Tuberia]]:
        return [c.currentData() if c.currentIndex() >= 0 else None for c in self._combos]

    def proponer(self, telescopico: bool) -> bool:
        res = ter_mod.proponer(self.ter, self.catalogo, self.spn_adm.value(), self.parametros,
                               material=self.material() or None, pn_bar=self.pn(),
                               telescopico=telescopico, max_diametros=self.spn_max.value())
        if not res.ok:
            self.lbl_resumen.setText(" ".join(res.mensajes) or tr("No hay solución con este criterio."))
            self.lbl_resumen.setStyleSheet(estilo.css("error"))
            return False
        self.poner([t for _s, t in res.asignacion])
        return True

    def _refrescar(self):
        if self._llenando:
            return
        tuberias = self.tuberias()
        acum = 0.0
        for i, (seg, tub) in enumerate(zip(self.ter.segmentos, tuberias)):
            if tub is None:
                textos = ("", "", "")
            else:
                hf = _hf_seg(seg, tub, self.parametros.metodo_perdida)
                acum += hf
                textos = (f"{tub.velocidad(seg.caudal_m3s):.2f}", f"{hf:.3f}", f"{acum:.3f}")
            for c, texto in enumerate(textos, start=COL_NUEVA + 1):
                self.tabla.setItem(i, c, QTableWidgetItem(texto))
        res = ter_mod.evaluar(self.ter, tuberias, self.spn_adm.value(), self.parametros)
        self.resultado = res
        n_cambios = len(ter_mod.cambios(self.ter, tuberias))
        if res.asignacion:
            texto = (
                tr("hf = {res_hf_total:.2f} m, desnivel {res_dz_total:+.2f} m: {res_dh_total:.2f} m de {res_dh_admisible:.2f} m admisibles, {res_n_diametros} diámetro(s)").format(res_hf_total=res.hf_total, res_dz_total=res.dz_total, res_dh_total=res.dh_total, res_dh_admisible=res.dh_admisible, res_n_diametros=res.n_diametros)
                + (f", costo {res.costo:,.2f}" if res.costo else "")
                + tr(". Cambian {n_cambios} tramo(s).").format(n_cambios=n_cambios)
            )
        else:
            texto = ""
        partes = [texto] + list(res.mensajes)
        self.lbl_resumen.setText(" ".join(p for p in partes if p))
        self.lbl_resumen.setStyleSheet(estilo.css("ok" if res.ok else "aviso"))
        self.btn_ok.setEnabled(n_cambios > 0)

    def cambios(self) -> Dict[str, Tuberia]:
        return ter_mod.cambios(self.ter, self.tuberias())
