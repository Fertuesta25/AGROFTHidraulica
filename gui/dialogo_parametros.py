"""«Parámetros del proyecto»: lo que se fija una vez y vale para todo el diseño.

Autoensamblado, criterios de cálculo, catálogos, datos de bombeo y cabezal.
Antes ocupaban dos pestañas del panel y se mezclaban con los parámetros de
dibujo, que cambian a cada rato; aquí se juntan en un diálogo con secciones.

Los controles son los mismos objetos que lee el panel (`panel.spn_vmax`, …):
el diálogo solo los aloja. Así `leer_parametros()` y lo que se guarda en el
proyecto no cambian, y un cambio se aplica al momento. «Cancelar» devuelve
los valores que había al abrir.
"""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..compat import qt, vivo
from . import estilo
from ..core.i18n import tr

#: (título de la sección, grupos del panel que lleva), en el orden en que se
#: diseña: el modelo, los criterios, la bomba con lo que tiene delante y detrás,
#: lo que la protege y, al final, lo que se toca poco.
SECCIONES = (
    ("Modelo hidráulico", ("g_calculo",)),
    ("Criterios de diseño", ("g_criterios",)),
    ("Bombeo y ADT", ("g_bombeo",)),
    ("Cabezal", ("g_cabezal",)),
    ("Succión y NPSH", ("g_succion",)),
    ("Ariete y ventosas", ("g_ariete", "g_ventosas")),
    ("Costos y energía", ("g_costos",)),
    ("Dibujo", ("g_enganche",)),
    ("Catálogos", ("g_catalogos",)),
)

#: una línea arriba de cada sección: para qué sirve lo que hay debajo
EXPLICACIONES = {
    "Modelo hidráulico": "Cómo se calcula: el emisor, la demanda y la pérdida de carga.",
    "Criterios de diseño": "Lo que tiene que cumplir el diseño: velocidades, uniformidad "
                           "de la subunidad y presión de los autocompensantes.",
    "Bombeo y ADT": "Lo que se suma a la altura de la bomba fuera de la red, y sus "
                    "eficiencias.",
    "Cabezal": "Filtros, fertirriego, válvulas y medidor: lo que pierden limpios y "
               "sucios. Entra en la ADT y en la válvula del cabezal de la red.",
    "Succión y NPSH": "La línea de succión de la bomba, para la ADT y el NPSH.",
    "Ariete y ventosas": "Cómo se protege la conducción cuando la bomba se para "
                                  "y dónde van las ventosas.",
    "Costos y energía": "Tarifa, horas de riego y tasas: energía, diámetro económico y "
                        "variador.",
    "Dibujo": "El enganche entre elementos al dibujar.",
    "Catálogos": "Tuberías, emisores y sus precios.",
}


def _desplazable(w):
    from qgis.PyQt.QtWidgets import QScrollArea

    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(w)
    try:
        area.setFrameShape(QScrollArea.Shape.NoFrame)
    except AttributeError:                              # PyQt5
        area.setFrameShape(getattr(QScrollArea, "NoFrame"))
    return area


class DialogoParametros(QDialog):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.setWindowTitle(tr("Parámetros del proyecto"))
        self.setMinimumSize(700, 480)
        # el cabezal es una tabla de cuatro columnas: que quepa sin desplazar
        self.resize(860, 580)
        self._al_abrir = {}

        raiz = QVBoxLayout(self)
        cuerpo = QHBoxLayout()
        self.lista = QListWidget()
        self.lista.setMaximumWidth(215)
        self.lista.setMinimumWidth(195)
        self.lista.setHorizontalScrollBarPolicy(qt("ScrollBarAlwaysOff"))
        self.paginas = QStackedWidget()
        for titulo, grupos in SECCIONES:
            self.lista.addItem(titulo)
            pagina = QWidget()
            v = QVBoxLayout(pagina)
            explicacion = EXPLICACIONES.get(titulo)
            if explicacion:
                lbl = QLabel(explicacion)
                lbl.setWordWrap(True)
                lbl.setStyleSheet(estilo.css("secundario"))
                v.addWidget(lbl)
            for nombre in grupos:
                v.addWidget(getattr(panel, nombre))
            v.addStretch()
            # el cabezal y la succión son largos: la sección se desplaza sola
            self.paginas.addWidget(_desplazable(pagina))
        self.lista.currentRowChanged.connect(self.paginas.setCurrentIndex)
        self.lista.setCurrentRow(0)
        cuerpo.addWidget(self.lista)
        cuerpo.addWidget(self.paginas, 1)
        raiz.addLayout(cuerpo, 1)

        nota = QLabel(
            tr("Todo lo de este diálogo se guarda dentro del proyecto (.qgz): al "
            "abrirlo en otra computadora, el diseño se calcula con los mismos "
            "criterios. Un catálogo cargado desde un archivo se aplica al "
            "momento y «Cancelar» no lo descarga.")
        )
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        raiz.addWidget(nota)
        self.lbl_ocultos = QLabel()
        self.lbl_ocultos.setWordWrap(True)
        self.lbl_ocultos.setStyleSheet(estilo.css("aviso"))
        self.lbl_ocultos.hide()
        raiz.addWidget(self.lbl_ocultos)

        botones = QHBoxLayout()
        b_omision = QPushButton(tr("Restaurar valores por defecto"))
        b_omision.clicked.connect(self.restaurar_por_omision)
        botones.addWidget(b_omision)
        self.chk_avanzado = QCheckBox(tr("Avanzado"))
        self.chk_avanzado.setToolTip(
            tr("Enseña también los ajustes de especialista: transitorio del golpe de "
            "ariete, inercia del grupo, reparto de la carga en la subunidad… "
            "Ocultos siguen valiendo lo que valgan."))
        self.chk_avanzado.toggled.connect(self._al_cambiar_modo)
        botones.addWidget(self.chk_avanzado)
        # el idioma del plugin: el de QGIS, o el que se elija aquí (0.131.0)
        from ..core import i18n
        from . import idioma as idioma_mod

        botones.addSpacing(12)
        botones.addWidget(QLabel(tr("Idioma / Language:")))
        self.cmb_idioma = QComboBox()
        self.cmb_idioma.setProperty("sin_traducir", True)
        self.cmb_idioma.addItem("Auto (QGIS)", i18n.AUTOMATICO)
        self.cmb_idioma.addItem("Español", i18n.ES)
        self.cmb_idioma.addItem("English", i18n.EN)
        self.cmb_idioma.setCurrentIndex(max(0, self.cmb_idioma.findData(idioma_mod.preferencia())))
        self.cmb_idioma.setToolTip(
            tr("Idioma de AGROFT Riego. «Automático» sigue al de QGIS: en español si "
            "QGIS está en español, en inglés en cualquier otro. El cambio se aplica al "
            "reiniciar QGIS o recargar el complemento."))
        self.cmb_idioma.currentIndexChanged.connect(self._al_cambiar_idioma)
        botones.addWidget(self.cmb_idioma)
        self.lbl_idioma = QLabel()
        self.lbl_idioma.setStyleSheet(estilo.css("aviso"))
        botones.addWidget(self.lbl_idioma)
        botones.addStretch()
        b_cancelar = QPushButton(tr("Cancelar"))
        b_cancelar.clicked.connect(self.reject)
        b_aceptar = QPushButton(tr("Aceptar"))
        b_aceptar.setDefault(True)
        b_aceptar.clicked.connect(self.accept)
        botones.addWidget(b_cancelar)
        botones.addWidget(b_aceptar)
        raiz.addLayout(botones)

    # ------------------------------------------------------------------

    def _al_cambiar_idioma(self, *_a):
        from ..core import i18n
        from . import idioma as idioma_mod

        elegido = self.cmb_idioma.currentData()
        idioma_mod.guardar_preferencia(elegido)
        sera = i18n.elegir(idioma_mod.idioma_de_qgis(), elegido)
        if sera != i18n.idioma():
            self.lbl_idioma.setText("Reinicie QGIS / Restart QGIS")
        else:
            self.lbl_idioma.setText("")

    def _al_cambiar_modo(self, avanzado: bool):
        poner = getattr(self.panel, "aplicar_modo", None)
        if poner is not None:
            poner(avanzado)

    def poner_modo(self, avanzado: bool, texto_ocultos: str = "") -> None:
        """Lo llama el panel: deja la casilla y el aviso al día sin rebotar."""
        self.chk_avanzado.blockSignals(True)
        self.chk_avanzado.setChecked(bool(avanzado))
        self.chk_avanzado.blockSignals(False)
        self.lbl_ocultos.setText(texto_ocultos)
        self.lbl_ocultos.setVisible(bool(texto_ocultos))

    def claves(self):
        """Las claves persistentes del panel cuyo control vive en el diálogo."""
        salida = []
        for clave, w in self.panel._persistentes.items():
            if not vivo(w):
                continue
            padre = w.parentWidget()
            while padre is not None and padre is not self:
                padre = padre.parentWidget()
            if padre is self:
                salida.append(clave)
        return salida

    def _poner(self, valores: dict):
        for clave, valor in valores.items():
            w = self.panel._persistentes.get(clave)
            if w is not None and vivo(w):
                self.panel._poner_control(w, valor)

    def recordar(self):
        self._al_abrir = {
            c: self.panel._leer_control(self.panel._persistentes[c]) for c in self.claves()
        }

    def restaurar_por_omision(self):
        iniciales = (self.panel._estado_inicial or {}).get("controles", {})
        self._poner({c: iniciales[c] for c in self.claves() if c in iniciales})

    def reject(self):
        self._poner(self._al_abrir)
        super().reject()

    def abrir(self, seccion=0) -> bool:
        """Abre en la sección `seccion`: su número o su título."""
        if isinstance(seccion, str):
            titulos = [t for t, _g in SECCIONES]
            seccion = titulos.index(seccion) if seccion in titulos else 0
        self.recordar()
        refrescar = getattr(self.panel, "aplicar_modo", None)
        if refrescar is not None:
            refrescar()                      # el aviso de ocultos, al día
        self.lista.setCurrentRow(seccion)
        return bool(self.exec())
