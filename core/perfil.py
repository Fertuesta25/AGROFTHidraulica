"""Perfil longitudinal de una ruta de la red: terreno y línea piezométrica.

Es el dibujo con el que se defiende un diseño de riego: en el eje horizontal la
distancia desde la fuente, y encima, el terreno y la línea de carga. Donde las
dos se juntan la presión se acabó, y eso se ve antes en el perfil que en una
tabla de dos mil filas.

Este módulo solo calcula las series; el dibujo va en `gui/perfil.py`. Así el
cálculo se prueba sin abrir una ventana.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .red import TIPOS_FUENTE, Red, TipoTramo


@dataclass
class PuntoPerfil:
    """Un nodo de la ruta, con su abscisa y lo que el cálculo le dio."""

    s: float                      # distancia desde el arranque, m
    nodo: str
    cota: float
    carga: Optional[float] = None      # m.s.n.m.
    presion: Optional[float] = None    # m.c.a.
    consumo: bool = False
    #: Reservorio, tanque o punto de bombeo: un nivel de agua impuesto. Su
    #: presión es CERO por definición —es la superficie libre—, así que
    #: incluirlo entre las presiones del perfil hace que el mínimo sea siempre
    #: la fuente y tape el mínimo que de verdad importa, el del punto peor
    #: servido de la ruta.
    fuente: bool = False

    @property
    def piezometrica(self) -> Optional[float]:
        if self.carga is not None:
            return self.carga
        if self.presion is None:
            return None
        return self.cota + self.presion


@dataclass
class TramoPerfil:
    id: str
    tipo: str
    s_ini: float
    s_fin: float
    es_bomba: bool = False


@dataclass
class Perfil:
    puntos: List[PuntoPerfil] = field(default_factory=list)
    tramos: List[TramoPerfil] = field(default_factory=list)
    terreno: List[Tuple[float, float]] = field(default_factory=list)
    titulo: str = ""
    avisos: List[str] = field(default_factory=list)

    # -- rangos, para que quien dibuje no los recalcule ---------------------

    @property
    def vacio(self) -> bool:
        return len(self.puntos) < 2

    @property
    def largo(self) -> float:
        return self.puntos[-1].s if self.puntos else 0.0

    @property
    def con_resultados(self) -> bool:
        return any(p.piezometrica is not None for p in self.puntos)

    def rango_z(self, margen: float = 0.05) -> Tuple[float, float]:
        valores = [p.cota for p in self.puntos]
        valores += [z for _, z in self.terreno]
        valores += [p.piezometrica for p in self.puntos if p.piezometrica is not None]
        if not valores:
            return (0.0, 1.0)
        lo, hi = min(valores), max(valores)
        if hi - lo < 1e-6:
            return (lo - 1.0, hi + 1.0)
        holgura = (hi - lo) * margen
        return (lo - holgura, hi + holgura)

    @property
    def desnivel(self) -> float:
        """Cota final menos inicial. Positivo = la ruta sube."""
        if self.vacio:
            return 0.0
        return self.puntos[-1].cota - self.puntos[0].cota

    def _con_presion(self) -> List[PuntoPerfil]:
        """Los puntos cuya presión significa algo.

        Se dejan fuera las fuentes: su presión es cero porque ahí el agua está
        en su superficie libre, no porque falte carga. Si la ruta no tiene más
        que fuentes se devuelven igual, que es mejor que no decir nada.
        """
        con = [p for p in self.puntos if p.presion is not None]
        utiles = [p for p in con if not p.fuente]
        return utiles or con

    @property
    def presion_minima(self) -> Optional[PuntoPerfil]:
        con = self._con_presion()
        return min(con, key=lambda p: p.presion) if con else None

    @property
    def presion_maxima(self) -> Optional[PuntoPerfil]:
        con = self._con_presion()
        return max(con, key=lambda p: p.presion) if con else None

    @property
    def perdida_total(self) -> Optional[float]:
        """Carga en el arranque menos carga al final, sin contar las bombas."""
        if self.vacio:
            return None
        a, b = self.puntos[0].piezometrica, self.puntos[-1].piezometrica
        if a is None or b is None:
            return None
        return a - b

    def a_filas(self) -> List[List[str]]:
        """Tabla lista para copiar al portapapeles o guardar como CSV."""
        filas = [["s_m", "nodo", "cota_m", "piezometrica_m", "presion_mca"]]
        for p in self.puntos:
            filas.append(
                [
                    f"{p.s:.2f}",
                    p.nodo,
                    f"{p.cota:.3f}",
                    "" if p.piezometrica is None else f"{p.piezometrica:.3f}",
                    "" if p.presion is None else f"{p.presion:.2f}",
                ]
            )
        return filas


def _es_fuente(nodo) -> bool:
    """Nivel de agua impuesto: reservorio, tanque, bombeo o carga fija."""
    return nodo.tipo in TIPOS_FUENTE or nodo.carga_fija is not None


def ruta_desde_fuente(red: Red, id_tramo: str) -> Optional[Tuple[List[str], str]]:
    """Camino de la fuente hasta el tramo dado. (tramos en orden, nodo inicial).

    Se sube por el árbol desde el extremo de aguas abajo del tramo hasta llegar
    a la raíz, que es lo que interesa ver: la presión en un punto depende de
    todo lo que el agua recorrió para llegar hasta él, no del tramo suelto.
    """
    t = red.tramos.get(id_tramo)
    if t is None:
        return None
    padre = red.arbol()
    abajo = None
    for extremo in (t.nodo_ini, t.nodo_fin):
        enlace = padre.get(extremo)
        if enlace is not None and enlace[1] == id_tramo:
            abajo = extremo
    if abajo is None:
        return None
    cadena: List[str] = []
    nodo = abajo
    while True:
        enlace = padre.get(nodo)
        if enlace is None:
            break
        cadena.append(enlace[1])
        nodo = enlace[0]
    cadena.reverse()
    return (cadena, nodo) if cadena else None


def perfil_de_ruta(
    red: Red,
    ids_tramos: Sequence[str],
    inicio: str,
    terreno: Optional[Sequence[Tuple[float, float]]] = None,
    titulo: str = "",
) -> Perfil:
    """Series del perfil recorriendo los tramos en el orden dado.

    `terreno` es el muestreo fino del MDE a lo largo de la misma traza, cuando
    lo hay: sin él el terreno se dibuja uniendo las cotas de los nodos, que en
    un lateral con emisores cada 5 m ya es bastante fiel.
    """
    perfil = Perfil(titulo=titulo)
    if not ids_tramos or inicio not in red.nodos:
        perfil.avisos.append("La ruta está vacía o su nodo inicial no existe.")
        return perfil

    nodo = red.nodos[inicio]
    perfil.puntos.append(
        PuntoPerfil(
            s=0.0,
            nodo=nodo.id,
            cota=nodo.cota,
            carga=nodo.carga,
            presion=nodo.presion,
            consumo=nodo.es_consumo,
            fuente=_es_fuente(nodo),
        )
    )
    s = 0.0
    actual = inicio
    for tid in ids_tramos:
        t = red.tramos.get(tid)
        if t is None:
            perfil.avisos.append(f"El tramo {tid} no está en la red; la ruta se corta ahí.")
            break
        siguiente = t.nodo_fin if t.nodo_ini == actual else t.nodo_ini
        if siguiente not in red.nodos:
            perfil.avisos.append(f"El tramo {tid} apunta al nodo {siguiente}, que no existe.")
            break
        s_ini = s
        # Ni la bomba ni la válvula tienen longitud: en EPANET son puntos, y en
        # el perfil se dibujan como un salto vertical en la misma abscisa. Se
        # dibujan con dos clics —hacen falta dos nodos— y de ahí les queda una
        # longitud de dibujo que no es tubería y no debe correr el perfil.
        s += 0.0 if (t.es_bomba or t.es_valvula) else (t.longitud or 0.0)
        perfil.tramos.append(
            TramoPerfil(
                id=tid,
                tipo=getattr(t.tipo, "value", str(t.tipo)),
                s_ini=s_ini,
                s_fin=s,
                es_bomba=t.tipo == TipoTramo.BOMBA,
            )
        )
        destino = red.nodos[siguiente]
        perfil.puntos.append(
            PuntoPerfil(
                s=s,
                nodo=destino.id,
                cota=destino.cota,
                carga=destino.carga,
                presion=destino.presion,
                consumo=destino.es_consumo,
                fuente=_es_fuente(destino),
            )
        )
        actual = siguiente

    if terreno:
        perfil.terreno = [(float(a), float(b)) for a, b in terreno]
    if not perfil.con_resultados:
        perfil.avisos.append(
            "La red todavía no tiene resultados: solo se dibuja el terreno. "
            "Calcule y vuelva a abrir el perfil."
        )
    return perfil


def perfil_hasta(
    red: Red,
    id_tramo: str,
    terreno: Optional[Sequence[Tuple[float, float]]] = None,
) -> Perfil:
    """Perfil desde la fuente hasta el tramo indicado."""
    ruta = ruta_desde_fuente(red, id_tramo)
    if ruta is None:
        p = Perfil()
        p.avisos.append(
            f"No hay camino desde la fuente hasta el tramo {id_tramo}. "
            "Compruebe con «Verificar red» que no esté desconectado."
        )
        return p
    tramos, inicio = ruta
    return perfil_de_ruta(
        red, tramos, inicio, terreno, titulo=f"{inicio} → {id_tramo}"
    )


def coordenadas_ruta(
    red: Red, ids_tramos: Sequence[str], inicio: str, geometrias: Dict[str, list]
) -> List[Tuple[float, float]]:
    """Traza de la ruta en el plano, para poder muestrear el MDE sobre ella.

    Cada tramo puede venir dibujado en cualquier sentido, así que se orienta
    según por qué extremo se llega a él.
    """
    salida: List[Tuple[float, float]] = []
    actual = inicio
    for tid in ids_tramos:
        t = red.tramos.get(tid)
        pts = list(geometrias.get(tid) or [])
        if t is None or len(pts) < 2:
            continue
        nodo = red.nodos.get(actual)
        if nodo is not None:
            d_ini = (pts[0][0] - nodo.x) ** 2 + (pts[0][1] - nodo.y) ** 2
            d_fin = (pts[-1][0] - nodo.x) ** 2 + (pts[-1][1] - nodo.y) ** 2
            if d_fin < d_ini:
                pts.reverse()
        salida.extend(pts if not salida else pts[1:])
        actual = t.nodo_fin if t.nodo_ini == actual else t.nodo_ini
    return salida
