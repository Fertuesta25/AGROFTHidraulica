"""Partir un lote en sectores de riego con una rejilla regular.

Un lote no se riega entero: se parte en sectores que se riegan por turnos, y de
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

La rejilla es **regular**: los cortes van igualmente espaciados y los sectores
interiores salen todos idénticos. Los del borde son los retales que deja el
lindero, y por eso existe la fusión: un retal de 0.2 ha no merece un hidrante, y
se une al sector contiguo.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import geometria as geo

Punto = Tuple[float, float]
Celda = Tuple[int, int]          # (columna en u, fila en v)

#: Los tres criterios que pueden fijar el tamaño del sector.
POR_NUMERO = "numero"
POR_SUPERFICIE = "superficie"
POR_SEPARACION = "separacion"
CRITERIOS = (POR_NUMERO, POR_SUPERFICIE, POR_SEPARACION)

#: Hacia dónde se corta, siempre respecto a la línea que dibujó el usuario.
FRANJAS_PARALELAS = "paralelas"        # cortes paralelos a la línea: franjas apiladas
FRANJAS_PERPENDICULARES = "perpendiculares"
REJILLA = "rejilla"
MODOS = (FRANJAS_PARALELAS, FRANJAS_PERPENDICULARES, REJILLA)

#: Por debajo de esta fracción del sector típico, un retal se funde con el
#: vecino. Un cuarto es lo que separa «un sector pequeño» de «un recorte».
FRACCION_RETAL = 0.25

#: Relación máxima entre los dos lados de un sector. Con 2.5, un sector de
#: 1.5 ha puede ir de 78x195 m a 195x78, que es holgura de sobra para adaptarse
#: a un lote alargado; más allá deja de ser un sector y pasa a ser una tira.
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

    def problemas(self) -> List[str]:
        salida: List[str] = []
        if self.criterio not in CRITERIOS:
            salida.append(f"criterio desconocido: {self.criterio}")
        if self.modo not in MODOS:
            salida.append(f"modo desconocido: {self.modo}")
        if self.criterio == POR_NUMERO and self.numero < 1:
            salida.append("el número de sectores tiene que ser al menos 1")
        if self.criterio == POR_SUPERFICIE and self.superficie_ha <= 0:
            salida.append("la superficie por sector tiene que ser positiva")
        if self.criterio == POR_SEPARACION:
            if self.modo != FRANJAS_PERPENDICULARES and self.separacion_v <= 0:
                salida.append("la separación entre cortes tiene que ser positiva")
            if self.modo != FRANJAS_PARALELAS and self.separacion_u <= 0:
                salida.append("la separación entre cortes tiene que ser positiva")
        if not 0.0 <= self.fraccion_retal < 1.0:
            salida.append("la fracción de retal va entre 0 y 1")
        if self.calle_paralela < 0 or self.calle_perpendicular < 0:
            salida.append("el ancho de calle no puede ser negativo")
        return salida

    @property
    def hay_calles(self) -> bool:
        return self.calle_paralela > 0 or self.calle_perpendicular > 0


@dataclass
class Marco:
    """El rectángulo que envuelve al lote, medido en el sistema de la línea."""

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
    #: su dirección. Van aparte de las celdas porque no son sectores: se restan
    #: del lote y, si se pide, se guardan en su propia capa para el metrado.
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
PASO_ANGULO = 15.0


def azimut_de(a: Punto, b: Punto) -> float:
    """Azimut de la línea en grados, desde el norte y en sentido horario.

    El ángulo interno se mide desde el eje X como en trigonometría, pero quien
    trabaja en campo lee azimutes: la calle de palmas «va a 37°» y no «a 53°
    desde el este». Se convierte aquí para que el usuario vea lo que reconoce.
    """
    grados = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    return (90.0 - grados) % 360.0


def angulo_desde_azimut(azimut: float) -> float:
    """La vuelta: de azimut en grados al ángulo interno en radianes.

    Normalizado al intervalo (-pi, pi], que es el que devuelve `atan2` y por
    tanto `angulo_de`. Sin normalizar, un azimut de 272° daba -3.17 rad y
    `angulo_de` sobre el mismo trazo daba 3.11: la misma dirección con dos
    números distintos. El seno y el coseno no lo notan, pero cualquier
    comparación de ángulos sí, y esas aparecen cuando menos se espera.
    """
    ang = math.radians(90.0 - azimut) % (2 * math.pi)
    return ang - 2 * math.pi if ang > math.pi else ang


def ajustar_azimut(azimut: float, paso: float = PASO_ANGULO) -> float:
    """El múltiplo de `paso` más cercano. Con paso 0 no se toca nada."""
    if paso <= 0:
        return azimut % 360.0
    return (round(azimut / paso) * paso) % 360.0


def punto_con_azimut(origen: Punto, azimut: float, distancia: float) -> Punto:
    """El punto a esa distancia y ese azimut. Conserva el largo del trazo."""
    ang = angulo_desde_azimut(azimut)
    return (origen[0] + distancia * math.cos(ang), origen[1] + distancia * math.sin(ang))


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

    Es el reparto de «quiero 8 sectores»: el marco se divide en 8, ni más ni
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
) -> Tuple[int, int]:
    """Columnas y filas para que el sector **neto** mida `area_neta`.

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

    if admisibles:
        return min(admisibles, key=lambda e: e[0])[1]
    if todos:
        # Ningún reparto cabe en la relación máxima: el marco es más alargado
        # que ella. Se elige el menos deforme, que es lo mejor que hay.
        return min(todos, key=lambda e: (e[0][1], e[0][0], e[0][2]))[1]
    return 1, 1


def area_de_celda(opciones: Opciones, area_lote: float) -> float:
    """Superficie que tiene que tener un sector ENTERO, en m².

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
        rejilla.avisos.append("El lote no tiene ni tres vértices.")
        return rejilla
    marco = marco_de(anillo, origen, angulo)
    if marco.largo <= 0 or marco.ancho <= 0:
        rejilla.avisos.append("El lote no tiene superficie que repartir.")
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
            "Suba la separación o baje el número de sectores."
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
            "Las calles se comieron todos los sectores: son más anchas que el "
            "propio sector. Baje el ancho de calle o suba el tamaño del sector."
        )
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
        return max(1, int(round(marco.largo / max(1e-9, paso)))), 1
    return reparto_de_rejilla(area_neta, marco.largo, marco.ancho, resta_u, resta_v)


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
    """La superficie del sector entero: la mayor de las que salieron.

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
    areas: Dict[Celda, float], fraccion: float = FRACCION_RETAL
) -> Dict[Celda, Celda]:
    """Qué retal se une a qué vecino. {retal: destino}, ya resuelto en cadena.

    Un retal se va con **la mayor de sus vecinas**. Eso ya implica preferir una
    que no sea a su vez un retal, sin necesidad de comprobarlo: retal es el que
    está por debajo del umbral y sano el que está por encima, así que ninguna
    vecina sana puede ser menor que una vecina retal. Escribí primero la
    comprobación explícita y una mutación la delató como código muerto —quitarla
    no cambiaba ni una prueba—, que es exactamente para lo que sirve mutar.

    Cuando TODAS las vecinas son retales se toma la mayor igualmente y la cadena
    se resuelve al final, así que dos retales seguidos acaban los dos en el
    mismo sector sano.

    El orden de recorrido está fijado —por área y luego por índice— para que la
    misma entrada dé siempre el mismo reparto: un sectorizado que cambie al
    repetirlo no se puede defender ante nadie.
    """
    if not areas or fraccion <= 0:
        return {}
    umbral = sector_lleno(areas) * fraccion
    if umbral <= 0:
        return {}
    retales = {c for c, a in areas.items() if 0 < a < umbral}
    if not retales:
        return {}

    destino: Dict[Celda, Celda] = {}
    for celda in sorted(retales, key=lambda c: (areas[c], c)):
        candidatas = [v for v in vecinas(celda) if v in areas and areas[v] > 0]
        if not candidatas:
            continue
        destino[celda] = max(candidatas, key=lambda v: (areas[v], -v[0], -v[1]))

    return _resolver_cadenas(destino)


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
    """{sector final: [celdas que lo componen]}, la primera es la que manda."""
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

    Es el orden en que se numeran los sectores, y se fija aquí para que S1 esté
    siempre en el mismo sitio: numerarlos según fueran saliendo del recorte
    haría que el mismo lote diera nombres distintos en dos pasadas.
    """
    return sorted(celdas, key=lambda c: (c[1], c[0]))
