"""Todos los turnos de riego en un solo .INP, como simulación de período extendido.

EPANET no sabe de turnos: calcula la red con las demandas que trae el archivo.
Para que respete la programación, cada turno lleva un **patrón** que vale 1
mientras riega y 0 el resto de la jornada, y cada consumo lleva el patrón de su
turno. Una sola corrida de período extendido recorre la jornada entera: a cada
hora se ve la red del turno que toca.

* El reloj empieza a la hora de inicio de la programación (`Start ClockTime`)
  y dura hasta que termina el último turno, días del ciclo incluidos.
* El paso del patrón es el mayor que cae justo en todos los cambios de turno
  (en la uva, 3:21, un paso por turno), redondeados al minuto. Con tanques, el
  paso hidráulico baja a 15 minutos o menos para seguir su nivel.
* Un nodo que junta caudal de dos turnos (dos subunidades que comparten
  hidrante, al exportar solo la matriz) lleva una demanda por turno en
  `[DEMANDS]`, cada una con su patrón.
* Los emisores que el .INP escribe en `[EMITTERS]` (goteros que no compensan,
  con el modelo de emisor) no aceptan patrón: su subunidad se abre y se cierra
  con `[CONTROLS]` sobre el tramo por el que le llega el agua.

Puro Python: no importa nada de QGIS.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import reduce
from typing import Dict, List, Optional, Set, Tuple

from .red import ModoEmisor, TipoNodo, TipoValvula

#: los turnos se redondean al minuto
PASO_MIN = 1
#: con tanques, el paso hidráulico no pasa de esto (min)
PASO_TANQUES = 15


@dataclass
class ProgramaEPS:
    """Lo que el .INP necesita para correr los turnos de la jornada."""

    inicio_h: float = 0.0                     # hora de reloj del instante 0
    duracion_min: int = 0
    paso_patron_min: int = 1
    paso_hidraulico_min: int = 1
    #: patrón -> multiplicadores, uno por paso
    patrones: Dict[str, List[float]] = field(default_factory=dict)
    #: nodo -> [(caudal en L/s, patrón o "" si riega siempre)]
    demandas: Dict[str, List[Tuple[float, str]]] = field(default_factory=dict)
    #: (tramo, "abrir" o "cerrar", minuto)
    controles: List[Tuple[str, str, int]] = field(default_factory=list)
    #: turno -> (minuto de inicio, minuto de fin), para el título y los avisos
    horario: Dict[int, Tuple[int, int]] = field(default_factory=dict)
    avisos: List[str] = field(default_factory=list)
    #: lo que va en `Duration`: hasta el último instante con riego (al final de
    #: la jornada la red queda sin consumo y EPANET no converge)
    duracion_calculo_min: int = 0


def nombre_patron(numero: int) -> str:
    return f"TURNO{numero}"


def hhmm(minutos: float) -> str:
    m = int(round(minutos))
    return f"{m // 60}:{m % 60:02d}"


def _lleva_emitter(nodo, modo) -> bool:
    return (modo == ModoEmisor.EMISOR_PRESION and nodo.tipo == TipoNodo.EMISOR
            and nodo.emisor is not None and not nodo.emisor.autocompensante)


def _demanda_ls(nodo, modo) -> float:
    """Lo que el .INP escribe como demanda del nodo (sin patrón), L/s."""
    if nodo.tipo == TipoNodo.EMISOR and nodo.emisor is not None:
        return 0.0 if _lleva_emitter(nodo, modo) else nodo.emisor.q_nom_m3s * 1000.0
    return (nodo.demanda_m3s or 0.0) * 1000.0


def _horario(plan) -> Dict[int, Tuple[int, int]]:
    """turno -> (inicio, fin) en minutos desde el inicio de la programación.

    Se redondea la duración de cada turno al minuto, no cada hora por separado,
    y un turno que empieza justo cuando acaba el anterior empieza en el mismo
    minuto: así cuatro turnos de 201.2 min caen en 0, 201, 402, 603 y 804, el
    paso del patrón puede ser 201 min y no 1 (con 805 pasos de cálculo)."""
    base = float(plan.hora_inicio or 0.0)
    salida = {}
    previo: Optional[Tuple[float, int]] = None          # (fin en horas, fin en minutos)
    for t in sorted(plan.turnos, key=lambda x: (x.dia or 1, x.inicio_h, x.numero)):
        ini = (max(1, int(t.dia or 1)) - 1) * 24.0 + float(t.inicio_h) - base
        fin = (max(1, int(t.dia or 1)) - 1) * 24.0 + float(t.fin_h) - base
        if fin < ini:                       # pasa la medianoche
            fin += 24.0
        if previo is not None and abs(ini - previo[0]) < 1e-6:
            m_ini = previo[1]
        else:
            m_ini = int(round(ini * 60))
        m_fin = m_ini + int(round((fin - ini) * 60))
        salida[t.numero] = (m_ini, m_fin)
        previo = (fin, m_fin)
    return salida


def programa(red, plan, mapa: Dict[str, str],
             absorbidos: Optional[Dict[str, List[Tuple[str, float]]]] = None) -> ProgramaEPS:
    """El programa de la jornada para `red` (entera o reducida con `inp_niveles`).

    `mapa`: nodo -> unidad del plan (el de los turnos, sobre la red entera).
    `absorbidos`: en una red reducida, nodo -> [(nodo original, caudal m³/s)]
    que se concentraron en él (`inp_niveles.reducir` lo deja en la red).
    """
    prog = ProgramaEPS(inicio_h=float(plan.hora_inicio or 0.0))
    if plan is None or not plan.turnos:
        prog.avisos.append("No hay turnos: el .INP sale sin patrones.")
        return prog
    asignacion = plan.asignacion()
    absorbidos = absorbidos if absorbidos is not None else getattr(red, "absorbidos", {}) or {}
    modo = red.parametros.modo_emisor

    def turno_de(nid) -> int:
        return asignacion.get(mapa.get(nid, ""), 0)

    horario = _horario(plan)
    prog.horario = horario
    marcas = sorted({m for par in horario.values() for m in par} | {0})
    prog.duracion_min = max(m for par in horario.values() for m in par)
    paso = reduce(math.gcd, [m for m in marcas if m > 0], 0) or PASO_MIN
    paso = max(PASO_MIN, paso)
    prog.paso_patron_min = paso
    if red.tanques():
        prog.paso_hidraulico_min = max(d for d in range(1, min(paso, PASO_TANQUES) + 1)
                                       if paso % d == 0)
    else:
        prog.paso_hidraulico_min = paso
    pasos = max(1, prog.duracion_min // paso)
    for numero, (ini, fin) in sorted(horario.items()):
        # un paso más en cero: al final de la simulación el patrón volvería a
        # empezar y el turno 1 aparecería regando en el último informe
        prog.patrones[nombre_patron(numero)] = [
            1.0 if ini <= k * paso < fin else 0.0 for k in range(pasos)] + [0.0]

    # Sin ningún turno regando la red queda sin consumo: con la bomba en
    # marcha y las reductoras, EPANET no converge («Balanced after 501 trials»,
    # «Pump cannot deliver head»). En las horas muertas (cambios de turno) se
    # para la bomba, y el cálculo termina en el último instante con riego.
    muertos = [k for k in range(pasos)
               if not any(ini <= k * paso < fin for ini, fin in horario.values())]
    tramos_bomba = [t.id for t in red.bombas()]
    if muertos and tramos_bomba:
        tramos_inicio = []
        k0 = None
        for k in range(pasos + 1):
            muerto = k in muertos
            if muerto and k0 is None:
                k0 = k
            elif not muerto and k0 is not None:
                tramos_inicio.append((k0 * paso, k * paso))
                k0 = None
        for a, b in tramos_inicio:
            for tid in tramos_bomba:
                prog.controles.append((tid, "cerrar", a))
                prog.controles.append((tid, "abrir", b))
        prog.avisos.append(
            f"En {len(tramos_inicio)} intervalo(s) sin riego la bomba se para con [CONTROLS]: "
            "sin consumo EPANET no puede equilibrar la bomba con las reductoras.")
    prog.duracion_calculo_min = max(0, prog.duracion_min - prog.paso_hidraulico_min)

    # demandas por turno
    sin_turno = 0
    for nid, n in red.nodos.items():
        if nid in absorbidos:
            por_turno: Dict[int, float] = {}
            for orig, q in absorbidos[nid]:
                por_turno[turno_de(orig)] = por_turno.get(turno_de(orig), 0.0) + q * 1000.0
            # lo que el nodo pedía por sí mismo (un hidrante con demanda escrita)
            propio = _demanda_ls(n, modo) - sum(por_turno.values())
            if propio > 1e-9:
                por_turno[turno_de(nid)] = por_turno.get(turno_de(nid), 0.0) + propio
        else:
            q = _demanda_ls(n, modo)
            if q <= 0:
                continue
            por_turno = {turno_de(nid): q}
        lista = []
        for numero, q in sorted(por_turno.items()):
            if q <= 0:
                continue
            if numero and nombre_patron(numero) in prog.patrones:
                lista.append((q, nombre_patron(numero)))
            else:
                lista.append((q, ""))
                sin_turno += 1
        if lista:
            prog.demandas[nid] = lista

    # emisores sin patrón posible: se abre y se cierra la entrada de su unidad
    con_emitter: Dict[int, Set[str]] = {}
    for nid, n in red.nodos.items():
        if _lleva_emitter(n, modo):
            numero = turno_de(nid)
            if numero:
                con_emitter.setdefault(numero, set()).add(mapa.get(nid, ""))
    if con_emitter:
        de_unidad: Dict[str, Set[str]] = {}
        for nid in red.nodos:
            u = mapa.get(nid)
            if u:
                de_unidad.setdefault(u, set()).add(nid)
        cerrados = 0
        for numero, unidades in sorted(con_emitter.items()):
            ini, fin = horario.get(numero, (0, 0))
            for u in sorted(unidades):
                nodos = de_unidad.get(u, set())
                entradas = [t for t in red.tramos.values()
                            if t.nodo_fin in nodos and t.nodo_ini not in nodos]
                for t in entradas:
                    if ini > 0:
                        prog.controles.append((t.id, "cerrar", 0))
                    prog.controles.append((t.id, "abrir", ini))
                    if fin < prog.duracion_min:
                        prog.controles.append((t.id, "cerrar", fin))
                    cerrados += 1
        prog.avisos.append(
            f"Los goteros que no compensan van en [EMITTERS], que no admite patrón: "
            f"{cerrados} entrada(s) de subunidad se abren y se cierran con [CONTROLS]. "
            "Mientras están cerradas EPANET avisa de nudos desconectados; es lo esperado.")

    inicio_txt = hhmm(prog.inicio_h * 60)
    prog.avisos.insert(0, (
        f"Período extendido: {len(horario)} turnos desde las {inicio_txt}, "
        f"{hhmm(prog.duracion_min)} h de simulación con paso de {hhmm(paso)}. En EPANET, "
        "elija la hora en la barra de tiempo para ver la red de cada turno."))
    redondeo = [abs(float(t.duracion_h) * 60 - (horario[t.numero][1] - horario[t.numero][0]))
                for t in plan.turnos if t.numero in horario]
    if redondeo and max(redondeo) > 0.01:
        prog.avisos.append(
            "Los inicios y fines de turno se redondearon al minuto "
            f"(hasta {max(redondeo):.1f} min de diferencia con la programación).")
    if sin_turno:
        prog.avisos.append(
            f"{sin_turno} consumo(s) sin turno asignado: van sin patrón y consumen toda la "
            "jornada.")
    return prog


def lineas_patrones(prog: ProgramaEPS, por_linea: int = 8) -> List[str]:
    salida = [";ID              Multipliers"]
    for pid, valores in prog.patrones.items():
        for i in range(0, len(valores), por_linea):
            trozo = " ".join(f"{v:g}" for v in valores[i:i + por_linea])
            salida.append(f" {pid:<15} {trozo}")
    return salida


def lineas_controles(prog: ProgramaEPS, red, fmt) -> List[str]:
    """[CONTROLS] con la acción que entiende EPANET para cada tipo de tramo."""
    salida = []
    for tid, accion, minuto in prog.controles:
        t = red.tramos.get(tid)
        if t is None:
            continue
        cuando = f"AT TIME {hhmm(minuto)}"
        if accion == "cerrar":
            salida.append(f" LINK {tid} CLOSED {cuando}")
        elif t.es_valvula and t.valvula not in (None, TipoValvula.GPV, TipoValvula.PCV):
            # abrir una reductora con OPEN la deja sin regular: vuelve a su consigna
            salida.append(f" LINK {tid} {fmt(t.consigna, 4)} {cuando}")
        else:
            salida.append(f" LINK {tid} OPEN {cuando}")
    return salida
