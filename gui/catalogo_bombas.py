"""Catálogo de bombas a la vista (0.88): la lista entera, su curva y editarla.

Las bombas vivían en dos sitios sin ventana propia: las de fábrica (Pedrollo F,
motobombas) dentro del plugin y las del usuario en `bombas.json` de su perfil
de QGIS, y solo se veían en el desplegable de la ficha técnica. Aquí se ven
todas en una tabla que se ordena y se filtra, con su curva al seleccionarla.

Desde la 0.89 cada bomba lleva su marca (Pedrollo, Hidrostal, Honda… o la que
el usuario le ponga) en una columna, y un desplegable deja ver una sola marca.

Las del usuario se editan, se duplican y se quitan; las de fábrica no se tocan
(se rehacen con cada versión del plugin), pero se duplican como propias para
modificarlas. Solo widgets y señales: quien guarda es `acciones.catalogo_bombas`.
"""

from __future__ import annotations
from .estilo import filas_alternas

from typing import List, Optional

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum, qt
from . import estilo
from ..core.i18n import tr

COLUMNAS = ("Modelo", "Marca", "Origen", "Motor (kW)", "H cierre (m)", "Q máx (L/s)", "η máx (%)",
            "Puntos")
ROL_DATOS = qt("UserRole")
#: primera columna numérica
PRIMERA_NUMERICA = 3
TODAS = "Todas las marcas"


def marca(curva) -> str:
    from ..core.bomba import marca_de

    return marca_de(curva)


def fila(curva) -> List:
    """Lo que la tabla enseña de una curva (texto o número)."""
    try:
        h0 = curva.h0()
    except Exception:  # noqa: BLE001
        h0 = 0.0
    try:
        qmax = curva.q_max() * 1000.0
    except Exception:  # noqa: BLE001
        qmax = 0.0
    origen = "fábrica" if curva.de_fabrica else "suya"
    return [curva.nombre or "(sin nombre)", marca(curva), origen, curva.potencia_kw or None,
            round(h0, 1) if h0 else None, round(qmax, 2) if qmax else None,
            round(curva.rendimiento_max * 100, 0) if curva.rendimiento_max else None,
            len(curva.puntos)]


def coincide(curva, filtro: str) -> bool:
    """Lo escrito, tal cual, en el nombre, la marca, la ficha, el origen o «55 kW»."""
    if not filtro:
        return True
    partes = [curva.nombre or "", marca(curva), curva.ficha or "",
              "fábrica" if curva.de_fabrica else "suya"]
    if curva.potencia_kw:
        partes.append(f"{curva.potencia_kw:g} kW")
    return filtro.lower() in " · ".join(partes).lower()


class _Numero(QTableWidgetItem):
    """Celda que se ordena por su número y no por su texto."""

    def __lt__(self, otra):
        try:
            return float(self.data(ROL_DATOS) or 0) < float(otra.data(ROL_DATOS) or 0)
        except (TypeError, ValueError):
            return super().__lt__(otra)


class PaginaCatalogoBombas(QWidget):
    """Tabla del catálogo, curva de la elegida y los botones para cambiarlo."""

    pedirNueva = pyqtSignal()
    pedirEditar = pyqtSignal(str)
    pedirDuplicar = pyqtSignal(str)
    pedirQuitar = pyqtSignal(str)
    pedirUsar = pyqtSignal(str)
    pedirImportar = pyqtSignal()
    pedirExportar = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._curvas = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)

        fila_f = QHBoxLayout()
        self.cmb_marca = QComboBox()
        self.cmb_marca.setToolTip(tr("Ver solo las bombas de una marca."))
        self.cmb_marca.setAccessibleName("Marca de las bombas")
        self.cmb_marca.addItem(TODAS, "")
        self.cmb_marca.currentIndexChanged.connect(self._llenar)
        fila_f.addWidget(self.cmb_marca)
        self.txt_filtro = QLineEdit()
        self.txt_filtro.setPlaceholderText(tr("Filtrar: 65-200, 1750 rpm, inox, F 80, 55 kW, suya…"))
        self.txt_filtro.setAccessibleName("Filtrar el catálogo de bombas")
        self.txt_filtro.textChanged.connect(self._llenar)
        fila_f.addWidget(self.txt_filtro, 1)
        self.lbl_cuenta = QLabel()
        self.lbl_cuenta.setStyleSheet(estilo.css("secundario"))
        fila_f.addWidget(self.lbl_cuenta)
        v.addLayout(fila_f)

        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(COLUMNAS)
        self.tabla.setSelectionBehavior(buscar_enum(QAbstractItemView, "SelectRows"))
        self.tabla.setSelectionMode(buscar_enum(QAbstractItemView, "SingleSelection"))
        self.tabla.setEditTriggers(buscar_enum(QAbstractItemView, "NoEditTriggers"))
        self.tabla.verticalHeader().setVisible(False)
        filas_alternas(self.tabla)
        modo = buscar_enum(QHeaderView, "ResizeToContents")
        if modo is not None:
            self.tabla.horizontalHeader().setSectionResizeMode(modo)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.tabla.setMinimumHeight(160)
        self.tabla.setMaximumHeight(260)
        self.tabla.itemSelectionChanged.connect(self._al_elegir)
        self.tabla.doubleClicked.connect(lambda *_: self._pedir(self.pedirEditar))
        self.tabla.setAccessibleName("Catálogo de bombas")
        # de entrada, por modelo de la A a la Z (sin esto Qt empezaba al revés)
        self.tabla.setSortingEnabled(True)
        self.tabla.sortByColumn(0, qt("AscendingOrder"))
        v.addWidget(self.tabla)

        from .dock_resultados import GraficoBomba

        self.grafico = GraficoBomba()
        self.grafico.setMinimumHeight(180)
        v.addWidget(self.grafico)
        self.lbl_ficha = QLabel()
        self.lbl_ficha.setWordWrap(True)
        self.lbl_ficha.setStyleSheet(estilo.css("secundario"))
        v.addWidget(self.lbl_ficha)

        botones = (
            ("btn_nueva", "Nueva…", "Teclea una curva de su ficha técnica y la guarda como suya.",
             lambda: self.pedirNueva.emit()),
            ("btn_editar", "Editar…", "Abre la curva en la ventana de la ficha técnica. Las de "
             "fábrica no se editan: se duplican como suyas.",
             lambda: self._pedir(self.pedirEditar)),
            ("btn_duplicar", "Duplicar", "Una copia suya con otro nombre, para modificarla "
             "(recortar el impulsor, otra frecuencia, otra ficha).",
             lambda: self._pedir(self.pedirDuplicar)),
            ("btn_quitar", "Quitar", "Borra una bomba suya del catálogo. Las de fábrica no se "
             "pueden quitar.", lambda: self._pedir(self.pedirQuitar)),
            ("btn_usar", "Usar al dibujar", "Pone esta curva en Elementos ▸ Bomba: la llevará la "
             "próxima bomba que dibuje.", lambda: self._pedir(self.pedirUsar)),
            ("btn_importar", "Importar CSV…", "Curvas de otros fabricantes: modelo, q_ls, h_m y, "
             "si las hay, eficiencia, kw y marca. Una fila por punto.",
             lambda: self.pedirImportar.emit()),
            ("btn_exportar", "Exportar CSV…", "Sus bombas en el mismo formato que se importa: "
             "para editarlas en una hoja de cálculo y volver a importarlas.",
             lambda: self.pedirExportar.emit()),
        )
        rejilla = QHBoxLayout()
        rejilla2 = QHBoxLayout()
        for i, (nombre, texto, ayuda, accion) in enumerate(botones):
            b = QPushButton(texto)
            b.setToolTip(ayuda)
            b.clicked.connect(accion)
            setattr(self, nombre, b)
            (rejilla if i < 4 else rejilla2).addWidget(b)
        v.addLayout(rejilla)
        v.addLayout(rejilla2)
        self._al_elegir()

    # --- datos -------------------------------------------------------------

    def poner(self, curvas, elegir: str = "") -> None:
        """Las curvas del catálogo (suyas primero); `elegir` deja esa seleccionada."""
        self._curvas = sorted(list(curvas or []),
                              key=lambda c: (c.de_fabrica, (c.nombre or "").lower()))
        self._poner_marcas()
        self._llenar(elegir=elegir)

    def _poner_marcas(self) -> None:
        """El desplegable de marcas, con cuántas hay de cada una; conserva la elegida."""
        actual = self.cmb_marca.currentData() or ""
        cuentas = {}
        for c in self._curvas:
            m = marca(c)
            cuentas[m] = cuentas.get(m, 0) + 1
        self.cmb_marca.blockSignals(True)
        self.cmb_marca.clear()
        self.cmb_marca.addItem(TODAS, "")
        for m in sorted(cuentas, key=str.lower):
            self.cmb_marca.addItem(f"{m} ({cuentas[m]})", m)
        i = self.cmb_marca.findData(actual) if actual else 0
        self.cmb_marca.setCurrentIndex(max(i, 0))
        self.cmb_marca.blockSignals(False)

    def elegir_marca(self, nombre: str) -> None:
        i = self.cmb_marca.findData(nombre)
        if i >= 0:
            self.cmb_marca.setCurrentIndex(i)

    def _llenar(self, *_a, elegir: str = "") -> None:
        actual = elegir or self.elegida_nombre()
        filtro = self.txt_filtro.text().strip()
        solo = self.cmb_marca.currentData() or ""
        visibles = [c for c in self._curvas
                    if coincide(c, filtro) and (not solo or marca(c) == solo)]
        self.tabla.setSortingEnabled(False)
        self.tabla.setRowCount(len(visibles))
        for r, c in enumerate(visibles):
            for k, valor in enumerate(fila(c)):
                if isinstance(valor, (int, float)) and k >= PRIMERA_NUMERICA:
                    item = _Numero(f"{valor:g}")
                    item.setData(ROL_DATOS, float(valor))
                    item.setTextAlignment(qt("AlignRight") | qt("AlignVCenter"))
                else:
                    item = QTableWidgetItem("" if valor is None else str(valor))
                if k == 0:
                    item.setData(ROL_DATOS, c.nombre)
                    if c.ficha:
                        item.setToolTip(c.ficha)
                self.tabla.setItem(r, k, item)
        self.tabla.setSortingEnabled(True)
        # al reactivar el orden la tabla se reordena: la fila se busca después
        fila_actual = -1
        for r in range(self.tabla.rowCount()):
            item = self.tabla.item(r, 0)
            if item is not None and item.data(ROL_DATOS) == actual:
                fila_actual = r
                break
        suyas = sum(1 for c in self._curvas if not c.de_fabrica)
        self.lbl_cuenta.setText(tr("{len_visibles} de {len_self__curvas} · {suyas} suya(s)").format(len_visibles=len(visibles), len_self__curvas=len(self._curvas), suyas=suyas))
        if fila_actual >= 0:
            self.tabla.selectRow(fila_actual)
        self._al_elegir()

    def elegida(self):
        filas = self.tabla.selectionModel().selectedRows() if self.tabla.selectionModel() else []
        if not filas:
            return None
        item = self.tabla.item(filas[0].row(), 0)
        nombre = item.data(ROL_DATOS) if item is not None else None
        for c in self._curvas:
            if c.nombre == nombre:
                return c
        return None

    def elegida_nombre(self) -> str:
        c = self.elegida()
        return c.nombre if c is not None else ""

    def _pedir(self, senal) -> None:
        c = self.elegida()
        if c is not None:
            senal.emit(c.nombre)

    def _al_elegir(self) -> None:
        c = self.elegida()
        hay = c is not None
        suya = hay and not c.de_fabrica
        self.btn_editar.setEnabled(hay)
        self.btn_editar.setText(tr("Editar…") if (suya or not hay) else tr("Editar una copia…"))
        self.btn_duplicar.setEnabled(hay)
        self.btn_quitar.setEnabled(suya)
        self.btn_usar.setEnabled(hay)
        self.btn_exportar.setEnabled(any(not x.de_fabrica for x in self._curvas))
        if not hay:
            self.grafico.poner()
            self.lbl_ficha.setText(tr("Elija una bomba para ver su curva."))
            return
        pts = [(q * 1000.0, h) for q, h in sorted(c.puntos)]
        self.grafico.poner([(c.nombre, pts)])
        ficha = c.ficha or c.nombre
        partes = [ficha]
        # lo que la ficha ya dice no se repite
        if c.potencia_kw and "kw" not in ficha.lower():
            partes.append(f"motor {c.potencia_kw:g} kW")
        if c.rendimiento_max and "η" not in ficha:
            partes.append(tr("η máx {c_rendimiento_max:.0f} %").format(c_rendimiento_max=c.rendimiento_max * 100))
        partes.append("viene con el plugin (" + c.fuente + ")" if c.de_fabrica
                      else tr("guardada en su perfil de QGIS"))
        if not c.npshr:
            partes.append(tr("sin NPSH requerido"))
        self.lbl_ficha.setText(" · ".join(partes))
