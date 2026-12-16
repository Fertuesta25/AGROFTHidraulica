"""Lo que se pregunta antes de armar el plano del proyecto."""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..compat import buscar_enum
from ..core import plano as plano_mod
from . import estilo
from ..core.i18n import tr


class DialogoPlano(QDialog):
    def __init__(self, padre, titulo: str = "", autor: str = "", papel: str = "A3",
                 con_perfil: bool = True, hay_resultados: bool = True, lamina: str = "1 de 1",
                 con_rotulos: bool = True, hay_agronomia: bool = False,
                 con_agronomia: bool = True, hay_turnos: bool = False,
                 con_programacion: bool = True, con_diseno: bool = True,
                 compacto: bool = True, con_mapa_turnos: bool = True, membrete=None,
                 con_membrete: bool = False):
        super().__init__(padre)
        self.setWindowTitle(tr("Plano del proyecto"))
        self.setMinimumWidth(480)
        self.resize(540, 760)
        externo = QVBoxLayout(self)
        contenido = QWidget()
        v = QVBoxLayout(contenido)
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setWidget(contenido)
        externo.addWidget(desplazable)
        intro = QLabel(
            tr("Arma una composición de impresión con la planta de la red a escala "
            "normalizada, la leyenda, el cuadro de tuberías, el norte, la escala "
            "gráfica, el cajetín y, si se pide, el perfil desde la fuente hasta el "
            "nodo crítico. Se abre en el diseñador de QGIS para retocarla y "
            "exportarla a PDF.")
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        f = QFormLayout()
        self.txt_titulo = QLineEdit(titulo)
        f.addRow(tr("Proyecto:"), self.txt_titulo)
        self.txt_autor = QLineEdit(autor)
        f.addRow(tr("Proyectista:"), self.txt_autor)
        self.cmb_papel = QComboBox()
        self.cmb_papel.addItem("Automático: el más chico en que se lee impreso", plano_mod.AUTOMATICO)
        for nombre, (ancho, alto) in plano_mod.PAPELES.items():
            self.cmb_papel.addItem(f"{nombre} apaisado ({ancho:.0f} × {alto:.0f} mm)", nombre)
        i = self.cmb_papel.findData(papel)
        self.cmb_papel.setCurrentIndex(max(0, i))
        f.addRow(tr("Papel:"), self.cmb_papel)
        self.txt_lamina = QLineEdit(lamina)
        f.addRow(tr("Lámina:"), self.txt_lamina)
        self.chk_rotulos = QCheckBox(tr("Rótulos de obra: tuberías, válvulas, subunidades y laterales"))
        self.chk_rotulos.setChecked(con_rotulos)
        self.chk_rotulos.setToolTip(
            tr("Tuberías «160/5-160m» (diámetro/clase-longitud); válvula «V-1» con la presión "
            "aguas abajo en un triángulo; en cada subunidad, el turno en un rectángulo, el "
            "área, el caudal en un círculo y el número de laterales; y con una flecha el "
            "detalle de los laterales. Quedan en las capas «Plano · rótulos» y «Plano · "
            "flechas»: se pueden mover a mano antes de imprimir."))
        f.addRow(self.chk_rotulos)
        self.chk_perfil = QCheckBox(tr("Perfil longitudinal hasta el nodo crítico"))
        self.chk_perfil.setChecked(con_perfil and hay_resultados)
        self.chk_perfil.setEnabled(hay_resultados)
        f.addRow(self.chk_perfil)
        self.chk_agronomia = QCheckBox(tr("Cuadro de diseño agronómico"))
        self.chk_agronomia.setChecked(con_agronomia and hay_agronomia)
        self.chk_agronomia.setEnabled(hay_agronomia)
        self.chk_agronomia.setToolTip(
            tr("El resumen del diseño agronómico aceptado (cultivo, necesidades, suelo, "
            "emisor y operación) en una columna junto al mapa.") if hay_agronomia else
            tr("Hace falta aceptar el diseño agronómico."))
        f.addRow(self.chk_agronomia)
        self.chk_programacion = QCheckBox(tr("Cuadro de programación de riego"))
        self.chk_programacion.setChecked(con_programacion and hay_turnos)
        self.chk_programacion.setEnabled(hay_turnos)
        self.chk_programacion.setToolTip(
            tr("Por turno: las subunidades con su área y caudal, la velocidad de aplicación, "
            "el cultivo, el emisor, el volumen y el tiempo de riego, con el total del "
            "proyecto.") if hay_turnos else tr("Hace falta repartir los turnos de riego."))
        f.addRow(self.chk_programacion)
        self.chk_diseno = QCheckBox(tr("Cuadro de diseño hidráulico de las subunidades"))
        self.chk_diseno.setChecked(con_diseno and hay_resultados)
        self.chk_diseno.setEnabled(hay_resultados)
        self.chk_diseno.setToolTip(
            tr("Por subunidad: longitud, F de Christiansen, caudal y pérdida del lateral y "
            "del portalateral, caudal medio del emisor, presión mínima, ΔH admisible y "
            "presiones a la entrada del lateral y en la válvula.") if hay_resultados else
            tr("Hace falta calcular la red."))
        f.addRow(self.chk_diseno)
        self.chk_compacto = QCheckBox(tr("Cuadros compactos"))
        self.chk_compacto.setChecked(compacto)
        self.chk_compacto.setToolTip(
            tr("La programación con un renglón por turno (las subunidades como «S01 a S08») y "
            "el diseño hidráulico con lo que es igual en todas las subunidades en una línea "
            "aparte y el resto en dos columnas. Sin marcar, una fila por subunidad, como en "
            "una lámina de proyecto completa."))
        f.addRow(self.chk_compacto)
        self.chk_mapa_turnos = QCheckBox(tr("Plano pequeño de turnos, con sus colores"))
        self.chk_mapa_turnos.setChecked(con_mapa_turnos and hay_turnos)
        self.chk_mapa_turnos.setEnabled(hay_turnos)
        self.chk_mapa_turnos.setToolTip(
            tr("Las subunidades pintadas con el color de su turno y la matriz en gris, junto a "
            "la programación de riego, con una leyenda de las subunidades de cada turno."))
        f.addRow(self.chk_mapa_turnos)
        for chk in (self.chk_programacion, self.chk_diseno):
            chk.toggled.connect(self._habilitar)
        nota_cuadros = QLabel(
            tr("Los cuadros van bajo el mapa si caben con letra legible; si no, en una hoja "
            "más de la misma composición."))
        nota_cuadros.setWordWrap(True)
        nota_cuadros.setStyleSheet(estilo.css("tenue"))
        f.addRow(nota_cuadros)
        v.addLayout(f)
        v.addWidget(self._grupo_membrete(membrete, con_membrete))
        if not hay_resultados:
            nota = QLabel(tr("La red no está calculada: el plano sale sin perfil."))
            nota.setStyleSheet(estilo.css("aviso"))
            v.addWidget(nota)
        caja = QDialogButtonBox(
            buscar_enum(QDialogButtonBox, "Ok") | buscar_enum(QDialogButtonBox, "Cancel")
        )
        caja.accepted.connect(self.accept)
        caja.rejected.connect(self.reject)
        externo.addWidget(caja)
        self._habilitar()

    def _habilitar(self, *_):
        hay = self.chk_programacion.isChecked() or self.chk_diseno.isChecked()
        self.chk_compacto.setEnabled(hay)
        self.chk_mapa_turnos.setEnabled(self.chk_programacion.isChecked()
                                        and self.chk_programacion.isEnabled())

    def _grupo_membrete(self, m, activo: bool) -> QGroupBox:
        """El membrete académico: institución, curso, docente e integrantes."""
        from ..core.plano import Membrete

        m = m or Membrete()
        g = QGroupBox(tr("Membrete académico (en lugar del cajetín simple)"))
        g.setCheckable(True)
        g.setChecked(bool(activo))
        f = QFormLayout(g)
        self.txt_institucion = QLineEdit(m.institucion)
        self.txt_institucion.setPlaceholderText("Universidad Nacional Agraria La Molina")
        f.addRow(tr("Institución:"), self.txt_institucion)
        self.txt_escuela = QLineEdit(m.escuela)
        self.txt_escuela.setPlaceholderText("Escuela de Posgrado")
        f.addRow(tr("Escuela:"), self.txt_escuela)
        self.txt_programa = QLineEdit(m.programa)
        self.txt_programa.setPlaceholderText("Maestría en Riego y Drenaje")
        f.addRow(tr("Programa:"), self.txt_programa)
        self.txt_curso = QLineEdit(m.curso)
        f.addRow(tr("Curso:"), self.txt_curso)
        self.txt_docente = QLineEdit(m.docente)
        f.addRow(tr("Docente:"), self.txt_docente)
        self.txt_titulo_plano = QLineEdit(m.titulo_plano)
        f.addRow(tr("Título del plano:"), self.txt_titulo_plano)
        self.txt_integrantes = QPlainTextEdit("\n".join(m.integrantes))
        self.txt_integrantes.setPlaceholderText(tr("Un integrante por línea"))
        self.txt_integrantes.setFixedHeight(90)
        f.addRow(tr("Integrantes:"), self.txt_integrantes)
        fila = QHBoxLayout()
        self.txt_logo = QLineEdit(m.logo)
        self.txt_logo.setPlaceholderText(tr("Imagen del escudo o logo (PNG, JPG o SVG)"))
        boton = QPushButton("…")
        boton.setFixedWidth(30)
        boton.clicked.connect(self._elegir_logo)
        fila.addWidget(self.txt_logo)
        fila.addWidget(boton)
        f.addRow(tr("Logo:"), fila)
        self.grp_membrete = g
        return g

    def _elegir_logo(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, tr("Logo del membrete"), self.txt_logo.text(),
            tr("Imágenes (*.png *.jpg *.jpeg *.svg)"))
        if ruta:
            self.txt_logo.setText(ruta)

    def membrete(self):
        from ..core.plano import Membrete

        return Membrete(
            institucion=self.txt_institucion.text().strip(),
            escuela=self.txt_escuela.text().strip(),
            programa=self.txt_programa.text().strip(),
            curso=self.txt_curso.text().strip(),
            docente=self.txt_docente.text().strip(),
            integrantes=[x.strip() for x in self.txt_integrantes.toPlainText().splitlines()
                         if x.strip()],
            titulo_plano=self.txt_titulo_plano.text().strip() or "PLANO DEL PROYECTO",
            logo=self.txt_logo.text().strip())

    def opciones(self) -> dict:
        return {
            "titulo": self.txt_titulo.text().strip() or "Proyecto de riego",
            "autor": self.txt_autor.text().strip(),
            "papel": self.cmb_papel.currentData() or plano_mod.AUTOMATICO,
            "rotulos": self.chk_rotulos.isChecked(),
            "lamina": self.txt_lamina.text().strip() or "1 de 1",
            "perfil": self.chk_perfil.isChecked() and self.chk_perfil.isEnabled(),
            "agronomia": self.chk_agronomia.isChecked() and self.chk_agronomia.isEnabled(),
            "programacion": (self.chk_programacion.isChecked()
                             and self.chk_programacion.isEnabled()),
            "diseno": self.chk_diseno.isChecked() and self.chk_diseno.isEnabled(),
            "compacto": self.chk_compacto.isChecked(),
            "mapa_turnos": self.chk_mapa_turnos.isChecked() and self.chk_mapa_turnos.isEnabled(),
            "membrete": self.grp_membrete.isChecked(),
        }
