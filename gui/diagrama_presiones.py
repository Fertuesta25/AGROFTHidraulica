"""Ventana del diagrama de presiones: lateral y portalateral críticos.

Dibuja como en los textos de riego: la tubería abajo con sus salidas, la línea
de presiones arriba, P₀/γ a la entrada, Pₙ/γ al final, la recta horizontal de
P₀ y la caída ΔP entre ellas, y el caudal que lleva cada tramo (n·q … q).
Debajo, el caudal de cada salida, que es donde se ve si el emisor es
autocompensante (plano) o no (baja con la presión).

No está a escala vertical desde cero: el eje de presiones arranca un poco por
debajo de la mínima, para que una caída de medio metro no sea una raya. Por
eso lleva el corte (≈) en la base.

Los datos salen de `core.diagrama_presiones`; aquí solo se llevan a píxeles.
"""

from __future__ import annotations

from ..core.registro import silenciado

import math
from types import SimpleNamespace
from typing import List, Optional

from qgis.PyQt.QtCore import QPointF, QRectF, Qt
from qgis.PyQt.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QTransform,
    QPen,
    QPolygonF,
)
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum
from ..core import diagrama_presiones as dp
from ..core import diagrama_matriz as dm
from ..core import emisores as em
from . import estilo
from . import diagrama_matriz as gui_mz
from . import lienzo as L
from ..core.i18n import tr

BOTON_CERRAR = buscar_enum(QDialogButtonBox, "Close")

IZQ, DER, SUP = 64, 78, 24
TUBO_ALTO = 6            # grosor de la tubería
FLECHAS = 22             # alto de la franja de las salidas
ROTULOS = 18             # franja de los caudales por tramo
FRANJA_Q = 62            # gráfico del caudal por salida
MAX_FLECHAS = 60
MAX_GUIAS = 30


def _alfa(color, alfa: int):
    """El mismo color, con transparencia (0 a 255)."""
    c = QColor(color)
    c.setAlpha(alfa)
    return c


#: Temas del dibujo de la subunidad: «líneas» como los textos de riego, o la
#: superficie de presiones como malla pintada con una rampa (de la presión más
#: baja a la más alta).
TEMA_LINEAS = "lineas"
#: La perspectiva (como en la presentación del proyecto): el portalateral al
#: frente, bajando hacia la derecha; los laterales se alejan hacia el fondo, a
#: la derecha y hacia arriba; la presión sube en vertical.
#: (AX, AY) es hacia dónde va el portalateral en pantalla,
#: (BX, BY) hacia dónde van los laterales y HZ cuánto sube la presión. La malla
#: se ve más desde arriba (más fondo, menos altura) para no quedar de canto.
VISTA_LINEAS = (1.0, 0.43, 0.42, -0.62, 0.85)   # desde más arriba que la figura
                                                 # de los textos: no se aplasta
VISTA_MALLA = (1.0, 0.43, 0.42, -0.62, 0.65)
RAMPAS = L.RAMPAS
TEMAS = ([("presentacion", "Presentación (limpio)"), (TEMA_LINEAS, "Líneas (como los textos)")]
         + [(k, v[0]) for k, v in RAMPAS.items()])

#: Colores del portalateral telescópico, de la entrada al final (como en la
#: presentación del proyecto: azul, violeta, rosado…)
COLORES_DIAMETRO = ("#1D4ED8", "#6D28D9", "#DB2777", "#C2410C", "#0F766E", "#4D7C0F")


def tramos_portalateral(s):
    """Los tramos de diámetro del portalateral con su color y grosor (px).

    El grosor va con el diámetro interior: el mayor 8 px, el menor 3.5 px.
    Sin tuberías conocidas devuelve una lista vacía."""
    pl = getattr(s, "portalateral", None)
    tubos = list(getattr(pl, "tuberias", []) or []) if pl is not None else []
    if not tubos:
        return []
    dis = [t.di_mm for t in tubos if t.di_mm > 0]
    lo, hi = (min(dis), max(dis)) if dis else (0.0, 0.0)
    salida = []
    for k, t in enumerate(tubos):
        if hi > lo and t.di_mm > 0:
            ancho = 3.5 + 4.5 * (t.di_mm - lo) / (hi - lo)
        else:
            ancho = 6.0
        salida.append((t, QColor(COLORES_DIAMETRO[k % len(COLORES_DIAMETRO)]), ancho))
    return salida


def _nombre_diametro(t) -> str:
    """«Ø110», «Ø16 mm»: en mm (el DN si el catálogo lo da en pulgadas)."""
    diametro = getattr(t, "diametro", "") or (t.nominal or "").strip()
    if diametro.startswith("Ø"):
        return diametro
    if diametro:
        return f"Ø{diametro}" if any(c in diametro for c in ('"', "mm")) else f"Ø{diametro} mm"
    return f"Ø{t.di_mm:.0f} mm" if t.di_mm > 0 else t.nombre


def _salida_en(pl, x: float) -> int:
    """El número de la primera hilera a partir de x metros.

    Una hilera con dos laterales (uno a cada lado del gotero, a 0.4 m) son dos
    salidas casi en el mismo punto: las salidas a menos de la mitad del
    espaciamiento típico se cuentan como una sola hilera."""
    xs = sorted(q.x for q in pl.puntos if q.q_salida is not None)
    if not xs:
        return 1
    pasos = sorted(b - a for a, b in zip(xs, xs[1:]) if b - a > 1e-6)
    tipico = pasos[-1 - len(pasos) // 4] if pasos else 0.0   # uno de los grandes
    junta = 0.5 * tipico
    hileras, ultima = 0, None
    for v in xs:
        if v > x + 1e-6:
            break
        if ultima is None or v - ultima > junta:
            hileras += 1
        ultima = v
    return hileras + 1


color_rampa = L.color_rampa


_ESTILOS = {}


def _estilo(nombre):
    if nombre not in _ESTILOS:
        _ESTILOS[nombre] = buscar_enum(Qt, nombre)
    return _ESTILOS[nombre]


def _pluma(color, ancho=1.0, estilo_linea=None):
    pluma = QPen(color)
    pluma.setWidthF(ancho)
    if estilo_linea:
        valor = _estilo(estilo_linea)
        if valor is not None:
            pluma.setStyle(valor)
    return pluma


def _fq(d, q: float) -> str:
    return dp.formato_caudal(d.unidad_q, q)


def _fraccion(p, cx: float, cy: float, arriba: str, abajo: str, color=None) -> QRectF:
    """Dos líneas con una raya en medio, centradas en (cx, cy) (la raya):

          3"
        ──────
         8.5 m
    """
    color = color or L.TEXTO
    metricas = p.fontMetrics()
    ancho = max(metricas.boundingRect(arriba).width(),
                metricas.boundingRect(abajo).width()) + 10
    alto = 15
    caja = QRectF(cx - ancho / 2, cy - alto, ancho, 2 * alto)
    p.setPen(L.sin_pluma())
    p.setBrush(QBrush(_alfa(L.FONDO, 230)))
    p.drawRect(caja.adjusted(-1, -1, 1, 1))
    p.setBrush(QBrush())
    p.setPen(color)
    p.drawText(QRectF(caja.left(), cy - alto, ancho, alto), L.alineacion("AlignCenter"), tr(arriba))
    p.drawText(QRectF(caja.left(), cy, ancho, alto), L.alineacion("AlignCenter"), tr(abajo))
    p.setPen(_pluma(color, 1.0))
    p.drawLine(QPointF(caja.left() + 3, cy), QPointF(caja.right() - 3, cy))
    return caja


def _ancho_texto(p, texto: str) -> float:
    """Ancho del texto con la fuente actual del pintor."""
    return float(p.fontMetrics().boundingRect(texto).width())


def _leer_ajuste(clave: str, defecto: str) -> str:
    try:
        from qgis.PyQt.QtCore import QSettings
        valor = QSettings().value("agroft_hidraulica/" + clave, defecto)
        return str(valor) if valor else defecto
    except Exception:  # noqa: BLE001  - sin ajustes (pruebas), lo de siempre
        return defecto


def _guardar_ajuste(clave: str, valor: str) -> None:
    try:
        from qgis.PyQt.QtCore import QSettings
        QSettings().setValue("agroft_hidraulica/" + clave, valor)
    except Exception:  # noqa: BLE001
        silenciado()
        pass


def _caudales_iguales(s) -> bool:
    """¿qmáx, qm y qmín son el mismo (menos de 0.5 por ciento de diferencia)?"""
    if s is None or s.q_max is None or s.q_min is None:
        return False
    return s.q_max.q <= 0 or (s.q_max.q - s.q_min.q) / s.q_max.q < 0.005


def _tubo_corto(d) -> str:
    """Diámetro nominal y largo: «20 mm/100 m», «3"/9 m + 2 1/2"/42 m + 2"/98 m»."""
    if not getattr(d, "tuberias", None):
        return f"{d.largo:.0f} m"
    return d.etiqueta_tuberias()


class LienzoDiagrama(QWidget):
    """Un diagrama: la presión a lo largo de una tubería con salidas."""

    def __init__(self, diagrama: Optional[dp.Diagrama], titulo: str, parent=None):
        super().__init__(parent)
        self.d = diagrama
        self.titulo = titulo
        self.setMinimumSize(560, 300)

    def poner(self, diagrama, titulo):
        self.d, self.titulo = diagrama, titulo
        self.update()

    def paintEvent(self, _evento):
        # si la ventana se está cerrando (o el pintor no pudo empezar) no se
        # pinta: pintar sin dispositivo tumbaba QGIS (access violation)
        if not self.isVisible() or self.width() < 2 or self.height() < 2:
            return
        pintor = QPainter(self)
        if not pintor.isActive():
            return
        try:
            self.pintar(pintor, self.width(), self.height())
        finally:
            pintor.end()

    # --- dibujo -------------------------------------------------------------

    def pintar(self, p: QPainter, ancho: float, alto: float) -> None:
        p.setRenderHint(L.antialias(), True)
        p.fillRect(QRectF(0, 0, ancho, alto), L.FONDO)
        fuente = QFont(p.font())
        fuente.setPointSizeF(max(7.5, fuente.pointSizeF() * 0.9))
        p.setFont(fuente)
        negrita = QFont(fuente)
        negrita.setBold(True)
        p.setFont(negrita)
        p.setPen(L.TEXTO)
        L.texto_en(p, 8, 4, ancho - 16, self.titulo)
        p.setFont(fuente)
        d = self.d
        if d is None or d.vacio:
            p.setPen(L.TENUE)
            texto = " ".join(d.notas) if d is not None and d.notas else tr("Sin datos.")
            p.drawText(QRectF(8, 30, ancho - 16, alto - 40),
                       L.alineacion("AlignCenter") | L.alineacion("TextWordWrap"), tr(texto))
            return

        base_q = alto - FRANJA_Q - 10
        y_tubo = base_q - ROTULOS - FLECHAS - TUBO_ALTO - 4
        marco = QRectF(IZQ, SUP + 6, ancho - IZQ - DER, y_tubo - SUP - 14)
        x0, x1 = marco.left(), marco.right()
        largo = d.largo or 1.0

        def px(x):
            return x0 + (x1 - x0) * x / largo

        presiones = [pt.presion for pt in d.puntos]
        lo, hi = min(presiones), max(presiones)
        if d.p_min_emisor is not None and d.p_min_emisor >= lo - max(1.0, hi - lo):
            lo = min(lo, d.p_min_emisor)
        rango = max(hi - lo, 0.2)
        lo, hi = lo - 0.35 * rango, hi + 0.18 * rango
        corte = lo > 0
        if not corte:
            lo = min(lo, 0.0)

        def py(v):
            return marco.bottom() - (marco.height()) * (v - lo) / (hi - lo)

        self._rango = (lo, hi)

        self._eje(p, marco, lo, hi, py, corte)
        self._referencias(p, d, x0, x1, py)
        self._linea(p, d, px, py, marco)
        self._tubo(p, d, px, x0, x1, y_tubo)
        self._caudales(p, d, px, base_q, x0, x1, ancho)

    def _eje(self, p, marco, lo, hi, py, corte):
        p.setPen(_pluma(L.REJILLA))
        marcas = L.pasos(lo, hi, 5)
        paso = marcas[1] - marcas[0] if len(marcas) > 1 else 1.0
        decimales = max(0, min(3, -int(math.floor(math.log10(paso))))) if paso > 0 else 1
        for v in marcas:
            y = py(v)
            p.drawLine(QPointF(marco.left(), y), QPointF(marco.right(), y))
            p.setPen(L.TEXTO)
            p.drawText(QRectF(4, y - 7, IZQ - 10, 16), L.alineacion("AlignRight"),
                       f"{v:.{decimales}f}")
            p.setPen(_pluma(L.REJILLA))
        p.setPen(_pluma(L.EJE))
        p.drawLine(QPointF(marco.left(), marco.top()), QPointF(marco.left(), marco.bottom()))
        p.setPen(L.TEXTO)
        p.save()
        p.translate(12, marco.center().y())
        p.rotate(-90)
        p.drawText(QRectF(-60, -12, 120, 16), L.alineacion("AlignCenter"), "P/γ (m)")
        p.restore()
        if corte:   # el eje no empieza en cero
            y = marco.bottom()
            p.setPen(_pluma(L.EJE, 1.2))
            for dy in (-3, 3):
                p.drawLine(QPointF(marco.left() - 5, y + dy + 2), QPointF(marco.left() + 5, y + dy - 2))

    def _referencias(self, p, d, x0, x1, py):
        # recta de P₀ y la caída al final (la figura de los textos)
        y0, yn = py(d.p_entrada), py(d.p_final)
        caida = d.p_entrada - d.p_final
        p.setPen(_pluma(L.ROJO, 1.4))
        p.drawLine(QPointF(x0, y0), QPointF(x1, y0))
        p.drawLine(QPointF(x1, y0), QPointF(x1, yn))
        p.setPen(L.ROJO)
        p.drawText(QRectF(x1 + 4, (y0 + yn) / 2 - 8, DER - 6, 16), L.alineacion("AlignLeft"),
                   tr(f"ΔP {caida:.2f}" if caida >= -0.005 else f"gana {-caida:.2f}"))
        lo, hi = self._rango
        if d.p_min_emisor is not None and lo <= d.p_min_emisor <= hi:
            y = py(d.p_min_emisor)
            p.setPen(_pluma(L.VERDE, 1.2, "DashLine"))
            p.drawLine(QPointF(x0, y), QPointF(x1, y))
            p.setPen(L.VERDE)
            p.drawText(QRectF(x0 + 4, y + 1, 260, 16), L.alineacion("AlignLeft"),
                       tr("mínima del emisor {d_p_min_emisor:.1f} m").format(d_p_min_emisor=d.p_min_emisor))
        media = d.p_media
        if media is not None:
            y = py(media)
            p.setPen(_pluma(L.TENUE, 1.0, "DotLine"))
            p.drawLine(QPointF(x0, y), QPointF(x1, y))
            p.setPen(L.TENUE)
            nombre = "hm" if d.que == dp.LATERAL else "hol"
            p.drawText(QRectF(x1 - 160, y - 15, 156, 16), L.alineacion("AlignRight"),
                       f"{nombre} = {media:.2f} m")

    def _linea(self, p, d, px, py, marco):
        pts = d.puntos
        # guías verticales en las salidas, como en la figura
        if len(pts) <= MAX_GUIAS:
            p.setPen(_pluma(L.TENUE, 0.8, "DashLine"))
            for pt in pts[1:-1]:
                p.drawLine(QPointF(px(pt.x), py(pt.presion)), QPointF(px(pt.x), marco.bottom()))
        p.setPen(_pluma(L.TEXTO, 1.2))
        for pt in (pts[0], pts[-1]):
            p.drawLine(QPointF(px(pt.x), py(pt.presion)), QPointF(px(pt.x), marco.bottom()))
        # relleno y línea
        poligono = QPolygonF([QPointF(px(pt.x), py(pt.presion)) for pt in pts]
                             + [QPointF(px(pts[-1].x), marco.bottom()),
                                QPointF(px(pts[0].x), marco.bottom())])
        p.setPen(L.sin_pluma())
        p.setBrush(QBrush(L.AZUL_SUAVE))
        p.drawPolygon(poligono)
        p.setBrush(QBrush())
        p.setPen(_pluma(L.AZUL, 2.0))
        for a, b in zip(pts, pts[1:]):
            p.drawLine(QPointF(px(a.x), py(a.presion)), QPointF(px(b.x), py(b.presion)))
        if len(pts) <= 120:
            p.setBrush(QBrush(L.AZUL))
            for pt in pts:
                p.drawEllipse(QPointF(px(pt.x), py(pt.presion)), 2.2, 2.2)
            p.setBrush(QBrush())
        # pérdida de los dos primeros tramos (hr₁, hr₂), si se distinguen
        if 2 < len(pts) <= 25:
            p.setPen(L.TEXTO)
            for i in (1, 2):
                a, b = pts[i - 1], pts[i]
                p.drawText(QRectF(px(b.x) - 45, py(b.presion) + 4, 90, 16), L.alineacion("AlignHCenter"),
                           f"hr{'₁' if i == 1 else '₂'} {a.presion - b.presion:.2f}")
        # rótulos de entrada y final, en negrita: son las dos cifras que se buscan
        p.setPen(L.TEXTO)
        a, b = pts[0], pts[-1]
        normal = QFont(p.font())
        negrita = QFont(normal)
        negrita.setBold(True)
        p.setFont(negrita)
        p.drawText(QRectF(px(a.x) + 4, py(a.presion) - 16, 240, 16), L.alineacion("AlignLeft"),
                   f"P₀/γ = {a.presion:.2f} m ({d.entrada})")
        p.drawText(QRectF(px(b.x) - 244, py(b.presion) + 2, 240, 16), L.alineacion("AlignRight"),
                   f"Pₙ/γ = {b.presion:.2f} m")
        p.setFont(normal)
        m = d.minimo
        if m is not None and m is not a and m is not b and m.presion < b.presion - 0.01:
            p.setPen(_pluma(L.ROJO, 1.2))
            p.setBrush(QBrush(L.ROJO))
            p.drawEllipse(QPointF(px(m.x), py(m.presion)), 3.2, 3.2)
            p.setBrush(QBrush())
            p.drawText(QRectF(px(m.x) - 90, py(m.presion) + 4, 180, 16), L.alineacion("AlignHCenter"),
                       tr("mín {m_presion:.2f} m").format(m_presion=m.presion))

    def _tubo(self, p, d, px, x0, x1, y):
        p.setPen(L.sin_pluma())
        p.setBrush(QBrush(L.TEXTO))
        p.drawRect(QRectF(x0, y, x1 - x0, TUBO_ALTO))
        p.setBrush(QBrush())
        self._diametros(p, d, px, y)
        salidas = [pt for pt in d.puntos if pt.q_salida is not None]
        paso = max(1, -(-len(salidas) // MAX_FLECHAS))
        p.setPen(_pluma(L.ROJO, 1.3))
        for pt in salidas[::paso]:
            xa, ya = px(pt.x), y + TUBO_ALTO
            xb, yb = xa - 9, ya + FLECHAS - 6
            p.drawLine(QPointF(xa, ya), QPointF(xb, yb))
            p.drawLine(QPointF(xb, yb), QPointF(xb + 1, yb - 6))
            p.drawLine(QPointF(xb, yb), QPointF(xb + 6, yb - 2))
        # caudal por tramo: n·q en el primero … q en el último
        p.setPen(L.TEXTO)
        yt = y + TUBO_ALTO + FLECHAS - 2
        q = d.q_tramos
        if not q:
            return
        n = len(q)
        anchos = [px(d.puntos[i + 1].x) - px(d.puntos[i].x) for i in range(n)]
        if n <= 8 and min(anchos) >= 46:
            # cada tramo con su caudal, como en la figura: n·q, (n−1)·q … q
            for i in range(n):
                xa, xb = px(d.puntos[i].x), px(d.puntos[i + 1].x)
                p.drawText(QRectF(xa, yt, xb - xa, 16), L.alineacion("AlignHCenter"),
                           tr(_fq(d, q[i])))
        else:
            # el primero y el último, y lo de en medio se sobreentiende
            n_txt = f"n = {d.n_salidas}" if d.que == dp.LATERAL else f"{d.n_salidas} laterales"
            p.drawText(QRectF(x0, yt, 220, 16), L.alineacion("AlignLeft"),
                       f"entra {_fq(d, q[0])} ({n_txt})")
            p.drawText(QRectF(x1 - 220, yt, 220, 16), L.alineacion("AlignRight"),
                       tr("último tramo {fq_d_q_1}").format(fq_d_q_1=_fq(d, q[-1])))
            p.drawText(QRectF((x0 + x1) / 2 - 20, yt, 40, 16), L.alineacion("AlignHCenter"), "…")
        p.setPen(L.TENUE)
        p.drawText(QRectF(x1 + 4, yt, DER - 4, 16), L.alineacion("AlignLeft"),
                   f"Q ({d.unidad_q})")

    def _diametros(self, p, d, px, y):
        """El diámetro y el largo de cada trozo, sobre la tubería; en una
        telescópica, una marca donde cambia."""
        tubos = getattr(d, "tuberias", None) or []
        if not tubos:
            return
        for k, t in enumerate(tubos):
            xa, xb = px(t.desde), px(t.hasta)
            if k > 0:                      # cambio de diámetro
                p.setPen(_pluma(L.FONDO, 2.0))
                p.drawLine(QPointF(xa, y - 1), QPointF(xa, y + TUBO_ALTO + 1))
                p.setPen(_pluma(L.TEXTO, 1.0, "DashLine"))
                p.drawLine(QPointF(xa, y - 18), QPointF(xa, y))
            # como fracción: el nominal arriba, el largo abajo, sobre la tubería
            _fraccion(p, (xa + xb) / 2, y - 18, t.diametro or t.nombre, f"{t.largo:.1f} m")

    def _caudales(self, p, d, px, base, x0, x1, ancho):
        qs = [(pt.x, pt.q_salida) for pt in d.puntos if pt.q_salida is not None]
        if not qs:
            return
        alto = FRANJA_Q - 18
        arriba = base + 4
        vals = [q for _x, q in qs]
        lo, hi = min(vals), max(vals)
        centro = (lo + hi) / 2
        mitad = max((hi - lo) / 2 * 1.3, abs(centro) * 0.02, 1e-6)

        def py(v):
            return arriba + alto - alto * (v - (centro - mitad)) / (2 * mitad)

        p.setPen(_pluma(L.REJILLA))
        p.drawRect(QRectF(x0, arriba, x1 - x0, alto))
        p.setPen(_pluma(L.VERDE, 1.8))
        if len(qs) == 1:
            p.drawEllipse(QPointF(px(qs[0][0]), py(qs[0][1])), 2.5, 2.5)
        for (xa, qa), (xb, qb) in zip(qs, qs[1:]):
            p.drawLine(QPointF(px(xa), py(qa)), QPointF(px(xb), py(qb)))
        p.setPen(L.VERDE)
        que = tr("q por emisor") if d.que == dp.LATERAL else tr("q por lateral")
        variacion = 100.0 * (hi - lo) / hi if hi > 0 else 0.0
        texto = tr("{que}: {fq_d_lo} a {fq_d_hi} {d_unidad_q} (varía {variacion:.1f} por ciento)").format(que=que, fq_d_lo=_fq(d, lo), fq_d_hi=_fq(d, hi), d_unidad_q=d.unidad_q, variacion=variacion)
        if d.autocompensante:
            texto += tr(". Autocompensante: caudal plano aunque baje la presión")
        p.drawText(QRectF(x0, arriba + alto + 1, ancho - x0 - 8, 16), L.alineacion("AlignLeft"), tr(texto))
        p.setPen(L.TEXTO)
        p.drawText(QRectF(4, arriba + alto / 2 - 7, IZQ - 10, 16), L.alineacion("AlignRight"),
                   tr(_fq(d, centro)))


SUBUNIDAD = "subunidad"
MATRIZ = "matriz"
LATERALES_RESALTADOS = 5    # con su curva de presiones, bien marcada
LATERALES_TRANSPARENTES = 4  # con su curva, tenue; los demás, solo en planta
INTERVALO_CURVAS = 1.0      # m entre curvas de nivel
LEYENDA_ANCHO = 230         # px de la leyenda «Donde:» a la derecha
MAX_PUNTOS_CURVA = 40


class LienzoSubunidad(QWidget):
    """La subunidad en perspectiva caballera, como en los textos de riego: el
    portalateral (distribuidora o terciaria) en diagonal, los laterales
    saliendo de él y, encima, la superficie de presiones con Ho, hol, hm y
    hmín, y en el suelo qmáx, qm y qmín."""

    def __init__(self, superficie=None, parent=None):
        super().__init__(parent)
        self.s = superficie
        self.titulo = ""
        self.tema = TEMA_PRESENTACION
        self.setMinimumSize(560, 360)

    def poner(self, superficie, titulo=""):
        self.s, self.titulo = superficie, titulo
        self.update()

    def paintEvent(self, _evento):
        # si la ventana se está cerrando (o el pintor no pudo empezar) no se
        # pinta: pintar sin dispositivo tumbaba QGIS (access violation)
        if not self.isVisible() or self.width() < 2 or self.height() < 2:
            return
        pintor = QPainter(self)
        if not pintor.isActive():
            return
        try:
            self.pintar(pintor, self.width(), self.height())
        finally:
            pintor.end()

    # --- proyección -----------------------------------------------------------

    @staticmethod
    def _elegidos(s) -> List[int]:
        """Los laterales que llevan curva: los resaltados y los transparentes."""
        fuertes, suaves = dp.laterales_resaltados(s, LATERALES_RESALTADOS,
                                                  LATERALES_TRANSPARENTES)
        return sorted(set(fuertes) | set(suaves))

    def pintar(self, p: QPainter, ancho: float, alto: float) -> None:
        p.setRenderHint(L.antialias(), True)
        p.fillRect(QRectF(0, 0, ancho, alto), L.FONDO)
        fuente = QFont(p.font())
        fuente.setPointSizeF(max(7.5, fuente.pointSizeF() * 0.9))
        negrita = QFont(fuente)
        negrita.setBold(True)
        p.setFont(negrita)
        p.setPen(L.TEXTO)
        p.drawText(QRectF(8, 4, ancho - 16, 16), L.alineacion("AlignLeft"), tr(self.titulo))
        p.setFont(fuente)
        s = self.s
        if s is None or s.vacio or s.p_min is None:
            p.setPen(L.TENUE)
            texto = " ".join(s.notas) if s is not None and s.notas else tr("Sin datos.")
            p.drawText(QRectF(8, 30, ancho - 16, alto - 40),
                       L.alineacion("AlignCenter") | L.alineacion("TextWordWrap"), tr(texto))
            return
        if getattr(self, "tema", TEMA_LINEAS) == TEMA_PRESENTACION:
            pintar_presentacion(self, p, s, ancho, alto)
            return

        lp = s.largo_portalateral or 1.0
        ll = s.largo_lateral or 1.0
        presiones = [pt.presion for lin in s.laterales for pt in lin.diagrama.puntos]
        if s.ho is not None:
            presiones.append(s.ho)
        lo, hi = min(presiones), max(presiones)
        rango = max(hi - lo, 0.2)
        base = lo - 0.45 * rango         # el corte: la superficie no arranca en cero
        tope = hi

        # coordenadas abstractas: u por el portalateral, v por el lateral, z arriba
        AX, AY, BX, BY, HZ = (VISTA_MALLA if getattr(self, "tema", TEMA_LINEAS) in RAMPAS
                              else VISTA_LINEAS)
        # con todos los laterales a un mismo lado se dibujan a la derecha, como
        # en la figura de los textos; con los dos lados, cada uno al suyo
        espejo = -1 if {lin.lado for lin in s.laterales} == {-1} else 1

        def abstracto(u, v, z):
            un = u / lp if s.largo_portalateral > 0 else 0.0
            vn = espejo * v / ll
            zn = (z - base) / (tope - base) if z is not None else 0.0
            return un * AX + vn * BX, un * AY + vn * BY - zn * HZ

        lados = {lin.lado * espejo for lin in s.laterales}
        esquinas = [abstracto(u, espejo * v, z) for u in (0.0, lp)
                    for v in ((-ll, ll) if -1 in lados and 1 in lados else
                              ((-ll,) if -1 in lados else (ll,))) + (0.0,)
                    for z in (base, tope)]
        xs, ys = [c[0] for c in esquinas], [c[1] for c in esquinas]
        # márgenes para los rótulos de las puntas (Ho a la izquierda, hmín a la
        # derecha) y, a la derecha de todo, la leyenda
        leyenda = min(LEYENDA_ANCHO, max(170.0, 0.28 * ancho))
        self._leyenda_x = ancho - leyenda - 8
        marco = QRectF(110, 44, ancho - leyenda - 110 - 90, alto - 100)
        ex = marco.width() / max(1e-9, max(xs) - min(xs))
        ey = marco.height() / max(1e-9, max(ys) - min(ys))
        x0, y0 = min(xs), min(ys)

        def pt(u, v, z=None):
            a, b = abstracto(u, v, z)
            return QPointF(marco.left() + (a - x0) * ex, marco.top() + (b - y0) * ey)

        fuertes, suaves = dp.laterales_resaltados(s, LATERALES_RESALTADOS,
                                                  LATERALES_TRANSPARENTES)
        elegidos = sorted(set(fuertes) | set(suaves))
        medio = s.hol

        # suelo: curvas de nivel, los laterales y el portalateral
        self._curvas_nivel(p, s, pt)
        for i, lin in enumerate(s.laterales):
            fin = lin.diagrama.largo
            if i == medio:
                p.setPen(_pluma(L.NARANJA, 2.0))
            elif i in fuertes:
                p.setPen(_pluma(L.TEXTO, 1.1))
            elif i in suaves:
                p.setPen(_pluma(_alfa(L.TEXTO, 110), 0.9))
            else:
                p.setPen(_pluma(_alfa(L.TENUE, 70), 0.6))
            p.drawLine(pt(lin.u, 0.0), pt(lin.u, lin.lado * fin))
            if i in elegidos:
                salidas = [q for q in lin.diagrama.puntos if q.q_salida is not None]
                paso = max(1, len(salidas) // 10)
                color = L.TEXTO if i in fuertes or i == medio else _alfa(L.TEXTO, 110)
                p.setBrush(QBrush(color))
                p.setPen(L.sin_pluma())
                for q in salidas[::paso]:
                    p.drawEllipse(pt(lin.u, lin.lado * q.x), 1.8, 1.8)
                p.setBrush(QBrush())
        tema = getattr(self, "tema", TEMA_LINEAS)
        malla = tema in RAMPAS
        self._rango_malla = None
        self._tapa_malla = None
        if malla:
            self._malla(p, s, pt, tema, presiones)

        # el portalateral encima de la malla, con su grosor por diámetro
        tramos = tramos_portalateral(s)
        if tramos:
            plano = _estilo("FlatCap")
            for t, color, grosor in tramos:
                pluma = _pluma(color, grosor)
                if plano is not None:
                    pluma.setCapStyle(plano)
                p.setPen(pluma)
                p.drawLine(pt(t.desde, 0.0), pt(min(t.hasta, lp), 0.0))
        else:
            p.setPen(_pluma(L.TEXTO, 4.0))
            p.drawLine(pt(0.0, 0.0), pt(lp, 0.0))


        # superficie: verticales en las puntas de cada lateral y su curva; el
        # lateral medio (hol, hm) al final, para que quede encima. Con la malla
        # solo el lateral medio: los demás ya se ven en ella
        azul = _pluma(L.AZUL, 1.4)
        orden = [i for i in elegidos if i != medio] + ([medio] if medio in elegidos else [])
        if malla:
            orden = [medio] if medio is not None else []
        for i in orden:
            lin = s.laterales[i]
            d = lin.diagrama
            a, b = d.puntos[0], d.puntos[-1]
            if i == medio:
                vertical, linea = _pluma(L.NARANJA, 1.8), _pluma(L.NARANJA, 2.6)
            elif i in fuertes:
                vertical, linea = azul, _pluma(L.AZUL, 1.8)
            else:
                vertical = _pluma(_alfa(L.AZUL, 70), 1.0)
                linea = _pluma(_alfa(L.AZUL, 80), 1.2)
            p.setPen(vertical)
            p.drawLine(pt(lin.u, 0.0), pt(lin.u, 0.0, a.presion))
            p.drawLine(pt(lin.u, lin.lado * b.x), pt(lin.u, lin.lado * b.x, b.presion))
            paso = max(1, len(d.puntos) // MAX_PUNTOS_CURVA)
            curva = d.puntos[::paso]
            if curva[-1] is not b:
                curva.append(b)
            p.setPen(linea)
            for q1, q2 in zip(curva, curva[1:]):
                p.drawLine(pt(lin.u, lin.lado * q1.x, q1.presion), pt(lin.u, lin.lado * q2.x, q2.presion))
        # bordes de la superficie: las entradas y los finales, por cada lado
        for lado in sorted(lados):
            suyos = [lin for lin in s.laterales if lin.lado * espejo == lado]
            entradas = [pt(lin.u, 0.0, lin.diagrama.p_entrada) for lin in suyos]
            finales = [pt(lin.u, lin.lado * lin.diagrama.largo, lin.diagrama.p_final) for lin in suyos]
            if s.ho is not None:
                entradas.insert(0, pt(0.0, 0.0, s.ho))
            p.setPen(_pluma(L.AZUL, 1.6))
            for serie in (entradas, finales):
                for q1, q2 in zip(serie, serie[1:]):
                    p.drawLine(q1, q2)
        if s.ho is not None:
            p.setPen(azul)
            p.drawLine(pt(0.0, 0.0), pt(0.0, 0.0, s.ho))

        # los rótulos al final, sobre todo lo demás y sin pisarse: primero las
        # presiones y caudales y luego las cotas de las curvas, que ceden su
        # sitio. Aquí no va la tubería (diámetro/largo): está en las otras dos
        # pestañas y en el texto de abajo, y en la perspectiva estorbaba
        self._ocupado = []
        self._limite = QRectF(2, 22, self._leyenda_x - 6, alto - 24)
        self._rotulos(p, s, pt)
        self._cambios_diametro(p, s, pt)
        self._cotas_curvas(p, pt)
        self._leyenda(p, s, ancho, alto)

    def _cambios_diametro(self, p, s, pt):
        """Donde el portalateral telescópico cambia de diámetro: un círculo
        sobre la tubería y un rótulo «Ø110 mm → Ø90 mm / hilera 22» debajo,
        con una línea hasta el punto."""
        tramos = tramos_portalateral(s)
        if len(tramos) < 2:
            return
        pl = s.portalateral
        fuente = QFont(p.font())
        negrita = QFont(fuente)
        negrita.setBold(True)
        for (a, _ca, _wa), (b, _cb, _wb) in zip(tramos, tramos[1:]):
            punto = pt(b.desde, 0.0)
            p.setPen(_pluma(L.TEXTO, 2.0))
            p.setBrush(QBrush(L.FONDO))
            p.drawEllipse(punto, 5.5, 5.5)
            p.setBrush(QBrush())
            lineas = [f"{_nombre_diametro(a)} → {_nombre_diametro(b)}",
                      f"hilera {_salida_en(pl, b.desde)}"]
            p.setFont(negrita)
            m = p.fontMetrics()
            ancho = max(m.boundingRect(t).width() for t in lineas) + 12
            alto = 2 * m.height() + 6
            p.setFont(fuente)
            elegida = None
            for dx, dy in ((-ancho / 2 - 20, 34), (-ancho / 2, 46), (-ancho - 14, 18),
                           (14, 26), (-ancho / 2, 76), (-ancho - 14, 52), (14, 60)):
                caja = QRectF(punto.x() + dx, punto.y() + dy, ancho, alto)
                if self._libre(caja):
                    elegida = caja
                    break
            if elegida is None:
                continue
            cerca = QPointF(min(max(punto.x(), elegida.left()), elegida.right()),
                            min(max(punto.y(), elegida.top()), elegida.bottom()))
            p.setPen(_pluma(L.TEXTO, 1.0))
            p.drawLine(punto, cerca)
            p.setPen(_pluma(L.TEXTO, 1.0))
            p.setBrush(QBrush(L.FONDO))
            p.drawRoundedRect(elegida, 3, 3)
            p.setBrush(QBrush())
            p.setFont(negrita)
            p.setPen(L.TEXTO)
            p.drawText(elegida, L.alineacion("AlignCenter"), tr("\n".join(lineas)))
            p.setFont(fuente)
            if hasattr(self, "_ocupado"):
                self._ocupado.append(QRectF(elegida))

    def _malla(self, p, s, pt, tema, presiones):
        """La superficie de presiones como malla coloreada, de atrás hacia
        delante para que las celdas cercanas tapen a las lejanas."""
        celdas = dp.malla_presiones(s)
        if not celdas:
            return
        lo, hi = min(presiones), max(presiones)
        self._rango_malla = (lo, hi)
        rango = max(hi - lo, 1e-6)
        dibujo = []
        for c in celdas:
            esq = [pt(u, v, z) for u, v, z in c.esquinas]
            suelo = pt(sum(e[0] for e in c.esquinas) / 4, sum(e[1] for e in c.esquinas) / 4)
            dibujo.append((suelo.y(), esq, c.presion))
        dibujo.sort(key=lambda d: d[0])          # lo de más arriba en pantalla, más lejos
        borde = _pluma(_alfa(QColor(30, 41, 59), 70), 0.5)
        tapa = QPainterPath()
        for _y, esq, _presion in dibujo:
            tapa.addPolygon(QPolygonF(esq))
        self._tapa_malla = tapa                  # las cotas del suelo no van encima
        for _y, esq, presion in dibujo:
            color = color_rampa(tema, (presion - lo) / rango)
            color.setAlpha(225)
            p.setPen(borde)
            p.setBrush(QBrush(color))
            p.drawPolygon(QPolygonF(esq))
        p.setBrush(QBrush())

    def _curvas_nivel(self, p, s, pt):
        """Curvas de nivel del terreno en el suelo del dibujo, con su cota."""
        curvas = dp.curvas_de_nivel(s, INTERVALO_CURVAS)
        self._curvas = curvas
        if curvas is None:
            return
        p.setPen(_pluma(_alfa(L.TERRENO, 220), 1.2))
        for segmentos in curvas.niveles.values():
            for (u1, v1), (u2, v2) in segmentos:
                p.drawLine(pt(u1, v1), pt(u2, v2))

    def _cotas_curvas(self, p, pt):
        """La cota de cada curva, en un tramo suyo donde no pise otro rótulo
        (se prueba desde el medio hacia los extremos; si no cabe, no se pone)."""
        curvas = getattr(self, "_curvas", None)
        if curvas is None:
            return
        decimales = 0 if curvas.intervalo >= 1 else (1 if curvas.intervalo >= 0.5 else 2)
        metricas = p.fontMetrics()
        for nivel, segmentos in curvas.niveles.items():
            texto = f"{nivel:.{decimales}f}"
            ancho = metricas.boundingRect(texto).width() + 8
            medio = len(segmentos) // 2
            orden = sorted(range(len(segmentos)), key=lambda k: abs(k - medio))
            for k in orden[::max(1, len(orden) // 40)]:
                (u1, v1), (u2, v2) = segmentos[k]
                c = pt((u1 + u2) / 2, (v1 + v2) / 2)
                caja = QRectF(c.x() - ancho / 2, c.y() - 8, ancho, 16)
                tapa = getattr(self, "_tapa_malla", None)
                if tapa is not None and tapa.intersects(caja):
                    continue                     # bajo la superficie: no se vería
                if self._libre(caja):
                    self._caja_rotulo(p, caja, texto, L.TERRENO, negrita=False)
                    break

    # --- rótulos sin solaparse --------------------------------------------

    def _libre(self, caja: QRectF) -> bool:
        limite = getattr(self, "_limite", None)
        if limite is not None and not limite.contains(caja):
            return False
        holgada = caja.adjusted(-2, -2, 2, 2)
        return not any(holgada.intersects(o) for o in getattr(self, "_ocupado", []))

    def _caja_rotulo(self, p, caja: QRectF, texto: str, color, negrita: bool = True):
        """Un rótulo sobre fondo blanco con borde de su color: se lee aunque
        pase una línea por detrás."""
        p.setPen(_pluma(_alfa(color, 110), 0.8))
        p.setBrush(QBrush(_alfa(L.FONDO, 235)))
        p.drawRoundedRect(caja, 3, 3)
        p.setBrush(QBrush())
        fuente = QFont(p.font())
        if negrita:
            gruesa = QFont(fuente)
            gruesa.setBold(True)
            p.setFont(gruesa)
        p.setPen(color)
        p.drawText(caja, L.alineacion("AlignCenter"), tr(texto))
        p.setFont(fuente)
        if hasattr(self, "_ocupado"):
            self._ocupado.append(QRectF(caja))

    def _leyenda(self, p, s, ancho, alto):
        """A la derecha: qué es cada rótulo, como el «Donde:» de los textos."""
        x = self._leyenda_x
        w = ancho - x - 8
        curvas = getattr(self, "_curvas", None)
        fq = dp.formato_caudal
        iguales = _caudales_iguales(s)
        filas = [
            ("punto", L.AZUL, "Ho", tr("entrada del portalateral")
             + (tr(" (= Hmáx)") if s.p_max is None or s.ho is None
                or s.p_max.presion <= s.ho + 0.01 else "")),
            ("punto", L.MORADO, tr("Hmáx"), tr("máxima de un gotero")),
            ("linea", L.NARANJA, "hol", tr("entrada del lateral medio (naranja)")),
            ("linea", L.ROJO, "hm", tr("media de todos los goteros")),
            ("punto", L.AZUL, tr("hmín"), tr("mínima de un gotero")),
            ("punto", L.VERDE, "q", tr("caudal de un gotero: qmáx, qm, qmín")
             + (tr("; los tres {fq_l_h_s_qm} L/h").format(fq_l_h_s_qm=fq('L/h', s.qm)) if iguales else "")),
            ("linea", L.AZUL, "", tr("laterales con su curva de presiones"))
            if getattr(self, "tema", TEMA_LINEAS) not in RAMPAS else
            ("linea", QColor(30, 41, 59), "", tr("malla: la superficie de presiones, "
             "una fila por lateral")),
        ]
        for t, color, grosor in tramos_portalateral(s):
            filas.append(("tubo", color, "", f"portalateral {_nombre_diametro(t)}"
                          f" ({t.largo:.1f} m)", grosor))
        if curvas is not None:
            paso = "{:.0f}".format(curvas.intervalo) if curvas.intervalo >= 1 else \
                "{:.2f}".format(curvas.intervalo)
            filas.append(("linea", L.TERRENO, "", tr("curvas de nivel cada {paso} m").format(paso=paso)))
        metricas = p.fontMetrics()
        envolver = L.alineacion("AlignLeft") | L.alineacion("TextWordWrap")
        normal = QFont(p.font())
        negrita = QFont(normal)
        negrita.setBold(True)
        y = 30.0
        p.setFont(negrita)
        p.setPen(L.TEXTO)
        p.drawText(QRectF(x + 8, y, w - 16, 16), L.alineacion("AlignLeft"),
                   tr("Donde (presiones en m):"))
        p.setFont(normal)
        y += 20
        # con la malla, primero su rampa: es lo que hace falta para leerla
        if getattr(self, "_rango_malla", None) is not None:
            y += 4
        rango = getattr(self, "_rango_malla", None)
        if rango is not None:
            lo, hi = rango
            tema = getattr(self, "tema", TEMA_LINEAS)
            p.setFont(negrita)
            p.setPen(L.TEXTO)
            p.drawText(QRectF(x + 8, y, w - 16, 16), L.alineacion("AlignLeft"),
                       tr("Malla: presión (m)"))
            p.setFont(normal)
            y += 18
            barra = QRectF(x + 10, y, w - 20, 12)
            pasos = 48
            p.setPen(L.sin_pluma())
            for k in range(pasos):
                p.setBrush(QBrush(color_rampa(tema, (k + 0.5) / pasos)))
                p.drawRect(QRectF(barra.left() + barra.width() * k / pasos, barra.top(),
                                  barra.width() / pasos + 0.6, barra.height()))
            p.setBrush(QBrush())
            p.setPen(_pluma(L.EJE, 0.8))
            p.drawRect(barra)
            p.setPen(L.TEXTO)
            y += 14
            p.drawText(QRectF(barra.left(), y, 80, 16), L.alineacion("AlignLeft"), f"{lo:.2f}")
            p.drawText(QRectF(barra.right() - 80, y, 80, 16), L.alineacion("AlignRight"),
                       f"{hi:.2f}")
            y += 20
        p.setFont(negrita)
        # ancho de la columna de nombres: el del más largo
        columna = max(_ancho_texto(p, f[2]) for f in filas if f[2]) + 8
        p.setFont(normal)
        for fila in filas:
            tipo, color, nombre, texto = fila[:4]
            cy = y + 8
            if tipo == "punto":
                p.setPen(L.sin_pluma())
                p.setBrush(QBrush(color))
                p.drawEllipse(QPointF(x + 16, cy), 3.4, 3.4)
                p.setBrush(QBrush())
            elif tipo == "linea":
                p.setPen(_pluma(color, 2.2))
                p.drawLine(QPointF(x + 8, cy), QPointF(x + 24, cy))
            elif tipo == "tubo":
                p.setPen(_pluma(color, fila[4]))
                p.drawLine(QPointF(x + 8, cy), QPointF(x + 24, cy))
            else:
                p.setPen(_pluma(color, 1.0))
                p.drawLine(QPointF(x + 9, cy), QPointF(x + 23, cy))
            x_txt = x + 30
            if nombre:
                p.setFont(negrita)
                p.setPen(L.TEXTO)
                p.drawText(QRectF(x + 30, y, columna, 16), L.alineacion("AlignLeft"), tr(nombre))
                p.setFont(normal)
                x_txt = x + 30 + columna
            ancho_txt = x + w - 8 - x_txt
            alto_txt = metricas.boundingRect(QRectF(x_txt, y, ancho_txt, 400).toRect(),
                                             envolver, texto).height()
            p.setPen(L.TEXTO)
            p.drawText(QRectF(x_txt, y, ancho_txt, alto_txt + 2), envolver, tr(texto))
            y += max(16, alto_txt) + 5
            if y > alto - 20:
                break
        p.setPen(_pluma(L.REJILLA, 1.0))
        p.drawRoundedRect(QRectF(x, 24, w, min(y, alto - 8) - 20), 4, 4)

    @staticmethod
    def _referencia(p, suelo, arriba, color):
        """Un punto de la superficie con su vertical punteada hasta el suelo."""
        p.setPen(_pluma(color, 1.2, "DashLine"))
        p.drawLine(suelo, arriba)
        p.setPen(L.sin_pluma())
        p.setBrush(QBrush(color))
        p.drawEllipse(arriba, 3.4, 3.4)
        p.drawEllipse(suelo, 2.4, 2.4)
        p.setBrush(QBrush())

    def _rotulos(self, p, s, pt):
        negrita = QFont(p.font())
        negrita.setBold(True)
        normal = QFont(p.font())

        def rotulo(punto, texto, color=L.TEXTO, dx=4, dy=-16, derecha=False):
            """El rótulo donde se pidió o, si pisa otro, en el sitio libre más
            cercano alrededor del punto, con una línea fina hasta él."""
            p.setFont(negrita)
            ancho = p.fontMetrics().boundingRect(texto).width() + 10
            p.setFont(normal)
            alto = 18.0

            def caja_en(ddx, ddy, izquierda):
                return QRectF(punto.x() + ddx - (ancho if izquierda else 0),
                              punto.y() + ddy, ancho, alto)

            candidatos = [(dx, dy, derecha)]
            for paso in (0, 1, 2, 3, 4):
                sube, baja = -18 - 20 * paso, 2 + 20 * paso
                candidatos += [(6, sube, False), (-6, sube, True), (6, baja, False),
                               (-6, baja, True), (-ancho / 2, sube, False),
                               (-ancho / 2, baja, False)]
            elegida = None
            for ddx, ddy, izq in candidatos:
                c = caja_en(ddx, ddy, izq)
                if self._libre(c):
                    elegida = c
                    break
            if elegida is None:
                elegida = caja_en(dx, dy, derecha)
            cerca = QPointF(min(max(punto.x(), elegida.left()), elegida.right()),
                            min(max(punto.y(), elegida.top()), elegida.bottom()))
            if (cerca.x() - punto.x()) ** 2 + (cerca.y() - punto.y()) ** 2 > 14 ** 2:
                p.setPen(_pluma(_alfa(color, 160), 0.8))
                p.drawLine(punto, cerca)
            self._caja_rotulo(p, elegida, texto, color)

        if s.ho is not None:
            nombre = tr("Ho = Hmáx") if s.p_max is None or s.p_max.presion <= s.ho + 0.01 else "Ho"
            rotulo(pt(0.0, 0.0, s.ho), f"{nombre} {s.ho:.2f}", dx=-6, derecha=True)
        if s.hol is not None:
            lin = s.laterales[s.hol]
            rotulo(pt(lin.u, 0.0, lin.diagrama.p_entrada), f"hol {lin.diagrama.p_entrada:.2f}")
        if s.p_max is not None and s.ho is not None and s.p_max.presion > s.ho + 0.01:
            # Hmáx con su referencia: el punto en la superficie y su vertical hasta
            # el emisor del suelo, para que se vea dónde está
            u, v, z = s.punto(s.p_max)
            self._referencia(p, pt(u, v), pt(u, v, z), L.MORADO)
            # a la izquierda y por debajo: arriba a la derecha van hm y hmín
            rotulo(pt(u, v, z), tr("Hmáx {z:.2f}").format(z=z), L.MORADO, dx=-8, dy=2, derecha=True)
        # hm: la vertical roja del emisor medio, con qm en el suelo
        u, v, z = s.punto(s.p_hm)
        p.setPen(_pluma(L.ROJO, 1.6))
        p.drawLine(pt(u, v), pt(u, v, z))
        p.setBrush(QBrush(L.ROJO))
        p.drawEllipse(pt(u, v), 2.6, 2.6)
        p.setBrush(QBrush())
        rotulo(pt(u, v, z), f"hm {z:.2f}", dx=-6, derecha=True)
        u, v, z = s.punto(s.p_min)
        self._referencia(p, pt(u, v), pt(u, v, z), L.AZUL)
        rotulo(pt(u, v, z), tr("hmín {z:.2f}").format(z=z), dx=6, dy=2)
        if s.q_max is None:
            return
        fq = dp.formato_caudal
        um, vm, _z = s.punto(s.p_hm)
        if _caudales_iguales(s):
            rotulo(pt(um, vm), "qm", L.VERDE, dx=6, dy=2)     # el valor va en la leyenda
            return
        rotulo(pt(um, vm), f"qm {fq('L/h', s.qm)}", L.VERDE, dx=6, dy=2)
        u, v, _z = s.punto(s.q_max)
        rotulo(pt(u, v), tr("qmáx {fq_l_h_s_q_max_q}").format(fq_l_h_s_q_max_q=fq('L/h', s.q_max.q)), L.VERDE, dx=6, dy=2)
        u, v, _z = s.punto(s.q_min)
        rotulo(pt(u, v), tr("qmín {fq_l_h_s_q_min_q}").format(fq_l_h_s_q_min_q=fq('L/h', s.q_min.q)), L.VERDE, dx=6, dy=2)


# ---------------------------------------------------------------------------
# tema «Presentación»: la subunidad como en la figura de la presentación
# ---------------------------------------------------------------------------

TEMA_PRESENTACION = "presentacion"
#: Perspectiva de la figura de la presentación (por largo completo, pantalla
#: con y hacia abajo): el portalateral baja a la derecha, los laterales suben a
#: la derecha y la presión se levanta sobre un zócalo.
PRES_A = (1.0, 0.435)          # todo el portalateral
PRES_B = (0.325, -0.487)       # todo el lateral
PRES_ZOCALO = 0.094            # altura de la presión más baja sobre el suelo
PRES_ALTO = 0.314              # de la más baja a la más alta
PRES_SUELO = QColor("#EFEADF")
PRES_ESQUINA = QColor(51, 65, 85)       # la presión en las demás esquinas
PRES_SUELO_BORDE = QColor("#C9C2B0")
PRES_CURVA = QColor("#C07A3A")
PRES_CURVA_TEXTO = QColor("#8A4B12")
PRES_TINTA = QColor("#16302E")
PRES_SUAVE = QColor("#4B5F5C")
PRES_AZUL = QColor("#1D4ED8")
PRES_MORADO = QColor("#7E22CE")
PRES_OCRE = QColor("#B45309")
PRES_ROJO = QColor("#DC2626")
PRES_LATERAL = QColor("#E8890C")
PRES_OPACIDAD = 0.82           # la superficie deja ver algo de lo de abajo
PRES_COLUMNA = 190             # px a la derecha: leyenda, barra de colores y resumen


def _leyenda_tramo(t) -> str:
    """«Ø90/5-80m»: diámetro, clase (sin la «C-») y largo del tramo."""
    clase = (t.clase or "").strip()
    if clase.upper().startswith("C-"):
        clase = clase[2:]
    largo = t.largo
    largo_txt = f"{largo:.0f}" if abs(largo - round(largo)) < 0.05 else f"{largo:.1f}"
    return f"{_nombre_diametro(t)}/" + (f"{clase}-" if clase else "") + f"{largo_txt}m"


def _paso_bonito(largo: float, partes: int) -> float:
    """Un paso redondo (1, 2, 2.5 o 5 por 10ⁿ) para unas `partes` marcas."""
    if largo <= 0:
        return 1.0
    crudo = largo / max(1, partes)
    potencia = 10 ** math.floor(math.log10(crudo))
    for m in (1, 2, 2.5, 5, 10):
        if m * potencia >= crudo:
            return m * potencia
    return 10 * potencia


def _fmt_marca(v: float) -> str:
    return f"{v:.0f}" if abs(v - round(v)) < 1e-6 else f"{v:g}"


def pintar_presentacion(self, p: QPainter, s, ancho: float, alto: float) -> None:
    """La superficie de presiones limpia, como en la presentación: suelo con
    curvas de nivel, el portalateral por diámetro al frente, la superficie lisa
    con la rampa Viridis, el lateral medio en naranja y solo Ho, hmín, Hmáx y
    hol en cajas. A la derecha, los diámetros, la barra de colores y hm/q."""
    ctx = SimpleNamespace(ancho=ancho, alto=alto)
    _presentacion_encuadre(self, p, s, ctx)
    _presentacion_suelo(self, p, s, ctx)
    _presentacion_superficie(self, p, s, ctx)
    _presentacion_portalateral(self, p, s, ctx)
    _presentacion_ejes(self, p, s, ctx)
    _presentacion_marcas(self, p, s, ctx)
    _presentacion_columna(self, p, s, ctx)


def _presentacion_encuadre(self, p, s, ctx):
    """Las fuentes, el rango de presiones y la proyección con su escala."""
    ctx.base_fuente = QFont(p.font())
    ctx.normal = QFont(ctx.base_fuente)
    ctx.normal.setPointSizeF(max(8.0, ctx.base_fuente.pointSizeF() * 1.05))
    ctx.chica = QFont(ctx.base_fuente)
    ctx.chica.setPointSizeF(max(7.0, ctx.base_fuente.pointSizeF() * 0.88))
    ctx.negrita = QFont(ctx.normal)
    ctx.negrita.setBold(True)
    ctx.grande = QFont(ctx.negrita)
    ctx.grande.setPointSizeF(ctx.normal.pointSizeF() * 1.12)

    ctx.lp = s.largo_portalateral or 1.0
    ctx.ll = s.largo_lateral or 1.0
    presiones = [q.presion for lin in s.laterales for q in lin.diagrama.puntos]
    ctx.lo_e, ctx.hi_e = min(presiones), max(presiones)      # la barra: la de los goteros
    lo, hi = ctx.lo_e, ctx.hi_e
    if s.ho is not None:
        lo, hi = min(lo, s.ho), max(hi, s.ho)
    rango = max(hi - lo, 0.2)
    ctx.espejo = -1 if {lin.lado for lin in s.laterales} == {-1} else 1
    ctx.lados = {lin.lado * ctx.espejo for lin in s.laterales}
    # v con el signo de los datos (el lado de cada lateral); en pantalla, el
    # lado que se aleja hacia arriba es el de espejo · v > 0
    crudos = {lin.lado for lin in s.laterales}
    ctx.v_lo = -ctx.ll if -1 in crudos else 0.0
    ctx.v_hi = ctx.ll if 1 in crudos else 0.0

    def abstracto(u, v, z=None):
        un = u / ctx.lp
        vn = ctx.espejo * v / ctx.ll
        alto_z = 0.0 if z is None else PRES_ZOCALO + PRES_ALTO * (z - lo) / rango
        return un * PRES_A[0] + vn * PRES_B[0], un * PRES_A[1] + vn * PRES_B[1] - alto_z

    # encuadre con la misma escala en x e y (que no se deforme)
    esquinas = [abstracto(u, v, z) for u in (0.0, ctx.lp) for v in (ctx.v_lo, ctx.v_hi)
                for z in (None, hi)]
    xs, ys = [c[0] for c in esquinas], [c[1] for c in esquinas]
    ctx.columna = min(PRES_COLUMNA, max(150.0, 0.2 * ctx.ancho))
    marco = QRectF(96, 40, ctx.ancho - ctx.columna - 96 - 56, ctx.alto - 40 - 62)
    escala = min(marco.width() / max(1e-9, max(xs) - min(xs)),
                 marco.height() / max(1e-9, max(ys) - min(ys)))
    dx = marco.left() + (marco.width() - escala * (max(xs) - min(xs))) / 2 - escala * min(xs)
    dy = marco.top() + (marco.height() - escala * (max(ys) - min(ys))) / 2 - escala * min(ys)

    def pt(u, v, z=None):
        a, b = abstracto(u, v, z)
        return QPointF(dx + a * escala, dy + b * escala)
    ctx.pt = pt

    self._ocupado = []
    self._limite = QRectF(2, 22, ctx.ancho - ctx.columna - 4, ctx.alto - 24)
    self._rango_malla = (ctx.lo_e, ctx.hi_e)


def _presentacion_suelo(self, p, s, ctx):
    """El suelo y las curvas de nivel con su cota, que la superficie tapa después."""
    # 1. el suelo
    suelo = [ctx.pt(0, ctx.v_lo), ctx.pt(ctx.lp, ctx.v_lo), ctx.pt(ctx.lp, ctx.v_hi), ctx.pt(0, ctx.v_hi)]
    p.setPen(_pluma(PRES_SUELO_BORDE, 1.2))
    p.setBrush(QBrush(PRES_SUELO))
    p.drawPolygon(QPolygonF(suelo))
    p.setBrush(QBrush())

    # el contorno de la superficie en pantalla: las cotas de las curvas que
    # quedarían debajo no se ponen (la superficie las taparía)
    tapa = QPainterPath()
    for lado in ctx.lados:
        suyos = [lin for lin in s.laterales if lin.lado * ctx.espejo == lado]
        if len(suyos) < 2:
            continue
        borde = [ctx.pt(suyos[0].u, suyos[0].lado * q.x, q.presion)
                 for q in suyos[0].diagrama.puntos[::4]]
        borde += [ctx.pt(lin.u, lin.lado * lin.diagrama.largo, lin.diagrama.p_final) for lin in suyos]
        borde += [ctx.pt(suyos[-1].u, suyos[-1].lado * q.x, q.presion)
                  for q in suyos[-1].diagrama.puntos[::-4]]
        borde += [ctx.pt(lin.u, 0.0, lin.diagrama.p_entrada) for lin in reversed(suyos)]
        tapa.addPolygon(QPolygonF(borde))

    # 2. curvas de nivel con su cota (la superficie las tapa después)
    curvas = dp.curvas_de_nivel(s, INTERVALO_CURVAS, columnas=60)
    self._curvas = curvas
    if curvas is not None:
        p.setPen(_pluma(PRES_CURVA, 1.3))
        for segmentos in curvas.niveles.values():
            for (u1, v1), (u2, v2) in segmentos:
                p.drawLine(ctx.pt(u1, v1), ctx.pt(u2, v2))
        decimales = 0 if curvas.intervalo >= 1 else (1 if curvas.intervalo >= 0.5 else 2)
        p.setFont(ctx.chica)
        m = p.fontMetrics()
        puestas = []
        for nivel, segmentos in sorted(curvas.niveles.items()):
            texto = f"{nivel:.{decimales}f}"
            w = m.boundingRect(texto).width() + 6
            # el rótulo hacia el medio de la curva, sin pisar otro
            medios = sorted(segmentos, key=lambda sg: (sg[0][0] + sg[1][0]) / 2)
            orden = sorted(range(len(medios)), key=lambda k: abs(k - len(medios) * 0.55))
            for k in orden[::max(1, len(orden) // 30)]:
                (u1, v1), (u2, v2) = medios[k]
                c = ctx.pt((u1 + u2) / 2, (v1 + v2) / 2)
                caja = QRectF(c.x() - w / 2, c.y() - 7, w, 14)
                if any(caja.adjusted(-4, -2, 4, 2).intersects(o) for o in puestas) \
                        or tapa.intersects(caja):
                    continue
                puestas.append(caja)
                p.setPen(L.sin_pluma())
                p.setBrush(QBrush(PRES_SUELO))
                p.drawRect(caja)
                p.setBrush(QBrush())
                p.setPen(PRES_CURVA_TEXTO)
                p.drawText(caja, L.alineacion("AlignCenter"), tr(texto))
                break


def _presentacion_superficie(self, p, s, ctx):
    """La superficie de presiones, las verticales que van debajo y el lateral medio."""
    # 3. la superficie: celdas finas, sin malla, de atrás hacia delante
    celdas = dp.malla_presiones(s, filas_max=90, columnas=40)
    dibujo = []
    for c in celdas:
        esq = [ctx.pt(u, v, z) for u, v, z in c.esquinas]
        uc = sum(e[0] for e in c.esquinas) / 4
        vc = sum(e[1] for e in c.esquinas) / 4
        dibujo.append((ctx.pt(uc, vc).y(), esq, c.presion))
    dibujo.sort(key=lambda d: d[0])
    ctx.rango_e = max(ctx.hi_e - ctx.lo_e, 1e-6)

    # las verticales de hmín y Hmáx van debajo de la superficie: se ven a
    # través de ella, más tenues
    debajo = []
    ho_es_max = s.p_max is None or s.ho is None or s.p_max.presion <= s.ho + 0.01
    if s.p_min is not None:
        debajo.append((s.punto(s.p_min), PRES_AZUL))
    if s.p_max is not None and not ho_es_max:
        debajo.append((s.punto(s.p_max), PRES_MORADO))
    if s.p_hm is not None:
        debajo.append((s.punto(s.p_hm), PRES_ROJO))
    for (u, v, z), color in debajo:
        p.setPen(_pluma(color, 1.8, "DashLine"))
        p.drawLine(ctx.pt(u, v), ctx.pt(u, v, z))

    # la superficie en una capa aparte, opaca, y luego encima con algo de
    # transparencia (pintar cada celda transparente marcaría sus bordes)
    escala_px = 1.0
    try:
        escala_px = float(p.device().devicePixelRatioF()) or 1.0
    except Exception:  # noqa: BLE001  - un dispositivo sin esa función
        escala_px = 1.0
    formato = buscar_enum(QImage, "Format_ARGB32_Premultiplied") or \
        buscar_enum(QImage, "Format_ARGB32")
    capa = QImage(max(1, int(ctx.ancho * escala_px)), max(1, int(ctx.alto * escala_px)), formato)
    capa.setDevicePixelRatio(escala_px)
    capa.fill(QColor(0, 0, 0, 0))
    pc = QPainter(capa)
    try:
        pc.setRenderHint(L.antialias(), True)
        for _y, esq, presion in dibujo:
            color = color_rampa("viridis", (presion - ctx.lo_e) / ctx.rango_e)
            pc.setPen(_pluma(color, 0.7))
            pc.setBrush(QBrush(color))
            pc.drawPolygon(QPolygonF(esq))
    finally:
        pc.end()
    p.save()
    p.setOpacity(PRES_OPACIDAD)
    p.drawImage(QRectF(0, 0, ctx.ancho, ctx.alto), capa)
    p.restore()

    # 4. el lateral medio, en naranja, sobre la superficie
    if s.hol is not None:
        lin = s.laterales[s.hol]
        pts = lin.diagrama.puntos
        paso = max(1, len(pts) // 80)
        curva = pts[::paso] + ([pts[-1]] if pts[::paso][-1] is not pts[-1] else [])
        p.setPen(_pluma(PRES_LATERAL, 2.6))
        for q1, q2 in zip(curva, curva[1:]):
            p.drawLine(ctx.pt(lin.u, lin.lado * q1.x, q1.presion), ctx.pt(lin.u, lin.lado * q2.x, q2.presion))


def _presentacion_portalateral(self, p, s, ctx):
    """El portalateral al frente, grueso según el diámetro, con el corte para su nombre."""
    # 5. el portalateral al frente, grueso según el diámetro, con un corte
    # donde va el nombre de cada tramo (como las cotas en las curvas de nivel)
    ctx.tramos = tramos_portalateral(s)
    ctx.plano = _estilo("FlatCap")
    ctx.fuente_tubo = QFont(ctx.chica)
    ctx.fuente_tubo.setBold(True)
    ctx.rotulos_tubo = []
    if ctx.tramos:
        a0, a1 = ctx.pt(0.0, 0.0), ctx.pt(ctx.lp, 0.0)
        ang_t = math.degrees(math.atan2(a1.y() - a0.y(), a1.x() - a0.x()))
        if ang_t > 90 or ang_t < -90:
            ang_t += 180
        cambios = [ctx.pt(b_.desde, 0.0) for (_a, _ca, _wa), (b_, _cb, _wb)
                   in zip(ctx.tramos, ctx.tramos[1:])]
        estorbos = [QRectF(c.x() - 8, c.y() - 8, 16, 16) for c in cambios]
        p.setFont(ctx.fuente_tubo)
        fm = p.fontMetrics()
        corte = QPainterPath()
        for t, color, grosor in ctx.tramos:
            texto = _nombre_diametro(t)
            tw, th = fm.boundingRect(texto).width() + 8, max(fm.height(), grosor + 4) + 1
            desde, hasta = t.desde, min(t.hasta, ctx.lp)
            largo_px = math.hypot(ctx.pt(hasta, 0.0).x() - ctx.pt(desde, 0.0).x(),
                                  ctx.pt(hasta, 0.0).y() - ctx.pt(desde, 0.0).y())
            if largo_px < tw + 16:
                continue                     # el tramo es más corto que su rótulo
            for f in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8):
                medio_px = f * largo_px      # que no se salga del tramo
                if medio_px - tw / 2 < 8 or medio_px + tw / 2 > largo_px - 8:
                    continue
                c = ctx.pt(desde + f * (hasta - desde), 0.0)
                giro = QTransform()
                giro.translate(c.x(), c.y())
                giro.rotate(ang_t)
                camino = QPainterPath()
                camino.addPolygon(giro.map(QPolygonF(QRectF(-tw / 2, -th / 2, tw, th))))
                if any(camino.intersects(o) for o in estorbos):
                    continue
                ctx.rotulos_tubo.append((c, ang_t, tw, th, texto, color))
                corte.addPath(camino)
                break
        p.save()
        if not corte.isEmpty():
            todo = QPainterPath()
            todo.addRect(QRectF(-10, -10, ctx.ancho + 20, ctx.alto + 20))
            p.setClipPath(todo.subtracted(corte))
        for t, color, grosor in ctx.tramos:
            pluma = _pluma(color, grosor * 1.05)
            if ctx.plano is not None:
                pluma.setCapStyle(ctx.plano)
            p.setPen(pluma)
            p.drawLine(ctx.pt(t.desde, 0.0), ctx.pt(min(t.hasta, ctx.lp), 0.0))
        p.restore()
        p.setFont(ctx.normal)
    else:
        p.setPen(_pluma(PRES_TINTA, 6.0))
        p.drawLine(ctx.pt(0.0, 0.0), ctx.pt(ctx.lp, 0.0))


def _presentacion_ejes(self, p, s, ctx):
    """Las marcas de los ejes, los cambios de diámetro y los nombres de los ejes."""
    # 6. marcas de los ejes y sus nombres
    p.setFont(ctx.normal)
    p.setPen(PRES_SUAVE)
    paso_u = _paso_bonito(ctx.lp, 3)
    v_far = ctx.espejo * ctx.ll
    k = 0.0
    while k <= ctx.lp * 1.02 + 1e-6:
        c = ctx.pt(min(k, ctx.lp), 0.0)
        caja = QRectF(c.x() - 30, c.y() + 10, 44, 18)
        p.drawText(caja, L.alineacion("AlignCenter"), tr(_fmt_marca(k)))
        self._ocupado.append(caja)
        k += paso_u
    paso_v = _paso_bonito(abs(v_far), 2)
    k = paso_v
    while k <= abs(v_far) * 1.02 + 1e-6:
        kk = min(k, abs(v_far))
        c = ctx.pt(ctx.lp, math.copysign(kk, v_far) if v_far else kk)
        caja = QRectF(c.x() + 12, c.y() - 9, 44, 18)
        p.drawText(caja, L.alineacion("AlignLeft"), tr(_fmt_marca(k)))
        self._ocupado.append(caja)
        k += paso_v
    # 7. los diámetros: un círculo donde cambia y el nombre de cada tramo
    # escrito a lo largo de la tubería, del lado de afuera
    if ctx.tramos:
        for (_a, _ca, _wa), (b_, _cb, _wb) in zip(ctx.tramos, ctx.tramos[1:]):
            punto = ctx.pt(b_.desde, 0.0)
            p.setPen(_pluma(PRES_TINTA, 2.2))
            p.setBrush(QBrush(QColor("white")))
            p.drawEllipse(punto, 6.0, 6.0)
            p.setBrush(QBrush())
            self._ocupado.append(QRectF(punto.x() - 7, punto.y() - 7, 14, 14))
        # el nombre de cada tramo, sin fondo: la tubería ya se cortó ahí
        p.setFont(ctx.fuente_tubo)
        for c, ang_t, tw, th, texto, color in ctx.rotulos_tubo:
            p.save()
            p.translate(c.x(), c.y())
            p.rotate(ang_t)
            p.setPen(color)
            p.drawText(QRectF(-tw / 2, -th / 2, tw, th), L.alineacion("AlignCenter"), tr(texto))
            p.restore()
            self._ocupado.append(QRectF(c.x() - 4, c.y() - 4, 8, 8))
        p.setFont(ctx.normal)

    # los nombres de los ejes, donde no pisen las marcas ni los cambios de diámetro
    p.setFont(ctx.grande)
    p.setPen(PRES_TINTA)
    for (u1, v1), (u2, v2), texto, (ox, oy) in (
            ((0.0, 0.0), (ctx.lp, 0.0), tr("Portalateral (m)"), (0.0, 1.0)),
            ((ctx.lp, 0.0), (ctx.lp, v_far), tr("Lateral (m)"), (1.0, 0.0))):
        a, b = ctx.pt(u1, v1), ctx.pt(u2, v2)
        ang = math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x()))
        if ang > 90 or ang < -90:
            ang += 180
        # hacia afuera del suelo
        nx, ny = (-(b.y() - a.y()), b.x() - a.x())
        largo_n = math.hypot(nx, ny) or 1.0
        nx, ny = nx / largo_n, ny / largo_n
        centro = ctx.pt(ctx.lp / 2, v_far / 2)
        mx, my = (a.x() + b.x()) / 2, (a.y() + b.y()) / 2
        if (mx + nx - centro.x()) ** 2 + (my + ny - centro.y()) ** 2 < \
                (mx - centro.x()) ** 2 + (my - centro.y()) ** 2:
            nx, ny = -nx, -ny
        # el texto girado, tal como se pinta, para ver si pisa algo
        tw = p.fontMetrics().boundingRect(texto).width() + 8
        th = p.fontMetrics().height() + 4

        def girado(x, y):
            giro = QTransform()
            giro.translate(x, y)
            giro.rotate(ang)
            camino = QPainterPath()
            camino.addPolygon(giro.map(QPolygonF(QRectF(-tw / 2, -th / 2, tw, th))))
            return camino

        elegido = None
        for sep in (40, 52, 64, 76, 90, 104):
            for f in (0.72, 0.6, 0.84, 0.5):
                x = a.x() + f * (b.x() - a.x()) + sep * nx
                y = a.y() + f * (b.y() - a.y()) + sep * ny
                camino = girado(x, y)
                if not any(camino.intersects(o.adjusted(-2, -2, 2, 2)) for o in self._ocupado):
                    elegido = (x, y)
                    break
            if elegido:
                break
        if elegido is None:
            continue                     # sin sitio: mejor sin nombre que encima de otro
        x, y = elegido
        p.save()
        p.translate(x, y)
        p.rotate(ang)
        p.drawText(QRectF(-tw / 2 - 20, -th / 2, tw + 40, th), L.alineacion("AlignCenter"), tr(texto))
        p.restore()
        # lo que ocupa: su centro (el resto no pisa nada, ya se comprobó)
        self._ocupado.append(QRectF(x - 10, y - 5, 20, 10))


def _presentacion_marcas(self, p, s, ctx):
    """Ho, hmín, Hmáx y hol con su caja, las esquinas y la válvula de la subunidad."""
    # 8. Ho, hmín, Hmáx y hol: punto, vertical punteada al suelo y caja
    marcados = []          # (u, v) de los puntos ya rotulados

    def marca(u, v, z, texto, color, candidatos, vertical=True):
        marcados.append((u, v))
        arriba, suelo_p = ctx.pt(u, v, z), ctx.pt(u, v)
        if vertical:
            p.setPen(_pluma(color, 1.8, "DashLine"))
            p.drawLine(suelo_p, arriba)
        p.setPen(_pluma(QColor("white"), 1.6))
        p.setBrush(QBrush(color))
        p.drawEllipse(arriba, 5.0, 5.0)
        p.setBrush(QBrush())
        p.setFont(ctx.negrita)
        m = p.fontMetrics()
        w = m.boundingRect(texto).width() + 12
        h = m.height() + 6
        caja = None
        for ox, oy, donde in candidatos:
            x0 = {"izq": arriba.x() + ox - w, "der": arriba.x() + ox,
                  "centro": arriba.x() + ox - w / 2}[donde]
            c = QRectF(x0, arriba.y() + oy, w, h)
            if self._libre(c):
                caja = c
                break
        if caja is None:
            ox, oy, donde = candidatos[0]
            x0 = {"izq": arriba.x() + ox - w, "der": arriba.x() + ox,
                  "centro": arriba.x() + ox - w / 2}[donde]
            caja = QRectF(x0, arriba.y() + oy, w, h)
        cerca = QPointF(min(max(arriba.x(), caja.left()), caja.right()),
                        min(max(arriba.y(), caja.top()), caja.bottom()))
        if math.hypot(cerca.x() - arriba.x(), cerca.y() - arriba.y()) > 10:
            p.setPen(_pluma(color, 1.0))
            p.drawLine(arriba, cerca)
        p.setPen(_pluma(color, 1.4))
        p.setBrush(QBrush(QColor("white")))
        p.drawRoundedRect(caja, 4, 4)
        p.setBrush(QBrush())
        p.setPen(color)
        p.drawText(caja, L.alineacion("AlignCenter"), tr(texto))
        self._ocupado.append(QRectF(caja))

    arriba_c = [(0, -40, "centro"), (12, -36, "der"), (-12, -36, "izq"), (0, 12, "centro"),
                (0, -66, "centro"), (14, 8, "der"), (-14, 8, "izq")]
    ho_es_max = s.p_max is None or s.ho is None or s.p_max.presion <= s.ho + 0.01
    if s.ho is not None:
        marca(0.0, 0.0, s.ho, f"{'Ho = Hmáx' if ho_es_max else 'Ho'} {s.ho:.2f}", PRES_AZUL,
              [(-12, -36, "izq"), (-12, -10, "izq"), (-12, 10, "izq")] + arriba_c)
    if s.p_min is not None:
        u, v, z = s.punto(s.p_min)
        marca(u, v, z, tr("hmín {z:.2f}").format(z=z), PRES_AZUL, arriba_c, vertical=False)
    if s.p_max is not None and not ho_es_max:
        u, v, z = s.punto(s.p_max)
        marca(u, v, z, tr("Hmáx {z:.2f}").format(z=z), PRES_MORADO,
              [(-12, -36, "izq"), (0, -40, "centro"), (12, -36, "der")] + arriba_c,
              vertical=False)
    if s.p_hm is not None:
        # hm es la media de todos los goteros; el punto, el gotero más cercano a ella
        u, v, _z = s.punto(s.p_hm)
        marca(u, v, _z, f"hm {s.hm:.2f}", PRES_ROJO,
              [(12, -36, "der"), (0, -40, "centro"), (-12, -36, "izq")] + arriba_c,
              vertical=False)
    if s.hol is not None:
        lin = s.laterales[s.hol]
        z = lin.diagrama.p_entrada
        marca(lin.u, 0.0, z, f"hol {z:.2f}", PRES_OCRE,
              [(18, 26, "der"), (18, 6, "der"), (18, 46, "der"), (-18, 26, "izq")] + arriba_c)

    # las demás esquinas de la superficie: la presión en el final del primer
    # lateral y en la entrada y el final del último, salvo que ya haya un
    # rótulo cerca (hmín o Hmáx suelen caer en una de ellas)
    cerca_de = 0.10 * max(ctx.lp, ctx.ll)
    for lado in sorted(ctx.lados):
        suyos = sorted((lin for lin in s.laterales if lin.lado * ctx.espejo == lado), key=lambda lin: lin.u)
        if not suyos:
            continue
        primero, ultimo = suyos[0], suyos[-1]
        esquinas_s = [(primero.u, primero.lado * primero.diagrama.largo, primero.diagrama.p_final),
                      (ultimo.u, 0.0, ultimo.diagrama.p_entrada),
                      (ultimo.u, ultimo.lado * ultimo.diagrama.largo, ultimo.diagrama.p_final)]
        for u, v, z in esquinas_s:
            if z is None or any(abs(u - mu) / ctx.lp * max(ctx.lp, ctx.ll) < cerca_de
                                and abs(v - mv) / ctx.ll * max(ctx.lp, ctx.ll) < cerca_de
                                for mu, mv in marcados):
                continue
            marca(u, v, z, f"{z:.2f}", PRES_ESQUINA,
                  [(14, -34, "der"), (-14, -34, "izq"), (0, -40, "centro"), (14, 8, "der"),
                   (-14, 8, "izq")] + arriba_c, vertical=False)

    # la válvula de la subunidad, al comienzo del portalateral
    gui_mz.simbolo_valvula(p, ctx.pt(0.0, 0.0), 7.0)


def _presentacion_columna(self, p, s, ctx):
    """A la derecha: los diámetros, la barra de colores y el resumen de caudales."""
    # 9. a la derecha: los diámetros, la barra de colores y el resumen
    x = ctx.ancho - ctx.columna
    y = 34.0
    p.setFont(ctx.normal)
    m = p.fontMetrics()
    for t, color, grosor in ctx.tramos:
        pluma = _pluma(color, max(grosor, 4.0))
        if ctx.plano is not None:
            pluma.setCapStyle(ctx.plano)
        p.setPen(pluma)
        p.drawLine(QPointF(x - 8, y + 9), QPointF(x + 18, y + 9))
        p.setPen(PRES_TINTA)
        p.drawText(QRectF(x + 24, y, ctx.columna - 26, 18), L.alineacion("AlignLeft"),
                   tr(_leyenda_tramo(t)))
        y += 24
    # barra de colores vertical
    barra = QRectF(x + 10, max(y + 24, ctx.alto * 0.22), 18, min(ctx.alto * 0.42, ctx.alto - y - 170))
    pasos = 64
    p.setPen(L.sin_pluma())
    for k in range(pasos):
        t = 1.0 - (k + 0.5) / pasos
        p.setBrush(QBrush(color_rampa("viridis", t)))
        p.drawRect(QRectF(barra.left(), barra.top() + barra.height() * k / pasos,
                          barra.width(), barra.height() / pasos + 0.6))
    p.setBrush(QBrush())
    p.setPen(_pluma(PRES_SUAVE, 0.8))
    p.drawRect(barra)
    paso_c = _paso_bonito(ctx.rango_e, 4)
    marca_v = math.ceil(ctx.lo_e / paso_c) * paso_c
    p.setFont(ctx.chica)
    while marca_v <= ctx.hi_e + 1e-9:
        yy = barra.bottom() - barra.height() * (marca_v - ctx.lo_e) / ctx.rango_e
        p.setPen(_pluma(PRES_SUAVE, 0.8))
        p.drawLine(QPointF(barra.right(), yy), QPointF(barra.right() + 4, yy))
        p.setPen(PRES_SUAVE)
        p.drawText(QRectF(barra.right() + 7, yy - 8, 50, 16), L.alineacion("AlignLeft"),
                   tr(_fmt_marca(round(marca_v, 2))))
        marca_v += paso_c
    p.save()
    p.setFont(ctx.normal)
    p.setPen(PRES_TINTA)
    p.translate(barra.right() + 62, barra.center().y())
    p.rotate(-90)
    p.drawText(QRectF(-barra.height() / 2 - 40, -10, barra.height() + 80, 20),
               L.alineacion("AlignCenter"), tr("Presión en el gotero (m)"))
    p.restore()
    # resumen abajo a la derecha
    fq = dp.formato_caudal
    if _caudales_iguales(s):
        q_txt = [tr("q = {fq_l_h_s_qm} L/h en todos").format(fq_l_h_s_qm=fq('L/h', s.qm))]
        if s.autocompensante:
            q_txt.append("(autocompensado)")
    elif s.q_max is not None and s.q_min is not None:
        q_txt = [tr("qmáx {fq_l_h_s_q_max_q} L/h").format(fq_l_h_s_q_max_q=fq('L/h', s.q_max.q)), f"qm {fq('L/h', s.qm)} L/h",
                 tr("qmín {fq_l_h_s_q_min_q} L/h").format(fq_l_h_s_q_min_q=fq('L/h', s.q_min.q))]
    else:
        q_txt = []
    lineas = q_txt
    p.setFont(ctx.normal)
    h = (len(lineas)) * (p.fontMetrics().height() + 2)
    p.setPen(PRES_TINTA)
    p.drawText(QRectF(x - 40, ctx.alto - h - 14, ctx.columna + 32, h),
               L.alineacion("AlignRight") | L.alineacion("AlignBottom"), tr("\n".join(lineas)))
    p.setFont(ctx.base_fuente)


class DialogoDiagrama(QDialog):
    """Las dos gráficas, con la subunidad a elegir (la crítica primero)."""

    def __init__(self, padre, red, subunidades: List, matriz=None):
        super().__init__(padre)
        self.red = red
        #: los datos de la pestaña «Red matriz» (`DatosMatriz`), o None
        self.matriz = matriz
        self.subunidades = dp.criticas_primero(red, subunidades)
        self.setWindowTitle(tr("Diagrama de presiones"))
        self.setMinimumSize(720, 480)
        self.resize(980, 620)
        v = QVBoxLayout(self)
        fila = QHBoxLayout()
        fila.addWidget(QLabel(tr("Subunidad:")))
        self.cmb = QComboBox()
        for i, su in enumerate(self.subunidades):
            c = dp.critico_de(red, su)
            extra = tr("  (mínima {em_presion_minima:.2f} m en {c})").format(em_presion_minima=em.presion_minima(red.nodos[c]), c=c) if c else ""
            self.cmb.addItem(("★ " if i == 0 else "") + getattr(su, "nombre", su.id) + extra, su.id)
        self.cmb.setToolTip(tr("★ la del emisor de menor presión de la red. Las demás, de menor "
                            "a mayor presión mínima."))
        fila.addWidget(self.cmb, 1)
        v.addLayout(fila)
        # una pestaña por gráfica: cada una con toda la altura de la ventana
        self.pestanas = QTabWidget()
        self.lienzo_lat, self.lbl_lat = self._pestana(tr("Lateral crítico"))
        self.lienzo_pl, self.lbl_pl = self._pestana(tr("Portalateral"))
        self.lienzo_su, self.lbl_su = self._pestana(tr("Subunidad"), LienzoSubunidad)
        self._fila_tema()
        self.lienzo_mz, self.lbl_mz = self._pestana(tr("Red matriz"), gui_mz.LienzoMatriz)
        self._fila_turno()
        v.addWidget(self.pestanas, 1)
        nota = QLabel(tr("Sin escala vertical desde cero: el eje de presiones arranca cerca de "
                      "la mínima. El lateral es el del emisor de menor presión de la "
                      "subunidad; el portalateral, el que lo alimenta. En la red matriz, "
                      "las alturas van sobre el agua de la fuente: en el cabezal la ADT. "
                      "Presiones del último cálculo. Copiar datos y Guardar imagen toman la "
                      "pestaña abierta."))
        nota.setWordWrap(True)
        nota.setStyleSheet(estilo.css("secundario"))
        v.addWidget(nota)
        botones = QHBoxLayout()
        b_copiar = QPushButton(tr("Copiar datos"))
        b_copiar.clicked.connect(self.copiar)
        b_png = QPushButton(tr("Guardar imagen…"))
        b_png.clicked.connect(self.guardar_imagen)
        botones.addWidget(b_copiar)
        botones.addWidget(b_png)
        botones.addStretch(1)
        cerrar = QDialogButtonBox(BOTON_CERRAR)
        cerrar.rejected.connect(self.reject)
        botones.addWidget(cerrar)
        v.addLayout(botones)
        self.cmb.currentIndexChanged.connect(self._mostrar)
        self.diagramas = None
        self._mostrar()

    def _fila_tema(self):
        """Arriba del dibujo de la subunidad: el tema (líneas o malla con rampa)."""
        hoja = self.pestanas.widget(2)
        caja = hoja.layout()
        fila = QHBoxLayout()
        fila.addWidget(QLabel(tr("Tema:")))
        self.cmb_tema = QComboBox()
        for clave, nombre in TEMAS:
            self.cmb_tema.addItem(nombre, clave)
        self.cmb_tema.setToolTip(tr("Presentación: la superficie lisa, como en la figura del "
                                 "proyecto. Líneas: como la figura de los textos de riego. Malla: la "
                                 "superficie de presiones pintada con una rampa de colores, "
                                 "de la presión más baja a la más alta."))
        fila.addWidget(self.cmb_tema)
        fila.addStretch(1)
        caja.insertLayout(0, fila)
        guardado = _leer_ajuste("diagrama/tema2", TEMA_PRESENTACION)
        i = self.cmb_tema.findData(guardado)
        if i >= 0:
            self.cmb_tema.setCurrentIndex(i)
        self.lienzo_su.tema = self.cmb_tema.currentData()
        self.cmb_tema.currentIndexChanged.connect(self._al_cambiar_tema)

    def _fila_turno(self):
        """Arriba del dibujo de la red matriz: el turno (el crítico primero)."""
        hoja = self.pestanas.widget(3)
        fila = QHBoxLayout()
        fila.addWidget(QLabel(tr("Turno:")))
        self.cmb_turno = QComboBox()
        for etiqueta, _d in (self.matriz.opciones if self.matriz is not None else ()):
            self.cmb_turno.addItem(etiqueta)
        self.cmb_turno.setToolTip(tr("★ el turno crítico (el que fija la ADT de la bomba)."))
        fila.addWidget(self.cmb_turno, 1)
        fila.addWidget(QLabel(tr("Vista:")))
        self.cmb_vista = QComboBox()
        for clave, nombre in gui_mz.VISTAS:
            self.cmb_vista.addItem(nombre, clave)
        hay_terreno = self.matriz is not None and self.matriz.rejilla is not None
        if not hay_terreno:
            self.cmb_vista.model().item(1).setEnabled(False)
        self.cmb_vista.setToolTip(tr("Plano: el campo como un plano, con el terreno en barras. "
                                  "Terreno 3D: las subunidades sobre el relieve (del MDE o de "
                                  "las cotas de los nudos), suavizado."))
        guardada = _leer_ajuste("diagrama/vista_matriz", gui_mz.PLANO)
        i = self.cmb_vista.findData(guardada)
        if i >= 0 and (hay_terreno or guardada == gui_mz.PLANO):
            self.cmb_vista.setCurrentIndex(i)
        self.lienzo_mz.vista = self.cmb_vista.currentData()
        fila.addWidget(self.cmb_vista)
        fila.addWidget(QLabel(tr("Color:")))
        self.cmb_color = QComboBox()
        for clave, nombre in gui_mz.COLORES:
            self.cmb_color.addItem(nombre, clave)
        self.cmb_color.setEnabled(hay_terreno)
        self.cmb_color.setToolTip(tr("Verde sombreado, o una malla con la rampa de color de la "
                                  "topografía (de la cota más baja a la más alta de las "
                                  "subunidades del turno), en el plano y en 3D."))
        guardado = _leer_ajuste("diagrama/color_matriz", gui_mz.COLOR_VERDE)
        i = self.cmb_color.findData(guardado)
        if i >= 0 and hay_terreno:
            self.cmb_color.setCurrentIndex(i)
        self.lienzo_mz.color = self.cmb_color.currentData()
        fila.addWidget(self.cmb_color)
        fila.addWidget(QLabel(tr("Rótulos:")))
        self.cmb_rotulos = QComboBox()
        for clave, nombre in dm.ROTULOS:
            self.cmb_rotulos.addItem(nombre, clave)
        self.cmb_rotulos.setToolTip(
            tr("Presión: lo que marcaría un manómetro en cada nudo (m c.a.), la misma que la "
            "presión aguas arriba de las válvulas: es el diagrama de presiones. Carga: la "
            "altura de la línea sobre el agua de la fuente. La línea dibujada es la misma; "
            "la presión es lo que queda entre ella y el terreno."))
        i = self.cmb_rotulos.findData(_leer_ajuste("diagrama/rotulos_matriz", dm.ROTULO_PRESION))
        if i >= 0:
            self.cmb_rotulos.setCurrentIndex(i)
        self.lienzo_mz.rotulos = self.cmb_rotulos.currentData()
        fila.addWidget(self.cmb_rotulos)
        hoja.layout().insertLayout(0, fila)
        self.cmb_rotulos.currentIndexChanged.connect(self._al_cambiar_rotulos)
        self.cmb_turno.currentIndexChanged.connect(self._mostrar_matriz)
        self.cmb_vista.currentIndexChanged.connect(self._al_cambiar_vista)
        self.cmb_color.currentIndexChanged.connect(self._al_cambiar_color)
        self._mostrar_matriz()

    def _al_cambiar_color(self, *_a):
        self.lienzo_mz.color = self.cmb_color.currentData()
        _guardar_ajuste("diagrama/color_matriz", self.lienzo_mz.color)
        self.lienzo_mz.update()

    def _al_cambiar_rotulos(self, *_a):
        self.lienzo_mz.rotulos = self.cmb_rotulos.currentData()
        _guardar_ajuste("diagrama/rotulos_matriz", self.lienzo_mz.rotulos)
        self._mostrar_matriz()

    def _al_cambiar_vista(self, *_a):
        self.lienzo_mz.vista = self.cmb_vista.currentData()
        _guardar_ajuste("diagrama/vista_matriz", self.lienzo_mz.vista)
        self.lienzo_mz.update()

    def _matriz_actual(self):
        if self.matriz is None or not self.matriz.opciones:
            return None
        i = max(0, self.cmb_turno.currentIndex())
        return self.matriz.opciones[min(i, len(self.matriz.opciones) - 1)][1]

    def _mostrar_matriz(self, *_a):
        d = self._matriz_actual()
        if d is None:
            self.lienzo_mz.poner(None, [], {}, tr("Red matriz"))
            self.lbl_mz.setText(tr("No hay una red matriz calculada que dibujar."))
            return
        poligonos, curvas = self.matriz.dibujo(d)
        titulo = dm.titulo_diagrama(getattr(self.lienzo_mz, "rotulos", dm.ROTULO_CARGA))
        if d.turno:
            titulo += tr("\nTurno {d_turno}, {d_q_ls_3_6:.1f} m³/h").format(d_turno=d.turno, d_q_ls_3_6=d.q_ls * 3.6)
        self.lienzo_mz.poner(d, poligonos, curvas, titulo, self.matriz.rejilla)
        self.lbl_mz.setText(" ".join([dm.texto(d)] + [n for n in d.notas if n not in dm.texto(d)]))

    def _al_cambiar_tema(self, *_a):
        self.lienzo_su.tema = self.cmb_tema.currentData()
        _guardar_ajuste("diagrama/tema2", self.lienzo_su.tema)
        self.lienzo_su.update()

    def _pestana(self, nombre: str, clase=None):
        hoja = QWidget()
        caja = QVBoxLayout(hoja)
        caja.setContentsMargins(4, 4, 4, 4)
        lienzo = clase(None, parent=hoja) if clase else LienzoDiagrama(None, "", hoja)
        etiqueta = self._etiqueta()
        caja.addWidget(lienzo, 1)
        caja.addWidget(etiqueta)
        self.pestanas.addTab(hoja, nombre)
        return lienzo, etiqueta

    @property
    def visible(self) -> str:
        """dp.LATERAL, dp.PORTALATERAL o SUBUNIDAD, según la pestaña abierta."""
        return (dp.LATERAL, dp.PORTALATERAL, SUBUNIDAD, MATRIZ)[self.pestanas.currentIndex()]

    def _etiqueta(self) -> QLabel:
        e = QLabel()
        e.setWordWrap(True)
        e.setStyleSheet(estilo.css("secundario"))
        return e

    def _mostrar(self, *_a):
        sid = self.cmb.currentData()
        su = next((s for s in self.subunidades if s.id == sid), None)
        self.diagramas = res = dp.calcular(self.red, su, self.subunidades)
        lat, pl = res.lateral, res.portalateral
        t_lat = tr("Lateral crítico")
        if lat is not None and not lat.vacio:
            t_lat += (tr(": entra en {lat_entrada}, {lat_n_salidas} emisores, {tubo_corto_lat} ({lat_emisor})").format(lat_entrada=lat.entrada, lat_n_salidas=lat.n_salidas, tubo_corto_lat=_tubo_corto(lat), lat_emisor=lat.emisor))
        t_pl = tr("Portalateral")
        if pl is not None and not pl.vacio:
            t_pl += (tr(": de {pl_entrada} a {pl_final}, {pl_n_salidas} laterales, {tubo_corto_pl}").format(pl_entrada=pl.entrada, pl_final=pl.final, pl_n_salidas=pl.n_salidas, tubo_corto_pl=_tubo_corto(pl)))
        self.lienzo_lat.poner(lat, t_lat)
        self.lienzo_pl.poner(pl, t_pl)
        self.lbl_lat.setText(res.mensaje or self._texto(lat))
        self.lbl_pl.setText(self._texto(pl))
        sup = res.superficie
        t_su = tr("Subunidad {res_subunidad}").format(res_subunidad=res.subunidad)
        if sup is not None and not sup.vacio:
            t_su += (tr(": {len_sup_laterales} laterales sobre {sup_largo_portalat:.0f} m de portalateral ({sup_emisor})").format(len_sup_laterales=len(sup.laterales), sup_largo_portalat=sup.largo_portalateral, sup_emisor=sup.emisor))
        self.lienzo_su.poner(sup, t_su)
        self.lbl_su.setText(" ".join([dp.texto_superficie(sup)] + (sup.notas if sup else []))
                            .strip())

    @staticmethod
    def _texto(d) -> str:
        if d is None:
            return ""
        texto = dp.resumen_texto(d)
        notas = [n for n in d.notas if n not in texto]
        return " ".join([texto] + notas).strip() if not d.vacio else texto

    def _filas_texto(self, separador="\t", cual: Optional[str] = None) -> str:
        """Los datos de la pestaña abierta (o los de `cual`)."""
        cual = cual or self.visible
        if cual == SUBUNIDAD:
            return self._texto_subunidad(separador)
        if cual == MATRIZ:
            return dm.filas_texto(self._matriz_actual(), separador)
        lineas = []
        for nombre, d in ((tr("Lateral"), self.diagramas.lateral),
                          (tr("Portalateral"), self.diagramas.portalateral)):
            if d is None or d.vacio or d.que != cual:
                continue
            lineas.append(f"{nombre} {d.entrada} a {d.final} ({self.diagramas.subunidad})")
            if d.tuberias:
                lineas.append(d.texto_tuberias())
            lineas.append(separador.join(("nodo", "x (m)", "cota (m)", "P/γ (m)",
                                          f"Q tramo ({d.unidad_q})",
                                          f"q salida ({d.unidad_q})", "n")))
            for fila in d.filas():
                lineas.append(separador.join("" if c is None else str(c) for c in fila))
            lineas.append("")
        return "\n".join(lineas)

    def _texto_subunidad(self, separador="\t") -> str:
        s = self.diagramas.superficie
        if s is None or s.vacio:
            return ""
        lineas = [tr("Subunidad {s_subunidad}: {dp_texto_superfici}").format(s_subunidad=s.subunidad, dp_texto_superfici=dp.texto_superficie(s)),
                  separador.join(("lateral", "u por el portalateral (m)", "lado",
                                  "largo (m)", "P entrada (m)", "P final (m)",
                                  "P mín (m)", "q mín (L/h)", "q máx (L/h)", "tubería"))]
        for lin in s.laterales:
            d = lin.diagrama
            qs = d.caudales or [None]
            lineas.append(separador.join(str(c) for c in (
                d.entrada, round(lin.u, 2), lin.lado, round(d.largo, 2), round(d.p_entrada, 3),
                round(d.p_final, 3), round(d.minimo.presion, 3),
                "" if qs[0] is None else round(min(qs), 3),
                "" if qs[0] is None else round(max(qs), 3),
                " + ".join(t.con_di for t in d.tuberias))))
        return "\n".join(lineas)

    def copiar(self):
        QApplication.clipboard().setText(self._filas_texto())

    def guardar_imagen(self):
        cual = self.visible
        if cual == MATRIZ:
            d = self._matriz_actual()
            if d is None:
                return
            ruta, _ = QFileDialog.getSaveFileName(
                self, tr("Guardar el diagrama"),
                f"linea_de_cargas_matriz{'_T' + d.turno.lstrip('T') if d.turno else ''}.png",
                "PNG (*.png)")
            if ruta:
                imagen_matriz(d, *self.matriz.dibujo(d), ruta, titulo=self.lienzo_mz.titulo,
                              rejilla=self.matriz.rejilla, vista=self.lienzo_mz.vista,
                              color=self.lienzo_mz.color, rotulos=self.lienzo_mz.rotulos)
            return
        ruta, _ = QFileDialog.getSaveFileName(
            self, tr("Guardar el diagrama"),
            f"diagrama_{cual}_{self.diagramas.subunidad}.png", "PNG (*.png)")
        if ruta:
            imagen(self.diagramas, ruta, cual=cual, tema=self.lienzo_su.tema)


def imagen(diagramas, ruta: str, ancho: int = 1400, alto_cada: int = 520,
           cual: Optional[str] = None, tema: str = "presentacion") -> bool:
    """Una gráfica (`cual`: dp.LATERAL, dp.PORTALATERAL o SUBUNIDAD) o, sin
    decir cuál, el lateral y el portalateral uno sobre otro, en un PNG."""
    if diagramas is None:
        return False
    graficas = [(d, t) for d, t, q in ((diagramas.lateral, tr("Lateral crítico"), dp.LATERAL),
                                       (diagramas.portalateral, tr("Portalateral"), dp.PORTALATERAL),
                                       (diagramas.superficie, tr("Subunidad"), SUBUNIDAD))
                if cual == q or cual is None and q != SUBUNIDAD]
    formato = buscar_enum(QImage, "Format_ARGB32") or buscar_enum(QImage, "Format_RGB32")
    img = QImage(ancho, alto_cada * len(graficas), formato)
    img.fill(L.FONDO)
    p = QPainter(img)
    try:
        for i, (d, t) in enumerate(graficas):
            p.save()
            p.translate(0, i * alto_cada)
            if isinstance(d, dp.Superficie):
                LienzoSubunidad.pintar(_SinSuperficie(d, t, tema), p, ancho, alto_cada)
            else:
                LienzoDiagrama.pintar(_Sin(d, t), p, ancho, alto_cada)
            p.restore()
    finally:
        p.end()
    return bool(img.save(ruta))


def imagen_matriz(d, poligonos, curvas, ruta: str, ancho: int = 1800, alto: int = 1150,
                  titulo: str = "", rejilla=None, vista: str = "plano",
                  color: str = "verde", rotulos: str = dm.ROTULO_CARGA) -> bool:
    """La línea de cargas de la red matriz en un PNG (en plano o sobre el
    terreno en 3D), con la presión o la carga en los rótulos."""
    formato = buscar_enum(QImage, "Format_ARGB32") or buscar_enum(QImage, "Format_RGB32")
    img = QImage(ancho, alto, formato)
    img.fill(L.FONDO)
    p = QPainter(img)
    try:
        gui_mz.pintar(p, d, poligonos, curvas, titulo, ancho, alto, rejilla, vista, color,
                      rotulos)
    finally:
        p.end()
    return bool(img.save(ruta))


class _Sin:
    """Lo que `pintar` necesita de un lienzo, sin crear un widget."""

    def __init__(self, d, titulo):
        self.d, self.titulo = d, f"{titulo} ({d.subunidad})" if d is not None else titulo

    _eje = LienzoDiagrama._eje
    _referencias = LienzoDiagrama._referencias
    _linea = LienzoDiagrama._linea
    _tubo = LienzoDiagrama._tubo
    _diametros = LienzoDiagrama._diametros
    _caudales = LienzoDiagrama._caudales


class _SinSuperficie:
    def __init__(self, s, titulo, tema="presentacion"):
        self.s, self.titulo = s, f"{titulo} {s.subunidad}" if s is not None else titulo
        self.tema = tema

    _malla = LienzoSubunidad._malla
    _elegidos = staticmethod(LienzoSubunidad._elegidos)
    _rotulos = LienzoSubunidad._rotulos
    _cambios_diametro = LienzoSubunidad._cambios_diametro
    _curvas_nivel = LienzoSubunidad._curvas_nivel
    _cotas_curvas = LienzoSubunidad._cotas_curvas
    _libre = LienzoSubunidad._libre
    _caja_rotulo = LienzoSubunidad._caja_rotulo
    _leyenda = LienzoSubunidad._leyenda
    _referencia = staticmethod(LienzoSubunidad._referencia)


class DatosMatriz:
    """Lo que la pestaña «Red matriz» dibuja.

    `opciones`: (etiqueta, DiagramaMatriz), el turno crítico primero.
    `poligonos`: (id, nombre, turno, anillo) de las subunidades.
    `curvas`: nivel → polilíneas, en m s. n. m.
    `rejilla`: (xs, ys, z en m s. n. m.) del terreno, para la vista 3D.
    """

    def __init__(self, opciones, poligonos=None, curvas=None, rejilla=None):
        self.opciones = list(opciones or [])
        self.poligonos = list(poligonos or [])
        self.curvas = dict(curvas or {})
        self.rejilla = rejilla

    def dibujo(self, d):
        """(polígonos con su «riega», curvas) para el diagrama `d`."""
        activos = dm.activos_en(d, self.poligonos)
        poligonos = [(nombre or pid, a, anillo)
                     for (pid, nombre, _t, anillo), a in zip(self.poligonos, activos)]
        # solo las subunidades del turno, y las curvas de nivel dentro de ellas;
        # si ninguna se reconoce, todas (en gris) para no dejar el plano vacío
        del_turno = [q for q in poligonos if q[1]]
        if not del_turno:
            return poligonos, self.curvas
        return del_turno, dm.recortar_curvas(self.curvas, [q[2] for q in del_turno])


def dialogo(padre, red, subunidades, matriz=None) -> DialogoDiagrama:
    return DialogoDiagrama(padre, red, subunidades, matriz)
