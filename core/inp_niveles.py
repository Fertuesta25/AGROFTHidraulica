"""Qué parte de la red va al .INP: entera, hasta los portalaterales o solo la matriz.

Una red de goteo dibujada entera tiene miles de nodos (la uva de 48 ha, más de
5 500): para revisarla en EPANET, o para pasarla a otro programa, muchas veces
basta con lo de arriba. Este módulo arma una copia reducida de la red, sin
tocar la original:

* **Red completa**: tal cual, con laterales y emisores.
* **Hasta los portalaterales** (con las terciarias): cada lateral se quita y su
  caudal queda como consumo en el nodo del portalateral donde arranca.
* **Solo la matriz**: cada subunidad se quita entera (portalateral y laterales)
  y su caudal queda como consumo en la salida de su válvula, que se conserva
  con su consigna.

El caudal que se concentra es el calculado si la red ya se calculó (lo que de
verdad entrega cada emisor con su presión) o, si no, el nominal del emisor.
Puro Python: no importa nada de QGIS.
"""

from __future__ import annotations

import copy
from typing import Dict, List, Optional, Set, Tuple

from . import subunidades as su_mod
from .red import TipoNodo

COMPLETA = "completa"
PORTALATERALES = "portalaterales"
MATRIZ = "matriz"

NIVELES = (
    (COMPLETA, "Red completa, con laterales y emisores"),
    (PORTALATERALES, "Hasta los portalaterales: cada lateral, como consumo en su entrada"),
    (MATRIZ, "Solo la matriz: cada subunidad, como consumo en la salida de su válvula"),
)


def _caudal(nodo, calculado: bool) -> float:
    """m³/s que pide el nodo: el calculado si lo hay y se quiere; si no, el nominal."""
    if calculado and nodo.es_consumo and nodo.caudal_emitido_m3s is not None:
        return max(0.0, nodo.caudal_emitido_m3s)
    try:
        return max(0.0, nodo.caudal_nominal_m3s or 0.0)
    except (AttributeError, TypeError):
        return 0.0


def _copiar(red, quitar_nodos: Set[str], quitar_tramos: Set[str]):
    """Copia superficial de la red sin esos nodos y tramos (la original no cambia)."""
    from .turnos import _copia_nodo, _copia_tramo

    nueva = copy.copy(red)
    nueva.parametros = copy.deepcopy(red.parametros)
    nueva.nodos = {nid: _copia_nodo(n) for nid, n in red.nodos.items() if nid not in quitar_nodos}
    nueva.tramos = {tid: _copia_tramo(t) for tid, t in red.tramos.items()
                    if tid not in quitar_tramos
                    and t.nodo_ini not in quitar_nodos and t.nodo_fin not in quitar_nodos}
    return nueva


def _concentrar(nodo, extra_m3s: float, calculado: bool) -> float:
    """Suma `extra_m3s` a la demanda del nodo. Un emisor pasa a ser un nudo con
    demanda fija (su propio caudal incluido): el .INP no tiene cómo mezclar las dos.
    Devuelve el caudal propio del emisor que se sumó (0 si no lo era)."""
    propio = 0.0
    if nodo.tipo == TipoNodo.EMISOR:
        propio = _caudal(nodo, calculado)
        extra_m3s += propio
        nodo.tipo = TipoNodo.UNION
        nodo.emisor = None
        nodo.demanda_m3s = 0.0
    nodo.demanda_m3s = (nodo.demanda_m3s or 0.0) + extra_m3s
    return propio


def reducir(red, nivel: str = COMPLETA, calculado: bool = True) -> Tuple[object, List[str]]:
    """(red para el .INP, avisos). Con `COMPLETA` devuelve la misma red."""
    if nivel not in (PORTALATERALES, MATRIZ):
        return red, []
    hay_calculo = calculado and any(
        n.caudal_emitido_m3s is not None for n in red.nodos.values() if n.es_consumo)
    subunidades = su_mod.identificar(red)
    if not subunidades:
        return red, ["La red no tiene subunidades (portalaterales con laterales): el .INP "
                     "sale con la red completa."]

    quitar_n: Set[str] = set()
    quitar_t: Set[str] = set()
    consumos: Dict[str, float] = {}
    #: nodo que queda -> [(nodo quitado, caudal m³/s)]: para repartir por turnos
    absorbidos: Dict[str, List[Tuple[str, float]]] = {}
    n_laterales = 0
    for su in subunidades:
        if nivel == MATRIZ:
            nodos = [n for n in su.nodos if n != su.cabecera]
            lista = [(n, _caudal(red.nodos[n], hay_calculo)) for n in nodos]
            absorbidos.setdefault(su.cabecera, []).extend(lista)
            consumos[su.cabecera] = consumos.get(su.cabecera, 0.0) + sum(q for _n, q in lista)
            quitar_n.update(nodos)
            quitar_t.update(su.tramos)
            quitar_t.update(t for lat in su.laterales for t in lat.tramos)
        else:
            for lat in su.laterales:
                n_laterales += 1
                lista = [(n, _caudal(red.nodos[n], hay_calculo)) for n in lat.nodos]
                absorbidos.setdefault(lat.entrada, []).extend(lista)
                consumos[lat.entrada] = consumos.get(lat.entrada, 0.0) + sum(q for _n, q in lista)
                quitar_n.update(lat.nodos)
                quitar_t.update(lat.tramos)

    nueva = _copiar(red, quitar_n, quitar_t)
    for nid, q in consumos.items():
        if nid in nueva.nodos:
            propio = _concentrar(nueva.nodos[nid], q, hay_calculo)
            if propio > 0:
                absorbidos[nid].append((nid, propio))
    nueva.absorbidos = absorbidos
    # sin emisores que dependan de la presión, la demanda concentrada es fija
    nueva.limpiar_resultados()

    total = sum(consumos.values()) * 1000.0
    origen = ("el caudal calculado de cada emisor" if hay_calculo else
              "el caudal nominal de cada emisor (la red no está calculada)")
    if nivel == MATRIZ:
        texto = (f"Solo la matriz: {len(subunidades)} subunidad(es) quedan como consumo en la "
                 f"salida de su válvula, {total:.2f} L/s en total, con {origen}.")
    else:
        texto = (f"Hasta los portalaterales: {n_laterales} lateral(es) quedan como consumo en "
                 f"su entrada, {total:.2f} L/s en total, con {origen}.")
    avisos = [texto,
              f"El .INP tiene {len(nueva.nodos)} nodos y {len(nueva.tramos)} tramos "
              f"(la red completa, {len(red.nodos)} y {len(red.tramos)}).",
              "Los consumos concentrados son demandas fijas: EPANET no ve cómo cambian con la "
              "presión. Para revisar emisores y uniformidad, exporte la red completa."]
    return nueva, avisos


def etiqueta(nivel: str) -> str:
    return dict(NIVELES).get(nivel, nivel)


def nivel_valido(nivel: Optional[str]) -> str:
    return nivel if nivel in dict(NIVELES) else COMPLETA
