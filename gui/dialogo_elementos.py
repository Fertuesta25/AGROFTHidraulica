"""Las dos ventanitas de los elementos que necesitan datos antes de dibujarse.

El tanque y la válvula no se pueden colocar «y ya»: un tanque sin niveles no es
un tanque, y una válvula sin tipo ni consigna no regula nada. Se preguntan
antes de dibujar y no después, en el formulario de atributos, por una razón
práctica: colocando quince válvulas seguidas se rellena una vez y valen para
todas, mientras que a posteriori habría que abrir quince formularios.

Son deliberadamente pequeñas. Todo lo que aquí se decide se puede cambiar
después en el formulario del elemento, que es donde vive el dato de verdad.
"""

from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core.red import ORDEN_VALVULAS, Tanque, TipoValvula
from . import estilo
from ..core.i18n import tr

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")


class DialogoTanque(QDialog):
    """Niveles y diámetro del tanque, con el volumen útil a la vista.

    El volumen útil se enseña calculado y no se pide, porque es consecuencia de
    los otros tres: pedirlo por separado invita a que no cuadren.
    """

    def __init__(self, padre, tanque: Optional[Tanque] = None):
        super().__init__(padre)
        self.setWindowTitle(tr("Tanque"))
        base = tanque or Tanque()

        raiz = QVBoxLayout(self)
        form = QFormLayout()

        self.txt_nombre = QLineEdit()
        self.txt_nombre.setPlaceholderText(tr("tanque de regulación"))
        form.addRow(tr("Descripción"), self.txt_nombre)

        self.spn_ini = self._metros(base.nivel_inicial, tr("nivel de partida del agua"))
        form.addRow(tr("Nivel inicial"), self.spn_ini)
        self.spn_min = self._metros(base.nivel_min, tr("por debajo no se puede sacar agua"))
        form.addRow(tr("Nivel mínimo"), self.spn_min)
        self.spn_max = self._metros(base.nivel_max, tr("el rebose"))
        form.addRow(tr("Nivel máximo"), self.spn_max)

        self.spn_diam = QDoubleSpinBox()
        self.spn_diam.setRange(0.1, 200.0)
        self.spn_diam.setDecimals(2)
        self.spn_diam.setSuffix(" m")
        self.spn_diam.setValue(base.diametro)
        self.spn_diam.setToolTip(tr("Diámetro interior, con sección circular."))
        form.addRow(tr("Diámetro"), self.spn_diam)

        self.spn_vmin = QDoubleSpinBox()
        self.spn_vmin.setRange(0.0, 1e6)
        self.spn_vmin.setDecimals(2)
        self.spn_vmin.setSuffix(" m³")
        self.spn_vmin.setValue(base.volumen_min)
        form.addRow(tr("Volumen mínimo"), self.spn_vmin)
        raiz.addLayout(form)

        self.lbl_volumen = QLabel()
        self.lbl_volumen.setWordWrap(True)
        raiz.addWidget(self.lbl_volumen)

        self.lbl_aviso = QLabel()
        self.lbl_aviso.setWordWrap(True)
        self.lbl_aviso.setStyleSheet(estilo.css("aviso"))
        raiz.addWidget(self.lbl_aviso)

        for w in (self.spn_ini, self.spn_min, self.spn_max, self.spn_diam):
            w.valueChanged.connect(self._refrescar)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)
        self._refrescar()

    def _metros(self, valor: float, ayuda: str) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(0.0, 200.0)
        w.setDecimals(2)
        w.setSuffix(tr(" m sobre el fondo"))
        w.setValue(valor)
        w.setToolTip(ayuda + tr(". Se mide desde el fondo, como en EPANET."))
        return w

    def _refrescar(self, *_a):
        t = self.tanque()
        self.lbl_volumen.setText(
            tr("Volumen útil entre el mínimo y el máximo: <b>{t_volumen_util_m3:.1f} m³</b> (sección {t_area_m2:.1f} m²).").format(t_volumen_util_m3=t.volumen_util_m3(), t_area_m2=t.area_m2)
        )
        self.lbl_aviso.setText("; ".join(t.problemas()))

    def tanque(self) -> Tanque:
        return Tanque(
            nivel_inicial=self.spn_ini.value(),
            nivel_min=self.spn_min.value(),
            nivel_max=self.spn_max.value(),
            diametro=self.spn_diam.value(),
            volumen_min=self.spn_vmin.value(),
        )

    def nombre(self) -> str:
        return self.txt_nombre.text().strip()


class DialogoValvula(QDialog):
    """Tipo, consigna y diámetro de la válvula.

    La consigna cambia de unidad con el tipo —m.c.a. en la reductora, L/s en la
    limitadora de caudal, un coeficiente K en la estranguladora—, así que el
    sufijo del cuadro se reescribe al cambiar el desplegable. Poner «m» fijo
    sería invitar a teclear 20 metros donde tocan 20 litros por segundo.
    """

    def __init__(self, padre, tipo: Optional[TipoValvula] = None, consigna: float = 20.0,
                 diametro_mm: float = 0.0):
        super().__init__(padre)
        self.setWindowTitle(tr("Válvula"))

        raiz = QVBoxLayout(self)
        form = QFormLayout()

        self.cmb_tipo = QComboBox()
        for t in ORDEN_VALVULAS:
            self.cmb_tipo.addItem(t.etiqueta, t)
        if tipo is not None:
            i = self.cmb_tipo.findData(tipo)
            if i >= 0:
                self.cmb_tipo.setCurrentIndex(i)
        form.addRow(tr("Tipo"), self.cmb_tipo)

        self.spn_consigna = QDoubleSpinBox()
        self.spn_consigna.setRange(-1e4, 1e4)
        self.spn_consigna.setDecimals(3)
        self.spn_consigna.setValue(consigna)
        form.addRow(tr("Consigna"), self.spn_consigna)

        self.spn_diam = QDoubleSpinBox()
        self.spn_diam.setRange(0.0, 5000.0)
        self.spn_diam.setDecimals(1)
        self.spn_diam.setSuffix(" mm")
        self.spn_diam.setValue(diametro_mm)
        self.spn_diam.setSpecialValueText(tr("el de la tubería"))
        self.spn_diam.setToolTip(
            tr("EPANET pide el diámetro de la válvula y de él saca la pérdida menor. "
            "No tiene por qué ser el de la tubería.")
        )
        form.addRow(tr("Diámetro"), self.spn_diam)

        self.spn_k = QDoubleSpinBox()
        self.spn_k.setRange(0.0, 100.0)
        self.spn_k.setDecimals(3)
        self.spn_k.setToolTip(
            tr("Pérdida menor de la propia válvula, aparte de lo que impone su "
            "consigna. En una TCV la consigna ya es un K: esto se suma.")
        )
        form.addRow(tr("K de accesorios"), self.spn_k)

        self.txt_curva = QLineEdit()
        self.txt_curva.setPlaceholderText("0,0; 5,3.5; 10,14")
        self.txt_curva.setToolTip(
            tr("Pares «x,y» separados por punto y coma. En la GPV son caudal (L/s) y "
            "pérdida (m); en la PCV, porcentaje de apertura y coeficiente K.")
        )
        form.addRow(tr("Curva"), self.txt_curva)

        self.txt_nombre = QLineEdit()
        self.txt_nombre.setPlaceholderText(tr("reguladora de la subunidad 3"))
        form.addRow(tr("Descripción"), self.txt_nombre)
        raiz.addLayout(form)

        self.lbl_ayuda = QLabel()
        self.lbl_ayuda.setWordWrap(True)
        raiz.addWidget(self.lbl_ayuda)

        self.cmb_tipo.currentIndexChanged.connect(self._refrescar)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)
        self._refrescar()

    #: Qué hace cada tipo, y si el solver interno la resuelve. Lo segundo importa
    #: tanto como lo primero: una FCV calculada como abierta da un número
    #: creíble y equivocado, y quien la coloca tiene que saberlo antes.
    AYUDA = {
        TipoValvula.PRV: (
            "Limita la presión <b>aguas abajo</b> al valor de la consigna. Es la "
            "reguladora de la entrada de una subunidad. La resuelve el solver interno."
        ),
        TipoValvula.PSV: (
            "Mantiene la presión <b>aguas arriba</b>. El solver interno la calcula "
            "abierta: para verla actuar, calcule con EPANET."
        ),
        TipoValvula.PBV: (
            "Se come una pérdida fija, la que diga la consigna. La resuelve el "
            "solver interno."
        ),
        TipoValvula.FCV: (
            "Limita el caudal que pasa. El solver interno la calcula abierta, y si "
            "el caudal de diseño supera la consigna EPANET da presiones absurdas: "
            "ponga la consigna en el caudal de la subunidad, no por debajo."
        ),
        TipoValvula.TCV: (
            "Estrangula: la consigna es el coeficiente <b>K</b> de pérdida local, "
            "no una presión. La resuelve el solver interno."
        ),
        TipoValvula.GPV: (
            "Sigue la <b>curva de pérdida</b> que se escriba abajo, en pares "
            "«caudal L/s, pérdida m». <b>Sin curva no se puede escribir</b>: en el "
            ".INP su consigna es el nombre de la curva y no un número, y poner un "
            "número ahí hace que EPANET rechace el archivo entero. El solver "
            "interno la calcula <b>abierta</b>."
        ),
        TipoValvula.PCV: (
            "La consigna es el <b>porcentaje de apertura</b> y la curva relaciona "
            "esa apertura con el coeficiente K. Es de EPANET 2.3 en adelante. El "
            "solver interno la calcula <b>abierta</b>, y en las pruebas contra "
            "EPANET 2.3.5 una PCV leída del .INP solo llegó a cerrar del todo al "
            "0 %: si va a usarla, revísela en EPANET después de abrir el archivo."
        ),
    }

    def _refrescar(self, *_a):
        from ..core.red import VALVULAS_CON_CURVA

        t = self.tipo()
        self.spn_consigna.setSuffix(f" {t.unidad_consigna}")
        # en la GPV la consigna no significa nada: la manda la curva
        self.spn_consigna.setEnabled(t is not TipoValvula.GPV)
        self.txt_curva.setEnabled(t in VALVULAS_CON_CURVA)
        self.lbl_ayuda.setText(self.AYUDA.get(t, ""))

    def tipo(self) -> TipoValvula:
        return self.cmb_tipo.currentData()

    def consigna(self) -> float:
        return self.spn_consigna.value()

    def diametro_mm(self) -> float:
        return self.spn_diam.value()

    def k_local(self) -> float:
        return self.spn_k.value()

    def curva(self) -> str:
        return self.txt_curva.text().strip()

    def nombre(self) -> str:
        return self.txt_nombre.text().strip()
