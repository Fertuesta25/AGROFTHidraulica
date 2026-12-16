"""Capa «Radio de mojado»: el círculo que moja cada aspersor o microaspersor.

Sirve para ver de un vistazo el solape entre aspersores y los rincones que
quedan secos. No es una capa nueva en el GeoPackage: es la misma tabla de
nodos, filtrada a los emisores, con un símbolo que dibuja alrededor de cada
uno un círculo del radio que da el catálogo para ese modelo. Así se guarda
con el proyecto, sigue a la red cuando se mueve o se redibuja un lateral, y
borrarla del panel de capas no toca ningún dato.

El radio es el de la ficha, a la presión nominal (`Emisor.radio_m`). El viento
lo acorta, y una presión por debajo de la nominal también; el círculo es el
mojado ideal, no el eficaz. Los emisores sin radio en el catálogo (goteros)
no se dibujan.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple  # noqa: F401

NOMBRE_CAPA = "Radio de mojado"
#: propiedad que marca la capa, para encontrarla aunque se le cambie el nombre
PROPIEDAD = "agroft_hidraulica/radio_mojado"
CAMPO_EMISOR = "emisor"
CAMPO_TIPO = "tipo"

AZUL = (31, 120, 180)
OPACIDAD_RELLENO = 34          # de 255: cuatro círculos encima aún dejan ver el mapa
OPACIDAD_BORDE = 170


def radios_del_catalogo(emisores: Iterable) -> Dict[str, float]:
    """{nombre del modelo: radio en m} de los emisores que mojan un círculo."""
    radios: Dict[str, float] = {}
    for e in emisores:
        r = float(getattr(e, "radio_m", 0.0) or 0.0)
        nombre = str(getattr(e, "nombre", "") or "").strip()
        if r > 0 and nombre:
            radios[nombre] = r
    return radios


def _literal(texto: str) -> str:
    return "'" + texto.replace("'", "''") + "'"


def expresion_radio(radios: Dict[str, float]) -> str:
    """CASE con el radio de cada modelo, por el nombre guardado en el nodo."""
    if not radios:
        return "0"
    # QGIS no tiene el CASE simple («CASE x WHEN 'a'»): cada rama lleva su condición
    casos = " ".join(f'WHEN trim("{CAMPO_EMISOR}") = {_literal(n)} THEN {r:g}'
                     for n, r in sorted(radios.items()))
    return f"CASE {casos} ELSE 0 END"


def expresion_geometria(radios: Dict[str, float]) -> str:
    """La geometría que dibuja el símbolo: el círculo, o nada si no hay radio."""
    r = expresion_radio(radios)
    return f"if(({r}) > 0, buffer($geometry, {r}, 36), NULL)"


def filtro() -> str:
    return f"\"{CAMPO_TIPO}\" = 'emisor'"


def contar(nombres_en_red: Iterable[str], radios: Dict[str, float]) -> Tuple[int, int, List[str]]:
    """(con radio, sin radio, modelos sin radio) entre los emisores de la red."""
    con = sin = 0
    faltan = set()
    for n in nombres_en_red:
        n = str(n or "").strip()
        if n in radios:
            con += 1
        else:
            sin += 1
            if n:
                faltan.add(n)
    return con, sin, sorted(faltan)


# ---------------------------------------------------------------------------
# QGIS
# ---------------------------------------------------------------------------


def buscar(proyecto=None):
    """La capa de radio de mojado del proyecto, o None."""
    from qgis.core import QgsProject

    proyecto = proyecto or QgsProject.instance()
    for capa in proyecto.mapLayers().values():
        try:
            if capa.customProperty(PROPIEDAD):
                return capa
        except (AttributeError, RuntimeError):
            continue
    return None


def _simbolo(radios: Dict[str, float]):
    from qgis.core import (
        QgsFillSymbol,
        QgsGeometryGeneratorSymbolLayer,
        QgsMarkerSymbol,
    )
    from qgis.PyQt.QtGui import QColor

    relleno = QgsFillSymbol.createSimple({"outline_width": "0.26", "outline_width_unit": "MM"})
    capa_relleno = relleno.symbolLayer(0)
    capa_relleno.setFillColor(QColor(*AZUL, OPACIDAD_RELLENO))
    capa_relleno.setStrokeColor(QColor(*AZUL, OPACIDAD_BORDE))
    generador = QgsGeometryGeneratorSymbolLayer.create({
        "geometryModifier": expresion_geometria(radios),
    })
    try:
        from qgis.core import Qgis
        generador.setSymbolType(Qgis.SymbolType.Fill)
    except (AttributeError, ImportError):
        generador.setSymbolType(2)           # QgsSymbol.Fill en QGIS 3
    generador.setSubSymbol(relleno)
    simbolo = QgsMarkerSymbol()
    simbolo.changeSymbolLayer(0, generador)
    # sin setColor(): pintaría el relleno de azul opaco y taparía el mapa
    return simbolo


def aplicar_estilo(capa, radios: Dict[str, float]) -> None:
    from qgis.core import QgsSingleSymbolRenderer

    capa.setRenderer(QgsSingleSymbolRenderer(_simbolo(radios)))
    capa.triggerRepaint()


def mostrar(capa_nodos, emisores, proyecto=None) -> Tuple[Optional[object], List[str], str]:
    """Pone (o pone al día) la capa y la deja visible.

    Devuelve (capa, mensajes, nivel). Si ya estaba, se le rehace el símbolo
    con el catálogo de ahora: un radio cambiado en el catálogo se ve al
    volver a pedirla.
    """
    from qgis.core import QgsProject, QgsVectorLayer

    proyecto = proyecto or QgsProject.instance()
    radios = radios_del_catalogo(emisores)
    nombres = []
    try:
        i_tipo = capa_nodos.fields().indexOf(CAMPO_TIPO)
        i_em = capa_nodos.fields().indexOf(CAMPO_EMISOR)
        if i_tipo >= 0 and i_em >= 0:
            nombres = [f[CAMPO_EMISOR] for f in capa_nodos.getFeatures()
                       if f[CAMPO_TIPO] == "emisor"]
    except (AttributeError, RuntimeError):
        nombres = []
    con, sin, faltan = contar(nombres, radios)
    if not nombres:
        return None, ["La red no tiene emisores: no hay radios de mojado que dibujar."], "aviso"
    if con == 0:
        return None, [
            "Ninguno de los emisores de la red tiene radio de mojado en el catálogo "
            "(los goteros no lo tienen). Póngalo en Configurar emisores ▸ catálogo, "
            "columna «Radio (m)»."], "aviso"

    capa = buscar(proyecto)
    nueva = capa is None
    if nueva:
        capa = QgsVectorLayer(capa_nodos.source(), NOMBRE_CAPA, capa_nodos.providerType())
        if not capa.isValid():
            return None, ["No se pudo abrir la capa de nodos para dibujar los radios."], "error"
        capa.setSubsetString(filtro())
        capa.setCustomProperty(PROPIEDAD, True)
        try:
            capa.setCrs(capa_nodos.crs())
        except (AttributeError, RuntimeError):
            pass
    aplicar_estilo(capa, radios)
    raiz = proyecto.layerTreeRoot()
    if nueva:
        proyecto.addMapLayer(capa, False)
        _insertar_bajo_la_red(raiz, capa, capa_nodos)
    nodo = raiz.findLayer(capa.id())
    if nodo is not None:
        nodo.setItemVisibilityChecked(True)
        try:
            nodo.setItemVisibilityCheckedParentRecursive(True)
        except AttributeError:
            pass

    medidas = sorted(set(radios[n.strip()] for n in nombres if str(n or "").strip() in radios))
    texto_r = ", ".join(f"{r:g} m" for r in medidas)
    msgs = [f"Radio de mojado de {con} emisor(es), {texto_r} según el catálogo, a la presión "
            "nominal. El viento lo acorta: el círculo es el mojado ideal."]
    if sin:
        msgs.append(f"{sin} emisor(es) sin radio en el catálogo no se dibujan"
                    + (f" ({', '.join(faltan[:4])})" if faltan else "") + ".")
    msgs.append("Para quitarla, apague o borre la capa «Radio de mojado»: no toca la red.")
    return capa, msgs, "ok"


def _insertar_bajo_la_red(raiz, capa, capa_nodos) -> None:
    """Justo debajo de la última capa de la red (nodos o tramos) de su grupo.

    Los círculos son grandes y semitransparentes: encima de las tuberías las
    taparían; debajo de la red y encima del fondo se ven las dos cosas.
    """
    nodo_red = raiz.findLayer(capa_nodos.id())
    if nodo_red is None:
        raiz.insertLayer(0, capa)
        return
    padre = nodo_red.parent() or raiz
    hijos = padre.children()
    indice = hijos.index(nodo_red)
    for i, h in enumerate(hijos):
        try:
            otra = h.layer()
        except AttributeError:
            continue
        if otra is not None and "layername=red_tramos" in (otra.source() or ""):
            indice = max(indice, i)
    padre.insertLayer(indice + 1, capa)


def ocultar(proyecto=None) -> bool:
    """Apaga la capa si está. True si había algo que apagar."""
    from qgis.core import QgsProject

    proyecto = proyecto or QgsProject.instance()
    capa = buscar(proyecto)
    if capa is None:
        return False
    nodo = proyecto.layerTreeRoot().findLayer(capa.id())
    if nodo is None or not nodo.isVisible():
        return False
    nodo.setItemVisibilityChecked(False)
    return True
