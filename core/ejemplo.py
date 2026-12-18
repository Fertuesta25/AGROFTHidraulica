"""El proyecto de ejemplo: un fundo de 6 ha con 4 subunidades de 1,5 ha.

Aquí solo está el trazado, sin QGIS: dónde va cada cosa y con qué datos. Lo
dibuja `gis.ejemplo` con los mismos generadores que usa el usuario, así que el
ejemplo es una red como cualquier otra y se puede calcular, editar o borrar.

El fundo es un rectángulo de 240 × 250 m (6 ha) partido en cuatro subunidades
de 120 × 125 m (1,5 ha). Cada subunidad es un turno. El agua sale de un
reservorio al oeste, la bomba la impulsa por una matriz que corre por el medio
del fundo, de oeste a este, y de cada derivación baja o sube una secundaria
hasta el hidrante de la subunidad, que está cerca de su centro. El portalateral corre
de oeste a este con el hidrante al centro y los laterales salen a ambos lados.
Desde la 0.141.0 cada subunidad lleva su reductora de presión (PRV) en el
último medio metro de su secundaria, con la consigna que pide su entrada.

El terreno sube suave hacia el norte (1 por ciento) y hacia el este (0,4 por
ciento), para que los turnos no sean idénticos.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

Punto = Tuple[float, float]

#: EPSG del ejemplo: UTM 18S, el de la costa del Perú
EPSG = 32718
#: Esquina suroeste del fundo
X0, Y0 = 420000.0, 8440000.0
ANCHO, ALTO = 240.0, 250.0
COTA_BASE = 400.0
PENDIENTE_NORTE = 0.010
PENDIENTE_ESTE = 0.004

NOMBRE_FUNDO = "Fundo ejemplo"
CULTIVO = "Palto"
#: Separación entre líneas de cultivo (un lateral por línea) y entre goteros
SEPARACION_LATERALES = 2.5
SEPARACION_EMISORES = 0.5
RETIRO_BORDE = SEPARACION_LATERALES / 2.0
EMISOR = "Rivulis Hydro PC 1.6 L/h"
#: Curva de la bomba, caudal en L/s y altura en m
CURVA_BOMBA = "0,29; 3,27; 5.5,23; 8,15"
#: Carga del reservorio sobre su fondo (m de agua)
TIRANTE_RESERVORIO = 1.5
#: Diámetros nominales en PVC clase 7,5
MATRIZ = '2 1/2"'
SECUNDARIA = '2 1/2"'
PN_TUBERIAS = 7.5


def cota(punto: Punto) -> float:
    """La cota del terreno en un punto: un plano inclinado."""
    x, y = punto
    return round(COTA_BASE + PENDIENTE_NORTE * (y - Y0) + PENDIENTE_ESTE * (x - X0), 3)


class Terreno:
    """Se comporta como el muestreador de un DEM, sin raster."""

    def cota(self, punto) -> float:
        return cota((punto.x(), punto.y()))

    def cotas(self, puntos) -> List[float]:
        return [self.cota(p) for p in puntos]

    def pendiente_pct(self, a, b) -> float:
        za, zb = self.cota(a), self.cota(b)
        dx, dy = b.x() - a.x(), b.y() - a.y()
        largo = (dx * dx + dy * dy) ** 0.5
        return 0.0 if largo == 0 else 100.0 * (zb - za) / largo


@dataclass
class Subunidad:
    id: str
    nombre: str
    turno: int
    anillo: List[Punto]
    #: el hidrante, cerca del centro de la subunidad (entre dos líneas de cultivo)
    hidrante: Punto
    #: el portalateral, de oeste a este, con el hidrante al centro
    portalateral: List[Punto]
    #: de la derivación en la matriz al hidrante
    secundaria: List[Punto]

    @property
    def area_ha(self) -> float:
        xs = [p[0] for p in self.anillo]
        ys = [p[1] for p in self.anillo]
        return (max(xs) - min(xs)) * (max(ys) - min(ys)) / 10000.0


@dataclass
class Trazado:
    fundo: List[Punto]
    reservorio: Punto
    bomba: List[Punto]
    matriz: List[List[Punto]]
    subunidades: List[Subunidad] = field(default_factory=list)

    @property
    def area_ha(self) -> float:
        return ANCHO * ALTO / 10000.0

    def turnos(self) -> Dict[str, int]:
        return {s.id: s.turno for s in self.subunidades}


def _rectangulo(x: float, y: float, w: float, h: float) -> List[Punto]:
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def centro_del_portalateral(x_ini: float, x_fin: float) -> float:
    """Dónde pone el generador el hidrante al centro: en el múltiplo de la
    separación entre líneas más cercano a la mitad (`corte_al_centro`)."""
    largo = x_fin - x_ini
    sep = SEPARACION_LATERALES
    s = sep * round(largo / 2.0 / sep)
    return x_ini + min(max(s, sep), largo - sep)


def trazado() -> Trazado:
    """Todo el ejemplo, en coordenadas del EPSG 32718."""
    w, h = ANCHO / 2.0, ALTO / 2.0
    medio = Y0 + h
    # S1 suroeste, S2 sureste, S3 noroeste, S4 noreste
    esquinas = [("S1", X0, Y0), ("S2", X0 + w, Y0), ("S3", X0, medio), ("S4", X0 + w, medio)]
    subunidades = []
    for turno, (ident, x, y) in enumerate(esquinas, start=1):
        x_ini, x_fin = x + RETIRO_BORDE, x + w - RETIRO_BORDE
        cx, cy = centro_del_portalateral(x_ini, x_fin), y + h / 2.0
        subunidades.append(Subunidad(
            id=ident,
            nombre=ident,
            turno=turno,
            anillo=_rectangulo(x, y, w, h),
            hidrante=(cx, cy),
            portalateral=[(x_ini, cy), (x_fin, cy)],
            secundaria=[(cx, medio), (cx, cy)],
        ))
    reservorio = (X0 - 60.0, medio)
    salida = (X0 - 50.0, medio)
    oeste, este = subunidades[0].hidrante[0], subunidades[1].hidrante[0]
    return Trazado(
        fundo=_rectangulo(X0, Y0, ANCHO, ALTO),
        reservorio=reservorio,
        bomba=[reservorio, salida],
        # la matriz se parte en cada derivación: así cada secundaria cuelga de un nodo
        matriz=[[salida, (oeste, medio)], [(oeste, medio), (este, medio)]],
        subunidades=subunidades,
    )


def largo_lateral() -> float:
    """Lo que mide cada lateral: de la mitad de la subunidad al borde."""
    return ALTO / 4.0 - RETIRO_BORDE
