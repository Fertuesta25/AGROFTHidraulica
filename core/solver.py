"""Solver hidráulico interno para redes ramificadas.

Las redes de riego presurizado son casi siempre dendríticas (árbol), y en ese
caso el balance no necesita el método del gradiente: los caudales se obtienen
acumulando consumos desde las hojas hacia la fuente, y las cargas se propagan
desde la fuente hacia las hojas.

Cuando los emisores se modelan como dependientes de la presión (q = k*H^x) el
caudal y la carga se acoplan, y se resuelve con iteración de punto fijo con
amortiguamiento.

Si la red tiene mallas, este solver se niega a resolver y hay que usar el motor
EPANET (core.epanet). Ese es el reparto de trabajo: este módulo da respuesta
inmediata durante el dibujo, EPANET da la verificación formal.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from . import hidraulica as hyd
from .red import TIPOS_FUENTE, ModoEmisor, Nodo, Red, TipoNodo, factor_locales
from .i18n import tr
from .i18n import tr


class RedNoRamificada(Exception):
    """La red tiene mallas: no la resuelve el solver interno."""


@dataclass
class ResultadoSolver:
    convergio: bool
    iteraciones: int
    error_max_lh: float
    mensajes: List[str]

    # métricas de interés inmediato
    presion_min: float = 0.0
    presion_max: float = 0.0
    nodo_critico: str = ""
    caudal_total_m3s: float = 0.0
    cu: float = 0.0
    du: float = 0.0
    qvar: float = 0.0
    emisores_bajo_minimo: int = 0
    emisores_totales: int = 0
    presion_min_requerida: float = 0.0
    uniformidad_impuesta: bool = False
    emisores_sobre_maximo: int = 0
    #: uniformidad de emisión de Keller y Karmeli (core.emisores.Uniformidad)
    uniformidad_emision: object = None


def calcular_metricas(red: Red, res: "ResultadoSolver" = None) -> "ResultadoSolver":
    """Resume una red ya resuelta: presiones extremas, uniformidad y caudal.

    Se aplica igual a los resultados del solver interno y a los de EPANET, para
    que el informe sea el mismo venga de donde venga.
    """
    if res is None:
        res = ResultadoSolver(convergio=True, iteraciones=0, error_max_lh=0.0, mensajes=[])

    from .emisores import perfil_laterales_equivalentes, presion_minima, presion_maxima

    perfil_laterales_equivalentes(red)
    consumos = [n for n in red.nodos.values() if n.es_consumo and n.presion is not None]
    if consumos:
        critico = min(consumos, key=presion_minima)
        res.presion_min = presion_minima(critico)
        res.presion_max = max(presion_maxima(n) for n in consumos)
        res.nodo_critico = critico.id

    res.caudal_total_m3s = sum(
        (n.caudal_emitido_m3s or 0.0) for n in red.nodos.values() if n.es_consumo
    )

    caudales = [
        n.caudal_emitido_lh for n in red.emisores() if n.caudal_emitido_m3s is not None
    ]
    if caudales:
        u = hyd.uniformidad_caudales(caudales)
        res.cu = u["cu"]
        res.du = u["du"]
        res.qvar = hyd.variacion_caudal(u["q_max"], u["q_min"])
        # Si todos los emisores dan exactamente el mismo caudal, la uniformidad
        # no es un resultado: es el supuesto de partida (demanda fija). Marcarlo
        # evita leer un CU del 100% como si fuera una virtud del diseño.
        res.uniformidad_impuesta = len(caudales) > 1 and res.qvar < 1e-6

    if any(n.presion is not None and n.presion < 0 for n in red.nodos.values()):
        negativos = sum(
            1 for n in red.nodos.values() if n.presion is not None and n.presion < 0
        )
        aviso = tr("{negativos} nodo(s) con presión negativa: la red no alcanza a abastecerse.").format(negativos=negativos)
        if aviso not in res.mensajes:
            res.mensajes.append(aviso)

    emisores = [n for n in red.emisores() if n.emisor is not None]
    res.emisores_totales = len(emisores)
    if emisores:
        res.presion_min_requerida = max(n.emisor.p_min_mca for n in emisores)

    from . import emisores as emisores_mod

    estados = emisores_mod.resumir(red)
    res.emisores_sobre_maximo = estados.cuenta[emisores_mod.SOBRE]
    aviso = emisores_mod.mensaje_sobre_maximo(estados)
    if aviso and aviso not in res.mensajes:
        res.mensajes.append(aviso)
    res.uniformidad_emision = emisores_mod.uniformidad_emision(
        red, getattr(red.parametros, "emisores_por_planta", 1)
    )

    bajos = [
        n for n in emisores if n.presion is not None and n.presion < n.emisor.p_min_mca
    ]
    res.emisores_bajo_minimo = len(bajos)
    if bajos:
        peor = min(bajos, key=lambda n: n.presion)
        aviso = (
            tr("{len_bajos} emisor(es) por debajo de su presión mínima; el peor es {peor_id} con {peor_presion:.1f} m (mínimo {peor_emisor_p_min:.1f} m).").format(len_bajos=len(bajos), peor_id=peor.id, peor_presion=peor.presion, peor_emisor_p_min=peor.emisor.p_min_mca)
        )
        if aviso not in res.mensajes:
            res.mensajes.append(aviso)

    return res


def _arbol(red: Red, raiz: str) -> Tuple[Dict[str, Optional[str]], Dict[str, Optional[str]], List[str]]:
    """BFS desde la raíz.

    Devuelve (padre_nodo, tramo_al_padre, orden_bfs). Lanza RedNoRamificada si
    encuentra una arista que cierra ciclo.
    """
    adj = red.adyacencia()
    padre: Dict[str, Optional[str]] = {raiz: None}
    tramo_padre: Dict[str, Optional[str]] = {raiz: None}
    orden: List[str] = []
    cola = deque([raiz])
    visto_tramo = set()
    while cola:
        nid = cola.popleft()
        orden.append(nid)
        for tid, vec in adj.get(nid, []):
            if tid in visto_tramo:
                continue
            visto_tramo.add(tid)
            if vec in padre:
                raise RedNoRamificada(
                    f"El tramo '{tid}' cierra una malla entre '{nid}' y '{vec}'."
                )
            padre[vec] = nid
            tramo_padre[vec] = tid
            cola.append(vec)
    return padre, tramo_padre, orden


def _presion(n: Nodo, carga: float) -> float:
    """Presión del nodo. Nula en los de carga fija, como la reporta EPANET.

    En un pozo la cota del terreno y el nivel dinámico son cosas distintas, y
    restarlas daría una «presión» negativa que no significa nada.
    """
    if n.tipo in TIPOS_FUENTE or n.carga_fija is not None:
        return 0.0
    return carga - n.cota


def _demanda_nodo(n: Nodo, modo: ModoEmisor) -> float:
    """Caudal de partida del nodo, en m3/s."""
    if n.tipo == TipoNodo.EMISOR and n.emisor is not None:
        return n.emisor.q_nom_m3s
    return n.demanda_m3s


def perdida_gpv(curva, q_ls: float) -> float:
    """Pérdida de una GPV a `q_ls` según su curva [(caudal L/s, pérdida m)].

    Lineal entre puntos; fuera de la curva sigue la pendiente del tramo más
    cercano, que es lo que hace EPANET. Nunca negativa.
    """
    pts = sorted((float(q), float(h)) for q, h in (curva or ()))
    if not pts:
        return 0.0
    if len(pts) == 1:
        return max(0.0, pts[0][1])
    if q_ls <= pts[0][0]:
        (q0, h0), (q1, h1) = pts[0], pts[1]
    elif q_ls >= pts[-1][0]:
        (q0, h0), (q1, h1) = pts[-2], pts[-1]
    else:
        k = next(i for i in range(1, len(pts)) if pts[i][0] >= q_ls)
        (q0, h0), (q1, h1) = pts[k - 1], pts[k]
    if q1 == q0:
        return max(0.0, h1)
    return max(0.0, h0 + (h1 - h0) * (q_ls - q0) / (q1 - q0))


def _perdida_valvula(tramo, q_m3s: float, abajo: Nodo, carga_arriba: float, p) -> float:
    """Pérdida de carga que impone la válvula, en m.

    Sobre un árbol el caudal ya está fijado por la demanda de aguas abajo, así
    que solo hay que decidir cuánta carga se come la válvula. Tres tipos salen
    exactos y los otros tres no, y por eso `revision.avisos_valvulas` los
    advierte en vez de dar un número que parece bueno:

    * **PRV** — limita la presión aguas abajo. Se calcula la carga que habría
      sin ella y, si supera `cota + consigna`, se le quita la diferencia; si no
      llega, la válvula está abierta y solo pierde lo suyo. Es exactamente lo
      que hace EPANET al ponerla «activa» o «abierta».
    * **PBV** — se come la consigna, sin más.
    * **TCV** — la consigna es el coeficiente K de una pérdida local corriente.

    * **GPV** — pierde lo que diga su curva (caudal L/s, pérdida m) a ese
      caudal, interpolando entre puntos y, pasado el último, siguiendo la
      pendiente del último tramo, como EPANET. Es el cabezal que pone
      «Insertar bomba»: hasta la 0.59.6 aquí se tomaba como abierta y en el
      cálculo por turnos los filtros no perdían nada. Sin curva, abierta.

    En PSV y FCV se calcula como abierta. Una FCV solo puede *recortar* el
    caudal, y recortarlo obliga a repartir el déficit aguas abajo, que es un
    problema distinto del que resuelve este solver; una PSV estrangula en
    función de lo que pasa aguas arriba.
    """
    from .red import TipoValvula

    d = tramo.diametro_valvula_m
    menor = 0.0
    if p.incluir_perdidas_locales and tramo.k_local > 0 and d > 0:
        menor = hyd.hf_local(q_m3s, d, tramo.k_local)

    tipo = tramo.valvula
    if tipo == TipoValvula.TCV:
        if d <= 0 or tramo.consigna <= 0:
            return menor
        return menor + hyd.hf_local(q_m3s, d, tramo.consigna)
    if tipo == TipoValvula.PBV:
        return menor + max(0.0, tramo.consigna)
    if tipo == TipoValvula.GPV:
        return menor + perdida_gpv(tramo.curva_valvula, abs(q_m3s) * 1000.0)
    if tipo == TipoValvula.PRV:
        techo = abajo.cota + tramo.consigna
        sin_regular = carga_arriba - menor
        if sin_regular <= techo:
            return menor           # abierta: no llega ni a la consigna
        return carga_arriba - techo
    return menor


def resolver(
    red: Red,
    max_iter: int = 300,
    tol_lh: float = 0.001,
    relajacion: float = 0.7,
) -> ResultadoSolver:
    """Resuelve la red y escribe los resultados en los objetos Nodo y Tramo.

    tol_lh: criterio de convergencia sobre el mayor cambio de caudal emitido
    entre iteraciones, en L/h.

    La iteración de punto fijo se amortigua de forma adaptativa: si el error
    crece, se reduce el factor de relajación; si baja de forma sostenida, se
    sube poco a poco. Con relajación fija, una red muy justa de emisores
    dependientes de la presión oscila y no converge.
    """
    p = red.parametros
    hyd.fijar_temperatura_agua(getattr(p, "temperatura_agua", 20.0))
    mensajes: List[str] = []

    fuentes = red.fuentes()
    if not fuentes:
        raise ValueError(tr("La red no tiene fuente: agregue un reservorio o un punto de bombeo."))

    red.limpiar_resultados()

    # Un árbol por cada fuente. Los nodos no alcanzados quedan sin resultado.
    arboles = []
    cubiertos: set = set()
    for f in fuentes:
        if f.id in cubiertos:
            continue
        padre, tramo_padre, orden = _arbol(red, f.id)
        cubiertos |= set(orden)
        arboles.append((f, padre, tramo_padre, orden))

    faltantes = set(red.nodos) - cubiertos
    if faltantes:
        mensajes.append(
            tr("{len_faltantes} nodo(s) no conectados a ninguna fuente quedaron sin calcular.").format(len_faltantes=len(faltantes))
        )

    # Dos fuentes en el mismo árbol es el caso de los dos depósitos unidos por
    # una conducción: el caudal lo impone la diferencia de nivel y no el
    # consumo, que es justo lo contrario de lo que hace este solver. Sale cero,
    # y sin este aviso sale cero en silencio, que es peor.
    for f, _padre, _tp, orden in arboles:
        otras = [n for n in orden if n != f.id and n in {x.id for x in fuentes}]
        if otras:
            mensajes.append(
                tr("«{f_id}» está unido a otra(s) fuente(s) ({join_otras_4}): entre dos niveles fijos el caudal lo manda la diferencia de cotas, y eso solo lo resuelve EPANET. Aquí saldrá cero.").format(f_id=f.id, join_otras_4=', '.join(otras[:4]))
            )
            break

    # demanda inicial
    demanda: Dict[str, float] = {
        nid: _demanda_nodo(n, p.modo_emisor) for nid, n in red.nodos.items()
    }
    if not any(q > 0 for q in demanda.values()):
        mensajes.append(
            tr("Ningún nodo consume agua: todos los caudales salen cero. Ponga el "
            "caudal de los emisores o la demanda de los hidrantes.")
        )

    def pase(dem: Dict[str, float]) -> Dict[str, float]:
        """Un barrido completo: caudales de hojas a raíz y cargas de raíz a hojas.

        Escribe los resultados en los tramos y devuelve la carga de cada nodo.
        """
        # ---- 1. caudales: acumulación de hojas a raíz -------------------
        caudal_tramo: Dict[str, float] = {}
        for _f, padre, tramo_padre, orden in arboles:
            acum: Dict[str, float] = {nid: dem.get(nid, 0.0) for nid in orden}
            for nid in reversed(orden):          # BFS invertido == post-orden válido
                pid = padre[nid]
                if pid is None:
                    continue
                acum[pid] += acum[nid]
                tid = tramo_padre[nid]
                if tid is not None:
                    caudal_tramo[tid] = acum[nid]

        # ---- 2. cargas: propagación de raíz a hojas ---------------------
        carga: Dict[str, float] = {}
        for f, padre, tramo_padre, orden in arboles:
            carga[f.id] = f.carga_de_fuente
            for nid in orden:
                if nid == f.id:
                    continue
                pid = padre[nid]
                tid = tramo_padre[nid]
                tramo = red.tramos[tid] if tid else None
                perdida = 0.0
                if tramo is not None and tramo.es_bomba:
                    # una bomba no pierde carga: la aporta. El signo se invierte
                    # y el «hf» del tramo se guarda en negativo, que es como lo
                    # reporta EPANET para las bombas.
                    q = caudal_tramo.get(tid, 0.0)
                    ganancia = 0.0
                    if tramo.bomba is not None and not tramo.bomba.vacia:
                        ganancia = tramo.bomba.carga(q, tramo.velocidad_bomba)
                    tramo.caudal_m3s = q
                    tramo.velocidad = None
                    tramo.hf = -ganancia
                    tramo.grad_hidraulico = None
                    perdida = -ganancia
                elif tramo is not None and tramo.es_valvula:
                    q = caudal_tramo.get(tid, 0.0)
                    perdida = _perdida_valvula(tramo, q, red.nodos[nid], carga[pid], p)
                    tramo.caudal_m3s = q
                    d = tramo.diametro_valvula_m
                    tramo.velocidad = hyd.velocidad(q, d) if d > 0 else None
                    tramo.hf = perdida
                    tramo.hf_continua = 0.0
                    tramo.hf_local_m = perdida
                    tramo.grad_hidraulico = None
                elif tramo is not None and tramo.tuberia is not None:
                    q = caudal_tramo.get(tid, 0.0)
                    d = tramo.tuberia.di_m
                    perdida = hyd.hf(
                        q,
                        tramo.longitud_hidraulica,
                        d,
                        p.metodo_perdida,
                        tramo.tuberia.c_hw,
                        tramo.tuberia.rug_mm,
                    )
                    continua = perdida
                    local = 0.0
                    if p.incluir_perdidas_locales:
                        if tramo.k_local > 0:
                            local = hyd.hf_local(q, d, tramo.k_local)
                        else:
                            local = continua * factor_locales(p, tramo)
                        perdida = continua + local
                    tramo.caudal_m3s = q
                    tramo.velocidad = hyd.velocidad(q, d)
                    tramo.hf = perdida
                    tramo.hf_continua = continua
                    tramo.hf_local_m = local
                    # El gradiente es SOLO la fricción: es lo que se compara con
                    # las tablas y con un cálculo a mano. Metiéndole el tanto
                    # alzado de accesorios, J deja de cuadrar con nada.
                    tramo.grad_hidraulico = (
                        1000.0 * continua / tramo.longitud_hidraulica
                        if tramo.longitud_hidraulica else 0.0
                    )
                carga[nid] = carga[pid] - perdida
        return carga

    convergio = False
    error_max = 0.0
    error_previo = float("inf")
    factor = relajacion
    it = 0

    for it in range(1, max_iter + 1):
        carga = pase(demanda)

        # ---- 3. emisores dependientes de la presión ---------------------
        if p.modo_emisor != ModoEmisor.EMISOR_PRESION:
            for nid, h in carga.items():
                n = red.nodos[nid]
                n.carga = h
                n.presion = _presion(n, h)
                n.caudal_emitido_m3s = demanda.get(nid, 0.0)
            convergio = True
            error_max = 0.0
            break

        error_max = 0.0
        objetivo: Dict[str, float] = {}
        for nid, h in carga.items():
            n = red.nodos[nid]
            n.carga = h
            n.presion = _presion(n, h)
            if n.tipo != TipoNodo.EMISOR or n.emisor is None:
                continue
            q_nuevo_lh = n.emisor.caudal_lh(max(0.0, n.presion))
            q_nuevo = q_nuevo_lh / 3_600_000.0
            q_viejo = demanda.get(nid, 0.0)
            error_max = max(error_max, abs(q_nuevo - q_viejo) * 3_600_000.0)
            objetivo[nid] = q_nuevo

        if error_max < tol_lh:
            convergio = True
            break

        # amortiguamiento adaptativo
        if error_max > error_previo:
            factor = max(factor * 0.5, 0.05)
        elif error_max < 0.5 * error_previo:
            factor = min(factor * 1.1, 0.9)
        error_previo = error_max

        for nid, q_nuevo in objetivo.items():
            demanda[nid] += factor * (q_nuevo - demanda[nid])

    if p.modo_emisor == ModoEmisor.EMISOR_PRESION:
        # Pase final con las demandas ya convergidas, para que los caudales de
        # los tramos y los de los emisores cierren el balance de masa exacto.
        carga = pase(demanda)
        for nid, h in carga.items():
            n = red.nodos[nid]
            n.carga = h
            n.presion = _presion(n, h)
            n.caudal_emitido_m3s = demanda.get(nid, 0.0)

    if not convergio and p.modo_emisor == ModoEmisor.EMISOR_PRESION:
        mensajes.append(
            tr("ATENCIÓN: el cálculo no convergió en {max_iter} iteraciones (error {error_max:.3f} L/h). Los resultados NO son fiables. Suele pasar cuando la red está muy por debajo de la presión que necesita: corrija el diseño y vuelva a calcular.").format(max_iter=max_iter, error_max=error_max)
        )

    # ---- métricas -------------------------------------------------------
    res = ResultadoSolver(
        convergio=convergio,
        iteraciones=it,
        error_max_lh=error_max,
        mensajes=mensajes,
    )
    calcular_metricas(red, res)

    return res
