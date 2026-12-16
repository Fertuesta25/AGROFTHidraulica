"""El orden de las subunidades de riego: de un campo o por su posición.

Puro Python: no importa nada de QGIS.

El orden de las subunidades es el orden en que se nombran (S01, S02…), en que
salen en las tablas y, si se pide, en que riegan los turnos. Puede venir de un
campo de la capa (el número de parcela del plano del fundo, por ejemplo) o
ponerse solo según dónde está cada subunidad:

* **filas de norte a sur**, cada una de oeste a este, como se lee un plano;
* **en serpentina**: igual, pero alternando el sentido de cada fila, que es como
  se recorre a pie o en camioneta para abrir y cerrar válvulas;
* **columnas de oeste a este**, cada una de norte a sur;
* **por distancia a la fuente**, del más cercano al más lejano.

Las filas se pueden girar (`angulo`): en una plantación con las calles a 30°
las filas de subunidades van a 30°, no de este a oeste. Dos subunidades están en
la misma fila si sus centros, medidos en perpendicular a la fila, no se separan
más de la mitad del alto típico de una subunidad.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Tuple

CAMPO = "campo"
CAPA = "capa"
NORTE_SUR = "norte_sur"
SERPENTINA = "serpentina"
OESTE_ESTE = "oeste_este"
DISTANCIA = "distancia"

MODOS: Dict[str, str] = {
    CAMPO: "Por un campo de la capa",
    NORTE_SUR: "Filas de norte a sur, cada una de oeste a este",
    SERPENTINA: "Filas de norte a sur, alternando el sentido (serpentina)",
    OESTE_ESTE: "Columnas de oeste a este, cada una de norte a sur",
    DISTANCIA: "Del más cercano al más lejano a la fuente",
    CAPA: "Como están en la capa",
}


@dataclass
class Pieza:
    """Una subunidad vista por el ordenador: dónde está, cuánto mide y su campo."""

    clave: Any
    cx: float
    cy: float
    ancho: float = 0.0
    alto: float = 0.0
    valor: Any = None


def clave_natural(valor) -> tuple:
    """«S2» antes que «S10»; los números como números; lo vacío al final."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return (1, ())
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return (0, ((0, float(valor), ""),))
    texto = str(valor).strip()
    try:
        return (0, ((0, float(texto.replace(",", ".")), ""),))
    except ValueError:
        pass
    trozos = []
    for t in re.split(r"(\d+(?:[.,]\d+)?)", texto.lower()):
        if not t:
            continue
        if t[0].isdigit():
            trozos.append((0, float(t.replace(",", ".")), ""))
        else:
            trozos.append((1, 0.0, t))
    return (0, tuple(trozos))


def _girar(x: float, y: float, angulo_grados: float) -> Tuple[float, float]:
    """Coordenadas en un sistema cuyo eje x va a lo largo de las filas."""
    a = math.radians(angulo_grados or 0.0)
    c, s = math.cos(a), math.sin(a)
    return x * c + y * s, -x * s + y * c


def _filas(piezas: Sequence[Pieza], angulo: float) -> List[List[Tuple[float, float, Pieza]]]:
    """Agrupa en filas, de la de más arriba a la de más abajo."""
    giradas = [(*_girar(p.cx, p.cy, angulo), p) for p in piezas]
    altos = [p.alto for p in piezas if p.alto > 0]
    tolerancia = 0.5 * median(altos) if altos else 0.0
    giradas.sort(key=lambda t: -t[1])
    filas: List[List[Tuple[float, float, Pieza]]] = []
    for x, y, p in giradas:
        if filas:
            fila = filas[-1]
            media = sum(t[1] for t in fila) / len(fila)
            if abs(media - y) <= tolerancia:
                fila.append((x, y, p))
                continue
        filas.append([(x, y, p)])
    return filas


def ordenar(piezas: Sequence[Pieza], modo: str = NORTE_SUR, descendente: bool = False,
            angulo: float = 0.0, origen: Optional[Tuple[float, float]] = None) -> List[Any]:
    """Las claves de las subunidades en el orden pedido."""
    piezas = list(piezas)
    if not piezas:
        return []
    if modo == CAPA:
        salida = [p.clave for p in piezas]
    elif modo == CAMPO:
        salida = [p.clave for p in sorted(piezas, key=lambda p: clave_natural(p.valor))]
        if descendente:
            # lo vacío sigue al final aunque el orden sea descendente
            llenos = [p for p in piezas if clave_natural(p.valor)[0] == 0]
            vacios = [p for p in piezas if clave_natural(p.valor)[0] == 1]
            llenos.sort(key=lambda p: clave_natural(p.valor), reverse=True)
            return [p.clave for p in llenos + vacios]
    elif modo == DISTANCIA:
        ox, oy = origen if origen is not None else (
            sum(p.cx for p in piezas) / len(piezas), max(p.cy for p in piezas))
        salida = [p.clave for p in sorted(piezas, key=lambda p: math.hypot(p.cx - ox, p.cy - oy))]
    elif modo == OESTE_ESTE:
        # columnas: se giran 90° para reusar las filas, y luego de arriba abajo
        filas = _filas(piezas, angulo - 90.0)
        salida = []
        for fila in reversed(filas):
            fila.sort(key=lambda t: t[0])
            salida.extend(p.clave for _x, _y, p in fila)
    else:
        filas = _filas(piezas, angulo)
        salida = []
        for i, fila in enumerate(filas):
            fila.sort(key=lambda t: t[0], reverse=(modo == SERPENTINA and i % 2 == 1))
            salida.extend(p.clave for _x, _y, p in fila)
    if descendente and modo != CAMPO:
        salida.reverse()
    return salida


def nombres(n: int, prefijo: str = "S", inicio: int = 1, ceros: bool = True) -> List[str]:
    """S01…S12: con ceros a la izquierda se ordenan bien también como texto."""
    ultimo = inicio + n - 1
    ancho = len(str(ultimo)) if ceros else 0
    return [f"{prefijo}{str(i).zfill(ancho)}" for i in range(inicio, inicio + n)]


def en_orden_consecutivo(caudales: Sequence[float], caudal_max: float = 0.0,
                         turnos: int = 0) -> List[List[int]]:
    """Turnos de subunidades **seguidas**: los índices de cada turno.

    Con `caudal_max` salen los menos turnos posibles (llenando cada uno hasta
    que la siguiente subunidad ya no cabe) y, con ese número, se reparten parejos.
    Con `turnos` fijos se parte la lista en ese
    número de tramos seguidos de modo que el turno más cargado sea el menor
    posible (partición lineal, programación dinámica exacta).
    """
    n = len(caudales)
    if n == 0:
        return []
    q = [max(0.0, float(c)) for c in caudales]
    if turnos and turnos > 0:
        k = min(int(turnos), n)
        pref = [0.0]
        for c in q:
            pref.append(pref[-1] + c)
        inf = float("inf")
        coste = [[inf] * (n + 1) for _ in range(k + 1)]
        corte = [[0] * (n + 1) for _ in range(k + 1)]
        coste[0][0] = 0.0
        for j in range(1, k + 1):
            for i in range(1, n + 1):
                for m in range(j - 1, i):
                    valor = max(coste[j - 1][m], pref[i] - pref[m])
                    if valor < coste[j][i] - 1e-12:
                        coste[j][i], corte[j][i] = valor, m
        grupos, i = [], n
        for j in range(k, 0, -1):
            m = corte[j][i]
            grupos.append(list(range(m, i)))
            i = m
        return list(reversed(grupos))
    # llenar de corrido da el menor número de turnos posible; con ese número
    # se reparte de nuevo para que los turnos queden parejos
    grupos: List[List[int]] = [[]]
    carga = 0.0
    for i, c in enumerate(q):
        if grupos[-1] and caudal_max > 0 and carga + c > caudal_max + 1e-9:
            grupos.append([])
            carga = 0.0
        grupos[-1].append(i)
        carga += c
    if len(grupos) > 1:
        return en_orden_consecutivo(q, 0.0, len(grupos))
    return grupos
