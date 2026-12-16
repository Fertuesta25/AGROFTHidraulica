"""Golpe de ariete simulado: el transitorio de la parada de la bomba.

Puro Python: no importa nada de QGIS.

`ariete.py` estima el golpe con Joukowsky o Michaud: un número para toda la
conducción, sin perfil. Aquí se **simula**: método de las características
(MOC) sobre la conducción principal, desde la salida de la bomba, punto a
punto del perfil, con lo que la protege.

**El modelo.**

* Cada tramo de la conducción se parte en trozos de largo a·Δt (la celeridad de
  Korteweg de su tubería, ajustada para que el número de trozos sea entero), y
  en cada paso de tiempo se resuelven las dos características,
  C⁺: H = C_P − B·Q  y  C⁻: H = C_M + B·Q, con B = a/(g·A) y el rozamiento
  cuasi permanente del cálculo en régimen (R = hf / Q²).
* **La bomba** se para por un corte de luz: su caudal cae linealmente a cero en
  el tiempo de Mendiluce (el mismo de la estimación) y la válvula de retención
  no deja que el agua vuelva.
* **Las derivaciones** (los ramales que salen de la conducción hacia las
  subunidades) y el final de la línea entregan como un orificio,
  q = q₀·√((H − z)/(H₀ − z)): con menos presión sale menos agua, y sin presión
  no sale nada.
* **Separación de columna** donde no hay protección: si la presión baja a la de
  vapor (−10.1 m a nivel del mar y 20 °C; menos en altura), se abre una cavidad de vapor en el nudo (modelo de cavidad
  discreta, DVCM) y la presión se queda ahí; cuando la cavidad se cierra, las
  dos columnas chocan y eso da la sobrepresión que la estimación no ve.
* **Ventosa anti-golpe** (Wylie y Streeter): si la presión baja de la
  atmosférica entra aire por el orificio grande y sale por el chico, con flujo
  subsónico o sónico; la bolsa es gas ideal isotermo con su masa conservada. Al
  volver el agua el aire se comprime y hace de colchón, que es lo que consigue
  la salida lenta del dispositivo anti-golpe.
* **Calderín**: a la salida de la bomba, con el aire en marcha y el volumen
  de `ariete.dimensionar_calderin`, aire politrópico (n = 1.2).

Es lo que hace un programa de transitorios para una línea; no simula los
ramales enteros ni la bomba con su inercia real (eso pide su curva de par y
su momento de inercia, que las fichas no traen).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# una sola gravedad para todo el plugin (0.115.0)
from .hidraulica import G   # noqa: E402
from .npsh import atmosfera_de   # noqa: E402
from .i18n import tr
from .i18n import tr

#: a nivel del mar y 20 °C; `simular` usa las del sitio (altitud de la fuente y
#: temperatura del agua del proyecto) y las deja en el resultado
P_ATM = 10.33
P_VAPOR = -10.09         # m, presión de vapor del agua, manométrica
P_VENTOSA = -1.0
#: ventosa anti-golpe: orificio de entrada de aire (grande) y de salida (pequeño)
D_ENTRADA_AIRE = 0.050
D_SALIDA_AIRE = 0.005
CD_AIRE = 0.6
R_AIRE = 287.0
T_AIRE = 293.15
RHO_G = 1000.0 * G


def _masa_aire(p_abs: float, p_atm: float = P_ATM) -> float:
    """kg/s de aire que entra (+) o sale (−) por la ventosa con la presión
    absoluta p_abs (Pa) dentro (Wylie y Streeter, flujo subsónico o sónico)."""
    p0 = p_atm * RHO_G
    rho0 = p0 / (R_AIRE * T_AIRE)
    if p_abs < p0:
        a = CD_AIRE * math.pi * D_ENTRADA_AIRE ** 2 / 4.0
        r = max(p_abs, 1.0) / p0
        if r > 0.528:
            return a * math.sqrt(max(0.0, 7.0 * p0 * rho0 * (r ** 1.4286 - r ** 1.714)))
        return a * 0.686 * p0 / math.sqrt(R_AIRE * T_AIRE)
    a = CD_AIRE * math.pi * D_SALIDA_AIRE ** 2 / 4.0
    r = p0 / p_abs
    if r > 0.528:
        return -a * p_abs * math.sqrt(max(0.0, 7.0 / (R_AIRE * T_AIRE)
                                          * (r ** 1.4286 - r ** 1.714)))
    return -a * 0.686 * p_abs / math.sqrt(R_AIRE * T_AIRE)
N_GAS = 1.2
MAX_TROZOS = 400
TROZOS = 200


@dataclass
class Envolvente:
    s: float                 # m desde la salida de la bomba
    z: float                 # cota
    h0: float                # carga en marcha
    h_max: float
    h_min: float

    @property
    def p_max(self) -> float:
        return self.h_max - self.z

    @property
    def p_min(self) -> float:
        return self.h_min - self.z


@dataclass
class ResultadoTransitorio:
    puntos: List[Envolvente] = field(default_factory=list)
    tramos: List[str] = field(default_factory=list)
    dt: float = 0.0
    duracion: float = 0.0
    tiempo_parada: float = 0.0
    proteccion: str = "ninguna"
    #: s donde hubo cavidad de vapor (separación de columna)
    separacion: List[float] = field(default_factory=list)
    #: s de las ventosas que llegaron a admitir aire, con el volumen máximo (L)
    aire: List[Tuple[float, float]] = field(default_factory=list)
    calderin_min_l: Optional[float] = None    # agua que le queda en lo peor
    #: tanques unidireccionales: (s, agua entregada m³, se vació)
    tanques: List[Tuple[float, float, bool]] = field(default_factory=list)
    serie_bomba: List[Tuple[float, float]] = field(default_factory=list)   # (t, p)
    mensajes: List[str] = field(default_factory=list)
    #: atmósfera del sitio con la que se simuló, m (0.115.0)
    p_atm: float = P_ATM
    p_vapor: float = P_VAPOR
    #: cómo se paró la bomba: "inercia" (el grupo frenándose) o "rampa" (0.116.0)
    modelo_bomba: str = "rampa"
    inercia: float = 0.0             # kg·m² del grupo, con el volante
    inercia_estimada: bool = True
    rpm: float = 0.0

    @property
    def p_min(self) -> Optional[Envolvente]:
        return min(self.puntos, key=lambda e: e.p_min) if self.puntos else None

    @property
    def p_max(self) -> Optional[Envolvente]:
        return max(self.puntos, key=lambda e: e.p_max) if self.puntos else None


# ---------------------------------------------------------------------------
# la línea
# ---------------------------------------------------------------------------


@dataclass
class _Tubo:
    id: str
    largo: float
    area: float
    a: float                 # celeridad ajustada
    n: int                   # trozos
    b: float                 # a/(gA)
    r: float                 # rozamiento por trozo
    q0: float
    z: List[float]           # cota de cada punto 0..n
    h0: List[float]


def _orden(red, ids: Sequence[str]) -> Optional[List[Tuple[str, str, str]]]:
    """[(tramo, nodo de arriba, nodo de abajo)] en el sentido del agua."""
    arbol = red.arbol()
    salida = []
    for tid in ids:
        t = red.tramos.get(tid)
        if t is None:
            return None
        e = arbol.get(t.nodo_fin)
        if e is not None and e[1] == tid:
            salida.append((tid, t.nodo_ini, t.nodo_fin))
        else:
            salida.append((tid, t.nodo_fin, t.nodo_ini))
    return salida


def _carga(n) -> Optional[float]:
    if n is None:
        return None
    if n.carga is not None:
        return n.carga
    return n.cota + n.presion if n.presion is not None else None


@dataclass
class TanqueUnidireccional:
    """Depósito abierto unido a la línea por una válvula de retención: cuando la
    carga de la línea baja de su lámina, entrega agua por gravedad; en marcha la
    retención está cerrada (la lámina va por debajo de la piezométrica)."""

    s: float                 # m desde la salida de la bomba
    nivel: float             # cota de la lámina al empezar, m s.n.m.
    area: float              # m² de la planta del tanque
    alto_agua: float = 2.0   # m de agua útil: con menos, se vacía


def simular(red, escenario, calderin=None, ventosas: Sequence[Tuple[str, float, float]] = (),
            duracion: Optional[float] = None, con_ventosas: bool = False,
            con_calderin: bool = True, tanques: Sequence[TanqueUnidireccional] = (),
            tiempo_parada: Optional[float] = None,
            ventosas_s: Sequence[float] = (),
            inercia_extra: float = 0.0,
            modelo_bomba: str = "auto") -> ResultadoTransitorio:
    """Simula la parada de la bomba de `escenario` (ariete.EscenarioAriete).

    `red`, calculada (la del turno). `calderin`, el de `ariete` (o None).
    `ventosas`: [(tramo, x, y)] de las que haya en la conducción.
    `tanques`: tanques unidireccionales en la línea (0.113.0).
    `tiempo_parada`: el de la bomba con volante de inercia (si no, Mendiluce).
    `ventosas_s`: ventosas anti-golpe de más, por su distancia a la bomba.
    `modelo_bomba`: "auto" frena el grupo con su inercia y su curva si la bomba
    tiene curva y rpm (`bomba_transitorio`); si no, o con "rampa" o con un
    `tiempo_parada` dado, el caudal cae en línea recta en ese tiempo.
    `inercia_extra`: la de un volante de inercia, kg·m².
    """
    from .ariete import celeridad

    res = ResultadoTransitorio(tramos=list(escenario.tramos),
                               tiempo_parada=tiempo_parada or escenario.tiempo)
    p_atm, p_vapor = atmosfera_de(red)
    res.p_atm, res.p_vapor = p_atm, p_vapor
    orden = _orden(red, escenario.tramos)
    if not orden:
        res.mensajes.append(tr("No se encontró la conducción en la red."))
        return res

    # -- régimen permanente y celeridades -----------------------------------
    datos = []
    for tid, arriba, abajo in orden:
        t = red.tramos[tid]
        a = celeridad(t.tuberia)
        na, nb = red.nodos.get(arriba), red.nodos.get(abajo)
        ha, hb = _carga(na), _carga(nb)
        if a is None or t.tuberia is None or ha is None or hb is None or t.longitud <= 0:
            res.mensajes.append(tr("Al tramo {tid} le falta tubería, celeridad o cálculo: la simulación se corta ahí.").format(tid=tid))
            break
        datos.append((tid, arriba, abajo, t, a, na, nb, ha, hb))
    if not datos:
        return res
    largo_total = sum(d[3].longitud for d in datos)
    a_media = largo_total / sum(d[3].longitud / d[4] for d in datos)
    # unos 200 trozos en toda la línea: los tramos muy cortos quedan en uno, con
    # la celeridad ajustada; nunca más de MAX_TROZOS
    # los tramos más cortos que a·Δt (uniones, piezas de un metro) quedan en un
    # trozo con la celeridad ajustada: tomar el Δt del más corto multiplicaba
    # los pasos sin ganar nada (un caso real: 2.9 ms y 8 s por simulación)
    dt = largo_total / (a_media * TROZOS)
    res.dt = dt

    tubos: List[_Tubo] = []
    for tid, arriba, abajo, t, a, na, nb, ha, hb in datos:
        n = max(1, int(round(t.longitud / (a * dt))))
        area = math.pi * t.tuberia.di_m ** 2 / 4.0
        a_aj = t.longitud / (n * dt)
        q0 = abs(t.caudal_m3s or 0.0)
        hf = max(0.0, ha - hb - (0.0))
        r = (hf / n) / (q0 * q0) if q0 > 1e-9 else 0.0
        z = [na.cota + (nb.cota - na.cota) * j / n for j in range(n + 1)]
        h0 = [ha + (hb - ha) * j / n for j in range(n + 1)]
        tubos.append(_Tubo(tid, t.longitud, area, a_aj, n, a_aj / (G * area), r, q0, z, h0))

    # derivaciones: lo que sale de la línea en cada nudo de la conducción. Si
    # las subunidades se cierran al perder presión, el orificio descarga con la
    # presión que sobra por encima de la de cierre, q = k·√(h − z − p_cierre):
    # la descarga se apaga suave al acercarse a ella, como la válvula que cierra
    # o el gotero antidrenante, y nunca de golpe
    cierran = bool(getattr(red.parametros, "subunidades_cierran", False))
    p_cierre = max(0.0, float(getattr(red.parametros, "presion_cierre_subunidad", 3.0) or 0.0))
    if not cierran:
        p_cierre = 0.0
    nudos_k = []       # coeficiente del orificio en el nudo final de cada tubo
    for i, tb in enumerate(tubos):
        q_sale = tb.q0 - (tubos[i + 1].q0 if i + 1 < len(tubos) else 0.0)
        z_n, h_n = tb.z[-1], tb.h0[-1]
        carga = h_n - z_n - p_cierre
        if carga <= 0.01:
            carga = h_n - z_n          # ya en marcha por debajo del cierre: no cierra
        k = q_sale / math.sqrt(carga) if q_sale > 1e-9 and carga > 0.01 else 0.0
        nudos_k.append(k)

    # ventosas: el punto de la malla más cercano
    s_ini, s = [], 0.0
    for tb in tubos:
        s_ini.append(s)
        s += tb.largo
    con_aire = set()                    # (i tubo, j punto)
    if con_ventosas:
        por_id = {tb.id: i for i, tb in enumerate(tubos)}
        for tid, x, y in ventosas or ():
            if tid not in por_id:
                continue
            i = por_id[tid]
            _t, arriba, abajo, *_r = datos[i]
            na, nb = red.nodos[arriba], red.nodos[abajo]
            dx, dy = nb.x - na.x, nb.y - na.y
            l2 = dx * dx + dy * dy
            f = ((x - na.x) * dx + (y - na.y) * dy) / l2 if l2 > 0 else 0.0
            j = int(round(max(0.0, min(1.0, f)) * tubos[i].n))
            if j == tubos[i].n and i + 1 < len(tubos):
                i, j = i + 1, 0
            con_aire.add((i, j))
        con_aire.add((0, 0))            # la de la salida de la bomba

    def punto_de(s_buscado: float):
        """(tubo, punto) de la malla más cercano a esa distancia de la bomba."""
        for i, tb in enumerate(tubos):
            if s_buscado <= s_ini[i] + tb.largo + 1e-9 or i == len(tubos) - 1:
                f = (s_buscado - s_ini[i]) / tb.largo if tb.largo > 0 else 0.0
                j = int(round(max(0.0, min(1.0, f)) * tb.n))
                if j == tb.n and i + 1 < len(tubos):
                    return i + 1, 0
                return i, j
        return 0, 0

    if ventosas_s:
        con_aire.add((0, 0))
        for sv in ventosas_s:
            i, j = punto_de(sv)
            # dos bolsas de aire a uno o dos puntos de malla se estorban (la
            # malla las ve como una sola cavidad que oscila): con una basta
            if any(ii == i and abs(jj - j) <= 2 for ii, jj in con_aire):
                continue
            con_aire.add((i, j))
    # tanques: [lámina, fondo, área, agua entregada]
    tanque_estado: Dict[Tuple[int, int], List[float]] = {}
    for tq in tanques or ():
        tanque_estado[punto_de(tq.s)] = [tq.nivel, tq.nivel - tq.alto_agua,
                                         max(tq.area, 1e-6), 0.0]

    # -- estado -------------------------------------------------------------
    H = [list(tb.h0) for tb in tubos]
    Q = [[tb.q0] * (tb.n + 1) for tb in tubos]
    hmax = [list(tb.h0) for tb in tubos]
    hmin = [list(tb.h0) for tb in tubos]
    cavidad: Dict[Tuple[int, int], float] = {}       # vapor
    aire: Dict[Tuple[int, int], List[float]] = {}     # [volumen, constante p·Vⁿ, máximo]
    separacion = set()

    q_bomba0 = tubos[0].q0 + 0.0
    t_parada = max(tiempo_parada or escenario.tiempo, dt)
    grupo = None
    if modelo_bomba != "rampa" and tiempo_parada is None:
        from . import bomba_transitorio as bt
        try:
            grupo = bt.grupo_de(red, escenario, q_bomba0, tubos[0].h0[0], inercia_extra)
        except Exception:  # noqa: BLE001  sin grupo se para con la rampa de siempre
            grupo = None
    if grupo is not None:
        res.modelo_bomba = "inercia"
        res.inercia = grupo.inercia
        res.inercia_estimada = grupo.inercia_estimada
        res.rpm = grupo.rpm * grupo.alfa0
        # escala de tiempo del frenado: la energía del giro entre la potencia
        w0 = grupo.omega_ficha * grupo.alfa0
        t_parada = max(dt, 0.5 * grupo.inercia * w0 * w0 / max(grupo.potencia0, 1.0))
    usa_calderin = con_calderin and calderin is not None
    if usa_calderin:
        z0 = tubos[0].z[0]
        u = calderin.aire_inicial_m3
        c_gas = (tubos[0].h0[0] - z0 + p_atm) * u ** N_GAS
        u_max = u
        volumen = calderin.volumen_total_m3
    if duracion is None:
        # el golpe: la parada y unas cuantas idas y vueltas de la onda. Más allá
        # la línea se vacía despacio por las derivaciones, que ya no es golpe
        duracion = min(60.0, max(10.0, (6.0 if grupo is not None else 3.0) * t_parada,
                                 6.0 * largo_total / a_media))
    res.duracion = duracion
    pasos = int(duracion / dt)

    def limite(i, j):
        # en una ventosa manda el aire (abajo), no un tope fijo
        return p_vapor

    def solver_aire(clave, z, qs):
        """La ventosa con su bolsa de aire (Wylie y Streeter): entra aire por el
        orificio grande cuando la presión baja de la atmosférica y sale por el
        pequeño (anti-golpe) cuando sube; masa de aire conservada, gas ideal
        isotermo y volumen por la regla del trapecio. Devuelve (H, Qin, Qout) o
        None si la bolsa se cerró (sin aire, el nudo vuelve a ser normal)."""
        v, m, qnet0, vmax = aire[clave]

        def estado(pg):
            h = z + pg
            q_in, q_out = qs(h)
            vn = v + dt * 0.5 * ((q_out - q_in) + qnet0)
            p_abs = (pg + p_atm) * RHO_G
            mn = max(0.0, m + dt * _masa_aire(p_abs, p_atm))
            return h, q_in, q_out, vn, mn, p_abs * max(vn, 0.0) - mn * R_AIRE * T_AIRE

        lo, hi = p_vapor, 300.0
        if estado(lo)[5] > 0:
            hi = lo
        else:
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                if estado(mid)[5] > 0:
                    hi = mid
                else:
                    lo = mid
        h, q_in, q_out, vn, mn, _f = estado(hi)
        if vn <= 1e-9 or mn <= 1e-12 and vn <= 1e-6:
            del aire[clave]
            return None
        aire[clave] = [vn, mn, q_out - q_in, max(vmax, vn)]
        return h, q_in, q_out

    def nudo(i, j, cp, bp, cm, bm, k, q_entra=None):
        """(H, Q que llega, Q que sale) en un nudo: interior, unión o final.

        `cp`/`bp`: la C⁺ de aguas arriba (None si no hay); `cm`/`bm`: la C⁻ de
        aguas abajo (None si es el final). `k`: orificio de la derivación.
        `q_entra`: caudal impuesto que llega (la bomba)."""
        z = tubos[i].z[j]
        clave = (i, j)
        lim = limite(i, j)

        def qs(h):
            q_in = q_entra if q_entra is not None else (cp - h) / bp
            q_out = (h - cm) / bm if cm is not None else 0.0
            return q_in, q_out

        # aire en la ventosa
        if clave in aire:
            hecho = solver_aire(clave, z, qs)
            if hecho is not None:
                return hecho
        # cavidad de vapor abierta
        if clave in cavidad:
            h = z + p_vapor
            q_in, q_out = qs(h)
            v = cavidad[clave] + dt * (q_out - q_in)
            if v > 0:
                cavidad[clave] = v
                return h, q_in, q_out
            del cavidad[clave]              # se cierra: las columnas chocan
        # sin cavidad: la derivación como orificio
        if q_entra is not None:
            h = cm + bm * q_entra if cm is not None else z
        else:
            inv = 1.0 / bp + (1.0 / bm if cm is not None else 0.0)
            c_lin = (cp - z) / bp + ((cm - z) / bm if cm is not None else 0.0)
            c_ef = c_lin - inv * p_cierre
            if k > 0 and c_ef > 0:
                x = (-k + math.sqrt(k * k + 4.0 * inv * c_ef)) / (2.0 * inv)
                h = z + p_cierre + x * x
            else:
                h = z + c_lin / inv
        # tanque unidireccional: si la línea baja de su lámina, entrega agua
        if clave in tanque_estado:
            st = tanque_estado[clave]
            if st[0] > st[1] + 1e-9 and h < st[0]:
                h = st[0]
                q_in, q_out = qs(h)
                qt = max(0.0, q_out - q_in)
                st[3] += qt * dt
                st[0] = max(st[1], st[0] - qt * dt / st[2])
                return h, q_in, q_out
        if clave in con_aire and h - z < 0.0:
            # la ventosa se abre: empieza a entrar aire
            aire[clave] = [0.0, 0.0, 0.0, 0.0]
            hecho = solver_aire(clave, z, qs)
            if hecho is not None:
                return hecho
        if h - z < lim:
            h = z + lim
            q_in, q_out = qs(h)
            cavidad[clave] = max(0.0, dt * (q_out - q_in))
            separacion.add(clave)
            return h, q_in, q_out
        q_in, q_out = qs(h)
        return h, q_in, q_out

    serie = []
    q_bomba_ant = q_bomba0
    # por tubo, los puntos con ventosa o tanque: los únicos que no van derecho
    especiales = [set() for _ in tubos]
    for (i_e, j_e) in list(con_aire) + list(tanque_estado):
        especiales[i_e].add(j_e)
    for paso in range(1, pasos + 1):
        t = paso * dt
        Hn = [list(x) for x in H]
        Qn = [list(x) for x in Q]
        for i, tb in enumerate(tubos):
            Hi, Qi, Hni, Qni, zi = H[i], Q[i], Hn[i], Qn[i], tb.z
            b_t, r_t = tb.b, tb.r
            esp = especiales[i]
            for j in range(1, tb.n):
                qa, qb = Qi[j - 1], Qi[j + 1]
                cp = Hi[j - 1] + b_t * qa - r_t * qa * abs(qa)
                cm = Hi[j + 1] - b_t * qb + r_t * qb * abs(qb)
                # el punto corriente (sin ventosa, tanque ni cavidad) va derecho:
                # es la inmensa mayoría y no necesita pasar por `nudo` (0.116.0)
                if j not in esp and (not cavidad or (i, j) not in cavidad):
                    h = 0.5 * (cp + cm)
                    if h - zi[j] >= p_vapor:
                        Hni[j] = h
                        Qni[j] = (cp - cm) / (2.0 * b_t)
                        continue
                h, q_in, q_out = nudo(i, j, cp, b_t, cm, b_t, 0.0)
                Hni[j] = h
                Qni[j] = 0.5 * (q_in + q_out)
        # la salida de la bomba (con el calderín, si lo hay)
        tb = tubos[0]
        cm = H[0][1] - tb.b * Q[0][1] + tb.r * Q[0][1] * abs(Q[0][1])
        if grupo is None:
            q_bomba = q_bomba0 * max(0.0, 1.0 - t / t_parada)
        else:
            grupo.frenar(dt, q_bomba_ant, H[0][0] - grupo.h_succion)
            if usa_calderin or (0, 0) in aire or (0, 0) in cavidad:
                # el nudo lo gobierna el calderín o una bolsa: contra su carga
                q_bomba = grupo.caudal_contra(H[0][0])
            else:
                q_bomba = grupo.caudal_con_linea(cm, tb.b)
            if q_bomba <= 0.0 and not grupo.cerrada:
                grupo.cerrada = True
                grupo.t_cierre = t
            q_bomba_ant = q_bomba
        if usa_calderin:
            z0 = tb.z[0]

            # el agua que sale del calderín (qv > 0) deja más sitio al aire
            def g(qv):
                u_n = u + dt * qv
                return cm + tb.b * (q_bomba + qv) - (z0 - p_atm + c_gas / u_n ** N_GAS)

            lo, hi = -(u - 1e-6) / dt, 10.0
            for _ in range(80):
                mid = 0.5 * (lo + hi)
                if g(mid) > 0:
                    hi = mid
                else:
                    lo = mid
            qv = 0.5 * (lo + hi)
            u = u + dt * qv
            u_max = max(u_max, u)
            h0n = z0 - p_atm + c_gas / u ** N_GAS
            Hn[0][0], Qn[0][0] = h0n, q_bomba + qv
        else:
            h, _qi, q_out = nudo(0, 0, None, None, cm, tb.b, 0.0, q_entra=q_bomba)
            Hn[0][0], Qn[0][0] = h, q_out
        # uniones y final
        for i, tb in enumerate(tubos):
            cp = H[i][tb.n - 1] + tb.b * Q[i][tb.n - 1] - tb.r * Q[i][tb.n - 1] * abs(Q[i][tb.n - 1])
            if i + 1 < len(tubos):
                sig = tubos[i + 1]
                cm = H[i + 1][1] - sig.b * Q[i + 1][1] + sig.r * Q[i + 1][1] * abs(Q[i + 1][1])
                h, q_in, q_out = nudo(i, tb.n, cp, tb.b, cm, sig.b, nudos_k[i])
                Hn[i][tb.n], Qn[i][tb.n] = h, q_in
                Hn[i + 1][0], Qn[i + 1][0] = h, q_out
            else:
                h, q_in, _qo = nudo(i, tb.n, cp, tb.b, None, None, nudos_k[i])
                Hn[i][tb.n], Qn[i][tb.n] = h, q_in
        H, Q = Hn, Qn
        for i in range(len(tubos)):
            hmax[i] = list(map(max, H[i], hmax[i]))
            hmin[i] = list(map(min, H[i], hmin[i]))
        serie.append((t, H[0][0] - tubos[0].z[0]))

    # -- resultados ---------------------------------------------------------
    for i, tb in enumerate(tubos):
        for j in range(tb.n + 1):
            if i > 0 and j == 0:
                continue
            s = s_ini[i] + tb.largo * j / tb.n
            res.puntos.append(Envolvente(s, tb.z[j], tb.h0[j], hmax[i][j], hmin[i][j]))
    res.separacion = sorted({s_ini[i] + tubos[i].largo * j / tubos[i].n
                             for i, j in separacion})
    res.tanques = [(s_ini[i] + tubos[i].largo * j / tubos[i].n, st[3], st[0] <= st[1] + 1e-9)
                   for (i, j), st in tanque_estado.items()]
    res.serie_bomba = serie[:: max(1, len(serie) // 400)]
    if grupo is not None:
        if grupo.t_cierre is not None:
            res.tiempo_parada = grupo.t_cierre
        else:
            res.tiempo_parada = duracion
            res.mensajes.append(tr("Al acabar la simulación la bomba seguía girando y dando algo "
                                "de agua: la retención no llegó a cerrar (poca altura que "
                                "vencer o mucha inercia)."))
    res.proteccion = ("calderín" if usa_calderin else "") + (
        (" y " if usa_calderin else "") + "ventosas" if con_ventosas and len(con_aire) > 1
        else "")
    if usa_calderin:
        res.calderin_min_l = (volumen - u_max) * 1000.0
        if u_max >= volumen:
            res.mensajes.append(tr("El calderín se vació: hace falta más volumen."))
    return res


def _como_se_para(res: ResultadoTransitorio) -> str:
    if res.modelo_bomba != "inercia":
        return (tr("la bomba se para en {res_tiempo_parada:.1f} s (rampa de Mendiluce: no se conocen las rpm de la bomba para frenar el grupo con su inercia).").format(res_tiempo_parada=res.tiempo_parada))
    origen = "estimada por Thorley" if res.inercia_estimada else "la del proyecto"
    return (tr("el grupo se frena con su inercia ({res_inercia:.2f} kg·m², {origen}, a {res_rpm:.0f} rpm) y la retención cierra a los {res_tiempo_parada:.1f} s.").format(res_inercia=res.inercia, origen=origen, res_rpm=res.rpm, res_tiempo_parada=res.tiempo_parada))


def texto(res: ResultadoTransitorio, pn_min: Optional[float] = None) -> str:
    """El informe en HTML."""
    if not res.puntos:
        return tr("<h3>Golpe de ariete simulado</h3>") + "".join(
            f"<p>{m}</p>" for m in res.mensajes)
    pmin, pmax = res.p_min, res.p_max
    partes = [
        tr("<h3>Golpe de ariete simulado (parada de la bomba)</h3>"),
        tr("<p>Método de las características sobre {res_puntos_1_s:.0f} m de conducción ({len_res_tramos} tramos), Δt = {res_dt_1000:.0f} ms, {res_duracion:.0f} s simulados; ").format(res_puntos_1_s=res.puntos[-1].s, len_res_tramos=len(res.tramos), res_dt_1000=res.dt * 1000, res_duracion=res.duracion) + _como_se_para(res) + tr(" Protección: <b>{res_proteccion_or}</b>.</p>").format(res_proteccion_or=res.proteccion or 'ninguna'),
        tr("<p><b>Presión mínima {pmin_p_min:.1f} m</b> a {pmin_s:.0f} m de la bomba; <b>máxima {pmax_p_max:.1f} m</b> a {pmax_s:.0f} m").format(pmin_p_min=pmin.p_min, pmin_s=pmin.s, pmax_p_max=pmax.p_max, pmax_s=pmax.s)
        + (tr(" (la clase más débil aguanta {pn_min:.1f} m)").format(pn_min=pn_min) if pn_min else "") + ".</p>",
    ]
    if res.separacion:
        partes.append(
            tr("<p style='color:#b91c1c'>Separación de columna en {len_res_separacion} punto(s) (de {res_separacion_0:.0f} a {res_separacion_1:.0f} m): la presión llega a la de vapor y, al cerrarse la cavidad, las columnas chocan.</p>").format(len_res_separacion=len(res.separacion), res_separacion_0=res.separacion[0], res_separacion_1=res.separacion[-1]))
    else:
        partes.append(tr("<p>Sin separación de columna.</p>"))
    if pn_min and pmax.p_max > pn_min:
        partes.append(tr("<p style='color:#b91c1c'>La sobrepresión pasa la clase de la tubería ({pmax_p_max:.1f} m contra {pn_min:.1f} m).</p>").format(pmax_p_max=pmax.p_max, pn_min=pn_min))
    if res.calderin_min_l is not None:
        partes.append(tr("<p>Al calderín le quedan al menos {res_calderin_min_l:.0f} L de agua en lo peor.</p>").format(res_calderin_min_l=res.calderin_min_l))
    partes += [f"<p>{m}</p>" for m in res.mensajes]
    paso = max(1, len(res.puntos) // 25)
    filas = "".join(
        f"<tr><td align='right'>{e.s:.0f}</td><td align='right'>{e.z:.1f}</td>"
        f"<td align='right'>{e.h0 - e.z:.1f}</td><td align='right'>{e.p_max:.1f}</td>"
        f"<td align='right'>{e.p_min:.1f}</td></tr>" for e in res.puntos[::paso])
    partes.append(tr("<table border='1' cellspacing='0' cellpadding='3'><tr><th>s (m)</th>"
                  "<th>Cota</th><th>P en marcha</th><th>P máx</th><th>P mín</th></tr>")
                  + filas + "</table>")
    partes.append(tr("<p><small>La bomba se para con un corte de luz: su caudal cae a "
                  "cero al frenarse el grupo (o, sin sus rpm, en el tiempo de Mendiluce) y la "
                  "retención no deja volver el agua. "
                  "Las derivaciones entregan como un orificio. Sin protección, a la presión de vapor "
                  "se abre una cavidad de vapor (DVCM); con ventosa anti-golpe entra aire "
                  "por su orificio al bajar de la atmosférica y luego se comprime. No se simulan los ramales."
                  "</small></p>"))
    return "".join(partes)


def calderin_necesario(red, escenario, calderin, ventosas=(), con_ventosas=False,
                       iteraciones: int = 6):
    """(volumen en L, resultado) del calderín más chico, en la escala del dado,
    con el que la simulación no lo vacía. None si con cuatro veces no basta.

    El de `ariete.dimensionar_calderin` sale de la columna rígida: frena la
    columna, pero no cuenta que las derivaciones siguen sacando agua mientras
    la bomba se para, y en la simulación se puede vaciar.
    """
    import dataclasses

    def con(f):
        c = dataclasses.replace(calderin, aire_inicial_m3=calderin.aire_inicial_m3 * f,
                                aire_max_m3=calderin.aire_max_m3 * f,
                                volumen_total_m3=calderin.volumen_total_m3 * f)
        return c, simular(red, escenario, c, ventosas, con_ventosas=con_ventosas,
                          con_calderin=True)

    def basta(r):
        return r.calderin_min_l is not None and r.calderin_min_l >= 0

    hi = 1.0
    c, r = con(hi)
    if basta(r):
        return c.litros, r
    while not basta(r):
        hi *= 2.0
        if hi > 4.0:
            return None
        c, r = con(hi)
    lo = hi / 2.0
    mejor = (c, r)
    for _ in range(iteraciones):
        mid = 0.5 * (lo + hi)
        c, r = con(mid)
        if basta(r):
            hi, mejor = mid, (c, r)
        else:
            lo = mid
    return mejor[0].litros, mejor[1]


def _escalado(calderin, f):
    import dataclasses

    return dataclasses.replace(calderin, aire_inicial_m3=calderin.aire_inicial_m3 * f,
                               aire_max_m3=calderin.aire_max_m3 * f,
                               volumen_total_m3=calderin.volumen_total_m3 * f)


def calderin_para_todos(casos, calderin, p_min_adm: float = 2.0, ventosas=(),
                        con_ventosas: bool = False, iteraciones: int = 6):
    """El calderín más chico (en la escala del dado) que sirve en todos los casos.

    `casos`: [(red, escenario)], uno por turno. Sirve si en la simulación de
    cada uno no se vacía y la presión no baja de `p_min_adm`. Devuelve
    (calderín, [resultados]) o None si ni el dado sirve.
    """
    def probar(f):
        c = _escalado(calderin, f)
        resultados = [simular(r, e, c, ventosas, con_ventosas=con_ventosas,
                              con_calderin=True) for r, e in casos]
        ok = all(x.puntos and x.calderin_min_l is not None and x.calderin_min_l >= 0
                 and x.p_min.p_min >= p_min_adm - 0.05 for x in resultados)
        return ok, c, resultados

    ok, c, resultados = probar(1.0)
    hi = 1.0
    while not ok:
        hi *= 1.5
        if hi > 4.0:
            return None
        ok, c, resultados = probar(hi)
    mejor = (c, resultados)
    lo = 0.05
    for _ in range(iteraciones):
        mid = 0.5 * (lo + hi)
        ok, c, resultados = probar(mid)
        if ok:
            hi, mejor = mid, (c, resultados)
        else:
            lo = mid
    return mejor
