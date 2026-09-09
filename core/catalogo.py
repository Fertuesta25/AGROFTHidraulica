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
from typing import List, Optional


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
            {"nombre": self.nombre, "tuberias": [asdict(t) for t in self.tuberias]},
            indent=2,
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, texto: str) -> "CatalogoTuberias":
        d = json.loads(texto)
        return cls(
            nombre=d["nombre"],
            tuberias=[Tuberia(**t) for t in d["tuberias"]],
        )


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


def catalogo_por_defecto() -> CatalogoTuberias:
    """Catálogo de norma: PVC ISO 4422, PE 80 y PE 100 ISO 4427, y PE de riego.

    Los costos vienen en 0.0: el usuario los carga desde la interfaz o desde un
    CSV antes de usar el criterio de diámetro económico.
    """
    return CatalogoTuberias(
        nombre="PVC ISO 4422 · PE 80 / PE 100 ISO 4427 · PE de riego",
        tuberias=_tuberias_pe_riego() + _tuberias_pvc() + _tuberias_pe(),
    )


# ---------------------------------------------------------------------------
# Emisores
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Emisor:
    """Emisor caracterizado por su curva q = k * H^x.

    q en L/h, H en m.c.a.  Para autocompensantes x ~ 0 dentro del rango de
    regulación, de modo que q ~ k = caudal nominal.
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

    def caudal_lh(self, presion_mca: float) -> float:
        """Caudal a una presión dada.

        En un autocompensante, por encima de p_min entrega su caudal nominal.
        Por debajo deja de regular y se comporta como un emisor turbulento, así
        que se aproxima con q = q_nom * sqrt(P / p_min): con x = 0 la fórmula
        general devolvería el nominal incluso a presión casi nula, que es
        físicamente imposible.
        """
        if presion_mca <= 0:
            return 0.0
        if self.autocompensante:
            if presion_mca >= self.p_min_mca or self.p_min_mca <= 0:
                return self.q_nom_lh
            return self.q_nom_lh * math.sqrt(presion_mca / self.p_min_mca)
        return self.k * presion_mca**self.x

    def presion_para(self, q_lh: float) -> float:
        """Presión necesaria para un caudal dado (inversa de la curva)."""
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
        return replace(self, k=self.k * razon, q_nom_lh=q_nom_lh)

    def etiqueta(self) -> str:
        return f"{self.nombre} ({self.q_nom_lh:g} L/h @ {self.p_nom_mca:g} m)"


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
            {"nombre": self.nombre, "emisores": [asdict(e) for e in self.emisores]},
            indent=2,
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, texto: str) -> "CatalogoEmisores":
        d = json.loads(texto)
        return cls(nombre=d["nombre"], emisores=[Emisor(**e) for e in d["emisores"]])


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

    return CatalogoEmisores(nombre="Emisores genéricos", emisores=e)
