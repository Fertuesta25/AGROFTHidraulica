"""Ventana del diseño agronómico: del clima al caudal del emisor.

Tres pestañas de datos a la izquierda —clima, cultivo y suelo, sistema y
operación— y a la derecha el gráfico de la demanda mensual con la tabla de
resultados. Todo se recalcula al escribir, de modo que se ve enseguida qué
cambia al tocar el Kc, el marco o el número de emisores.

El cálculo está en `core.agronomia` y `core.eto`; aquí solo se recogen datos y
se pintan resultados.
"""

from __future__ import annotations

from typing import List, Optional

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum, qt
from ..core import agronomia as ag
from ..core import eto as eto_mod
from . import grafico_eto as graf

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")

#: qué columnas de la tabla de clima tienen sentido con cada método
COLUMNAS_CLIMA = {
    "manual": ("ETo (mm/d)", "Kc", "Lluvia (mm/mes)"),
    "hargreaves": ("T máx (°C)", "T mín (°C)", "Kc", "Lluvia (mm/mes)"),
    "penman": (
        "T máx (°C)", "T mín (°C)", "HR (%)", "Viento (m/s)",
        "Insolación (h)", "Kc", "Lluvia (mm/mes)",
    ),
}

METODOS = (
    ("La escribo yo, mes a mes", "manual"),
    ("Hargreaves-Samani (solo temperatura)", "hargreaves"),
    ("Penman-Monteith FAO-56", "penman"),
)


def _spin(minimo, maximo, valor, paso=1.0, dec=2, sufijo=""):
    w = QDoubleSpinBox()
    w.setRange(minimo, maximo)
    w.setValue(valor)
    w.setSingleStep(paso)
    w.setDecimals(dec)
    if sufijo:
        w.setSuffix(f" {sufijo}")
    return w


class DialogoAgronomia(QDialog):
    """Diseño agronómico completo, con el resultado listo para dibujar."""

    def __init__(self, padre, catalogo_emisores=None, latitud=-6.5, altitud=200.0,
                 area_ha=1.0, datos=None, clima=None):
        super().__init__(padre)
        self.setWindowTitle("Diseño agronómico")
        self.setMinimumSize(1020, 620)
        self.catalogo = catalogo_emisores
        self.resultado: Optional[ag.ResultadoAgronomico] = None
        self._silencio = True
        #: plantas/ha contadas sobre el plano. Se conserva mientras el marco sea
        #: el que se dibujó; en cuanto alguien lo cambia a mano deja de valer,
        #: porque la cuenta ya no corresponde a lo que hay en el suelo.
        self._densidad_real = max(0.0, float(getattr(datos, "densidad_real", 0.0) or 0.0))

        raiz = QVBoxLayout(self)
        divisor = QSplitter(qt("Horizontal"))
        divisor.addWidget(self._panel_datos(latitud, altitud, area_ha))
        divisor.addWidget(self._panel_resultados())
        divisor.setStretchFactor(0, 5)
        divisor.setStretchFactor(1, 4)
        raiz.addWidget(divisor, 1)

        self.lbl_alertas = QLabel()
        self.lbl_alertas.setWordWrap(True)
        self.lbl_alertas.setMinimumHeight(46)
        raiz.addWidget(self.lbl_alertas)

        fila = QHBoxLayout()
        self.chk_aplicar = QCheckBox("Llevar el resultado a los parámetros de dibujo")
        self.chk_aplicar.setChecked(True)
        self.chk_aplicar.setToolTip(
            "Al aceptar, el caudal del emisor, la separación entre emisores y la "
            "separación entre laterales pasan a la pestaña Dibujo del panel."
        )
        fila.addWidget(self.chk_aplicar)
        fila.addStretch(1)
        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        fila.addWidget(botones)
        raiz.addLayout(fila)

        self._rehacer_tabla()
        self._silencio = True          # _rehacer_tabla lo suelta al terminar
        if clima:
            self.cargar_clima(clima)
        if datos is not None:
            self.cargar(datos)
        self._silencio = False
        self.recalcular()

    # ------------------------------------------------------------------
    # Panel izquierdo
    # ------------------------------------------------------------------

    def _panel_datos(self, latitud, altitud, area_ha) -> QWidget:
        pestanas = QTabWidget()
        pestanas.addTab(self._tab_clima(latitud, altitud), "Clima")
        pestanas.addTab(self._tab_cultivo(), "Cultivo y suelo")
        pestanas.addTab(self._tab_sistema(area_ha), "Sistema y operación")
        return pestanas

    # --- clima ---------------------------------------------------------

    def _tab_clima(self, latitud, altitud) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        f = QFormLayout()
        self.cmb_metodo = QComboBox()
        for etiqueta, clave in METODOS:
            self.cmb_metodo.addItem(etiqueta, clave)
        self.cmb_metodo.currentIndexChanged.connect(self._al_cambiar_metodo)
        f.addRow("ETo:", self.cmb_metodo)

        self.spn_lat = _spin(-90.0, 90.0, latitud, 0.5, 3, "°")
        self.spn_lat.setToolTip(
            "Negativa en el hemisferio sur. Fija la radiación extraterrestre, de "
            "la que dependen Hargreaves y Penman-Monteith."
        )
        self.spn_lat.valueChanged.connect(self.recalcular)
        f.addRow("Latitud:", self.spn_lat)

        self.spn_alt = _spin(0.0, 5000.0, altitud, 50.0, 0, "m.s.n.m.")
        self.spn_alt.valueChanged.connect(self.recalcular)
        f.addRow("Altitud:", self.spn_alt)
        v.addLayout(f)

        self.tabla = QTableWidget(12, 3)
        self.tabla.setVerticalHeaderLabels(list(eto_mod.MESES))
        self.tabla.verticalHeader().setDefaultSectionSize(21)
        self.tabla.itemChanged.connect(self.recalcular)
        v.addWidget(self.tabla, 1)

        fila = QHBoxLayout()
        b_kc = QPushButton("Kc de un cultivo…")
        b_kc.setToolTip(
            "Rellena la columna Kc con un valor orientativo. No es un dato de "
            "proyecto: el Kc depende del calendario del cultivo."
        )
        b_kc.clicked.connect(self._poner_kc)
        fila.addWidget(b_kc)
        self.chk_pe = QCheckBox("Descontar la lluvia efectiva (USDA-SCS)")
        self.chk_pe.setChecked(True)
        self.chk_pe.setToolTip(
            "De la lluvia mensual saca la parte que de verdad aprovecha el "
            "cultivo, con el método que trae CROPWAT, y elige el mes de diseño "
            "por la necesidad NETA.\n\nSin esto, el mes de diseño sería el de "
            "mayor ETc, que en un clima húmedo puede ser un mes en que llueve de "
            "sobra y no hay que regar."
        )
        self.chk_pe.toggled.connect(self.recalcular)
        fila.addWidget(self.chk_pe)
        fila.addStretch(1)
        v.addLayout(fila)

        self.lbl_clima = QLabel()
        self.lbl_clima.setWordWrap(True)
        self.lbl_clima.setStyleSheet("color:#475569")
        v.addWidget(self.lbl_clima)
        return w

    def _al_cambiar_metodo(self, *_a):
        self._rehacer_tabla()
        self.recalcular()

    def _rehacer_tabla(self):
        """Deja en la tabla solo las columnas que el método usa."""
        columnas = COLUMNAS_CLIMA[self._metodo()]
        previos = self._leer_tabla_bruta()
        self._silencio = True
        self.tabla.setColumnCount(len(columnas))
        self.tabla.setHorizontalHeaderLabels(list(columnas))
        cabecera = self.tabla.horizontalHeader()
        estirar = buscar_enum(type(cabecera), "Stretch")
        if estirar is not None:
            try:
                for c in range(len(columnas)):
                    cabecera.setSectionResizeMode(c, estirar)
            except (AttributeError, TypeError):
                pass
        for fila in range(12):
            for c, titulo in enumerate(columnas):
                valor = previos.get((fila, titulo), "")
                if not valor and titulo == "Kc":
                    valor = "1.00"
                self.tabla.setItem(fila, c, QTableWidgetItem(valor))
        self._silencio = False

    def _leer_tabla_bruta(self) -> dict:
        """Lo que hay ahora, indexado por (fila, título): sobrevive al cambio."""
        salida = {}
        for c in range(self.tabla.columnCount()):
            cabecera = self.tabla.horizontalHeaderItem(c)
            if cabecera is None:
                continue
            for fila in range(self.tabla.rowCount()):
                item = self.tabla.item(fila, c)
                if item is not None and item.text().strip():
                    salida[(fila, cabecera.text())] = item.text().strip()
        return salida

    def _metodo(self) -> str:
        return self.cmb_metodo.currentData() or "manual"

    def _celda(self, fila: int, titulo: str) -> Optional[float]:
        from ..core.unidades import leer_numero

        for c in range(self.tabla.columnCount()):
            cabecera = self.tabla.horizontalHeaderItem(c)
            if cabecera is None or cabecera.text() != titulo:
                continue
            item = self.tabla.item(fila, c)
            if item is None or not item.text().strip():
                return None
            try:
                return leer_numero(item.text())
            except ValueError:
                return None
        return None

    def _poner_kc(self):
        from qgis.PyQt.QtWidgets import QInputDialog

        cultivos = [
            "palma aceitera", "cacao", "café", "plátano", "arroz", "maíz", "pastos"
        ]
        elegido, ok = QInputDialog.getItem(self, "Kc orientativo", "Cultivo:", cultivos, 0, False)
        if not ok:
            return
        self.txt_cultivo.setText(elegido)
        valores = eto_mod.kc_por_defecto(elegido)
        self._silencio = True
        for c in range(self.tabla.columnCount()):
            cabecera = self.tabla.horizontalHeaderItem(c)
            if cabecera is not None and cabecera.text() == "Kc":
                for fila in range(12):
                    self.tabla.setItem(fila, c, QTableWidgetItem(f"{valores[fila]:.2f}"))
        self._silencio = False
        self.recalcular()

    # --- cultivo y suelo ------------------------------------------------

    def _tab_cultivo(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox("Plantación")
        f = QFormLayout(g)
        self.txt_cultivo = QLineEdit()
        self.txt_cultivo.setPlaceholderText("palma aceitera, cacao…")
        f.addRow("Cultivo:", self.txt_cultivo)
        self.spn_sp = _spin(0.1, 50.0, 9.0, 0.5, 2, "m")
        f.addRow("Entre plantas:", self.spn_sp)
        self.spn_sf = _spin(0.1, 50.0, 7.8, 0.5, 2, "m")
        f.addRow("Entre filas:", self.spn_sf)
        self.lbl_marco = QLabel()
        f.addRow("Marco:", self.lbl_marco)
        self.spn_sombra = _spin(0.05, 1.0, 0.60, 0.05, 2)
        self.spn_sombra.setToolTip(
            "Fracción del marco que cubre la copa al mediodía en el mes punta."
        )
        f.addRow("Área sombreada:", self.spn_sombra)
        v.addWidget(g)

        g = QGroupBox("Coeficiente de localización (Kl)")
        f = QFormLayout(g)
        self.cmb_kl = QComboBox()
        self.cmb_kl.addItem("Media de los dos centrales (Pizarro)", ag.PROMEDIO_CENTRAL)
        for clave, (nombre, _f) in ag.FORMULAS_KL.items():
            self.cmb_kl.addItem(nombre, clave)
        self.cmb_kl.addItem("Lo escribo yo", ag.MANUAL)
        f.addRow("Método:", self.cmb_kl)
        self.spn_kl = _spin(0.05, 1.0, 0.75, 0.05, 3)
        f.addRow("Kl a mano:", self.spn_kl)
        self.lbl_kl = QLabel()
        self.lbl_kl.setWordWrap(True)
        self.lbl_kl.setStyleSheet("color:#475569")
        f.addRow(self.lbl_kl)
        v.addWidget(g)

        g = QGroupBox("Agua y eficiencia")
        f = QFormLayout(g)
        self.spn_ce_agua = _spin(0.0, 20.0, 0.0, 0.1, 2, "dS/m")
        f.addRow("CE del agua:", self.spn_ce_agua)
        self.spn_ce_suelo = _spin(0.0, 30.0, 0.0, 0.5, 2, "dS/m")
        self.spn_ce_suelo.setToolTip(
            "CE del extracto de saturación que el cultivo tolera sin perder "
            "rendimiento (tablas de Ayers y Westcot)."
        )
        f.addRow("CE que tolera el cultivo:", self.spn_ce_suelo)
        self.spn_ea = _spin(0.30, 1.0, 0.90, 0.01, 2)
        f.addRow("Eficiencia de aplicación:", self.spn_ea)
        self.spn_cu = _spin(0.50, 1.0, 0.90, 0.01, 2)
        f.addRow("Coeficiente de uniformidad:", self.spn_cu)
        self.cmb_convenio = QComboBox()
        self.cmb_convenio.addItem("Solo la eficiencia (FAO, Keller)", "ea")
        self.cmb_convenio.addItem("Eficiencia × uniformidad (Pizarro)", "cu_ea")
        self.cmb_convenio.setToolTip(
            "Los dos convenios están en la literatura y dan resultados distintos. "
            "Elegirlo explícitamente evita contar la uniformidad dos veces."
        )
        f.addRow("Convenio:", self.cmb_convenio)
        v.addWidget(g)

        g = QGroupBox("Suelo (opcional)")
        f = QFormLayout(g)
        self.spn_cc = _spin(0.0, 60.0, 0.0, 1.0, 1, "%")
        f.addRow("Capacidad de campo:", self.spn_cc)
        self.spn_pmp = _spin(0.0, 40.0, 0.0, 1.0, 1, "%")
        f.addRow("Punto de marchitez:", self.spn_pmp)
        self.spn_prof = _spin(0.1, 3.0, 0.6, 0.1, 2, "m")
        f.addRow("Profundidad de raíces:", self.spn_prof)
        self.spn_agot = _spin(0.1, 0.8, 0.40, 0.05, 2)
        f.addRow("Agotamiento permisible:", self.spn_agot)
        self.spn_infil = _spin(0.0, 200.0, 0.0, 1.0, 1, "mm/h")
        self.spn_infil.setToolTip(
            "Velocidad de infiltración básica. En aspersión decide si la "
            "pluviometría del sistema encharca."
        )
        f.addRow("Infiltración básica:", self.spn_infil)
        v.addWidget(g)
        v.addStretch(1)

        for widget in (
            self.spn_sombra, self.spn_kl,
            self.spn_ce_agua, self.spn_ce_suelo, self.spn_ea, self.spn_cu,
            self.spn_cc, self.spn_pmp, self.spn_prof, self.spn_agot, self.spn_infil,
        ):
            widget.valueChanged.connect(self.recalcular)
        # el marco tiene su propio enganche: cambiarlo invalida la cuenta del plano
        self.spn_sp.valueChanged.connect(self._al_cambiar_marco)
        self.spn_sf.valueChanged.connect(self._al_cambiar_marco)
        self.cmb_kl.currentIndexChanged.connect(self.recalcular)
        self.cmb_convenio.currentIndexChanged.connect(self.recalcular)
        return _desplazable(w)

    # --- sistema y operación --------------------------------------------

    def _tab_sistema(self, area_ha) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        f = QFormLayout()
        self.cmb_sistema = QComboBox()
        for sistema in (ag.Sistema.GOTEO, ag.Sistema.MICROASPERSION, ag.Sistema.ASPERSION):
            self.cmb_sistema.addItem(sistema.etiqueta.capitalize(), sistema.value)
        self.cmb_sistema.currentIndexChanged.connect(self._al_cambiar_sistema)
        f.addRow("Sistema:", self.cmb_sistema)
        v.addLayout(f)

        self.g_localizado = QGroupBox("Emisores")
        f = QFormLayout(self.g_localizado)
        self.spn_q = _spin(0.1, 5000.0, 8.0, 0.5, 2, "L/h")
        f.addRow("Caudal del emisor:", self.spn_q)
        self.spn_n = QSpinBox()
        self.spn_n.setRange(1, 64)
        self.spn_n.setValue(4)
        f.addRow("Emisores por planta:", self.spn_n)
        self.spn_dm = _spin(0.1, 20.0, 1.4, 0.1, 2, "m")
        self.spn_dm.setToolTip("Diámetro del bulbo húmedo o del microaspersor.")
        f.addRow("Diámetro mojado:", self.spn_dm)
        self.cmb_referencia = QComboBox()
        self.cmb_referencia.addItem("Sobre el marco de plantación", "marco")
        self.cmb_referencia.addItem("Sobre la superficie sombreada", "sombreada")
        self.cmb_referencia.setToolTip(
            "En cultivos de marco ancho la referencia cambia el resultado por "
            "completo: referido al marco harían falta muchos más emisores."
        )
        f.addRow("% humedecido medido:", self.cmb_referencia)
        self.spn_objetivo = _spin(0.0, 100.0, 0.0, 5.0, 0, "%")
        self.spn_objetivo.setToolTip(
            "0 = el habitual del sistema: 33% en goteo, 50% en microaspersión."
        )
        f.addRow("% humedecido exigido:", self.spn_objetivo)
        v.addWidget(self.g_localizado)

        self.g_aspersion = QGroupBox("Aspersores")
        f = QFormLayout(self.g_aspersion)
        self.spn_sa = _spin(1.0, 60.0, 12.0, 1.0, 2, "m")
        f.addRow("Entre aspersores:", self.spn_sa)
        self.spn_sl = _spin(1.0, 60.0, 12.0, 1.0, 2, "m")
        f.addRow("Entre laterales:", self.spn_sl)
        self.spn_qa = _spin(10.0, 20000.0, 1500.0, 50.0, 1, "L/h")
        f.addRow("Caudal del aspersor:", self.spn_qa)
        self.spn_cambio = _spin(0.0, 5.0, 0.5, 0.1, 2, "h")
        f.addRow("Tiempo de cambio de postura:", self.spn_cambio)
        v.addWidget(self.g_aspersion)

        g = QGroupBox("Operación")
        f = QFormLayout(g)
        self.spn_intervalo = _spin(0.1, 30.0, 1.0, 0.5, 2, "días")
        f.addRow("Intervalo entre riegos:", self.spn_intervalo)
        self.spn_jornada = _spin(1.0, 24.0, 18.0, 1.0, 1, "h/día")
        f.addRow("Jornada de riego:", self.spn_jornada)
        self.spn_area = _spin(0.01, 100000.0, max(0.01, area_ha), 1.0, 2, "ha")
        f.addRow("Superficie a regar:", self.spn_area)
        v.addWidget(g)
        v.addStretch(1)

        for widget in (
            self.spn_q, self.spn_dm, self.spn_objetivo, self.spn_sa, self.spn_sl,
            self.spn_qa, self.spn_cambio, self.spn_intervalo, self.spn_jornada,
            self.spn_area,
        ):
            widget.valueChanged.connect(self.recalcular)
        self.spn_n.valueChanged.connect(self.recalcular)
        self.cmb_referencia.currentIndexChanged.connect(self.recalcular)
        self._al_cambiar_sistema()
        return _desplazable(w)

    def _al_cambiar_sistema(self, *_a):
        localizado = self._sistema().es_localizado
        self.g_localizado.setVisible(localizado)
        self.g_aspersion.setVisible(not localizado)
        self.recalcular()

    def _sistema(self) -> ag.Sistema:
        return ag.Sistema(self.cmb_sistema.currentData() or ag.Sistema.GOTEO.value)

    # ------------------------------------------------------------------
    # Panel derecho
    # ------------------------------------------------------------------

    def _panel_resultados(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 0, 0, 0)
        self.lienzo = graf.LienzoEto(w)
        v.addWidget(self.lienzo)
        self.lbl_grafico = QLabel()
        self.lbl_grafico.setWordWrap(True)
        v.addWidget(self.lbl_grafico)

        self.tabla_res = QTableWidget(0, 3)
        self.tabla_res.setHorizontalHeaderLabels(["Concepto", "Valor", "Unidad"])
        self.tabla_res.verticalHeader().setVisible(False)
        self.tabla_res.verticalHeader().setDefaultSectionSize(20)
        cabecera = self.tabla_res.horizontalHeader()
        estirar = buscar_enum(type(cabecera), "Stretch")
        contenido = buscar_enum(type(cabecera), "ResizeToContents")
        if estirar is not None and contenido is not None:
            try:
                cabecera.setStretchLastSection(False)
                cabecera.setSectionResizeMode(0, estirar)
                cabecera.setSectionResizeMode(1, contenido)
                cabecera.setSectionResizeMode(2, contenido)
            except (AttributeError, TypeError):
                pass
        v.addWidget(self.tabla_res, 1)
        return w

    # ------------------------------------------------------------------
    # Cálculo
    # ------------------------------------------------------------------

    def serie_clima(self) -> eto_mod.SerieMensual:
        serie = eto_mod.SerieMensual(
            metodo=self._metodo(), latitud=self.spn_lat.value(), altitud=self.spn_alt.value()
        )
        for i in range(12):
            mes = serie.meses[i]
            mes.eto = self._celda(i, "ETo (mm/d)")
            mes.t_max = self._celda(i, "T máx (°C)")
            mes.t_min = self._celda(i, "T mín (°C)")
            mes.hr_media = self._celda(i, "HR (%)")
            mes.viento = self._celda(i, "Viento (m/s)")
            mes.insolacion = self._celda(i, "Insolación (h)")
            kc = self._celda(i, "Kc")
            mes.kc = 1.0 if kc is None else kc
            mes.precipitacion = self._celda(i, "Lluvia (mm/mes)")
        return serie

    # --- recordar lo tecleado -------------------------------------------

    def estado_clima(self) -> dict:
        """La pestaña del clima tal cual está, para volver a ponerla.

        Los doce meses no caben en `DatosAgronomicos`, que solo guarda el mes
        punta; y rellenar doce filas de lluvia para que se borren al cerrar la
        ventana es de las cosas que hacen que un cálculo se haga una vez.
        """
        return {
            "metodo": self._metodo(),
            "latitud": self.spn_lat.value(),
            "altitud": self.spn_alt.value(),
            "lluvia_efectiva": self.chk_pe.isChecked(),
            "celdas": self._leer_tabla_bruta(),
        }

    def cargar_clima(self, estado: dict) -> None:
        """Repone la pestaña del clima desde `estado_clima`."""
        if not isinstance(estado, dict):
            return
        previo, self._silencio = self._silencio, True
        try:
            indice = self.cmb_metodo.findData(estado.get("metodo"))
            if indice >= 0:
                self.cmb_metodo.setCurrentIndex(indice)
            self._rehacer_tabla()
            self._silencio = True
            self.spn_lat.setValue(float(estado.get("latitud", self.spn_lat.value())))
            self.spn_alt.setValue(float(estado.get("altitud", self.spn_alt.value())))
            self.chk_pe.setChecked(bool(estado.get("lluvia_efectiva", True)))
            celdas = estado.get("celdas") or {}
            for c in range(self.tabla.columnCount()):
                cabecera = self.tabla.horizontalHeaderItem(c)
                if cabecera is None:
                    continue
                for fila in range(self.tabla.rowCount()):
                    texto = celdas.get((fila, cabecera.text()))
                    if texto is not None:
                        self.tabla.setItem(fila, c, QTableWidgetItem(str(texto)))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            pass
        finally:
            self._silencio = previo

    def cargar(self, datos: ag.DatosAgronomicos) -> None:
        """Repone en la ventana lo que se tecleó la última vez.

        El clima va aparte: aquí solo entra lo que `DatosAgronomicos` guarda.
        """
        previo, self._silencio = self._silencio, True
        try:
            indice = self.cmb_sistema.findData(datos.sistema.value)
            if indice >= 0:
                self.cmb_sistema.setCurrentIndex(indice)
            self.txt_cultivo.setText(datos.cultivo or "")
            for widget, valor in (
                (self.spn_sp, datos.marco_plantas),
                (self.spn_sf, datos.marco_filas),
                (self.spn_sombra, datos.area_sombreada),
                (self.spn_kl, datos.kl_manual),
                (self.spn_ce_agua, datos.ce_agua),
                (self.spn_ce_suelo, datos.ce_extracto_max),
                (self.spn_ea, datos.eficiencia_aplicacion),
                (self.spn_cu, datos.cu),
                (self.spn_q, datos.q_emisor),
                (self.spn_dm, datos.diametro_mojado),
                (self.spn_objetivo, datos.objetivo_humedecido),
                (self.spn_intervalo, datos.intervalo),
                (self.spn_jornada, datos.jornada),
                (self.spn_area, datos.area_total_ha),
                (self.spn_sa, datos.marco_aspersores),
                (self.spn_sl, datos.marco_lateral),
                (self.spn_qa, datos.q_aspersor),
                (self.spn_cambio, datos.tiempo_cambio),
                (self.spn_cc, datos.suelo.capacidad_campo),
                (self.spn_pmp, datos.suelo.punto_marchitez),
                (self.spn_prof, datos.suelo.profundidad_raices),
                (self.spn_agot, datos.suelo.agotamiento),
                (self.spn_infil, datos.suelo.infiltracion_basica),
            ):
                widget.setValue(float(valor))
            self.spn_n.setValue(int(datos.n_emisores))
            for combo, valor in (
                (self.cmb_kl, datos.metodo_kl),
                (self.cmb_convenio, datos.convenio_eficiencia),
                (self.cmb_referencia, datos.referencia_humedecido),
            ):
                indice = combo.findData(valor)
                if indice >= 0:
                    combo.setCurrentIndex(indice)
            self._densidad_real = max(0.0, float(datos.densidad_real or 0.0))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            pass
        finally:
            self._silencio = previo
        self._al_cambiar_sistema()

    def _al_cambiar_marco(self, *_a):
        """Tocar el marco a mano anula la cuenta del plano.

        Las plantas contadas lo fueron con unas separaciones concretas. Si se
        cambian, el número deja de describir el terreno y lo honrado es volver
        a la densidad del marco hasta que se vuelva a sembrar.
        """
        self._densidad_real = 0.0
        self.recalcular()

    def datos(self) -> ag.DatosAgronomicos:
        serie = self.serie_clima()
        descontar = self.chk_pe.isChecked()
        eto = serie.eto_mensual()
        etc = serie.etc_mensual()
        # el mes de diseño es el de mayor necesidad NETA, no el de mayor ETc:
        # en un clima húmedo no son el mismo mes
        # el Kl escala la ETc pero no la lluvia, así que entra en la elección
        kl = ag.kl_elegido(
            self.cmb_kl.currentData() or ag.PROMEDIO_CENTRAL,
            self.spn_sombra.value(),
            self.spn_kl.value(),
        ) if self._sistema().es_localizado else 1.0
        punta = serie.mes_punta(neta=descontar, kl=kl)
        neta = serie.necesidad_neta_mensual(kl) if descontar else list(etc)
        self._kl = kl
        self._serie, self._eto, self._etc = serie, eto, etc
        self._punta, self._neta = punta, neta

        eto_punta = eto[punta] if punta is not None and eto[punta] else 0.0
        kc_punta = serie.meses[punta].kc if punta is not None else 1.0
        pe = 0.0
        if punta is not None and descontar:
            pe = serie.precipitacion_efectiva_mensual()[punta] or 0.0

        return ag.DatosAgronomicos(
            sistema=self._sistema(),
            eto=eto_punta,
            kc=kc_punta,
            precipitacion_efectiva=pe,
            cultivo=self.txt_cultivo.text().strip(),
            marco_plantas=self.spn_sp.value(),
            marco_filas=self.spn_sf.value(),
            densidad_real=self._densidad_real,
            area_sombreada=self.spn_sombra.value(),
            metodo_kl=self.cmb_kl.currentData() or ag.PROMEDIO_CENTRAL,
            kl_manual=self.spn_kl.value(),
            ce_agua=self.spn_ce_agua.value(),
            ce_extracto_max=self.spn_ce_suelo.value(),
            eficiencia_aplicacion=self.spn_ea.value(),
            cu=self.spn_cu.value(),
            convenio_eficiencia=self.cmb_convenio.currentData() or "ea",
            q_emisor=self.spn_q.value(),
            n_emisores=self.spn_n.value(),
            diametro_mojado=self.spn_dm.value(),
            referencia_humedecido=self.cmb_referencia.currentData() or "marco",
            objetivo_humedecido=self.spn_objetivo.value(),
            intervalo=self.spn_intervalo.value(),
            jornada=self.spn_jornada.value(),
            area_total_ha=self.spn_area.value(),
            marco_aspersores=self.spn_sa.value(),
            marco_lateral=self.spn_sl.value(),
            q_aspersor=self.spn_qa.value(),
            tiempo_cambio=self.spn_cambio.value(),
            suelo=ag.Suelo(
                capacidad_campo=self.spn_cc.value(),
                punto_marchitez=self.spn_pmp.value(),
                profundidad_raices=self.spn_prof.value(),
                agotamiento=self.spn_agot.value(),
                infiltracion_basica=self.spn_infil.value(),
            ),
        )

    def recalcular(self, *_a):
        if self._silencio:
            return
        datos = self.datos()
        self.resultado = ag.calcular(datos)
        self._pintar_clima(datos)
        self._pintar_tabla()
        self._pintar_alertas()

    def _pintar_clima(self, datos):
        self.lienzo.cargar(self._eto, self._etc, self._punta, self._neta)
        self.lbl_grafico.setText(
            graf.resumen_html(
                self._eto, self._etc, self._punta, eto_mod.MESES, self._neta
            )
        )
        avisos = list(self._serie.avisos)
        self.lbl_clima.setText(
            self._serie.resumen(getattr(self, "_kl", 1.0))
            + ("  ·  " + avisos[0] if avisos else "")
        )
        texto = (
            f"{datos.area_por_planta:.1f} m² por planta · "
            f"{datos.plantas_por_ha:.0f} plantas/ha"
        )
        if self._densidad_real > 0:
            texto += (
                f" <b>contadas en el plano</b> (el marco daría "
                f"{10000.0 / datos.area_por_planta:.0f})"
            )
        self.lbl_marco.setText(texto)
        tabla = ag.coeficientes_localizacion(datos.area_sombreada)
        partes = [
            f"{ag.FORMULAS_KL[c][0]}: <b>{v:.3f}</b>" for c, v in tabla.items()
        ]
        partes.append(f"media central: <b>{ag.kl_pizarro(datos.area_sombreada):.3f}</b>")
        self.lbl_kl.setText(" · ".join(partes))

    def _pintar_tabla(self):
        filas = self.resultado.filas() if self.resultado else []
        self.tabla_res.setRowCount(len(filas))
        for i, (concepto, valor, unidad) in enumerate(filas):
            for c, texto in enumerate((concepto, valor, unidad)):
                self.tabla_res.setItem(i, c, QTableWidgetItem(texto))

    def _pintar_alertas(self):
        r = self.resultado
        if r is None:
            return
        if not r.ok:
            self.lbl_alertas.setStyleSheet("color:#b91c1c")
            self.lbl_alertas.setText(" ".join(r.mensajes))
            return
        if r.alertas:
            self.lbl_alertas.setStyleSheet("color:#b45309")
            self.lbl_alertas.setText(" · ".join(r.alertas))
        else:
            self.lbl_alertas.setStyleSheet("color:#166534")
            self.lbl_alertas.setText("El diseño es coherente. " + r.resumen())

    # ------------------------------------------------------------------

    def aplicar_al_dibujo(self) -> bool:
        return self.chk_aplicar.isChecked()

    def emisor_del_catalogo(self):
        if self.resultado is None or self.catalogo is None:
            return None
        return ag.emisor_recomendado(self.catalogo, self.resultado)

    def informe(self) -> List[str]:
        """Las líneas que el plugin manda al panel de mensajes."""
        if self.resultado is None:
            return []
        lineas = [
            self._serie.resumen(getattr(self, "_kl", 1.0)),
            self.resultado.resumen(),
        ]
        lineas += self.resultado.alertas
        return lineas


def _desplazable(contenido: QWidget) -> QWidget:
    from qgis.PyQt.QtWidgets import QScrollArea

    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(contenido)
    # el enumerado del marco cambió de sitio en Qt6 y no acepta un entero suelto
    sin_marco = buscar_enum(QScrollArea, "NoFrame")
    if sin_marco is not None:
        try:
            area.setFrameShape(sin_marco)
        except TypeError:
            pass
    return area
