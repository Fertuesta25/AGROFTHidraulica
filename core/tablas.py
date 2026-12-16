"""Las tablas del panel Resultados, en puro Python.

Cada tabla es una lista de filas (diccionarios) y una lista de columnas que
dicen cómo se titula, cómo se escribe y cómo se ordena cada dato. La interfaz
solo las pinta: así se prueban sin Qt, y el CSV que se exporta sale de las
mismas filas que se ven.

Cada fila lleva además `problema` (si pasa el filtro «solo problemas») y los
ids de los elementos que hay que buscar en el mapa al hacer doble clic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from . import emisores as em
from .red import Red, TipoNodo, TipoTramo
from .i18n import tr
from .i18n import tr

SIN_SECTOR = "(sin subunidad)"


@dataclass(frozen=True)
class Columna:
    clave: str
    titulo: str
    decimales: Optional[int] = None     # None: texto
    unidad: str = ""

    def texto(self, valor) -> str:
        if valor is None or valor == "":
            return ""
        if self.decimales is None:
            return str(valor)
        try:
            return f"{float(valor):.{self.decimales}f}"
        except (TypeError, ValueError):
            return str(valor)


# ---------------------------------------------------------------------------
# emisores
# ---------------------------------------------------------------------------

COLUMNAS_EMISORES = (
    Columna("id", "Emisor"),
    Columna("sector", "Subunidad"),
    Columna("presion", "P (m)", 2),
    Columna("p_min_lat", "P mín lat. (m)", 2),
    Columna("q_lh", "q (L/h)", 2),
    Columna("n", "Emisores", 0),
    Columna("pct", "% nom.", 0),
    Columna("banda", "Banda (m)"),
    Columna("estado", "Estado"),
)


def filas_emisores(red: Red, sector_nodo: Optional[Dict[str, str]] = None) -> List[dict]:
    """Un emisor (o hidrante) calculado por fila."""
    sector_nodo = sector_nodo or {}
    filas = []
    for n in red.nodos.values():
        if not n.es_consumo or n.presion is None:
            continue
        estado = em.estado(n)
        banda = ""
        if n.emisor is not None:
            e = n.emisor
            banda = f"{e.p_min_mca:g} a {e.p_max_mca:g}" if e.p_max_mca > 0 else tr("desde {e_p_min_mca:g}").format(e_p_min_mca=e.p_min_mca)
        pct = em.pct_nominal(n)
        if n.tipo == TipoNodo.HIDRANTE:
            estado = "hidrante"
            requerida = n.presion_requerida or 0.0
            problema = requerida > 0 and n.presion < requerida - em.TOLERANCIA_M
            if problema:
                estado = "bajo su presión"
        else:
            problema = estado in (em.BAJO, em.SOBRE)
        filas.append(
            {
                "id": n.id,
                "sector": sector_nodo.get(n.id) or SIN_SECTOR,
                "presion": n.presion,
                "p_min_lat": n.presion_min_lat,
                # el de UN emisor: un nodo agrupado o de lateral equivalente
                # lleva el caudal de todos los suyos
                "q_lh": em.caudal_por_emisor_lh(n),
                "n": em.n_emisores(n),
                "pct": pct,
                "banda": banda,
                "estado": estado or "",
                "problema": bool(problema),
                "nodos": (n.id,),
                "tramos": (),
            }
        )
    filas.sort(key=lambda f: f["presion"])
    return filas


# ---------------------------------------------------------------------------
# tramos
# ---------------------------------------------------------------------------

COLUMNAS_TRAMOS = (
    Columna("id", "Tramo"),
    Columna("tipo", "Tipo"),
    Columna("sector", "Subunidad"),
    Columna("tuberia", "Tubería"),
    Columna("longitud", "L (m)", 1),
    Columna("q_ls", "Q (L/s)", 3),
    Columna("v", "v (m/s)", 2),
    Columna("hf", "hf (m)", 2),
    Columna("j", "J (m/100 m)", 2),
    Columna("estado", "Estado"),
)


def filas_tramos(
    red: Red,
    sector_tramo: Optional[Dict[str, str]] = None,
    v_max: Optional[float] = None,
    v_min: Optional[float] = None,
) -> List[dict]:
    """Un tramo calculado por fila, con la velocidad juzgada contra el proyecto.

    Los laterales no se juzgan por la velocidad mínima: con el caudal de unos
    pocos goteros siempre van despacio, y marcarlos a todos taparía lo demás.
    """
    sector_tramo = sector_tramo or {}
    p = red.parametros
    v_max = p.v_max if v_max is None else v_max
    v_min = p.v_min if v_min is None else v_min
    filas = []
    for t in red.tramos.values():
        if t.caudal_m3s is None:
            continue
        estado = ""
        v = t.velocidad
        if t.es_bomba:
            estado = "bomba"
        elif t.es_valvula:
            estado = "válvula"
        elif v is not None and v > v_max + 1e-9 and getattr(t, "es_niple", False):
            estado = tr("niple (pérdida despreciable)")
        elif v is not None and v > v_max + 1e-9:
            estado = "velocidad alta"
        elif (
            v is not None
            and v < v_min - 1e-9
            and abs(t.caudal_m3s) > 0
            and t.tipo not in (TipoTramo.LATERAL,)
        ):
            estado = "velocidad baja"
        tuberia = ""
        if t.tuberia is not None:
            tuberia = f"{t.tuberia.material} {t.tuberia.nominal} {t.tuberia.clase}".strip()
        filas.append(
            {
                "id": t.id,
                "tipo": getattr(t.tipo, "value", str(t.tipo)),
                "sector": sector_tramo.get(t.id) or SIN_SECTOR,
                "tuberia": tuberia,
                "longitud": t.longitud,
                "q_ls": abs(t.caudal_m3s) * 1000.0,
                "v": abs(v) if v is not None else None,
                "hf": t.hf,
                "j": (t.grad_hidraulico / 10.0) if t.grad_hidraulico is not None else None,
                "estado": estado,
                "problema": estado in ("velocidad alta", "velocidad baja"),
                "nodos": (),
                "tramos": (t.id,),
            }
        )
    filas.sort(key=lambda f: -(f["v"] or 0.0))
    return filas


# ---------------------------------------------------------------------------
# resumen
# ---------------------------------------------------------------------------

COLUMNAS_SECTORES = (
    Columna("sector", "Subunidad"),
    Columna("emisores", "Emisores", 0),
    Columna("q_ls", "Q (L/s)", 2),
    Columna("p_min", "P mín (m)", 2),
    Columna("p_max", "P máx (m)", 2),
    Columna("dp_pct", "ΔP (%)", 0),
    Columna("ue", "UE (%)", 0),
    Columna("fuera", "Fuera de banda", 0),
)

#: Variación de presión que se admite en una subunidad, % de la media: la
#: regla clásica del 20 % (con x = 0.5 da un 10 % de caudal).
DP_ADMISIBLE = 20.0


def resumen_sectores(red: Red, sector_nodo: Optional[Dict[str, str]] = None) -> List[dict]:
    """Por subunidad: caudal, presiones extremas, variación, UE y emisores fuera."""
    sector_nodo = sector_nodo or {}
    grupos: Dict[str, list] = {}
    for n in red.nodos.values():
        if n.es_consumo and n.presion is not None:
            grupos.setdefault(sector_nodo.get(n.id) or SIN_SECTOR, []).append(n)
    epp = getattr(red.parametros, "emisores_por_planta", 1) or 1
    filas = []
    for sector, nodos in grupos.items():
        presiones = [em.presion_minima(n) for n in nodos] + [em.presion_maxima(n) for n in nodos]
        media = sum(presiones) / len(presiones)
        dp = 100.0 * (max(presiones) - min(presiones)) / media if media > 0 else None
        uni = em.uniformidad_de(nodos, epp)
        fuera = sum(1 for n in nodos if em.estado(n) in (em.BAJO, em.SOBRE))
        filas.append(
            {
                "sector": sector,
                "emisores": sum(em.n_emisores(n) for n in nodos if n.tipo == TipoNodo.EMISOR),
                "q_ls": sum(n.caudal_emitido_m3s or 0.0 for n in nodos) * 1000.0,
                "p_min": min(presiones),
                "p_max": max(presiones),
                "dp_pct": dp,
                "ue": uni.ue if uni is not None else None,
                "fuera": fuera,
                "problema": fuera > 0 or (dp is not None and dp > DP_ADMISIBLE),
                "nodo_critico": min(nodos, key=em.presion_minima).id,
            }
        )
    filas.sort(key=lambda f: (f["sector"] == SIN_SECTOR, clave_natural(f["sector"])))
    return filas


@dataclass
class Tarjeta:
    titulo: str
    valor: str
    detalle: str = ""
    alerta: bool = False
    #: ids que se buscan en el mapa al pulsar el detalle
    nodos: Sequence[str] = ()


def tarjetas(red: Red, comp=None) -> List[Tarjeta]:
    """Las cuatro cifras de arriba del resumen.

    `comp`: la composición por turnos (`turnos.componer`). Con turnos, el caudal
    que importa es el del turno que más lleva: la suma de todos los nodos es lo
    que pedirían todas las subunidades abiertas a la vez, que no ocurre nunca.
    """
    consumos = [n for n in red.nodos.values() if n.es_consumo and n.presion is not None]
    salida: List[Tarjeta] = []
    if consumos:
        critico = min(consumos, key=em.presion_minima)
        salida.append(
            Tarjeta("Presión mínima", f"{em.presion_minima(critico):.1f} m", tr("en {critico_id}").format(critico_id=critico.id),
                    alerta=em.estado(critico) == em.BAJO, nodos=(critico.id,))
        )
    else:
        salida.append(Tarjeta("Presión mínima", "sin datos"))
    epp = getattr(red.parametros, "emisores_por_planta", 1) or 1
    uni = em.uniformidad_emision(red, epp)
    if uni is not None:
        salida.append(Tarjeta("Uniformidad (UE)", f"{uni.ue:.0f} %", uni.calificacion,
                              alerta=uni.ue < 80))
    else:
        salida.append(Tarjeta("Uniformidad (UE)", "no aplica", tr("sin goteros ni microaspersores")))
    resumen = em.resumir(red)
    fuera = resumen.cuenta[em.BAJO] + resumen.cuenta[em.SOBRE]
    ids = tuple(resumen.ids[em.BAJO] + resumen.ids[em.SOBRE])
    salida.append(
        Tarjeta("Emisores fuera de banda", f"{fuera}",
                "ver cuáles" if fuera else tr("de {resumen_total}").format(resumen_total=resumen.total), alerta=fuera > 0, nodos=ids)
    )
    q_turno = float(getattr(comp, "caudal_max_turno_ls", 0.0) or 0.0) if comp is not None else 0.0
    if q_turno > 0:
        n = getattr(comp, "turno_caudal_max", 0)
        simultaneo = float(getattr(comp, "caudal_simultaneo_ls", 0.0) or 0.0)
        detalle = f"T{n} · {q_turno * 3.6:.1f} m³/h"
        if simultaneo > q_turno * 1.01:
            detalle += tr(" · todo abierto {simultaneo:.1f} L/s").format(simultaneo=simultaneo)
        salida.append(Tarjeta("Caudal del turno", f"{q_turno:.1f} L/s", detalle))
    else:
        q = sum(n.caudal_emitido_m3s or 0.0 for n in consumos)
        salida.append(Tarjeta("Caudal total", f"{q * 1000:.1f} L/s", f"{q * 3600:.1f} m³/h"))
    return salida


# ---------------------------------------------------------------------------
# filtro y CSV
# ---------------------------------------------------------------------------


def filtrar(
    filas: Sequence[dict],
    texto: str = "",
    sector: Optional[str] = None,
    solo_problemas: bool = False,
    claves_texto: Sequence[str] = ("id", "sector", "estado"),
) -> List[dict]:
    """Lo mismo que hace la tabla: sirve para probarla y para exportar."""
    t = (texto or "").strip().lower()
    salida = []
    for f in filas:
        if solo_problemas and not f.get("problema"):
            continue
        if sector and f.get("sector") != sector:
            continue
        if t and not any(t in str(f.get(c, "")).lower() for c in claves_texto):
            continue
        salida.append(f)
    return salida


def clave_natural(valor):
    """Para ordenar ids como se leen: E2 antes que E10."""
    import re

    texto = "" if valor is None else str(valor)
    return tuple(
        (0, int(t), "") if t.isdigit() else (1, 0, t.lower())
        for t in re.findall(r"\d+|\D+", texto)
    )


def sectores_de(filas: Sequence[dict]) -> List[str]:
    return sorted({f.get("sector") for f in filas if f.get("sector")},
                  key=lambda s: (s == SIN_SECTOR, clave_natural(s)))


def a_csv(filas: Sequence[dict], columnas: Sequence[Columna]) -> str:
    """CSV para Excel en castellano: punto y coma y coma decimal."""
    import csv
    import io

    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";", lineterminator="\r\n")
    w.writerow([c.titulo for c in columnas])
    for f in filas:
        w.writerow([
            c.texto(f.get(c.clave)).replace(".", ",") if c.decimales is not None
            else c.texto(f.get(c.clave))
            for c in columnas
        ])
    return salida.getvalue()


# ---------------------------------------------------------------------------
# turnos y bomba
# ---------------------------------------------------------------------------

COLUMNAS_TURNOS = (
    Columna("turno", "Turno"),
    Columna("sectores", "Subunidades"),
    Columna("area_ha", "Área (ha)", 2),
    Columna("q_ls", "Q (L/s)", 2),
    Columna("horario", "Horario"),
    Columna("adt", "ADT (m)", 1),
    Columna("potencia", "Potencia (kW)", 2),
)


COLUMNAS_VALVULAS = (
    Columna("subunidad", "Subunidad"),
    Columna("valvula", "Válvula"),
    Columna("turno", "Turno"),
    Columna("q_ls", "Q (L/s)", 2),
    Columna("cota", "Cota (m)", 2),
    Columna("p_arriba", "P aguas arriba (m)", 2),
    Columna("p_abajo", "P aguas abajo (m)", 2),
    Columna("propia", "Pérdida del arco (m)", 2),
    Columna("quita", "Quita la reguladora (m)", 2),
    Columna("giro", "Giro bomba (n/n₀)", 3),
    Columna("estado", "Reguladora"),
)


def filas_valvulas(redes) -> List[dict]:
    """Una fila por válvula de subunidad, con las presiones de SU turno.

    Aguas arriba es lo que llega de la matriz con la bomba de ese turno; aguas
    abajo, la presión de ajuste que entra a la subunidad. La diferencia es la
    pérdida propia de la válvula (el arco) más lo que quita a propósito la
    reductora. El giro de la bomba dice si el turno se calculó con variador.
    """
    from .adt import perdida_propia
    from .red import TipoValvula

    filas = []
    for numero, red in redes or ():
        giro = None
        for t in red.tramos.values():
            if t.es_bomba:
                giro = float(getattr(t, "velocidad_bomba", 1.0) or 1.0)
                break
        for t in red.tramos.values():
            if not t.es_valvula or not getattr(t, "subunidad", ""):
                continue
            ni, nf = red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)
            if ni is None or nf is None or ni.presion is None or nf.presion is None:
                continue
            hf = (ni.presion + ni.cota) - (nf.presion + nf.cota)
            es_prv = t.valvula == TipoValvula.PRV
            propia = min(max(0.0, hf), perdida_propia(t)) if es_prv else max(0.0, hf)
            quita = max(0.0, hf - propia) if es_prv else 0.0
            if es_prv:
                estado = "regula" if quita > 0.1 else "abierta (no le sobra)"
            else:
                estado = "sin reguladora"
            filas.append({
                "subunidad": t.subunidad, "valvula": t.id, "turno": f"T{numero}",
                "q_ls": abs(t.caudal_m3s or 0.0) * 1000.0, "cota": ni.cota,
                "p_arriba": ni.presion, "p_abajo": nf.presion, "propia": propia,
                "quita": quita, "giro": giro, "estado": estado,
                "nodos": (t.nodo_ini, t.nodo_fin), "tramos": (t.id,),
                "problema": es_prv and quita <= 0.1 and nf.presion < (t.consigna or 0.0) - 0.1,
            })
    filas.sort(key=lambda f: (f["turno"], clave_natural(f["subunidad"])))
    return filas


def _hora(h: float) -> str:
    h = h % 24.0
    return f"{int(h):02d}:{int(round((h - int(h)) * 60)) % 60:02d}"


def filas_turnos(plan, adt_turnos=(), turno_diseno=None) -> List[dict]:
    """Los turnos del reparto, con su ADT si se calculó."""
    if plan is None:
        return []
    adt = {n: r for n, r in (adt_turnos or ())}
    # lo que se muestra es el nombre de cada subunidad («S21-V41»), no su id
    nombres = {s.id: s.etiqueta for s in (getattr(plan, "sectores", None) or [])}
    filas = []
    for t in plan.turnos:
        r = adt.get(t.numero)
        filas.append(
            {
                "turno": f"T{t.numero}" + (" (diseño)" if t.numero == turno_diseno else ""),
                "sectores": ", ".join(nombres.get(x, x) for x in t.sectores),
                "area_ha": t.area_ha,
                "q_ls": t.caudal_ls,
                "horario": f"{_hora(t.inicio_h)} a {_hora(t.fin_h)}" if t.fin_h > t.inicio_h else "",
                "adt": r.adt if r is not None else None,
                "potencia": r.potencia_eje_kw if r is not None else None,
                "problema": t.numero == turno_diseno,
                "sectores_lista": tuple(t.sectores),
            }
        )
    return filas


COLUMNAS_ADT = (
    Columna("concepto", "Componente"),
    Columna("valor", "m", 2),
    Columna("detalle", "Detalle"),
)


def filas_adt_curso(componentes, res_adt) -> List[dict]:
    """El desglose de `adt.formato_curso`, con su total."""
    if not componentes or res_adt is None:
        return []
    filas = [{"concepto": c.concepto, "valor": c.valor, "detalle": c.detalle, "problema": False}
             for c in componentes]
    filas.append({"concepto": "ADT", "valor": sum(c.valor for c in componentes),
                  "detalle": tr("con {res_adt_caudal_ls:.2f} L/s").format(res_adt_caudal_ls=res_adt.caudal_ls), "problema": True})
    return filas


def filas_adt(res_adt) -> List[dict]:
    if res_adt is None:
        return []
    filas = [
        {"concepto": c.concepto, "valor": c.valor, "detalle": c.detalle, "problema": False}
        for c in res_adt.componentes
    ]
    filas.append({"concepto": "ADT", "valor": res_adt.adt,
                  "detalle": tr("con {res_adt_caudal_ls:.2f} L/s").format(res_adt_caudal_ls=res_adt.caudal_ls), "problema": True})
    return filas


COLUMNAS_CANDIDATAS = (
    Columna("modelo", "Modelo"),
    Columna("kw", "kW", 2),
    Columna("q_ls", "Q (L/s)", 2),
    Columna("h_m", "H (m)", 1),
    Columna("desvio", "Desvío"),
)


def filas_candidatas(candidatas) -> List[dict]:
    """Una bomba por fila, con su punto de funcionamiento en el turno más justo.

    El desvío es lo que da de más (o de menos) sobre el caudal de diseño: un
    solo número si hay un solo sistema, el rango si hay varios turnos.
    """
    filas = []
    for i, c in enumerate(candidatas or ()):
        peor, mayor = c.peor_desvio, c.mayor_desvio
        desvio = f"{peor * 100:+.0f} %" if abs(mayor - peor) < 1e-9 else \
            f"{peor * 100:+.0f} a {mayor * 100:+.0f} %"
        justo = min(c.puntos, key=lambda par: par[1].desvio_caudal)[1] if c.puntos else None
        filas.append(
            {
                "modelo": c.curva.nombre or f"bomba {i + 1}",
                "kw": c.curva.potencia_kw or None,
                "q_ls": justo.caudal_ls if justo is not None else None,
                "h_m": justo.altura_m if justo is not None else None,
                "desvio": desvio,
                "indice": i,
                "problema": False,
            }
        )
    return filas


def curva_de_sistema(h_estatica: float, adt: float, q_m3s: float, puntos: int = 25):
    """(Q L/s, H m) de H = Hs + k·Q², que pasa por el punto de diseño."""
    if q_m3s <= 0:
        return []
    k = max(0.0, adt - h_estatica) / (q_m3s ** 2)
    q_max = q_m3s * 1.6
    return [
        (q * 1000.0, h_estatica + k * q * q)
        for q in (q_max * i / (puntos - 1) for i in range(puntos))
    ]


# ---------------------------------------------------------------------------
# subunidades
# ---------------------------------------------------------------------------

COLUMNAS_SUBUNIDADES = (
    Columna("id", "Subunidad y válvula"),
    Columna("sector", "Subunidad"),
    Columna("emisores", "Emisores", 0),
    Columna("dh", "ΔH (m)", 2),
    Columna("adm", "Admisible (m)", 2),
    Columna("dh_lat", "ΔH lateral (m)", 2),
    Columna("dh_port", "ΔH portalat. (m)", 2),
    Columna("hf_lat", "hf lateral (m)", 2),
    Columna("dz_lat", "Δz lateral (m)", 2),
    Columna("hf_port", "hf portalat. (m)", 2),
    Columna("dz_port", "Δz portalat. (m)", 2),
    Columna("qvar", "Δq (%)", 1),
    Columna("ue", "UE (%)", 1),
    Columna("p_ent", "P entrada (m)", 2),
    Columna("p_nec", "P necesaria (m)", 2),
    Columna("l_max", "Lateral máx. (m)", 0),
    Columna("estado", "Estado"),
)


def filas_subunidades(subunidades) -> List[dict]:
    """El área de un portalateral evaluada por fila; las que no cumplen, primero."""
    filas = []
    for s in subunidades or ():
        filas.append(
            {
                "id": getattr(s, "nombre", s.id),
                "sector": s.sector or SIN_SECTOR,
                "emisores": s.n_emisores,
                "dh": s.dh_total if s.p_min is not None else None,
                "adm": s.dh_admisible or None,
                "dh_lat": s.dh_lateral if s.p_min is not None else None,
                "dh_port": s.dh_portalateral if s.p_min is not None else None,
                "hf_lat": s.hf_lateral,
                "dz_lat": s.dz_lateral,
                "hf_port": s.hf_portalateral,
                "dz_port": s.dz_portalateral,
                "qvar": s.qvar_pct if s.p_min is not None else None,
                "ue": s.ue,
                "p_ent": s.p_entrada,
                "p_nec": s.p_entrada_necesaria,
                "l_max": s.lateral_max_m,
                "estado": s.estado,
                "problema": s.problema,
                "notas": list(s.notas),
                "nodos": tuple(n for n in (s.cabecera, s.nodo_critico) if n),
                "tramos": tuple(s.tramos),
            }
        )
    filas.sort(key=lambda f: (not f["problema"], clave_natural(f["id"])))
    return filas


# ---------------------------------------------------------------------------
# costos
# ---------------------------------------------------------------------------

COLUMNAS_ECONOMICO = (
    Columna("id", "Tramo"),
    Columna("tipo", "Tipo"),
    Columna("longitud", "L (m)", 0),
    Columna("q_ls", "Q (L/s)", 2),
    Columna("actual", "Tubería actual"),
    Columna("anual_actual", "Costo anual actual", 0),
    Columna("economica", "Económica"),
    Columna("anual_econ", "Costo anual económico", 0),
    Columna("ahorro", "Ahorro anual", 0),
)


def filas_economico(analisis) -> List[dict]:
    """Los tramos del análisis de diámetro económico; los que ahorran, primero."""
    filas = []
    for a in getattr(analisis, "tramos", ()) or ():
        filas.append(
            {
                "id": a.tramo,
                "tipo": a.tipo,
                "longitud": a.longitud,
                "q_ls": a.caudal_ls,
                "actual": a.actual.etiqueta() if a.actual is not None else "",
                "anual_actual": a.anual_actual,
                "economica": a.economica.etiqueta() if a.economica is not None else "",
                "anual_econ": a.anual_economico,
                "ahorro": a.ahorro,
                "problema": a.cambia,
                "nodos": (),
                "tramos": (a.tramo,),
            }
        )
    filas.sort(key=lambda f: (-(f["ahorro"] or 0.0), clave_natural(f["id"])))
    return filas
