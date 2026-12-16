"""Los rótulos del plano de riego, al modo de los planos de obra.

Puro Python: decide qué dice cada rótulo y dónde va, en coordenadas del
proyecto. `gis.rotulos_plano` los guarda en el GeoPackage y les pone el estilo.

Lo que lleva el plano (como en el bosquejo de un plano de obra):

* **Tuberías** (conducción, matriz, secundaria y portalaterales): diámetro
  nominal/clase-longitud, «160/5-160m», a lo largo de cada tirada continua del
  mismo tipo y diámetro.
* **Válvulas**: el nombre «V-1» y debajo, dentro de un triángulo, la presión
  aguas abajo de la válvula, que es la de entrada a la subunidad (m).
* **Subunidades**, en su centro: el turno en un rectángulo («T-I»), el área
  («1.5 has»), el caudal en un círculo («7.62 l/s») y el número de laterales.
* **Laterales**: con una flecha que señala uno de ellos, el detalle: emisor,
  diámetro/clase del lateral, caudal del emisor, separación y largo.

Los tamaños se dan en milímetros de papel y las separaciones entre rótulos se
pasan a metros con la escala del plano (`m_por_mm` = escala / 1000), de modo
que al imprimir cada cosa sale del tamaño pensado y no se monta sobre la otra.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from .red import Red, TipoNodo, TipoTramo

Punto = Tuple[float, float]

#: Tuberías que se rotulan con diámetro/clase-longitud. Los laterales no: son
#: muchos e iguales, y van en el detalle de cada subunidad.
TIPOS_ROTULADOS = (TipoTramo.IMPULSION, TipoTramo.MATRIZ, TipoTramo.SECUNDARIA,
                   TipoTramo.PORTALATERAL)

#: Alto del texto en el papel, mm, por clase de rótulo.
TAMANOS = {
    "tuberia": 2.2,
    "valvula": 2.8,
    "presion": 2.2,
    "turno": 2.8,
    "area": 2.8,
    "caudal": 2.4,
    "laterales": 2.6,
    "detalle": 1.9,
}

#: Separación vertical, en mm de papel, de los rótulos del centro de la
#: subunidad respecto de su punto: turno arriba, área, caudal y laterales.
BLOQUE_SUBUNIDAD = (("turno", 11.0), ("area", 3.5), ("caudal", -5.0), ("laterales", -13.5))

#: Del lateral señalado al centro del texto de su detalle, mm de papel: el
#: texto (tres líneas) queda justo al lado de la flecha que va sobre el lateral.
LADO_DETALLE = 4.8

#: Alto del bloque del centro de la subunidad, mm: si la subunidad no lo deja
#: caber en el papel, el plano necesita una hoja mayor.
ALTO_BLOQUE_MM = 32.0

ROMANOS = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
           (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


@dataclass
class Rotulo:
    x: float
    y: float
    texto: str
    clase: str
    #: grados, antihorario desde el este (como un ángulo matemático)
    angulo: float = 0.0
    subunidad: str = ""

    @property
    def tamano(self) -> float:
        return TAMANOS.get(self.clase, 2.5)


@dataclass
class Guia:
    """Una flecha del rótulo a lo que señala; la punta va en el último punto."""

    puntos: List[Punto]
    clase: str = "flecha"
    subunidad: str = ""


@dataclass
class SubunidadPlano:
    nombre: str
    turno: str
    area_ha: float
    #: punto donde va el bloque de rótulos: dentro del polígono y lejos del borde
    centro: Punto
    #: el anillo exterior del polígono (para saber hacia dónde queda «adentro»)
    anillo: Sequence[Punto] = ()


@dataclass
class RotulosPlano:
    rotulos: List[Rotulo] = field(default_factory=list)
    guias: List[Guia] = field(default_factory=list)
    avisos: List[str] = field(default_factory=list)

    def de_clase(self, clase: str) -> List[Rotulo]:
        return [r for r in self.rotulos if r.clase == clase]


# ---------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------


def _numero(v: float, decimales: int = 2) -> str:
    """«1.5», «0.45», «15»: sin ceros de más."""
    t = f"{v:.{decimales}f}"
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    return t or "0"


def diametro_nominal(tuberia) -> str:
    """«110» de «110 mm»; «3"» se queda como está."""
    n = str(getattr(tuberia, "nominal", "") or "").strip()
    return re.sub(r"\s*mm$", "", n)


def clase_corta(tuberia) -> str:
    """«6» de «PN 6», «7.5» de «C-7.5», «10» de «Clase 10»: solo el número."""
    c = str(getattr(tuberia, "clase", "") or "").strip()
    m = re.search(r"\d+(?:[.,]\d+)?", c)
    return m.group(0).replace(",", ".") if m else c


def diametro_mm(tuberia) -> str:
    """El diámetro en milímetros, sin unidad: el exterior de la ficha («110» del
    PVC de 4", que es 110 mm por fuera), que es como se piden y se rotulan los
    tubos; si no lo hay, el nominal sin «mm»."""
    de = float(getattr(tuberia, "de_mm", 0.0) or 0.0)
    if de > 0:
        return _numero(de, 1)
    return diametro_nominal(tuberia)


def texto_tuberia(tuberia, longitud_m: float) -> str:
    """«160/5-160m»: diámetro en mm/clase-longitud, sin las unidades del diámetro."""
    dn = diametro_mm(tuberia)
    clase = clase_corta(tuberia)
    return f"{dn}/{clase}-{longitud_m:.0f}m" if clase else f"{dn}-{longitud_m:.0f}m"


def romano(n: int) -> str:
    if n <= 0:
        return str(n)
    partes = []
    for valor, letra in ROMANOS:
        while n >= valor:
            partes.append(letra)
            n -= valor
    return "".join(partes)


def texto_turno(turno: str) -> str:
    """«T-I» del turno 1; si el turno no es un número, «T-<lo que diga>»."""
    t = str(turno or "").strip()
    if not t:
        return ""
    m = re.fullmatch(r"[Tt]?\s*-?\s*(\d+)", t)
    return f"T-{romano(int(m.group(1)))}" if m else f"T-{t}"


def nombre_valvula(id_tramo: str, orden: int) -> str:
    """«V-1» de «VA1» (o de su número de orden si el id no trae número)."""
    m = re.search(r"(\d+)\s*$", str(id_tramo or ""))
    return f"V-{int(m.group(1)) if m else orden}"


def texto_presion(p_m: Optional[float]) -> str:
    return "" if p_m is None else _numero(p_m, 1)


def texto_caudal(q_ls: float) -> str:
    return f"{q_ls:.2f}\nl/s"


def texto_area(area_ha: float) -> str:
    return f"{_numero(area_ha, 2)} has"


def texto_laterales(n: int) -> str:
    return f"{n} lateral" + ("" if n == 1 else "es")


def texto_detalle(nombre_emisor: str, tuberia, q_lh: float, separacion_m: float,
                  largo_m: float) -> str:
    """Tres líneas, como en los planos de obra:

        HYDRO PC 1.6 L/h
        16/35/1.6/0.50 M
        100 M

    el emisor; diámetro/clase del lateral/caudal del emisor (L/h)/separación
    entre emisores; y el largo del lateral más largo de la subunidad.
    """
    partes = []
    if tuberia is not None:
        partes.append(diametro_nominal(tuberia))
        c = clase_corta(tuberia)
        if c:
            partes.append(c)
    if q_lh > 0:
        partes.append(_numero(q_lh, 2 if q_lh < 10 else (1 if q_lh < 100 else 0)))
    if separacion_m > 0:
        partes.append(f"{separacion_m:.2f}")
    medio = "/".join(partes) + (" M" if separacion_m > 0 else "")
    lineas = [x for x in (str(nombre_emisor or "").strip(), medio, f"{largo_m:.0f} M") if x]
    return "\n".join(lineas)


def emisor_del_lateral(red: Red, ids: Sequence[str], largo_m: float):
    """(nombre, caudal de un emisor en L/h, separación en m) del lateral.

    Un lateral dibujado emisor a emisor trae la separación en sus tramos. Uno
    agrupado (un solo nudo que representa n goteros, como en los proyectos
    grandes) trae el emisor equivalente: el caudal de cada gotero es el del
    nudo entre n, y la separación, el largo entre n.
    """
    nodos = []
    for i in ids:
        for nid in (red.tramos[i].nodo_ini, red.tramos[i].nodo_fin):
            n = red.nodos.get(nid)
            if n is not None and n.emisor is not None and n not in nodos:
                nodos.append(n)
    if not nodos:
        return "", 0.0, 0.0
    e = nodos[0].emisor
    n_em = sum(max(1, int(getattr(n, "n_emisores", 1) or 1)) for n in nodos)
    if n_em > len(nodos):
        return e.nombre, e.q_nom_lh / max(1, int(nodos[0].n_emisores or 1)), largo_m / n_em
    return e.nombre, e.q_nom_lh, _separacion(red, ids)


# ---------------------------------------------------------------------------
# Geometría
# ---------------------------------------------------------------------------


def _largo(pts: Sequence[Punto]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def punto_a_lo_largo(pts: Sequence[Punto], fraccion: float) -> Tuple[Punto, float]:
    """(punto, ángulo del segmento en grados) a esa fracción del largo."""
    if not pts:
        return (0.0, 0.0), 0.0
    if len(pts) == 1:
        return pts[0], 0.0
    objetivo = _largo(pts) * max(0.0, min(1.0, fraccion))
    andado = 0.0
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        if d <= 0:
            continue
        if andado + d >= objetivo:
            t = (objetivo - andado) / d
            return ((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])),
                    math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))
        andado += d
    a, b = pts[-2], pts[-1]
    return b, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def distancia_a_linea(p: Punto, pts: Sequence[Punto]) -> float:
    """Distancia del punto a la polilínea (a sus segmentos, no a sus vértices)."""
    mejor = math.inf
    for a, b in zip(pts, pts[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 <= 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
        mejor = min(mejor, math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy))
    if mejor == math.inf and pts:
        mejor = math.hypot(p[0] - pts[0][0], p[1] - pts[0][1])
    return mejor


def derecho(angulo: float) -> float:
    """El ángulo del texto para que se lea de abajo arriba o de izquierda a derecha."""
    a = (angulo + 180.0) % 360.0 - 180.0
    if a > 90.0:
        a -= 180.0
    elif a <= -90.0:
        a += 180.0
    return a


def _normal(angulo: float) -> Punto:
    """El lado «de arriba» de un texto con ese ángulo (ya derecho)."""
    r = math.radians(angulo)
    return (-math.sin(r), math.cos(r))


def tiradas(red: Red, traza: Callable, tipos=TIPOS_ROTULADOS,
            entra: Callable = lambda t: True) -> List[Tuple[object, List[str], List[Punto]]]:
    """(tubería, ids de tramo, puntos) de cada tirada continua del mismo tipo y tubería.

    Se une por los nudos donde solo se tocan dos tramos del grupo y ninguna
    otra tubería ni válvula (los laterales no cuentan): así cada tirada va de
    un ramal al siguiente, como los tramos de un plano de obra, y no se parte
    en cada lateral que sale de un portalateral.
    """
    grado: Dict[str, int] = {}
    for t in red.tramos.values():
        if t.tipo != TipoTramo.LATERAL:
            grado[t.nodo_ini] = grado.get(t.nodo_ini, 0) + 1
            grado[t.nodo_fin] = grado.get(t.nodo_fin, 0) + 1
    grupos: Dict[Tuple, List] = {}
    for t in red.tramos.values():
        if t.tipo in tipos and t.tuberia is not None and entra(t):
            clave = (t.tipo, diametro_nominal(t.tuberia), clase_corta(t.tuberia),
                     getattr(t.tuberia, "material", ""))
            grupos.setdefault(clave, []).append(t)
    salida = []
    for tramos in grupos.values():
        por_nodo: Dict[str, List] = {}
        for t in tramos:
            por_nodo.setdefault(t.nodo_ini, []).append(t)
            por_nodo.setdefault(t.nodo_fin, []).append(t)
        hecho: Set[str] = set()

        def orientado(t, desde):
            pts = list(traza(t) or [])
            n = red.nodos.get(desde)
            if len(pts) >= 2 and n is not None and \
                    math.hypot(pts[0][0] - n.x, pts[0][1] - n.y) > \
                    math.hypot(pts[-1][0] - n.x, pts[-1][1] - n.y):
                pts = pts[::-1]
            return pts

        for t0 in tramos:
            if t0.id in hecho:
                continue
            hecho.add(t0.id)
            ids = [t0.id]
            pts = orientado(t0, t0.nodo_ini)
            if not pts:
                continue
            for extremo, adelante in ((t0.nodo_fin, True), (t0.nodo_ini, False)):
                nodo = extremo
                while len(por_nodo.get(nodo, ())) == 2 and grado.get(nodo, 0) == 2:
                    sig = next((t for t in por_nodo[nodo] if t.id not in hecho), None)
                    if sig is None:
                        break
                    hecho.add(sig.id)
                    tramo = orientado(sig, nodo)
                    if not tramo:
                        break
                    if adelante:
                        pts = pts + tramo[1:]
                        ids.append(sig.id)
                    else:
                        pts = tramo[::-1][:-1] + pts
                        ids.insert(0, sig.id)
                    nodo = sig.nodo_fin if sig.nodo_ini == nodo else sig.nodo_ini
            salida.append((t0.tuberia, ids, pts))
    return salida


def _extremos(red: Red, ids: Sequence[str]) -> Set[str]:
    """Los nudos de los extremos de una tirada (los que aparecen una sola vez)."""
    cuenta: Dict[str, int] = {}
    for i in ids:
        t = red.tramos[i]
        for n in (t.nodo_ini, t.nodo_fin):
            cuenta[n] = cuenta.get(n, 0) + 1
    return {n for n, c in cuenta.items() if c == 1}


def agrupar_cortos(red: Red, lista, k: float):
    """(tubería, ids, puntos, largo a rotular) de cada tramo que lleva rótulo.

    Un tramo cuyo rótulo no cabe a lo largo (en el papel es más corto que el
    texto) no lleva el suyo: su largo se suma al del tramo vecino del mismo
    diámetro y clase, con el que comparte un extremo; de haber dos vecinos, al
    más largo. Si no tiene vecino del mismo diámetro, se rotula igual.
    """
    datos = []
    for tub, ids, pts in lista:
        largo = sum(red.tramos[i].longitud or 0.0 for i in ids)
        clave = (red.tramos[ids[0]].tipo, diametro_mm(tub), clase_corta(tub),
                 getattr(tub, "material", ""))
        datos.append({"tub": tub, "ids": ids, "pts": pts, "largo": largo, "suma": largo,
                      "clave": clave, "ext": _extremos(red, ids), "vivo": True})

    def corto(d) -> bool:
        texto = texto_tuberia(d["tub"], d["suma"])
        return _largo(d["pts"]) < (_largo_texto(texto, TAMANOS["tuberia"]) + 2.0) * k

    for d in sorted(datos, key=lambda d: d["largo"]):
        if not d["vivo"] or not corto(d):
            continue
        vecinos = [v for v in datos if v is not d and v["vivo"] and v["clave"] == d["clave"]
                   and v["ext"] & d["ext"]]
        if not vecinos:
            continue
        v = max(vecinos, key=lambda v: v["largo"])
        v["suma"] += d["suma"]
        d["vivo"] = False
    return [(d["tub"], d["ids"], d["pts"], d["suma"]) for d in datos if d["vivo"]]


def laterales(red: Red, traza: Callable) -> List[Tuple[str, List[str], List[Punto]]]:
    """(subunidad, ids, puntos) de cada lateral: desde el nudo del portalateral
    (o el hidrante) hasta el último emisor."""
    lat = [t for t in red.tramos.values() if t.tipo == TipoTramo.LATERAL]
    por_nodo: Dict[str, List] = {}
    for t in lat:
        por_nodo.setdefault(t.nodo_ini, []).append(t)
        por_nodo.setdefault(t.nodo_fin, []).append(t)

    def es_arranque(nid: str) -> bool:
        n = red.nodos.get(nid)
        return n is not None and n.tipo != TipoNodo.EMISOR

    salida = []
    hecho: Set[str] = set()
    for t0 in lat:
        if t0.id in hecho:
            continue
        inicio = t0.nodo_ini if es_arranque(t0.nodo_ini) else (
            t0.nodo_fin if es_arranque(t0.nodo_fin) else None)
        if inicio is None:
            continue
        ids, pts = [], []
        nodo, tramo = inicio, t0
        while tramo is not None and tramo.id not in hecho:
            hecho.add(tramo.id)
            ids.append(tramo.id)
            trozo = list(traza(tramo) or [])
            n = red.nodos.get(nodo)
            if len(trozo) >= 2 and n is not None and \
                    math.hypot(trozo[0][0] - n.x, trozo[0][1] - n.y) > \
                    math.hypot(trozo[-1][0] - n.x, trozo[-1][1] - n.y):
                trozo = trozo[::-1]
            pts = pts + (trozo[1:] if pts else trozo)
            nodo = tramo.nodo_fin if tramo.nodo_ini == nodo else tramo.nodo_ini
            if es_arranque(nodo):
                break
            tramo = next((t for t in por_nodo.get(nodo, ()) if t.id not in hecho), None)
        salida.append((t0.subunidad or "", ids, pts))
    return salida


def _separacion(red: Red, ids: Sequence[str]) -> float:
    """Separación típica entre emisores del lateral: la mediana de sus tramos
    sin contar el primero (que va del portalateral al primer emisor)."""
    largos = sorted(red.tramos[i].longitud for i in ids[1:] if red.tramos[i].longitud)
    if not largos:
        largos = sorted(red.tramos[i].longitud for i in ids if red.tramos[i].longitud)
    return largos[len(largos) // 2] if largos else 0.0


# ---------------------------------------------------------------------------
# El plano
# ---------------------------------------------------------------------------


def construir(
    red: Red,
    traza: Callable,
    subunidades: Sequence[SubunidadPlano],
    m_por_mm: float,
    presion_valvula: Optional[Dict[str, float]] = None,
    caudal_subunidad: Optional[Dict[str, float]] = None,
) -> RotulosPlano:
    """Todos los rótulos del plano.

    `traza(tramo)` da los puntos del tramo (sin ella, de nudo a nudo).
    `m_por_mm`: metros del terreno por milímetro de papel (escala / 1000).
    `presion_valvula`: id de la válvula → presión aguas abajo, m (la del turno
    en que riega); `caudal_subunidad`: nombre → caudal, L/s.
    """
    presion_valvula = presion_valvula or {}
    caudal_subunidad = caudal_subunidad or {}
    k = max(m_por_mm, 1e-6)
    res = RotulosPlano()

    # --- subunidades ----------------------------------------------------------
    todos = laterales(red, traza)
    cuenta: Dict[str, int] = {}
    for nombre, _i, _p in todos:
        cuenta[nombre] = cuenta.get(nombre, 0) + 1
    centros: Dict[str, Punto] = {}
    for su in subunidades:
        centros[su.nombre] = su.centro
        cx, cy = su.centro
        q = caudal_subunidad.get(su.nombre)
        textos = {
            "turno": texto_turno(su.turno),
            "area": texto_area(su.area_ha) if su.area_ha > 0 else "",
            "caudal": texto_caudal(q) if q else "",
        }
        n_lat = cuenta.get(su.nombre, 0)
        textos["laterales"] = texto_laterales(n_lat) if n_lat else ""
        for clase, dy in BLOQUE_SUBUNIDAD:
            if textos.get(clase):
                res.rotulos.append(Rotulo(cx, cy + dy * k, textos[clase], clase, 0.0, su.nombre))

    # --- lo ya puesto: estorbos para lo que falta ------------------------------
    estorbos = Estorbos(k)
    for r in res.rotulos:
        estorbos.poner(caja_rotulo(r, k))
    lista_tiradas = [x for x in tiradas(red, traza) if len(x[2]) >= 2]
    for _tub, _ids, pts in lista_tiradas:
        for p_, q_ in zip(pts, pts[1:]):
            estorbos.linea(p_, q_)
    anillos = {su.nombre: list(su.anillo) for su in subunidades if su.anillo}

    # --- válvulas: el triángulo con la presión, siempre en el mismo sitio
    # respecto de su hidrante, y el número encima del triángulo -------------
    # Se ponen antes que los rótulos de tuberías: tienen sitio fijo, y son los
    # de las tuberías los que se corren para no montarse con ellas.
    valvulas = sorted((t for t in red.tramos.values() if t.tipo == TipoTramo.VALVULA
                       and t.subunidad), key=lambda t: _clave_natural(t.id))
    for orden, t in enumerate(valvulas, start=1):
        n = red.nodos.get(t.nodo_fin)
        if n is None:
            continue
        c = centros.get(t.subunidad)
        anillo_su = anillos.get(t.subunidad)
        if anillo_su and len(anillo_su) >= 3:
            bx, by = esquina_inferior_derecha(anillo_su, k)
        else:
            bx, by = posicion_valvula(red, traza, t.nodo_fin, c, k, t.subunidad)
        nombre = nombre_valvula(t.id, orden)
        ancho_nombre = _largo_texto(nombre, TAMANOS["valvula"])
        p = presion_valvula.get(t.id)
        if p is not None:
            res.rotulos.append(Rotulo(bx, by, texto_presion(p), "presion", 0.0, t.subunidad))
        res.rotulos.append(Rotulo(bx, by + ENCIMA_TRIANGULO * k, nombre, "valvula", 0.0,
                                  t.subunidad))
        medio = max(TRIANGULO / 2, ancho_nombre / 2)
        estorbos.poner((bx - medio * k, by - 6.0 * k, bx + medio * k,
                        by + (ENCIMA_TRIANGULO + 1.8) * k))
        if p is None:
            res.avisos.append(f"La válvula {t.id} no tiene presión calculada: sale sin triángulo.")

    # --- tuberías: diámetro/clase-longitud junto a cada tramo -----------------
    # un tramo muy corto para su rótulo suma su largo al tramo vecino del mismo
    # diámetro (el anterior o el siguiente) y no lleva rótulo propio
    tramos_rot = agrupar_cortos(red, lista_tiradas, k)
    # los más largos primero: son los que tienen sitio de sobra para correrse
    tramos_rot.sort(key=lambda x: -_largo(x[2]))
    for tub, ids, pts, largo in tramos_rot:
        texto = texto_tuberia(tub, largo)
        su = red.tramos[ids[0]].subunidad or ""
        c = centros.get(su)
        mejor = None
        for frac in (0.5, 0.38, 0.62, 0.26, 0.74, 0.15, 0.85):
            (x, y), ang = punto_a_lo_largo(pts, frac)
            ang = derecho(ang)
            nx, ny = _normal(ang)
            # el de un portalateral, de preferencia del lado de su subunidad: dos
            # portalaterales que corren juntos por el lindero quedan cada uno en la suya
            if c is not None and (c[0] - x) * nx + (c[1] - y) * ny < 0:
                nx, ny = -nx, -ny
            for lado, castigo in ((1.0, 0.0), (-1.0, 6.0)):
                d = 1.9 * k * lado
                r = Rotulo(x + nx * d, y + ny * d, texto, "tuberia", ang, su)
                caja = caja_rotulo(r, k)
                costo = estorbos.costo(caja) + castigo + abs(frac - 0.5) * 8
                if mejor is None or costo < mejor[0]:
                    mejor = (costo, r, caja)
        _c, r, caja = mejor
        estorbos.poner(caja)
        res.rotulos.append(r)

    # --- detalle de los laterales: paralelo a uno de ellos, con su flecha -------
    por_su: Dict[str, List] = {}
    for nombre, ids, pts in todos:
        por_su.setdefault(nombre, []).append((ids, pts))
    for nombre, lista in por_su.items():
        if not nombre:
            continue
        lista = [x for x in lista if len(x[1]) >= 2]
        if not lista:
            continue
        c = centros.get(nombre)
        anillo = anillos.get(nombre)
        largo = max(sum(red.tramos[i].longitud or 0.0 for i in x[0]) for x in lista)
        # el lateral señalado: a la izquierda del bloque del centro y cerca de
        # él (a un tercio del camino hacia el borde), con el texto también a
        # su izquierda. «Izquierda» es el lado de arriba del texto ya derecho:
        # el oeste si los laterales van de norte a sur, el norte si van de este
        # a oeste.
        candidatos = []
        if c is not None:
            lados = []
            for x in lista:
                (mx, my), ang = punto_a_lo_largo(x[1], 0.5)
                nx_, ny_ = _normal(derecho(ang))
                lados.append(((mx - c[0]) * nx_ + (my - c[1]) * ny_, x))
            izquierda = [d for d in lados if d[0] > 0] or [(abs(d[0]), d[1]) for d in lados]
            smax = max(d[0] for d in izquierda) or 1.0
            for meta in (0.3, 0.25, 0.35, 0.4, 0.2, 0.45, 0.5, 0.6):
                elegido = min(izquierda, key=lambda d: abs(d[0] - meta * smax))
                if all(elegido[1] is not x for _m, x in candidatos):
                    candidatos.append((meta, elegido[1]))
        else:
            candidatos = [(0.3, lista[len(lista) // 2])]
        mejor = None
        for meta, (ids, pts) in candidatos:
            propio = sum(red.tramos[i].longitud or 0.0 for i in ids)
            nombre_em, q_em, sep = emisor_del_lateral(red, ids, propio)
            texto = texto_detalle(nombre_em, red.tramos[ids[0]].tuberia, q_em, sep, largo)
            for frac in (0.5, 0.4, 0.6, 0.3, 0.7):
                (px, py), ang = punto_a_lo_largo(pts, frac)
                ang_t = derecho(ang)
                nx, ny = _normal(ang_t)          # siempre a la izquierda del lateral
                lado = LADO_DETALLE * k
                r = Rotulo(px + nx * lado, py + ny * lado, texto, "detalle", ang_t, nombre)
                caja = caja_rotulo(r, k)
                costo = estorbos.costo(caja) + abs(meta - 0.3) * 20 + abs(frac - 0.5) * 10
                if anillo:
                    costo += 60.0 * _esquinas_fuera(caja, anillo)
                if mejor is None or costo < mejor[0]:
                    mejor = (costo, r, caja, (px, py), (nx, ny), ang_t, texto, pts)
        _c, r, caja, (px, py), (nx, ny), ang_t, texto, pts = mejor
        estorbos.poner(caja)
        res.rotulos.append(r)
        # la flecha va sobre el lateral señalado, paralela a él y del largo
        # del texto que tiene al lado, con la punta hacia el final del lateral
        rad = math.radians(ang_t)
        ux_, uy_ = math.cos(rad), math.sin(rad)
        media = 0.5 * _largo_texto(texto, TAMANOS["detalle"]) * k
        a_ = (px - ux_ * media, py - uy_ * media)
        b_ = (px + ux_ * media, py + uy_ * media)
        if math.hypot(b_[0] - pts[0][0], b_[1] - pts[0][1]) < \
                math.hypot(a_[0] - pts[0][0], a_[1] - pts[0][1]):
            a_, b_ = b_, a_
        res.guias.append(Guia([a_, b_], "flecha", nombre))
    return res


# ---------------------------------------------------------------------------
# Que no se monten
# ---------------------------------------------------------------------------

Caja = Tuple[float, float, float, float]


def _largo_texto(texto: str, tamano_mm: float) -> float:
    """Ancho aproximado del texto en el papel, mm (Arial: ~0.52 del alto por letra)."""
    return max((len(x) for x in str(texto).split("\n")), default=0) * 0.52 * tamano_mm


def caja_rotulo(r: Rotulo, k: float) -> Caja:
    """La caja que ocupa el rótulo en el terreno, con su marco y girada."""
    lineas = max(1, str(r.texto).count("\n") + 1)
    ancho = _largo_texto(r.texto, r.tamano)
    alto = lineas * r.tamano * 1.25
    if r.clase == "turno":
        ancho, alto = ancho + 2.8, alto + 2.0
    elif r.clase == "caudal":
        ancho = alto = max(ancho, alto) + 3.2
    elif r.clase == "presion":
        ancho, alto = 9.5, 9.5
    ancho, alto = ancho * k, alto * k
    a = math.radians(r.angulo)
    ca, sa = abs(math.cos(a)), abs(math.sin(a))
    w = ancho * ca + alto * sa
    h = ancho * sa + alto * ca
    cy = r.y - (1.1 * k if r.clase == "presion" else 0.0)
    return (r.x - w / 2, cy - h / 2, r.x + w / 2, cy + h / 2)


def _solape(a: Caja, b: Caja) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _segmento_en_caja(p: Punto, q: Punto, c: Caja) -> bool:
    """¿El segmento pq toca la caja? (Liang-Barsky)"""
    x0, y0 = p
    dx, dy = q[0] - x0, q[1] - y0
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, x0 - c[0]), (dx, c[2] - x0), (-dy, y0 - c[1]), (dy, c[3] - y0)):
        if pp == 0:
            if qq < 0:
                return False
            continue
        t = qq / pp
        if pp < 0:
            if t > t1:
                return False
            t0 = max(t0, t)
        else:
            if t < t0:
                return False
            t1 = min(t1, t)
    return t0 <= t1


class Estorbos:
    """Lo ya puesto en el plano (cajas de rótulos y tuberías rotuladas), en una
    rejilla para no comparar cada candidato con todo el plano."""

    def __init__(self, k: float):
        self.k = k
        self.celda = 25.0 * k
        self._cajas: Dict[Tuple[int, int], List[Caja]] = {}
        self._lineas: Dict[Tuple[int, int], List[Tuple[Punto, Punto]]] = {}

    def _celdas(self, x0, y0, x1, y1):
        c = self.celda
        for i in range(int(math.floor(x0 / c)), int(math.floor(x1 / c)) + 1):
            for j in range(int(math.floor(y0 / c)), int(math.floor(y1 / c)) + 1):
                yield i, j

    def poner(self, caja: Caja) -> None:
        for cel in self._celdas(*caja):
            self._cajas.setdefault(cel, []).append(caja)

    def linea(self, p: Punto, q: Punto) -> None:
        seg = (p, q)
        for cel in self._celdas(min(p[0], q[0]), min(p[1], q[1]),
                                max(p[0], q[0]), max(p[1], q[1])):
            self._lineas.setdefault(cel, []).append(seg)

    def costo(self, caja: Caja) -> float:
        """Área montada (en mm² de papel) más un castigo por cada tubería que cruza."""
        cajas, lineas = {}, {}
        for cel in self._celdas(*caja):
            for c in self._cajas.get(cel, ()):
                cajas[id(c)] = c
            for seg in self._lineas.get(cel, ()):
                lineas[id(seg)] = seg
        area = sum(_solape(caja, c) for c in cajas.values()) / (self.k * self.k)
        cruces = sum(1 for p, q in lineas.values() if _segmento_en_caja(p, q, caja))
        return area * 2.0 + cruces * 40.0


def _dentro(x: float, y: float, anillo: Sequence[Punto]) -> bool:
    dentro = False
    j = len(anillo) - 1
    for i in range(len(anillo)):
        xi, yi = anillo[i]
        xj, yj = anillo[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            dentro = not dentro
        j = i
    return dentro


def _esquinas_fuera(caja: Caja, anillo: Sequence[Punto]) -> int:
    return sum(1 for x, y in ((caja[0], caja[1]), (caja[2], caja[1]), (caja[2], caja[3]),
                              (caja[0], caja[3])) if not _dentro(x, y, anillo))


#: El triángulo de la presión, mm de papel: lado del triángulo, y cuánto se
#: aparta su centro del hidrante hacia dentro de la subunidad y a lo largo
#: del portalateral.
TRIANGULO = 9.5
DENTRO_TRIANGULO = 10.0
A_LO_LARGO_TRIANGULO = 6.0
#: Del centro del triángulo al centro del número de la válvula, que va encima.
ENCIMA_TRIANGULO = 5.6


def esquina_inferior_derecha(anillo: Sequence[Punto], k: float) -> Punto:
    """Dónde va el triángulo de la presión: en la esquina inferior derecha de
    la subunidad, igual en todas, venga el agua por donde venga.

    La esquina es el vértice más al sureste (el que más da x - y). Desde ahí,
    `A_LO_LARGO_TRIANGULO` mm a lo largo del lado de abajo, hacia la izquierda,
    y `DENTRO_TRIANGULO` mm hacia dentro: el triángulo queda dentro de la
    subunidad, sin pisar el lindero ni las tuberías que corren por él.
    """
    pts = list(anillo)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    i = max(range(len(pts)), key=lambda j: pts[j][0] - pts[j][1])
    x0, y0 = pts[i]
    vecinos = [pts[(i - 1) % len(pts)], pts[(i + 1) % len(pts)]]

    def tendido(q):                       # el lado de abajo es el más horizontal
        dx, dy = q[0] - x0, q[1] - y0
        return abs(dy) / (abs(dx) + 1e-9)

    q = min(vecinos, key=tendido)
    dx, dy = q[0] - x0, q[1] - y0
    d = math.hypot(dx, dy) or 1.0
    ux, uy = dx / d, dy / d               # a lo largo del lado de abajo
    vx, vy = -uy, ux                      # de costado...
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    if (cx - x0) * vx + (cy - y0) * vy < 0:
        vx, vy = -vx, -vy                 # ...hacia dentro
    return (x0 + ux * (A_LO_LARGO_TRIANGULO + TRIANGULO / 2) * k + vx * DENTRO_TRIANGULO * k,
            y0 + uy * (A_LO_LARGO_TRIANGULO + TRIANGULO / 2) * k + vy * DENTRO_TRIANGULO * k)


def posicion_valvula(red: Red, traza: Callable, hidrante: str, centro: Optional[Punto],
                     k: float, subunidad: str = "") -> Punto:
    """Dónde va el triángulo de la presión de una válvula: siempre igual respecto
    de su hidrante, para que todas las subunidades se lean del mismo modo.

    Desde el hidrante, `A_LO_LARGO_TRIANGULO` mm a lo largo del portalateral
    (que entra en la subunidad) y `DENTRO_TRIANGULO` mm hacia el interior de la
    subunidad, de costado al portalateral. Así el triángulo queda dentro,
    junto a la entrada de agua, sin tapar el portalateral ni sus rótulos.
    """
    n = red.nodos[hidrante]
    dp = _direccion_portalateral(red, traza, hidrante, subunidad)
    if dp is None:
        if centro is None:
            return n.x, n.y + DENTRO_TRIANGULO * k
        dx, dy = centro[0] - n.x, centro[1] - n.y
        d = math.hypot(dx, dy) or 1.0
        return n.x + dx / d * DENTRO_TRIANGULO * k, n.y + dy / d * DENTRO_TRIANGULO * k
    if centro is not None and (centro[0] - n.x) * dp[0] + (centro[1] - n.y) * dp[1] < 0:
        # del hidrante pueden salir dos portalaterales (o el tramo de otra
        # subunidad): «a lo largo» es siempre hacia la subunidad de la válvula
        dp = (-dp[0], -dp[1])
    qx, qy = -dp[1], dp[0]                 # de costado al portalateral
    if centro is not None and (centro[0] - n.x) * qx + (centro[1] - n.y) * qy < 0:
        qx, qy = -qx, -qy                  # hacia el centro de la subunidad
    x = n.x + dp[0] * A_LO_LARGO_TRIANGULO * k + qx * DENTRO_TRIANGULO * k
    y = n.y + dp[1] * A_LO_LARGO_TRIANGULO * k + qy * DENTRO_TRIANGULO * k
    return x, y


def _direccion_portalateral(red: Red, traza: Callable, nodo: str,
                            subunidad: str = "") -> Optional[Punto]:
    """Dirección unitaria del portalateral que sale de ese nudo, o None. Si salen
    varios, el de esa subunidad."""
    candidatos = [t for t in red.tramos.values()
                  if t.tipo == TipoTramo.PORTALATERAL and nodo in (t.nodo_ini, t.nodo_fin)]
    candidatos.sort(key=lambda t: 0 if subunidad and t.subunidad == subunidad else 1)
    for t in candidatos:
        pts = list(traza(t) or [])
        if len(pts) < 2:
            continue
        n = red.nodos[nodo]
        if math.hypot(pts[-1][0] - n.x, pts[-1][1] - n.y) < math.hypot(pts[0][0] - n.x, pts[0][1] - n.y):
            pts = pts[::-1]
        dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        d = math.hypot(dx, dy)
        if d > 0:
            return dx / d, dy / d
    return None


def laterales_de(red: Red, traza: Callable, subunidad: str):
    return [x for x in laterales(red, traza) if x[0] == subunidad]


def _clave_natural(texto: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", str(texto))]


def traza_recta(red: Red) -> Callable:
    """De nudo a nudo, para cuando no hay geometría."""
    def traza(t):
        a, b = red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)
        return [(a.x, a.y), (b.x, b.y)] if a is not None and b is not None else []
    return traza
