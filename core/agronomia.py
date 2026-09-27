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
from typing import Dict, List, Tuple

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
    convenio_eficiencia: str = "ea"   # "ea" | "cu_ea"

    # --- emisor y operación --------------------------------------------
    q_emisor: float = 4.0             # L/h
    n_emisores: int = 4               # por planta
    diametro_mojado: float = 1.2      # m, del bulbo o del microaspersor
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

    # --- solo aspersión --------------------------------------------------
    marco_aspersores: float = 12.0    # m entre aspersores en el lateral
    marco_lateral: float = 12.0       # m entre laterales
    q_aspersor: float = 1500.0        # L/h
    tiempo_cambio: float = 0.5        # h por postura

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

    caudal_planta: float = 0.0        # L/h
    caudal_ha: float = 0.0            # L/s por hectárea
    caudal_total: float = 0.0         # L/s de toda la superficie
    caudal_por_turno: float = 0.0     # L/s del turno más exigente

    turnos: int = 1
    area_por_turno: float = 0.0       # ha
    intervalo_maximo: float = 0.0     # días que aguanta el suelo

    # lo que se lleva al dibujo
    separacion_emisores: float = 0.0  # m sobre el lateral
    separacion_laterales: float = 0.0 # m
    caudal_emisor: float = 0.0        # L/h

    mensajes: List[str] = field(default_factory=list)
    alertas: List[str] = field(default_factory=list)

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
            ("Eficiencia de aplicación", f"{self.eficiencia * 100:.1f}", "%"),
            ("Necesidades totales", f"{self.necesidades_totales:.2f}", "mm/día"),
            ("Lámina por riego", f"{self.lamina_por_riego:.2f}", "mm"),
        ]
        if loc:
            filas += [
                ("Dosis por planta y día", f"{self.dosis_diaria_planta:.1f}", "L"),
                ("Dosis por planta y riego", f"{self.dosis_por_riego:.1f}", "L"),
                ("Área mojada por planta", f"{self.area_mojada:.2f}", "m²"),
                ("Porcentaje de área humedecida", f"{self.porcentaje_humedecido:.1f}", "%"),
                ("Emisores mínimos por planta", f"{self.emisores_minimos}", ""),
                ("Caudal por planta", f"{self.caudal_planta:.1f}", "L/h"),
            ]
        else:
            filas.append(("Pluviometría del sistema", f"{self.pluviometria:.2f}", "mm/h"))
        filas += [
            ("Tiempo de riego", f"{self.tiempo_riego:.2f}", "h"),
            ("Turnos en la jornada", f"{self.turnos}", ""),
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
    r = ResultadoAgronomico(sistema=d.sistema)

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
    return ea


def _localizado(d: DatosAgronomicos, r: ResultadoAgronomico, intervalo: float) -> None:
    area = d.area_por_planta
    r.dosis_diaria_planta = r.necesidades_totales * area          # 1 mm = 1 L/m²
    r.dosis_por_riego = r.dosis_diaria_planta * intervalo

    n = max(1, int(d.n_emisores))
    q = max(1e-9, d.q_emisor)
    r.caudal_planta = n * q
    r.tiempo_riego = r.dosis_por_riego / r.caudal_planta

    # --- área mojada ----------------------------------------------------
    radio = max(0.0, d.diametro_mojado) / 2.0
    area_emisor = math.pi * radio * radio
    r.area_mojada = n * area_emisor
    referencia = _referencia_humedecido(d)
    r.referencia_humedecido = referencia
    r.porcentaje_humedecido = 100.0 * min(r.area_mojada, referencia) / referencia
    objetivo = objetivo_humedecido(d)
    r.objetivo_humedecido = objetivo
    if area_emisor > 0:
        r.emisores_minimos = max(1, math.ceil(objetivo / 100.0 * referencia / area_emisor))

    # --- caudales --------------------------------------------------------
    r.caudal_ha = d.plantas_por_ha * r.caudal_planta / 3600.0
    r.separacion_emisores = d.marco_plantas / n
    r.separacion_laterales = d.marco_filas
    r.caudal_emisor = q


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


def _turnos(d: DatosAgronomicos, r: ResultadoAgronomico) -> None:
    """Cuántos turnos caben en la jornada y qué caudal pide el más exigente."""
    jornada = max(0.1, d.jornada)
    ciclo = r.tiempo_riego + (d.tiempo_cambio if not d.sistema.es_localizado else 0.0)
    r.turnos = max(1, int(jornada // ciclo)) if ciclo > 0 else 1
    area = max(0.0, d.area_total_ha)
    r.area_por_turno = area / r.turnos if r.turnos else area
    r.caudal_total = r.caudal_ha * area
    r.caudal_por_turno = r.caudal_ha * r.area_por_turno


def _intervalo_del_suelo(d: DatosAgronomicos, r: ResultadoAgronomico) -> None:
    if not d.suelo.hay_datos or r.necesidades_netas <= 0:
        return
    r.intervalo_maximo = d.suelo.lamina_neta_maxima() / r.necesidades_netas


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
        r.alertas.append(
            f"Solo se humedece el {r.porcentaje_humedecido:.0f}% {sobre}, por debajo "
            f"del {r.objetivo_humedecido:.0f}% que se recomienda en "
            f"{d.sistema.etiqueta}. Harían falta {r.emisores_minimos} emisores por "
            "planta, o emisores de mayor diámetro mojado. En cultivos de marco "
            "ancho conviene comprobar si su criterio mide el porcentaje sobre el "
            "marco o sobre la copa."
        )
    else:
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


def parametros_de_dibujo(r: ResultadoAgronomico) -> Dict[str, float]:
    """Los tres números que el panel de dibujo necesita."""
    return {
        "q_emisor": round(r.caudal_emisor, 3),
        "separacion_emisores": round(r.separacion_emisores, 3),
        "separacion_laterales": round(r.separacion_laterales, 3),
    }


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
