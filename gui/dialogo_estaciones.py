"""Ventanas de la biblioteca de estaciones de CLIMWAT y de la comparación de fuentes.

El cálculo está en `core.estaciones`; aquí solo se elige y se pinta.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import Callable, List, Optional

from qgis.PyQt.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import buscar_enum, qt
from ..core import clima_importar as ci
from ..core import estaciones as est
from ..core import eto as eto_mod
from . import estilo
from ..core.i18n import tr

CLAVE_CARPETA = "agroft_hidraulica/carpeta_climwat"


def carpeta_guardada() -> str:
    try:
        from qgis.core import QgsSettings

        return str(QgsSettings().value(CLAVE_CARPETA, "") or "")
    except Exception:  # noqa: BLE001 - sin QGIS, sin preferencia
        return ""


def guardar_carpeta(ruta: str) -> None:
    try:
        from qgis.core import QgsSettings

        QgsSettings().setValue(CLAVE_CARPETA, ruta)
    except Exception:  # noqa: BLE001
        silenciado()
        pass


def _item(texto) -> QTableWidgetItem:
    item = QTableWidgetItem("" if texto is None else str(texto))
    no_editable = buscar_enum(type(item.flags()), "ItemIsEditable")
    try:
        if no_editable is not None:
            item.setFlags(item.flags() & ~no_editable)
    except TypeError:
        pass
    return item


def _ajustar(tabla: QTableWidget) -> None:
    try:
        tabla.resizeColumnsToContents()
        tabla.horizontalHeader().setStretchLastSection(True)
    except (AttributeError, RuntimeError):
        pass


class DialogoEstaciones(QDialog):
    """Elegir una estación de la carpeta de CLIMWAT, la más cercana primero."""

    def __init__(self, padre, latitud: float, longitud: float, altitud: Optional[float],
                 carpeta: str = "", ver_en_mapa: Optional[Callable] = None):
        super().__init__(padre)
        self.setWindowTitle(tr("Estaciones de CLIMWAT"))
        self.setMinimumSize(720, 420)
        self.latitud, self.longitud, self.altitud = latitud, longitud, altitud
        self.ver_en_mapa = ver_en_mapa
        self.estaciones: List[est.Estacion] = []
        v = QVBoxLayout(self)
        fila = QHBoxLayout()
        self.lbl_carpeta = QLabel()
        self.lbl_carpeta.setWordWrap(True)
        fila.addWidget(self.lbl_carpeta, 1)
        b = QPushButton(tr("Cambiar carpeta…"))
        b.setToolTip(tr("La carpeta donde guarda los .pen (o .pem) y .cli (o .cro) que "
                     "exporta CLIMWAT. Se recuerda para los demás proyectos."))
        b.clicked.connect(self.elegir_carpeta)
        fila.addWidget(b)
        v.addLayout(fila)
        self.tabla = QTableWidget(0, 7)
        self.tabla.setHorizontalHeaderLabels(
            [tr("Estación"), tr("Distancia (km)"), tr("Altitud (m)"), tr("Desnivel (m)"), tr("Latitud"),
             tr("Longitud"), "De"])
        seleccion = buscar_enum(QTableWidget, "SelectRows")
        if seleccion is not None:
            self.tabla.setSelectionBehavior(seleccion)
        self.tabla.cellDoubleClicked.connect(lambda *_a: self.accept())
        v.addWidget(self.tabla, 1)
        self.lbl_nota = QLabel()
        self.lbl_nota.setWordWrap(True)
        self.lbl_nota.setStyleSheet(estilo.css("secundario"))
        v.addWidget(self.lbl_nota)
        botones = QHBoxLayout()
        if ver_en_mapa is not None:
            b_mapa = QPushButton(tr("Ver en el mapa"))
            b_mapa.setToolTip(tr("Añade una capa de puntos con las estaciones de la carpeta."))
            b_mapa.clicked.connect(lambda: self.ver_en_mapa(self.estaciones))
            botones.addWidget(b_mapa)
        botones.addStretch(1)
        b_ok = QPushButton(tr("Usar esta estación"))
        b_ok.setDefault(True)
        b_ok.clicked.connect(self.accept)
        botones.addWidget(b_ok)
        b_no = QPushButton(tr("Cancelar"))
        b_no.clicked.connect(self.reject)
        botones.addWidget(b_no)
        v.addLayout(botones)
        self.cargar(carpeta)

    def elegir_carpeta(self) -> None:
        ruta = QFileDialog.getExistingDirectory(self, tr("Carpeta de las estaciones de CLIMWAT"),
                                                self.carpeta or "")
        if ruta:
            guardar_carpeta(ruta)
            self.cargar(ruta)

    def cargar(self, carpeta: str) -> None:
        self.carpeta = carpeta or ""
        self.estaciones = est.ordenar(est.biblioteca(self.carpeta), self.latitud,
                                      self.longitud, self.altitud)
        del_plugin = sum(1 for e in self.estaciones if e.origen == "plugin")
        suyas = len(self.estaciones) - del_plugin
        texto = tr("{del_plugin} estaciones de Perú que trae el plugin").format(del_plugin=del_plugin)
        if self.carpeta:
            texto += tr(" y {suyas} de {carpeta}").format(suyas=suyas, carpeta=self.carpeta)
        else:
            texto += ". Puede añadir las suyas (de cualquier país) con «Cambiar carpeta…»"
        self.lbl_carpeta.setText(texto + ".")
        self.tabla.setRowCount(len(self.estaciones))
        for fila, e in enumerate(self.estaciones):
            nombre = e.nombre + ("" if e.tiene_lluvia else "  (sin .cli)")
            if e.dudas:
                nombre += "  (datos dudosos)"
            datos = (nombre,
                     "" if e.distancia_km is None else f"{e.distancia_km:.1f}",
                     "" if e.altitud is None else f"{e.altitud:.0f}",
                     "" if e.desnivel_m is None else f"{e.desnivel_m:+.0f}",
                     "" if e.latitud is None else f"{e.latitud:.2f}",
                     "" if e.longitud is None else f"{e.longitud:.2f}",
                     "plugin" if e.origen == "plugin" else "su carpeta")
            for c, texto in enumerate(datos):
                item = _item(texto)
                if e.dudas:
                    item.setToolTip(" ".join(e.dudas))
                self.tabla.setItem(fila, c, item)
        if self.estaciones:
            self.tabla.selectRow(0)
        _ajustar(self.tabla)
        self.lbl_nota.setText(
            tr("Ordenadas por distancia a {latitud:.3f}, {longitud:.3f}. Con relieve fuerte importa tanto el desnivel como la distancia: una estación cercana pero 500 m más arriba puede representar peor el sitio que otra algo más lejana.").format(latitud=self.latitud, longitud=self.longitud))

    def estacion(self) -> Optional[est.Estacion]:
        fila = self.tabla.currentRow()
        if 0 <= fila < len(self.estaciones):
            return self.estaciones[fila]
        return None


class DialogoComparar(QDialog):
    """La ETo y la lluvia de varias fuentes, mes a mes, con el mismo método."""

    def __init__(self, padre, metodo: str, latitud: float, altitud: float,
                 actual: Optional[ci.TablaClima] = None):
        super().__init__(padre)
        self.setWindowTitle(tr("Comparar fuentes de clima"))
        self.setMinimumSize(900, 560)
        self.metodo, self.latitud, self.altitud = metodo, latitud, altitud
        self.fuentes: List[est.Fuente] = []
        #: los botones de añadir los conecta quien abre la ventana
        v = QVBoxLayout(self)
        nota = QLabel(
            tr("La ETo de cada fuente se calcula con el método de la pestaña Clima y con la "
            "latitud y la altitud del sitio, para que las diferencias sean de los datos y "
            "no del cálculo. Si a una fuente le faltan datos para ese método, se usa la ETo "
            "que traiga."))
        nota.setWordWrap(True)
        v.addWidget(nota)
        self.botones_anadir = QHBoxLayout()
        v.addLayout(self.botones_anadir)
        self.tabla = QTableWidget(14, 0)
        self.tabla.setVerticalHeaderLabels(list(eto_mod.MESES) + ["Media / total", "Cálculo de ETo"])
        barra = qt("ScrollBarAsNeeded")
        if barra is not None:
            self.tabla.setHorizontalScrollBarPolicy(barra)
        v.addWidget(self.tabla, 1)
        self.lbl_resumen = QLabel()
        self.lbl_resumen.setWordWrap(True)
        self.lbl_resumen.setStyleSheet(estilo.css("aviso"))
        v.addWidget(self.lbl_resumen)
        fila = QHBoxLayout()
        fila.addStretch(1)
        self.b_usar = QPushButton(tr("Usar la fuente elegida"))
        self.b_usar.setToolTip(tr("Lleva a la pestaña Clima los datos de la columna elegida."))
        self.b_usar.clicked.connect(self.accept)
        fila.addWidget(self.b_usar)
        b_cerrar = QPushButton(tr("Cerrar"))
        b_cerrar.clicked.connect(self.reject)
        fila.addWidget(b_cerrar)
        v.addLayout(fila)
        if actual is not None and actual.valores:
            self.anadir("Tabla actual", actual)

    def boton(self, texto: str, accion: Callable[[], None], ayuda: str = "") -> QPushButton:
        b = QPushButton(texto)
        if ayuda:
            b.setToolTip(ayuda)
        b.clicked.connect(lambda: accion())
        self.botones_anadir.addWidget(b)
        return b

    def terminar_botones(self) -> None:
        self.botones_anadir.addStretch(1)

    def anadir(self, nombre: str, tabla: ci.TablaClima) -> est.Fuente:
        f = est.fuente(nombre, tabla, self.metodo, self.latitud, self.altitud)
        self.fuentes = [x for x in self.fuentes if x.nombre != nombre] + [f]
        self._pintar()
        return f

    def _pintar(self) -> None:
        self.tabla.setColumnCount(2 * len(self.fuentes))
        titulos = []
        for f in self.fuentes:
            titulos += [f"{f.nombre}\nETo (mm/d)", tr("{f_nombre}\nLluvia (mm/mes)").format(f_nombre=f.nombre)]
        self.tabla.setHorizontalHeaderLabels(titulos)
        for k, f in enumerate(self.fuentes):
            ce, cl = 2 * k, 2 * k + 1
            for i in range(12):
                e, ll = f.eto[i], f.lluvia[i]
                self.tabla.setItem(i, ce, _item("" if e is None else f"{e:.2f}"))
                self.tabla.setItem(i, cl, _item("" if ll is None else f"{ll:.1f}"))
            m, t = f.media_eto(), f.lluvia_anual()
            self.tabla.setItem(12, ce, _item("" if m is None else f"{m:.2f}"))
            self.tabla.setItem(12, cl, _item("" if t is None else f"{t:.0f}"))
            self.tabla.setItem(13, ce, _item(f.como))
            self.tabla.setItem(13, cl, _item(""))
        _ajustar(self.tabla)
        self.lbl_resumen.setText(" ".join(est.resumen(self.fuentes)))

    def elegida(self) -> Optional[est.Fuente]:
        c = self.tabla.currentColumn()
        if c < 0 or not self.fuentes:
            return None
        return self.fuentes[min(c // 2, len(self.fuentes) - 1)]
