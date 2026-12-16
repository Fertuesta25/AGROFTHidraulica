"""Formulario de atributos de las capas: pestañas, filas y campos condicionales.

Las capas del plugin tienen veintitantos campos con nombres cortos pensados para
EPANET (`c_hw`, `j_mkm`, `p_req`). En el formulario que QGIS genera solo con eso,
editar un nodo es adivinar. Aquí se configura el formulario nativo —el mismo que
sale con Identificar o con la tabla de atributos— para que cada campo tenga un
nombre legible, su unidad, un desplegable donde los valores son cerrados, y los
resultados del cálculo en solo lectura.

Dos cosas gobiernan la disposición:

* **Pestañas de verdad.** Desde QGIS 3.32 un contenedor nace como *group box*, así
  que hay que pedirle el tipo `Tab` explícitamente; si no, las pestañas salen
  apiladas una debajo de otra. En versiones anteriores el equivalente es
  `setIsGroupBox(False)`.
* **Campos que aparecen según el tipo.** Un lateral no tiene curva de bomba y una
  bomba no tiene diámetro. Cada contenedor lleva una expresión de visibilidad
  sobre el campo `tipo`, de modo que el formulario enseña solo lo que ese
  elemento necesita en vez de veintitantas casillas, la mitad vacías.

Se configura el formulario nativo y no un diálogo propio a propósito: así
funciona con las herramientas de siempre de QGIS, se guarda en el proyecto y el
usuario puede seguir retocándolo desde Propiedades de la capa.
"""

from __future__ import annotations

from ..core.registro import silenciado

from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

from qgis.core import (
    QgsDefaultValue,
    QgsEditFormConfig,
    QgsEditorWidgetSetup,
    QgsVectorLayer,
)

from ..compat import buscar_enum

# Campos que son del formato, no del modelo: no se muestran.
TECNICOS = ("fid", "ogc_fid")


@dataclass
class Contenedor:
    """Una pestaña, un grupo o una fila del formulario."""

    titulo: str = ""
    tipo: str = "tab"                   # "tab" | "grupo" | "fila"
    campos: List[str] = field(default_factory=list)
    hijos: List["Contenedor"] = field(default_factory=list)
    visible: str = ""                   # expresión de QGIS; "" = siempre visible
    columnas: int = 1

    def nombres(self) -> List[str]:
        """Todos los campos que cuelgan de aquí, incluidos los de los hijos."""
        salida = list(self.campos)
        for h in self.hijos:
            salida.extend(h.nombres())
        return salida


def campos_de(contenedores: Sequence[Contenedor]) -> List[str]:
    salida: List[str] = []
    for c in contenedores:
        salida.extend(c.nombres())
    return salida


# ---------------------------------------------------------------------------
# Alias y unidades
# ---------------------------------------------------------------------------

ALIAS_NODOS: Dict[str, str] = {
    "id": "Identificador",
    "tipo": "Tipo de nodo",
    "etiqueta": "Descripción",
    "subunidad": "Subunidad",
    "cota": "Cota del terreno",
    "emisor": "Modelo de emisor",
    "q_nom_lh": "Caudal nominal",
    "p_req": "Presión requerida",
    "carga_fija": "Nivel del agua (carga fija)",
    "niv_ini": "Nivel inicial",
    "niv_min": "Nivel mínimo",
    "niv_max": "Nivel máximo",
    "diam_tq": "Diámetro del tanque",
    "vol_min": "Volumen mínimo",
    "demanda_ls": "Demanda impuesta",
    "presion": "Presión calculada",
    "carga": "Carga calculada",
    "q_emit_lh": "Caudal emitido",
    "q_pct": "Caudal sobre el nominal",
    "estado_em": "Estado del emisor",
    "n_emis": "Emisores en el nodo",
}

ALIAS_TRAMOS: Dict[str, str] = {
    "id": "Identificador",
    "tipo": "Tipo de tramo",
    "etiqueta": "Descripción",
    "subunidad": "Subunidad",
    "nodo_ini": "Nodo inicial",
    "nodo_fin": "Nodo final",
    "longitud": "Longitud",
    "material": "Material",
    "clase": "Clase / presión nominal",
    "nominal": "Diámetro comercial",
    "di_mm": "Diámetro interno",
    "c_hw": "C de Hazen-Williams",
    "rug_mm": "Rugosidad absoluta",
    "costo_m": "Costo por metro",
    "k_local": "K de accesorios",
    "abierto": "Abierto",
    "valvula": "Tipo de válvula",
    "consigna": "Consigna",
    "diam_val": "Diámetro de la válvula",
    "curva_val": "Curva de la válvula",
    "curva": "Curva H-Q (Q,H en L/s y m)",
    "vel_bomba": "Velocidad de giro",
    "efic_bomba": "Eficiencia",
    "f_salidas": "Factor de Christiansen",
    "q_ls": "Caudal calculado",
    "v_ms": "Velocidad calculada",
    "hf_m": "Pérdida de carga total",
    "hf_c_m": "· por fricción",
    "hf_l_m": "· por accesorios",
    "j_mkm": "Gradiente de fricción",
}

ALIAS_SECTORES: Dict[str, str] = {
    "id": "Identificador",
    "nombre": "Nombre de la subunidad",
    "cultivo": "Cultivo",
    "turno": "Turno de riego",
    "area_ha": "Superficie",
    "retiro_m": "Retiro del borde",
    "notas": "Notas",
    "orden": "Orden",
    "lote": "Fundo",
}

# campo -> (sufijo, decimales, mínimo, máximo)
RANGOS_NODOS = {
    "cota": ("m.s.n.m.", 3, -500.0, 9000.0),
    "q_nom_lh": ("L/h", 3, 0.0, 1e6),
    "p_req": ("m.c.a.", 2, 0.0, 500.0),
    "carga_fija": ("m.s.n.m.", 3, -500.0, 9000.0),
    "niv_ini": ("m sobre el fondo", 3, 0.0, 200.0),
    "niv_min": ("m sobre el fondo", 3, 0.0, 200.0),
    "niv_max": ("m sobre el fondo", 3, 0.0, 200.0),
    "diam_tq": ("m", 3, 0.0, 200.0),
    "vol_min": ("m³", 3, 0.0, 1e6),
    "demanda_ls": ("L/s", 4, 0.0, 1e4),
    "presion": ("m.c.a.", 2, -1e4, 1e4),
    "carga": ("m.s.n.m.", 3, -1e4, 1e4),
    "q_emit_lh": ("L/h", 3, 0.0, 1e7),
    "q_pct": ("%", 1, 0.0, 1000.0),
}

RANGOS_TRAMOS = {
    "longitud": ("m", 3, 0.0, 1e6),
    "di_mm": ("mm", 2, 0.0, 5000.0),
    "c_hw": ("", 1, 50.0, 200.0),
    "rug_mm": ("mm", 5, 0.0, 10.0),
    "costo_m": ("/m", 2, 0.0, 1e6),
    "k_local": ("", 3, 0.0, 100.0),
    # la consigna cambia de unidad con el tipo de válvula —m.c.a. en la PRV,
    # L/s en la FCV, K adimensional en la TCV—, así que el sufijo se deja vacío
    # y la unidad se dice en el propio desplegable del tipo
    "consigna": ("", 4, -1e4, 1e4),
    "diam_val": ("mm", 2, 0.0, 5000.0),
    "vel_bomba": ("", 3, 0.0, 2.0),
    "efic_bomba": ("", 3, 0.0, 1.0),
    "f_salidas": ("", 5, 0.0, 1.0),
    "q_ls": ("L/s", 4, -1e6, 1e6),
    "v_ms": ("m/s", 3, -100.0, 100.0),
    "hf_m": ("m", 4, -1e4, 1e4),
    "hf_c_m": ("m", 4, -1e4, 1e4),
    "hf_l_m": ("m", 4, -1e4, 1e4),
    "j_mkm": ("m/km", 3, -1e6, 1e6),
}

ALIAS_LOTES: Dict[str, str] = {
    "id": "Identificador",
    "nombre": "Nombre del fundo",
    "propietario": "Propietario",
    "cultivo": "Cultivo",
    "area_ha": "Superficie",
    "notas": "Notas",
    "orden": "Orden",
}

RANGOS_LOTES = {
    "area_ha": ("ha", 4, 0.0, 1e7),
}

RANGOS_SECTORES = {
    "area_ha": ("ha", 4, 0.0, 1e6),
    "retiro_m": ("m", 2, 0.0, 500.0),
}

TIPOS_NODO = [
    ("Unión", "union"),
    ("Emisor", "emisor"),
    ("Hidrante", "hidrante"),
    ("Reservorio (gravedad)", "reservorio"),
    ("Bombeo (succión)", "bombeo"),
    ("Válvula (nodo regulado)", "valvula"),
    ("Tanque (con nivel)", "tanque"),
    ("Fuente (proyectos anteriores)", "fuente"),
]

TIPOS_TRAMO = [
    ("Lateral", "lateral"),
    ("Portalateral", "portalateral"),
    ("Secundaria", "secundaria"),
    ("Matriz", "matriz"),
    ("Impulsión", "impulsion"),
    ("Bomba", "bomba"),
    ("Válvula", "valvula"),
]

#: La consigna significa una cosa distinta en cada tipo, así que la unidad va
#: en la propia etiqueta: es donde el usuario la está mirando al elegir.
TIPOS_VALVULA = [
    ("PRV (Válvula Reductora de Presión) · consigna en m.c.a.", "PRV"),
    ("PSV (Válvula de Mantenimiento de Presión) · m.c.a.", "PSV"),
    ("FCV (Válvula de Control de Caudal) · L/s", "FCV"),
    ("PBV (Válvula Rompedora de Presión) · m", "PBV"),
    ("TCV (Válvula de Regulación por Estrangulamiento) · coeficiente K", "TCV"),
    ("GPV (Válvula de Propósito General) · curva", "GPV"),
    ("PCV (Válvula de Control Posicional) · % de apertura", "PCV"),
]

# ---------------------------------------------------------------------------
# Expresiones de visibilidad
# ---------------------------------------------------------------------------

ES_FUENTE = "\"tipo\" IN ('reservorio', 'bombeo', 'fuente')"
ES_TANQUE = "\"tipo\" = 'tanque'"
ES_CONSUMO = "\"tipo\" IN ('emisor', 'hidrante')"
ES_EMISOR = "\"tipo\" = 'emisor'"
ES_BOMBA = "\"tipo\" = 'bomba'"
ES_VALVULA = "\"tipo\" = 'valvula'"
#: La pestaña de tubería no vale ni para la bomba ni para la válvula: ninguna de
#: las dos es un tubo, y enseñarles diámetro interior y rugosidad invita a
#: rellenar campos que no se usan.
ES_TUBERIA = "\"tipo\" NOT IN ('bomba', 'valvula') OR \"tipo\" IS NULL"
#: Lo que tienen en común la tubería y la válvula, y la bomba no: una K de
#: accesorios y un estado abierto/cerrado. Van en la identificación y no
#: repetidos en las dos pestañas: un campo en dos sitios del mismo formulario se
#: edita dos veces y el usuario nunca sabe cuál mira.
NO_ES_BOMBA = "\"tipo\" <> 'bomba' OR \"tipo\" IS NULL"


PESTANAS_NODOS = [
    Contenedor(
        "Identificación",
        campos=["id", "tipo", "etiqueta", "subunidad"],
    ),
    Contenedor(
        "Terreno",
        campos=["cota"],
        hijos=[
            Contenedor(
                "Origen del agua",
                tipo="grupo",
                visible=ES_FUENTE,
                campos=["carga_fija"],
            ),
            Contenedor(
                "Tanque",
                tipo="grupo",
                visible=ES_TANQUE,
                hijos=[
                    Contenedor(tipo="fila", campos=["niv_ini", "niv_min", "niv_max"]),
                    Contenedor(tipo="fila", campos=["diam_tq", "vol_min"]),
                ],
            ),
        ],
    ),
    Contenedor(
        "Consumo",
        visible=ES_CONSUMO,
        hijos=[
            Contenedor(
                "Emisor",
                tipo="grupo",
                visible=ES_EMISOR,
                campos=["emisor"],
                hijos=[Contenedor(tipo="fila", campos=["q_nom_lh", "p_req", "n_emis"])],
            ),
            Contenedor(tipo="fila", campos=["demanda_ls"]),
        ],
    ),
    Contenedor(
        "Resultados",
        hijos=[
            Contenedor(tipo="fila", campos=["presion", "carga"]),
            Contenedor(tipo="fila", campos=["q_emit_lh", "q_pct"]),
            Contenedor(tipo="fila", campos=["estado_em"]),
        ],
    ),
]

PESTANAS_TRAMOS = [
    Contenedor(
        "Identificación",
        campos=["id", "tipo", "etiqueta", "subunidad"],
        hijos=[
            Contenedor(tipo="fila", campos=["nodo_ini", "nodo_fin"]),
            Contenedor(tipo="fila", campos=["longitud"]),
            Contenedor(
                "Estado y accesorios",
                tipo="grupo",
                visible=NO_ES_BOMBA,
                hijos=[Contenedor(tipo="fila", campos=["k_local", "abierto"])],
            ),
        ],
    ),
    Contenedor(
        "Tubería",
        visible=ES_TUBERIA,
        hijos=[
            Contenedor(tipo="fila", campos=["material", "clase", "nominal"]),
            Contenedor(tipo="fila", campos=["di_mm", "c_hw", "rug_mm"]),
            Contenedor(tipo="fila", campos=["costo_m", "f_salidas"]),
        ],
    ),
    Contenedor(
        "Bomba",
        visible=ES_BOMBA,
        campos=["curva"],
        hijos=[Contenedor(tipo="fila", campos=["vel_bomba", "efic_bomba"])],
    ),
    Contenedor(
        "Válvula",
        visible=ES_VALVULA,
        campos=["valvula", "curva_val"],
        hijos=[Contenedor(tipo="fila", campos=["consigna", "diam_val"])],
    ),
    Contenedor(
        "Resultados",
        hijos=[
            Contenedor(tipo="fila", campos=["q_ls", "v_ms"]),
            Contenedor(tipo="fila", campos=["hf_m", "j_mkm"]),
            Contenedor(tipo="fila", campos=["hf_c_m", "hf_l_m"]),
        ],
    ),
]

PESTANAS_SECTORES = [
    Contenedor(
        "Subunidad",
        campos=["id", "nombre", "orden", "lote"],
        hijos=[
            Contenedor(tipo="fila", campos=["cultivo", "turno"]),
            Contenedor(tipo="fila", campos=["area_ha", "retiro_m"]),
        ],
    ),
    Contenedor("Notas", campos=["notas"]),
]

PESTANAS_LOTES = [
    Contenedor(
        "Fundo",
        campos=["id", "nombre", "orden"],
        hijos=[
            Contenedor(tipo="fila", campos=["propietario", "cultivo"]),
            Contenedor(tipo="fila", campos=["area_ha"]),
        ],
    ),
    Contenedor("Notas", campos=["notas"]),
]

SOLO_LECTURA = {
    "nodos": ("presion", "carga", "q_emit_lh", "q_pct", "estado_em"),
    "tramos": ("q_ls", "v_ms", "hf_m", "hf_c_m", "hf_l_m", "j_mkm"),
    "sectores": ("area_ha",),
    "lotes": ("area_ha",),
}

ESQUEMA = {
    "nodos": (ALIAS_NODOS, RANGOS_NODOS, PESTANAS_NODOS),
    "tramos": (ALIAS_TRAMOS, RANGOS_TRAMOS, PESTANAS_TRAMOS),
    "sectores": (ALIAS_SECTORES, RANGOS_SECTORES, PESTANAS_SECTORES),
    "lotes": (ALIAS_LOTES, RANGOS_LOTES, PESTANAS_LOTES),
}


# ---------------------------------------------------------------------------
# Editores
# ---------------------------------------------------------------------------


def _mapa_valores(pares: Sequence[Tuple[str, str]]) -> QgsEditorWidgetSetup:
    """Desplegable. QGIS acepta la lista ordenada y, de vieja, el diccionario."""
    return QgsEditorWidgetSetup(
        "ValueMap", {"map": [{etiqueta: valor} for etiqueta, valor in pares]}
    )


def _rango(sufijo: str, decimales: int, minimo: float, maximo: float) -> QgsEditorWidgetSetup:
    config = {
        "Min": minimo,
        "Max": maximo,
        "Step": 10.0 ** (-decimales) if decimales else 1.0,
        "Style": "SpinBox",
        "AllowNull": True,
        "Precision": decimales,
    }
    if sufijo:
        config["Suffix"] = f" {sufijo}"
    return QgsEditorWidgetSetup("Range", config)


# ---------------------------------------------------------------------------
# Construcción del árbol del formulario
# ---------------------------------------------------------------------------


def _layout_arrastrar():
    """Disposición «arrastrar y soltar», que es la que admite pestañas."""
    valor = buscar_enum(QgsEditFormConfig, "TabLayout")
    if valor is not None:
        return valor
    from qgis.core import Qgis

    grupo = getattr(Qgis, "AttributeFormLayout", None)
    for nombre in ("DragAndDrop", "TabLayout"):
        candidato = getattr(grupo, nombre, None) if grupo is not None else None
        if candidato is not None:
            return candidato
    return None


def _tipo_contenedor(nombre: str):
    """`Qgis.AttributeEditorContainerType`, si esta versión lo tiene."""
    from qgis.core import Qgis

    grupo = getattr(Qgis, "AttributeEditorContainerType", None)
    return getattr(grupo, nombre, None) if grupo is not None else None


def _poner_tipo(contenedor, tipo: str) -> bool:
    """Pestaña, grupo o fila. Devuelve False si la versión no lo admite.

    Desde QGIS 3.32 el contenedor nace como *group box*: sin esto, las pestañas
    del formulario salen apiladas una debajo de otra. En 3.28 solo existe la
    distinción pestaña / grupo, y las filas caen a grupo.
    """
    objetivo = {"tab": "Tab", "grupo": "GroupBox", "fila": "Row"}[tipo]
    valor = _tipo_contenedor(objetivo)
    metodo = getattr(contenedor, "setType", None)
    if valor is not None and metodo is not None:
        try:
            metodo(valor)
            return True
        except (TypeError, ValueError):
            pass
    antiguo = getattr(contenedor, "setIsGroupBox", None)
    if antiguo is not None:
        try:
            antiguo(tipo != "tab")
            return tipo != "fila"        # la fila no existía antes de 3.32
        except (TypeError, ValueError):
            pass
    return False


def _visibilidad(contenedor, expresion: str) -> bool:
    if not expresion:
        return True
    try:
        from qgis.core import QgsExpression, QgsOptionalExpression

        contenedor.setVisibilityExpression(
            QgsOptionalExpression(QgsExpression(expresion), True)
        )
        return True
    except Exception:  # noqa: BLE001
        silenciado()
        return False


def _nuevo_contenedor(titulo: str, padre):
    from qgis.core import QgsAttributeEditorContainer

    for args in ((titulo, padre), (titulo,)):
        try:
            return QgsAttributeEditorContainer(*args)
        except (TypeError, ValueError):
            continue
    return None


def _nuevo_campo(nombre: str, indice: int, padre):
    from qgis.core import QgsAttributeEditorField

    try:
        return QgsAttributeEditorField(nombre, indice, padre)
    except (TypeError, ValueError):
        return None


def _construir(nodo: Contenedor, padre, campos, usados: set, avisos: List[str]):
    """Crea el contenedor de QGIS y todo lo que cuelga de él."""
    presentes = [n for n in nodo.nombres() if campos.indexOf(n) >= 0]
    if not presentes:
        return None                      # nada que enseñar: no se crea la pestaña

    contenedor = _nuevo_contenedor(nodo.titulo, padre)
    if contenedor is None:
        avisos.append("No se pudieron crear los contenedores del formulario.")
        return None
    if not _poner_tipo(contenedor, nodo.tipo):
        if nodo.tipo == "tab":
            avisos.append(
                "Esta versión de QGIS no deja fijar el tipo de contenedor: las "
                "pestañas se verán como grupos apilados."
            )
    if nodo.visible and not _visibilidad(contenedor, nodo.visible):
        avisos.append(
            f"No se pudo aplicar la condición de visibilidad de «{nodo.titulo}»: "
            "sus campos se mostrarán siempre."
        )
    try:
        contenedor.setCollapsed(False)
        contenedor.setColumnCount(max(1, nodo.columnas))
    except (AttributeError, TypeError):
        pass

    for nombre in nodo.campos:
        indice = campos.indexOf(nombre)
        if indice < 0:
            continue
        elemento = _nuevo_campo(nombre, indice, contenedor)
        if elemento is not None:
            contenedor.addChildElement(elemento)
            usados.add(nombre)
    for hijo in nodo.hijos:
        sub = _construir(hijo, contenedor, campos, usados, avisos)
        if sub is not None:
            contenedor.addChildElement(sub)
    return contenedor


# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# La tubería, desde el catálogo
# ---------------------------------------------------------------------------


def _clave_tuberia(material, clase, nominal) -> str:
    """La terna que identifica una tubería del catálogo, en una sola cadena."""
    partes = (str(material or ""), str(clase or ""), str(nominal or ""))
    return "|".join(p.strip() for p in partes)


def listas_de_tuberia(catalogo) -> Dict[str, List[Tuple[str, str]]]:
    """Los desplegables de material, clase y diámetro nominal.

    El orden importa más de lo que parece en una lista de cuarenta entradas:
    las clases van con el PVC delante y las PN por presión creciente, y los
    diámetros van agrupados por unidad —primero las pulgadas del PVC y luego
    los milímetros del PE— y dentro de cada grupo por tamaño. Ordenar los
    nominales como texto pondría «10"» entre «1"» y «12"», y «100 mm» antes
    que «16 mm».
    """
    if catalogo is None:
        return {}
    tubs = list(catalogo.tuberias)

    clases: Dict[str, float] = {}
    for t in tubs:
        clases.setdefault(t.clase, t.pn_bar)
    orden_clase = sorted(clases.items(), key=lambda kv: (kv[0][0] != "C", kv[1]))

    tamano: Dict[str, float] = {}
    for t in tubs:
        tamano[t.nominal] = min(tamano.get(t.nominal, t.de_mm), t.de_mm)
    orden_nominal = sorted(tamano.items(), key=lambda kv: ('"' not in kv[0], kv[1]))

    return {
        "material": [(m, m) for m in catalogo.materiales()],
        "clase": [(f"{c}  ({pn:g} bar)", c) for c, pn in orden_clase],
        "nominal": [(n, n) for n, _de in orden_nominal],
    }


#: Cómo se encadena cada desplegable con lo elegido encima. `current_value()`
#: lee el valor que el campo tiene **en el formulario abierto**, no el guardado,
#: que es lo que permite que al cambiar el material se rehaga la lista de clases
#: sin haber aceptado todavía.
FILTRO_CATALOGO = {
    "material": "",
    "clase": "\"material\" = current_value('material')",
    "nominal": (
        "\"material\" = current_value('material') AND "
        "\"clase\" = current_value('clase')"
    ),
}

#: Campo que se guarda, campo que se enseña, y si la lista se ordena por lo
#: que se enseña.
#:
#: El widget *Value Relation* de QGIS **siempre** ordena: por la clave si
#: `OrderByValue` va apagado, y por el valor mostrado si va encendido. No existe
#: «respetar el orden de las filas», que es lo que aquí haría falta. Como las
#: dos cosas son texto, ordenar por la clave dejaba los diámetros en orden
#: alfabético —110, 125, …, 40, 400, 450, 50, 500, 63— que es como salían.
#:
#: La solución es ordenar por el valor y que el valor empiece por el tamaño
#: relleno con ceros («063 mm»), que es lo que hace `capas._etiqueta_ordenable`.
#: El material se queda ordenado por clave: son cuatro entradas y da igual.
CLAVE_Y_VALOR = {
    "material": ("material", "material", False),
    "clase": ("clase", "etiqueta", True),
    "nominal": ("nominal", "etiqueta", True),
}


def _relacion(
    capa_catalogo, clave: str, valor: str, filtro: str, por_valor: bool
) -> QgsEditorWidgetSetup:
    """Un desplegable que lee sus opciones de una tabla del proyecto."""
    return QgsEditorWidgetSetup(
        "ValueRelation",
        {
            "Layer": capa_catalogo.id(),
            "LayerName": capa_catalogo.name(),
            "LayerSource": capa_catalogo.source(),
            "LayerProviderName": "ogr",
            "Key": clave,
            "Value": valor,
            "FilterExpression": filtro,
            "AllowNull": True,
            # ver CLAVE_Y_VALOR: ordenar por el valor es lo único que deja los
            # diámetros de menor a mayor, porque el valor va relleno con ceros
            "OrderByValue": por_valor,
            "UseCompleter": False,
            "AllowMulti": False,
            "NofColumns": 1,
        },
    )


def desplegables_encadenados(capas_catalogo) -> Dict[str, QgsEditorWidgetSetup]:
    """Material, clase y nominal como listas encadenadas del catálogo.

    Devuelve un diccionario vacío si falta alguna de las tres tablas, y entonces
    quien llama se queda con las listas fijas. Es la diferencia entre un
    desplegable que solo ofrece lo que existe —al elegir PE 100 desaparece la
    PN 3.2, que esa resina no tiene— y uno que ofrece las dieciséis clases y
    deja componer una tubería imposible.
    """
    from . import capas as capas_mod

    if not capas_catalogo:
        return {}
    por_campo = {
        "material": capas_catalogo.get(capas_mod.CAPA_CAT_MATERIALES),
        "clase": capas_catalogo.get(capas_mod.CAPA_CAT_CLASES),
        "nominal": capas_catalogo.get(capas_mod.CAPA_CAT_TUBERIAS),
    }
    if any(c is None for c in por_campo.values()):
        return {}
    fuera = {}
    for campo, capa in por_campo.items():
        clave, valor, por_valor = CLAVE_Y_VALOR[campo]
        fuera[campo] = _relacion(
            capa, clave, valor, FILTRO_CATALOGO[campo], por_valor
        )
    return fuera


def expresion_diametro_interno(catalogo) -> str:
    """Expresión de QGIS que saca el diámetro interior de los otros tres campos.

    Se resuelve con un `map()` literal, sin mirar ninguna otra capa. Podría
    hacerse con una tabla de catálogo en el proyecto y un ValueRelation, que es
    lo idiomático y además daría desplegables encadenados; se descartó porque
    depende de que esa tabla esté cargada y de cómo resuelva cada versión de
    QGIS el `@parent` dentro de un valor por omisión, y eso no se puede
    comprobar sin QGIS delante. Un `map()` solo usa funciones del núcleo que
    llevan ahí desde siempre.

    La expresión **no borra nada**: si la terna no está en el catálogo devuelve
    el valor que ya hubiera, de modo que un diámetro escrito a mano —una
    tubería que no es de catálogo— sobrevive a tocar cualquier otro campo.
    """
    if catalogo is None or not catalogo.tuberias:
        return ""
    pares = []
    for t in catalogo.tuberias:
        clave = _clave_tuberia(t.material, t.clase, t.nominal).replace("'", "''")
        pares.append(f"'{clave}',{t.di_mm:g}")
    mapa = "map(" + ",".join(pares) + ")"
    clave = (
        "coalesce(\"material\",'') || '|' || "
        "coalesce(\"clase\",'') || '|' || "
        "coalesce(\"nominal\",'')"
    )
    return f"coalesce(map_get({mapa}, {clave}), \"di_mm\")"


def _diametro_desde_el_catalogo(capa, campos, catalogo) -> List[str]:
    """Deja `di_mm` calculándose solo a partir de material, clase y nominal.

    Va como **valor por omisión que se reevalúa al editar**
    (`QgsDefaultValue(expr, applyOnUpdate=True)`), no como campo de solo
    lectura ni como restricción: así el diámetro se rellena solo al elegir la
    tubería, y sigue pudiendo escribirse a mano cuando no es de catálogo.
    """
    i = campos.indexOf("di_mm")
    if i < 0:
        return []
    expresion = expresion_diametro_interno(catalogo)
    if not expresion:
        return [
            "Sin catálogo de tuberías: el diámetro interior no se rellenará solo "
            "al elegir material, clase y diámetro nominal."
        ]
    try:
        capa.setDefaultValueDefinition(i, QgsDefaultValue(expresion, True))
    except (AttributeError, TypeError) as exc:
        return [
            "Esta versión de QGIS no admite valores por omisión que se "
            f"reevalúen al editar ({type(exc).__name__}): el diámetro interior "
            "habrá que escribirlo a mano."
        ]
    return []


def configurar(
    capa: QgsVectorLayer, cuales: str, catalogo=None, capas_catalogo=None
) -> List[str]:
    """Deja el formulario de la capa legible. Devuelve los avisos que haya."""
    avisos: List[str] = []
    if capa is None:
        return ["No hay capa que configurar."]
    if cuales not in ESQUEMA:
        return [f"No sé configurar el formulario de «{cuales}»."]
    alias, rangos, pestanas = ESQUEMA[cuales]
    campos = capa.fields()

    # --- alias y editores --------------------------------------------------
    for nombre, texto in alias.items():
        i = campos.indexOf(nombre)
        if i >= 0:
            capa.setFieldAlias(i, texto)

    listas: Dict[str, Sequence[Tuple[str, str]]] = {}
    if cuales == "nodos":
        listas["tipo"] = TIPOS_NODO
    elif cuales == "tramos":
        listas["tipo"] = TIPOS_TRAMO
        listas["valvula"] = TIPOS_VALVULA
        listas.update(listas_de_tuberia(catalogo))
    for nombre, pares in listas.items():
        i = campos.indexOf(nombre)
        if i >= 0:
            capa.setEditorWidgetSetup(i, _mapa_valores(pares))

    for nombre, (sufijo, decimales, minimo, maximo) in rangos.items():
        i = campos.indexOf(nombre)
        if i >= 0:
            capa.setEditorWidgetSetup(i, _rango(sufijo, decimales, minimo, maximo))

    # --- desplegables encadenados, si el catálogo está en el proyecto ------
    if cuales == "tramos":
        encadenados = desplegables_encadenados(capas_catalogo)
        for campo, setup in encadenados.items():
            i = campos.indexOf(campo)
            if i >= 0:
                capa.setEditorWidgetSetup(i, setup)
        if not encadenados and capas_catalogo is not None:
            avisos.append(
                "Faltan tablas del catálogo en el proyecto: los desplegables de "
                "tubería se quedan con la lista completa, sin encadenar."
            )

    # --- el diámetro interior sale de material + clase + nominal -----------
    if cuales == "tramos":
        avisos.extend(_diametro_desde_el_catalogo(capa, campos, catalogo))

    i = campos.indexOf("abierto")
    if i >= 0:
        capa.setEditorWidgetSetup(
            i, QgsEditorWidgetSetup("CheckBox", {"CheckedState": "1", "UncheckedState": "0"})
        )
    i = campos.indexOf("notas")
    if i >= 0:
        capa.setEditorWidgetSetup(i, QgsEditorWidgetSetup("TextEdit", {"IsMultiline": True}))
    i = campos.indexOf("curva")
    if i >= 0:
        capa.setEditorWidgetSetup(i, QgsEditorWidgetSetup("TextEdit", {"IsMultiline": True}))

    # --- solo lectura ------------------------------------------------------
    config = capa.editFormConfig()
    for nombre in SOLO_LECTURA.get(cuales, ()):
        i = campos.indexOf(nombre)
        if i >= 0:
            config.setReadOnly(i, True)

    # --- pestañas ----------------------------------------------------------
    layout = _layout_arrastrar()
    if layout is None:
        avisos.append(
            "Esta versión de QGIS no expone la disposición por pestañas: el "
            "formulario queda con alias y desplegables, pero en una sola lista."
        )
        capa.setEditFormConfig(config)
        return avisos

    config.clearTabs()
    usados: set = set()
    creadas = 0
    for pestana in pestanas:
        contenedor = _construir(pestana, None, campos, usados, avisos)
        if contenedor is not None:
            config.addTab(contenedor)
            creadas += 1

    # Cualquier campo que el esquema no contemple va a una pestaña final, para
    # no esconderle datos a nadie. `fid` no: es la clave del GeoPackage.
    sobrantes = [
        f.name()
        for f in campos
        if f.name() not in usados and f.name().lower() not in TECNICOS
    ]
    if sobrantes:
        extra = _construir(
            Contenedor("Otros", campos=sobrantes), None, campos, usados, avisos
        )
        if extra is not None:
            config.addTab(extra)
            creadas += 1

    config.setLayout(layout)
    capa.setEditFormConfig(config)
    if campos.indexOf("id") >= 0:
        capa.setDisplayExpression('"id"')
    capa.triggerRepaint()

    avisos.extend(_comprobar(capa, layout, creadas))
    return avisos


def _comprobar(capa: QgsVectorLayer, layout, esperadas: int) -> List[str]:
    """Relee el formulario y avisa si no quedó como se pidió."""
    avisos: List[str] = []
    try:
        actual = capa.editFormConfig()
    except Exception as exc:  # noqa: BLE001
        return [f"No se pudo releer el formulario ({type(exc).__name__})."]
    if actual.layout() != layout:
        return [
            "QGIS no aceptó la disposición por pestañas; el formulario queda en "
            "una sola lista, con los alias y los desplegables aplicados."
        ]
    tabs = list(actual.tabs() or [])
    if len(tabs) != esperadas:
        avisos.append(
            f"Se pidieron {esperadas} pestañas y quedaron {len(tabs)}: revise el "
            "formulario en Propiedades de la capa."
        )
    objetivo = _tipo_contenedor("Tab")
    if objetivo is not None:
        apiladas = [
            t.name()
            for t in tabs
            if getattr(t, "type", None) is not None and t.type() != objetivo
        ]
        if apiladas:
            avisos.append(
                "Estas secciones quedaron como grupo en vez de pestaña: "
                + ", ".join(apiladas)
            )
    return avisos


def configurar_todas(
    capa_nodos, capa_tramos, capa_sectores=None, catalogo=None, capas_catalogo=None
) -> List[str]:
    avisos: List[str] = []
    for capa, cuales in (
        (capa_nodos, "nodos"),
        (capa_tramos, "tramos"),
        (capa_sectores, "sectores"),
    ):
        if capa is None:
            continue
        try:
            avisos.extend(configurar(capa, cuales, catalogo, capas_catalogo))
        except Exception as exc:  # noqa: BLE001 - un formulario nunca bloquea
            avisos.append(
                f"No se pudo configurar el formulario de «{capa.name()}» "
                f"({type(exc).__name__}: {exc})."
            )
    return avisos
