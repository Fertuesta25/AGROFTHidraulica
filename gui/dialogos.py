"""Diálogos del plugin: emisores por subunidad, longitud, repetición y revisión.

Son ventanas cortas y casi sin estado: recogen lo que el usuario quiere hacer y
lo devuelven. Todo el trabajo sobre las capas lo hacen `gis.edicion` y
`gis.topologia`, para que la lógica sea probable sin abrir una ventana.
"""

from __future__ import annotations

from ..core.registro import silenciado
from .estilo import filas_alternas

from typing import Optional, Sequence, Tuple

from qgis.PyQt.QtCore import Qt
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
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from ..compat import buscar_enum, vivo
from ..gis import edicion as edicion_mod
from . import estilo
from ..core.i18n import tr

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")
_MARCADO = buscar_enum(Qt, "Checked")
_SIN_MARCAR = buscar_enum(Qt, "Unchecked")
_ROL_USUARIO = buscar_enum(Qt, "UserRole") or 256


def _spin(minimo, maximo, valor, paso=1.0, dec=2, sufijo=""):
    w = QDoubleSpinBox()
    w.setRange(minimo, maximo)
    w.setValue(valor)
    w.setSingleStep(paso)
    w.setDecimals(dec)
    if sufijo:
        w.setSuffix(f" {sufijo}")
    return w


#: Tipos de riego y el tipo de emisor del catálogo que les corresponde.
TIPOS_RIEGO = (
    ("gotero", "Goteo"),
    ("microaspersor", "Microaspersión"),
    ("aspersor", "Aspersión"),
)


def _ficha(e) -> str:
    """Los datos del emisor en una línea, para ver qué se va a poner."""
    if e is None:
        return ""
    partes = [f"{e.q_nom_lh:g} L/h a {e.p_nom_mca:g} m"]
    if e.p_min_mca or e.p_max_mca:
        partes.append(tr("trabaja de {e_p_min_mca:g} a {e_p_max_mca:g} m").format(e_p_min_mca=e.p_min_mca, e_p_max_mca=e.p_max_mca))
    partes.append("autocompensante" if e.autocompensante else f"x = {e.x:.2f}")
    if getattr(e, "radio_m", 0) > 0:
        partes.append(tr("radio mojado {e_radio_m:g} m").format(e_radio_m=e.radio_m))
    if getattr(e, "tiene_curva", False):
        partes.append(tr("con curva del fabricante"))
    return " · ".join(partes)


class DialogoEmisores(QDialog):
    """Configurar los emisores de lo ya dibujado según el tipo de riego.

    Se elige el tipo de riego (goteo, microaspersión o aspersión), que filtra
    los modelos del catálogo, el modelo o solo el caudal, y a qué se aplica:
    una o varias subunidades (marcadas en la lista o las seleccionadas en el
    mapa), los emisores seleccionados en el mapa o todo el proyecto.
    """

    TODA_LA_RED = "__toda__"
    SELECCION = "__seleccion__"

    def __init__(self, padre, emisores, sectores: Sequence[Tuple[int, str]], contar,
                 seleccionadas: Sequence[int] = (), tipos=None):
        super().__init__(padre)
        self.setWindowTitle(tr("Configurar emisores"))
        self.setMinimumWidth(540)
        self._contar = contar
        self._tipos = tipos
        self._emisores = list(emisores)

        v = QVBoxLayout(self)

        # --- qué emisor ------------------------------------------------
        g = QGroupBox(tr("Emisor"))
        fg = QFormLayout(g)
        self.cmb_tipo = QComboBox()
        for clave, nombre in TIPOS_RIEGO:
            n = sum(1 for e in self._emisores if e.tipo == clave)
            self.cmb_tipo.addItem(f"{nombre} ({n} modelos)", clave)
        fg.addRow(tr("Tipo de riego:"), self.cmb_tipo)

        self.rb_modelo = QRadioButton(tr("Modelo del catálogo"))
        self.rb_modelo.setChecked(True)
        fg.addRow(self.rb_modelo)
        self.cmb_emisor = QComboBox()
        fg.addRow(tr("Emisor:"), self.cmb_emisor)
        self.lbl_ficha = QLabel()
        self.lbl_ficha.setWordWrap(True)
        self.lbl_ficha.setStyleSheet(estilo.css("secundario"))
        fg.addRow("", self.lbl_ficha)

        self.rb_caudal = QRadioButton(tr("Solo el caudal nominal"))
        self.rb_caudal.setToolTip(
            tr("Conserva el modelo y escala su curva q = k·H^x en proporción: es el "
            "mismo emisor con otra boquilla.")
        )
        fg.addRow(self.rb_caudal)
        self.spn_caudal = _spin(0.1, 100000.0, 4.0, 0.5, 3, "L/h")
        fg.addRow(tr("Caudal por emisor:"), self.spn_caudal)
        v.addWidget(g)

        # --- a qué se aplica -------------------------------------------
        g2 = QGroupBox(tr("Aplicar a"))
        v2 = QVBoxLayout(g2)
        self.rb_subunidades = QRadioButton(tr("Subunidades marcadas"))
        v2.addWidget(self.rb_subunidades)
        self.lst_subunidades = QListWidget()
        self.lst_subunidades.setMinimumHeight(110)
        self.lst_subunidades.setMaximumHeight(170)
        marcable = buscar_enum(Qt, "ItemIsUserCheckable")
        marcadas = set(int(x) for x in seleccionadas)
        for fid, etiqueta in sectores:
            item = QListWidgetItem(etiqueta)
            item.setData(_ROL_USUARIO, int(fid))
            if marcable is not None:
                item.setFlags(item.flags() | marcable)
            item.setCheckState(_MARCADO if int(fid) in marcadas else _SIN_MARCAR)
            self.lst_subunidades.addItem(item)
        if sectores and not marcadas:
            self.lst_subunidades.item(0).setCheckState(_MARCADO)
        v2.addWidget(self.lst_subunidades)
        fila = QHBoxLayout()
        for texto, accion in (("Todas", lambda: self._marcar(True)),
                              ("Ninguna", lambda: self._marcar(False))):
            b = QPushButton(texto)
            b.clicked.connect(accion)
            fila.addWidget(b)
        self.btn_mapa = QPushButton(tr("Las seleccionadas en el mapa"))
        self.btn_mapa.setToolTip(tr("Marca las subunidades seleccionadas en la capa de "
                                 "subunidades de riego."))
        self.btn_mapa.setEnabled(bool(marcadas))
        self.btn_mapa.clicked.connect(lambda: self._marcar_ids(marcadas))
        fila.addWidget(self.btn_mapa)
        fila.addStretch(1)
        v2.addLayout(fila)
        self.rb_seleccion = QRadioButton(tr("Emisores seleccionados en el mapa"))
        v2.addWidget(self.rb_seleccion)
        self.rb_todo = QRadioButton(tr("Todo el proyecto"))
        v2.addWidget(self.rb_todo)
        if sectores:
            self.rb_subunidades.setChecked(True)
        else:
            self.rb_subunidades.setEnabled(False)
            self.lst_subunidades.setEnabled(False)
            self.rb_todo.setChecked(True)
        v.addWidget(g2)

        self.lbl_cuenta = QLabel()
        self.lbl_cuenta.setWordWrap(True)
        v.addWidget(self.lbl_cuenta)
        nota = QLabel(tr("Cambia el modelo (o el caudal) de los emisores ya dibujados; no "
                      "mueve ni redibuja nada. Si el nuevo tipo pide otra separación "
                      "o trazado, vuelva a dibujar los laterales. Ctrl+Z lo deshace."))
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        v.addWidget(nota)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        v.addWidget(botones)
        self._botones = botones

        for rb in (self.rb_modelo, self.rb_caudal, self.rb_subunidades, self.rb_seleccion,
                   self.rb_todo):
            rb.toggled.connect(self._refrescar)
        self.cmb_tipo.currentIndexChanged.connect(self._al_cambiar_tipo)
        self.cmb_emisor.currentIndexChanged.connect(self._refrescar)
        self.lst_subunidades.itemChanged.connect(self._refrescar)

        # el tipo de riego de partida: el de los emisores que ya hay ahí
        self._elegir_tipo_actual()
        self._al_cambiar_tipo()
        self.adjustSize()

    # --- interacción ---------------------------------------------------

    def _marcar(self, si: bool):
        self.lst_subunidades.blockSignals(True)
        for i in range(self.lst_subunidades.count()):
            self.lst_subunidades.item(i).setCheckState(_MARCADO if si else _SIN_MARCAR)
        self.lst_subunidades.blockSignals(False)
        self.rb_subunidades.setChecked(True)
        self._refrescar()

    def _marcar_ids(self, ids):
        self.lst_subunidades.blockSignals(True)
        for i in range(self.lst_subunidades.count()):
            item = self.lst_subunidades.item(i)
            item.setCheckState(_MARCADO if item.data(_ROL_USUARIO) in ids else _SIN_MARCAR)
        self.lst_subunidades.blockSignals(False)
        self.rb_subunidades.setChecked(True)
        self._refrescar()

    def _elegir_tipo_actual(self):
        if self._tipos is None:
            return
        try:
            cuenta = self._tipos(self.ambito()) or {}
        except Exception:  # noqa: BLE001
            silenciado()
            return
        cuenta = {k: n for k, n in cuenta.items() if k in dict(TIPOS_RIEGO)}
        if cuenta:
            tipo = max(cuenta, key=cuenta.get)
            i = self.cmb_tipo.findData(tipo)
            if i >= 0:
                self.cmb_tipo.setCurrentIndex(i)

    def _al_cambiar_tipo(self, *_a):
        if not vivo(self.cmb_emisor):
            return
        tipo = self.cmb_tipo.currentData()
        anterior = self.cmb_emisor.currentData()
        self.cmb_emisor.blockSignals(True)
        self.cmb_emisor.clear()
        for e in self._emisores:
            if e.tipo == tipo:
                self.cmb_emisor.addItem(e.etiqueta(), e)
        if anterior is not None:
            for i in range(self.cmb_emisor.count()):
                if self.cmb_emisor.itemData(i).nombre == anterior.nombre:
                    self.cmb_emisor.setCurrentIndex(i)
        self.cmb_emisor.blockSignals(False)
        primero = self.cmb_emisor.itemData(0)
        if primero is not None and self.rb_caudal.isChecked() is False:
            self.spn_caudal.setValue(primero.q_nom_lh)
        self._refrescar()

    def _refrescar(self, *_a):
        if not vivo(self.cmb_emisor):
            return
        modelo = self.rb_modelo.isChecked()
        self.cmb_tipo.setEnabled(modelo)
        self.cmb_emisor.setEnabled(modelo)
        self.lbl_ficha.setText(_ficha(self.cmb_emisor.currentData()) if modelo else "")
        self.spn_caudal.setEnabled(not modelo)
        self.lst_subunidades.setEnabled(self.rb_subunidades.isChecked())
        try:
            n = self._contar(self.ambito())
        except Exception:  # noqa: BLE001
            n = None
        boton = self._botones.button(BOTON_OK)
        sin_modelo = modelo and self.cmb_emisor.currentData() is None
        if n is None:
            self.lbl_cuenta.setText("")
            if boton is not None:
                boton.setEnabled(not sin_modelo)
            return
        texto = (tr("<b>{n}</b> nodo(s) emisor recibirán el cambio.").format(n=n) if n else
                 tr("<span style=\"color:{estilo_color_aviso}\">No hay emisores ahí.</span>").format(estilo_color_aviso=estilo.color("aviso")))
        if n and modelo and self._tipos is not None:
            try:
                cuenta = self._tipos(self.ambito()) or {}
            except Exception:  # noqa: BLE001
                cuenta = {}
            tipo = self.cmb_tipo.currentData()
            otros = {k: c for k, c in cuenta.items() if k != tipo}
            if otros:
                nombres = dict(TIPOS_RIEGO)
                lista = " y ".join(f"{c} de {nombres.get(k, k).lower()}"
                                   for k, c in otros.items())
                texto += (tr("<br><span style=\"color:{estilo_color_aviso}\">Cambia el tipo de riego: {lista} pasan a {nombres_get_tipo_t}. Se cambia el emisor, no la separación ni el trazado de los laterales.</span>").format(estilo_color_aviso=estilo.color("aviso"), lista=lista, nombres_get_tipo_t=nombres.get(tipo, tipo).lower()))
        if sin_modelo:
            texto += (tr("<br><span style=\"color:{estilo_color_aviso}\">El catálogo no tiene emisores de este tipo.</span>").format(estilo_color_aviso=estilo.color("aviso")))
        self.lbl_cuenta.setText(texto)
        if boton is not None:
            boton.setEnabled(bool(n) and not sin_modelo)

    # --- lo que el diálogo devuelve ------------------------------------

    def subunidades_marcadas(self):
        return [self.lst_subunidades.item(i).data(_ROL_USUARIO)
                for i in range(self.lst_subunidades.count())
                if self.lst_subunidades.item(i).checkState() == _MARCADO]

    def ambito(self):
        """Una subunidad (su fid), varias (tupla de fid), SELECCION o TODA_LA_RED."""
        if self.rb_seleccion.isChecked():
            return self.SELECCION
        if self.rb_todo.isChecked():
            return self.TODA_LA_RED
        marcadas = self.subunidades_marcadas()
        return marcadas[0] if len(marcadas) == 1 else tuple(marcadas)

    def emisor(self):
        return self.cmb_emisor.currentData() if self.rb_modelo.isChecked() else None

    def caudal(self) -> Optional[float]:
        return None if self.rb_modelo.isChecked() else self.spn_caudal.value()


class DialogoLongitud(QDialog):
    """Ajustar la longitud de una cadena de tramos."""

    def __init__(
        self,
        padre,
        actual: float,
        n_tramos: int,
        es_lateral: bool,
        hoja: bool,
        hay_tramo_arriba: bool = True,
    ):
        super().__init__(padre)
        self.setWindowTitle(tr("Ajustar la longitud del tramo"))
        self.setMinimumWidth(470)

        v = QVBoxLayout(self)
        cabecera = QLabel(
            tr("Seleccionados <b>{n_tramos}</b> tramo(s), que miden hoy <b>{actual:.2f} m</b>.").format(n_tramos=n_tramos, actual=actual)
        )
        cabecera.setWordWrap(True)
        v.addWidget(cabecera)

        f = QFormLayout()
        self.spn_longitud = _spin(0.01, 100000.0, round(actual, 2), 1.0, 2, "m")
        f.addRow(tr("Longitud nueva:"), self.spn_longitud)
        v.addLayout(f)

        # --- por qué extremo se ancla -------------------------------------
        #
        # Estirar es escalar por el propio eje: uno de los dos extremos se
        # queda fijo y el otro se mueve. Cuál de los dos decide qué parte de la
        # red se desplaza, y en campo hacen falta las dos.
        g_ancla = QGroupBox(tr("Al estirar, ¿qué extremo se queda quieto?"))
        va = QVBoxLayout(g_ancla)
        self._anclas = []
        opciones = (
            (
                edicion_mod.Anclaje.ARRIBA,
                "El de aguas arriba — se mueve el final",
                "El arranque no se toca y el final avanza o retrocede, "
                "arrastrando en bloque lo que cuelga de él.\n\n"
                "Es lo natural cuando el tramo sale de un sitio fijo —una "
                "salida del portalateral, un hidrante— y lo que sobra o falta "
                "está en la punta.",
                True,
            ),
            (
                edicion_mod.Anclaje.ABAJO_BLOQUE,
                "El final — mover la red hacia la fuente",
                "El final se queda donde está y se mueve el arranque, y con él "
                "toda la red hacia la fuente.\n\n"
                "Es el reflejo exacto de la primera opción: ninguna tubería "
                "cambia de longitud sin haberla pedido. A cambio, la fuente o "
                "el bombeo se desplazan en el mapa.",
                True,
            ),
            (
                edicion_mod.Anclaje.ABAJO_ABSORBE,
                "El final — que la tubería de arriba absorba",
                "El final se queda, se mueve el arranque y la tubería que hay "
                "justo por encima se estira o se acorta para seguirlo.\n\n"
                "No se mueve nada más: la fuente, el portalateral y los demás "
                "laterales quedan donde están. El precio es que cambia de "
                "longitud una tubería que usted no seleccionó; el mensaje dirá "
                "cuál y cuánto.",
                hay_tramo_arriba,
            ),
        )
        for i, (modo, titulo, ayuda, activa) in enumerate(opciones):
            radio = QRadioButton(titulo)
            radio.setToolTip(ayuda)
            radio.setChecked(i == 0)
            radio.setEnabled(activa)
            if not activa:
                radio.setToolTip(
                    tr("El extremo de aguas arriba es la fuente: no hay ninguna "
                    "tubería por encima que pueda absorber el cambio.")
                )
            radio.modo = modo
            self._anclas.append(radio)
            va.addWidget(radio)
        v.addWidget(g_ancla)

        self.chk_rehacer = QCheckBox(tr("Rehacer los emisores con la separación actual"))
        self.chk_rehacer.setChecked(es_lateral and hoja)
        self.chk_rehacer.setEnabled(es_lateral and hoja)
        if not es_lateral:
            self.chk_rehacer.setToolTip(tr("Solo se aplica a los laterales de riego."))
        elif not hoja:
            self.chk_rehacer.setToolTip(
                tr("Del extremo de este lateral cuelga más red: rehacerlo la dejaría "
                "suelta. Seleccione el lateral hasta su final.")
            )
        v.addWidget(self.chk_rehacer)

        aviso = QLabel(
            tr("El tramo se estira o se acorta por su propio eje, así que conserva su "
            "trazado aunque tenga quiebres. Rehacer los emisores borra los actuales "
            "y los vuelve a repartir sobre la traza nueva.")
        )
        aviso.setWordWrap(True)
        aviso.setStyleSheet(estilo.css("secundario"))
        v.addWidget(aviso)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        v.addWidget(botones)

    def longitud(self) -> float:
        return self.spn_longitud.value()

    def anclaje(self):
        for radio in self._anclas:
            if radio.isChecked() and radio.isEnabled():
                return radio.modo
        return edicion_mod.Anclaje.ARRIBA

    def rehacer(self) -> bool:
        return self.chk_rehacer.isChecked() and self.chk_rehacer.isEnabled()


class DialogoRepetir(QDialog):
    """Repetir un lateral N veces a lo largo del portalateral.

    La cuenta de emisores y el ancho total se recalculan mientras se escribe:
    es la forma de darse cuenta antes de aceptar de que 40 laterales a 6 m son
    240 m y la parcela mide 180.
    """

    def __init__(
        self,
        padre,
        n_tramos: int,
        largo: float,
        emisores: int,
        separacion: float = 5.0,
        hay_sector: bool = False,
        retiro: float = 0.0,
    ):
        super().__init__(padre)
        self.setWindowTitle(tr("Repetir el lateral"))
        self.setMinimumWidth(440)

        v = QVBoxLayout(self)
        cabecera = QLabel(
            tr("El lateral seleccionado tiene <b>{n_tramos}</b> tramo(s), <b>{largo:.1f} m</b> y <b>{emisores}</b> emisor(es).").format(n_tramos=n_tramos, largo=largo, emisores=emisores)
        )
        cabecera.setWordWrap(True)
        v.addWidget(cabecera)

        f = QFormLayout()
        self.spn_copias = QSpinBox()
        self.spn_copias.setRange(1, 500)
        self.spn_copias.setValue(4)
        self.spn_copias.valueChanged.connect(self._refrescar)
        f.addRow(tr("Copias:"), self.spn_copias)

        self.spn_sep = _spin(0.05, 1000.0, separacion, 0.5, 2, "m")
        self.spn_sep.valueChanged.connect(self._refrescar)
        f.addRow(tr("Espaciamiento:"), self.spn_sep)

        self.cmb_sentido = QComboBox()
        self.cmb_sentido.addItem("Hacia aguas abajo del portalateral", 1.0)
        self.cmb_sentido.addItem("Hacia aguas arriba del portalateral", -1.0)
        f.addRow(tr("Sentido:"), self.cmb_sentido)
        v.addLayout(f)

        self.chk_sector = QCheckBox(tr("Recortar cada copia al lindero de la subunidad"))
        self.chk_sector.setChecked(hay_sector)
        self.chk_sector.setEnabled(hay_sector)
        if not hay_sector:
            self.chk_sector.setToolTip(
                tr("No hay ninguna subunidad que contenga el arranque del lateral.")
            )
        v.addWidget(self.chk_sector)

        self.spn_retiro = _spin(0.0, 100.0, retiro, 0.5, 2, "m")
        f2 = QFormLayout()
        f2.addRow(tr("Retiro del lindero:"), self.spn_retiro)
        v.addLayout(f2)

        self.lbl_cuenta = QLabel()
        self.lbl_cuenta.setWordWrap(True)
        v.addWidget(self.lbl_cuenta)

        aviso = QLabel(
            tr("Cada copia parte el portalateral en el punto que le toca y se cuelga "
            "del nodo nuevo: sin eso EPANET no vería la conexión.")
        )
        aviso.setWordWrap(True)
        aviso.setStyleSheet(estilo.css("secundario"))
        v.addWidget(aviso)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        v.addWidget(botones)

        self._emisores = emisores
        self._refrescar()

    def _refrescar(self, *_a):
        n, sep = self.spn_copias.value(), self.spn_sep.value()
        self.lbl_cuenta.setText(
            tr("Se crearán <b>{n}</b> laterales más, que ocupan <b>{n_sep:.1f} m</b> de portalateral y añaden <b>{n_self__emisores}</b> emisor(es).").format(n=n, n_sep=n * sep, n_self__emisores=n * self._emisores)
        )

    def copias(self) -> int:
        return self.spn_copias.value()

    def separacion(self) -> float:
        return self.spn_sep.value() * float(self.cmb_sentido.currentData())

    def recortar(self) -> bool:
        return self.chk_sector.isChecked() and self.chk_sector.isEnabled()

    def retiro(self) -> float:
        return self.spn_retiro.value()


class DialogoRevision(QDialog):
    """Lista de problemas de la red, cada uno con su botón para ir a verlo.

    Una red de riego con dos mil emisores no se revisa leyendo un informe: hay
    que poder saltar al elemento. Por eso cada fila lleva sus identificadores y
    el doble clic pide al plugin que la enseñe en el mapa.

    El detalle va debajo de la lista y no dentro de ella: metido como fila hija
    obliga al árbol a una barra de desplazamiento horizontal, y la columna con
    la cuenta de elementos se queda fuera de la vista.
    """

    def __init__(self, padre, problemas, resumen: str, al_ir=None):
        super().__init__(padre)
        self.setWindowTitle(tr("Verificar la red"))
        self.setMinimumSize(620, 400)
        self._al_ir = al_ir
        self._problemas = list(problemas)

        v = QVBoxLayout(self)
        cabecera = QLabel(f"<b>{resumen}</b>")
        cabecera.setWordWrap(True)
        v.addWidget(cabecera)

        self.arbol = QTreeWidget()
        self.arbol.setColumnCount(3)
        self.arbol.setHeaderLabels(["", tr("Problema"), tr("Elementos")])
        self.arbol.setRootIsDecorated(False)
        filas_alternas(self.arbol)
        self.arbol.itemDoubleClicked.connect(self._ir)
        self.arbol.currentItemChanged.connect(self._mostrar_detalle)
        for i, p in enumerate(self._problemas):
            fila = QTreeWidgetItem(
                [
                    "\u25a0" if p.bloquea else "\u25b2",
                    p.titulo,
                    str(len(p.nodos) + len(p.tramos) or ""),
                ]
            )
            fila.setData(0, 32, i)
            fila.setToolTip(1, p.detalle)
            self.arbol.addTopLevelItem(fila)
        self._ajustar_columnas()
        v.addWidget(self.arbol, 1)

        self.lbl_detalle = QLabel()
        self.lbl_detalle.setWordWrap(True)
        self.lbl_detalle.setMinimumHeight(64)
        self.lbl_detalle.setStyleSheet(
            "background:#f8fafc; border:1px solid #e2e8f0; padding:8px; color:#334155"
        )
        v.addWidget(self.lbl_detalle)

        pie = QLabel(
            tr("\u25a0 impide calcular \u00b7 \u25b2 aviso. Doble clic en un problema "
            "para seleccionar sus elementos y acercarse a ellos.")
        )
        pie.setWordWrap(True)
        pie.setStyleSheet(estilo.css("secundario"))
        v.addWidget(pie)

        fila_botones = QHBoxLayout()
        self.btn_ir = QPushButton(tr("Ir al problema"))
        self.btn_ir.clicked.connect(lambda: self._ir(self.arbol.currentItem(), 0))
        fila_botones.addWidget(self.btn_ir)
        fila_botones.addStretch(1)
        botones = QDialogButtonBox(BOTON_OK)
        botones.accepted.connect(self.accept)
        fila_botones.addWidget(botones)
        v.addLayout(fila_botones)

        if self._problemas:
            self.arbol.setCurrentItem(self.arbol.topLevelItem(0))

    def _ajustar_columnas(self):
        """La columna del título manda; las otras dos, lo justo."""
        cabeceras = self.arbol.header()
        try:
            cabeceras.setStretchLastSection(False)
            contenido = buscar_enum(type(cabeceras), "ResizeToContents")
            estirar = buscar_enum(type(cabeceras), "Stretch")
            if contenido is None or estirar is None:
                return
            cabeceras.setSectionResizeMode(0, contenido)
            cabeceras.setSectionResizeMode(1, estirar)
            cabeceras.setSectionResizeMode(2, contenido)
        except (AttributeError, TypeError):
            pass

    def _indice_de(self, item):
        if item is None:
            return None
        try:
            return int(item.data(0, 32))
        except (TypeError, ValueError):
            return None

    def _mostrar_detalle(self, item, _anterior=None):
        i = self._indice_de(item)
        self.lbl_detalle.setText("" if i is None else self._problemas[i].detalle)
        self.btn_ir.setEnabled(
            i is not None and bool(self._problemas[i].nodos or self._problemas[i].tramos)
        )

    def _ir(self, item, _columna=0):
        i = self._indice_de(item)
        if i is None or self._al_ir is None:
            return
        self._al_ir(self._problemas[i])
