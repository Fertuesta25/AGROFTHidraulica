"""Orden del tabulador: de arriba abajo y de izquierda a derecha, como se lee.

Qt encadena el foco en el orden en que se crearon los controles. En el panel
los grupos de cada herramienta se crean una vez y se colocan después según la
herramienta (la capa de referencia, por ejemplo, se creó antes que el lateral
pero va debajo), así que Tab saltaba hacia arriba y hacia abajo. Aquí se
rehace la cadena con la posición real de cada control en pantalla.
"""

from __future__ import annotations

from typing import List

from qgis.PyQt.QtCore import QPoint, Qt
from qgis.PyQt.QtWidgets import QAbstractSpinBox, QComboBox, QWidget

#: dos controles a menos de esto en vertical están en la misma fila
TOLERANCIA_FILA = 8


def _tab_focus() -> int:
    fp = getattr(Qt, "FocusPolicy", Qt)
    return getattr(fp, "TabFocus")


def _dentro_de_compuesto(w: QWidget, raiz: QWidget) -> bool:
    """El editor de un número o de un desplegable: lo maneja su dueño."""
    p = w.parentWidget()
    while p is not None and p is not raiz:
        if isinstance(p, (QAbstractSpinBox, QComboBox)):
            return True
        p = p.parentWidget()
    return False


def enfocables(raiz: QWidget) -> List[QWidget]:
    """Los controles de `raiz` que Tab visita ahora (visibles y activos)."""
    marca = _tab_focus()
    out = []
    for w in raiz.findChildren(QWidget):
        try:
            if not (w.focusPolicy() & marca):
                continue
        except TypeError:
            if not (int(w.focusPolicy().value) & int(marca.value)):
                continue
        if not w.isVisibleTo(raiz) or not w.isEnabled() or _dentro_de_compuesto(w, raiz):
            continue
        out.append(w)
    return out


def ordenar_tabulacion(raiz: QWidget) -> List[QWidget]:
    """Encadena los controles visibles de `raiz` en orden de lectura."""
    ws = enfocables(raiz)
    if len(ws) < 2:
        return ws
    posiciones = {id(w): w.mapTo(raiz, QPoint(0, 0)) for w in ws}
    # filas: se ordena por y y se agrupan las que caen a menos de la tolerancia
    por_y = sorted(ws, key=lambda w: posiciones[id(w)].y())
    filas, fila, y0 = [], [], None
    for w in por_y:
        y = posiciones[id(w)].y()
        if y0 is not None and y - y0 > TOLERANCIA_FILA:
            filas.append(fila)
            fila = []
        if not fila:
            y0 = y
        fila.append(w)
    if fila:
        filas.append(fila)
    orden = [w for f in filas for w in sorted(f, key=lambda w: posiciones[id(w)].x())]
    for a, b in zip(orden, orden[1:]):
        QWidget.setTabOrder(a, b)
    return orden
