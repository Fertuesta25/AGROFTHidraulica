"""Diseño automático de la matriz: de la fuente a los hidrantes por los linderos.

Puro Python: no importa nada de QGIS.

Cuando ya están las subunidades y la fuente, los portalaterales y laterales de
cada subunidad los propone `diseno_subunidad` (con el hidrante en el extremo
del portalateral más cercano a la fuente, o al centro si conviene). Lo que
falta es la tubería que lleva el agua de la fuente a esos hidrantes: la
matriz. Aquí se traza y se dimensiona.

**El trazado.** La matriz va por los linderos de las subunidades, que es donde
en campo van los caminos y las calles: no cruza las plantaciones. Los bordes de
todos los polígonos forman un grafo; los vértices a menos de la tolerancia se
juntan, un vértice que cae sobre el lado de otro polígono lo parte, y las
islas que quedan (subunidades separadas por un camino) se unen por sus
vértices más cercanos, con el menor largo total (Kruskal). La fuente y cada
hidrante se enganchan al punto más cercano del lindero.

Con eso, la matriz es un **árbol de Steiner** en el grafo: la red ramificada
más corta que une la fuente con todos los hidrantes. Es un problema NP-difícil;
se usa la heurística de caminos más cortos de Takahashi y Matsumoto, que nunca
pasa del doble del óptimo y en redes de riego suele dar lo que trazaría un
proyectista: un tronco y ramales.

**Los turnos.** La matriz no lleva el agua de todas las subunidades a la vez:
con el caudal disponible de la fuente, las subunidades se reparten en turnos
(`turnos.repartir`). El caudal de diseño de cada tramo es el mayor que pasa
por él en algún turno.

**Los diámetros.** Con bombeo y precios en el catálogo, el **económico** de
cada tramo: el que hace mínimo el costo anual de la tubería (anualizado con la
tasa y la vida útil) más la energía que su pérdida de carga cuesta en cada
turno, con la velocidad máxima como límite. Sin precios o sin bombeo, el menor
diámetro que no pasa la velocidad máxima. Aguas abajo nunca crece.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from . import hidraulica as hyd
from .catalogo import CatalogoTuberias, Tuberia
from .red import ParametrosProyecto

Punto = Tuple[float, float]
INF = float("inf")


def _dist(a: Punto, b: Punto) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _proyectar(p: Punto, a: Punto, b: Punto) -> Tuple[Punto, float, float]:
    """(punto más cercano en el segmento, distancia, t en [0, 1])."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo2 = dx * dx + dy * dy
    if largo2 <= 0:
        return a, _dist(p, a), 0.0
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / largo2))
    q = (a[0] + t * dx, a[1] + t * dy)
    return q, _dist(p, q), t


# ---------------------------------------------------------------------------
# El grafo de linderos
# ---------------------------------------------------------------------------


class Grafo:
    """Nodos (puntos) y aristas con su largo, no dirigido."""

    def __init__(self, tolerancia: float = 0.5):
        self.tol = max(1e-6, tolerancia)
        self.puntos: List[Punto] = []
        self.ady: Dict[int, Dict[int, float]] = {}
        self._celdas: Dict[Tuple[int, int], List[int]] = {}
        #: aristas añadidas para unir islas o enganchar la fuente y los hidrantes
        self.puentes: Set[Tuple[int, int]] = set()

    # --- nodos y aristas ---------------------------------------------------

    def _celda(self, p: Punto) -> Tuple[int, int]:
        return int(math.floor(p[0] / self.tol)), int(math.floor(p[1] / self.tol))

    def nodo(self, p: Punto) -> int:
        """El nodo en p, o el que ya hay a menos de la tolerancia."""
        cx, cy = self._celda(p)
        mejor, dmin = None, self.tol
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in self._celdas.get((cx + dx, cy + dy), ()):
                    d = _dist(p, self.puntos[i])
                    if d <= dmin:
                        mejor, dmin = i, d
        if mejor is not None:
            return mejor
        i = len(self.puntos)
        self.puntos.append((float(p[0]), float(p[1])))
        self.ady[i] = {}
        self._celdas.setdefault((cx, cy), []).append(i)
        return i

    def arista(self, a: int, b: int, puente: bool = False) -> None:
        if a == b:
            return
        largo = _dist(self.puntos[a], self.puntos[b])
        self.ady[a][b] = min(largo, self.ady[a].get(b, INF))
        self.ady[b][a] = self.ady[a][b]
        if puente:
            self.puentes.add((min(a, b), max(a, b)))

    def quitar(self, a: int, b: int) -> None:
        self.ady[a].pop(b, None)
        self.ady[b].pop(a, None)

    def aristas(self) -> List[Tuple[int, int]]:
        return [(a, b) for a, vecinos in self.ady.items() for b in vecinos if a < b]

    # --- enganchar un punto ------------------------------------------------

    def conectar(self, p: Punto) -> int:
        """Engancha p al grafo: si cae a menos de la tolerancia de un nodo, ese
        nodo; si no, se parte la arista más cercana en el pie de la
        perpendicular y se une p a él con una arista nueva."""
        cx, cy = self._celda(p)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in self._celdas.get((cx + dx, cy + dy), ()):
                    if _dist(p, self.puntos[i]) <= self.tol:
                        return i
        mejor = None
        for a, b in self.aristas():
            q, d, t = _proyectar(p, self.puntos[a], self.puntos[b])
            if mejor is None or d < mejor[0]:
                mejor = (d, a, b, q, t)
        if mejor is None:
            return self.nodo(p)
        _d, a, b, q, _t = mejor
        pie = self.nodo(q)
        if pie not in (a, b):
            self.quitar(a, b)
            self.arista(a, pie)
            self.arista(pie, b)
        destino = self.nodo(p)
        if destino != pie:
            self.arista(destino, pie, puente=True)
        return destino

    # --- componentes -------------------------------------------------------

    def componentes(self) -> List[Set[int]]:
        vistos: Set[int] = set()
        salida = []
        for i in self.ady:
            if i in vistos:
                continue
            pila, comp = [i], set()
            while pila:
                n = pila.pop()
                if n in comp:
                    continue
                comp.add(n)
                pila.extend(v for v in self.ady[n] if v not in comp)
            vistos |= comp
            salida.append(comp)
        return salida

    def unir_islas(self) -> int:
        """Une las componentes por sus vértices más cercanos, con el menor
        largo total (Kruskal sobre los pares de vértices de islas distintas).
        Devuelve cuántos puentes se pusieron."""
        comps = self.componentes()
        if len(comps) <= 1:
            return 0
        de = {}
        for k, c in enumerate(comps):
            for n in c:
                de[n] = k
        nodos = list(self.ady)
        pares = []
        for i in range(len(nodos)):
            a = nodos[i]
            pa = self.puntos[a]
            for j in range(i + 1, len(nodos)):
                b = nodos[j]
                if de[a] != de[b]:
                    pares.append((_dist(pa, self.puntos[b]), a, b))
        pares.sort()
        padre = list(range(len(comps)))

        def raiz(k):
            while padre[k] != k:
                padre[k] = padre[padre[k]]
                k = padre[k]
            return k

        puestos = 0
        ancho = 0.0
        for d, a, b in pares:
            ra, rb = raiz(de[a]), raiz(de[b])
            if ra != rb:
                padre[ra] = rb
                self.arista(a, b, puente=True)
                ancho = max(ancho, d)
                puestos += 1
                if puestos == len(comps) - 1:
                    break
        # Con un solo puente por isla, para ir a la subunidad de enfrente había
        # que dar la vuelta por donde cayó el puente. Se cruza también por todos
        # los sitios que salvan lo mismo que una calle: de vértice a vértice y,
        # perpendicular, de cada vértice al lado de enfrente.
        cruce = max(10.0, 1.5 * ancho)
        for d, a, b in pares:
            if d > cruce:
                break
            if b not in self.ady[a]:
                self.arista(a, b, puente=True)
                puestos += 1
        for n in nodos:
            p = self.puntos[n]
            mejores: Dict[int, Tuple[float, int, int, Punto]] = {}
            for a, b in self.aristas():
                ka = de.get(a)
                if ka is None or ka == de[n] or de.get(b) != ka:
                    continue
                q, d, t = _proyectar(p, self.puntos[a], self.puntos[b])
                if d <= cruce and 0.0 < t < 1.0 and (ka not in mejores or d < mejores[ka][0]):
                    mejores[ka] = (d, a, b, q)
            for ka, (_d, a, b, q) in mejores.items():
                if b not in self.ady.get(a, {}):
                    continue                      # ya se partió por otro cruce
                pie = self.nodo(q)
                if pie not in (a, b):
                    self.quitar(a, b)
                    self.arista(a, pie)
                    self.arista(pie, b)
                    de[pie] = ka
                if pie != n and pie not in self.ady[n]:
                    self.arista(n, pie, puente=True)
                    puestos += 1
        return puestos

    # --- caminos -----------------------------------------------------------

    def dijkstra(self, origenes: Sequence[int]):
        dist = {o: 0.0 for o in origenes}
        previo: Dict[int, Optional[int]] = {o: None for o in origenes}
        cola = [(0.0, o) for o in origenes]
        heapq.heapify(cola)
        hechos: Set[int] = set()
        while cola:
            d, n = heapq.heappop(cola)
            if n in hechos:
                continue
            hechos.add(n)
            for v, w in self.ady[n].items():
                nd = d + w
                if nd < dist.get(v, INF):
                    dist[v] = nd
                    previo[v] = n
                    heapq.heappush(cola, (nd, v))
        return dist, previo


def grafo_de_linderos(anillos: Sequence[Sequence[Punto]], tolerancia: float = 0.5) -> Grafo:
    """El grafo de los bordes de los polígonos (anillos exteriores y huecos)."""
    g = Grafo(tolerancia)
    for anillo in anillos:
        pts = list(anillo)
        if len(pts) < 2:
            continue
        if _dist(pts[0], pts[-1]) > 1e-9:
            pts.append(pts[0])
        ids = [g.nodo(p) for p in pts]
        for a, b in zip(ids, ids[1:]):
            g.arista(a, b)
    # un vértice que cae sobre el lado de otro polígono (unión en T) lo parte
    for n in list(g.ady):
        p = g.puntos[n]
        for a, b in g.aristas():
            if n in (a, b):
                continue
            _q, d, t = _proyectar(p, g.puntos[a], g.puntos[b])
            if d <= g.tol and 0.0 < t < 1.0:
                g.quitar(a, b)
                g.arista(a, n)
                g.arista(n, b)
    g.unir_islas()
    return g


# ---------------------------------------------------------------------------
# El árbol de Steiner y sus tramos
# ---------------------------------------------------------------------------


def arbol_steiner(g: Grafo, raiz: int, terminales: Sequence[int]) -> Tuple[Set[Tuple[int, int]], List[int]]:
    """(aristas del árbol, terminales sin camino), por la heurística de
    Takahashi y Matsumoto: se agrega cada vez el terminal más cercano al árbol
    ya hecho, por su camino más corto."""
    en_arbol = {raiz}
    aristas: Set[Tuple[int, int]] = set()
    pendientes = [t for t in dict.fromkeys(terminales) if t != raiz]
    sin_camino: List[int] = []
    while pendientes:
        dist, previo = g.dijkstra(list(en_arbol))
        alcanzables = [t for t in pendientes if dist.get(t, INF) < INF]
        if not alcanzables:
            sin_camino.extend(pendientes)
            break
        t = min(alcanzables, key=lambda x: dist[x])
        n = t
        while n not in en_arbol:
            p = previo[n]
            aristas.add((min(n, p), max(n, p)))
            en_arbol.add(n)
            n = p
        pendientes = [x for x in pendientes if x not in en_arbol]
    return aristas, sin_camino


@dataclass
class TramoMatriz:
    """Un tramo de la matriz entre dos nodos de cálculo: la fuente, un
    hidrante o una bifurcación. Los vértices intermedios son solo geometría."""

    puntos: List[Punto]
    desde: int                     # nodo del grafo, aguas arriba
    hasta: int                     # aguas abajo
    aguas_abajo: Set[int] = field(default_factory=set)   # terminales que alimenta
    padre: Optional[int] = None    # índice del tramo de aguas arriba
    caudal_ls: float = 0.0         # el de diseño (el mayor de los turnos)
    caudales_turno: List[float] = field(default_factory=list)
    tuberia: Optional[Tuberia] = None
    velocidad: float = 0.0
    hf: float = 0.0                # con el caudal de diseño

    @property
    def largo(self) -> float:
        return sum(_dist(a, b) for a, b in zip(self.puntos, self.puntos[1:]))


def tramos_de_arbol(g: Grafo, aristas: Set[Tuple[int, int]], raiz: int,
                    terminales: Sequence[int]) -> List[TramoMatriz]:
    """Parte el árbol en tramos entre la raíz, los terminales y las
    bifurcaciones, orientados de la fuente hacia afuera (padres primero)."""
    ady: Dict[int, List[int]] = {}
    for a, b in aristas:
        ady.setdefault(a, []).append(b)
        ady.setdefault(b, []).append(a)
    if raiz not in ady:
        return []
    terminales_set = set(terminales)

    def es_corte(n):
        return n == raiz or n in terminales_set or len(ady.get(n, ())) != 2

    tramos: List[TramoMatriz] = []
    pila = [(raiz, None, None)]      # (nodo de corte, de dónde viene, índice del tramo padre)
    while pila:
        inicio, viene, padre = pila.pop()
        for v in ady[inicio]:
            if v == viene:
                continue
            camino, anterior, actual = [inicio, v], inicio, v
            while not es_corte(actual):
                siguiente = next(x for x in ady[actual] if x != anterior)
                camino.append(siguiente)
                anterior, actual = actual, siguiente
            tramos.append(TramoMatriz([g.puntos[n] for n in camino], inicio, actual,
                                      padre=padre))
            pila.append((actual, anterior, len(tramos) - 1))
    # qué terminales cuelgan de cada tramo, de las hojas hacia la raíz
    hijos: Dict[int, List[int]] = {}
    for i, t in enumerate(tramos):
        if t.padre is not None:
            hijos.setdefault(t.padre, []).append(i)

    def abajo(i):
        t = tramos[i]
        conj = {t.hasta} & terminales_set
        for h in hijos.get(i, ()):
            conj |= abajo(h)
        t.aguas_abajo = conj
        return conj

    for i, t in enumerate(tramos):
        if t.padre is None:
            abajo(i)
    return tramos


# ---------------------------------------------------------------------------
# Turnos y diámetros
# ---------------------------------------------------------------------------


def turnos_de(caudales: Dict[int, float], caudal_max: float) -> List[List[int]]:
    """Los terminales repartidos en turnos sin pasar del caudal disponible
    (0 = sin límite: un solo turno)."""
    from .turnos import SectorRiego, repartir

    if caudal_max <= 0:
        return [sorted(caudales)]
    sectores = [SectorRiego(id=str(k), caudal_ls=q) for k, q in caudales.items()]
    return [[int(s) for s in grupo] for grupo in repartir(sectores, caudal_max)]


@dataclass
class ResultadoMatriz:
    tramos: List[TramoMatriz] = field(default_factory=list)
    turnos: List[List[int]] = field(default_factory=list)
    criterio: str = ""             # "económico" o "velocidad"
    turnos_dados: int = 0          # cuántos turnos vinieron de la capa
    sin_camino: List[int] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)

    @property
    def largo(self) -> float:
        return sum(t.largo for t in self.tramos)


def dimensionar(tramos: List[TramoMatriz], caudales: Dict[int, float],
                turnos: List[List[int]], catalogo: CatalogoTuberias,
                parametros: ParametrosProyecto, material: Optional[str] = "PVC",
                pn_bar: Optional[float] = None, bombeado: bool = True) -> str:
    """Pone diámetro a cada tramo; devuelve el criterio usado."""
    from .economia import crf, precio_de

    p = parametros
    candidatas = sorted(catalogo.filtrar(material, pn_bar), key=lambda t: t.di_mm)
    if not candidatas:
        candidatas = sorted(catalogo.tuberias, key=lambda t: t.di_mm)
    con_precio = [t for t in candidatas if precio_de(t, catalogo) > 0]
    economico = bombeado and bool(con_precio)
    if economico:
        candidatas = con_precio
    factor = crf(p.tasa_interes, p.vida_util_anios)
    eta = max(p.eficiencia_bomba * p.eficiencia_motor, 1e-6)
    n_turnos = max(1, len(turnos))
    horas_turno = p.horas_riego_dia * p.dias_riego_anio / n_turnos

    for t in tramos:
        t.caudales_turno = [sum(caudales.get(k, 0.0) for k in grupo if k in t.aguas_abajo)
                            for grupo in turnos] or [sum(caudales.get(k, 0.0)
                                                         for k in t.aguas_abajo)]
        t.caudal_ls = max(t.caudales_turno)
        q = t.caudal_ls / 1000.0
        validas = [c for c in candidatas if c.velocidad(q) <= p.v_max + 1e-9]
        if not validas:
            t.tuberia = candidatas[-1]
        elif not economico:
            t.tuberia = validas[0]
        else:
            def anual(c: Tuberia) -> float:
                energia = 0.0
                for qt in t.caudales_turno:
                    q_m3s = qt / 1000.0
                    if q_m3s <= 0:
                        continue
                    hf = hyd.hf(q_m3s, t.largo, c.di_m, p.metodo_perdida, c.c_hw, c.rug_mm)
                    kw = 1000.0 * hyd.G * q_m3s * hf / eta / 1000.0
                    energia += kw * horas_turno * p.tarifa_energia
                return factor * precio_de(c, catalogo) * t.largo + energia
            t.tuberia = min(validas, key=anual)
    # aguas abajo nunca más grande que aguas arriba
    for t in tramos:                       # padres antes que hijos
        if t.padre is not None:
            arriba = tramos[t.padre].tuberia
            if arriba is not None and t.tuberia is not None and t.tuberia.di_mm > arriba.di_mm:
                t.tuberia = arriba
    for t in tramos:
        q = t.caudal_ls / 1000.0
        if t.tuberia is not None and q > 0:
            t.velocidad = t.tuberia.velocidad(q)
            t.hf = hyd.hf(q, t.largo, t.tuberia.di_m, p.metodo_perdida, t.tuberia.c_hw,
                          t.tuberia.rug_mm)
    return "económico" if economico else "velocidad"


def disenar_matriz(anillos: Sequence[Sequence[Punto]], fuente: Punto,
                   hidrantes: Sequence[Tuple[Punto, float]], catalogo: CatalogoTuberias,
                   parametros: ParametrosProyecto, caudal_max_ls: float = 0.0,
                   material: Optional[str] = "PVC", pn_bar: Optional[float] = None,
                   bombeado: bool = True, tolerancia: float = 0.5,
                   turnos_dados: Optional[Sequence[int]] = None) -> ResultadoMatriz:
    """La matriz de la fuente a los hidrantes [(punto, caudal L/s)], por los
    linderos de los polígonos `anillos`, con sus diámetros.

    `turnos_dados`: el turno de cada hidrante (en el mismo orden; 0 = sin turno),
    por ejemplo el del campo «turno» de su subunidad. Los que no lo tengan se
    reparten con el caudal disponible en turnos aparte."""
    res = ResultadoMatriz()
    if not hidrantes:
        res.mensajes.append("No hay hidrantes que alimentar.")
        return res
    g = grafo_de_linderos(anillos, tolerancia)
    raiz = g.conectar(fuente)
    terminales, caudales = [], {}
    for punto, q in hidrantes:
        n = g.conectar(punto)
        terminales.append(n)
        caudales[n] = caudales.get(n, 0.0) + max(0.0, q)
    if len(g.componentes()) > 1:
        g.unir_islas()
    aristas, res.sin_camino = arbol_steiner(g, raiz, terminales)
    res.tramos = tramos_de_arbol(g, aristas, raiz, terminales)
    dados = list(turnos_dados or [])
    if any(int(n or 0) > 0 for n in dados):
        por_turno: Dict[int, List[int]] = {}
        libres: Dict[int, float] = {}
        for nodo, n in zip(terminales, dados + [0] * (len(terminales) - len(dados))):
            if int(n or 0) > 0:
                por_turno.setdefault(int(n), [])
                if nodo not in por_turno[int(n)]:
                    por_turno[int(n)].append(nodo)
        asignados = {x for grupo in por_turno.values() for x in grupo}
        for nodo in terminales:
            if nodo not in asignados:
                libres[nodo] = caudales[nodo]
        res.turnos = [sorted(por_turno[k]) for k in sorted(por_turno)]
        res.turnos_dados = len(res.turnos)
        if libres:
            res.turnos += turnos_de(libres, caudal_max_ls)
            res.mensajes.append(
                f"{len(libres)} hidrante(s) sin turno en la capa: se repartieron aparte.")
    else:
        res.turnos = turnos_de(caudales, caudal_max_ls)
    res.criterio = dimensionar(res.tramos, caudales, res.turnos, catalogo, parametros,
                               material, pn_bar, bombeado)
    # que los hidrantes queden en el punto exacto que se dio (no en el del grafo)
    exacto = {g.conectar(p): p for p, _q in hidrantes}
    exacto[raiz] = fuente
    for t in res.tramos:
        if t.desde in exacto:
            t.puntos[0] = exacto[t.desde]
        if t.hasta in exacto:
            t.puntos[-1] = exacto[t.hasta]
    if res.sin_camino:
        res.mensajes.append(f"{len(res.sin_camino)} hidrante(s) sin camino por los linderos.")
    return res
