"""La ventana de «Etiquetas y sentido del flujo».

Dos columnas de casillas: lo que se escribe sobre los tramos y lo que se escribe
sobre los nodos. Debajo, el tamaño de letra, el halo y la flecha de sentido.

Viene marcado lo que se revisa primero en una red: caudal y velocidad en las
tuberías, presión en los nodos. Con eso puesto, un plano contesta de un vistazo
las tres preguntas de siempre: si el agua va por donde debe, si la tubería la
aguanta y si llega al emisor.

La ventana enseña además la expresión que se le va a pasar a QGIS. No es adorno:
quien quiera afinarla —otro redondeo, otra unidad, un texto fijo delante— puede
copiarla en el editor de etiquetas de la capa y seguir desde ahí.
"""

from __future__ import annotations

from typing import Dict, Optional

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)

from ..compat import buscar_enum, qt
from ..core import etiquetas as et
from ..core.i18n import tr

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")


class DialogoEtiquetas(QDialog):
    """Qué se etiqueta, de qué tamaño y con o sin flecha de sentido."""

    def __init__(self, padre, opciones: Optional[et.Opciones] = None):
        super().__init__(padre)
        self.setWindowTitle(tr("Etiquetas y sentido del flujo"))
        base = opciones or et.Opciones()

        raiz = QVBoxLayout(self)
        raiz.addWidget(
            QLabel(
                tr("Se aplican a las capas del grupo <b>Resultados</b>. Las capas de "
                "diseño se quedan como están.")
            )
        )

        columnas = QHBoxLayout()
        self.chk_tramos: Dict[str, QCheckBox] = {}
        self.chk_nodos: Dict[str, QCheckBox] = {}
        columnas.addWidget(
            self._columna("En las tuberías", et.CAMPOS_TRAMO, base.tramos, self.chk_tramos)
        )
        columnas.addWidget(
            self._columna("En los nodos", et.CAMPOS_NODO, base.nodos, self.chk_nodos)
        )
        raiz.addLayout(columnas)

        form = QFormLayout()
        self.spn_tamano = QDoubleSpinBox()
        self.spn_tamano.setRange(et.TAMANO_MIN, et.TAMANO_MAX)
        self.spn_tamano.setDecimals(1)
        self.spn_tamano.setSingleStep(0.5)
        self.spn_tamano.setSuffix(" pt")
        self.spn_tamano.setValue(float(base.tamano))
        form.addRow(tr("Tamaño de letra"), self.spn_tamano)

        self.chk_halo = QCheckBox(tr("Halo blanco alrededor del texto"))
        self.chk_halo.setChecked(bool(base.halo))
        self.chk_halo.setToolTip(
            tr("Sin halo, un número oscuro desaparece en cuanto cae sobre un camino "
            "claro o sobre la sombra de una palma.")
        )
        form.addRow("", self.chk_halo)

        self.chk_flechas = QCheckBox(tr("Ver el sentido del flujo con una flecha"))
        self.chk_flechas.setChecked(bool(base.flechas))
        self.chk_flechas.setToolTip(
            tr("Una punta de flecha en el medio de cada tramo, como el «Flow arrow» "
            "de EPANET. Va en su propia capa del grupo, encima de la vista que "
            "esté mirando, y solo en los tramos con caudal.")
        )
        form.addRow("", self.chk_flechas)
        raiz.addLayout(form)

        self.lbl_expresion = QLabel("")
        self.lbl_expresion.setWordWrap(True)
        try:
            self.lbl_expresion.setTextInteractionFlags(qt("TextSelectableByMouse"))
        except (AttributeError, TypeError):  # pragma: no cover
            pass
        raiz.addWidget(self.lbl_expresion)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)

        for casilla in list(self.chk_tramos.values()) + list(self.chk_nodos.values()):
            casilla.toggled.connect(self._refrescar)
        self.chk_flechas.toggled.connect(self._refrescar)
        self._refrescar()

    # ------------------------------------------------------------------

    def _columna(self, titulo, campos, marcados, destino) -> QGroupBox:
        grupo = QGroupBox(titulo)
        caja = QVBoxLayout(grupo)
        for campo in campos:
            casilla = QCheckBox(campo.titulo)
            casilla.setChecked(campo.clave in marcados)
            if campo.ayuda:
                casilla.setToolTip(campo.ayuda)
            caja.addWidget(casilla)
            destino[campo.clave] = casilla
        caja.addStretch()
        return grupo

    def _marcadas(self, casillas: Dict[str, QCheckBox]) -> tuple:
        return tuple(clave for clave, c in casillas.items() if c.isChecked())

    def _refrescar(self) -> None:
        opciones = self.opciones()
        lineas = [
            "Lo que se le pasa a QGIS (se puede copiar al editor de etiquetas de "
            "la capa y afinarlo ahí):"
        ]
        for nombre, expresion in (
            ("Tuberías", et.expresion_de_tramos(opciones)),
            ("Nodos", et.expresion_de_nodos(opciones)),
        ):
            cuerpo = f"<code>{expresion}</code>" if expresion else "<i>sin etiquetas</i>"
            lineas.append(f"<b>{nombre}:</b> {cuerpo}")
        self.lbl_expresion.setText("<br>".join(lineas))

    # ------------------------------------------------------------------

    def opciones(self) -> et.Opciones:
        return et.Opciones(
            nodos=self._marcadas(self.chk_nodos),
            tramos=self._marcadas(self.chk_tramos),
            tamano=self.spn_tamano.value(),
            halo=self.chk_halo.isChecked(),
            flechas=self.chk_flechas.isChecked(),
        )
