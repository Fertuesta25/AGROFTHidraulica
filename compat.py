"""Capa de compatibilidad Qt5/Qt6 y QGIS 3/4.

En Qt6 (QGIS 4.x) los enumerados dejaron de ser accesibles sin su clase:
`Qt.LeftDockWidgetArea` pasó a ser `Qt.DockWidgetArea.LeftDockWidgetArea`, y lo
mismo con los enumerados de QGIS. Además `QAction` se mudó de QtWidgets a QtGui,
y los tipos de campo pasaron de `QVariant.Type` a `QMetaType.Type`.

Este módulo resuelve cada nombre buscándolo primero directamente en la clase y,
si no está, dentro de sus clases anidadas. Así el mismo código corre en QGIS
3.28 (PyQt5) y en QGIS 4.x (PyQt6) sin ramas por versión.
"""

from __future__ import annotations

from typing import Any, Optional

from qgis.PyQt.QtCore import Qt

# --- QAction: QtWidgets en Qt5, QtGui en Qt6 -------------------------------
try:
    from qgis.PyQt.QtGui import QAction  # type: ignore  # noqa: F401
except ImportError:  # pragma: no cover - solo en Qt5
    from qgis.PyQt.QtWidgets import QAction  # type: ignore  # noqa: F401


# --- objetos destruidos por C++ --------------------------------------------
try:
    from qgis.PyQt import sip  # type: ignore
except ImportError:  # pragma: no cover
    try:
        import sip  # type: ignore
    except ImportError:  # pragma: no cover
        sip = None  # type: ignore


def vivo(objeto: Any) -> bool:
    """True si el objeto Qt todavía existe del lado de C++.

    Tras un `deleteLater()` el envoltorio de Python sobrevive pero el objeto de
    C++ ya no: tocarlo lanza RuntimeError. Esto pasa sobre todo al recargar el
    plugin, cuando una señal de QGIS conserva una referencia a la instancia
    anterior.
    """
    if objeto is None:
        return False
    if sip is None:
        return True
    try:
        return not sip.isdeleted(objeto)
    except TypeError:
        # No es un objeto envuelto por sip, así que no hay nada del lado de C++
        # que pueda estar destruido: está vivo por definición.
        return True
    except RuntimeError:
        return False


def _atributo_o_nada(objeto, nombre):
    """getattr que no explota: algunas propiedades de Qt fallan al leerlas."""
    try:
        return getattr(objeto, nombre)
    except Exception:  # noqa: BLE001
        return None


def buscar_enum(clase: Any, nombre: str) -> Optional[Any]:
    """Devuelve `clase.nombre` o `clase.<Anidada>.nombre`, lo primero que exista."""
    valor = getattr(clase, nombre, None)
    if valor is not None:
        return valor
    for atributo in dir(clase):
        if atributo.startswith("_"):
            continue
        anidada = _atributo_o_nada(clase, atributo)
        if isinstance(anidada, type):
            valor = getattr(anidada, nombre, None)
            if valor is not None:
                return valor
    return None


def enum(clase: Any, *nombres: str) -> Any:
    """Primer nombre que se encuentre, probando varias grafías.

    Ejemplo: enum(QgsWkbTypes, "PointGeometry", "Point") cubre el cambio de
    nombre de los tipos de geometría entre QGIS 3 y 4.
    """
    for nombre in nombres:
        valor = buscar_enum(clase, nombre)
        if valor is not None:
            return valor
    raise AttributeError(
        f"{getattr(clase, '__name__', clase)} no tiene ninguno de: {', '.join(nombres)}"
    )


def qt(*nombres: str) -> Any:
    """Constante del espacio de nombres Qt, con o sin enumerado anidado."""
    return enum(Qt, *nombres)


# --- constantes de Qt usadas por el plugin ---------------------------------

DOCK_IZQUIERDA = qt("LeftDockWidgetArea")
DOCK_DERECHA = qt("RightDockWidgetArea")
CURSOR_CRUZ = qt("CrossCursor")
CURSOR_ESPERA = qt("WaitCursor")
LINEA_DISCONTINUA = qt("DashLine")
BOTON_IZQUIERDO = qt("LeftButton")
BOTON_DERECHO = qt("RightButton")
TECLA_ESC = qt("Key_Escape")
TECLA_H = qt("Key_H")
TECLA_RETROCESO = qt("Key_Backspace")
TECLA_SUPRIMIR = qt("Key_Delete")
TECLA_ENTER = qt("Key_Return")
TECLA_ENTER_NUM = qt("Key_Enter")


# --- geometría --------------------------------------------------------------


def wkb(nombre: str) -> Any:
    """Tipo WKB (Point, LineString...) en QGIS 3 o 4."""
    from qgis.core import QgsWkbTypes

    valor = buscar_enum(QgsWkbTypes, nombre)
    if valor is not None:
        return valor
    from qgis.core import Qgis

    return enum(Qgis, nombre)


def tipo_geometria(nombre: str) -> Any:
    """Tipo de geometría: 'Point' o 'Line'.

    QGIS 3: QgsWkbTypes.PointGeometry — QGIS 4: Qgis.GeometryType.Point.
    """
    from qgis.core import QgsWkbTypes

    valor = buscar_enum(QgsWkbTypes, f"{nombre}Geometry")
    if valor is not None:
        return valor
    from qgis.core import Qgis

    grupo = getattr(Qgis, "GeometryType", None)
    if grupo is not None:
        valor = getattr(grupo, nombre, None)
        if valor is not None:
            return valor
    raise AttributeError(f"No se encontró el tipo de geometría '{nombre}'.")


# --- campos de capa ---------------------------------------------------------


def _tipos_candidatos(tipo: str):
    """Valores posibles para el tipo de campo, en orden de preferencia."""
    equivalencias = {
        "str": ("QString", "String"),
        "double": ("Double", "Double"),
        "int": ("Int", "Int"),
        "bool": ("Bool", "Bool"),
    }
    meta, variante = equivalencias[tipo]
    candidatos = []
    try:
        from qgis.PyQt.QtCore import QMetaType

        valor = buscar_enum(QMetaType, meta)
        if valor is not None:
            candidatos.append(valor)
    except ImportError:
        pass
    try:
        from qgis.PyQt.QtCore import QVariant

        valor = buscar_enum(QVariant, variante)
        if valor is not None:
            candidatos.append(valor)
    except ImportError:
        pass
    return candidatos


def crear_campo(nombre: str, tipo: str, largo: int = 0, precision: int = 0):
    """QgsField compatible con ambas versiones.

    `tipo` es una de las cadenas 'str', 'double', 'int', 'bool'.
    """
    from qgis.core import QgsField

    ultimo_error: Optional[Exception] = None
    for candidato in _tipos_candidatos(tipo):
        for kwargs in ({"len": largo, "prec": precision}, {}):
            try:
                return QgsField(nombre, candidato, **kwargs)
            except (TypeError, ValueError) as exc:
                ultimo_error = exc
    raise TypeError(f"No se pudo crear el campo '{nombre}' ({tipo}): {ultimo_error}")
