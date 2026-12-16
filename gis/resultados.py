"""Volcado de resultados a las capas y simbología temática."""

from __future__ import annotations

from ..core.registro import silenciado

import os
from dataclasses import dataclass
from typing import Dict, List, Tuple

from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsGraduatedSymbolRenderer,
    QgsRendererRange,
    QgsSymbol,
    QgsVectorLayer,
)

from ..compat import buscar_enum, tipo_geometria
from ..core.etiquetas import EXPR_GIRO_FLECHA
from . import etiquetas as et_mod

GEOM_LINEA = tipo_geometria("Line")

#: La flecha del sentido: el verde azulado del modelo que pidió el usuario, y
#: 3 mm. Tiene que verse encima de una línea de color sin taparla, y por debajo
#: de 2.5 mm la muesca de la cola deja de distinguirse y el dardo parece un
#: triángulo. El contorno oscuro que le pone `_marcador_svg` es lo que lo separa
#: del fondo cuando cae sobre la copa de una palma, que es del mismo verde.
COLOR_FLECHA = "#2E9E96"
TAMANO_FLECHA_MM = 3.0

from ..core import emisores as emisores_mod
from ..core.red import Red
from .deshacer import EscrituraResultados, escritura


def _igual(a, b) -> bool:
    """Mismo valor, contando NULL de QGIS como None y 1.0 como 1."""
    def limpio(v):
        if v is None:
            return None
        try:
            if v.isNull():
                return None
        except AttributeError:
            pass
        return v

    a, b = limpio(a), limpio(b)
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(a)))
    return a == b


def _sin_repetidos(f, valores: Dict[int, object]) -> Dict[int, object]:
    """Solo los campos que cambian: reescribir lo mismo también cuesta."""
    try:
        atributos = f.attributes()
    except AttributeError:
        return valores
    return {
        i: v for i, v in valores.items()
        if i >= 0 and not (i < len(atributos) and _igual(atributos[i], v))
    }


def volcar_resultados(
    capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer, red: Red
) -> Tuple[int, int]:
    """Escribe presiones, caudales y velocidades calculados en los atributos.

    Los resultados van por `EscrituraResultados` (al proveedor, de una vez);
    el diámetro elegido, que es una decisión de diseño, por el búfer de
    edición, para que Ctrl+Z deshaga un predimensionado. En los dos casos solo
    se escribe lo que cambia.
    """
    fn = capa_nodos.fields()
    i_pres, i_carga, i_qe = (
        fn.indexOf("presion"),
        fn.indexOf("carga"),
        fn.indexOf("q_emit_lh"),
    )
    # campos de la 0.22: un proyecto anterior no los tiene y se saltan
    i_pct, i_est = fn.indexOf("q_pct"), fn.indexOf("estado_em")
    cambios_n: Dict[int, Dict[int, object]] = {}
    for f in _sin_geometria(capa_nodos):
        n = red.nodos.get(str(f["id"] or ""))
        if n is None:
            continue
        d = {
            i_pres: round(n.presion, 3) if n.presion is not None else None,
            i_carga: round(n.carga, 3) if n.carga is not None else None,
            i_qe: round(n.caudal_emitido_lh, 3) if n.caudal_emitido_m3s is not None else None,
        }
        if i_pct >= 0:
            pct = emisores_mod.pct_nominal(n)
            d[i_pct] = round(pct, 1) if pct is not None else None
        if i_est >= 0:
            d[i_est] = emisores_mod.estado(n)
        d = _sin_repetidos(f, d)
        if d:
            cambios_n[f.id()] = d

    ft = capa_tramos.fields()
    i_q, i_v, i_hf, i_j = (
        ft.indexOf("q_ls"),
        ft.indexOf("v_ms"),
        ft.indexOf("hf_m"),
        ft.indexOf("j_mkm"),
    )
    i_hfc, i_hfl = ft.indexOf("hf_c_m"), ft.indexOf("hf_l_m")
    i_di, i_mat, i_cla, i_nom, i_c, i_rug, i_cos = (
        ft.indexOf("di_mm"),
        ft.indexOf("material"),
        ft.indexOf("clase"),
        ft.indexOf("nominal"),
        ft.indexOf("c_hw"),
        ft.indexOf("rug_mm"),
        ft.indexOf("costo_m"),
    )
    cambios_t: Dict[int, Dict[int, object]] = {}
    diametros_t: Dict[int, Dict[int, object]] = {}
    for f in _sin_geometria(capa_tramos):
        t = red.tramos.get(str(f["id"] or ""))
        if t is None:
            continue
        d: Dict[int, object] = {
            i_q: round(t.caudal_ls, 4) if t.caudal_m3s is not None else None,
            i_v: round(t.velocidad, 3) if t.velocidad is not None else None,
            i_hf: round(t.hf, 4) if t.hf is not None else None,
            i_j: round(t.grad_hidraulico, 3) if t.grad_hidraulico is not None else None,
        }
        # los campos del desglose pueden no existir: un proyecto anterior a la
        # 0.9.0 no los tiene y aquí no toca inventarle columnas a su GeoPackage
        if i_hfc >= 0:
            d[i_hfc] = round(t.hf_continua, 4) if t.hf_continua is not None else None
        if i_hfl >= 0:
            d[i_hfl] = round(t.hf_local_m, 4) if t.hf_local_m is not None else None
        d = _sin_repetidos(f, d)
        if d:
            cambios_t[f.id()] = d
        if t.tuberia is not None:
            tub = _sin_repetidos(f, {
                i_di: round(t.tuberia.di_mm, 2),
                i_mat: t.tuberia.material,
                i_cla: t.tuberia.clase,
                i_nom: t.tuberia.nominal,
                i_c: t.tuberia.c_hw,
                i_rug: t.tuberia.rug_mm,
                i_cos: t.tuberia.costo,
            })
            if tub:
                diametros_t[f.id()] = tub

    if cambios_n:
        EscrituraResultados(capa_nodos).changeAttributeValues(cambios_n)
    if diametros_t:
        escritura(capa_tramos).changeAttributeValues(diametros_t)
    if cambios_t:
        EscrituraResultados(capa_tramos).changeAttributeValues(cambios_t)
    for capa in (capa_nodos, capa_tramos):
        try:
            capa.triggerRepaint()
        except (AttributeError, RuntimeError):
            pass
    return len(cambios_n), len(cambios_t) + len(set(diametros_t) - set(cambios_t))


def escribir_tuberias(capa_tramos: QgsVectorLayer, tuberias: Dict[str, object]) -> int:
    """Pone otra tubería a los tramos dados, por el búfer de edición (Ctrl+Z).

    `tuberias` es {id del tramo: Tuberia}. Devuelve cuántos tramos cambiaron.
    """
    if not tuberias:
        return 0
    ft = capa_tramos.fields()
    indices = {nombre: ft.indexOf(nombre) for nombre in
               ("di_mm", "material", "clase", "nominal", "c_hw", "rug_mm", "costo_m")}
    cambios: Dict[int, Dict[int, object]] = {}
    for f in _sin_geometria(capa_tramos):
        tub = tuberias.get(str(f["id"] or ""))
        if tub is None:
            continue
        valores = {
            indices["di_mm"]: round(tub.di_mm, 2),
            indices["material"]: tub.material,
            indices["clase"]: tub.clase,
            indices["nominal"]: tub.nominal,
            indices["c_hw"]: tub.c_hw,
            indices["rug_mm"]: tub.rug_mm,
            indices["costo_m"]: tub.costo,
        }
        valores = _sin_repetidos(f, {i: v for i, v in valores.items() if i >= 0})
        if valores:
            cambios[f.id()] = valores
    if cambios:
        escritura(capa_tramos).changeAttributeValues(cambios)
        try:
            capa_tramos.triggerRepaint()
        except (AttributeError, RuntimeError):
            pass
    return len(cambios)


def _sin_geometria(capa):
    """Los elementos sin su geometría: aquí solo hacen falta los atributos."""
    try:
        from qgis.core import QgsFeatureRequest

        from ..compat import buscar_enum

        bandera = buscar_enum(QgsFeatureRequest, "NoGeometry")
        if bandera is None:
            from qgis.core import Qgis

            bandera = Qgis.FeatureRequestFlag.NoGeometry
        peticion = QgsFeatureRequest()
        peticion.setFlags(bandera)
        return capa.getFeatures(peticion)
    except Exception:  # noqa: BLE001
        return capa.getFeatures()


def leer_resultados(capa_nodos: QgsVectorLayer, capa_tramos: QgsVectorLayer, red: Red) -> int:
    """El camino de vuelta: los resultados de las capas a un modelo recién leído.

    `construir_red` lee el **modelo** —cotas, diámetros, emisores— y no los
    resultados, que son de otra naturaleza: los escribe el cálculo. Eso deja a
    cualquier herramienta que reconstruya la red desde las capas con un modelo
    sin presiones, aunque el cálculo se acabe de hacer y las presiones estén
    guardadas en el GeoPackage. Le pasaba al perfil longitudinal, que decía «la
    red todavía no tiene resultados» después de calcular con EPANET.

    Se leen de la capa y no de la red que quedó en memoria a propósito: así el
    perfil también funciona al abrir mañana el proyecto, sin recalcular.

    Devuelve cuántos nodos traían resultado.
    """
    fn = capa_nodos.fields()
    i_pres, i_carga, i_qe = (
        fn.indexOf("presion"),
        fn.indexOf("carga"),
        fn.indexOf("q_emit_lh"),
    )

    def _num(f, idx):
        """El valor del campo como número, o None si no hay nada que leer.

        Un solo `try` a propósito: el NULL de QGIS, la cadena vacía y el None
        de Python fallan todos en `float()`, y añadir comprobaciones previas
        para cada uno sería código que no cambia el resultado —lo comprobé
        quitándolo—. Lo que sí importa es que el vacío se quede en None y no
        se convierta en 0.0: cero metros de presión es un resultado.
        """
        if idx < 0:
            return None
        try:
            return float(f[idx])
        except (KeyError, IndexError, TypeError, ValueError):
            return None

    con_resultado = 0
    for f in capa_nodos.getFeatures():
        n = red.nodos.get(str(f["id"] or ""))
        if n is None:
            continue
        presion, carga = _num(f, i_pres), _num(f, i_carga)
        q_lh = _num(f, i_qe)
        if presion is None and carga is None:
            continue
        n.presion, n.carga = presion, carga
        if q_lh is not None:
            n.caudal_emitido_m3s = q_lh / 3_600_000.0
        con_resultado += 1

    ft = capa_tramos.fields()
    i_q, i_v, i_hf, i_j = (
        ft.indexOf("q_ls"),
        ft.indexOf("v_ms"),
        ft.indexOf("hf_m"),
        ft.indexOf("j_mkm"),
    )
    i_hfc, i_hfl = ft.indexOf("hf_c_m"), ft.indexOf("hf_l_m")
    for f in capa_tramos.getFeatures():
        t = red.tramos.get(str(f["id"] or ""))
        if t is None:
            continue
        q_ls = _num(f, i_q)
        if q_ls is not None:
            t.caudal_m3s = q_ls / 1000.0
        for atributo, idx in (
            ("velocidad", i_v),
            ("hf", i_hf),
            ("grad_hidraulico", i_j),
            ("hf_continua", i_hfc),
            ("hf_local_m", i_hfl),
        ):
            valor = _num(f, idx)
            if valor is not None:
                setattr(t, atributo, valor)
    return con_resultado


# ---------------------------------------------------------------------------
# Simbología
# ---------------------------------------------------------------------------

_RAMPAS = {
    # rojo (malo) -> verde (bien)
    "presion": [
        (-1e9, 0.0, "#7f1d1d", "negativa"),
        (0.0, 5.0, "#dc2626", "0 - 5 m"),
        (5.0, 10.0, "#f59e0b", "5 - 10 m"),
        (10.0, 20.0, "#84cc16", "10 - 20 m"),
        (20.0, 35.0, "#16a34a", "20 - 35 m"),
        (35.0, 1e9, "#1d4ed8", "> 35 m"),
    ],
    "v_ms": [
        (0.0, 0.30, "#93c5fd", "< 0.3 (sedimentación)"),
        (0.30, 1.00, "#16a34a", "0.3 - 1.0"),
        (1.00, 1.50, "#84cc16", "1.0 - 1.5"),
        (1.50, 2.00, "#f59e0b", "1.5 - 2.0"),
        (2.00, 1e9, "#dc2626", "> 2.0 (excesiva)"),
    ],
    # gradiente hidráulico: dónde se está yendo la presión. Los tramos con más
    # de 20 m/km son los primeros candidatos a subir de diámetro
    "j_mkm": [
        (0.0, 2.0, "#dbeafe", "< 2"),
        (2.0, 5.0, "#93c5fd", "2 - 5"),
        (5.0, 10.0, "#16a34a", "5 - 10"),
        (10.0, 20.0, "#f59e0b", "10 - 20"),
        (20.0, 1e9, "#dc2626", "> 20 (se pierde mucha carga)"),
    ],
}


def _renderer_graduado(capa: QgsVectorLayer, campo: str, rangos) -> QgsGraduatedSymbolRenderer:
    lista: List[QgsRendererRange] = []
    for lo, hi, color, etiqueta in rangos:
        simbolo = QgsSymbol.defaultSymbol(capa.geometryType())
        simbolo.setColor(QColor(color))
        if capa.geometryType() == GEOM_LINEA:
            simbolo.setWidth(1.0)
        else:
            simbolo.setSize(2.2)
        lista.append(QgsRendererRange(lo, hi, simbolo, etiqueta))
    renderer = QgsGraduatedSymbolRenderer(campo, lista)
    modo = buscar_enum(QgsGraduatedSymbolRenderer, "Custom")
    if modo is not None:
        renderer.setMode(modo)
    return renderer


DIR_SIMBOLOS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "simbolos"
)


def ruta_simbolo(nombre: str) -> str:
    """Ruta del SVG del símbolo, o cadena vacía si no está."""
    if not nombre:
        return ""
    ruta = os.path.join(DIR_SIMBOLOS, f"{nombre}.svg")
    return ruta if os.path.exists(ruta) else ""


@dataclass(frozen=True)
class SimboloNodo:
    """Cómo se pinta un tipo de nodo en el mapa.

    Lleva dos dibujos: el SVG, que es el que se ve, y una **forma simple de
    respaldo** por si el archivo no está —una instalación a medias, un zip sin
    la carpeta de recursos—. La simbología nunca puede impedir trabajar, así que
    si falta el SVG se cae al triángulo o al cuadrado de siempre en vez de
    dejar la capa sin renderizador.
    """

    svg: str
    forma: str
    color: str
    tam: float
    etiqueta: str


# Cada tipo de nodo con su símbolo. En una red de miles de puntos, el origen del
# agua y la succión de la bomba tienen que verse sin abrir la tabla de
# atributos, y sobre una ortofoto lo único que separa la figura del suelo es un
# contorno negro y grueso: de ahí los SVG de `resources/simbolos`.
#
# Las siluetas siguen el convenio de QGISRED: tanque = recipiente abierto,
# reservorio = triángulo invertido. EPANET dibuja el reservorio como un
# rectángulo con una raya y el tanque como un cilindro sobre pie; son los mismos
# elementos con otro dibujo, y la leyenda los nombra igual que EPANET para que
# no haya duda al revisar el proyecto.
SIMBOLOS_NODO = {
    "reservorio": SimboloNodo(
        "reservorio", "triangle", "#1d4ed8", 5.0, "Reservorio (Reservoir)"
    ),
    "fuente": SimboloNodo("reservorio", "triangle", "#1d4ed8", 5.0, "Fuente"),
    "tanque": SimboloNodo("tanque", "square", "#0e7490", 5.0, "Tanque (Tank)"),
    "bombeo": SimboloNodo("bombeo", "pentagon", "#0b3d91", 5.0, "Bombeo (succión)"),
    "hidrante": SimboloNodo("hidrante", "square", "#7c3aed", 3.4, "Hidrante"),
    "valvula": SimboloNodo("valvula", "diamond", "#d97706", 3.4, "Válvula (nodo)"),
    "emisor": SimboloNodo("", "circle", "#16a34a", 1.8, "Emisor"),
    "union": SimboloNodo("", "circle", "#94a3b8", 1.4, "Unión (Junction)"),
}

#: Los que conservan su icono aunque la capa esté pintada por presión: si se
#: pintaran como un nodo más, el origen del agua se perdería entre los emisores
#: justo cuando hay que localizarlo.
TIPOS_ESPECIALES = ("reservorio", "fuente", "tanque", "bombeo", "hidrante", "valvula")

COLOR_BOMBA = "#be1ebe"
COLOR_VALVULA = "#b45309"

#: Ancho de línea proporcional al diámetro interior.
#:
#: El diámetro va dividido entre 3 a propósito. Con el diámetro en bruto, el
#: dominio 10..300 mm dejaba las líneas demasiado gruesas sobre la ortofoto y,
#: peor, TODA tubería de más de 300 mm salía con el mismo grosor máximo: en un
#: catálogo que llega a 475 mm interiores, los diámetros grandes dejaban de
#: distinguirse justo en la matriz, que es donde importa. Dividiendo entre 3 el
#: dominio cubre hasta 900 mm y el plano se lee.
#:
#: El `coalesce` es la red de seguridad: un tramo sin diámetro (una válvula, o
#: una tubería recién dibujada) daría NULL y en QGIS una propiedad definida por
#: datos que devuelve NULL pinta la línea con grosor cero, es decir invisible.
EXPR_ANCHO_DIAMETRO = 'coalesce(scale_linear("di_mm"/3, 10, 300, 0.3, 3.0), 0.5)'

#: Ancho de línea proporcional al caudal, referido al mayor de la red.
EXPR_ANCHO_CAUDAL = (
    'coalesce(scale_linear(abs("q_ls"), 0, '
    'coalesce(maximum(abs("q_ls")), 1), 0.3, 3.4), 0.4)'
)


def _marcador_de(simbolo: SimboloNodo):
    """El marcador de un tipo de nodo: el SVG si está, si no la forma simple."""
    ruta = ruta_simbolo(simbolo.svg)
    if ruta:
        marcador = _marcador_svg(ruta, simbolo.tam, simbolo.color)
        if marcador is not None:
            return marcador
    return _marcador(simbolo.forma, simbolo.color, simbolo.tam)


def _marcador_svg(ruta: str, tamano: float, relleno: str):
    """`QgsSvgMarkerSymbolLayer` con el relleno y el contorno del plugin.

    Los SVG llevan `param(fill)` y `param(outline)`, que es como QGIS deja que
    se recoloree un símbolo sin duplicar el archivo.
    """
    try:
        from qgis.core import QgsMarkerSymbol, QgsSvgMarkerSymbolLayer

        capa = QgsSvgMarkerSymbolLayer(ruta)
        capa.setSize(tamano)
        capa.setFillColor(QColor(relleno))
        capa.setStrokeColor(QColor("#111827"))
        capa.setStrokeWidth(0.28)
        simbolo = QgsMarkerSymbol()
        simbolo.changeSymbolLayer(0, capa)
        return simbolo
    except Exception:  # noqa: BLE001 - sin SVG se usa la forma simple
        silenciado()
        return None


def _marcador(forma: str, color: str, tamano: float):
    from qgis.core import QgsMarkerSymbol

    return QgsMarkerSymbol.createSimple(
        {
            "name": forma,
            "color": color,
            "size": str(tamano),
            "outline_color": "#1f2937",
            "outline_width": "0.2",
        }
    )


#: pasada en que se pintan los marcadores de bombas y válvulas (las líneas, en la 0)
NIVEL_MARCADORES = 1


def _linea_con_simbolo(color: str, ancho: float, svg: str, tamano: float):
    """Línea con el símbolo del elemento en su punto medio.

    Una bomba y una válvula son tramos muy cortos —dos nodos casi pegados— y
    pintarlas solo como una línea de otro color las hace invisibles a la escala
    a la que se revisa una red. El marcador central es lo que las señala, y es
    además lo que dibuja EPANET.
    """
    from qgis.core import QgsLineSymbol

    base = _linea(color, ancho)
    ruta = ruta_simbolo(svg)
    if not ruta:
        return base
    try:
        marcador = _marcador_svg(ruta, tamano, color)
        if marcador is None:
            return base
        from . import escala_simbolos

        escala_simbolos.segun_zoom(marcador)
        capa = _capa_marcador_central(marcador)
        if capa is None:
            return base
        simbolo = QgsLineSymbol()
        simbolo.changeSymbolLayer(0, base.symbolLayer(0).clone())
        simbolo.appendSymbolLayer(capa)
        # niveles de símbolos (0.120.6): el marcador de la bomba o la válvula se
        # pinta en una pasada posterior a todas las líneas, así ninguna tubería
        # que se dibuje después lo tapa. Antes había que ponerlo a mano en
        # Simbología ▸ Niveles de símbolos.
        try:
            simbolo.symbolLayer(0).setRenderingPass(0)
            simbolo.symbolLayer(1).setRenderingPass(NIVEL_MARCADORES)
        except (AttributeError, TypeError):
            pass
        return simbolo
    except Exception:  # noqa: BLE001 - sin marcador, la línea de color basta
        return base


def _capa_marcador_central(marcador, rotar: bool = False):
    """Un marcador solo, en el punto medio del tramo. Es como lo dibuja EPANET.

    `rotar` hace que el marcador siga la dirección de la línea, que es lo que
    convierte un triángulo en una flecha de sentido.
    """
    from qgis.core import QgsMarkerLineSymbolLayer

    capa = QgsMarkerLineSymbolLayer()
    capa.setSubSymbol(marcador)
    centro = et_mod.colocacion_de_marcador()
    if centro is not None:
        # en QGIS 3.24+ es setPlacements (una máscara); antes, setPlacement
        for metodo in ("setPlacements", "setPlacement"):
            poner = getattr(capa, metodo, None)
            if poner is not None:
                try:
                    poner(centro)
                    break
                except (TypeError, ValueError):
                    continue
    if rotar:
        for metodo in ("setRotateSymbols", "setRotateMarker"):
            girar = getattr(capa, metodo, None)
            if girar is not None:
                try:
                    girar(True)
                    break
                except (TypeError, ValueError):
                    continue
    return capa


def estilo_flechas(capa_tramos: QgsVectorLayer) -> None:
    """Solo la flecha del sentido del flujo, como el «Flow arrow» de EPANET.

    La capa no pinta línea: va encima de la que se esté mirando —presión,
    velocidad, caudal— y solo añade la punta de flecha en el medio de cada tramo.
    Así el sentido se ve sin cambiar de vista y sin repetir la simbología.

    La flecha gira con la línea, y cuando el caudal sale NEGATIVO se le suman
    180°: un caudal negativo significa que el agua va al revés de como se dibujó
    el tramo, y es justo el caso en el que leer el signo en la tabla se presta a
    equivocarse. El giro va por propiedad definida por datos, de modo que se
    recalcula en cada cálculo sin volver a tocar el estilo.
    """
    from qgis.core import QgsLineSymbol, QgsProperty, QgsSingleSymbolRenderer

    marcador = _marcador_de_flecha()
    propiedad = et_mod.propiedad_de_angulo()
    if propiedad is not None:
        try:
            marcador.symbolLayer(0).setDataDefinedProperty(
                propiedad, QgsProperty.fromExpression(EXPR_GIRO_FLECHA)
            )
        except (AttributeError, TypeError):
            pass

    simbolo = QgsLineSymbol([_capa_marcador_central(marcador, True)])
    capa_tramos.setRenderer(QgsSingleSymbolRenderer(simbolo))
    capa_tramos.triggerRepaint()


def _marcador_de_flecha():
    """El dardo del sentido: el SVG propio y, si faltara, la punta de fábrica.

    El dardo lleva la cola entrante —dos barbas y una muesca hacia el centro—
    porque esa muesca es lo que hace que la figura se lea como un sentido y no
    como un triángulo suelto. Se dibuja apuntando arriba en `gen_simbolos.py`,
    que es lo que QGIS toma como ángulo cero.
    """
    from qgis.core import QgsMarkerSymbol, QgsSimpleMarkerSymbolLayer

    ruta = ruta_simbolo("flecha")
    if ruta:
        simbolo = _marcador_svg(ruta, TAMANO_FLECHA_MM, COLOR_FLECHA)
        if simbolo is not None:
            return simbolo

    marcador = QgsSimpleMarkerSymbolLayer()
    forma = et_mod.forma_de_flecha()
    if forma is not None:
        marcador.setShape(forma)
    marcador.setSize(TAMANO_FLECHA_MM)
    marcador.setColor(QColor(COLOR_FLECHA))
    try:
        marcador.setStrokeColor(QColor(COLOR_FLECHA))
    except (AttributeError, TypeError):
        pass
    return QgsMarkerSymbol([marcador])


def _regla_bomba():
    return _regla(
        _linea_con_simbolo(COLOR_BOMBA, 1.0, "bomba", 4.2),
        "\"tipo\" = 'bomba'",
        "Bomba (Pump)",
    )


def _regla_valvula():
    return _regla(
        _linea_con_simbolo(COLOR_VALVULA, 1.0, "valvula", 4.2),
        "\"tipo\" = 'valvula'",
        "Válvula (Valve)",
    )


def _linea(color: str, ancho: float, estilo: str = "solid"):
    from qgis.core import QgsLineSymbol

    return QgsLineSymbol.createSimple(
        {"color": color, "width": str(ancho), "line_style": estilo}
    )


def _regla(simbolo, filtro: str, etiqueta: str):
    from qgis.core import QgsRuleBasedRenderer

    return QgsRuleBasedRenderer.Rule(simbolo, 0, 0, filtro, etiqueta)


def _lista_sql(valores) -> str:
    return ", ".join(f"'{v}'" for v in valores)


def estilo_tipos_nodo(capa_nodos: QgsVectorLayer) -> None:
    """Un icono por tipo de nodo. Es lo que se ve mientras se dibuja."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory

    try:
        categorias = [
            QgsRendererCategory(tipo, _marcador_de(s), s.etiqueta)
            for tipo, s in SIMBOLOS_NODO.items()
        ]
        categorias.append(
            QgsRendererCategory("", _marcador("circle", "#94a3b8", 1.4), "otros")
        )
        capa_nodos.setRenderer(QgsCategorizedSymbolRenderer("tipo", categorias))
        capa_nodos.triggerRepaint()
    except Exception:  # noqa: BLE001 - la simbología nunca bloquea el trabajo
        silenciado()
        pass


def estilo_presiones(capa_nodos: QgsVectorLayer) -> None:
    """Presión por colores, pero la fuente y el bombeo conservan su icono.

    Con un graduado puro, el reservorio y la succión de la bomba se pintaban
    como un nodo más y se perdían entre los emisores justo cuando hay que
    localizarlos.
    """
    from qgis.core import QgsRuleBasedRenderer

    try:
        raiz = QgsRuleBasedRenderer.Rule(None)
        for tipo in TIPOS_ESPECIALES:
            simbolo = SIMBOLOS_NODO[tipo]
            raiz.appendChild(
                _regla(
                    _marcador_de(simbolo),
                    f"\"tipo\" = '{tipo}'",
                    simbolo.etiqueta,
                )
            )
        resto = f"\"tipo\" NOT IN ({_lista_sql(TIPOS_ESPECIALES)}) OR \"tipo\" IS NULL"
        for lo, hi, color, etiqueta in _RAMPAS["presion"]:
            filtro = f'({resto}) AND "presion" >= {lo} AND "presion" < {hi}'
            raiz.appendChild(_regla(_marcador("circle", color, 2.2), filtro, etiqueta))
        capa_nodos.setRenderer(QgsRuleBasedRenderer(raiz))
        capa_nodos.triggerRepaint()
    except Exception:  # noqa: BLE001
        capa_nodos.setRenderer(
            _renderer_graduado(capa_nodos, "presion", _RAMPAS["presion"])
        )
        capa_nodos.triggerRepaint()


def estilo_velocidades(capa_tramos: QgsVectorLayer) -> None:
    """Velocidad por colores, con la bomba aparte: ahí no hay velocidad."""
    from qgis.core import QgsRuleBasedRenderer

    try:
        raiz = QgsRuleBasedRenderer.Rule(None)
        raiz.appendChild(_regla_bomba())
        raiz.appendChild(_regla_valvula())
        for lo, hi, color, etiqueta in _RAMPAS["v_ms"]:
            filtro = f"\"tipo\" <> 'bomba' AND \"v_ms\" >= {lo} AND \"v_ms\" < {hi}"
            raiz.appendChild(_regla(_linea(color, 1.0), filtro, etiqueta))
        capa_tramos.setRenderer(QgsRuleBasedRenderer(raiz))
        capa_tramos.triggerRepaint()
    except Exception:  # noqa: BLE001
        capa_tramos.setRenderer(_renderer_graduado(capa_tramos, "v_ms", _RAMPAS["v_ms"]))
        capa_tramos.triggerRepaint()


def estilo_diametros(capa_tramos: QgsVectorLayer) -> None:
    """Ancho de línea proporcional al diámetro, con la bomba destacada."""
    from qgis.core import (
        QgsProperty,
        QgsRuleBasedRenderer,
        QgsSingleSymbolRenderer,
        QgsSymbolLayer,
    )

    simbolo = QgsSymbol.defaultSymbol(capa_tramos.geometryType())
    propiedad = buscar_enum(QgsSymbolLayer, "PropertyStrokeWidth")
    if propiedad is None:          # QGIS 4: Qgis.Property.StrokeWidth
        from qgis.core import Qgis

        propiedad = Qgis.Property.StrokeWidth
    simbolo.symbolLayer(0).setDataDefinedProperty(
        propiedad,
        QgsProperty.fromExpression(EXPR_ANCHO_DIAMETRO),
    )
    simbolo.setColor(QColor("#1e40af"))
    try:
        raiz = QgsRuleBasedRenderer.Rule(None)
        raiz.appendChild(_regla_bomba())
        raiz.appendChild(_regla_valvula())
        resto = _regla(simbolo, "", "Tubería (ancho ∝ diámetro)")
        resto.setIsElse(True)
        raiz.appendChild(resto)
        capa_tramos.setRenderer(QgsRuleBasedRenderer(raiz))
    except Exception:  # noqa: BLE001
        capa_tramos.setRenderer(QgsSingleSymbolRenderer(simbolo))
    capa_tramos.triggerRepaint()


def estilo_gradientes(capa_tramos: QgsVectorLayer) -> None:
    """Pérdida de carga unitaria por colores, con la bomba aparte."""
    from qgis.core import QgsRuleBasedRenderer

    try:
        raiz = QgsRuleBasedRenderer.Rule(None)
        raiz.appendChild(_regla_bomba())
        raiz.appendChild(_regla_valvula())
        for lo, hi, color, etiqueta in _RAMPAS["j_mkm"]:
            filtro = f"\"tipo\" <> 'bomba' AND \"j_mkm\" >= {lo} AND \"j_mkm\" < {hi}"
            raiz.appendChild(_regla(_linea(color, 1.1), filtro, f"{etiqueta} m/km"))
        capa_tramos.setRenderer(QgsRuleBasedRenderer(raiz))
        capa_tramos.triggerRepaint()
    except Exception:  # noqa: BLE001
        capa_tramos.setRenderer(
            _renderer_graduado(capa_tramos, "j_mkm", _RAMPAS["j_mkm"])
        )
        capa_tramos.triggerRepaint()


def estilo_caudales(capa_tramos: QgsVectorLayer) -> None:
    """Ancho de línea proporcional al caudal: se ve el reparto de un vistazo.

    Es la vista que enseña si el agua va por donde se pensaba. Un ramal que
    debería llevar la mitad del caudal y sale fino delata un diámetro mal puesto
    o un tramo con el sentido invertido.
    """
    from qgis.core import (
        QgsProperty,
        QgsRuleBasedRenderer,
        QgsSingleSymbolRenderer,
        QgsSymbolLayer,
    )

    simbolo = QgsSymbol.defaultSymbol(capa_tramos.geometryType())
    propiedad = buscar_enum(QgsSymbolLayer, "PropertyStrokeWidth")
    if propiedad is None:
        from qgis.core import Qgis

        propiedad = Qgis.Property.StrokeWidth
    simbolo.symbolLayer(0).setDataDefinedProperty(
        propiedad,
        QgsProperty.fromExpression(EXPR_ANCHO_CAUDAL),
    )
    simbolo.setColor(QColor("#0e7490"))
    try:
        raiz = QgsRuleBasedRenderer.Rule(None)
        raiz.appendChild(_regla_bomba())
        raiz.appendChild(_regla_valvula())
        resto = _regla(simbolo, "", "Caudal (ancho ∝ L/s)")
        resto.setIsElse(True)
        raiz.appendChild(resto)
        capa_tramos.setRenderer(QgsRuleBasedRenderer(raiz))
    except Exception:  # noqa: BLE001
        capa_tramos.setRenderer(QgsSingleSymbolRenderer(simbolo))
    capa_tramos.triggerRepaint()


#: (estado, forma, color, tamaño, leyenda). Lo que está bien va pequeño y en
#: verde: lo que se tiene que ver de lejos es lo que está fuera de la banda.
ESTILO_ESTADO_EMISOR = (
    (emisores_mod.BAJO, "cross2", "#b91c1c", 3.6, "Bajo su presión mínima"),
    (emisores_mod.SOBRE, "triangle", "#d97706", 3.4, "Sobre su presión máxima"),
    (emisores_mod.EN_RANGO, "circle", "#16a34a", 1.6, "Dentro de su banda"),
)


def estilo_estado_emisores(capa_nodos: QgsVectorLayer) -> None:
    """Cada emisor según trabaje dentro o fuera de su banda de presión.

    La capa va filtrada a los emisores. Si no hay rojos ni naranjas, la
    subunidad trabaja entera dentro de su banda, que es la respuesta que se
    busca al mirarla.
    """
    from qgis.core import QgsRuleBasedRenderer

    raiz = QgsRuleBasedRenderer.Rule(None)
    for estado, forma, color, tamano, leyenda in ESTILO_ESTADO_EMISOR:
        simbolo = _marcador(forma, color, tamano)
        if forma == "cross2":
            try:
                simbolo.symbolLayer(0).setStrokeWidth(0.8)
            except (AttributeError, RuntimeError):
                pass
        raiz.appendChild(_regla(simbolo, f"\"estado_em\" = '{estado}'", leyenda))
    capa_nodos.setRenderer(QgsRuleBasedRenderer(raiz))
    capa_nodos.triggerRepaint()


def estilo_sectores(capa: QgsVectorLayer) -> None:
    """Relleno transparente y borde grueso: la subunidad no debe tapar la red."""
    from qgis.core import QgsFillSymbol, QgsSingleSymbolRenderer

    try:
        simbolo = QgsFillSymbol.createSimple(
            {
                "color": "0,0,0,0",
                "outline_color": "#15803d",
                "outline_width": "0.8",
                "outline_style": "dash",
            }
        )
    except Exception:  # noqa: BLE001 - simbología es cosmética, nunca bloquea
        silenciado()
        return
    capa.setRenderer(QgsSingleSymbolRenderer(simbolo))
    try:
        capa.setLabelsEnabled(False)
    except AttributeError:
        pass
    capa.triggerRepaint()


def _relleno(capa, propiedades: dict, etiqueta: str = "") -> None:
    """Simbología simple y, si se pide, una etiqueta con el nombre."""
    from qgis.core import QgsFillSymbol, QgsSingleSymbolRenderer

    try:
        simbolo = QgsFillSymbol.createSimple(propiedades)
        capa.setRenderer(QgsSingleSymbolRenderer(simbolo))
    except Exception:  # noqa: BLE001 - simbología es cosmética, nunca bloquea
        silenciado()
        return
    if etiqueta:
        try:
            from qgis.core import QgsVectorLayerSimpleLabeling

            from . import etiquetas as etq

            cfg = etq.ajustes(etiqueta, tamano=10.0)
            capa.setLabeling(QgsVectorLayerSimpleLabeling(cfg))
            capa.setLabelsEnabled(True)
        except Exception:  # noqa: BLE001
            silenciado()
            pass
    capa.triggerRepaint()


def estilo_lotes(capa: QgsVectorLayer) -> None:
    """Un relleno muy suave, el contorno marcado y el nombre del fundo encima."""
    _relleno(capa, {"color": "250,204,21,35", "outline_color": "#a16207",
                    "outline_width": "0.6"}, etiqueta='"nombre"')


def resumen_html(red: Red, res_solver=None, res_adt=None, motor: str = "") -> str:
    """Informe compacto en HTML para mostrar en el panel de resultados."""
    p = red.parametros
    filas = []

    def fila(k, v):
        filas.append(f"<tr><td style='padding:2px 10px 2px 0'>{k}</td><td><b>{v}</b></td></tr>")

    fila("Nodos", len(red.nodos))
    fila("Tramos", len(red.tramos))
    fila("Emisores", len(red.emisores()))
    fila("Caudal de diseño", f"{red.caudal_total_m3s() * 1000:.2f} L/s")
    # Solo tubería. La bomba y la válvula se dibujan con dos clics —hacen falta
    # dos nodos— y de ahí les queda una longitud de dibujo, pero en EPANET son
    # puntos y en el metrado no existen. Sumarlas hacía que este total no
    # cuadrara con el metrado de más abajo, que sí las excluye.
    fila("Longitud de tuberías", f"{sum(t.longitud for t in red.tuberias()):.1f} m")
    especiales = len(red.bombas()) + len(red.valvulas())
    if especiales:
        fila(
            "Bombas y válvulas",
            f"{especiales} (no suman metros: en EPANET son puntos)",
        )

    if res_solver is not None:
        fila("Presión mínima", f"{res_solver.presion_min:.2f} m ({res_solver.nodo_critico})")
        fila("Presión máxima", f"{res_solver.presion_max:.2f} m")
        bajo = getattr(res_solver, "emisores_bajo_minimo", 0)
        total = getattr(res_solver, "emisores_totales", 0)
        if bajo and total:
            pct = 100.0 * bajo / total
            fila(
                "<span style='color:#b91c1c'>Emisores bajo su presión mínima</span>",
                f"<span style='color:#b91c1c'>{bajo} de {total} ({pct:.0f} %) — "
                f"mínimo {res_solver.presion_min_requerida:.1f} m</span>",
            )
        sobre = getattr(res_solver, "emisores_sobre_maximo", 0)
        if sobre and total:
            fila(
                "<span style='color:#b45309'>Emisores sobre su presión máxima</span>",
                f"<span style='color:#b45309'>{sobre} de {total} "
                f"({100.0 * sobre / total:.0f} %)</span>",
            )
        ue = getattr(res_solver, "uniformidad_emision", None)
        if ue is not None:
            fila(
                "Uniformidad de emisión (Keller-Karmeli)",
                f"{ue.ue:.1f} % ({ue.calificacion}) · CV {ue.cv:.2f}, "
                f"{ue.n} emisor(es) por planta, q mín/q medio "
                f"{ue.q_min_lh / ue.q_med_lh:.3f}",
            )
        if res_solver.cu:
            if getattr(res_solver, "uniformidad_impuesta", False):
                fila(
                    "CU / DU",
                    "100 % <i>impuesto</i>: todos los emisores llevan caudal fijo, "
                    "así que la uniformidad no es un resultado del cálculo",
                )
            else:
                fila("CU (Christiansen)", f"{res_solver.cu:.1f} %")
                fila("DU (cuarto bajo)", f"{res_solver.du:.1f} %")
                fila("Variación de caudal", f"{res_solver.qvar:.1f} %")

    if res_adt is not None:
        fila("ADT", f"{res_adt.adt:.2f} m")
        fila("Potencia al eje", f"{res_adt.potencia_eje_kw:.2f} kW ({res_adt.potencia_hp:.1f} HP)")

    # sin válvulas (su cuerpo va rápido y ya está en su pérdida) ni niples
    velocidades = [abs(t.velocidad) for t in red.tramos.values()
                   if t.velocidad and t.es_tuberia and not t.es_niple]
    if velocidades:
        fila("Velocidad máx.", f"{max(velocidades):.2f} m/s (límite {p.v_max:.2f})")

    encabezado = "Resumen de la red"
    if motor:
        encabezado += f" <span style='font-weight:normal'>({motor})</span>"
    html = [f"<h3>{encabezado}</h3><table>", *filas, "</table>"]

    # dónde se va la presión: laterales, terciarias y conducción
    try:
        from ..core import perdidas as perdidas_mod

        critico = getattr(res_solver, "nodo_critico", None) if res_solver is not None else None
        html.append(perdidas_mod.tabla_html(perdidas_mod.resumir(red, critico)))
    except Exception:  # noqa: BLE001 - un resumen no tumba el informe
        silenciado()
        pass

    longitudes = red.resumen_longitudes()
    if longitudes:
        html.append("<h4>Metrado de tuberías</h4><table>")
        for etiqueta, metros in longitudes.items():
            html.append(
                f"<tr><td style='padding:2px 10px 2px 0'>{etiqueta}</td>"
                f"<td><b>{metros:,.1f} m</b></td></tr>"
            )
        html.append("</table>")
        costo = red.costo_tuberias()
        if costo > 0:
            html.append(f"<p>Costo de tuberías: <b>{costo:,.2f}</b></p>")

    return "".join(html)
