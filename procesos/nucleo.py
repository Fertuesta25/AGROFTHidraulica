"""Lo que hacen los algoritmos de Procesos, sin las clases de Procesos.

Los algoritmos de `algoritmos.py` solo leen parámetros y escriben salidas; el
trabajo está aquí, con capas y la `Red`, para poder probarlo con los dobles
de QGIS igual que el resto del plugin.

Procesos ya corre cada algoritmo en un hilo aparte, así que aquí todo es
síncrono: el motor EPANET se llama directamente.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from ..core import ariete as ariete_mod
from ..core import emisores as emisores_mod
from ..core import epanet as epanet_mod
from ..core import presiones as pres_mod
from ..core import solver as solver_mod
from ..core.catalogo import catalogo_emisores_por_defecto, catalogo_por_defecto
from ..core.dimensionado import dimensionar_red_por_velocidad
from ..core.red import ModoEmisor, ParametrosProyecto, Red
from ..gis import constructor

MOTORES = ["EPANET", "Solver interno (redes ramificadas)"]
MODELOS = ["Automático", "DDA (por demanda)", "PDA (dependiente de la presión)"]
METODOS = ["Hazen-Williams", "Darcy-Weisbach"]
EMISORES = ["Caudal fijo (demanda)", "Emisor por presión (q = k·H^x)"]


def parametros(metodo: int = 1, modelo: int = 0, emisor: int = 0,
               v_max: float = 1.8) -> ParametrosProyecto:
    p = ParametrosProyecto()
    p.metodo_perdida = "DW" if metodo == 1 else "HW"
    p.modelo_demanda = {1: "DDA", 2: "PDA"}.get(modelo, "auto")
    p.modo_emisor = ModoEmisor.EMISOR_PRESION if emisor == 1 else ModoEmisor.DEMANDA_FIJA
    p.v_max = v_max
    return p


def red_de_capas(capa_nodos, capa_tramos, prm: ParametrosProyecto,
                 laxa: bool = False) -> Tuple[Optional[Red], List[str], List[str]]:
    """(red, avisos, errores). Con errores la red no se puede calcular."""
    red, avisos = constructor.construir_red(
        capa_nodos, capa_tramos, catalogo_emisores_por_defecto(), prm
    )
    errores: List[str] = []
    if not red.fuentes():
        errores.append("La red no tiene fuente: falta un reservorio o un punto de bombeo.")
    if not laxa:
        errores.extend(red.validar())
    return (None if errores else red), avisos, errores


def calcular(red: Red, motor: int = 0) -> Tuple[bool, List[str], str]:
    """Resuelve la red. (ok, mensajes, etiqueta del motor)."""
    if motor == 1:
        if not red.es_ramificada():
            return False, ["La red tiene mallas: el solver interno no la resuelve."], ""
        res = solver_mod.resolver(red)
        return True, list(res.mensajes), "solver interno"
    info = epanet_mod.detectar_motor()
    if not info.disponible:
        return False, [info.detalle], ""
    sim = epanet_mod.simular(red)
    mensajes = list(sim.mensajes)
    if not sim.ok:
        return False, mensajes, sim.motor
    mensajes.extend(solver_mod.calcular_metricas(red).mensajes)
    version = epanet_mod.version_del_motor(sim.motor)
    etiqueta = f"EPANET {version} · {sim.motor}" if version else f"EPANET · {sim.motor}"
    return True, mensajes, f"{etiqueta} · {red.modelo_demanda_efectivo()}"


#: Los grupos que se pueden elegir en el algoritmo, en su orden.
GRUPOS_PREDIMENSIONAR = (
    ("conduccion", "Tubería de conducción (matriz, secundaria, impulsión)"),
    ("portalateral", "Portalaterales"),
    ("lateral", "Laterales"),
)


def dimensionar(red: Red, grupos=None) -> List[str]:
    """Por velocidad, solo los grupos pedidos (por omisión, todos)."""
    from ..core.dimensionado import tipos_de

    tipos = tipos_de(grupos) if grupos is not None else None
    return dimensionar_red_por_velocidad(red, catalogo_por_defecto(), tipos=tipos)


# ---------------------------------------------------------------------------
# Valores para las capas de salida
# ---------------------------------------------------------------------------

#: (nombre, tipo) de los campos que añade cada salida. Los tipos son los de
#: `compat.crear_campo`: "double", "int", "string".
CAMPOS_NODOS = [("presion", "double"), ("carga", "double"), ("q_emit_lh", "double"),
                ("q_pct", "double"), ("estado_em", "str"), ("p_parada", "double")]
CAMPOS_TRAMOS = [("q_ls", "double"), ("v_ms", "double"), ("hf_m", "double"),
                 ("hf_c_m", "double"), ("hf_l_m", "double"), ("j_mkm", "double")]
CAMPOS_DIAMETROS = [("material", "str"), ("clase", "str"), ("nominal", "str"),
                    ("di_mm", "double"), ("c_hw", "double"), ("rug_mm", "double"),
                    ("costo_m", "double")]
CAMPOS_PN = [("pn_m", "double"), ("p_trab_m", "double"), ("p_parada_m", "double"),
             ("uso_pn", "double"), ("excede_pn", "int")]


def _r(x, dec=3):
    return None if x is None else round(float(x), dec)


def valores_nodos(red: Red) -> Dict[str, Dict[str, object]]:
    estatica = pres_mod.presiones_estaticas(red)
    return {
        nid: {
            "presion": _r(n.presion),
            "carga": _r(n.carga),
            "q_emit_lh": _r(n.caudal_emitido_lh) if n.caudal_emitido_m3s is not None else None,
            "q_pct": _r(emisores_mod.pct_nominal(n), 1),
            "estado_em": emisores_mod.estado(n),
            "p_parada": _r(estatica.get(nid)),
        }
        for nid, n in red.nodos.items()
    }


def valores_tramos(red: Red) -> Dict[str, Dict[str, object]]:
    return {
        tid: {
            "q_ls": _r(t.caudal_ls, 4) if t.caudal_m3s is not None else None,
            "v_ms": _r(t.velocidad),
            "hf_m": _r(t.hf, 4),
            "hf_c_m": _r(t.hf_continua, 4),
            "hf_l_m": _r(t.hf_local_m, 4),
            "j_mkm": _r(t.grad_hidraulico),
        }
        for tid, t in red.tramos.items()
    }


def valores_diametros(red: Red) -> Dict[str, Dict[str, object]]:
    salida = {}
    for tid, t in red.tramos.items():
        if t.tuberia is None:
            continue
        salida[tid] = {
            "material": t.tuberia.material,
            "clase": t.tuberia.clase,
            "nominal": t.tuberia.nominal,
            "di_mm": round(t.tuberia.di_mm, 2),
            "c_hw": t.tuberia.c_hw,
            "rug_mm": t.tuberia.rug_mm,
            "costo_m": t.tuberia.costo,
        }
    return salida


def valores_pn(red: Red) -> Dict[str, Dict[str, object]]:
    salida = {}
    for f in pres_mod.verificar_pn(red):
        salida[f.tramo] = {
            "pn_m": _r(f.pn_mca, 2),
            "p_trab_m": _r(f.p_trabajo, 2),
            "p_parada_m": _r(f.p_estatica, 2),
            "uso_pn": _r(f.uso_pct, 1),
            "excede_pn": 1 if (f.excede_trabajo or f.excede_estatica) else 0,
        }
    return salida


def campos_que_faltan(nombres_existentes: Sequence[str], campos) -> List[Tuple[str, str]]:
    existentes = {n.lower() for n in nombres_existentes}
    return [(n, t) for n, t in campos if n.lower() not in existentes]


def atributos_de_salida(feature, nombres_salida: Sequence[str],
                        valores: Dict[str, Dict[str, object]]) -> List[object]:
    """Los atributos de la entrada, con los calculados encima, en el orden de salida."""
    nombres_entrada = feature.fields().names()
    propios = {}
    for i, n in enumerate(nombres_entrada):
        propios[n] = feature[i] if hasattr(feature, "__getitem__") else None
    ident = str(propios.get("id") or "")
    calculados = valores.get(ident, {})
    salida = []
    for n in nombres_salida:
        if n in calculados:
            salida.append(calculados[n])
        else:
            salida.append(propios.get(n))
    return salida


def escenarios_ariete(red: Red, tiempo_cierre: float):
    return ariete_mod.analizar(red, tiempo_cierre)
