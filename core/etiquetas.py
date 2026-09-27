"""Qué se escribe encima de cada elemento del plano, y cómo se compone.

Un plano de riego se revisa leyendo números sobre el dibujo: el caudal que lleva
la matriz, la velocidad en la reducción, la presión que le queda al último
emisor. Hasta la 0.15 eso solo estaba en la tabla de atributos, así que había
que pinchar elemento por elemento.

Aquí vive la parte que no necesita QGIS: el catálogo de lo que se puede
etiquetar, y la construcción de la expresión que QGIS evalúa en cada elemento.
La expresión se arma con cuidado por dos razones que se pagan caras en pantalla:

* Un dato que falta no puede borrar la etiqueta entera. En QGIS el operador `||`
  devuelve NULL si alguno de sus lados es NULL, de modo que una tubería sin
  velocidad calculada dejaría de enseñar también su caudal. Por eso cada dato se
  envuelve en un `if(... IS NULL, '', ...)` y las piezas se juntan con
  `array_to_string`, quitando antes las vacías: lo que falta desaparece y lo que
  hay se lee.
* Lo que se enseña de un caudal es su MAGNITUD. El signo dice el sentido, y el
  sentido se ve mucho mejor con la flecha que leyendo un menos: «-3.2 L/s» sobre
  una tubería obliga a recordar cómo se dibujó, «3.2 L/s» con la flecha
  apuntando aguas abajo no obliga a nada.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Sequence, Tuple

#: Tamaño de letra, en puntos. Siete es lo que cabe en un plano de riego sin
#: tapar la red: a 5 no se lee sobre una ortofoto y a 9 las etiquetas de dos
#: emisores contiguos se pisan.
TAMANO = 7.0

#: Grosor del halo, en milímetros. El halo blanco es lo que hace legible un
#: número oscuro sobre una ortofoto: sin él, la cifra se pierde en cuanto cae
#: sobre un camino claro o sobre la sombra de una palma.
HALO_MM = 0.8

SEPARADOR = "\\n"


@dataclass(frozen=True)
class Campo:
    """Un dato etiquetable: de dónde sale, cómo se lee y con qué unidad."""

    clave: str
    titulo: str
    unidad: str = ""
    decimales: int = 2
    prefijo: str = ""
    #: Expresión del valor cuando no es el campo tal cual (por ejemplo `abs`).
    valor: str = ""
    #: True cuando el contenido ya es texto y no hay que formatearlo.
    texto: bool = False
    ayuda: str = ""

    @property
    def expresion_valor(self) -> str:
        return self.valor or f'"{self.clave}"'


CAMPOS_NODO: Tuple[Campo, ...] = (
    Campo("id", "Identificador", texto=True, ayuda="El mismo que en el .INP."),
    Campo(
        "presion", "Presión (m.c.a.)", unidad="m", decimales=2,
        ayuda="La que decide si el emisor riega.",
    ),
    Campo(
        "carga", "Carga piezométrica (m)", unidad="m", decimales=2,
        ayuda="Cota más presión: es la que se compara entre nodos.",
    ),
    Campo("cota", "Cota del terreno (msnm)", unidad="msnm", decimales=2),
    Campo(
        "demanda_ls", "Demanda (L/s)", unidad="L/s", decimales=3,
        ayuda="Lo que sale por ese nodo.",
    ),
    Campo(
        "q_emit_lh", "Caudal emitido (L/h)", unidad="L/h", decimales=1,
        ayuda="Lo que entrega el emisor a la presión que le llega.",
    ),
    Campo("p_req", "Presión nominal del emisor (m)", unidad="m", decimales=2),
)

CAMPOS_TRAMO: Tuple[Campo, ...] = (
    Campo("id", "Identificador", texto=True),
    Campo(
        "q_ls", "Caudal (L/s)", unidad="L/s", decimales=3, valor='abs("q_ls")',
        ayuda="La magnitud; el sentido lo da la flecha.",
    ),
    Campo("v_ms", "Velocidad (m/s)", unidad="m/s", decimales=2),
    Campo("longitud", "Longitud (m)", unidad="m", decimales=1),
    Campo(
        "nominal", "Diámetro comercial", texto=True, prefijo="Ø",
        ayuda="El del catálogo: «110 mm», «4\"».",
    ),
    Campo("di_mm", "Diámetro interior (mm)", unidad="mm", decimales=1, prefijo="Ø"),
    Campo(
        "hf_m", "Pérdida de carga (m)", unidad="m", decimales=3,
        ayuda="Lo que se pierde en ese tramo.",
    ),
    Campo(
        "j_mkm", "Gradiente (m/km)", unidad="m/km", decimales=2,
        ayuda="Pérdida por kilómetro: compara tramos de largo distinto.",
    ),
    Campo("material", "Material", texto=True),
)

POR_CLAVE_NODO: Dict[str, Campo] = {c.clave: c for c in CAMPOS_NODO}
POR_CLAVE_TRAMO: Dict[str, Campo] = {c.clave: c for c in CAMPOS_TRAMO}

#: Lo que viene marcado: es lo primero que se revisa en una red. Si el agua va
#: por donde debe (caudal), si la tubería la aguanta (velocidad) y si llega al
#: emisor (presión).
PREDETERMINADOS_TRAMO: Tuple[str, ...] = ("q_ls", "v_ms")
PREDETERMINADOS_NODO: Tuple[str, ...] = ("presion",)

#: Grados que se le suman SIEMPRE al marcador de la flecha.
#:
#: Va a cero porque el dardo se dibuja apuntando arriba y QGIS mide el ángulo
#: del marcador desde el norte, de modo que la línea de marcadores ya lo deja
#: alineado con el tramo. Está como constante y no metido en la expresión porque
#: es lo único que habría que tocar si en alguna versión de QGIS la flecha
#: saliera girada: un número, y no volver a armar la expresión.
GIRO_BASE_FLECHA = 0.0


def expresion_de_giro(base: float = GIRO_BASE_FLECHA) -> str:
    """El giro del marcador, con media vuelta cuando el caudal es negativo.

    En EPANET —y aquí— un caudal negativo significa que el agua va al revés de
    como se dibujó el tramo, y es justo el caso en el que mirar la flecha ahorra
    un error de lectura.
    """
    return (
        f'if(coalesce("q_ls", 0) < 0, {(base + 180) % 360:g}, {base % 360:g})'
    )


EXPR_GIRO_FLECHA = expresion_de_giro()

#: Los tramos que NO llevan flecha aunque tengan caudal.
#:
#: Una bomba y una válvula son tramos en EPANET, pero en el plano son dos nodos
#: casi pegados con su propio símbolo encima —el círculo y el corbatín—, así que
#: la flecha les cae justo sobre el icono y tapa lo único que los identifica. El
#: sentido en esos dos elementos no se lee de una punta de flecha de dos
#: milímetros: se lee en la tubería que entra y en la que sale.
TIPOS_SIN_FLECHA: Tuple[str, ...] = ("bomba", "valvula")


def filtro_de_flechas(sin_flecha: Sequence[str] = TIPOS_SIN_FLECHA) -> str:
    """Qué tramos llevan flecha, como filtro del proveedor de la capa.

    Dos condiciones. La primera, que haya caudal: un tramo cerrado o sin
    calcular con flecha diría que por ahí va agua, y no va. La segunda, que sea
    tubería.

    El `"tipo" IS NULL OR` no sobra: en SQL, `NULL NOT IN (…)` no es cierto,
    es NULL, así que un tramo sin tipo —los hay en proyectos viejos y en lo que
    se dibuja a mano— se quedaría sin flecha sin que nadie entendiera por qué.
    """
    lista = ", ".join(f"'{t}'" for t in sin_flecha)
    return (
        '"q_ls" IS NOT NULL AND "q_ls" <> 0 '
        f'AND ("tipo" IS NULL OR "tipo" NOT IN ({lista}))'
    )


FILTRO_FLECHAS = filtro_de_flechas()

TAMANO_MIN = 4.0
TAMANO_MAX = 24.0


@dataclass(frozen=True)
class Opciones:
    """Lo que el usuario elige en la ventana de etiquetas."""

    nodos: Tuple[str, ...] = PREDETERMINADOS_NODO
    tramos: Tuple[str, ...] = PREDETERMINADOS_TRAMO
    tamano: float = TAMANO
    halo: bool = True
    flechas: bool = True

    @property
    def hay_etiquetas(self) -> bool:
        return bool(self.nodos or self.tramos)

    @property
    def hay_algo(self) -> bool:
        return self.hay_etiquetas or self.flechas

    def problemas(self) -> List[str]:
        fallos: List[str] = []
        if not TAMANO_MIN <= self.tamano <= TAMANO_MAX:
            fallos.append(
                f"El tamaño de letra debe estar entre {TAMANO_MIN:g} y {TAMANO_MAX:g} "
                "puntos."
            )
        for clave in self.nodos:
            if clave not in POR_CLAVE_NODO:
                fallos.append(f"«{clave}» no es un dato de los nodos.")
        for clave in self.tramos:
            if clave not in POR_CLAVE_TRAMO:
                fallos.append(f"«{clave}» no es un dato de los tramos.")
        return fallos

    def a_dict(self) -> dict:
        return {
            "nodos": list(self.nodos),
            "tramos": list(self.tramos),
            "tamano": self.tamano,
            "halo": self.halo,
            "flechas": self.flechas,
        }


def desde_dict(datos: dict) -> Opciones:
    """Reconstruye las opciones de lo guardado, ignorando lo que ya no exista.

    Un campo que desaparezca del catálogo en una versión futura no puede impedir
    que el resto de las preferencias se lean: se descarta y lo demás sigue.
    """
    base = Opciones()
    if not isinstance(datos, dict):
        return base
    nodos = _claves_validas(datos.get("nodos"), POR_CLAVE_NODO)
    tramos = _claves_validas(datos.get("tramos"), POR_CLAVE_TRAMO)
    try:
        tamano = float(datos.get("tamano", base.tamano))
    except (TypeError, ValueError):
        tamano = base.tamano
    if not TAMANO_MIN <= tamano <= TAMANO_MAX:
        tamano = base.tamano
    return replace(
        base,
        nodos=nodos,
        tramos=tramos,
        tamano=tamano,
        halo=bool(datos.get("halo", base.halo)),
        flechas=bool(datos.get("flechas", base.flechas)),
    )


def _claves_validas(valor, catalogo: Dict[str, Campo]) -> Tuple[str, ...]:
    if not isinstance(valor, (list, tuple)):
        return ()
    vistas = []
    for clave in valor:
        if clave in catalogo and clave not in vistas:
            vistas.append(clave)
    return tuple(vistas)


# ---------------------------------------------------------------------------
# La expresión
# ---------------------------------------------------------------------------


def campos_de(claves: Sequence[str], catalogo: Sequence[Campo]) -> Tuple[Campo, ...]:
    """Los campos elegidos, EN EL ORDEN DEL CATÁLOGO.

    El orden del catálogo y no el de los clics: así la etiqueta de un nodo se lee
    siempre igual —presión encima de carga, no al revés según lo que se marcara
    primero— y dos planos del mismo proyecto se pueden comparar.
    """
    quiero = set(claves)
    return tuple(c for c in catalogo if c.clave in quiero)


def pieza(campo: Campo) -> str:
    """El trozo de expresión de un campo: cadena vacía si el dato no está."""
    valor = campo.expresion_valor
    if campo.texto:
        cuerpo = f"coalesce({valor}, '')"
        if campo.prefijo:
            return f"if({valor} IS NULL, '', concat('{campo.prefijo}', {valor}))"
        return cuerpo
    partes = []
    if campo.prefijo:
        partes.append(f"'{campo.prefijo}'")
    partes.append(f"format_number({valor}, {campo.decimales})")
    if campo.unidad:
        partes.append(f"' {campo.unidad}'")
    dentro = ", ".join(partes)
    return f"if({valor} IS NULL, '', concat({dentro}))"


def expresion(campos: Sequence[Campo], separador: str = SEPARADOR) -> str:
    """La expresión completa de la etiqueta, o cadena vacía si no hay campos.

    Con un solo campo se devuelve la pieza suelta: meterla en un `array` no
    cambiaría el resultado y hace la expresión más difícil de leer para quien la
    abra en el editor de QGIS y quiera retocarla.
    """
    piezas = [pieza(c) for c in campos]
    if not piezas:
        return ""
    if len(piezas) == 1:
        return piezas[0]
    lista = ", ".join(piezas)
    return f"array_to_string(array_remove_all(array({lista}), ''), '{separador}')"


def expresion_de_nodos(opciones: Opciones) -> str:
    return expresion(campos_de(opciones.nodos, CAMPOS_NODO))


def expresion_de_tramos(opciones: Opciones) -> str:
    return expresion(campos_de(opciones.tramos, CAMPOS_TRAMO))


def resumen(opciones: Opciones) -> str:
    """Una línea para el panel: qué se etiquetó y qué se dejó."""
    partes = []
    for nombre, claves, catalogo in (
        ("tramos", opciones.tramos, CAMPOS_TRAMO),
        ("nodos", opciones.nodos, CAMPOS_NODO),
    ):
        campos = campos_de(claves, catalogo)
        if campos:
            partes.append(f"{nombre}: {', '.join(c.titulo for c in campos)}")
    if not partes:
        partes.append("sin etiquetas")
    if opciones.flechas:
        partes.append("con flechas de sentido")
    return "; ".join(partes)
