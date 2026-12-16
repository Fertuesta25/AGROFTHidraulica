"""Presentación de la red: qué se muestra, de qué turno y con qué rótulo.

Puro Python. Es el «qué» del panel Presentación; el «cómo» (capas en memoria,
colores y etiquetas de QGIS) está en `gis.presentacion`.

Dos modos:

* **Red matriz.** Solo la conducción (matriz, secundaria, impulsión, bomba),
  sin laterales ni portalaterales, con un rótulo a elegir en las tuberías
  (caudal, velocidad, pérdida por km, pérdida del tramo, diámetro, longitud)
  y otro en los nudos (presión, cota, carga). Con un turno elegido se ven solo
  los tramos por los que pasa agua en ese turno, con sus resultados; con
  «Todos», la envolvente: el mayor caudal, velocidad y pérdida de los turnos y
  la menor presión.
* **Turnos.** Cada turno de un color (las subunidades y su red de riego), con
  la matriz en gris y sin rótulos.

Los turnos de cada tramo de la matriz se sacan de la topología (el camino de
la fuente a la válvula de cada subunidad), así que el filtro funciona aunque
todavía no se haya calculado. El caudal de cada tramo, con la red ramificada,
es la suma de las subunidades del turno que alimenta; la presión, la carga y
las pérdidas sí necesitan el cálculo por turnos.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

#: Tramos que forman la red de conducción.
TIPOS_MATRIZ = ("matriz", "secundaria", "impulsion", "bomba")
#: Tramos que se recorren para ir de la fuente a las subunidades.
TIPOS_CAMINO = TIPOS_MATRIZ + ("valvula",)
#: Tramos que pertenecen a una subunidad (se pintan con el color del turno).
TIPOS_SUBUNIDAD = ("portalateral", "lateral")
TIPOS_FUENTE = ("reservorio", "fuente", "bombeo", "tanque")

MODO_MATRIZ = "matriz"
MODO_TURNOS = "turnos"
TODOS = 0

#: Un color por turno, vivos y bien distintos entre sí y del gris de la matriz
#: (sobre la paleta de 20 colores de Sasha Trubetskoy, sin los pálidos ni el gris).
#: Es la misma en la capa de subunidades, en el área regada por portalateral,
#: en la vista previa de «Dividir el fundo» y en la presentación por turnos.
COLORES_TURNO = (
    "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42d4f4",
    "#f032e6", "#ffe119", "#bfef45", "#00a693", "#9a6324", "#800000",
)
GRIS_MATRIZ = "#6b7280"


def color_turno(n: int) -> str:
    return COLORES_TURNO[(max(int(n), 1) - 1) % len(COLORES_TURNO)]


@dataclass(frozen=True)
class Magnitud:
    clave: str
    titulo: str
    campo: str          # campo de la capa de presentación
    unidad: str = ""
    decimales: int = 2
    texto: bool = False  # el campo ya es texto


#: Rótulos de las tuberías, en el orden del desplegable.
MAGNITUDES_TRAMO: Tuple[Magnitud, ...] = (
    Magnitud("ninguno", "Sin rótulo", ""),
    Magnitud("velocidad", "Velocidad (m/s)", "v_ms", "m/s", 2),
    Magnitud("caudal", "Caudal (L/s)", "q_ls", "L/s", 2),
    Magnitud("j", "Pérdida por km (m/km)", "j_mkm", "m/km", 1),
    Magnitud("hf", "Pérdida del tramo (m)", "hf_m", "m", 2),
    Magnitud("diametro", "Diámetro (DN)", "dn", "", 0, True),
    Magnitud("longitud", "Longitud (m)", "longitud", "m", 1),
    Magnitud("id", "Nombre del tramo", "id", "", 0, True),
)
#: Rótulos de los nudos.
MAGNITUDES_NODO: Tuple[Magnitud, ...] = (
    Magnitud("ninguno", "Sin rótulo", ""),
    Magnitud("presion", "Presión (m c.a.)", "presion", "m", 1),
    Magnitud("cota", "Cota (m s.n.m.)", "cota", "m", 2),
    Magnitud("carga", "Carga piezométrica (m s.n.m.)", "carga", "m", 2),
    Magnitud("id", "Nombre del nudo", "id", "", 0, True),
)
#: Magnitudes que solo salen del cálculo por turnos (no de la topología).
DEL_CALCULO = {"j", "hf", "presion", "carga"}


def magnitud(clave: str, nodo: bool = False) -> Magnitud:
    lista = MAGNITUDES_NODO if nodo else MAGNITUDES_TRAMO
    for m in lista:
        if m.clave == clave:
            return m
    return lista[0]


def expresion_rotulo(m: Magnitud, con_unidad: bool = True) -> str:
    """Expresión de QGIS que escribe el rótulo; vacía si no lleva."""
    if not m.campo:
        return ""
    if m.texto:
        return f'coalesce("{m.campo}", \'\')'
    unidad = f" || ' {m.unidad}'" if (con_unidad and m.unidad) else ""
    return (f'if("{m.campo}" IS NULL, \'\', '
            f'format_number("{m.campo}", {m.decimales}){unidad})')


def numero_turno(valor) -> Optional[int]:
    """'T3', 'Turno 3', 3, '3' -> 3. None si no se entiende."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        n = int(valor)
        return n if n > 0 else None
    m = re.search(r"(\d+)", str(valor))
    if not m:
        return None
    n = int(m.group(1))
    return n if n > 0 else None


def filtro_turno(turno: int) -> str:
    """Filtro del proveedor para la capa de presentación."""
    if not turno:
        return ""
    return f"\"turnos\" LIKE '%,{int(turno)},%'"


# ---------------------------------------------------------------------------
# topología
# ---------------------------------------------------------------------------


@dataclass
class TramoP:
    id: str
    tipo: str
    ini: str
    fin: str
    subunidad: str = ""
    longitud: float = 0.0
    dn: str = ""
    di_mm: float = 0.0


@dataclass
class Datos:
    """Lo que la presentación lee de la red, sin QGIS."""

    tramos: Dict[str, TramoP] = field(default_factory=dict)
    fuentes: List[str] = field(default_factory=list)
    turno_de: Dict[str, int] = field(default_factory=dict)       # subunidad -> turno
    demanda_ls: Dict[str, float] = field(default_factory=dict)   # subunidad -> L/s

    @property
    def turnos(self) -> List[int]:
        return sorted(set(self.turno_de.values()))


def _arbol(datos: Datos) -> Dict[str, Tuple[str, str]]:
    """{nudo: (tramo por el que llega, nudo anterior)} desde las fuentes."""
    adj: Dict[str, List[Tuple[str, str]]] = {}
    for t in datos.tramos.values():
        if t.tipo not in TIPOS_CAMINO:
            continue
        adj.setdefault(t.ini, []).append((t.id, t.fin))
        adj.setdefault(t.fin, []).append((t.id, t.ini))
    padre: Dict[str, Tuple[str, str]] = {}
    vistos: Set[str] = set()
    cola = deque()
    for f in datos.fuentes:
        if f in adj and f not in vistos:
            vistos.add(f); cola.append(f)
    while cola:
        n = cola.popleft()
        for tid, otro in adj.get(n, ()):
            if otro not in vistos:
                vistos.add(otro); padre[otro] = (tid, n); cola.append(otro)
    return padre


def _entradas(datos: Datos) -> Dict[str, List[str]]:
    """{subunidad: [nudos por donde le entra el agua]}: el nudo de su válvula
    más cercano a la fuente o, si no tiene válvula, el arranque de su red."""
    out: Dict[str, List[str]] = {}
    for t in datos.tramos.values():
        if t.subunidad and t.tipo == "valvula":
            out.setdefault(t.subunidad, []).extend([t.ini, t.fin])
    if len(out) < len(datos.turno_de):
        for t in datos.tramos.values():
            if t.subunidad and t.subunidad not in out and t.tipo == "portalateral":
                out.setdefault(t.subunidad, []).extend([t.ini, t.fin])
    return out


def turnos_por_tramo(datos: Datos) -> Dict[str, Set[int]]:
    """{tramo de conducción o válvula: turnos en los que lleva agua}."""
    padre = _arbol(datos)
    usados: Dict[str, Set[int]] = {}
    for sub, nudos in _entradas(datos).items():
        n_turno = datos.turno_de.get(sub)
        if not n_turno:
            continue
        for nudo in nudos:
            actual = nudo
            seguro = 0
            while actual in padre and seguro < 100000:
                tid, anterior = padre[actual]
                usados.setdefault(tid, set()).add(n_turno)
                actual = anterior
                seguro += 1
    return usados


def caudal_por_demanda(datos: Datos) -> Dict[Tuple[str, int], float]:
    """{(tramo, turno): L/s} sumando las subunidades del turno aguas abajo.

    Vale en una red ramificada (la conducción de riego lo es casi siempre);
    con mallas lo correcto es el cálculo con EPANET.
    """
    padre = _arbol(datos)
    q: Dict[Tuple[str, int], float] = {}
    for sub, nudos in _entradas(datos).items():
        n_turno = datos.turno_de.get(sub)
        dem = datos.demanda_ls.get(sub, 0.0)
        if not n_turno or dem <= 0 or not nudos:
            continue
        # el nudo de entrada más profundo en el árbol: así la válvula cuenta
        profundidad = {}
        for nudo in set(nudos):
            d, a = 0, nudo
            while a in padre and d < 100000:
                a = padre[a][1]; d += 1
            profundidad[nudo] = d
        actual = max(profundidad, key=profundidad.get)
        seguro = 0
        while actual in padre and seguro < 100000:
            tid, anterior = padre[actual]
            q[(tid, n_turno)] = q.get((tid, n_turno), 0.0) + dem
            actual = anterior
            seguro += 1
    return q


# ---------------------------------------------------------------------------
# valores por turno
# ---------------------------------------------------------------------------


@dataclass
class ValoresTramo:
    q_ls: Optional[float] = None
    v_ms: Optional[float] = None
    j_mkm: Optional[float] = None
    hf_m: Optional[float] = None


@dataclass
class ValoresNodo:
    cota: Optional[float] = None
    presion: Optional[float] = None
    carga: Optional[float] = None


def velocidad(q_ls: Optional[float], di_mm: float) -> Optional[float]:
    if q_ls is None or not di_mm:
        return None
    import math
    return abs(q_ls) / 1000.0 / (math.pi * (di_mm / 1000.0) ** 2 / 4.0)


def valores_de_red(red, tramos: Iterable[str], nodos: Iterable[str]):
    """Resultados de una red ya calculada: ({tramo: ValoresTramo}, {nudo: ValoresNodo})."""
    vt: Dict[str, ValoresTramo] = {}
    for tid in tramos:
        t = red.tramos.get(tid) if red is not None else None
        if t is None:
            continue
        q = None
        if getattr(t, "caudal_m3s", None) is not None:
            q = abs(t.caudal_m3s) * 1000.0
        vt[tid] = ValoresTramo(
            q_ls=q,
            v_ms=abs(t.velocidad) if getattr(t, "velocidad", None) is not None else None,
            j_mkm=getattr(t, "grad_hidraulico", None),
            hf_m=abs(t.hf) if getattr(t, "hf", None) is not None else None,
        )
    vn: Dict[str, ValoresNodo] = {}
    for nid in nodos:
        n = red.nodos.get(nid) if red is not None else None
        if n is None:
            continue
        vn[nid] = ValoresNodo(cota=getattr(n, "cota", None),
                              presion=getattr(n, "presion", None),
                              carga=getattr(n, "carga", None))
    return vt, vn


def _max(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return max(a, b)


def _min(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return min(a, b)


def envolvente_tramos(por_turno: Sequence[Dict[str, ValoresTramo]]) -> Dict[str, ValoresTramo]:
    """El mayor caudal, velocidad y pérdida de cada tramo entre los turnos."""
    out: Dict[str, ValoresTramo] = {}
    for d in por_turno:
        for tid, v in d.items():
            if v.q_ls is not None and v.q_ls <= 1e-9:
                continue                       # en ese turno no pasa agua
            e = out.setdefault(tid, ValoresTramo())
            e.q_ls = _max(e.q_ls, v.q_ls)
            e.v_ms = _max(e.v_ms, v.v_ms)
            e.j_mkm = _max(e.j_mkm, v.j_mkm)
            e.hf_m = _max(e.hf_m, v.hf_m)
    return out


def envolvente_nodos(por_turno: Sequence[Dict[str, ValoresNodo]]) -> Dict[str, ValoresNodo]:
    """La menor presión y carga de cada nudo entre los turnos (la cota es la misma)."""
    out: Dict[str, ValoresNodo] = {}
    for d in por_turno:
        for nid, v in d.items():
            e = out.setdefault(nid, ValoresNodo(cota=v.cota))
            e.presion = _min(e.presion, v.presion)
            e.carga = _min(e.carga, v.carga)
            if e.cota is None:
                e.cota = v.cota
    return out


def texto_turnos(turnos: Iterable[int]) -> str:
    """{1, 3} -> ',1,3,' (para filtrar con LIKE '%,3,%')."""
    s = sorted(set(int(t) for t in turnos))
    return "," + ",".join(str(t) for t in s) + "," if s else ""


def resumen(modo: str, turno: int, hay_calculo: bool) -> str:
    """Línea de estado del panel."""
    if modo == MODO_TURNOS:
        base = "Turnos de riego por color" + (f": solo el turno {turno}." if turno else ".")
        return base
    if turno:
        base = f"Red matriz del turno {turno}: solo los tramos por los que pasa agua."
    else:
        base = "Red matriz completa. Los rótulos dan el máximo de los turnos (la menor presión en los nudos)."
    if not hay_calculo:
        base += (" Sin turnos calculados: caudal y velocidad salen de la demanda de las "
                 "subunidades; presión, carga y pérdidas necesitan «Calcular turnos».")
    return base
