"""Revisión de la red: los problemas, uno por uno y con sus culpables.

`Red.validar()` devuelve frases para leer antes de calcular. Esto devuelve
objetos: cada problema sabe qué nodos y qué tramos lo causan, así que la
interfaz puede llevar al usuario hasta ellos en el mapa en vez de dejarle una
lista de identificadores que tendría que buscar a mano.

La separación importa porque una red de riego con dos mil emisores no se revisa
leyendo: se revisa saltando de un problema al siguiente.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import hidraulica as hyd
from .red import VALVULAS_RESUELTAS, Red, TipoNodo, TipoTramo, TipoValvula, TIPOS_FUENTE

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
    problemas.extend(_conectividad(red))
    problemas.extend(_datos_faltantes(red))
    problemas.extend(_estructura(red))
    problemas.extend(valvulas(red))
    problemas.extend(gradientes(red, limites_gradiente))
    problemas.extend(metodo_de_perdida(red))
    problemas.extend(presion_nominal(red))
    if posiciones:
        problemas.extend(_geometria(red, posiciones, tolerancia))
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
                "La red no tiene fuente",
                "Sin un reservorio, un punto de captación o una bomba no hay de "
                "dónde salga el agua y el cálculo no puede arrancar. Coloque uno "
                "con «Reservorio» o dibuje la bomba.",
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
                    f"{len(grupo)} fuentes conectadas entre sí",
                    "Entre dos niveles de agua fijos el caudal no lo mandan los "
                    "consumos sino la diferencia de cotas, y eso el cálculo "
                    "rápido no lo resuelve: dará caudal cero sin equivocarse en "
                    "nada, simplemente no es su problema. Use «Calcular con "
                    f"EPANET», que sí lo resuelve. Son: {_muestra(grupo)}.",
                    nodos=list(grupo),
                )
            )
    if len(grupos) > 1:
        salida.append(
            Problema(
                AVISO,
                "varias_fuentes",
                f"Hay {len(grupos)} fuentes independientes",
                "Cada una alimenta su propia parte de la red, sin relación entre "
                "ellas. Si no era la intención, cambie el tipo de las que sobren "
                "a «unión».",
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
            "Ningún nodo consume agua. Si lo que quiere es el trasvase entre las "
            "fuentes, es normal y el caudal lo dará EPANET; el cálculo rápido "
            "dará cero."
        )
    else:
        detalle = (
            "Ningún nodo consume agua, así que todos los caudales saldrán cero. "
            "Ponga el caudal de los emisores o la demanda de los hidrantes."
        )
    return [Problema(AVISO, "sin_consumo", "La red no consume agua", detalle)]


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
                f"{len(sin_extremos)} tramo(s) sin nodo inicial o final",
                "Pasa con las líneas dibujadas con las herramientas de "
                "digitalización de QGIS, que crean el registro con los campos "
                "vacíos. «Sanear topología» los rellena a partir del dibujo. "
                f"Son: {_muestra(sin_extremos)}.",
                tramos=sin_extremos,
            )
        )
    if inexistentes:
        salida.append(
            Problema(
                ERROR,
                "nodo_inexistente",
                f"{len(inexistentes)} tramo(s) apuntan a un nodo que no existe",
                "El nodo se borró y el tramo quedó apuntando al vacío. Vuelva a "
                f"correr «Sanear topología». Son: {_muestra(inexistentes)}.",
                tramos=inexistentes,
            )
        )
    if mismo_nodo:
        salida.append(
            Problema(
                ERROR,
                "tramo_degenerado",
                f"{len(mismo_nodo)} tramo(s) empiezan y terminan en el mismo nodo",
                f"No tienen longitud ni sentido hidráulico. Bórrelos: {_muestra(mismo_nodo)}.",
                tramos=mismo_nodo,
            )
        )
    return salida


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
                f"{len(sueltos)} nodo(s) sin ninguna tubería",
                "No están conectados a nada, así que el cálculo los ignora. "
                f"Bórrelos o conéctelos: {_muestra(sueltos)}.",
                nodos=sueltos,
            )
        )
    if aislados:
        salida.append(
            Problema(
                ERROR,
                "red_partida",
                f"{len(aislados)} nodo(s) están conectados entre sí pero no a la fuente",
                "Es una segunda red flotando aparte: casi siempre son dos "
                "extremos que parecen tocarse en pantalla pero están a unos "
                "centímetros. Acérquese al primero de ellos y compruebe el "
                f"enganche. Empiezan en: {_muestra(aislados)}.",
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
                f"{len(sin_diametro)} tubería(s) sin diámetro interior",
                "Sin diámetro no hay pérdida de carga que calcular. Use "
                "«Predimensionar por velocidad» o rellene «di_mm» a mano. "
                f"Son: {_muestra(sin_diametro)}.",
                tramos=sin_diametro,
            )
        )
    if sin_longitud:
        salida.append(
            Problema(
                ERROR,
                "sin_longitud",
                f"{len(sin_longitud)} tubería(s) sin longitud",
                f"«Sanear topología» la toma del dibujo. Son: {_muestra(sin_longitud)}.",
                tramos=sin_longitud,
            )
        )
    if bombas_sin_curva:
        salida.append(
            Problema(
                ERROR,
                "bomba_sin_curva",
                f"{len(bombas_sin_curva)} bomba(s) sin curva H-Q",
                "Una bomba sin curva no aporta carga. Rellene el campo «curva» o "
                "vuelva a dibujarla con la curva cargada en el panel. "
                f"Son: {_muestra(bombas_sin_curva)}.",
                tramos=bombas_sin_curva,
            )
        )
    if emisores_sin_caudal:
        salida.append(
            Problema(
                AVISO,
                "emisor_sin_caudal",
                f"{len(emisores_sin_caudal)} emisor(es) con caudal cero",
                "No consumen agua, así que la red los ve como un punto de paso. "
                f"Revíselos: {_muestra(emisores_sin_caudal)}.",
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
                "La red tiene mallas (no es ramificada)",
                "EPANET la resuelve sin problema, pero el solver interno y el "
                "dimensionamiento telescópico suponen una red en árbol. Calcule "
                "con EPANET.",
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
                f"{len(repetidos)} par(es) de nodos unidos por más de una tubería",
                "Casi siempre es una línea dibujada dos veces encima de la otra. "
                f"Revise: {_muestra(planos)}.",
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
    ]
    if len(de_paso) >= 5:
        salida.append(
            Problema(
                AVISO,
                "nodo_de_paso",
                f"{len(de_paso)} nodo(s) de paso que no consumen ni derivan",
                "No hacen daño, pero engordan el modelo y el .INP. «Unir tramos» "
                f"funde los dos tramos y borra el nodo. Ejemplos: {_muestra(de_paso)}.",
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
        f"El peor es {peor_id}: {peor_j:.0f} m/km frente a los {peor_tope:.0f} "
        f"que se esperan de una tubería de tipo «{getattr(peor.tipo, 'value', peor.tipo)}»"
    )
    if peor.tuberia is not None:
        detalle += f", con {peor.tuberia.di_mm:g} mm de diámetro interior"
    if peor.velocidad is not None:
        detalle += f" y {peor.velocidad:.2f} m/s"
    detalle += (
        ". La velocidad no lo delata porque crece con D⁻² y el gradiente con "
        "D⁻⁵: una tubería estrecha para su papel puede ir a velocidad correcta "
        "y perder muchísima carga. Suba un diámetro y compruebe."
    )
    return [
        Problema(
            AVISO,
            "gradiente_alto",
            f"{len(culpables)} tubería(s) con un gradiente muy alto para su tipo",
            detalle + f" Afectadas: {_muestra(ids)}.",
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
    lado = "menos" if peor < 0 else "más"
    detalle = (
        f"El peor es {peor_id}, de {tub.di_mm:g} mm interiores: Hazen-Williams da "
        f"un {abs(peor) * 100:.0f}% {lado} de pérdida que Darcy-Weisbach"
    )
    if motivos:
        detalle += f" ({'; '.join(motivos)})"
    detalle += ". "
    if peor < 0:
        detalle += (
            "Queda del lado INSEGURO: con la pérdida subestimada, la presión que "
            "necesita la red también lo está. "
        )
    detalle += (
        "Hazen-Williams se ajustó para tuberías de abastecimiento; en los "
        "laterales de riego el régimen ya no es el suyo. Cambie el método a "
        f"Darcy-Weisbach en el panel y vuelva a calcular. Afectadas: {_muestra(ids)}."
    )
    return [
        Problema(
            AVISO,
            "metodo_fuera_de_rango",
            f"{len(culpables)} tubería(s) fuera del rango de Hazen-Williams",
            detalle,
            tramos=ids,
        )
    ]


def presion_nominal(red: Red) -> List[Problema]:
    """Tuberías que la red somete a más presión de la que dice su clase.

    La de trabajo solo se conoce después de calcular; la de la red parada con
    la bomba en cierre sale de la topología y las cotas, así que se comprueba
    siempre. Ver `presiones`.
    """
    from . import presiones as pres

    try:
        filas = pres.verificar_pn(red)
    except Exception:  # noqa: BLE001  una revisión no puede tumbar la otra
        return []
    salida: List[Problema] = []
    trabajo = [f for f in filas if f.excede_trabajo]
    if trabajo:
        peor = max(trabajo, key=lambda f: f.p_trabajo - f.pn_mca)
        salida.append(
            Problema(
                AVISO,
                "pn_trabajo",
                f"{len(trabajo)} tubería(s) por encima de su presión nominal en marcha",
                f"La peor es {peor.tramo} ({peor.etiqueta}): {peor.p_trabajo:.1f} m "
                f"frente a {peor.pn_mca:.1f} m de su clase. Suba de clase o baje la "
                f"presión con una reductora. Afectadas: "
                f"{_muestra([f.tramo for f in trabajo])}.",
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
                f"{len(parada)} tubería(s) por encima de su presión nominal con la "
                "red parada",
                f"Con las válvulas de sector cerradas y la bomba en cierre no hay "
                f"pérdidas que descuenten nada. La peor es {peor.tramo} "
                f"({peor.etiqueta}): {peor.p_estatica:.1f} m frente a "
                f"{peor.pn_mca:.1f} m. Suba de clase, ponga una reductora o una "
                f"válvula de alivio, o arranque y pare la bomba con los sectores "
                f"abiertos. Afectadas: {_muestra([f.tramo for f in parada])}.",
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
    ]
    if no_resueltas:
        tipos = sorted({t.valvula.value for t in no_resueltas})
        problemas.append(
            Problema(
                AVISO,
                "valvula_no_resuelta",
                f"{len(no_resueltas)} válvula(s) que el solver interno calcula como "
                "abiertas",
                f"Son de tipo {', '.join(tipos)}, y este solver solo resuelve PRV, "
                "PBV y TCV sobre una red ramificada. Van al .INP con su tipo y su "
                "consigna, así que **calcule con EPANET** para verlas actuar: aquí "
                "el resultado sale como si estuvieran abiertas del todo.",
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
                f"{len(forzadas)} válvula(s) de control de caudal (FCV) por debajo "
                "del caudal que les llega",
                f"Por {peor[0]} pasan {peor[1]:.2f} L/s y su consigna son "
                f"{peor[2]:.2f} L/s. EPANET la haría actuar y, con demanda fija, "
                "recortar el caudal deja aguas abajo una demanda que no se puede "
                "atender: el motor responde con presiones absurdas, de millones de "
                "metros en negativo. Suba la consigna hasta el caudal de diseño del "
                "sector, o baje el caudal que pide ese ramal.",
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
                f"{len(sostenedoras)} válvula(s) de mantenimiento de presión (PSV) "
                "que sí actuarían",
                f"En {peor[0]} la presión aguas arriba sale {peor[1]:.2f} m y su "
                f"consigna son {peor[2]:.2f} m, así que estrangularía para "
                "sostenerla. Este solver la ha calculado abierta: el resultado de "
                "aguas abajo no es el bueno. Calcule con EPANET.",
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
                f"{len(sin_tipo)} válvula(s) sin tipo",
                "Sin tipo no se puede escribir en el .INP. Elija uno en el "
                f"formulario del tramo: {_muestra(sin_tipo)}.",
                tramos=sin_tipo,
            )
        )
    if pegadas:
        salida.append(
            Problema(
                ERROR,
                "valvula_pegada",
                f"{len(pegadas)} reguladora(s) pegada(s) a un reservorio o tanque",
                "EPANET no admite una PRV, PSV o FCV colgada directamente de un "
                "nivel de agua fijo —la carga ya está impuesta ahí, no hay nada "
                "que regular— y rechaza el archivo entero sin decir cuál es. "
                "Intercale un tramo corto de tubería entre las dos. "
                f"Son: {_muestra(pegadas)}.",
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
                f"{len(repetidas)} nodo(s) con dos reguladoras aguas abajo",
                "Dos PRV o PSV acabando en el mismo punto dejan a EPANET sin "
                f"saber cuál manda la presión, y rechaza el archivo: {detalle}.",
                tramos=[i for _n, ids in repetidas for i in ids],
                nodos=[n for n, _ids in repetidas],
            )
        )
    return salida


def _hay_bomba(red: Red, vecinos) -> bool:
    return any(
        red.tramos[tid].tipo == TipoTramo.BOMBA
        for tid, _ in vecinos
        if tid in red.tramos
    )


def _geometria(red: Red, posiciones: Dict[str, Punto], tolerancia: float) -> List[Problema]:
    """Nodos distintos que ocupan el mismo punto: el enganche falló."""
    celda = max(tolerancia, 1e-9)
    rejilla: Dict[Tuple[int, int], List[str]] = {}
    for nid, (x, y) in posiciones.items():
        if nid not in red.nodos:
            continue
        rejilla.setdefault((int(x // celda), int(y // celda)), []).append(nid)
    pisados: List[str] = []
    for clave, ids in rejilla.items():
        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                xa, ya = posiciones[a]
                xb, yb = posiciones[b]
                if (xa - xb) ** 2 + (ya - yb) ** 2 <= tolerancia**2:
                    pisados.extend((a, b))
    pisados = sorted(set(pisados))
    if not pisados:
        return []
    return [
        Problema(
            AVISO,
            "nodos_pisados",
            f"{len(pisados)} nodo(s) ocupan el mismo punto que otro",
            "Dos nodos encima del uno del otro suelen ser el mismo punto "
            "digitalizado dos veces: la red parece conectada en pantalla y no lo "
            f"está. Revise: {_muestra(pisados)}.",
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
            f"{len(discrepantes)} tubería(s) con longitud distinta a la dibujada",
            "El cálculo usa el campo «longitud», no el dibujo. Si movió la línea "
            "sin actualizarlo, «Sanear topología» lo vuelve a medir. "
            f"Son: {_muestra(discrepantes)}.",
            tramos=discrepantes,
        )
    ]


def resumen(problemas: Sequence[Problema]) -> str:
    """Una línea con el veredicto."""
    errores = sum(1 for p in problemas if p.bloquea)
    avisos = len(problemas) - errores
    if not problemas:
        return "La red no tiene problemas de topología ni de datos: se puede calcular."
    partes = []
    if errores:
        partes.append(f"{errores} problema(s) que impiden calcular")
    if avisos:
        partes.append(f"{avisos} aviso(s)")
    return " y ".join(partes) + "."
