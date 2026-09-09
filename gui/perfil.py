"""Dibujo del perfil longitudinal: terreno y línea piezométrica.

Se pinta con QPainter y no con matplotlib a propósito: matplotlib no viene
garantizado con QGIS en Windows y una dependencia que puede faltar convierte un
gráfico en un error de importación. Aquí no hay nada que instalar.

El cálculo de las series está en `core.perfil`; esto solo las lleva a píxeles.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from qgis.PyQt.QtCore import QPointF, QRectF, Qt
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
from qgis.PyQt.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum

BOTON_CERRAR = buscar_enum(QDialogButtonBox, "Close")

FONDO = QColor(255, 255, 255)
REJILLA = QColor(226, 232, 240)
EJE = QColor(100, 116, 139)
TEXTO = QColor(51, 65, 85)
TERRENO = QColor(180, 130, 70)
TERRENO_RELLENO = QColor(214, 175, 122, 90)
PIEZO = QColor(30, 111, 217)
PIEZO_RELLENO = QColor(30, 111, 217, 38)
EMISOR = QColor(31, 157, 85)
ALERTA = QColor(217, 43, 43)
BOMBA = QColor(139, 52, 176)

MARGEN_IZQ = 62
MARGEN_DER = 16
MARGEN_SUP = 18
MARGEN_INF = 42


def _antialias():
    valor = buscar_enum(QPainter, "Antialiasing")
    return valor if valor is not None else 1


def _alineacion(nombre: str):
    valor = buscar_enum(Qt, nombre)
    return valor if valor is not None else 0


class LienzoPerfil(QWidget):
    """Pinta un `core.perfil.Perfil` a escala."""

    def __init__(self, perfil, parent=None):
        super().__init__(parent)
        self.perfil = perfil
        self.setMinimumSize(520, 300)

    # -- transformación ----------------------------------------------------

    def _marco(self) -> QRectF:
        return QRectF(
            MARGEN_IZQ,
            MARGEN_SUP,
            max(10.0, self.width() - MARGEN_IZQ - MARGEN_DER),
            max(10.0, self.height() - MARGEN_SUP - MARGEN_INF),
        )

    def _escalas(self):
        marco = self._marco()
        largo = max(self.perfil.largo, 1e-6)
        z0, z1 = self.perfil.rango_z()
        alto = max(z1 - z0, 1e-6)

        def px(s: float) -> float:
            return marco.left() + marco.width() * (s / largo)

        def py(z: float) -> float:
            return marco.bottom() - marco.height() * ((z - z0) / alto)

        return px, py, (z0, z1), largo

    # -- pintura -----------------------------------------------------------

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(_antialias(), True)
        pintor.fillRect(self.rect(), FONDO)
        if self.perfil.vacio:
            pintor.setPen(QPen(TEXTO))
            pintor.drawText(self.rect(), _alineacion("AlignCenter"), "El perfil está vacío.")
            pintor.end()
            return

        px, py, (z0, z1), largo = self._escalas()
        marco = self._marco()
        self._rejilla(pintor, px, py, z0, z1, largo, marco)
        self._terreno(pintor, px, py, marco)
        self._piezometrica(pintor, px, py, marco)
        self._nodos(pintor, px, py)
        self._bombas(pintor, px, py, marco)
        self._ejes(pintor, marco)
        pintor.end()

    def _rejilla(self, pintor, px, py, z0, z1, largo, marco):
        pintor.setFont(QFont(self.font().family(), 7))
        pintor.setPen(QPen(REJILLA, 1))
        for z in _pasos(z0, z1, 5):
            y = py(z)
            pintor.setPen(QPen(REJILLA, 1))
            pintor.drawLine(QPointF(marco.left(), y), QPointF(marco.right(), y))
            pintor.setPen(QPen(EJE))
            pintor.drawText(
                QRectF(0, y - 8, MARGEN_IZQ - 6, 16),
                _alineacion("AlignRight") | _alineacion("AlignVCenter"),
                f"{z:,.1f}".replace(",", " "),
            )
        for s in _pasos(0.0, largo, 6):
            x = px(s)
            pintor.setPen(QPen(REJILLA, 1))
            pintor.drawLine(QPointF(x, marco.top()), QPointF(x, marco.bottom()))
            pintor.setPen(QPen(EJE))
            pintor.drawText(
                QRectF(x - 40, marco.bottom() + 4, 80, 14),
                _alineacion("AlignHCenter"),
                f"{s:,.0f}".replace(",", " "),
            )

    def _terreno(self, pintor, px, py, marco):
        serie = self.perfil.terreno or [(p.s, p.cota) for p in self.perfil.puntos]
        if len(serie) < 2:
            return
        relleno = QPolygonF([QPointF(px(s), py(z)) for s, z in serie])
        relleno.append(QPointF(px(serie[-1][0]), marco.bottom()))
        relleno.append(QPointF(px(serie[0][0]), marco.bottom()))
        pintor.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else Qt.NoPen)
        pintor.setBrush(QBrush(TERRENO_RELLENO))
        pintor.drawPolygon(relleno)
        pintor.setBrush(QBrush())
        pintor.setPen(QPen(TERRENO, 2))
        pintor.drawPolyline(QPolygonF([QPointF(px(s), py(z)) for s, z in serie]))

    def _piezometrica(self, pintor, px, py, marco):
        puntos = [p for p in self.perfil.puntos if p.piezometrica is not None]
        if len(puntos) < 2:
            return
        linea = QPolygonF([QPointF(px(p.s), py(p.piezometrica)) for p in puntos])
        banda = QPolygonF(list(linea))
        for p in reversed(puntos):
            banda.append(QPointF(px(p.s), py(p.cota)))
        pintor.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else Qt.NoPen)
        pintor.setBrush(QBrush(PIEZO_RELLENO))
        pintor.drawPolygon(banda)
        pintor.setBrush(QBrush())
        pintor.setPen(QPen(PIEZO, 2))
        pintor.drawPolyline(linea)

    def _nodos(self, pintor, px, py):
        minima = self.perfil.presion_minima
        for p in self.perfil.puntos:
            if not p.consumo:
                continue
            pintor.setPen(QPen(EMISOR, 1))
            pintor.setBrush(QBrush(EMISOR))
            pintor.drawEllipse(QPointF(px(p.s), py(p.cota)), 2.6, 2.6)
        if minima is not None and minima.piezometrica is not None:
            x, y = px(minima.s), py(minima.piezometrica)
            pintor.setPen(QPen(ALERTA, 2))
            pintor.setBrush(QBrush())
            pintor.drawEllipse(QPointF(x, y), 5.0, 5.0)
            pintor.drawLine(QPointF(x, y), QPointF(x, py(minima.cota)))
            pintor.setFont(QFont(self.font().family(), 7))
            pintor.drawText(
                QRectF(x - 50, y - 20, 100, 14),
                _alineacion("AlignHCenter"),
                f"mín {minima.presion:.1f} m",
            )

    def _bombas(self, pintor, px, py, marco):
        for t in self.perfil.tramos:
            if not t.es_bomba:
                continue
            x = px(t.s_ini)
            pintor.setPen(QPen(BOMBA, 2))
            pintor.drawLine(QPointF(x, marco.top()), QPointF(x, marco.bottom()))

    def _ejes(self, pintor, marco):
        pintor.setPen(QPen(EJE, 1))
        pintor.drawLine(marco.bottomLeft(), marco.bottomRight())
        pintor.drawLine(marco.topLeft(), marco.bottomLeft())
        pintor.setFont(QFont(self.font().family(), 7))
        pintor.setPen(QPen(TEXTO))
        pintor.drawText(
            QRectF(marco.left(), marco.bottom() + 20, marco.width(), 16),
            _alineacion("AlignHCenter"),
            "distancia desde la fuente (m)   ·   ▬ terreno   ▬ línea piezométrica",
        )


def _pasos(lo: float, hi: float, n: int) -> List[float]:
    """Marcas de eje redondeadas: 1, 2, 5 por década."""
    if hi <= lo:
        return [lo]
    crudo = (hi - lo) / max(1, n)
    magnitud = 10 ** _piso_log10(crudo)
    for factor in (1.0, 2.0, 5.0, 10.0):
        paso = magnitud * factor
        if crudo <= paso:
            break
    inicio = paso * (int(lo / paso) + (1 if lo > 0 else 0))
    salida, valor = [], inicio
    while valor <= hi + 1e-9 and len(salida) < 40:
        salida.append(round(valor, 6))
        valor += paso
    return salida or [lo, hi]


def _piso_log10(valor: float) -> int:
    import math

    if valor <= 0:
        return 0
    return int(math.floor(math.log10(valor)))


class DialogoPerfil(QDialog):
    """Ventana del perfil: el dibujo, las cifras y la salida a CSV."""

    def __init__(self, padre, perfil):
        super().__init__(padre)
        self.perfil = perfil
        self.setWindowTitle(f"Perfil longitudinal — {perfil.titulo}" if perfil.titulo else "Perfil longitudinal")
        self.setMinimumSize(680, 460)

        v = QVBoxLayout(self)
        self.lienzo = LienzoPerfil(perfil, self)
        v.addWidget(self.lienzo, 1)

        cifras = QLabel(resumen_html(perfil))
        cifras.setWordWrap(True)
        v.addWidget(cifras)

        if perfil.avisos:
            aviso = QLabel(" ".join(perfil.avisos))
            aviso.setWordWrap(True)
            aviso.setStyleSheet("color:#b45309")
            v.addWidget(aviso)

        fila = QHBoxLayout()
        b_copiar = QPushButton("Copiar tabla")
        b_copiar.clicked.connect(self.copiar)
        b_csv = QPushButton("Guardar CSV…")
        b_csv.clicked.connect(self.guardar)
        fila.addWidget(b_copiar)
        fila.addWidget(b_csv)
        fila.addStretch(1)
        botones = QDialogButtonBox(BOTON_CERRAR)
        botones.rejected.connect(self.reject)
        botones.accepted.connect(self.accept)
        fila.addWidget(botones)
        v.addLayout(fila)

    def _texto(self, separador: str = "\t") -> str:
        return "\n".join(separador.join(fila) for fila in self.perfil.a_filas())

    def copiar(self):
        QApplication.clipboard().setText(self._texto())

    def guardar(self):
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Guardar el perfil", "perfil.csv", "CSV (*.csv)"
        )
        if not ruta:
            return
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write(self._texto(";"))


def resumen_html(perfil) -> str:
    """Las cifras del perfil en una línea, listas para un QLabel."""
    if perfil.vacio:
        return "Sin datos."
    partes = [
        f"<b>{perfil.largo:.1f} m</b> de recorrido",
        f"desnivel <b>{perfil.desnivel:+.2f} m</b>",
        f"<b>{len(perfil.tramos)}</b> tramo(s)",
    ]
    minima, maxima = perfil.presion_minima, perfil.presion_maxima
    if minima is not None:
        partes.append(
            f"presión mínima <b>{minima.presion:.2f} m</b> en {minima.nodo} "
            f"(km {minima.s / 1000:.3f})"
        )
    if maxima is not None:
        partes.append(f"máxima <b>{maxima.presion:.2f} m</b> en {maxima.nodo}")
    perdida = perfil.perdida_total
    if perdida is not None:
        partes.append(f"caída de carga total <b>{perdida:.2f} m</b>")
    return " · ".join(partes)


def puntos_para_dem(perfil) -> List[Tuple[float, float]]:
    """Abscisas de los nodos, por si hay que remuestrear el terreno."""
    return [(p.s, p.cota) for p in perfil.puntos]


def dialogo(padre, perfil) -> Optional[DialogoPerfil]:
    if perfil is None or perfil.vacio:
        return None
    return DialogoPerfil(padre, perfil)
