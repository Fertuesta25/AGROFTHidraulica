"""Gráfico mensual de la demanda: ETo, ETc y necesidad neta.

Dos paneles que comparten el eje de los meses. Arriba, la ETo y la ETc: las dos
en mm/día, así que comparten escala de verdad y la distancia entre ellas es el
Kc. Abajo, lo que de verdad hay que reponer con riego —ETc menos lluvia
efectiva—, con el mes de diseño marcado.

Van en dos paneles y no en uno porque cuentan cosas distintas y porque el mes
que manda es el de abajo. En un clima húmedo el mes de mayor ETc no es el de
mayor necesidad: en Ucayali la ETo sube en septiembre, pero ese mes llueve 200
mm. Con los dos paneles a la vista, esa diferencia se ve en vez de explicarse.
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from qgis.PyQt.QtCore import QPointF, QRectF
from qgis.PyQt.QtGui import QBrush, QFont, QPainter, QPen, QPolygonF
from qgis.PyQt.QtWidgets import QWidget

from . import lienzo as lz
from ..core.i18n import tr

MARGEN_IZQ = 46
MARGEN_DER = 12
MARGEN_SUP = 22
MARGEN_INF = 40
SEPARACION = 30

INICIALES = ("E", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D")


class LienzoEto(QWidget):
    """Barras de ETc con la línea de ETo encima."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.eto: List[Optional[float]] = [None] * 12
        self.etc: List[Optional[float]] = [None] * 12
        self.neta: List[Optional[float]] = [None] * 12
        self.punta: Optional[int] = None
        self.setMinimumSize(360, 300)

    def cargar(self, eto, etc, punta=None, neta=None):
        self.eto = list(eto) + [None] * (12 - len(eto))
        self.etc = list(etc) + [None] * (12 - len(etc))
        self.neta = list(neta or []) + [None] * 12
        self.punta = punta
        self.update()

    # -- geometría ---------------------------------------------------------

    def _techo(self, serie) -> float:
        valores = [v for v in serie if v]
        return max(0.5, max(valores) * 1.20) if valores else 1.0

    def _marcos(self):
        """(marco de arriba, marco de abajo). El de abajo, algo más bajo."""
        ancho = max(20.0, self.width() - MARGEN_IZQ - MARGEN_DER)
        alto = max(40.0, self.height() - MARGEN_SUP - MARGEN_INF - SEPARACION)
        arriba = alto * 0.56
        return (
            QRectF(MARGEN_IZQ, MARGEN_SUP, ancho, arriba),
            QRectF(MARGEN_IZQ, MARGEN_SUP + arriba + SEPARACION, ancho, alto - arriba),
        )

    # -- pintura -----------------------------------------------------------

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(lz.antialias(), True)
        pintor.fillRect(self.rect(), lz.FONDO)
        if not any(v for v in self.etc if v):
            pintor.setPen(QPen(lz.TEXTO))
            pintor.drawText(
                self.rect(), lz.alineacion("AlignCenter"),
                tr("Complete el clima para ver la demanda mensual."),
            )
            pintor.end()
            return

        arriba, abajo = self._marcos()
        ancho_mes = arriba.width() / 12.0

        techo = self._techo(list(self.eto) + list(self.etc))
        self._rejilla(pintor, arriba, techo, tr("Demanda del cultivo (mm/día)"))
        self._barras(pintor, arriba, techo, ancho_mes, self.etc, lz.VERDE,
                     lz.VERDE_SUAVE, marcar=False)
        self._linea_eto(pintor, arriba, techo, ancho_mes)
        self._etiqueta_serie(pintor, arriba, ancho_mes, self.etc, tr("ETc"), lz.VERDE)

        techo_neta = self._techo(self.neta)
        self._rejilla(pintor, abajo, techo_neta, tr("Necesidad neta de riego (mm/día)"))
        self._barras(pintor, abajo, techo_neta, ancho_mes, self.neta, lz.MORADO,
                     lz.MORADO_SUAVE, marcar=True)
        self._meses(pintor, abajo, ancho_mes)
        self._marca_punta(pintor, abajo, techo_neta, ancho_mes)
        pintor.end()

    def _y(self, marco, techo, valor) -> float:
        return marco.bottom() - marco.height() * (valor / techo)

    def _rejilla(self, pintor, marco, techo, titulo):
        pintor.setFont(QFont(self.font().family(), 7))
        for valor in lz.pasos(0.0, techo, 4):
            y = self._y(marco, techo, valor)
            pintor.setPen(QPen(lz.REJILLA, 1))
            pintor.drawLine(QPointF(marco.left(), y), QPointF(marco.right(), y))
            pintor.setPen(QPen(lz.EJE))
            pintor.drawText(
                QRectF(0, y - 8, MARGEN_IZQ - 6, 16),
                lz.alineacion("AlignRight") | lz.alineacion("AlignVCenter"),
                tr(lz.formatear(valor)),
            )
        pintor.setPen(QPen(lz.EJE, 1))
        pintor.drawLine(marco.bottomLeft(), marco.bottomRight())
        pintor.drawLine(marco.topLeft(), marco.bottomLeft())
        pintor.setPen(QPen(lz.TEXTO))
        pintor.drawText(
            QRectF(marco.left(), marco.top() - 16, marco.width(), 14),
            lz.alineacion("AlignLeft"),
            tr(titulo),
        )

    def _barras(self, pintor, marco, techo, ancho_mes, serie, color, suave, marcar):
        hueco = min(6.0, ancho_mes * 0.22)
        for i, valor in enumerate(serie):
            if not valor:
                continue
            x = marco.left() + i * ancho_mes + hueco / 2.0
            y = self._y(marco, techo, valor)
            destacada = marcar and i == self.punta
            pintor.setPen(QPen(color, 2) if destacada else lz.sin_pluma())
            pintor.setBrush(QBrush(color if destacada else suave))
            pintor.drawRect(QRectF(x, y, ancho_mes - hueco, marco.bottom() - y))

    def _linea_eto(self, pintor, marco, techo, ancho_mes):
        linea = QPolygonF()
        for i, valor in enumerate(self.eto):
            if not valor:
                continue
            linea.append(
                QPointF(marco.left() + (i + 0.5) * ancho_mes, self._y(marco, techo, valor))
            )
        if linea.count() < 2:
            return
        pintor.setBrush(QBrush())
        pintor.setPen(QPen(lz.AZUL, 2))
        pintor.drawPolyline(linea)
        pintor.setPen(QPen(lz.AZUL, 1))
        pintor.setBrush(QBrush(lz.FONDO))
        for i in range(linea.count()):
            pintor.drawEllipse(linea.at(i), 2.6, 2.6)
        # rótulo junto al trazo: la identidad no puede depender solo del color
        pintor.setPen(QPen(lz.AZUL))
        pintor.setFont(QFont(self.font().family(), 7))
        ultimo = linea.at(linea.count() - 1)
        pintor.drawText(
            QRectF(ultimo.x() - 34, ultimo.y() - 16, 32, 13),
            lz.alineacion("AlignRight"),
            tr("ETo"),
        )

    def _etiqueta_serie(self, pintor, marco, ancho_mes, serie, texto, color):
        """Rótulo junto a la última barra: la identidad no depende del color."""
        indices = [i for i, v in enumerate(serie) if v]
        if not indices:
            return
        i = indices[-1]
        y = self._y(marco, self._techo(list(self.eto) + list(self.etc)), serie[i])
        pintor.setFont(QFont(self.font().family(), 7))
        pintor.setPen(QPen(color))
        pintor.drawText(
            QRectF(marco.left() + (i + 0.5) * ancho_mes - 40, y + 2, 38, 13),
            lz.alineacion("AlignRight"),
            tr(texto),
        )

    def _meses(self, pintor, marco, ancho_mes):
        pintor.setFont(QFont(self.font().family(), 7))
        for i, inicial in enumerate(INICIALES):
            destacado = i == self.punta
            pintor.setPen(QPen(lz.MORADO if destacado else lz.EJE))
            pintor.drawText(
                QRectF(marco.left() + i * ancho_mes, marco.bottom() + 4, ancho_mes, 14),
                lz.alineacion("AlignHCenter"),
                tr(inicial),
            )

    def _marca_punta(self, pintor, marco, techo, ancho_mes):
        if self.punta is None or not self.neta[self.punta]:
            return
        x = marco.left() + (self.punta + 0.5) * ancho_mes
        y = self._y(marco, techo, self.neta[self.punta])
        texto = tr("mes de diseño · {neta_self_punta:.2f}").format(neta_self_punta=self.neta[self.punta])
        ancho = 130.0
        # el rótulo se pega al borde si el mes punta cae al final del año
        izquierda = min(max(marco.left(), x - ancho / 2.0), marco.right() - ancho)
        pintor.setFont(QFont(self.font().family(), 7))
        pintor.setPen(QPen(lz.MORADO))
        pintor.drawText(
            QRectF(izquierda, max(marco.top() + 1, y - 15), ancho, 13),
            lz.alineacion("AlignHCenter"),
            tr(texto),
        )


def resumen_html(eto: Sequence, etc: Sequence, punta: Optional[int], meses,
                 neta: Optional[Sequence] = None) -> str:
    """Una línea con lo que el gráfico enseña."""
    if punta is None or not etc or etc[punta] is None:
        return tr("Sin datos de clima suficientes.")
    anual = sum(v for v in etc if v) * 30.4
    partes = [
        tr("Mes de diseño <b>{meses_punta}</b>").format(meses_punta=meses[punta]),
        tr("ETo <b>{eto_punta:.2f}</b> mm/día").format(eto_punta=eto[punta]),
        tr("ETc <b>{etc_punta:.2f}</b> mm/día").format(etc_punta=etc[punta]),
    ]
    if neta and neta[punta] is not None:
        partes.append(tr("necesidad neta <b>{neta_punta:.2f}</b> mm/día").format(neta_punta=neta[punta]))
        riego = sum(v for v in neta if v) * 30.4
        partes.append(tr("riego anual <b>{riego:.0f}</b> mm de <b>{anual:.0f}</b> de ETc").format(riego=riego, anual=anual))
    else:
        partes.append(tr("demanda anual <b>{anual:.0f}</b> mm").format(anual=anual))
    return " · ".join(partes)
