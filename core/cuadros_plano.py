"""Los cuadros de «Programación de riego» y «Diseño hidráulico» del plano.

Puro Python. Son los dos cuadros que lleva una lámina de proyecto de riego
junto a la planta:

* **Programación de riego**: por turno, las subunidades que riegan juntas con
  su área y su caudal, el área y el caudal del turno, la velocidad de
  aplicación (m³/h·ha), el cultivo, el emisor, el volumen aplicado y el
  tiempo de riego; con una fila de total del proyecto. Sale del reparto de
  turnos (`core.turnos.Plan`).
* **Diseño hidráulico**: por subunidad, el lateral más largo y el
  portalateral con su factor F de Christiansen, su caudal y su pérdida de
  carga, el caudal medio del emisor, la presión mínima, la variación de
  presión admisible, la presión a la entrada del lateral más desfavorable y
  la de la válvula. Sale de la revisión de subunidades de la red calculada
  (`core.subunidades.evaluar`).

`gis.plano` los pone en la lámina: en una franja bajo el mapa si caben con
letra legible, o en una hoja más de la misma composición si no.
"""

from __future__ import annotations

import html
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import hidraulica as hyd

# ---------------------------------------------------------------------------
# Programación de riego
# ---------------------------------------------------------------------------


@dataclass
class UnidadProgramada:
    nombre: str
    area_ha: float
    caudal_ls: float


@dataclass
class TurnoProgramado:
    numero: int
    unidades: List[UnidadProgramada] = field(default_factory=list)
    area_ha: float = 0.0
    caudal_ls: float = 0.0
    horas: float = 0.0

    @property
    def caudal_m3h(self) -> float:
        return self.caudal_ls * 3.6

    @property
    def velocidad(self) -> float:
        """Velocidad de aplicación del turno, m³/h·ha."""
        return self.caudal_m3h / self.area_ha if self.area_ha > 0 else 0.0

    @property
    def volumen_m3(self) -> float:
        return self.caudal_m3h * self.horas

    @property
    def volumen_ha(self) -> float:
        return self.volumen_m3 / self.area_ha if self.area_ha > 0 else 0.0


@dataclass
class Programacion:
    turnos: List[TurnoProgramado] = field(default_factory=list)
    cultivo: str = ""
    emisor: str = ""
    #: días del ciclo: con más de uno el volumen es «por riego», no «por día»
    dias: int = 1
    #: «T1 54.7 Hz, 1614 rpm; T2 …» si el cálculo es con variador (0.122.0)
    variador: str = ""

    @property
    def area_ha(self) -> float:
        return sum(t.area_ha for t in self.turnos)

    @property
    def volumen_m3(self) -> float:
        return sum(t.volumen_m3 for t in self.turnos)

    @property
    def horas(self) -> float:
        return sum(t.horas for t in self.turnos)

    @property
    def filas(self) -> int:
        return sum(max(1, len(t.unidades)) for t in self.turnos)


def programacion(plan, cultivo: str = "", emisor: str = "") -> Optional[Programacion]:
    """El cuadro a partir del reparto de turnos; None si no hay turnos."""
    if plan is None or not getattr(plan, "turnos", None):
        return None
    por_id = {s.id: s for s in plan.sectores}
    salida = Programacion(cultivo=cultivo or "", emisor=emisor or "",
                          dias=max(1, int(getattr(plan, "dias", 1) or 1)))
    for t in sorted(plan.turnos, key=lambda x: x.numero):
        tp = TurnoProgramado(t.numero, area_ha=t.area_ha, caudal_ls=t.caudal_ls,
                             horas=t.duracion_h)
        for uid in t.sectores:
            s = por_id.get(uid)
            if s is None:
                continue
            tp.unidades.append(UnidadProgramada(s.etiqueta, s.area_ha, s.caudal_ls))
        salida.turnos.append(tp)
    return salida


def texto_emisor(emisor, nombre: str = "") -> str:
    """«Netafim Supernet LR (autocompensado), q = 20 L/h, P = 17 m» del catálogo."""
    if emisor is None:
        return nombre or ""
    partes = [emisor.nombre]
    if getattr(emisor, "autocompensante", False):
        partes[0] += " (autocompensado)"
    if getattr(emisor, "q_nom_lh", 0):
        partes.append(f"q = {emisor.q_nom_lh:g} L/h")
    if getattr(emisor, "p_nom_mca", 0):
        partes.append(f"P = {emisor.p_nom_mca:g} m ({emisor.p_nom_mca / 10.197:.2f} bar)")
    return ", ".join(partes)


# ---------------------------------------------------------------------------
# Diseño hidráulico
# ---------------------------------------------------------------------------


@dataclass
class FilaDiseno:
    turno: str
    subunidad: str
    area_ha: Optional[float]
    largo_lateral: Optional[float]
    largo_portalateral: Optional[float]
    f_lateral: Optional[float]
    f_portalateral: Optional[float]
    q_lateral_ls: Optional[float]
    hf_lateral: Optional[float]
    q_portalateral_ls: Optional[float]
    hf_portalateral: Optional[float]
    q_prom_lh: Optional[float]
    h_min: Optional[float]
    dh_admisible: Optional[float]
    p_lateral: Optional[float]
    p_valvula: Optional[float]


def _turno_y_area(su, plan) -> Tuple[str, Optional[float], str]:
    """(turno, área, unidad del plan) de la subunidad, si el plan la nombra."""
    if plan is None:
        return "", None, ""
    claves = [c for c in (su.id, getattr(su, "sector", ""), su.nombre, su.valvula,
                          su.cabecera) if c]
    unidades = {}
    for s in plan.sectores:
        for c in (s.id, s.nombre):
            if c:
                unidades.setdefault(c, s)
    turno_de = {u: t.numero for t in plan.turnos for u in t.sectores}
    for c in claves:
        s = unidades.get(c) or unidades.get(f"SU-{c}")
        if s is not None:
            n = turno_de.get(s.id)
            return (_romano(n) if n else ""), s.area_ha, s.id
    return "", None, ""


def _romano(n: int) -> str:
    valores = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
               (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))
    if n <= 0:
        return str(n)
    salida = ""
    for v, s in valores:
        while n >= v:
            salida += s
            n -= v
    return salida


def diseno_hidraulico(red, subunidades, plan=None) -> List[FilaDiseno]:
    """Una fila por subunidad evaluada, en el orden de los turnos."""
    if not subunidades:
        return []
    metodo = getattr(getattr(red, "parametros", None), "metodo_perdida", "HW") or "HW"
    m = hyd.exponente_caudal(metodo)
    filas = []
    # el área de una unidad del plan que tiene varias subunidades se reparte por emisores
    por_unidad: Dict[str, List] = {}
    datos = []
    for su in subunidades:
        if not getattr(su, "n_emisores", 0):
            continue
        turno, area, uid = _turno_y_area(su, plan)
        datos.append((su, turno, area, uid))
        if uid:
            por_unidad.setdefault(uid, []).append(su)
    for su, turno, area, uid in datos:
        if area is not None and uid and len(por_unidad.get(uid, [])) > 1:
            total = sum(s.n_emisores for s in por_unidad[uid]) or 1
            area = area * su.n_emisores / total
        q_med = su.q_med_lh or su.q_nom_lh or 0.0
        validos = [lat for lat in su.laterales if lat.n_emisores > 0 and lat.longitud > 0]
        largo = max(validos, key=lambda lin: lin.longitud) if validos else None
        tramos_lat = {t for lat in su.laterales for t in lat.tramos}
        portal = 0.0
        for tid in su.tramos:
            t = red.tramos.get(tid) if red is not None else None
            if t is None or tid in tramos_lat or t.tuberia is None:
                continue
            if not getattr(t, "es_tuberia", True):
                continue
            portal += t.longitud or 0.0
        n_lat = len(su.laterales)
        p_lat = None
        if su.lateral_critico and red is not None and su.lateral_critico in red.nodos:
            p_lat = red.nodos[su.lateral_critico].presion
        filas.append(FilaDiseno(
            turno=turno,
            subunidad=su.nombre,
            area_ha=area,
            largo_lateral=largo.longitud if largo else None,
            largo_portalateral=portal if portal > 0 else None,
            f_lateral=hyd.factor_christiansen(largo.n_emisores, m) if largo else None,
            f_portalateral=hyd.factor_christiansen(n_lat, m) if n_lat > 1 else None,
            q_lateral_ls=largo.n_emisores * q_med / 3600.0 if largo else None,
            hf_lateral=su.hf_lateral,
            q_portalateral_ls=su.n_emisores * q_med / 3600.0 if q_med else None,
            hf_portalateral=su.hf_portalateral,
            q_prom_lh=q_med or None,
            h_min=su.p_min,
            dh_admisible=su.dh_admisible or None,
            p_lateral=p_lat,
            p_valvula=su.p_entrada,
        ))
    orden_romano = {_romano(i): i for i in range(1, 200)}
    filas.sort(key=lambda f: (orden_romano.get(f.turno, 10 ** 6), _clave(f.subunidad)))
    return filas


def _clave(texto: str):
    import re

    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", texto or "")]


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

VERDE = "#5d7a3a"
#: alto de un renglón de datos, mm por punto de letra más el relleno
MM_POR_PT = 0.52
RELLENO_MM = 0.6
#: renglones que ocupan, a la misma letra, el título y los encabezados (que se
#: parten en varias líneas)
RENGLONES_CABECERA = 5
#: ancho mínimo de una columna de números a 5.5 pt, mm
COLUMNA_MIN_MM = 9.5
COLUMNAS_PROGRAMACION = 15        # el emisor cuenta doble
COLUMNAS_DISENO = 16


def _n(v, dec: int = 2) -> str:
    if v is None:
        return "–"
    if isinstance(v, float) and math.isnan(v):
        return "–"
    return f"{v:,.{dec}f}".replace(",", " ")


def _estilos(pt: float) -> Tuple[str, str, str]:
    letra = f"font-family:sans-serif;font-size:{pt:g}pt;"
    celda = f"border:0.5px solid #555;padding:1px 2px;{letra}"
    cab = f"{celda}background:{VERDE};color:#ffffff;font-weight:bold;text-align:center;"
    return letra, celda, cab


def _titulo(texto: str, pt: float) -> str:
    return (f"<div style='font-family:sans-serif;font-size:{pt + 1.5:g}pt;font-weight:bold;"
            f"margin:0 0 1px 0'>{html.escape(texto)}</div>")


def programacion_html(prog: Programacion, pt: float = 6.0,
                      turnos: Optional[Sequence[TurnoProgramado]] = None,
                      con_total: bool = True, titulo: str = "Programación de riego") -> str:
    """El cuadro con las celdas del turno combinadas sobre sus subunidades.

    `turnos`: los que van en esta parte (cuando el cuadro se parte en hojas)."""
    e = html.escape
    letra, celda, cab = _estilos(pt)
    turnos = list(prog.turnos if turnos is None else turnos)
    por_riego = prog.dias > 1
    vol = "por riego" if por_riego else "diario"
    u_vol_ha = "m³/ha" if por_riego else "m³/ha·día"
    u_vol = "m³" if por_riego else "m³/día"
    p = [_titulo(titulo, pt),
         f"<table cellspacing='0' cellpadding='1' width='100%' style='border-collapse:collapse;"
         f"{letra}'>",
         "<tr>",
         f"<td rowspan='2' style='{cab}'>Turno</td>",
         f"<td rowspan='2' style='{cab}'>Subunidad</td>",
         f"<td colspan='2' style='{cab}'>Área (ha)</td>",
         f"<td rowspan='2' style='{cab}'>Velocidad de aplicación del turno (m³/h·ha)</td>",
         f"<td colspan='2' style='{cab}'>Caudal de la válvula</td>",
         f"<td colspan='2' style='{cab}'>Caudal del turno</td>",
         f"<td rowspan='2' style='{cab}'>Cultivo</td>",
         f"<td rowspan='2' width='16%' style='{cab}'>Tipo de emisor</td>",
         f"<td colspan='2' style='{cab}'>Volumen de riego {vol}</td>",
         f"<td rowspan='2' style='{cab}'>Tiempo de riego (h)</td>",
         "</tr><tr>",
         f"<td style='{cab}'>Válvula</td><td style='{cab}'>Turno</td>",
         f"<td style='{cab}'>L/s</td><td style='{cab}'>m³/h</td>",
         f"<td style='{cab}'>L/s</td><td style='{cab}'>m³/h</td>",
         f"<td style='{cab}'>{u_vol_ha}</td><td style='{cab}'>{u_vol}</td>",
         "</tr>"]
    filas_total = sum(max(1, len(t.unidades)) for t in turnos)
    primera = True
    for t in turnos:
        unidades = t.unidades or [UnidadProgramada("–", 0.0, 0.0)]
        rs = len(unidades)
        for i, u in enumerate(unidades):
            p.append("<tr>")
            if i == 0:
                p.append(f"<td rowspan='{rs}' align='center' style='{celda}'><b>"
                         f"{_romano(t.numero)}</b></td>")
            p.append(f"<td align='center' style='{celda}'>{e(u.nombre)}</td>")
            p.append(f"<td align='right' style='{celda}'>{_n(u.area_ha)}</td>")
            if i == 0:
                p.append(f"<td rowspan='{rs}' align='right' style='{celda}'>{_n(t.area_ha)}</td>")
                p.append(f"<td rowspan='{rs}' align='right' style='{celda}'>"
                         f"{_n(t.velocidad)}</td>")
            p.append(f"<td align='right' style='{celda}'>{_n(u.caudal_ls)}</td>")
            p.append(f"<td align='right' style='{celda}'>{_n(u.caudal_ls * 3.6)}</td>")
            if i == 0:
                p.append(f"<td rowspan='{rs}' align='right' style='{celda}'>"
                         f"{_n(t.caudal_ls)}</td>")
                p.append(f"<td rowspan='{rs}' align='right' style='{celda}'>"
                         f"{_n(t.caudal_m3h)}</td>")
                if primera:
                    p.append(f"<td rowspan='{filas_total}' align='center' style='{celda}'>"
                             f"{e(prog.cultivo) or '–'}</td>")
                    p.append(f"<td rowspan='{filas_total}' align='center' style='{celda}'>"
                             f"{e(prog.emisor) or '–'}</td>")
                    primera = False
                p.append(f"<td rowspan='{rs}' align='right' style='{celda}'>"
                         f"{_n(t.volumen_ha, 1)}</td>")
                p.append(f"<td rowspan='{rs}' align='right' style='{celda}'>"
                         f"{_n(t.volumen_m3, 1)}</td>")
                p.append(f"<td rowspan='{rs}' align='right' style='{celda}'>{_n(t.horas)}</td>")
            p.append("</tr>")
    if con_total:
        tot = f"{celda}font-weight:bold;"
        p.append(f"<tr><td colspan='3' style='{tot}'>Total del proyecto</td>"
                 f"<td align='right' style='{tot}'>{_n(prog.area_ha)}</td>"
                 f"<td colspan='7' style='{celda}'></td>"
                 f"<td align='right' style='{tot}'>"
                 f"{_n(prog.volumen_m3 / prog.area_ha if prog.area_ha else None, 1)}</td>"
                 f"<td align='right' style='{tot}'>{_n(prog.volumen_m3, 1)}</td>"
                 f"<td align='right' style='{tot}'>{_n(prog.horas)}</td></tr>")
    if prog.variador:
        p.append(f"<tr><td colspan='14' style='{celda}'><b>Variador de frecuencia:</b> "
                 f"{e(prog.variador)}</td></tr>")
    p.append("</table>")
    return "".join(p)


def diseno_html(filas: Sequence[FilaDiseno], pt: float = 6.0,
                titulo: str = "Diseño hidráulico") -> str:
    e = html.escape
    letra, celda, cab = _estilos(pt)
    p = [_titulo(titulo, pt),
         f"<table cellspacing='0' cellpadding='1' width='100%' style='border-collapse:collapse;"
         f"{letra}'>",
         "<tr>",
         f"<td rowspan='2' style='{cab}'>Turno</td>",
         f"<td rowspan='2' style='{cab}'>Subunidad</td>",
         f"<td rowspan='2' style='{cab}'>Área (ha)</td>",
         f"<td colspan='2' style='{cab}'>Longitud (m)</td>",
         f"<td colspan='2' style='{cab}'>F de Christiansen</td>",
         f"<td colspan='2' style='{cab}'>Lateral</td>",
         f"<td colspan='2' style='{cab}'>Portalateral</td>",
         f"<td rowspan='2' style='{cab}'>q prom. (L/h)</td>",
         f"<td rowspan='2' style='{cab}'>H mín. (m)</td>",
         f"<td rowspan='2' style='{cab}'>ΔH admisible (m)</td>",
         f"<td rowspan='2' style='{cab}'>P entrada lateral (m)</td>",
         f"<td rowspan='2' style='{cab}'>P válvula (m)</td>",
         "</tr><tr>",
         f"<td style='{cab}'>Lateral</td><td style='{cab}'>Portalat.</td>",
         f"<td style='{cab}'>Lateral</td><td style='{cab}'>Portalat.</td>",
         f"<td style='{cab}'>Q (L/s)</td><td style='{cab}'>hf (m)</td>",
         f"<td style='{cab}'>Q (L/s)</td><td style='{cab}'>hf (m)</td>",
         "</tr>"]
    # el turno combinado sobre sus subunidades seguidas
    i = 0
    filas = list(filas)
    while i < len(filas):
        j = i
        while j + 1 < len(filas) and filas[j + 1].turno == filas[i].turno and filas[i].turno:
            j += 1
        for k in range(i, j + 1):
            f = filas[k]
            p.append("<tr>")
            if k == i:
                p.append(f"<td rowspan='{j - i + 1}' align='center' style='{celda}'><b>"
                         f"{e(f.turno) or '–'}</b></td>")
            valores = (
                (f.area_ha, 2), (f.largo_lateral, 1), (f.largo_portalateral, 1),
                (f.f_lateral, 3), (f.f_portalateral, 3), (f.q_lateral_ls, 3),
                (f.hf_lateral, 2), (f.q_portalateral_ls, 2), (f.hf_portalateral, 2),
                (f.q_prom_lh, 2), (f.h_min, 2), (f.dh_admisible, 2), (f.p_lateral, 2),
                (f.p_valvula, 2))
            p.append(f"<td align='center' style='{celda}'>{e(f.subunidad)}</td>")
            p.extend(f"<td align='right' style='{celda}'>{_n(v, d)}</td>" for v, d in valores)
            p.append("</tr>")
        i = j + 1
    p.append("</table>")
    return "".join(p)


# ---------------------------------------------------------------------------
# Tamaño y sitio
# ---------------------------------------------------------------------------


def alto_mm(renglones: int, pt: float) -> float:
    """Lo que ocupa un cuadro de `renglones` de datos con su título y encabezado."""
    return (renglones + RENGLONES_CABECERA) * (pt * MM_POR_PT + RELLENO_MM)


def ancho_minimo(columnas: int, pt: float) -> float:
    return columnas * COLUMNA_MIN_MM * pt / 5.5


def renglones(prog: Optional[Programacion], filas: Sequence[FilaDiseno],
              compacto: bool = False) -> Tuple[int, int]:
    """(renglones de la programación con su total, renglones del diseño)."""
    if compacto:
        rp = (len(prog.turnos) + 2) if prog is not None and prog.turnos else 0
        if rp and prog.variador:
            rp += 1                   # su línea al pie
        rd = (math.ceil(len(filas) / partes_diseno(filas)) + 1) if filas else 0
        return rp, rd
    rp = (prog.filas + 1) if prog is not None and prog.turnos else 0
    if rp and prog.variador:
        rp += 1                       # el renglón del variador
    # el emisor ocupa varias líneas en su columna: el cuadro no baja de 5
    if rp:
        rp = max(rp, 5)
    return rp, len(filas)


def columnas(filas: Sequence[FilaDiseno], compacto: bool = False) -> Tuple[int, int]:
    """(columnas de la programación, del diseño), en columnas de números."""
    if not compacto:
        return COLUMNAS_PROGRAMACION, COLUMNAS_DISENO
    _comunes, variables = columnas_comunes(filas)
    partes = partes_diseno(filas)
    return COLUMNAS_PROG_COMPACTA, partes * (len(variables) + 2) + (partes - 1)


@dataclass
class Ubicacion:
    """Cómo van los cuadros: en una franja bajo el mapa o en otra hoja."""

    en_franja: bool
    alto: float = 0.0              # mm de la franja
    lado_a_lado: bool = False      # los dos cuadros uno junto al otro
    letra: float = 6.0


LETRA_MIN = 5.5
LETRA_MAX = 7.0
#: lo más que puede quitarle la franja a la altura del mapa
FRACCION_FRANJA = 0.34


def ubicar(rp: int, rd: int, ancho_mapa: float, alto_mapa: float,
           cols: Optional[Tuple[int, int]] = None) -> Ubicacion:
    """Si los cuadros caben bajo el mapa sin dejarlo enano, con qué letra y cómo.

    Se prueba la letra más grande primero: apilados y, si no, uno junto al otro
    (pide el doble de ancho y la mitad de alto). `cols`: las columnas de cada
    cuadro (las del cuadro completo si no se dan)."""
    cp, cd = cols or (COLUMNAS_PROGRAMACION, COLUMNAS_DISENO)
    hay = [(r, c) for r, c in ((rp, cp), (rd, cd)) if r]
    if not hay:
        return Ubicacion(False, 0.0)
    limite = alto_mapa * FRACCION_FRANJA
    pt = LETRA_MAX
    while pt >= LETRA_MIN - 1e-9:
        apilado = sum(alto_mm(r, pt) for r, _c in hay) + 2.0 * (len(hay) - 1)
        ancho_ap = max(ancho_minimo(c, pt) for _r, c in hay)
        if apilado <= limite and ancho_ap <= ancho_mapa:
            return Ubicacion(True, apilado, False, round(pt, 1))
        if len(hay) == 2:
            alto_lado = max(alto_mm(r, pt) for r, _c in hay)
            ancho_lado = sum(ancho_minimo(c, pt) for _r, c in hay) + 4.0
            if alto_lado <= limite and ancho_lado <= ancho_mapa:
                return Ubicacion(True, alto_lado, True, round(pt, 1))
        pt -= 0.5
    return Ubicacion(False, 0.0, letra=6.5)


def partir_en_hojas(prog: Optional[Programacion], filas: Sequence[FilaDiseno],
                    alto_util: float, pt: float,
                    compacto: bool = False) -> List[List[Tuple[str, object]]]:
    """Reparte los cuadros en hojas: cada hoja, una lista de («programacion»,
    turnos) o («diseno», filas). La programación se corta entre turnos; el
    diseño, entre filas. Cada trozo lleva su título y encabezado. En el cuadro
    compacto un turno es un renglón y el diseño va en `partes` columnas."""
    renglon = pt * MM_POR_PT + RELLENO_MM
    partes = partes_diseno(filas) if compacto else 1
    cabecera = RENGLONES_CABECERA * renglon + 2.0
    hojas: List[List[Tuple[str, object]]] = [[]]
    libre = alto_util

    def nueva():
        nonlocal libre
        if hojas[-1]:
            hojas.append([])
        libre = alto_util

    if prog is not None and prog.turnos:
        trozo: List[TurnoProgramado] = []
        usado = cabecera + renglon      # el total
        for t in prog.turnos:
            alto_t = (1 if compacto else max(1, len(t.unidades))) * renglon
            if trozo and usado + alto_t > libre:
                hojas[-1].append(("programacion", trozo))
                nueva()
                trozo, usado = [], cabecera + renglon
            trozo.append(t)
            usado += alto_t
        # el cuadro corto no baja de 5 renglones (el emisor); el compacto lleva
        # debajo la línea del cultivo y el emisor
        usado = usado + renglon if compacto else max(usado, cabecera + 5 * renglon)
        hojas[-1].append(("programacion", trozo))
        libre -= usado
    if filas:
        trozo_d: List[FilaDiseno] = []
        base = cabecera + (renglon if compacto else 0.0)      # la línea de lo común
        usado = base
        if libre < base + 3 * renglon:
            nueva()
        for k, f in enumerate(filas):
            # en partes, cada `partes` filas ocupan un renglón
            sube = renglon if len(trozo_d) % partes == 0 else 0.0
            if trozo_d and sube and usado + sube > libre:
                hojas[-1].append(("diseno", trozo_d))
                nueva()
                trozo_d, usado = [], base
            trozo_d.append(f)
            usado += sube
        hojas[-1].append(("diseno", trozo_d))
    return [h for h in hojas if h]


# ---------------------------------------------------------------------------
# Cuadros compactos
# ---------------------------------------------------------------------------

COLUMNAS_PROG_COMPACTA = 12
#: (atributo, columna, grupo, decimales) del cuadro de diseño, sin turno ni subunidad
CAMPOS_DISENO = (
    ("area_ha", "Área (ha)", "", 2),
    ("largo_lateral", "Lateral", "Longitud (m)", 1),
    ("largo_portalateral", "Portalat.", "Longitud (m)", 1),
    ("f_lateral", "Lateral", "F de Christiansen", 3),
    ("f_portalateral", "Portalat.", "F de Christiansen", 3),
    ("q_lateral_ls", "Q (L/s)", "Lateral", 3),
    ("hf_lateral", "hf (m)", "Lateral", 2),
    ("q_portalateral_ls", "Q (L/s)", "Portalateral", 2),
    ("hf_portalateral", "hf (m)", "Portalateral", 2),
    ("q_prom_lh", "q prom. (L/h)", "", 2),
    ("h_min", "H mín. (m)", "", 2),
    ("dh_admisible", "ΔH adm. (m)", "", 2),
    ("p_lateral", "P entrada lateral (m)", "", 2),
    ("p_valvula", "P válvula (m)", "", 2),
)
#: el texto de cada valor común, para la línea de arriba del cuadro
COMUN = {
    "area_ha": "área {v} ha", "largo_lateral": "lateral de {v} m",
    "largo_portalateral": "portalateral de {v} m", "f_lateral": "F lateral {v}",
    "f_portalateral": "F portalateral {v}", "q_lateral_ls": "Q lateral {v} L/s",
    "hf_lateral": "hf lateral {v} m", "q_portalateral_ls": "Q portalateral {v} L/s",
    "hf_portalateral": "hf portalateral {v} m", "q_prom_lh": "q prom. {v} L/h",
    "h_min": "H mín. {v} m", "dh_admisible": "ΔH admisible {v} m",
    "p_lateral": "P entrada lateral {v} m", "p_valvula": "P válvula {v} m",
}


def partes_diseno(filas: Sequence[FilaDiseno]) -> int:
    """En cuántas columnas va el cuadro compacto: dos si es largo."""
    return 2 if len(filas) > 10 else 1


def columnas_comunes(filas: Sequence[FilaDiseno]):
    """([(texto, valor)], [campos que cambian]): lo que es igual en todas las
    filas (redondeado como se escribe) sale del cuadro a una línea aparte."""
    comunes, variables = [], []
    for attr, _cab, _grupo, dec in CAMPOS_DISENO:
        valores = {_n(getattr(f, attr), dec) for f in filas}
        if len(filas) > 1 and len(valores) == 1:
            v = valores.pop()
            if v != "–":
                comunes.append(COMUN[attr].format(v=v))
        else:
            variables.append((attr, _cab, _grupo, dec))
    return comunes, variables


def nombres_limpios(nombres: Sequence[str]) -> List[str]:
    """«S01-1» -> «S01» cuando ninguna subunidad tiene un «-2»: el número de
    portalateral solo dice algo si hay más de uno."""
    import re

    bases = {}
    for n in nombres:
        m = re.match(r"^(.*)-(\d+)$", n or "")
        if m:
            bases.setdefault(m.group(1), set()).add(m.group(2))
    salida = []
    for n in nombres:
        m = re.match(r"^(.*)-(\d+)$", n or "")
        if m and bases.get(m.group(1)) == {"1"}:
            salida.append(m.group(1))
        else:
            salida.append(n)
    return salida


def rango_nombres(nombres: Sequence[str]) -> str:
    """«S01 a S08» si son correlativos con el mismo prefijo; si no, la lista."""
    import re

    partes = [re.match(r"^(\D*)(\d+)$", n or "") for n in nombres]
    if nombres and all(partes):
        prefijos = {m.group(1) for m in partes}
        nums = sorted(int(m.group(2)) for m in partes)
        ancho = len(partes[0].group(2))
        if len(prefijos) == 1 and nums == list(range(nums[0], nums[0] + len(nums))):
            pre = prefijos.pop()
            if len(nums) == 1:
                return f"{pre}{nums[0]:0{ancho}d}"
            return f"{pre}{nums[0]:0{ancho}d} a {pre}{nums[-1]:0{ancho}d}"
    return ", ".join(sorted(nombres, key=_clave))


def _rango_valores(valores: Sequence[float], dec: int = 2) -> str:
    if not valores:
        return "–"
    lo, hi = min(valores), max(valores)
    if _n(lo, dec) == _n(hi, dec):
        return _n(lo, dec)
    return f"{_n(lo, dec)}–{_n(hi, dec)}"


def programacion_compacta_html(prog: Programacion, pt: float = 6.0,
                               turnos: Optional[Sequence[TurnoProgramado]] = None,
                               con_total: bool = True,
                               titulo: str = "Programación de riego") -> str:
    """Un renglón por turno: las subunidades como rango y, si sus válvulas
    difieren, el rango de su área y caudal. Cultivo y emisor, debajo."""
    e = html.escape
    letra, celda, cab = _estilos(pt)
    turnos = list(prog.turnos if turnos is None else turnos)
    por_riego = prog.dias > 1
    vol = "por riego" if por_riego else "diario"
    u_vol_ha = "m³/ha" if por_riego else "m³/ha·día"
    u_vol = "m³" if por_riego else "m³/día"
    p = [_titulo(titulo, pt),
         f"<table cellspacing='0' cellpadding='1' width='100%' style='border-collapse:collapse;"
         f"{letra}'>",
         "<tr>",
         f"<td rowspan='2' style='{cab}'>Turno</td>",
         f"<td rowspan='2' style='{cab}'>Subunidades</td>",
         f"<td rowspan='2' style='{cab}'>N°</td>",
         f"<td colspan='2' style='{cab}'>Área (ha)</td>",
         f"<td rowspan='2' style='{cab}'>Vel. aplicación (m³/h·ha)</td>",
         f"<td rowspan='2' style='{cab}'>Q válvula (L/s)</td>",
         f"<td colspan='2' style='{cab}'>Caudal del turno</td>",
         f"<td colspan='2' style='{cab}'>Volumen {vol}</td>",
         f"<td rowspan='2' style='{cab}'>Tiempo (h)</td>",
         "</tr><tr>",
         f"<td style='{cab}'>Válvula</td><td style='{cab}'>Turno</td>",
         f"<td style='{cab}'>L/s</td><td style='{cab}'>m³/h</td>",
         f"<td style='{cab}'>{u_vol_ha}</td><td style='{cab}'>{u_vol}</td>",
         "</tr>"]
    for t in turnos:
        nombres = nombres_limpios([u.nombre for u in t.unidades])
        der = "align='right'"
        p.append(
            "<tr>"
            f"<td align='center' style='{celda}'><b>{_romano(t.numero)}</b></td>"
            f"<td align='center' style='{celda}'>{e(rango_nombres(nombres)) or '–'}</td>"
            f"<td align='center' style='{celda}'>{len(t.unidades)}</td>"
            f"<td {der} style='{celda}'>{_rango_valores([u.area_ha for u in t.unidades])}</td>"
            f"<td {der} style='{celda}'>{_n(t.area_ha)}</td>"
            f"<td {der} style='{celda}'>{_n(t.velocidad)}</td>"
            f"<td {der} style='{celda}'>{_rango_valores([u.caudal_ls for u in t.unidades])}</td>"
            f"<td {der} style='{celda}'>{_n(t.caudal_ls)}</td>"
            f"<td {der} style='{celda}'>{_n(t.caudal_m3h)}</td>"
            f"<td {der} style='{celda}'>{_n(t.volumen_ha, 1)}</td>"
            f"<td {der} style='{celda}'>{_n(t.volumen_m3, 1)}</td>"
            f"<td {der} style='{celda}'>{_n(t.horas)}</td>"
            "</tr>")
    if con_total:
        tot = f"{celda}font-weight:bold;"
        p.append(f"<tr><td colspan='2' style='{tot}'>Total del proyecto</td>"
                 f"<td align='center' style='{tot}'>{sum(len(t.unidades) for t in prog.turnos)}</td>"
                 f"<td style='{celda}'></td>"
                 f"<td align='right' style='{tot}'>{_n(prog.area_ha)}</td>"
                 f"<td colspan='4' style='{celda}'></td>"
                 f"<td align='right' style='{tot}'>"
                 f"{_n(prog.volumen_m3 / prog.area_ha if prog.area_ha else None, 1)}</td>"
                 f"<td align='right' style='{tot}'>{_n(prog.volumen_m3, 1)}</td>"
                 f"<td align='right' style='{tot}'>{_n(prog.horas)}</td></tr>")
    p.append("</table>")
    pie = []
    if prog.cultivo:
        pie.append(f"<b>Cultivo:</b> {e(prog.cultivo)}")
    if prog.emisor:
        pie.append(f"<b>Emisor:</b> {e(prog.emisor)}")
    if prog.variador:
        pie.append(f"<b>Variador:</b> {e(prog.variador)}")
    if pie:
        p.append(f"<div style='{letra}margin-top:1px'>{' · '.join(pie)}</div>")
    return "".join(p)


def diseno_compacto_html(filas: Sequence[FilaDiseno], pt: float = 6.0,
                         titulo: str = "Diseño hidráulico",
                         todas: Optional[Sequence[FilaDiseno]] = None) -> str:
    """Lo que es igual en todas las subunidades va en una línea; el cuadro
    lleva solo lo que cambia, en dos columnas si es largo. `todas`: las filas
    del cuadro entero (para decidir lo común y las columnas al partirlo)."""
    e = html.escape
    letra, celda, cab = _estilos(pt)
    todas = list(todas if todas is not None else filas)
    comunes, variables = columnas_comunes(todas)
    partes = partes_diseno(todas)
    filas = list(filas)
    por_parte = math.ceil(len(filas) / partes) if filas else 0
    trozos = [filas[i * por_parte:(i + 1) * por_parte] for i in range(partes)]
    p = [_titulo(titulo, pt)]
    if comunes:
        p.append(f"<div style='{letra}margin-bottom:1px'><b>Comunes a todas:</b> "
                 f"{e(' · '.join(comunes))}</div>")
    p.append(f"<table cellspacing='0' cellpadding='1' width='100%' "
             f"style='border-collapse:collapse;{letra}'>")
    # encabezado, repetido por parte
    grupos = []
    for attr, cabecera, grupo, _dec in variables:
        if grupo and grupos and grupos[-1][0] == grupo:
            grupos[-1][1].append(cabecera)
        else:
            grupos.append((grupo, [cabecera]))
    hay_grupos = any(g for g, _c in grupos)
    fila1, fila2 = [], []
    for k in range(partes):
        if k:
            fila1.append("<td rowspan='2' width='1%' style='border:none'></td>")
        rs = " rowspan='2'" if hay_grupos else ""
        fila1.append(f"<td{rs} style='{cab}'>Turno</td><td{rs} style='{cab}'>Subunidad</td>")
        for grupo, cabeceras in grupos:
            if grupo:
                fila1.append(f"<td colspan='{len(cabeceras)}' style='{cab}'>{e(grupo)}</td>")
                fila2.extend(f"<td style='{cab}'>{e(c)}</td>" for c in cabeceras)
            else:
                fila1.append(f"<td{rs} style='{cab}'>{e(cabeceras[0])}</td>")
    p.append("<tr>" + "".join(fila1) + "</tr>")
    if hay_grupos:
        p.append("<tr>" + "".join(fila2) + "</tr>")
    nombres = dict(zip([f.subunidad for f in todas],
                       nombres_limpios([f.subunidad.split("-V")[0] for f in todas])))
    for i in range(por_parte):
        p.append("<tr>")
        for k, trozo in enumerate(trozos):
            if k:
                p.append("<td style='border:none'></td>")
            if i >= len(trozo):
                p.append(f"<td colspan='{len(variables) + 2}' style='border:none'></td>")
                continue
            f = trozo[i]
            # el turno, combinado sobre sus filas seguidas de esta parte
            if i == 0 or trozo[i - 1].turno != f.turno or not f.turno:
                n = 1
                while i + n < len(trozo) and trozo[i + n].turno == f.turno and f.turno:
                    n += 1
                p.append(f"<td rowspan='{n}' align='center' style='{celda}'><b>"
                         f"{e(f.turno) or '–'}</b></td>")
            p.append(f"<td align='center' style='{celda}'>{e(nombres.get(f.subunidad, f.subunidad))}</td>")
            p.extend(f"<td align='right' style='{celda}'>{_n(getattr(f, attr), dec)}</td>"
                     for attr, _c, _g, dec in variables)
        p.append("</tr>")
    p.append("</table>")
    return "".join(p)
