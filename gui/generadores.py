"""Generación de laterales y portalaterales sobre las capas de QGIS.

Convierte una polilínea dibujada por el usuario en nodos y tramos completos,
con cotas del MDE y diámetros asignados.

Agrupación de emisores
----------------------
Un lateral de palma o de goteo puede tener cientos de emisores. Representar
cada uno como un nodo hace la red inmanejable, así que se admite agrupar cada
G emisores en un nodo con caudal G veces mayor (esqueletización). Con G = 1 el
modelo es exacto; con G > 1 se asume que los G emisores agrupados trabajan a la
misma presión, aproximación válida cuando G*separación es pequeño frente a la
longitud del lateral.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Sequence, Tuple

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

from ..core import geometria as geo
from ..core.catalogo import CatalogoTuberias, Emisor, Tuberia
from ..core.dimensionado import (
    SegmentoPortalateral,
    dimensionar_lateral,
    dimensionar_portalateral,
    por_velocidad,
)
from ..core.hidraulica import (
    exponente_caudal,
    factor_salidas,
    factor_salidas_metodo,
    presion_admisible_20pct,
)
from ..core.red import ParametrosProyecto, TipoNodo, TipoTramo
from ..gis.constructor import BuscadorNodos
from ..gis.deshacer import escritura
from ..core.i18n import tr


@dataclass
class ConfigLateral:
    emisor: Emisor
    separacion: float = 5.0
    primero_a_mitad: bool = True
    agrupar_cada: int = 1
    margen_final: float = 0.0
    material: str = "PE riego"
    pn_bar: Optional[float] = None          # None -> cualquier clase del material
    tuberia: Optional[Tuberia] = None      # None -> se dimensiona automáticamente
    subunidad: str = ""
    conexion: str = "on_line"
    prefijo_nodo: str = "E"
    prefijo_tramo: str = "L"
    sector: Optional[geo.Poligono] = None   # recorta el lateral al lindero
    retiro_borde: float = 0.0
    #: Lateral equivalente: un solo tramo por lateral, con un nodo al final que
    #: lleva todos sus emisores y el factor de Christiansen en el tramo. Para
    #: fincas grandes: 100 000 goteros dejan de ser 100 000 nodos
    equivalente: bool = False


@dataclass
class ConfigPortalateral:
    separacion_laterales: float = 9.0
    lados: str = "ambos"                   # "izq" | "der" | "ambos" | "auto"
    largo_lateral: float = 100.0
    config_lateral: Optional[ConfigLateral] = None
    generar_laterales: bool = True
    material: str = "PVC"
    pn_bar: Optional[float] = None
    telescopico: bool = True
    max_diametros: int = 3
    tuberia_unica: Optional[Tuberia] = None
    dh_admisible: Optional[float] = None    # None -> se deriva del emisor
    subunidad: str = ""
    prefijo_nodo: str = "P"
    prefijo_tramo: str = "M"
    sector: Optional[geo.Poligono] = None
    retiro_borde: float = 0.0
    recortar_al_sector: bool = True
    #: Laterales por línea de cultivo (2 en doble línea de goteo, por ejemplo)
    #: y la distancia entre ellos, centrados en la línea. `separacion_laterales`
    #: es entonces la distancia entre líneas de cultivo.
    laterales_por_linea: int = 1
    entre_laterales: float = 1.0
    #: Dónde va el hidrante (la entrada de agua) respecto al trazo: «inicio»,
    #: «final» o «centro». Al centro salen dos ramas desde el mismo hidrante.
    hidrante: str = "inicio"


HIDRANTE_INICIO, HIDRANTE_FINAL, HIDRANTE_CENTRO = "inicio", "final", "centro"


@dataclass
class ResultadoGeneracion:
    nodos_creados: int = 0
    tramos_creados: int = 0
    ids_nodos: List[str] = field(default_factory=list)
    ids_tramos: List[str] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)
    informe_dimensionado: Optional[object] = None
    #: con el hidrante al centro, el dimensionado de cada rama
    informes: List[object] = field(default_factory=list)


class _Escritor:
    """Acumula features y los escribe de una sola vez."""

    def __init__(self, capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer):
        self.capa_nodos = capa_nodos
        self.capa_tramos = capa_tramos
        self.nodos: List[QgsFeature] = []
        self.tramos: List[QgsFeature] = []
        self._cn = capa_nodos.fields()
        self._ct = capa_tramos.fields()
        self._usados_n = {str(f["id"]) for f in capa_nodos.getFeatures()}
        self._usados_t = {str(f["id"]) for f in capa_tramos.getFeatures()}
        self._contadores: Dict[str, int] = {}

    def nuevo_id(self, prefijo: str, usados: set) -> str:
        i = self._contadores.get(prefijo, 0)
        while True:
            i += 1
            cand = f"{prefijo}{i}"
            if cand not in usados:
                self._contadores[prefijo] = i
                usados.add(cand)
                return cand

    def id_nodo(self, prefijo: str) -> str:
        return self.nuevo_id(prefijo, self._usados_n)

    def id_tramo(self, prefijo: str) -> str:
        return self.nuevo_id(prefijo, self._usados_t)

    def add_nodo(self, nid: str, punto: geo.Punto, **attrs) -> str:
        f = QgsFeature(self._cn)
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*punto)))
        f["id"] = nid
        for k, v in attrs.items():
            if self._cn.indexOf(k) >= 0:
                f[k] = v
        self.nodos.append(f)
        return nid

    def add_tramo(
        self, tid: str, polilinea: Sequence[geo.Punto], tuberia: Optional[Tuberia], **attrs
    ) -> str:
        f = QgsFeature(self._ct)
        f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in polilinea]))
        f["id"] = tid
        f["longitud"] = round(geo.longitud(polilinea), 3)
        f["abierto"] = 1
        if tuberia is not None:
            f["material"] = tuberia.material
            f["clase"] = tuberia.clase
            f["nominal"] = tuberia.nominal
            f["di_mm"] = tuberia.di_mm
            f["c_hw"] = tuberia.c_hw
            f["rug_mm"] = tuberia.rug_mm
            f["costo_m"] = tuberia.costo
        for k, v in attrs.items():
            if self._ct.indexOf(k) >= 0:
                f[k] = v
        self.tramos.append(f)
        return tid

    def confirmar(self) -> Tuple[int, int]:
        n = t = 0
        if self.nodos:
            ok, _ = escritura(self.capa_nodos).addFeatures(self.nodos)
            n = len(self.nodos) if ok else 0
        if self.tramos:
            ok, _ = escritura(self.capa_tramos).addFeatures(self.tramos)
            t = len(self.tramos) if ok else 0
        self.capa_nodos.updateExtents()
        self.capa_tramos.updateExtents()
        self.capa_nodos.triggerRepaint()
        self.capa_tramos.triggerRepaint()
        return n, t


def _cota(muestreador, punto: geo.Punto) -> float:
    if muestreador is None:
        return 0.0
    z = muestreador.cota(QgsPointXY(*punto))
    return round(z, 3) if z is not None else 0.0


# ---------------------------------------------------------------------------
# Lateral
# ---------------------------------------------------------------------------


def _hasta(polilinea: Sequence[geo.Punto], s: float) -> List[geo.Punto]:
    """La polilínea desde el principio hasta la distancia `s`."""
    salida = [polilinea[0]]
    acum = 0.0
    for a, b in zip(polilinea, polilinea[1:]):
        largo = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
        if acum + largo >= s - 1e-9:
            t = 0.0 if largo <= 0 else (s - acum) / largo
            salida.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            return salida
        salida.append(b)
        acum += largo
    return salida


def generar_lateral(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    polilinea: Sequence[geo.Punto],
    cfg: ConfigLateral,
    catalogo: CatalogoTuberias,
    parametros: ParametrosProyecto,
    muestreador_dem=None,
    nodo_inicio: Optional[str] = None,
    escritor: Optional[_Escritor] = None,
    confirmar: bool = True,
) -> ResultadoGeneracion:
    """Crea los emisores y los tramos de un lateral a lo largo de la polilínea."""
    res = ResultadoGeneracion()
    esc = escritor or _Escritor(capa_nodos, capa_tramos)

    if cfg.sector is not None and cfg.sector.valido():
        largo_original = geo.longitud(polilinea)
        recortada = geo.recortar_al_poligono(polilinea, cfg.sector, cfg.retiro_borde)
        if len(recortada) < 2:
            res.mensajes.append(
                tr("El lateral arranca fuera de la subunidad «{cfg_sector_nombre}»: no se generó. Empiece el trazo dentro de la subunidad o elija «(ninguna)» en Subunidad.").format(cfg_sector_nombre=cfg.sector.nombre or 's/n')
            )
            return res
        largo_recortado = geo.longitud(recortada)
        if largo_original - largo_recortado > 0.05:
            res.mensajes.append(
                tr("Lateral recortado a la subunidad «{cfg_sector_nombre}»: {largo_recortado:.1f} m de los {largo_original:.1f} m dibujados").format(cfg_sector_nombre=cfg.sector.nombre or 's/n', largo_recortado=largo_recortado, largo_original=largo_original)
                + (tr(" (retiro de {cfg_retiro_borde:.1f} m).").format(cfg_retiro_borde=cfg.retiro_borde) if cfg.retiro_borde else ".")
            )
        polilinea = recortada

    largo = geo.longitud(polilinea)
    if largo <= 0:
        res.mensajes.append(tr("La línea dibujada no tiene longitud."))
        return res

    posiciones = geo.puntos_espaciados(
        polilinea,
        cfg.separacion,
        primero_a_mitad=cfg.primero_a_mitad,
        margen_final=cfg.margen_final,
    )
    if not posiciones:
        res.mensajes.append(
            tr("No cabe ningún emisor: la línea mide {largo:.1f} m y la separación es {cfg_separacion:.1f} m.").format(largo=largo, cfg_separacion=cfg.separacion)
        )
        return res

    n_emisores = len(posiciones)
    g = n_emisores if cfg.equivalente else max(1, int(cfg.agrupar_cada))

    # --- diámetro ---------------------------------------------------------
    tuberia = cfg.tuberia
    if tuberia is None:
        pendiente = 0.0
        if muestreador_dem is not None and len(polilinea) >= 2:
            p = muestreador_dem.pendiente_pct(
                QgsPointXY(*polilinea[0]), QgsPointXY(*polilinea[-1])
            )
            pendiente = p if p is not None else 0.0
        informe = dimensionar_lateral(
            cfg.emisor,
            n_emisores,
            cfg.separacion,
            catalogo,
            pendiente_pct=pendiente,
            parametros=parametros,
            material=cfg.material,
            conexion=cfg.conexion,
            pn_bar=cfg.pn_bar,
        )
        res.informe_dimensionado = informe
        tuberia = informe.tuberia
        res.mensajes.extend(informe.mensajes)
        if informe.tuberia is not None:
            res.mensajes.insert(
                0,
                tr("Lateral de {n_emisores} emisores ({largo:.1f} m): {informe_tuberia_et}, hf = {informe_hf:.2f} m, Δp = {informe_dh_total:.2f} m de {informe_dh_admisib:.2f} m admisibles.").format(n_emisores=n_emisores, largo=largo, informe_tuberia_et=informe.tuberia.etiqueta(), informe_hf=informe.hf, informe_dh_total=informe.dh_total, informe_dh_admisib=informe.dh_admisible),
            )

    if tuberia is None:
        res.mensajes.append(tr("No se pudo asignar diámetro al lateral."))
        return res

    # --- nodo de cabecera --------------------------------------------------
    p0 = polilinea[0]
    if nodo_inicio is None:
        nodo_inicio = esc.id_nodo(cfg.prefijo_nodo + "0")
        esc.add_nodo(
            nodo_inicio,
            p0,
            tipo=TipoNodo.UNION.value,
            cota=_cota(muestreador_dem, p0),
            subunidad=cfg.subunidad,
            etiqueta="cabecera de lateral",
        )
        res.ids_nodos.append(nodo_inicio)

    # --- emisores y tramos -------------------------------------------------
    anterior_id = nodo_inicio
    anterior_pt = p0
    grupo: List[Tuple[float, geo.Punto]] = []

    def volcar_grupo() -> None:
        nonlocal anterior_id, anterior_pt, grupo
        if not grupo:
            return
        s, pt = grupo[-1]        # el nodo agrupado se sitúa en el último emisor
        n_en_grupo = len(grupo)
        nid = esc.id_nodo(cfg.prefijo_nodo)
        traza = [anterior_pt, pt]
        extra = {}
        if cfg.equivalente:
            # el tramo sigue el dibujo hasta el último emisor, y lleva el F de
            # Christiansen de sus salidas: la pérdida sale con F·L
            traza = _hasta(polilinea, s)
            # con Darcy-Weisbach, F con la fórmula real y el caudal nominal
            # del grupo: el exponente cambia a lo largo del lateral
            extra["f_salidas"] = round(factor_salidas_metodo(
                [p for p, _x in grupo], s, cfg.emisor.q_nom_m3s * n_en_grupo, tuberia.di_m,
                parametros.metodo_perdida, tuberia.c_hw, tuberia.rug_mm), 5)
        etiqueta = ""
        if cfg.equivalente:
            etiqueta = tr("lateral equivalente de {n_en_grupo} emisores").format(n_en_grupo=n_en_grupo)
        elif n_en_grupo > 1:
            etiqueta = tr("{n_en_grupo} emisores agrupados").format(n_en_grupo=n_en_grupo)
        esc.add_nodo(
            nid,
            pt,
            tipo=TipoNodo.EMISOR.value,
            emisor=cfg.emisor.nombre,
            q_nom_lh=round(cfg.emisor.q_nom_lh * n_en_grupo, 3),
            p_req=cfg.emisor.p_nom_mca,
            cota=_cota(muestreador_dem, pt),
            subunidad=cfg.subunidad,
            etiqueta=etiqueta,
            n_emis=n_en_grupo,
        )
        res.ids_nodos.append(nid)
        tid = esc.id_tramo(cfg.prefijo_tramo)
        esc.add_tramo(
            tid,
            traza,
            tuberia,
            tipo=TipoTramo.LATERAL.value,
            nodo_ini=anterior_id,
            nodo_fin=nid,
            subunidad=cfg.subunidad,
            **extra,
        )
        res.ids_tramos.append(tid)
        anterior_id, anterior_pt = nid, pt
        grupo = []

    for s, pt in posiciones:
        grupo.append((s, pt))
        if len(grupo) >= g:
            volcar_grupo()
    volcar_grupo()

    if cfg.equivalente:
        if not escritor:
            res.mensajes.append(
                tr("Lateral equivalente: {n_emisores} emisores en un solo nodo al final, con el factor de Christiansen en el tramo.").format(n_emisores=n_emisores)
            )
    elif g > 1:
        res.mensajes.append(
            tr("Emisores agrupados de {g} en {g}: el modelo tiene {len_res_ids_nodos} nodos en lugar de {n_emisores}.").format(g=g, len_res_ids_nodos=len(res.ids_nodos), n_emisores=n_emisores)
        )

    if confirmar:
        n, t = esc.confirmar()
        res.nodos_creados, res.tramos_creados = n, t
    else:
        res.nodos_creados, res.tramos_creados = len(res.ids_nodos), len(res.ids_tramos)
    return res


# ---------------------------------------------------------------------------
# Portalateral
# ---------------------------------------------------------------------------


@dataclass
class _PlanLaterales:
    """Qué lateral sale de cada salida y hasta dónde llega."""

    largos: List[Dict[str, float]] = field(default_factory=list)   # por salida: lado -> m
    caudal: List[float] = field(default_factory=list)              # por salida: m3/s
    mensajes: List[str] = field(default_factory=list)
    largo_max: float = 0.0
    peor: Optional[Tuple[geo.Punto, geo.Punto]] = None             # lateral más largo

    def pendiente_peor(self, muestreador_dem) -> float:
        if muestreador_dem is None or self.peor is None:
            return 0.0
        p = muestreador_dem.pendiente_pct(
            QgsPointXY(*self.peor[0]), QgsPointXY(*self.peor[1])
        )
        return p if p is not None else 0.0


def _planificar_laterales(
    salidas: Sequence[Tuple[float, geo.Punto]],
    polilinea: Sequence[geo.Punto],
    lados: Sequence[str],
    cfg: "ConfigPortalateral",
    cl: ConfigLateral,
    sector: Optional[geo.Poligono],
) -> _PlanLaterales:
    """Largo útil y caudal de cada salida, recortando contra la subunidad.

    Con `lados="auto"` un lado se descarta cuando no cabe ni un emisor dentro
    de la subunidad: es el caso del portalateral trazado por el lindero, donde los
    laterales solo pueden ir hacia adentro.
    """
    plan = _PlanLaterales()
    q_emisor = cl.emisor.q_nom_m3s
    usados = {lado: 0 for lado in lados}

    for s, pt in salidas:
        direccion = geo.direccion_en(polilinea, s)
        largos: Dict[str, float] = {}
        q = 0.0
        for lado in lados:
            if sector is None:
                largo = cfg.largo_lateral
            else:
                rumbo = direccion + (math.pi / 2.0 if lado == "izq" else -math.pi / 2.0)
                largo = geo.alcance_dentro(
                    pt, rumbo, sector, cfg.largo_lateral, cfg.retiro_borde
                )
            n = geo.n_puntos_espaciados(largo, cl.separacion, cl.primero_a_mitad)
            if n == 0:
                continue
            largos[lado] = largo
            q += q_emisor * n
            usados[lado] += 1
            if largo > plan.largo_max:
                plan.largo_max = largo
                plan.peor = (pt, geo.perpendicular(pt, direccion, largo, lado))
        plan.largos.append(largos)
        plan.caudal.append(q)

    if sector is not None:
        medidos = [lin for d in plan.largos for lin in d.values()]
        if medidos and (max(medidos) - min(medidos)) > 0.05:
            plan.mensajes.append(
                tr("Laterales ajustados a la subunidad «{sector_nombre_or_s}»: entre {min_medidos:.1f} y {max_medidos:.1f} m").format(sector_nombre_or_s=sector.nombre or 's/n', min_medidos=min(medidos), max_medidos=max(medidos))
                + (tr(", con {cfg_retiro_borde:.1f} m de retiro.").format(cfg_retiro_borde=cfg.retiro_borde) if cfg.retiro_borde else ".")
            )
        elif medidos:
            plan.mensajes.append(
                tr("Laterales de {medidos_0:.1f} m, ajustados a la subunidad «{sector_nombre_or_s}».").format(medidos_0=medidos[0], sector_nombre_or_s=sector.nombre or 's/n')
            )

    if cfg.lados == "auto" and sector is not None:
        vivos = [lado for lado, n in usados.items() if n > 0]
        if len(vivos) == 1:
            nombre = "la izquierda" if vivos[0] == "izq" else "la derecha"
            plan.mensajes.append(
                tr("Laterales solo hacia {nombre}: al otro lado del portalateral no hay subunidad.").format(nombre=nombre)
            )
    return plan


def _sin_laterales(cfg: "ConfigPortalateral", cl: ConfigLateral, sector) -> str:
    if sector is None:
        return (
            tr("El largo de lateral indicado ({cfg_largo_lateral:.1f} m) no admite ningún emisor con separación {cl_separacion:.2f} m.").format(cfg_largo_lateral=cfg.largo_lateral, cl_separacion=cl.separacion)
        )
    return (
        tr("Ninguna salida del portalateral alcanza a poner un emisor dentro de la subunidad «{sector_nombre_or_s}». Compruebe que el trazo esté sobre la subunidad, que el retiro ({cfg_retiro_borde:.1f} m) no se coma el ancho disponible y que la separación entre emisores ({cl_separacion:.2f} m) quepa en él.").format(sector_nombre_or_s=sector.nombre or 's/n', cfg_retiro_borde=cfg.retiro_borde, cl_separacion=cl.separacion)
    )


def corte_al_centro(polilinea: Sequence[geo.Punto], cfg: ConfigPortalateral) -> Optional[float]:
    """Dónde partir el trazo para el hidrante al centro, o None si no cabe.

    No en la mitad exacta sino en el múltiplo de la separación entre líneas más
    cercano a ella: así el corte cae entre dos líneas de cultivo y las salidas
    de las dos ramas siguen en la misma rejilla que tendría el trazo entero.
    """
    largo = geo.longitud(polilinea)
    sep = max(1e-6, float(cfg.separacion_laterales or 0.0))
    if largo < 2 * sep:
        return None
    s = sep * round(largo / 2.0 / sep)
    return min(max(s, sep), largo - sep)


def punto_del_hidrante(polilinea: Sequence[geo.Punto], cfg: ConfigPortalateral):
    """Dónde va el hidrante según `cfg.hidrante`: para buscar si toca la red."""
    if not polilinea:
        return None
    modo = getattr(cfg, "hidrante", HIDRANTE_INICIO)
    if modo == HIDRANTE_FINAL:
        return tuple(polilinea[-1])
    if modo == HIDRANTE_CENTRO:
        s = corte_al_centro(polilinea, cfg)
        if s is not None:
            return geo.interpolar(polilinea, s)
    return tuple(polilinea[0])


_LADO_OPUESTO = {"izq": "der", "der": "izq"}


@dataclass
class VistaPortalateral:
    """Lo que saldría de un trazo de portalateral, sin escribir nada (0.140.0).

    Para la vista previa mientras se dibuja: los laterales (segmentos de la
    salida a su extremo), dónde cae el hidrante y cuántas salidas hay.
    """

    laterales: List[Tuple[geo.Punto, geo.Punto]] = field(default_factory=list)
    hidrante: Optional[geo.Punto] = None
    salidas: int = 0


def vista_portalateral(polilinea: Sequence[geo.Punto], cfg: ConfigPortalateral) -> VistaPortalateral:
    """Los laterales que generaría `generar_portalateral` con este trazo.

    Sigue los mismos pasos: el hidrante al inicio, al final o al centro (dos
    ramas), el recorte del trazo a la subunidad, las salidas por línea de
    cultivo y el largo de cada lateral medido contra el lindero. No dimensiona
    ni crea nodos, así que se puede llamar a cada movimiento del ratón.
    """
    vista = VistaPortalateral()
    puntos = [tuple(p) for p in polilinea]
    if len(puntos) < 2 or geo.longitud(puntos) <= 0:
        return vista
    modo = getattr(cfg, "hidrante", HIDRANTE_INICIO)
    opuesto = replace(cfg, lados=_LADO_OPUESTO.get(cfg.lados, cfg.lados))
    ramas: List[Tuple[List[geo.Punto], ConfigPortalateral]] = [(puntos, cfg)]
    if modo == HIDRANTE_FINAL:
        ramas = [(list(reversed(puntos)), opuesto)]
    elif modo == HIDRANTE_CENTRO:
        s = corte_al_centro(puntos, cfg)
        if s is not None:
            antes, despues = geo.partir_en(puntos, s)
            ramas = [(list(reversed(antes)), opuesto), (list(despues), cfg)]
    vista.hidrante = tuple(ramas[0][0][0])
    cl = cfg.config_lateral
    por_linea = max(1, int(getattr(cfg, "laterales_por_linea", 1) or 1))
    for i, (rama, c) in enumerate(ramas):
        sector = c.sector
        if sector is not None and c.recortar_al_sector:
            recortada = geo.recortar_al_poligono(rama, sector, 0.0)
            if len(recortada) >= 2:
                rama = recortada
        if i == 0:
            vista.hidrante = tuple(rama[0])       # el trazo recortado arranca en el hidrante
        if len(rama) < 2 or geo.longitud(rama) <= 0:
            continue
        salidas = geo.salidas_por_linea(rama, c.separacion_laterales, por_linea,
                                        c.entre_laterales)
        if not salidas or cl is None or not c.generar_laterales:
            vista.salidas += len(salidas)
            continue
        lados = ["izq", "der"] if c.lados in ("ambos", "auto") else [c.lados]
        plan = _planificar_laterales(salidas, rama, lados, c, cl, sector)
        for (s, pt), largos in zip(salidas, plan.largos):
            if not largos:
                continue
            vista.salidas += 1
            direccion = geo.direccion_en(rama, s)
            for lado, largo in largos.items():
                vista.laterales.append((tuple(pt), geo.perpendicular(pt, direccion, largo, lado)))
    return vista


def generar_portalateral(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    polilinea: Sequence[geo.Punto],
    cfg: ConfigPortalateral,
    catalogo: CatalogoTuberias,
    parametros: ParametrosProyecto,
    muestreador_dem=None,
    nodo_cabecera: Optional[str] = None,
) -> ResultadoGeneracion:
    """El portalateral con su hidrante al inicio, al final o al centro del trazo.

    Al final, es el mismo portalateral dibujado al revés (y con los lados
    «izquierda» y «derecha» cambiados, que se miden en el sentido del dibujo).
    Al centro, dos ramas que salen del mismo hidrante, cada una dimensionada
    con su caudal: con la misma pérdida admisible, cada rama lleva la mitad del
    agua y el portalateral sale más fino que alimentado por un extremo.
    `nodo_cabecera` es el nodo de la red que ya está donde va el hidrante.
    """
    modo = getattr(cfg, "hidrante", HIDRANTE_INICIO)
    puntos = [tuple(p) for p in polilinea]
    if modo == HIDRANTE_FINAL and len(puntos) >= 2:
        invertido = replace(cfg, lados=_LADO_OPUESTO.get(cfg.lados, cfg.lados))
        res = _generar_un_portalateral(capa_nodos, capa_tramos, list(reversed(puntos)),
                                       invertido, catalogo, parametros, muestreador_dem,
                                       nodo_cabecera)
        res.mensajes.insert(0, tr("Hidrante al final del trazo."))
        return res
    if modo == HIDRANTE_CENTRO and len(puntos) >= 2:
        s = corte_al_centro(puntos, cfg)
        if s is None:
            res = _generar_un_portalateral(capa_nodos, capa_tramos, puntos, cfg, catalogo,
                                           parametros, muestreador_dem, nodo_cabecera)
            res.mensajes.insert(0, tr("El trazo es muy corto para dos ramas: hidrante al inicio."))
            return res
        antes, despues = geo.partir_en(puntos, s)
        rama_a = list(reversed(antes))
        cfg_a = replace(cfg, lados=_LADO_OPUESTO.get(cfg.lados, cfg.lados))
        res = ResultadoGeneracion()
        a = _generar_un_portalateral(capa_nodos, capa_tramos, rama_a, cfg_a, catalogo,
                                     parametros, muestreador_dem, nodo_cabecera)
        if not a.ids_tramos:
            a.mensajes.insert(0, tr("Hidrante al centro: la primera rama no se pudo generar."))
            return a
        cabecera = nodo_cabecera or a.ids_nodos[0]
        b = _generar_un_portalateral(capa_nodos, capa_tramos, despues, cfg, catalogo,
                                     parametros, muestreador_dem, cabecera)
        for parcial in (a, b):
            res.nodos_creados += parcial.nodos_creados
            res.tramos_creados += parcial.tramos_creados
            res.ids_nodos += parcial.ids_nodos
            res.ids_tramos += parcial.ids_tramos
            if parcial.informe_dimensionado is not None:
                res.informes.append(parcial.informe_dimensionado)
        res.informe_dimensionado = a.informe_dimensionado
        res.mensajes.append(
            tr("Hidrante al centro ({cabecera}): dos ramas de {geo_longitud_rama:.1f} m y {geo_longitud_despu:.1f} m, cada una dimensionada con su caudal.").format(cabecera=cabecera, geo_longitud_rama=geo.longitud(rama_a), geo_longitud_despu=geo.longitud(despues)))
        res.mensajes += [tr("Rama 1: {m}").format(m=m) for m in a.mensajes]
        res.mensajes += [tr("Rama 2: {m}").format(m=m) for m in b.mensajes]
        return res
    return _generar_un_portalateral(capa_nodos, capa_tramos, puntos, cfg, catalogo,
                                    parametros, muestreador_dem, nodo_cabecera)


def _generar_un_portalateral(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    polilinea: Sequence[geo.Punto],
    cfg: ConfigPortalateral,
    catalogo: CatalogoTuberias,
    parametros: ParametrosProyecto,
    muestreador_dem=None,
    nodo_cabecera: Optional[str] = None,
) -> ResultadoGeneracion:
    """Crea el portalateral, sus salidas y (opcionalmente) sus laterales.

    Con `nodo_cabecera` (el id de un nodo de la red que ya está en el primer
    punto del trazo) el portalateral cuelga de ese nodo en vez de crear su
    propio hidrante de cabecera: así queda conectado a la tubería sobre la que
    se empezó a dibujar.

    Si `cfg.telescopico`, dimensiona los tramos por programación dinámica bajo
    el presupuesto de carga admisible; si no, busca el menor diámetro único que
    cumpla en todo el recorrido.
    """
    res = ResultadoGeneracion()
    esc = _Escritor(capa_nodos, capa_tramos)

    sector = cfg.sector if (cfg.sector is not None and cfg.sector.valido()) else None

    inicio_dibujado = polilinea[0] if polilinea else None
    if sector is not None and cfg.recortar_al_sector:
        largo_original = geo.longitud(polilinea)
        recortada = geo.recortar_al_poligono(polilinea, sector, 0.0)
        if len(recortada) < 2:
            res.mensajes.append(
                tr("El trazo del portalateral no arranca dentro de la subunidad «{sector_nombre_or_s}»: se dejó tal cual se dibujó.").format(sector_nombre_or_s=sector.nombre or 's/n')
            )
        elif largo_original - geo.longitud(recortada) > 0.05:
            res.mensajes.append(
                tr("Portalateral recortado a la subunidad «{sector_nombre_or_s}»: {geo_longitud_recor:.1f} m de los {largo_original:.1f} m dibujados.").format(sector_nombre_or_s=sector.nombre or 's/n', geo_longitud_recor=geo.longitud(recortada), largo_original=largo_original)
            )
            polilinea = recortada

    largo = geo.longitud(polilinea)
    if largo <= 0:
        res.mensajes.append(tr("La línea dibujada no tiene longitud."))
        return res

    por_linea = max(1, int(getattr(cfg, "laterales_por_linea", 1) or 1))
    if por_linea > 1 and cfg.entre_laterales * (por_linea - 1) >= cfg.separacion_laterales:
        res.mensajes.append(
            tr("{por_linea} laterales a {cfg_entre_laterale:g} m ocupan {cfg_entre_laterale2:g} m y las líneas de cultivo van cada {cfg_separacion_lat:g} m: los laterales de dos líneas se juntarían. Baje la separación entre laterales de una línea.").format(por_linea=por_linea, cfg_entre_laterale=cfg.entre_laterales, cfg_entre_laterale2=cfg.entre_laterales * (por_linea - 1), cfg_separacion_lat=cfg.separacion_laterales)
        )
        return res
    salidas = geo.salidas_por_linea(
        polilinea, cfg.separacion_laterales, por_linea, cfg.entre_laterales
    )
    if por_linea > 1 and salidas:
        res.mensajes.append(
            tr("{por_linea} laterales por línea de cultivo, a {cfg_entre_laterale:g} m entre sí: {len_salidas} salidas en el portalateral.").format(por_linea=por_linea, cfg_entre_laterale=cfg.entre_laterales, len_salidas=len(salidas))
        )
    if not salidas:
        res.mensajes.append(
            tr("No cabe ninguna salida: portalateral de {largo:.1f} m con separación {cfg_separacion_lat:.1f} m.").format(largo=largo, cfg_separacion_lat=cfg.separacion_laterales)
        )
        return res

    cl = cfg.config_lateral
    if cl is None:
        res.mensajes.append(tr("Falta la configuración del lateral."))
        return res

    lados_pedidos = (
        ["izq", "der"] if cfg.lados in ("ambos", "auto") else [cfg.lados]
    )
    if cfg.lados == "auto" and sector is None:
        res.mensajes.append(
            tr("Sin subunidad no se puede decidir el lado automáticamente: se generan "
            "laterales a ambos lados.")
        )

    # --- largo útil de cada lateral ----------------------------------------
    # Sin subunidad todos miden lo mismo. Con ella, cada salida se mide contra el
    # lindero: es lo que hace que una parcela irregular salga bien a la primera.
    plan = _planificar_laterales(salidas, polilinea, lados_pedidos, cfg, cl, sector)
    res.mensajes.extend(plan.mensajes)

    utiles = [i for i in range(len(salidas)) if plan.caudal[i] > 0]
    if not utiles:
        res.mensajes.append(_sin_laterales(cfg, cl, sector))
        return res
    omitidas = len(salidas) - len(utiles)
    if omitidas:
        res.mensajes.append(
            tr("{omitidas} salida(s) del portalateral no alimentaban ningún lateral dentro de la subunidad: se omitieron.").format(omitidas=omitidas)
        )
    largos_salida = [plan.largos[i] for i in utiles]
    q_salida = [plan.caudal[i] for i in utiles]
    salidas = [salidas[i] for i in utiles]

    # --- caudales acumulados: de aguas abajo hacia la cabecera --------------
    n_salidas = len(salidas)
    caudal_acumulado: List[float] = []
    for i in range(n_salidas):
        # el tramo i alimenta a las salidas i..n-1
        caudal_acumulado.append(sum(q_salida[i:]))

    # --- diámetro del lateral: uno solo para toda la subunidad --------------
    # Con laterales de largos distintos, dimensionar cada uno por su cuenta
    # daría un mosaico de diámetros imposible de comprar. Se dimensiona el más
    # largo —el caso desfavorable— y ese diámetro se usa en todos.
    cl_efectiva = replace(cl, sector=None)
    if cl.tuberia is None and cfg.generar_laterales:
        n_peor = geo.n_puntos_espaciados(plan.largo_max, cl.separacion, cl.primero_a_mitad)
        informe_lat = dimensionar_lateral(
            cl.emisor,
            n_peor,
            cl.separacion,
            catalogo,
            pendiente_pct=plan.pendiente_peor(muestreador_dem),
            parametros=parametros,
            material=cl.material,
            conexion=cl.conexion,
            pn_bar=cl.pn_bar,
        )
        res.mensajes.extend(informe_lat.mensajes)
        if informe_lat.tuberia is None:
            res.mensajes.insert(0, tr("No se pudo asignar diámetro a los laterales."))
            return res
        cl_efectiva = replace(cl_efectiva, tuberia=informe_lat.tuberia)
        res.mensajes.append(
            tr("Laterales: {informe_lat_tuberi}, dimensionado sobre el más largo ({plan_largo_max:.1f} m, {n_peor} emisores): hf = {informe_lat_hf:.2f} m, Δp = {informe_lat_dh_tot:.2f} m de {informe_lat_dh_adm:.2f} m admisibles.").format(informe_lat_tuberi=informe_lat.tuberia.etiqueta(), plan_largo_max=plan.largo_max, n_peor=n_peor, informe_lat_hf=informe_lat.hf, informe_lat_dh_tot=informe_lat.dh_total, informe_lat_dh_adm=informe_lat.dh_admisible)
        )

    # --- segmentos del portalateral ---------------------------------------
    segmentos: List[SegmentoPortalateral] = []
    puntos_tramo: List[List[geo.Punto]] = []
    s_prev = 0.0
    pt_prev = polilinea[0]
    for i, (s, pt) in enumerate(salidas):
        dz = 0.0
        if muestreador_dem is not None:
            z0 = muestreador_dem.cota(QgsPointXY(*pt_prev))
            z1 = muestreador_dem.cota(QgsPointXY(*pt))
            if z0 is not None and z1 is not None:
                dz = z1 - z0
        segmentos.append(
            SegmentoPortalateral(
                id=f"seg{i + 1}",
                longitud=s - s_prev,
                caudal_m3s=caudal_acumulado[i],
                dz=dz,
            )
        )
        puntos_tramo.append([pt_prev, pt])
        s_prev, pt_prev = s, pt

    # --- carga admisible ---------------------------------------------------
    dh_adm = cfg.dh_admisible
    if dh_adm is None:
        dh_total_subunidad = presion_admisible_20pct(
            cl.emisor.p_nom_mca,
            cl.emisor.exponente_local(),
            parametros.tolerancia_caudal,
            cl.emisor.p_min_mca,
            cl.emisor.p_max_mca,
        )
        # lo que no es del lateral es del portalateral (55 / 45 por defecto)
        parte = 1.0 - min(0.95, max(0.05, getattr(parametros, "reparto_lateral", 0.55) or 0.55))
        dh_adm = parte * dh_total_subunidad
        res.mensajes.append(
            tr("Carga admisible del portalateral no indicada: se usó el {parte:.0%} de la variación admisible de la subunidad ({dh_adm:.2f} m).").format(parte=parte, dh_adm=dh_adm)
        )

    # --- dimensionamiento --------------------------------------------------
    informe = dimensionar_portalateral(
        segmentos,
        catalogo,
        dh_adm,
        parametros=parametros,
        material=cfg.material,
        telescopico=cfg.telescopico,
        max_diametros=cfg.max_diametros,
        pn_bar=cfg.pn_bar,
    )
    res.informe_dimensionado = informe
    res.mensajes.extend(informe.mensajes)

    if not informe.ok:
        if cfg.tuberia_unica is None:
            res.mensajes.insert(0, tr("No se pudo dimensionar el portalateral."))
            return res
        asignacion = [(s, cfg.tuberia_unica) for s in segmentos]
    else:
        asignacion = informe.asignacion
        res.mensajes.insert(
            0,
            tr("Portalateral de {largo:.1f} m, {n_salidas} salidas, {informe_n_diametro} diámetro(s): hf = {informe_hf_total:.2f} m, Δp = {informe_dh_total:.2f} m de {dh_adm:.2f} m admisibles.").format(largo=largo, n_salidas=n_salidas, informe_n_diametro=informe.n_diametros, informe_hf_total=informe.hf_total, informe_dh_total=informe.dh_total, dh_adm=dh_adm),
        )

    # --- crear nodo de cabecera -------------------------------------------
    p0 = polilinea[0]
    if nodo_cabecera and inicio_dibujado is not None and geo.distancia(p0, inicio_dibujado) > 0.05:
        res.mensajes.append(
            tr("El portalateral se recortó a la subunidad y ya no arranca sobre el nodo {nodo_cabecera}: se le puso su propia cabecera, sin conectar.").format(nodo_cabecera=nodo_cabecera)
        )
        nodo_cabecera = None
    if nodo_cabecera:
        nodo_cab = nodo_cabecera
        res.mensajes.append(tr("Portalateral conectado a la red en el nodo {nodo_cab}.").format(nodo_cab=nodo_cab))
    else:
        nodo_cab = esc.id_nodo(cfg.prefijo_nodo + "0")
        esc.add_nodo(
            nodo_cab,
            p0,
            tipo=TipoNodo.HIDRANTE.value,
            cota=_cota(muestreador_dem, p0),
            subunidad=cfg.subunidad,
            etiqueta="cabecera de portalateral",
        )
        res.ids_nodos.append(nodo_cab)

    anterior_id = nodo_cab
    for i, (seg, tub) in enumerate(asignacion):
        pts = puntos_tramo[i]
        pt = pts[-1]
        nid = esc.id_nodo(cfg.prefijo_nodo)
        esc.add_nodo(
            nid,
            pt,
            tipo=TipoNodo.UNION.value,
            cota=_cota(muestreador_dem, pt),
            subunidad=cfg.subunidad,
            etiqueta=f"salida {i + 1}",
        )
        res.ids_nodos.append(nid)

        tid = esc.id_tramo(cfg.prefijo_tramo)
        esc.add_tramo(
            tid,
            pts,
            tub,
            tipo=TipoTramo.PORTALATERAL.value,
            nodo_ini=anterior_id,
            nodo_fin=nid,
            subunidad=cfg.subunidad,
            etiqueta=f"{seg.caudal_m3s * 1000:.2f} L/s",
        )
        res.ids_tramos.append(tid)
        anterior_id = nid

        # --- laterales colgados de esta salida ----------------------------
        if cfg.generar_laterales:
            direccion = geo.direccion_en(polilinea, salidas[i][0])
            for lado, largo_lat in sorted(largos_salida[i].items()):
                extremo = geo.perpendicular(pt, direccion, largo_lat, lado)
                sub = generar_lateral(
                    capa_nodos,
                    capa_tramos,
                    [pt, extremo],
                    cl_efectiva,
                    catalogo,
                    parametros,
                    muestreador_dem=muestreador_dem,
                    nodo_inicio=nid,
                    escritor=esc,
                    confirmar=False,
                )
                res.ids_nodos.extend(sub.ids_nodos)
                res.ids_tramos.extend(sub.ids_tramos)
                if sub.mensajes and not sub.ids_tramos:
                    res.mensajes.extend(sub.mensajes)

    n, t = esc.confirmar()
    res.nodos_creados, res.tramos_creados = n, t
    res.mensajes.append(f"Se crearon {n} nodos y {t} tramos.")
    return res


# ---------------------------------------------------------------------------
# Utilidad: dimensionar una línea ya dibujada
# ---------------------------------------------------------------------------


def asignar_diametro_por_velocidad(
    capa_tramos: QgsVectorLayer,
    ids: Sequence[str],
    q_m3s: float,
    catalogo: CatalogoTuberias,
    v_max: float,
    material: Optional[str] = None,
) -> Optional[Tuberia]:
    """Asigna a los tramos indicados el menor diámetro que cumple v <= v_max."""
    tub = por_velocidad(q_m3s, catalogo, v_max, material)
    if tub is None:
        return None
    campos = capa_tramos.fields()
    idx = {
        k: campos.indexOf(k)
        for k in ("material", "clase", "nominal", "di_mm", "c_hw", "rug_mm", "costo_m")
    }
    objetivo = set(ids)
    cambios = {}
    for f in capa_tramos.getFeatures():
        if str(f["id"]) not in objetivo:
            continue
        cambios[f.id()] = {
            idx["material"]: tub.material,
            idx["clase"]: tub.clase,
            idx["nominal"]: tub.nominal,
            idx["di_mm"]: tub.di_mm,
            idx["c_hw"]: tub.c_hw,
            idx["rug_mm"]: tub.rug_mm,
            idx["costo_m"]: tub.costo,
        }
    if cambios:
        escritura(capa_tramos).changeAttributeValues(cambios)
        capa_tramos.triggerRepaint()
    return tub


# ---------------------------------------------------------------------------
# Tubería de conducción
# ---------------------------------------------------------------------------


@dataclass
class ConfigTuberia:
    tipo: TipoTramo = TipoTramo.MATRIZ
    material: str = "PVC"
    pn_bar: Optional[float] = None
    tuberia: Optional[Tuberia] = None      # None -> se asigna al predimensionar
    subunidad: str = ""
    prefijo_tramo: str = "C"
    #: Metros por vértice al dibujar. 0 = a pulso, la medida la pone el ratón.
    longitud_fija: float = 0.0


@dataclass
class ConfigBomba:
    curva: Optional[object] = None          # core.bomba.CurvaBomba
    velocidad: float = 1.0
    eficiencia: float = 0.0                 # 0 -> se usa la global del proyecto
    nombre: str = ""
    profundidad_nivel: float = 0.0          # m bajo el terreno, en el nodo de succión
    subunidad: str = ""
    prefijo_nodo: str = "W"
    prefijo_tramo: str = "BB"


def generar_bomba(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    polilinea: Sequence[geo.Punto],
    cfg: ConfigBomba,
    muestreador_dem=None,
    tolerancia: float = 0.05,
) -> ResultadoGeneracion:
    """Crea la bomba: nodo de succión, nodo de impulsión y el tramo entre ambos.

    Una bomba es un **tramo** en EPANET, no un nodo: va del punto del que aspira
    —el pozo, la cisterna o el reservorio, de carga fija— al punto del que
    arranca la red. Por eso se dibuja con dos clics.

    El primer extremo se engancha al nodo que ya exista ahí; si no hay ninguno,
    se crea un nodo de bombeo cuya carga fija es el nivel dinámico del agua.
    """
    res = ResultadoGeneracion()
    if len(polilinea) < 2:
        res.mensajes.append(tr("La bomba se dibuja con dos clics: succión e impulsión."))
        return res
    if cfg.curva is None or cfg.curva.vacia:
        res.mensajes.append(
            tr("Defina primero la curva de la bomba en la pestaña Dibujo → Bomba.")
        )
        return res
    problemas = cfg.curva.problemas()
    if problemas:
        res.mensajes.extend(problemas)
        return res

    p_ini, p_fin = polilinea[0], polilinea[-1]
    buscador = BuscadorNodos(capa_nodos, tolerancia)
    n_ini = buscador.buscar(QgsPointXY(*p_ini))
    creado_succion = n_ini is None
    if creado_succion:
        cota = _cota(muestreador_dem, p_ini)
        n_ini = buscador.crear(
            QgsPointXY(*p_ini),
            cota=cota,
            subunidad=cfg.subunidad,
            tipo=TipoNodo.BOMBEO.value,
            # el nivel dinámico es lo que empuja: la cota del terreno menos la
            # profundidad a la que está el agua cuando la bomba trabaja
            carga_fija=round(cota - max(0.0, cfg.profundidad_nivel), 3),
            etiqueta="succión de la bomba",
        )

    n_fin = buscador.buscar(QgsPointXY(*p_fin))
    creado_impulsion = n_fin is None
    if creado_impulsion:
        n_fin = buscador.crear(
            QgsPointXY(*p_fin), cota=_cota(muestreador_dem, p_fin), subunidad=cfg.subunidad
        )

    if not n_ini or not n_fin:
        res.mensajes.append(tr("No se pudieron resolver los extremos de la bomba."))
        return res
    if n_ini == n_fin:
        res.mensajes.append(tr("Los dos clics cayeron en el mismo nodo: la bomba no se creó."))
        return res

    esc = _Escritor(capa_nodos, capa_tramos)
    tid = esc.id_tramo(cfg.prefijo_tramo)
    esc.add_tramo(
        tid,
        polilinea,
        None,
        tipo=TipoTramo.BOMBA.value,
        nodo_ini=n_ini,
        nodo_fin=n_fin,
        subunidad=cfg.subunidad,
        etiqueta=cfg.nombre or "bomba",
        curva=cfg.curva.a_texto(),
        vel_bomba=round(cfg.velocidad, 3),
        efic_bomba=round(cfg.eficiencia, 3),
    )
    _n, t = esc.confirmar()
    res.ids_tramos.append(tid)
    res.tramos_creados = t
    res.nodos_creados = buscador.creados

    curva = cfg.curva
    res.mensajes.append(
        tr("Bomba {tid}: {n_ini} → {n_fin}. Cierre {curva_carga_0_0_cf:.1f} m, caudal máximo {curva_q_max_cfg_ve:.2f} L/s.").format(tid=tid, n_ini=n_ini, n_fin=n_fin, curva_carga_0_0_cf=curva.carga(0.0, cfg.velocidad), curva_q_max_cfg_ve=curva.q_max() * cfg.velocidad * 1000)
        + (tr(" Se creó el nodo de succión {n_ini}.").format(n_ini=n_ini) if creado_succion else "")
        + (tr(" Se creó el nodo de impulsión {n_fin}.").format(n_fin=n_fin) if creado_impulsion else "")
    )
    if creado_succion and cfg.profundidad_nivel <= 0:
        res.mensajes.append(
            tr("El nodo {n_ini} quedó con el nivel del agua a ras del terreno. Si es un pozo, ponga la profundidad del nivel dinámico antes de dibujar, o edite su campo «carga_fija».").format(n_ini=n_ini)
        )
    return res


@dataclass
class ConfigValvula:
    """Lo que hace falta para dibujar una válvula."""

    tipo_valvula: Optional[object] = None    # core.red.TipoValvula
    consigna: float = 0.0
    diametro_mm: float = 0.0
    k_local: float = 0.0
    #: «x,y; x,y; …» — en la GPV (caudal L/s, pérdida m); en la PCV (% de
    #: apertura, coeficiente K)
    curva: str = ""
    nombre: str = ""
    subunidad: str = ""
    prefijo_tramo: str = "VA"


def generar_valvula(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    polilinea: Sequence[geo.Punto],
    cfg: ConfigValvula,
    muestreador_dem=None,
    tolerancia: float = 0.05,
) -> ResultadoGeneracion:
    """Crea la válvula como tramo entre dos nodos, que es lo que es en EPANET.

    Se dibuja con dos clics, igual que la bomba: una válvula no está *en* un
    punto sino *entre* dos, y lo que hace es imponer una condición del uno al
    otro. Los extremos se enganchan a los nodos que ya existan; si no hay
    ninguno, se crean como unión.
    """
    res = ResultadoGeneracion()
    if len(polilinea) < 2:
        res.mensajes.append(tr("La válvula se dibuja con dos clics: aguas arriba y abajo."))
        return res
    if cfg.tipo_valvula is None:
        res.mensajes.append(
            tr("Elija el tipo de válvula (PRV, PSV, PBV, FCV, TCV, GPV o PCV) antes de "
            "dibujarla.")
        )
        return res

    p_ini, p_fin = polilinea[0], polilinea[-1]
    buscador = BuscadorNodos(capa_nodos, tolerancia)
    n_ini = buscador.buscar(QgsPointXY(*p_ini))
    if n_ini is None:
        n_ini = buscador.crear(
            QgsPointXY(*p_ini), cota=_cota(muestreador_dem, p_ini), subunidad=cfg.subunidad
        )
    n_fin = buscador.buscar(QgsPointXY(*p_fin))
    if n_fin is None:
        n_fin = buscador.crear(
            QgsPointXY(*p_fin), cota=_cota(muestreador_dem, p_fin), subunidad=cfg.subunidad
        )
    if not n_ini or not n_fin:
        res.mensajes.append(tr("No se pudieron resolver los extremos de la válvula."))
        return res
    if n_ini == n_fin:
        res.mensajes.append(
            tr("Los dos clics cayeron en el mismo nodo: la válvula no se creó.")
        )
        return res

    esc = _Escritor(capa_nodos, capa_tramos)
    tid = esc.id_tramo(cfg.prefijo_tramo)
    esc.add_tramo(
        tid,
        polilinea,
        None,
        tipo=TipoTramo.VALVULA.value,
        nodo_ini=n_ini,
        nodo_fin=n_fin,
        subunidad=cfg.subunidad,
        etiqueta=cfg.nombre or "válvula",
        valvula=getattr(cfg.tipo_valvula, "value", str(cfg.tipo_valvula)),
        consigna=round(float(cfg.consigna), 4),
        diam_val=round(float(cfg.diametro_mm), 2),
        curva_val=(cfg.curva or "").strip(),
        k_local=round(float(cfg.k_local), 3),
    )
    _n, t = esc.confirmar()
    res.ids_tramos.append(tid)
    res.tramos_creados = t
    res.nodos_creados = buscador.creados
    tipo = cfg.tipo_valvula
    res.mensajes.append(
        tr("Válvula {tid}: {n_ini} → {n_fin}. {getattr_tipo_etiqu}, consigna {cfg_consigna:g} {getattr_tipo_unida}.").format(tid=tid, n_ini=n_ini, n_fin=n_fin, getattr_tipo_etiqu=getattr(tipo, 'etiqueta', tipo), cfg_consigna=cfg.consigna, getattr_tipo_unida=getattr(tipo, 'unidad_consigna', ''))
    )
    return res


def generar_tuberia(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    polilinea: Sequence[geo.Punto],
    cfg: ConfigTuberia,
    muestreador_dem=None,
    tolerancia: float = 0.05,
) -> ResultadoGeneracion:
    """Crea un tramo de conducción entre dos nodos.

    Es la pieza que une la fuente con la red: matriz, secundaria o impulsión.
    Los extremos se enganchan al nodo que ya exista en ese punto; si no hay
    ninguno, se crea un nodo de unión. Los vértices intermedios son solo
    geometría (el trazado real de la zanja), no nodos de cálculo.
    """
    res = ResultadoGeneracion()
    if len(polilinea) < 2:
        res.mensajes.append(tr("La tubería necesita al menos dos puntos."))
        return res

    largo = geo.longitud(polilinea)
    if largo <= 0:
        res.mensajes.append(tr("La línea dibujada no tiene longitud."))
        return res

    buscador = BuscadorNodos(capa_nodos, tolerancia)
    p_ini, p_fin = polilinea[0], polilinea[-1]

    existente_ini = buscador.buscar(QgsPointXY(*p_ini))
    existente_fin = buscador.buscar(QgsPointXY(*p_fin))

    n_ini = existente_ini or buscador.crear(
        QgsPointXY(*p_ini), cota=_cota(muestreador_dem, p_ini), subunidad=cfg.subunidad
    )
    n_fin = existente_fin or buscador.crear(
        QgsPointXY(*p_fin), cota=_cota(muestreador_dem, p_fin), subunidad=cfg.subunidad
    )
    if not n_ini or not n_fin:
        res.mensajes.append(tr("No se pudieron resolver los extremos de la tubería."))
        return res
    if n_ini == n_fin:
        res.mensajes.append(tr("Los dos extremos caen en el mismo nodo: la tubería no se creó."))
        return res

    esc = _Escritor(capa_nodos, capa_tramos)
    tid = esc.id_tramo(cfg.prefijo_tramo)
    esc.add_tramo(
        tid,
        polilinea,
        cfg.tuberia,
        tipo=cfg.tipo.value,
        nodo_ini=n_ini,
        nodo_fin=n_fin,
        subunidad=cfg.subunidad,
    )
    _n, t = esc.confirmar()
    res.ids_tramos.append(tid)
    res.tramos_creados = t
    res.nodos_creados = buscador.creados

    detalle = []
    if existente_ini is None:
        detalle.append(tr("se creó el nodo {n_ini} en el inicio").format(n_ini=n_ini))
    if existente_fin is None:
        detalle.append(tr("se creó el nodo {n_fin} en el final").format(n_fin=n_fin))
    res.mensajes.append(
        f"{cfg.tipo.value.capitalize()} {tid}: {n_ini} → {n_fin}, {largo:.1f} m"
        + (f" ({'; '.join(detalle)})" if detalle else "")
    )
    if cfg.tuberia is None:
        res.mensajes.append(
            tr("Sin diámetro asignado: use «Predimensionar por velocidad» en la "
            "pestaña Análisis para calcularlo con el caudal que le corresponde.")
        )
    return res
