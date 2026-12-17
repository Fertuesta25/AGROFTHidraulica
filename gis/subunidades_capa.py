"""La capa «Área regada por portalateral»: lo que riega cada portalateral con sus
laterales.

Estas áreas salen de la red (`core.subunidades.identificar`); aquí se les da
forma para verlas en el mapa, etiquetarlas (S1-1, S1-2), pintarlas por turno
y medir su área de verdad en vez de estimarla por número de emisores.

**Cómo se dibuja.** Se toman los laterales como líneas, se cierran los huecos
entre ellos (un «cierre» morfológico: ensanchar y volver a estrechar) y se
amplía media separación hacia fuera, que es la franja que riega el lateral del
borde. La separación entre laterales se mide en la propia área regada: para cada
entrada de lateral, la distancia a su SEGUNDA entrada más cercana. Con un
lateral por línea de cultivo es la separación entre líneas; con dos laterales
juntos por línea, la mayor de las dos distancias, que es la que hay que cubrir.
Al final se recorta a la subunidad en que está, así que no se sale del lindero.
"""

from __future__ import annotations

from ..core.registro import silenciado

import math
import statistics
from typing import Dict, List, Optional, Tuple

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

from . import capas as capas_mod
from .deshacer import escritura
from .geometria_capa import partes_para


def _estilos():
    """(extremo cuadrado, unión en inglete) en QGIS 3 y 4."""
    try:
        from qgis.core import Qgis

        return Qgis.EndCapStyle.Square, Qgis.JoinStyle.Miter
    except (ImportError, AttributeError):
        return getattr(QgsGeometry, "CapSquare"), getattr(QgsGeometry, "JoinStyleMiter")  # QGIS 3


def _ensanchar(g: QgsGeometry, d: float, recto: bool = False) -> QgsGeometry:
    """Ensancha `d` (o estrecha, si es negativo); `recto` deja esquinas en ángulo."""
    cap, union = _estilos()
    if recto:
        return g.buffer(d, 8, cap, union, 2.0)
    return g.buffer(d, 8)


def separacion_de_laterales(entradas: List[Tuple[float, float]]) -> Optional[float]:
    """La separación que cubre cada lateral (ver la cabecera del módulo)."""
    puntos = sorted({(round(x, 3), round(y, 3)) for x, y in entradas})
    if len(puntos) < 2:
        return None
    vecinas = []
    for i, p in enumerate(puntos):
        d = sorted(math.dist(p, q) for j, q in enumerate(puntos) if j != i)
        vecinas.append(d[1] if len(d) > 1 else d[0])
    return statistics.median(vecinas)


def poligonos(red, capa_sectores=None, crs_red=None, sep_por_defecto: float = 0.0,
              subunidades=None) -> Dict[str, QgsGeometry]:
    """{id de subunidad: polígono en el CRS de la red}."""
    from ..core import subunidades as sub_mod
    from . import turnos as turnos_gis

    subunidades = subunidades if subunidades is not None else sub_mod.identificar(red)
    # cada polígono por separado, no por id: si dos polígonos comparten id
    # (una subunidad partida con la herramienta de QGIS copia sus atributos) un
    # diccionario por id se quedaría con uno solo y recortaría el área regada del
    # otro contra él, dejando una tira en el lindero
    piezas: List[QgsGeometry] = []
    indice = None
    if capa_sectores is not None:
        from qgis.core import QgsSpatialIndex

        indice = QgsSpatialIndex()
        for i, (_sid, _feature, g) in enumerate(turnos_gis._poligonos(capa_sectores, crs_red)):
            if g is None or g.isEmpty():
                continue
            if not g.isGeosValid():
                g = g.makeValid()
            caja = QgsFeature(len(piezas))
            caja.setGeometry(g)
            indice.addFeature(caja)
            piezas.append(g)
    salida: Dict[str, QgsGeometry] = {}
    for su in subunidades:
        lineas, entradas = [], []
        for lat in su.laterales:
            pts = [lat.entrada] + list(lat.nodos)
            coords = [(red.nodos[n].x, red.nodos[n].y) for n in pts if n in red.nodos]
            if len(coords) >= 2:
                lineas.append(QgsGeometry.fromPolylineXY([QgsPointXY(*c) for c in coords]))
                entradas.append(coords[0])
        if not lineas:
            continue
        g = separacion_de_laterales(entradas) or sep_por_defecto
        if not g or g <= 0:
            g = 1.0
        mitad = g / 2.0
        try:
            union = QgsGeometry.unaryUnion(lineas)
            # cerrar los huecos entre laterales y ensanchar la franja del borde
            # extremos cuadrados: al estrechar, el lateral vuelve a medir lo suyo
            forma = _ensanchar(_ensanchar(union, mitad * 1.05, recto=True),
                               -mitad * 1.05, recto=True)
            if forma is None or forma.isEmpty():
                forma = union
            forma = _ensanchar(forma, mitad, recto=True)
        except Exception:  # noqa: BLE001 - una geometría rara no para el resto
            silenciado()
            continue
        lindero = _lindero(red, su, piezas, indice)
        if lindero is not None:
            try:
                recortada = forma.intersection(lindero)
                if recortada is not None and not recortada.isEmpty() and recortada.area() > 0:
                    forma = recortada
            except Exception:  # noqa: BLE001
                silenciado()
                pass
        if forma is not None and not forma.isEmpty() and forma.area() > 0:
            salida[su.id] = forma
    return salida


def _lindero(red, su, piezas: List[QgsGeometry], indice) -> Optional[QgsGeometry]:
    """Los polígonos de subunidad en que caen los emisores de `su`, juntos."""
    if not piezas or indice is None:
        return None
    usadas = set()
    for n in su.nodos:
        nodo = red.nodos.get(n)
        if nodo is None or not nodo.es_consumo:
            continue
        punto = QgsGeometry.fromPointXY(QgsPointXY(nodo.x, nodo.y))
        for i in indice.intersects(punto.boundingBox()):
            if i in usadas:
                continue
            try:
                if piezas[i].contains(punto):
                    usadas.add(i)
            except Exception:  # noqa: BLE001
                silenciado()
                pass
    if not usadas:
        return None
    if len(usadas) == 1:
        return piezas[next(iter(usadas))]
    return QgsGeometry.unaryUnion([piezas[i] for i in sorted(usadas)])


def escribir(capa, unidades, formas: Dict[str, QgsGeometry],
             turnos: Optional[Dict[str, int]] = None) -> Tuple[int, List[str]]:
    """Rehace la capa con el área de cada portalateral (`unidades` de `turnos.leer_subunidades`)."""
    if capa is None:
        return 0, ["No hay capa de áreas regadas por portalateral."]
    viejos = [f.id() for f in capa.getFeatures()]
    if viejos:
        escritura(capa).deleteFeatures(viejos)
    nuevos = []
    for u in unidades:
        g = formas.get(u.id)
        partes = partes_para(g, capa) if g is not None else []
        if not partes:
            continue
        # en una capa de polígonos simples, la mayor pieza (lo normal es una)
        forma = max(partes, key=lambda p: p.area())
        f = QgsFeature(capa.fields())
        f.setGeometry(forma)
        numero = (turnos or {}).get(u.id, 0)
        valores = {
            "id": u.id, "nombre": u.etiqueta, "sector": u.sector, "lote": u.lote,
            "hidrante": u.id[3:] if u.id.startswith("SU-") else "",
            "n_emis": len(u.emisores), "q_ls": round(u.caudal_ls, 3),
            "area_ha": round(forma.area() / 10000.0, 4),
            "turno": f"T{numero}" if numero else "",
        }
        for clave, valor in valores.items():
            if capa.fields().indexOf(clave) >= 0:
                f[clave] = valor
        nuevos.append(f)
    if nuevos:
        ok, _ = escritura(capa).addFeatures(nuevos)
        if not ok:
            return 0, ["No se pudieron escribir las áreas regadas en la capa."]
    capa.updateExtents()
    capa.triggerRepaint()
    area = sum(f["area_ha"] or 0 for f in nuevos) if nuevos else 0.0
    return len(nuevos), [f"{len(nuevos)} portalateral(es) con su área regada en «{capa.name()}» ({area:.2f} ha)."]


def estilo(capa) -> None:
    """Contorno fino y la etiqueta con su nombre, sin tapar la red."""
    from . import resultados as res_mod

    res_mod._relleno(capa, {"color": "56,189,248,25", "outline_color": "#0369a1",
                            "outline_width": "0.4"}, etiqueta='"nombre"')


def buscar() -> Optional[object]:
    return capas_mod.buscar_capa_por_nombre(capas_mod.CAPA_SUBUNIDADES)

