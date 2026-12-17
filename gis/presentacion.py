"""Las capas del panel Presentación: la red matriz con rótulos, o los turnos por color.

Son capas en memoria dentro del grupo «Presentación». Se hacen a partir de
`red_tramos`, `red_nodos` y la capa de subunidades, sin tocarlas: cerrar la
presentación las borra y deja el proyecto como estaba (también la visibilidad
de las demás capas, si se pidió ocultarlas).

El qué se muestra lo decide `core.presentacion`; aquí se leen las capas, se
escriben los valores del turno elegido y se pinta.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsFillSymbol,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsProject,
    QgsProperty,
    QgsRendererCategory,
    QgsRuleBasedRenderer,
    QgsSingleSymbolRenderer,
    QgsSymbolLayer,
    QgsVectorLayer,
)

from ..compat import vivo  # noqa: F401
from ..core import presentacion as pres
from . import etiquetas as etiquetas_mod
from .capas import PROPIEDAD_PRESENTACION

NOMBRE_GRUPO = "Presentación"
AZUL = "#1d4ed8"

from ..compat import crear_campo

_T_TXT, _T_NUM, _T_INT = "str", "double", "int"


def _campo(nombre, tipo):
    return crear_campo(nombre, tipo)


def _num(v) -> Optional[float]:
    try:
        if v is None:
            return None
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def _txt(f, nombre) -> str:
    try:
        v = f[nombre]
    except (KeyError, IndexError):
        return ""
    if v is None:
        return ""
    s = str(v)
    return "" if s == "NULL" else s


def _val(f, nombre):
    try:
        return _num(f[nombre])
    except (KeyError, IndexError):
        return None


# ---------------------------------------------------------------------------
# lectura de las capas del proyecto
# ---------------------------------------------------------------------------


@dataclass
class Fuente:
    """Lo leído de las capas, con sus geometrías."""

    datos: pres.Datos
    geom_tramo: Dict[str, object] = field(default_factory=dict)
    geom_nodo: Dict[str, object] = field(default_factory=dict)
    nodo: Dict[str, dict] = field(default_factory=dict)
    capa_q: Dict[str, Tuple] = field(default_factory=dict)   # resultados guardados en red_tramos
    sectores: List[Tuple[str, int, object]] = field(default_factory=list)
    epsg: str = "EPSG:32718"


def leer(capa_nodos, capa_tramos, capa_sectores) -> Fuente:
    datos = pres.Datos()
    fuente = Fuente(datos)
    try:
        fuente.epsg = capa_tramos.crs().authid() or fuente.epsg
    except (AttributeError, RuntimeError):
        pass
    for f in capa_tramos.getFeatures():
        tid = _txt(f, "id")
        if not tid:
            continue
        tipo = _txt(f, "tipo")
        datos.tramos[tid] = pres.TramoP(
            tid, tipo, _txt(f, "nodo_ini"), _txt(f, "nodo_fin"), _txt(f, "subunidad"),
            _val(f, "longitud") or 0.0, _txt(f, "nominal"), _val(f, "di_mm") or 0.0)
        if tipo in pres.TIPOS_MATRIZ or tipo in pres.TIPOS_SUBUNIDAD or tipo == "valvula":
            fuente.geom_tramo[tid] = f.geometry()
        if tipo in pres.TIPOS_MATRIZ:
            fuente.capa_q[tid] = (_val(f, "q_ls"), _val(f, "v_ms"), _val(f, "j_mkm"), _val(f, "hf_m"))
    nudos_matriz = set()
    for t in datos.tramos.values():
        if t.tipo in pres.TIPOS_MATRIZ:
            nudos_matriz.update((t.ini, t.fin))
    demanda: Dict[str, float] = {}
    for f in capa_nodos.getFeatures():
        nid = _txt(f, "id")
        tipo = _txt(f, "tipo")
        if tipo in pres.TIPOS_FUENTE:
            datos.fuentes.append(nid)
        if tipo == "emisor":
            sub = _txt(f, "subunidad")
            # q_nom_lh ya es el del nodo: si agrupa n goteros viene escalado
            q = (_val(f, "q_nom_lh") or 0.0) / 3600.0
            if sub:
                demanda[sub] = demanda.get(sub, 0.0) + q
            continue
        if nid in nudos_matriz or tipo in pres.TIPOS_FUENTE:
            fuente.geom_nodo[nid] = f.geometry()
            fuente.nodo[nid] = {"tipo": tipo, "cota": _val(f, "cota"),
                                "presion": _val(f, "presion"), "carga": _val(f, "carga")}
    datos.demanda_ls = demanda
    if capa_sectores is not None:
        nombres = capa_sectores.fields().names()
        for f in capa_sectores.getFeatures():
            nombre = _txt(f, "nombre") if "nombre" in nombres else ""
            ident = _txt(f, "id") if "id" in nombres else ""
            n = pres.numero_turno(f["turno"]) if "turno" in nombres else None
            for clave in {nombre, ident} - {""}:
                if n:
                    datos.turno_de[clave] = n
            fuente.sectores.append((nombre or ident, n or 0, f.geometry()))
    return fuente


# ---------------------------------------------------------------------------
# capas en memoria
# ---------------------------------------------------------------------------


def _memoria(geom: str, nombre: str, epsg: str, campos) -> QgsVectorLayer:
    capa = QgsVectorLayer(f"{geom}?crs={epsg}", nombre, "memory")
    capa.dataProvider().addAttributes([_campo(n, t) for n, t in campos])
    capa.updateFields()
    capa.setCustomProperty(PROPIEDAD_PRESENTACION, True)
    return capa


def _poblar(capa, filas):
    nuevas = []
    for geom, valores in filas:
        f = QgsFeature(capa.fields())
        f.setGeometry(geom)
        for k, v in valores.items():
            f[k] = v
        nuevas.append(f)
    capa.dataProvider().addFeatures(nuevas)
    capa.updateExtents()


CAMPOS_TUBERIA = (("id", _T_TXT), ("tipo", _T_TXT), ("dn", _T_TXT), ("di_mm", _T_NUM),
                  ("longitud", _T_NUM), ("turnos", _T_TXT), ("q_ls", _T_NUM), ("v_ms", _T_NUM),
                  ("j_mkm", _T_NUM), ("hf_m", _T_NUM))
CAMPOS_NUDO = (("id", _T_TXT), ("tipo", _T_TXT), ("turnos", _T_TXT), ("cota", _T_NUM),
               ("presion", _T_NUM), ("carga", _T_NUM))


def _valores_matriz(fuente: Fuente, redes, turno: int):
    """({tramo: ValoresTramo}, {nudo: ValoresNodo}) para el turno (0 = envolvente)."""
    d = fuente.datos
    ids_t = [t.id for t in d.tramos.values() if t.tipo in pres.TIPOS_MATRIZ]
    ids_n = list(fuente.nodo)
    if redes:
        por_t, por_n = {}, {}
        for n, red in redes:
            por_t[n], por_n[n] = pres.valores_de_red(red, ids_t, ids_n)
        if turno:
            vt, vn = por_t.get(turno, {}), por_n.get(turno, {})
        else:
            vt = pres.envolvente_tramos(list(por_t.values()))
            vn = pres.envolvente_nodos(list(por_n.values()))
        for tid in ids_t:
            # la bomba no pierde carga: la da. Su «hf» es la ganancia y no se rotula
            if d.tramos[tid].tipo == "bomba" and tid in vt:
                vt[tid].v_ms = vt[tid].j_mkm = vt[tid].hf_m = None
        return vt, vn
    # sin cálculo por turnos: caudal por demanda y la cota de la capa
    q = pres.caudal_por_demanda(d)
    vt = {}
    for tid in ids_t:
        if turno:
            qq = q.get((tid, turno))
        else:
            vals = [v for (t, _n), v in q.items() if t == tid]
            qq = max(vals) if vals else None
        di = d.tramos[tid].di_mm
        vt[tid] = pres.ValoresTramo(q_ls=qq, v_ms=pres.velocidad(qq, di) if d.tramos[tid].tipo != "bomba" else None)
    vn = {nid: pres.ValoresNodo(cota=v["cota"]) for nid, v in fuente.nodo.items()}
    return vt, vn


def capas_matriz(fuente: Fuente, redes, turno: int, nombre_extra: str = ""):
    d = fuente.datos
    usados = pres.turnos_por_tramo(d)
    todos = set(d.turnos)
    vt, vn = _valores_matriz(fuente, redes, turno)
    tub = _memoria("LineString", "Matriz · tuberías" + nombre_extra, fuente.epsg, CAMPOS_TUBERIA)
    filas = []
    turnos_nudo: Dict[str, set] = {}
    for t in d.tramos.values():
        if t.tipo not in pres.TIPOS_MATRIZ or t.id not in fuente.geom_tramo:
            continue
        # la bomba lleva agua en todos los turnos; un tramo sin turnos (un
        # ramal sin subunidades) solo se ve con «Todos»
        ts = todos if t.tipo == "bomba" else set(usados.get(t.id) or ())
        for nudo in (t.ini, t.fin):
            turnos_nudo.setdefault(nudo, set()).update(ts)
        v = vt.get(t.id) or pres.ValoresTramo()
        filas.append((fuente.geom_tramo[t.id], {
            "id": t.id, "tipo": t.tipo, "dn": t.dn, "di_mm": t.di_mm, "longitud": t.longitud,
            "turnos": pres.texto_turnos(ts), "q_ls": v.q_ls, "v_ms": v.v_ms,
            "j_mkm": v.j_mkm, "hf_m": v.hf_m}))
    _poblar(tub, filas)
    nud = _memoria("Point", "Matriz · nudos" + nombre_extra, fuente.epsg, CAMPOS_NUDO)
    filas = []
    for nid, info in fuente.nodo.items():
        ts = turnos_nudo.get(nid, set())
        if info["tipo"] in pres.TIPOS_FUENTE:
            ts = ts or todos
        v = vn.get(nid) or pres.ValoresNodo(cota=info["cota"])
        filas.append((fuente.geom_nodo[nid], {
            "id": nid, "tipo": info["tipo"], "turnos": pres.texto_turnos(ts),
            "cota": v.cota if v.cota is not None else info["cota"],
            "presion": v.presion, "carga": v.carga}))
    _poblar(nud, filas)
    filtro = pres.filtro_turno(turno)
    tub.setSubsetString(filtro)
    nud.setSubsetString(filtro)
    _estilo_tuberias(tub, [t.di_mm for t in d.tramos.values() if t.tipo in pres.TIPOS_MATRIZ])
    _estilo_nudos(nud)
    return tub, nud


def capas_turnos(fuente: Fuente, con_red: bool = True):
    """(subunidades por color, red de riego por color, matriz gris)."""
    d = fuente.datos
    subs = _memoria("Polygon", "Turnos · subunidades", fuente.epsg,
                    (("nombre", _T_TXT), ("turno", _T_INT)))
    _poblar(subs, [(g, {"nombre": nom, "turno": n}) for nom, n, g in fuente.sectores if n])
    red = None
    if con_red:
        red = _memoria("LineString", "Turnos · red de riego", fuente.epsg,
                       (("id", _T_TXT), ("tipo", _T_TXT), ("subunidad", _T_TXT), ("turno", _T_INT)))
        filas = []
        for t in d.tramos.values():
            if t.tipo not in pres.TIPOS_SUBUNIDAD:
                continue
            n = d.turno_de.get(t.subunidad)
            if not n or t.id not in fuente.geom_tramo:
                continue
            filas.append((fuente.geom_tramo[t.id], {"id": t.id, "tipo": t.tipo,
                                                    "subunidad": t.subunidad, "turno": n}))
        _poblar(red, filas)
    usados = pres.turnos_por_tramo(d)
    todos = set(d.turnos)
    mat = _memoria("LineString", "Turnos · red matriz", fuente.epsg,
                   (("id", _T_TXT), ("tipo", _T_TXT), ("di_mm", _T_NUM), ("turnos", _T_TXT)))
    _poblar(mat, [(fuente.geom_tramo[t.id], {"id": t.id, "tipo": t.tipo, "di_mm": t.di_mm,
                                             "turnos": pres.texto_turnos(usados.get(t.id) or todos)})
                  for t in d.tramos.values()
                  if t.tipo in pres.TIPOS_MATRIZ and t.id in fuente.geom_tramo])
    turnos = d.turnos
    _estilo_categorias(subs, "turno", turnos, "poligono")
    if red is not None:
        _estilo_categorias(red, "turno", turnos, "linea")
    _estilo_matriz_gris(mat, [t.di_mm for t in d.tramos.values() if t.tipo in pres.TIPOS_MATRIZ])
    return subs, red, mat


# ---------------------------------------------------------------------------
# estilos
# ---------------------------------------------------------------------------


def _ancho_por_diametro(simbolo, diametros, minimo=0.45, maximo=1.5):
    ds = [x for x in diametros if x]
    if not ds:
        return
    lo, hi = min(ds), max(ds)
    expr = (f'scale_linear(coalesce("di_mm", {lo}), {lo}, {hi if hi > lo else lo + 1}, '
            f'{minimo}, {maximo})')
    try:
        simbolo.symbolLayer(0).setDataDefinedProperty(
            QgsSymbolLayer.Property.StrokeWidth if hasattr(QgsSymbolLayer, "Property")
            else getattr(QgsSymbolLayer, "PropertyStrokeWidth"),
            QgsProperty.fromExpression(expr))
    except (AttributeError, TypeError):
        pass


def _estilo_tuberias(capa, diametros):
    s = QgsLineSymbol.createSimple({"line_color": AZUL, "line_width": "0.9",
                                    "capstyle": "round", "joinstyle": "round"})
    _ancho_por_diametro(s, diametros)
    capa.setRenderer(QgsSingleSymbolRenderer(s))


def _estilo_matriz_gris(capa, diametros):
    s = QgsLineSymbol.createSimple({"line_color": pres.GRIS_MATRIZ, "line_width": "0.8",
                                    "capstyle": "round"})
    _ancho_por_diametro(s, diametros, 0.4, 1.2)
    capa.setRenderer(QgsSingleSymbolRenderer(s))


def _estilo_nudos(capa):
    nudo = QgsMarkerSymbol.createSimple({"name": "circle", "color": "white",
                                         "outline_color": AZUL, "size": "1.6",
                                         "outline_width": "0.3"})
    fuente = QgsMarkerSymbol.createSimple({"name": "square", "color": AZUL,
                                           "outline_color": "white", "size": "3.2"})
    raiz = QgsRuleBasedRenderer.Rule(None)
    tipos = ",".join(f"'{t}'" for t in pres.TIPOS_FUENTE)
    r1 = QgsRuleBasedRenderer.Rule(fuente, 0, 0, f'"tipo" IN ({tipos})', "Fuente")
    r2 = QgsRuleBasedRenderer.Rule(nudo, 0, 0, "ELSE", "Nudo")
    raiz.appendChild(r1)
    raiz.appendChild(r2)
    capa.setRenderer(QgsRuleBasedRenderer(raiz))


def _estilo_categorias(capa, campo, turnos, forma):
    cats = []
    for n in turnos:
        color = QColor(pres.color_turno(n))
        if forma == "poligono":
            s = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_width": "0.4"})
            relleno = QColor(color)
            relleno.setAlpha(95)
            s.symbolLayer(0).setFillColor(relleno)
            s.symbolLayer(0).setStrokeColor(color)
        else:
            s = QgsLineSymbol.createSimple({"line_width": "0.25"})
            s.setColor(color)
            try:
                s.symbolLayer(0).setDataDefinedProperty(
                    QgsSymbolLayer.Property.StrokeWidth if hasattr(QgsSymbolLayer, "Property")
                    else getattr(QgsSymbolLayer, "PropertyStrokeWidth"),
                    QgsProperty.fromExpression("if(\"tipo\" = 'portalateral', 0.7, 0.18)"))
            except (AttributeError, TypeError):
                pass
        cats.append(QgsRendererCategory(n, s, f"Turno {n}"))
    capa.setRenderer(QgsCategorizedSymbolRenderer(campo, cats))


def color_matriz_turno(capa, turno: int, diametros):
    """En el modo turnos, con un turno elegido la matriz toma su color."""
    # con un turno elegido, la matriz en un tono más oscuro de su color: se
    # distingue de las subunidades y se ve por dónde les llega el agua
    color = QColor(pres.color_turno(turno)).darker(160).name() if turno else pres.GRIS_MATRIZ
    s = QgsLineSymbol.createSimple({"line_color": color, "line_width": "0.8", "capstyle": "round"})
    _ancho_por_diametro(s, diametros, 0.4, 1.2)
    capa.setRenderer(QgsSingleSymbolRenderer(s))
    capa.triggerRepaint()


def rotular(capa, expresion: str, linea: bool):
    if capa is None:
        return
    etiquetas_mod.aplicar(capa, expresion, linea=linea)
    capa.triggerRepaint()


# ---------------------------------------------------------------------------
# el grupo
# ---------------------------------------------------------------------------


def _raiz():
    try:
        return QgsProject.instance().layerTreeRoot()
    except (AttributeError, RuntimeError):
        return None


def buscar_grupo():
    from . import organizar

    raiz = _raiz()
    if raiz is None:
        return None
    return organizar.buscar("presentacion", raiz) or raiz.findGroup(NOMBRE_GRUPO)


def quitar_grupo() -> None:
    raiz = _raiz()
    grupo = buscar_grupo()
    if grupo is None or raiz is None:
        return
    ids = [n.layerId() for n in grupo.findLayers()]
    raiz.removeChildNode(grupo)
    for i in ids:
        try:
            QgsProject.instance().removeMapLayer(i)
        except (RuntimeError, KeyError):
            pass


def publicar(capas) -> None:
    """Rehace el grupo con las capas dadas, de arriba abajo."""
    quitar_grupo()
    raiz = _raiz()
    if raiz is None:
        return
    grupo = raiz.insertGroup(0, NOMBRE_GRUPO)
    proyecto = QgsProject.instance()
    for capa in capas:
        if capa is None:
            continue
        proyecto.addMapLayer(capa, False)
        grupo.addLayer(capa)
    from . import organizar

    grupo = organizar.colocar(grupo, "presentacion", raiz)
    try:
        grupo.setExpanded(True)
    except (AttributeError, RuntimeError):
        pass


#: Grupos y capas que se apagan con «ocultar las demás capas».
_A_OCULTAR = ("Resultados", "Turnos de riego", "Plano de obra")


def ocultar_demas(capas_red, estado: Optional[Dict[str, bool]] = None) -> Dict[str, bool]:
    """Apaga lo que tapa la presentación y devuelve cómo estaba, para restaurarlo.

    Se puede llamar otra vez con el estado ya guardado: un cálculo rehace los
    grupos de resultados encendidos, y hay que volver a apagarlos sin perder
    cómo estaban antes de la presentación.
    """
    raiz = _raiz()
    estado = dict(estado or {})
    if raiz is None:
        return estado
    for nombre in _A_OCULTAR:
        g = raiz.findGroup(nombre)
        if g is not None:
            estado.setdefault("g:" + nombre, g.itemVisibilityChecked())
            g.setItemVisibilityChecked(False)
    for capa in capas_red:
        if capa is None:
            continue
        nodo = raiz.findLayer(capa.id())
        if nodo is not None:
            estado.setdefault("c:" + capa.id(), nodo.itemVisibilityChecked())
            nodo.setItemVisibilityChecked(False)
    return estado


def restaurar(estado: Dict[str, bool]) -> None:
    raiz = _raiz()
    if raiz is None or not estado:
        return
    for clave, visible in estado.items():
        tipo, nombre = clave.split(":", 1)
        nodo = raiz.findGroup(nombre) if tipo == "g" else raiz.findLayer(nombre)
        if nodo is not None:
            nodo.setItemVisibilityChecked(visible)
