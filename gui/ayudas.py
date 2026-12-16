# -*- coding: utf-8 -*-
"""Ayudas emergentes para los controles que no la traían (0.116.0).

En la revisión de la interfaz, la mitad de los botones y casillas del panel no
decían nada al pasar el ratón. Aquí va la ayuda de cada uno por su texto, y
`poner_ayudas` se la pone a los que sigan sin ella: los botones que lanzan una
acción de la barra heredan además la descripción de esa acción.
"""
from __future__ import annotations

from ..core.registro import silenciado

AYUDAS = {
    "Cargar tuberías…": "Carga un catálogo de tuberías desde un archivo (CSV o JSON) y lo "
                        "deja disponible para el proyecto.",
    "Cargar emisores…": "Carga un catálogo de emisores desde un archivo (CSV o JSON).",
    "Exportar…": "Guarda el catálogo actual en un archivo, para llevarlo a otro proyecto.",
    "Costos de tubería…": "Precio por metro de cada tubería del catálogo: lo usan el "
                          "dimensionado económico, el metrado y el presupuesto.",
    "Válvula de pie con canastilla (K 2.5)": "Cuenta la pérdida de la válvula de pie en la "
                                             "línea de succión (K = 2.5), para el NPSH.",
    "Reducción excéntrica (K 0.2)": "Cuenta la reducción excéntrica de la entrada de la "
                                    "bomba (K = 0.2) en la succión.",
    "Válvula de compuerta (K 0.2)": "Cuenta una válvula de compuerta abierta en la succión "
                                    "(K = 0.2).",
    "Filtro de arena": "Incluye el filtro de arena en la pérdida del cabezal, limpio y sucio.",
    "Filtro de malla o anillas": "Incluye el filtro de malla o de anillas en la pérdida del "
                                 "cabezal, limpio y sucio.",
    "Hidrociclón": "Incluye el hidrociclón en la pérdida del cabezal. Hace falta con agua "
                   "de pozo que arrastra arena.",
    "Válvulas del cabezal": "Incluye la pérdida de las válvulas del cabezal (retención, "
                            "mariposa, alivio).",
    "Medidor": "Incluye la pérdida del medidor de caudal.",
    "Equipo de fertirriego": "Incluye la pérdida del inyector o venturi de fertirriego.",
    "Incluir pérdidas locales": "Suma a la fricción de cada tramo la pérdida de sus "
                                "accesorios: el K del tramo si lo tiene o, si no, el "
                                "porcentaje de pérdidas locales del proyecto.",
    "Restaurar valores por defecto": "Vuelve todos los parámetros a los valores con los que "
                                     "viene el plugin. No toca la red dibujada.",
    "Elegir qué se etiqueta…": "Qué datos (diámetro, caudal, presión, longitud…) se rotulan "
                               "en el mapa sobre cada tipo de elemento.",
    "Colorear también portalaterales y laterales": "Pinta con el color del turno toda la "
                                                   "red de riego, no solo las subunidades.",
    "Mostrar la red matriz (gris, sin rótulos)": "Deja la matriz de fondo, en gris, para "
                                                 "ubicarse sin que estorbe.",
    "Rotular las subunidades con su turno": "Escribe sobre cada subunidad el turno en que "
                                            "riega.",
    "Zoom": "Lleva el mapa al elemento elegido en la tabla.",
    "Dibujar bomba": "Dibuja un tramo de bomba entre dos nudos: primero el de succión, luego "
                     "el de impulsión.",
    "Colocar reservorio": "Coloca un reservorio (nivel de agua fijo) con un clic en el mapa.",
    "Colocar tanque": "Coloca un tanque con un clic en el mapa.",
    "Dibujar válvula": "Dibuja una válvula (reductora, sostenedora, de caudal…) sobre un "
                       "tramo.",
    "Predimensionar": "Propone el diámetro de cada tramo con la velocidad y la pérdida "
                      "admisibles del proyecto, antes de calcular.",
    "Elegir e insertar bomba…": "Busca en el catálogo las bombas que dan el caudal y la "
                                "altura del proyecto y coloca la elegida, con su cabezal.",
    "Primer emisor a media separación": "El primer emisor va a media separación de la "
                                        "entrada del lateral, que es lo habitual; sin "
                                        "marcar, a una separación entera.",
    "Generar también los laterales": "Al dibujar la subunidad genera además sus laterales "
                                     "con el espaciamiento indicado.",
    "Telescópico (varios diámetros)": "El portalateral baja de diámetro hacia la cola, con "
                                      "los tramos que dan el menor costo cumpliendo la "
                                      "pérdida admisible.",
    "Guardar curva…": "Guarda la curva de la bomba en el catálogo del usuario.",
    "Cargar curva…": "Trae una curva de bomba del catálogo.",
    "Solo problemas": "Deja en la tabla solo las filas que no cumplen algún criterio.",
    "Exportar CSV…": "Guarda la tabla en un archivo CSV, para abrirla en una hoja de cálculo.",
    "Parámetros…": "Abre los parámetros del proyecto: modelo hidráulico, criterios de "
                   "diseño, golpe de ariete y catálogos.",
    "Calcular ADT": "Altura dinámica total de la bomba: desnivel, pérdidas de la red, del "
                    "cabezal y de la succión, y presión de servicio.",
    "Usar esta bomba": "Pone en la red la bomba elegida en la lista.",
    "Limpiar": "Borra los mensajes de la lista.",
}


def _de_la_barra():
    """{título de la acción: su ayuda} de la barra de herramientas."""
    try:
        from .barra import ACCIONES

        return {a.titulo: a.ayuda for a in ACCIONES if a.ayuda}
    except Exception:  # noqa: BLE001  sin la barra quedan las de aquí
        silenciado()
        return {}


def poner_ayudas(raiz) -> int:
    """Pone ayuda a los botones y casillas de `raiz` que no la tengan.

    Devuelve cuántas puso. No pisa ninguna ayuda ya escrita.
    """
    try:
        from qgis.PyQt.QtWidgets import QAbstractButton
    except Exception:  # noqa: BLE001  sin QGIS
        return 0
    barra = _de_la_barra()
    puestas = 0
    try:
        for w in raiz.findChildren(QAbstractButton):
            if w.toolTip():
                continue
            texto = (w.text() or "").replace("&", "").strip()
            if not texto:
                continue
            ayuda = AYUDAS.get(texto) or barra.get(texto) or barra.get(texto.rstrip("…"))
            if ayuda:
                w.setToolTip(ayuda)
                puestas += 1
    except Exception:  # noqa: BLE001  una ayuda no puede impedir que se abra el panel
        silenciado()
    return puestas
