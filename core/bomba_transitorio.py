# -*- coding: utf-8 -*-
"""La bomba que se para, con la inercia del grupo (0.116.0).

Hasta la 0.115 la parada era una rampa: el caudal de la bomba caía en línea
recta a cero en el tiempo de Mendiluce. Aquí el grupo se frena de verdad. Al
cortarse la luz el motor deja de empujar y lo único que mantiene el giro es la
inercia del rodete, el eje y el rotor; el agua que la bomba sigue impulsando le
quita esa energía:

    I · dω/dt = −T,      T = P / ω,      P = ρ·g·Q·H / η

En cada paso la bomba da la altura de su curva a la velocidad que le queda
(leyes de semejanza, H = α²·H₁(Q/α), lo mismo que hace el variador) y el caudal
sale de cruzar esa curva con la conducción. Cuando la curva ya no alcanza la
presión de la línea, la retención cierra y no vuelve a abrir.

Es el modelo de la zona normal de la bomba (caudal y giro positivos) con
retención: no hay giro inverso ni caudal de vuelta, así que no hacen falta las
curvas de cuatro cuadrantes. Es lo habitual en un bombeo de riego.

La inercia, si no se da, se estima con las fórmulas de Thorley (2004), que
ajustan la de cientos de grupos reales a su potencia y sus rpm:

    bomba:  I = 1.5·10⁷ · (P / N³)^0.9556        motor:  I = 118 · (P / N)^1.48

con P en kW y N en rpm. Un volante de inercia es inercia que se suma.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional

from .hidraulica import G, RHO

#: rendimiento que se supone si la ficha no lo trae
ETA_POR_DEFECTO = 0.70
#: potencia que pide la bomba con la válvula cerrada, respecto de la de marcha
POTENCIA_A_CAUDAL_NULO = 0.35
#: por debajo de esta velocidad relativa el grupo se da por parado
ALFA_PARADO = 0.03


def inercia_thorley(potencia_kw: float, rpm: float) -> float:
    """Inercia del grupo (bomba + motor), kg·m², estimada por Thorley."""
    if potencia_kw <= 0 or rpm <= 0:
        return 0.0
    bomba = 1.5e7 * (potencia_kw / rpm ** 3) ** 0.9556
    motor = 118.0 * (potencia_kw / rpm) ** 1.48
    return bomba + motor


def rpm_de(curva) -> float:
    """Las rpm de la ficha; si no las trae, las del nombre («… 1770 rpm»)."""
    rpm = float(getattr(curva, "rpm", 0.0) or 0.0)
    if rpm > 0:
        return rpm
    for texto in (getattr(curva, "nombre", ""), getattr(curva, "ficha", "")):
        m = re.search(r"(\d{3,4})\s*rpm", texto or "", re.I)
        if m:
            return float(m.group(1))
    return 0.0


@dataclass
class GrupoBomba:
    """El grupo que se para: su curva, su giro y su inercia."""

    curva: object
    rpm: float                 # las de la ficha (velocidad relativa 1)
    alfa: float                # velocidad relativa ahora
    inercia: float             # kg·m², con el volante si lo hay
    h_succion: float           # m: carga a la salida = h_succion + altura de la bomba
    potencia0: float           # W al eje en marcha
    alfa0: float = 1.0
    cerrada: bool = False      # la retención ya cerró
    inercia_estimada: bool = True
    inercia_extra: float = 0.0
    t_cierre: Optional[float] = None     # s en que cerró la retención

    @property
    def omega_ficha(self) -> float:
        return 2.0 * math.pi * self.rpm / 60.0

    def altura(self, q: float, alfa: Optional[float] = None) -> float:
        a = self.alfa if alfa is None else alfa
        if a < ALFA_PARADO:
            return 0.0
        return self.curva.carga(max(0.0, q), a)

    def _eta(self, q: float) -> float:
        eta = 0.0
        if getattr(self.curva, "rendimientos", None):
            eta = self.curva.rendimiento(q, max(self.alfa, ALFA_PARADO))
        if eta <= 0:
            eta = getattr(self.curva, "rendimiento_max", 0.0) or ETA_POR_DEFECTO
        return max(0.30, min(0.95, eta))

    def potencia(self, q: float, hp: float) -> float:
        """W que el agua le quita al giro."""
        hidraulica = RHO * G * max(0.0, q) * max(0.0, hp) / self._eta(q)
        minimo = POTENCIA_A_CAUDAL_NULO * self.potencia0 * (self.alfa / self.alfa0) ** 3
        return max(hidraulica, minimo)

    def frenar(self, dt: float, q: float, hp: float) -> float:
        """Avanza el giro un paso con el caudal y la altura del paso anterior."""
        if self.alfa < ALFA_PARADO:
            self.alfa = 0.0
            return 0.0
        w = self.omega_ficha
        # I·ω·dω/dt = −P  →  d(α²)/dt = −2P/(I·ω_ficha²): exacto con P constante
        a2 = self.alfa ** 2 - 2.0 * self.potencia(q, hp) * dt / (self.inercia * w * w)
        self.alfa = math.sqrt(a2) if a2 > ALFA_PARADO ** 2 else 0.0
        return self.alfa

    def caudal_contra(self, h_salida: float) -> float:
        """Caudal que da contra esa carga a la salida (0 si la retención cierra)."""
        if self.cerrada or self.alfa < ALFA_PARADO:
            return 0.0
        return self.curva.caudal_para(h_salida - self.h_succion, self.alfa)

    def caudal_con_linea(self, cm: float, b: float) -> float:
        """Caudal donde la curva cruza la característica de la conducción,
        H = cm + b·Q (0 si la curva no llega: la retención cierra)."""
        if self.cerrada or self.alfa < ALFA_PARADO:
            return 0.0

        def f(q):
            return self.h_succion + self.altura(q) - cm - b * q

        if f(0.0) <= 0.0:
            return 0.0
        alto = max(self.curva.q_max() * self.alfa * 1.5, 1e-6)
        if f(alto) > 0.0:
            return alto
        bajo = 0.0
        for _ in range(50):
            medio = 0.5 * (bajo + alto)
            if f(medio) > 0.0:
                bajo = medio
            else:
                alto = medio
        return 0.5 * (bajo + alto)


def _potencia_del_bep(curva) -> float:
    """kW al eje en el punto de mejor eficiencia, a las rpm de la ficha: la
    misma para todos los turnos, que es lo que toca a la inercia de un grupo."""
    try:
        mejor = curva.bep(1.0)
        if not mejor:
            return 0.0
        q, eta = mejor
        if q <= 0 or eta <= 0:
            return 0.0
        return RHO * G * q * curva.carga(q, 1.0) / eta / 1000.0
    except Exception:  # noqa: BLE001  sin rendimiento en la ficha no hay BEP
        return 0.0


def bomba_de(red, escenario):
    """El tramo de bomba cuya conducción es la del escenario, o None."""
    bid = getattr(escenario, "bomba_id", "")
    if bid and bid in red.tramos:
        return red.tramos[bid]
    ids = list(getattr(escenario, "tramos", ()) or ())
    if not ids:
        return None
    from .ariete import conduccion

    for b in red.bombas():
        try:
            es_la_suya = conduccion(red, b.nodo_fin) == ids
        except Exception:  # noqa: BLE001  una bomba suelta no impide buscar las demás
            es_la_suya = False
        if es_la_suya:
            return b
    bombas = red.bombas()
    return bombas[0] if len(bombas) == 1 else None


def grupo_de(red, escenario, q0: float, h_salida0: float,
             inercia_extra: float = 0.0) -> Optional[GrupoBomba]:
    """El grupo del escenario, listo para pararse, o None si faltan datos.

    Hacen falta la curva de la bomba y sus rpm (de la ficha o del nombre). La
    inercia es la del proyecto (`inercia_grupo`, kg·m²) o, con 0, la de Thorley.
    """
    tramo = bomba_de(red, escenario)
    curva = getattr(tramo, "bomba", None) if tramo is not None else None
    if curva is None or getattr(curva, "vacia", True) or q0 <= 0:
        return None
    rpm = rpm_de(curva)
    if rpm <= 0:
        return None
    alfa0 = float(getattr(tramo, "velocidad_bomba", 1.0) or 1.0)
    if alfa0 <= ALFA_PARADO:
        return None
    hp0 = curva.carga(q0, alfa0)
    if hp0 <= 0:
        return None
    eta = 0.0
    if getattr(curva, "rendimientos", None):
        eta = curva.rendimiento(q0, alfa0)
    if eta <= 0:
        eta = getattr(curva, "rendimiento_max", 0.0) or ETA_POR_DEFECTO
    eta = max(0.30, min(0.95, eta))
    potencia0 = RHO * G * q0 * hp0 / eta
    dada = float(getattr(red.parametros, "inercia_grupo", 0.0) or 0.0)
    if dada > 0:
        inercia, estimada = dada, False
    else:
        # la inercia es del grupo tal como se compró: a su potencia y rpm de ficha
        nominal = float(getattr(curva, "potencia_kw", 0.0) or 0.0)
        if nominal <= 0:
            nominal = _potencia_del_bep(curva)
        if nominal <= 0:
            nominal = potencia0 / 1000.0 / alfa0 ** 3
        inercia, estimada = inercia_thorley(nominal, rpm), True
    if inercia <= 0:
        return None
    extra = max(0.0, float(inercia_extra or 0.0))
    return GrupoBomba(curva=curva, rpm=rpm, alfa=alfa0, alfa0=alfa0,
                      inercia=inercia + extra, h_succion=h_salida0 - hp0,
                      potencia0=potencia0, inercia_estimada=estimada, inercia_extra=extra)
