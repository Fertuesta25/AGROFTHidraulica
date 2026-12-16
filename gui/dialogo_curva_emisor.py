"""La curva presión-caudal del fabricante para un emisor del catálogo.

Con un autocompensante, q = k·H^x describe mal lo que pasa fuera del rango de
regulación: por debajo de su presión de arranque el gotero no da «la raíz del
nominal», da lo que mide el fabricante. Aquí se pega esa tabla (de la ficha o
de una hoja de cálculo), se ve dibujada contra la banda de presión del emisor
y queda guardada en el catálogo del proyecto.
"""

from __future__ import annotations

from dataclasses import replace
from typing import List, Optional

from qgis.PyQt.QtGui import QColor, QPainter, QPen
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum, qt
from ..core.catalogo import (
    CatalogoEmisores,
    Emisor,
    leer_curva,
    normalizar_curva,
    problemas_curva,
)
from . import estilo
from ..core.i18n import tr

#: Tolerancia con la que se dice que el emisor «regula»: ±5 % del nominal.
TOLERANCIA_REGULACION = 0.05


class GraficoCurva(QWidget):
    """La curva del fabricante, la fórmula y la banda de presión del emisor."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(180)
        self.emisor: Optional[Emisor] = None
        self.pares: List = []

    def poner(self, emisor: Optional[Emisor], pares):
        self.emisor = emisor
        self.pares = list(normalizar_curva(pares))
        self.update()

    def paintEvent(self, _evento):
        p = QPainter(self)
        try:
            self._pintar(p)
        finally:
            p.end()

    def _pintar(self, p):
        ancho, alto = self.width(), self.height()
        izq, der, arr, aba = 42, 10, 10, 24
        p.fillRect(0, 0, ancho, alto, QColor(estilo.color("fondo_grafico")))
        e = self.emisor
        if e is None:
            return
        h_max = max([h for h, _q in self.pares] + [e.p_max_mca, e.p_nom_mca * 1.5, 1.0])
        sin_curva = replace(e, curva=())
        formula = [(h_max * i / 60, sin_curva.caudal_lh(h_max * i / 60)) for i in range(61)]
        q_max = max([q for _h, q in self.pares] + [q for _h, q in formula] + [e.q_nom_lh]) * 1.1

        def x(h):
            return izq + (ancho - izq - der) * h / h_max

        def y(q):
            return alto - aba - (alto - arr - aba) * max(0.0, q) / (q_max or 1.0)

        # banda de trabajo del emisor
        if e.p_max_mca > e.p_min_mca:
            banda = QColor(estilo.color("ok"))
            banda.setAlpha(40)
            p.fillRect(int(x(e.p_min_mca)), arr, int(x(e.p_max_mca) - x(e.p_min_mca)),
                       alto - arr - aba, banda)
        p.setPen(QPen(QColor(estilo.color("ejes"))))
        p.drawLine(izq, arr, izq, alto - aba)
        p.drawLine(izq, alto - aba, ancho - der, alto - aba)
        p.setPen(QColor(estilo.color("secundario")))
        p.drawText(2, arr + 10, f"{q_max:.3g} L/h")
        p.drawText(ancho - der - 50, alto - 6, f"{h_max:.0f} m")

        nominal = QPen(QColor(estilo.color("tenue")))
        nominal.setStyle(qt("DotLine"))
        p.setPen(nominal)
        p.drawLine(izq, int(y(e.q_nom_lh)), ancho - der, int(y(e.q_nom_lh)))

        lapiz = QPen(QColor(estilo.color("sistema")))
        lapiz.setStyle(qt("DashLine"))
        lapiz.setWidthF(1.5)
        p.setPen(lapiz)
        for (h0, q0), (h1, q1) in zip(formula, formula[1:]):
            p.drawLine(int(x(h0)), int(y(q0)), int(x(h1)), int(y(q1)))

        if len(self.pares) >= 2:
            con_curva = replace(e, curva=tuple(self.pares))
            puntos = [(h_max * i / 120, con_curva.caudal_lh(h_max * i / 120)) for i in range(121)]
            lapiz = QPen(QColor(estilo.color("bomba")))
            lapiz.setWidthF(2.0)
            p.setPen(lapiz)
            for (h0, q0), (h1, q1) in zip(puntos, puntos[1:]):
                p.drawLine(int(x(h0)), int(y(q0)), int(x(h1)), int(y(q1)))
            p.setBrush(QColor(estilo.color("bomba")))
            for h, q in self.pares:
                p.drawEllipse(int(x(h)) - 3, int(y(q)) - 3, 6, 6)


class DialogoCurvaEmisor(QDialog):
    """Elige un emisor del catálogo y edita su curva del fabricante."""

    def __init__(self, padre, catalogo: CatalogoEmisores, nombre_inicial: str = ""):
        super().__init__(padre)
        self.setWindowTitle(tr("Curva presión-caudal del emisor"))
        self.setMinimumWidth(560)
        self.catalogo = catalogo
        #: nombre -> emisor con la curva editada; lo recoge quien abrió el diálogo
        self.cambiados = {}
        self._actual: Optional[Emisor] = None

        v = QVBoxLayout(self)
        intro = QLabel(
            tr("Pegue la tabla presión-caudal de la ficha técnica: presión en m.c.a. "
            "y caudal en L/h de UN emisor, una pareja por fila. Con curva, el "
            "cálculo usa los caudales del fabricante en lugar de q = k·H^x, y se "
            "ve qué entrega un autocompensante cuando no le llega su presión de "
            "arranque. Sin curva, sigue mandando la fórmula.")
        )
        intro.setWordWrap(True)
        v.addWidget(intro)

        f = QFormLayout()
        self.cmb = QComboBox()
        for e in catalogo.emisores:
            marca = " · con curva" if e.tiene_curva else ""
            self.cmb.addItem(f"[{e.tipo}] {e.etiqueta()}{marca}", e.nombre)
        i = self.cmb.findData(nombre_inicial) if nombre_inicial else 0
        self.cmb.setCurrentIndex(max(0, i))
        f.addRow(tr("Emisor:"), self.cmb)
        v.addLayout(f)

        fila = QHBoxLayout()
        self.tabla = QTableWidget(0, 2)
        self.tabla.setHorizontalHeaderLabels([tr("Presión (m)"), tr("Caudal (L/h)")])
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.tabla.setMinimumWidth(190)
        self.tabla.itemChanged.connect(lambda _i: self._refrescar())
        fila.addWidget(self.tabla)
        lado = QVBoxLayout()
        self.grafico = GraficoCurva()
        lado.addWidget(self.grafico, 1)
        leyenda = QLabel(
            tr("<span style=\"color:{estilo_color_bomba}\">━ curva del fabricante</span> &nbsp; <span style=\"color:{estilo_color_siste}\">╌ fórmula k·H^x</span> &nbsp; <span style=\"color:{estilo_color_ok}\">▮ banda de presión</span>").format(estilo_color_bomba=estilo.color("bomba"), estilo_color_siste=estilo.color("sistema"), estilo_color_ok=estilo.color("ok"))
        )
        leyenda.setWordWrap(True)
        lado.addWidget(leyenda)
        fila.addLayout(lado, 1)
        v.addLayout(fila, 1)

        botones = QHBoxLayout()
        for texto, accion in (
            ("Pegar", self._pegar),
            ("Añadir fila", self._anadir_fila),
            ("Quitar fila", self._quitar_fila),
            ("Borrar curva", self._borrar),
        ):
            b = QPushButton(texto)
            b.clicked.connect(accion)
            botones.addWidget(b)
        v.addLayout(botones)

        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        v.addWidget(self.lbl_info)
        self.btn_banda = QPushButton(tr("Usar el rango de regulación de la curva como banda de presión"))
        self.btn_banda.setToolTip(
            tr("Pone como presión mínima y máxima del emisor las del tramo de la curva que no se aparta más de un {tolerancia_regulac:.0%} del nominal.").format(tolerancia_regulac=TOLERANCIA_REGULACION)
        )
        self.btn_banda.clicked.connect(self._usar_banda)
        v.addWidget(self.btn_banda)

        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel")
        )
        caja.accepted.connect(self._aceptar)
        caja.rejected.connect(self.reject)
        v.addWidget(caja)

        self.cmb.currentIndexChanged.connect(lambda _i: self._cargar())
        self._cargar()

    # ------------------------------------------------------------------

    def _emisor_del_combo(self) -> Optional[Emisor]:
        nombre = self.cmb.currentData()
        return self.cambiados.get(nombre) or self.catalogo.buscar(nombre)

    def _cargar(self):
        self._guardar_actual()
        self._actual = self._emisor_del_combo()
        self._poner_pares(self._actual.curva if self._actual else ())

    def _poner_pares(self, pares):
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(0)
        for h, q in pares:
            self._anadir_fila(h, q)
        self.tabla.blockSignals(False)
        self._refrescar()

    def pares(self):
        salida = []
        for r in range(self.tabla.rowCount()):
            celdas = [self.tabla.item(r, c) for c in range(2)]
            textos = [(c.text() if c is not None else "").strip().replace(",", ".") for c in celdas]
            try:
                salida.append((float(textos[0]), float(textos[1])))
            except ValueError:
                continue
        return salida

    def _anadir_fila(self, h=None, q=None):
        bloqueado = self.tabla.signalsBlocked()
        self.tabla.blockSignals(True)
        r = self.tabla.rowCount()
        self.tabla.insertRow(r)
        for c, valor in enumerate((h, q)):
            texto = "" if valor in (None, False) else f"{float(valor):g}"
            self.tabla.setItem(r, c, QTableWidgetItem(texto))
        self.tabla.blockSignals(bloqueado)
        if not bloqueado:
            self._refrescar()

    def _quitar_fila(self):
        filas = sorted({i.row() for i in self.tabla.selectedIndexes()}, reverse=True)
        if not filas and self.tabla.rowCount():
            filas = [self.tabla.rowCount() - 1]
        for r in filas:
            self.tabla.removeRow(r)
        self._refrescar()

    def _borrar(self):
        self._poner_pares(())

    def _pegar(self, texto: Optional[str] = None):
        if texto is None:
            texto = QApplication.clipboard().text()
        pares, avisos = leer_curva(texto)
        if not pares:
            self.lbl_info.setText(tr("El portapapeles no trae parejas presión-caudal."))
            self.lbl_info.setStyleSheet(estilo.css("aviso"))
            return
        self._poner_pares(normalizar_curva(pares))
        if avisos:
            self.lbl_info.setText(self.lbl_info.text() + " " + " ".join(avisos))

    def _con_curva(self) -> Optional[Emisor]:
        if self._actual is None:
            return None
        return replace(self._actual, curva=normalizar_curva(self.pares()))

    def _refrescar(self):
        e = self._actual
        pares = self.pares()
        self.grafico.poner(e, pares)
        if e is None:
            return
        problemas = problemas_curva(pares, e.q_nom_lh)
        con = self._con_curva()
        partes = []
        if con is not None and con.tiene_curva:
            rango = con.rango_regulacion(TOLERANCIA_REGULACION)
            if rango is not None:
                partes.append(
                    tr("Según la curva regula (±{tolerancia_regulac:.0%} del nominal) entre {rango_0:.1f} y {rango_1:.1f} m; la banda del catálogo es {e_p_min_mca:g} a {e_p_max_mca:g} m.").format(tolerancia_regulac=TOLERANCIA_REGULACION, rango_0=rango[0], rango_1=rango[1], e_p_min_mca=e.p_min_mca, e_p_max_mca=e.p_max_mca)
                )
            else:
                partes.append(tr("La curva no llega a dar el caudal nominal en ningún punto."))
            partes.append(
                tr("A {e_p_min_mca:g} m entrega {con_caudal_lh_e_p:.2f} L/h ({x100_con_caudal_lh:.0f} % del nominal); exponente a la presión nominal x = {con_exponente_loca:.3f}.").format(e_p_min_mca=e.p_min_mca, con_caudal_lh_e_p=con.caudal_lh(e.p_min_mca), x100_con_caudal_lh=100 * con.caudal_lh(e.p_min_mca) / e.q_nom_lh, con_exponente_loca=con.exponente_local())
            )
        elif pares:
            partes.append(tr("Faltan puntos: con menos de dos manda la fórmula."))
        else:
            partes.append(f"Sin curva: manda q = {e.k:g}·H^{e.x:g}.")
        texto = " ".join(problemas + partes)
        self.lbl_info.setText(texto)
        self.lbl_info.setStyleSheet(estilo.css("aviso") if problemas else "")
        self.btn_banda.setEnabled(bool(con is not None and con.rango_regulacion(TOLERANCIA_REGULACION)))

    def _usar_banda(self):
        con = self._con_curva()
        rango = con.rango_regulacion(TOLERANCIA_REGULACION) if con is not None else None
        if rango is None:
            return
        self._actual = replace(con, p_min_mca=round(rango[0], 2), p_max_mca=round(rango[1], 2))
        self._refrescar()

    def _guardar_actual(self):
        con = self._con_curva()
        if con is None:
            return
        original = self.catalogo.buscar(con.nombre)
        if con != original:
            self.cambiados[con.nombre] = con
        else:
            self.cambiados.pop(con.nombre, None)

    def _aceptar(self):
        self._guardar_actual()
        self.accept()

    def catalogo_nuevo(self) -> CatalogoEmisores:
        """El catálogo con las curvas editadas."""
        return CatalogoEmisores(
            nombre=self.catalogo.nombre,
            emisores=[self.cambiados.get(e.nombre, e) for e in self.catalogo.emisores],
        )
