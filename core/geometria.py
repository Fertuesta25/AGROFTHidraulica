"""Geometría de polilíneas en coordenadas planas. Puro Python, testeable.

Se usa para generar emisores a lo largo de un lateral y salidas a lo largo de
un portalateral sin depender de la API de QGIS.

Las coordenadas son tuplas (x, y) en metros: el plugin exige un CRS proyectado
(UTM) para que las longitudes sean reales.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

Punto = Tuple[float, float]
Anillo = Sequence[Punto]


def distancia(a: Punto, b: Punto) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def longitud(polilinea: Sequence[Punto]) -> float:
    return sum(distancia(polilinea[i], polilinea[i + 1]) for i in range(len(polilinea) - 1))


def interpolar(polilinea: Sequence[Punto], s: float) -> Punto:
    """Punto a la distancia `s` medida a lo largo de la polilínea."""
    if not polilinea:
        raise ValueError("Polilínea vacía.")
    if len(polilinea) == 1 or s <= 0:
        return polilinea[0]
    acum = 0.0
    for i in range(len(polilinea) - 1):
        a, b = polilinea[i], polilinea[i + 1]
        d = distancia(a, b)
        if d == 0:
            continue
        if acum + d >= s:
            t = (s - acum) / d
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        acum += d
    return polilinea[-1]


def azimut(a: Punto, b: Punto) -> float:
    """Ángulo del vector a->b en radianes, medido desde el eje X."""
    return math.atan2(b[1] - a[1], b[0] - a[0])


# ---------------------------------------------------------------------------
# Azimutes: lo que se lee en campo
# ---------------------------------------------------------------------------
#
# El ángulo interno se mide desde el eje X como en trigonometría, pero quien
# trabaja en campo lee azimutes: la calle de palmas «va a 37°» y no «a 53° desde
# el este». Estas cuatro funciones vivían en `core.sectorizar`, que fue donde
# hicieron falta primero; están aquí porque el dibujo con longitud fija necesita
# las mismas cuentas y duplicar la conversión en dos módulos es la forma más
# segura de que un día dejen de coincidir.

#: Salto del ajuste angular, en grados. Quince cubre los ángulos redondos
#: —0, 15, 30, 45, 90— sin obligar a apuntar al grado.
PASO_AZIMUT = 15.0


def azimut_norte(a: Punto, b: Punto) -> float:
    """Azimut de la línea en grados, desde el norte y en sentido horario."""
    grados = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    return (90.0 - grados) % 360.0


def angulo_desde_azimut(az: float) -> float:
    """La vuelta: de azimut en grados al ángulo interno en radianes.

    Normalizado al intervalo (-pi, pi], que es el que devuelve `atan2` y por
    tanto `azimut`. Sin normalizar, un azimut de 272° daba -3.17 rad y `azimut`
    sobre el mismo trazo daba 3.11: la misma dirección con dos números
    distintos. El seno y el coseno no lo notan, pero cualquier comparación de
    ángulos sí, y esas aparecen cuando menos se espera.
    """
    ang = math.radians(90.0 - az) % (2 * math.pi)
    return ang - 2 * math.pi if ang > math.pi else ang


def ajustar_azimut(az: float, paso: float = PASO_AZIMUT) -> float:
    """El múltiplo de `paso` más cercano. Con paso 0 no se toca nada."""
    if paso <= 0:
        return az % 360.0
    return (round(az / paso) * paso) % 360.0


def punto_con_azimut(origen: Punto, az: float, distancia_m: float) -> Punto:
    """El punto a esa distancia y ese azimut."""
    ang = angulo_desde_azimut(az)
    return (
        origen[0] + distancia_m * math.cos(ang),
        origen[1] + distancia_m * math.sin(ang),
    )


def punto_restringido(
    origen: Punto,
    destino: Punto,
    longitud_fija: float = 0.0,
    paso_azimut: float = 0.0,
) -> Punto:
    """El vértice que toca dibujar cuando hay restricciones de trazado.

    `destino` es donde está el cursor y manda la DIRECCIÓN. Con
    `longitud_fija > 0` el vértice sale a esa distancia exacta del origen, que
    es lo que se necesita para replantear: la dirección se apunta con el ratón y
    la medida la pone el número. Con `paso_azimut > 0` la dirección se ajusta al
    múltiplo más cercano.

    Sin restricciones, o con el cursor encima del origen —donde no hay dirección
    que leer—, se devuelve el destino tal cual. Devolver el origen en ese caso
    dejaría un tramo de longitud cero, que es justo lo que el dibujo no debe
    crear.
    """
    largo_libre = distancia(origen, destino)
    if largo_libre <= 0:
        return tuple(destino)
    largo = longitud_fija if longitud_fija > 0 else largo_libre
    az = azimut_norte(origen, destino)
    if paso_azimut > 0:
        az = ajustar_azimut(az, paso_azimut)
    return punto_con_azimut(origen, az, largo)


def direccion_en(polilinea: Sequence[Punto], s: float) -> float:
    """Dirección de la polilínea a la distancia `s`."""
    if len(polilinea) < 2:
        return 0.0
    acum = 0.0
    for i in range(len(polilinea) - 1):
        a, b = polilinea[i], polilinea[i + 1]
        d = distancia(a, b)
        if d == 0:
            continue
        if acum + d >= s:
            return azimut(a, b)
        acum += d
    return azimut(polilinea[-2], polilinea[-1])


def puntos_espaciados(
    polilinea: Sequence[Punto],
    separacion: float,
    primero_a_mitad: bool = True,
    incluir_extremos: bool = False,
    margen_final: float = 0.0,
) -> List[Tuple[float, Punto]]:
    """Puntos equidistantes a lo largo de la polilínea.

    Devuelve [(distancia_acumulada, punto), ...].

    `primero_a_mitad=True` coloca el primer punto a separacion/2 del origen, que
    es la disposición habitual de emisores en un lateral y la que corresponde a
    la corrección de Christiansen con primera salida a media distancia.
    """
    if separacion <= 0:
        raise ValueError("La separación debe ser positiva.")
    total = longitud(polilinea) - margen_final
    if total <= 0:
        return []

    salida: List[Tuple[float, Punto]] = []
    if incluir_extremos:
        salida.append((0.0, polilinea[0]))

    s = separacion / 2.0 if primero_a_mitad else separacion
    # tolerancia para no perder el último punto por error de redondeo
    while s <= total + 1e-9:
        salida.append((s, interpolar(polilinea, s)))
        s += separacion

    if incluir_extremos and (not salida or abs(salida[-1][0] - total) > 1e-6):
        salida.append((total, interpolar(polilinea, total)))
    return salida


def n_puntos_espaciados(largo: float, separacion: float, primero_a_mitad: bool = True) -> int:
    """Cuántos emisores caben en un lateral de longitud `largo`."""
    if separacion <= 0 or largo <= 0:
        return 0
    inicio = separacion / 2.0 if primero_a_mitad else separacion
    if largo + 1e-9 < inicio:
        return 0
    return int(math.floor((largo - inicio) / separacion + 1e-9)) + 1


def desplazar(punto: Punto, direccion: float, distancia_m: float) -> Punto:
    """Punto trasladado `distancia_m` en la dirección dada (radianes)."""
    return (
        punto[0] + distancia_m * math.cos(direccion),
        punto[1] + distancia_m * math.sin(direccion),
    )


def perpendicular(
    punto: Punto, direccion: float, distancia_m: float, lado: str = "izq"
) -> Punto:
    """Punto perpendicular a la dirección dada. `lado`: 'izq' o 'der'."""
    giro = math.pi / 2.0 if lado == "izq" else -math.pi / 2.0
    return desplazar(punto, direccion + giro, distancia_m)


def segmentar(
    polilinea: Sequence[Punto], distancias: Sequence[float]
) -> List[List[Punto]]:
    """Parte la polilínea en tramos en las distancias dadas.

    Devuelve la lista de subpolilíneas consecutivas, incluyendo el resto final.
    """
    cortes = sorted(set([0.0, *distancias, longitud(polilinea)]))
    tramos: List[List[Punto]] = []
    for i in range(len(cortes) - 1):
        a, b = cortes[i], cortes[i + 1]
        if b - a <= 1e-9:
            continue
        sub = [interpolar(polilinea, a)]
        acum = 0.0
        for j in range(len(polilinea) - 1):
            d = distancia(polilinea[j], polilinea[j + 1])
            fin_v = acum + d
            if fin_v > a and acum < b and a < acum + d and acum + d < b:
                sub.append(polilinea[j + 1])
            acum = fin_v
        sub.append(interpolar(polilinea, b))
        tramos.append(sub)
    return tramos


def area_poligono(anillo: Sequence[Punto]) -> float:
    """Área por la fórmula del zapatero (útil para superficie regada)."""
    n = len(anillo)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = anillo[i]
        x2, y2 = anillo[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def proyectar_en_segmento(p: Punto, a: Punto, b: Punto) -> Tuple[Punto, float]:
    """Punto del segmento a-b más cercano a p, y la distancia hasta él."""
    ax, ay = a
    bx, by = b
    ex, ey = bx - ax, by - ay
    largo2 = ex * ex + ey * ey
    if largo2 <= 1e-18:
        return (ax, ay), distancia(p, a)
    t = ((p[0] - ax) * ex + (p[1] - ay) * ey) / largo2
    t = max(0.0, min(1.0, t))
    q = (ax + t * ex, ay + t * ey)
    return q, distancia(p, q)


def vertice_mas_cercano(polilinea: Sequence[Punto], p: Punto) -> Tuple[Punto, float]:
    """Vértice de la polilínea más próximo a p, y su distancia."""
    if not polilinea:
        return p, float("inf")
    mejor, dist = polilinea[0], distancia(p, polilinea[0])
    for q in polilinea[1:]:
        d = distancia(p, q)
        if d < dist:
            mejor, dist = q, d
    return mejor, dist


def punto_mas_cercano_en(polilinea: Sequence[Punto], p: Punto) -> Tuple[Punto, float]:
    """Punto de la polilínea (sobre sus segmentos) más próximo a p.

    Va aparte de `vertice_mas_cercano` a propósito. Un vértice está sobre el
    segmento, así que por distancia el segmento siempre gana o empata: si se
    comparasen las dos por distancia, el enganche a vértice no se aplicaría
    nunca. Quien llama decide, y la regla es que un vértice dentro de la
    tolerancia manda sobre cualquier segmento, porque es lo que conecta la red.
    """
    if len(polilinea) < 2:
        return vertice_mas_cercano(polilinea, p)
    mejor, dist = polilinea[0], float("inf")
    for i in range(len(polilinea) - 1):
        q, d = proyectar_en_segmento(p, polilinea[i], polilinea[i + 1])
        if d < dist:
            mejor, dist = q, d
    return mejor, dist


def salidas_por_linea(
    polilinea: Sequence[Punto],
    separacion: float,
    por_linea: int = 1,
    entre: float = 1.0,
) -> List[Tuple[float, Punto]]:
    """Salidas de un portalateral con varios laterales por línea de cultivo.

    Las líneas de cultivo van cada `separacion`, la primera a media separación
    del inicio. De cada línea salen `por_linea` laterales separados `entre`
    metros, centrados en la línea: con dos laterales a 2 m, uno va 1 m antes de
    la línea y otro 1 m después. Cada lateral tiene su propia salida en el
    portalateral. Las que caerían fuera del portalateral se omiten.
    """
    lineas = puntos_espaciados(polilinea, separacion, primero_a_mitad=True)
    por_linea = max(1, int(por_linea or 1))
    if por_linea == 1:
        return lineas
    total = longitud(polilinea)
    salida: List[Tuple[float, Punto]] = []
    for s, _p in lineas:
        for i in range(por_linea):
            si = s + (i - (por_linea - 1) / 2.0) * entre
            if -1e-9 <= si <= total + 1e-9:
                si = min(max(si, 0.0), total)
                if salida and abs(si - salida[-1][0]) < 1e-6:
                    continue
                salida.append((si, interpolar(polilinea, si)))
    salida.sort(key=lambda t: t[0])
    return salida


def abscisa_en(polilinea: Sequence[Punto], p: Punto) -> float:
    """Distancia medida a lo largo de la polilínea hasta su punto más cercano a p."""
    if len(polilinea) < 2:
        return 0.0
    mejor_d, mejor_s, acum = float("inf"), 0.0, 0.0
    for i in range(len(polilinea) - 1):
        a, b = polilinea[i], polilinea[i + 1]
        q, d = proyectar_en_segmento(p, a, b)
        if d < mejor_d - 1e-12:
            mejor_d, mejor_s = d, acum + distancia(a, q)
        acum += distancia(a, b)
    return mejor_s


def es_cerrada(polilinea: Sequence[Punto], eps: float = 1e-6) -> bool:
    return len(polilinea) >= 4 and distancia(polilinea[0], polilinea[-1]) <= eps


def camino_por_anillo(polilinea: Sequence[Punto], s0: float, s1: float) -> List[Punto]:
    """Los vértices de la polilínea que hay entre las abscisas s0 y s1.

    Es lo que hace falta para que una subunidad siga el borde de su vecina: los
    dos clics se enganchan al borde y lo de en medio se copia, vértice a
    vértice. En un anillo cerrado se va por el lado más corto; en una línea
    abierta, en el sentido que toque. No incluye los extremos.
    """
    if len(polilinea) < 2 or abs(s1 - s0) < 1e-9:
        return []
    acum = [0.0]
    for i in range(len(polilinea) - 1):
        acum.append(acum[-1] + distancia(polilinea[i], polilinea[i + 1]))
    total = acum[-1]
    cerrada = es_cerrada(polilinea)
    vertices = list(zip(acum, polilinea))
    if cerrada:
        vertices = vertices[:-1]          # el último repite al primero

    def entre(a, b):
        """Vértices con abscisa estrictamente entre a y b, de a hacia b."""
        if a < b:
            return [q for s, q in vertices if a + 1e-9 < s < b - 1e-9]
        return [q for s, q in reversed(vertices) if b + 1e-9 < s < a - 1e-9]

    if not cerrada:
        return entre(s0, s1)
    adelante = (s1 - s0) % total
    if adelante <= total - adelante:
        if s0 <= s1:
            return entre(s0, s1)
        return entre(s0, total + 1.0) + entre(-1.0, s1)
    if s1 <= s0:
        return entre(s0, s1)
    return entre(s0, -1.0) + entre(total + 1.0, s1)


def corte_segmentos(a1: Punto, a2: Punto, b1: Punto, b2: Punto) -> Optional[Punto]:
    """Punto donde se cruzan los segmentos a1-a2 y b1-b2, o None.

    Se resuelve con productos vectoriales, sin dividir hasta el final, para no
    perder precisión con coordenadas UTM de seis y siete cifras.

    Dos casos se devuelven como «no se cruzan» a propósito. Los **paralelos**,
    porque no hay punto que devolver. Y los **colineales que se solapan**,
    porque su intersección es un tramo entero y no un punto: elegir uno
    cualquiera sería inventarse dónde quiso cortar el usuario. Un portalateral
    dibujado dos veces encima de sí mismo entra por ahí, y es mejor que no
    ofrezca corte a que ofrezca uno arbitrario.

    Tocarse cuenta como cruzarse: una lateral que muere justo sobre un
    portalateral da un corte en su extremo, y ese es el caso que más falta
    hace, porque en el mapa se ven unidas pero sin nodo no lo están.
    """
    ax, ay = a1
    bx, by = a2
    cx, cy = b1
    dx, dy = b2
    rx, ry = bx - ax, by - ay
    sx, sy = dx - cx, dy - cy
    denom = rx * sy - ry * sx
    if abs(denom) <= 1e-18:
        return None                      # paralelos o colineales
    t = ((cx - ax) * sy - (cy - ay) * sx) / denom
    u = ((cx - ax) * ry - (cy - ay) * rx) / denom
    if not (0.0 <= t <= 1.0 and 0.0 <= u <= 1.0):
        return None
    return (ax + t * rx, ay + t * ry)


def intersecciones(a: Sequence[Punto], b: Sequence[Punto]) -> List[Punto]:
    """Puntos donde dos polilíneas se cruzan.

    Fuerza bruta segmento a segmento: quien llama filtra antes las líneas que
    ni se acercan, así que aquí llegan dos o tres cada vez.
    """
    fuera: List[Punto] = []
    if len(a) < 2 or len(b) < 2:
        return fuera
    for i in range(len(a) - 1):
        for j in range(len(b) - 1):
            q = corte_segmentos(a[i], a[i + 1], b[j], b[j + 1])
            if q is None:
                continue
            if not any(distancia(q, visto) <= 1e-9 for visto in fuera):
                fuera.append(q)
    return fuera


def escalar(polilinea: Sequence[Punto], origen: Punto, factor: float) -> List[Punto]:
    """Homotecia desde `origen`: estira o acorta conservando la traza.

    Escalar toda la polilínea, y no solo mover el extremo, es lo que mantiene el
    trazado cuando la tubería tiene quiebres: si solo se moviera el último
    vértice, un tramo con codos se deformaría.
    """
    ox, oy = origen
    return [(ox + (x - ox) * factor, oy + (y - oy) * factor) for x, y in polilinea]


def trasladar(polilinea: Sequence[Punto], dx: float, dy: float) -> List[Punto]:
    return [(x + dx, y + dy) for x, y in polilinea]


def partir_en(polilinea: Sequence[Punto], s: float) -> Tuple[List[Punto], List[Punto]]:
    """(trozo hasta `s`, trozo desde `s`): las dos partes comparten el punto de corte."""
    total = longitud(polilinea)
    s = min(max(s, 0.0), total)
    antes = recortar(polilinea, s)
    invertida = [tuple(p) for p in reversed(polilinea)]
    despues = [tuple(p) for p in reversed(recortar(invertida, total - s))]
    return antes, despues


def recortar(polilinea: Sequence[Punto], s_max: float) -> List[Punto]:
    """Trozo inicial de la polilínea, de longitud `s_max`."""
    if s_max <= 0 or len(polilinea) < 2:
        return []
    salida = [tuple(polilinea[0])]
    acum = 0.0
    for i in range(len(polilinea) - 1):
        a, b = polilinea[i], polilinea[i + 1]
        d = distancia(a, b)
        if d == 0:
            continue
        if acum + d >= s_max:
            salida.append(interpolar(polilinea, s_max))
            return salida
        salida.append(tuple(b))
        acum += d
    return salida


# ---------------------------------------------------------------------------
# Polígonos: subunidades de riego
# ---------------------------------------------------------------------------


def _cerrar(anillo: Anillo) -> List[Punto]:
    pts = [tuple(p) for p in anillo]
    if len(pts) >= 3 and distancia(pts[0], pts[-1]) > 1e-9:
        pts.append(pts[0])
    return pts


def punto_en_anillo(punto: Punto, anillo: Anillo) -> bool:
    """Ray casting par/impar. El borde cuenta como dentro."""
    pts = _cerrar(anillo)
    if len(pts) < 4:
        return False
    x, y = punto
    dentro = False
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        # sobre el borde: se considera dentro
        if abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) < 1e-9:
            if min(x1, x2) - 1e-9 <= x <= max(x1, x2) + 1e-9 and (
                min(y1, y2) - 1e-9 <= y <= max(y1, y2) + 1e-9
            ):
                return True
        if (y1 > y) != (y2 > y):
            corte = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if corte > x:
                dentro = not dentro
    return dentro


@dataclass
class Poligono:
    """Subunidad de riego: anillo exterior y, si los hay, huecos."""

    exterior: List[Punto]
    huecos: List[List[Punto]] = field(default_factory=list)
    nombre: str = ""

    def anillos(self) -> List[List[Punto]]:
        return [_cerrar(self.exterior)] + [_cerrar(h) for h in self.huecos]

    def contiene(self, punto: Punto) -> bool:
        if not punto_en_anillo(punto, self.exterior):
            return False
        return not any(punto_en_anillo(punto, h) for h in self.huecos)

    def area(self) -> float:
        return area_poligono(self.exterior) - sum(area_poligono(h) for h in self.huecos)

    def valido(self) -> bool:
        return len(self.exterior) >= 3 and self.area() > 0.0


def _corte_rayo(origen: Punto, direccion: float, anillos, limite: float) -> Optional[float]:
    """Distancia al primer borde que corta el rayo, o None si no corta antes de `limite`."""
    dx, dy = math.cos(direccion), math.sin(direccion)
    mejor: Optional[float] = None
    for anillo in anillos:
        for i in range(len(anillo) - 1):
            a, b = anillo[i], anillo[i + 1]
            ex, ey = b[0] - a[0], b[1] - a[1]
            den = dx * ey - dy * ex
            if abs(den) < 1e-12:          # paralelos
                continue
            wx, wy = a[0] - origen[0], a[1] - origen[1]
            t = (wx * ey - wy * ex) / den
            u = (wx * dy - wy * dx) / den
            if t <= 1e-9 or t > limite:
                continue
            if -1e-9 <= u <= 1.0 + 1e-9 and (mejor is None or t < mejor):
                mejor = t
    return mejor


def alcance_dentro(
    origen: Punto,
    direccion: float,
    poligono: Poligono,
    maximo: float,
    margen: float = 0.0,
) -> float:
    """Cuánto se puede avanzar desde `origen` en `direccion` sin salir de la subunidad.

    Devuelve 0 si el rayo arranca fuera. El resultado nunca pasa de `maximo` y
    se le descuenta `margen` (el retiro que se quiere dejar contra el lindero).

    El origen suele estar justo sobre el borde —el caso normal es un
    portalateral trazado por el lindero de la subunidad—, así que la pertenencia se
    comprueba un poco más adelante, ya dentro del rayo, y no en el propio
    origen, donde el resultado sería ambiguo.
    """
    if maximo <= 0 or not poligono.valido():
        return 0.0
    eps = min(0.05, maximo / 100.0)
    sonda = desplazar(origen, direccion, eps)
    if not poligono.contiene(sonda):
        return 0.0
    corte = _corte_rayo(sonda, direccion, poligono.anillos(), maximo)
    alcance = maximo if corte is None else eps + corte
    return max(0.0, min(maximo, alcance) - margen)


def recortar_al_poligono(
    polilinea: Sequence[Punto], poligono: Poligono, margen: float = 0.0
) -> List[Punto]:
    """Parte de la polilínea que queda dentro de la subunidad, desde el primer punto."""
    if len(polilinea) < 2 or not poligono.valido():
        return [tuple(p) for p in polilinea]
    total = longitud(polilinea)
    anillos = poligono.anillos()
    eps = min(0.05, total / 1000.0)
    if not poligono.contiene(desplazar(polilinea[0], azimut(polilinea[0], polilinea[1]), eps)):
        return []
    acum = 0.0
    for i in range(len(polilinea) - 1):
        a, b = polilinea[i], polilinea[i + 1]
        d = distancia(a, b)
        if d == 0:
            continue
        rumbo = azimut(a, b)
        avance = min(eps, d / 2.0)
        sonda = desplazar(a, rumbo, avance)
        corte = _corte_rayo(sonda, rumbo, anillos, d - avance)
        if corte is not None:
            return recortar(polilinea, max(0.0, acum + avance + corte - margen))
        acum += d
    return recortar(polilinea, max(0.0, total - margen))
