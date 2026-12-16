"""Salidas ▸ Presentación de la red: la página que filtra por turno y rotula.

Desde la 0.85 es una página de la pestaña Salidas del panel AGROFT Riego.

Lee las capas de la red una vez (o al pedir «Releer»), y con cada cambio del
panel rehace o retoca las capas del grupo «Presentación». Los resultados de
cada turno salen de `self._redes_turnos` si ya se calculó; si no, el caudal y
la velocidad se sacan de la demanda de las subunidades.
"""

from __future__ import annotations

from ..core.registro import silenciado

from ..compat import vivo
from ..core import presentacion as pres
from ..core.i18n import tr


class AccionesPresentacion:
    """Mixin del plugin."""

    # ------------------------------------------------------------------
    def _conectar_presentacion(self):
        """La página vive en el panel: se conecta una vez, al crear el panel."""
        dock = getattr(self.panel, "presentacion", None) if vivo(self.panel) else None
        if not vivo(dock):
            self._dock_presentacion = None
            return
        dock.cambiado.connect(self._pres_aplicar)
        dock.pedirZoom.connect(self._pres_zoom)
        dock.pedirReleer.connect(self._pres_releer_y_aplicar)
        dock.pedirCalculo.connect(self._pres_calcular)
        dock.pedirQuitar.connect(self._pres_cerrar)
        dock.pedirImagen.connect(self._pres_guardar_imagen)
        dock.vistaElegida.connect(self._pres_vista)
        dock.pedirTemas.connect(self._pres_temas_de_todas)
        self._dock_presentacion = dock
        self._pres_vistas_al_dia()

    def abrir_presentacion(self):
        dock = getattr(self, "_dock_presentacion", None)
        if not vivo(dock):
            self._conectar_presentacion()
            dock = getattr(self, "_dock_presentacion", None)
        if not vivo(dock):
            return
        self.alternar_panel(True)
        self.panel.ir_a_pagina("presentacion")
        self._pres_releer_y_aplicar()

    def _pres_estado(self) -> dict:
        st = getattr(self, "_pres", None)
        if st is None:
            st = {"fuente": None, "capas": {}, "visibilidad": {}, "construido": None}
            self._pres = st
        return st

    def _pres_redes(self):
        redes = []
        for item in getattr(self, "_redes_turnos", None) or []:
            try:
                n, red = int(item[0]), item[1]
            except (TypeError, ValueError, IndexError):
                continue
            if red is not None:
                redes.append((n, red))
        return redes

    # --- vistas del proyecto (0.87) ----------------------------------------
    def _pres_vistas_al_dia(self):
        from ..gis import vistas as vistas_mod

        dock = getattr(self, "_dock_presentacion", None)
        if vivo(dock):
            try:
                dock.poner_vistas(vistas_mod.listar())
            except Exception:  # noqa: BLE001  sin árbol de capas, sin vistas
                silenciado()
                pass

    def _modelo_arbol(self):
        try:
            return self.iface.layerTreeView().layerTreeModel()
        except (AttributeError, RuntimeError):
            return None

    def _pres_vista(self, clave: str, guardar=None):
        from ..gis import vistas as vistas_mod

        dock = getattr(self, "_dock_presentacion", None)
        titulo = vistas_mod.aplicar(clave)
        if titulo is None:
            self._pres_vistas_al_dia()
            if vivo(dock):
                dock.estado(tr("Esa vista ya no existe (¿se recalculó?). La lista está al día."))
            return None
        if guardar is None:
            guardar = vivo(dock) and dock.guardar_temas()
        tema = guardar and vistas_mod.guardar_tema(titulo, self._modelo_arbol())
        try:
            self.canvas.refresh()
        except (AttributeError, RuntimeError):
            pass
        if vivo(dock):
            dock.estado(tr("Vista «{titulo}»").format(titulo=titulo) + (tr(" guardada como tema de mapa.") if tema else "."))
        return titulo

    def _pres_temas_de_todas(self):
        from ..gis import vistas as vistas_mod

        self._pres_vistas_al_dia()
        dock = getattr(self, "_dock_presentacion", None)
        actual = dock.vista() if vivo(dock) else ""
        hechas = 0
        for clave, _t in vistas_mod.listar():
            if self._pres_vista(clave, guardar=True):
                hechas += 1
        if actual:
            self._pres_vista(actual, guardar=False)
        if vivo(dock):
            dock.estado(tr("{hechas} tema(s) de mapa guardados en el proyecto, uno por vista.").format(hechas=hechas))
        self.panel.mensaje(tr("{hechas} temas de mapa creados o puestos al día.").format(hechas=hechas), "ok")

    def _pres_releer_y_aplicar(self):
        self._pres_vistas_al_dia()
        if self._pres_releer():
            self._pres_estado()["construido"] = None
            self._pres_aplicar("todo")

    def _pres_releer(self) -> bool:
        from ..gis import presentacion as gp

        dock = getattr(self, "_dock_presentacion", None)
        if not self._asegurar_capas():
            if vivo(dock):
                dock.estado(tr("No se encuentran las capas de la red (red_nodos y red_tramos)."))
            return False
        try:
            fuente = gp.leer(self.capa_nodos, self.capa_tramos, self.capa_sectores)
        except Exception as e:  # noqa: BLE001 - se informa en el panel
            if vivo(dock):
                dock.estado(tr("No se pudo leer la red: {e}").format(e=e))
            return False
        self._pres_estado()["fuente"] = fuente
        turnos = fuente.datos.turnos or sorted(n for n, _r in self._pres_redes())
        if vivo(dock):
            dock.poner_turnos(turnos)
        return True

    # ------------------------------------------------------------------
    def _pres_aplicar(self, que: str = "todo"):
        from ..gis import presentacion as gp

        dock = getattr(self, "_dock_presentacion", None)
        st = self._pres_estado()
        if not vivo(dock):
            return
        if st["fuente"] is None and not self._pres_releer():
            return
        fuente = st["fuente"]
        modo, turno = dock.modo(), dock.turno()
        redes = self._pres_redes()
        diam = [t.di_mm for t in fuente.datos.tramos.values() if t.tipo in pres.TIPOS_MATRIZ]

        rehacer = (que == "todo" or st["construido"] != modo or gp.buscar_grupo() is None
                   or (modo == pres.MODO_MATRIZ and que == "turno"))
        try:
            if rehacer:
                if modo == pres.MODO_MATRIZ:
                    tub, nud = gp.capas_matriz(fuente, redes, turno)
                    st["capas"] = {"tuberias": tub, "nudos": nud}
                    gp.publicar([nud, tub])
                else:
                    subs, red, mat = gp.capas_turnos(fuente, dock.chk_red_riego.isChecked())
                    st["capas"] = {"subunidades": subs, "red": red, "matriz": mat}
                    gp.publicar([mat, red, subs])
                st["construido"] = modo
                que = "todo"
            capas = st["capas"]
            if modo == pres.MODO_TURNOS and que in ("todo", "turno"):
                filtro = f'"turno" = {turno}' if turno else ""
                for clave in ("subunidades", "red"):
                    c = capas.get(clave)
                    if c is not None:
                        c.setSubsetString(filtro)
                        c.triggerRepaint()
                mat = capas.get("matriz")
                if mat is not None:
                    mat.setSubsetString(pres.filtro_turno(turno))
                    gp.color_matriz_turno(mat, turno, diam)
            if que in ("todo", "rotulos"):
                self._pres_rotulos(modo)
            if que in ("todo", "opciones"):
                self._pres_opciones(modo)
        except RuntimeError:
            # una capa del grupo se borró a mano: se rehace la próxima vez
            st["construido"] = None
            return
        dock.estado(pres.resumen(modo, turno, bool(redes)))
        try:
            self.canvas.refresh()
        except (AttributeError, RuntimeError):
            pass

    def _pres_rotulos(self, modo: str):
        from ..gis import presentacion as gp

        dock = self._dock_presentacion
        capas = self._pres_estado()["capas"]
        if modo == pres.MODO_MATRIZ:
            con = dock.chk_unidad.isChecked()
            gp.rotular(capas.get("tuberias"),
                       pres.expresion_rotulo(pres.magnitud(dock.rotulo_tuberias()), con), True)
            gp.rotular(capas.get("nudos"),
                       pres.expresion_rotulo(pres.magnitud(dock.rotulo_nudos(), nodo=True), con), False)
        else:
            expr = ("\"nombre\" || '  T' || \"turno\"" if dock.chk_rotular_sub.isChecked() else "")
            gp.rotular(capas.get("subunidades"), expr, False)
            gp.rotular(capas.get("matriz"), "", True)

    def _pres_opciones(self, modo: str):
        from ..gis import presentacion as gp

        dock = self._dock_presentacion
        st = self._pres_estado()
        mat = st["capas"].get("matriz")
        raiz = gp._raiz()
        if mat is not None and raiz is not None:
            nodo = raiz.findLayer(mat.id())
            if nodo is not None:
                nodo.setItemVisibilityChecked(dock.chk_matriz.isChecked())
        if dock.chk_ocultar.isChecked():
            st["visibilidad"] = gp.ocultar_demas(
                [self.capa_nodos, self.capa_tramos, self.capa_sectores], st["visibilidad"])
        elif st["visibilidad"]:
            gp.restaurar(st["visibilidad"])
            st["visibilidad"] = {}

    # ------------------------------------------------------------------
    def _pres_zoom(self):
        capas = [c for c in self._pres_estado()["capas"].values() if c is not None]
        if not capas:
            return
        try:
            ext = None
            for c in capas:
                c.updateExtents()
                e = c.extent()
                if e.isEmpty():
                    continue
                if ext is None:
                    ext = e
                else:
                    ext.combineExtentWith(e)
            if ext is not None:
                ext.scale(1.15)
                self.canvas.setExtent(ext)
                self.canvas.refresh()
        except (AttributeError, RuntimeError):
            pass

    def _pres_calcular(self):
        dock = getattr(self, "_dock_presentacion", None)
        if vivo(dock):
            dock.estado(tr("Calculando los turnos con EPANET… Al terminar, pulse «Releer la red»."))
        self.despachar("calcular_epanet")

    def _pres_cerrar(self):
        from ..gis import presentacion as gp

        st = self._pres_estado()
        gp.quitar_grupo()
        gp.restaurar(st.get("visibilidad") or {})
        st.update({"capas": {}, "visibilidad": {}, "construido": None})
        dock = getattr(self, "_dock_presentacion", None)
        if vivo(dock):
            dock.estado(tr("Capas de presentación quitadas. Cambie una opción para volver a armarlas."))

    def _pres_guardar_imagen(self, ruta: str = ""):
        """El mapa tal como se ve, a PNG con el doble de píxeles."""
        from qgis.PyQt.QtWidgets import QFileDialog

        dock = getattr(self, "_dock_presentacion", None)
        if not ruta:
            sugerido = "presentacion_red.png"
            try:
                sugerido = self._nombre_sugerido("presentacion_red", ".png")
            except Exception:  # noqa: BLE001
                silenciado()
                pass
            ruta, _f = QFileDialog.getSaveFileName(
                dock if vivo(dock) else None, tr("Guardar imagen del mapa"), sugerido,
                tr("Imagen PNG (*.png)"))
        if not ruta:
            return None
        if not ruta.lower().endswith(".png"):
            ruta += ".png"
        try:
            from qgis.core import QgsMapRendererParallelJob, QgsMapSettings  # noqa: F401
            ajustes = QgsMapSettings(self.canvas.mapSettings())
            tam = ajustes.outputSize()
            ajustes.setOutputSize(tam * 2)
            ajustes.setOutputDpi(ajustes.outputDpi() * 2)
            trabajo = QgsMapRendererParallelJob(ajustes)
            trabajo.start()
            trabajo.waitForFinished()
            ok = trabajo.renderedImage().save(ruta, "PNG")
        except Exception:  # noqa: BLE001  si el render falla, lo que está en pantalla
            self.canvas.saveAsImage(ruta)
            ok = True
        if vivo(dock):
            dock.estado(tr("Imagen guardada en {ruta}.").format(ruta=ruta) if ok else tr("No se pudo guardar {ruta}.").format(ruta=ruta))
        return ruta if ok else None

    def _pres_tras_calculo(self):
        """Al terminar un cálculo (o al reponer los turnos): el panel abierto se pone al día."""
        dock = getattr(self, "_dock_presentacion", None)
        # la lista de vistas, siempre: el cálculo rehizo las capas de resultados
        self._pres_vistas_al_dia()
        # lo demás, solo si la presentación está armada (sus capas en el mapa)
        if not vivo(dock) or self._pres_estado().get("construido") is None:
            return
        try:
            self._pres_releer_y_aplicar()
        except Exception:  # noqa: BLE001  la presentación no tumba el cálculo
            silenciado()
            pass

    def _pres_quitar_vacia(self):
        """Al abrir el proyecto: el grupo «Presentación» guardado vuelve con capas vacías."""
        from ..gis import presentacion as gp

        grupo = gp.buscar_grupo()
        if grupo is None:
            return
        capas = [n.layer() for n in grupo.findLayers()]
        if all(c is None or c.featureCount() == 0 for c in capas):
            gp.quitar_grupo()

    def _pres_descargar(self):
        """Al descargar el plugin: quita el grupo (la página se va con el panel)."""
        try:
            self._pres_cerrar()
        except (RuntimeError, AttributeError):
            pass
        self._dock_presentacion = None
