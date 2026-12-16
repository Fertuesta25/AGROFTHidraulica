"""Catálogos de tuberías y emisores.

Puro Python: no importa nada de QGIS. Todos los catálogos son editables por el
usuario y se serializan a JSON en la carpeta del proyecto.

Los diámetros salen de las tablas de norma —PVC NTP-ISO 4422, PE NTP-ISO
4427:2008— y no de aproximaciones. Aun así, cada fabricante publica su propia
tabla y hay tolerancias: contrástela con la del proveedor antes de firmar un
diseño.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, replace
import re
from typing import Dict, List, Optional, Sequence, Tuple

from .hidraulica import G as hyd_G


# ---------------------------------------------------------------------------
# Tuberías
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Tuberia:
    """Un diámetro comercial concreto."""

    material: str           # "PVC", "PE", "HDPE", "HG"
    clase: str              # "C-10", "PN-4", "SCH-40"
    nominal: str            # etiqueta comercial: '2"', "32 mm"
    de_mm: float            # diámetro exterior
    di_mm: float            # diámetro interior (el que manda en hidráulica)
    pn_bar: float           # presión nominal de trabajo
    c_hw: float             # coeficiente Hazen-Williams
    rug_mm: float           # rugosidad absoluta para Darcy-Weisbach
    costo: float = 0.0      # costo por metro instalado, en moneda del proyecto
    espesor_mm: float = 0.0  # pared; informativo, el que manda es di_mm
    #: Relación de dimensiones DN/e. Solo la llevan las de polietileno de
    #: norma: es lo que fija el espesor, y de ella y la resina sale la presión.
    sdr: float = 0.0

    @property
    def di_m(self) -> float:
        return self.di_mm / 1000.0

    @property
    def area_m2(self) -> float:
        return math.pi * self.di_m**2 / 4.0

    def velocidad(self, q_m3s: float) -> float:
        """Velocidad media para un caudal dado, en m/s."""
        return abs(q_m3s) / self.area_m2

    def etiqueta(self) -> str:
        return f"{self.material} {self.clase} {self.nominal}"

    def detalle(self) -> str:
        """La etiqueta más lo que hace falta para reconocerla en obra."""
        partes = [self.etiqueta(), f"DI {self.di_mm:g} mm"]
        if self.espesor_mm:
            partes.append(f"e {self.espesor_mm:g} mm")
        if self.sdr:
            partes.append(f"SDR {self.sdr:g}")
        return "  ·  ".join(partes)


@dataclass
class CatalogoTuberias:
    nombre: str
    tuberias: List[Tuberia] = field(default_factory=list)

    def ordenado(self) -> List[Tuberia]:
        """De menor a mayor diámetro interno."""
        return sorted(self.tuberias, key=lambda t: t.di_mm)

    def por_material(self, material: str) -> List[Tuberia]:
        return [t for t in self.ordenado() if t.material.upper() == material.upper()]

    def materiales(self) -> List[str]:
        """Los materiales del catálogo, en el orden en que aparecen."""
        fuera: List[str] = []
        for t in self.tuberias:
            if t.material not in fuera:
                fuera.append(t.material)
        return fuera

    def presiones(self, material: str) -> List[float]:
        """Presiones nominales disponibles para ese material, de menor a mayor."""
        return sorted({t.pn_bar for t in self.por_material(material)})

    def filtrar(
        self, material: Optional[str] = None, pn_bar: Optional[float] = None
    ) -> List[Tuberia]:
        """Las tuberías de ese material y esa presión, por diámetro creciente.

        `pn_bar` es la presión **exacta** de la clase, no un mínimo: quien elige
        PN 10 quiere el catálogo de PN 10, no también el de PN 16. El
        dimensionamiento automático trabaja dentro de esa lista, de modo que
        nunca propone una tubería de otra clase que la que se compró.
        """
        salida = self.por_material(material) if material else self.ordenado()
        if pn_bar is not None:
            salida = [t for t in salida if abs(t.pn_bar - pn_bar) < 1e-9]
        return salida

    def menor_que_cumpla_velocidad(
        self,
        q_m3s: float,
        v_max: float,
        material: Optional[str] = None,
        pn_bar: Optional[float] = None,
    ) -> Optional[Tuberia]:
        """Diámetro comercial más pequeño con v <= v_max."""
        candidatas = self.filtrar(material, pn_bar)
        for t in candidatas:
            if t.velocidad(q_m3s) <= v_max:
                return t
        return None

    def to_json(self) -> str:
        return json.dumps(
            {"nombre": self.nombre, "fabrica": FABRICA,
             "tuberias": [asdict(t) for t in self.tuberias]},
            indent=2,
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, texto: str) -> "CatalogoTuberias":
        d = json.loads(texto)
        tuberias = [Tuberia(**t) for t in d["tuberias"]]
        # un catálogo guardado antes de que la fábrica trajera las cintas
        # (0.96) las recibe; uno ya al día no: si se borraron, se respeta
        if int(d.get("fabrica", 1) or 1) < FABRICA:
            claves = {(t.material, t.clase, t.nominal) for t in tuberias}
            tuberias += [t for t in _tuberias_cintas()
                         if (t.material, t.clase, t.nominal) not in claves]
        return cls(nombre=d["nombre"], tuberias=tuberias)


#: Lo que la fábrica trae en los catálogos: 1 hasta la 0.95; 2 con las cintas
#: Rivulis T-Tape y Ro-Drip (0.96). Va en el JSON: un catálogo guardado con
#: un número menor recibe al abrirse lo que vino después.
FABRICA = 2


# ---------------------------------------------------------------------------
# Tablas normalizadas
# ---------------------------------------------------------------------------
#
# Los diámetros salen de las tablas de norma, no de aproximaciones. Se
# transcribieron y se comprobaron con tres controles independientes antes de
# entrar aquí; el detalle está en el README.

#: PVC rígido a presión, **NTP-ISO 4422**.
#:
#: Se transcriben **el diámetro interior y el espesor**, los dos, aunque con el
#: exterior sobre uno de ellos. Esa redundancia es justamente el control: la
#: tabla publica los tres números y `DE - 2e = DI` tiene que cumplirse en las
#: 58 filas, así que un dígito mal en cualquiera de ellos la rompe.
#:
#: Calcular el interior a partir del espesor habría sido más corto y habría
#: dejado la comprobación sin valor: la igualdad se cumpliría sola, viniera el
#: espesor bien o mal leído. Se probó, y una prueba que cambiaba un espesor a
#: propósito seguía en verde.
#:
#: Las cuatro series se nombran por su clase, que es como se piden en obra:
#: C-5, C-7.5, C-10 y C-15, con la presión nominal en bar del mismo número.
#: (pulgadas, DE, {clase: (DI, espesor)})
PVC_ISO_4422 = [
    ('1/2"',    20.0, {"C-15": (17.0, 1.5)}),
    ('3/4"',    25.0, {"C-15": (21.4, 1.8)}),
    ('1"',      32.0, {"C-10": (28.8, 1.6), "C-15": (27.4, 2.3)}),
    ('1 1/4"',  40.0, {"C-7.5": (37.0, 1.5), "C-10": (36.2, 1.9), "C-15": (34.4, 2.8)}),
    ('1 1/2"',  50.0, {"C-7.5": (46.2, 1.9), "C-10": (45.2, 2.4), "C-15": (43.0, 3.5)}),
    ('2"',      63.0, {"C-5": (59.8, 1.6), "C-7.5": (58.4, 2.3), "C-10": (57.0, 3.0),
                       "C-15": (54.2, 4.4)}),
    ('2 1/2"',  75.0, {"C-5": (71.2, 1.9), "C-7.5": (69.4, 2.8), "C-10": (67.8, 3.6),
                       "C-15": (64.4, 5.3)}),
    ('3"',      90.0, {"C-5": (85.6, 2.2), "C-7.5": (83.4, 3.3), "C-10": (81.4, 4.3),
                       "C-15": (77.4, 6.3)}),
    ('4"',     110.0, {"C-5": (104.6, 2.7), "C-7.5": (102.0, 4.0), "C-10": (99.4, 5.3),
                       "C-15": (94.6, 7.7)}),
    ('5 1/2"', 140.0, {"C-5": (133.0, 3.5), "C-7.5": (129.8, 5.1), "C-10": (126.6, 6.7),
                       "C-15": (120.4, 9.8)}),
    ('6"',     160.0, {"C-5": (152.0, 4.0), "C-7.5": (148.4, 5.8), "C-10": (144.6, 7.7),
                       "C-15": (137.6, 11.2)}),
    ('8"',     200.0, {"C-5": (190.2, 4.9), "C-7.5": (185.4, 7.3), "C-10": (180.8, 9.6),
                       "C-15": (172.0, 14.0)}),
    ('10"',    250.0, {"C-5": (237.6, 6.2), "C-7.5": (231.8, 9.1), "C-10": (226.2, 11.9),
                       "C-15": (215.0, 17.5)}),
    ('12"',    315.0, {"C-5": (299.6, 7.7), "C-7.5": (292.2, 11.4), "C-10": (285.0, 15.0),
                       "C-15": (271.0, 22.0)}),
    ('14"',    355.0, {"C-5": (337.6, 8.7), "C-7.5": (329.2, 12.9), "C-10": (321.2, 16.9),
                       "C-15": (305.4, 24.8)}),
    ('16"',    400.0, {"C-5": (380.4, 9.8), "C-7.5": (371.0, 14.5), "C-10": (361.8, 19.1),
                       "C-15": (344.0, 28.0)}),
    ('18"',    450.0, {"C-5": (428.0, 11.0), "C-7.5": (417.4, 16.3), "C-10": (407.0, 21.5),
                       "C-15": (387.2, 31.4)}),
]

#: Presión nominal de cada clase de PVC, en bar.
PN_CLASE_PVC = {"C-5": 5.0, "C-7.5": 7.5, "C-10": 10.0, "C-15": 15.0}

#: Polietileno de alta densidad, **NTP-ISO 4427:2008**.
#:
#: La tabla se indexa por **SDR** y no por presión nominal, porque el espesor
#: depende solo del diámetro y de la relación de dimensiones: PE 80 y PE 100
#: comparten exactamente los mismos espesores, y lo único que cambia es la
#: presión que aguanta cada uno. Verlo así tiene dos ventajas. La tabla se
#: escribe una vez en lugar de dos, y —lo que importa— la tabla publicada de
#: PE 100 sirve de comprobación independiente de la de PE 80: los 155 valores
#: que comparten tienen que coincidir uno a uno, y coinciden.
#:
#: DN -> {SDR: espesor nominal en mm}
PE_ISO_4427 = {
    16:  {9: 2.0, 7.4: 2.3, 6: 3.0},
    20:  {11: 2.0, 9: 2.3, 7.4: 3.0, 6: 3.4},
    25:  {13.6: 2.0, 11: 2.3, 9: 3.0, 7.4: 3.5, 6: 4.2},
    32:  {17: 2.0, 13.6: 2.4, 11: 3.0, 9: 3.6, 7.4: 4.4, 6: 5.4},
    40:  {21: 2.0, 17.6: 2.3, 17: 2.4, 13.6: 3.0, 11: 3.7, 9: 4.5, 7.4: 5.5, 6: 6.7},
    50:  {26: 2.0, 21: 2.4, 17.6: 2.8, 17: 3.0, 13.6: 3.7, 11: 4.6, 9: 5.6,
          7.4: 6.9, 6: 8.3},
    63:  {26: 2.5, 21: 3.0, 17.6: 3.5, 17: 3.8, 13.6: 4.7, 11: 5.8, 9: 7.1,
          7.4: 8.6, 6: 10.5},
    75:  {26: 2.9, 21: 3.6, 17.6: 4.2, 17: 4.5, 13.6: 5.6, 11: 6.8, 9: 8.4,
          7.4: 10.3, 6: 12.5},
    90:  {26: 3.5, 21: 4.3, 17.6: 5.0, 17: 5.4, 13.6: 6.7, 11: 8.2, 9: 10.1,
          7.4: 12.3, 6: 15.0},
    110: {26: 4.2, 21: 5.3, 17.6: 6.2, 17: 6.6, 13.6: 8.1, 11: 10.0, 9: 12.3,
          7.4: 15.1, 6: 18.3},
    125: {26: 4.8, 21: 6.0, 17.6: 7.0, 17: 7.4, 13.6: 9.2, 11: 11.4, 9: 14.0,
          7.4: 17.1, 6: 20.8},
    140: {26: 5.4, 21: 6.7, 17.6: 7.8, 17: 8.3, 13.6: 10.3, 11: 12.7, 9: 15.7,
          7.4: 19.2, 6: 23.3},
    160: {26: 6.2, 21: 7.7, 17.6: 8.9, 17: 9.5, 13.6: 11.8, 11: 14.6, 9: 17.9,
          7.4: 21.9, 6: 26.6},
    180: {26: 6.9, 21: 8.6, 17.6: 10.0, 17: 10.7, 13.6: 13.3, 11: 16.4, 9: 20.1,
          7.4: 24.6, 6: 29.9},
    200: {26: 7.7, 21: 9.6, 17.6: 11.2, 17: 11.9, 13.6: 14.7, 11: 18.2, 9: 22.4,
          7.4: 27.4, 6: 33.2},
    225: {26: 8.6, 21: 10.8, 17.6: 12.5, 17: 13.4, 13.6: 16.6, 11: 20.5, 9: 25.2,
          7.4: 30.8, 6: 37.4},
    250: {26: 9.6, 21: 11.9, 17.6: 13.9, 17: 14.8, 13.6: 18.4, 11: 22.7, 9: 27.9,
          7.4: 34.2, 6: 41.5},
    280: {26: 10.7, 21: 13.4, 17.6: 15.6, 17: 16.6, 13.6: 20.6, 11: 25.4, 9: 31.3,
          7.4: 38.3, 6: 46.5},
    315: {41: 7.7, 33: 9.7, 26: 12.1, 21: 15.0, 17.6: 17.5, 17: 18.7, 13.6: 23.2,
          11: 28.6, 9: 35.2, 7.4: 43.1, 6: 52.3},
    355: {41: 8.7, 33: 10.9, 26: 13.6, 21: 16.9, 17.6: 19.8, 17: 21.1, 13.6: 26.1,
          11: 32.2, 9: 39.7, 7.4: 48.5, 6: 59.0},
    400: {41: 9.8, 33: 12.3, 26: 15.3, 21: 19.1, 17.6: 22.3, 17: 23.7, 13.6: 29.4,
          11: 36.3, 9: 44.7, 7.4: 54.7},
    450: {41: 11.0, 33: 13.8, 26: 17.2, 21: 21.5, 17.6: 25.0, 17: 26.7, 13.6: 33.1,
          11: 40.9, 9: 50.3, 7.4: 61.5},
    500: {41: 12.3, 33: 15.3, 26: 19.1, 21: 23.9, 17.6: 27.8, 17: 29.7, 13.6: 36.8,
          11: 45.4, 9: 55.8},
}

#: Qué presión aguanta cada SDR según la resina, en bar.
#:
#: Sale de PN = 2·σ/(SDR−1) con σ = MRS/C: 8 MPa para el PE 80 y 10 para el
#: PE 100, con C = 1.25. Por eso el mismo tubo sube un escalón de presión al
#: pasar de PE 80 a PE 100, y por eso la tabla de espesores es la misma. Las
#: combinaciones que la norma no publica —PE 100 en SDR 17.6 y en SDR 6— no
#: están, igual que faltan en la tabla del fabricante.
PN_SDR = {
    "PE 80":  {41: 3.2, 33: 4.0, 26: 5.0, 21: 6.0, 17.6: 7.5, 17: 8.0,
               13.6: 10.0, 11: 12.5, 9: 16.0, 7.4: 20.0, 6: 25.0},
    "PE 100": {41: 4.0, 33: 5.0, 26: 6.0, 21: 8.0, 17: 10.0, 13.6: 12.5,
               11: 16.0, 9: 20.0, 7.4: 25.0},
}

#: Tubería de polietileno de pared delgada para laterales de riego. **No es
#: ISO 4427**: la 4427 es tubería de presión y su DN 16 más fino tiene 2 mm de
#: pared, mientras que un lateral de goteo de 16 mm ronda 1.2. Mezclarlas daría
#: al lateral un diámetro interior 1.6 mm menor del real, que en un lateral de
#: 100 m no es un detalle. Van aparte y con su propio nombre.
#: (nominal, DE, DI, PN)
PE_RIEGO = [
    ("12 mm", 12.0, 10.0, 2.5),
    ("16 mm", 16.0, 13.8, 2.5),
    ("20 mm", 20.0, 17.0, 4.0),
    ("25 mm", 25.0, 21.0, 4.0),
    ("32 mm", 32.0, 28.0, 4.0),
    ("40 mm", 40.0, 35.2, 4.0),
]

MATERIAL_PE_RIEGO = "PE riego"

#: Línea de goteo Rivulis Hydro PC / Hydro PCND (la misma manguera para las dos),
#: de la ficha «Rivulis Hydro PC y PCND», Latinoamérica, 31-08-2022, páginas 6
#: y 7. La clase es el espesor de pared en milésimas de pulgada; la presión
#: máxima de trabajo depende de él (3.0 bar con 35 mil, 3.5 bar con más).
#: (nominal, espesor mil, espesor mm, DI mm, DE mm, presión máxima bar)
MATERIAL_HYDRO_PC = "Rivulis Hydro PC"
RIVULIS_HYDRO_PC = [
    ("12 mm", 35, 0.89, 10.4, 12.2, 3.0),
    ("12 mm", 40, 1.02, 10.4, 12.4, 3.5),
    ("16 mm", 35, 0.89, 13.8, 15.6, 3.0),
    ("16 mm", 40, 1.02, 13.8, 15.8, 3.5),
    ("16 mm", 45, 1.14, 13.8, 16.1, 3.5),
    ("17 mm", 40, 1.02, 15.3, 17.3, 3.5),
    ("17 mm", 45, 1.14, 15.3, 17.6, 3.5),
    ("17 mm", 47, 1.19, 15.3, 17.7, 3.5),
    ("20 mm", 40, 1.02, 17.6, 19.6, 3.5),
    ("20 mm", 45, 1.14, 17.6, 19.9, 3.5),
    ("20 mm", 47, 1.19, 17.6, 20.0, 3.5),
]
C_HW_PLASTICO = 150.0
RUG_PLASTICO_MM = 0.0015


def _tuberias_pvc() -> List[Tuberia]:
    fuera: List[Tuberia] = []
    for nominal, de, espesores in PVC_ISO_4422:
        for clase, (di, espesor) in espesores.items():
            fuera.append(
                Tuberia(
                    material="PVC",
                    clase=clase,
                    nominal=nominal,
                    de_mm=de,
                    di_mm=di,
                    pn_bar=PN_CLASE_PVC[clase],
                    c_hw=C_HW_PLASTICO,
                    rug_mm=RUG_PLASTICO_MM,
                    espesor_mm=espesor,
                )
            )
    return fuera


def _tuberias_pe() -> List[Tuberia]:
    fuera: List[Tuberia] = []
    for material, por_sdr in PN_SDR.items():
        for dn, espesores in PE_ISO_4427.items():
            for sdr, espesor in espesores.items():
                pn = por_sdr.get(sdr)
                if pn is None:
                    continue          # esa SDR no se publica para esta resina
                fuera.append(
                    Tuberia(
                        material=material,
                        clase=f"PN {pn:g}",
                        nominal=f"{dn:g} mm",
                        de_mm=float(dn),
                        di_mm=round(dn - 2 * espesor, 4),
                        pn_bar=pn,
                        c_hw=C_HW_PLASTICO,
                        rug_mm=RUG_PLASTICO_MM,
                        espesor_mm=espesor,
                        sdr=float(sdr),
                    )
                )
    return fuera


def _tuberias_pe_riego() -> List[Tuberia]:
    return [
        Tuberia(
            material=MATERIAL_PE_RIEGO,
            clase=f"PN {pn:g}",
            nominal=nominal,
            de_mm=de,
            di_mm=di,
            pn_bar=pn,
            c_hw=C_HW_PLASTICO,
            rug_mm=RUG_PLASTICO_MM,
            espesor_mm=round((de - di) / 2.0, 2),
        )
        for nominal, de, di, pn in PE_RIEGO
    ]


def _tuberias_rivulis() -> List[Tuberia]:
    return [
        Tuberia(
            material=MATERIAL_HYDRO_PC,
            clase=f"{mil} mil",
            nominal=nominal,
            de_mm=de,
            di_mm=di,
            pn_bar=pmax,
            c_hw=C_HW_PLASTICO,
            rug_mm=RUG_PLASTICO_MM,
            espesor_mm=esp,
        )
        for nominal, mil, esp, di, de, pmax in RIVULIS_HYDRO_PC
    ]


def _tuberias_cintas() -> List[Tuberia]:
    """Las cintas Rivulis T-Tape y Ro-Drip como tubería lateral (de sus fichas)."""
    from . import cintas_rivulis

    return [Tuberia(c_hw=C_HW_PLASTICO, rug_mm=RUG_PLASTICO_MM, **t)
            for t in cintas_rivulis.tuberias()]


def catalogo_por_defecto() -> CatalogoTuberias:
    """Catálogo de norma: PVC ISO 4422, PE 80 y PE 100 ISO 4427, PE de riego y la
    línea de goteo Rivulis Hydro PC / PCND y las cintas Rivulis T-Tape y Ro-Drip
    de sus fichas.

    Los costos vienen en 0.0: el usuario los carga desde la interfaz o desde un
    CSV antes de usar el criterio de diámetro económico.
    """
    return CatalogoTuberias(
        nombre="PVC ISO 4422 · PE 80 / PE 100 ISO 4427 · PE de riego · Rivulis Hydro PC, "
               "T-Tape y Ro-Drip",
        tuberias=(_tuberias_pe_riego() + _tuberias_rivulis() + _tuberias_cintas()
                  + _tuberias_pvc() + _tuberias_pe()),
    )


# ---------------------------------------------------------------------------
# Emisores
# ---------------------------------------------------------------------------


def precios_al_dia(red, catalogo) -> int:
    """Pone en las tuberías de `red` el precio que hoy tiene el catálogo.

    Una red calculada guarda cada tubería como era al calcular, precio
    incluido. Si los precios se cargan después, el metrado, el diámetro
    económico y la memoria seguían con los viejos (cero, casi siempre) hasta
    recalcular (0.128.0). No toca nada hidráulico: solo el precio, y solo si la
    tubería sigue en el catálogo con el mismo material, clase, nominal y
    diámetro interior. Devuelve cuántos tramos cambiaron.
    """
    from dataclasses import replace

    hoy = {}
    for t in getattr(catalogo, "tuberias", ()):
        hoy[(t.material, t.clase, t.nominal, round(t.di_mm or 0.0, 2))] = t.costo
    cambiados = 0
    for tramo in red.tramos.values():
        tub = getattr(tramo, "tuberia", None)
        if tub is None:
            continue
        costo = hoy.get((tub.material, tub.clase, tub.nominal, round(tub.di_mm or 0.0, 2)))
        if costo is None or abs((tub.costo or 0.0) - costo) < 1e-12:
            continue
        tramo.tuberia = replace(tub, costo=costo)
        cambiados += 1
    return cambiados


def normalizar_separaciones(valores) -> Tuple[float, ...]:
    """Separaciones de fábrica como tupla ordenada, sin repetidas ni no positivas.

    Acepta una lista (del JSON) o un texto «0.20 0.30; 0,50»."""
    if isinstance(valores, str):
        valores = [t.replace(",", ".").strip(".")
                   for t in re.split(r"[\s;/]+|,(?=\s)", valores.strip()) if t]
    salida = set()
    for v in valores or ():
        try:
            x = round(float(v), 3)
        except (TypeError, ValueError):
            continue
        if x > 0:
            salida.add(x)
    return tuple(sorted(salida))


@dataclass(frozen=True)
class Emisor:
    """Emisor caracterizado por su curva q = k * H^x.

    q en L/h, H en m.c.a.  Para autocompensantes x ~ 0 dentro del rango de
    regulación, de modo que q ~ k = caudal nominal.

    Si se le da la **curva del fabricante** (`curva`, pares presión-caudal
    medidos), el caudal sale de ella y no de la fórmula. Es lo que hace falta
    con los autocompensantes: q = k·H^x no sabe describir un emisor que por
    debajo de su presión de arranque entrega una fracción del nominal, en el
    rango regula casi plano y por encima vuelve a subir.
    """

    nombre: str
    tipo: str               # "gotero" | "microaspersor" | "aspersor"
    k: float                # coeficiente de descarga (L/h / m^x)
    x: float                # exponente de descarga
    q_nom_lh: float         # caudal nominal a la presión nominal
    p_nom_mca: float        # presión nominal de trabajo
    p_min_mca: float        # presión mínima admisible
    p_max_mca: float        # presión máxima admisible
    radio_m: float = 0.0    # radio de mojado (0 para goteros)
    cv: float = 0.0         # coeficiente de variación de fabricación
    costo: float = 0.0
    #: Curva del fabricante: pares (presión m.c.a., caudal L/h) de UN emisor,
    #: de menor a mayor presión. Vacía: manda q = k·H^x.
    curva: Tuple[Tuple[float, float], ...] = ()
    #: Montaje del aspersor sobre su estaca: altura de la boquilla sobre el
    #: lateral y el tubo que los une (microtubo), con sus accesorios. Las
    #: presiones de arriba son las de la BOQUILLA, como en la ficha. Para el
    #: cálculo se usa `en_lateral()`, el mismo emisor visto desde el lateral.
    altura_m: float = 0.0
    tubo_largo_m: float = 0.0
    tubo_di_mm: float = 0.0
    tubo_k: float = 0.0
    #: True en el emisor que ya devolvió `en_lateral()` (no se aplica dos veces)
    referido_lateral: bool = False
    #: Separaciones entre goteros con que se fabrica la línea, m (una cinta o
    #: una manguera con el gotero integrado). Vacía en un gotero de botón, que
    #: se pincha donde se quiera.
    separaciones_m: Tuple[float, ...] = ()

    def __post_init__(self):
        # del JSON llega como lista de listas; se guarda como tupla ordenada
        # para que el emisor siga siendo inmutable y comparable
        object.__setattr__(self, "curva", normalizar_curva(self.curva))
        object.__setattr__(self, "separaciones_m", normalizar_separaciones(self.separaciones_m))

    def separacion_cercana(self, deseada: float) -> float:
        """La separación de fábrica más cercana a la deseada; 0 si no tiene."""
        if not self.separaciones_m:
            return 0.0
        return min(self.separaciones_m, key=lambda s: (abs(s - deseada), s))

    @property
    def tiene_curva(self) -> bool:
        return len(self.curva) >= 2

    def caudal_lh(self, presion_mca: float) -> float:
        """Caudal a una presión dada.

        Con curva del fabricante, interpolación lineal entre sus puntos. Por
        debajo del primero el emisor se trata como un orificio (q ∝ √H) y por
        encima del último se prolonga con el exponente de su último tramo.

        Sin curva, en un autocompensante, por encima de p_min entrega su
        caudal nominal. Por debajo deja de regular y se comporta como un
        emisor turbulento, así que se aproxima con q = q_nom * sqrt(P / p_min):
        con x = 0 la fórmula general devolvería el nominal incluso a presión
        casi nula, que es físicamente imposible.
        """
        if presion_mca <= 0:
            return 0.0
        if self.tiene_curva:
            return _caudal_de_curva(self.curva, presion_mca)
        if self.autocompensante:
            if presion_mca >= self.p_min_mca or self.p_min_mca <= 0:
                return self.q_nom_lh
            return self.q_nom_lh * math.sqrt(presion_mca / self.p_min_mca)
        return self.k * presion_mca**self.x

    def exponente_local(self, presion_mca: Optional[float] = None) -> float:
        """dln q / dln H a esa presión: el x que de verdad tiene el emisor ahí.

        Sin curva es el x de la fórmula. Con curva sale del tramo que contiene
        la presión (por defecto la nominal): un autocompensante da casi 0 en
        su rango y 0.5 o más por debajo de su arranque.
        """
        if not self.tiene_curva:
            return self.x
        h = self.p_nom_mca if presion_mca is None else presion_mca
        pares = [(a, b) for a, b in self.curva if a > 0 and b > 0]
        if len(pares) < 2:
            return self.x
        for (h1, q1), (h2, q2) in zip(pares, pares[1:]):
            if h <= h2 or (h2, q2) == pares[-1]:
                if h2 <= h1:
                    continue
                return max(0.0, math.log(q2 / q1) / math.log(h2 / h1))
        return self.x

    def rango_regulacion(self, tolerancia: float = 0.05) -> Optional[Tuple[float, float]]:
        """Presiones entre las que la curva no se aparta del nominal más que
        `tolerancia`. None sin curva o si nunca entra en esa franja."""
        if not self.tiene_curva or self.q_nom_lh <= 0:
            return None
        bajo, alto = self.q_nom_lh * (1 - tolerancia), self.q_nom_lh * (1 + tolerancia)
        h_max = max(h for h, _q in self.curva)
        dentro = []
        pasos = 400
        for i in range(1, pasos + 1):
            h = h_max * i / pasos
            q = self.caudal_lh(h)
            if bajo <= q <= alto:
                dentro.append(h)
        if not dentro:
            return None
        return min(dentro), max(dentro)

    def presion_para(self, q_lh: float) -> float:
        """Presión necesaria para un caudal dado (inversa de la curva)."""
        if self.tiene_curva and q_lh > 0:
            for (h1, q1), (h2, q2) in zip(self.curva, self.curva[1:]):
                if q1 <= q_lh <= q2 and q2 > q1:
                    return h1 + (h2 - h1) * (q_lh - q1) / (q2 - q1)
        if self.x <= 0 or q_lh <= 0:
            return self.p_nom_mca
        return (q_lh / self.k) ** (1.0 / self.x)

    @property
    def autocompensante(self) -> bool:
        return self.x < 0.15

    @property
    def q_nom_m3s(self) -> float:
        return self.q_nom_lh / 1000.0 / 3600.0

    def escalado(self, q_nom_lh: float) -> "Emisor":
        """El mismo emisor con otro caudal nominal.

        Como q = k·H^x, multiplicar k por la razón de caudales desplaza la curva
        entera sin cambiar su forma: es la misma familia de emisor con otra
        boquilla. Sirve para dos cosas: cambiar el caudal de un sector sin
        inventarse una curva, y representar un nodo que agrupa N emisores, cuyo
        caudal es N veces el de uno.
        """
        if q_nom_lh <= 0 or self.q_nom_lh <= 0:
            return self
        razon = q_nom_lh / self.q_nom_lh
        if abs(razon - 1.0) < 1e-9:
            return self
        return replace(self, k=self.k * razon, q_nom_lh=q_nom_lh,
                       curva=tuple((h, q * razon) for h, q in self.curva))

    def etiqueta(self) -> str:
        return f"{self.nombre} ({self.q_nom_lh:g} L/h @ {self.p_nom_mca:g} m)"

    # --- montaje sobre estaca ------------------------------------------------
    @property
    def tiene_montaje(self) -> bool:
        return self.altura_m > 0 or (self.tubo_largo_m > 0 and self.tubo_di_mm > 0) \
            or self.tubo_k > 0

    def perdida_montaje(self, q_lh: float) -> float:
        """Lo que se pierde del lateral a la boquilla con ese caudal, m: la
        altura de la estaca más el microtubo (Darcy-Weisbach, PE liso) y sus
        accesorios (K·v²/2g)."""
        if not self.tiene_montaje:
            return 0.0
        total = max(0.0, self.altura_m)
        if self.tubo_di_mm > 0 and q_lh > 0:
            d = self.tubo_di_mm / 1000.0
            q = q_lh / 3_600_000.0
            v = q / (math.pi * d * d / 4.0)
            carga_v = v * v / (2.0 * hyd_G)
            re = v * d / 1.01e-6
            if re < 2000.0:
                f = 64.0 / max(re, 1e-9)
            else:
                f = 0.25 / math.log10(0.0015e-3 / (3.7 * d) + 5.74 / re ** 0.9) ** 2
            total += f * max(0.0, self.tubo_largo_m) / d * carga_v + max(0.0, self.tubo_k) * carga_v
        return total

    def en_lateral(self) -> "Emisor":
        """El mismo emisor visto desde el lateral: presiones nominal, mínima y
        máxima subidas con lo que se pierde en el montaje, y q = k·H^x
        reajustado a la presión en el lateral (o la curva corrida). Con esto
        el cálculo, la tolerancia de la subunidad y la ADT ya cuentan la
        estaca y el microtubo sin tocar nada más."""
        if self.referido_lateral or not self.tiene_montaje:
            return self

        def q_boquilla(h):
            return self.caudal_lh(h)

        lo = self.p_min_mca if self.p_min_mca > 0 else 0.5 * self.p_nom_mca
        hi = self.p_max_mca if self.p_max_mca > lo else 1.5 * self.p_nom_mca
        lo, hi = max(lo, 0.1), max(hi, lo + 0.1)
        xs, ys = [], []
        for i in range(13):
            hb = lo + (hi - lo) * i / 12.0
            q = q_boquilla(hb)
            if q > 0:
                xs.append(math.log(hb + self.perdida_montaje(q)))
                ys.append(math.log(q))
        k, x = self.k, self.x
        if len(xs) >= 2:
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            den = sum((a - mx) ** 2 for a in xs)
            if den > 1e-12:
                x = max(0.0, sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / den)
                k = math.exp(my - x * mx)

        def subir(h):
            return h + self.perdida_montaje(q_boquilla(h)) if h > 0 else h

        curva = tuple((h + self.perdida_montaje(q), q) for h, q in self.curva)
        return replace(self, k=k, x=x, p_nom_mca=subir(self.p_nom_mca),
                       p_min_mca=subir(self.p_min_mca), p_max_mca=subir(self.p_max_mca),
                       curva=curva, referido_lateral=True)


def normalizar_curva(pares) -> Tuple[Tuple[float, float], ...]:
    """Pares (H, q) válidos, ordenados por presión y sin presiones repetidas."""
    limpios = {}
    for par in pares or ():
        try:
            h, q = float(par[0]), float(par[1])
        except (TypeError, ValueError, IndexError):
            continue
        if h < 0 or q < 0 or math.isnan(h) or math.isnan(q):
            continue
        limpios[round(h, 6)] = q
    return tuple(sorted(limpios.items()))


def _caudal_de_curva(curva: Sequence[Tuple[float, float]], h: float) -> float:
    h0, q0 = curva[0]
    if h <= h0:
        if h0 <= 0:
            return q0
        return q0 * math.sqrt(h / h0)
    for (h1, q1), (h2, q2) in zip(curva, curva[1:]):
        if h <= h2:
            return q1 + (q2 - q1) * (h - h1) / (h2 - h1)
    # por encima del último punto: el exponente del último tramo
    (h1, q1), (h2, q2) = curva[-2], curva[-1]
    if h1 > 0 and q1 > 0 and q2 > 0 and h2 > h1:
        x = max(0.0, math.log(q2 / q1) / math.log(h2 / h1))
        return q2 * (h / h2) ** x
    return q2


def leer_curva(texto: str) -> Tuple[List[Tuple[float, float]], List[str]]:
    """Pares (H, q) de un texto pegado de una hoja de cálculo o de un PDF.

    Una pareja por línea, separada por tabulador, punto y coma o espacios;
    admite coma decimal. Las líneas que no son dos números (los títulos) se
    saltan. Devuelve (pares, avisos).
    """
    pares: List[Tuple[float, float]] = []
    saltadas = 0
    for linea in (texto or "").splitlines():
        linea = linea.strip()
        if not linea:
            continue
        trozos = [t for t in re.split(r"[\t; ]+", linea) if t]
        if len(trozos) == 1 and linea.count(",") == 1:
            trozos = linea.split(",")
        try:
            numeros = [float(t.replace(",", ".")) for t in trozos[:2]]
        except ValueError:
            saltadas += 1
            continue
        if len(numeros) < 2:
            saltadas += 1
            continue
        pares.append((numeros[0], numeros[1]))
    avisos = []
    if saltadas:
        avisos.append(f"{saltadas} línea(s) sin dos números se saltaron.")
    return pares, avisos


def problemas_curva(pares, q_nom_lh: float = 0.0) -> List[str]:
    """Lo que impide usar una curva, o la hace sospechosa."""
    curva = normalizar_curva(pares)
    if not pares:
        return []
    if len(curva) < 2:
        return ["La curva necesita al menos dos puntos con presión y caudal."]
    salida = []
    if any(q2 < q1 * 0.9 for (_a, q1), (_b, q2) in zip(curva, curva[1:])):
        salida.append(
            "El caudal baja más de un 10 % al subir la presión: revise si las "
            "columnas están en el orden presión, caudal."
        )
    if q_nom_lh > 0:
        q_max = max(q for _h, q in curva)
        if q_max > 20 * q_nom_lh or q_max < 0.2 * q_nom_lh:
            salida.append(
                f"Los caudales de la curva (hasta {q_max:g} L/h) no casan con el "
                f"nominal ({q_nom_lh:g} L/h). ¿Están en L/h y de un solo emisor?"
            )
    return salida


#: Metros de columna de agua por unidad de presión de la ficha.
UNIDADES_PRESION: Dict[str, float] = {
    "m.c.a.": 1.0,
    "bar": 10.1972,
    "kPa": 0.101972,
    "psi": 0.703070,
    "kgf/cm²": 10.0,
}
#: Litros por hora por unidad de caudal de la ficha.
UNIDADES_CAUDAL: Dict[str, float] = {
    "L/h": 1.0,
    "L/s": 3600.0,
    "m3/h": 1000.0,
    "gph": 3.785412,
}

_NUM = r"[+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?"


def leer_ecuacion(texto: str) -> Tuple[Optional[float], Optional[float], str]:
    """k y x de una ecuación q = k·H^x escrita a mano.

    Admite lo que trae una ficha o lo que se escribe deprisa: «q = 0.68·H^0.5»,
    «0,68*h^0,5», «q=2.1 P**0.48», «Q = 1.2·H^(0.46)», «0.95·√H», «2.0» (un
    autocompensante: x = 0) o «3.1·H» (x = 1). La letra de la presión da igual.
    Devuelve (k, x, error); con error, k y x son None.
    """
    t = (texto or "").strip().lower()
    if not t:
        return None, None, "Escriba la ecuación, por ejemplo q = 0.68·H^0.5."
    if "=" in t:
        t = t.split("=", 1)[1]
    t = (t.replace("·", "*").replace("×", "*").replace("**", "^")
          .replace("√", "sqrt").replace(" ", ""))
    # coma decimal: «0,68» → «0.68»; no hay otra coma posible en la fórmula
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"\^\((" + _NUM + r")\)", r"^\1", t)
    var = r"[a-z]+"
    patrones = (
        (rf"^({_NUM})\*?sqrt\(?{var}\)?$", lambda m: (float(m.group(1)), 0.5)),
        (rf"^sqrt\(?{var}\)?\*?({_NUM})$", lambda m: (float(m.group(1)), 0.5)),
        (rf"^({_NUM})\*?{var}\^({_NUM})$", lambda m: (float(m.group(1)), float(m.group(2)))),
        (rf"^{var}\^({_NUM})\*?({_NUM})$", lambda m: (float(m.group(2)), float(m.group(1)))),
        (rf"^({_NUM})\*?{var}$", lambda m: (float(m.group(1)), 1.0)),
        (rf"^({_NUM})$", lambda m: (float(m.group(1)), 0.0)),
    )
    for patron, valores in patrones:
        m = re.match(patron, t)
        if m:
            k, x = valores(m)
            if k <= 0:
                return None, None, "El coeficiente k tiene que ser mayor que cero."
            if x < 0 or x > 1.5:
                return None, None, (
                    f"Un exponente de {x:g} no es de un emisor: va de 0 "
                    "(autocompensante) a 0.5 (orificio) y poco más."
                )
            return k, x, ""
    return None, None, (
        "No entendí la ecuación. Escríbala como q = k·H^x, por ejemplo "
        "q = 0.68·H^0.5 o 2.1*H^0.48."
    )


def k_en_unidades_del_plugin(k: float, x: float, presion: str = "m.c.a.",
                              caudal: str = "L/h") -> float:
    """El k de una ecuación de ficha pasado a q en L/h y H en m.c.a.

    Si la ficha da q [caudal] = k·P^x con P en [presion], con H en metros es
    P = H / fp, así que q_L/h = fq·k·(H / fp)^x = (fq·k / fp^x)·H^x.
    """
    fp = UNIDADES_PRESION.get(presion, 1.0)
    fq = UNIDADES_CAUDAL.get(caudal, 1.0)
    return fq * k / (fp ** x)


def texto_ecuacion(k: float, x: float) -> str:
    return f"q = {k:.4g}·H^{x:.4g}"


def ajustar_ecuacion(pares) -> Optional[Tuple[float, float, float]]:
    """(k, x, R²) de q = k·H^x ajustada a los puntos por mínimos cuadrados.

    El ajuste es lineal en logaritmos, que es como se hace en la ficha. Con un
    autocompensante conviene dar solo los puntos del rango de regulación: con
    los de arranque, el exponente sale alto y no describe ninguno de los dos.
    """
    puntos = [(math.log(h), math.log(q)) for h, q in normalizar_curva(pares) if h > 0 and q > 0]
    if len(puntos) < 2:
        return None
    n = len(puntos)
    mx = sum(a for a, _b in puntos) / n
    my = sum(b for _a, b in puntos) / n
    sxx = sum((a - mx) ** 2 for a, _b in puntos)
    if sxx <= 0:
        return None
    sxy = sum((a - mx) * (b - my) for a, b in puntos)
    x = sxy / sxx
    lnk = my - x * mx
    syy = sum((b - my) ** 2 for _a, b in puntos)
    r2 = 1.0 if syy <= 1e-15 else max(0.0, 1.0 - sum(
        (b - (lnk + x * a)) ** 2 for a, b in puntos) / syy)
    return math.exp(lnk), max(0.0, x), r2


def problemas_emisor(e: Emisor, otros_nombres: Sequence[str] = ()) -> Tuple[List[str], List[str]]:
    """(errores, avisos) de un emisor del catálogo.

    Los errores impiden guardarlo; los avisos se enseñan y se puede seguir.
    """
    errores: List[str] = []
    avisos: List[str] = []
    nombre = (e.nombre or "").strip()
    if not nombre:
        errores.append("Falta el nombre.")
    elif nombre in otros_nombres:
        errores.append(f"Ya hay otro emisor que se llama «{nombre}».")
    if e.q_nom_lh <= 0:
        errores.append("El caudal nominal tiene que ser mayor que cero.")
    if e.p_nom_mca <= 0:
        errores.append("La presión nominal tiene que ser mayor que cero.")
    if e.k <= 0:
        errores.append("El coeficiente k de la ecuación tiene que ser mayor que cero.")
    if not (e.p_min_mca <= e.p_nom_mca <= e.p_max_mca):
        avisos.append(
            f"La presión nominal ({e.p_nom_mca:g} m) no está entre la mínima "
            f"({e.p_min_mca:g} m) y la máxima ({e.p_max_mca:g} m)."
        )
    if e.k > 0 and e.p_nom_mca > 0 and e.q_nom_lh > 0 and not e.tiene_curva \
            and not e.autocompensante:
        q = e.k * e.p_nom_mca ** e.x
        if abs(q - e.q_nom_lh) > 0.05 * e.q_nom_lh:
            avisos.append(
                f"La ecuación da {q:.3g} L/h a la presión nominal y el caudal "
                f"nominal dice {e.q_nom_lh:g} L/h. El cálculo usa la ecuación."
            )
    if e.tiene_curva:
        avisos.extend(problemas_curva(e.curva, e.q_nom_lh))
    return errores, avisos


_FAMILIA_CINTA = re.compile(r"^(Rivulis (?:T-Tape|Ro-Drip))\b")
_CAUDAL_AL_FINAL = re.compile(r"\s+[\d.,]+\s*(?:L/h|l/h|m3/h)\s*$")


def familia_emisor(nombre: str) -> str:
    """El modelo o la línea de un emisor, para filtrar: su nombre sin el caudal
    («Rivulis Hydro PC 1.6 L/h» → «Rivulis Hydro PC»); en las cintas, sin la
    serie tampoco («Rivulis T-Tape 508 (16 mm) 1 L/h» → «Rivulis T-Tape»)."""
    nombre = (nombre or "").strip()
    m = _FAMILIA_CINTA.match(nombre)
    if m:
        return m.group(1)
    return _CAUDAL_AL_FINAL.sub("", nombre).strip() or nombre


@dataclass
class CatalogoEmisores:
    nombre: str
    emisores: List[Emisor] = field(default_factory=list)

    def por_tipo(self, tipo: str) -> List[Emisor]:
        return [e for e in self.emisores if e.tipo == tipo]

    def buscar(self, nombre: str) -> Optional[Emisor]:
        for e in self.emisores:
            if e.nombre == nombre:
                return e
        return None

    def to_json(self) -> str:
        return json.dumps(
            {"nombre": self.nombre, "fabrica": FABRICA,
             "emisores": [asdict(e) for e in self.emisores]},
            indent=2,
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, texto: str) -> "CatalogoEmisores":
        d = json.loads(texto)
        # los catálogos guardados antes de la 0.94 no traen las separaciones de
        # fábrica: un emisor de fábrica con el mismo nombre las presta
        fabrica = None
        emisores = []
        for e in d["emisores"]:
            if "separaciones_m" not in e:
                if fabrica is None:
                    fabrica = {x.nombre: x.separaciones_m for x in _emisores_rivulis()}
                if fabrica.get(e.get("nombre")):
                    e = dict(e, separaciones_m=list(fabrica[e["nombre"]]))
            emisores.append(Emisor(**e))
        if int(d.get("fabrica", 1) or 1) < FABRICA:
            # guardado antes de las cintas (0.96): se le suman las que no tenga
            nombres = {e.nombre for e in emisores}
            emisores += [e for e in _emisores_cintas() if e.nombre not in nombres]
        return cls(nombre=d["nombre"], emisores=emisores)


def catalogo_emisores_por_defecto() -> CatalogoEmisores:
    """Emisores genéricos. Reemplazar por los del proveedor real del proyecto."""
    e: List[Emisor] = []

    # Goteros autocompensantes: q ~ constante en el rango regulado
    for q in (1.6, 2.0, 2.3, 3.0, 3.8, 4.0, 8.0):
        e.append(
            Emisor(
                nombre=f"Gotero AC {q:g} L/h",
                tipo="gotero",
                k=q,
                x=0.0,
                q_nom_lh=q,
                p_nom_mca=15.0,
                p_min_mca=7.0,
                p_max_mca=40.0,
                cv=0.03,
            )
        )

    # Goteros no compensantes (turbulentos): x = 0.5
    for q in (2.0, 4.0, 8.0):
        k = q / (10.0**0.5)   # calibrado para dar q a 10 m.c.a.
        e.append(
            Emisor(
                nombre=f"Gotero NC {q:g} L/h",
                tipo="gotero",
                k=k,
                x=0.5,
                q_nom_lh=q,
                p_nom_mca=10.0,
                p_min_mca=5.0,
                p_max_mca=25.0,
                cv=0.05,
            )
        )

    # Microaspersores
    for q, r, pn in ((35.0, 2.0, 15.0), (50.0, 2.5, 15.0), (70.0, 3.0, 20.0), (95.0, 3.5, 20.0)):
        k = q / (pn**0.5)
        e.append(
            Emisor(
                nombre=f"Microaspersor {q:g} L/h",
                tipo="microaspersor",
                k=k,
                x=0.5,
                q_nom_lh=q,
                p_nom_mca=pn,
                p_min_mca=10.0,
                p_max_mca=30.0,
                radio_m=r,
                cv=0.06,
            )
        )

    # Aspersores (caudales en L/h para mantener la unidad del catálogo)
    for q_m3h, r, pn in ((0.5, 9.0, 25.0), (1.0, 12.0, 30.0), (1.8, 14.0, 30.0), (3.0, 16.0, 35.0)):
        q = q_m3h * 1000.0
        k = q / (pn**0.5)
        e.append(
            Emisor(
                nombre=f"Aspersor {q_m3h:g} m3/h",
                tipo="aspersor",
                k=k,
                x=0.5,
                q_nom_lh=q,
                p_nom_mca=pn,
                p_min_mca=20.0,
                p_max_mca=45.0,
                radio_m=r,
                cv=0.06,
            )
        )

    e.extend(_emisores_rivulis())
    e.extend(_emisores_cintas())
    return CatalogoEmisores(nombre="Emisores genéricos", emisores=e)


def _emisores_cintas() -> List[Emisor]:
    """Goteros de las cintas Rivulis T-Tape y Ro-Drip, uno por serie y caudal."""
    from . import cintas_rivulis

    return [Emisor(**g) for g in cintas_rivulis.goteros()]


#: Goteros de la línea Rivulis Hydro PC y PCND (anti-drenante), de su ficha:
#: caudal y presión mínima de trabajo; la máxima, 3.5 bar (3.0 con pared de
#: 35 mil). La ficha no da presión nominal ni CV: se toma 1 bar y un CV de 0.03,
#: el de los autocompensantes genéricos. La mínima de 0.6 bar vale en 16 y
#: 17 mm; en 12 y 20 mm es 0.75 bar.
#: (nombre, caudal L/h, presión mínima bar)
#: Separaciones entre goteros de la línea Hydro PC / PCND, m: las columnas de la
#: tabla de longitudes máximas de la misma ficha (15 a 100 cm).
RIVULIS_SEPARACIONES = (0.15, 0.20, 0.30, 0.40, 0.50, 0.60, 0.75, 1.00)
RIVULIS_GOTEROS = [
    ("Rivulis Hydro PC 1.05 L/h", 1.05, 0.75),
    ("Rivulis Hydro PC 1.2 L/h", 1.2, 0.6),
    ("Rivulis Hydro PC 1.6 L/h", 1.6, 0.75),
    ("Rivulis Hydro PC 2.2 L/h", 2.2, 0.75),
    ("Rivulis Hydro PC 3.6 L/h", 3.6, 0.75),
    ("Rivulis Hydro PCND 1.05 L/h", 1.05, 0.75),
    ("Rivulis Hydro PCND 1.2 L/h", 1.2, 0.75),
    ("Rivulis Hydro PCND 1.35 L/h", 1.35, 0.6),
    ("Rivulis Hydro PCND 1.6 L/h", 1.6, 0.75),
    ("Rivulis Hydro PCND 1.75 L/h", 1.75, 0.75),
    ("Rivulis Hydro PCND 2.35 L/h", 2.35, 0.75),
    ("Rivulis Hydro PCND 3.6 L/h", 3.6, 0.75),
    ("Rivulis Hydro PCND 3.75 L/h", 3.75, 0.75),
]
BAR_A_MCA = 10.1972


def _emisores_rivulis() -> List[Emisor]:
    return [
        Emisor(
            nombre=nombre,
            tipo="gotero",
            k=q,
            x=0.0,
            q_nom_lh=q,
            p_nom_mca=round(1.0 * BAR_A_MCA, 2),
            p_min_mca=round(p_min * BAR_A_MCA, 2),
            p_max_mca=round(3.5 * BAR_A_MCA, 2),
            cv=0.03,
            separaciones_m=RIVULIS_SEPARACIONES,
        )
        for nombre, q, p_min in RIVULIS_GOTEROS
    ]
