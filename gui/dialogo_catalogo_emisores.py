"""Añadir, modificar y quitar emisores del catálogo del proyecto.

Cada emisor tiene su ley de caudal de dos formas, que pueden convivir:

* la **ecuación** q = k·H^x, que se escribe tal como viene en la ficha
  («q = 0.68·H^0.5», «2,1*P^0,48») y en sus unidades (bar, kPa, psi; L/s,
  m3/h), y el diálogo la pasa a L/h y m.c.a., que son las del plugin;
* la **curva del fabricante**, la tabla presión-caudal medida. Si está, manda
  ella; si no, la ecuación. De la curva se puede sacar la ecuación por
  mínimos cuadrados.

El catálogo editado se guarda en el proyecto. Renombrar un emisor renombra
también los emisores dibujados que lo usan (eso lo hace el plugin al cerrar);
quitar uno que está en uso no se deja: primero hay que cambiarlo en el mapa.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Dict, List, Optional

from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum
from ..core.catalogo import (
    UNIDADES_CAUDAL,
    UNIDADES_PRESION,
    CatalogoEmisores,
    Emisor,
    ajustar_ecuacion,
    k_en_unidades_del_plugin,
    leer_curva,
    leer_ecuacion,
    normalizar_curva,
    normalizar_separaciones,
    problemas_emisor,
    texto_ecuacion,
)
from . import estilo
from .dialogo_curva_emisor import TOLERANCIA_REGULACION, GraficoCurva
from ..core.i18n import tr

TIPOS = ("gotero", "microaspersor", "aspersor")
DATOS, CURVA = "datos", "curva"


def _spin(minimo, maximo, decimales, sufijo="", paso=0.1):
    w = QDoubleSpinBox()
    w.setRange(minimo, maximo)
    w.setDecimals(decimales)
    w.setSingleStep(paso)
    if sufijo:
        w.setSuffix(" " + sufijo)
    return w


def nombre_libre(base: str, usados) -> str:
    usados = set(usados)
    if base not in usados:
        return base
    i = 2
    while f"{base} ({i})" in usados:
        i += 1
    return f"{base} ({i})"


def emisor_nuevo(usados=()) -> Emisor:
    """Un gotero turbulento de 2 L/h a 10 m: algo razonable para empezar."""
    return Emisor(
        nombre=nombre_libre("Emisor nuevo", usados),
        tipo="gotero",
        k=round(2.0 / 10.0 ** 0.5, 4),
        x=0.5,
        q_nom_lh=2.0,
        p_nom_mca=10.0,
        p_min_mca=5.0,
        p_max_mca=25.0,
        cv=0.05,
    )


class DialogoCatalogoEmisores(QDialog):
    """La lista de emisores a la izquierda y el emisor elegido a la derecha."""

    def __init__(self, padre, catalogo: CatalogoEmisores, nombre_inicial: str = "",
                 pestana: str = DATOS, en_uso: Optional[Dict[str, int]] = None):
        super().__init__(padre)
        self.setWindowTitle(tr("Catálogo de emisores"))
        self.setMinimumSize(860, 600)
        self.catalogo = catalogo
        self.en_uso = dict(en_uso or {})
        self.emisores: List[Emisor] = list(catalogo.emisores)
        #: nombre con que llegó cada emisor (None si es nuevo): para renombrar
        self._origen: List[Optional[str]] = [e.nombre for e in self.emisores]
        self.quitados: List[str] = []
        self._i = -1
        self._cargando = False

        raiz = QHBoxLayout(self)
        # --- lista -------------------------------------------------------
        izq = QVBoxLayout()
        self.lista = QListWidget()
        self.lista.setMinimumWidth(230)
        izq.addWidget(self.lista, 1)
        fila = QHBoxLayout()
        self.btn_nuevo = QPushButton(tr("Nuevo"))
        self.btn_duplicar = QPushButton(tr("Duplicar"))
        self.btn_quitar = QPushButton(tr("Quitar"))
        self.btn_nuevo.setToolTip(tr("Añade un emisor con datos de partida para cambiar."))
        self.btn_duplicar.setToolTip(tr("Copia el emisor elegido: lo más rápido para otra boquilla."))
        for b in (self.btn_nuevo, self.btn_duplicar, self.btn_quitar):
            fila.addWidget(b)
        izq.addLayout(fila)
        raiz.addLayout(izq)

        # --- emisor ------------------------------------------------------
        der = QVBoxLayout()
        self.pestanas = QTabWidget()
        self.pestanas.addTab(self._pagina_datos(), tr("Datos y ecuación"))
        self.pestanas.addTab(self._pagina_curva(), tr("Curva del fabricante"))
        der.addWidget(self.pestanas, 3)
        self.grafico = GraficoCurva()
        der.addWidget(self.grafico, 2)
        leyenda = QLabel(
            tr("<span style=\"color:{estilo_color_bomba}\">━ curva del fabricante</span> &nbsp; <span style=\"color:{estilo_color_siste}\">╌ ecuación k·H^x</span> &nbsp; <span style=\"color:{estilo_color_ok}\">▮ banda de presión</span>").format(estilo_color_bomba=estilo.color("bomba"), estilo_color_siste=estilo.color("sistema"), estilo_color_ok=estilo.color("ok"))
        )
        der.addWidget(leyenda)
        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        der.addWidget(self.lbl_info)
        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel")
        )
        caja.button(buscar_enum(QDialogButtonBox, "Ok")).setText(tr("Guardar en el proyecto"))
        caja.accepted.connect(self._aceptar)
        caja.rejected.connect(self.reject)
        der.addWidget(caja)
        raiz.addLayout(der, 1)

        self._rellenar_lista()
        self.lista.currentRowChanged.connect(self._al_elegir)
        self.btn_nuevo.clicked.connect(lambda: self.nuevo())
        self.btn_duplicar.clicked.connect(lambda: self.duplicar())
        self.btn_quitar.clicked.connect(lambda: self.quitar())
        i = next((k for k, e in enumerate(self.emisores) if e.nombre == nombre_inicial), 0)
        if self.emisores:
            self.lista.setCurrentRow(i)
            self._al_elegir(i)
        self.pestanas.setCurrentIndex(1 if pestana == CURVA else 0)

    # ------------------------------------------------------------------
    # páginas
    # ------------------------------------------------------------------

    def _pagina_datos(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        f = QFormLayout()
        self.txt_nombre = QLineEdit()
        f.addRow(tr("Nombre:"), self.txt_nombre)
        self.cmb_tipo = QComboBox()
        for t in TIPOS:
            self.cmb_tipo.addItem(t)
        f.addRow(tr("Tipo:"), self.cmb_tipo)
        self.spn_q_nom = _spin(0.001, 1e6, 3, "L/h", 0.1)
        f.addRow(tr("Caudal nominal:"), self.spn_q_nom)
        h = QHBoxLayout()
        self.spn_p_min = _spin(0.0, 500.0, 2, "m", 0.5)
        self.spn_p_nom = _spin(0.01, 500.0, 2, "m", 0.5)
        self.spn_p_max = _spin(0.0, 500.0, 2, "m", 0.5)
        for etiqueta, spn in (("mín.", self.spn_p_min), ("nominal", self.spn_p_nom),
                              ("máx.", self.spn_p_max)):
            h.addWidget(QLabel(etiqueta))
            h.addWidget(spn)
        f.addRow(tr("Presión:"), h)
        h = QHBoxLayout()
        self.spn_radio = _spin(0.0, 100.0, 2, "m", 0.5)
        self.spn_cv = _spin(0.0, 0.5, 3, "", 0.01)
        self.spn_costo = _spin(0.0, 1e6, 2, "", 0.1)
        for etiqueta, spn in (("radio de mojado", self.spn_radio), ("CV", self.spn_cv),
                              ("costo", self.spn_costo)):
            h.addWidget(QLabel(etiqueta))
            h.addWidget(spn)
        f.addRow(h)
        self.txt_separaciones = QLineEdit()
        self.txt_separaciones.setPlaceholderText(tr("0.20 0.30 0.50   (vacío en un gotero de botón)"))
        self.txt_separaciones.setToolTip(
            tr("Las separaciones entre goteros, en metros, con que se fabrica la línea o la "
            "cinta. Al elegir el gotero en el diseño agronómico se toma la más cercana y "
            "de ella salen los emisores por planta."))
        f.addRow(tr("Separaciones de fábrica (m):"), self.txt_separaciones)
        v.addLayout(f)

        g = QGroupBox(tr("Ecuación del emisor  q = k·H^x"))
        fg = QFormLayout(g)
        self.txt_ecuacion = QLineEdit()
        self.txt_ecuacion.setPlaceholderText("q = 0.68·H^0.5")
        self.txt_ecuacion.setToolTip(
            tr("Escríbala como en la ficha: «q = 0.68·H^0.5», «2,1*P^0,48», "
            "«Q = 1.2·H^(0.46)», «0.95·√H». Un número solo es un autocompensante "
            "(x = 0). Elija abajo las unidades en que viene.")
        )
        fg.addRow(tr("Ecuación:"), self.txt_ecuacion)
        h = QHBoxLayout()
        self.cmb_u_caudal = QComboBox()
        self.cmb_u_caudal.addItems(list(UNIDADES_CAUDAL))
        self.cmb_u_presion = QComboBox()
        self.cmb_u_presion.addItems(list(UNIDADES_PRESION))
        h.addWidget(QLabel("q en"))
        h.addWidget(self.cmb_u_caudal)
        h.addWidget(QLabel("y H en"))
        h.addWidget(self.cmb_u_presion)
        h.addStretch(1)
        fg.addRow(tr("Unidades:"), h)
        h = QHBoxLayout()
        self.spn_k = _spin(0.000001, 1e6, 6, "", 0.01)
        self.spn_x = _spin(0.0, 1.5, 4, "", 0.01)
        h.addWidget(QLabel("k"))
        h.addWidget(self.spn_k)
        h.addWidget(QLabel("x"))
        h.addWidget(self.spn_x)
        h.addStretch(1)
        fg.addRow("En L/h y m.c.a.:", h)
        self.lbl_ecuacion = QLabel()
        self.lbl_ecuacion.setWordWrap(True)
        fg.addRow(self.lbl_ecuacion)
        h = QHBoxLayout()
        self.btn_ajustar = QPushButton(tr("Ajustar a la curva"))
        self.btn_ajustar.setToolTip(
            tr("Saca k y x de los puntos de la curva del fabricante, por mínimos "
            "cuadrados en logaritmos.")
        )
        self.btn_q_nom = QPushButton(tr("Caudal nominal con la ecuación"))
        self.btn_q_nom.setToolTip(tr("Pone como caudal nominal el que da la ecuación a la presión nominal."))
        h.addWidget(self.btn_ajustar)
        h.addWidget(self.btn_q_nom)
        h.addStretch(1)
        fg.addRow(h)
        v.addWidget(g)

        self.g_montaje = QGroupBox(tr("Montaje sobre estaca (aspersores)"))
        fm = QFormLayout(self.g_montaje)
        self.spn_altura = _spin(0.0, 10.0, 2, "m", 0.1)
        self.spn_altura.setToolTip(tr("Altura de la boquilla sobre el lateral (la de la estaca)."))
        fm.addRow(tr("Altura de la boquilla:"), self.spn_altura)
        h = QHBoxLayout()
        self.spn_tubo_l = _spin(0.0, 50.0, 2, "m", 0.1)
        self.spn_tubo_d = _spin(0.0, 100.0, 1, "mm", 0.5)
        self.spn_tubo_k = _spin(0.0, 50.0, 2, "", 0.1)
        for etiqueta, spn in (("largo", self.spn_tubo_l), ("DI", self.spn_tubo_d),
                              ("K accesorios", self.spn_tubo_k)):
            h.addWidget(QLabel(etiqueta))
            h.addWidget(spn)
        fm.addRow(tr("Microtubo:"), h)
        self.spn_tubo_k.setToolTip(tr("Suma de K de los conectores del microtubo (toma en el "
                                   "lateral, codos y conexión al aspersor)."))
        self.lbl_montaje = QLabel()
        self.lbl_montaje.setWordWrap(True)
        fm.addRow(self.lbl_montaje)
        v.addWidget(self.g_montaje)
        v.addStretch(1)
        for spn in (self.spn_altura, self.spn_tubo_l, self.spn_tubo_d, self.spn_tubo_k):
            spn.valueChanged.connect(lambda _v: self._al_cambiar())

        for spn in (self.spn_q_nom, self.spn_p_min, self.spn_p_nom, self.spn_p_max,
                    self.spn_radio, self.spn_cv, self.spn_costo):
            spn.valueChanged.connect(lambda _v: self._al_cambiar())
        self.txt_nombre.textEdited.connect(lambda _t: self._al_cambiar())
        self.txt_separaciones.textEdited.connect(lambda _t: self._al_cambiar())
        self.cmb_tipo.currentIndexChanged.connect(lambda _i: self._al_cambiar())
        self.txt_ecuacion.textEdited.connect(lambda _t: self._al_escribir_ecuacion())
        self.cmb_u_caudal.currentIndexChanged.connect(lambda _i: self._al_escribir_ecuacion())
        self.cmb_u_presion.currentIndexChanged.connect(lambda _i: self._al_escribir_ecuacion())
        self.spn_k.valueChanged.connect(lambda _v: self._al_cambiar_kx())
        self.spn_x.valueChanged.connect(lambda _v: self._al_cambiar_kx())
        self.btn_ajustar.clicked.connect(lambda: self.ajustar_a_curva())
        self.btn_q_nom.clicked.connect(lambda: self.caudal_con_ecuacion())
        return w

    def _pagina_curva(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        intro = QLabel(
            tr("La tabla presión-caudal de la ficha, de UN emisor. Con curva el cálculo "
            "usa los caudales del fabricante; sin ella, la ecuación. Al pegar, elija "
            "en qué unidades viene la tabla: se guarda en m.c.a. y L/h.")
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        h = QHBoxLayout()
        self.cmb_u_presion_curva = QComboBox()
        self.cmb_u_presion_curva.addItems(list(UNIDADES_PRESION))
        self.cmb_u_caudal_curva = QComboBox()
        self.cmb_u_caudal_curva.addItems(list(UNIDADES_CAUDAL))
        h.addWidget(QLabel(tr("Lo pegado viene en")))
        h.addWidget(self.cmb_u_presion_curva)
        h.addWidget(QLabel("y"))
        h.addWidget(self.cmb_u_caudal_curva)
        h.addStretch(1)
        v.addLayout(h)
        self.tabla = QTableWidget(0, 2)
        self.tabla.setHorizontalHeaderLabels([tr("Presión (m)"), tr("Caudal (L/h)")])
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.tabla.itemChanged.connect(lambda _i: self._al_cambiar())
        v.addWidget(self.tabla, 1)
        h = QHBoxLayout()
        for texto, accion in (
            ("Pegar", lambda: self.pegar()),
            ("Añadir fila", lambda: self._anadir_fila()),
            ("Quitar fila", lambda: self._quitar_fila()),
            ("Borrar curva", lambda: self._poner_pares(())),
        ):
            b = QPushButton(texto)
            b.clicked.connect(accion)
            h.addWidget(b)
        v.addLayout(h)
        self.btn_banda = QPushButton(tr("Usar el rango de regulación de la curva como banda de presión"))
        self.btn_banda.clicked.connect(lambda: self.usar_banda())
        v.addWidget(self.btn_banda)
        return w

    # ------------------------------------------------------------------
    # lista
    # ------------------------------------------------------------------

    @staticmethod
    def _texto_lista(e: Emisor) -> str:
        marca = " · curva" if e.tiene_curva else ""
        return f"[{e.tipo}] {e.etiqueta()}{marca}"

    def _rellenar_lista(self):
        self.lista.blockSignals(True)
        self.lista.clear()
        for e in self.emisores:
            self.lista.addItem(self._texto_lista(e))
        self.lista.blockSignals(False)

    def _al_elegir(self, i: int):
        if not (0 <= i < len(self.emisores)):
            self._i = -1
            return
        self._i = i
        self._cargar(self.emisores[i])

    def actual(self) -> Optional[Emisor]:
        return self.emisores[self._i] if 0 <= self._i < len(self.emisores) else None

    def _nombres(self, salvo: int = -1) -> List[str]:
        return [e.nombre for k, e in enumerate(self.emisores) if k != salvo]

    def _insertar(self, e: Emisor, origen=None):
        self.emisores.append(e)
        self._origen.append(origen)
        self.lista.addItem(self._texto_lista(e))
        self.lista.setCurrentRow(len(self.emisores) - 1)
        self.pestanas.setCurrentIndex(0)
        self.txt_nombre.setFocus()
        self.txt_nombre.selectAll()

    def nuevo(self) -> Emisor:
        e = emisor_nuevo(self._nombres())
        self._insertar(e)
        return e

    def duplicar(self) -> Optional[Emisor]:
        e = self.actual()
        if e is None:
            return self.nuevo()
        copia = replace(e, nombre=nombre_libre(e.nombre + " copia", self._nombres()))
        self._insertar(copia)
        return copia

    def quitar(self) -> bool:
        i = self._i
        if i < 0:
            return False
        origen = self._origen[i]
        n = self.en_uso.get(origen, 0) if origen else 0
        if n:
            self._informar(
                [tr("«{origen}» lo usan {n} emisor(es) dibujados. Cámbielos primero con «Cambiar los emisores de una subunidad» y vuelva a quitarlo.").format(origen=origen, n=n)], [])
            return False
        if len(self.emisores) <= 1:
            self._informar(["El catálogo tiene que quedarse con al menos un emisor."], [])
            return False
        if origen:
            self.quitados.append(origen)
        del self.emisores[i]
        del self._origen[i]
        self._rellenar_lista()
        nuevo = min(i, len(self.emisores) - 1)
        self.lista.setCurrentRow(nuevo)
        self._al_elegir(nuevo)
        return True

    # ------------------------------------------------------------------
    # formulario <-> emisor
    # ------------------------------------------------------------------

    def _cargar(self, e: Emisor):
        self._cargando = True
        try:
            self.txt_nombre.setText(e.nombre)
            i = self.cmb_tipo.findText(e.tipo)
            if i < 0:
                self.cmb_tipo.addItem(e.tipo)
                i = self.cmb_tipo.count() - 1
            self.cmb_tipo.setCurrentIndex(i)
            self.spn_q_nom.setValue(e.q_nom_lh)
            self.spn_p_min.setValue(e.p_min_mca)
            self.spn_p_nom.setValue(e.p_nom_mca)
            self.spn_p_max.setValue(e.p_max_mca)
            self.spn_radio.setValue(e.radio_m)
            self.spn_cv.setValue(e.cv)
            self.spn_costo.setValue(e.costo)
            self.txt_separaciones.setText(
                " ".join(f"{x:g}" for x in getattr(e, "separaciones_m", ()) or ()))
            self.spn_altura.setValue(e.altura_m)
            self.spn_tubo_l.setValue(e.tubo_largo_m)
            self.spn_tubo_d.setValue(e.tubo_di_mm)
            self.spn_tubo_k.setValue(e.tubo_k)
            self.spn_k.setValue(e.k)
            self.spn_x.setValue(e.x)
            self.cmb_u_caudal.setCurrentIndex(0)
            self.cmb_u_presion.setCurrentIndex(0)
            self.txt_ecuacion.setText(texto_ecuacion(e.k, e.x))
            self._poner_pares(e.curva, refrescar=False)
        finally:
            self._cargando = False
        self._refrescar()

    def _del_formulario(self) -> Optional[Emisor]:
        e = self.actual()
        if e is None:
            return None
        return replace(
            e,
            nombre=self.txt_nombre.text().strip(),
            tipo=self.cmb_tipo.currentText(),
            k=self.spn_k.value(),
            x=self.spn_x.value(),
            q_nom_lh=self.spn_q_nom.value(),
            p_nom_mca=self.spn_p_nom.value(),
            p_min_mca=self.spn_p_min.value(),
            p_max_mca=self.spn_p_max.value(),
            radio_m=self.spn_radio.value(),
            cv=self.spn_cv.value(),
            costo=self.spn_costo.value(),
            separaciones_m=normalizar_separaciones(self.txt_separaciones.text()),
            curva=normalizar_curva(self.pares()),
            altura_m=self.spn_altura.value(),
            tubo_largo_m=self.spn_tubo_l.value(),
            tubo_di_mm=self.spn_tubo_d.value(),
            tubo_k=self.spn_tubo_k.value(),
            referido_lateral=False,
        )

    def _al_cambiar(self):
        if self._cargando or self._i < 0:
            return
        e = self._del_formulario()
        self.emisores[self._i] = e
        item = self.lista.item(self._i)
        if item is not None:
            item.setText(self._texto_lista(e))
        self._refrescar()

    def _al_escribir_ecuacion(self):
        if self._cargando:
            return
        k, x, error = leer_ecuacion(self.txt_ecuacion.text())
        if error:
            self.lbl_ecuacion.setText(error)
            self.lbl_ecuacion.setStyleSheet(estilo.css("error"))
            return
        k = k_en_unidades_del_plugin(k, x, self.cmb_u_presion.currentText(),
                                     self.cmb_u_caudal.currentText())
        self._cargando = True
        try:
            self.spn_k.setValue(k)
            self.spn_x.setValue(x)
        finally:
            self._cargando = False
        self._al_cambiar()

    def _al_cambiar_kx(self):
        """k o x tocados a mano: la ecuación escrita pasa a decir lo mismo."""
        if self._cargando:
            return
        self._cargando = True
        try:
            self.cmb_u_caudal.setCurrentIndex(0)
            self.cmb_u_presion.setCurrentIndex(0)
            self.txt_ecuacion.setText(texto_ecuacion(self.spn_k.value(), self.spn_x.value()))
        finally:
            self._cargando = False
        self._al_cambiar()

    # ------------------------------------------------------------------
    # ecuación y curva
    # ------------------------------------------------------------------

    def escribir_ecuacion(self, texto: str, presion: str = "m.c.a.", caudal: str = "L/h"):
        """Lo mismo que teclear la ecuación y elegir sus unidades."""
        self._cargando = True
        try:
            self.cmb_u_presion.setCurrentText(presion)
            self.cmb_u_caudal.setCurrentText(caudal)
            self.txt_ecuacion.setText(texto)
        finally:
            self._cargando = False
        self._al_escribir_ecuacion()

    def ajustar_a_curva(self) -> bool:
        ajuste = ajustar_ecuacion(self.pares())
        if ajuste is None:
            self.lbl_ecuacion.setText(tr("Hacen falta al menos dos puntos en la curva para ajustar."))
            self.lbl_ecuacion.setStyleSheet(estilo.css("aviso"))
            return False
        k, x, r2 = ajuste
        self._cargando = True
        try:
            self.spn_k.setValue(k)
            self.spn_x.setValue(x)
        finally:
            self._cargando = False
        self._al_cambiar_kx()
        self.lbl_ecuacion.setText(self.lbl_ecuacion.text() + tr(" Ajuste a la curva: R² = {r2:.4f}.").format(r2=r2))
        return True

    def caudal_con_ecuacion(self):
        q = self.spn_k.value() * self.spn_p_nom.value() ** self.spn_x.value()
        self.spn_q_nom.setValue(q)

    def pares(self):
        salida = []
        for r in range(self.tabla.rowCount()):
            celdas = [self.tabla.item(r, c) for c in range(2)]
            textos = [(c.text() if c is not None else "").strip().replace(",", ".") for c in celdas]
            try:
                salida.append((float(textos[0]), float(textos[1])))
            except ValueError:
                continue
        return salida

    def _poner_pares(self, pares, refrescar: bool = True):
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(0)
        for h, q in pares:
            self._anadir_fila(h, q)
        self.tabla.blockSignals(False)
        if refrescar:
            self._al_cambiar()

    def _anadir_fila(self, h=None, q=None):
        bloqueado = self.tabla.signalsBlocked()
        self.tabla.blockSignals(True)
        r = self.tabla.rowCount()
        self.tabla.insertRow(r)
        for c, valor in enumerate((h, q)):
            texto = "" if valor in (None, False) else f"{float(valor):g}"
            self.tabla.setItem(r, c, QTableWidgetItem(texto))
        self.tabla.blockSignals(bloqueado)

    def _quitar_fila(self):
        filas = sorted({i.row() for i in self.tabla.selectedIndexes()}, reverse=True)
        if not filas and self.tabla.rowCount():
            filas = [self.tabla.rowCount() - 1]
        for r in filas:
            self.tabla.removeRow(r)
        self._al_cambiar()

    def pegar(self, texto: Optional[str] = None):
        if texto is None:
            texto = QApplication.clipboard().text()
        pares, avisos = leer_curva(texto)
        if not pares:
            self._informar(["Lo pegado no trae parejas presión-caudal."], [])
            return
        fp = UNIDADES_PRESION.get(self.cmb_u_presion_curva.currentText(), 1.0)
        fq = UNIDADES_CAUDAL.get(self.cmb_u_caudal_curva.currentText(), 1.0)
        self._poner_pares(normalizar_curva([(h * fp, q * fq) for h, q in pares]))
        if avisos:
            self.lbl_info.setText(self.lbl_info.text() + " " + " ".join(avisos))

    def usar_banda(self):
        e = self.actual()
        rango = e.rango_regulacion(TOLERANCIA_REGULACION) if e is not None else None
        if rango is None:
            return
        self._cargando = True
        try:
            self.spn_p_min.setValue(round(rango[0], 2))
            self.spn_p_max.setValue(round(rango[1], 2))
        finally:
            self._cargando = False
        self._al_cambiar()

    # ------------------------------------------------------------------
    # lo que se enseña
    # ------------------------------------------------------------------

    def _informar(self, errores, avisos, notas=()):
        partes = list(errores) + list(avisos) + list(notas)
        self.lbl_info.setText(" ".join(partes))
        estilo_txt = "error" if errores else ("aviso" if avisos else "secundario")
        self.lbl_info.setStyleSheet(estilo.css(estilo_txt))

    def _refrescar(self):
        e = self.actual()
        self.grafico.poner(e, e.curva if e is not None else ())
        if e is None:
            return
        self.lbl_ecuacion.setStyleSheet("")
        if e.autocompensante:
            self.lbl_ecuacion.setText(
                tr("{texto_ecuacion_e_k} en L/h y m.c.a. Con x < 0.15 se trata como autocompensante: entrega {e_q_nom_lh:g} L/h desde {e_p_min_mca:g} m y menos por debajo.").format(texto_ecuacion_e_k=texto_ecuacion(e.k, e.x), e_q_nom_lh=e.q_nom_lh, e_p_min_mca=e.p_min_mca)
            )
        else:
            self.lbl_ecuacion.setText(
                tr("{texto_ecuacion_e_k} en L/h y m.c.a.: a {e_p_nom_mca:g} m da {e_k_e_p_nom_mca_e:.3g} L/h.").format(texto_ecuacion_e_k=texto_ecuacion(e.k, e.x), e_p_nom_mca=e.p_nom_mca, e_k_e_p_nom_mca_e=e.k * e.p_nom_mca ** e.x)
            )
        errores, avisos = problemas_emisor(e, self._nombres(salvo=self._i))
        notas = []
        if e.tiene_curva:
            rango = e.rango_regulacion(TOLERANCIA_REGULACION)
            if rango:
                notas.append(
                    tr("Manda la curva: regula (±{tolerancia_regulac:.0%}) entre {rango_0:.1f} y {rango_1:.1f} m.").format(tolerancia_regulac=TOLERANCIA_REGULACION, rango_0=rango[0], rango_1=rango[1])
                )
            else:
                notas.append(tr("Manda la curva."))
        else:
            notas.append(tr("Sin curva: manda la ecuación."))
        origen = self._origen[self._i]
        if origen and origen != e.nombre and self.en_uso.get(origen):
            notas.append(
                tr("Al guardar, los {en_uso_origen} emisor(es) dibujados con «{origen}» pasan a llamarse «{e_nombre}».").format(en_uso_origen=self.en_uso[origen], origen=origen, e_nombre=e.nombre)
            )
        if e.tiene_montaje:
            lat = e.en_lateral()
            perdida = e.perdida_montaje(e.q_nom_lh)
            self.lbl_montaje.setText(
                tr("Con {e_q_nom_lh:g} L/h se pierden {perdida:.2f} m del lateral a la boquilla ({e_altura_m:g} m de altura y {perdida_e_altura_m:.2f} m en el microtubo). En el lateral hacen falta {lat_p_nom_mca:.2f} m (nominal), {lat_p_min_mca:.2f} m (mínima) y {lat_p_max_mca:.2f} m (máxima): es lo que usa el cálculo.").format(e_q_nom_lh=e.q_nom_lh, perdida=perdida, e_altura_m=e.altura_m, perdida_e_altura_m=perdida - e.altura_m, lat_p_nom_mca=lat.p_nom_mca, lat_p_min_mca=lat.p_min_mca, lat_p_max_mca=lat.p_max_mca))
        else:
            self.lbl_montaje.setText(tr("Sin montaje: la boquilla está a la altura del lateral."))
        self._informar(errores, avisos, notas)
        self.btn_banda.setEnabled(bool(e.rango_regulacion(TOLERANCIA_REGULACION)))
        self.btn_ajustar.setEnabled(len(normalizar_curva(self.pares())) >= 2)
        self.btn_quitar.setEnabled(len(self.emisores) > 1)

    # ------------------------------------------------------------------
    # resultado
    # ------------------------------------------------------------------

    def errores(self) -> List[tuple]:
        """[(índice, errores)] de los emisores que no se pueden guardar."""
        salida = []
        for i, e in enumerate(self.emisores):
            errores, _avisos = problemas_emisor(e, self._nombres(salvo=i))
            if errores:
                salida.append((i, errores))
        return salida

    def _aceptar(self):
        malos = self.errores()
        if malos:
            i, errores = malos[0]
            self.lista.setCurrentRow(i)
            self._al_elegir(i)
            self.pestanas.setCurrentIndex(0)
            self._informar([f"«{self.emisores[i].nombre or 's/n'}»: " + " ".join(errores)], [])
            return
        self.accept()

    def renombres(self) -> Dict[str, str]:
        """{nombre viejo: nombre nuevo} de los emisores que cambiaron de nombre."""
        return {o: e.nombre for o, e in zip(self._origen, self.emisores)
                if o and o != e.nombre}

    def catalogo_nuevo(self) -> CatalogoEmisores:
        return CatalogoEmisores(nombre=self.catalogo.nombre, emisores=list(self.emisores))

    def hubo_cambios(self) -> bool:
        return self.catalogo_nuevo().to_json() != self.catalogo.to_json()
