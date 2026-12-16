"""Memoria de cálculo: todo lo que el plugin sabe de la red, en un documento.

Puro Python: arma un HTML sencillo, del que Qt sabe sacar un PDF y un ODT (que
Word abre). Por eso el HTML se ciñe a lo que entiende `QTextDocument`: tablas,
encabezados, negritas y colores, sin CSS moderno.

Cada sección aparece solo si hay con qué llenarla: una memoria que dice «no
calculado» diez veces no le sirve a nadie. El orden es el de un expediente
técnico de riego: criterios, agronomía, red, hidráulica, turnos, bombeo,
verificaciones y metrado.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from . import adt as adt_mod
from . import ariete as ariete_mod
from . import comparar as comparar_mod
from . import emisores as emisores_mod
from . import metrado as metrado_mod
from . import presiones as pres_mod
from .red import Red, TipoTramo


def esc(texto) -> str:
    return (
        str(texto)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


@dataclass
class DatosMemoria:
    """Lo que se lleva a la memoria. Todo es opcional salvo la red."""

    red: Red
    proyecto: str = ""
    autor: str = ""
    fecha: str = ""
    motor: str = ""                       # «EPANET 2.3.5 · epyt · PDA»
    res_solver: object = None
    res_adt: object = None
    res_agronomia: object = None
    #: el diseño agronómico en bloques (core.agronomia.resumen), con el emisor
    #: del catálogo y la tubería lateral; vacío = se arma con lo que haya
    resumen_agronomia: Sequence = ()
    plan_turnos: object = None
    resultados_turnos: Sequence = ()
    escenarios_ariete: Optional[List] = None
    tiempo_cierre: float = 10.0
    metrado: object = None
    comparacion: object = None            # core.comparar.Comparacion
    adt_turnos: Sequence = ()             # [(número de turno, ResultadoADT)]
    turno_diseno: Optional[int] = None
    bombas_sugeridas: Sequence = ()       # [core.bomba.Candidata]
    npsh: object = None                   # core.succion.ResultadoNPSH
    ventosas: object = None               # core.ventosas.ResultadoVentosas
    subunidades: Optional[List] = None    # [core.subunidades.Subunidad]
    economia: object = None               # core.economia.ResultadoEconomico
    lavado: object = None                 # core.lavado.ResultadoLavado
    reguladoras: object = None            # core.reguladoras.ResultadoReguladoras
    cabezal: object = None                # core.cabezal.RevisionCabezal
    variador: object = None               # core.variador.ResultadoVariador
    #: core.variador.ResultadoEscenario: rpm, Hz y presiones por turno (0.122.0)
    escenario_variador: object = None
    #: «T1 54.7 Hz, 1614 rpm; T2 …»: los giros del cálculo con variador
    nota_variador: str = ""
    clases: object = None                 # core.clases.ResultadoClases
    transitorio: object = None            # core.transitorio.ResultadoTransitorio (el peor)
    #: [(turno, largo m, p mín, p máx, puntos con separación, agua del calderín L)]
    transitorio_turnos: Sequence = ()
    #: redes de cada turno [(«T1», red)], para la presión de trabajo (0.124.0)
    redes_turnos: Sequence = ()
    transitorio_peor: str = ""
    transitorio_calderin_l: Optional[float] = None
    pn_min: Optional[float] = None        # la clase más débil de la conducción, m
    reajuste_consignas: Optional[bool] = None
    moneda: str = ""
    avisos: List[str] = field(default_factory=list)
    max_filas_tramos: int = 400


_ESTILO = """
<style>
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 10pt; }
h1 { font-size: 18pt; color: #1E4E8C; }
h2 { font-size: 13pt; color: #1E4E8C; margin-top: 18px; }
h3 { font-size: 11pt; }
th { background-color: #E8EEF6; }
td, th { padding: 3px 6px; }
.nota { color: #555555; font-size: 9pt; }
.mal { color: #b91c1c; }
</style>
"""


def _tabla(filas: Sequence[Sequence], cabecera: Sequence[str], alinear=None) -> str:
    alinear = alinear or ["left"] + ["right"] * (len(cabecera) - 1)
    partes = ['<table border="1" cellspacing="0" cellpadding="3" width="100%">',
              "<tr>" + "".join(f"<th>{esc(c)}</th>" for c in cabecera) + "</tr>"]
    for f in filas:
        partes.append(
            "<tr>" + "".join(
                f"<td align='{alinear[i] if i < len(alinear) else 'left'}'>{esc(v)}</td>"
                for i, v in enumerate(f)
            ) + "</tr>"
        )
    partes.append("</table>")
    return "".join(partes)


def _borde(html: str) -> str:
    """Las tablas de los otros módulos, con el mismo marco que las de aquí."""
    return html.replace(
        "<table cellspacing='0' cellpadding='3'>",
        '<table border="1" cellspacing="0" cellpadding="3" width="100%">',
    ).replace(
        '<table border="1" cellspacing="0" cellpadding="3">',
        '<table border="1" cellspacing="0" cellpadding="3" width="100%">',
    ).replace(
        "<table border='1' cellspacing='0' cellpadding='3'>",
        '<table border="1" cellspacing="0" cellpadding="3" width="100%">',
    )


def _n(x, dec=2, vacio="·") -> str:
    if x is None:
        return vacio
    return f"{x:,.{dec}f}"


class _Secciones:
    def __init__(self):
        self.partes: List[str] = []
        self.numero = 0

    def titulo(self, texto: str) -> None:
        self.numero += 1
        self.partes.append(f"<h2>{self.numero}. {esc(texto)}</h2>")

    def html(self, texto: str) -> None:
        self.partes.append(texto)

    def p(self, texto: str, clase: str = "") -> None:
        attr = f" class='{clase}'" if clase else ""
        self.partes.append(f"<p{attr}>{texto}</p>")


def componer(d: DatosMemoria) -> str:
    red = d.red
    prm = red.parametros
    s = _Secciones()
    fecha = d.fecha or _dt.date.today().strftime("%d/%m/%Y")
    titulo = d.proyecto or prm.nombre or "Proyecto de riego"

    s.html(f"<h1>Memoria de cálculo hidráulico</h1><h3>{esc(titulo)}</h3>")
    meta = [("Fecha", fecha)]
    if d.autor:
        meta.append(("Responsable", d.autor))
    if d.motor:
        meta.append(("Cálculo", d.motor))
    s.html(_tabla(meta, ["Dato", "Valor"], ["left", "left"]))

    # cada apartado, en su función (0.126.0): antes eran 480 líneas seguidas
    _memoria_criterios(s, d, red, prm)
    _memoria_agronomia(s, d, red, prm)
    _memoria_red(s, d, red, prm)
    hay_resultados = _memoria_hidraulica(s, d, red, prm)
    _memoria_subunidades(s, d, red, prm)
    _memoria_lavado(s, d, red, prm)
    _memoria_reguladoras(s, d, red, prm)
    _memoria_dda_pda(s, d, red, prm)
    _memoria_turnos(s, d, red, prm)
    _memoria_bombeo(s, d, red, prm)
    _memoria_verificaciones(s, d, red, prm, hay_resultados)
    _memoria_metrado(s, d, red, prm)
    _memoria_costos(s, d, red, prm)
    _memoria_avisos(s, d, red, prm)

    s.p(f"Generado con AGROFT Riego el {fecha}.", "nota")
    return (
        "<html><head><meta charset='utf-8'>" + _ESTILO + "</head><body>"
        + "".join(s.partes) + "</body></html>"
    )

def _memoria_criterios(s, d, red, prm) -> None:
    """Criterios de diseño: modelo, pérdidas, límites y protección."""
    s.titulo("Criterios de diseño")
    metodo = "Hazen-Williams" if prm.metodo_perdida == "HW" else "Darcy-Weisbach (Swamee-Jain)"
    criterios = [
        ("Pérdida de carga continua", metodo),
        ("Pérdidas locales",
         (f"{prm.factor_perdidas_locales * 100:g} % de la continua"
          + (f"; en laterales {prm.factor_locales_lateral * 100:g} %"
             if getattr(prm, "factor_locales_lateral", -1.0) >= 0 else ""))
         if prm.incluir_perdidas_locales else "no se consideran"),
        ("Velocidad admisible", f"{prm.v_min:g} a {prm.v_max:g} m/s"),
        ("Variación de caudal admisible en la subunidad",
         f"{prm.tolerancia_caudal * 100:g} %"),
        ("Reparto de la variación de presión (lateral / portalateral)",
         f"{getattr(prm, 'reparto_lateral', 0.55) * 100:.0f} % / "
         f"{100 - getattr(prm, 'reparto_lateral', 0.55) * 100:.0f} %"),
        ("Modelo de demanda", red.modelo_demanda_efectivo()),
        ("Eficiencia bomba / motor",
         f"{prm.eficiencia_bomba * 100:g} % / {prm.eficiencia_motor * 100:g} %"),
        ("Margen de seguridad en la ADT", adt_mod.texto_margen(prm)),
    ]
    if any(getattr(n.emisor, "autocompensante", False) for n in red.emisores()
           if n.emisor is not None):
        criterios.append((
            "Presión exigida a los autocompensantes",
            f"la mínima de su rango más {getattr(prm, 'margen_autocompensante', 2.0):g} m "
            "(sin pasar de la nominal)"))
    if d.reajuste_consignas is not None:
        criterios.append((
            "Consignas de las reguladoras",
            "se reajustan tras cada cálculo a lo que pide cada subunidad"
            if d.reajuste_consignas else "las de la capa, sin reajustar"))
    proteccion = {
        "ninguna": "ninguna",
        "ventosas": "ventosas anti-golpe",
        "calderin": "calderín antiariete",
        "calderin_ventosas": "calderín antiariete y ventosas anti-golpe",
    }.get(getattr(prm, "proteccion_ariete", "ninguna") or "ninguna", "ninguna")
    criterios.append((
        "Protección antiariete",
        f"{proteccion}; presión mínima admitida en el transitorio "
        f"{getattr(prm, 'presion_min_transitorio', 2.0):g} m"))
    s.html(_tabla(criterios, ["Criterio", "Valor"], ["left", "left"]))


def _memoria_agronomia(s, d, red, prm) -> None:
    """Lo agronómico, si se calculó."""
    agro = d.res_agronomia
    if agro is not None and getattr(agro, "ok", True) and hasattr(agro, "filas"):
        s.titulo("Diseño agronómico")
        secciones = list(d.resumen_agronomia or ())
        if not secciones:
            from . import agronomia as agro_mod

            secciones = agro_mod.resumen(agro) if getattr(agro, "datos", None) else []
        if secciones:
            for sec in secciones:
                s.p(f"<b>{esc(sec.titulo)}</b>")
                s.html(_tabla(sec.filas, ["Concepto", "Valor", "Unidad"],
                              ["left", "right", "left"]))
        else:
            s.html(_tabla(agro.filas(), ["Concepto", "Valor", "Unidad"],
                          ["left", "right", "left"]))
        for a in getattr(agro, "alertas", []) or []:
            s.p(esc(a), "mal")


def _memoria_red(s, d, red, prm) -> None:
    """Qué hay en la red: nodos, tramos, emisores y tuberías."""
    s.titulo("Descripción de la red")
    por_tipo = {}
    for t in red.tuberias():
        clave = getattr(t.tipo, "value", str(t.tipo))
        por_tipo[clave] = por_tipo.get(clave, 0.0) + t.longitud
    filas = [
        ("Nodos", f"{len(red.nodos)}"),
        ("Emisores", f"{len(red.emisores())}"),
        ("Tramos de tubería", f"{len(red.tuberias())}"),
        ("Bombas", f"{len(red.bombas())}"),
        ("Válvulas", f"{len(red.valvulas())}"),
        ("Caudal de diseño", f"{red.caudal_total_m3s() * 1000:.2f} L/s"),
    ]
    for tipo in ("impulsion", "matriz", "secundaria", "portalateral", "lateral"):
        if tipo in por_tipo:
            filas.append((f"Longitud de {tipo}", f"{por_tipo[tipo]:,.1f} m"))
    s.html(_tabla(filas, ["Elemento", "Cantidad"]))
    emisores = {}
    for n in red.emisores():
        if n.emisor is not None:
            # un nodo puede agrupar N emisores: se cuentan los reales y se
            # describe uno solo
            k = emisores_mod.n_emisores(n)
            uno = n.emisor.escalado(n.emisor.q_nom_lh / k) if k > 1 else n.emisor
            emisores.setdefault(n.emisor.nombre, [uno, 0])[1] += k

    def ecuacion(e):
        if e.tiene_curva:
            return f"curva del fabricante ({len(e.curva)} puntos)"
        return f"q = {e.k:g}·H^{e.x:g}"

    if emisores:
        s.html("<h3>Emisores</h3>")
        s.html(_tabla(
            [(e.nombre, cuantos, _n(e.q_nom_lh, 2), _n(e.p_nom_mca, 1),
              f"{_n(e.p_min_mca, 1)} a {_n(e.p_max_mca, 1)}", ecuacion(e))
             for e, cuantos in emisores.values()],
            ["Modelo", "Unidades", "q nom (L/h)", "P nom (m)", "Rango (m)", "Ecuación"],
        ))
        for e, _c in emisores.values():
            if getattr(e, "referido_lateral", False) and e.tiene_montaje:
                s.p(f"{esc(e.nombre)} va sobre estaca: boquilla a {e.altura_m:g} m del lateral, "
                    f"microtubo de {e.tubo_largo_m:g} m y DI {e.tubo_di_mm:g} mm (K = {e.tubo_k:g}). "
                    "Las presiones de la tabla son las que hacen falta en el lateral, con esa "
                    "altura y la pérdida del microtubo ya sumadas.", "nota")
            if e.tiene_curva:
                s.p(f"Curva de {esc(e.nombre)}: "
                    + "; ".join(f"{h:g} m → {q:g} L/h" for h, q in e.curva), "nota")


def _memoria_hidraulica(s, d, red, prm) -> bool:
    """Resultados hidráulicos. Devuelve si la red está calculada."""
    rs = d.res_solver
    hay_resultados = any(n.presion is not None for n in red.nodos.values())
    if hay_resultados:
        s.titulo("Resultados hidráulicos")
        filas = []
        if rs is not None:
            filas += [
                ("Presión mínima en consumo", f"{rs.presion_min:.2f} m ({rs.nodo_critico})"),
                ("Presión máxima en consumo", f"{rs.presion_max:.2f} m"),
                ("Caudal entregado", f"{rs.caudal_total_m3s * 1000:.2f} L/s"),
            ]
            if rs.cu and not getattr(rs, "uniformidad_impuesta", False):
                filas += [
                    ("CU de Christiansen", f"{rs.cu:.1f} %"),
                    ("DU del cuarto bajo", f"{rs.du:.1f} %"),
                    ("Variación de caudal", f"{rs.qvar:.1f} %"),
                ]
            if rs.emisores_bajo_minimo:
                filas.append(("Emisores bajo su presión mínima",
                              f"{rs.emisores_bajo_minimo} de {rs.emisores_totales}"))
        s.html(_tabla(filas, ["Resultado", "Valor"], ["left", "left"]))

        s.html("<h3>Resumen por tipo de tubería</h3>")
        resumen = []
        for tipo in TipoTramo:
            tramos = [t for t in red.tuberias() if t.tipo == tipo and t.velocidad is not None]
            if not tramos:
                continue
            vmax = max(tramos, key=lambda t: t.velocidad or 0)
            jmax = max(tramos, key=lambda t: t.grad_hidraulico or 0)
            resumen.append((tipo.value, len(tramos), f"{vmax.velocidad:.2f} ({vmax.id})",
                            f"{(jmax.grad_hidraulico or 0):.1f} ({jmax.id})"))
        s.html(_tabla(resumen, ["Tipo", "Tramos", "V máx m/s (tramo)",
                                "J máx m/km (tramo)"]))

        conduccion = [t for t in red.tuberias()
                      if t.tipo != TipoTramo.LATERAL and t.velocidad is not None]
        if conduccion:
            s.html("<h3>Tuberías de conducción y distribución</h3>")
            s.p("Los laterales se resumen arriba por tipo; aquí van todas las demás.",
                "nota")
            from .tablas import clave_natural

            # orden natural: M2 antes que M10, como se lee en el plano
            conduccion.sort(key=lambda t: (getattr(t.tipo, "value", ""), clave_natural(t.id)))
            recortado = conduccion[: d.max_filas_tramos]
            s.html(_tabla(
                [(t.id, t.tipo.value, t.tuberia.etiqueta() if t.tuberia else "",
                  _n(t.longitud, 1), _n(t.tuberia.di_mm if t.tuberia else None, 1),
                  _n(t.caudal_ls, 2), _n(t.velocidad, 2), _n(t.hf, 2),
                  _n(t.grad_hidraulico, 1))
                 for t in recortado],
                ["Tramo", "Tipo", "Tubería", "L (m)", "DI (mm)", "Q (L/s)", "V (m/s)",
                 "hf (m)", "J (m/km)"],
                ["left", "left", "left"] + ["right"] * 6,
            ))
            if len(conduccion) > len(recortado):
                s.p(f"… y {len(conduccion) - len(recortado)} tramos más.", "nota")

        estados = emisores_mod.resumir(red)
        ue = getattr(rs, "uniformidad_emision", None) if rs is not None else None
        if ue is None:
            ue = emisores_mod.uniformidad_emision(
                red, getattr(prm, "emisores_por_planta", 1))
        if estados.total or ue is not None:
            s.html("<h3>Emisores: banda de presión y uniformidad</h3>")
            filas_em = []
            if estados.total:
                for est in emisores_mod.ESTADOS:
                    filas_em.append((f"Emisores {est}", f"{estados.cuenta[est]} de "
                                     f"{estados.total}"))
            if ue is not None:
                filas_em += [
                    ("Uniformidad de emisión (Keller y Karmeli)",
                     f"{ue.ue:.1f} % ({ue.calificacion})"),
                    ("CV de fabricación / emisores por planta", f"{ue.cv:.2f} / {ue.n}"),
                    ("q mín / q medio", f"{ue.q_min_lh:.3f} / {ue.q_med_lh:.3f} L/h"),
                ]
            s.html(_tabla(filas_em, ["Concepto", "Valor"], ["left", "left"]))
            if ue is not None:
                s.p("UE = 100 · (1 − 1.27 · CV / √n) · q mín / q medio. Con goteros "
                    "autocompensantes el CU hidráulico sale casi siempre 100 %; lo que "
                    "manda es la variación de fabricación."
                    + (" Hay modelos con CV distinto: se usó el mayor." if ue.varios_cv else ""),
                    "nota")
            aviso_max = emisores_mod.mensaje_sobre_maximo(estados)
            if aviso_max:
                s.p(esc(aviso_max), "mal")

        consumo = sorted(
            (n for n in red.nodos.values() if n.es_consumo and n.presion is not None),
            key=lambda n: n.presion,
        )[:10]
        if consumo:
            s.html("<h3>Nodos de consumo más desfavorables</h3>")
            s.html(_tabla(
                [(n.id, n.tipo.value, _n(n.cota, 2), _n(n.carga, 2), _n(n.presion, 2),
                  _n(n.caudal_emitido_lh, 2))
                 for n in consumo],
                ["Nodo", "Tipo", "Cota (m)", "Carga (m)", "Presión (m)", "q (L/h)"],
            ))
    return hay_resultados


def _memoria_subunidades(s, d, red, prm) -> None:
    """Uniformidad de las subunidades."""
    subunidades = [x for x in (d.subunidades or []) if x.p_min is not None]
    if subunidades:
        from . import subunidades as su_mod

        s.titulo("Subunidades y tolerancia de caudal")
        s.p("La variación de caudal admitida entre emisores de una subunidad se "
            "traduce en una de presión, ΔH = (Δq/q)/x · H a la presión nominal (en un "
            "autocompensante, el ancho de su banda de regulación), y se reparte entre "
            "el lateral y el portalateral. El caudal de cada emisor se recalcula con su "
            "ley (o la curva del fabricante) a la presión mínima y máxima de la "
            "subunidad: esa variación es la que decide.")
        s.html(_borde(su_mod.tabla_html(subunidades)))
        malas = [x for x in subunidades if x.problema]
        for x in malas[:20]:
            s.p(f"<b>{esc(x.id)}</b>: " + " ".join(esc(n) for n in x.notas), "mal")
        if len(malas) > 20:
            s.p(f"…y {len(malas) - 20} subunidades más que no cumplen.", "mal")


def _memoria_lavado(s, d, red, prm) -> None:
    """Lavado de laterales."""
    if d.lavado is not None and getattr(d.lavado, "subunidades", None):
        from . import lavado as lavado_mod

        s.titulo("Lavado de laterales")
        s.p(f"Al abrir el final de cada lateral el agua debe ir al menos a "
            f"{d.lavado.velocidad:g} m/s para arrastrar los sedimentos (ASABE EP405). El "
            "lateral lleva entonces el caudal de lavado por todo su largo además del de "
            "sus emisores; la presión necesaria a la entrada suma la pérdida de ese "
            f"caudal, el desnivel y {lavado_mod.PRESION_SALIDA:g} m de la válvula de "
            "lavado y la descarga.")
        s.html(_borde(lavado_mod.tabla_html(d.lavado).split("</h3>", 1)[-1]))


def _memoria_reguladoras(s, d, red, prm) -> None:
    """Válvulas reguladoras propuestas."""
    if d.reguladoras is not None and getattr(d.reguladoras, "reguladoras", None):
        from . import reguladoras as reg_mod

        s.titulo("Reguladoras de presión")
        s.p("A la entrada de cada subunidad a la que le sobra presión se propone una "
            "válvula reductora (PRV). La consigna es la presión que necesita la "
            "subunidad (con autocompensantes, la que deja al emisor más desfavorable "
            "en su mínima de compensación más el margen del proyecto; si no, más "
            f"{reg_mod.MARGEN_M:g} m), sin redondear; el "
            f"diámetro, el menor con el que el agua no pasa de {reg_mod.V_MAX_VALVULA:g} m/s.")
        s.html(_borde(reg_mod.tabla_html(d.reguladoras).split("</h3>", 1)[-1]))


def _memoria_dda_pda(s, d, red, prm) -> None:
    """Comparación por demanda y dependiente de la presión."""
    if d.comparacion is not None and getattr(d.comparacion, "ok", False):
        s.titulo("Comparación DDA y PDA")
        s.p("La red se calculó dos veces: por demanda (DDA), donde cada consumo recibe "
            "su caudal y la presión es la que resulte, y dependiente de la presión "
            "(PDA), donde cada consumo entrega lo que su presión le permite. La "
            "diferencia es el caudal que la red deja de entregar."
            + (" Con turnos, cada turno se calcula con solo sus subunidades abiertas."
               if hasattr(d.comparacion, "por_turno") else ""))
        s.html(_borde(comparar_mod.tabla_html(d.comparacion)))


def _memoria_turnos(s, d, red, prm) -> None:
    """Programa de riego por turnos."""
    if d.plan_turnos is not None:
        from . import turnos as turnos_mod

        s.titulo("Turnos de riego")
        html = turnos_mod.informe_html(d.plan_turnos, list(d.resultados_turnos or []))
        s.html(_borde(html.replace("<h3>Turnos de riego</h3>", "")))


def _memoria_bombeo(s, d, red, prm) -> None:
    """ADT, bomba, variador, cabezal, succión y clase de tubería."""
    adt = d.res_adt
    if adt is not None and getattr(adt, "componentes", None):
        s.titulo("Altura dinámica total y bombeo")
        filas = [(c.concepto, _n(c.valor, 2), c.detalle) for c in adt.componentes]
        filas.append(("ADT", _n(adt.adt, 2), ""))
        s.html(_tabla(filas, ["Concepto", "m.c.a.", "Detalle"], ["left", "right", "left"]))
        s.html(_tabla([
            ("Caudal", f"{adt.caudal_ls:.2f} L/s ({adt.caudal_m3h:.2f} m³/h)"),
            ("Potencia al eje", f"{adt.potencia_eje_kw:.2f} kW ({adt.potencia_hp:.2f} HP)"),
            ("Potencia del motor", f"{adt.potencia_motor_kw:.2f} kW"),
            ("Energía anual", f"{adt.energia_kwh_anio:,.0f} kWh"),
        ], ["Resultado", "Valor"], ["left", "left"]))
        if d.adt_turnos:
            s.html("<h3>ADT por turno</h3>")
            s.p("Con riego por turnos la bomba ve un turno cada vez. La ADT de arriba "
                f"es la del turno T{d.turno_diseno}, el que más potencia le pide "
                "(mayor caudal por altura); la bomba tiene que poder con todos.")
            s.html(_tabla(
                [(f"T{n}" + (" (diseño)" if n == d.turno_diseno else ""),
                  _n(r.caudal_ls, 2), _n(r.adt, 2), _n(r.potencia_eje_kw, 2), r.nodo_critico)
                 for n, r in sorted(d.adt_turnos, key=lambda t: t[0])],
                ["Turno", "Q (L/s)", "ADT (m)", "P eje (kW)", "Nodo crítico"],
                ["left", "right", "right", "right", "left"],
            ))
        if d.bombas_sugeridas:
            s.html("<h3>Bombas del catálogo que cumplen</h3>")
            s.html(_tabla(
                [(c.curva.nombre, _n(c.curva.potencia_kw, 2),
                  f"{100 * c.peor_desvio:+.0f} %", f"{100 * c.mayor_desvio:+.0f} %")
                 for c in d.bombas_sugeridas],
                ["Modelo", "Motor (kW)", "Caudal en el turno más justo",
                 "Caudal en el más holgado"],
                ["left", "right", "right", "right"],
            ))
            s.p("Porcentaje sobre el caudal de diseño de cada turno, cruzando la curva "
                "de la bomba con la del sistema. Compruebe el NPSH y el rendimiento "
                "en la ficha del fabricante.", "nota")

    if d.cabezal is not None and getattr(d.cabezal, "filas", None):
        from . import cabezal as cabezal_mod

        s.titulo("Cabezal de riego")
        s.p("La ADT se toma con los filtros sucios, justo antes del retrolavado, que es "
            "como trabaja la bomba en lo peor. La válvula del cabezal en la red lleva la "
            "misma pérdida en función del caudal.")
        html = cabezal_mod.revision_html(d.cabezal, d.moneda)
        s.html(_borde(html.replace(f"<h3>El cabezal a {d.cabezal.q_ls:.1f} L/s</h3>",
                                   f"<p>Al caudal de diseño, {d.cabezal.q_ls:.1f} L/s:</p>")
                      .replace("<h4>", "<h3>").replace("</h4>", "</h3>")))

    if d.variador is not None and getattr(d.variador, "filas", None):
        from . import variador as var_mod

        s.titulo("Bomba con variador de velocidad")
        s.html(_borde(var_mod.texto(d.variador, d.moneda)
                      .replace("<h3>Bomba con variador de velocidad</h3>", "")))

    if d.escenario_variador is not None and getattr(d.escenario_variador, "filas", None):
        from . import variador as var_mod

        s.titulo("Escenario con variador de frecuencia")
        s.html(_borde(var_mod.texto_escenario(d.escenario_variador)
                      .replace("<h3>Escenario con variador de frecuencia</h3>", "")
                      .replace("<h4>", "<h3>").replace("</h4>", "</h3>")))
    elif d.nota_variador:
        s.titulo("Variador de frecuencia")
        s.p("El cálculo por turnos se hizo con variador de frecuencia: en cada turno la "
            "bomba gira a la velocidad que da justo su ADT. " + d.nota_variador + ".")

    if d.clases is not None and getattr(d.clases, "cambios", None):
        from . import clases as cl_mod

        s.titulo("Clase de tubería")
        s.html(_borde(cl_mod.tabla_html(d.clases, d.moneda)
                      .replace("<h3>Clase de tubería que pide cada tramo</h3>", "")))

    if d.npsh is not None and getattr(d.npsh, "puntos", None):
        _seccion_npsh(s, d.npsh)
    if d.ventosas is not None and getattr(d.ventosas, "accesorios", None):
        s.titulo("Ventosas y purgas")
        s.p("Ventosa de triple efecto en cada punto alto de la conducción, a la "
            "salida de la bomba, donde la subida se suaviza o la bajada se acentúa "
            "y cada cierta distancia en los tramos largos; purga en cada punto bajo "
            "y al final de las líneas ciegas. Sale del perfil del terreno a lo "
            "largo de la tubería.")
        s.html(_tabla(
            [(a.descripcion, a.motivo, a.tramo, _n(a.distancia_m, 0), _n(a.cota, 2))
             for a in d.ventosas.accesorios],
            ["Accesorio", "Por qué", "Tramo", "Distancia (m)", "Cota (m)"],
            ["left", "left", "left", "right", "right"],
        ))
        for m in d.ventosas.mensajes:
            s.p(m, "nota")


def _memoria_verificaciones(s, d, red, prm, hay_resultados) -> None:
    """Presión nominal, golpe de ariete, transitorio y ventosas."""
    filas_pn = pres_mod.verificar_pn(red, turnos=list(d.redes_turnos or ()) or None)
    if filas_pn:
        s.titulo("Verificación de la presión nominal")
        s.p("Cada tubería se compara con la presión de su clase en dos situaciones: "
            "en marcha, con las presiones calculadas (con turnos, la mayor que le toca en "
            "cualquiera de ellos), y con la red parada y la bomba "
            "en cierre (válvulas de las subunidades cerradas, caudal cero), que suele ser la "
            "más exigente en la parte baja del terreno. 1 bar = "
            f"{pres_mod.BAR_A_MCA} m.c.a.")
        nota_parada = pres_mod.nota_variador(red, list(d.redes_turnos or ())) \
            if d.redes_turnos else ""
        if nota_parada:
            s.p(nota_parada, "nota")
        alivios = pres_mod.alivios_de(red)
        if alivios:
            s.p("La red parada cuenta con válvula de alivio en "
                + ", ".join(f"{esc(n)} (tarada a {t:g} m)" for n, t in alivios.items())
                + ": la presión de ese nudo no pasa del tarado.", "nota")
        malas = [f for f in filas_pn if f.excede_trabajo or f.excede_estatica]
        if malas:
            s.p(f"<b>{len(malas)} tubería(s) pasan su presión nominal.</b>", "mal")
            s.html(_borde(pres_mod.tabla_html(filas_pn, solo_problemas=True)))
        else:
            s.p(f"Las {len(filas_pn)} tuberías con clase conocida trabajan dentro de su "
                "presión nominal. Las más cargadas:")
            s.html(_borde(pres_mod.tabla_html(
                sorted(filas_pn, key=lambda f: -f.uso_pct)[:10])))

    escenarios = d.escenarios_ariete
    if escenarios is None and hay_resultados:
        escenarios = ariete_mod.analizar(red, d.tiempo_cierre)
    if escenarios:
        s.titulo("Golpe de ariete")
        s.p("Celeridad por la fórmula de Korteweg; sobrepresión de Joukowsky "
            "(ΔH = a·v/g) si la maniobra dura menos que 2L/a y de Michaud "
            "(ΔH = 2·L·v/(g·T)) si dura más. El tiempo de parada de la bomba sale de "
            f"Mendiluce; el cierre de válvula se supone de {d.tiempo_cierre:g} s. "
            + ("Es la estimación de diseño; la simulación del transitorio va después."
               if d.transitorio is not None else
               "Es una estimación de diseño, no un análisis de transitorios."))
        s.html(_borde(ariete_mod.tabla_html(escenarios)))
        if d.transitorio is None:
            for m in ariete_mod.mensajes(escenarios):
                s.p(esc(m), "mal")
    tr = d.transitorio
    if tr is not None and getattr(tr, "puntos", None):
        from . import transitorio as tr_mod

        if not escenarios:
            s.titulo("Golpe de ariete")
        s.html("<h3>Transitorio simulado</h3>")
        s.p("La estimación de arriba se comprobó simulando la parada de la bomba por el "
            "método de las características: presión máxima y mínima punto a punto en la "
            "conducción principal, con la protección del proyecto.")
        if len(d.transitorio_turnos) > 1:
            s.html(_tabla(
                [(et, _n(largo, 0), _n(pmin, 1), _n(pmax, 1), str(nsep),
                  _n(cal, 0, "") if cal is not None else "")
                 for et, largo, pmin, pmax, nsep, cal in d.transitorio_turnos],
                ["Turno", "Conducción (m)", "P mín (m)", "P máx (m)",
                 "Puntos con separación", "Agua que le queda al calderín (L)"],
                ["left", "right", "right", "right", "right", "right"]))
            if d.transitorio_peor:
                s.p(f"El detalle es el del peor, {esc(d.transitorio_peor)}.")
        if d.transitorio_calderin_l:
            s.p(f"<b>Calderín antiariete de unos {d.transitorio_calderin_l:.0f} L</b>, el "
                "más chico con el que, simulado, ningún turno lo vacía ni baja de "
                f"{getattr(prm, 'presion_min_transitorio', 2.0):g} m.")
        s.html(_borde(tr_mod.texto(tr, d.pn_min)
                      .replace("<h3>Golpe de ariete simulado (parada de la bomba)</h3>", "")))


def _memoria_metrado(s, d, red, prm) -> None:
    """Metrado de tuberías y accesorios."""
    met = d.metrado if d.metrado is not None else metrado_mod.calcular(red)
    if met.partidas:
        s.titulo("Metrado")
        s.html(_borde(metrado_mod.tabla_html(met, d.moneda)))


def _memoria_costos(s, d, red, prm) -> None:
    """Costos y energía."""
    if d.economia is not None:
        from . import economia as eco_mod

        s.titulo("Costos y energía")
        s.p(f"Inversión anualizada con una tasa del {prm.tasa_interes * 100:g} % en "
            f"{prm.vida_util_anios} años; energía a {prm.tarifa_energia:g} {d.moneda} "
            "por kWh. El diámetro económico de cada tramo de la conducción es el que "
            "hace mínima la anualidad de la tubería más la energía que su pérdida le "
            "cuesta a la bomba, contada solo cuando el tramo está en la ruta crítica.")
        s.html(_borde(eco_mod.tabla_html(d.economia, d.moneda)))


def _memoria_avisos(s, d, red, prm) -> None:
    """Observaciones del proyecto."""
    if d.avisos:
        s.titulo("Observaciones")
        s.html("<ul>" + "".join(f"<li>{esc(a)}</li>" for a in d.avisos) + "</ul>")


def _seccion_npsh(s, res) -> None:
    """Succión y NPSH: la tubería, el balance y cada punto de funcionamiento."""
    from . import npsh as npsh_mod

    linea = res.linea
    s.titulo("Succión y NPSH")
    s.p("El NPSH disponible es lo que la instalación le deja a la bomba para no "
        "cavitar: la presión atmosférica del sitio, menos la de vapor del agua, "
        "menos la altura de aspiración y la pérdida en la succión, que crece con "
        "el cuadrado del caudal. Se comprueba en el punto de funcionamiento de "
        "cada turno, porque la bomba cavita donde más caudal da, no en el diseño.")
    if linea.perdida_fija is not None:
        tuberia = f"pérdida tecleada a mano, {linea.perdida_fija:.2f} m"
    else:
        tuberia = (f"DI {linea.di_mm:g} mm, {linea.longitud_m:g} m de {linea.material}, "
                   f"ΣK = {linea.k_total():.2f}")
    s.html(_tabla([
        ("Tubería de succión", tuberia),
        ("Eje de la bomba sobre el agua", f"{linea.altura_eje_m:.2f} m"),
        ("Presión atmosférica", f"{npsh_mod.presion_atmosferica_mca(linea.altitud_m):.2f} m "
                                f"(a {linea.altitud_m:.0f} m.s.n.m.)"),
        ("Presión de vapor", f"{npsh_mod.presion_vapor_mca(linea.temperatura_c):.2f} m "
                             f"(agua a {linea.temperatura_c:.0f} °C)"),
    ], ["Dato", "Valor"], ["left", "left"]))
    s.html(_tabla(
        [(p.etiqueta, _n(p.caudal_m3s * 1000, 2), _n(linea.perdida(p.caudal_m3s), 2),
          _n(p.npsh_d, 2), _n(p.npsh_r, 2) if p.npsh_r > 0 else "sin dato",
          _n(p.margen, 2) if p.margen is not None else "")
         for p in res.puntos],
        ["Punto", "Q (L/s)", "hf succión (m)", "NPSHd (m)", "NPSHr (m)", "Margen (m)"],
        ["left", "right", "right", "right", "right", "right"],
    ))
    for m in res.mensajes:
        s.p(m, "nota")
