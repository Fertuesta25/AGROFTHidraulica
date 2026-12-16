"""La ventana de «Dividir el fundo en subunidades»: qué manda el tamaño y hacia
dónde se corta.

Se abre con la línea de referencia ya dibujada y el fundo ya elegido, así que lo
único que queda por decir es cuánto y cómo. Las tres cosas que se preguntan
—criterio, sentido de los cortes y qué hacer con los retales— tienen respuesta
por omisión, de modo que se puede aceptar sin leer nada y salir algo razonable.

Enseña la cuenta antes de hacerla: «unas 12 subunidades de 0.67 ha» se recalcula
mientras se teclea. Dividir el fundo escribe doce polígonos; verlo antes de
aceptar evita la mitad de los deshacer. Va con «unas» a propósito: el número es
un objetivo, no un contrato, porque la forma de la subunidad manda sobre la
cuenta.
"""

from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtCore import QTimer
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
    QPushButton,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core import sectorizar as sec
from .campo_azimut import CampoAzimut
from ..core.i18n import tr

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")

CRITERIOS = [
    (sec.POR_NUMERO, "Número de subunidades"),
    (sec.POR_SUPERFICIE, "Superficie por subunidad"),
    (sec.POR_SEPARACION, "Separación entre cortes"),
]

#: Lo más que se toma de una capa de vías: más que eso es media red vial.
MAX_TRAZAS = 50

SIN_CARRETERA = "ninguna"
CARRETERA_DIBUJADA = "dibujar"
CARRETERA_DE_CAPA = "capa"

CARRETERA = [
    (SIN_CARRETERA, "Ninguna"),
    (CARRETERA_DIBUJADA, "Dibujarlas ahora sobre el mapa (una o varias)"),
    (CARRETERA_DE_CAPA, "Tomarlas de una capa de líneas"),
]

MODOS = [
    (sec.REJILLA, "Rejilla: cortes en los dos sentidos"),
    (sec.FRANJAS_PARALELAS, "Franjas paralelas a la línea"),
    (sec.FRANJAS_PERPENDICULARES, "Franjas perpendiculares a la línea"),
]

AYUDA_CRITERIO = {
    sec.POR_NUMERO: (
        "El fundo se parte en <b>aproximadamente</b> ese número de subunidades. "
        "Si el número exacto obligara a subunidades en forma de tira, se ajusta: "
        "más vale una subunidad de menos que una de veinte metros de ancho."
    ),
    sec.POR_SUPERFICIE: (
        "Cada subunidad <b>entera</b> mide lo que se pida; las del borde, lo que "
        "deje el lindero, y la que recibe un retal no pasa del tope al fundir. Con "
        "«superficies iguales» todas miden lo mismo, que es lo que importa cuando "
        "el tamaño lo manda el caudal de la válvula."
    ),
    sec.POR_SEPARACION: (
        "Cortes cada tantos metros, y <b>la línea dibujada es uno de ellos</b>: "
        "póngala en el camino o en la línea de palmas que quiera respetar."
    ),
}


class DialogoSectorizar(QDialog):
    """Opciones del reparto, con la cuenta a la vista."""

    #: código de cierre para «salir a dibujar una carretera y volver» (0.92.1)
    DIBUJAR = 3

    def __init__(
        self,
        padre,
        area_ha: float,
        opciones: Optional[sec.Opciones] = None,
        azimut: float = 0.0,
        lote: str = "",
        sectores_del_lote: int = 0,
        previa=None,
        agronomia: Optional[dict] = None,
        largo_lateral: float = 0.0,
        info_lateral: str = "",
        direcciones=None,
        hay_fuente: bool = False,
        proponer: bool = False,
        pedir_capa=None,
    ):
        super().__init__(padre)
        self.setWindowTitle(tr("Dividir el fundo {lote} en subunidades").format(lote=lote) if lote
                            else tr("Dividir el fundo en subunidades"))
        self.lote = lote
        self.area_ha = max(0.0, float(area_ha))
        #: quien abre la ventana puede dar cómo calcular el reparto sin escribirlo:
        #: previa(opciones, azimut) -> texto, y de paso lo dibuja en el mapa
        self.previa = previa
        self._temporizador = QTimer(self)
        self._temporizador.setSingleShot(True)
        self._temporizador.setInterval(250)
        self._temporizador.timeout.connect(self._previsualizar)
        #: las carreteras puestas (0.92.1): trazos en el CRS de la red, que la
        #: vista previa ya resta; se dibujan saliendo de la ventana o se toman
        #: de una capa con `pedir_capa()`
        self.carreteras = []
        self.pedir_capa = pedir_capa
        base = opciones or sec.Opciones()

        raiz = QVBoxLayout(self)
        form = QFormLayout()

        self.lbl_lote = QLabel(
            tr("Fundo <b>{lote}</b> de <b>{area_ha:.2f} ha</b>. Las subunidades van a la capa de subunidades con el nombre del fundo; el fundo no se toca.").format(lote=lote, area_ha=self.area_ha) if lote else
            tr("Fundo de <b>{area_ha:.2f} ha</b>.").format(area_ha=self.area_ha))
        self.lbl_lote.setWordWrap(True)
        raiz.addWidget(self.lbl_lote)
        # dos columnas: la geometría a la izquierda, lo de riego y la cuenta a la
        # derecha; en una sola, la ventana no cabía en la pantalla de un portátil
        cuerpo = QHBoxLayout()
        izq, der = QVBoxLayout(), QVBoxLayout()
        cuerpo.addLayout(izq, 1)
        cuerpo.addLayout(der, 1)
        raiz.addLayout(cuerpo)

        self.spn_azimut = CampoAzimut(360.0)
        self.spn_azimut.poner(azimut)
        self.spn_azimut.setToolTip(
            tr("Azimut de la línea que acaba de dibujar, en grados desde el norte. "
            "Se puede corregir a mano: si sabe que la calle de palmas va a 37°, "
            "escríbalo y la rejilla sale exacta sin depender del pulso.")
        )
        form.addRow(tr("Dirección (azimut)"), self.spn_azimut)

        # 0.92: la dirección, de la línea o de lo que ya hay en el fundo
        self.cmb_direccion = QComboBox()
        self.cmb_direccion.setToolTip(
            tr("De dónde sale la dirección de la rejilla: la línea que dibujó, el lado más "
            "largo del fundo o las líneas de siembra que ya tiene dibujadas."))
        for texto, valor in (direcciones or []):
            self.cmb_direccion.addItem(f"{texto} ({valor:.1f}°)", float(valor))
        for i in range(self.cmb_direccion.count()):
            if abs(((self.cmb_direccion.itemData(i) - azimut) + 180.0) % 360.0 - 180.0) < 1e-6:
                self.cmb_direccion.setCurrentIndex(i)
                break
        self.cmb_direccion.currentIndexChanged.connect(self._al_elegir_direccion)
        if self.cmb_direccion.count() >= 1:
            form.addRow(tr("Tomar la dirección de"), self.cmb_direccion)
        else:
            self.cmb_direccion.setVisible(False)

        self.cmb_criterio = QComboBox()
        for clave, texto in CRITERIOS:
            self.cmb_criterio.addItem(texto, clave)
        self._elegir(self.cmb_criterio, base.criterio)
        form.addRow(tr("Qué manda"), self.cmb_criterio)

        self.spn_numero = QSpinBox()
        self.spn_numero.setRange(1, 500)
        self.spn_numero.setValue(max(1, int(base.numero)))
        self.spn_numero.setSuffix(" subunidades")
        form.addRow(tr("Número"), self.spn_numero)

        self.spn_area = QDoubleSpinBox()
        self.spn_area.setRange(0.01, 1000.0)
        self.spn_area.setDecimals(2)
        self.spn_area.setSuffix(" ha")
        self.spn_area.setValue(base.superficie_ha)
        form.addRow(tr("Superficie"), self.spn_area)

        self.spn_sep_v = self._metros(base.separacion_v, tr("entre cortes paralelos a la línea"))
        form.addRow(tr("Separación ⟂ a la línea"), self.spn_sep_v)
        self.spn_sep_u = self._metros(base.separacion_u, tr("entre cortes perpendiculares"))
        form.addRow(tr("Separación ∥ a la línea"), self.spn_sep_u)

        self.cmb_modo = QComboBox()
        for clave, texto in MODOS:
            self.cmb_modo.addItem(texto, clave)
        self._elegir(self.cmb_modo, base.modo)
        form.addRow(tr("Cortes"), self.cmb_modo)

        self.chk_iguales = QCheckBox(tr("Superficies iguales"))
        self.chk_iguales.setChecked(bool(getattr(base, "iguales", False)))
        self.chk_iguales.setToolTip(
            tr("Mueve los cortes para que todas las subunidades midan lo mismo: una franja "
            "sale más ancha donde el fundo es más estrecho. Así los turnos llevan el "
            "mismo caudal. No se puede con separación fija, que fija los cortes."))
        form.addRow("", self.chk_iguales)

        self.spn_calle_par = self._metros_calle(
            base.calle_paralela, tr("que corren en el sentido de la línea")
        )
        form.addRow(tr("Calles ∥ a la línea"), self.spn_calle_par)
        self.spn_calle_perp = self._metros_calle(
            base.calle_perpendicular, tr("que cruzan la línea")
        )
        form.addRow(tr("Calles ⟂ a la línea"), self.spn_calle_perp)

        self.chk_capa_calles = QCheckBox(tr("Guardar las calles en su propia capa"))
        self.chk_capa_calles.setChecked(True)
        self.chk_capa_calles.setToolTip(
            tr("Una capa riego_calles con cada calle, su ancho, su largo y su "
            "superficie: sirve para el metrado de afirmado y para trazar la "
            "matriz por ellas. Sin esto, la calle es solo el hueco.")
        )

        self.cmb_carretera = QComboBox()
        for clave, texto in CARRETERA:
            self.cmb_carretera.addItem(texto, clave)
        form.addRow(tr("Carreteras"), self.cmb_carretera)
        fila_car = QHBoxLayout()
        self.btn_carreteras = QPushButton(tr("Dibujar…"))
        self.btn_carreteras.setToolTip(
            tr("Dibujar: la ventana se aparta, traza la carretera (clic derecho para terminar) "
            "y vuelve con ella en la vista previa. De una capa: elige las líneas."))
        self.btn_carreteras.clicked.connect(self._poner_carreteras)
        fila_car.addWidget(self.btn_carreteras)
        self.btn_quitar_carreteras = QPushButton(tr("Quitar"))
        self.btn_quitar_carreteras.clicked.connect(self._quitar_carreteras)
        fila_car.addWidget(self.btn_quitar_carreteras)
        self.lbl_carreteras = QLabel()
        fila_car.addWidget(self.lbl_carreteras, 1)
        form.addRow("", fila_car)

        self.spn_carretera = self._metros_calle(6.0, tr("de la carretera principal"))
        self.spn_carretera.setMinimum(0.5)
        form.addRow(tr("Ancho de las carreteras"), self.spn_carretera)

        self.spn_retal = QSpinBox()
        self.spn_retal.setRange(0, 90)
        self.spn_retal.setSuffix(tr(" % de la subunidad entera"))
        self.spn_retal.setValue(int(round(base.fraccion_retal * 100)))
        self.spn_retal.setToolTip(
            tr("Los recortes que deja el lindero por debajo de este tamaño se funden "
            "con la subunidad contigua. Con 0 no se funde ninguno.")
        )
        form.addRow(tr("Fundir retales bajo"), self.spn_retal)

        self.spn_tope = QSpinBox()
        self.spn_tope.setRange(0, 100)
        self.spn_tope.setSuffix(tr(" % sobre la subunidad entera"))
        self.spn_tope.setValue(int(round(getattr(base, "tope_fusion", sec.TOPE_FUSION) * 100)))
        self.spn_tope.setToolTip(
            tr("La subunidad que recibe un retal no puede pasar de la entera más este "
            "tanto. Un retal que no cabe en ninguna vecina queda como subunidad propia, "
            "y se avisa."))
        form.addRow(tr("Tope al fundir"), self.spn_tope)

        self.txt_prefijo = QLineEdit(base.prefijo)
        self.txt_prefijo.setPlaceholderText("S")
        self.txt_prefijo.setToolTip(tr("Las subunidades se llamarán S1, S2, S3…"))
        form.addRow(tr("Prefijo"), self.txt_prefijo)

        if lote:
            self.chk_borrar = QCheckBox(
                tr("Reemplazar las {sectores_del_lote} subunidades que ya tiene el fundo").format(sectores_del_lote=sectores_del_lote))
            self.chk_borrar.setChecked(True)
            self.chk_borrar.setVisible(sectores_del_lote > 0)
            self.chk_borrar.setToolTip(
                tr("Sin esto, las subunidades nuevas se superponen a las que el fundo ya tenía."))
            self.txt_prefijo.setPlaceholderText(f"{lote}-S")
            self.txt_prefijo.setToolTip(tr("Sin prefijo, las subunidades se llamarán {lote}-S1, {lote}-S2…, para no chocar con las de otro fundo.").format(lote=lote))
        else:
            self.chk_borrar = QCheckBox(tr("Borrar el fundo original al partirlo"))
            self.chk_borrar.setChecked(True)
            self.chk_borrar.setToolTip(
                tr("Sin esto, el fundo entero se queda encima de sus propias subunidades y "
                "todo lo que busque «la subunidad de este punto» encontrará dos.")
            )
        self.cmb_numeracion = QComboBox()
        self.cmb_numeracion.addItem("Por filas, a lo largo de la línea", "filas")
        self.cmb_numeracion.addItem("Desde la fuente, en zigzag", "fuente")
        self.cmb_numeracion.setToolTip(
            tr("Desde la fuente: S1 es la subunidad más cercana al reservorio, tanque o "
            "bombeo de la red, y los números siguen en zigzag por filas."))
        if hay_fuente:
            self._elegir(self.cmb_numeracion, getattr(base, "numeracion", "filas"))
        else:
            self.cmb_numeracion.model().item(1).setEnabled(False)
            self.cmb_numeracion.setToolTip(tr("No hay fuente en la red: se numera por filas."))
        form.addRow(tr("Numerar"), self.cmb_numeracion)

        izq.addLayout(form)

        # --- 0.92: del diseño agronómico, subunidades por turno ---------
        self.agronomia = agronomia or {}
        self.g_agro = QGroupBox(tr("Del diseño agronómico"))
        fa = QFormLayout(self.g_agro)
        turnos = int(self.agronomia.get("turnos", 0) or 0)
        caudal_ha = float(self.agronomia.get("caudal_ha", 0.0) or 0.0)
        self.lbl_agro = QLabel(
            tr("{turnos} turno(s) · {caudal_ha:.3f} L/s por ha · {caudal_ha_self_are:.2f} L/s si se regara todo el fundo a la vez").format(turnos=turnos, caudal_ha=caudal_ha, caudal_ha_self_are=caudal_ha * self.area_ha))
        self.lbl_agro.setWordWrap(True)
        fa.addRow(self.lbl_agro)
        self.spn_valvula = QDoubleSpinBox()
        self.spn_valvula.setRange(0.5, 500.0)
        self.spn_valvula.setDecimals(1)
        self.spn_valvula.setSuffix(" L/s")
        self.spn_valvula.setValue(float(getattr(base, "caudal_valvula_ls", 10.0) or 10.0))
        self.spn_valvula.setToolTip(
            tr("Lo más que debe llevar una válvula de subunidad. Con él se propone cuántas "
            "subunidades por turno: cada turno se reparte entre ellas."))
        fa.addRow(tr("Caudal máx. por válvula"), self.spn_valvula)
        self.lbl_propuesta = QLabel()
        self.lbl_propuesta.setWordWrap(True)
        fa.addRow(self.lbl_propuesta)
        self.btn_propuesta = QPushButton(tr("Usar la propuesta"))
        self.btn_propuesta.setToolTip(tr("Pone ese número de subunidades, con superficies iguales."))
        self.btn_propuesta.clicked.connect(self.usar_propuesta)
        fa.addRow(self.btn_propuesta)
        self.cmb_turnos = QComboBox()
        self.cmb_turnos.addItem("No escribirlos", "")
        self.cmb_turnos.addItem("Consecutivos (las primeras al turno 1…)", "consecutivos")
        self.cmb_turnos.addItem("Alternados (T1, T2, T3, T1…)", "alternados")
        self.cmb_turnos.setToolTip(
            tr("Escribe el turno de cada subunidad al partir, con los {turnos} turnos del diseño agronómico y en el orden de la numeración. Consecutivos: las vecinas riegan juntas. Alternados: el caudal se reparte por toda la matriz.").format(turnos=turnos))
        self._elegir(self.cmb_turnos, getattr(base, "modo_turnos", "consecutivos")
                     if getattr(base, "turnos", 0) or proponer else "")
        fa.addRow(tr("Turnos al partir"), self.cmb_turnos)
        self.g_agro.setVisible(turnos >= 1 and caudal_ha > 0)
        self.spn_valvula.valueChanged.connect(self._poner_propuesta)
        der.addWidget(self.g_agro)

        # --- 0.92: el largo del lateral --------------------------------
        self.g_lateral = QGroupBox(tr("Laterales (corren a lo largo de la línea)"))
        fl = QFormLayout(self.g_lateral)
        self.spn_lateral = QDoubleSpinBox()
        self.spn_lateral.setRange(0.0, 2000.0)
        self.spn_lateral.setDecimals(0)
        self.spn_lateral.setSuffix(" m")
        self.spn_lateral.setSpecialValueText(tr("sin límite"))
        self.spn_lateral.setValue(max(0.0, float(largo_lateral)))
        self.spn_lateral.setToolTip(
            ((info_lateral + " ") if info_lateral else "")
            + tr("Se puede corregir a mano; 0 = sin límite."))
        fl.addRow(tr("Largo máximo del lateral"), self.spn_lateral)
        self.chk_centro = QCheckBox(tr("Portalateral al centro (laterales a los dos lados)"))
        self.chk_centro.setChecked(True)
        self.chk_centro.setToolTip(
            tr("Con el portalateral al centro, la subunidad puede medir dos laterales a lo "
            "largo de la línea; por el borde, uno."))
        fl.addRow(self.chk_centro)
        self.lbl_info_lateral = QLabel(info_lateral)
        self.lbl_info_lateral.setWordWrap(True)
        self.lbl_info_lateral.setStyleSheet("color:#777;")
        self.lbl_info_lateral.setVisible(bool(info_lateral))
        fl.addRow(self.lbl_info_lateral)
        der.addWidget(self.g_lateral)

        izq.addWidget(self.chk_capa_calles)
        izq.addWidget(self.chk_borrar)
        self.chk_disenar = QCheckBox(tr("Al terminar, diseñar las subunidades nuevas"))
        self.chk_disenar.setToolTip(
            tr("Abre el Diseño automático con las subunidades recién creadas ya marcadas: "
            "portalaterales, laterales (en la dirección del reparto) y la matriz desde la "
            "fuente. Hace falta la fuente en la red y el emisor en el panel."))
        self.chk_disenar.setEnabled(hay_fuente)
        self.chk_disenar.setChecked(hay_fuente and bool(getattr(base, "iguales", False)
                                                        or proponer))
        izq.addWidget(self.chk_disenar)
        izq.addStretch(1)

        self.lbl_cuenta = QLabel()
        self.lbl_cuenta.setWordWrap(True)
        der.addWidget(self.lbl_cuenta)

        self.lbl_previa = QLabel()
        self.lbl_previa.setWordWrap(True)
        self.lbl_previa.setAccessibleName("Vista previa del reparto")
        self.lbl_previa.setVisible(previa is not None)
        der.addWidget(self.lbl_previa)

        self.lbl_ayuda = QLabel()
        self.lbl_ayuda.setWordWrap(True)
        self.lbl_ayuda.setStyleSheet("color:#555;")
        der.addWidget(self.lbl_ayuda)
        der.addStretch(1)

        for w in (self.cmb_criterio, self.cmb_modo, self.cmb_carretera):
            w.currentIndexChanged.connect(self._refrescar)
        for w in (
            self.spn_numero, self.spn_area, self.spn_sep_u, self.spn_sep_v,
            self.spn_calle_par, self.spn_calle_perp, self.spn_retal, self.spn_tope,
            self.spn_azimut,
        ):
            w.valueChanged.connect(self._refrescar)
        self.chk_iguales.toggled.connect(self._refrescar)
        self.txt_prefijo.textChanged.connect(self._refrescar)
        self.spn_lateral.valueChanged.connect(self._refrescar)
        self.chk_centro.toggled.connect(self._refrescar)
        self.cmb_numeracion.currentIndexChanged.connect(self._refrescar)
        self.cmb_turnos.currentIndexChanged.connect(self._refrescar)
        self.spn_carretera.valueChanged.connect(self._refrescar)
        self.cmb_carretera.currentIndexChanged.connect(self._quitar_carreteras)
        self._poner_propuesta()
        # (isVisible() da False antes de mostrar la ventana: se mira la propuesta)
        if proponer and self.propuesta()[0]:
            self.usar_propuesta()

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)
        self._refrescar()

    # -- del diseño agronómico y la dirección (0.92) ---------------------

    def propuesta(self):
        """(subunidades, por turno) que piden los turnos y el caudal de la válvula."""
        turnos = int(self.agronomia.get("turnos", 0) or 0)
        caudal_ha = float(self.agronomia.get("caudal_ha", 0.0) or 0.0)
        if turnos < 1 or caudal_ha <= 0:
            return 0, 0
        k = sec.subunidades_por_turno(turnos, self.area_ha, caudal_ha, self.spn_valvula.value())
        return turnos * k, k

    def _poner_propuesta(self, *_a):
        n, k = self.propuesta()
        if not n:
            self.lbl_propuesta.setText("")
            self.btn_propuesta.setEnabled(False)
            return
        turnos = n // k
        caudal = float(self.agronomia.get("caudal_ha", 0.0)) * self.area_ha / n
        self.lbl_propuesta.setText(
            tr("Propuesta: <b>{n} subunidades</b> ({k} por turno × {turnos} turnos) de {area_ha_n:.2f} ha y {caudal:.2f} L/s cada una.").format(n=n, k=k, turnos=turnos, area_ha_n=self.area_ha / n, caudal=caudal))
        self.btn_propuesta.setEnabled(True)

    def usar_propuesta(self):
        n, _k = self.propuesta()
        if not n:
            return
        self._elegir(self.cmb_criterio, sec.POR_NUMERO)
        self.spn_numero.setValue(n)
        self.chk_iguales.setChecked(True)
        self._refrescar()

    # -- carreteras (0.92.1) ----------------------------------------------

    def _poner_carreteras(self):
        modo = self.cmb_carretera.currentData()
        if modo == CARRETERA_DIBUJADA:
            self.done(self.DIBUJAR)
        elif modo == CARRETERA_DE_CAPA and self.pedir_capa is not None:
            trazas = self.pedir_capa() or []
            if trazas:
                self.carreteras = list(trazas)
            self._refrescar()

    def _quitar_carreteras(self, *_a):
        self.carreteras = []
        self._refrescar()

    def trazas_carreteras(self):
        """Las carreteras que valen: ninguna si el desplegable dice «Ninguna»."""
        if self.cmb_carretera.currentData() == SIN_CARRETERA:
            return []
        return list(self.carreteras)

    def disenar_despues(self) -> bool:
        return self.chk_disenar.isEnabled() and self.chk_disenar.isChecked()

    def _al_elegir_direccion(self, *_a):
        valor = self.cmb_direccion.currentData()
        if valor is not None:
            self.spn_azimut.poner(float(valor))

    # -- construcción ----------------------------------------------------

    def _metros_calle(self, valor: float, ayuda: str) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(0.0, 100.0)
        w.setDecimals(1)
        w.setSuffix(" m")
        w.setValue(valor)
        w.setSpecialValueText(tr("sin calle"))
        w.setToolTip(
            tr("Ancho de las calles ") + ayuda + tr(". Se descuenta de las subunidades, y "
            "la rejilla se separa lo necesario para que la subunidad SEMBRADA siga "
            "midiendo lo pedido.")
        )
        return w

    def _metros(self, valor: float, ayuda: str) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(1.0, 100_000.0)
        w.setDecimals(1)
        w.setSuffix(" m")
        w.setValue(valor)
        w.setToolTip(tr("Distancia ") + ayuda + ".")
        return w

    @staticmethod
    def _elegir(combo: QComboBox, clave) -> None:
        i = combo.findData(clave)
        if i >= 0:
            combo.setCurrentIndex(i)

    # -- estado ----------------------------------------------------------

    def _refrescar(self, *_a):
        criterio = self.cmb_criterio.currentData()
        modo = self.cmb_modo.currentData()
        self.spn_numero.setEnabled(criterio == sec.POR_NUMERO)
        self.spn_area.setEnabled(criterio == sec.POR_SUPERFICIE)
        por_paso = criterio == sec.POR_SEPARACION
        self.spn_sep_v.setEnabled(por_paso and modo != sec.FRANJAS_PERPENDICULARES)
        self.spn_sep_u.setEnabled(por_paso and modo != sec.FRANJAS_PARALELAS)
        hay_calles = self.spn_calle_par.value() > 0 or self.spn_calle_perp.value() > 0
        self.chk_capa_calles.setEnabled(
            hay_calles or self.cmb_carretera.currentData() != SIN_CARRETERA
        )
        modo_car = self.cmb_carretera.currentData()
        self.spn_carretera.setEnabled(modo_car != SIN_CARRETERA)
        self.btn_carreteras.setVisible(modo_car != SIN_CARRETERA)
        self.btn_carreteras.setText(tr("Dibujar…") if modo_car == CARRETERA_DIBUJADA else tr("Elegir…"))
        self.btn_carreteras.setEnabled(modo_car == CARRETERA_DIBUJADA or self.pedir_capa
                                       is not None)
        self.btn_quitar_carreteras.setVisible(bool(self.trazas_carreteras()))
        n_car = len(self.trazas_carreteras())
        self.lbl_carreteras.setText(f"{n_car} carretera(s)" if n_car else
                                    (tr("todavía ninguna") if modo_car != SIN_CARRETERA else ""))
        self.chk_iguales.setEnabled(not por_paso)
        if self.chk_iguales.isChecked() and not por_paso:
            self.lbl_ayuda.setText(
                tr("Con <b>superficies iguales</b> sale justo ese número (o el fundo entre la "
                "superficie pedida), todas del mismo tamaño: los cortes se mueven y una "
                "franja sale más ancha donde el fundo es más estrecho."))
        else:
            self.lbl_ayuda.setText(AYUDA_CRITERIO.get(criterio, ""))
        self.lbl_cuenta.setText(self._cuenta())
        if self.previa is not None:
            self.lbl_previa.setText(tr("<i>Calculando la vista previa…</i>"))
            self._temporizador.start()

    def _previsualizar(self):
        """El reparto de verdad, sin escribirlo: cuántas salen y de qué tamaño."""
        if self.previa is None:
            return
        try:
            texto = self.previa(self.opciones(), self.azimut())
        except Exception as exc:  # noqa: BLE001  la vista previa no tumba la ventana
            texto = tr("No se pudo calcular la vista previa: {exc}").format(exc=exc)
        if self.cmb_carretera.currentData() != SIN_CARRETERA and not self.carreteras:
            texto += " <i>(todavía sin carreteras: use «Dibujar…» o «Elegir…»)</i>"
        self.lbl_previa.setText(texto)

    def _cuenta(self) -> str:
        """La estimación previa. Con la separación no se puede: depende del fundo."""
        criterio = self.cmb_criterio.currentData()
        if criterio == sec.POR_SEPARACION:
            return (
                "Con separación fija, cuántas salgan depende de la forma del fundo. "
                "Las del borde serán más pequeñas."
            )
        if self.area_ha <= 0:
            return ""
        iguales = self.chk_iguales.isChecked() and criterio != sec.POR_SEPARACION
        if criterio == sec.POR_NUMERO:
            cuantos = self.spn_numero.value()
        else:
            cuantos = max(1, int(round(self.area_ha / max(0.01, self.spn_area.value()))))
        tamano = (
            self.spn_area.value()
            if criterio == sec.POR_SUPERFICIE
            else self.area_ha / cuantos
        )
        if iguales:
            texto = (
                tr("<b>{cuantos}</b> subunidades de <b>{area_ha_cuantos:.2f} ha</b> cada una: los cortes se mueven para que todas midan lo mismo.").format(cuantos=cuantos, area_ha_cuantos=self.area_ha / cuantos)
            )
        else:
            texto = (
                tr("Subunidades <b>sembradas</b> de unas <b>{tamano:.2f} ha</b>, y unas <b>{cuantos}</b> en total. Las del borde salen menores y la que recibe un retal no pasa de un {spn_tope_value} % más.").format(tamano=tamano, cuantos=cuantos, spn_tope_value=self.spn_tope.value())
            )
        if self.spn_calle_par.value() > 0 or self.spn_calle_perp.value() > 0:
            texto += (
                " Las calles se descuentan aparte, así que el fundo dará alguna "
                "subunidad menos."
            )
        return texto

    # -- salida ----------------------------------------------------------

    def opciones(self) -> sec.Opciones:
        return sec.Opciones(
            criterio=self.cmb_criterio.currentData(),
            modo=self.cmb_modo.currentData(),
            numero=self.spn_numero.value(),
            superficie_ha=self.spn_area.value(),
            separacion_u=self.spn_sep_u.value(),
            separacion_v=self.spn_sep_v.value(),
            calle_paralela=self.spn_calle_par.value(),
            calle_perpendicular=self.spn_calle_perp.value(),
            fraccion_retal=self.spn_retal.value() / 100.0,
            prefijo=self.txt_prefijo.text().strip(),
            tope_fusion=self.spn_tope.value() / 100.0,
            iguales=self.chk_iguales.isChecked()
            and self.cmb_criterio.currentData() != sec.POR_SEPARACION,
            largo_max_u=self.spn_lateral.value() * (2.0 if self.chk_centro.isChecked() else 1.0),
            numeracion=self.cmb_numeracion.currentData() or "filas",
            caudal_valvula_ls=self.spn_valvula.value(),
            turnos=(int(self.agronomia.get("turnos", 0) or 0)
                    if self.cmb_turnos.currentData() and self.g_agro.isVisibleTo(self)
                    else 0),
            modo_turnos=self.cmb_turnos.currentData() or "consecutivos",
        )

    def azimut(self) -> float:
        """La dirección definitiva de la rejilla, en grados desde el norte."""
        return self.spn_azimut.exacto()

    def guardar_calles(self) -> bool:
        return self.chk_capa_calles.isChecked() and self.chk_capa_calles.isEnabled()

    def carretera(self) -> str:
        """`ninguna`, `dibujar` o `capa`."""
        return self.cmb_carretera.currentData()

    def ancho_carretera(self) -> float:
        return self.spn_carretera.value()

    def borrar_original(self) -> bool:
        return self.chk_borrar.isChecked()


class DialogoTrazaCarretera(QDialog):
    """Elegir de qué capa de líneas sale la carretera principal.

    Se ofrece «solo lo seleccionado» porque una capa de vías puede traer la red
    de medio departamento: sin filtrar, la carretera serían doscientos
    kilómetros de línea, y restarlos del fundo no tendría sentido.
    """

    def __init__(self, padre, capas):
        super().__init__(padre)
        self.setWindowTitle(tr("Carretera principal"))
        self.capas = list(capas)

        raiz = QVBoxLayout(self)
        form = QFormLayout()

        self.cmb_capa = QComboBox()
        for capa in self.capas:
            try:
                cuantas = capa.selectedFeatureCount()
            except (AttributeError, RuntimeError):
                cuantas = 0
            marca = f" — {cuantas} seleccionada(s)" if cuantas else ""
            self.cmb_capa.addItem(f"{capa.name()}{marca}", capa)
        form.addRow(tr("Capa de líneas"), self.cmb_capa)

        self.chk_solo_seleccion = QCheckBox(tr("Usar solo lo seleccionado"))
        self.chk_solo_seleccion.setChecked(True)
        raiz.addLayout(form)
        raiz.addWidget(self.chk_solo_seleccion)

        aviso = QLabel(
            tr("Se toman todas las líneas seleccionadas (o todas las de la capa, hasta {max_trazas}). Si la capa trae muchas vías, seleccione en el mapa las que cruzan el fundo.").format(max_trazas=MAX_TRAZAS)
        )
        aviso.setWordWrap(True)
        aviso.setStyleSheet("color:#555;")
        raiz.addWidget(aviso)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)

    def capa(self):
        return self.cmb_capa.currentData()

    def trazas(self):
        """Los vértices de cada línea (seleccionadas o todas), hasta MAX_TRAZAS (0.92)."""
        capa = self.cmb_capa.currentData()
        if capa is None:
            return []
        try:
            if self.chk_solo_seleccion.isChecked():
                features = list(capa.getSelectedFeatures())
            else:
                features = list(capa.getFeatures())
        except (AttributeError, RuntimeError):
            return []
        salida = []
        for f in features:
            puntos = _puntos_de(f)
            if len(puntos) >= 2:
                salida.append(puntos)
            if len(salida) >= MAX_TRAZAS:
                break
        return salida

    def traza(self):
        """Los vértices de la línea elegida, o None si no hay ninguna."""
        capa = self.cmb_capa.currentData()
        if capa is None:
            return None
        try:
            if self.chk_solo_seleccion.isChecked():
                features = list(capa.getSelectedFeatures())
            else:
                features = list(capa.getFeatures())
        except (AttributeError, RuntimeError):
            return None
        for f in features:
            puntos = _puntos_de(f)
            if len(puntos) >= 2:
                return puntos
        return None


def _puntos_de(feature):
    """Los vértices de una línea, sea simple o multiparte."""
    try:
        g = feature.geometry()
        if g is None or g.isEmpty():
            return []
        partes = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return []
    mejor = max(partes, key=len) if partes else []
    return [(p.x(), p.y()) for p in mejor]
