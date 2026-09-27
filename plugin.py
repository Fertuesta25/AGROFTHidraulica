"""AGROFT HIDRÁULICA: diseño hidráulico de redes de riego presurizado en QGIS.

Aquí queda solo el esqueleto del plugin: el estado, la carga y descarga, la
barra y el despacho de sus acciones, y lo que usan todas (construir la red,
el cursor de espera). Cada grupo de acciones vive en su archivo de
`acciones/` y entra en la clase como mixin:

    proyecto    capas, formularios, sanear, cotas del DEM
    dibujo      herramientas de dibujo y autoensamblado
    edicion     emisores del sector, longitud, repetir, borrar, partir, unir
    lienzo      coordenadas y la herramienta de señalar
    sectores    sectores, sectorizar un lote, siembra
    agronomia   diseño agronómico y ficha de la bomba
    analisis    verificar, perfil, turnos, cálculo, resultados, ADT, INP
    informes    presión nominal, golpe de ariete, metrado, memoria
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Optional

from qgis.PyQt.QtWidgets import QApplication
from qgis.core import QgsProject, QgsVectorLayer

from .compat import CURSOR_ESPERA, DOCK_DERECHA, vivo
from .core import sectorizar as sec_mod
from .core.red import Tanque
from .gis import capas as capas_mod
from .gis import constructor
from .gis import enganche as enganche_mod
from .gui import generadores as gen_mod
from .gui.barra import BarraHidraulica
from .gui.panel import PanelHidraulica
from .acciones.informes import AccionesInformes
from .acciones.proyecto import AccionesProyecto
from .acciones.edicion import AccionesEdicion
from .acciones.lienzo import AccionesLienzo
from .acciones.analisis import AccionesAnalisis
from .acciones.agronomia import AccionesAgronomia
from .acciones.sectores import AccionesSectores
from .acciones.dibujo import AccionesDibujo
from .gis import deshacer as deshacer_mod

DIR = os.path.dirname(__file__)


class AgroftHidraulica(
    AccionesProyecto,
    AccionesEdicion,
    AccionesLienzo,
    AccionesAnalisis,
    AccionesAgronomia,
    AccionesSectores,
    AccionesDibujo,
    AccionesInformes,
):
    def __init__(self, iface):
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.panel: Optional[PanelHidraulica] = None
        self.acciones = []
        self.barra = None
        self.herramienta = None
        self.capa_nodos: Optional[QgsVectorLayer] = None
        self.capa_tramos: Optional[QgsVectorLayer] = None
        self.capa_sectores: Optional[QgsVectorLayer] = None
        self.enganche = enganche_mod.Enganche()
        self.enganche_local = enganche_mod.EngancheLocal()
        self._enganche_avisado = False
        self.red = None
        self.res_solver = None
        self.res_adt = None
        self.res_agronomia = None
        self.plan_turnos = None
        self.resultados_turnos = []
        # lo que la memoria de cálculo necesita saber del último cálculo
        self._etiqueta_motor = ""
        self._tiempo_cierre_valvula = None
        self._desperdicio_metrado = 0.0
        self._clave_activa = None
        # Ctrl+Z en una capa deshace el mismo paso en las demás que tocó
        self._enlace_deshacer = deshacer_mod.EnlaceDeshacer()
        # el cálculo con EPANET corre en un QgsTask; hay que guardar la tarea
        # mientras vive, o Python la recoge y QGIS se cae
        self._tarea_calculo = None
        self._descargado = False
        self._proveedor = None
        # la última comparación DDA/PDA, para la memoria de cálculo
        self._comparacion = None
        self._red_señalada = None
        self.catalogo_bombas = None
        self._tanque_por_defecto = Tanque()
        self._nombre_tanque = ""
        self._config_valvula = gen_mod.ConfigValvula()
        # se recuerdan entre usos: sectorizar dos lotes seguidos con el mismo
        # criterio es lo normal, y volver a teclearlo cada vez es de las cosas
        # que hacen que una herramienta se use una vez y no más
        self._opciones_sectorizar = sec_mod.Opciones()
        self._plan_sectorizar = None
        self._opciones_siembra = None
        # el puente con Agronomía: de allí sale el marco con el que se abre la
        # ventana de siembra, y de vuelta va la densidad realmente contada
        self._datos_agronomia = None
        self._clima_agronomia = None
        self._densidad_sembrada = 0.0
        # las etiquetas se leen del perfil la primera vez que hacen falta: son
        # una costumbre de quien dibuja, no un dato del proyecto
        self._opciones_etiquetas = None

    # ------------------------------------------------------------------
    # ciclo de vida
    # ------------------------------------------------------------------

    def initProcessing(self):
        """Registra los algoritmos en la caja de Procesos.

        QGIS lo llama por su cuenta con `hasProcessingProvider=yes`, antes que
        `initGui`; se vuelve a intentar desde `initGui` por si no.
        """
        if self._proveedor is not None:
            return
        try:
            from .procesos.proveedor import registrar
        except ImportError:        # QGIS sin Procesos
            return
        self._proveedor = registrar()

    def initGui(self):
        self.initProcessing()
        self.barra = BarraHidraulica(self.iface, self.iface.mainWindow())
        self.barra.construir()
        self.barra.pedida.connect(self.despachar)

        self.panel = PanelHidraulica(self.iface, self.iface.mainWindow())
        self.iface.addDockWidget(DOCK_DERECHA, self.panel)
        self.panel.hide()

        # el panel se quedó con los parámetros; las acciones viven en la barra.
        # Solo siguen aquí las dos que son parte de un desplegable del panel.
        p = self.panel
        p.recargarSectores.connect(self.recargar_sectores)
        p.comprobarMotor.connect(self.comprobar_motor)
        p.abrirFichaBomba.connect(self.abrir_ficha_bomba)
        p.elegirEtiquetas.connect(self.configurar_etiquetas)
        p.alternarFlechas.connect(self.alternar_flechas)
        p.mostrar_etiquetas(self.opciones_etiquetas())

        # Con un método con nombre (no un lambda) la conexión se puede deshacer
        # en unload(); si no, al recargar el plugin la instancia vieja sigue
        # respondiendo a las señales del proyecto y toca widgets ya destruidos.
        proyecto = QgsProject.instance()
        proyecto.layersAdded.connect(self._al_cambiar_capas)
        proyecto.layersRemoved.connect(self._al_cambiar_capas)

        # al pasar a cualquier otra herramienta de QGIS se devuelve el
        # autoensamblado a como lo tenía el usuario
        try:
            self.canvas.mapToolSet.connect(self._al_cambiar_herramienta)
        except AttributeError:
            pass

    def _al_cambiar_capas(self, *_args):
        """Refresca la lista de MDE cuando cambian las capas del proyecto."""
        if not vivo(self.panel):
            self._desconectar_proyecto()
            return
        try:
            self.panel.recargar_dem()
        except RuntimeError:
            # el panel fue destruido entre la comprobación y la llamada
            self._desconectar_proyecto()

    def _desconectar_proyecto(self):
        proyecto = QgsProject.instance()
        for senal in (proyecto.layersAdded, proyecto.layersRemoved):
            try:
                senal.disconnect(self._al_cambiar_capas)
            except (TypeError, RuntimeError):
                pass
        try:
            self.canvas.mapToolSet.disconnect(self._al_cambiar_herramienta)
        except (AttributeError, TypeError, RuntimeError):
            pass

    def unload(self):
        # 1. señales del proyecto: primero, para que nada dispare sobre widgets
        #    que estamos por destruir
        self._desconectar_proyecto()
        self._enlace_deshacer.olvidar()
        self._descargado = True
        if self._proveedor is not None:
            from .procesos.proveedor import quitar

            quitar(self._proveedor)
            self._proveedor = None

        # 2. autoensamblado y herramienta de mapa activa
        self.enganche.restaurar()
        if self.herramienta is not None:
            try:
                if self.canvas.mapTool() is self.herramienta:
                    self.canvas.unsetMapTool(self.herramienta)
            except RuntimeError:
                pass
            self.herramienta = None

        # 3. menú y barra de herramientas
        self.acciones = []
        if self.barra is not None:
            try:
                self.barra.pedida.disconnect(self.despachar)
            except (TypeError, RuntimeError):
                pass
            try:
                self.barra.quitar()
            except RuntimeError:
                pass
            self.barra = None

        # 4. panel
        if vivo(self.panel):
            try:
                self.iface.removeDockWidget(self.panel)
                self.panel.deleteLater()
            except RuntimeError:
                pass
        self.panel = None

        # 5. referencias a capas y resultados
        self.capa_nodos = self.capa_tramos = self.capa_sectores = None
        self.red = self.res_solver = self.res_adt = None

    def alternar_panel(self, visible: Optional[bool] = None):
        if not vivo(self.panel):
            return
        if visible is None:
            visible = not self.panel.isVisible()
        if visible:
            self.panel.recargar_dem()
            self.recargar_sectores(avisar=False)
            self.panel.show()
            self._detectar_motor()
        else:
            self.enganche.restaurar()
            self.panel.hide()

    # ------------------------------------------------------------------
    # despacho de la barra
    # ------------------------------------------------------------------

    #: clave de la barra -> método que la atiende. Una prueba comprueba que no
    #: falte ninguna: una acción sin destinatario sería un botón que no hace
    #: nada, y eso no se nota hasta que alguien lo pulsa.
    DESPACHO = {
        "panel": "alternar_panel",
        "sector": "activar_sector",
        "lateral": "activar_lateral",
        "portalateral": "activar_portalateral",
        "tuberia": "activar_tuberia",
        "emisor": "activar_emisor",
        "fuente": "activar_fuente",
        "bomba": "activar_bomba",
        "tanque": "activar_tanque",
        "valvula": "activar_valvula",
        "crear_capas": "crear_capas",
        "crear_sectores": "crear_capa_sectores",
        "sanear": "sanear_topologia",
        "cotas": "muestrear_cotas",
        "enganche": "comprobar_enganche",
        "agronomia": "abrir_agronomia",
        "ficha_bomba": "abrir_ficha_bomba",
        "formularios": "configurar_formularios",
        "emisores": "cambiar_emisores",
        "longitud": "ajustar_longitud",
        "repetir": "repetir_lateral",
        "borrar_lateral": "activar_borrar_lateral",
        "invertir": "activar_invertir",
        "partir": "activar_partir",
        "unir": "activar_unir",
        "verificar": "verificar_red",
        "dimensionar": "predimensionar",
        "calcular_interno": "calcular_interno",
        "calcular_epanet": "calcular_epanet",
        "perfil": "activar_perfil",
        "turnos": "abrir_turnos",
        "sectorizar": "activar_sectorizar",
        "siembra": "activar_siembra",
        "adt": "calcular_adt",
        "capas_resultados": "publicar_resultados",
        "etiquetas": "configurar_etiquetas",
        "quitar_resultados": "quitar_resultados",
        "exportar_inp": "exportar_inp",
        "presiones": "verificar_presiones",
        "comparar": "comparar_modelos",
        "metrado": "exportar_metrado",
        "memoria": "exportar_memoria",
    }

    def despachar(self, clave: str):
        """Atiende una acción de la barra.

        Se resuelve por nombre y no con un diccionario de funciones ligadas
        para que recargar el plugin no deje colgando referencias a la instancia
        anterior.
        """
        nombre = self.DESPACHO.get(clave)
        if nombre is None:
            return
        metodo = getattr(self, nombre, None)
        if metodo is None:
            return
        if clave in self._claves_herramienta():
            self._clave_activa = clave
        elif clave != "panel":
            # una acción de ventana no puede dejar corriendo la herramienta
            # anterior: si no, se pide «Repetir lateral», sale su diálogo y el
            # siguiente clic en el mapa lo atiende «Borrar lateral»
            self.soltar_herramienta()
        metodo()

    def soltar_herramienta(self):
        """Desactiva la herramienta del mapa que estuviera en curso."""
        herramienta = self.herramienta
        self.herramienta = None
        self._soltar()
        if herramienta is None:
            return
        try:
            if self.canvas.mapTool() is herramienta:
                self.canvas.unsetMapTool(herramienta)
        except RuntimeError:
            pass
        for metodo in ("limpiar", "desactivar"):
            funcion = getattr(herramienta, metodo, None)
            if funcion is not None:
                try:
                    funcion()
                except (RuntimeError, TypeError):
                    pass

    def _claves_herramienta(self):
        from .gui.barra import HERRAMIENTAS

        return HERRAMIENTAS

    def calcular_interno(self):
        self.correr_analisis("interno")

    def calcular_epanet(self):
        self.correr_analisis("epanet")

    # ------------------------------------------------------------------
    # capas
    # ------------------------------------------------------------------

    def _asegurar_capas(self) -> bool:
        # `if capa` toca el objeto de C++, y si QGIS ya lo destruyó —al cerrar y
        # abrir otro proyecto, al quitar la capa del panel, o al recargar el
        # plugin— eso no da False sino RuntimeError: «wrapped C/C++ object of
        # type QgsVectorLayer has been deleted», y la herramienta muere ahí sin
        # llegar a nada. `vivo()` lo pregunta a sip sin tocar el objeto. La capa
        # de sectores ya se comprobaba así; estas dos se habían quedado fuera.
        if not (vivo(self.capa_nodos) and vivo(self.capa_tramos)):
            self.capa_nodos = self.capa_tramos = None
        if self.capa_nodos is not None and self.capa_tramos is not None:
            return True
        n, t = capas_mod.buscar_capas()
        if n and t:
            self.capa_nodos, self.capa_tramos = n, t
            return True
        self.panel.mensaje(
            "No encontré las capas de la red. Use «Crear capas del proyecto…».", "error"
        )
        return False

    # ------------------------------------------------------------------
    # cálculo
    # ------------------------------------------------------------------

    @contextmanager
    def _espera(self, mensaje: Optional[str] = None):
        """Cursor de reloj y mensaje visible antes de una operación larga.

        processEvents() fuerza a que el mensaje se pinte ANTES de bloquear el
        hilo: si no, el usuario solo ve la ventana congelada.
        """
        if mensaje and vivo(self.panel):
            self.panel.mensaje(mensaje)
        QApplication.setOverrideCursor(CURSOR_ESPERA)
        QApplication.processEvents()
        try:
            yield
        finally:
            QApplication.restoreOverrideCursor()

    def _parametros_del_proyecto(self):
        """Los del panel, más lo que el diseño agronómico sabe de la plantación.

        Los emisores que mojan cada planta entran en la uniformidad de emisión
        de Keller y Karmeli; sin diseño agronómico se supone uno, que es el
        caso más exigente.
        """
        prm = self.panel.leer_parametros()
        agro = getattr(self, "res_agronomia", None)
        n = getattr(agro, "emisores_minimos", 0) if agro is not None else 0
        if n and n > 0:
            prm.emisores_por_planta = int(n)
        return prm

    def _construir_red(self):
        if not self._asegurar_capas():
            return None
        red, avisos = constructor.construir_red(
            self.capa_nodos,
            self.capa_tramos,
            self.panel.catalogo_emisores,
            self._parametros_del_proyecto(),
        )
        self.panel.mensajes(avisos)
        errores = red.validar()
        if errores:
            self.panel.mensajes(errores, "error")
            return None
        return red

    def _construir_red_laxa(self):
        """Como _construir_red pero tolera tramos sin diámetro (para dimensionar)."""
        if not self._asegurar_capas():
            return None
        red, avisos = constructor.construir_red(
            self.capa_nodos,
            self.capa_tramos,
            self.panel.catalogo_emisores,
            self._parametros_del_proyecto(),
        )
        self.panel.mensajes(avisos)
        if not red.fuentes():
            self.panel.mensaje("La red no tiene fuente: coloque el punto de bombeo.", "error")
            return None
        return red

    def _guardar_ediciones_pendientes(self, motivo: str) -> None:
        """Guarda lo que haya en el búfer de las capas de la red.

        Las capas de resultados son otras capas sobre las mismas tablas del
        GeoPackage: solo ven lo guardado. Calcular con ediciones pendientes
        publicaría resultados de una red que no es la del dibujo.
        """
        guardadas = []
        for capa in (self.capa_nodos, self.capa_tramos):
            if not deshacer_mod.en_edicion(capa):
                continue
            try:
                if capa.isModified() and not capa.commitChanges():
                    errores = "; ".join(capa.commitErrors()[:3])
                    self.panel.mensaje(
                        f"No se pudieron guardar las ediciones de {capa.name()}: {errores}",
                        "error",
                    )
                    continue
                if capa.isEditable():
                    capa.commitChanges()
                guardadas.append(capa.name())
            except (RuntimeError, AttributeError):
                continue
        if guardadas:
            self.panel.mensaje(
                f"Se guardaron las ediciones pendientes de {', '.join(guardadas)} "
                f"{motivo}. Lo dibujado hasta aquí ya no se deshace con Ctrl+Z.",
                "info",
            )


