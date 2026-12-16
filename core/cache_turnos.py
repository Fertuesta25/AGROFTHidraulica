"""Resultados del cálculo por turnos guardados junto al GeoPackage.

Puro Python. El cálculo por turnos deja una red recortada y resuelta por
turno (`_redes_turnos`). Vivían solo en memoria: al cerrar QGIS, o al recargar
el plugin, se perdían, y con ellos la ADT, las capas de cada turno, el panel
Presentación y los diagramas, hasta volver a calcular (minutos en una finca
grande). Aquí se guardan en un JSON al lado del GeoPackage y se reponen sin
calcular, siempre que la red y el reparto sean los mismos que se calcularon.

Qué se compara para decir que «es la misma red» (`huella`): ids, tipos,
extremos, longitudes y diámetros de los tramos, cotas de los nodos, curva y giro
de la bomba, caudal nominal de los emisores, y los parámetros que cambian el
resultado (método de pérdida, pérdidas locales). Lo que no entra no invalida.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, fields
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

VERSION = 2
SUFIJO = "_turnos.json"

#: resultados de cada nodo y de cada tramo que se guardan
CAMPOS_NODO = ("presion", "carga", "caudal_emitido_m3s", "presion_min_lat", "presion_max_lat")
CAMPOS_TRAMO = ("caudal_m3s", "velocidad", "hf", "hf_continua", "hf_local_m",
                "grad_hidraulico")
#: lo que el cálculo puede ajustar en la red de un turno (variador, reguladoras)
AJUSTES_TRAMO = ("velocidad_bomba", "consigna")


def ruta_para(ruta_gpkg: str) -> str:
    """red_uva.gpkg -> red_uva_turnos.json, en la misma carpeta."""
    base, _ext = os.path.splitext(ruta_gpkg)
    return base + SUFIJO


def _r(x, nd=3):
    try:
        return round(float(x), nd)
    except (TypeError, ValueError):
        return None


def huella(red) -> str:
    """Resumen de lo que define la red para el cálculo; cambia si cambia la red."""
    # huella de cambios, no seguridad: lo dice para que el escaneo no la tome por una
    h = hashlib.sha1(usedforsecurity=False)
    p = getattr(red, "parametros", None)
    if p is not None:
        for nombre in ("metodo_perdida", "incluir_perdidas_locales", "factor_perdidas_locales",
                       "factor_locales_lateral"):
            h.update(f"{nombre}={getattr(p, nombre, None)!r};".encode())
    for nid in sorted(red.nodos):
        n = red.nodos[nid]
        q = None
        em = getattr(n, "emisor", None)
        if em is not None:
            q = _r(getattr(em, "q_nom_lh", None), 4)
        h.update(f"N{nid}|{getattr(n.tipo, 'value', n.tipo)}|{_r(n.cota, 2)}|{q}|"
                 f"{_r(getattr(n, 'carga_fija', None), 3)};".encode())
    for tid in sorted(red.tramos):
        t = red.tramos[tid]
        di = getattr(getattr(t, "tuberia", None), "di_mm", None)
        curva = ""
        b = getattr(t, "bomba", None)
        if b is not None:
            pts = getattr(b, "puntos", None) or ()
            curva = ",".join(f"{_r(q, 5)}:{_r(hh, 3)}" for q, hh in pts)
        h.update(f"T{tid}|{getattr(t.tipo, 'value', t.tipo)}|{t.nodo_ini}|{t.nodo_fin}|"
                 f"{_r(t.longitud, 2)}|{_r(di, 2)}|{curva}|"
                 f"{_r(getattr(t, 'velocidad_bomba', 1.0), 4) if b is not None else ''}|"
                 f"{','.join(f'{_r(a, 3)}:{_r(c, 3)}' for a, c in (getattr(t, 'curva_valvula', None) or ()))};"
                 .encode())
    return h.hexdigest()


def _columnas(objetos: Dict[str, object], campos) -> dict:
    """{"ids": [...], campo: [valores]}: en columnas, el JSON es la mitad y se
    escribe varias veces más rápido que un diccionario por elemento."""
    ids = list(objetos)
    out = {"ids": ids}
    for c in campos:
        col = []
        alguno = False
        for i in ids:
            v = getattr(objetos[i], c, None)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                col.append(round(float(v), 7))
                alguno = True
            else:
                col.append(None)
        if alguno:
            out[c] = col
    return out


def a_dict(red_huella: str, asignacion: Dict[str, int], etiqueta: str,
           redes: Sequence[Tuple[int, object]], resultados: Sequence[object]) -> dict:
    """Lo que se escribe en el JSON."""
    turnos = []
    por_numero = {getattr(r, "numero", None): r for r in resultados or ()}
    for numero, recorte in redes:
        turno = {
            "numero": int(numero),
            "nodos": _columnas(recorte.nodos, CAMPOS_NODO),
            "tramos": _columnas(recorte.tramos, CAMPOS_TRAMO + AJUSTES_TRAMO),
        }
        res = por_numero.get(numero)
        if res is not None:
            try:
                turno["resultado"] = asdict(res)
            except TypeError:
                pass
        turnos.append(turno)
    return {
        "version": VERSION,
        "huella": red_huella,
        "asignacion": {str(k): int(v) for k, v in (asignacion or {}).items()},
        "etiqueta": etiqueta,
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "turnos": turnos,
    }


def guardar(ruta: str, datos: dict) -> None:
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, ruta)


def cargar(ruta: str) -> Optional[dict]:
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict) or datos.get("version") != VERSION:
        return None
    if not isinstance(datos.get("turnos"), list):
        return None
    return datos


def vale_para(datos: dict, red_huella: str, asignacion: Dict[str, int]) -> Tuple[bool, str]:
    """(sirve, motivo si no sirve)."""
    if datos.get("huella") != red_huella:
        return False, "la red cambió desde que se calcularon los turnos"
    guardada = {str(k): int(v) for k, v in (datos.get("asignacion") or {}).items()}
    actual = {str(k): int(v) for k, v in (asignacion or {}).items()}
    if guardada != actual:
        return False, "el reparto de turnos cambió"
    return True, ""


def _poner(objetos: Dict[str, object], columnas: dict, validos) -> int:
    ids = columnas.get("ids") or []
    campos = [c for c in columnas if c != "ids" and c in validos]
    n = 0
    for k, oid in enumerate(ids):
        obj = objetos.get(oid)
        if obj is None:
            continue
        for c in campos:
            col = columnas[c]
            if k < len(col) and col[k] is not None:
                setattr(obj, c, col[k])
        n += 1
    return n


def aplicar(recorte, turno: dict) -> int:
    """Pone en la red de un turno los resultados guardados. Devuelve cuántos elementos tocó."""
    return (_poner(recorte.nodos, turno.get("nodos") or {}, CAMPOS_NODO)
            + _poner(recorte.tramos, turno.get("tramos") or {}, CAMPOS_TRAMO + AJUSTES_TRAMO))


def resultado_de(turno: dict, clase):
    """El ResultadoTurno guardado, o None."""
    d = turno.get("resultado")
    if not isinstance(d, dict):
        return None
    nombres = {f.name for f in fields(clase)}
    try:
        return clase(**{k: v for k, v in d.items() if k in nombres})
    except TypeError:
        return None


def completo(datos: dict, redes: List[Tuple[int, object]]) -> bool:
    """¿Hay un turno guardado por cada red recortada, con la misma cantidad de elementos?"""
    por = {t.get("numero"): t for t in datos.get("turnos") or []}
    for numero, recorte in redes:
        t = por.get(numero)
        if t is None:
            return False
        if len((t.get("nodos") or {}).get("ids") or []) != len(recorte.nodos) or \
                len((t.get("tramos") or {}).get("ids") or []) != len(recorte.tramos):
            return False
    return True
