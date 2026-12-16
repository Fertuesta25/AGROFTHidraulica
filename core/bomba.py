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
from typing import Callable, Dict, List, Optional, Tuple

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
from .i18n import tr
from .i18n import tr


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
    #: motobomba: la mueve un motor de combustión («gasolina», «diésel»); vacío
    #: en una electrobomba. Su giro se regula con el acelerador, así que la
    #: curva vale para cualquier velocidad relativa hasta 1 (las rpm de la ficha).
    combustible: str = ""
    #: rpm a las que está medida la curva (las de la ficha), 0 si no se sabe
    rpm: float = 0.0
    #: consumo de combustible a plena carga, L/h, si la ficha lo trae
    consumo_lh: float = 0.0
    #: fabricante («Hidrostal», «Pedrollo»…). Vacío = se deduce (`marca_de`).
    marca: str = ""

    @property
    def de_fabrica(self) -> bool:
        return bool(self.fuente)

    @property
    def regulable(self) -> bool:
        """Se le puede bajar el giro sin variador: una motobomba, con el acelerador."""
        return bool(self.combustible)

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
            return [tr("La curva de la bomba no tiene ningún punto.")]
        if len(pts) == 1:
            q, h = pts[0]
            if q <= 0 or h <= 0:
                return [tr("El punto de diseño necesita caudal y altura positivos.")]
            return []
        problemas: List[str] = []
        bajando = False
        for (qa, ha), (qb, hb) in zip(pts, pts[1:]):
            if qb <= qa:
                problemas.append(
                    tr("Hay dos puntos con el mismo caudal ({qa_1000:.2f} L/s).").format(qa_1000=qa * 1000)
                )
                continue
            if hb < ha:
                bajando = True
            elif hb > ha and bajando:
                problemas.append(
                    tr("La altura vuelve a subir después de haber bajado: {qa_1000:.2f} L/s → {ha:.2f} m y {qb_1000:.2f} L/s → {hb:.2f} m. Revise ese punto: una curva de bomba baja de forma sostenida a partir de su máximo.").format(qa_1000=qa * 1000, ha=ha, qb_1000=qb * 1000, hb=hb)
                )
        # tolerar la subida inicial no puede llegar a tolerar una curva que solo
        # sube: eso no es una bomba, y con la regla «sube y luego baja» a secas
        # pasaría, porque la bajada nunca llega
        if not bajando and not problemas:
            problemas.append(
                tr("La altura no baja en ningún tramo. Una curva de bomba tiene que "
                "ser decreciente a partir de su máximo: revise si están "
                "intercambiadas las columnas de caudal y de altura.")
            )
        if len(pts) == 3 and self.coeficientes() is None and not problemas:
            problemas.append(
                tr("Con tres puntos EPANET ajusta H = h0 - b·Q^c y estos no lo "
                "permiten: el primero debe ser el de cierre (caudal 0) y la "
                "curva debe caer de forma sostenida.")
            )
        return problemas

    def avisos(self) -> List[str]:
        """Lo que conviene saber de la curva sin que impida usarla."""
        pts = self.ordenada()
        planos = sum(1 for a, b in zip(pts, pts[1:]) if abs(b[1] - a[1]) < 1e-12)
        salida: List[str] = []
        if planos:
            salida.append(
                tr("La curva tiene {planos} tramo(s) con la misma altura, cosa normal en una tabla de catálogo redondeada. EPANET no admite curvas planas, así que al escribir el INP se bajan esos puntos {paso_monotono_1000:.0f} mm, muy por debajo de la tolerancia de la propia curva.").format(planos=planos, paso_monotono_1000=PASO_MONOTONO * 1000)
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
        if self.combustible:
            d["combustible"] = self.combustible
        if self.rpm:
            d["rpm"] = self.rpm
        if self.consumo_lh:
            d["consumo_lh"] = self.consumo_lh
        if self.marca:
            d["marca"] = self.marca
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
            combustible=str(d.get("combustible", "")),
            rpm=float(d.get("rpm", 0.0) or 0.0),
            consumo_lh=float(d.get("consumo_lh", 0.0) or 0.0),
            marca=str(d.get("marca", "") or ""),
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
        res.mensajes.append(tr("No hay curva de bomba definida."))
        return res
    if q_diseno_m3s <= 0:
        res.mensajes.append(tr("Sin caudal de diseño no se puede trazar la curva del sistema."))
        return res

    k = k_sistema(adt, h_estatica, q_diseno_m3s)
    res.k_sistema = k
    sistema = curva_sistema(h_estatica, k)

    def diferencia(q: float) -> float:
        return curva.carga(q, velocidad) - sistema(q)

    if diferencia(0.0) <= 0:
        res.mensajes.append(
            tr("La bomba no arranca contra este sistema: a caudal cero da {curva_carga_0_0_ve:.1f} m y el sistema le exige {h_estatica:.1f} m solo de altura estática.").format(curva_carga_0_0_ve=curva.carga(0.0, velocidad), h_estatica=h_estatica)
        )
        return res

    alto = max(curva.q_max() * velocidad, q_diseno_m3s) * 2.0 + 1e-6
    if diferencia(alto) > 0:
        res.mensajes.append(
            tr("La curva de la bomba no llega a cortar a la del sistema en el rango "
            "explorado: revise los puntos de la curva.")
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
            tr("La bomba queda holgada: daría {res_caudal_ls:.2f} L/s, un {x100_desvio:.0f} % más que el caudal de diseño ({q_diseno_m3s_1000:.2f} L/s). Trabajará a la derecha de su punto óptimo, con más consumo y más riesgo de cavitación; considere una bomba menor, recortar el impulsor o regular con válvula o variador.").format(res_caudal_ls=res.caudal_ls, x100_desvio=100 * desvio, q_diseno_m3s_1000=q_diseno_m3s * 1000)
        )
    elif desvio < -0.10:
        res.mensajes.append(
            tr("La bomba se queda corta: daría {res_caudal_ls:.2f} L/s frente a los {q_diseno_m3s_1000:.2f} L/s de diseño ({x100_desvio:.0f} %). El riego tardaría más de lo previsto y los emisores más lejanos podrían no alcanzar su presión.").format(res_caudal_ls=res.caudal_ls, q_diseno_m3s_1000=q_diseno_m3s * 1000, x100_desvio=100 * desvio)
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
        tr("El punto de trabajo ({q_m3s_1000:.2f} L/s y {h_m:.2f} m) pide al menos {minima:.2f} kW al eje —y eso suponiendo que la bomba trabaje en su mejor rendimiento, el {curva_rendimiento:g} %— pero «{curva_nombre_or_la}» monta un motor de {curva_potencia_kw:g} kW. Ese punto está fuera de la bomba: elija un modelo mayor o baje la altura.").format(q_m3s_1000=q_m3s * 1000, h_m=h_m, minima=minima, curva_rendimiento=curva.rendimiento_max * 100, curva_nombre_or_la=curva.nombre or 'la bomba', curva_potencia_kw=curva.potencia_kw)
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


# ---------------------------------------------------------------------------
# Selección de bomba de un catálogo
# ---------------------------------------------------------------------------


@dataclass
class Sistema:
    """Una curva resistente: la de un turno, o la de la red entera."""

    etiqueta: str
    adt_m: float
    caudal_m3s: float
    h_estatica_m: float


@dataclass
class Candidata:
    curva: CurvaBomba
    puntos: List[Tuple[str, PuntoFuncionamiento]]
    #: giro relativo al que conviene trabajarla: 1 en una electrobomba; en una
    #: motobomba, lo que hay que bajar el acelerador para no regar de más
    velocidad: float = 1.0

    @property
    def rpm(self) -> float:
        return self.curva.rpm * self.velocidad if self.curva.rpm else 0.0

    @property
    def peor_desvio(self) -> float:
        """El turno en que más se queda corta (o menos sobra)."""
        return min(pf.desvio_caudal for _e, pf in self.puntos)

    @property
    def mayor_desvio(self) -> float:
        return max(pf.desvio_caudal for _e, pf in self.puntos)


#: Cuánto puede quedarse corta la bomba en el turno más exigente: un 3 % es
#: la imprecisión de leer una curva de catálogo, no una bomba que no llega.
TOLERANCIA_CORTA = -0.03
#: Cuánto puede sobrarle en el turno más holgado antes de descartarla: más de
#: un 30 % es una bomba que trabajará lejos de su punto óptimo casi siempre.
TOLERANCIA_HOLGADA = 0.30


#: marca que se lee en `fuente` cuando la curva no la trae puesta
_MARCAS_DE_FUENTE = ("Pedrollo", "Hidrostal")
SIN_MARCA = "Sin marca"


def marca_de(curva: CurvaBomba) -> str:
    """El fabricante de la curva: el campo `marca`, o lo que dice su procedencia.

    Las de fábrica sin marca la tienen en la fuente («Pedrollo F · …») o como
    primera palabra del nombre (las motobombas: «Honda MAPH-13/3G»). Las del
    usuario, si no la puso, quedan «Sin marca»: adivinarla por el nombre que
    tecleó sería inventar.
    """
    if (curva.marca or "").strip():
        return curva.marca.strip()
    fuente = curva.fuente or ""
    for m in _MARCAS_DE_FUENTE:
        if fuente.lower().startswith(m.lower()):
            return m
    if fuente and curva.nombre:
        return curva.nombre.split()[0]
    return SIN_MARCA


def potencia_eje_kw(curva: CurvaBomba, q_m3s: float, h_m: float, velocidad: float = 1.0) -> float:
    """Potencia al eje que pide ese punto, en kW, con el rendimiento de la ficha.

    0 si la ficha no trae rendimiento. Con solo el máximo se usa ese, y sale
    por lo bajo (en ningún punto rinde más que en el mejor)."""
    eta = curva.rendimiento(q_m3s, velocidad) if curva.rendimientos else curva.rendimiento_max
    if eta <= 0 or q_m3s <= 0 or h_m <= 0:
        return 0.0
    return G * q_m3s * h_m / eta


def potencia_para_ordenar(c: "Candidata") -> float:
    """La del motor; en una bomba de eje libre, la que pide al eje (+10 % de
    reserva, la de un motor comercial). Sin ninguna de las dos, al final."""
    if c.curva.potencia_kw:
        return c.curva.potencia_kw
    eje = max((potencia_eje_kw(c.curva, pf.caudal_m3s, pf.altura_m, c.velocidad)
               for _e, pf in c.puntos), default=0.0)
    return 1.1 * eje if eje > 0 else 1e9


def _puntos(curva: CurvaBomba, sistemas: List[Sistema], velocidad: float = 1.0):
    """El punto de trabajo en cada sistema, o None si en alguno no hay o el motor no da."""
    puntos = []
    for s in sistemas:
        pf = punto_de_funcionamiento(curva, s.adt_m, s.caudal_m3s, s.h_estatica_m, velocidad)
        if pf.caudal_m3s <= 0 or motor_suficiente(curva, pf.caudal_m3s, pf.altura_m):
            return None
        puntos.append((s.etiqueta, pf))
    return puntos or None


#: Lo más que se baja el acelerador de una motobomba. Por debajo del 70 % de
#: las rpm de la ficha el motor trabaja lejos de su par y la curva escalada
#: por semejanza deja de ser fiable.
VELOCIDAD_MIN_MOTOBOMBA = 0.70


def velocidad_justa(curva: CurvaBomba, sistemas: List[Sistema]) -> float:
    """El giro relativo con el que el turno más exigente recibe justo su caudal.

    Para una motobomba, que se regula con el acelerador: a plena marcha suele
    dar más de lo que pide la red. Devuelve 1.0 si ni a plena marcha llega, y
    nunca menos de `VELOCIDAD_MIN_MOTOBOMBA`.
    """
    def peor(n):
        pts = _puntos(curva, sistemas, n)
        if pts is None:
            return -1.0
        return min(pf.desvio_caudal for _e, pf in pts)

    if peor(1.0) <= 0:
        return 1.0
    bajo, alto = VELOCIDAD_MIN_MOTOBOMBA, 1.0
    if peor(bajo) >= 0:
        return bajo
    for _ in range(40):
        medio = 0.5 * (bajo + alto)
        if peor(medio) >= 0:
            alto = medio
        else:
            bajo = medio
    return alto


def seleccionar_bombas(
    curvas: List[CurvaBomba],
    sistemas: List[Sistema],
    cuantas: int = 5,
) -> List[Candidata]:
    """Las bombas del catálogo que sirven para todos los sistemas, las mejores primero.

    Sirve la que, cruzada con la curva de cada sistema (cada turno), da al
    menos el caudal de diseño en todos y no se pasa en exceso en ninguno, y
    cuyo motor aguanta todos esos puntos. Se ordenan por potencia del motor,
    que es lo que se paga dos veces, al comprarla y en la factura, y a igual
    potencia, por lo cerca que queda del caudal justo.

    Una motobomba (`curva.regulable`) se evalúa con el acelerador ya ajustado:
    al giro con el que el turno más exigente recibe justo su caudal. Así una
    motobomba que a plena marcha sobra no se descarta, y la candidata dice a
    cuántas rpm hay que ponerla.
    """
    buenas: List[Candidata] = []
    for curva in curvas:
        if curva.vacia or curva.problemas():
            continue
        velocidad = velocidad_justa(curva, sistemas) if curva.regulable else 1.0
        puntos = _puntos(curva, sistemas, velocidad)
        if not puntos:
            continue
        c = Candidata(curva, puntos, velocidad)
        if c.peor_desvio < TOLERANCIA_CORTA or c.mayor_desvio > TOLERANCIA_HOLGADA:
            continue
        buenas.append(c)
    buenas.sort(key=lambda c: (potencia_para_ordenar(c), abs(c.peor_desvio)))
    return buenas[:cuantas]


def aviso_velocidad_reducida(curva: CurvaBomba, velocidad: float, adt: float,
                             q_diseno_m3s: float, h_estatica: float) -> str:
    """Aviso si la bomba va con la velocidad bajada y así no llega a la ADT,
    pero a plena velocidad sí. Vacío si no hay nada que decir.

    Pasa al cambiar de bomba sin tocar el giro: la velocidad (el campo
    `vel_bomba`) se ajustó para la bomba anterior y la nueva se queda corta,
    con los emisores por debajo de su presión mínima.
    """
    if not velocidad or velocidad >= 0.999 or curva.vacia or q_diseno_m3s <= 0:
        return ""
    con = punto_de_funcionamiento(curva, adt, q_diseno_m3s, h_estatica, velocidad)
    if con.caudal_m3s > 0 and con.desvio_caudal >= TOLERANCIA_CORTA:
        return ""
    plena = punto_de_funcionamiento(curva, adt, q_diseno_m3s, h_estatica, 1.0)
    if plena.caudal_m3s <= 0 or plena.desvio_caudal < TOLERANCIA_CORTA:
        return ""
    return (tr("La bomba «{curva_nombre_or_la}» va al {x100_velocidad:.0f} % de su velocidad y así no llega a la ADT ({con_caudal_ls:.2f} L/s de {q_diseno_m3s_1000:.2f}); a plena velocidad sí ({plena_caudal_ls:.2f} L/s a {plena_altura_m:.1f} m). Esa velocidad es probablemente de la bomba anterior: ponga «vel_bomba» en 1 (o la que calcule «Bomba con variador de velocidad…») y vuelva a calcular.").format(curva_nombre_or_la=curva.nombre or 'la bomba', x100_velocidad=100 * velocidad, con_caudal_ls=con.caudal_ls, q_diseno_m3s_1000=q_diseno_m3s * 1000, plena_caudal_ls=plena.caudal_ls, plena_altura_m=plena.altura_m))


def carga_del_motor(curva: CurvaBomba, q_m3s: float, h_m: float) -> float:
    """Potencia hidráulica del punto sobre la del motor, en fracción. 0 si no se sabe.

    En una motobomba es la comprobación que queda cuando la ficha no trae el
    rendimiento: las bombas de este tamaño rinden entre 45 y 55 %, así que por
    encima de un 50 % el motor ya va a plena carga o no llega.
    """
    if curva.potencia_kw <= 0 or q_m3s <= 0 or h_m <= 0:
        return 0.0
    return RHO * G * q_m3s * h_m / 1000.0 / curva.potencia_kw


#: Potencia hidráulica sobre la del motor a partir de la cual se avisa en una
#: motobomba: con un 50 % de rendimiento de la bomba, el motor va a plena carga.
CARGA_MOTOR_AVISO = 0.50


def nota_motobomba(c: Candidata) -> str:
    """Una línea para una motobomba candidata: acelerador, carga del motor y consumo."""
    partes = []
    if c.velocidad < 0.995:
        rpm = f" (unas {c.rpm:.0f} rpm)" if c.rpm else ""
        partes.append(tr("Motobomba: acelerador al {x100_c_velocidad:.0f} %{rpm}").format(x100_c_velocidad=100 * c.velocidad, rpm=rpm))
    else:
        partes.append("Motobomba a plena marcha")
    carga = max((carga_del_motor(c.curva, pf.caudal_m3s, pf.altura_m) for _e, pf in c.puntos),
                default=0.0)
    if carga > 0:
        partes.append(tr("potencia hidráulica {x100_carga:.0f} % de la del motor").format(x100_carga=100 * carga)
                      + (tr(" (irá a plena carga o no llegará)") if carga > CARGA_MOTOR_AVISO else ""))
    if c.curva.consumo_lh:
        partes.append(tr("consumo hasta {c_curva_consumo_lh:g} L/h de {c_curva_combustibl}").format(c_curva_consumo_lh=c.curva.consumo_lh, c_curva_combustibl=c.curva.combustible))
    return "; ".join(partes) + "."


def texto_seleccion(candidatas: List[Candidata], catalogo: str = "") -> str:
    """Tabla de texto de las bombas que sirven, para el panel."""
    titulo = "BOMBAS QUE SIRVEN" + (f" ({catalogo})" if catalogo else "")
    lineas = ["", titulo, ""]
    if not candidatas:
        lineas.append(
            tr("  Ninguna del catálogo da el caudal en todos los turnos sin pasarse "
            "más de un 30 % en alguno. Pruebe con dos bombas en paralelo, con un "
            "variador, o reparta los turnos de forma más pareja.")
        )
        return "\n".join(lineas)
    lineas.append(tr("  Modelo                                Motor (kW)   Caudal en el peor turno"
                  "   Holgura máx."))
    for c in candidatas:
        peor = min(c.puntos, key=lambda p: p[1].desvio_caudal)
        if c.curva.potencia_kw:
            motor = f"{c.curva.potencia_kw:9.2f}"
        else:
            p = potencia_para_ordenar(c)
            motor = f"eje {p / 1.1:5.1f}" if p < 1e8 else "        —"
        lineas.append(
            tr("  {c_curva_nombre_36:<36} {motor:>10}   {peor_1_caudal_ls:7.2f} L/s en {peor_0:<6} ({x100_c_peor_desvio:+.0f} %)   {x100_c_mayor_desvio:+.0f} %").format(c_curva_nombre_36=c.curva.nombre[:36], motor=motor, peor_1_caudal_ls=peor[1].caudal_ls, peor_0=peor[0], x100_c_peor_desvio=100 * c.peor_desvio, x100_c_mayor_desvio=100 * c.mayor_desvio)
        )
        if c.curva.regulable:
            lineas.append("      " + nota_motobomba(c))
    lineas.append("")
    lineas.append(
        tr("  Ordenadas por potencia del motor («eje»: bomba de eje libre, sin motor; "
        "es la potencia al eje que pide, y se ordena con un 10 % más). "
        "«Caudal en el peor turno» es lo que da "
        "la bomba cruzada con la curva de ese turno; la holgura es lo que le sobra "
        "en el turno más fácil. Compruebe el NPSH y el rendimiento en la ficha.")
    )
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Curvas de otros fabricantes, desde un CSV
# ---------------------------------------------------------------------------

#: Nombres de columna que se aceptan (en minúsculas, sin tildes ni espacios).
_COLUMNAS_CSV = {
    "modelo": ("modelo", "bomba", "nombre", "model"),
    "q": ("q_ls", "caudal_ls", "q", "caudal", "q(l/s)", "caudal(l/s)"),
    "h": ("h_m", "altura_m", "h", "altura", "adt", "h(m)", "altura(m)"),
    "eta": ("eficiencia", "rendimiento", "eta", "eficiencia_pct", "rendimiento_pct",
            "eficiencia(%)", "rendimiento(%)"),
    "kw": ("kw", "potencia_kw", "p2_kw", "motor_kw", "potencia"),
    "marca": ("marca", "fabricante", "brand"),
}


def _normalizar(texto: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFD", texto.strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").replace(" ", "")


def curvas_desde_csv(texto: str) -> Tuple[List[CurvaBomba], List[str]]:
    """Curvas de bomba de un CSV: una fila por punto de la curva.

    Columnas: `modelo`, `q_ls` (caudal en L/s), `h_m` (altura en m) y, si las
    hay, `eficiencia` (en por ciento o en fracción), `kw` (motor) y `marca`. El
    separador puede ser punto y coma, coma o tabulador; con punto y coma se
    acepta la coma decimal. Las filas de un mismo modelo forman su curva.
    Devuelve (curvas, avisos).
    """
    avisos: List[str] = []
    lineas = [l for l in (texto or "").splitlines() if l.strip()]
    if not lineas:
        return [], ["El archivo está vacío."]
    cab = lineas[0]
    sep = ";" if cab.count(";") >= max(cab.count(","), cab.count("\t")) and ";" in cab \
        else ("\t" if "\t" in cab else ",")
    nombres = [_normalizar(c) for c in cab.split(sep)]
    indice = {}
    for clave, alias in _COLUMNAS_CSV.items():
        for i, n in enumerate(nombres):
            if n in alias:
                indice[clave] = i
                break
    faltan = [c for c in ("modelo", "q", "h") if c not in indice]
    if faltan:
        return [], ["Faltan columnas: " + ", ".join(
            {"modelo": "modelo", "q": "q_ls", "h": "h_m"}[c] for c in faltan)
            + tr(". La primera fila tiene que traer los nombres de las columnas.")]

    def numero(valor: str) -> Optional[float]:
        v = valor.strip().replace(" ", "")
        if sep == ";":
            v = v.replace(",", ".")
        try:
            return float(v)
        except ValueError:
            return None

    datos: Dict[str, dict] = {}
    for k, linea in enumerate(lineas[1:], start=2):
        partes = linea.split(sep)
        if len(partes) <= max(indice.values()):
            avisos.append(tr("Fila {k}: le faltan columnas, se salta.").format(k=k))
            continue
        modelo = partes[indice["modelo"]].strip()
        q, h = numero(partes[indice["q"]]), numero(partes[indice["h"]])
        if not modelo or q is None or h is None or q < 0 or h < 0:
            avisos.append(tr("Fila {k}: modelo, caudal o altura no válidos, se salta.").format(k=k))
            continue
        d = datos.setdefault(modelo, {"puntos": [], "eta": [], "kw": 0.0, "marca": ""})
        d["puntos"].append((q / 1000.0, h))
        if "eta" in indice:
            e = numero(partes[indice["eta"]])
            if e is not None and e > 0:
                d["eta"].append((q / 1000.0, e / 100.0 if e > 1.0 else e))
        if "kw" in indice:
            p = numero(partes[indice["kw"]])
            if p is not None and p > 0:
                d["kw"] = p
        if "marca" in indice and partes[indice["marca"]].strip():
            d["marca"] = partes[indice["marca"]].strip()

    curvas = []
    for modelo, d in datos.items():
        if len(d["puntos"]) < 2:
            avisos.append(tr("«{modelo}»: un solo punto, no es una curva; se salta.").format(modelo=modelo))
            continue
        curva = CurvaBomba(
            puntos=sorted(d["puntos"]), nombre=modelo, rendimientos=sorted(d["eta"]),
            ficha=(d["marca"] + " " + modelo).strip(), potencia_kw=d["kw"], marca=d["marca"],
            rendimiento_max=max((e for _q, e in d["eta"]), default=0.0))
        problemas = curva.problemas()
        if problemas:
            avisos.append(f"«{modelo}»: {problemas[0]} Se salta.")
            continue
        curvas.append(curva)
    return curvas, avisos


# ---------------------------------------------------------------------------
# completar una curva leída de la capa
# ---------------------------------------------------------------------------


def completar_desde_catalogo(curva: Optional["CurvaBomba"], catalogo) -> Optional["CurvaBomba"]:
    """La curva con lo que la capa no guarda, tomado del catálogo (0.106).

    En la capa de tramos la bomba lleva solo su H-Q (campo «curva») y su nombre
    («etiqueta»): el rendimiento, el NPSH requerido, las rpm y la marca se
    quedan en el catálogo. Sin esto, una bomba elegida del catálogo e insertada
    en la red perdía su NPSH requerido y el gráfico solo podía dibujar el
    disponible.

    Se busca en `catalogo` (curvas) una con el mismo nombre y casi la misma
    H-Q (a menos de un 3 % en tres caudales): si el usuario cambió los
    puntos, ya no es la del catálogo y no se completa. Lo que la curva ya
    trae se respeta.
    """
    from dataclasses import replace as _replace

    if curva is None or not curva.nombre or (curva.npshr and curva.rendimientos):
        return curva
    clave = curva.nombre.strip().lower()
    for otra in catalogo or ():
        if (getattr(otra, "nombre", "") or "").strip().lower() != clave:
            continue
        pts = curva.ordenada()
        if len(pts) < 2:
            continue
        q_fin = pts[-1][0]
        parecidas = True
        for f in (0.0, 0.5, 0.9):
            q = q_fin * f
            h1, h2 = curva.carga(q), otra.carga(q)
            if h1 is None or h2 is None or abs(h1 - h2) > 0.03 * max(abs(h2), 1.0):
                parecidas = False
                break
        if not parecidas:
            continue
        return _replace(
            curva,
            rendimientos=list(curva.rendimientos or otra.rendimientos),
            npshr=list(curva.npshr or otra.npshr),
            ficha=curva.ficha or otra.ficha,
            potencia_kw=curva.potencia_kw or otra.potencia_kw,
            rendimiento_max=curva.rendimiento_max or otra.rendimiento_max,
            fuente=curva.fuente or otra.fuente,
            combustible=curva.combustible or otra.combustible,
            rpm=curva.rpm or otra.rpm,
            consumo_lh=curva.consumo_lh or otra.consumo_lh,
            marca=curva.marca or otra.marca,
        )
    return curva
