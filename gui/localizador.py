"""Las herramientas del plugin en el buscador de QGIS (Ctrl+K).

Se escribe «ag perfil» (o solo «perfil») en la barra Locator y salen las
acciones del plugin con su etapa y su atajo; Enter la ejecuta igual que el
menú. La búsqueda la hace `gui.barra.buscar`, puro Python y probado sin QGIS.

QGIS llama a `fetchResults` en otro hilo, sobre un clon del filtro: aquí no se
toca ningún widget, solo texto. `triggerResult` vuelve al hilo principal.
"""

from __future__ import annotations

from typing import Callable, List

from qgis.core import QgsLocatorFilter, QgsLocatorResult

from . import barra as barra_mod


class FiltroAgroft(QgsLocatorFilter):
    def __init__(self, ejecutar: Callable[[str], bool], entradas: List["barra_mod.Entrada"],
                 parent=None):
        super().__init__(parent)
        self._ejecutar = ejecutar
        self._entradas = list(entradas)

    def clone(self):
        return FiltroAgroft(self._ejecutar, self._entradas)

    def name(self):
        return "agroft_hidraulica"

    def displayName(self):
        return "AGROFT Riego"

    def prefix(self):
        return barra_mod.PREFIJO_BUSQUEDA

    def fetchResults(self, texto, _contexto, feedback):
        # con el texto vacío (solo «ag ») salen todas, en el orden de las etapas
        for e in barra_mod.buscar(texto, self._entradas, limite=0 if not (texto or '').strip() else 12):
            if feedback is not None and feedback.isCanceled():
                return
            titulo = f"{e.titulo}  ({e.atajo})" if e.atajo else e.titulo
            r = QgsLocatorResult(self, titulo, e.clave)
            try:
                r.description = e.ayuda
                r.group = e.etapa
            except AttributeError:
                pass
            self.resultFetched.emit(r)

    def triggerResult(self, resultado):
        clave = getattr(resultado, "userData", None)
        if callable(clave):
            clave = clave()
        if clave:
            self._ejecutar(str(clave))
