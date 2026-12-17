# -*- coding: utf-8 -*-
"""Registro de los errores que el plugin atrapa y deja pasar (0.115.0).

Muchas operaciones no deben tumbar al resto si fallan (una capa que falta, un
estilo que no se aplica), y por eso van en un `except` que sigue adelante. El
problema es que seguían en silencio: si algo dejaba de funcionar no quedaba
rastro. `silenciado()` se llama dentro de esos `except` y deja la traza en el
registro de mensajes de QGIS, pestaña «AGROFT Riego», como información
(no salta ningún aviso). Cada sitio del código se anota una sola vez por
sesión, para que un fallo dentro de un bucle no llene el registro.

Sin QGIS (las pruebas, el núcleo usado suelto) va al `logging` de Python.
"""
from __future__ import annotations

import logging
import sys
import traceback

ETIQUETA = "AGROFT Riego"
_vistos = set()
_log = logging.getLogger("agroft_hidraulica")


def silenciado(contexto: str = "") -> None:
    """Anota la excepción en curso. Nunca lanza."""
    try:
        marco = sys._getframe(1)
        sitio = (marco.f_code.co_filename, marco.f_lineno)
        if sitio in _vistos:
            return
        _vistos.add(sitio)
        if len(_vistos) > 2000:
            return
        tipo, valor, _tb = sys.exc_info()
        if tipo is None:
            return
        archivo = sitio[0].replace("\\", "/").rsplit("agroft_hidraulica/", 1)[-1]
        texto = (f"Error atrapado en {archivo}:{sitio[1]}"
                 + (f" ({contexto})" if contexto else "")
                 + f": {tipo.__name__}: {valor}\n" + traceback.format_exc(limit=6))
        try:
            from qgis.core import Qgis, QgsMessageLog

            nivel = getattr(Qgis, "Info", None) or Qgis.MessageLevel.Info
            QgsMessageLog.logMessage(texto, ETIQUETA, nivel, False)
        except Exception:  # noqa: BLE001  sin QGIS
            _log.debug(texto)
    except Exception:  # noqa: BLE001  el registro no puede ser otro problema
        return


def vistos() -> int:
    return len(_vistos)
