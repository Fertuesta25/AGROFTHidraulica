"""Altura Dinámica Total (ADT) y selección del equipo de bombeo.

    ADT = Hg_succion + Hg_impulsion + hf_succion + hf_ruta_critica
          + h_locales + h_cabezal + P_operacion_emisor + margen

La ruta crítica se determina desde los resultados de la simulación: es el
camino desde la fuente hasta el nodo de consumo con menor presión disponible,
que es el que gobierna la altura de la bomba.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import bomba as bomba_mod
from . import hidraulica as hyd
from .red import Nodo, Red, TipoNodo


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
        lineas = [f"ALTURA DINÁMICA TOTAL — nodo crítico: {self.nodo_critico or 'n/d'}", ""]
        ancho = max((len(c.concepto) for c in self.componentes), default=20)
        for c in self.componentes:
            det = f"   ({c.detalle})" if c.detalle else ""
            lineas.append(f"  {c.concepto:<{ancho}}  {c.valor:8.2f} m{det}")
        lineas.append("  " + "-" * (ancho + 12))
        lineas.append(f"  {'ADT':<{ancho}}  {self.adt:8.2f} m")
        lineas.append("")
        lineas.append(f"  Caudal            {self.caudal_ls:8.2f} L/s  ({self.caudal_m3h:.2f} m3/h)")
        lineas.append(f"  Potencia al eje   {self.potencia_eje_kw:8.2f} kW  ({self.potencia_hp:.2f} HP)")
        lineas.append(f"  Potencia motor    {self.potencia_motor_kw:8.2f} kW")
        lineas.append(f"  Energía anual     {self.energia_kwh_anio:8.0f} kWh")
        lineas.append("")
        lineas.append(
            f"  De la ADT, {self.h_estatica:.2f} m no dependen del caudal y "
            f"{self.h_dinamica:.2f} m son pérdidas (crecen con Q²)."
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


def _nodo_critico(red: Red) -> Optional[Nodo]:
    """Nodo de consumo con menor margen de presión respecto a lo que requiere."""
    candidatos = []
    for n in red.nodos.values():
        if not n.es_consumo:
            continue
        requerida = n.presion_requerida
        if requerida is None and n.emisor is not None:
            requerida = n.emisor.p_nom_mca
        if requerida is None:
            requerida = 0.0
        disponible = n.presion if n.presion is not None else 0.0
        candidatos.append((disponible - requerida, n))
    if not candidatos:
        return None
    return min(candidatos, key=lambda t: t[0])[1]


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
) -> ResultadoADT:
    """Calcula la ADT a partir de una red ya simulada.

    Parámetros de bombeo:
      nivel_dinamico   profundidad del nivel dinámico del pozo, en m (0 si es
                       captación superficial o reservorio a nivel)
      hf_succion       pérdida en la línea de succión
      hf_impulsion     pérdida en la línea de impulsión hasta el cabezal, si no
                       está modelada como tramos de la red
    """
    p = red.parametros
    filtros = filtros or {"arena": True, "malla": True, "hidrociclon": False, "fertirriego": True}
    res = ResultadoADT(adt=0.0, caudal_m3s=0.0)

    fuentes = red.fuentes()
    if not fuentes:
        res.mensajes.append("La red no tiene fuente definida; no se puede calcular la ADT.")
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

    critico = red.nodos.get(nodo_critico_id) if nodo_critico_id else _nodo_critico(red)
    if critico is None:
        res.mensajes.append("No hay nodos de consumo; no se puede identificar el punto crítico.")
        return res

    res.nodo_critico = critico.id
    nodos_ruta, tramos_ruta = _ruta_a_fuente(red, critico.id)
    res.ruta_critica = nodos_ruta

    sin_resultados = any(red.tramos[t].hf is None for t in tramos_ruta)
    if sin_resultados:
        res.mensajes.append(
            "Hay tramos sin resultados de simulación: corra el análisis hidráulico "
            "antes de calcular la ADT."
        )

    # La bomba no se cuenta: su «hf» es negativo —la carga que aporta— y la ADT
    # es precisamente lo que hay que pedirle. Sumarla dejaba ADT negativas.
    tramos_tuberia = [t for t in tramos_ruta if not red.tramos[t].es_bomba]
    hf_red = sum((red.tramos[t].hf or 0.0) for t in tramos_tuberia)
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
    if hf_succion > 0:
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
            f"{len(tramos_tuberia)} tramos, {res.longitud_ruta:.0f} m hasta el punto crítico",
            estatica=False,
        )
    )

    if incluir_cabezal:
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
            detalle.append(f"hidrociclón {p.h_hidrociclon:g}")
        if filtros.get("fertirriego"):
            h_cab += p.h_fertirriego
            detalle.append(f"fertirriego {p.h_fertirriego:g}")
        h_cab += p.h_valvulas_cabezal + p.h_medidor
        detalle.append(f"válvulas+medidor {p.h_valvulas_cabezal + p.h_medidor:g}")
        comp.append(
            ComponenteADT("Cabezal de riego", h_cab, ", ".join(detalle), estatica=False)
        )

    p_req = critico.presion_requerida
    if p_req is None and critico.emisor is not None:
        p_req = critico.emisor.p_nom_mca
    p_req = p_req or 0.0
    etiqueta_req = (
        f"{critico.emisor.nombre}" if critico.emisor else "presión requerida en el hidrante"
    )
    comp.append(ComponenteADT("Presión de operación", p_req, etiqueta_req))

    if p.margen_seguridad:
        comp.append(ComponenteADT("Margen de seguridad", p.margen_seguridad))

    res.adt = sum(c.valor for c in comp)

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
            f"Cuidado con contar dos veces la aspiración: el nodo {fuente.id} ya "
            f"tiene el nivel del agua en {fuente.carga_fija:.2f} m.s.n.m., "
            f"{fuente.cota - fuente.carga_fija:.2f} m por debajo del terreno, y "
            f"además se indicaron {nivel_dinamico:.2f} m de nivel dinámico. Deje uno "
            "de los dos en cero."
        )

    if desnivel < 0:
        res.mensajes.append(
            f"El punto crítico está {abs(desnivel):.1f} m por debajo de la fuente: "
            "verifique si el sistema puede funcionar por gravedad."
        )
    if res.adt <= 0:
        res.mensajes.append("La ADT resultó nula o negativa: revise cotas y presiones requeridas.")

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
    lineas.append(f"  Bomba             {nombre}")
    lineas.append(f"  Altura a Q = 0    {curva.carga(0.0, velocidad):8.2f} m")
    if velocidad and abs(velocidad - 1.0) > 1e-9:
        lineas.append(f"  Velocidad         {velocidad:8.2f}  (de la nominal)")
    lineas.append(
        f"  Diseño            {res.caudal_ls:8.2f} L/s a {res.adt:.2f} m"
    )
    if pf.caudal_m3s <= 0:
        lineas.append("  Sin punto de corte con la curva del sistema.")
    else:
        lineas.append(
            f"  Funcionamiento    {pf.caudal_ls:8.2f} L/s a {pf.altura_m:.2f} m"
            f"   ({100 * pf.desvio_caudal:+.0f} % de caudal)"
        )
        if pf.potencia_eje_kw:
            lineas.append(
                f"  Potencia al eje   {pf.potencia_eje_kw:8.2f} kW  "
                f"({pf.potencia_eje_kw / 0.7457:.2f} HP)"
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


def calcular_adt_por_gravedad(
    red: Red, cota_fuente: float, nodo_critico_id: Optional[str] = None
) -> dict:
    """Carga disponible por gravedad frente a la requerida en el punto crítico."""
    critico = red.nodos.get(nodo_critico_id) if nodo_critico_id else _nodo_critico(red)
    if critico is None:
        return {"viable": False, "mensaje": "No hay nodos de consumo."}
    _n, tramos = _ruta_a_fuente(red, critico.id)
    hf_red = sum((red.tramos[t].hf or 0.0) for t in tramos)
    requerida = critico.presion_requerida or (
        critico.emisor.p_nom_mca if critico.emisor else 0.0
    )
    disponible = cota_fuente - critico.cota - hf_red
    return {
        "viable": disponible >= requerida,
        "carga_disponible": disponible,
        "carga_requerida": requerida,
        "deficit": max(0.0, requerida - disponible),
        "hf_red": hf_red,
        "nodo_critico": critico.id,
    }
