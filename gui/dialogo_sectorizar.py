"""La ventana de «Sectorizar»: qué manda el tamaño y hacia dónde se corta.

Se abre con la línea de referencia ya dibujada y el lote ya elegido, así que lo
único que queda por decir es cuánto y cómo. Las tres cosas que se preguntan
—criterio, sentido de los cortes y qué hacer con los retales— tienen respuesta
por omisión, de modo que se puede aceptar sin leer nada y salir algo razonable.

Enseña la cuenta antes de hacerla: «unos 12 sectores de 0.67 ha» se recalcula
mientras se teclea. Sectorizar borra el lote y escribe doce polígonos; verlo
antes de aceptar evita la mitad de los deshacer. Va con «unos» a propósito: el
número es un objetivo, no un contrato, porque la forma del sector manda sobre
la cuenta.
"""

from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

from ..compat import buscar_enum
from ..core import sectorizar as sec

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")

CRITERIOS = [
    (sec.POR_NUMERO, "Número de sectores"),
    (sec.POR_SUPERFICIE, "Superficie por sector"),
    (sec.POR_SEPARACION, "Separación entre cortes"),
]

SIN_CARRETERA = "ninguna"
CARRETERA_DIBUJADA = "dibujar"
CARRETERA_DE_CAPA = "capa"

CARRETERA = [
    (SIN_CARRETERA, "Ninguna"),
    (CARRETERA_DIBUJADA, "Dibujarla ahora sobre el mapa"),
    (CARRETERA_DE_CAPA, "Tomarla de una capa de líneas"),
]

MODOS = [
    (sec.REJILLA, "Rejilla: cortes en los dos sentidos"),
    (sec.FRANJAS_PARALELAS, "Franjas paralelas a la línea"),
    (sec.FRANJAS_PERPENDICULARES, "Franjas perpendiculares a la línea"),
]

AYUDA_CRITERIO = {
    sec.POR_NUMERO: (
        "El lote se parte en <b>aproximadamente</b> ese número de sectores. Si "
        "el número exacto obligara a sectores en forma de tira, se ajusta: más "
        "vale un sector de menos que uno de veinte metros de ancho."
    ),
    sec.POR_SUPERFICIE: (
        "Cada sector <b>entero</b> mide lo que se pida; los del borde, lo que "
        "deje el lindero. Ninguno sale mayor, que es lo que importa cuando el "
        "tamaño lo manda el caudal del hidrante."
    ),
    sec.POR_SEPARACION: (
        "Cortes cada tantos metros, y <b>la línea dibujada es uno de ellos</b>: "
        "póngala en el camino o en la línea de palmas que quiera respetar."
    ),
}


class DialogoSectorizar(QDialog):
    """Opciones del reparto, con la cuenta a la vista."""

    def __init__(
        self,
        padre,
        area_ha: float,
        opciones: Optional[sec.Opciones] = None,
        azimut: float = 0.0,
    ):
        super().__init__(padre)
        self.setWindowTitle("Sectorizar el lote")
        self.area_ha = max(0.0, float(area_ha))
        base = opciones or sec.Opciones()

        raiz = QVBoxLayout(self)
        form = QFormLayout()

        self.lbl_lote = QLabel(f"Lote de <b>{self.area_ha:.2f} ha</b>.")
        raiz.addWidget(self.lbl_lote)

        self.spn_azimut = QDoubleSpinBox()
        self.spn_azimut.setRange(0.0, 359.99)
        self.spn_azimut.setDecimals(2)
        self.spn_azimut.setSuffix(" °")
        self.spn_azimut.setWrapping(True)
        self.spn_azimut.setValue(round(float(azimut) % 360.0, 2))
        self.spn_azimut.setToolTip(
            "Azimut de la línea que acaba de dibujar, en grados desde el norte. "
            "Se puede corregir a mano: si sabe que la calle de palmas va a 37°, "
            "escríbalo y la rejilla sale exacta sin depender del pulso."
        )
        form.addRow("Dirección (azimut)", self.spn_azimut)

        self.cmb_criterio = QComboBox()
        for clave, texto in CRITERIOS:
            self.cmb_criterio.addItem(texto, clave)
        self._elegir(self.cmb_criterio, base.criterio)
        form.addRow("Qué manda", self.cmb_criterio)

        self.spn_numero = QSpinBox()
        self.spn_numero.setRange(1, 500)
        self.spn_numero.setValue(max(1, int(base.numero)))
        self.spn_numero.setSuffix(" sectores")
        form.addRow("Número", self.spn_numero)

        self.spn_area = QDoubleSpinBox()
        self.spn_area.setRange(0.01, 1000.0)
        self.spn_area.setDecimals(2)
        self.spn_area.setSuffix(" ha")
        self.spn_area.setValue(base.superficie_ha)
        form.addRow("Superficie", self.spn_area)

        self.spn_sep_v = self._metros(base.separacion_v, "entre cortes paralelos a la línea")
        form.addRow("Separación ⟂ a la línea", self.spn_sep_v)
        self.spn_sep_u = self._metros(base.separacion_u, "entre cortes perpendiculares")
        form.addRow("Separación ∥ a la línea", self.spn_sep_u)

        self.cmb_modo = QComboBox()
        for clave, texto in MODOS:
            self.cmb_modo.addItem(texto, clave)
        self._elegir(self.cmb_modo, base.modo)
        form.addRow("Cortes", self.cmb_modo)

        self.spn_calle_par = self._metros_calle(
            base.calle_paralela, "que corren en el sentido de la línea"
        )
        form.addRow("Calles ∥ a la línea", self.spn_calle_par)
        self.spn_calle_perp = self._metros_calle(
            base.calle_perpendicular, "que cruzan la línea"
        )
        form.addRow("Calles ⟂ a la línea", self.spn_calle_perp)

        self.chk_capa_calles = QCheckBox("Guardar las calles en su propia capa")
        self.chk_capa_calles.setChecked(True)
        self.chk_capa_calles.setToolTip(
            "Una capa riego_calles con cada calle, su ancho, su largo y su "
            "superficie: sirve para el metrado de afirmado y para trazar la "
            "matriz por ellas. Sin esto, la calle es solo el hueco."
        )

        self.cmb_carretera = QComboBox()
        for clave, texto in CARRETERA:
            self.cmb_carretera.addItem(texto, clave)
        form.addRow("Carretera principal", self.cmb_carretera)

        self.spn_carretera = self._metros_calle(6.0, "de la carretera principal")
        self.spn_carretera.setMinimum(0.5)
        form.addRow("Ancho de la carretera", self.spn_carretera)

        self.spn_retal = QSpinBox()
        self.spn_retal.setRange(0, 90)
        self.spn_retal.setSuffix(" % del sector entero")
        self.spn_retal.setValue(int(round(base.fraccion_retal * 100)))
        self.spn_retal.setToolTip(
            "Los recortes que deja el lindero por debajo de este tamaño se funden "
            "con el sector contiguo. Con 0 no se funde ninguno."
        )
        form.addRow("Fundir retales bajo", self.spn_retal)

        self.txt_prefijo = QLineEdit(base.prefijo)
        self.txt_prefijo.setPlaceholderText("S")
        self.txt_prefijo.setToolTip("Los sectores se llamarán S1, S2, S3…")
        form.addRow("Prefijo", self.txt_prefijo)

        self.chk_borrar = QCheckBox("Borrar el lote original al partirlo")
        self.chk_borrar.setChecked(True)
        self.chk_borrar.setToolTip(
            "Sin esto, el lote entero se queda encima de sus propios sectores y "
            "todo lo que busque «el sector de este punto» encontrará dos."
        )
        raiz.addLayout(form)
        raiz.addWidget(self.chk_capa_calles)
        raiz.addWidget(self.chk_borrar)

        self.lbl_cuenta = QLabel()
        self.lbl_cuenta.setWordWrap(True)
        raiz.addWidget(self.lbl_cuenta)

        self.lbl_ayuda = QLabel()
        self.lbl_ayuda.setWordWrap(True)
        self.lbl_ayuda.setStyleSheet("color:#555;")
        raiz.addWidget(self.lbl_ayuda)

        for w in (self.cmb_criterio, self.cmb_modo, self.cmb_carretera):
            w.currentIndexChanged.connect(self._refrescar)
        for w in (
            self.spn_numero, self.spn_area, self.spn_sep_u, self.spn_sep_v,
            self.spn_calle_par, self.spn_calle_perp,
        ):
            w.valueChanged.connect(self._refrescar)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)
        self._refrescar()

    # -- construcción ----------------------------------------------------

    def _metros_calle(self, valor: float, ayuda: str) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(0.0, 100.0)
        w.setDecimals(1)
        w.setSuffix(" m")
        w.setValue(valor)
        w.setSpecialValueText("sin calle")
        w.setToolTip(
            "Ancho de las calles " + ayuda + ". Se descuenta de los sectores, y "
            "la rejilla se separa lo necesario para que el sector SEMBRADO siga "
            "midiendo lo pedido."
        )
        return w

    def _metros(self, valor: float, ayuda: str) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(1.0, 100_000.0)
        w.setDecimals(1)
        w.setSuffix(" m")
        w.setValue(valor)
        w.setToolTip("Distancia " + ayuda + ".")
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
        self.spn_carretera.setEnabled(self.cmb_carretera.currentData() != SIN_CARRETERA)
        self.lbl_ayuda.setText(AYUDA_CRITERIO.get(criterio, ""))
        self.lbl_cuenta.setText(self._cuenta())

    def _cuenta(self) -> str:
        """La estimación previa. Con la separación no se puede: depende del lote."""
        criterio = self.cmb_criterio.currentData()
        if criterio == sec.POR_SEPARACION:
            return (
                "Con separación fija, cuántos salgan depende de la forma del lote. "
                "Los del borde serán más pequeños."
            )
        if self.area_ha <= 0:
            return ""
        if criterio == sec.POR_NUMERO:
            cuantos = self.spn_numero.value()
        else:
            cuantos = max(1, int(round(self.area_ha / max(0.01, self.spn_area.value()))))
        tamano = (
            self.spn_area.value()
            if criterio == sec.POR_SUPERFICIE
            else self.area_ha / cuantos
        )
        texto = (
            f"Sectores <b>sembrados</b> de unas <b>{tamano:.2f} ha</b>, y unos "
            f"<b>{cuantos}</b> en total. Los del borde salen menores; ninguno "
            "mayor. La rejilla se ajusta para que no salgan tiras."
        )
        if self.spn_calle_par.value() > 0 or self.spn_calle_perp.value() > 0:
            texto += (
                " Las calles se descuentan aparte, así que el lote dará algún "
                "sector menos."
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
        )

    def azimut(self) -> float:
        """La dirección definitiva de la rejilla, en grados desde el norte."""
        return self.spn_azimut.value()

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
    kilómetros de línea, y restarlos del lote no tendría sentido.
    """

    def __init__(self, padre, capas):
        super().__init__(padre)
        self.setWindowTitle("Carretera principal")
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
        form.addRow("Capa de líneas", self.cmb_capa)

        self.chk_solo_seleccion = QCheckBox("Usar solo lo seleccionado")
        self.chk_solo_seleccion.setChecked(True)
        raiz.addLayout(form)
        raiz.addWidget(self.chk_solo_seleccion)

        aviso = QLabel(
            "Se toma la primera línea que valga. Si la capa trae muchas vías, "
            "seleccione en el mapa la que cruza el lote."
        )
        aviso.setWordWrap(True)
        aviso.setStyleSheet("color:#555;")
        raiz.addWidget(aviso)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)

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
