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
from ..core.hidraulica import presion_admisible_20pct
from ..core.red import ParametrosProyecto, TipoNodo, TipoTramo
from ..gis.constructor import BuscadorNodos
from ..gis.deshacer import escritura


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


@dataclass
class ResultadoGeneracion:
    nodos_creados: int = 0
    tramos_creados: int = 0
    ids_nodos: List[str] = field(default_factory=list)
    ids_tramos: List[str] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)
    informe_dimensionado: Optional[object] = None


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
                f"El lateral arranca fuera del sector «{cfg.sector.nombre or 's/n'}»: "
                "no se generó. Empiece el trazo dentro del sector o elija «(ninguno)» "
                "en Sector."
            )
            return res
        largo_recortado = geo.longitud(recortada)
        if largo_original - largo_recortado > 0.05:
            res.mensajes.append(
                f"Lateral recortado al sector «{cfg.sector.nombre or 's/n'}»: "
                f"{largo_recortado:.1f} m de los {largo_original:.1f} m dibujados"
                + (f" (retiro de {cfg.retiro_borde:.1f} m)." if cfg.retiro_borde else ".")
            )
        polilinea = recortada

    largo = geo.longitud(polilinea)
    if largo <= 0:
        res.mensajes.append("La línea dibujada no tiene longitud.")
        return res

    posiciones = geo.puntos_espaciados(
        polilinea,
        cfg.separacion,
        primero_a_mitad=cfg.primero_a_mitad,
        margen_final=cfg.margen_final,
    )
    if not posiciones:
        res.mensajes.append(
            f"No cabe ningún emisor: la línea mide {largo:.1f} m y la separación es "
            f"{cfg.separacion:.1f} m."
        )
        return res

    n_emisores = len(posiciones)
    g = max(1, int(cfg.agrupar_cada))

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
                f"Lateral de {n_emisores} emisores ({largo:.1f} m): "
                f"{informe.tuberia.etiqueta()}, hf = {informe.hf:.2f} m, "
                f"Δp = {informe.dh_total:.2f} m de {informe.dh_admisible:.2f} m admisibles.",
            )

    if tuberia is None:
        res.mensajes.append("No se pudo asignar diámetro al lateral.")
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
        esc.add_nodo(
            nid,
            pt,
            tipo=TipoNodo.EMISOR.value,
            emisor=cfg.emisor.nombre,
            q_nom_lh=round(cfg.emisor.q_nom_lh * n_en_grupo, 3),
            p_req=cfg.emisor.p_nom_mca,
            cota=_cota(muestreador_dem, pt),
            subunidad=cfg.subunidad,
            etiqueta=(f"{n_en_grupo} emisores agrupados" if n_en_grupo > 1 else ""),
        )
        res.ids_nodos.append(nid)
        tid = esc.id_tramo(cfg.prefijo_tramo)
        esc.add_tramo(
            tid,
            [anterior_pt, pt],
            tuberia,
            tipo=TipoTramo.LATERAL.value,
            nodo_ini=anterior_id,
            nodo_fin=nid,
            subunidad=cfg.subunidad,
        )
        res.ids_tramos.append(tid)
        anterior_id, anterior_pt = nid, pt
        grupo = []

    for s, pt in posiciones:
        grupo.append((s, pt))
        if len(grupo) >= g:
            volcar_grupo()
    volcar_grupo()

    if g > 1:
        res.mensajes.append(
            f"Emisores agrupados de {g} en {g}: el modelo tiene "
            f"{len(res.ids_nodos)} nodos en lugar de {n_emisores}."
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
    """Largo útil y caudal de cada salida, recortando contra el sector.

    Con `lados="auto"` un lado se descarta cuando no cabe ni un emisor dentro
    del sector: es el caso del portalateral trazado por el lindero, donde los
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
        medidos = [l for d in plan.largos for l in d.values()]
        if medidos and (max(medidos) - min(medidos)) > 0.05:
            plan.mensajes.append(
                f"Laterales ajustados al sector «{sector.nombre or 's/n'}»: entre "
                f"{min(medidos):.1f} y {max(medidos):.1f} m"
                + (f", con {cfg.retiro_borde:.1f} m de retiro." if cfg.retiro_borde else ".")
            )
        elif medidos:
            plan.mensajes.append(
                f"Laterales de {medidos[0]:.1f} m, ajustados al sector "
                f"«{sector.nombre or 's/n'}»."
            )

    if cfg.lados == "auto" and sector is not None:
        vivos = [lado for lado, n in usados.items() if n > 0]
        if len(vivos) == 1:
            nombre = "la izquierda" if vivos[0] == "izq" else "la derecha"
            plan.mensajes.append(
                f"Laterales solo hacia {nombre}: al otro lado del portalateral no "
                "hay sector."
            )
    return plan


def _sin_laterales(cfg: "ConfigPortalateral", cl: ConfigLateral, sector) -> str:
    if sector is None:
        return (
            f"El largo de lateral indicado ({cfg.largo_lateral:.1f} m) no admite "
            f"ningún emisor con separación {cl.separacion:.2f} m."
        )
    return (
        f"Ninguna salida del portalateral alcanza a poner un emisor dentro del "
        f"sector «{sector.nombre or 's/n'}». Compruebe que el trazo esté sobre el "
        f"sector, que el retiro ({cfg.retiro_borde:.1f} m) no se coma el ancho "
        f"disponible y que la separación entre emisores ({cl.separacion:.2f} m) "
        "quepa en él."
    )


def generar_portalateral(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    polilinea: Sequence[geo.Punto],
    cfg: ConfigPortalateral,
    catalogo: CatalogoTuberias,
    parametros: ParametrosProyecto,
    muestreador_dem=None,
) -> ResultadoGeneracion:
    """Crea el portalateral, sus salidas y (opcionalmente) sus laterales.

    Si `cfg.telescopico`, dimensiona los tramos por programación dinámica bajo
    el presupuesto de carga admisible; si no, busca el menor diámetro único que
    cumpla en todo el recorrido.
    """
    res = ResultadoGeneracion()
    esc = _Escritor(capa_nodos, capa_tramos)

    sector = cfg.sector if (cfg.sector is not None and cfg.sector.valido()) else None

    if sector is not None and cfg.recortar_al_sector:
        largo_original = geo.longitud(polilinea)
        recortada = geo.recortar_al_poligono(polilinea, sector, 0.0)
        if len(recortada) < 2:
            res.mensajes.append(
                f"El trazo del portalateral no arranca dentro del sector "
                f"«{sector.nombre or 's/n'}»: se dejó tal cual se dibujó."
            )
        elif largo_original - geo.longitud(recortada) > 0.05:
            res.mensajes.append(
                f"Portalateral recortado al sector «{sector.nombre or 's/n'}»: "
                f"{geo.longitud(recortada):.1f} m de los {largo_original:.1f} m "
                "dibujados."
            )
            polilinea = recortada

    largo = geo.longitud(polilinea)
    if largo <= 0:
        res.mensajes.append("La línea dibujada no tiene longitud.")
        return res

    salidas = geo.puntos_espaciados(
        polilinea, cfg.separacion_laterales, primero_a_mitad=True
    )
    if not salidas:
        res.mensajes.append(
            f"No cabe ninguna salida: portalateral de {largo:.1f} m con separación "
            f"{cfg.separacion_laterales:.1f} m."
        )
        return res

    cl = cfg.config_lateral
    if cl is None:
        res.mensajes.append("Falta la configuración del lateral.")
        return res

    lados_pedidos = (
        ["izq", "der"] if cfg.lados in ("ambos", "auto") else [cfg.lados]
    )
    if cfg.lados == "auto" and sector is None:
        res.mensajes.append(
            "Sin sector no se puede decidir el lado automáticamente: se generan "
            "laterales a ambos lados."
        )

    # --- largo útil de cada lateral ----------------------------------------
    # Sin sector todos miden lo mismo. Con sector, cada salida se mide contra el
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
            f"{omitidas} salida(s) del portalateral no alimentaban ningún lateral "
            "dentro del sector: se omitieron."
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
            res.mensajes.insert(0, "No se pudo asignar diámetro a los laterales.")
            return res
        cl_efectiva = replace(cl_efectiva, tuberia=informe_lat.tuberia)
        res.mensajes.append(
            f"Laterales: {informe_lat.tuberia.etiqueta()}, dimensionado sobre el más "
            f"largo ({plan.largo_max:.1f} m, {n_peor} emisores): "
            f"hf = {informe_lat.hf:.2f} m, Δp = {informe_lat.dh_total:.2f} m de "
            f"{informe_lat.dh_admisible:.2f} m admisibles."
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
            cl.emisor.x,
            parametros.tolerancia_caudal,
            cl.emisor.p_min_mca,
            cl.emisor.p_max_mca,
        )
        # reparto clásico: 55% al lateral, 45% al portalateral
        dh_adm = 0.45 * dh_total_subunidad
        res.mensajes.append(
            f"Carga admisible del portalateral no indicada: se usó el 45% de la "
            f"variación admisible de la subunidad ({dh_adm:.2f} m)."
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
            res.mensajes.insert(0, "No se pudo dimensionar el portalateral.")
            return res
        asignacion = [(s, cfg.tuberia_unica) for s in segmentos]
    else:
        asignacion = informe.asignacion
        res.mensajes.insert(
            0,
            f"Portalateral de {largo:.1f} m, {n_salidas} salidas, "
            f"{informe.n_diametros} diámetro(s): hf = {informe.hf_total:.2f} m, "
            f"Δp = {informe.dh_total:.2f} m de {dh_adm:.2f} m admisibles.",
        )

    # --- crear nodo de cabecera -------------------------------------------
    p0 = polilinea[0]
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
        res.mensajes.append("La bomba se dibuja con dos clics: succión e impulsión.")
        return res
    if cfg.curva is None or cfg.curva.vacia:
        res.mensajes.append(
            "Defina primero la curva de la bomba en la pestaña Dibujo → Bomba."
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
        res.mensajes.append("No se pudieron resolver los extremos de la bomba.")
        return res
    if n_ini == n_fin:
        res.mensajes.append("Los dos clics cayeron en el mismo nodo: la bomba no se creó.")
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
        f"Bomba {tid}: {n_ini} → {n_fin}. Cierre {curva.carga(0.0, cfg.velocidad):.1f} m, "
        f"caudal máximo {curva.q_max() * cfg.velocidad * 1000:.2f} L/s."
        + (f" Se creó el nodo de succión {n_ini}." if creado_succion else "")
        + (f" Se creó el nodo de impulsión {n_fin}." if creado_impulsion else "")
    )
    if creado_succion and cfg.profundidad_nivel <= 0:
        res.mensajes.append(
            f"El nodo {n_ini} quedó con el nivel del agua a ras del terreno. Si es un "
            "pozo, ponga la profundidad del nivel dinámico antes de dibujar, o edite "
            "su campo «carga_fija»."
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
        res.mensajes.append("La válvula se dibuja con dos clics: aguas arriba y abajo.")
        return res
    if cfg.tipo_valvula is None:
        res.mensajes.append(
            "Elija el tipo de válvula (PRV, PSV, PBV, FCV, TCV, GPV o PCV) antes de "
            "dibujarla."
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
        res.mensajes.append("No se pudieron resolver los extremos de la válvula.")
        return res
    if n_ini == n_fin:
        res.mensajes.append(
            "Los dos clics cayeron en el mismo nodo: la válvula no se creó."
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
        f"Válvula {tid}: {n_ini} → {n_fin}. {getattr(tipo, 'etiqueta', tipo)}, "
        f"consigna {cfg.consigna:g} {getattr(tipo, 'unidad_consigna', '')}."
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
        res.mensajes.append("La tubería necesita al menos dos puntos.")
        return res

    largo = geo.longitud(polilinea)
    if largo <= 0:
        res.mensajes.append("La línea dibujada no tiene longitud.")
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
        res.mensajes.append("No se pudieron resolver los extremos de la tubería.")
        return res
    if n_ini == n_fin:
        res.mensajes.append("Los dos extremos caen en el mismo nodo: la tubería no se creó.")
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
        detalle.append(f"se creó el nodo {n_ini} en el inicio")
    if existente_fin is None:
        detalle.append(f"se creó el nodo {n_fin} en el final")
    res.mensajes.append(
        f"{cfg.tipo.value.capitalize()} {tid}: {n_ini} → {n_fin}, {largo:.1f} m"
        + (f" ({'; '.join(detalle)})" if detalle else "")
    )
    if cfg.tuberia is None:
        res.mensajes.append(
            "Sin diámetro asignado: use «Predimensionar por velocidad» en la "
            "pestaña Análisis para calcularlo con el caudal que le corresponde."
        )
    return res
