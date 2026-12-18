"""Panel acoplable principal del plugin."""

from __future__ import annotations

import contextlib

from ..core.registro import silenciado

import os
from typing import Optional

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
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
from . import modo as modo_mod
from ..core.i18n import tr

SIN_MARCO = buscar_enum(QFrame, "NoFrame")
ESQUINA_SUP_DER = qt("TopRightCorner")
ORIENTACION_H = qt("Horizontal")
ORIENTACION_V = qt("Vertical")
CLAVE_LOG_VISIBLE = "agroft_hidraulica/panel_mensajes_visible"
CLAVE_LOG_ALTO = "agroft_hidraulica/panel_mensajes_alto"

#: pestañas del panel, una por etapa (0.85): clave, texto e icono
ETAPAS_PANEL = (
    ("estado", "Estado", "panel"),
    ("agronomia", "Agronomía", "agronomia"),
    ("trazado", "Trazado", "sector"),
    ("elementos", "Elementos", "bomba"),
    ("calculo", "Cálculo", "epanet"),
    ("verificacion", "Verificación", "perfil"),
    ("salidas", "Salidas", "resultados"),
)
TITULOS_PANEL = {
    "estado": "Estado del proyecto y siguiente paso",
    "agronomia": "1. Agronomía: el diseño agronómico del proyecto",
    "trazado": "2. Trazado: fundo, subunidades, laterales y conducción",
    "elementos": "3. Elementos y diámetros: bomba, reservorio, tanque, válvulas",
    "calculo": "4. Cálculo: resultados de la red, turnos y bomba",
    "verificacion": "5. Verificación: válvulas, presiones, ariete, lavado",
    "salidas": "6. Salidas: presentación, costos e informes",
}
INDICE_ETAPA = {e: i for i, (e, _t, _i) in enumerate(ETAPAS_PANEL)}
#: la página de la herramienta activa vivía en la pestaña 0 («Diseño»)
TAB_DISENO = INDICE_ETAPA["trazado"]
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
from . import estilo
from .dialogo_parametros import DialogoParametros
from .dock_presentacion import DockPresentacion
from .dock_resultados import DockResultados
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


def _geometria_es(capa, *tipos: str) -> bool:
    """¿La capa es vectorial y de alguno de esos tipos («Line», «Polygon»)?

    Vale para QGIS 3 (QgsWkbTypes.LineGeometry) y QGIS 4 (Qgis.GeometryType.Line).
    """
    metodo = getattr(capa, "geometryType", None)
    if metodo is None:
        return False
    try:
        actual = metodo()
    except Exception:  # noqa: BLE001
        silenciado()
        return False
    candidatos = []
    try:
        from qgis.core import QgsWkbTypes

        candidatos += [buscar_enum(QgsWkbTypes, f"{t}Geometry") for t in tipos]
    except ImportError:
        pass
    try:
        from qgis.core import Qgis

        clase = getattr(Qgis, "GeometryType", None)
        if clase is not None:
            candidatos += [getattr(clase, t, None) for t in tipos]
    except ImportError:
        pass
    return any(c is not None and actual == c for c in candidatos)


def _es_linea_o_poligono(capa) -> bool:
    return _geometria_es(capa, "Line", "Polygon")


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
    ayudaMotor = pyqtSignal()
    #: llevar al dibujo el marco, el emisor y los laterales del diseño agronómico
    traerAgronomia = pyqtSignal()
    abrirFichaBomba = pyqtSignal()
    elegirEtiquetas = pyqtSignal()
    alternarFlechas = pyqtSignal(bool)
    #: botones del panel que piden una acción de la barra (su clave)
    pedirAccion = pyqtSignal(str)
    #: «Terminar herramienta»: el plugin suelta la del mapa
    terminarHerramienta = pyqtSignal()
    #: un enlace de un mensaje pide ir a estos nodos y tramos
    irA = pyqtSignal(object, object)
    #: algo de lo que se guarda en el proyecto cambió (lo escucha el plugin)
    estadoCambiado = pyqtSignal()

    def __init__(self, iface, parent=None):
        super().__init__("AGROFT Riego", parent)
        self.iface = iface
        #: función que convierte en enlaces los ids de un mensaje (la pone el plugin)
        self.enlazar = None
        self.catalogo_tuberias: CatalogoTuberias = catalogo_por_defecto()
        self.catalogo_emisores: CatalogoEmisores = catalogo_emisores_por_defecto()
        self.parametros = ParametrosProyecto()

        contenedor = QWidget()
        layout = QVBoxLayout(contenedor)
        layout.setContentsMargins(6, 6, 6, 6)

        # los grupos se crean una vez; el panel Diseño enseña los de la
        # herramienta activa y el diálogo de parámetros, los del proyecto
        self._crear_grupos_proyecto()
        self._crear_grupos_dibujo()
        self._crear_grupos_bombeo()
        self.dialogo_parametros = DialogoParametros(self)

        # el estado del proyecto y el siguiente paso, en su propia pestaña
        # (la primera). Hasta la 0.84 estaban dentro de la pestaña Diseño
        self._crear_grupos_estado()

        # los resultados y la presentación ya no son paneles aparte (0.85):
        # sus páginas van en las pestañas de etapa de este panel
        self.dock_resultados = DockResultados(contenedor)
        r = self.dock_resultados
        r.hide()
        r.comprobarMotor.connect(self.comprobarMotor.emit)
        r.ayudaMotor.connect(self.ayudaMotor.emit)
        r.elegirEtiquetas.connect(self.elegirEtiquetas.emit)
        r.alternarFlechas.connect(self.alternarFlechas.emit)
        r.pedirPagina.connect(self.ir_a_pagina)
        # nombres de antes, para quien los busque en el panel
        self.resumen = r.resumen
        self.salida_adt = r.salida_adt
        self.lbl_motor = r.lbl_motor
        self.btn_motor = r.btn_motor
        self.btn_ayuda_motor = r.btn_ayuda_motor
        self.lbl_etiquetas = r.lbl_etiquetas
        self.chk_flechas = r.chk_flechas
        self.btn_etiquetas = r.btn_etiquetas
        self.tabs_resultados = r.tabs_calculo
        self.presentacion = DockPresentacion(contenedor)

        # una pestaña por etapa, en el orden de la barra y del menú
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        self.pagina_herramienta = _desplazable(self._tab_diseno())
        self.tabs_salidas = QTabWidget()
        self.tabs_salidas.setDocumentMode(True)
        self.tabs_salidas.addTab(self.presentacion, tr("Presentación"))
        self.tabs_salidas.addTab(r.paginas["costos"], tr("Costos"))
        self.tabs_salidas.addTab(r.paginas["informes"], tr("Informes"))
        calculo = QWidget()
        vc = QVBoxLayout(calculo)
        vc.setContentsMargins(0, 2, 0, 0)
        vc.addWidget(r.caja_motor)
        vc.addWidget(r.tabs_calculo, 1)
        paginas = {
            "estado": _desplazable(self._tab_estado()),
            "agronomia": self._tab_agronomia(),
            "trazado": self._tab_contenedor("trazado"),
            "elementos": self._tab_contenedor("elementos"),
            # dentro de un área desplazable: las tablas piden ~180 px de mínimo
            # y el panel debe poder encogerse bajo otros paneles de QGIS
            "calculo": _desplazable(calculo),
            "verificacion": r.tabs_verificacion,
            "salidas": self.tabs_salidas,
        }
        from .barra import icono as _icono

        for etapa, titulo, nombre_icono in ETAPAS_PANEL:
            self.tabs.addTab(paginas[etapa], _icono(nombre_icono), titulo)
            self.tabs.setTabToolTip(self.tabs.count() - 1, TITULOS_PANEL[etapa])
        # seis pestañas con nombre no caben en un panel lateral: solo la
        # actual lleva su nombre, las demás su icono (el nombre, en el tooltip)
        self.tabs.currentChanged.connect(self._nombrar_pestanas)
        self._nombrar_pestanas(self.tabs.currentIndex())
        # «?»: qué se hace en la etapa de la pestaña abierta (0.86)
        self.btn_ayuda = QToolButton()
        self.btn_ayuda.setText("?")
        self.btn_ayuda.setAutoRaise(True)
        self.btn_ayuda.setToolTip(tr("Ayuda de esta pestaña: qué se hace en la etapa y con qué"))
        self.btn_ayuda.setAccessibleName("Ayuda de la pestaña")
        self.btn_ayuda.clicked.connect(self.mostrar_ayuda)
        self.tabs.setCornerWidget(self.btn_ayuda, ESQUINA_SUP_DER)
        # Tab: pestañas, «?», el contenido de la pestaña y, al final, Mensajes
        QWidget.setTabOrder(self.tabs.tabBar(), self.btn_ayuda)
        self.tabs.currentChanged.connect(self._programar_tabulacion)
        self._ventana_ayuda = None
        self.tabs.currentChanged.connect(self._ayuda_al_dia)
        self._caja_trazado.addWidget(self.pagina_herramienta)

        # Mensajes: franja plegable al pie, debajo de las pestañas
        self.caja_log = self._caja_mensajes()
        self.divisor = QSplitter(ORIENTACION_V)
        self.divisor.addWidget(self.tabs)
        self.divisor.addWidget(self.caja_log)
        self.divisor.setStretchFactor(0, 1)
        self.divisor.setStretchFactor(1, 0)
        self.divisor.setCollapsible(0, False)
        self.divisor.setChildrenCollapsible(False)
        layout.addWidget(self.divisor, 1)
        self.btn_log = QToolButton()
        self.btn_log.setCheckable(True)
        self.btn_log.setAutoRaise(True)
        self.btn_log.setToolButtonStyle(qt("ToolButtonTextOnly"))
        self.btn_log.clicked.connect(self.alternar_mensajes)
        pie = QHBoxLayout()
        pie.setContentsMargins(0, 0, 0, 0)
        pie.addWidget(self.btn_log)
        pie.addStretch()
        self.chk_avanzado = QCheckBox(tr("Avanzado"))
        self.chk_avanzado.setToolTip(
            tr("Enseña también las verificaciones y los ajustes de especialista "
            "(simular el ariete, comparar protecciones, reguladoras, DDA y PDA…). "
            "En básico siguen en el menú y en el buscador."))
        self.chk_avanzado.toggled.connect(lambda v: self.aplicar_modo(v))
        pie.addWidget(self.chk_avanzado)
        layout.addLayout(pie)

        self._sin_leer = 0
        self.caja_log.setVisible(self._leer_ajuste_visible())
        self._actualizar_boton_log()

        # lo que se guarda en el .qgz: los valores de ahora son los de un
        # proyecto nuevo, y a ellos se vuelve al cerrar el proyecto
        self._aplicando_estado = False
        self._persistentes = self._widgets_persistentes()
        self._estado_inicial = self.estado()
        self._vigilar_cambios()
        self.aplicar_modo(modo_mod.leer(self._ajustes()), guardar=False)

        # los desplegables se encogen con el panel en vez de ensancharlo: con
        # «Automático (la subunidad bajo el trazo)» de ancho mínimo, el panel
        # Diseño salía con barra horizontal y la ayuda cortada
        ajuste = buscar_enum(QComboBox, "AdjustToMinimumContentsLengthWithIcon")
        # los grupos que no están en la página visible no cuelgan del
        # contenedor: se recorren aparte
        raices = [contenedor, self.dialogo_parametros] + [
            getattr(self, n) for n in self._nombres_de_grupos()
        ]

        def todos(tipo):
            vistos = []
            for r in raices:
                for w in [r] + r.findChildren(tipo):
                    if isinstance(w, tipo) and w not in vistos:
                        vistos.append(w)
            return vistos

        for combo in todos(QComboBox):
            if ajuste is not None:
                combo.setSizeAdjustPolicy(ajuste)
            combo.setMinimumContentsLength(8)
        # y los números con texto especial («automático (45% de la
        # subunidad)») piden de mínimo todo ese texto: se les fija uno corto
        for caja in todos(QAbstractSpinBox):
            caja.setMinimumWidth(70)
        envolver = buscar_enum(QFormLayout, "WrapLongRows")
        if envolver is not None:
            for forma in todos(QFormLayout):
                forma.setRowWrapPolicy(envolver)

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
        titulo = QLabel(tr("<b>Mensajes</b>"))
        fila.addWidget(titulo)
        fila.addStretch()

        b_copiar = QToolButton()
        b_copiar.setText(tr("Copiar"))
        b_copiar.setAutoRaise(True)
        b_copiar.setToolTip(tr("Copia todos los mensajes al portapapeles"))
        b_copiar.clicked.connect(self.copiar_mensajes)
        fila.addWidget(b_copiar)

        b_limpiar = QToolButton()
        b_limpiar.setText(tr("Limpiar"))
        b_limpiar.setAutoRaise(True)
        b_limpiar.clicked.connect(self.limpiar_mensajes)
        fila.addWidget(b_limpiar)

        b_cerrar = QToolButton()
        b_cerrar.setText("✕")
        b_cerrar.setAutoRaise(True)
        b_cerrar.setToolTip(tr("Ocultar los mensajes"))
        b_cerrar.clicked.connect(lambda: self.alternar_mensajes(False))
        fila.addWidget(b_cerrar)
        v.addLayout(fila)

        self.log = QTextBrowser()
        # los enlaces los atiende el panel: los «agroft:» llevan a un elemento
        # del mapa, y dejar que el navegador los siguiera vaciaría los mensajes
        self.log.setOpenLinks(False)
        # el azul de enlace por defecto casi no se ve con el tema oscuro
        self.log.document().setDefaultStyleSheet(f"a {{ color: {estilo.color('enlace')}; }}")
        self.log.anchorClicked.connect(self._al_pulsar_enlace)
        self.log.setMinimumHeight(60)
        v.addWidget(self.log, 1)
        return caja

    def _ajustes(self):
        from qgis.core import QgsSettings

        return QgsSettings()

    def traducir_interfaz(self) -> int:
        """Con el plugin en inglés, traduce el panel ya construido, el diálogo
        de parámetros y los grupos que no cuelgan de ninguno de los dos."""
        from . import idioma as idioma_mod

        raices = [self, self.dialogo_parametros, self.dock_resultados, self.presentacion]
        raices += [getattr(self, n, None) for n in self._nombres_de_grupos()]
        n = idioma_mod.traducir(*raices)
        if n:
            self._nombrar_pestanas(self.tabs.currentIndex())
            self._actualizar_boton_log()
            self.aplicar_modo()
        return n

    def modo_avanzado(self) -> bool:
        return bool(getattr(self, "_modo_avanzado", False))

    def aplicar_modo(self, avanzado=None, guardar: bool = True) -> None:
        """Básico o avanzado: qué controles y botones se ven (`gui/modo.py`).
        Sin argumento, repasa el modo que hay (y el aviso de ocultos)."""
        if avanzado is None:
            avanzado, guardar = self.modo_avanzado(), False
        avanzado = bool(avanzado)
        self._modo_avanzado = avanzado
        ocultos = 0
        iniciales = (getattr(self, "_estado_inicial", None) or {}).get("controles", {})
        claves = {id(w): c for c, w in (getattr(self, "_persistentes", None) or {}).items()}
        for nombre in modo_mod.CONTROLES_AVANZADOS:
            w = getattr(self, nombre, None)
            if w is None or not vivo(w):
                continue
            modo_mod.mostrar(w, avanzado)
            clave = claves.get(id(w))
            if not avanzado and clave in iniciales \
                    and self._leer_control(w) != iniciales[clave]:
                ocultos += 1
        if vivo(self.dock_resultados):
            self.dock_resultados.modo_avanzado(avanzado)
        if vivo(self.chk_avanzado):
            self.chk_avanzado.blockSignals(True)
            self.chk_avanzado.setChecked(avanzado)
            self.chk_avanzado.blockSignals(False)
        dialogo = getattr(self, "dialogo_parametros", None)
        if dialogo is not None and vivo(dialogo):
            dialogo.poner_modo(avanzado, modo_mod.texto_ocultos(ocultos))
        if guardar:
            modo_mod.guardar(self._ajustes(), avanzado)

    def _leer_ajuste_visible(self) -> bool:
        try:
            return self._ajustes().value(CLAVE_LOG_VISIBLE, False, type=bool)
        except Exception:  # noqa: BLE001
            silenciado()
            return False

    def alternar_mensajes(self, visible: bool = None):
        """Muestra u oculta el panel lateral de mensajes."""
        if not vivo(self.caja_log):
            return
        if visible is None:
            visible = self.caja_log.isHidden()
        if visible:
            alto = 150
            try:
                alto = int(self._ajustes().value(CLAVE_LOG_ALTO, 150))
            except Exception:  # noqa: BLE001
                silenciado()
                pass
            self.caja_log.setVisible(True)
            total = max(self.divisor.height(), 360)
            self.divisor.setSizes([max(total - alto, 200), alto])
            self._sin_leer = 0
        else:
            tamanos = self.divisor.sizes()
            if len(tamanos) > 1 and tamanos[1] > 0:
                try:
                    self._ajustes().setValue(CLAVE_LOG_ALTO, tamanos[1])
                except Exception:  # noqa: BLE001
                    silenciado()
                    pass
            self.caja_log.setVisible(False)
        try:
            self._ajustes().setValue(CLAVE_LOG_VISIBLE, visible)
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        self._actualizar_boton_log()

    def _actualizar_boton_log(self):
        if not vivo(self.btn_log):
            return
        visible = vivo(self.caja_log) and not self.caja_log.isHidden()
        self.btn_log.setChecked(visible)
        if visible:
            self.btn_log.setText("▾ " + tr("Mensajes"))
            self.btn_log.setToolTip(tr("Ocultar los mensajes"))
        else:
            pendientes = f" ({self._sin_leer})" if self._sin_leer else ""
            self.btn_log.setText("▸ " + tr("Mensajes") + pendientes)
            self.btn_log.setToolTip(tr("Mostrar los mensajes"))

    def copiar_mensajes(self):
        if not vivo(self.log):
            return
        from qgis.PyQt.QtWidgets import QApplication

        QApplication.clipboard().setText(self.log.toPlainText())
        self.mensaje(tr("Mensajes copiados al portapapeles."), "ok")

    def limpiar_mensajes(self):
        if vivo(self.log):
            self.log.clear()
        self._sin_leer = 0
        self._actualizar_boton_log()

    # ------------------------------------------------------------------
    # pestañas
    # ------------------------------------------------------------------

    def _crear_grupos_proyecto(self) -> None:
        """Autoensamblado, MDE, cálculo y catálogos.

        Viven en el diálogo «Parámetros del proyecto», salvo el MDE, que va en
        la página de estado del panel Diseño: es de lo primero que se elige.
        """
        self._crear_g_enganche()
        self._crear_g_dem()
        self._crear_g_calculo()
        self._crear_g_criterios()
        self._crear_g_ariete()
        self._crear_g_catalogos()

    def _crear_g_enganche(self) -> None:
        g_snap = QGroupBox(tr("Autoensamblado"))
        f = QFormLayout(g_snap)
        self.chk_enganche = QCheckBox(tr("Activarlo al usar las herramientas de dibujo"))
        self.chk_enganche.setChecked(True)
        self.chk_enganche.setToolTip(
            tr("Enciende el enganche sobre las capas del plugin mientras dibuja, y "
            "devuelve su configuración a como estaba al cambiar de herramienta.\n\n"
            "Sin enganche, los extremos de la tubería quedan a milímetros del "
            "nodo y la red aparece luego como «nodos desconectados de la fuente».")
        )
        f.addRow(self.chk_enganche)

        self.spn_tol_enganche = _spin(1.0, 50.0, 12.0, 1.0, 0, "px")
        f.addRow(tr("Tolerancia:"), self.spn_tol_enganche)

        self.chk_atajos = QCheckBox(tr("Mostrar las teclas junto al cursor al dibujar"))
        self.chk_atajos.setChecked(True)
        self.chk_atajos.setToolTip(
            tr("Un recuadro pequeño junto al cursor con lo que se está dibujando y las "
            "teclas de la herramienta (H en el portalateral, Mayús en la línea de "
            "referencia, Retroceso, Esc). Las herramientas a medida (tubería, subunidad, "
            "fundo) tienen siempre el suyo, con la longitud y el azimut."))
        f.addRow(self.chk_atajos)

        self.chk_enganche_qgis = QCheckBox(tr("Usar también el autoensamblado de QGIS"))
        self.chk_enganche_qgis.setChecked(False)
        self.chk_enganche_qgis.setToolTip(
            tr("El plugin engancha con su propio índice sobre red_nodos, red_tramos "
            "y riego_sectores (las subunidades), que es lo que conecta la red.\n\n"
            "Marcando esto se consulta además el autoensamblado de QGIS. Va "
            "apagado por omisión porque en QGIS 4.0 se han visto cierres en seco "
            "al construir su índice de enganche: no es una excepción que el "
            "plugin pueda atrapar, es una violación de acceso que se lleva por "
            "delante el programa. Enciéndalo solo si lo necesita y tenga el "
            "proyecto guardado.")
        )
        self.chk_enganche_qgis.toggled.connect(self._al_cambiar_enganche_qgis)
        f.addRow(self.chk_enganche_qgis)

        self.chk_enganche_todas = QCheckBox(tr("Enganchar también a las demás capas"))
        self.chk_enganche_todas.setToolTip(
            tr("Engancha también a todas las capas encendidas en el mapa (catastro, "
            "caminos, drenes, hitos), leyendo solo la parte que se ve. Por defecto "
            "solo se engancha a las capas del plugin, para no quedarse pegado a las "
            "curvas de nivel; al dibujar un fundo se engancha a todas "
            "aunque esto esté apagado.")
        )
        f.addRow(self.chk_enganche_todas)

        self.chk_enganche_siembra = QCheckBox(tr("Enganchar a las líneas y plantas del cultivo"))
        self.chk_enganche_siembra.setChecked(True)
        self.chk_enganche_siembra.setToolTip(
            tr("Las capas que deja «Líneas y plantas del cultivo»: así un lateral se "
            "dibuja justo sobre la línea de siembra y un emisor se pone en la planta. "
            "Se lee lo que rodea la vista del mapa, porque puede haber decenas de "
            "miles de plantas.")
        )
        f.addRow(self.chk_enganche_siembra)

        self.chk_enganche_centros = QCheckBox(tr("Enganchar al centro de los segmentos"))
        self.chk_enganche_centros.setChecked(True)
        self.chk_enganche_centros.setToolTip(
            tr("Además de vértices y bordes, el punto medio de cada segmento (marcado "
            "con un triángulo). Un portalateral que arranca en el centro de una "
            "tubería la parte allí y queda conectado a la red.")
        )
        f.addRow(self.chk_enganche_centros)

        self.g_enganche = g_snap

    def _crear_g_dem(self) -> None:
        g_dem = QGroupBox(tr("Modelo de elevación"))
        f = QFormLayout(g_dem)
        self.cmb_dem = QComboBox()
        f.addRow("MDE:", self.cmb_dem)
        self.g_dem = g_dem

    def _crear_g_calculo(self) -> None:
        g_par = QGroupBox(tr("Modelo hidráulico"))
        f = QFormLayout(g_par)
        self.cmb_modo = QComboBox()
        self.cmb_modo.addItem("Demanda fija (caudal nominal)", ModoEmisor.DEMANDA_FIJA)
        self.cmb_modo.addItem("Emisor dependiente de la presión (q = k·H^x)", ModoEmisor.EMISOR_PRESION)
        f.addRow(tr("Modelo de emisor:"), self.cmb_modo)

        self.cmb_demanda = QComboBox()
        self.cmb_demanda.addItem("Automático (según el modelo de emisor)", "auto")
        self.cmb_demanda.addItem("PDA — dependiente de la presión", "PDA")
        self.cmb_demanda.addItem("DDA — por demanda (clásico)", "DDA")
        self.cmb_demanda.setToolTip(
            tr("Modelo de demanda de EPANET 2.2.\n\n"
            "DDA: el nodo recibe su caudal nominal haya o no presión; si falta, "
            "EPANET lo compensa con presiones negativas. Es la verificación "
            "clásica de diseño: «¿entrega la red el caudal previsto?».\n\n"
            "PDA: el caudal se reduce cuando falta presión (fórmula de Wagner), "
            "que es lo que ocurre en campo. Coincide con el solver interno.\n\n"
            "Automático: PDA si los emisores se modelan por presión, DDA si son "
            "de demanda fija.")
        )
        f.addRow(tr("Modelo de demanda:"), self.cmb_demanda)

        self.spn_p_servicio = _spin(0.0, 60.0, 0.0, 0.5, 2, "m")
        self.spn_p_servicio.setSpecialValueText(tr("automático (p. mín. del emisor)"))
        self.spn_p_servicio.setToolTip(
            tr("Presión a partir de la cual el emisor entrega su caudal completo, en "
            "el modelo PDA. Por defecto se toma la presión mínima del emisor.")
        )
        f.addRow(tr("Presión requerida (PDA):"), self.spn_p_servicio)

        self.cmb_metodo = QComboBox()
        self.cmb_metodo.addItem("Hazen-Williams", "HW")
        self.cmb_metodo.addItem("Darcy-Weisbach", "DW")
        self.cmb_metodo.setCurrentIndex(1)      # Darcy-Weisbach por defecto
        f.addRow(tr("Pérdida de carga:"), self.cmb_metodo)
        self.spn_temp_agua = _spin(0.0, 45.0, 20.0, 1.0, 0, "°C")
        self.spn_temp_agua.setToolTip(
            tr("Temperatura del agua de riego. Cambia la viscosidad con la que calcula "
            "Darcy-Weisbach (a 10 °C los laterales pierden unos pocos por ciento más que a "
            "20 °C; a 30 °C, menos), la que se exporta a EPANET y la presión de vapor del "
            "golpe de ariete. Hazen-Williams no depende de ella. Al cambiarla se lleva "
            "también a la de la línea de succión (NPSH)."))
        f.addRow(tr("Temperatura del agua:"), self.spn_temp_agua)

        # pérdidas locales: también son del modelo
        self.chk_locales = QCheckBox(tr("Incluir pérdidas locales"))
        self.chk_locales.setChecked(False)
        f.addRow(self.chk_locales)

        self.spn_locales = _spin(0.0, 50.0, 10.0, 1.0, 1, "%")
        f.addRow(tr("Locales como % de la fricción:"), self.spn_locales)
        self.spn_locales_lat = _spin(-1.0, 50.0, -1.0, 1.0, 1, "%")
        self.spn_locales_lat.setSpecialValueText(tr("igual que el resto"))
        self.spn_locales_lat.setToolTip(
            tr("Porcentaje propio para los laterales, donde los «accesorios» son las "
            "inserciones de los emisores. Con «igual que el resto» se usa el de arriba; "
            "0 % si la pérdida de inserción ya va en otra parte."))
        f.addRow(tr("En los laterales:"), self.spn_locales_lat)
        # el porcentaje solo cuenta con las pérdidas locales activadas
        self.spn_locales.setEnabled(self.chk_locales.isChecked())
        self.spn_locales_lat.setEnabled(self.chk_locales.isChecked())
        self.chk_locales.toggled.connect(self.spn_locales.setEnabled)
        self.chk_locales.toggled.connect(self.spn_locales_lat.setEnabled)
        self.g_calculo = g_par

    def _crear_g_criterios(self) -> None:
        g_crit = QGroupBox(tr("Criterios de diseño"))
        f = QFormLayout(g_crit)
        self.spn_vmax = _spin(0.3, 5.0, 1.8, 0.1, 2, "m/s")
        f.addRow(tr("Velocidad máxima:"), self.spn_vmax)

        self.spn_v_lavado = _spin(0.1, 2.0, 0.3, 0.05, 2, "m/s")
        self.spn_v_lavado.setToolTip(
            tr("Velocidad que debe tener el agua en el final abierto del lateral para "
            "arrastrar los sedimentos al lavarlo. ASABE EP405 pide 0.3 m/s.")
        )
        f.addRow(tr("Velocidad de lavado:"), self.spn_v_lavado)

        self.spn_tol_q = _spin(1.0, 30.0, 10.0, 1.0, 1, "%")
        self.spn_tol_q.setToolTip(
            tr("Variación de caudal admisible entre emisores. Con x = 0.5 el 10% "
            "equivale a la clásica regla del 20% de variación de presión.")
        )
        f.addRow(tr("Variación de caudal admisible:"), self.spn_tol_q)

        self.spn_reparto = _spin(20.0, 80.0, 55.0, 5.0, 0, "%")
        self.spn_reparto.setToolTip(
            tr("Qué parte de la variación de presión admisible de la subunidad se "
            "da al lateral; el resto es del portalateral. Keller y Karmeli "
            "proponen 55 % y 45 %. Lo usan el dibujo del portalateral, el "
            "dimensionado del lateral y la pestaña Subunidades.")
        )
        f.addRow(tr("Parte para el lateral:"), self.spn_reparto)

        self.spn_margen_pc = _spin(0.0, 20.0, 2.0, 0.5, 1, "m")
        self.spn_margen_pc.setToolTip(
            tr("Presión que se exige a un emisor autocompensante para la ADT y el margen "
            "de presión: el mínimo de su rango de compensación más este margen, sin "
            "pasar de la nominal. Un gotero que regula desde 7 m con 2 m de margen pide "
            "9 m, no los 15 m de su nominal. Si el emisor tiene otra presión requerida "
            "escrita a mano (campo p_req), manda esa."))
        f.addRow(tr("Margen sobre la compensación:"), self.spn_margen_pc)
        self.chk_reajustar_consignas = QCheckBox(
            tr("Reajustar las consignas de las reductoras tras cada cálculo"))
        self.chk_reajustar_consignas.setChecked(True)
        self.chk_reajustar_consignas.setToolTip(
            tr("Después de calcular, cada reductora a la entrada de una subunidad pasa a la "
            "consigna que deja su emisor más desfavorable en el mínimo de compensación "
            "más el margen de arriba (sin redondear), y se vuelve a calcular "
            "con ellas. Escribe en el campo «consigna» de la capa de tramos."))
        f.addRow(self.chk_reajustar_consignas)

        self.g_criterios = g_crit

    def _crear_g_ariete(self) -> None:
        g_ar = QGroupBox(tr("Golpe de ariete"))
        f = QFormLayout(g_ar)
        self.cmb_proteccion_ariete = QComboBox()
        for clave, texto in (("ninguna", "Ninguna"),
                             ("ventosas", "Ventosas trifuncionales anti-golpe"),
                             ("calderin", "Calderín antiariete"),
                             ("calderin_ventosas", "Calderín y ventosas anti-golpe")):
            self.cmb_proteccion_ariete.addItem(texto, clave)
        self.cmb_proteccion_ariete.setToolTip(
            tr("Lo que protege la conducción cuando la bomba se para de golpe (un corte de "
            "luz). Con ventosas anti-golpe, donde hay ventosa entra aire y la presión se queda cerca de la atmosférica "
            "y «Ventosas» las propone con su diámetro. Con calderín (depósito "
            "hidroneumático a la salida de la bomba), se dimensiona su volumen para que "
            "la conducción no baje de la presión mínima de abajo. La válvula de alivio "
            "(«válvula antiariete») es otra cosa: descarga sobrepresiones y no evita la "
            "depresión."))
        f.addRow(tr("Protección antiariete:"), self.cmb_proteccion_ariete)
        self.spn_p_min_transitorio = _spin(-5.0, 30.0, 2.0, 0.5, 1, "m")
        self.spn_p_min_transitorio.setToolTip(
            tr("Lo más bajo que se admite en la conducción durante el golpe de ariete: con "
            "esto se dimensiona el calderín. 0 m es no llegar a vacío; un par de metros "
            "deja margen para los puntos altos."))
        f.addRow(tr("Presión mínima en el transitorio:"), self.spn_p_min_transitorio)
        self.chk_subunidades_cierran = QCheckBox(
            tr("Las subunidades se cierran al perder presión"))
        self.chk_subunidades_cierran.setToolTip(
            tr("Marcado: al pararse la bomba, cada subunidad deja de descargar cuando su presión "
            "baja de la de cierre (válvula hidráulica normalmente cerrada, o goteros "
            "antidrenantes) y la conducción no se vacía por ellas. Sin marcar: siguen "
            "descargando mientras tengan presión y, en una conducción que sube, el extremo "
            "alto queda en vacío aunque la bomba se frene despacio."))
        f.addRow(self.chk_subunidades_cierran)
        self.spn_p_cierre_subunidad = _spin(0.0, 20.0, 3.0, 0.5, 1, "m")
        self.spn_p_cierre_subunidad.setToolTip(
            tr("Presión a la que la subunidad deja de descargar: la de cierre de la válvula o la "
            "de los goteros antidrenantes (unos 2 a 4 m; vea la ficha)."))
        f.addRow(tr("Presión de cierre:"), self.spn_p_cierre_subunidad)
        self.spn_inercia_grupo = _spin(0.0, 5000.0, 0.0, 0.1, 2, "kg·m²")
        self.spn_inercia_grupo.setSpecialValueText(tr("Estimar"))
        self.spn_inercia_grupo.setToolTip(
            tr("Momento de inercia del grupo de bombeo (rodete, eje y rotor del motor), de la "
            "ficha del fabricante. Con él y la curva de la bomba, la simulación frena el "
            "grupo de verdad al cortarse la luz. En «Estimar» (0) se calcula con las "
            "fórmulas de Thorley a partir de la potencia y las rpm. Un volante de inercia "
            "se suma a este valor."))
        f.addRow(tr("Inercia del grupo de bombeo:"), self.spn_inercia_grupo)
        self.txt_alivios = QLineEdit()
        self.txt_alivios.setPlaceholderText(tr("ninguna (por ejemplo: M=45; N2=38)"))
        self.txt_alivios.setToolTip(
            tr("Válvulas de alivio de la conducción: el nudo donde va cada una y su tarado "
            "en m c.a., así: «M=45; N2=38». Con la red parada y la bomba en cierre, la "
            "presión de ese nudo no pasa del tarado, y eso entra en «Verificar red», "
            "«Presión nominal y ariete», «Subir de clase» y el perfil. «Válvula de "
            "alivio…», en Verificaciones, propone dónde ponerlas y a cuánto."))
        f.addRow(tr("Válvulas de alivio:"), self.txt_alivios)

        self.g_ariete = g_ar

    def _crear_g_catalogos(self) -> None:
        g_cat = QGroupBox(tr("Catálogos"))
        rejilla = QGridLayout(g_cat)
        b1 = QPushButton(tr("Cargar tuberías…"))
        b1.clicked.connect(self._cargar_catalogo_tuberias)
        b2 = QPushButton(tr("Cargar emisores…"))
        b2.clicked.connect(self._cargar_catalogo_emisores)
        b3 = QPushButton(tr("Exportar…"))
        b3.clicked.connect(self._exportar_catalogos)
        b4 = QPushButton(tr("Emisores…"))
        b4.setToolTip(
            tr("Añadir, modificar o quitar emisores: datos, ecuación q = k·H^x "
            "escrita como en la ficha y curva presión-caudal del fabricante.")
        )
        b4.clicked.connect(lambda: self.pedirAccion.emit("catalogo_emisores"))
        b5 = QPushButton(tr("Costos de tubería…"))
        b5.setToolTip(
            tr("Precio por metro instalado de cada diámetro: lo usan el metrado y el "
            "análisis de costos y energía.")
        )
        b5.clicked.connect(lambda: self.editar_costos_tuberia())
        b6 = QPushButton(tr("Configurar emisores…"))
        b6.setToolTip(
            tr("Cambiar el emisor de lo ya dibujado según el tipo de riego (goteo, "
            "microaspersión, aspersión): en una o varias subunidades, en los "
            "seleccionados o en todo el proyecto.")
        )
        b6.clicked.connect(lambda: self.pedirAccion.emit("emisores"))
        self.btn_configurar_emisores = b6
        for i, b in enumerate((b1, b2, b3, b4, b5, b6)):
            rejilla.addWidget(b, i // 3, i % 3)
        self.g_catalogos = g_cat

    def _crear_grupos_dibujo(self) -> None:
        """Un grupo por herramienta: el panel Diseño enseña los de la activa."""
        self.g_digitalizacion = self._grupo_digitalizacion()
        self.g_replanteo = self._grupo_replanteo()
        self._crear_g_sector()
        self.g_referencia = self._grupo_referencia()
        self.g_dibujo_sector = self._grupo_dibujo_sector()
        self._crear_g_lateral()
        self._crear_g_tub_lateral()
        self._crear_g_portalateral()
        self._crear_g_tub_porta()
        self._crear_g_tuberia()
        self.g_bomba = self._grupo_bomba()

    def _crear_g_sector(self) -> None:
        g_sec = QGroupBox(tr("Subunidad de riego"))
        f = QFormLayout(g_sec)
        self.cmb_sector = QComboBox()
        self.cmb_sector.setToolTip(
            tr("La subunidad es el lindero de la parcela. Con una subunidad activa, los "
            "laterales se recortan en su borde y —si el portalateral se traza por "
            "el lindero— solo salen hacia adentro.")
        )
        self._recargar_sectores([])
        f.addRow(tr("Subunidad:"), self.cmb_sector)

        self.spn_retiro = _spin(0.0, 50.0, 0.0, 0.5, 2, "m")
        self.spn_retiro.setToolTip(
            tr("Distancia que se deja sin regar contra el lindero: calle, cerco, "
            "dren. Se descuenta del largo de cada lateral.")
        )
        f.addRow(tr("Retiro del borde:"), self.spn_retiro)

        self.txt_nombre_sector = QLineEdit()
        self.txt_nombre_sector.setPlaceholderText(tr("nombre de la subunidad que va a dibujar"))
        f.addRow(tr("Nombre:"), self.txt_nombre_sector)

        h = QHBoxLayout()
        h.addStretch(1)
        b_sec_rec = QPushButton("↻")
        b_sec_rec.setToolTip(tr("Actualizar la lista de subunidades"))
        b_sec_rec.setMaximumWidth(32)
        b_sec_rec.clicked.connect(self.recargarSectores.emit)
        h.addWidget(b_sec_rec)
        f.addRow(h)
        self.g_sector = g_sec

    def _boton_agronomia(self) -> QPushButton:
        """«Traer del diseño agronómico»: va en el lateral y en el portalateral."""
        b = QPushButton(tr("Traer del diseño agronómico"))
        b.setToolTip(
            tr("Pone aquí el marco entre líneas, los laterales por línea, el emisor y su "
               "separación del diseño agronómico del proyecto. No hace falta que el "
               "cálculo del agua esté completo."))
        b.clicked.connect(self.traerAgronomia.emit)
        return b

    def _crear_g_lateral(self) -> None:
        g_lat = QGroupBox(tr("Lateral de riego"))
        f = QFormLayout(g_lat)
        f.addRow(self._boton_agronomia())
        self.cmb_emisor = QComboBox()
        self._recargar_emisores()
        h = QHBoxLayout()
        h.addWidget(self.cmb_emisor, 1)
        b_editar = QToolButton()
        b_editar.setText(tr("Editar…"))
        b_editar.setToolTip(
            tr("Modificar este emisor o añadir otro al catálogo: caudal, presiones "
            "y la ecuación q = k·H^x tal como viene en la ficha.")
        )
        b_editar.clicked.connect(lambda: self.pedirAccion.emit("catalogo_emisores"))
        h.addWidget(b_editar)
        b_curva = QToolButton()
        b_curva.setText("q-H…")
        b_curva.setToolTip(
            tr("Curva presión-caudal del fabricante para este emisor. Con ella el "
            "cálculo usa los caudales medidos en lugar de q = k·H^x.")
        )
        b_curva.clicked.connect(lambda: self.pedirAccion.emit("curva_emisor"))
        h.addWidget(b_curva)
        b_aplicar = QToolButton()
        b_aplicar.setText(tr("Aplicar a…"))
        b_aplicar.setToolTip(
            tr("Configurar los emisores de lo ya dibujado (goteo, microaspersión o "
            "aspersión): en una o varias subunidades, en los seleccionados o en todo "
            "el proyecto.")
        )
        b_aplicar.clicked.connect(lambda: self.pedirAccion.emit("emisores"))
        h.addWidget(b_aplicar)
        f.addRow(tr("Emisor:"), h)

        self.spn_sep_emisor = _spin(0.1, 50.0, 5.0, 0.5, 2, "m")
        f.addRow(tr("Separación entre emisores:"), self.spn_sep_emisor)

        self.chk_primero_mitad = QCheckBox(tr("Primer emisor a media separación"))
        self.chk_primero_mitad.setChecked(True)
        f.addRow(self.chk_primero_mitad)

        self.spn_agrupar = QSpinBox()
        self.spn_agrupar.setRange(1, 100)
        self.spn_agrupar.setValue(1)
        self.spn_agrupar.setToolTip(
            tr("Agrupa N emisores en un solo nodo para aligerar el modelo. "
            "1 = cada emisor es un nodo.")
        )
        f.addRow(tr("Agrupar emisores cada:"), self.spn_agrupar)

        self.cmb_modelo_lateral = QComboBox()
        self.cmb_modelo_lateral.addItem("Un nodo por emisor (o por grupo)", "detalle")
        self.cmb_modelo_lateral.addItem("Lateral equivalente (un tramo por lateral)", "equivalente")
        self.cmb_modelo_lateral.setToolTip(
            tr("Lateral equivalente: cada lateral es un solo tramo con un nodo al final "
            "que lleva todos sus emisores, y la pérdida se calcula con el factor de "
            "Christiansen. Una finca de 100 000 goteros pasa a tener un nodo por "
            "lateral, y dibujar, guardar y calcular se vuelven mucho más rápidos.\n\n"
            "Lo que se pierde es el detalle: la presión que se ve es la del final "
            "del lateral, la del último emisor, que en terreno llano o en subida es "
            "la mínima. En un lateral que baja mucho, la mínima puede estar a mitad "
            "de camino: use el detalle por emisor en esas subunidades.")
        )
        self.cmb_modelo_lateral.currentIndexChanged.connect(self._al_cambiar_modelo_lateral)
        f.addRow(tr("Modelo del lateral:"), self.cmb_modelo_lateral)

        self.g_lateral = g_lat

    def _crear_g_tub_lateral(self) -> None:
        g_tub_lat = QGroupBox(tr("Tubería del lateral"))
        f = QFormLayout(g_tub_lat)
        self.cmb_mat_lateral = QComboBox()
        self._recargar_materiales(self.cmb_mat_lateral, "PE riego")
        f.addRow(tr("Material:"), self.cmb_mat_lateral)

        self.cmb_pn_lateral = QComboBox()
        self.cmb_pn_lateral.setToolTip(
            tr("La clase de la tubería. El desplegable de diámetros y el "
            "dimensionamiento automático se quedan dentro de ella, para no "
            "proponer una tubería de una clase que no se ha comprado.")
        )
        self._recargar_presiones(self.cmb_pn_lateral, self.cmb_mat_lateral.currentText())
        f.addRow(tr("Presión nominal:"), self.cmb_pn_lateral)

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
        f.addRow(tr("Diámetro:"), self.cmb_diam_lateral)

        self.g_tub_lateral = g_tub_lat

    def _crear_g_portalateral(self) -> None:
        g_por = QGroupBox(tr("Portalateral"))
        f = QFormLayout(g_por)
        f.addRow(self._boton_agronomia())
        self.spn_sep_lateral = _spin(0.5, 100.0, 9.0, 0.5, 2, "m")
        self.spn_sep_lateral.setToolTip(
            tr("Distancia entre líneas de cultivo. Con un lateral por línea, es la "
            "distancia entre laterales.")
        )
        f.addRow(tr("Separación entre líneas:"), self.spn_sep_lateral)

        self.spn_lat_por_linea = QSpinBox()
        self.spn_lat_por_linea.setRange(1, 8)
        self.spn_lat_por_linea.setValue(1)
        self.spn_lat_por_linea.setToolTip(
            tr("Laterales por línea de cultivo: 2 en doble línea de goteo, 3 o 4 en "
            "palma o frutales con varias mangueras por hilera. Cada uno sale del "
            "portalateral por su propia salida.")
        )
        f.addRow(tr("Laterales por línea:"), self.spn_lat_por_linea)

        self.spn_entre_laterales = _spin(0.1, 50.0, 1.0, 0.1, 2, "m")
        self.spn_entre_laterales.setToolTip(
            tr("Distancia entre los laterales de una misma línea, centrados en ella: "
            "con dos a 2 m, uno va 1 m a cada lado de la línea de plantas.")
        )
        f.addRow(tr("Separación entre laterales de una línea:"), self.spn_entre_laterales)
        self.spn_lat_por_linea.valueChanged.connect(
            lambda n: self.spn_entre_laterales.setEnabled(n > 1))
        self.spn_entre_laterales.setEnabled(False)

        self.cmb_lados = QComboBox()
        self.cmb_lados.addItem("Automático (hacia dentro de la subunidad)", "auto")
        self.cmb_lados.addItem("A ambos lados", "ambos")
        self.cmb_lados.addItem("Solo a la izquierda", "izq")
        self.cmb_lados.addItem("Solo a la derecha", "der")
        self.cmb_lados.setToolTip(
            tr("«Automático» decide el lado por la subunidad: si el portalateral va por "
            "el lindero, los laterales salen solo hacia adentro; si va por el medio "
            "de la parcela, salen a los dos lados. Sin subunidad equivale a «ambos».\n\n"
            "Izquierda y derecha se miden en el sentido en que usted dibuja el "
            "portalateral.")
        )
        f.addRow(tr("Laterales:"), self.cmb_lados)

        self.cmb_hidrante = QComboBox()
        self.cmb_hidrante.addItem("Al inicio del trazo", "inicio")
        self.cmb_hidrante.addItem("Al centro (dos ramas)", "centro")
        self.cmb_hidrante.addItem("Al final del trazo", "final")
        self.cmb_hidrante.setToolTip(
            tr("Dónde va el hidrante (la entrada de agua de la subunidad). Al centro, el "
            "portalateral sale en dos ramas desde el mismo hidrante, cada una con la "
            "mitad del caudal, y queda más fino. Si en ese punto ya hay un nodo o una "
            "tubería de la red, el portalateral cuelga de ella. Mientras dibuja, la "
            "tecla H lo cambia.")
        )
        f.addRow(tr("Hidrante:"), self.cmb_hidrante)

        self.cmb_entrada_porta = QComboBox()
        self.cmb_entrada_porta.addItem(tr("Reductora de presión (PRV)"), "prv")
        self.cmb_entrada_porta.addItem(tr("Solo hidrante"), "")
        self.cmb_entrada_porta.setToolTip(
            tr("Lo que se dibuja a la entrada del portalateral. Con la reductora, el plugin "
               "calcula la subunidad sola y le pone la consigna que necesita su entrada "
               "(la misma regla que «Reguladoras»). Con el hidrante al centro va una sola "
               "válvula, antes de que el agua se reparta en las dos ramas. «Solo hidrante» "
               "deja la entrada libre, como hasta la 0.140."))
        f.addRow(tr("En la entrada:"), self.cmb_entrada_porta)
        self.cmb_valvula_su = QComboBox()
        self.cmb_valvula_su.addItem("Hidráulica", "hidráulica")
        self.cmb_valvula_su.addItem("Manual (de bola o compuerta)", "manual")
        self.cmb_valvula_su.addItem("No contarla", "")
        self.cmb_valvula_su.setToolTip(
            tr("La válvula que abre y cierra cada subunidad en su turno. Entra en el metrado "
            "y la memoria, una por subunidad y del diámetro de su portalateral; donde ya "
            "dibujó una válvula a la entrada no se cuenta otra."))
        f.addRow(tr("Válvula de la subunidad:"), self.cmb_valvula_su)

        self.spn_largo_lateral = _spin(1.0, 2000.0, 100.0, 5.0, 1, "m")
        self.spn_largo_lateral.setToolTip(
            tr("Con una subunidad activa esto es el largo máximo: cada lateral se corta "
            "antes si el lindero llega primero.")
        )
        f.addRow(tr("Largo máximo de cada lateral:"), self.spn_largo_lateral)

        self.chk_generar_laterales = QCheckBox(tr("Generar también los laterales"))
        self.chk_generar_laterales.setChecked(True)
        f.addRow(self.chk_generar_laterales)

        self.g_portalateral = g_por

    def _crear_g_tub_porta(self) -> None:
        g_tub_por = QGroupBox(tr("Tubería del portalateral"))
        f = QFormLayout(g_tub_por)
        self.cmb_mat_porta = QComboBox()
        self._recargar_materiales(self.cmb_mat_porta, "PVC")
        f.addRow(tr("Material:"), self.cmb_mat_porta)

        self.cmb_pn_porta = QComboBox()
        self._recargar_presiones(self.cmb_pn_porta, self.cmb_mat_porta.currentText())
        self.cmb_mat_porta.currentTextChanged.connect(
            lambda m: self._recargar_presiones(self.cmb_pn_porta, m)
        )
        f.addRow(tr("Presión nominal:"), self.cmb_pn_porta)

        self.chk_telescopico = QCheckBox(tr("Telescópico (varios diámetros)"))
        self.chk_telescopico.setChecked(True)
        f.addRow(self.chk_telescopico)

        self.spn_max_diam = QSpinBox()
        self.spn_max_diam.setRange(1, 6)
        self.spn_max_diam.setValue(3)
        f.addRow(tr("Máximo de diámetros distintos:"), self.spn_max_diam)

        self.spn_dh_adm = _spin(0.0, 100.0, 0.0, 0.5, 2, "m")
        self.spn_dh_adm.setSpecialValueText(tr("automático (parte del portalateral)"))
        self.spn_dh_adm.setToolTip(
            tr("Carga que se admite perder en el portalateral. Automático: lo que "
            "la variación admisible de la subunidad no da al lateral (el 45 % "
            "con el reparto por defecto, en Parámetros del proyecto → Criterios de diseño).")
        )
        f.addRow(tr("Carga admisible:"), self.spn_dh_adm)

        self.g_tub_porta = g_tub_por

    def _crear_g_tuberia(self) -> None:
        g_tub = QGroupBox(tr("Tubería de conducción"))
        f = QFormLayout(g_tub)
        self.cmb_tipo_tuberia = QComboBox()
        self.cmb_tipo_tuberia.addItem("Matriz", TipoTramo.MATRIZ)
        self.cmb_tipo_tuberia.addItem("Secundaria", TipoTramo.SECUNDARIA)
        self.cmb_tipo_tuberia.addItem("Impulsión", TipoTramo.IMPULSION)
        self.cmb_tipo_tuberia.addItem("Portalateral", TipoTramo.PORTALATERAL)
        f.addRow(tr("Tipo:"), self.cmb_tipo_tuberia)

        self.cmb_mat_tuberia = QComboBox()
        self._recargar_materiales(self.cmb_mat_tuberia, "PVC")
        f.addRow(tr("Material:"), self.cmb_mat_tuberia)

        self.cmb_pn_tuberia = QComboBox()
        self._recargar_presiones(self.cmb_pn_tuberia, self.cmb_mat_tuberia.currentText())
        f.addRow(tr("Presión nominal:"), self.cmb_pn_tuberia)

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
        f.addRow(tr("Diámetro:"), self.cmb_diam_tuberia)

        self.g_tuberia = g_tub


    # ------------------------------------------------------------------
    # panel Diseño: cambia con la herramienta activa
    # ------------------------------------------------------------------

    #: Grupos que enseña cada herramienta, de arriba abajo. Una herramienta que
    #: no está aquí enseña solo su ayuda: sus opciones se piden en su ventana
    #: (tanque, válvula, sectorizar) o no tiene (borrar, partir, perfil).
    PAGINAS = {
        "sector": ("g_digitalizacion", "g_sector", "g_referencia", "g_dibujo_sector"),
        "sector_siembra": ("g_sector", "g_referencia", "g_dibujo_sector"),
        "lateral": ("g_digitalizacion", "g_sector", "g_lateral", "g_tub_lateral",
                    "g_referencia"),
        "portalateral": ("g_digitalizacion", "g_sector", "g_portalateral", "g_tub_porta",
                         "g_lateral", "g_tub_lateral", "g_referencia"),
        "tuberia": ("g_digitalizacion", "g_replanteo", "g_tuberia", "g_referencia"),
        "bomba": ("g_digitalizacion", "g_bomba"),
        "emisor": ("g_digitalizacion", "g_lateral"),
        "lote": ("g_digitalizacion", "g_referencia", "g_dibujo_sector"),
        "fuente": ("g_digitalizacion",),
        "tanque": ("g_digitalizacion",),
        "valvula": ("g_digitalizacion",),
    }
    #: sin herramienta: el MDE y los accesos (el estado y el siguiente paso
    #: van en la cabecera del panel desde la 0.85)
    PAGINA_ESTADO = ("g_dem", "g_accesos")
    #: grupos que en esa página empiezan plegados: se usan menos y alargan la
    #: página (con el portalateral, el lateral ya suele estar decidido)
    PLEGADOS = {"portalateral": ("g_lateral", "g_tub_lateral")}

    def _tab_diseno(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        cabecera = QHBoxLayout()
        self.lbl_herramienta = QLabel()
        self.lbl_herramienta.setStyleSheet("font-weight:600; font-size:13px")
        cabecera.addWidget(self.lbl_herramienta, 1)
        self.btn_terminar = QPushButton(tr("Terminar"))
        self.btn_terminar.setToolTip(tr("Suelta la herramienta del mapa y vuelve al estado del proyecto."))
        self.btn_terminar.clicked.connect(self.terminarHerramienta.emit)
        cabecera.addWidget(self.btn_terminar)
        v.addLayout(cabecera)

        self.lbl_ayuda_herramienta = QLabel()
        self.lbl_ayuda_herramienta.setWordWrap(True)
        self.lbl_ayuda_herramienta.setStyleSheet(estilo.css("secundario"))
        v.addWidget(self.lbl_ayuda_herramienta)

        self._caja_diseno = QVBoxLayout()
        self._caja_diseno.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self._caja_diseno)
        v.addStretch()

        self._grupos_en_pagina = []
        self.herramienta_mostrada = None
        # todos los grupos empiezan fuera: `mostrar_herramienta` pone los suyos.
        # Cuelgan de la pestaña aunque no estén en la página, para que no sean
        # ventanas sueltas y se destruyan con el panel
        for nombre in self._nombres_de_grupos():
            grupo = getattr(self, nombre)
            grupo.setParent(w)
            grupo.hide()
        self.mostrar_herramienta(None)
        return w

    def _nombres_de_grupos(self):
        vistos = []
        for grupos in list(self.PAGINAS.values()) + [self.PAGINA_ESTADO]:
            for g in grupos:
                if g not in vistos:
                    vistos.append(g)
        return vistos

    def _crear_grupos_estado(self) -> None:
        """Lo que se ve sin herramienta: cómo va el proyecto y qué sigue."""
        g = QGroupBox(tr("Estado del proyecto"))
        vg = QVBoxLayout(g)
        self.lbl_estado = QLabel()
        self.lbl_estado.setWordWrap(True)
        self.lbl_estado.setTextFormat(qt("RichText"))
        self.lbl_estado.setOpenExternalLinks(False)
        self.lbl_estado.setToolTip(tr("Un clic en el nombre de un paso lo abre."))
        self.lbl_estado.linkActivated.connect(lambda clave: self.pedirAccion.emit(str(clave)))
        vg.addWidget(self.lbl_estado)
        self.g_estado = g

        g = QGroupBox(tr("Siguiente paso"))
        vg = QVBoxLayout(g)
        self.lbl_siguiente = QLabel()
        self.lbl_siguiente.setWordWrap(True)
        vg.addWidget(self.lbl_siguiente)
        self.btn_siguiente = QPushButton()
        self.btn_siguiente.clicked.connect(self._pedir_siguiente)
        vg.addWidget(self.btn_siguiente)
        # otras formas de dar el mismo paso (dividir el fundo o copiar las
        # subunidades de otra capa): un botón por cada una, debajo del principal
        self.btn_alternativa = QPushButton()
        self.btn_alternativa.clicked.connect(self._pedir_alternativa)
        self.btn_alternativa.hide()
        vg.addWidget(self.btn_alternativa)
        self._clave_alternativa = None
        self.g_siguiente = g

        # sin herramienta, en Trazado: los parámetros del proyecto
        g = QGroupBox(tr("Proyecto"))
        vg = QVBoxLayout(g)
        b_param = QPushButton(tr("Parámetros del proyecto…"))
        b_param.setToolTip(
            tr("Autoensamblado, criterios de cálculo, catálogos, datos de bombeo "
            "y cabezal. Se guardan en el proyecto.")
        )
        b_param.clicked.connect(self.abrir_parametros)
        vg.addWidget(b_param)
        nota = QLabel(tr("Elija una herramienta de Trazado en la barra para ver aquí sus opciones."))
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        vg.addWidget(nota)
        self.g_accesos = g
        self._clave_siguiente = None
        self.mostrar_estado([], None)

    # ------------------------------------------------------------------
    # cabecera y pestañas de etapa (0.85)
    # ------------------------------------------------------------------

    def _tab_estado(self) -> QWidget:
        """Primera pestaña: cómo va cada etapa y, debajo, el siguiente paso."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(self.g_estado)
        v.addWidget(self.g_siguiente)
        v.addStretch()
        return w

    def mostrar_ayuda(self) -> None:
        """Abre (sin bloquear) la ayuda de la pestaña abierta."""
        from qgis.PyQt.QtWidgets import QDialog

        v = self._ventana_ayuda
        if v is None or not vivo(v):
            v = QDialog(self)
            v.setModal(False)
            v.resize(420, 420)
            caja = QVBoxLayout(v)
            v.texto = QTextBrowser()
            v.texto.setOpenExternalLinks(True)
            v.texto.setAccessibleName("Texto de la ayuda")
            caja.addWidget(v.texto)
            cerrar = QPushButton(tr("Cerrar"))
            cerrar.clicked.connect(v.close)
            caja.addWidget(cerrar)
            self._ventana_ayuda = v
        self._poner_ayuda()
        v.show()
        v.raise_()

    def _poner_ayuda(self) -> None:
        from . import ayuda
        from .barra import ATAJOS, POR_CLAVE

        v = self._ventana_ayuda
        if v is None or not vivo(v):
            return
        etapa = ETAPAS_PANEL[self.tabs.currentIndex()][0]
        titulos = {c: a.titulo.rstrip("…") for c, a in POR_CLAVE.items()}
        v.setWindowTitle(tr("Ayuda · {ayuda_ayuda_etapa}").format(ayuda_ayuda_etapa=ayuda.AYUDA[etapa][0]))
        v.texto.setHtml(estilo.html_para_tema(ayuda.html(etapa, titulos, ATAJOS)))

    def _ayuda_al_dia(self, *_a) -> None:
        """Con la ayuda abierta, al cambiar de pestaña cambia su texto."""
        v = self._ventana_ayuda
        if v is not None and vivo(v) and v.isVisible():
            self._poner_ayuda()

    def _programar_tabulacion(self, *_a) -> None:
        """Rehace el orden de Tab de la pestaña abierta cuando ya está colocada."""
        from qgis.PyQt.QtCore import QTimer

        QTimer.singleShot(0, self.ordenar_tabulacion)

    def ordenar_tabulacion(self) -> None:
        """Tab recorre la pestaña abierta de arriba abajo, y luego Mensajes."""
        from .accesible import ordenar_tabulacion

        if not vivo(getattr(self, "tabs", None)):
            return
        pagina = self.tabs.currentWidget()
        if pagina is None:
            return
        orden = ordenar_tabulacion(pagina)
        if orden:
            QWidget.setTabOrder(self.btn_ayuda, orden[0])
            QWidget.setTabOrder(orden[-1], self.btn_log)

    def _nombrar_pestanas(self, actual: int) -> None:
        """Solo la pestaña abierta lleva su nombre; las demás, su icono."""
        if not vivo(self.tabs):
            return
        barra = self.tabs.tabBar()
        for i, (etapa, titulo, _i) in enumerate(ETAPAS_PANEL):
            if i < self.tabs.count():
                self.tabs.setTabText(i, tr(titulo) if i == actual else "")
                # sin texto, el lector de pantalla necesita el nombre aparte
                try:
                    barra.setAccessibleTabName(i, tr(TITULOS_PANEL[etapa]))
                except AttributeError:
                    pass

    def _tab_contenedor(self, etapa: str) -> QWidget:
        """Trazado y Elementos: la página de la herramienta activa va en la suya."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        if etapa == "trazado":
            self._caja_trazado = v
            return w
        self._caja_elementos = v
        g = QWidget()
        vg = QVBoxLayout(g)
        nota = QLabel(
            tr("Elija en la barra un elemento (bomba, reservorio, tanque, válvula, emisor "
            "suelto) para ver aquí sus opciones. Los diámetros y la bomba se eligen "
            "desde el menú Elementos y diámetros."))
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        vg.addWidget(nota)
        rejilla = QGridLayout()
        accesos = (
            ("Dibujar bomba", "bomba"), ("Colocar reservorio", "fuente"),
            ("Colocar tanque", "tanque"), ("Dibujar válvula", "valvula"),
            ("Predimensionar", "dimensionar"), ("Elegir e insertar bomba…", "insertar_bomba"),
        )
        for i, (texto, clave) in enumerate(accesos):
            b = QPushButton(texto)
            b.clicked.connect(lambda _c=False, k=clave: self.pedirAccion.emit(k))
            rejilla.addWidget(b, i // 2, i % 2)
        vg.addLayout(rejilla)
        # el catálogo de bombas, a la vista y editable (0.88)
        from .catalogo_bombas import PaginaCatalogoBombas

        g_cat = QGroupBox(tr("Catálogo de bombas"))
        vc = QVBoxLayout(g_cat)
        self.catalogo_bombas_pagina = PaginaCatalogoBombas(g_cat)
        vc.addWidget(self.catalogo_bombas_pagina)
        vg.addWidget(g_cat)
        vg.addStretch()
        # dentro de un área desplazable: con el catálogo, la página es alta
        self.g_elementos_sin = _desplazable(g)
        v.addWidget(self.g_elementos_sin)
        return w

    def _tab_agronomia(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.lbl_agronomia = QLabel()
        self.lbl_agronomia.setWordWrap(True)
        v.addWidget(self.lbl_agronomia)
        self.tabla_agronomia = QTextBrowser()
        self.tabla_agronomia.setMinimumHeight(120)
        v.addWidget(self.tabla_agronomia, 1)
        b = QPushButton(tr("Diseño agronómico…"))
        b.setToolTip(tr("De la ETo y el Kc al caudal del emisor, el tiempo de riego y los turnos."))
        b.clicked.connect(lambda: self.pedirAccion.emit("agronomia"))
        v.addWidget(b)
        self.mostrar_agronomia(None)
        return w

    def mostrar_agronomia(self, res, secciones=None) -> None:
        """El resultado del diseño agronómico en bloques, o cómo empezarlo."""
        if not vivo(getattr(self, "tabla_agronomia", None)):
            return
        if res is not None and getattr(res, "ok", False) and not secciones:
            try:
                from ..core import agronomia as ag

                secciones = ag.resumen(res)
                if not secciones and hasattr(res, "filas"):
                    # un resultado sin sus datos: la lista de siempre
                    secciones = [ag.SeccionResumen("Resultados", list(res.filas()))]
            except Exception:  # noqa: BLE001
                secciones = []
        if not secciones:
            self.lbl_agronomia.setText(
                tr("Sin diseño agronómico todavía. Con la ETo, el cultivo, el suelo y el "
                "emisor, da el caudal por planta, el tiempo de riego y cuántos turnos caben."))
            self.tabla_agronomia.clear()
            self.tabla_agronomia.hide()
            return
        from html import escape

        self.lbl_agronomia.setText(tr("<b>Diseño agronómico</b> (el aceptado en el proyecto)"))
        partes = []
        for sec in secciones:
            partes.append(f"<tr><td colspan='3' style='padding-top:8px'><b>"
                          f"{escape(sec.titulo)}</b></td></tr>")
            partes.extend(
                f"<tr><td>&nbsp;&nbsp;{escape(str(c))}</td><td align='right'><b>"
                f"{escape(str(val))}</b></td><td>{escape(str(u))}</td></tr>"
                for c, val, u in sec.filas)
        self.tabla_agronomia.setHtml(estilo.html_para_tema(
            f"<table cellspacing='0' cellpadding='3'>{''.join(partes)}</table>"))
        self.tabla_agronomia.show()

    def _poner_pagina_herramienta(self, etapa: str) -> None:
        """Lleva la página de la herramienta a la pestaña Trazado o Elementos."""
        pagina = self.pagina_herramienta
        if not vivo(pagina):
            return
        en_elementos = etapa == "elementos"
        destino = self._caja_elementos if en_elementos else self._caja_trazado
        if pagina.parentWidget() is not destino.parentWidget():
            destino.insertWidget(0, pagina)
        self.g_elementos_sin.setVisible(not en_elementos)

    def ir_a_pagina(self, destino: str) -> None:
        """Trae al frente la pestaña (y la subpestaña) de `destino` y muestra el panel."""
        from .dock_resultados import PAGINAS_CALCULO, PAGINAS_SALIDAS, PAGINAS_VERIFICACION

        r = self.dock_resultados
        if destino == "presentacion":
            self.tabs.setCurrentIndex(INDICE_ETAPA["salidas"])
            self.tabs_salidas.setCurrentWidget(self.presentacion)
        elif destino in PAGINAS_CALCULO:
            self.tabs.setCurrentIndex(INDICE_ETAPA["calculo"])
            r.tabs_calculo.setCurrentWidget(r.paginas[destino])
        elif destino in PAGINAS_VERIFICACION:
            self.tabs.setCurrentIndex(INDICE_ETAPA["verificacion"])
            r.tabs_verificacion.setCurrentWidget(r.paginas[destino])
        elif destino in PAGINAS_SALIDAS:
            self.tabs.setCurrentIndex(INDICE_ETAPA["salidas"])
            self.tabs_salidas.setCurrentWidget(r.paginas[destino])
        elif destino in INDICE_ETAPA:
            self.tabs.setCurrentIndex(INDICE_ETAPA[destino])
        else:
            return
        if self.isHidden():
            self.show()
        self.raise_()

    def pagina_actual(self) -> str:
        """La página que se ve: «resumen», «bomba», «presentacion», «trazado»…"""
        etapa = ETAPAS_PANEL[self.tabs.currentIndex()][0]
        r = self.dock_resultados
        grupo = {"calculo": r.tabs_calculo, "verificacion": r.tabs_verificacion,
                 "salidas": self.tabs_salidas}.get(etapa)
        if grupo is None:
            return etapa
        actual = grupo.currentWidget()
        if actual is self.presentacion:
            return "presentacion"
        for nombre, w in r.paginas.items():
            if w is actual:
                return nombre
        return etapa

    def _pedir_siguiente(self):
        if self._clave_siguiente:
            self.pedirAccion.emit(self._clave_siguiente)

    def _pedir_alternativa(self):
        if self._clave_alternativa:
            self.pedirAccion.emit(self._clave_alternativa)

    def abrir_parametros(self):
        """Abre «Parámetros del proyecto». Cancelar deja todo como estaba."""
        self.dialogo_parametros.abrir()

    def mostrar_herramienta(self, clave) -> None:
        """Pone en el panel Diseño lo que usa la herramienta `clave` (None: estado)."""
        from .barra import POR_CLAVE

        if not vivo(self.lbl_herramienta):
            return
        spec = POR_CLAVE.get(clave) if clave else None
        if spec is None:
            clave = None
            grupos = self.PAGINA_ESTADO
            self.lbl_herramienta.setText(tr("Sin herramienta activa"))
            self.lbl_ayuda_herramienta.setText("")
            self.btn_terminar.hide()
        else:
            grupos = self.PAGINAS.get(clave, ())
            self.lbl_herramienta.setText(spec.titulo.rstrip("…"))
            ayuda = spec.ayuda
            if not grupos:
                ayuda += "\n\nEsta herramienta no tiene opciones en el panel."
            self.lbl_ayuda_herramienta.setText(ayuda)
            self.btn_terminar.show()
        for w in self._grupos_en_pagina:
            self._caja_diseno.removeWidget(w)
            w.hide()
        self._grupos_en_pagina = []
        plegables = self.PLEGADOS.get(clave, ()) if clave else ()
        for nombre in grupos:
            w = getattr(self, nombre, None)
            if w is None or not vivo(w):
                continue
            if nombre in plegables:
                boton = self._boton_pliegue(nombre, w)
                self._caja_diseno.addWidget(boton)
                boton.show()
                self._grupos_en_pagina.append(boton)
                self._caja_diseno.addWidget(w)
                w.setVisible(boton.isChecked())
                self._grupos_en_pagina.append(w)
                continue
            self._caja_diseno.addWidget(w)
            w.show()
            self._grupos_en_pagina.append(w)
        self._ajustar_dibujo_a(clave)
        if "g_referencia" in grupos:
            self.recargar_capas_referencia()
        self.herramienta_mostrada = clave
        self._programar_tabulacion()
        from .barra import ETAPA_DE

        etapa = ETAPA_DE.get(clave) if clave else None
        if vivo(getattr(self, "pagina_herramienta", None)) and hasattr(self, "_caja_elementos"):
            self._poner_pagina_herramienta("elementos" if etapa == "elementos" else "trazado")
            if etapa in ("trazado", "elementos") and vivo(self.tabs):
                self.tabs.setCurrentIndex(INDICE_ETAPA[etapa])

    def _boton_pliegue(self, nombre: str, grupo) -> QToolButton:
        """El botón que despliega un grupo plegado; recuerda si se abrió."""
        botones = self.__dict__.setdefault("_pliegues", {})
        boton = botones.get(nombre)
        if boton is None or not vivo(boton):
            boton = QToolButton(grupo.parentWidget())
            boton.setCheckable(True)
            boton.setAutoRaise(True)
            boton.setToolButtonStyle(qt("ToolButtonTextBesideIcon"))
            titulo = grupo.title()

            def poner(abierto, b=boton, g=grupo, t=titulo):
                b.setText(("▾ " if abierto else "▸ ") + t)
                g.setVisible(abierto)

            boton.toggled.connect(poner)
            poner(False)
            botones[nombre] = boton
        return boton

    def mostrar_estado(self, filas, siguiente) -> None:
        """La lista del estado del proyecto y el botón del paso que sigue.

        `filas`: [(nivel, título, detalle, acción, opciones)], nivel "ok" | "aviso" |
        "pendiente"; acción y opciones son optativas. `opciones` son pares
        (texto, clave) que van como enlaces debajo del título: las formas de dar
        ese paso (dividir el fundo, dibujar, copiar de otra capa).
        `siguiente`: (clave de la acción, texto del botón, explicación) o None, con
        un cuarto elemento optativo (clave, texto) para un segundo botón.
        """
        if not vivo(self.lbl_estado):
            return
        marcas = {
            "ok": f'<span style="color:{estilo.color("ok")}">&#10004;</span>',
            "aviso": f'<span style="color:{estilo.color("aviso")}">&#9888;</span>',
            "pendiente": f'<span style="color:{estilo.color("tenue")}">&#9675;</span>',
        }
        from html import escape

        partes = []
        for fila in filas:
            nivel, titulo, detalle = fila[0], fila[1], fila[2]
            accion = fila[3] if len(fila) > 3 else None
            titulo, detalle = escape(tr(str(titulo))), escape(tr(str(detalle or "")))
            gris = f' style="color:{estilo.color("secundario")}"' if nivel == "pendiente" else ""
            if accion:
                # cada paso se abre con un clic en su nombre
                # lo hecho en el color del texto, lo pendiente en el de enlace:
                # todo se abre con un clic, pero lo que llama es lo que falta
                tono = estilo.color("enlace" if nivel != "ok" else "texto")
                titulo = (f'<a href="{escape(str(accion))}" '
                          f'style="text-decoration:none; color:{tono}">{titulo}</a>')
            linea = f"{marcas.get(nivel, marcas['pendiente'])}&nbsp; <b{gris}>{titulo}</b>"
            opciones = fila[4] if len(fila) > 4 else ()
            if opciones:
                enlaces = " · ".join(
                    f'<a href="{escape(str(c))}" style="color:{estilo.color("enlace")}">'
                    f'{escape(tr(str(t)))}</a>' for t, c in opciones)
                detalle = f"{detalle}: {enlaces}" if detalle else enlaces
            if detalle:
                linea += (f'<br><span style="color:{estilo.color("secundario")}">'
                          f'&nbsp;&nbsp;&nbsp;&nbsp;{detalle}</span>')
            partes.append(linea)
        self.lbl_estado.setText(
            "<br>".join(partes) if partes else tr("Abra o cree un proyecto para empezar.")
        )
        self._clave_alternativa = None
        self.btn_alternativa.hide()
        if siguiente is None:
            self._clave_siguiente = None
            self.lbl_siguiente.setText(tr("El diseño tiene todo lo que el plugin sabe revisar."))
            self.btn_siguiente.hide()
        else:
            clave, boton, explicacion = siguiente[:3]
            self._clave_siguiente = clave
            self.lbl_siguiente.setText(tr(explicacion))
            self.btn_siguiente.setText(tr(boton))
            self.btn_siguiente.show()
            if len(siguiente) > 3 and siguiente[3]:
                self._clave_alternativa, texto = siguiente[3]
                self.btn_alternativa.setText(tr(texto))
                self.btn_alternativa.show()

    # ------------------------------------------------------------------
    # bomba
    # ------------------------------------------------------------------

    def _grupo_digitalizacion(self) -> QGroupBox:
        """La casilla que elige con qué se dibuja: va en todas las herramientas de
        dibujo, porque vale para todas (0.138.0)."""
        g = QGroupBox(tr("Digitalización"))
        f = QFormLayout(g)
        self.chk_digitalizacion_qgis = QCheckBox(tr("Dibujar con la digitalización de QGIS"))
        # desde la 0.139.0 es lo normal; desmarcada, vuelven las herramientas del plugin
        self.chk_digitalizacion_qgis.setChecked(True)
        self.chk_digitalizacion_qgis.setToolTip(
            tr("Las herramientas de dibujo usan la captura de QGIS: panel de digitalización "
               "avanzada (distancia, ángulo, X/Y, paralela, perpendicular), trazado (T) y "
               "autoensamblado del proyecto. Lo que se genera después es lo mismo. Vale para "
               "tuberías, laterales, portalaterales, bomba, válvula, subunidades, fundos, "
               "emisores, reservorios y tanques."))
        f.addRow(self.chk_digitalizacion_qgis)
        return g

    def _grupo_replanteo(self) -> QGroupBox:
        """Dibujo a medida: la dirección la apunta el ratón, la medida el número.

        Va la primera de la pestaña y con su propio título porque es una forma de
        dibujar, no un parámetro de la tubería: enterrada al final del grupo de
        la conducción no la encontraba nadie.
        """
        g = QGroupBox(tr("Dibujo a medida (tipo CAD)"))
        f = QFormLayout(g)

        self.spn_longitud_fija = _spin(0.0, 5000.0, 0.0, 10.0, 2, "m")
        self.spn_longitud_fija.setSpecialValueText(tr("libre (la pone el ratón)"))
        self.spn_longitud_fija.setToolTip(
            tr("Cada clic deja un tramo de esta longitud exacta en la dirección del "
            "cursor. Con 0 se dibuja a pulso, como siempre.")
        )
        f.addRow(tr("Longitud por vértice:"), self.spn_longitud_fija)

        ayuda = QLabel(
            tr("Al dibujar la <b>tubería de conducción</b>:<br>"
            "• <b>Teclee los metros y pulse Intro</b> y el vértice cae a esa "
            "distancia exacta, en la dirección del cursor. Teclear <b>0</b> e "
            "Intro suelta la medida.<br>"
            "• <b>Ctrl</b> libera un vértice y devuelve el enganche: es como se "
            "cierra en un nodo que ya existe.<br>"
            "• <b>Mayús</b> ajusta la dirección a múltiplos de 15°.")
        )
        ayuda.setWordWrap(True)
        ayuda.setStyleSheet(estilo.css("secundario"))
        f.addRow(ayuda)
        self.lbl_ayuda_replanteo = ayuda
        self._texto_ayuda_propia = ayuda.text()
        self.chk_digitalizacion_qgis.toggled.connect(self._ayuda_segun_digitalizacion)
        return g

    def _ayuda_segun_digitalizacion(self, con_qgis: bool) -> None:
        """Con la digitalización de QGIS las teclas son las de QGIS: la ayuda y la
        longitud fija del plugin dejan de aplicar."""
        self.spn_longitud_fija.setEnabled(not con_qgis)
        dibujo_sector = getattr(self, "g_dibujo_sector", None)
        if dibujo_sector is not None and vivo(dibujo_sector):
            dibujo_sector.setEnabled(not con_qgis)   # lado fijo y azimut: en QGIS, d y a
        if con_qgis:
            self.lbl_ayuda_replanteo.setText(tr(
                "Con la <b>digitalización de QGIS</b>:<br>"
                "• Active el panel <b>Digitalización avanzada</b> y fije la distancia "
                "(<b>d</b>), el ángulo (<b>a</b>) o las coordenadas (<b>x</b>, <b>y</b>); "
                "también paralela y perpendicular.<br>"
                "• <b>T</b> activa el trazado sobre otras capas.<br>"
                "• Clic derecho termina el trazo; Esc lo cancela y, sin trazo, suelta la herramienta."))
        else:
            self.lbl_ayuda_replanteo.setText(self._texto_ayuda_propia)

    def _grupo_bomba(self) -> QGroupBox:
        g = QGroupBox(tr("Bomba"))
        f = QFormLayout(g)

        self.txt_nombre_bomba = QLineEdit()
        self.txt_nombre_bomba.setPlaceholderText(tr("modelo o etiqueta"))
        f.addRow(tr("Nombre:"), self.txt_nombre_bomba)

        self.cmb_modo_bomba = QComboBox()
        self.cmb_modo_bomba.addItem("Un punto (caudal y altura de diseño)", "1p")
        self.cmb_modo_bomba.addItem("Tres puntos (cierre, diseño, máximo)", "3p")
        self.cmb_modo_bomba.addItem("Puntos del catálogo del fabricante", "np")
        self.cmb_modo_bomba.setToolTip(
            tr("Un punto: EPANET completa la curva suponiendo cierre a 1.33·H y "
            "caudal máximo a 2·Q. Es lo que se usa cuando aún no hay bomba "
            "elegida.\n\n"
            "Tres puntos: se ajusta H = h0 - b·Q^c con el mismo algoritmo del "
            "motor, así que el plugin y EPANET ven la misma curva.\n\n"
            "Catálogo: se interpola entre los puntos, igual que EPANET.")
        )
        self.cmb_modo_bomba.currentIndexChanged.connect(self._al_cambiar_modo_bomba)
        f.addRow(tr("Curva dada por:"), self.cmb_modo_bomba)

        self.spn_q_bomba = _spin(0.01, 500.0, 5.0, 0.5, 3, "L/s")
        self.spn_q_bomba.valueChanged.connect(self._refrescar_curva)
        f.addRow(tr("Caudal de diseño:"), self.spn_q_bomba)

        self.spn_h_bomba = _spin(1.0, 400.0, 45.0, 1.0, 2, "m")
        self.spn_h_bomba.valueChanged.connect(self._refrescar_curva)
        f.addRow(tr("Altura de diseño:"), self.spn_h_bomba)

        self.txt_puntos_bomba = QLineEdit()
        self.txt_puntos_bomba.setPlaceholderText("0,52; 5,45; 10,25")
        self.txt_puntos_bomba.setToolTip(
            tr("Pares «caudal,altura» separados por punto y coma. El caudal en L/s "
            "y la altura en m. El primer punto debe ser el de cierre (caudal 0).")
        )
        self.txt_puntos_bomba.textChanged.connect(self._refrescar_curva)
        f.addRow(tr("Puntos Q,H:"), self.txt_puntos_bomba)

        self.btn_ficha = QPushButton(tr("Curva desde ficha técnica…"))
        self.btn_ficha.setToolTip(
            tr("Abre una tabla donde teclear o pegar la ficha del fabricante tal "
            "como viene: caudal y altura en sus unidades, rendimiento y NPSH "
            "requerido. Es la única forma de aprovechar el punto de mejor "
            "eficiencia y la comprobación de cavitación.")
        )
        self.btn_ficha.clicked.connect(self.abrirFichaBomba.emit)
        f.addRow(self.btn_ficha)

        self.spn_vel_bomba = _spin(0.20, 1.50, 1.00, 0.05, 2)
        self.spn_vel_bomba.setToolTip(
            tr("Velocidad relativa a la nominal. Con variador de frecuencia, la "
            "altura escala con n² y el caudal con n.")
        )
        self.spn_vel_bomba.valueChanged.connect(self._refrescar_curva)
        f.addRow(tr("Velocidad:"), self.spn_vel_bomba)

        self.chk_variador = QCheckBox(tr("Con variador: cada turno a la velocidad justa"))
        self.chk_variador.setToolTip(
            tr("Sin marcar, la bomba gira a la velocidad de arriba en todos los turnos "
            "y lo que sobra lo quitan las reguladoras. Marcado, el cálculo por turnos "
            "busca para cada turno la velocidad con la que la bomba da justo su ADT y "
            "lo resuelve con ella: las presiones, la línea de cargas y el informe de "
            "la bomba salen con el variador. Nunca pasa de la velocidad nominal (1.0). "
            "Vuelva a calcular los turnos después de cambiarlo.")
        )
        f.addRow(self.chk_variador)
        self.cmb_frecuencia = QComboBox()
        self.cmb_frecuencia.addItem("60 Hz", 60.0)
        self.cmb_frecuencia.addItem("50 Hz", 50.0)
        self.cmb_frecuencia.setToolTip(
            tr("Frecuencia de la red eléctrica: la que da el variador con la bomba a su "
            "velocidad nominal. El escenario con variador da la de cada turno."))
        f.addRow(tr("Frecuencia de la red:"), self.cmb_frecuencia)

        self.spn_efic_bomba = _spin(0.0, 0.95, 0.0, 0.01, 2)
        self.spn_efic_bomba.setSpecialValueText(tr("usar la global del proyecto"))
        f.addRow(tr("Eficiencia:"), self.spn_efic_bomba)

        self.spn_prof_nivel = _spin(0.0, 300.0, 0.0, 0.5, 2, "m")
        self.spn_prof_nivel.setToolTip(
            tr("Profundidad del nivel dinámico bajo el terreno, en el punto de "
            "succión. Se guarda como carga fija del nodo de bombeo.")
        )
        f.addRow(tr("Nivel dinámico:"), self.spn_prof_nivel)

        self.lbl_curva = QLabel()
        self.lbl_curva.setWordWrap(True)
        self.lbl_curva.setTextFormat(qt("RichText"))
        f.addRow(self.lbl_curva)

        h = QHBoxLayout()
        b_guardar = QPushButton(tr("Guardar curva…"))
        b_guardar.clicked.connect(self._guardar_curva)
        b_cargar = QPushButton(tr("Cargar curva…"))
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
        self._avisar_cambio()

    def _refrescar_curva(self, *_a):
        if not vivo(self.lbl_curva):
            return
        curva = self.curva_bomba()
        problemas = curva.problemas()
        if problemas:
            self.lbl_curva.setText(
                f'<span style="color:{estilo.color("error")}">{problemas[0]}</span>'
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
            tr("<span style=\"color:{estilo_color_texto}\">Cierre <b>{curva_carga_0_0_n:.1f} m</b> · máximo <b>{curva_q_max_n_1000:.2f} L/s</b> · a {q_diseno_1000:.2f} L/s da <b>{h_diseno:.1f} m</b>{ajuste}</span>").format(estilo_color_texto=estilo.color("texto"), curva_carga_0_0_n=curva.carga(0.0, n), curva_q_max_n_1000=curva.q_max() * n * 1000, q_diseno_1000=q_diseno * 1000, h_diseno=h_diseno, ajuste=ajuste)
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
            QMessageBox.warning(self, tr("Curva vacía"), tr("Defina primero la curva."))
            return
        ruta, _ = QFileDialog.getSaveFileName(
            self, tr("Guardar curva de bomba"), "bombas.json", tr("JSON (*.json)")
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
        self.mensaje(tr("Curva guardada en {os_path_basename_r}.").format(os_path_basename_r=os.path.basename(ruta)), "ok")

    def _cargar_curva(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, tr("Curva de bomba"), "", tr("JSON (*.json)")
        )
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8") as fh:
                catalogo = CatalogoBombas.from_json(fh.read())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Error", tr("No se pudo leer el archivo:\n{exc}").format(exc=exc))
            return
        if not catalogo.bombas:
            QMessageBox.warning(self, tr("Sin curvas"), tr("El archivo no tiene ninguna curva."))
            return
        curva = catalogo.bombas[0]
        if len(catalogo.bombas) > 1:
            from qgis.PyQt.QtWidgets import QInputDialog

            nombres = [b.nombre or f"curva {i + 1}" for i, b in enumerate(catalogo.bombas)]
            elegido, ok = QInputDialog.getItem(
                self, tr("Curvas disponibles"), tr("Bomba:"), nombres, 0, False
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
        self.mensaje(tr("Curva «{curva_nombre_or_si}» cargada.").format(curva_nombre_or_si=curva.nombre or 'sin nombre'), "ok")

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

    def _grupo_succion(self) -> QGroupBox:
        """La tubería de succión, para calcular su pérdida y el NPSH."""
        from ..core import succion as suc

        g = QGroupBox(tr("Línea de succión y NPSH"))
        f = QFormLayout(g)
        self.cmb_modo_succion = QComboBox()
        self.cmb_modo_succion.addItem("Calcularla con la tubería y sus accesorios", "calcular")
        self.cmb_modo_succion.addItem("Pérdida tecleada a mano", "mano")
        f.addRow(tr("Pérdida en la succión:"), self.cmb_modo_succion)

        self.spn_hf_succion = _spin(0.0, 50.0, 0.5, 0.1, 2, "m")
        f.addRow(tr("Pérdida a mano:"), self.spn_hf_succion)

        self.spn_suc_di = _spin(10.0, 1000.0, 100.0, 5.0, 1, "mm")
        self.spn_suc_di.setToolTip(
            tr("Diámetro interior de la tubería de succión. Suele ir un diámetro por "
            "encima de la brida de aspiración de la bomba.")
        )
        f.addRow(tr("Diámetro interior:"), self.spn_suc_di)
        self.spn_suc_largo = _spin(0.0, 500.0, 6.0, 0.5, 1, "m")
        f.addRow(tr("Longitud:"), self.spn_suc_largo)
        self.cmb_suc_material = QComboBox()
        for nombre in suc.MATERIALES:
            self.cmb_suc_material.addItem(nombre, nombre)
        f.addRow(tr("Material:"), self.cmb_suc_material)

        self.chk_suc_pie = QCheckBox(tr("Válvula de pie con canastilla (K 2.5)"))
        self.chk_suc_pie.setChecked(True)
        f.addRow(self.chk_suc_pie)
        self.spn_suc_codos = QSpinBox()
        self.spn_suc_codos.setRange(0, 20)
        self.spn_suc_codos.setValue(1)
        f.addRow(tr("Codos de 90° (K 0.9):"), self.spn_suc_codos)
        self.chk_suc_reduccion = QCheckBox(tr("Reducción excéntrica (K 0.2)"))
        self.chk_suc_reduccion.setChecked(True)
        f.addRow(self.chk_suc_reduccion)
        self.chk_suc_compuerta = QCheckBox(tr("Válvula de compuerta (K 0.2)"))
        f.addRow(self.chk_suc_compuerta)

        self.spn_suc_eje = _spin(-30.0, 15.0, 2.0, 0.1, 2, "m")
        self.spn_suc_eje.setToolTip(
            tr("Altura del eje de la bomba sobre el nivel del agua. Positiva si la "
            "bomba aspira; negativa si está ahogada (el agua por encima del eje). "
            "En un pozo con bomba en superficie es el nivel dinámico más la altura "
            "del eje sobre el terreno.")
        )
        f.addRow(tr("Eje sobre el agua:"), self.spn_suc_eje)
        self.spn_suc_temp = _spin(0.0, 45.0, 25.0, 1.0, 0, "°C")
        f.addRow(tr("Temperatura del agua:"), self.spn_suc_temp)
        self.spn_suc_temp.setToolTip(
            tr("La del agua en la succión, para el NPSH. Sigue a la temperatura del agua del "
            "proyecto (Modelo hidráulico) cuando esa se cambia."))
        self.spn_temp_agua.valueChanged.connect(self.spn_suc_temp.setValue)
        nota = QLabel(
            tr("La altitud se toma de la cota de la fuente. La pérdida se calcula con "
            "el caudal de cada turno, y el NPSH se comprueba en el punto de "
            "funcionamiento de la bomba en cada uno.")
        )
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        f.addRow(nota)
        self.cmb_modo_succion.currentIndexChanged.connect(self._al_cambiar_modo_succion)
        self._al_cambiar_modo_succion()
        return g

    def _al_cambiar_modo_succion(self, *_a):
        a_mano = self.cmb_modo_succion.currentData() == "mano"
        self.spn_hf_succion.setEnabled(a_mano)
        for w in (self.spn_suc_di, self.spn_suc_largo, self.cmb_suc_material,
                  self.chk_suc_pie, self.spn_suc_codos, self.chk_suc_reduccion,
                  self.chk_suc_compuerta):
            w.setEnabled(not a_mano)

    def linea_succion(self, altitud: float = 0.0, metodo: str = "HW"):
        """La línea de succión del panel. Con la pérdida a mano, sin tubería.

        Aun a mano se devuelve la línea (con la pérdida fijada en `perdida_fija`
        por quien la use): el NPSH necesita la altura del eje y la temperatura
        igual.
        """
        from ..core import succion as suc

        accesorios = {
            "valvula_pie" if self.chk_suc_pie.isChecked() else "entrada": 1,
            "codo_90": self.spn_suc_codos.value(),
            "reduccion": 1 if self.chk_suc_reduccion.isChecked() else 0,
            "compuerta": 1 if self.chk_suc_compuerta.isChecked() else 0,
        }
        return suc.LineaSuccion(
            di_mm=self.spn_suc_di.value(),
            longitud_m=self.spn_suc_largo.value(),
            material=self.cmb_suc_material.currentData() or "PVC",
            accesorios=accesorios,
            altura_eje_m=self.spn_suc_eje.value(),
            temperatura_c=self.spn_suc_temp.value(),
            altitud_m=altitud,
            metodo=metodo,
        )

    def succion_a_mano(self) -> bool:
        return self.cmb_modo_succion.currentData() == "mano"

    def _crear_grupos_bombeo(self) -> None:
        """Datos de bombeo y cabezal: entran en la ADT, van al diálogo."""
        g = QGroupBox(tr("Datos de bombeo"))
        f = QFormLayout(g)
        self.spn_nivel_dinamico = _spin(0.0, 300.0, 0.0, 1.0, 2, "m")
        f.addRow(tr("Nivel dinámico del pozo:"), self.spn_nivel_dinamico)
        self.spn_hf_impulsion = _spin(0.0, 200.0, 0.0, 0.5, 2, "m")
        f.addRow(tr("Pérdida en impulsión:"), self.spn_hf_impulsion)
        self.spn_ef_bomba = _spin(0.30, 0.95, 0.70, 0.01, 2)
        f.addRow(tr("Eficiencia de la bomba:"), self.spn_ef_bomba)
        self.spn_ef_motor = _spin(0.50, 0.99, 0.90, 0.01, 2)
        f.addRow(tr("Eficiencia del motor:"), self.spn_ef_motor)
        self.spn_margen = _spin(0.0, 30.0, 5.0, 0.5, 2, "%")
        self.spn_margen.setToolTip(
            tr("Lo que se suma a la ADT por encima de lo calculado (desgaste de la "
            "bomba, imprecisión de las curvas): un porcentaje de la ADT (5 % es lo "
            "corriente) o metros fijos. Entra en la bomba que se pide y en la "
            "comparación con el variador."))
        self.cmb_margen_modo = QComboBox()
        self.cmb_margen_modo.addItem("% de la ADT", "pct")
        self.cmb_margen_modo.addItem("metros", "m")
        self.cmb_margen_modo.setToolTip(tr("Porcentaje de la ADT calculada o metros que se suman."))
        self.cmb_margen_modo.currentIndexChanged.connect(self._al_cambiar_modo_margen)
        fila_margen = QWidget()
        caja_margen = QHBoxLayout(fila_margen)
        caja_margen.setContentsMargins(0, 0, 0, 0)
        caja_margen.addWidget(self.spn_margen, 1)
        caja_margen.addWidget(self.cmb_margen_modo)
        f.addRow(tr("Margen de seguridad en la ADT:"), fila_margen)
        self.g_bombeo = g
        self.g_succion = self._grupo_succion()

        self.g_cabezal = self._grupo_cabezal()
        self.g_ventosas = self._grupo_ventosas()
        self.g_costos = self._grupo_costos()

    def _grupo_referencia(self) -> QGroupBox:
        """La capa de referencia del autoensamblado, para todas las herramientas.

        Vivía dentro del dibujo de la subunidad, y aunque valía para todas las
        herramientas solo se veía con esa: al trazar la matriz sobre el plano
        del CAD no había dónde elegirlo.
        """
        g = QGroupBox(tr("Capa de referencia"))
        f = QFormLayout(g)
        self.cmb_ref_sector = QComboBox()
        self.cmb_ref_sector.setToolTip(
            tr("Otra capa a la que engancharse al dibujar: el plano del CAD con la red "
            "principal, los linderos del catastro, los caminos, los drenes. Se lee la "
            "parte que se ve en el mapa. Vale para todas las herramientas de dibujo. "
            "Las capas de la red, la de subunidades y la de fundos enganchan siempre; "
            "al dibujar un fundo, o con «Enganchar también a las demás capas», además "
            "todas las capas visibles.")
        )
        self.recargar_capas_referencia()
        h = QHBoxLayout()
        h.addWidget(self.cmb_ref_sector, 1)
        b = QToolButton()
        b.setText("↻")
        b.setToolTip(tr("Actualizar la lista de capas"))
        b.clicked.connect(lambda: self.recargar_capas_referencia())
        h.addWidget(b)
        f.addRow(tr("Enganchar también a:"), h)
        return g

    def _grupo_dibujo_sector(self) -> QGroupBox:
        """Cómo se ajusta el polígono de una subunidad (o del fundo) nuevo."""
        g = QGroupBox(tr("Dibujo de la subunidad"))
        f = QFormLayout(g)
        self.chk_seguir_borde = QCheckBox(tr("Seguir el borde entre dos clics"))
        self.chk_seguir_borde.setChecked(True)
        self.chk_seguir_borde.setToolTip(
            tr("Si dos clics seguidos caen sobre el borde de una misma subunidad (o de la "
            "capa de referencia), se copian los vértices que hay entre ellos: la "
            "subunidad nueva comparte el lindero exacto con el vecino.")
        )
        f.addRow(self.chk_seguir_borde)
        self.chk_sin_solapes = QCheckBox(tr("Quitar lo que pise a otras subunidades"))
        self.chk_sin_solapes.setChecked(True)
        self.chk_sin_solapes.setToolTip(
            tr("Al cerrar el polígono se le resta lo que se superpone a las subunidades "
            "que ya están: un emisor no puede ser de dos subunidades.")
        )
        f.addRow(self.chk_sin_solapes)
        self.spn_lado_sector = _spin(0.0, 10000.0, 0.0, 10.0, 2, "m")
        self.spn_lado_sector.setSpecialValueText(tr("libre (la pone el ratón)"))
        self.spn_lado_sector.setToolTip(
            tr("Cada lado de la subunidad mide esto. También se puede teclear la medida "
            "sobre el mapa mientras se dibuja y pulsar Intro. Ctrl suelta el "
            "vértice para cerrar en un punto que no cae a distancia redonda.")
        )
        f.addRow(tr("Longitud por lado:"), self.spn_lado_sector)
        h = QHBoxLayout()
        self.chk_azimut_sector = QCheckBox(tr("Ajustar el azimut a múltiplos de"))
        self.chk_azimut_sector.setToolTip(
            tr("Encendido, cada lado sale en una dirección redonda desde el norte "
            "(0°, 15°, 30°…) sin pulsar nada; Ctrl la suelta. Apagado, la "
            "dirección es libre y Mayús la ajusta mientras se mantiene pulsada.")
        )
        self.spn_paso_azimut_sector = _spin(1.0, 90.0, 15.0, 5.0, 0, "°")
        h.addWidget(self.chk_azimut_sector)
        h.addWidget(self.spn_paso_azimut_sector)
        h.addStretch(1)
        f.addRow(h)
        fila = QHBoxLayout()
        b1 = QPushButton(tr("Copiar de otra capa…"))
        b1.setToolTip(tr("Trae los polígonos de otra capa como subunidades de riego."))
        # el mismo grupo sirve al fundo y a la subunidad: el botón copia lo que
        # se está dibujando (lo pone `_ajustar_dibujo_a`)
        b1.clicked.connect(lambda: self.pedirAccion.emit(self._accion_copiar))
        b2 = QPushButton(tr("Ordenar y numerar…"))
        b2.setToolTip(tr("Ordena las subunidades por un campo o por su posición y las renumera."))
        b2.clicked.connect(lambda: self.pedirAccion.emit("ordenar_sectores"))
        fila.addWidget(b1)
        fila.addWidget(b2)
        f.addRow(fila)
        self.btn_copiar_poligonos, self.btn_ordenar_poligonos = b1, b2
        self._accion_copiar = "copiar_sectores"
        return g

    def _ajustar_dibujo_a(self, clave) -> None:
        """El grupo «Dibujo» es el mismo para el fundo y para la subunidad: su
        título y el botón de copiar dicen cuál se está dibujando. Hasta la 0.59.1
        el botón copiaba siempre subunidades, también con «Dibujar fundo»."""
        b1 = getattr(self, "btn_copiar_poligonos", None)
        if b1 is None or not vivo(b1):
            return
        fundo = clave == "lote"
        self._accion_copiar = "copiar_lotes" if fundo else "copiar_sectores"
        self.g_dibujo_sector.setTitle(tr("Dibujo del fundo") if fundo else tr("Dibujo de la subunidad"))
        b1.setText(tr("Copiar fundos de otra capa…") if fundo else tr("Copiar de otra capa…"))
        b1.setToolTip(tr("Trae los polígonos de otra capa como fundos (catastro, plano general).")
                      if fundo else tr("Trae los polígonos de otra capa como subunidades de riego."))
        self.btn_ordenar_poligonos.setVisible(not fundo)

    def recargar_capas_referencia(self):
        """Capas de polígonos y líneas del proyecto que no son de la red."""
        if not vivo(self.cmb_ref_sector):
            return
        anterior = self.cmb_ref_sector.currentData()
        self.cmb_ref_sector.blockSignals(True)
        self.cmb_ref_sector.clear()
        self.cmb_ref_sector.addItem("(ninguna)", None)
        from ..gis import capas as capas_mod

        propias = {capas_mod.CAPA_NODOS, capas_mod.CAPA_TRAMOS, capas_mod.CAPA_SECTORES,
                   capas_mod.CAPA_LOTES}
        propias |= {capas_mod.nombre_visible(n) for n in propias}
        try:
            capas = list(QgsProject.instance().mapLayers().values())
        except Exception:  # noqa: BLE001
            capas = []
        for capa in capas:
            try:
                if capa.name() in propias or not _es_linea_o_poligono(capa):
                    continue
            except Exception:  # noqa: BLE001
                silenciado()
                continue
            self.cmb_ref_sector.addItem(capa.name(), capa.id())
        i = self.cmb_ref_sector.findData(anterior) if anterior else 0
        self.cmb_ref_sector.setCurrentIndex(max(0, i))
        self.cmb_ref_sector.blockSignals(False)

    def capa_referencia_sector(self):
        if not vivo(self.cmb_ref_sector):
            return None
        ident = self.cmb_ref_sector.currentData()
        if not ident:
            return None
        try:
            return QgsProject.instance().mapLayer(ident)
        except Exception:  # noqa: BLE001
            silenciado()
            return None

    def seguir_borde(self) -> bool:
        return vivo(self.chk_seguir_borde) and self.chk_seguir_borde.isChecked()

    def sin_solapes(self) -> bool:
        return vivo(self.chk_sin_solapes) and self.chk_sin_solapes.isChecked()

    def longitud_lado_sector(self) -> float:
        return self.spn_lado_sector.value() if vivo(self.spn_lado_sector) else 0.0

    def azimut_sector(self) -> tuple:
        """(ajustar siempre, paso en grados) para dibujar el sector."""
        if not vivo(self.chk_azimut_sector):
            return False, 15.0
        return self.chk_azimut_sector.isChecked(), self.spn_paso_azimut_sector.value()

    def _grupo_ventosas(self) -> QGroupBox:
        """Los criterios con que se ubican ventosas y purgas sobre el perfil."""
        from ..core import ventosas as ven_mod

        c = ven_mod.Criterios()
        g = QGroupBox(tr("Ventosas y purgas"))
        f = QFormLayout(g)
        self.spn_ven_tolerancia = _spin(0.05, 10.0, c.tolerancia_m, 0.1, 2, "m")
        self.spn_ven_tolerancia.setToolTip(
            tr("Lo que el terreno tiene que subir y volver a bajar para contar como punto "
            "alto. Por debajo es ruido del MDE: 0.5 m con un MDE de drone o LiDAR, "
            "1 a 2 m con SRTM o ALOS.")
        )
        f.addRow(tr("Desnivel mínimo de un punto alto:"), self.spn_ven_tolerancia)
        self.spn_ven_pendiente = _spin(0.1, 20.0, c.cambio_pendiente * 100, 0.1, 1, "%")
        self.spn_ven_pendiente.setToolTip(
            tr("Cambio de pendiente que pide ventosa aunque no haya punto alto: donde la "
            "subida se suaviza o la bajada se acentúa se acumula el aire.")
        )
        f.addRow(tr("Cambio de pendiente:"), self.spn_ven_pendiente)
        self.spn_ven_distancia = _spin(100.0, 2000.0, c.distancia_max_m, 50.0, 0, "m")
        self.spn_ven_distancia.setToolTip(tr("Distancia máxima entre ventosas en un tramo largo."))
        f.addRow(tr("Distancia máxima entre ventosas:"), self.spn_ven_distancia)
        self.spn_ven_separacion = _spin(5.0, 500.0, c.separacion_min_m, 5.0, 0, "m")
        self.spn_ven_separacion.setToolTip(
            tr("Dos ventosas más cerca que esto son la misma: queda la de más peso."))
        f.addRow(tr("Separación mínima:"), self.spn_ven_separacion)
        return g

    def criterios_ventosas(self):
        from ..core import ventosas as ven_mod

        return ven_mod.Criterios(
            tolerancia_m=self.spn_ven_tolerancia.value(),
            cambio_pendiente=self.spn_ven_pendiente.value() / 100.0,
            distancia_max_m=self.spn_ven_distancia.value(),
            separacion_min_m=self.spn_ven_separacion.value(),
        )

    def _grupo_cabezal(self) -> QGroupBox:
        """Cada equipo con su pérdida limpio, a qué caudal, y cuánto se ensucia."""
        from ..core import cabezal as cab_mod

        g = QGroupBox(tr("Cabezal"))
        v = QVBoxLayout(g)
        rejilla = QGridLayout()
        for j, texto in enumerate(("Equipo", "Limpio", "a caudal", "Hasta lavar")):
            etiqueta = QLabel(f"<b>{texto}</b>")
            rejilla.addWidget(etiqueta, 0, j)
        defecto = {e.clave: e for e in cab_mod.por_defecto()}
        self._equipos_cabezal = {}
        filas = (
            ("arena", "Filtro de arena", "chk_arena"),
            ("malla", "Filtro de malla o anillas", "chk_malla"),
            ("hidrociclon", "Hidrociclón", "chk_hidrociclon"),
            ("valvulas", "Válvulas del cabezal", "chk_valvulas_cabezal"),
            ("medidor", "Medidor", "chk_medidor"),
        )
        for i, (clave, nombre, atributo) in enumerate(filas, start=1):
            e = defecto[clave]
            chk = QCheckBox(nombre)
            chk.setChecked(e.activo)
            setattr(self, atributo, chk)
            limpio = _spin(0.0, 50.0, e.h_limpio, 0.5, 1, "m")
            q_ref = _spin(0.0, 1000.0, e.q_ref_ls, 1.0, 1, "L/s")
            q_ref.setSpecialValueText(tr("cualquiera"))
            q_ref.setToolTip(
                tr("Caudal al que la ficha da esa pérdida. Con un caudal, la pérdida "
                "crece con su cuadrado; en «cualquiera» se toma fija.")
            )
            lavado = _spin(0.0, 30.0, e.h_lavado, 0.5, 1, "m")
            lavado.setToolTip(
                tr("Lo que se deja ensuciar antes de lavarlo: la diferencial a la que "
                "salta el retrolavado. La ADT se calcula con el filtro sucio.")
            )
            if clave in ("valvulas", "medidor", "hidrociclon"):
                lavado.setEnabled(False)
            for j, w in enumerate((chk, limpio, q_ref, lavado)):
                rejilla.addWidget(w, i, j)
            self._equipos_cabezal[clave] = (chk, limpio, q_ref, lavado, nombre)
        v.addLayout(rejilla)

        f = QFormLayout()
        self.chk_fertirriego = QCheckBox(tr("Equipo de fertirriego"))
        self.chk_fertirriego.setChecked(True)
        f.addRow(self.chk_fertirriego)
        self.cmb_fertirriego = QComboBox()
        self.cmb_fertirriego.addItem("Pérdida fija", cab_mod.FIJA)
        self.cmb_fertirriego.addItem("Venturi en la línea", cab_mod.VENTURI)
        self.cmb_fertirriego.addItem("Bomba inyectora", cab_mod.BOMBA_INYECTORA)
        f.addRow(tr("Tipo:"), self.cmb_fertirriego)
        self.spn_fertirriego = _spin(0.0, 50.0, 2.0, 0.5, 1, "m")
        f.addRow(tr("Pérdida:"), self.spn_fertirriego)
        self.spn_venturi = _spin(5.0, 60.0, 30.0, 1.0, 0, "%")
        self.spn_venturi.setToolTip(
            tr("Fracción de la presión de entrada que el venturi necesita perder para "
            "succionar: del 20 al 35 % según el modelo.")
        )
        f.addRow(tr("Pérdida del venturi:"), self.spn_venturi)
        self.cmb_fertirriego.currentIndexChanged.connect(self._al_cambiar_fertirriego)
        v.addLayout(f)
        nota = QLabel(
            tr("La ADT se calcula con los filtros sucios, justo antes del lavado: es como "
            "trabaja la bomba en el peor momento.")
        )
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        v.addWidget(nota)
        self._al_cambiar_fertirriego()
        return g

    def _al_cambiar_fertirriego(self, *_a):
        from ..core import cabezal as cab_mod

        modo = self.cmb_fertirriego.currentData()
        self.spn_fertirriego.setEnabled(modo == cab_mod.FIJA)
        self.spn_venturi.setEnabled(modo == cab_mod.VENTURI)

    def cabezal(self):
        """Los equipos del cabezal tal como están en Parámetros del proyecto."""
        from ..core import cabezal as cab_mod

        equipos = []
        for clave, (chk, limpio, q_ref, lavado, nombre) in self._equipos_cabezal.items():
            equipos.append(cab_mod.Equipo(
                clave, nombre.lower(), chk.isChecked(), limpio.value(), q_ref.value(),
                lavado.value() if lavado.isEnabled() else 0.0,
            ))
        modo = self.cmb_fertirriego.currentData() or cab_mod.FIJA
        equipos.insert(3, cab_mod.Equipo(
            "fertirriego", "fertirriego", self.chk_fertirriego.isChecked(),
            self.spn_fertirriego.value(), 0.0, 0.0, modo, self.spn_venturi.value() / 100.0,
        ))
        return equipos

    def _grupo_costos(self) -> QGroupBox:
        """Lo que hace falta para poner precio a la energía y a la inversión."""
        g = QGroupBox(tr("Costos y energía"))
        f = QFormLayout(g)
        self.txt_moneda = QLineEdit("S/")
        self.txt_moneda.setMaximumWidth(80)
        f.addRow(tr("Moneda:"), self.txt_moneda)
        self.spn_tarifa = _spin(0.0, 10.0, 0.30, 0.01, 3, tr("por kWh"))
        f.addRow(tr("Tarifa eléctrica:"), self.spn_tarifa)
        self.spn_horas_dia = _spin(0.5, 24.0, 8.0, 0.5, 1, "h")
        self.spn_horas_dia.setToolTip(
            tr("Horas de bombeo al día. Si se calcularon turnos, cada turno cuenta "
            "con su propia duración y esto no se usa.")
        )
        f.addRow(tr("Horas de riego al día:"), self.spn_horas_dia)
        self.spn_dias_anio = _spin(1.0, 366.0, 300.0, 5.0, 0, tr("días"))
        f.addRow(tr("Días de riego al año:"), self.spn_dias_anio)
        self.spn_tasa = _spin(0.0, 50.0, 10.0, 0.5, 1, "%")
        self.spn_tasa.setToolTip(tr("Tasa de descuento con la que se anualiza la inversión."))
        f.addRow(tr("Tasa de interés:"), self.spn_tasa)
        self.spn_vida = QSpinBox()
        self.spn_vida.setRange(1, 60)
        self.spn_vida.setValue(20)
        self.spn_vida.setSuffix(tr(" años"))
        f.addRow(tr("Vida útil:"), self.spn_vida)
        b = QPushButton(tr("Costos de tubería…"))
        b.clicked.connect(lambda: self.editar_costos_tuberia())
        f.addRow(b)
        nota = QLabel(
            tr("Con los precios de la tubería y la tarifa, «Costos y energía» compara "
            "cada tramo de la conducción con su diámetro económico: el que hace "
            "mínima la suma de la anualidad de la tubería y la energía que su "
            "pérdida le cuesta a la bomba.")
        )
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        f.addRow(nota)
        return g

    def moneda(self) -> str:
        return self.txt_moneda.text().strip() if vivo(self.txt_moneda) else ""

    # ------------------------------------------------------------------
    # utilidades de UI
    # ------------------------------------------------------------------

    def _recargar_emisores(self):
        anterior = self.cmb_emisor.currentData()
        nombre = getattr(anterior, "nombre", None)
        self.cmb_emisor.blockSignals(True)
        self.cmb_emisor.clear()
        elegido = 0
        for i, e in enumerate(self.catalogo_emisores.emisores):
            marca = " · curva del fabricante" if e.tiene_curva else ""
            self.cmb_emisor.addItem(f"[{e.tipo}] {e.etiqueta()}{marca}", e)
            if e.nombre == nombre:
                elegido = i
        self.cmb_emisor.setCurrentIndex(elegido)
        self.cmb_emisor.blockSignals(False)

    def editar_catalogo_emisores(self, nombre: str = "", pestana: str = "datos",
                                 en_uso=None):
        """Abre el catálogo de emisores en el emisor elegido.

        Devuelve {nombre viejo: nombre nuevo} de los renombrados (vacío si no
        se renombró ninguno), o None si se canceló o no cambió nada.
        """
        from .dialogo_catalogo_emisores import DialogoCatalogoEmisores

        if not nombre:
            actual = self.cmb_emisor.currentData()
            nombre = getattr(actual, "nombre", "")
        dialogo = DialogoCatalogoEmisores(
            self._padre_dialogos(), self.catalogo_emisores, nombre, pestana, en_uso)
        if not dialogo.exec() or not dialogo.hubo_cambios():
            return None
        return self.aplicar_catalogo_emisores(dialogo)

    def aplicar_catalogo_emisores(self, dialogo) -> dict:
        """Guarda en el proyecto lo editado en el diálogo del catálogo."""
        antes = {e.nombre for e in self.catalogo_emisores.emisores}
        self.catalogo_emisores = dialogo.catalogo_nuevo()
        renombres = dialogo.renombres()
        actual = self.cmb_emisor.currentData()
        self._recargar_emisores()
        # si el emisor elegido en el panel cambió de nombre, se sigue eligiendo
        nuevo = renombres.get(getattr(actual, "nombre", ""))
        if nuevo:
            for i in range(self.cmb_emisor.count()):
                if getattr(self.cmb_emisor.itemData(i), "nombre", "") == nuevo:
                    self.cmb_emisor.setCurrentIndex(i)
                    break
        despues = {e.nombre for e in self.catalogo_emisores.emisores}
        nuevos = sorted(despues - antes - set(renombres.values()))
        partes = []
        if nuevos:
            partes.append(tr("añadidos: {join_nuevos}").format(join_nuevos=', '.join(nuevos)))
        if renombres:
            partes.append(tr("renombrados: ") + ", ".join(f"{a} → {b}" for a, b in renombres.items()))
        if dialogo.quitados:
            partes.append(f"quitados: {', '.join(dialogo.quitados)}")
        detalle = f" ({'; '.join(partes)})" if partes else ""
        self.mensaje(
            tr("Catálogo de emisores guardado en el proyecto{detalle}. Vuelva a calcular la red para que los emisores dibujados usen los datos nuevos.").format(detalle=detalle),
            "ok",
        )
        self._avisar_cambio()
        return renombres

    def editar_curva_emisor(self, nombre: str = "") -> bool:
        """El catálogo abierto en la curva q-H del emisor. True si cambió algo."""
        return self.editar_catalogo_emisores(nombre, "curva") is not None

    def editar_costos_tuberia(self) -> bool:
        """Precios por metro del catálogo de tuberías. True si cambió algo."""
        from .dialogo_costos import DialogoCostos

        dialogo = DialogoCostos(self._padre_dialogos(), self.catalogo_tuberias)
        if not dialogo.exec() or not dialogo.cambiados:
            return False
        self.catalogo_tuberias = dialogo.catalogo_nuevo()
        self._recargar_combos_conservando()
        self.mensaje(
            tr("Costos guardados para {len_dialogo_cambia} diámetro(s). Se aplican al recalcular la red y al sacar el metrado.").format(len_dialogo_cambia=len(dialogo.cambiados)),
            "ok",
        )
        self._avisar_cambio()
        return True

    def _padre_dialogos(self):
        with contextlib.suppress(Exception):          # sin QGIS (pruebas) o sin ventana
            from qgis.utils import iface

            if iface is not None and iface.mainWindow() is not None:
                return iface.mainWindow()
        return self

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
            self, tr("Catálogo de tuberías"), "", tr("JSON (*.json)")
        )
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8") as fh:
                self.catalogo_tuberias = CatalogoTuberias.from_json(fh.read())
            self._recargar_combos_de_catalogo()
            self.mensaje(tr("Catálogo de tuberías cargado: {len_self_catalogo} diámetros.").format(len_self_catalogo=len(self.catalogo_tuberias.tuberias)))
            self._avisar_cambio()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Error", tr("No se pudo leer el catálogo:\n{exc}").format(exc=exc))

    def _cargar_catalogo_emisores(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, tr("Catálogo de emisores"), "", tr("JSON (*.json)")
        )
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8") as fh:
                self.catalogo_emisores = CatalogoEmisores.from_json(fh.read())
            self._recargar_emisores()
            self.mensaje(tr("Catálogo de emisores cargado: {len_self_catalogo} modelos.").format(len_self_catalogo=len(self.catalogo_emisores.emisores)))
            self._avisar_cambio()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Error", tr("No se pudo leer el catálogo:\n{exc}").format(exc=exc))

    def _exportar_catalogos(self):
        carpeta = QFileDialog.getExistingDirectory(self, tr("Carpeta donde exportar"))
        if not carpeta:
            return
        with open(os.path.join(carpeta, "tuberias.json"), "w", encoding="utf-8") as fh:
            fh.write(self.catalogo_tuberias.to_json())
        with open(os.path.join(carpeta, "emisores.json"), "w", encoding="utf-8") as fh:
            fh.write(self.catalogo_emisores.to_json())
        self.mensaje(tr("Catálogos exportados a {carpeta}. Edítelos y vuelva a cargarlos.").format(carpeta=carpeta))

    # ------------------------------------------------------------------
    # lectura de la configuración
    # ------------------------------------------------------------------

    def leer_parametros(self) -> ParametrosProyecto:
        p = self.parametros
        p.modo_emisor = self.cmb_modo.currentData()
        p.metodo_perdida = self.cmb_metodo.currentData()
        p.temperatura_agua = self.spn_temp_agua.value()
        from ..core import hidraulica as _hyd
        _hyd.fijar_temperatura_agua(p.temperatura_agua)
        p.modelo_demanda = self.cmb_demanda.currentData()
        p.presion_servicio_req = self.spn_p_servicio.value()
        p.v_max = self.spn_vmax.value()
        p.tolerancia_caudal = self.spn_tol_q.value() / 100.0
        p.reparto_lateral = self.spn_reparto.value() / 100.0
        p.v_lavado = self.spn_v_lavado.value()
        p.margen_autocompensante = self.spn_margen_pc.value()
        p.proteccion_ariete = self.cmb_proteccion_ariete.currentData() or "ninguna"
        p.presion_min_transitorio = self.spn_p_min_transitorio.value()
        p.subunidades_cierran = self.chk_subunidades_cierran.isChecked()
        p.presion_cierre_subunidad = self.spn_p_cierre_subunidad.value()
        p.inercia_grupo = self.spn_inercia_grupo.value()
        p.valvulas_alivio = self.txt_alivios.text().strip()
        p.frecuencia_red = float(self.cmb_frecuencia.currentData() or 60.0)
        p.tarifa_energia = self.spn_tarifa.value()
        p.horas_riego_dia = self.spn_horas_dia.value()
        p.dias_riego_anio = self.spn_dias_anio.value()
        p.tasa_interes = self.spn_tasa.value() / 100.0
        p.vida_util_anios = int(self.spn_vida.value())
        p.incluir_perdidas_locales = self.chk_locales.isChecked()
        p.factor_perdidas_locales = self.spn_locales.value() / 100.0
        lat = self.spn_locales_lat.value()
        p.factor_locales_lateral = lat / 100.0 if lat >= 0 else -1.0
        p.eficiencia_bomba = self.spn_ef_bomba.value()
        p.eficiencia_motor = self.spn_ef_motor.value()
        p.margen_seguridad = self.spn_margen.value()
        p.margen_seguridad_modo = self.cmb_margen_modo.currentData() or "pct"
        return p

    def _al_cambiar_modo_margen(self, *_a):
        """El sufijo del margen con su unidad."""
        if vivo(self.spn_margen):
            self.spn_margen.setSuffix(" %" if self.cmb_margen_modo.currentData() == "pct"
                                      else " m")

    def lateral_equivalente(self) -> bool:
        return vivo(self.cmb_modelo_lateral) and self.cmb_modelo_lateral.currentData() == "equivalente"

    def _al_cambiar_modelo_lateral(self, *_a):
        self.spn_agrupar.setEnabled(not self.lateral_equivalente())

    def config_lateral(self) -> ConfigLateral:
        return ConfigLateral(
            emisor=(self.cmb_emisor.currentData().en_lateral()
                    if self.cmb_emisor.currentData() is not None else None),
            separacion=self.spn_sep_emisor.value(),
            primero_a_mitad=self.chk_primero_mitad.isChecked(),
            agrupar_cada=self.spn_agrupar.value(),
            equivalente=self.lateral_equivalente(),
            material=self.cmb_mat_lateral.currentText(),
            pn_bar=self.cmb_pn_lateral.currentData() if vivo(self.cmb_pn_lateral) else None,
            tuberia=self.cmb_diam_lateral.currentData(),
            retiro_borde=self.spn_retiro.value(),
        )

    # --- sectores ------------------------------------------------------

    def _recargar_sectores(self, filas):
        """`filas` es [(fid, etiqueta), ...] de la capa de subunidades."""
        if not vivo(self.cmb_sector):
            return
        anterior = self.cmb_sector.currentData()
        anterior_texto = self.cmb_sector.currentText()
        self.cmb_sector.clear()
        self.cmb_sector.addItem("Automático (la subunidad bajo el trazo)", "auto")
        self.cmb_sector.addItem("(ninguna: largo fijo)", None)
        for fid, etiqueta in filas:
            self.cmb_sector.addItem(etiqueta, int(fid))
        if anterior is not None:
            indice = self.cmb_sector.findData(anterior)
            # al guardar la capa en edición, la subunidad nueva cambia de fid
            # (de -21 a 1, por ejemplo): entonces se reconoce por su nombre
            if indice < 0 and isinstance(anterior, int):
                indice = self.cmb_sector.findText(anterior_texto)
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
                tr("Autoensamblado de QGIS activado para las herramientas del "
                "plugin. Si QGIS se cierra al mover el ratón sobre el mapa, "
                "vuelva a desmarcarlo: es un fallo de QGIS al construir su "
                "índice de enganche, no algo que el plugin pueda evitar."),
                "aviso",
            )

    def enganche_de_qgis(self) -> bool:
        return vivo(self.chk_enganche_qgis) and self.chk_enganche_qgis.isChecked()

    def tolerancia_enganche(self) -> float:
        return self.spn_tol_enganche.value() if vivo(self.spn_tol_enganche) else 12.0

    def enganche_a_siembra(self) -> bool:
        return vivo(self.chk_enganche_siembra) and self.chk_enganche_siembra.isChecked()

    def enganche_a_centros(self) -> bool:
        return vivo(self.chk_enganche_centros) and self.chk_enganche_centros.isChecked()

    def enganche_a_todas(self) -> bool:
        return vivo(self.chk_enganche_todas) and self.chk_enganche_todas.isChecked()

    def digitalizacion_qgis(self) -> bool:
        """¿Se dibuja la tubería con la digitalización de QGIS? (0.137.0)"""
        chk = getattr(self, "chk_digitalizacion_qgis", None)
        return bool(chk is not None and vivo(chk) and chk.isChecked())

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
            laterales_por_linea=self.spn_lat_por_linea.value(),
            entre_laterales=self.spn_entre_laterales.value(),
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
            hidrante=(self.cmb_hidrante.currentData() or "inicio")
            if vivo(self.cmb_hidrante) else "inicio",
        )

    def atajos_junto_al_cursor(self) -> bool:
        return not vivo(self.chk_atajos) or self.chk_atajos.isChecked()

    def entrada_portalateral(self) -> str:
        """«prv» (la reductora a la entrada) o «» (solo el hidrante). 0.141.0."""
        if not vivo(getattr(self, "cmb_entrada_porta", None)):
            return "prv"
        return self.cmb_entrada_porta.currentData() or ""

    def valvula_subunidad(self) -> str:
        if not vivo(self.cmb_valvula_su):
            return "hidráulica"
        dato = self.cmb_valvula_su.currentData()
        return "hidráulica" if dato is None else dato

    def siguiente_hidrante(self) -> str:
        """Inicio, centro, final y vuelta a empezar (la tecla H al dibujar)."""
        if not vivo(self.cmb_hidrante):
            return "inicio"
        i = (self.cmb_hidrante.currentIndex() + 1) % self.cmb_hidrante.count()
        self.cmb_hidrante.setCurrentIndex(i)
        return self.cmb_hidrante.currentData()

    def filtros_cabezal(self) -> dict:
        return {
            "arena": self.chk_arena.isChecked(),
            "malla": self.chk_malla.isChecked(),
            "hidrociclon": self.chk_hidrociclon.isChecked(),
            "fertirriego": self.chk_fertirriego.isChecked(),
        }

    # ------------------------------------------------------------------
    # estado que se guarda en el proyecto (.qgz)
    # ------------------------------------------------------------------

    def _widgets_persistentes(self) -> dict:
        """Clave estable -> control. El orden importa: material, luego presión
        nominal, luego diámetro, porque cada uno rehace la lista del siguiente.

        No entran el autoensamblado de QGIS (va apagado a propósito, por los
        cierres de QGIS 4.0), el nombre de la subunidad por dibujar ni la
        visibilidad de los mensajes, que es una costumbre de quien usa el
        plugin y ya vive en su perfil.
        """
        return {
            "enganche": self.chk_enganche,
            "enganche_tolerancia": self.spn_tol_enganche,
            "enganche_todas": self.chk_enganche_todas,
            "enganche_siembra": self.chk_enganche_siembra,
            "enganche_centros": self.chk_enganche_centros,
            "hidrante_portalateral": self.cmb_hidrante,
            "valvula_subunidad": self.cmb_valvula_su,
            "porta_entrada": self.cmb_entrada_porta,
            "atajos_cursor": self.chk_atajos,
            "modo_emisor": self.cmb_modo,
            "modelo_demanda": self.cmb_demanda,
            "presion_requerida": self.spn_p_servicio,
            "metodo_perdida": self.cmb_metodo,
            "temperatura_agua": self.spn_temp_agua,
            "v_max": self.spn_vmax,
            "tolerancia_caudal": self.spn_tol_q,
            "reparto_lateral": self.spn_reparto,
            "v_lavado": self.spn_v_lavado,
            "margen_autocompensante": self.spn_margen_pc,
            "reajustar_consignas": self.chk_reajustar_consignas,
            "proteccion_ariete": self.cmb_proteccion_ariete,
            "presion_min_transitorio": self.spn_p_min_transitorio,
            "subunidades_cierran": self.chk_subunidades_cierran,
            "presion_cierre_subunidad": self.spn_p_cierre_subunidad,
            "inercia_grupo": self.spn_inercia_grupo,
            "valvulas_alivio": self.txt_alivios,
            "moneda": self.txt_moneda,
            "tarifa_energia": self.spn_tarifa,
            "horas_riego_dia": self.spn_horas_dia,
            "dias_riego_anio": self.spn_dias_anio,
            "tasa_interes": self.spn_tasa,
            "vida_util": self.spn_vida,
            "perdidas_locales": self.chk_locales,
            "perdidas_locales_pct": self.spn_locales,
            "perdidas_locales_lat_pct": self.spn_locales_lat,
            "longitud_fija": self.spn_longitud_fija,
            "tuberia_digitalizacion_qgis": self.chk_digitalizacion_qgis,
            "lado_sector": self.spn_lado_sector,
            "azimut_sector": self.chk_azimut_sector,
            "paso_azimut_sector": self.spn_paso_azimut_sector,
            "retiro_borde": self.spn_retiro,
            "lateral_emisor": self.cmb_emisor,
            "lateral_separacion": self.spn_sep_emisor,
            "lateral_primero_mitad": self.chk_primero_mitad,
            "lateral_agrupar": self.spn_agrupar,
            "lateral_modelo": self.cmb_modelo_lateral,
            "lateral_material": self.cmb_mat_lateral,
            "lateral_pn": self.cmb_pn_lateral,
            "lateral_diametro": self.cmb_diam_lateral,
            "porta_separacion": self.spn_sep_lateral,
            "porta_laterales_por_linea": self.spn_lat_por_linea,
            "porta_entre_laterales": self.spn_entre_laterales,
            "porta_lados": self.cmb_lados,
            "porta_largo_lateral": self.spn_largo_lateral,
            "porta_generar_laterales": self.chk_generar_laterales,
            "porta_material": self.cmb_mat_porta,
            "porta_pn": self.cmb_pn_porta,
            "porta_telescopico": self.chk_telescopico,
            "porta_max_diametros": self.spn_max_diam,
            "porta_carga_admisible": self.spn_dh_adm,
            "tuberia_tipo": self.cmb_tipo_tuberia,
            "tuberia_material": self.cmb_mat_tuberia,
            "tuberia_pn": self.cmb_pn_tuberia,
            "tuberia_diametro": self.cmb_diam_tuberia,
            "bomba_nombre": self.txt_nombre_bomba,
            "bomba_modo": self.cmb_modo_bomba,
            "bomba_caudal": self.spn_q_bomba,
            "bomba_altura": self.spn_h_bomba,
            "bomba_puntos": self.txt_puntos_bomba,
            "bomba_velocidad": self.spn_vel_bomba,
            "bomba_variador": self.chk_variador,
            "frecuencia_red": self.cmb_frecuencia,
            "bomba_eficiencia": self.spn_efic_bomba,
            "bomba_nivel": self.spn_prof_nivel,
            "adt_nivel_dinamico": self.spn_nivel_dinamico,
            "adt_hf_succion": self.spn_hf_succion,
            "succion_modo": self.cmb_modo_succion,
            "succion_di": self.spn_suc_di,
            "succion_largo": self.spn_suc_largo,
            "succion_material": self.cmb_suc_material,
            "succion_valvula_pie": self.chk_suc_pie,
            "succion_codos": self.spn_suc_codos,
            "succion_reduccion": self.chk_suc_reduccion,
            "succion_compuerta": self.chk_suc_compuerta,
            "succion_eje": self.spn_suc_eje,
            "succion_temperatura": self.spn_suc_temp,
            "adt_hf_impulsion": self.spn_hf_impulsion,
            "adt_eficiencia_bomba": self.spn_ef_bomba,
            "adt_eficiencia_motor": self.spn_ef_motor,
            "adt_margen": self.spn_margen,
            "adt_margen_modo": self.cmb_margen_modo,
            "cabezal_arena": self.chk_arena,
            "cabezal_malla": self.chk_malla,
            "cabezal_hidrociclon": self.chk_hidrociclon,
            "cabezal_fertirriego": self.chk_fertirriego,
            "cabezal_valvulas": self.chk_valvulas_cabezal,
            "cabezal_medidor": self.chk_medidor,
            "cabezal_fertirriego_tipo": self.cmb_fertirriego,
            "cabezal_fertirriego_perdida": self.spn_fertirriego,
            "cabezal_venturi": self.spn_venturi,
            "sector_seguir_borde": self.chk_seguir_borde,
            "sector_sin_solapes": self.chk_sin_solapes,
            "ventosas_tolerancia": self.spn_ven_tolerancia,
            "ventosas_pendiente": self.spn_ven_pendiente,
            "ventosas_distancia": self.spn_ven_distancia,
            "ventosas_separacion": self.spn_ven_separacion,
            **{f"cabezal_{clave}_{parte}": w
               for clave, (_c, limpio, q_ref, lavado, _n) in self._equipos_cabezal.items()
               for parte, w in (("limpio", limpio), ("q_ref", q_ref), ("lavado", lavado))},
        }

    def _vigilar_cambios(self):
        for w in self._persistentes.values():
            if isinstance(w, QCheckBox):
                w.toggled.connect(self._avisar_cambio)
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                w.valueChanged.connect(self._avisar_cambio)
            elif isinstance(w, QLineEdit):
                w.textChanged.connect(self._avisar_cambio)
            elif isinstance(w, QComboBox):
                w.currentIndexChanged.connect(self._avisar_cambio)
        self.cmb_dem.currentIndexChanged.connect(self._avisar_cambio)

    def _avisar_cambio(self, *_a):
        if not self._aplicando_estado:
            self.estadoCambiado.emit()

    @staticmethod
    def _clave_combo(dato, texto: str) -> dict:
        """Cómo reconocer una opción al volver a abrir el proyecto.

        Los datos simples (texto, número, enumerado) se guardan tal cual; un
        emisor, por su nombre; lo demás (un diámetro del catálogo), por el
        texto que se ve, que es lo que lo distingue.
        """
        from enum import Enum

        if isinstance(dato, Enum):
            return {"v": dato.value}
        if dato is None:
            # los desplegables de material no llevan dato: sin el texto, todas
            # las opciones darían la misma clave y al reponer se elegía la
            # primera («PE riego» para la conducción y el portalateral)
            return {"v": None, "t": texto}
        if isinstance(dato, (bool, int, float, str)):
            return {"v": dato}
        nombre = getattr(dato, "nombre", None)
        if isinstance(nombre, str) and nombre:
            return {"n": nombre, "t": texto}
        return {"t": texto}

    def _leer_control(self, w):
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            return w.value()
        if isinstance(w, QLineEdit):
            return w.text()
        if isinstance(w, QComboBox):
            return self._clave_combo(w.currentData(), w.currentText())
        return None

    def _poner_control(self, w, valor) -> bool:
        """Pone el valor si es del tipo que toca. Devuelve si lo puso."""
        if isinstance(w, QCheckBox) and isinstance(valor, bool):
            w.setChecked(valor)
            return True
        if isinstance(w, QSpinBox) and isinstance(valor, (int, float)) and not isinstance(valor, bool):
            w.setValue(int(round(valor)))
            return True
        if isinstance(w, QDoubleSpinBox) and isinstance(valor, (int, float)) and not isinstance(valor, bool):
            w.setValue(float(valor))
            return True
        if isinstance(w, QLineEdit) and isinstance(valor, str):
            w.setText(valor)
            return True
        if isinstance(w, QComboBox) and isinstance(valor, dict):
            indice = self._buscar_en_combo(w, valor)
            if indice >= 0:
                w.setCurrentIndex(indice)
                return True
        return False

    def _buscar_en_combo(self, w: QComboBox, clave: dict) -> int:
        candidatos = [
            self._clave_combo(w.itemData(i), w.itemText(i)) for i in range(w.count())
        ]
        for i, c in enumerate(candidatos):
            if c == clave:
                return i
        if clave == {"v": None}:
            # guardado por la 0.24 a 0.27, sin el texto: solo vale si no hay duda
            vacios = [i for i, c in enumerate(candidatos) if c.get("v", 0) is None]
            return vacios[0] if len(vacios) == 1 else -1
        # un emisor renombrado en la etiqueta sigue encontrándose por su nombre
        if "n" in clave:
            for i, c in enumerate(candidatos):
                if c.get("n") == clave["n"]:
                    return i
        if "v" in clave and isinstance(clave["v"], (int, float)):
            for i, c in enumerate(candidatos):
                v = c.get("v")
                if isinstance(v, (int, float)) and abs(v - clave["v"]) < 1e-9:
                    return i
        return -1

    def estado(self) -> dict:
        """Todo lo del panel que pertenece al diseño, en tipos de JSON."""
        from ..core import estado as est

        controles = {}
        for clave, w in self._persistentes.items():
            if vivo(w):
                controles[clave] = self._leer_control(w)
        salida = {"controles": controles}
        capa = self.dem_seleccionado()
        salida["dem"] = capa.id() if capa is not None else None
        # los catálogos solo si no son los de fábrica: un proyecto que los
        # cargó de un archivo tiene que seguir teniéndolos aunque el archivo
        # no viaje con él
        if self.catalogo_tuberias.to_json() != catalogo_por_defecto().to_json():
            salida["catalogo_tuberias"] = self.catalogo_tuberias.to_json()
        if self.catalogo_emisores.to_json() != catalogo_emisores_por_defecto().to_json():
            salida["catalogo_emisores"] = self.catalogo_emisores.to_json()
        ficha = getattr(self, "_curva_ficha", None)
        if ficha is not None:
            salida["curva_ficha"] = est.a_dict(ficha.to_dict())
        return salida

    def aplicar_estado(self, datos: dict) -> list:
        """Repone el panel desde `estado()`. Devuelve los avisos de lo que no
        se pudo poner (un diámetro que ya no está en el catálogo, por ejemplo).

        Sin señales hacia el plugin mientras dura: reponer no es cambiar.
        """
        avisos = []
        if not isinstance(datos, dict):
            return avisos
        self._aplicando_estado = True
        try:
            self._aplicar_catalogos(datos, avisos)
            controles = dict(datos.get("controles") or {})
            # un proyecto de antes de la 0.82.12 tenía el margen en metros
            if "adt_margen" in controles and "adt_margen_modo" not in controles:
                controles["adt_margen_modo"] = {"v": "m"}
            for clave, w in self._persistentes.items():
                if clave not in controles or not vivo(w):
                    continue
                if not self._poner_control(w, controles[clave]) and controles[clave] != {"v": None}:
                    avisos.append(tr("No se pudo reponer «{clave}» del proyecto.").format(clave=clave))
            self._aplicar_curva_ficha(datos.get("curva_ficha"))
            self._aplicar_dem(datos.get("dem"))
            self._al_cambiar_modo_bomba()
            self._al_cambiar_modo_margen()
        finally:
            self._aplicando_estado = False
        return avisos

    def restaurar_por_omision(self):
        """Lo de un proyecto nuevo: se usa al cerrar el proyecto."""
        self.aplicar_estado(self._estado_inicial)

    def _aplicar_catalogos(self, datos: dict, avisos: list):
        tuberias = catalogo_por_defecto()
        emisores = catalogo_emisores_por_defecto()
        try:
            if datos.get("catalogo_tuberias"):
                tuberias = CatalogoTuberias.from_json(datos["catalogo_tuberias"])
        except Exception:  # noqa: BLE001
            avisos.append(tr("El catálogo de tuberías guardado en el proyecto no se pudo leer."))
        try:
            if datos.get("catalogo_emisores"):
                emisores = CatalogoEmisores.from_json(datos["catalogo_emisores"])
        except Exception:  # noqa: BLE001
            avisos.append(tr("El catálogo de emisores guardado en el proyecto no se pudo leer."))
        if tuberias.to_json() != self.catalogo_tuberias.to_json():
            self.catalogo_tuberias = tuberias
            self._recargar_combos_de_catalogo()
        if emisores.to_json() != self.catalogo_emisores.to_json():
            self.catalogo_emisores = emisores
            self._recargar_emisores()

    def _recargar_combos_conservando(self):
        """Recarga los combos de tubería sin perder el material ni la clase elegidos.

        Los precios cambian los objetos Tuberia que llevan los combos, pero no
        lo que el usuario eligió: recargar a secas volvería a «PE riego» y PVC.
        """
        grupos = (
            (self.cmb_mat_lateral, self.cmb_pn_lateral, self.cmb_diam_lateral),
            (self.cmb_mat_porta, self.cmb_pn_porta, None),
            (self.cmb_mat_tuberia, self.cmb_pn_tuberia, self.cmb_diam_tuberia),
        )
        antes = [tuple(c.currentText() if c is not None else None for c in g) for g in grupos]
        self._recargar_combos_de_catalogo()
        for g, textos in zip(grupos, antes):
            for combo, texto in zip(g, textos):
                if combo is None or texto is None:
                    continue
                i = combo.findText(texto)
                if i >= 0:
                    combo.setCurrentIndex(i)

    def _recargar_combos_de_catalogo(self):
        """Materiales, presiones y diámetros de las tres tuberías del panel."""
        for mat, pn, diam, preferido in (
            (self.cmb_mat_lateral, self.cmb_pn_lateral, self.cmb_diam_lateral, "PE riego"),
            (self.cmb_mat_porta, self.cmb_pn_porta, None, "PVC"),
            (self.cmb_mat_tuberia, self.cmb_pn_tuberia, self.cmb_diam_tuberia, "PVC"),
        ):
            self._recargar_materiales(mat, preferido)
            self._recargar_presiones(pn, mat.currentText())
            if diam is not None:
                self._recargar_diametros(diam, mat.currentText(), pn.currentData())

    def _aplicar_curva_ficha(self, datos):
        self._curva_ficha = None
        if isinstance(datos, dict):
            try:
                self._curva_ficha = CurvaBomba.from_dict(datos)
            except (TypeError, ValueError):
                self._curva_ficha = None

    def _aplicar_dem(self, identificador):
        self.recargar_dem()
        if not identificador or not vivo(self.cmb_dem):
            self.cmb_dem.setCurrentIndex(0)
            return
        for i in range(self.cmb_dem.count()):
            capa = self.cmb_dem.itemData(i)
            if capa is not None and vivo(capa) and capa.id() == identificador:
                self.cmb_dem.setCurrentIndex(i)
                return

    # ------------------------------------------------------------------
    # salida
    # ------------------------------------------------------------------

    def mensaje(self, texto: str, nivel: str = "info", barra: bool = True):
        if not vivo(self.log):
            return
        if barra and not getattr(self, "_sin_barra", False):
            self._a_la_barra(texto, nivel)
        color = estilo.color({"info": "texto", "aviso": "aviso", "error": "error", "ok": "ok"}[nivel])
        if self.enlazar is not None:
            try:
                texto = self.enlazar(texto)
            except Exception:  # noqa: BLE001  un mensaje nunca se pierde por esto
                silenciado()
                pass
        self.log.append(f'<span style="color:{color}">{texto}</span>')
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

        if vivo(self.caja_log) and self.caja_log.isHidden():
            if nivel == "error":
                # un error no se puede perder detrás de un panel plegado
                self.alternar_mensajes(True)
            else:
                self._sin_leer += 1
                self._actualizar_boton_log()

    def _al_pulsar_enlace(self, url):
        texto = url.toString()
        if texto.startswith("agroft:"):
            partes = texto.split(":", 2)
            if len(partes) == 3:
                tipo, ident = partes[1], partes[2]
                self.irA.emit((ident,) if tipo == "n" else (), (ident,) if tipo == "t" else ())
            return
        from qgis.PyQt.QtGui import QDesktopServices

        QDesktopServices.openUrl(url)

    def mensajes(self, lista, nivel: str = "aviso"):
        lista = [m for m in lista if m]
        self._sin_barra = True
        try:
            for m in lista:
                self.mensaje(m, nivel)
        finally:
            self._sin_barra = False
        if lista:
            # a la barra de QGIS va el primero, con la cuenta del resto: veinte
            # avisos seguidos taparían el mapa
            resto = len(lista) - 1
            primero = lista[0] + (tr(" (y {resto} más en Mensajes)").format(resto=resto) if resto else "")
            self._a_la_barra(primero, nivel)

    #: Segundos que se queda cada aviso en la barra de mensajes de QGIS.
    DURACION_BARRA = {"error": 10, "aviso": 7}

    def _a_la_barra(self, texto: str, nivel: str) -> None:
        """Los errores, y los avisos con el panel oculto, a la barra de QGIS.

        El panel de Mensajes puede estar plegado, o el panel entero detrás del
        de Resultados o cerrado: un «No encontré las capas de la red» se perdía
        y la herramienta parecía no hacer nada. La barra amarilla de QGIS, sobre
        el mapa, se ve siempre.
        """
        if nivel not in self.DURACION_BARRA:
            return
        if nivel == "aviso" and self.isVisible() and vivo(self.caja_log) \
                and not self.caja_log.isHidden():
            return
        barra = None
        try:
            barra = self.iface.messageBar()
        except (AttributeError, RuntimeError):
            return
        if barra is None:
            return
        import html as html_mod
        import re

        plano = html_mod.unescape(re.sub(r"<[^>]+>", "", str(texto))).strip()
        if len(plano) > 300:
            plano = plano[:297] + "…"
        try:
            from qgis.core import Qgis

            nombre = "Critical" if nivel == "error" else "Warning"
            nivel_qgis = getattr(Qgis, nombre, None)
            if nivel_qgis is None:
                nivel_qgis = getattr(getattr(Qgis, "MessageLevel", None), nombre, None)
            if nivel_qgis is None:
                nivel_qgis = 2 if nivel == "error" else 1
            barra.pushMessage(tr("AGROFT Riego"), plano, nivel_qgis, self.DURACION_BARRA[nivel])
        except Exception:  # noqa: BLE001  la barra es un extra: el mensaje ya está en el panel
            silenciado()
            pass

    def mostrar_resumen(self, html: str, destino: str = "resumen", traer: bool = True):
        """Un informe en HTML, en la pestaña `destino` del panel Resultados."""
        if not vivo(self.dock_resultados):
            return
        self.dock_resultados.mostrar_html(html, destino, traer)

    def mostrar_adt(self, texto: str):
        if not vivo(self.dock_resultados):
            return
        self.dock_resultados.mostrar_texto_adt(texto)

