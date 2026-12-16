"""El plano del proyecto como composición de impresión de QGIS.

Lo que va en cada sitio lo decide `core.plano`; aquí solo se crean los
elementos de la composición. Queda en el Administrador de composiciones del
proyecto con el nombre que se le dé, se abre en el diseñador y se puede
retocar y exportar a PDF desde ahí como cualquier otra.

Se usa solo la API que comparten QGIS 3.28 y QGIS 4: posiciones y tamaños en
milímetros (la unidad por defecto de QgsLayoutPoint y QgsLayoutSize) y los
enumerados buscados por nombre con `compat.buscar_enum`.
"""

from __future__ import annotations

from ..core.registro import silenciado

import os
import tempfile
import time
from typing import Optional, Sequence

from qgis.core import (
    QgsCoordinateTransform,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsPrintLayout,
    QgsProject,
    QgsRectangle,
)

from ..compat import buscar_enum
from ..core import plano as plano_mod

FLECHA_NORTE = ":/images/north_arrows/layout_default_north_arrow.svg"


def _colocar(item, caja: plano_mod.Caja, hoja: int = 0):
    if hoja:
        item.attemptMove(QgsLayoutPoint(caja.x, caja.y), True, False, hoja)
    else:
        item.attemptMove(QgsLayoutPoint(caja.x, caja.y))
    item.attemptResize(QgsLayoutSize(caja.ancho, caja.alto))


def _etiqueta(layout, texto: str, caja: plano_mod.Caja, marco: bool = False, hoja: int = 0):
    item = QgsLayoutItemLabel(layout)
    modo = buscar_enum(QgsLayoutItemLabel, "ModeHtml")
    if modo is not None:
        item.setMode(modo)
    item.setText(texto)
    item.setFrameEnabled(marco)
    layout.addLayoutItem(item)
    _colocar(item, caja, hoja)
    return item


def _laminas(lamina: str, hojas: int) -> list:
    """El rótulo de lámina de cada hoja: «1 de 1» con dos hojas pasa a «1 de 2»,
    «2 de 2»; uno escrito a mano («L-03») se repite con «(2/2)»."""
    import re

    if hojas <= 1:
        return [lamina]
    m = re.match(r"^\s*(\d+)\s+de\s+(\d+)\s*$", lamina or "")
    if m and m.group(1) == "1" and m.group(2) == "1":
        return [f"{i} de {hojas}" for i in range(1, hojas + 1)]
    return [lamina] + [f"{lamina} ({i}/{hojas})" for i in range(2, hojas + 1)]


def _html_cuadro(cuadros: dict, clase: str, pt: float, trozo=None, ultimo: bool = True,
                 titulo: Optional[str] = None) -> str:
    """El HTML de un cuadro (o de un trozo), compacto o completo."""
    from ..core import cuadros_plano as cp

    compacto = cuadros.get("compacto", True)
    if clase == "programacion":
        prog = cuadros["programacion"]
        fn = cp.programacion_compacta_html if compacto else cp.programacion_html
        return fn(prog, pt, turnos=trozo, con_total=ultimo,
                  titulo=titulo or "Programación de riego")
    filas = cuadros.get("diseno") or []
    if compacto:
        return cp.diseno_compacto_html(trozo if trozo is not None else filas, pt,
                                       titulo=titulo or "Diseño hidráulico", todas=filas)
    return cp.diseno_html(trozo if trozo is not None else filas, pt,
                          titulo=titulo or "Diseño hidráulico")


def _medidas(cuadros: dict):
    """[(clase, renglones, columnas)] de los cuadros que hay."""
    from ..core import cuadros_plano as cp

    prog, filas = cuadros.get("programacion"), cuadros.get("diseno") or []
    compacto = cuadros.get("compacto", True)
    rp, rd = cp.renglones(prog, filas, compacto)
    colp, cold = cp.columnas(filas, compacto)
    return [(c, r, k) for c, r, k in (("programacion", rp, colp), ("diseno", rd, cold)) if r]


def _cuadros_en_franja(layout, cuadros: dict, caja: plano_mod.Caja) -> None:
    """La programación y el diseño hidráulico bajo el mapa, apilados o lado a
    lado, y a la derecha el plano pequeño de turnos si se pidió."""
    from ..core import cuadros_plano as cp

    ub = cuadros["ubicacion"]
    turnos = cuadros.get("mapa_turnos")
    caja, caja_t = plano_mod.repartir_franja(caja, bool(turnos))
    if caja_t is not None:
        _plano_turnos(layout, caja_t, turnos)
    partes = _medidas(cuadros)
    if not partes:
        return
    if len(partes) == 1:
        _etiqueta(layout, _html_cuadro(cuadros, partes[0][0], ub.letra), caja)
        return
    if ub.lado_a_lado:
        total = sum(k for _c, _r, k in partes)
        x = caja.x
        util = caja.ancho - plano_mod.SEPARACION
        for clase, _r, k in partes:
            ancho = util * k / total
            _etiqueta(layout, _html_cuadro(cuadros, clase, ub.letra),
                      plano_mod.Caja(x, caja.y, ancho, caja.alto))
            x += ancho + plano_mod.SEPARACION
        return
    y = caja.y
    for clase, r, _k in partes:
        alto = cp.alto_mm(r, ub.letra)
        _etiqueta(layout, _html_cuadro(cuadros, clase, ub.letra),
                  plano_mod.Caja(caja.x, y, caja.ancho, alto))
        y += alto + 2.0


def _area_hojas(papel: str, con_membrete: bool):
    """(ancho de los cuadros, alto útil, cajetín) en las hojas de cuadros: los
    cuadros a la izquierda, a toda la altura; a la derecha, en la columna del
    cajetín, el plano de turnos arriba y el cajetín abajo."""
    ancho, alto = plano_mod.PAPELES.get(papel, plano_mod.PAPELES["A3"])
    m, sep = plano_mod.MARGEN, plano_mod.SEPARACION
    ref = plano_mod.disposicion(papel, False, False, membrete=con_membrete)
    cajetin = ref["cajetin"]
    return cajetin.x - sep - m, alto - 2 * m - 12.0, cajetin


def letra_hojas(cuadros: dict, util: float, ancho_c: float) -> float:
    """La letra más grande (de 9 a la de la franja) con que los cuadros
    ocupan las mismas hojas que con la chica y caben a lo ancho: en una hoja
    aparte sobra sitio y no hace falta letra de franja."""
    from ..core import cuadros_plano as cp

    base = cuadros["ubicacion"].letra
    compacto = cuadros.get("compacto", True)
    prog, filas = cuadros.get("programacion"), cuadros.get("diseno") or []
    n0 = len(cp.partir_en_hojas(prog, filas, util, base, compacto))
    cols = max((k for _c, _r, k in _medidas(cuadros)), default=0)
    pt = 9.0
    while pt > base + 1e-9:
        if (cp.ancho_minimo(cols, pt) <= ancho_c
                and len(cp.partir_en_hojas(prog, filas, util, pt, compacto)) <= n0):
            return pt
        pt -= 0.5
    return base


def _hojas_de_cuadros(layout, cuadros: dict, papel: str, titulo: str, autor: str,
                      escala: int, laminas: list, membrete=None) -> int:
    """Hojas más de la composición con los cuadros que no caben bajo el mapa:
    título, cuadros a la izquierda y, en la columna de la derecha, el plano de
    turnos (en la primera hoja) y el cajetín. Devuelve cuántas."""
    from qgis.core import QgsLayoutItemPage

    from ..core import cuadros_plano as cp

    ancho, alto = plano_mod.PAPELES.get(papel, plano_mod.PAPELES["A3"])
    m, sep = plano_mod.MARGEN, plano_mod.SEPARACION
    con_membrete = membrete is not None and not membrete.vacio
    ancho_c, util, cajetin = _area_hojas(papel, con_membrete)
    titulo_alto = 12.0
    arriba = m + titulo_alto
    compacto = cuadros.get("compacto", True)
    prog = cuadros.get("programacion")
    todas = cuadros.get("diseno") or []
    turnos = cuadros.get("mapa_turnos")
    pt = letra_hojas(cuadros, util, ancho_c)
    hojas = cp.partir_en_hojas(prog, todas, util, pt, compacto)
    for i, hoja in enumerate(hojas, start=1):
        pagina = QgsLayoutItemPage(layout)
        pagina.setPageSize(QgsLayoutSize(ancho, alto))
        layout.pageCollection().addPage(pagina)
        _etiqueta(layout,
                  f"<span style='font-family:sans-serif;font-size:15pt;font-weight:bold'>"
                  f"{_esc(titulo)}</span><span style='font-family:sans-serif;font-size:10pt'>"
                  " · programación de riego y diseño hidráulico</span>",
                  plano_mod.Caja(m, m, ancho_c, titulo_alto - 2.0), hoja=i)
        y = arriba
        for clase, trozo in hoja:
            if clase == "programacion":
                ultimo = trozo[-1] is prog.turnos[-1]
                cont = "" if trozo[0] is prog.turnos[0] else " (continuación)"
                texto = _html_cuadro(cuadros, clase, pt, trozo, ultimo,
                                     "Programación de riego" + cont)
                if compacto:
                    r = len(trozo) + (1 if ultimo else 0) + 1
                else:
                    r = max(5, sum(max(1, len(t.unidades)) for t in trozo) + (1 if ultimo else 0))
            else:
                cont = "" if trozo[0] is todas[0] else " (continuación)"
                texto = _html_cuadro(cuadros, clase, pt, trozo, True, "Diseño hidráulico" + cont)
                partes = cp.partes_diseno(todas) if compacto else 1
                r = -(-len(trozo) // partes) + (1 if compacto else 0)
            h = cp.alto_mm(r, pt) + 2.0
            _etiqueta(layout, texto, plano_mod.Caja(m, y, ancho_c, h), hoja=i)
            y += h + sep
        if turnos and i == 1:
            n_t = len(turnos.get("turnos") or [])
            k = max(0.7, min(1.2, cajetin.ancho / 90.0))
            alto_t = min(cajetin.y - sep - arriba,
                         cajetin.ancho * 0.9 + (n_t * 5.2 + 5.0) * k + 1.0)
            _plano_turnos(layout, plano_mod.Caja(cajetin.x, arriba, cajetin.ancho, alto_t),
                          turnos, hoja=i)
        _cajetin(layout, cajetin, titulo, "Programación de riego y diseño hidráulico", autor,
                 escala, laminas[min(i, len(laminas) - 1)], membrete, hoja=i)
    return len(hojas)


#: marca de las capas del plano de turnos (otra instancia de las de la red)
PROPIEDAD_TURNOS = "agroft_plano_turnos"
FILTRO_MATRIZ = "\"tipo\" NOT IN ('lateral', 'portalateral')"


def _capas_turnos(capa, tramos, cuantos: int, proyecto) -> list:
    """Las capas del plano de turnos: otra instancia de la de subunidades y de
    la de tramos (las mismas tablas, no se copia nada), con su propio estilo.

    No se usan sobrecargas de estilo del mapa: el mapa grande ya sobrecarga el
    estilo de esas capas, y dos mapas que sobrecargan la misma capa a la vez
    (al dibujarse en el diseñador) hacían caer QGIS (0.111.1). Quedan en el
    grupo del plano de obra, apagadas, y se reutilizan al rehacer el plano."""
    from qgis.core import QgsLineSymbol, QgsSingleSymbolRenderer, QgsVectorLayer

    from . import rotulos_plano as rp
    from . import turnos as turnos_gis

    salida = []
    for origen, clave, nombre, filtro in ((tramos, "matriz", "Plano · matriz", FILTRO_MATRIZ),
                                          (capa, "turnos", "Plano · turnos", "")):
        if origen is None:
            continue
        ya = next((c for c in proyecto.mapLayers().values()
                   if c.customProperty(PROPIEDAD_TURNOS) == clave), None)
        if ya is not None and ya.source() != origen.source():
            proyecto.removeMapLayer(ya.id())
            ya = None
        if ya is None:
            ya = QgsVectorLayer(origen.source(), nombre, origen.providerType())
            if not ya.isValid():
                continue
            ya.setCustomProperty(PROPIEDAD_TURNOS, clave)
            proyecto.addMapLayer(ya, False)
            nodo = rp._grupo_del_plano(proyecto.layerTreeRoot()).addLayer(ya)
            if nodo is not None:
                nodo.setItemVisibilityChecked(False)
        else:
            ya.reload()
        if filtro:
            ya.setSubsetString(filtro)
            sim = QgsLineSymbol.createSimple({"color": "#4b5563", "width": "0.25",
                                              "width_unit": "MM"})
            ya.setRenderer(QgsSingleSymbolRenderer(sim))
        else:
            renderer = turnos_gis.renderer_turnos(cuantos, borde="0.2")
            if renderer is not None:
                ya.setRenderer(renderer)
        salida.append(ya)
    return salida


def _plano_turnos(layout, caja: plano_mod.Caja, datos: dict, hoja: int = 0) -> None:
    """Un plano pequeño de las subunidades con el color de su turno, la red
    matriz en gris y una leyenda con las subunidades de cada turno."""
    capa = datos.get("capa")
    lista = datos.get("turnos") or []
    if capa is None or not lista:
        return
    k = max(0.7, min(1.2, caja.ancho / 90.0))
    alto_ley = min(caja.alto * 0.45, (len(lista) * 5.2 + 5.0) * k)
    caja_mapa = plano_mod.Caja(caja.x, caja.y, caja.ancho, caja.alto - alto_ley - 1.0)
    proyecto = layout.project()
    capas = _capas_turnos(capa, datos.get("tramos"), max(n for n, _t in lista), proyecto)
    if not capas:
        return
    mapa = QgsLayoutItemMap(layout)
    mapa.setFrameEnabled(True)
    layout.addLayoutItem(mapa)
    _colocar(mapa, caja_mapa, hoja)
    if proyecto.crs().isValid():
        mapa.setCrs(proyecto.crs())
    mapa.setLayers(capas)
    mapa.setKeepLayerSet(True)
    ext = extension([capa], proyecto)
    if ext is not None:
        ext.scale(1.06)
        mapa.zoomToExtent(ext)
    # la leyenda: un cuadro de color por turno con sus subunidades
    from ..core.presentacion import COLORES_TURNO

    letra = f"font-family:sans-serif;font-size:{6.5 * k:.1f}pt"
    filas = []
    for numero, texto in lista:
        color = COLORES_TURNO[(numero - 1) % len(COLORES_TURNO)]
        filas.append(f"<tr><td width='9%' style='background:{color};border:0.5px solid #333'>"
                     f"&nbsp;</td><td style='{letra};padding-left:3px'><b>T{numero}</b> "
                     f"{_esc(texto)}</td></tr>")
    _etiqueta(layout,
              f"<div style='{letra};font-weight:bold'>Plano de turnos</div>"
              f"<table cellspacing='1' width='100%'>{''.join(filas)}</table>",
              plano_mod.Caja(caja.x, caja_mapa.y + caja_mapa.alto + 1.0, caja.ancho, alto_ley),
              hoja=hoja)


def _cajetin(layout, caja: plano_mod.Caja, proyecto: str, contenido: str, autor: str,
             escala: int, lamina: str, membrete=None, hoja: int = 0) -> None:
    """El cajetín simple o, con datos, el membrete académico con su logo."""
    if membrete is None or membrete.vacio:
        _etiqueta(layout, plano_mod.cajetin_html(proyecto, contenido, autor, escala, lamina),
                  caja, marco=True, hoja=hoja)
        return
    p1, p2, p3 = plano_mod.partes_membrete(caja)
    logo_ok = bool(membrete.logo and os.path.isfile(membrete.logo))
    cab, centro, pie = plano_mod.membrete_html(
        membrete if logo_ok else plano_mod.Membrete(**{**membrete.a_dict(), "logo": ""}),
        proyecto, contenido, escala, lamina, caja.ancho, altos=(p1.alto, p2.alto))
    logo = membrete.logo if membrete.logo and os.path.isfile(membrete.logo) else ""
    if logo:
        lado = p1.alto - 3.0
        img = QgsLayoutItemPicture(layout)
        img.setPicturePath(logo)
        layout.addLayoutItem(img)
        _colocar(img, plano_mod.Caja(p1.x + 1.5, p1.y + 1.5, lado, lado), hoja)
        # el marco va en su propia etiqueta vacía para que cubra también el logo
        marco = _etiqueta(layout, "", p1, marco=True, hoja=hoja)
        marco.setZValue(img.zValue() - 1)
        _etiqueta(layout, cab, plano_mod.Caja(p1.x + lado + 2.0, p1.y,
                                              p1.ancho - lado - 2.5, p1.alto), hoja=hoja)
    else:
        _etiqueta(layout, cab, p1, marco=True, hoja=hoja)
    _etiqueta(layout, centro, p2, marco=True, hoja=hoja)
    _etiqueta(layout, pie, p3, hoja=hoja)


#: Los laterales en el plano de obra: finos y de color suave, de fondo. Las
#: demás tuberías van con grosor y color por diámetro (`core.plano.clases_de_diametro`).
LATERAL_DE_OBRA = ("lateral", "Lateral", "#a8d5a2", 0.13)
#: Nudos que no se dibujan en el plano de obra: los emisores (el final de cada
#: lateral) y las uniones; quedan fuente, hidrantes, válvulas y tanques.
NUDOS_OCULTOS = ("emisor", "union")


def _estilo_xml(capa, renderer) -> str:
    """El estilo de la capa con ese renderer, sin dejárselo puesto."""
    from qgis.core import QgsMapLayerStyle

    original = capa.renderer().clone() if capa.renderer() is not None else None
    capa.setRenderer(renderer)
    estilo = QgsMapLayerStyle()
    estilo.readFromLayer(capa)
    if original is not None:
        capa.setRenderer(original)
    return estilo.xmlData()


#: El límite de las subunidades en el plano: fino, discontinuo y suave, para
#: que no compita con las tuberías.
LIMITE_SUBUNIDAD = {"color": "0,0,0,0", "style": "no", "outline_color": "120,150,120,255",
                    "outline_width": "0.25", "outline_width_unit": "MM",
                    "outline_style": "dash"}


def estilos_de_obra(capa_tramos, capa_nodos, capa_sectores=None, catalogo=None) -> dict:
    """{id de capa: estilo} para el mapa del plano: tuberías con grosor y color
    por diámetro (en la leyenda, uno por diámetro), laterales finos, y sin los
    puntos de los emisores. Las capas de trabajo no
    cambian: el estilo se le da solo al mapa de la composición."""
    from qgis.core import QgsLineSymbol, QgsRuleBasedRenderer

    from . import resultados as res_mod

    salida = {}
    if capa_tramos is not None:
        raiz = QgsRuleBasedRenderer.Rule(None)
        try:
            raiz.appendChild(res_mod._regla_bomba())
            raiz.appendChild(res_mod._regla_valvula())
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        # grosor y color por diámetro (sin los laterales), del mayor al menor
        tuberias = []
        for f in capa_tramos.getFeatures():
            if str(f["tipo"] or "") in ("lateral", "bomba", "valvula"):
                continue
            try:
                tuberias.append((f["material"] or "", f["clase"] or "", f["nominal"] or "",
                                 float(f["di_mm"] or 0.0)))
            except (KeyError, TypeError, ValueError):
                continue
        exteriores = {}
        for t in getattr(catalogo, "tuberias", None) or []:
            exteriores[(t.material, t.clase, t.nominal)] = float(t.de_mm or 0.0)
        for cd in plano_mod.clases_de_diametro(tuberias, exteriores):
            sim = QgsLineSymbol.createSimple({"color": cd.color, "width": str(cd.ancho_mm),
                                              "width_unit": "MM", "capstyle": "round",
                                              "joinstyle": "round"})
            raiz.appendChild(QgsRuleBasedRenderer.Rule(sim, 0, 0, cd.filtro, cd.etiqueta))
        _tipo, etiqueta, color, ancho = LATERAL_DE_OBRA
        sim = QgsLineSymbol.createSimple({"color": color, "width": str(ancho), "width_unit": "MM"})
        raiz.appendChild(QgsRuleBasedRenderer.Rule(sim, 0, 0, "\"tipo\" = 'lateral'", etiqueta))
        # lo que no tenga diámetro conocido, en gris
        otro = QgsLineSymbol.createSimple({"color": "#555555", "width": "0.5", "width_unit": "MM"})
        resto = QgsRuleBasedRenderer.Rule(otro, 0, 0, "", "Otras tuberías")
        resto.setIsElse(True)
        raiz.appendChild(resto)
        salida[capa_tramos.id()] = _estilo_xml(capa_tramos, QgsRuleBasedRenderer(raiz))
    if capa_sectores is not None:
        from qgis.core import QgsFillSymbol, QgsSingleSymbolRenderer

        sim = QgsFillSymbol.createSimple(LIMITE_SUBUNIDAD)
        salida[capa_sectores.id()] = _estilo_xml(capa_sectores, QgsSingleSymbolRenderer(sim))
    if capa_nodos is not None and capa_nodos.renderer() is not None:
        convertido = QgsRuleBasedRenderer.convertFromRenderer(capa_nodos.renderer())
        if convertido is not None:
            lista = ", ".join(f"'{t}'" for t in NUDOS_OCULTOS)
            filtro = QgsRuleBasedRenderer.Rule(None, 0, 0, f"\"tipo\" NOT IN ({lista})", "")
            vieja = convertido.rootRule()
            for hijo in list(vieja.children()):
                # fuera también de la leyenda: las reglas de emisores, uniones y «otros»
                expr = (hijo.filterExpression() or "").lower()
                if hijo.isElse() or any(f"'{t}'" in expr for t in NUDOS_OCULTOS):
                    continue
                filtro.appendChild(hijo.clone())
            raiz = QgsRuleBasedRenderer.Rule(None)
            raiz.appendChild(filtro)
            salida[capa_nodos.id()] = _estilo_xml(capa_nodos, QgsRuleBasedRenderer(raiz))
    return salida


def _letra_leyenda(leyenda) -> None:
    """Letra de 8 pt en los elementos y 9 en los grupos, y símbolos más bajos."""
    from qgis.core import QgsLegendStyle
    from qgis.PyQt.QtGui import QFont

    for estilo, puntos in (("Title", 11), ("Group", 9), ("Subgroup", 9), ("SymbolLabel", 8)):
        clave = buscar_enum(QgsLegendStyle, estilo)
        if clave is None:
            continue
        try:
            st = leyenda.style(clave)
            fmt = st.textFormat()
            fuente = QFont(fmt.font())
            fmt.setFont(fuente)
            fmt.setSize(puntos)
            st.setTextFormat(fmt)
            leyenda.setStyle(clave, st)
        except Exception:  # noqa: BLE001  versiones sin textFormat: se queda como está
            try:
                fuente = leyenda.styleFont(clave)
                fuente.setPointSizeF(puntos)
                leyenda.setStyleFont(clave, fuente)
            except Exception:  # noqa: BLE001
                silenciado()
                pass
    try:
        leyenda.setSymbolHeight(3.0)
        leyenda.setSymbolWidth(8.0)
    except AttributeError:
        pass


def extension(capas, proyecto=None) -> Optional[QgsRectangle]:
    """La caja que ocupan las capas, en el SRC del proyecto."""
    proyecto = proyecto or QgsProject.instance()
    caja = None
    for capa in capas:
        if capa is None:
            continue
        try:
            ext = capa.extent()
            if ext.isEmpty():
                continue
            if capa.crs() != proyecto.crs() and proyecto.crs().isValid():
                ext = QgsCoordinateTransform(capa.crs(), proyecto.crs(), proyecto) \
                    .transformBoundingBox(ext)
        except Exception:  # noqa: BLE001  una capa rara no tumba el plano
            silenciado()
            continue
        if caja is None:
            caja = QgsRectangle(ext)
        else:
            caja.combineExtentWith(ext)
    return caja


def crear(
    nombre: str,
    capas_mapa: Sequence,
    capas_leyenda: Sequence,
    proyecto_titulo: str,
    autor: str,
    red=None,
    papel: str = "A3",
    imagen_perfil: str = "",
    lamina: str = "1 de 1",
    proyecto=None,
    escala: int = 0,
    capas_visibles: Optional[Sequence] = None,
    con_clave: bool = False,
    estilos: Optional[dict] = None,
    agronomia: Optional[Sequence] = None,
    cuadros: Optional[dict] = None,
    membrete=None,
) -> QgsPrintLayout:
    """Arma la composición y la deja en el proyecto. Devuelve la composición.

    `escala`: la del plano, si ya se eligió (los rótulos de obra se colocan
    con ella); 0 para la normalizada en que cabe la red.
    `capas_visibles`: las capas que muestra el mapa, de arriba abajo; sin
    ellas, las visibles en el proyecto (con la foto y los resultados, si están).
    `con_clave`: la explicación de los rótulos de obra sobre el cuadro.
    `estilos`: {id de capa: estilo} solo para el mapa (ver `estilos_de_obra`).
    `agronomia`: las secciones del resumen agronómico (`core.agronomia.resumen`);
    con ellas el cuadro va en una columna junto al mapa.
    `cuadros`: {"programacion": core.cuadros_plano.Programacion o None,
    "diseno": [FilaDiseno], "ubicacion": Ubicacion}; en una franja bajo el
    mapa si caben, o en hojas más de la composición. Con "compacto", los
    cuadros cortos (un renglón por turno; en el diseño, lo común aparte) y con
    "mapa_turnos" ({"capa", "tramos", "turnos": [(número, texto)]}) el plano
    pequeño de turnos junto a ellos.
    `membrete`: un `core.plano.Membrete`; con datos, el cajetín es el membrete
    académico (institución, curso, docente, integrantes y logo).
    """
    proyecto = proyecto or QgsProject.instance()
    gestor = proyecto.layoutManager()
    vieja = gestor.layoutByName(nombre)
    if vieja is not None:
        gestor.removeLayout(vieja)

    layout = QgsPrintLayout(proyecto)
    layout.initializeDefaults()
    layout.setName(nombre)
    ancho, alto = plano_mod.PAPELES.get(papel, plano_mod.PAPELES["A3"])
    layout.pageCollection().page(0).setPageSize(QgsLayoutSize(ancho, alto))
    ub = (cuadros or {}).get("ubicacion")
    hay_cuadros = bool(cuadros) and ub is not None and bool(
        cuadros.get("programacion") or cuadros.get("diseno"))
    franja = ub.alto if hay_cuadros and ub.en_franja else 0.0
    con_membrete = membrete is not None and not membrete.vacio
    cajas = plano_mod.disposicion(papel, con_perfil=bool(imagen_perfil),
                                  con_agronomia=bool(agronomia), franja_mm=franja,
                                  membrete=con_membrete)
    laminas = [lamina]
    if hay_cuadros and not ub.en_franja:
        from ..core import cuadros_plano as cp

        ancho_c, util, _cajetin_h = _area_hojas(papel, con_membrete)
        n = len(cp.partir_en_hojas(cuadros.get("programacion"), cuadros.get("diseno") or [],
                                   util, letra_hojas(cuadros, util, ancho_c),
                                   cuadros.get("compacto", True)))
        laminas = _laminas(lamina, 1 + n)

    # --- mapa -------------------------------------------------------------
    mapa = QgsLayoutItemMap(layout)
    mapa.setFrameEnabled(True)
    layout.addLayoutItem(mapa)
    _colocar(mapa, cajas["mapa"])
    if proyecto.crs().isValid():
        mapa.setCrs(proyecto.crs())
    if capas_visibles:
        mapa.setLayers([c for c in capas_visibles if c is not None])
        mapa.setKeepLayerSet(True)
    if estilos:
        # el estilo del plano de obra va en el mapa, no en las capas de trabajo
        mapa.setLayerStyleOverrides(estilos)
        mapa.setKeepLayerStyles(True)
    caja = extension(capas_mapa, proyecto)
    escala = int(escala or 0)
    if caja is not None:
        mapa.zoomToExtent(caja)
        if not proyecto.crs().isGeographic():
            escala = escala or plano_mod.escala_para(caja.width(), caja.height(), cajas["mapa"])
            mapa.setScale(escala)
    if not escala:
        escala = int(round(mapa.scale()))

    # --- título -------------------------------------------------------------
    _etiqueta(layout,
              f"<span style='font-family:sans-serif;font-size:15pt;font-weight:bold'>"
              f"{_esc(proyecto_titulo)}</span>"
              "<span style='font-family:sans-serif;font-size:10pt'> · red de riego</span>",
              cajas["titulo"])

    # --- leyenda ------------------------------------------------------------
    leyenda = QgsLayoutItemLegend(layout)
    leyenda.setTitle("Leyenda")
    leyenda.setLinkedMap(mapa)
    try:
        # QGIS 4: setSyncMode(Manual); setAutoUpdateModel quedó obsoleto (avisa
        # en QGIS 4.4). En 3.x solo existe el viejo
        try:
            from qgis.core import Qgis

            modo = getattr(getattr(Qgis, "LegendSyncMode", None), "Manual", None)
        except ImportError:
            modo = None
        if modo is not None and hasattr(leyenda, "setSyncMode"):
            leyenda.setSyncMode(modo)
        else:
            leyenda.setAutoUpdateModel(False)
        raiz = leyenda.model().rootGroup()
        raiz.clear()
        for capa in capas_leyenda:
            if capa is not None:
                raiz.addLayer(capa)
    except Exception:  # noqa: BLE001  sin poder filtrar, la leyenda sale entera
        silenciado()
        pass
    if estilos:
        # la leyenda, con los mismos estilos que el mapa del plano
        try:
            leyenda.model().setLayerStyleOverrides(estilos)
            for capa in capas_leyenda:
                nodo = leyenda.model().rootGroup().findLayer(capa.id()) if capa is not None else None
                if nodo is not None:
                    leyenda.model().refreshLayerLegend(nodo)
        except Exception:  # noqa: BLE001
            silenciado()
            pass
    if estilos:
        # una línea por diámetro alarga la leyenda: solo lo que hay en el mapa,
        # y con letra más chica
        try:
            leyenda.setLegendFilterByMapEnabled(True)
        except AttributeError:
            pass
        _letra_leyenda(leyenda)
    leyenda.setResizeToContents(False)
    leyenda.setFrameEnabled(True)
    layout.addLayoutItem(leyenda)
    _colocar(leyenda, cajas["leyenda"])

    # --- norte y escala gráfica -------------------------------------------
    norte = QgsLayoutItemPicture(layout)
    norte.setPicturePath(FLECHA_NORTE)
    try:
        norte.setLinkedMap(mapa)
    except AttributeError:
        pass
    layout.addLayoutItem(norte)
    _colocar(norte, cajas["norte"])

    barra = QgsLayoutItemScaleBar(layout)
    barra.setStyle("Single Box")
    barra.setLinkedMap(mapa)
    barra.applyDefaultSize()
    try:
        barra.setNumberOfSegments(4)
        barra.setNumberOfSegmentsLeft(0)
        segmento = plano_mod.segmento_redondo(cajas["escala_grafica"].ancho, escala, 4)
        if segmento > 0:
            barra.setUnitsPerSegment(segmento)
            barra.setUnitLabel("m")
    except AttributeError:
        pass
    layout.addLayoutItem(barra)
    barra.attemptMove(QgsLayoutPoint(cajas["escala_grafica"].x, cajas["escala_grafica"].y))

    # --- cuadro de tuberías y cajetín -------------------------------------
    if red is not None:
        filas = plano_mod.cuadro_tuberias(red)
        if filas:
            _etiqueta(layout, plano_mod.cuadro_html(
                filas, max_filas=plano_mod.filas_que_caben(cajas["cuadro"].alto, con_clave),
                con_clave=con_clave), cajas["cuadro"])
    _cajetin(layout, cajas["cajetin"], proyecto_titulo,
             "Red de riego: planta y perfil" if imagen_perfil else "Red de riego: planta",
             autor, escala, laminas[0], membrete)
    if "referencia" in cajas and proyecto.crs().isValid():
        crs = proyecto.crs()
        _etiqueta(layout,
                  "<div align='center' style='font-family:sans-serif;font-size:6.5pt'>"
                  f"Sistema de referencia: {_esc(crs.description())} ({_esc(crs.authid())})"
                  "</div>", cajas["referencia"])

    # --- diseño agronómico ------------------------------------------------
    if agronomia and "agronomia" in cajas:
        _etiqueta(layout, plano_mod.cuadro_agronomia_html(agronomia, cajas["agronomia"]),
                  cajas["agronomia"])

    # --- programación de riego y diseño hidráulico ------------------------
    if hay_cuadros:
        if ub.en_franja and "cuadros" in cajas:
            _cuadros_en_franja(layout, cuadros, cajas["cuadros"])
        elif not ub.en_franja:
            _hojas_de_cuadros(layout, cuadros, papel, proyecto_titulo, autor, escala, laminas,
                              membrete)

    # --- perfil -------------------------------------------------------------
    if imagen_perfil and "perfil" in cajas:
        imagen = QgsLayoutItemPicture(layout)
        imagen.setPicturePath(imagen_perfil)
        imagen.setFrameEnabled(True)
        layout.addLayoutItem(imagen)
        _colocar(imagen, cajas["perfil"])

    gestor.addLayout(layout)
    return layout


def ruta_imagen(proyecto=None) -> str:
    """Dónde guardar la imagen del perfil: junto al proyecto si está guardado."""
    proyecto = proyecto or QgsProject.instance()
    carpeta = ""
    try:
        carpeta = proyecto.homePath()
    except (AttributeError, RuntimeError):
        pass
    if not carpeta or not os.path.isdir(carpeta):
        carpeta = tempfile.gettempdir()
    return os.path.join(carpeta, f"agroft_perfil_{time.strftime('%Y%m%d_%H%M%S')}.png")


def _esc(texto: str) -> str:
    import html

    return html.escape(str(texto or ""))
