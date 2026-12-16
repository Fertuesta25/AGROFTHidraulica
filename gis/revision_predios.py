"""Revisar que cada cosa esté en su sitio: fundos, subunidades y portalaterales.

Lo que aquí se busca son errores que hoy aparecen tarde, al repartir turnos o
al leer el metrado: una subunidad que se sale de su fundo, dos subunidades que
se pisan (un emisor del solape sería de las dos), una subunidad que no sabe de
qué fundo es, un portalateral que riega en dos subunidades (su válvula abriría
parte de otra) o emisores que no caen en ninguna subunidad (riegan en todos los
turnos).
"""

from __future__ import annotations

from ..core.registro import silenciado

from collections import Counter
from typing import Dict, List, Tuple

from qgis.core import QgsFeature, QgsGeometry, QgsSpatialIndex

from . import lotes as lotes_mod
from . import sectores as sectores_mod

ERROR, AVISO, OK = "error", "aviso", "ok"
#: por debajo de esto, un solape o lo que sale de un fundo es ruido del dibujo
MIN_M2 = 1.0


def _geometrias(capa, crs_destino=None) -> List[Tuple[str, QgsGeometry, QgsFeature]]:
    salida = []
    if capa is None:
        return salida
    for f in capa.getFeatures():
        g = lotes_mod.geometria_en(f, capa.crs(), crs_destino) if crs_destino is not None \
            else (QgsGeometry(f.geometry()) if f.geometry() is not None else None)
        if g is None or g.isEmpty():
            continue
        if not g.isGeosValid():
            g = g.makeValid()
        salida.append((sectores_mod.etiqueta_de(f), g, f))
    return salida


def _solapes(elementos) -> List[Tuple[str, str, float]]:
    indice = QgsSpatialIndex()
    for i, (_n, g, _f) in enumerate(elementos):
        caja = QgsFeature(i)
        caja.setGeometry(g)
        indice.addFeature(caja)
    pares = []
    for i, (n1, g1, _f) in enumerate(elementos):
        for j in indice.intersects(g1.boundingBox()):
            if j <= i:
                continue
            n2, g2, _f2 = elementos[j]
            try:
                comun = g1.intersection(g2)
            except Exception:  # noqa: BLE001
                silenciado()
                continue
            if comun is not None and not comun.isEmpty() and comun.area() >= MIN_M2:
                pares.append((n1, n2, comun.area()))
    return pares


def revisar(capa_lotes, capa_sectores, red=None, crs_red=None) -> List[Tuple[str, str]]:
    """[(nivel, texto)], lo más grave primero; un «ok» si no hay nada."""
    hallazgos: List[Tuple[str, str]] = []
    crs = capa_sectores.crs() if capa_sectores is not None else None
    predios = _geometrias(capa_lotes, crs) if capa_lotes is not None else []
    sectores = _geometrias(capa_sectores)

    # --- fundos que se pisan ------------------------------------------------------
    for a, b, area in _solapes(predios):
        hallazgos.append((AVISO, f"Los fundos {a} y {b} se superponen {area / 10000:.3f} ha."))

    # --- polígonos de subunidad con el mismo id ------------------------------------
    # pasa al partir una subunidad con la herramienta de QGIS: las dos piezas
    # copian el id y para turnos y portalaterales son una sola subunidad
    if capa_sectores is not None:
        from . import turnos as turnos_gis

        repetidos = Counter(turnos_gis._id_de(f) for _n, _g, f in sectores)
        for sid, n in sorted(repetidos.items()):
            if n > 1:
                hallazgos.append((AVISO, f"{n} polígonos de subunidad tienen el id {sid}: se "
                                         "tratan como una sola subunidad. Si son subunidades "
                                         "distintas, use Trazado ▸ "
                                         "Separar subunidades con el mismo id."))

    # --- subunidades que se pisan -----------------------------------------------
    for a, b, area in _solapes(sectores):
        hallazgos.append((ERROR, f"Las subunidades {a} y {b} se superponen {area:,.0f} m²: un "
                                 "emisor del solape sería de las dos."))

    # --- cada subunidad en su fundo ------------------------------------------------
    if predios:
        union = QgsGeometry.unaryUnion([g for _n, g, _f in predios])
        loc = lotes_mod.LocalizadorLotes(capa_lotes, crs)
        con_campo = capa_sectores is not None and capa_sectores.fields().indexOf("lote") >= 0
        for nombre, g, f in sectores:
            try:
                fuera = g.difference(union).area()
            except Exception:  # noqa: BLE001
                fuera = 0.0
            # entera fuera es «sin fundo», que se dice abajo
            if MIN_M2 <= fuera < 0.99 * g.area() and fuera >= 0.01 * g.area():
                hallazgos.append((AVISO, f"La subunidad {nombre} sale {fuera / 10000:.3f} ha "
                                         f"({100 * fuera / g.area():.0f} %) de los fundos."))
            donde = loc.lote_de(g)
            escrito = str(f["lote"] or "").strip() if con_campo else ""
            if not donde and not escrito:
                hallazgos.append((AVISO, f"La subunidad {nombre} no está en ningún fundo."))
            elif escrito and donde and escrito != donde:
                hallazgos.append((AVISO, f"La subunidad {nombre} dice ser del fundo {escrito} "
                                         f"pero cae en {donde}."))

    # --- portalaterales y emisores -------------------------------------------------
    if red is not None and capa_sectores is not None:
        from ..core import subunidades as sub_mod
        from . import turnos as turnos_gis

        mapa, fuera = turnos_gis.sector_de_nodo(red, capa_sectores, crs_red)
        nombre_de: Dict[str, str] = {turnos_gis._id_de(f): sectores_mod.etiqueta_de(f)
                                     for f in capa_sectores.getFeatures()}
        try:
            subunidades = sub_mod.identificar(red)
        except Exception:  # noqa: BLE001 - sin fuente no hay árbol
            subunidades = []
        for su in subunidades:
            votos = Counter(mapa[n] for n in su.nodos if n in mapa)
            if len(votos) > 1:
                lista = ", ".join(f"{nombre_de.get(s, s)} ({n})" for s, n in votos.most_common())
                hallazgos.append((AVISO, f"El portalateral del hidrante {su.cabecera} riega en "
                                         f"varias subunidades: {lista} emisores. Su válvula "
                                         "abriría parte de otra subunidad."))
        if fuera:
            hallazgos.append((AVISO, f"{len(fuera)} emisor(es) no caen en ninguna subunidad: "
                                     "riegan en todos los turnos."))

    orden = {ERROR: 0, AVISO: 1, OK: 2}
    hallazgos.sort(key=lambda h: orden[h[0]])
    if not hallazgos:
        hallazgos.append((OK, f"Todo en su sitio: {len(predios)} fundo(s), {len(sectores)} "
                              "subunidad(es), sin solapes ni nada fuera de su fundo."))
    return hallazgos


def tabla_html(hallazgos: List[Tuple[str, str]]) -> str:
    color = {ERROR: "#b91c1c", AVISO: "#b45309", OK: "#15803d"}
    marca = {ERROR: "&#10006;", AVISO: "&#9888;", OK: "&#10004;"}
    filas = "".join(
        f'<tr><td style="color:{color[n]}">{marca[n]}</td><td>{_escapar(t)}</td></tr>'
        for n, t in hallazgos)
    return f"<h3>Revisión de fundos y subunidades</h3><table cellpadding='3'>{filas}</table>"


def _escapar(texto: str) -> str:
    return str(texto).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

