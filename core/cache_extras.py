# -*- coding: utf-8 -*-
"""Ventosas y golpe de ariete simulado, guardados junto al GeoPackage (0.121.0).

Puro Python. El cálculo por turnos ya se guardaba (`cache_turnos`) y se reponía
al abrir el proyecto, pero las ventosas ubicadas y la simulación del golpe de
ariete vivían solo en memoria: al reiniciar QGIS o recargar el plugin había que
volver a pasar «Ventosas y purgas» y «Simular el ariete», y mientras tanto el
perfil salía sin ventosas y con el calderín de la columna rígida.

Van en `<red>_extras.json`, con la misma huella de la red que el cálculo por
turnos: si la red cambió, no se usan.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from datetime import datetime
from typing import Dict, Optional

VERSION = 1
SUFIJO = "_extras.json"


def ruta_para(ruta_gpkg: str) -> str:
    base, _ext = os.path.splitext(ruta_gpkg)
    return base + SUFIJO


def a_dict(red_huella: str, ventosas=None, transitorios: Optional[Dict[str, object]] = None,
           info: Optional[dict] = None, estado: Optional[dict] = None) -> dict:
    """Lo que se guarda. `ventosas`: un `ventosas.ResultadoVentosas`;
    `transitorios`: {«T1»: `transitorio.ResultadoTransitorio`}; `info`: el
    resumen de la simulación (turno peor, calderín)."""
    datos = {"version": VERSION, "huella": red_huella,
             "fecha": datetime.now().isoformat(timespec="seconds")}
    if ventosas is not None and getattr(ventosas, "accesorios", None):
        datos["ventosas"] = {
            "accesorios": [asdict(a) for a in ventosas.accesorios],
            "recorridos": ventosas.recorridos,
            "longitud_m": ventosas.longitud_m,
            "mensajes": list(ventosas.mensajes),
        }
    if transitorios:
        datos["transitorios"] = {str(k): asdict(v) for k, v in transitorios.items()}
        if info:
            datos["info"] = json.loads(json.dumps(info, default=list))
    if estado:
        # lo revisado (0.121.1): fechas en ISO y cuentas; lo que no se entienda,
        # fuera, para que el archivo siga siendo JSON
        limpio = {}
        for clave, valor in estado.items():
            if valor is None:
                continue
            if isinstance(valor, datetime):
                limpio[clave] = valor.isoformat(timespec="seconds")
            elif isinstance(valor, (tuple, list)):
                limpio[clave] = [v.isoformat(timespec="seconds") if isinstance(v, datetime)
                                 else v for v in valor]
            elif isinstance(valor, (int, float, str, bool)):
                limpio[clave] = valor
        if limpio:
            datos["estado"] = limpio
    return datos


def guardar(ruta: str, datos: dict) -> None:
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, ruta)


def cargar(ruta: str, red_huella: Optional[str] = None) -> Optional[dict]:
    """El archivo, o None si no existe, no se entiende o es de otra red."""
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict) or datos.get("version") != VERSION:
        return None
    if red_huella is not None and datos.get("huella") != red_huella:
        return None
    return datos


def _de_campos(clase, d: dict):
    nombres = {f.name for f in fields(clase)}
    return clase(**{k: v for k, v in d.items() if k in nombres})


def ventosas_de(datos: dict):
    """El `ResultadoVentosas` guardado, o None."""
    from .ventosas import Accesorio, ResultadoVentosas

    v = (datos or {}).get("ventosas")
    if not isinstance(v, dict) or not v.get("accesorios"):
        return None
    try:
        return ResultadoVentosas(
            accesorios=[_de_campos(Accesorio, a) for a in v["accesorios"]],
            recorridos=int(v.get("recorridos") or 0),
            longitud_m=float(v.get("longitud_m") or 0.0),
            mensajes=[str(m) for m in v.get("mensajes") or ()])
    except (TypeError, ValueError):
        return None


def transitorios_de(datos: dict) -> Dict[str, object]:
    """{«T1»: `ResultadoTransitorio`} de lo guardado (vacío si no hay)."""
    from .transitorio import Envolvente, ResultadoTransitorio

    salida: Dict[str, object] = {}
    for nombre, d in ((datos or {}).get("transitorios") or {}).items():
        try:
            d = dict(d)
            puntos = [_de_campos(Envolvente, p) for p in d.pop("puntos", [])]
            for clave in ("aire", "tanques", "serie_bomba"):
                d[clave] = [tuple(x) for x in d.get(clave) or ()]
            res = _de_campos(ResultadoTransitorio, d)
            res.puntos = puntos
            if puntos:
                salida[str(nombre)] = res
        except (TypeError, ValueError):
            continue
    return salida


def _fecha(texto) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(texto))
    except (TypeError, ValueError):
        return None


def estado_de(datos: dict) -> dict:
    """Lo revisado: {«verificacion»: (fecha, avisos), «presiones»: (fecha,
    tuberías sobre su clase), «tiempo_cierre»: s, «programa»: fecha,
    «memoria»: fecha}. Solo lo que esté y se entienda."""
    e = (datos or {}).get("estado")
    if not isinstance(e, dict):
        return {}
    salida = {}
    for clave in ("verificacion", "presiones"):
        v = e.get(clave)
        if isinstance(v, list) and len(v) == 2 and _fecha(v[0]) is not None:
            try:
                salida[clave] = (_fecha(v[0]), int(v[1]))
            except (TypeError, ValueError):
                pass
    for clave in ("programa", "memoria"):
        f = _fecha(e.get(clave)) if e.get(clave) else None
        if f is not None:
            salida[clave] = f
    try:
        if e.get("tiempo_cierre"):
            salida["tiempo_cierre"] = float(e["tiempo_cierre"])
    except (TypeError, ValueError):
        pass
    return salida


def info_de(datos: dict) -> Optional[dict]:
    info = (datos or {}).get("info")
    if not isinstance(info, dict):
        return None
    info = dict(info)
    info["turnos"] = [tuple(t) for t in info.get("turnos") or ()]
    return info
