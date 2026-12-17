"""Lavado de laterales: ¿arrastra el agua los sedimentos al abrir el final?

Puro Python: no importa nada de QGIS.

Los goteros se tapan con la arena fina, el limo y el biofilm que se asientan
al final de los laterales, donde el agua va más despacio. Se limpian abriendo
el extremo del lateral; para que el agua arrastre lo depositado, la norma
ASABE EP405 pide al menos **0.3 m/s** en el final abierto (la velocidad se
cambia en Parámetros del proyecto).

Con el final abierto, el lateral lleva además de lo que riegan sus emisores el
caudal de lavado, q_l = v·A, y lo lleva por todo su largo:

    Q(x) = q_l + q_emisores aguas abajo de x

Se integra la pérdida tramo a tramo (en un lateral equivalente, en veinte
trozos con el caudal de los emisores repartido). La presión que necesita la
entrada del lateral es

    H_entrada = H_final + (z_final − z_entrada) + Σ hf

con H_final la que se pierde en la válvula de lavado y la descarga
(`PRESION_SALIDA`). Se compara con la presión que tiene la entrada del
lateral regando; durante el lavado la de la entrada baja un poco más, porque
el portalateral también lleva más agua, así que la comparación es optimista.

Lavar todos los laterales de una subunidad a la vez multiplica su caudal. Se
propone hacerlo por grupos que no pidan más que el caudal normal de riego de
la subunidad, que es para el que están dimensionados el portalateral y la
bomba.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from types import SimpleNamespace as _SN

from .red import TipoTramo as _TipoTramo
from .red import factor_locales

_ES_LATERAL = _SN(tipo=_TipoTramo.LATERAL)

from . import emisores as em
from . import hidraulica as hyd
from .red import Red, TipoNodo, TipoTramo
from .i18n import tr

V_LAVADO = 0.30
#: Lo que se pierde en la válvula de lavado abierta y en la descarga, m.
PRESION_SALIDA = 1.0
TROZOS_EQUIVALENTE = 20


@dataclass
class LavadoLateral:
    entrada: str
    final: str
    longitud: float
    di_mm: float
    q_lavado_ls: float
    q_riego_ls: float
    hf: float
    dz: float
    presion_necesaria: float
    presion_disponible: Optional[float]

    @property
    def cumple(self) -> bool:
        return self.presion_disponible is not None and \
            self.presion_disponible >= self.presion_necesaria - 0.05

    @property
    def falta(self) -> float:
        if self.presion_disponible is None:
            return 0.0
        return max(0.0, self.presion_necesaria - self.presion_disponible)


@dataclass
class LavadoSubunidad:
    id: str
    sector: str = ""
    laterales: List[LavadoLateral] = field(default_factory=list)
    q_riego_ls: float = 0.0
    q_final_portalateral_ls: float = 0.0
    di_final_portalateral: float = 0.0

    @property
    def peor(self) -> Optional[LavadoLateral]:
        if not self.laterales:
            return None
        return max(self.laterales, key=lambda lin: (lin.falta, lin.presion_necesaria))

    @property
    def q_lavado_total_ls(self) -> float:
        return sum(lin.q_lavado_ls for lin in self.laterales)

    @property
    def grupos(self) -> int:
        """En cuántos grupos lavar para no pedir más que el caudal de riego."""
        if not self.laterales or self.q_riego_ls <= 0:
            return 1
        return max(1, math.ceil(self.q_lavado_total_ls / self.q_riego_ls - 1e-9))

    @property
    def cumple(self) -> bool:
        return all(lin.cumple for lin in self.laterales)


@dataclass
class ResultadoLavado:
    velocidad: float
    subunidades: List[LavadoSubunidad] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)

    @property
    def malas(self) -> List[LavadoSubunidad]:
        return [s for s in self.subunidades if not s.cumple]


def _cadena(red: Red, lateral, hijos) -> List[str]:
    """Los tramos del lateral desde su entrada hasta el nodo más lejano."""
    mejor: List[str] = []
    pila = [(lateral.entrada, [])]
    while pila:
        nid, camino = pila.pop()
        siguientes = [(t, h) for t, h in hijos.get(nid, ())
                      if red.tramos[t].tipo == TipoTramo.LATERAL]
        if not siguientes:
            largo = sum(red.tramos[t].longitud for t in camino)
            if largo > sum(red.tramos[t].longitud for t in mejor):
                mejor = camino
            continue
        for t, h in siguientes:
            pila.append((h, camino + [t]))
    return mejor


def _q_nodo(nodo) -> float:
    """Caudal que entrega el nodo regando, m³/s."""
    if nodo.caudal_emitido_m3s is not None:
        return nodo.caudal_emitido_m3s
    return nodo.caudal_nominal_m3s if nodo.es_consumo else 0.0


def lavar_lateral(red: Red, tramos: Sequence[str], entrada: str, aguas_abajo: Dict[str, float],
                  v: float = V_LAVADO) -> Optional[LavadoLateral]:
    """La presión que necesita la entrada del lateral para lavarlo."""
    if not tramos:
        return None
    p = red.parametros
    ultimo = red.tramos[tramos[-1]]
    if ultimo.tuberia is None:
        return None
    area = ultimo.tuberia.area_m2
    q_l = v * area
    hf = 0.0
    nodo_ant = entrada
    for tid in tramos:
        t = red.tramos[tid]
        fin = t.nodo_fin if t.nodo_ini == nodo_ant else t.nodo_ini
        tub = t.tuberia
        if tub is None:
            nodo_ant = fin
            continue
        q_abajo = aguas_abajo.get(fin, 0.0)     # lo que riega desde el final del tramo
        q_propio = _q_nodo(red.nodos[fin])
        if t.factor_salidas and t.factor_salidas < 1.0 and q_propio > 0:
            # lateral equivalente: el caudal de los emisores sale por el camino
            resto = q_abajo - q_propio
            for i in range(TROZOS_EQUIVALENTE):
                x = (i + 0.5) / TROZOS_EQUIVALENTE
                q = q_l + resto + q_propio * (1.0 - x)
                hf += hyd.hf(q, t.longitud / TROZOS_EQUIVALENTE, tub.di_m, p.metodo_perdida,
                             tub.c_hw, tub.rug_mm)
        else:
            hf += hyd.hf(q_l + q_abajo, t.longitud, tub.di_m, p.metodo_perdida, tub.c_hw,
                         tub.rug_mm)
        nodo_ant = fin
    if p.incluir_perdidas_locales:
        # es un lateral: el porcentaje de los laterales, si tiene uno propio
        hf *= 1.0 + factor_locales(p, _ES_LATERAL)
    z0 = red.nodos[entrada].cota
    z1 = red.nodos[nodo_ant].cota
    necesaria = PRESION_SALIDA + (z1 - z0) + hf
    disponible = red.nodos[entrada].presion
    return LavadoLateral(
        entrada=entrada, final=nodo_ant,
        longitud=sum(red.tramos[t].longitud for t in tramos),
        di_mm=ultimo.tuberia.di_mm, q_lavado_ls=q_l * 1000.0,
        q_riego_ls=aguas_abajo.get(_primer_hijo(red, tramos[0], entrada), 0.0) * 1000.0,
        hf=hf, dz=z1 - z0, presion_necesaria=necesaria, presion_disponible=disponible,
    )


def _primer_hijo(red, tid, entrada):
    t = red.tramos[tid]
    return t.nodo_fin if t.nodo_ini == entrada else t.nodo_ini


def analizar(red: Red, subunidades=None, sector_nodo: Optional[Dict[str, str]] = None,
             v: Optional[float] = None) -> ResultadoLavado:
    """El lavado de cada lateral de cada subunidad de la red calculada."""
    from . import subunidades as su_mod

    v = v if v is not None else getattr(red.parametros, "v_lavado", V_LAVADO) or V_LAVADO
    res = ResultadoLavado(velocidad=v)
    padre = red.arbol()
    hijos: Dict[str, List[tuple]] = {}
    for nid, enlace in padre.items():
        if enlace is not None:
            hijos.setdefault(enlace[0], []).append((enlace[1], nid))
    # caudal que cuelga de cada nodo (él incluido), de hojas a raíz
    aguas_abajo: Dict[str, float] = {}
    orden = [nid for nid in padre]
    for nid in reversed(orden):
        aguas_abajo[nid] = _q_nodo(red.nodos[nid]) + sum(
            aguas_abajo.get(h, 0.0) for _t, h in hijos.get(nid, ()))

    if subunidades is None:
        subunidades = su_mod.identificar(red, padre)
    sector_nodo = sector_nodo or {}
    for su in subunidades:
        lav = LavadoSubunidad(id=su.id, sector=su.sector or sector_nodo.get(su.cabecera, ""))
        # lo que entra por SUS ramas: si el hidrante lo comparte con otra
        # subunidad, lo que cuelga de él es la suma de las dos
        propios = set(su.tramos)
        lav.q_riego_ls = sum(aguas_abajo.get(h, 0.0) for t, h in hijos.get(su.cabecera, ())
                             if t in propios) * 1000.0
        for lat in su.laterales:
            tramos = _cadena(red, lat, hijos)
            r = lavar_lateral(red, tramos, lat.entrada, aguas_abajo, v)
            if r is not None:
                lav.laterales.append(r)
        porta = [red.tramos[t] for t in su.tramos if red.tramos[t].tipo == TipoTramo.PORTALATERAL
                 and red.tramos[t].tuberia is not None]
        if porta:
            final = min(porta, key=lambda t: t.tuberia.di_mm)
            lav.di_final_portalateral = final.tuberia.di_mm
            lav.q_final_portalateral_ls = v * final.tuberia.area_m2 * 1000.0
        if lav.laterales:
            res.subunidades.append(lav)

    if not res.subunidades:
        res.mensajes.append(tr("No hay laterales que lavar: dibuje laterales colgados de un "
                            "portalateral o de un hidrante."))
        return res
    if any(lin.presion_disponible is None for s in res.subunidades for lin in s.laterales):
        res.mensajes.append(tr("La red no está calculada: falta la presión de la entrada de "
                            "cada lateral para comparar."))
    malas = res.malas
    if malas:
        peor = max((s.peor for s in malas), key=lambda lin: lin.falta)
        res.mensajes.append(
            tr("En {len_malas} subunidad(es) la presión de riego no alcanza para lavar los laterales a {v:g} m/s. El peor arranca en {peor_entrada}: necesita {peor_presion_neces:.2f} m y tiene {peor_presion_dispo:.2f} m. Lave con más presión a la entrada de la subunidad, o use laterales más cortos.").format(len_malas=len(malas), v=v, peor_entrada=peor.entrada, peor_presion_neces=peor.presion_necesaria, peor_presion_dispo=peor.presion_disponible)
        )
    else:
        res.mensajes.append(
            tr("Con la presión de riego, todos los laterales se lavan a {v:g} m/s abriendo el final.").format(v=v)
        )
    grandes = [s for s in res.subunidades if s.grupos > 1]
    if grandes:
        s = max(grandes, key=lambda x: x.grupos)
        res.mensajes.append(
            tr("Lavar todos los laterales a la vez pide más agua que el riego en {len_grandes} subunidad(es): la {s_id} pediría {ls_s_q_lavado_tota} L/s frente a {ls_s_q_riego_ls} L/s de riego. Lávelos en {s_grupos} grupos.").format(len_grandes=len(grandes), s_id=s.id, ls_s_q_lavado_tota=_ls(s.q_lavado_total_ls), ls_s_q_riego_ls=_ls(s.q_riego_ls), s_grupos=s.grupos)
        )
    return res


def _ls(q: float) -> str:
    return f"{q:.3f}" if abs(q) < 1 else f"{q:.2f}"


def tabla_html(res: ResultadoLavado) -> str:
    filas = []
    for s in res.subunidades:
        peor = s.peor
        color = "#15803d" if s.cumple else "#b91c1c"
        disp = "" if peor.presion_disponible is None else f"{peor.presion_disponible:.2f}"
        filas.append(
            "<tr>"
            f"<td>{s.id}</td><td>{len(s.laterales)}</td>"
            f"<td>{peor.q_lavado_ls * 3600:.0f}</td>"
            f"<td>{peor.presion_necesaria:.2f}</td><td>{disp}</td>"
            f"<td>{_ls(s.q_lavado_total_ls)} / {_ls(s.q_riego_ls)}</td><td>{s.grupos}</td>"
            f"<td>{_ls(s.q_final_portalateral_ls)}</td>"
            f"<td style='color:{color}'>{'se lava' if s.cumple else 'falta presión'}</td>"
            "</tr>"
        )
    return (
        tr("<h3>Lavado de laterales a {res_velocidad:g} m/s</h3><table border='1' cellspacing='0' cellpadding='3'><tr><th>Subunidad</th><th>Laterales</th><th>Lavado por lateral (L/h)</th><th>P necesaria (m)</th><th>P de riego (m)</th><th>Lavado total / riego (L/s)</th><th>Grupos</th><th>Final del portalateral (L/s)</th><th>Estado</th></tr>").format(res_velocidad=res.velocidad)
        + "".join(filas) + "</table>"
        + "".join(f"<p>{m}</p>" for m in res.mensajes)
    )
