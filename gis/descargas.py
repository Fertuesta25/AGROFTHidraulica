"""Descargas por internet con la red de QGIS.

Se usa `QgsBlockingNetworkRequest` y no `urllib`: así la consulta sale con el
proxy, los certificados y la autenticación que el usuario tenga configurados en
QGIS (Configuración ▸ Opciones ▸ Red), que en una red de oficina suelen ser
imprescindibles. Si esa clase no existe (fuera de QGIS), se cae a `urllib`.
"""

from __future__ import annotations

import json
from typing import Any


class ErrorDescarga(Exception):
    """La descarga no se pudo hacer; el texto ya se puede enseñar al usuario."""


def _con_qgis(url: str, tiempo_s: int) -> bytes:
    from qgis.core import QgsBlockingNetworkRequest
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtNetwork import QNetworkRequest

    from ..compat import buscar_enum

    peticion = QNetworkRequest(QUrl(url))
    try:
        peticion.setTransferTimeout(int(tiempo_s * 1000))
    except AttributeError:   # Qt < 5.15
        pass
    cliente = QgsBlockingNetworkRequest()
    error = cliente.get(peticion, True)
    sin_error = buscar_enum(QgsBlockingNetworkRequest, "NoError")
    contenido = bytes(cliente.reply().content())
    if error != sin_error:
        if contenido.lstrip().startswith(b"{"):
            return contenido     # el servidor explica el error en su JSON
        raise ErrorDescarga(cliente.errorMessage() or "error de red")
    if not contenido:
        raise ErrorDescarga("la respuesta llegó vacía")
    return contenido


def _con_urllib(url: str, tiempo_s: int) -> bytes:
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=tiempo_s) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        cuerpo = e.read() if hasattr(e, "read") else b""
        if cuerpo:
            return cuerpo        # NASA POWER explica el error en el JSON
        raise ErrorDescarga(f"HTTP {e.code}") from e
    except (urllib.error.URLError, OSError) as e:
        raise ErrorDescarga(str(getattr(e, "reason", e))) from e


def bajar(url: str, tiempo_s: int = 60) -> bytes:
    """El contenido de `url`. Lanza `ErrorDescarga` con un texto legible."""
    try:
        return _con_qgis(url, tiempo_s)
    except ImportError:
        return _con_urllib(url, tiempo_s)


def bajar_json(url: str, tiempo_s: int = 60) -> Any:
    contenido = bajar(url, tiempo_s)
    try:
        return json.loads(contenido.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise ErrorDescarga("la respuesta no es JSON") from e
