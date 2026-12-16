"""El idioma, en la interfaz (0.131.0).

La interfaz se construye en español, como siempre, y con el plugin en inglés
se traduce después recorriendo los controles: su texto, su ayuda, el título de
los grupos y las pestañas, las opciones de los desplegables, los menús. Así no
hay que tocar las miles de líneas que la construyen, y lo que el catálogo aún
no tiene se queda en español en vez de romperse.

Lo que se rehace a mano mientras se usa (el nombre de la pestaña abierta, el
botón de Mensajes) pasa por `tr()` en su sitio.

Los desplegables se traducen con cuidado: solo las opciones que se reconocen
por su dato (`itemData`), nunca las que son su propio texto (un material del
catálogo, una unidad), porque ahí el texto es el valor.
"""

from __future__ import annotations

from enum import Enum

from ..core import i18n
from ..core.i18n import tr  # noqa: F401  (se reexporta)
from ..core.registro import silenciado

#: propiedades de texto que se traducen: (lectura, escritura)
_PROPIEDADES = (
    ("text", "setText"),
    ("toolTip", "setToolTip"),
    ("statusTip", "setStatusTip"),
    ("whatsThis", "setWhatsThis"),
    ("windowTitle", "setWindowTitle"),
    ("title", "setTitle"),
    ("placeholderText", "setPlaceholderText"),
    ("specialValueText", "setSpecialValueText"),
    ("suffix", "setSuffix"),
    ("prefix", "setPrefix"),
    ("accessibleName", "setAccessibleName"),
    ("accessibleDescription", "setAccessibleDescription"),
)
#: clases en las que `text` es lo que el usuario escribe, no un rótulo
_DE_ESCRITURA = ("QLineEdit", "QTextEdit", "QPlainTextEdit", "QTextBrowser",
                 "QAbstractSpinBox", "QComboBox")


def _es(objeto, nombres) -> bool:
    try:
        return any(objeto.inherits(n) for n in nombres)
    except (AttributeError, RuntimeError):
        return False


def _dato_simple(dato) -> bool:
    return isinstance(dato, (str, int, float, bool, Enum))


def _propiedades(objeto) -> int:
    cambios = 0
    escritura = _es(objeto, _DE_ESCRITURA)
    for leer, poner in _PROPIEDADES:
        if escritura and leer == "text":
            continue
        f, g = getattr(objeto, leer, None), getattr(objeto, poner, None)
        if not callable(f) or not callable(g):
            continue
        try:
            actual = f()
        except (TypeError, RuntimeError):
            continue
        if not isinstance(actual, str) or not actual:
            continue
        nuevo = tr(actual)
        if nuevo != actual:
            try:
                g(nuevo)
                cambios += 1
            except (TypeError, RuntimeError):
                continue
    return cambios


def _especiales(w) -> int:
    """Pestañas, desplegables, listas y cabeceras: textos que no son propiedades."""
    cambios = 0
    if _es(w, ("QTabWidget",)):
        for i in range(w.count()):
            for leer, poner in ((w.tabText, w.setTabText), (w.tabToolTip, w.setTabToolTip)):
                actual = leer(i)
                if actual and tr(actual) != actual:
                    poner(i, tr(actual))
                    cambios += 1
    elif _es(w, ("QComboBox",)):
        if not w.property("sin_traducir"):
            for i in range(w.count()):
                actual = w.itemText(i)
                if actual and _dato_simple(w.itemData(i)) and tr(actual) != actual:
                    w.setItemText(i, tr(actual))
                    cambios += 1
    elif _es(w, ("QListWidget",)):
        for i in range(w.count()):
            it = w.item(i)
            if it is not None and it.text() and tr(it.text()) != it.text():
                it.setText(tr(it.text()))
                cambios += 1
    elif _es(w, ("QTableWidget",)):
        for i in range(w.columnCount()):
            it = w.horizontalHeaderItem(i)
            if it is not None and it.text() and tr(it.text()) != it.text():
                _guardar_original(it)
                it.setText(tr(it.text()))
                cambios += 1
    return cambios


def _guardar_original(cabecera) -> None:
    """Deja el título en español en la cabecera (dato de usuario) antes de
    traducirla: hay tablas que buscan sus columnas por el título."""
    try:
        if not cabecera.data(256):
            cabecera.setData(256, cabecera.text())
    except (AttributeError, TypeError):
        pass


def traducir(*raices) -> int:
    """Traduce los controles y las acciones que cuelgan de `raices`. Cuántos
    textos cambió. En español no hace nada. Nunca lanza: un control raro se
    queda como estaba."""
    if i18n.idioma() == i18n.ES:
        return 0
    try:
        from qgis.PyQt.QtWidgets import QWidget
    except ImportError:                                   # pragma: no cover
        return 0
    from ..compat import QAction

    cambios, vistos = 0, set()
    for raiz in raices:
        if raiz is None:
            continue
        try:
            if isinstance(raiz, QAction):
                objetos = [raiz]
            else:
                objetos = [raiz] + list(raiz.findChildren(QWidget)) \
                    + list(raiz.findChildren(QAction))
                for w in list(objetos):
                    if isinstance(w, QWidget):
                        objetos.extend(w.actions())
        except RuntimeError:                              # ya destruido
            continue
        for o in objetos:
            if id(o) in vistos:
                continue
            vistos.add(id(o))
            try:
                cambios += _propiedades(o)
                if isinstance(o, QWidget):
                    cambios += _especiales(o)
            except Exception:  # noqa: BLE001  la traducción nunca bloquea
                silenciado()
    return cambios


def idioma_de_qgis() -> str:
    """El código de idioma con que corre QGIS («es», «en_US»…)."""
    try:
        from qgis.core import QgsSettings

        ajustes = QgsSettings()
        if ajustes.value("locale/overrideFlag", False, type=bool):
            codigo = ajustes.value("locale/userLocale", "", type=str)
            if codigo:
                return codigo
    except Exception:  # noqa: BLE001
        silenciado()
    try:
        from qgis.PyQt.QtCore import QLocale

        return QLocale.system().name()
    except Exception:  # noqa: BLE001
        return ""


def preferencia() -> str:
    try:
        from qgis.core import QgsSettings

        valor = QgsSettings().value(i18n.CLAVE_AJUSTE, i18n.AUTOMATICO, type=str)
        return valor if valor in i18n.IDIOMAS else i18n.AUTOMATICO
    except Exception:  # noqa: BLE001
        return i18n.AUTOMATICO


def guardar_preferencia(codigo: str) -> None:
    try:
        from qgis.core import QgsSettings

        QgsSettings().setValue(i18n.CLAVE_AJUSTE,
                               codigo if codigo in i18n.IDIOMAS else i18n.AUTOMATICO)
    except Exception:  # noqa: BLE001
        silenciado()


#: variable de entorno que fija el idioma por encima de todo: las pruebas
#: corren con ella en «es», sea cual sea el idioma de la máquina
VARIABLE = "AGROFT_HIDRAULICA_IDIOMA"


def arrancar() -> str:
    """Decide el idioma del plugin para esta sesión. Lo llama `initGui`."""
    import os

    forzado = os.environ.get(VARIABLE, "")
    if forzado in i18n.IDIOMAS:
        return i18n.fijar_idioma(forzado)
    return i18n.fijar_idioma(i18n.elegir(idioma_de_qgis(), preferencia()))


class Vigia:
    """Traduce los diálogos del plugin cuando se abren.

    Escucha el cambio de ventana activa de la aplicación: cuando pasa a ser una
    ventana cuya clase es del plugin, o un cuadro de mensaje cuyo texto es del
    plugin, traduce lo que cuelga de ella. Es una señal que salta unas pocas
    veces por minuto; un filtro de eventos en toda la aplicación pasaría por
    Python cada movimiento del ratón. Solo se conecta con el plugin en inglés.
    """

    PAQUETE = __name__.split(".")[0]

    def __init__(self):
        self._app = None

    def _al_cambiar_ventana(self, *_a):
        try:
            from qgis.PyQt.QtWidgets import QApplication

            for ventana in (QApplication.activeModalWidget(), QApplication.activeWindow()):
                if ventana is not None and _es_del_plugin(ventana, self.PAQUETE):
                    traducir(ventana)
        except Exception:  # noqa: BLE001  la traducción nunca bloquea
            silenciado()

    def instalar(self) -> bool:
        if i18n.idioma() == i18n.ES or self._app is not None:
            return False
        try:
            from qgis.PyQt.QtWidgets import QApplication

            app = QApplication.instance()
            if app is None:
                return False
            app.focusWindowChanged.connect(self._al_cambiar_ventana)
            self._app = app
            return True
        except Exception:  # noqa: BLE001
            silenciado()
            return False

    def quitar(self) -> None:
        if self._app is None:
            return
        try:
            self._app.focusWindowChanged.disconnect(self._al_cambiar_ventana)
        except Exception:  # noqa: BLE001
            silenciado()
        self._app = None


def _es_del_plugin(ventana, paquete: str) -> bool:
    """La ventana es de una clase del plugin, cuelga de una, o es un cuadro de
    Qt (mensaje, pregunta, entrada) cuyo título o texto está en el catálogo."""
    w = ventana
    while w is not None:
        if type(w).__module__.split(".")[0] == paquete:
            return True
        w = w.parentWidget() if hasattr(w, "parentWidget") else None
    for nombre in ("windowTitle", "text", "labelText", "title"):
        f = getattr(ventana, nombre, None)
        if callable(f):
            try:
                if i18n.traducido(f()):
                    return True
            except (TypeError, RuntimeError):
                continue
    return False
