"""Gráfico de la bomba: altura, rendimiento y NPSH en paneles apilados.

Tres paneles, no un gráfico con dos escalas verticales. Meter la altura en
metros y el rendimiento en por ciento sobre el mismo dibujo, cada uno con su eje,
es la forma más rápida de que dos curvas parezcan cortarse en un punto que no
significa nada: la posición del corte depende de dónde se decidió empezar cada
escala. Con paneles apilados que comparten el eje de caudal, lo que se lee en
vertical es siempre la misma magnitud.

El tercer panel gana algo más: como el NPSH requerido y el disponible se miden
los dos en metros, comparten escala de verdad y el margen contra la cavitación
se ve como la distancia entre las dos líneas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from qgis.PyQt.QtCore import QPointF, QRectF
from qgis.PyQt.QtGui import QBrush, QFont, QPainter, QPen, QPolygonF
from qgis.PyQt.QtWidgets import QWidget

from . import lienzo as lz
from ..core.i18n import tr

MARGEN_IZQ = 54
MARGEN_DER = 14
MARGEN_SUP = 20      # el título de cada panel se pinta encima de su marco
MARGEN_INF = 34
SEPARACION = 26


@dataclass
class Panel:
    """Un panel del gráfico: su título, su rango y cómo se pinta."""

    titulo: str
    lo: float
    hi: float
    peso: float = 1.0
    pintar: Optional[Callable] = None
    marco: QRectF = field(default_factory=QRectF)

    def y(self, valor: float) -> float:
        alto = max(self.hi - self.lo, 1e-9)
        return self.marco.bottom() - self.marco.height() * ((valor - self.lo) / alto)


class LienzoBomba(QWidget):
    """Pinta la curva de una `CurvaBomba` y lo que la acompaña."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.curva = None
        self.velocidad = 1.0
        self.sistema = None           # función Q(m³/s) -> H(m)
        self.punto = None             # (q_m3s, h_m) del punto de funcionamiento
        self.npsh_disponible = None   # metros
        self.setMinimumSize(460, 320)

    def cargar(self, curva, velocidad=1.0, sistema=None, punto=None, npsh_disponible=None):
        self.curva = curva
        self.velocidad = velocidad or 1.0
        self.sistema = sistema
        self.punto = punto
        self.npsh_disponible = npsh_disponible
        self.update()

    # -- geometría ---------------------------------------------------------

    def _q_max(self) -> float:
        if self.curva is None:
            return 0.0
        tope = self.curva.q_max() * self.velocidad
        for serie in (self.curva.rendimientos, self.curva.npshr):
            if serie:
                tope = max(tope, max(q for q, _ in serie) * self.velocidad)
        if self.punto:
            tope = max(tope, self.punto[0] * 1.1)
        return tope

    def _paneles(self) -> List[Panel]:
        c = self.curva
        if c is None or c.vacia:
            return []
        paneles = [Panel(tr("Altura (m)"), 0.0, self._techo_altura(), peso=1.6, pintar=self._altura)]
        if c.rendimientos:
            techo = max(e for _, e in c.rendimientos) * 100.0
            paneles.append(
                Panel(tr("Rendimiento (%)"), 0.0, max(10.0, techo * 1.15), peso=0.9,
                      pintar=self._rendimiento)
            )
        if c.npshr or self.npsh_disponible is not None:
            valores = [v * self.velocidad**2 for _, v in c.npshr] if c.npshr else []
            if self.npsh_disponible is not None:
                valores.append(self.npsh_disponible)
            techo = max(valores) if valores else 1.0
            paneles.append(
                Panel(tr("NPSH (m)"), 0.0, max(1.0, techo * 1.2), peso=0.9, pintar=self._npsh)
            )
        return paneles

    def _techo_altura(self) -> float:
        alturas = [self.curva.h0() * self.velocidad**2]
        if self.sistema is not None:
            q = self._q_max()
            alturas.append(max(self.sistema(0.0), self.sistema(q)))
        if self.punto:
            alturas.append(self.punto[1])
        return max(1.0, max(alturas) * 1.12)

    # -- pintura -----------------------------------------------------------

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(lz.antialias(), True)
        pintor.fillRect(self.rect(), lz.FONDO)
        paneles = self._paneles()
        q_max = self._q_max()
        if not paneles or q_max <= 0:
            pintor.setPen(QPen(lz.TEXTO))
            pintor.drawText(
                self.rect(), lz.alineacion("AlignCenter"),
                tr("Escriba los puntos de la ficha para ver la curva.")
            )
            pintor.end()
            return

        self._repartir(paneles)
        self._q_max_cache = q_max
        for i, panel in enumerate(paneles):
            self._ejes(pintor, panel, q_max, ultimo=(i == len(paneles) - 1))
            if panel.pintar is not None:
                panel.pintar(pintor, panel, q_max)
        pintor.end()

    def _repartir(self, paneles: List[Panel]):
        alto_util = self.height() - MARGEN_SUP - MARGEN_INF - SEPARACION * (len(paneles) - 1)
        alto_util = max(40.0, alto_util)
        total = sum(p.peso for p in paneles) or 1.0
        ancho = max(20.0, self.width() - MARGEN_IZQ - MARGEN_DER)
        y = float(MARGEN_SUP)
        for panel in paneles:
            alto = alto_util * panel.peso / total
            panel.marco = QRectF(MARGEN_IZQ, y, ancho, alto)
            y += alto + SEPARACION

    def _x(self, panel: Panel, q_m3s: float, q_max: float) -> float:
        return panel.marco.left() + panel.marco.width() * (q_m3s / max(q_max, 1e-12))

    def _ejes(self, pintor, panel: Panel, q_max: float, ultimo: bool):
        marco = panel.marco
        pintor.setFont(QFont(self.font().family(), 7))
        for valor in lz.pasos(panel.lo, panel.hi, 5):
            y = panel.y(valor)
            pintor.setPen(QPen(lz.REJILLA, 1))
            pintor.drawLine(QPointF(marco.left(), y), QPointF(marco.right(), y))
            pintor.setPen(QPen(lz.EJE))
            pintor.drawText(
                QRectF(0, y - 8, MARGEN_IZQ - 6, 16),
                lz.alineacion("AlignRight") | lz.alineacion("AlignVCenter"),
                tr(lz.formatear(valor)),
            )
        for q_ls in lz.pasos(0.0, q_max * 1000.0, 6):
            x = self._x(panel, q_ls / 1000.0, q_max)
            pintor.setPen(QPen(lz.REJILLA, 1))
            pintor.drawLine(QPointF(x, marco.top()), QPointF(x, marco.bottom()))
            if ultimo:
                pintor.setPen(QPen(lz.EJE))
                pintor.drawText(
                    QRectF(x - 40, marco.bottom() + 4, 80, 14),
                    lz.alineacion("AlignHCenter"),
                    tr(lz.formatear(q_ls)),
                )
        pintor.setPen(QPen(lz.EJE, 1))
        pintor.drawLine(marco.bottomLeft(), marco.bottomRight())
        pintor.drawLine(marco.topLeft(), marco.bottomLeft())
        pintor.setPen(QPen(lz.TEXTO))
        pintor.setFont(QFont(self.font().family(), 7, QFont.Weight.Bold
                             if hasattr(QFont, "Weight") else 75))
        pintor.drawText(
            QRectF(marco.left() + 4, marco.top() - 14, marco.width(), 14),
            lz.alineacion("AlignLeft"),
            tr(panel.titulo),
        )
        if ultimo:
            pintor.setFont(QFont(self.font().family(), 7))
            pintor.setPen(QPen(lz.EJE))
            pintor.drawText(
                QRectF(marco.left(), marco.bottom() + 18, marco.width(), 14),
                lz.alineacion("AlignHCenter"),
                tr("caudal (L/s)"),
            )

    # -- las tres series ---------------------------------------------------

    def _altura(self, pintor, panel: Panel, q_max: float):
        c = self.curva
        n = 60
        curva = QPolygonF()
        for i in range(n + 1):
            q = q_max * i / n
            curva.append(QPointF(self._x(panel, q, q_max), panel.y(c.carga(q, self.velocidad))))
        pintor.setBrush(QBrush())
        pintor.setPen(QPen(lz.AZUL, 2))
        pintor.drawPolyline(curva)
        self._etiqueta(pintor, panel, curva, "bomba", lz.AZUL)

        # los puntos tal como se tecleó la ficha, encima de la curva ajustada:
        # así se ve de un golpe si alguno se escribió mal
        pintor.setPen(QPen(lz.AZUL, 1))
        pintor.setBrush(QBrush(lz.FONDO))
        for q, h in c.ordenada():
            q_v, h_v = q * self.velocidad, h * self.velocidad**2
            if q_v <= q_max:
                pintor.drawEllipse(QPointF(self._x(panel, q_v, q_max), panel.y(h_v)), 3.2, 3.2)

        if self.sistema is not None:
            sistema = QPolygonF()
            for i in range(n + 1):
                q = q_max * i / n
                sistema.append(QPointF(self._x(panel, q, q_max), panel.y(self.sistema(q))))
            pintor.setBrush(QBrush())
            pintor.setPen(QPen(lz.NARANJA, 2))
            pintor.drawPolyline(sistema)
            self._etiqueta(pintor, panel, sistema, "sistema", lz.NARANJA)

        if self.punto:
            x, y = self._x(panel, self.punto[0], q_max), panel.y(self.punto[1])
            pintor.setPen(QPen(lz.ROJO, 2))
            pintor.setBrush(QBrush(lz.FONDO))
            pintor.drawEllipse(QPointF(x, y), 4.5, 4.5)
            pintor.drawLine(QPointF(x, y), QPointF(x, panel.marco.bottom()))
            pintor.setFont(QFont(self.font().family(), 7))
            pintor.drawText(
                QRectF(x - 60, y - 18, 120, 14),
                lz.alineacion("AlignHCenter"),
                f"{self.punto[0] * 1000:.1f} L/s · {self.punto[1]:.1f} m",
            )

    def _rendimiento(self, pintor, panel: Panel, q_max: float):
        c = self.curva
        pts = sorted(c.rendimientos)
        ventana = c.ventana_bep(velocidad=self.velocidad)
        if ventana is not None:
            x0 = self._x(panel, max(0.0, ventana[0]), q_max)
            x1 = self._x(panel, min(q_max, ventana[1]), q_max)
            pintor.setPen(lz.sin_pluma())
            pintor.setBrush(QBrush(lz.VERDE_SUAVE))
            pintor.drawRect(QRectF(x0, panel.marco.top(), max(1.0, x1 - x0), panel.marco.height()))

        linea = QPolygonF()
        for q, e in pts:
            q_v = q * self.velocidad
            if q_v <= q_max:
                linea.append(QPointF(self._x(panel, q_v, q_max), panel.y(e * 100.0)))
        pintor.setBrush(QBrush())
        pintor.setPen(QPen(lz.VERDE, 2))
        pintor.drawPolyline(linea)
        pintor.setPen(QPen(lz.VERDE, 1))
        pintor.setBrush(QBrush(lz.FONDO))
        for i in range(linea.count()):
            pintor.drawEllipse(linea.at(i), 3.0, 3.0)

        bep = c.bep(self.velocidad)
        if bep is not None and bep[0] <= q_max:
            x, y = self._x(panel, bep[0], q_max), panel.y(bep[1] * 100.0)
            pintor.setPen(QPen(lz.VERDE, 2))
            pintor.setBrush(QBrush(lz.VERDE))
            pintor.drawEllipse(QPointF(x, y), 4.0, 4.0)
            pintor.setFont(QFont(self.font().family(), 7))
            pintor.setPen(QPen(lz.TEXTO))
            pintor.drawText(
                QRectF(x - 70, y - 17, 140, 14),
                lz.alineacion("AlignHCenter"),
                f"BEP {bep[0] * 1000:.1f} L/s · {bep[1] * 100:.0f}%",
            )
        if ventana is not None:
            pintor.setPen(QPen(lz.TENUE))
            pintor.setFont(QFont(self.font().family(), 7))
            pintor.drawText(
                QRectF(panel.marco.left() + 4, panel.marco.bottom() - 15,
                       panel.marco.width() - 8, 13),
                lz.alineacion("AlignLeft"),
                tr("franja verde: 70–120% del caudal del BEP"),
            )

    def _npsh(self, pintor, panel: Panel, q_max: float):
        c = self.curva
        if c.npshr:
            linea = QPolygonF()
            for q, v in sorted(c.npshr):
                q_v = q * self.velocidad
                if q_v <= q_max:
                    linea.append(
                        QPointF(self._x(panel, q_v, q_max), panel.y(v * self.velocidad**2))
                    )
            pintor.setBrush(QBrush())
            pintor.setPen(QPen(lz.MORADO, 2))
            pintor.drawPolyline(linea)
            pintor.setPen(QPen(lz.MORADO, 1))
            pintor.setBrush(QBrush(lz.FONDO))
            for i in range(linea.count()):
                pintor.drawEllipse(linea.at(i), 3.0, 3.0)
            self._etiqueta(pintor, panel, linea, "requerido", lz.MORADO)

        if self.npsh_disponible is not None:
            y = panel.y(self.npsh_disponible)
            pluma = QPen(lz.ROJO if self._cavita() else lz.EJE, 2)
            pluma.setDashPattern([5, 4])
            pintor.setPen(pluma)
            pintor.drawLine(QPointF(panel.marco.left(), y), QPointF(panel.marco.right(), y))
            pintor.setPen(QPen(lz.ROJO if self._cavita() else lz.TEXTO))
            pintor.setFont(QFont(self.font().family(), 7))
            pintor.drawText(
                QRectF(panel.marco.left() + 4, y - 15, panel.marco.width() - 8, 13),
                lz.alineacion("AlignLeft"),
                f"disponible {self.npsh_disponible:.2f} m",
            )

    def _cavita(self) -> bool:
        if self.npsh_disponible is None or self.curva is None or not self.curva.npshr:
            return False
        caudal = self.punto[0] if self.punto else None
        if caudal is None:
            requerido = max(v * self.velocidad**2 for _, v in self.curva.npshr)
        else:
            requerido = self.curva.npsh_requerido(caudal, self.velocidad)
        return requerido > self.npsh_disponible

    # -- etiquetas ---------------------------------------------------------

    def _etiqueta(self, pintor, panel: Panel, linea: QPolygonF, texto: str, color):
        """Nombre de la serie junto a su trazo, para no depender del color.

        La curva del sistema es naranja y no llega a 3:1 de contraste contra el
        fondo blanco: rotularla es obligatorio, no decorativo.
        """
        if linea.count() < 2:
            return
        punto = None
        for i in range(linea.count() - 1, -1, -1):
            p = linea.at(i)
            if panel.marco.contains(p):
                punto = p
                break
        if punto is None:
            return
        pintor.setFont(QFont(self.font().family(), 7))
        pintor.setPen(QPen(color))
        ancho = 62
        x = min(punto.x() + 4, panel.marco.right() - ancho)
        pintor.drawText(
            QRectF(x, punto.y() - 14, ancho, 13), lz.alineacion("AlignLeft"), tr(texto)
        )


def resumen_html(curva, velocidad: float = 1.0, punto=None) -> str:
    """Las cifras de la curva en una línea, para un QLabel."""
    if curva is None or curva.vacia:
        return tr("Sin curva.")
    partes = [
        f"cierre <b>{curva.h0() * velocidad ** 2:.1f} m</b>",
        tr("caudal máximo <b>{curva_q_max_veloci:.1f} L/s</b>").format(curva_q_max_veloci=curva.q_max() * velocidad * 1000),
        f"<b>{len(curva.puntos)}</b> punto(s)",
    ]
    bep = curva.bep(velocidad)
    if bep is not None:
        partes.append(f"BEP <b>{bep[0] * 1000:.1f} L/s</b> al <b>{bep[1] * 100:.0f}%</b>")
    if punto is not None:
        partes.append(
            f"funcionamiento <b>{punto[0] * 1000:.1f} L/s</b> a <b>{punto[1]:.1f} m</b>"
        )
    return " · ".join(partes)


def series_para_tabla(curva) -> List[Tuple[float, float, float, float]]:
    """(Q L/s, H m, η %, NPSHr m) en los caudales de la curva H-Q."""
    filas = []
    for q, h in curva.ordenada():
        filas.append(
            (
                q * 1000.0,
                h,
                curva.rendimiento(q) * 100.0,
                curva.npsh_requerido(q),
            )
        )
    return filas
