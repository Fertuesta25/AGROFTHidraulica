"""Bomba con variador de velocidad: lo que se ahorra turno por turno.

Puro Python: no importa nada de QGIS.

Con riego por turnos la bomba no trabaja en un solo punto: cada turno pide su
caudal y su altura (su ADT). A velocidad fija la bomba da, con el caudal de cada
turno, la altura de su curva, y lo que sobra lo quitan las reductoras de las
subunidades: energía que se paga y se tira. Con un variador de frecuencia se
baja la velocidad en cada turno hasta dar justo la altura que pide.

Por las leyes de semejanza, a la velocidad relativa n la curva es
H(Q, n) = n²·H(Q/n) y el rendimiento es el de la curva en Q/n. Para cada turno se
busca la n con la que H(Q, n) es la ADT del turno; no se baja de `N_MIN` (por
debajo el motor se calienta y el rendimiento real cae) y, si ni a velocidad
plena llega, se dice: ahí falta bomba, no sobra.

Energía de cada turno: P = ρ·g·Q·H / (η_bomba·η_motor[·η_variador]), por las
horas que riega al año. El variador pierde algo (`EFICIENCIA_VARIADOR`), y eso
se cuenta. Es una estimación para decidir: el ahorro real depende de la curva
de rendimiento de la ficha y de cómo se regule el variador.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence

from .hidraulica import G
from .i18n import tr as traducir
from .i18n import tr as traducir

#: Lo que se pierde en el propio variador.
EFICIENCIA_VARIADOR = 0.97
#: La velocidad relativa más baja que se admite.
N_MIN = 0.60
RHO_G = G * 1000.0


@dataclass
class TurnoBombeo:
    """Lo que pide un turno a la bomba."""

    nombre: str
    caudal_m3s: float
    adt_m: float                       # lo que pide (con el margen del proyecto)
    horas_anio: float
    h_fija_m: Optional[float] = None   # lo que da a velocidad fija (del cálculo)


@dataclass
class FilaVariador:
    nombre: str
    caudal_ls: float
    adt_m: float
    horas_anio: float
    h_fija_m: float
    velocidad: float                   # relativa, 1 = nominal
    h_variador_m: float
    eta_fija: float
    eta_variador: float
    kw_fija: float
    kw_variador: float
    kwh_fija: float
    kwh_variador: float
    falta_m: float = 0.0               # si ni a velocidad plena llega

    @property
    def ahorro_kwh(self) -> float:
        return self.kwh_fija - self.kwh_variador

    @property
    def hz(self) -> float:
        return 60.0 * self.velocidad


@dataclass
class ResultadoVariador:
    filas: List[FilaVariador] = field(default_factory=list)
    tarifa: float = 0.0
    costo_variador: float = 0.0
    mensajes: List[str] = field(default_factory=list)

    @property
    def kwh_fija(self) -> float:
        return sum(f.kwh_fija for f in self.filas)

    @property
    def kwh_variador(self) -> float:
        return sum(f.kwh_variador for f in self.filas)

    @property
    def ahorro_kwh(self) -> float:
        return self.kwh_fija - self.kwh_variador

    @property
    def ahorro_anual(self) -> float:
        return self.ahorro_kwh * self.tarifa

    @property
    def ahorro_pct(self) -> float:
        return 100.0 * self.ahorro_kwh / self.kwh_fija if self.kwh_fija > 0 else 0.0

    @property
    def retorno_anios(self) -> Optional[float]:
        if self.costo_variador <= 0 or self.ahorro_anual <= 0:
            return None
        return self.costo_variador / self.ahorro_anual


def velocidad_para(curva, q_m3s: float, h_m: float, n_min: float = N_MIN) -> float:
    """La velocidad relativa con la que la curva da `h_m` con `q_m3s`.

    1 si ni a velocidad plena llega; `n_min` si aun ahí sobra.
    """
    if curva.carga(q_m3s, 1.0) <= h_m:
        return 1.0
    if curva.carga(q_m3s, n_min) >= h_m:
        return n_min
    lo, hi = n_min, 1.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if curva.carga(q_m3s, mid) < h_m:
            lo = mid
        else:
            hi = mid
    return hi


#: Diferencia de velocidad relativa con la que se da por ajustado un turno.
TOLERANCIA_AJUSTE = 0.002


@dataclass
class AjusteTurno:
    """La bomba de un turno ajustada por el variador a la ADT de ese turno."""

    velocidad: float = 1.0
    #: la carga que daba la bomba antes del ajuste (a su velocidad fija), m
    h_fija: Optional[float] = None
    #: la que da ya ajustada, m
    h_ajustada: Optional[float] = None
    adt: Optional[float] = None
    iteraciones: int = 0
    aviso: str = ""


def ajustar_al_turno(red, bomba_id: str, adt_de: Callable, resolver: Callable,
                     n_min: float = N_MIN, max_iter: int = 4,
                     tol: float = TOLERANCIA_AJUSTE) -> AjusteTurno:
    """Con variador: la bomba de `bomba_id` gira lo justo para la ADT del turno.

    `red` es la red del turno, ya resuelta a la velocidad fija de la bomba.
    `adt_de(red)` devuelve su ADT (un objeto con `adt` y `caudal_m3s`) o None;
    `resolver(red)` la vuelve a calcular y dice si pudo. Se busca la velocidad
    con la que la curva da la ADT con el caudal que pasa por la bomba, se
    resuelve otra vez con ella y se repite mientras cambie: con demanda fija
    basta una vuelta; con emisores que dependen de la presión el caudal se
    mueve un poco al bajar el giro y hacen falta dos o tres.

    La velocidad nunca pasa de 1 (el variador no sube la frecuencia por
    encima de la nominal) ni baja de `n_min`.
    """
    t = red.tramos[bomba_id]
    curva = t.bomba
    aj = AjusteTurno(velocidad=t.velocidad_bomba or 1.0,
                     h_fija=-t.hf if t.hf is not None else None)
    if curva is None or curva.vacia:
        aj.aviso = "la bomba no tiene curva"
        return aj
    for i in range(max_iter):
        a = adt_de(red)
        if a is None or not a.adt or a.adt <= 0:
            aj.aviso = "sin ADT"
            break
        aj.adt = a.adt
        q = abs(t.caudal_m3s) if t.caudal_m3s else a.caudal_m3s
        if not q or q <= 0:
            aj.aviso = "sin caudal por la bomba"
            break
        n = velocidad_para(curva, q, a.adt, n_min)
        aj.iteraciones = i + 1
        if n >= 1.0 and curva.carga(q, 1.0) < a.adt - 0.05:
            aj.aviso = (traducir("ni a plena velocidad llega: da {curva_carga_q_1_0:.1f} m y el turno pide {a_adt:.1f} m").format(curva_carga_q_1_0=curva.carga(q, 1.0), a_adt=a.adt))
        if abs(n - (t.velocidad_bomba or 1.0)) < tol:
            break
        t.velocidad_bomba = n
        aj.velocidad = n
        if not resolver(red):
            aj.aviso = traducir("no se pudo volver a calcular con el giro ajustado")
            break
    aj.velocidad = t.velocidad_bomba or 1.0
    aj.h_ajustada = -t.hf if t.hf is not None else None
    return aj


def texto_ajustes(ajustes) -> str:
    """«T1 96.4 % (60.9 m); T2 …»: lo que gira la bomba en cada turno."""
    partes = []
    for nombre, aj in ajustes:
        h = f" ({aj.h_ajustada:.1f} m)" if aj.h_ajustada is not None else ""
        partes.append(f"{nombre} {100.0 * aj.velocidad:.1f} %{h}")
    return "; ".join(partes)


def analizar(curva, turnos: Sequence[TurnoBombeo], tarifa: float,
             eficiencia_bomba: float = 0.70, eficiencia_motor: float = 0.90,
             costo_variador: float = 0.0, n_min: float = N_MIN) -> ResultadoVariador:
    """La energía de cada turno a velocidad fija y con variador."""
    res = ResultadoVariador(tarifa=tarifa, costo_variador=costo_variador)
    if curva is None or curva.vacia:
        res.mensajes.append(traducir("La bomba no tiene curva: cárguela (Ficha de la bomba) para "
                            "comparar con un variador."))
        return res
    for t in turnos:
        if t.caudal_m3s <= 0 or t.adt_m <= 0:
            continue
        h_fija = t.h_fija_m if t.h_fija_m and t.h_fija_m > 0 else curva.carga(t.caudal_m3s)
        n = velocidad_para(curva, t.caudal_m3s, t.adt_m, n_min)
        h_var = curva.carga(t.caudal_m3s, n)
        falta = max(0.0, t.adt_m - curva.carga(t.caudal_m3s, 1.0))
        eta_f = curva.rendimiento(t.caudal_m3s) or eficiencia_bomba
        eta_v = curva.rendimiento(t.caudal_m3s, n) or eficiencia_bomba
        kw_f = RHO_G * t.caudal_m3s * h_fija / (eta_f * eficiencia_motor) / 1000.0
        # a velocidad plena el variador no hace falta: no se cuenta su pérdida
        perdida = EFICIENCIA_VARIADOR if n < 0.999 else 1.0
        kw_v = RHO_G * t.caudal_m3s * h_var / (eta_v * eficiencia_motor * perdida) / 1000.0
        res.filas.append(FilaVariador(
            nombre=t.nombre, caudal_ls=t.caudal_m3s * 1000.0, adt_m=t.adt_m,
            horas_anio=t.horas_anio, h_fija_m=h_fija, velocidad=n, h_variador_m=h_var,
            eta_fija=eta_f, eta_variador=eta_v, kw_fija=kw_f, kw_variador=kw_v,
            kwh_fija=kw_f * t.horas_anio, kwh_variador=kw_v * t.horas_anio,
            falta_m=falta))
    if not res.filas:
        res.mensajes.append(traducir("No hay turnos con caudal y ADT: calcule la red y la ADT."))
        return res
    if not curva.rendimientos:
        res.mensajes.append(
            traducir("La curva no trae rendimientos: se supuso {eficiencia_bomba_1:.0f} por ciento en todos los puntos. Con la curva de rendimiento de la ficha, el ahorro sale más fiel.").format(eficiencia_bomba_1=eficiencia_bomba * 100))
    cortas = [f for f in res.filas if f.falta_m > 0.05]
    if cortas:
        res.mensajes.append(
            traducir("Ni a velocidad plena llega en ") + ", ".join(
                f"{f.nombre} (faltan {f.falta_m:.1f} m)" for f in cortas)
            + traducir(": ahí falta bomba; el variador no lo arregla."))
    al_minimo = [f for f in res.filas if f.velocidad <= n_min + 1e-6 and f.falta_m <= 0]
    if al_minimo:
        res.mensajes.append(
            "En " + ", ".join(f.nombre for f in al_minimo) + traducir(" el variador llega a su mínimo ({n_min_60:.0f} Hz) y aún sobra presión: la bomba es grande para esos turnos.").format(n_min_60=n_min * 60))
    return res


def texto(res: ResultadoVariador, moneda: str = "") -> str:
    """El informe en HTML."""
    m = f" {moneda}" if moneda else ""
    filas = "".join(
        f"<tr><td>{f.nombre}</td><td align='right'>{f.caudal_ls:.1f}</td>"
        f"<td align='right'>{f.adt_m:.1f}</td><td align='right'>{f.h_fija_m:.1f}</td>"
        f"<td align='right'>{f.hz:.1f}</td>"
        f"<td align='right'>{f.kw_fija:.1f}</td><td align='right'>{f.kw_variador:.1f}</td>"
        f"<td align='right'>{f.horas_anio:,.0f}</td>"
        f"<td align='right'>{f.ahorro_kwh:,.0f}</td></tr>".replace(",", " ")
        for f in res.filas)
    partes = [
        traducir("<h3>Bomba con variador de velocidad</h3>"),
        traducir("<table border='1' cellspacing='0' cellpadding='3'><tr><th>Turno</th>"
        "<th>Q (L/s)</th><th>ADT que pide (m)</th><th>Da a velocidad fija (m)</th>"
        "<th>Frecuencia (Hz)</th><th>kW fija</th><th>kW variador</th><th>h/año</th>"
        "<th>Ahorro (kWh/año)</th></tr>") + filas + "</table>",
    ]
    if res.filas:
        partes.append(
            traducir("<p><b>Al año: {res_kwh_fija:,.0f} kWh a velocidad fija, {res_kwh_variador:,.0f} kWh con variador; se ahorran {res_ahorro_kwh:,.0f} kWh ({res_ahorro_pct:.0f} por ciento)").format(res_kwh_fija=res.kwh_fija, res_kwh_variador=res.kwh_variador, res_ahorro_kwh=res.ahorro_kwh, res_ahorro_pct=res.ahorro_pct).replace(",", " ")
            + (f", unos {res.ahorro_anual:,.0f}{m} a {res.tarifa:g}{m} el kWh"
               .replace(",", " ") if res.tarifa > 0 else "")
            + ".</b></p>")
        if res.retorno_anios is not None:
            partes.append(traducir("<p>Con un variador de {res_costo_variador:,.0f}{m}, se paga en unos <b>{res_retorno_anios:.1f} años</b>.</p>").format(res_costo_variador=res.costo_variador, m=m, res_retorno_anios=res.retorno_anios).replace(",", " "))
    partes += [f"<p>{x}</p>" for x in res.mensajes]
    partes.append(
        traducir("<p><small>Velocidad fija: la bomba da la altura de su curva con el caudal del turno y lo que sobra lo quitan las reductoras. Con variador: la velocidad justa para la ADT del turno (leyes de semejanza, H = n²·H(Q/n)), sin bajar de {n_min_60:.0f} Hz, con un {x100_1_eficiencia_v:.0f} por ciento de pérdida en el variador.</small></p>").format(n_min_60=N_MIN * 60, x100_1_eficiencia_v=100 * (1 - EFICIENCIA_VARIADOR)))
    return "".join(partes)


# ---------------------------------------------------------------------------
# El escenario con variador, turno por turno (0.117.0)
# ---------------------------------------------------------------------------
#
# La energía de arriba dice cuánto se ahorra; esto dice cómo trabaja la bomba y
# la red: a cuántas rpm y a qué frecuencia gira en cada turno y qué presiones
# quedan, al lado de las de la velocidad nominal. Es lo que se le programa al
# variador y lo que se compara con la clase de la tubería.

#: frecuencia de la red eléctrica por omisión, Hz (Perú y casi toda América)
FRECUENCIA_RED = 60.0


@dataclass
class EstadoTurno:
    """Lo que se mide en la red de un turno ya calculada."""

    caudal_ls: float = 0.0
    h_bomba: float = 0.0           # m que da la bomba
    p_salida: Optional[float] = None    # m a la salida de la bomba
    p_max: Optional[float] = None       # la mayor presión de la red
    nodo_max: str = ""
    p_min: Optional[float] = None       # la menor en los emisores o hidrantes
    sobre_pn: int = 0              # tramos por encima de la clase de su tubería
    exceso_pn: float = 0.0         # lo más que se pasa, m
    kw_eje: float = 0.0


@dataclass
class FilaEscenario:
    nombre: str
    adt_m: float = 0.0
    velocidad: float = 1.0         # relativa, con variador
    rpm: float = 0.0               # 0 si no se conocen las de la ficha
    hz: float = 0.0
    fija: EstadoTurno = field(default_factory=EstadoTurno)
    variador: EstadoTurno = field(default_factory=EstadoTurno)
    aviso: str = ""


@dataclass
class ResultadoEscenario:
    filas: List[FilaEscenario] = field(default_factory=list)
    rpm_nominal: float = 0.0
    frecuencia: float = FRECUENCIA_RED
    velocidad_fija: float = 1.0
    bomba: str = ""
    mensajes: List[str] = field(default_factory=list)


def medir_turno(red, bomba_id: str, eta_bomba: float = 0.70) -> EstadoTurno:
    """Caudal, altura, presiones y potencia de la red de un turno ya resuelta."""
    from .hidraulica import G, RHO
    from .presiones import pn_mca
    from .red import TIPOS_FUENTE

    e = EstadoTurno()
    t = red.tramos.get(bomba_id)
    if t is None:
        return e
    q = abs(t.caudal_m3s or 0.0)
    e.caudal_ls = q * 1000.0
    e.h_bomba = -(t.hf or 0.0) if t.hf is not None else 0.0
    salida = red.nodos.get(t.nodo_fin)
    if salida is not None and salida.presion is not None:
        e.p_salida = salida.presion
    for n in red.nodos.values():
        if n.presion is None or n.tipo in TIPOS_FUENTE:
            continue
        if e.p_max is None or n.presion > e.p_max:
            e.p_max, e.nodo_max = n.presion, n.id
    try:
        from .solver import calcular_metricas

        m = calcular_metricas(red)
        if m.emisores_totales or any(n.es_consumo for n in red.nodos.values()):
            e.p_min = m.presion_min
    except Exception:  # noqa: BLE001  sin métricas queda sin la mínima
        e.p_min = None
    for tr in red.tramos.values():
        pn = pn_mca(tr)
        if pn is None:
            continue
        a, b = red.nodos.get(tr.nodo_ini), red.nodos.get(tr.nodo_fin)
        p = max((x.presion for x in (a, b) if x is not None and x.presion is not None),
                default=None)
        if p is not None and p > pn + 0.05:
            e.sobre_pn += 1
            e.exceso_pn = max(e.exceso_pn, p - pn)
    curva = t.bomba
    eta = 0.0
    if curva is not None and getattr(curva, "rendimientos", None):
        eta = curva.rendimiento(q, t.velocidad_bomba or 1.0)
    if eta <= 0:
        eta = eta_bomba if eta_bomba > 0 else 0.70
    e.kw_eje = RHO * G * q * max(0.0, e.h_bomba) / eta / 1000.0
    return e


def escenario(redes, bomba_id: str, adt_de: Callable, resolver: Callable,
              frecuencia: float = FRECUENCIA_RED, velocidad_fija: float = 1.0,
              eta_bomba: float = 0.70, n_min: float = N_MIN) -> ResultadoEscenario:
    """La bomba a velocidad fija y con variador, turno por turno.

    `redes`: [(nombre, red)], una por turno. **Se modifican**: quien llama pasa
    copias. Cada una se resuelve primero a `velocidad_fija` y luego con el giro
    que da justo su ADT (`ajustar_al_turno`), y se mide en los dos estados.
    """
    from .bomba_transitorio import rpm_de

    res = ResultadoEscenario(frecuencia=frecuencia or FRECUENCIA_RED,
                             velocidad_fija=velocidad_fija or 1.0, bomba=bomba_id)
    for nombre, red in redes:
        t = red.tramos.get(bomba_id)
        if t is None or t.bomba is None or t.bomba.vacia:
            res.mensajes.append(traducir("{nombre}: la bomba {bomba_id} no tiene curva.").format(nombre=nombre, bomba_id=bomba_id))
            continue
        if not res.rpm_nominal:
            res.rpm_nominal = rpm_de(t.bomba)
        fila = FilaEscenario(nombre=nombre)
        t.velocidad_bomba = res.velocidad_fija
        if not resolver(red):
            res.mensajes.append(traducir("{nombre}: no se pudo calcular a velocidad fija.").format(nombre=nombre))
            continue
        fila.fija = medir_turno(red, bomba_id, eta_bomba)
        aj = ajustar_al_turno(red, bomba_id, adt_de, resolver, n_min)
        fila.aviso = aj.aviso
        fila.adt_m = aj.adt or 0.0
        fila.velocidad = aj.velocidad
        fila.variador = medir_turno(red, bomba_id, eta_bomba)
        fila.hz = res.frecuencia * fila.velocidad
        fila.rpm = res.rpm_nominal * fila.velocidad
        if aj.velocidad <= n_min + 1e-6 and not aj.aviso:
            fila.aviso = (traducir("el turno pide menos giro del mínimo ({x100_n_min:.0f} por ciento): se deja en el mínimo y sobra presión").format(x100_n_min=100 * n_min))
        res.filas.append(fila)
    if res.filas and not res.rpm_nominal:
        res.mensajes.append(traducir("La bomba no trae sus rpm (ni en la ficha ni en el nombre): se dan "
                            "el giro relativo y la frecuencia, no las rpm."))
    return res


def _m(valor: Optional[float], dec: int = 1) -> str:
    return "—" if valor is None else f"{valor:.{dec}f}"


def texto_escenario(res: ResultadoEscenario) -> str:
    """El escenario en HTML: lo que se programa y las presiones que quedan."""
    if not res.filas:
        return (traducir("<h3>Escenario con variador de frecuencia</h3>")
                + "".join(f"<p>{m}</p>" for m in res.mensajes))
    rpm = (f"{res.rpm_nominal:.0f} rpm" if res.rpm_nominal else traducir("rpm de ficha desconocidas"))
    partes = [
        traducir("<h3>Escenario con variador de frecuencia</h3>"),
        traducir("<p>Bomba <b>{res_bomba}</b>, {rpm} a {res_frecuencia:g} Hz. En cada turno el variador baja el giro hasta que la bomba da justo la ADT de ese turno; nunca pasa de la velocidad nominal ni baja del {x100_n_min:.0f} por ciento.</p>").format(res_bomba=res.bomba, rpm=rpm, res_frecuencia=res.frecuencia, x100_n_min=100 * N_MIN),
        traducir("<h4>Lo que se programa en el variador</h4>"),
        traducir("<table border='1' cellspacing='0' cellpadding='3'><tr><th>Turno</th>"
        "<th>Q (L/s)</th><th>ADT (m)</th><th>Giro (%)</th><th>rpm</th><th>Hz</th>"
        "<th>H bomba fija (m)</th><th>H bomba variador (m)</th>"
        "<th>kW eje fija</th><th>kW eje variador</th></tr>"),
    ]
    for f in res.filas:
        partes.append(
            f"<tr><td>{f.nombre}</td><td align='right'>{f.variador.caudal_ls:.2f}</td>"
            f"<td align='right'>{f.adt_m:.1f}</td>"
            f"<td align='right'><b>{100 * f.velocidad:.1f}</b></td>"
            f"<td align='right'><b>{f.rpm:.0f}</b></td>" if f.rpm else
            f"<tr><td>{f.nombre}</td><td align='right'>{f.variador.caudal_ls:.2f}</td>"
            f"<td align='right'>{f.adt_m:.1f}</td>"
            f"<td align='right'><b>{100 * f.velocidad:.1f}</b></td><td align='right'>—</td>")
        partes.append(
            f"<td align='right'><b>{f.hz:.1f}</b></td>"
            f"<td align='right'>{f.fija.h_bomba:.1f}</td>"
            f"<td align='right'>{f.variador.h_bomba:.1f}</td>"
            f"<td align='right'>{f.fija.kw_eje:.1f}</td>"
            f"<td align='right'>{f.variador.kw_eje:.1f}</td></tr>")
    partes.append("</table>")
    partes.append(
        traducir("<h4>Presiones de trabajo (m), a velocidad fija y con variador</h4>"
        "<table border='1' cellspacing='0' cellpadding='3'><tr><th rowspan='2'>Turno</th>"
        "<th colspan='2'>Salida de la bomba</th><th colspan='2'>Máxima de la red</th>"
        "<th colspan='2'>Mínima en los emisores</th>"
        "<th colspan='2'>Tramos sobre su clase</th></tr>"
        "<tr><th>Fija</th><th>Variador</th><th>Fija</th><th>Variador</th>"
        "<th>Fija</th><th>Variador</th><th>Fija</th><th>Variador</th></tr>"))

    def sobre(e):
        if not e.sobre_pn:
            return "0"
        return traducir("<span style='color:#b91c1c'>{e_sobre_pn} (+{e_exceso_pn:.1f} m)</span>").format(e_sobre_pn=e.sobre_pn, e_exceso_pn=e.exceso_pn)

    for f in res.filas:
        partes.append(
            f"<tr><td>{f.nombre}</td>"
            f"<td align='right'>{_m(f.fija.p_salida)}</td>"
            f"<td align='right'><b>{_m(f.variador.p_salida)}</b></td>"
            f"<td align='right'>{_m(f.fija.p_max)}</td>"
            f"<td align='right'><b>{_m(f.variador.p_max)}</b></td>"
            f"<td align='right'>{_m(f.fija.p_min)}</td>"
            f"<td align='right'><b>{_m(f.variador.p_min)}</b></td>"
            f"<td align='right'>{sobre(f.fija)}</td>"
            f"<td align='right'>{sobre(f.variador)}</td></tr>")
    partes.append("</table>")
    kw_f = sum(f.fija.kw_eje for f in res.filas)
    kw_v = sum(f.variador.kw_eje for f in res.filas)
    if kw_f > 0:
        partes.append(
            traducir("<p>Potencia al eje media de los turnos: {kw_f_len_res_filas:.1f} kW a velocidad fija y {kw_v_len_res_filas:.1f} kW con variador ({x100_1_kw_v_kw_f:.0f} por ciento menos). El ahorro en energía y dinero, con las horas de cada turno, está en «Bomba con variador de velocidad…».</p>").format(kw_f_len_res_filas=kw_f / len(res.filas), kw_v_len_res_filas=kw_v / len(res.filas), x100_1_kw_v_kw_f=100 * (1 - kw_v / kw_f)))
    avisos = [f"{f.nombre}: {f.aviso}" for f in res.filas if f.aviso]
    partes += [f"<p style='color:#b45309'>{a}.</p>" for a in avisos]
    partes += [f"<p>{m}</p>" for m in res.mensajes]
    partes.append(
        traducir("<p><small>La frecuencia es la de la red por el giro relativo (el deslizamiento del "
        "motor no cambia la proporción). «Tramos sobre su clase» cuenta los que trabajan, "
        "en marcha, por encima de la presión nominal de su tubería. Con válvulas reductoras "
        "en las subunidades, la presión en los emisores casi no cambia: el variador quita "
        "la presión que antes rompían las reductoras.</small></p>"))
    return "".join(partes)
