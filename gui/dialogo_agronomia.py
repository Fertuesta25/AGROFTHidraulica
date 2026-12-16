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
from ..core.catalogo import familia_emisor
from ..core import agronomia as ag
from ..core import clima_importar as ci
from ..core import eto as eto_mod
from . import grafico_eto as graf
from . import estilo
from ..core.i18n import tr

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")

#: radiación medida o de reanálisis; si está, manda sobre la insolación
RADIACION = "Radiación (MJ/m²·d)"

#: qué columnas de la tabla de clima tienen sentido con cada método
COLUMNAS_CLIMA = {
    "manual": ("ETo (mm/d)", "Kc", "Lluvia (mm/mes)"),
    "hargreaves": ("T máx (°C)", "T mín (°C)", "Kc", "Lluvia (mm/mes)"),
    "penman": (
        "T máx (°C)", "T mín (°C)", "HR (%)", "Viento",
        "Insolación (h)", RADIACION, "Kc", "Lluvia (mm/mes)",
    ),
}
COLUMNAS_CLIMA[eto_mod.PENMAN_CROPWAT] = COLUMNAS_CLIMA["penman"]

#: la columna del viento se titula con la unidad elegida: «Viento (km/día)»
VIENTO = "Viento"
UNIDADES_VIENTO = (ci.VIENTO_MS, ci.VIENTO_KMDIA, ci.VIENTO_KMH)
#: dónde va cada columna leída de CROPWAT o de Excel
COLUMNA_DE_IMPORTADA = {
    ci.T_MAX: "T máx (°C)", ci.T_MIN: "T mín (°C)", ci.HR: "HR (%)", ci.VIENTO: VIENTO,
    ci.SOL: "Insolación (h)", ci.RAD: RADIACION, ci.ETO: "ETo (mm/d)",
    ci.LLUVIA: "Lluvia (mm/mes)", ci.KC: "Kc",
}


_ROL_CLAVE = 256        # Qt.UserRole


def _titulo_de(cabecera) -> str:
    """El título en español de una cabecera: es su clave aunque se vea en inglés."""
    if cabecera is None:
        return ""
    try:
        clave = cabecera.data(_ROL_CLAVE)
    except (AttributeError, TypeError):
        clave = None
    return clave if isinstance(clave, str) and clave else cabecera.text()


def _poner_titulo(cabecera, titulo: str) -> None:
    cabecera.setData(_ROL_CLAVE, titulo)
    cabecera.setText(_ver_titulo(titulo))


def _ver_titulo(titulo: str) -> str:
    """El título como se ve: «Viento (km/día)» lleva la unidad aparte."""
    if titulo.startswith(VIENTO + " (") and tr(titulo) == titulo:
        return tr(VIENTO) + titulo[len(VIENTO):]
    return tr(titulo)


def _clave(titulo: str) -> str:
    """El título de una columna sin la unidad del viento, que cambia."""
    return VIENTO if titulo.startswith(VIENTO) else titulo


METODOS = (
    ("La escribo yo, mes a mes", "manual"),
    ("Hargreaves-Samani (solo temperatura)", "hargreaves"),
    ("Penman-Monteith FAO-56", "penman"),
    ("Penman-Monteith como CROPWAT (presiones de vapor con la T media)",
     eto_mod.PENMAN_CROPWAT),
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

    #: código de cierre para «elegir el punto de NASA POWER en el mapa»
    PUNTO = 3

    def __init__(self, padre, catalogo_emisores=None, latitud=-6.5, altitud=200.0,
                 area_ha=1.0, datos=None, clima=None, areas=None):
        super().__init__(padre)
        #: superficie de las capas del proyecto, ha: {"fundo": …, "subunidades": …}.
        #: La superficie a regar se toma de una de ellas (el fundo, de entrada) o
        #: se escribe a mano.
        self._areas = {k: float(v) for k, v in (areas or {}).items() if v and v > 0}
        self.setWindowTitle(tr("Diseño agronómico"))
        self.setMinimumSize(1020, 620)
        self.catalogo = catalogo_emisores
        self.resultado: Optional[ag.ResultadoAgronomico] = None
        self._silencio = True
        #: plantas/ha contadas sobre el plano. Se conserva mientras el marco sea
        #: el que se dibujó; en cuanto alguien lo cambia a mano deja de valer,
        #: porque la cuenta ya no corresponde a lo que hay en el suelo.
        self._densidad_real = max(0.0, float(getattr(datos, "densidad_real", 0.0) or 0.0))
        #: último punto pedido a NASA POWER (latitud, longitud) y la longitud
        #: con que proponer uno nuevo; la descarga se puede cambiar en pruebas
        self.punto_nasa = None
        #: (año inicial, año final) de NASA POWER, o None para su climatología
        self.periodo_nasa = None
        self.longitud_sugerida = -76.0
        from ..gis import descargas

        self.bajar_json = descargas.bajar_json
        #: quien abre la ventana puede dar cómo dibujar las estaciones en el mapa
        self.ver_estaciones = None

        raiz = QVBoxLayout(self)
        divisor = QSplitter(qt("Horizontal"))
        divisor.addWidget(self._panel_datos(latitud, altitud, area_ha))
        divisor.addWidget(self._panel_resultados())
        divisor.setStretchFactor(0, 5)
        divisor.setStretchFactor(1, 4)
        raiz.addWidget(divisor, 1)

        fila_alertas = QHBoxLayout()
        self.lbl_alertas = QLabel()
        self.lbl_alertas.setWordWrap(True)
        self.lbl_alertas.setMinimumHeight(46)
        fila_alertas.addWidget(self.lbl_alertas, 1)
        self.btn_mojar = QPushButton(tr("Opciones para mojar más…"))
        self.btn_mojar.setToolTip(
            tr("Compara más emisores, dos laterales por fila y un emisor que moje más, con "
            "lo que cuesta cada uno en caudal, emisores y metros de lateral."))
        self.btn_mojar.clicked.connect(self.opciones_mojar)
        self.btn_mojar.setVisible(False)
        fila_alertas.addWidget(self.btn_mojar)
        raiz.addLayout(fila_alertas)

        fila = QHBoxLayout()
        self.chk_aplicar = QCheckBox(tr("Llevar el resultado a los parámetros de dibujo"))
        self.chk_aplicar.setChecked(True)
        self.chk_aplicar.setToolTip(
            tr("Al aceptar, el caudal del emisor, la separación entre emisores y la "
            "separación entre laterales pasan a la pestaña Dibujo del panel.")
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
        pestanas.addTab(self._tab_clima(latitud, altitud), tr("Clima"))
        pestanas.addTab(self._tab_cultivo(), tr("Cultivo y suelo"))
        pestanas.addTab(self._tab_sistema(area_ha), tr("Sistema y operación"))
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
        f.addRow(tr("ETo:"), self.cmb_metodo)

        self.spn_lat = _spin(-90.0, 90.0, latitud, 0.5, 3, "°")
        self.spn_lat.setToolTip(
            tr("Negativa en el hemisferio sur. Fija la radiación extraterrestre, de "
            "la que dependen Hargreaves y Penman-Monteith.")
        )
        self.spn_lat.valueChanged.connect(self.recalcular)
        f.addRow(tr("Latitud:"), self.spn_lat)

        self.spn_alt = _spin(0.0, 5000.0, altitud, 50.0, 0, "m.s.n.m.")
        self.spn_alt.valueChanged.connect(self.recalcular)
        f.addRow(tr("Altitud:"), self.spn_alt)

        self.cmb_viento = QComboBox()
        for unidad in UNIDADES_VIENTO:
            self.cmb_viento.addItem(unidad, unidad)
        self.cmb_viento.setToolTip(
            tr("Unidad en que se escribe el viento (a 2 m). CROPWAT lo da en km/día; "
            "al cambiarla se convierten los valores ya escritos."))
        self._unidad_viento = ci.VIENTO_MS
        self._guardadas = {}
        self.cmb_viento.currentIndexChanged.connect(self._al_cambiar_unidad_viento)
        f.addRow(tr("Viento en:"), self.cmb_viento)
        v.addLayout(f)

        self.tabla = QTableWidget(12, 3)
        self.tabla.setVerticalHeaderLabels(list(eto_mod.MESES))
        self.tabla.verticalHeader().setDefaultSectionSize(21)
        self.tabla.itemChanged.connect(self.recalcular)
        v.addWidget(self.tabla, 1)

        fila = QHBoxLayout()
        b_pegar = QPushButton(tr("Pegar (CROPWAT / Excel)"))
        b_pegar.setToolTip(
            tr("Pega la tabla copiada de CROPWAT («Monthly ETo Penman-Monteith» o la de "
            "lluvia) o de una hoja de Excel. Reconoce los títulos en inglés o en "
            "castellano, la fila de unidades, los nombres de los meses y la fila del "
            "promedio; sin títulos toma el orden de CROPWAT."))
        b_pegar.clicked.connect(self.pegar_clima)
        fila.addWidget(b_pegar)
        b_importar = QPushButton(tr("Importar archivo…"))
        b_importar.setToolTip(tr("Lee un .xlsx, .csv o .txt con los doce meses, una estación de "
                              "CLIMWAT (.pen, .pem, .cli, .cro) o el CSV de Climate Engine."))
        b_importar.clicked.connect(self.importar_clima)
        fila.addWidget(b_importar)
        b_nasa = QPushButton(tr("NASA POWER…"))
        b_nasa.setToolTip(
            tr("Descarga de NASA POWER el promedio mensual de temperaturas, humedad, "
            "viento a 2 m, radiación y lluvia de un punto, que se puede elegir en el "
            "mapa. Es una celda de unos 50 km, no una estación: necesita internet."))
        b_nasa.clicked.connect(self.pedir_nasa)
        b_kc = QPushButton(tr("Kc de un cultivo…"))
        b_kc.setToolTip(
            tr("Rellena la columna Kc con un valor orientativo. No es un dato de "
            "proyecto: el Kc depende del calendario del cultivo.")
        )
        b_kc.clicked.connect(self._poner_kc)
        fila.addWidget(b_kc)
        fila.addStretch(1)
        v.addLayout(fila)
        # segunda fila: de dónde sacar el clima del sitio
        fila = QHBoxLayout()
        fila.addWidget(QLabel(tr("Fuentes:")))
        fila.addWidget(b_nasa)
        b_estaciones = QPushButton(tr("Estaciones CLIMWAT…"))
        b_estaciones.setToolTip(
            tr("Elige una estación de la carpeta donde guarda lo que exporta CLIMWAT, "
            "ordenadas por distancia al sitio y con su desnivel."))
        b_estaciones.clicked.connect(self.elegir_estacion)
        fila.addWidget(b_estaciones)
        b_comparar = QPushButton(tr("Comparar fuentes…"))
        b_comparar.setToolTip(
            tr("Pone lado a lado la ETo y la lluvia de la tabla actual, de estaciones de "
            "CLIMWAT, de NASA POWER y de archivos, calculadas con el mismo método."))
        b_comparar.clicked.connect(self.comparar_fuentes)
        fila.addWidget(b_comparar)
        self.chk_pe = QCheckBox(tr("Descontar la lluvia efectiva (USDA-SCS)"))
        self.chk_pe.setChecked(True)
        self.chk_pe.setToolTip(
            tr("De la lluvia mensual saca la parte que de verdad aprovecha el "
            "cultivo, con el método que trae CROPWAT, y elige el mes de diseño "
            "por la necesidad NETA.\n\nSin esto, el mes de diseño sería el de "
            "mayor ETc, que en un clima húmedo puede ser un mes en que llueve de "
            "sobra y no hay que regar.")
        )
        self.chk_pe.toggled.connect(self.recalcular)
        fila.addStretch(1)
        v.addLayout(fila)
        # en su propia fila: junto a los botones quedaba cortada
        v.addWidget(self.chk_pe)

        self.lbl_clima = QLabel()
        self.lbl_clima.setWordWrap(True)
        self.lbl_clima.setStyleSheet(estilo.css("secundario"))
        v.addWidget(self.lbl_clima)
        return w

    def _al_cambiar_metodo(self, *_a):
        self._rehacer_tabla()
        self.recalcular()

    def _rehacer_tabla(self, desde_guardadas: bool = False):
        """Deja en la tabla solo las columnas que el método usa."""
        columnas = COLUMNAS_CLIMA[self._metodo()]
        # lo de las columnas que este método no muestra se guarda aparte: así
        # volver a un método devuelve lo escrito, y una ETo traída de CROPWAT
        # aparece al pasar a «la escribo yo»
        if not desde_guardadas:
            self._guardadas = self._todas_las_celdas()
        previos = self._guardadas
        self._silencio = True
        self.tabla.setColumnCount(len(columnas))
        self.tabla.setHorizontalHeaderLabels([self._titulo(c) for c in columnas])
        for c, clave in enumerate(columnas):
            _poner_titulo(self.tabla.horizontalHeaderItem(c), self._titulo(clave))
        for fila in range(12):
            for c, titulo in enumerate(columnas):
                valor = previos.get((fila, titulo), "")
                if not valor and titulo == "Kc":
                    valor = "1.00"
                self.tabla.setItem(fila, c, QTableWidgetItem(valor))
        self._ajustar_columnas()
        self._silencio = False

    def _ajustar_columnas(self) -> None:
        """Cada columna tan ancha como su título; si no caben, barra horizontal.

        Antes se estiraban para llenar el ancho, y con las ocho de
        Penman-Monteith los títulos quedaban cortados («nsolación (h»).
        """
        cabecera = self.tabla.horizontalHeader()
        interactivo = buscar_enum(type(cabecera), "Interactive")
        try:
            if interactivo is not None:
                for c in range(self.tabla.columnCount()):
                    cabecera.setSectionResizeMode(c, interactivo)
            self.tabla.resizeColumnsToContents()
            metrica = cabecera.fontMetrics()
            for c in range(self.tabla.columnCount()):
                item = self.tabla.horizontalHeaderItem(c)
                titulo = item.text() if item is not None else ""   # el que se ve
                ancho = max(metrica.horizontalAdvance(titulo) + 24, 64)
                if self.tabla.columnWidth(c) < ancho:
                    self.tabla.setColumnWidth(c, ancho)
            cabecera.setStretchLastSection(True)
        except (AttributeError, TypeError):
            pass
        barra = qt("ScrollBarAsNeeded")
        if barra is not None:
            self.tabla.setHorizontalScrollBarPolicy(barra)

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
                    salida[(fila, _clave(_titulo_de(cabecera)))] = item.text().strip()
        return salida

    def _todas_las_celdas(self) -> dict:
        """Las celdas a la vista más las guardadas de columnas ocultas."""
        vistas = set(self._columnas_vistas())
        todas = {k: v for k, v in getattr(self, "_guardadas", {}).items() if k[1] not in vistas}
        todas.update(self._leer_tabla_bruta())
        return todas

    def _titulo(self, clave: str) -> str:
        return f"{VIENTO} ({self._unidad_viento})" if clave == VIENTO else clave

    def _columna(self, clave: str) -> int:
        for c in range(self.tabla.columnCount()):
            cabecera = self.tabla.horizontalHeaderItem(c)
            if cabecera is not None and _clave(_titulo_de(cabecera)) == clave:
                return c
        return -1

    def _poner_unidad_viento(self, unidad: str, convertir: bool) -> None:
        """Cambia la unidad del viento; con `convertir`, también los números."""
        anterior = self._unidad_viento
        if unidad not in ci.FACTOR_VIENTO or unidad == anterior:
            return
        previo, self._silencio = self._silencio, True
        try:
            self._unidad_viento = unidad
            i = self.cmb_viento.findData(unidad)
            if i >= 0 and self.cmb_viento.currentIndex() != i:
                self.cmb_viento.blockSignals(True)
                self.cmb_viento.setCurrentIndex(i)
                self.cmb_viento.blockSignals(False)
            factor = ci.FACTOR_VIENTO[anterior] / ci.FACTOR_VIENTO[unidad]
            from ..core.unidades import leer_numero

            if convertir:
                for (fila, clave), texto in list(self._guardadas.items()):
                    if clave != VIENTO:
                        continue
                    try:
                        self._guardadas[(fila, clave)] = _formato(leer_numero(texto) * factor)
                    except ValueError:
                        pass
            c = self._columna(VIENTO)
            if c >= 0:
                _poner_titulo(self.tabla.horizontalHeaderItem(c), self._titulo(VIENTO))
                self._ajustar_columnas()
                if convertir:
                    for fila in range(self.tabla.rowCount()):
                        item = self.tabla.item(fila, c)
                        if item is None or not item.text().strip():
                            continue
                        try:
                            item.setText(_formato(leer_numero(item.text()) * factor))
                        except ValueError:
                            pass
        finally:
            self._silencio = previo

    def _al_cambiar_unidad_viento(self, *_a):
        self._poner_unidad_viento(self.cmb_viento.currentData() or ci.VIENTO_MS, True)
        self.recalcular()

    def viento_ms(self, fila: int) -> Optional[float]:
        v = self._celda(fila, VIENTO)
        return None if v is None else v * ci.FACTOR_VIENTO[self._unidad_viento]

    def _aviso_viento(self) -> str:
        if self._metodo() not in eto_mod.METODOS_PENMAN:
            return ""
        vientos = [self.viento_ms(i) for i in range(12)]
        vientos = [x for x in vientos if x is not None]
        if vientos and max(vientos) > 20.0:
            return (tr("Viento de {max_vientos:.0f} m/s: ¿no estará en km/día? Revise la unidad del viento.").format(max_vientos=max(vientos)))
        return ""

    # --- traer el clima de CROPWAT o de Excel ----------------------------

    def _columnas_vistas(self) -> List[str]:
        return [_clave(_titulo_de(self.tabla.horizontalHeaderItem(c)))
                for c in range(self.tabla.columnCount())
                if self.tabla.horizontalHeaderItem(c) is not None]

    def pegar_clima(self, texto: Optional[str] = None) -> Optional[ci.TablaClima]:
        """Pega la tabla del portapapeles (o `texto`)."""
        if not isinstance(texto, str):
            from qgis.PyQt.QtWidgets import QApplication

            texto = QApplication.clipboard().text()
        if not (texto or "").strip():
            self._avisar_importacion("El portapapeles está vacío: copie antes la tabla "
                                     "en CROPWAT o en Excel.")
            return None
        return self.poner_clima(ci.leer_texto(texto, self._columnas_vistas()))

    def importar_clima(self, ruta: Optional[str] = None) -> Optional[ci.TablaClima]:
        """Lee un .xlsx, .csv o .txt (pide el archivo si no se da)."""
        if not isinstance(ruta, str):
            from qgis.PyQt.QtWidgets import QFileDialog

            ruta, _f = QFileDialog.getOpenFileName(
                self, tr("Importar el clima"), "",
                tr("Clima (*.xlsx *.xlsm *.csv *.txt *.pen *.pem *.cli *.cro);;"
                "CLIMWAT o CROPWAT (*.pen *.pem *.cli *.cro);;"
                "Hojas de cálculo y texto (*.xlsx *.xlsm *.csv *.txt);;Todos (*)"))
            if not ruta:
                return None
        try:
            tabla = ci.leer_archivo(ruta, self._columnas_vistas())
        except (OSError, ValueError, KeyError) as e:
            self._avisar_importacion(tr("No se pudo leer el archivo: {e}").format(e=e))
            return None
        return self.poner_clima(tabla)

    def poner_clima(self, tabla: ci.TablaClima) -> Optional[ci.TablaClima]:
        """Lleva a la pestaña lo leído: método, unidad, latitud y valores."""
        utiles = [c for c in tabla.columnas if c in COLUMNA_DE_IMPORTADA]
        if not utiles:
            self._avisar_importacion("No se reconoció ninguna columna de clima. "
                                     + " ".join(tabla.avisos))
            return None
        previo, self._silencio = self._silencio, True
        try:
            if tabla.latitud is not None and -90 <= tabla.latitud <= 90:
                self.spn_lat.setValue(tabla.latitud)
            if tabla.altitud is not None and 0 <= tabla.altitud <= 5000:
                self.spn_alt.setValue(tabla.altitud)
            ci.sol_en_horas(tabla, self.spn_lat.value())
            if ci.VIENTO in utiles:
                self._poner_unidad_viento(tabla.unidad_viento, convertir=True)
            # el método solo cambia si llegó clima (la tabla de lluvia sola no)
            if set(utiles) & {ci.T_MAX, ci.T_MIN, ci.ETO}:
                sugerido = tabla.metodo_sugerido()
                if sugerido == "penman" and self._metodo() in eto_mod.METODOS_PENMAN:
                    sugerido = self._metodo()     # se respeta la variante elegida
                i = self.cmb_metodo.findData(sugerido)
                if i >= 0 and i != self.cmb_metodo.currentIndex():
                    self.cmb_metodo.setCurrentIndex(i)
            self._guardadas = self._todas_las_celdas()
            for (mes, col), valor in tabla.valores.items():
                clave = COLUMNA_DE_IMPORTADA.get(col)
                if clave is not None:
                    self._guardadas[(mes, clave)] = _formato(valor)
            self._rehacer_tabla(desde_guardadas=True)
        finally:
            self._silencio = previo
        self.recalcular()
        nombres = {ci.T_MAX: "T máx", ci.T_MIN: "T mín", ci.HR: "humedad",
                   ci.VIENTO: tr("viento en {tabla_unidad_vient}").format(tabla_unidad_vient=tabla.unidad_viento), ci.SOL: "insolación",
                   ci.RAD: "radiación", ci.ETO: "ETo", ci.LLUVIA: "lluvia", ci.KC: "Kc"}
        texto = (f"Se leyeron {tabla.meses} meses"
                 + (tr(" de {tabla_fuente}").format(tabla_fuente=tabla.fuente) if tabla.fuente else "") + ": "
                 + ", ".join(nombres[c] for c in utiles) + ".")
        texto += self._comparar_eto(tabla)
        if ci.RAD in utiles and ci.SOL in utiles:
            texto += " Con la radiación, la insolación queda de referencia."
        if tabla.latitud is not None:
            texto += tr(" Latitud {tabla_latitud:.2f}°.").format(tabla_latitud=tabla.latitud)
        if tabla.avisos:
            texto += " " + " ".join(tabla.avisos)
        self._avisar_importacion(texto)
        return tabla

    # --- opciones para mojar más ----------------------------------------

    def opciones_mojar(self) -> None:
        """Ventana con las opciones; la elegida pasa a la pestaña Sistema."""
        opciones = ag.opciones_humedecido(self.datos())
        if not opciones:
            return
        ventana = DialogoMojar(self, opciones, self.resultado)
        if ventana.exec():
            self.aplicar_opcion(ventana.elegida())

    def aplicar_opcion(self, op) -> None:
        if op is None:
            return
        previo, self._silencio = self._silencio, True
        try:
            self.spn_lat_fila.setValue(op.laterales_por_fila)
            if self.modo_n() == "separacion":
                self._poner_separacion(op.separacion_emisores)
            else:
                self.spn_n.setValue(max(1, int(round(op.n_emisores))))
            self.spn_dm.setValue(op.diametro_mojado)
        finally:
            self._silencio = previo
        self.recalcular()

    # --- NASA POWER -----------------------------------------------------

    def pedir_nasa(self) -> None:
        """Ventanita de las coordenadas: descargar ya o elegir el punto en el mapa."""
        lat, lon = self.punto_nasa or (self.spn_lat.value(), self.longitud_sugerida)
        ventana = DialogoNasaPower(self, lat, lon, self.periodo_nasa)
        codigo = ventana.exec()
        if codigo:
            self.periodo_nasa = ventana.periodo()
        if codigo == ventana.MAPA:
            # esta ventana es modal: se cierra con su código y la acción la
            # vuelve a abrir cuando se haya hecho clic en el mapa
            self.done(self.PUNTO)
        elif codigo:
            self.descargar_nasa(*ventana.punto())

    def descargar_nasa(self, latitud: float, longitud: float,
                       altitud: Optional[float] = None) -> Optional[ci.TablaClima]:
        """Baja el clima del punto (del periodo elegido, si hay) y lo pone en la tabla."""
        from ..core import nasa_power as nasa

        self.punto_nasa = (round(latitud, 4), round(longitud, 4))
        if altitud is not None and 0 <= altitud <= 5000:
            self.spn_alt.setValue(altitud)
        try:
            url = nasa.url(latitud, longitud, *(self.periodo_nasa or (None, None)))
        except ValueError as e:
            self._avisar_importacion(str(e))
            return None
        self._avisar_importacion(tr("Descargando de NASA POWER ({latitud:.4f}, {longitud:.4f})…").format(latitud=latitud, longitud=longitud))
        tabla = self._bajar_nasa(url, latitud, longitud, self.spn_alt.value() or altitud)
        if isinstance(tabla, str):
            self._avisar_importacion(tabla)
            return None
        return self.poner_clima(tabla)

    def _bajar_nasa(self, url: str, latitud: float, longitud: float, altitud):
        """La tabla de NASA POWER, o el texto del error."""
        from qgis.PyQt.QtWidgets import QApplication

        from ..core import nasa_power as nasa
        from ..gis import descargas

        cursor = qt("WaitCursor")
        if cursor is not None:
            QApplication.setOverrideCursor(cursor)
        try:
            QApplication.processEvents()
            datos = self.bajar_json(url)
        except descargas.ErrorDescarga as e:
            return (tr("No se pudo descargar de NASA POWER: {e}. Revise la conexión a internet o el proxy en Configuración ▸ Opciones ▸ Red.").format(e=e))
        finally:
            if cursor is not None:
                QApplication.restoreOverrideCursor()
        tabla = nasa.leer_respuesta(datos, altitud)
        if not tabla.valores:
            return " ".join(tabla.avisos) or "NASA POWER no devolvió datos."
        tabla.latitud = latitud
        tabla.avisos.insert(0, tr("Punto {latitud:.4f}, {longitud:.4f}.").format(latitud=latitud, longitud=longitud))
        return tabla

    # --- estaciones de CLIMWAT y comparación de fuentes --------------------

    def _punto_del_sitio(self):
        """(lat, lon) para ordenar estaciones y pedir a NASA: el último punto o la vista."""
        return self.punto_nasa or (self.spn_lat.value(), self.longitud_sugerida)

    def _abrir_estaciones(self):
        from .dialogo_estaciones import DialogoEstaciones, carpeta_guardada

        lat, lon = self._punto_del_sitio()
        alt = self.spn_alt.value() or None
        ventana = DialogoEstaciones(self, lat, lon, alt, carpeta_guardada(),
                                    self.ver_estaciones)
        if not ventana.exec():
            return None
        return ventana.estacion()

    def elegir_estacion(self) -> Optional[ci.TablaClima]:
        """Una estación de la biblioteca de CLIMWAT, a la tabla."""
        e = self._abrir_estaciones()
        if e is None:
            return None
        tabla = self.importar_clima(e.ruta)
        if tabla is not None and e.distancia_km is not None:
            texto = tr(" Estación a {e_distancia_km:.1f} km").format(e_distancia_km=e.distancia_km)
            if e.desnivel_m is not None:
                texto += tr(", {e_desnivel_m:+.0f} m de desnivel").format(e_desnivel_m=e.desnivel_m)
            self._avisar_importacion(self.ultimo_aviso_importacion + texto + ".")
        return tabla

    def tabla_actual(self) -> ci.TablaClima:
        """Lo que hay ahora en la pestaña, como si se hubiera importado."""
        inversa = {v: k for k, v in COLUMNA_DE_IMPORTADA.items()}
        tabla = ci.TablaClima(unidad_viento=self._unidad_viento, latitud=self.spn_lat.value(),
                              altitud=self.spn_alt.value(), fuente="Tabla actual")
        for (fila, titulo), texto in self._todas_las_celdas().items():
            col = inversa.get(_clave(titulo))
            if col is None or col == ci.KC:
                continue
            try:
                tabla.valores[(int(fila), col)] = float(str(texto).replace(",", "."))
            except ValueError:
                continue
        tabla.columnas = [c for c in (ci.T_MAX, ci.T_MIN, ci.HR, ci.VIENTO, ci.SOL, ci.RAD,
                                      ci.ETO, ci.LLUVIA)
                          if any(k[1] == c for k in tabla.valores)]
        return tabla

    def comparar_fuentes(self) -> None:
        """Ventana con las fuentes lado a lado; la elegida pasa a la tabla."""
        from qgis.PyQt.QtWidgets import QFileDialog

        from ..core import nasa_power as nasa
        from .dialogo_estaciones import DialogoComparar

        ventana = DialogoComparar(self, self._metodo(), self.spn_lat.value(),
                                  self.spn_alt.value(), self.tabla_actual())
        self.ventana_comparar = ventana

        def con_estacion():
            e = self._abrir_estaciones()
            if e is not None:
                ventana.anadir(f"CLIMWAT {e.nombre}", ci.leer_archivo(e.ruta))

        def con_nasa():
            lat, lon = self._punto_del_sitio()
            try:
                url = nasa.url(lat, lon, *(self.periodo_nasa or (None, None)))
            except ValueError as e:
                ventana.lbl_resumen.setText(str(e))
                return
            tabla = self._bajar_nasa(url, lat, lon, self.spn_alt.value() or None)
            if isinstance(tabla, str):
                ventana.lbl_resumen.setText(tabla)
            else:
                ventana.anadir(tabla.fuente, tabla)

        def con_archivo():
            ruta, _f = QFileDialog.getOpenFileName(
                self, tr("Añadir una fuente"), "",
                tr("Clima (*.xlsx *.xlsm *.csv *.txt *.pen *.pem *.cli *.cro);;Todos (*)"))
            if not ruta:
                return
            try:
                tabla = ci.leer_archivo(ruta, self._columnas_vistas())
            except (OSError, ValueError, KeyError) as e:
                ventana.lbl_resumen.setText(tr("No se pudo leer el archivo: {e}").format(e=e))
                return
            import os

            ventana.anadir(tabla.fuente or os.path.basename(ruta), tabla)

        ventana.boton(tr("+ Estación CLIMWAT…"), con_estacion)
        ventana.boton(tr("+ NASA POWER"), con_nasa,
                      tr("En el último punto pedido a NASA POWER o, si no, en el centro de la vista."))
        ventana.boton(tr("+ Archivo…"), con_archivo, tr("Climate Engine, Excel, CSV o CLIMWAT."))
        ventana.terminar_botones()
        self.acciones_comparar = (con_estacion, con_nasa, con_archivo)
        if not ventana.exec():
            return
        f = ventana.elegida()
        if f is not None and f.nombre != "Tabla actual":
            self.poner_clima(f.tabla)

    def _comparar_eto(self, tabla: ci.TablaClima) -> str:
        """Si el archivo traía la ETo y el plugin la calcula, las dos medias.

        Con Penman-Monteith se da también la de la variante de CROPWAT: la
        diferencia con CLIMWAT casi siempre es esa (presiones de vapor con la T media).
        """
        if ci.ETO not in tabla.columnas or self._metodo() == "manual":
            return ""
        traida = [tabla.valor(m, ci.ETO) for m in range(12)]
        calculada = list(getattr(self, "_eto", None) or [])
        if None in traida or len(calculada) != 12 or None in calculada:
            return ""
        a, b = sum(traida) / 12.0, sum(calculada) / 12.0
        texto = (tr(" ETo media del archivo {a:.2f} mm/d; calculada aquí ({cmb_metodo_current}) {b:.2f} mm/d").format(a=a, cmb_metodo_current=self.cmb_metodo.currentText(), b=b))
        if self._metodo() == "penman":
            serie = self.serie_clima()
            serie.metodo = eto_mod.PENMAN_CROPWAT
            otra = serie.eto_mensual()
            if None not in otra:
                c = sum(otra) / 12.0
                texto += (tr("; como CROPWAT {c:.2f} mm/d. La diferencia es de criterio: FAO-56 calcula la presión de vapor de saturación con la T máx y la mínima, CROPWAT con la media, que da menos ETo. Para cuadrar con CROPWAT elija «Penman-Monteith como CROPWAT»").format(c=c))
        return texto + "."

    def _avisar_importacion(self, texto: str) -> None:
        self.ultimo_aviso_importacion = texto
        self.lbl_clima.setText(texto)

    def _metodo(self) -> str:
        return self.cmb_metodo.currentData() or "manual"

    def _celda(self, fila: int, titulo: str) -> Optional[float]:
        from ..core.unidades import leer_numero

        for c in range(self.tabla.columnCount()):
            cabecera = self.tabla.horizontalHeaderItem(c)
            if cabecera is None or _clave(_titulo_de(cabecera)) != _clave(titulo):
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
        elegido, ok = QInputDialog.getItem(self, tr("Kc orientativo"), tr("Cultivo:"), cultivos, 0, False)
        if not ok:
            return
        self.txt_cultivo.setText(elegido)
        valores = eto_mod.kc_por_defecto(elegido)
        self._silencio = True
        for c in range(self.tabla.columnCount()):
            cabecera = self.tabla.horizontalHeaderItem(c)
            if cabecera is not None and _titulo_de(cabecera) == "Kc":
                for fila in range(12):
                    self.tabla.setItem(fila, c, QTableWidgetItem(f"{valores[fila]:.2f}"))
        self._silencio = False
        self.recalcular()

    # --- cultivo y suelo ------------------------------------------------

    def _tab_cultivo(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox(tr("Plantación"))
        f = QFormLayout(g)
        self.txt_cultivo = QLineEdit()
        self.txt_cultivo.setPlaceholderText(tr("palma aceitera, cacao…"))
        f.addRow(tr("Cultivo:"), self.txt_cultivo)
        self.spn_sp = _spin(0.1, 50.0, 9.0, 0.5, 2, "m")
        f.addRow(tr("Entre plantas:"), self.spn_sp)
        self.spn_sf = _spin(0.1, 50.0, 7.8, 0.5, 2, "m")
        f.addRow(tr("Entre filas:"), self.spn_sf)
        self.lbl_marco = QLabel()
        f.addRow(tr("Marco:"), self.lbl_marco)
        self.spn_sombra = _spin(0.05, 1.0, 0.60, 0.05, 2)
        self.spn_sombra.setToolTip(
            tr("Fracción del marco que cubre la copa al mediodía en el mes punta.")
        )
        f.addRow(tr("Área sombreada:"), self.spn_sombra)
        v.addWidget(g)

        g = QGroupBox(tr("Coeficiente de localización (Kl)"))
        f = QFormLayout(g)
        self.cmb_kl = QComboBox()
        self.cmb_kl.addItem("Media de los dos centrales (Pizarro)", ag.PROMEDIO_CENTRAL)
        for clave, (nombre, _f) in ag.FORMULAS_KL.items():
            self.cmb_kl.addItem(nombre, clave)
        self.cmb_kl.addItem("Lo escribo yo", ag.MANUAL)
        f.addRow(tr("Método:"), self.cmb_kl)
        self.spn_kl = _spin(0.05, 1.0, 0.75, 0.05, 3)
        f.addRow(tr("Kl a mano:"), self.spn_kl)
        self.lbl_kl = QLabel()
        self.lbl_kl.setWordWrap(True)
        self.lbl_kl.setStyleSheet(estilo.css("secundario"))
        f.addRow(self.lbl_kl)
        v.addWidget(g)

        g = QGroupBox(tr("Agua y eficiencia"))
        f = QFormLayout(g)
        self.spn_ce_agua = _spin(0.0, 20.0, 0.0, 0.1, 3, "dS/m")
        f.addRow(tr("CE del agua:"), self.spn_ce_agua)
        self.spn_ce_suelo = _spin(0.0, 30.0, 0.0, 0.5, 3, "dS/m")
        self.spn_ce_suelo.setToolTip(
            tr("CE del extracto de saturación que el cultivo tolera sin perder "
            "rendimiento (tablas de Ayers y Westcot).")
        )
        f.addRow(tr("CE que tolera el cultivo:"), self.spn_ce_suelo)
        self.spn_ea = _spin(0.30, 1.0, 0.90, 0.01, 2)
        f.addRow(tr("Eficiencia de aplicación:"), self.spn_ea)
        self.spn_cu = _spin(0.50, 1.0, 0.90, 0.01, 2)
        f.addRow(tr("Coeficiente de uniformidad:"), self.spn_cu)
        self.cmb_convenio = QComboBox()
        self.cmb_convenio.addItem("Solo la eficiencia (FAO, Keller)", "ea")
        self.cmb_convenio.addItem("Eficiencia × uniformidad (Pizarro)", "cu_ea")
        self.cmb_convenio.addItem("CU × (1 − K), K = máx(1 − Ea; LR) (Keller, Monge)", "cu_k")
        self.cmb_convenio.setToolTip(
            tr("Los dos convenios están en la literatura y dan resultados distintos. "
            "Elegirlo explícitamente evita contar la uniformidad dos veces.")
        )
        f.addRow(tr("Convenio:"), self.cmb_convenio)
        v.addWidget(g)

        g = QGroupBox(tr("Suelo (opcional)"))
        f = QFormLayout(g)
        self.cmb_textura = QComboBox()
        self.cmb_textura.setEditable(True)
        self.cmb_textura.addItems(["", "Arenoso", "Arenoso franco", "Franco arenoso", "Franco",
                                   "Franco limoso", "Franco arcillo arenoso",
                                   "Franco arcilloso", "Arcillo arenoso", "Arcilloso"])
        self.cmb_textura.setToolTip(tr("La textura del análisis de suelos. Solo se informa: va "
                                    "al resumen del diseño y al plano."))
        f.addRow(tr("Tipo de suelo:"), self.cmb_textura)
        self.spn_cc = _spin(0.0, 60.0, 0.0, 1.0, 1, "%")
        f.addRow(tr("Capacidad de campo:"), self.spn_cc)
        self.spn_pmp = _spin(0.0, 40.0, 0.0, 1.0, 1, "%")
        f.addRow(tr("Punto de marchitez:"), self.spn_pmp)
        self.spn_prof = _spin(0.1, 3.0, 0.6, 0.1, 2, "m")
        f.addRow(tr("Profundidad de raíces:"), self.spn_prof)
        self.spn_agot = _spin(0.1, 0.8, 0.40, 0.05, 2)
        f.addRow(tr("Agotamiento permisible:"), self.spn_agot)
        self.spn_infil = _spin(0.0, 200.0, 0.0, 1.0, 1, "mm/h")
        self.spn_infil.setToolTip(
            tr("Velocidad de infiltración básica. En aspersión decide si la "
            "pluviometría del sistema encharca.")
        )
        f.addRow(tr("Infiltración básica:"), self.spn_infil)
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
        f.addRow(tr("Sistema:"), self.cmb_sistema)
        v.addLayout(f)

        self.g_localizado = QGroupBox(tr("Emisores"))
        f = QFormLayout(self.g_localizado)
        self._form_localizado = f
        # 0.90: el gotero o el microaspersor se elige ya aquí, del catálogo de
        # emisores; pone su caudal (y en un microaspersor, lo que moja) y es el
        # mismo que pasa al panel para dibujar
        self.cmb_emisor = QComboBox()
        self.cmb_emisor.setAccessibleName("Emisor del catálogo")
        self.cmb_emisor.setToolTip(
            tr("El emisor del catálogo de emisores: pone su caudal nominal y, en un "
            "microaspersor, el diámetro mojado de su ficha. Al aceptar, es el que queda "
            "elegido para dibujar. Si cambia el caudal a mano, vuelve a «a mano»."))
        # 0.97: con las cintas el catálogo pasa de cien goteros: se filtra por
        # modelo (la línea, sin el caudal) y por texto
        self.cmb_familia = QComboBox()
        self.cmb_familia.setAccessibleName("Modelo del emisor")
        self.cmb_familia.setToolTip(tr("Deja en la lista de abajo solo los de ese modelo o línea."))
        self.txt_buscar_emisor = QLineEdit()
        self.txt_buscar_emisor.setAccessibleName("Buscar emisor")
        self.txt_buscar_emisor.setPlaceholderText(tr("Buscar: 508, 16 mm, 1 L/h…"))
        self.txt_buscar_emisor.setClearButtonEnabled(True)
        self.txt_buscar_emisor.setToolTip(
            tr("Deja solo los que tienen todas las palabras escritas en su nombre o caudal."))
        fila_modelo = QHBoxLayout()
        fila_modelo.addWidget(self.cmb_familia, 1)
        fila_modelo.addWidget(self.txt_buscar_emisor, 1)
        f.addRow(tr("Modelo:"), fila_modelo)
        f.addRow(tr("Gotero del catálogo:"), self.cmb_emisor)
        self.cmb_familia.currentIndexChanged.connect(lambda _i: self._llenar_emisores())
        self.txt_buscar_emisor.textChanged.connect(lambda _t: self._llenar_emisores())
        self.spn_q = _spin(0.1, 5000.0, 8.0, 0.5, 2, "L/h")
        f.addRow(tr("Caudal del emisor:"), self.spn_q)
        # 0.94: la separación entre goteros viene del gotero (las de fábrica
        # de una línea de goteo) y los emisores por planta salen de ella
        self.cmb_sep_fabrica = QComboBox()
        self.cmb_sep_fabrica.setAccessibleName("Separaciones de fábrica del gotero")
        self.cmb_sep_fabrica.setToolTip(
            tr("Las separaciones entre goteros con que se fabrica la línea elegida. Un "
            "gotero de botón no tiene: se pincha donde se quiera."))
        self.spn_sep = _spin(0.05, 20.0, 0.5, 0.05, 2, "m")
        self.spn_sep.setAccessibleName("Separación entre emisores")
        self.spn_sep.setToolTip(tr("Distancia entre dos emisores seguidos del lateral."))
        fila_sep = QHBoxLayout()
        fila_sep.addWidget(self.spn_sep, 1)
        fila_sep.addWidget(self.cmb_sep_fabrica, 1)
        f.addRow(tr("Separación entre emisores:"), fila_sep)
        self.cmb_modo_n = QComboBox()
        self.cmb_modo_n.setAccessibleName("Cómo se cuentan los emisores por planta")
        self.cmb_modo_n.addItem("Según la separación", "separacion")
        self.cmb_modo_n.addItem("A mano", "mano")
        self.cmb_modo_n.setToolTip(
            tr("Según la separación: entre plantas ÷ separación, por cada lateral de la "
            "fila. En una línea de goteo no tiene por qué ser entero. A mano: se "
            "escribe y la separación sale de la cuenta al revés."))
        self.spn_n = QSpinBox()
        self.spn_n.setRange(1, 64)
        self.spn_n.setValue(4)
        self.lbl_n = QLabel()
        self.lbl_n.setAccessibleName("Emisores por planta calculados")
        fila_n = QHBoxLayout()
        fila_n.addWidget(self.cmb_modo_n)
        fila_n.addWidget(self.spn_n)
        fila_n.addWidget(self.lbl_n, 1)
        f.addRow(tr("Emisores por planta:"), fila_n)
        self.spn_lat_fila = QSpinBox()
        self.spn_lat_fila.setRange(1, 2)
        self.spn_lat_fila.setValue(1)
        self.spn_lat_fila.setToolTip(
            tr("Uno por fila, o dos a los lados de la fila: dos franjas mojadas en vez de "
            "una. Los emisores por planta se reparten entre los dos."))
        f.addRow(tr("Laterales por fila:"), self.spn_lat_fila)
        self.spn_entre = _spin(0.1, 10.0, 1.0, 0.1, 2, "m")
        self.spn_entre.setToolTip(tr("Separación entre los dos laterales de una misma fila."))
        f.addRow(tr("Entre los dos laterales:"), self.spn_entre)
        self.spn_lat_fila.valueChanged.connect(
            lambda v: self.spn_entre.setEnabled(v >= 2))
        self.spn_entre.setEnabled(False)
        self.spn_dm = _spin(0.1, 20.0, 1.4, 0.1, 2, "m")
        self.spn_dm.setToolTip(tr("Diámetro del bulbo húmedo o del microaspersor."))
        f.addRow(tr("Diámetro mojado:"), self.spn_dm)
        self.cmb_referencia = QComboBox()
        self.cmb_referencia.addItem("Sobre el marco de plantación", "marco")
        self.cmb_referencia.addItem("Sobre la superficie sombreada", "sombreada")
        self.cmb_referencia.setToolTip(
            tr("En cultivos de marco ancho la referencia cambia el resultado por "
            "completo: referido al marco harían falta muchos más emisores.")
        )
        f.addRow(tr("% humedecido medido:"), self.cmb_referencia)
        self.spn_objetivo = _spin(0.0, 100.0, 0.0, 5.0, 0, "%")
        self.spn_objetivo.setToolTip(
            tr("0 = el habitual del sistema: 33% en goteo, 50% en microaspersión.")
        )
        f.addRow(tr("% humedecido exigido:"), self.spn_objetivo)
        v.addWidget(self.g_localizado)

        self.g_aspersion = QGroupBox(tr("Aspersores"))
        f = QFormLayout(self.g_aspersion)
        self.cmb_aspersor = QComboBox()
        self.cmb_aspersor.addItem("(escribir el caudal a mano)", None)
        for e in (getattr(self.catalogo, "emisores", None) or []):
            if e.tipo == "aspersor":
                self.cmb_aspersor.addItem(e.etiqueta(), e)
        self.cmb_aspersor.setToolTip(tr("El aspersor del catálogo: pone su caudal nominal y su "
                                     "diámetro mojado (dos veces el radio de la ficha)."))
        f.addRow(tr("Aspersor del catálogo:"), self.cmb_aspersor)
        self.spn_sa = _spin(1.0, 60.0, 12.0, 1.0, 2, "m")
        f.addRow(tr("Entre aspersores:"), self.spn_sa)
        self.spn_sl = _spin(1.0, 60.0, 12.0, 1.0, 2, "m")
        f.addRow(tr("Entre laterales:"), self.spn_sl)
        self.spn_qa = _spin(10.0, 20000.0, 1500.0, 50.0, 1, "L/h")
        f.addRow(tr("Caudal del aspersor:"), self.spn_qa)
        self.spn_cambio = _spin(0.0, 5.0, 0.5, 0.1, 2, "h")
        f.addRow(tr("Tiempo de cambio de postura:"), self.spn_cambio)
        self.spn_cambio.setToolTip(tr("0 en un sistema fijo (cobertura total): no se mueve nada "
                                   "entre turnos."))
        self.spn_diam_asp = _spin(0.0, 200.0, 0.0, 1.0, 1, "m")
        self.spn_diam_asp.setToolTip(tr("Diámetro mojado de la ficha. 0 = no comprobar el marco."))
        f.addRow(tr("Diámetro mojado:"), self.spn_diam_asp)
        self.spn_viento_asp = _spin(0.0, 15.0, 0.0, 0.5, 1, "m/s")
        self.spn_viento_asp.setToolTip(
            tr("Viento medio en las horas de riego. La separación máxima es 60 % del "
            "diámetro mojado hasta 2 m/s, 50 % hasta 4 m/s y 40 % con más viento."))
        f.addRow(tr("Viento medio:"), self.spn_viento_asp)
        v.addWidget(self.g_aspersion)
        self.cmb_aspersor.currentIndexChanged.connect(self._al_elegir_aspersor)
        self.cmb_emisor.currentIndexChanged.connect(self._al_elegir_emisor)
        self.spn_q.valueChanged.connect(self._al_teclear_caudal)
        self.spn_dm.valueChanged.connect(self._al_teclear_caudal)

        g = QGroupBox(tr("Operación"))
        f = QFormLayout(g)
        self.spn_intervalo = _spin(0.1, 30.0, 1.0, 0.5, 2, tr("días"))
        f.addRow(tr("Intervalo entre riegos:"), self.spn_intervalo)
        self.spn_jornada = _spin(1.0, 24.0, 18.0, 1.0, 1, tr("h/día"))
        f.addRow(tr("Jornada de riego:"), self.spn_jornada)
        # 0.101: los turnos pueden quedar fijados (los pone «Turnos de riego»
        # al aplicar un reparto con otro número)
        self.chk_turnos_fijos = QCheckBox(tr("Fijar"))
        self.chk_turnos_fijos.setToolTip(
            tr("Sin marcar, los turnos que quepan en la jornada con ese tiempo de riego. "
            "Marcado, los que se escriban. «Turnos de riego» lo marca al aplicar un "
            "reparto con otro número de turnos."))
        self.spn_turnos_fijos = QSpinBox()
        self.spn_turnos_fijos.setRange(1, 99)
        self.spn_turnos_fijos.setEnabled(False)
        self.chk_turnos_fijos.toggled.connect(self.spn_turnos_fijos.setEnabled)
        fila_turnos = QHBoxLayout()
        fila_turnos.addWidget(self.chk_turnos_fijos)
        fila_turnos.addWidget(self.spn_turnos_fijos, 1)
        f.addRow(tr("Turnos:"), fila_turnos)
        self.chk_turnos_fijos.toggled.connect(lambda _c: self.recalcular())
        self.spn_turnos_fijos.valueChanged.connect(lambda _v: self.recalcular())
        self.spn_area = _spin(0.01, 100000.0, max(0.01, area_ha), 1.0, 2, "ha")
        self.cmb_area = QComboBox()
        self.cmb_area.setAccessibleName("De dónde sale la superficie a regar")
        self.cmb_area.setToolTip(
            tr("De dónde sale la superficie: el área del fundo (de entrada, mientras no hay "
            "subunidades), la de las subunidades de riego dibujadas, o escrita a mano. "
            "Se vuelve a medir cada vez que se abre la ventana."))
        for clave, titulo in (("fundo", "Fundo"), ("subunidades", "Subunidades de riego")):
            if clave in self._areas:
                self.cmb_area.addItem(f"{titulo} ({self._areas[clave]:.2f} ha)", clave)
        self.cmb_area.addItem("Escrita a mano", "mano")
        fila_area = QHBoxLayout()
        fila_area.addWidget(self.cmb_area, 1)
        fila_area.addWidget(self.spn_area, 1)
        f.addRow(tr("Superficie a regar:"), fila_area)
        self._poner_origen_area("fundo" if "fundo" in self._areas
                                else "subunidades" if "subunidades" in self._areas else "mano")
        self.cmb_area.currentIndexChanged.connect(self._al_elegir_origen_area)
        self.spn_area.valueChanged.connect(self._al_teclear_area)
        v.addWidget(g)
        v.addStretch(1)

        for widget in (
            self.spn_q, self.spn_dm, self.spn_objetivo, self.spn_sa, self.spn_sl,
            self.spn_entre,
            self.spn_qa, self.spn_cambio, self.spn_intervalo, self.spn_jornada,
            self.spn_diam_asp, self.spn_viento_asp,
            self.spn_area,
        ):
            widget.valueChanged.connect(self.recalcular)
        self.spn_n.valueChanged.connect(self.recalcular)
        self.spn_sep.valueChanged.connect(self._al_teclear_separacion)
        self.cmb_sep_fabrica.currentIndexChanged.connect(self._al_elegir_separacion)
        self.cmb_modo_n.currentIndexChanged.connect(self._al_cambiar_modo_n)
        self.spn_lat_fila.valueChanged.connect(self.recalcular)
        self.cmb_referencia.currentIndexChanged.connect(self.recalcular)
        self._poner_modo_n("mano")
        self._al_cambiar_sistema()
        return _desplazable(w)

    def _al_elegir_aspersor(self, *_a):
        e = self.cmb_aspersor.currentData()
        if e is None:
            return
        self.spn_qa.setValue(e.q_nom_lh)
        if getattr(e, "radio_m", 0) > 0:
            self.spn_diam_asp.setValue(2.0 * e.radio_m)

    # --- la superficie a regar -----------------------------------------

    def origen_area(self) -> str:
        return self.cmb_area.currentData() or "mano"

    def _poner_origen_area(self, origen: str) -> None:
        """Elige el origen y, si es una capa, pone su superficie."""
        i = self.cmb_area.findData(origen)
        if i < 0:
            i = self.cmb_area.findData("mano")
        self.cmb_area.blockSignals(True)
        self.cmb_area.setCurrentIndex(i)
        self.cmb_area.blockSignals(False)
        area = self._areas.get(self.origen_area())
        if area:
            self._poniendo_area = True
            try:
                self.spn_area.setValue(area)
            finally:
                self._poniendo_area = False

    def _al_elegir_origen_area(self, *_a):
        self._poner_origen_area(self.origen_area())
        self.recalcular()

    def _al_teclear_area(self, *_a):
        """Otra superficie que la de la capa elegida: pasa a «escrita a mano»."""
        if getattr(self, "_poniendo_area", False) or self._silencio:
            return
        area = self._areas.get(self.origen_area())
        if area and abs(self.spn_area.value() - area) > 0.005:
            i = self.cmb_area.findData("mano")
            self.cmb_area.blockSignals(True)
            self.cmb_area.setCurrentIndex(i)
            self.cmb_area.blockSignals(False)

    def _origen_guardado(self, datos) -> str:
        """El origen de la superficie de un diseño guardado.

        Los de antes de la 0.90 no lo traen: si su superficie es la de una capa
        (o la de 1 ha que se ponía sin capas), sale de la capa; si no, se tecleó
        y se respeta."""
        origen = getattr(datos, "area_origen", "") or ""
        if origen:
            return origen
        guardada = float(getattr(datos, "area_total_ha", 0.0) or 0.0)
        for clave in ("subunidades", "fundo"):
            area = self._areas.get(clave)
            if area and abs(area - guardada) <= max(0.005, 0.01 * area):
                return clave
        if abs(guardada - 1.0) < 1e-9:
            return "fundo" if "fundo" in self._areas else (
                "subunidades" if "subunidades" in self._areas else "mano")
        return "mano"

    # --- el emisor del catálogo ----------------------------------------

    MANO = "(escribir el caudal a mano)"

    def _tipo_emisor(self) -> str:
        return "microaspersor" if self._sistema() == ag.Sistema.MICROASPERSION else "gotero"

    TODOS_MODELOS = "Todos los modelos"

    def _emisores_del_tipo(self):
        tipo = self._tipo_emisor()
        return [e for e in (getattr(self.catalogo, "emisores", None) or []) if e.tipo == tipo]

    def _llenar_familias(self, elegir: str = "") -> None:
        """Los modelos de los emisores del tipo, en el orden del catálogo."""
        actual = elegir if elegir else (self.cmb_familia.currentData() or "")
        familias = []
        for e in self._emisores_del_tipo():
            fam = familia_emisor(e.nombre)
            if fam not in familias:
                familias.append(fam)
        self.cmb_familia.blockSignals(True)
        self.cmb_familia.clear()
        self.cmb_familia.addItem(self.TODOS_MODELOS, "")
        for fam in familias:
            n = sum(1 for e in self._emisores_del_tipo() if familia_emisor(e.nombre) == fam)
            self.cmb_familia.addItem(f"{fam} ({n})", fam)
        i = self.cmb_familia.findData(actual) if actual else 0
        self.cmb_familia.setCurrentIndex(max(0, i))
        self.cmb_familia.blockSignals(False)

    def _pasa_filtro(self, e) -> bool:
        familia = self.cmb_familia.currentData() or ""
        if familia and familia_emisor(e.nombre) != familia:
            return False
        palabras = self.txt_buscar_emisor.text().lower().split()
        texto = e.etiqueta().lower()
        return all(p in texto for p in palabras)

    def _llenar_emisores(self, elegir: str = "") -> None:
        """Los emisores del catálogo del tipo del sistema (goteros o microaspersores),
        los del modelo y la búsqueda elegidos. El elegido se queda en la lista
        aunque no pase el filtro: filtrar no cambia de emisor."""
        actual = elegir or self.emisor_elegido_nombre()
        tipo = self._tipo_emisor()
        self.cmb_emisor.blockSignals(True)
        self.cmb_emisor.clear()
        self.cmb_emisor.addItem(self.MANO, None)
        for e in self._emisores_del_tipo():
            if self._pasa_filtro(e) or e.nombre == actual:
                self.cmb_emisor.addItem(e.etiqueta(), e)
                if e.curva:
                    self.cmb_emisor.setItemData(
                        self.cmb_emisor.count() - 1,
                        tr("{e_etiqueta} · con curva del fabricante").format(e_etiqueta=e.etiqueta()), qt("ToolTipRole"))
        i = 0
        if actual:
            for k in range(1, self.cmb_emisor.count()):
                if self.cmb_emisor.itemData(k).nombre == actual:
                    i = k
                    break
        self.cmb_emisor.setCurrentIndex(i)
        self.cmb_emisor.blockSignals(False)
        etiqueta = self._form_localizado.labelForField(self.cmb_emisor)
        if etiqueta is not None:
            etiqueta.setText(tr("Microaspersor del catálogo:") if tipo == "microaspersor"
                             else tr("Gotero del catálogo:"))
        if hasattr(self, "cmb_modo_n"):
            self._llenar_separaciones()

    def emisor_elegido(self):
        """El emisor elegido en el desplegable, o None si el caudal va a mano."""
        try:
            return self.cmb_emisor.currentData()
        except RuntimeError:
            return None

    def emisor_elegido_nombre(self) -> str:
        e = self.emisor_elegido()
        return e.nombre if e is not None else ""

    def _al_elegir_emisor(self, *_a):
        e = self.emisor_elegido()
        if e is None:
            self._llenar_separaciones()
            return
        self._poniendo_emisor = True
        try:
            self.spn_q.setValue(e.q_nom_lh)
            if e.tipo == "microaspersor" and getattr(e, "radio_m", 0) > 0:
                self.spn_dm.setValue(2.0 * e.radio_m)
            self._llenar_separaciones(e)
            separaciones = getattr(e, "separaciones_m", ()) or ()
            if separaciones:
                # la de fábrica más cercana a la de ahora: cambiar de gotero no
                # cambia de golpe cuántos riegan cada planta
                self._poner_separacion(e.separacion_cercana(self.separacion_actual()))
                self._poner_modo_n("separacion")
        finally:
            self._poniendo_emisor = False
        self.recalcular()

    # --- separación y emisores por planta --------------------------------

    OTRA_SEPARACION = "otra"

    def modo_n(self) -> str:
        return self.cmb_modo_n.currentData() or "mano"

    def _poner_modo_n(self, modo: str) -> None:
        i = self.cmb_modo_n.findData(modo)
        self.cmb_modo_n.blockSignals(True)
        self.cmb_modo_n.setCurrentIndex(max(0, i))
        self.cmb_modo_n.blockSignals(False)
        self._pintar_modo_n()

    def _pintar_modo_n(self) -> None:
        por_sep = self.modo_n() == "separacion"
        self.spn_n.setVisible(por_sep is False)
        self.lbl_n.setVisible(por_sep)
        self.spn_sep.setEnabled(por_sep)
        self.cmb_sep_fabrica.setEnabled(por_sep and self.cmb_sep_fabrica.count() > 1)
        self._pintar_emisores_planta()

    def separacion_actual(self) -> float:
        """La separación entre emisores que vale ahora: la escrita o, a mano,
        la que sale de los emisores por planta."""
        if self.modo_n() == "separacion":
            return self.spn_sep.value()
        laterales = 2 if self.spn_lat_fila.value() >= 2 else 1
        por_lateral = max(1, -(-self.spn_n.value() // laterales))
        return self.spn_sp.value() / por_lateral

    def emisores_planta(self) -> float:
        return ag.emisores_por_planta(self.datos())

    def _pintar_emisores_planta(self) -> None:
        """La cuenta a la vista; a mano, la separación que resulta."""
        if not hasattr(self, "spn_sp"):
            return
        laterales = 2 if self.spn_lat_fila.value() >= 2 else 1
        if self.modo_n() == "separacion":
            sep = self.spn_sep.value()
            n = laterales * self.spn_sp.value() / sep if sep > 0 else 0.0
            cuenta = f"{self.spn_sp.value():g} m ÷ {sep:g} m"
            if laterales > 1:
                cuenta += f" × {laterales} laterales"
            self.lbl_n.setText(f"<b>{ag.formato_emisores(n)}</b>  ({cuenta})")
        else:
            self.spn_sep.blockSignals(True)
            self.spn_sep.setValue(self.separacion_actual())
            self.spn_sep.blockSignals(False)
            self._marcar_separacion_fabrica()

    def _llenar_separaciones(self, e=None) -> None:
        """Las separaciones de fábrica del emisor elegido."""
        e = e if e is not None else self.emisor_elegido()
        separaciones = (getattr(e, "separaciones_m", ()) or ()) if e is not None else ()
        self.cmb_sep_fabrica.blockSignals(True)
        self.cmb_sep_fabrica.clear()
        if separaciones:
            self.cmb_sep_fabrica.addItem("Otra separación", self.OTRA_SEPARACION)
            for sep in separaciones:
                self.cmb_sep_fabrica.addItem(tr("{sep_100:g} cm (de fábrica)").format(sep_100=sep * 100), sep)
        else:
            self.cmb_sep_fabrica.addItem(
                "Sin separaciones de fábrica" if e is not None else "Gotero a mano",
                self.OTRA_SEPARACION)
        self.cmb_sep_fabrica.blockSignals(False)
        self._marcar_separacion_fabrica()
        self.cmb_sep_fabrica.setEnabled(self.modo_n() == "separacion"
                                        and self.cmb_sep_fabrica.count() > 1)

    def _marcar_separacion_fabrica(self) -> None:
        """Pone el desplegable en la de fábrica que coincide, u «otra»."""
        sep = self.spn_sep.value()
        i = 0
        for k in range(1, self.cmb_sep_fabrica.count()):
            if abs(float(self.cmb_sep_fabrica.itemData(k)) - sep) < 0.0005:
                i = k
                break
        self.cmb_sep_fabrica.blockSignals(True)
        self.cmb_sep_fabrica.setCurrentIndex(i)
        self.cmb_sep_fabrica.blockSignals(False)

    def _poner_separacion(self, sep: float) -> None:
        if sep <= 0:
            return
        self.spn_sep.blockSignals(True)
        self.spn_sep.setValue(sep)
        self.spn_sep.blockSignals(False)
        self._marcar_separacion_fabrica()

    def _al_elegir_separacion(self, *_a):
        dato = self.cmb_sep_fabrica.currentData()
        if dato is None or dato == self.OTRA_SEPARACION:
            return
        self._poner_separacion(float(dato))
        self.recalcular()

    def _al_teclear_separacion(self, *_a):
        self._marcar_separacion_fabrica()
        self.recalcular()

    def _al_cambiar_modo_n(self, *_a):
        """Al pasar de un modo al otro se conserva lo que había."""
        if self.modo_n() == "mano":
            n = ag.emisores_por_planta(self.datos(modo="separacion"))
            self.spn_n.blockSignals(True)
            self.spn_n.setValue(max(1, int(round(n))))
            self.spn_n.blockSignals(False)
        self._pintar_modo_n()
        self.recalcular()

    def _al_teclear_caudal(self, *_a):
        """Un caudal tecleado que no es el del emisor elegido: ya no es ese emisor."""
        if getattr(self, "_poniendo_emisor", False) or self._silencio:
            return
        e = self.emisor_elegido()
        if e is None:
            return
        if abs(self.spn_q.value() - e.q_nom_lh) > 0.005:
            self.cmb_emisor.blockSignals(True)
            self.cmb_emisor.setCurrentIndex(0)
            self.cmb_emisor.blockSignals(False)
            self._llenar_separaciones()

    def _al_cambiar_sistema(self, *_a):
        localizado = self._sistema().es_localizado
        self.g_localizado.setVisible(localizado)
        self.g_aspersion.setVisible(not localizado)
        if localizado:
            # al pasar de goteo a microaspersión el emisor elegido ya no vale
            e = self.emisor_elegido()
            sigue = e is not None and e.tipo == self._tipo_emisor()
            self._llenar_familias(familia_emisor(e.nombre) if sigue else "")
            self._llenar_emisores(e.nombre if sigue else "")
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
        self.tabla_res.setHorizontalHeaderLabels([tr("Concepto"), tr("Valor"), tr("Unidad")])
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
            mes.viento = self.viento_ms(i)
            mes.insolacion = self._celda(i, "Insolación (h)")
            mes.rs = self._celda(i, RADIACION)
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
            "unidad_viento": self._unidad_viento,
            "celdas": self._todas_las_celdas(),
            "punto_nasa": list(self.punto_nasa) if self.punto_nasa else None,
            "periodo_nasa": list(self.periodo_nasa) if self.periodo_nasa else None,
        }

    def cargar_clima(self, estado: dict) -> None:
        """Repone la pestaña del clima desde `estado_clima`."""
        if not isinstance(estado, dict):
            return
        previo, self._silencio = self._silencio, True
        try:
            # antes de v0.41 el viento siempre estaba en m/s
            self._poner_unidad_viento(estado.get("unidad_viento") or ci.VIENTO_MS, False)
            indice = self.cmb_metodo.findData(estado.get("metodo"))
            if indice >= 0:
                self.cmb_metodo.setCurrentIndex(indice)
            self._rehacer_tabla()
            self._silencio = True
            self.spn_lat.setValue(float(estado.get("latitud", self.spn_lat.value())))
            self.spn_alt.setValue(float(estado.get("altitud", self.spn_alt.value())))
            self.chk_pe.setChecked(bool(estado.get("lluvia_efectiva", True)))
            punto = estado.get("punto_nasa")
            if punto and len(punto) == 2:
                self.punto_nasa = (float(punto[0]), float(punto[1]))
            periodo = estado.get("periodo_nasa")
            if periodo and len(periodo) == 2:
                self.periodo_nasa = (int(periodo[0]), int(periodo[1]))
            celdas = estado.get("celdas") or {}
            try:
                self._guardadas = {(int(f), _clave(str(t))): str(x)
                                   for (f, t), x in celdas.items() if x not in (None, "")}
            except (TypeError, ValueError):
                self._guardadas = {}
            for c in range(self.tabla.columnCount()):
                cabecera = self.tabla.horizontalHeaderItem(c)
                if cabecera is None:
                    continue
                for fila in range(self.tabla.rowCount()):
                    texto = celdas.get((fila, _clave(_titulo_de(cabecera))))
                    if texto is None and _clave(_titulo_de(cabecera)) == VIENTO:
                        texto = celdas.get((fila, "Viento (m/s)"))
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
            self.cmb_textura.setEditText(getattr(datos.suelo, "nombre", "") or "")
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
                (self.spn_diam_asp, getattr(datos, "diametro_aspersor", 0.0) or 0.0),
                (self.spn_viento_asp, getattr(datos, "viento_ms", 0.0) or 0.0),
                (self.spn_cc, datos.suelo.capacidad_campo),
                (self.spn_pmp, datos.suelo.punto_marchitez),
                (self.spn_prof, datos.suelo.profundidad_raices),
                (self.spn_agot, datos.suelo.agotamiento),
                (self.spn_infil, datos.suelo.infiltracion_basica),
            ):
                widget.setValue(float(valor))
            fijos = int(getattr(datos, "turnos_fijos", 0) or 0)
            self.spn_turnos_fijos.setValue(max(1, fijos))
            self.chk_turnos_fijos.setChecked(fijos > 0)
            self.spn_n.setValue(int(datos.n_emisores))
            guardado = getattr(datos, "emisor", "") or ""
            self._llenar_familias(familia_emisor(guardado) if guardado else "")
            self._llenar_emisores(guardado)
            sep = float(getattr(datos, "separacion_emisores", 0.0) or 0.0)
            # la superficie se vuelve a medir en la capa de la que sale
            self._poner_origen_area(self._origen_guardado(datos))
            i_asp = self.cmb_aspersor.findText(getattr(datos, "aspersor", "") or "")
            if i_asp > 0:
                self.cmb_aspersor.blockSignals(True)
                self.cmb_aspersor.setCurrentIndex(i_asp)
                self.cmb_aspersor.blockSignals(False)
            self.spn_lat_fila.setValue(2 if int(getattr(datos, "laterales_por_fila", 1) or 1) >= 2
                                       else 1)
            self.spn_entre.setValue(float(getattr(datos, "entre_laterales", 1.0) or 1.0))
            self._llenar_separaciones()
            if sep > 0:
                self._poner_separacion(sep)
            self._poner_modo_n("separacion" if sep > 0 else "mano")
            if sep <= 0:
                # un diseño de antes de la 0.94 con una línea de goteo cuya
                # separación (la que sale de la cuenta) es una de fábrica: se
                # abre ya según la separación, con el mismo resultado
                e = self.emisor_elegido()
                deducida = self.separacion_actual()
                if e is not None and any(abs(x - deducida) < 0.0005
                                         for x in getattr(e, "separaciones_m", ()) or ()):
                    self._poner_separacion(deducida)
                    self._poner_modo_n("separacion")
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

    def datos(self, modo: str = "") -> ag.DatosAgronomicos:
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
            emisor=self.emisor_elegido_nombre() if self._sistema().es_localizado else "",
            presion_emisor=(self.emisor_elegido().p_nom_mca
                            if self.emisor_elegido() is not None
                            and self.emisor_elegido().p_nom_mca > 0 else 10.0),
            n_emisores=self.spn_n.value(),
            separacion_emisores=(self.spn_sep.value()
                                 if (modo or self.modo_n()) == "separacion" else 0.0),
            diametro_mojado=self.spn_dm.value(),
            laterales_por_fila=self.spn_lat_fila.value(),
            entre_laterales=self.spn_entre.value(),
            referencia_humedecido=self.cmb_referencia.currentData() or "marco",
            objetivo_humedecido=self.spn_objetivo.value(),
            intervalo=self.spn_intervalo.value(),
            jornada=self.spn_jornada.value(),
            turnos_fijos=(self.spn_turnos_fijos.value()
                          if self.chk_turnos_fijos.isChecked() else 0),
            area_total_ha=self.spn_area.value(),
            area_origen=self.origen_area(),
            marco_aspersores=self.spn_sa.value(),
            marco_lateral=self.spn_sl.value(),
            q_aspersor=self.spn_qa.value(),
            tiempo_cambio=self.spn_cambio.value(),
            aspersor=self.cmb_aspersor.currentText() if self.cmb_aspersor.currentData() else "",
            diametro_aspersor=self.spn_diam_asp.value(),
            viento_ms=self.spn_viento_asp.value(),
            suelo=ag.Suelo(
                nombre=self.cmb_textura.currentText().strip(),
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
        self._pintar_emisores_planta()
        datos = self.datos()
        self.resultado = ag.calcular(datos)
        if not self.chk_turnos_fijos.isChecked() and self.resultado.ok:
            # sin fijar, el número muestra los que caben
            self.spn_turnos_fijos.blockSignals(True)
            self.spn_turnos_fijos.setValue(max(1, self.resultado.turnos))
            self.spn_turnos_fijos.blockSignals(False)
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
        avisos = [a for a in [self._aviso_viento()] if a] + list(self._serie.avisos)
        self.lbl_clima.setText(
            self._serie.resumen(getattr(self, "_kl", 1.0))
            + ("  ·  " + avisos[0] if avisos else "")
        )
        texto = (
            tr("{datos_area_por_pla:.1f} m² por planta · {datos_plantas_por:.0f} plantas/ha").format(datos_area_por_pla=datos.area_por_planta, datos_plantas_por=datos.plantas_por_ha)
        )
        if self._densidad_real > 0:
            texto += (
                tr(" <b>contadas en el plano</b> (el marco daría {x10000_0_datos_area:.0f})").format(x10000_0_datos_area=10000.0 / datos.area_por_planta)
            )
        self.lbl_marco.setText(texto)
        tabla = ag.coeficientes_localizacion(datos.area_sombreada)
        partes = [
            f"{ag.FORMULAS_KL[c][0]}: <b>{v:.3f}</b>" for c, v in tabla.items()
        ]
        partes.append(tr("media central: <b>{ag_kl_pizarro_dato:.3f}</b>").format(ag_kl_pizarro_dato=ag.kl_pizarro(datos.area_sombreada)))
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
            sin_clima = self._eto is None or not any(e for e in (self._eto or []) if e)
            if sin_clima:
                # ventana recién abierta, sin clima todavía: no es un error, falta un dato
                self.lbl_alertas.setStyleSheet(estilo.css("secundario"))
                self.lbl_alertas.setText(
                    tr("Escriba o importe la ETo de los doce meses (pestaña Clima) para "
                    "calcular la demanda."))
                return
            self.lbl_alertas.setStyleSheet(estilo.css("error"))
            self.lbl_alertas.setText(" ".join(r.mensajes))
            return
        self.btn_mojar.setVisible(
            r.sistema.es_localizado and r.porcentaje_humedecido < r.objetivo_humedecido)
        if r.alertas:
            self.lbl_alertas.setStyleSheet(estilo.css("aviso"))
            self.lbl_alertas.setText(" · ".join(r.alertas))
        else:
            self.lbl_alertas.setStyleSheet(estilo.css("ok"))
            self.lbl_alertas.setText(tr("El diseño es coherente. ") + r.resumen())

    # ------------------------------------------------------------------

    def aplicar_al_dibujo(self) -> bool:
        return self.chk_aplicar.isChecked()

    def emisor_del_catalogo(self):
        """El emisor elegido en la ventana; sin elegir, el del catálogo con el caudal
        más cercano al calculado (si lo hay)."""
        if self._sistema().es_localizado and self.emisor_elegido() is not None:
            return self.emisor_elegido()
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


def _formato(valor: float) -> str:
    return f"{valor:.2f}".rstrip("0").rstrip(".") if abs(valor) < 1e6 else f"{valor:.0f}"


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


class DialogoNasaPower(QDialog):
    """Las coordenadas del punto de NASA POWER, o ir a elegirlo en el mapa."""

    MAPA = 2

    def __init__(self, padre, latitud: float, longitud: float, periodo=None):
        super().__init__(padre)
        self.setWindowTitle(tr("Clima de NASA POWER"))
        v = QVBoxLayout(self)
        texto = QLabel(
            tr("Promedio mensual de temperaturas, humedad, viento a 2 m, radiación y "
            "lluvia del periodo que NASA POWER tiene calculado (desde 2001). Es una "
            "celda de reanálisis de unos 50 km, no una estación: en zonas de relieve "
            "fuerte conviene compararla con una estación cercana."))
        texto.setWordWrap(True)
        v.addWidget(texto)
        f = QFormLayout()
        self.spn_lat = QDoubleSpinBox()
        self.spn_lat.setRange(-90.0, 90.0)
        self.spn_lat.setDecimals(4)
        self.spn_lat.setSuffix(" °")
        self.spn_lat.setValue(latitud)
        self.spn_lon = QDoubleSpinBox()
        self.spn_lon.setRange(-180.0, 180.0)
        self.spn_lon.setDecimals(4)
        self.spn_lon.setSuffix(" °")
        self.spn_lon.setValue(longitud)
        f.addRow(tr("Latitud (negativa al sur):"), self.spn_lat)
        f.addRow(tr("Longitud (negativa al oeste):"), self.spn_lon)
        import datetime

        ultimo = datetime.date.today().year - 1
        self.chk_periodo = QCheckBox(tr("Elegir los años (si no, el promedio 2001 en adelante)"))
        self.spn_desde = QSpinBox()
        self.spn_hasta = QSpinBox()
        for spn in (self.spn_desde, self.spn_hasta):
            spn.setRange(1981, ultimo)
        self.spn_desde.setValue(periodo[0] if periodo else ultimo - 19)
        self.spn_hasta.setValue(periodo[1] if periodo else ultimo)
        self.chk_periodo.setChecked(bool(periodo))
        fila_anios = QHBoxLayout()
        fila_anios.addWidget(QLabel("de"))
        fila_anios.addWidget(self.spn_desde)
        fila_anios.addWidget(QLabel("a"))
        fila_anios.addWidget(self.spn_hasta)
        fila_anios.addStretch(1)
        self.chk_periodo.toggled.connect(self.spn_desde.setEnabled)
        self.chk_periodo.toggled.connect(self.spn_hasta.setEnabled)
        self.spn_desde.setEnabled(bool(periodo))
        self.spn_hasta.setEnabled(bool(periodo))
        f.addRow(self.chk_periodo)
        f.addRow(tr("Años:"), fila_anios)
        v.addLayout(f)
        fila = QHBoxLayout()
        b_mapa = QPushButton(tr("Elegir en el mapa"))
        b_mapa.setToolTip(tr("Cierra esta ventana; haga clic en el mapa y se descarga "
                          "el clima de ese punto."))
        b_mapa.clicked.connect(lambda: self.done(self.MAPA))
        fila.addWidget(b_mapa)
        fila.addStretch(1)
        b_bajar = QPushButton(tr("Descargar"))
        b_bajar.setDefault(True)
        b_bajar.clicked.connect(self.accept)
        fila.addWidget(b_bajar)
        b_no = QPushButton(tr("Cancelar"))
        b_no.clicked.connect(self.reject)
        fila.addWidget(b_no)
        v.addLayout(fila)

    def punto(self):
        return self.spn_lat.value(), self.spn_lon.value()

    def periodo(self):
        """(desde, hasta) o None para la climatología precalculada."""
        if not self.chk_periodo.isChecked():
            return None
        a, b = self.spn_desde.value(), self.spn_hasta.value()
        return (min(a, b), max(a, b))


class DialogoMojar(QDialog):
    """Las maneras de llegar al porcentaje humedecido, lado a lado."""

    COLUMNAS = ("Opción", "Laterales por fila", "Emisores por planta", "Separación (m)",
                "Diámetro mojado (m)", "% humedecido", "Caudal por planta (L/h)",
                "Tiempo de riego (h)", "Caudal (L/s·ha)", "Emisores por ha",
                "Lateral (m/ha)", "Nota")

    def __init__(self, padre, opciones, resultado=None):
        super().__init__(padre)
        self.setWindowTitle(tr("Opciones para mojar más"))
        self.setMinimumSize(980, 320)
        self.opciones = list(opciones)
        v = QVBoxLayout(self)
        objetivo = getattr(resultado, "objetivo_humedecido", 0.0) or 0.0
        texto = QLabel(
            tr("Para humedecer el {objetivo:.0f}% hay que repartir más agua por el suelo. Cada opción mantiene el caudal del emisor y se calcula entera: lo que se gana en área mojada se paga en caudal por hectárea, en emisores o en metros de lateral. Los emisores muy juntos mojan una franja continua, no más: por eso con un lateral puede no haber número de emisores que llegue.").format(objetivo=objetivo))
        texto.setWordWrap(True)
        v.addWidget(texto)
        self.tabla = QTableWidget(len(self.opciones), len(self.COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(list(self.COLUMNAS))
        seleccion = buscar_enum(QTableWidget, "SelectRows")
        if seleccion is not None:
            self.tabla.setSelectionBehavior(seleccion)
        for fila, o in enumerate(self.opciones):
            valores = (o.titulo, o.laterales_por_fila, ag.formato_emisores(o.n_emisores),
                       f"{o.separacion_emisores:.2f}", f"{o.diametro_mojado:.2f}",
                       f"{o.porcentaje:.0f}" + (" ✓" if o.cumple else ""),
                       f"{o.caudal_planta:.1f}", f"{o.tiempo_riego:.2f}", f"{o.caudal_ha:.3f}",
                       f"{o.emisores_ha:,.0f}", f"{o.lateral_m_ha:,.0f}", o.nota)
            for c, valor in enumerate(valores):
                item = QTableWidgetItem(str(valor))
                if c == 5:
                    item.setForeground(_color_qt("ok" if o.cumple else "aviso"))
                self.tabla.setItem(fila, c, item)
        self.tabla.resizeColumnsToContents()
        self.tabla.horizontalHeader().setStretchLastSection(True)
        cumplen = [i for i, o in enumerate(self.opciones) if o.cumple]
        self.tabla.selectRow(cumplen[0] if cumplen else 0)
        self.tabla.cellDoubleClicked.connect(lambda *_a: self.accept())
        v.addWidget(self.tabla, 1)
        fila = QHBoxLayout()
        fila.addStretch(1)
        b = QPushButton(tr("Usar esta"))
        b.setDefault(True)
        b.clicked.connect(self.accept)
        fila.addWidget(b)
        b = QPushButton(tr("Cerrar"))
        b.clicked.connect(self.reject)
        fila.addWidget(b)
        v.addLayout(fila)

    def elegida(self):
        f = self.tabla.currentRow()
        return self.opciones[f] if 0 <= f < len(self.opciones) else None


def _color_qt(nombre: str):
    from qgis.PyQt.QtGui import QColor

    return QColor(estilo.color(nombre))
