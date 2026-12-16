"""Altura Dinámica Total (ADT) y selección del equipo de bombeo.

    ADT = Hg_succion + Hg_impulsion + hf_succion + hf_ruta_critica
          + h_locales + h_cabezal + P_operacion_emisor + margen

La ruta crítica se determina desde los resultados de la simulación: es el
camino desde la fuente hasta el nodo de consumo que más altura le pide a la
bomba (cota + presión requerida + pérdidas hasta él, sin lo que quitan a
propósito las reductoras). Sin reductoras es el de menor margen de presión;
con ellas no: dejan a todos los emisores en su presión y el que manda es el que
necesita más aguas arriba de su válvula (desde la 0.82.11).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import bomba as bomba_mod
from . import hidraulica as hyd
from .red import Nodo, Red, TipoNodo, TipoTramo, TipoValvula
from .i18n import tr
from .i18n import tr


@dataclass
class ComponenteADT:
    concepto: str
    valor: float          # m.c.a.
    detalle: str = ""
    # ¿No depende del caudal? El desnivel y la presión de operación son fijos;
    # las pérdidas crecen con Q². La distinción es la que permite trazar la
    # curva resistente del sistema y cruzarla con la de la bomba.
    estatica: bool = True


@dataclass
class ResultadoADT:
    adt: float
    caudal_m3s: float
    componentes: List[ComponenteADT] = field(default_factory=list)
    nodo_critico: str = ""
    ruta_critica: List[str] = field(default_factory=list)
    longitud_ruta: float = 0.0

    # equipo
    potencia_hidraulica_kw: float = 0.0
    potencia_eje_kw: float = 0.0
    potencia_motor_kw: float = 0.0
    potencia_hp: float = 0.0
    energia_kwh_anio: float = 0.0
    costo_energia_anio: float = 0.0
    #: Lo que se dejan ensuciar los filtros antes de lavarlos, ya dentro de la
    #: ADT: con el cabezal limpio la bomba ve esa carga de menos.
    cabezal_lavado: float = 0.0

    mensajes: List[str] = field(default_factory=list)

    @property
    def h_estatica(self) -> float:
        """Parte de la ADT que no depende del caudal."""
        return sum(c.valor for c in self.componentes if c.estatica)

    @property
    def h_dinamica(self) -> float:
        return sum(c.valor for c in self.componentes if not c.estatica)

    @property
    def caudal_ls(self) -> float:
        return self.caudal_m3s * 1000.0

    @property
    def caudal_m3h(self) -> float:
        return self.caudal_m3s * 3600.0

    def tabla(self) -> List[dict]:
        return [
            {"concepto": c.concepto, "m.c.a.": round(c.valor, 3), "detalle": c.detalle}
            for c in self.componentes
        ]

    def resumen_texto(self) -> str:
        lineas = [tr("ALTURA DINÁMICA TOTAL — nodo crítico: {nodo_critico_or_n}").format(nodo_critico_or_n=self.nodo_critico or 'n/d'), ""]
        ancho = max((len(c.concepto) for c in self.componentes), default=20)
        for c in self.componentes:
            det = f"   ({c.detalle})" if c.detalle else ""
            lineas.append(f"  {c.concepto:<{ancho}}  {c.valor:8.2f} m{det}")
        lineas.append("  " + "-" * (ancho + 12))
        lineas.append(f"  {'ADT':<{ancho}}  {self.adt:8.2f} m")
        lineas.append("")
        lineas.append(tr("  Caudal            {caudal_ls:8.2f} L/s  ({caudal_m3h:.2f} m3/h)").format(caudal_ls=self.caudal_ls, caudal_m3h=self.caudal_m3h))
        lineas.append(tr("  Potencia al eje   {potencia_eje_kw:8.2f} kW  ({potencia_hp:.2f} HP)").format(potencia_eje_kw=self.potencia_eje_kw, potencia_hp=self.potencia_hp))
        lineas.append(tr("  Potencia motor    {potencia_motor_kw:8.2f} kW").format(potencia_motor_kw=self.potencia_motor_kw))
        lineas.append(tr("  Energía anual     {energia_kwh_anio:8.0f} kWh").format(energia_kwh_anio=self.energia_kwh_anio))
        lineas.append("")
        lineas.append(
            tr("  De la ADT, {h_estatica:.2f} m no dependen del caudal y {h_dinamica:.2f} m son pérdidas (crecen con Q²).").format(h_estatica=self.h_estatica, h_dinamica=self.h_dinamica)
        )
        return "\n".join(lineas)


# ---------------------------------------------------------------------------


def _ruta_a_fuente(red: Red, destino: str) -> Tuple[List[str], List[str]]:
    """Camino más corto (en nº de tramos) desde alguna fuente hasta `destino`.

    Devuelve (nodos, tramos).
    """
    adj = red.adyacencia()
    fuentes = {f.id for f in red.fuentes()}
    if not fuentes or destino not in red.nodos:
        return [], []

    padre: Dict[str, Optional[Tuple[str, str]]] = {}
    cola = deque()
    for f in fuentes:
        padre[f] = None
        cola.append(f)
    while cola:
        nid = cola.popleft()
        if nid == destino:
            break
        for tid, vec in adj.get(nid, []):
            if vec not in padre:
                padre[vec] = (nid, tid)
                cola.append(vec)

    if destino not in padre:
        return [], []

    nodos = [destino]
    tramos: List[str] = []
    actual = destino
    while padre[actual] is not None:
        prev, tid = padre[actual]
        tramos.append(tid)
        nodos.append(prev)
        actual = prev
    return list(reversed(nodos)), list(reversed(tramos))


def presion_requerida(n: Nodo, margen_autocompensante: Optional[float] = 2.0) -> float:
    """La presión que se le exige a un nodo de consumo para el diseño.

    * La que tenga escrita (`p_req`) si no es la nominal del emisor: el
      proyectista la puso a propósito (un hidrante regulado, por ejemplo).
    * En un emisor **autocompensante**, el mínimo de su rango de compensación
      más `margen_autocompensante`, sin pasar de la nominal: en todo el rango
      entrega su caudal, y pedirle la nominal (15 m en un gotero que regula
      desde 7) hace salir una ADT y un déficit que no existen.
    * Si no, la nominal del emisor.
    """
    e = n.emisor
    escrita = n.presion_requerida
    if e is None:
        return escrita or 0.0
    if escrita is not None and abs(escrita - e.p_nom_mca) > 0.01:
        return escrita
    if margen_autocompensante is not None and e.autocompensante and e.p_min_mca > 0:
        return min(e.p_nom_mca, e.p_min_mca + max(0.0, margen_autocompensante))
    return e.p_nom_mca


def _presion_minima(n: Nodo) -> float:
    """La del emisor más desfavorable que representa el nodo (lateral equivalente)."""
    if n.presion is None:
        return 0.0
    if n.presion_min_lat is None:
        return n.presion
    return min(n.presion, n.presion_min_lat)


def _margen_pc(red: Red) -> Optional[float]:
    return getattr(getattr(red, "parametros", None), "margen_autocompensante", 2.0)


def _nodo_critico(red: Red) -> Optional[Nodo]:
    """Nodo de consumo con menor margen de presión respecto a lo que requiere."""
    candidatos = []
    margen = _margen_pc(red)
    for n in red.nodos.values():
        if not n.es_consumo:
            continue
        requerida = presion_requerida(n, margen)
        disponible = _presion_minima(n)
        candidatos.append((disponible - requerida, n))
    if not candidatos:
        return None
    return min(candidatos, key=lambda t: t[0])[1]


def margen_de_seguridad(p, adt_sin_margen: float) -> ComponenteADT:
    """El margen de seguridad de la ADT: metros fijos o un porcentaje de la ADT
    calculada, según `margen_seguridad_modo`."""
    if getattr(p, "margen_seguridad_modo", "m") == "pct":
        valor = max(0.0, adt_sin_margen) * p.margen_seguridad / 100.0
        return ComponenteADT("Margen de seguridad", valor,
                             tr("{p_margen_seguridad:g} % de {adt_sin_margen:.2f} m").format(p_margen_seguridad=p.margen_seguridad, adt_sin_margen=adt_sin_margen))
    return ComponenteADT("Margen de seguridad", p.margen_seguridad)


def texto_margen(p) -> str:
    """«5 % de la ADT» o «5 m»."""
    if getattr(p, "margen_seguridad_modo", "m") == "pct":
        return tr("{p_margen_seguridad:g} % de la ADT").format(p_margen_seguridad=p.margen_seguridad)
    return f"{p.margen_seguridad:g} m"


def perdida_propia(t) -> float:
    """Lo que pierde una válvula abierta del todo, con su caudal: la de su curva
    de pérdida si la tiene (una reductora Bermad de Kv 52, 2.85 m a 7.64 L/s).
    Es pérdida que la bomba sí tiene que vencer, aunque la válvula regule."""
    curva = getattr(t, "curva_valvula", None) or ()
    if len(curva) >= 2:
        from .solver import perdida_gpv

        return perdida_gpv(curva, abs(t.caudal_m3s or 0.0) * 1000.0)
    return 0.0


def _es_reductora(t) -> bool:
    return t.tipo == TipoTramo.VALVULA and t.valvula == TipoValvula.PRV


def hf_que_cuenta(t) -> float:
    """La pérdida de un tramo que entra en la ADT: la bomba no (es la que da
    la carga); de una reductora, solo su pérdida propia, no lo que rebaja."""
    if t.es_bomba:
        return 0.0
    hf = t.hf or 0.0
    if _es_reductora(t):
        return min(max(0.0, hf), perdida_propia(t))
    return hf


def _nodo_mas_exigente(red: Red) -> Optional[Nodo]:
    """El consumo que más altura le pide a la bomba: cota + presión requerida
    + pérdida dentro del lateral + pérdidas desde la fuente (las que cuentan).

    Con la red ya calculada. Sin reductoras coincide con el de menor margen de
    presión; con reductoras es el que manda de verdad, porque ellas dejan a
    todos los emisores en su presión de diseño."""
    padre = red.arbol()
    margen = _margen_pc(red)
    acumulada: Dict[str, float] = {}

    def acum(nid: str) -> float:
        camino = []
        actual = nid
        while actual not in acumulada:
            enlace = padre.get(actual)
            if enlace is None:
                acumulada[actual] = 0.0
                break
            camino.append((actual, enlace))
            actual = enlace[0]
        for nodo, (arriba, tid) in reversed(camino):
            t = red.tramos.get(tid)
            acumulada[nodo] = acumulada[arriba] + (hf_que_cuenta(t) if t is not None else 0.0)
        return acumulada[nid]

    mejor, valor = None, None
    for n in red.nodos.values():
        if not n.es_consumo or n.presion is None or n.id not in padre:
            continue
        caida = max(0.0, n.presion - _presion_minima(n))
        pide = n.cota + presion_requerida(n, margen) + caida + acum(n.id)
        if valor is None or pide > valor + 1e-9:
            mejor, valor = n, pide
    return mejor


def margen_minimo(red: Red) -> Tuple[Optional[float], str]:
    """(presión menos la requerida, nodo) del consumo más apretado de la red."""
    n = _nodo_critico(red)
    if n is None or n.presion is None:
        return None, ""
    return _presion_minima(n) - presion_requerida(n, _margen_pc(red)), n.id


def calcular_adt(
    red: Red,
    cota_fuente: Optional[float] = None,
    nivel_dinamico: float = 0.0,
    hf_succion: float = 0.0,
    longitud_impulsion: float = 0.0,
    hf_impulsion: float = 0.0,
    incluir_cabezal: bool = True,
    filtros: Optional[Dict[str, bool]] = None,
    nodo_critico_id: Optional[str] = None,
    succion=None,
    cabezal=None,
) -> ResultadoADT:
    """Calcula la ADT a partir de una red ya simulada.

    Parámetros de bombeo:
      nivel_dinamico   profundidad del nivel dinámico del pozo, en m (0 si es
                       captación superficial o reservorio a nivel)
      hf_succion       pérdida en la línea de succión
      hf_impulsion     pérdida en la línea de impulsión hasta el cabezal, si no
                       está modelada como tramos de la red
      succion          `core.succion.LineaSuccion`: si se da, la pérdida en la
                       succión se calcula con el caudal de esta red y manda
                       sobre `hf_succion`
      cabezal          [core.cabezal.Equipo]: los equipos del cabezal con su
                       pérdida a su caudal y lo que se ensucian antes de
                       lavarlos. Sin él, los valores fijos de los parámetros y
                       los `filtros` marcados, como antes de la 0.31
    """
    p = red.parametros
    filtros = filtros or {"arena": True, "malla": True, "hidrociclon": False, "fertirriego": True}
    res = ResultadoADT(adt=0.0, caudal_m3s=0.0)

    fuentes = red.fuentes()
    if not fuentes:
        res.mensajes.append(tr("La red no tiene fuente definida; no se puede calcular la ADT."))
        return res
    fuente = fuentes[0]
    # En un reservorio o un pozo la referencia del desnivel es el nivel del
    # agua, no el terreno. En el nodo genérico «fuente» de los proyectos
    # anteriores, en cambio, la carga fija no era un nivel de agua sino la carga
    # que ya entregaba la bomba, así que ahí se sigue usando la cota.
    z_agua = fuente.cota
    if fuente.tipo in (TipoNodo.RESERVORIO, TipoNodo.BOMBEO) and fuente.carga_fija is not None:
        z_agua = fuente.carga_fija
    elif fuente.tipo == TipoNodo.TANQUE:
        # en un tanque el nivel del agua es el fondo más el nivel inicial, y esa
        # es la referencia del desnivel igual que en un reservorio
        z_agua = fuente.carga_de_fuente
    z_fuente = cota_fuente if cota_fuente is not None else z_agua

    critico = (red.nodos.get(nodo_critico_id) if nodo_critico_id
               else (_nodo_mas_exigente(red) or _nodo_critico(red)))
    if critico is None:
        res.mensajes.append(tr("No hay nodos de consumo; no se puede identificar el punto crítico."))
        return res

    res.nodo_critico = critico.id
    nodos_ruta, tramos_ruta = _ruta_a_fuente(red, critico.id)
    res.ruta_critica = nodos_ruta

    sin_resultados = any(red.tramos[t].hf is None for t in tramos_ruta)
    if sin_resultados:
        res.mensajes.append(
            tr("Hay tramos sin resultados de simulación: corra el análisis hidráulico "
            "antes de calcular la ADT.")
        )

    # La bomba no se cuenta: su «hf» es negativo —la carga que aporta— y la ADT
    # es precisamente lo que hay que pedirle. Sumarla dejaba ADT negativas.
    tramos_tuberia = [t for t in tramos_ruta if not red.tramos[t].es_bomba]
    # Lo que rebaja una reductora (PRV) tampoco: es presión que sobra y se
    # quita a propósito; si faltara, la válvula se abriría. Contarla hacía que
    # la ADT dependiera de la consigna y no de lo que pide el emisor.
    reductoras = [t for t in tramos_tuberia
                  if red.tramos[t].tipo == TipoTramo.VALVULA
                  and red.tramos[t].valvula == TipoValvula.PRV]
    # De la reductora sí cuenta su pérdida propia (la de su cuerpo abierto,
    # de su curva de pérdida): esa la tiene que vencer la bomba igual
    propias = sum(hf_que_cuenta(red.tramos[t]) for t in reductoras)
    hf_reductoras = sum(max(0.0, red.tramos[t].hf or 0.0) for t in reductoras) - propias
    hf_red = sum((red.tramos[t].hf or 0.0) for t in tramos_tuberia if t not in reductoras) \
        + propias
    if hf_reductoras > 0.01:
        res.mensajes.append(
            tr("La reductora {join_reductoras} quita {hf_reductoras:.2f} m en la ruta al punto crítico: no cuentan en la ADT, es presión que sobra").format(join_reductoras=', '.join(reductoras), hf_reductoras=hf_reductoras)
            + (tr(" (su pérdida propia, {propias:.2f} m, sí).").format(propias=propias) if propias > 0.01 else "."))
    # Si el cabezal está en la red como válvula (lo pone «Insertar bomba»), su
    # pérdida y la de la succión ya van en la de la red: sumarlas aparte las
    # contaría dos veces.
    from . import cabezal as _cab

    cabezal_en_red = [t for t in tramos_ruta if _cab.es_tramo_cabezal(red.tramos[t])]
    if cabezal_en_red:
        incluir_cabezal = False
        succion, hf_succion = None, 0.0
        h_cab_red = sum(abs(red.tramos[t].hf or 0.0) for t in cabezal_en_red)
        res.mensajes.append(
            tr("El cabezal y la succión están en la red como la válvula {cabezal_en_red_0} ({h_cab_red:.2f} m con este caudal): van dentro de la pérdida en la red.").format(cabezal_en_red_0=cabezal_en_red[0], h_cab_red=h_cab_red))
    res.longitud_ruta = sum(red.tramos[t].longitud for t in tramos_tuberia)

    caudal = red.caudal_total_m3s()
    if any(t.caudal_m3s is not None for t in red.tramos.values()):
        caudal_sim = sum(
            (n.caudal_emitido_m3s or 0.0) for n in red.nodos.values() if n.es_consumo
        )
        if caudal_sim > 0:
            caudal = caudal_sim
    res.caudal_m3s = caudal

    # --- componentes -------------------------------------------------------
    comp = res.componentes

    if nivel_dinamico > 0:
        comp.append(ComponenteADT("Nivel dinámico (succión)", nivel_dinamico, "profundidad del pozo"))
    if succion is not None and caudal > 0:
        comp.append(ComponenteADT(
            "Pérdida en succión", succion.perdida(caudal), succion.detalle(caudal),
            estatica=False,
        ))
    elif hf_succion > 0:
        comp.append(ComponenteADT("Pérdida en succión", hf_succion, estatica=False))

    desnivel = critico.cota - z_fuente
    referencia = (
        "nivel del agua" if abs(z_fuente - fuente.cota) > 1e-9 else "cota de la fuente"
    )
    comp.append(
        ComponenteADT(
            "Desnivel geométrico",
            desnivel,
            f"cota {critico.cota:.2f} - {z_fuente:.2f} m.s.n.m. ({referencia})",
        )
    )

    if hf_impulsion > 0:
        comp.append(
            ComponenteADT(
                "Pérdida en impulsión",
                hf_impulsion,
                f"L = {longitud_impulsion:.0f} m",
                estatica=False,
            )
        )

    comp.append(
        ComponenteADT(
            "Pérdida en la red",
            hf_red,
            tr("{len_tramos_tuberia} tramos, {res_longitud_ruta:.0f} m hasta el punto crítico").format(len_tramos_tuberia=len(tramos_tuberia), res_longitud_ruta=res.longitud_ruta),
            estatica=False,
        )
    )

    p_req = presion_requerida(critico, _margen_pc(red))
    # en un lateral equivalente el nodo es la entrada del lateral: hasta su
    # emisor más desfavorable se pierde todavía esto
    caida_lateral = max(0.0, (critico.presion or 0.0) - _presion_minima(critico)) \
        if critico.presion is not None else 0.0
    if caida_lateral > 0.01:
        comp.append(ComponenteADT(
            "Pérdida dentro del lateral", caida_lateral,
            "de la entrada del lateral a su emisor más desfavorable", estatica=False))

    if incluir_cabezal:
        from . import cabezal as cabezal_mod

        if cabezal is None:
            # proyectos anteriores: valores fijos, mismo número que antes
            h_cab = 0.0
            detalle = []
            if filtros.get("arena"):
                h_cab += p.h_filtro_arena
                detalle.append(f"arena {p.h_filtro_arena:g}")
            if filtros.get("malla"):
                h_cab += p.h_filtro_malla
                detalle.append(f"malla {p.h_filtro_malla:g}")
            if filtros.get("hidrociclon"):
                h_cab += p.h_hidrociclon
                detalle.append(tr("hidrociclón {p_h_hidrociclon:g}").format(p_h_hidrociclon=p.h_hidrociclon))
            if filtros.get("fertirriego"):
                h_cab += p.h_fertirriego
                detalle.append(f"fertirriego {p.h_fertirriego:g}")
            h_cab += p.h_valvulas_cabezal + p.h_medidor
            detalle.append(tr("válvulas+medidor {p_h_valvulas_cabez:g}").format(p_h_valvulas_cabez=p.h_valvulas_cabezal + p.h_medidor))
            texto = ", ".join(detalle)
        else:
            # lo que la red pide a la salida del cabezal: lo que mide el venturi
            aguas_abajo = hf_red + max(0.0, desnivel) + p_req + caida_lateral
            h_cab, texto = cabezal_mod.perdida_total(cabezal, caudal * 1000.0, aguas_abajo)
            limpio, _t = cabezal_mod.perdida_total(cabezal, caudal * 1000.0, aguas_abajo,
                                                   sucio=False)
            res.cabezal_lavado = h_cab - limpio
        comp.append(ComponenteADT("Cabezal de riego", h_cab, texto, estatica=False))
    etiqueta_req = (
        f"{critico.emisor.nombre}" if critico.emisor else "presión requerida en el hidrante"
    )
    e = critico.emisor
    if e is not None and e.autocompensante and p_req < e.p_nom_mca - 0.01:
        etiqueta_req += (tr(", autocompensante: mínimo de compensación {e_p_min_mca:g} m + margen {p_req_e_p_min_mca:g} m (nominal {e_p_nom_mca:g} m)").format(e_p_min_mca=e.p_min_mca, p_req_e_p_min_mca=p_req - e.p_min_mca, e_p_nom_mca=e.p_nom_mca))
    comp.append(ComponenteADT("Presión de operación", p_req, etiqueta_req))

    if p.margen_seguridad:
        comp.append(margen_de_seguridad(p, sum(c.valor for c in comp)))

    res.adt = sum(c.valor for c in comp)
    if res.cabezal_lavado > 0.05:
        res.mensajes.append(
            tr("La ADT cuenta los filtros sucios, justo antes de lavarlos: con el cabezal recién lavado la bomba ve {res_cabezal_lavado:.1f} m menos y da más caudal que el de diseño. Es en ese punto donde hay que mirar el NPSH.").format(res_cabezal_lavado=res.cabezal_lavado)
        )

    # --- equipo ------------------------------------------------------------
    res.potencia_hidraulica_kw = hyd.potencia_kw(caudal, res.adt, 1.0)
    res.potencia_eje_kw = hyd.potencia_kw(caudal, res.adt, p.eficiencia_bomba)
    eff_total = max(p.eficiencia_bomba * p.eficiencia_motor, 1e-6)
    res.potencia_motor_kw = hyd.potencia_kw(caudal, res.adt, eff_total)
    res.potencia_hp = res.potencia_eje_kw / 0.7457
    horas = p.horas_riego_dia * p.dias_riego_anio
    res.energia_kwh_anio = res.potencia_motor_kw * horas
    res.costo_energia_anio = res.energia_kwh_anio * p.tarifa_energia

    if (
        nivel_dinamico > 0
        and cota_fuente is None
        and fuente.tipo == TipoNodo.BOMBEO
        and fuente.carga_fija is not None
        and fuente.carga_fija < fuente.cota - 0.01
    ):
        res.mensajes.append(
            tr("Cuidado con contar dos veces la aspiración: el nodo {fuente_id} ya tiene el nivel del agua en {fuente_carga_fija:.2f} m.s.n.m., {fuente_cota_fuente:.2f} m por debajo del terreno, y además se indicaron {nivel_dinamico:.2f} m de nivel dinámico. Deje uno de los dos en cero.").format(fuente_id=fuente.id, fuente_carga_fija=fuente.carga_fija, fuente_cota_fuente=fuente.cota - fuente.carga_fija, nivel_dinamico=nivel_dinamico)
        )

    if desnivel < 0:
        res.mensajes.extend(diagnostico_gravedad(res))
    elif res.adt <= 0:
        res.mensajes.append(tr("La ADT resultó nula o negativa: revise cotas y presiones requeridas."))

    return res


def analizar_bomba(
    res: ResultadoADT,
    curva: "bomba_mod.CurvaBomba",
    velocidad: float = 1.0,
    eficiencia: float = 0.0,
) -> "bomba_mod.PuntoFuncionamiento":
    """Cruza la curva de la bomba con la resistente que sale de la ADT."""
    return bomba_mod.punto_de_funcionamiento(
        curva,
        adt=res.adt,
        q_diseno_m3s=res.caudal_m3s,
        h_estatica=res.h_estatica,
        velocidad=velocidad,
        eficiencia=eficiencia,
    )


def informe_bomba(
    res: ResultadoADT,
    pf: "bomba_mod.PuntoFuncionamiento",
    curva: "bomba_mod.CurvaBomba",
    velocidad: float = 1.0,
) -> str:
    """Texto del punto de funcionamiento, con la curva dibujada."""
    lineas = ["", "PUNTO DE FUNCIONAMIENTO", ""]
    nombre = curva.nombre or "curva sin nombre"
    lineas.append(tr("  Bomba             {nombre}").format(nombre=nombre))
    lineas.append(tr("  Altura a Q = 0    {curva_carga_0_0_ve:8.2f} m").format(curva_carga_0_0_ve=curva.carga(0.0, velocidad)))
    if velocidad and abs(velocidad - 1.0) > 1e-9:
        lineas.append(tr("  Velocidad         {velocidad:8.2f}  (de la nominal)").format(velocidad=velocidad))
    lineas.append(
        tr("  Diseño            {res_caudal_ls:8.2f} L/s a {res_adt:.2f} m").format(res_caudal_ls=res.caudal_ls, res_adt=res.adt)
    )
    if pf.caudal_m3s <= 0:
        lineas.append(tr("  Sin punto de corte con la curva del sistema."))
    else:
        lineas.append(
            tr("  Funcionamiento    {pf_caudal_ls:8.2f} L/s a {pf_altura_m:.2f} m   ({x100_pf_desvio_caud:+.0f} % de caudal)").format(pf_caudal_ls=pf.caudal_ls, pf_altura_m=pf.altura_m, x100_pf_desvio_caud=100 * pf.desvio_caudal)
        )
        if pf.potencia_eje_kw:
            lineas.append(
                tr("  Potencia al eje   {pf_potencia_eje_kw:8.2f} kW  ({pf_potencia_eje_kw2:.2f} HP)").format(pf_potencia_eje_kw=pf.potencia_eje_kw, pf_potencia_eje_kw2=pf.potencia_eje_kw / 0.7457)
            )
    lineas.append("")
    grafico = bomba_mod.grafico_ascii(
        curva,
        bomba_mod.curva_sistema(pf.h_estatica_m, pf.k_sistema),
        velocidad=velocidad,
    )
    if grafico:
        lineas.append(grafico)
    for m in pf.mensajes:
        lineas.append("")
        lineas.append(f"  ! {m}")
    return "\n".join(lineas)


def diagnostico_gravedad(res: ResultadoADT) -> List[str]:
    """¿Llega el agua sin bomba? Con la fuente más alta que el punto crítico.

    La ADT ya es la cuenta: desnivel (negativo: la fuente está arriba) más
    pérdidas, cabezal, presión de operación y margen. Si sale cero o menos, la
    gravedad basta y sobra eso; si sale positiva, eso es lo que falta. Y lo que
    falta se compara con lo que se pierde por el camino: si es menos que las
    pérdidas de la red, unas tuberías más grandes en la ruta crítica bastarían;
    si es más, sin bomba no hay manera (o la fuente más arriba).
    """
    def valor(concepto: str) -> float:
        return sum(c.valor for c in res.componentes if c.concepto == concepto)

    desnivel = valor("Desnivel geométrico")
    if desnivel >= 0:
        return []
    hf_red = valor("Pérdida en la red")
    cabezal = valor("Cabezal de riego")
    margen = valor("Margen de seguridad")
    textos = [tr("POR GRAVEDAD: la fuente está {abs_desnivel:.1f} m por encima del punto crítico {res_nodo_critico}.").format(abs_desnivel=abs(desnivel), res_nodo_critico=res.nodo_critico)]
    if res.adt <= 0:
        textos.append(
            tr("Alcanza sin bomba y sobran {abs_res_adt:.1f} m, contando el cabezal con los filtros sucios ({cabezal:.1f} m) y el margen ({margen:.1f} m). La bomba no hace falta; si la red la tiene, conviene quitarla del cálculo y comprobar las presiones con la fuente sola.").format(abs_res_adt=abs(res.adt), cabezal=cabezal, margen=margen))
        return textos
    falta = res.adt
    if falta <= hf_red:
        textos.append(
            tr("Faltan {falta:.1f} m para regar sin bomba. Como la red pierde {hf_red:.1f} m hasta el punto crítico, tuberías más grandes en esa ruta, que pierdan menos de {hf_red_falta:.1f} m, bastarían: pruebe Optimizar diámetros sin la bomba. Con la bomba, en cambio, solo hace falta una de {falta:.1f} m de altura.").format(falta=falta, hf_red=hf_red, hf_red_falta=hf_red - falta))
    else:
        textos.append(
            tr("Faltan {falta:.1f} m, más de lo que se pierde en la red ({hf_red:.1f} m): ni con tuberías sin pérdidas llegaría.").format(falta=falta, hf_red=hf_red))
        ajustable = cabezal + hf_red + margen
        if cabezal > 0 and falta <= ajustable:
            textos.append(
                tr("Pero de esos {falta:.1f} m, {cabezal:.1f} son del cabezal con los filtros sucios y {margen:.1f} del margen de seguridad. Con filtros de menos pérdida (o lavados antes de ensuciarse), tuberías más holgadas y un margen menor podría llegar muy justo; lo seguro es una bomba pequeña, de {falta:.1f} m de altura, o la fuente más arriba.").format(falta=falta, cabezal=cabezal, margen=margen))
        else:
            textos.append(
                tr("Hace falta bomba (de {falta:.1f} m de altura), la fuente más arriba o una presión de operación menor.").format(falta=falta))
    return textos


def calcular_adt_por_gravedad(
    red: Red, cota_fuente: float, nodo_critico_id: Optional[str] = None
) -> dict:
    """Carga disponible por gravedad frente a la requerida en el punto crítico."""
    critico = red.nodos.get(nodo_critico_id) if nodo_critico_id else _nodo_critico(red)
    if critico is None:
        return {"viable": False, "mensaje": "No hay nodos de consumo."}
    _n, tramos = _ruta_a_fuente(red, critico.id)
    hf_red = sum((red.tramos[t].hf or 0.0) for t in tramos)
    requerida = presion_requerida(critico, _margen_pc(red))
    disponible = cota_fuente - critico.cota - hf_red
    return {
        "viable": disponible >= requerida,
        "carga_disponible": disponible,
        "carga_requerida": requerida,
        "deficit": max(0.0, requerida - disponible),
        "hf_red": hf_red,
        "nodo_critico": critico.id,
    }


# ---------------------------------------------------------------------------
# ADT turno por turno
# ---------------------------------------------------------------------------


def formato_curso(red: Red, res: ResultadoADT) -> List[ComponenteADT]:
    """La misma ADT ordenada como en la hoja de cálculo del curso.

    El plugin suma el desnivel del agua al emisor crítico, las pérdidas de la
    ruta y la presión del emisor. El curso la arma desde la válvula de la
    subunidad: la presión de trabajo (ajuste aguas abajo de la válvula), el
    arco, la matriz con sus locales, el cabezal y el desnivel de la válvula
    sobre el agua. Es la misma suma reordenada: el total coincide.
    """
    from . import cabezal as _cab

    if not res.nodo_critico or res.nodo_critico not in red.nodos:
        return []
    critico = red.nodos[res.nodo_critico]
    _nodos, tramos = _ruta_a_fuente(red, critico.id)
    por_concepto = {c.concepto: c for c in res.componentes}
    desnivel = por_concepto.get("Desnivel geométrico")
    if desnivel is None:
        return []
    z_agua = critico.cota - desnivel.valor
    p_op = por_concepto.get("Presión de operación")
    p_req = p_op.valor if p_op is not None else 0.0

    lateral = portalateral = arco = cont = local = cab_red = otras = 0.0
    z_valvula = None
    for tid in tramos:
        t = red.tramos[tid]
        if t.es_bomba:
            continue
        hf = hf_que_cuenta(t)
        if t.es_valvula:
            if _cab.es_tramo_cabezal(t):
                cab_red += abs(t.hf or 0.0)
            elif getattr(t, "subunidad", ""):
                arco += hf
                if z_valvula is None:
                    z_valvula = red.nodos[t.nodo_ini].cota
            else:
                otras += hf
        elif t.tipo == TipoTramo.LATERAL:
            lateral += hf
        elif t.tipo == TipoTramo.PORTALATERAL:
            portalateral += hf
            if z_valvula is None:
                z_valvula = red.nodos[t.nodo_ini].cota
        else:
            loc = t.hf_local_m if t.hf_local_m is not None else 0.0
            loc = min(max(0.0, loc), max(0.0, hf))
            cont += hf - loc
            local += loc
    if z_valvula is None:
        return []
    dentro = por_concepto.get("Pérdida dentro del lateral")
    if dentro is not None:
        lateral += dentro.valor

    filas = []
    for c in res.componentes:   # lo que va antes: pozo, succión, impulsión
        if c.concepto in ("Nivel dinámico (succión)", "Pérdida en succión", "Pérdida en impulsión"):
            filas.append(c)
    trabajo = p_req + lateral + portalateral + (critico.cota - z_valvula)
    filas.append(ComponenteADT(
        "Presión de trabajo (ajuste aguas abajo de la válvula)", trabajo,
        tr("emisor {p_req:.2f} + lateral {lateral:.2f} + portalateral {portalateral:.2f} + desnivel válvula→emisor {critico_cota_z_val:+.2f}").format(p_req=p_req, lateral=lateral, portalateral=portalateral, critico_cota_z_val=critico.cota - z_valvula)))
    filas.append(ComponenteADT("Arco de riego (válvula de la subunidad)", arco,
                               "pérdida propia de la válvula", estatica=False))
    filas.append(ComponenteADT("Matriz: fricción", cont, estatica=False))
    filas.append(ComponenteADT("Matriz: accesorios (locales)", local, estatica=False))
    if otras > 0.005:
        filas.append(ComponenteADT("Otras válvulas de la ruta", otras, estatica=False))
    cab = por_concepto.get("Cabezal de riego")
    h_cab = (cab.valor if cab is not None else 0.0) + cab_red
    filas.append(ComponenteADT("Cabezal de control", h_cab,
                               cab.detalle if cab is not None else "en la red", estatica=False))
    filas.append(ComponenteADT("Desnivel (válvula − nivel del agua)", z_valvula - z_agua,
                               f"{z_valvula:.2f} − {z_agua:.2f} m s.n.m."))
    margen = por_concepto.get("Margen de seguridad")
    if margen is not None:
        filas.append(margen)
    return filas


def texto_formato_curso(red: Red, res: ResultadoADT, titulo: str = "") -> str:
    filas = formato_curso(red, res)
    if not filas:
        return ""
    total = sum(c.valor for c in filas)
    ancho = max(len(c.concepto) for c in filas)
    lineas = ["", tr("ADT EN EL FORMATO DEL CURSO{titulo_if_titulo_e}").format(titulo_if_titulo_e=(' — ' + titulo) if titulo else ''), ""]
    for c in filas:
        det = f"   ({c.detalle})" if c.detalle else ""
        lineas.append(f"  {c.concepto:<{ancho}}  {c.valor:8.2f} m{det}")
    lineas.append("  " + "-" * (ancho + 12))
    lineas.append(f"  {'ADT':<{ancho}}  {total:8.2f} m")
    if abs(total - res.adt) > 0.02:
        lineas.append(tr("  (difiere {total_res_adt:+.2f} m de la ADT de arriba: revise la ruta)").format(total_res_adt=total - res.adt))
    return "\n".join(lineas) + "\n"


def adt_por_turno(redes, **parametros) -> List[Tuple[int, ResultadoADT]]:
    """La ADT de cada turno, sobre la red recortada y ya calculada de ese turno.

    `redes` es [(número de turno, red)], lo que deja el cálculo por turnos.
    Los `parametros` son los mismos de `calcular_adt` (nivel dinámico,
    pérdidas de succión e impulsión, filtros del cabezal).
    """
    salida = []
    for numero, red in redes:
        res = calcular_adt(red, **parametros)
        if res.adt > 0 and res.caudal_m3s > 0:
            salida.append((numero, res))
    return salida


def turno_de_diseno(lista: List[Tuple[int, ResultadoADT]]) -> Optional[Tuple[int, ResultadoADT]]:
    """El turno que más le pide a la bomba: el de mayor potencia hidráulica.

    No basta con el de mayor ADT ni con el de mayor caudal: un turno lejano
    con poco caudal puede pedir más altura y uno cercano con mucho caudal, más
    litros. La bomba tiene que poder con los dos, y el que manda el tamaño es
    el de mayor Q·H, que es lo que se le pide al motor.
    """
    if not lista:
        return None
    return max(lista, key=lambda t: t[1].caudal_m3s * t[1].adt)


def texto_turnos(lista: List[Tuple[int, ResultadoADT]], diseno: Optional[int] = None) -> str:
    """Tabla de texto con la ADT de cada turno, para el panel."""
    if not lista:
        return ""
    lineas = ["", "ADT POR TURNO", ""]
    lineas.append(tr("  Turno    Q (L/s)    ADT (m)   P eje (kW)   Nodo crítico"))
    for numero, r in sorted(lista):
        marca = tr("  <- diseño") if numero == diseno else ""
        lineas.append(
            f"  T{numero:<6} {r.caudal_ls:8.2f}  {r.adt:9.2f}  {r.potencia_eje_kw:10.2f}   "
            f"{r.nodo_critico}{marca}"
        )
    q_max = max(r.caudal_m3s for _n, r in lista)
    h_max = max(r.adt for _n, r in lista)
    lineas.append("")
    lineas.append(
        tr("  La bomba tiene que dar hasta {q_max_1000:.2f} L/s y hasta {h_max:.2f} m, aunque no a la vez.").format(q_max_1000=q_max * 1000, h_max=h_max)
    )
    return "\n".join(lineas)
