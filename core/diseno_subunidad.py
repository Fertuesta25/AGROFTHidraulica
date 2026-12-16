"""Diseño automático de los portalaterales de una subunidad.

Puro Python: no importa nada de QGIS.

Hasta ahora el plugin verificaba lo que se dibujaba. Aquí se le da la subunidad,
la dirección de las líneas de cultivo, el emisor y los marcos, y propone dónde
va el portalateral y en cuántos tramos con válvula propia conviene partirla para
cumplir la tolerancia de caudal. Las opciones se comparan lado a lado y la
elegida se dibuja con el mismo generador de siempre.

**Las opciones.** La subunidad se parte en franjas a lo largo de las líneas de
cultivo y cada franja lleva su portalateral, perpendicular a ellas: por el
borde de la franja (los laterales salen hacia un lado y miden todo su ancho) o
por su centro (salen hacia los dos lados y miden la mitad, que pierden mucho
menos). Se busca el menor número de franjas con el que el lateral más largo
cumple su parte de la variación de presión, y una alternativa con una franja
más. Cada portalateral se prueba alimentado por un extremo o por el centro
(dos ramas desde el mismo hidrante) y se parte en el menor número de
tramos con válvula propia, de igual número de líneas, con el que cada uno,
telescópico, cumple la suya.

**Qué se calcula.** Lo mismo que al dibujar: el largo de cada lateral contra
el lindero, el diámetro del lateral dimensionado sobre el más largo
(`dimensionado.dimensionar_lateral`) y el portalateral por programación
dinámica (`dimensionado.dimensionar_portalateral`), con la carga admisible
repartida entre los dos. Con un modelo de elevación, los desniveles cuentan.

**Ordenar.** Primero las que cumplen; entre ellas, menos portalaterales (menos
válvulas y menos tubería de conducción hasta ellas), y luego el costo de la
tubería si el catálogo tiene precios, o la cantidad de material si no.
"""

from __future__ import annotations

from .registro import silenciado

import math
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

from . import geometria as geo
from .catalogo import CatalogoTuberias, Emisor, Tuberia
from .dimensionado import (
    ResultadoLateral,
    SegmentoPortalateral,
    dimensionar_lateral,
    dimensionar_portalateral,
    verificar_lateral,
)
from .hidraulica import presion_admisible_20pct
from .red import ParametrosProyecto

Punto = Tuple[float, float]

EXTREMO, CENTRO, BORDE = "extremo", "centro", "borde"


@dataclass
class Criterio:
    emisor: Emisor
    sep_emisor: float
    sep_lineas: float
    parametros: ParametrosProyecto
    catalogo: CatalogoTuberias
    laterales_por_linea: int = 1
    entre_laterales: float = 1.0
    conexion: str = "on_line"
    material_lateral: str = "PE riego"
    pn_lateral: Optional[float] = None
    tuberia_lateral: Optional[Tuberia] = None
    material_porta: str = "PVC"
    pn_porta: Optional[float] = None
    max_diametros: int = 3
    #: Diámetro interior máximo del lateral, mm. Sin tope, el dimensionado
    #: llega a mangueras de 32 o 40 mm con tal de cumplir, que nadie instala:
    #: lo que hay que hacer entonces es acortar el lateral.
    lateral_max_di_mm: Optional[float] = None
    retiro: float = 0.0
    max_subunidades: int = 8
    #: cota(x, y) -> m, o None sin modelo de elevación
    cota: Optional[Callable[[float, float], Optional[float]]] = None
    #: hacia dónde está la fuente: con alimentación por un extremo, el hidrante
    #: va en el extremo del portalateral más cercano a ella (diseño automático)
    hacia: Optional[Punto] = None


@dataclass
class Rama:
    """Un portalateral que se dibuja: del hidrante hacia un extremo."""

    trazo: List[Punto]
    #: hasta dónde llegan los laterales a cada lado de las líneas: (+, −)
    maximos: Tuple[float, float] = (0.0, 0.0)
    tuberias: List[Tuberia] = field(default_factory=list)
    hf: float = 0.0
    dh: float = 0.0
    ok: bool = False
    mensajes: List[str] = field(default_factory=list)
    caudal_lh: float = 0.0           # lo que sale por sus laterales (nominal)
    n_emisores: int = 0


@dataclass
class Subunidad:
    cabecera: Punto
    ramas: List[Rama]
    caudal_lh: float = 0.0
    n_emisores: int = 0

    @property
    def ok(self) -> bool:
        return bool(self.ramas) and all(r.ok for r in self.ramas)


@dataclass
class Opcion:
    posicion: str
    alimentacion: str
    n_franjas: int = 1
    subunidades: List[Subunidad] = field(default_factory=list)
    lateral_max: float = 0.0
    lateral_tuberia: Optional[Tuberia] = None
    lateral: Optional[ResultadoLateral] = None
    m_lateral: float = 0.0
    m_portalateral: float = 0.0
    n_laterales: int = 0
    n_emisores: int = 0
    cobertura_pct: float = 0.0
    costo: Optional[float] = None
    material: float = 0.0           # Σ D²·L, para comparar sin precios
    mensajes: List[str] = field(default_factory=list)

    @property
    def n_subunidades(self) -> int:
        return len(self.subunidades)

    @property
    def cumple(self) -> bool:
        return (bool(self.subunidades) and all(s.ok for s in self.subunidades)
                and self.lateral is not None and self.lateral.cumple)

    @property
    def nombre(self) -> str:
        return (f"Portalateral {self.posicion}, alimentado por "
                f"{'el centro' if self.alimentacion == CENTRO else 'un extremo'}")

    def trazos(self) -> List[Tuple[Punto, List[Punto]]]:
        """(cabecera, trazo) de cada portalateral que hay que dibujar."""
        return [(s.cabecera, r.trazo) for s in self.subunidades for r in s.ramas]


    @property
    def hf_portalateral(self) -> float:
        return max((r.dh for s in self.subunidades for r in s.ramas), default=0.0)

    def diametros_portalateral(self) -> List[str]:
        vistos = []
        for s in self.subunidades:
            for r in s.ramas:
                for t in r.tuberias:
                    if t.nominal not in vistos:
                        vistos.append(t.nominal)
        return vistos


def lados_de(rama: "Rama", angulo: float) -> Tuple[str, float]:
    """(lados, largo máximo) con que el generador tiene que dibujar la rama.

    El generador dice «izq» y «der» respecto del sentido del portalateral; la
    franja dice hacia qué lado de las líneas de cultivo hay sitio.
    """
    mas, menos = rama.maximos
    if mas > 0 and menos > 0:
        return "ambos", max(mas, menos)
    (x0, y0), (x1, y1) = rama.trazo[0], rama.trazo[-1]
    izquierda = (-(y1 - y0), x1 - x0)                 # el sentido girado 90°
    hacia = (math.cos(angulo), math.sin(angulo))
    if menos > 0:
        hacia = (-hacia[0], -hacia[1])
    lado = "izq" if izquierda[0] * hacia[0] + izquierda[1] * hacia[1] > 0 else "der"
    return lado, max(mas, menos)


# ---------------------------------------------------------------------------
# geometría en el marco de las líneas de cultivo
# ---------------------------------------------------------------------------


class _Marco:
    """u a lo largo de las líneas de cultivo, v a lo largo del portalateral."""

    def __init__(self, angulo: float):
        self.c, self.s = math.cos(angulo), math.sin(angulo)

    def a_uv(self, p: Punto) -> Punto:
        return (p[0] * self.c + p[1] * self.s, -p[0] * self.s + p[1] * self.c)

    def a_xy(self, u: float, v: float) -> Punto:
        return (u * self.c - v * self.s, u * self.s + v * self.c)


def _cortes_en_u(anillos_uv: Sequence[Sequence[Punto]], u0: float) -> List[Tuple[float, float]]:
    """Intervalos de v dentro del polígono sobre la recta u = u0."""
    vs = []
    for anillo in anillos_uv:
        for (pu, pv), (qu, qv) in zip(anillo, anillo[1:]):
            if (pu - u0) * (qu - u0) < 0:
                vs.append(pv + (u0 - pu) * (qv - pv) / (qu - pu))
    vs.sort()
    return [(vs[i], vs[i + 1]) for i in range(0, len(vs) - 1, 2)]


def _trazo_en(anillos_uv, marco: _Marco, u0: float) -> Optional[List[Punto]]:
    intervalos = _cortes_en_u(anillos_uv, u0)
    if not intervalos:
        return None
    v0, v1 = max(intervalos, key=lambda t: t[1] - t[0])
    if v1 - v0 <= 0:
        return None
    return [marco.a_xy(u0, v0), marco.a_xy(u0, v1)]


# ---------------------------------------------------------------------------
# evaluar
# ---------------------------------------------------------------------------


def _cota(crit: Criterio, p: Punto) -> float:
    if crit.cota is None:
        return 0.0
    try:
        z = crit.cota(p[0], p[1])
    except Exception:  # noqa: BLE001 - sin cota, plano
        silenciado()
        return 0.0
    return float(z) if z is not None else 0.0


def _laterales_de(punto: Punto, angulo: float, poligono: geo.Poligono, crit: Criterio,
                  maximos: Tuple[float, float]) -> List[Tuple[float, Punto]]:
    """(largo, extremo) de los laterales que salen de una salida.

    `maximos`: hasta dónde puede llegar el lateral hacia cada lado, que es el
    borde de su franja; el lindero lo corta antes si está más cerca.
    """
    salida = []
    for direccion, maximo in ((angulo, maximos[0]), (angulo + math.pi, maximos[1])):
        if maximo <= 0:
            continue
        largo = geo.alcance_dentro(punto, direccion, poligono, maximo, 0.0)
        # el retiro solo cuenta contra el lindero, no contra la franja vecina
        if largo < maximo - 1e-6:
            largo = max(0.0, largo - crit.retiro)
        if geo.n_puntos_espaciados(largo, crit.sep_emisor) > 0:
            salida.append((largo, geo.desplazar(punto, direccion, largo)))
    return salida


def _dh_portalateral(crit: Criterio) -> float:
    e = crit.emisor
    total = presion_admisible_20pct(e.p_nom_mca, e.exponente_local(),
                                    crit.parametros.tolerancia_caudal, e.p_min_mca, e.p_max_mca)
    reparto = min(0.95, max(0.05, getattr(crit.parametros, "reparto_lateral", 0.55) or 0.55))
    return (1.0 - reparto) * total


def _rama(trazo: List[Punto], angulo: float, poligono: geo.Poligono, crit: Criterio,
          maximos: Tuple[float, float], acumulado: dict) -> Rama:
    """Dimensiona un portalateral y anota sus laterales en `acumulado`."""
    rama = Rama(trazo=trazo, maximos=maximos)
    salidas = geo.salidas_por_linea(trazo, crit.sep_lineas, crit.laterales_por_linea,
                                    crit.entre_laterales)
    q_salida, puntos = [], []
    for s, p in salidas:
        q = 0.0
        for largo, extremo in _laterales_de(p, angulo, poligono, crit, maximos):
            n = geo.n_puntos_espaciados(largo, crit.sep_emisor)
            q += n * crit.emisor.q_nom_lh
            acumulado["laterales"].append((largo, p, extremo, n))
        if q > 0:
            q_salida.append(q)
            puntos.append((s, p))
    if not q_salida:
        rama.mensajes.append("Ninguna salida alimenta un lateral dentro de la subunidad.")
        return rama
    segmentos = []
    s_prev, p_prev = 0.0, trazo[0]
    for i, (s, p) in enumerate(puntos):
        q = sum(q_salida[i:]) / 3_600_000.0
        segmentos.append(SegmentoPortalateral(f"s{i + 1}", s - s_prev, q,
                                              _cota(crit, p) - _cota(crit, p_prev)))
        s_prev, p_prev = s, p
    res = dimensionar_portalateral(segmentos, crit.catalogo, _dh_portalateral(crit),
                                   parametros=crit.parametros, material=crit.material_porta,
                                   telescopico=True, max_diametros=crit.max_diametros,
                                   pn_bar=crit.pn_porta)
    rama.ok = res.ok
    rama.caudal_lh = sum(q_salida)
    rama.n_emisores = int(round(rama.caudal_lh / crit.emisor.q_nom_lh)) \
        if crit.emisor.q_nom_lh > 0 else 0
    rama.hf, rama.dh = res.hf_total, res.dh_total
    rama.tuberias = [t for _s, t in res.asignacion]
    rama.mensajes = list(res.mensajes)
    acumulado["q"] += sum(q_salida)
    acumulado["m_porta"] += s_prev
    acumulado["material"] += sum(t.di_mm ** 2 * s.longitud for s, t in res.asignacion)
    acumulado["costo"] += sum(t.costo * s.longitud for s, t in res.asignacion)
    acumulado["sin_precio"] |= any(t.costo <= 0 for t in rama.tuberias)
    return rama


def _repartir(n: int, k: int) -> List[int]:
    base, resto = divmod(n, k)
    return [base + (1 if i < resto else 0) for i in range(k)]


def _subunidades_de(trazo, k, alimentacion, angulo, poligono, crit, maximos, acumulado):
    """Parte el portalateral de una franja en `k` subunidades seguidas."""
    largo = geo.longitud(trazo)
    n_lineas = max(1, int(round(largo / crit.sep_lineas)))
    k = max(1, min(k, n_lineas))
    paso = largo / n_lineas
    inicio, salida = 0.0, []
    for m in _repartir(n_lineas, k):
        fin = inicio + m * paso
        a, b = geo.interpolar(trazo, inicio), geo.interpolar(trazo, fin)
        if alimentacion == CENTRO and m >= 2:
            c = geo.interpolar(trazo, inicio + (m // 2) * paso)
            ramas = [_rama([c, a], angulo, poligono, crit, maximos, acumulado),
                     _rama([c, b], angulo, poligono, crit, maximos, acumulado)]
            cab = c
        else:
            ramas = [_rama([a, b], angulo, poligono, crit, maximos, acumulado)]
            cab = a
        salida.append(Subunidad(cabecera=cab, ramas=ramas,
                                caudal_lh=sum(r.caudal_lh for r in ramas),
                                n_emisores=sum(r.n_emisores for r in ramas)))
        inicio = fin
    return salida


def _franjas(poligono: geo.Poligono, angulo: float, n: int, colocacion: str, crit: Criterio):
    """(trazo, máximos) del portalateral de cada una de las `n` franjas."""
    marco = _Marco(angulo)
    anillos = [[marco.a_uv(p) for p in a] for a in poligono.anillos()]
    us = [p[0] for p in anillos[0]]
    umin, umax = min(us), max(us)
    ancho = (umax - umin) / n
    salida = []
    for i in range(n):
        u_lo, u_hi = umin + i * ancho, umin + (i + 1) * ancho
        if colocacion == CENTRO:
            u0 = (u_lo + u_hi) / 2.0
            maximos = (u_hi - u0, u0 - u_lo)
        else:
            dentro = min(max(crit.retiro, 0.5), ancho / 4.0) if i == 0 else min(0.05, ancho / 4)
            u0 = u_lo + dentro
            maximos = (u_hi - u0, 0.0)
        u0 += 1e-7 * max(1.0, ancho)        # que no pase justo por un vértice
        trazo = _trazo_en(anillos, marco, u0)
        if trazo is not None and geo.longitud(trazo) >= crit.sep_lineas:
            salida.append((trazo, maximos))
    return salida


def _probar(poligono: geo.Poligono, angulo: float, franjas, alimentacion: str,
            crit: Criterio) -> Opcion:
    """Evalúa una disposición, con el menor número de subunidades por franja."""
    op = Opcion(posicion="", alimentacion=alimentacion)
    acumulado = {"laterales": [], "q": 0.0, "m_porta": 0.0, "material": 0.0,
                 "costo": 0.0, "sin_precio": False}
    for trazo, maximos in franjas:
        if crit.hacia is not None and len(trazo) >= 2 and \
                geo.distancia(trazo[-1], crit.hacia) < geo.distancia(trazo[0], crit.hacia):
            # el hidrante (el primer punto) del lado de la fuente; los laterales
            # salen a los mismos lados, así que los máximos se conservan
            trazo = list(reversed(trazo))
        elegidas, prueba = None, None
        for k in range(1, max(1, crit.max_subunidades) + 1):
            prueba = {"laterales": [], "q": 0.0, "m_porta": 0.0, "material": 0.0,
                      "costo": 0.0, "sin_precio": False}
            subs = _subunidades_de(trazo, k, alimentacion, angulo, poligono, crit,
                                   maximos, prueba)
            elegidas = subs
            if all(su.ok for su in subs):
                break
        op.subunidades.extend(elegidas or [])
        for clave in ("q", "m_porta", "material", "costo"):
            acumulado[clave] += prueba[clave]
        acumulado["laterales"].extend(prueba["laterales"])
        acumulado["sin_precio"] |= prueba["sin_precio"]

    laterales = acumulado["laterales"]
    op.n_laterales = len(laterales)
    op.m_lateral = sum(x[0] for x in laterales)
    op.m_portalateral = acumulado["m_porta"]
    op.n_emisores = sum(x[3] for x in laterales)
    area = poligono.area()
    if area > 0:
        cubierta = op.m_lateral * crit.sep_lineas / max(1, crit.laterales_por_linea)
        op.cobertura_pct = min(100.0, 100.0 * cubierta / area)
    if not laterales:
        op.mensajes.append("No sale ningún lateral dentro de la subunidad.")
        return op
    largo_max, origen, extremo, n_max = max(laterales, key=lambda x: x[0])
    op.lateral_max = largo_max
    pendiente = 100.0 * (_cota(crit, extremo) - _cota(crit, origen)) / largo_max \
        if largo_max > 0 else 0.0
    if crit.tuberia_lateral is not None:
        r = verificar_lateral(crit.emisor, n_max, crit.sep_emisor, crit.tuberia_lateral,
                              pendiente, crit.parametros, crit.conexion)
    else:
        r = dimensionar_lateral(crit.emisor, n_max, crit.sep_emisor, _catalogo_lateral(crit),
                                pendiente, crit.parametros, crit.material_lateral,
                                crit.conexion, crit.pn_lateral)
    op.lateral, op.lateral_tuberia = r, r.tuberia
    if r.tuberia is not None:
        op.material = acumulado["material"] + r.tuberia.di_mm ** 2 * op.m_lateral
        if not acumulado["sin_precio"] and r.tuberia.costo > 0:
            op.costo = acumulado["costo"] + r.tuberia.costo * op.m_lateral
    if not r.cumple:
        op.mensajes.append(
            f"El lateral más largo ({largo_max:.0f} m) no cumple ni con el mayor diámetro "
            "permitido: hacen falta más franjas.")
    return op


def _catalogo_lateral(crit: Criterio) -> CatalogoTuberias:
    if not crit.lateral_max_di_mm:
        return crit.catalogo
    tope = crit.lateral_max_di_mm + 1e-6
    return CatalogoTuberias(nombre=crit.catalogo.nombre,
                            tuberias=[t for t in crit.catalogo.tuberias if t.di_mm <= tope])


def proponer(poligono: geo.Poligono, angulo: float, crit: Criterio,
             max_franjas: int = 8, alternativas: int = 1) -> List[Opcion]:
    """Las opciones de diseño de la subunidad, la mejor primero.

    `angulo`: dirección de las líneas de cultivo (y de los laterales), en
    radianes desde el eje x. Para cada colocación del portalateral (por el
    borde de cada franja o por su centro) se busca el menor número de franjas
    con el que el lateral más largo cumple, y se dan además `alternativas`
    con una franja más, que acorta los laterales y puede bajar su diámetro.
    """
    if not poligono.valido():
        return []
    opciones: List[Opcion] = []
    for colocacion in (BORDE, CENTRO):
        extra = None
        for n in range(1, max(1, max_franjas) + 1):
            franjas = _franjas(poligono, angulo, n, colocacion, crit)
            if not franjas:
                continue
            primera = _probar(poligono, angulo, franjas, EXTREMO, crit)
            if primera.lateral is not None and not primera.lateral.cumple \
                    and n < max_franjas:
                continue
            for alimentacion in (EXTREMO, CENTRO):
                op = primera if alimentacion == EXTREMO else \
                    _probar(poligono, angulo, franjas, alimentacion, crit)
                op.posicion = _nombre(colocacion, n)
                op.n_franjas = n
                opciones.append(op)
            extra = 0 if extra is None else extra + 1
            if extra >= alternativas:
                break
    opciones.sort(key=_clave_orden)
    return opciones


def _nombre(colocacion: str, n: int) -> str:
    franjas = "en una franja" if n == 1 else f"en {n} franjas"
    sitio = "por el centro" if colocacion == CENTRO else "por el borde"
    return f"{sitio}, {franjas}"


def _clave_orden(op: Opcion):
    """Las que cumplen y cubren la subunidad primero; luego la más barata.

    Con precios en el catálogo, el costo de la tubería; sin ellos, el material
    (Σ D²·L), que ordena igual mientras los precios crezcan con el diámetro.
    A igualdad, menos portalaterales: menos válvulas.
    """
    return (not op.cumple, -round(op.cobertura_pct / 5.0),
            op.costo if op.costo is not None else op.material, op.n_subunidades)


def angulo_del_lado_mas_largo(poligono: geo.Poligono) -> float:
    """La dirección del lado más largo: la de las filas, si no se sabe otra."""
    anillo = poligono.anillos()[0]
    a, b = max(zip(anillo, anillo[1:]), key=lambda ab: geo.distancia(*ab))
    return math.atan2(b[1] - a[1], b[0] - a[0])
