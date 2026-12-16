"""Un campo de azimut que no redondea lo que se trazó en el mapa.

Un QDoubleSpinBox guarda el valor ya redondeado a sus decimales: una calle
trazada a 57.23461° volvía como 57.2°, y en 300 m de lateral eso son 18 cm de
desvío. Aquí el campo muestra cuatro decimales y, mientras nadie lo toque,
`exacto()` devuelve el ángulo con todos los suyos. Si se escribe otro valor a
mano, manda lo escrito.
"""

from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtWidgets import QDoubleSpinBox

DECIMALES = 4


class CampoAzimut(QDoubleSpinBox):

    def __init__(self, maximo: float = 180.0, padre=None):
        super().__init__(padre)
        self._modulo = maximo
        self._exacto: Optional[float] = None
        self.setDecimals(DECIMALES)
        self.setRange(0.0, maximo - 10 ** -DECIMALES)
        self.setSuffix(" °")
        self.setWrapping(True)

    def poner(self, azimut: float) -> None:
        """Pone un ángulo calculado (de un trazo, de las filas) sin perder decimales."""
        exacto = float(azimut) % self._modulo
        mostrado = round(exacto, DECIMALES)
        if mostrado >= self._modulo:          # 179.99996 se mostraría como 180
            exacto = mostrado = 0.0
        self._exacto = exacto
        if abs(self.value() - mostrado) < 1e-12:
            # setValue no avisaría: el número a la vista no cambia, pero el
            # exacto sí pudo cambiar y quien escuche tiene que enterarse
            self.valueChanged.emit(self.value())
        else:
            self.setValue(mostrado)

    def exacto(self) -> float:
        """El ángulo trazado con todos sus decimales, o el escrito a mano."""
        if self._exacto is not None and abs(self.value() - round(self._exacto, DECIMALES)) < 1e-9:
            return self._exacto
        return self.value()
