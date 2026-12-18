"""Subunidades de riego: diseñar para la tolerancia de caudal, no solo medirla.

Puro Python: no importa nada de QGIS.

**Qué es una subunidad.** El conjunto de portalateral y laterales que cuelga
de un mismo punto de entrada (un hidrante, una válvula, el final de una
secundaria). Es la unidad en la que se exige la uniformidad: aguas arriba de
ella la presión se puede regular; dentro, todo lo que se pierda es diferencia
de caudal entre emisores.

**De la tolerancia de caudal a la de presión.** Con q = k·H^x, una diferencia
relativa de caudal Δq/q obliga a una de presión ΔH/H = (Δq/q)/x. Con el 10 %
de caudal y x = 0.5 sale la clásica regla del 20 % de la presión media. En un
autocompensante (x ≈ 0) lo que limita no es eso sino no salirse de su banda
de regulación, y la admisible es el ancho de la banda. Si el emisor tiene la
curva del fabricante, el x es el que da la curva a su presión nominal.

**El reparto.** Esa ΔH admisible se reparte entre el lateral y el
portalateral; Keller y Karmeli proponen alrededor del 55 % para el lateral y
el 45 % para el portalateral, que es el valor por defecto. Es un criterio de
diseño: lo que se exige al final es la subunidad entera, así que un lateral
que se pasa de su parte no es un fallo si el portalateral le deja sitio.

**Lo que se comprueba**, en cada subunidad calculada:

* la variación de presión de toda la subunidad contra la admisible;
* la de los laterales (el peor) y la del portalateral (entre las entradas de
  sus laterales), contra su parte;
* la variación de caudal que de verdad resulta, calculada con la ley de cada
  emisor a su presión mínima y máxima, contra la tolerancia;
* la holgura del emisor más desfavorecido sobre su presión mínima, y de ahí la
  presión de entrada que necesita la subunidad;
* con el diámetro y la separación del lateral más largo, cuánto podría medir
  el lateral sin pasarse de su parte.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from . import emisores as em
from . import hidraulica as hyd
from .red import Red, TipoNodo, TipoTramo
from .i18n import tr

TIPOS_SUBUNIDAD = (TipoTramo.PORTALATERAL, TipoTramo.LATERAL)

#: Reparto por defecto de la variación admisible: la parte del lateral.
REPARTO_LATERAL = 0.55

#: Holgura para no dar por incumplida una subunidad por milímetros.
TOLERANCIA_M = 0.05

CUMPLE = "cumple"
NO_CUMPLE = "no cumple"
SIN_CALCULO = "sin calcular"


@dataclass
class Lateral:
    entrada: str                     # nodo donde arranca
    nodos: List[str]
    tramos: List[str]
    emisores: List[str]
    longitud: float = 0.0
    n_emisores: int = 0
    dh: float = 0.0                  # variación de presión a lo largo
    hf: Optional[float] = None       # pérdida de carga hasta el emisor más alejado
    dz: Optional[float] = None       # desnivel hasta ese emisor (+ sube)


@dataclass
class Subunidad:
    id: str
    cabecera: str
    nodos: List[str] = field(default_factory=list)
    tramos: List[str] = field(default_factory=list)
    laterales: List[Lateral] = field(default_factory=list)
    sector: str = ""
    #: la válvula que la alimenta (el tramo de válvula que llega a la cabecera)
    valvula: str = ""

    # --- evaluación ---
    emisor: str = ""                 # el modelo que más emisores tiene
    n_emisores: int = 0
    x: float = 0.5
    dh_admisible: float = 0.0
    dh_adm_lateral: float = 0.0
    dh_adm_portalateral: float = 0.0
    dh_total: float = 0.0
    dh_lateral: float = 0.0
    dh_portalateral: float = 0.0
    #: Pérdidas de carga (fricción y locales) y desniveles: en el lateral más
    #: desfavorable, desde su entrada hasta su emisor más alejado, y en el
    #: portalateral, desde la cabecera hasta la entrada del último lateral.
    #: Se dan siempre, cumpla o no, porque son lo que hay que mirar para
    #: rediseñar: la ΔH de arriba es su resultado.
    hf_lateral: Optional[float] = None
    dz_lateral: Optional[float] = None
    hf_portalateral: Optional[float] = None
    dz_portalateral: Optional[float] = None
    lateral_critico: str = ""
    p_entrada: Optional[float] = None
    p_min: Optional[float] = None
    p_max: Optional[float] = None
    nodo_critico: str = ""
    #: Lo que sobra (o falta, si es negativo) sobre la presión de referencia:
    #: la mínima del emisor más desfavorecido en un autocompensante, la
    #: nominal en promedio en uno que no lo es.
    holgura: Optional[float] = None
    autocompensante: bool = False         # su emisor compensa (la consigna no suma margen)
    referencia: str = ""
    p_media: Optional[float] = None
    q_med_lh: float = 0.0
    q_nom_lh: float = 0.0
    p_entrada_necesaria: Optional[float] = None
    q_min_lh: float = 0.0
    q_max_lh: float = 0.0
    qvar_pct: float = 0.0
    tolerancia_pct: float = 10.0
    ue: Optional[float] = None
    lateral_max_m: Optional[float] = None
    lateral_max_n: Optional[int] = None
    lateral_mas_largo: float = 0.0
    estado: str = SIN_CALCULO
    notas: List[str] = field(default_factory=list)

    @property
    def nombre(self) -> str:
        """Lo que se muestra: subunidad y válvula, «S24-V24»."""
        return nombre_visible(self.sector, self.valvula, self.id)

    @property
    def problema(self) -> bool:
        return self.estado == NO_CUMPLE

    @property
    def uso_pct(self) -> Optional[float]:
        """Qué parte de la variación admisible se ha gastado."""
        if self.dh_admisible <= 0:
            return None
        return 100.0 * self.dh_total / self.dh_admisible


# ---------------------------------------------------------------------------
# nombre visible
# ---------------------------------------------------------------------------


def numero_de_valvula(valvula: str) -> str:
    """«VA24», «V24», «V-24» → «24»; si no tiene esa forma, vacío."""
    m = re.match(r"^[A-Za-z]{1,3}[-_ ]?0*(\d+)$", (valvula or "").strip())
    return m.group(1) if m else ""


def nombre_visible(sector: str, valvula: str, su_id: str = "") -> str:
    """«S24-V24» con subunidad y válvula; si falta una, lo que haya; si no, el id."""
    num = numero_de_valvula(valvula)
    if sector and num:
        # con el mismo ancho que el número de la subunidad: S01-V01, S24-V24
        m = re.search(r"(\d+)$", sector)
        return f"{sector}-V{num.zfill(len(m.group(1)) if m else 0)}"
    if sector:
        return sector
    if num:
        return f"V{num}"
    return su_id


def nombre(su) -> str:
    """El nombre visible de una subunidad (o del objeto que se le parezca)."""
    return nombre_visible(getattr(su, "sector", "") or "", getattr(su, "valvula", "") or "",
                          getattr(su, "id", "") or "")


def _valvula_de(red: Red, padre, cab: str) -> str:
    """La válvula que llega a la cabecera, subiendo por los tramos de válvula
    (puede haber una reguladora añadida delante); la que tenga número."""
    nid, vistas, salida = cab, set(), ""
    while nid in padre and nid not in vistas:
        vistas.add(nid)
        enlace = padre.get(nid)
        if enlace is None:
            break
        t = red.tramos.get(enlace[1])
        if t is None or t.tipo != TipoTramo.VALVULA:
            break
        if numero_de_valvula(t.id):
            return t.id
        salida = salida or t.id
        nid = enlace[0]
    return salida


# ---------------------------------------------------------------------------
# identificar
# ---------------------------------------------------------------------------


def identificar(red: Red, padre=None) -> List[Subunidad]:
    """Las subunidades de la red, por su nodo de entrada.

    Una cabecera es un nodo del que sale un portalateral o un lateral y al que
    el agua no llega por otro portalateral o lateral. Todo lo que cuelga de
    ella por tramos de esos dos tipos es su subunidad.

    Si de una misma cabecera salen dos portalaterales, depende de a qué
    subunidad (polígono) pertenece cada uno, que es el campo `subunidad` del
    tramo: si es la misma, son las dos ramas de un portalateral con el hidrante
    al centro y forman una sola subunidad; si son distintas, son dos subunidades
    con su válvula cada una que comparten el hidrante, y salen dos («SU-P02-S05»
    y «SU-P02-S06»). Sin ese dato se toman como una sola, como hasta la 0.59.
    """
    padre = padre if padre is not None else red.arbol()
    hijos: Dict[str, List[tuple]] = {}
    for nid, enlace in padre.items():
        if enlace is not None:
            hijos.setdefault(enlace[0], []).append((enlace[1], nid))

    def es_de_subunidad(tid) -> bool:
        t = red.tramos.get(tid)
        return t is not None and t.tipo in TIPOS_SUBUNIDAD

    def tipo(tid):
        t = red.tramos.get(tid)
        return t.tipo if t is not None else None

    cabeceras = []
    for nid in padre:
        if not any(es_de_subunidad(tid) for tid, _h in hijos.get(nid, ())):
            continue
        enlace = padre[nid]
        if enlace is None or not es_de_subunidad(enlace[1]):
            cabeceras.append(nid)

    def poligono(tid) -> str:
        t = red.tramos.get(tid)
        return str(getattr(t, "subunidad", "") or "") if t is not None else ""

    # cada cabecera da una subunidad por cada polígono al que salen sus ramas
    grupos = []
    for cab in sorted(cabeceras, key=_clave_natural):
        ramas = [(tid, h) for tid, h in hijos.get(cab, ()) if es_de_subunidad(tid)]
        por_poligono: Dict[str, List[tuple]] = {}
        for tid, h in ramas:
            por_poligono.setdefault(poligono(tid), []).append((tid, h))
        nombres = [p for p in por_poligono if p]
        if len(nombres) <= 1:
            grupos.append((f"SU-{cab}", cab, ramas, nombres[0] if nombres else ""))
            continue
        # sin polígono no se sabe de cuál es: va con el primero
        sueltas = por_poligono.pop("", [])
        for k, nombre in enumerate(sorted(por_poligono, key=_clave_natural)):
            grupos.append((f"SU-{cab}-{nombre}", cab,
                           por_poligono[nombre] + (sueltas if k == 0 else []), nombre))

    salida = []
    for su_id, cab, ramas, nombre in grupos:
        su = Subunidad(id=su_id, cabecera=cab, nodos=[cab], sector=nombre,
                       valvula=_valvula_de(red, padre, cab))
        pila = list(ramas)
        while pila:
            tid, nid = pila.pop()
            su.tramos.append(tid)
            su.nodos.append(nid)
            pila.extend((t, h) for t, h in hijos.get(nid, ()) if es_de_subunidad(t))
        # laterales: arrancan donde un tramo lateral sale de algo que no es lateral
        for nid in su.nodos:
            enlace = padre.get(nid)
            llega_por_lateral = enlace is not None and tipo(enlace[1]) == TipoTramo.LATERAL
            if llega_por_lateral:
                continue
            for tid, h in hijos.get(nid, ()):
                if tipo(tid) != TipoTramo.LATERAL:
                    continue
                lat = Lateral(entrada=nid, nodos=[], tramos=[], emisores=[])
                pila = [(tid, h)]
                while pila:
                    t2, n2 = pila.pop()
                    lat.tramos.append(t2)
                    lat.nodos.append(n2)
                    lat.longitud += red.tramos[t2].longitud
                    nodo = red.nodos[n2]
                    if nodo.tipo == TipoNodo.EMISOR:
                        lat.emisores.append(n2)
                        lat.n_emisores += em.n_emisores(nodo)
                    pila.extend((t, x) for t, x in hijos.get(n2, ())
                                if tipo(t) == TipoTramo.LATERAL)
                su.laterales.append(lat)
        salida.append(su)
    return salida


# ---------------------------------------------------------------------------
# evaluar
# ---------------------------------------------------------------------------


def _unitario(nodo):
    """El emisor del nodo reducido a uno solo: el nodo puede agrupar N."""
    e = nodo.emisor
    n = em.n_emisores(nodo)
    if n <= 1 or e is None or e.q_nom_lh <= 0:
        return e
    return e.escalado(e.q_nom_lh / n)


def evaluar(red: Red, subunidades: Optional[List[Subunidad]] = None,
            sector_nodo: Optional[Dict[str, str]] = None,
            reparto_lateral: Optional[float] = None) -> List[Subunidad]:
    """Comprueba cada subunidad contra la tolerancia de caudal del proyecto."""
    p = red.parametros
    reparto = reparto_lateral if reparto_lateral is not None else getattr(
        p, "reparto_lateral", REPARTO_LATERAL)
    reparto = min(0.95, max(0.05, reparto or REPARTO_LATERAL))
    tol = getattr(p, "tolerancia_caudal", 0.10) or 0.10
    epp = max(1, int(getattr(p, "emisores_por_planta", 1) or 1))
    sector_nodo = sector_nodo or {}
    padre = red.arbol()
    if subunidades is None:
        subunidades = identificar(red, padre)

    for su in subunidades:
        su.notas = []
        su.tolerancia_pct = 100.0 * tol
        emis = [red.nodos[n] for n in su.nodos
                if red.nodos[n].tipo == TipoNodo.EMISOR and red.nodos[n].emisor is not None]
        sectores = Counter(sector_nodo.get(n.id) for n in emis if sector_nodo.get(n.id))
        su.sector = sectores.most_common(1)[0][0] if sectores else ""
        su.n_emisores = sum(em.n_emisores(n) for n in emis)
        if not emis:
            su.estado = SIN_CALCULO
            su.notas.append(tr("La subunidad no tiene emisores."))
            continue
        cuenta = Counter()
        for n in emis:
            cuenta[n.emisor.nombre] += em.n_emisores(n)
        su.emisor = cuenta.most_common(1)[0][0]
        modelo = _unitario(next(n for n in emis if n.emisor.nombre == su.emisor))
        su.x = modelo.exponente_local(modelo.p_nom_mca)
        su.dh_admisible = hyd.presion_admisible_20pct(
            modelo.p_nom_mca, su.x, tol, modelo.p_min_mca, modelo.p_max_mca)
        su.dh_adm_lateral = reparto * su.dh_admisible
        su.dh_adm_portalateral = (1.0 - reparto) * su.dh_admisible
        if len(cuenta) > 1:
            su.notas.append(
                tr("Mezcla {len_cuenta} modelos de emisor; la tolerancia se toma del más numeroso ({su_emisor}).").format(len_cuenta=len(cuenta), su_emisor=su.emisor)
            )

        _perdidas(red, su, padre)
        if any(n.presion is None for n in emis):
            su.estado = SIN_CALCULO
            continue
        cab = red.nodos[su.cabecera]
        su.p_entrada = cab.presion
        minimas = {n.id: em.presion_minima(n) for n in emis}
        maximas = {n.id: em.presion_maxima(n) for n in emis}
        su.p_min, su.p_max = min(minimas.values()), max(maximas.values())
        su.nodo_critico = min(minimas, key=minimas.get)
        su.dh_total = su.p_max - su.p_min

        # laterales y portalateral
        entradas = []
        for lat in su.laterales:
            ps = [minimas[n] for n in lat.emisores] + [maximas[n] for n in lat.emisores]
            lat.dh = (max(ps) - min(ps)) if ps else 0.0
            nodo_e = red.nodos[lat.entrada]
            if nodo_e.presion is not None:
                entradas.append(nodo_e.presion)
        su.dh_lateral = max((lat.dh for lat in su.laterales), default=0.0)
        su.dh_portalateral = (max(entradas) - min(entradas)) if len(entradas) > 1 else 0.0

        # caudales que resultan, con la ley de cada emisor
        q_bajos, q_altos, ponderados, peso = [], [], 0.0, 0
        for n in emis:
            uno = _unitario(n)
            q_lo = uno.caudal_lh(max(0.0, minimas[n.id]))
            q_hi = uno.caudal_lh(max(0.0, maximas[n.id]))
            q_bajos.append(q_lo)
            q_altos.append(q_hi)
            k = em.n_emisores(n)
            ponderados += 0.5 * (q_lo + q_hi) * k
            peso += k
        su.q_min_lh, su.q_max_lh = min(q_bajos), max(q_altos)
        su.qvar_pct = hyd.variacion_caudal(su.q_max_lh, su.q_min_lh)
        q_med = ponderados / peso if peso else 0.0
        if (modelo.tipo or "").lower() in em.TIPOS_LOCALIZADO and q_med > 0:
            factor = 1.0 - 1.27 * max(0.0, modelo.cv) / math.sqrt(epp)
            su.ue = 100.0 * factor * su.q_min_lh / q_med

        su.q_med_lh, su.q_nom_lh = q_med, modelo.q_nom_lh
        su.p_media = sum(0.5 * (minimas[n.id] + maximas[n.id]) * em.n_emisores(n)
                         for n in emis) / max(1, peso)

        # presión que necesita la entrada. Un autocompensante tiene que tener
        # su mínima en el peor emisor; uno que no lo es, su nominal en
        # promedio: si no, da otro caudal que el del diseño agronómico
        su.autocompensante = bool(modelo.autocompensante)
        if modelo.autocompensante:
            # el mínimo de compensación más el margen del proyecto (2 m por
            # omisión), sin pasar de la nominal: la misma presión que pide la ADT
            uno = _unitario(red.nodos[su.nodo_critico])
            p_min_e = uno.p_min_mca
            margen = max(0.0, getattr(red.parametros, "margen_autocompensante", 2.0) or 0.0)
            p_req = min(uno.p_nom_mca, p_min_e + margen) if uno.p_nom_mca > 0 else p_min_e + margen
            # la presión de diseño escrita en el nodo (campo p_req), si el
            # proyectista puso otra que la nominal: manda, como en la ADT
            # (adt.presion_requerida). Así un gotero que regula desde 7.65 m se
            # diseña a 12 m aunque la ficha dé 1 bar de nominal
            critico = red.nodos[su.nodo_critico]
            escrita = getattr(critico, "presion_requerida", None)
            nominal = getattr(getattr(critico, "emisor", None), "p_nom_mca", 0.0) or 0.0
            if escrita is not None and escrita > 0 and abs(escrita - nominal) > 0.01:
                p_req = escrita
                if p_min_e > 0:
                    su.holgura = su.p_min - p_req
                    su.referencia = (tr("presión de diseño del emisor ({p_req:g} m, la mínima de {p_min_e:g} m más {p_req_p_min_e:g} m) en {su_nodo_critico}").format(p_req=p_req, p_min_e=p_min_e, p_req_p_min_e=p_req - p_min_e, su_nodo_critico=su.nodo_critico))
            elif p_min_e > 0:
                su.holgura = su.p_min - p_req
                su.referencia = (tr("presión mínima del emisor ({p_min_e:g} m) más el margen de {p_req_p_min_e:g} m en {su_nodo_critico}").format(p_min_e=p_min_e, p_req_p_min_e=p_req - p_min_e, su_nodo_critico=su.nodo_critico)
                                 if p_req > p_min_e else
                                 tr("presión mínima del emisor ({p_min_e:g} m) en {su_nodo_critico}").format(p_min_e=p_min_e, su_nodo_critico=su.nodo_critico))
        elif modelo.p_nom_mca > 0:
            su.holgura = su.p_media - modelo.p_nom_mca
            su.referencia = tr("presión nominal del emisor ({modelo_p_nom_mca:g} m) en promedio").format(modelo_p_nom_mca=modelo.p_nom_mca)
        if su.holgura is not None and su.p_entrada is not None:
            su.p_entrada_necesaria = su.p_entrada - su.holgura

        _lateral_maximo(red, su, modelo, reparto)
        _veredicto(su, modelo)
        texto = _texto_perdidas(su)
        if texto:
            su.notas.append(texto)
    return subunidades


def _perdidas(red: Red, su: Subunidad, padre) -> None:
    """Pérdida de carga y desnivel en el lateral peor y en el portalateral.

    Se acumula la pérdida de cada tramo desde la cabecera; sin cálculo (algún
    tramo sin `hf`) quedan en None.
    """
    acum: Dict[str, float] = {su.cabecera: 0.0}
    for nid in su.nodos[1:]:
        enlace = padre.get(nid)
        if enlace is None or enlace[0] not in acum:
            return
        t = red.tramos.get(enlace[1])
        if t is None or t.hf is None:
            return
        acum[nid] = acum[enlace[0]] + abs(t.hf)

    def cota(n):
        return red.nodos[n].cota or 0.0

    peor = None
    for lat in su.laterales:
        if not lat.nodos or lat.entrada not in acum:
            continue
        lejano = max(lat.nodos, key=lambda n: acum.get(n, 0.0))
        lat.hf = acum.get(lejano, 0.0) - acum[lat.entrada]
        lat.dz = cota(lejano) - cota(lat.entrada)
        if peor is None or lat.hf > peor.hf:
            peor = lat
    if peor is not None:
        su.hf_lateral, su.dz_lateral, su.lateral_critico = peor.hf, peor.dz, peor.entrada
    entradas = [lat.entrada for lat in su.laterales if lat.entrada in acum]
    if entradas:
        ultima = max(entradas, key=lambda n: acum[n])
        su.hf_portalateral = acum[ultima]
        su.dz_portalateral = cota(ultima) - cota(su.cabecera)


def _texto_perdidas(su: Subunidad) -> str:
    """Las pérdidas de lateral y portalateral, en una frase para el detalle."""
    partes = []
    if su.hf_lateral is not None:
        partes.append(
            tr("Lateral más desfavorable (entra en {su_lateral_critico}): pierde {su_hf_lateral:.2f} m con un desnivel de {su_dz_lateral:+.2f} m.").format(su_lateral_critico=su.lateral_critico, su_hf_lateral=su.hf_lateral, su_dz_lateral=su.dz_lateral))
    if su.hf_portalateral is not None:
        partes.append(
            tr("Portalateral, de la cabecera al último lateral: pierde {su_hf_portalateral:.2f} m con un desnivel de {su_dz_portalateral:+.2f} m.").format(su_hf_portalateral=su.hf_portalateral, su_dz_portalateral=su.dz_portalateral))
    return " ".join(partes)


#: (emisor, separación, tubería, pendiente, parámetros) -> (n, largo)
_LATERAL_MAXIMO: dict = {}


def _lateral_maximo(red, su: Subunidad, modelo, reparto: float) -> None:
    """Cuánto podría medir el lateral más largo con su diámetro y separación."""
    from .dimensionado import longitud_maxima_lateral

    candidatos = [lat for lat in su.laterales if lat.n_emisores > 0 and lat.longitud > 0]
    if not candidatos:
        return
    lat = max(candidatos, key=lambda lin: lin.longitud)
    su.lateral_mas_largo = lat.longitud
    tramo = next((red.tramos[t] for t in lat.tramos if red.tramos[t].tuberia is not None), None)
    if tramo is None:
        return
    separacion = lat.longitud / lat.n_emisores
    z0 = red.nodos[lat.entrada].cota
    # el extremo del lateral es el nodo más alejado de su entrada
    lejano = max(lat.nodos, key=lambda n: math.hypot(red.nodos[n].x - red.nodos[lat.entrada].x,
                                                   red.nodos[n].y - red.nodos[lat.entrada].y))
    z1 = red.nodos[lejano].cota
    pendiente = 100.0 * (z1 - z0) / lat.longitud
    parametros = red.parametros
    # las subunidades de una finca comparten emisor, tubería y separación: con
    # la pendiente redondeada a 0.1 % el resultado se reutiliza (en la uva, 32
    # búsquedas binarias de varios miles de emisores eran 5 s de cada cálculo)
    clave = (id(modelo), round(separacion, 3), id(tramo.tuberia), round(pendiente, 1),
             reparto, parametros.metodo_perdida, parametros.incluir_perdidas_locales,
             parametros.factor_perdidas_locales,
             getattr(parametros, "factor_locales_lateral", -1.0))
    hecho = _LATERAL_MAXIMO.get(clave)
    if hecho is None:
        try:
            hecho = longitud_maxima_lateral(
                modelo, separacion, tramo.tuberia, round(pendiente, 1), parametros, n_max=5000,
                reparto_lateral=reparto,
            )
        except (ValueError, ZeroDivisionError, OverflowError):
            return
        if len(_LATERAL_MAXIMO) > 256:
            _LATERAL_MAXIMO.clear()
        _LATERAL_MAXIMO[clave] = hecho
    n_max, largo = hecho
    su.lateral_max_n, su.lateral_max_m = n_max, largo


def _veredicto(su: Subunidad, modelo) -> None:
    """Manda la variación de CAUDAL, que es lo que pide la tolerancia.

    La de presión admisible se deduce a la presión nominal. Si la subunidad
    trabaja con presión de más, los caudales varían menos de lo que diría la
    presión y puede cumplir con una ΔH mayor; se avisa, porque al bajar la
    entrada a la nominal dejaría de cumplir. En un autocompensante la ΔH
    admisible es su banda, y salirse de ella sí es un fallo.
    """
    fallos = []
    pasa_dh = su.dh_admisible <= 0 or su.dh_total <= su.dh_admisible + TOLERANCIA_M
    if not pasa_dh and modelo.autocompensante:
        fallos.append(
            tr("La presión varía {su_dh_total:.2f} m dentro de la subunidad y la banda de regulación del emisor es de {su_dh_admisible:.2f} m.").format(su_dh_total=su.dh_total, su_dh_admisible=su.dh_admisible)
        )
    elif not pasa_dh and su.qvar_pct > su.tolerancia_pct + 0.5:
        fallos.append(
            tr("La presión varía {su_dh_total:.2f} m dentro de la subunidad y se admiten {su_dh_admisible:.2f} m.").format(su_dh_total=su.dh_total, su_dh_admisible=su.dh_admisible)
        )
    elif not pasa_dh:
        a_nominal = _qvar_a_nominal(su, modelo)
        texto = (
            tr("La presión varía {su_dh_total:.2f} m y a la presión nominal se admiten {su_dh_admisible:.2f} m, pero con la presión de trabajo actual los caudales solo varían un {su_qvar_pct:.1f} %.").format(su_dh_total=su.dh_total, su_dh_admisible=su.dh_admisible, su_qvar_pct=su.qvar_pct)
        )
        if a_nominal is not None and a_nominal > su.tolerancia_pct + 0.5:
            texto += (tr(" Si baja la entrada hasta la presión nominal, la variación subiría a un {a_nominal:.1f} %.").format(a_nominal=a_nominal))
        su.notas.append(texto)
    if su.qvar_pct > su.tolerancia_pct + 0.5:
        fallos.append(
            tr("Los caudales van de {su_q_min_lh:.2f} a {su_q_max_lh:.2f} L/h: un {su_qvar_pct:.1f} % de variación frente al {su_tolerancia_pct:g} % admitido.").format(su_q_min_lh=su.q_min_lh, su_q_max_lh=su.q_max_lh, su_qvar_pct=su.qvar_pct, su_tolerancia_pct=su.tolerancia_pct)
        )
    if modelo.p_min_mca > 0 and su.p_min is not None and su.p_min < modelo.p_min_mca - TOLERANCIA_M:
        texto = (
            tr("El emisor {su_nodo_critico} trabaja a {su_p_min:.2f} m, por debajo de los {modelo_p_min_mca:g} m de su mínima").format(su_nodo_critico=su.nodo_critico, su_p_min=su.p_min, modelo_p_min_mca=modelo.p_min_mca)
        )
        if modelo.autocompensante and su.p_entrada_necesaria is not None:
            texto += (tr(": la entrada necesita {su_p_entrada_neces:.2f} m y tiene {su_p_entrada:.2f} m.").format(su_p_entrada_neces=su.p_entrada_necesaria, su_p_entrada=su.p_entrada))
        else:
            texto += "."
        fallos.append(texto)
    if modelo.p_max_mca > 0 and su.p_max is not None and su.p_max > modelo.p_max_mca + TOLERANCIA_M:
        fallos.append(
            tr("La presión llega a {su_p_max:.2f} m, por encima de los {modelo_p_max_mca:g} m del emisor: regule la entrada.").format(su_p_max=su.p_max, modelo_p_max_mca=modelo.p_max_mca)
        )
    su.estado = NO_CUMPLE if fallos else CUMPLE
    su.notas = fallos + su.notas

    # cómo se reparte, lo cumpla o no
    if su.dh_lateral > su.dh_adm_lateral + TOLERANCIA_M:
        texto = (
            tr("Los laterales gastan {su_dh_lateral:.2f} m de los {su_dh_adm_lateral:.2f} m que les tocan").format(su_dh_lateral=su.dh_lateral, su_dh_adm_lateral=su.dh_adm_lateral)
        )
        if su.lateral_max_m is not None and su.lateral_mas_largo > 0:
            if su.lateral_max_m <= 0:
                texto += tr(": con su diámetro no cumple ni con un emisor; suba un diámetro.")
            elif su.lateral_max_m < su.lateral_mas_largo:
                texto += (
                    tr(": con su diámetro y separación admite {su_lateral_max_m:.0f} m ({su_lateral_max_n} emisores) y el más largo mide {su_lateral_mas_lar:.0f} m. Acórtelo, aliméntelo por el centro o suba un diámetro.").format(su_lateral_max_m=su.lateral_max_m, su_lateral_max_n=su.lateral_max_n, su_lateral_mas_lar=su.lateral_mas_largo)
                )
            else:
                texto += tr("; la pendiente del terreno es la que se lleva la diferencia.")
        else:
            texto += "."
        su.notas.append(texto)
    if su.dh_portalateral > su.dh_adm_portalateral + TOLERANCIA_M:
        su.notas.append(
            tr("El portalateral reparte {su_dh_portalateral:.2f} m entre sus laterales y le tocan {su_dh_adm_portalat:.2f} m: redimensiónelo telescópico con esa carga o parta la subunidad.").format(su_dh_portalateral=su.dh_portalateral, su_dh_adm_portalat=su.dh_adm_portalateral)
        )
    if su.holgura is None or su.p_entrada_necesaria is None:
        return
    if modelo.autocompensante:
        if su.estado == CUMPLE and su.holgura > 2.0:
            su.notas.append(
                tr("Sobran {su_holgura:.1f} m sobre la {su_referencia}: con {su_p_entrada_neces:.1f} m a la entrada bastaría.").format(su_holgura=su.holgura, su_referencia=su.referencia, su_p_entrada_neces=su.p_entrada_necesaria)
            )
    elif su.q_nom_lh > 0 and abs(su.q_med_lh / su.q_nom_lh - 1.0) > 0.05:
        signo = tr("más") if su.q_med_lh > su.q_nom_lh else "menos"
        su.notas.append(
            tr("Los emisores dan en promedio {su_q_med_lh:.2f} L/h, un {abs_100_su_q_med_l:.0f} % {signo} que los {su_q_nom_lh:g} L/h nominales con los que se calculó el tiempo de riego. Con {su_p_entrada_neces:.1f} m a la entrada trabajarían a su presión nominal.").format(su_q_med_lh=su.q_med_lh, abs_100_su_q_med_l=abs(100 * (su.q_med_lh / su.q_nom_lh - 1)), signo=signo, su_q_nom_lh=su.q_nom_lh, su_p_entrada_neces=su.p_entrada_necesaria)
        )


# ---------------------------------------------------------------------------
# salida
# ---------------------------------------------------------------------------


def _qvar_a_nominal(su: Subunidad, modelo) -> Optional[float]:
    """La variación de caudal si la presión media bajara a la nominal."""
    if su.holgura is None or su.p_min is None or su.p_max is None:
        return None
    q_lo = modelo.caudal_lh(max(0.0, su.p_min - su.holgura))
    q_hi = modelo.caudal_lh(max(0.0, su.p_max - su.holgura))
    return hyd.variacion_caudal(q_hi, q_lo)


def resumen(subunidades: Sequence[Subunidad]) -> dict:
    evaluadas = [s for s in subunidades if s.estado != SIN_CALCULO]
    malas = [s for s in evaluadas if s.problema]
    return {"total": len(subunidades), "evaluadas": len(evaluadas), "no_cumplen": len(malas),
            "ids": [s.id for s in malas]}


def mensajes(subunidades: Sequence[Subunidad]) -> List[str]:
    """Una línea para el panel de mensajes; vacía si todas cumplen."""
    r = resumen(subunidades)
    if not r["evaluadas"]:
        return []
    if not r["no_cumplen"]:
        if r["evaluadas"] == 1:
            return [tr("La subunidad cumple la tolerancia de caudal.")]
        return [tr("Las {r_evaluadas} subunidades cumplen la tolerancia de caudal.").format(r_evaluadas=r['evaluadas'])]
    malas = [s for s in subunidades if s.problema]
    peor = max(malas, key=lambda s: (s.uso_pct or 0.0, s.qvar_pct))
    muestra = ", ".join(s.id for s in malas[:6]) + (
        tr(" (+{len_malas_6} más)").format(len_malas_6=len(malas) - 6) if len(malas) > 6 else "")
    return [
        tr("{len_malas} de {r_evaluadas} subunidades no cumplen la tolerancia de caudal ({muestra}). La peor es {peor_id}: {peor_notas_0_if_pe} Vea la pestaña Subunidades del panel Resultados.").format(len_malas=len(malas), r_evaluadas=r['evaluadas'], muestra=muestra, peor_id=peor.id, peor_notas_0_if_pe=peor.notas[0] if peor.notas else '')
    ]


def tabla_html(subunidades: Sequence[Subunidad]) -> str:
    filas = []
    for s in subunidades:
        if s.estado == SIN_CALCULO:
            continue
        color = "#b91c1c" if s.problema else "#15803d"
        filas.append(
            "<tr>"
            f"<td>{s.id}</td><td>{s.sector or ''}</td><td>{s.n_emisores}</td>"
            f"<td>{s.dh_total:.2f} / {s.dh_admisible:.2f}</td>"
            f"<td>{s.dh_lateral:.2f} / {s.dh_adm_lateral:.2f}</td>"
            f"<td>{s.dh_portalateral:.2f} / {s.dh_adm_portalateral:.2f}</td>"
            f"<td>{_m(s.hf_lateral)}</td><td>{_m(s.dz_lateral)}</td>"
            f"<td>{_m(s.hf_portalateral)}</td><td>{_m(s.dz_portalateral)}</td>"
            f"<td>{s.qvar_pct:.1f}</td>"
            f"<td>{'' if s.ue is None else f'{s.ue:.1f}'}</td>"
            f"<td style='color:{color}'>{s.estado}</td>"
            "</tr>"
        )
    if not filas:
        return tr("<p>No hay subunidades calculadas.</p>")
    return (
        tr("<table border='1' cellspacing='0' cellpadding='3'>"
        "<tr><th>Portalateral</th><th>Subunidad</th><th>Emisores</th><th>ΔH total / adm. (m)</th>"
        "<th>ΔH lateral / parte (m)</th><th>ΔH portalateral / parte (m)</th>"
        "<th>hf lateral (m)</th><th>Δz lateral (m)</th>"
        "<th>hf portalateral (m)</th><th>Δz portalateral (m)</th>"
        "<th>Δq (%)</th><th>UE (%)</th><th>Estado</th></tr>")
        + "".join(filas) + "</table>"
    )


def _m(valor) -> str:
    return "" if valor is None else f"{valor:.2f}"


def _clave_natural(texto):
    import re

    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(texto))]


# ---------------------------------------------------------------------------
# borrar la red de una subunidad
# ---------------------------------------------------------------------------


@dataclass
class RedDeSubunidad:
    """Lo que se borra al vaciar una subunidad (un polígono)."""

    tramos: List[str] = field(default_factory=list)
    nodos: List[str] = field(default_factory=list)
    portalaterales: int = 0
    laterales: int = 0
    largo_portalateral: float = 0.0
    largo_lateral: float = 0.0
    emisores: int = 0             # emisores reales (un nodo puede agrupar varios)
    valvulas: int = 0             # las de entrada que se van con ella (0.141.0)

    @property
    def vacia(self) -> bool:
        return not self.tramos


def red_de_poligono(red: Red, contiene, etiqueta: str = "") -> RedDeSubunidad:
    """Los portalaterales, laterales y nodos que son de la subunidad del polígono.

    Un tramo es del polígono si su campo `subunidad` es el nombre del polígono
    o, sin ese dato, si su punto medio cae dentro (`contiene((x, y))`). Pero no
    se borra tramo a tramo: se borran las subunidades hidráulicas enteras (lo
    que cuelga de una cabecera, ver `identificar`) cuyo largo está sobre todo
    en el polígono. Así un portalateral que corre por la calle, fuera del
    polígono, se va con sus laterales en vez de quedarse colgando, y lo que
    sale del mismo hidrante hacia la subunidad vecina se queda. Los tramos del
    polígono que no cuelgan de ninguna cabecera (una red sin fuente) se borran
    igual.

    Los nodos que se borran son las uniones y los emisores, extremos de esos
    tramos, que no tocan ningún otro. La cabecera se queda: tiene la secundaria
    o, si es un hidrante, es la entrada de la subunidad aunque nada llegue
    todavía a ella.
    """
    etiqueta = str(etiqueta or "")

    def es_del_poligono(t) -> bool:
        sub = str(getattr(t, "subunidad", "") or "")
        if sub:
            return bool(etiqueta) and sub == etiqueta
        a, b = red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)
        if a is None or b is None:
            return False
        return bool(contiene(((a.x + b.x) / 2.0, (a.y + b.y) / 2.0)))

    propios = {tid for tid, t in red.tramos.items()
               if t.tipo in TIPOS_SUBUNIDAD and es_del_poligono(t)}
    if not propios:
        return RedDeSubunidad()

    borrar = set()
    en_alguna = set()
    try:
        subunidades = identificar(red)
    except Exception:  # noqa: BLE001  sin árbol (red sin fuente): solo los propios
        subunidades = []
    for su in subunidades:
        en_alguna.update(su.tramos)
        total = sum(red.tramos[t].longitud for t in su.tramos if t in red.tramos)
        dentro = sum(red.tramos[t].longitud for t in su.tramos
                     if t in propios and t in red.tramos)
        if su.tramos and dentro > 0.5 * total:
            borrar.update(su.tramos)
    borrar.update(t for t in propios if t not in en_alguna)

    salida = RedDeSubunidad(tramos=sorted(borrar, key=_clave_natural))
    extremos = set()
    # se cuentan tuberías, no tramos: un lateral partido en cien tramos (uno
    # por emisor) es uno. Arranca uno donde ningún tramo del mismo tipo llega
    # a su nodo inicial ni sale de su nodo final hacia atrás.
    llegan: Dict[TipoTramo, set] = {TipoTramo.PORTALATERAL: set(), TipoTramo.LATERAL: set()}
    for tid in borrar:
        t = red.tramos[tid]
        llegan[t.tipo].add(t.nodo_fin)
    for tid in borrar:
        t = red.tramos[tid]
        extremos.update((t.nodo_ini, t.nodo_fin))
        arranca = t.nodo_ini not in llegan[t.tipo]
        if t.tipo == TipoTramo.PORTALATERAL:
            salida.portalaterales += int(arranca)
            salida.largo_portalateral += t.longitud
        else:
            salida.laterales += int(arranca)
            salida.largo_lateral += t.longitud
    # la válvula de entrada (la reductora) se va con su subunidad: la que llega a
    # una cabecera que se queda sin nada más que lo que se borra (0.141.0). Las
    # del cabezal y las que alimentan otras cosas se quedan
    from . import cabezal as cabezal_mod

    tocan: Dict[str, set] = {}
    for tid, t in red.tramos.items():
        for n in (t.nodo_ini, t.nodo_fin):
            tocan.setdefault(n, set()).add(tid)
    for tid, t in list(red.tramos.items()):
        if tid in borrar or not t.es_valvula or cabezal_mod.es_tramo_cabezal(t):
            continue
        if t.nodo_fin in extremos and not (tocan.get(t.nodo_fin, set()) - borrar - {tid}):
            borrar.add(tid)
            salida.tramos.append(tid)
            salida.valvulas += 1
            extremos.update((t.nodo_ini, t.nodo_fin))
    otros = set()
    for tid, t in red.tramos.items():
        if tid not in borrar:
            otros.update((t.nodo_ini, t.nodo_fin))
    # solo uniones y emisores: un hidrante se queda aunque nada llegue todavía a
    # él (la secundaria sin dibujar)
    salida.nodos = sorted((n for n in extremos if n not in otros and n in red.nodos
                           and red.nodos[n].tipo in (TipoNodo.UNION, TipoNodo.EMISOR)),
                          key=_clave_natural)
    salida.emisores = sum(em.n_emisores(red.nodos[n]) for n in salida.nodos
                          if red.nodos[n].tipo == TipoNodo.EMISOR)
    return salida
