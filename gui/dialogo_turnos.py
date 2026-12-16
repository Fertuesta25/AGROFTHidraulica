"""Ventana de los turnos de riego.

Arriba, los datos de operación —caudal disponible, jornada, hora de arranque y
tiempo de cambio—. A la izquierda, la tabla de subunidades con su turno, que se
puede cambiar a mano. A la derecha, el cronograma que sale de ese reparto y
los avisos.

La tabla de subunidades es editable a propósito: el reparto automático no sabe
que la subunidad 7 está al otro lado del río ni que la caseta de válvulas de
las subunidades 2 y 3 es la misma. Se propone, y el proyectista decide. Cada cambio
recalcula el cronograma al momento, para que se vea enseguida qué cuesta.

El cálculo está en `core.turnos`; aquí solo se recogen datos y se pintan
resultados.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum, qt
from ..core import turnos as nucleo
from . import estilo
from ..core.i18n import tr

#: En Qt6 estos viven en `QDialogButtonBox.StandardButton`, no en la clase.
BOTON_OK = buscar_enum(QDialogButtonBox, "Ok")
BOTON_CANCELAR = buscar_enum(QDialogButtonBox, "Cancel")

COLUMNAS = ["Unidad", "Subunidad", "Fundo", "Área (ha)", "Caudal (L/s)", "Exigencia (m)",
            "Ramal", "Turno"]
COL_TURNO = 7

#: cómo se agrupa, además de igualar el caudal (0.108)
CRITERIOS = (
    (nucleo.CRITERIO_CAUDAL, "Solo igualar el caudal"),
    (nucleo.CRITERIO_PRESION, "Presión parecida"),
    (nucleo.CRITERIO_POR_RAMAL, "Un turno por ramal"),
    (nucleo.CRITERIO_ENTRE_RAMALES, "Repartir entre ramales"),
)

CRONOGRAMA = ["Turno", "Riegan", "Área (ha)", "Caudal (L/s)", "Horas", "Horario"]

#: qué se reparte en turnos
UNIDADES = (("subunidad", "Por portalateral (área regada)"), ("sector", "Por subunidad"))


class DialogoTurnos(QDialog):
    """Reparte las subunidades en turnos y enseña el cronograma que sale."""

    def __init__(
        self,
        padre,
        sectores: List[nucleo.SectorRiego],
        caudal_max: float = 0.0,
        jornada: float = 20.0,
        tiempo_cambio: float = 0.0,
        emisores_sin_sector: Optional[List[str]] = None,
        dias: int = 1,
        subunidades: Optional[List[nucleo.SectorRiego]] = None,
        subunidades_sueltas: Optional[List[str]] = None,
        curva_bomba=None,
        agronomia: Optional[dict] = None,
    ):
        super().__init__(padre)
        self.curva_bomba = curva_bomba
        #: lo del diseño agronómico aceptado: {"jornada": h, "turnos": n,
        #: "tiempo": h por turno, "intervalo": días}. Vacío si no lo hay.
        self.agronomia = dict(agronomia or {})
        self.setWindowTitle(tr("Turnos de riego"))
        self.setMinimumSize(980, 560)
        # un turno junta subunidades de uno o más sectores; repartir sectores
        # enteros es el caso en que todas las de un sector van juntas
        self._listas = {"sector": list(sectores), "subunidad": list(subunidades or [])}
        self._sueltos = {"sector": list(emisores_sin_sector or []),
                         "subunidad": list(subunidades_sueltas or [])}
        inicial = "subunidad" if len(self._listas["subunidad"]) > 1 else "sector"
        self.sectores = self._listas[inicial]
        self._sin_sector = self._sueltos[inicial]
        self.plan: Optional[nucleo.Plan] = None
        self._pintando = False

        raiz = QVBoxLayout(self)
        self._dias_iniciales = max(1, int(dias or 1))
        raiz.addWidget(self._caja_datos(caudal_max, jornada, tiempo_cambio))

        divisor = QSplitter(qt("Horizontal"))
        divisor.addWidget(self._panel_sectores())
        divisor.addWidget(self._panel_cronograma())
        divisor.setStretchFactor(0, 3)
        divisor.setStretchFactor(1, 4)
        raiz.addWidget(divisor, 1)

        self.chk_calcular = QCheckBox(
            tr("Calcular la red turno por turno (cierra las subunidades que no riegan)")
        )
        self.chk_calcular.setChecked(True)
        self.chk_calcular.setToolTip(
            tr("Un cálculo por turno con la red recortada a las subunidades que riegan. "
            "Es lo que revela si un turno deja sin presión a una subunidad lejana.")
        )
        raiz.addWidget(self.chk_calcular)

        self.chk_color = QCheckBox()
        self.chk_color.setChecked(True)
        self.chk_color.setToolTip(
            tr("Por subunidad se pinta la capa de subunidades. Por portalateral se rehace "
            "la capa riego_subunidades (área regada por portalateral) con el turno de "
            "cada área y se pinta esa; el campo «turno» de cada subunidad lista los "
            "suyos (T1, T3)."))
        self._texto_color()
        raiz.addWidget(self.chk_color)

        botones = QDialogButtonBox(BOTON_OK | BOTON_CANCELAR)
        botones.button(BOTON_OK).setText(tr("Aplicar"))
        botones.button(BOTON_CANCELAR).setText(tr("Cancelar"))
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)

        # si la capa ya trae turnos (quizá editados a mano en QGIS), se empieza
        # por ellos; si no, por el reparto automático
        self._empezar()
        # la jornada, el ciclo y el horario no cambian el reparto, solo el
        # cronograma: se rehace al momento respetando la tabla. Salvo con el
        # objetivo «menor caudal», que reparte en los turnos que quepan
        for w in (self.spn_jornada, self.spn_dias, self.spn_cambio):
            w.valueChanged.connect(self._al_cambiar_horario)
        self.hora_inicio.timeChanged.connect(self.recalcular)
        # lo que decide el reparto lo rehace al momento (0.100): antes había que
        # pulsar «Repartir automáticamente» y cambiar de 9 a 4 turnos no hacía nada
        self.spn_caudal.valueChanged.connect(self._al_cambiar_reparto)
        self.chk_fijar.toggled.connect(self._al_fijar)
        self.spn_turnos.valueChanged.connect(self._al_cambiar_numero)
        self.chk_en_orden.toggled.connect(lambda _c: self.repartir())
        self._pintar_criterios()
        self.spn_jornada.valueChanged.connect(lambda _v: self._pintar_origen())
        self._pintar_origen()

    # ------------------------------------------------------------------
    # construcción
    # ------------------------------------------------------------------

    def _caja_datos(self, caudal_max, jornada, tiempo_cambio) -> QWidget:
        caja = QGroupBox(tr("Operación"))
        fila = QHBoxLayout(caja)

        izq = QFormLayout()
        self.spn_caudal = QDoubleSpinBox()
        self.spn_caudal.setRange(0.0, 100000.0)
        self.spn_caudal.setDecimals(2)
        self.spn_caudal.setSuffix(" L/s")
        self.spn_caudal.setValue(float(caudal_max))
        self.spn_caudal.setSpecialValueText(tr("sin límite"))
        self.spn_caudal.setToolTip(
            tr("El que puede dar la fuente o la bomba. Es el que decide cuántos "
            "turnos hacen falta.")
        )
        izq.addRow(tr("Caudal disponible"), self.spn_caudal)

        self.spn_jornada = QDoubleSpinBox()
        self.spn_jornada.setRange(1.0, 24.0)
        self.spn_jornada.setDecimals(1)
        self.spn_jornada.setSuffix(" h")
        self.spn_jornada.setValue(float(jornada))
        izq.addRow(tr("Jornada de riego"), self.spn_jornada)
        self.lbl_origen = QLabel()
        self.lbl_origen.setWordWrap(True)
        self.lbl_origen.setStyleSheet(estilo.css("secundario"))
        izq.addRow(self.lbl_origen)

        self.spn_dias = QSpinBox()
        self.spn_dias.setRange(1, 30)
        self.spn_dias.setValue(self._dias_iniciales)
        self.spn_dias.setSuffix(tr(" día(s)"))
        self.spn_dias.setToolTip(
            tr("Intervalo entre dos riegos de la misma subunidad (sale del diseño "
            "agronómico). Con más de un día, los turnos que no caben en la "
            "jornada pasan al día siguiente.")
        )
        izq.addRow(tr("Ciclo de riego"), self.spn_dias)
        fila.addLayout(izq)

        med = QFormLayout()
        self.hora_inicio = QTimeEdit()
        self.hora_inicio.setDisplayFormat("HH:mm")
        _poner_hora(self.hora_inicio, 5, 0)
        med.addRow(tr("Hora de arranque"), self.hora_inicio)

        self.spn_cambio = QDoubleSpinBox()
        self.spn_cambio.setRange(0.0, 12.0)
        self.spn_cambio.setDecimals(2)
        self.spn_cambio.setSuffix(" h")
        self.spn_cambio.setValue(float(tiempo_cambio))
        self.spn_cambio.setToolTip(
            tr("Lo que se tarda entre un turno y el siguiente: maniobra de "
            "válvulas o cambio de postura.")
        )
        med.addRow(tr("Tiempo de cambio"), self.spn_cambio)
        fila.addLayout(med)

        der = QFormLayout()
        self.cmb_unidad = QComboBox()
        for clave, texto in UNIDADES:
            if self._listas[clave]:
                self.cmb_unidad.addItem(texto, clave)
        self.cmb_unidad.setCurrentIndex(max(0, self.cmb_unidad.findData(self._unidad_inicial())))
        self.cmb_unidad.setToolTip(
            tr("Por subunidad: cada turno abre las válvulas de varias subunidades, y cada "
            "una riega entera. Por portalateral (área regada): se reparte el área que "
            "riega cada portalateral calculado desde la red, y los portalaterales de "
            "una misma subunidad pueden ir en turnos distintos."))
        self.cmb_unidad.currentIndexChanged.connect(lambda _i: self._al_cambiar_unidad())
        der.addRow(tr("Repartir"), self.cmb_unidad)
        self.cmb_objetivo = QComboBox()
        self.cmb_objetivo.addItem("Los turnos que pida el caudal disponible", nucleo.OBJETIVO_CAUDAL)
        self.cmb_objetivo.addItem("El menor caudal que quepa en la jornada",
                                  nucleo.OBJETIVO_MENOR_CAUDAL)
        self.cmb_objetivo.addItem("El mejor rendimiento de la bomba", nucleo.OBJETIVO_BOMBA)
        tiene_bep = bool(self.curva_bomba is not None and getattr(self.curva_bomba, "rendimientos", None))
        modelo = self.cmb_objetivo.model()
        try:
            modelo.item(2).setEnabled(tiene_bep)
        except AttributeError:
            pass
        self.cmb_objetivo.setToolTip(
            tr("Con el caudal disponible salen los menos turnos posibles. «El menor caudal» "
            "reparte en tantos turnos como quepan en la jornada y los días del ciclo: "
            "bomba, cabezal y matriz más chicos a cambio de más horas de riego. «El mejor "
            "rendimiento» busca el número de turnos cuyo caudal cae más cerca del punto de "
            "mejor rendimiento de la bomba (necesita la curva de rendimientos en su ficha)."))
        self.cmb_objetivo.currentIndexChanged.connect(lambda _i: self.repartir())
        der.addRow(tr("Objetivo"), self.cmb_objetivo)
        self.chk_fijar = QCheckBox(tr("Fijar el número de turnos"))
        self.chk_fijar.setToolTip(
            tr("Sin marcar, salen los turnos que hagan falta para no pasarse del "
            "caudal. Marcado, se reparte en los que usted diga y el caudal "
            "solo se equilibra.")
        )
        der.addRow(self.chk_fijar)
        self.spn_turnos = QSpinBox()
        self.spn_turnos.setRange(1, 99)
        self.spn_turnos.setValue(max(1, int(self.agronomia.get("turnos", 0) or 2)))
        self.spn_turnos.setEnabled(False)
        der.addRow(tr("Número de turnos"), self.spn_turnos)
        self.chk_fijar.toggled.connect(self.spn_turnos.setEnabled)
        self.chk_en_orden = QCheckBox(tr("Seguir el orden de las subunidades"))
        self.chk_en_orden.setToolTip(
            tr("Cada turno riega subunidades seguidas en el orden de la capa (el campo "
            "«orden», o S01, S02…): el turno 1 las primeras, el 2 las que vienen "
            "detrás. Sin marcar, el reparto busca igualar el caudal de los turnos "
            "sin mirar el orden.")
        )
        der.addRow(self.chk_en_orden)
        self.cmb_criterio = QComboBox()
        for clave, texto in CRITERIOS:
            self.cmb_criterio.addItem(texto, clave)
        self.cmb_criterio.setToolTip(
            tr("Además de igualar el caudal de los turnos:\n"
            "· Presión parecida: junta las de exigencia parecida (cota más alta y "
            "distancia por la conducción), para que las curvas del sistema de los "
            "turnos queden juntas y no haya que estrangular las cercanas.\n"
            "· Un turno por ramal: cada turno sale, en lo posible, de un solo ramal de "
            "la conducción: se abre un solo sector, pero ese ramal lleva todo el turno.\n"
            "· Repartir entre ramales: cada turno toma un poco de cada ramal: cada "
            "secundaria lleva menos caudal y sale más chica.\n"
            "El ramal es el tramo por el que sale del punto donde la conducción se "
            "divide por primera vez."))
        self.cmb_criterio.currentIndexChanged.connect(lambda _i: self.repartir())
        der.addRow(tr("Agrupar"), self.cmb_criterio)
        self.chk_por_lote = QCheckBox(tr("Turnos por fundo"))
        self.chk_por_lote.setToolTip(
            tr("Cada fundo reparte lo suyo en sus propios turnos y con su propio horario, "
            "como si tuviera su cabezal: el caudal disponible es el de cada fundo. "
            "Desmárquelo si todos comparten cabezal y caudal: entonces se reparte todo "
            "junto."))
        lotes = {s.lote for s in self.sectores}
        self.chk_por_lote.setChecked(len(lotes) > 1)
        self.chk_por_lote.setVisible(len(lotes) > 1)
        self.chk_por_lote.toggled.connect(self.repartir)
        der.addRow(self.chk_por_lote)
        fila.addLayout(der)

        botones = QVBoxLayout()
        self.btn_repartir = QPushButton(tr("Repartir automáticamente"))
        self.btn_repartir.clicked.connect(self.repartir)
        botones.addWidget(self.btn_repartir)
        self.btn_capa = QPushButton(tr("Leer los turnos de la capa"))
        self.btn_capa.setToolTip(
            tr("Usa el campo «turno» tal como está en la capa, por ejemplo si lo editó "
            "a mano en QGIS: el de la capa de subunidades, o el de «Área regada por "
            "portalateral» si reparte por portalateral. Los que no tengan turno quedan "
            "sin regar y se avisa."))
        self.btn_capa.clicked.connect(self.leer_de_la_capa)
        botones.addWidget(self.btn_capa)
        botones.addStretch(1)
        fila.addLayout(botones)
        return caja

    def _panel_sectores(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 6, 0)
        v.addWidget(QLabel(tr("Cambie el turno de una fila si quiere otro reparto:")))
        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(COLUMNAS)
        self.tabla.verticalHeader().setVisible(False)
        _estirar(self.tabla, 0)
        self.tabla.cellChanged.connect(self._al_editar)
        v.addWidget(self.tabla, 1)
        return w

    def _panel_cronograma(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 0, 0, 0)
        self.lbl_resumen = QLabel()
        self.lbl_resumen.setWordWrap(True)
        v.addWidget(self.lbl_resumen)

        self.tabla_crono = QTableWidget(0, len(CRONOGRAMA))
        self.tabla_crono.setHorizontalHeaderLabels(CRONOGRAMA)
        self.tabla_crono.verticalHeader().setVisible(False)
        _estirar(self.tabla_crono, 1)
        v.addWidget(self.tabla_crono, 1)

        self.lbl_avisos = QLabel()
        self.lbl_avisos.setWordWrap(True)
        self.lbl_avisos.setStyleSheet(estilo.css("aviso"))
        v.addWidget(self.lbl_avisos)
        return w

    # ------------------------------------------------------------------
    # cálculo
    # ------------------------------------------------------------------

    def _comunes(self) -> dict:
        hora = self.hora_inicio.time()
        return dict(
            caudal_max=self.spn_caudal.value(),
            jornada=self.spn_jornada.value(),
            hora_inicio=hora.hour() + hora.minute() / 60.0,
            tiempo_cambio=self.spn_cambio.value(),
            emisores_sin_sector=self._sin_sector,
            dias=self.spn_dias.value(),
            por_lote=self.por_lote(),
            unidad=self.unidad(),
        )

    def _pintar_origen(self):
        """De dónde salen la jornada y el ciclo, y si se apartan del diseño."""
        jornada = float(self.agronomia.get("jornada", 0) or 0)
        if jornada <= 0:
            self.lbl_origen.setText(tr("Sin diseño agronómico aceptado: jornada de los "
                                    "parámetros del proyecto."))
            return
        texto = tr("Diseño agronómico: {jornada:g} h de jornada").format(jornada=jornada)
        turnos = int(self.agronomia.get("turnos", 0) or 0)
        tiempo = float(self.agronomia.get("tiempo", 0) or 0)
        if turnos:
            texto += tr(", {turnos} turno(s)").format(turnos=turnos)
            if tiempo:
                texto += tr(" de {tiempo:.2f} h").format(tiempo=tiempo)
        intervalo = self.agronomia.get("intervalo")
        if intervalo:
            texto += tr(", riego cada {float_intervalo:g} día(s)").format(float_intervalo=float(intervalo))
        if abs(self.spn_jornada.value() - jornada) > 0.05:
            texto += (tr(". <b>Aquí la jornada es {spn_jornada_value:g} h</b>: los turnos se reparten con esta, el diseño agronómico no cambia").format(spn_jornada_value=self.spn_jornada.value()))
        self.lbl_origen.setText(texto + ".")

    def _al_cambiar_reparto(self, *_a):
        """El caudal disponible decide cuántos turnos: sin número fijo, se reparte
        de nuevo; con número fijo, solo cambia lo que se avisa."""
        if self.chk_fijar.isChecked():
            self.recalcular()
        else:
            self.repartir()

    def _al_cambiar_horario(self, *_a):
        if self.objetivo() == nucleo.OBJETIVO_MENOR_CAUDAL and not self.chk_fijar.isChecked():
            self.repartir()
        else:
            self.recalcular()

    def _al_fijar(self, marcado: bool):
        """Al fijar, el número parte de los turnos de ahora (y no cambia nada
        hasta que se toque); al soltarlo, salen los que pida el objetivo."""
        if marcado:
            actuales = len(self.plan.turnos) if self.plan is not None else 0
            if actuales:
                self.spn_turnos.blockSignals(True)
                self.spn_turnos.setValue(actuales)
                self.spn_turnos.blockSignals(False)
            return
        self.repartir()

    def _al_cambiar_numero(self, *_a):
        if self.chk_fijar.isChecked():
            self.repartir()

    def objetivo(self) -> str:
        return self.cmb_objetivo.currentData() or nucleo.OBJETIVO_CAUDAL

    def criterio(self) -> str:
        return self.cmb_criterio.currentData() or nucleo.CRITERIO_CAUDAL

    def _pintar_criterios(self):
        """Los de ramal solo si la conducción se divide; con «seguir el orden»
        manda el orden."""
        con_ramales = nucleo.hay_ramales(self.sectores)
        modelo = self.cmb_criterio.model()
        for i in range(self.cmb_criterio.count()):
            clave = self.cmb_criterio.itemData(i)
            if clave in (nucleo.CRITERIO_POR_RAMAL, nucleo.CRITERIO_ENTRE_RAMALES):
                try:
                    modelo.item(i).setEnabled(con_ramales)
                except AttributeError:
                    pass
        if not con_ramales and self.criterio() in (nucleo.CRITERIO_POR_RAMAL,
                                                   nucleo.CRITERIO_ENTRE_RAMALES):
            self.cmb_criterio.blockSignals(True)
            self.cmb_criterio.setCurrentIndex(0)
            self.cmb_criterio.blockSignals(False)
        self.cmb_criterio.setEnabled(not self.chk_en_orden.isChecked())

    def repartir(self, *_a):
        """Reparto automático: se tira lo que hubiera en la columna «Turno»."""
        fijos = self.spn_turnos.value() if self.chk_fijar.isChecked() else 0
        textos = []
        if not fijos and self.objetivo() != nucleo.OBJETIVO_CAUDAL:
            fijos, textos = nucleo.elegir_turnos(self.sectores, self.objetivo(),
                                                 self.curva_bomba, **self._comunes())
        self._pintar_criterios()
        self.plan = nucleo.planificar(
            self.sectores,
            turnos_fijos=fijos,
            en_orden=self.chk_en_orden.isChecked(),
            criterio=self.criterio(),
            **self._comunes(),
        )
        if not self.chk_en_orden.isChecked() and self.criterio() != nucleo.CRITERIO_CAUDAL:
            self.plan.mensajes.append(self._texto_criterio())
        self.plan.mensajes = list(textos) + list(self.plan.mensajes)
        turnos_agro = int(self.agronomia.get("turnos", 0) or 0)
        if turnos_agro and len(self.plan.turnos) != turnos_agro and not fijos:
            self.plan.mensajes.append(
                tr("El diseño agronómico pide {turnos_agro} turno(s); con el caudal disponible salen {len_self_plan_turn}. Para repartir en los del diseño, marque «Fijar el número de turnos».").format(turnos_agro=turnos_agro, len_self_plan_turn=len(self.plan.turnos)))
        self._pintar_todo()

    def turnos_en_la_capa(self) -> int:
        """Cuántas unidades de la lista actual traen turno de la capa."""
        return sum(1 for s in self.sectores if int(getattr(s, "turno", 0) or 0) > 0)

    def _empezar(self):
        self.btn_capa.setEnabled(self.turnos_en_la_capa() > 0)
        if self.turnos_en_la_capa():
            self.leer_de_la_capa()
        else:
            self.repartir()

    def leer_de_la_capa(self, *_a):
        """El reparto que dice el campo «turno» de la capa, sin tocarlo."""
        asignacion = {s.id: int(getattr(s, "turno", 0) or 0) for s in self.sectores}
        con = sum(1 for n in asignacion.values() if n > 0)
        if not con:
            self.repartir()
            return
        self.plan = nucleo.planificar(self.sectores, asignacion=asignacion, **self._comunes())
        palabra = self.plan.palabra()
        self.plan.mensajes.insert(
            0, tr("Turnos leídos del campo «turno» de la capa: {con} de {len_asignacion} {palabra} en {len_self_plan_turn} turno(s). «Repartir automáticamente» los rehace.").format(con=con, len_asignacion=len(asignacion), palabra=palabra, len_self_plan_turn=len(self.plan.turnos)))
        self._pintar_todo()

    def recalcular(self, *_a):
        """Recalcula respetando los turnos que hay ahora mismo en la tabla."""
        self.plan = nucleo.planificar(
            self.sectores, asignacion=self._asignacion_de_la_tabla(), **self._comunes()
        )
        self._pintar_cronograma()

    def _asignacion_de_la_tabla(self) -> Dict[str, int]:
        salida: Dict[str, int] = {}
        for fila in range(self.tabla.rowCount()):
            celda = self.tabla.item(fila, COL_TURNO)
            if celda is None:
                continue
            texto = "".join(c for c in celda.text() if c.isdigit())
            salida[self.sectores[fila].id] = int(texto) if texto else 0
        return salida

    def _al_editar(self, _fila, columna):
        if self._pintando or columna != COL_TURNO:
            return
        self.recalcular()

    def _texto_criterio(self) -> str:
        """Qué dio el criterio: la dispersión de exigencia en los turnos o cuánto
        lleva cada ramal en el peor turno."""
        plan = self.plan
        por_id = {s.id: s for s in self.sectores}
        if plan is None or not plan.turnos:
            return ""
        if self.criterio() == nucleo.CRITERIO_PRESION:
            rangos = []
            for t in plan.turnos:
                e = [por_id[x].exigencia for x in t.sectores if x in por_id]
                if e:
                    rangos.append(max(e) - min(e))
            return (tr("Presión parecida: en cada turno la exigencia varía como mucho {max_rangos_default:.1f} m (cota más alta + 1.5 m por cada 100 m de conducción).").format(max_rangos_default=max(rangos, default=0)))
        picos: Dict[str, float] = {}
        for t in plan.turnos:
            por_r: Dict[str, float] = {}
            for x in t.sectores:
                s = por_id.get(x)
                if s is not None and s.ramal and s.ramal != nucleo.TRONCO:
                    por_r[s.ramal] = por_r.get(s.ramal, 0.0) + s.caudal_ls
            for r, v in por_r.items():
                picos[r] = max(picos.get(r, 0.0), v)
        texto = ", ".join(f"{r} {v:.2f} L/s" for r, v in sorted(picos.items()))
        nombre = ("Un turno por ramal" if self.criterio() == nucleo.CRITERIO_POR_RAMAL
                  else "Repartir entre ramales")
        return tr("{nombre}: el caudal mayor que lleva cada ramal en algún turno es {texto}.").format(nombre=nombre, texto=texto)

    # ------------------------------------------------------------------
    # pintado
    # ------------------------------------------------------------------

    def _pintar_todo(self):
        self._pintando = True
        try:
            asignacion = self.plan.asignacion() if self.plan else {}
            self.tabla.setRowCount(len(self.sectores))
            for fila, s in enumerate(self.sectores):
                self._celda(fila, 0, s.etiqueta, editable=False)
                self._celda(fila, 1, s.sector or (s.etiqueta if self.unidad() == "sector"
                                                  else ""), editable=False)
                self._celda(fila, 2, s.lote, editable=False)
                self._celda(fila, 3, f"{s.area_ha:.2f}", editable=False)
                self._celda(fila, 4, f"{s.caudal_ls:.2f}", editable=False)
                self._celda(fila, 5, f"{s.exigencia:.1f}" if s.ramal else "", editable=False)
                self._celda(fila, 6, s.ramal, editable=False)
                numero = asignacion.get(s.id, 0)
                self._celda(fila, COL_TURNO, str(numero) if numero else "")
        finally:
            self._pintando = False
        self._pintar_cronograma()

    def _celda(self, fila, columna, texto, editable=True):
        item = QTableWidgetItem(texto)
        if not editable:
            marca = buscar_enum(QTableWidgetItem, "ItemIsEditable")
            if marca is not None:
                try:
                    item.setFlags(item.flags() & ~marca)
                except (TypeError, AttributeError):
                    pass
        self.tabla.setItem(fila, columna, item)

    def _pintar_cronograma(self):
        plan = self.plan
        if plan is None:
            return
        filas = plan.filas()
        self.tabla_crono.setRowCount(len(filas))
        for i, fila in enumerate(filas):
            for j, texto in enumerate(fila):
                self.tabla_crono.setItem(i, j, QTableWidgetItem(texto))

        self.lbl_resumen.setText(
            f"<b>{plan.resumen()}</b><br>"
            + "<br>".join(plan.mensajes)
        )
        self.lbl_avisos.setText("<br>".join(f"⚠ {a}" for a in plan.alertas))

    # ------------------------------------------------------------------
    # lo que se lleva el plugin
    # ------------------------------------------------------------------

    def asignacion(self) -> Dict[str, int]:
        return self.plan.asignacion() if self.plan else {}

    def _unidad_inicial(self) -> str:
        return "subunidad" if self.sectores is self._listas["subunidad"] else "sector"

    def unidad(self) -> str:
        """«subunidad» o «sector»: lo que se reparte en turnos."""
        return self.cmb_unidad.currentData() or self._unidad_inicial()

    def _al_cambiar_unidad(self):
        clave = self.unidad()
        self.sectores = self._listas[clave]
        self._sin_sector = self._sueltos[clave]
        lotes = {s.lote for s in self.sectores}
        self.chk_por_lote.setHidden(len(lotes) <= 1)
        self._texto_color()
        self._empezar()

    def _texto_color(self):
        capa = ("«Área regada por portalateral»" if self.unidad() == "subunidad"
                else "de subunidades")
        self.chk_color.setText(tr("Pintar por turno la capa {capa}").format(capa=capa))

    def por_lote(self) -> bool:
        return self.chk_por_lote.isChecked() and len({s.lote for s in self.sectores}) > 1

    def calcular_por_turno(self) -> bool:
        return self.chk_calcular.isChecked()

    def pintar_por_turno(self) -> bool:
        return self.chk_color.isChecked()


def _poner_hora(widget, hora: int, minuto: int) -> None:
    from qgis.PyQt.QtCore import QTime

    widget.setTime(QTime(hora, minuto))


def _estirar(tabla: QTableWidget, columna: int) -> None:
    """La columna que lleva el texto largo se estira; el resto, al contenido."""
    cabecera = tabla.horizontalHeader()
    estirar = buscar_enum(type(cabecera), "Stretch")
    contenido = buscar_enum(type(cabecera), "ResizeToContents")
    if estirar is None or contenido is None:
        return
    try:
        cabecera.setStretchLastSection(False)
        for i in range(tabla.columnCount()):
            cabecera.setSectionResizeMode(i, estirar if i == columna else contenido)
    except (AttributeError, TypeError):
        pass
