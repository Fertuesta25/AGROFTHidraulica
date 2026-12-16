"""Turnos de riego por subunidades. Puro Python, sin QGIS.

Una red de riego casi nunca riega entera a la vez: no habría caudal para
tanto. Se parte en turnos (grupos de subunidades que sí riegan juntas) y se
riegan uno detrás de otro dentro de la jornada. De ahí salen dos cosas que
mandan en todo el proyecto:

* el **caudal de diseño**, que ya no es el de toda la superficie sino el del
  turno más exigente: es lo que se le pide a la bomba y lo que dimensiona la
  matriz;
* el **horario**, que dice si el riego cabe en las horas disponibles.

Este módulo hace tres cosas separadas, y las hace por separado a propósito:

1. **repartir** las subunidades en turnos que no se pasen del caudal disponible
   (`repartir`);
2. **programar** los turnos en el reloj (`programar`);
3. **recortar** la red a las subunidades de un turno para poder calcularla
   (`nodos_exclusivos` y `podar`).

El tercero es el que tiene miga. Para cerrar una subunidad no basta con mirar qué
nodos caen dentro de su polígono: por una subunidad puede cruzar la matriz que
alimenta a los demás, y cerrarla dejaría medio proyecto sin agua. La regla que
se usa aquí es topológica y no geométrica: **un nodo pertenece en exclusiva a
una subunidad si todos los emisores que cuelgan de él son de esa subunidad**. Así la
matriz que cruza queda fuera (aguas abajo tiene emisores de varias subunidades) y
el ramal que entra a la subunidad queda dentro. Una subunidad alimentada por dos ramales
distintos sale bien igual, porque la regla no supone que haya una sola entrada.

Referencias del reparto: el problema es el clásico de *bin packing* con
capacidad —Johnson (1974) para la cota de «primer ajuste decreciente»— seguido
de un equilibrado por búsqueda local. No se busca el óptimo (es NP-duro), sino
un reparto bueno, reproducible y explicable.
"""

from __future__ import annotations

from .registro import silenciado

import copy
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple
from .i18n import tr
from .i18n import tr

#: Marca del emisor que no cae en ninguna subunidad. No es una subunidad: es la razón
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
    """Una subunidad de riego vista desde el reparto de turnos."""

    id: str
    nombre: str = ""
    area_ha: float = 0.0
    caudal_ls: float = 0.0            # el que pide mientras riega
    tiempo_h: float = 0.0             # duración de la aplicación
    emisores: List[str] = field(default_factory=list)   # ids de nodo
    turno: int = 0                    # 0 = sin asignar
    orden: int = 0                    # posición en el orden de la capa
    lote: str = ""                    # el fundo ("" = sin fundo)
    #: si la unidad es un portalateral, la subunidad en que está
    sector: str = ""
    #: lo que pide a la bomba, m: la cota más alta de sus emisores más una
    #: pérdida estimada en la conducción hasta ella (ver `caracterizar`)
    exigencia: float = 0.0
    #: el ramal de la conducción del que cuelga («» = sin datos, «tronco» =
    #: antes de que la conducción se divida)
    ramal: str = ""

    @property
    def etiqueta(self) -> str:
        return self.nombre or self.id


@dataclass
class Turno:
    """Un grupo de subunidades que riegan a la vez, ya colocado en el reloj."""

    numero: int
    sectores: List[str] = field(default_factory=list)
    caudal_ls: float = 0.0
    area_ha: float = 0.0
    duracion_h: float = 0.0
    inicio_h: float = 0.0
    fin_h: float = 0.0
    #: Día del ciclo de riego en que va el turno (1 = el primero). Con un
    #: intervalo de varios días, los turnos que no caben en la jornada de un
    #: día pasan al siguiente.
    dia: int = 1
    #: con los turnos por fundo, el fundo al que pertenece ("" si no)
    lote: str = ""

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
    #: Días del ciclo de riego: el intervalo entre dos riegos de la misma subunidad.
    dias: int = 1
    #: Horas del día más cargado del ciclo (con un solo día, las de la jornada).
    horas_ocupadas: float = 0.0
    dias_usados: int = 1
    #: (turnos, caudal) con los que el riego cabría en el tiempo disponible,
    #: si con el reparto actual no cabe. None si cabe o no hay forma.
    sugerencia: Optional[Tuple[int, float]] = None
    emisores_sin_sector: List[str] = field(default_factory=list)
    alertas: List[str] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)
    #: True si cada fundo se repartió aparte, con su propio horario
    por_lote: bool = False
    #: qué se reparte en turnos: «sector» (la subunidad dibujada) o «subunidad»
    #: (el área que riega cada portalateral, calculada desde la red)
    unidad: str = "sector"

    def simultaneos(self, numero: int) -> List[int]:
        """Los turnos que riegan a la vez que el `numero` (mismo día, horas que se
        pisan), sin él. Con un solo reloj no hay; con turnos por fundo, sí."""
        este = next((t for t in self.turnos if t.numero == numero), None)
        if este is None:
            return []
        return [t.numero for t in self.turnos
                if t.numero != numero and t.dia == este.dia
                and t.inicio_h < este.fin_h - 1e-9 and este.inicio_h < t.fin_h - 1e-9]

    def pico_simultaneo(self) -> Tuple[float, List[int]]:
        """(caudal, turnos) del momento en que más agua corre a la vez."""
        mejor, cuales = 0.0, []
        for t in self.turnos:
            # el pico empieza siempre al arrancar algún turno
            activos = [x for x in self.turnos
                       if x.dia == t.dia and x.inicio_h <= t.inicio_h + 1e-9
                       and t.inicio_h < x.fin_h - 1e-9]
            q = sum(x.caudal_ls for x in activos)
            if q > mejor + 1e-9:
                mejor, cuales = q, sorted(x.numero for x in activos)
        return mejor, cuales

    def palabra(self, plural: bool = True) -> str:
        """«subunidades» o «portalaterales», para los mensajes."""
        if self.unidad == "subunidad":
            return "portalaterales" if plural else "portalateral(es)"
        return "subunidades" if plural else "subunidad(es)"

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
                    (f"{t.lote} · {t.nombre}" if self.por_lote and t.lote else t.nombre),
                    ", ".join(nombres.get(s, s) for s in t.sectores),
                    f"{t.area_ha:.2f}",
                    f"{t.caudal_ls:.2f}",
                    f"{t.duracion_h:.2f}",
                    (tr("día {t_dia} · ").format(t_dia=t.dia) if self.dias > 1 else "")
                    + f"{formato_hora(t.inicio_h)} – {formato_hora(t.fin_h)}",
                )
            )
        return salida

    def resumen(self) -> str:
        lotes = len({t.lote for t in self.turnos}) if self.por_lote else 0
        texto = (
            tr("{len_self_turnos} turno(s)").format(len_self_turnos=len(self.turnos))
            + (tr(" en {lotes} fundos").format(lotes=lotes) if lotes > 1 else "")
            + tr(" · {caudal_de_diseno:.2f} L/s en el más exigente · ").format(caudal_de_diseno=self.caudal_de_diseno)
        )
        if self.dias > 1:
            return texto + (
                tr("{dias_usados} de los {dias} días del ciclo, el más cargado con {horas_ocupadas:.2f} h de las {jornada:.0f} de jornada").format(dias_usados=self.dias_usados, dias=self.dias, horas_ocupadas=self.horas_ocupadas, jornada=self.jornada)
            )
        return texto + tr("{horas_ocupadas:.2f} h de las {jornada:.0f} de jornada").format(horas_ocupadas=self.horas_ocupadas, jornada=self.jornada)

    @property
    def cabe(self) -> bool:
        """¿Entra el riego en la jornada y en los días del ciclo?"""
        if self.jornada <= 0:
            return True
        return (self.horas_ocupadas <= self.jornada + 1e-6
                and self.dias_usados <= max(1, self.dias))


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


def programar_en_dias(
    turnos: Sequence[Turno],
    hora_inicio: float = 5.0,
    tiempo_cambio: float = 0.0,
    jornada: float = 0.0,
    dias: int = 1,
) -> Tuple[float, int]:
    """Coloca los turnos en los días del ciclo. Devuelve (horas del día más
    cargado, días usados).

    Con un solo día, o sin jornada, todos van seguidos el mismo día (como
    `programar`). Con varios, cada día se llena hasta la jornada y el turno
    que ya no cabe pasa al día siguiente, a la hora de arranque. Un turno que
    por sí solo dura más que la jornada ocupa su día entero y se pasa: lo
    avisa `planificar`.
    """
    if dias <= 1 or jornada <= 0:
        for t in turnos:
            t.dia = 1
        return programar(turnos, hora_inicio, tiempo_cambio), 1 if turnos else 0
    dia, usadas, peor = 1, 0.0, 0.0
    reloj = float(hora_inicio)
    for t in turnos:
        extra = tiempo_cambio if usadas > 0 else 0.0
        if usadas > 0 and usadas + extra + t.duracion_h > jornada + 1e-9:
            dia += 1
            usadas, extra, reloj = 0.0, 0.0, float(hora_inicio)
        reloj += extra
        t.dia = dia
        t.inicio_h = reloj
        t.fin_h = reloj + t.duracion_h
        reloj = t.fin_h
        usadas += extra + t.duracion_h
        peor = max(peor, usadas)
    return peor, dia if turnos else 0


def cabe_con(
    sectores: Sequence[SectorRiego],
    jornada: float,
    dias: int = 1,
    hora_inicio: float = 5.0,
    tiempo_cambio: float = 0.0,
) -> Optional[Tuple[int, float]]:
    """(turnos, caudal) mínimos para que el riego quepa en el tiempo.

    Más turnos piden menos caudal pero más horas. Se busca el mayor número de
    turnos que todavía cabe en la jornada y los días del ciclo: ese es el que
    menos caudal pide. None si ni regando todo junto cabe.
    """
    vivos = [s for s in sectores if s is not None]
    if not vivos or jornada <= 0:
        return None
    por_id = {s.id: s for s in vivos}
    # más turnos que los que caben con la unidad más corta no pueden caber: se
    # empieza ahí y no en uno por unidad (con 150 unidades eran 140 repartos de
    # más y la ventana de turnos parecía colgada)
    corta = min((max(0.0, s.tiempo_h) for s in vivos), default=0.0) + max(0.0, tiempo_cambio)
    tope = len(vivos)
    if corta > 0:
        tope = min(tope, int((jornada * max(1, dias) + max(0.0, tiempo_cambio)) // corta) + 1)
    for k in range(max(1, tope), 0, -1):
        reparto = repartir(vivos, 0.0, k)
        turnos = [
            Turno(numero=i, sectores=list(g),
                  caudal_ls=sum(por_id[x].caudal_ls for x in g),
                  duracion_h=_duracion(g, por_id))
            for i, g in enumerate(reparto, start=1)
        ]
        horas, usados = programar_en_dias(turnos, hora_inicio, tiempo_cambio, jornada, dias)
        if horas <= jornada + 1e-6 and usados <= max(1, dias):
            return len(turnos), max(t.caudal_ls for t in turnos)
    return None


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
        t.dia = 1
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


# ---------------------------------------------------------------------------
# Criterios de agrupación (0.108)
# ---------------------------------------------------------------------------

#: cómo se agrupan las unidades en cada turno, además de igualar el caudal
CRITERIO_CAUDAL = "caudal"                # solo igualar el caudal (lo de siempre)
CRITERIO_PRESION = "presion"              # juntar las de exigencia parecida
CRITERIO_POR_RAMAL = "por_ramal"          # cada turno, de un solo ramal
CRITERIO_ENTRE_RAMALES = "entre_ramales"  # cada turno, repartido entre ramales
CRITERIOS_REPARTO = (CRITERIO_CAUDAL, CRITERIO_PRESION, CRITERIO_POR_RAMAL,
                     CRITERIO_ENTRE_RAMALES)
#: pérdida que se le supone a la conducción para estimar la exigencia, m/m:
#: 1.5 m por cada 100 m, el gradiente habitual de diseño de una matriz
GRADIENTE_CONDUCCION = 0.015
TRONCO = "tronco"
_TIPOS_SUBUNIDAD = ("portalateral", "lateral")


def caracterizar(red, sectores: Sequence[SectorRiego]) -> int:
    """Pone a cada unidad su exigencia y su ramal. Cuántas se pudieron.

    * **Exigencia**: la cota más alta de sus emisores más 1.5 m por cada 100 m
      de conducción desde la fuente hasta ella. No es su ADT (esa depende del
      turno), pero ordena bien: la que está más alta o más lejos pide más.
    * **Ramal**: el tramo por el que su agua sale del punto donde la conducción
      se divide por primera vez. Las que cuelgan antes de esa división son del
      «tronco». Si la conducción no se divide, no hay ramales.
    """
    try:
        padre = red.arbol()
    except Exception:  # noqa: BLE001
        silenciado()
        return 0
    caminos: Dict[str, List[str]] = {}
    hechos = 0
    for s in sectores:
        emisores = [n for n in (s.emisores or []) if n in red.nodos]
        if not emisores:
            continue
        cota = max(float(getattr(red.nodos[n], "cota", 0.0) or 0.0) for n in emisores)
        # el camino del primer emisor hasta la fuente; de él, la conducción
        tramos: List[str] = []
        nodo, vistos = emisores[0], set()
        while nodo in padre and padre[nodo] is not None and nodo not in vistos:
            vistos.add(nodo)
            arriba, tid = padre[nodo]
            tramos.append(tid)
            nodo = arriba
        if nodo not in padre:
            continue
        tramos.reverse()
        conduccion = []
        for tid in tramos:
            t = red.tramos.get(tid)
            tipo = getattr(getattr(t, "tipo", None), "value", "")
            if tipo in _TIPOS_SUBUNIDAD:
                break
            conduccion.append(tid)
        largo = sum(float(getattr(red.tramos[t], "longitud", 0.0) or 0.0)
                    for t in conduccion if t in red.tramos)
        s.exigencia = cota + GRADIENTE_CONDUCCION * largo
        caminos[s.id] = conduccion
        hechos += 1
    # el primer punto donde la conducción se divide
    k = 0
    while True:
        siguen = [c for c in caminos.values() if len(c) > k]
        if len(siguen) < 2 or len({c[k] for c in siguen}) > 1:
            break
        k += 1
    ramales = {sid: (c[k] if len(c) > k else TRONCO) for sid, c in caminos.items()}
    if len({r for r in ramales.values() if r != TRONCO}) < 2:
        ramales = {sid: TRONCO for sid in ramales}
    for s in sectores:
        if s.id in ramales:
            s.ramal = ramales[s.id]
    return hechos


def hay_ramales(sectores: Sequence[SectorRiego]) -> bool:
    return len({s.ramal for s in sectores if s.ramal and s.ramal != TRONCO}) >= 2


def _equilibrar_ramales(bolsas: List[List[str]], q: Dict[str, float], ramal: Dict[str, str],
                        vueltas: int = VUELTAS_EQUILIBRADO) -> List[List[str]]:
    """Como `_equilibrar`, pero además reparte cada ramal entre los turnos.

    El coste suma a los cuadrados de los caudales de los turnos los cuadrados
    de lo que cada ramal lleva en cada turno: bajarlo es que ningún turno
    cargue mucho un mismo ramal, y con eso su tubería sale más chica. Los dos
    términos van en (L/s)², así que se suman sin pesos."""
    if len(bolsas) < 2:
        return bolsas
    r_de = {x: ramal.get(x, TRONCO) for b in bolsas for x in b}
    cargas = [sum(q[x] for x in b) for b in bolsas]
    por_r: List[Dict[str, float]] = []
    for b in bolsas:
        d: Dict[str, float] = {}
        for x in b:
            if r_de[x] != TRONCO:
                d[r_de[x]] = d.get(r_de[x], 0.0) + q[x]
        por_r.append(d)

    def d_ramal(k, r, cambio):
        """Lo que cambia el término del ramal r en la bolsa k al sumarle `cambio`."""
        if r == TRONCO or cambio == 0:
            return 0.0
        v = por_r[k].get(r, 0.0)
        return (v + cambio) ** 2 - v * v

    for _ in range(vueltas):
        mejor = None
        for i, bi in enumerate(bolsas):
            if len(bi) <= 1:
                continue
            for x in bi:
                for j in range(len(bolsas)):
                    if i == j:
                        continue
                    delta = ((cargas[i] - q[x]) ** 2 - cargas[i] ** 2
                             + (cargas[j] + q[x]) ** 2 - cargas[j] ** 2
                             + d_ramal(i, r_de[x], -q[x]) + d_ramal(j, r_de[x], q[x]))
                    if delta < -EPS and (mejor is None or delta < mejor[0]):
                        mejor = (delta, ("mover", i, j, x))
        for i in range(len(bolsas)):
            for j in range(i + 1, len(bolsas)):
                for a in bolsas[i]:
                    for b in bolsas[j]:
                        if r_de[a] == r_de[b] and abs(q[a] - q[b]) < EPS:
                            continue
                        ci = cargas[i] - q[a] + q[b]
                        cj = cargas[j] - q[b] + q[a]
                        delta = ci * ci - cargas[i] ** 2 + cj * cj - cargas[j] ** 2
                        if r_de[a] == r_de[b]:
                            delta += (d_ramal(i, r_de[a], q[b] - q[a])
                                      + d_ramal(j, r_de[a], q[a] - q[b]))
                        else:
                            # en i sale a y entra b; en j al revés (ramales distintos)
                            vi_a = por_r[i].get(r_de[a], 0.0)
                            vi_b = por_r[i].get(r_de[b], 0.0)
                            vj_a = por_r[j].get(r_de[a], 0.0)
                            vj_b = por_r[j].get(r_de[b], 0.0)
                            if r_de[a] != TRONCO:
                                delta += (vi_a - q[a]) ** 2 - vi_a ** 2 \
                                    + (vj_a + q[a]) ** 2 - vj_a ** 2
                            if r_de[b] != TRONCO:
                                delta += (vi_b + q[b]) ** 2 - vi_b ** 2 \
                                    + (vj_b - q[b]) ** 2 - vj_b ** 2
                        if delta < -EPS and (mejor is None or delta < mejor[0]):
                            mejor = (delta, ("permutar", i, j, a, b))
        if mejor is None:
            break
        accion = mejor[1]

        def poner(k, x, signo):
            cargas[k] += signo * q[x]
            if r_de[x] != TRONCO:
                por_r[k][r_de[x]] = por_r[k].get(r_de[x], 0.0) + signo * q[x]

        if accion[0] == "mover":
            _, i, j, x = accion
            bolsas[i].remove(x)
            bolsas[j].append(x)
            poner(i, x, -1)
            poner(j, x, 1)
        else:
            _, i, j, a, b = accion
            bolsas[i].remove(a)
            bolsas[j].remove(b)
            bolsas[i].append(b)
            bolsas[j].append(a)
            poner(i, a, -1)
            poner(j, b, -1)
            poner(i, b, 1)
            poner(j, a, 1)
    return bolsas


def repartir_con_criterio(sectores: Sequence[SectorRiego], criterio: str,
                          caudal_max: float = 0.0, turnos_fijos: int = 0
                          ) -> List[List[str]]:
    """El reparto con un criterio además del caudal (los ids de cada turno).

    * presión: las unidades ordenadas por exigencia y partidas en tramos
      seguidos, parejos en caudal: cada turno junta las de exigencia parecida;
    * por ramal: ordenadas por ramal (y en cada uno por exigencia) y partidas
      igual: cada turno sale, en lo posible, de un solo ramal;
    * entre ramales: el reparto de siempre y una búsqueda que además reparte
      cada ramal entre los turnos.
    El número de turnos es el mismo que daría el reparto por caudal."""
    from .orden_sectores import en_orden_consecutivo

    vivos = [s for s in sectores if s is not None]
    if not vivos or criterio not in CRITERIOS_REPARTO or criterio == CRITERIO_CAUDAL:
        return repartir(vivos, caudal_max, turnos_fijos)
    base = repartir(vivos, caudal_max, turnos_fijos)
    n = len(base)
    if n <= 1:
        return base
    if criterio == CRITERIO_ENTRE_RAMALES:
        q = {s.id: max(0.0, float(s.caudal_ls)) for s in vivos}
        reparto = _equilibrar_ramales([list(b) for b in base], q,
                                      {s.id: s.ramal or TRONCO for s in vivos})
    else:
        if criterio == CRITERIO_PRESION:
            orden = sorted(vivos, key=lambda s: (s.exigencia, s.orden, s.id))
        else:
            orden = sorted(vivos, key=lambda s: (s.ramal == TRONCO, s.ramal or "",
                                                 s.exigencia, s.orden, s.id))
        grupos = en_orden_consecutivo([s.caudal_ls for s in orden], 0.0, n)
        reparto = [[orden[i].id for i in g] for g in grupos if g]
    q = {s.id: s.caudal_ls for s in vivos}
    reparto = [sorted(b) for b in reparto if b]
    if criterio == CRITERIO_ENTRE_RAMALES:
        reparto.sort(key=lambda b: (-sum(q[x] for x in b), b))
    return reparto


def repartir(
    sectores: Sequence[SectorRiego],
    caudal_max: float = 0.0,
    turnos_fijos: int = 0,
) -> List[List[str]]:
    """Reparte las subunidades en turnos. Devuelve la lista de listas de ids.

    Con `caudal_max` manda el caudal: salen los turnos que hagan falta para no
    pasarse. Con `turnos_fijos` manda el número y el caudal solo se equilibra.
    Si una subunidad sola ya se pasa del caudal disponible, se le da un turno
    para ella (no hay otra) y quien avisa es `planificar`.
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
    """Lo que dura el turno: lo que tarde la subunidad más lenta del grupo."""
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
    dias: int = 1,
    en_orden: bool = False,
    por_lote: bool = False,
    unidad: str = "sector",
    criterio: str = CRITERIO_CAUDAL,
) -> Plan:
    """Reparto + horario + avisos.

    `criterio` (0.108) dice cómo se agrupan las unidades además de igualar el
    caudal: ver `repartir_con_criterio`.

    `asignacion` respeta lo que el usuario haya cambiado a mano en la tabla:
    si viene, no se reparte nada, solo se calcula y se comprueba.

    Con `por_lote`, cada fundo reparte sus unidades en sus propios turnos y
    con su propio reloj, como si tuviera su cabezal: el caudal disponible es el
    de cada fundo. Sin él, todo comparte caudal y horario.

    `unidad` dice qué se reparte: subunidades enteras o el área que riega cada
    portalateral (un turno puede juntar portalaterales de una o más
    subunidades). Solo cambia los textos.
    """
    vivos = [s for s in sectores if s is not None]
    if por_lote and len({s.lote for s in vivos}) > 1:
        return _planificar_por_lote(
            vivos, caudal_max=caudal_max, turnos_fijos=turnos_fijos, jornada=jornada,
            hora_inicio=hora_inicio, tiempo_cambio=tiempo_cambio, asignacion=asignacion,
            emisores_sin_sector=emisores_sin_sector, dias=dias, en_orden=en_orden,
            unidad=unidad, criterio=criterio)
    por_id = {s.id: s for s in vivos}
    plan = Plan(
        sectores=list(vivos),
        caudal_max=float(caudal_max),
        jornada=float(jornada),
        hora_inicio=float(hora_inicio),
        tiempo_cambio=float(tiempo_cambio),
        dias=max(1, int(dias or 1)),
        emisores_sin_sector=list(emisores_sin_sector or []),
        unidad=unidad,
    )
    if not vivos:
        plan.alertas.append(f"No hay {plan.palabra()} que repartir.")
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
                tr("{len_fuera} {plan_palabra_false} sin turno asignado: {join_fuera_5}").format(len_fuera=len(fuera), plan_palabra_false=plan.palabra(False), join_fuera_5=', '.join(fuera[:5]))
                + ("…" if len(fuera) > 5 else "")
                + tr(". No se regarían.")
            )
        reparto = [sorted(grupos[n]) for n in sorted(grupos)]
        # los números se respetan tal cual (T1, T2, T4 si el usuario los dejó así):
        # son los que están escritos en la capa
        numeros = sorted(grupos)
    elif en_orden:
        # sectores seguidos, en el orden de la capa: el turno 1 riega los
        # primeros, el 2 los que vienen detrás… (se abre válvula tras válvula)
        from .orden_sectores import en_orden_consecutivo

        indices = en_orden_consecutivo([s.caudal_ls for s in vivos], caudal_max, turnos_fijos)
        reparto = [[vivos[i].id for i in grupo] for grupo in indices if grupo]
    else:
        reparto = repartir_con_criterio(vivos, criterio, caudal_max, turnos_fijos)

    if not asignacion:
        numeros = list(range(1, len(reparto) + 1))
    for i, grupo in zip(numeros, reparto):
        plan.turnos.append(
            Turno(
                numero=i,
                sectores=list(grupo),
                caudal_ls=sum(por_id[s].caudal_ls for s in grupo if s in por_id),
                area_ha=sum(por_id[s].area_ha for s in grupo if s in por_id),
                duracion_h=_duracion(grupo, por_id),
            )
        )
    plan.horas_ocupadas, plan.dias_usados = programar_en_dias(
        plan.turnos, hora_inicio, tiempo_cambio, plan.jornada, plan.dias)
    if not plan.cabe:
        plan.sugerencia = cabe_con(vivos, plan.jornada, plan.dias, hora_inicio, tiempo_cambio)
    _avisos(plan, por_id)
    return plan


#: qué busca el reparto automático
OBJETIVO_CAUDAL, OBJETIVO_MENOR_CAUDAL, OBJETIVO_BOMBA = "caudal", "menor_caudal", "bomba"
#: puntos de rendimiento que se aceptan por debajo del mejor antes de avisar
PERDIDA_RENDIMIENTO_TOLERADA = 0.05
#: hasta cuántos turnos se prueban
MAX_TURNOS_PROBADOS = 60


def elegir_turnos(sectores: Sequence[SectorRiego], objetivo: str, curva=None,
                  **comunes) -> Tuple[int, List[str]]:
    """Cuántos turnos dar según lo que se busque. (0, textos) = el reparto de siempre.

    * «caudal»: los turnos que pida el caudal disponible (lo de siempre).
    * «menor_caudal»: tantos turnos como quepan en la jornada y los días del
      ciclo, que es el menor caudal punta posible: bomba, cabezal y matriz más
      chicos, a cambio de regar más horas.
    * «bomba»: el número de turnos cuyo caudal punta cae más cerca del punto
      de mejor rendimiento de la bomba (necesita la curva de rendimientos).

    Siempre dentro de lo que cabe en el tiempo y del caudal disponible, si lo
    hay. `comunes` son los argumentos de `planificar` (jornada, días…).
    """
    if objetivo not in (OBJETIVO_MENOR_CAUDAL, OBJETIVO_BOMBA):
        return 0, []
    vivos = [s for s in sectores if s is not None]
    if len(vivos) < 2:
        return 0, []
    if comunes.get("por_lote") and len({s.lote for s in vivos}) > 1:
        return 0, [tr("Con turnos por fundo el reparto busca el caudal disponible de cada "
                   "fundo; el objetivo elegido no se aplica.")]
    bep = None
    if objetivo == OBJETIVO_BOMBA:
        bep = curva.bep() if curva is not None and hasattr(curva, "bep") else None
        if not bep:
            return 0, [tr("La curva de la bomba no trae rendimientos: no se puede buscar su "
                       "mejor punto. Cárguelos en la ficha de la bomba; mientras tanto se "
                       "reparte por el caudal disponible.")]
    comunes = {k: v for k, v in comunes.items() if k not in ("turnos_fijos", "asignacion",
                                                             "en_orden")}
    caudal_max = float(comunes.get("caudal_max", 0.0) or 0.0)
    candidatos = []
    for n in range(1, min(len(vivos), MAX_TURNOS_PROBADOS) + 1):
        plan = planificar(vivos, turnos_fijos=n, **comunes)
        pico = max((t.caudal_ls for t in plan.turnos), default=0.0)
        if not plan.cabe:
            if candidatos:
                break           # con más turnos tampoco cabrá
            continue
        if caudal_max > 0 and pico > caudal_max + EPS:
            continue
        candidatos.append((n, pico))
    if not candidatos:
        return 0, [tr("Ningún número de turnos cabe en la jornada con ese caudal: se reparte "
                   "como siempre y los avisos dicen qué falta.")]
    if objetivo == OBJETIVO_MENOR_CAUDAL:
        n, pico = min(candidatos, key=lambda c: (round(c[1], 6), c[0]))
        return n, [tr("Objetivo: el menor caudal. {n} turnos es lo más que cabe en el tiempo de riego y deja la punta en {pico:.2f} L/s.").format(n=n, pico=pico)]
    q_bep = bep[0] * 1000.0
    n, pico = min(candidatos, key=lambda c: (abs(c[1] - q_bep), c[0]))
    rend = curva.rendimiento(pico / 1000.0) if hasattr(curva, "rendimiento") else 0.0
    texto = (tr("Objetivo: el mejor rendimiento de la bomba. Su mejor punto está en {q_bep:.2f} L/s ({x100_bep_1:.0f} %); con {n} turnos la punta es {pico:.2f} L/s").format(q_bep=q_bep, x100_bep_1=100 * bep[1], n=n, pico=pico))
    if rend:
        texto += tr(", a {x100_rend:.0f} % de rendimiento").format(x100_rend=100 * rend)
    texto += "."
    # lo que importa es cuánto rendimiento se pierde, no cuánto se aleja el caudal:
    # cerca del mejor punto la curva es plana
    lejos = (bep[1] - rend > PERDIDA_RENDIMIENTO_TOLERADA) if rend else \
        abs(pico - q_bep) > 0.2 * q_bep
    if lejos:
        tamano = "grande" if pico < q_bep else "chica"
        texto += (tr(" Ningún reparto que quepa llega cerca de ese punto: la bomba parece {tamano} para esta red.").format(tamano=tamano))
    return n, [texto]


def nombre_lote(lote: str) -> str:
    return lote or "sin fundo"


def _planificar_por_lote(vivos: List[SectorRiego], asignacion=None, emisores_sin_sector=None,
                         **comunes) -> Plan:
    """Un plan por fundo, juntos en uno con los turnos numerados seguidos.

    Los números de turno son únicos en todo el proyecto (T1…T3 el primer
    fundo, T4…T6 el segundo) porque son los que se escriben y los que recorta
    el cálculo por turno; el fundo va al lado.
    """
    lotes: Dict[str, List[SectorRiego]] = {}
    for s in vivos:
        lotes.setdefault(s.lote, []).append(s)
    plan = Plan(
        sectores=list(vivos),
        caudal_max=float(comunes["caudal_max"]),
        jornada=float(comunes["jornada"]),
        hora_inicio=float(comunes["hora_inicio"]),
        tiempo_cambio=float(comunes["tiempo_cambio"]),
        dias=max(1, int(comunes["dias"] or 1)),
        emisores_sin_sector=list(emisores_sin_sector or []),
        por_lote=True,
        unidad=comunes.get("unidad", "sector"),
    )
    numero = 0
    plan.dias_usados = 0
    for lote, grupo in lotes.items():
        propia = None
        if asignacion:
            propia = {s.id: asignacion.get(s.id, 0) for s in grupo}
        sub = planificar(grupo, asignacion=propia, **comunes)
        for t in sub.turnos:
            numero += 1
            t.numero = numero
            t.lote = lote
            plan.turnos.append(t)
        plan.horas_ocupadas = max(plan.horas_ocupadas, sub.horas_ocupadas)
        plan.dias_usados = max(plan.dias_usados, sub.dias_usados)
        etiqueta = nombre_lote(lote)
        plan.alertas += [tr("Fundo {etiqueta}: {a}").format(etiqueta=etiqueta, a=a) for a in sub.alertas]
        plan.mensajes += [tr("Fundo {etiqueta}: {m}").format(etiqueta=etiqueta, m=m) for m in sub.mensajes]
    plan.dias_usados = max(1, plan.dias_usados)
    if plan.emisores_sin_sector:
        plan.mensajes.append(_texto_sueltos(plan))
    plan.mensajes.insert(
        0,
        tr("Turnos por fundo: {len_lotes} fundos, cada uno con su horario desde la hora de arranque y con {plan_caudal_max:.2f} L/s disponibles").format(len_lotes=len(lotes), plan_caudal_max=plan.caudal_max)
        if plan.caudal_max > 0 else
        tr("Turnos por fundo: {len_lotes} fundos, cada uno con su horario desde la hora de arranque").format(len_lotes=len(lotes)),
    )
    plan.mensajes[0] += (
        tr(". Si comparten cabezal y caudal, desmarque «Turnos por fundo» y se "
        "repartirá todo junto."))
    pico, cuales = plan.pico_simultaneo()
    if len(cuales) > 1:
        nombres = {t.numero: f"{nombre_lote(t.lote)} · {t.nombre}" for t in plan.turnos}
        plan.mensajes.append(
            tr("Los turnos de fundos distintos riegan a la misma hora: en el momento más cargado corren {pico:.2f} L/s a la vez ({join_nombres_n_for}). Si comparten la matriz o la bomba, ese es su caudal de diseño; el cálculo por turno abre a la vez los turnos que coinciden.").format(pico=pico, join_nombres_n_for=', '.join(nombres[n] for n in cuales)))
    return plan


def _texto_sueltos(plan: Plan) -> str:
    if plan.unidad == "subunidad":
        return (tr("{len_plan_emisores} emisor(es) no son de ningún portalateral (cuelgan de la conducción): riegan en todos los turnos.").format(len_plan_emisores=len(plan.emisores_sin_sector)))
    return (tr("{len_plan_emisores} emisor(es) no caen dentro de ninguna subunidad: riegan en todos los turnos y su tubería no se puede cerrar.").format(len_plan_emisores=len(plan.emisores_sin_sector)))


def _avisos(plan: Plan, por_id: Dict[str, SectorRiego]) -> None:
    """Todo lo que hay que decirle al proyectista antes de que aplique nada."""
    cap = plan.caudal_max

    if cap > 0:
        pasados = [t for t in plan.turnos if t.caudal_ls > cap + 1e-6]
        if pasados:
            peor = max(pasados, key=lambda t: t.caudal_ls)
            plan.alertas.append(
                tr("{len_pasados} turno(s) piden más caudal del disponible: el {peor_nombre} pide {peor_caudal_ls:.2f} L/s y hay {cap:.2f} L/s. Repártalo en más turnos.").format(len_pasados=len(pasados), peor_nombre=peor.nombre, peor_caudal_ls=peor.caudal_ls, cap=cap)
            )
        grandes = [s for s in plan.sectores if s.caudal_ls > cap + 1e-6]
        if grandes:
            plan.alertas.append(
                tr("No caben en ningún turno ni regando solos ({plan_palabra}): ").format(plan_palabra=plan.palabra())
                + ", ".join(f"{s.etiqueta} ({s.caudal_ls:.2f} L/s)" for s in grandes[:5])
                + (tr(". Hay que partirlos") if plan.unidad == "subunidad" else tr(". Hay que partirlas"))
                + tr(" o subir el caudal disponible.")
            )

    if not plan.cabe:
        if plan.dias > 1:
            texto = (
                tr("El riego no cabe en el ciclo: necesita {plan_dias_usados} días de {plan_jornada:.0f} h y el intervalo entre riegos es de {plan_dias}.").format(plan_dias_usados=plan.dias_usados, plan_jornada=plan.jornada, plan_dias=plan.dias)
            )
        else:
            falta = plan.horas_ocupadas - plan.jornada
            texto = (
                tr("El riego ocupa {plan_horas_ocupada:.2f} h y la jornada son {plan_jornada:.0f} h: faltan {falta:.2f} h.").format(plan_horas_ocupada=plan.horas_ocupadas, plan_jornada=plan.jornada, falta=falta)
            )
        if plan.sugerencia is not None:
            k, q = plan.sugerencia
            texto += (
                tr(" Cabría en {k} turno(s) si hubiera {q:.2f} L/s disponibles").format(k=k, q=q)
                + (f" (hoy {cap:.2f} L/s)" if cap > 0 else "")
                + tr(". Si el caudal no puede subir, alargue la jornada o baje el tiempo "
                "de riego.")
            )
        else:
            texto += (tr(" Ni regando todo junto cabe: alargue la jornada o baje el tiempo de riego ({plan_palabra}).").format(plan_palabra=plan.palabra()))
        plan.alertas.append(texto)
    elif plan.jornada > 0 and plan.turnos:
        libre = plan.jornada - plan.horas_ocupadas
        if plan.dias > 1 and plan.dias_usados < plan.dias:
            plan.mensajes.append(
                tr("El riego ocupa {plan_dias_usados} de los {plan_dias} días del ciclo: quedan días libres para lavados o para regar con menos caudal.").format(plan_dias_usados=plan.dias_usados, plan_dias=plan.dias)
            )
        elif libre >= 2.0 and any(len(t.sectores) > 1 for t in plan.turnos):
            plan.mensajes.append(
                tr("Sobran {libre:.1f} h de la jornada: con más turnos bajaría el caudal de diseño, y con él la bomba y la matriz.").format(libre=libre)
            )

    sin_caudal = [s.etiqueta for s in plan.sectores if s.caudal_ls <= 0]
    if sin_caudal:
        plan.mensajes.append(
            tr("{len_sin_caudal} {plan_palabra_false} sin emisores dentro: ").format(len_sin_caudal=len(sin_caudal), plan_palabra_false=plan.palabra(False))
            + ", ".join(sin_caudal[:5])
            + ("…" if len(sin_caudal) > 5 else "")
            + tr(". Cuentan área pero no caudal.")
        )

    if plan.emisores_sin_sector:
        plan.mensajes.append(_texto_sueltos(plan))

    caudales = [t.caudal_ls for t in plan.turnos]
    if len(caudales) > 1 and max(caudales) > 0:
        desvio = (max(caudales) - min(caudales)) / max(caudales)
        if desvio > 0.25:
            plan.mensajes.append(
                tr("Los turnos están desequilibrados: entre el mayor y el menor hay un {desvio_100:.0f} % de caudal. La bomba trabajará en dos puntos distintos de su curva.").format(desvio_100=desvio * 100)
            )

    if plan.turnos:
        plan.mensajes.insert(
            0,
            tr("Caudal de diseño {plan_caudal_de_dis:.2f} L/s (frente a {plan_caudal_sin_tu:.2f} L/s si regara todo a la vez).").format(plan_caudal_de_dis=plan.caudal_de_diseno, plan_caudal_sin_tu=plan.caudal_sin_turnos),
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


def _puntas_colgadas(nodos, tramos) -> Set[str]:
    """Nodos sin consumo que quedaron sin camino a la fuente al podar.

    Es la punta de una matriz que sigue más allá de la última subunidad (el
    final de la línea de 593 m, por ejemplo): `sectores_aguas_abajo` no le ve
    sector, el nodo de la última válvula pasa por exclusivo de esa subunidad y,
    cuando no riega, se va con ella y deja la punta suelta. No lleva agua en
    ningún turno, así que se quita también. Un nodo suelto **con** consumo no se
    toca: es un error de la red y el cálculo tiene que decirlo.
    """
    from .red import TIPOS_FUENTE

    fuentes = [nid for nid, n in nodos.items() if n.tipo in TIPOS_FUENTE]
    if not fuentes:
        return set()
    ady: Dict[str, List[str]] = {}
    for t in tramos.values():
        ady.setdefault(t.nodo_ini, []).append(t.nodo_fin)
        ady.setdefault(t.nodo_fin, []).append(t.nodo_ini)
    vistos = set(fuentes)
    pila = list(fuentes)
    while pila:
        u = pila.pop()
        for v in ady.get(u, ()):
            if v not in vistos:
                vistos.add(v)
                pila.append(v)
    return {
        nid for nid, n in nodos.items()
        if nid not in vistos and n.emisor is None and not (n.demanda_m3s or 0.0)
    }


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

    # se copia solo lo que queda: copiar la red entera para luego tirar las
    # tres cuartas partes costaba más que resolver el turno (caso real de 48 ha:
    # 1.4 s por turno de 5 573 nodos). Una sola copia de las tres cosas juntas,
    # para que los objetos compartidos (emisores, tuberías) sigan compartidos
    nodos = {nid: n for nid, n in red.nodos.items() if nid not in fuera}
    tramos = {tid: t for tid, t in red.tramos.items()
              if t.nodo_ini not in fuera and t.nodo_fin not in fuera}
    colgados = _puntas_colgadas(nodos, tramos)
    if colgados:
        nodos = {nid: n for nid, n in nodos.items() if nid not in colgados}
        tramos = {tid: t for tid, t in tramos.items()
                  if t.nodo_ini not in colgados and t.nodo_fin not in colgados}
    # copia superficial de cada nodo y tramo: los resultados son números y se
    # escriben en la copia; lo que comparten (emisor, tubería, curva de la bomba)
    # no lo cambia nadie durante el cálculo. Con deepcopy esto costaba más que
    # resolver los cuatro turnos de la uva (unos 2 s por turno).
    parametros = copy.deepcopy(red.parametros)
    nodos = {nid: _copia_nodo(n) for nid, n in nodos.items()}
    tramos = {tid: _copia_tramo(t) for tid, t in tramos.items()}
    recorte = copy.copy(red)
    recorte.parametros, recorte.nodos, recorte.tramos = parametros, nodos, tramos
    return recorte


def _copia_nodo(n):
    c = copy.copy(n)
    if getattr(n, "tanque", None) is not None:
        c.tanque = copy.copy(n.tanque)
    return c


def _copia_tramo(t):
    c = copy.copy(t)
    # las listas son lo único mutable que podría tocarse en sitio
    for nombre in ("curva_valvula",):
        v = getattr(t, nombre, None)
        if isinstance(v, list):
            setattr(c, nombre, list(v))
    return c


def a_guardar(plan: Plan) -> Dict[str, object]:
    """Lo que hace falta para rehacer el reparto: qué unidad va en qué turno y
    las opciones del horario, en tipos de JSON (se guarda en el proyecto)."""
    return {
        "unidad": plan.unidad,
        "asignacion": {str(k): int(v) for k, v in plan.asignacion().items()},
        "caudal_max": float(plan.caudal_max or 0.0),
        "jornada": float(plan.jornada or 0.0),
        "hora_inicio": float(plan.hora_inicio or 0.0),
        "tiempo_cambio": float(plan.tiempo_cambio or 0.0),
        "dias": int(plan.dias or 1),
        "por_lote": bool(plan.por_lote),
    }


def red_del_turno(red, turno: Turno, sector_de_nodo: Dict[str, str]):
    """Atajo: la red recortada al turno dado."""
    return podar(red, turno.sectores, nodos_exclusivos(red, sector_de_nodo))


def _q_nominal(n) -> float:
    """Lo que pide un nodo, como lo cuenta `dimensionado.caudales_de_diseno`."""
    if getattr(n, "emisor", None) is not None and getattr(n.tipo, "value", "") == "emisor":
        return n.emisor.q_nom_m3s
    return n.demanda_m3s or 0.0


@dataclass
class CaudalesPorTurno:
    """Caudal de diseño de cada tramo: el mayor que lleva en algún turno."""
    caudales: Dict[str, float]                       # m3/s por tramo
    por_turno_ls: Dict[int, float] = field(default_factory=dict)
    turno_max: Optional[int] = None
    caudal_max_ls: float = 0.0
    simultaneo_ls: float = 0.0


def caudales_por_turnos(red, plan: "Plan", sector_de_nodo: Dict[str, str]) -> CaudalesPorTurno:
    """El caudal nominal de cada tramo con la red regada por turnos.

    Con todas las subunidades abiertas a la vez, la matriz se dimensionaba
    para un caudal que no pasa nunca (en el caso de 48 ha, 244.6 L/s en vez
    de los 61.2 L/s de un turno). Aquí cada turno se recorta (con los turnos
    simultáneos abiertos también) y cada tramo se queda con el mayor caudal
    que lleva en alguno. Lo que no entra en ningún turno conserva el caudal
    de la red entera.
    """
    from .dimensionado import caudales_de_diseno

    total = caudales_de_diseno(red)
    exclusivos = nodos_exclusivos(red, sector_de_nodo)
    maximo: Dict[str, float] = {}
    por_turno: Dict[int, float] = {}
    for turno in plan.turnos:
        abiertos = list(turno.sectores)
        for otro in plan.turnos:
            if otro.numero in plan.simultaneos(turno.numero):
                abiertos += otro.sectores
        recorte = podar(red, abiertos, exclusivos)
        q = caudales_de_diseno(recorte)
        for tid, valor in q.items():
            if valor > maximo.get(tid, -1.0):
                maximo[tid] = valor
        por_turno[turno.numero] = 1000.0 * sum(
            _q_nominal(n) for n in recorte.nodos.values())
    caudales = dict(total)
    caudales.update(maximo)
    turno_max = max(por_turno, key=por_turno.get) if por_turno else None
    simultaneo = 1000.0 * sum(
        _q_nominal(n) for n in red.nodos.values())
    return CaudalesPorTurno(caudales=caudales, por_turno_ls=por_turno, turno_max=turno_max,
                            caudal_max_ls=por_turno.get(turno_max, 0.0) if turno_max else 0.0,
                            simultaneo_ls=simultaneo)


# ---------------------------------------------------------------------------
# Informe
# ---------------------------------------------------------------------------


#: Lo que se copia de la red de cada turno a la red entera al componerla.
CAMPOS_NODO = ("presion", "carga", "caudal_emitido_m3s", "presion_min_lat", "presion_max_lat")
CAMPOS_TRAMO = ("caudal_m3s", "velocidad", "hf", "hf_continua", "hf_local_m",
                "grad_hidraulico")


@dataclass
class Composicion:
    """Lo que dice la red compuesta por turnos."""

    turnos: int = 0
    turno_critico: int = 0               # el que más le pide al cabezal (`turno_critico`)
    presion_min: Optional[float] = None  # la más baja de todos los turnos...
    nodo_critico: str = ""
    turno_presion_min: int = 0           # ...y en qué turno sale
    critico: Optional["ResultadoTurno"] = None
    criterio: str = ""                   # cómo se eligió el crítico (`CRITERIOS`)
    caudal_max_turno_ls: float = 0.0     # el del turno que más lleva
    turno_caudal_max: int = 0
    caudal_simultaneo_ls: float = 0.0    # si regaran todas a la vez
    sin_turno: int = 0                   # nodos de consumo que no riegan en ningún turno


def componer(red, redes: Sequence[Tuple[int, object]],
             resultados: Sequence["ResultadoTurno"] = (), plan: Optional[Plan] = None,
             caudal_simultaneo_ls: float = 0.0) -> Composicion:
    """Pone en `red` (la red entera) los resultados de sus turnos.

    Con turnos, la red entera con todas las subunidades abiertas a la vez no es
    una condición de operación: la bomba no la puede dar y sale con presiones
    absurdas (un caso real: −398 m con 244.6 L/s, cuatro veces el caudal de un
    turno). Lo que vale es:

    * cada **emisor, portalateral y lateral** con la presión y el caudal **de su
      turno**: esos nodos y tramos solo están en la red de su turno;
    * la **conducción** que comparten varios turnos, con el turno que **más
      caudal** le hace pasar (es su condición de diseño: velocidad, pérdida,
      golpe de ariete) y, en los nodos, la **presión más baja** de los turnos.

    Lo que no riega en ningún turno queda sin resultado.
    """
    comp = Composicion(turnos=len(redes), caudal_simultaneo_ls=caudal_simultaneo_ls)
    for nid, nodo in red.nodos.items():
        candidatos = [r.nodos[nid] for _n, r in redes
                      if nid in r.nodos and r.nodos[nid].presion is not None]
        if candidatos:
            src = min(candidatos, key=lambda n: n.presion)
            for c in CAMPOS_NODO:
                setattr(nodo, c, getattr(src, c, None))
        else:
            for c in CAMPOS_NODO:
                setattr(nodo, c, None)
            if nodo.es_consumo:
                comp.sin_turno += 1
    for tid, tramo in red.tramos.items():
        candidatos = [r.tramos[tid] for _n, r in redes
                      if tid in r.tramos and r.tramos[tid].caudal_m3s is not None]
        if candidatos:
            src = max(candidatos, key=lambda t: abs(t.caudal_m3s or 0.0))
            for c in CAMPOS_TRAMO:
                setattr(tramo, c, getattr(src, c, None))
        else:
            for c in CAMPOS_TRAMO:
                setattr(tramo, c, None)
    con_presion = [r for r in resultados if r.presion_min is not None]
    if con_presion:
        peor = min(con_presion, key=lambda r: r.presion_min)
        comp.presion_min, comp.nodo_critico, comp.turno_presion_min = (
            peor.presion_min, peor.nodo_critico, peor.numero)
    critico = turno_critico(resultados)
    if critico is not None:
        comp.turno_critico, comp.critico = critico.numero, critico
        comp.criterio = criterio_critico(resultados)
    if plan is not None and plan.turnos:
        mayor = max(plan.turnos, key=lambda t: t.caudal_ls)
        comp.caudal_max_turno_ls, comp.turno_caudal_max = mayor.caudal_ls, mayor.numero
    return comp


#: Cómo se elige el turno crítico, del mejor dato al peor.
CRITERIOS = {
    "potencia": "el que más le pide al cabezal: mayor caudal por altura (Q·ADT)",
    "margen": "el de menor margen de presión sobre la que piden sus emisores",
    "presion": "el de menor presión",
}


def criterio_critico(resultados: Sequence["ResultadoTurno"]) -> str:
    """«potencia» si todos los turnos tienen caudal y ADT; si no, «margen» o «presion»."""
    datos = [r for r in resultados or () if r.presion_min is not None or r.adt is not None]
    if not datos:
        return ""
    if all(r.adt is not None and r.adt > 0 and r.caudal_ls for r in datos):
        return "potencia"
    if all(r.margen_min is not None for r in datos):
        return "margen"
    return "presion"


def turno_critico(resultados: Sequence["ResultadoTurno"]) -> Optional["ResultadoTurno"]:
    """El turno que manda el diseño: el que demanda más caudal **y** más presión.

    No basta con el de menor presión en la red: los turnos se comparan con la
    misma bomba, y uno puede dar la presión más baja en un emisor que pide
    menos, o con un caudal menor. Lo que cuenta es cuánto le piden al
    cabezal: la ADT (la altura que hace falta para que su emisor más exigente
    tenga la presión que pide) por su caudal, la potencia. Con caudales
    iguales, es el de mayor ADT; con ADT iguales, el de más caudal. Si no hay
    ADT (sin datos de bombeo), el de menor margen de presión sobre la
    requerida y, a falta de eso, el de menor presión. Mismo criterio que
    `adt.turno_de_diseno`.
    """
    criterio = criterio_critico(resultados)
    datos = [r for r in resultados or () if r.presion_min is not None or r.adt is not None]
    if criterio == "potencia":
        return max(datos, key=lambda r: (round(r.caudal_ls * r.adt, 6), r.adt,
                                         -(r.margen_min if r.margen_min is not None else 0.0)))
    if criterio == "margen":
        return min(datos, key=lambda r: r.margen_min)
    if criterio == "presion":
        con_presion = [r for r in datos if r.presion_min is not None]
        return min(con_presion, key=lambda r: r.presion_min) if con_presion else None
    return None


def velocidad_max_tuberias(red) -> Optional[float]:
    """La mayor velocidad en las tuberías del turno, m/s.

    Sin válvulas ni bombas: en una válvula la velocidad es la de su cuerpo (una
    reductora de 2" a 7.64 L/s va a 3.9 m/s, y eso ya está en su pérdida); con
    ellas la columna «V máx» daba lo mismo en todos los turnos y tapaba la de las
    tuberías, que es la que hay que mirar.
    """
    vs = [abs(t.velocidad) for t in red.tramos.values()
          if t.velocidad is not None and not t.es_bomba
          and not getattr(t, "es_valvula", False) and not getattr(t, "es_niple", False)]
    return max(vs) if vs else None


@dataclass
class ResultadoTurno:
    """Lo que sale de calcular la red de un turno."""

    numero: int
    presion_min: Optional[float] = None      # m.c.a.
    nodo_critico: str = ""
    velocidad_max: Optional[float] = None    # m/s
    convergio: bool = True
    motor: str = ""
    caudal_ls: Optional[float] = None        # lo que entregan sus emisores
    adt: Optional[float] = None              # m, la que pide al cabezal
    nodo_adt: str = ""                       # su emisor más exigente
    margen_min: Optional[float] = None       # m, presión menos la requerida
    nodo_margen: str = ""


def informe_html(plan: Plan, resultados: Optional[Sequence[ResultadoTurno]] = None) -> str:
    """El cronograma para el panel, con lo hidráulico de cada turno si lo hay."""
    por_numero = {r.numero: r for r in (resultados or [])}
    hay = bool(por_numero)

    cabeceras = ["Turno", "Riegan", "ha", "L/s", "h", "Horario"]
    con_adt = hay and any(r.adt is not None for r in por_numero.values())
    con_margen = hay and any(r.margen_min is not None for r in por_numero.values())
    if hay:
        cabeceras += ["P mín (m)", "Nodo crítico", "V máx (m/s)"]
        if con_margen:
            cabeceras += ["Margen (m)"]
        if con_adt:
            cabeceras += ["ADT (m)", "Q·ADT (L/s·m)"]

    critico = turno_critico(list(por_numero.values())) if hay else None
    filas = []
    for turno, fila in zip(plan.turnos, plan.filas()):
        celdas = list(fila)
        if critico is not None and turno.numero == critico.numero:
            celdas[0] = f"★ {celdas[0]}"
        if hay:
            r = por_numero.get(turno.numero)
            celdas += [
                f"{r.presion_min:.2f}" if r and r.presion_min is not None else "—",
                r.nodo_critico if r else "—",
                f"{r.velocidad_max:.2f}" if r and r.velocidad_max is not None else "—",
            ]
            if con_margen:
                celdas.append(f"{r.margen_min:.2f}" if r and r.margen_min is not None else "—")
            if con_adt:
                celdas += [f"{r.adt:.2f}" if r and r.adt is not None else "—",
                           f"{r.caudal_ls * r.adt:.0f}" if r and r.adt is not None
                           and r.caudal_ls else "—"]
        filas.append(celdas)

    partes = [
        tr("<h3>Turnos de riego</h3>"),
        f"<p><b>{_escapar(plan.resumen())}</b></p>",
        '<table border="1" cellspacing="0" cellpadding="3">',
        "<tr>" + "".join(f"<th>{_escapar(c)}</th>" for c in cabeceras) + "</tr>",
    ]
    for celdas in filas:
        resaltar = str(celdas[0]).startswith("★")
        # el fondo en cada celda: en la fila, el QTextBrowser no lo pinta
        estilo = (' style="background-color:#fde2e1;color:#7f1d1d;font-weight:bold"'
                  if resaltar else "")
        partes.append(
            "<tr>" + "".join(f"<td{estilo}>{_escapar(c)}</td>" for c in celdas) + "</tr>"
        )
    partes.append("</table>")

    if critico is not None:
        partes.append(f'<p style="color:#b91c1c">★ {_escapar_html_critico(critico, list(por_numero.values()))}</p>')
    for m in plan.mensajes:
        partes.append(f"<p>{_escapar(m)}</p>")
    for a in plan.alertas:
        partes.append(f'<p style="color:#b45309">&#9888; {_escapar(a)}</p>')
    return "\n".join(partes)


def texto_caudal_turnos(plan: "Plan") -> str:
    """«El turno de más caudal es T3 con 61.2 L/s», o «Los 4 turnos llevan…» si son iguales."""
    turnos = [t for t in plan.turnos if t.caudal_ls > 0]
    if not turnos:
        return "Sin caudal en los turnos"
    mayor = max(turnos, key=lambda t: t.caudal_ls)
    menor = min(turnos, key=lambda t: t.caudal_ls)
    if len(turnos) > 1 and menor.caudal_ls >= 0.99 * mayor.caudal_ls:
        return tr("Los {len_turnos} turnos llevan el mismo caudal, {mayor_caudal_ls:.1f} L/s").format(len_turnos=len(turnos), mayor_caudal_ls=mayor.caudal_ls)
    return tr("El turno de más caudal es T{mayor_numero} con {mayor_caudal_ls:.1f} L/s").format(mayor_numero=mayor.numero, mayor_caudal_ls=mayor.caudal_ls)


def texto_critico(critico: "ResultadoTurno", resultados: Sequence["ResultadoTurno"]) -> str:
    """Una frase con el turno crítico y por qué lo es (texto plano)."""
    criterio = criterio_critico(resultados)
    texto = tr("Turno crítico: T{critico_numero}, {criterios_get_crit}").format(critico_numero=critico.numero, criterios_get_crit=CRITERIOS.get(criterio, ''))
    if criterio == "potencia":
        texto += (tr(": {critico_caudal_ls:.1f} L/s a {critico_adt:.2f} m de ADT (emisor más exigente {critico_nodo_adt_o})").format(critico_caudal_ls=critico.caudal_ls, critico_adt=critico.adt, critico_nodo_adt_o=critico.nodo_adt or critico.nodo_margen))
    elif criterio == "margen":
        texto += tr(": {critico_margen_min:+.2f} m en {critico_nodo_marge}").format(critico_margen_min=critico.margen_min, critico_nodo_marge=critico.nodo_margen)
    if critico.presion_min is not None:
        texto += tr("; su presión mínima es {critico_presion_mi:.2f} m en {critico_nodo_criti}").format(critico_presion_mi=critico.presion_min, critico_nodo_criti=critico.nodo_critico)
    texto += "."
    peor = min((r for r in resultados if r.presion_min is not None),
               key=lambda r: r.presion_min, default=None)
    if peor is not None and peor.numero != critico.numero:
        texto += (tr(" La presión más baja sale en T{peor_numero} ({peor_presion_min:.2f} m en {peor_nodo_critico}), pero ese turno le pide menos al cabezal.").format(peor_numero=peor.numero, peor_presion_min=peor.presion_min, peor_nodo_critico=peor.nodo_critico))
    return texto


def _escapar_html_critico(critico, resultados) -> str:
    texto = _escapar(texto_critico(critico, resultados))
    return texto.replace(tr("Turno crítico: T{critico_numero}").format(critico_numero=critico.numero),
                         tr("<b>Turno crítico: T{critico_numero}</b>").format(critico_numero=critico.numero), 1)


def programa_de_riego(plan: Plan, resultados: Optional[Sequence["ResultadoTurno"]] = None,
                      titulo: str = "") -> List[Tuple[str, List[List]]]:
    """El programa para el operador, en hojas: (nombre, filas con encabezado).

    «Programa»: un renglón por turno, en el orden en que se riega, con lo que
    hay que abrir. «Válvulas»: un renglón por portalateral o subunidad, con su turno
    y su horario, para tenerlo a mano en campo. «Resumen»: el plan y sus avisos.
    """
    por_numero = {r.numero: r for r in (resultados or [])}
    por_id = {s.id: s for s in plan.sectores}
    sub = plan.unidad == "subunidad"

    def hidrante(uid: str) -> str:
        return uid[3:] if sub and uid.startswith("SU-") else ""

    turnos = sorted(plan.turnos, key=lambda t: (t.dia, t.inicio_h, t.numero))
    cab = ["Día", "Turno", "Fundo", "Inicio", "Fin", "Horas", "Caudal (L/s)", "Área (ha)",
           "Abrir (" + ("portalaterales" if sub else "subunidades") + ")"]
    if sub:
        cab.append("Hidrantes")
    if por_numero:
        cab += ["P mín (m)", "Nodo crítico"]
    programa: List[List] = [cab]
    for t in turnos:
        nombres = [por_id[u].etiqueta if u in por_id else u for u in t.sectores]
        fila = [t.dia, t.nombre, nombre_lote(t.lote) if plan.por_lote else "",
                formato_hora(t.inicio_h), formato_hora(t.fin_h), round(t.duracion_h, 2),
                round(t.caudal_ls, 2), round(t.area_ha, 3), ", ".join(nombres)]
        if sub:
            fila.append(", ".join(h for h in (hidrante(u) for u in t.sectores) if h))
        if por_numero:
            r = por_numero.get(t.numero)
            fila += [round(r.presion_min, 2) if r and r.presion_min is not None else "",
                     r.nodo_critico if r else ""]
        programa.append(fila)

    valvulas: List[List] = [["Unidad", "Subunidad", "Fundo", "Hidrante", "Turno", "Día",
                             "Inicio", "Fin", "Caudal (L/s)", "Área (ha)"]]
    turno_de = {u: t for t in plan.turnos for u in t.sectores}
    for s in sorted(plan.sectores, key=lambda x: (turno_de[x.id].numero if x.id in turno_de
                                                  else 10 ** 6, x.orden, x.etiqueta)):
        t = turno_de.get(s.id)
        valvulas.append([
            s.etiqueta, s.sector or (s.etiqueta if not sub else ""), s.lote, hidrante(s.id),
            t.nombre if t else "sin turno", t.dia if t else "",
            formato_hora(t.inicio_h) if t else "", formato_hora(t.fin_h) if t else "",
            round(s.caudal_ls, 3), round(s.area_ha, 3),
        ])

    resumen: List[List] = [["Programa de riego" + (f": {titulo}" if titulo else "")],
                           [plan.resumen()],
                           [tr("Jornada {plan_jornada:g} h desde las {formato_hora_plan}, ciclo de {plan_dias} día(s), cambio de turno {plan_tiempo_cambio:g} h.").format(plan_jornada=plan.jornada, formato_hora_plan=formato_hora(plan.hora_inicio), plan_dias=plan.dias, plan_tiempo_cambio=plan.tiempo_cambio)]]
    resumen += [[m] for m in plan.mensajes]
    resumen += [[tr("Aviso: {a}").format(a=a)] for a in plan.alertas]
    return [("Programa", programa), ("Válvulas", valvulas), ("Resumen", resumen)]


def _escapar(texto: str) -> str:
    """Los nombres de subunidad los escribe el usuario: pueden traer «<» o «&»."""
    return (
        str(texto)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
