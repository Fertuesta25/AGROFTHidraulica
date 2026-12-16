"""Revisión de la red: los problemas, uno por uno y con sus culpables.

`Red.validar()` devuelve frases para leer antes de calcular. Esto devuelve
objetos: cada problema sabe qué nodos y qué tramos lo causan, así que la
interfaz puede llevar al usuario hasta ellos en el mapa en vez de dejarle una
lista de identificadores que tendría que buscar a mano.

La separación importa porque una red de riego con dos mil emisores no se revisa
leyendo: se revisa saltando de un problema al siguiente.
"""

from __future__ import annotations

from .registro import silenciado

from dataclasses import dataclass, field
import math
from typing import Dict, List, Optional, Sequence, Tuple

from . import hidraulica as hyd
from .red import VALVULAS_RESUELTAS, Red, TipoNodo, TipoTramo, TipoValvula, TIPOS_FUENTE
from .i18n import tr
from .i18n import tr
from .i18n import tr

ERROR = "error"
AVISO = "aviso"

Punto = Tuple[float, float]


@dataclass
class Problema:
    """Un problema concreto, con lo necesario para ir a verlo."""

    gravedad: str
    clave: str
    titulo: str
    detalle: str = ""
    nodos: List[str] = field(default_factory=list)
    tramos: List[str] = field(default_factory=list)

    @property
    def cuantos(self) -> int:
        return max(1, len(self.nodos) + len(self.tramos))

    @property
    def bloquea(self) -> bool:
        """Si impide calcular. Los avisos no: la red corre, pero peor."""
        return self.gravedad == ERROR


def _muestra(ids: Sequence[str], n: int = 8) -> str:
    ids = list(ids)
    texto = ", ".join(str(i) for i in ids[:n])
    return texto + (f" (+{len(ids) - n} más)" if len(ids) > n else "")


def revisar(
    red: Red,
    posiciones: Optional[Dict[str, Punto]] = None,
    longitudes: Optional[Dict[str, float]] = None,
    tolerancia: float = 0.05,
    limites_gradiente: Optional[Dict[str, float]] = None,
    encima: Optional[Sequence[Tuple[str, str]]] = None,
    turnos=None,
) -> List[Problema]:
    """Lista de problemas ordenada: primero lo que impide calcular.

    `posiciones` y `longitudes` son opcionales porque el núcleo no depende de
    QGIS: sin ellas se hacen todas las comprobaciones topológicas, y con ellas
    se añaden las que necesitan geometría —nodos pisados y longitudes que no
    coinciden con el dibujo—.
    """
    problemas: List[Problema] = []
    problemas.extend(_fuentes(red))
    problemas.extend(_sin_consumo(red))
    problemas.extend(_tramos_mal_formados(red))
    problemas.extend(nodos_encima(encima or []))
    problemas.extend(_conectividad(red))
    problemas.extend(_datos_faltantes(red))
    problemas.extend(_estructura(red))
    problemas.extend(valvulas(red))
    problemas.extend(gradientes(red, limites_gradiente))
    problemas.extend(metodo_de_perdida(red))
    problemas.extend(presion_nominal(red, turnos))
    if posiciones:
        # «el mismo punto» es el mismo punto: unos centímetros, no lo que mida un
        # píxel con el zoom de ese momento (a 1:4200 eran 21 cm, y en una red de
        # goteo con nodos a 20 cm salían cientos de avisos falsos)
        problemas.extend(_geometria(red, posiciones, min(tolerancia, TOL_MISMO_PUNTO)))
    if longitudes:
        problemas.extend(_longitudes(red, longitudes, tolerancia))
    problemas.sort(key=lambda p: (0 if p.bloquea else 1, -p.cuantos))
    return problemas


# ---------------------------------------------------------------------------


def _fuentes(red: Red) -> List[Problema]:
    fuentes = red.fuentes()
    if not fuentes:
        return [
            Problema(
                ERROR,
                "sin_fuente",
                tr("La red no tiene fuente"),
                tr("Sin un reservorio, un punto de captación o una bomba no hay de "
                "dónde salga el agua y el cálculo no puede arrancar. Coloque uno "
                "con «Reservorio» o dibuje la bomba."),
            )
        ]
    if len(fuentes) == 1:
        return []

    salida: List[Problema] = []
    grupos = _fuentes_por_componente(red, fuentes)
    for grupo in grupos:
        if len(grupo) > 1:
            salida.append(
                Problema(
                    AVISO,
                    "fuentes_unidas",
                    tr("{len_grupo} fuentes conectadas entre sí").format(len_grupo=len(grupo)),
                    tr("Entre dos niveles de agua fijos el caudal no lo mandan los consumos sino la diferencia de cotas, y eso el cálculo rápido no lo resuelve: dará caudal cero sin equivocarse en nada, simplemente no es su problema. Use «Calcular con EPANET», que sí lo resuelve. Son: {muestra_grupo}.").format(muestra_grupo=_muestra(grupo)),
                    nodos=list(grupo),
                )
            )
    if len(grupos) > 1:
        salida.append(
            Problema(
                AVISO,
                "varias_fuentes",
                tr("Hay {len_grupos} fuentes independientes").format(len_grupos=len(grupos)),
                tr("Cada una alimenta su propia parte de la red, sin relación entre "
                "ellas. Si no era la intención, cambie el tipo de las que sobren "
                "a «unión»."),
                nodos=[g[0] for g in grupos],
            )
        )
    return salida


def _fuentes_por_componente(red: Red, fuentes) -> List[List[str]]:
    """Agrupa las fuentes por el trozo de red al que pertenecen.

    Dos fuentes en el mismo grupo están unidas por tuberías, y eso cambia el
    diagnóstico por completo: separadas se reparten la red, unidas se imponen
    un caudal la una a la otra.
    """
    adj = red.adyacencia()
    ids = {f.id for f in fuentes}
    visto: set = set()
    grupos: List[List[str]] = []
    for f in fuentes:
        if f.id in visto:
            continue
        cola, alcanzado = [f.id], {f.id}
        while cola:
            nid = cola.pop()
            for _tid, vecino in adj.get(nid, []):
                if vecino not in alcanzado:
                    alcanzado.add(vecino)
                    cola.append(vecino)
        grupo = sorted(ids & alcanzado)
        visto |= set(grupo)
        grupos.append(grupo)
    return grupos


def _sin_consumo(red: Red) -> List[Problema]:
    """Una red donde nadie pide agua: todos los caudales van a salir cero.

    Se comprueba aparte de los datos faltantes porque no falta ningún dato: la
    red está completa y es coherente, sencillamente no consume. Pasa al copiar
    un ejemplo de manual —dos depósitos y una tubería— y también al dibujar la
    conducción antes que las subunidades.
    """
    if not red.nodos:
        return []
    if any(n.caudal_nominal_m3s > 0 for n in red.nodos.values()):
        return []
    if len(red.fuentes()) > 1:
        detalle = (
            tr("Ningún nodo consume agua. Si lo que quiere es el trasvase entre las "
            "fuentes, es normal y el caudal lo dará EPANET; el cálculo rápido "
            "dará cero.")
        )
    else:
        detalle = (
            tr("Ningún nodo consume agua, así que todos los caudales saldrán cero. "
            "Ponga el caudal de los emisores o la demanda de los hidrantes.")
        )
    return [Problema(AVISO, "sin_consumo", tr("La red no consume agua"), detalle)]


def _tramos_mal_formados(red: Red) -> List[Problema]:
    sin_extremos, inexistentes, mismo_nodo = [], [], []
    for t in red.tramos.values():
        if not t.nodo_ini or not t.nodo_fin:
            sin_extremos.append(t.id)
        elif t.nodo_ini == t.nodo_fin:
            mismo_nodo.append(t.id)
        elif t.nodo_ini not in red.nodos or t.nodo_fin not in red.nodos:
            inexistentes.append(t.id)
    salida = []
    if sin_extremos:
        salida.append(
            Problema(
                ERROR,
                "tramo_sin_extremos",
                tr("{len_sin_extremos} tramo(s) sin nodo inicial o final").format(len_sin_extremos=len(sin_extremos)),
                tr("Pasa con las líneas dibujadas con las herramientas de digitalización de QGIS, que crean el registro con los campos vacíos. «Sanear topología» los rellena a partir del dibujo. Son: {muestra_sin_extrem}.").format(muestra_sin_extrem=_muestra(sin_extremos)),
                tramos=sin_extremos,
            )
        )
    if inexistentes:
        salida.append(
            Problema(
                ERROR,
                "nodo_inexistente",
                tr("{len_inexistentes} tramo(s) apuntan a un nodo que no existe").format(len_inexistentes=len(inexistentes)),
                tr("El nodo se borró y el tramo quedó apuntando al vacío. Vuelva a correr «Sanear topología». Son: {muestra_inexistent}.").format(muestra_inexistent=_muestra(inexistentes)),
                tramos=inexistentes,
            )
        )
    if mismo_nodo:
        salida.append(
            Problema(
                ERROR,
                "tramo_degenerado",
                tr("{len_mismo_nodo} tramo(s) empiezan y terminan en el mismo nodo").format(len_mismo_nodo=len(mismo_nodo)),
                tr("No tienen longitud ni sentido hidráulico. Bórrelos: {muestra_mismo_nodo}.").format(muestra_mismo_nodo=_muestra(mismo_nodo)),
                tramos=mismo_nodo,
            )
        )
    return salida


def nodos_encima(encima: Sequence[Tuple[str, str]]) -> List[Problema]:
    """Nodos dibujados sobre una tubería que no está partida en ellos.

    `encima` son pares (nodo, tramo); los busca la capa de QGIS, porque hace
    falta el dibujo de la tubería. Es un error: lo que cuelga de esos nodos no
    recibe agua, y es la causa más común de una red partida.
    """
    if not encima:
        return []
    nodos = list(dict.fromkeys(n for n, _t in encima))
    tramos = list(dict.fromkeys(t for _n, t in encima))
    pares = "; ".join(f"{n} sobre {t}" for n, t in list(encima)[:8])
    return [Problema(
        ERROR,
        "nodo_encima",
        tr("{len_nodos} nodo(s) encima de una tubería que no está partida en ellos").format(len_nodos=len(nodos)),
        tr("En el mapa parecen unidos, pero EPANET solo conecta una tubería por sus extremos: lo que cuelga de esos nodos se queda sin agua. «Sanear topología» parte la tubería en cada uno. {pares}").format(pares=pares)
        + (tr(" (+{len_encima_8} más).").format(len_encima_8=len(encima) - 8) if len(encima) > 8 else "."),
        nodos=nodos,
        tramos=tramos,
    )]


def _conectividad(red: Red) -> List[Problema]:
    if not red.fuentes():
        return []
    alcanzables = set(red.arbol())
    huerfanos = [n.id for n in red.nodos.values() if n.id not in alcanzables]
    sueltos = [n for n in huerfanos if not red.adyacencia().get(n)]
    aislados = [n for n in huerfanos if n not in sueltos]
    salida = []
    if sueltos:
        salida.append(
            Problema(
                AVISO,
                "nodo_suelto",
                tr("{len_sueltos} nodo(s) sin ninguna tubería").format(len_sueltos=len(sueltos)),
                tr("No están conectados a nada, así que el cálculo los ignora. Bórrelos o conéctelos: {muestra_sueltos}.").format(muestra_sueltos=_muestra(sueltos)),
                nodos=sueltos,
            )
        )
    if aislados:
        salida.append(
            Problema(
                ERROR,
                "red_partida",
                tr("{len_aislados} nodo(s) están conectados entre sí pero no a la fuente").format(len_aislados=len(aislados)),
                tr("Es una segunda red flotando aparte: casi siempre son dos extremos que parecen tocarse en pantalla pero están a unos centímetros. Acérquese al primero de ellos y compruebe el enganche. Empiezan en: {muestra_aislados}.").format(muestra_aislados=_muestra(aislados)),
                nodos=aislados,
            )
        )
    return salida


def _datos_faltantes(red: Red) -> List[Problema]:
    sin_diametro, bombas_sin_curva, sin_longitud = [], [], []
    for t in red.tramos.values():
        if t.es_bomba:
            if t.bomba is None or getattr(t.bomba, "vacia", True):
                bombas_sin_curva.append(t.id)
            continue
        # Una válvula no es tubería: no tiene longitud —EPANET la trata como un
        # punto— y su diámetro es el suyo, no el de un catálogo. Pedírselos
        # bloqueaba el cálculo de cualquier red con válvula por dos errores que
        # no existían.
        if t.es_valvula:
            continue
        if not t.diametro_m or t.diametro_m <= 0:
            sin_diametro.append(t.id)
        if not t.longitud or t.longitud <= 0:
            sin_longitud.append(t.id)
    # el caudal nominal del modelo, no el que dio la simulación: antes de
    # calcular, `caudal_emitido_lh` es cero en todos y avisaría de la red entera
    emisores_sin_caudal = [
        n.id
        for n in red.nodos.values()
        if n.tipo == TipoNodo.EMISOR
        and not (n.emisor is not None and n.emisor.q_nom_lh > 0)
        and not n.demanda_m3s
    ]
    salida = []
    if sin_diametro:
        salida.append(
            Problema(
                ERROR,
                "sin_diametro",
                tr("{len_sin_diametro} tubería(s) sin diámetro interior").format(len_sin_diametro=len(sin_diametro)),
                tr("Sin diámetro no hay pérdida de carga que calcular. Use «Predimensionar por velocidad» o rellene «di_mm» a mano. Son: {muestra_sin_diamet}.").format(muestra_sin_diamet=_muestra(sin_diametro)),
                tramos=sin_diametro,
            )
        )
    if sin_longitud:
        salida.append(
            Problema(
                ERROR,
                "sin_longitud",
                tr("{len_sin_longitud} tubería(s) sin longitud").format(len_sin_longitud=len(sin_longitud)),
                tr("«Sanear topología» la toma del dibujo. Son: {muestra_sin_longit}.").format(muestra_sin_longit=_muestra(sin_longitud)),
                tramos=sin_longitud,
            )
        )
    if bombas_sin_curva:
        salida.append(
            Problema(
                ERROR,
                "bomba_sin_curva",
                tr("{len_bombas_sin_cur} bomba(s) sin curva H-Q").format(len_bombas_sin_cur=len(bombas_sin_curva)),
                tr("Una bomba sin curva no aporta carga. Rellene el campo «curva» o vuelva a dibujarla con la curva cargada en el panel. Son: {muestra_bombas_sin}.").format(muestra_bombas_sin=_muestra(bombas_sin_curva)),
                tramos=bombas_sin_curva,
            )
        )
    if emisores_sin_caudal:
        salida.append(
            Problema(
                AVISO,
                "emisor_sin_caudal",
                tr("{len_emisores_sin_c} emisor(es) con caudal cero").format(len_emisores_sin_c=len(emisores_sin_caudal)),
                tr("No consumen agua, así que la red los ve como un punto de paso. Revíselos: {muestra_emisores_s}.").format(muestra_emisores_s=_muestra(emisores_sin_caudal)),
                nodos=emisores_sin_caudal,
            )
        )
    return salida


def _estructura(red: Red) -> List[Problema]:
    salida = []
    if red.tramos and not red.es_ramificada():
        salida.append(
            Problema(
                AVISO,
                "con_mallas",
                tr("La red tiene mallas (no es ramificada)"),
                tr("EPANET la resuelve sin problema, pero el solver interno y el "
                "dimensionamiento telescópico suponen una red en árbol. Calcule "
                "con EPANET."),
            )
        )

    # tuberías repetidas entre el mismo par de nodos
    pares: Dict[Tuple[str, str], List[str]] = {}
    for t in red.tramos.values():
        if not t.nodo_ini or not t.nodo_fin:
            continue
        clave = tuple(sorted((t.nodo_ini, t.nodo_fin)))
        pares.setdefault(clave, []).append(t.id)
    repetidos = [ids for ids in pares.values() if len(ids) > 1]
    if repetidos:
        planos = [i for grupo in repetidos for i in grupo]
        salida.append(
            Problema(
                AVISO,
                "tramo_duplicado",
                tr("{len_repetidos} par(es) de nodos unidos por más de una tubería").format(len_repetidos=len(repetidos)),
                tr("Casi siempre es una línea dibujada dos veces encima de la otra. Revise: {muestra_planos}.").format(muestra_planos=_muestra(planos)),
                tramos=planos,
            )
        )

    # nodos de paso que no hacen nada: candidatos a «Unir tramos»
    adj = red.adyacencia()
    de_paso = [
        nid
        for nid, vecinos in adj.items()
        if len(vecinos) == 2
        and nid in red.nodos
        and red.nodos[nid].tipo == TipoNodo.UNION
        and not red.nodos[nid].es_consumo
        and red.nodos[nid].tipo not in TIPOS_FUENTE
        and not _hay_bomba(red, vecinos)
        and _se_pueden_unir(red, vecinos)
        and not _es_codo_o_punto_alto(red, nid, vecinos)
    ]
    if len(de_paso) >= 5:
        salida.append(
            Problema(
                AVISO,
                "nodo_de_paso",
                tr("{len_de_paso} nodo(s) de paso que no consumen ni derivan").format(len_de_paso=len(de_paso)),
                tr("No hacen daño, pero engordan el modelo y el .INP. «Unir tramos» funde los dos tramos y borra el nodo. Ejemplos: {muestra_de_paso}.").format(muestra_de_paso=_muestra(de_paso)),
                nodos=de_paso,
            )
        )
    return salida


# ---------------------------------------------------------------------------
# Gradiente hidráulico
# ---------------------------------------------------------------------------


#: Gradiente de fricción (m/km) por encima del cual conviene mirar la tubería,
#: según el papel que hace en la red. Son **reglas de dedo**, no normas: el
#: criterio que de verdad manda es el de variación de presión —que la diferencia
#: entre el emisor mejor y el peor de una subunidad no pase del 20% de la presión
#: nominal—, y ese ya se comprueba al dimensionar. Esto es la red de seguridad
#: para el caso que la velocidad no delata.
#:
#: Los números salen de mirar J a la velocidad de trabajo de cada diámetro:
#:
#:      DI mm    v=0.5   v=1.0   v=1.5   v=2.0     (m/km, Darcy-Weisbach)
#:       13.6     32.6   107.8   219.2   364.0     laterales
#:       21.0     18.6    62.4   127.6   212.5
#:       35.2      9.7    32.8    67.5   112.8     portalaterales
#:       57.0      5.3    18.2    37.5    62.9
#:       90.0      3.0    10.4    21.6    36.3     matriz y conducción
#:      141.0      1.7     6.1    12.6    21.2
#:
#: Un lateral de 13.6 mm a 1 m/s va a 108 m/km y es un diseño normal; una matriz
#: bien dimensionada no pasa de 20-30. Por eso el umbral no puede ser único.
LIMITE_GRADIENTE: Dict[str, float] = {
    TipoTramo.LATERAL.value: 150.0,
    TipoTramo.PORTALATERAL.value: 80.0,
    TipoTramo.SECUNDARIA.value: 40.0,
    TipoTramo.MATRIZ.value: 30.0,
    TipoTramo.IMPULSION.value: 30.0,
}


def gradientes(red: Red, limites: Optional[Dict[str, float]] = None) -> List[Problema]:
    """Tuberías que pierden demasiada carga por metro para lo que son.

    Solo se puede comprobar después de calcular: sin caudal no hay gradiente.

    Existe porque el control de velocidad no basta. La velocidad crece con D⁻²
    y el gradiente con D⁻⁵, así que una tubería demasiado estrecha para su
    papel puede ir a 1.2 m/s —cómodamente por debajo del máximo— y estar
    perdiendo 100 m/km. Es exactamente lo que pasa cuando se dibuja una matriz y
    se le deja el diámetro por defecto de un lateral.
    """
    limites = limites or LIMITE_GRADIENTE
    culpables: List[Tuple[str, float, float]] = []
    for t in red.tramos.values():
        if t.es_bomba or t.grad_hidraulico is None or t.longitud <= 0:
            continue
        tope = limites.get(getattr(t.tipo, "value", t.tipo))
        if tope is None or t.grad_hidraulico <= tope:
            continue
        culpables.append((t.id, t.grad_hidraulico, tope))
    if not culpables:
        return []

    culpables.sort(key=lambda c: -c[1])
    ids = [c[0] for c in culpables]
    peor_id, peor_j, peor_tope = culpables[0]
    peor = red.tramos[peor_id]
    detalle = (
        tr("El peor es {peor_id}: {peor_j:.0f} m/km frente a los {peor_tope:.0f} que se esperan de una tubería de tipo «{getattr_peor_tipo}»").format(peor_id=peor_id, peor_j=peor_j, peor_tope=peor_tope, getattr_peor_tipo=getattr(peor.tipo, 'value', peor.tipo))
    )
    if peor.tuberia is not None:
        detalle += tr(", con {peor_tuberia_di_mm:g} mm de diámetro interior").format(peor_tuberia_di_mm=peor.tuberia.di_mm)
    if peor.velocidad is not None:
        detalle += f" y {peor.velocidad:.2f} m/s"
    detalle += (
        tr(". La velocidad no lo delata porque crece con D⁻² y el gradiente con "
        "D⁻⁵: una tubería estrecha para su papel puede ir a velocidad correcta "
        "y perder muchísima carga. Suba un diámetro y compruebe.")
    )
    return [
        Problema(
            AVISO,
            "gradiente_alto",
            tr("{len_culpables} tubería(s) con un gradiente muy alto para su tipo").format(len_culpables=len(culpables)),
            detalle + tr(" Afectadas: {muestra_ids}.").format(muestra_ids=_muestra(ids)),
            tramos=ids,
        )
    ]


def metodo_de_perdida(red: Red) -> List[Problema]:
    """Tuberías donde Hazen-Williams se ha quedado fuera de su rango.

    Solo se puede comprobar después de calcular: hace falta el caudal para saber
    en qué régimen va cada tubería.

    Hazen-Williams se ajustó con agua en tuberías de abastecimiento, turbulentas
    y de diámetro grande. En un lateral de riego el Reynolds baja tanto que la
    fórmula se separa de Darcy-Weisbach, y lo hace POR DEBAJO: da menos pérdida
    de la real. Ese es el lado peligroso, porque una pérdida subestimada es una
    presión de entrada subestimada, y eso en campo se ve como emisores que no
    llegan al final del lateral.

    Se avisa por el DESVÍO y no por el diámetro: una tubería de 32 mm a buena
    velocidad está dentro del 10 % y no merece ruido; la misma tubería con el
    caudal de un lateral, no.
    """
    if (getattr(red.parametros, "metodo_perdida", "HW") or "HW").upper() != "HW":
        return []
    culpables: List[Tuple[str, float]] = []
    for t in red.tramos.values():
        if not t.es_tuberia or t.tuberia is None or not t.caudal_m3s:
            continue
        desvio = hyd.desvio_hazen_williams(
            abs(t.caudal_m3s), t.tuberia.di_m, t.tuberia.c_hw, t.tuberia.rug_mm
        )
        if abs(desvio) > hyd.DESVIO_MAX_HW:
            culpables.append((t.id, desvio))
    if not culpables:
        return []

    culpables.sort(key=lambda c: -abs(c[1]))
    ids = [c[0] for c in culpables]
    peor_id, peor = culpables[0]
    tub = red.tramos[peor_id].tuberia
    motivos = hyd.motivos_fuera_de_rango_hw(
        abs(red.tramos[peor_id].caudal_m3s or 0.0), tub.di_m
    )
    lado = "menos" if peor < 0 else tr("más")
    detalle = (
        tr("El peor es {peor_id}, de {tub_di_mm:g} mm interiores: Hazen-Williams da un {abs_peor_100:.0f}% {lado} de pérdida que Darcy-Weisbach").format(peor_id=peor_id, tub_di_mm=tub.di_mm, abs_peor_100=abs(peor) * 100, lado=lado)
    )
    if motivos:
        detalle += f" ({'; '.join(motivos)})"
    detalle += ". "
    if peor < 0:
        detalle += (
            tr("Queda del lado INSEGURO: con la pérdida subestimada, la presión que "
            "necesita la red también lo está. ")
        )
    detalle += (
        tr("Hazen-Williams se ajustó para tuberías de abastecimiento; en los laterales de riego el régimen ya no es el suyo. Cambie el método a Darcy-Weisbach en el panel y vuelva a calcular. Afectadas: {muestra_ids}.").format(muestra_ids=_muestra(ids))
    )
    return [
        Problema(
            AVISO,
            "metodo_fuera_de_rango",
            tr("{len_culpables} tubería(s) fuera del rango de Hazen-Williams").format(len_culpables=len(culpables)),
            detalle,
            tramos=ids,
        )
    ]


def presion_nominal(red: Red, turnos=None) -> List[Problema]:
    """Tuberías que la red somete a más presión de la que dice su clase.

    La de trabajo solo se conoce después de calcular; la de la red parada con
    la bomba en cierre sale de la topología y las cotas, así que se comprueba
    siempre. Ver `presiones`.
    """
    from . import presiones as pres

    try:
        filas = pres.verificar_pn(red, turnos=turnos)
    except Exception:  # noqa: BLE001  una revisión no puede tumbar la otra
        silenciado()
        return []
    salida: List[Problema] = []
    trabajo = [f for f in filas if f.excede_trabajo]
    if trabajo:
        peor = max(trabajo, key=lambda f: f.p_trabajo - f.pn_mca)
        salida.append(
            Problema(
                AVISO,
                "pn_trabajo",
                tr("{len_trabajo} tubería(s) por encima de su presión nominal en marcha").format(len_trabajo=len(trabajo)),
                tr("La peor es {peor_tramo} ({peor_etiqueta}): {peor_p_trabajo:.1f} m frente a {peor_pn_mca:.1f} m de su clase. Suba de clase o baje la presión con una reductora. Afectadas: {muestra_f_tramo_fo}.").format(peor_tramo=peor.tramo, peor_etiqueta=peor.etiqueta, peor_p_trabajo=peor.p_trabajo, peor_pn_mca=peor.pn_mca, muestra_f_tramo_fo=_muestra([f.tramo for f in trabajo])),
                tramos=[f.tramo for f in trabajo],
            )
        )
    parada = [f for f in filas if f.excede_estatica and not f.excede_trabajo]
    if parada:
        peor = max(parada, key=lambda f: f.p_estatica - f.pn_mca)
        salida.append(
            Problema(
                AVISO,
                "pn_parada",
                tr("{len_parada} tubería(s) por encima de su presión nominal con la red parada").format(len_parada=len(parada)),
                tr("Con las válvulas de las subunidades cerradas y la bomba en cierre no hay pérdidas que descuenten nada. La peor es {peor_tramo} ({peor_etiqueta}): {peor_p_estatica:.1f} m frente a {peor_pn_mca:.1f} m. Suba de clase, ponga una reductora o una válvula de alivio, o arranque y pare la bomba con las subunidades abiertas. Afectadas: {muestra_f_tramo_fo}.").format(peor_tramo=peor.tramo, peor_etiqueta=peor.etiqueta, peor_p_estatica=peor.p_estatica, peor_pn_mca=peor.pn_mca, muestra_f_tramo_fo=_muestra([f.tramo for f in parada])),
                tramos=[f.tramo for f in parada],
            )
        )
    return salida


def valvulas(red: Red) -> List[Problema]:
    """Lo que el solver interno no sabe de las válvulas, dicho con números.

    De los siete tipos de EPANET, el solver resuelve exactamente tres —PRV, PBV
    y TCV— y calcula los otros cuatro como si estuvieran abiertos. Callarlo sería lo
    peor que se puede hacer aquí, porque el resultado *parece* bueno: en una
    prueba contra el motor real, una FCV con la consigna por debajo del caudal
    de diseño daba 101.79 m en el solver interno y −3 229 053 m en EPANET. El
    número creíble era el equivocado.

    Solo se puede comprobar del todo después de calcular: sin caudal no se sabe
    si la FCV llegaría a actuar.
    """
    problemas: List[Problema] = []
    if not red.valvulas():
        return problemas

    problemas.extend(_valvulas_ilegales(red))

    no_resueltas = [
        t for t in red.valvulas()
        if t.valvula is not None and t.valvula not in VALVULAS_RESUELTAS
        # una GPV con su curva sí la resuelve (desde la 0.59.7)
        and not (t.valvula.value == "GPV" and t.curva_valvula)
    ]
    if no_resueltas:
        tipos = sorted({t.valvula.value for t in no_resueltas})
        problemas.append(
            Problema(
                AVISO,
                "valvula_no_resuelta",
                tr("{len_no_resueltas} válvula(s) que el solver interno calcula como abiertas").format(len_no_resueltas=len(no_resueltas)),
                tr("Son de tipo {join_tipos}, y este solver solo resuelve PRV, PBV, TCV y GPV con curva sobre una red ramificada. Van al .INP con su tipo y su consigna, así que **calcule con EPANET** para verlas actuar: aquí el resultado sale como si estuvieran abiertas del todo.").format(join_tipos=', '.join(tipos)),
                tramos=[t.id for t in no_resueltas],
            )
        )

    # --- FCV con más caudal del que deja pasar -------------------------
    forzadas = []
    for t in red.valvulas():
        if t.valvula != TipoValvula.FCV or t.caudal_m3s is None:
            continue
        if abs(t.caudal_ls) > t.consigna + 1e-9:
            forzadas.append((t.id, abs(t.caudal_ls), t.consigna))
    if forzadas:
        peor = max(forzadas, key=lambda c: c[1] - c[2])
        problemas.append(
            Problema(
                ERROR,
                "fcv_recorta",
                tr("{len_forzadas} válvula(s) de control de caudal (FCV) por debajo del caudal que les llega").format(len_forzadas=len(forzadas)),
                tr("Por {peor_0} pasan {peor_1:.2f} L/s y su consigna son {peor_2:.2f} L/s. EPANET la haría actuar y, con demanda fija, recortar el caudal deja aguas abajo una demanda que no se puede atender: el motor responde con presiones absurdas, de millones de metros en negativo. Suba la consigna hasta el caudal de diseño de la subunidad, o baje el caudal que pide ese ramal.").format(peor_0=peor[0], peor_1=peor[1], peor_2=peor[2]),
                tramos=[c[0] for c in forzadas],
            )
        )

    # --- PSV que sí estrangularía --------------------------------------
    sostenedoras = []
    for t in red.valvulas():
        if t.valvula != TipoValvula.PSV:
            continue
        arriba = red.nodos.get(t.nodo_ini)
        if arriba is None or arriba.carga is None:
            continue
        presion = arriba.carga - arriba.cota
        if presion < t.consigna - 1e-9:
            sostenedoras.append((t.id, presion, t.consigna))
    if sostenedoras:
        peor = sostenedoras[0]
        problemas.append(
            Problema(
                AVISO,
                "psv_actuaria",
                tr("{len_sostenedoras} válvula(s) de mantenimiento de presión (PSV) que sí actuarían").format(len_sostenedoras=len(sostenedoras)),
                tr("En {peor_0} la presión aguas arriba sale {peor_1:.2f} m y su consigna son {peor_2:.2f} m, así que estrangularía para sostenerla. Este solver la ha calculado abierta: el resultado de aguas abajo no es el bueno. Calcule con EPANET.").format(peor_0=peor[0], peor_1=peor[1], peor_2=peor[2]),
                tramos=[c[0] for c in sostenedoras],
            )
        )
    return problemas


def _valvulas_ilegales(red: Red) -> List[Problema]:
    """Las dos conexiones que EPANET rechaza, dichas como problemas localizables.

    `Red.validar()` ya las cuenta, pero devuelve frases. Aquí van como
    `Problema` con el tramo culpable dentro, que es lo que permite saltar hasta
    él en el mapa en vez de buscar un identificador a mano. Y son la causa más
    típica de que un archivo no abra: EPANET no dice «esta válvula», dice
    «Error 200» y se calla.
    """
    de_carga_fija = {
        n.id for n in red.nodos.values()
        if n.tipo in TIPOS_FUENTE or n.carga_fija is not None
    }
    pegadas: List[str] = []
    aguas_abajo: Dict[str, List[str]] = {}
    sin_tipo: List[str] = []
    for t in red.valvulas():
        if t.valvula is None:
            sin_tipo.append(t.id)
            continue
        if t.valvula in (TipoValvula.PRV, TipoValvula.PSV, TipoValvula.FCV):
            if t.nodo_ini in de_carga_fija or t.nodo_fin in de_carga_fija:
                pegadas.append(t.id)
        if t.valvula in (TipoValvula.PRV, TipoValvula.PSV):
            aguas_abajo.setdefault(t.nodo_fin, []).append(t.id)

    salida: List[Problema] = []
    if sin_tipo:
        salida.append(
            Problema(
                ERROR,
                "valvula_sin_tipo",
                tr("{len_sin_tipo} válvula(s) sin tipo").format(len_sin_tipo=len(sin_tipo)),
                tr("Sin tipo no se puede escribir en el .INP. Elija uno en el formulario del tramo: {muestra_sin_tipo}.").format(muestra_sin_tipo=_muestra(sin_tipo)),
                tramos=sin_tipo,
            )
        )
    if pegadas:
        salida.append(
            Problema(
                ERROR,
                "valvula_pegada",
                f"{len(pegadas)} reguladora(s) pegada(s) a un reservorio o tanque",
                tr("EPANET no admite una PRV, PSV o FCV colgada directamente de un nivel de agua fijo —la carga ya está impuesta ahí, no hay nada que regular— y rechaza el archivo entero sin decir cuál es. Intercale un tramo corto de tubería entre las dos. Son: {muestra_pegadas}.").format(muestra_pegadas=_muestra(pegadas)),
                tramos=pegadas,
            )
        )
    repetidas = sorted(
        (nodo, ids) for nodo, ids in aguas_abajo.items() if len(ids) > 1
    )
    if repetidas:
        detalle = "; ".join(f"{', '.join(sorted(ids))} en {nodo}" for nodo, ids in repetidas)
        salida.append(
            Problema(
                ERROR,
                "reguladoras_mismo_nodo",
                tr("{len_repetidas} nodo(s) con dos reguladoras aguas abajo").format(len_repetidas=len(repetidas)),
                tr("Dos PRV o PSV acabando en el mismo punto dejan a EPANET sin saber cuál manda la presión, y rechaza el archivo: {detalle}.").format(detalle=detalle),
                tramos=[i for _n, ids in repetidas for i in ids],
                nodos=[n for n, _ids in repetidas],
            )
        )
    return salida


def _se_pueden_unir(red: Red, vecinos) -> bool:
    """¿Los dos tramos de un nodo son la misma tubería partida en dos?

    Solo entonces el nodo «no hace nada». Donde termina el portalateral y
    arranca el último lateral, o donde una tubería telescópica cambia de
    diámetro, el nodo es parte del diseño: unir ahí los tramos juntaría un
    portalateral con un lateral, o dos diámetros en uno.
    """
    tramos = [red.tramos.get(tid) for tid, _n in vecinos]
    if len(tramos) != 2 or any(t is None or not t.es_tuberia for t in tramos):
        return False
    a, b = tramos
    if a.tipo != b.tipo:
        return False
    if (a.factor_salidas or 1.0) < 1.0 or (b.factor_salidas or 1.0) < 1.0:
        return False                      # un lateral equivalente lleva su F
    ta, tb = a.tuberia, b.tuberia
    if (ta is None) != (tb is None):
        return False
    if ta is not None and (ta.material, ta.di_mm) != (tb.material, tb.di_mm):
        return False
    return True


#: Giro, en grados, a partir del cual el nodo es un codo de la tubería.
GIRO_CODO = 10.0
#: Cuánto puede apartarse la cota del nodo de la recta entre sus vecinos sin
#: ser un punto alto o bajo (donde va una ventosa o un desagüe).
DESNIVEL_PUNTO_ALTO = 0.5


def _es_codo_o_punto_alto(red: Red, nid: str, vecinos) -> bool:
    """¿Hace algo el nodo aunque no consuma ni derive?

    En un **codo** (la tubería gira más de `GIRO_CODO`) o en un **punto alto o
    bajo** del perfil, el nodo guarda la cota y la presión de ese punto: es
    donde va un anclaje, una ventosa o un desagüe. Unir ahí los tramos deja la
    tubería igual pero sin ese dato. Caso real: los cinco nodos de paso de una
    matriz eran sus cinco codos a 90°.
    """
    n = red.nodos.get(nid)
    otros = [red.nodos.get(v) for _t, v in vecinos]
    if n is None or len(otros) != 2 or any(o is None for o in otros):
        return False
    a, b = otros
    va = (a.x - n.x, a.y - n.y)
    vb = (b.x - n.x, b.y - n.y)
    la, lb = math.hypot(*va), math.hypot(*vb)
    if la > 0 and lb > 0:
        coseno = max(-1.0, min(1.0, (va[0] * vb[0] + va[1] * vb[1]) / (la * lb)))
        giro = 180.0 - math.degrees(math.acos(coseno))
        if giro > GIRO_CODO:
            return True
        cotas = (a.cota, n.cota, b.cota)
        if all(c is not None for c in cotas):
            recta = a.cota + (b.cota - a.cota) * la / (la + lb)
            if abs(n.cota - recta) > DESNIVEL_PUNTO_ALTO:
                return True
    return False


def _hay_bomba(red: Red, vecinos) -> bool:
    return any(
        red.tramos[tid].tipo == TipoTramo.BOMBA
        for tid, _ in vecinos
        if tid in red.tramos
    )


#: Dos nodos a menos de esto ocupan «el mismo punto»: la tolerancia con que el
#: constructor engancha los extremos de los tramos a los nodos (5 cm).
TOL_MISMO_PUNTO = 0.05


def _geometria(red: Red, posiciones: Dict[str, Punto], tolerancia: float) -> List[Problema]:
    """Nodos distintos que ocupan el mismo punto: el enganche falló."""
    celda = max(tolerancia, 1e-9)
    rejilla: Dict[Tuple[int, int], List[str]] = {}
    for nid, (x, y) in posiciones.items():
        if nid not in red.nodos:
            continue
        rejilla.setdefault((int(x // celda), int(y // celda)), []).append(nid)
    pisados: List[str] = []
    # dos subunidades en un hidrante: una válvula para cada una, y sus salidas
    # en el mismo punto a propósito (Ubicar válvulas lo dibuja así). No es un
    # punto digitalizado dos veces: cada salida tiene su válvula desde el
    # mismo nodo de entrada
    entrada_de_valvula: Dict[str, set] = {}
    for t in red.tramos.values():
        if getattr(t, "tipo", None) == TipoTramo.VALVULA:
            entrada_de_valvula.setdefault(t.nodo_fin, set()).add(t.nodo_ini)
            entrada_de_valvula.setdefault(t.nodo_ini, set()).add(t.nodo_fin)

    def hidrante_compartido(a: str, b: str) -> bool:
        return bool(entrada_de_valvula.get(a, set()) & entrada_de_valvula.get(b, set()))

    # dos tuberías por la misma zanja (0.99): la unión de un portalateral y el
    # final de un lateral de la subunidad vecina caen en el mismo punto y no
    # son el mismo nodo. Solo se avisa si uno podría ser la conexión que le
    # falta al otro (ver core.zanja)
    from . import zanja as zanja_mod

    del_nodo: Dict[str, list] = {}
    for t in red.tramos.values():
        tipo = getattr(t.tipo, "value", str(t.tipo))
        for nid, rol in ((t.nodo_ini, "ini"), (t.nodo_fin, "fin")):
            del_nodo.setdefault(nid, []).append((tipo, rol, None))
    orden = {"matriz": 0, "secundaria": 0, "impulsion": 0, "bomba": 0, "valvula": 0,
             "portalateral": 1, "lateral": 2}

    def principal(nid: str) -> str:
        tipos = [t for t, _r, _x in del_nodo.get(nid, [])]
        return min(tipos, key=lambda t: orden.get(t, 3)) if tipos else ""

    vecinos: Dict[str, set] = {}
    for t in red.tramos.values():
        vecinos.setdefault(t.nodo_ini, set()).add(t.nodo_fin)
        vecinos.setdefault(t.nodo_fin, set()).add(t.nodo_ini)

    def podrian_ser_uno(a: str, b: str) -> bool:
        if b in vecinos.get(a, ()):
            return True           # unidos por un tramo de largo cero
        ta = getattr(red.nodos[a].tipo, "value", "")
        tb = getattr(red.nodos[b].tipo, "value", "")
        return (zanja_mod.falta_conexion(principal(b), ta, del_nodo.get(a, []))
                or zanja_mod.falta_conexion(principal(a), tb, del_nodo.get(b, [])))

    # cada nodo contra los de su celda y las ocho vecinas: dos nodos a 1 cm
    # pueden caer a los dos lados del borde de una celda
    for (cx, cy), ids in rejilla.items():
        for a in ids:
            xa, ya = posiciones[a]
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for b in rejilla.get((cx + dx, cy + dy), ()):
                        if b <= a:
                            continue
                        xb, yb = posiciones[b]
                        if (xa - xb) ** 2 + (ya - yb) ** 2 <= tolerancia**2:
                            if hidrante_compartido(a, b) or not podrian_ser_uno(a, b):
                                continue
                            pisados.extend((a, b))
    pisados = sorted(set(pisados))
    if not pisados:
        return []
    return [
        Problema(
            AVISO,
            "nodos_pisados",
            tr("{len_pisados} nodo(s) ocupan el mismo punto que otro").format(len_pisados=len(pisados)),
            tr("Dos nodos encima del uno del otro suelen ser el mismo punto digitalizado dos veces: la red parece conectada en pantalla y no lo está. Revise: {muestra_pisados}.").format(muestra_pisados=_muestra(pisados)),
            nodos=pisados,
        )
    ]


def _longitudes(red: Red, longitudes: Dict[str, float], tolerancia: float) -> List[Problema]:
    """El campo «longitud» contra lo que mide el dibujo."""
    discrepantes = []
    for tid, medida in longitudes.items():
        t = red.tramos.get(tid)
        if t is None or t.es_bomba or not medida:
            continue
        if not t.longitud:
            continue
        if abs(t.longitud - medida) > max(tolerancia, medida * 0.01):
            discrepantes.append(tid)
    if not discrepantes:
        return []
    return [
        Problema(
            AVISO,
            "longitud_discrepante",
            tr("{len_discrepantes} tubería(s) con longitud distinta a la dibujada").format(len_discrepantes=len(discrepantes)),
            tr("El cálculo usa el campo «longitud», no el dibujo. Si movió la línea sin actualizarlo, «Sanear topología» lo vuelve a medir. Son: {muestra_discrepant}.").format(muestra_discrepant=_muestra(discrepantes)),
            tramos=discrepantes,
        )
    ]


def resumen(problemas: Sequence[Problema]) -> str:
    """Una línea con el veredicto."""
    errores = sum(1 for p in problemas if p.bloquea)
    avisos = len(problemas) - errores
    if not problemas:
        return tr("La red no tiene problemas de topología ni de datos: se puede calcular.")
    partes = []
    if errores:
        partes.append(tr("{errores} problema(s) que impiden calcular").format(errores=errores))
    if avisos:
        partes.append(f"{avisos} aviso(s)")
    return " y ".join(partes) + "."
