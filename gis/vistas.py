"""Vistas del proyecto (0.87): qué grupos y capas se encienden para mirar algo.

    Diseño                     la red y la base
    Resultados · <capa>        una capa de Resultados ▸ Red completa
    Turno n · presión          una capa de un turno de Resultados ▸ Turnos
    Plano de obra              rótulos del plano, la red y la base

En todas queda la base (MDE, CAD) y, salvo en Diseño y el plano, las
subunidades y el fundo como fondo; las capas de la red (nodos y tramos) se
apagan, porque las de resultados son vistas de las mismas tablas.

Cada vista se puede guardar como tema de mapa de QGIS con su título: queda en
el proyecto, se elige desde el panel Capas y el plano puede usar uno por mapa.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import List, Optional, Tuple

from . import organizar

#: capas de Red que quedan de fondo en las vistas de resultados
FONDO = ("riego_sectores", "riego_lotes", "riego_subunidades")


def _hijos(nodo):
    try:
        return list(nodo.children())
    except (AttributeError, RuntimeError):
        return []


def _capas(nodo):
    try:
        return list(nodo.findLayers())
    except (AttributeError, RuntimeError):
        return []


def _poner(nodo, visible: bool) -> None:
    try:
        nodo.setItemVisibilityChecked(bool(visible))
    except (AttributeError, RuntimeError):
        pass


def _titulo_turno(nombre: str, numero: str) -> str:
    """«T3 · presión» -> «Turno 3 · presión»."""
    cola = nombre.split("·", 1)[1].strip() if "·" in nombre else nombre
    return f"Turno {numero} · {cola}"


def listar(raiz=None) -> List[Tuple[str, str]]:
    """[(clave, título)] de las vistas que este proyecto puede mostrar."""
    raiz = raiz if raiz is not None else organizar._raiz()
    if raiz is None:
        return []
    out = [("diseno", "Diseño")]
    red = organizar.buscar("resultados_red", raiz)
    for nodo in _capas(red) if red is not None else []:
        capa = nodo.layer()
        if capa is not None:
            out.append((f"res:{capa.id()}", f"Resultados · {capa.name()}"))
    turnos = organizar.buscar("turnos", raiz)
    for sub in _hijos(turnos) if turnos is not None else []:
        nombre = getattr(sub, "name", lambda: "")()
        numero = nombre.replace("Turno", "").strip() or "?"
        for nodo in _capas(sub):
            capa = nodo.layer()
            if capa is not None:
                out.append((f"turno:{capa.id()}", _titulo_turno(capa.name(), numero)))
    if organizar.buscar("plano", raiz) is not None:
        out.append(("plano", "Plano de obra"))
    return out


def _tabla(capa) -> str:
    try:
        from . import capas as capas_mod

        return capas_mod.tabla_de(capa) or capa.name()
    except Exception:  # noqa: BLE001
        silenciado()
        return ""


def aplicar(clave: str, raiz=None) -> Optional[str]:
    """Enciende lo de la vista y apaga lo demás del plugin. Devuelve su título."""
    raiz = raiz if raiz is not None else organizar._raiz()
    if raiz is None:
        return None
    titulos = dict(listar(raiz))
    if clave not in titulos:
        return None

    # 1. todo lo pasajero, apagado
    for g_clave in ("presentacion", "plano", "resultados"):
        g = organizar.buscar(g_clave, raiz)
        if g is None:
            continue
        _poner(g, False)
        for nodo in _capas(g):
            _poner(nodo, False)
        for sub in _hijos(g):
            if organizar._es_grupo(sub):
                _poner(sub, False)
                for s2 in _hijos(sub):
                    if organizar._es_grupo(s2):
                        _poner(s2, False)

    # 2. la base, siempre; la red, entera o solo de fondo
    base = organizar.buscar("base", raiz)
    if base is not None:
        _poner(base, True)
        for nodo in _capas(base):
            _poner(nodo, True)
    red = organizar.buscar("red", raiz)
    entera = clave in ("diseno", "plano")
    if red is not None:
        _poner(red, True)
        for nodo in _capas(red):
            capa = nodo.layer()
            _poner(nodo, entera or (capa is not None and _tabla(capa) in FONDO))

    # 3. lo propio de la vista
    if clave == "plano":
        g = organizar.buscar("plano", raiz)
        _poner(g, True)
        for nodo in _capas(g):
            _poner(nodo, True)
    elif clave.startswith(("res:", "turno:")):
        ident = clave.split(":", 1)[1]
        nodo = raiz.findLayer(ident)
        if nodo is not None:
            _poner(nodo, True)
            padre = nodo.parent()
            while padre is not None and padre is not raiz:
                _poner(padre, True)
                padre = padre.parent()
    return titulos[clave]


def guardar_tema(titulo: str, modelo, raiz=None) -> bool:
    """Lo que se ve ahora, como tema de mapa `titulo` (lo crea o lo pone al día)."""
    try:
        from qgis.core import QgsMapThemeCollection, QgsProject

        raiz = raiz if raiz is not None else organizar._raiz()
        registro = QgsMapThemeCollection.createThemeFromCurrentState(raiz, modelo)
        coleccion = QgsProject.instance().mapThemeCollection()
        if coleccion.hasMapTheme(titulo):
            coleccion.update(titulo, registro)
        else:
            coleccion.insert(titulo, registro)
        return True
    except Exception:  # noqa: BLE001  sin temas, la vista se aplica igual
        silenciado()
        return False
