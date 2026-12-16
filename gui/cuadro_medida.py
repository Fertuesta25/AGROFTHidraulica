"""El cuadro flotante que acompaña al cursor mientras se dibuja a medida.

Es la entrada dinámica de un CAD: la distancia y el azimut se leen donde está
mirando el ojo, que es la punta del cursor, y no en la barra de estado, a un
palmo de distancia y en letra pequeña. Con la mano en el ratón y el número en la
otra punta de la pantalla, teclear una medida obliga a mirar dos sitios a la vez.

El cuadro NO recibe el teclado ni el ratón. Las teclas las sigue capturando la
herramienta del mapa, que es donde ya estaban probadas, y el cuadro solo enseña
lo que hay. Tomar el foco habría sido la forma más rápida de romper Esc y
Retroceso, que es lo que el usuario usa para corregirse.
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QFrame, QLabel, QVBoxLayout

from ..compat import buscar_enum
from ..core.i18n import tr

#: Separación entre la punta del cursor y la esquina del cuadro, en píxeles.
DESPLAZAMIENTO = (18, 18)

#: Margen que se respeta contra el borde del lienzo al reposicionarlo.
MARGEN = 6

ESTILO = """
QFrame#agroftMedida {
    background: rgba(17, 24, 39, 232);
    border: 1px solid rgba(224, 138, 30, 235);
    border-radius: 5px;
}
QLabel { color: #f8fafc; }
QLabel#agroftMedidaTitulo { font-size: 13px; font-weight: bold; }
QLabel#agroftMedidaDato { font-size: 11px; color: #cbd5e1; }
QLabel#agroftMedidaAyuda { font-size: 10px; color: #94a3b8; }
"""


def lineas_de_medida(
    tecleado: str = "",
    fija: float = 0.0,
    largo: float = 0.0,
    azimut: Optional[float] = None,
    total: float = 0.0,
    tramos: int = 0,
    paso_azimut: float = 15.0,
) -> List[str]:
    """Lo que dice el cuadro. Sin Qt, para poder comprobarlo con números.

    La primera línea es la que se mira: lo que se está tecleando si hay algo a
    medio escribir, la medida fija si está puesta, y si no, lo que mide el
    segmento en curso. La última es el recordatorio de las teclas, que cambia
    según lo que se pueda hacer en ese momento.
    """
    lineas: List[str] = []
    if tecleado:
        lineas.append(f"{tecleado}▏m")
    elif fija > 0:
        lineas.append(f"{fija:g} m fijos")
    else:
        lineas.append(f"{largo:,.2f} m".replace(",", " "))

    if azimut is not None:
        lineas.append(tr("Azimut {azimut:.1f}°").format(azimut=azimut))
    if tramos >= 2:
        lineas.append(tr("Total {total:,.2f} m en {tramos} tramos").format(total=total, tramos=tramos).replace(",", " "))

    if tecleado:
        lineas.append(tr("Intro clava el vértice · Esc descarta lo tecleado"))
    elif fija > 0:
        lineas.append(
            tr("Teclee otra medida e Intro · Ctrl libera · Mayús {paso_azimut:g}°").format(paso_azimut=paso_azimut)
        )
    else:
        lineas.append(
            tr("Teclee los metros e Intro · Mayús ajusta a {paso_azimut:g}°").format(paso_azimut=paso_azimut)
        )
    return lineas


class CuadroMedida(QFrame):
    """Cuadro flotante sobre el lienzo. Se crea una vez y se muestra y oculta."""

    def __init__(self, lienzo):
        super().__init__(lienzo)
        self.setObjectName("agroftMedida")
        self.setStyleSheet(ESTILO)
        self._sin_foco()
        self._etiquetas: List[QLabel] = []
        caja = QVBoxLayout(self)
        caja.setContentsMargins(9, 6, 9, 6)
        caja.setSpacing(1)
        for nombre in ("agroftMedidaTitulo", "agroftMedidaDato", "agroftMedidaDato",
                       "agroftMedidaAyuda"):
            etiqueta = QLabel("", self)
            etiqueta.setObjectName(nombre)
            etiqueta.hide()
            caja.addWidget(etiqueta)
            self._etiquetas.append(etiqueta)
        self.hide()

    def _sin_foco(self) -> None:
        """Ni teclado ni ratón: solo enseña. Ver la cabecera del módulo."""
        sin_foco = buscar_enum(Qt, "NoFocus")
        if sin_foco is not None:
            self.setFocusPolicy(sin_foco)
        transparente = buscar_enum(Qt, "WA_TransparentForMouseEvents")
        if transparente is not None:
            self.setAttribute(transparente, True)

    # ------------------------------------------------------------------

    def texto(self) -> str:
        """Lo que se lee ahora mismo, en una cadena. Para poder comprobarlo."""
        return "\n".join(e.text() for e in self._etiquetas if e.text())

    def poner(self, lineas: Sequence[str]) -> None:
        """Escribe las líneas; la última siempre es la ayuda de las teclas.

        Con menos líneas que huecos, los de en medio se ocultan en vez de
        quedarse con el texto anterior, que es como se enseñan datos viejos.
        """
        textos = list(lineas)
        if not textos:
            self.ocultar()
            return
        ayuda = textos[-1]
        datos = textos[:-1]
        casillas = self._etiquetas[:-1]
        for i, etiqueta in enumerate(casillas):
            valor = datos[i] if i < len(datos) else ""
            etiqueta.setText(valor)
            etiqueta.setVisible(bool(valor))
        self._etiquetas[-1].setText(ayuda)
        self._etiquetas[-1].setVisible(bool(ayuda))
        self.adjustSize()

    def colocar(self, punto) -> None:
        """Junto al cursor, y siempre dentro del lienzo.

        Cerca del borde derecho o inferior el cuadro se pasaría de largo y
        quedaría medio cortado, justo cuando se dibuja hacia fuera del mapa. Ahí
        se le da la vuelta al desplazamiento.
        """
        if punto is None:
            return
        padre = self.parentWidget()
        dx, dy = DESPLAZAMIENTO
        x, y = punto.x() + dx, punto.y() + dy
        ancho, alto = self.width(), self.height()
        if padre is not None:
            limite_x, limite_y = padre.width(), padre.height()
            if x + ancho > limite_x - MARGEN:
                x = punto.x() - dx - ancho
            if y + alto > limite_y - MARGEN:
                y = punto.y() - dy - alto
            x = max(MARGEN, min(x, max(MARGEN, limite_x - ancho - MARGEN)))
            y = max(MARGEN, min(y, max(MARGEN, limite_y - alto - MARGEN)))
        self.move(int(x), int(y))

    def mostrar(self, lineas: Sequence[str], punto=None) -> None:
        self.poner(lineas)
        self.colocar(punto)
        self.show()
        self.raise_()

    def ocultar(self) -> None:
        self.hide()

    def desmontar(self) -> None:
        """Lo quita del lienzo. Al soltar la herramienta no puede quedar nada."""
        self.hide()
        try:
            self.setParent(None)
            self.deleteLater()
        except RuntimeError:  # pragma: no cover - ya destruido por C++
            pass
