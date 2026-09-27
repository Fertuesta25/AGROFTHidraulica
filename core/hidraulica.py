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

G = 9.80665           # m/s2 — la gravedad de TODO el plugin, no solo de aquí
RHO = 1000.0          # kg/m3, agua a temperatura de riego
NU_AGUA_20C = 1.004e-6  # viscosidad cinemática, m2/s

MetodoPerdida = Literal["HW", "DW"]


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
    q_m3s: float, l_m: float, d_m: float, rug_mm: float = 0.0015, nu: float = NU_AGUA_20C
) -> float:
    """Pérdida de carga por fricción, Darcy-Weisbach con Swamee-Jain."""
    if q_m3s == 0 or l_m == 0 or d_m <= 0:
        return 0.0
    q = abs(q_m3s)
    a = math.pi * d_m**2 / 4.0
    v = q / a
    re = v * d_m / nu
    f = factor_friccion(re, d_m, rug_mm / 1000.0)
    return f * (l_m / d_m) * v**2 / (2.0 * G)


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


def reynolds(q_m3s: float, d_m: float, nu: float = NU_AGUA_20C) -> float:
    """Número de Reynolds del flujo en la tubería."""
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
            f"Reynolds {re:,.0f}".replace(",", " ")
            + f", por debajo de {RE_MIN_HW:,.0f}".replace(",", " ")
        )
    if 0 < d_m * 1000.0 < DIAMETRO_MIN_HW_MM:
        motivos.append(
            f"diámetro interior {d_m * 1000.0:.1f} mm, por debajo de "
            f"{DIAMETRO_MIN_HW_MM:g} mm"
        )
    return motivos


# ---------------------------------------------------------------------------
# Salidas múltiples: factor de Christiansen
# ---------------------------------------------------------------------------


def factor_christiansen(n: int, m: float = 1.852, primera_a_mitad: bool = True) -> float:
    """Factor F de Christiansen para tuberías con N salidas equidistantes.

    m = 1.852 para Hazen-Williams, 2.0 para Darcy-Weisbach.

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
    m = 2.0 if metodo == "DW" else 1.852
    h = hf(q_total_m3s, l_m, d_m, metodo, c_hw, rug_mm)
    return h * factor_christiansen(n_salidas, m, primera_a_mitad)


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
