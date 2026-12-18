"""Dónde va el panel del plugin, y que vuelva a ir ahí (0.141.0).

QGIS guarda la disposición de sus paneles al cerrar, pero el del plugin se crea
después, al cargar los complementos, y esa disposición ya no le llega. Aquí se
recuerda por cuenta propia: el lado de la ventana, si estaba suelto (y dónde),
y con qué paneles compartía pestañas. Al abrir QGIS se pone igual.
"""

from __future__ import annotations

from typing import List, Optional

from ..compat import DOCK_DERECHA, vivo

CLAVE = "agroft_hidraulica/panel/"
NOMBRE = "AgroftRiegoPanel"


def _ajustes():
    from qgis.core import QgsSettings

    return QgsSettings()


def _entero(valor, por_omision: int) -> int:
    try:
        return int(getattr(valor, "value", valor))
    except (TypeError, ValueError):
        return por_omision


def _area_numero(area) -> int:
    return _entero(area, _entero(DOCK_DERECHA, 2))


def _area_de_numero(numero: int):
    from qgis.PyQt.QtCore import Qt

    enumerado = getattr(Qt, "DockWidgetArea", Qt)
    for nombre in ("LeftDockWidgetArea", "RightDockWidgetArea", "TopDockWidgetArea",
                   "BottomDockWidgetArea"):
        valor = getattr(enumerado, nombre, None)
        if valor is not None and _entero(valor, -1) == numero:
            return valor
    return DOCK_DERECHA


def guardar(ventana, panel) -> None:
    """Lo que hay que recordar del panel, tal como está ahora."""
    if not vivo(panel) or ventana is None:
        return
    try:
        s = _ajustes()
        flotante = bool(panel.isFloating())
        s.setValue(CLAVE + "flotante", flotante)
        if flotante:
            s.setValue(CLAVE + "geometria", panel.saveGeometry())
        else:
            s.setValue(CLAVE + "area", _area_numero(ventana.dockWidgetArea(panel)))
            vecinos = [w.objectName() for w in ventana.tabifiedDockWidgets(panel)
                       if w.objectName()]
            s.setValue(CLAVE + "pestanas", ",".join(vecinos))
    except (RuntimeError, AttributeError, TypeError):
        return


def leer():
    """(area, pestañas, flotante, geometría) guardados; el lado derecho si no hay nada."""
    try:
        s = _ajustes()
        area = _area_de_numero(_entero(s.value(CLAVE + "area", -1), -1))
        pestanas = [n for n in str(s.value(CLAVE + "pestanas", "") or "").split(",") if n]
        flotante = str(s.value(CLAVE + "flotante", "false")).lower() in ("true", "1")
        geometria = s.value(CLAVE + "geometria", None)
    except (RuntimeError, AttributeError, TypeError):
        return DOCK_DERECHA, [], False, None
    return area, pestanas, flotante, geometria


def colocar(iface, panel) -> None:
    """Pone el panel donde estuvo la última vez: suelto, o en su lado y junto a
    los paneles con los que compartía pestañas."""
    panel.setObjectName(NOMBRE)
    area, pestanas, flotante, geometria = leer()
    ventana = iface.mainWindow() if hasattr(iface, "mainWindow") else None
    puesto = False
    if pestanas and hasattr(iface, "addTabifiedDockWidget"):
        try:
            iface.addTabifiedDockWidget(area, panel, pestanas, False)
            puesto = True
        except (RuntimeError, TypeError, AttributeError):
            puesto = False
    if not puesto:
        iface.addDockWidget(area, panel)
        if ventana is not None and not pestanas:
            # sin nada guardado: junto a los paneles que ya hay en ese lado
            vecinos = _paneles_en(ventana, area, panel)
            if vecinos:
                try:
                    ventana.tabifyDockWidget(vecinos[0], panel)
                except (RuntimeError, TypeError, AttributeError):
                    pass
    if flotante:
        try:
            panel.setFloating(True)
            if geometria is not None:
                panel.restoreGeometry(geometria)
        except (RuntimeError, TypeError, AttributeError):
            pass
    if ventana is not None:
        try:
            panel.dockLocationChanged.connect(lambda *_a: guardar(ventana, panel))
            panel.topLevelChanged.connect(lambda *_a: guardar(ventana, panel))
        except (RuntimeError, TypeError, AttributeError):
            pass


def _paneles_en(ventana, area, excepto) -> List:
    try:
        from qgis.PyQt.QtWidgets import QDockWidget

        return [d for d in ventana.findChildren(QDockWidget)
                if d is not excepto and d.isVisible() and not d.isFloating()
                and _area_numero(ventana.dockWidgetArea(d)) == _area_numero(area)]
    except (RuntimeError, TypeError, AttributeError):
        return []


def traer(panel) -> Optional[bool]:
    """Lo pone al frente (si comparte pestañas, su pestaña)."""
    if not vivo(panel):
        return None
    try:
        panel.raise_()
        return True
    except (RuntimeError, AttributeError):
        return False
