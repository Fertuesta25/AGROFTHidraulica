"""Presión nominal de las tuberías: la de trabajo y la de la red parada.

Puro Python: no importa nada de QGIS.

Una tubería se elige por diámetro y por clase, y la clase es una promesa de
presión: un PVC C-7.5 aguanta 7.5 bar de trabajo, ni uno más. El catálogo ya
trae esa presión (`Tuberia.pn_bar`), pero hasta ahora nada la comparaba con lo
que la red le pide al tubo. Aquí se comprueban dos situaciones:

* **En marcha.** La presión que dio el cálculo en los dos extremos del tramo.
* **Parada, con la bomba en cierre.** Es el caso que se olvida. Cuando se
  cierran las válvulas de los sectores con la bomba todavía girando, el caudal
  cae a cero, la bomba sube a su altura de cierre y ya no hay pérdidas que
  descuenten nada: la línea de carga se vuelve horizontal a la cota de la
  fuente más esa altura. En la parte baja de una finca con desnivel es, con
  mucho, la presión más alta que va a ver la tubería, y no la muestra ningún
  cálculo en régimen permanente. Una reductora (PRV) sí la limita aguas abajo,
  así que se tiene en cuenta.

Las dos salen como aviso y no como error: la red se puede calcular igual, pero
un tubo que trabaja por encima de su clase es un reventón esperando su día.
"""

from __future__ import annotations

from .registro import silenciado

from dataclasses import dataclass
from typing import Dict, List, Optional

from .red import Red, TipoValvula
from .i18n import tr
from .i18n import tr

#: 1 bar en metros de columna de agua (agua a 20 °C, g = 9.81).
BAR_A_MCA = 10.197


def pn_mca(tramo) -> Optional[float]:
    """Presión nominal del tubo del tramo, en m.c.a., o None si no se sabe."""
    tub = getattr(tramo, "tuberia", None)
    if tub is None or not getattr(tub, "pn_bar", 0):
        return None
    return tub.pn_bar * BAR_A_MCA


# ---------------------------------------------------------------------------
# La red parada
# ---------------------------------------------------------------------------


def velocidades_de_cierre(turnos) -> Dict[str, float]:
    """{bomba: la mayor velocidad a la que gira en los turnos} (1 = nominal).

    Con variador la bomba no llega a la velocidad nominal: si se cierran las
    válvulas con ella girando, sube a la altura de cierre **de la velocidad a
    la que iba**, que es H0·n², no a la de 60 Hz. La red entera, compuesta de
    los turnos, guarda la bomba a velocidad nominal y daba la parada como si no
    hubiera variador (0.128.0). Se toma el turno que más rápido la hace girar.
    Sin variador todas las velocidades son 1 y no cambia nada.
    """
    salida: Dict[str, float] = {}
    for _etiqueta, r in turnos or ():
        for b in r.bombas():
            n = b.velocidad_bomba if b.velocidad_bomba and b.velocidad_bomba > 0 else 1.0
            salida[b.id] = max(salida.get(b.id, 0.0), n)
    return salida


def alivios_de(red) -> Dict[str, float]:
    """{nudo: tarado en m c.a.} de las válvulas de alivio de los parámetros del
    proyecto («A=45; M2=38.5»). Lo que no se entiende o no es un nudo de la red
    se deja fuera: una errata no puede tumbar la verificación."""
    texto = getattr(getattr(red, "parametros", None), "valvulas_alivio", "") or ""
    salida: Dict[str, float] = {}
    for trozo in str(texto).replace("\n", ";").split(";"):
        if "=" not in trozo:
            continue
        nudo, _igual, valor = trozo.rpartition("=")
        nudo = nudo.strip()
        try:
            tarado = float(valor.strip().lower().replace("m", "").replace(",", ".").strip())
        except ValueError:
            continue
        if nudo and tarado > 0 and nudo in red.nodos:
            salida[nudo] = min(tarado, salida.get(nudo, float("inf")))
    return salida


def alivios_mal_escritos(red) -> List[str]:
    """Los trozos del parámetro que no se pudieron usar, para avisar."""
    texto = getattr(getattr(red, "parametros", None), "valvulas_alivio", "") or ""
    buenos = alivios_de(red)
    malos = []
    for trozo in str(texto).replace("\n", ";").split(";"):
        trozo = trozo.strip()
        if trozo and trozo.rpartition("=")[0].strip() not in buenos:
            malos.append(trozo)
    return malos


def texto_alivios(alivios: Dict[str, float]) -> str:
    return "; ".join(f"{n}={t:g}" for n, t in alivios.items())


def _carga_de_cierre(tramo, velocidad: Optional[float] = None) -> float:
    """Altura que da la bomba a caudal cero, con su ajuste de velocidad."""
    b = tramo.bomba
    if b is None or b.vacia:
        return 0.0
    try:
        h0 = b.h0()
    except Exception:  # noqa: BLE001  una curva rara no puede tumbar la revisión
        silenciado()
        return 0.0
    n = tramo.velocidad_bomba if tramo.velocidad_bomba and tramo.velocidad_bomba > 0 else 1.0
    if velocidad is not None and velocidad > 0:
        n = velocidad
    return max(0.0, h0) * n * n


def cargas_estaticas(red: Red, velocidades: Optional[Dict[str, float]] = None
                     ) -> Dict[str, float]:
    """Carga (m.s.n.m.) de cada nodo con caudal cero y las bombas en cierre.

    `velocidades`: {bomba: velocidad} con la que se cierra cada una
    (`velocidades_de_cierre`); sin ella, la que lleve el tramo.

    Se recorre la red desde cada fuente: por una tubería la carga pasa igual,
    por una bomba sube su altura de cierre, y por una reductora baja a la cota
    del nodo de aguas abajo más su consigna si esa es menor. Una sostenedora o
    una limitadora no limitan nada con el caudal en cero, así que no cambian la
    carga. Si a un nodo se llega por dos caminos se queda la mayor, que es la
    que manda para la tubería.
    """
    adj = red.adyacencia()
    carga: Dict[str, float] = {}
    pila = []
    fuentes = red.fuentes()
    ids_fuente = {f.id for f in fuentes}
    alivios, topes = _valvulas_de_alivio(red, adj, ids_fuente)
    # las de los parámetros del proyecto: el nudo no pasa de su cota más el tarado
    for nudo, tarado in alivios_de(red).items():
        tope = float(red.nodos[nudo].cota or 0.0) + tarado
        topes[nudo] = min(topes.get(nudo, float("inf")), tope)
    for f in fuentes:
        h = f.carga_de_fuente
        if h > carga.get(f.id, float("-inf")):
            carga[f.id] = h
            pila.append(f.id)

    while pila:
        nid = pila.pop()
        h = carga[nid]
        for tid, vec in adj.get(nid, []):
            t = red.tramos[tid]
            h_vec = h
            if tid in alivios:
                # la válvula de alivio descarga a un depósito: no lleva la carga
                # de un lado al otro (aguas abajo manda el depósito)
                continue
            if t.es_bomba:
                # la bomba solo empuja de su nodo inicial al final
                if nid != t.nodo_ini:
                    continue
                h_vec = h + _carga_de_cierre(t, (velocidades or {}).get(tid))
            elif t.es_valvula:
                if t.valvula == TipoValvula.PRV:
                    if nid != t.nodo_ini:
                        continue
                    abajo = red.nodos.get(vec)
                    if abajo is not None:
                        h_vec = min(h, abajo.cota + max(0.0, t.consigna))
                elif t.valvula == TipoValvula.PBV:
                    if nid == t.nodo_ini:
                        h_vec = h - max(0.0, t.consigna)
            nodo_vec = red.nodos.get(vec)
            if nodo_vec is None:
                continue
            # a un depósito no se le cambia la carga: la impone su nivel
            if vec in ids_fuente:
                continue
            # aguas arriba de una válvula de alivio la carga no pasa de su tarado
            h_vec = min(h_vec, topes.get(vec, float("inf")))
            if h_vec > carga.get(vec, float("-inf")) + 1e-9:
                carga[vec] = h_vec
                pila.append(vec)
    return carga


def _valvulas_de_alivio(red: Red, adj, ids_fuente):
    """Las PSV que descargan a un depósito: (sus ids, {nodo de entrada: carga máxima}).

    Una sostenedora tarada que desagua al reservorio es una válvula de alivio:
    con la red parada y la bomba en cierre se abre y la presión a su entrada no
    pasa de la consigna (EPANET lo confirma: en la uva, tarada a 70 m, desagua
    unos 14 L/s y deja la entrada de la conducción en 70 m en vez de 77.6 m).
    Se reconoce porque desde su salida se llega a un depósito sin volver a pasar
    por ella ni por una bomba.
    """
    ids, topes = set(), {}
    for t in red.tramos.values():
        if not t.es_valvula or t.valvula != TipoValvula.PSV:
            continue
        vistos, pila, llega = {t.nodo_ini, t.nodo_fin}, [t.nodo_fin], False
        while pila and not llega:
            nid = pila.pop()
            if nid in ids_fuente:
                llega = True
                break
            for tid, vec in adj.get(nid, []):
                if tid == t.id or red.tramos[tid].es_bomba or vec in vistos:
                    continue
                vistos.add(vec)
                pila.append(vec)
        if not llega:
            continue
        entrada = red.nodos.get(t.nodo_ini)
        if entrada is None:
            continue
        ids.add(t.id)
        tope = entrada.cota + max(0.0, t.consigna)
        topes[t.nodo_ini] = min(topes.get(t.nodo_ini, float("inf")), tope)
    return ids, topes


def presiones_estaticas(red: Red, velocidades: Optional[Dict[str, float]] = None
                        ) -> Dict[str, float]:
    """Presión (m.c.a.) de cada nodo con la red parada y las bombas en cierre."""
    cargas = cargas_estaticas(red, velocidades)
    return {nid: h - red.nodos[nid].cota for nid, h in cargas.items()}


# ---------------------------------------------------------------------------
# La comprobación
# ---------------------------------------------------------------------------


@dataclass
class FilaPN:
    """Una tubería comparada con su clase."""

    tramo: str
    etiqueta: str           # «PVC C-7.5 2"»
    pn_mca: float
    p_trabajo: Optional[float]   # mayor de las dos presiones calculadas
    p_estatica: Optional[float]  # mayor de las dos con la red parada

    @property
    def excede_trabajo(self) -> bool:
        return self.p_trabajo is not None and self.p_trabajo > self.pn_mca + 1e-6

    @property
    def excede_estatica(self) -> bool:
        return self.p_estatica is not None and self.p_estatica > self.pn_mca + 1e-6

    @property
    def uso_pct(self) -> float:
        """La peor de las dos presiones como porcentaje de la PN."""
        peor = max(
            x for x in (self.p_trabajo, self.p_estatica, 0.0) if x is not None
        )
        return 100.0 * peor / self.pn_mca if self.pn_mca > 0 else 0.0


def verificar_pn(red: Red, estatica: bool = True, turnos=None) -> List[FilaPN]:
    """Cada tubería con clase conocida, con sus dos presiones.

    Si la red no está calculada, `p_trabajo` queda en None y solo se compara
    la estática, que no necesita cálculo.

    `turnos`: [(«T1», red calculada del turno)]. Con riego por turnos la red
    entera guarda las presiones del último turno calculado, que no tiene por
    qué ser el que más carga cada tubería: la presión de trabajo es entonces
    la mayor que le toca en cualquier turno (0.124.0).
    """
    p_est = presiones_estaticas(red, velocidades_de_cierre(turnos) or None) \
        if estatica else {}
    por_turno: Dict[str, float] = {}
    for _etiqueta, r in turnos or ():
        for t in r.tuberias():
            ps = [n.presion for n in (r.nodos.get(t.nodo_ini), r.nodos.get(t.nodo_fin))
                  if n is not None and n.presion is not None]
            if ps and max(ps) > por_turno.get(t.id, float("-inf")):
                por_turno[t.id] = max(ps)
    filas: List[FilaPN] = []
    for t in red.tuberias():
        pn = pn_mca(t)
        if pn is None:
            continue
        extremos = [red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)]
        if turnos:
            trabajo = [por_turno[t.id]] if t.id in por_turno else []
        else:
            trabajo = [n.presion for n in extremos
                       if n is not None and n.presion is not None]
        parada = [p_est[n.id] for n in extremos if n is not None and n.id in p_est]
        filas.append(
            FilaPN(
                tramo=t.id,
                etiqueta=t.tuberia.etiqueta(),
                pn_mca=pn,
                p_trabajo=max(trabajo) if trabajo else None,
                p_estatica=max(parada) if parada else None,
            )
        )
    return filas


def tabla_html(filas: List[FilaPN], solo_problemas: bool = False) -> str:
    """Tabla para el panel y la memoria de cálculo."""
    elegidas = [f for f in filas if f.excede_trabajo or f.excede_estatica] if solo_problemas else filas
    if not elegidas:
        return tr("<p>Ninguna tubería pasa su presión nominal.</p>")
    cab = (
        tr("<tr><th align='left'>Tramo</th><th align='left'>Tubería</th>"
        "<th>PN (m)</th><th>Trabajo (m)</th><th>Parada (m)</th><th>Uso</th></tr>")
    )
    filas_html = []
    for f in sorted(elegidas, key=lambda f: -f.uso_pct):
        malo = f.excede_trabajo or f.excede_estatica
        estilo = " style='color:#b91c1c'" if malo else ""

        def num(x):
            return "·" if x is None else f"{x:.1f}"

        filas_html.append(
            f"<tr{estilo}><td>{f.tramo}</td><td>{f.etiqueta}</td>"
            f"<td align='right'>{f.pn_mca:.1f}</td>"
            f"<td align='right'>{num(f.p_trabajo)}</td>"
            f"<td align='right'>{num(f.p_estatica)}</td>"
            f"<td align='right'>{f.uso_pct:.0f} %</td></tr>"
        )
    return "<table cellspacing='0' cellpadding='3'>" + cab + "".join(filas_html) + "</table>"


def nota_variador(red: Red, turnos) -> str:
    """Qué velocidad se usó para la red parada, si no es la nominal: una frase
    para el informe, con lo que saldría a la velocidad nominal. '' sin variador."""
    vel = velocidades_de_cierre(turnos)
    lentas = {b: n for b, n in vel.items() if n < 0.999}
    if not lentas:
        return ""
    con = sum(1 for f in verificar_pn(red, turnos=turnos) if f.excede_estatica)
    sin = sum(1 for f in verificar_pn(red) if f.excede_estatica)
    n = max(lentas.values())
    cierres = []
    for t in red.bombas():
        if t.id in lentas:
            cierres.append((_carga_de_cierre(t, lentas[t.id]), _carga_de_cierre(t, 1.0)))
    detalle = ""
    if cierres:
        a, b = max(c[0] for c in cierres), max(c[1] for c in cierres)
        detalle = tr(" La bomba en cierre da {a:.1f} m en vez de {b:.1f} m.").format(a=a, b=b)
    return (tr("Con variador, la red parada se calcula con la bomba a la velocidad del turno que más la exige ({n_100:.0f} por ciento de la nominal).{detalle} A velocidad nominal (variador en by-pass o llevado a mano a la frecuencia de la red) serían {sin} tubería(s) sobre su clase en vez de {con}: si esa maniobra es posible, proteja la salida con un presostato de alta o una válvula de alivio.").format(n_100=n * 100, detalle=detalle, sin=sin, con=con))

