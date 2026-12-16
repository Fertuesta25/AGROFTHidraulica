"""Estado del diseño que viaja dentro del proyecto de QGIS (.qgz).

Lo que el usuario teclea para diseñar (criterios de cálculo, emisor y
separaciones, curva de la bomba, datos agronómicos, opciones de sectorizar…)
es parte del proyecto, igual que las capas. Hasta la 0.23 vivía solo en la
memoria del plugin: al cerrar QGIS se perdía, y al abrir el proyecto en otra
computadora se calculaba con los valores por omisión sin que nadie lo notara.

Este módulo no sabe nada de Qt ni de QGIS. Convierte el estado en un texto
JSON con número de versión y lo vuelve a leer con tolerancia: un campo que ya
no existe se ignora, uno nuevo toma su valor por omisión y un valor del tipo
equivocado se descarta en lugar de romper la carga del proyecto.
"""

from __future__ import annotations

from .registro import silenciado

import dataclasses
import json
import typing
from enum import Enum
from typing import Any, Dict, Optional

#: Versión del formato. Súbala solo si cambia el significado de algo ya
#: guardado; los campos nuevos no la necesitan.
VERSION = 1

#: Ámbito y clave con que se guarda en el proyecto (QgsProject.writeEntry).
AMBITO = "agroft_hidraulica"
CLAVE = "estado"


# ---------------------------------------------------------------------------
# texto
# ---------------------------------------------------------------------------


def a_texto(estado: Dict[str, Any]) -> str:
    """El estado como JSON estable (claves ordenadas: mismo estado, mismo texto)."""
    cuerpo = dict(estado)
    cuerpo["version"] = VERSION
    return json.dumps(cuerpo, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def de_texto(texto: Optional[str]) -> Dict[str, Any]:
    """Lee lo guardado. Un texto vacío, roto o de otra cosa da un estado vacío."""
    if not texto:
        return {}
    try:
        datos = json.loads(texto)
    except (TypeError, ValueError):
        return {}
    if not isinstance(datos, dict):
        return {}
    version = datos.get("version")
    if isinstance(version, int) and version > VERSION:
        # de una versión futura del plugin: mejor no aplicar a medias algo que
        # quizá significa otra cosa
        return {}
    return datos


# ---------------------------------------------------------------------------
# dataclasses <-> dict
# ---------------------------------------------------------------------------


def a_dict(obj: Any) -> Any:
    """Una dataclass (o lista, o enumerado) en tipos que JSON entiende."""
    if isinstance(obj, Enum):
        return obj.value
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: a_dict(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, (list, tuple)):
        return [a_dict(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): a_dict(v) for k, v in obj.items()}
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    return None


def _tipos(cls) -> Dict[str, Any]:
    try:
        return typing.get_type_hints(cls)
    except Exception:  # noqa: BLE001  anotaciones que no se resuelven
        silenciado()
        return {}


def _sin_optional(tipo):
    if typing.get_origin(tipo) is typing.Union:
        resto = [a for a in typing.get_args(tipo) if a is not type(None)]
        if len(resto) == 1:
            return resto[0]
    return tipo


_NO_VALE = object()


def _convertir(valor: Any, tipo: Any, actual: Any) -> Any:
    """`valor` leído del JSON, llevado al tipo del campo; `_NO_VALE` si no cabe."""
    tipo = _sin_optional(tipo)
    if valor is None:
        return None if actual is None else _NO_VALE
    if isinstance(tipo, type) and issubclass(tipo, Enum):
        try:
            return tipo(valor)
        except ValueError:
            return _NO_VALE
    if isinstance(tipo, type) and dataclasses.is_dataclass(tipo):
        return de_dict(tipo, valor) if isinstance(valor, dict) else _NO_VALE
    origen = typing.get_origin(tipo)
    if origen in (list, typing.List):
        if not isinstance(valor, list):
            return _NO_VALE
        args = typing.get_args(tipo)
        interno = args[0] if args else Any
        if isinstance(interno, type) and dataclasses.is_dataclass(interno):
            return [de_dict(interno, v) for v in valor if isinstance(v, dict)]
        return list(valor)
    if tipo is bool or isinstance(actual, bool):
        return valor if isinstance(valor, bool) else _NO_VALE
    if tipo is int or (isinstance(actual, int) and tipo is not float):
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            return _NO_VALE
        return int(valor)
    if tipo is float or isinstance(actual, float):
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            return _NO_VALE
        return float(valor)
    if tipo is str or isinstance(actual, str):
        return valor if isinstance(valor, str) else _NO_VALE
    return valor


def de_dict(cls, datos: Any, base: Any = None):
    """Una instancia de `cls` desde lo guardado.

    Parte de `base` (o de los valores por omisión) y solo pisa los campos que
    vienen bien formados: así un proyecto guardado con una versión anterior,
    o editado a mano, se abre igual.
    """
    obj = base if base is not None else cls()
    if not isinstance(datos, dict):
        return obj
    tipos = _tipos(cls)
    cambios = {}
    for f in dataclasses.fields(cls):
        if f.name not in datos:
            continue
        valor = _convertir(datos[f.name], tipos.get(f.name, Any), getattr(obj, f.name))
        if valor is not _NO_VALE:
            cambios[f.name] = valor
    return dataclasses.replace(obj, **cambios) if cambios else obj


# ---------------------------------------------------------------------------
# casos especiales
# ---------------------------------------------------------------------------


def clima_a_dict(estado: Optional[dict]) -> Optional[dict]:
    """La pestaña de clima del diseño agronómico, con las celdas en lista.

    El diálogo indexa las celdas por la tupla (fila, título), que JSON no
    admite como clave.
    """
    if not isinstance(estado, dict):
        return None
    salida = {k: v for k, v in estado.items() if k != "celdas"}
    celdas = estado.get("celdas") or {}
    salida["celdas"] = [
        [int(fila), str(titulo), str(texto)] for (fila, titulo), texto in celdas.items()
    ]
    return a_dict(salida)


def clima_de_dict(datos: Any) -> Optional[dict]:
    if not isinstance(datos, dict):
        return None
    salida = {k: v for k, v in datos.items() if k != "celdas"}
    celdas = {}
    for c in datos.get("celdas") or []:
        if isinstance(c, list) and len(c) == 3 and isinstance(c[0], int):
            celdas[(c[0], str(c[1]))] = str(c[2])
    salida["celdas"] = celdas
    return salida
