"""Metrado de materiales: lo que hay que comprar para construir la red dibujada.

Puro Python: no importa nada de QGIS.

Tres partes, que no tienen la misma certeza y se dicen por separado:

* **Tuberías**: metros por material, clase y diámetro, de la longitud real de
  cada tramo. Es exacto respecto del dibujo; se le puede sumar un porcentaje
  por empalmes, cortes y desperdicio.
* **Elementos**: emisores por modelo, válvulas por tipo y diámetro, bombas,
  hidrantes. Se cuentan, así que también son exactos.
* **Accesorios**: tees (reductoras si la derivación es menor), cruces,
  reducciones, codos (también en los quiebres dentro de un tramo, si se da su
  geometría), conectores de lateral, finales de línea, tapones y las uniones
  de las tuberías que vienen en rollo. Salen de la topología y de los ángulos del dibujo, así que
  son una **estimación** para el presupuesto: un codo que en campo se resuelve
  curvando la manguera, o una tee que el instalador cambia por una silleta, no
  se pueden adivinar desde el plano.

Todo se puede partir por subunidad (el campo `subunidad` de las capas).
"""

from __future__ import annotations

from .registro import silenciado

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from .red import Red, TipoNodo, TipoTramo

SIN_SECTOR = "(sin subunidad)"

#: A partir de cuántos grados de quiebre entre dos tramos se cuenta un codo.
DESVIO_MIN_CODO = 22.5
#: Hasta cuántos grados el codo es de 45; por encima, de 90.
DESVIO_MAX_CODO_45 = 67.5

#: Cómo se venden: (pieza, metros). El PVC en tubos de 6 m que empalman por
#: campana (sin pieza aparte); el polietileno en rollos que se unen con una
#: unión, salvo los diámetros grandes, que vienen en tiras de 12 m.
LARGO_COMERCIAL = {
    "PVC": ("tubo", 6.0),
    "PE riego": ("rollo", 400.0),
}
#: Rollos de la línea de goteo Rivulis Hydro PC, de su ficha.
ROLLOS_HYDRO_PC = {"12 mm": 600.0, "16 mm": 400.0, "17 mm": 350.0, "20 mm": 300.0}


def pieza_comercial(tuberia) -> Optional[Tuple[str, float]]:
    """(pieza, metros) en que se compra esa tubería, o None si no se sabe."""
    material = (tuberia.material or "").strip()
    if material in LARGO_COMERCIAL:
        return LARGO_COMERCIAL[material]
    if material.startswith("Rivulis"):
        from . import cintas_rivulis

        rollo = cintas_rivulis.rollos().get((material, tuberia.nominal, tuberia.clase))
        if rollo:
            return ("rollo", rollo)
        return ("rollo", ROLLOS_HYDRO_PC.get(tuberia.nominal, 400.0))
    if material.startswith("PE"):
        try:
            dn = float(str(tuberia.nominal).lower().replace("mm", "").strip())
        except ValueError:
            return None
        if dn <= 63:
            return ("rollo", 100.0)
        if dn <= 110:
            return ("rollo", 50.0)
        return ("tira", 12.0)
    return None


def _empalma_con_union(pieza: str) -> bool:
    """El PVC empalma por campana; el polietileno necesita una unión."""
    return pieza in ("rollo", "tira")


@dataclass
class Partida:
    """Una línea del metrado."""

    categoria: str          # «Tubería», «Emisor», «Accesorio», «Válvula»...
    descripcion: str
    unidad: str             # «m», «und»
    cantidad: float
    precio: float = 0.0     # por unidad, en la moneda del proyecto
    sector: str = ""
    estimado: bool = False  # True para lo que sale de la topología

    @property
    def subtotal(self) -> float:
        return self.cantidad * self.precio


@dataclass
class Metrado:
    partidas: List[Partida] = field(default_factory=list)
    desperdicio_pct: float = 0.0
    notas: List[str] = field(default_factory=list)

    def por_categoria(self, categoria: str) -> List[Partida]:
        return [p for p in self.partidas if p.categoria == categoria]

    @property
    def total(self) -> float:
        return sum(p.subtotal for p in self.partidas)

    def sectores(self) -> List[str]:
        return sorted({p.sector for p in self.partidas if p.sector})

    def totales(self) -> List[Partida]:
        """Las partidas sumadas para toda la red, sin partir por subunidad."""
        suma: Dict[Tuple, Partida] = {}
        for p in self.partidas:
            clave = (p.categoria, p.descripcion, p.unidad, p.precio, p.estimado)
            if clave in suma:
                suma[clave].cantidad += p.cantidad
            else:
                suma[clave] = Partida(p.categoria, p.descripcion, p.unidad, p.cantidad,
                                      p.precio, "", p.estimado)
        return sorted(suma.values(), key=_orden)

    def filas(self, por_sector: bool = False) -> List[List]:
        """Tabla plana para exportar. La primera fila son los encabezados."""
        cab = ["Categoría", "Descripción", "Unidad", "Cantidad", "Precio unitario",
               "Subtotal", "Estimado"]
        if por_sector:
            cab.insert(0, "Subunidad")
        salida: List[List] = [cab]
        fuente = sorted(self.partidas, key=lambda p: (p.sector, _orden(p))) \
            if por_sector else self.totales()
        for p in fuente:
            fila = [p.categoria, p.descripcion, p.unidad, round(p.cantidad, 2),
                    round(p.precio, 2), round(p.subtotal, 2), "sí" if p.estimado else ""]
            if por_sector:
                fila.insert(0, p.sector)
            salida.append(fila)
        return salida


_ORDEN_CATEGORIAS = ["Tubería", "Pieza", "Emisor", "Válvula", "Bomba", "Hidrante",
                     "Accesorio"]


def _orden(p: Partida):
    try:
        i = _ORDEN_CATEGORIAS.index(p.categoria)
    except ValueError:
        i = len(_ORDEN_CATEGORIAS)
    return (i, p.descripcion)


# ---------------------------------------------------------------------------


def _sector(mapa: Optional[Dict[str, str]], clave: str) -> str:
    if not mapa:
        return SIN_SECTOR
    valor = mapa.get(clave)
    return str(valor).strip() if valor not in (None, "") else SIN_SECTOR


def _acumular(destino: Dict[Tuple, Partida], clave: Tuple, partida: Partida) -> None:
    if clave in destino:
        destino[clave].cantidad += partida.cantidad
    else:
        destino[clave] = partida


def _desvio(red: Red, nodo: str, a: str, b: str) -> Optional[float]:
    """Ángulo de quiebre, en grados, entre los tramos a y b que llegan a `nodo`.

    0° es seguir recto; 90°, doblar en escuadra.
    """
    n = red.nodos[nodo]
    vectores = []
    for tid in (a, b):
        t = red.tramos[tid]
        otro = red.nodos.get(t.nodo_fin if t.nodo_ini == nodo else t.nodo_ini)
        if otro is None:
            return None
        dx, dy = otro.x - n.x, otro.y - n.y
        largo = math.hypot(dx, dy)
        if largo < 1e-9:
            return None
        vectores.append((dx / largo, dy / largo))
    (x1, y1), (x2, y2) = vectores
    coseno = max(-1.0, min(1.0, x1 * x2 + y1 * y2))
    # los dos vectores salen del nodo: seguir recto es 180° entre ellos
    return 180.0 - math.degrees(math.acos(coseno))


def _nominal(t) -> str:
    return t.tuberia.nominal if t.tuberia is not None else "?"


def _di(t) -> float:
    return t.tuberia.di_mm if t.tuberia is not None else 0.0


def calcular(
    red: Red,
    sector_tramo: Optional[Dict[str, str]] = None,
    sector_nodo: Optional[Dict[str, str]] = None,
    desperdicio_pct: float = 0.0,
    accesorios: bool = True,
    ventosas=None,
    vertices: Optional[Dict[str, List[Tuple[float, float]]]] = None,
    valvula_subunidad: str = "hidráulica",
) -> Metrado:
    """Metrado de la red. `sector_*` asignan cada elemento a su subunidad.

    `valvula_subunidad`: «hidráulica», «manual» o «» (no contarlas). Un turno
    abre y cierra subunidades, así que cada una necesita su válvula a la
    entrada, del diámetro de su portalateral; donde ya hay una dibujada no se
    cuenta otra.

    `vertices`: {tramo: puntos de su trazo}, para contar los codos de los
    quiebres que hay dentro de un tramo y no solo en sus nodos.
    """
    m = Metrado(desperdicio_pct=desperdicio_pct)
    factor = 1.0 + max(0.0, desperdicio_pct) / 100.0
    partidas: Dict[Tuple, Partida] = {}

    # --- tuberías ----------------------------------------------------------
    sin_tubo = []
    for t in red.tuberias():
        if t.tuberia is None:
            sin_tubo.append(t.id)
            continue
        sec = _sector(sector_tramo, t.id)
        desc = t.tuberia.etiqueta()
        clave = ("Tubería", desc, sec)
        _acumular(partidas, clave, Partida("Tubería", desc, "m", t.longitud * factor,
                                           t.tuberia.costo, sec))
    if sin_tubo:
        m.notas.append(
            f"{len(sin_tubo)} tramo(s) sin tubería asignada no entran en el metrado: "
            + ", ".join(sin_tubo[:6]) + ("…" if len(sin_tubo) > 6 else "")
        )
    if desperdicio_pct > 0:
        m.notas.append(
            f"Las tuberías llevan un {desperdicio_pct:g} % más por empalmes, cortes "
            "y desperdicio."
        )

    # --- elementos que se cuentan -----------------------------------------
    for n in red.nodos.values():
        sec = _sector(sector_nodo, n.id)
        if n.tipo == TipoNodo.EMISOR and n.emisor is not None:
            nombre, tipo = n.emisor.nombre.strip(), (n.emisor.tipo or "").strip()
            desc = nombre if nombre.lower().startswith(tipo.lower()) \
                else f"{tipo.capitalize()} {nombre}".strip()
            # un nodo agrupado o de lateral equivalente son varios emisores
            cuantos = max(1, int(getattr(n, "n_emisores", 1) or 1))
            if cuantos > 1:
                base = n.emisor.q_nom_lh / cuantos
                if f"{base:g}" not in desc:
                    desc = f"{desc} ({base:g} L/h)"
            _acumular(partidas, ("Emisor", desc, sec),
                      Partida("Emisor", desc, "und", cuantos, n.emisor.costo, sec))
        elif n.tipo == TipoNodo.HIDRANTE:
            desc = "Hidrante / toma de subunidad"
            if n.presion_requerida:
                desc += f" con regulador a {n.presion_requerida:g} m"
            _acumular(partidas, ("Hidrante", desc, sec),
                      Partida("Hidrante", desc, "und", 1, 0.0, sec))
        elif n.tipo == TipoNodo.TANQUE and n.tanque is not None:
            desc = (f"Tanque Ø {n.tanque.diametro:g} m, "
                    f"{n.tanque.volumen_util_m3:.0f} m³ útiles")
            _acumular(partidas, ("Tanque", desc, sec),
                      Partida("Tanque", desc, "und", 1, 0.0, sec))

    for t in red.tramos.values():
        sec = _sector(sector_tramo, t.id)
        if t.es_valvula:
            tipo = t.valvula.etiqueta if t.valvula is not None else "Válvula"
            desc = f"{tipo} Ø {t.diametro_valvula:g} mm" if t.diametro_valvula else tipo
            _acumular(partidas, ("Válvula", desc, sec),
                      Partida("Válvula", desc, "und", 1, 0.0, sec))
        elif t.es_bomba:
            nombre = getattr(t.bomba, "nombre", "") if t.bomba is not None else ""
            desc = f"Bomba {nombre}".strip() if nombre else "Bomba"
            _acumular(partidas, ("Bomba", desc, sec),
                      Partida("Bomba", desc, "und", 1, 0.0, sec))

    # --- la válvula de cada subunidad ------------------------------------------
    if valvula_subunidad:
        cuantas = _valvulas_de_subunidad(red, sector_nodo, valvula_subunidad, partidas)
        if cuantas:
            m.notas.append(
                f"Una válvula {valvula_subunidad} a la entrada de cada subunidad ({cuantas}), "
                "del diámetro de su portalateral: es la que abre y cierra cada turno. Donde "
                "ya hay una válvula dibujada a la entrada no se cuenta otra."
            )

    # --- ventosas y purgas, si se ubicaron ------------------------------------
    if ventosas is not None and getattr(ventosas, "accesorios", None):
        for a in ventosas.accesorios:
            sec = _sector(sector_tramo, a.tramo)
            nombre = f"{a.descripcion} {getattr(a, 'dn', '') or ''}".strip()
            _acumular(partidas, ("Válvula", nombre, sec),
                      Partida("Válvula", nombre, "und", 1, 0.0, sec, estimado=True))
        m.notas.append(
            "Las ventosas y purgas salen del perfil de la conducción (puntos altos y "
            "bajos, cambios de pendiente y tramos largos): ubíquelas en obra con el "
            "replanteo."
        )

    # --- piezas comerciales y sus uniones --------------------------------
    if accesorios:
        piezas = _piezas(red, sector_tramo, factor)
        for clave, p in piezas.items():
            _acumular(partidas, clave, p)
        if piezas:
            m.notas.append(
                "Tubos y rollos por su largo comercial (PVC en tubos de 6 m que empalman "
                "por campana; polietileno en rollos o tiras, unidos con una unión; la "
                "línea de goteo en sus rollos de fábrica). Se cuentan por subunidad, así que "
                "el total redondea hacia arriba en cada una."
            )

    # --- accesorios, por topología -----------------------------------------
    if accesorios:
        for clave, p in _accesorios(red, sector_nodo, vertices, sector_tramo).items():
            _acumular(partidas, clave, p)
        m.notas.append(
            "Los accesorios salen de la topología y de los ángulos del dibujo: son "
            "una estimación para el presupuesto, revísela con el plano de detalle."
        )

    m.partidas = sorted(partidas.values(), key=lambda p: (p.sector, _orden(p)))
    return m


def _valvulas_de_subunidad(red: Red, sector_nodo, tipo: str,
                           partidas: Dict[Tuple, Partida]) -> int:
    from .subunidades import identificar

    try:
        padre = red.arbol()
        subunidades = identificar(red, padre)
    except Exception:  # noqa: BLE001 - sin árbol (sin fuente) no hay subunidades
        silenciado()
        return 0
    cuantas = 0
    for su in subunidades:
        enlace = padre.get(su.cabecera)
        if enlace is not None:
            llega = red.tramos.get(enlace[1])
            if llega is not None and llega.es_valvula:
                continue
        salen = [red.tramos[t] for t in su.tramos
                 if t in red.tramos and su.cabecera in (red.tramos[t].nodo_ini,
                                                        red.tramos[t].nodo_fin)
                 and red.tramos[t].tuberia is not None]
        nominal = _nominal(max(salen, key=_di)) if salen else "?"
        desc = f"Válvula {tipo} de subunidad {nominal}"
        # con el hidrante compartido, cada válvula es de su subunidad
        sec = su.sector or _sector(sector_nodo, su.cabecera)
        _acumular(partidas, ("Válvula", desc, sec),
                  Partida("Válvula", desc, "und", 1, 0.0, sec, estimado=True))
        cuantas += 1
    return cuantas


def _piezas(red: Red, sector_tramo, factor: float) -> Dict[Tuple, Partida]:
    """Tubos o rollos por tubería, y las uniones entre rollos.

    Los rollos se cuentan sobre el total de metros de cada tubería en la
    subunidad (con el desperdicio); las uniones, por tramo continuo: un lateral
    de 450 m con rollos de 400 lleva una, y cien laterales de 100 m, ninguna.
    """
    from . import subunidades as su_mod

    salida: Dict[Tuple, Partida] = {}
    metros: Dict[Tuple, float] = defaultdict(float)
    tuberias = {}
    for t in red.tuberias():
        if t.tuberia is None or t.longitud <= 0:
            continue
        clave = (t.tuberia.etiqueta(), _sector(sector_tramo, t.id))
        metros[clave] += t.longitud * factor
        tuberias[clave[0]] = t.tuberia
    for (desc, sec), largo in metros.items():
        pieza = pieza_comercial(tuberias[desc])
        if pieza is None:
            continue
        nombre, m = pieza
        cuantas = math.ceil(largo / m - 1e-9)
        texto = f"{nombre.capitalize()}s de {m:g} m de {desc}"
        _acumular(salida, ("Pieza", texto, sec),
                  Partida("Pieza", texto, nombre, cuantas, 0.0, sec, estimado=True))

    def union(tub, largo, sec):
        pieza = pieza_comercial(tub)
        if pieza is None or not _empalma_con_union(pieza[0]):
            return
        n = max(0, math.ceil(largo / pieza[1] - 1e-9) - 1)
        if n:
            texto = f"Unión {tub.material} {tub.nominal}"
            _acumular(salida, ("Accesorio", texto, sec),
                      Partida("Accesorio", texto, "und", n, 0.0, sec, estimado=True))

    en_lateral = set()
    try:
        for su in su_mod.identificar(red):
            for lat in su.laterales:
                tub = next((red.tramos[t].tuberia for t in lat.tramos
                            if red.tramos[t].tuberia is not None), None)
                en_lateral.update(lat.tramos)
                if tub is not None and lat.tramos:
                    union(tub, lat.longitud, _sector(sector_tramo, lat.tramos[0]))
    except Exception:  # noqa: BLE001 - sin fuente no hay laterales que recorrer
        silenciado()
        pass
    for t in red.tuberias():
        if t.tuberia is not None and t.id not in en_lateral:
            union(t.tuberia, t.longitud, _sector(sector_tramo, t.id))
    return salida


def _quiebres(puntos: List[Tuple[float, float]]) -> List[float]:
    """Ángulo de quiebre en cada vértice interior de un trazo."""
    salida = []
    for a, b, c in zip(puntos, puntos[1:], puntos[2:]):
        u = (b[0] - a[0], b[1] - a[1])
        w = (c[0] - b[0], c[1] - b[1])
        nu, nw = math.hypot(*u), math.hypot(*w)
        if nu < 1e-9 or nw < 1e-9:
            continue
        coseno = max(-1.0, min(1.0, (u[0] * w[0] + u[1] * w[1]) / (nu * nw)))
        salida.append(math.degrees(math.acos(coseno)))
    return salida


def _accesorios(red: Red, sector_nodo, vertices=None, sector_tramo=None) -> Dict[Tuple, Partida]:
    salida: Dict[Tuple, Partida] = {}
    incidentes: Dict[str, List[str]] = defaultdict(list)
    for t in red.tuberias():
        if t.tuberia is None:
            continue
        incidentes[t.nodo_ini].append(t.id)
        incidentes[t.nodo_fin].append(t.id)
    especiales = {t.nodo_ini for t in red.tramos.values() if not t.es_tuberia} | {
        t.nodo_fin for t in red.tramos.values() if not t.es_tuberia
    }
    fuentes = {f.id for f in red.fuentes()}

    def poner(desc: str, sec: str):
        _acumular(salida, ("Accesorio", desc, sec),
                  Partida("Accesorio", desc, "und", 1, 0.0, sec, estimado=True))

    for nid, tramos in incidentes.items():
        nodo = red.nodos.get(nid)
        if nodo is None:
            continue
        sec = _sector(sector_nodo, nid)
        grado = len(tramos)
        tipos = [red.tramos[tid].tipo for tid in tramos]

        if grado == 1:
            t = red.tramos[tramos[0]]
            if nid in fuentes or nid in especiales or nodo.tipo == TipoNodo.HIDRANTE:
                continue
            if t.tipo == TipoTramo.LATERAL:
                poner(f"Final de línea {_nominal(t)}", sec)
            else:
                poner(f"Tapón {t.tuberia.material} {_nominal(t)}", sec)
            continue

        # el arranque de un lateral desde su portalateral: conector, no tee
        laterales = [tid for tid in tramos if red.tramos[tid].tipo == TipoTramo.LATERAL]
        otros = [tid for tid in tramos if red.tramos[tid].tipo != TipoTramo.LATERAL]
        if laterales and otros and any(
            red.tramos[o].tipo == TipoTramo.PORTALATERAL for o in otros
        ):
            for tid in laterales:
                poner(f"Conector inicial de lateral {_nominal(red.tramos[tid])}", sec)
            tramos = otros
            grado = len(tramos)
            if grado < 2:
                continue

        if grado == 2:
            a, b = (red.tramos[x] for x in tramos)
            if nodo.tipo == TipoNodo.EMISOR and TipoTramo.LATERAL in tipos:
                continue                    # el emisor va en línea: no lleva pieza
            if abs(_di(a) - _di(b)) > 0.05:
                mayor, menor = (a, b) if _di(a) > _di(b) else (b, a)
                poner(f"Reducción {mayor.tuberia.material} {_nominal(mayor)} × "
                      f"{_nominal(menor)}", sec)
            if a.tipo == TipoTramo.LATERAL and b.tipo == TipoTramo.LATERAL:
                continue                    # la manguera se curva sin codo
            ang = _desvio(red, nid, a.id, b.id)
            if ang is not None and ang >= DESVIO_MIN_CODO:
                grados = 45 if ang <= DESVIO_MAX_CODO_45 else 90
                mayor = a if _di(a) >= _di(b) else b
                poner(f"Codo {grados}° {mayor.tuberia.material} {_nominal(mayor)}", sec)
            continue

        mayor = max((red.tramos[x] for x in tramos), key=_di)
        menor = min((red.tramos[x] for x in tramos), key=_di)
        pieza = "Tee" if grado == 3 else ("Cruz" if grado == 4 else f"Derivación de {grado}")
        if _di(mayor) - _di(menor) > 0.05:
            poner(f"{pieza} reductora {mayor.tuberia.material} {_nominal(mayor)} × "
                  f"{_nominal(menor)}", sec)
        else:
            poner(f"{pieza} {mayor.tuberia.material} {_nominal(mayor)}", sec)

    # --- quiebres dentro de un tramo ------------------------------------
    for tid, puntos in (vertices or {}).items():
        t = red.tramos.get(tid)
        if t is None or t.tuberia is None or t.tipo == TipoTramo.LATERAL or len(puntos) < 3:
            continue
        sec = _sector(sector_tramo, tid)
        for ang in _quiebres(puntos):
            if ang >= DESVIO_MIN_CODO:
                grados = 45 if ang <= DESVIO_MAX_CODO_45 else 90
                poner(f"Codo {grados}° {t.tuberia.material} {_nominal(t)}", sec)
    return salida


# ---------------------------------------------------------------------------
# Salidas
# ---------------------------------------------------------------------------


def tabla_html(m: Metrado, moneda: str = "") -> str:
    """Resumen para el panel y la memoria de cálculo."""
    filas = m.totales()
    if not filas:
        return "<p>No hay nada que metrar: la red no tiene tuberías ni elementos.</p>"
    hay_precio = any(p.precio for p in filas)
    cab = "<tr><th align='left'>Partida</th><th align='left'>Descripción</th>" \
          "<th>Und</th><th>Cantidad</th>"
    if hay_precio:
        cab += f"<th>P. unit. {moneda}</th><th>Subtotal {moneda}</th>"
    cab += "</tr>"
    html = ["<table cellspacing='0' cellpadding='3'>", cab]
    for p in filas:
        marca = " *" if p.estimado else ""
        cant = f"{p.cantidad:,.1f}" if p.unidad == "m" else f"{p.cantidad:,.0f}"
        fila = (f"<tr><td>{p.categoria}</td><td>{p.descripcion}{marca}</td>"
                f"<td align='center'>{p.unidad}</td><td align='right'>{cant}</td>")
        if hay_precio:
            pu = f"{p.precio:,.2f}" if p.precio else "·"
            st = f"{p.subtotal:,.2f}" if p.precio else "·"
            fila += f"<td align='right'>{pu}</td><td align='right'>{st}</td>"
        html.append(fila + "</tr>")
    html.append("</table>")
    if hay_precio:
        html.append(f"<p>Total con precio conocido: <b>{m.total:,.2f} {moneda}</b></p>")
    if any(p.estimado for p in filas):
        html.append("<p><small>* estimado a partir de la topología del dibujo.</small></p>")
    for nota in m.notas:
        html.append(f"<p><small>{nota}</small></p>")
    return "".join(html)


def escribir_csv(m: Metrado, ruta: str, por_sector: bool = True) -> None:
    """CSV con punto y coma y coma decimal: lo que abre bien Excel en español."""
    import csv

    with open(ruta, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        for fila in m.filas(por_sector):
            w.writerow([_a_texto_es(v) for v in fila])


def _a_texto_es(v) -> str:
    if isinstance(v, float):
        return f"{v:.2f}".replace(".", ",")
    return str(v)


def escribir_xlsx(m: Metrado, ruta: str) -> None:
    """Libro con una hoja de totales y otra partida por subunidad."""
    from .xlsx import escribir

    hojas = [("Metrado", m.filas(por_sector=False))]
    if len(m.sectores()) > 1 or (m.sectores() and m.sectores() != [SIN_SECTOR]):
        hojas.append(("Por subunidad", m.filas(por_sector=True)))
    if m.notas:
        hojas.append(("Notas", [["Nota"]] + [[n] for n in m.notas]))
    escribir(ruta, hojas)


def sectores_desde_atributos(pares: Iterable[Tuple[str, object]]) -> Dict[str, str]:
    """{id: subunidad} a partir de pares (id, subunidad) leídos de una capa."""
    salida: Dict[str, str] = {}
    for ident, sub in pares:
        if ident in (None, ""):
            continue
        if sub in (None, "") or str(sub).upper() == "NULL":
            continue
        salida[str(ident)] = str(sub)
    return salida
