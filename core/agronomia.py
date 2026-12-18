"""Diseño agronómico: del cultivo al caudal del emisor.

Es el paso que faltaba. Hasta aquí el plugin arrancaba con el emisor ya
elegido —«goteros de 4 L/h cada 0.5 m»—, que es justo la conclusión del diseño
agronómico, no su punto de partida. Este módulo hace el camino completo:

    ETo → ETc → ETc localizada → necesidades netas → necesidades totales
        → dosis por planta → tiempo de riego → nº de emisores y caudal
        → turnos que caben en la jornada → caudal del cabezal

y devuelve, además del informe, los tres números con los que se dibuja: caudal
del emisor, separación entre emisores y separación entre laterales.

Nada de esto depende de QGIS, así que se prueba entero sin abrir el programa.

Las fórmulas llevan su fuente. Las de riego localizado siguen a Pizarro
(*Riegos localizados de alta frecuencia*) y a Rodrigo López (*Riego
localizado*), que son las que se usan en la escuela española y peruana; las de
evapotranspiración y lavado, la FAO-56 y Ayers y Westcot (FAO-29).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Sistemas y coeficientes
# ---------------------------------------------------------------------------


class Sistema(str, Enum):
    GOTEO = "goteo"
    MICROASPERSION = "microaspersion"
    ASPERSION = "aspersion"

    @property
    def es_localizado(self) -> bool:
        return self in (Sistema.GOTEO, Sistema.MICROASPERSION)

    @property
    def etiqueta(self) -> str:
        return {
            Sistema.GOTEO: "goteo",
            Sistema.MICROASPERSION: "microaspersión",
            Sistema.ASPERSION: "aspersión",
        }[self]


#: Coeficientes de localización. `p` es la fracción de área sombreada (0-1).
#: Los cuatro son de uso corriente y dan resultados bastante distintos: por eso
#: se calculan todos y se enseña la tabla, en vez de esconder la elección.
FORMULAS_KL = {
    "keller": ("Keller y Karmeli", lambda p: p + 0.15 * (1.0 - p)),
    "freeman": ("Freeman y Garzoli", lambda p: p + 0.5 * (1.0 - p)),
    "decroix": ("Decroix", lambda p: 0.1 + p),
    "hoare": ("Hoare, Barrs y Meyer", lambda p: p + 0.5 * p * (1.0 - p)),
}

#: Además de las cuatro, la regla de Pizarro: se descartan el mayor y el menor
#: y se promedian los dos centrales.
PROMEDIO_CENTRAL = "pizarro"
MANUAL = "manual"


def coeficientes_localizacion(area_sombreada: float) -> Dict[str, float]:
    """Kl por las cuatro fórmulas clásicas, para la fracción sombreada dada."""
    p = max(0.0, min(1.0, float(area_sombreada)))
    return {clave: max(0.0, min(1.0, f(p))) for clave, (_n, f) in FORMULAS_KL.items()}


def kl_pizarro(area_sombreada: float) -> float:
    """Media de los dos valores centrales, descartando el mayor y el menor."""
    valores = sorted(coeficientes_localizacion(area_sombreada).values())
    centrales = valores[1:-1] if len(valores) >= 4 else valores
    return sum(centrales) / len(centrales)


def kl_elegido(metodo: str, area_sombreada: float, manual: float = 1.0) -> float:
    if metodo == MANUAL:
        return max(0.0, min(1.0, float(manual)))
    if metodo == PROMEDIO_CENTRAL:
        return kl_pizarro(area_sombreada)
    return coeficientes_localizacion(area_sombreada).get(metodo, 1.0)


# ---------------------------------------------------------------------------
# Lavado de sales
# ---------------------------------------------------------------------------


def fraccion_lavado(
    ce_agua: float, ce_extracto_max: float, sistema: Sistema
) -> float:
    """Fracción de lavado (LR), en tanto por uno.

    En riego localizado de alta frecuencia el suelo está casi siempre húmedo y
    el lavado es más eficiente, así que se usa LR = CEa/(2·CEe) (Rhoades); en
    aspersión, con riegos espaciados, la de Ayers y Westcot,
    LR = CEa/(5·CEe − CEa).
    """
    ce_a, ce_e = max(0.0, float(ce_agua)), max(0.0, float(ce_extracto_max))
    if ce_a <= 0 or ce_e <= 0:
        return 0.0
    if sistema.es_localizado:
        lr = ce_a / (2.0 * ce_e)
    else:
        denominador = 5.0 * ce_e - ce_a
        lr = ce_a / denominador if denominador > 0 else 0.9
    return max(0.0, min(0.9, lr))


# ---------------------------------------------------------------------------
# Datos de entrada
# ---------------------------------------------------------------------------


@dataclass
class Suelo:
    """Lo que hace falta del suelo para el intervalo y para la aspersión."""

    nombre: str = ""
    capacidad_campo: float = 0.0      # % en volumen
    punto_marchitez: float = 0.0      # % en volumen
    profundidad_raices: float = 0.6   # m
    agotamiento: float = 0.4          # fracción de agua útil que se deja gastar
    infiltracion_basica: float = 0.0  # mm/h

    @property
    def hay_datos(self) -> bool:
        return self.capacidad_campo > self.punto_marchitez > 0

    def lamina_util(self) -> float:
        """Agua útil en la zona radicular, en mm."""
        if not self.hay_datos:
            return 0.0
        return (
            (self.capacidad_campo - self.punto_marchitez)
            / 100.0
            * self.profundidad_raices
            * 1000.0
        )

    def lamina_neta_maxima(self) -> float:
        """Lámina que se puede gastar entre riegos sin estresar al cultivo, mm."""
        return self.lamina_util() * max(0.0, min(1.0, self.agotamiento))


@dataclass
class DatosAgronomicos:
    """Todo lo que el diseño agronómico necesita saber."""

    sistema: Sistema = Sistema.GOTEO

    # --- clima y cultivo ---------------------------------------------
    eto: float = 5.0                  # mm/día del mes punta
    kc: float = 1.0
    precipitacion_efectiva: float = 0.0   # mm/día
    cultivo: str = ""
    marco_plantas: float = 9.0        # m entre plantas de la misma fila
    marco_filas: float = 9.0          # m entre filas
    #: plantas/ha contadas sobre el plano, cuando se han dibujado. 0 = usar el
    #: marco. El marco da una división exacta; el terreno, no: los bordes y las
    #: esquinas se comen plantas, y en un lote irregular la diferencia pasa del
    #: diez por ciento. Donde se nota es en el caudal por hectárea.
    densidad_real: float = 0.0
    area_sombreada: float = 0.6       # fracción del marco que sombrea la planta
    metodo_kl: str = PROMEDIO_CENTRAL
    kl_manual: float = 1.0

    # --- calidad del agua ---------------------------------------------
    ce_agua: float = 0.0              # dS/m
    ce_extracto_max: float = 0.0      # dS/m que tolera el cultivo

    # --- eficiencia ----------------------------------------------------
    eficiencia_aplicacion: float = 0.90
    cu: float = 0.90
    convenio_eficiencia: str = "ea"   # "ea" | "cu_ea" | "cu_k"

    # --- emisor y operación --------------------------------------------
    q_emisor: float = 4.0             # L/h
    #: el gotero o microaspersor elegido del catálogo (su nombre); vacío = a mano
    emisor: str = ""
    n_emisores: int = 4               # por planta
    #: separación entre emisores sobre el lateral, m. Si es positiva manda ella
    #: y los emisores por planta salen de la cuenta: marco entre plantas ÷
    #: separación, por cada lateral de la fila. En una línea con el gotero
    #: integrado no tiene por qué ser un número entero (2 m ÷ 0.30 m = 6.67).
    #: 0 = los emisores por planta se dan a mano, como antes de la 0.94
    separacion_emisores: float = 0.0
    diametro_mojado: float = 1.2      # m, del bulbo o del microaspersor
    #: laterales por fila de plantas: 1, o 2 a los lados de la fila
    laterales_por_fila: int = 1
    #: separación entre los dos laterales de una misma fila, m
    entre_laterales: float = 1.0
    #: sobre qué superficie se mide el % humedecido: el marco entero o la
    #: proyección de la copa. En frutales de marco ancho la diferencia decide
    #: si hacen falta cuatro emisores o dieciséis
    referencia_humedecido: str = "marco"      # "marco" | "sombreada"
    #: % de área humedecida exigido. 0 = el habitual del sistema
    objetivo_humedecido: float = 0.0
    presion_emisor: float = 10.0      # m.c.a. nominal
    intervalo: float = 1.0            # días entre riegos
    jornada: float = 20.0             # horas de riego al día
    area_total_ha: float = 1.0
    #: turnos fijados (en «Turnos de riego» o a mano). 0 = los que quepan en la
    #: jornada, como hasta la 0.100
    turnos_fijos: int = 0
    #: de dónde sale la superficie: «fundo», «subunidades» o «mano» (vacío en
    #: los diseños de antes de la 0.90)
    area_origen: str = ""

    # --- solo aspersión --------------------------------------------------
    marco_aspersores: float = 12.0    # m entre aspersores en el lateral
    marco_lateral: float = 12.0       # m entre laterales
    q_aspersor: float = 1500.0        # L/h
    tiempo_cambio: float = 0.5        # h por postura (0 en cobertura fija)
    aspersor: str = ""                # modelo del catálogo (informativo)
    diametro_aspersor: float = 0.0    # m, diámetro mojado de la ficha
    viento_ms: float = 0.0            # m/s, velocidad media en las horas de riego

    suelo: Suelo = field(default_factory=Suelo)

    @property
    def area_por_planta(self) -> float:
        return max(1e-9, self.marco_plantas * self.marco_filas)

    @property
    def plantas_por_ha(self) -> float:
        """Las contadas sobre el plano si las hay; si no, las del marco.

        No se toca `area_por_planta` a propósito. La dosis de una planta sale
        de su marco, que es el suelo que explora y la sombra que da; que en el
        borde del lote falten plantas no hace que la de en medio transpire más.
        Lo que sí cambia con la cuenta real es cuántas hay que regar a la vez,
        y de ahí el caudal por hectárea.
        """
        if self.densidad_real > 0:
            return self.densidad_real
        return 10000.0 / self.area_por_planta

    @property
    def marco_riego(self) -> float:
        """Área que cubre un aspersor, m²."""
        return max(1e-9, self.marco_aspersores * self.marco_lateral)


# ---------------------------------------------------------------------------
# Resultado
# ---------------------------------------------------------------------------


@dataclass
class ResultadoAgronomico:
    ok: bool = True
    sistema: Sistema = Sistema.GOTEO

    etc: float = 0.0                  # mm/día
    kl: float = 1.0
    etc_localizada: float = 0.0       # mm/día
    necesidades_netas: float = 0.0    # mm/día
    fraccion_lavado: float = 0.0
    eficiencia: float = 1.0
    #: con el convenio «cu_k»: K = máx(1 − Ea; LR), lo que se pierde por
    #: percolación o se aplica de más para lavar (Keller; Monge Redondo)
    coef_k: float = 0.0
    necesidades_totales: float = 0.0  # mm/día

    dosis_diaria_planta: float = 0.0  # L/planta/día
    dosis_por_riego: float = 0.0      # L/planta o mm, según sistema
    lamina_por_riego: float = 0.0     # mm
    tiempo_riego: float = 0.0         # h
    pluviometria: float = 0.0         # mm/h (sistema)

    area_mojada: float = 0.0          # m² por planta
    porcentaje_humedecido: float = 0.0
    objetivo_humedecido: float = 0.0
    referencia_humedecido: float = 0.0   # m² sobre los que se mide
    emisores_minimos: int = 0
    #: los emisores por planta del diseño (no los mínimos): los de la uniformidad
    #: con la separación fijada pueden ser fraccionarios (una línea continua)
    emisores_por_planta: float = 0.0

    caudal_planta: float = 0.0        # L/h
    caudal_ha: float = 0.0            # L/s por hectárea
    caudal_total: float = 0.0         # L/s de toda la superficie
    caudal_por_turno: float = 0.0     # L/s del turno más exigente

    turnos: int = 1
    #: los que caben en la jornada con ese tiempo de riego (= turnos si no se fijan)
    turnos_que_caben: int = 1
    area_por_turno: float = 0.0       # ha
    intervalo_maximo: float = 0.0     # días que aguanta el suelo

    # lo que se lleva al dibujo
    separacion_emisores: float = 0.0  # m sobre el lateral
    separacion_laterales: float = 0.0 # m
    #: aspersión: separación máxima recomendada con ese viento, m (0 = sin dato)
    espaciamiento_max: float = 0.0
    caudal_emisor: float = 0.0        # L/h
    laterales_por_fila: int = 1
    entre_laterales: float = 0.0      # m, con dos laterales por fila

    mensajes: List[str] = field(default_factory=list)
    alertas: List[str] = field(default_factory=list)
    #: los datos con que se calculó: el resumen los necesita (el marco, el
    #: suelo, el cultivo) y los de la ventana pueden ser ya otros
    datos: Any = field(default=None, repr=False, compare=False)

    def filas(self) -> List[Tuple[str, str, str]]:
        """(concepto, valor, unidad) para la tabla de resultados."""
        loc = self.sistema.es_localizado
        filas = [
            ("ETc = ETo · Kc", f"{self.etc:.2f}", "mm/día"),
        ]
        if loc:
            filas.append(("Coeficiente de localización Kl", f"{self.kl:.3f}", ""))
            filas.append(("ETc localizada", f"{self.etc_localizada:.2f}", "mm/día"))
        filas += [
            ("Necesidades netas", f"{self.necesidades_netas:.2f}", "mm/día"),
            ("Fracción de lavado", f"{self.fraccion_lavado * 100:.1f}", "%"),
        ]
        if self.coef_k > 0:
            filas += [
                ("Coeficiente K = máx(1 − Ea; LR)", f"{self.coef_k * 100:.1f}", "%"),
                ("Coeficiente de uniformidad (CU)", f"{self.eficiencia * 100:.1f}", "%"),
            ]
        else:
            filas.append(("Eficiencia de aplicación", f"{self.eficiencia * 100:.1f}", "%"))
        filas += [
            ("Necesidades totales", f"{self.necesidades_totales:.2f}", "mm/día"),
            ("Lámina por riego", f"{self.lamina_por_riego:.2f}", "mm"),
        ]
        if loc:
            filas += [
                ("Dosis por planta y día", f"{self.dosis_diaria_planta:.1f}", "L"),
                ("Dosis por planta y riego", f"{self.dosis_por_riego:.1f}", "L"),
                ("Área mojada por planta", f"{self.area_mojada:.2f}", "m²"),
                ("Porcentaje de área humedecida", f"{self.porcentaje_humedecido:.1f}", "%"),
                ("Emisores por planta", formato_emisores(self.emisores_por_planta), ""),
                ("Emisores mínimos por planta", f"{self.emisores_minimos}", ""),
                ("Caudal por planta", f"{self.caudal_planta:.1f}", "L/h"),
            ]
        else:
            filas.append(("Pluviometría del sistema", f"{self.pluviometria:.2f}", "mm/h"))
            if self.espaciamiento_max > 0:
                filas.append(("Separación máxima entre aspersores", f"{self.espaciamiento_max:.1f}", "m"))
        filas += [
            ("Tiempo de riego", f"{self.tiempo_riego:.2f}", "h"),
            ("Turnos en la jornada", f"{self.turnos}", ""),
        ] + ([("Turnos que caben en la jornada", f"{self.turnos_que_caben}", "")]
             if self.turnos != self.turnos_que_caben else []) + [
            ("Superficie por turno", f"{self.area_por_turno:.2f}", "ha"),
            ("Caudal por hectárea", f"{self.caudal_ha:.3f}", "L/s·ha"),
            ("Caudal del turno", f"{self.caudal_por_turno:.2f}", "L/s"),
            ("Caudal si riega todo a la vez", f"{self.caudal_total:.2f}", "L/s"),
        ]
        if self.intervalo_maximo > 0:
            filas.append(("Intervalo máximo del suelo", f"{self.intervalo_maximo:.1f}", "días"))
        return filas

    def resumen(self) -> str:
        return (
            f"{self.necesidades_totales:.2f} mm/día · "
            f"{self.tiempo_riego:.2f} h de riego · "
            f"{self.turnos} turno(s) · "
            f"{self.caudal_por_turno:.2f} L/s en el turno"
        )


# ---------------------------------------------------------------------------
# El cálculo
# ---------------------------------------------------------------------------


def calcular(d: DatosAgronomicos) -> ResultadoAgronomico:
    """Diseño agronómico completo, del clima al caudal del cabezal."""
    r = ResultadoAgronomico(sistema=d.sistema, datos=d)

    if d.eto <= 0:
        r.ok = False
        r.mensajes.append("La ETo tiene que ser positiva.")
        return r

    # --- 1. necesidades -------------------------------------------------
    r.etc = d.eto * max(0.0, d.kc)
    if d.sistema.es_localizado:
        r.kl = kl_elegido(d.metodo_kl, d.area_sombreada, d.kl_manual)
        r.etc_localizada = r.etc * r.kl
    else:
        r.kl = 1.0
        r.etc_localizada = r.etc

    r.necesidades_netas = max(0.0, r.etc_localizada - max(0.0, d.precipitacion_efectiva))
    if r.necesidades_netas <= 0:
        r.mensajes.append(
            "La lluvia efectiva cubre la demanda del mes punta: no haría falta "
            "regar ese mes. Compruebe que la precipitación efectiva sea la del "
            "mismo mes que la ETo."
        )

    r.fraccion_lavado = fraccion_lavado(d.ce_agua, d.ce_extracto_max, d.sistema)
    r.eficiencia = _eficiencia(d)
    if r.eficiencia <= 0:
        r.ok = False
        r.mensajes.append("La eficiencia de aplicación tiene que ser positiva.")
        return r
    if d.convenio_eficiencia == "cu_k":
        # Nb = Nn / (CU · (1 − K)), K = máx(1 − Ea; LR): el lavado no se suma a
        # la percolación, la aprovecha (Keller y Bliesner; Monge Redondo)
        ea = max(0.0, min(1.0, d.eficiencia_aplicacion))
        r.coef_k = max(1.0 - ea, r.fraccion_lavado)
        r.necesidades_totales = r.necesidades_netas / (r.eficiencia * (1.0 - r.coef_k))
    else:
        r.necesidades_totales = r.necesidades_netas / (r.eficiencia * (1.0 - r.fraccion_lavado))

    # --- 2. dosis y tiempo ----------------------------------------------
    intervalo = max(0.1, d.intervalo)
    r.lamina_por_riego = r.necesidades_totales * intervalo

    if d.sistema.es_localizado:
        _localizado(d, r, intervalo)
    else:
        _aspersion(d, r)

    # --- 3. turnos y caudales -------------------------------------------
    _turnos(d, r)
    _intervalo_del_suelo(d, r)
    _alertas(d, r)
    return r


def objetivo_humedecido(d: DatosAgronomicos) -> float:
    """% de área humedecida que se exige. 33% en goteo, 50% en microaspersión.

    Son los valores que dan Keller y Bliesner para frutales; en climas húmedos,
    donde la lluvia moja el resto del suelo, se admiten porcentajes menores. Por
    eso el dato se puede fijar a mano: en la selva no tiene el mismo sentido que
    en la costa.
    """
    if d.objetivo_humedecido > 0:
        return float(d.objetivo_humedecido)
    return 33.0 if d.sistema == Sistema.GOTEO else 50.0


def _referencia_humedecido(d: DatosAgronomicos) -> float:
    """Superficie sobre la que se mide el porcentaje humedecido, en m².

    No hay una sola convención. Referido al marco de plantación, un frutal de
    9 x 8 m necesitaría humedecer 24 m², que en goteo son muchos emisores;
    referido a la proyección de la copa —lo que hacen Keller y Bliesner en
    cultivos de marco ancho— la exigencia baja en proporción al área sombreada.
    Elegirlo es del proyectista; esconderlo, no.
    """
    area = d.area_por_planta
    if d.referencia_humedecido == "sombreada":
        return max(1e-9, area * max(0.05, min(1.0, d.area_sombreada)))
    return area


def _eficiencia(d: DatosAgronomicos) -> float:
    """Eficiencia con la que se dividen las necesidades netas.

    Hay dos convenios en la literatura y dan resultados distintos, así que se
    elige explícitamente en vez de esconderlo: o la eficiencia de aplicación ya
    incorpora la uniformidad (FAO, Keller), o se multiplican por separado
    (Pizarro, Rodrigo López).
    """
    ea = max(0.0, min(1.0, d.eficiencia_aplicacion))
    if d.convenio_eficiencia == "cu_ea":
        return ea * max(0.0, min(1.0, d.cu))
    if d.convenio_eficiencia == "cu_k":
        # la eficiencia entra por K; aquí divide solo la uniformidad
        return max(0.0, min(1.0, d.cu))
    return ea


def _localizado(d: DatosAgronomicos, r: ResultadoAgronomico, intervalo: float) -> None:
    area = d.area_por_planta
    r.dosis_diaria_planta = r.necesidades_totales * area          # 1 mm = 1 L/m²
    r.dosis_por_riego = r.dosis_diaria_planta * intervalo

    laterales = _laterales(d)
    n = emisores_por_planta(d)
    q = max(1e-9, d.q_emisor)
    r.caudal_planta = n * q
    r.emisores_por_planta = n
    r.tiempo_riego = r.dosis_por_riego / r.caudal_planta

    # --- área mojada ----------------------------------------------------
    r.area_mojada = area_mojada(d.marco_plantas, n, laterales, d.diametro_mojado,
                                d.entre_laterales)
    referencia = _referencia_humedecido(d)
    r.referencia_humedecido = referencia
    r.porcentaje_humedecido = 100.0 * min(r.area_mojada, referencia) / referencia
    objetivo = objetivo_humedecido(d)
    r.objetivo_humedecido = objetivo
    r.emisores_minimos = _emisores_minimos(d, laterales, referencia, objetivo)

    # --- caudales --------------------------------------------------------
    r.caudal_ha = d.plantas_por_ha * r.caudal_planta / 3600.0
    r.separacion_emisores = (d.separacion_emisores if d.separacion_emisores > 0
                             else d.marco_plantas / (n // laterales))
    r.separacion_laterales = d.marco_filas
    r.laterales_por_fila = laterales
    r.entre_laterales = d.entre_laterales if laterales > 1 else 0.0
    r.caudal_emisor = q


def _laterales(d: DatosAgronomicos) -> int:
    return 2 if int(d.laterales_por_fila or 1) >= 2 else 1


def emisores_por_planta(d: DatosAgronomicos):
    """Los emisores que riegan una planta.

    Con la separación fijada, marco entre plantas ÷ separación en cada lateral
    de la fila: un número real, porque en una línea de goteo los goteros no
    caen a la par de las plantas. Sin ella, los de a mano (entero)."""
    if d.separacion_emisores > 0:
        return _laterales(d) * max(0.0, d.marco_plantas) / d.separacion_emisores
    return _emisores_por_planta(d)


def formato_emisores(n) -> str:
    """4 si es entero; 6.67 si no."""
    n = float(n or 0)
    if abs(n - round(n)) < 0.005:
        return f"{round(n):d}"
    return f"{n:.2f}"


def _emisores_por_planta(d: DatosAgronomicos) -> int:
    """Emisores por planta, múltiplo de los laterales de la fila."""
    laterales = _laterales(d)
    por_lateral = max(1, math.ceil(max(1, int(d.n_emisores)) / laterales))
    return por_lateral * laterales


def area_mojada(marco_plantas: float, n: int, laterales: int, diametro: float,
                entre_laterales: float = 1.0) -> float:
    """Área mojada por planta, m², contando los solapes.

    Cada emisor moja un círculo de diámetro D. Si los emisores de un lateral van
    a menos de D, los círculos se pisan y lo mojado es una franja de ancho D a
    lo largo de la fila, no la suma de los círculos: contarlos sumados daba
    porcentajes que no existen al poner emisores muy juntos. Con dos laterales
    por fila a menos de D entre sí, sus franjas también se pisan.
    """
    if diametro <= 0 or n <= 0 or marco_plantas <= 0:
        return 0.0
    laterales = max(1, int(laterales))
    # con la separación fijada n es real (una línea continua): sin redondear
    por_lateral = n / laterales if isinstance(n, float) else max(1, n // laterales)
    circulos = por_lateral * math.pi * (diametro / 2.0) ** 2
    franja = diametro * marco_plantas
    un_lateral = min(circulos, franja)
    total = laterales * un_lateral
    if laterales > 1:
        ancho = diametro + (laterales - 1) * min(max(0.0, entre_laterales), diametro)
        total = min(total, ancho * marco_plantas)
    return total


#: emisores más juntos que esto en el lateral no tienen sentido práctico
SEPARACION_MINIMA_EMISORES = 0.2


def _emisores_minimos(d: DatosAgronomicos, laterales: int, referencia: float,
                      objetivo: float) -> int:
    """Los emisores por planta que logran el objetivo con esos laterales; 0 si no hay."""
    tope = max(1, int(d.marco_plantas / SEPARACION_MINIMA_EMISORES))
    for por_lateral in range(1, tope + 1):
        n = por_lateral * laterales
        area = area_mojada(d.marco_plantas, n, laterales, d.diametro_mojado, d.entre_laterales)
        if 100.0 * min(area, referencia) / referencia >= objetivo - 1e-9:
            return n
    return 0


def _aspersion(d: DatosAgronomicos, r: ResultadoAgronomico) -> None:
    marco = d.marco_riego
    r.pluviometria = max(1e-9, d.q_aspersor) / marco       # L/h/m² = mm/h
    r.tiempo_riego = r.lamina_por_riego / r.pluviometria
    r.caudal_planta = d.q_aspersor
    r.caudal_ha = (10000.0 / marco) * d.q_aspersor / 3600.0
    r.separacion_emisores = d.marco_aspersores
    r.separacion_laterales = d.marco_lateral
    r.caudal_emisor = d.q_aspersor
    r.area_mojada = marco
    r.porcentaje_humedecido = 100.0
    if d.diametro_aspersor > 0:
        r.espaciamiento_max = fraccion_por_viento(d.viento_ms) * d.diametro_aspersor


#: Separación máxima entre aspersores (y entre laterales) como fracción del
#: diámetro mojado, según el viento medio en las horas de riego. Criterio
#: orientativo habitual en marco cuadrado o rectangular (Keller y Bliesner;
#: Tarjuelo): con más viento, más traslape.
FRACCION_VIENTO = ((2.0, 0.60), (4.0, 0.50), (float("inf"), 0.40))


def fraccion_por_viento(viento_ms: float) -> float:
    for tope, fraccion in FRACCION_VIENTO:
        if max(0.0, viento_ms) <= tope:
            return fraccion
    return FRACCION_VIENTO[-1][1]


def _turnos(d: DatosAgronomicos, r: ResultadoAgronomico) -> None:
    """Cuántos turnos caben en la jornada y qué caudal pide el más exigente."""
    jornada = max(0.1, d.jornada)
    ciclo = r.tiempo_riego + (d.tiempo_cambio if not d.sistema.es_localizado else 0.0)
    r.turnos_que_caben = max(1, int(jornada // ciclo)) if ciclo > 0 else 1
    fijos = int(getattr(d, "turnos_fijos", 0) or 0)
    r.turnos = fijos if fijos > 0 else r.turnos_que_caben
    area = max(0.0, d.area_total_ha)
    r.area_por_turno = area / r.turnos if r.turnos else area
    r.caudal_total = r.caudal_ha * area
    r.caudal_por_turno = r.caudal_ha * r.area_por_turno


def _intervalo_del_suelo(d: DatosAgronomicos, r: ResultadoAgronomico) -> None:
    """Días que aguanta el suelo entre riegos con la lámina fácilmente aprovechable.

    En riego localizado solo se moja una parte del suelo, así que la reserva es
    la del volumen mojado: LFA × P (Pizarro; Keller y Bliesner). Hasta la
    0.82.40 se tomaba la LFA de todo el suelo y el intervalo salía unas tres
    veces más largo de lo real con un 34 % de área mojada.
    """
    if not d.suelo.hay_datos or r.necesidades_netas <= 0:
        return
    reserva = d.suelo.lamina_neta_maxima()
    if d.sistema.es_localizado and r.porcentaje_humedecido > 0:
        reserva *= min(1.0, r.porcentaje_humedecido / 100.0)
    r.intervalo_maximo = reserva / r.necesidades_netas


def _alertas(d: DatosAgronomicos, r: ResultadoAgronomico) -> None:
    jornada = max(0.1, d.jornada)

    if r.tiempo_riego > jornada:
        r.alertas.append(
            f"El riego pide {r.tiempo_riego:.1f} h y la jornada son {jornada:.0f} h. "
            "Suba el caudal del emisor, ponga más emisores por planta o acorte el "
            "intervalo entre riegos."
        )
    elif r.tiempo_riego > jornada * 0.9:
        r.alertas.append(
            f"El riego ocupa {r.tiempo_riego:.1f} h de las {jornada:.0f} de jornada: "
            "no queda margen para un turno más ni para una avería."
        )

    if d.sistema.es_localizado and r.porcentaje_humedecido < r.objetivo_humedecido:
        sobre = (
            "del marco de plantación"
            if d.referencia_humedecido != "sombreada"
            else "de la superficie sombreada"
        )
        if r.emisores_minimos:
            remedio = (f"Harían falta {r.emisores_minimos} emisores por planta, u otra "
                       "combinación")
        else:
            remedio = ("Con un lateral por fila no se llega ni juntando los emisores: la "
                       "franja mojada es más estrecha que lo pedido. Hace falta otro lateral "
                       "por fila o emisores de mayor diámetro mojado")
        r.alertas.append(
            f"Solo se humedece el {r.porcentaje_humedecido:.0f}% {sobre}, por debajo "
            f"del {r.objetivo_humedecido:.0f}% que se recomienda en "
            f"{d.sistema.etiqueta}. {remedio}: el botón «Opciones para mojar más» las "
            "compara. En cultivos de marco ancho conviene comprobar si su criterio mide "
            "el porcentaje sobre el marco o sobre la copa."
        )
    else:
        if r.espaciamiento_max > 0:
            mayor = max(d.marco_aspersores, d.marco_lateral)
            if mayor > r.espaciamiento_max + 1e-6:
                r.alertas.append(
                    f"El marco de {d.marco_aspersores:g} × {d.marco_lateral:g} m pasa de la "
                    f"separación máxima con viento de {d.viento_ms:g} m/s: "
                    f"{fraccion_por_viento(d.viento_ms) * 100:.0f} % de {d.diametro_aspersor:g} m "
                    f"de diámetro mojado = {r.espaciamiento_max:.1f} m. Faltará traslape y "
                    "bajará la uniformidad: acerque los aspersores o use uno de más alcance."
                )
        ib = d.suelo.infiltracion_basica
        if ib > 0 and r.pluviometria > ib:
            r.alertas.append(
                f"La pluviometría del sistema ({r.pluviometria:.1f} mm/h) supera la "
                f"infiltración básica del suelo ({ib:.1f} mm/h): habrá encharcamiento "
                "y escorrentía. Separe más los aspersores o use boquillas menores."
            )
        elif ib > 0 and r.pluviometria > 0.8 * ib:
            r.alertas.append(
                f"La pluviometría ({r.pluviometria:.1f} mm/h) roza la infiltración "
                f"básica ({ib:.1f} mm/h): en pendiente ya puede haber escorrentía."
            )

    fijos = int(getattr(d, "turnos_fijos", 0) or 0)
    if fijos > r.turnos_que_caben:
        ciclo = r.tiempo_riego + (d.tiempo_cambio if not d.sistema.es_localizado else 0.0)
        r.alertas.append(
            f"Los {fijos} turnos fijados piden {fijos * ciclo:.1f} h y la jornada son "
            f"{jornada:g} h: caben {r.turnos_que_caben}. Alargue la jornada o reparta en "
            "menos turnos.")

    if r.intervalo_maximo > 0 and d.intervalo > r.intervalo_maximo:
        r.alertas.append(
            f"El intervalo de {d.intervalo:g} días pasa del máximo que aguanta el "
            f"suelo ({r.intervalo_maximo:.1f} días) con el agotamiento permitido. "
            "El cultivo entraría en estrés antes del riego siguiente."
        )

    if r.fraccion_lavado >= 0.25:
        r.alertas.append(
            f"La fracción de lavado sale {r.fraccion_lavado * 100:.0f}%: más de una "
            "cuarta parte del agua se va en lavar sales. Revise la calidad del agua "
            "o la tolerancia del cultivo."
        )

    if d.sistema.es_localizado and r.tiempo_riego < 0.5:
        r.alertas.append(
            f"El riego dura {r.tiempo_riego * 60:.0f} minutos. Con riegos tan cortos "
            "el tiempo de llenado y vaciado de la red pesa mucho sobre la "
            "uniformidad: conviene alargar el intervalo."
        )


# ---------------------------------------------------------------------------
# Puente con el dibujo
# ---------------------------------------------------------------------------


def geometria_de_dibujo(d: DatosAgronomicos) -> Dict[str, float]:
    """Lo mismo que `parametros_de_dibujo`, sacado solo de los datos (0.138.0).

    El marco, los laterales por fila, el emisor y su separación no dependen del
    clima: se pueden llevar al dibujo aunque todavía falte la ETo y el cálculo
    del agua no haya salido.
    """
    if not d.sistema.es_localizado:
        return {
            "q_emisor": round(d.q_aspersor, 3),
            "separacion_emisores": round(d.marco_aspersores, 3),
            "separacion_laterales": round(d.marco_lateral, 3),
            "laterales_por_linea": 1,
            "entre_laterales": 0.0,
        }
    laterales = _laterales(d)
    if d.separacion_emisores > 0:
        separacion = d.separacion_emisores
    else:
        por_lateral = max(1, int(_emisores_por_planta(d)) // laterales)
        separacion = d.marco_plantas / por_lateral if d.marco_plantas > 0 else 0.0
    return {
        "q_emisor": round(d.q_emisor, 3),
        "separacion_emisores": round(separacion, 3),
        "separacion_laterales": round(d.marco_filas, 3),
        "laterales_por_linea": laterales,
        "entre_laterales": round(d.entre_laterales if laterales > 1 else 0.0, 3),
    }


def parametros_de_dibujo(r: ResultadoAgronomico) -> Dict[str, float]:
    """Los tres números que el panel de dibujo necesita."""
    return {
        "q_emisor": round(r.caudal_emisor, 3),
        "separacion_emisores": round(r.separacion_emisores, 3),
        "separacion_laterales": round(r.separacion_laterales, 3),
        "laterales_por_linea": int(r.laterales_por_fila or 1),
        "entre_laterales": round(r.entre_laterales, 3),
    }


# ---------------------------------------------------------------------------
# Resumen ordenado: el cuadro del diseño agronómico
# ---------------------------------------------------------------------------

#: (concepto, valor, unidad)
Fila = Tuple[str, str, str]


@dataclass
class SeccionResumen:
    titulo: str
    filas: List[Fila]


def _n(valor: float, decimales: int = 2) -> str:
    return f"{valor:,.{decimales}f}"


def velocidad_aplicacion(d: "DatosAgronomicos", r: "ResultadoAgronomico") -> float:
    """mm/h: lo que el sistema echa sobre la superficie de cada planta (o del
    marco del aspersor). Es la pluviometría del riego localizado."""
    if not d.sistema.es_localizado:
        return r.pluviometria
    return r.caudal_planta / max(1e-9, d.area_por_planta)


def solape_bulbos(diametro: float, separacion: float) -> float:
    """Solape entre los bulbos de dos emisores seguidos, % del radio.

    Es el «a» de Pizarro: Se = r·(2 − a/100). 0 si no se tocan."""
    if diametro <= 0 or separacion <= 0:
        return 0.0
    radio = diametro / 2.0
    return max(0.0, 100.0 * (2.0 - separacion / radio))


def resumen(r: "ResultadoAgronomico", emisor=None, lateral: str = "",
            subunidades: int = 0, compacto: bool = False) -> List[SeccionResumen]:
    """El diseño agronómico en bloques, como el cuadro que va en el plano.

    `emisor`: el del catálogo (da k, x, presiones y CV); `lateral`: el texto
    de la tubería lateral; `subunidades`: cuántas hay dibujadas. `compacto`
    deja fuera lo que en el plano sobra (dosis, coeficientes intermedios).
    """
    d = getattr(r, "datos", None)
    if r is None or d is None or not getattr(r, "ok", False):
        return []
    loc = d.sistema.es_localizado
    secciones: List[SeccionResumen] = []

    # --- proyecto y cultivo --------------------------------------------------
    filas: List[Fila] = [("Área del proyecto", _n(d.area_total_ha), "ha")]
    if d.cultivo:
        filas.append(("Cultivo", d.cultivo, ""))
    filas += [
        ("Separación entre plantas", f"{d.marco_plantas:g}", "m"),
        ("Separación entre hileras", f"{d.marco_filas:g}", "m"),
        ("Superficie por planta", _n(d.area_por_planta), "m²"),
        ("Plantas por hectárea", _n(d.plantas_por_ha, 0), "pl/ha"),
    ]
    secciones.append(SeccionResumen("Proyecto y cultivo", filas))

    # --- necesidades de agua ------------------------------------------------
    filas = [
        ("Evapotranspiración de referencia (ETo)", _n(d.eto), "mm/día"),
        ("Coeficiente de cultivo (Kc)", f"{d.kc:.2f}", ""),
        ("Evapotranspiración del cultivo (ETc)", _n(r.etc), "mm/día"),
    ]
    if loc:
        filas += [("Coeficiente de localización (Kl)", f"{r.kl:.3f}", ""),
                  ("ETc localizada", _n(r.etc_localizada), "mm/día")]
    filas += [
        ("Precipitación efectiva", _n(d.precipitacion_efectiva), "mm/día"),
        ("Lámina neta de riego", _n(r.necesidades_netas), "mm/día"),
        ("Pérdidas por percolación (1 − Ea)",
         f"{(1.0 - max(0.0, min(1.0, d.eficiencia_aplicacion))) * 100:.0f}", "%"),
        ("Requerimiento de lavado", f"{r.fraccion_lavado * 100:.1f}", "%"),
        ("Coeficiente de uniformidad (CU)", f"{d.cu * 100:.0f}", "%"),
    ]
    if r.coef_k > 0:
        filas.append(("Coeficiente K = máx(1 − Ea; LR)", f"{r.coef_k * 100:.1f}", "%"))
    else:
        filas.append(("Eficiencia de riego", f"{r.eficiencia * 100:.0f}", "%"))
    filas.append(("Lámina bruta a reponer", _n(r.necesidades_totales), "mm/día"))
    secciones.append(SeccionResumen("Necesidades de agua (mes de diseño)", filas))

    # --- suelo -----------------------------------------------------------------
    suelo = d.suelo
    if suelo.hay_datos or suelo.nombre or suelo.infiltracion_basica > 0:
        filas = []
        if suelo.nombre:
            filas.append(("Tipo de suelo", suelo.nombre, ""))
        if suelo.hay_datos:
            filas += [
                ("Capacidad de campo (CC)", f"{suelo.capacidad_campo:g}", "% vol."),
                ("Punto de marchitez (PMP)", f"{suelo.punto_marchitez:g}", "% vol."),
                ("Profundidad efectiva de raíces", f"{suelo.profundidad_raices:g}", "m"),
                ("Agotamiento permisible", f"{suelo.agotamiento * 100:.0f}", "%"),
                ("Lámina fácilmente aprovechable", _n(suelo.lamina_neta_maxima(), 1), "mm"),
            ]
            if r.intervalo_maximo > 0:
                filas.append(("Frecuencia de riego máxima", _n(r.intervalo_maximo, 1), "días"))
        if suelo.infiltracion_basica > 0:
            filas.append(("Infiltración básica", f"{suelo.infiltracion_basica:g}", "mm/h"))
        secciones.append(SeccionResumen("Suelo", filas))

    # --- características agronómicas ---------------------------------------
    if loc:
        n = r.emisores_por_planta
        filas = [
            ("Caudal del emisor", f"{r.caudal_emisor:g}", "L/h"),
            ("Diámetro mojado del emisor", f"{d.diametro_mojado:g}", "m"),
            ("Separación entre emisores", f"{r.separacion_emisores:g}", "m"),
            ("Solape entre bulbos", f"{solape_bulbos(d.diametro_mojado, r.separacion_emisores):.0f}",
             "% del radio"),
            ("Área mojada por emisor", _n(r.area_mojada / max(1e-9, n)), "m²"),
            ("Área mojada por planta", _n(r.area_mojada), "m²"),
            ("Porcentaje de superficie mojada", f"{r.porcentaje_humedecido:.0f}", "%"),
            ("Porcentaje exigido", f"{r.objetivo_humedecido:.0f}", "%"),
            ("Emisores por planta", formato_emisores(n), "und."),
            ("Emisores mínimos por planta", f"{r.emisores_minimos}", "und."),
            ("Laterales por hilera", f"{r.laterales_por_fila}", "und."),
            ("Separación entre laterales", f"{r.separacion_laterales:g}", "m"),
        ]
        if r.laterales_por_fila > 1:
            filas.append(("Entre los dos laterales de la hilera", f"{r.entre_laterales:g}", "m"))
        filas.append(("Caudal por planta", _n(r.caudal_planta, 1), "L/h"))
        if not compacto:
            filas += [("Dosis por planta y día", _n(r.dosis_diaria_planta, 1), "L"),
                      ("Dosis por planta y riego", _n(r.dosis_por_riego, 1), "L")]
    else:
        filas = [
            ("Caudal del aspersor", f"{d.q_aspersor:g}", "L/h"),
            ("Separación entre aspersores", f"{d.marco_aspersores:g}", "m"),
            ("Separación entre laterales", f"{d.marco_lateral:g}", "m"),
        ]
        if d.diametro_aspersor > 0:
            filas.append(("Diámetro mojado", f"{d.diametro_aspersor:g}", "m"))
        if r.espaciamiento_max > 0:
            filas.append(("Separación máxima con el viento", _n(r.espaciamiento_max, 1), "m"))
    secciones.append(SeccionResumen("Características agronómicas", filas))

    # --- operación ---------------------------------------------------------
    vel = velocidad_aplicacion(d, r)
    filas = [
        ("Frecuencia de riego adoptada", f"{d.intervalo:g}", "días"),
        ("Lámina total por riego", _n(r.lamina_por_riego), "mm"),
        ("Tiempo de riego", _n(r.tiempo_riego), "h"),
        ("Número de turnos", f"{r.turnos}"
         + (" (fijados)" if int(getattr(d, "turnos_fijos", 0) or 0) > 0 else ""), "und."),
        ("Tiempo total de riego por día", _n(r.tiempo_riego * r.turnos), "h"),
        ("Horas de operación diaria", f"{d.jornada:g}", "h"),
        ("Superficie por turno", _n(r.area_por_turno), "ha"),
    ]
    if subunidades > 0:
        filas.append(("Número de subunidades", f"{subunidades}", "und."))
    filas += [
        ("Velocidad de aplicación", _n(vel), "mm/h"),
        ("Velocidad de aplicación", _n(vel * 10.0), "m³/ha·h"),
        ("Caudal por hectárea", f"{r.caudal_ha:.3f}", "L/s·ha"),
        ("Capacidad del sistema (caudal del turno)", _n(r.caudal_por_turno), "L/s"),
    ]
    if not compacto:
        filas.append(("Caudal si riega todo a la vez", _n(r.caudal_total), "L/s"))
    secciones.append(SeccionResumen("Operación", filas))

    # --- emisor seleccionado ---------------------------------------------------
    filas = []
    nombre = getattr(emisor, "nombre", "") or (d.emisor if loc else d.aspersor)
    if nombre:
        filas.append(("Emisor", nombre, ""))
    if emisor is not None:
        if getattr(emisor, "tiene_curva", False):
            filas.append(("Caudal", "curva del fabricante", ""))
        else:
            filas += [("Coeficiente de descarga (k)", f"{emisor.k:.4g}", ""),
                      ("Exponente del emisor (x)", f"{emisor.x:.3g}", "")]
        filas.append(("Rango de presión de trabajo",
                      f"{emisor.p_min_mca:g} – {emisor.p_max_mca:g}", "m.c.a."))
        filas.append(("Presión nominal", f"{emisor.p_nom_mca:g}", "m.c.a."))
        if emisor.cv > 0:
            filas.append(("Coeficiente de variación (CV)", f"{emisor.cv:.2f}", ""))
    if lateral:
        filas.append(("Lateral de riego", lateral, ""))
    if filas:
        secciones.append(SeccionResumen("Emisor seleccionado", filas))
    return secciones


def resumen_html(secciones: Sequence[SeccionResumen], letra_pt: float = 0.0,
                 bordes: bool = False, anchos: Sequence[int] = ()) -> str:
    """Una tabla con una fila de título por bloque."""
    import html as _html

    e = _html.escape
    tam = f"font-family:sans-serif;font-size:{letra_pt:g}pt;" if letra_pt else ""
    borde = "border:0.5px solid #555;" if bordes else ""
    celda = f"{borde}padding:1px 3px;{tam}"
    partes = [f"<table cellspacing='0' cellpadding='2' width='100%' "
              f"style='border-collapse:collapse;{tam}'>"]
    for s in secciones:
        partes.append(f"<tr><td colspan='3' style='{celda}background:#5d7a3a;color:#ffffff'>"
                      f"<b>{e(s.titulo)}</b></td></tr>")
        for c, v, u in s.filas:
            a = [f" width='{x}%'" for x in anchos] if len(anchos) == 3 else ["", "", ""]
            partes.append(f"<tr><td{a[0]} style='{celda}'>{e(c)}</td>"
                          f"<td{a[1]} align='right' style='{celda}'><b>{e(v)}</b></td>"
                          f"<td{a[2]} style='{celda}'>{e(u)}</td></tr>")
    partes.append("</table>")
    return "".join(partes)


# ---------------------------------------------------------------------------
# Opciones para mojar más
# ---------------------------------------------------------------------------


@dataclass
class OpcionHumedecido:
    """Una manera de llegar al porcentaje humedecido, con lo que cuesta."""

    titulo: str
    laterales_por_fila: int
    n_emisores: float                # por planta (real con la separación fijada)
    diametro_mojado: float
    porcentaje: float
    cumple: bool
    separacion_emisores: float       # m en el lateral
    caudal_planta: float             # L/h
    tiempo_riego: float              # h
    caudal_ha: float                 # L/s·ha
    emisores_ha: float
    lateral_m_ha: float              # m de lateral por hectárea
    nota: str = ""


def opciones_humedecido(d: DatosAgronomicos) -> List[OpcionHumedecido]:
    """Lo que hay ahora y las maneras de llegar al objetivo.

    * más emisores en el mismo lateral (hasta que la franja mojada no da más);
    * dos laterales por fila, cada uno con los emisores que hagan falta;
    * el diámetro mojado que haría falta con los emisores de ahora, que es
      cambiar de emisor (más caudal) o de sistema (microaspersión).

    Cada una se calcula entera, con el mismo caudal de emisor: así se ve lo que
    cuesta en caudal por hectárea, en emisores y en metros de lateral.
    """
    from dataclasses import replace

    if not d.sistema.es_localizado:
        return []
    salida: List[OpcionHumedecido] = []

    def opcion(titulo, laterales, n, diametro, nota="", separacion=0.0):
        # las alternativas cuentan emisores enteros por planta; solo «lo de
        # ahora» conserva la separación elegida
        dd = replace(d, laterales_por_fila=laterales, n_emisores=int(max(1, round(n))),
                     diametro_mojado=diametro, separacion_emisores=separacion)
        r = calcular(dd)
        n_real = emisores_por_planta(dd)
        return OpcionHumedecido(
            titulo=titulo, laterales_por_fila=laterales, n_emisores=n_real,
            diametro_mojado=diametro, porcentaje=r.porcentaje_humedecido,
            cumple=r.porcentaje_humedecido >= r.objetivo_humedecido - 1e-9,
            separacion_emisores=r.separacion_emisores, caudal_planta=r.caudal_planta,
            tiempo_riego=r.tiempo_riego, caudal_ha=r.caudal_ha,
            emisores_ha=n_real * d.plantas_por_ha,
            lateral_m_ha=10000.0 / max(1e-9, d.marco_filas) * laterales, nota=nota)

    actual = _laterales(d)
    salida.append(opcion("Lo de ahora", actual, d.n_emisores, d.diametro_mojado,
                         separacion=d.separacion_emisores))
    referencia = _referencia_humedecido(d)
    objetivo = objetivo_humedecido(d)
    for laterales in (1, 2):
        n = _emisores_minimos(replace(d, laterales_por_fila=laterales), laterales,
                              referencia, objetivo)
        texto = "Un lateral por fila" if laterales == 1 else "Dos laterales por fila"
        if n:
            ahora = emisores_por_planta(d)
            cambio = ("más emisores" if n > ahora else "menos emisores" if n < ahora
                      else "mismos emisores")
            salida.append(opcion(f"{texto}, {cambio}", laterales, n, d.diametro_mojado))
        else:
            tope = max(1, int(d.marco_plantas / SEPARACION_MINIMA_EMISORES)) * laterales
            mejor = opcion(f"{texto}: no llega", laterales,
                           min(tope, max(laterales, int(d.marco_plantas / max(0.2, d.diametro_mojado * 0.8)) * laterales)),
                           d.diametro_mojado,
                           "ni con los emisores juntos: la franja mojada no da más")
            salida.append(mejor)
    diametro = _diametro_necesario(d, actual, emisores_por_planta(d), referencia, objetivo)
    # solo si de verdad pide un bulbo mayor que el de ahora
    if diametro and diametro > d.diametro_mojado + 0.05:
        salida.append(opcion("Emisor que moje más (mismos emisores)", actual,
                             d.n_emisores, diametro,
                             f"un bulbo de {diametro:.1f} m: más caudal por emisor o "
                             "microaspersión; compruébelo con una prueba de campo",
                             separacion=d.separacion_emisores))
    # sin repetidos (la de ahora puede ser ya una de las otras)
    vistos, unicas = set(), []
    for o in salida:
        clave = (o.laterales_por_fila, round(o.n_emisores, 2), round(o.diametro_mojado, 2))
        if clave in vistos:
            continue
        vistos.add(clave)
        unicas.append(o)
    return unicas


def _diametro_necesario(d, laterales, n, referencia, objetivo) -> float:
    """El diámetro mojado que lograría el objetivo con esos emisores; 0 si ninguno ≤ 6 m."""
    def pct(diametro):
        a = area_mojada(d.marco_plantas, n, laterales, diametro, d.entre_laterales)
        return 100.0 * min(a, referencia) / referencia

    if pct(6.0) < objetivo:
        return 0.0
    bajo, alto = 0.05, 6.0
    for _ in range(50):
        medio = (bajo + alto) / 2
        if pct(medio) >= objetivo:
            alto = medio
        else:
            bajo = medio
    return round(alto + 0.05, 1)


def emisor_recomendado(catalogo, r: ResultadoAgronomico, tolerancia: float = 0.15):
    """Emisor del catálogo cuyo caudal nominal más se acerca al calculado.

    Se devuelve None si ninguno queda dentro de la tolerancia: es mejor que el
    usuario elija a que el plugin le encaje un microaspersor de 50 L/h donde el
    cálculo pedía un gotero de 4.
    """
    emisores = list(getattr(catalogo, "emisores", []) or [])
    objetivo = r.caudal_emisor
    if not emisores or objetivo <= 0:
        return None
    mejor = min(emisores, key=lambda e: abs(e.q_nom_lh - objetivo))
    if abs(mejor.q_nom_lh - objetivo) <= tolerancia * objetivo:
        return mejor
    return None


def comprobar_contra_red(
    r: ResultadoAgronomico, caudal_red_ls: float, area_regada_ha: float
) -> List[str]:
    """Compara lo que el cultivo pide con lo que la red entrega de verdad.

    Es la comprobación que solo puede hacer un plugin que además simula: el
    diseño agronómico dice cuánta agua hace falta, y el cálculo hidráulico dice
    cuánta llega con las presiones reales. Que las dos cifras cuadren no es
    automático, porque los emisores no trabajan todos a su presión nominal.
    """
    if caudal_red_ls <= 0 or area_regada_ha <= 0 or r.caudal_ha <= 0:
        return []
    necesario = r.caudal_ha * area_regada_ha
    desvio = (caudal_red_ls - necesario) / necesario
    if abs(desvio) <= 0.05:
        return [
            f"La red entrega {caudal_red_ls:.2f} L/s y el cultivo pide "
            f"{necesario:.2f} L/s: cuadran dentro del 5%."
        ]
    if desvio < 0:
        return [
            f"La red entrega {caudal_red_ls:.2f} L/s y el cultivo pide "
            f"{necesario:.2f} L/s: falta un {-desvio * 100:.0f}%. Los emisores "
            "están trabajando por debajo de su presión nominal, o el tiempo de "
            "riego calculado se queda corto para esta red."
        ]
    return [
        f"La red entrega {caudal_red_ls:.2f} L/s y el cultivo pide "
        f"{necesario:.2f} L/s: sobra un {desvio * 100:.0f}%. Se puede acortar el "
        "riego, o el emisor elegido es mayor de lo que hacía falta."
    ]
