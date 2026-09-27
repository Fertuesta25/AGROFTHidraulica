"""Dimensionamiento de diámetros.

Cuatro criterios, combinables:

1. VELOCIDAD      diámetro comercial mínimo con v <= v_max
2. PRESION_20     la variación de carga en la subunidad no supera el límite que
                  admite el emisor (la clásica "regla del 20%", generalizada al
                  exponente x real del emisor)
3. ECONOMICO      mínimo costo anual equivalente = anualidad de la tubería +
                  energía de bombeo consumida por su pérdida de carga
4. TELESCOPICO    para portalaterales: reducción escalonada de diámetro tramo a
                  tramo, por programación dinámica con frente de Pareto, que da
                  el óptimo exacto de costo bajo un presupuesto de carga

Puro Python.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import hidraulica as hyd
from .catalogo import CatalogoTuberias, Emisor, Tuberia
from .red import ParametrosProyecto, Red, TipoNodo


# ---------------------------------------------------------------------------
# 1. Velocidad admisible
# ---------------------------------------------------------------------------


def por_velocidad(
    q_m3s: float,
    catalogo: CatalogoTuberias,
    v_max: float = 1.8,
    material: Optional[str] = None,
    pn_bar: Optional[float] = None,
) -> Optional[Tuberia]:
    """Diámetro comercial más pequeño que cumple v <= v_max."""
    return catalogo.menor_que_cumpla_velocidad(q_m3s, v_max, material, pn_bar)


# ---------------------------------------------------------------------------
# 2. Variación de presión admisible
# ---------------------------------------------------------------------------


@dataclass
class ResultadoLateral:
    """Verificación hidráulica de un lateral con N emisores equidistantes."""

    tuberia: Optional[Tuberia]
    n_emisores: int
    longitud: float
    q_total_m3s: float
    hf: float                 # pérdida por fricción con factor de Christiansen
    dz: float                 # desnivel (positivo si sube)
    dh_total: float           # variación de carga a lo largo del lateral
    dh_admisible: float
    cumple: bool
    presion_entrada: float    # carga necesaria en el inicio del lateral
    presion_min: float
    presion_max: float
    qvar_pct: float
    mensajes: List[str] = field(default_factory=list)


def aviso_metodo_perdida(
    q_m3s: float, tuberia: Tuberia, metodo: str = "HW"
) -> str:
    """Aviso si Hazen-Williams se queda fuera de rango en esta tubería.

    Devuelve cadena vacía cuando no hay nada que decir: con Darcy-Weisbach, o
    cuando el desvío entre las dos fórmulas es pequeño.

    Importa el SIGNO. En un lateral, Hazen-Williams no se queda corta por poco:
    se queda corta, y una pérdida subestimada es una presión de entrada
    subestimada, o sea un diseño que en campo no llega.
    """
    if (metodo or "HW").upper() != "HW" or tuberia is None or q_m3s <= 0:
        return ""
    desvio = hyd.desvio_hazen_williams(q_m3s, tuberia.di_m, tuberia.c_hw, tuberia.rug_mm)
    if abs(desvio) <= hyd.DESVIO_MAX_HW:
        return ""
    motivos = hyd.motivos_fuera_de_rango_hw(q_m3s, tuberia.di_m)
    porque = f" ({'; '.join(motivos)})" if motivos else ""
    lado = "MENOS" if desvio < 0 else "más"
    return (
        f"Hazen-Williams se queda fuera de su rango en esta tubería{porque}: da un "
        f"{abs(desvio) * 100:.0f}% {lado} de pérdida que Darcy-Weisbach. "
        + (
            "Subestimar la pérdida en un lateral es subestimar la presión de "
            "entrada. Cambie el método a Darcy-Weisbach en el panel."
            if desvio < 0
            else "Cambie el método a Darcy-Weisbach en el panel."
        )
    )


def verificar_lateral(
    emisor: Emisor,
    n_emisores: int,
    separacion: float,
    tuberia: Tuberia,
    pendiente_pct: float = 0.0,
    parametros: Optional[ParametrosProyecto] = None,
    conexion: str = "on_line",
) -> ResultadoLateral:
    """Comprueba un lateral con el método de Christiansen.

    `pendiente_pct` positivo = el lateral sube en el sentido del flujo.
    """
    p = parametros or ParametrosProyecto()
    longitud = n_emisores * separacion
    q_total = emisor.q_nom_m3s * n_emisores
    m = 2.0 if p.metodo_perdida == "DW" else 1.852

    hf_lineal = hyd.hf(
        q_total, longitud, tuberia.di_m, p.metodo_perdida, tuberia.c_hw, tuberia.rug_mm
    )
    # conexión de los emisores: longitud equivalente por emisor, con el MISMO
    # método de pérdida que el tramo recto. Mezclar los dos no se sostiene, y a
    # las separaciones de una cinta esta parte pesa tanto como la otra.
    hf_conex = (
        hyd.hf_conexion_emisor(
            q_total,
            tuberia.di_m,
            conexion,
            p.metodo_perdida,
            tuberia.c_hw,
            tuberia.rug_mm,
        )
        * n_emisores
    )
    f = hyd.factor_christiansen(n_emisores, m, primera_a_mitad=True)
    hf_total = (hf_lineal + hf_conex) * f

    dz = longitud * pendiente_pct / 100.0
    dh_total = hf_total + dz
    dh_adm = hyd.presion_admisible_20pct(
        emisor.p_nom_mca,
        emisor.x,
        p.tolerancia_caudal,
        emisor.p_min_mca,
        emisor.p_max_mca,
    )

    # Presión de entrada para que el emisor medio dé el caudal nominal
    # (regla práctica: la presión media se da a ~0.4 L desde el origen)
    presion_entrada = emisor.p_nom_mca + 0.75 * hf_total + 0.5 * dz
    presion_max = presion_entrada
    presion_min = presion_entrada - dh_total

    q_max = emisor.caudal_lh(max(presion_max, 0.0))
    q_min = emisor.caudal_lh(max(presion_min, 0.0))
    qvar = hyd.variacion_caudal(q_max, q_min)

    mensajes: List[str] = []
    cumple = dh_total <= dh_adm
    if not cumple:
        mensajes.append(
            f"Variación de carga {dh_total:.2f} m supera la admisible "
            f"{dh_adm:.2f} m ({100 * dh_total / dh_adm - 100:.0f}% por encima)."
        )
    v = tuberia.velocidad(q_total)
    if v > p.v_max:
        mensajes.append(f"Velocidad {v:.2f} m/s supera el máximo {p.v_max:.2f} m/s.")
    if presion_min < emisor.p_min_mca:
        mensajes.append(
            f"Presión mínima {presion_min:.1f} m por debajo del mínimo del emisor "
            f"({emisor.p_min_mca:.1f} m)."
        )
    aviso = aviso_metodo_perdida(q_total, tuberia, p.metodo_perdida)
    if aviso:
        mensajes.append(aviso)

    return ResultadoLateral(
        tuberia=tuberia,
        n_emisores=n_emisores,
        longitud=longitud,
        q_total_m3s=q_total,
        hf=hf_total,
        dz=dz,
        dh_total=dh_total,
        dh_admisible=dh_adm,
        cumple=cumple,
        presion_entrada=presion_entrada,
        presion_min=presion_min,
        presion_max=presion_max,
        qvar_pct=qvar,
        mensajes=mensajes,
    )


def dimensionar_lateral(
    emisor: Emisor,
    n_emisores: int,
    separacion: float,
    catalogo: CatalogoTuberias,
    pendiente_pct: float = 0.0,
    parametros: Optional[ParametrosProyecto] = None,
    material: str = "PE riego",
    conexion: str = "on_line",
    pn_bar: Optional[float] = None,
) -> ResultadoLateral:
    """Menor diámetro del catálogo que cumple velocidad y variación de presión."""
    p = parametros or ParametrosProyecto()
    candidatas = catalogo.filtrar(material, pn_bar) or catalogo.ordenado()
    ultimo: Optional[ResultadoLateral] = None
    for tub in candidatas:
        r = verificar_lateral(emisor, n_emisores, separacion, tub, pendiente_pct, p, conexion)
        ultimo = r
        if r.cumple and tub.velocidad(r.q_total_m3s) <= p.v_max:
            return r
    if ultimo is None:
        return ResultadoLateral(
            None, n_emisores, n_emisores * separacion, 0, 0, 0, 0, 0, False, 0, 0, 0, 0,
            ["El catálogo no tiene diámetros del material solicitado."],
        )
    ultimo.mensajes.insert(
        0,
        "Ningún diámetro del catálogo cumple. Reduzca el número de emisores por "
        "lateral, alimente por el centro o suba de material.",
    )
    return ultimo


def longitud_maxima_lateral(
    emisor: Emisor,
    separacion: float,
    tuberia: Tuberia,
    pendiente_pct: float = 0.0,
    parametros: Optional[ParametrosProyecto] = None,
    n_max: int = 2000,
) -> Tuple[int, float]:
    """Número máximo de emisores (y longitud) que admite un lateral dado.

    Búsqueda binaria sobre N: la pérdida crece monótonamente con N.
    """
    p = parametros or ParametrosProyecto()
    lo, hi = 1, n_max
    if not verificar_lateral(emisor, 1, separacion, tuberia, pendiente_pct, p).cumple:
        return 0, 0.0
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if verificar_lateral(emisor, mid, separacion, tuberia, pendiente_pct, p).cumple:
            lo = mid
        else:
            hi = mid - 1
    return lo, lo * separacion


# ---------------------------------------------------------------------------
# 3. Diámetro económico
# ---------------------------------------------------------------------------


def factor_recuperacion_capital(tasa: float, anios: int) -> float:
    """CRF = i(1+i)^n / ((1+i)^n - 1)."""
    if tasa <= 0:
        return 1.0 / max(anios, 1)
    f = (1.0 + tasa) ** anios
    return tasa * f / (f - 1.0)


@dataclass
class OpcionEconomica:
    tuberia: Tuberia
    costo_inversion: float
    costo_anual_tuberia: float
    hf: float
    energia_kwh_anio: float
    costo_anual_energia: float
    costo_anual_total: float
    velocidad: float


def por_diametro_economico(
    q_m3s: float,
    longitud: float,
    catalogo: CatalogoTuberias,
    parametros: ParametrosProyecto,
    material: Optional[str] = None,
    pn_bar: Optional[float] = None,
) -> Tuple[Optional[Tuberia], List[OpcionEconomica]]:
    """Diámetro de mínimo costo anual equivalente.

    costo_anual = CRF * (costo_m * L)  +  tarifa * kWh_anio_por_la_perdida

    Requiere costos cargados en el catálogo. Si están en cero, devuelve None y
    el criterio no es aplicable.
    """
    candidatas = catalogo.filtrar(material, pn_bar)
    if not any(t.costo > 0 for t in candidatas):
        return None, []

    crf = factor_recuperacion_capital(parametros.tasa_interes, parametros.vida_util_anios)
    horas = parametros.horas_riego_dia * parametros.dias_riego_anio
    eff = max(parametros.eficiencia_bomba * parametros.eficiencia_motor, 1e-6)

    opciones: List[OpcionEconomica] = []
    for t in candidatas:
        v = t.velocidad(q_m3s)
        if v > parametros.v_max:
            continue
        h = hyd.hf(q_m3s, longitud, t.di_m, parametros.metodo_perdida, t.c_hw, t.rug_mm)
        inv = t.costo * longitud
        kw = 1000.0 * hyd.G * q_m3s * h / (1000.0 * eff)
        kwh = kw * horas
        opciones.append(
            OpcionEconomica(
                tuberia=t,
                costo_inversion=inv,
                costo_anual_tuberia=crf * inv,
                hf=h,
                energia_kwh_anio=kwh,
                costo_anual_energia=kwh * parametros.tarifa_energia,
                costo_anual_total=crf * inv + kwh * parametros.tarifa_energia,
                velocidad=v,
            )
        )

    if not opciones:
        return None, []
    opciones.sort(key=lambda o: o.costo_anual_total)
    return opciones[0].tuberia, opciones


# ---------------------------------------------------------------------------
# 4. Portalateral telescópico
# ---------------------------------------------------------------------------


@dataclass
class SegmentoPortalateral:
    """Un tramo del portalateral entre dos salidas consecutivas."""

    id: str
    longitud: float
    caudal_m3s: float
    dz: float = 0.0        # desnivel en el sentido del flujo (+ sube)


@dataclass
class ResultadoTelescopico:
    ok: bool
    asignacion: List[Tuple[SegmentoPortalateral, Tuberia]]
    hf_total: float
    dz_total: float
    dh_total: float
    dh_admisible: float
    costo: float
    n_diametros: int
    mensajes: List[str] = field(default_factory=list)

    def tabla(self) -> List[dict]:
        filas = []
        acum_hf = 0.0
        for seg, tub in self.asignacion:
            acum_hf += _hf_seg(seg, tub)
            filas.append(
                {
                    "tramo": seg.id,
                    "longitud": seg.longitud,
                    "caudal_ls": seg.caudal_m3s * 1000.0,
                    "diametro": tub.etiqueta(),
                    "di_mm": tub.di_mm,
                    "v": tub.velocidad(seg.caudal_m3s),
                    "hf": _hf_seg(seg, tub),
                    "hf_acum": acum_hf,
                    "costo": tub.costo * seg.longitud,
                }
            )
        return filas


def _hf_seg(seg: SegmentoPortalateral, tub: Tuberia, metodo: str = "HW") -> float:
    return hyd.hf(seg.caudal_m3s, seg.longitud, tub.di_m, metodo, tub.c_hw, tub.rug_mm)


def dimensionar_portalateral(
    segmentos: Sequence[SegmentoPortalateral],
    catalogo: CatalogoTuberias,
    dh_admisible: float,
    parametros: Optional[ParametrosProyecto] = None,
    material: Optional[str] = "PVC",
    telescopico: bool = True,
    max_diametros: int = 3,
    max_frente: int = 1200,
    pn_bar: Optional[float] = None,
) -> ResultadoTelescopico:
    """Asigna diámetros al portalateral.

    Con `telescopico=False` busca el menor diámetro único que cumple todo.
    Con `telescopico=True` resuelve por programación dinámica: estado = índice
    de diámetro del segmento, y en cada estado se conserva el frente de Pareto
    de pares (pérdida acumulada, costo acumulado). Como el costo es aditivo y
    la restricción de carga es un único recurso aditivo, el frente de Pareto da
    el óptimo exacto, no una heurística.

    Restricciones aplicadas:
      - velocidad <= v_max en cada segmento
      - diámetro no creciente en el sentido del flujo
      - suma de pérdidas + desnivel <= dh_admisible
      - a lo sumo `max_diametros` diámetros distintos
    """
    p = parametros or ParametrosProyecto()
    segs = list(segmentos)
    if not segs:
        return ResultadoTelescopico(False, [], 0, 0, 0, dh_admisible, 0, 0, ["Sin segmentos."])

    dz_total = sum(s.dz for s in segs)
    presupuesto = dh_admisible - dz_total
    candidatas = catalogo.filtrar(material, pn_bar)
    if not candidatas:
        return ResultadoTelescopico(
            False, [], 0, dz_total, dz_total, dh_admisible, 0, 0,
            ["El catálogo no tiene diámetros del material solicitado."],
        )

    hay_costos = any(t.costo > 0 for t in candidatas)

    def costo_seg(seg: SegmentoPortalateral, tub: Tuberia) -> float:
        # sin costos cargados se minimiza el volumen de material como sustituto
        return tub.costo * seg.longitud if hay_costos else (tub.di_mm**2) * seg.longitud

    # ---- diámetro único ---------------------------------------------------
    if not telescopico:
        for tub in candidatas:
            if any(tub.velocidad(s.caudal_m3s) > p.v_max for s in segs):
                continue
            hf_t = sum(_hf_seg(s, tub, p.metodo_perdida) for s in segs)
            if hf_t + dz_total <= dh_admisible:
                asign = [(s, tub) for s in segs]
                return ResultadoTelescopico(
                    True, asign, hf_t, dz_total, hf_t + dz_total, dh_admisible,
                    sum(costo_seg(s, tub) for s in segs) if hay_costos else 0.0, 1,
                )
        return ResultadoTelescopico(
            False, [], 0, dz_total, 0, dh_admisible, 0, 0,
            ["Ningún diámetro único del catálogo cumple; pruebe la opción telescópica."]
            + _diagnostico_infactible(segs, candidatas, dh_admisible, dz_total, p),
        )

    if presupuesto <= 0:
        return ResultadoTelescopico(
            False, [], 0, dz_total, dz_total, dh_admisible, 0, 0,
            [
                f"El portalateral sube {dz_total:.2f} m y la carga admisible es de "
                f"{dh_admisible:.2f} m: el desnivel por sí solo ya la consume, sin "
                "contar la pérdida por fricción.",
                "Trace el portalateral siguiendo la curva de nivel (los laterales "
                "son los que deben ir a favor de la pendiente), aliméntelo desde el "
                "punto más alto, o instale un regulador de presión por subunidad y "
                "suba la carga admisible.",
            ],
        )

    # ---- programación dinámica con frente de Pareto -----------------------
    # etiqueta: (hf_acum, costo_acum, idx_diam, n_dist, backpointer)
    n_seg = len(segs)
    n_dia = len(candidatas)

    # frente[i][j] = lista de etiquetas no dominadas al fijar el diámetro j en el segmento i
    frente: List[List[List[Tuple[float, float, int, Tuple]]]] = [
        [[] for _ in range(n_dia)] for _ in range(n_seg)
    ]

    for j, tub in enumerate(candidatas):
        s = segs[0]
        if tub.velocidad(s.caudal_m3s) > p.v_max:
            continue
        h = _hf_seg(s, tub, p.metodo_perdida)
        if h > presupuesto:
            continue
        frente[0][j].append((h, costo_seg(s, tub), 1, (None, None)))

    for i in range(1, n_seg):
        s = segs[i]
        for j, tub in enumerate(candidatas):
            if tub.velocidad(s.caudal_m3s) > p.v_max:
                continue
            h_j = _hf_seg(s, tub, p.metodo_perdida)
            c_j = costo_seg(s, tub)
            bruto: List[Tuple[float, float, int, Tuple]] = []
            for jp in range(j, n_dia):          # no creciente: jp >= j
                for k, (h_ac, c_ac, ndist, _bp) in enumerate(frente[i - 1][jp]):
                    nuevo_h = h_ac + h_j
                    if nuevo_h > presupuesto:
                        continue
                    nuevo_n = ndist + (1 if jp != j else 0)
                    if nuevo_n > max_diametros:
                        continue
                    bruto.append((nuevo_h, c_ac + c_j, nuevo_n, (jp, k)))
            frente[i][j] = _pareto(bruto, max_frente)

    # ---- recuperar la mejor solución --------------------------------------
    mejor = None
    mejor_j = mejor_k = -1
    for j in range(n_dia):
        for k, et in enumerate(frente[n_seg - 1][j]):
            if mejor is None or et[1] < mejor[1]:
                mejor, mejor_j, mejor_k = et, j, k

    if mejor is None:
        return ResultadoTelescopico(
            False, [], 0, dz_total, 0, dh_admisible, 0, 0,
            _diagnostico_infactible(segs, candidatas, dh_admisible, dz_total, p),
        )

    indices: List[int] = [0] * n_seg
    j, k = mejor_j, mejor_k
    for i in range(n_seg - 1, -1, -1):
        indices[i] = j
        _h, _c, _n, (jp, kp) = frente[i][j][k]
        if jp is None:
            break
        j, k = jp, kp

    asignacion = [(segs[i], candidatas[indices[i]]) for i in range(n_seg)]
    hf_total = sum(_hf_seg(s, t, p.metodo_perdida) for s, t in asignacion)
    costo = sum(t.costo * s.longitud for s, t in asignacion)
    n_dist = len({id(t) for _s, t in asignacion})

    mensajes: List[str] = []
    if not hay_costos:
        mensajes.append(
            "El catálogo no tiene costos cargados: se minimizó el material "
            "(D^2 * L) en lugar del costo. Cargue precios para optimizar en dinero."
        )

    return ResultadoTelescopico(
        ok=True,
        asignacion=asignacion,
        hf_total=hf_total,
        dz_total=dz_total,
        dh_total=hf_total + dz_total,
        dh_admisible=dh_admisible,
        costo=costo,
        n_diametros=n_dist,
        mensajes=mensajes,
    )


def diametro_necesario_mm(q_m3s: float, v_max: float) -> float:
    """Diámetro interno mínimo para no superar v_max, en mm."""
    if q_m3s <= 0 or v_max <= 0:
        return 0.0
    return math.sqrt(4.0 * abs(q_m3s) / (math.pi * v_max)) * 1000.0


def _diagnostico_infactible(
    segs: Sequence[SegmentoPortalateral],
    candidatas: Sequence[Tuberia],
    dh_admisible: float,
    dz_total: float,
    p: ParametrosProyecto,
) -> List[str]:
    """Explica cuál es la restricción que bloquea, con números y salidas.

    Sin esto el usuario solo lee «no hay combinación» y no sabe si le falta
    diámetro, carga o si el problema es el desnivel.
    """
    if not candidatas or not segs:
        return ["El catálogo no tiene diámetros del material solicitado."]

    mayor = max(candidatas, key=lambda t: t.di_mm)
    q_cabecera = max(s.caudal_m3s for s in segs)

    # ¿la velocidad es el cuello de botella?
    sin_diametro = [s for s in segs if mayor.velocidad(s.caudal_m3s) > p.v_max]
    if sin_diametro:
        q = max(s.caudal_m3s for s in sin_diametro)
        d_nec = diametro_necesario_mm(q, p.v_max)
        d_mitad = diametro_necesario_mm(q / 2.0, p.v_max)
        return [
            f"Falta diámetro, no carga: el caudal de {q * 1000:.1f} L/s "
            f"({q * 3600:.1f} m3/h) necesita un diámetro interno de al menos "
            f"{d_nec:.0f} mm para no pasar de {p.v_max:.2f} m/s, y el mayor del "
            f"catálogo ({mayor.etiqueta()}) tiene {mayor.di_mm:.1f} mm "
            f"(v = {mayor.velocidad(q):.2f} m/s).",
            "Opciones, de más a menos recomendable: "
            f"(1) alimentar el portalateral por el centro, con lo que cada mitad "
            f"lleva {q / 2 * 1000:.1f} L/s y bastarían {d_mitad:.0f} mm de diámetro "
            f"interno; (2) dividir el riego en turnos o sectores, que reduce el "
            f"caudal simultáneo en proporción; (3) acortar el portalateral o "
            f"reducir el largo de los laterales; (4) ampliar el catálogo de "
            f"tuberías con diámetros mayores (Proyecto → Exportar, edite el JSON "
            f"y vuelva a cargarlo); (5) subir la velocidad máxima admisible si su "
            f"norma lo permite.",
        ]

    # la velocidad se cumple: entonces es la carga
    hf_min = sum(_hf_seg(s, mayor, p.metodo_perdida) for s in segs)
    total = hf_min + dz_total
    largo = sum(s.longitud for s in segs)
    mensajes = [
        f"Ni con el mayor diámetro del catálogo ({mayor.etiqueta()}) se cumple: "
        f"pérdida {hf_min:.2f} m + desnivel {dz_total:+.2f} m = {total:.2f} m, "
        f"frente a {dh_admisible:.2f} m admisibles en {largo:.0f} m de "
        f"portalateral y {q_cabecera * 1000:.1f} L/s en la cabecera."
    ]
    if dz_total > 0.5 * dh_admisible:
        mensajes.append(
            f"El desnivel se lleva {100 * dz_total / dh_admisible:.0f}% de la carga "
            "admisible: trace el portalateral siguiendo la curva de nivel, o "
            "aliméntelo desde el punto alto."
        )
    else:
        mensajes.append(
            "Acorte el portalateral, aliméntelo por el centro (parte en dos la "
            "longitud y el caudal), o suba la carga admisible si va a instalar un "
            "regulador de presión en la entrada de cada subunidad."
        )
    return mensajes


def _pareto(
    etiquetas: List[Tuple[float, float, int, Tuple]], max_frente: int
) -> List[Tuple[float, float, int, Tuple]]:
    """Conserva solo las etiquetas no dominadas en (hf, costo), a igual n_dist.

    Si el frente no cabe en `max_frente`, se **ralea repartido** en vez de
    cortarlo por la cola. La diferencia no es de matiz. Las etiquetas van
    ordenadas por pérdida creciente, así que la cabeza del frente son las
    soluciones de menos pérdida —las de tubería más gorda y más cara— y la cola
    son las baratas. Cortando por la cola, un frente que se desborda se queda
    justo con el extremo contrario al que busca un optimizador de costo.

    Con el catálogo de dos clases de PVC el frente nunca llegaba a desbordarse
    y no se notaba. Al pasar a las cuatro series de la ISO 4422 sí, y el
    portalateral telescópico salía **más caro que el de diámetro único**, que es
    imposible: el diámetro único es un caso particular del telescópico.
    """
    if not etiquetas:
        return []
    etiquetas.sort(key=lambda e: (e[0], e[1]))
    salida: List[Tuple[float, float, int, Tuple]] = []
    mejor_costo_por_n: Dict[int, float] = {}
    for et in etiquetas:
        h, c, n, bp = et
        dominada = False
        for n_prev, c_prev in mejor_costo_por_n.items():
            if n_prev <= n and c_prev <= c:
                dominada = True
                break
        if dominada:
            continue
        mejor_costo_por_n[n] = c
        salida.append(et)
    if len(salida) <= max_frente:
        return salida
    return _ralear(salida, max_frente)


def _ralear(frente: List[Tuple], cuantas: int) -> List[Tuple]:
    """Submuestrea el frente conservando los dos extremos y el reparto.

    Los extremos importan: uno es la solución de mínima pérdida y el otro la de
    mínimo costo, y son las dos que el optimizador puede necesitar.
    """
    if cuantas <= 2 or len(frente) <= cuantas:
        return frente[:cuantas]
    ultimo = len(frente) - 1
    paso = ultimo / (cuantas - 1)
    indices = sorted({int(round(i * paso)) for i in range(cuantas)})
    return [frente[i] for i in indices]


# ---------------------------------------------------------------------------
# Caudales de diseño sobre la red completa
# ---------------------------------------------------------------------------


def caudales_de_diseno(red: Red) -> Dict[str, float]:
    """Caudal acumulado en cada tramo con los caudales nominales de los emisores.

    Recorre el árbol desde cada fuente. Para redes malladas devuelve solo lo que
    alcanza por el árbol de expansión, y hay que usar EPANET.
    """
    adj = red.adyacencia()
    caudal: Dict[str, float] = {}
    for fuente in red.fuentes():
        padre: Dict[str, Optional[str]] = {fuente.id: None}
        tramo_padre: Dict[str, Optional[str]] = {fuente.id: None}
        orden: List[str] = []
        cola = deque([fuente.id])
        vistos_tramo = set()
        while cola:
            nid = cola.popleft()
            orden.append(nid)
            for tid, vec in adj.get(nid, []):
                if tid in vistos_tramo or vec in padre:
                    continue
                vistos_tramo.add(tid)
                padre[vec] = nid
                tramo_padre[vec] = tid
                cola.append(vec)

        acum: Dict[str, float] = {}
        for nid in orden:
            n = red.nodos[nid]
            if n.tipo == TipoNodo.EMISOR and n.emisor is not None:
                acum[nid] = n.emisor.q_nom_m3s
            else:
                acum[nid] = n.demanda_m3s
        for nid in reversed(orden):
            pid = padre.get(nid)
            if pid is None:
                continue
            acum[pid] += acum[nid]
            tid = tramo_padre[nid]
            if tid:
                caudal[tid] = acum[nid]
    return caudal


def dimensionar_red_por_velocidad(
    red: Red,
    catalogo: CatalogoTuberias,
    material_por_tipo: Optional[Dict[str, str]] = None,
) -> List[str]:
    """Asigna a cada tramo el menor diámetro que cumple v <= v_max.

    Es el predimensionamiento: deja la red lista para simular, y después se
    afina con el criterio de presión o el económico.
    """
    material_por_tipo = material_por_tipo or {"lateral": "PE", "portalateral": "PVC"}
    p = red.parametros
    caudal = caudales_de_diseno(red)
    avisos: List[str] = []
    for tid, t in red.tramos.items():
        if t.es_bomba:
            continue                       # una bomba no tiene diámetro que elegir
        q = caudal.get(tid)
        if q is None:
            avisos.append(f"Tramo {t.id}: no se pudo determinar el caudal (¿desconectado?).")
            continue
        if q <= 0:
            avisos.append(f"Tramo {t.id}: caudal nulo, no alimenta ningún emisor.")
            continue
        mat = material_por_tipo.get(t.tipo.value)
        tub = por_velocidad(q, catalogo, p.v_max, mat)
        if tub is None:
            tub = por_velocidad(q, catalogo, p.v_max, None)
        if tub is None:
            avisos.append(
                f"Tramo {t.id}: ningún diámetro del catálogo cumple v <= {p.v_max} m/s "
                f"para {q * 1000:.2f} L/s."
            )
            continue
        t.tuberia = tub
        t.caudal_m3s = q
        t.velocidad = tub.velocidad(q)
    return avisos
