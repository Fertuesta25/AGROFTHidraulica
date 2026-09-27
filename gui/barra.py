"""Barra de herramientas del plugin.

El catálogo de acciones es una lista de datos, no código: cada entrada dice
cómo se llama, qué icono lleva, en qué menú vive y si activa una herramienta
del mapa. `BarraHidraulica` la recorre y arma la barra; el plugin solo escucha
una señal —`pedida(clave)`— y despacha.

Ese reparto es lo que permite probar el catálogo sin abrir QGIS: que ninguna
clave esté repetida, que todos los iconos existan en disco y que cada acción
tenga quien la atienda son pruebas que corren en un segundo.

La barra lleva las siete herramientas de dibujo sueltas —son las que se usan
con la mano en el ratón— y agrupa el resto en tres menús, para no ocupar media
pantalla de iconos.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional

from qgis.PyQt.QtCore import QObject, QSize, pyqtSignal
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QMenu, QToolButton

from ..compat import QAction, vivo

DIR_ICONOS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "iconos"
)


@dataclass(frozen=True)
class Accion:
    """Una entrada de la barra.

    `herramienta=True` marca las que dejan el ratón esperando un clic en el
    mapa: van en un grupo exclusivo, de modo que activar una desmarca la
    anterior y el usuario siempre ve cuál está en curso.
    """

    clave: str
    titulo: str
    icono: str
    ayuda: str = ""
    grupo: str = ""
    herramienta: bool = False
    separador: bool = False


# grupo -> (título del menú, icono del botón)
GRUPOS = {
    "proyecto": ("Proyecto", "capas"),
    "edicion": ("Edición de la red", "longitud"),
    "analisis": ("Análisis", "calcular"),
}


ACCIONES: List[Accion] = [
    # --- panel -------------------------------------------------------------
    Accion(
        "panel",
        "Panel de AGROFT Hidráulica",
        "panel",
        "Muestra u oculta el panel con los parámetros de dibujo y de cálculo.",
    ),
    # --- dibujo, sueltas en la barra ---------------------------------------
    Accion(
        "sector",
        "Dibujar sector de riego",
        "sector",
        "Traza el lindero de la unidad de riego. Recorta los laterales.",
        herramienta=True,
        separador=True,
    ),
    Accion(
        "sectorizar",
        "Sectorizar un lote",
        "sectorizar",
        "Parte un sector grande en sectores de riego con una rejilla alineada "
        "con la línea de referencia que se dibuje.",
        herramienta=True,
    ),
    Accion(
        "siembra",
        "Líneas y plantas del cultivo",
        "siembra",
        "Traza el marco de plantación dentro de un sector, alineado con la "
        "línea de referencia que se dibuje.",
        herramienta=True,
    ),
    Accion(
        "lateral",
        "Dibujar lateral",
        "lateral",
        "Lateral con sus emisores al espaciamiento del panel.",
        herramienta=True,
    ),
    Accion(
        "portalateral",
        "Dibujar portalateral",
        "portalateral",
        "Portalateral con sus salidas y los laterales que cuelgan de cada una.",
        herramienta=True,
    ),
    Accion(
        "tuberia",
        "Dibujar tubería de conducción",
        "tuberia",
        "Matriz, secundaria o impulsión: una tubería sin emisores.",
        herramienta=True,
    ),
    Accion(
        "emisor",
        "Colocar emisor suelto",
        "emisor",
        "Un emisor aislado, fuera de un lateral.",
        herramienta=True,
    ),
    Accion(
        "fuente",
        "Colocar reservorio",
        "reservorio",
        "Reservorio, canal o cisterna: el origen del agua por gravedad.",
        herramienta=True,
    ),
    Accion(
        "tanque",
        "Colocar tanque",
        "tanque",
        "Depósito con nivel: un clic donde está. Se le piden los niveles y el "
        "diámetro, y sale en el .INP como TANK.",
        herramienta=True,
    ),
    Accion(
        "valvula",
        "Dibujar válvula",
        "valvula",
        "Dos clics sobre la tubería que regula: en EPANET la válvula es un "
        "tramo, no un nodo. PRV, PSV, PBV, FCV, TCV, GPV o PCV.",
        herramienta=True,
    ),
    Accion(
        "bomba",
        "Dibujar bomba",
        "bomba",
        "Dos clics: succión e impulsión. Lleva la curva H-Q del panel.",
        herramienta=True,
    ),
    # --- proyecto ----------------------------------------------------------
    Accion(
        "crear_capas",
        "Crear capas del proyecto…",
        "capas",
        "Crea red_nodos, red_tramos y riego_sectores en un GeoPackage.",
        grupo="proyecto",
        separador=True,
    ),
    Accion(
        "crear_sectores",
        "Crear capa de sectores",
        "sector",
        "Añade riego_sectores a un proyecto que ya tenía las otras dos capas.",
        grupo="proyecto",
    ),
    Accion(
        "sanear",
        "Sanear topología (nodo_ini / nodo_fin)",
        "sanear",
        "Rellena identificadores, extremos y longitudes a partir del dibujo.",
        grupo="proyecto",
    ),
    Accion(
        "cotas",
        "Muestrear cotas en los nodos",
        "cotas",
        "Toma la cota de cada nodo del modelo de elevación elegido en el panel.",
        grupo="proyecto",
    ),
    Accion(
        "enganche",
        "Comprobar autoensamblado",
        "enganche",
        "Informa de si el enganche quedó activo sobre las capas del plugin.",
        grupo="proyecto",
    ),
    Accion(
        "agronomia",
        "Diseño agronómico…",
        "agronomia",
        "De la ETo y el Kc al caudal del emisor, el tiempo de riego y los turnos.",
        grupo="proyecto",
    ),
    Accion(
        "ficha_bomba",
        "Curva de la bomba desde ficha técnica…",
        "bomba",
        "Tabla con los puntos de la ficha del fabricante, su rendimiento y su NPSH.",
        grupo="proyecto",
    ),
    Accion(
        "formularios",
        "Mejorar formularios de edición",
        "formulario",
        "Pestañas, alias y unidades en el formulario de atributos de las capas.",
        grupo="proyecto",
    ),
    # --- edición -----------------------------------------------------------
    Accion(
        "emisores",
        "Cambiar emisores por sector…",
        "emisores_sector",
        "Cambia el modelo o el caudal de todos los emisores de un sector.",
        grupo="edicion",
    ),
    Accion(
        "longitud",
        "Ajustar longitud del tramo…",
        "longitud",
        "Estira o acorta el tramo seleccionado arrastrando lo que cuelga de él.",
        grupo="edicion",
    ),
    Accion(
        "repetir",
        "Repetir lateral…",
        "repetir",
        "Copia el lateral seleccionado N veces a lo largo del portalateral.",
        grupo="edicion",
    ),
    Accion(
        "borrar_lateral",
        "Borrar lateral completo",
        "borrar",
        "Clic en un tramo: borra el lateral entero con sus emisores.",
        grupo="edicion",
        herramienta=True,
    ),
    Accion(
        "invertir",
        "Invertir sentido del tramo",
        "invertir",
        "Clic en un tramo: intercambia nodo inicial y final, y da la vuelta al dibujo.",
        grupo="edicion",
        herramienta=True,
    ),
    Accion(
        "partir",
        "Partir tramo",
        "partir",
        "Clic sobre una tubería: inserta un nodo ahí y la parte en dos.",
        grupo="edicion",
        herramienta=True,
    ),
    Accion(
        "unir",
        "Unir tramos en un nodo",
        "unir",
        "Clic en un nodo de paso: funde los dos tramos que se tocan en él.",
        grupo="edicion",
        herramienta=True,
    ),
    # --- análisis ----------------------------------------------------------
    Accion(
        "verificar",
        "Verificar red",
        "verificar",
        "Lista los problemas de topología y de datos, y lleva a cada uno.",
        grupo="analisis",
    ),
    Accion(
        "dimensionar",
        "Predimensionar por velocidad",
        "dimensionar",
        "Asigna a cada tubería el diámetro del catálogo que cumple la velocidad.",
        grupo="analisis",
    ),
    Accion(
        "calcular_interno",
        "Calcular (solver interno)",
        "calcular",
        "Resuelve la red ramificada sin salir de QGIS.",
        grupo="analisis",
    ),
    Accion(
        "calcular_epanet",
        "Calcular con EPANET",
        "epanet",
        "Resuelve con el motor EPANET instalado.",
        grupo="analisis",
    ),
    Accion(
        "comparar",
        "Comparar DDA y PDA",
        "comparar",
        "Calcula la red por demanda y dependiente de la presión, y dice por "
        "sector cuánto caudal deja de entregar cuando la presión no alcanza.",
        grupo="analisis",
    ),
    Accion(
        "turnos",
        "Turnos de riego por sectores…",
        "turnos",
        "Reparte los sectores en turnos que quepan en el caudal disponible, "
        "da el cronograma y calcula la red turno por turno.",
        grupo="analisis",
    ),
    Accion(
        "perfil",
        "Perfil longitudinal",
        "perfil",
        "Clic en un tramo: terreno y línea piezométrica desde la fuente hasta él.",
        grupo="analisis",
        herramienta=True,
    ),
    Accion(
        "capas_resultados",
        "Capas de resultados…",
        "resultados",
        "Rehace el grupo «Resultados» con presión, velocidad, gradiente y caudal.",
        grupo="analisis",
    ),
    Accion(
        "etiquetas",
        "Etiquetas y sentido del flujo…",
        "etiquetas",
        "Escribe caudal, velocidad o presión sobre los elementos del grupo "
        "«Resultados», y añade la flecha del sentido del flujo.",
        grupo="analisis",
    ),
    Accion(
        "quitar_resultados",
        "Cerrar las capas de resultados",
        "resultados_off",
        "Quita el grupo «Resultados» del panel de capas. No borra ningún dato.",
        grupo="analisis",
    ),
    Accion(
        "adt",
        "Calcular ADT",
        "adt",
        "Altura dinámica total desglosada y punto de funcionamiento de la bomba.",
        grupo="analisis",
    ),
    Accion(
        "presiones",
        "Presión nominal y golpe de ariete…",
        "ariete",
        "Compara cada tubería con su clase, en marcha y con la bomba en cierre, "
        "y estima el golpe de ariete por parada de bomba y cierre de válvula.",
        grupo="analisis",
    ),
    Accion(
        "metrado",
        "Metrado de materiales…",
        "metrado",
        "Tuberías por clase y diámetro, emisores, válvulas y accesorios, por "
        "sector y con costo. Se guarda en Excel o CSV.",
        grupo="analisis",
    ),
    Accion(
        "memoria",
        "Memoria de cálculo…",
        "memoria",
        "Criterios, agronomía, resultados, turnos, ADT, presiones, golpe de ariete "
        "y metrado en un documento PDF u ODT (se abre en Word).",
        grupo="analisis",
    ),
    Accion(
        "exportar_inp",
        "Exportar .INP",
        "inp",
        "Escribe el archivo de EPANET con la red tal como está.",
        grupo="analisis",
    ),
]

POR_CLAVE: Dict[str, Accion] = {a.clave: a for a in ACCIONES}
HERRAMIENTAS = tuple(a.clave for a in ACCIONES if a.herramienta)


def ruta_icono(nombre: str) -> str:
    return os.path.join(DIR_ICONOS, f"{nombre}.svg")


def icono(nombre: str) -> QIcon:
    return QIcon(ruta_icono(nombre))


class BarraHidraulica(QObject):
    """Arma la barra y emite `pedida(clave)`. No sabe qué hace cada acción."""

    pedida = pyqtSignal(str)

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.barra = None
        self.menu_nombre = "&AGROFT Hidráulica"
        self.acciones: Dict[str, QAction] = {}
        self._botones: List[QToolButton] = []
        self._menus: List[QMenu] = []

    # -- construcción -------------------------------------------------------

    def construir(self, nombre: str = "AGROFT Hidráulica") -> None:
        self.barra = self.iface.addToolBar(nombre)
        self.barra.setObjectName("AgroftHidraulica")
        try:
            self.barra.setIconSize(QSize(24, 24))
        except (AttributeError, TypeError):
            pass
        ventana = self.iface.mainWindow()

        for spec in ACCIONES:
            accion = QAction(icono(spec.icono), spec.titulo, ventana)
            accion.setToolTip(f"{spec.titulo}\n{spec.ayuda}" if spec.ayuda else spec.titulo)
            accion.setStatusTip(spec.ayuda or spec.titulo)
            accion.setCheckable(spec.herramienta)
            accion.triggered.connect(self._disparador(spec.clave))
            self.acciones[spec.clave] = accion
            if not spec.grupo:
                if spec.separador and self.barra.actions():
                    self.barra.addSeparator()
                self.barra.addAction(accion)
            self.iface.addPluginToMenu(self.menu_nombre, accion)

        self.barra.addSeparator()
        for clave, (titulo, nombre_icono) in GRUPOS.items():
            entradas = [a for a in ACCIONES if a.grupo == clave]
            if not entradas:
                continue
            menu = QMenu(titulo, ventana)
            for spec in entradas:
                menu.addAction(self.acciones[spec.clave])
            boton = QToolButton(self.barra)
            boton.setIcon(icono(nombre_icono))
            boton.setText(titulo)
            boton.setToolTip(titulo)
            boton.setMenu(menu)
            boton.setPopupMode(_modo_menu(boton))
            self.barra.addWidget(boton)
            self._botones.append(boton)
            self._menus.append(menu)

    def _disparador(self, clave: str):
        """Cierre con nombre: un lambda por acción no se podría desconectar."""

        def disparar(*_args):
            self.pedida.emit(clave)

        return disparar

    # -- estado -------------------------------------------------------------

    def marcar(self, clave: Optional[str]) -> None:
        """Deja marcada solo la herramienta indicada (None = ninguna)."""
        for nombre in HERRAMIENTAS:
            accion = self.acciones.get(nombre)
            if accion is None or not vivo(accion):
                continue
            try:
                accion.setChecked(nombre == clave)
            except RuntimeError:
                continue

    def habilitar(self, claves, activo: bool = True) -> None:
        for clave in claves:
            accion = self.acciones.get(clave)
            if accion is not None and vivo(accion):
                try:
                    accion.setEnabled(activo)
                except RuntimeError:
                    continue

    # -- desmontaje ---------------------------------------------------------

    def quitar(self) -> None:
        """Deja QGIS como estaba: sin barra, sin menú y sin acciones vivas."""
        for clave, accion in list(self.acciones.items()):
            if not vivo(accion):
                continue
            try:
                accion.triggered.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self.iface.removePluginMenu(self.menu_nombre, accion)
            except (AttributeError, RuntimeError):
                pass
            try:
                accion.deleteLater()
            except RuntimeError:
                pass
            self.acciones.pop(clave, None)
        for menu in self._menus:
            try:
                menu.deleteLater()
            except RuntimeError:
                pass
        self._menus = []
        self._botones = []
        if self.barra is not None and vivo(self.barra):
            try:
                self.barra.deleteLater()
            except RuntimeError:
                pass
        self.barra = None


def _modo_menu(boton: QToolButton):
    """Modo «solo menú», con el nombre que tenga en esta versión de Qt."""
    modo = getattr(QToolButton, "InstantPopup", None)
    if modo is None:
        modo = getattr(getattr(QToolButton, "ToolButtonPopupMode", object), "InstantPopup", None)
    return modo if modo is not None else boton.popupMode()
