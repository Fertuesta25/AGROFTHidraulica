"""La línea de cargas de la red matriz, en perspectiva (pestaña «Red matriz»).

Sobre el plano del campo (subunidades, curvas de nivel y la matriz), una
vertical en cada nudo con la altura sobre el agua de la fuente: en el cabezal
la ADT y luego va bajando. Los datos salen de `core.diagrama_matriz`.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Dict, List, Optional, Sequence, Tuple

from qgis.PyQt.QtCore import QPointF, QRectF, Qt
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from qgis.PyQt.QtWidgets import QWidget

from ..compat import buscar_enum
from ..core import diagrama_matriz as dm
from . import lienzo as L
from ..core.i18n import tr

ROJO = QColor(214, 39, 40)
ROJO_TEXTO = QColor(139, 26, 26)
AZUL_MATRIZ = QColor(31, 78, 156)
GRIS_MATRIZ = QColor(154, 167, 189)
AZUL_SALE = QColor(33, 102, 172)
MORADO = QColor(123, 50, 148)
MORADO_CLARO = QColor(194, 165, 207)
MARRON = QColor(140, 109, 70)
MARRON_TEXTO = QColor(107, 81, 48)
VERDE_RELLENO = QColor(166, 217, 106, 115)
VERDE_BORDE = QColor(77, 143, 42)
VERDE_TEXTO = QColor(47, 93, 23)
GRIS_RELLENO = QColor(232, 232, 232, 95)
GRIS_BORDE = QColor(181, 181, 181)
GRIS_TEXTO = QColor(138, 138, 138)
VALVULA = QColor(178, 24, 43)
AZUL_SUBUNIDAD = QColor(16, 70, 160)

#: vista por omisión: como se mira el campo (grados)
AZIMUT = -70.0
ELEVACION = 30.0
#: la altura máxima, como fracción del lado mayor del campo
ALTO_Z = 0.30
INTERVALO_CURVAS = 1.0
MAESTRA_CADA = 5
#: las dos vistas de la pestaña
PLANO = "plano"
TERRENO_3D = "terreno3d"
VISTAS = ((PLANO, "Plano"), (TERRENO_3D, "Terreno 3D"))
#: el color de las subunidades: verde sombreado, o una malla con la rampa de
#: color de la topografía (de la cota más baja a la más alta)
COLOR_VERDE = "verde"
COLORES = [(COLOR_VERDE, "Verde sombreado")] + [(k, v[0]) for k, v in L.RAMPAS.items()]


def _pluma(color, ancho=1.0, discontinua=False):
    pen = QPen(color)
    pen.setWidthF(ancho)
    if discontinua:
        estilo = buscar_enum(Qt, "DashLine")
        if estilo is not None:
            pen.setStyle(estilo)
    return pen


def simbolo_valvula(p: QPainter, c: QPointF, tam: float = 6.0, color=VALVULA) -> None:
    """Una válvula como en los planos: dos triángulos enfrentados por la punta
    y el vástago con su volante encima."""
    p.setPen(_pluma(QColor(90, 10, 20), 0.9))
    p.setBrush(QBrush(color))
    x, y = c.x(), c.y()
    p.drawPolygon(QPolygonF([QPointF(x - tam, y - tam * 0.7), QPointF(x, y),
                             QPointF(x - tam, y + tam * 0.7)]))
    p.drawPolygon(QPolygonF([QPointF(x + tam, y - tam * 0.7), QPointF(x, y),
                             QPointF(x + tam, y + tam * 0.7)]))
    p.setBrush(QBrush())
    p.setPen(_pluma(QColor(90, 10, 20), 1.2))
    p.drawLine(QPointF(x, y), QPointF(x, y - tam * 1.1))
    p.drawLine(QPointF(x - tam * 0.6, y - tam * 1.1), QPointF(x + tam * 0.6, y - tam * 1.1))


def caja_cota(p: QPainter, c: QPointF, texto: str) -> QRectF:
    """Lo que ocupa el símbolo de cota con su texto (para no pisar rótulos)."""
    m = p.fontMetrics()
    w = max(14.0, m.boundingRect(texto).width() + 4)
    return QRectF(c.x() - 7, c.y() - 10 - m.height(), w + 10, m.height() + 10)


def simbolo_cota(p: QPainter, c: QPointF, texto: str, color=None) -> None:
    """Cota como en los planos: triángulo invertido con la punta en el punto,
    una raya encima y el valor sobre la raya."""
    color = color or QColor(40, 40, 40)
    m = p.fontMetrics()
    base = c.y() - 9
    p.setPen(_pluma(color, 1.0))
    p.setBrush(QBrush(QColor(255, 255, 255)))
    p.drawPolygon(QPolygonF([QPointF(c.x() - 5.5, base), QPointF(c.x() + 5.5, base), c]))
    p.setBrush(QBrush())
    w = max(14.0, m.boundingRect(texto).width() + 4)
    p.drawLine(QPointF(c.x() - 7, base), QPointF(c.x() + 3 + w, base))
    if texto:
        r = QRectF(c.x() + 1, base - m.height() - 1, w, m.height())
        p.fillRect(r, QColor(255, 255, 255, 225))      # que no lo crucen las líneas
        p.setPen(color)
        p.drawText(r, L.alineacion("AlignLeft") | L.alineacion("AlignBottom"), tr(texto))


def numero_valvula(nombre: str) -> str:
    """«S05-V05» → «V05»; sin guion, el nombre tal cual."""
    return nombre.rsplit("-", 1)[-1] if "-" in nombre else nombre


def _ancho_diametro(nominal: str, todos: Sequence[str]) -> float:
    """Más grueso cuanto mayor el diámetro, entre 1.3 y 3.6 px."""
    def valor(n):
        try:
            txt = str(n).replace('"', "").replace("mm", "").strip()
            if " " in txt and "/" in txt:
                ent, frac = txt.split(" ")
                a, b = frac.split("/")
                return float(ent) + float(a) / float(b)
            return float(txt)
        except (ValueError, ZeroDivisionError):
            return 0.0
    vs = sorted({valor(n) for n in todos if valor(n) > 0})
    v = valor(nominal)
    if not vs or v <= 0:
        return 2.0
    k = vs.index(v) if v in vs else 0
    return 1.3 + 2.3 * (k / max(1, len(vs) - 1))


class LienzoMatriz(QWidget):
    """El dibujo: `poner(diagrama, poligonos, curvas, titulo)`."""

    def __init__(self, diagrama=None, parent=None):
        super().__init__(parent)
        self.d: Optional[dm.DiagramaMatriz] = diagrama
        self.poligonos: List[Tuple[str, bool, List[Tuple[float, float]]]] = []
        self.curvas: Dict[float, List[List[Tuple[float, float]]]] = {}
        self.titulo = ""
        self.rejilla = None
        self.vista = PLANO
        self.color = COLOR_VERDE
        self.rotulos = dm.ROTULO_PRESION
        #: el último dibujo (el 3D tarda un par de segundos): se repinta de
        #: aquí mientras no cambien los datos, la vista ni el tamaño
        self._cache = None
        self.setMinimumSize(560, 360)

    def poner(self, diagrama, poligonos=None, curvas=None, titulo="", rejilla=None):
        self.d = diagrama
        self.poligonos = poligonos or []
        self.curvas = curvas or {}
        self.titulo = titulo
        self.rejilla = rejilla
        self.update()

    def paintEvent(self, _evento):
        if not self.isVisible() or self.width() < 2 or self.height() < 2:
            return
        clave = (id(self.d), id(self.poligonos), self.vista, self.color, self.rotulos,
                 self.width(), self.height(),
                 self.titulo, self.devicePixelRatioF())
        if self._cache is None or self._cache[0] != clave:
            r = self.devicePixelRatioF()
            formato = buscar_enum(QImage, "Format_ARGB32_Premultiplied") or buscar_enum(QImage, "Format_ARGB32")
            img = QImage(int(self.width() * r), int(self.height() * r), formato)
            img.setDevicePixelRatio(r)
            img.fill(L.FONDO)
            q = QPainter(img)
            try:
                self.pintar(q, self.width(), self.height())
            finally:
                q.end()
            self._cache = (clave, img)
        pintor = QPainter(self)
        if not pintor.isActive():
            return
        try:
            pintor.drawImage(0, 0, self._cache[1])
        finally:
            pintor.end()

    # ------------------------------------------------------------------
    def pintar(self, p: QPainter, ancho: float, alto: float) -> None:
        pintar(p, self.d, self.poligonos, self.curvas, self.titulo, ancho, alto,
               self.rejilla, self.vista, self.color, self.rotulos)


def rango_cotas(poligonos, cota, n: int = 40) -> Tuple[float, float]:
    """La cota más baja y la más alta del terreno dentro de esas subunidades."""
    valores = []
    for _n, _a, anillo in poligonos:
        x0, x1 = min(x for x, _ in anillo), max(x for x, _ in anillo)
        y0, y1 = min(y for _, y in anillo), max(y for _, y in anillo)
        valores += [cota(x, y) for x, y in anillo]
        for i in range(n + 1):
            for j in range(n + 1):
                x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * j / n
                if dm._dentro(x, y, anillo):
                    valores.append(cota(x, y))
    if not valores:
        return 0.0, 1.0
    return min(valores), max(valores)


def _superficie(p: QPainter, poligonos, alto, pt, paso: float, ca: float, sa: float, cx, cy,
                cota=None, color: str = COLOR_VERDE, rango=None):
    """El terreno de las subunidades, recortado al borde de cada una.

    `alto(x, y)`: a qué altura se dibuja (el relieve, o 0 en el plano).
    `cota(x, y)`: el terreno, para la luz y el color (por omisión, `alto`).
    Verde: celdas finas sombreadas (luz del noroeste). Con una rampa: malla
    de celdas más grandes, con su borde, pintada por la cota (`rango`) y algo
    de sombra para que se lea el relieve."""
    cota = cota or alto
    malla = color != COLOR_VERDE
    luz = (-0.45, 0.45, 0.77)
    norma_l = math.sqrt(sum(c * c for c in luz))
    lo, hi = rango or (0.0, 1.0)
    span = max(hi - lo, 1e-6)

    def brillo(x, y):
        h = paso
        gx = (cota(x + h, y) - cota(x - h, y)) / (2 * h)
        gy = (cota(x, y + h) - cota(x, y - h)) / (2 * h)
        nx, ny, nz = -gx * 3.0, -gy * 3.0, 1.0      # algo de realce solo en la luz
        k = (nx * luz[0] + ny * luz[1] + nz * luz[2]) / (math.sqrt(nx * nx + ny * ny + nz * nz) * norma_l)
        return max(0.0, min(1.0, k))

    borde_malla = QPen(QColor(30, 41, 59, 70))
    borde_malla.setWidthF(0.5)
    orden = sorted(poligonos, key=lambda q: sum((x - cx) * ca + (y - cy) * sa for x, y in q[2]) / len(q[2]))
    for _nombre, _a, anillo in orden:
        borde = densificar_anillo(anillo, paso / 2)
        camino = QPainterPath()
        camino.addPolygon(QPolygonF([pt(x, y, alto(x, y)) for x, y in borde]))
        camino.closeSubpath()
        p.save()
        p.setClipPath(camino)
        x0, x1 = min(x for x, _ in anillo) - paso, max(x for x, _ in anillo) + paso
        y0, y1 = min(y for _, y in anillo) - paso, max(y for _, y in anillo) + paso
        nx_, ny_ = max(1, int((x1 - x0) / paso)), max(1, int((y1 - y0) / paso))
        vx = [x0 + (x1 - x0) * i / nx_ for i in range(nx_ + 1)]
        vy = [y0 + (y1 - y0) * j / ny_ for j in range(ny_ + 1)]
        z = [[alto(x, y) for x in vx] for y in vy]
        c = [[cota(x, y) for x in vx] for y in vy] if malla else None
        b = [[brillo(x, y) for x in vx] for y in vy]
        celdas = []
        for j in range(ny_):
            for i in range(nx_):
                k = (b[j][i] + b[j][i + 1] + b[j + 1][i] + b[j + 1][i + 1]) / 4
                w = ((vx[i] - cx) * ca + (vy[j] - cy) * sa)
                celdas.append((w, i, j, k))
        celdas.sort()
        for _w, i, j, k in celdas:
            if malla:
                zc = (c[j][i] + c[j][i + 1] + c[j + 1][i] + c[j + 1][i + 1]) / 4
                col = L.color_rampa(color, (zc - lo) / span)
                f = 0.72 + 0.28 * k                       # sombra suave del relieve
                col = QColor(int(col.red() * f), int(col.green() * f), int(col.blue() * f))
                p.setPen(borde_malla)
            else:
                col = QColor(int(118 + 100 * k), int(160 + 75 * k), int(78 + 62 * k))
                pluma = QPen(col)
                pluma.setWidthF(0.9)
                p.setPen(pluma)
            p.setBrush(QBrush(col))
            p.drawPolygon(QPolygonF([pt(vx[i], vy[j], z[j][i]), pt(vx[i + 1], vy[j], z[j][i + 1]),
                                     pt(vx[i + 1], vy[j + 1], z[j + 1][i + 1]),
                                     pt(vx[i], vy[j + 1], z[j + 1][i])]))
        p.restore()
    p.setBrush(QBrush())


def densificar_anillo(anillo, paso):
    pts = list(anillo)
    if pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    return dm.densificar(pts, paso)


def _dentro_de(poligonos, x, y, margen: float = 0.0) -> bool:
    """Dentro de alguna subunidad o a menos de `margen` m de su borde."""
    if any(dm._dentro(x, y, anillo) for _n, _a, anillo in poligonos):
        return True
    if margen <= 0:
        return False
    for _n, _a, anillo in poligonos:
        for (x1, y1), (x2, y2) in zip(anillo, list(anillo[1:]) + [anillo[0]]):
            lx, ly = x2 - x1, y2 - y1
            l2 = lx * lx + ly * ly
            t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((x - x1) * lx + (y - y1) * ly) / l2))
            if math.hypot(x - x1 - t * lx, y - y1 - t * ly) < margen:
                return True
    return False


def pintar(p: QPainter, d, poligonos, curvas, titulo: str, ancho: float, alto: float,
           rejilla=None, vista: str = PLANO, color: str = COLOR_VERDE,
           rotulos: str = dm.ROTULO_CARGA) -> None:
    """El diagrama de la matriz. `rotulos`: presión en cada nudo (m c.a.) o
    carga sobre el agua de la fuente; la línea es la misma (la de cargas) y la
    presión es lo que queda entre ella y el terreno."""
    ctx = SimpleNamespace(poligonos=poligonos, curvas=curvas, ancho=ancho, alto=alto,
                          rejilla=rejilla, vista=vista, color=color, rotulos=rotulos)
    p.setRenderHint(L.antialias(), True)
    p.fillRect(QRectF(0, 0, ctx.ancho, ctx.alto), L.FONDO)
    base = QFont(p.font())
    normal = QFont(base)
    normal.setPointSizeF(max(7.5, base.pointSizeF() * 0.95))
    ctx.chica = QFont(base)
    ctx.chica.setPointSizeF(max(6.5, base.pointSizeF() * 0.8))
    ctx.negrita = QFont(normal)
    ctx.negrita.setBold(True)
    p.setFont(ctx.negrita)
    p.setPen(L.TEXTO)
    # el título, en las líneas que traiga (la segunda, el turno), arriba a la izquierda
    lineas_t = [lin for lin in (titulo or "").split("\n") if lin] or [""]
    ctx.m_t = p.fontMetrics()
    alto_t = ctx.m_t.height() * len(lineas_t)
    ctx.caja_titulo = QRectF(8, 4, max(ctx.m_t.boundingRect(lin).width() for lin in lineas_t) + 8, alto_t + 2)
    for k, lin in enumerate(lineas_t):
        if k:
            p.setFont(normal)
        p.drawText(QRectF(8, 4 + k * ctx.m_t.height(), ctx.ancho - 16, ctx.m_t.height()),
                   L.alineacion("AlignLeft"), tr(lin))
    if d is None or d.vacio:
        p.setFont(normal)
        p.setPen(L.TENUE)
        p.drawText(QRectF(8, 30, ctx.ancho - 16, ctx.alto - 40),
                   L.alineacion("AlignCenter") | L.alineacion("TextWordWrap"),
                   tr(" ".join(d.notas) if d is not None and d.notas else tr("Sin datos.")))
        return
    _pintar_encuadre(p, d, ctx)
    _pintar_terreno(p, d, ctx)
    _pintar_curvas_nivel(p, d, ctx)
    _pintar_suelo(p, d, ctx)
    _pintar_cargas(p, d, ctx)
    _pintar_rotulos(p, d, ctx)
    _pintar_composicion(p, d, ctx)
    _pintar_leyenda(p, d, ctx)


def _pintar_encuadre(p, d, ctx):
    """El encuadre: la proyección, la escala y la función que pone un rótulo en caja."""
    # ---- encuadre: el campo (matriz y subunidades) y la altura máxima
    xs = [x for t in d.activos for x, _y in t.puntos]
    ys = [y for t in d.activos for _x, y in t.puntos]
    for _n, _a, anillo in ctx.poligonos:
        xs += [x for x, _y in anillo]
        ys += [y for _x, y in anillo]
    ctx.cx, ctx.cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    lado = max(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    hmax = max(d.h_max, 1.0)
    ctx.relieve = ctx.vista == TERRENO_3D and ctx.rejilla is not None
    ctx.terreno3d = dm.Terreno(ctx.rejilla, d.agua) if ctx.rejilla is not None else None
    if ctx.relieve:
        def suelo(x, y):
            return ctx.terreno3d(x, y)
        ctx.suelo = suelo
    else:
        def suelo(_x, _y):
            return 0.0
        ctx.suelo = suelo
    # malla de colores: hace falta el terreno (en plano también se pinta)
    ctx.rampa = ctx.color          # (`color` se reusa más abajo en la leyenda)
    ctx.malla = ctx.color != COLOR_VERDE and ctx.terreno3d is not None and bool(ctx.poligonos)
    ctx.rango = None
    if ctx.malla:
        lo, hi = rango_cotas(ctx.poligonos, ctx.terreno3d)
        ctx.rango = (lo, hi)
    ctx.paso = lado / 150.0
    zmin = min([0.0] + ([ctx.suelo(x, y) for x, y in zip(xs, ys)] if ctx.relieve else []))
    kz = ALTO_Z * lado / hmax
    az, el = math.radians(AZIMUT), math.radians(ELEVACION)
    ctx.sa, ctx.ca, se, ce = math.sin(az), math.cos(az), math.sin(el), math.cos(el)

    def abstracto(x, y, z=0.0):
        u = -(x - ctx.cx) * ctx.sa + (y - ctx.cy) * ctx.ca
        w = (x - ctx.cx) * ctx.ca + (y - ctx.cy) * ctx.sa
        return u, w * se - z * kz * ce

    esquinas = [abstracto(x, y, z) for x in (min(xs), max(xs)) for y in (min(ys), max(ys))
                for z in (zmin, hmax * 1.08)]
    ax_, ay_ = [c[0] for c in esquinas], [c[1] for c in esquinas]
    # debajo del título queda sitio para la caja de la ADT (dos líneas) sobre la barra
    arriba = ctx.caja_titulo.bottom() + 12 + 2.2 * ctx.m_t.height()
    # abajo, sitio para el número de las válvulas del frente
    marco = QRectF(16, arriba, ctx.ancho - 16 - 12, ctx.alto - arriba - 12 - 1.6 * ctx.m_t.height())
    escala = min(marco.width() / max(1e-9, max(ax_) - min(ax_)),
                 marco.height() / max(1e-9, max(ay_) - min(ay_)))
    ox = marco.left() + (marco.width() - escala * (max(ax_) - min(ax_))) / 2 - escala * min(ax_)
    oy = marco.top() + (marco.height() - escala * (max(ay_) - min(ay_))) / 2 - escala * min(ay_)

    def pt(x, y, z=0.0):
        a, b = abstracto(x, y, z)
        return QPointF(ox + a * escala, oy + b * escala)
    ctx.pt = pt

    ctx.ocupado: List[QRectF] = [ctx.caja_titulo]

    def caja(punto: QPointF, texto: str, borde, fondo=QColor(255, 255, 255, 235),
             color=L.TEXTO, fuente=None, arriba=True):
        p.setFont(fuente or ctx.chica)
        m = p.fontMetrics()
        lineas = texto.split("\n")
        w = max(m.boundingRect(lin).width() for lin in lineas) + 10
        h = m.height() * len(lineas) + 4
        y = punto.y() - h - 4 if arriba else punto.y() + 4
        r = QRectF(punto.x() - w / 2, y, w, h)
        for _k in range(8):
            if not any(r.adjusted(-2, -2, 2, 2).intersects(o) for o in ctx.ocupado):
                break
            r.translate(0, -(h + 3) if arriba else h + 3)
        if abs(r.bottom() - (punto.y() - 4)) > 2 and arriba:
            p.setPen(_pluma(borde, 0.6))
            p.drawLine(punto, QPointF(punto.x(), r.bottom()))
        ctx.ocupado.append(r)
        p.setPen(_pluma(borde, 0.8))
        p.setBrush(QBrush(fondo))
        p.drawRoundedRect(r, 3, 3)
        p.setBrush(QBrush())
        p.setPen(color)
        p.drawText(r, L.alineacion("AlignCenter"), tr(texto))
        return r
    ctx.caja = caja


def _pintar_terreno(p, d, ctx):
    """Las subunidades en plano, o el terreno modelado debajo de ellas."""
    # ---- 1. subunidades: en plano, o el terreno modelado debajo de ellas
    if ctx.relieve or ctx.malla:
        _superficie(p, ctx.poligonos, ctx.suelo, ctx.pt, ctx.paso * (2.5 if ctx.malla else 1.0), ctx.ca, ctx.sa, ctx.cx, ctx.cy,
                    cota=ctx.terreno3d, color=ctx.rampa if ctx.malla else COLOR_VERDE, rango=ctx.rango)
        for nombre, activa, anillo in ctx.poligonos:
            p.setPen(_pluma(VERDE_TEXTO, 0.9))
            p.drawPolyline(QPolygonF([ctx.pt(x, y, ctx.suelo(x, y))
                                      for x, y in densificar_anillo(anillo, ctx.paso / 2)]))
    else:
        for nombre, activa, anillo in ctx.poligonos:
            p.setPen(_pluma(VERDE_BORDE if activa else GRIS_BORDE, 0.9 if activa else 0.5))
            p.setBrush(QBrush(VERDE_RELLENO if activa else GRIS_RELLENO))
            p.drawPolygon(QPolygonF([ctx.pt(x, y) for x, y in anillo]))
        p.setBrush(QBrush())


def _pintar_curvas_nivel(p, d, ctx):
    """Las curvas de nivel con sus cotas giradas, y el nombre de las subunidades."""
    # ---- 2. curvas de nivel: marrones; blancas sobre la malla de colores.
    # Las cotas (solo maestras) van giradas a lo largo de la curva, sin fondo:
    # la curva se corta donde va el número.
    color_curva = QColor(255, 255, 255) if ctx.malla else MARRON
    color_fina = QColor(255, 255, 255, 150) if ctx.malla else QColor(140, 109, 70, 140)
    color_cota = QColor(255, 255, 255) if ctx.malla else MARRON_TEXTO
    f_maestra = QFont(ctx.chica)
    f_maestra.setBold(True)
    p.setFont(f_maestra)
    m_c = p.fontMetrics()
    rotulos_curvas = []          # (centro, ángulo, texto, rectángulo girado)
    puestos: List[QPolygonF] = []
    for nivel, lineas in sorted(ctx.curvas.items()):
        maestra = abs(nivel / (INTERVALO_CURVAS * MAESTRA_CADA) - round(nivel / (INTERVALO_CURVAS * MAESTRA_CADA))) < 1e-6
        if not maestra:
            continue
        txt = f"{nivel:.0f}"
        w = m_c.boundingRect(txt).width() + 6
        h = m_c.height()
        for linea in sorted(lineas, key=len, reverse=True):
            if len(linea) <= 5:
                continue
            k = len(linea) // 2
            a = ctx.pt(*linea[k - 1], ctx.suelo(*linea[k - 1]))
            b = ctx.pt(*linea[k + 1], ctx.suelo(*linea[k + 1]))
            c = ctx.pt(*linea[k], ctx.suelo(*linea[k]))
            ang = math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x()))
            if ang > 90:
                ang -= 180
            elif ang < -90:
                ang += 180
            ca_, sa_ = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            esq = [QPointF(c.x() + dx * ca_ - dy * sa_, c.y() + dx * sa_ + dy * ca_)
                   for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
            caja_g = QPolygonF(esq)
            if any(caja_g.boundingRect().adjusted(-4, -2, 4, 2).intersects(o.boundingRect())
                   for o in puestos):
                continue
            puestos.append(caja_g)
            rotulos_curvas.append((c, ang, txt, caja_g))
    # las curvas, recortadas donde van los números
    p.save()
    hueco = QPainterPath()
    hueco.addRect(QRectF(0, 0, ctx.ancho, ctx.alto))
    for *_r, caja_g in rotulos_curvas:
        quitar = QPainterPath()
        quitar.addPolygon(caja_g)
        quitar.closeSubpath()
        hueco = hueco.subtracted(quitar)
    if rotulos_curvas:
        p.setClipPath(hueco)
    for nivel, lineas in sorted(ctx.curvas.items()):
        maestra = abs(nivel / (INTERVALO_CURVAS * MAESTRA_CADA) - round(nivel / (INTERVALO_CURVAS * MAESTRA_CADA))) < 1e-6
        p.setPen(_pluma(color_curva if maestra else color_fina, 1.2 if maestra else 0.6))
        for linea in lineas:
            if len(linea) < 2:
                continue
            p.drawPolyline(QPolygonF([ctx.pt(x, y, ctx.suelo(x, y)) for x, y in linea]))
    p.restore()
    p.setFont(f_maestra)
    for c, ang, txt, _caja in rotulos_curvas:
        p.save()
        p.translate(c)
        p.rotate(ang)
        p.setPen(color_cota)
        p.drawText(QRectF(-40, -m_c.height() / 2, 80, m_c.height()), L.alineacion("AlignCenter"), tr(txt))
        p.restore()

    # nombres de las subunidades
    for nombre, activa, anillo in ctx.poligonos:
        if not nombre:
            continue
        mx = sum(x for x, _y in anillo) / len(anillo)
        my = sum(y for _x, y in anillo) / len(anillo)
        c = ctx.pt(mx, my, ctx.suelo(mx, my))
        f = QFont(ctx.chica)
        f.setBold(activa)
        p.setFont(f)
        caja_n = QRectF(c.x() - 30, c.y() - 8, 60, 16)
        if activa:
            # un halo blanco fino para que se lea sobre cualquier color
            p.setPen(QColor(255, 255, 255, 200))
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                p.drawText(caja_n.translated(dx, dy), L.alineacion("AlignCenter"), tr(nombre))
        p.setPen(AZUL_SUBUNIDAD if activa else GRIS_TEXTO)
        p.drawText(caja_n, L.alineacion("AlignCenter"), tr(nombre))


def _pintar_suelo(p, d, ctx):
    """La matriz en el suelo y las verticales de terreno y presión."""
    # ---- 3. la matriz en el suelo
    nominales = [t.nominal for t in d.tramos]
    # solo la que lleva agua en el turno
    for activo in (True,):
        for t in d.activos:
            p.setPen(_pluma(AZUL_MATRIZ, _ancho_diametro(t.nominal, nominales)))
            traza = dm.densificar(t.puntos, ctx.paso / 2) if ctx.relieve else t.puntos
            p.drawPolyline(QPolygonF([ctx.pt(x, y, ctx.suelo(x, y)) for x, y in traza]))

    # ---- 4. verticales de terreno y presión
    ctx.grados: Dict[str, int] = {}
    for t in d.activos:
        ctx.grados[t.a] = ctx.grados.get(t.a, 0) + 1
        ctx.grados[t.b] = ctx.grados.get(t.b, 0) + 1
    for nid, n in d.nodos.items():
        if nid not in ctx.grados:
            continue
        if ctx.relieve:
            # la presión, del suelo modelado a la línea
            p.setPen(_pluma(ROJO, 0.9, discontinua=True))
            p.drawLine(ctx.pt(n.x, n.y, ctx.suelo(n.x, n.y)), ctx.pt(n.x, n.y, n.h))
            continue
        p.setPen(_pluma(MARRON, 1.6))
        p.drawLine(ctx.pt(n.x, n.y, 0.0), ctx.pt(n.x, n.y, n.terreno))
        p.setPen(_pluma(ROJO, 0.8, discontinua=True))
        p.drawLine(ctx.pt(n.x, n.y, n.terreno), ctx.pt(n.x, n.y, n.h))


def _pintar_cargas(p, d, ctx):
    """La línea de cargas, las válvulas con su número y las cotas del terreno."""
    # ---- 5. la línea de cargas sobre la traza de cada tramo en servicio
    p.setPen(_pluma(ROJO, 2.6))
    for t in d.activos:
        a, b = d.nodos.get(t.a), d.nodos.get(t.b)
        if a is None or b is None:
            continue
        puntos = list(t.puntos)
        if math.hypot(puntos[0][0] - a.x, puntos[0][1] - a.y) > math.hypot(puntos[-1][0] - a.x, puntos[-1][1] - a.y):
            puntos.reverse()
        largos = [0.0]
        for (x1, y1), (x2, y2) in zip(puntos, puntos[1:]):
            largos.append(largos[-1] + math.hypot(x2 - x1, y2 - y1))
        total = largos[-1] or 1.0
        p.drawPolyline(QPolygonF([ctx.pt(x, y, a.h + (b.h - a.h) * s / total)
                                  for (x, y), s in zip(puntos, largos)]))
    p.setPen(L.sin_pluma())
    p.setBrush(QBrush(ROJO))
    for nid, n in d.nodos.items():
        if nid in ctx.grados:
            p.drawEllipse(ctx.pt(n.x, n.y, n.h), 2.6, 2.6)
    p.setBrush(QBrush())

    # las válvulas en el suelo, con su número debajo
    p.setFont(ctx.negrita)
    for v in d.valvulas:
        n = d.nodos[v.nodo]
        c = ctx.pt(n.x, n.y, ctx.suelo(n.x, n.y))
        simbolo_valvula(p, c)
        txt = numero_valvula(v.nombre)
        w = p.fontMetrics().boundingRect(txt).width() + 6
        r = QRectF(c.x() - w / 2, c.y() + 7, w, p.fontMetrics().height())
        for _k in range(6):      # dos válvulas juntas: una debajo de la otra
            if not any(r.intersects(o) for o in ctx.ocupado):
                break
            r.translate(0, r.height() + 1)
        ctx.ocupado.append(r)
        p.setPen(L.sin_pluma())
        p.setBrush(QBrush(QColor(255, 255, 255, 200)))
        p.drawRect(r)
        p.setBrush(QBrush())
        p.setPen(QColor(90, 10, 20))
        p.drawText(r, L.alineacion("AlignCenter"), tr(txt))

    # cotas del terreno (m s. n. m.) en la matriz fuera de las subunidades
    if ctx.relieve:
        cotas = []
        # la matriz que va por fuera: no la que bordea las subunidades ni las
        # válvulas, que ya tienen su rótulo
        valvs = {v.nodo for v in d.valvulas}
        for nid in ctx.grados:
            n = d.nodos[nid]
            if nid not in valvs and not _dentro_de(ctx.poligonos, n.x, n.y, 15.0):
                cotas.append((n.x, n.y))
        for t in d.activos:
            # a lo largo del tramo, unos cada 120 m (al menos su mitad si pasa de 80 m)
            largo = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(t.puntos, t.puntos[1:]))
            if largo < 80.0:
                continue
            n_div = max(2, int(round(largo / 120.0)))
            for x, y in dm.puntos_a_lo_largo(t.puntos, n_div):
                if not _dentro_de(ctx.poligonos, x, y, 15.0):
                    cotas.append((x, y))
        p.setFont(ctx.chica)
        for x, y in cotas:
            c = ctx.pt(x, y, ctx.suelo(x, y))
            txt = f"{ctx.suelo(x, y) + d.agua:.1f}"
            r = caja_cota(p, c, txt)
            if any(r.adjusted(-2, -2, 2, 2).intersects(o) for o in ctx.ocupado):
                continue
            ctx.ocupado.append(r)
            simbolo_cota(p, c, txt)


def _pintar_rotulos(p, d, ctx):
    """El cabezal y los rótulos de carga en válvulas y esquinas."""
    # ---- 6. el cabezal: la ADT y lo que se queda en el filtrado
    if d.cabezal is not None:
        n = d.nodos[d.cabezal.nodo]
        p.setPen(_pluma(MORADO, 5.0))
        p.drawLine(ctx.pt(n.x, n.y, 0.0), ctx.pt(n.x, n.y, d.cabezal.h_bomba))
        if d.cabezal.h_bomba - d.cabezal.h_sale > 0.05:
            p.setPen(_pluma(MORADO_CLARO, 5.0))
            p.drawLine(ctx.pt(n.x, n.y, d.cabezal.h_sale), ctx.pt(n.x, n.y, d.cabezal.h_bomba))
        txt = dm.rotulo_cabezal(d, ctx.rotulos)
        ctx.caja(ctx.pt(n.x, n.y, d.cabezal.h_bomba), txt, MORADO, color=QColor(63, 22, 81), fuente=ctx.negrita)

    # ---- 7. rótulos: la carga que llega a cada válvula y la de las esquinas
    # de la línea (derivaciones y quiebres), sobre el agua de la fuente
    # Un solo rótulo por sitio: dos válvulas en el mismo nudo, o una válvula y
    # la derivación de al lado con la misma carga, llevan uno.
    nodos_valv = {v.nodo for v in d.valvulas}
    puestos_h: List[Tuple[QPointF, str]] = []

    def ya_esta(punto: QPointF, txt: str) -> bool:
        return any(t == txt and math.hypot(q.x() - punto.x(), q.y() - punto.y()) < 40
                   for q, t in puestos_h)

    for v in sorted(d.valvulas, key=lambda v: -v.h_llega):
        n = d.nodos[v.nodo]
        punto, txt = ctx.pt(n.x, n.y, n.h), f"{dm.valor_rotulo(v, ctx.rotulos):.1f}"
        if ya_esta(punto, txt):
            continue
        puestos_h.append((punto, txt))
        ctx.caja(punto, txt, VALVULA, fondo=QColor(255, 247, 247, 235), color=ROJO_TEXTO,
             fuente=ctx.negrita)
    cab = d.cabezal.nodo if d.cabezal else None
    for nid in esquinas_de(d, ctx.grados):
        if nid in nodos_valv or nid == cab:
            continue
        n = d.nodos[nid]
        punto, txt = ctx.pt(n.x, n.y, n.h), f"{dm.valor_rotulo(n, ctx.rotulos):.1f}"
        if ya_esta(punto, txt):
            continue
        puestos_h.append((punto, txt))
        ctx.caja(punto, txt, ROJO, color=ROJO_TEXTO, fuente=ctx.negrita)


def _pintar_composicion(p, d, ctx):
    """La composición de la ADT, abajo a la izquierda."""
    # ---- 9. composición de la ADT (abajo a la izquierda)
    if d.composicion:
        filas = list(d.composicion)
        if d.adt is not None:
            filas.append((tr("ADT"), d.adt))
        mono = QFont("Consolas")
        pista = buscar_enum(QFont, "Monospace") or buscar_enum(QFont, "TypeWriter")
        if pista is not None:
            mono.setStyleHint(pista)
        mono.setPointSizeF(ctx.chica.pointSizeF())
        p.setFont(mono)
        m = p.fontMetrics()
        ancho_c = max(len(k) for k, _v in filas) + 2
        lineas = [tr("Composición de la ADT")] + [f"{k:<{ancho_c}}{v:6.1f} m" for k, v in filas]
        w = max(m.boundingRect(lin).width() for lin in lineas) + 16
        h = m.height() * len(lineas) + 10
        r = QRectF(8, ctx.alto - h - 8, w, h)
        p.setPen(_pluma(QColor(153, 153, 153), 0.8))
        p.setBrush(QBrush(QColor(251, 251, 251, 240)))
        p.drawRoundedRect(r, 4, 4)
        p.setBrush(QBrush())
        p.setPen(L.TEXTO)
        for k, lin in enumerate(lineas):
            p.drawText(QPointF(r.left() + 8, r.top() + 5 + m.ascent() + k * m.height()), tr(lin))


def _pintar_leyenda(p, d, ctx):
    """La leyenda y, con malla de colores, su rampa de cotas."""
    # ---- 10. leyenda (arriba a la derecha)
    items = [("barra", MORADO, tr("Bomba (carga entregada)")),
             ("linea", ROJO, tr("Línea de cargas") if ctx.rotulos == dm.ROTULO_PRESION
              else tr("Línea de cargas (rótulos: m sobre el agua)")),
             ("linea", MARRON, "Terreno"),
             ("punteada", ROJO, tr("Presión (rótulos, m c.a.)") if ctx.rotulos == dm.ROTULO_PRESION
              else tr("Presión")),
             ("linea", AZUL_MATRIZ, tr("Matriz")),
             ("x", VALVULA, tr("Válvula")),
             ("caja", VERDE_RELLENO, "Subunidad"),
             ("linea", MARRON, tr("Curvas de nivel"))]
    if ctx.relieve:
        items = [i for i in items if i[2] != "Terreno"]
        items[items.index(("caja", VERDE_RELLENO, "Subunidad"))] = (
            "caja", QColor(170, 215, 120), tr("Subunidad (terreno)"))
        items.append(("cota", None, tr("Cota del terreno")))
    if ctx.malla:
        items = [i for i in items if i[0] != "caja"]
    p.setFont(ctx.chica)
    m = p.fontMetrics()
    w = max(m.boundingRect(t).width() for _k, _c, t in items) + 40
    h = m.height() * len(items) + 10
    r = QRectF(ctx.ancho - w - 8, 28, w, h)
    p.setPen(_pluma(QColor(200, 200, 200), 0.8))
    p.setBrush(QBrush(QColor(255, 255, 255, 235)))
    p.drawRoundedRect(r, 4, 4)
    p.setBrush(QBrush())
    for k, (tipo, ctx.color, txt) in enumerate(items):
        yk = r.top() + 5 + k * m.height() + m.height() / 2
        x0 = r.left() + 8
        if tipo == "linea":
            p.setPen(_pluma(ctx.color, 2.2))
            p.drawLine(QPointF(x0, yk), QPointF(x0 + 20, yk))
        elif tipo == "cota":
            simbolo_cota(p, QPointF(x0 + 8, yk + 5), "")
        elif tipo == "punteada":
            p.setPen(_pluma(ctx.color, 1.2, discontinua=True))
            p.drawLine(QPointF(x0, yk), QPointF(x0 + 20, yk))
        elif tipo == "barra":
            p.setPen(_pluma(ctx.color, 4.5))
            p.drawLine(QPointF(x0, yk), QPointF(x0 + 20, yk))
        elif tipo == "x":
            simbolo_valvula(p, QPointF(x0 + 10, yk + 2), 4.5)
        else:
            p.setPen(_pluma(VERDE_BORDE, 0.8))
            p.setBrush(QBrush(ctx.color))
            p.drawRect(QRectF(x0, yk - 5, 20, 10))
            p.setBrush(QBrush())
        p.setPen(L.TEXTO)
        p.drawText(QPointF(x0 + 28, yk + m.ascent() / 2 - 1), tr(txt))

    # la rampa de la malla, con sus cotas (m s. n. m.), bajo la leyenda
    if ctx.malla:
        lo, hi = ctx.rango[0] + d.agua, ctx.rango[1] + d.agua
        alto_b = 150.0
        caja_r = QRectF(r.left(), r.bottom() + 8, r.width(), alto_b + m.height() + 18)
        p.setPen(_pluma(QColor(200, 200, 200), 0.8))
        p.setBrush(QBrush(QColor(255, 255, 255, 235)))
        p.drawRoundedRect(caja_r, 4, 4)
        p.setBrush(QBrush())
        p.setPen(L.TEXTO)
        p.drawText(QRectF(caja_r.left() + 8, caja_r.top() + 4, caja_r.width() - 16, m.height()),
                   L.alineacion("AlignLeft"), tr("Cota (m s. n. m.)"))
        bx, by = caja_r.left() + 12, caja_r.top() + m.height() + 10
        n_b = 60
        for k in range(n_b):
            t = 1.0 - (k + 0.5) / n_b                     # arriba, lo más alto
            p.fillRect(QRectF(bx, by + alto_b * k / n_b, 16, alto_b / n_b + 0.6),
                       L.color_rampa(ctx.rampa, t))
        p.setPen(_pluma(QColor(120, 120, 120), 0.6))
        p.drawRect(QRectF(bx, by, 16, alto_b))
        paso_e = 5.0 if hi - lo > 12 else (2.0 if hi - lo > 5 else 1.0)
        marcas = [lo] + [v for v in
                         [math.ceil(lo / paso_e) * paso_e + paso_e * i for i in range(40)]
                         if lo + 0.3 * paso_e < v < hi - 0.3 * paso_e] + [hi]
        for v in marcas:
            yv = by + alto_b * (1 - (v - lo) / max(hi - lo, 1e-6))
            p.setPen(_pluma(QColor(90, 90, 90), 0.8))
            p.drawLine(QPointF(bx + 16, yv), QPointF(bx + 20, yv))
            p.setPen(L.TEXTO)
            p.drawText(QRectF(bx + 24, yv - m.height() / 2, 80, m.height()),
                       L.alineacion("AlignLeft") | L.alineacion("AlignVCenter"),
                       tr(f"{v:.1f}" if v in (lo, hi) else f"{v:.0f}"))


def esquinas_de(d, grados: Dict[str, int], angulo: float = 25.0) -> List[str]:
    """Los nudos donde la línea de cargas se ve quebrar: las derivaciones (más
    o menos de dos tramos) y los nudos de paso donde la matriz dobla más de
    `angulo` grados."""
    rumbos: Dict[str, List[Tuple[float, float]]] = {}
    for t in d.activos:
        pts = t.puntos
        if len(pts) < 2:
            continue
        for nid in (t.a, t.b):
            n = d.nodos.get(nid)
            if n is None:
                continue
            if math.hypot(pts[0][0] - n.x, pts[0][1] - n.y) <= math.hypot(pts[-1][0] - n.x, pts[-1][1] - n.y):
                cerca, otro = pts[0], pts[1]
            else:
                cerca, otro = pts[-1], pts[-2]
            rumbos.setdefault(nid, []).append((otro[0] - cerca[0], otro[1] - cerca[1]))
    salida = []
    for nid, g in grados.items():
        if g != 2:
            salida.append(nid)
            continue
        (ax, ay), (bx, by) = rumbos.get(nid, [(1, 0), (-1, 0)])[:2]
        la, lb = math.hypot(ax, ay), math.hypot(bx, by)
        if la < 1e-9 or lb < 1e-9:
            continue
        cos = max(-1.0, min(1.0, (ax * bx + ay * by) / (la * lb)))
        # recto: los dos rumbos opuestos (180°)
        if 180.0 - math.degrees(math.acos(cos)) > angulo:
            salida.append(nid)
    return salida
