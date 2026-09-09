"""Curvas de bomba y punto de funcionamiento. Puro Python, sin QGIS.

Una bomba se modela como EPANET la modela: **un tramo**, no un nodo. Va entre el
nodo de succión (el pozo, el reservorio o la cisterna, de carga fija) y el nodo
de impulsión del que arranca la red. Lo que la define es su curva H-Q.

Se admiten tres formas de darla, las mismas de EPANET:

* **Un punto** (caudal y altura de diseño). EPANET completa la curva suponiendo
  altura a caudal cero igual al 133% de la de diseño y caudal máximo igual al
  doble del de diseño. Es lo que se usa cuando aún no hay bomba elegida.
* **Tres puntos** (cierre, diseño y caudal máximo). Se ajusta H = h0 - b·Q^c,
  con el mismo algoritmo que EPANET (`powercurve`), de modo que el plugin y el
  motor vean exactamente la misma curva.
* **Varios puntos** de un catálogo de fabricante. Como EPANET, se interpola
  linealmente entre ellos.

El punto de funcionamiento es el corte de la curva de la bomba con la curva
resistente del sistema, H = H_est + K·Q². Es lo que de verdad va a dar la bomba
instalada, que casi nunca coincide con la ADT de diseño.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from typing import Callable, List, Optional, Tuple

Punto = Tuple[float, float]          # (caudal m3/s, altura m)

#: Cuánto se baja cada punto para que la curva quede estrictamente decreciente
#: al escribir el INP. Un milímetro: EPANET solo exige que baje, y las tablas de
#: catálogo vienen redondeadas a media unidad, así que esto es dos órdenes de
#: magnitud menos que la resolución de la propia tabla y tres menos que la
#: tolerancia con que el fabricante la garantiza.
PASO_MONOTONO = 0.001

# una sola gravedad para todo el plugin: si la potencia de la bomba usara 9.81 y
# la pérdida de carga 9.80665, dos cálculos del mismo proyecto no cuadrarían
from .hidraulica import G, RHO   # noqa: F401


# ---------------------------------------------------------------------------
# utilidades numéricas
# ---------------------------------------------------------------------------


def _interpolar(puntos: List[Punto], x: float) -> float:
    """Interpolación lineal, con el valor del extremo fuera del rango.

    Extrapolar el rendimiento o el NPSH más allá de lo que trae la ficha sería
    inventar: fuera del rango medido se devuelve el valor del extremo, y quien
    llama ya avisa de que el punto se sale del catálogo.
    """
    if not puntos:
        return 0.0
    if len(puntos) == 1 or x <= puntos[0][0]:
        return puntos[0][1]
    if x >= puntos[-1][0]:
        return puntos[-1][1]
    for (xa, ya), (xb, yb) in zip(puntos, puntos[1:]):
        if xa <= x <= xb:
            if xb == xa:
                return ya
            t = (x - xa) / (xb - xa)
            return ya + (yb - ya) * t
    return puntos[-1][1]


def _vertice_parabola(a: Punto, b: Punto, c: Punto) -> Optional[Punto]:
    """Vértice de la parábola que pasa por los tres puntos, o None si no la hay."""
    (x1, y1), (x2, y2), (x3, y3) = a, b, c
    d = (x1 - x2) * (x1 - x3) * (x2 - x3)
    if abs(d) < 1e-18:
        return None
    A = (x3 * (y2 - y1) + x2 * (y1 - y3) + x1 * (y3 - y2)) / d
    if A >= 0:                      # no tiene máximo
        return None
    B = (x3 * x3 * (y1 - y2) + x2 * x2 * (y3 - y1) + x1 * x1 * (y2 - y3)) / d
    C = (
        x2 * x3 * (x2 - x3) * y1
        + x3 * x1 * (x3 - x1) * y2
        + x1 * x2 * (x1 - x2) * y3
    ) / d
    xv = -B / (2.0 * A)
    return (xv, A * xv * xv + B * xv + C)


# ---------------------------------------------------------------------------
# Curva
# ---------------------------------------------------------------------------


@dataclass
class CurvaBomba:
    """Curva H-Q. Los caudales se guardan en m3/s y las alturas en m.

    Una ficha técnica trae además el rendimiento y el NPSH requerido para los
    mismos caudales. Van en listas aparte y no en una tupla de cuatro porque casi
    siempre están medidos en menos puntos que la curva H-Q, y porque el .INP solo
    se lleva la H-Q: lo demás sirve para elegir la bomba, no para resolver la red.
    """

    puntos: List[Punto] = field(default_factory=list)
    nombre: str = ""
    #: (caudal m3/s, rendimiento en fracción 0-1)
    rendimientos: List[Punto] = field(default_factory=list)
    #: (caudal m3/s, NPSH requerido en m)
    npshr: List[Punto] = field(default_factory=list)
    #: lo que diga la ficha: marca, modelo, diámetro de impulsor, rpm
    ficha: str = ""
    #: potencia nominal del motor (P2) en kW, si la ficha la trae
    potencia_kw: float = 0.0
    #: rendimiento máximo, en fracción. Muchos catálogos imprimen el máximo como
    #: número aunque las isolíneas de rendimiento solo estén dibujadas; con él
    #: se puede acotar por abajo la potencia que pide un punto de trabajo.
    rendimiento_max: float = 0.0
    #: de dónde salió. Vacío = la tecleó el usuario; si no, el catálogo de
    #: fábrica que la trae, y entonces no se guarda en el archivo del usuario.
    fuente: str = ""

    @property
    def de_fabrica(self) -> bool:
        return bool(self.fuente)

    # ---- construcción ------------------------------------------------

    @staticmethod
    def de_un_punto(q_m3s: float, h_m: float, nombre: str = "") -> "CurvaBomba":
        """Regla de EPANET: cierre a 1.33·H y caudal máximo a 2·Q."""
        if q_m3s <= 0 or h_m <= 0:
            return CurvaBomba(nombre=nombre)
        return CurvaBomba(
            puntos=[(0.0, 1.33 * h_m), (q_m3s, h_m), (2.0 * q_m3s, 0.0)],
            nombre=nombre,
        )

    @staticmethod
    def desde_texto(texto: str, nombre: str = "") -> "CurvaBomba":
        """Lee «q1,h1; q2,h2; …» con el caudal en L/s y la altura en m."""
        puntos: List[Punto] = []
        for trozo in (texto or "").replace("\n", ";").split(";"):
            trozo = trozo.strip()
            if not trozo:
                continue
            partes = trozo.replace("\t", " ").split(",")
            if len(partes) != 2:
                partes = trozo.split()
            if len(partes) != 2:
                continue
            try:
                q_ls, h = float(partes[0]), float(partes[1])
            except ValueError:
                continue
            puntos.append((q_ls / 1000.0, h))
        return CurvaBomba(puntos=sorted(puntos), nombre=nombre)

    def a_texto(self, dec_q: int = 3, dec_h: int = 2) -> str:
        return "; ".join(
            f"{q * 1000.0:.{dec_q}f},{h:.{dec_h}f}" for q, h in self.ordenada()
        )

    # ---- consulta ----------------------------------------------------

    def ordenada(self) -> List[Punto]:
        return sorted(self.puntos)

    @property
    def vacia(self) -> bool:
        return len(self.puntos) < 1

    def h0(self) -> float:
        """Altura a caudal cero (cierre)."""
        pts = self.ordenada()
        if not pts:
            return 0.0
        if pts[0][0] <= 1e-12:
            return pts[0][1]
        coef = self.coeficientes()
        if coef is not None:
            return coef[0]
        # extrapolación lineal hacia Q = 0 con los dos primeros puntos
        if len(pts) >= 2:
            (q1, h1), (q2, h2) = pts[0], pts[1]
            if q2 != q1:
                return h1 + (h1 - h2) * q1 / (q2 - q1)
        return pts[0][1]

    def q_max(self) -> float:
        """Caudal con altura nula."""
        pts = self.ordenada()
        if not pts:
            return 0.0
        if pts[-1][1] <= 1e-12:
            return pts[-1][0]
        coef = self.coeficientes()
        if coef is not None:
            h0, b, c = coef
            if b > 0 and h0 > 0:
                return (h0 / b) ** (1.0 / c)
        return pts[-1][0]

    def coeficientes(self) -> Optional[Tuple[float, float, float]]:
        """(h0, b, c) de H = h0 - b·Q^c, con el algoritmo de EPANET.

        Solo se ajusta con exactamente tres puntos, igual que EPANET: con más se
        interpola linealmente y con menos no hay ajuste posible.
        """
        pts = self.ordenada()
        if len(pts) != 3:
            return None
        (q0, h0), (q1, h1), (q2, h2) = pts
        if q0 > 1e-12:
            return None                     # el primer punto debe ser el de cierre
        if not (h0 > h1 > h2 >= 0.0) or not (0 < q1 < q2):
            return None
        h4, h5 = h0 - h1, h0 - h2
        if h4 <= 1e-12 or h5 <= 1e-12:
            return None
        try:
            c = math.log(h5 / h4) / math.log(q2 / q1)
        except (ValueError, ZeroDivisionError):
            return None
        if not (0.0 < c <= 20.0):
            return None
        b = h4 / (q1 ** c)
        if b <= 0:
            return None
        return h0, b, c

    def carga(self, q_m3s: float, velocidad: float = 1.0) -> float:
        """Altura que da la bomba a ese caudal, en m.

        `velocidad` es el ajuste relativo de giro. Por las leyes de semejanza la
        altura escala con n² y el caudal con n, de modo que la curva a velocidad
        n es H(Q) = n²·H₁(Q/n), es decir n²·h0 - b·n^(2-c)·Q^c. Es la misma
        expresión que usa EPANET en `pumpcoeff`; con n²·h0 - b·(Q/n)^c —el
        despiste fácil— la altura se desvía unos centímetros y el caudal deja de
        coincidir con el motor.
        """
        n = velocidad if velocidad and velocidad > 0 else 1.0
        q = max(0.0, q_m3s)
        coef = self.coeficientes()
        if coef is not None:
            h0, b, c = coef
            return n * n * (h0 - b * ((q / n) ** c))

        pts = self.ordenada()
        if not pts:
            return 0.0
        if len(pts) == 1:
            return CurvaBomba.de_un_punto(*pts[0]).carga(q, n)

        # interpolación lineal sobre la curva reducida a velocidad nominal
        qr = q / n
        escala = n * n
        if qr <= pts[0][0]:
            return escala * self.h0()
        for (qa, ha), (qb, hb) in zip(pts, pts[1:]):
            if qr <= qb:
                if qb == qa:
                    return escala * hb
                t = (qr - qa) / (qb - qa)
                return escala * (ha + t * (hb - ha))
        # más allá del último punto: prolongación de la última recta
        (qa, ha), (qb, hb) = pts[-2], pts[-1]
        pendiente = (hb - ha) / (qb - qa) if qb != qa else 0.0
        return escala * (hb + pendiente * (qr - qb))

    def caudal_para(self, h_m: float, velocidad: float = 1.0) -> float:
        """Caudal al que la bomba da esa altura (0 si no la alcanza)."""
        n = velocidad if velocidad and velocidad > 0 else 1.0
        if h_m >= self.carga(0.0, n):
            return 0.0
        alto = max(self.q_max() * n * 1.5, 1e-6)
        if self.carga(alto, n) > h_m:
            return alto
        bajo = 0.0
        for _ in range(200):
            medio = 0.5 * (bajo + alto)
            if self.carga(medio, n) > h_m:
                bajo = medio
            else:
                alto = medio
        return 0.5 * (bajo + alto)

    # ---- rendimiento y NPSH -------------------------------------------

    def rendimiento(self, q_m3s: float, velocidad: float = 1.0) -> float:
        """Rendimiento interpolado, en fracción. 0 si la ficha no lo trae.

        Con variador, el rendimiento es aproximadamente el mismo en los puntos
        homólogos —los de igual Q/n—, así que se consulta la curva en Q/n y no
        en Q. Es la hipótesis habitual de las leyes de semejanza; deja de valer
        para reducciones fuertes de velocidad, donde el rendimiento real cae.
        """
        if not self.rendimientos or velocidad <= 0:
            return 0.0
        return max(0.0, min(1.0, _interpolar(sorted(self.rendimientos), q_m3s / velocidad)))

    def npsh_requerido(self, q_m3s: float, velocidad: float = 1.0) -> float:
        """NPSH requerido interpolado, en metros. 0 si la ficha no lo trae.

        Escala como la altura: n²·NPSHr(Q/n).
        """
        if not self.npshr or velocidad <= 0:
            return 0.0
        return max(0.0, velocidad * velocidad * _interpolar(sorted(self.npshr), q_m3s / velocidad))

    def bep(self, velocidad: float = 1.0) -> Optional[Tuple[float, float]]:
        """Punto de mejor eficiencia: (caudal m³/s, rendimiento en fracción).

        No se devuelve el punto tabulado más alto sin más: la ficha da el
        rendimiento cada pocos m³/h y el máximo real cae casi siempre entre dos
        de ellos. Se ajusta una parábola por los tres puntos alrededor del mayor,
        que es lo que hace cualquiera a mano sobre el gráfico del catálogo.
        """
        pts = sorted(self.rendimientos)
        if not pts:
            return None
        i = max(range(len(pts)), key=lambda k: pts[k][1])
        if 0 < i < len(pts) - 1:
            vertice = _vertice_parabola(pts[i - 1], pts[i], pts[i + 1])
            if vertice is not None:
                q, e = vertice
                if pts[i - 1][0] <= q <= pts[i + 1][0] and e >= pts[i][1]:
                    return (q * velocidad, min(1.0, e))
        q, e = pts[i]
        return (q * velocidad, e)

    def ventana_bep(
        self, inferior: float = 0.70, superior: float = 1.20, velocidad: float = 1.0
    ) -> Optional[Tuple[float, float]]:
        """Caudales entre los que conviene que trabaje la bomba, en m³/s.

        Fuera del 70-120% del caudal del BEP la recirculación interna hace
        vibrar el rodete: se acorta la vida del sello y de los rodamientos, y el
        consumo por metro cúbico sube. Los fabricantes suelen marcar esa franja
        en el propio catálogo.
        """
        punto = self.bep(velocidad)
        if punto is None or punto[0] <= 0:
            return None
        return (inferior * punto[0], superior * punto[0])

    # ---- validación --------------------------------------------------

    def problemas(self) -> List[str]:
        """Lo que impide usar la curva. Los tramos planos NO están aquí.

        La tabla de un fabricante viene redondeada —Pedrollo da las alturas de
        media en media unidad— y eso produce tramos planos: «44, 44, 44, 42».
        No es un error de la curva, es la resolución de la tabla, y rechazarla
        por eso dejaría fuera medio catálogo. Lo que sí es un error es que la
        altura **vuelva a subir después de haber bajado**: eso no lo hace
        ninguna bomba y delata un número mal copiado.

        Una subida al principio, en cambio, es real: hay rodetes cuyo máximo no
        está en el cierre sino algo más adelante (el F 80/250 de Pedrollo sube
        de 88.5 a 89.5 m antes de caer). Se avisa, no se rechaza; lo trata
        `estrictamente_decreciente()` al escribir el INP.
        """
        pts = self.ordenada()
        if not pts:
            return ["La curva de la bomba no tiene ningún punto."]
        if len(pts) == 1:
            q, h = pts[0]
            if q <= 0 or h <= 0:
                return ["El punto de diseño necesita caudal y altura positivos."]
            return []
        problemas: List[str] = []
        bajando = False
        for (qa, ha), (qb, hb) in zip(pts, pts[1:]):
            if qb <= qa:
                problemas.append(
                    f"Hay dos puntos con el mismo caudal ({qa * 1000:.2f} L/s)."
                )
                continue
            if hb < ha:
                bajando = True
            elif hb > ha and bajando:
                problemas.append(
                    f"La altura vuelve a subir después de haber bajado: "
                    f"{qa * 1000:.2f} L/s → {ha:.2f} m y {qb * 1000:.2f} L/s → "
                    f"{hb:.2f} m. Revise ese punto: una curva de bomba baja de "
                    "forma sostenida a partir de su máximo."
                )
        # tolerar la subida inicial no puede llegar a tolerar una curva que solo
        # sube: eso no es una bomba, y con la regla «sube y luego baja» a secas
        # pasaría, porque la bajada nunca llega
        if not bajando and not problemas:
            problemas.append(
                "La altura no baja en ningún tramo. Una curva de bomba tiene que "
                "ser decreciente a partir de su máximo: revise si están "
                "intercambiadas las columnas de caudal y de altura."
            )
        if len(pts) == 3 and self.coeficientes() is None and not problemas:
            problemas.append(
                "Con tres puntos EPANET ajusta H = h0 - b·Q^c y estos no lo "
                "permiten: el primero debe ser el de cierre (caudal 0) y la "
                "curva debe caer de forma sostenida."
            )
        return problemas

    def avisos(self) -> List[str]:
        """Lo que conviene saber de la curva sin que impida usarla."""
        pts = self.ordenada()
        planos = sum(1 for a, b in zip(pts, pts[1:]) if abs(b[1] - a[1]) < 1e-12)
        salida: List[str] = []
        if planos:
            salida.append(
                f"La curva tiene {planos} tramo(s) con la misma altura, cosa "
                "normal en una tabla de catálogo redondeada. EPANET no admite "
                "curvas planas, así que al escribir el INP se bajan esos puntos "
                f"{PASO_MONOTONO * 1000:.0f} mm, muy por debajo de la tolerancia "
                "de la propia curva."
            )
        return salida

    def estrictamente_decreciente(self, paso: float = 0.0) -> "CurvaBomba":
        """Copia con la altura siempre bajando, para EPANET.

        EPANET rechaza con «Error 227: invalid head curve for pump» cualquier
        curva cuya altura no baje en todos los tramos, y las tablas de catálogo
        vienen redondeadas, así que traen tramos planos y a veces una subida al
        principio. Se arregla de dos maneras distintas, y la diferencia importa:

        * **El tramo plano** viene del redondeo —Pedrollo da las alturas de
          media en media unidad—, así que se baja el punto un milímetro. Es dos
          órdenes de magnitud menos que la resolución de la tabla y tres menos
          que la tolerancia con que el fabricante garantiza la curva (EN ISO
          9906 grado 3B).
        * **La subida inicial** es real: hay rodetes cuyo máximo no está en el
          cierre. Ahí no se baja nada —bajar el pico del F 80/250A de 89.5 a
          88.5 m sería contarle a EPANET una bomba que no es—: se **quitan** los
          puntos anteriores al máximo. La curva empieza donde empieza a bajar,
          que es la única parte que EPANET sabe representar, y ni un solo número
          de los que quedan está tocado más de un milímetro.

        No se toca la curva guardada: esto devuelve una copia, y el catálogo
        conserva los números tal como los imprime el fabricante.
        """
        paso = paso or PASO_MONOTONO
        pts = self.ordenada()
        if len(pts) < 2:
            return self
        cima = max(range(len(pts)), key=lambda i: pts[i][1])
        # nunca dejar menos de dos puntos: si el máximo fuera el último, la
        # curva entera es creciente y eso no se arregla quitando puntos
        cima = min(cima, len(pts) - 2)
        salida = [pts[cima]]
        for q, h in pts[cima + 1:]:
            salida.append((q, min(h, salida[-1][1] - paso)))
        return replace(self, puntos=salida)

    # ---- serialización ------------------------------------------------

    def to_dict(self) -> dict:
        d = {
            "nombre": self.nombre,
            "puntos_ls_m": [[q * 1000.0, h] for q, h in self.ordenada()],
        }
        if self.ficha:
            d["ficha"] = self.ficha
        if self.rendimientos:
            d["rendimiento_ls_pct"] = [
                [q * 1000.0, e * 100.0] for q, e in sorted(self.rendimientos)
            ]
        if self.npshr:
            d["npshr_ls_m"] = [[q * 1000.0, v] for q, v in sorted(self.npshr)]
        if self.potencia_kw:
            d["potencia_kw"] = self.potencia_kw
        if self.rendimiento_max:
            d["rendimiento_max_pct"] = self.rendimiento_max * 100.0
        if self.fuente:
            d["fuente"] = self.fuente
        return d

    @staticmethod
    def from_dict(d: dict) -> "CurvaBomba":
        pts = [(float(q) / 1000.0, float(h)) for q, h in d.get("puntos_ls_m", [])]
        rend = [
            (float(q) / 1000.0, float(e) / 100.0)
            for q, e in d.get("rendimiento_ls_pct", [])
        ]
        npsh = [(float(q) / 1000.0, float(v)) for q, v in d.get("npshr_ls_m", [])]
        return CurvaBomba(
            puntos=sorted(pts),
            nombre=str(d.get("nombre", "")),
            rendimientos=sorted(rend),
            npshr=sorted(npsh),
            ficha=str(d.get("ficha", "")),
            # opcionales: un archivo escrito por una versión anterior no los
            # trae y tiene que seguir leyéndose igual
            potencia_kw=float(d.get("potencia_kw", 0.0) or 0.0),
            rendimiento_max=float(d.get("rendimiento_max_pct", 0.0) or 0.0) / 100.0,
            fuente=str(d.get("fuente", "")),
        )


@dataclass
class CatalogoBombas:
    """Curvas guardadas por el usuario. No trae modelos de fábrica inventados."""

    bombas: List[CurvaBomba] = field(default_factory=list)

    def buscar(self, nombre: str) -> Optional[CurvaBomba]:
        objetivo = (nombre or "").strip().lower()
        for b in self.bombas:
            if b.nombre.strip().lower() == objetivo:
                return b
        return None

    def to_json(self) -> str:
        return json.dumps(
            {"bombas": [b.to_dict() for b in self.bombas]}, indent=2, ensure_ascii=False
        )

    @staticmethod
    def from_json(texto: str) -> "CatalogoBombas":
        datos = json.loads(texto)
        return CatalogoBombas(
            bombas=[CurvaBomba.from_dict(d) for d in datos.get("bombas", [])]
        )


# ---------------------------------------------------------------------------
# Punto de funcionamiento
# ---------------------------------------------------------------------------


@dataclass
class PuntoFuncionamiento:
    caudal_m3s: float = 0.0
    altura_m: float = 0.0
    eficiencia: float = 0.0
    potencia_eje_kw: float = 0.0
    caudal_diseno_m3s: float = 0.0
    altura_diseno_m: float = 0.0
    h_estatica_m: float = 0.0
    k_sistema: float = 0.0
    mensajes: List[str] = field(default_factory=list)

    @property
    def caudal_ls(self) -> float:
        return self.caudal_m3s * 1000.0

    @property
    def caudal_m3h(self) -> float:
        return self.caudal_m3s * 3600.0

    @property
    def desvio_caudal(self) -> float:
        """Fracción en que el caudal real se aparta del de diseño."""
        if self.caudal_diseno_m3s <= 0:
            return 0.0
        return (self.caudal_m3s - self.caudal_diseno_m3s) / self.caudal_diseno_m3s


def curva_sistema(h_estatica: float, k: float) -> Callable[[float], float]:
    """H = H_est + K·Q², la curva resistente del sistema."""

    def h(q: float) -> float:
        return h_estatica + k * q * q

    return h


def k_sistema(adt: float, h_estatica: float, q_diseno_m3s: float) -> float:
    """Coeficiente resistente que hace pasar la parábola por el punto de diseño."""
    if q_diseno_m3s <= 0:
        return 0.0
    return max(0.0, adt - h_estatica) / (q_diseno_m3s * q_diseno_m3s)


def punto_de_funcionamiento(
    curva: CurvaBomba,
    adt: float,
    q_diseno_m3s: float,
    h_estatica: float,
    velocidad: float = 1.0,
    eficiencia: float = 0.0,
) -> PuntoFuncionamiento:
    """Corte de la curva de la bomba con la resistente del sistema.

    `adt` y `q_diseno_m3s` fijan la curva del sistema; `h_estatica` es la parte
    que no depende del caudal (desnivel, presión de operación, margen).
    """
    res = PuntoFuncionamiento(
        caudal_diseno_m3s=q_diseno_m3s,
        altura_diseno_m=adt,
        h_estatica_m=h_estatica,
        eficiencia=eficiencia,
    )
    if curva.vacia:
        res.mensajes.append("No hay curva de bomba definida.")
        return res
    if q_diseno_m3s <= 0:
        res.mensajes.append("Sin caudal de diseño no se puede trazar la curva del sistema.")
        return res

    k = k_sistema(adt, h_estatica, q_diseno_m3s)
    res.k_sistema = k
    sistema = curva_sistema(h_estatica, k)

    def diferencia(q: float) -> float:
        return curva.carga(q, velocidad) - sistema(q)

    if diferencia(0.0) <= 0:
        res.mensajes.append(
            f"La bomba no arranca contra este sistema: a caudal cero da "
            f"{curva.carga(0.0, velocidad):.1f} m y el sistema le exige "
            f"{h_estatica:.1f} m solo de altura estática."
        )
        return res

    alto = max(curva.q_max() * velocidad, q_diseno_m3s) * 2.0 + 1e-6
    if diferencia(alto) > 0:
        res.mensajes.append(
            "La curva de la bomba no llega a cortar a la del sistema en el rango "
            "explorado: revise los puntos de la curva."
        )
        return res

    bajo = 0.0
    for _ in range(200):
        medio = 0.5 * (bajo + alto)
        if diferencia(medio) > 0:
            bajo = medio
        else:
            alto = medio
    q = 0.5 * (bajo + alto)

    res.caudal_m3s = q
    res.altura_m = curva.carga(q, velocidad)
    if eficiencia > 0:
        res.potencia_eje_kw = potencia_kw(q, res.altura_m, eficiencia)

    desvio = res.desvio_caudal
    if desvio > 0.10:
        res.mensajes.append(
            f"La bomba queda holgada: daría {res.caudal_ls:.2f} L/s, un "
            f"{100 * desvio:.0f} % más que el caudal de diseño "
            f"({q_diseno_m3s * 1000:.2f} L/s). Trabajará a la derecha de su punto "
            "óptimo, con más consumo y más riesgo de cavitación; considere una "
            "bomba menor, recortar el impulsor o regular con válvula o variador."
        )
    elif desvio < -0.10:
        res.mensajes.append(
            f"La bomba se queda corta: daría {res.caudal_ls:.2f} L/s frente a los "
            f"{q_diseno_m3s * 1000:.2f} L/s de diseño ({100 * desvio:.0f} %). "
            "El riego tardaría más de lo previsto y los emisores más lejanos "
            "podrían no alcanzar su presión."
        )
    return res


def potencia_kw(q_m3s: float, h_m: float, eficiencia: float) -> float:
    if eficiencia <= 0:
        return 0.0
    return RHO * G * q_m3s * h_m / (1000.0 * eficiencia)


def potencia_minima_kw(curva: CurvaBomba, q_m3s: float, h_m: float) -> float:
    """Potencia al eje que **como mínimo** pide ese punto, en kW. 0 si no se sabe.

    Se calcula con el rendimiento **máximo** de la bomba, que es el mejor caso:
    la potencia real será mayor, porque el punto de trabajo rara vez cae justo
    en el de mejor eficiencia. Sirve para una comprobación de un solo sentido,
    que es la única honesta con este dato: si ni siquiera en el mejor caso el
    motor da la potencia, seguro que no vale. Al revés no dice nada.
    """
    if curva.rendimiento_max <= 0 or q_m3s <= 0 or h_m <= 0:
        return 0.0
    return potencia_kw(q_m3s, h_m, curva.rendimiento_max)


#: Cuánto se deja pasar antes de avisar de que el motor se queda corto.
#:
#: No es un margen de seguridad, es la precisión de los datos con los que se
#: hace la cuenta. El rendimiento viene impreso con dos cifras («69 %»), lo que
#: son ±0.7 %; la altura, redondeada a media unidad, que en las bombas pequeñas
#: llega a ±1.6 %. Un 10 % es cuatro veces ese ruido y sigue cazando el error
#: que este aviso busca: pedirle a una bomba de 1.5 kW un punto de 5.
#:
#: Sin margen, el aviso saltaba en la F 40/125B de Pedrollo, cuyo punto medio
#: pide un rendimiento del 69.74 % teniendo la familia un máximo impreso del
#: 69 %. No es un error del catálogo ni de la transcripción: es que 69 son 69,
#: no 69.00.
MARGEN_MOTOR = 0.10


def motor_suficiente(
    curva: CurvaBomba, q_m3s: float, h_m: float, margen: float = MARGEN_MOTOR
) -> Optional[str]:
    """Aviso si el motor de la ficha se queda corto. None si vale o no se sabe."""
    if curva.potencia_kw <= 0:
        return None
    minima = potencia_minima_kw(curva, q_m3s, h_m)
    if minima <= 0 or minima <= curva.potencia_kw * (1.0 + margen):
        return None
    return (
        f"El punto de trabajo ({q_m3s * 1000:.2f} L/s y {h_m:.2f} m) pide al "
        f"menos {minima:.2f} kW al eje —y eso suponiendo que la bomba trabaje "
        f"en su mejor rendimiento, el {curva.rendimiento_max * 100:g} %— "
        f"pero «{curva.nombre or 'la bomba'}» monta un motor de "
        f"{curva.potencia_kw:g} kW. Ese punto está fuera de la bomba: elija un "
        "modelo mayor o baje la altura."
    )


def tabla_curva(
    curva: CurvaBomba, q_max_m3s: float = 0.0, n: int = 11, velocidad: float = 1.0
) -> List[Tuple[float, float]]:
    """Puntos (Q en L/s, H en m) para dibujar o listar la curva."""
    tope = q_max_m3s or curva.q_max() * velocidad
    if tope <= 0:
        return []
    paso = tope / max(1, n - 1)
    return [
        (i * paso * 1000.0, curva.carga(i * paso, velocidad)) for i in range(n)
    ]


def grafico_ascii(
    curva: CurvaBomba,
    sistema: Optional[Callable[[float], float]] = None,
    q_max_m3s: float = 0.0,
    velocidad: float = 1.0,
    ancho: int = 46,
    alto: int = 14,
) -> str:
    """Curva de la bomba y, si se da, la del sistema, en caracteres.

    Un dibujo tosco pero inmediato: se ve de un vistazo si la bomba corta al
    sistema cerca del punto de diseño o muy lejos de él.
    """
    tope = q_max_m3s or curva.q_max() * velocidad
    if tope <= 0:
        return ""
    # La escala la manda la bomba: si la fijara el sistema, una curva resistente
    # que se dispara aplastaría la de la bomba contra el eje y no se vería nada.
    h_max = max(curva.carga(0.0, velocidad), 1e-9) * 1.05
    if h_max <= 0:
        return ""

    lienzo = [[" "] * ancho for _ in range(alto)]

    def pintar(funcion, simbolo):
        for col in range(ancho):
            q = tope * col / (ancho - 1)
            h = funcion(q)
            if h < 0 or h > h_max:
                continue
            fila = alto - 1 - int(round((alto - 1) * h / h_max))
            if 0 <= fila < alto:
                lienzo[fila][col] = simbolo

    pintar(lambda q: curva.carga(q, velocidad), "*")
    if sistema is not None:
        pintar(sistema, ".")

    lineas = [f"{h_max:7.1f} m ┤" + "".join(lienzo[0])]
    for fila in lienzo[1:-1]:
        lineas.append(" " * 9 + "│" + "".join(fila))
    lineas.append(f"{0.0:7.1f} m ┤" + "".join(lienzo[-1]))
    lineas.append(" " * 9 + "└" + "─" * ancho)
    lineas.append(" " * 10 + f"0{' ' * (ancho - 12)}{tope * 1000:6.1f} L/s")
    if sistema is not None:
        lineas.append(" " * 10 + "*  bomba      .  sistema")
    return "\n".join(lineas)
