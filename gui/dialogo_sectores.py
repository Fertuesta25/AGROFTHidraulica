"""Copiar subunidades de otra capa, y ordenar y numerar las que hay.

Los dos diálogos comparten la caja «Orden»: por un campo de la capa o por la
posición de cada subunidad en el terreno. El cálculo está en
`core.orden_sectores` y `gis.sectores`; aquí solo se recogen las opciones.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import List

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core import orden_sectores as orden_mod
from . import estilo
from ..core.i18n import tr

SIN_CAMPO = "(ninguno)"


def _campos(capa) -> List[str]:
    try:
        return [f.name() for f in capa.fields()]
    except Exception:  # noqa: BLE001
        silenciado()
        return []


class CajaOrden(QGroupBox):
    """Modo de orden, campo, sentido y giro de las filas."""

    def __init__(self, campos: List[str], titulo: str = "Orden de las subunidades", parent=None,
                 modo_inicial: str = orden_mod.NORTE_SUR):
        super().__init__(titulo, parent)
        f = QFormLayout(self)
        self.cmb_modo = QComboBox()
        for clave, texto in orden_mod.MODOS.items():
            self.cmb_modo.addItem(texto, clave)
        self.cmb_modo.setCurrentIndex(max(0, self.cmb_modo.findData(modo_inicial)))
        f.addRow(tr("Ordenar:"), self.cmb_modo)
        self.cmb_campo = QComboBox()
        f.addRow(tr("Campo:"), self.cmb_campo)
        self.chk_descendente = QCheckBox(tr("Al revés (de mayor a menor, o del último al primero)"))
        f.addRow(self.chk_descendente)
        self.spn_angulo = QDoubleSpinBox()
        self.spn_angulo.setRange(-90.0, 90.0)
        self.spn_angulo.setDecimals(1)
        self.spn_angulo.setSuffix(" °")
        self.spn_angulo.setToolTip(
            tr("Dirección de las filas, en grados desde el este, contra las agujas del "
            "reloj. En una plantación con las calles giradas, póngale el ángulo de "
            "las calles para que las filas de subunidades las sigan.")
        )
        f.addRow(tr("Giro de las filas:"), self.spn_angulo)
        self.poner_campos(campos)
        self.cmb_modo.currentIndexChanged.connect(lambda _i: self._habilitar())
        self._habilitar()

    def poner_campos(self, campos: List[str]):
        anterior = self.cmb_campo.currentText()
        self.cmb_campo.clear()
        for c in campos:
            self.cmb_campo.addItem(c)
        i = self.cmb_campo.findText(anterior)
        if i < 0:
            # un campo que suene a orden, si lo hay
            for nombre in ("orden", "order", "num", "numero", "lote", "id"):
                i = next((k for k, c in enumerate(campos) if c.lower().startswith(nombre)), -1)
                if i >= 0:
                    break
        self.cmb_campo.setCurrentIndex(max(0, i))
        self._habilitar()

    def _habilitar(self):
        modo = self.modo()
        por_campo = modo == orden_mod.CAMPO
        self.cmb_campo.setEnabled(por_campo and self.cmb_campo.count() > 0)
        self.spn_angulo.setEnabled(modo in (orden_mod.NORTE_SUR, orden_mod.SERPENTINA,
                                            orden_mod.OESTE_ESTE))

    def modo(self) -> str:
        return self.cmb_modo.currentData() or orden_mod.NORTE_SUR

    def opciones(self) -> dict:
        return {
            "modo": self.modo(),
            "campo": self.cmb_campo.currentText() if self.modo() == orden_mod.CAMPO else "",
            "descendente": self.chk_descendente.isChecked(),
            "angulo": self.spn_angulo.value(),
        }


def _botones(dialogo, texto_ok: str):
    caja = QDialogButtonBox(
        buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel")
    )
    caja.button(buscar_enum(QDialogButtonBox, "Ok")).setText(texto_ok)
    caja.accepted.connect(dialogo.accept)
    caja.rejected.connect(dialogo.reject)
    return caja


class DialogoCopiarSectores(QDialog):
    """Elige la capa de origen, qué se copia y en qué orden."""

    def __init__(self, padre, capas, hay_sectores: int = 0):
        super().__init__(padre)
        self.setWindowTitle(tr("Copiar subunidades de otra capa"))
        self.setMinimumWidth(500)
        self._capas = [c for c in capas if c is not None]
        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Trae como subunidades de riego los polígonos de otra capa: los lotes de la "
            "plantación, las parcelas del catastro, un shapefile del topógrafo. Se "
            "pasan al sistema de coordenadas de la capa de subunidades y se numeran en "
            "el orden que elija.")
        )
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
        self.cmb_nombre.setToolTip(tr("Sin campo, cada subunidad se llama como su número: S01, S02…"))
        f.addRow(tr("Nombre desde:"), self.cmb_nombre)
        self.cmb_cultivo = QComboBox()
        f.addRow(tr("Cultivo desde:"), self.cmb_cultivo)
        self.txt_prefijo = QLineEdit("S")
        self.txt_prefijo.setMaximumWidth(80)
        f.addRow(tr("Prefijo de los números:"), self.txt_prefijo)
        self.spn_retiro = QDoubleSpinBox()
        self.spn_retiro.setRange(0.0, 50.0)
        self.spn_retiro.setSuffix(" m")
        self.spn_retiro.setDecimals(2)
        f.addRow(tr("Retiro del borde:"), self.spn_retiro)
        self.chk_partes = QCheckBox(tr("Una subunidad por cada parte de un polígono múltiple"))
        self.chk_partes.setChecked(True)
        f.addRow(self.chk_partes)
        self.chk_reemplazar = QCheckBox(tr("Quitar las {hay_sectores} subunidades que hay").format(hay_sectores=hay_sectores))
        self.chk_reemplazar.setVisible(hay_sectores > 0)
        f.addRow(self.chk_reemplazar)
        v.addLayout(f)

        self.orden = CajaOrden([])
        v.addWidget(self.orden)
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
        for combo, pistas in ((self.cmb_nombre, ("nombre", "name", "lote", "sector")),
                              (self.cmb_cultivo, ("cultivo", "crop", "especie"))):
            combo.clear()
            combo.addItem(SIN_CAMPO, "")
            for c in campos:
                combo.addItem(c, c)
            # la pista que va antes manda: «Nombre» gana a «LOTE_NUM»
            i = next((k + 1 for p in pistas for k, c in enumerate(campos)
                      if c.lower().startswith(p)), 0)
            combo.setCurrentIndex(i)
        self.orden.poner_campos(campos)
        self._informar()

    def _informar(self):
        capa = self.capa()
        if capa is None:
            self.lbl_info.setText(tr("No hay capas de polígonos en el proyecto."))
            return
        try:
            total = capa.featureCount()
            elegidos = capa.selectedFeatureCount()
        except Exception:  # noqa: BLE001
            total, elegidos = 0, 0
        self.chk_seleccion.setEnabled(elegidos > 0)
        if elegidos == 0:
            self.chk_seleccion.setChecked(False)
        cuantos = elegidos if self.chk_seleccion.isChecked() else total
        self.lbl_info.setText(tr("Se copiarán {cuantos} polígono(s) de «{capa_name}».").format(cuantos=cuantos, capa_name=capa.name()))

    def opciones(self) -> dict:
        op = self.orden.opciones()
        return {
            "capa": self.capa(),
            "solo_seleccion": self.chk_seleccion.isChecked(),
            "campo_nombre": self.cmb_nombre.currentData() or "",
            "campo_cultivo": self.cmb_cultivo.currentData() or "",
            "prefijo": self.txt_prefijo.text().strip() or "S",
            "retiro": self.spn_retiro.value(),
            "separar_partes": self.chk_partes.isChecked(),
            "reemplazar": self.chk_reemplazar.isChecked() and self.chk_reemplazar.isVisible(),
            "modo": op["modo"],
            "campo_orden": op["campo"],
            "descendente": op["descendente"],
            "angulo": op["angulo"],
        }


class DialogoOrdenarSectores(QDialog):
    """Ordena las subunidades de la capa y, si se pide, las renumera."""

    def __init__(self, padre, campos: List[str], n_sectores: int, n_seleccionados: int = 0):
        super().__init__(padre)
        self.setWindowTitle(tr("Ordenar y numerar subunidades"))
        self.setMinimumWidth(480)
        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Pone el campo «orden» de las {n_sectores} subunidades, que es el orden en que salen en las listas y en que riegan los turnos si se les pide seguirlo. Puede, además, renombrarlas en ese orden.").format(n_sectores=n_sectores)
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.orden = CajaOrden(campos)
        v.addWidget(self.orden)
        g = QGroupBox(tr("Numerar"))
        f = QFormLayout(g)
        self.chk_renombrar = QCheckBox(tr("Renombrar en ese orden"))
        self.chk_renombrar.setChecked(True)
        f.addRow(self.chk_renombrar)
        self.txt_prefijo = QLineEdit("S")
        self.txt_prefijo.setMaximumWidth(80)
        f.addRow(tr("Prefijo:"), self.txt_prefijo)
        self.spn_inicio = QSpinBox()
        self.spn_inicio.setRange(0, 9999)
        self.spn_inicio.setValue(1)
        f.addRow(tr("Empezar en:"), self.spn_inicio)
        self.chk_id = QCheckBox(tr("Cambiar también el id"))
        self.chk_id.setChecked(True)
        self.chk_id.setToolTip(
            tr("El id es la clave de la subunidad en los turnos. Si ya repartió turnos, "
            "vuelva a repartirlos después de cambiarlo.")
        )
        f.addRow(self.chk_id)
        self.chk_seleccion = QCheckBox(tr("Solo las {n_seleccionados} seleccionadas").format(n_seleccionados=n_seleccionados))
        self.chk_seleccion.setVisible(n_seleccionados > 0)
        f.addRow(self.chk_seleccion)
        v.addWidget(g)
        self.chk_renombrar.toggled.connect(self._habilitar)
        self._habilitar()
        v.addWidget(_botones(self, tr("Ordenar")))

    def _habilitar(self, *_a):
        activo = self.chk_renombrar.isChecked()
        for w in (self.txt_prefijo, self.chk_id):
            w.setEnabled(activo)

    def opciones(self) -> dict:
        op = self.orden.opciones()
        renombrar = self.chk_renombrar.isChecked()
        op.update({
            "renombrar": renombrar,
            "prefijo": self.txt_prefijo.text().strip() or "S",
            "inicio": self.spn_inicio.value(),
            "cambiar_id": renombrar and self.chk_id.isChecked(),
            "solo_seleccion": self.chk_seleccion.isChecked() and self.chk_seleccion.isVisible(),
        })
        return op
