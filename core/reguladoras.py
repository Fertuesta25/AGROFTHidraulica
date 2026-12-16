"""Válvulas reguladoras a la entrada de las subunidades.

Puro Python: no importa nada de QGIS.

En terreno con desnivel, o con turnos que dejan a unas subunidades cerca de la
bomba y a otras lejos, unas reciben bastante más presión de la que necesitan.
Con emisores que no son autocompensantes eso es caudal de más; con
autocompensantes, membrana forzada y, si se pasa de la banda, regulación
perdida. La solución de obra es una **válvula reductora de presión (PRV)** a la
entrada de la subunidad, con la consigna en la presión que la subunidad
necesita.

Para cada subunidad revisada se propone una cuando le sobran más de
`UMBRAL_M` metros a la entrada o cuando algún emisor pasa de su presión
máxima. La consigna es la presión de entrada necesaria (la que deja el emisor
crítico en su mínima en un autocompensante, o la media en la nominal en uno
que no lo es) más `MARGEN_M`, sin redondear al medio metro: al centímetro
hacia arriba, para que la presión de ajuste sea la necesaria (desde la 0.82.10).

Si hay turnos calculados, la entrada de la subunidad cambia de un turno a otro;
se mira la máxima, que es la que la válvula tiene que rebajar, y se avisa si en
algún turno no llega ni a la consigna (la válvula se queda abierta y no puede
hacer nada: ahí falta presión).

La válvula se dimensiona por velocidad (`V_MAX_VALVULA`), con los diámetros
comerciales de reguladoras de riego.

Para ver qué cambia, se calcula una copia de la red con las válvulas puestas:
el nodo de entrada se duplica y entre los dos va la PRV. La red de las capas no
se toca.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from . import hidraulica as hyd
from .red import Nodo, Red, TipoNodo, TipoTramo, TipoValvula, Tramo
from .i18n import tr
from .i18n import tr

UMBRAL_M = 2.0
#: Lo que se suma a la presión necesaria antes de redondear, en emisores que
#: no compensan. En los autocompensantes no se suma nada: desde la 0.71.0 la
#: necesaria ya lleva el margen del proyecto sobre el mínimo de compensación
#: (`ParametrosProyecto.margen_autocompensante`).
MARGEN_M = 0.5
#: Una consigna se reajusta si cambia al menos esto. Sin el redondeo al medio
#: metro basta con unos centímetros: menos sería perseguir el ruido del cálculo.
REAJUSTE_MIN_M = 0.05
V_MAX_VALVULA = 2.5
#: (nominal, diámetro interior en mm) de reguladoras de riego corrientes
DIAMETROS = (('3/4"', 20.0), ('1"', 25.0), ('1 1/2"', 40.0), ('2"', 50.0),
             ('2 1/2"', 65.0), ('3"', 80.0), ('4"', 100.0), ('6"', 150.0), ('8"', 200.0))


@dataclass
class Reguladora:
    subunidad: str
    nodo: str
    x: float
    y: float
    consigna: float                 # m de presión aguas abajo
    p_entrada_max: float            # la que llega a la válvula, el peor turno
    p_entrada_min: Optional[float]  # la menor entre turnos (None sin turnos)
    caudal_ls: float
    nominal: str
    di_mm: float
    motivo: str
    sector: str = ""
    #: los nodos de la subunidad: con el hidrante compartido por dos, la
    #: válvula solo se pone delante de lo suyo
    nodos_subunidad: tuple = ()

    @property
    def rebaja(self) -> float:
        return max(0.0, self.p_entrada_max - self.consigna)

    @property
    def se_queda_abierta(self) -> bool:
        return self.p_entrada_min is not None and self.p_entrada_min < self.consigna - 0.05


@dataclass
class ResultadoReguladoras:
    reguladoras: List[Reguladora] = field(default_factory=list)
    #: subunidad -> (q medio L/h, P máx m) sin y con las válvulas
    antes: Dict[str, tuple] = field(default_factory=dict)
    despues: Dict[str, tuple] = field(default_factory=dict)
    mensajes: List[str] = field(default_factory=list)


def _diametro(q_m3s: float):
    for nominal, di in DIAMETROS:
        if hyd.velocidad(q_m3s, di / 1000.0) <= V_MAX_VALVULA:
            return nominal, di
    return DIAMETROS[-1]


def _consigna(p: float, margen: float = MARGEN_M) -> float:
    """La presión necesaria más el margen, al centímetro hacia arriba (nunca por
    debajo de lo que pide la subunidad). Hasta la 0.82.9 se redondeaba al medio
    metro: la presión de ajuste quedaba hasta 0.5 m por encima de la necesaria."""
    return math.ceil((p + margen) * 100.0 - 1e-6) / 100.0


def consigna_de(su) -> float:
    """La consigna de la reductora de una subunidad: lo que necesita su entrada,
    con el margen que toca, al centímetro hacia arriba."""
    margen = 0.0 if getattr(su, "autocompensante", False) else MARGEN_M
    return _consigna(su.p_entrada_necesaria, margen)


def proponer(red: Red, subunidades, redes_turnos: Sequence = (),
             umbral: float = UMBRAL_M) -> ResultadoReguladoras:
    """Una PRV por subunidad con presión de más."""
    res = ResultadoReguladoras()
    from . import emisores as em

    for su in subunidades:
        if su.p_entrada is None or su.p_entrada_necesaria is None:
            continue
        cab = red.nodos[su.cabecera]
        emis = [n for n in su.nodos if red.nodos[n].tipo == TipoNodo.EMISOR]
        entradas = [su.p_entrada]
        for _n, r in redes_turnos or ():
            nodo = r.nodos.get(su.cabecera)
            riega = any(r.nodos.get(e) is not None and (r.nodos[e].caudal_emitido_m3s or 0) > 0
                        for e in emis[:5])
            if nodo is not None and nodo.presion is not None and riega:
                entradas.append(nodo.presion)
        p_max = max(entradas)
        sobra = p_max - su.p_entrada_necesaria
        pasa_maximo = any(
            red.nodos[e].emisor is not None and red.nodos[e].presion is not None
            and red.nodos[e].emisor.p_max_mca > 0
            and em.presion_maxima(red.nodos[e]) > red.nodos[e].emisor.p_max_mca + 0.05
            for e in emis)
        if sobra < umbral and not pasa_maximo:
            continue
        consigna = consigna_de(su)
        if consigna >= p_max - 0.05:
            continue
        caudal = sum((red.nodos[n].caudal_emitido_m3s or 0.0) for n in su.nodos
                     if red.nodos[n].es_consumo)
        nominal, di = _diametro(caudal)
        motivo = (f"sobran {sobra:.1f} m a la entrada" if not pasa_maximo
                  else tr("hay emisores por encima de su presión máxima"))
        res.reguladoras.append(Reguladora(
            subunidad=su.id, nodo=cab.id, x=cab.x, y=cab.y, consigna=consigna,
            p_entrada_max=p_max, p_entrada_min=min(entradas) if len(entradas) > 1 else None,
            caudal_ls=caudal * 1000.0, nominal=nominal, di_mm=di, motivo=motivo,
            sector=su.sector, nodos_subunidad=tuple(su.nodos),
        ))
    if not res.reguladoras:
        res.mensajes.append(
            tr("Ninguna subunidad tiene más de {umbral:g} m de sobra a la entrada: no hacen falta reguladoras.").format(umbral=umbral)
        )
        return res
    abiertas = [r for r in res.reguladoras if r.se_queda_abierta]
    res.mensajes.append(
        tr("{len_res_reguladora} subunidad(es) con presión de más: una reductora a la entrada de cada una rebaja en total {sum_r_rebaja_for_r:.0f} m.").format(len_res_reguladora=len(res.reguladoras), sum_r_rebaja_for_r=sum(r.rebaja for r in res.reguladoras))
    )
    if abiertas:
        res.mensajes.append(
            tr("En {len_abiertas} de ellas algún turno no llega ni a la consigna: la válvula se queda abierta en ese turno y la subunidad va justa de presión. Revise ese turno antes que la válvula.").format(len_abiertas=len(abiertas))
        )
    return res


def con_reguladoras(red: Red, reguladoras: Sequence[Reguladora]) -> Red:
    """Copia de la red con una PRV a la entrada de cada subunidad propuesta."""
    nueva = copy.deepcopy(red)
    padre = nueva.arbol()
    en_el_nodo: Dict[str, int] = {}
    for r in reguladoras:
        en_el_nodo[r.nodo] = en_el_nodo.get(r.nodo, 0) + 1
    for r in reguladoras:
        cab = nueva.nodos.get(r.nodo)
        if cab is None:
            continue
        # dos subunidades en el mismo hidrante: una válvula para cada una
        compartido = en_el_nodo[r.nodo] > 1 and bool(r.nodos_subunidad)
        suyos = set(r.nodos_subunidad) if compartido else None
        nid = f"{r.nodo}~PRV" + (f"~{r.subunidad}" if compartido else "")
        nueva.add_nodo(Nodo(nid, TipoNodo.UNION, cab.x, cab.y, cab.cota,
                            etiqueta="salida de la reguladora"))
        # lo que cuelga de la cabecera pasa a colgar de la salida de la válvula
        for t in list(nueva.tramos.values()):
            if t.tipo not in (TipoTramo.PORTALATERAL, TipoTramo.LATERAL):
                continue
            for extremo in ("nodo_ini", "nodo_fin"):
                if getattr(t, extremo) == r.nodo:
                    otro = t.nodo_fin if extremo == "nodo_ini" else t.nodo_ini
                    if suyos is not None and otro not in suyos:
                        continue
                    enlace = padre.get(otro)
                    if enlace is not None and enlace[0] == r.nodo:
                        setattr(t, extremo, nid)
        nueva.add_tramo(Tramo(f"PRV_{r.nodo}" + (f"_{r.subunidad}" if compartido else ""),
                              TipoTramo.VALVULA, r.nodo, nid, 0.1,
                              valvula=TipoValvula.PRV, consigna=r.consigna,
                              diametro_valvula=r.di_mm))
    nueva.limpiar_resultados()
    return nueva


def comparar(res: ResultadoReguladoras, antes, despues) -> None:
    """Anota q medio y presión máxima de cada subunidad sin y con válvula.

    En la copia con válvulas la subunidad cuelga de «nodo~PRV»: se casa por la
    cabecera original.
    """
    por_id = {s.id: s for s in antes}
    for s in despues:
        # «SU-H~PRV» era «SU-H»; con el hidrante compartido la cabecera nueva
        # lleva el id de la subunidad: «SU-H~PRV~SU-H-S05» era «SU-H-S05»
        original = (s.id.split("~PRV~", 1)[1] if "~PRV~" in s.id
                    else s.id.replace("~PRV", ""))
        if original in por_id and s.p_max is not None:
            a = por_id[original]
            res.antes[original] = (a.q_med_lh, a.p_max)
            res.despues[original] = (s.q_med_lh, s.p_max)


def tabla_html(res: ResultadoReguladoras) -> str:
    if not res.reguladoras:
        return "<h3>Reguladoras</h3>" + "".join(f"<p>{m}</p>" for m in res.mensajes)
    filas = []
    for r in res.reguladoras:
        antes = res.antes.get(r.subunidad)
        despues = res.despues.get(r.subunidad)
        cambio = ""
        if antes and despues:
            cambio = (tr("{antes_0:.2f} → {despues_0:.2f} L/h; P máx {antes_1:.1f} → {despues_1:.1f} m").format(antes_0=antes[0], despues_0=despues[0], antes_1=antes[1], despues_1=despues[1]))
        filas.append(
            "<tr>"
            f"<td>{r.subunidad}</td><td>{r.nodo}</td><td>{r.nominal}</td>"
            f"<td>{r.caudal_ls:.2f}</td><td>{r.p_entrada_max:.1f}</td>"
            f"<td><b>{r.consigna:.1f}</b></td><td>{r.rebaja:.1f}</td><td>{cambio}</td>"
            f"<td>{r.motivo}{' · abierta en algún turno' if r.se_queda_abierta else ''}</td>"
            "</tr>"
        )
    return (
        tr("<h3>Reguladoras de presión sugeridas</h3>"
        "<table border='1' cellspacing='0' cellpadding='3'>"
        "<tr><th>Subunidad</th><th>Nodo</th><th>Diámetro</th><th>Q (L/s)</th>"
        "<th>P que llega (m)</th><th>Consigna (m)</th><th>Rebaja (m)</th>"
        "<th>q medio y P máx, sin → con válvula</th><th>Por qué</th></tr>")
        + "".join(filas) + "</table>"
        + "".join(f"<p>{m}</p>" for m in res.mensajes)
    )


@dataclass
class Reajuste:
    """La consigna nueva de una reductora que ya está en la red."""

    valvula: str
    subunidad: str
    antes: float
    despues: float
    p_llega: Optional[float]        # la que tiene la válvula aguas arriba en su turno
    p_emisor: Optional[float]       # la del emisor más desfavorable, ahora

    @property
    def no_alcanza(self) -> bool:
        """Aguas arriba no hay ni la consigna: la válvula se queda abierta."""
        return self.p_llega is not None and self.p_llega < self.despues - 0.05


def reajustar(red: Red, subunidades, redes_turnos: Sequence = (),
              minimo: float = REAJUSTE_MIN_M) -> List[Reajuste]:
    """La consigna que necesita cada reductora a la entrada de una subunidad.

    Se mira la PRV cuyo extremo de salida es la cabecera de una subunidad
    evaluada; su consigna pasa a `_consigna(p_entrada_necesaria)`. Las que ya
    están a menos de `minimo` m de ella se dejan. La presión que llega a la
    válvula se toma del turno en que riega su subunidad (de la red, sin
    turnos): si no alcanza la consigna, la válvula no puede dar más y se avisa.
    """
    por_cabecera = {su.cabecera: su for su in subunidades or ()
                    if getattr(su, "p_entrada_necesaria", None) is not None}
    salida: List[Reajuste] = []
    for t in red.tramos.values():
        if t.tipo != TipoTramo.VALVULA or t.valvula != TipoValvula.PRV:
            continue
        if t.nodo_fin in por_cabecera:
            entrada, su = t.nodo_ini, por_cabecera[t.nodo_fin]
        elif t.nodo_ini in por_cabecera:
            entrada, su = t.nodo_fin, por_cabecera[t.nodo_ini]
        else:
            continue
        nueva = consigna_de(su)
        if abs(nueva - (t.consigna or 0.0)) < minimo:
            continue
        p_llega = None
        for _n, r in redes_turnos or ():
            if su.cabecera in r.nodos and entrada in r.nodos \
                    and r.nodos[entrada].presion is not None:
                p_llega = r.nodos[entrada].presion
                break
        if p_llega is None and entrada in red.nodos:
            p_llega = red.nodos[entrada].presion
        salida.append(Reajuste(valvula=t.id, subunidad=su.id, antes=t.consigna or 0.0,
                               despues=nueva, p_llega=p_llega, p_emisor=su.p_min))
    return salida


def texto_reajustes(reajustes: Sequence[Reajuste], margen: float) -> List[str]:
    """Mensajes para el panel."""
    if not reajustes:
        return []
    suben = [r for r in reajustes if r.despues > r.antes]
    bajan = [r for r in reajustes if r.despues < r.antes]
    muestra = ", ".join(f"{r.valvula} {r.antes:g}→{r.despues:g} m" for r in reajustes[:8])
    if len(reajustes) > 8:
        muestra += tr(" y {len_reajustes_8} más").format(len_reajustes_8=len(reajustes) - 8)
    textos = [
        tr("Consignas de las reductoras reajustadas para dejar el emisor más desfavorable de cada subunidad en su presión de diseño (la escrita en el emisor o, si no la hay, su mínimo de compensación más {margen:g} m): {len_suben} suben y {len_bajan} bajan ({muestra}). Quedan en el campo «consigna» de la capa de tramos; los valores de antes son los de este mensaje.").format(margen=margen, len_suben=len(suben), len_bajan=len(bajan), muestra=muestra)
    ]
    cortas = [r for r in reajustes if r.no_alcanza]
    if cortas:
        textos.append(
            tr("En {len_cortas} válvula(s) no llega ni la consigna nueva en su turno (").format(len_cortas=len(cortas))
            + ", ".join(f"{r.valvula}: llegan {r.p_llega:.1f} m" for r in cortas[:6])
            + tr("): se quedan abiertas y esa subunidad no alcanza el margen. Falta presión "
            "aguas arriba: revise la bomba o la conducción de ese turno."))
    return textos
