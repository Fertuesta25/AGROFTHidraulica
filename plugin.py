"""AGROFT HIDRÁULICA — diseño hidráulico de redes de riego presurizado en QGIS.

Orquesta las herramientas de dibujo, el cálculo hidráulico (solver interno o
EPANET), el dimensionamiento de diámetros y el cálculo de la ADT.
"""

from __future__ import annotations

import math
import os
from contextlib import contextmanager
from dataclasses import replace
from typing import Optional

from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QApplication, QFileDialog, QMessageBox
from qgis.core import QgsPointXY, QgsProject, QgsVectorLayer

from .compat import CURSOR_ESPERA, DOCK_DERECHA, vivo

from .core import adt as adt_mod
from .core import epanet as epanet_mod
from .core import inp as inp_mod
from .core import solver as solver_mod
from .core import agronomia as agro_mod
from .core import bomba as bomba_mod
from .core import npsh as npsh_mod
from .core import perfil as perfil_mod
from .core import sectorizar as sec_mod
from .core import revision as revision_mod
from .core import turnos as turnos_mod
from .core.dimensionado import dimensionar_red_por_velocidad
from .core.red import Tanque, TipoNodo
from .gis import capas as capas_mod
from .gis import escala as escala_mod
from .gis import sectorizar as sectorizar_mod
from .gis import constructor, dem as dem_mod, resultados as res_mod
from .gis import edicion as edicion_mod
from .gis import enganche as enganche_mod
from .gis import formularios as form_mod
from .gis import grupo_resultados as grupo_mod
from .gis import almacen as almacen_mod
from .gis import sectores as sectores_mod
from .gis import topologia as topo_mod
from .gis import turnos as turnos_gis
from .gui import generadores as gen_mod
from .gui.generadores import (
    generar_bomba,
    generar_lateral,
    generar_portalateral,
    generar_tuberia,
)
from .gui.herramientas import (
    HerramientaLineaReferencia,
    HerramientaBomba,
    HerramientaTanque,
    HerramientaValvula,
    HerramientaEmisor,
    HerramientaFuente,
    HerramientaLateral,
    HerramientaPolilinea,
    HerramientaPortalateral,
    HerramientaPunto,
    HerramientaSector,
    HerramientaSenalar,
    HerramientaTuberia,
)
from .gui import perfil as gui_perfil
from .gui.barra import BarraHidraulica
from .gui.dialogo_agronomia import DialogoAgronomia
from .gui.dialogo_bomba import DialogoBomba
from .gui.dialogo_elementos import DialogoTanque, DialogoValvula
from .gui.dialogo_sectorizar import DialogoSectorizar, DialogoTrazaCarretera
from .gui import dialogo_sectorizar as dlg_sec
from .gui.dialogo_turnos import DialogoTurnos
from .gui.dialogos import (
    DialogoEmisores,
    DialogoLongitud,
    DialogoRepetir,
    DialogoRevision,
)
from .gui.panel import PanelHidraulica

DIR = os.path.dirname(__file__)


def _confirmar(padre, titulo: str, texto: str) -> bool:
    """Pregunta sí/no. En Qt6 el enumerado se mudó dentro de StandardButton."""
    si = getattr(QMessageBox, "Yes", None)
    if si is None:
        si = QMessageBox.StandardButton.Yes
    return QMessageBox.question(padre, titulo, texto) == si


class AgroftHidraulica:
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
        self._clave_activa = None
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

    # ------------------------------------------------------------------
    # ciclo de vida
    # ------------------------------------------------------------------

    def initGui(self):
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
        "adt": "calcular_adt",
        "capas_resultados": "publicar_resultados",
        "quitar_resultados": "quitar_resultados",
        "exportar_inp": "exportar_inp",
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

    def crear_capas(self):
        ruta, _ = QFileDialog.getSaveFileName(
            self.panel, "GeoPackage del proyecto", "red_riego.gpkg", "GeoPackage (*.gpkg)"
        )
        if not ruta:
            return
        crs = self.canvas.mapSettings().destinationCrs()
        if crs.isGeographic():
            QMessageBox.warning(
                self.panel,
                "CRS geográfico",
                "El proyecto está en coordenadas geográficas (grados). El plugin "
                "necesita un CRS proyectado en metros (por ejemplo UTM 18S, "
                "EPSG:32718) para que las longitudes y separaciones sean reales.\n\n"
                "Cambie el CRS del proyecto y vuelva a intentarlo.",
            )
            return
        epsg = crs.postgisSrid() or 32718
        nodos, tramos, msgs = capas_mod.crear_geopackage(ruta, epsg)
        self.panel.mensajes(msgs)
        if not nodos or not tramos:
            return
        sectores, msgs_sec = capas_mod.asegurar_capa_sectores(ruta, epsg)
        self.panel.mensajes(msgs_sec)
        capas_mod.registrar(nodos, tramos, sectores)
        cat_capas, cat_msgs = capas_mod.asegurar_catalogo(
            tramos, self.panel.catalogo_tuberias, rehacer=True
        )
        self.panel.mensajes(cat_msgs)
        self.capa_nodos, self.capa_tramos = nodos, tramos
        self.capa_sectores = sectores
        res_mod.estilo_diametros(tramos)
        res_mod.estilo_tipos_nodo(nodos)
        self.panel.mensajes(
            form_mod.configurar_todas(
                nodos,
                tramos,
                sectores,
                self.panel.catalogo_tuberias,
                {c.name(): c for c in cat_capas},
            )
        )
        if sectores is not None:
            res_mod.estilo_sectores(sectores)
        self.recargar_sectores(avisar=False)
        self.panel.mensaje(f"Capas creadas en {os.path.basename(ruta)}.", "ok")

    def sanear_topologia(self):
        if not self._asegurar_capas():
            return
        stats = constructor.reconstruir_topologia(self.capa_nodos, self.capa_tramos)
        if stats["ids_nodos"] or stats["ids_tramos"]:
            self.panel.mensaje(
                f"Se asignó id a {stats['ids_nodos']} nodo(s) y "
                f"{stats['ids_tramos']} tramo(s) que no lo tenían.",
                "aviso",
            )
        self.panel.mensaje(
            f"Topología: {stats['asignados']}/{stats['tramos']} tramos conectados, "
            f"{stats['nodos_creados']} nodos creados, "
            f"{stats['sin_resolver']} sin resolver.",
            "ok" if stats["sin_resolver"] == 0 else "aviso",
        )

    # ------------------------------------------------------------------
    # edición de la red
    # ------------------------------------------------------------------

    def _materiales(self):
        """Los materiales del catálogo, en su orden, para el desplegable del formulario.

        Se conserva el orden del catálogo en vez de ordenar alfabéticamente:
        «PE 100» iría antes que «PE 80» y «PE riego» al final, que no es el
        orden en que nadie los busca.
        """
        return self.panel.catalogo_tuberias.materiales()

    def configurar_formularios(self):
        """Deja legible el formulario de atributos de las capas del proyecto."""
        if not self._asegurar_capas():
            return
        # el catálogo puede no estar todavía: un proyecto anterior a la 0.10.2
        # no lo tiene, y aquí es el momento natural de escribirlo
        cat_capas, cat_msgs = capas_mod.asegurar_catalogo(
            self.capa_tramos, self.panel.catalogo_tuberias, rehacer=True
        )
        self.panel.mensajes(cat_msgs)
        avisos = form_mod.configurar_todas(
            self.capa_nodos,
            self.capa_tramos,
            self._buscar_capa_sectores(),
            self.panel.catalogo_tuberias,
            {c.name(): c for c in cat_capas},
        )
        self.panel.mensajes(avisos, "aviso")
        self.panel.mensaje(
            "Formularios configurados: nombres legibles, unidades, desplegables y "
            "resultados en solo lectura. Guarde el proyecto para conservarlo.",
            "ok",
        )

    def _geometria_ambito(self, ambito):
        """Geometría del sector elegido, o None para «toda la red»."""
        if ambito == DialogoEmisores.TODA_LA_RED:
            return None, "toda la red"
        if ambito == DialogoEmisores.SELECCION:
            return None, "la selección"
        capa = self._buscar_capa_sectores()
        feature = sectores_mod.por_fid(capa, ambito) if capa else None
        if feature is None:
            return None, "toda la red"
        geometria = feature.geometry()
        ct = sectores_mod.transformacion(capa.crs(), self.capa_nodos.crs())
        if ct is not None and geometria is not None:
            from qgis.core import QgsGeometry

            try:
                geometria = QgsGeometry(geometria)
                geometria.transform(ct)
            except Exception:  # noqa: BLE001
                geometria = feature.geometry()
        return geometria, f"el sector «{sectores_mod.etiqueta_de(feature)}»"

    def _emisores_de(self, ambito):
        if ambito == DialogoEmisores.SELECCION:
            return [
                f.id()
                for f in self.capa_nodos.getSelectedFeatures()
                if f["tipo"] == TipoNodo.EMISOR.value
            ]
        geometria, _ = self._geometria_ambito(ambito)
        return edicion_mod.emisores_en(self.capa_nodos, geometria)

    def cambiar_emisores(self):
        if not self._asegurar_capas():
            return
        capa = self._buscar_capa_sectores()
        sectores = sectores_mod.listar(capa) if capa is not None else []
        dialogo = DialogoEmisores(
            self.panel,
            self.panel.catalogo_emisores.emisores,
            sectores,
            lambda ambito: len(self._emisores_de(ambito)),
        )
        if not dialogo.exec():
            return
        ambito = dialogo.ambito()
        _g, donde = self._geometria_ambito(ambito)
        if ambito == DialogoEmisores.SELECCION:
            donde = "la selección"
        fids = self._emisores_de(ambito)
        with self._espera(f"Cambiando {len(fids)} emisor(es) en {donde}…"):
            res = edicion_mod.cambiar_emisores(
                self.capa_nodos,
                fids,
                self.panel.catalogo_emisores,
                emisor=dialogo.emisor(),
                q_nom_lh=dialogo.caudal(),
            )
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")

    def ajustar_longitud(self):
        """Estira o acorta los tramos seleccionados hasta la longitud pedida."""
        red = self._construir_red_laxa()
        if red is None:
            return
        ids = [
            str(f["id"])
            for f in self.capa_tramos.getSelectedFeatures()
            if f["id"] not in (None, "")
        ]
        if not ids:
            self.panel.mensaje(
                "Seleccione en «red_tramos» el tramo que quiere ajustar (o varios "
                "consecutivos) y vuelva a pulsar.",
                "error",
            )
            return
        cadena = red.cadena(ids)
        if cadena is None:
            self.panel.mensaje(
                f"Los {len(ids)} tramo(s) seleccionados no forman un tramo continuo "
                "colgado de la fuente. Seleccione tramos consecutivos y compruebe "
                "la topología con «Sanear topología».",
                "error",
            )
            return
        orden, inicio, fin = cadena
        actual = edicion_mod.longitud_de(self.capa_tramos, orden)
        dialogo = DialogoLongitud(
            self.panel,
            actual,
            len(orden),
            edicion_mod.es_lateral(red, orden),
            not red.aguas_abajo(fin),
            # sin tubería por encima no hay quién absorba: el arranque es la fuente
            hay_tramo_arriba=red.arbol().get(inicio) is not None,
        )
        if not dialogo.exec():
            return

        with self._espera("Ajustando la geometría…"):
            res = edicion_mod.ajustar_longitud(
                self.capa_nodos,
                self.capa_tramos,
                red,
                orden,
                dialogo.longitud(),
                anclaje=dialogo.anclaje(),
            )
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        if res.ok and dialogo.rehacer():
            self._rehacer_lateral(red, orden, res.polilinea)

    def _rehacer_lateral(self, red, ids_tramos, polilinea):
        """Borra los emisores del lateral y los reparte sobre la traza nueva."""
        if len(polilinea) < 2:
            self.panel.mensaje("No se pudo reconstruir la traza del lateral.", "error")
            return
        cadena = red.cadena(ids_tramos)
        inicio = cadena[1] if cadena else None
        with self._espera("Rehaciendo los emisores del lateral…"):
            n_nodos, n_tramos = edicion_mod.borrar_cadena(
                self.capa_nodos, self.capa_tramos, red, ids_tramos
            )
            nuevo = generar_lateral(
                self.capa_nodos,
                self.capa_tramos,
                polilinea,
                self.panel.config_lateral(),
                self.panel.catalogo_tuberias,
                self.panel.leer_parametros(),
                muestreador_dem=self._muestreador(),
                nodo_inicio=inicio,
            )
        self.panel.mensajes(nuevo.mensajes, "info")
        self.panel.mensaje(
            f"Lateral rehecho: se borraron {n_nodos} nodo(s) y {n_tramos} tramo(s), "
            f"y se crearon {nuevo.nodos_creados} nodo(s) y {nuevo.tramos_creados} "
            "tramo(s).",
            "ok",
        )

    # ------------------------------------------------------------------
    # edición topológica: repetir, borrar, invertir, partir, unir
    # ------------------------------------------------------------------

    def _invalidar_red_señalada(self):
        """La red cambió: hay que releerla para el enganche y el resaltado."""
        self._red_señalada = None
        self._refrescar_enganche_local()

    # --- el lienzo y las capas pueden estar en distinto CRS ----------------
    #
    # El ratón da coordenadas del LIENZO —el CRS del proyecto— y la red está en
    # el de sus capas. Mientras son el mismo no se nota nada; en cuanto el
    # usuario cambia el CRS del proyecto, o carga las capas en otro, cada clic
    # cae a kilómetros de la tubería que tiene debajo y NADA responde: ni se
    # elige el tramo, ni se resalta, ni se dibuja donde se pincha. Y no hay
    # ningún error: las dos coordenadas son números perfectamente válidos.

    def _crs_lienzo(self):
        try:
            return self.canvas.mapSettings().destinationCrs()
        except (AttributeError, RuntimeError):
            return None

    def _del_lienzo(self, x: float, y: float):
        """Un punto del ratón, en el CRS de la red."""
        ct = sectores_mod.transformacion(self._crs_lienzo(), self._crs_red())
        if ct is None:
            return float(x), float(y)
        try:
            p = ct.transform(QgsPointXY(float(x), float(y)))
            return p.x(), p.y()
        except Exception:  # noqa: BLE001 - un clic nunca puede tumbar la herramienta
            return float(x), float(y)

    def _al_lienzo(self, partes):
        """Polilíneas de la red, en el CRS del lienzo, para poder pintarlas."""
        if not partes:
            return partes
        ct = sectores_mod.transformacion(self._crs_red(), self._crs_lienzo())
        if ct is None:
            return partes
        salida = []
        for parte in partes:
            try:
                convertida = []
                for px, py in parte:
                    q = ct.transform(QgsPointXY(float(px), float(py)))
                    convertida.append((q.x(), q.y()))
                salida.append(convertida)
            except Exception:  # noqa: BLE001
                salida.append(parte)
        return salida

    def _en_crs_red(self, funcion):
        """Envuelve un callback del ratón para que reciba coordenadas de la red.

        Las herramientas entregan o dos números —un punto— o una lista de
        puntos, así que se atienden las dos formas aquí, en el único sitio por
        el que pasan todas.
        """

        def envoltura(*args):
            if len(args) >= 2 and isinstance(args[0], (int, float)):
                x, y = self._del_lienzo(args[0], args[1])
                return funcion(x, y, *args[2:])
            if args and isinstance(args[0], (list, tuple)):
                puntos = [self._del_lienzo(p[0], p[1]) for p in args[0]]
                return funcion(puntos, *args[1:])
            return funcion(*args)

        return envoltura

    def _resaltado_en_crs_red(self, funcion):
        """Igual, y además devuelve el resaltado al CRS del lienzo para pintarlo."""
        if funcion is None:
            return None

        def envoltura(x, y):
            px, py = self._del_lienzo(x, y)
            return self._al_lienzo(funcion(px, py))

        return envoltura

    def _avisar_crs(self):
        """Dice, una sola vez, que el proyecto y las capas no coinciden."""
        lienzo, red = self._crs_lienzo(), self._crs_red()
        if lienzo is None or red is None or lienzo == red:
            return
        try:
            marca = (lienzo.authid(), red.authid())
        except (AttributeError, RuntimeError):
            return
        if getattr(self, "_crs_avisado", None) == marca:
            return
        self._crs_avisado = marca
        self.panel.mensaje(
            f"El proyecto está en {marca[0]} y las capas de la red en {marca[1]}. "
            "El plugin convierte las coordenadas, así que puede trabajar; pero si "
            "algo cae donde no toca, ponga el proyecto en el CRS de las capas "
            "(Proyecto → Propiedades → SRC).",
            "aviso",
        )

    def _avisar_escala(self):
        """Dice, una vez, si el CRS de la red deforma las distancias.

        Va aparte del aviso de CRS distintos porque son cosas independientes:
        el proyecto y las capas pueden coincidir perfectamente y estar los dos
        en un sistema que mide mal. De hecho es el caso más peligroso, porque
        entonces no hay ningún síntoma: todo responde, todo se dibuja donde
        toca, y las longitudes salen sesgadas sin que nada chirríe.
        """
        if not vivo(self.capa_tramos):
            return
        try:
            factor, aviso = escala_mod.revisar(self.capa_tramos)
        except Exception:  # noqa: BLE001
            return
        if not aviso:
            return
        marca = round(factor, 5)
        if getattr(self, "_escala_avisada", None) == marca:
            return
        self._escala_avisada = marca
        self.panel.mensaje(aviso, "aviso")

    def _tolerancia_mapa(self, pixeles: float = 14.0) -> float:
        """Tolerancia de selección en unidades de la RED, según el zoom.

        Se mide en píxeles y no en metros porque lo que el usuario juzga al
        hacer clic es la distancia en pantalla: a escala 1:200 quince metros
        son media pantalla, y a 1:20 000 son un píxel. Y se devuelve en las
        unidades de la red porque con ella se compara: si el lienzo va en otro
        CRS, la tolerancia del lienzo no significa nada allí.
        """
        try:
            tol = float(self.canvas.mapUnitsPerPixel()) * pixeles
        except (AttributeError, TypeError, ValueError):
            return 1.0
        ct = sectores_mod.transformacion(self._crs_lienzo(), self._crs_red())
        if ct is None or tol <= 0:
            return tol
        try:
            centro = self.canvas.extent().center()
            a = ct.transform(QgsPointXY(centro.x(), centro.y()))
            b = ct.transform(QgsPointXY(centro.x() + tol, centro.y()))
            return math.hypot(b.x() - a.x(), b.y() - a.y()) or tol
        except Exception:  # noqa: BLE001
            return tol

    def _tramos_seleccionados(self):
        if not vivo(self.capa_tramos):
            return []
        return [
            str(f["id"])
            for f in self.capa_tramos.getSelectedFeatures()
            if f["id"] not in (None, "")
        ]

    def _señalar(self, clave: str, ayuda: str, forma: str, color, engancha=False,
                 enganche_propio=None):
        """Deja el ratón esperando un clic sobre un elemento ya dibujado.

        La red se construye una vez, al activar la herramienta, y se guarda: el
        resaltado se consulta en cada movimiento del ratón y reconstruirla ahí
        dejaría el mapa inservible en una red de dos mil emisores.
        """
        if not self._asegurar_capas():
            self._soltar()
            return None
        self._red_señalada = None
        self.herramienta = HerramientaSenalar(
            self.canvas,
            self._tras_dibujar(getattr(self, f"_al_señalar_{clave}")),
            ayuda,
            forma=forma,
            color=color,
            engancha=engancha,
            resaltar=self._resaltado_en_crs_red(getattr(self, f"_resaltar_{clave}", None)),
            enganche_propio=enganche_propio,
        )
        self._usar_herramienta(self.herramienta)
        return self.herramienta

    # --- resaltado bajo el cursor ---------------------------------------

    def _red_en_cache(self):
        """Red construida una sola vez por herramienta activa."""
        if getattr(self, "_red_señalada", None) is None:
            if not vivo(self.capa_nodos) or not vivo(self.capa_tramos):
                return None
            try:
                red, _avisos = constructor.construir_red(
                    self.capa_nodos,
                    self.capa_tramos,
                    self.panel.catalogo_emisores,
                    self.panel.leer_parametros(),
                )
            except Exception:  # noqa: BLE001 - el resaltado nunca puede romper
                return None
            self._red_señalada = red
        return self._red_señalada

    def _geometria_de(self, ids_tramos):
        """Polilíneas de esos tramos, para pintarlas resaltadas."""
        objetivo = set(ids_tramos)
        partes = []
        for f in self.capa_tramos.getFeatures():
            if str(f["id"]) not in objetivo:
                continue
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            trozos = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
            for trozo in trozos:
                if len(trozo) >= 2:
                    partes.append([(p.x(), p.y()) for p in trozo])
        return partes

    def _resaltar_borrar(self, x, y):
        """El lateral entero que se va a borrar."""
        f = topo_mod.tramo_bajo(self.capa_tramos, (x, y), self._tolerancia_mapa())
        red = self._red_en_cache()
        if f is None or red is None:
            return None
        return self._geometria_de(topo_mod.cadena_de(red, str(f["id"])))

    def _resaltar_invertir(self, x, y):
        f = topo_mod.tramo_bajo(self.capa_tramos, (x, y), self._tolerancia_mapa())
        return None if f is None else self._geometria_de([str(f["id"])])

    def _resaltar_partir(self, x, y):
        """La tubería que se va a partir, con una marca en el punto de corte.

        La marca sale del mismo `corte_sugerido` que atiende al clic, así que la
        cruz está donde va a quedar el nodo y no donde cayó el ratón. Cuando el
        corte viene enganchado —un cruce, un nodo encima, un codo— la cruz lleva
        además un rombo alrededor: es la diferencia entre «corto por aquí» y
        «corto exactamente en esto».
        """
        f = topo_mod.tramo_bajo(self.capa_tramos, (x, y), self._tolerancia_mapa())
        if f is None:
            return None
        partes = self._geometria_de([str(f["id"])])
        if not partes:
            return None
        corte = topo_mod.corte_sugerido(
            self.capa_tramos, self.capa_nodos, f, (x, y), self._tolerancia_mapa()
        )
        cx, cy = corte.punto
        brazo = max(self._tolerancia_mapa(6.0), 1e-6)
        partes.append([(cx - brazo, cy), (cx + brazo, cy)])
        partes.append([(cx, cy - brazo), (cx, cy + brazo)])
        if corte.enganchado:
            partes.append(
                [
                    (cx - brazo, cy),
                    (cx, cy + brazo),
                    (cx + brazo, cy),
                    (cx, cy - brazo),
                    (cx - brazo, cy),
                ]
            )
        return partes

    def _resaltar_perfil(self, x, y):
        """La ruta desde la fuente hasta el tramo señalado."""
        f = topo_mod.tramo_bajo(self.capa_tramos, (x, y), self._tolerancia_mapa())
        red = self._red_en_cache()
        if f is None or red is None:
            return None
        ruta = perfil_mod.ruta_desde_fuente(red, str(f["id"]))
        return self._geometria_de(ruta[0]) if ruta else None

    def _resaltar_unir(self, x, y):
        """Los dos tramos que se van a fundir."""
        f = topo_mod.nodo_bajo(self.capa_nodos, (x, y), self._tolerancia_mapa())
        red = self._red_en_cache()
        if f is None or red is None:
            return None
        vecinos = red.adyacencia().get(str(f["id"]), [])
        return self._geometria_de([tid for tid, _ in vecinos])

    def _tramo_en(self, x: float, y: float):
        """(feature, id) del tramo bajo el punto, o (None, None) con aviso."""
        tol = self._tolerancia_mapa()
        f = topo_mod.tramo_bajo(self.capa_tramos, (x, y), tol)
        if f is None:
            self.panel.mensaje(self._por_que_no_hay_tramo((x, y), tol), "aviso")
            return None, None
        return f, str(f["id"])

    def _por_que_no_hay_tramo(self, punto, tolerancia: float) -> str:
        """El mensaje con los números dentro, en vez de «acérquese un poco más».

        Un clic que no encuentra nada puede ser un clic torpe o puede ser que la
        red esté a ochocientos kilómetros porque el proyecto y las capas no
        comparten sistema de coordenadas. Son cosas muy distintas y el mensaje
        de antes valía igual para las dos, que es como no decir nada.
        """
        base = "No hay ninguna tubería bajo el clic."
        try:
            cerca, dist = topo_mod.mas_cercano_con_distancia(
                self.capa_tramos, punto, linea=True
            )
        except Exception:  # noqa: BLE001 - un aviso nunca puede fallar
            cerca, dist = None, None
        if cerca is None or dist is None:
            return base + " La capa de tramos no tiene ninguna tubería dibujada."
        base += (
            f" La más cercana ({cerca['id']}) está a {dist:,.2f} m y la "
            f"tolerancia del clic es {tolerancia:,.2f} m."
        )
        if dist > max(100.0, tolerancia * 1000):
            lienzo, red = self._crs_lienzo(), self._crs_red()
            try:
                codigos = (lienzo.authid(), red.authid())
            except (AttributeError, RuntimeError):
                codigos = None
            if codigos and codigos[0] != codigos[1]:
                base += (
                    f" Esa distancia es disparatada: el proyecto está en "
                    f"{codigos[0]} y las capas en {codigos[1]}. Ponga el proyecto "
                    "en el CRS de las capas (Proyecto → Propiedades → SRC)."
                )
            else:
                base += " Esa distancia es disparatada: revise dónde está dibujada la red."
        else:
            base += " Acérquese un poco más o haga clic más cerca de la línea."
        return base

    # --- repetir ------------------------------------------------------

    def repetir_lateral(self):
        """Copia el lateral seleccionado N veces a lo largo del portalateral."""
        red = self._construir_red_laxa()
        if red is None:
            return
        ids = self._tramos_seleccionados()
        if not ids:
            self.panel.mensaje(
                "Seleccione en «red_tramos» el lateral que quiere repetir —o un "
                "tramo suyo— y vuelva a pulsar.",
                "error",
            )
            return
        if len(ids) == 1:
            ids = topo_mod.cadena_de(red, ids[0])
        cadena = red.cadena(ids)
        if cadena is None:
            self.panel.mensaje(
                "Los tramos seleccionados no forman un lateral continuo colgado de "
                "la fuente. Compruebe la topología con «Sanear topología».",
                "error",
            )
            return
        orden, inicio, _fin = cadena
        largo = edicion_mod.longitud_de(self.capa_tramos, orden)
        emisores = sum(
            1
            for nid in topo_mod._recorrer(red, orden, inicio)
            if nid in red.nodos and red.nodos[nid].es_consumo
        )
        poligono, retiro = self._sector_de(inicio, red)
        dialogo = DialogoRepetir(
            self.panel,
            len(orden),
            largo,
            emisores,
            separacion=self.panel.spn_sep_lateral.value()
            if hasattr(self.panel, "spn_sep_lateral")
            else 5.0,
            hay_sector=poligono is not None,
            retiro=retiro,
        )
        if not dialogo.exec():
            return
        with self._espera(f"Repitiendo el lateral {dialogo.copias()} vez(ces)…"):
            res = topo_mod.repetir_cadena(
                self.capa_nodos,
                self.capa_tramos,
                red,
                orden,
                dialogo.copias(),
                dialogo.separacion(),
                poligono=poligono if dialogo.recortar() else None,
                retiro=dialogo.retiro(),
                tolerancia=max(0.05, self._tolerancia_mapa(3.0)),
            )
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        self._refrescar_enganche_local()

    def _sector_de(self, id_nodo, red):
        """Polígono del sector que contiene al nodo, y su retiro. (None, 0) si no hay.

        El punto viene en el CRS de la red y la capa de sectores puede estar en
        otro, así que se transforma en los dos sentidos: el punto para buscar, y
        el polígono para recortar.
        """
        capa = self._buscar_capa_sectores()
        nodo = red.nodos.get(id_nodo)
        if capa is None or nodo is None:
            return None, 0.0
        ida = sectores_mod.transformacion(self._crs_red(), capa.crs())
        punto = sectores_mod.transformar_punto(QgsPointXY(nodo.x, nodo.y), ida)
        feature = sectores_mod.sector_en(capa, punto)
        if feature is None:
            return None, 0.0
        vuelta = sectores_mod.transformacion(capa.crs(), self._crs_red())
        poligono = sectores_mod.poligono_de(feature, punto, vuelta)
        return poligono, sectores_mod.retiro_de(feature, 0.0)

    # --- borrar el lateral ---------------------------------------------

    def activar_borrar_lateral(self):
        self._señalar(
            "borrar",
            "Borrar lateral: clic en cualquier tramo del lateral que sobra.",
            "aspa",
            QColor(217, 43, 43, 220),
        )

    def _al_señalar_borrar(self, x, y):
        red = self._construir_red_laxa()
        if red is None:
            return
        _f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        orden = topo_mod.cadena_de(red, tid)
        if not orden:
            self.panel.mensaje(f"El tramo {tid} no está en la red construida.", "error")
            return
        largo = edicion_mod.longitud_de(self.capa_tramos, orden)
        cadena = red.cadena(orden)
        nodos = topo_mod._recorrer(red, orden, cadena[1]) if cadena else []
        cuelga = red.aguas_abajo(cadena[2]) if cadena else []
        aviso = ""
        if cuelga:
            aviso = (
                f"\n\nATENCIÓN: del extremo cuelgan {len(cuelga)} nodo(s) más, que "
                "quedarían desconectados de la fuente."
            )
        if not _confirmar(
            self.panel,
            "Borrar el lateral",
            f"Se borrarán {len(orden)} tramo(s) ({largo:.1f} m) y "
            f"{max(0, len(nodos) - 1)} nodo(s), incluidos sus emisores.\n\n"
            f"Empieza en {cadena[1] if cadena else '?'} y termina en "
            f"{cadena[2] if cadena else '?'}.{aviso}",
        ):
            return
        with self._espera("Borrando el lateral…"):
            n_nodos, n_tramos = edicion_mod.borrar_cadena(
                self.capa_nodos, self.capa_tramos, red, orden
            )
        self.panel.mensaje(
            f"Lateral borrado: {n_tramos} tramo(s) y {n_nodos} nodo(s).", "ok"
        )
        self._invalidar_red_señalada()

    # --- invertir ------------------------------------------------------

    def activar_invertir(self):
        self._señalar(
            "invertir",
            "Invertir sentido: clic en el tramo que está al revés.",
            "doble_triangulo",
            QColor(224, 138, 30, 230),
        )

    def _al_señalar_invertir(self, x, y):
        _f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        res = topo_mod.invertir_tramos(self.capa_tramos, [tid])
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        self._invalidar_red_señalada()

    # --- partir --------------------------------------------------------

    def activar_partir(self):
        self._señalar(
            "partir",
            "Partir tramo: clic sobre la tubería, donde va la derivación. "
            "Engancha a los cruces con otras tuberías, a los nodos que estén "
            "encima y a los codos.",
            "rombo",
            QColor(217, 43, 43, 220),
            enganche_propio=self._corte_enganchado,
        )

    def _corte_de(self, x, y, tolerancia=None):
        """El corte que corresponde al clic, ya enganchado. None si no hay tubería."""
        if not vivo(self.capa_tramos):
            return None
        tol = self._tolerancia_mapa() if tolerancia is None else tolerancia
        f = topo_mod.tramo_bajo(self.capa_tramos, (x, y), tol)
        if f is None:
            return None
        return topo_mod.corte_sugerido(
            self.capa_tramos, self.capa_nodos, f, (x, y), tol
        )

    def _corte_enganchado(self, x, y, tolerancia):
        """Enganche de «Partir tramo», para la vista previa y para el clic.

        Devuelve None cuando no hay nada a lo que engancharse, y entonces la
        herramienta usa el punto crudo: el enganche aquí acerca el corte a un
        punto notable, pero nunca impide cortar donde a uno le apetezca.
        """
        corte = self._corte_de(x, y, tolerancia)
        return corte.punto if corte is not None and corte.enganchado else None

    def _al_señalar_partir(self, x, y):
        if not self._asegurar_capas():
            return
        f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        corte = topo_mod.corte_sugerido(
            self.capa_tramos, self.capa_nodos, f, (x, y), self._tolerancia_mapa()
        )
        res = topo_mod.partir_tramo(
            self.capa_nodos, self.capa_tramos, tid, corte.punto
        )
        if res.ok and corte.enganchado:
            res.mensajes.append(f"Cortado {corte.explicacion()}.")
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        self._invalidar_red_señalada()

    # --- unir ----------------------------------------------------------

    def activar_unir(self):
        self._señalar(
            "unir",
            "Unir tramos: clic en el nodo de paso que sobra.",
            "circulo",
            QColor(31, 157, 85, 230),
            engancha=True,
        )

    def _al_señalar_unir(self, x, y):
        red = self._construir_red_laxa()
        if red is None:
            return
        f = topo_mod.nodo_bajo(self.capa_nodos, (x, y), self._tolerancia_mapa())
        if f is None:
            self.panel.mensaje(
                "No hay ningún nodo bajo el clic. Acérquese un poco más.", "aviso"
            )
            return
        res = topo_mod.unir_en_nodo(
            self.capa_nodos, self.capa_tramos, red, str(f["id"])
        )
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        self._invalidar_red_señalada()

    # ------------------------------------------------------------------
    # verificar y perfil
    # ------------------------------------------------------------------

    def verificar_red(self):
        """Lista los problemas de la red y deja saltar de uno a otro."""
        if not self._asegurar_capas():
            return
        red, avisos = constructor.construir_red(
            self.capa_nodos,
            self.capa_tramos,
            self.panel.catalogo_emisores,
            self.panel.leer_parametros(),
        )
        self.panel.mensajes(avisos)
        con_resultados = self._traer_resultados(red)
        with self._espera("Revisando la red…"):
            problemas = revision_mod.revisar(
                red,
                posiciones=self._posiciones_nodos(),
                longitudes=self._longitudes_dibujadas(),
                tolerancia=max(0.01, self._tolerancia_mapa(1.0)),
            )
        self._avisar_escala()
        if not con_resultados:
            self.panel.mensaje(
                "La revisión del gradiente hidráulico necesita un cálculo: sin "
                "caudal no hay gradiente. Calcule y vuelva a verificar.",
                "info",
            )
        resumen = revision_mod.resumen(problemas)
        self.panel.mensaje(resumen, "ok" if not problemas else "aviso")
        if not problemas:
            return
        DialogoRevision(self.panel, problemas, resumen, self._ir_al_problema).exec()

    def _traer_resultados(self, red) -> int:
        """Copia al modelo nuevo los resultados del último cálculo. Cuántos.

        Solo para los tramos que siguen siendo el mismo: mismo id y mismo
        diámetro. Si el usuario cambió una tubería y no ha vuelto a calcular,
        ese tramo se queda sin resultados y no se le revisa el gradiente, que es
        mejor que revisarlo con números de antes y darle un veredicto sobre un
        diseño que ya no existe.
        """
        anterior = getattr(self, "red", None)
        if anterior is None:
            return 0
        traidos = 0
        for tid, t in red.tramos.items():
            viejo = anterior.tramos.get(tid)
            if viejo is None or viejo.grad_hidraulico is None:
                continue
            di_nuevo = t.tuberia.di_mm if t.tuberia else None
            di_viejo = viejo.tuberia.di_mm if viejo.tuberia else None
            if di_nuevo != di_viejo:
                continue
            t.caudal_m3s, t.velocidad = viejo.caudal_m3s, viejo.velocidad
            t.hf, t.hf_continua, t.hf_local_m = viejo.hf, viejo.hf_continua, viejo.hf_local_m
            t.grad_hidraulico = viejo.grad_hidraulico
            traidos += 1
        return traidos

    def _avisar_gradiente(self, red):
        """Tras calcular, avisa de las tuberías que pierden demasiado por metro."""
        for problema in revision_mod.gradientes(red):
            self.panel.mensaje(f"{problema.titulo}. {problema.detalle}", "aviso")

    def _avisar_valvulas(self, red):
        """Lo que el solver interno no sabe de las válvulas que hay dibujadas."""
        for problema in revision_mod.valvulas(red):
            self.panel.mensaje(
                f"{problema.titulo}. {problema.detalle}",
                "error" if problema.bloquea else "aviso",
            )

    def _posiciones_nodos(self):
        salida = {}
        for f in self.capa_nodos.getFeatures():
            g = f.geometry()
            if f["id"] and g is not None and not g.isEmpty():
                p = g.asPoint()
                salida[str(f["id"])] = (p.x(), p.y())
        return salida

    def _longitudes_dibujadas(self):
        salida = {}
        for f in self.capa_tramos.getFeatures():
            if not f["id"]:
                continue
            g = f.geometry()
            if g is not None and not g.isEmpty():
                salida[str(f["id"])] = g.length()
        return salida

    def _ir_al_problema(self, problema):
        """Selecciona los elementos del problema y acerca el mapa a ellos."""
        capas = ((self.capa_nodos, problema.nodos), (self.capa_tramos, problema.tramos))
        caja = None
        for capa, ids in capas:
            if not vivo(capa):
                continue
            objetivo = set(ids)
            fids = [f.id() for f in capa.getFeatures() if str(f["id"]) in objetivo]
            capa.selectByIds(fids)
            if not fids:
                continue
            propia = capa.boundingBoxOfSelected()
            caja = propia if caja is None else caja.combineExtentWith(propia) or caja
        if caja is not None and not caja.isEmpty():
            caja.grow(max(caja.width(), caja.height(), 10.0) * 0.25)
            self.canvas.setExtent(caja)
            self.canvas.refresh()

    def activar_perfil(self):
        self._señalar(
            "perfil",
            "Perfil longitudinal: clic en el tramo hasta donde quiere ver el perfil.",
            "triangulo",
            QColor(30, 111, 217, 230),
        )

    def _al_señalar_perfil(self, x, y):
        red = self._construir_red_laxa()
        if red is None:
            return
        _f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        # La red se acaba de reconstruir desde las capas, y eso lee el modelo
        # pero no los resultados: sin esto el perfil sale siempre sin línea
        # piezométrica, aunque se venga de calcular.
        res_mod.leer_resultados(self.capa_nodos, self.capa_tramos, red)
        ruta = perfil_mod.ruta_desde_fuente(red, tid)
        terreno = None
        if ruta is not None:
            terreno = self._terreno_de(red, ruta[0], ruta[1])
        p = perfil_mod.perfil_hasta(red, tid, terreno)
        if p.vacio:
            self.panel.mensajes(p.avisos, "error")
            return
        gui_perfil.DialogoPerfil(self.panel, p).exec()

    def _terreno_de(self, red, orden, inicio):
        """Perfil fino del MDE a lo largo de la ruta, si hay MDE cargado."""
        muestreador = self._muestreador()
        if muestreador is None:
            return None
        geometrias = {}
        objetivo = set(orden)
        for f in self.capa_tramos.getFeatures():
            tid = str(f["id"])
            if tid not in objetivo:
                continue
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            partes = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
            if partes and partes[0]:
                geometrias[tid] = [(pt.x(), pt.y()) for pt in partes[0]]
        traza = perfil_mod.coordenadas_ruta(red, orden, inicio, geometrias)
        if len(traza) < 2:
            return None
        try:
            return muestreador.perfil([QgsPointXY(*p) for p in traza], paso=5.0)
        except Exception:  # noqa: BLE001 - el perfil sin terreno sigue sirviendo
            return None

    # ------------------------------------------------------------------
    # diseño agronómico
    # ------------------------------------------------------------------

    def abrir_agronomia(self):
        """Del cultivo al caudal del emisor, y de ahí a los parámetros de dibujo."""
        dialogo = DialogoAgronomia(
            self.panel,
            catalogo_emisores=self.panel.catalogo_emisores,
            latitud=self._latitud_sugerida(),
            altitud=self._altitud_sugerida(),
            area_ha=self._area_sectores_ha(),
        )
        if not dialogo.exec():
            return
        res = dialogo.resultado
        if res is None or not res.ok:
            self.panel.mensajes(res.mensajes if res else [], "error")
            return
        self.res_agronomia = res
        self.panel.mensajes(dialogo.informe(), "aviso" if res.alertas else "ok")
        if not dialogo.aplicar_al_dibujo():
            return
        self._aplicar_agronomia(res, dialogo.emisor_del_catalogo())

    def _aplicar_agronomia(self, res, emisor):
        """Lleva el resultado a la pestaña Dibujo del panel."""
        parametros = agro_mod.parametros_de_dibujo(res)
        cambios = []
        if vivo(self.panel.spn_sep_emisor) and parametros["separacion_emisores"] > 0:
            self.panel.spn_sep_emisor.setValue(parametros["separacion_emisores"])
            cambios.append(f"separación entre emisores {parametros['separacion_emisores']:g} m")
        if vivo(self.panel.spn_sep_lateral) and parametros["separacion_laterales"] > 0:
            self.panel.spn_sep_lateral.setValue(parametros["separacion_laterales"])
            cambios.append(f"entre laterales {parametros['separacion_laterales']:g} m")
        if emisor is not None:
            indice = self.panel.cmb_emisor.findData(emisor)
            if indice >= 0:
                self.panel.cmb_emisor.setCurrentIndex(indice)
                cambios.append(f"emisor «{emisor.nombre}»")
        else:
            self.panel.mensaje(
                f"El cálculo pide {parametros['q_emisor']:g} L/h por emisor y en el "
                "catálogo no hay ninguno con ese caudal. Elija uno a mano o "
                "cárguelo en el catálogo de emisores.",
                "aviso",
            )
        if cambios:
            self.panel.mensaje(
                "Parámetros de dibujo actualizados: " + ", ".join(cambios) + ".", "ok"
            )

    def _latitud_sugerida(self) -> float:
        """Latitud del centro de la vista, para no teclearla.

        Las capas están en UTM, así que hay que transformar a geográficas; si
        eso falla, se deja el valor por defecto y el usuario lo escribe.
        """
        try:
            from qgis.core import (
                QgsCoordinateReferenceSystem,
                QgsCoordinateTransform,
            )

            origen = self._crs_red()
            if origen is None or not origen.isValid():
                return -6.5
            destino = QgsCoordinateReferenceSystem("EPSG:4326")
            centro = self.canvas.extent().center()
            ct = QgsCoordinateTransform(origen, destino, QgsProject.instance())
            return round(ct.transform(centro).y(), 3)
        except Exception:  # noqa: BLE001 - la latitud es una comodidad, no un dato
            return -6.5

    def _area_sectores_ha(self) -> float:
        """Superficie de los sectores dibujados, en hectáreas."""
        capa = self._buscar_capa_sectores()
        if capa is None:
            return 1.0
        total = 0.0
        for f in capa.getFeatures():
            g = f.geometry()
            if g is not None and not g.isEmpty():
                total += g.area()
        return round(total / 10000.0, 3) if total > 0 else 1.0

    # ------------------------------------------------------------------
    # bomba: la ficha del fabricante
    # ------------------------------------------------------------------

    def abrir_ficha_bomba(self):
        """Ventana para teclear la curva tal como viene en la ficha."""
        if self.catalogo_bombas is None:
            propias, avisos = almacen_mod.cargar_bombas()
            # las de fábrica se añaden aquí y no se guardan: así una corrección
            # de la transcripción llega a todos los proyectos con la versión
            self.catalogo_bombas = almacen_mod.con_las_de_fabrica(propias)
            self.panel.mensajes(avisos, "aviso")
        dialogo = DialogoBomba(
            self.panel,
            curva=self.panel.curva_bomba(),
            catalogo=self.catalogo_bombas,
            velocidad=self.panel.spn_vel_bomba.value(),
            altitud=self._altitud_sugerida(),
        )
        if not dialogo.exec():
            return
        curva = dialogo.curva()
        if curva is None:
            return
        self.panel.poner_curva_bomba(curva)
        partes = [f"Curva de «{curva.nombre or 'la bomba'}» con {len(curva.puntos)} punto(s)"]
        bep = curva.bep()
        if bep is not None:
            partes.append(
                f"mejor eficiencia {bep[1] * 100:.0f}% a {bep[0] * 1000:.2f} L/s"
            )
        if curva.npshr:
            succion, hf, altitud, temp = dialogo.datos_succion()
            comprobacion = npsh_mod.comprobar(
                max(v for _, v in curva.npshr), succion, hf, altitud, temp
            )
            partes.append(f"NPSH disponible {comprobacion.npsh_disponible:.2f} m")
            self.panel.mensajes(
                comprobacion.mensajes,
                "error" if comprobacion.veredicto == "cavita" else "aviso",
            )
        self.panel.mensaje(". ".join(partes) + ".", "ok")

    def _altitud_sugerida(self) -> float:
        """Altitud del sitio, tomada de la cota de la fuente si ya la hay.

        Sirve para el NPSH: la presión atmosférica depende de ella, y teclearla
        otra vez cuando el MDE ya la dio es pedirle al usuario un dato que el
        proyecto conoce.
        """
        if not vivo(self.capa_nodos):
            return 0.0
        cotas = []
        for f in self.capa_nodos.getFeatures():
            try:
                cota = float(f["cota"] or 0.0)
            except (TypeError, ValueError, KeyError):
                continue
            if cota > 0:
                cotas.append(cota)
        return round(sum(cotas) / len(cotas), 0) if cotas else 0.0

    # ------------------------------------------------------------------
    # sectores de riego
    # ------------------------------------------------------------------

    def _buscar_capa_sectores(self):
        if vivo(self.capa_sectores):
            return self.capa_sectores
        self.capa_sectores = capas_mod.buscar_capa_sectores()
        return self.capa_sectores

    def crear_capa_sectores(self):
        """Añade la capa de sectores al GeoPackage de la red."""
        if not self._asegurar_capas():
            return
        ruta = capas_mod.ruta_gpkg_de(self.capa_nodos)
        if ruta is None:
            self.panel.mensaje(
                "Las capas de la red no vienen de un GeoPackage, así que no sé "
                "dónde crear la de sectores. Use «Crear capas del proyecto…» o "
                "cree usted una capa de polígonos llamada «riego_sectores».",
                "error",
            )
            return
        crs = self.capa_nodos.crs()
        epsg = crs.postgisSrid() or 32718
        capa, msgs = capas_mod.asegurar_capa_sectores(ruta, epsg)
        self.panel.mensajes(msgs)
        if capa is None:
            return
        self.capa_sectores = capa
        capas_mod.registrar(self.capa_nodos, self.capa_tramos, capa)
        res_mod.estilo_sectores(capa)
        self.recargar_sectores()

    def recargar_sectores(self, avisar: bool = True):
        capa = self._buscar_capa_sectores()
        filas = sectores_mod.listar(capa) if capa is not None else []
        if vivo(self.panel):
            self.panel.recargar_sectores(filas)
        if avisar and vivo(self.panel):
            if capa is None:
                self.panel.mensaje(
                    "No hay capa de sectores en el proyecto. Use «Crear capa».",
                    "aviso",
                )
            else:
                self.panel.mensaje(
                    f"{len(filas)} sector(es) en «{capa.name()}».", "ok"
                )

    def activar_sector(self):
        if self._buscar_capa_sectores() is None:
            self.panel.mensaje(
                "No hay capa de sectores: pulse «Crear capa» antes de dibujar.",
                "error",
            )
            self._soltar()
            return
        self.herramienta = HerramientaSector(self.canvas, self._tras_dibujar(self._crear_sector))
        self._usar_herramienta(self.herramienta)

    # --- sectorizar -----------------------------------------------------

    def activar_sectorizar(self):
        """Deja el ratón esperando la línea de referencia del reparto."""
        if self._buscar_capa_sectores() is None:
            self.panel.mensaje(
                "No hay capa de sectores: dibuje primero el lindero del lote con "
                "«Dibujar sector de riego».",
                "error",
            )
            self._soltar()
            return
        self.panel.mensaje(
            "Sectorizar: dibuje con dos clics la línea que marca la dirección de "
            "la rejilla —las líneas de siembra, el camino— empezando DENTRO del "
            "lote que quiere partir.",
            "info",
        )
        self.herramienta = HerramientaLineaReferencia(
            self.canvas, self._tras_dibujar(self._sectorizar_con_linea)
        )
        self._usar_herramienta(self.herramienta)

    def _sectorizar_con_linea(self, coords):
        """La línea ya está dibujada: elegir el lote, preguntar y partir.

        El lote es el que contiene el PRIMER clic. Podría pedirse seleccionado
        en la tabla, pero entonces sectorizar serían dos gestos en dos sitios
        distintos; así es uno solo y se ve lo que se está haciendo.
        """
        capa = self._buscar_capa_sectores()
        if capa is None or len(coords) < 2:
            return
        ida = sectores_mod.transformacion(self._crs_red(), capa.crs())
        punto = sectores_mod.transformar_punto(QgsPointXY(*coords[0]), ida)
        feature = sectores_mod.sector_en(capa, punto)
        if feature is None:
            feature = sectores_mod.sector_del_trazo(
                capa, [sectores_mod.transformar_punto(QgsPointXY(*p), ida) for p in coords]
            )
        if feature is None:
            self.panel.mensaje(
                "El primer clic no cayó dentro de ningún sector. Empiece la línea "
                "dentro del lote que quiere partir.",
                "error",
            )
            return

        area_ha = 0.0
        try:
            area_ha = feature.geometry().area() / 10_000.0
        except (AttributeError, RuntimeError):
            pass
        azimut = sec_mod.azimut_de(tuple(coords[0]), tuple(coords[-1]))
        dialogo = DialogoSectorizar(
            self.panel, area_ha, self._opciones_sectorizar, azimut=azimut
        )
        if not dialogo.exec():
            return
        self._opciones_sectorizar = dialogo.opciones()
        # la dirección definitiva puede venir corregida a mano en la ventana,
        # así que la línea se rehace con ella conservando el punto de arranque
        coords = sec_mod.linea_con_azimut(coords, dialogo.azimut())

        plan = {
            "capa": capa,
            "feature": feature,
            "coords": list(coords),
            "ct": ida,
            "borrar": dialogo.borrar_original(),
            "guardar_calles": dialogo.guardar_calles(),
            "ancho_carretera": dialogo.ancho_carretera(),
        }
        eleccion = dialogo.carretera()
        if eleccion == dlg_sec.CARRETERA_DIBUJADA:
            self._plan_sectorizar = plan
            self.panel.mensaje(
                "Ahora trace la carretera principal: clic para cada vértice y "
                f"clic derecho para terminar. Ancho {plan['ancho_carretera']:g} m.",
                "info",
            )
            self.herramienta = HerramientaLineaReferencia(
                self.canvas, self._tras_dibujar(self._sectorizar_con_carretera)
            )
            self.herramienta.max_puntos = 0     # la carretera puede tener codos
            self._usar_herramienta(self.herramienta)
            return
        if eleccion == dlg_sec.CARRETERA_DE_CAPA:
            plan["carretera"] = self._traza_de_capa()
            if plan["carretera"] is None:
                return
        self._ejecutar_sectorizado(plan)

    def _sectorizar_con_carretera(self, traza):
        """Segundo trazo: la carretera. Con él ya se puede partir el lote."""
        plan = getattr(self, "_plan_sectorizar", None)
        self._plan_sectorizar = None
        if not plan:
            return
        plan["carretera"] = list(traza) if len(traza) >= 2 else None
        if plan["carretera"] is None:
            self.panel.mensaje(
                "La carretera necesita al menos dos puntos: no se aplicó.", "aviso"
            )
        self._ejecutar_sectorizado(plan)

    def _traza_de_capa(self):
        """La línea de una capa ya cargada, para usarla como carretera."""
        capas = [
            c for c in QgsProject.instance().mapLayers().values()
            if isinstance(c, QgsVectorLayer) and c.geometryType() == capas_mod.GEOM_LINEA
        ]
        if not capas:
            self.panel.mensaje(
                "No hay ninguna capa de líneas cargada de la que tomar la "
                "carretera. Cárguela, o elija «dibujarla ahora».",
                "error",
            )
            return None
        dialogo = DialogoTrazaCarretera(self.panel, capas)
        if not dialogo.exec():
            return None
        traza = dialogo.traza()
        if traza is None:
            self.panel.mensaje(
                "Esa capa no tiene ninguna línea seleccionada ni dibujada.", "error"
            )
        return traza

    def _ejecutar_sectorizado(self, plan):
        with self._espera("Partiendo el lote…"):
            res = sectorizar_mod.sectorizar(
                plan["capa"],
                plan["feature"],
                plan["coords"],
                self._opciones_sectorizar,
                ct=plan["ct"],
                borrar_original=plan["borrar"],
                carretera=plan.get("carretera"),
                ancho_carretera=plan["ancho_carretera"] if plan.get("carretera") else 0.0,
            )
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        if not res.ok:
            return
        if res.calles and plan["guardar_calles"]:
            self._guardar_calles(plan["capa"], res)
        self._refrescar_enganche_local()
        self.panel.mensaje(
            "Revise el reparto y ajuste a mano lo que haga falta: la rejilla no "
            "sabe dónde está el río.",
            "info",
        )

    def _guardar_calles(self, capa_sectores, res):
        """Escribe las calles en riego_calles, creándola si hace falta."""
        ruta = ""
        try:
            ruta = capa_sectores.source().split("|", 1)[0]
        except (AttributeError, RuntimeError):
            pass
        if not ruta:
            self.panel.mensaje(
                "No se pudo localizar el GeoPackage: las calles no se guardaron.",
                "aviso",
            )
            return
        epsg = 32718
        try:
            epsg = capa_sectores.crs().postgisSrid() or epsg
        except (AttributeError, RuntimeError):
            pass
        capa_calles, msgs = capas_mod.asegurar_capa_calles(ruta, epsg)
        self.panel.mensajes(msgs)
        if capa_calles is None:
            return
        cuantas, errores = sectorizar_mod.escribir_calles(capa_calles, res.calles)
        self.panel.mensajes(errores, "aviso")
        if cuantas:
            capas_mod.registrar(None, None, None, extra=[capa_calles])
            self.panel.mensaje(
                f"{cuantas} calles guardadas en «{capas_mod.CAPA_CALLES}» "
                f"({res.area_calles_ha:.2f} ha; los cruces cuentan una vez).",
                "ok",
            )

    def _crs_red(self):
        if vivo(self.capa_nodos):
            try:
                return self.capa_nodos.crs()
            except (AttributeError, RuntimeError):
                pass
        try:
            return self.canvas.mapSettings().destinationCrs()
        except (AttributeError, RuntimeError):
            return None

    def _crear_sector(self, coords):
        capa = self._buscar_capa_sectores()
        if capa is None:
            return
        sid, msgs = sectores_mod.crear_sector(
            capa,
            coords,
            nombre=self.panel.nombre_sector_nuevo(),
            retiro=self.panel.spn_retiro.value(),
            ct=sectores_mod.transformacion(self._crs_red(), capa.crs()),
        )
        self.panel.mensajes(msgs, "ok" if sid else "error")
        if sid is None:
            return
        self.recargar_sectores(avisar=False)
        # dejar seleccionado el sector recién dibujado
        for fid, etiqueta in sectores_mod.listar(capa):
            f = capa.getFeature(fid)
            if f.isValid() and str(f["id"]) == sid:
                indice = self.panel.cmb_sector.findData(int(fid))
                if indice >= 0:
                    self.panel.cmb_sector.setCurrentIndex(indice)
                break

    def _con_sector(self, cfg, coords):
        """Añade a la configuración el sector que corresponde al trazo.

        El retiro guardado en el propio sector manda sobre el del panel cuando
        este está en cero: así cada parcela recuerda su calle o su cerco.
        """
        poligono, retiro = self._sector_para(coords)
        if poligono is None:
            return replace(cfg, sector=None)
        if retiro > 0 and cfg.retiro_borde <= 0:
            self.panel.mensaje(
                f"Retiro de {retiro:.1f} m tomado del sector «{poligono.nombre}»."
            )
            return replace(cfg, sector=poligono, retiro_borde=retiro)
        return replace(cfg, sector=poligono)

    def _sector_para(self, coords):
        """(polígono, retiro) del sector que corresponde al trazo, según el combo."""
        eleccion = self.panel.sector_elegido()
        if eleccion is None:
            return None, 0.0
        capa = self._buscar_capa_sectores()
        if capa is None:
            if eleccion == "auto":
                return None, 0.0
            self.panel.mensaje("No encuentro la capa de sectores.", "aviso")
            return None, 0.0
        # el trazo viene en el CRS de la red; el sector puede estar en otro
        hacia_capa = sectores_mod.transformacion(self._crs_red(), capa.crs())
        hacia_red = sectores_mod.transformacion(capa.crs(), self._crs_red())
        coords_capa = sectores_mod.transformar_puntos(coords, hacia_capa)

        if eleccion == "auto":
            feature = sectores_mod.sector_del_trazo(capa, coords_capa)
            if feature is None:
                self.panel.mensaje(
                    "El trazo no cae sobre ningún sector: se usa el largo fijo. "
                    "Dibuje el sector primero o elíjalo en la lista.",
                    "aviso",
                )
                return None, 0.0
        else:
            feature = sectores_mod.por_fid(capa, eleccion)
            if feature is None:
                self.panel.mensaje("El sector elegido ya no está en la capa.", "aviso")
                return None, 0.0
        punto = QgsPointXY(*coords_capa[0]) if coords_capa else None
        return (
            sectores_mod.poligono_de(feature, punto, hacia_red),
            sectores_mod.retiro_de(feature),
        )

    def muestrear_cotas(self):
        if not self._asegurar_capas():
            return
        dem = self.panel.dem_seleccionado()
        if dem is None:
            self.panel.mensaje("Seleccione un MDE en la pestaña Proyecto.", "error")
            return
        n, sin_dato = dem_mod.actualizar_cotas(self.capa_nodos, dem)
        self.panel.mensaje(
            f"Cotas actualizadas en {n} nodos"
            + (f"; {sin_dato} fuera del MDE." if sin_dato else "."),
            "aviso" if sin_dato else "ok",
        )

    # ------------------------------------------------------------------
    # herramientas de dibujo
    # ------------------------------------------------------------------

    def _muestreador(self):
        dem = self.panel.dem_seleccionado()
        if dem is None or not vivo(self.capa_nodos):
            return None
        return dem_mod.MuestreadorDEM(dem, self.capa_nodos.crs())

    # --- autoensamblado ------------------------------------------------

    def _capas_enganchables(self):
        return [
            c
            for c in (self.capa_nodos, self.capa_tramos, self._buscar_capa_sectores())
            if vivo(c)
        ]

    def _soltar(self):
        """Deja la barra sin ninguna herramienta marcada.

        Se llama cuando una herramienta no llega a activarse —faltan las capas,
        falta la curva de la bomba—: si no, el botón se quedaría hundido
        sugiriendo que el plugin está esperando un clic que nadie va a atender.
        """
        self._clave_activa = None
        if self.barra is not None:
            self.barra.marcar(None)

    def _usar_herramienta(self, herramienta):
        """Activa la herramienta y, con ella, el autoensamblado.

        Se enciende el del proyecto —para que también enganchen las herramientas
        de digitalización de QGIS— y se le da a la herramienta el enganche propio
        del plugin, que funciona pase lo que pase con la configuración.
        """
        self._avisar_crs()
        self._avisar_escala()
        self._activar_enganche()
        self._refrescar_enganche_local(herramienta)
        self.canvas.setMapTool(herramienta)
        if self.barra is not None:
            self.barra.marcar(self._clave_activa)

    def _tras_dibujar(self, funcion):
        """Envuelve el callback de una herramienta para releer el enganche.

        Sin esto, el segundo lateral no se engancharía al nodo que acaba de
        crear el primero: el índice del plugin seguiría siendo el de antes.
        """

        funcion = self._en_crs_red(funcion)

        def envoltura(*args):
            try:
                return funcion(*args)
            finally:
                self._refrescar_enganche_local()

        return envoltura

    def _refrescar_enganche_local(self, herramienta=None):
        """Relee la geometría de las capas para el enganche propio."""
        capas = self._capas_enganchables()
        try:
            self.enganche_local.refrescar(capas)
        except Exception as exc:  # noqa: BLE001 - nunca impide dibujar
            self.panel.mensaje(
                f"No se pudo preparar el enganche del plugin ({type(exc).__name__}).",
                "aviso",
            )
        destino = herramienta if herramienta is not None else self.herramienta
        if destino is not None:
            destino.enganche_local = self.enganche_local
            if vivo(self.panel):
                destino.tolerancia_px = self.panel.tolerancia_enganche()

    def _activar_enganche(self):
        if not vivo(self.panel) or not self.panel.enganche_pedido():
            self.enganche.restaurar()
            return
        capas = self._capas_enganchables()
        if not capas:
            return
        tolerancia = self.panel.tolerancia_enganche()
        primera_vez = not self.enganche.activo
        avisos = self.enganche.activar(
            capas, tolerancia, todas_las_capas=self.panel.enganche_a_todas()
        )
        if avisos:
            self.panel.mensajes(avisos)
            return
        if primera_vez and not self._enganche_avisado:
            self.panel.mensaje(self.enganche.descripcion(capas, tolerancia))
            self._enganche_avisado = True

    def _al_cambiar_herramienta(self, nueva=None, _vieja=None):
        """Devuelve el autoensamblado del proyecto al salir de una herramienta nuestra.

        Se compara por clase y no por identidad: la señal entrega el puntero de
        C++ y no siempre vuelve envuelto en el mismo objeto de Python.
        """
        if isinstance(nueva, (HerramientaPolilinea, HerramientaPunto)):
            return
        self.enganche.restaurar()
        self._clave_activa = None
        if self.barra is not None:
            self.barra.marcar(None)

    def comprobar_enganche(self):
        """Activa el autoensamblado y dice cómo quedó. Para cuando no engancha."""
        if not self._asegurar_capas():
            return
        capas = self._capas_enganchables()
        if not capas:
            self.panel.mensaje("No hay capas del plugin a las que engancharse.", "error")
            return
        avisos = self.enganche.activar(
            capas,
            self.panel.tolerancia_enganche(),
            todas_las_capas=self.panel.enganche_a_todas(),
        )
        self.panel.mensajes(avisos, "aviso")
        self.panel.mensaje(self.enganche.estado().replace("\n", "<br>"), "ok")
        self.panel.mensaje(
            "Lo de arriba es el autoensamblado del proyecto, el que ve el resto "
            "de QGIS. Las herramientas del plugin no dependen de él: enganchan "
            "con un índice propio sobre "
            + ", ".join(c.name() for c in capas)
            + ", que se relee tras cada dibujo. Así que si esta lista sale "
            "apagada, el dibujo sigue enganchando igual.",
            "info",
        )
        if not self.panel.enganche_de_qgis():
            self.panel.mensaje(
                "El autoensamblado de QGIS no se consulta (casilla «Usar también "
                "el autoensamblado de QGIS», apagada desde la 0.8.2): al "
                "construir su índice, QGIS 4.0 cierra en seco si el proyecto "
                "guarda una capa que ya no existe.",
                "info",
            )
        self.panel.alternar_mensajes(True)

    def activar_lateral(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaLateral(
            self.canvas, self.panel.config_lateral, self._tras_dibujar(self._crear_lateral)
        )
        self._usar_herramienta(self.herramienta)

    def _crear_lateral(self, coords):
        cfg = self._con_sector(self.panel.config_lateral(), coords)
        res = generar_lateral(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            cfg,
            self.panel.catalogo_tuberias,
            self.panel.leer_parametros(),
            muestreador_dem=self._muestreador(),
        )
        self.panel.mensajes(res.mensajes, "info")
        self.panel.mensaje(
            f"Lateral: {res.nodos_creados} nodos, {res.tramos_creados} tramos.", "ok"
        )

    def activar_portalateral(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaPortalateral(
            self.canvas, self.panel.config_portalateral,
            self._tras_dibujar(self._crear_portalateral),
        )
        self._usar_herramienta(self.herramienta)

    def _crear_portalateral(self, coords):
        cfg = self._con_sector(self.panel.config_portalateral(), coords)
        res = generar_portalateral(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            cfg,
            self.panel.catalogo_tuberias,
            self.panel.leer_parametros(),
            muestreador_dem=self._muestreador(),
        )
        self.panel.mensajes(res.mensajes, "info")
        informe = res.informe_dimensionado
        if informe is not None and getattr(informe, "ok", False):
            self.panel.mostrar_resumen(_tabla_telescopica(informe))

    def activar_tuberia(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaTuberia(
            self.canvas, self.panel.config_tuberia, self._tras_dibujar(self._crear_tuberia)
        )
        self._usar_herramienta(self.herramienta)

    def _crear_tuberia(self, coords):
        res = generar_tuberia(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            self.panel.config_tuberia(),
            muestreador_dem=self._muestreador(),
        )
        self.panel.mensajes(res.mensajes, "ok" if res.tramos_creados else "error")

    def activar_emisor(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaEmisor(self.canvas, self._tras_dibujar(self._colocar_emisor))
        self._usar_herramienta(self.herramienta)

    def _colocar_emisor(self, x, y):
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        emisor = self.panel.cmb_emisor.currentData()
        capa = self.capa_nodos
        f = QgsFeature(capa.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        f["id"] = constructor.siguiente_id_disponible(capa, "E")
        f["tipo"] = TipoNodo.EMISOR.value
        f["emisor"] = emisor.nombre
        f["q_nom_lh"] = emisor.q_nom_lh
        f["p_req"] = emisor.p_nom_mca
        m = self._muestreador()
        f["cota"] = round(m.cota(QgsPointXY(x, y)) or 0.0, 3) if m else 0.0
        capa.dataProvider().addFeatures([f])
        capa.triggerRepaint()
        self.panel.mensaje(f"Emisor {f['id']} colocado.", "ok")

    def activar_fuente(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaFuente(self.canvas, self._tras_dibujar(self._colocar_fuente))
        self._usar_herramienta(self.herramienta)

    # --- tanque y válvula ---------------------------------------------

    def activar_tanque(self):
        """Pide los niveles una vez y deja el ratón colocando tanques."""
        if not self._asegurar_capas():
            self._soltar()
            return
        if not self._asegurar_campos_tanque():
            self._soltar()
            return
        dialogo = DialogoTanque(self.panel, self._tanque_por_defecto)
        if not dialogo.exec():
            self._soltar()
            return
        self._tanque_por_defecto = dialogo.tanque()
        self._nombre_tanque = dialogo.nombre()
        problemas = self._tanque_por_defecto.problemas()
        if problemas:
            self.panel.mensaje("Tanque: " + "; ".join(problemas) + ".", "aviso")
        self.herramienta = HerramientaTanque(
            self.canvas, self._tras_dibujar(self._colocar_tanque)
        )
        self._usar_herramienta(self.herramienta)

    def _colocar_tanque(self, x, y):
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        capa = self.capa_nodos
        m = self._muestreador()
        cota = round(m.cota(QgsPointXY(x, y)) or 0.0, 3) if m else 0.0
        t = self._tanque_por_defecto
        f = QgsFeature(capa.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        f["id"] = constructor.siguiente_id_disponible(capa, "TQ")
        f["tipo"] = TipoNodo.TANQUE.value
        # la cota del nodo es la del FONDO del tanque, y los niveles se miden
        # desde ahí: es el convenio de EPANET y el que espera el .INP
        f["cota"] = cota
        f["niv_ini"] = round(t.nivel_inicial, 3)
        f["niv_min"] = round(t.nivel_min, 3)
        f["niv_max"] = round(t.nivel_max, 3)
        f["diam_tq"] = round(t.diametro, 3)
        f["vol_min"] = round(t.volumen_min, 3)
        f["etiqueta"] = self._nombre_tanque or "tanque"
        capa.dataProvider().addFeatures([f])
        capa.triggerRepaint()
        self.panel.mensaje(
            f"Tanque {f['id']}: fondo en {cota:.2f} m.s.n.m., agua a "
            f"{cota + t.nivel_inicial:.2f} m.s.n.m., {t.volumen_util_m3():.1f} m³ "
            "útiles. En el cálculo estacionario se comporta como una carga fija en "
            "su nivel inicial, que es lo que hace EPANET en un solo periodo.",
            "ok",
        )

    def _asegurar_campos_tanque(self) -> bool:
        campos = ("niv_ini", "niv_min", "niv_max", "diam_tq", "vol_min")
        faltan = [c for c in campos if self.capa_nodos.fields().indexOf(c) < 0]
        if not faltan:
            return True
        self.panel.mensaje(
            "La capa de nodos de este proyecto es anterior al tanque y le faltan "
            f"los campos {', '.join(faltan)}. Vuelva a crear las capas del proyecto "
            "o añádalos a mano.",
            "error",
        )
        return False

    def activar_valvula(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        if not self._asegurar_campos_valvula():
            self._soltar()
            return
        cfg = self._config_valvula
        dialogo = DialogoValvula(
            self.panel,
            tipo=cfg.tipo_valvula,
            consigna=cfg.consigna,
            diametro_mm=cfg.diametro_mm,
        )
        if not dialogo.exec():
            self._soltar()
            return
        self._config_valvula = gen_mod.ConfigValvula(
            tipo_valvula=dialogo.tipo(),
            consigna=dialogo.consigna(),
            diametro_mm=dialogo.diametro_mm(),
            k_local=dialogo.k_local(),
            curva=dialogo.curva(),
            nombre=dialogo.nombre(),
            subunidad=self.panel.subunidad() if hasattr(self.panel, "subunidad") else "",
        )
        self.herramienta = HerramientaValvula(
            self.canvas,
            lambda: self._config_valvula,
            self._tras_dibujar(self._dibujar_valvula),
        )
        self._usar_herramienta(self.herramienta)

    def _dibujar_valvula(self, coords):
        res = gen_mod.generar_valvula(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            self._config_valvula,
            self._muestreador(),
            self._tolerancia_mapa(),
        )
        self.panel.mensajes(res.mensajes, "ok" if res.tramos_creados else "error")

    def _asegurar_campos_valvula(self) -> bool:
        campos = ("valvula", "consigna", "diam_val", "curva_val")
        faltan = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
        if not faltan:
            return True
        self.panel.mensaje(
            "La capa de tramos de este proyecto es anterior a la válvula y le "
            f"faltan los campos {', '.join(faltan)}. Vuelva a crear las capas del "
            "proyecto o añádalos a mano.",
            "error",
        )
        return False

    def _colocar_fuente(self, x, y):
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        capa = self.capa_nodos
        m = self._muestreador()
        cota = round(m.cota(QgsPointXY(x, y)) or 0.0, 3) if m else 0.0
        f = QgsFeature(capa.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        f["id"] = constructor.siguiente_id_disponible(capa, "R")
        f["tipo"] = TipoNodo.RESERVORIO.value
        f["cota"] = cota
        f["carga_fija"] = cota
        f["etiqueta"] = "reservorio"
        capa.dataProvider().addFeatures([f])
        capa.triggerRepaint()
        self.panel.mensaje(
            f"Reservorio {f['id']} colocado con el espejo de agua en "
            f"{cota:.2f} m.s.n.m. Si el nivel real es otro, edite «carga_fija»: "
            "esa cota es la que empuja toda la red.",
            "ok",
        )

    def activar_bomba(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        curva = self.panel.curva_bomba()
        problemas = curva.problemas()
        if problemas:
            self.panel.mensaje(problemas[0], "error")
            self._soltar()
            return
        if not self._asegurar_campos_bomba():
            self._soltar()
            return
        self.herramienta = HerramientaBomba(
            self.canvas, self.panel.config_bomba, self._tras_dibujar(self._crear_bomba)
        )
        self._usar_herramienta(self.herramienta)

    def _asegurar_campos_desglose(self) -> None:
        """Añade `hf_c_m` y `hf_l_m` a un `red_tramos` anterior a la 0.9.0.

        No es obligatorio: `volcar_resultados` salta los campos que no existen,
        así que sin ellos el cálculo funciona igual y solo falta el desglose. Por
        eso aquí no se devuelve nada ni se bloquea nada; se intenta y, si no se
        puede, se dice una vez y se sigue.
        """
        campos = ("hf_c_m", "hf_l_m")
        try:
            faltan = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
            if not faltan:
                return
            capas_mod.agregar_campos_faltantes(self.capa_tramos, "tramos")
            siguen = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
        except (AttributeError, RuntimeError):
            return          # no es una capa que se pueda migrar; el cálculo sigue
        if siguen:
            self.panel.mensaje(
                f"No se pudieron añadir a «{self.capa_tramos.name()}» los campos "
                f"{', '.join(siguen)}: el cálculo funciona igual, pero la pestaña "
                "Resultados no podrá separar la pérdida por fricción de la de "
                "accesorios.",
                "aviso",
            )
            return
        self.panel.mensaje(
            f"Se añadieron a «{self.capa_tramos.name()}» los campos "
            f"{', '.join(faltan)}: desde la 0.9.0 la pérdida de carga se guarda "
            "separada en fricción y accesorios.",
            "aviso",
        )

    def _asegurar_campos_bomba(self) -> bool:
        """Añade a `red_tramos` los campos de la bomba si el proyecto es anterior.

        Sin ellos la curva se escribiría en el vacío: `add_tramo` solo rellena
        los campos que la capa tiene, así que la bomba quedaría dibujada pero
        sin curva y el cálculo la ignoraría.
        """
        campos = ("curva", "vel_bomba", "efic_bomba")
        faltan = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
        if not faltan:
            return True
        capas_mod.agregar_campos_faltantes(self.capa_tramos, "tramos")
        siguen = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
        if siguen:
            self.panel.mensaje(
                f"A la capa «{self.capa_tramos.name()}» le faltan los campos "
                f"{', '.join(siguen)} y no se pudieron añadir. Cree las capas de "
                "nuevo con «Crear capas del proyecto…» o añádalos a mano.",
                "error",
            )
            return False
        self.panel.mensaje(
            f"Se añadieron a «{self.capa_tramos.name()}» los campos de la bomba "
            f"({', '.join(faltan)}): el proyecto se hizo con una versión anterior.",
            "aviso",
        )
        return True

    def _crear_bomba(self, coords):
        res = generar_bomba(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            self.panel.config_bomba(),
            muestreador_dem=self._muestreador(),
        )
        self.panel.mensajes(res.mensajes, "ok" if res.tramos_creados else "error")
        if res.tramos_creados:
            res_mod.estilo_diametros(self.capa_tramos)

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

    def _construir_red(self):
        if not self._asegurar_capas():
            return None
        red, avisos = constructor.construir_red(
            self.capa_nodos,
            self.capa_tramos,
            self.panel.catalogo_emisores,
            self.panel.leer_parametros(),
        )
        self.panel.mensajes(avisos)
        errores = red.validar()
        if errores:
            self.panel.mensajes(errores, "error")
            return None
        return red

    def predimensionar(self):
        red = self._construir_red_laxa()
        if red is None:
            return
        with self._espera(f"Dimensionando {len(red.tramos)} tramos…"):
            avisos = dimensionar_red_por_velocidad(red, self.panel.catalogo_tuberias)
            res_mod.volcar_resultados(self.capa_nodos, self.capa_tramos, red)
        self.panel.mensajes(avisos)
        self.panel.mensaje("Predimensionamiento por velocidad aplicado.", "ok")
        self.panel.mostrar_resumen(res_mod.resumen_html(red))

    # ------------------------------------------------------------------
    # turnos de riego
    # ------------------------------------------------------------------

    def abrir_turnos(self):
        """Reparte los sectores en turnos y, si se pide, calcula cada uno."""
        red = self._construir_red()
        if red is None:
            return
        capa = self._buscar_capa_sectores()
        if capa is None:
            self.panel.mensaje(
                "No hay capa de sectores. Dibuje los sectores de riego antes de "
                "repartir turnos: un turno es un grupo de sectores.",
                "error",
            )
            return

        with self._espera("Repartiendo los emisores entre los sectores…"):
            sectores, mapa, fuera = turnos_gis.leer_sectores(
                capa, red, self._crs_red(), tiempo_h=self._tiempo_de_riego()
            )
        if not sectores:
            self.panel.mensaje("La capa de sectores está vacía.", "error")
            return

        dialogo = DialogoTurnos(
            self.panel,
            sectores,
            caudal_max=self._caudal_disponible(red),
            jornada=self._jornada(),
            tiempo_cambio=self._tiempo_de_cambio(),
            emisores_sin_sector=fuera,
        )
        if not dialogo.exec():
            return
        plan = dialogo.plan
        if plan is None:
            return
        self.plan_turnos = plan

        cuantos, msgs = turnos_gis.escribir_turnos(capa, dialogo.asignacion())
        self.panel.mensajes(msgs, "ok" if cuantos else "aviso")
        if dialogo.pintar_por_turno():
            if turnos_gis.estilo_turnos(capa, len(plan.turnos)):
                self.panel.mensaje(
                    f"Capa de sectores pintada por turno ({len(plan.turnos)}).", "ok"
                )

        self.panel.mensajes(plan.mensajes)
        if plan.alertas:
            self.panel.mensajes(plan.alertas, "aviso")

        resultados = []
        if dialogo.calcular_por_turno():
            resultados = self._calcular_por_turno(red, plan, mapa)
        self.panel.mostrar_resumen(turnos_mod.informe_html(plan, resultados))

    def _calcular_por_turno(self, red, plan, mapa):
        """Un cálculo por turno con la red recortada a los sectores que riegan."""
        exclusivos = turnos_mod.nodos_exclusivos(red, mapa)
        resultados = []
        redes = []
        for turno in plan.turnos:
            recorte = turnos_mod.podar(red, turno.sectores, exclusivos)
            with self._espera(
                f"Calculando el turno {turno.numero} de {len(plan.turnos)} "
                f"({len(recorte.nodos)} nodos)…"
            ):
                res = self._resolver_recorte(recorte, turno.numero)
            if res is None:
                continue
            resultados.append(res)
            redes.append((turno.numero, recorte))

        if not redes:
            self.panel.mensaje(
                "Ningún turno se pudo calcular. Revise la red con «Verificar red».",
                "error",
            )
            return resultados

        with self._espera("Preparando las capas de cada turno…"):
            creadas, msgs = grupo_mod.publicar_turnos(
                self.capa_nodos, self.capa_tramos, redes
            )
        self.panel.mensajes(msgs, "ok" if creadas else "aviso")

        con_presion = [r for r in resultados if r.presion_min is not None]
        if con_presion:
            peor = min(con_presion, key=lambda r: r.presion_min)
            self.panel.mensaje(
                f"Turno más desfavorable: T{peor.numero}, presión mínima "
                f"{peor.presion_min:.2f} m en {peor.nodo_critico}.",
                "ok" if peor.presion_min > 0 else "aviso",
            )
        return resultados

    def _resolver_recorte(self, recorte, numero: int):
        """Resuelve la red de un turno. Interno si es ramificada, si no EPANET.

        Se elige por turno y no de una vez: recortar puede dejar ramificada una
        red que entera tenía mallas, y entonces el solver interno vale y se
        ahorra arrancar EPANET.
        """
        errores = recorte.validar()
        if errores:
            self.panel.mensajes(
                [f"Turno {numero}: {e}" for e in errores[:3]], "error"
            )
            return None
        if recorte.es_ramificada():
            try:
                res = solver_mod.resolver(recorte)
            except solver_mod.RedNoRamificada as exc:
                self.panel.mensaje(f"Turno {numero}: {exc}", "error")
                return None
            motor = "interno"
        else:
            simulacion = epanet_mod.simular(recorte)
            if not simulacion.ok:
                self.panel.mensajes(
                    [f"Turno {numero}: {m}" for m in simulacion.mensajes], "error"
                )
                return None
            res = solver_mod.calcular_metricas(recorte)
            motor = simulacion.motor
        velocidades = [
            t.velocidad for t in recorte.tramos.values() if t.velocidad is not None
        ]
        return turnos_mod.ResultadoTurno(
            numero=numero,
            presion_min=res.presion_min,
            nodo_critico=res.nodo_critico,
            velocidad_max=max(velocidades) if velocidades else None,
            convergio=getattr(res, "convergio", True),
            motor=motor,
        )

    def _tiempo_de_riego(self) -> float:
        """Horas de riego por aplicación, del diseño agronómico si lo hubo."""
        res = self.res_agronomia
        if res is not None and getattr(res, "tiempo_riego", 0) > 0:
            return float(res.tiempo_riego)
        return 2.0

    def _tiempo_de_cambio(self) -> float:
        """En riego localizado no hay cambio de postura; en aspersión, sí."""
        res = self.res_agronomia
        if res is not None and not res.sistema.es_localizado:
            return 0.5
        return 0.0

    def _jornada(self) -> float:
        parametros = self.panel.leer_parametros()
        horas = getattr(parametros, "horas_riego_dia", 0.0)
        return float(horas) if horas and horas > 0 else 20.0

    def _caudal_disponible(self, red) -> float:
        """Sugerencia de caudal para el diálogo, en L/s.

        Si hay una bomba con curva de rendimiento, su punto de mejor eficiencia,
        que es donde conviene hacerla trabajar; si no, cero, que en el diálogo
        significa «sin límite». No se inventa un valor a partir del caudal de la
        red: eso daría un turno único y escondería la pregunta que el diálogo
        está haciendo.
        """
        for tramo in red.bombas():
            curva = tramo.bomba
            if curva is None:
                continue
            try:
                punto = curva.bep(tramo.velocidad_bomba or 1.0)
            except (AttributeError, TypeError, ValueError):
                punto = None
            if punto and punto[0] > 0:
                return float(punto[0]) * 1000.0
        return 0.0

    def _construir_red_laxa(self):
        """Como _construir_red pero tolera tramos sin diámetro (para dimensionar)."""
        if not self._asegurar_capas():
            return None
        red, avisos = constructor.construir_red(
            self.capa_nodos,
            self.capa_tramos,
            self.panel.catalogo_emisores,
            self.panel.leer_parametros(),
        )
        self.panel.mensajes(avisos)
        if not red.fuentes():
            self.panel.mensaje("La red no tiene fuente: coloque el punto de bombeo.", "error")
            return None
        return red

    def correr_analisis(self, motor: str):
        red = self._construir_red()
        if red is None:
            return
        self.red = red

        n = len(red.nodos)
        resultado = None
        version = ""
        if motor == "interno":
            if not red.es_ramificada():
                self.panel.mensaje(
                    "La red tiene mallas: el solver interno no la resuelve. "
                    "Use el botón de EPANET.",
                    "error",
                )
                return
            try:
                with self._espera(f"Calculando {n} nodos con el solver interno…"):
                    self.res_solver = solver_mod.resolver(red)
            except solver_mod.RedNoRamificada as exc:
                self.panel.mensaje(str(exc), "error")
                return
            self.panel.mensajes(self.res_solver.mensajes)
            self.panel.mensaje(
                f"Solver interno: {self.res_solver.iteraciones} iteraciones, "
                f"presión mínima {self.res_solver.presion_min:.2f} m en "
                f"{self.res_solver.nodo_critico}.",
                "ok" if self.res_solver.convergio else "aviso",
            )
            self._avisar_divergencia(self.res_solver)
        else:
            info = epanet_mod.detectar_motor()
            if red.modelo_demanda_efectivo() == "PDA" and info.clase == "cli":
                self.panel.mensaje(
                    "El modelo PDA necesita EPANET 2.2 o posterior. Si su ejecutable "
                    "es anterior, ignorará la opción y calculará por demanda (DDA).",
                    "aviso",
                )
            aviso = f"Calculando {n} nodos con EPANET ({info.clase})…"
            if info.clase == "wntr":
                aviso += (
                    " La primera vez puede tardar bastante: wntr arrastra pandas y "
                    "scipy, y QGIS queda sin responder mientras carga."
                )
            with self._espera(aviso):
                resultado = epanet_mod.simular(red)
            self.panel.mensajes(resultado.mensajes)
            if not resultado.ok:
                self.panel.mensaje(
                    f"EPANET ({resultado.motor}) no completó la simulación.", "error"
                )
                return
            # las mismas métricas que el solver interno, para que los dos
            # informes sean comparables
            self.res_solver = solver_mod.calcular_metricas(red)
            self.panel.mensajes(self.res_solver.mensajes)
            self._avisar_divergencia(self.res_solver)
            version = epanet_mod.version_del_motor(resultado.motor)
            self.panel.mensaje(
                f"Simulación con {resultado.motor}"
                + (f" (EPANET {version})" if version else "")
                + f": presión mínima {self.res_solver.presion_min:.2f} m en "
                f"{self.res_solver.nodo_critico}.",
                "ok",
            )
            if red.modelo_demanda_efectivo() == "PDA":
                self._avisar_sesgo_pda(red, version)

        self._avisar_gradiente(red)
        self._avisar_valvulas(red)
        self._asegurar_campos_desglose()
        with self._espera("Escribiendo resultados en las capas…"):
            res_mod.volcar_resultados(self.capa_nodos, self.capa_tramos, red)
        # las capas de diseño conservan su simbología —diámetros y tipos de
        # nodo— y los resultados van a su propio grupo
        self.publicar_resultados(avisar=False)
        if motor == "interno":
            etiqueta = "solver interno"
        else:
            etiqueta = f"EPANET · {resultado.motor} · {red.modelo_demanda_efectivo()}"
            if version:
                etiqueta = (
                    f"EPANET {version} · {resultado.motor} · "
                    f"{red.modelo_demanda_efectivo()}"
                )
        self.panel.mostrar_resumen(
            res_mod.resumen_html(red, self.res_solver, self.res_adt, etiqueta)
        )

    def publicar_resultados(self, avisar: bool = True):
        """Rehace el grupo «Resultados» con una capa por magnitud."""
        if not self._asegurar_capas():
            return
        with self._espera("Preparando las capas de resultados…"):
            creadas, mensajes = grupo_mod.publicar(self.capa_nodos, self.capa_tramos)
        if creadas:
            self.panel.mensajes(mensajes, "ok")
        elif avisar or mensajes:
            self.panel.mensajes(mensajes, "aviso")

    def quitar_resultados(self):
        """Cierra el grupo «Resultados». No borra ningún dato."""
        quitadas = grupo_mod.quitar_grupo()
        self.panel.mensaje(
            f"Se cerraron {quitadas} capa(s) de resultados. Los datos siguen en "
            "«red_nodos» y «red_tramos»."
            if quitadas
            else "No había ningún grupo de resultados abierto.",
            "ok" if quitadas else "aviso",
        )

    def _avisar_sesgo_pda(self, red, version: str = ""):
        """Cuantifica el artefacto numérico del modo PDA de EPANET.

        Por encima de la presión requerida, EPANET 2.2 sigue sumando un caudal
        proporcional a la presión con una pendiente interna fija. Con caudales
        de riego por goteo eso puede ser un porcentaje apreciable, así que se
        mide sobre la red concreta en vez de callarlo.
        """
        p_req = red.presion_requerida_pda()
        peor = 0.0
        for n in red.emisores():
            if n.emisor is None or n.presion is None:
                continue
            peor = max(
                peor, inp_mod.sesgo_pda(n.emisor.q_nom_m3s, n.presion, p_req, version)
            )
        if peor < 0.01:
            return
        sugerencia = ""
        if version and version.split(".")[:2] < ["2", "3"]:
            sugerencia = (
                " Su motor es EPANET " + version + "; la 2.3 reduce este sesgo diez "
                "veces (consola de Python de QGIS: import pip; "
                "pip.main(['install', 'owa-epanet']))."
            )
        self.panel.mensaje(
            f"El modo PDA de EPANET sobrestima el caudal hasta un {100 * peor:.1f} % "
            f"en los emisores con más presión: por encima de la presión requerida "
            f"({p_req:.1f} m) el motor sigue sumando un caudal fijo por metro de "
            "carga, que con emisores de pocos litros por hora pesa. Es un artefacto "
            "numérico, no un resultado. Donde importa —los emisores con poca "
            "presión— el sesgo es nulo. El solver interno no lo tiene." + sugerencia,
            "aviso",
        )

    def _avisar_divergencia(self, res):
        """Explica por qué EPANET puede no coincidir con el solver interno.

        Los dos coinciden mientras los emisores trabajen dentro de su banda. En
        cuanto quedan por debajo de su presión mínima, EPANET (análisis por
        demanda) sigue entregando el caudal nominal y el solver interno lo
        recorta: ahí es donde se separan, y conviene decirlo antes de que el
        usuario compare dos cifras que no son comparables.
        """
        if not res.emisores_bajo_minimo:
            return
        pct = 100.0 * res.emisores_bajo_minimo / max(res.emisores_totales, 1)
        self.panel.mensaje(
            f"{res.emisores_bajo_minimo} de {res.emisores_totales} emisores "
            f"({pct:.0f} %) trabajan por debajo de su presión mínima "
            f"({res.presion_min_requerida:.1f} m). EPANET calcula por demanda: les "
            "entrega igualmente el caudal nominal, y por eso el CU sale 100 % — es "
            "el supuesto de partida, no un resultado. El solver interno recorta el "
            "caudal cuando falta presión, así que da presiones algo más altas y un "
            "CU realista. Para juzgar la uniformidad use el solver interno; para el "
            "cálculo hidráulico formal, EPANET. Y en el fondo los dos dicen lo "
            "mismo: falta presión en la subunidad.",
            "aviso",
        )

    def calcular_adt(self):
        if self.red is None:
            self.panel.mensaje("Corra primero el análisis hidráulico.", "error")
            return
        p = self.panel
        self.res_adt = adt_mod.calcular_adt(
            self.red,
            nivel_dinamico=p.spn_nivel_dinamico.value(),
            hf_succion=p.spn_hf_succion.value(),
            hf_impulsion=p.spn_hf_impulsion.value(),
            filtros=p.filtros_cabezal(),
        )
        p.mensajes(self.res_adt.mensajes)
        p.mostrar_adt(self.res_adt.resumen_texto() + self._informe_bomba())

    def _informe_bomba(self) -> str:
        """Punto de funcionamiento, si hay una curva con la que cruzar la ADT.

        Se prefiere la bomba dibujada en la red; si no hay ninguna, sirve la
        curva del panel, que es lo normal cuando aún se está eligiendo el equipo.
        """
        if self.red is None or self.res_adt is None:
            return ""
        curva = velocidad = eficiencia = None
        for t in self.red.bombas():
            if t.bomba is not None and not t.bomba.vacia:
                curva, velocidad = t.bomba, t.velocidad_bomba
                eficiencia = t.eficiencia_bomba
                break
        origen = "la bomba dibujada"
        if curva is None:
            curva = self.panel.curva_bomba()
            velocidad = self.panel.spn_vel_bomba.value()
            eficiencia = self.panel.spn_efic_bomba.value()
            origen = "la curva del panel (no hay ninguna bomba dibujada)"
        if curva.vacia or curva.problemas():
            return ""
        if not eficiencia:
            eficiencia = self.red.parametros.eficiencia_bomba
        pf = adt_mod.analizar_bomba(self.res_adt, curva, velocidad or 1.0, eficiencia)
        self.panel.mensajes(pf.mensajes, "aviso")
        # si la curva viene de un catálogo con la potencia del motor impresa, se
        # comprueba que el punto quepa. Es un aviso de un solo sentido: se
        # calcula con el mejor rendimiento de la bomba, así que si aun así no
        # cabe, seguro que no cabe
        corto = bomba_mod.motor_suficiente(curva, pf.caudal_m3s, pf.altura_m)
        if corto:
            self.panel.mensaje(corto, "error")
        return "\n" + f"  (curva tomada de {origen})\n" + adt_mod.informe_bomba(
            self.res_adt, pf, curva, velocidad or 1.0
        )

    def exportar_inp(self):
        red = self._construir_red()
        if red is None:
            return
        ruta, _ = QFileDialog.getSaveFileName(
            self.panel, "Guardar .INP", "red.inp", "EPANET (*.inp)"
        )
        if not ruta:
            return
        avisos = inp_mod.escribir_inp(red, ruta)
        self.panel.mensajes(avisos)
        self.panel.mensaje(f"Archivo escrito: {ruta}", "ok")

    def comprobar_motor(self):
        """Vuelve a buscar el motor, olvidando lo detectado antes."""
        epanet_mod.limpiar_cache_motor()
        info = epanet_mod.detectar_motor()
        self._detectar_motor()
        if info.disponible:
            version = epanet_mod.version_del_motor(info.clase)
            self.panel.mensaje(
                f"Motor encontrado: {info.detalle}"
                + (f" — EPANET {version}" if version else ""),
                "ok",
            )
        else:
            self.panel.mensaje(info.detalle, "aviso")
            self.panel.mensaje(epanet_mod.instrucciones_instalacion(), "info")

    def _detectar_motor(self):
        """Comprobación barata: no importa el motor, solo mira si está instalado."""
        try:
            info = epanet_mod.detectar_motor()
        except Exception as exc:  # noqa: BLE001
            self.panel.lbl_motor.setText(f"No se pudo comprobar el motor: {exc}")
            return
        if not info.disponible:
            self.panel.lbl_motor.setText(info.detalle)
            return
        version = epanet_mod.version_del_motor(info.clase)
        self.panel.lbl_motor.setText(
            f"Motor EPANET: {info.detalle}" + (f" — versión {version}" if version else "")
        )


def _tabla_telescopica(informe) -> str:
    filas = [
        "<h3>Portalateral telescópico</h3>",
        f"<p>hf = {informe.hf_total:.2f} m + desnivel {informe.dz_total:.2f} m = "
        f"<b>{informe.dh_total:.2f} m</b> de {informe.dh_admisible:.2f} m admisibles</p>",
        "<table border='1' cellspacing='0' cellpadding='3'>",
        "<tr><th>Tramo</th><th>L (m)</th><th>Q (L/s)</th><th>Diámetro</th>"
        "<th>v (m/s)</th><th>hf (m)</th><th>hf acum.</th></tr>",
    ]
    for f in informe.tabla():
        filas.append(
            f"<tr><td>{f['tramo']}</td><td>{f['longitud']:.1f}</td>"
            f"<td>{f['caudal_ls']:.2f}</td><td>{f['diametro']}</td>"
            f"<td>{f['v']:.2f}</td><td>{f['hf']:.3f}</td><td>{f['hf_acum']:.3f}</td></tr>"
        )
    filas.append("</table>")
    if informe.costo:
        filas.append(f"<p>Costo de tubería: <b>{informe.costo:,.2f}</b></p>")
    return "".join(filas)
