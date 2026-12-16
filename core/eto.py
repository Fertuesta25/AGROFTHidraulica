"""Evapotranspiración de referencia, FAO-56.

Tres caminos, según los datos que haya en la estación:

* **La escribe el proyectista**, mes a mes, cuando ya viene de un balance
  hídrico o de un estudio validado. No hay nada que calcular y sí mucho que
  respetar: recalcularla por dentro sería cambiarle el dato a quien ya lo
  defendió.
* **Hargreaves-Samani**, cuando solo hay temperatura máxima y mínima, que es el
  caso de casi toda estación rural. Es lo que la propia FAO-56 recomienda en ese
  caso (ec. 52).
* **Penman-Monteith FAO-56** (ec. 6), la de referencia, cuando hay humedad,
  viento y radiación o insolación.

Las ecuaciones llevan su número de la FAO-56 en el código para que se puedan
comprobar contra el documento, que es lo que va a hacer quien revise una tesis.

Una nota sobre la presión atmosférica: aquí se usa la fórmula simplificada de la
FAO-56 (ec. 7) y no la atmósfera estándar que usa `core.npsh`. No es un descuido.
La constante psicrométrica de un cálculo de ETo tiene que salir de la misma
expresión que usan CROPWAT y las tablas del manual, o el resultado no cuadraría
con el de nadie; el NPSH de una bomba, en cambio, se compara con tablas de
ingeniería mecánica, que usan la atmósfera estándar.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

#: constante solar, MJ m-2 min-1
GSC = 0.0820
#: constante de Stefan-Boltzmann, MJ K-4 m-2 dia-1
SIGMA = 4.903e-9
#: albedo del cultivo de referencia
ALBEDO = 0.23

MESES = (
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
)

#: día del año representativo de cada mes (FAO-56, tabla 2.5)
DIA_MEDIO = (17, 46, 75, 105, 135, 162, 198, 228, 258, 288, 318, 344)


# ---------------------------------------------------------------------------
# Radiación y astronomía
# ---------------------------------------------------------------------------


def distancia_relativa(dia: int) -> float:
    """dr, inversa de la distancia Tierra-Sol (ec. 23)."""
    return 1.0 + 0.033 * math.cos(2.0 * math.pi * dia / 365.0)


def declinacion(dia: int) -> float:
    """δ, declinación solar en radianes (ec. 24)."""
    return 0.409 * math.sin(2.0 * math.pi * dia / 365.0 - 1.39)


def angulo_horario(latitud_grados: float, dia: int) -> float:
    """ωs, ángulo horario a la puesta del sol, en radianes (ec. 25).

    En latitudes altas el argumento del arcocoseno se sale de [-1, 1] —sol de
    medianoche o noche polar—; se recorta, que es lo que hace la propia FAO.
    """
    phi = math.radians(latitud_grados)
    d = declinacion(dia)
    x = -math.tan(phi) * math.tan(d)
    return math.acos(max(-1.0, min(1.0, x)))


def radiacion_extraterrestre(latitud_grados: float, dia: int) -> float:
    """Ra en MJ m-2 día-1 (ec. 21)."""
    phi = math.radians(latitud_grados)
    dr = distancia_relativa(dia)
    d = declinacion(dia)
    ws = angulo_horario(latitud_grados, dia)
    return (
        (24.0 * 60.0 / math.pi)
        * GSC
        * dr
        * (
            ws * math.sin(phi) * math.sin(d)
            + math.cos(phi) * math.cos(d) * math.sin(ws)
        )
    )


def horas_de_sol(latitud_grados: float, dia: int) -> float:
    """N, duración máxima de la insolación, en horas (ec. 34)."""
    return 24.0 / math.pi * angulo_horario(latitud_grados, dia)


def radiacion_solar(
    latitud_grados: float, dia: int, insolacion_h: float, a_s: float = 0.25, b_s: float = 0.50
) -> float:
    """Rs a partir de las horas de sol (Angström, ec. 35), en MJ m-2 día-1."""
    ra = radiacion_extraterrestre(latitud_grados, dia)
    n_max = horas_de_sol(latitud_grados, dia)
    if n_max <= 0:
        return 0.0
    fraccion = max(0.0, min(1.0, insolacion_h / n_max))
    return (a_s + b_s * fraccion) * ra


def radiacion_cielo_despejado(latitud_grados: float, dia: int, altitud_m: float) -> float:
    """Rso (ec. 37)."""
    return (0.75 + 2.0e-5 * float(altitud_m)) * radiacion_extraterrestre(latitud_grados, dia)


# ---------------------------------------------------------------------------
# Psicrometría
# ---------------------------------------------------------------------------


def presion_atmosferica_kpa(altitud_m: float) -> float:
    """P (ec. 7). La simplificada de la FAO, no la atmósfera estándar."""
    z = float(altitud_m)
    return 101.3 * ((293.0 - 0.0065 * z) / 293.0) ** 5.26


def constante_psicrometrica(altitud_m: float) -> float:
    """γ en kPa/°C (ec. 8)."""
    return 0.665e-3 * presion_atmosferica_kpa(altitud_m)


def presion_vapor_saturacion(t_c: float) -> float:
    """e°(T) en kPa (ec. 11)."""
    return 0.6108 * math.exp(17.27 * t_c / (t_c + 237.3))


def pendiente_curva_vapor(t_c: float) -> float:
    """Δ en kPa/°C (ec. 13)."""
    return 4098.0 * presion_vapor_saturacion(t_c) / (t_c + 237.3) ** 2


def presion_vapor_real(
    t_max: float,
    t_min: float,
    hr_max: Optional[float] = None,
    hr_min: Optional[float] = None,
    hr_media: Optional[float] = None,
) -> float:
    """ea en kPa, por el mejor dato disponible (ecs. 17, 18 y 19).

    El orden lo fija la propia FAO-56: con HR máxima y mínima (ec. 17) es más
    fiable que con la media (ec. 19), y si solo hay HR máxima se usa la ec. 18.
    """
    e_max, e_min = presion_vapor_saturacion(t_max), presion_vapor_saturacion(t_min)
    if hr_max is not None and hr_min is not None:
        return (e_min * hr_max / 100.0 + e_max * hr_min / 100.0) / 2.0
    if hr_max is not None:
        return e_min * hr_max / 100.0
    if hr_media is not None:
        return hr_media / 100.0 * (e_max + e_min) / 2.0
    # sin humedad: se supone que la mínima roza el rocío (anexo 6)
    return e_min


# ---------------------------------------------------------------------------
# Métodos
# ---------------------------------------------------------------------------


def hargreaves(t_max: float, t_min: float, latitud_grados: float, dia: int) -> float:
    """ETo en mm/día por Hargreaves-Samani (ec. 52).

    Solo pide temperatura, que es lo único que muchas estaciones rurales miden
    de forma continua. Sobre estima en climas húmedos y con viento flojo, así
    que conviene calibrarla contra una estación completa cuando se pueda.
    """
    if t_max < t_min:
        t_max, t_min = t_min, t_max
    t_med = (t_max + t_min) / 2.0
    ra_mm = radiacion_extraterrestre(latitud_grados, dia) * 0.408
    return max(0.0, 0.0023 * (t_med + 17.8) * math.sqrt(max(0.0, t_max - t_min)) * ra_mm)


def penman_monteith(
    t_max: float,
    t_min: float,
    latitud_grados: float,
    dia: int,
    altitud_m: float = 0.0,
    viento_2m: float = 2.0,
    hr_media: Optional[float] = None,
    hr_max: Optional[float] = None,
    hr_min: Optional[float] = None,
    insolacion_h: Optional[float] = None,
    rs_mj: Optional[float] = None,
    flujo_suelo: float = 0.0,
    como_cropwat: bool = False,
) -> float:
    """ETo en mm/día por Penman-Monteith FAO-56 (ec. 6).

    La radiación puede entrar medida (`rs_mj`) o deducirse de las horas de sol.
    `flujo_suelo` es G: cero para paso diario, y para paso mensual la ec. 43.

    `como_cropwat` reproduce la ETo que traen CROPWAT y CLIMWAT. Se dedujo
    probando variantes contra las 57 estaciones de CLIMWAT de Perú (684 meses):
    la que mejor cuadra calcula con la temperatura media tanto la presión de
    saturación, es = e°(Tmed), como la real, ea = HR·e°(Tmed), y toma la
    radiación de cielo despejado como Rso = 0.75·Ra (ec. 36) en vez de la ec. 37
    con la altitud. Queda a 0.06 mm/d de media de la ETo de CLIMWAT (el 95 % de
    los meses a menos de 0.18). FAO-56 calcula es con el promedio de e°(Tmáx) y
    e°(Tmín) (ec. 12) y advierte que hacerlo con la media subestima la ETo, así
    que el cálculo por defecto es el de FAO-56; la variante sirve para cuadrar
    con CROPWAT y CLIMWAT.
    """
    if t_max < t_min:
        t_max, t_min = t_min, t_max
    t_med = (t_max + t_min) / 2.0
    delta = pendiente_curva_vapor(t_med)
    gamma = constante_psicrometrica(altitud_m)
    if como_cropwat:
        es = presion_vapor_saturacion(t_med)
        if hr_media is not None:
            ea = hr_media / 100.0 * es
        else:
            ea = presion_vapor_real(t_max, t_min, hr_max, hr_min, hr_media)
    else:
        es = (presion_vapor_saturacion(t_max) + presion_vapor_saturacion(t_min)) / 2.0
        ea = presion_vapor_real(t_max, t_min, hr_max, hr_min, hr_media)
    ea = min(ea, es)

    if rs_mj is None:
        if insolacion_h is None:
            raise ValueError("Penman-Monteith necesita la radiación o las horas de sol.")
        rs = radiacion_solar(latitud_grados, dia, insolacion_h)
    else:
        rs = float(rs_mj)

    if como_cropwat:
        rso = 0.75 * radiacion_extraterrestre(latitud_grados, dia)
    else:
        rso = radiacion_cielo_despejado(latitud_grados, dia, altitud_m)
    rns = (1.0 - ALBEDO) * rs
    # la relación Rs/Rso se acota a 1: por encima sería más radiación que con el
    # cielo despejado, que solo puede venir de un dato o una latitud mal puestos
    relacion = min(1.0, rs / rso) if rso > 0 else 1.0
    rnl = (
        SIGMA
        * (((t_max + 273.16) ** 4 + (t_min + 273.16) ** 4) / 2.0)
        * (0.34 - 0.14 * math.sqrt(max(0.0, ea)))
        * (1.35 * relacion - 0.35)
    )
    rn = rns - rnl

    numerador = 0.408 * delta * (rn - flujo_suelo) + gamma * (
        900.0 / (t_med + 273.0)
    ) * viento_2m * (es - ea)
    denominador = delta + gamma * (1.0 + 0.34 * viento_2m)
    return max(0.0, numerador / denominador)


def viento_a_2m(velocidad: float, altura_medicion_m: float = 2.0) -> float:
    """Corrige el viento medido a otra altura (ec. 47)."""
    z = float(altura_medicion_m)
    if z <= 0 or abs(z - 2.0) < 1e-9:
        return float(velocidad)
    return float(velocidad) * 4.87 / math.log(67.8 * z - 5.42)


# ---------------------------------------------------------------------------
# Serie mensual
# ---------------------------------------------------------------------------


#: Penman-Monteith con e°(Tmed), como CROPWAT (ver `penman_monteith`).
PENMAN_CROPWAT = "penman_cropwat"
METODOS_PENMAN = ("penman", PENMAN_CROPWAT)


@dataclass
class MesClima:
    """Datos climáticos de un mes. Lo que falta se queda en None."""

    t_max: Optional[float] = None
    t_min: Optional[float] = None
    hr_media: Optional[float] = None
    hr_max: Optional[float] = None
    hr_min: Optional[float] = None
    viento: Optional[float] = None          # m/s a 2 m
    insolacion: Optional[float] = None      # horas/día
    rs: Optional[float] = None              # MJ m-2 dia-1
    eto: Optional[float] = None             # mm/día, si se escribe a mano
    kc: float = 1.0
    precipitacion: Optional[float] = None   # mm/mes
    precipitacion_efectiva: Optional[float] = None   # mm/mes


@dataclass
class SerieMensual:
    """Doce meses de clima, con el método con que se calcula la ETo."""

    meses: List[MesClima] = field(default_factory=lambda: [MesClima() for _ in range(12)])
    metodo: str = "manual"          # "manual" | "hargreaves" | "penman" | "penman_cropwat"
    latitud: float = -6.5           # negativa al sur
    altitud: float = 0.0
    avisos: List[str] = field(default_factory=list)

    def eto_mensual(self) -> List[Optional[float]]:
        """ETo de cada mes en mm/día, o None donde falten datos."""
        salida: List[Optional[float]] = []
        self.avisos = []
        for i, mes in enumerate(self.meses):
            salida.append(self._eto_de(i, mes))
        return salida

    def _eto_de(self, i: int, mes: MesClima) -> Optional[float]:
        dia = DIA_MEDIO[i]
        if self.metodo == "manual":
            return mes.eto if mes.eto and mes.eto > 0 else None
        if mes.t_max is None or mes.t_min is None:
            self.avisos.append(f"{MESES[i]}: faltan las temperaturas.")
            return None
        if self.metodo == "hargreaves":
            return hargreaves(mes.t_max, mes.t_min, self.latitud, dia)
        if mes.rs is None and mes.insolacion is None:
            self.avisos.append(
                f"{MESES[i]}: Penman-Monteith necesita la radiación o las horas de sol."
            )
            return None
        try:
            return penman_monteith(
                mes.t_max,
                mes.t_min,
                self.latitud,
                dia,
                altitud_m=self.altitud,
                viento_2m=mes.viento if mes.viento is not None else 2.0,
                hr_media=mes.hr_media,
                hr_max=mes.hr_max,
                hr_min=mes.hr_min,
                insolacion_h=mes.insolacion,
                rs_mj=mes.rs,
                flujo_suelo=self._flujo_suelo(i),
                como_cropwat=self.metodo == PENMAN_CROPWAT,
            )
        except ValueError as exc:
            self.avisos.append(f"{MESES[i]}: {exc}")
            return None

    def _flujo_suelo(self, i: int) -> float:
        """G mensual (ec. 43): 0.07·(T del mes siguiente − T del anterior)."""
        anterior, siguiente = self.meses[(i - 1) % 12], self.meses[(i + 1) % 12]
        t_a, t_s = _t_media(anterior), _t_media(siguiente)
        if t_a is None or t_s is None:
            return 0.0
        return 0.07 * (t_s - t_a)

    def etc_mensual(self) -> List[Optional[float]]:
        """ETc = ETo · Kc, mm/día."""
        return [
            None if e is None else e * (m.kc if m.kc else 0.0)
            for e, m in zip(self.eto_mensual(), self.meses)
        ]

    def precipitacion_efectiva_mensual(self) -> List[Optional[float]]:
        """Lluvia efectiva de cada mes, en mm/día.

        Si el proyectista la escribió, manda la suya; si no, se calcula de la
        lluvia mensual por el método del USDA-SCS.
        """
        salida: List[Optional[float]] = []
        for mes in self.meses:
            if mes.precipitacion_efectiva is not None:
                salida.append(mes.precipitacion_efectiva / 30.4)
            elif mes.precipitacion is not None:
                salida.append(precipitacion_efectiva_usda(mes.precipitacion) / 30.4)
            else:
                salida.append(None)
        return salida

    def necesidad_neta_mensual(self, kl: float = 1.0) -> List[Optional[float]]:
        """ETc localizada menos lluvia efectiva, en mm/día. Nunca negativa.

        El `kl` importa aquí y no solo en el diseño: escala la ETc pero no la
        lluvia, así que puede cambiar cuál es el mes que más riego pide. Dejarlo
        fuera haría que el gráfico enseñara una cifra y el cálculo usara otra.
        """
        factor = max(0.0, min(1.0, float(kl)))
        salida: List[Optional[float]] = []
        for etc, pe in zip(self.etc_mensual(), self.precipitacion_efectiva_mensual()):
            if etc is None:
                salida.append(None)
            else:
                salida.append(max(0.0, etc * factor - (pe or 0.0)))
        return salida

    def mes_punta(self, neta: bool = True, kl: float = 1.0) -> Optional[int]:
        """Mes que manda en el diseño.

        Por defecto, el de mayor necesidad **neta**: ETc menos lluvia efectiva.
        No es lo mismo que el de mayor ETc, y en un clima húmedo la diferencia
        decide el proyecto. En Ucayali la ETo sube en septiembre, pero llueve
        200 mm ese mes: el mes que de verdad exige riego es julio, con 90 mm de
        lluvia y menos ETo. Dimensionar por la ETc máxima daría una red que se
        queda corta justo cuando hace falta.

        Con `neta=False` se vuelve al criterio de la ETc máxima, que es el que
        vale cuando no hay datos de lluvia o el riego es de apoyo total.
        """
        serie = self.necesidad_neta_mensual(kl) if neta else self.etc_mensual()
        if neta and not any(v for v in serie if v):
            serie = self.etc_mensual()
        validos = [(v, i) for i, v in enumerate(serie) if v is not None]
        return max(validos)[1] if validos else None

    def resumen(self, kl: float = 1.0) -> str:
        punta = self.mes_punta(kl=kl)
        if punta is None:
            return "Sin datos suficientes para calcular la ETo."
        etc, eto = self.etc_mensual(), self.eto_mensual()
        neta = self.necesidad_neta_mensual(kl)
        texto = (
            f"Mes de diseño: {MESES[punta]} · ETo {eto[punta]:.2f} · "
            f"Kc {self.meses[punta].kc:g} · ETc {etc[punta]:.2f} mm/día"
        )
        if neta[punta] is not None and neta[punta] != etc[punta]:
            texto += f" · necesidad neta {neta[punta]:.2f} mm/día"
        seco = self.mes_punta(neta=True, kl=kl)
        humedo = self.mes_punta(neta=False)
        if seco is not None and humedo is not None and seco != humedo:
            texto += (
                f" (la ETc máxima cae en {MESES[humedo]}, pero ahí la lluvia "
                "cubre buena parte de la demanda)"
            )
        return texto


def _t_media(mes: MesClima) -> Optional[float]:
    if mes.t_max is None or mes.t_min is None:
        return None
    return (mes.t_max + mes.t_min) / 2.0


def precipitacion_efectiva_usda(precipitacion_mm: float, eto_mes_mm: float = 0.0) -> float:
    """Precipitación efectiva mensual por el método del USDA-SCS.

    Es el que trae CROPWAT y el que se cita en casi toda memoria de riego. La
    corrección por lámina de riego se deja fuera a propósito: depende de la
    dosis, que aquí todavía no está calculada.
    """
    p = max(0.0, float(precipitacion_mm))
    if p <= 250.0:
        efectiva = p * (125.0 - 0.2 * p) / 125.0
    else:
        efectiva = 125.0 + 0.1 * p
    return min(efectiva, eto_mes_mm) if eto_mes_mm > 0 else efectiva


def kc_por_defecto(cultivo: str) -> Sequence[float]:
    """Kc mensual orientativo de algunos cultivos de la zona.

    Son valores de arranque para no empezar con doce unos, **no** un dato de
    proyecto: el Kc depende de la fecha de siembra, del ciclo y del manejo, y
    tiene que salir del calendario del cultivo.
    """
    tablas = {
        "palma aceitera": [0.95] * 12,
        "cacao": [0.90] * 12,
        "café": [0.90] * 12,
        "plátano": [1.00] * 12,
        "arroz": [1.05] * 12,
        "maíz": [0.40, 0.60, 0.90, 1.15, 1.15, 0.85, 0.40, 0.60, 0.90, 1.15, 1.15, 0.85],
        "pastos": [0.85] * 12,
    }
    return tablas.get((cultivo or "").strip().lower(), [1.0] * 12)
