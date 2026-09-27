"""Metrado de materiales: lo que hay que comprar para construir la red dibujada.

Puro Python: no importa nada de QGIS.

Tres partes, que no tienen la misma certeza y se dicen por separado:

* **Tuberías**: metros por material, clase y diámetro, de la longitud real de
  cada tramo. Es exacto respecto del dibujo; se le puede sumar un porcentaje
  por empalmes, cortes y desperdicio.
* **Elementos**: emisores por modelo, válvulas por tipo y diámetro, bombas,
  hidrantes. Se cuentan, así que también son exactos.
* **Accesorios**: tees, cruces, reducciones, codos, conectores de lateral y
  finales de línea. Salen de la topología y de los ángulos del dibujo, así que
  son una **estimación** para el presupuesto: un codo que en campo se resuelve
  curvando la manguera, o una tee que el instalador cambia por una silleta, no
  se pueden adivinar desde el plano.

Todo se puede partir por sector (el campo `subunidad` de las capas).
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from .red import Red, TipoNodo, TipoTramo

SIN_SECTOR = "(sin sector)"

#: A partir de cuántos grados de quiebre entre dos tramos se cuenta un codo.
DESVIO_MIN_CODO = 22.5
#: Hasta cuántos grados el codo es de 45; por encima, de 90.
DESVIO_MAX_CODO_45 = 67.5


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
        """Las partidas sumadas para toda la red, sin partir por sector."""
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
            cab.insert(0, "Sector")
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


_ORDEN_CATEGORIAS = ["Tubería", "Emisor", "Válvula", "Bomba", "Hidrante", "Accesorio"]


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
) -> Metrado:
    """Metrado de la red. `sector_*` asignan cada elemento a su sector."""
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
            _acumular(partidas, ("Emisor", desc, sec),
                      Partida("Emisor", desc, "und", 1, n.emisor.costo, sec))
        elif n.tipo == TipoNodo.HIDRANTE:
            desc = "Hidrante / toma de sector"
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

    # --- accesorios, por topología -----------------------------------------
    if accesorios:
        for clave, p in _accesorios(red, sector_nodo).items():
            _acumular(partidas, clave, p)
        m.notas.append(
            "Los accesorios salen de la topología y de los ángulos del dibujo: son "
            "una estimación para el presupuesto, revísela con el plano de detalle."
        )

    m.partidas = sorted(partidas.values(), key=lambda p: (p.sector, _orden(p)))
    return m


def _accesorios(red: Red, sector_nodo) -> Dict[Tuple, Partida]:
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
        pieza = "Tee" if grado == 3 else ("Cruz" if grado == 4 else f"Derivación de {grado}")
        poner(f"{pieza} {mayor.tuberia.material} {_nominal(mayor)}", sec)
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
    """Libro con una hoja de totales y otra partida por sector."""
    from .xlsx import escribir

    hojas = [("Metrado", m.filas(por_sector=False))]
    if len(m.sectores()) > 1 or (m.sectores() and m.sectores() != [SIN_SECTOR]):
        hojas.append(("Por sector", m.filas(por_sector=True)))
    if m.notas:
        hojas.append(("Notas", [["Nota"]] + [[n] for n in m.notas]))
    escribir(ruta, hojas)


def sectores_desde_atributos(pares: Iterable[Tuple[str, object]]) -> Dict[str, str]:
    """{id: sector} a partir de pares (id, subunidad) leídos de una capa."""
    salida: Dict[str, str] = {}
    for ident, sub in pares:
        if ident in (None, ""):
            continue
        if sub in (None, "") or str(sub).upper() == "NULL":
            continue
        salida[str(ident)] = str(sub)
    return salida
