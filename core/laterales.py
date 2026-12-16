"""Cambiar el diámetro de los laterales ya dibujados.

Puro Python: no importa nada de QGIS.

Se parte de un tramo de lateral y se elige a qué laterales se aplica el
cambio: solo a ese, a todos los de su subunidad, o a todos los de la red que
llevan la misma tubería. Para cada diámetro del catálogo se comprueba, con
Christiansen y la conexión de los emisores (`dimensionado.verificar_lateral`),
cuántos de esos laterales cumplen su parte de la variación de presión, cuánto
pierde el peor y hasta qué largo admitiría. Con eso se elige y se escribe.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import emisores as em
from . import subunidades as su_mod
from .catalogo import Emisor, Tuberia
from .dimensionado import ResultadoLateral, verificar_lateral
from .red import ParametrosProyecto, Red, TipoNodo
from .i18n import tr

LATERAL, SUBUNIDAD, IGUALES = "lateral", "subunidad", "iguales"
ALCANCES = (LATERAL, SUBUNIDAD, IGUALES)


@dataclass
class LateralDibujado:
    entrada: str
    subunidad: str
    tramos: List[str]
    n_emisores: int
    longitud: float
    pendiente_pct: float
    emisor: Optional[Emisor]
    tuberia: Optional[Tuberia]
    #: la tubería de cada tramo, por si el lateral no la lleva igual en todos
    por_tramo: Dict[str, Optional[Tuberia]] = field(default_factory=dict)

    @property
    def separacion(self) -> float:
        return self.longitud / self.n_emisores if self.n_emisores else 0.0


def _clave(t: Optional[Tuberia]):
    return None if t is None else (t.material, t.clase, t.nominal, round(t.di_mm, 3))


def _unitario(nodo) -> Optional[Emisor]:
    e = nodo.emisor
    k = em.n_emisores(nodo)
    if e is None or k <= 1 or e.q_nom_lh <= 0:
        return e
    return e.escalado(e.q_nom_lh / k)


def laterales_de(red: Red) -> List[LateralDibujado]:
    """Todos los laterales de la red, con lo que hace falta para verificarlos."""
    padre = red.arbol()
    salida = []
    for su in su_mod.identificar(red, padre):
        for lat in su.laterales:
            if not lat.tramos:
                continue
            emis = [red.nodos[n] for n in lat.emisores
                    if red.nodos[n].tipo == TipoNodo.EMISOR and red.nodos[n].emisor is not None]
            cuenta = Counter(n.emisor.nombre for n in emis)
            emisor = None
            if cuenta:
                nombre = cuenta.most_common(1)[0][0]
                emisor = _unitario(next(n for n in emis if n.emisor.nombre == nombre))
            entrada = red.nodos[lat.entrada]
            lejano = max(lat.nodos, key=lambda n: (red.nodos[n].x - entrada.x) ** 2
                         + (red.nodos[n].y - entrada.y) ** 2)
            dz = (red.nodos[lejano].cota or 0.0) - (entrada.cota or 0.0)
            tuberia = next((red.tramos[t].tuberia for t in lat.tramos
                            if red.tramos[t].tuberia is not None), None)
            salida.append(LateralDibujado(
                entrada=lat.entrada, subunidad=su.id, tramos=list(lat.tramos),
                n_emisores=lat.n_emisores, longitud=lat.longitud,
                pendiente_pct=100.0 * dz / lat.longitud if lat.longitud > 0 else 0.0,
                emisor=emisor, tuberia=tuberia,
                por_tramo={t: red.tramos[t].tuberia for t in lat.tramos},
            ))
    return salida


def alcance(red: Red, id_tramo: str, modo: str = LATERAL,
            todos: Optional[List[LateralDibujado]] = None) -> Tuple[List[LateralDibujado], str]:
    """Los laterales a los que llega el cambio, o ([], por qué no)."""
    todos = todos if todos is not None else laterales_de(red)
    propio = next((lat for lat in todos if id_tramo in lat.tramos), None)
    if propio is None:
        t = red.tramos.get(id_tramo)
        tipo = t.tipo.value if t is not None else "desconocido"
        return [], (tr("El tramo {id_tramo} no es de un lateral (es {tipo}). Haga clic sobre un lateral.").format(id_tramo=id_tramo, tipo=tipo))
    if modo == SUBUNIDAD:
        return [lat for lat in todos if lat.subunidad == propio.subunidad], ""
    if modo == IGUALES:
        return [lat for lat in todos if _clave(lat.tuberia) == _clave(propio.tuberia)], ""
    return [propio], ""


@dataclass
class Evaluacion:
    tuberia: Tuberia
    total: int
    cumplen: int
    peor: Optional[ResultadoLateral] = None
    peor_entrada: str = ""
    largo_maximo: Optional[float] = None    # del lateral peor, con esta tubería
    velocidad_max: float = 0.0
    mensajes: List[str] = field(default_factory=list)

    @property
    def todos_cumplen(self) -> bool:
        return self.total > 0 and self.cumplen == self.total


def evaluar(laterales: Sequence[LateralDibujado], tuberia: Tuberia,
            parametros: ParametrosProyecto, conexion: str = "on_line") -> Evaluacion:
    """Cómo quedan esos laterales con esa tubería."""
    ev = Evaluacion(tuberia=tuberia, total=0, cumplen=0)
    peor_uso = -1.0
    for lat in laterales:
        if lat.emisor is None or lat.n_emisores <= 0 or lat.separacion <= 0:
            continue
        r = verificar_lateral(lat.emisor, lat.n_emisores, lat.separacion, tuberia,
                              lat.pendiente_pct, parametros, conexion)
        ev.total += 1
        v = tuberia.velocidad(r.q_total_m3s)
        ev.velocidad_max = max(ev.velocidad_max, v)
        if r.cumple and v <= parametros.v_max:
            ev.cumplen += 1
        uso = r.dh_total / r.dh_admisible if r.dh_admisible > 0 else 0.0
        if uso > peor_uso:
            peor_uso, ev.peor, ev.peor_entrada = uso, r, lat.entrada
            peor_lat = lat
    if ev.peor is not None:
        ev.largo_maximo = _largo_maximo(peor_lat, tuberia, parametros, conexion)
        ev.mensajes = list(ev.peor.mensajes)
    return ev


def _largo_maximo(lat: LateralDibujado, tuberia: Tuberia, parametros: ParametrosProyecto,
                  conexion: str) -> float:
    """Largo máximo del lateral con su emisor, separación y pendiente."""
    def cumple(n):
        return verificar_lateral(lat.emisor, n, lat.separacion, tuberia, lat.pendiente_pct,
                                 parametros, conexion).cumple

    if not cumple(1):
        return 0.0
    lo, hi = 1, 5000
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if cumple(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo * lat.separacion


def comparar(laterales: Sequence[LateralDibujado], candidatas: Sequence[Tuberia],
             parametros: ParametrosProyecto, conexion: str = "on_line") -> List[Evaluacion]:
    return [evaluar(laterales, t, parametros, conexion) for t in candidatas]


def cambios(laterales: Sequence[LateralDibujado], tuberia: Tuberia) -> Dict[str, Tuberia]:
    """{tramo: tubería} de los tramos de esos laterales que no la llevan ya."""
    salida = {}
    objetivo = _clave(tuberia)
    for lat in laterales:
        for tid in lat.tramos:
            if _clave(lat.por_tramo.get(tid, lat.tuberia)) != objetivo:
                salida[tid] = tuberia
    return salida
