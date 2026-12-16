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
from .i18n import tr
from .i18n import tr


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
    lado = tr("MENOS") if desvio < 0 else tr("más")
    return (
        tr("Hazen-Williams se queda fuera de su rango en esta tubería{porque}: da un {abs_desvio_100:.0f}% {lado} de pérdida que Darcy-Weisbach. ").format(porque=porque, abs_desvio_100=abs(desvio) * 100, lado=lado)
        + (
            tr("Subestimar la pérdida en un lateral es subestimar la presión de "
            "entrada. Cambie el método a Darcy-Weisbach en el panel.")
            if desvio < 0
            else tr("Cambie el método a Darcy-Weisbach en el panel.")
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
    reparto_lateral: Optional[float] = None,
) -> ResultadoLateral:
    """Comprueba un lateral con el método de Christiansen.

    `pendiente_pct` positivo = el lateral sube en el sentido del flujo.

    Al lateral le toca solo su parte de la variación admisible de la
    subunidad (`reparto_lateral`, el 55 % por defecto); el resto es del
    portalateral. Hasta la 0.29 el lateral se comparaba con la admisible
    entera mientras el portalateral recibía el 45 %, así que entre los dos
    podían gastar el 145 % de lo permitido.
    """
    p = parametros or ParametrosProyecto()
    longitud = n_emisores * separacion
    q_total = emisor.q_nom_m3s * n_emisores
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
    # el mismo F que el lateral equivalente de la red: cerrado con
    # Hazen-Williams, tramo a tramo con Darcy-Weisbach
    f = hyd.factor_christiansen_metodo(n_emisores, longitud, q_total, tuberia.di_m,
                                       p.metodo_perdida, tuberia.c_hw, tuberia.rug_mm,
                                       primera_a_mitad=True)
    hf_total = (hf_lineal + hf_conex) * f

    dz = longitud * pendiente_pct / 100.0
    dh_total = hf_total + dz
    reparto = reparto_lateral if reparto_lateral is not None else getattr(
        p, "reparto_lateral", 0.55)
    reparto = min(1.0, max(0.05, reparto or 0.55))
    dh_adm = reparto * hyd.presion_admisible_20pct(
        emisor.p_nom_mca,
        emisor.exponente_local(),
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
            tr("Variación de carga {dh_total:.2f} m supera la admisible del lateral, {dh_adm:.2f} m (el {reparto:.0%} de la de la subunidad; {x100_dh_total_dh_ad:.0f}% por encima).").format(dh_total=dh_total, dh_adm=dh_adm, reparto=reparto, x100_dh_total_dh_ad=100 * dh_total / dh_adm - 100)
        )
    v = tuberia.velocidad(q_total)
    if v > p.v_max:
        mensajes.append(tr("Velocidad {v:.2f} m/s supera el máximo {p_v_max:.2f} m/s.").format(v=v, p_v_max=p.v_max))
    if presion_min < emisor.p_min_mca:
        mensajes.append(
            tr("Presión mínima {presion_min:.1f} m por debajo del mínimo del emisor ({emisor_p_min_mca:.1f} m).").format(presion_min=presion_min, emisor_p_min_mca=emisor.p_min_mca)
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
            [tr("El catálogo no tiene diámetros del material solicitado.")],
        )
    ultimo.mensajes.insert(
        0,
        tr("Ningún diámetro del catálogo cumple. Reduzca el número de emisores por "
        "lateral, alimente por el centro o suba de material."),
    )
    return ultimo


def longitud_maxima_lateral(
    emisor: Emisor,
    separacion: float,
    tuberia: Tuberia,
    pendiente_pct: float = 0.0,
    parametros: Optional[ParametrosProyecto] = None,
    n_max: int = 2000,
    reparto_lateral: Optional[float] = None,
) -> Tuple[int, float]:
    """Número máximo de emisores (y longitud) que admite un lateral dado.

    Búsqueda binaria sobre N: la pérdida crece monótonamente con N.
    """
    p = parametros or ParametrosProyecto()
    lo, hi = 1, n_max

    def cumple(n):
        return verificar_lateral(emisor, n, separacion, tuberia, pendiente_pct, p,
                                 reparto_lateral=reparto_lateral).cumple

    if not cumple(1):
        return 0, 0.0
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if cumple(mid):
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
    max_frente: int = 400,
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
            [tr("El catálogo no tiene diámetros del material solicitado.")],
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
            [tr("Ningún diámetro único del catálogo cumple; pruebe la opción telescópica.")]
            + _diagnostico_infactible(segs, candidatas, dh_admisible, dz_total, p),
        )

    if presupuesto <= 0:
        return ResultadoTelescopico(
            False, [], 0, dz_total, dz_total, dh_admisible, 0, 0,
            [
                tr("El portalateral sube {dz_total:.2f} m y la carga admisible es de {dh_admisible:.2f} m: el desnivel por sí solo ya la consume, sin contar la pérdida por fricción.").format(dz_total=dz_total, dh_admisible=dh_admisible),
                tr("Trace el portalateral siguiendo la curva de nivel (los laterales "
                "son los que deben ir a favor de la pendiente), aliméntelo desde el "
                "punto más alto, o instale un regulador de presión por subunidad y "
                "suba la carga admisible."),
            ],
        )

    # ---- programación dinámica con frente de Pareto -----------------------
    # etiqueta: (hf_acum, costo_acum, idx_diam, n_dist, backpointer)
    n_seg = len(segs)
    n_dia = len(candidatas)

    # pérdidas y costos de cada segmento con cada diámetro, una sola vez; None
    # donde el diámetro no cumple la velocidad
    hf_ij: List[List[Optional[float]]] = []
    c_ij: List[List[Optional[float]]] = []
    for s in segs:
        fila_h, fila_c = [], []
        for tub in candidatas:
            if tub.velocidad(s.caudal_m3s) > p.v_max:
                fila_h.append(None)
                fila_c.append(None)
            else:
                fila_h.append(_hf_seg(s, tub, p.metodo_perdida))
                fila_c.append(costo_seg(s, tub))
        hf_ij.append(fila_h)
        c_ij.append(fila_c)

    # Cotas de lo que falta por recorrer, para podar. Sin ellas, con salidas
    # cada 2 m (60 segmentos) el frente crecía hasta cientos de etiquetas por
    # estado y el portalateral tardaba casi un minuto en dibujarse. Una etiqueta
    # que ni con el mejor diámetro en todo lo que queda cabe en la carga, o que
    # ni con el más barato baja del mejor diseño ya conocido, no puede acabar
    # en la solución: quitarla no cambia el óptimo.
    h_resto = [0.0] * (n_seg + 1)
    c_resto = [0.0] * (n_seg + 1)
    for i in range(n_seg - 1, -1, -1):
        hs = [h for h in hf_ij[i] if h is not None]
        cs = [c for c in c_ij[i] if c is not None]
        h_resto[i] = h_resto[i + 1] + (min(hs) if hs else float("inf"))
        c_resto[i] = c_resto[i + 1] + (min(cs) if cs else float("inf"))

    # el mejor diámetro único es un diseño válido: su costo es la cota superior
    cota_costo = float("inf")
    for j in range(n_dia):
        if all(hf_ij[i][j] is not None for i in range(n_seg)):
            h_tot = sum(hf_ij[i][j] for i in range(n_seg))
            if h_tot <= presupuesto:
                cota_costo = min(cota_costo, sum(c_ij[i][j] for i in range(n_seg)))
    # y una cota mucho mejor: la solución de la relajación lagrangiana, que
    # casi siempre es ya el óptimo o se le queda muy cerca. Con ella la poda
    # por costo quita casi todo el frente
    lagr = _telescopico_lagrange(hf_ij, c_ij, presupuesto, max_diametros)
    if lagr is not None:
        cota_costo = min(cota_costo, lagr[1])
    holgura = 1e-9 * max(1.0, abs(cota_costo)) if cota_costo < float("inf") else 0.0
    #: Tope de trabajo del frente exacto. Si se pasa (portalaterales de
    #: cientos de salidas con muchos diámetros), vale la solución lagrangiana,
    #: que cumple la carga y la velocidad y está dentro de lo que se ve en obra.
    trabajo_max = 1_500_000
    trabajo = 0

    # frente[i][j] = lista de etiquetas no dominadas al fijar el diámetro j en el segmento i
    frente: List[List[List[Tuple[float, float, int, Tuple]]]] = [
        [[] for _ in range(n_dia)] for _ in range(n_seg)
    ]

    for j in range(n_dia):
        h = hf_ij[0][j]
        if h is None or h + h_resto[1] > presupuesto:
            continue
        c = c_ij[0][j]
        if c + c_resto[1] > cota_costo + holgura:
            continue
        frente[0][j].append((h, c, 1, (None, None)))

    for i in range(1, n_seg):
        h_falta, c_falta = h_resto[i + 1], c_resto[i + 1]
        for j in range(n_dia):
            h_j = hf_ij[i][j]
            if h_j is None:
                continue
            c_j = c_ij[i][j]
            bruto: List[Tuple[float, float, int, Tuple]] = []
            for jp in range(j, n_dia):          # no creciente: jp >= j
                cambia = 1 if jp != j else 0
                trabajo += len(frente[i - 1][jp]) + 1
                for k, (h_ac, c_ac, ndist, _bp) in enumerate(frente[i - 1][jp]):
                    nuevo_h = h_ac + h_j
                    if nuevo_h + h_falta > presupuesto:
                        continue
                    nuevo_n = ndist + cambia
                    if nuevo_n > max_diametros:
                        continue
                    nuevo_c = c_ac + c_j
                    if nuevo_c + c_falta > cota_costo + holgura:
                        continue
                    bruto.append((nuevo_h, nuevo_c, nuevo_n, (jp, k)))
            frente[i][j] = _pareto(bruto, max_frente)
        if trabajo > trabajo_max and lagr is not None:
            return _resultado_telescopico(segs, candidatas, lagr[2], p, dh_admisible,
                                          dz_total, hay_costos)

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
            tr("El catálogo no tiene costos cargados: se minimizó el material "
            "(D^2 * L) en lugar del costo. Cargue precios para optimizar en dinero.")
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
        return [tr("El catálogo no tiene diámetros del material solicitado.")]

    mayor = max(candidatas, key=lambda t: t.di_mm)
    q_cabecera = max(s.caudal_m3s for s in segs)

    # ¿la velocidad es el cuello de botella?
    sin_diametro = [s for s in segs if mayor.velocidad(s.caudal_m3s) > p.v_max]
    if sin_diametro:
        q = max(s.caudal_m3s for s in sin_diametro)
        d_nec = diametro_necesario_mm(q, p.v_max)
        d_mitad = diametro_necesario_mm(q / 2.0, p.v_max)
        return [
            tr("Falta diámetro, no carga: el caudal de {q_1000:.1f} L/s ({q_3600:.1f} m3/h) necesita un diámetro interno de al menos {d_nec:.0f} mm para no pasar de {p_v_max:.2f} m/s, y el mayor del catálogo ({mayor_etiqueta}) tiene {mayor_di_mm:.1f} mm (v = {mayor_velocidad_q:.2f} m/s).").format(q_1000=q * 1000, q_3600=q * 3600, d_nec=d_nec, p_v_max=p.v_max, mayor_etiqueta=mayor.etiqueta(), mayor_di_mm=mayor.di_mm, mayor_velocidad_q=mayor.velocidad(q)),
            tr("Opciones, de más a menos recomendable: (1) alimentar el portalateral por el centro, con lo que cada mitad lleva {q_2_1000:.1f} L/s y bastarían {d_mitad:.0f} mm de diámetro interno; (2) dividir el riego en turnos o en más subunidades, que reduce el caudal simultáneo en proporción; (3) acortar el portalateral o reducir el largo de los laterales; (4) ampliar el catálogo de tuberías con diámetros mayores (Proyecto → Exportar, edite el JSON y vuelva a cargarlo); (5) subir la velocidad máxima admisible si su norma lo permite.").format(q_2_1000=q / 2 * 1000, d_mitad=d_mitad),
        ]

    # la velocidad se cumple: entonces es la carga
    hf_min = sum(_hf_seg(s, mayor, p.metodo_perdida) for s in segs)
    total = hf_min + dz_total
    largo = sum(s.longitud for s in segs)
    mensajes = [
        tr("Ni con el mayor diámetro del catálogo ({mayor_etiqueta}) se cumple: pérdida {hf_min:.2f} m + desnivel {dz_total:+.2f} m = {total:.2f} m, frente a {dh_admisible:.2f} m admisibles en {largo:.0f} m de portalateral y {q_cabecera_1000:.1f} L/s en la cabecera.").format(mayor_etiqueta=mayor.etiqueta(), hf_min=hf_min, dz_total=dz_total, total=total, dh_admisible=dh_admisible, largo=largo, q_cabecera_1000=q_cabecera * 1000)
    ]
    if dz_total > 0.5 * dh_admisible:
        mensajes.append(
            tr("El desnivel se lleva {x100_dz_total_dh_ad:.0f}% de la carga admisible: trace el portalateral siguiendo la curva de nivel, o aliméntelo desde el punto alto.").format(x100_dz_total_dh_ad=100 * dz_total / dh_admisible)
        )
    else:
        mensajes.append(
            tr("Acorte el portalateral, aliméntelo por el centro (parte en dos la "
            "longitud y el caudal), o suba la carga admisible si va a instalar un "
            "regulador de presión en la entrada de cada subunidad.")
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


#: Los grupos de tuberías que se pueden predimensionar por separado.
CONDUCCION = ("matriz", "secundaria", "impulsion")
GRUPOS_TUBERIA = {
    "conduccion": CONDUCCION,
    "portalateral": ("portalateral",),
    "lateral": ("lateral",),
}


def tipos_de(grupos) -> set:
    """{'conduccion', 'lateral'} -> los tipos de tramo que abarcan."""
    salida = set()
    for g in grupos:
        salida.update(GRUPOS_TUBERIA.get(g, (g,)))
    return salida


def dimensionar_red_por_velocidad(
    red: Red,
    catalogo: CatalogoTuberias,
    material_por_tipo: Optional[Dict[str, str]] = None,
    tipos: Optional[Sequence[str]] = None,
    pn_por_tipo: Optional[Dict[str, Optional[float]]] = None,
    sin_caudal: Optional[List[str]] = None,
    caudales: Optional[Dict[str, float]] = None,
) -> List[str]:
    """Asigna a cada tramo el menor diámetro que cumple v <= v_max.

    `caudales` (m3/s por tramo) reemplaza al caudal con todo abierto: con la
    red regada por turnos se pasa el mayor caudal de cada tramo en algún
    turno (`turnos.caudales_por_turnos`).

    Los tramos que no reciben agua de la fuente (red partida) no tienen caudal
    y se dejan como están: se juntan en un solo aviso y, si se pasa una lista
    en `sin_caudal`, se devuelven ahí para que quien llama no diga que «no
    cambió ninguno» como si estuvieran bien.

    Es el predimensionamiento: deja la red lista para simular, y después se
    afina con el criterio de presión o el económico.

    `tipos` limita los tramos que se tocan (por omisión, todos). En goteo los
    laterales son manguera de 16 o 17 mm elegida de antemano, y
    redimensionarlos por velocidad no tiene sentido: con el caudal de unos
    pocos goteros saldría el diámetro más pequeño del catálogo. A los tramos
    que no se dimensionan se les deja su tubería y solo se les pone el caudal
    y la velocidad, para que el resumen los muestre.
    """
    material_por_tipo = material_por_tipo or {"lateral": "PE", "portalateral": "PVC"}
    pn_por_tipo = pn_por_tipo or {}
    elegidos = set(tipos) if tipos is not None else None
    p = red.parametros
    caudal = caudales if caudales is not None else caudales_de_diseno(red)
    avisos: List[str] = []
    sueltos: List[str] = []
    for tid, t in red.tramos.items():
        if t.es_bomba:
            continue                       # una bomba no tiene diámetro que elegir
        q = caudal.get(tid)
        if elegidos is not None and t.tipo.value not in elegidos:
            if q is not None and t.tuberia is not None:
                t.caudal_m3s = q
                t.velocidad = t.tuberia.velocidad(q)
            continue
        if q is None:
            sueltos.append(t.id)
            continue
        if q <= 0:
            avisos.append(tr("Tramo {t_id}: caudal nulo, no alimenta ningún emisor.").format(t_id=t.id))
            continue
        mat = material_por_tipo.get(t.tipo.value)
        pn = pn_por_tipo.get(t.tipo.value)
        tub = por_velocidad(q, catalogo, p.v_max, mat, pn)
        if tub is None and pn is not None:
            tub = por_velocidad(q, catalogo, p.v_max, mat)
        if tub is None:
            tub = por_velocidad(q, catalogo, p.v_max, None)
        if tub is None:
            avisos.append(
                tr("Tramo {t_id}: ningún diámetro del catálogo cumple v <= {p_v_max} m/s para {q_1000:.2f} L/s.").format(t_id=t.id, p_v_max=p.v_max, q_1000=q * 1000)
            )
            continue
        t.tuberia = tub
        t.caudal_m3s = q
        t.velocidad = tub.velocidad(q)
    if sueltos:
        muestra = ", ".join(sueltos[:8]) + (tr(" y {len_sueltos_8} más").format(len_sueltos_8=len(sueltos) - 8) if len(sueltos) > 8 else "")
        avisos.insert(0,
            tr("{len_sueltos} tramo(s) no se dimensionaron porque no les llega agua de la fuente ({muestra}): la red está partida. Conéctela primero (Sanear topología) y vuelva a predimensionar.").format(len_sueltos=len(sueltos), muestra=muestra))
    if sin_caudal is not None:
        sin_caudal.extend(sueltos)
    return avisos


def _telescopico_lagrange(hf_ij, c_ij, presupuesto, max_diametros):
    """Relajación lagrangiana del telescópico: (hf, costo, índices) o None.

    Minimiza costo + λ·pérdida con diámetro no creciente y a lo sumo
    `max_diametros` distintos; para cada λ es una programación dinámica
    escalar, rápida. Se busca el λ más pequeño que cumple la carga. Da una
    solución factible y buena, que sirve de cota para podar el frente exacto.
    """
    n_seg = len(hf_ij)
    if n_seg == 0:
        return None
    n_dia = len(hf_ij[0])

    def resolver(lam):
        # mejor[j][d] = (puntaje, h, c, (jp, dp))
        capas = []
        previo = [[None] * (max_diametros + 1) for _ in range(n_dia)]
        for j in range(n_dia):
            if hf_ij[0][j] is not None:
                h, c = hf_ij[0][j], c_ij[0][j]
                previo[j][1] = (c + lam * h, h, c, None)
        capas.append(previo)
        for i in range(1, n_seg):
            # el mejor de los diámetros MAYORES que j (índices > j) con d
            # distintos, para no recorrerlos todos en cada j: pasa de d² a d
            sufijo = [[None] * (max_diametros + 1) for _ in range(n_dia + 1)]
            for jp in range(n_dia - 1, -1, -1):
                fila, siguiente = sufijo[jp], sufijo[jp + 1]
                for d in range(max_diametros + 1):
                    a_, b_ = previo[jp][d], siguiente[d]
                    if a_ is None:
                        fila[d] = b_ if b_ is None else (b_[0], b_[1], b_[2], b_[3])
                    elif b_ is None or a_[0] <= b_[0]:
                        fila[d] = (a_[0], a_[1], a_[2], (jp, d))
                    else:
                        fila[d] = b_
            actual = [[None] * (max_diametros + 1) for _ in range(n_dia)]
            for j in range(n_dia):
                h_j = hf_ij[i][j]
                if h_j is None:
                    continue
                c_j = c_ij[i][j]
                paso = c_j + lam * h_j
                for nd in range(1, max_diametros + 1):
                    mismo = previo[j][nd]
                    cambio = sufijo[j + 1][nd - 1]
                    mejor_et = None
                    if mismo is not None:
                        mejor_et = (mismo[0], mismo[1], mismo[2], (j, nd))
                    if cambio is not None and (mejor_et is None or cambio[0] < mejor_et[0]):
                        mejor_et = cambio
                    if mejor_et is not None:
                        actual[j][nd] = (mejor_et[0] + paso, mejor_et[1] + h_j,
                                         mejor_et[2] + c_j, mejor_et[3])
            capas.append(actual)
            previo = actual
        mejor, donde = None, None
        for j in range(n_dia):
            for d, et in enumerate(previo[j]):
                if et is not None and (mejor is None or et[0] < mejor[0]):
                    mejor, donde = et, (j, d)
        if mejor is None:
            return None
        indices = [0] * n_seg
        j, d = donde
        for i in range(n_seg - 1, -1, -1):
            indices[i] = j
            bp = capas[i][j][d][3]
            if bp is None:
                break
            j, d = bp
        return mejor[1], mejor[2], indices

    base = resolver(0.0)
    if base is None:
        return None
    if base[0] <= presupuesto:
        return base
    mejor_factible = None
    lam_bajo, lam_alto = 0.0, 1.0
    # subir λ hasta que la pérdida quepa
    for _ in range(60):
        r = resolver(lam_alto)
        if r is None:
            return None
        if r[0] <= presupuesto:
            mejor_factible = r
            break
        lam_bajo, lam_alto = lam_alto, lam_alto * 4.0
    if mejor_factible is None:
        return None
    for _ in range(30):
        medio = 0.5 * (lam_bajo + lam_alto)
        r = resolver(medio)
        if r is None:
            break
        if r[0] <= presupuesto:
            lam_alto = medio
            if r[1] < mejor_factible[1]:
                mejor_factible = r
        else:
            lam_bajo = medio
    return mejor_factible


def _resultado_telescopico(segs, candidatas, indices, p, dh_admisible, dz_total, hay_costos):
    asignacion = [(segs[i], candidatas[indices[i]]) for i in range(len(segs))]
    hf_total = sum(_hf_seg(s, t, p.metodo_perdida) for s, t in asignacion)
    mensajes: List[str] = []
    if not hay_costos:
        mensajes.append(
            tr("El catálogo no tiene costos cargados: se minimizó el material "
            "(D^2 * L) en lugar del costo. Cargue precios para optimizar en dinero.")
        )
    return ResultadoTelescopico(
        ok=True,
        asignacion=asignacion,
        hf_total=hf_total,
        dz_total=dz_total,
        dh_total=hf_total + dz_total,
        dh_admisible=dh_admisible,
        costo=sum(t.costo * s.longitud for s, t in asignacion),
        n_diametros=len({id(t) for _s, t in asignacion}),
        mensajes=mensajes,
    )
