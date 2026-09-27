"""Capas del proyecto, formularios y cotas del DEM.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

import os

from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox

from ..compat import vivo
from ..gis import capas as capas_mod
from ..gis import constructor
from ..gis import dem as dem_mod
from ..gis import formularios as form_mod
from ..gis import resultados as res_mod
from .comun import paso_deshacible


class AccionesProyecto:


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


    @paso_deshacible("Sanear la topología")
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


    @paso_deshacible("Cotas del DEM")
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
