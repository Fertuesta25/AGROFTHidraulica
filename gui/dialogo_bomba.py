"""Ventana para teclear la curva de una bomba desde su ficha técnica.

Una ficha trae una tabla —caudal, altura, rendimiento y NPSH requerido— en las
unidades que el fabricante quiso: m³/h y bar en Europa, gpm y pies en América,
L/s y metros en la norma peruana. Antes esa tabla había que resumirla a mano en
una sola casilla de texto, convirtiendo de cabeza. Aquí se teclea o se pega tal
como viene, se eligen las unidades y el resto lo hace el plugin.

El gráfico se redibuja mientras se escribe, y esa es la comprobación que de
verdad sirve: un punto mal tecleado se ve como un diente en la curva antes de
que nadie calcule nada.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum, qt
from ..core import npsh as npsh_mod
from ..core import unidades as uni
from ..core.bomba import SIN_MARCA, CurvaBomba, marca_de
from . import grafico_bomba as graf
from . import estilo
from ..core.i18n import tr

BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")

COLUMNAS = ("Caudal", "Altura", "Rend. (%)", "NPSHr (m)")
FILAS_VACIAS = 8


def _spin(minimo, maximo, valor, paso=1.0, dec=2, sufijo=""):
    w = QDoubleSpinBox()
    w.setRange(minimo, maximo)
    w.setValue(valor)
    w.setSingleStep(paso)
    w.setDecimals(dec)
    if sufijo:
        w.setSuffix(f" {sufijo}")
    return w


def leer_tabla_pegada(texto: str) -> List[List[str]]:
    """Convierte lo pegado del portapapeles en filas de celdas.

    Se aceptan tabuladores, punto y coma y espacios como separadores, porque de
    dónde se pega no lo decide el plugin: de Excel vienen tabuladores, de un PDF
    vienen espacios y de un CSV, punto y coma.
    """
    filas: List[List[str]] = []
    for linea in (texto or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not linea.strip():
            continue
        if "\t" in linea:
            celdas = linea.split("\t")
        elif ";" in linea:
            celdas = linea.split(";")
        else:
            celdas = linea.split()
        filas.append([c.strip() for c in celdas])
    return filas


#: `Qt.ToolTipRole`. En Qt6 vive dentro de `Qt.ItemDataRole`.
TOOLTIP = qt("ToolTipRole")


def filas_de(curva: CurvaBomba, tolerancia: float = 1e-6):
    """Los (q, h) de la tabla: la H-Q y, si la ficha da el rendimiento o el NPSH
    en otros caudales dentro de la curva, esos caudales con la altura de la H-Q."""
    from ..core.bomba import _interpolar

    pts = curva.ordenada()
    if len(pts) < 2:
        return pts
    q0, q1 = pts[0][0], pts[-1][0]
    filas = list(pts)
    for q, _v in list(curva.rendimientos) + list(curva.npshr):
        if q0 <= q <= q1 and all(abs(q - x) > tolerancia for x, _h in filas):
            filas.append((q, _interpolar(pts, q)))
    return sorted(filas)


def _coincide(bomba, filtro: str) -> bool:
    """¿La bomba casa con lo que se escribió en el filtro?

    Se busca en el nombre y en la ficha, y por palabras sueltas: «50 15» tiene
    que encontrar la F 50/200C de 15 kW aunque en el texto no vayan seguidas.
    """
    if not filtro:
        return True
    texto = f"{bomba.nombre} {marca_de(bomba)} {bomba.ficha}".lower()
    return all(palabra in texto for palabra in filtro.split())


class DialogoBomba(QDialog):
    """Tabla de la ficha a la izquierda, gráfico a la derecha."""

    def __init__(self, padre, curva: Optional[CurvaBomba] = None, catalogo=None,
                 velocidad: float = 1.0, altitud: float = 0.0):
        super().__init__(padre)
        self.setWindowTitle(tr("Curva de la bomba desde su ficha técnica"))
        self.setMinimumSize(940, 560)
        self.catalogo = catalogo
        self._velocidad = velocidad or 1.0
        self._avisos_catalogo: List[str] = []

        self._uq_previa = "m³/h"
        self._uh_previa = "m"

        raiz = QVBoxLayout(self)
        divisor = QSplitter(qt("Horizontal"))
        divisor.addWidget(self._panel_datos())
        divisor.addWidget(self._panel_grafico())
        divisor.setStretchFactor(0, 3)
        divisor.setStretchFactor(1, 4)
        raiz.addWidget(divisor, 1)

        self.lbl_problemas = QLabel()
        self.lbl_problemas.setWordWrap(True)
        self.lbl_problemas.setMinimumHeight(46)
        raiz.addWidget(self.lbl_problemas)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        self._botones = botones
        raiz.addWidget(botones)

        self.spn_altitud.setValue(altitud)
        if curva is not None and not curva.vacia:
            self.poner_curva(curva)
        else:
            self._filas_vacias(FILAS_VACIAS)
        self._recargar_catalogo()
        self._refrescar()

    # -- construcción ------------------------------------------------------

    def _panel_datos(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 6, 0)

        f = QFormLayout()
        self.txt_nombre = QLineEdit()
        self.txt_nombre.setPlaceholderText(tr("marca y modelo, p. ej. Pedrollo 4BLOCK 4/12"))
        self.txt_nombre.textChanged.connect(self._refrescar)
        f.addRow(tr("Bomba:"), self.txt_nombre)

        self.txt_marca = QLineEdit()
        self.txt_marca.setPlaceholderText(tr("Pedrollo, Hidrostal, Grundfos… (agrupa el catálogo)"))
        self.txt_marca.setAccessibleName("Marca de la bomba")
        f.addRow(tr("Marca:"), self.txt_marca)

        self.txt_ficha = QLineEdit()
        self.txt_ficha.setPlaceholderText(tr("impulsor, rpm, potencia… lo que diga la ficha"))
        f.addRow(tr("Datos de la ficha:"), self.txt_ficha)

        unidades = QHBoxLayout()
        self.cmb_uq = QComboBox()
        self.cmb_uq.addItems(uni.nombres(uni.CAUDAL))
        self.cmb_uq.setCurrentText("m³/h")
        self.cmb_uq.currentIndexChanged.connect(self._al_cambiar_unidades)
        self.cmb_uh = QComboBox()
        self.cmb_uh.addItems(uni.nombres(uni.ALTURA))
        self.cmb_uh.currentIndexChanged.connect(self._al_cambiar_unidades)
        unidades.addWidget(QLabel(tr("Caudal en")))
        unidades.addWidget(self.cmb_uq, 1)
        unidades.addWidget(QLabel(tr("altura en")))
        unidades.addWidget(self.cmb_uh, 1)
        f.addRow(unidades)
        v.addLayout(f)

        self.tabla = QTableWidget(0, 4)
        self.tabla.setHorizontalHeaderLabels(COLUMNAS)
        self.tabla.verticalHeader().setDefaultSectionSize(22)
        cabecera = self.tabla.horizontalHeader()
        estirar = buscar_enum(type(cabecera), "Stretch")
        if estirar is not None:
            try:
                for c in range(4):
                    cabecera.setSectionResizeMode(c, estirar)
            except (AttributeError, TypeError):
                pass
        try:
            self.tabla.setSelectionBehavior(
                buscar_enum(QAbstractItemView, "SelectItems")
            )
        except (AttributeError, TypeError):
            pass
        self.tabla.itemChanged.connect(self._refrescar)
        v.addWidget(self.tabla, 1)

        fila = QHBoxLayout()
        for texto, ayuda, funcion in (
            ("Pegar ficha", "Pega la tabla copiada de Excel o del PDF del fabricante.",
             self.pegar),
            ("+ fila", "Añade una fila al final.", lambda: self._filas_vacias(1)),
            ("− fila", "Quita la fila seleccionada.", self.quitar_fila),
            ("Limpiar", "Vacía la tabla.", self.limpiar),
        ):
            b = QPushButton(texto)
            b.setToolTip(ayuda)
            b.clicked.connect(funcion)
            fila.addWidget(b)
        v.addLayout(fila)

        v.addWidget(self._grupo_npsh())
        v.addWidget(self._grupo_catalogo())
        return w

    def _grupo_npsh(self) -> QGroupBox:
        g = QGroupBox(tr("NPSH disponible en la instalación"))
        g.setToolTip(
            tr("El NPSH requerido lo da la bomba; el disponible lo pone la "
            "instalación. Si el disponible no supera al requerido, la bomba "
            "cavita por muy buena que sea.")
        )
        f = QFormLayout(g)
        self.spn_altitud = _spin(0.0, 5000.0, 0.0, 50.0, 0, "m.s.n.m.")
        self.spn_altitud.setToolTip(
            tr("A mayor altitud, menos presión atmosférica empuja el agua hacia el "
            "rodete: al nivel del mar son 10.33 m y a 3 400 m, 6.79 m.")
        )
        self.spn_altitud.valueChanged.connect(self._refrescar)
        f.addRow(tr("Altitud:"), self.spn_altitud)

        self.spn_temp = _spin(1.0, 60.0, 20.0, 1.0, 0, "°C")
        self.spn_temp.setToolTip(tr("Temperatura del agua: sube la presión de vapor."))
        self.spn_temp.valueChanged.connect(self._refrescar)
        f.addRow(tr("Temperatura del agua:"), self.spn_temp)

        self.spn_succion = _spin(-20.0, 30.0, 0.0, 0.5, 2, "m")
        self.spn_succion.setToolTip(
            tr("Altura del eje de la bomba SOBRE el nivel del agua. Positiva si la "
            "bomba aspira; negativa si está ahogada o sumergida.")
        )
        self.spn_succion.valueChanged.connect(self._refrescar)
        f.addRow(tr("Eje sobre el agua:"), self.spn_succion)

        self.spn_hf_succion = _spin(0.0, 30.0, 0.5, 0.1, 2, "m")
        self.spn_hf_succion.valueChanged.connect(self._refrescar)
        f.addRow(tr("Pérdida en la succión:"), self.spn_hf_succion)

        self.lbl_npsh = QLabel()
        self.lbl_npsh.setWordWrap(True)
        f.addRow(self.lbl_npsh)
        return g

    def _grupo_catalogo(self) -> QGroupBox:
        g = QGroupBox(tr("Catálogo de bombas"))
        h = QHBoxLayout(g)
        # con las 63 curvas de fábrica el desplegable se hace largo: se filtra
        # escribiendo, que es más rápido que bajar por la lista
        self.txt_filtro = QLineEdit()
        self.txt_filtro.setPlaceholderText(tr("filtrar: F 50, 5.5 kW, DN 65…"))
        self.txt_filtro.setMaximumWidth(190)
        self.txt_filtro.textChanged.connect(self._recargar_catalogo)
        h.addWidget(self.txt_filtro)
        self.cmb_catalogo = QComboBox()
        self.cmb_catalogo.setToolTip(
            tr("Bombas guardadas en su perfil de QGIS, más las que trae el plugin, "
            "disponibles en cualquier proyecto.")
        )
        h.addWidget(self.cmb_catalogo, 1)
        b_cargar = QPushButton(tr("Cargar"))
        b_cargar.clicked.connect(self.cargar_del_catalogo)
        h.addWidget(b_cargar)
        b_guardar = QPushButton(tr("Guardar en el catálogo"))
        b_guardar.clicked.connect(self.guardar_en_catalogo)
        h.addWidget(b_guardar)
        return g

    def _panel_grafico(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 0, 0, 0)
        self.lienzo = graf.LienzoBomba(w)
        v.addWidget(self.lienzo, 1)
        self.lbl_resumen = QLabel()
        self.lbl_resumen.setWordWrap(True)
        v.addWidget(self.lbl_resumen)
        return w

    # -- tabla -------------------------------------------------------------

    def _filas_vacias(self, cuantas: int):
        self.tabla.blockSignals(True)
        for _ in range(cuantas):
            self.tabla.insertRow(self.tabla.rowCount())
        self.tabla.blockSignals(False)

    def _poner(self, fila: int, columna: int, texto: str):
        self.tabla.setItem(fila, columna, QTableWidgetItem(texto))

    def quitar_fila(self):
        fila = self.tabla.currentRow()
        if fila >= 0:
            self.tabla.removeRow(fila)
            self._refrescar()

    def limpiar(self):
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(0)
        self.tabla.blockSignals(False)
        self._filas_vacias(FILAS_VACIAS)
        self._refrescar()

    def pegar(self):
        texto = QApplication.clipboard().text()
        filas = leer_tabla_pegada(texto)
        if not filas:
            self.lbl_problemas.setText(
                tr("El portapapeles está vacío. Copie la tabla de la ficha y vuelva "
                "a pulsar «Pegar ficha».")
            )
            return
        # una cabecera pegada por error no tiene números en la primera celda
        if filas and not _es_numero(filas[0][0] if filas[0] else ""):
            filas = filas[1:]
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(0)
        for celdas in filas:
            fila = self.tabla.rowCount()
            self.tabla.insertRow(fila)
            for c in range(min(4, len(celdas))):
                self._poner(fila, c, celdas[c])
        self.tabla.blockSignals(False)
        self._filas_vacias(2)
        self._refrescar()

    def poner_curva(self, curva: CurvaBomba):
        """Vuelca una curva en la tabla, en las unidades elegidas.

        El rendimiento y el NPSH se escriben solo en los caudales donde la ficha
        de verdad los trae. Interpolarlos para rellenar la columna sería
        devolverle al usuario, como dato suyo, un número que se inventó el
        plugin: en el punto de cierre no hay rendimiento que valga.

        Si la ficha da el rendimiento o el NPSH en otros caudales que la H-Q
        (las Hidrostal, leídas de las isolíneas), esos caudales entran como
        filas propias con la altura de la curva en ese caudal: así se conserva
        el dato medido, y lo único que se interpola es la H-Q, que es continua.
        """
        uq, uh = self.cmb_uq.currentText(), self.cmb_uh.currentText()
        rend = {round(q, 12): e for q, e in curva.rendimientos}
        npshr = {round(q, 12): v for q, v in curva.npshr}
        filas = filas_de(curva)
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(0)
        for q, h in filas:
            fila = self.tabla.rowCount()
            self.tabla.insertRow(fila)
            self._poner(fila, 0, _num(uni.desde_si(q, uq, uni.CAUDAL)))
            self._poner(fila, 1, _num(uni.desde_si(h, uh, uni.ALTURA)))
            clave = round(q, 12)
            if clave in rend:
                self._poner(fila, 2, _num(rend[clave] * 100.0))
            if clave in npshr:
                self._poner(fila, 3, _num(npshr[clave]))
        self.tabla.blockSignals(False)
        self.txt_nombre.setText(curva.nombre)
        self.txt_ficha.setText(getattr(curva, "ficha", ""))
        m = marca_de(curva)
        self.txt_marca.setText("" if m == SIN_MARCA else m)
        # de dónde salió, para poder devolverla con su potencia y su
        # rendimiento si el usuario no la toca
        self._cargada = curva
        self._filas_cargadas = filas
        self._filas_vacias(2)

    def _al_cambiar_unidades(self, *_a):
        """Reescribe la tabla en las unidades nuevas, sin perder los datos.

        Hay que leer con las unidades ANTERIORES y escribir con las nuevas: si
        se leyera con las nuevas, cambiar de m3/h a L/s dejaria los mismos
        numeros y la bomba pasaria a ser 3600 veces mas pequena sin avisar.
        """
        curva = self._curva_de(self._uq_previa, self._uh_previa)
        self._uq_previa = self.cmb_uq.currentText()
        self._uh_previa = self.cmb_uh.currentText()
        if curva is not None and not curva.vacia:
            self.poner_curva(curva)
        self._refrescar()

    # -- lectura -----------------------------------------------------------

    def _leer_filas(self, uq: Optional[str] = None, uh: Optional[str] = None) -> Tuple[
        List[Tuple[float, float]],
        List[Tuple[float, float]],
        List[Tuple[float, float]],
        List[str],
    ]:
        uq = uq or self.cmb_uq.currentText()
        uh = uh or self.cmb_uh.currentText()
        hq: List[Tuple[float, float]] = []
        rend: List[Tuple[float, float]] = []
        npshr: List[Tuple[float, float]] = []
        avisos: List[str] = []
        for fila in range(self.tabla.rowCount()):
            celdas = [self._texto(fila, c) for c in range(4)]
            if not any(celdas):
                continue
            try:
                q = uni.a_si(uni.leer_numero(celdas[0]), uq, uni.CAUDAL)
                h = uni.a_si(uni.leer_numero(celdas[1]), uh, uni.ALTURA)
            except ValueError:
                avisos.append(tr("Fila {fila_1}: el caudal o la altura no son números.").format(fila_1=fila + 1))
                continue
            hq.append((q, h))
            if celdas[2]:
                try:
                    e = uni.leer_numero(celdas[2])
                except ValueError:
                    avisos.append(tr("Fila {fila_1}: el rendimiento no es un número.").format(fila_1=fila + 1))
                else:
                    if e > 1.0:
                        e /= 100.0
                    if 0.0 < e <= 1.0:
                        rend.append((q, e))
                    else:
                        avisos.append(
                            tr("Fila {fila_1}: el rendimiento debe estar entre 0 y 100%.").format(fila_1=fila + 1)
                        )
            if celdas[3]:
                try:
                    npshr.append((q, uni.leer_numero(celdas[3])))
                except ValueError:
                    avisos.append(tr("Fila {fila_1}: el NPSH requerido no es un número.").format(fila_1=fila + 1))
        return sorted(hq), sorted(rend), sorted(npshr), avisos

    def _texto(self, fila: int, columna: int) -> str:
        item = self.tabla.item(fila, columna)
        return item.text().strip() if item is not None else ""

    def curva(self) -> Optional[CurvaBomba]:
        """Lo que hay ahora en la tabla, como `CurvaBomba`."""
        return self._curva_de()

    def _curva_de(self, uq: Optional[str] = None, uh: Optional[str] = None):
        hq, rend, npshr, _avisos = self._leer_filas(uq, uh)
        if not hq:
            return None
        curva = CurvaBomba(
            puntos=hq,
            nombre=self.txt_nombre.text().strip(),
            rendimientos=rend,
            npshr=npshr,
            ficha=self.txt_ficha.text().strip(),
            marca=self.txt_marca.text().strip(),
        )
        return self._con_la_procedencia(curva)

    def _con_la_procedencia(self, curva: CurvaBomba) -> CurvaBomba:
        """Devuelve la potencia y el rendimiento de la que se cargó, si es ella.

        Solo si el nombre y todos los puntos coinciden. En cuanto se toca un
        número deja de ser esa bomba, y decir que sigue siendo la Pedrollo de
        11 kW sería mentir sobre lo que se va a comprar.
        """
        origen = getattr(self, "_cargada", None)
        if origen is None or not origen.de_fabrica:
            return curva
        if curva.nombre.strip() != origen.nombre.strip():
            return curva
        referencia = getattr(self, "_filas_cargadas", None) or origen.ordenada()
        if len(curva.puntos) != len(referencia):
            return curva
        for (qa, ha), (qb, hb) in zip(curva.ordenada(), referencia):
            # la tabla enseña 2 decimales (4 por debajo de 1): lo que se pierde
            # al escribirla no cuenta como tocar el número
            if abs(qa - qb) > 1e-9 + 0.006 * abs(qb) or abs(ha - hb) > 0.006 + 0.006 * abs(hb):
                return curva
        curva.potencia_kw = origen.potencia_kw
        curva.rendimiento_max = origen.rendimiento_max
        curva.fuente = origen.fuente
        curva.rpm = origen.rpm
        curva.marca = curva.marca or origen.marca
        if len(referencia) != len(origen.puntos):
            # las filas añadidas para el rendimiento no son de la ficha
            curva.puntos = list(origen.ordenada())
        return curva

    # -- refresco ----------------------------------------------------------

    def _refrescar(self, *_a):
        hq, rend, npshr, avisos = self._leer_filas()
        curva = (
            CurvaBomba(
                puntos=hq,
                nombre=self.txt_nombre.text().strip(),
                rendimientos=rend,
                npshr=npshr,
            )
            if hq
            else None
        )
        disponible = npsh_mod.npsh_disponible(
            altura_succion_m=self.spn_succion.value(),
            perdida_succion_m=self.spn_hf_succion.value(),
            altitud_m=self.spn_altitud.value(),
            temperatura_c=self.spn_temp.value(),
        )
        self.lienzo.cargar(curva, self._velocidad, npsh_disponible=disponible)
        self.lbl_resumen.setText(graf.resumen_html(curva, self._velocidad))
        self._mensaje_npsh(curva, disponible)

        if curva is not None:
            avisos = curva.problemas() + avisos
        elif not avisos:
            avisos = ["Escriba al menos un punto de la ficha: caudal y altura."]
        self._pintar_avisos(avisos)
        boton = self._botones.button(BOTON_OK)
        if boton is not None:
            boton.setEnabled(curva is not None and not curva.problemas())

    def _mensaje_npsh(self, curva, disponible: float):
        if curva is None or not curva.npshr:
            self.lbl_npsh.setText(
                tr("NPSH disponible: <b>{disponible:.2f} m</b>. Escriba la columna NPSHr de la ficha para comprobar la cavitación.").format(disponible=disponible)
            )
            self.lbl_npsh.setStyleSheet(estilo.css("secundario"))
            return
        peor = max(v for _, v in curva.npshr)
        caudal = max(q for q, _ in curva.npshr)
        res = npsh_mod.comprobar(
            peor,
            altura_succion_m=self.spn_succion.value(),
            perdida_succion_m=self.spn_hf_succion.value(),
            altitud_m=self.spn_altitud.value(),
            temperatura_c=self.spn_temp.value(),
            caudal_m3s=caudal,
        )
        colores = {"cavita": estilo.color("error"), "justo": estilo.color("aviso"),
                   "ok": estilo.color("ok")}
        veredictos = {
            "cavita": "cavita: no llega el NPSH disponible",
            "justo": "margen justo: conviene dejar 0.5 m o el 30% del requerido",
            "ok": "margen suficiente",
        }
        self.lbl_npsh.setStyleSheet(f"color:{colores.get(res.veredicto, estilo.color('secundario'))}")
        self.lbl_npsh.setToolTip("\n".join(res.desglose() + res.mensajes))
        self.lbl_npsh.setText(
            tr("Disponible <b>{res_npsh_disponibl:.2f} m</b> · requerido <b>{res_npsh_requerido:.2f} m</b> en el caudal más alto de la ficha ({caudal_1000:.1f} L/s) · margen <b>{res_margen:+.2f} m</b><br>{veredictos_get_res}").format(res_npsh_disponibl=res.npsh_disponible, res_npsh_requerido=res.npsh_requerido, caudal_1000=caudal * 1000, res_margen=res.margen, veredictos_get_res=veredictos.get(res.veredicto, ''))
        )

    def _pintar_avisos(self, avisos: List[str]):
        if not avisos:
            self.lbl_problemas.setStyleSheet(estilo.css("ok"))
            self.lbl_problemas.setText(tr("La curva es coherente."))
            return
        self.lbl_problemas.setStyleSheet(estilo.css("aviso"))
        self.lbl_problemas.setText(" · ".join(avisos[:3]))

    # -- catálogo ----------------------------------------------------------

    def _recargar_catalogo(self, *_a):
        """Rellena el desplegable: primero las suyas, luego las de fábrica por marca.

        Van separadas porque son cosas distintas: las suyas las tecleó usted de
        una ficha y las puede borrar; las de fábrica vienen con el plugin y se
        rehacen en cada arranque.
        """
        self.cmb_catalogo.clear()
        if self.catalogo is None or not self.catalogo.bombas:
            self.cmb_catalogo.addItem("(el catálogo está vacío)", None)
            self.cmb_catalogo.setEnabled(False)
            return
        self.cmb_catalogo.setEnabled(True)
        filtro = self.txt_filtro.text().strip().lower()
        propias = [b for b in self.catalogo.bombas if not b.de_fabrica]
        fabrica = [b for b in self.catalogo.bombas if b.de_fabrica]
        puestas = 0
        grupos = [("Mis bombas", propias)]
        marcas = {}
        for b in fabrica:
            marcas.setdefault(marca_de(b), []).append(b)
        for m in sorted(marcas, key=str.lower):
            grupos.append((f"Con el plugin · {m}", marcas[m]))
        for titulo, grupo in grupos:
            visibles = [b for b in grupo if _coincide(b, filtro)]
            if not visibles:
                continue
            self.cmb_catalogo.addItem(f"— {titulo} —", None)
            indice = self.cmb_catalogo.count() - 1
            modelo = self.cmb_catalogo.model()
            item = modelo.item(indice) if hasattr(modelo, "item") else None
            if item is not None:
                item.setEnabled(False)
            for bomba in visibles:
                etiqueta = bomba.nombre or "(sin nombre)"
                if bomba.puntos:
                    etiqueta += f" — {bomba.h0():.0f} m a cierre"
                if bomba.potencia_kw:
                    etiqueta += f", {bomba.potencia_kw:g} kW"
                self.cmb_catalogo.addItem(etiqueta, bomba.nombre)
                if bomba.ficha:
                    self.cmb_catalogo.setItemData(
                        self.cmb_catalogo.count() - 1, bomba.ficha, TOOLTIP
                    )
                puestas += 1
        if not puestas:
            self.cmb_catalogo.addItem(tr("(nada coincide con «{filtro}»)").format(filtro=filtro), None)

    def cargar_del_catalogo(self):
        nombre = self.cmb_catalogo.currentData()
        if not nombre or self.catalogo is None:
            return
        bomba = self.catalogo.buscar(nombre)
        if bomba is not None:
            self.poner_curva(bomba)
            self._refrescar()

    def guardar_en_catalogo(self):
        from ..gis import almacen

        curva = self.curva()
        if curva is None:
            self.lbl_problemas.setText(tr("No hay curva que guardar."))
            return
        if self.catalogo is None:
            from ..core.bomba import CatalogoBombas

            self.catalogo = CatalogoBombas()
        ok, mensaje = almacen.anadir_bomba(self.catalogo, curva)
        self.lbl_problemas.setStyleSheet(estilo.css("ok" if ok else "error"))
        self.lbl_problemas.setText(mensaje)
        self._recargar_catalogo()

    # -- lo que la ventana devuelve ---------------------------------------

    def altitud(self) -> float:
        return self.spn_altitud.value()

    def datos_succion(self) -> Tuple[float, float, float, float]:
        return (
            self.spn_succion.value(),
            self.spn_hf_succion.value(),
            self.spn_altitud.value(),
            self.spn_temp.value(),
        )


def _num(valor: float) -> str:
    if abs(valor) >= 100:
        return f"{valor:.1f}"
    if abs(valor) >= 1:
        return f"{valor:.2f}"
    return f"{valor:.4f}".rstrip("0").rstrip(".")


def _es_numero(texto: str) -> bool:
    try:
        uni.leer_numero(texto)
    except ValueError:
        return False
    return True
