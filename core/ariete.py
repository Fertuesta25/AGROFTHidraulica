"""Golpe de ariete: una estimación de diseño, no una simulación de transitorios.

Puro Python: no importa nada de QGIS.

Cuando el agua de una conducción se frena de golpe, su energía cinética se
convierte en presión. La sobrepresión depende de lo rápido que se frene
comparado con lo que tarda la onda en ir y volver por la tubería:

* **Cierre rápido** (T < 2L/a): la onda vuelve cuando la maniobra ya terminó y
  la sobrepresión es la máxima posible, la de Joukowsky/Allievi:
  ΔH = a·v/g.
* **Cierre lento** (T ≥ 2L/a): la onda reflejada alivia a tiempo, y vale la de
  Michaud: ΔH = 2·L·v/(g·T).

Dos maniobras se estiman:

* **Parada de la bomba** (un corte de luz). El tiempo de parada no lo decide
  nadie: sale de la inercia del agua frente a la altura de la bomba, por la
  fórmula de Mendiluce, T = C + K·L·v/(g·Hm), que es la de uso corriente en
  proyectos de riego en el Perú y en España.
* **Cierre de una válvula** al final de la conducción, con el tiempo de cierre
  que se indique.

La celeridad `a` sale de Korteweg: a = √(K/ρ) / √(1 + (K/E)·(D/e)). Con el
PVC ronda los 350-450 m/s y con el polietileno, 200-300: por eso las tuberías
plásticas amortiguan tanto el golpe frente al acero (más de 1000 m/s).

Es una estimación del lado seguro para decidir la clase de la tubería y si
hacen falta válvulas de alivio o de aire. Una conducción larga, con perfil
accidentado o con bombas de mucha potencia merece un análisis de transitorios
de verdad.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Tuple

from . import cabezal as cabezal_mod
from .npsh import atmosfera_de
from .presiones import pn_mca
from .red import Red, TipoTramo

# una sola gravedad para todo el plugin (0.115.0)
from .hidraulica import G   # noqa: E402
from .i18n import tr
from .i18n import tr
#: Presión atmosférica, m de columna de agua.
P_ATM = 10.33
#: Lo más bajo que queda donde hay una ventosa que deja entrar aire, m. El aire
#: entra al bajar de la atmosférica y la presión queda algo por debajo, lo que
#: pide el orificio: −1 m, el mismo tope con que se juzga la simulación (0.121.0;
#: antes −0.5 fijo, que la simulación ya no usa).
P_VENTOSA = -1.0
#: Presión de vapor del agua, manométrica, a nivel del mar y 20 °C, m: por
#: debajo no baja ninguna presión, el agua se vaporiza y la columna se separa.
P_VAPOR = -10.09
#: Exponente politrópico del aire del calderín: entre el isotérmico (1.0) y el
#: adiabático (1.4); 1.2 es el de uso corriente y queda del lado seguro.
N_POLITROPICO = 1.2
#: Parte del calderín que tiene que quedar con agua en la peor depresión.
RESERVA_CALDERIN = 0.2

PROTECCIONES = {
    "ninguna": "Ninguna",
    "ventosas": "Ventosas trifuncionales anti-golpe",
    "calderin": "Calderín antiariete",
    "calderin_ventosas": "Calderín antiariete y ventosas anti-golpe",
}
#: Módulo de compresibilidad del agua, Pa (20 °C).
K_AGUA = 2.19e9
#: Densidad del agua, kg/m³ (20 °C).
RHO_AGUA = 998.2

#: Módulo de elasticidad del material de la pared, Pa. Valores de corta
#: duración, que son los que cuentan en un transitorio.
MODULO_ELASTICIDAD: Dict[str, float] = {
    "PVC": 3.0e9,
    "PE 100": 1.1e9,
    "PE 80": 0.8e9,
    "HDPE": 1.0e9,
    "PE RIEGO": 0.3e9,     # polietileno de baja densidad de las mangueras
    "PE": 0.9e9,
    "HG": 2.07e11,         # acero galvanizado
    "ACERO": 2.07e11,
    "FIERRO": 1.0e11,
    "FIBROCEMENTO": 2.4e10,
}

#: Tipos de tramo que forman la conducción principal que se analiza.
TIPOS_CONDUCCION = (TipoTramo.IMPULSION, TipoTramo.MATRIZ)


def modulo_material(material: str) -> Optional[float]:
    """E del material, buscando primero el nombre exacto y luego el prefijo."""
    m = (material or "").strip().upper()
    if m in MODULO_ELASTICIDAD:
        return MODULO_ELASTICIDAD[m]
    for clave in sorted(MODULO_ELASTICIDAD, key=len, reverse=True):
        if m.startswith(clave):
            return MODULO_ELASTICIDAD[clave]
    return None


def relacion_d_e(tub) -> Optional[float]:
    """D/e con el diámetro interior: de la pared, del SDR o de los diámetros."""
    if tub is None or tub.di_mm <= 0:
        return None
    if getattr(tub, "espesor_mm", 0) > 0:
        return tub.di_mm / tub.espesor_mm
    if getattr(tub, "sdr", 0) > 2:
        return tub.sdr - 2.0        # di = de − 2e  →  di/e = SDR − 2
    if tub.de_mm > tub.di_mm:
        return tub.di_mm / ((tub.de_mm - tub.di_mm) / 2.0)
    return None


def celeridad(tub) -> Optional[float]:
    """Celeridad de la onda en la tubería, m/s (Korteweg, pared delgada).

    Con pared gruesa (D/e < 25, el PE SDR 11) y juntas que dejan dilatar, la
    fórmula de pared gruesa de Wylie y Streeter da una celeridad hasta un 9 %
    menor. Se deja la de pared delgada a propósito: es la de los manuales de
    riego y queda del lado seguro (más celeridad, más sobrepresión).
    """
    if tub is None:
        return None
    e_mod = modulo_material(tub.material)
    d_e = relacion_d_e(tub)
    if e_mod is None or d_e is None:
        return None
    return math.sqrt(K_AGUA / RHO_AGUA) / math.sqrt(1.0 + (K_AGUA / e_mod) * d_e)


def joukowsky(a: float, dv: float) -> float:
    """Sobrepresión de un cierre rápido, m."""
    return a * abs(dv) / G


def michaud(largo: float, v: float, t: float) -> float:
    """Sobrepresión de un cierre lento, m."""
    if t <= 0:
        return float("inf")
    return 2.0 * largo * abs(v) / (G * t)


def _k_mendiluce(largo: float) -> float:
    if largo < 500.0:
        return 2.0
    if largo < 1500.0:
        return 1.5
    return 1.0


def _c_mendiluce(pendiente: float) -> float:
    """C en función de Hm/L: 1 hasta 0.20, 0.6 en 0.30, 0 desde 0.40."""
    if pendiente <= 0.20:
        return 1.0
    if pendiente <= 0.30:
        return 1.0 - 4.0 * (pendiente - 0.20)
    if pendiente < 0.40:
        return 0.6 - 6.0 * (pendiente - 0.30)
    return 0.0


def tiempo_parada_mendiluce(largo: float, v: float, hm: float) -> float:
    """Tiempo de parada de una bomba, s: T = C + K·L·v/(g·Hm)."""
    if hm <= 0 or largo <= 0:
        return 0.0
    return _c_mendiluce(hm / largo) + _k_mendiluce(largo) * largo * abs(v) / (G * hm)


# ---------------------------------------------------------------------------
# La conducción
# ---------------------------------------------------------------------------


def _hijos(red: Red) -> Dict[str, List[Tuple[str, str]]]:
    """nodo → [(tramo, hijo)] en el sentido del agua."""
    hijos: Dict[str, List[Tuple[str, str]]] = {}
    for nid, enlace in red.arbol().items():
        if enlace is None:
            continue
        padre, tid = enlace
        hijos.setdefault(padre, []).append((tid, nid))
    return hijos


def conduccion(red: Red, desde: str, hijos=None) -> List[str]:
    """Tramos de la conducción principal que sale de `desde`.

    Se sigue, en cada nudo, el tramo de impulsión o de matriz que lleva más
    caudal, hasta que ya no queda ninguno. Es la línea donde un golpe hace
    daño: la que lleva el agua de todo el sistema.

    El cabezal de riego que el plugin pone entre la bomba y la matriz (una
    GPV) se atraviesa: no es tubería, pero el agua y la onda pasan por él.
    Antes la conducción se cortaba ahí y no quedaba nada que analizar.
    """
    hijos = hijos if hijos is not None else _hijos(red)
    camino: List[str] = []
    actual = desde
    visitados = {desde}
    while True:
        candidatos = [
            (tid, nid)
            for tid, nid in hijos.get(actual, [])
            if red.tramos[tid].tipo in TIPOS_CONDUCCION
            and red.tramos[tid].tuberia is not None
            and nid not in visitados
        ]
        if not candidatos:
            cabezal = [(tid, nid) for tid, nid in hijos.get(actual, [])
                       if cabezal_mod.es_tramo_cabezal(red.tramos[tid])
                       and nid not in visitados]
            if len(cabezal) == 1:
                actual = cabezal[0][1]
                visitados.add(actual)
                continue
            return camino
        tid, nid = max(candidatos, key=lambda c: abs(red.tramos[c[0]].caudal_m3s or 0.0))
        camino.append(tid)
        visitados.add(nid)
        actual = nid


@dataclass
class EscenarioAriete:
    """Una maniobra sobre una conducción, con su resultado."""

    maniobra: str                  # «parada de bomba P1», «cierre de válvula»
    tramos: List[str]
    largo: float                   # m
    celeridad: float               # m/s, equivalente de la serie
    velocidad: float               # m/s, media ponderada por longitud
    tiempo: float                  # s, de parada o de cierre
    tiempo_critico: float          # s, 2L/a
    sobrepresion: float            # m
    rapido: bool                   # True si T < 2L/a (Joukowsky)
    p_trabajo_max: float           # m, la mayor presión de la conducción en marcha
    p_trabajo_min: float           # m, la menor
    pn_min: Optional[float]        # m, la clase más débil de la conducción
    tramo_debil: str = ""
    altura_bomba: Optional[float] = None
    avisos: List[str] = field(default_factory=list)
    #: Σ L·A·v²/(2g) de la conducción, m⁴: la energía de la columna de agua
    #: que el calderín tiene que frenar
    inercia: float = 0.0
    #: presión en marcha donde arranca la conducción (donde iría el calderín), m
    p_inicio: Optional[float] = None
    #: la protección que se le supone (solo en la parada de bomba)
    proteccion: str = "ninguna"
    #: el calderín que haría falta (se calcula siempre en la parada de bomba)
    calderin: Optional["Calderin"] = None
    #: el tramo de la bomba que se para (0.116.0)
    bomba_id: str = ""
    #: presión de vapor del sitio, manométrica, m (0.121.0)
    p_vapor: float = P_VAPOR
    #: el tramo con menos holgura entre su presión de marcha y su clase, que no
    #: tiene por qué ser el de clase más baja: la conducción suele llevar la
    #: clase alta donde hay más presión (0.125.0)
    tramo_ajustado: str = ""
    pn_ajustado: Optional[float] = None
    p_trabajo_ajustado: Optional[float] = None

    @property
    def es_parada(self) -> bool:
        return self.maniobra.startswith("parada")

    def ver_maniobra(self) -> str:
        """La maniobra como se enseña. El dato queda en español: es por lo que
        se reconoce una parada y lo que se guarda con los resultados."""
        for clave, plantilla in (("parada de la bomba ", "parada de la bomba {b_id}"),):
            if self.maniobra.startswith(clave):
                return tr(plantilla).format(b_id=self.maniobra[len(clave):])
        clave = "cierre de válvula al final"
        if self.maniobra.startswith(clave):
            return tr(clave) + self.maniobra[len(clave):]
        return self.maniobra

    @property
    def con_calderin(self) -> bool:
        return self.es_parada and self.calderin is not None \
            and self.proteccion in ("calderin", "calderin_ventosas")

    @property
    def con_ventosas(self) -> bool:
        return self.es_parada and self.proteccion in ("ventosas", "calderin_ventosas")

    @property
    def p_max_sin_proteccion(self) -> float:
        return self.p_trabajo_max + self.sobrepresion

    @property
    def p_min_teorica(self) -> float:
        """Lo que da la fórmula, aunque no pueda existir: presión de marcha menos
        la depresión de la onda."""
        return self.p_trabajo_min - self.sobrepresion

    @property
    def separa_columna(self) -> bool:
        """La onda pide menos presión de la que el agua aguanta líquida: se
        vaporiza y la columna se separa (sin protección)."""
        return self.p_min_teorica < self.p_vapor

    @property
    def p_min_sin_proteccion(self) -> float:
        """Presión mínima sin protección. Nunca por debajo de la de vapor: hasta
        la 0.120 salían −27 o −34 m, que no existen (0.121.0)."""
        return max(self.p_min_teorica, self.p_vapor)

    def texto_p_min(self) -> str:
        """«−9.6 m (presión de vapor: separación de columna)» o «−3.2 m»."""
        if self.separa_columna:
            return (tr("{p_min_sin_protecci:.1f} m (presión de vapor: separación de columna)").format(p_min_sin_protecci=self.p_min_sin_proteccion))
        return f"{self.p_min_sin_proteccion:.1f} m"

    @property
    def p_max(self) -> float:
        if self.con_calderin:
            return self.calderin.p_max_linea
        return self.p_max_sin_proteccion

    @property
    def p_min(self) -> float:
        bruta = self.p_min_sin_proteccion
        if self.con_calderin:
            bruta = self.calderin.p_min_linea
        if self.con_ventosas:
            return max(bruta, P_VENTOSA)
        return bruta

    @property
    def subida(self) -> float:
        """Lo que sube la presión sobre la de marcha, con la protección puesta."""
        return self.p_max - self.p_trabajo_max

    @property
    def holgura(self) -> Optional[float]:
        """m que le quedan al tramo más ajustado entre su marcha y su clase."""
        if self.pn_ajustado is None or self.p_trabajo_ajustado is None:
            return None
        return self.pn_ajustado - self.p_trabajo_ajustado

    @property
    def p_max_ajustado(self) -> Optional[float]:
        """Presión máxima en el tramo más ajustado."""
        if self.p_trabajo_ajustado is None:
            return None
        return self.p_trabajo_ajustado + self.subida

    @property
    def excede_pn(self) -> bool:
        """Algún tramo pasa su clase. Cada tramo se compara con la suya: hasta
        la 0.124 se comparaba la mayor presión de la conducción con la clase
        más baja, que casi nunca están en el mismo tramo."""
        if self.holgura is not None:
            return self.subida > self.holgura + 1e-6
        return self.pn_min is not None and self.p_max > self.pn_min + 1e-6

    @property
    def tiempo_para_cumplir(self) -> Optional[float]:
        """Segundos de maniobra con los que la sobrepresión (Michaud) cabe en
        la holgura. None si no hace falta, o si ni la marcha cabe."""
        if not self.excede_pn or self.holgura is None or self.holgura <= 0.05:
            return None
        return max(2.0 * self.largo * abs(self.velocidad) / (G * self.holgura),
                   self.tiempo_critico)

    @property
    def depresion_peligrosa(self) -> bool:
        """Por debajo de −8 m el agua se acerca a la tensión de vapor."""
        return self.p_min < -8.0

    @property
    def largo_critico(self) -> float:
        """Hasta dónde llega el golpe completo: Lc = a·T/2."""
        return self.celeridad * self.tiempo / 2.0


@dataclass
class Calderin:
    """Calderín antiariete (depósito hidroneumático) a la salida de la bomba."""

    volumen_total_m3: float        # del depósito, con la reserva de agua
    aire_inicial_m3: float         # el aire en marcha normal
    aire_max_m3: float             # el aire en la peor depresión
    p_vaso: float                  # m, presión en marcha donde va
    p_vaso_min: float              # m, la más baja que llega a tener
    p_vaso_max: float              # m, la más alta, al volver la columna
    p_min_linea: float             # m, la más baja en la conducción
    p_max_linea: float             # m, la más alta en la conducción
    con_rozamiento: bool = False   # True: oscilación integrada con la pérdida de la conducción
    #: si al volver la columna se pasa la clase: lo que tiene que perder la tobera
    #: diferencial (antirretorno con by-pass) a la entrada del calderín, en m al
    #: caudal de marcha, para quedarse en la clase; 0 si no hace falta
    tobera_m: float = 0.0
    p_max_sin_tobera: Optional[float] = None

    @property
    def litros(self) -> float:
        return self.volumen_total_m3 * 1000.0


def _f_expansion(r: float, n: float) -> float:
    """Trabajo neto del aire al expandirse de Z0 a Z0/r, por Z0·U0 (politrópico)."""
    return (r ** (1.0 / n) - 1.0) - (1.0 - r ** (-(n - 1.0) / n)) / (n - 1.0)


def _f_compresion(s: float, n: float) -> float:
    """Trabajo neto para comprimir el aire de Z0 a s·Z0, por Z0·U0."""
    return (s ** ((n - 1.0) / n) - 1.0) / (n - 1.0) - (1.0 - s ** (-1.0 / n))


def _oscilar(inertancia: float, q0: float, hf0: float, z0: float, u0: float, n: float,
             k_entrada: float = 0.0) -> Tuple[float, float]:
    """(Z mínima, Z máxima) absolutas del calderín: columna rígida con rozamiento.

    I·dQ/dt = Z − Z_final − R·Q·|Q| (− k·Q·|Q| si el agua vuelve al calderín),
    dU/dt = Q, Z·Uⁿ = Z0·U0ⁿ. El final de la conducción se mantiene en la carga
    que tenía en marcha, Z0 − hf0, y R = hf0/Q0². Se integra con Runge-Kutta
    hasta que la columna se frena (la mínima) y vuelve (la máxima).
    """
    r = hf0 / (q0 * q0) if q0 > 0 else 0.0
    z_final = z0 - hf0
    c = z0 * u0 ** n
    periodo = 2.0 * math.pi * math.sqrt(max(inertancia * u0 / (n * z0), 1e-9))
    dt = periodo / 2000.0

    piso = u0 * 1e-6
    q_quieto = abs(q0) * 1e-7

    def deriv(q, u):
        # un paso intermedio de Runge-Kutta puede dejar el aire en negativo
        # cuando el calderín es muy chico: se le pone un piso (antes daba un
        # número complejo y el cálculo se caía)
        z = c / max(u, piso) ** n
        perdida = r * q * abs(q) + (k_entrada * q * abs(q) if q < 0 else 0.0)
        return (z - z_final - perdida) / inertancia, q

    q, u = q0, u0
    zmin = zmax = z0
    fase = 0                       # 0: la columna sale; 1: vuelve
    for _ in range(400000):
        a1, b1 = deriv(q, u)
        a2, b2 = deriv(q + dt / 2 * a1, u + dt / 2 * b1)
        a3, b3 = deriv(q + dt / 2 * a2, u + dt / 2 * b2)
        a4, b4 = deriv(q + dt * a3, u + dt * b3)
        q_nuevo = q + dt / 6 * (a1 + 2 * a2 + 2 * a3 + a4)
        u = max(u + dt / 6 * (b1 + 2 * b2 + 2 * b3 + b4), 1e-9)
        z = c / u ** n
        zmin, zmax = min(zmin, z), max(zmax, z)
        if fase == 0 and q_nuevo < 0 <= q:
            fase = 1
        elif fase == 1 and q_nuevo >= 0 > q:
            break
        elif abs(q_nuevo) < q_quieto and abs(q_nuevo) <= abs(q):
            # la columna se queda quieta sin volver a cruzar el cero (vuelta
            # sobreamortiguada, p. ej. con mucha tobera): la presión ya solo se
            # acerca a la de reposo y no hay más mínimo ni máximo que buscar
            break
        q = q_nuevo
    return zmin, zmax


def dimensionar_calderin(inercia: float, p_vaso: float, p_trabajo_min: float,
                         p_trabajo_max: float, p_min_adm: float = 2.0,
                         n: float = N_POLITROPICO,
                         reserva: float = RESERVA_CALDERIN,
                         inertancia: float = 0.0, caudal: float = 0.0, hf: float = 0.0,
                         pn: Optional[float] = None,
                         p_atm: Optional[float] = None) -> Optional[Calderin]:
    """Volumen del calderín por columna rígida (método de Vibert, politrópico).

    Al pararse la bomba, el aire del calderín empuja el agua hacia la
    conducción y la va frenando: su expansión tiene que absorber la energía
    cinética de la columna, `inercia` = Σ L·A·v²/(2g). La presión del calderín
    baja de Z0 a Zmin (absolutas) y, como columna rígida, toda la conducción baja
    lo mismo; Zmin se elige para que el punto más bajo de la conducción no pase
    de `p_min_adm`. Al volver, la columna comprime el aire por encima de Z0: sin
    rozamiento, con la misma energía, lo que da la sobrepresión del lado seguro.

    U0 = inercia / (Z0·F(Z0/Zmin)); el depósito, el aire máximo más la
    `reserva` de agua. None si la conducción ya trabaja por debajo de
    `p_min_adm` o no hay datos.
    """
    if inercia <= 0 or p_vaso is None:
        return None
    if p_atm is None:
        p_atm = P_ATM
    caida = p_trabajo_min - p_min_adm
    z0 = p_vaso + p_atm
    if caida <= 0.1 or z0 - caida <= 0.5:
        return None
    zmin = z0 - caida
    if inertancia > 0 and caudal > 0:
        return _calderin_integrado(inertancia, caudal, max(hf, 0.0), p_vaso, z0, zmin,
                                   p_trabajo_min, p_trabajo_max, n, reserva, pn, p_atm)
    r = z0 / zmin
    f = _f_expansion(r, n)
    if f <= 0:
        return None
    u0 = inercia / (z0 * f)
    umax = u0 * r ** (1.0 / n)
    objetivo = inercia / (z0 * u0)
    lo, hi = 1.0, 2.0
    while _f_compresion(hi, n) < objetivo and hi < 1e6:
        hi *= 2.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _f_compresion(mid, n) < objetivo:
            lo = mid
        else:
            hi = mid
    zmax = z0 * hi
    return Calderin(
        volumen_total_m3=umax / (1.0 - reserva),
        aire_inicial_m3=u0,
        aire_max_m3=umax,
        p_vaso=p_vaso,
        p_vaso_min=zmin - p_atm,
        p_vaso_max=zmax - p_atm,
        p_min_linea=p_trabajo_min - caida,
        p_max_linea=p_trabajo_max + (zmax - z0),
    )


def _calderin_integrado(inertancia, q0, hf0, p_vaso, z0, zmin_obj, p_trabajo_min,
                        p_trabajo_max, n, reserva, pn, p_atm=None) -> Optional[Calderin]:
    if p_atm is None:
        p_atm = P_ATM
    """El menor aire inicial con el que la oscilación no baja de `zmin_obj`."""
    def zmin_de(u0):
        return _oscilar(inertancia, q0, hf0, z0, u0, n)[0]

    hi = 0.01
    while zmin_de(hi) < zmin_obj:
        hi *= 2.0
        if hi > 1000.0:
            return None
    lo = hi / 2.0 if hi > 0.01 else 1e-5
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if zmin_de(mid) < zmin_obj:
            lo = mid
        else:
            hi = mid
    u0 = hi
    zmin, zmax = _oscilar(inertancia, q0, hf0, z0, u0, n)
    umax = u0 * (z0 / zmin) ** (1.0 / n)
    p_max = p_trabajo_max + (zmax - z0)
    tobera, p_sin = 0.0, None
    # la tobera solo frena lo que la vuelta sube por encima de la marcha: si la
    # conducción ya trabaja por encima de la clase, no hay tobera que la arregle
    # (antes se buscaba igual, hasta k = 1e9, y tardaba minutos)
    if pn is not None and p_max > pn and p_trabajo_max < pn:
        # la tobera diferencial: frena la vuelta del agua al calderín
        p_sin = p_max
        r = hf0 / (q0 * q0) if q0 > 0 else 0.0
        k_lo, k_hi = 0.0, max(r, 1.0)
        while p_trabajo_max + (_oscilar(inertancia, q0, hf0, z0, u0, n, k_hi)[1] - z0) > pn \
                and k_hi < 1e9:
            k_hi *= 2.0
        for _ in range(30):
            k = 0.5 * (k_lo + k_hi)
            if p_trabajo_max + (_oscilar(inertancia, q0, hf0, z0, u0, n, k)[1] - z0) > pn:
                k_lo = k
            else:
                k_hi = k
        zmax = _oscilar(inertancia, q0, hf0, z0, u0, n, k_hi)[1]
        p_max = p_trabajo_max + (zmax - z0)
        tobera = k_hi * q0 * q0
    return Calderin(
        volumen_total_m3=umax / (1.0 - reserva),
        aire_inicial_m3=u0,
        aire_max_m3=umax,
        p_vaso=p_vaso,
        p_vaso_min=zmin - p_atm,
        p_vaso_max=zmax - p_atm,
        p_min_linea=p_trabajo_min - (z0 - zmin),
        p_max_linea=p_max,
        con_rozamiento=True,
        tobera_m=tobera,
        p_max_sin_tobera=p_sin,
    )


def _inertancia(red: Red, ids: List[str]) -> Tuple[float, float, float]:
    """(Σ L/(g·A), caudal de marcha, pérdida en marcha) de la conducción."""
    inert, hf = 0.0, 0.0
    for tid in ids:
        t = red.tramos[tid]
        if t.tuberia is None or not t.tuberia.di_mm:
            continue
        area = math.pi * (t.tuberia.di_mm / 1000.0) ** 2 / 4.0
        inert += t.longitud / (G * area)
        hf += max(0.0, t.hf or 0.0)
    q0 = abs(red.tramos[ids[0]].caudal_m3s or 0.0) if ids else 0.0
    return inert, q0, hf


def _inercia(red: Red, ids: List[str]) -> float:
    """Σ L·A·v²/(2g) de la serie, m⁴."""
    total = 0.0
    for tid in ids:
        t = red.tramos[tid]
        if t.tuberia is None or not t.tuberia.di_mm or not t.velocidad:
            continue
        area = math.pi * (t.tuberia.di_mm / 1000.0) ** 2 / 4.0
        total += t.longitud * area * t.velocidad ** 2 / (2.0 * G)
    return total


def _serie(red: Red, ids: List[str]) -> Optional[Tuple[float, float, float]]:
    """(largo, celeridad equivalente, velocidad media) de una serie de tramos."""
    largo = 0.0
    tiempo_onda = 0.0
    lv = 0.0
    for tid in ids:
        t = red.tramos[tid]
        a = celeridad(t.tuberia)
        if a is None or t.longitud <= 0:
            return None
        largo += t.longitud
        tiempo_onda += t.longitud / a
        lv += t.longitud * abs(t.velocidad or 0.0)
    if largo <= 0 or tiempo_onda <= 0:
        return None
    return largo, largo / tiempo_onda, lv / largo


def _presiones_de(red: Red, ids: List[str]) -> List[float]:
    salida = []
    for tid in ids:
        t = red.tramos[tid]
        for nid in (t.nodo_ini, t.nodo_fin):
            n = red.nodos.get(nid)
            if n is not None and n.presion is not None:
                salida.append(n.presion)
    return salida


def _escenario(red, maniobra, ids, tiempo, altura=None) -> Optional[EscenarioAriete]:
    serie = _serie(red, ids)
    if serie is None:
        return None
    largo, a, v = serie
    t_crit = 2.0 * largo / a
    rapido = tiempo < t_crit
    dh = joukowsky(a, v) if rapido else michaud(largo, v, tiempo)
    presiones = _presiones_de(red, ids) or [0.0]
    debiles = [(pn_mca(red.tramos[tid]), tid) for tid in ids]
    debiles = [(p, tid) for p, tid in debiles if p is not None]
    pn_min, tramo_debil = min(debiles) if debiles else (None, "")
    ajustado = None                       # (holgura, tramo, pn, presión de marcha)
    for pn, tid in debiles:
        ps = _presiones_de(red, [tid])
        if ps and (ajustado is None or pn - max(ps) < ajustado[0]):
            ajustado = (pn - max(ps), tid, pn, max(ps))
    try:
        p_vapor = atmosfera_de(red)[1]
    except Exception:  # noqa: BLE001  sin fuente, la del nivel del mar
        p_vapor = P_VAPOR
    return EscenarioAriete(
        p_vapor=p_vapor,
        maniobra=maniobra,
        tramos=list(ids),
        largo=largo,
        celeridad=a,
        velocidad=v,
        tiempo=tiempo,
        tiempo_critico=t_crit,
        sobrepresion=dh,
        rapido=rapido,
        p_trabajo_max=max(presiones),
        p_trabajo_min=min(presiones),
        pn_min=pn_min,
        tramo_debil=tramo_debil,
        altura_bomba=altura,
        inercia=_inercia(red, ids),
        p_inicio=getattr(red.nodos.get(red.tramos[ids[0]].nodo_ini), "presion", None),
        tramo_ajustado=ajustado[1] if ajustado else "",
        pn_ajustado=ajustado[2] if ajustado else None,
        p_trabajo_ajustado=ajustado[3] if ajustado else None,
    )


def analizar(red: Red, tiempo_cierre_valvula: float = 10.0,
             proteccion: Optional[str] = None,
             p_min_adm: Optional[float] = None) -> List[EscenarioAriete]:
    """Los escenarios de la red ya calculada.

    Por cada bomba, su parada sobre la conducción que alimenta; por cada
    conducción (salga de una bomba o de un depósito), el cierre de la válvula
    del extremo en `tiempo_cierre_valvula` segundos.

    En la parada de bomba se dimensiona siempre el calderín que haría falta
    para no bajar de `p_min_adm`; si `proteccion` lo incluye (o las ventosas
    anti-golpe), las presiones del escenario son ya las protegidas. Por omisión,
    los de `red.parametros`.
    """
    prm = red.parametros
    if proteccion is None:
        proteccion = getattr(prm, "proteccion_ariete", "ninguna") or "ninguna"
    if p_min_adm is None:
        p_min_adm = getattr(prm, "presion_min_transitorio", 2.0)
    if not any(t.velocidad for t in red.tramos.values()):
        return []
    hijos = _hijos(red)
    salida: List[EscenarioAriete] = []
    vistas = set()

    for b in red.bombas():
        ids = conduccion(red, b.nodo_fin, hijos)
        if not ids:
            continue
        altura = -(b.hf or 0.0) if b.hf is not None else 0.0
        serie = _serie(red, ids)
        if serie is None:
            continue
        largo, _a, v = serie
        t_parada = tiempo_parada_mendiluce(largo, v, altura)
        if altura > 0:
            esc = _escenario(red, f"parada de la bomba {b.id}", ids, t_parada, altura)
            if esc is not None:
                esc.proteccion = proteccion
                esc.bomba_id = b.id
                inert, q0, hf0 = _inertancia(red, ids)
                esc.calderin = dimensionar_calderin(
                    esc.inercia, esc.p_inicio, esc.p_trabajo_min, esc.p_trabajo_max,
                    p_min_adm, inertancia=inert, caudal=q0, hf=hf0, pn=esc.pn_min,
                    p_atm=atmosfera_de(red)[0])
                salida.append(esc)
        vistas.add(tuple(ids))

    for f in red.fuentes():
        ids = conduccion(red, f.id, hijos)
        if ids:
            vistas.add(tuple(ids))

    for ids in sorted(vistas):
        esc = _escenario(red, "cierre de válvula al final", list(ids), tiempo_cierre_valvula)
        if esc is not None:
            salida.append(esc)
    return salida


def peor_de_los_turnos(por_turno) -> List[EscenarioAriete]:
    """De [(«T1», escenarios del turno)], el peor de cada maniobra.

    Con riego por turnos la red entera no es un estado que exista: guarda las
    presiones del último turno calculado y mezcla conducciones, y sobre ella el
    calderín no se podía dimensionar o salía de otro turno. La parada de cada
    bomba es la del turno que pide el calderín más grande (o, sin calderín, la
    que más baja); el cierre de válvula, el del turno que menos holgura deja
    entre la presión que alcanza y la clase de su tramo más ajustado. La maniobra
    dice de qué turno es (0.124.0).
    """
    grupos: Dict[tuple, list] = {}
    for etiqueta, escenarios in por_turno or ():
        for e in escenarios or ():
            clave = ("parada", e.bomba_id or e.maniobra) if e.es_parada else \
                ("cierre", e.maniobra, e.tramos[0] if e.tramos else "")
            grupos.setdefault(clave, []).append((etiqueta, e))

    def gravedad(par):
        e = par[1]
        if e.es_parada:
            litros = e.calderin.litros if e.calderin is not None else -1.0
            return (litros, -e.p_min, e.p_max)
        # el que más se pasa de su clase (o menos margen le deja), no el de
        # mayor presión: la clase alta suele estar donde hay más presión (0.128.0)
        exceso = e.subida - e.holgura if e.holgura is not None else float("-inf")
        return (exceso, e.p_max, -e.p_min)

    salida = []
    for clave in sorted(grupos, key=lambda c: (c[0] != "parada", c)):
        etiqueta, e = max(grupos[clave], key=gravedad)
        if etiqueta and len(grupos[clave]) > 1:
            e = replace(e, maniobra=f"{e.maniobra} ({etiqueta})")
        salida.append(e)
    return salida


def mensajes(escenarios: List[EscenarioAriete]) -> List[str]:
    """Avisos para el panel: solo lo que hay que mirar."""
    salida: List[str] = []
    for e in escenarios:
        if e.excede_pn and e.holgura is not None:
            texto = (
                tr("Golpe de ariete por {e_maniobra}: {e_p_max_ajustado:.1f} m en {e_tramo_ajustado} ({e_p_trabajo_ajusta:.1f} en marcha + {e_subida:.1f} de sobrepresión) frente a {e_pn_ajustado:.1f} m de su clase; es el tramo con menos holgura.").format(e_maniobra=e.ver_maniobra(), e_p_max_ajustado=e.p_max_ajustado, e_tramo_ajustado=e.tramo_ajustado, e_p_trabajo_ajusta=e.p_trabajo_ajustado, e_subida=e.subida, e_pn_ajustado=e.pn_ajustado))
            if e.holgura <= 0.05:
                texto += tr(" Ya en marcha está en el límite de su clase: súbalo de clase.")
            elif e.es_parada:
                texto += tr(" Suba de clase o ponga una válvula de alivio.")
            else:
                t = e.tiempo_para_cumplir
                texto += (tr(" Con un cierre de {math_ceil_t:.0f} s o más cabe en la clase; si no, suba de clase o ponga una válvula de alivio.").format(math_ceil_t=math.ceil(t)))
            salida.append(texto)
        elif e.excede_pn:
            salida.append(
                tr("Golpe de ariete por {e_maniobra}: {e_p_max:.1f} m en la conducción ({e_p_trabajo_max:.1f} en marcha + {e_sobrepresion:.1f} de sobrepresión) frente a {e_pn_min:.1f} m de la clase más débil, en {e_tramo_debil}. Suba de clase, alargue la maniobra o ponga una válvula de alivio.").format(e_maniobra=e.ver_maniobra(), e_p_max=e.p_max, e_p_trabajo_max=e.p_trabajo_max, e_sobrepresion=e.sobrepresion, e_pn_min=e.pn_min, e_tramo_debil=e.tramo_debil)
            )
        if e.depresion_peligrosa:
            if e.separa_columna and e.p_min <= e.p_vapor + 1e-6:
                texto = (tr("Golpe de ariete por {e_maniobra}: la onda de depresión llega a la presión de vapor ({e_p_vapor:.1f} m): la columna se separa y, al cerrarse la cavidad, choca. Riesgo también de aplastar tubería plástica.").format(e_maniobra=e.ver_maniobra(), e_p_vapor=e.p_vapor))
            else:
                texto = (tr("Golpe de ariete por {e_maniobra}: la onda de depresión baja a {e_p_min:.1f} m. Riesgo de separación de columna y de aplastar tubería plástica.").format(e_maniobra=e.ver_maniobra(), e_p_min=e.p_min))
            if e.es_parada:
                texto += (tr(" Protéjala con ventosas trifuncionales anti-golpe en la salida "
                          "de la bomba y los puntos altos"))
                if e.calderin is not None:
                    texto += (tr(", o con un calderín antiariete de unos {litros_e_calderin}").format(litros_e_calderin=_litros(e.calderin.litros)))
                texto += tr(" (Parámetros del proyecto → Ariete y ventosas).")
            else:
                texto += tr(" Ponga ventosas en los puntos altos o alargue la maniobra.")
            salida.append(texto)
    return salida


def _litros(litros: float) -> str:
    if litros >= 1000:
        return f"{litros / 1000:.1f} m³".replace(".0 m³", " m³")
    paso = 10 if litros < 200 else 50
    return f"{max(paso, math.ceil(litros / paso) * paso):.0f} L"


def mensajes_proteccion(escenarios: List[EscenarioAriete]) -> List[str]:
    """Lo que hace la protección elegida, para el panel (información)."""
    salida: List[str] = []
    for e in escenarios:
        if not e.es_parada or e.proteccion in ("", "ninguna"):
            continue
        partes = []
        if e.proteccion in ("calderin", "calderin_ventosas"):
            c = e.calderin
            if c is None:
                partes.append(
                    tr("No se puede dimensionar el calderín de la {e_maniobra}: la conducción ya trabaja con {e_p_trabajo_min:.1f} m, por debajo de lo admitido en el transitorio, o falta la presión donde arranca.").format(e_maniobra=e.ver_maniobra(), e_p_trabajo_min=e.p_trabajo_min))
            else:
                partes.append(
                    tr("Calderín antiariete para la {e_maniobra}, predimensionado: hasta {litros_c_litros} ({c_aire_inicial_m3:.0f} L de aire a {c_p_vaso:.1f} m en marcha, que se expanden hasta {c_aire_max_m3_1000:.0f} L; {reserva_calderin_1:.0f} por ciento de reserva de agua). Con él la conducción no baja de {c_p_min_linea:.1f} m (sin él, {e_texto_p_min}) y sube como mucho a {c_p_max_linea:.1f} m").format(e_maniobra=e.ver_maniobra(), litros_c_litros=_litros(c.litros), c_aire_inicial_m3=c.aire_inicial_m3 * 1000, c_p_vaso=c.p_vaso, c_aire_max_m3_1000=c.aire_max_m3 * 1000, reserva_calderin_1=RESERVA_CALDERIN * 100, c_p_min_linea=c.p_min_linea, e_texto_p_min=e.texto_p_min(), c_p_max_linea=c.p_max_linea)
                    + (f" (PN {e.pn_min:.1f} m)" if e.pn_min is not None else "") + ".")
                if c.tobera_m > 0:
                    partes.append(
                        tr("Sin más, al volver la columna subiría a {c_p_max_sin_tobera:.1f} m: ponga una tobera diferencial (antirretorno con by-pass) a la entrada del calderín, que deje salir el agua libre y la frene al volver, con unos {c_tobera_m:.1f} m de pérdida al caudal de marcha.").format(c_p_max_sin_tobera=c.p_max_sin_tobera, c_tobera_m=c.tobera_m))
        if e.con_ventosas:
            partes.append(
                tr("Ventosas anti-golpe en la {e_maniobra}: donde hay ventosa entra aire y la presión queda cerca de la atmosférica (no baja de {p_ventosa:.1f} m)").format(e_maniobra=e.ver_maniobra(), p_ventosa=P_VENTOSA)
                + ("" if e.con_calderin else tr("; sin ellas, {e_texto_p_min}").format(e_texto_p_min=e.texto_p_min()))
                + tr(". Ubíquelas con «Ventosas» (salida de la bomba y puntos altos): entre "
                "dos ventosas la columna aún puede separarse."))
        partes.append(tr("El calderín es un predimensionado por columna rígida: supone que todo "
                      "el caudal sigue hasta el final de la conducción, así que es un tope y "
                      "suele quedar varias veces por encima del necesario. Páselo por "
                      "«Simular el ariete» para tener el volumen de compra."))
        salida.append(" ".join(partes))
    return salida


def tabla_html(escenarios: List[EscenarioAriete]) -> str:
    if not escenarios:
        return (
            tr("<p>No hay conducción que analizar: calcule la red y compruebe que "
            "de la bomba o de la fuente salga una impulsión o una matriz (sin otra "
            "válvula en medio que no sea el cabezal) y que "
            "la impulsión o la matriz tengan tubería con material conocido.</p>")
        )
    cab = (
        tr("<tr><th align='left'>Maniobra</th><th>L (m)</th><th>a (m/s)</th>"
        "<th>v (m/s)</th><th>T (s)</th><th>2L/a (s)</th><th>ΔH (m)</th>"
        "<th>P máx (m)</th><th>P mín (m)</th><th>Tramo más ajustado</th></tr>")
    )
    filas = []
    for e in escenarios:
        estilo = " style='color:#b91c1c'" if (e.excede_pn or e.depresion_peligrosa) else ""
        formula = "Joukowsky" if e.rapido else "Michaud"
        if e.es_parada and e.proteccion not in ("", "ninguna"):
            formula += " · " + PROTECCIONES.get(e.proteccion, e.proteccion).lower()
        if e.holgura is not None:
            pn = (tr("{e_tramo_ajustado}: {e_p_max_ajustado:.1f} de {e_pn_ajustado:.1f} m").format(e_tramo_ajustado=e.tramo_ajustado, e_p_max_ajustado=e.p_max_ajustado, e_pn_ajustado=e.pn_ajustado))
        else:
            pn = f"PN {e.pn_min:.1f}" if e.pn_min is not None else "·"
        filas.append(
            f"<tr{estilo}><td>{e.ver_maniobra()}<br><small>{formula}</small></td>"
            f"<td align='right'>{e.largo:.0f}</td>"
            f"<td align='right'>{e.celeridad:.0f}</td>"
            f"<td align='right'>{e.velocidad:.2f}</td>"
            f"<td align='right'>{e.tiempo:.1f}</td>"
            f"<td align='right'>{e.tiempo_critico:.1f}</td>"
            f"<td align='right'>{e.sobrepresion:.1f}</td>"
            f"<td align='right'>{e.p_max:.1f}</td>"
            f"<td align='right'>{e.p_min:.1f}"
            + (" (vapor)" if e.separa_columna and e.p_min <= e.p_vapor + 1e-6 else "") + "</td>"
            f"<td align='right'>{pn}</td></tr>"
        )
    notas = "".join(f"<p>{m}</p>" for m in mensajes_proteccion(escenarios))
    for e in escenarios:
        if e.es_parada and e.calderin is not None and not e.con_calderin \
                and e.depresion_peligrosa:
            notas += (tr("<p>Un calderín antiariete de unos {litros_e_calderin} a la salida de la bomba dejaría la conducción en {e_calderin_p_min_l:.1f} m como mínimo.</p>").format(litros_e_calderin=_litros(e.calderin.litros), e_calderin_p_min_l=e.calderin.p_min_linea))
    return ("<table cellspacing='0' cellpadding='3'>" + cab + "".join(filas) + "</table>"
            + notas)
