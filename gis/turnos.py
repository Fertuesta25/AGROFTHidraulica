"""Turnos de riego: puente entre la capa de sectores y `core.turnos`.

Aquí se hacen las tres cosas que necesitan QGIS y que el núcleo no puede
hacer: averiguar **qué emisor cae en qué sector** (punto en polígono, con los
dos sistemas de coordenadas que puede haber en juego), **escribir el turno**
en la capa y **pintarla por turnos**.

Del reparto y del recorte de la red no hay nada aquí: eso es `core.turnos`, y
se prueba sin abrir QGIS.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsSpatialIndex,
    QgsVectorLayer,
)

from ..core import turnos as nucleo
from . import sectores as sectores_mod
from .deshacer import escritura

CAMPO_TURNO = "turno"

#: Doce colores bien separados en tono. Con más de doce turnos se repiten, que
#: es mejor que doce grises indistinguibles.
COLORES_TURNO = [
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728",
    "#9467bd", "#8c564b", "#e377c2", "#17becf",
    "#bcbd22", "#7f7f7f", "#393b79", "#a55194",
]


# ---------------------------------------------------------------------------
# Qué emisor cae en qué sector
# ---------------------------------------------------------------------------


def _poligonos(capa: QgsVectorLayer, crs_destino) -> List[Tuple[str, QgsFeature, QgsGeometry]]:
    """(id de sector, feature, geometría ya en el CRS de la red)."""
    ct = sectores_mod.transformacion(capa.crs(), crs_destino)
    salida = []
    for f in capa.getFeatures():
        geom = f.geometry()
        if geom is None or geom.isEmpty():
            continue
        if ct is not None:
            geom = QgsGeometry(geom)
            try:
                geom.transform(ct)
            except Exception:  # noqa: BLE001
                geom = f.geometry()
        salida.append((_id_de(f), f, geom))
    return salida


def _id_de(f: QgsFeature) -> str:
    """El id del sector. Si la capa no lo trae, el fid: sirve igual de clave."""
    nombres = sectores_mod.nombres_campos(f)
    if "id" in nombres:
        valor = f["id"]
        if valor not in (None, ""):
            return str(valor)
    return f"fid{f.id()}"


def sector_de_nodo(
    red, capa_sectores: QgsVectorLayer, crs_red
) -> Tuple[Dict[str, str], List[str]]:
    """nodo de consumo -> sector que lo contiene, y los que no caen en ninguno.

    Se busca con índice espacial y luego se comprueba de verdad con
    `contains`: el índice solo descarta por rectángulo envolvente, y un sector
    en forma de L «contiene» en su rectángulo media parcela del vecino.

    Los nodos que quedan fuera de todo polígono no son un error —puede haber
    emisores sueltos a propósito— pero sí una advertencia, porque riegan en
    todos los turnos.
    """
    if capa_sectores is None:
        return {}, []
    poligonos = _poligonos(capa_sectores, crs_red)
    if not poligonos:
        return {}, []

    indice = QgsSpatialIndex()
    por_fid: Dict[int, Tuple[str, QgsGeometry]] = {}
    for i, (sid, feature, geom) in enumerate(poligonos):
        temp = QgsFeature()
        temp.setId(i)
        temp.setGeometry(geom)
        indice.addFeature(temp)
        por_fid[i] = (sid, geom)

    mapa: Dict[str, str] = {}
    fuera: List[str] = []
    for nodo in red.nodos.values():
        if not nodo.es_consumo:
            continue
        punto = QgsPointXY(nodo.x, nodo.y)
        geom_punto = QgsGeometry.fromPointXY(punto)
        elegido = None
        for fid in indice.intersects(geom_punto.boundingBox()):
            sid, geom = por_fid[fid]
            try:
                dentro = geom.contains(geom_punto)
            except Exception:  # noqa: BLE001
                dentro = False
            if dentro:
                elegido = sid
                break
        if elegido is None:
            fuera.append(nodo.id)
        else:
            mapa[nodo.id] = elegido
    return mapa, sorted(fuera)


def leer_sectores(
    capa_sectores: QgsVectorLayer,
    red,
    crs_red,
    tiempo_h: float = 0.0,
) -> Tuple[List[nucleo.SectorRiego], Dict[str, str], List[str]]:
    """Los sectores de la capa, ya con su caudal y sus emisores dentro.

    El caudal del sector es la suma de los caudales nominales de los consumos
    que caen dentro: es el que pide mientras riega, y el que hay que meter en
    el turno.
    """
    if capa_sectores is None:
        return [], {}, []
    mapa, fuera = sector_de_nodo(red, capa_sectores, crs_red)

    caudal: Dict[str, float] = {}
    emisores: Dict[str, List[str]] = {}
    for nid, sid in mapa.items():
        nodo = red.nodos.get(nid)
        if nodo is None:
            continue
        caudal[sid] = caudal.get(sid, 0.0) + nodo.caudal_nominal_m3s * 1000.0
        emisores.setdefault(sid, []).append(nid)

    salida = []
    for f in capa_sectores.getFeatures():
        sid = _id_de(f)
        nombres = sectores_mod.nombres_campos(f)
        area = 0.0
        if "area_ha" in nombres and f["area_ha"] not in (None, ""):
            try:
                area = float(f["area_ha"])
            except (TypeError, ValueError):
                area = 0.0
        if area <= 0:
            geom = f.geometry()
            if geom is not None and not geom.isEmpty():
                area = geom.area() / 10000.0
        salida.append(
            nucleo.SectorRiego(
                id=sid,
                nombre=sectores_mod.etiqueta_de(f),
                area_ha=area,
                caudal_ls=caudal.get(sid, 0.0),
                tiempo_h=float(tiempo_h),
                emisores=sorted(emisores.get(sid, [])),
                turno=_turno_de(f),
            )
        )
    salida.sort(key=lambda s: s.id)
    return salida, mapa, fuera


def _turno_de(f: QgsFeature) -> int:
    """El turno que ya tuviera el sector. «T3», «3» y «Turno 3» valen igual."""
    if CAMPO_TURNO not in sectores_mod.nombres_campos(f):
        return 0
    valor = f[CAMPO_TURNO]
    if valor in (None, ""):
        return 0
    digitos = "".join(c for c in str(valor) if c.isdigit())
    try:
        return int(digitos) if digitos else 0
    except ValueError:
        return 0


# ---------------------------------------------------------------------------
# Escribir el turno
# ---------------------------------------------------------------------------


def escribir_turnos(
    capa_sectores: QgsVectorLayer, asignacion: Dict[str, int]
) -> Tuple[int, List[str]]:
    """Escribe «T1», «T2»… en el campo `turno`. Devuelve (cuántos, mensajes)."""
    mensajes: List[str] = []
    if capa_sectores is None:
        return 0, ["No hay capa de sectores donde escribir los turnos."]
    indice = capa_sectores.fields().indexOf(CAMPO_TURNO)
    if indice < 0:
        return 0, [
            f"La capa de sectores no tiene el campo «{CAMPO_TURNO}». "
            "Vuelva a crear las capas del proyecto."
        ]

    cambios: Dict[int, Dict[int, object]] = {}
    for f in capa_sectores.getFeatures():
        numero = asignacion.get(_id_de(f), 0)
        nuevo = f"T{numero}" if numero else ""
        if str(f[CAMPO_TURNO] or "") != nuevo:
            cambios[f.id()] = {indice: nuevo}
    if not cambios:
        return 0, ["Los turnos de la capa ya eran estos: no se cambió nada."]

    proveedor = escritura(capa_sectores)
    if not proveedor.changeAttributeValues(cambios):
        return 0, ["El proveedor de la capa de sectores rechazó los cambios."]
    capa_sectores.updateExtents()
    capa_sectores.triggerRepaint()
    mensajes.append(f"Turno escrito en {len(cambios)} sector(es).")
    return len(cambios), mensajes


# ---------------------------------------------------------------------------
# Simbología
# ---------------------------------------------------------------------------


def estilo_turnos(capa_sectores: QgsVectorLayer, cuantos: int) -> bool:
    """Un color de relleno por turno, translúcido para no tapar la red."""
    from qgis.core import (
        QgsCategorizedSymbolRenderer,
        QgsFillSymbol,
        QgsRendererCategory,
    )

    if capa_sectores is None or cuantos <= 0:
        return False
    categorias = []
    try:
        for i in range(1, cuantos + 1):
            color = COLORES_TURNO[(i - 1) % len(COLORES_TURNO)]
            simbolo = QgsFillSymbol.createSimple(
                {
                    "color": _con_alfa(color, 70),
                    "outline_color": color,
                    "outline_width": "0.6",
                }
            )
            categorias.append(QgsRendererCategory(f"T{i}", simbolo, f"Turno {i}"))
        gris = QgsFillSymbol.createSimple(
            {"color": "0,0,0,0", "outline_color": "#94a3b8",
             "outline_width": "0.4", "outline_style": "dash"}
        )
        categorias.append(QgsRendererCategory("", gris, "sin turno"))
        capa_sectores.setRenderer(
            QgsCategorizedSymbolRenderer(CAMPO_TURNO, categorias)
        )
    except Exception:  # noqa: BLE001 - la simbología nunca bloquea el cálculo
        return False
    capa_sectores.triggerRepaint()
    return True


def _con_alfa(hexa: str, alfa: int) -> str:
    """«#1f77b4» -> «31,119,180,70». QgsFillSymbol quiere r,g,b,a."""
    h = hexa.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"{r},{g},{b},{alfa}"
