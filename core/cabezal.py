"""El cabezal de riego: filtros, fertirriego, válvulas y medidor.

Puro Python: no importa nada de QGIS.

Hasta la 0.30 el cabezal entraba en la ADT como cuatro números fijos (5 m el
filtro de arena, 3 la malla…) que no se podían cambiar. Aquí cada equipo
lleva lo que dice su ficha:

* la **pérdida limpio** a un caudal de referencia. Si el caudal de referencia
  es 0, la pérdida se toma tal cual a cualquier caudal; si no, crece con el
  cuadrado del caudal, h = h_ref·(Q/Q_ref)², que es como se comportan un
  filtro, una válvula o un hidrociclón;
* el **aumento hasta el lavado**: lo que deja que se ensucie antes de
  retrolavarlo (el presostato diferencial suele dispararse con 3 a 5 m más
  que limpio en arena y 2 a 4 m en malla y anillas). La bomba se elige con el
  filtro sucio, porque es así como trabaja justo antes de cada lavado.

El fertirriego tiene tres formas de conectarse:

* **bomba inyectora**: no pierde carga en la línea;
* **venturi**: para succionar necesita perder una fracción de la presión de
  entrada, del 20 al 35 % según el modelo. Si deja pasar P_entrada·(1 − f),
  la pérdida es P_aguas_abajo·f/(1 − f);
* **pérdida fija**, en metros, para cualquier otro equipo.

Con el cabezal recién lavado la ADT baja y la bomba da más caudal del de
diseño: se informa, porque es en ese punto donde hay que mirar el NPSH.
"""

from __future__ import annotations

from .registro import silenciado

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from .hidraulica import G as hyd_G
from .i18n import tr
from .i18n import tr

CUADRATICA = "cuadratica"
BOMBA_INYECTORA = "bomba"
VENTURI = "venturi"
FIJA = "fija"


@dataclass(frozen=True)
class Equipo:
    clave: str
    nombre: str
    activo: bool = True
    h_limpio: float = 0.0          # m, al caudal de referencia
    q_ref_ls: float = 0.0          # 0: la pérdida vale a cualquier caudal
    h_lavado: float = 0.0          # m que se deja ensuciar antes de lavar
    modo: str = CUADRATICA         # o BOMBA_INYECTORA, VENTURI, FIJA
    fraccion: float = 0.30         # solo en VENTURI

    def perdida(self, q_ls: float, sucio: bool = True, aguas_abajo_m: float = 0.0) -> float:
        if not self.activo:
            return 0.0
        if self.modo == BOMBA_INYECTORA:
            return 0.0
        if self.modo == VENTURI:
            f = min(0.9, max(0.0, self.fraccion))
            return max(0.0, aguas_abajo_m) * f / (1.0 - f)
        h = self.h_limpio
        if self.modo != FIJA and self.q_ref_ls > 0 and q_ls > 0:
            h *= (q_ls / self.q_ref_ls) ** 2
        if sucio:
            h += self.h_lavado
        return h

    def detalle(self, q_ls: float, sucio: bool = True, aguas_abajo_m: float = 0.0) -> str:
        h = self.perdida(q_ls, sucio, aguas_abajo_m)
        if self.modo == BOMBA_INYECTORA:
            return tr("{nombre} con bomba inyectora 0").format(nombre=self.nombre)
        if self.modo == VENTURI:
            return tr("{nombre} venturi ({fraccion:.0%} de la entrada) {h:.1f}").format(nombre=self.nombre, fraccion=self.fraccion, h=h)
        texto = f"{self.nombre} {h:.1f}"
        if sucio and self.h_lavado > 0:
            texto += f" (limpio {h - self.h_lavado:.1f})"
        return texto


def por_defecto() -> List[Equipo]:
    """Los valores que el plugin usaba fijos: la ADT de antes no cambia."""
    return [
        Equipo("arena", "filtro de arena", True, 2.0, 0.0, 3.0),
        Equipo("malla", tr("filtro de malla o anillas"), True, 1.0, 0.0, 2.0),
        Equipo("hidrociclon", "hidrociclón", False, 4.0, 0.0, 0.0),
        Equipo("fertirriego", "fertirriego", True, 2.0, 0.0, 0.0, FIJA),
        Equipo("valvulas", "válvulas del cabezal", True, 2.0, 0.0, 0.0),
        Equipo("medidor", "medidor", True, 1.0, 0.0, 0.0),
    ]


def desde_parametros(p, filtros: Optional[Dict[str, bool]] = None) -> List[Equipo]:
    """El cabezal de los proyectos anteriores: los h_* de ParametrosProyecto."""
    filtros = filtros or {"arena": True, "malla": True, "hidrociclon": False, "fertirriego": True}
    return [
        Equipo("arena", "arena", bool(filtros.get("arena")), p.h_filtro_arena, modo=FIJA),
        Equipo("malla", "malla", bool(filtros.get("malla")), p.h_filtro_malla, modo=FIJA),
        Equipo("hidrociclon", "hidrociclón", bool(filtros.get("hidrociclon")), p.h_hidrociclon,
               modo=FIJA),
        Equipo("fertirriego", "fertirriego", bool(filtros.get("fertirriego")), p.h_fertirriego,
               modo=FIJA),
        Equipo("valvulas", "válvulas", True, p.h_valvulas_cabezal, modo=FIJA),
        Equipo("medidor", "medidor", True, p.h_medidor, modo=FIJA),
    ]


def perdida_total(equipos: Sequence[Equipo], q_ls: float, aguas_abajo_m: float,
                  sucio: bool = True) -> Tuple[float, str]:
    """(m, detalle) del cabezal entero a ese caudal.

    La pérdida del venturi se calcula con la presión a la salida del cabezal
    (`aguas_abajo_m`), que es la que la red necesita ahí.
    """
    total = 0.0
    partes = []
    for e in equipos:
        if not e.activo:
            continue
        h = e.perdida(q_ls, sucio, aguas_abajo_m)
        total += h
        partes.append(e.detalle(q_ls, sucio, aguas_abajo_m))
    return total, ", ".join(partes)


def hay_lavado(equipos: Sequence[Equipo]) -> bool:
    return any(e.activo and e.h_lavado > 0 and e.modo not in (BOMBA_INYECTORA, VENTURI)
               for e in equipos)


def a_dict(equipos: Sequence[Equipo]) -> List[dict]:
    from dataclasses import asdict

    return [asdict(e) for e in equipos]


def de_dict(datos) -> List[Equipo]:
    base = {e.clave: e for e in por_defecto()}
    salida = []
    for d in datos or []:
        try:
            e = base.get(d.get("clave"))
            salida.append(replace(e, **d) if e is not None else Equipo(**d))
        except (TypeError, AttributeError):
            continue
    return salida or por_defecto()


#: Las fracciones del caudal de diseño en que se toma la curva del cabezal.
#: Hasta 1.6 veces: con el cabezal recién lavado la bomba da más caudal que el
#: de diseño, y la curva tiene que llegar hasta ahí.
FRACCIONES_CURVA = (0.25, 0.5, 0.75, 1.0, 1.15, 1.3, 1.6)


def curva_de_perdida(equipos: Sequence[Equipo], q_diseno_ls: float, aguas_abajo_m: float,
                     succion=None) -> List[Tuple[float, float]]:
    """La pérdida del cabezal (y de la succión) en función del caudal.

    Es la curva de una válvula de propósito general (GPV) de EPANET: pares
    (caudal L/s, pérdida m), empezando en (0, 0) y con el caudal creciente.
    Con ella el cabezal deja de ser un número que solo suma la ADT y pasa a
    estar en la red: EPANET calcula las presiones con la bomba viendo los
    filtros sucios, como trabajará antes de cada lavado.

    Los equipos con pérdida fija (sin caudal de referencia) pierden lo mismo a
    cualquier caudal; en la curva eso sube de 0 al valor fijo en el primer
    cuarto del caudal de diseño, que es la única forma de escribirlo en una
    curva que empieza en cero. La bomba trabaja lejos de ahí.
    """
    if q_diseno_ls <= 0:
        return []
    puntos = [(0.0, 0.0)]
    for f in FRACCIONES_CURVA:
        q = q_diseno_ls * f
        h, _texto = perdida_total(equipos, q, aguas_abajo_m)
        if succion is not None:
            try:
                h += succion.perdida(q / 1000.0)
            except Exception:  # noqa: BLE001 - sin succión, solo el cabezal
                silenciado()
                pass
        puntos.append((round(q, 4), round(max(h, puntos[-1][1]), 4)))
    return puntos


def curva_a_texto(puntos: Sequence[Tuple[float, float]]) -> str:
    """«q,h; q,h; …», el formato del campo curva_val."""
    return "; ".join(f"{q:g},{h:g}" for q, h in puntos)


#: Cómo se reconoce en la red la válvula que representa al cabezal.
ETIQUETA_TRAMO = "Cabezal de riego"


def es_tramo_cabezal(tramo) -> bool:
    """¿Es la GPV que el plugin pone en la red en lugar del cabezal?"""
    valvula = getattr(tramo, "valvula", None)
    return (
        getattr(tramo, "es_valvula", False)
        and getattr(valvula, "value", valvula) == "GPV"
        and str(getattr(tramo, "etiqueta", "") or "").strip().lower().startswith(
            ETIQUETA_TRAMO.lower())
    )


# ---------------------------------------------------------------------------
# Revisar el cabezal: cuánto pierde, cuánto cuesta y la batería de arena
# ---------------------------------------------------------------------------

#: Velocidad de filtración máxima en los filtros de arena, m/h. Es el criterio
#: de diseño de uso corriente en riego localizado (Pizarro, *Riegos localizados
#: de alta frecuencia*): 60 m/h con agua de calidad media; con agua muy cargada
#: se baja a 40-50.
V_ARENA_MAX = 60.0
#: Diámetros de tanque de arena corrientes, en pulgadas.
DIAMETROS_ARENA = (20, 24, 30, 36, 40, 48)


@dataclass
class OpcionArena:
    diametro_pulg: int
    tanques: int
    velocidad_m_h: float
    area_m2: float


def filtros_arena(q_ls: float, v_max: float = V_ARENA_MAX,
                  diametros: Sequence[int] = DIAMETROS_ARENA,
                  max_tanques: int = 8) -> List[OpcionArena]:
    """Baterías de filtros de arena que no pasan de `v_max` con el caudal dado.

    Para cada diámetro, el menor número de tanques (al menos 2, para poder
    retrolavar uno con el agua filtrada de los otros) con el que la velocidad
    de filtración queda por debajo del máximo.
    """
    import math

    q_m3h = q_ls * 3.6
    salida = []
    if q_m3h <= 0:
        return salida
    for d in diametros:
        area = math.pi * (d * 0.0254) ** 2 / 4.0
        n = max(2, math.ceil(q_m3h / (v_max * area) - 1e-9))
        if n > max_tanques:
            continue
        salida.append(OpcionArena(d, n, q_m3h / (n * area), n * area))
    return salida


@dataclass
class RevisionCabezal:
    q_ls: float
    filas: List[Tuple[str, float, float]]          # (equipo, limpio, sucio)
    limpio: float
    sucio: float
    succion: float
    en_la_red: Optional[float]                     # lo que pierde la GPV de la red a ese caudal
    kwh_por_metro: float                           # al año
    costo_por_metro: float
    arena: List[OpcionArena]
    consejos: List[str]

    @property
    def costo_anual(self) -> float:
        return self.costo_por_metro * (self.sucio + self.succion)


def revisar(equipos: Sequence[Equipo], q_ls: float, aguas_abajo_m: float,
            horas_anio: float, eficiencia: float, tarifa: float,
            succion_m: float = 0.0, curva_red=None) -> RevisionCabezal:
    """Lo que pierde cada equipo a ese caudal, lo que cuesta al año y qué cambiar.

    Un metro de pérdida en el cabezal es un metro más de bomba todo el año:
    ρ·g·Q·1 m / η por las horas de bombeo.
    """
    filas = []
    for e in equipos:
        if not e.activo:
            continue
        filas.append((e.nombre, e.perdida(q_ls, False, aguas_abajo_m),
                      e.perdida(q_ls, True, aguas_abajo_m)))
    limpio = sum(f[1] for f in filas)
    sucio = sum(f[2] for f in filas)
    kw_m = hyd_G * q_ls / 1000.0 * 1000.0 / max(eficiencia, 0.05) / 1000.0
    kwh_m = kw_m * horas_anio
    en_la_red = None
    if curva_red:
        from .solver import perdida_gpv

        en_la_red = perdida_gpv(curva_red, q_ls)
    consejos = []
    por_nombre = {e.clave: e for e in equipos}
    fert = por_nombre.get("fertirriego")
    if fert is not None and fert.activo and fert.modo in (VENTURI, FIJA):
        h = fert.perdida(q_ls, True, aguas_abajo_m)
        if h > 0.5:
            consejos.append(
                tr("El fertirriego pierde {h:.1f} m ({fert_modo}). Con una bomba inyectora no pierde nada en la línea: unos {h_kwh_m:,.0f} kWh al año menos.").format(h=h, fert_modo=fert.modo, h_kwh_m=h * kwh_m)
                .replace(",", " "))
    for clave in ("arena", "malla"):
        e = por_nombre.get(clave)
        if e is not None and e.activo and e.h_lavado > 2.0:
            consejos.append(
                tr("El {e_nombre} se deja ensuciar {e_h_lavado:.1f} m antes de lavarlo. La bomba se elige con el filtro sucio: lavar con 1 m menos de diferencial son {kwh_m:,.0f} kWh al año menos.").format(e_nombre=e.nombre, e_h_lavado=e.h_lavado, kwh_m=kwh_m).replace(",", " "))
        if e is not None and e.activo and e.q_ref_ls <= 0 and e.modo == CUADRATICA:
            consejos.append(
                tr("El {e_nombre} no tiene caudal de referencia: su pérdida no cambia con el caudal. Póngale la de la ficha a su caudal nominal para que el cálculo la escale.").format(e_nombre=e.nombre))
    if en_la_red is not None and abs(en_la_red - (sucio + succion_m)) > 0.5:
        consejos.insert(0, (
            tr("La válvula del cabezal en la red pierde {en_la_red:.1f} m a {q_ls:.1f} L/s, y el cabezal del panel {sucio_succion_m:.1f} m: no están al día. Al calcular se actualiza la de la red.").format(en_la_red=en_la_red, q_ls=q_ls, sucio_succion_m=sucio + succion_m)))
    return RevisionCabezal(q_ls, filas, limpio, sucio, succion_m, en_la_red, kwh_m,
                           kwh_m * tarifa, filtros_arena(q_ls), consejos)


def revision_html(r: RevisionCabezal, moneda: str = "") -> str:
    m = f" {moneda}" if moneda else ""
    filas = "".join(
        f"<tr><td>{n}</td><td align='right'>{a:.1f}</td><td align='right'>{b:.1f}</td>"
        f"<td align='right'>{b * r.costo_por_metro:,.0f}</td></tr>".replace(",", " ")
        for n, a, b in r.filas)
    partes = [
        f"<h3>El cabezal a {r.q_ls:.1f} L/s</h3>",
        tr("<table border='1' cellspacing='0' cellpadding='3'><tr><th>Equipo</th><th>Limpio (m)</th><th>Sucio, antes de lavar (m)</th><th>Energía al año{m}</th></tr>").format(m=m)
        + filas
        + (tr("<tr><td>succión</td><td align='right'>{r_succion:.1f}</td><td align='right'>{r_succion:.1f}</td><td align='right'>{r_succion_r_costo:,.0f}</td></tr>").format(r_succion=r.succion, r_succion_r_costo=r.succion * r.costo_por_metro).replace(",", " ")
           if r.succion > 0 else "")
        + tr("<tr><td><b>Total</b></td><td align='right'><b>{r_limpio_r_succion:.1f}</b></td><td align='right'><b>{r_sucio_r_succion:.1f}</b></td><td align='right'><b>{r_costo_anual:,.0f}</b></td></tr></table>").format(r_limpio_r_succion=r.limpio + r.succion, r_sucio_r_succion=r.sucio + r.succion, r_costo_anual=r.costo_anual).replace(",", " "),
        tr("<p>Cada metro de pérdida en el cabezal son <b>{r_kwh_por_metro:,.0f} kWh al año</b>").format(r_kwh_por_metro=r.kwh_por_metro).replace(",", " ")
        + (f" ({r.costo_por_metro:,.0f}{m})".replace(",", " ") if r.costo_por_metro else "")
        + tr(", con las horas de bombeo de los turnos.</p>"),
    ]
    if r.en_la_red is not None:
        partes.append(tr("<p>La válvula del cabezal en la red (CAB) pierde {r_en_la_red:.1f} m a ese caudal.</p>").format(r_en_la_red=r.en_la_red))
    partes += [f"<p>• {c}</p>" for c in r.consejos]
    if r.arena:
        filas_a = "".join(
            f"<tr><td>{o.tanques} × {o.diametro_pulg}\"</td><td align='right'>{o.area_m2:.2f}"
            f"</td><td align='right'>{o.velocidad_m_h:.0f}</td></tr>" for o in r.arena)
        partes.append(
            tr("<h4>Batería de filtros de arena para {r_q_ls_3_6:.0f} m³/h</h4><p>Velocidad de filtración de {v_arena_max:g} m/h como máximo (agua de calidad media; con agua muy cargada, 40 a 50 m/h) y al menos dos tanques para retrolavar uno con el agua de los otros:</p><table border='1' cellspacing='0' cellpadding='3'><tr><th>Batería</th><th>Área (m²)</th><th>Velocidad (m/h)</th></tr>").format(r_q_ls_3_6=r.q_ls * 3.6, v_arena_max=V_ARENA_MAX) + filas_a + tr("</table>"
            "<p><small>La pérdida de cada batería está en la ficha del fabricante: póngala "
            "en el filtro de arena del cabezal con su caudal de referencia.</small></p>"))
    return "".join(partes)
