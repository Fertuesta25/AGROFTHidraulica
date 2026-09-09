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
from typing import Literal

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


def hf_conexion_emisor(q_m3s: float, d_m: float, tipo: str = "on_line") -> float:
    """Pérdida por la conexión del emisor al lateral, expresada como longitud
    equivalente (Montalvo). Devuelve la pérdida en m para el tramo.

    tipo: "on_line" (inserción exterior), "in_line" (integrado), "grande".
    """
    le = {"on_line": 0.23, "in_line": 0.10, "grande": 0.35}.get(tipo, 0.23)
    return hf_hazen_williams(q_m3s, le, d_m)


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
