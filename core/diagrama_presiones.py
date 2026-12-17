"""Diagrama de presiones del lateral y del portalateral críticos.

Puro Python. Arma los datos de los dos dibujos clásicos de la subunidad: la
presión a lo largo de una tubería con salidas (P₀/γ a la entrada, Pₙ/γ al
final y la pérdida entre ellos) y el caudal que va quedando en cada tramo
(n·q, (n−1)·q … q).

* **Lateral crítico**: el que tiene el emisor de menor presión de la
  subunidad. Un lateral equivalente (un solo tramo que agrupa N emisores) se
  despliega en sus N emisores con la misma fórmula que da su presión mínima
  (`emisores.presiones_equivalente`).
* **Portalateral crítico**: el camino desde la cabecera de la subunidad hasta
  la entrada de ese lateral, prolongado hasta el final del portalateral. Cada
  salida es un lateral, con el caudal que se lleva.

Con un emisor autocompensante el caudal de cada emisor se queda plano aunque
la presión baje, mientras esté en su rango: por eso el diagrama lleva también
el caudal por salida, que es donde se ve la diferencia.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import emisores as em
from .red import Red, TipoNodo, TipoTramo
from .i18n import tr

LATERAL, PORTALATERAL = "lateral", "portalateral"
#: Más puntos no se ven y cuestan: un lateral equivalente de muchos emisores se
#: muestrea y cada punto representa a varios.
MAX_PUNTOS = 400


@dataclass
class Punto:
    x: float                      # m desde la entrada
    presion: float                # m.c.a.
    cota: float = 0.0
    nodo: str = ""
    #: lo que sale ahí: un emisor (L/h) en el lateral, un lateral (L/s) en el
    #: portalateral; None si no sale nada (un codo, la entrada)
    q_salida: Optional[float] = None
    n: int = 0                    # emisores o laterales que representa


@dataclass
class TramoTuberia:
    """Un trozo de la tubería con el mismo diámetro (una telescópica tiene varios)."""

    desde: float                  # m desde la entrada
    hasta: float
    material: str = ""
    nominal: str = ""
    clase: str = ""
    di_mm: float = 0.0
    de_mm: float = 0.0            # diámetro exterior (el DN de una tubería en mm)

    @property
    def largo(self) -> float:
        return self.hasta - self.desde

    @property
    def diametro(self) -> str:
        """El diámetro como se dibuja: en mm. Una tubería que el catálogo da en
        pulgadas («3"») se muestra con su DN en mm, el exterior («Ø90»), como
        en los planos y la presentación del proyecto; las que ya van en mm, igual."""
        nominal = (self.nominal or "").strip()
        if self.de_mm > 0 and '"' in nominal:
            return f"Ø{self.de_mm:g}"
        return nominal

    @property
    def nombre(self) -> str:
        """«PVC Ø63 C-10», «PE riego 16 mm»."""
        return " ".join(x for x in (self.material, self.diametro, self.clase) if x).strip()

    @property
    def con_di(self) -> str:
        """«PVC 2" C-10 (DI 54.2 mm)»."""
        return self.nombre + (f" (DI {self.di_mm:.1f} mm)" if self.di_mm > 0 else "")

    @property
    def etiqueta(self) -> str:
        """Lo que va en el dibujo: diámetro nominal y largo, «3"/48 m»."""
        return f"{self.diametro or self.nombre}/{self.largo:.1f} m"

    def texto(self, corto: bool = False) -> str:
        if corto:
            return f"{self.diametro or self.nombre} · {self.largo:.0f} m"
        return f"{self.con_di} {self.largo:.1f} m"


def _anotar_tuberia(d: "Diagrama", tramo, desde: float) -> None:
    """Suma el tramo a la lista de diámetros, juntando los iguales seguidos."""
    tub = getattr(tramo, "tuberia", None)
    hasta = desde + (tramo.longitud or 0.0)
    if tub is None:
        return
    clave = (tub.material, tub.nominal, round(tub.di_mm, 2))
    ultimo = d.tuberias[-1] if d.tuberias else None
    if ultimo is not None and (ultimo.material, ultimo.nominal, round(ultimo.di_mm, 2)) == clave \
            and abs(ultimo.hasta - desde) < 1e-6:
        ultimo.hasta = hasta
        return
    d.tuberias.append(TramoTuberia(desde, hasta, tub.material, tub.nominal,
                                   getattr(tub, "clase", "") or "", tub.di_mm,
                                   float(getattr(tub, "de_mm", 0.0) or 0.0)))


@dataclass
class Diagrama:
    que: str                      # LATERAL o PORTALATERAL
    subunidad: str
    entrada: str                  # nodo de entrada
    final: str = ""
    puntos: List[Punto] = field(default_factory=list)
    #: caudal en cada tramo entre el punto i y el i+1 (la entrada es el punto 0)
    q_tramos: List[float] = field(default_factory=list)
    unidad_q: str = "L/h"
    n_salidas: int = 0            # emisores o laterales
    hf: float = 0.0               # pérdida de carga de entrada a final, m
    #: del emisor (solo en el lateral)
    emisor: str = ""
    p_min_emisor: Optional[float] = None
    p_max_emisor: Optional[float] = None
    autocompensante: bool = False
    nodo_critico: str = ""
    notas: List[str] = field(default_factory=list)
    #: los diámetros a lo largo, de la entrada al final
    tuberias: List[TramoTuberia] = field(default_factory=list)

    @property
    def vacio(self) -> bool:
        return len(self.puntos) < 2

    def etiqueta_tuberias(self) -> str:
        """«20 mm/100 m», o en una telescópica «Ø90/9 m + Ø75/42 m + Ø63/98 m»."""
        return " + ".join(t.etiqueta for t in self.tuberias)

    def texto_tuberias(self) -> str:
        """«PE riego 16 mm (DI 13.8 mm), L = 59.5 m», o en una telescópica el
        largo total y sus tramos unidos con «+»."""
        if not self.tuberias:
            return ""
        if len(self.tuberias) == 1:
            return f"{self.tuberias[0].con_di}, L = {self.largo:.1f} m"
        return (tr("L = {largo:.1f} m en {len_self_tuberias} diámetros: ").format(largo=self.largo, len_self_tuberias=len(self.tuberias))
                + " + ".join(t.texto() for t in self.tuberias))

    @property
    def largo(self) -> float:
        return self.puntos[-1].x if self.puntos else 0.0

    @property
    def p_entrada(self) -> Optional[float]:
        return self.puntos[0].presion if self.puntos else None

    @property
    def p_final(self) -> Optional[float]:
        return self.puntos[-1].presion if self.puntos else None

    @property
    def minimo(self) -> Optional[Punto]:
        return min(self.puntos, key=lambda p: p.presion) if self.puntos else None

    @property
    def maximo(self) -> Optional[Punto]:
        return max(self.puntos, key=lambda p: p.presion) if self.puntos else None

    @property
    def dz(self) -> float:
        """Desnivel de la entrada al final (+ sube)."""
        return self.puntos[-1].cota - self.puntos[0].cota if self.puntos else 0.0

    @property
    def p_media(self) -> Optional[float]:
        """La media de las salidas, pesada por lo que representa cada una: en el
        lateral, hm; en el portalateral, la presión del lateral medio (hol)."""
        salidas = [p for p in self.puntos if p.q_salida is not None]
        peso = sum(max(1, p.n) for p in salidas)
        if not salidas or peso <= 0:
            return None
        return sum(p.presion * max(1, p.n) for p in salidas) / peso

    @property
    def caudales(self) -> List[float]:
        return [p.q_salida for p in self.puntos if p.q_salida is not None]

    @property
    def q_entrada(self) -> Optional[float]:
        return self.q_tramos[0] if self.q_tramos else None

    def filas(self) -> List[Tuple]:
        """Para copiar o exportar: x, cota, presión, caudal del tramo que llega, salida."""
        salida = []
        for i, p in enumerate(self.puntos):
            q_tramo = self.q_tramos[i - 1] if 0 < i <= len(self.q_tramos) else None
            salida.append((p.nodo, round(p.x, 2), round(p.cota, 2), round(p.presion, 3),
                           None if q_tramo is None else round(q_tramo, 3),
                           None if p.q_salida is None else round(p.q_salida, 3), p.n))
        return salida


@dataclass
class LateralEnSuperficie:
    """Un lateral de la subunidad, puesto sobre el portalateral."""

    u: float                      # m desde la cabecera, por el portalateral
    lado: int                     # +1 o −1: a qué lado del portalateral sale
    diagrama: Diagrama


@dataclass
class Punto3D:
    lateral: int                  # índice en `Superficie.laterales`
    punto: int                    # índice en el diagrama de ese lateral
    presion: float
    q: Optional[float] = None


@dataclass
class Superficie:
    """La subunidad como en el dibujo de los textos: el portalateral (la
    distribuidora o terciaria), sus laterales y la superficie de presiones
    sobre ellos, con Ho, hol, hm, hmín y qmáx, qm, qmín."""

    subunidad: str
    cabecera: str = ""
    largo_portalateral: float = 0.0
    portalateral: Optional[Diagrama] = None
    laterales: List[LateralEnSuperficie] = field(default_factory=list)
    n_laterales_subunidad: int = 0
    ho: Optional[float] = None    # presión a la entrada del portalateral
    hol: Optional[int] = None     # el lateral de presión media del portalateral
    hm: float = 0.0               # presión media de los emisores
    p_hm: Optional[Punto3D] = None    # el emisor más cercano a hm
    p_min: Optional[Punto3D] = None
    p_max: Optional[Punto3D] = None
    q_max: Optional[Punto3D] = None
    q_min: Optional[Punto3D] = None
    qm: Optional[float] = None
    emisor: str = ""
    autocompensante: bool = False
    p_min_emisor: Optional[float] = None
    notas: List[str] = field(default_factory=list)

    @property
    def vacio(self) -> bool:
        return not self.laterales

    @property
    def largo_lateral(self) -> float:
        return max((lin.diagrama.largo for lin in self.laterales), default=0.0)

    def punto(self, p: Optional[Punto3D]):
        """(u, v con signo, presión) de un punto, para dibujarlo."""
        if p is None:
            return None
        lat = self.laterales[p.lateral]
        pt = lat.diagrama.puntos[p.punto]
        return lat.u, lat.lado * pt.x, pt.presion

    @property
    def hol_presion(self) -> Optional[float]:
        if self.hol is None:
            return None
        return self.laterales[self.hol].diagrama.p_entrada


@dataclass
class Diagramas:
    subunidad: str
    lateral: Optional[Diagrama] = None
    portalateral: Optional[Diagrama] = None
    superficie: Optional[Superficie] = None
    mensaje: str = ""


# ---------------------------------------------------------------------------
# caminos
# ---------------------------------------------------------------------------


def _hijos(padre) -> Dict[str, List[Tuple[str, str]]]:
    hijos: Dict[str, List[Tuple[str, str]]] = {}
    for nid, enlace in padre.items():
        if enlace is not None:
            hijos.setdefault(enlace[0], []).append((enlace[1], nid))
    return hijos


def _camino(red: Red, padre, hijos, desde: str, por: str, tipos) -> List[str]:
    """Tramos de `desde` hasta `por` y, de ahí, aguas abajo por el de más caudal
    mientras sigan siendo de `tipos`."""
    atras: List[str] = []
    actual = por
    while actual != desde:
        enlace = padre.get(actual)
        if enlace is None:
            return []
        t = red.tramos.get(enlace[1])
        if t is None or t.tipo not in tipos:
            return []
        atras.append(enlace[1])
        actual = enlace[0]
    camino = list(reversed(atras))
    actual, vistos = por, {por}
    while True:
        siguientes = [(tid, h) for tid, h in hijos.get(actual, ())
                      if red.tramos[tid].tipo in tipos and h not in vistos]
        if not siguientes:
            return camino
        tid, h = max(siguientes, key=lambda c: abs(red.tramos[c[0]].caudal_m3s or 0.0))
        camino.append(tid)
        vistos.add(h)
        actual = h


def _presion(nodo) -> Optional[float]:
    """La presión del nodo; en una fuente, su carga menos su cota (el motor le
    da presión cero a un reservorio)."""
    if nodo.tipo in (TipoNodo.RESERVORIO, TipoNodo.TANQUE, TipoNodo.BOMBEO) \
            and nodo.carga is not None:
        return nodo.carga - (nodo.cota or 0.0)
    return nodo.presion


def _lh(q_m3s) -> float:
    return abs(q_m3s or 0.0) * 3_600_000.0


def _unitario(nodo):
    e = nodo.emisor
    n = em.n_emisores(nodo)
    if e is None or n <= 1 or e.q_nom_lh <= 0:
        return e
    return e.escalado(e.q_nom_lh / n)


# ---------------------------------------------------------------------------
# los dos diagramas
# ---------------------------------------------------------------------------


def _diagrama_lateral(red: Red, su, padre, hijos, critico: str) -> Diagrama:
    lat = next((lin for lin in su.laterales if critico in lin.nodos), None)
    d = Diagrama(LATERAL, _nombre(su), entrada=lat.entrada if lat else "", nodo_critico=critico)
    if lat is None:
        d.notas.append(tr("No se encontró el lateral del emisor de menor presión."))
        return d
    ids = _camino(red, padre, hijos, lat.entrada, critico, (TipoTramo.LATERAL,))
    a = red.nodos[lat.entrada]
    if _presion(a) is None or not ids:
        d.notas.append(tr("El lateral no está calculado."))
        return d
    d.puntos.append(Punto(0.0, _presion(a), a.cota or 0.0, a.id))
    x = 0.0
    modelo = None
    for tid in ids:
        t = red.tramos[tid]
        b = red.nodos[t.nodo_fin] if t.nodo_fin in red.nodos else None
        if b is None or b.presion is None:
            d.notas.append(tr("El lateral no está calculado."))
            return d
        unitario = _unitario(b) if b.tipo == TipoNodo.EMISOR else None
        modelo = modelo or unitario
        n_nodo = em.n_emisores(b) if b.tipo == TipoNodo.EMISOR else 0
        q_tramo = _lh(t.caudal_m3s)
        perfil = em.presiones_equivalente(red, t, min(n_nodo, MAX_PUNTOS)) \
            if n_nodo > 1 else None
        if perfil:
            # el lateral equivalente desplegado en sus emisores
            k = len(perfil)
            por_punto = n_nodo / k
            for i, (frac, z, p) in enumerate(perfil):
                d.q_tramos.append(q_tramo * (k - i) / k)
                q_e = unitario.caudal_lh(p) if unitario is not None and p > 0 else None
                d.puntos.append(Punto(x + frac * t.longitud, p, z,
                                      b.id if i == k - 1 else "", q_e, round(por_punto)))
            if k < n_nodo:
                d.notas.append(tr("El lateral equivalente {tid} agrupa {n_nodo} emisores; se dibujan {k} puntos, de {por_punto:.1f} emisores cada uno.").format(tid=tid, n_nodo=n_nodo, k=k, por_punto=por_punto))
            d.n_salidas += n_nodo
        else:
            d.q_tramos.append(q_tramo)
            q_e = em.caudal_por_emisor_lh(b) if b.tipo == TipoNodo.EMISOR else None
            d.puntos.append(Punto(x + t.longitud, b.presion, b.cota or 0.0, b.id,
                                  q_e, n_nodo))
            d.n_salidas += n_nodo
        _anotar_tuberia(d, t, x)
        x += t.longitud
        d.hf += abs(t.hf or 0.0)
    d.final = d.puntos[-1].nodo or ids[-1]
    if modelo is not None:
        d.emisor = modelo.nombre
        d.p_min_emisor = modelo.p_min_mca or None
        d.p_max_emisor = modelo.p_max_mca or None
        d.autocompensante = bool(modelo.autocompensante or modelo.tiene_curva
                                 and modelo.exponente_local() < 0.15)
    if d.autocompensante:
        d.notas.append(
            tr("Emisor autocompensante: mientras la presión esté en su rango el caudal "
            "de cada emisor se queda plano aunque la presión baje a lo largo del "
            "lateral. La presión sigue cayendo igual; lo que no cae es el caudal."))
    return d


def _diagrama_portalateral(red: Red, su, padre, hijos, entrada_lateral: str) -> Diagrama:
    d = Diagrama(PORTALATERAL, _nombre(su), entrada=su.cabecera, unidad_q="L/s")
    ids = _camino(red, padre, hijos, su.cabecera, entrada_lateral, (TipoTramo.PORTALATERAL,))
    if not ids:
        d.notas.append(tr("Los laterales salen directo de la cabecera: no hay portalateral."))
        return d
    cab = red.nodos[su.cabecera]
    if _presion(cab) is None:
        d.notas.append(tr("El portalateral no está calculado."))
        return d

    def salida(nid) -> Tuple[Optional[float], int]:
        laterales = [tid for tid, _h in hijos.get(nid, ())
                     if red.tramos[tid].tipo == TipoTramo.LATERAL]
        if not laterales:
            return None, 0
        return sum(_lh(red.tramos[t].caudal_m3s) for t in laterales) / 3600.0, len(laterales)

    q0, n0 = salida(cab.id)
    d.puntos.append(Punto(0.0, _presion(cab), cab.cota or 0.0, cab.id, q0, n0))
    d.n_salidas += n0
    x = 0.0
    for tid in ids:
        t = red.tramos[tid]
        b = red.nodos.get(t.nodo_fin)
        if b is None or b.presion is None:
            d.notas.append(tr("El portalateral no está calculado."))
            return d
        _anotar_tuberia(d, t, x)
        x += t.longitud
        d.q_tramos.append(_lh(t.caudal_m3s) / 3600.0)
        q, n = salida(b.id)
        d.puntos.append(Punto(x, b.presion, b.cota or 0.0, b.id, q, n))
        d.n_salidas += n
        d.hf += abs(t.hf or 0.0)
    d.final = d.puntos[-1].nodo
    d.nodo_critico = entrada_lateral
    return d


def critico_de(red: Red, su) -> Optional[str]:
    """El emisor de menor presión de la subunidad (dentro del lateral equivalente)."""
    emis = [red.nodos[n] for n in su.nodos
            if red.nodos[n].tipo == TipoNodo.EMISOR and red.nodos[n].presion is not None]
    if not emis:
        return None
    return min(emis, key=em.presion_minima).id


def _nombre(su) -> str:
    """El nombre que se muestra de la subunidad: «S24-V24»."""
    from . import subunidades as su_mod
    return su_mod.nombre(su)


def calcular(red: Red, subunidad=None, subunidades: Optional[Sequence] = None) -> Diagramas:
    """Los dos diagramas de una subunidad; sin decir cuál, la del emisor de menor
    presión de toda la red."""
    from . import subunidades as su_mod

    padre = red.arbol()
    hijos = _hijos(padre)
    lista = list(subunidades) if subunidades is not None else su_mod.identificar(red, padre)
    if not lista:
        return Diagramas("", mensaje=tr("La red no tiene subunidades (portalaterales y laterales)."))
    if isinstance(subunidad, str):
        su = next((s for s in lista if s.id == subunidad), None)
        if su is None:
            return Diagramas(subunidad, mensaje=f"No hay una subunidad {subunidad}.")
    elif subunidad is not None:
        su = subunidad
    else:
        candidatas = [(s, critico_de(red, s)) for s in lista]
        candidatas = [(s, c) for s, c in candidatas if c]
        if not candidatas:
            return Diagramas("", mensaje=tr("Calcule primero la red: no hay presiones."))
        su = min(candidatas, key=lambda sc: em.presion_minima(red.nodos[sc[1]]))[0]
    critico = critico_de(red, su)
    if critico is None:
        return Diagramas(_nombre(su), mensaje=tr("Calcule primero la red: no hay presiones."))
    res = Diagramas(_nombre(su))
    res.lateral = _diagrama_lateral(red, su, padre, hijos, critico)
    res.portalateral = _diagrama_portalateral(red, su, padre, hijos, res.lateral.entrada) \
        if res.lateral.entrada else None
    res.superficie = _superficie(red, su, padre, hijos, res.portalateral)
    return res


def _lado(red: Red, a: str, b: str, lat_ini: str, lat_fin: str) -> int:
    """+1 si el lateral sale a la izquierda del portalateral (mirando aguas
    abajo), −1 si a la derecha. Sin geometría, +1."""
    try:
        na, nb, li, lf = (red.nodos[n] for n in (a, b, lat_ini, lat_fin))
        cruz = (nb.x - na.x) * (lf.y - li.y) - (nb.y - na.y) * (lf.x - li.x)
    except (KeyError, AttributeError, TypeError):
        return 1
    return -1 if cruz < 0 else 1


def _superficie(red: Red, su, padre, hijos, portal: Optional[Diagrama]) -> Superficie:
    """Los laterales del portalateral crítico con sus presiones.

    Se toman los que salen del portalateral del diagrama (el que lleva al
    lateral crítico). Con un hidrante al centro o un portalateral con ramas,
    los de las otras ramas no entran, y la nota lo dice.
    """
    sup = Superficie(_nombre(su), cabecera=su.cabecera, n_laterales_subunidad=len(su.laterales))
    if portal is not None and not portal.vacio:
        posiciones = {p.nodo: p.x for p in portal.puntos}
        sup.largo_portalateral = portal.largo
        sup.portalateral = portal
        a, b = portal.puntos[0].nodo, portal.puntos[-1].nodo
        sup.ho = portal.p_entrada
    else:
        # los laterales salen directo de la cabecera
        posiciones = {su.cabecera: 0.0}
        a = b = su.cabecera
        c = red.nodos.get(su.cabecera)
        sup.ho = _presion(c) if c is not None else None
    for lat in su.laterales:
        if lat.entrada not in posiciones or not lat.nodos:
            continue
        d = _diagrama_lateral(red, su, padre, hijos, lat.nodos[0])
        if d.vacio:
            continue
        fin = d.puntos[-1].nodo or lat.nodos[-1]
        lado = _lado(red, a, b, lat.entrada, fin) if a != b else (
            1 if sum(1 for lin in sup.laterales if lin.u == 0.0) % 2 == 0 else -1)
        sup.laterales.append(LateralEnSuperficie(posiciones[lat.entrada], lado, d))
    sup.laterales.sort(key=lambda lin: (lin.u, lin.lado))
    if not sup.laterales:
        sup.notas.append(tr("No hay laterales calculados en esta subunidad."))
        return sup
    if len(sup.laterales) < sup.n_laterales_subunidad:
        sup.notas.append(
            tr("Se dibujan {len_sup_laterales} de los {sup_n_laterales_su} laterales de la subunidad: los que salen del portalateral crítico.").format(len_sup_laterales=len(sup.laterales), sup_n_laterales_su=sup.n_laterales_subunidad))

    puntos: List[Punto3D] = []
    peso_total, suma = 0.0, 0.0
    for i, lin in enumerate(sup.laterales):
        for j, pt in enumerate(lin.diagrama.puntos):
            if pt.q_salida is None:
                continue
            puntos.append(Punto3D(i, j, pt.presion, pt.q_salida))
            w = max(1, pt.n)
            peso_total += w
            suma += pt.presion * w
    if not puntos:
        sup.notas.append(tr("Los laterales no tienen emisores calculados."))
        return sup
    sup.hm = suma / peso_total
    sup.p_hm = min(puntos, key=lambda p: abs(p.presion - sup.hm))
    sup.p_min = min(puntos, key=lambda p: p.presion)
    sup.p_max = max(puntos, key=lambda p: p.presion)
    con_q = [p for p in puntos if p.q is not None]
    if con_q:
        sup.q_max = max(con_q, key=lambda p: p.q)
        sup.q_min = min(con_q, key=lambda p: p.q)
        sup.qm = sum(p.q * max(1, sup.laterales[p.lateral].diagrama.puntos[p.punto].n)
                     for p in con_q) / peso_total
    # hol: el lateral cuya entrada está a la presión media de las entradas
    entradas = [lin.diagrama.p_entrada for lin in sup.laterales]
    media = sum(entradas) / len(entradas)
    sup.hol = min(range(len(entradas)), key=lambda i: abs(entradas[i] - media))
    # como en la figura de los textos, hm se marca sobre el lateral de hol (el
    # lateral medio): su emisor más cercano a la presión media de todos
    del_medio = [p for p in puntos if p.lateral == sup.hol]
    if del_medio:
        sup.p_hm = min(del_medio, key=lambda p: abs(p.presion - sup.hm))
    primero = sup.laterales[0].diagrama
    sup.emisor = primero.emisor
    sup.autocompensante = primero.autocompensante
    sup.p_min_emisor = primero.p_min_emisor
    if sup.autocompensante:
        sup.notas.append(
            tr("Emisor autocompensante: la superficie de presiones baja (o sube cuesta "
            "abajo) igual que con cualquier gotero, pero mientras la presión esté en su "
            "rango la de caudales es un plano: qmáx = qm = qmín."))
    return sup


def laterales_resaltados(s: Superficie, fuertes: int = 5, suaves: int = 4):
    """(resaltados, transparentes): qué laterales llevan su curva de presiones.

    Entre los resaltados van siempre el primero, el último, el de hol (el
    lateral medio, donde se marcan hol y hm) y el de la presión mínima; el resto
    se completa repartido. Los transparentes, repartidos entre los que quedan.
    """
    n = len(s.laterales)
    if n == 0:
        return [], []

    def repartidos(candidatos, cuantos):
        if cuantos <= 0 or not candidatos:
            return []
        if len(candidatos) <= cuantos:
            return list(candidatos)
        paso = (len(candidatos) - 1) / max(1, cuantos - 1) if cuantos > 1 else 0
        salida = []
        for k in range(cuantos):
            c = candidatos[round(k * paso)] if cuantos > 1 else candidatos[len(candidatos) // 2]
            if c not in salida:
                salida.append(c)
        return salida

    fijos = [0, n - 1]
    if s.hol is not None:
        fijos.append(s.hol)
    if s.p_min is not None:
        fijos.append(s.p_min.lateral)
    resaltados = sorted(set(fijos))[:max(fuertes, len(set(fijos)))]
    faltan = fuertes - len(resaltados)
    if faltan > 0:
        # repartidos en los huecos más grandes entre los ya elegidos
        for _ in range(faltan):
            orden = sorted(resaltados)
            huecos = [(b - a, a, b) for a, b in zip(orden, orden[1:]) if b - a > 1]
            if not huecos:
                break
            _t, a, b = max(huecos)
            resaltados.append((a + b) // 2)
    resaltados = sorted(set(resaltados))
    resto = [i for i in range(n) if i not in resaltados]
    # los transparentes, en medio de los huecos que dejan los resaltados
    transparentes = []
    for _ in range(min(suaves, len(resto))):
        orden = sorted(resaltados + transparentes)
        huecos = [(b - a, a, b) for a, b in zip(orden, orden[1:]) if b - a > 1]
        if not huecos:
            break
        _t, a, b = max(huecos)
        transparentes.append((a + b) // 2)
    return resaltados, sorted(transparentes)


@dataclass
class CurvasDeNivel:
    intervalo: float
    #: nivel (m s.n.m.) → segmentos [((u, v), (u, v))] sobre el suelo del dibujo
    niveles: Dict[float, List[Tuple[Tuple[float, float], Tuple[float, float]]]] = \
        field(default_factory=dict)
    cota_min: float = 0.0
    cota_max: float = 0.0


def _cota_en(d: Diagrama, v: float) -> Optional[float]:
    """La cota del lateral a v metros de su entrada (None más allá de su final)."""
    pts = d.puntos
    if not pts or v > pts[-1].x + 1e-6:
        return None
    for a, b in zip(pts, pts[1:]):
        if v <= b.x + 1e-9:
            if b.x - a.x <= 1e-9:
                return b.cota
            t = (v - a.x) / (b.x - a.x)
            return a.cota + t * (b.cota - a.cota)
    return pts[-1].cota


def _presion_en(d: Diagrama, v: float) -> Optional[float]:
    """La presión del lateral a v metros de su entrada (None más allá de su final)."""
    pts = d.puntos
    if not pts or v > pts[-1].x + 1e-6:
        return None
    for a, b in zip(pts, pts[1:]):
        if v <= b.x + 1e-9:
            if b.x - a.x <= 1e-9:
                return b.presion
            t = (v - a.x) / (b.x - a.x)
            return a.presion + t * (b.presion - a.presion)
    return pts[-1].presion


@dataclass
class CeldaMalla:
    """Un cuadrilátero de la superficie de presiones: cuatro (u, v, presión), con
    v con el signo del lado del portalateral."""

    esquinas: Tuple[Tuple[float, float, float], ...]

    @property
    def presion(self) -> float:
        return sum(e[2] for e in self.esquinas) / len(self.esquinas)


def malla_presiones(s: Superficie, filas_max: int = 40,
                    columnas: int = 24) -> List[CeldaMalla]:
    """La superficie de presiones como malla, para pintarla con una rampa de
    colores: una fila por lateral (a lo sumo `filas_max`, repartidos, siempre el
    primero y el último) y `columnas` divisiones a lo largo. Donde un lateral es
    más corto que su vecino, esa celda no se dibuja."""
    if s is None or len(s.laterales) < 2:
        return []
    largo = max(lin.diagrama.largo for lin in s.laterales) or 1.0
    vs = [largo * k / columnas for k in range(columnas + 1)]
    celdas: List[CeldaMalla] = []
    for lado in sorted({lin.lado for lin in s.laterales}):
        filas = [lin for lin in s.laterales if lin.lado == lado]
        if len(filas) < 2:
            continue
        if len(filas) > filas_max:
            paso = (len(filas) - 1) / (filas_max - 1)
            filas = [filas[round(k * paso)] for k in range(filas_max)]
        rejilla = [[_presion_en(lin.diagrama, v) for v in vs] for lin in filas]
        for i in range(len(filas) - 1):
            u0, u1 = filas[i].u, filas[i + 1].u
            for k in range(columnas):
                z = (rejilla[i][k], rejilla[i + 1][k], rejilla[i + 1][k + 1], rejilla[i][k + 1])
                if any(x is None for x in z):
                    continue
                celdas.append(CeldaMalla((
                    (u0, lado * vs[k], z[0]), (u1, lado * vs[k], z[1]),
                    (u1, lado * vs[k + 1], z[2]), (u0, lado * vs[k + 1], z[3]))))
    return celdas


def curvas_de_nivel(s: Superficie, intervalo: float = 1.0,
                    columnas: int = 40) -> Optional[CurvasDeNivel]:
    """Las curvas de nivel del terreno bajo la subunidad, cada `intervalo` m.

    El terreno se lee de las cotas de los laterales: una rejilla con una fila
    por lateral (por su posición en el portalateral) y `columnas` puntos a lo
    largo, y en cada celda se cortan los niveles (cuadrados que marchan). Si
    con 1 m no sale ni una curva (terreno casi llano), se baja a 0.5, 0.25 o
    0.1 m; con demasiadas, se sube a 2 o 5 m.
    """
    if s is None or len(s.laterales) < 2:
        return None
    cotas = [pt.cota for lin in s.laterales for pt in lin.diagrama.puntos]
    lo, hi = min(cotas), max(cotas)
    if hi - lo < 1e-3:
        return None
    def interiores(paso):
        """Los niveles que de verdad cortan el terreno (no los de sus bordes)."""
        salida, nivel = [], math.ceil((lo + 1e-6) / paso) * paso
        while nivel < hi - 1e-6:
            salida.append(round(nivel, 3))
            nivel += paso
        return salida

    for paso in (intervalo, 0.5, 0.25, 0.1):
        if paso <= intervalo and len(interiores(paso)) >= 2:
            intervalo = paso
            break
    while (hi - lo) / intervalo > 30:
        intervalo = {1.0: 2.0, 2.0: 5.0}.get(intervalo, intervalo * 2)
    res = CurvasDeNivel(intervalo, cota_min=lo, cota_max=hi)
    niveles = interiores(intervalo)
    largo = max(lin.diagrama.largo for lin in s.laterales) or 1.0
    vs = [largo * k / columnas for k in range(columnas + 1)]
    for lado in sorted({lin.lado for lin in s.laterales}):
        filas = [lin for lin in s.laterales if lin.lado == lado]
        if len(filas) < 2:
            continue
        rejilla = [[_cota_en(lin.diagrama, v) for v in vs] for lin in filas]
        for i in range(len(filas) - 1):
            u0, u1 = filas[i].u, filas[i + 1].u
            for k in range(columnas):
                esquinas = [((u0, vs[k]), rejilla[i][k]), ((u1, vs[k]), rejilla[i + 1][k]),
                            ((u1, vs[k + 1]), rejilla[i + 1][k + 1]),
                            ((u0, vs[k + 1]), rejilla[i][k + 1])]
                if any(z is None for _p, z in esquinas):
                    continue
                for nv in niveles:
                    cortes = []
                    for (pa, za), (pb, zb) in zip(esquinas, esquinas[1:] + esquinas[:1]):
                        if (za - nv) * (zb - nv) < 0 or (za == nv and zb != nv):
                            t = (nv - za) / (zb - za)
                            cortes.append((pa[0] + t * (pb[0] - pa[0]),
                                           lado * (pa[1] + t * (pb[1] - pa[1]))))
                    for j in range(0, len(cortes) - 1, 2):
                        res.niveles.setdefault(nv, []).append((cortes[j], cortes[j + 1]))
    return res if res.niveles else None


def texto_superficie(s: Optional[Superficie]) -> str:
    """Una línea con los valores del dibujo."""
    if s is None or s.vacio or s.p_min is None:
        return " ".join(s.notas) if s is not None else ""
    partes = []
    if s.portalateral is not None and s.portalateral.tuberias:
        partes.append(tr("Portalateral: {s_portalateral_tex}").format(s_portalateral_tex=s.portalateral.texto_tuberias()))
    largos = sorted({round(lin.diagrama.largo, 1) for lin in s.laterales})
    tubos = sorted({t.con_di for lin in s.laterales for t in lin.diagrama.tuberias})
    if tubos:
        rango = (f"L = {largos[0]:.1f} m" if len(largos) == 1 else
                 tr("L de {largos_0:.1f} a {largos_1:.1f} m").format(largos_0=largos[0], largos_1=largos[-1]))
        partes.append(f"laterales: {' / '.join(tubos)}, {rango}")
    if s.ho is not None:
        partes.append(f"Ho = {s.ho:.2f} m")
    if s.hol_presion is not None:
        partes.append(f"hol = {s.hol_presion:.2f} m")
    partes.append(f"hm = {s.hm:.2f} m")
    partes.append(tr("hmín = {s_p_min_presion:.2f} m").format(s_p_min_presion=s.p_min.presion))
    if s.p_max is not None and (s.ho is None or s.p_max.presion > s.ho + 0.01):
        partes.append(tr("hmáx = {s_p_max_presion:.2f} m (no está en la entrada)").format(s_p_max_presion=s.p_max.presion))
    if s.q_max is not None:
        partes.append(tr("qmáx = {formato_caudal_l_h} L/h, qm = {formato_caudal_l_h2} L/h, qmín = {formato_caudal_l_h3} L/h").format(formato_caudal_l_h=formato_caudal('L/h', s.q_max.q), formato_caudal_l_h2=formato_caudal('L/h', s.qm), formato_caudal_l_h3=formato_caudal('L/h', s.q_min.q)))
        if s.q_max.q > 0:
            partes.append(tr("variación de caudal {x100_s_q_max_q_s_q:.1f} por ciento").format(x100_s_q_max_q_s_q=100 * (s.q_max.q - s.q_min.q) / s.q_max.q))
    return "; ".join(partes) + "."


def criticas_primero(red: Red, subunidades: Sequence) -> List:
    """Las subunidades ordenadas de menor a mayor presión mínima (las sin calcular, al final)."""
    def clave(s):
        c = critico_de(red, s)
        return (c is None, em.presion_minima(red.nodos[c]) if c else 0.0)
    return sorted(subunidades, key=clave)


def formato_caudal(unidad: str, q: float) -> str:
    """Los decimales que hacen falta para ver el número: 0.027 L/s, 1.60 L/h, 96.0 L/h."""
    if unidad == "L/s":
        return f"{q:.3f}" if abs(q) < 0.1 else f"{q:.2f}"
    return f"{q:.2f}" if abs(q) < 10 else f"{q:.1f}"


def caida_texto(d: Diagrama) -> str:
    """ΔP = P₀ − Pₙ, con su reparto. Cuesta abajo el desnivel puede ganar más de
    lo que se pierde por fricción y la presión sube hacia el final."""
    dp_ = d.p_entrada - d.p_final
    reparto = tr("(hf {d_hf:.2f} m, desnivel {d_dz:+.2f} m)").format(d_hf=d.hf, d_dz=d.dz)
    if dp_ < -0.005:
        return tr("gana {dp:.2f} m hacia el final, cuesta abajo {reparto}").format(dp=-dp_, reparto=reparto)
    return f"ΔP = {dp_:.2f} m {reparto}"


def resumen_texto(d: Diagrama) -> str:
    """Una línea con lo esencial, para debajo del dibujo."""
    if d is None or d.vacio:
        return " ".join(d.notas) if d is not None else ""
    u = d.unidad_q

    class _Fmt:
        @staticmethod
        def format(v):
            return formato_caudal(u, v)
    fmt = _Fmt
    partes = []
    if d.tuberias:
        partes.append(d.texto_tuberias())
    partes += [tr("P₀/γ = {d_p_entrada:.2f} m en {d_entrada}").format(d_p_entrada=d.p_entrada, d_entrada=d.entrada),
              tr("Pₙ/γ = {d_p_final:.2f} m en {d_final}").format(d_p_final=d.p_final, d_final=d.final),
              caida_texto(d)]
    m = d.minimo
    if m is not None and m is not d.puntos[0] and m.presion < d.p_final - 0.01:
        partes.append(tr("mínima {m_presion:.2f} m a {m_x:.0f} m").format(m_presion=m.presion, m_x=m.x))
    if d.p_media is not None:
        partes.append(("hm" if d.que == LATERAL else "hol") + f" = {d.p_media:.2f} m")
    if d.q_entrada is not None:
        partes.append(f"Q entrada = {fmt.format(d.q_entrada)} {u}")
    qs = d.caudales
    if qs:
        partes.append(tr("q por salida {fmt_format_min_qs} a {fmt_format_max_qs} {u}").format(fmt_format_min_qs=fmt.format(min(qs)), fmt_format_max_qs=fmt.format(max(qs)), u=u))
    return "; ".join(partes) + "."
