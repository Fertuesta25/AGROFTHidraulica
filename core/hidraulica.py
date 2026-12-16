"""Fórmulas hidráulicas básicas. Puro Python.

Convenio de unidades interno del plugin:
    caudal          m3/s
    longitud        m
    diámetro        m
    presión / carga m.c.a.
    velocidad       m/s

Las conversiones a L/h, L/s y m3/h están al final del módulo.
"""

from __future__ import annotations

import math
from typing import List, Literal, Optional
from .i18n import tr

G = 9.80665           # m/s2 — la gravedad de TODO el plugin, no solo de aquí
RHO = 1000.0          # kg/m3, agua a temperatura de riego
NU_AGUA_20C = 1.004e-6  # viscosidad cinemática, m2/s

MetodoPerdida = Literal["HW", "DW"]


def viscosidad_relativa(temperatura_c: float = 20.0) -> float:
    """Viscosidad cinemática del agua respecto de la de 20 °C (1 a 20 °C).

    Viscosidad dinámica por Vogel y densidad por Kell; entre 0 y 50 °C se
    aparta menos del 1 % de las tablas. Es el valor que EPANET pide en
    «Viscosity». A 10 °C el agua es un 30 % más viscosa; a 30 °C, un 20 % menos.
    """
    def nu(t):
        t = max(0.0, min(60.0, float(t)))
        mu = 2.414e-5 * 10.0 ** (247.8 / (t + 133.15))
        rho = 1000.0 * (1.0 - (t + 288.9414) * (t - 3.9863) ** 2
                        / (508929.2 * (t + 68.12963)))
        return mu / rho
    return nu(temperatura_c) / nu(20.0)


def viscosidad_agua(temperatura_c: float = 20.0) -> float:
    """Viscosidad cinemática del agua a esa temperatura, m²/s."""
    return NU_AGUA_20C * viscosidad_relativa(temperatura_c)


#: viscosidad con la que calcula Darcy-Weisbach cuando no se le da otra: la del
#: agua a la temperatura del proyecto (0.115.0). La fija `fijar_temperatura_agua`.
_nu_proyecto = NU_AGUA_20C


def fijar_temperatura_agua(temperatura_c: Optional[float]) -> float:
    """Deja la viscosidad del proyecto en la del agua a esa temperatura.

    La llaman el panel al leer los parámetros y el solver al empezar, para que
    todo Darcy-Weisbach del proyecto (cálculo, dimensionado, F de Christiansen)
    use la misma. None o un valor absurdo la deja en 20 °C.
    """
    global _nu_proyecto
    try:
        t = float(temperatura_c)
    except (TypeError, ValueError):
        t = 20.0
    if not 0.0 <= t <= 60.0:
        t = 20.0
    _nu_proyecto = viscosidad_agua(t)
    return _nu_proyecto


def viscosidad_del_proyecto() -> float:
    return _nu_proyecto


# ---------------------------------------------------------------------------
# Pérdida de carga continua
# ---------------------------------------------------------------------------


def hf_hazen_williams(q_m3s: float, l_m: float, d_m: float, c: float = 150.0) -> float:
    """Pérdida de carga por fricción, Hazen-Williams (SI).

        hf = 10.674 * L * Q^1.852 / (C^1.852 * D^4.871)

    Válida para agua a temperatura ambiente, régimen turbulento y
    2.5 cm < D < 3.5 m. Fuera de ese rango use Darcy-Weisbach.
    """
    if q_m3s == 0 or l_m == 0 or d_m <= 0:
        return 0.0
    q = abs(q_m3s)
    return 10.674 * l_m * q**1.852 / (c**1.852 * d_m**4.871)


def factor_friccion(re: float, d_m: float, rug_m: float) -> float:
    """Factor de fricción f de Darcy.

    Laminar: 64/Re. Turbulento: Swamee-Jain (explícita, error < 1% vs Colebrook).
    Zona de transición: interpolación lineal entre Re 2300 y 4000.
    """
    if re <= 0:
        return 0.0
    if re < 2300:
        return 64.0 / re

    def _sj(reyn: float) -> float:
        return 0.25 / (
            math.log10(rug_m / (3.7 * d_m) + 5.74 / reyn**0.9) ** 2
        )

    if re < 4000:
        f_lam = 64.0 / 2300.0
        f_tur = _sj(4000.0)
        w = (re - 2300.0) / 1700.0
        return f_lam + w * (f_tur - f_lam)
    return _sj(re)


def hf_darcy_weisbach(
    q_m3s: float, l_m: float, d_m: float, rug_mm: float = 0.0015,
    nu: Optional[float] = None
) -> float:
    """Pérdida de carga por fricción, Darcy-Weisbach con Swamee-Jain.

    Sin `nu`, con la viscosidad del agua a la temperatura del proyecto."""
    if q_m3s == 0 or l_m == 0 or d_m <= 0:
        return 0.0
    if nu is None:
        nu = _nu_proyecto
    q = abs(q_m3s)
    a = math.pi * d_m**2 / 4.0
    v = q / a
    re = v * d_m / nu
    f = factor_friccion(re, d_m, rug_mm / 1000.0)
    return f * (l_m / d_m) * v**2 / (2.0 * G)


def exponente_caudal(metodo: str = "HW") -> float:
    """Exponente m de hf ∝ Q^m: 1.852 en Hazen-Williams, 1.75 (Blasius) en
    Darcy-Weisbach con tubo liso, que es el régimen de un lateral."""
    return 1.75 if metodo == "DW" else 1.852


def factor_salidas(posiciones, largo: float = None, m: float = 1.852) -> float:
    """F de Christiansen de un lateral con salidas iguales en `posiciones`.

    Se calcula sumando tramo a tramo, no con la fórmula cerrada: así vale igual
    con el primer emisor a media separación, con una separación irregular o con
    el lateral recortado contra el lindero. El tramo entre la salida k−1 y la k
    lleva el caudal de las salidas k..N, una fracción (N−k+1)/N del total, y
    pierde esa fracción elevada a m. F es la pérdida real dividida por la que
    habría si todo el caudal saliera por el final.

    `posiciones` son las distancias de cada salida a la entrada; `largo`, la
    longitud del tramo equivalente (por omisión, hasta la última salida).
    """
    s = sorted(float(p) for p in posiciones)
    n = len(s)
    if n == 0:
        return 1.0
    largo = s[-1] if largo is None else float(largo)
    if largo <= 0:
        return 1.0
    total, anterior = 0.0, 0.0
    for k, pos in enumerate(s):
        fraccion = (n - k) / n
        total += (fraccion ** m) * (pos - anterior)
        anterior = pos
    return max(0.0, min(1.0, total / largo))


def factor_salidas_metodo(posiciones, largo: float, q_total_m3s: float, d_m: float,
                          metodo: str = "HW", c_hw: float = 150.0,
                          rug_mm: float = 0.0015) -> float:
    """F de Christiansen calculado con la fórmula de pérdida del proyecto.

    Con Hazen-Williams es `factor_salidas` con m = 1.852, que es exacto porque
    la fórmula es una potencia fija del caudal. Con Darcy-Weisbach no hay un m
    fijo: el factor de fricción cambia con el número de Reynolds, que a lo
    largo de un lateral baja de la entrada a la cola (en uno de 13.6 mm con
    100 goteros de 2 L/h el exponente efectivo ronda 1.98, no el 1.75 de
    Blasius). Ahí F se calcula sumando la pérdida
    de cada trozo con su propio caudal y dividiendo por la de todo el caudal en
    todo el largo, que es lo que el cálculo hará después con F·hf(Q, L).
    """
    s = sorted(float(p) for p in posiciones)
    if metodo != "DW" or not s or q_total_m3s <= 0 or d_m <= 0:
        return factor_salidas(s, largo, exponente_caudal(metodo))
    largo = s[-1] if largo is None else float(largo)
    referencia = hf_darcy_weisbach(q_total_m3s, largo, d_m, rug_mm)
    if largo <= 0 or referencia <= 0:
        return 1.0
    n, total, anterior = len(s), 0.0, 0.0
    for k, pos in enumerate(s):
        total += hf_darcy_weisbach(q_total_m3s * (n - k) / n, pos - anterior, d_m, rug_mm)
        anterior = pos
    return max(0.0, min(1.0, total / referencia))


def hf(
    q_m3s: float,
    l_m: float,
    d_m: float,
    metodo: MetodoPerdida = "HW",
    c_hw: float = 150.0,
    rug_mm: float = 0.0015,
) -> float:
    """Despachador de pérdida de carga continua."""
    if metodo == "DW":
        return hf_darcy_weisbach(q_m3s, l_m, d_m, rug_mm)
    return hf_hazen_williams(q_m3s, l_m, d_m, c_hw)


def velocidad(q_m3s: float, d_m: float) -> float:
    if d_m <= 0:
        return 0.0
    return abs(q_m3s) / (math.pi * d_m**2 / 4.0)


def carga_velocidad(q_m3s: float, d_m: float) -> float:
    """v^2 / 2g, en m."""
    v = velocidad(q_m3s, d_m)
    return v**2 / (2.0 * G)


# ---------------------------------------------------------------------------
# Pérdidas locales
# ---------------------------------------------------------------------------


K_ACCESORIOS = {
    "codo_90": 0.90,
    "codo_45": 0.40,
    "tee_paso": 0.30,
    "tee_derivacion": 1.30,
    "valvula_compuerta": 0.20,
    "valvula_mariposa": 0.30,
    "valvula_globo": 10.0,
    "valvula_retencion": 2.50,
    "entrada_borda": 1.00,
    "entrada_normal": 0.50,
    "salida": 1.00,
    "reduccion": 0.15,
    "ampliacion": 0.30,
}


def hf_local(q_m3s: float, d_m: float, k_total: float) -> float:
    """Pérdida localizada: h = K * v^2 / 2g."""
    return k_total * carga_velocidad(q_m3s, d_m)


#: Longitud equivalente, en metros de tubería, que añade la conexión de un
#: emisor al lateral (Montalvo). Es lo que estorba el emisor dentro del tubo.
#:
#: A separaciones grandes es un detalle; a las de una cinta manda sobre todo lo
#: demás. Con emisores cada 10 cm y 0.10 m equivalentes por emisor, el lateral
#: se comporta como si midiera el DOBLE.
LE_CONEXION_EMISOR = {
    "on_line": 0.23,     # inserción exterior
    "in_line": 0.10,     # integrado en línea
    "grande": 0.35,      # emisor de gran caudal o con portagoma
}
LE_CONEXION_POR_DEFECTO = 0.23


def longitud_equivalente_emisor(
    tipo: str = "on_line", le_m: Optional[float] = None
) -> float:
    """Metros equivalentes de un emisor. `le_m` manda: es el dato del fabricante."""
    if le_m is not None and le_m > 0:
        return float(le_m)
    return LE_CONEXION_EMISOR.get(tipo, LE_CONEXION_POR_DEFECTO)


def hf_conexion_emisor(
    q_m3s: float,
    d_m: float,
    tipo: str = "on_line",
    metodo: MetodoPerdida = "HW",
    c_hw: float = 150.0,
    rug_mm: float = 0.0015,
    le_m: Optional[float] = None,
) -> float:
    """Pérdida de la conexión del emisor, como longitud equivalente de tubería.

    Se calcula CON EL MISMO MÉTODO que el resto del lateral. Hasta la 0.17.3 iba
    siempre con Hazen-Williams aunque el proyecto estuviera en Darcy-Weisbach:
    en una cinta de 16 mm con emisores cada 10 cm eso daba 6.92 m donde
    Darcy-Weisbach da 7.67, un 10 % de menos, y sobre todo mezclaba dos leyes de
    fricción dentro de un mismo número, que no se sostiene.
    """
    largo = longitud_equivalente_emisor(tipo, le_m)
    return hf(q_m3s, largo, d_m, metodo, c_hw, rug_mm)


# ---------------------------------------------------------------------------
# Hasta dónde vale Hazen-Williams
# ---------------------------------------------------------------------------
#
# Hazen-Williams se ajustó con agua en tuberías de abastecimiento: régimen
# turbulento y diámetros de conducción. En un lateral de riego el Reynolds cae
# tanto que la fórmula se separa de Darcy-Weisbach, y lo hace POR DEBAJO: da
# menos pérdida de la real, que es el lado peligroso. Medido sobre una cinta de
# 13.8 mm interiores, frente a Darcy-Weisbach con Swamee-Jain:
#
#     Re 51 000 -> 1.00      Re  7 700 -> 0.83
#     Re 25 500 -> 0.95      Re  3 800 -> 0.78
#     Re 13 900 -> 0.89      Re    500 -> 0.33   (laminar)

#: Por debajo de este Reynolds, Hazen-Williams deja de ser de fiar.
RE_MIN_HW = 10_000.0

#: Y por debajo de este diámetro está fuera de su calibración original.
DIAMETRO_MIN_HW_MM = 50.0

#: Desvío que se tolera antes de avisar: 10 % de la pérdida.
DESVIO_MAX_HW = 0.10


def reynolds(q_m3s: float, d_m: float, nu: Optional[float] = None) -> float:
    """Número de Reynolds del flujo en la tubería."""
    if nu is None:
        nu = _nu_proyecto
    if d_m <= 0 or nu <= 0:
        return 0.0
    return velocidad(q_m3s, d_m) * d_m / nu


def desvio_hazen_williams(
    q_m3s: float, d_m: float, c_hw: float = 150.0, rug_mm: float = 0.0015
) -> float:
    """Cuánto se separa Hazen-Williams de Darcy-Weisbach, en tanto por uno.

    Positivo = Hazen-Williams da MÁS pérdida (conservador); negativo = da menos,
    que es el caso de los laterales y el que hay que avisar. No depende de la
    longitud: las dos fórmulas son lineales en L.
    """
    dw = hf_darcy_weisbach(q_m3s, 1.0, d_m, rug_mm)
    if dw <= 0:
        return 0.0
    return hf_hazen_williams(q_m3s, 1.0, d_m, c_hw) / dw - 1.0


def motivos_fuera_de_rango_hw(q_m3s: float, d_m: float) -> List[str]:
    """Por qué Hazen-Williams no aplica aquí. Lista vacía si sí aplica."""
    motivos: List[str] = []
    re = reynolds(q_m3s, d_m)
    if 0 < re < RE_MIN_HW:
        motivos.append(
            tr("Reynolds {re:,.0f}").format(re=re).replace(",", " ")
            + tr(", por debajo de {re_min_hw:,.0f}").format(re_min_hw=RE_MIN_HW).replace(",", " ")
        )
    if 0 < d_m * 1000.0 < DIAMETRO_MIN_HW_MM:
        motivos.append(
            tr("diámetro interior {d_m_1000_0:.1f} mm, por debajo de {diametro_min_hw_mm:g} mm").format(d_m_1000_0=d_m * 1000.0, diametro_min_hw_mm=DIAMETRO_MIN_HW_MM)
        )
    return motivos


# ---------------------------------------------------------------------------
# Salidas múltiples: factor de Christiansen
# ---------------------------------------------------------------------------


def factor_christiansen(n: int, m: float = 1.852, primera_a_mitad: bool = True) -> float:
    """Factor F de Christiansen para tuberías con N salidas equidistantes.

    m = 1.852 para Hazen-Williams. Con Darcy-Weisbach no hay un m fijo: use
    `factor_christiansen_metodo`, que lo calcula tramo a tramo como la red.

    Si `primera_a_mitad` es True se aplica la corrección de Jensen-Fratini para
    el caso, habitual en riego, en que la primera salida está a Se/2 del origen:

        F' = (2*N*F - 1) / (2*N - 1)
    """
    if n <= 0:
        return 1.0
    if n == 1:
        return 1.0
    f = 1.0 / (m + 1.0) + 1.0 / (2.0 * n) + math.sqrt(m - 1.0) / (6.0 * n**2)
    if primera_a_mitad:
        f = (2.0 * n * f - 1.0) / (2.0 * n - 1.0)
    return f


def hf_multiple_salidas(
    q_total_m3s: float,
    l_m: float,
    d_m: float,
    n_salidas: int,
    metodo: MetodoPerdida = "HW",
    c_hw: float = 150.0,
    rug_mm: float = 0.0015,
    primera_a_mitad: bool = True,
) -> float:
    """Pérdida de carga en un lateral/portalateral con N salidas equidistantes.

    Es el cálculo rápido de predimensionamiento: hf_total * F. El cálculo fino,
    tramo a tramo, lo hace el solver.
    """
    h = hf(q_total_m3s, l_m, d_m, metodo, c_hw, rug_mm)
    return h * factor_christiansen_metodo(n_salidas, l_m, q_total_m3s, d_m, metodo,
                                          c_hw, rug_mm, primera_a_mitad)


def factor_christiansen_metodo(n: int, l_m: float, q_total_m3s: float, d_m: float,
                               metodo: MetodoPerdida = "HW", c_hw: float = 150.0,
                               rug_mm: float = 0.0015, primera_a_mitad: bool = True) -> float:
    """F de Christiansen con la fórmula de pérdida del proyecto, el mismo que usa
    el cálculo de la red.

    Con Hazen-Williams es la fórmula cerrada con m = 1.852, que es exacta. Con
    Darcy-Weisbach no hay un exponente fijo (el factor de fricción cambia con el
    Reynolds a lo largo del lateral), así que se suma tramo a tramo con
    `factor_salidas_metodo`, igual que hace el lateral equivalente de la red:
    así el predimensionado y la simulación cuentan la misma pérdida.
    """
    if metodo != "DW" or n <= 1 or l_m <= 0 or q_total_m3s <= 0:
        return factor_christiansen(n, exponente_caudal(metodo), primera_a_mitad)
    s = l_m / n
    inicio = s / 2.0 if primera_a_mitad else s
    posiciones = [inicio + i * s for i in range(n)]
    return factor_salidas_metodo(posiciones, posiciones[-1], q_total_m3s, d_m, metodo,
                                 c_hw, rug_mm)


# ---------------------------------------------------------------------------
# Uniformidad
# ---------------------------------------------------------------------------


def uniformidad_caudales(caudales_lh) -> dict:
    """CU de Christiansen y DU del cuarto bajo, a partir de caudales emitidos."""
    q = sorted(float(x) for x in caudales_lh if x is not None)
    n = len(q)
    if n == 0:
        return {"cu": 0.0, "du": 0.0, "q_med": 0.0, "q_min": 0.0, "q_max": 0.0, "cv": 0.0}
    media = sum(q) / n
    if media == 0:
        return {"cu": 0.0, "du": 0.0, "q_med": 0.0, "q_min": 0.0, "q_max": 0.0, "cv": 0.0}
    cu = 100.0 * (1.0 - sum(abs(x - media) for x in q) / (n * media))
    n_cuarto = max(1, int(round(n / 4.0)))
    q_cuarto = sum(q[:n_cuarto]) / n_cuarto
    du = 100.0 * q_cuarto / media
    var = sum((x - media) ** 2 for x in q) / n
    cv = math.sqrt(var) / media
    return {
        "cu": cu,
        "du": du,
        "q_med": media,
        "q_min": q[0],
        "q_max": q[-1],
        "cv": cv,
    }


def variacion_caudal(q_max_lh: float, q_min_lh: float) -> float:
    """qvar = (qmax - qmin)/qmax * 100. Criterio ASAE: aceptable si <= 10%."""
    if q_max_lh <= 0:
        return 0.0
    return 100.0 * (q_max_lh - q_min_lh) / q_max_lh


def presion_admisible_20pct(
    emisor_p_nom_mca: float,
    x: float,
    tolerancia_q: float = 0.10,
    p_min_mca: float = None,
    p_max_mca: float = None,
) -> float:
    """Variación de presión admisible en la subunidad.

    La 'regla del 20%' clásica sale de admitir 10% de variación de caudal en
    emisores con x = 0.5:  dq/q = x * dH/H  ->  dH = (dq/q)/x * H = 0.20 * H.
    Para otros exponentes se generaliza aquí.

    En un emisor autocompensante (x ~ 0) el caudal no depende de la presión
    dentro de su banda de regulación, así que lo que limita no es la variación
    de caudal sino mantenerse dentro de [p_min, p_max]: la variación admisible
    es el ancho de esa banda. Si no se conoce la banda se devuelve la presión
    nominal como valor conservador.
    """
    if x < 0.15:
        if (
            p_min_mca is not None
            and p_max_mca is not None
            and p_max_mca > p_min_mca
        ):
            return p_max_mca - p_min_mca
        return emisor_p_nom_mca
    return (tolerancia_q / x) * emisor_p_nom_mca


# ---------------------------------------------------------------------------
# Bombeo
# ---------------------------------------------------------------------------


def potencia_kw(q_m3s: float, adt_m: float, eficiencia: float = 0.70, rho: float = 1000.0) -> float:
    """Potencia en el eje de la bomba, kW."""
    if eficiencia <= 0:
        return 0.0
    return rho * G * abs(q_m3s) * adt_m / (1000.0 * eficiencia)


def potencia_hp(q_m3s: float, adt_m: float, eficiencia: float = 0.70) -> float:
    return potencia_kw(q_m3s, adt_m, eficiencia) / 0.7457


# ---------------------------------------------------------------------------
# Conversiones
# ---------------------------------------------------------------------------


def lh_a_m3s(q: float) -> float:
    return q / 3_600_000.0


def m3s_a_lh(q: float) -> float:
    return q * 3_600_000.0


def ls_a_m3s(q: float) -> float:
    return q / 1000.0


def m3s_a_ls(q: float) -> float:
    return q * 1000.0


def m3h_a_m3s(q: float) -> float:
    return q / 3600.0


def m3s_a_m3h(q: float) -> float:
    return q * 3600.0


def mca_a_bar(h: float) -> float:
    return h / 10.1972


def bar_a_mca(p: float) -> float:
    return p * 10.1972
