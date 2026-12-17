"""Dibujo del perfil longitudinal: terreno y línea piezométrica.

Se pinta con QPainter y no con matplotlib a propósito: matplotlib no viene
garantizado con QGIS en Windows y una dependencia que puede faltar convierte un
gráfico en un error de importación. Aquí no hay nada que instalar.

El cálculo de las series está en `core.perfil`; esto solo las lleva a píxeles.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from qgis.PyQt.QtCore import QPointF, QRectF, Qt
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap, QPolygonF
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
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
from . import estilo
from ..core.i18n import tr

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
ESTATICA = QColor(124, 58, 237)
ARIETE = QColor(220, 38, 38)
ARIETE_RELLENO = QColor(220, 38, 38, 28)
LIMITE_PN = QColor(127, 29, 29)
VENTOSA = QColor(29, 95, 168)
PURGA = QColor(180, 72, 15)
ALIVIO = QColor(185, 28, 28)
#: un color por turno; el crítico va más grueso
TURNOS = (QColor(30, 111, 217), QColor(22, 163, 74), QColor(234, 88, 12),
          QColor(147, 51, 234), QColor(13, 148, 136), QColor(202, 138, 4),
          QColor(190, 24, 93), QColor(71, 85, 105))

#: las capas que se pueden apagar, con su nombre en la casilla
CAPAS = (("turnos", "Turnos"), ("estatica", "Red parada"), ("ariete", "Golpe de ariete"),
         ("pn", "Clase de la tubería"), ("accesorios", "Ventosas y purgas"))


def _pluma(color, ancho=1.0, estilo_linea=None):
    pen = QPen(color, ancho)
    if estilo_linea is not None:
        valor = buscar_enum(Qt, estilo_linea)
        if valor is None:
            valor = getattr(getattr(Qt, "PenStyle", Qt), estilo_linea, None)
        if valor is not None:
            pen.setStyle(valor)
    return pen

MARGEN_IZQ = 74
MARGEN_DER = 16
MARGEN_SUP = 18
MARGEN_INF = 42
#: alto de la franja de tuberías bajo el eje (0.119.0)
ALTO_FRANJA = 15
FRANJA_A = QColor(226, 232, 240)
FRANJA_B = QColor(203, 213, 225)
GUIA = QColor(15, 23, 42)
CHIP = QColor(255, 255, 255, 225)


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
        self.capas = {c for c, _t in CAPAS}
        #: turnos cuya línea no se dibuja (0.118.0): con muchos, se tapaban
        self.turnos_ocultos = set()
        #: abscisa bajo el ratón, para la lectura (None fuera del gráfico)
        self._s_cursor = None
        self.setMinimumSize(520, 300)
        try:
            self.setMouseTracking(True)
        except (AttributeError, RuntimeError):
            pass

    # -- lectura con el ratón (0.119.0) ----------------------------------------

    def _s_de(self, x: float):
        marco = self._marco()
        if marco.width() <= 0 or not (marco.left() <= x <= marco.right()):
            return None
        return self.perfil.largo * (x - marco.left()) / marco.width()

    def mouseMoveEvent(self, evento):
        try:
            pos = evento.position() if hasattr(evento, "position") else evento.pos()
            nuevo = self._s_de(pos.x())
        except (AttributeError, RuntimeError):
            nuevo = None
        if nuevo != self._s_cursor:
            self._s_cursor = nuevo
            self.update()

    def leaveEvent(self, _evento):
        if self._s_cursor is not None:
            self._s_cursor = None
            self.update()

    def _alto_franja(self) -> float:
        return ALTO_FRANJA if self.perfil.franjas() else 0.0

    def poner_perfil(self, perfil):
        self.perfil = perfil
        self.turnos_ocultos &= set(perfil.lineas_turno)
        self.update()

    def mostrar_turno(self, nombre: str, si: bool):
        (self.turnos_ocultos.discard if si else self.turnos_ocultos.add)(nombre)
        self.update()

    def _turnos_visibles(self):
        """[(índice de color, nombre, serie)] de los turnos que se dibujan."""
        return [(i, nombre, serie)
                for i, (nombre, serie) in enumerate(sorted(self.perfil.lineas_turno.items()))
                if nombre not in self.turnos_ocultos]

    def disponibles(self) -> List[Tuple[str, str]]:
        """Las capas que este perfil tiene, para las casillas."""
        p = self.perfil
        tiene = {"turnos": bool(p.lineas_turno), "estatica": bool(p.estatica),
                 "ariete": bool(p.ariete_max), "pn": bool(p.limite_pn),
                 "accesorios": bool(p.accesorios)}
        return [(c, t) for c, t in CAPAS if tiene[c]]

    def mostrar(self, capa: str, si: bool):
        (self.capas.add if si else self.capas.discard)(capa)
        self.update()

    # -- transformación ----------------------------------------------------

    def _marco(self) -> QRectF:
        abajo = MARGEN_INF + self._alto_leyenda() + self._alto_franja()
        return QRectF(
            MARGEN_IZQ,
            MARGEN_SUP,
            max(10.0, self.width() - MARGEN_IZQ - MARGEN_DER),
            max(10.0, self.height() - MARGEN_SUP - abajo),
        )

    def _cajas_leyenda(self):
        """[(pluma, texto, x, fila)] de la leyenda, repartida en filas bajo el
        gráfico: dentro tapaba las líneas de la clase y de los turnos."""
        from qgis.PyQt.QtGui import QFontMetrics

        filas = self._filas_leyenda()
        medidas = QFontMetrics(QFont(self.font().family(), 7))
        ancho = max(100.0, self.width() - MARGEN_IZQ - MARGEN_DER)
        x, fila, salida = 0.0, 0, []
        for pluma, texto in filas:
            if hasattr(medidas, "horizontalAdvance"):
                w = 34 + medidas.horizontalAdvance(texto) + 16
            else:
                w = 34 + 6 * len(texto) + 16
            if x > 0 and x + w > ancho:
                x, fila = 0.0, fila + 1
            salida.append((pluma, texto, x, fila))
            x += w
        return salida

    def _alto_leyenda(self) -> float:
        cajas = self._cajas_leyenda()
        return (max(c[3] for c in cajas) + 1) * 14 + 4 if cajas else 0.0

    def _escalas(self):
        marco = self._marco()
        largo = max(self.perfil.largo, 1e-6)
        z0, z1 = self.perfil.rango_z(capas=self.capas)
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
            pintor.drawText(self.rect(), _alineacion("AlignCenter"), tr("El perfil está vacío."))
            pintor.end()
            return

        px, py, (z0, z1), largo = self._escalas()
        marco = self._marco()
        self._rejilla(pintor, px, py, z0, z1, largo, marco)
        self._terreno(pintor, px, py, marco)
        if "ariete" in self.capas:
            self._ariete(pintor, px, py)
        if "pn" in self.capas:
            self._limite_pn(pintor, px, py)
        if "estatica" in self.capas:
            self._serie(pintor, px, py, self.perfil.estatica, _pluma(ESTATICA, 1.6, "DashLine"))
        if self.perfil.lineas_turno and "turnos" in self.capas:
            self._banda(pintor, px, py)
            self._turnos(pintor, px, py)
        else:
            self._piezometrica(pintor, px, py, marco)
        self._bombas(pintor, px, py, marco)
        self._franjas(pintor, px, marco)
        self._ocupado = []
        self._saltos(pintor, px, py, marco)
        self._nodos(pintor, px, py)
        if "accesorios" in self.capas:
            self._accesorios(pintor, px, py)
        self._ejes(pintor, marco)
        self._leyenda(pintor, marco)
        self._lectura(pintor, px, py, marco)
        pintor.end()

    # -- rótulos que no se pisan -------------------------------------------------

    def _ancho(self, pintor, texto: str) -> float:
        m = pintor.fontMetrics()
        if hasattr(m, "horizontalAdvance"):
            return float(m.horizontalAdvance(texto))
        return 6.0 * len(texto)

    def _rotulo(self, pintor, x: float, y: float, texto: str, color, marco,
                fondo: bool = True, negrita: bool = False) -> None:
        """Escribe `texto` con su esquina inferior izquierda cerca de (x, y),
        corriéndolo hacia arriba hasta que no pise otro rótulo ya puesto."""
        fuente = QFont(self.font().family(), 7)
        fuente.setBold(negrita)
        pintor.setFont(fuente)
        w, h = self._ancho(pintor, texto) + 6, 12.0
        x = max(marco.left() + 2, min(x, marco.right() - w - 2))
        caja = QRectF(x, y - h, w, h)
        for _ in range(8):
            if caja.top() < marco.top() + 1:
                break
            if not any(caja.intersects(o) for o in self._ocupado):
                break
            caja.translate(0, -(h + 1))
        self._ocupado.append(QRectF(caja))
        if fondo:
            pintor.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else getattr(Qt, "NoPen"))
            pintor.setBrush(QBrush(CHIP))
            pintor.drawRoundedRect(caja, 2.0, 2.0)
            pintor.setBrush(QBrush())
        pintor.setPen(QPen(color))
        pintor.drawText(caja, _alineacion("AlignCenter"), tr(texto))

    def _franjas(self, pintor, px, marco):
        """Bajo el eje, qué tubería lleva cada trecho."""
        franjas = self.perfil.franjas()
        if not franjas:
            return
        y = marco.bottom() + 1
        pintor.setFont(QFont(self.font().family(), 6))
        for i, (s0, s1, rotulo) in enumerate(franjas):
            caja = QRectF(px(s0), y, max(1.0, px(s1) - px(s0)), ALTO_FRANJA - 2)
            pintor.setPen(QPen(FONDO, 1))
            pintor.setBrush(QBrush(FRANJA_A if i % 2 == 0 else FRANJA_B))
            pintor.drawRect(caja)
            pintor.setPen(QPen(TEXTO))
            texto = rotulo
            if self._ancho(pintor, texto) + 4 > caja.width():
                # solo el diámetro si no cabe entero
                partes = rotulo.split(" ")
                texto = " ".join(partes[1:2]) if len(partes) > 1 else ""
            if texto and self._ancho(pintor, texto) + 4 <= caja.width():
                pintor.drawText(caja, _alineacion("AlignCenter"), tr(texto))
        pintor.setBrush(QBrush())

    def _saltos(self, pintor, px, py, marco):
        """La presión donde arranca la conducción y lo que quita cada válvula."""
        p = self.perfil
        if not p.con_resultados or (p.lineas_turno and "turnos" in self.capas):
            return
        # presión al arrancar: el primer punto con presión que no es la fuente
        # (pasados la bomba y el cabezal, que no tienen longitud)
        con_presion = [q for q in p.puntos if not q.fuente and q.presion is not None
                       and q.piezometrica is not None]
        en_origen = [q for q in con_presion if q.s <= con_presion[0].s + 1e-6] \
            if con_presion else []
        primero = en_origen[-1] if en_origen else None
        if primero is not None:
            self._rotulo(pintor, px(primero.s) + 6, py(primero.piezometrica) - 4,
                         f"{primero.presion:.1f} m", PIEZO, marco, negrita=True)
        for s_v, rotulo, antes, despues in p.saltos():
            if despues > antes:
                continue                      # la bomba ya va con su raya
            x = px(s_v)
            self._rotulo(pintor, x - 6 - 110, py(0.5 * (antes + despues)) + 6,
                         f"{rotulo}: −{antes - despues:.1f} m", ESTATICA, marco)

    def _lectura(self, pintor, px, py, marco):
        """La guía vertical y los valores bajo el ratón."""
        if self._s_cursor is None:
            return
        d = self.perfil.en(self._s_cursor)
        if d is None:
            return
        x = px(d["s"])
        pintor.setPen(_pluma(GUIA, 1.0, "DashLine"))
        pintor.drawLine(QPointF(x, marco.top()), QPointF(x, marco.bottom()))
        lineas = [f"{d['s']:.0f} m · cota {d['cota']:.1f} m"]
        if d["carga"] is not None:
            lineas.append(tr("carga {d_carga:.1f} m · presión {d_presion:.1f} m").format(d_carga=d['carga'], d_presion=d['presion']))
            pintor.setBrush(QBrush(PIEZO))
            pintor.setPen(QPen(FONDO, 1))
            pintor.drawEllipse(QPointF(x, py(d["carga"])), 3.5, 3.5)
            pintor.setBrush(QBrush())
        if d["rotulo"]:
            extra = d["rotulo"]
            if d["caudal_ls"]:
                extra += f" · {d['caudal_ls']:.1f} L/s"
            if d["velocidad"]:
                extra += f" · {d['velocidad']:.2f} m/s"
            lineas.append(extra)
        pintor.setFont(QFont(self.font().family(), 7))
        ancho = max(self._ancho(pintor, t) for t in lineas) + 12
        alto = 13.0 * len(lineas) + 6
        izq = x + 8 if x + 8 + ancho < marco.right() else x - 8 - ancho
        caja = QRectF(izq, marco.top() + 4, ancho, alto)
        pintor.setPen(QPen(EJE, 1))
        pintor.setBrush(QBrush(QColor(255, 255, 255, 240)))
        pintor.drawRoundedRect(caja, 3.0, 3.0)
        pintor.setBrush(QBrush())
        pintor.setPen(QPen(GUIA))
        for i, t in enumerate(lineas):
            pintor.drawText(QRectF(caja.left() + 6, caja.top() + 3 + 13 * i, ancho - 12, 13),
                            _alineacion("AlignLeft") | _alineacion("AlignVCenter"), tr(t))

    # -- capas del perfil de la conducción ------------------------------------

    def _serie(self, pintor, px, py, serie, pluma):
        if len(serie) < 2:
            return
        pintor.setBrush(QBrush())
        pintor.setPen(pluma)
        pintor.drawPolyline(QPolygonF([QPointF(px(s), py(z)) for s, z in serie]))

    def _banda(self, pintor, px, py):
        """La franja de presión del turno crítico (o del primero)."""
        p = self.perfil
        visibles = self._turnos_visibles()
        if not visibles:
            return
        serie = next((s_ for _i, n_, s_ in visibles if n_ == p.turno_critico), visibles[0][2])
        if len(serie) < 2:
            return
        banda = QPolygonF([QPointF(px(s), py(z)) for s, z in serie])
        for s, z in reversed(self._suelo(serie[0][0], serie[-1][0])):
            banda.append(QPointF(px(s), py(z)))
        pintor.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else getattr(Qt, "NoPen"))
        pintor.setBrush(QBrush(PIEZO_RELLENO))
        pintor.drawPolygon(banda)
        pintor.setBrush(QBrush())

    def _turnos(self, pintor, px, py):
        p = self.perfil
        etiquetas = []
        for i, nombre, serie in self._turnos_visibles():
            critico = nombre == p.turno_critico
            color = TURNOS[i % len(TURNOS)]
            self._serie(pintor, px, py, serie, _pluma(color, 2.6 if critico else 1.3))
            s, z = serie[-1]
            etiquetas.append([px(s) - 30, py(z) - 3, nombre + (" ★" if critico else ""),
                              color, critico])
        # las que terminan en el mismo sitio, una debajo de otra
        etiquetas.sort(key=lambda e: (round(e[0] / 40), e[1]))
        for a, b in zip(etiquetas, etiquetas[1:]):
            if abs(a[0] - b[0]) < 40 and b[1] - a[1] < 11:
                b[1] = a[1] + 11
        for x, y, texto, color, critico in etiquetas:
            fuente = QFont(self.font().family(), 7)
            fuente.setBold(critico)
            pintor.setFont(fuente)
            pintor.setPen(QPen(color))
            pintor.drawText(QPointF(x, y), tr(texto))

    def _ariete(self, pintor, px, py):
        p = self.perfil
        if len(p.ariete_max) < 2:
            return
        banda = QPolygonF([QPointF(px(s), py(z)) for s, z in p.ariete_max])
        for s, z in reversed(p.ariete_min):
            banda.append(QPointF(px(s), py(z)))
        pintor.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else getattr(Qt, "NoPen"))
        pintor.setBrush(QBrush(ARIETE_RELLENO))
        pintor.drawPolygon(banda)
        self._serie(pintor, px, py, p.ariete_max, _pluma(ARIETE, 1.4, "DashLine"))
        self._serie(pintor, px, py, p.ariete_min, _pluma(ARIETE, 1.4, "DashLine"))
        # donde la envolvente baja del terreno hay presión negativa: se marca
        pintor.setPen(QPen(ARIETE, 2))
        for s, z in p.ariete_min:
            if z < _cota(p, s) - 0.05:
                pintor.drawLine(QPointF(px(s), py(z)), QPointF(px(s), py(_cota(p, s))))

    def _limite_pn(self, pintor, px, py):
        pintor.setPen(_pluma(LIMITE_PN, 1.2, "DotLine"))
        for s0, z0, s1, z1 in self.perfil.limite_pn:
            pintor.drawLine(QPointF(px(s0), py(z0)), QPointF(px(s1), py(z1)))

    def _rotulo_cerca(self, pintor, candidatos, texto: str, color, marco) -> bool:
        """Escribe `texto` en el primer sitio libre de `candidatos` [(x, y) de
        su esquina inferior izquierda]. Si ninguno lo está, no lo escribe: un
        rótulo lejos de su símbolo confunde más que uno que falta (0.121.0)."""
        pintor.setFont(QFont(self.font().family(), 7))
        w, h = self._ancho(pintor, texto) + 4, 11.0
        for x, y in candidatos:
            caja = QRectF(x, y - h, w, h)
            if caja.left() < marco.left() + 1 or caja.right() > marco.right() - 1 \
                    or caja.top() < marco.top() + 1:
                continue
            if any(caja.intersects(o) for o in self._ocupado):
                continue
            self._ocupado.append(caja)
            pintor.setPen(QPen(color))
            pintor.drawText(caja, _alineacion("AlignCenter"), tr(texto))
            return True
        return False

    def _accesorios(self, pintor, px, py):
        pintor.setFont(QFont(self.font().family(), 6))
        marco = self._marco()
        # los símbolos de todas las ventosas ocupan su sitio antes de rotular
        # ninguna: así un rótulo no cae sobre el símbolo de la vecina
        for a in self.perfil.accesorios:
            if a.tipo == "ventosa":
                x, y = px(a.s), py(self._z_suelo(a.s))
                self._ocupado.append(QRectF(x - 5.5, y - 19.0, 11.0, 19.0))
        rotulos_ventosa = []
        for a in self.perfil.accesorios:
            x, y = px(a.s), py(self._z_suelo(a.s))
            color = VENTOSA if a.tipo == "ventosa" else PURGA if a.tipo == "purga" else BOMBA
            pintor.setPen(QPen(color, 1))
            pintor.setBrush(QBrush(color))
            if a.tipo == "ventosa":
                # la simbología de la AWWA M51: círculo sobre su vástago, vacío
                # (expulsora), lleno (admisión y expulsión) o a medias (combinada)
                negro = QColor(17, 24, 39)
                r, alto = 4.5, 9.0
                centro = QPointF(x, y - alto - r)
                pintor.setPen(QPen(negro, 1.2))
                pintor.drawLine(QPointF(x, y), QPointF(x, y - alto))
                clase = a.clase or "combinada"
                pintor.setBrush(QBrush(negro if clase == "admision_expulsion" else FONDO))
                pintor.drawEllipse(centro, r, r)
                if clase == "combinada":
                    pintor.setBrush(QBrush(negro))
                    caja = QRectF(centro.x() - r, centro.y() - r, 2 * r, 2 * r)
                    pintor.drawPie(caja, 90 * 16, 180 * 16)       # la mitad izquierda
                pintor.setBrush(QBrush())
                if a.etiqueta:
                    rotulos_ventosa.append((x, y, a.etiqueta))
                continue
            elif a.tipo == "purga":
                # símbolo de válvula (dos triángulos enfrentados) colgando de su
                # vástago bajo la tubería, como en la figura de la AWWA M51
                # en vertical: la válvula va en la bajada de la purga, así que
                # los triángulos se enfrentan de arriba abajo (0.120.2)
                alto, m = 5.0, 4.0
                y1 = y + alto                 # donde acaba el vástago
                yc = y1 + 1.6 * m             # donde se tocan los triángulos
                pintor.setPen(QPen(color, 1.2))
                pintor.drawLine(QPointF(x, y), QPointF(x, y1))
                # como en los esquemas de válvulas: los dos triángulos solo en
                # contorno y el volante a un lado (0.120.3)
                pintor.setPen(QPen(color, 1.3))
                pintor.setBrush(QBrush(FONDO))
                pintor.drawPolygon(QPolygonF([QPointF(x - m, y1), QPointF(x + m, y1),
                                              QPointF(x, yc)]))
                pintor.drawPolygon(QPolygonF([QPointF(x - m, 2 * yc - y1),
                                              QPointF(x + m, 2 * yc - y1), QPointF(x, yc)]))
                pintor.drawLine(QPointF(x, yc), QPointF(x + m + 3, yc))
                pintor.drawLine(QPointF(x + m + 3, yc - 3.5), QPointF(x + m + 3, yc + 3.5))
                pintor.setBrush(QBrush())
                if a.etiqueta:
                    self._rotulo(pintor, x + m + 3, yc + 6, a.etiqueta, color, marco,
                                 fondo=False)
                continue
            elif a.tipo == "alivio":
                # válvula en ángulo con su muelle, sobre la tubería: entra por
                # abajo y descarga hacia la derecha (0.130.0)
                m, alto = 4.0, 5.0
                yc = y - alto - 1.6 * m         # donde se tocan los dos triángulos
                pintor.setPen(QPen(ALIVIO, 1.2))
                pintor.drawLine(QPointF(x, y), QPointF(x, y - alto))
                pintor.setPen(QPen(ALIVIO, 1.3))
                pintor.setBrush(QBrush(ALIVIO))
                pintor.drawPolygon(QPolygonF([QPointF(x - m, y - alto), QPointF(x + m, y - alto),
                                              QPointF(x, yc)]))
                pintor.setBrush(QBrush(FONDO))
                pintor.drawPolygon(QPolygonF([QPointF(x + 1.6 * m, yc - m),
                                              QPointF(x + 1.6 * m, yc + m), QPointF(x, yc)]))
                pintor.setBrush(QBrush())
                muelle = [QPointF(x, yc), QPointF(x, yc - 2.5)]
                for k in range(4):
                    muelle.append(QPointF(x + (2.6 if k % 2 == 0 else -2.6), yc - 4.0 - 2.2 * k))
                muelle.append(QPointF(x, yc - 4.0 - 2.2 * 4))
                pintor.drawPolyline(QPolygonF(muelle))
                self._ocupado.append(QRectF(x - m - 1, yc - 14.0, 2.6 * m + 2, y - yc + 14.0))
                if a.etiqueta:
                    pintor.setFont(QFont(self.font().family(), 7))
                    w = self._ancho(pintor, a.etiqueta) + 4
                    self._rotulo_cerca(pintor, [(x + 1.6 * m + 3, yc - 5), (x - m - 3 - w, yc - 5),
                                                (x - w / 2.0, yc - 26)], a.etiqueta, ALIVIO,
                                       marco)
                    pintor.setFont(QFont(self.font().family(), 6))
                continue
            else:
                forma = QPolygonF([QPointF(x, y - 10), QPointF(x + 5, y - 5),
                                   QPointF(x, y), QPointF(x - 5, y - 5)])
            pintor.drawPolygon(forma)
            pintor.setBrush(QBrush())
            if a.etiqueta:
                # el calderín, encima de todo lo que haya en la salida de la bomba
                self._rotulo(pintor, x + 6, y - (14 if a.tipo == "calderin" else 8),
                             a.etiqueta, color, marco, fondo=a.tipo == "calderin")
        # el DN de cada ventosa: a la derecha de su círculo, a la izquierda o
        # encima; si no hay sitio junto a ella, no se pone (está en la tabla)
        for x, y, texto in rotulos_ventosa:
            pintor.setFont(QFont(self.font().family(), 7))
            w = self._ancho(pintor, texto) + 4
            self._rotulo_cerca(pintor, [(x + 7, y - 9), (x - 7 - w, y - 9),
                                        (x - w / 2.0, y - 20), (x + 7, y - 20),
                                        (x - 7 - w, y - 20)], texto, VENTOSA, marco)
        pintor.setBrush(QBrush())

    def _filas_leyenda(self):
        p = self.perfil
        filas = []
        if p.lineas_turno and "turnos" in self.capas:
            for i, nombre, _serie in self._turnos_visibles():
                critico = nombre == p.turno_critico
                filas.append((QPen(TURNOS[i % len(TURNOS)], 2.6 if critico else 1.3),
                              f"{nombre}" + (tr(" (crítico)") if critico else "")))
        if p.estatica and "estatica" in self.capas:
            filas.append((_pluma(ESTATICA, 1.6, "DashLine"), tr("red parada, bomba en cierre")))
        if p.ariete_max and "ariete" in self.capas:
            filas.append((_pluma(ARIETE, 1.4, "DashLine"), tr("golpe de ariete (máx. y mín.)")))
        if p.limite_pn and "pn" in self.capas:
            filas.append((_pluma(LIMITE_PN, 1.2, "DotLine"), tr("lo que aguanta la clase (PN)")))
        if p.accesorios and "accesorios" in self.capas:
            if any(a.tipo in ("ventosa", "purga") for a in p.accesorios):
                filas.append((QPen(QColor(17, 24, 39), 1.2),
                              tr("ventosa: ○ expulsora · ● admisión y expulsión · ◐ combinada "
                              "(DN) · ⧗ purga")))
            if any(a.tipo == "alivio" for a in p.accesorios):
                filas.append((QPen(ALIVIO, 1.6), tr("válvula de alivio, con su tarado")))
        if not filas:
            return []
        primero = [(QPen(TERRENO, 2), "terreno")]
        if not (p.lineas_turno and "turnos" in self.capas) and p.con_resultados:
            primero.append((QPen(PIEZO, 2), tr("línea piezométrica")))
        return primero + filas

    def _leyenda(self, pintor, marco):
        cajas = self._cajas_leyenda()
        if not cajas:
            return
        pintor.setFont(QFont(self.font().family(), 7))
        y0 = marco.bottom() + 36 + self._alto_franja()
        for pluma, texto, x, fila in cajas:
            x = marco.left() + x
            y = y0 + 14 * fila
            pintor.setPen(pluma)
            pintor.drawLine(QPointF(x, y), QPointF(x + 26, y))
            pintor.setPen(QPen(TEXTO))
            pintor.drawText(QPointF(x + 32, y + 3), tr(texto))


    def _rejilla(self, pintor, px, py, z0, z1, largo, marco):
        pintor.setFont(QFont(self.font().family(), 7))
        pintor.setPen(QPen(REJILLA, 1))
        for z in _pasos(z0, z1, 9):
            y = py(z)
            pintor.setPen(QPen(REJILLA, 1))
            pintor.drawLine(QPointF(marco.left(), y), QPointF(marco.right(), y))
            pintor.setPen(QPen(EJE))
            pintor.drawText(
                QRectF(0, y - 8, MARGEN_IZQ - 6, 16),
                _alineacion("AlignRight") | _alineacion("AlignVCenter"),
                tr(f"{z:,.1f}".replace(",", " ")),
            )
        for s in _pasos(0.0, largo, 6):
            x = px(s)
            pintor.setPen(QPen(REJILLA, 1))
            pintor.drawLine(QPointF(x, marco.top()), QPointF(x, marco.bottom()))
            pintor.setPen(QPen(EJE))
            pintor.drawText(
                QRectF(x - 40, marco.bottom() + 4 + self._alto_franja(), 80, 14),
                _alineacion("AlignHCenter"),
                tr(f"{s:,.0f}".replace(",", " ")),
            )

    def _suelo(self, s0: float, s1: float):
        """El borde de abajo de la franja de presión entre s0 y s1: el mismo
        terreno que se dibuja (el del MDE si lo hay), no la recta entre nodos,
        para que el sombreado asiente sobre la línea del terreno (0.119.1)."""
        serie = self.perfil.terreno or [(p.s, p.cota) for p in self.perfil.puntos]
        if len(serie) < 2 or s1 <= s0:
            return [(s0, _cota(self.perfil, s0)), (s1, _cota(self.perfil, s1))]

        def en(s):
            if s <= serie[0][0]:
                return serie[0][1]
            for (a, za), (b, zb) in zip(serie, serie[1:]):
                if a <= s <= b:
                    return za if b == a else za + (zb - za) * (s - a) / (b - a)
            return serie[-1][1]

        return ([(s0, en(s0))] + [(s, z) for s, z in serie if s0 < s < s1] + [(s1, en(s1))])

    def _z_suelo(self, s: float) -> float:
        """Cota del terreno dibujado en `s`: donde se apoyan los símbolos."""
        return self._suelo(max(0.0, s - 1e-3), s + 1e-3)[0][1]

    def _terreno(self, pintor, px, py, marco):
        serie = self.perfil.terreno or [(p.s, p.cota) for p in self.perfil.puntos]
        if len(serie) < 2:
            return
        relleno = QPolygonF([QPointF(px(s), py(z)) for s, z in serie])
        relleno.append(QPointF(px(serie[-1][0]), marco.bottom()))
        relleno.append(QPointF(px(serie[0][0]), marco.bottom()))
        pintor.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else getattr(Qt, "NoPen"))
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
        for s_t, z_t in reversed(self._suelo(puntos[0].s, puntos[-1].s)):
            banda.append(QPointF(px(s_t), py(z_t)))
        pintor.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else getattr(Qt, "NoPen"))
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
            pintor.drawEllipse(QPointF(px(p.s), py(self._z_suelo(p.s))), 2.6, 2.6)
        if minima is not None and minima.piezometrica is not None:
            x, y = px(minima.s), py(minima.piezometrica)
            pintor.setPen(QPen(ALERTA, 2))
            pintor.setBrush(QBrush())
            pintor.drawEllipse(QPointF(x, y), 5.0, 5.0)
            pintor.drawLine(QPointF(x, y), QPointF(x, py(self._z_suelo(minima.s))))
            texto = tr("mín {minima_presion:.1f} m").format(minima_presion=minima.presion)
            marco = self._marco()
            pintor.setFont(QFont(self.font().family(), 7))
            # debajo de la línea y hacia dentro: arriba suele pasar la de red parada
            izq = x - 10 - self._ancho(pintor, texto) - 6
            if izq < marco.left() + 2:
                izq = x + 10
            self._ocupado.append(QRectF(x - 6, y - 6, 12, 12))
            self._rotulo(pintor, izq, y + 20, texto, ALERTA, marco, negrita=True)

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
            QRectF(marco.left(), marco.bottom() + 20 + self._alto_franja(), marco.width(), 16),
            _alineacion("AlignHCenter"),
            tr("distancia desde la fuente (m)"),
        )
        # el título del eje vertical, girado
        pintor.save()
        pintor.translate(11, marco.center().y())
        pintor.rotate(-90)
        pintor.drawText(QRectF(-marco.height() / 2, -8, marco.height(), 16),
                        _alineacion("AlignHCenter"), tr("cota y carga (m s.n.m.)"))
        pintor.restore()


def _cota(perfil, s: float) -> float:
    from ..core.perfil import _cota_en

    return _cota_en(perfil, s)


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
    """Ventana del perfil: el dibujo, las cifras y la salida a CSV.

    Con `opciones` = [(etiqueta, perfil)] lleva un desplegable para pasar de
    uno a otro: el perfil de la conducción trae uno por turno (cada turno lleva
    el agua por su camino) y el de todos los turnos sobre la ruta crítica, en
    el que cada turno se enciende y se apaga con su casilla (0.118.0).
    """

    def __init__(self, padre, perfil, opciones=None, inicial: int = 0):
        super().__init__(padre)
        self.setMinimumSize(680, 460)
        self.opciones = list(opciones) if opciones else [("", perfil)]
        self.perfil = self.opciones[max(0, min(inicial, len(self.opciones) - 1))][1]

        v = QVBoxLayout(self)
        self.cmb_perfil = None
        if len(self.opciones) > 1:
            fila_turno = QHBoxLayout()
            fila_turno.addWidget(QLabel(tr("Perfil de:")))
            self.cmb_perfil = QComboBox()
            for etiqueta, _p in self.opciones:
                self.cmb_perfil.addItem(etiqueta)
            self.cmb_perfil.setCurrentIndex(max(0, min(inicial, len(self.opciones) - 1)))
            self.cmb_perfil.setToolTip(
                tr("Cada turno lleva el agua por su camino: elija uno para ver solo su línea "
                "piezométrica, de la fuente a su emisor más exigente. «Todos los turnos» los "
                "pone juntos sobre la ruta del turno crítico."))
            self.cmb_perfil.currentIndexChanged.connect(self._al_elegir)
            fila_turno.addWidget(self.cmb_perfil, 1)
            v.addLayout(fila_turno)

        self.lienzo = LienzoPerfil(self.perfil, self)
        v.addWidget(self.lienzo, 1)

        self.lbl_cifras = QLabel()
        self.lbl_cifras.setWordWrap(True)
        v.addWidget(self.lbl_cifras)

        self.fila_capas = QHBoxLayout()
        self.casillas = {}
        self.casillas_turno = {}
        v.addLayout(self.fila_capas)

        self.lbl_aviso = QLabel()
        self.lbl_aviso.setWordWrap(True)
        self.lbl_aviso.setStyleSheet(estilo.css("aviso"))
        v.addWidget(self.lbl_aviso)

        fila = QHBoxLayout()
        b_copiar = QPushButton(tr("Copiar tabla"))
        b_copiar.clicked.connect(self.copiar)
        b_csv = QPushButton(tr("Guardar CSV…"))
        b_csv.clicked.connect(self.guardar)
        b_png = QPushButton(tr("Guardar imagen…"))
        b_png.setToolTip(tr("El perfil tal como se ve, con las capas y el turno elegidos, en un "
                         "PNG al doble de resolución, para un informe o una diapositiva."))
        b_png.clicked.connect(self.guardar_imagen)
        fila.addWidget(b_copiar)
        fila.addWidget(b_csv)
        fila.addWidget(b_png)
        fila.addStretch(1)
        botones = QDialogButtonBox(BOTON_CERRAR)
        botones.rejected.connect(self.reject)
        botones.accepted.connect(self.accept)
        fila.addWidget(botones)
        v.addLayout(fila)
        self._mostrar(self.perfil)

    # -- cambiar de perfil -----------------------------------------------------

    def _al_elegir(self, indice: int):
        if 0 <= indice < len(self.opciones):
            self._mostrar(self.opciones[indice][1])

    def poner_opciones(self, opciones, inicial: int = 0):
        """Cambia los perfiles (tras recalcular) y conserva el elegido si sigue."""
        opciones = list(opciones or [])
        if not opciones:
            return
        elegido = self.cmb_perfil.currentText() if self.cmb_perfil is not None else ""
        nombre = elegido.replace("★ ", "").split(" ")[0] if elegido else ""
        self.opciones = opciones
        indice = max(0, min(inicial, len(opciones) - 1))
        for i, (etiqueta, _p) in enumerate(opciones):
            if nombre and etiqueta.replace("★ ", "").split(" ")[0] == nombre:
                indice = i
                break
        if self.cmb_perfil is not None:
            self.cmb_perfil.blockSignals(True)
            self.cmb_perfil.clear()
            for etiqueta, _p in opciones:
                self.cmb_perfil.addItem(etiqueta)
            self.cmb_perfil.setCurrentIndex(indice)
            self.cmb_perfil.blockSignals(False)
        self._mostrar(opciones[indice][1])

    def _vaciar_capas(self):
        while self.fila_capas.count():
            item = self.fila_capas.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.casillas, self.casillas_turno = {}, {}

    def _mostrar(self, perfil):
        self.perfil = perfil
        self.setWindowTitle(tr("Perfil longitudinal — {perfil_titulo}").format(perfil_titulo=perfil.titulo) if perfil.titulo
                            else tr("Perfil longitudinal"))
        apagadas = {k for k, c in self.casillas.items() if not c.isChecked()}
        ocultos = {k for k, c in self.casillas_turno.items() if not c.isChecked()}
        self.lienzo.poner_perfil(perfil)
        self.lbl_cifras.setText(resumen_html(perfil))
        self._vaciar_capas()
        capas = self.lienzo.disponibles()
        if capas:
            self.fila_capas.addWidget(QLabel(tr("Ver:")))
            for clave, texto in capas:
                c = QCheckBox(texto)
                c.setChecked(clave not in apagadas)
                self.lienzo.mostrar(clave, clave not in apagadas)
                c.toggled.connect(lambda si, k=clave: self.lienzo.mostrar(k, si))
                self.fila_capas.addWidget(c)
                self.casillas[clave] = c
        turnos = sorted(perfil.lineas_turno)
        if len(turnos) > 1:
            self.fila_capas.addWidget(QLabel(tr("  Turnos:")))
            for i, nombre in enumerate(turnos):
                c = QCheckBox(nombre + (" ★" if nombre == perfil.turno_critico else ""))
                c.setChecked(nombre not in ocultos)
                color = TURNOS[i % len(TURNOS)].name()
                c.setStyleSheet(f"QCheckBox {{ color: {color}; font-weight: bold; }}")
                c.setToolTip(tr("Enciende o apaga la línea piezométrica de este turno."))
                self.lienzo.mostrar_turno(nombre, nombre not in ocultos)
                c.toggled.connect(lambda si, k=nombre: self.lienzo.mostrar_turno(k, si))
                self.fila_capas.addWidget(c)
                self.casillas_turno[nombre] = c
        self.fila_capas.addStretch(1)
        self.lbl_aviso.setText(" ".join(perfil.avisos))
        self.lbl_aviso.setVisible(bool(perfil.avisos))

    def _texto(self, separador: str = "\t") -> str:
        return "\n".join(separador.join(fila) for fila in self.perfil.a_filas())

    def copiar(self):
        QApplication.clipboard().setText(self._texto())

    def imagen(self, ruta: str, escala: float = 2.0) -> bool:
        """El dibujo, como se ve ahora, a un PNG `escala` veces más fino."""
        try:
            ancho, alto = max(10, self.lienzo.width()), max(10, self.lienzo.height())
            imagen = QPixmap(int(ancho * escala), int(alto * escala))
            imagen.setDevicePixelRatio(escala)
            imagen.fill(FONDO)
            cursor, self.lienzo._s_cursor = self.lienzo._s_cursor, None
            try:
                self.lienzo.render(imagen)
            finally:
                self.lienzo._s_cursor = cursor
            return bool(imagen.save(ruta, "PNG"))
        except (AttributeError, RuntimeError, TypeError):
            return False

    def guardar_imagen(self):
        nombre = "perfil"
        if self.cmb_perfil is not None and self.cmb_perfil.currentText():
            nombre += "_" + self.cmb_perfil.currentText().replace("★ ", "").split(" ")[0]
        ruta, _ = QFileDialog.getSaveFileName(
            self, tr("Guardar el perfil como imagen"), nombre + ".png", "PNG (*.png)")
        if not ruta:
            return
        if not ruta.lower().endswith(".png"):
            ruta += ".png"
        if not self.imagen(ruta):
            self.lbl_aviso.setText(tr("No se pudo guardar la imagen en ") + ruta)
            self.lbl_aviso.setVisible(True)

    def guardar(self):
        ruta, _ = QFileDialog.getSaveFileName(
            self, tr("Guardar el perfil"), "perfil.csv", tr("CSV (*.csv)")
        )
        if not ruta:
            return
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write(self._texto(";"))


def resumen_html(perfil) -> str:
    """Las cifras del perfil, agrupadas en renglones, listas para un QLabel:
    el recorrido, las presiones en marcha y lo que pasa parada o en el golpe."""
    if perfil.vacio:
        return tr("Sin datos.")
    recorrido = [
        f"<b>{perfil.largo:.0f} m</b>",
        tr("desnivel <b>{perfil_desnivel:+.1f} m</b>").format(perfil_desnivel=perfil.desnivel),
        tr("<b>{len_perfil_tramos}</b> tramo(s)").format(len_perfil_tramos=len(perfil.tramos)),
    ]
    tubos = []
    for _s0, _s1, rotulo in perfil.franjas():
        if rotulo not in tubos:
            tubos.append(rotulo)
    if tubos:
        recorrido.append(tr("tubería: ") + ", ".join(tubos[:4]) + ("…" if len(tubos) > 4 else ""))
    marcha = []
    minima, maxima = perfil.presion_minima, perfil.presion_maxima
    if maxima is not None:
        marcha.append(tr("presión máxima <b>{maxima_presion:.1f} m</b> en {maxima_nodo}").format(maxima_presion=maxima.presion, maxima_nodo=maxima.nodo))
    if minima is not None:
        marcha.append(tr("mínima <b>{minima_presion:.1f} m</b> en {minima_nodo} (a {minima_s:.0f} m)").format(minima_presion=minima.presion, minima_nodo=minima.nodo, minima_s=minima.s))
    perdida = perfil.perdida_total
    if perdida is not None:
        marcha.append(tr("caída de carga <b>{perdida:.1f} m</b>").format(perdida=perdida))
    for _s, rotulo, antes, despues in perfil.saltos():
        if despues < antes:
            marcha.append(f"{rotulo} quita <b>{antes - despues:.1f} m</b>")
    if perfil.turno_critico:
        marcha.append(tr("turno crítico <b>{perfil_turno_criti}</b>").format(perfil_turno_criti=perfil.turno_critico))
    otros = []
    if perfil.estatica:
        p_est = max(z - _cota(perfil, s) for s, z in perfil.estatica)
        otros.append(tr("red parada, bomba en cierre: hasta <b>{p_est:.1f} m</b>").format(p_est=p_est))
    if perfil.ariete_texto:
        bajo = [z - _cota(perfil, s) for s, z in perfil.ariete_min]
        alto = [z - _cota(perfil, s) for s, z in perfil.ariete_max]
        texto = tr("golpe de ariete ({perfil_ariete_text})").format(perfil_ariete_text=perfil.ariete_texto)
        if bajo and alto:
            texto += tr(": de <b>{min_bajo:.1f}</b> a <b>{max_alto:.1f} m</b>").format(min_bajo=min(bajo), max_alto=max(alto))
        otros.append(texto)
    renglones = [(tr("Recorrido"), recorrido), (tr("En marcha"), marcha), (tr("Parada y golpe"), otros)]
    return "<br>".join(f"<span style='color:{estilo.color('secundario')}'>{titulo}:</span> "
                       + " · ".join(partes) for titulo, partes in renglones if partes)


def puntos_para_dem(perfil) -> List[Tuple[float, float]]:
    """Abscisas de los nodos, por si hay que remuestrear el terreno."""
    return [(p.s, p.cota) for p in perfil.puntos]


def dialogo(padre, perfil) -> Optional[DialogoPerfil]:
    if perfil is None or perfil.vacio:
        return None
    return DialogoPerfil(padre, perfil)


def imagen(perfil, ruta: str, ancho_px: int = 1600, alto_px: int = 420) -> bool:
    """Guarda el perfil dibujado en un PNG, para el plano. True si lo guardó."""
    if perfil is None or perfil.vacio:
        return False
    lienzo = LienzoPerfil(perfil)
    lienzo.setMinimumSize(10, 10)
    lienzo.resize(int(ancho_px), int(alto_px))
    try:
        return bool(lienzo.grab().save(ruta, "PNG"))
    finally:
        lienzo.deleteLater()

