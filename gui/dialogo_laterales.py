"""Cambiar el diámetro de los laterales ya dibujados.

Se elige a qué laterales se aplica (este, los de su subunidad, o todos los de
la red con la misma tubería) y el material; la tabla compara todos los
diámetros de ese material para esos laterales: cuántos cumplen, cuánto pierde
el peor, contra cuánto se le admite y hasta qué largo llegaría. Se elige una
fila y se aplica. El cálculo está en `core.laterales`.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core import laterales as lat_mod
from ..core.catalogo import CatalogoTuberias, Tuberia
from ..core.red import ParametrosProyecto, Red
from . import estilo
from ..core.i18n import tr

COLUMNAS = ("Tubería", "Ø int. (mm)", "PN (bar)", "Cumplen", "v máx. (m/s)",
            "hf peor (m)", "ΔH peor / admisible (m)", "Largo máx. (m)")
CONEXIONES = (("in_line", "Integrado en la línea (gotero cilíndrico o plano)"),
              ("on_line", "Insertado sobre la tubería"),
              ("grande", "Gran caudal o con portagoma"))


class DialogoLaterales(QDialog):

    def __init__(self, padre, red: Red, id_tramo: str, catalogo: CatalogoTuberias,
                 parametros: ParametrosProyecto, conexion: str = "on_line",
                 material: str = ""):
        super().__init__(padre)
        self.setWindowTitle(tr("Cambiar el diámetro de los laterales"))
        self.setMinimumSize(900, 520)
        self.red = red
        self.id_tramo = id_tramo
        self.catalogo = catalogo
        self.parametros = parametros
        self.todos = lat_mod.laterales_de(red)
        self.laterales: List[lat_mod.LateralDibujado] = []
        self.evaluaciones: List[lat_mod.Evaluacion] = []

        v = QVBoxLayout(self)
        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        v.addWidget(self.lbl_info)
        f = QFormLayout()
        self.cmb_alcance = QComboBox()
        f.addRow(tr("Aplicar a:"), self.cmb_alcance)
        h = QHBoxLayout()
        self.cmb_material = QComboBox()
        for m in catalogo.materiales():
            self.cmb_material.addItem(m)
        self.cmb_pn = QComboBox()
        h.addWidget(self.cmb_material, 1)
        h.addWidget(QLabel("PN"))
        h.addWidget(self.cmb_pn)
        f.addRow(tr("Material:"), h)
        self.cmb_conexion = QComboBox()
        for clave, texto in CONEXIONES:
            self.cmb_conexion.addItem(texto, clave)
        self.cmb_conexion.setCurrentIndex(max(0, self.cmb_conexion.findData(conexion)))
        self.cmb_conexion.setToolTip(
            tr("Lo que estorba el emisor dentro del tubo, como metros de tubería "
            "equivalentes. En una línea de goteo con goteros integrados (Hydro PC, "
            "por ejemplo) es la primera."))
        f.addRow(tr("Conexión del emisor:"), self.cmb_conexion)
        v.addLayout(f)

        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(list(COLUMNAS))
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.setSelectionBehavior(buscar_enum(QAbstractItemView, "SelectRows"))
        self.tabla.setSelectionMode(buscar_enum(QAbstractItemView, "SingleSelection"))
        self.tabla.setEditTriggers(buscar_enum(QAbstractItemView, "NoEditTriggers"))
        v.addWidget(self.tabla, 1)
        self.lbl_elegida = QLabel()
        self.lbl_elegida.setWordWrap(True)
        v.addWidget(self.lbl_elegida)
        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel"))
        self.btn_ok = caja.button(buscar_enum(QDialogButtonBox, "Ok"))
        self.btn_ok.setText(tr("Aplicar a los laterales"))
        caja.accepted.connect(self.accept)
        caja.rejected.connect(self.reject)
        v.addWidget(caja)

        propio, _error = lat_mod.alcance(red, id_tramo, lat_mod.LATERAL, self.todos)
        self.propio = propio[0] if propio else None
        self._llenar_alcances()
        actual = self.propio.tuberia if self.propio else None
        material = (actual.material if actual else "") or material
        if material:
            self.cmb_material.setCurrentText(material)
        self._llenar_pn(actual.pn_bar if actual and actual.material == material else None)

        self.cmb_alcance.currentIndexChanged.connect(lambda _i: self.refrescar())
        self.cmb_material.currentIndexChanged.connect(lambda _i: (self._llenar_pn(), self.refrescar()))
        self.cmb_pn.currentIndexChanged.connect(lambda _i: self.refrescar())
        self.cmb_conexion.currentIndexChanged.connect(lambda _i: self.refrescar())
        self.tabla.itemSelectionChanged.connect(self._al_elegir)
        self.refrescar()

    # ------------------------------------------------------------------

    def _llenar_alcances(self):
        p = self.propio
        self.cmb_alcance.clear()
        if p is None:
            return
        de_su = [x for x in self.todos if x.subunidad == p.subunidad]
        iguales = lat_mod.alcance(self.red, self.id_tramo, lat_mod.IGUALES, self.todos)[0]
        nombre = p.tuberia.etiqueta() if p.tuberia else "sin tubería"
        self.cmb_alcance.addItem(tr("Este lateral ({p_longitud:.0f} m, {p_n_emisores} emisores)").format(p_longitud=p.longitud, p_n_emisores=p.n_emisores),
                                 lat_mod.LATERAL)
        self.cmb_alcance.addItem(tr("Todos los laterales de la subunidad {p_subunidad} ({len_de_su})").format(p_subunidad=p.subunidad, len_de_su=len(de_su)), lat_mod.SUBUNIDAD)
        self.cmb_alcance.addItem(tr("Todos los laterales de la red con {nombre} ({len_iguales})").format(nombre=nombre, len_iguales=len(iguales)),
                                 lat_mod.IGUALES)

    def _llenar_pn(self, preferida=None):
        self.cmb_pn.blockSignals(True)
        self.cmb_pn.clear()
        self.cmb_pn.addItem("todas", None)
        for pn in self.catalogo.presiones(self.cmb_material.currentText()):
            self.cmb_pn.addItem(f"{pn:g}", pn)
        i = self.cmb_pn.findData(preferida) if preferida is not None else 0
        self.cmb_pn.setCurrentIndex(max(0, i))
        self.cmb_pn.blockSignals(False)

    def conexion(self) -> str:
        return self.cmb_conexion.currentData() or "on_line"

    def modo(self) -> str:
        return self.cmb_alcance.currentData() or lat_mod.LATERAL

    def candidatas(self) -> List[Tuberia]:
        return self.catalogo.filtrar(self.cmb_material.currentText() or None,
                                     self.cmb_pn.currentData())

    def refrescar(self):
        if self.propio is None:
            self.lbl_info.setText(tr("El tramo elegido no es de un lateral."))
            self.btn_ok.setEnabled(False)
            return
        self.laterales, _e = lat_mod.alcance(self.red, self.id_tramo, self.modo(), self.todos)
        largos = [x.longitud for x in self.laterales]
        emisor = self.propio.emisor.nombre if self.propio.emisor else "sin emisores"
        self.lbl_info.setText(
            tr("{len_self_laterales} lateral(es), de {min_largos:.0f} a {max_largos:.0f} m; emisor {emisor}. Tubería actual del lateral elegido: {propio_tuberia_eti}.").format(len_self_laterales=len(self.laterales), min_largos=min(largos), max_largos=max(largos), emisor=emisor, propio_tuberia_eti=self.propio.tuberia.etiqueta() if self.propio.tuberia else 'ninguna')
        )
        anterior = self.elegida()
        self.evaluaciones = lat_mod.comparar(self.laterales, self.candidatas(),
                                             self.parametros, self.conexion())
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(len(self.evaluaciones))
        actual = lat_mod._clave(self.propio.tuberia)
        fila_elegir = -1
        for i, ev in enumerate(self.evaluaciones):
            t = ev.tuberia
            r = ev.peor
            marca = "  (actual)" if lat_mod._clave(t) == actual else ""
            valores = (
                t.etiqueta() + marca, f"{t.di_mm:.1f}", f"{t.pn_bar:g}",
                tr("{ev_cumplen} de {ev_total}").format(ev_cumplen=ev.cumplen, ev_total=ev.total), f"{ev.velocidad_max:.2f}",
                "" if r is None else f"{r.hf:.2f}",
                "" if r is None else f"{r.dh_total:.2f} / {r.dh_admisible:.2f}",
                "" if ev.largo_maximo is None else f"{ev.largo_maximo:.0f}",
            )
            color = estilo.color("ok" if ev.todos_cumplen else "aviso")
            for c, texto in enumerate(valores):
                item = QTableWidgetItem(texto)
                if c == 3:
                    item.setForeground(QColor(color))
                self.tabla.setItem(i, c, item)
            if anterior is not None and lat_mod._clave(t) == lat_mod._clave(anterior):
                fila_elegir = i
        self.tabla.blockSignals(False)
        self.tabla.resizeColumnsToContents()
        if fila_elegir < 0:
            # la primera que cumple con todos: el menor diámetro suficiente
            fila_elegir = next((i for i, ev in enumerate(self.evaluaciones)
                                if ev.todos_cumplen), -1)
        if fila_elegir >= 0:
            self.tabla.selectRow(fila_elegir)
        self._al_elegir()

    def elegida(self) -> Optional[Tuberia]:
        filas = {i.row() for i in self.tabla.selectedIndexes()} if self.tabla.rowCount() else set()
        if not filas:
            return None
        i = min(filas)
        return self.evaluaciones[i].tuberia if 0 <= i < len(self.evaluaciones) else None

    def elegir(self, tuberia: Tuberia) -> bool:
        for i, ev in enumerate(self.evaluaciones):
            if lat_mod._clave(ev.tuberia) == lat_mod._clave(tuberia):
                self.tabla.selectRow(i)
                self._al_elegir()
                return True
        return False

    def evaluacion(self) -> Optional[lat_mod.Evaluacion]:
        t = self.elegida()
        return next((ev for ev in self.evaluaciones
                     if lat_mod._clave(ev.tuberia) == lat_mod._clave(t)), None) if t else None

    def _al_elegir(self):
        ev = self.evaluacion()
        if ev is None:
            self.lbl_elegida.setText(tr("Elija una tubería de la tabla."))
            self.lbl_elegida.setStyleSheet(estilo.css("secundario"))
            self.btn_ok.setEnabled(False)
            return
        n = len(self.cambios())
        texto = (tr("{ev_tuberia_etiquet}: cumplen {ev_cumplen} de {ev_total} laterales. Cambian {n} tramo(s).").format(ev_tuberia_etiquet=ev.tuberia.etiqueta(), ev_cumplen=ev.cumplen, ev_total=ev.total, n=n))
        if ev.mensajes and not ev.todos_cumplen:
            texto += tr(" El peor (entra en {ev_peor_entrada}): ").format(ev_peor_entrada=ev.peor_entrada) + " ".join(ev.mensajes)
        self.lbl_elegida.setText(texto)
        self.lbl_elegida.setStyleSheet(estilo.css("ok" if ev.todos_cumplen else "aviso"))
        self.btn_ok.setEnabled(n > 0)

    def cambios(self) -> Dict[str, Tuberia]:
        t = self.elegida()
        return lat_mod.cambios(self.laterales, t) if t is not None else {}
