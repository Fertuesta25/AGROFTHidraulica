"""Las ventosas y purgas, en el mapa: el perfil de cada tramo y la capa.

El perfil sale del MDE, muestreado cada pocos metros a lo largo del dibujo de
cada tramo de conducción: un punto alto a mitad de una matriz larga no se ve
con las cotas de los nodos de sus extremos. Sin MDE se usan esas cotas, y se
avisa.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import Dict, List

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsProject

from ..core import ventosas as ven
from . import capas as capas_mod
from . import escala_simbolos

#: Cada cuántos metros se lee el MDE a lo largo de la conducción.
PASO_M = 5.0


def perfiles(capa_tramos, red, muestreador=None, paso: float = PASO_M) -> Dict[str, List]:
    """{tramo: [(distancia, cota, x, y)]} de la conducción, en el sentido del dibujo."""
    if muestreador is None:
        return {}
    tipos = {t.value for t in ven.CONDUCCION}
    salida: Dict[str, List] = {}
    for f in capa_tramos.getFeatures():
        if str(f["tipo"] or "") not in tipos:
            continue
        tid = str(f["id"] or "")
        if tid not in red.tramos:
            continue
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        try:
            linea = g.asPolyline()
            if not linea:
                multi = g.asMultiPolyline()
                linea = multi[0] if multi else []
        except Exception:  # noqa: BLE001
            linea = []
        puntos = _densificar([(p.x(), p.y()) for p in linea], paso)
        perfil = []
        for d, x, y in puntos:
            z = muestreador.cota(QgsPointXY(x, y))
            if z is not None:
                perfil.append((d, z, x, y))
        if len(perfil) >= 2:
            salida[tid] = perfil
    return salida


def _densificar(linea, paso):
    if len(linea) < 2:
        return []
    salida = []
    acum = 0.0
    for (x0, y0), (x1, y1) in zip(linea, linea[1:]):
        largo = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        n = max(1, int(largo // paso))
        for k in range(n):
            t = k / n
            salida.append((acum + largo * t, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
        acum += largo
    salida.append((acum, linea[-1][0], linea[-1][1]))
    return salida


def capa(res: ven.ResultadoVentosas, epsg: int):
    """Capa en memoria con los accesorios propuestos, ya con su estilo."""
    c = capas_mod.crear_capa_memoria(capas_mod.CAPA_VENTOSAS, "Point", epsg)
    if c is None or not c.isValid():
        return None
    c.setName(capas_mod.CAPA_VENTOSAS)
    nuevas = []
    for a in res.accesorios:
        f = QgsFeature(c.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(a.x, a.y)))
        f["tipo"] = a.tipo
        f["accesorio"] = a.descripcion
        f["clase"] = (getattr(a, "clase", "") or ven.COMBINADA) if a.tipo == ven.VENTOSA else ""
        f["dn"] = a.dn
        f["motivo"] = a.motivo
        f["tramo"] = a.tramo
        f["dist_m"] = round(a.distancia_m, 1)
        f["cota"] = round(a.cota, 2)
        _recortar_textos(f, c)
        nuevas.append(f)
    hecho = c.dataProvider().addFeatures(nuevas)
    if isinstance(hecho, tuple):
        hecho = hecho[0]
    if not hecho and nuevas:
        # una a una: la que falle no se lleva a las demás, y queda anotado
        puestas = 0
        for f in nuevas:
            r = c.dataProvider().addFeatures([f])
            puestas += 1 if (r[0] if isinstance(r, tuple) else r) else 0
        capas_mod_registrar(f"Ventosas y purgas: solo entraron {puestas} de {len(nuevas)} "
                            f"en la capa ({c.dataProvider().lastError()}).")
    c.updateExtents()
    _estilo(c)
    return c


def _recortar_textos(f, c) -> None:
    """Ningún texto más largo que su campo: la capa en memoria rechaza la
    entidad entera, y en la 0.120.0 la capa salió vacía por tres letras."""
    try:
        for campo in c.fields():
            largo = campo.length()
            valor = f[campo.name()]
            if largo > 0 and isinstance(valor, str) and len(valor) > largo:
                f[campo.name()] = valor[:largo]
    except Exception:  # noqa: BLE001  sin largos de campo no hay nada que recortar
        silenciado()


def capas_mod_registrar(texto: str) -> None:
    try:
        from qgis.core import Qgis, QgsMessageLog

        nivel = getattr(Qgis, "Warning", None) or Qgis.MessageLevel.Warning
        QgsMessageLog.logMessage(texto, "AGROFT Riego", nivel)
    except Exception:  # noqa: BLE001  sin QGIS
        silenciado()


def _simbolo_ventosa(clase: str):
    """El símbolo de la AWWA M51: un círculo sobre su vástago, vacío en la
    expulsora, lleno en la de admisión y expulsión y a medias en la combinada."""
    from qgis.core import QgsMarkerSymbol, QgsSimpleMarkerSymbolLayer

    negro, blanco = "#111827", "#ffffff"
    radio, vastago = 2.1, 1.9                       # mm (0.120.5: más pequeños)
    centro = f"0,{-(vastago + radio / 2.0):.2f}"
    simbolo = QgsMarkerSymbol.createSimple({
        "name": "line", "size": f"{vastago}", "angle": "0", "offset": f"0,{-vastago / 2.0:.2f}",
        "outline_color": negro, "outline_width": "0.3", "color": negro})
    simbolo.appendSymbolLayer(QgsSimpleMarkerSymbolLayer.create({
        "name": "circle", "size": f"{radio}", "offset": centro,
        "color": negro if clase == ven.ADMISION_EXPULSION else blanco,
        "outline_color": negro, "outline_width": "0.3"}))
    if clase == ven.COMBINADA:
        # media luna a la izquierda, como en la leyenda de la norma
        simbolo.appendSymbolLayer(QgsSimpleMarkerSymbolLayer.create({
            # QGIS gira también el desplazamiento con el ángulo: para que tras
            # girar 270° quede arriba, se da hacia la derecha
            "name": "semi_circle", "size": f"{radio}", "angle": "270",
            "offset": f"{vastago + radio / 2.0:.2f},0",
            "color": negro, "outline_color": negro, "outline_width": "0.1"}))
    return escala_simbolos.segun_zoom(simbolo)


def _simbolo_purga():
    """La purga: el símbolo de válvula (dos triángulos enfrentados, en vertical)
    colgando de su vástago, hacia abajo, como en la figura de la AWWA M51."""
    from qgis.core import QgsMarkerSymbol, QgsSimpleMarkerSymbolLayer

    color, vastago, lado = "#b4480f", 1.5, 1.7        # mm (0.120.5: más pequeños)
    simbolo = QgsMarkerSymbol.createSimple({
        "name": "line", "size": f"{vastago}", "angle": "0", "offset": f"0,{vastago / 2.0:.2f}",
        "outline_color": color, "outline_width": "0.3", "color": color})
    # en vertical: un triángulo con la punta hacia abajo y otro con la punta
    # hacia arriba, tocándose, solo en contorno, y el volante a un lado, como en
    # los esquemas de válvulas (0.120.3). QGIS gira el desplazamiento con el
    # ángulo del marcador: girado 180°, (x, y) acaba en (−x, −y); girado 90°, en (−y, x)
    for angulo, desplazamiento in (("180", f"0,{-(vastago + lado / 2.0):.2f}"),
                                   ("0", f"0,{vastago + 1.5 * lado:.2f}")):
        simbolo.appendSymbolLayer(QgsSimpleMarkerSymbolLayer.create({
            "name": "triangle", "size": f"{lado}", "angle": angulo, "offset": desplazamiento,
            "color": "#ffffff", "outline_color": color, "outline_width": "0.28"}))
    centro, mango = vastago + lado, lado * 0.8
    simbolo.appendSymbolLayer(QgsSimpleMarkerSymbolLayer.create({
        "name": "line", "size": f"{mango:.2f}", "angle": "90",
        "offset": f"{centro:.2f},{-mango / 2.0:.2f}",
        "outline_color": color, "outline_width": "0.28", "color": color}))
    simbolo.appendSymbolLayer(QgsSimpleMarkerSymbolLayer.create({
        "name": "line", "size": f"{lado * 0.7:.2f}", "angle": "0",
        "offset": f"{mango:.2f},{centro:.2f}",
        "outline_color": color, "outline_width": "0.28", "color": color}))
    return escala_simbolos.segun_zoom(simbolo)


#: la clase de cada entidad sale de su campo «clase»; las capas de antes de la
#: 0.121, que no lo llevan, de su descripción
EXPRESION_CLASE = (
    "CASE WHEN \"tipo\" = 'purga' THEN 'purga' "
    "WHEN coalesce(\"clase\", '') <> '' THEN \"clase\" "
    "WHEN \"accesorio\" LIKE '%expulsora%' THEN 'expulsora' "
    "WHEN \"accesorio\" LIKE '%admisión y expulsión%' THEN 'admision_expulsion' "
    "ELSE 'combinada' END")


def _estilo(c) -> None:
    try:
        from qgis.core import QgsCategorizedSymbolRenderer, QgsMarkerSymbol, QgsRendererCategory

        purga = _simbolo_purga()
        c.setRenderer(QgsCategorizedSymbolRenderer(EXPRESION_CLASE, [
            QgsRendererCategory(ven.EXPULSORA, _simbolo_ventosa(ven.EXPULSORA),
                                "Ventosa expulsora de aire"),
            QgsRendererCategory(ven.ADMISION_EXPULSION,
                                _simbolo_ventosa(ven.ADMISION_EXPULSION),
                                "Ventosa de admisión y expulsión"),
            QgsRendererCategory(ven.COMBINADA, _simbolo_ventosa(ven.COMBINADA),
                                "Ventosa combinada"),
            QgsRendererCategory("purga", purga, "Purga"),
        ]))
    except Exception:  # noqa: BLE001  la simbología nunca bloquea
        silenciado()


def publicar(c, nombre: str = "") -> bool:
    """La pone en el proyecto, dentro del grupo Resultados si existe, y quita la anterior."""
    from . import grupo_resultados as grupo_mod

    nombre = nombre or capas_mod.CAPA_VENTOSAS
    proyecto = QgsProject.instance()
    for vieja in list(proyecto.mapLayers().values()):
        try:
            if vieja.name() == nombre and vieja is not c:
                proyecto.removeMapLayer(vieja.id())
        except (AttributeError, RuntimeError):
            continue
    from . import organizar

    # Resultados ▸ Verificación; sin árbol que lo deje, el grupo de resultados
    grupo = organizar.asegurar("verificacion") or grupo_mod.buscar_grupo()
    if grupo is not None:
        proyecto.addMapLayer(c, False)
        try:
            grupo.insertLayer(0, c)
            return True
        except (AttributeError, RuntimeError):
            pass
    proyecto.addMapLayer(c)
    return True


def capa_reguladoras(res, epsg: int):
    """Capa en memoria con las reguladoras propuestas."""
    c = capas_mod.crear_capa_memoria(capas_mod.CAPA_REGULADORAS, "Point", epsg)
    if c is None or not c.isValid():
        return None
    c.setName(capas_mod.CAPA_REGULADORAS)
    nuevas = []
    for r in res.reguladoras:
        f = QgsFeature(c.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(r.x, r.y)))
        f["subunidad"] = r.subunidad
        f["nodo"] = r.nodo
        f["diametro"] = r.nominal
        f["consigna"] = round(r.consigna, 1)
        f["p_llega"] = round(r.p_entrada_max, 1)
        f["rebaja"] = round(r.rebaja, 1)
        f["q_ls"] = round(r.caudal_ls, 3)
        f["motivo"] = r.motivo[:80]
        nuevas.append(f)
    c.dataProvider().addFeatures(nuevas)
    c.updateExtents()
    try:
        from qgis.core import QgsMarkerSymbol, QgsSingleSymbolRenderer

        c.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple({
            "name": "diamond", "color": "#7e22ce", "size": "3.6",
            "outline_color": "#1f2937", "outline_width": "0.3",
        })))
    except Exception:  # noqa: BLE001  la simbología nunca bloquea
        silenciado()
        pass
    return c


COLOR_ALIVIO = "#ef4444"
TAMANO_ALIVIO_MM = 6.8


def capa_alivios(valvulas, epsg: int):
    """Capa en memoria con las válvulas de alivio del proyecto, con su símbolo
    (válvula en ángulo con muelle) y el tarado rotulado. `valvulas`: objetos
    con nodo, x, y, cota, tarado, p_marcha y p_parada (`core.alivio.Alivio`)."""
    c = capas_mod.crear_capa_memoria(capas_mod.CAPA_ALIVIOS, "Point", epsg)
    if c is None or not c.isValid():
        return None
    c.setName(capas_mod.CAPA_ALIVIOS)
    nuevas = []
    for v in valvulas:
        f = QgsFeature(c.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(v.x, v.y)))
        f["nodo"] = str(v.nodo)[:24]
        f["tarado"] = round(v.tarado, 1)
        f["cota"] = round(v.cota, 2)
        f["p_marcha"] = round(v.p_marcha, 1)
        f["p_parada"] = round(v.p_parada, 1)
        f["rotulo"] = f"alivio {v.tarado:g} m"
        nuevas.append(f)
    c.dataProvider().addFeatures(nuevas)
    c.updateExtents()
    try:
        from qgis.core import QgsMarkerSymbol, QgsSingleSymbolRenderer

        from . import resultados as res_gis

        simbolo = None
        ruta = res_gis.ruta_simbolo("alivio")
        if ruta:
            simbolo = res_gis._marcador_svg(ruta, TAMANO_ALIVIO_MM, COLOR_ALIVIO)
            if simbolo is not None:
                # la entrada de la válvula (la base del triángulo de abajo), sobre
                # el nudo: así no la tapan los marcadores de las válvulas de las
                # subunidades, que suelen estar en el mismo cruce
                try:
                    from qgis.PyQt.QtCore import QPointF

                    simbolo.symbolLayer(0).setOffset(QPointF(0.0, -0.38 * TAMANO_ALIVIO_MM))
                except Exception:  # noqa: BLE001
                    silenciado()
        if simbolo is None:
            simbolo = QgsMarkerSymbol.createSimple({
                "name": "triangle", "color": COLOR_ALIVIO, "size": "3.6",
                "outline_color": "#111827", "outline_width": "0.3"})
        c.setRenderer(QgsSingleSymbolRenderer(escala_simbolos.segun_zoom(simbolo)))
    except Exception:  # noqa: BLE001  la simbología nunca bloquea
        silenciado()
    try:
        from qgis.core import QgsVectorLayerSimpleLabeling

        from . import etiquetas as et_mod

        c.setLabeling(QgsVectorLayerSimpleLabeling(et_mod.ajustes('"rotulo"')))
        c.setLabelsEnabled(True)
    except Exception:  # noqa: BLE001  sin rótulo, el símbolo basta
        silenciado()
    return c


def quitar_capa(nombre: str) -> int:
    """Quita del proyecto las capas con ese nombre. Cuántas quitó."""
    proyecto = QgsProject.instance()
    ids = []
    for vieja in list(proyecto.mapLayers().values()):
        try:
            if vieja.name() == nombre:
                ids.append(vieja.id())
        except (AttributeError, RuntimeError):
            continue
    if ids:
        proyecto.removeMapLayers(ids)
    return len(ids)


def epsg_de(capa_tramos) -> int:
    try:
        return capa_tramos.crs().postgisSrid() or 32718
    except (AttributeError, RuntimeError, TypeError):
        return 32718

