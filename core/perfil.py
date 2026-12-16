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
from .i18n import tr
from .i18n import tr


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
    # --- para leer el perfil sin ir a la tabla (0.119.0) ----------------------
    es_valvula: bool = False
    #: «PVC 200 mm C-5» de la tubería, o la etiqueta de la válvula o la bomba
    rotulo: str = ""
    #: pérdida del tramo, m (negativa en una bomba: es lo que sube)
    perdida: Optional[float] = None
    caudal_ls: Optional[float] = None
    velocidad: Optional[float] = None


@dataclass
class Accesorio:
    """Una ventosa, purga o calderín sobre el perfil."""

    s: float
    cota: float
    tipo: str                     # «ventosa» | «purga» | «calderin» | «alivio»
    etiqueta: str = ""
    #: de una ventosa: «expulsora», «admision_expulsion» o «combinada»
    clase: str = ""


@dataclass
class Perfil:
    puntos: List[PuntoPerfil] = field(default_factory=list)
    tramos: List[TramoPerfil] = field(default_factory=list)
    terreno: List[Tuple[float, float]] = field(default_factory=list)
    titulo: str = ""
    avisos: List[str] = field(default_factory=list)
    # --- lo que completa `completar`: el perfil de la conducción -------------
    #: línea piezométrica de cada turno: {«T2»: [(s, carga)]}
    lineas_turno: Dict[str, List[Tuple[float, float]]] = field(default_factory=dict)
    turno_critico: str = ""
    #: carga con la red parada y la bomba en cierre: [(s, carga)]
    estatica: List[Tuple[float, float]] = field(default_factory=list)
    #: envolvente del golpe de ariete (parada de bomba): [(s, carga)]
    ariete_max: List[Tuple[float, float]] = field(default_factory=list)
    ariete_min: List[Tuple[float, float]] = field(default_factory=list)
    ariete_texto: str = ""
    #: lo que aguanta la clase de cada tramo: [(s0, carga0, s1, carga1)]
    limite_pn: List[Tuple[float, float, float, float]] = field(default_factory=list)
    accesorios: List[Accesorio] = field(default_factory=list)
    #: lo que suben las bombas de la ruta, m
    altura_bombas: float = 0.0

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

    def rango_z(self, margen: float = 0.05, capas: Optional[set] = None) -> Tuple[float, float]:
        """(mín, máx) de cota para el eje. `capas`: las series que se dibujan
        («turnos», «estatica», «ariete», «pn»); None, todas."""
        def ver(nombre):
            return capas is None or nombre in capas

        valores = [p.cota for p in self.puntos]
        valores += [z for _, z in self.terreno]
        valores += [p.piezometrica for p in self.puntos if p.piezometrica is not None]
        if ver("turnos"):
            valores += [z for serie in self.lineas_turno.values() for _, z in serie]
        if ver("estatica"):
            valores += [z for _, z in self.estatica]
        if ver("ariete"):
            valores += [z for _, z in self.ariete_max] + [z for _, z in self.ariete_min]
        if ver("pn"):
            valores += [z for a in self.limite_pn for z in (a[1], a[3])]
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
        """Lo que se pierde en la ruta: carga en el arranque más lo que dan las
        bombas, menos la carga al final. Antes no se sumaban las bombas y, con
        bombeo, salía negativa (la bomba da más de lo que se pierde)."""
        if self.vacio:
            return None
        a, b = self.puntos[0].piezometrica, self.puntos[-1].piezometrica
        if a is None or b is None:
            return None
        return a + self.altura_bombas - b

    def franjas(self) -> List[Tuple[float, float, str]]:
        """Los trechos seguidos de una misma tubería: [(s0, s1, rótulo)]."""
        salida: List[Tuple[float, float, str]] = []
        for t in self.tramos:
            if t.es_bomba or t.es_valvula or t.s_fin <= t.s_ini or not t.rotulo:
                continue
            if salida and salida[-1][2] == t.rotulo and abs(salida[-1][1] - t.s_ini) < 1e-6:
                salida[-1] = (salida[-1][0], t.s_fin, t.rotulo)
            else:
                salida.append((t.s_ini, t.s_fin, t.rotulo))
        return salida

    def saltos(self, minimo: float = 0.5) -> List[Tuple[float, str, float, float]]:
        """Las válvulas y bombas de la ruta que mueven la carga más de `minimo`:
        [(s, rótulo, carga antes, carga después)]."""
        salida = []
        for a, b, t in zip(self.puntos, self.puntos[1:], self.tramos):
            if not (t.es_bomba or t.es_valvula):
                continue
            ha, hb = a.piezometrica, b.piezometrica
            if ha is None or hb is None or abs(hb - ha) < minimo:
                continue
            salida.append((t.s_ini, t.rotulo or t.id, ha, hb))
        return salida

    def en(self, s: float) -> Optional[dict]:
        """Lo que hay en la abscisa `s`: cota, carga, presión y tramo."""
        pts = self.puntos
        if len(pts) < 2:
            return None
        s = max(0.0, min(self.largo, float(s)))
        for a, b, t in zip(pts, pts[1:], self.tramos):
            if b.s <= a.s or not (a.s <= s <= b.s):
                continue
            f = (s - a.s) / (b.s - a.s)
            cota = _cota_en(self, s)
            if self.terreno:
                cota = _interpolar_serie(self.terreno, s, cota)
            ha, hb = a.piezometrica, b.piezometrica
            carga = None if ha is None or hb is None else ha + (hb - ha) * f
            tubo = a.cota + (b.cota - a.cota) * f
            return {"s": s, "cota": cota, "carga": carga,
                    "presion": None if carga is None else carga - tubo,
                    "tramo": t.id, "rotulo": t.rotulo, "caudal_ls": t.caudal_ls,
                    "velocidad": t.velocidad, "nodo": a.nodo if f < 0.5 else b.nodo}
        return None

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
        perfil.avisos.append(tr("La ruta está vacía o su nodo inicial no existe."))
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
            perfil.avisos.append(tr("El tramo {tid} no está en la red; la ruta se corta ahí.").format(tid=tid))
            break
        siguiente = t.nodo_fin if t.nodo_ini == actual else t.nodo_ini
        if siguiente not in red.nodos:
            perfil.avisos.append(tr("El tramo {tid} apunta al nodo {siguiente}, que no existe.").format(tid=tid, siguiente=siguiente))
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
                es_valvula=bool(getattr(t, "es_valvula", False)),
                rotulo=rotulo_tramo(t),
                perdida=t.hf,
                caudal_ls=None if t.caudal_m3s is None else abs(t.caudal_m3s) * 1000.0,
                velocidad=t.velocidad,
            )
        )
        if t.tipo == TipoTramo.BOMBA and t.hf is not None:
            perfil.altura_bombas += -t.hf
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
            tr("La red todavía no tiene resultados: solo se dibuja el terreno. "
            "Calcule y vuelva a abrir el perfil.")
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
            tr("No hay camino desde la fuente hasta el tramo {id_tramo}. Compruebe con «Verificar red» que no esté desconectado.").format(id_tramo=id_tramo)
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


# ---------------------------------------------------------------------------
# el perfil de la conducción: turnos, estática, golpe de ariete, clase
# ---------------------------------------------------------------------------


def _interpolar_serie(serie: Sequence[Tuple[float, float]], s: float, defecto: float) -> float:
    for (s0, z0), (s1, z1) in zip(serie, serie[1:]):
        if s0 <= s <= s1:
            return z0 if s1 == s0 else z0 + (z1 - z0) * (s - s0) / (s1 - s0)
    return defecto


def rotulo_tramo(t) -> str:
    """«PVC 200 mm C-5» de una tubería; la etiqueta o el tipo de una válvula;
    «bomba» de una bomba."""
    if getattr(t, "es_bomba", False):
        return "bomba"
    if getattr(t, "es_valvula", False):
        etiqueta = str(getattr(t, "etiqueta", "") or "").strip()
        if etiqueta:
            return etiqueta
        v = getattr(t, "valvula", None)
        return tr("válvula {getattr_v_value_v}").format(getattr_v_value_v=getattr(v, 'value', v) or '').strip()
    tub = getattr(t, "tuberia", None)
    if tub is None:
        return ""
    partes = [str(getattr(tub, "material", "") or ""), str(getattr(tub, "nominal", "") or ""),
              str(getattr(tub, "clase", "") or "")]
    return " ".join(x for x in partes if x)


def _cota_en(perfil: Perfil, s: float) -> float:
    pts = perfil.puntos
    for a, b in zip(pts, pts[1:]):
        if a.s <= s <= b.s:
            t = 0.0 if b.s == a.s else (s - a.s) / (b.s - a.s)
            return a.cota + (b.cota - a.cota) * t
    return pts[-1].cota if pts else 0.0


def completar(perfil: Perfil, red: Red, redes_turnos: Sequence = (),
              cargas_estaticas: Optional[Dict[str, float]] = None,
              escenario=None, accesorios: Sequence[Tuple[str, float, float, str, str]] = (),
              turno_critico: Optional[int] = None) -> Perfil:
    """Le pone al perfil lo que hace falta para juzgar la conducción.

    * `redes_turnos`: [(turno, red calculada del turno)]: una línea
      piezométrica por turno, en los nodos de la ruta que riegan en él.
    * `cargas_estaticas`: {nodo: carga} con la red parada y la bomba en cierre
      (`presiones.cargas_estaticas`).
    * `escenario`: el golpe de ariete de la parada de bomba
      (`ariete.EscenarioAriete`), ya con la protección elegida: la envolvente
      es la piezométrica más la sobrepresión y menos la depresión, en los
      tramos de su conducción; por debajo nunca más de 10 m bajo el terreno
      (el vacío).
    * `accesorios`: [(tramo, x, y, tipo, etiqueta)]: se proyectan sobre su
      tramo en la ruta.
    """
    from .presiones import pn_mca

    if perfil.vacio:
        return perfil

    # una línea por turno
    for numero, r in redes_turnos or ():
        serie = []
        for p in perfil.puntos:
            n = r.nodos.get(p.nodo)
            if n is None or n.presion is None:
                continue
            serie.append((p.s, n.carga if n.carga is not None else n.cota + n.presion))
        if len(serie) >= 2:
            perfil.lineas_turno[f"T{numero}"] = serie
    if turno_critico:
        perfil.turno_critico = f"T{turno_critico}"

    if cargas_estaticas:
        perfil.estatica = [(p.s, cargas_estaticas[p.nodo]) for p in perfil.puntos
                           if p.nodo in cargas_estaticas]

    # la clase de cada tubería, tramo a tramo
    for a, b, tp in zip(perfil.puntos, perfil.puntos[1:], perfil.tramos):
        t = red.tramos.get(tp.id)
        pn = pn_mca(t) if t is not None and t.tuberia is not None else None
        if pn is not None and tp.s_fin > tp.s_ini:
            perfil.limite_pn.append((a.s, a.cota + pn, b.s, b.cota + pn))

    # envolvente del golpe de ariete en los tramos de la conducción
    if escenario is not None:
        suyos = set(escenario.tramos)
        sube = escenario.p_max - escenario.p_trabajo_max
        baja = escenario.p_trabajo_min - escenario.p_min
        maxima, minima = [], []
        for a, b, tp in zip(perfil.puntos, perfil.puntos[1:], perfil.tramos):
            if tp.id not in suyos:
                continue
            for p in (a, b):
                h = p.piezometrica
                if h is None:
                    continue
                if not maxima or maxima[-1][0] != p.s:
                    maxima.append((p.s, h + sube))
                    minima.append((p.s, max(h - baja, p.cota - 10.0)))
        if len(maxima) >= 2:
            perfil.ariete_max, perfil.ariete_min = maxima, minima
            perfil.ariete_texto = (
                f"{escenario.ver_maniobra()}: ±{sube:.1f}/{baja:.1f} m"
                + ("" if escenario.proteccion in ("", "ninguna")
                   else tr(" con {escenario_protecci}").format(escenario_protecci=escenario.proteccion.replace('_', ' y '))))

    # cada accesorio, proyectado sobre su tramo en el sentido de la ruta
    extremos = {tp.id: (a, b, tp) for a, b, tp in
                zip(perfil.puntos, perfil.puntos[1:], perfil.tramos)}
    for tid, x, y, tipo, etiqueta, *resto in accesorios or ():
        clase = str(resto[0]) if resto else ""
        if tid not in extremos:
            continue
        a, b, tp = extremos[tid]
        na, nb = red.nodos.get(a.nodo), red.nodos.get(b.nodo)
        fraccion = 0.0
        if na is not None and nb is not None:
            dx, dy = nb.x - na.x, nb.y - na.y
            largo2 = dx * dx + dy * dy
            if largo2 > 0:
                fraccion = ((x - na.x) * dx + (y - na.y) * dy) / largo2
        s = tp.s_ini + (tp.s_fin - tp.s_ini) * max(0.0, min(1.0, fraccion))
        perfil.accesorios.append(Accesorio(s, _cota_en(perfil, s), tipo, etiqueta, clase))
    perfil.accesorios.sort(key=lambda a: a.s)
    return perfil


def ruta_hasta_nodo(red: Red, nodo: str) -> Optional[Tuple[List[str], str]]:
    """Camino de la fuente hasta un nodo: (tramos en orden, nodo inicial)."""
    padre = red.arbol()
    enlace = padre.get(nodo)
    if enlace is None:
        return None
    return ruta_desde_fuente(red, enlace[1])
