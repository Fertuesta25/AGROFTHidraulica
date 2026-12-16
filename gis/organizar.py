"""Los grupos de capas del plugin, en su orden (0.87).

    Presentación          capas en memoria de la página Presentación
    Resultados
      ├ Turnos de riego   un subgrupo por turno
      ├ Red completa      presión, velocidad, pérdida, caudal, emisores, flechas
      └ Verificación      ventosas y purgas, reguladoras sugeridas
    Plano de obra         rótulos y flechas del plano
    Red                   red_nodos, red_tramos, subunidades, fundo, área regada…
    Base                  el MDE y las capas CAD de referencia
    Catálogos             cat_materiales, cat_clases, cat_tuberias

Cada grupo lleva una propiedad (`agroft/grupo`) con su clave, así se reconoce
aunque el usuario lo renombre y no se confunde con un grupo suyo que se llame
igual. Los grupos de versiones anteriores, sin la propiedad, se reconocen por
su nombre de entonces y se adoptan.

Las capas del usuario que no son del plugin no se tocan, salvo las de Base, y
solo cuando se pide «Ordenar capas».
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import Dict, Iterable, List, Optional, Tuple

PROPIEDAD = "agroft/grupo"

#: grupos de la raíz, de arriba abajo
RAIZ = ("presentacion", "resultados", "plano", "red", "base", "catalogos")
#: subgrupos de Resultados, de arriba abajo
SUBGRUPOS = ("turnos", "resultados_red", "verificacion")
PADRE = {c: "resultados" for c in SUBGRUPOS}

NOMBRES: Dict[str, str] = {
    "presentacion": "Presentación",
    "resultados": "Resultados",
    "plano": "Plano de obra",
    "red": "Red",
    "base": "Base",
    "catalogos": "Catálogos",
    "turnos": "Turnos de riego",
    "resultados_red": "Red completa",
    "verificacion": "Verificación",
}

#: nombres de antes de la 0.87, para adoptar los grupos de proyectos viejos.
#: «Resultados» sin la propiedad era el grupo de las capas de la red completa.
LEGADOS: Dict[str, str] = {
    "Presentación": "presentacion",
    "Resultados": "resultados_red",
    "Turnos de riego": "turnos",
    "Plano de obra": "plano",
    "Catálogo de tuberías": "catalogos",
}

#: tablas de la red: van al grupo Red
TABLAS_RED = ("red_nodos", "red_tramos", "riego_sectores", "riego_subunidades", "riego_lotes",
              "riego_calles", "riego_lineas_siembra", "riego_plantas")


# ---------------------------------------------------------------------------
# árbol
# ---------------------------------------------------------------------------


def _raiz():
    try:
        from qgis.core import QgsProject

        return QgsProject.instance().layerTreeRoot()
    except Exception:  # noqa: BLE001
        silenciado()
        return None


def _puede(raiz) -> bool:
    """¿Este árbol deja mover nodos? (los dobles de las pruebas antiguas, no)."""
    return all(hasattr(raiz, m) for m in ("children", "insertChildNode", "removeChildNode",
                                          "insertGroup"))


def _es_grupo(nodo) -> bool:
    return hasattr(nodo, "insertGroup") and hasattr(nodo, "children")


def _clave_de(nodo) -> str:
    try:
        return str(nodo.customProperty(PROPIEDAD) or "")
    except (AttributeError, RuntimeError, TypeError):
        return ""


def _marcar(nodo, clave: str) -> None:
    try:
        nodo.setCustomProperty(PROPIEDAD, clave)
    except (AttributeError, RuntimeError):
        pass


def _grupos(nodo):
    for h in list(nodo.children()):
        if _es_grupo(h):
            yield h
            yield from _grupos(h)


def buscar(clave: str, raiz=None):
    """El grupo del plugin con esa clave, o None (busca en todo el árbol)."""
    raiz = raiz if raiz is not None else _raiz()
    if raiz is None or not hasattr(raiz, "children"):
        return None
    for g in _grupos(raiz):
        if _clave_de(g) == clave:
            return g
    return None


def _sitio(clave: str, padre) -> int:
    """Dónde va el grupo `clave` entre sus hermanos del plugin."""
    orden = SUBGRUPOS if clave in PADRE else RAIZ
    mio = orden.index(clave)
    i = 0
    for n, h in enumerate(padre.children()):
        c = _clave_de(h)
        if c in orden and orden.index(c) < mio:
            i = n + 1
    return i


def _mover(nodo, destino, indice: int):
    """Lleva un nodo (grupo o capa) a `destino` en `indice`; devuelve el nuevo nodo.

    El árbol de capas no mueve: se inserta un clon y se quita el original
    (la capa sigue en el proyecto; solo cambia dónde cuelga)."""
    padre = nodo.parent()
    hijos = list(destino.children())
    if padre is destino:
        # `indice` es la posición final; mientras el original sigue en la lista,
        # si está antes, el sitio de inserción corre uno
        actual = hijos.index(nodo)
        if actual == indice:
            return nodo
        if actual < indice:
            indice += 1
    copia = nodo.clone()
    destino.insertChildNode(indice, copia)
    if padre is not None:
        padre.removeChildNode(nodo)
    return copia


def asegurar(clave: str, raiz=None):
    """El grupo `clave`, creado en su sitio si no está. None si el árbol no deja."""
    raiz = raiz if raiz is not None else _raiz()
    if raiz is None or not _puede(raiz):
        return None
    g = buscar(clave, raiz)
    if g is not None:
        return g
    padre = raiz
    if clave in PADRE:
        padre = asegurar(PADRE[clave], raiz)
        if padre is None:
            return None
    g = padre.insertGroup(_sitio(clave, padre), NOMBRES[clave])
    if g is not None:
        _marcar(g, clave)
    return g


def colocar(grupo, clave: str, raiz=None):
    """Marca un grupo recién hecho y lo lleva a su sitio; devuelve el nodo final.

    Lo llaman quienes crean grupos (resultados, turnos, plano, presentación)
    al terminar de llenarlo. De paso adopta y coloca los demás grupos del
    plugin (los de versiones anteriores incluidos): así no conviven el
    «Resultados» viejo y el nuevo. Las capas sueltas no se tocan.
    Sin árbol que lo permita, lo deja como está."""
    if grupo is None:
        return None
    _marcar(grupo, clave)
    raiz = raiz if raiz is not None else _raiz()
    if raiz is None or not _puede(raiz):
        return grupo
    _ordenar_grupos(raiz)
    return buscar(clave, raiz) or grupo


def _ordenar_grupos(raiz) -> int:
    """Adopta los grupos viejos y pone cada grupo del plugin en su sitio."""
    movidos = _adoptar_legados(raiz)
    for clave in RAIZ + SUBGRUPOS:
        g = buscar(clave, raiz)
        if g is None:
            continue
        if _colocar_uno(g, clave, raiz) is not g:
            movidos += 1
    return movidos


def _colocar_uno(grupo, clave: str, raiz):
    padre = raiz
    if clave in PADRE:
        padre = asegurar(PADRE[clave], raiz)
        if padre is None:
            return grupo
    if grupo.parent() is padre:
        # ya está en su padre: solo el orden entre hermanos
        hijos = list(padre.children())
        sin_el = [h for h in hijos if h is not grupo]
        orden = SUBGRUPOS if clave in PADRE else RAIZ
        mio = orden.index(clave)
        i = 0
        for n, h in enumerate(sin_el):
            c = _clave_de(h)
            if c in orden and orden.index(c) < mio:
                i = n + 1
        if hijos.index(grupo) == i:
            return grupo
        return _mover(grupo, padre, i)
    return _mover(grupo, padre, _sitio(clave, padre))


def nombre_de(clave: str) -> str:
    return NOMBRES[clave]


# ---------------------------------------------------------------------------
# ordenar un proyecto entero
# ---------------------------------------------------------------------------


def _adoptar_legados(raiz) -> int:
    """Marca los grupos de versiones anteriores por su nombre (solo en la raíz)."""
    n = 0
    for h in list(raiz.children()):
        if not _es_grupo(h) or _clave_de(h):
            continue
        clave = LEGADOS.get(h.name())
        if clave is None or buscar(clave, raiz) is not None:
            continue
        _marcar(h, clave)
        if h.name() != NOMBRES[clave]:
            try:
                h.setName(NOMBRES[clave])
            except (AttributeError, RuntimeError):
                pass
        n += 1
    return n


def _a_grupo(capas: Iterable, clave: str, raiz, solo_fuera: bool = False) -> int:
    """Lleva esas capas al grupo `clave` (en el orden dado, de arriba abajo).

    Con `solo_fuera`, las que ya están dentro se quedan donde el usuario las puso
    y las de fuera entran al final (lo automático, al añadir una capa)."""
    capas = [c for c in capas if c is not None]
    if not capas:
        return 0
    grupo = asegurar(clave, raiz)
    if grupo is None:
        return 0
    movidas = 0
    for i, capa in enumerate(capas):
        try:
            nodo = raiz.findLayer(capa.id())
        except (AttributeError, RuntimeError):
            nodo = None
        if nodo is None:
            continue
        hijos = list(grupo.children())
        if nodo.parent() is grupo and (solo_fuera or (i < len(hijos) and hijos[i] is nodo)):
            continue
        _mover(nodo, grupo, len(hijos) if solo_fuera else min(i, len(hijos)))
        movidas += 1
    return movidas


def capas_de_la_red(proyecto=None) -> List:
    """Las capas de diseño del plugin, de arriba abajo como deben verse."""
    from . import capas as capas_mod

    out = []
    for tabla in ("red_nodos", "red_tramos", "riego_subunidades", "riego_sectores",
                  "riego_plantas", "riego_lineas_siembra", "riego_calles", "riego_lotes"):
        try:
            c = capas_mod.buscar_capa_por_nombre(tabla)
        except Exception:  # noqa: BLE001
            c = None
        if c is not None and c not in out:
            out.append(c)
    return out


def es_cad(capa) -> bool:
    """¿Viene de un dibujo de CAD (DXF o DWG)?"""
    try:
        fuente = (capa.source() or "").lower()
    except (AttributeError, RuntimeError):
        return False
    return ".dxf" in fuente or ".dwg" in fuente


def ordenar(red: Iterable = (), base: Iterable = (), raiz=None) -> Tuple[int, List[str]]:
    """Pone grupos y capas en su sitio. Devuelve (cuántos movió, mensajes)."""
    raiz = raiz if raiz is not None else _raiz()
    if raiz is None or not _puede(raiz):
        return 0, ["Este QGIS no deja reordenar el árbol de capas."]
    movidos = _ordenar_grupos(raiz)
    movidos += _a_grupo(red, "red", raiz)
    movidos += _a_grupo(base, "base", raiz)
    # los subgrupos de Resultados, plegados salvo el de los turnos
    for clave, abierto in (("catalogos", False),):
        g = buscar(clave, raiz)
        if g is not None:
            try:
                g.setExpanded(abierto)
            except (AttributeError, RuntimeError):
                pass
    msgs = [f"Capas ordenadas: {movidos} grupo(s) o capa(s) en su sitio."
            if movidos else "Las capas ya estaban ordenadas."]
    return movidos, msgs
