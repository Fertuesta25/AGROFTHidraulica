"""Cuándo un nodo encima de otra tubería es una conexión que falta y cuándo
dos tuberías van juntas por la misma zanja.

Puro Python: lo usan la verificación (que avisa) y «Sanear topología» (que
parte la tubería en el nodo). Las dos tienen que estar de acuerdo: si el
saneado partiera la matriz en cada unión del portalateral que va a su lado,
uniría las dos tuberías en cada lateral, que es justo lo que no son.

Una matriz y un portalateral pueden ir por la misma zanja, y los laterales de
la subunidad vecina pueden acabar en la línea de ese portalateral. En el mapa
quedan encima; en el campo no se tocan. Lo que sí es una conexión que falta:

* un nodo suelto, sin tubería, sobre una tubería;
* un hidrante, una válvula o una fuente sobre una tubería;
* sobre la conducción (matriz, secundaria, impulsión), la cabecera de un
  portalateral o el extremo de otra tubería de conducción que llega de
  través;
* sobre un portalateral, el arranque de un lateral o de otro portalateral.

No es conexión un emisor (ni el final de un lateral), un nodo de paso de un
portalateral o de un lateral, ni un nodo cuyas tuberías van todas a lo largo de
la que tiene debajo (paralelas: la misma zanja).
"""

from __future__ import annotations

import math
from typing import Optional, Sequence, Tuple

CONDUCCION = {"matriz", "secundaria", "impulsion", "bomba", "valvula"}
NODOS_DE_CONEXION = {"hidrante", "valvula", "fuente", "reservorio", "bombeo", "tanque"}
#: grados: una tubería que se aparta menos que esto de la de abajo va a su lado
ANGULO_PARALELO = 10.0

#: (tipo del tramo, "ini" | "fin", dirección en grados desde el nodo o None)
TramoDelNodo = Tuple[str, str, Optional[float]]


def _diferencia(a: float, b: float) -> float:
    """Ángulo entre dos rectas (no direcciones): 0 a 90 grados."""
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def paralelo(tramos: Sequence[TramoDelNodo], rumbo_abajo: Optional[float]) -> bool:
    """Si todas las tuberías del nodo van a lo largo de la de abajo."""
    if rumbo_abajo is None or not tramos:
        return False
    rumbos = [r for _t, _rol, r in tramos]
    if any(r is None for r in rumbos):
        return False
    return all(_diferencia(r, rumbo_abajo) <= ANGULO_PARALELO for r in rumbos)


def falta_conexion(tipo_abajo: str, tipo_nodo: str, tramos: Sequence[TramoDelNodo],
                   rumbo_abajo: Optional[float] = None) -> bool:
    """Si el nodo, encima de una tubería de tipo `tipo_abajo` sin partir, es
    una conexión que falta (True) o una tubería que pasa al lado (False)."""
    tipo_abajo, tipo_nodo = str(tipo_abajo), str(tipo_nodo)
    if not tramos:
        return True
    if tipo_nodo in NODOS_DE_CONEXION:
        return True
    if tipo_nodo == "emisor":
        return False
    if paralelo(tramos, rumbo_abajo):
        return False
    tipos = {(t, rol) for t, rol, _r in tramos}

    def arranca(tipo: str) -> bool:
        return (tipo, "ini") in tipos and (tipo, "fin") not in tipos

    if tipo_abajo in CONDUCCION:
        if any(t in CONDUCCION for t, _rol in tipos):
            return True
        return arranca("portalateral")
    if tipo_abajo == "portalateral":
        if any(t == "portalateral" for t, _rol in tipos):
            return arranca("portalateral")
        return arranca("lateral")
    return False


def rumbo(desde: Tuple[float, float], hacia: Tuple[float, float]) -> Optional[float]:
    dx, dy = hacia[0] - desde[0], hacia[1] - desde[1]
    if math.hypot(dx, dy) < 1e-9:
        return None
    return math.degrees(math.atan2(dy, dx)) % 180.0
