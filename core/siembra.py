"""El marco de plantación: dónde va cada línea y dónde va cada planta.

Puro Python, sin QGIS. Lo que hay aquí es la cuenta del replanteo, y se prueba
con números; el recorte contra el lindero, que es lo único que no se puede hacer
a mano sin equivocarse, lo hace GEOS en `gis.siembra`.

Todo se calcula en el **sistema de la línea de referencia**: `u` a lo largo de
las líneas de siembra y `v` a lo ancho. Es el mismo marco girado que usa
`core.sectorizar`, y por eso las cuentas se importan de allí en vez de
repetirse: dos copias de una conversión de coordenadas acaban separándose.

Las dos distancias de arranque se miden desde el borde del marco, que es como se
replantea en campo: se empieza en una esquina del lote y se mide hacia adentro.
La irregularidad del lindero la resuelve después el recorte.

Los dos marcos:

* **Rectangular**: todas las líneas arrancan a la misma distancia, así que las
  plantas quedan alineadas también de través. Es el de las hortalizas y el de
  casi todo lo que va con cinta.
* **Tresbolillo**: las líneas impares se corren media separación, de modo que
  cada planta queda en el centro del hueco de las dos de al lado. Es el de la
  palma y el de los frutales de marco ancho. Aprovecha mejor el suelo y es lo
  que se replantea en campo con la cuerda de tres nudos.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from .geometria import Punto
from .sectorizar import Marco, a_mapa

MARCO_RECTANGULAR = "rectangular"
MARCO_TRESBOLILLO = "tresbolillo"
MARCOS: Tuple[str, ...] = (MARCO_RECTANGULAR, MARCO_TRESBOLILLO)

NOMBRE_MARCO = {
    MARCO_RECTANGULAR: "Rectangular (plantas alineadas)",
    MARCO_TRESBOLILLO: "Tresbolillo (filas alternas desplazadas)",
}

#: Tope de seguridad. Por encima de esto el dibujo deja de ser manejable: una
#: capa con medio millón de puntos no se pinta, no se selecciona y no se
#: guarda en un tiempo razonable. Más vale decirlo antes de empezar.
MAX_PLANTAS = 200_000

#: En un tresbolillo equilátero —el de la cuerda de tres nudos— la separación
#: entre filas es la altura del triángulo: sen(60°) por la separación entre
#: plantas. No se impone, se ofrece: hay tresbolillos rectangulares de sobra.
RELACION_EQUILATERO = math.sqrt(3.0) / 2.0


@dataclass(frozen=True)
class Opciones:
    """Lo que se pide en la ventana."""

    marco: str = MARCO_RECTANGULAR
    #: separación entre líneas de siembra, m
    sep_lineas: float = 9.0
    #: separación entre plantas dentro de la línea, m
    sep_plantas: float = 9.0
    #: del lindero a la primera línea, m
    primera_linea: float = 4.5
    #: del lindero a la primera planta de cada línea, m
    primera_planta: float = 4.5
    cultivo: str = ""
    prefijo: str = "L"

    @property
    def tresbolillo(self) -> bool:
        return self.marco == MARCO_TRESBOLILLO

    @property
    def area_por_planta(self) -> float:
        """m² por planta según el marco. En tresbolillo es la misma cuenta.

        El tresbolillo no mete más plantas en la misma superficie por sí solo:
        lo que hace es repartirlas mejor. Con las mismas dos separaciones, la
        densidad es la misma; lo que cambia es la distancia real entre plantas
        vecinas de filas contiguas, que es mayor.
        """
        return max(1e-9, self.sep_lineas * self.sep_plantas)

    @property
    def densidad_teorica(self) -> float:
        """Plantas por hectárea del marco, sin contar bordes ni recortes."""
        return 10_000.0 / self.area_por_planta

    @property
    def sep_lineas_equilatero(self) -> float:
        """La separación entre filas que haría el tresbolillo equilátero."""
        return self.sep_plantas * RELACION_EQUILATERO

    def problemas(self) -> List[str]:
        fallos: List[str] = []
        if self.marco not in MARCOS:
            fallos.append(f"«{self.marco}» no es un marco de plantación.")
        if self.sep_lineas <= 0:
            fallos.append("La separación entre líneas debe ser mayor que cero.")
        if self.sep_plantas <= 0:
            fallos.append("La separación entre plantas debe ser mayor que cero.")
        if self.primera_linea < 0:
            fallos.append("La distancia a la primera línea no puede ser negativa.")
        if self.primera_planta < 0:
            fallos.append("La distancia a la primera planta no puede ser negativa.")
        return fallos


@dataclass
class SectorElegible:
    """Una subunidad de la capa, tal como se ofrece en la ventana para elegirla.

    Trae ya su marco medido en el sistema de la línea de referencia, que es lo
    que permite contar sin volver a mirar la geometría cada vez que se cambia
    una separación.
    """

    nombre: str
    area_ha: float = 0.0
    cultivo: str = ""
    retiro: float = 0.0
    marco: Optional[Marco] = None
    elegido: bool = False


@dataclass
class LineaPlan:
    """Una línea de siembra en el sistema de la línea de referencia."""

    indice: int
    v: float                       # posición transversal
    us: List[float] = field(default_factory=list)   # dónde va cada planta

    @property
    def plantas(self) -> int:
        return len(self.us)


@dataclass
class Plan:
    """El replanteo completo, antes de recortarlo contra el lindero."""

    lineas: List[LineaPlan] = field(default_factory=list)
    marco: Marco = None
    avisos: List[str] = field(default_factory=list)

    @property
    def plantas(self) -> int:
        return sum(lin.plantas for lin in self.lineas)


def posiciones(minimo: float, maximo: float, primera: float, paso: float,
               desfase: float = 0.0) -> List[float]:
    """Posiciones desde `minimo + primera`, cada `paso`, sin pasarse de `maximo`.

    `desfase` corre el arranque, que es lo único que distingue una fila
    tresbolillo de la de al lado.

    El redondeo se hace con una tolerancia relativa al paso y no absoluta: una
    planta que cae a un milímetro del final del marco está dentro, y con el
    marco medido en coordenadas UTM ese milímetro es ruido de coma flotante.
    """
    arranque = minimo + primera + desfase
    cuantas = cuantas_caben(minimo, maximo, primera, paso, desfase)
    return [arranque + i * paso for i in range(cuantas)]


def cuantas_caben(minimo: float, maximo: float, primera: float, paso: float,
                  desfase: float = 0.0) -> int:
    """Cuántas posiciones habría, sin construirlas.

    Es la misma cuenta que hace `posiciones`, pero sin la lista: contar es una
    división y hacerlo aparte permite saber si un replanteo cabe ANTES de
    reservar memoria para él. Con un marco de cinco kilómetros y cinta de riego
    salen cincuenta millones de posiciones, y construirlas para luego decir que
    son demasiadas son cinco segundos y dos gigas.
    """
    if paso <= 0 or maximo < minimo:
        return 0
    arranque = minimo + primera + desfase
    if arranque > maximo + paso * 1e-9:
        return 0
    return max(0, int(math.floor((maximo - arranque) / paso + 1e-9)) + 1)


def _indices_en(arranque: float, paso: float, minimo: float, maximo: float,
                total: int) -> Tuple[int, int]:
    """Qué tramo de una rejilla ya definida cae dentro de [minimo, maximo]."""
    if paso <= 0 or total <= 0:
        return 0, 0
    desde = max(0, int(math.ceil((minimo - arranque) / paso - 1e-9)))
    hasta = min(total - 1, int(math.floor((maximo - arranque) / paso + 1e-9)))
    return (desde, hasta + 1) if hasta >= desde else (0, 0)


def cabida(marco: Marco, opciones: Opciones,
           base: Optional[Marco] = None) -> Tuple[int, int]:
    """(líneas, plantas) que caben en `marco`, contadas sin replantear.

    Con `base`, la rejilla es la de ese marco mayor y aquí solo se cuenta el
    trozo que cae dentro de `marco`: es lo que le toca a una subunidad de una
    rejilla continua. Sin `base`, es el propio marco el que manda.

    Solo recorre líneas, nunca plantas, así que la ventana puede rehacer la
    cuenta en cada tecla aunque el marco dé cien mil plantas.
    """
    if opciones.problemas():
        return 0, 0
    rejilla = base or marco
    total_v = cuantas_caben(rejilla.v_min, rejilla.v_max,
                            opciones.primera_linea, opciones.sep_lineas)
    v0 = rejilla.v_min + opciones.primera_linea
    desde, hasta = _indices_en(v0, opciones.sep_lineas,
                               marco.v_min, marco.v_max, total_v)
    lineas = plantas = 0
    for i in range(desde, hasta):
        desfase = opciones.sep_plantas / 2.0 if (opciones.tresbolillo and i % 2) else 0.0
        total_u = cuantas_caben(rejilla.u_min, rejilla.u_max,
                                opciones.primera_planta, opciones.sep_plantas, desfase)
        u0 = rejilla.u_min + opciones.primera_planta + desfase
        a, b = _indices_en(u0, opciones.sep_plantas,
                           marco.u_min, marco.u_max, total_u)
        lineas += 1
        plantas += b - a
    return lineas, plantas


def trazar(marco: Marco, opciones: Opciones) -> Plan:
    """El replanteo entero dentro del marco, línea a línea.

    Las líneas se numeran desde el borde `v_min` del marco, que es de donde se
    mide la primera. En tresbolillo, las de índice impar se corren media
    separación de plantas.
    """
    return trazar_en(marco, opciones)


def trazar_en(marco: Marco, opciones: Opciones,
              base: Optional[Marco] = None) -> Plan:
    """El trozo de la rejilla de `base` que cae dentro de `marco`.

    Sin `base` es el replanteo normal del marco. Con ella, la rejilla sigue
    siendo la del conjunto —los índices y las posiciones son los del marco
    grande— y aquí solo se construye lo que cae dentro de esta subunidad. Así una
    rejilla continua no obliga a replantear el camino que hay entre dos lotes,
    que en una finca larga es la mayor parte del rectángulo.
    """
    plan = Plan(marco=marco)
    fallos = opciones.problemas()
    if fallos:
        plan.avisos.extend(fallos)
        return plan

    cuantas = cabida(marco, opciones, base)[1]
    if cuantas > MAX_PLANTAS:
        # se cuenta antes de construir: con un marco grande y cinta de riego,
        # replantear para luego tirarlo deja QGIS colgado varios segundos
        plan.avisos.append(
            f"El marco pedido da {cuantas:,} plantas".replace(",", " ")
            + f", por encima de las {MAX_PLANTAS:,} que el dibujo".replace(",", " ")
            + " aguanta. Dibuje por partes o separe más el marco."
        )
        return plan

    rejilla = base or marco
    total_v = cuantas_caben(rejilla.v_min, rejilla.v_max,
                            opciones.primera_linea, opciones.sep_lineas)
    v0 = rejilla.v_min + opciones.primera_linea
    desde, hasta = _indices_en(v0, opciones.sep_lineas,
                               marco.v_min, marco.v_max, total_v)
    for i in range(desde, hasta):
        desfase = opciones.sep_plantas / 2.0 if (opciones.tresbolillo and i % 2) else 0.0
        total_u = cuantas_caben(rejilla.u_min, rejilla.u_max,
                                opciones.primera_planta, opciones.sep_plantas, desfase)
        u0 = rejilla.u_min + opciones.primera_planta + desfase
        a, b = _indices_en(u0, opciones.sep_plantas,
                           marco.u_min, marco.u_max, total_u)
        plan.lineas.append(
            LineaPlan(
                indice=i + 1,
                v=v0 + i * opciones.sep_lineas,
                us=[u0 + j * opciones.sep_plantas for j in range(a, b)],
            )
        )
    return plan


def marco_union(marcos: Sequence[Marco]) -> Optional[Marco]:
    """El marco que envuelve a todos, en el mismo sistema girado.

    Como todos se midieron con la misma línea de referencia, envolverlos es
    tomar el menor de los mínimos y el mayor de los máximos: la caja de una
    unión es la unión de las cajas. Es lo que hace que una rejilla continua sea
    de verdad continua, porque las líneas se numeran desde un solo borde.
    """
    lista = [m for m in marcos if m is not None]
    if not lista:
        return None
    return Marco(
        u_min=min(m.u_min for m in lista),
        u_max=max(m.u_max for m in lista),
        v_min=min(m.v_min for m in lista),
        v_max=max(m.v_max for m in lista),
    )


def cuenta_de_sectores(
    marcos: Sequence[Marco], opciones: Opciones, continua: bool = True
) -> Tuple[int, int]:
    """(líneas, plantas) de varias subunidades, para enseñarlo antes de dibujar.

    Con rejilla continua la rejilla es la del marco común y cada subunidad cuenta
    el trozo que le toca; con rejilla por subunidad, cada una lleva la suya.

    Sigue siendo una cota superior, como con una sola: ninguna subunidad llena
    su rectángulo. Y si dos subunidades vecinas tienen los rectángulos solapados
    —que es lo normal en cuanto el lindero no es recto— la zona común se cuenta
    dos veces. Por eso la ventana dice «hasta».
    """
    lista = [m for m in marcos if m is not None]
    if not lista:
        return 0, 0
    base = marco_union(lista) if continua else None
    lineas = plantas = 0
    for marco in lista:
        lin, p = cabida(marco, opciones, base)
        lineas += lin
        plantas += p
    return lineas, plantas


def cuenta_aproximada(marco: Marco, opciones: Opciones) -> Tuple[int, int]:
    """(líneas, plantas) que saldrían, para enseñarlo antes de dibujar.

    Es el marco entero, sin recortar: el lote nunca llena su rectángulo, así que
    lo que salga de verdad será menos. La ventana lo dice con «hasta».
    """
    return cabida(marco, opciones)


def extremos_en_mapa(
    v: float, marco: Marco, origen: Punto, angulo: float
) -> Tuple[Punto, Punto]:
    """Los dos extremos de una línea de siembra, ya en coordenadas de mapa."""
    return (
        a_mapa((marco.u_min, v), origen, angulo),
        a_mapa((marco.u_max, v), origen, angulo),
    )


def plantas_en_mapa(
    linea: LineaPlan, origen: Punto, angulo: float
) -> List[Punto]:
    """Las plantas de una línea, en coordenadas de mapa."""
    return [a_mapa((u, linea.v), origen, angulo) for u in linea.us]


def densidad(plantas: int, area_ha: float) -> float:
    """Plantas por hectárea REALES: las contadas sobre la superficie del lote.

    No es la del marco. Entre el retiro del borde y lo que se pierde al recortar
    contra un lindero irregular, la diferencia con la teórica llega al 10 % en
    un lote pequeño, y es esta la que manda en la dosis y en el caudal.
    """
    if area_ha <= 0:
        return 0.0
    return plantas / area_ha


def resumen(plantas: int, lineas: int, area_ha: float, opciones: Opciones,
            sectores: int = 1) -> str:
    """Una línea para el panel, con lo que de verdad se dibujó."""
    real = densidad(plantas, area_ha)
    texto = (
        f"{plantas:,} plantas".replace(",", " ")
        + f" en {lineas} línea(s)"
        + (f" de {sectores} subunidades" if sectores > 1 else "")
        + f", marco {opciones.sep_plantas:g} × {opciones.sep_lineas:g} m"
    )
    if area_ha > 0:
        texto += (
            f" sobre {area_ha:.2f} ha: {real:,.0f} plantas/ha".replace(",", " ")
            + f" (el marco daría {opciones.densidad_teorica:,.0f})".replace(",", " ")
        )
    return texto
