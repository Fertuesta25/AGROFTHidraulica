"""Dónde van las ventosas y las purgas de la conducción.

El aire que se queda en los puntos altos de una tubería estrangula el paso,
falsea las presiones y, al salir de golpe, da golpes de ariete; el agua que se
queda en los puntos bajos no se puede vaciar ni lavar. Por eso la conducción
(matriz, secundarias, impulsión) lleva:

* **ventosa de triple efecto** en cada punto alto, a la salida de la bomba,
  donde la pendiente de subida se suaviza o la de bajada se acentúa (ahí el
  aire se acumula aunque no sea un máximo), y cada cierta distancia en los
  tramos largos sin ninguna de las anteriores;
* **purga o desagüe** en cada punto bajo y al final de una línea ciega.

Es el criterio de la AWWA M51 y de los manuales de riego habituales. Se busca
sobre el perfil de cada recorrido desde la fuente, simplificado con
Douglas-Peucker en vertical para que el ruido del MDE (medio metro arriba o
abajo) no siembre ventosas cada diez metros.

Puro Python: el perfil lo pone quien llama (con el MDE, o con las cotas de los
nodos si no lo hay).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .red import Red, TipoTramo
from .i18n import tr
from .i18n import tr

CONDUCCION = (TipoTramo.MATRIZ, TipoTramo.SECUNDARIA, TipoTramo.IMPULSION)

VENTOSA = "ventosa"
PURGA = "purga"

# --- clase de la ventosa (0.120.0), con la simbología de la AWWA M51 --------
#: ○ expulsora de aire (automática): solo saca el aire que se va juntando con
#: la tubería en presión, por un orificio pequeño. No deja entrar aire.
EXPULSORA = "expulsora"
#: ● de admisión y expulsión (cinética): orificio grande, saca el aire al
#: llenar y lo deja entrar al vaciar o cuando hay vacío.
ADMISION_EXPULSION = "admision_expulsion"
#: ◐ combinada (triple efecto): las dos en un cuerpo.
COMBINADA = "combinada"

NOMBRE_CLASE = {
    EXPULSORA: "Ventosa expulsora de aire",
    ADMISION_EXPULSION: "Ventosa de admisión y expulsión",
    COMBINADA: "Ventosa combinada (triple efecto)",
}
SIMBOLO_CLASE = {EXPULSORA: "○", ADMISION_EXPULSION: "●", COMBINADA: "◐"}

#: La clase que pide cada sitio, según la tabla de la AWWA M51 (donde admite
#: dos, la primera): descarga de bomba, admisión y expulsión; punto alto,
#: principio y fin de un tramo horizontal y bajada que se acentúa, combinada;
#: subida que se suaviza, admisión y expulsión.
CLASE_POR_MOTIVO = {
    "a la salida de la bomba": ADMISION_EXPULSION,
    "punto alto": COMBINADA,
    "punto alto al final": COMBINADA,
    "la subida se suaviza": ADMISION_EXPULSION,
    "la bajada se acentúa": COMBINADA,
    "inicio de tramo horizontal": COMBINADA,
    "fin de tramo horizontal": COMBINADA,
    "tramo horizontal largo": EXPULSORA,
    "bajada larga": EXPULSORA,
    "subida larga": ADMISION_EXPULSION,
}


def clase_por_motivo(motivo: str) -> str:
    for clave, clase in CLASE_POR_MOTIVO.items():
        if motivo.startswith(clave):
            return clase
    return COMBINADA

#: Un punto del perfil: (distancia desde el inicio del tramo, cota, x, y).
PuntoPerfil = Tuple[float, float, float, float]


@dataclass
class Criterios:
    #: lo que el terreno tiene que subir o bajar para contar, m: por debajo es
    #: el ruido del MDE
    tolerancia_m: float = 0.5
    #: cambio de pendiente que pide ventosa aunque no haya punto alto
    cambio_pendiente: float = 0.01
    #: distancia máxima entre ventosas en un tramo largo, m
    distancia_max_m: float = 500.0
    #: dos ventosas más cerca que esto son la misma: queda la de más peso
    separacion_min_m: float = 50.0


@dataclass
class Accesorio:
    tipo: str               # VENTOSA | PURGA
    motivo: str
    x: float
    y: float
    cota: float
    tramo: str
    distancia_m: float      # desde la fuente, por el recorrido
    dn: str = ""            # diámetro orientativo de la ventosa («DN 80»)
    antigolpe: bool = False  # con dispositivo anti-golpe (anti-shock)
    #: EXPULSORA | ADMISION_EXPULSION | COMBINADA (vacío en una purga)
    clase: str = ""

    @property
    def descripcion(self) -> str:
        if self.tipo != VENTOSA:
            return "Válvula de purga"
        nombre = NOMBRE_CLASE.get(self.clase or COMBINADA, NOMBRE_CLASE[COMBINADA])
        return nombre + (" anti-golpe" if self.antigolpe else "")

    @property
    def simbolo(self) -> str:
        if self.tipo != VENTOSA:
            return "⧗"
        return SIMBOLO_CLASE.get(self.clase or COMBINADA, "◐")

    @property
    def admite_aire(self) -> bool:
        """Deja entrar aire cuando la línea queda en vacío: todas menos la
        expulsora, que solo tiene el orificio pequeño de salida."""
        return self.tipo == VENTOSA and (self.clase or COMBINADA) != EXPULSORA


@dataclass
class ResultadoVentosas:
    accesorios: List[Accesorio] = field(default_factory=list)
    recorridos: int = 0
    longitud_m: float = 0.0
    mensajes: List[str] = field(default_factory=list)

    def cuantas(self, tipo: str) -> int:
        return sum(1 for a in self.accesorios if a.tipo == tipo)


# ---------------------------------------------------------------------------
# recorridos
# ---------------------------------------------------------------------------


def _orientar(red: Red) -> Dict[str, Tuple[str, str]]:
    """{tramo: (aguas arriba, aguas abajo)} recorriendo la red desde las fuentes."""
    from collections import deque

    adj: Dict[str, List[Tuple[str, str]]] = {n: [] for n in red.nodos}
    for t in red.tramos.values():
        if t.nodo_ini in adj and t.nodo_fin in adj:
            adj[t.nodo_ini].append((t.id, t.nodo_fin))
            adj[t.nodo_fin].append((t.id, t.nodo_ini))
    sentido: Dict[str, Tuple[str, str]] = {}
    vistos = set()
    cola = deque()
    for f in red.fuentes():
        cola.append(f.id)
        vistos.add(f.id)
    while cola:
        n = cola.popleft()
        for tid, otro in adj.get(n, []):
            if tid in sentido:
                continue
            sentido[tid] = (n, otro)
            if otro not in vistos:
                vistos.add(otro)
                cola.append(otro)
    return sentido


def recorridos(red: Red) -> List[List[Tuple[str, bool]]]:
    """Cada recorrido de la conducción, de su arranque a una punta.

    Un recorrido es una lista de (tramo, al revés): `al revés` si el tramo está
    dibujado contra el sentido del agua. Arranca donde la conducción empieza
    (en la fuente, a la salida de una bomba o tras un tramo que no es de
    conducción) y acaba donde ya no sigue ningún tramo de conducción.
    """
    sentido = _orientar(red)
    hijos: Dict[str, List[str]] = {}
    llega: Dict[str, str] = {}
    for tid, (arriba, abajo) in sentido.items():
        t = red.tramos[tid]
        if t.tipo not in CONDUCCION:
            continue
        hijos.setdefault(arriba, []).append(tid)
        llega[abajo] = tid
    arranques = [n for n in hijos if n not in llega]
    salida: List[List[Tuple[str, bool]]] = []

    def seguir(nodo: str, camino: List[Tuple[str, bool]]):
        siguientes = hijos.get(nodo, [])
        if not siguientes:
            if camino:
                salida.append(list(camino))
            return
        for tid in siguientes:
            arriba, abajo = sentido[tid]
            al_reves = red.tramos[tid].nodo_ini != arriba
            camino.append((tid, al_reves))
            seguir(abajo, camino)
            camino.pop()

    import sys

    viejo = sys.getrecursionlimit()
    sys.setrecursionlimit(max(viejo, 10000))
    try:
        for n in arranques:
            seguir(n, [])
    finally:
        sys.setrecursionlimit(viejo)
    return salida


def perfil_por_nodos(red: Red, tid: str) -> List[PuntoPerfil]:
    """Sin MDE: el tramo como una recta entre las cotas de sus dos nodos."""
    t = red.tramos[tid]
    a, b = red.nodos[t.nodo_ini], red.nodos[t.nodo_fin]
    return [(0.0, a.cota, a.x, a.y), (t.longitud, b.cota, b.x, b.y)]


# ---------------------------------------------------------------------------
# análisis de un perfil
# ---------------------------------------------------------------------------


def _douglas_peucker(puntos: List[Tuple[float, float, object]], tol: float) -> List[int]:
    """Índices que se quedan, midiendo la desviación en vertical."""
    n = len(puntos)
    if n <= 2:
        return list(range(n))
    quedan = [False] * n
    quedan[0] = quedan[-1] = True
    pila = [(0, n - 1)]
    while pila:
        i, j = pila.pop()
        d0, z0 = puntos[i][0], puntos[i][1]
        d1, z1 = puntos[j][0], puntos[j][1]
        peor, donde = 0.0, -1
        for k in range(i + 1, j):
            d, z = puntos[k][0], puntos[k][1]
            zl = z0 if d1 == d0 else z0 + (z1 - z0) * (d - d0) / (d1 - d0)
            dev = abs(z - zl)
            if dev > peor:
                peor, donde = dev, k
        if donde >= 0 and peor > tol:
            quedan[donde] = True
            pila.append((i, donde))
            pila.append((donde, j))
    return [k for k in range(n) if quedan[k]]


def _pendiente(a, b) -> float:
    dd = b[0] - a[0]
    return 0.0 if dd <= 0 else (b[1] - a[1]) / dd


def analizar_perfil(
    perfil: Sequence[Tuple[float, float, float, float, str]],
    criterios: Criterios,
    tras_bomba: bool = False,
    final_ciego: bool = False,
) -> List[Accesorio]:
    """Ventosas y purgas de un recorrido: [(distancia, cota, x, y, tramo)]."""
    if len(perfil) < 2:
        return []
    puntos = sorted(perfil, key=lambda p: p[0])
    idx = _douglas_peucker([(p[0], p[1], None) for p in puntos], criterios.tolerancia_m)
    v = [puntos[i] for i in idx]
    salida: List[Accesorio] = []

    def poner(p, tipo, motivo):
        salida.append(Accesorio(tipo, motivo, p[2], p[3], p[1], p[4], p[0],
                                clase=clase_por_motivo(motivo) if tipo == VENTOSA else ""))

    plano = 0.0005
    if tras_bomba:
        poner(puntos[0], VENTOSA, "a la salida de la bomba")
    for k in range(1, len(v) - 1):
        g1, g2 = _pendiente(v[k - 1], v[k]), _pendiente(v[k], v[k + 1])
        sube, baja = g1 > plano, g1 < -plano
        if sube and g2 < -plano:
            poner(v[k], VENTOSA, "punto alto")
        elif baja and g2 > plano:
            poner(v[k], PURGA, "punto bajo")
        elif sube and abs(g2) <= plano and g1 - g2 >= criterios.cambio_pendiente:
            poner(v[k], VENTOSA, "inicio de tramo horizontal")
        elif sube and g2 >= -plano and g1 - g2 >= criterios.cambio_pendiente:
            poner(v[k], VENTOSA, "la subida se suaviza")
        elif abs(g1) <= plano and abs(g2) > plano \
                and abs(g1 - g2) >= criterios.cambio_pendiente:
            poner(v[k], VENTOSA, "fin de tramo horizontal")
        elif baja and g2 < -plano and g1 - g2 >= criterios.cambio_pendiente:
            poner(v[k], VENTOSA, "la bajada se acentúa")
    # la punta: si se llega subiendo es un punto alto, y si la línea termina
    # en ciego (sin nada que siga) además se vacía y se lava por ahí
    if len(v) >= 2 and _pendiente(v[-2], v[-1]) > plano:
        poner(puntos[-1], VENTOSA, "punto alto al final")
    if final_ciego:
        poner(puntos[-1], PURGA, "final de la línea")
    salida = _sin_vecinas(salida, criterios.separacion_min_m)

    # tramos largos sin ventosa
    dmax = criterios.distancia_max_m
    if dmax > 0:
        marcas = sorted([puntos[0][0]] + [a.distancia_m for a in salida if a.tipo == VENTOSA]
                        + [puntos[-1][0]])
        for a, b in zip(marcas, marcas[1:]):
            n = int((b - a) // dmax)
            if (b - a) - n * dmax < 1e-6:
                n -= 1
            for i in range(1, n + 1):
                d = a + (b - a) * i / (n + 1)
                p = _interpolar(puntos, d)
                # qué hace la línea ahí: sube, baja o va horizontal
                g = _pendiente(_interpolar(puntos, max(a, d - 25.0)),
                               _interpolar(puntos, min(b, d + 25.0)))
                donde = ("subida larga" if g > plano else "bajada larga" if g < -plano
                         else "tramo horizontal largo")
                poner(p, VENTOSA, tr("{donde} (más de {dmax:.0f} m sin ventosa)").format(donde=donde, dmax=dmax))
    return salida


#: (diámetro interior máximo de la tubería en mm, DN de la ventosa). Regla de
#: práctica de los catálogos de ventosas de riego: el orificio grande tiene que
#: dejar entrar aire al ritmo con que se vacía la tubería. Es orientativo: el
#: definitivo sale de la curva de admisión del fabricante.
DN_VENTOSA = ((100.0, "DN 25"), (200.0, "DN 50"), (350.0, "DN 80"), (500.0, "DN 100"),
              (800.0, "DN 150"), (float("inf"), "DN 200"))


def dn_ventosa(di_mm: Optional[float], un_paso_mas: bool = False) -> str:
    """El DN orientativo de la ventosa para una tubería de `di_mm` de diámetro interior.

    A la salida de la bomba, `un_paso_mas`: ahí entra el aire de toda la
    conducción cuando la bomba se para.
    """
    if not di_mm or di_mm <= 0:
        return ""
    i = next(k for k, (tope, _dn) in enumerate(DN_VENTOSA) if di_mm <= tope)
    if un_paso_mas:
        i = min(i + 1, len(DN_VENTOSA) - 1)
    return DN_VENTOSA[i][1]


def salidas_de_bomba(red: Red) -> set:
    """Los nodos que están «a la salida de la bomba»: su nodo final y lo que
    sigue por válvulas (la retención, el cabezal que el plugin pone como una
    válvula) hasta la primera tubería. Antes solo contaba el nodo final, y con
    el cabezal en medio la conducción no arrancaba ahí y no salía la ventosa."""
    from .red import TipoTramo as _T

    sentido = _orientar(red)
    sale: Dict[str, List[str]] = {}
    for tid, (arriba, abajo) in sentido.items():
        if red.tramos[tid].tipo == _T.VALVULA:
            sale.setdefault(arriba, []).append(abajo)
    salida = set()
    pila = [t.nodo_fin for t in red.tramos.values() if t.es_bomba]
    while pila:
        n = pila.pop()
        if n in salida:
            continue
        salida.add(n)
        pila.extend(sale.get(n, []))
    return salida


#: qué ventosa manda cuando dos caen juntas
_PESO = {"punto alto": 0, "a la salida de la bomba": 1, "punto alto al final": 2}


def _sin_vecinas(accesorios: List[Accesorio], separacion: float) -> List[Accesorio]:
    """Quita las ventosas que caen a menos de `separacion` de otra más importante.

    Al simplificar el perfil, un punto alto redondeado deja a veces dos
    vértices seguidos: el máximo y, unos metros antes, «la subida se suaviza».
    Son la misma ventosa.
    """
    ventosas = sorted((a for a in accesorios if a.tipo == VENTOSA),
                      key=lambda a: (_PESO.get(a.motivo, 5), a.distancia_m))
    quedan: List[Accesorio] = []
    for a in ventosas:
        if all(abs(a.distancia_m - b.distancia_m) >= separacion for b in quedan):
            quedan.append(a)
    purgas = [a for a in accesorios if a.tipo == PURGA]
    return sorted(quedan + purgas, key=lambda a: a.distancia_m)


def _interpolar(puntos, d):
    for a, b in zip(puntos, puntos[1:]):
        if a[0] <= d <= b[0]:
            t = 0.0 if b[0] == a[0] else (d - a[0]) / (b[0] - a[0])
            return (d, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t,
                    a[3] + (b[3] - a[3]) * t, a[4] if t < 0.5 else b[4])
    return puntos[-1]


# ---------------------------------------------------------------------------
# la red entera
# ---------------------------------------------------------------------------


def ubicar(
    red: Red,
    perfiles: Optional[Dict[str, List[PuntoPerfil]]] = None,
    criterios: Optional[Criterios] = None,
    antigolpe: bool = False,
) -> ResultadoVentosas:
    """Ventosas y purgas de toda la conducción.

    `perfiles` da, por tramo, el perfil en el sentido en que está dibujado
    (del nodo inicial al final); el que falte se toma de las cotas de los
    nodos. Lo que comparten varios recorridos se cuenta una vez.
    """
    criterios = criterios or Criterios()
    perfiles = perfiles or {}
    res = ResultadoVentosas()
    caminos = recorridos(red)
    res.recorridos = len(caminos)
    if not caminos:
        res.mensajes.append(
            tr("No hay tubería de conducción (matriz, secundaria o impulsión) que "
            "recorrer desde la fuente: no se ubicó ninguna ventosa.")
        )
        return res

    salidas_bomba = salidas_de_bomba(red)
    grado: Dict[str, int] = {}
    for t in red.tramos.values():
        grado[t.nodo_ini] = grado.get(t.nodo_ini, 0) + 1
        grado[t.nodo_fin] = grado.get(t.nodo_fin, 0) + 1
    vistos: Dict[Tuple, Accesorio] = {}
    medidos = set()
    for camino in caminos:
        perfil: List[Tuple[float, float, float, float, str]] = []
        base = 0.0
        for tid, al_reves in camino:
            t = red.tramos[tid]
            puntos = perfiles.get(tid) or perfil_por_nodos(red, tid)
            largo = max(p[0] for p in puntos) if puntos else t.longitud
            if al_reves:
                puntos = [(largo - d, z, x, y) for d, z, x, y in reversed(puntos)]
            for d, z, x, y in puntos:
                perfil.append((base + d, z, x, y, tid))
            base += largo
            if tid not in medidos:
                medidos.add(tid)
                res.longitud_m += t.longitud
        primero = camino[0]
        t0 = red.tramos[primero[0]]
        arranque = t0.nodo_fin if primero[1] else t0.nodo_ini
        ultimo = camino[-1]
        tn = red.tramos[ultimo[0]]
        punta = tn.nodo_ini if ultimo[1] else tn.nodo_fin
        for a in analizar_perfil(perfil, criterios, tras_bomba=arranque in salidas_bomba,
                                 final_ciego=grado.get(punta, 0) <= 1):
            clave = (a.tipo, round(a.x, 0), round(a.y, 0))
            if clave not in vistos:
                vistos[clave] = a
    res.accesorios = sorted(vistos.values(), key=lambda a: (a.tramo, a.distancia_m))
    for a in res.accesorios:
        if a.tipo != VENTOSA:
            continue
        t = red.tramos.get(a.tramo)
        tub = getattr(t, "tuberia", None)
        en_bomba = a.motivo == "a la salida de la bomba"
        a.dn = dn_ventosa(tub.di_mm if tub is not None else None, un_paso_mas=en_bomba)
        # la de la bomba lleva anti-golpe siempre: ahí empieza la onda
        a.antigolpe = antigolpe or en_bomba
    v, p = res.cuantas(VENTOSA), res.cuantas(PURGA)
    res.mensajes.append(
        tr("Conducción de {res_longitud_m:,.0f} m en {res_recorridos} recorrido(s): {v} ventosa(s) y {p} purga(s).").format(res_longitud_m=res.longitud_m, res_recorridos=res.recorridos, v=v, p=p).replace(",", " ")
    )
    return res


def tabla_html(res: ResultadoVentosas) -> str:
    filas = "".join(
        f"<tr><td align='center'>{a.simbolo}</td><td>{a.descripcion}</td>"
        f"<td>{a.dn or '·'}</td><td>{a.motivo}</td>"
        f"<td>{a.tramo}</td>"
        f"<td align='right'>{a.distancia_m:.0f}</td><td align='right'>{a.cota:.2f}</td></tr>"
        for a in res.accesorios
    )
    return (
        tr("<h3>Ventosas y purgas</h3>")
        + "".join(f"<p>{m}</p>" for m in res.mensajes)
        + tr("<table border='1' cellspacing='0' cellpadding='3'>"
        "<tr><th></th><th>Accesorio</th><th>DN</th><th>Por qué</th><th>Tramo</th><th>Distancia (m)</th>"
        "<th>Cota (m)</th></tr>") + filas + tr("</table>"
        "<p><small>Simbología de la AWWA M51: ○ expulsora de aire (solo saca el aire que se "
        "junta con la línea en presión), ● de admisión y expulsión (orificio grande: "
        "llenado, vaciado y vacío), ◐ combinada (las dos). La clase es la que pide cada "
        "sitio: descarga de bomba y subida que se suaviza, admisión y expulsión; punto "
        "alto, principio y fin de un tramo horizontal y bajada que se acentúa, combinada; "
        "tramos largos horizontales o de bajada, expulsora. Donde va una de admisión y "
        "expulsión o una expulsora vale también una combinada.</small></p>"
        "<p><small>DN orientativo según el diámetro de la tubería (un paso más a la "
        "salida de la bomba); el definitivo, con la curva de admisión de aire del "
        "fabricante. Anti-golpe: el aire entra libre y sale por un orificio pequeño, "
        "para que la columna de agua no choque al volver.</small></p>")
    )
