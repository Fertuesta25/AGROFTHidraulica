"""La línea de succión: su pérdida de carga y el NPSH que deja a la bomba.

Hasta la 0.27 la pérdida en la succión se tecleaba a mano (0.5 m por
omisión) y el NPSH solo se miraba en la ventana de la ficha, con otro número
tecleado aparte. Pero la succión es donde menos margen hay: cada metro que se
pierde ahí es un metro menos de NPSH disponible, y la pérdida crece con el
cuadrado del caudal. La bomba casi nunca cavita en el punto de diseño; cavita
en el turno más holgado, donde da más caudal del previsto.

Aquí la succión se describe como lo que es, un tubo con sus accesorios:

    hf_s(Q) = J(Q)·L + ΣK · v²/2g

y el NPSH disponible queda como función del caudal:

    NPSHd(Q) = h_atm − h_v − z_s − hf_s(Q)

que se cruza con el NPSH requerido de la ficha, también función del caudal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import hidraulica as hyd
from . import npsh as npsh_mod
from .i18n import tr
from .i18n import tr

#: Coeficientes de pérdida local de los accesorios habituales de una succión.
#: Son los valores medios de las tablas de uso corriente (Crane, Saldarriaga);
#: la ficha del fabricante de la válvula manda sobre ellos cuando la hay.
ACCESORIOS: Dict[str, Tuple[str, float]] = {
    "valvula_pie": ("Válvula de pie con canastilla", 2.5),
    "entrada": ("Entrada sin válvula de pie", 0.5),
    "codo_90": ("Codo de 90°", 0.9),
    "codo_45": ("Codo de 45°", 0.4),
    "reduccion": ("Reducción excéntrica", 0.2),
    "compuerta": ("Válvula de compuerta abierta", 0.2),
}

#: Material de la tubería de succión: (C de Hazen-Williams, rugosidad en mm).
MATERIALES: Dict[str, Tuple[float, float]] = {
    "PVC": (150.0, 0.0015),
    "PE": (150.0, 0.007),
    "Acero": (120.0, 0.045),
    "Hierro galvanizado": (120.0, 0.15),
}

#: Velocidad recomendada en la succión, m/s. Por encima, la pérdida se come el
#: NPSH; muy por debajo, la tubería es innecesariamente cara.
V_SUCCION_MAX = 1.5
V_SUCCION_MIN = 0.6

#: Altura de aspiración a partir de la cual se avisa: en la práctica una bomba
#: centrífuga no aspira bien más de 6 o 7 m, y en altura, menos.
ASPIRACION_MAXIMA = 6.0


@dataclass
class LineaSuccion:
    """La tubería que va del agua a la brida de aspiración de la bomba."""

    di_mm: float = 100.0
    longitud_m: float = 6.0
    material: str = "PVC"
    #: accesorio -> cuántos hay
    accesorios: Dict[str, int] = field(
        default_factory=lambda: {"valvula_pie": 1, "codo_90": 1, "reduccion": 1}
    )
    #: altura del eje de la bomba sobre el nivel del agua, m: positiva si
    #: aspira, negativa si está ahogada (en carga)
    altura_eje_m: float = 2.0
    temperatura_c: float = 25.0
    altitud_m: float = 0.0
    metodo: str = "HW"
    #: pérdida tecleada a mano: si se da, manda sobre la tubería y no depende
    #: del caudal (lo que hacía el plugin hasta la 0.27)
    perdida_fija: Optional[float] = None

    @property
    def di_m(self) -> float:
        return max(1e-6, self.di_mm / 1000.0)

    @property
    def area_m2(self) -> float:
        import math

        return math.pi * self.di_m ** 2 / 4.0

    def coeficientes(self) -> Tuple[float, float]:
        return MATERIALES.get(self.material, MATERIALES["PVC"])

    def k_total(self) -> float:
        return sum(
            ACCESORIOS[clave][1] * max(0, int(n))
            for clave, n in self.accesorios.items()
            if clave in ACCESORIOS
        )

    def velocidad(self, q_m3s: float) -> float:
        return abs(q_m3s) / self.area_m2

    def perdida_continua(self, q_m3s: float) -> float:
        if q_m3s <= 0 or self.longitud_m <= 0:
            return 0.0
        c, rug = self.coeficientes()
        return hyd.hf(abs(q_m3s), self.longitud_m, self.di_m, self.metodo, c, rug)

    def perdida_local(self, q_m3s: float) -> float:
        v = self.velocidad(q_m3s)
        return self.k_total() * v * v / (2.0 * hyd.G)

    def perdida(self, q_m3s: float) -> float:
        """Pérdida total en la succión con ese caudal, m."""
        if self.perdida_fija is not None:
            return max(0.0, float(self.perdida_fija))
        return self.perdida_continua(q_m3s) + self.perdida_local(q_m3s)

    def npsh_disponible(self, q_m3s: float) -> float:
        return npsh_mod.npsh_disponible(
            self.altura_eje_m, self.perdida(q_m3s), self.altitud_m, self.temperatura_c
        )

    def detalle(self, q_m3s: float) -> str:
        """Texto corto para la tabla de la ADT."""
        if self.perdida_fija is not None:
            return "tecleada a mano"
        return (
            tr("DI {di_mm:g} mm, {longitud_m:g} m de {material}, ΣK {k_total:.1f}, v {velocidad_q_m3s:.2f} m/s").format(di_mm=self.di_mm, longitud_m=self.longitud_m, material=self.material, k_total=self.k_total(), velocidad_q_m3s=self.velocidad(q_m3s))
        )

    def avisos(self, q_m3s: float) -> List[str]:
        salida = []
        v = self.velocidad(q_m3s) if self.perdida_fija is None else 0.0
        if v > V_SUCCION_MAX:
            salida.append(
                tr("La succión va a {v:.2f} m/s con {q_m3s_1000:.2f} L/s: pase de {v_succion_max:g} m/s y la pérdida se come el NPSH. Use un diámetro mayor que {di_mm:g} mm (la succión suele ir un diámetro por encima de la brida de la bomba).").format(v=v, q_m3s_1000=q_m3s * 1000, v_succion_max=V_SUCCION_MAX, di_mm=self.di_mm)
            )
        elif 0 < v < V_SUCCION_MIN * 0.5:
            salida.append(
                tr("La succión va a solo {v:.2f} m/s: el diámetro de {di_mm:g} mm sobra, y con agua turbia puede sedimentar.").format(v=v, di_mm=self.di_mm)
            )
        if self.altura_eje_m > ASPIRACION_MAXIMA:
            salida.append(
                tr("El eje de la bomba está {altura_eje_m:.1f} m sobre el agua: pasado de unos {aspiracion_maxima:g} m una centrífuga no aspira bien. Baje la bomba o use una sumergible.").format(altura_eje_m=self.altura_eje_m, aspiracion_maxima=ASPIRACION_MAXIMA)
            )
        return salida


@dataclass
class PuntoNPSH:
    etiqueta: str
    caudal_m3s: float
    npsh_d: float
    npsh_r: float          # 0 si la ficha no lo trae

    @property
    def margen(self) -> Optional[float]:
        return self.npsh_d - self.npsh_r if self.npsh_r > 0 else None


@dataclass
class ResultadoNPSH:
    """El NPSH de la instalación en cada punto en que trabajará la bomba."""

    linea: LineaSuccion
    bomba: str = ""
    puntos: List[PuntoNPSH] = field(default_factory=list)
    hay_npshr: bool = False
    mensajes: List[str] = field(default_factory=list)

    @property
    def peor(self) -> Optional[PuntoNPSH]:
        """El punto de menos margen; sin NPSHr, el de menos NPSH disponible."""
        if not self.puntos:
            return None
        if self.hay_npshr:
            return min(self.puntos, key=lambda p: p.margen)
        return min(self.puntos, key=lambda p: p.npsh_d)

    @property
    def veredicto(self) -> str:
        p = self.peor
        if p is None or not self.hay_npshr:
            return "sin_dato"
        if p.margen < 0:
            return "cavita"
        if p.margen < margen_exigido(p.npsh_r):
            return "justo"
        return "ok"


def margen_exigido(npsh_r: float) -> float:
    """Lo que se pide de sobra: 0.5 m o el 30 % del requerido, lo mayor.

    Es el mismo criterio que la ventana de la ficha; el 30 % cubre que el
    NPSHr de catálogo es el del 3 % de caída de altura, que ya es cavitación
    incipiente, no ausencia de cavitación.
    """
    return max(0.5, 0.3 * npsh_r)


def evaluar(
    linea: LineaSuccion,
    puntos: Sequence[Tuple[str, float]],
    curva=None,
    velocidad: float = 1.0,
) -> ResultadoNPSH:
    """NPSH disponible y requerido en cada punto (etiqueta, caudal m³/s)."""
    res = ResultadoNPSH(linea=linea, bomba=getattr(curva, "nombre", "") or "")
    res.hay_npshr = bool(curva is not None and getattr(curva, "npshr", None))
    for etiqueta, q in puntos:
        if q is None or q <= 0:
            continue
        npsh_r = curva.npsh_requerido(q, velocidad) if res.hay_npshr else 0.0
        res.puntos.append(PuntoNPSH(etiqueta, q, linea.npsh_disponible(q), npsh_r))
    peor = res.peor
    if peor is None:
        return res
    q_max = max(p.caudal_m3s for p in res.puntos)
    res.mensajes.extend(linea.avisos(q_max))
    if not res.hay_npshr:
        res.mensajes.append(
            tr("NPSH disponible {peor_npsh_d:.2f} m con {peor_caudal_m3s_10:.2f} L/s ({peor_etiqueta}). La curva de la bomba no trae el NPSH requerido: cópielo de la ficha del fabricante (Curva desde ficha técnica) para comprobar la cavitación.").format(peor_npsh_d=peor.npsh_d, peor_caudal_m3s_10=peor.caudal_m3s * 1000, peor_etiqueta=peor.etiqueta)
        )
        return res
    if peor.margen < 0:
        res.mensajes.append(
            tr("La bomba cavita en {peor_etiqueta}: con {peor_caudal_m3s_10:.2f} L/s necesita {peor_npsh_r:.2f} m de NPSH y la instalación le da {peor_npsh_d:.2f} m. Baje la bomba, acorte la succión, aumente su diámetro o quite accesorios.").format(peor_etiqueta=peor.etiqueta, peor_caudal_m3s_10=peor.caudal_m3s * 1000, peor_npsh_r=peor.npsh_r, peor_npsh_d=peor.npsh_d)
        )
    elif peor.margen < margen_exigido(peor.npsh_r):
        res.mensajes.append(
            tr("NPSH justo en {peor_etiqueta}: {peor_margen:.2f} m de margen con {peor_caudal_m3s_10:.2f} L/s (se piden al menos {margen_exigido_peo:.2f} m).").format(peor_etiqueta=peor.etiqueta, peor_margen=peor.margen, peor_caudal_m3s_10=peor.caudal_m3s * 1000, margen_exigido_peo=margen_exigido(peor.npsh_r))
        )
    else:
        res.mensajes.append(
            tr("NPSH suficiente: margen mínimo de {peor_margen:.2f} m, en {peor_etiqueta} con {peor_caudal_m3s_10:.2f} L/s.").format(peor_margen=peor.margen, peor_etiqueta=peor.etiqueta, peor_caudal_m3s_10=peor.caudal_m3s * 1000)
        )
    return res


def curvas_npsh(linea: LineaSuccion, q_max_m3s: float, curva=None, velocidad: float = 1.0,
                n: int = 25):
    """Las dos curvas para el gráfico, como [(Q L/s, m)]."""
    if q_max_m3s <= 0:
        return [], []
    qs = [q_max_m3s * i / (n - 1) for i in range(n)]
    disponible = [(q * 1000.0, linea.npsh_disponible(q)) for q in qs]
    requerido = []
    if curva is not None and getattr(curva, "npshr", None):
        requerido = [(q * 1000.0, curva.npsh_requerido(q, velocidad)) for q in qs[1:]]
    return disponible, requerido


def texto(res: ResultadoNPSH) -> str:
    """El bloque de la salida de la ADT."""
    linea = res.linea
    lineas = ["", "SUCCIÓN Y NPSH", ""]
    if linea.perdida_fija is not None:
        lineas.append(tr("  Pérdida           {linea_perdida_fija:8.2f} m (tecleada a mano)").format(linea_perdida_fija=linea.perdida_fija))
    else:
        lineas.append(
            tr("  Tubería           DI {linea_di_mm:g} mm, {linea_longitud_m:g} m de {linea_material}, ΣK = {linea_k_total:.2f}").format(linea_di_mm=linea.di_mm, linea_longitud_m=linea.longitud_m, linea_material=linea.material, linea_k_total=linea.k_total())
        )
    lineas.append(tr("  Eje sobre el agua {linea_altura_eje_m:8.2f} m").format(linea_altura_eje_m=linea.altura_eje_m))
    lineas.append(
        tr("  Atmosférica       {npsh_mod_presion_a:8.2f} m (a {linea_altitud_m:.0f} m.s.n.m.)").format(npsh_mod_presion_a=npsh_mod.presion_atmosferica_mca(linea.altitud_m), linea_altitud_m=linea.altitud_m)
    )
    lineas.append(
        tr("  Vapor             {npsh_mod_presion_v:8.2f} m (agua a {linea_temperatura:.0f} °C)").format(npsh_mod_presion_v=npsh_mod.presion_vapor_mca(linea.temperatura_c), linea_temperatura=linea.temperatura_c)
    )
    lineas.append("")
    lineas.append(tr("  Punto              Q (L/s)   hf succ.   NPSHd   NPSHr   margen"))
    for p in res.puntos:
        hf = linea.perdida(p.caudal_m3s)
        r = f"{p.npsh_r:7.2f}" if p.npsh_r > 0 else "     --"
        m = f"{p.margen:8.2f}" if p.margen is not None else "      --"
        lineas.append(
            f"  {p.etiqueta:<16} {p.caudal_m3s * 1000:8.2f}  {hf:8.2f}  {p.npsh_d:7.2f} {r} {m}"
        )
    lineas.append("")
    lineas.extend(f"  {m}" for m in res.mensajes)
    return "\n".join(lineas)
