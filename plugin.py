"""AGROFT RIEGO: diseño hidráulico de redes de riego presurizado en QGIS.

Aquí queda solo el esqueleto del plugin: el estado, la carga y descarga, la
barra y el despacho de sus acciones, y lo que usan todas (construir la red,
el cursor de espera). Cada grupo de acciones vive en su archivo de
`acciones/` y entra en la clase como mixin:

    proyecto    capas, formularios, sanear, cotas del DEM
    dibujo      herramientas de dibujo y autoensamblado
    edicion     emisores de la subunidad, longitud, repetir, borrar, partir, unir
    lienzo      coordenadas y la herramienta de señalar
    sectores    subunidades, dividir el fundo en subunidades, siembra
    agronomia   diseño agronómico y ficha de la bomba
    analisis    verificar, perfil, turnos, cálculo, resultados, ADT, INP
    informes    presión nominal, golpe de ariete, metrado, memoria
    persistencia  parámetros del diseño guardados en el proyecto (.qgz)
    tablero     el panel Diseño: herramienta activa y estado del proyecto
    vista_resultados  el panel Resultados: tablas, bomba, ir al mapa
"""

from __future__ import annotations

from .core.registro import silenciado

import os
from contextlib import contextmanager
from typing import Optional

from qgis.PyQt.QtWidgets import QApplication
from qgis.core import QgsProject, QgsVectorLayer

from .compat import CURSOR_ESPERA, vivo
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
from .acciones.lotes import AccionesLotes
from .acciones.dibujo import AccionesDibujo
from .acciones.persistencia import AccionesPersistencia
from .acciones.tablero import AccionesTablero
from .acciones.vista_resultados import AccionesVistaResultados
from .acciones.economia import AccionesEconomia
from .acciones.automatico import AccionesAutomatico
from .acciones.presentacion import AccionesPresentacion
from .acciones.catalogo_bombas import AccionesCatalogoBombas
from .gis import deshacer as deshacer_mod

DIR = os.path.dirname(__file__)


class AgroftHidraulica(
    AccionesProyecto,
    AccionesEdicion,
    AccionesLienzo,
    AccionesAnalisis,
    AccionesAgronomia,
    AccionesSectores,
    AccionesLotes,
    AccionesDibujo,
    AccionesInformes,
    AccionesPersistencia,
    AccionesTablero,
    AccionesVistaResultados,
    AccionesEconomia,
    AccionesAutomatico,
    AccionesPresentacion,
    AccionesCatalogoBombas,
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
        # redes ya calculadas de cada turno, y su ADT: el turno más exigente
        # es el que manda la bomba
        self._redes_turnos = []
        self._adt_turnos = []
        self._turno_diseno = None
        self._bombas_sugeridas = []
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
        # parámetros del diseño en el proyecto: lo último escrito, para no
        # marcar el proyecto con cambios sin motivo
        self._ultimo_estado_escrito = None
        self._reponiendo_estado = False
        self._temporizador_estado = None
        # lo que se ha hecho, para la lista de estado del panel Diseño
        self._calculo_hecho = None
        self._verificacion = None
        self._presiones_revisadas = None
        # sube al cerrar el proyecto: lo que termine después en segundo plano
        # sabe así que era del anterior
        self._generacion_proyecto = 0
        self._proyecto_de_la_comparacion = 0
        self._punto_bomba = None
        self._ventosas = None
        self._npsh = None
        self._subunidades = None
        self._economia = None
        self._lavado = None
        self._reguladoras = None
        self._linea_succion = None
        # qué tuberías se predimensionaron la última vez (None: según el sistema)
        self._grupos_predimensionar = None
        self._ids_red = (set(), set())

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
        # el idioma, antes de construir nada (0.131.0)
        from .gui import idioma as idioma_mod

        idioma_mod.arrancar()
        self._vigia_idioma = idioma_mod.Vigia()
        self.initProcessing()
        self.barra = BarraHidraulica(self.iface, self.iface.mainWindow())
        self.barra.construir()
        self.barra.pedida.connect(self.despachar)
        self._registrar_buscador()

        self.panel = PanelHidraulica(self.iface, self.iface.mainWindow())
        # donde estuvo la última vez: su lado, suelto o en pestaña con los demás
        from .gui import ubicacion_panel

        ubicacion_panel.colocar(self.iface, self.panel)
        self.panel.hide()

        # el panel se quedó con los parámetros; las acciones viven en la barra.
        # Solo siguen aquí las dos que son parte de un desplegable del panel.
        p = self.panel
        p.recargarSectores.connect(self.recargar_sectores)
        p.comprobarMotor.connect(self.comprobar_motor)
        p.ayudaMotor.connect(self.ayuda_motor)
        p.traerAgronomia.connect(self.traer_agronomia)
        p.abrirFichaBomba.connect(self.abrir_ficha_bomba)
        p.elegirEtiquetas.connect(self.configurar_etiquetas)
        p.alternarFlechas.connect(self.alternar_flechas)
        p.pedirAccion.connect(self.despachar)
        p.terminarHerramienta.connect(self.terminar_herramienta)
        p.chk_digitalizacion_qgis.toggled.connect(self._cambio_digitalizacion)
        self._montar_resultados()
        self._conectar_presentacion()
        self._conectar_catalogo_bombas()
        p.mostrar_etiquetas(self.opciones_etiquetas())
        # ayudas emergentes para los botones y casillas que no la traían
        from .gui.ayudas import poner_ayudas
        poner_ayudas(self.panel)
        # con el plugin en inglés: la interfaz ya construida, y los diálogos y
        # menús según se vayan abriendo
        self.panel.traducir_interfaz()
        self.barra.traducir_interfaz()
        self._vigia_idioma.instalar()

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

        # los parámetros del diseño viajan en el proyecto
        self._conectar_persistencia()
        # con un proyecto ya abierto (al recargar el plugin) no llega ningún
        # layersAdded: las capas se buscan ya
        self._localizar_capas()
        self.refrescar_estado()
        # al recargar el plugin con un proyecto abierto: lo mismo que al abrirlo
        if getattr(QgsProject.instance(), "fileName", lambda: "")():
            self._programar_restaurar_turnos(800)

    def _registrar_buscador(self):
        """Las acciones en el buscador de QGIS (Ctrl+K, prefijo «ag»)."""
        self._filtro_buscador = None
        try:
            from .gui.localizador import FiltroAgroft

            filtro = FiltroAgroft(self.barra.ejecutar, self.barra.entradas_busqueda())
            self.iface.registerLocatorFilter(filtro)
            self._filtro_buscador = filtro
        except Exception:  # noqa: BLE001  sin Locator (pruebas, QGIS viejo): sin buscador
            self._filtro_buscador = None

    def _quitar_buscador(self):
        filtro = getattr(self, "_filtro_buscador", None)
        self._filtro_buscador = None
        if filtro is None:
            return
        try:
            self.iface.deregisterLocatorFilter(filtro)
        except Exception:  # noqa: BLE001
            silenciado()
            pass

    def _al_cambiar_capas(self, *_args):
        """Refresca la lista de MDE cuando cambian las capas del proyecto."""
        if not vivo(self.panel):
            self._desconectar_proyecto()
            return
        self._programar_colocar_capas()
        try:
            self._localizar_capas()
            self.panel.recargar_dem()
            self.refrescar_estado()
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
        if vivo(getattr(self, "panel", None)) and not self.panel.isHidden():
            self._guardar_ubicacion_panel()
        # 1. señales del proyecto: primero, para que nada dispare sobre widgets
        #    que estamos por destruir
        self._desconectar_proyecto()
        self._desconectar_persistencia()
        vigia = getattr(self, "_vigia_idioma", None)
        if vigia is not None:
            vigia.quitar()
        self._enlace_deshacer.olvidar()
        self._descargado = True
        if self._proveedor is not None:
            from .procesos.proveedor import quitar

            quitar(self._proveedor)
            self._proveedor = None

        # 2. autoensamblado, vista previa del reparto y herramienta de mapa activa
        try:
            self._borrar_previa()
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        self.enganche.restaurar()
        if self.herramienta is not None:
            try:
                if self.canvas.mapTool() is self.herramienta:
                    self.canvas.unsetMapTool(self.herramienta)
            except RuntimeError:
                pass
            self.herramienta = None

        if getattr(self, "_extension_conectada", False):
            try:
                self.canvas.extentsChanged.disconnect(self._al_mover_el_mapa)
            except (AttributeError, TypeError, RuntimeError):
                pass
            self._extension_conectada = False

        # 3. ventanas sueltas, buscador, menú y barra de herramientas
        self._cerrar_ventanas_sueltas()
        self._quitar_buscador()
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

        # 4. paneles
        self._pres_descargar()
        self._desmontar_resultados()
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
            # detrás de otra pestaña no se ve, pero está abierto: el botón lo
            # trae al frente en vez de cerrarlo (0.141.1)
            visible = not self._panel_al_frente()
        if visible:
            self.panel.recargar_dem()
            self.recargar_sectores(avisar=False)
            self.refrescar_estado()
            self.panel.show()
            self._traer_panel()
            self._detectar_motor()
        else:
            self._guardar_ubicacion_panel()
            self.enganche.restaurar()
            self.panel.hide()

    def _panel_al_frente(self) -> bool:
        """¿Se ve el panel? Abierto pero detrás de la pestaña de otro panel, no."""
        if self.panel.isHidden() or not self.panel.isVisible():
            return False
        try:
            return not self.panel.visibleRegion().isEmpty()
        except (AttributeError, RuntimeError):
            return True

    def _traer_panel(self):
        """Al frente: si comparte pestañas con otros paneles, su pestaña pasa a ser
        la visible, y si va suelto, su ventana queda encima."""
        from .gui import ubicacion_panel

        try:
            ubicacion_panel.traer(self.panel)
            self.panel.activateWindow()
        except (AttributeError, RuntimeError):
            pass

    def _guardar_ubicacion_panel(self):
        from .gui import ubicacion_panel

        try:
            ubicacion_panel.guardar(self.iface.mainWindow(), self.panel)
        except (AttributeError, RuntimeError):
            pass

    def _mostrar_panel_de_herramienta(self, clave: str):
        """Al tomar una herramienta de dibujo, su panel tiene que verse: se abre si
        estaba cerrado y se trae al frente si compartía pestaña con otro (0.141.0)."""
        if not vivo(self.panel) or clave not in getattr(self.panel, "PAGINAS", {}):
            return
        from .gui import ubicacion_panel

        try:
            if self.panel.isHidden():
                self.alternar_panel(True)
            ubicacion_panel.traer(self.panel)
        except Exception:  # noqa: BLE001 - abrir el panel no puede impedir dibujar
            silenciado()

    # ------------------------------------------------------------------
    # despacho de la barra
    # ------------------------------------------------------------------

    #: clave de la barra -> método que la atiende. Una prueba comprueba que no
    #: falte ninguna: una acción sin destinatario sería un botón que no hace
    #: nada, y eso no se nota hasta que alguien lo pulsa.
    DESPACHO = {
        "panel": "alternar_panel",
        "parametros": "abrir_parametros",
        "ventosas": "ubicar_ventosas",
        "panel_resultados": "alternar_resultados",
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
        "ordenar_capas": "ordenar_capas",
        "crear_sectores": "crear_capa_sectores",
        "crear_lotes": "crear_capa_lotes",
        "sanear": "sanear_topologia",
        "cotas": "muestrear_cotas",
        "enganche": "comprobar_enganche",
        "autoprueba": "autoprueba",
        "proyecto_ejemplo": "proyecto_ejemplo",
        "ayuda_motor": "ayuda_motor",
        "agronomia": "abrir_agronomia",
        "ficha_bomba": "abrir_ficha_bomba",
        "insertar_bomba": "insertar_bomba",
        "formularios": "configurar_formularios",
        "emisores": "cambiar_emisores",
        "longitud": "ajustar_longitud",
        "repetir": "repetir_lateral",
        "borrar_lateral": "activar_borrar_lateral",
        "vaciar_subunidad": "activar_vaciar_subunidad",
        "invertir": "activar_invertir",
        "partir": "activar_partir",
        "terciaria": "activar_terciaria",
        "diametro_laterales": "activar_diametro_laterales",
        "unir": "activar_unir",
        "verificar": "verificar_red",
        "dimensionar": "predimensionar",
        "presion_conduccion": "agrandar_conduccion",
        "calcular_interno": "calcular_interno",
        "calcular_epanet": "calcular_epanet",
        "perfil": "activar_perfil",
        "perfil_conduccion": "perfil_conduccion",
        "variador": "analizar_variador",
        "escenario_variador": "escenario_variador",
        "simular_ariete": "simular_ariete",
        "protecciones": "comparar_protecciones",
        "revisar_cabezal": "revisar_cabezal",
        "importar_bombas": "importar_bombas_csv",
        "turnos": "abrir_turnos",
        "programa_riego": "exportar_programa_riego",
        "lote": "activar_lote",
        "copiar_lotes": "copiar_lotes",
        "sectorizar": "activar_sectorizar",
        "sector_siembra": "activar_sector_siembra",
        "copiar_sectores": "copiar_sectores",
        "disenar_subunidades": "disenar_subunidades",
        "diseno_automatico": "diseno_automatico",
        "capa_subunidades": "generar_subunidades",
        "revisar_predios": "revisar_predios",
        "separar_ids": "separar_ids_repetidos",
        "ordenar_sectores": "ordenar_sectores",
        "siembra": "activar_siembra",
        "adt": "calcular_adt",
        "capas_resultados": "publicar_resultados",
        "etiquetas": "configurar_etiquetas",
        "quitar_resultados": "quitar_resultados",
        "exportar_inp": "exportar_inp",
        "exportar_cad": "exportar_autocad",
        "radio_mojado": "ver_radio_mojado",
        "presentacion": "abrir_presentacion",
        "presiones": "verificar_presiones",
        "subunidades": "revisar_subunidades",
        "lavado": "revisar_lavado",
        "reguladoras": "proponer_reguladoras",
        "ubicar_valvulas": "ubicar_valvulas",
        "costos": "analizar_costos",
        "optimizar": "optimizar_diametros",
        "clases": "proponer_clases",
        "alivio": "proponer_alivio",
        "comparar": "comparar_modelos",
        "metrado": "exportar_metrado",
        "memoria": "exportar_memoria",
        "actualizar_memoria": "actualizar_memoria",
        "plano": "plano_del_proyecto",
    }

    #: Lo que piden los botones del panel Resultados sin estar en la barra.
    DESPACHO_RESULTADOS = {
        "aplicar_economicos": "aplicar_economicos",
        "diagrama_presiones": "ver_diagrama_presiones",
        "costos_tuberia": "editar_costos_tuberia",
        # botones del panel Diseño
        "catalogo_emisores": "editar_catalogo_emisores",
        "curva_emisor": "editar_curva_emisor",
    }

    def despachar(self, clave: str):
        """Atiende una acción de la barra.

        Se resuelve por nombre y no con un diccionario de funciones ligadas
        para que recargar el plugin no deje colgando referencias a la instancia
        anterior.
        """
        nombre = self.DESPACHO.get(clave) or self.DESPACHO_RESULTADOS.get(clave)
        if nombre is None:
            return
        metodo = getattr(self, nombre, None)
        if metodo is None:
            return
        if clave in self._claves_herramienta():
            self._clave_activa = clave
            self._mostrar_panel_de_herramienta(clave)
        elif clave != "panel":
            # una acción de ventana no puede dejar corriendo la herramienta
            # anterior: si no, se pide «Repetir lateral», sale su diálogo y el
            # siguiente clic en el mapa lo atiende «Borrar lateral»
            self.soltar_herramienta()
        try:
            metodo()
        except Exception as exc:  # noqa: BLE001
            # un fallo dentro de una acción de la barra no puede quedar en
            # silencio: sin esto, en QGIS 4 a veces no salía ni el diálogo de
            # error de Python y el botón parecía no hacer nada
            self._informar_fallo(clave, exc)
        # un diálogo (agronomía, tanque, válvula, metrado…) puede haber
        # cambiado algo de lo que se guarda en el proyecto
        if not self._descargado:
            self._programar_guardado()
            if self.herramienta is None:
                self.refrescar_estado()

    def _informar_fallo(self, clave: str, exc: Exception) -> None:
        import traceback

        from .gui.barra import POR_CLAVE

        titulo = POR_CLAVE[clave].titulo.rstrip("…") if clave in POR_CLAVE else clave
        detalle = traceback.format_exc()
        try:
            from qgis.core import Qgis, QgsMessageLog

            nivel = getattr(Qgis, "Critical", None)
            if nivel is None:
                nivel = Qgis.MessageLevel.Critical
            QgsMessageLog.logMessage(detalle, "AGROFT Riego", nivel)
        except Exception:  # noqa: BLE001
            print(detalle)
        if vivo(self.panel):
            self.panel.mensaje(
                f"Falló «{titulo}»: {type(exc).__name__}: {exc}. El detalle está en "
                "el Registro de mensajes de QGIS, pestaña AGROFT Riego.",
                "error",
            )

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
        recordar = getattr(self, "_recordar_guardar", None)
        if recordar is not None:
            recordar(herramienta)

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

    def _localizar_capas(self) -> bool:
        """Busca las capas de la red sin decir nada; True si están.

        Antes solo se buscaban al usar una herramienta: tras recargar el plugin
        o abrir un proyecto, las ventanas que miran la red (la altitud sugerida
        del diseño agronómico, la cota del MDE en un clic) la veían vacía y
        proponían 0 m.
        """
        if not (vivo(self.capa_nodos) and vivo(self.capa_tramos)):
            self.capa_nodos = self.capa_tramos = None
        if self.capa_nodos is not None and self.capa_tramos is not None:
            return True
        try:
            n, t = capas_mod.buscar_capas()
        except (RuntimeError, AttributeError):
            return False
        if n and t:
            self.capa_nodos, self.capa_tramos = n, t
            return True
        return False

    def _asegurar_capas(self) -> bool:
        # `if capa` toca el objeto de C++, y si QGIS ya lo destruyó —al cerrar y
        # abrir otro proyecto, al quitar la capa del panel, o al recargar el
        # plugin— eso no da False sino RuntimeError: «wrapped C/C++ object of
        # type QgsVectorLayer has been deleted», y la herramienta muere ahí sin
        # llegar a nada. `vivo()` lo pregunta a sip sin tocar el objeto. La capa
        # de subunidades ya se comprobaba así; estas dos se habían quedado fuera.
        if self._localizar_capas():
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
        # los del diseño; hasta la 0.53 se tomaban los mínimos para mojar, que
        # no son los que se ponen (y con un lateral pueden no existir)
        n = getattr(agro, "emisores_por_planta", 0) if agro is not None else 0
        if n and n > 0:
            prm.emisores_por_planta = max(1, int(round(n)))
        return prm

    def _construir_red(self):
        if not self._asegurar_capas():
            return None
        red, avisos = constructor.construir_red(
            self.capa_nodos,
            self.capa_tramos,
            self.panel.catalogo_emisores,
            self._parametros_del_proyecto(),
            catalogo_tuberias=self.panel.catalogo_tuberias,
        )
        self.panel.mensajes(avisos)
        self._recordar_ids(red)
        errores = red.validar()
        if errores:
            self.panel.mensajes(errores, "error")
            if any("no están conectados" in e for e in errores):
                self._explicar_desconexion()
            return None
        return red

    def _explicar_desconexion(self):
        """Si la red está partida porque hay nodos encima de tuberías sin
        partir, lo dice con nombre y apellido: es la causa más común y la que
        el mensaje general no deja ver."""
        try:
            from .gis import topologia as topo_mod

            encima = topo_mod.nodos_sobre_tramos(self.capa_nodos, self.capa_tramos,
                                                 constructor.TOL_SNAP)
        except Exception:  # noqa: BLE001 - un diagnóstico no tumba nada
            silenciado()
            return
        if not encima:
            return
        por_tramo = {}
        for e in encima:
            por_tramo.setdefault(e.tramo, []).append(e.nodo)
        partes = [f"{', '.join(n)} sobre {t}" for t, n in list(por_tramo.items())[:6]]
        mas = f" y {len(por_tramo) - 6} tubería(s) más" if len(por_tramo) > 6 else ""
        self.panel.mensaje(
            f"La causa: hay {len(encima)} nodo(s) dibujados encima de una tubería que no "
            f"está partida en ellos ({'; '.join(partes)}{mas}). En el mapa parecen "
            "unidos, pero EPANET solo conecta una tubería por sus extremos. «Sanear "
            "topología» las parte en esos nodos.",
            "error",
        )

    def _construir_red_laxa(self):
        """Como _construir_red pero tolera tramos sin diámetro (para dimensionar)."""
        if not self._asegurar_capas():
            return None
        red, avisos = constructor.construir_red(
            self.capa_nodos,
            self.capa_tramos,
            self.panel.catalogo_emisores,
            self._parametros_del_proyecto(),
            catalogo_tuberias=self.panel.catalogo_tuberias,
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


