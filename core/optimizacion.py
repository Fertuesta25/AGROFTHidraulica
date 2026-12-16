"""Optimizar los diámetros de la conducción de toda la red a la vez.

Puro Python: no importa nada de QGIS.

`economia.analizar` compara cada tramo con su diámetro económico por
separado, con el caudal y la ruta crítica del cálculo. Aquí se eligen todos
los diámetros juntos, que es lo que pide una red ramificada: subir un tramo
de la matriz alivia a todas las subunidades que cuelgan de él, y achicar una
secundaria con presión de sobra no cuesta nada mientras no la vuelva crítica.

**Qué se exige.** Que a la entrada de cada subunidad llegue la presión que
necesita (la que da la revisión de subunidades: la mínima del emisor más
desfavorecido en un autocompensante, la nominal en promedio en uno que no lo
es), en cada turno calculado. La presión que sobra o falta en cada entrada
sale del cálculo; al cambiar un diámetro cambia en lo que cambia la pérdida
de los tramos de su camino desde la fuente.

**Qué se minimiza.**

* Por gravedad: la inversión en tubería, con la presión como restricción.
* Con bombeo: el costo anual de la tubería (con el factor de recuperación de
  capital) más el de la energía, porque la carga que tiene que dar la bomba
  en cada turno es la que pide la entrada más exigente. Un metro menos de
  carga en un turno ahorra ρ·g·Q·horas / η de energía al año.

**Cómo.** Es el método de Labye en versión discreta y voraz: se parte del
menor diámetro que cumple la velocidad en cada tramo y se va subiendo, de un
diámetro comercial en uno, el tramo que más arregla (o ahorra) por cada sol
invertido; luego se prueba bajar los que se puedan sin perder nada. Solo se
eligen diámetros del mismo material y clase que tiene cada tramo, y con
precio en el catálogo; sin precios, el material (D²·L) hace de costo.

**Aproximaciones.** Los caudales son los del cálculo: en una red ramificada
no dependen de los diámetros, salvo por el reparto de los emisores con la
presión, que cambia poco. Al aplicar hay que volver a calcular la red y la
ADT. Con bombeo, la bomba se supone elegida para la nueva ADT.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import hidraulica as hyd
from . import subunidades as su_mod
from .catalogo import CatalogoTuberias, Tuberia
from .economia import _hf, crf, precio_de
from .red import ParametrosProyecto, Red, TipoNodo, TipoTramo
from .i18n import tr
from .i18n import tr

TIPOS_POR_DEFECTO = (TipoTramo.MATRIZ, TipoTramo.SECUNDARIA, TipoTramo.IMPULSION)
TOLERANCIA_M = 0.01


@dataclass
class Turno:
    """Una red calculada, sus horas al año y lo que exige cada entrada."""

    red: Red
    horas_anio: float = 0.0
    etiqueta: str = "la red"
    #: {nodo: presión que sobra (+) o falta (−) en m, con los diámetros actuales}
    holguras: Dict[str, float] = field(default_factory=dict)


@dataclass
class Cambio:
    tramo: str
    tipo: str
    longitud: float
    caudal_ls: float
    actual: Optional[Tuberia]
    nueva: Tuberia
    hf_actual: float
    hf_nueva: float

    @property
    def velocidad(self) -> float:
        return self.nueva.velocidad(self.caudal_ls / 1000.0)


@dataclass
class Resultado:
    bombeado: bool
    cambios: List[Cambio] = field(default_factory=list)
    asignacion: Dict[str, Tuberia] = field(default_factory=dict)
    inversion_antes: float = 0.0
    inversion_despues: float = 0.0
    #: {turno: carga que falta (+) o sobra (−) en la entrada más exigente}
    deficit_antes: Dict[str, float] = field(default_factory=dict)
    deficit_despues: Dict[str, float] = field(default_factory=dict)
    energia_antes: float = 0.0          # siempre 0: la energía se mide como cambio
    energia_despues: float = 0.0        # cambio del costo anual de energía
    crf: float = 0.0
    con_precios: bool = True
    cumple: bool = True
    n_tramos: int = 0
    mensajes: List[str] = field(default_factory=list)

    @property
    def anual_antes(self) -> float:
        return self.crf * self.inversion_antes + self.energia_antes

    @property
    def anual_despues(self) -> float:
        return self.crf * self.inversion_despues + self.energia_despues

    @property
    def ahorro_anual(self) -> float:
        return self.anual_antes - self.anual_despues


def holguras_de(red: Red) -> Dict[str, float]:
    """Presión que sobra en la entrada de cada subunidad del cálculo."""
    salida = {}
    for su in su_mod.evaluar(red):
        if su.holgura is not None and su.p_entrada is not None and su.cabecera in red.nodos:
            # dos subunidades pueden compartir hidrante: manda la más justa
            salida[su.cabecera] = min(su.holgura, salida.get(su.cabecera, su.holgura))
    for n in red.nodos.values():
        if n.id in salida or n.tipo != TipoNodo.HIDRANTE or not n.presion_requerida:
            continue
        if n.presion is not None:
            salida[n.id] = n.presion - n.presion_requerida
    return salida


def optimizar(turnos: Sequence[Turno], catalogo: CatalogoTuberias,
              parametros: Optional[ParametrosProyecto] = None, bombeado: bool = False,
              tipos: Sequence[TipoTramo] = TIPOS_POR_DEFECTO,
              max_iteraciones: int = 5000) -> Resultado:
    if not turnos:
        raise ValueError(tr("Hace falta al menos una red calculada."))
    base = turnos[0].red
    p = parametros or base.parametros
    factor = crf(p.tasa_interes, p.vida_util_anios) if bombeado else 1.0
    res = Resultado(bombeado=bombeado, crf=factor)
    eta = max(p.eficiencia_bomba * p.eficiencia_motor, 1e-6)
    tipos = tuple(tipos)

    # --- los tramos que se eligen y sus candidatos ---------------------------
    padre = base.arbol()
    tramos = [t for t in base.tramos.values()
              if t.tipo in tipos and t.es_tuberia and t.tuberia is not None and t.longitud > 0]
    q = {t.id: [abs((tu.red.tramos.get(t.id).caudal_m3s or 0.0)
                    if tu.red.tramos.get(t.id) is not None else 0.0) for tu in turnos]
         for t in tramos}
    hay_precios = any(c.costo > 0 for c in catalogo.tuberias)
    res.con_precios = hay_precios
    if not hay_precios:
        res.mensajes.append(
            tr("El catálogo no tiene precios: se minimizó el material (D²·L) en lugar del costo.")
            + (tr(" Sin precios no se puede comparar la tubería con la energía: se buscó el "
               "menor material que no pida más carga a la bomba que ahora.") if bombeado else ""))
        # sin precios, la energía no se puede pesar: la bomba se queda como está
        bombeado = False
        res.bombeado = False
        factor = 1.0
        res.crf = factor

    def precio(t: Tuberia) -> float:
        if hay_precios:
            return precio_de(t, catalogo)
        return (t.di_mm / 1000.0) ** 2 * 100.0

    candidatos: Dict[str, List[Tuberia]] = {}
    sin_candidatos = []
    for t in tramos:
        lista = catalogo.filtrar(t.tuberia.material, t.tuberia.pn_bar or None) or [t.tuberia]
        q_max = max(q[t.id]) if q[t.id] else 0.0
        lista = [c for c in lista if c.velocidad(q_max) <= p.v_max + 1e-9
                 and (not hay_precios or precio(c) > 0)]
        if not lista:
            sin_candidatos.append(t.id)
            continue
        candidatos[t.id] = sorted(lista, key=lambda c: c.di_mm)
    if sin_candidatos:
        res.mensajes.append(
            tr("{len_sin_candidatos} tramo(s) se dejan como están: ningún diámetro de su material y clase, con precio, cumple la velocidad máxima.").format(len_sin_candidatos=len(sin_candidatos)))
    ids = [t.id for t in tramos if t.id in candidatos]
    res.n_tramos = len(ids)
    if not ids:
        res.mensajes.append(tr("No hay tramos de la conducción que optimizar."))
        return res

    # --- qué entradas cuelgan de cada tramo ----------------------------------
    abajo: Dict[str, List[Tuple[int, str]]] = {tid: [] for tid in ids}
    for e, tu in enumerate(turnos):
        for nodo in tu.holguras:
            actual = nodo
            while padre.get(actual) is not None:
                arriba, tid = padre[actual]
                if tid in abajo:
                    abajo[tid].append((e, nodo))
                actual = arriba

    def hf(tid: str, tub: Tuberia, e: int) -> float:
        caudal = q[tid][e]
        return _hf(base.tramos[tid], tub, caudal, p) if caudal > 0 else 0.0

    # el punto de partida: el menor diámetro que cumple la velocidad
    elegido = {tid: 0 for tid in ids}
    actual_hf = {(tid, e): hf(tid, base.tramos[tid].tuberia, e)
                 for tid in ids for e in range(len(turnos))}
    holgura = [dict(tu.holguras) for tu in turnos]
    for tid in ids:
        for e, nodo in abajo[tid]:
            holgura[e][nodo] -= hf(tid, candidatos[tid][0], e) - actual_hf[(tid, e)]
    lam = []
    for tu in turnos:
        q_total = sum(n.caudal_nominal_m3s for n in tu.red.nodos.values() if n.es_consumo)
        lam.append(1000.0 * hyd.G * q_total / eta * tu.horas_anio / 1000.0 * p.tarifa_energia
                   if bombeado else 0.0)

    def deficit(e: int, h: Dict[str, float]) -> float:
        return -min(h.values()) if h else 0.0

    def costo_energia(hs) -> float:
        return sum(lam[e] * deficit(e, h) for e, h in enumerate(hs))

    def violacion(hs) -> float:
        # con bombeo, la presión que falta la pone la bomba: no es una violación
        if bombeado:
            return 0.0
        return sum(max(0.0, -v) for h in hs for v in h.values())

    def efecto(tid: str, nuevo: int):
        """(Δ costo anual de tubería, holguras nuevas de los turnos que toca)."""
        tubs = candidatos[tid]
        L = base.tramos[tid].longitud
        dc = factor * (precio(tubs[nuevo]) - precio(tubs[elegido[tid]])) * L
        tocados: Dict[int, Dict[str, float]] = {}
        for e, nodo in abajo[tid]:
            h = tocados.setdefault(e, dict(holgura[e]))
            h[nodo] += hf(tid, tubs[elegido[tid]], e) - hf(tid, tubs[nuevo], e)
        return dc, tocados

    def con(tocados):
        return [tocados.get(e, h) for e, h in enumerate(holgura)]

    # --- subir: arreglar la presión o ahorrar energía ------------------------
    for _ in range(max_iteraciones):
        viol = violacion(holgura)
        energia = costo_energia(holgura)
        mejor, mejor_valor = None, 0.0
        for tid in ids:
            if elegido[tid] + 1 >= len(candidatos[tid]) or not abajo[tid]:
                continue
            dc, tocados = efecto(tid, elegido[tid] + 1)
            nuevas = con(tocados)
            ganancia = viol - violacion(nuevas)
            if viol > TOLERANCIA_M:
                valor = ganancia / max(dc, 1e-9) if ganancia > 1e-9 else 0.0
            else:
                ahorro = energia - costo_energia(nuevas)
                valor = (ahorro - dc) / max(dc, 1e-9) if ahorro > dc else 0.0
            if valor > mejor_valor:
                mejor, mejor_valor = (tid, tocados), valor
        if mejor is None:
            break
        tid, tocados = mejor
        elegido[tid] += 1
        for e, h in tocados.items():
            holgura[e] = h

    # --- bajar: lo que se pueda sin perder ------------------------------------
    cambio = True
    while cambio:
        cambio = False
        orden = sorted(ids, key=lambda t: -precio(candidatos[t][elegido[t]]) *
                       base.tramos[t].longitud)
        for tid in orden:
            if elegido[tid] == 0:
                continue
            dc, tocados = efecto(tid, elegido[tid] - 1)
            nuevas = con(tocados)
            if violacion(nuevas) > violacion(holgura) + 1e-9:
                continue
            if bombeado and costo_energia(nuevas) - costo_energia(holgura) >= -dc:
                continue
            elegido[tid] -= 1
            for e, h in tocados.items():
                holgura[e] = h
            cambio = True

    # --- resultado --------------------------------------------------------
    res.cumple = violacion(holgura) <= TOLERANCIA_M * max(1, len(holgura))
    for e, tu in enumerate(turnos):
        res.deficit_antes[tu.etiqueta] = deficit(e, tu.holguras)
        res.deficit_despues[tu.etiqueta] = deficit(e, holgura[e])
    # la energía se cuenta como cambio respecto de la ADT de ahora: lo que la
    # bomba ya gasta no depende de esta elección
    res.energia_antes = 0.0
    res.energia_despues = costo_energia(holgura) - costo_energia([tu.holguras for tu in turnos])
    for tid in ids:
        t = base.tramos[tid]
        nueva = candidatos[tid][elegido[tid]]
        res.asignacion[tid] = nueva
        res.inversion_antes += precio(t.tuberia) * t.longitud
        res.inversion_despues += precio(nueva) * t.longitud
        if _clave(nueva) != _clave(t.tuberia):
            e_max = max(range(len(turnos)), key=lambda e: q[tid][e])
            res.cambios.append(Cambio(
                tramo=tid, tipo=t.tipo.value, longitud=t.longitud,
                caudal_ls=q[tid][e_max] * 1000.0, actual=t.tuberia, nueva=nueva,
                hf_actual=actual_hf[(tid, e_max)], hf_nueva=hf(tid, nueva, e_max)))
    res.cambios.sort(key=lambda c: c.tramo)
    _mensajes(res)
    return res


def _clave(t: Optional[Tuberia]):
    return None if t is None else (t.material, t.clase, t.nominal, round(t.di_mm, 3))


def _mensajes(res: Resultado) -> None:
    if not res.cumple:
        res.mensajes.insert(0,
            tr("Ni con los mayores diámetros de cada material llega la presión que piden "
            "todas las entradas: falta carga en la fuente o hay que cambiar de material."))
    if not res.cambios:
        res.mensajes.append(tr("Los diámetros de la conducción ya son los óptimos con este criterio."))
        return
    if res.bombeado and res.con_precios:
        res.mensajes.append(
            tr("{len_res_cambios} tramo(s) cambian: entre tubería y energía se ahorran {res_ahorro_anual:,.0f} al año.").format(len_res_cambios=len(res.cambios), res_ahorro_anual=res.ahorro_anual))
    elif res.con_precios:
        res.mensajes.append(
            tr("{len_res_cambios} tramo(s) cambian: la inversión en la conducción pasa de {res_inversion_ante:,.0f} a {res_inversion_desp:,.0f}, con la presión que pide cada entrada.").format(len_res_cambios=len(res.cambios), res_inversion_ante=res.inversion_antes, res_inversion_desp=res.inversion_despues))
    else:
        res.mensajes.append(tr("{len_res_cambios} tramo(s) cambian.").format(len_res_cambios=len(res.cambios)))


def tabla_html(res: Resultado, moneda: str = "") -> str:
    m = f" {moneda}" if moneda else ""
    filas = ["<table border='1' cellspacing='0' cellpadding='3'>",
             tr("<tr><th>Tramo</th><th>Tipo</th><th>L (m)</th><th>Q (L/s)</th><th>Actual</th>"
             "<th>Propuesta</th><th>v (m/s)</th><th>hf antes (m)</th><th>hf después (m)</th></tr>")]
    for c in res.cambios:
        filas.append(
            f"<tr><td>{c.tramo}</td><td>{c.tipo}</td><td>{c.longitud:.0f}</td>"
            f"<td>{c.caudal_ls:.2f}</td><td>{c.actual.etiqueta() if c.actual else ''}</td>"
            f"<td>{c.nueva.etiqueta()}</td><td>{c.velocidad:.2f}</td>"
            f"<td>{c.hf_actual:.2f}</td><td>{c.hf_nueva:.2f}</td></tr>")
    filas.append("</table>")
    resumen = [tr("<p>Inversión en la conducción: {res_inversion_ante:,.0f}{m} → {res_inversion_desp:,.0f}{m}").format(res_inversion_ante=res.inversion_antes, m=m, res_inversion_desp=res.inversion_despues)]
    if res.bombeado:
        resumen.append(tr("; la energía cambia en {res_energia_despue:+,.0f}{m} al año, y el costo anual de tubería y energía baja en {res_ahorro_anual:,.0f}{m}").format(res_energia_despue=res.energia_despues, m=m, res_ahorro_anual=res.ahorro_anual))
    resumen.append(".</p>")
    for etiqueta, antes in res.deficit_antes.items():
        despues = res.deficit_despues.get(etiqueta, antes)
        etiqueta = etiqueta[:1].upper() + etiqueta[1:]
        if res.bombeado:
            resumen.append(tr("<p>{etiqueta}: la ADT cambia en {despues_antes:+.2f} m.</p>").format(etiqueta=etiqueta, despues_antes=despues - antes))
        else:
            resumen.append(tr("<p>{etiqueta}: la entrada más exigente queda con {despues:+.2f} m de presión de sobra (antes {antes:+.2f}).</p>").format(etiqueta=etiqueta, despues=-despues, antes=-antes))
    return "".join(resumen) + "".join(filas)
