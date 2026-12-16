"""Línea de cargas de la red matriz de un turno: los datos del diagrama.

Puro Python, sin QGIS: la ventana de diagramas (gui/diagrama_presiones.py) solo
lo lleva a píxeles.

Todas las alturas se miden sobre el **nivel del agua en la fuente**. Así, en el
cabezal la línea arranca con la ADT y desde ahí solo puede bajar: lo que se
pierde en el cabezal de filtrado, en la matriz y en cada válvula. En cada nudo
la presión es la distancia entre la línea y el terreno, que también se da sobre
el agua de la fuente.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import adt as adt_mod
from . import subunidades as sub_mod
from .red import Red, TipoNodo, TipoTramo
from .i18n import tr
from .i18n import tr

#: los tramos que forman la red matriz (la conducción hasta las válvulas)
TIPOS_MATRIZ = (TipoTramo.MATRIZ, TipoTramo.SECUNDARIA, TipoTramo.IMPULSION)
#: caudal por debajo del cual un tramo se da por parado (m3/s)
Q_MIN = 1e-7

Punto = Tuple[float, float]


@dataclass
class NodoM:
    id: str
    x: float
    y: float
    cota: float          # m s. n. m.
    h: float             # carga sobre el agua de la fuente, m
    terreno: float       # cota sobre el agua de la fuente, m
    presion: float       # m.c.a.


@dataclass
class TramoM:
    id: str
    a: str
    b: str
    nominal: str
    q_ls: float
    activo: bool
    puntos: List[Punto] = field(default_factory=list)


@dataclass
class ValvulaM:
    id: str
    nombre: str          # «S17-V17»
    nodo: str            # el de la matriz, donde llega el agua
    salida: str          # el de la subunidad
    h_llega: float
    h_sale: float
    p_llega: float
    p_sale: float
    subunidad: str = ""  # la de la red (su sector)


@dataclass
class Cabezal:
    nodo: str            # salida de la bomba
    h_bomba: float       # lo que entrega la bomba (sobre el agua de la fuente)
    h_sale: float        # tras el cabezal de filtrado (lo que entra en la matriz)


@dataclass
class DiagramaMatriz:
    turno: str = ""
    q_ls: float = 0.0
    adt: Optional[float] = None      # la ADT requerida, la del cálculo de ADT
    agua: float = 0.0                # nivel del agua en la fuente, m s. n. m.
    cabezal: Optional[Cabezal] = None
    nodos: Dict[str, NodoM] = field(default_factory=dict)
    tramos: List[TramoM] = field(default_factory=list)
    valvulas: List[ValvulaM] = field(default_factory=list)
    composicion: List[Tuple[str, float]] = field(default_factory=list)
    notas: List[str] = field(default_factory=list)

    @property
    def vacio(self) -> bool:
        return not any(t.activo for t in self.tramos)

    @property
    def activos(self) -> List[TramoM]:
        return [t for t in self.tramos if t.activo]

    @property
    def h_max(self) -> float:
        hs = [n.h for n in self.nodos.values()]
        if self.cabezal is not None:
            hs.append(self.cabezal.h_bomba)
        if self.adt is not None:
            hs.append(self.adt)
        return max(hs) if hs else 1.0

    def filas(self) -> List[Tuple]:
        """Para copiar: nudo, cota, carga sobre el agua, presión."""
        orden = sorted(self.nodos.values(), key=lambda n: -n.h)
        return [(n.id, round(n.cota, 2), round(n.h, 2), round(n.presion, 2)) for n in orden]


def nivel_del_agua(red: Red) -> float:
    """La referencia de las alturas: el nivel del agua en la fuente, con el
    mismo criterio que la ADT (en un reservorio o un pozo, su carga fija)."""
    fuentes = red.fuentes()
    if not fuentes:
        return 0.0
    f = fuentes[0]
    if f.tipo in (TipoNodo.RESERVORIO, TipoNodo.BOMBEO) and f.carga_fija is not None:
        return float(f.carga_fija)
    if f.tipo == TipoNodo.TANQUE:
        return float(f.carga_de_fuente)
    return float(f.carga if f.carga is not None else f.cota or 0.0)


def _carga(n) -> Optional[float]:
    if n is None:
        return None
    if n.carga is not None:
        return n.carga
    if n.presion is not None:
        return (n.cota or 0.0) + n.presion
    return None


def _nominal(t) -> str:
    tub = getattr(t, "tuberia", None)
    return str(getattr(tub, "nominal", "") or "") if tub is not None else ""


def calcular(red: Red, adt=None, geometrias: Optional[Dict[str, Sequence[Punto]]] = None,
             turno: str = "") -> DiagramaMatriz:
    """El diagrama de la red matriz de una red ya calculada (la de un turno).

    `adt`: el `ResultadoADT` de esa red (para la ADT requerida y su
    composición). `geometrias`: tramo → puntos (x, y) de su traza; sin ellas,
    cada tramo va recto de nudo a nudo.
    """
    d = DiagramaMatriz(turno=turno)
    geometrias = geometrias or {}
    agua = nivel_del_agua(red)
    d.agua = agua

    def nodo_m(nid) -> Optional[NodoM]:
        if nid in d.nodos:
            return d.nodos[nid]
        n = red.nodos.get(nid)
        c = _carga(n)
        if n is None or c is None:
            return None
        cota = float(n.cota or 0.0)
        m = NodoM(nid, n.x, n.y, cota, c - agua, cota - agua, c - cota)
        d.nodos[nid] = m
        return m

    # la matriz: todos sus tramos, en servicio o no (los parados, en gris)
    for t in red.tramos.values():
        if t.tipo not in TIPOS_MATRIZ:
            continue
        a, b = red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)
        if a is None or b is None:
            continue
        q = abs(t.caudal_m3s or 0.0)
        activo = q > Q_MIN and t.abierto
        # el sentido del agua: del de más carga al de menos
        ia, ib = t.nodo_ini, t.nodo_fin
        if activo and (t.caudal_m3s or 0.0) < 0:
            ia, ib = ib, ia
        pts = list(geometrias.get(t.id) or [(a.x, a.y), (b.x, b.y)])
        tm = TramoM(t.id, ia, ib, _nominal(t), q * 1000.0, activo, pts)
        d.tramos.append(tm)
        if activo:
            nodo_m(ia)
            nodo_m(ib)

    # la bomba y el cabezal: de la salida de la bomba, por las válvulas que no
    # son de ninguna subunidad (el cabezal de filtrado modelado como tramo),
    # hasta donde empieza la matriz
    bomba = next((t for t in red.tramos.values() if t.es_bomba
                  and abs(t.caudal_m3s or 0.0) > Q_MIN), None)
    if bomba is not None:
        salida = bomba.nodo_fin if (bomba.caudal_m3s or 0.0) >= 0 else bomba.nodo_ini
        ns = nodo_m(salida)
        if ns is not None:
            fin, vistos = salida, {salida}
            while True:
                sig = next((t for t in red.tramos.values() if t.es_valvula and not t.subunidad
                            and abs(t.caudal_m3s or 0.0) > Q_MIN
                            and fin in (t.nodo_ini, t.nodo_fin)
                            and ({t.nodo_ini, t.nodo_fin} - vistos)), None)
                if sig is None:
                    break
                fin = (set((sig.nodo_ini, sig.nodo_fin)) - vistos).pop()
                vistos.add(fin)
            nf = nodo_m(fin)
            d.cabezal = Cabezal(salida, ns.h, nf.h if nf is not None else ns.h)

    # las válvulas de las subunidades que riegan
    activos = set(d.nodos)
    for t in red.tramos.values():
        if not t.es_valvula or abs(t.caudal_m3s or 0.0) <= Q_MIN:
            continue
        if not t.subunidad and not t.valvula:
            continue
        a, b = t.nodo_ini, t.nodo_fin
        if (t.caudal_m3s or 0.0) < 0:
            a, b = b, a
        if a not in activos:
            continue
        ma, mb = nodo_m(a), red.nodos.get(b)
        cb = _carga(mb)
        if ma is None or cb is None or (d.cabezal is not None and a == d.cabezal.nodo):
            continue
        if d.cabezal is not None and not t.subunidad:
            continue
        nombre = sub_mod.nombre_visible(t.subunidad or "", t.id, t.id)
        d.valvulas.append(ValvulaM(t.id, nombre, a, b, ma.h, cb - agua, ma.presion,
                                   cb - float(mb.cota or 0.0), t.subunidad or ""))
    d.valvulas.sort(key=lambda v: sub_mod._clave_natural(v.nombre))
    if bomba is not None:
        d.q_ls = abs(bomba.caudal_m3s or 0.0) * 1000.0
    else:
        d.q_ls = max((t.q_ls for t in d.tramos if t.activo), default=0.0)
    if adt is not None and getattr(adt, "adt", 0.0):
        d.adt = float(adt.adt)
        d.composicion = composicion(red, adt)
    if d.vacio:
        d.notas.append(tr("La matriz no lleva caudal en esta red: calcule los turnos primero."))
    return d


def composicion(red: Red, res) -> List[Tuple[str, float]]:
    """Los componentes de la ADT, con la pérdida en la red repartida en lo que
    se ve en el diagrama: cabezal, matriz, válvula de la subunidad y lo que se
    pierde dentro de ella. Suman la ADT."""
    salida: List[Tuple[str, float]] = []
    nodos, tramos = adt_mod._ruta_a_fuente(red, res.nodo_critico) if res.nodo_critico else ([], [])
    sub = ""
    partes = {"cabezal": 0.0, "matriz": 0.0, "valvula": 0.0, "dentro": 0.0}
    for tid in tramos:
        t = red.tramos.get(tid)
        if t is None or t.es_bomba:
            continue
        hf = adt_mod.hf_que_cuenta(t)
        if t.es_valvula and not t.subunidad:
            partes["cabezal"] += hf
        elif t.es_valvula:
            partes["valvula"] += hf
            sub = t.subunidad or sub
        elif t.tipo in TIPOS_MATRIZ:
            partes["matriz"] += hf
        else:
            partes["dentro"] += hf
            sub = t.subunidad or sub
    nombre = sub or "la subunidad"
    for c in res.componentes:
        concepto = c.concepto
        if concepto.lower().startswith("pérdida en la red"):
            reparto = [("Cabezal de filtrado", partes["cabezal"]),
                       ("Matriz hasta la válvula" + (tr(" de {sub}").format(sub=sub) if sub else ""), partes["matriz"]),
                       (tr("Válvula de {nombre} (pérdida propia)").format(nombre=nombre), partes["valvula"]),
                       (tr("Portalateral y lateral en {nombre}").format(nombre=nombre), partes["dentro"])]
            resto = c.valor - sum(v for _k, v in reparto)
            salida += [(k, v) for k, v in reparto if v > 0.005]
            if abs(resto) > 0.05:
                salida.append(("Otras pérdidas en la red", resto))
            continue
        if concepto.lower().startswith("desnivel"):
            concepto = tr("Desnivel agua → gotero más exigente")
        elif concepto.lower().startswith("presión de operación"):
            concepto = tr("Presión de diseño del emisor")
        salida.append((concepto, c.valor))
    return salida


# ---------------------------------------------------------------------------
# curvas de nivel sobre una rejilla regular
# ---------------------------------------------------------------------------


def rejilla_idw(puntos: Sequence[Tuple[float, float, float]], caja: Tuple[float, float, float, float],
                n: int = 60, vecinos: int = 8) -> Tuple[List[float], List[float], List[List[float]]]:
    """Terreno en rejilla a partir de cotas sueltas (inverso de la distancia).
    Se usa cuando no hay MDE: las cotas de los nodos de la red."""
    x0, y0, x1, y1 = caja
    xs = [x0 + (x1 - x0) * i / (n - 1) for i in range(n)]
    ny = max(2, int(round(n * (y1 - y0) / max(1e-9, x1 - x0))))
    ys = [y0 + (y1 - y0) * j / (ny - 1) for j in range(ny)]
    # una rejilla gruesa de cubetas para no recorrer todos los puntos
    celda = max((x1 - x0), (y1 - y0)) / 20 or 1.0
    cubetas: Dict[Tuple[int, int], List[Tuple[float, float, float]]] = {}
    for p in puntos:
        cubetas.setdefault((int(p[0] // celda), int(p[1] // celda)), []).append(p)
    z = []
    for y in ys:
        fila = []
        for x in xs:
            cx, cy = int(x // celda), int(y // celda)
            cerca: List[Tuple[float, float]] = []
            r = 1
            while len(cerca) < vecinos and r < 25:
                cerca = [(math.hypot(px - x, py - y), pz)
                         for i in range(cx - r, cx + r + 1) for j in range(cy - r, cy + r + 1)
                         for px, py, pz in cubetas.get((i, j), ())]
                r += 1
            cerca.sort()
            cerca = cerca[:vecinos]
            if not cerca:
                fila.append(None)
                continue
            if cerca[0][0] < 1e-6:
                fila.append(cerca[0][1])
                continue
            w = [1.0 / dd ** 2 for dd, _ in cerca]
            fila.append(sum(wi * zz for wi, (_d, zz) in zip(w, cerca)) / sum(w))
        z.append(fila)
    return xs, ys, z


def curvas_de_nivel(xs: Sequence[float], ys: Sequence[float], z: Sequence[Sequence[Optional[float]]],
                    intervalo: float = 1.0) -> Dict[float, List[List[Punto]]]:
    """Curvas de nivel (cuadrados que marchan) de una rejilla z[j][i] sobre
    (xs[i], ys[j]), cada `intervalo` m, unidas en polilíneas."""
    valores = [v for fila in z for v in fila if v is not None]
    if not valores:
        return {}
    lo, hi = min(valores), max(valores)
    if hi - lo < 1e-6:
        return {}
    while (hi - lo) / intervalo > 60:
        intervalo *= 2
    niveles = []
    nv = math.ceil(lo / intervalo) * intervalo
    while nv <= hi:
        niveles.append(round(nv, 3))
        nv += intervalo
    salida: Dict[float, List[List[Punto]]] = {}
    for nivel in niveles:
        segs = []
        for j in range(len(ys) - 1):
            for i in range(len(xs) - 1):
                esq = [((xs[i], ys[j]), z[j][i]), ((xs[i + 1], ys[j]), z[j][i + 1]),
                       ((xs[i + 1], ys[j + 1]), z[j + 1][i + 1]), ((xs[i], ys[j + 1]), z[j + 1][i])]
                if any(v is None for _p, v in esq):
                    continue
                cortes = []
                # un vértice justo en el nivel cuenta como apenas por encima:
                # así cada celda corta un número par de lados
                ref = nivel - 1e-9 * max(1.0, abs(nivel))
                for (pa, za), (pb, zb) in zip(esq, esq[1:] + esq[:1]):
                    if (za - ref) * (zb - ref) < 0:
                        t = min(1.0, max(0.0, (nivel - za) / (zb - za)))
                        cortes.append((pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1])))
                for k in range(0, len(cortes) - 1, 2):
                    segs.append((cortes[k], cortes[k + 1]))
        if segs:
            salida[nivel] = _unir(segs)
    return salida


def _unir(segs: List[Tuple[Punto, Punto]]) -> List[List[Punto]]:
    """Une segmentos que comparten extremos en polilíneas."""
    clave = lambda p: (round(p[0], 3), round(p[1], 3))  # noqa: E731
    por_punto: Dict[Tuple[float, float], List[int]] = {}
    for k, (a, b) in enumerate(segs):
        por_punto.setdefault(clave(a), []).append(k)
        por_punto.setdefault(clave(b), []).append(k)
    usado = [False] * len(segs)
    lineas = []
    for k in range(len(segs)):
        if usado[k]:
            continue
        usado[k] = True
        linea = [segs[k][0], segs[k][1]]
        for extremo in (1, 0):
            while True:
                p = linea[-1] if extremo else linea[0]
                sig = next((m for m in por_punto.get(clave(p), ()) if not usado[m]), None)
                if sig is None:
                    break
                usado[sig] = True
                a, b = segs[sig]
                otro = b if clave(a) == clave(p) else a
                if extremo:
                    linea.append(otro)
                else:
                    linea.insert(0, otro)
        lineas.append(linea)
    return lineas


def activos_en(d: DiagramaMatriz, poligonos) -> List[bool]:
    """Qué polígonos de subunidad riegan en el turno del diagrama.

    `poligonos`: (id, nombre, turno, anillo). Riega el que una válvula en
    servicio nombra (por su id o su nombre) o, sin eso, el que tiene el turno
    del diagrama en su campo turno."""
    nombres = set()
    for v in d.valvulas:
        for k in (v.subunidad, v.nombre, v.nombre.split("-")[0]):
            if k:
                nombres.add(str(k).strip().upper())
    turno = str(d.turno or "").strip().upper().lstrip("T")
    salida = []
    for pid, nombre, t, _anillo in poligonos:
        si = any(str(k or "").strip().upper() in nombres for k in (pid, nombre) if k)
        if not si and not nombres and turno:
            si = str(t or "").strip().upper().lstrip("T") == turno
        salida.append(si)
    return salida


def filas_texto(d: DiagramaMatriz, separador: str = "\t") -> str:
    """Para «Copiar datos»: válvulas, nudos y composición de la ADT."""
    if d is None or d.vacio:
        return ""
    lineas = [f"Red matriz{' turno ' + d.turno if d.turno else ''}: {texto(d)}"]
    if d.cabezal is not None:
        lineas.append(separador.join(("cabezal", "sale de la bomba (m)", "sale del cabezal (m)")))
        lineas.append(separador.join(str(c) for c in (
            d.cabezal.nodo, round(d.cabezal.h_bomba, 2), round(d.cabezal.h_sale, 2))))
        lineas.append("")
    if d.valvulas:
        lineas.append(separador.join(("válvula", "nudo", "llega (m)", "deja (m)",
                                      "P llega (m)", "P deja (m)")))
        for v in d.valvulas:
            lineas.append(separador.join(str(c) for c in (
                v.nombre, v.nodo, round(v.h_llega, 2), round(v.h_sale, 2),
                round(v.p_llega, 2), round(v.p_sale, 2))))
        lineas.append("")
    lineas.append(separador.join(("nudo", "cota (m s. n. m.)", "carga sobre el agua (m)",
                                  "presión (m)")))
    for fila in d.filas():
        lineas.append(separador.join(str(c) for c in fila))
    if d.composicion:
        lineas.append("")
        lineas.append("Composición de la ADT")
        for k, v in d.composicion:
            lineas.append(separador.join((k, f"{v:.2f}")))
        if d.adt is not None:
            lineas.append(separador.join(("ADT", f"{d.adt:.2f}")))
    return "\n".join(lineas)


def _dentro(x: float, y: float, anillo: Sequence[Punto]) -> bool:
    """Punto en polígono (rayo hacia +x)."""
    dentro = False
    n = len(anillo)
    for i in range(n):
        (x1, y1), (x2, y2) = anillo[i], anillo[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            dentro = not dentro
    return dentro


def recortar_curvas(curvas: Dict[float, List[List[Punto]]],
                    anillos: Sequence[Sequence[Punto]]) -> Dict[float, List[List[Punto]]]:
    """Las curvas de nivel solo dentro de esos polígonos: cada polilínea se
    parte en los tramos cuyos vértices caen dentro de alguno."""
    cajas = [(min(x for x, _ in a), min(y for _, y in a), max(x for x, _ in a),
              max(y for _, y in a)) for a in anillos]

    def adentro(q):
        return any(c[0] <= q[0] <= c[2] and c[1] <= q[1] <= c[3] and _dentro(q[0], q[1], a)
                   for a, c in zip(anillos, cajas))

    salida: Dict[float, List[List[Punto]]] = {}
    for nivel, lineas in curvas.items():
        partes = []
        for linea in lineas:
            actual: List[Punto] = []
            for q in linea:
                if adentro(q):
                    actual.append(q)
                elif actual:
                    if len(actual) > 1:
                        partes.append(actual)
                    actual = []
            if len(actual) > 1:
                partes.append(actual)
        if partes:
            salida[nivel] = partes
    return salida


def suavizar(z: Sequence[Sequence[Optional[float]]], pasadas: int = 2) -> List[List[Optional[float]]]:
    """Filtro 1-2-1 en las dos direcciones, `pasadas` veces, sin tocar los
    huecos (None). Quita el escalonado del MDE en la superficie 3D."""
    actual = [list(f) for f in z]
    nf = len(actual)
    nc = len(actual[0]) if nf else 0
    pesos = ((-1, 1.0), (0, 2.0), (1, 1.0))
    for _ in range(max(0, pasadas)):
        for eje in (0, 1):
            nuevo = [list(f) for f in actual]
            for j in range(nf):
                for i in range(nc):
                    if actual[j][i] is None:
                        continue
                    suma = peso = 0.0
                    for k, w in pesos:
                        jj, ii = (j + k, i) if eje else (j, i + k)
                        if 0 <= jj < nf and 0 <= ii < nc and actual[jj][ii] is not None:
                            suma += w * actual[jj][ii]
                            peso += w
                    nuevo[j][i] = suma / peso
            actual = nuevo
    return actual


class Terreno:
    """El terreno de una rejilla (xs, ys, z en m s. n. m.) como función
    z(x, y) sobre el agua de la fuente, con interpolación bilineal."""

    def __init__(self, rejilla, agua: float = 0.0, pasadas: int = 2):
        self.xs, self.ys, z = rejilla
        self.z = suavizar(z, pasadas)
        self.agua = agua
        valores = [v for f in self.z for v in f if v is not None]
        self.media = sum(valores) / len(valores) if valores else agua

    def __call__(self, x: float, y: float) -> float:
        xs, ys, z = self.xs, self.ys, self.z
        dx = (xs[-1] - xs[0]) / (len(xs) - 1)
        dy = (ys[-1] - ys[0]) / (len(ys) - 1)
        i = min(max(int((x - xs[0]) / dx), 0), len(xs) - 2)
        j = min(max(int((y - ys[0]) / dy), 0), len(ys) - 2)
        tx = min(max((x - xs[i]) / dx, 0.0), 1.0)
        ty = min(max((y - ys[j]) / dy, 0.0), 1.0)
        c = (z[j][i], z[j][i + 1], z[j + 1][i], z[j + 1][i + 1])
        if any(v is None for v in c):
            v = [q for q in c if q is not None]
            return (sum(v) / len(v) if v else self.media) - self.agua
        return (c[0] * (1 - tx) * (1 - ty) + c[1] * tx * (1 - ty)
                + c[2] * (1 - tx) * ty + c[3] * tx * ty) - self.agua


def densificar(puntos: Sequence[Punto], paso: float) -> List[Punto]:
    """Puntos cada `paso` m como mucho, para que una línea siga el relieve."""
    if not puntos:
        return []
    salida = [tuple(puntos[0])]
    for (x1, y1), (x2, y2) in zip(puntos, puntos[1:]):
        n = max(1, int(math.hypot(x2 - x1, y2 - y1) / max(paso, 1e-9)))
        salida += [(x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n) for k in range(1, n + 1)]
    return salida


def puntos_a_lo_largo(puntos: Sequence[Punto], partes: int) -> List[Punto]:
    """Los `partes - 1` puntos que dividen la polilínea en partes iguales."""
    largos = [0.0]
    for (x1, y1), (x2, y2) in zip(puntos, puntos[1:]):
        largos.append(largos[-1] + math.hypot(x2 - x1, y2 - y1))
    total = largos[-1]
    salida = []
    if total <= 0 or partes < 2:
        return salida
    k = 0
    for i in range(1, partes):
        objetivo = total * i / partes
        while k < len(largos) - 2 and largos[k + 1] < objetivo:
            k += 1
        tramo = largos[k + 1] - largos[k] or 1.0
        t = (objetivo - largos[k]) / tramo
        (x1, y1), (x2, y2) = puntos[k], puntos[k + 1]
        salida.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
    return salida


#: Qué dicen los rótulos del diagrama de la matriz: la presión (m c.a., lo
#: que marca un manómetro y se compara con la presión aguas arriba de las
#: válvulas) o la carga (altura sobre el agua de la fuente).
ROTULO_PRESION = "presion"
ROTULO_CARGA = "carga"
ROTULOS = ((ROTULO_PRESION, "Presión (m c.a.)"), (ROTULO_CARGA, "Carga sobre el agua"))


def valor_rotulo(cosa, modo: str = ROTULO_PRESION) -> float:
    """El número del rótulo de un nudo (`NodoM`) o de una válvula (`ValvulaM`)."""
    if isinstance(cosa, ValvulaM):
        return cosa.p_llega if modo == ROTULO_PRESION else cosa.h_llega
    return cosa.presion if modo == ROTULO_PRESION else cosa.h


def titulo_diagrama(modo: str = ROTULO_PRESION) -> str:
    return (tr("Diagrama de presiones de la red matriz") if modo == ROTULO_PRESION
            else tr("Línea de cargas de la red matriz"))


#: diferencia (m) por debajo de la cual la bomba da justo la ADT requerida
TOLERANCIA_ADT = 0.05


def rotulo_cabezal(d: DiagramaMatriz, modo: str = ROTULO_CARGA) -> str:
    """El rótulo de la barra de la bomba en el dibujo.

    La barra mide lo que la bomba entrega en esta simulación (`h_bomba`); la
    ADT es lo que el turno necesita. Con la bomba a más giro del necesario las
    dos no coinciden y el rótulo dice las dos, para que lo que se resta en el
    cabezal cuadre con la barra y no con la ADT.
    """
    if d is None or d.cabezal is None:
        return ""
    c = d.cabezal
    if d.adt is not None and abs(c.h_bomba - d.adt) > TOLERANCIA_ADT:
        txt = tr("Bomba {c_h_bomba:.1f} m (ADT requerida {d_adt:.1f} m)").format(c_h_bomba=c.h_bomba, d_adt=d.adt)
    else:
        txt = tr("ADT {c_h_bomba:.1f} m").format(c_h_bomba=c.h_bomba)
    if c.h_bomba - c.h_sale > TOLERANCIA_ADT:
        if modo == ROTULO_PRESION:
            # la presión con que sale del cabezal: la del nudo donde la carga
            # ya es la de salida (el primero de la matriz)
            sale = next((n for n in d.nodos.values()
                         if n.id != c.nodo and abs(n.h - c.h_sale) < 1e-6), None)
            txt += f"\ncabezal −{c.h_bomba - c.h_sale:.1f} m"
            if sale is not None:
                txt += tr(" · sale con {sale_presion:.1f} m de presión").format(sale_presion=sale.presion)
        else:
            txt += f"\ncabezal −{c.h_bomba - c.h_sale:.1f} m → {c.h_sale:.1f}"
    return txt


def texto(d: DiagramaMatriz) -> str:
    """Una línea con lo esencial, para debajo del dibujo."""
    if d is None or d.vacio:
        return " ".join(d.notas) if d is not None else ""
    partes = [tr("Turno {d_turno}: {d_q_ls:.2f} L/s").format(d_turno=d.turno, d_q_ls=d.q_ls) if d.turno else f"{d.q_ls:.2f} L/s"]
    if d.adt is not None:
        partes.append(tr("ADT requerida {d_adt:.1f} m").format(d_adt=d.adt))
    if d.cabezal is not None:
        if d.adt is None or abs(d.cabezal.h_bomba - d.adt) > TOLERANCIA_ADT:
            partes.append(tr("la bomba entrega {d_cabezal_h_bomba:.1f} m").format(d_cabezal_h_bomba=d.cabezal.h_bomba))
        partes.append(tr("sale del cabezal con {d_cabezal_h_sale:.1f} m").format(d_cabezal_h_sale=d.cabezal.h_sale))
    if d.valvulas:
        lo = min(d.valvulas, key=lambda v: v.h_llega)
        partes.append(tr("llega menos a {lo_nombre}: {lo_h_llega:.1f} m ({lo_p_llega:.1f} m de presión)").format(lo_nombre=lo.nombre, lo_h_llega=lo.h_llega, lo_p_llega=lo.p_llega))
    partes.append(tr("alturas sobre el agua de la fuente ({d_agua:.1f} m s. n. m.)").format(d_agua=d.agua))
    return "; ".join(partes) + "."
