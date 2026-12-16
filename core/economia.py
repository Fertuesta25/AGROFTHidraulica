"""Costos y energía: la inversión, lo que cuesta bombear y el diámetro económico.

Puro Python: no importa nada de QGIS.

**Diámetro económico.** Un diámetro mayor cuesta más al comprarlo y menos al
bombear, porque pierde menos carga. Para cada tramo de la conducción se busca
el diámetro que hace mínimo el costo anual equivalente:

    costo anual = CRF · (precio por metro · L)  +  tarifa · kWh al año

con CRF = i(1+i)^n / ((1+i)^n − 1), el factor de recuperación de capital, y
la energía que la pérdida del tramo le cuesta a la bomba,

    kWh = ρ·g·Q·hf(Q, D) / (η_bomba · η_motor) · horas al año / 1000.

**Solo cuenta lo que paga la bomba.** La ADT la fija la ruta hasta el nodo
crítico: la pérdida de un tramo que no está en ella no sube la carga de la
bomba, la absorbe la presión que sobra en esa rama. Por eso la energía de un
tramo se cuenta solo en los turnos en que está en la ruta crítica, cada turno
con su caudal y sus horas. Los tramos que no están en ninguna ruta crítica no
se proponen para cambiar: achicarlos podría volverlos críticos.

**Riego por gravedad.** Si nada se bombea, la energía no cuesta y el
diámetro «económico» sería siempre el más barato que cumple la velocidad; lo
que lo limita es la presión, y eso se diseña con el criterio de la subunidad
y el portalateral telescópico. En ese caso solo se da la inversión.

**Aproximaciones.** Cada tramo se optimiza con los caudales del cálculo, sin
recalcular la red; al aplicar los diámetros económicos hay que volver a
calcular y rehacer la ADT, que bajará o subirá un poco. El precio de la bomba
tampoco entra: un ahorro de pocos metros de ADT rara vez cambia de modelo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import emisores as em
from . import hidraulica as hyd
from .catalogo import CatalogoTuberias, Tuberia
from .red import ParametrosProyecto, Red, TipoNodo, TipoTramo
from .i18n import tr as traducir
from .i18n import tr as traducir

TIPOS_CONDUCCION = (TipoTramo.MATRIZ, TipoTramo.SECUNDARIA, TipoTramo.IMPULSION)

#: Por debajo de este ahorro anual (en % del costo actual) no se propone el
#: cambio: lo comería cualquier error en los precios.
AHORRO_MINIMO_PCT = 2.0


def crf(tasa: float, anios: int) -> float:
    """Factor de recuperación de capital."""
    anios = max(1, int(anios or 1))
    if tasa <= 0:
        return 1.0 / anios
    f = (1.0 + tasa) ** anios
    return tasa * f / (f - 1.0)


@dataclass
class Escenario:
    """Una red calculada y cuántas horas al año funciona así."""

    red: Red
    horas_anio: float
    etiqueta: str = "la red"
    nodo_critico: str = ""


@dataclass
class Opcion:
    tuberia: Tuberia
    precio_m: float
    inversion: float
    anual_tuberia: float
    kwh_anio: float
    anual_energia: float
    velocidad: float

    @property
    def anual(self) -> float:
        return self.anual_tuberia + self.anual_energia


@dataclass
class AnalisisTramo:
    tramo: str
    tipo: str
    longitud: float
    caudal_ls: float
    actual: Optional[Tuberia]
    actual_opcion: Optional[Opcion]
    economica: Optional[Tuberia] = None
    economica_opcion: Optional[Opcion] = None
    opciones: List[Opcion] = field(default_factory=list)
    en_ruta: bool = True
    nota: str = ""

    @property
    def anual_actual(self) -> Optional[float]:
        return self.actual_opcion.anual if self.actual_opcion else None

    @property
    def anual_economico(self) -> Optional[float]:
        return self.economica_opcion.anual if self.economica_opcion else None

    @property
    def ahorro(self) -> float:
        if self.actual_opcion is None or self.economica_opcion is None:
            return 0.0
        return max(0.0, self.actual_opcion.anual - self.economica_opcion.anual)

    @property
    def cambia(self) -> bool:
        if self.economica is None or self.actual is None or self.actual_opcion is None:
            return False
        if _clave(self.economica) == _clave(self.actual):
            return False
        base = self.actual_opcion.anual
        return base > 0 and 100.0 * self.ahorro / base >= AHORRO_MINIMO_PCT


@dataclass
class ResultadoEconomico:
    bombeado: bool
    crf: float
    tarifa: float
    horas_anio: float
    tramos: List[AnalisisTramo] = field(default_factory=list)
    inversion_tuberias: float = 0.0
    inversion_emisores: float = 0.0
    longitud_sin_precio: float = 0.0
    energia_kwh_anio: float = 0.0
    costo_energia_anio: float = 0.0
    mensajes: List[str] = field(default_factory=list)

    @property
    def inversion(self) -> float:
        return self.inversion_tuberias + self.inversion_emisores

    @property
    def anual_equivalente(self) -> float:
        return self.crf * self.inversion + self.costo_energia_anio

    @property
    def valor_presente_energia(self) -> float:
        """Lo que vale hoy toda la energía de la vida útil."""
        return self.costo_energia_anio / self.crf if self.crf > 0 else 0.0

    @property
    def ahorro_posible(self) -> float:
        return sum(a.ahorro for a in self.tramos if a.cambia)

    @property
    def cambios(self) -> Dict[str, Tuberia]:
        return {a.tramo: a.economica for a in self.tramos if a.cambia}


# ---------------------------------------------------------------------------


def _clave(t: Tuberia) -> Tuple[str, str, str]:
    return (t.material.strip().upper(), t.clase.strip().upper(), t.nominal.strip().upper())


_PRECIOS: Dict[int, tuple] = {}


def _precios(catalogo: CatalogoTuberias) -> Dict[Tuple[str, str, str], float]:
    guardado = _PRECIOS.get(id(catalogo))
    if guardado is None or guardado[0] is not catalogo or guardado[1] != len(catalogo.tuberias):
        tabla = {}
        for c in catalogo.tuberias:
            if c.costo > 0:
                tabla.setdefault(_clave(c), c.costo)
        _PRECIOS.clear()
        _PRECIOS[id(catalogo)] = guardado = (catalogo, len(catalogo.tuberias), tabla)
    return guardado[2]


def precio_de(t: Optional[Tuberia], catalogo: Optional[CatalogoTuberias]) -> float:
    """El precio por metro: el del catálogo; si no tiene, el de la tubería."""
    if t is None:
        return 0.0
    if catalogo is not None:
        precio = _precios(catalogo).get(_clave(t), 0.0)
        if precio > 0:
            return precio
    return t.costo or 0.0


def _hf(tramo, tub: Tuberia, q: float, p: ParametrosProyecto) -> float:
    """Pérdida del tramo con otro diámetro, igual que la calcula el solver."""
    largo = tramo.longitud_hidraulica
    continua = hyd.hf(q, largo, tub.di_m, p.metodo_perdida, tub.c_hw, tub.rug_mm)
    if not p.incluir_perdidas_locales:
        return continua
    if tramo.k_local > 0:
        return continua + hyd.hf_local(q, tub.di_m, tramo.k_local)
    return continua * (1.0 + p.factor_perdidas_locales)


def rutas_criticas(escenarios: Sequence[Escenario]) -> List[set]:
    """Los tramos de la ruta crítica de cada escenario."""
    from .adt import _nodo_critico, _ruta_a_fuente

    salida = []
    for esc in escenarios:
        nid = esc.nodo_critico
        if not nid or nid not in esc.red.nodos:
            critico = _nodo_critico(esc.red)
            nid = critico.id if critico is not None else ""
        if not nid:
            salida.append(set())
            continue
        _nodos, tramos = _ruta_a_fuente(esc.red, nid)
        salida.append(set(tramos))
    return salida


def analizar(
    escenarios: Sequence[Escenario],
    catalogo: CatalogoTuberias,
    parametros: Optional[ParametrosProyecto] = None,
    bombeado: bool = True,
    potencias: Iterable[Tuple[float, float]] = (),
    tipos: Sequence[TipoTramo] = TIPOS_CONDUCCION,
    red_completa: Optional[Red] = None,
) -> ResultadoEconomico:
    """Inversión, energía y diámetro económico de la conducción.

    `escenarios`: la red calculada (o la de cada turno) con sus horas al año.
    `potencias`: (kW del motor, horas al año) de cada escenario, de la ADT;
    si no se dan, la energía total se deja en cero.
    `red_completa`: la red entera, para la inversión; por defecto, la del
    primer escenario.
    """
    if not escenarios:
        raise ValueError(traducir("Hace falta al menos una red calculada."))
    p = parametros or escenarios[0].red.parametros
    factor = crf(p.tasa_interes, p.vida_util_anios)
    eta = max(p.eficiencia_bomba * p.eficiencia_motor, 1e-6)
    res = ResultadoEconomico(
        bombeado=bombeado, crf=factor, tarifa=p.tarifa_energia,
        horas_anio=sum(e.horas_anio for e in escenarios),
    )
    base = red_completa or escenarios[0].red

    # --- inversión ---------------------------------------------------------
    for t in base.tramos.values():
        if t.tuberia is None or not t.es_tuberia:
            continue
        precio = precio_de(t.tuberia, catalogo)
        if precio > 0:
            res.inversion_tuberias += precio * t.longitud
        else:
            res.longitud_sin_precio += t.longitud
    for n in base.nodos.values():
        if n.tipo == TipoNodo.EMISOR and n.emisor is not None and n.emisor.costo > 0:
            res.inversion_emisores += n.emisor.costo * em.n_emisores(n)
    for kw, horas in potencias:
        res.energia_kwh_anio += max(0.0, kw) * max(0.0, horas)
    res.costo_energia_anio = res.energia_kwh_anio * p.tarifa_energia
    if res.longitud_sin_precio > 0:
        res.mensajes.append(
            traducir("{res_longitud_sin_p:,.0f} m de tubería no tienen precio en el catálogo: la inversión sale corta. Cárguelos en Parámetros del proyecto → Costos y energía → Costos de tubería.").format(res_longitud_sin_p=res.longitud_sin_precio)
        )

    if not bombeado:
        res.mensajes.append(
            traducir("La red no tiene bombeo: la pérdida de carga no cuesta energía y el "
            "diámetro económico no aplica. Lo que limita los diámetros es la presión; "
            "use el criterio de la subunidad y el portalateral telescópico.")
        )
        return res

    # --- diámetro económico tramo a tramo ---------------------------------
    rutas = rutas_criticas(escenarios)
    tipos = tuple(tipos)
    sin_precio = set()
    for tid, t in base.tramos.items():
        if t.tipo not in tipos or t.tuberia is None or not t.es_tuberia or t.longitud <= 0:
            continue
        caudales = []          # (Q, horas) en los escenarios en que está en la ruta
        q_max = 0.0
        for esc, ruta in zip(escenarios, rutas):
            tr = esc.red.tramos.get(tid)
            if tr is None or tr.caudal_m3s is None:
                continue
            q = abs(tr.caudal_m3s)
            q_max = max(q_max, q)
            if tid in ruta:
                caudales.append((q, esc.horas_anio))
        if q_max <= 0:
            continue
        actual = t.tuberia

        def opcion(tub: Tuberia) -> Opcion:
            precio = precio_de(tub, catalogo)
            inversion = precio * t.longitud
            kwh = sum(
                1000.0 * hyd.G * q * _hf(t, tub, q, p) / eta * horas / 1000.0
                for q, horas in caudales
            )
            return Opcion(tub, precio, inversion, factor * inversion, kwh,
                          kwh * p.tarifa_energia, tub.velocidad(q_max))

        analisis = AnalisisTramo(
            tramo=tid, tipo=t.tipo.value, longitud=t.longitud, caudal_ls=q_max * 1000.0,
            actual=actual, actual_opcion=opcion(actual), en_ruta=bool(caudales),
        )
        if precio_de(actual, catalogo) <= 0:
            sin_precio.add(actual.etiqueta())
        candidatas = catalogo.filtrar(actual.material, actual.pn_bar or None) or [actual]
        con_precio = [c for c in candidatas if precio_de(c, catalogo) > 0]
        if not con_precio:
            sin_precio.add(f"{actual.material} {actual.clase}")
            analisis.nota = traducir("Sin precios para su material y clase.")
            res.tramos.append(analisis)
            continue
        analisis.opciones = [opcion(c) for c in con_precio if c.velocidad(q_max) <= p.v_max]
        if not analisis.opciones:
            analisis.nota = traducir("Ningún diámetro con precio cumple la velocidad máxima.")
            res.tramos.append(analisis)
            continue
        if not analisis.en_ruta:
            analisis.nota = (
                traducir("No está en la ruta crítica de ningún turno: su pérdida no la paga "
                "la bomba y se deja como está.")
            )
            res.tramos.append(analisis)
            continue
        mejor = min(analisis.opciones, key=lambda o: o.anual)
        analisis.economica, analisis.economica_opcion = mejor.tuberia, mejor
        if analisis.cambia:
            delta = mejor.tuberia.di_mm - actual.di_mm
            analisis.nota = (
                f"{'Subir' if delta > 0 else 'Bajar'} a {mejor.tuberia.nominal}: "
                f"{'la energía ahorrada paga' if delta > 0 else 'la tubería ahorrada pesa más que'} "
                f"la diferencia."
            )
        res.tramos.append(analisis)

    if sin_precio:
        res.mensajes.append(
            traducir("Sin precio en el catálogo: ") + ", ".join(sorted(sin_precio)[:6])
            + (traducir(" y más") if len(sin_precio) > 6 else "")
            + traducir(". Esos tramos no se pueden comparar.")
        )
    cambios = [a for a in res.tramos if a.cambia]
    if cambios:
        res.mensajes.append(
            traducir("{len_cambios} tramo(s) de la conducción tienen un diámetro más económico: ahorrarían {res_ahorro_posible:,.0f} al año entre tubería y energía.").format(len_cambios=len(cambios), res_ahorro_posible=res.ahorro_posible)
        )
    elif res.tramos:
        res.mensajes.append(
            traducir("Los diámetros de la conducción ya son los económicos (o la diferencia no llega al {ahorro_minimo_pct:g} % del costo anual).").format(ahorro_minimo_pct=AHORRO_MINIMO_PCT)
        )
    return res


def tabla_html(res: ResultadoEconomico, moneda: str = "") -> str:
    """Resumen para el panel y la memoria."""
    m = f" {moneda}" if moneda else ""
    filas = [
        ("Inversión en tubería", f"{res.inversion_tuberias:,.2f}{m}"),
        ("Inversión en emisores", f"{res.inversion_emisores:,.2f}{m}"),
        ("Energía al año", f"{res.energia_kwh_anio:,.0f} kWh"),
        (traducir("Costo de la energía al año"), f"{res.costo_energia_anio:,.2f}{m}"),
        (traducir("Factor de recuperación de capital"), f"{res.crf:.4f}"),
        ("Costo anual equivalente", f"{res.anual_equivalente:,.2f}{m}"),
        (traducir("Valor presente de la energía"), f"{res.valor_presente_energia:,.2f}{m}"),
    ]
    if res.bombeado:
        filas.append((traducir("Ahorro posible con diámetros económicos"), traducir("{res_ahorro_posible:,.2f}{m} al año").format(res_ahorro_posible=res.ahorro_posible, m=m)))
    html = ["<table border='1' cellspacing='0' cellpadding='3'>"]
    html += [f"<tr><td>{a}</td><td align='right'>{b}</td></tr>" for a, b in filas]
    html.append("</table>")
    cambios = [a for a in res.tramos if a.cambia]
    if cambios:
        html.append(
            traducir("<p><b>Diámetros económicos</b></p><table border='1' cellspacing='0' cellpadding='3'><tr><th>Tramo</th><th>L (m)</th><th>Q (L/s)</th><th>Actual</th><th>Económico</th><th>Ahorro anual{m}</th></tr>").format(m=m)
        )
        for a in cambios:
            html.append(
                f"<tr><td>{a.tramo}</td><td>{a.longitud:.0f}</td><td>{a.caudal_ls:.2f}</td>"
                f"<td>{a.actual.etiqueta()}</td><td>{a.economica.etiqueta()}</td>"
                f"<td align='right'>{a.ahorro:,.0f}</td></tr>"
            )
        html.append("</table>")
    for texto in res.mensajes:
        html.append(f"<p>{texto}</p>")
    return "".join(html)
