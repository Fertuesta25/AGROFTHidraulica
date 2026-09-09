"""Turnos de riego por sectores. Puro Python, sin QGIS.

Una red de riego casi nunca riega entera a la vez: no habría caudal para
tanto. Se parte en turnos —grupos de sectores que sí riegan juntos— y se
riegan uno detrás de otro dentro de la jornada. De ahí salen dos cosas que
mandan en todo el proyecto:

* el **caudal de diseño**, que ya no es el de toda la superficie sino el del
  turno más exigente: es lo que se le pide a la bomba y lo que dimensiona la
  matriz;
* el **horario**, que dice si el riego cabe en las horas disponibles.

Este módulo hace tres cosas separadas, y las hace por separado a propósito:

1. **repartir** los sectores en turnos que no se pasen del caudal disponible
   (`repartir`);
2. **programar** los turnos en el reloj (`programar`);
3. **recortar** la red a los sectores de un turno para poder calcularla
   (`nodos_exclusivos` y `podar`).

El tercero es el que tiene miga. Para cerrar un sector no basta con mirar qué
nodos caen dentro de su polígono: por un sector puede cruzar la matriz que
alimenta a los demás, y cerrarla dejaría medio proyecto sin agua. La regla que
se usa aquí es topológica y no geométrica: **un nodo pertenece en exclusiva a
un sector si todos los emisores que cuelgan de él son de ese sector**. Así la
matriz que cruza queda fuera (aguas abajo tiene emisores de varios sectores) y
el ramal que entra al sector queda dentro. Un sector alimentado por dos ramales
distintos sale bien igual, porque la regla no supone que haya una sola entrada.

Referencias del reparto: el problema es el clásico de *bin packing* con
capacidad —Johnson (1974) para la cota de «primer ajuste decreciente»— seguido
de un equilibrado por búsqueda local. No se busca el óptimo (es NP-duro), sino
un reparto bueno, reproducible y explicable.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

#: Marca del emisor que no cae en ningún sector. No es un sector: es la razón
#: por la que la tubería que lo alimenta no se puede cerrar en ningún turno.
SIN_SECTOR = ""

#: Holgura relativa al comparar caudales contra la capacidad. Sin ella, un
#: sector de 10.000000001 L/s no cabría en un turno de 10 L/s.
EPS = 1e-9

#: Tope de vueltas de la búsqueda local. Con decenas de sectores se para sola
#: mucho antes; el tope es para que nunca se quede girando.
VUELTAS_EQUILIBRADO = 200


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------


@dataclass
class SectorRiego:
    """Un sector de riego visto desde el reparto de turnos."""

    id: str
    nombre: str = ""
    area_ha: float = 0.0
    caudal_ls: float = 0.0            # el que pide mientras riega
    tiempo_h: float = 0.0             # duración de la aplicación
    emisores: List[str] = field(default_factory=list)   # ids de nodo
    turno: int = 0                    # 0 = sin asignar

    @property
    def etiqueta(self) -> str:
        return self.nombre or self.id


@dataclass
class Turno:
    """Un grupo de sectores que riegan a la vez, ya colocado en el reloj."""

    numero: int
    sectores: List[str] = field(default_factory=list)
    caudal_ls: float = 0.0
    area_ha: float = 0.0
    duracion_h: float = 0.0
    inicio_h: float = 0.0
    fin_h: float = 0.0

    @property
    def nombre(self) -> str:
        return f"T{self.numero}"


@dataclass
class Plan:
    """El reparto completo: turnos, horario y lo que hay que advertir."""

    turnos: List[Turno] = field(default_factory=list)
    sectores: List[SectorRiego] = field(default_factory=list)
    caudal_max: float = 0.0
    jornada: float = 0.0
    hora_inicio: float = 0.0
    tiempo_cambio: float = 0.0
    horas_ocupadas: float = 0.0
    emisores_sin_sector: List[str] = field(default_factory=list)
    alertas: List[str] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.alertas

    @property
    def caudal_de_diseno(self) -> float:
        """El del turno más exigente: es el que dimensiona bomba y matriz."""
        return max((t.caudal_ls for t in self.turnos), default=0.0)

    @property
    def caudal_sin_turnos(self) -> float:
        """El que haría falta si todo regara a la vez. Solo para comparar."""
        return sum(s.caudal_ls for s in self.sectores)

    def turno_de(self, id_sector: str) -> int:
        for t in self.turnos:
            if id_sector in t.sectores:
                return t.numero
        return 0

    def asignacion(self) -> Dict[str, int]:
        """sector -> número de turno. Lo que se escribe en la capa."""
        return {s: t.numero for t in self.turnos for s in t.sectores}

    def filas(self) -> List[Tuple[str, str, str, str, str, str]]:
        """(turno, sectores, área, caudal, duración, horario) para la tabla."""
        nombres = {s.id: s.etiqueta for s in self.sectores}
        salida = []
        for t in self.turnos:
            salida.append(
                (
                    t.nombre,
                    ", ".join(nombres.get(s, s) for s in t.sectores),
                    f"{t.area_ha:.2f}",
                    f"{t.caudal_ls:.2f}",
                    f"{t.duracion_h:.2f}",
                    f"{formato_hora(t.inicio_h)} – {formato_hora(t.fin_h)}",
                )
            )
        return salida

    def resumen(self) -> str:
        return (
            f"{len(self.turnos)} turno(s) · "
            f"{self.caudal_de_diseno:.2f} L/s en el más exigente · "
            f"{self.horas_ocupadas:.2f} h de las {self.jornada:.0f} de jornada"
        )


# ---------------------------------------------------------------------------
# El reloj
# ---------------------------------------------------------------------------


def formato_hora(horas: float) -> str:
    """Horas decimales a «hh:mm», con «+1 d» si pasa de la medianoche.

    Se redondea al minuto antes de partir en horas y minutos: si no, 7.999 h
    saldría como «07:59» y 8.0 como «08:00», que para el usuario es la misma
    hora escrita de dos maneras.
    """
    if horas is None:
        return ""
    minutos = int(round(float(horas) * 60.0))
    dias, resto = divmod(minutos, 24 * 60)
    hh, mm = divmod(resto, 60)
    sufijo = f" +{dias} d" if dias else ""
    return f"{hh:02d}:{mm:02d}{sufijo}"


def programar(
    turnos: Sequence[Turno],
    hora_inicio: float = 5.0,
    tiempo_cambio: float = 0.0,
) -> float:
    """Coloca los turnos en el reloj, uno detrás de otro. Devuelve las horas.

    Entre un turno y el siguiente se deja `tiempo_cambio` —lo que se tarda en
    cambiar de postura o en maniobrar las válvulas—; después del último no,
    porque ese cambio ya es el de la jornada siguiente.
    """
    reloj = float(hora_inicio)
    ocupadas = 0.0
    for i, t in enumerate(turnos):
        t.inicio_h = reloj
        t.fin_h = reloj + t.duracion_h
        ocupadas += t.duracion_h
        reloj = t.fin_h
        if i < len(turnos) - 1:
            reloj += tiempo_cambio
            ocupadas += tiempo_cambio
    return ocupadas


# ---------------------------------------------------------------------------
# El reparto
# ---------------------------------------------------------------------------


def turnos_minimos(caudales: Sequence[float], caudal_max: float) -> int:
    """Cota inferior del número de turnos: ni el mejor reparto baja de aquí.

    Son dos cotas sumadas, no dos cotas comparadas. Los sectores que ya de por
    sí no caben se llevan un turno cada uno, y el resto se reparte con la cota
    del caudal total. Sumarlas importa: dos sectores de 15 L/s con 10
    disponibles necesitan **dos** turnos, no los tres que saldrían de dividir
    30 entre 10, porque juntarlos no es una opción y su exceso no se puede
    rellenar con nadie.
    """
    if caudal_max <= 0:
        return 1
    grandes = [q for q in caudales if q > caudal_max + EPS]
    resto = [max(0.0, q) for q in caudales if q <= caudal_max + EPS]
    total = sum(resto)
    por_total = math.ceil(total / caudal_max - EPS) if total > 0 else 0
    return max(1, len(grandes) + por_total)


def _primer_ajuste(orden: Sequence[str], q: Dict[str, float], bolsas: int,
                   capacidad: float) -> Optional[List[List[str]]]:
    """Primer ajuste decreciente. None si no caben en ese número de bolsas."""
    if capacidad <= 0:
        return None
    salida: List[List[str]] = [[] for _ in range(bolsas)]
    cargas = [0.0] * bolsas
    for s in orden:
        for i in range(bolsas):
            if cargas[i] + q[s] <= capacidad + EPS:
                salida[i].append(s)
                cargas[i] += q[s]
                break
        else:
            return None
    return salida


def _menos_cargada(orden: Sequence[str], q: Dict[str, float],
                   bolsas: int) -> List[List[str]]:
    """Cada sector a la bolsa que menos lleva («LPT», Graham 1969).

    Reparte siempre, sin mirar la capacidad, y da un punto de partida mucho
    mejor que el primer ajuste cuando lo que se busca es igualar: el primer
    ajuste llena una bolsa antes de empezar la siguiente, y eso deja la última
    a medias.
    """
    salida: List[List[str]] = [[] for _ in range(max(1, bolsas))]
    cargas = [0.0] * len(salida)
    for s in orden:
        i = min(range(len(salida)), key=lambda k: (cargas[k], k))
        salida[i].append(s)
        cargas[i] += q[s]
    return salida


def _coste(cargas: Sequence[float]) -> float:
    """Suma de cuadrados: baja a la vez el máximo y la dispersión.

    Minimizar solo el máximo deja empates por todas partes —muchos repartos
    distintos con el mismo pico— y la búsqueda se queda parada en el primero.
    La suma de cuadrados los rompe: entre dos repartos con el mismo turno
    mayor, prefiere el que reparte mejor el resto.
    """
    return sum(c * c for c in cargas)


def _equilibrar(
    bolsas: List[List[str]],
    q: Dict[str, float],
    capacidad: float,
    vueltas: int = VUELTAS_EQUILIBRADO,
) -> List[List[str]]:
    """Búsqueda local: mover y permutar sectores mientras el reparto mejore.

    Es determinista de principio a fin —se recorre siempre en el mismo orden y
    los empates los gana el primero— porque un reparto que cambia de una
    ejecución a otra sin que cambien los datos es imposible de defender ante
    quien revisa el proyecto.
    """
    if len(bolsas) < 2:
        return bolsas
    for _ in range(vueltas):
        cargas = [sum(q[s] for s in b) for b in bolsas]
        base = _coste(cargas)
        mejor = None  # (delta, acción)

        for i, bi in enumerate(bolsas):
            if len(bi) <= 1:
                continue  # vaciar una bolsa cambiaría el número de turnos
            for s in bi:
                for j in range(len(bolsas)):
                    if i == j:
                        continue
                    if capacidad > 0 and cargas[j] + q[s] > capacidad + EPS:
                        continue
                    nuevas = list(cargas)
                    nuevas[i] -= q[s]
                    nuevas[j] += q[s]
                    delta = _coste(nuevas) - base
                    if delta < -EPS and (mejor is None or delta < mejor[0]):
                        mejor = (delta, ("mover", i, j, s))

        for i in range(len(bolsas)):
            for j in range(i + 1, len(bolsas)):
                for a in bolsas[i]:
                    for b in bolsas[j]:
                        ci = cargas[i] - q[a] + q[b]
                        cj = cargas[j] - q[b] + q[a]
                        if capacidad > 0 and (ci > capacidad + EPS or cj > capacidad + EPS):
                            continue
                        nuevas = list(cargas)
                        nuevas[i], nuevas[j] = ci, cj
                        delta = _coste(nuevas) - base
                        if delta < -EPS and (mejor is None or delta < mejor[0]):
                            mejor = (delta, ("permutar", i, j, a, b))

        if mejor is None:
            break
        accion = mejor[1]
        if accion[0] == "mover":
            _, i, j, s = accion
            bolsas[i].remove(s)
            bolsas[j].append(s)
        else:
            _, i, j, a, b = accion
            bolsas[i].remove(a)
            bolsas[j].remove(b)
            bolsas[i].append(b)
            bolsas[j].append(a)
    return bolsas


def _mejor_reparto(
    orden: Sequence[str], q: Dict[str, float], bolsas: int, capacidad: float
) -> Tuple[float, List[List[str]]]:
    """El mejor reparto en ese número de bolsas, y el caudal de la peor.

    Se prueban dos arranques —primer ajuste y «a la que menos lleva»— y se
    equilibran los dos **sin tope de capacidad**, porque lo que minimiza la
    suma de cuadrados es a la vez lo que baja el pico; el tope se comprueba
    después. Hacerlo al revés es lo que hacía falta un turno de más: el primer
    ajuste no logra meter 4+4+3+3+3+3 en dos turnos de 10 —deja 4+4 y 3+3+3 y
    un 3 fuera— aunque 4+3+3 y 4+3+3 quepan de sobra.
    """
    candidatos = []
    ffd = _primer_ajuste(orden, q, bolsas, capacidad)
    if ffd is not None:
        candidatos.append(ffd)
    candidatos.append(_menos_cargada(orden, q, bolsas))

    mejor: Optional[Tuple[float, List[List[str]]]] = None
    for inicial in candidatos:
        reparto = _equilibrar(inicial, q, 0.0)
        pico = max((sum(q[s] for s in b) for b in reparto if b), default=0.0)
        if mejor is None or pico < mejor[0] - EPS:
            mejor = (pico, reparto)
    return mejor  # type: ignore[return-value]


def repartir(
    sectores: Sequence[SectorRiego],
    caudal_max: float = 0.0,
    turnos_fijos: int = 0,
) -> List[List[str]]:
    """Reparte los sectores en turnos. Devuelve la lista de listas de ids.

    Con `caudal_max` manda el caudal: salen los turnos que hagan falta para no
    pasarse. Con `turnos_fijos` manda el número y el caudal solo se equilibra.
    Si un sector solo ya se pasa del caudal disponible, se le da un turno para
    él —no hay otra— y quien avisa es `planificar`.
    """
    vivos = [s for s in sectores if s is not None]
    if not vivos:
        return []
    q = {s.id: max(0.0, float(s.caudal_ls)) for s in vivos}
    # de mayor a menor caudal; los empates, por id, para que sea reproducible
    orden = sorted(q, key=lambda s: (-q[s], s))

    if turnos_fijos > 0:
        bolsas_n = min(max(1, int(turnos_fijos)), len(orden))
        _pico, reparto = _mejor_reparto(orden, q, bolsas_n, 0.0)
    else:
        bolsas_n = turnos_minimos([q[s] for s in orden], caudal_max)
        while True:
            pico, reparto = _mejor_reparto(orden, q, bolsas_n, caudal_max)
            if caudal_max <= 0 or pico <= caudal_max + EPS:
                break
            if bolsas_n >= len(orden):
                # un sector solo se pasa del caudal: no hay reparto que valga,
                # se le da su turno y `planificar` lo advierte
                reparto = [[s] for s in orden]
                break
            bolsas_n += 1

    # dentro de cada turno y entre turnos, orden estable y legible
    reparto = [sorted(b) for b in reparto if b]
    reparto.sort(key=lambda b: (-sum(q[s] for s in b), b))
    return reparto


# ---------------------------------------------------------------------------
# El plan completo
# ---------------------------------------------------------------------------


def _duracion(grupo: Sequence[str], por_id: Dict[str, SectorRiego]) -> float:
    """Lo que dura el turno: lo que tarde el sector más lento del grupo."""
    return max((por_id[s].tiempo_h for s in grupo if s in por_id), default=0.0)


def planificar(
    sectores: Sequence[SectorRiego],
    caudal_max: float = 0.0,
    turnos_fijos: int = 0,
    jornada: float = 20.0,
    hora_inicio: float = 5.0,
    tiempo_cambio: float = 0.0,
    asignacion: Optional[Dict[str, int]] = None,
    emisores_sin_sector: Optional[Sequence[str]] = None,
) -> Plan:
    """Reparto + horario + avisos.

    `asignacion` respeta lo que el usuario haya cambiado a mano en la tabla:
    si viene, no se reparte nada, solo se calcula y se comprueba.
    """
    vivos = [s for s in sectores if s is not None]
    por_id = {s.id: s for s in vivos}
    plan = Plan(
        sectores=list(vivos),
        caudal_max=float(caudal_max),
        jornada=float(jornada),
        hora_inicio=float(hora_inicio),
        tiempo_cambio=float(tiempo_cambio),
        emisores_sin_sector=list(emisores_sin_sector or []),
    )
    if not vivos:
        plan.alertas.append("No hay sectores de riego que repartir.")
        return plan

    if asignacion:
        grupos: Dict[int, List[str]] = {}
        for s in vivos:
            numero = int(asignacion.get(s.id, 0) or 0)
            if numero <= 0:
                continue
            grupos.setdefault(numero, []).append(s.id)
        fuera = [s.etiqueta for s in vivos if int(asignacion.get(s.id, 0) or 0) <= 0]
        if fuera:
            plan.alertas.append(
                f"{len(fuera)} sector(es) sin turno asignado: {', '.join(fuera[:5])}"
                + ("…" if len(fuera) > 5 else "")
                + ". No se regarían."
            )
        reparto = [sorted(grupos[n]) for n in sorted(grupos)]
    else:
        reparto = repartir(vivos, caudal_max, turnos_fijos)

    for i, grupo in enumerate(reparto, start=1):
        plan.turnos.append(
            Turno(
                numero=i,
                sectores=list(grupo),
                caudal_ls=sum(por_id[s].caudal_ls for s in grupo if s in por_id),
                area_ha=sum(por_id[s].area_ha for s in grupo if s in por_id),
                duracion_h=_duracion(grupo, por_id),
            )
        )
    plan.horas_ocupadas = programar(plan.turnos, hora_inicio, tiempo_cambio)
    _avisos(plan, por_id)
    return plan


def _avisos(plan: Plan, por_id: Dict[str, SectorRiego]) -> None:
    """Todo lo que hay que decirle al proyectista antes de que aplique nada."""
    cap = plan.caudal_max

    if cap > 0:
        pasados = [t for t in plan.turnos if t.caudal_ls > cap + 1e-6]
        if pasados:
            peor = max(pasados, key=lambda t: t.caudal_ls)
            plan.alertas.append(
                f"{len(pasados)} turno(s) piden más caudal del disponible: el "
                f"{peor.nombre} pide {peor.caudal_ls:.2f} L/s y hay "
                f"{cap:.2f} L/s. Reparta esos sectores en más turnos."
            )
        grandes = [s for s in plan.sectores if s.caudal_ls > cap + 1e-6]
        if grandes:
            plan.alertas.append(
                "Estos sectores no caben en ningún turno ni estando solos: "
                + ", ".join(f"{s.etiqueta} ({s.caudal_ls:.2f} L/s)" for s in grandes[:5])
                + ". Hay que partirlos o subir el caudal disponible."
            )

    if plan.jornada > 0 and plan.horas_ocupadas > plan.jornada + 1e-6:
        falta = plan.horas_ocupadas - plan.jornada
        plan.alertas.append(
            f"El riego ocupa {plan.horas_ocupadas:.2f} h y la jornada son "
            f"{plan.jornada:.0f} h: faltan {falta:.2f} h. Suba el caudal "
            "disponible para hacer menos turnos, alargue la jornada o baje el "
            "tiempo de riego."
        )

    sin_caudal = [s.etiqueta for s in plan.sectores if s.caudal_ls <= 0]
    if sin_caudal:
        plan.mensajes.append(
            f"{len(sin_caudal)} sector(es) sin emisores dentro: "
            + ", ".join(sin_caudal[:5])
            + ("…" if len(sin_caudal) > 5 else "")
            + ". Cuentan área pero no caudal."
        )

    if plan.emisores_sin_sector:
        plan.mensajes.append(
            f"{len(plan.emisores_sin_sector)} emisor(es) no caen dentro de ningún "
            "sector: riegan en todos los turnos y su tubería no se puede cerrar."
        )

    caudales = [t.caudal_ls for t in plan.turnos]
    if len(caudales) > 1 and max(caudales) > 0:
        desvio = (max(caudales) - min(caudales)) / max(caudales)
        if desvio > 0.25:
            plan.mensajes.append(
                f"Los turnos están desequilibrados: entre el mayor y el menor hay "
                f"un {desvio * 100:.0f} % de caudal. La bomba trabajará en dos "
                "puntos distintos de su curva."
            )

    if plan.turnos:
        plan.mensajes.insert(
            0,
            f"Caudal de diseño {plan.caudal_de_diseno:.2f} L/s "
            f"(frente a {plan.caudal_sin_turnos:.2f} L/s si regara todo a la vez).",
        )


# ---------------------------------------------------------------------------
# Recortar la red al turno
# ---------------------------------------------------------------------------


def _hijos(padre: Dict[str, Optional[Tuple[str, str]]]) -> Dict[str, List[str]]:
    hijos: Dict[str, List[str]] = {}
    for nid, enlace in padre.items():
        if enlace is not None:
            hijos.setdefault(enlace[0], []).append(nid)
    return hijos


def sectores_aguas_abajo(red, sector_de_nodo: Dict[str, str]) -> Dict[str, Set[str]]:
    """nodo -> sectores de los consumos que cuelgan de él (él incluido).

    Es el cálculo del que sale todo lo demás. Se hace en pos-orden sobre el
    árbol de la red, así que cuesta lo mismo que recorrerla una vez.
    """
    padre = red.arbol()
    hijos = _hijos(padre)
    raices = [n for n, e in padre.items() if e is None]

    # pos-orden iterativo: nada de recursión, que una matriz larga se lleva
    # por delante el límite de pila de Python
    orden: List[str] = []
    pila = list(raices)
    while pila:
        nid = pila.pop()
        orden.append(nid)
        pila.extend(hijos.get(nid, []))

    conjunto: Dict[str, Set[str]] = {n: set() for n in padre}
    for nid in reversed(orden):
        propio = conjunto[nid]
        nodo = red.nodos.get(nid)
        if nodo is not None and nodo.es_consumo:
            propio.add(sector_de_nodo.get(nid, SIN_SECTOR))
        for h in hijos.get(nid, []):
            propio |= conjunto[h]
    return conjunto


def nodos_exclusivos(red, sector_de_nodo: Dict[str, str]) -> Dict[str, List[str]]:
    """sector -> nodos que solo sirven a ese sector.

    Son los que se pueden quitar cuando el sector no riega. La matriz que
    cruza el sector no está aquí: aguas abajo tiene emisores de otros.
    """
    conjunto = sectores_aguas_abajo(red, sector_de_nodo)
    salida: Dict[str, List[str]] = {}
    for nid, sectores in conjunto.items():
        if len(sectores) != 1:
            continue
        (unico,) = tuple(sectores)
        if unico == SIN_SECTOR:
            continue
        salida.setdefault(unico, []).append(nid)
    return {s: sorted(n) for s, n in salida.items()}


def cabeceras(red, exclusivos: Dict[str, List[str]]) -> Dict[str, List[Tuple[str, str]]]:
    """sector -> [(tramo de entrada, nodo de cabecera), …].

    La entrada del sector: el tramo que viene de fuera. Cerrarlo es lo mismo
    que quitar el sector entero, y es lo que haría una válvula de sector.
    """
    padre = red.arbol()
    salida: Dict[str, List[Tuple[str, str]]] = {}
    for sector, nodos in exclusivos.items():
        dentro = set(nodos)
        entradas = []
        for nid in sorted(dentro):
            enlace = padre.get(nid)
            if enlace is None:
                continue
            arriba, tramo = enlace
            if arriba not in dentro:
                entradas.append((tramo, nid))
        salida[sector] = entradas
    return salida


def podar(red, sectores_activos, exclusivos: Dict[str, List[str]]):
    """Copia de la red con solo los sectores que riegan en este turno.

    Se quita en vez de cerrar. Cerrar el tramo de entrada dejaría colgando
    nodos con demanda y sin camino al agua, que es justo lo que hace fallar a
    EPANET con «unconnected node»; quitándolos, la red del turno es una red
    normal y los dos motores la resuelven sin trato especial.
    """
    activos = set(sectores_activos)
    fuera: Set[str] = set()
    for sector, nodos in exclusivos.items():
        if sector not in activos:
            fuera |= set(nodos)

    recorte = copy.deepcopy(red)
    for nid in fuera:
        recorte.nodos.pop(nid, None)
    for tid, t in list(recorte.tramos.items()):
        if t.nodo_ini in fuera or t.nodo_fin in fuera:
            recorte.tramos.pop(tid, None)
    return recorte


def red_del_turno(red, turno: Turno, sector_de_nodo: Dict[str, str]):
    """Atajo: la red recortada al turno dado."""
    return podar(red, turno.sectores, nodos_exclusivos(red, sector_de_nodo))


# ---------------------------------------------------------------------------
# Informe
# ---------------------------------------------------------------------------


@dataclass
class ResultadoTurno:
    """Lo que sale de calcular la red de un turno."""

    numero: int
    presion_min: Optional[float] = None      # m.c.a.
    nodo_critico: str = ""
    velocidad_max: Optional[float] = None    # m/s
    convergio: bool = True
    motor: str = ""


def informe_html(plan: Plan, resultados: Optional[Sequence[ResultadoTurno]] = None) -> str:
    """El cronograma para el panel, con lo hidráulico de cada turno si lo hay."""
    por_numero = {r.numero: r for r in (resultados or [])}
    hay = bool(por_numero)

    cabeceras = ["Turno", "Sectores", "ha", "L/s", "h", "Horario"]
    if hay:
        cabeceras += ["P mín (m)", "Nodo crítico", "V máx (m/s)"]

    filas = []
    for turno, fila in zip(plan.turnos, plan.filas()):
        celdas = list(fila)
        if hay:
            r = por_numero.get(turno.numero)
            celdas += [
                f"{r.presion_min:.2f}" if r and r.presion_min is not None else "—",
                r.nodo_critico if r else "—",
                f"{r.velocidad_max:.2f}" if r and r.velocidad_max is not None else "—",
            ]
        filas.append(celdas)

    partes = [
        "<h3>Turnos de riego</h3>",
        f"<p><b>{_escapar(plan.resumen())}</b></p>",
        '<table border="1" cellspacing="0" cellpadding="3">',
        "<tr>" + "".join(f"<th>{_escapar(c)}</th>" for c in cabeceras) + "</tr>",
    ]
    for celdas in filas:
        partes.append(
            "<tr>" + "".join(f"<td>{_escapar(c)}</td>" for c in celdas) + "</tr>"
        )
    partes.append("</table>")

    if hay:
        peor = min(
            (r for r in por_numero.values() if r.presion_min is not None),
            key=lambda r: r.presion_min,
            default=None,
        )
        if peor is not None:
            partes.append(
                f"<p>Turno más desfavorable: <b>T{peor.numero}</b>, "
                f"{peor.presion_min:.2f} m en {_escapar(peor.nodo_critico)}.</p>"
            )
    for m in plan.mensajes:
        partes.append(f"<p>{_escapar(m)}</p>")
    for a in plan.alertas:
        partes.append(f'<p style="color:#b45309">&#9888; {_escapar(a)}</p>')
    return "\n".join(partes)


def _escapar(texto: str) -> str:
    """Los nombres de sector los escribe el usuario: pueden traer «<» o «&»."""
    return (
        str(texto)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
