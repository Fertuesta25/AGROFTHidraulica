"""Panel acoplable principal del plugin."""

from __future__ import annotations

import os
from typing import Optional

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QFrame,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from qgis.core import QgsProject, QgsRasterLayer

from ..compat import DOCK_DERECHA, DOCK_IZQUIERDA, buscar_enum, qt, vivo

SIN_MARCO = buscar_enum(QFrame, "NoFrame")
ESQUINA_SUP_DER = qt("TopRightCorner")
ORIENTACION_H = qt("Horizontal")
CLAVE_LOG_VISIBLE = "agroft_hidraulica/panel_mensajes_visible"
CLAVE_LOG_ANCHO = "agroft_hidraulica/panel_mensajes_ancho"
BARRA_SEGUN_NECESIDAD = qt("ScrollBarAsNeeded")
POL_EXPANDIR = buscar_enum(QSizePolicy, "Expanding")
POL_PREFERIDA = buscar_enum(QSizePolicy, "Preferred")

from ..core.catalogo import (
    CatalogoEmisores,
    CatalogoTuberias,
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from ..core.bomba import CatalogoBombas, CurvaBomba
from ..core.red import ModoEmisor, ParametrosProyecto, TipoTramo
from .generadores import (
    ConfigBomba,
    ConfigLateral,
    ConfigPortalateral,
    ConfigTuberia,
)


def _desplazable(contenido: QWidget) -> QScrollArea:
    """Envuelve un widget en un área desplazable.

    Sin esto el panel exige toda la altura de sus formularios como mínimo, y
    QGIS termina comprimiendo los demás paneles acoplados (Caja de herramientas,
    Navegador...) hasta dejarlos como pestañas al pie de la ventana. Dentro de
    un QScrollArea el mínimo del panel pasa a ser pequeño y cada uno conserva su
    espacio.
    """
    area = QScrollArea()
    area.setWidget(contenido)
    area.setWidgetResizable(True)
    area.setFrameShape(SIN_MARCO)
    area.setHorizontalScrollBarPolicy(BARRA_SEGUN_NECESIDAD)
    area.setSizePolicy(POL_EXPANDIR, POL_EXPANDIR)
    return area


def _mismos_puntos(a: CurvaBomba, b: CurvaBomba, tol: float = 1e-6) -> bool:
    """Si las dos curvas tienen los mismos puntos H-Q, salvo redondeo."""
    pa, pb = a.ordenada(), b.ordenada()
    if len(pa) != len(pb):
        return False
    return all(
        abs(qa - qb) <= tol and abs(ha - hb) <= 1e-3
        for (qa, ha), (qb, hb) in zip(pa, pb)
    )


def _pista(accion: str, boton: str = "") -> QLabel:
    """Nota que dice qué botón de la barra ejecuta lo que hay encima.

    Los botones se fueron a la barra de herramientas y el panel se quedó con los
    parámetros. Sin esta nota, quien abra el panel por primera vez vería una
    ficha de datos sin ningún sitio donde pulsar.
    """
    texto = boton or accion
    etiqueta = QLabel(f"Se ejecuta con «{texto}», en la barra AGROFT Hidráulica.")
    etiqueta.setWordWrap(True)
    etiqueta.setStyleSheet("color:#64748b; font-style:italic")
    return etiqueta


def _pista_menu(menu: str, ejemplos: str) -> QLabel:
    """Nota que remite al menú de la barra donde viven estas acciones."""
    etiqueta = QLabel(
        f"{ejemplos} están en el menú <b>{menu}</b> de la barra AGROFT Hidráulica."
    )
    etiqueta.setWordWrap(True)
    etiqueta.setStyleSheet("color:#64748b")
    return etiqueta


def _spin(minimo, maximo, valor, paso=0.5, dec=2, sufijo=""):
    w = QDoubleSpinBox()
    w.setRange(minimo, maximo)
    w.setValue(valor)
    w.setSingleStep(paso)
    w.setDecimals(dec)
    if sufijo:
        w.setSuffix(f" {sufijo}")
    return w


class PanelHidraulica(QDockWidget):
    """Interfaz única del plugin: configuración, dibujo, análisis y resultados."""

    activarLateral = pyqtSignal()
    activarPortalateral = pyqtSignal()
    activarTuberia = pyqtSignal()
    activarEmisor = pyqtSignal()
    activarFuente = pyqtSignal()
    activarSector = pyqtSignal()
    activarBomba = pyqtSignal()
    crearCapaSectores = pyqtSignal()
    recargarSectores = pyqtSignal()
    comprobarEnganche = pyqtSignal()
    cambiarEmisores = pyqtSignal()
    ajustarLongitud = pyqtSignal()
    configurarFormularios = pyqtSignal()
    correrAnalisis = pyqtSignal(str)      # "interno" | "epanet"
    calcularADT = pyqtSignal()
    crearCapas = pyqtSignal()
    sanearTopologia = pyqtSignal()
    muestrearCotas = pyqtSignal()
    exportarInp = pyqtSignal()
    dimensionarRed = pyqtSignal()
    comprobarMotor = pyqtSignal()
    abrirFichaBomba = pyqtSignal()
    elegirEtiquetas = pyqtSignal()
    alternarFlechas = pyqtSignal(bool)

    def __init__(self, iface, parent=None):
        super().__init__("AGROFT Hidráulica", parent)
        self.iface = iface
        self.catalogo_tuberias: CatalogoTuberias = catalogo_por_defecto()
        self.catalogo_emisores: CatalogoEmisores = catalogo_emisores_por_defecto()
        self.parametros = ParametrosProyecto()

        contenedor = QWidget()
        layout = QVBoxLayout(contenedor)
        layout.setContentsMargins(6, 6, 6, 6)

        self.tabs = QTabWidget()
        self.tabs.addTab(_desplazable(self._tab_proyecto()), "Proyecto")
        self.tabs.addTab(_desplazable(self._tab_dibujo()), "Dibujo")
        self.tabs.addTab(_desplazable(self._tab_analisis()), "Análisis")
        self.tabs.addTab(_desplazable(self._tab_adt()), "ADT")

        # Botón de la esquina que despliega los mensajes, como el panel de ayuda
        # de los algoritmos de Procesos.
        self.btn_log = QToolButton()
        self.btn_log.setCheckable(True)
        self.btn_log.setAutoRaise(True)
        self.btn_log.clicked.connect(self.alternar_mensajes)
        self.tabs.setCornerWidget(self.btn_log, ESQUINA_SUP_DER)

        self.caja_log = self._caja_mensajes()

        self.divisor = QSplitter(ORIENTACION_H)
        self.divisor.addWidget(self.tabs)
        self.divisor.addWidget(self.caja_log)
        self.divisor.setStretchFactor(0, 1)
        self.divisor.setStretchFactor(1, 0)
        self.divisor.setCollapsible(0, False)
        self.divisor.setChildrenCollapsible(False)
        layout.addWidget(self.divisor, 1)

        self._sin_leer = 0
        self.caja_log.setVisible(self._leer_ajuste_visible())
        self._actualizar_boton_log()

        contenedor.setSizePolicy(POL_PREFERIDA, POL_PREFERIDA)
        self.setWidget(contenedor)
        self.setAllowedAreas(DOCK_IZQUIERDA | DOCK_DERECHA)
        # el panel puede encogerse: así no aplasta a los demás paneles de QGIS
        self.setMinimumWidth(300)
        self.setMinimumHeight(180)

    # ------------------------------------------------------------------
    # panel de mensajes plegable
    # ------------------------------------------------------------------

    def _caja_mensajes(self) -> QWidget:
        caja = QWidget()
        v = QVBoxLayout(caja)
        v.setContentsMargins(6, 2, 2, 2)
        v.setSpacing(3)

        fila = QHBoxLayout()
        fila.setContentsMargins(0, 0, 0, 0)
        titulo = QLabel("<b>Mensajes</b>")
        fila.addWidget(titulo)
        fila.addStretch()

        b_copiar = QToolButton()
        b_copiar.setText("Copiar")
        b_copiar.setAutoRaise(True)
        b_copiar.setToolTip("Copia todos los mensajes al portapapeles")
        b_copiar.clicked.connect(self.copiar_mensajes)
        fila.addWidget(b_copiar)

        b_limpiar = QToolButton()
        b_limpiar.setText("Limpiar")
        b_limpiar.setAutoRaise(True)
        b_limpiar.clicked.connect(self.limpiar_mensajes)
        fila.addWidget(b_limpiar)

        b_cerrar = QToolButton()
        b_cerrar.setText("✕")
        b_cerrar.setAutoRaise(True)
        b_cerrar.setToolTip("Ocultar los mensajes")
        b_cerrar.clicked.connect(lambda: self.alternar_mensajes(False))
        fila.addWidget(b_cerrar)
        v.addLayout(fila)

        self.log = QTextBrowser()
        self.log.setOpenExternalLinks(True)
        self.log.setMinimumWidth(190)
        v.addWidget(self.log, 1)

        caja.setMinimumWidth(210)
        return caja

    def _ajustes(self):
        from qgis.core import QgsSettings

        return QgsSettings()

    def _leer_ajuste_visible(self) -> bool:
        try:
            return self._ajustes().value(CLAVE_LOG_VISIBLE, False, type=bool)
        except Exception:  # noqa: BLE001
            return False

    def alternar_mensajes(self, visible: bool = None):
        """Muestra u oculta el panel lateral de mensajes."""
        if not vivo(self.caja_log):
            return
        if visible is None:
            visible = self.caja_log.isHidden()
        if visible:
            ancho = 260
            try:
                ancho = int(self._ajustes().value(CLAVE_LOG_ANCHO, 260))
            except Exception:  # noqa: BLE001
                pass
            self.caja_log.setVisible(True)
            total = max(self.divisor.width(), 480)
            self.divisor.setSizes([max(total - ancho, 260), ancho])
            self._sin_leer = 0
        else:
            tamanos = self.divisor.sizes()
            if len(tamanos) > 1 and tamanos[1] > 0:
                try:
                    self._ajustes().setValue(CLAVE_LOG_ANCHO, tamanos[1])
                except Exception:  # noqa: BLE001
                    pass
            self.caja_log.setVisible(False)
        try:
            self._ajustes().setValue(CLAVE_LOG_VISIBLE, visible)
        except Exception:  # noqa: BLE001
            pass
        self._actualizar_boton_log()

    def _actualizar_boton_log(self):
        if not vivo(self.btn_log):
            return
        visible = vivo(self.caja_log) and not self.caja_log.isHidden()
        self.btn_log.setChecked(visible)
        if visible:
            self.btn_log.setText("Mensajes ▶")
            self.btn_log.setToolTip("Ocultar el panel de mensajes")
        else:
            pendientes = f" ({self._sin_leer})" if self._sin_leer else ""
            self.btn_log.setText(f"◀ Mensajes{pendientes}")
            self.btn_log.setToolTip("Mostrar el panel de mensajes")

    def copiar_mensajes(self):
        if not vivo(self.log):
            return
        from qgis.PyQt.QtWidgets import QApplication

        QApplication.clipboard().setText(self.log.toPlainText())
        self.mensaje("Mensajes copiados al portapapeles.", "ok")

    def limpiar_mensajes(self):
        if vivo(self.log):
            self.log.clear()
        self._sin_leer = 0
        self._actualizar_boton_log()

    # ------------------------------------------------------------------
    # pestañas
    # ------------------------------------------------------------------

    def _tab_proyecto(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        v.addWidget(
            _pista_menu(
                "Proyecto",
                "Crear capas, Sanear topología, Muestrear cotas, Comprobar "
                "autoensamblado y Mejorar formularios",
            )
        )

        g_snap = QGroupBox("Autoensamblado")
        f = QFormLayout(g_snap)
        self.chk_enganche = QCheckBox("Activarlo al usar las herramientas de dibujo")
        self.chk_enganche.setChecked(True)
        self.chk_enganche.setToolTip(
            "Enciende el enganche sobre las capas del plugin mientras dibuja, y "
            "devuelve su configuración a como estaba al cambiar de herramienta.\n\n"
            "Sin enganche, los extremos de la tubería quedan a milímetros del "
            "nodo y la red aparece luego como «nodos desconectados de la fuente»."
        )
        f.addRow(self.chk_enganche)

        self.spn_tol_enganche = _spin(1.0, 50.0, 12.0, 1.0, 0, "px")
        f.addRow("Tolerancia:", self.spn_tol_enganche)

        self.chk_enganche_qgis = QCheckBox("Usar también el autoensamblado de QGIS")
        self.chk_enganche_qgis.setChecked(False)
        self.chk_enganche_qgis.setToolTip(
            "El plugin engancha con su propio índice sobre red_nodos, red_tramos "
            "y riego_sectores, que es lo que conecta la red.\n\n"
            "Marcando esto se consulta además el autoensamblado de QGIS. Va "
            "apagado por omisión porque en QGIS 4.0 se han visto cierres en seco "
            "al construir su índice de enganche: no es una excepción que el "
            "plugin pueda atrapar, es una violación de acceso que se lleva por "
            "delante el programa. Enciéndalo solo si lo necesita y tenga el "
            "proyecto guardado."
        )
        self.chk_enganche_qgis.toggled.connect(self._al_cambiar_enganche_qgis)
        f.addRow(self.chk_enganche_qgis)

        self.chk_enganche_todas = QCheckBox("Enganchar también a las demás capas")
        self.chk_enganche_todas.setToolTip(
            "Por defecto solo se engancha a las capas del plugin, para no "
            "quedarse pegado a curvas de nivel o al catastro."
        )
        f.addRow(self.chk_enganche_todas)

        v.addWidget(g_snap)

        g_dem = QGroupBox("Modelo de elevación")
        f = QFormLayout(g_dem)
        self.cmb_dem = QComboBox()
        f.addRow("MDE:", self.cmb_dem)
        v.addWidget(g_dem)

        g_par = QGroupBox("Parámetros de cálculo")
        f = QFormLayout(g_par)
        self.cmb_modo = QComboBox()
        self.cmb_modo.addItem("Demanda fija (caudal nominal)", ModoEmisor.DEMANDA_FIJA)
        self.cmb_modo.addItem("Emisor dependiente de la presión (q = k·H^x)", ModoEmisor.EMISOR_PRESION)
        f.addRow("Modelo de emisor:", self.cmb_modo)

        self.cmb_demanda = QComboBox()
        self.cmb_demanda.addItem("Automático (según el modelo de emisor)", "auto")
        self.cmb_demanda.addItem("PDA — dependiente de la presión", "PDA")
        self.cmb_demanda.addItem("DDA — por demanda (clásico)", "DDA")
        self.cmb_demanda.setToolTip(
            "Modelo de demanda de EPANET 2.2.\n\n"
            "DDA: el nodo recibe su caudal nominal haya o no presión; si falta, "
            "EPANET lo compensa con presiones negativas. Es la verificación "
            "clásica de diseño: «¿entrega la red el caudal previsto?».\n\n"
            "PDA: el caudal se reduce cuando falta presión (fórmula de Wagner), "
            "que es lo que ocurre en campo. Coincide con el solver interno.\n\n"
            "Automático: PDA si los emisores se modelan por presión, DDA si son "
            "de demanda fija."
        )
        f.addRow("Modelo de demanda:", self.cmb_demanda)

        self.spn_p_servicio = _spin(0.0, 60.0, 0.0, 0.5, 2, "m")
        self.spn_p_servicio.setSpecialValueText("automático (p. mín. del emisor)")
        self.spn_p_servicio.setToolTip(
            "Presión a partir de la cual el emisor entrega su caudal completo, en "
            "el modelo PDA. Por defecto se toma la presión mínima del emisor."
        )
        f.addRow("Presión requerida (PDA):", self.spn_p_servicio)

        self.cmb_metodo = QComboBox()
        self.cmb_metodo.addItem("Hazen-Williams", "HW")
        self.cmb_metodo.addItem("Darcy-Weisbach", "DW")
        f.addRow("Pérdida de carga:", self.cmb_metodo)

        self.spn_vmax = _spin(0.3, 5.0, 1.8, 0.1, 2, "m/s")
        f.addRow("Velocidad máxima:", self.spn_vmax)

        self.spn_tol_q = _spin(1.0, 30.0, 10.0, 1.0, 1, "%")
        self.spn_tol_q.setToolTip(
            "Variación de caudal admisible entre emisores. Con x = 0.5 el 10% "
            "equivale a la clásica regla del 20% de variación de presión."
        )
        f.addRow("Variación de caudal admisible:", self.spn_tol_q)

        self.chk_locales = QCheckBox("Incluir pérdidas locales")
        self.chk_locales.setChecked(True)
        f.addRow(self.chk_locales)

        self.spn_locales = _spin(0.0, 50.0, 10.0, 1.0, 1, "%")
        f.addRow("Locales como % de la fricción:", self.spn_locales)
        v.addWidget(g_par)

        g_cat = QGroupBox("Catálogos")
        h = QHBoxLayout(g_cat)
        b1 = QPushButton("Cargar tuberías…")
        b1.clicked.connect(self._cargar_catalogo_tuberias)
        b2 = QPushButton("Cargar emisores…")
        b2.clicked.connect(self._cargar_catalogo_emisores)
        b3 = QPushButton("Exportar…")
        b3.clicked.connect(self._exportar_catalogos)
        h.addWidget(b1)
        h.addWidget(b2)
        h.addWidget(b3)
        v.addWidget(g_cat)

        v.addStretch()
        return w

    def _tab_dibujo(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        v.addWidget(self._grupo_replanteo())

        g_sec = QGroupBox("Sector de riego")
        f = QFormLayout(g_sec)
        self.cmb_sector = QComboBox()
        self.cmb_sector.setToolTip(
            "El sector es el lindero de la parcela. Con un sector activo, los "
            "laterales se recortan en su borde y —si el portalateral se traza por "
            "el lindero— solo salen hacia adentro."
        )
        self._recargar_sectores([])
        f.addRow("Sector:", self.cmb_sector)

        self.spn_retiro = _spin(0.0, 50.0, 0.0, 0.5, 2, "m")
        self.spn_retiro.setToolTip(
            "Distancia que se deja sin regar contra el lindero: calle, cerco, "
            "dren. Se descuenta del largo de cada lateral."
        )
        f.addRow("Retiro del borde:", self.spn_retiro)

        self.txt_nombre_sector = QLineEdit()
        self.txt_nombre_sector.setPlaceholderText("nombre del sector que va a dibujar")
        f.addRow("Nombre:", self.txt_nombre_sector)

        h = QHBoxLayout()
        h.addWidget(_pista("Dibujar sector de riego"), 1)
        b_sec_rec = QPushButton("↻")
        b_sec_rec.setToolTip("Actualizar la lista de sectores")
        b_sec_rec.setMaximumWidth(32)
        b_sec_rec.clicked.connect(self.recargarSectores.emit)
        h.addWidget(b_sec_rec)
        f.addRow(h)
        v.addWidget(g_sec)

        g_lat = QGroupBox("Lateral de riego")
        f = QFormLayout(g_lat)
        self.cmb_emisor = QComboBox()
        self._recargar_emisores()
        f.addRow("Emisor:", self.cmb_emisor)

        self.spn_sep_emisor = _spin(0.1, 50.0, 5.0, 0.5, 2, "m")
        f.addRow("Separación entre emisores:", self.spn_sep_emisor)

        self.chk_primero_mitad = QCheckBox("Primer emisor a media separación")
        self.chk_primero_mitad.setChecked(True)
        f.addRow(self.chk_primero_mitad)

        self.spn_agrupar = QSpinBox()
        self.spn_agrupar.setRange(1, 100)
        self.spn_agrupar.setValue(1)
        self.spn_agrupar.setToolTip(
            "Agrupa N emisores en un solo nodo para aligerar el modelo. "
            "1 = cada emisor es un nodo."
        )
        f.addRow("Agrupar emisores cada:", self.spn_agrupar)

        self.cmb_mat_lateral = QComboBox()
        self._recargar_materiales(self.cmb_mat_lateral, "PE riego")
        f.addRow("Material del lateral:", self.cmb_mat_lateral)

        self.cmb_pn_lateral = QComboBox()
        self.cmb_pn_lateral.setToolTip(
            "La clase de la tubería. El desplegable de diámetros y el "
            "dimensionamiento automático se quedan dentro de ella, para no "
            "proponer una tubería de una clase que no se ha comprado."
        )
        self._recargar_presiones(self.cmb_pn_lateral, self.cmb_mat_lateral.currentText())
        f.addRow("Presión nominal:", self.cmb_pn_lateral)

        self.cmb_diam_lateral = QComboBox()
        self._recargar_diametros(
            self.cmb_diam_lateral,
            self.cmb_mat_lateral.currentText(),
            self.cmb_pn_lateral.currentData(),
        )
        self.cmb_mat_lateral.currentTextChanged.connect(
            lambda m: self._al_cambiar_material(
                m, self.cmb_pn_lateral, self.cmb_diam_lateral
            )
        )
        self.cmb_pn_lateral.currentIndexChanged.connect(
            lambda _i: self._recargar_diametros(
                self.cmb_diam_lateral,
                self.cmb_mat_lateral.currentText(),
                self.cmb_pn_lateral.currentData(),
            )
        )
        f.addRow("Diámetro:", self.cmb_diam_lateral)

        f.addRow(_pista("Dibujar lateral"))
        v.addWidget(g_lat)

        g_por = QGroupBox("Portalateral")
        f = QFormLayout(g_por)
        self.spn_sep_lateral = _spin(0.5, 100.0, 9.0, 0.5, 2, "m")
        f.addRow("Separación entre laterales:", self.spn_sep_lateral)

        self.cmb_lados = QComboBox()
        self.cmb_lados.addItem("Automático (hacia dentro del sector)", "auto")
        self.cmb_lados.addItem("A ambos lados", "ambos")
        self.cmb_lados.addItem("Solo a la izquierda", "izq")
        self.cmb_lados.addItem("Solo a la derecha", "der")
        self.cmb_lados.setToolTip(
            "«Automático» decide el lado por el sector: si el portalateral va por "
            "el lindero, los laterales salen solo hacia adentro; si va por el medio "
            "de la parcela, salen a los dos lados. Sin sector equivale a «ambos».\n\n"
            "Izquierda y derecha se miden en el sentido en que usted dibuja el "
            "portalateral."
        )
        f.addRow("Laterales:", self.cmb_lados)

        self.spn_largo_lateral = _spin(1.0, 2000.0, 100.0, 5.0, 1, "m")
        self.spn_largo_lateral.setToolTip(
            "Con un sector activo esto es el largo máximo: cada lateral se corta "
            "antes si el lindero llega primero."
        )
        f.addRow("Largo máximo de cada lateral:", self.spn_largo_lateral)

        self.chk_generar_laterales = QCheckBox("Generar también los laterales")
        self.chk_generar_laterales.setChecked(True)
        f.addRow(self.chk_generar_laterales)

        self.cmb_mat_porta = QComboBox()
        self._recargar_materiales(self.cmb_mat_porta, "PVC")
        f.addRow("Material:", self.cmb_mat_porta)

        self.cmb_pn_porta = QComboBox()
        self._recargar_presiones(self.cmb_pn_porta, self.cmb_mat_porta.currentText())
        self.cmb_mat_porta.currentTextChanged.connect(
            lambda m: self._recargar_presiones(self.cmb_pn_porta, m)
        )
        f.addRow("Presión nominal:", self.cmb_pn_porta)

        self.chk_telescopico = QCheckBox("Telescópico (varios diámetros)")
        self.chk_telescopico.setChecked(True)
        f.addRow(self.chk_telescopico)

        self.spn_max_diam = QSpinBox()
        self.spn_max_diam.setRange(1, 6)
        self.spn_max_diam.setValue(3)
        f.addRow("Máximo de diámetros distintos:", self.spn_max_diam)

        self.spn_dh_adm = _spin(0.0, 100.0, 0.0, 0.5, 2, "m")
        self.spn_dh_adm.setSpecialValueText("automático (45% de la subunidad)")
        f.addRow("Carga admisible:", self.spn_dh_adm)

        f.addRow(_pista("Dibujar portalateral"))
        v.addWidget(g_por)

        g_tub = QGroupBox("Tubería de conducción")
        f = QFormLayout(g_tub)
        self.cmb_tipo_tuberia = QComboBox()
        self.cmb_tipo_tuberia.addItem("Matriz", TipoTramo.MATRIZ)
        self.cmb_tipo_tuberia.addItem("Secundaria", TipoTramo.SECUNDARIA)
        self.cmb_tipo_tuberia.addItem("Impulsión", TipoTramo.IMPULSION)
        self.cmb_tipo_tuberia.addItem("Portalateral", TipoTramo.PORTALATERAL)
        f.addRow("Tipo:", self.cmb_tipo_tuberia)

        self.cmb_mat_tuberia = QComboBox()
        self._recargar_materiales(self.cmb_mat_tuberia, "PVC")
        f.addRow("Material:", self.cmb_mat_tuberia)

        self.cmb_pn_tuberia = QComboBox()
        self._recargar_presiones(self.cmb_pn_tuberia, self.cmb_mat_tuberia.currentText())
        f.addRow("Presión nominal:", self.cmb_pn_tuberia)

        self.cmb_diam_tuberia = QComboBox()
        self._recargar_diametros(
            self.cmb_diam_tuberia,
            self.cmb_mat_tuberia.currentText(),
            self.cmb_pn_tuberia.currentData(),
        )
        self.cmb_mat_tuberia.currentTextChanged.connect(
            lambda m: self._al_cambiar_material(
                m, self.cmb_pn_tuberia, self.cmb_diam_tuberia
            )
        )
        self.cmb_pn_tuberia.currentIndexChanged.connect(
            lambda _i: self._recargar_diametros(
                self.cmb_diam_tuberia,
                self.cmb_mat_tuberia.currentText(),
                self.cmb_pn_tuberia.currentData(),
            )
        )
        f.addRow("Diámetro:", self.cmb_diam_tuberia)

        f.addRow(_pista("Dibujar tubería de conducción"))
        v.addWidget(g_tub)

        v.addWidget(self._grupo_bomba())

        h = QHBoxLayout()
        h.addWidget(_pista("Colocar emisor suelto y Colocar reservorio"))
        v.addLayout(h)

        v.addStretch()
        return w

    # ------------------------------------------------------------------
    # bomba
    # ------------------------------------------------------------------

    def _grupo_replanteo(self) -> QGroupBox:
        """Dibujo a medida: la dirección la apunta el ratón, la medida el número.

        Va la primera de la pestaña y con su propio título porque es una forma de
        dibujar, no un parámetro de la tubería: enterrada al final del grupo de
        la conducción no la encontraba nadie.
        """
        g = QGroupBox("Dibujo a medida (tipo CAD)")
        f = QFormLayout(g)

        self.spn_longitud_fija = _spin(0.0, 5000.0, 0.0, 10.0, 2, "m")
        self.spn_longitud_fija.setSpecialValueText("libre (la pone el ratón)")
        self.spn_longitud_fija.setToolTip(
            "Cada clic deja un tramo de esta longitud exacta en la dirección del "
            "cursor. Con 0 se dibuja a pulso, como siempre."
        )
        f.addRow("Longitud por vértice:", self.spn_longitud_fija)

        ayuda = QLabel(
            "Al dibujar la <b>tubería de conducción</b>:<br>"
            "• <b>Teclee los metros y pulse Intro</b> y el vértice cae a esa "
            "distancia exacta, en la dirección del cursor. Teclear <b>0</b> e "
            "Intro suelta la medida.<br>"
            "• <b>Ctrl</b> libera un vértice y devuelve el enganche: es como se "
            "cierra en un nodo que ya existe.<br>"
            "• <b>Mayús</b> ajusta la dirección a múltiplos de 15°."
        )
        ayuda.setWordWrap(True)
        ayuda.setStyleSheet("color:#475569")
        f.addRow(ayuda)
        return g

    def _grupo_bomba(self) -> QGroupBox:
        g = QGroupBox("Bomba")
        f = QFormLayout(g)

        self.txt_nombre_bomba = QLineEdit()
        self.txt_nombre_bomba.setPlaceholderText("modelo o etiqueta")
        f.addRow("Nombre:", self.txt_nombre_bomba)

        self.cmb_modo_bomba = QComboBox()
        self.cmb_modo_bomba.addItem("Un punto (caudal y altura de diseño)", "1p")
        self.cmb_modo_bomba.addItem("Tres puntos (cierre, diseño, máximo)", "3p")
        self.cmb_modo_bomba.addItem("Puntos del catálogo del fabricante", "np")
        self.cmb_modo_bomba.setToolTip(
            "Un punto: EPANET completa la curva suponiendo cierre a 1.33·H y "
            "caudal máximo a 2·Q. Es lo que se usa cuando aún no hay bomba "
            "elegida.\n\n"
            "Tres puntos: se ajusta H = h0 - b·Q^c con el mismo algoritmo del "
            "motor, así que el plugin y EPANET ven la misma curva.\n\n"
            "Catálogo: se interpola entre los puntos, igual que EPANET."
        )
        self.cmb_modo_bomba.currentIndexChanged.connect(self._al_cambiar_modo_bomba)
        f.addRow("Curva dada por:", self.cmb_modo_bomba)

        self.spn_q_bomba = _spin(0.01, 500.0, 5.0, 0.5, 3, "L/s")
        self.spn_q_bomba.valueChanged.connect(self._refrescar_curva)
        f.addRow("Caudal de diseño:", self.spn_q_bomba)

        self.spn_h_bomba = _spin(1.0, 400.0, 45.0, 1.0, 2, "m")
        self.spn_h_bomba.valueChanged.connect(self._refrescar_curva)
        f.addRow("Altura de diseño:", self.spn_h_bomba)

        self.txt_puntos_bomba = QLineEdit()
        self.txt_puntos_bomba.setPlaceholderText("0,52; 5,45; 10,25")
        self.txt_puntos_bomba.setToolTip(
            "Pares «caudal,altura» separados por punto y coma. El caudal en L/s "
            "y la altura en m. El primer punto debe ser el de cierre (caudal 0)."
        )
        self.txt_puntos_bomba.textChanged.connect(self._refrescar_curva)
        f.addRow("Puntos Q,H:", self.txt_puntos_bomba)

        self.btn_ficha = QPushButton("Curva desde ficha técnica…")
        self.btn_ficha.setToolTip(
            "Abre una tabla donde teclear o pegar la ficha del fabricante tal "
            "como viene: caudal y altura en sus unidades, rendimiento y NPSH "
            "requerido. Es la única forma de aprovechar el punto de mejor "
            "eficiencia y la comprobación de cavitación."
        )
        self.btn_ficha.clicked.connect(self.abrirFichaBomba.emit)
        f.addRow(self.btn_ficha)

        self.spn_vel_bomba = _spin(0.20, 1.50, 1.00, 0.05, 2)
        self.spn_vel_bomba.setToolTip(
            "Velocidad relativa a la nominal. Con variador de frecuencia, la "
            "altura escala con n² y el caudal con n."
        )
        self.spn_vel_bomba.valueChanged.connect(self._refrescar_curva)
        f.addRow("Velocidad:", self.spn_vel_bomba)

        self.spn_efic_bomba = _spin(0.0, 0.95, 0.0, 0.01, 2)
        self.spn_efic_bomba.setSpecialValueText("usar la global del proyecto")
        f.addRow("Eficiencia:", self.spn_efic_bomba)

        self.spn_prof_nivel = _spin(0.0, 300.0, 0.0, 0.5, 2, "m")
        self.spn_prof_nivel.setToolTip(
            "Profundidad del nivel dinámico bajo el terreno, en el punto de "
            "succión. Se guarda como carga fija del nodo de bombeo."
        )
        f.addRow("Nivel dinámico:", self.spn_prof_nivel)

        self.lbl_curva = QLabel()
        self.lbl_curva.setWordWrap(True)
        self.lbl_curva.setTextFormat(qt("RichText"))
        f.addRow(self.lbl_curva)

        f.addRow(_pista("Dibujar bomba"))

        h = QHBoxLayout()
        b_guardar = QPushButton("Guardar curva…")
        b_guardar.clicked.connect(self._guardar_curva)
        b_cargar = QPushButton("Cargar curva…")
        b_cargar.clicked.connect(self._cargar_curva)
        h.addWidget(b_guardar)
        h.addWidget(b_cargar)
        f.addRow(h)

        self._al_cambiar_modo_bomba()
        return g

    def _al_cambiar_modo_bomba(self, *_a):
        un_punto = self.cmb_modo_bomba.currentData() == "1p"
        for w in (self.spn_q_bomba, self.spn_h_bomba):
            w.setEnabled(un_punto)
        self.txt_puntos_bomba.setEnabled(not un_punto)
        if not un_punto and not self.txt_puntos_bomba.text().strip():
            # arrancar desde la curva de un punto ahorra teclear
            curva = CurvaBomba.de_un_punto(
                self.spn_q_bomba.value() / 1000.0, self.spn_h_bomba.value()
            )
            self.txt_puntos_bomba.setText(curva.a_texto(2, 2))
        self._refrescar_curva()

    def curva_bomba(self) -> CurvaBomba:
        nombre = self.txt_nombre_bomba.text().strip()
        if self.cmb_modo_bomba.currentData() == "1p":
            return CurvaBomba.de_un_punto(
                self.spn_q_bomba.value() / 1000.0, self.spn_h_bomba.value(), nombre
            )
        curva = CurvaBomba.desde_texto(self.txt_puntos_bomba.text(), nombre)
        # el rendimiento y el NPSH no caben en la casilla de texto: si la ficha
        # los trajo, se conservan mientras los puntos H-Q sigan siendo los suyos
        ficha = getattr(self, "_curva_ficha", None)
        if ficha is not None and _mismos_puntos(ficha, curva):
            return CurvaBomba(
                puntos=curva.puntos,
                nombre=nombre or ficha.nombre,
                rendimientos=ficha.rendimientos,
                npshr=ficha.npshr,
                ficha=ficha.ficha,
            )
        return curva

    def poner_curva_bomba(self, curva: CurvaBomba):
        """Deja en el panel la curva que devolvió la ventana de la ficha."""
        self._curva_ficha = curva
        self.txt_puntos_bomba.setText(curva.a_texto(3, 2))
        if curva.nombre:
            self.txt_nombre_bomba.setText(curva.nombre)
        indice = self.cmb_modo_bomba.findData("np")
        if indice >= 0:
            self.cmb_modo_bomba.setCurrentIndex(indice)
        self._refrescar_curva()

    def _refrescar_curva(self, *_a):
        if not vivo(self.lbl_curva):
            return
        curva = self.curva_bomba()
        problemas = curva.problemas()
        if problemas:
            self.lbl_curva.setText(
                f'<span style="color:#b91c1c">{problemas[0]}</span>'
            )
            return
        n = self.spn_vel_bomba.value()
        q_diseno = self.spn_q_bomba.value() / 1000.0
        h_diseno = curva.carga(q_diseno, n) if q_diseno > 0 else 0.0
        coef = curva.coeficientes()
        ajuste = (
            f" · H = {coef[0]:.1f} − {coef[1]:.4g}·Q<sup>{coef[2]:.3f}</sup>"
            if coef
            else " · interpolada entre puntos"
        )
        self.lbl_curva.setText(
            f'<span style="color:#334155">Cierre '
            f"<b>{curva.carga(0.0, n):.1f} m</b> · máximo "
            f"<b>{curva.q_max() * n * 1000:.2f} L/s</b> · a "
            f"{q_diseno * 1000:.2f} L/s da <b>{h_diseno:.1f} m</b>{ajuste}</span>"
        )

    def config_bomba(self) -> ConfigBomba:
        return ConfigBomba(
            curva=self.curva_bomba(),
            velocidad=self.spn_vel_bomba.value(),
            eficiencia=self.spn_efic_bomba.value(),
            nombre=self.txt_nombre_bomba.text().strip(),
            profundidad_nivel=self.spn_prof_nivel.value(),
        )

    def _guardar_curva(self):
        curva = self.curva_bomba()
        if curva.vacia:
            QMessageBox.warning(self, "Curva vacía", "Defina primero la curva.")
            return
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Guardar curva de bomba", "bombas.json", "JSON (*.json)"
        )
        if not ruta:
            return
        catalogo = CatalogoBombas()
        if os.path.exists(ruta):
            try:
                with open(ruta, encoding="utf-8") as fh:
                    catalogo = CatalogoBombas.from_json(fh.read())
            except Exception:  # noqa: BLE001
                catalogo = CatalogoBombas()
        catalogo.bombas = [
            b for b in catalogo.bombas if b.nombre.strip().lower() != curva.nombre.strip().lower()
        ] + [curva]
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write(catalogo.to_json())
        self.mensaje(f"Curva guardada en {os.path.basename(ruta)}.", "ok")

    def _cargar_curva(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Curva de bomba", "", "JSON (*.json)"
        )
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8") as fh:
                catalogo = CatalogoBombas.from_json(fh.read())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Error", f"No se pudo leer el archivo:\n{exc}")
            return
        if not catalogo.bombas:
            QMessageBox.warning(self, "Sin curvas", "El archivo no tiene ninguna curva.")
            return
        curva = catalogo.bombas[0]
        if len(catalogo.bombas) > 1:
            from qgis.PyQt.QtWidgets import QInputDialog

            nombres = [b.nombre or f"curva {i + 1}" for i, b in enumerate(catalogo.bombas)]
            elegido, ok = QInputDialog.getItem(
                self, "Curvas disponibles", "Bomba:", nombres, 0, False
            )
            if not ok:
                return
            curva = catalogo.bombas[nombres.index(elegido)]
        self.txt_nombre_bomba.setText(curva.nombre)
        self.txt_puntos_bomba.setText(curva.a_texto(2, 2))
        indice = self.cmb_modo_bomba.findData("np" if len(curva.puntos) > 3 else "3p")
        if indice >= 0:
            self.cmb_modo_bomba.setCurrentIndex(indice)
        self._refrescar_curva()
        self.mensaje(f"Curva «{curva.nombre or 'sin nombre'}» cargada.", "ok")

    def _tab_analisis(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        v.addWidget(
            _pista_menu(
                "Análisis",
                "Verificar red, Predimensionar, Calcular, Perfil longitudinal y "
                "Exportar .INP",
            )
        )

        h = QHBoxLayout()
        self.lbl_motor = QLabel("Motor: sin detectar")
        self.lbl_motor.setWordWrap(True)
        h.addWidget(self.lbl_motor, 1)
        self.btn_motor = QPushButton("Comprobar")
        self.btn_motor.setToolTip(
            "Vuelve a buscar el motor EPANET. Úselo tras instalarlo."
        )
        self.btn_motor.clicked.connect(self.comprobarMotor.emit)
        h.addWidget(self.btn_motor)
        v.addLayout(h)

        v.addWidget(self._grupo_etiquetas())

        self.resumen = QTextBrowser()
        self.resumen.setMinimumHeight(120)
        v.addWidget(self.resumen, 1)
        return w

    def _grupo_etiquetas(self) -> QGroupBox:
        """Las etiquetas del plano, aquí y no solo en el menú de la barra.

        Se pidieron «en la pestaña de análisis», que es donde se mira después de
        calcular: es el momento en que uno quiere ver los números sobre el mapa.
        El botón abre la misma ventana que el menú, así que no hay dos sitios
        que mantener, solo dos puertas.
        """
        g = QGroupBox("Etiquetas del plano")
        v = QVBoxLayout(g)

        self.lbl_etiquetas = QLabel("")
        self.lbl_etiquetas.setWordWrap(True)
        self.lbl_etiquetas.setStyleSheet("color:#475569")
        v.addWidget(self.lbl_etiquetas)

        self.chk_flechas = QCheckBox("Flecha del sentido del flujo")
        self.chk_flechas.setToolTip(
            "Una punta de flecha en el medio de cada tramo, como el «Flow arrow» "
            "de EPANET. Se aplica al momento sobre el grupo «Resultados»."
        )
        self.chk_flechas.toggled.connect(self.alternarFlechas.emit)
        v.addWidget(self.chk_flechas)

        self.btn_etiquetas = QPushButton("Elegir qué se etiqueta…")
        self.btn_etiquetas.setToolTip(
            "Caudal, velocidad, presión, carga, demanda… sobre las capas del "
            "grupo «Resultados», con el tamaño de letra y el halo."
        )
        self.btn_etiquetas.clicked.connect(self.elegirEtiquetas.emit)
        v.addWidget(self.btn_etiquetas)
        return g

    def mostrar_etiquetas(self, opciones) -> None:
        """Refleja en el panel lo que hay puesto. La casilla no reemite."""
        from ..core import etiquetas as et_mod

        if vivo(self.lbl_etiquetas):
            # solo la primera letra: `capitalize()` pondría en minúsculas todo
            # lo demás y dejaría «caudal (l/s)» donde dice «Caudal (L/s)»
            texto = et_mod.resumen(opciones)
            self.lbl_etiquetas.setText(texto[:1].upper() + texto[1:] + ".")
        if vivo(self.chk_flechas):
            anterior = self.chk_flechas.blockSignals(True)
            self.chk_flechas.setChecked(bool(opciones.flechas))
            self.chk_flechas.blockSignals(anterior)

    def _tab_adt(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox("Datos de bombeo")
        f = QFormLayout(g)
        self.spn_nivel_dinamico = _spin(0.0, 300.0, 0.0, 1.0, 2, "m")
        f.addRow("Nivel dinámico del pozo:", self.spn_nivel_dinamico)
        self.spn_hf_succion = _spin(0.0, 50.0, 0.5, 0.1, 2, "m")
        f.addRow("Pérdida en succión:", self.spn_hf_succion)
        self.spn_hf_impulsion = _spin(0.0, 200.0, 0.0, 0.5, 2, "m")
        f.addRow("Pérdida en impulsión:", self.spn_hf_impulsion)
        self.spn_ef_bomba = _spin(0.30, 0.95, 0.70, 0.01, 2)
        f.addRow("Eficiencia de la bomba:", self.spn_ef_bomba)
        self.spn_ef_motor = _spin(0.50, 0.99, 0.90, 0.01, 2)
        f.addRow("Eficiencia del motor:", self.spn_ef_motor)
        self.spn_margen = _spin(0.0, 30.0, 5.0, 0.5, 2, "m")
        f.addRow("Margen de seguridad:", self.spn_margen)
        v.addWidget(g)

        g = QGroupBox("Cabezal")
        f = QFormLayout(g)
        self.chk_arena = QCheckBox("Filtro de arena")
        self.chk_arena.setChecked(True)
        self.chk_malla = QCheckBox("Filtro de malla / anillas")
        self.chk_malla.setChecked(True)
        self.chk_hidrociclon = QCheckBox("Hidrociclón")
        self.chk_fertirriego = QCheckBox("Equipo de fertirriego")
        self.chk_fertirriego.setChecked(True)
        for c in (self.chk_arena, self.chk_malla, self.chk_hidrociclon, self.chk_fertirriego):
            f.addRow(c)
        v.addWidget(g)

        v.addWidget(_pista("Calcular ADT"))

        self.salida_adt = QTextBrowser()
        self.salida_adt.setFontFamily("monospace")
        self.salida_adt.setMinimumHeight(120)
        v.addWidget(self.salida_adt, 1)
        return w

    # ------------------------------------------------------------------
    # utilidades de UI
    # ------------------------------------------------------------------

    def _recargar_emisores(self):
        self.cmb_emisor.clear()
        for e in self.catalogo_emisores.emisores:
            self.cmb_emisor.addItem(f"[{e.tipo}] {e.etiqueta()}", e)

    #: Presión de trabajo que se preselecciona cuando el usuario cambia de
    #: material. Es la clase corriente en riego —PVC C-10, PE PN 10—; si el
    #: material no la tiene, se coge la primera que llegue a ella, y si ninguna
    #: llega, la más alta que haya.
    PN_PREFERIDA = 10.0

    def _recargar_materiales(self, combo: QComboBox, preferido: str = ""):
        """Llena el desplegable de material desde el catálogo cargado."""
        if not vivo(combo):
            return
        materiales = self.catalogo_tuberias.materiales()
        anterior = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(materiales)
        for candidato in (anterior, preferido):
            i = combo.findText(candidato)
            if i >= 0:
                combo.setCurrentIndex(i)
                break
        combo.blockSignals(False)

    def _recargar_presiones(self, combo: QComboBox, material: str):
        """Llena el desplegable de presión nominal para ese material."""
        if not vivo(combo):
            return
        presiones = self.catalogo_tuberias.presiones(material)
        combo.blockSignals(True)
        combo.clear()
        for pn in presiones:
            combo.addItem(f"PN {pn:g}  ({pn:g} bar)", pn)
        combo.addItem("Todas las clases", None)
        # se prefiere la clase corriente de riego, no la primera de la lista:
        # abrir el plugin y encontrar PN 3.2 seleccionado invita a diseñar con
        # una tubería que casi nunca es la que se compra
        arriba = [p for p in presiones if p >= self.PN_PREFERIDA]
        elegida = arriba[0] if arriba else (presiones[-1] if presiones else None)
        i = combo.findData(elegida)
        combo.setCurrentIndex(max(0, i))
        combo.blockSignals(False)

    def _al_cambiar_material(self, material: str, combo_pn: QComboBox, combo_diam: QComboBox):
        """Al cambiar de material hay que rehacer las dos listas de abajo.

        Primero las presiones, porque cada material tiene las suyas —el PE de
        riego llega a PN 4 y el PE 100 a PN 25—, y solo después los diámetros,
        que dependen de las dos cosas.
        """
        self._recargar_presiones(combo_pn, material)
        self._recargar_diametros(combo_diam, material, combo_pn.currentData())

    def _recargar_diametros(self, combo: QComboBox, material: str, pn=None):
        if not vivo(combo):
            return
        anterior = combo.currentData()
        combo.clear()
        combo.addItem("Automático (mínimo que cumple)", None)
        for t in self.catalogo_tuberias.filtrar(material, pn):
            combo.addItem(t.detalle(), t)
        if anterior is not None:
            i = combo.findData(anterior)
            if i >= 0:
                combo.setCurrentIndex(i)

    def recargar_dem(self):
        if not vivo(self.cmb_dem):
            return
        actual = self.cmb_dem.currentData()
        self.cmb_dem.clear()
        self.cmb_dem.addItem("(ninguno — cotas en 0)", None)
        for capa in QgsProject.instance().mapLayers().values():
            if isinstance(capa, QgsRasterLayer) and capa.bandCount() == 1:
                self.cmb_dem.addItem(capa.name(), capa)
        # conservar la selección del usuario si esa capa sigue en el proyecto
        if actual is not None:
            indice = self.cmb_dem.findData(actual)
            if indice >= 0:
                self.cmb_dem.setCurrentIndex(indice)

    def dem_seleccionado(self) -> Optional[QgsRasterLayer]:
        if not vivo(self.cmb_dem):
            return None
        capa = self.cmb_dem.currentData()
        return capa if vivo(capa) else None

    def _cargar_catalogo_tuberias(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Catálogo de tuberías", "", "JSON (*.json)"
        )
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8") as fh:
                self.catalogo_tuberias = CatalogoTuberias.from_json(fh.read())
            self._recargar_diametros(self.cmb_diam_lateral, self.cmb_mat_lateral.currentText())
            self.mensaje(f"Catálogo de tuberías cargado: {len(self.catalogo_tuberias.tuberias)} diámetros.")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Error", f"No se pudo leer el catálogo:\n{exc}")

    def _cargar_catalogo_emisores(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Catálogo de emisores", "", "JSON (*.json)"
        )
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8") as fh:
                self.catalogo_emisores = CatalogoEmisores.from_json(fh.read())
            self._recargar_emisores()
            self.mensaje(f"Catálogo de emisores cargado: {len(self.catalogo_emisores.emisores)} modelos.")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Error", f"No se pudo leer el catálogo:\n{exc}")

    def _exportar_catalogos(self):
        carpeta = QFileDialog.getExistingDirectory(self, "Carpeta donde exportar")
        if not carpeta:
            return
        with open(os.path.join(carpeta, "tuberias.json"), "w", encoding="utf-8") as fh:
            fh.write(self.catalogo_tuberias.to_json())
        with open(os.path.join(carpeta, "emisores.json"), "w", encoding="utf-8") as fh:
            fh.write(self.catalogo_emisores.to_json())
        self.mensaje(f"Catálogos exportados a {carpeta}. Edítelos y vuelva a cargarlos.")

    # ------------------------------------------------------------------
    # lectura de la configuración
    # ------------------------------------------------------------------

    def leer_parametros(self) -> ParametrosProyecto:
        p = self.parametros
        p.modo_emisor = self.cmb_modo.currentData()
        p.metodo_perdida = self.cmb_metodo.currentData()
        p.modelo_demanda = self.cmb_demanda.currentData()
        p.presion_servicio_req = self.spn_p_servicio.value()
        p.v_max = self.spn_vmax.value()
        p.tolerancia_caudal = self.spn_tol_q.value() / 100.0
        p.incluir_perdidas_locales = self.chk_locales.isChecked()
        p.factor_perdidas_locales = self.spn_locales.value() / 100.0
        p.eficiencia_bomba = self.spn_ef_bomba.value()
        p.eficiencia_motor = self.spn_ef_motor.value()
        p.margen_seguridad = self.spn_margen.value()
        return p

    def config_lateral(self) -> ConfigLateral:
        return ConfigLateral(
            emisor=self.cmb_emisor.currentData(),
            separacion=self.spn_sep_emisor.value(),
            primero_a_mitad=self.chk_primero_mitad.isChecked(),
            agrupar_cada=self.spn_agrupar.value(),
            material=self.cmb_mat_lateral.currentText(),
            pn_bar=self.cmb_pn_lateral.currentData() if vivo(self.cmb_pn_lateral) else None,
            tuberia=self.cmb_diam_lateral.currentData(),
            retiro_borde=self.spn_retiro.value(),
        )

    # --- sectores ------------------------------------------------------

    def _recargar_sectores(self, filas):
        """`filas` es [(fid, etiqueta), ...] de la capa de sectores."""
        if not vivo(self.cmb_sector):
            return
        anterior = self.cmb_sector.currentData()
        self.cmb_sector.clear()
        self.cmb_sector.addItem("Automático (el sector bajo el trazo)", "auto")
        self.cmb_sector.addItem("(ninguno — largo fijo)", None)
        for fid, etiqueta in filas:
            self.cmb_sector.addItem(etiqueta, int(fid))
        if anterior is not None:
            indice = self.cmb_sector.findData(anterior)
            if indice >= 0:
                self.cmb_sector.setCurrentIndex(indice)

    def recargar_sectores(self, filas):
        self._recargar_sectores(filas)

    def sector_elegido(self):
        """'auto', None (ninguno) o el fid del sector seleccionado."""
        if not vivo(self.cmb_sector):
            return "auto"
        return self.cmb_sector.currentData()

    def nombre_sector_nuevo(self) -> str:
        return self.txt_nombre_sector.text().strip() if vivo(self.txt_nombre_sector) else ""

    # --- autoensamblado ------------------------------------------------

    def enganche_pedido(self) -> bool:
        return vivo(self.chk_enganche) and self.chk_enganche.isChecked()

    def _al_cambiar_enganche_qgis(self, activo: bool):
        """Enciende o apaga la consulta al autoensamblado del proyecto."""
        from . import herramientas as herr

        herr.USAR_ENGANCHE_DEL_PROYECTO = bool(activo)
        if activo:
            self.mensaje(
                "Autoensamblado de QGIS activado para las herramientas del "
                "plugin. Si QGIS se cierra al mover el ratón sobre el mapa, "
                "vuelva a desmarcarlo: es un fallo de QGIS al construir su "
                "índice de enganche, no algo que el plugin pueda evitar.",
                "aviso",
            )

    def enganche_de_qgis(self) -> bool:
        return vivo(self.chk_enganche_qgis) and self.chk_enganche_qgis.isChecked()

    def tolerancia_enganche(self) -> float:
        return self.spn_tol_enganche.value() if vivo(self.spn_tol_enganche) else 12.0

    def enganche_a_todas(self) -> bool:
        return vivo(self.chk_enganche_todas) and self.chk_enganche_todas.isChecked()

    def config_tuberia(self) -> ConfigTuberia:
        return ConfigTuberia(
            tipo=self.cmb_tipo_tuberia.currentData(),
            material=self.cmb_mat_tuberia.currentText(),
            pn_bar=self.cmb_pn_tuberia.currentData() if vivo(self.cmb_pn_tuberia) else None,
            tuberia=self.cmb_diam_tuberia.currentData(),
            longitud_fija=(
                self.spn_longitud_fija.value() if vivo(self.spn_longitud_fija) else 0.0
            ),
        )

    def config_portalateral(self) -> ConfigPortalateral:
        dh = self.spn_dh_adm.value()
        return ConfigPortalateral(
            separacion_laterales=self.spn_sep_lateral.value(),
            lados=self.cmb_lados.currentData(),
            largo_lateral=self.spn_largo_lateral.value(),
            config_lateral=self.config_lateral(),
            generar_laterales=self.chk_generar_laterales.isChecked(),
            material=self.cmb_mat_porta.currentText(),
            pn_bar=self.cmb_pn_porta.currentData() if vivo(self.cmb_pn_porta) else None,
            telescopico=self.chk_telescopico.isChecked(),
            max_diametros=self.spn_max_diam.value(),
            dh_admisible=dh if dh > 0 else None,
            retiro_borde=self.spn_retiro.value(),
        )

    def filtros_cabezal(self) -> dict:
        return {
            "arena": self.chk_arena.isChecked(),
            "malla": self.chk_malla.isChecked(),
            "hidrociclon": self.chk_hidrociclon.isChecked(),
            "fertirriego": self.chk_fertirriego.isChecked(),
        }

    # ------------------------------------------------------------------
    # salida
    # ------------------------------------------------------------------

    def mensaje(self, texto: str, nivel: str = "info"):
        if not vivo(self.log):
            return
        color = {"info": "#334155", "aviso": "#b45309", "error": "#b91c1c", "ok": "#15803d"}[nivel]
        self.log.append(f'<span style="color:{color}">{texto}</span>')
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

        if vivo(self.caja_log) and self.caja_log.isHidden():
            if nivel == "error":
                # un error no se puede perder detrás de un panel plegado
                self.alternar_mensajes(True)
            else:
                self._sin_leer += 1
                self._actualizar_boton_log()

    def mensajes(self, lista, nivel: str = "aviso"):
        for m in lista:
            self.mensaje(m, nivel)

    def mostrar_resumen(self, html: str):
        if not vivo(self.resumen):
            return
        self.resumen.setHtml(html)
        self.tabs.setCurrentIndex(2)

    def mostrar_adt(self, texto: str):
        if not vivo(self.salida_adt):
            return
        self.salida_adt.setPlainText(texto)
        self.tabs.setCurrentIndex(3)

