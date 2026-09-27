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
    plan_turnos: object = None
    resultados_turnos: Sequence = ()
    escenarios_ariete: Optional[List] = None
    tiempo_cierre: float = 10.0
    metrado: object = None
    comparacion: object = None            # core.comparar.Comparacion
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

    # --- criterios --------------------------------------------------------
    s.titulo("Criterios de diseño")
    metodo = "Hazen-Williams" if prm.metodo_perdida == "HW" else "Darcy-Weisbach (Swamee-Jain)"
    criterios = [
        ("Pérdida de carga continua", metodo),
        ("Pérdidas locales",
         f"{prm.factor_perdidas_locales * 100:g} % de la continua"
         if prm.incluir_perdidas_locales else "no se consideran"),
        ("Velocidad admisible", f"{prm.v_min:g} a {prm.v_max:g} m/s"),
        ("Variación de caudal admisible en la subunidad",
         f"{prm.tolerancia_caudal * 100:g} %"),
        ("Modelo de demanda", red.modelo_demanda_efectivo()),
        ("Eficiencia bomba / motor",
         f"{prm.eficiencia_bomba * 100:g} % / {prm.eficiencia_motor * 100:g} %"),
        ("Margen de seguridad en la ADT", f"{prm.margen_seguridad:g} m"),
    ]
    s.html(_tabla(criterios, ["Criterio", "Valor"], ["left", "left"]))

    # --- agronomía --------------------------------------------------------
    agro = d.res_agronomia
    if agro is not None and getattr(agro, "ok", True) and hasattr(agro, "filas"):
        s.titulo("Diseño agronómico")
        s.html(_tabla(agro.filas(), ["Concepto", "Valor", "Unidad"],
                      ["left", "right", "left"]))
        for a in getattr(agro, "alertas", []) or []:
            s.p(esc(a), "mal")

    # --- la red -----------------------------------------------------------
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
            emisores.setdefault(n.emisor.nombre, [n.emisor, 0])[1] += 1
    if emisores:
        s.html("<h3>Emisores</h3>")
        s.html(_tabla(
            [(e.nombre, cuantos, _n(e.q_nom_lh, 2), _n(e.p_nom_mca, 1),
              f"{_n(e.p_min_mca, 1)} a {_n(e.p_max_mca, 1)}", f"q = {e.k:g}·H^{e.x:g}")
             for e, cuantos in emisores.values()],
            ["Modelo", "Unidades", "q nom (L/h)", "P nom (m)", "Rango (m)", "Ecuación"],
        ))

    # --- hidráulica -------------------------------------------------------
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
            conduccion.sort(key=lambda t: (getattr(t.tipo, "value", ""), t.id))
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

    # --- DDA contra PDA ---------------------------------------------------
    if d.comparacion is not None and getattr(d.comparacion, "ok", False):
        s.titulo("Comparación DDA y PDA")
        s.p("La red se calculó dos veces: por demanda (DDA), donde cada consumo recibe "
            "su caudal y la presión es la que resulte, y dependiente de la presión "
            "(PDA), donde cada consumo entrega lo que su presión le permite. La "
            "diferencia es el caudal que la red deja de entregar.")
        s.html(_borde(comparar_mod.tabla_html(d.comparacion)))

    # --- turnos -----------------------------------------------------------
    if d.plan_turnos is not None:
        from . import turnos as turnos_mod

        s.titulo("Turnos de riego")
        html = turnos_mod.informe_html(d.plan_turnos, list(d.resultados_turnos or []))
        s.html(_borde(html.replace("<h3>Turnos de riego</h3>", "")))

    # --- bombeo -----------------------------------------------------------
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

    # --- verificaciones ---------------------------------------------------
    filas_pn = pres_mod.verificar_pn(red)
    if filas_pn:
        s.titulo("Verificación de la presión nominal")
        s.p("Cada tubería se compara con la presión de su clase en dos situaciones: "
            "en marcha, con las presiones calculadas, y con la red parada y la bomba "
            "en cierre (válvulas de sector cerradas, caudal cero), que suele ser la "
            "más exigente en la parte baja del terreno. 1 bar = "
            f"{pres_mod.BAR_A_MCA} m.c.a.")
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
            "Es una estimación de diseño, no un análisis de transitorios.")
        s.html(_borde(ariete_mod.tabla_html(escenarios)))
        for m in ariete_mod.mensajes(escenarios):
            s.p(esc(m), "mal")

    # --- metrado ----------------------------------------------------------
    met = d.metrado if d.metrado is not None else metrado_mod.calcular(red)
    if met.partidas:
        s.titulo("Metrado")
        s.html(_borde(metrado_mod.tabla_html(met, d.moneda)))

    # --- avisos -----------------------------------------------------------
    if d.avisos:
        s.titulo("Observaciones")
        s.html("<ul>" + "".join(f"<li>{esc(a)}</li>" for a in d.avisos) + "</ul>")

    s.p(f"Generado con AGROFT Hidráulica el {fecha}.", "nota")
    return (
        "<html><head><meta charset='utf-8'>" + _ESTILO + "</head><body>"
        + "".join(s.partes) + "</body></html>"
    )
