"""La ventana del marco de plantación: qué se siembra, dónde y a qué distancias.

Se abre con la línea de referencia ya dibujada, así que lo que queda por decir
es en qué subunidades se siembra, con qué marco y con qué distancias. Todo trae
valor de fábrica, de modo que se puede aceptar sin leer nada y salir algo
razonable.

Las subunidades van en una lista con casillas, con la del primer clic ya
marcada: sembrar el fundo entero es un caso tan normal como sembrar una
subunidad, y obligar a
repetir el gesto veinte veces sería la forma más segura de que nadie lo use.

Enseña la cuenta antes de hacerla —«hasta 1 480 plantas en 37 líneas»— porque
sembrar escribe miles de registros y verlo antes de aceptar evita la mitad de
los deshacer. Va con «hasta» a propósito: es la cuenta de los marcos enteros, y
una subunidad nunca llena su rectángulo.

El botón del tresbolillo equilátero está porque es la cuenta que todo el mundo
hace a mano y casi nadie recuerda: la separación entre filas de un tresbolillo
regular es sen(60°) por la separación entre plantas, no la misma.
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import buscar_enum, qt
from .campo_azimut import CampoAzimut
from ..core import siembra as sb
from . import estilo
from ..core.i18n import tr

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")

#: Las dos maneras de repartir el replanteo entre varias subunidades.
REJILLA_CONTINUA = "continua"
REJILLA_POR_SECTOR = "por_sector"

AYUDA_MARCO = {
    sb.MARCO_RECTANGULAR: (
        "Todas las líneas arrancan a la misma distancia, así que las plantas "
        "quedan alineadas también de través. Es el de las hortalizas y el de "
        "casi todo lo que va con cinta."
    ),
    sb.MARCO_TRESBOLILLO: (
        "Las líneas alternas se corren media separación y cada planta queda en "
        "el hueco de las dos de al lado. Es el de la palma y el de los frutales "
        "de marco ancho: reparte mejor el suelo, aunque <b>no mete más "
        "plantas</b> con las mismas dos separaciones."
    ),
}

AYUDA_REJILLA = {
    REJILLA_CONTINUA: (
        "Un solo replanteo para todas las subunidades elegidas: las filas siguen "
        "de largo de una a otra y solo las corta el lindero. Las distancias al "
        "borde se miden una vez, desde el borde del conjunto."
    ),
    REJILLA_POR_SECTOR: (
        "Cada subunidad replantea desde su propio lindero, así que las distancias "
        "al borde se miden en cada una. Las filas pueden quedar desfasadas "
        "entre subunidades vecinas."
    ),
}


def _marcable(texto: str, marcado: bool) -> QTableWidgetItem:
    """Una celda con casilla, que es como se elige en una tabla de QGIS."""
    item = QTableWidgetItem(texto)
    banderas = item.flags()
    quitar = qt("ItemIsEditable")
    poner = qt("ItemIsUserCheckable")
    try:
        if quitar is not None:
            banderas &= ~quitar
        if poner is not None:
            banderas |= poner
        item.setFlags(banderas)
    except TypeError:                                   # pragma: no cover
        pass
    marca = qt("Checked" if marcado else "Unchecked")
    if marca is not None:
        item.setCheckState(marca)
    return item


class DialogoSiembra(QDialog):
    """Subunidades, marco, separaciones y distancias, con la cuenta a la vista."""

    def __init__(
        self,
        padre,
        sectores: Sequence[sb.SectorElegible] = (),
        opciones: Optional[sb.Opciones] = None,
        azimut: float = 0.0,
        cultivo: str = "",
        retiro: float = 0.0,
    ):
        super().__init__(padre)
        self.setWindowTitle(tr("Líneas y plantas del cultivo"))
        self.sectores: List[sb.SectorElegible] = list(sectores)
        base = opciones or sb.Opciones()

        raiz = QVBoxLayout(self)
        raiz.addWidget(QLabel(
            tr("Marque las subunidades que quiere sembrar. Todas comparten la "
            "dirección que acaba de dibujar.")
        ))
        raiz.addWidget(self._tabla_sectores())

        fila = QHBoxLayout()
        self.btn_todos = QPushButton(tr("Todos"))
        self.btn_todos.clicked.connect(lambda: self._marcar_todos(True))
        self.btn_ninguno = QPushButton(tr("Ninguno"))
        self.btn_ninguno.clicked.connect(lambda: self._marcar_todos(False))
        fila.addWidget(self.btn_todos)
        fila.addWidget(self.btn_ninguno)
        fila.addStretch()
        self.lbl_elegidos = QLabel("")
        fila.addWidget(self.lbl_elegidos)
        raiz.addLayout(fila)

        form = QFormLayout()

        self.spn_azimut = CampoAzimut(360.0)
        self.spn_azimut.poner(azimut)
        self.spn_azimut.setToolTip(
            tr("Azimut de la línea que acaba de dibujar, en grados desde el norte. "
            "Se puede corregir a mano: si sabe que las líneas van a 37°, "
            "escribirlo vale más que cualquier pulso.")
        )
        form.addRow(tr("Dirección (azimut)"), self.spn_azimut)

        self.cmb_rejilla = QComboBox()
        self.cmb_rejilla.addItem("Continua en todas las subunidades", REJILLA_CONTINUA)
        self.cmb_rejilla.addItem("Cada subunidad desde su lindero", REJILLA_POR_SECTOR)
        form.addRow(tr("Rejilla"), self.cmb_rejilla)

        self.cmb_marco = QComboBox()
        for clave in sb.MARCOS:
            self.cmb_marco.addItem(sb.NOMBRE_MARCO[clave], clave)
        self._elegir(self.cmb_marco, base.marco)
        form.addRow(tr("Marco"), self.cmb_marco)

        self.spn_sep_lineas = self._metros(base.sep_lineas, tr("entre líneas de siembra"))
        form.addRow(tr("Entre líneas"), self.spn_sep_lineas)
        self.spn_sep_plantas = self._metros(base.sep_plantas, tr("entre plantas de la fila"))
        form.addRow(tr("Entre plantas"), self.spn_sep_plantas)

        fila = QHBoxLayout()
        self.btn_equilatero = QPushButton(tr("Tresbolillo equilátero"))
        self.btn_equilatero.setToolTip(
            tr("Pone la separación entre líneas en sen(60°) por la separación entre "
            "plantas, que es lo que deja a cada planta a la misma distancia de "
            "sus seis vecinas.")
        )
        self.btn_equilatero.clicked.connect(self._equilatero)
        fila.addWidget(self.btn_equilatero)
        fila.addStretch()
        form.addRow("", fila)

        self.spn_primera_linea = self._metros(base.primera_linea, tr("del borde a la primera línea"))
        form.addRow(tr("A la primera línea"), self.spn_primera_linea)
        self.spn_primera_planta = self._metros(base.primera_planta, tr("del borde a la primera planta"))
        form.addRow(tr("A la primera planta"), self.spn_primera_planta)

        self.spn_retiro = self._metros(retiro, tr("franja sin sembrar contra el lindero"))
        self.spn_retiro.setSpecialValueText(tr("sin retiro"))
        self.spn_retiro.setToolTip(
            tr("Franja que se deja sin sembrar contra el lindero, todo alrededor. "
            "Las subunidades que traigan retiro guardado usan el suyo: si en la "
            "capa dice 3 m es porque allí hay un dren o un camino.")
        )
        form.addRow(tr("Retiro del borde"), self.spn_retiro)

        self.txt_cultivo = QLineEdit(base.cultivo or cultivo)
        self.txt_cultivo.setPlaceholderText(tr("el de cada subunidad, si lo tiene"))
        self.txt_cultivo.setToolTip(
            tr("Vale para las subunidades que no traigan cultivo guardado; las que lo "
            "traigan conservan el suyo.")
        )
        form.addRow(tr("Cultivo"), self.txt_cultivo)

        self.chk_lineas = QCheckBox(tr("Dibujar las líneas de siembra"))
        self.chk_lineas.setChecked(True)
        self.chk_plantas = QCheckBox(tr("Dibujar las plantas"))
        self.chk_plantas.setChecked(True)
        form.addRow("", self.chk_lineas)
        form.addRow("", self.chk_plantas)

        raiz.addLayout(form)

        self.lbl_ayuda = QLabel("")
        self.lbl_ayuda.setWordWrap(True)
        self.lbl_ayuda.setStyleSheet(estilo.css("secundario"))
        raiz.addWidget(self.lbl_ayuda)

        self.lbl_cuenta = QLabel("")
        self.lbl_cuenta.setWordWrap(True)
        raiz.addWidget(self.lbl_cuenta)

        self.botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        self.botones.accepted.connect(self.accept)
        self.botones.rejected.connect(self.reject)
        raiz.addWidget(self.botones)

        for widget in (
            self.spn_sep_lineas, self.spn_sep_plantas,
            self.spn_primera_linea, self.spn_primera_planta,
        ):
            widget.valueChanged.connect(self._refrescar)
        self.cmb_marco.currentIndexChanged.connect(self._refrescar)
        self.cmb_rejilla.currentIndexChanged.connect(self._refrescar)
        self.chk_lineas.toggled.connect(self._refrescar)
        self.chk_plantas.toggled.connect(self._refrescar)
        self.tabla.itemChanged.connect(self._al_marcar)
        self._refrescar()

    # ------------------------------------------------------------------

    def _tabla_sectores(self) -> QTableWidget:
        self.tabla = QTableWidget(len(self.sectores), 4)
        self.tabla.setHorizontalHeaderLabels([tr("Subunidad"), "ha", tr("Cultivo"), tr("Retiro")])
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.verticalHeader().setDefaultSectionSize(21)
        self.tabla.setMaximumHeight(160)
        seleccion = buscar_enum(QAbstractItemView, "NoSelection")
        if seleccion is not None:
            try:
                self.tabla.setSelectionMode(seleccion)
            except TypeError:                            # pragma: no cover
                pass
        estirar = buscar_enum(QHeaderView, "Stretch")
        if estirar is not None:
            try:
                self.tabla.horizontalHeader().setSectionResizeMode(0, estirar)
            except (AttributeError, TypeError):          # pragma: no cover
                pass
        for fila, sector in enumerate(self.sectores):
            self.tabla.setItem(fila, 0, _marcable(sector.nombre, sector.elegido))
            self.tabla.setItem(fila, 1, self._celda(f"{sector.area_ha:.2f}"))
            self.tabla.setItem(fila, 2, self._celda(sector.cultivo))
            self.tabla.setItem(
                fila, 3, self._celda(f"{sector.retiro:g} m" if sector.retiro else "")
            )
        return self.tabla

    @staticmethod
    def _celda(texto: str) -> QTableWidgetItem:
        item = QTableWidgetItem(texto)
        editable = qt("ItemIsEditable")
        if editable is not None:
            try:
                item.setFlags(item.flags() & ~editable)
            except TypeError:                            # pragma: no cover
                pass
        return item

    def _al_marcar(self, _item=None) -> None:
        for fila, sector in enumerate(self.sectores):
            item = self.tabla.item(fila, 0)
            sector.elegido = bool(item is not None and self._marcado(item))
        self._refrescar()

    @staticmethod
    def _marcado(item) -> bool:
        marca = qt("Checked")
        try:
            return item.checkState() == marca
        except (AttributeError, TypeError):              # pragma: no cover
            return False

    def _marcar_todos(self, valor: bool) -> None:
        marca = qt("Checked" if valor else "Unchecked")
        self.tabla.blockSignals(True)
        for fila in range(self.tabla.rowCount()):
            item = self.tabla.item(fila, 0)
            if item is not None and marca is not None:
                item.setCheckState(marca)
        self.tabla.blockSignals(False)
        self._al_marcar()

    @staticmethod
    def _elegir(combo: QComboBox, valor) -> None:
        indice = combo.findData(valor)
        if indice >= 0:
            combo.setCurrentIndex(indice)

    @staticmethod
    def _metros(valor: float, ayuda: str = "") -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(0.0, 500.0)
        w.setDecimals(2)
        w.setSingleStep(0.5)
        w.setSuffix(" m")
        w.setValue(max(0.0, float(valor)))
        if ayuda:
            w.setToolTip(ayuda.capitalize())
        return w

    def _equilatero(self) -> None:
        self._elegir(self.cmb_marco, sb.MARCO_TRESBOLILLO)
        self.spn_sep_lineas.setValue(round(self.opciones().sep_lineas_equilatero, 2))

    def _refrescar(self) -> None:
        opciones = self.opciones()
        elegidos = self.elegidos()
        self.lbl_ayuda.setText(
            AYUDA_MARCO.get(opciones.marco, "")
            + ("<br>" + AYUDA_REJILLA.get(self.rejilla(), "") if len(elegidos) > 1 else "")
        )
        self.btn_equilatero.setEnabled(opciones.tresbolillo)
        self.cmb_rejilla.setEnabled(len(elegidos) > 1)
        self.lbl_elegidos.setText(
            tr("{len_elegidos} de {len_self_sectores} subunidad(es) · {area_ha:.2f} ha").format(len_elegidos=len(elegidos), len_self_sectores=len(self.sectores), area_ha=self.area_ha)
        )

        fallos = opciones.problemas()
        boton = self.botones.button(BOTON_OK)
        hay_capa = self.dibujar_lineas() or self.dibujar_plantas()
        if boton is not None:
            boton.setEnabled(bool(elegidos) and not fallos and hay_capa)
        if not elegidos:
            self.lbl_cuenta.setText(tr("<b>No hay ninguna subunidad marcada.</b>"))
            return
        if fallos:
            self.lbl_cuenta.setText(f"<b>{fallos[0]}</b>")
            return
        if not hay_capa:
            self.lbl_cuenta.setText(tr("<b>No hay nada marcado para dibujar.</b>"))
            return

        texto = (
            tr("Marco de {opciones_sep_plant:g} × {opciones_sep_linea:g} m: <b>{opciones_densidad:,.0f} plantas/ha</b>").format(opciones_sep_plant=opciones.sep_plantas, opciones_sep_linea=opciones.sep_lineas, opciones_densidad=opciones.densidad_teorica).replace(",", " ")
        )
        marcos = [s.marco for s in self.sectores if s.elegido and s.marco is not None]
        if marcos:
            lineas, plantas = sb.cuenta_de_sectores(
                marcos, opciones, continua=self.continua()
            )
            texto += (
                tr(". Hasta <b>{plantas:,} plantas</b>").format(plantas=plantas).replace(",", " ")
                + tr(" en {lineas} línea(s); el recorte contra el lindero dejará menos.").format(lineas=lineas)
            )
        elif self.area_ha > 0:
            texto += (
                tr(". En {area_ha:.2f} ha serían unas <b>{opciones_densidad:,.0f}</b> plantas.").format(area_ha=self.area_ha, opciones_densidad=opciones.densidad_teorica * self.area_ha).replace(",", " ")
            )
        self.lbl_cuenta.setText(texto)

    # ------------------------------------------------------------------

    @property
    def area_ha(self) -> float:
        """Superficie de las subunidades marcadas."""
        return sum(s.area_ha for s in self.sectores if s.elegido)

    def elegidos(self) -> List[str]:
        return [s.nombre for s in self.sectores if s.elegido]

    def opciones(self) -> sb.Opciones:
        return sb.Opciones(
            marco=self.cmb_marco.currentData(),
            sep_lineas=self.spn_sep_lineas.value(),
            sep_plantas=self.spn_sep_plantas.value(),
            primera_linea=self.spn_primera_linea.value(),
            primera_planta=self.spn_primera_planta.value(),
            cultivo=self.txt_cultivo.text().strip(),
        )

    def rejilla(self) -> str:
        return self.cmb_rejilla.currentData() or REJILLA_CONTINUA

    def continua(self) -> bool:
        return self.rejilla() == REJILLA_CONTINUA

    def azimut(self) -> float:
        return self.spn_azimut.exacto()

    def retiro(self) -> float:
        return self.spn_retiro.value()

    def dibujar_lineas(self) -> bool:
        return self.chk_lineas.isChecked()

    def dibujar_plantas(self) -> bool:
        return self.chk_plantas.isChecked()
