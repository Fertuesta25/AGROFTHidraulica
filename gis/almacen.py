"""Dónde se guardan los catálogos del usuario entre proyectos.

El catálogo de bombas no pertenece a un proyecto: quien teclea la ficha de una
Pedrollo de 5 HP la va a querer en el proyecto siguiente. Por eso vive en el
perfil de QGIS y no en el GeoPackage, igual que las plantillas de simbología.

Si no se puede escribir ahí —perfil de solo lectura, QGIS no disponible porque
estamos en una prueba— se cae a la carpeta del usuario, y si tampoco, se trabaja
en memoria: perder el catálogo es un fastidio, pero no puede impedir dibujar.
"""

from __future__ import annotations

import json
import os
from typing import List, Optional, Tuple

from ..core.bomba import CatalogoBombas, CurvaBomba
from ..core import bombas_hidrostal, bombas_pedrollo
from ..core import motobombas
from ..core import etiquetas as etiquetas_mod


#: Los catálogos que vienen con el plugin. Se leen del código en cada arranque
#: y nunca se escriben en el archivo del usuario.
def catalogos_de_fabrica() -> List[CurvaBomba]:
    return bombas_pedrollo.curvas() + bombas_hidrostal.curvas() + motobombas.curvas()


def con_las_de_fabrica(catalogo: CatalogoBombas) -> CatalogoBombas:
    """El catálogo del usuario más las de fábrica, sin pisar las suyas.

    Si el usuario tiene una bomba con el mismo nombre que una de fábrica, manda
    la suya: la habrá tecleado de una ficha más reciente o de otra frecuencia.
    """
    suyas = {b.nombre.strip().lower() for b in catalogo.bombas}
    fabrica = [
        b for b in catalogos_de_fabrica() if b.nombre.strip().lower() not in suyas
    ]
    return CatalogoBombas(bombas=list(catalogo.bombas) + fabrica)

CARPETA = "agroft_hidraulica"
ARCHIVO_BOMBAS = "bombas.json"
ARCHIVO_ETIQUETAS = "etiquetas.json"


def _base_qgis() -> Optional[str]:
    try:
        from qgis.core import QgsApplication
    except ImportError:
        return None
    try:
        ruta = QgsApplication.qgisSettingsDirPath()
    except (AttributeError, RuntimeError, TypeError):
        return None
    return ruta or None


def carpeta_datos() -> Optional[str]:
    """Carpeta donde guardar los catálogos, creándola si hace falta."""
    for base in (_base_qgis(), os.path.expanduser("~")):
        if not base:
            continue
        destino = os.path.join(base, CARPETA)
        try:
            os.makedirs(destino, exist_ok=True)
        except OSError:
            continue
        if os.access(destino, os.W_OK):
            return destino
    return None


def ruta_bombas() -> Optional[str]:
    carpeta = carpeta_datos()
    return os.path.join(carpeta, ARCHIVO_BOMBAS) if carpeta else None


def ruta_etiquetas() -> Optional[str]:
    carpeta = carpeta_datos()
    return os.path.join(carpeta, ARCHIVO_ETIQUETAS) if carpeta else None


def cargar_etiquetas() -> "etiquetas_mod.Opciones":
    """Las preferencias de etiquetado guardadas, o las de fábrica.

    Van en el perfil de QGIS y no en el proyecto porque son una costumbre de
    quien dibuja, no un dato del riego: quien revisa mirando caudal y velocidad
    lo va a querer así en el proyecto siguiente. Si el archivo no se puede leer
    no se avisa de nada: se vuelve a lo de fábrica y se sigue, que es lo que
    corresponde a una preferencia de visualización.
    """
    ruta = ruta_etiquetas()
    if not ruta or not os.path.exists(ruta):
        return etiquetas_mod.Opciones()
    try:
        with open(ruta, encoding="utf-8") as fh:
            return etiquetas_mod.desde_dict(json.load(fh))
    except (OSError, ValueError, json.JSONDecodeError):
        return etiquetas_mod.Opciones()


def guardar_etiquetas(opciones: "etiquetas_mod.Opciones") -> Tuple[bool, str]:
    """Escribe las preferencias de etiquetado. Devuelve (ok, mensaje)."""
    ruta = ruta_etiquetas()
    if not ruta:
        return False, (
            "No encontré una carpeta donde guardar las preferencias de etiquetas. "
            "Se aplican en este proyecto, pero habrá que volver a elegirlas."
        )
    temporal = ruta + ".tmp"
    try:
        with open(temporal, "w", encoding="utf-8") as fh:
            json.dump(opciones.a_dict(), fh, ensure_ascii=False, indent=1)
        os.replace(temporal, ruta)
    except OSError as exc:
        return False, f"No se pudieron guardar las preferencias de etiquetas: {exc}"
    return True, f"Preferencias de etiquetas guardadas en {ruta}."


def cargar_bombas() -> Tuple[CatalogoBombas, List[str]]:
    """Catálogo guardado, y los avisos de lo que no se pudo leer."""
    avisos: List[str] = []
    ruta = ruta_bombas()
    if not ruta or not os.path.exists(ruta):
        return CatalogoBombas(), avisos
    try:
        with open(ruta, encoding="utf-8") as fh:
            catalogo = CatalogoBombas.from_json(fh.read())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        avisos.append(
            f"No se pudo leer el catálogo de bombas ({type(exc).__name__}). "
            f"Se empieza uno nuevo; el anterior sigue en {ruta}."
        )
        return CatalogoBombas(), avisos
    return catalogo, avisos


def guardar_bombas(catalogo: CatalogoBombas) -> Tuple[bool, str]:
    """Escribe el catálogo. Devuelve (ok, mensaje).

    Se escribe primero a un archivo temporal y luego se reemplaza, para que un
    corte a media escritura no deje el catálogo a medias.

    **Solo se guardan las bombas del usuario.** Las que vienen de un catálogo de
    fábrica —las 63 Pedrollo, por ejemplo— se añaden en cada arranque desde el
    código, así que copiarlas al archivo del usuario haría dos cosas malas:
    engordarlo con datos que ya están en el plugin, y congelarlas, de modo que
    una corrección de la transcripción no llegaría nunca a quien ya las tuviera
    guardadas.
    """
    ruta = ruta_bombas()
    if not ruta:
        return False, (
            "No encontré una carpeta donde escribir el catálogo de bombas. La "
            "curva sigue en el proyecto, pero no estará en el siguiente."
        )
    propias = CatalogoBombas(
        bombas=[b for b in catalogo.bombas if not b.de_fabrica]
    )
    temporal = ruta + ".tmp"
    try:
        with open(temporal, "w", encoding="utf-8") as fh:
            fh.write(propias.to_json())
        os.replace(temporal, ruta)
    except OSError as exc:
        return False, f"No se pudo guardar el catálogo de bombas: {exc}"
    return True, f"{len(propias.bombas)} bomba(s) guardadas en {ruta}."


def anadir_bomba(catalogo: CatalogoBombas, curva: CurvaBomba) -> Tuple[bool, str]:
    """Añade o reemplaza la bomba por nombre, y guarda."""
    nombre = (curva.nombre or "").strip()
    if not nombre:
        return False, "Póngale un nombre a la bomba antes de guardarla en el catálogo."
    if curva.de_fabrica:
        return False, (
            f"«{nombre}» ya viene con el plugin: no hace falta guardarla. Si la "
            "ha modificado, cámbiele el nombre y se guardará como suya."
        )
    existente = catalogo.buscar(nombre)
    if existente is not None and existente.de_fabrica:
        return False, (
            f"«{nombre}» es el nombre de una bomba del catálogo de fábrica. "
            "Póngale otro para no confundirlas."
        )
    if existente is not None:
        catalogo.bombas[catalogo.bombas.index(existente)] = curva
        verbo = "actualizada"
    else:
        catalogo.bombas.append(curva)
        verbo = "añadida"
    ok, mensaje = guardar_bombas(catalogo)
    if not ok:
        return False, mensaje
    return True, f"«{nombre}» {verbo} al catálogo. {mensaje}"


def quitar_bomba(catalogo: CatalogoBombas, nombre: str) -> Tuple[bool, str]:
    curva = catalogo.buscar(nombre)
    if curva is None:
        return False, f"«{nombre}» no está en el catálogo."
    if curva.de_fabrica:
        return False, (
            f"«{nombre}» viene con el plugin y no se puede borrar: volvería a "
            "aparecer en el siguiente arranque."
        )
    catalogo.bombas.remove(curva)
    ok, mensaje = guardar_bombas(catalogo)
    return (ok, f"«{nombre}» quitada del catálogo. {mensaje}" if ok else mensaje)
