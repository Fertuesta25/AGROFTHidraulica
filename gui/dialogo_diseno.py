"""Diseñar subunidades: dividir un área (o una subunidad grande) en subunidades,
cada una con su portalateral y su válvula. Opciones lado a lado y se dibuja la
elegida.

El cálculo está en `core.diseno_subunidad`; el polígono, la dirección de las
filas y el dibujo los pone la acción del plugin a través de `calcular`.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import Callable, List, Optional, Sequence, Tuple

from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import CURSOR_ESPERA, buscar_enum
from ..core.catalogo import Tuberia
from . import estilo
from .campo_azimut import CampoAzimut
from ..core.i18n import tr

COLUMNAS = ("Opción", "Cumple", "Subunidades", "Lateral más largo (m)", "Lateral",
            "ΔH lateral / adm. (m)", "Portalateral", "ΔH portalat. (m)",
            "Tubería lateral (m)", "Portalateral (m)", "Costo")


class DialogoDiseno(QDialog):

    #: lo que devuelve `exec()` cuando se pidió trazar la dirección en el mapa:
    #: la acción activa la herramienta y vuelve a abrir esta misma ventana
    TRAZAR = 2

    def __init__(self, padre, sectores: Sequence[Tuple[int, str]], sector_inicial,
                 azimut_de: Callable[[int], float], laterales: Sequence[Tuberia],
                 lateral_max_inicial: Optional[float], calcular: Callable, resumen: str = "",
                 moneda: str = "", puede_trazar: bool = False):
        super().__init__(padre)
        self.setWindowTitle(tr("Diseñar subunidades"))
        self.setMinimumSize(1040, 560)
        self._azimut_de = azimut_de
        self._calcular = calcular
        self._moneda = moneda
        self.opciones: List = []
        self.poligono = None

        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Propone en cuántas subunidades dividir el área elegida y dónde va el "
            "portalateral de cada una, que lleva su propia válvula, para cumplir la "
            "tolerancia de caudal. ") + resumen)
        intro.setWordWrap(True)
        v.addWidget(intro)
        f = QFormLayout()
        self.cmb_sector = QComboBox()
        for fid, nombre in sectores:
            self.cmb_sector.addItem(nombre, fid)
        if sector_inicial is not None:
            self.cmb_sector.setCurrentIndex(max(0, self.cmb_sector.findData(sector_inicial)))
        f.addRow(tr("Área a dividir:"), self.cmb_sector)
        h = QHBoxLayout()
        self.spn_azimut = CampoAzimut(180.0)
        self.spn_azimut.setToolTip(
            tr("Rumbo de los laterales, que van por las filas del cultivo, en grados desde "
            "el norte y en sentido horario. «Tomarlo del área» lo saca de las líneas "
            "de siembra que haya dentro del área o, si no hay, de su lado más largo."))
        self.btn_azimut = QPushButton(tr("Tomarlo del área"))
        self.btn_trazar = QPushButton(tr("Trazar en el mapa…"))
        self.btn_trazar.setToolTip(
            tr("Cierra un momento la ventana: dos clics sobre el mapa siguiendo una calle, "
            "un camino, un dren o un lindero, con el autoensamblado a la capa de "
            "referencia y a la red. Mayús ajusta a múltiplos de 15°; Esc vuelve sin "
            "cambiar nada."))
        self.btn_trazar.setVisible(puede_trazar)
        self.lbl_porta = QLabel()
        self.lbl_porta.setStyleSheet(estilo.css("tenue"))
        h.addWidget(self.spn_azimut)
        h.addWidget(self.btn_azimut)
        h.addWidget(self.btn_trazar)
        h.addWidget(self.lbl_porta)
        h.addStretch(1)
        f.addRow(tr("Dirección de los laterales:"), h)
        self.cmb_lateral = QComboBox()
        self.cmb_lateral.addItem("sin tope", None)
        for t in laterales:
            self.cmb_lateral.addItem(f"{t.etiqueta()} (Ø int. {t.di_mm:g} mm)", t.di_mm)
        if lateral_max_inicial is not None:
            i = self.cmb_lateral.findData(lateral_max_inicial)
            self.cmb_lateral.setCurrentIndex(max(0, i))
        self.cmb_lateral.setToolTip(
            tr("El lateral más grueso que se está dispuesto a instalar. Si con él el lateral "
            "no cumple, se parte el área en más franjas."))
        f.addRow(tr("Lateral, como mucho:"), self.cmb_lateral)
        h = QHBoxLayout()
        self.spn_franjas = QSpinBox()
        self.spn_franjas.setRange(1, 20)
        self.spn_franjas.setValue(8)
        self.spn_sub = QSpinBox()
        self.spn_sub.setRange(1, 20)
        self.spn_sub.setValue(8)
        h.addWidget(QLabel("franjas"))
        h.addWidget(self.spn_franjas)
        h.addWidget(QLabel(tr("subunidades por franja")))
        h.addWidget(self.spn_sub)
        h.addWidget(QLabel("hidrante"))
        self.cmb_hidrante = QComboBox()
        self.cmb_hidrante.addItem("al extremo o al centro", "")
        self.cmb_hidrante.addItem("solo al extremo", "extremo")
        self.cmb_hidrante.addItem("solo al centro", "centro")
        self.cmb_hidrante.setToolTip(
            tr("Cada portalateral se prueba con el hidrante en un extremo y en el centro (dos "
            "ramas). Si ya sabe dónde irá la válvula, deje solo esa opción."))
        self.cmb_hidrante.currentIndexChanged.connect(lambda _i: self._filtrar())
        h.addWidget(self.cmb_hidrante)
        h.addStretch(1)
        self.btn_calcular = QPushButton(tr("Calcular opciones"))
        h.addWidget(self.btn_calcular)
        f.addRow(tr("Como mucho:"), h)
        v.addLayout(f)

        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(list(COLUMNAS))
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.setSelectionBehavior(buscar_enum(QAbstractItemView, "SelectRows"))
        self.tabla.setSelectionMode(buscar_enum(QAbstractItemView, "SingleSelection"))
        self.tabla.setEditTriggers(buscar_enum(QAbstractItemView, "NoEditTriggers"))
        v.addWidget(self.tabla, 1)
        self.lbl_detalle = QLabel()
        self.lbl_detalle.setWordWrap(True)
        v.addWidget(self.lbl_detalle)
        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel"))
        self.btn_ok = caja.button(buscar_enum(QDialogButtonBox, "Ok"))
        self.btn_ok.setText(tr("Dibujar la opción elegida"))
        self.btn_ok.setEnabled(False)
        caja.accepted.connect(self.accept)
        caja.rejected.connect(self.reject)
        v.addWidget(caja)

        self.btn_azimut.clicked.connect(lambda: self.tomar_azimut())
        self.btn_trazar.clicked.connect(lambda: self.done(self.TRAZAR))
        self.spn_azimut.valueChanged.connect(lambda _v: self._al_cambiar_azimut())
        self.cmb_sector.currentIndexChanged.connect(lambda _i: self._al_cambiar_sector())
        self.btn_calcular.clicked.connect(lambda: self.calcular())
        self.tabla.itemSelectionChanged.connect(self._al_elegir)
        self.tomar_azimut()
        self._al_cambiar_azimut()

    # ------------------------------------------------------------------

    def sector(self):
        return self.cmb_sector.currentData()

    def tomar_azimut(self):
        try:
            self.spn_azimut.poner(self._azimut_de(self.sector()))
        except Exception:  # noqa: BLE001 - se deja el que estaba
            silenciado()
            pass

    def azimut(self) -> float:
        """La dirección de los laterales, con todos los decimales trazados."""
        return self.spn_azimut.exacto()

    def poner_azimut(self, azimut: float) -> None:
        """La dirección trazada en el mapa: los laterales no tienen sentido, 0 a 180°."""
        self.spn_azimut.poner(azimut)

    def _al_cambiar_azimut(self):
        porta = (self.azimut() + 90.0) % 180.0
        self.lbl_porta.setText(f"portalateral a {porta:.4f}°")
        # las opciones calculadas eran para la dirección de antes
        if self.opciones:
            self.opciones, self._todas = [], None
            self.tabla.setRowCount(0)
            self.btn_ok.setEnabled(False)
            self.lbl_detalle.setText(tr("La dirección cambió: calcule de nuevo las opciones."))
            self.lbl_detalle.setStyleSheet(estilo.css("aviso"))

    def _al_cambiar_sector(self):
        self.tomar_azimut()
        self.opciones, self._todas = [], None
        self.tabla.setRowCount(0)
        self.btn_ok.setEnabled(False)

    def calcular(self) -> bool:
        QApplication.setOverrideCursor(CURSOR_ESPERA)
        try:
            self.poligono, self._todas, aviso = self._calcular(
                self.sector(), self.azimut(), self.cmb_lateral.currentData(),
                self.spn_franjas.value(), self.spn_sub.value())
        finally:
            QApplication.restoreOverrideCursor()
        self._filtrar(rellenar=False)
        self._llenar()
        if aviso:
            self.lbl_detalle.setText(aviso)
            self.lbl_detalle.setStyleSheet(estilo.css("aviso"))
        return bool(self.opciones)

    def _filtrar(self, rellenar: bool = True):
        """Deja solo las opciones con el hidrante donde se pidió."""
        todas = getattr(self, "_todas", None)
        if todas is None:
            return
        quiero = self.cmb_hidrante.currentData() or ""
        self.opciones = [o for o in todas
                         if not quiero or getattr(o, "alimentacion", quiero) == quiero]
        if rellenar:
            self._llenar()

    def _llenar(self):
        self.tabla.setRowCount(len(self.opciones))
        m = f" {self._moneda}" if self._moneda else ""
        for i, op in enumerate(self.opciones):
            r = op.lateral
            costo = (f"{op.costo:,.0f}{m}" if op.costo is not None
                     else f"material {op.material / 1e6:.1f}")
            valores = (
                op.nombre, "sí" if op.cumple else "no", str(op.n_subunidades),
                f"{op.lateral_max:.0f}",
                op.lateral_tuberia.etiqueta() if op.lateral_tuberia else "—",
                "" if r is None else f"{r.dh_total:.2f} / {r.dh_admisible:.2f}",
                " · ".join(op.diametros_portalateral()),
                f"{op.hf_portalateral:.2f}", f"{op.m_lateral:,.0f}", f"{op.m_portalateral:,.0f}",
                costo,
            )
            for c, texto in enumerate(valores):
                self.tabla.setItem(i, c, QTableWidgetItem(texto))
        self.tabla.resizeColumnsToContents()
        if self.opciones:
            self.tabla.selectRow(0)
        self._al_elegir()

    def elegida(self):
        filas = {i.row() for i in self.tabla.selectedIndexes()}
        if not filas:
            return None
        i = min(filas)
        return self.opciones[i] if 0 <= i < len(self.opciones) else None

    def _al_elegir(self):
        op = self.elegida()
        if op is None:
            self.lbl_detalle.setText(tr("Calcule las opciones y elija una."))
            self.lbl_detalle.setStyleSheet(estilo.css("secundario"))
            self.btn_ok.setEnabled(False)
            return
        texto = (
            tr("{op_nombre}: {op_n_franjas} franja(s), {op_n_subunidades} subunidad(es), {len_op_trazos} portalateral(es) que dibujar, {op_n_laterales} laterales y {op_n_emisores:,} emisores; cubre el {op_cobertura_pct:.0f} % del área.").format(op_nombre=op.nombre, op_n_franjas=op.n_franjas, op_n_subunidades=op.n_subunidades, len_op_trazos=len(op.trazos()), op_n_laterales=op.n_laterales, op_n_emisores=op.n_emisores, op_cobertura_pct=op.cobertura_pct))
        if op.mensajes:
            texto += " " + " ".join(op.mensajes)
        self.lbl_detalle.setText(texto)
        self.lbl_detalle.setStyleSheet(estilo.css("ok" if op.cumple else "aviso"))
        self.btn_ok.setEnabled(True)
