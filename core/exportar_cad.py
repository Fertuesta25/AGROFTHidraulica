"""La red al plano de AutoCAD: un DXF con una capa por cada cosa.

Tuberías por tipo (con su diámetro rotulado), válvulas, bomba, cabezal y
fuente como bloques, subunidades por turno con su nombre, emisores y curvas de
nivel. Puro Python: la ventana (gui/dialogo_cad.py) solo junta los datos de
QGIS y elige qué va.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from . import subunidades as sub_mod
from .dxf import Dxf
from .red import Red, TipoNodo, TipoTramo, TIPOS_FUENTE

Punto = Tuple[float, float]

#: capa y color (índice ACI) de cada tipo de tubería
CAPAS_TUBERIA = {
    TipoTramo.IMPULSION: ("RIEGO_CONDUCCION", 6),
    TipoTramo.MATRIZ: ("RIEGO_MATRIZ", 5),
    TipoTramo.SECUNDARIA: ("RIEGO_SECUNDARIA", 4),
    TipoTramo.PORTALATERAL: ("RIEGO_PORTALATERAL", 30),
    TipoTramo.LATERAL: ("RIEGO_LATERAL", 3),
}
#: colores de las subunidades, uno por turno
COLORES_TURNO = (1, 3, 5, 6, 30, 4, 2, 140, 210, 40, 90, 170)


@dataclass
class OpcionesCad:
    tuberias: bool = True
    valvulas: bool = True          # válvulas, bomba, cabezal y fuente
    subunidades: bool = True
    emisores: bool = False
    curvas: bool = False
    rotular_diametros: bool = True
    rotular_laterales: bool = False
    altura_texto: float = 1.5      # m en el plano
    simbolo: float = 2.0           # tamaño de los bloques, m


@dataclass
class Resumen:
    capas: Dict[str, int] = field(default_factory=dict)

    def texto(self) -> str:
        if not self.capas:
            return "No se exportó nada."
        return ", ".join(f"{k} {v}" for k, v in sorted(self.capas.items()))


def nombre_diametro(t) -> str:
    """«Ø110 PN6», «Ø2" C-10»: el diámetro como se rotula en un plano."""
    tub = getattr(t, "tuberia", None)
    if tub is None:
        return ""
    n = str(getattr(tub, "nominal", "") or "").strip().replace(" mm", "").replace("mm", "")
    clase = str(getattr(tub, "clase", "") or "").strip()
    return (f"Ø{n}" + (f" {clase}" if clase else "")) if n else ""


def _bloques(dxf: Dxf) -> None:
    """Los símbolos, de 1 m de lado: se insertan escalados."""
    b = dxf.bloque("VALVULA")
    for s in (-1, 1):
        dxf.polilinea([(0, 0), (s * 0.5, 0.35), (s * 0.5, -0.35)], cerrada=True, en=b)
        dxf.solido([(0, 0), (s * 0.5, 0.35), (s * 0.5, -0.35)], en=b)
    dxf.linea((0, 0), (0, 0.55), en=b)
    dxf.linea((-0.3, 0.55), (0.3, 0.55), en=b)
    b = dxf.bloque("BOMBA")
    dxf.circulo((0, 0), 0.5, en=b)
    dxf.polilinea([(-0.25, -0.3), (0.4, 0.0), (-0.25, 0.3)], cerrada=True, en=b)
    b = dxf.bloque("CABEZAL")
    dxf.polilinea([(0, -0.5), (0.5, 0), (0, 0.5), (-0.5, 0)], cerrada=True, en=b)
    dxf.linea((0, -0.5), (0, 0.5), en=b)
    b = dxf.bloque("FUENTE")
    dxf.polilinea([(-0.6, -0.4), (0.6, -0.4), (0.6, 0.4), (-0.6, 0.4)], cerrada=True, en=b)
    dxf.polilinea([(-0.45, 0.05), (-0.25, 0.15), (-0.05, 0.05), (0.15, 0.15), (0.35, 0.05)], en=b)
    b = dxf.bloque("EMISOR")
    dxf.circulo((0, 0), 0.5, en=b)


def _mitad(puntos: Sequence[Punto]) -> Tuple[Punto, float]:
    """El punto medio de la polilínea y su rumbo en grados (texto legible)."""
    largos = [0.0]
    for (x1, y1), (x2, y2) in zip(puntos, puntos[1:]):
        largos.append(largos[-1] + math.hypot(x2 - x1, y2 - y1))
    total = largos[-1]
    if total <= 0:
        return tuple(puntos[0]), 0.0
    objetivo = total / 2
    k = 0
    while k < len(largos) - 2 and largos[k + 1] < objetivo:
        k += 1
    (x1, y1), (x2, y2) = puntos[k], puntos[k + 1]
    t = (objetivo - largos[k]) / ((largos[k + 1] - largos[k]) or 1.0)
    ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
    if ang > 90:
        ang -= 180
    elif ang <= -90:
        ang += 180
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1)), ang


def _desplazar(p: Punto, ang: float, d: float) -> Punto:
    """`d` metros a la izquierda del rumbo (para que el texto no pise la línea)."""
    a = math.radians(ang + 90.0)
    return p[0] + d * math.cos(a), p[1] + d * math.sin(a)


def cadenas(red: Red, traza, entra=lambda t: True):
    """(tipo, rótulo del diámetro, puntos) de cada tirada continua de tubería
    del mismo tipo y diámetro: se une por los nudos donde solo se tocan dos
    tramos de ese grupo."""
    grupos: Dict[Tuple, List] = {}
    for t in red.tramos.values():
        if t.tipo in CAPAS_TUBERIA and entra(t):
            grupos.setdefault((t.tipo, nombre_diametro(t)), []).append(t)
    salida = []
    for (tipo, etiqueta), tramos in grupos.items():
        por_nodo: Dict[str, List] = {}
        for t in tramos:
            por_nodo.setdefault(t.nodo_ini, []).append(t)
            por_nodo.setdefault(t.nodo_fin, []).append(t)
        hecho: Set[str] = set()

        def orientado(t, desde: str) -> List[Punto]:
            pts = traza(t)
            n = red.nodos.get(desde)
            if pts and n is not None and \
                    math.hypot(pts[0][0] - n.x, pts[0][1] - n.y) > math.hypot(pts[-1][0] - n.x, pts[-1][1] - n.y):
                pts = pts[::-1]
            return pts

        for t0 in tramos:
            if t0.id in hecho:
                continue
            hecho.add(t0.id)
            pts = orientado(t0, t0.nodo_ini)
            if not pts:
                continue
            # hacia adelante, desde nodo_fin; luego hacia atrás, desde nodo_ini
            for extremo, adelante in ((t0.nodo_fin, True), (t0.nodo_ini, False)):
                nodo = extremo
                while len(por_nodo.get(nodo, ())) == 2:
                    sig = next((t for t in por_nodo[nodo] if t.id not in hecho), None)
                    if sig is None:
                        break
                    hecho.add(sig.id)
                    tramo = orientado(sig, nodo)
                    if not tramo:
                        break
                    if adelante:
                        pts = pts + tramo[1:]
                    else:
                        pts = tramo[::-1][:-1] + pts
                    nodo = sig.nodo_fin if sig.nodo_ini == nodo else sig.nodo_ini
            salida.append((tipo, etiqueta, pts))
    return salida


def construir(red: Red, opciones: OpcionesCad,
              geometrias: Optional[Dict[str, Sequence[Punto]]] = None,
              poligonos: Sequence[Tuple[str, str, str, Sequence[Punto]]] = (),
              curvas: Optional[Dict[float, List[List[Punto]]]] = None,
              solo_tramos: Optional[Set[str]] = None,
              solo_nodos: Optional[Set[str]] = None,
              solo_poligonos: Optional[Set[int]] = None,
              turno_de: Optional[Dict[int, str]] = None) -> Tuple[Dxf, Resumen]:
    """El DXF de la red.

    `geometrias`: tramo → traza (sin ella, recta de nudo a nudo).
    `poligonos`: (id, nombre, turno, anillo) de las subunidades.
    `solo_*`: si se dan, lo que se exporta (un turno, o lo seleccionado).
    `turno_de`: índice de polígono → turno, cuando el campo de la capa no lo dice.
    """
    geometrias = geometrias or {}
    dxf = Dxf()
    _bloques(dxf)
    h = max(0.05, opciones.altura_texto)
    sim = max(0.05, opciones.simbolo)

    def entra_tramo(t) -> bool:
        return solo_tramos is None or t.id in solo_tramos

    def traza(t) -> List[Punto]:
        pts = geometrias.get(t.id)
        if pts and len(pts) >= 2:
            return [tuple(q) for q in pts]
        a, b = red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)
        if a is None or b is None:
            return []
        return [(a.x, a.y), (b.x, b.y)]

    # --- tuberías: los tramos seguidos del mismo tipo y diámetro van en una
    # sola polilínea, con un solo rótulo (un portalateral partido en cada
    # lateral sigue siendo una línea en el plano)
    if opciones.tuberias:
        txt = dxf.capa("RIEGO_TXT_DIAMETROS", 7)
        for tipo, etiqueta, pts in cadenas(red, traza, entra_tramo):
            nombre, color = CAPAS_TUBERIA[tipo]
            capa = dxf.capa(nombre, color)
            dxf.polilinea(pts, capa)
            if opciones.rotular_diametros and etiqueta and \
                    (tipo != TipoTramo.LATERAL or opciones.rotular_laterales):
                p, ang = _mitad(pts)
                dxf.texto(_desplazar(p, ang, 0.8 * h), etiqueta, h * 0.8, txt, ang, "abajo_centro")

    # --- válvulas, bomba, cabezal y fuente
    if opciones.valvulas:
        c_val = dxf.capa("RIEGO_VALVULAS", 1)
        c_bom = dxf.capa("RIEGO_BOMBA", 6)
        c_cab = dxf.capa("RIEGO_CABEZAL", 6)
        c_txt = dxf.capa("RIEGO_TXT_VALVULAS", 1)
        puestas: List[Punto] = []
        for t in red.tramos.values():
            if not (t.es_valvula or t.es_bomba) or not entra_tramo(t):
                continue
            pts = traza(t)
            if not pts:
                continue
            p, ang = _mitad(pts)
            if t.es_bomba:
                dxf.insertar("BOMBA", p, c_bom, sim * 1.4, ang)
                dxf.texto(_desplazar(p, ang, sim), "Bomba", h, c_bom, ang, "abajo_centro")
            elif not t.subunidad:
                dxf.insertar("CABEZAL", p, c_cab, sim * 1.4, ang)
                dxf.texto(_desplazar(p, ang, sim), "Cabezal", h, c_cab, ang, "abajo_centro")
            else:
                dxf.insertar("VALVULA", p, c_val, sim, ang)
                # dos válvulas juntas (una subunidad hacia cada lado): los
                # nombres a uno y otro lado, sin pisarse
                k = sum(1 for q in puestas if math.hypot(q[0] - p[0], q[1] - p[1]) < 1.5 * sim)
                puestas.append(p)
                lado = -1 if k % 2 == 0 else 1
                d = (sim * 0.9 + (k // 2) * 1.3 * h) * lado
                dxf.texto(_desplazar(p, ang, d), sub_mod.nombre_visible(t.subunidad, t.id, t.id),
                          h, c_txt, ang, "arriba_centro" if lado < 0 else "abajo_centro")
        c_fte = dxf.capa("RIEGO_FUENTE", 5)
        for n in red.nodos.values():
            if n.tipo in TIPOS_FUENTE and (solo_nodos is None or n.id in solo_nodos):
                dxf.insertar("FUENTE", (n.x, n.y), c_fte, sim * 2.0)
                dxf.texto((n.x, n.y - sim * 1.6), n.etiqueta or n.tipo.value.capitalize(), h,
                          c_fte, 0.0, "arriba_centro")

    # --- subunidades, por turno
    if opciones.subunidades and poligonos:
        turnos = sorted({(turno_de or {}).get(k) or str(tu or "").strip()
                         for k, (_i, _n, tu, _a) in enumerate(poligonos)} - {""},
                        key=lambda s: (len(s), s))
        color_de = {tu: COLORES_TURNO[i % len(COLORES_TURNO)] for i, tu in enumerate(turnos)}
        c_txt = dxf.capa("RIEGO_TXT_SUBUNIDADES", 5)
        for k, (pid, nombre, tu, anillo) in enumerate(poligonos):
            if solo_poligonos is not None and k not in solo_poligonos:
                continue
            tu = (turno_de or {}).get(k) or str(tu or "").strip()
            etq = tu if tu.upper().startswith("T") else (f"T{tu}" if tu else "")
            capa = dxf.capa(f"RIEGO_SUBUNIDADES_{etq}" if etq else "RIEGO_SUBUNIDADES",
                            color_de.get(tu, 7))
            pts = [tuple(q) for q in anillo]
            if pts and pts[0] == pts[-1]:
                pts = pts[:-1]
            dxf.polilinea(pts, capa, cerrada=True)
            cx = sum(x for x, _ in pts) / len(pts)
            cy = sum(y for _, y in pts) / len(pts)
            dxf.texto((cx, cy + 0.7 * h), nombre or pid, h * 1.3, c_txt, 0.0, "centro")
            if etq:
                dxf.texto((cx, cy - 1.0 * h), etq, h, c_txt, 0.0, "centro")

    # --- emisores
    if opciones.emisores:
        c_em = dxf.capa("RIEGO_EMISORES", 8)
        for n in red.nodos.values():
            if n.tipo == TipoNodo.EMISOR and (solo_nodos is None or n.id in solo_nodos):
                dxf.insertar("EMISOR", (n.x, n.y), c_em, sim * 0.25)

    # --- curvas de nivel
    if opciones.curvas and curvas:
        c_cur = dxf.capa("RIEGO_CURVAS", 9)
        c_mae = dxf.capa("RIEGO_CURVAS_MAESTRAS", 33)
        c_txt = dxf.capa("RIEGO_TXT_CURVAS", 33)
        for nivel, lineas in sorted(curvas.items()):
            maestra = abs(nivel / 5.0 - round(nivel / 5.0)) < 1e-6
            for ln in lineas:
                dxf.polilinea(ln, c_mae if maestra else c_cur)
                if maestra and len(ln) > 5:
                    p, ang = _mitad(ln)
                    dxf.texto(p, f"{nivel:.0f}", h, c_txt, ang, "centro")

    return dxf, Resumen(dict(dxf.cuenta))
