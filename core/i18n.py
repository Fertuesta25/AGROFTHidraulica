"""Idiomas del plugin: español e inglés (0.131.0).

El plugin está escrito en español y el español es también la clave de cada
traducción: `tr("Calcular la red")` devuelve el texto tal cual en español y su
traducción en inglés, si la hay en el catálogo (`i18n/en.json`). Lo que
todavía no está traducido sale en español, que es mejor que una clave en
blanco: la traducción se hace por fases.

Puro Python: no importa nada de QGIS. El idioma lo decide el plugin al
arrancar (`elegir`) y vale hasta que se recarga.

Lo que NO se traduce nunca: los nombres de las capas y de sus campos, los
valores que se guardan en ellos («ventosa», «matriz»…) ni los identificadores.
Un proyecto hecho en español tiene que abrirse igual con el plugin en inglés.
"""

from __future__ import annotations

import json
import os
from typing import Dict, Optional

ES, EN = "es", "en"
IDIOMAS = (ES, EN)
#: lo que se guarda en los ajustes: «» sigue al idioma de QGIS
AUTOMATICO = ""
CLAVE_AJUSTE = "agroft_hidraulica/idioma"

_idioma = ES
_catalogo: Optional[Dict[str, str]] = None


def ruta_catalogo(codigo: str = EN) -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "i18n", f"{codigo}.json")


def elegir(locale_qgis: str = "", preferencia: str = AUTOMATICO) -> str:
    """El idioma del plugin: el que se pidió, o el de QGIS. Con QGIS en español
    (es, es_PE, es-ES…) sale en español; en cualquier otro idioma, en inglés."""
    if preferencia in IDIOMAS:
        return preferencia
    codigo = str(locale_qgis or "").strip().lower().replace("-", "_")
    if not codigo:
        return ES
    return ES if codigo.split("_")[0] == ES else EN


def idioma() -> str:
    return _idioma


def fijar_idioma(codigo: str) -> str:
    """Pone el idioma. Devuelve el que quedó."""
    global _idioma
    _idioma = codigo if codigo in IDIOMAS else ES
    return _idioma


def catalogo() -> Dict[str, str]:
    """{español: inglés}. Se lee una vez; sin archivo, vacío."""
    global _catalogo
    if _catalogo is None:
        try:
            with open(ruta_catalogo(), encoding="utf-8") as fh:
                datos = json.load(fh)
            _catalogo = {k: v for k, v in datos.items()
                         if isinstance(k, str) and isinstance(v, str) and v}
        except (OSError, ValueError):
            _catalogo = {}
    return _catalogo


def recargar_catalogo() -> int:
    global _catalogo
    _catalogo = None
    return len(catalogo())


def tr(texto: str) -> str:
    """El texto en el idioma del plugin. Sin traducción, el original."""
    if _idioma == ES or not isinstance(texto, str) or not texto:
        return texto
    return catalogo().get(texto, texto)


def traducido(texto: str) -> bool:
    """True si el texto tiene traducción en el catálogo."""
    return isinstance(texto, str) and texto in catalogo()
