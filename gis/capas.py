"""Esquema y creación de las capas de QGIS que soportan el modelo.

Tres capas:

  red_nodos       (Point)       emisores, uniones, hidrantes, fuente
  red_tramos      (LineString)  laterales, portalaterales, matriz y bombas
  riego_sectores  (Polygon)     linderos de las subunidades de riego

Las dos primeras son obligatorias. La de subunidades es opcional: sin ella el
plugin trabaja con el largo de lateral fijo del panel, como antes.

Se crean en un GeoPackage dentro de la carpeta del proyecto para que los datos
sobrevivan al cierre de QGIS. Los campos de resultado se rellenan tras cada
simulación.
"""

from __future__ import annotations

import os
from typing import List, Optional, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsFeature,
    QgsFields,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)

from ..compat import buscar_enum, crear_campo, tipo_geometria, wkb

GEOM_PUNTO = tipo_geometria("Point")
GEOM_LINEA = tipo_geometria("Line")
GEOM_POLIGONO = tipo_geometria("Polygon")

CAPA_NODOS = "red_nodos"
CAPA_TRAMOS = "red_tramos"
CAPA_SECTORES = "riego_sectores"

#: Tablas del catálogo de tuberías, sin geometría, dentro del mismo GeoPackage.
#:
#: Son **tres y no una** por una limitación concreta de QGIS: el widget *Value
#: Relation* lista una entrada por fila de la tabla a la que apunta, y no sabe
#: quitar repetidos. Con una sola tabla de 413 filas, el desplegable de material
#: saldría con 413 entradas —«PVC» ciento y pico veces— en lugar de cuatro. Una
#: tabla por nivel deja cada desplegable con exactamente las opciones que tiene
#: que ofrecer, y el encadenado se hace filtrando la de abajo por lo elegido
#: arriba.
CAPA_CAT_MATERIALES = "cat_materiales"
CAPA_CAT_CLASES = "cat_clases"
CAPA_CAT_TUBERIAS = "cat_tuberias"
CAPAS_CATALOGO = (CAPA_CAT_MATERIALES, CAPA_CAT_CLASES, CAPA_CAT_TUBERIAS)

# (nombre, tipo, longitud, precisión)
CAMPOS_NODOS: List[Tuple[str, str, int, int]] = [
    ("id", "str", 24, 0),
    ("tipo", "str", 16, 0),
    ("etiqueta", "str", 64, 0),
    ("subunidad", "str", 32, 0),
    ("cota", "double", 12, 3),
    ("emisor", "str", 48, 0),
    ("q_nom_lh", "double", 12, 3),
    ("p_req", "double", 12, 2),
    ("carga_fija", "double", 12, 3),
    # tanque: los niveles van medidos desde el fondo, y la cota del nodo es la
    # del fondo. Es el convenio de la sección [TANKS] de EPANET.
    ("niv_ini", "double", 10, 3),
    ("niv_min", "double", 10, 3),
    ("niv_max", "double", 10, 3),
    ("diam_tq", "double", 10, 3),
    ("vol_min", "double", 14, 3),
    ("demanda_ls", "double", 12, 4),
    # resultados
    ("presion", "double", 12, 2),
    ("carga", "double", 12, 3),
    ("q_emit_lh", "double", 12, 3),
    # cómo trabaja el emisor: % de su caudal nominal y su estado frente a la
    # banda de presión (bajo mínimo, en rango, sobre máximo)
    ("q_pct", "double", 8, 1),
    ("estado_em", "str", 16, 0),
    # emisores reales en el nodo: más de uno si se agrupan o en el nodo final
    # de un lateral equivalente (0.29)
    ("n_emis", "int", 6, 0),
]

CAMPOS_TRAMOS: List[Tuple[str, str, int, int]] = [
    ("id", "str", 24, 0),
    ("tipo", "str", 16, 0),
    ("etiqueta", "str", 64, 0),
    ("subunidad", "str", 32, 0),
    ("nodo_ini", "str", 24, 0),
    ("nodo_fin", "str", 24, 0),
    ("longitud", "double", 12, 3),
    ("material", "str", 16, 0),
    ("clase", "str", 16, 0),
    ("nominal", "str", 16, 0),
    ("di_mm", "double", 10, 2),
    ("c_hw", "double", 8, 1),
    ("rug_mm", "double", 10, 5),
    ("costo_m", "double", 12, 2),
    ("k_local", "double", 8, 3),
    ("abierto", "int", 1, 0),
    # válvulas: en EPANET son tramos, no nodos
    ("valvula", "str", 8, 0),
    ("consigna", "double", 12, 4),
    ("diam_val", "double", 10, 2),
    # curva de la válvula: «x,y; x,y; …». En la GPV son (caudal L/s, pérdida m);
    # en la PCV, (% de apertura, coeficiente K)
    ("curva_val", "str", 254, 0),
    # bombas: la curva se guarda como «Q,H; Q,H; …» en L/s y m
    ("curva", "str", 254, 0),
    ("vel_bomba", "double", 8, 3),
    ("efic_bomba", "double", 6, 3),
    # factor de Christiansen del lateral equivalente: la pérdida se calcula con
    # F·L (0.29). Vacío o 1: el caudal sale todo por el final
    ("f_salidas", "double", 8, 5),
    # resultados
    ("q_ls", "double", 12, 4),
    ("v_ms", "double", 10, 3),
    ("hf_m", "double", 12, 4),
    ("hf_c_m", "double", 12, 4),
    ("hf_l_m", "double", 12, 4),
    ("j_mkm", "double", 12, 3),
]


CAMPOS_CAT_MATERIALES: List[Tuple[str, str, int, int]] = [
    ("material", "str", 24, 0),
]

CAMPOS_CAT_CLASES: List[Tuple[str, str, int, int]] = [
    ("material", "str", 24, 0),
    ("clase", "str", 16, 0),
    ("pn_bar", "double", 8, 2),
    ("etiqueta", "str", 48, 0),
]

CAMPOS_CAT_TUBERIAS: List[Tuple[str, str, int, int]] = [
    ("material", "str", 24, 0),
    ("clase", "str", 16, 0),
    ("nominal", "str", 16, 0),
    ("pn_bar", "double", 8, 2),
    ("de_mm", "double", 10, 2),
    ("di_mm", "double", 10, 2),
    ("espesor_mm", "double", 8, 2),
    ("sdr", "double", 8, 2),
    ("c_hw", "double", 8, 1),
    ("rug_mm", "double", 10, 5),
    ("orden", "int", 6, 0),
    ("etiqueta", "str", 64, 0),
]

#: Las calles que deja la división en subunidades. Van en su propia capa, y no
#: como un hueco entre subunidades, porque se miden: metros de afirmado, superficie que
#: deja de sembrarse, y por dónde puede ir la matriz.
CAPA_CALLES = "riego_calles"

CAMPOS_CALLES: List[Tuple[str, str, int, int]] = [
    ("id", "str", 24, 0),
    ("tipo", "str", 24, 0),          # rejilla | carretera
    ("direccion", "str", 24, 0),     # paralela | perpendicular | trazada
    ("ancho_m", "double", 8, 2),
    ("largo_m", "double", 12, 2),
    ("area_ha", "double", 12, 4),
    ("lote", "str", 24, 0),
]

#: Las líneas de siembra y las plantas del marco de plantación. Van en dos
#: capas y no en una porque se usan para cosas distintas: la línea se replantea
#: y alinea los laterales, y la planta se cuenta.
CAPA_LINEAS_SIEMBRA = "riego_lineas_siembra"
CAPA_PLANTAS = "riego_plantas"

CAMPOS_LINEAS_SIEMBRA: List[Tuple[str, str, int, int]] = [
    ("id", "str", 24, 0),
    ("sector", "str", 48, 0),
    ("cultivo", "str", 48, 0),
    ("marco", "str", 16, 0),          # rectangular | tresbolillo
    ("indice", "int", 8, 0),          # número de línea desde el borde
    ("largo_m", "double", 12, 3),
    ("sep_m", "double", 8, 3),        # separación entre plantas
    ("plantas", "int", 8, 0),
]

CAMPOS_PLANTAS: List[Tuple[str, str, int, int]] = [
    ("id", "str", 24, 0),
    ("sector", "str", 48, 0),
    ("cultivo", "str", 48, 0),
    ("linea", "str", 24, 0),
    ("orden", "int", 8, 0),
]

CAMPOS_SECTORES: List[Tuple[str, str, int, int]] = [
    ("id", "str", 24, 0),
    ("nombre", "str", 64, 0),
    ("cultivo", "str", 48, 0),
    ("turno", "str", 24, 0),
    ("area_ha", "double", 12, 4),
    ("retiro_m", "double", 8, 2),
    ("notas", "str", 200, 0),
    ("orden", "int", 6, 0),
    ("lote", "str", 64, 0),
]

#: Los fundos: el nivel de arriba. Un fundo se divide en subunidades de riego
#: sin borrarse, y cada subunidad recuerda en su campo `lote` de qué fundo
#: salió; los turnos agrupan subunidades.
CAPA_LOTES = "riego_lotes"

CAMPOS_LOTES: List[Tuple[str, str, int, int]] = [
    ("id", "str", 24, 0),
    ("nombre", "str", 64, 0),
    ("propietario", "str", 96, 0),
    ("cultivo", "str", 48, 0),
    ("area_ha", "double", 12, 4),
    ("notas", "str", 200, 0),
    ("orden", "int", 6, 0),
]


#: Nombre de cada capa en la leyenda. Desde la 0.59 el plugin habla de
#: **fundo**, **subunidades de riego** y **turnos**: el polígono que antes era
#: el «sector» es la subunidad (un portalateral, una válvula) y el «predio o
#: lote» es el fundo. Las TABLAS del GeoPackage conservan su nombre, así un
#: proyecto anterior abre igual y uno nuevo es idéntico por dentro; lo que
#: cambia es lo que se ve. Para encontrar una capa vale cualquiera de los dos
#: nombres, o la tabla de la que sale (por si el usuario la renombró).
NOMBRES_VISIBLES = {
    CAPA_SECTORES: "Subunidades de riego",
    CAPA_LOTES: "Fundo",
    "riego_subunidades": "Área regada por portalateral",
}


def nombre_visible(tabla: str) -> str:
    """El nombre con que una capa del plugin aparece en la leyenda."""
    return NOMBRES_VISIBLES.get(tabla, tabla)


def tabla_de(capa) -> str:
    """La tabla del GeoPackage de la que sale la capa («» si no viene de uno)."""
    try:
        fuente = capa.source() or ""
    except (AttributeError, RuntimeError):
        return ""
    for trozo in fuente.split("|")[1:]:
        if trozo.lower().startswith("layername="):
            return trozo.split("=", 1)[1]
    return ""


def es_capa(capa, tabla: str) -> bool:
    """¿Es `capa` la del plugin que se guarda en `tabla`?

    Por la tabla de la que sale, por el nombre de antes (`riego_lotes`, que no
    lo usa nadie más) o por el nuevo de la leyenda. Este último es un nombre
    corriente: un proyecto puede tener su propia capa «Fundo» con el lindero
    del terreno, y tomarla por la del plugin sería escribir en ella. Por eso el
    nombre nuevo solo vale si la capa sale de esa misma tabla o, si no sale de
    ninguna (en memoria), si tiene los campos del plugin.

    Las vistas de resultados también salen de las mismas tablas: quien busca la
    capa de diseño las descarta antes con `_es_vista_derivada`.
    """
    try:
        nombre = capa.name()
    except (AttributeError, RuntimeError):
        return False
    origen = tabla_de(capa)
    if origen == tabla or nombre == tabla:
        return True
    if nombre != nombre_visible(tabla) or nombre == tabla:
        return False
    if origen:
        return False                      # sale de otra tabla: es otra capa
    try:
        en_memoria = capa.providerType() == "memory"
    except (AttributeError, RuntimeError):
        en_memoria = False
    if not en_memoria:
        return False                      # un shapefile o un CSV del usuario
    defs = _POR_NOMBRE.get(tabla)
    try:
        campos = {f.name() for f in capa.fields()}
    except (AttributeError, RuntimeError):
        return False
    return bool(defs) and {n for n, *_ in defs} <= campos


def _fields(defs) -> QgsFields:
    f = QgsFields()
    for nombre, tipo, largo, prec in defs:
        f.append(crear_campo(nombre, tipo, largo, prec))
    return f


#: El área que riega cada portalateral con sus laterales. Se rehace
#: desde la red: no se dibuja a mano. Lleva el turno para pintarla por turnos.
CAPA_SUBUNIDADES = "riego_subunidades"

CAMPOS_SUBUNIDADES: List[Tuple[str, str, int, int]] = [
    ("id", "str", 32, 0),
    ("nombre", "str", 64, 0),
    ("sector", "str", 64, 0),
    ("lote", "str", 64, 0),
    ("hidrante", "str", 32, 0),
    ("n_emis", "int", 8, 0),
    ("q_ls", "double", 12, 3),
    ("area_ha", "double", 12, 4),
    ("turno", "str", 24, 0),
]


ESQUEMAS = {
    "nodos": CAMPOS_NODOS,
    "tramos": CAMPOS_TRAMOS,
    "sectores": CAMPOS_SECTORES,
    "lotes": CAMPOS_LOTES,
}
#: Las ventosas y purgas propuestas: una capa en memoria del grupo Resultados.
CAPA_VENTOSAS = "Ventosas y purgas"
CAMPOS_VENTOSAS: List[Tuple[str, str, int, int]] = [
    ("tipo", "str", 12, 0),
    # 80: «Ventosa combinada (triple efecto) anti-golpe» ya pasa de 40, y con un
    # texto más largo que el campo la capa en memoria rechaza la entidad entera
    ("accesorio", "str", 80, 0),
    # la clase de la ventosa (expulsora, admision_expulsion, combinada): de ella
    # sale el símbolo, no del texto de «accesorio» (0.121.0)
    ("clase", "str", 24, 0),
    ("dn", "str", 10, 0),
    ("motivo", "str", 100, 0),
    ("tramo", "str", 24, 0),
    ("dist_m", "double", 12, 1),
    ("cota", "double", 12, 2),
]

CAPA_ALIVIOS = "Válvulas de alivio"
CAMPOS_ALIVIOS: List[Tuple[str, str, int, int]] = [
    ("nodo", "str", 24, 0),
    ("tarado", "double", 10, 1),       # m c.a., presión de apertura
    ("cota", "double", 10, 2),
    ("p_marcha", "double", 10, 1),     # la mayor de trabajo del nudo
    ("p_parada", "double", 10, 1),     # con la red parada, sin la válvula
    ("rotulo", "str", 40, 0),
]

CAPA_REGULADORAS = "Reguladoras sugeridas"
CAMPOS_REGULADORAS: List[Tuple[str, str, int, int]] = [
    ("subunidad", "str", 32, 0),
    ("nodo", "str", 24, 0),
    ("diametro", "str", 12, 0),
    ("consigna", "double", 10, 1),
    ("p_llega", "double", 10, 1),
    ("rebaja", "double", 10, 1),
    ("q_ls", "double", 12, 3),
    ("motivo", "str", 80, 0),
]

_POR_NOMBRE = {
    CAPA_NODOS: CAMPOS_NODOS,
    CAPA_TRAMOS: CAMPOS_TRAMOS,
    CAPA_SECTORES: CAMPOS_SECTORES,
    CAPA_LOTES: CAMPOS_LOTES,
    CAPA_SUBUNIDADES: CAMPOS_SUBUNIDADES,
    CAPA_CALLES: CAMPOS_CALLES,
    CAPA_LINEAS_SIEMBRA: CAMPOS_LINEAS_SIEMBRA,
    CAPA_PLANTAS: CAMPOS_PLANTAS,
    CAPA_VENTOSAS: CAMPOS_VENTOSAS,
    CAPA_REGULADORAS: CAMPOS_REGULADORAS,
    CAPA_ALIVIOS: CAMPOS_ALIVIOS,
}


def crear_capa_memoria(nombre: str, geom: str, crs_epsg: int) -> QgsVectorLayer:
    uri = f"{geom}?crs=EPSG:{crs_epsg}"
    capa = QgsVectorLayer(uri, nombre_visible(nombre), "memory")
    defs = _POR_NOMBRE.get(nombre, CAMPOS_TRAMOS)
    capa.dataProvider().addAttributes([crear_campo(n, t, l, p) for n, t, l, p in defs])
    capa.updateFields()
    return capa


def crear_geopackage(
    ruta_gpkg: str, crs_epsg: int, sobrescribir: bool = False
) -> Tuple[Optional[QgsVectorLayer], Optional[QgsVectorLayer], List[str]]:
    """Crea (o abre) el GeoPackage del proyecto con sus capas."""
    mensajes: List[str] = []
    crs = QgsCoordinateReferenceSystem(f"EPSG:{crs_epsg}")
    existe = os.path.exists(ruta_gpkg)

    if existe and not sobrescribir:
        nodos = QgsVectorLayer(f"{ruta_gpkg}|layername={CAPA_NODOS}", CAPA_NODOS, "ogr")
        tramos = QgsVectorLayer(f"{ruta_gpkg}|layername={CAPA_TRAMOS}", CAPA_TRAMOS, "ogr")
        if nodos.isValid() and tramos.isValid():
            return nodos, tramos, ["GeoPackage existente abierto."]
        mensajes.append("El GeoPackage existe pero no tiene las capas esperadas; se recrean.")

    os.makedirs(os.path.dirname(ruta_gpkg) or ".", exist_ok=True)

    plantillas = [
        (CAPA_NODOS, wkb("Point"), CAMPOS_NODOS),
        (CAPA_TRAMOS, wkb("LineString"), CAMPOS_TRAMOS),
        (CAPA_SECTORES, wkb("Polygon"), CAMPOS_SECTORES),
        (CAPA_LOTES, wkb("Polygon"), CAMPOS_LOTES),
    ]
    for i, (nombre, tipo_wkb, defs) in enumerate(plantillas):
        opciones = QgsVectorFileWriter.SaveVectorOptions()
        opciones.driverName = "GPKG"
        opciones.layerName = nombre
        opciones.fileEncoding = "UTF-8"
        opciones.actionOnExistingFile = (
            buscar_enum(QgsVectorFileWriter, "CreateOrOverwriteFile")
            if i == 0
            else buscar_enum(QgsVectorFileWriter, "CreateOrOverwriteLayer")
        )
        err = QgsVectorFileWriter.create(
            ruta_gpkg, _fields(defs), tipo_wkb, crs, QgsCoordinateTransformContext(), opciones
        )
        if err.hasError():
            mensajes.append(f"Error creando la capa {nombre}: {err.errorMessage()}")
            return None, None, mensajes
        del err

    nodos = QgsVectorLayer(f"{ruta_gpkg}|layername={CAPA_NODOS}", CAPA_NODOS, "ogr")
    tramos = QgsVectorLayer(f"{ruta_gpkg}|layername={CAPA_TRAMOS}", CAPA_TRAMOS, "ogr")
    if not (nodos.isValid() and tramos.isValid()):
        mensajes.append("Las capas se crearon pero no se pudieron abrir.")
        return None, None, mensajes
    return nodos, tramos, mensajes


def ruta_gpkg_de(capa: QgsVectorLayer) -> Optional[str]:
    """Archivo .gpkg del que sale la capa, si viene de uno."""
    fuente = capa.source() if capa is not None else ""
    if "|" in fuente:
        fuente = fuente.split("|", 1)[0]
    return fuente if fuente.lower().endswith(".gpkg") and os.path.exists(fuente) else None


def asegurar_capa_calles(
    ruta_gpkg: str, crs_epsg: int
) -> Tuple[Optional[QgsVectorLayer], List[str]]:
    """La capa de calles del mismo GeoPackage; se crea la primera vez.

    Se hace igual que la de subunidades y por el mismo motivo: un proyecto hecho
    con una versión anterior no la tiene, y obligar a rehacer las capas por
    añadir una sería desproporcionado.
    """
    return _asegurar_capa(ruta_gpkg, crs_epsg, CAPA_CALLES, CAMPOS_CALLES)


def asegurar_capas_de_siembra(
    ruta_gpkg: str, crs_epsg: int
) -> Tuple[Optional[QgsVectorLayer], Optional[QgsVectorLayer], List[str]]:
    """Las dos capas del marco de plantación: líneas y plantas.

    Van en el mismo GeoPackage que el resto y se crean la primera vez que hacen
    falta, como la de subunidades y la de calles: un proyecto hecho con una versión
    anterior no las tiene, y obligar a rehacer las capas por añadir dos sería
    desproporcionado.
    """
    lineas, m1 = _asegurar_capa(
        ruta_gpkg, crs_epsg, CAPA_LINEAS_SIEMBRA, CAMPOS_LINEAS_SIEMBRA, "LineString"
    )
    plantas, m2 = _asegurar_capa(
        ruta_gpkg, crs_epsg, CAPA_PLANTAS, CAMPOS_PLANTAS, "Point"
    )
    return lineas, plantas, m1 + m2


def _asegurar_capa(
    ruta_gpkg: str, crs_epsg: int, nombre: str, defs, geom: str = "Polygon"
) -> Tuple[Optional[QgsVectorLayer], List[str]]:
    mensajes: List[str] = []
    capa = QgsVectorLayer(f"{ruta_gpkg}|layername={nombre}", nombre_visible(nombre), "ogr")
    if capa.isValid():
        return capa, mensajes
    opciones = QgsVectorFileWriter.SaveVectorOptions()
    opciones.driverName = "GPKG"
    opciones.layerName = nombre
    opciones.fileEncoding = "UTF-8"
    opciones.actionOnExistingFile = buscar_enum(
        QgsVectorFileWriter, "CreateOrOverwriteLayer"
    )
    err = QgsVectorFileWriter.create(
        ruta_gpkg,
        _fields(defs),
        wkb(geom),
        QgsCoordinateReferenceSystem(f"EPSG:{crs_epsg}"),
        QgsCoordinateTransformContext(),
        opciones,
    )
    if err.hasError():
        mensajes.append(f"Error creando la capa {nombre}: {err.errorMessage()}")
        return None, mensajes
    del err
    capa = QgsVectorLayer(f"{ruta_gpkg}|layername={nombre}", nombre_visible(nombre), "ogr")
    if not capa.isValid():
        mensajes.append(f"La capa {nombre_visible(nombre)} se creó pero no se pudo abrir.")
        return None, mensajes
    mensajes.append(f"Capa «{nombre_visible(nombre)}» creada.")
    return capa, mensajes


def asegurar_capa_subunidades(
    ruta_gpkg: str, crs_epsg: int
) -> Tuple[Optional[QgsVectorLayer], List[str]]:
    return _asegurar_capa(ruta_gpkg, crs_epsg, CAPA_SUBUNIDADES, CAMPOS_SUBUNIDADES)


def asegurar_capa_lotes(
    ruta_gpkg: str, crs_epsg: int
) -> Tuple[Optional[QgsVectorLayer], List[str]]:
    """La capa de fundos, en el GeoPackage de la red.

    Se crea la primera vez que hace falta, como las de subunidades o calles: un
    proyecto de una versión anterior no la tiene.
    """
    return _asegurar_capa(ruta_gpkg, crs_epsg, CAPA_LOTES, CAMPOS_LOTES)


def buscar_capa_por_nombre(nombre: str) -> Optional[QgsVectorLayer]:
    """La capa de diseño de esa tabla (no una vista de resultados).

    Se reconoce por su nombre de antes, por el de la leyenda o por la tabla del
    GeoPackage (`es_capa`). Si hay varias, gana la que se llama exactamente así.
    """
    candidata = None
    for capa in QgsProject.instance().mapLayers().values():
        if not _es_del_diseno(capa) or _es_vista_derivada(capa):
            continue
        try:
            if not es_capa(capa, nombre):
                continue
            if capa.name() in (nombre, nombre_visible(nombre)):
                return capa
            if candidata is None:
                candidata = capa
        except (AttributeError, RuntimeError):
            continue
    return candidata


def asegurar_capa_sectores(
    ruta_gpkg: str, crs_epsg: int
) -> Tuple[Optional[QgsVectorLayer], List[str]]:
    """Abre la capa de subunidades del GeoPackage; la crea si aún no está.

    Los proyectos hechos con versiones anteriores del plugin no la tienen, así
    que se añade al mismo GeoPackage en vez de obligar a rehacer las capas.
    """
    mensajes: List[str] = []
    capa = QgsVectorLayer(f"{ruta_gpkg}|layername={CAPA_SECTORES}",
                          nombre_visible(CAPA_SECTORES), "ogr")
    if capa.isValid():
        return capa, mensajes

    opciones = QgsVectorFileWriter.SaveVectorOptions()
    opciones.driverName = "GPKG"
    opciones.layerName = CAPA_SECTORES
    opciones.fileEncoding = "UTF-8"
    opciones.actionOnExistingFile = buscar_enum(
        QgsVectorFileWriter, "CreateOrOverwriteLayer"
    )
    err = QgsVectorFileWriter.create(
        ruta_gpkg,
        _fields(CAMPOS_SECTORES),
        wkb("Polygon"),
        QgsCoordinateReferenceSystem(f"EPSG:{crs_epsg}"),
        QgsCoordinateTransformContext(),
        opciones,
    )
    if err.hasError():
        mensajes.append(f"Error creando la capa {nombre_visible(CAPA_SECTORES)}: "
                        f"{err.errorMessage()}")
        return None, mensajes
    del err

    capa = QgsVectorLayer(f"{ruta_gpkg}|layername={CAPA_SECTORES}",
                          nombre_visible(CAPA_SECTORES), "ogr")
    if not capa.isValid():
        mensajes.append(f"La capa {nombre_visible(CAPA_SECTORES)} se creó pero no se pudo abrir.")
        return None, mensajes
    mensajes.append(f"Capa «{nombre_visible(CAPA_SECTORES)}» añadida al GeoPackage.")
    return capa, mensajes


# ---------------------------------------------------------------------------
# Catálogo de tuberías como tablas del GeoPackage
# ---------------------------------------------------------------------------


def _etiqueta_ordenable(texto: str, numero: float, anchura: int = 3) -> str:
    """Rellena con ceros el número de una etiqueta para que ordene por tamaño.

    Hace falta porque el widget *Value Relation* de QGIS **siempre** ordena la
    lista —por la clave o por el valor mostrado, según se le pida— y las dos
    son texto: no existe la opción de respetar el orden en que se escribieron
    las filas. Ordenando como texto, «110 mm» cae antes que «16 mm» y «10"»
    entre «1"» y «12"», que es exactamente lo que salía.

    Se rellena con **ceros y no con espacios** a propósito. Un espacio delante
    ordenaría bien en una comparación byte a byte, pero QGIS compara con
    `localeAwareCompare`, y ahí el espacio puede tener peso ignorable según la
    intercalación: el cero no depende de nada.
    """
    entero = f"{numero:0{anchura}.0f}" if anchura else f"{numero:g}"
    return f"{entero} {texto}" if texto else entero


def _clase_ordenable(clase: str, pn_bar: float) -> str:
    """«PN 3.2» -> «PN 03.2», «C-5» -> «C-05.0». Mismo nombre, ordenable."""
    import re

    return re.sub(
        r"\d+(?:\.\d+)?", lambda _m: f"{pn_bar:04.1f}", clase, count=1
    )


def _filas_catalogo(catalogo):
    """Las tres tablas, como listas de diccionarios listos para escribir."""
    materiales = [{"material": m} for m in catalogo.materiales()]

    clases = []
    vistas = set()
    for t in catalogo.tuberias:
        if (t.material, t.clase) in vistas:
            continue
        vistas.add((t.material, t.clase))
        clases.append(
            {
                "material": t.material,
                "clase": t.clase,
                "pn_bar": t.pn_bar,
                "etiqueta": f"{_clase_ordenable(t.clase, t.pn_bar)}  ({t.pn_bar:g} bar)",
            }
        )
    clases.sort(key=lambda c: (catalogo.materiales().index(c["material"]), c["pn_bar"]))

    tuberias = []
    for t in sorted(catalogo.tuberias, key=lambda x: (x.material, x.pn_bar, x.de_mm)):
        tuberias.append(
            {
                "material": t.material,
                "clase": t.clase,
                "nominal": t.nominal,
                "pn_bar": t.pn_bar,
                "de_mm": t.de_mm,
                "di_mm": t.di_mm,
                "espesor_mm": t.espesor_mm,
                "sdr": t.sdr,
                "c_hw": t.c_hw,
                "rug_mm": t.rug_mm,
                # el diámetro exterior, para poder ordenar la tabla a mano
                "orden": int(round(t.de_mm * 10)),
                # lo que se ve en el desplegable. Lleva el exterior delante y
                # relleno con ceros porque es lo único que ordena de menor a
                # mayor en el widget de QGIS; en el PVC se añade además la
                # llamada en pulgadas, que es como se pide en obra.
                "etiqueta": _etiqueta_ordenable(
                    "mm" if '"' not in t.nominal else f'mm · {t.nominal}', t.de_mm
                ),
            }
        )
    return {
        CAPA_CAT_MATERIALES: (CAMPOS_CAT_MATERIALES, materiales),
        CAPA_CAT_CLASES: (CAMPOS_CAT_CLASES, clases),
        CAPA_CAT_TUBERIAS: (CAMPOS_CAT_TUBERIAS, tuberias),
    }


def ruta_del_geopackage(capa) -> str:
    """El .gpkg del que sale una capa, o cadena vacía si no viene de uno.

    La fuente de una capa de GeoPackage es «/ruta/red.gpkg|layername=red_tramos»,
    así que basta con quedarse con lo de delante de la barra.
    """
    try:
        fuente = capa.source()
    except (AttributeError, RuntimeError):
        return ""
    ruta = str(fuente or "").split("|", 1)[0]
    return ruta if ruta.lower().endswith(".gpkg") else ""


def escribir_tablas_catalogo(ruta_gpkg: str, catalogo) -> Tuple[List, List[str]]:
    """Escribe (o rehace) las tres tablas del catálogo en el GeoPackage.

    Se rehacen enteras en cada llamada en lugar de actualizarse: el catálogo es
    de solo consulta para el formulario, y media tabla vieja mezclada con media
    nueva es la clase de estado que hace elegir una tubería que ya no existe.
    """
    mensajes: List[str] = []
    if not ruta_gpkg or catalogo is None:
        return [], ["Sin GeoPackage o sin catálogo: no se escribieron las tablas."]

    capas = []
    for nombre, (defs, filas) in _filas_catalogo(catalogo).items():
        opciones = QgsVectorFileWriter.SaveVectorOptions()
        opciones.driverName = "GPKG"
        opciones.layerName = nombre
        opciones.fileEncoding = "UTF-8"
        opciones.actionOnExistingFile = buscar_enum(
            QgsVectorFileWriter, "CreateOrOverwriteLayer"
        )
        err = QgsVectorFileWriter.create(
            ruta_gpkg,
            _fields(defs),
            wkb("NoGeometry"),
            QgsCoordinateReferenceSystem(),
            QgsCoordinateTransformContext(),
            opciones,
        )
        if err.hasError():
            mensajes.append(f"No se pudo crear la tabla {nombre}: {err.errorMessage()}")
            return capas, mensajes
        del err

        capa = QgsVectorLayer(f"{ruta_gpkg}|layername={nombre}", nombre, "ogr")
        if not capa.isValid():
            mensajes.append(f"La tabla {nombre} se creó pero no se pudo abrir.")
            return capas, mensajes
        campos = capa.fields()
        nuevos = []
        for fila in filas:
            f = QgsFeature(campos)
            for clave, valor in fila.items():
                i = campos.indexOf(clave)
                if i >= 0:
                    f.setAttribute(i, valor)
            nuevos.append(f)
        ok, _ = capa.dataProvider().addFeatures(nuevos)
        if not ok:
            mensajes.append(f"No se pudieron escribir las filas de {nombre}.")
            return capas, mensajes
        capa.updateExtents()
        capas.append(capa)

    mensajes.append(
        f"Catálogo escrito en el GeoPackage: {len(catalogo.tuberias)} tuberías en "
        f"{len(capas)} tabla(s)."
    )
    return capas, mensajes


def buscar_capas_catalogo() -> dict:
    """Las tablas del catálogo que estén cargadas en el proyecto, por nombre."""
    fuera = {}
    try:
        capas = QgsProject.instance().mapLayers().values()
    except (RuntimeError, AttributeError):
        return fuera
    for capa in capas:
        if isinstance(capa, QgsVectorLayer) and capa.name() in CAPAS_CATALOGO:
            fuera[capa.name()] = capa
    return fuera


def quitar_catalogo() -> int:
    """Saca del proyecto las tablas del catálogo. Devuelve cuántas quitó."""
    proyecto = QgsProject.instance()
    cargadas = buscar_capas_catalogo()
    for capa in cargadas.values():
        try:
            proyecto.removeMapLayer(capa.id())
        except (RuntimeError, AttributeError):
            continue
    return len(cargadas)


def registrar_catalogo(capas) -> None:
    """Mete las tablas del catálogo en el proyecto, agrupadas y al fondo.

    Tienen que estar en el proyecto o los desplegables del formulario no
    encuentran a qué apuntan. Van en su propio grupo para no mezclarse con las
    capas del diseño, y colapsado porque no son algo que se mire.
    """
    if not capas:
        return
    proyecto = QgsProject.instance()
    existentes = {c.name() for c in proyecto.mapLayers().values()}
    nuevas = [c for c in capas if c.name() not in existentes]
    if not nuevas:
        return
    raiz = None
    try:
        raiz = proyecto.layerTreeRoot()
    except (RuntimeError, AttributeError):
        raiz = None
    if raiz is None:
        for capa in nuevas:
            proyecto.addMapLayer(capa)
        return
    from . import organizar

    grupo = organizar.buscar("catalogos", raiz) or raiz.findGroup("Catálogo de tuberías")
    if grupo is None:
        grupo = organizar.asegurar("catalogos", raiz)
    if grupo is None:
        grupo = raiz.insertGroup(len(raiz.children()), "Catálogo de tuberías")
    for capa in nuevas:
        proyecto.addMapLayer(capa, False)
        if grupo is not None:
            grupo.addLayer(capa)
    try:
        grupo.setExpanded(False)
    except (RuntimeError, AttributeError):
        pass


def catalogo_al_dia(capas: dict, catalogo) -> bool:
    """Si las tablas cargadas son las que produciría esta versión del plugin.

    Hace falta porque las tablas se quedan escritas en el GeoPackage del
    usuario, y una versión nueva del plugin puede cambiar lo que hay dentro sin
    cambiar los nombres ni el número de tablas. Pasó al estrenar las etiquetas
    ordenables: el proyecto ya tenía las tres tablas de la versión anterior, se
    daban por buenas, y el desplegable seguía enseñando la descripción larga y
    ordenada alfabéticamente. Comprobar solo que las tablas «están» no basta;
    hay que mirar si dicen lo mismo.

    Se comparan la cuenta de filas y las etiquetas, que es lo que se ve y lo
    que ordena. No se compara todo: con eso ya no queda ninguna diferencia que
    importe y pase inadvertida.
    """
    if len(capas) != len(CAPAS_CATALOGO):
        return False
    esperado = _filas_catalogo(catalogo)
    for nombre, (_defs, filas) in esperado.items():
        capa = capas.get(nombre)
        if capa is None:
            return False
        try:
            actuales = list(capa.getFeatures())
        except (RuntimeError, AttributeError):
            return False
        if len(actuales) != len(filas):
            return False
        if "etiqueta" not in (_defs and [d[0] for d in _defs]):
            continue
        vistas = {str(f["etiqueta"] or "") for f in actuales}
        if vistas != {str(fila.get("etiqueta", "")) for fila in filas}:
            return False
    return True


def asegurar_catalogo(capa_referencia, catalogo, rehacer: bool = False):
    """Deja las tablas del catálogo escritas y cargadas. (capas, mensajes).

    `capa_referencia` es cualquier capa del proyecto —normalmente `red_tramos`—
    de la que sacar la ruta del GeoPackage.
    """
    cargadas = buscar_capas_catalogo()
    if not rehacer and catalogo_al_dia(cargadas, catalogo):
        return list(cargadas.values()), []
    # las que hubiera se quitan del proyecto: reescribir la tabla por debajo
    # deja a la capa cargada con datos de antes, y el desplegable seguiría
    # leyendo lo viejo
    quitar_catalogo()
    ruta = ruta_del_geopackage(capa_referencia)
    if not ruta:
        return [], [
            "Las capas de la red no salen de un GeoPackage, así que no se pudo "
            "escribir el catálogo de tuberías: los desplegables del formulario "
            "se quedan con la lista fija."
        ]
    capas, mensajes = escribir_tablas_catalogo(ruta, catalogo)
    if capas:
        registrar_catalogo(capas)
    return capas, mensajes


def registrar(
    nodos: QgsVectorLayer,
    tramos: QgsVectorLayer,
    sectores: Optional[QgsVectorLayer] = None,
    extra=None,
) -> None:
    """Mete en el proyecto las capas que aún no estén, de abajo arriba.

    `extra` son capas auxiliares —las calles, por ejemplo— que van al fondo:
    debajo de las subunidades, porque son el suelo sobre el que se dibuja todo lo
    demás y taparían la red.
    """
    proyecto = QgsProject.instance()
    existentes = {c.name() for c in proyecto.mapLayers().values()}
    # extra al fondo, luego subunidades, tramos encima, nodos arriba del todo
    for capa in list(extra or []) + [sectores, tramos, nodos]:
        if capa is not None and capa.name() not in existentes:
            proyecto.addMapLayer(capa)


def _es_del_diseno(capa) -> bool:
    """Si esta capa es candidata a ser una de las de la red.

    Descarta las tablas del catálogo. Desde que el catálogo vive dentro del
    mismo GeoPackage, cualquier búsqueda que recorra el proyecto se las
    encuentra, y son tablas sin geometría: preguntarles por su tipo geométrico
    es la clase de llamada que en un doble revienta y en QGIS devuelve algo que
    no significa nada.
    """
    if not isinstance(capa, QgsVectorLayer):
        return False
    try:
        return capa.name() not in CAPAS_CATALOGO
    except (RuntimeError, AttributeError):
        return False


#: Los grupos que crea el propio plugin con vistas de las capas de diseño. Tiene
#: que coincidir con `grupo_resultados.NOMBRE_GRUPO` y `NOMBRE_GRUPO_TURNOS`;
#: hay una prueba que lo vigila, porque son dos archivos distintos.
GRUPOS_DERIVADOS = ("Red completa", "Turnos de riego", "Resultados")
#: El grupo del panel Presentación (capas en memoria hechas de la red).
GRUPOS_PRESENTACION = ("Presentación",)
PROPIEDAD_PRESENTACION = "agroft_hidraulica/presentacion"


def _es_vista_derivada(capa) -> bool:
    """¿Es una de las vistas de resultados y no la capa de diseño?

    Las vistas del grupo «Resultados» apuntan al MISMO GeoPackage y tienen los
    MISMOS campos que `red_nodos` y `red_tramos` —esa es su gracia: no duplican
    ni un dato—, así que una búsqueda por firma de campos las confunde con la
    capa de diseño. Y una de ellas, «Estado de los emisores»,
    lleva además un filtro: si el plugin se queda con ella creyendo que es
    `red_nodos`, ve la red que deja pasar el filtro —a menudo ninguna—, y a
    partir de ahí no hay fuente, no hay ruta y ninguna herramienta responde.
    """
    try:
        if capa.subsetString():
            return True
    except (RuntimeError, AttributeError):
        pass
    try:
        if capa.customProperty(PROPIEDAD_PRESENTACION):
            return True
    except (RuntimeError, AttributeError, TypeError):
        pass
    try:
        nodo = QgsProject.instance().layerTreeRoot().findLayer(capa.id())
        while nodo is not None:
            nombre = getattr(nodo, "name", lambda: "")()
            if nombre in GRUPOS_DERIVADOS or nombre in GRUPOS_PRESENTACION:
                return True
            nodo = nodo.parent()
    except (RuntimeError, AttributeError, TypeError):
        pass
    return False


def buscar_capas() -> Tuple[Optional[QgsVectorLayer], Optional[QgsVectorLayer]]:
    """Localiza las capas de la red en el proyecto abierto.

    El nombre manda sobre la firma de campos: `red_nodos` es `red_nodos` aunque
    haya media docena de vistas suyas con los mismos campos. La firma queda como
    respaldo para el proyecto en que alguien renombró la capa.
    """
    proyecto = QgsProject.instance()
    nodos = tramos = None
    cand_nodos = cand_tramos = None
    for capa in proyecto.mapLayers().values():
        if not _es_del_diseno(capa) or _es_vista_derivada(capa):
            continue
        nombres = {f.name() for f in capa.fields()}
        if capa.geometryType() == GEOM_PUNTO:
            if capa.name() == CAPA_NODOS:
                nodos = capa
            elif cand_nodos is None and {"id", "tipo", "cota", "emisor"} <= nombres:
                cand_nodos = capa
        if capa.geometryType() == GEOM_LINEA:
            if capa.name() == CAPA_TRAMOS:
                tramos = capa
            elif cand_tramos is None and {"id", "nodo_ini", "nodo_fin", "di_mm"} <= nombres:
                cand_tramos = capa
    return (nodos or cand_nodos), (tramos or cand_tramos)


def buscar_capa_sectores() -> Optional[QgsVectorLayer]:
    """Localiza la capa de subunidades de riego en el proyecto abierto."""
    proyecto = QgsProject.instance()
    candidata = None
    for capa in proyecto.mapLayers().values():
        if not _es_del_diseno(capa) or _es_vista_derivada(capa):
            continue
        if capa.geometryType() != GEOM_POLIGONO:
            continue
        if es_capa(capa, CAPA_SECTORES):
            return capa
        # el fundo y el área regada tienen la misma firma: no son subunidades
        if es_capa(capa, CAPA_LOTES) or es_capa(capa, CAPA_SUBUNIDADES):
            continue
        nombres = {f.name() for f in capa.fields()}
        if {"id", "nombre", "area_ha"} <= nombres and candidata is None:
            candidata = capa
    return candidata


def validar_esquema(capa: QgsVectorLayer, cuales: str) -> List[str]:
    """Comprueba que la capa tenga los campos que el plugin necesita."""
    defs = ESQUEMAS[cuales]
    presentes = {f.name() for f in capa.fields()}
    faltan = [n for n, *_ in defs if n not in presentes]
    if faltan:
        return [f"A la capa '{capa.name()}' le faltan campos: {', '.join(faltan)}"]
    return []


def agregar_campos_faltantes(capa: QgsVectorLayer, cuales: str) -> int:
    """Añade a una capa existente los campos del esquema que le falten."""
    defs = ESQUEMAS[cuales]
    presentes = {f.name() for f in capa.fields()}
    nuevos = [crear_campo(n, t, l, p) for n, t, l, p in defs if n not in presentes]
    if not nuevos:
        return 0
    capa.dataProvider().addAttributes(nuevos)
    capa.updateFields()
    return len(nuevos)
