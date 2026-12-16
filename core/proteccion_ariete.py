"""Comparar formas de proteger la conducción contra la parada de la bomba.

Puro Python: no importa nada de QGIS.

Con la simulación de `transitorio` (método de las características) se prueban,
turno por turno, las protecciones que no son el calderín:

* **Más ventosas** anti-golpe en la zona donde la presión baja de cero, cada
  vez más juntas, hasta que la presión mínima no pase de −1 m (una ventosa
  admite aire al bajar de la atmosférica y la presión queda algo por debajo,
  lo que pide el orificio para que entre: no deja la línea con presión positiva).
* **Tanque unidireccional**: un depósito abierto en un punto de la segunda
  mitad, con la lámina unos metros por encima del terreno (siempre por debajo de
  la piezométrica de marcha, para que la retención esté cerrada). Se prueba en
  varios puntos, se queda el que deja la presión mínima más alta y se mide cuánta
  agua entrega: el tanque se dimensiona con un 50 por ciento más.
* **Volante de inercia**: alarga el tiempo de parada de la bomba. Se busca el
  más corto con el que la presión mínima no baja del criterio del proyecto y
  se traduce en la inercia que hay que añadir al grupo (I ≈ P·T/ω²) y en un
  disco de acero de ese momento de inercia.

La búsqueda se hace en el turno más desfavorable sin protección y lo elegido
se comprueba en todos los turnos.

El tanque y el volante se prueban **con las ventosas ubicadas**, si las hay:
después de la parada la línea se vacía por las subunidades más bajas y, en una
conducción que sube, el extremo alto queda en vacío por mucho que se frene la
bomba. Eso no es golpe de ariete y lo resuelven las ventosas de los puntos
altos, que van siempre (0.113.1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

from . import transitorio as tr
from .i18n import tr as traducir
from .i18n import tr as traducir

#: presión mínima admisible con ventosas: admiten aire al bajar de la atmosférica
P_MIN_VENTOSAS = -1.0
#: veces la inercia del grupo que se prueban como volante
VECES_INERCIA = (1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0)
ESPACIADOS = (150.0, 100.0, 75.0, 50.0, 30.0)
#: lámina del tanque sobre el terreno, m (torre baja), y margen bajo la piezométrica
ALTURA_TANQUE = 6.0
MARGEN_TANQUE = 3.0
ALTO_AGUA_TANQUE = 2.0
#: tiempos de parada a probar, en veces el de ida y vuelta de la onda (2L/a)
VECES_2LA = (1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0)
RHO_ACERO = 7850.0
RADIO_VOLANTE = 0.30     # m


@dataclass
class Caso:
    """Un turno: su red calculada y su escenario de parada (ariete)."""

    etiqueta: str
    red: object
    escenario: object
    ventosas: Sequence[Tuple[str, float, float]] = ()


@dataclass
class Opcion:
    nombre: str
    dimension: str = ""
    #: (turno, p mín, s de la p mín, puntos con separación)
    por_turno: List[Tuple[str, float, float, int]] = field(default_factory=list)
    cumple: bool = False
    nota: str = ""

    @property
    def p_min(self) -> Optional[float]:
        return min((p for _t, p, _s, _n in self.por_turno), default=None)

    @property
    def separacion(self) -> int:
        return sum(n for *_x, n in self.por_turno)


@dataclass
class Comparacion:
    opciones: List[Opcion] = field(default_factory=list)
    critico: str = ""
    criterio: float = 2.0
    mensajes: List[str] = field(default_factory=list)


def _resumen(res: tr.ResultadoTransitorio) -> Tuple[float, float, int]:
    e = res.p_min
    return (e.p_min, e.s, len(res.separacion)) if e is not None else (float("nan"), 0.0, 0)


def _largo(res) -> float:
    return res.puntos[-1].s if res.puntos else 0.0


def _todos(casos, nombre, dimension, criterio, **kw) -> Opcion:
    """La opción simulada en todos los turnos. Con `con_ventosas`, cumple con la
    mínima de las ventosas (−1 m) y no con el criterio del proyecto."""
    op = Opcion(nombre, dimension)
    for c in casos:
        res = tr.simular(c.red, c.escenario, None, c.ventosas, con_calderin=False, **kw)
        p, s, n = _resumen(res)
        op.por_turno.append((c.etiqueta, p, s, n))
        if kw.get("tanques") and res.tanques and any(v for *_x, v in res.tanques):
            op.nota = traducir("el tanque se vacía en algún turno: hace falta más volumen")
    if kw.get("con_ventosas"):
        criterio = min(criterio, P_MIN_VENTOSAS)
    op.cumple = op.p_min is not None and op.p_min >= criterio and op.separacion == 0
    return op


def comparar(casos: Sequence[Caso], criterio: float = 2.0,
             potencia_kw: float = 0.0, rpm: float = 0.0,
             avance: Optional[Callable[[str], None]] = None) -> Comparacion:
    """Prueba las tres protecciones en el turno crítico y las comprueba en todos."""
    salida = Comparacion(criterio=criterio)
    if not casos:
        salida.mensajes.append(traducir("No hay turnos con una parada de bomba que simular."))
        return salida

    def aviso(t):
        if avance is not None:
            avance(t)

    # --- sin protección: el turno crítico -------------------------------------
    aviso("Sin protección…")
    base = Opcion("Sin protección")
    sin = {}
    for c in casos:
        res = tr.simular(c.red, c.escenario, None, (), con_calderin=False)
        sin[c.etiqueta] = res
        p, s, n = _resumen(res)
        base.por_turno.append((c.etiqueta, p, s, n))
    base.cumple = base.p_min >= criterio and base.separacion == 0
    salida.opciones.append(base)
    # el que más baja y, a igual mínima (todos al vapor), el de más separación
    critico = min(casos, key=lambda c: (_resumen(sin[c.etiqueta])[0],
                                        -_resumen(sin[c.etiqueta])[2]))
    salida.critico = critico.etiqueta
    res_c = sin[critico.etiqueta]
    largo = _largo(res_c)

    # --- ventosas ya ubicadas ---------------------------------------------------
    if any(c.ventosas for c in casos):
        aviso("Ventosas ubicadas…")
        op = _todos(casos, "Ventosas ubicadas", traducir("{len_critico_ventos} en la línea del turno {critico_etiqueta}").format(len_critico_ventos=len(critico.ventosas), critico_etiqueta=critico.etiqueta), P_MIN_VENTOSAS, con_ventosas=True)
        op.cumple = op.p_min >= P_MIN_VENTOSAS and op.separacion == 0
        salida.opciones.append(op)

    # --- más ventosas -----------------------------------------------------------
    aviso("Más ventosas…")
    zona = [e.s for e in res_c.puntos if e.p_min < 0]
    if zona:
        ini, fin = min(zona), max(zona)
        elegido = None
        for paso in ESPACIADOS:
            extra = [ini + k * paso for k in range(int((fin - ini) / paso) + 1)] + [fin]
            res = tr.simular(critico.red, critico.escenario, None, critico.ventosas,
                             con_ventosas=True, con_calderin=False, ventosas_s=extra)
            p, _s, n = _resumen(res)
            elegido = (paso, extra)
            if p >= P_MIN_VENTOSAS and n == 0:
                break
        paso, extra = elegido
        op = Opcion("Más ventosas")
        for c in casos:
            # en cada turno, las de su zona negativa con el mismo espaciado
            z = [e.s for e in sin[c.etiqueta].puntos if e.p_min < 0]
            ex = ([z[0] + k * paso for k in range(int((z[-1] - z[0]) / paso) + 1)] + [z[-1]]
                  if z else [])
            res = tr.simular(c.red, c.escenario, None, c.ventosas, con_ventosas=True,
                             con_calderin=False, ventosas_s=ex)
            op.por_turno.append((c.etiqueta,) + _resumen(res))
        op.dimension = (traducir("{len_extra} anti-golpe cada {paso:g} m entre {ini:.0f} y {fin:.0f} m (turno {critico_etiqueta}), además de las ubicadas").format(len_extra=len(extra), paso=paso, ini=ini, fin=fin, critico_etiqueta=critico.etiqueta))
        op.cumple = op.p_min >= P_MIN_VENTOSAS and op.separacion == 0
        op.nota = ("Una ventosa admite aire cuando la presión baja de la atmosférica: deja la "
                   "línea sin separación, con un vacío leve (lo que pide su orificio para que "
                   "entre el aire), pero no con presión positiva.")
        salida.opciones.append(op)

    # --- tanque unidireccional --------------------------------------------------
    aviso("Tanque unidireccional…")
    candidatos = []
    for f in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        objetivo = largo * f
        e = min(res_c.puntos, key=lambda x: abs(x.s - objetivo))
        p0 = e.h0 - e.z
        if p0 - MARGEN_TANQUE <= 0.5:
            continue
        nivel = e.z + min(ALTURA_TANQUE, p0 - MARGEN_TANQUE)
        candidatos.append((e.s, nivel, e.z))
    # el punto más alto de la segunda mitad, que suele ser el mejor
    alto = max((e for e in res_c.puntos if e.s >= largo * 0.5), key=lambda x: x.z, default=None)
    if alto is not None and alto.h0 - alto.z - MARGEN_TANQUE > 0.5:
        candidatos.append((alto.s, alto.z + min(ALTURA_TANQUE, alto.h0 - alto.z - MARGEN_TANQUE),
                           alto.z))
    mejor = None
    for s_t, nivel, z in candidatos:
        tq = tr.TanqueUnidireccional(s_t, nivel, 1000.0, ALTO_AGUA_TANQUE)
        res = tr.simular(critico.red, critico.escenario, None, critico.ventosas,
                         con_ventosas=bool(critico.ventosas), con_calderin=False, tanques=[tq])
        p, _s, n = _resumen(res)
        usado = max((v for _s2, v, _vac in res.tanques), default=0.0)
        if mejor is None or (n, -p) < (mejor[3], -mejor[2]):
            mejor = (s_t, nivel, p, n, usado, z)
    if mejor is not None:
        s_t, nivel, _p, _n, usado, z = mejor
        volumen = max(1.0, math.ceil(usado * 1.5 * 2) / 2)
        area = volumen / ALTO_AGUA_TANQUE
        tq = tr.TanqueUnidireccional(s_t, nivel, area, ALTO_AGUA_TANQUE)
        con_v = any(c.ventosas for c in casos)
        op = _todos(casos, "Tanque unidireccional" + (" + ventosas ubicadas" if con_v else ""),
                    traducir("{volumen:g} m³ ({area:.1f} m² × {alto_agua_tanque:g} m de agua) a {s_t:.0f} m de la bomba, lámina a {nivel_z:.1f} m sobre el terreno ({nivel:.1f} m s.n.m.)").format(volumen=volumen, area=area, alto_agua_tanque=ALTO_AGUA_TANQUE, s_t=s_t, nivel_z=nivel - z, nivel=nivel), P_MIN_VENTOSAS if con_v else criterio,
                    tanques=[tq], con_ventosas=con_v)
        op.nota = (op.nota or traducir("En el turno {critico_etiqueta} entrega {usado:.2f} m³; se dimensiona con un 50 por ciento más.").format(critico_etiqueta=critico.etiqueta, usado=usado))
        salida.opciones.append(op)
    else:
        salida.mensajes.append(traducir("No hay en la segunda mitad un punto donde la piezométrica "
                               "de marcha deje sitio a un tanque unidireccional."))

    # --- volante de inercia -----------------------------------------------------
    aviso("Volante de inercia…")
    con_v = bool(critico.ventosas)
    objetivo = P_MIN_VENTOSAS if con_v else criterio
    base = tr.simular(critico.red, critico.escenario, None, critico.ventosas,
                      con_ventosas=con_v, con_calderin=False)
    if base.modelo_bomba == "inercia":
        # el grupo se frena con su inercia: el volante es inercia que se suma
        i0 = base.inercia
        elegido, res_e = None, None
        for veces in VECES_INERCIA:
            extra = i0 * veces
            res = tr.simular(critico.red, critico.escenario, None, critico.ventosas,
                             con_ventosas=con_v, con_calderin=False, inercia_extra=extra)
            p, _s, n = _resumen(res)
            elegido, res_e = extra, res
            if p >= objetivo and n == 0:
                break
        con_v = any(c.ventosas for c in casos)
        op = _todos(casos, "Volante de inercia" + (" + ventosas ubicadas" if con_v else ""), "",
                    P_MIN_VENTOSAS if con_v else criterio, inercia_extra=elegido,
                    con_ventosas=con_v)
        masa = 2.0 * elegido / RADIO_VOLANTE ** 2
        espesor = masa / (RHO_ACERO * math.pi * RADIO_VOLANTE ** 2)
        op.dimension = (
            traducir("{elegido:.1f} kg·m² más (el grupo tiene {i0:.2f}{estimada_if_base_i}): disco de acero de {x2_radio_volante_10:.0f} mm de diámetro, {espesor_1000:.0f} mm de espesor y {masa:.0f} kg, a {base_rpm:.0f} rpm; la retención cierra a los {res_e_tiempo_parad:.1f} s (hoy {base_tiempo_parada:.1f} s)").format(elegido=elegido, i0=i0, estimada_if_base_i=', estimada' if base.inercia_estimada else '', x2_radio_volante_10=2 * RADIO_VOLANTE * 1000, espesor_1000=espesor * 1000, masa=masa, base_rpm=base.rpm, res_e_tiempo_parad=res_e.tiempo_parada, base_tiempo_parada=base.tiempo_parada))
        op.nota = (traducir("Simulado frenando el grupo con su inercia y la curva de la bomba. ")
                   + (traducir("La inercia del grupo es estimada (Thorley): pídala al fabricante. ")
                      if base.inercia_estimada else "")
                   + (traducir("Ni con la mayor inercia probada se cumple.") if not op.cumple else ""))
        salida.opciones.append(op)
        return salida
    t0 = critico.escenario.tiempo
    a = getattr(critico.escenario, "celeridad", 0.0) or 0.0
    largo_e = getattr(critico.escenario, "largo", largo) or largo
    t_onda = 2.0 * largo_e / a if a > 0 else 2.0 * t0
    elegido_t = None
    for k in VECES_2LA:
        t = max(t0, k * t_onda)
        if t <= t0 + 1e-9 and k != VECES_2LA[-1]:
            continue
        con_v = bool(critico.ventosas)
        res = tr.simular(critico.red, critico.escenario, None, critico.ventosas,
                         con_ventosas=con_v, con_calderin=False, tiempo_parada=t)
        p, _s, n = _resumen(res)
        elegido_t = t
        if p >= (P_MIN_VENTOSAS if con_v else criterio) and n == 0:
            break
    if elegido_t is not None:
        con_v = any(c.ventosas for c in casos)
        op = _todos(casos, "Volante de inercia" + (" + ventosas ubicadas" if con_v else ""), "",
                    P_MIN_VENTOSAS if con_v else criterio, tiempo_parada=elegido_t,
                    con_ventosas=con_v)
        texto = traducir("parada en {elegido_t:.1f} s (hoy {t0:.1f} s; la onda va y vuelve en {t_onda:.1f} s)").format(elegido_t=elegido_t, t0=t0, t_onda=t_onda)
        if potencia_kw > 0 and rpm > 0:
            w = 2.0 * math.pi * rpm / 60.0
            i_total = potencia_kw * 1000.0 * elegido_t / (w * w)
            i_actual = potencia_kw * 1000.0 * t0 / (w * w)
            i_extra = max(0.0, i_total - i_actual)
            masa = 2.0 * i_extra / RADIO_VOLANTE ** 2
            espesor = masa / (RHO_ACERO * math.pi * RADIO_VOLANTE ** 2)
            texto += (traducir("; inercia a añadir ≈ {i_extra:.1f} kg·m² (disco de acero de {x2_radio_volante_10:.0f} mm de diámetro, {espesor_1000:.0f} mm de espesor y {masa:.0f} kg, a {rpm:.0f} rpm)").format(i_extra=i_extra, x2_radio_volante_10=2 * RADIO_VOLANTE * 1000, espesor_1000=espesor * 1000, masa=masa, rpm=rpm))
            op.nota = (traducir("Inercia estimada con I ≈ P·T/ω² (la energía del giro debe cubrir el "
                       "trabajo de la bomba mientras se para): un orden de magnitud para "
                       "consultarlo con el fabricante del motor."))
        else:
            op.nota = traducir("Sin potencia o rpm de la bomba no se estima la inercia.")
        op.dimension = texto
        salida.opciones.append(op)
    return salida


def tabla_html(c: Comparacion) -> str:
    if not c.opciones:
        return "<p>" + "<br>".join(c.mensajes) + "</p>"
    turnos = [t for t, *_x in c.opciones[0].por_turno]
    cab = (traducir("<tr><th align='left'>Protección</th><th align='left'>Dimensión</th>")
           + "".join(f"<th>P mín {t} (m)</th>" for t in turnos)
           + traducir("<th>Separación</th><th>¿Cumple?</th></tr>"))
    filas = []
    for op in c.opciones:
        estilo = "" if op.cumple else " style='color:#b91c1c'"
        celdas = "".join(f"<td align='right'>{p:.1f}</td>" for _t, p, _s, _n in op.por_turno)
        cumple = "sí" if op.cumple else "no"
        filas.append(f"<tr{estilo}><td><b>{op.nombre}</b></td><td>{op.dimension or '·'}</td>"
                     f"{celdas}<td align='right'>{op.separacion}</td>"
                     f"<td align='center'>{cumple}</td></tr>")
    notas = "".join(f"<li><b>{op.nombre}:</b> {op.nota}</li>" for op in c.opciones if op.nota)
    return (traducir("<p>Turno crítico sin protección: <b>{c_critico}</b>. Criterio: presión mínima de {c_criterio:g} m sin separación de columna (con ventosas, {p_min_ventosas:g} m: admiten aire al bajar de la atmosférica).</p><table cellspacing='0' cellpadding='3'>").format(c_critico=c.critico, c_criterio=c.criterio, p_min_ventosas=P_MIN_VENTOSAS) + cab + "".join(filas) + "</table>"
            + (f"<ul>{notas}</ul>" if notas else "")
            + "".join(f"<p>{m}</p>" for m in c.mensajes)
            + traducir("<p><small>Simulación por el método de las características de la parada de la "
              "bomba por corte de luz, turno por turno. El calderín se compara con «Simular el "
              "ariete…» y la protección «calderín».</small></p>"))
