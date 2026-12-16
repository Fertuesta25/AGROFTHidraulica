"""Modelo de datos de la red de riego. Puro Python, sin QGIS.

Es la representación intermedia entre las capas de QGIS y el motor hidráulico
(solver propio o EPANET). Todo lo que el plugin calcula pasa por aquí.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from .bomba import CurvaBomba
from .catalogo import Emisor, Tuberia
from .i18n import tr
from .i18n import tr


class TipoNodo(str, Enum):
    UNION = "union"            # nudo de conexión sin consumo
    EMISOR = "emisor"          # aspersor, microaspersor o gotero
    HIDRANTE = "hidrante"      # entrada a la subunidad, con o sin regulador
    FUENTE = "fuente"          # genérico de carga fija (proyectos anteriores)
    RESERVORIO = "reservorio"  # reservorio, canal o cisterna: riego por gravedad
    BOMBEO = "bombeo"          # pozo o cárcamo del que aspira la bomba
    TANQUE = "tanque"          # depósito con nivel: se llena y se vacía
    VALVULA = "valvula"        # nodo con presión regulada (ver TipoTramo.VALVULA)


#: Nodos que imponen la carga. Todos se comportan igual en el cálculo —fijan el
#: nivel del agua— pero en el INP no son lo mismo: reservorio, fuente y bombeo
#: se escriben como RESERVOIRS y el tanque como TANK, con sus niveles.
TIPOS_FUENTE = (
    TipoNodo.FUENTE,
    TipoNodo.RESERVORIO,
    TipoNodo.BOMBEO,
    TipoNodo.TANQUE,
)

#: Los que van a [RESERVOIRS]. El tanque va aparte.
TIPOS_RESERVORIO = (TipoNodo.FUENTE, TipoNodo.RESERVORIO, TipoNodo.BOMBEO)


def factor_locales(p, tramo) -> float:
    """El porcentaje de pérdidas locales que le toca a este tramo (0 si no se cuentan)."""
    if p is None or not getattr(p, "incluir_perdidas_locales", False):
        return 0.0
    lat = getattr(p, "factor_locales_lateral", -1.0)
    if lat is not None and lat >= 0 and getattr(tramo, "tipo", None) == TipoTramo.LATERAL:
        return float(lat)
    return float(getattr(p, "factor_perdidas_locales", 0.0) or 0.0)


#: Un tramo de conducción de este largo o menos es un niple: no se juzga su velocidad.
LARGO_NIPLE = 1.0


class TipoTramo(str, Enum):
    LATERAL = "lateral"
    PORTALATERAL = "portalateral"
    SECUNDARIA = "secundaria"
    MATRIZ = "matriz"
    IMPULSION = "impulsion"
    BOMBA = "bomba"            # no es tubería: aporta carga en vez de perderla
    VALVULA = "valvula"        # tampoco es tubería: impone una consigna


class TipoValvula(str, Enum):
    """Los siete tipos de válvula de EPANET, con su nombre en el INP.

    En EPANET una válvula es un **tramo**, no un nodo, porque lo que hace es
    imponer una condición entre dos puntos. El plugin la trata igual, de modo
    que el .INP sale correcto y quien lo abra en EPANET ve la misma red.
    """

    PRV = "PRV"    # reductora: limita la presión aguas abajo
    PSV = "PSV"    # sostenedora: mantiene la presión aguas arriba
    PBV = "PBV"    # rotura de carga: impone una pérdida fija
    FCV = "FCV"    # limitadora de caudal
    TCV = "TCV"    # estranguladora: la consigna es el K de pérdida local
    GPV = "GPV"    # de propósito general: sigue una curva de pérdida
    PCV = "PCV"    # de posición: la consigna es el % de apertura (EPANET 2.3+)

    @property
    def nombre(self) -> str:
        """Nombre en castellano, el que se muestra junto a la sigla de EPANET."""
        return {
            TipoValvula.PRV: tr("Válvula Reductora de Presión"),
            TipoValvula.PSV: tr("Válvula de Mantenimiento de Presión"),
            TipoValvula.FCV: tr("Válvula de Control de Caudal"),
            TipoValvula.PBV: tr("Válvula Rompedora de Presión"),
            TipoValvula.TCV: tr("Válvula de Regulación por Estrangulamiento"),
            TipoValvula.GPV: tr("Válvula de Propósito General"),
            TipoValvula.PCV: tr("Válvula de Control Posicional"),
        }[self]

    @property
    def etiqueta(self) -> str:
        """«PRV (Válvula Reductora de Presión)»: la sigla de EPANET y su nombre."""
        return f"{self.value} ({self.nombre})"

    @property
    def unidad_consigna(self) -> str:
        return {
            TipoValvula.PRV: "m.c.a.",
            TipoValvula.PSV: "m.c.a.",
            TipoValvula.PBV: "m",
            TipoValvula.FCV: "L/s",
            TipoValvula.TCV: "K",
            TipoValvula.GPV: "curva",
            TipoValvula.PCV: "% de apertura",
        }[self]


#: El orden en que EPANET presenta las válvulas en sus listas.
ORDEN_VALVULAS = (
    TipoValvula.PRV,
    TipoValvula.PSV,
    TipoValvula.FCV,
    TipoValvula.PBV,
    TipoValvula.TCV,
    TipoValvula.GPV,
    TipoValvula.PCV,
)

#: Las que el solver interno sabe resolver de verdad sobre un árbol. Las demás
#: se exportan al INP igual, pero aquí se calculan como si estuvieran abiertas y
#: se avisa: es preferible a dar un número que parece bueno y no lo es.
VALVULAS_RESUELTAS = (TipoValvula.PRV, TipoValvula.PBV, TipoValvula.TCV)

#: Las que necesitan una curva para hacer algo.
#:
#: La GPV **no funciona sin ella**: su consigna en el INP no es un número sino
#: el identificador de la curva de pérdida, y escribir un número ahí hace que
#: EPANET rechace el archivo entero con «Error 200». La PCV la admite como
#: columna aparte, con la consigna en porcentaje de apertura.
VALVULAS_CON_CURVA = (TipoValvula.GPV, TipoValvula.PCV)


class ModoEmisor(str, Enum):
    """Cómo se representa el emisor en el cálculo hidráulico."""

    DEMANDA_FIJA = "demanda_fija"     # caudal nominal constante
    EMISOR_PRESION = "emisor_presion"  # q = k * H^x (emitter de EPANET)


@dataclass
class Tanque:
    """Depósito con nivel variable, tal como lo define EPANET.

    Los niveles van **medidos desde el fondo**, y la cota del nodo es la del
    fondo: la carga hidráulica es `cota + nivel`. Es el convenio de la sección
    [TANKS] del INP, y respetarlo es lo que hace que el archivo se abra bien en
    EPANET.

    En un cálculo estacionario —el que hace hoy el plugin— un tanque es una
    carga fija en su nivel inicial, exactamente igual que EPANET en una
    simulación de un solo periodo. Los demás niveles y el diámetro no cambian
    nada del resultado: se guardan porque son el tanque, y porque en cuanto haya
    simulación en periodo extendido son justo lo que hace falta.
    """

    nivel_inicial: float = 3.0    # m sobre el fondo
    nivel_min: float = 0.5        # m
    nivel_max: float = 5.0        # m
    diametro: float = 5.0         # m; con sección circular
    volumen_min: float = 0.0      # m3

    @property
    def area_m2(self) -> float:
        import math

        return math.pi * self.diametro**2 / 4.0

    def volumen_util_m3(self) -> float:
        """Lo que se puede sacar entre el nivel máximo y el mínimo."""
        return max(0.0, self.nivel_max - self.nivel_min) * self.area_m2

    def problemas(self) -> List[str]:
        salida: List[str] = []
        if self.diametro <= 0:
            salida.append(tr("el diámetro del tanque tiene que ser positivo"))
        if self.nivel_max <= self.nivel_min:
            salida.append(
                tr("el nivel máximo ({nivel_max:g} m) no está por encima del mínimo ({nivel_min:g} m)").format(nivel_max=self.nivel_max, nivel_min=self.nivel_min)
            )
        if not self.nivel_min <= self.nivel_inicial <= self.nivel_max:
            salida.append(
                tr("el nivel inicial ({nivel_inicial:g} m) queda fuera de la franja {nivel_min:g}–{nivel_max:g} m").format(nivel_inicial=self.nivel_inicial, nivel_min=self.nivel_min, nivel_max=self.nivel_max)
            )
        return salida


@dataclass
class Nodo:
    id: str
    tipo: TipoNodo
    x: float
    y: float
    cota: float = 0.0                     # m.s.n.m., muestreada del DEM
    emisor: Optional[Emisor] = None       # solo si tipo == EMISOR
    demanda_m3s: float = 0.0              # consumo impuesto (modo demanda fija)
    presion_requerida: Optional[float] = None  # m.c.a., para hidrantes regulados
    carga_fija: Optional[float] = None    # m.s.n.m.; define un reservorio
    tanque: Optional[Tanque] = None       # solo si tipo == TANQUE
    etiqueta: str = ""
    #: cuántos emisores reales representa el nodo: más de uno cuando se
    #: agrupan, o en el nodo del lateral equivalente. El `emisor` del nodo ya
    #: viene escalado a ese caudal; esto sirve para hablar de UN emisor
    #: (su caudal, su porcentaje del nominal) y para contarlos
    n_emisores: int = 1

    # --- resultados ---
    presion: Optional[float] = None       # m.c.a.
    carga: Optional[float] = None         # m.s.n.m.
    caudal_emitido_m3s: Optional[float] = None
    #: en el nodo de un lateral equivalente: presión mínima y máxima a lo largo
    #: del lateral, que no tienen por qué estar al final (cuesta abajo, la
    #: mínima suele quedar a mitad de camino)
    presion_min_lat: Optional[float] = None
    presion_max_lat: Optional[float] = None

    @property
    def es_consumo(self) -> bool:
        return self.tipo in (TipoNodo.EMISOR, TipoNodo.HIDRANTE)

    @property
    def caudal_emitido_lh(self) -> float:
        if self.caudal_emitido_m3s is None:
            return 0.0
        return self.caudal_emitido_m3s * 3_600_000.0

    @property
    def caudal_nominal_m3s(self) -> float:
        """Lo que el nodo pide de partida, antes de calcular nada.

        En un emisor manda su caudal nominal, no la demanda escrita en la capa:
        la demanda del emisor la pone el propio emisor. En lo demás —hidrantes,
        tomas— manda la demanda impuesta.
        """
        if self.tipo == TipoNodo.EMISOR and self.emisor is not None:
            return self.emisor.q_nom_m3s
        return self.demanda_m3s

    @property
    def carga_de_fuente(self) -> float:
        """La carga que impone el nodo, en m.s.n.m. Solo tiene sentido en fuentes.

        En un tanque es la cota del fondo más el nivel inicial —el convenio de
        EPANET—, y no la `carga_fija`, que en un tanque no se usa. Va en una sola
        propiedad porque el solver, el INP y la ADT tienen que estar de acuerdo:
        si cada uno lo calculara por su lado, un tanque daría tres alturas.
        """
        if self.tipo == TipoNodo.TANQUE and self.tanque is not None:
            return self.cota + self.tanque.nivel_inicial
        if self.carga_fija is not None:
            return self.carga_fija
        return self.cota


@dataclass
class Tramo:
    id: str
    tipo: TipoTramo
    nodo_ini: str
    nodo_fin: str
    longitud: float                       # m (real, tomada de la geometría)
    tuberia: Optional[Tuberia] = None
    k_local: float = 0.0                  # suma de K de accesorios del tramo
    abierto: bool = True
    etiqueta: str = ""
    #: la subunidad (el polígono) a la que pertenece, del campo `subunidad` de la
    #: capa. Distingue dos portalaterales que salen del mismo hidrante hacia dos
    #: subunidades distintas (una válvula cada una) de las dos ramas de un mismo
    #: portalateral con el hidrante al centro.
    subunidad: str = ""
    # --- solo si tipo == BOMBA ---
    bomba: Optional[CurvaBomba] = None
    velocidad_bomba: float = 1.0          # ajuste relativo de giro
    eficiencia_bomba: float = 0.0         # 0 -> se usa la global del proyecto

    # --- solo si tipo == VALVULA ---
    valvula: Optional[TipoValvula] = None
    #: Lo que la válvula impone. Qué significa depende del tipo: presión aguas
    #: abajo en la PRV, aguas arriba en la PSV, pérdida fija en la PBV, caudal
    #: en la FCV y coeficiente K en la TCV.
    consigna: float = 0.0
    #: Diámetro nominal de la válvula, mm. EPANET lo pide y lo usa para la
    #: pérdida menor; no tiene por qué ser el de la tubería.
    diametro_valvula: float = 0.0
    #: Curva de la válvula, si su tipo la necesita. En la GPV son pares
    #: (caudal L/s, pérdida m); en la PCV, (% de apertura, coeficiente K).
    curva_valvula: List[Tuple[float, float]] = field(default_factory=list)
    #: Factor de Christiansen del tramo: 1 si todo el caudal sale por el final
    #: (lo normal), menos de 1 en un lateral equivalente, donde el caudal se va
    #: repartiendo por el camino entre todos sus emisores. La pérdida de carga
    #: se calcula con la longitud hidráulica, F·L; la longitud real sigue
    #: siendo la del dibujo, que es la que va al metrado.
    factor_salidas: float = 1.0

    @property
    def longitud_hidraulica(self) -> float:
        f = self.factor_salidas if self.factor_salidas and self.factor_salidas > 0 else 1.0
        return self.longitud * min(1.0, f)

    @property
    def es_bomba(self) -> bool:
        return self.tipo == TipoTramo.BOMBA

    @property
    def es_valvula(self) -> bool:
        return self.tipo == TipoTramo.VALVULA

    @property
    def es_tuberia(self) -> bool:
        """Ni bomba ni válvula: lo que de verdad va a la sección [PIPES]."""
        return not self.es_bomba and not self.es_valvula

    @property
    def es_niple(self) -> bool:
        """Trozo de conducción de un metro o menos (un niple, una pieza de unión).

        Su velocidad puede pasar de la máxima sin que importe: con un metro de
        largo la pérdida es despreciable. No se le aplica el criterio de velocidad
        para no llenar los avisos de falsas alarmas (en la uva, Q-Q1 y M-M2 a 2.7 m/s).
        """
        return (self.es_tuberia
                and self.tipo in (TipoTramo.MATRIZ, TipoTramo.SECUNDARIA, TipoTramo.IMPULSION)
                and 0 < (self.longitud or 0.0) <= LARGO_NIPLE + 1e-9)

    @property
    def diametro_valvula_m(self) -> float:
        if self.diametro_valvula > 0:
            return self.diametro_valvula / 1000.0
        return self.tuberia.di_m if self.tuberia else 0.0

    # --- resultados ---
    caudal_m3s: Optional[float] = None
    velocidad: Optional[float] = None
    hf: Optional[float] = None                # pérdida TOTAL, m
    #: Las dos partes de `hf`, por separado. La continua es la de fricción a lo
    #: largo del tubo; la local, la de los accesorios —codos, tes, válvulas—,
    #: sea por su K sumada o por el porcentaje a tanto alzado. Van aparte porque
    #: son magnitudes distintas: el gradiente hidráulico es la primera dividida
    #: por la longitud, y mezclarle la segunda hace que J no cuadre con las
    #: tablas ni con un cálculo a mano.
    hf_continua: Optional[float] = None       # m
    hf_local_m: Optional[float] = None        # m
    grad_hidraulico: Optional[float] = None   # m/km, SOLO de la parte continua

    @property
    def caudal_ls(self) -> float:
        return (self.caudal_m3s or 0.0) * 1000.0

    @property
    def diametro_m(self) -> float:
        return self.tuberia.di_m if self.tuberia else 0.0


@dataclass
class ParametrosProyecto:
    """Ajustes que gobiernan todo el cálculo."""

    nombre: str = "Proyecto de riego"
    modo_emisor: ModoEmisor = ModoEmisor.DEMANDA_FIJA
    # Modelo de demanda de EPANET 2.2: "auto" | "DDA" | "PDA"
    #   DDA: análisis por demanda. El nodo recibe su caudal nominal haya o no
    #        presión para ello; si falta, EPANET lo compensa con presiones
    #        negativas. Es la verificación clásica de diseño.
    #   PDA: análisis dependiente de la presión (fórmula de Wagner). El caudal
    #        se reduce cuando falta presión, que es lo que ocurre en campo, y
    #        coincide con el solver interno.
    #   auto: PDA si los emisores se modelan por presión, DDA si son demanda fija.
    modelo_demanda: str = "auto"
    presion_servicio_min: float = 0.0     # por debajo de esto el nodo no entrega nada
    presion_servicio_req: float = 0.0     # 0 -> se toma la p_min del emisor
    # presión que se le exige a un gotero autocompensante para la ADT y el
    # margen: el mínimo de su rango de compensación más esto (sin pasar de la
    # nominal). Exigirle la nominal sobredimensiona la bomba.
    margen_autocompensante: float = 2.0
    # protección de la conducción frente al golpe de ariete por parada de la
    # bomba: "ninguna" | "ventosas" (trifuncionales anti-golpe) | "calderin" |
    # "calderin_ventosas"
    proteccion_ariete: str = "ninguna"
    # lo más bajo que se admite en la conducción durante el transitorio, m; con
    # él se dimensiona el calderín
    presion_min_transitorio: float = 2.0
    #: golpe de ariete: las subunidades dejan de descargar cuando su presión baja
    #: de `presion_cierre_subunidad` (válvula hidráulica que cierra sin presión o
    #: goteros antidrenantes); si no, siguen vaciando la línea tras la parada
    subunidades_cierran: bool = False
    #: temperatura del agua, °C: viscosidad de Darcy-Weisbach y presión de vapor
    #: del golpe de ariete (0.115.0)
    temperatura_agua: float = 20.0
    #: inercia del grupo de bombeo (bomba + motor), kg·m²; 0 = estimarla (Thorley)
    inercia_grupo: float = 0.0
    #: válvulas de alivio: «nudo=tarado; nudo=tarado», tarado en m c.a. Limitan
    #: la presión de la red parada (`presiones.cargas_estaticas`) (0.129.0)
    valvulas_alivio: str = ""
    #: frecuencia de la red eléctrica, Hz: la del variador a velocidad nominal
    frecuencia_red: float = 60.0
    presion_cierre_subunidad: float = 3.0
    exponente_pda: float = 0.5
    # Criterio de convergencia de EPANET. Su valor por defecto (0.001) está
    # pensado para redes de abastecimiento con caudales en L/s; con emisores de
    # riego, de pocos litros por hora, se detiene antes de tiempo y puede
    # equivocarse en decenas por ciento. Medido: un gotero a 1 m de presión daba
    # 0.956 L/h en vez de los 0.605 que exige la fórmula de Wagner.
    precision_epanet: float = 1e-6
    iteraciones_epanet: int = 500
    # Darcy-Weisbach por defecto: vale para cualquier diámetro y caudal, y
    # Hazen-Williams se sale de rango en laterales y tuberías chicas
    metodo_perdida: str = "DW"            # "HW" | "DW"
    v_max: float = 1.80                   # m/s
    v_min: float = 0.30                   # m/s, para evitar sedimentación
    v_lavado: float = 0.30                # m/s al final del lateral abierto (ASABE EP405)
    tolerancia_caudal: float = 0.10       # 10% -> regla del 20% con x=0.5
    # parte de la variación admisible de la subunidad que se da al lateral; el
    # resto es del portalateral (Keller y Karmeli: 55 / 45)
    reparto_lateral: float = 0.55
    # sin pérdidas locales por defecto: se activan en el panel si se quieren
    incluir_perdidas_locales: bool = False
    factor_perdidas_locales: float = 0.10  # % de hf continua si no hay detalle
    #: en los laterales, otro porcentaje; −1 = el mismo que el resto. En un
    #: lateral los «accesorios» son las inserciones de los emisores, y suele
    #: convenir contarlas aparte (0 % si ya van en la longitud equivalente del
    #: emisor, o el valor del fabricante)
    factor_locales_lateral: float = -1.0
    # bombeo
    eficiencia_bomba: float = 0.70
    eficiencia_motor: float = 0.90
    horas_riego_dia: float = 8.0
    dias_riego_anio: float = 300.0
    tarifa_energia: float = 0.30          # moneda/kWh
    tasa_interes: float = 0.10
    vida_util_anios: int = 20
    # pérdidas singulares del cabezal
    h_filtro_arena: float = 5.0
    h_filtro_malla: float = 3.0
    h_hidrociclon: float = 4.0
    h_fertirriego: float = 2.0
    h_valvulas_cabezal: float = 2.0
    h_medidor: float = 1.0
    margen_seguridad: float = 5.0         # m.c.a. o %, según `margen_seguridad_modo`
    #: "m": metros que se suman a la ADT; "pct": porcentaje de la ADT calculada
    #: (5 % es lo corriente en los libros de cálculo). Los proyectos de antes de
    #: la 0.82.12 lo tenían en metros.
    margen_seguridad_modo: str = "m"
    # uniformidad de emisión de Keller y Karmeli: cuántos emisores mojan cada
    # planta. 1 es el caso más exigente; el diseño agronómico lo actualiza
    emisores_por_planta: int = 1
    crs_epsg: int = 32718                 # UTM 18S por defecto (Perú)


@dataclass
class Red:
    """Grafo de la red. Los ids son cadenas para que casen con EPANET."""

    parametros: ParametrosProyecto = field(default_factory=ParametrosProyecto)
    nodos: Dict[str, Nodo] = field(default_factory=dict)
    tramos: Dict[str, Tramo] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # construcción
    # ------------------------------------------------------------------

    def add_nodo(self, nodo: Nodo) -> Nodo:
        self.nodos[nodo.id] = nodo
        return nodo

    def add_tramo(self, tramo: Tramo) -> Tramo:
        self.tramos[tramo.id] = tramo
        return tramo

    # ------------------------------------------------------------------
    # consultas topológicas
    # ------------------------------------------------------------------

    def adyacencia(self) -> Dict[str, List[Tuple[str, str]]]:
        """nodo -> [(tramo_id, nodo_vecino), ...] considerando solo tramos abiertos."""
        adj: Dict[str, List[Tuple[str, str]]] = {n: [] for n in self.nodos}
        for t in self.tramos.values():
            if not t.abierto:
                continue
            if t.nodo_ini not in adj or t.nodo_fin not in adj:
                continue
            adj[t.nodo_ini].append((t.id, t.nodo_fin))
            adj[t.nodo_fin].append((t.id, t.nodo_ini))
        return adj

    def fuentes(self) -> List[Nodo]:
        return [
            n
            for n in self.nodos.values()
            if n.tipo in TIPOS_FUENTE or n.carga_fija is not None
        ]

    def bombas(self) -> List["Tramo"]:
        return [t for t in self.tramos.values() if t.es_bomba]

    def valvulas(self) -> List["Tramo"]:
        return [t for t in self.tramos.values() if t.es_valvula]

    def tuberias(self) -> List["Tramo"]:
        """Los tramos que son tubería de verdad: los de la sección [PIPES]."""
        return [t for t in self.tramos.values() if t.es_tuberia]

    def reservorios(self) -> List[Nodo]:
        """Los que van a [RESERVOIRS]: carga fija sin volumen."""
        return [
            n
            for n in self.nodos.values()
            if n.tipo in TIPOS_RESERVORIO or (
                n.carga_fija is not None and n.tipo != TipoNodo.TANQUE
            )
        ]

    def tanques(self) -> List[Nodo]:
        return [n for n in self.nodos.values() if n.tipo == TipoNodo.TANQUE]

    def emisores(self) -> List[Nodo]:
        return [n for n in self.nodos.values() if n.tipo == TipoNodo.EMISOR]

    def es_ramificada(self) -> bool:
        """True si el grafo (por componente con fuente) es un árbol."""
        adj = self.adyacencia()
        visitados = set()
        for f in self.fuentes():
            if f.id in visitados:
                continue
            pila = [(f.id, None)]
            comp_nodos = 0
            comp_aristas = set()
            while pila:
                nid, _ = pila.pop()
                if nid in visitados:
                    continue
                visitados.add(nid)
                comp_nodos += 1
                for tid, vec in adj.get(nid, []):
                    comp_aristas.add(tid)
                    if vec not in visitados:
                        pila.append((vec, tid))
            if len(comp_aristas) > comp_nodos - 1:
                return False
        return True

    def nodos_huerfanos(self) -> List[str]:
        """Nodos sin conexión a ninguna fuente."""
        adj = self.adyacencia()
        alcanzables = set()
        pila = [f.id for f in self.fuentes()]
        while pila:
            nid = pila.pop()
            if nid in alcanzables:
                continue
            alcanzables.add(nid)
            for _, vec in adj.get(nid, []):
                if vec not in alcanzables:
                    pila.append(vec)
        return sorted(set(self.nodos) - alcanzables)

    # ------------------------------------------------------------------
    # orientación desde la fuente
    # ------------------------------------------------------------------

    def arbol(self) -> Dict[str, Optional[Tuple[str, str]]]:
        """nodo -> (nodo padre, tramo que los une). La fuente tiene None.

        Da el sentido del agua, que es lo que permite decir qué extremo de un
        tramo está aguas arriba y qué cuelga de él.
        """
        adj = self.adyacencia()
        padre: Dict[str, Optional[Tuple[str, str]]] = {}
        cola: List[str] = []
        for f in self.fuentes():
            if f.id not in padre:
                padre[f.id] = None
                cola.append(f.id)
        i = 0
        while i < len(cola):
            nid = cola[i]
            i += 1
            for tid, vec in adj.get(nid, []):
                if vec not in padre:
                    padre[vec] = (nid, tid)
                    cola.append(vec)
        return padre

    def aguas_abajo(self, nodo_id: str, padre=None) -> List[str]:
        """Nodos que cuelgan del dado, sin incluirlo."""
        padre = padre if padre is not None else self.arbol()
        hijos: Dict[str, List[str]] = {}
        for nid, enlace in padre.items():
            if enlace is not None:
                hijos.setdefault(enlace[0], []).append(nid)
        salida: List[str] = []
        pila = list(hijos.get(nodo_id, []))
        while pila:
            nid = pila.pop()
            salida.append(nid)
            pila.extend(hijos.get(nid, []))
        return salida

    def cadena(self, ids_tramos) -> Optional[Tuple[List[str], str, str]]:
        """Ordena una selección de tramos si forman un camino simple.

        Devuelve (tramos de aguas arriba a aguas abajo, nodo inicial, nodo
        final) o None si la selección se bifurca, está suelta o no cuelga de
        ninguna fuente.
        """
        ids = [t for t in ids_tramos if t in self.tramos]
        if not ids:
            return None
        padre = self.arbol()
        enlaces: Dict[str, Tuple[str, str]] = {}     # arriba -> (tramo, abajo)
        abajos = set()
        for tid in ids:
            t = self.tramos[tid]
            arriba = abajo = None
            for extremo in (t.nodo_ini, t.nodo_fin):
                enlace = padre.get(extremo)
                if enlace is not None and enlace[1] == tid:
                    abajo, arriba = extremo, enlace[0]
            if arriba is None:
                return None
            if arriba in enlaces:
                return None                          # se bifurca
            enlaces[arriba] = (tid, abajo)
            abajos.add(abajo)

        arranques = [a for a in enlaces if a not in abajos]
        if len(arranques) != 1:
            return None                              # suelta o en varios trozos
        orden: List[str] = []
        nodo = arranques[0]
        inicio = nodo
        while nodo in enlaces:
            tid, siguiente = enlaces.pop(nodo)
            orden.append(tid)
            nodo = siguiente
        if enlaces:
            return None                              # quedaron tramos sin encadenar
        return orden, inicio, nodo

    def validar(self) -> List[str]:
        """Chequeos previos al cálculo. Devuelve una lista de problemas.

        Los mensajes son de diagnóstico, no un volcado: se agrupan por causa y
        dicen qué hacer, porque una red de riego puede tener miles de nodos y
        listarlos uno por uno no ayuda a nadie.
        """
        errores: List[str] = []
        fuentes = self.fuentes()

        def muestra(ids, n=5):
            ids = list(ids)
            texto = ", ".join(str(i) for i in ids[:n])
            return texto + (f" (+{len(ids) - n} más)" if len(ids) > n else "")

        # --- fuente ---------------------------------------------------------
        if not fuentes:
            errores.append(
                tr("La red no tiene fuente. Use «Fuente / bombeo» en la pestaña Dibujo "
                "para colocar el punto de captación o el reservorio.")
            )

        # --- tramos mal formados --------------------------------------------
        sin_extremos, extremos_inexistentes, mismo_nodo, sin_longitud, sin_diametro = (
            [],
            [],
            [],
            [],
            [],
        )
        for t in self.tramos.values():
            if not t.nodo_ini or not t.nodo_fin:
                sin_extremos.append(t.id)
            elif t.nodo_ini not in self.nodos or t.nodo_fin not in self.nodos:
                extremos_inexistentes.append(t.id)
            elif t.nodo_ini == t.nodo_fin:
                mismo_nodo.append(t.id)
            # ni la bomba ni la válvula son tubería: no tienen longitud ni
            # diámetro interior que valga, y exigírselos era lo que hacía
            # imposible dibujar una válvula
            if t.longitud <= 0 and t.es_tuberia:
                sin_longitud.append(t.id)
            if t.tuberia is None and t.es_tuberia:
                sin_diametro.append(t.id)

        if sin_extremos:
            errores.append(
                tr("{len_sin_extremos} tramo(s) sin nodo inicial o final: {muestra_sin_extrem}. Ejecute «Sanear topología» en la pestaña Proyecto para engancharlos a los nodos por su geometría.").format(len_sin_extremos=len(sin_extremos), muestra_sin_extrem=muestra(sin_extremos))
            )
        if extremos_inexistentes:
            errores.append(
                tr("{len_extremos_inexi} tramo(s) apuntan a nodos que no existen: {muestra_extremos_i}. Ejecute «Sanear topología».").format(len_extremos_inexi=len(extremos_inexistentes), muestra_extremos_i=muestra(extremos_inexistentes))
            )
        if mismo_nodo:
            errores.append(
                tr("{len_mismo_nodo} tramo(s) empiezan y terminan en el mismo nodo: {muestra_mismo_nodo}.").format(len_mismo_nodo=len(mismo_nodo), muestra_mismo_nodo=muestra(mismo_nodo))
            )
        if sin_longitud:
            errores.append(
                tr("{len_sin_longitud} tramo(s) con longitud nula: {muestra_sin_longit}.").format(len_sin_longitud=len(sin_longitud), muestra_sin_longit=muestra(sin_longitud))
            )
        if sin_diametro:
            errores.append(
                tr("{len_sin_diametro} tramo(s) sin diámetro asignado: {muestra_sin_diamet}. Use «Predimensionar por velocidad» en la pestaña Análisis.").format(len_sin_diametro=len(sin_diametro), muestra_sin_diamet=muestra(sin_diametro))
            )

        # --- bombas -----------------------------------------------------------
        sin_curva, curvas_malas = [], []
        for t in self.bombas():
            if t.bomba is None or t.bomba.vacia:
                sin_curva.append(t.id)
                continue
            problemas = t.bomba.problemas()
            if problemas:
                curvas_malas.append(f"{t.id}: {problemas[0]}")
        if sin_curva:
            errores.append(
                tr("{len_sin_curva} bomba(s) sin curva: {muestra_sin_curva}. Defínala en la pestaña Bomba y vuelva a dibujarla, o escriba el campo «curva» del tramo como «Q,H; Q,H; Q,H» en L/s y m.").format(len_sin_curva=len(sin_curva), muestra_sin_curva=muestra(sin_curva))
            )
        for m in curvas_malas[:3]:
            errores.append(tr("Curva de bomba no válida — {m}").format(m=m))

        # --- tanques ---------------------------------------------------------
        for n in self.tanques():
            if n.tanque is None:
                errores.append(
                    tr("El tanque {n_id} no tiene niveles definidos. Rellene nivel inicial, mínimo y máximo y el diámetro en su formulario.").format(n_id=n.id)
                )
                continue
            for problema in n.tanque.problemas():
                errores.append(tr("Tanque {n_id}: {problema}.").format(n_id=n.id, problema=problema))

        # --- válvulas ---------------------------------------------------------
        errores.extend(self._diagnostico_valvulas(muestra))

        # --- emisores sin modelo ---------------------------------------------
        sin_emisor = [n.id for n in self.emisores() if n.emisor is None]
        if sin_emisor:
            errores.append(
                tr("{len_sin_emisor} nodo(s) marcados como emisor pero sin modelo asignado: {muestra_sin_emisor}.").format(len_sin_emisor=len(sin_emisor), muestra_sin_emisor=muestra(sin_emisor))
            )

        # --- conectividad -----------------------------------------------------
        if fuentes:
            errores.extend(self._diagnostico_conectividad(fuentes, muestra))

        return errores

    def _diagnostico_valvulas(self, muestra) -> List[str]:
        """Lo que EPANET rechaza de una válvula, dicho antes de escribir el INP.

        Los dos casos son suyos, no míos: EPANET da «illegal valve connection to
        tank/reservoir» si una PRV, PSV o FCV cuelga directamente de un nodo de
        carga fija —no tendría nada que regular, la carga ya está impuesta— y
        «PRV/PSV shares same downstream node» cuando dos reguladoras acaban en el
        mismo punto. Saberlo aquí evita un archivo que no abre.
        """
        errores: List[str] = []
        sin_tipo, pegadas, repetidas, sin_curva = [], [], [], []
        de_carga_fija = {
            n.id for n in self.nodos.values()
            if n.tipo in TIPOS_FUENTE or n.carga_fija is not None
        }
        aguas_abajo: Dict[str, List[str]] = {}
        for t in self.valvulas():
            if t.valvula is None:
                sin_tipo.append(t.id)
                continue
            if t.valvula in (TipoValvula.PRV, TipoValvula.PSV, TipoValvula.FCV):
                if t.nodo_ini in de_carga_fija or t.nodo_fin in de_carga_fija:
                    pegadas.append(t.id)
            if t.valvula in (TipoValvula.PRV, TipoValvula.PSV):
                aguas_abajo.setdefault(t.nodo_fin, []).append(t.id)
            if t.valvula == TipoValvula.GPV and len(t.curva_valvula) < 2:
                sin_curva.append(t.id)

        for nodo, ids in aguas_abajo.items():
            if len(ids) > 1:
                repetidas.append(tr("{join_sorted_ids} en {nodo}").format(join_sorted_ids=', '.join(sorted(ids)), nodo=nodo))

        if sin_tipo:
            errores.append(
                tr("{len_sin_tipo} válvula(s) sin tipo: {muestra_sin_tipo}. Elija PRV, PSV, PBV, FCV, TCV, GPV o PCV en el formulario del tramo.").format(len_sin_tipo=len(sin_tipo), muestra_sin_tipo=muestra(sin_tipo))
            )
        if pegadas:
            errores.append(
                tr("{len_pegadas} válvula(s) reguladoras conectadas directamente a un reservorio, tanque o bombeo: {muestra_pegadas}. EPANET no lo admite —la carga ya está impuesta ahí, no hay nada que regular—: intercale un tramo de tubería.").format(len_pegadas=len(pegadas), muestra_pegadas=muestra(pegadas))
            )
        if repetidas:
            errores.append(
                tr("Dos reguladoras comparten el nodo de aguas abajo, y EPANET no sabe cuál manda: {join_repetidas}.").format(join_repetidas='; '.join(repetidas))
            )
        if sin_curva:
            errores.append(
                tr("{len_sin_curva} válvula(s) GPV sin curva de pérdida: {muestra_sin_curva}. En el INP la consigna de una GPV no es un número sino el identificador de su curva, así que sin ella EPANET rechaza el archivo entero. Escriba la curva como «Q,hf; Q,hf; …» en L/s y m, o cambie el tipo de válvula.").format(len_sin_curva=len(sin_curva), muestra_sin_curva=muestra(sin_curva))
            )
        return errores

    def _diagnostico_conectividad(self, fuentes, muestra) -> List[str]:
        """Explica por qué la red no llega desde la fuente, no solo que no llega."""
        adj = self.adyacencia()
        huerfanos = self.nodos_huerfanos()
        if not huerfanos:
            return []

        sueltas = [f for f in fuentes if not adj.get(f.id)]
        total = len(self.nodos)

        # Caso típico: la fuente se colocó como punto suelto y nada la une a la red
        if sueltas and len(huerfanos) >= total - len(fuentes):
            nombres = ", ".join(f.id for f in sueltas)
            return [
                tr("La fuente ({nombres}) no está conectada a ningún tramo, así que los {len_huerfanos} nodos de la red quedan aislados. Dibuje la conducción que la une a la red: pestaña Dibujo → «Tubería de conducción» → «Dibujar tubería», desde la fuente hasta la cabecera del portalateral. Enganche bien los dos extremos (active el autoensamblado de QGIS sobre la capa red_nodos).").format(nombres=nombres, len_huerfanos=len(huerfanos))
            ]

        if sueltas:
            nombres = ", ".join(f.id for f in sueltas)
            return [
                tr("La fuente {nombres} no tiene ningún tramo conectado. Dibuje la tubería de conducción desde ella hasta la red.").format(nombres=nombres),
                tr("{len_huerfanos} de {total} nodos no reciben agua: {muestra_huerfanos}.").format(len_huerfanos=len(huerfanos), total=total, muestra_huerfanos=muestra(huerfanos)),
            ]

        # Hay conducción pero parte de la red quedó suelta
        return [
            tr("{len_huerfanos} de {total} nodos no están conectados a la fuente: {muestra_huerfanos}. Suele ser que un extremo de tubería no llegó a engancharse: ejecute «Sanear topología» y, si sigue, revise esos puntos con el autoensamblado activado.").format(len_huerfanos=len(huerfanos), total=total, muestra_huerfanos=muestra(huerfanos))
        ]

    # ------------------------------------------------------------------
    # agregados
    # ------------------------------------------------------------------

    def caudal_total_m3s(self) -> float:
        """Caudal de diseño: suma de los caudales nominales de los emisores."""
        return sum(n.caudal_nominal_m3s for n in self.nodos.values())

    def resumen_longitudes(self) -> Dict[str, float]:
        """Metros de tubería por etiqueta comercial."""
        out: Dict[str, float] = {}
        for t in self.tuberias():
            if t.tuberia is None:
                continue
            out[t.tuberia.etiqueta()] = out.get(t.tuberia.etiqueta(), 0.0) + t.longitud
        return dict(sorted(out.items()))

    def costo_tuberias(self) -> float:
        return sum((t.tuberia.costo * t.longitud) for t in self.tuberias() if t.tuberia)

    def modelo_demanda_efectivo(self) -> str:
        """Resuelve el ajuste "auto" a DDA o PDA."""
        elegido = (self.parametros.modelo_demanda or "auto").upper()
        if elegido in ("DDA", "PDA"):
            return elegido
        return "PDA" if self.parametros.modo_emisor == ModoEmisor.EMISOR_PRESION else "DDA"

    def presion_requerida_pda(self) -> float:
        """Presión a partir de la cual los nodos entregan su caudal completo.

        EPANET define este valor globalmente en el .INP, así que se toma la
        mayor presión mínima entre los emisores: es el criterio conservador.
        """
        if self.parametros.presion_servicio_req > 0:
            return self.parametros.presion_servicio_req
        minimos = [n.emisor.p_min_mca for n in self.emisores() if n.emisor is not None]
        return max(minimos) if minimos else 7.0

    def limpiar_resultados(self) -> None:
        for n in self.nodos.values():
            n.presion = n.carga = n.caudal_emitido_m3s = None
        for t in self.tramos.values():
            t.caudal_m3s = t.velocidad = t.hf = t.grad_hidraulico = None
            t.hf_continua = t.hf_local_m = None
