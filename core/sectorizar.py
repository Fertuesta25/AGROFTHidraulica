"""Partir un fundo en subunidades de riego con una rejilla regular.

Un fundo no se riega entero: se parte en subunidades que se riegan por turnos, y de
ese reparto salen el caudal de diseño y el horario. Hacerlo a mano con la
digitalización de QGIS es media tarde de trabajo y sale torcido; hacerlo con una
rejilla lleva un minuto y sale alineado con las líneas de siembra.

**La dirección la pone el usuario**, dibujando una línea sobre el mapa: la de las
palmas, la del camino, la del dren. Todo el cálculo se hace en un sistema girado
en el que esa línea es el eje `u`, así que la rejilla sale paralela a lo que hay
en el campo y no al norte, que es lo que casi nunca sirve.

Qué hay aquí y qué no
---------------------
Aquí está lo que se puede probar sin QGIS: el giro, el marco, dónde caen los
cortes, cuántos hacen falta según el criterio, y **qué retales hay que fundir con
qué vecino**. Lo que no está es el recorte contra el lindero: eso lo hace GEOS a
través de `QgsGeometry.intersection`, que sabe de polígonos cóncavos, huecos y
partes múltiples mucho mejor que cualquier cosa que se escriba aquí. El reparto
de trabajo es el mismo que con EPANET: la decisión en Python, la geometría fina
en la biblioteca que está para eso.

La rejilla es **regular**: los cortes van igualmente espaciados y las subunidades
interiores salen todas idénticas. Las del borde son los retales que deja el
lindero, y por eso existe la fusión: un retal de 0.2 ha no merece un hidrante, y
se une a la subunidad contigua.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import geometria as geo

Punto = Tuple[float, float]
Celda = Tuple[int, int]          # (columna en u, fila en v)

#: Los tres criterios que pueden fijar el tamaño de la subunidad.
POR_NUMERO = "numero"
POR_SUPERFICIE = "superficie"
POR_SEPARACION = "separacion"
CRITERIOS = (POR_NUMERO, POR_SUPERFICIE, POR_SEPARACION)

#: Hacia dónde se corta, siempre respecto a la línea que dibujó el usuario.
FRANJAS_PARALELAS = "paralelas"        # cortes paralelos a la línea: franjas apiladas
FRANJAS_PERPENDICULARES = "perpendiculares"
REJILLA = "rejilla"
MODOS = (FRANJAS_PARALELAS, FRANJAS_PERPENDICULARES, REJILLA)

#: Por debajo de esta fracción de la subunidad típica, un retal se funde con la
#: vecina. Un cuarto es lo que separa «una subunidad pequeña» de «un recorte».
FRACCION_RETAL = 0.25

#: Tope al fundir (0.90.2): la subunidad que recibe un retal no puede pasar de la
#: entera más este tanto. Antes no había tope y, con la fusión al 50 %, una
#: subunidad salía un 40 % mayor que las demás: justo el error que no se puede
#: tener cuando el tamaño lo manda el caudal de la válvula.
TOPE_FUSION = 0.15

#: Relación máxima entre los dos lados de una subunidad. Con 2.5, una subunidad de
#: 1.5 ha puede ir de 78x195 m a 195x78, que es holgura de sobra para adaptarse
#: a un fundo alargado; más allá deja de ser una subunidad y pasa a ser una tira.
RELACION_MAX = 2.5

#: Tope de celdas. Una separación mal tecleada —2 m en vez de 200— pediría un
#: millón de recortes contra el lindero y dejaría QGIS colgado sin explicación.
MAX_CELDAS = 5000


@dataclass
class Opciones:
    criterio: str = POR_NUMERO
    modo: str = REJILLA
    numero: int = 8
    superficie_ha: float = 2.0
    separacion_u: float = 150.0
    separacion_v: float = 150.0
    #: Ancho de las calles, en metros. Se nombran por la dirección de la CALLE,
    #: no por la del corte: la calle paralela a la línea de referencia corre en
    #: el sentido de las palmas, y la perpendicular las cruza. Cero = sin calle.
    calle_paralela: float = 0.0
    calle_perpendicular: float = 0.0
    fraccion_retal: float = FRACCION_RETAL
    prefijo: str = ""
    #: cuánto puede crecer, sobre la entera, la subunidad que recibe un retal
    tope_fusion: float = TOPE_FUSION
    #: 0.90.2: mover los cortes para que todas las subunidades midan lo mismo
    #: (con número o superficie; con separación fija los cortes son fijos)
    iguales: bool = False
    #: 0.92: lo más que puede medir la subunidad A LO LARGO de la línea, m (los
    #: laterales corren por ahí). 0 = sin límite. Sale del largo máximo del
    #: lateral: el doble si el portalateral va al centro.
    largo_max_u: float = 0.0
    #: 0.92: «filas» (por filas y a lo largo de la línea) o «fuente» (S1 la más
    #: cercana a la fuente, y en zigzag)
    numeracion: str = "filas"
    #: 0.92: caudal máximo de una válvula, L/s, para proponer cuántas subunidades
    #: por turno (0 = no se propone)
    caudal_valvula_ls: float = 10.0
    #: 0.92.1: turnos a escribir en las subunidades al partir (0 = no se escriben)
    turnos: int = 0
    #: «consecutivos» (las k primeras al turno 1…) o «alternados» (1, 2, 3, 1, 2…)
    modo_turnos: str = "consecutivos"

    def problemas(self) -> List[str]:
        salida: List[str] = []
        if self.criterio not in CRITERIOS:
            salida.append(f"criterio desconocido: {self.criterio}")
        if self.modo not in MODOS:
            salida.append(f"modo desconocido: {self.modo}")
        if self.criterio == POR_NUMERO and self.numero < 1:
            salida.append("el número de subunidades tiene que ser al menos 1")
        if self.criterio == POR_SUPERFICIE and self.superficie_ha <= 0:
            salida.append("la superficie por subunidad tiene que ser positiva")
        if self.criterio == POR_SEPARACION:
            if self.modo != FRANJAS_PERPENDICULARES and self.separacion_v <= 0:
                salida.append("la separación entre cortes tiene que ser positiva")
            if self.modo != FRANJAS_PARALELAS and self.separacion_u <= 0:
                salida.append("la separación entre cortes tiene que ser positiva")
        if not 0.0 <= self.fraccion_retal < 1.0:
            salida.append("la fracción de retal va entre 0 y 1")
        if self.tope_fusion < 0:
            salida.append("el tope al fundir no puede ser negativo")
        if self.largo_max_u < 0:
            salida.append("el largo máximo no puede ser negativo")
        if self.calle_paralela < 0 or self.calle_perpendicular < 0:
            salida.append("el ancho de calle no puede ser negativo")
        return salida

    @property
    def hay_calles(self) -> bool:
        return self.calle_paralela > 0 or self.calle_perpendicular > 0


@dataclass
class Marco:
    """El rectángulo que envuelve al fundo, medido en el sistema de la línea."""

    u_min: float
    u_max: float
    v_min: float
    v_max: float

    @property
    def largo(self) -> float:
        return self.u_max - self.u_min

    @property
    def ancho(self) -> float:
        return self.v_max - self.v_min


@dataclass
class Rejilla:
    """Las celdas antes de recortarlas contra el lindero."""

    celdas: Dict[Celda, List[Punto]] = field(default_factory=dict)
    cortes_u: List[float] = field(default_factory=list)
    cortes_v: List[float] = field(default_factory=list)
    paso_u: float = 0.0
    paso_v: float = 0.0
    #: Las calles, como rectángulos ya en coordenadas del mapa, con su ancho y
    #: su dirección. Van aparte de las celdas porque no son subunidades: se restan
    #: del fundo y, si se pide, se guardan en su propia capa para el metrado.
    calles: List["Calle"] = field(default_factory=list)
    avisos: List[str] = field(default_factory=list)

    @property
    def columnas(self) -> int:
        return max(0, len(self.cortes_u) - 1)

    @property
    def filas(self) -> int:
        return max(0, len(self.cortes_v) - 1)


@dataclass
class Calle:
    """Un corredor de calle: el rectángulo, su ancho y hacia dónde corre."""

    anillo: List[Punto]
    ancho: float
    paralela: bool                 # True: corre en la dirección de la línea
    indice: int = 0

    @property
    def direccion(self) -> str:
        return "paralela" if self.paralela else "perpendicular"


# ---------------------------------------------------------------------------
# el sistema de la línea
# ---------------------------------------------------------------------------


def angulo_de(a: Punto, b: Punto) -> float:
    """Ángulo de la línea dibujada, en radianes, medido desde el eje X."""
    return math.atan2(b[1] - a[1], b[0] - a[0])


#: Salto del ajuste angular, en grados. Quince cubre los ángulos redondos
#: —0, 15, 30, 45, 90— sin obligar a apuntar al grado.
PASO_ANGULO = geo.PASO_AZIMUT

# Las cuentas de azimut viven en `core.geometria` desde que el dibujo con
# longitud fija empezó a necesitar las mismas. Aquí se conservan los nombres con
# los que se usan en la sectorización, que es donde nacieron.
azimut_de = geo.azimut_norte
angulo_desde_azimut = geo.angulo_desde_azimut
ajustar_azimut = geo.ajustar_azimut
punto_con_azimut = geo.punto_con_azimut


def linea_con_azimut(coords: Sequence[Punto], azimut: float) -> List[Punto]:
    """Rehace el trazo con la dirección dada, conservando de dónde arranca.

    La línea se dibuja a pulso y luego se puede corregir el azimut a mano en la
    ventana: si sabe que la calle de palmas va a 37°, escribirlo vale más que
    cualquier pulso. Lo que no puede moverse es el punto de arranque, porque
    cuando se corta por separación fija ese punto es el ancla de los cortes.
    """
    if len(coords) < 2:
        return list(coords)
    origen, final = tuple(coords[0]), tuple(coords[-1])
    largo = geo.distancia(origen, final) or 1.0
    return [origen, punto_con_azimut(origen, azimut, largo)]


def a_local(p: Punto, origen: Punto, angulo: float) -> Punto:
    """Del mapa al sistema de la línea: `u` a lo largo, `v` a lo ancho."""
    dx, dy = p[0] - origen[0], p[1] - origen[1]
    c, s = math.cos(-angulo), math.sin(-angulo)
    return (dx * c - dy * s, dx * s + dy * c)


def a_mapa(p: Punto, origen: Punto, angulo: float) -> Punto:
    """La vuelta. `a_mapa(a_local(p)) == p` salvo redondeo."""
    c, s = math.cos(angulo), math.sin(angulo)
    return (p[0] * c - p[1] * s + origen[0], p[0] * s + p[1] * c + origen[1])


def marco_de(anillo: Sequence[Punto], origen: Punto, angulo: float) -> Marco:
    locales = [a_local(p, origen, angulo) for p in anillo]
    us = [p[0] for p in locales]
    vs = [p[1] for p in locales]
    return Marco(min(us), max(us), min(vs), max(vs))


# ---------------------------------------------------------------------------
# dónde caen los cortes
# ---------------------------------------------------------------------------


def cortes_repartidos(minimo: float, maximo: float, cuantos: int) -> List[float]:
    """`cuantos` tramos iguales que cubren el marco exactamente.

    Es el reparto de «quiero 8 subunidades»: el marco se divide en 8, ni más ni
    menos, y la línea dibujada solo pone la dirección.
    """
    cuantos = max(1, int(cuantos))
    paso = (maximo - minimo) / cuantos
    return [minimo + i * paso for i in range(cuantos + 1)]


def cortes_por_paso(minimo: float, maximo: float, paso: float, anclaje: float = 0.0) -> List[float]:
    """Cortes cada `paso`, pasando por `anclaje`.

    Aquí la línea dibujada sí es un corte: es el reparto de «cortes cada 120 m»,
    donde lo que manda es la separación y el usuario ha puesto la línea justo
    donde quiere que caiga uno.
    """
    if paso <= 0:
        return [minimo, maximo]
    primero = math.floor((minimo - anclaje) / paso) * paso + anclaje
    salida = [primero]
    while salida[-1] < maximo - 1e-9:
        salida.append(salida[-1] + paso)
    return salida


def reparto_de_rejilla(
    area_neta: float,
    largo: float,
    ancho: float,
    resta_u: float = 0.0,
    resta_v: float = 0.0,
    max_u: float = 0.0,
) -> Tuple[int, int]:
    """Columnas y filas para que el sector **neto** mida `area_neta`.

    `max_u` (0.92) es lo más que puede medir el sector a lo largo de la línea,
    que es por donde corren los laterales: los repartos que lo pasan no se
    admiten mientras haya alguno que no.

    `resta_u` y `resta_v` son los anchos de calle que se comen la celda: el
    sector sembrado es la celda menos la calle, y es él quien tiene que medir lo
    pedido. La búsqueda es directa sobre esa superficie, no sobre un número de
    celdas: con la rejilla en números enteros, iterar «cuántas celdas» hasta
    acertar el área NO CONVERGE —se queda oscilando entre 8x5, 7x6 y 13x3 y
    devuelve la que toque al agotar las vueltas—, mientras que preguntar
    directamente por el área acierta a la primera.

    **La forma manda sobre el tamaño.** Solo se admiten repartos cuyo sector
    neto quede dentro de `RELACION_MAX`, y entre esos se elige el que más se
    acerque a la superficie pedida. Y la forma se juzga sobre el sector neto:
    con calles de 8 m, una celda de 88x200 parece pasable en bruto —2.3— y deja
    un sembrado de 80x192, que es 2.4. La calle no se riega.

    Cuando el reparto exacto da sectores razonables, se respeta: ocho sectores
    en un lote de 400x200 siguen siendo 4x2 de 100x100.
    """
    area_neta = max(1e-9, float(area_neta))
    if largo <= 0 or ancho <= 0:
        return 1, 1

    admisibles: List[Tuple[Tuple[float, float, int], Tuple[int, int]]] = []
    todos: List[Tuple[Tuple[float, float, int], Tuple[int, int]]] = []
    lado = math.sqrt(area_neta)
    tope_u = int(math.ceil(largo / max(1e-9, lado / 3.0))) + 2
    for nu in range(1, min(tope_u, MAX_CELDAS) + 1):
        neto_u = largo / nu - resta_u
        if neto_u <= 0:
            break                      # más columnas solo dan calles
        # las filas que dejarían el sector con la superficie pedida
        paso_ideal = area_neta / neto_u + resta_v
        crudo = ancho / max(1e-9, paso_ideal)
        for nv in {max(1, math.floor(crudo)), max(1, math.ceil(crudo)), max(1, round(crudo))}:
            neto_v = ancho / nv - resta_v
            if neto_v <= 0:
                continue
            area = neto_u * neto_v
            entrada = (
                (
                    round(abs(area - area_neta) / area_neta, 9),
                    round(abs(math.log(neto_u / neto_v)), 9),
                    -nu,
                ),
                (nu, int(nv)),
            )
            todos.append(entrada)
            if max(neto_u, neto_v) / min(neto_u, neto_v) <= RELACION_MAX:
                admisibles.append(entrada)

    if max_u > 0:
        cortos = [e for e in admisibles if largo / e[1][0] - resta_u <= max_u + 1e-9]
        if cortos:
            return min(cortos, key=lambda e: e[0])[1]
        # ninguno de forma razonable respeta el lateral: manda el lateral
        nu = max(1, int(math.ceil((largo) / max(1e-9, max_u + resta_u))))
        neto_u = largo / nu - resta_u
        nv = max(1, int(round(ancho / max(1e-9, area_neta / max(1e-9, neto_u) + resta_v))))
        return nu, nv
    if admisibles:
        return min(admisibles, key=lambda e: e[0])[1]
    if todos:
        # Ningún reparto cabe en la relación máxima: el marco es más alargado
        # que ella. Se elige el menos deforme, que es lo mejor que hay.
        return min(todos, key=lambda e: (e[0][1], e[0][0], e[0][2]))[1]
    return 1, 1


def area_de_celda(opciones: Opciones, area_lote: float) -> float:
    """Superficie que tiene que tener una subunidad ENTERA, en m².

    Es la pieza que faltaba y por la que «superficie por sector» no respetaba la
    superficie. Antes se calculaba cuántos sectores salían —45.44 ha entre 1.5
    son 30— y se partía el MARCO en 30 celdas. Pero el marco es el rectángulo
    que envuelve al lote, y un lote irregular no lo llena: con el lote ocupando
    el 80 % del marco, cada celda salía a 1.9 ha y solo el promedio daba 1.5.
    Sobre el plano se leían sectores de 1.9 donde se habían pedido de 1.5, que
    para dimensionar un hidrante es justo el error peligroso: por exceso.

    Ahora se fija la superficie de la celda y de ahí salen los cortes. Del lote
    se saca cuánto mide un sector; del marco, cuántas celdas caben.
    """
    if opciones.criterio == POR_SUPERFICIE:
        return max(1e-9, opciones.superficie_ha * 10_000.0)
    return max(1e-9, area_lote / max(1, int(opciones.numero)))


def construir(
    anillo: Sequence[Punto],
    origen: Punto,
    angulo: float,
    opciones: Opciones,
    area_lote: Optional[float] = None,
) -> Rejilla:
    """La rejilla de celdas, ya en coordenadas del mapa y sin recortar."""
    rejilla = Rejilla()
    if len(anillo) < 3:
        rejilla.avisos.append("El fundo no tiene ni tres vértices.")
        return rejilla
    marco = marco_de(anillo, origen, angulo)
    if marco.largo <= 0 or marco.ancho <= 0:
        rejilla.avisos.append("El fundo no tiene superficie que repartir.")
        return rejilla
    if area_lote is None:
        area_lote = geo.area_poligono(list(anillo))

    if opciones.criterio == POR_SEPARACION:
        cortes_u = (
            cortes_por_paso(marco.u_min, marco.u_max, opciones.separacion_u)
            if opciones.modo != FRANJAS_PARALELAS
            else [marco.u_min, marco.u_max]
        )
        cortes_v = (
            cortes_por_paso(marco.v_min, marco.v_max, opciones.separacion_v)
            if opciones.modo != FRANJAS_PERPENDICULARES
            else [marco.v_min, marco.v_max]
        )
    else:
        # Cuántas celdas del tamaño pedido caben en el MARCO. No es el número de
        # sectores: las celdas que caigan fuera del lindero no llegan a serlo, y
        # por eso hay más celdas que sectores en cuanto el lote es irregular.
        area_celda = area_de_celda(opciones, area_lote)
        nu, nv = _cuantos_cortes(marco, opciones, area_celda)
        cortes_u = cortes_repartidos(marco.u_min, marco.u_max, nu)
        cortes_v = cortes_repartidos(marco.v_min, marco.v_max, nv)

    total = max(0, (len(cortes_u) - 1)) * max(0, (len(cortes_v) - 1))
    if total > MAX_CELDAS:
        rejilla.avisos.append(
            f"Saldrían {total:,} celdas, más de las {MAX_CELDAS:,} que se admiten. "
            "Suba la separación o baje el número de subunidades."
        )
        return rejilla

    rejilla.cortes_u, rejilla.cortes_v = cortes_u, cortes_v
    rejilla.paso_u = (cortes_u[1] - cortes_u[0]) if len(cortes_u) > 1 else marco.largo
    rejilla.paso_v = (cortes_v[1] - cortes_v[0]) if len(cortes_v) > 1 else marco.ancho

    # Las calles se comen media anchura a cada lado del corte que ocupan, y solo
    # en los cortes INTERIORES: el borde del marco no es una calle, es el
    # lindero, y descontar allí media calle dejaría los sectores del borde
    # separados del alambre por una calle que no existe.
    media_u = opciones.calle_perpendicular / 2.0
    media_v = opciones.calle_paralela / 2.0
    ultima_u, ultima_v = len(cortes_u) - 2, len(cortes_v) - 2
    for i in range(len(cortes_u) - 1):
        for j in range(len(cortes_v) - 1):
            u0 = cortes_u[i] + (media_u if i > 0 else 0.0)
            u1 = cortes_u[i + 1] - (media_u if i < ultima_u else 0.0)
            v0 = cortes_v[j] + (media_v if j > 0 else 0.0)
            v1 = cortes_v[j + 1] - (media_v if j < ultima_v else 0.0)
            if u1 - u0 <= 0 or v1 - v0 <= 0:
                continue           # la calle se comió la celda entera
            esquinas = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            rejilla.celdas[(i, j)] = [a_mapa(p, origen, angulo) for p in esquinas]

    rejilla.calles = _corredores(marco, cortes_u, cortes_v, opciones, origen, angulo)
    if opciones.hay_calles and not rejilla.celdas:
        rejilla.avisos.append(
            "Las calles se comieron todas las subunidades: son más anchas que la "
            "propia subunidad. Baje el ancho de calle o suba el tamaño de la subunidad."
        )
    return rejilla


# ---------------------------------------------------------------------------
# superficies iguales (0.90.2)
# ---------------------------------------------------------------------------

#: Vueltas del ajuste: la primera reparte el total bruto; las siguientes,
#: el neto que dejaron las calles de la vuelta anterior. Con tres sobra.
VUELTAS_IGUALES = 4


def _biseccion(f, objetivo: float, lo: float, hi: float, vueltas: int = 48) -> float:
    """El x de [lo, hi] con f(x) = objetivo, para una f creciente."""
    for _ in range(vueltas):
        medio = 0.5 * (lo + hi)
        if f(medio) < objetivo:
            lo = medio
        else:
            hi = medio
        if hi - lo < 1e-6:
            break
    return 0.5 * (lo + hi)


def cortes_iguales(
    a: float, b: float, pesos: Sequence[float], area_entre, media: float = 0.0,
) -> List[float]:
    """Cortes de [a, b] para que cada tramo tenga una superficie proporcional a
    su peso. `area_entre(x0, x1)` es la superficie del fundo entre dos cortes, y
    `media` la media calle que se come cada corte interior.

    Es lo que hace iguales las subunidades de un fundo irregular: en vez de
    cortar cada tantos metros, se corta donde se junta la superficie pedida, y
    una franja sale más ancha donde el fundo es más estrecho.
    """
    pesos = [max(0.0, float(p)) for p in pesos]
    m = len(pesos)
    if m <= 1 or b <= a or sum(pesos) <= 0:
        return [a, b]

    def neto(x0, x1, k):
        izq = media if k > 0 else 0.0
        der = media if k < m - 1 else 0.0
        return area_entre(x0 + izq, x1 - der) if x1 - der > x0 + izq else 0.0

    cortes = [a + (b - a) * i / m for i in range(m + 1)]
    total = max(1e-12, area_entre(a, b))
    for _ in range(VUELTAS_IGUALES):
        nuevos = [a]
        for k in range(m - 1):
            objetivo = total * pesos[k] / sum(pesos)
            x0 = nuevos[-1]
            x = _biseccion(lambda x, x0=x0, k=k: neto(x0, x, k), objetivo, x0, b)
            nuevos.append(min(max(x, x0), b))
        nuevos.append(b)
        cortes = nuevos
        total = max(1e-12, sum(neto(cortes[k], cortes[k + 1], k) for k in range(m)))
    return cortes


def filas_por_columna(n: int, columnas: int, alturas: Sequence[float]) -> List[int]:
    """Reparte n subunidades entre las columnas: las que sobran de la división
    van a las columnas más altas del fundo (donde más cabe)."""
    columnas = max(1, min(int(columnas), int(n)))
    base, sobran = divmod(int(n), columnas)
    filas = [base] * columnas
    orden = sorted(range(columnas), key=lambda k: (-(alturas[k] if k < len(alturas) else 0), k))
    for k in orden[:sobran]:
        filas[k] += 1
    return filas


def cuantas_iguales(opciones: Opciones, area_lote: float) -> int:
    """Cuántas subunidades salen con superficies iguales: las pedidas, o el fundo
    entre la superficie pedida."""
    if opciones.criterio == POR_SUPERFICIE:
        return max(1, int(round(area_lote / max(1e-9, opciones.superficie_ha * 10_000.0))))
    return max(1, int(opciones.numero))


def construir_iguales(
    anillo: Sequence[Punto],
    origen: Punto,
    angulo: float,
    opciones: Opciones,
    area_local,
    area_lote: float,
) -> Rejilla:
    """La rejilla con todas las subunidades de la misma superficie.

    `area_local(u0, u1, v0, v1)` da la superficie del fundo dentro de ese
    rectángulo del sistema de la línea (la mide quien tiene la geometría:
    GEOS en el plugin, una fórmula en las pruebas). Primero se cortan las
    columnas para que cada una junte lo de sus subunidades y luego cada columna
    en sus filas; las filas no tienen por qué alinearse de una columna a otra.
    """
    rejilla = Rejilla()
    if len(anillo) < 3:
        rejilla.avisos.append("El fundo no tiene ni tres vértices.")
        return rejilla
    marco = marco_de(anillo, origen, angulo)
    if marco.largo <= 0 or marco.ancho <= 0 or area_lote <= 0:
        rejilla.avisos.append("El fundo no tiene superficie que repartir.")
        return rejilla
    n = cuantas_iguales(opciones, area_lote)
    if n > MAX_CELDAS:
        rejilla.avisos.append(
            f"Saldrían {n:,} subunidades, más de las {MAX_CELDAS:,} que se admiten.")
        return rejilla
    if opciones.modo == FRANJAS_PARALELAS:
        columnas = 1
    elif opciones.modo == FRANJAS_PERPENDICULARES:
        columnas = n
    else:
        alto_medio = area_lote / marco.largo
        columnas = int(round(math.sqrt(n * marco.largo / max(1e-9, alto_medio))))
        columnas = max(1, min(n, columnas))
    media_u = opciones.calle_perpendicular / 2.0
    media_v = opciones.calle_paralela / 2.0
    if opciones.largo_max_u > 0 and opciones.modo != FRANJAS_PARALELAS:
        minimo = int(math.ceil(marco.largo / (opciones.largo_max_u + opciones.calle_perpendicular)))
        if minimo > n:
            rejilla.avisos.append(
                f"Con {n} subunidades los laterales no caben en {opciones.largo_max_u:.0f} m: "
                f"hacen falta al menos {minimo} a lo largo de la línea. Pida más subunidades.")
        columnas = max(columnas, min(n, minimo))

    # alturas de columnas de igual ancho, para saber dónde caben más filas
    ancho = marco.largo / columnas
    alturas = [area_local(marco.u_min + k * ancho, marco.u_min + (k + 1) * ancho,
                          marco.v_min, marco.v_max) for k in range(columnas)]
    filas = filas_por_columna(n, columnas, alturas)
    cortes_u = cortes_iguales(
        marco.u_min, marco.u_max, filas,
        lambda x0, x1: area_local(x0, x1, marco.v_min, marco.v_max), media_u)
    # las columnas iguales en superficie salen más anchas donde el fundo es
    # estrecho: si alguna pasa del largo del lateral, una columna más
    while (opciones.largo_max_u > 0 and opciones.modo != FRANJAS_PARALELAS
           and columnas < n
           and max(b - a for a, b in zip(cortes_u, cortes_u[1:])) - 2 * media_u
           > opciones.largo_max_u + 1e-6):
        columnas += 1
        ancho = marco.largo / columnas
        alturas = [area_local(marco.u_min + k * ancho, marco.u_min + (k + 1) * ancho,
                              marco.v_min, marco.v_max) for k in range(columnas)]
        filas = filas_por_columna(n, columnas, alturas)
        cortes_u = cortes_iguales(
            marco.u_min, marco.u_max, filas,
            lambda x0, x1: area_local(x0, x1, marco.v_min, marco.v_max), media_u)

    def armar(cortes_u):
        """Cada columna en sus filas: [(u0, u1, cortes_v, [(j, v0, v1, área)])]."""
        cols = []
        for i in range(columnas):
            u0 = cortes_u[i] + (media_u if i > 0 else 0.0)
            u1 = cortes_u[i + 1] - (media_u if i < columnas - 1 else 0.0)
            if u1 <= u0:
                cols.append((u0, u1, [], []))
                continue
            cortes_v = cortes_iguales(
                marco.v_min, marco.v_max, [1.0] * filas[i],
                lambda y0, y1, u0=u0, u1=u1: area_local(u0, u1, y0, y1), media_v)
            celdas = []
            for j in range(len(cortes_v) - 1):
                v0 = cortes_v[j] + (media_v if j > 0 else 0.0)
                v1 = cortes_v[j + 1] - (media_v if j < len(cortes_v) - 2 else 0.0)
                if v1 > v0:
                    celdas.append((j, v0, v1, area_local(u0, u1, v0, v1)))
            cols.append((u0, u1, cortes_v, celdas))
        return cols

    # 0.92.1: las calles paralelas se comen más en las columnas con más filas,
    # y la columna de un fundo irregular no es un rectángulo: con calles las
    # subunidades salían hasta un 6 % distintas. Se corrige el peso de cada
    # columna con lo que de verdad le quedó, hasta que todas cuadren.
    cols = armar(cortes_u)
    if columnas > 1:
        pesos = [float(f) for f in filas]
        for _ in range(8):
            netos = [sum(c[3] for c in col[3]) for col in cols]
            total = sum(netos)
            if total <= 0:
                break
            objetivo = [total * filas[k] / n for k in range(columnas)]
            desvio = max(abs(netos[k] - objetivo[k]) / max(1e-9, objetivo[k])
                         for k in range(columnas))
            if desvio < 0.002:
                break
            pesos = [pesos[k] * objetivo[k] / max(1e-9, netos[k]) for k in range(columnas)]
            cortes_u = cortes_iguales(
                marco.u_min, marco.u_max, pesos,
                lambda x0, x1: area_local(x0, x1, marco.v_min, marco.v_max), media_u)
            cols = armar(cortes_u)

    for i, (u0, u1, cortes_v, celdas) in enumerate(cols):
        for j, v0, v1, _area in celdas:
            esquinas = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            rejilla.celdas[(i, j)] = [a_mapa(p, origen, angulo) for p in esquinas]
        if opciones.calle_paralela > 0:
            for j, v in enumerate(cortes_v[1:-1], start=1):
                esquinas = [(cortes_u[i], v - media_v), (cortes_u[i + 1], v - media_v),
                            (cortes_u[i + 1], v + media_v), (cortes_u[i], v + media_v)]
                rejilla.calles.append(Calle(
                    anillo=[a_mapa(p, origen, angulo) for p in esquinas],
                    ancho=opciones.calle_paralela, paralela=True, indice=j))
    if opciones.calle_perpendicular > 0:
        for i, u in enumerate(cortes_u[1:-1], start=1):
            esquinas = [(u - media_u, marco.v_min), (u + media_u, marco.v_min),
                        (u + media_u, marco.v_max), (u - media_u, marco.v_max)]
            rejilla.calles.append(Calle(
                anillo=[a_mapa(p, origen, angulo) for p in esquinas],
                ancho=opciones.calle_perpendicular, paralela=False, indice=i))
    rejilla.cortes_u = cortes_u
    rejilla.paso_u = marco.largo / columnas
    if opciones.hay_calles and not rejilla.celdas:
        rejilla.avisos.append(
            "Las calles se comieron todas las subunidades: son más anchas que la "
            "propia subunidad. Baje el ancho de calle o suba el tamaño de la subunidad.")
    return rejilla


def _cuantos_cortes(marco: Marco, opciones: Opciones, area_neta: float) -> Tuple[int, int]:
    """Columnas y filas, según el modo de corte.

    La superficie que se pide es la del sector **sembrado**, sin la calle: es la
    que manda para la dosis y para el caudal del hidrante, y es la que se lee en
    la etiqueta del plano.
    """
    resta_u, resta_v = opciones.calle_perpendicular, opciones.calle_paralela
    if opciones.modo == FRANJAS_PARALELAS:
        paso = area_neta / max(1e-9, marco.largo - resta_u) + resta_v
        return 1, max(1, int(round(marco.ancho / max(1e-9, paso))))
    if opciones.modo == FRANJAS_PERPENDICULARES:
        paso = area_neta / max(1e-9, marco.ancho - resta_v) + resta_u
        nu = max(1, int(round(marco.largo / max(1e-9, paso))))
        if opciones.largo_max_u > 0:
            nu = max(nu, int(math.ceil(marco.largo / (opciones.largo_max_u + resta_u))))
        return nu, 1
    return reparto_de_rejilla(area_neta, marco.largo, marco.ancho, resta_u, resta_v,
                              max_u=opciones.largo_max_u)


def _corredores(
    marco: Marco,
    cortes_u: Sequence[float],
    cortes_v: Sequence[float],
    opciones: Opciones,
    origen: Punto,
    angulo: float,
) -> List[Calle]:
    """Los rectángulos de las calles, en coordenadas del mapa.

    Se construyen aparte y no como «lo que sobra entre celdas» para que cada
    calle sea un elemento con su ancho y su largo: así se puede medir el
    afirmado y trazar la matriz por ellas. La diferencia entre el lote y los
    sectores daría la misma superficie en un solo trozo, sin saber cuál es cuál.
    """
    salida: List[Calle] = []
    if opciones.calle_perpendicular > 0:
        media = opciones.calle_perpendicular / 2.0
        for i, u in enumerate(cortes_u[1:-1], start=1):
            esquinas = [
                (u - media, marco.v_min), (u + media, marco.v_min),
                (u + media, marco.v_max), (u - media, marco.v_max),
            ]
            salida.append(Calle(
                anillo=[a_mapa(p, origen, angulo) for p in esquinas],
                ancho=opciones.calle_perpendicular, paralela=False, indice=i,
            ))
    if opciones.calle_paralela > 0:
        media = opciones.calle_paralela / 2.0
        for j, v in enumerate(cortes_v[1:-1], start=1):
            esquinas = [
                (marco.u_min, v - media), (marco.u_max, v - media),
                (marco.u_max, v + media), (marco.u_min, v + media),
            ]
            salida.append(Calle(
                anillo=[a_mapa(p, origen, angulo) for p in esquinas],
                ancho=opciones.calle_paralela, paralela=True, indice=j,
            ))
    return salida


# ---------------------------------------------------------------------------
# los retales
# ---------------------------------------------------------------------------


def sector_lleno(areas: Dict[Celda, float]) -> float:
    """La superficie de la subunidad entera: la mayor de las que salieron.

    Recortar contra el lindero solo puede quitar superficie, nunca añadirla, así
    que la celda más grande es una celda que el lindero no tocó —o la que menos
    tocó— y esa es la referencia contra la que un retal es un retal.

    Se probó antes con la mediana y es peor de dos maneras: en un lote con
    muchos bordes la mediana ya es un recorte, y entonces el umbral baja tanto
    que no se funde nada; y en uno con pocos, mediana y máximo coinciden, así
    que no se gana nada a cambio. Con el máximo hay además una garantía útil:
    la celda mayor nunca puede ser un retal de sí misma, de modo que «todo es
    retal» no puede ocurrir.
    """
    valores = [a for a in areas.values() if a > 0]
    return max(valores) if valores else 0.0


def vecinas(celda: Celda) -> List[Celda]:
    """Las cuatro contiguas, en orden fijo para que el reparto sea reproducible."""
    i, j = celda
    return [(i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)]


def plan_de_fusion(
    areas: Dict[Celda, float],
    fraccion: float = FRACCION_RETAL,
    tope: float = TOPE_FUSION,
) -> Dict[Celda, Celda]:
    """Qué retal se une a qué vecino. {retal: destino}, ya resuelto en cadena.

    Un retal se une a la vecina **sana** con la que la subunidad resultante
    queda menor (si no hay sana, a otro retal), y solo si esa subunidad no pasa
    de la entera más el `tope`. Hasta la
    0.90.1 se iba con la vecina mayor y sin tope: con la fusión al 50 % salía una
    subunidad un 40 % mayor que las demás, cuando la ventana prometía «ninguna
    mayor». Elegir la menor iguala los tamaños: el retal va a parar a otra
    subunidad del borde, que ya era pequeña, antes que a una entera.

    Las uniones se van acumulando (dos retales seguidos pueden acabar juntos),
    y el tope se mide sobre lo ya unido, no sobre la celda sola. Un retal que no
    cabe en ninguna vecina se queda como subunidad propia: `retales_sueltos`
    dice cuáles, para avisar.

    El orden de recorrido está fijado —por área y luego por índice— para que la
    misma entrada dé siempre el mismo reparto: un sectorizado que cambie al
    repetirlo no se puede defender ante nadie.
    """
    if not areas or fraccion <= 0:
        return {}
    lleno = sector_lleno(areas)
    umbral = lleno * fraccion
    if umbral <= 0:
        return {}
    retales = {c for c, a in areas.items() if 0 < a < umbral}
    if not retales:
        return {}
    maximo = lleno * (1.0 + max(0.0, tope))

    jefe: Dict[Celda, Celda] = {c: c for c in areas if areas[c] > 0}
    total: Dict[Celda, float] = {c: areas[c] for c in jefe}

    def raiz(c: Celda) -> Celda:
        while jefe[c] != c:
            jefe[c] = jefe[jefe[c]]
            c = jefe[c]
        return c

    for celda in sorted(retales, key=lambda c: (areas[c], c)):
        propia = raiz(celda)
        if propia != celda:
            continue                      # ya la absorbió otro retal
        opciones = []
        for v in vecinas(celda):
            if v not in jefe:
                continue
            grupo = raiz(v)
            if grupo == propia:
                continue
            junto = total[grupo] + total[propia]
            if junto <= maximo + 1e-9:
                # antes una vecina sana que otro retal: dos retales juntos
                # suelen seguir siendo un retal
                opciones.append((total[grupo] < umbral, junto, grupo))
        if not opciones:
            continue
        # una sana si cabe; entre ellas, la que queda menor; luego el índice
        _retal, _junto, destino = min(opciones)
        jefe[propia] = destino
        total[destino] += total.pop(propia)

    plan = {}
    for c in jefe:
        r = raiz(c)
        if r != c:
            plan[c] = r
    return plan


def retales_sueltos(
    areas: Dict[Celda, float], plan: Dict[Celda, Celda], fraccion: float = FRACCION_RETAL
) -> List[Celda]:
    """Las subunidades que siguen siendo retales después de fundir: ninguna vecina
    los admitía sin pasar del tope. Devuelve la celda que manda en cada una."""
    if fraccion <= 0 or not areas:
        return []
    umbral = sector_lleno(areas) * fraccion
    grupos = agrupar(areas, plan)
    return sorted(c for c, miembros in grupos.items()
                  if sum(areas.get(m, 0.0) for m in miembros) < umbral)


def _resolver_cadenas(destino: Dict[Celda, Celda]) -> Dict[Celda, Celda]:
    """Sigue las cadenas A->B->C hasta el final, y corta los ciclos."""
    final: Dict[Celda, Celda] = {}
    for celda in destino:
        visto = {celda}
        actual = destino[celda]
        while actual in destino:
            if actual in visto:
                break
            visto.add(actual)
            actual = destino[actual]
        if actual != celda:
            final[celda] = actual
    return final


def agrupar(areas: Dict[Celda, float], plan: Dict[Celda, Celda]) -> Dict[Celda, List[Celda]]:
    """{subunidad final: [celdas que la componen]}, la primera es la que manda."""
    grupos: Dict[Celda, List[Celda]] = {
        c: [c] for c in areas if c not in plan and areas[c] > 0
    }
    for retal, destino in sorted(plan.items()):
        grupos.setdefault(destino, [destino]).append(retal)
    return grupos


def orden_de_lectura(celdas: Sequence[Celda]) -> List[Celda]:
    """Por filas y, dentro de cada fila, a lo largo de la línea.

    Es decir, ordenado por `v` creciente y luego por `u` creciente: la primera
    fila es la del lado de la línea hacia el que `v` disminuye, y dentro de ella
    se avanza en el sentido en que se dibujó la línea.

    Es el orden en que se numeran las subunidades, y se fija aquí para que S1 esté
    siempre en el mismo sitio: numerarlas según fueran saliendo del recorte
    haría que el mismo fundo diera nombres distintos en dos pasadas.
    """
    return sorted(celdas, key=lambda c: (c[1], c[0]))


def orden_desde_fuente(
    celdas: Sequence[Celda], centros: Dict[Celda, Punto], fuente: Punto
) -> List[Celda]:
    """S1 la subunidad más cercana a la fuente y después en zigzag (0.92).

    `centros` y `fuente` en el sistema de la línea (u, v). Las filas (índice
    `j`) se recorren empezando por la del lado de la fuente; dentro de cada una,
    la primera empieza por el extremo más cercano a la fuente y las siguientes
    se alternan, como se recorre un campo sin volver en vacío. Así los números
    siguen a la tubería que sale del cabezal.
    """
    filas: Dict[int, List[Celda]] = {}
    for c in celdas:
        filas.setdefault(c[1], []).append(c)
    if not filas:
        return []

    def v_media(j):
        return sum(centros[c][1] for c in filas[j]) / len(filas[j])

    claves = sorted(filas, key=v_media)
    if abs(v_media(claves[-1]) - fuente[1]) < abs(v_media(claves[0]) - fuente[1]):
        claves.reverse()
    primera = sorted(filas[claves[0]], key=lambda c: centros[c][0])
    hacia_mas = abs(centros[primera[0]][0] - fuente[0]) <= abs(centros[primera[-1]][0] - fuente[0])
    salida: List[Celda] = []
    for k, j in enumerate(claves):
        fila = sorted(filas[j], key=lambda c: centros[c][0])
        if (k % 2 == 0) != hacia_mas:
            fila.reverse()
        salida.extend(fila)
    return salida


def subunidades_por_turno(
    turnos: int, area_ha: float, caudal_ha_ls: float, caudal_valvula_ls: float
) -> int:
    """Cuántas subunidades por turno hacen falta para que ninguna válvula pase de
    su caudal (0.92). Cada turno riega area/turnos y pide caudal_ha por hectárea;
    con k subunidades por turno, cada válvula lleva la k-ésima parte."""
    if turnos < 1 or area_ha <= 0 or caudal_ha_ls <= 0 or caudal_valvula_ls <= 0:
        return 1
    por_turno = caudal_ha_ls * area_ha / turnos
    return max(1, int(math.ceil(por_turno / caudal_valvula_ls - 1e-9)))


def turno_de(indice: int, total: int, turnos: int, modo: str = "consecutivos") -> int:
    """El turno (desde 1) de la subunidad número `indice` (desde 0) de `total` (0.92.1).

    Consecutivos: las subunidades seguidas en la numeración van al mismo turno,
    repartidas lo más parejo posible (con 9 en 4 turnos: 3, 2, 2, 2). Alternados:
    1, 2, 3, 1, 2, 3…, que reparte el caudal por toda la matriz.
    """
    if turnos < 1 or total < 1:
        return 0
    turnos = min(turnos, total)
    if modo == "alternados":
        return indice % turnos + 1
    return min(turnos, indice * turnos // total + 1)


def repartir_entre_partes(total: int, areas: Sequence[float]) -> List[int]:
    """Cuántas subunidades lleva cada parte de un fundo partido (0.93).

    Al menos una cada parte (una parte sin subunidad quedaría sin regar) y las
    demás, de una en una, a la parte cuyas subunidades salen más grandes: así se
    hace mínima la mayor subunidad, que es la que manda la válvula (es el reparto
    de D'Hondt). Con restos mayores, 60, 20 y 20 ha en 8 daban 5, 2 y 1: una
    subunidad de 20 ha junto a otras de 10.
    """
    areas = [max(0.0, float(a)) for a in areas]
    if not areas or total < 1 or sum(areas) <= 0:
        return [0] * len(areas)
    salida = [1] * len(areas)
    while sum(salida) < total:
        k = max(range(len(areas)), key=lambda i: (areas[i] / salida[i], -i))
        salida[k] += 1
    return salida
