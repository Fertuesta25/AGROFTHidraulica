"""Capas del proyecto, formularios y cotas del DEM.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from ..core.registro import silenciado

import os

from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox

from ..compat import vivo
from ..gis import capas as capas_mod
from ..gis import constructor
from ..gis import dem as dem_mod
from ..gis import formularios as form_mod
from ..gis import resultados as res_mod
from .comun import _confirmar, paso_deshacible
from ..core.i18n import tr


class AccionesProyecto:


    def ordenar_capas(self, incluir_base: bool = True):
        """Proyecto ▸ Ordenar capas: grupos del plugin y sus capas en su sitio."""
        from qgis.core import QgsProject

        from ..gis import organizar

        red = organizar.capas_de_la_red()
        base = []
        if incluir_base and vivo(self.panel):
            ids_red = {c.id() for c in red}
            candidatas = [self.panel.dem_seleccionado(), self.panel.capa_referencia_sector()]
            candidatas += [c for c in QgsProject.instance().mapLayers().values()
                           if organizar.es_cad(c)]
            for c in candidatas:
                if c is not None and c.id() not in ids_red and c not in base:
                    base.append(c)
        _n, msgs = organizar.ordenar(red, base)
        self.panel.mensajes(msgs, "ok")
        if hasattr(self, "_pres_vistas_al_dia"):
            self._pres_vistas_al_dia()

    def _programar_colocar_capas(self):
        """Una capa nueva de la red va al grupo Red, si el proyecto ya está ordenado."""
        from qgis.PyQt.QtCore import QTimer

        if getattr(self, "_colocando", False):
            return
        self._colocando = True
        QTimer.singleShot(300, self._colocar_capas_de_la_red)

    def _colocar_capas_de_la_red(self):
        from ..gis import organizar

        self._colocando = False
        if getattr(self, "_descargado", False):
            return
        try:
            raiz = organizar._raiz()
            if raiz is None or organizar.buscar("red", raiz) is None:
                return      # proyecto sin ordenar: no se mueve nada por su cuenta
            organizar._a_grupo(organizar.capas_de_la_red(), "red", raiz, solo_fuera=True)
        except Exception:  # noqa: BLE001  ordenar es un extra: nunca tumba nada
            silenciado()
            pass

    def crear_capas(self):
        ruta, _ = QFileDialog.getSaveFileName(
            self.panel, tr("GeoPackage del proyecto"), "red_riego.gpkg", "GeoPackage (*.gpkg)"
        )
        if not ruta:
            return
        crs = self.canvas.mapSettings().destinationCrs()
        if crs.isGeographic():
            QMessageBox.warning(
                self.panel,
                tr("CRS geográfico"),
                tr("El proyecto está en coordenadas geográficas (grados). El plugin "
                "necesita un CRS proyectado en metros (por ejemplo UTM 18S, "
                "EPSG:32718) para que las longitudes y separaciones sean reales.\n\n"
                "Cambie el CRS del proyecto y vuelva a intentarlo."),
            )
            return
        epsg = crs.postgisSrid() or 32718
        nodos, tramos, msgs = capas_mod.crear_geopackage(ruta, epsg)
        self.panel.mensajes(msgs)
        if not nodos or not tramos:
            return
        self._poner_capas_del_proyecto(ruta, epsg, nodos, tramos)
        self.panel.mensaje(tr("Capas creadas en {os_path_basename_r}.").format(os_path_basename_r=os.path.basename(ruta)), "ok")

    def _poner_capas_del_proyecto(self, ruta, epsg, nodos, tramos):
        """Añade al proyecto las capas de un GeoPackage del plugin, con su estilo,
        sus formularios y sus grupos. Lo usan «Crear capas» y el ejemplo."""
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
        lotes, msgs_lotes = capas_mod.asegurar_capa_lotes(ruta, epsg)
        self.panel.mensajes(msgs_lotes)
        if lotes is not None:
            res_mod.estilo_lotes(lotes)
            capas_mod.registrar(None, None, None, extra=[lotes])
        self.recargar_sectores(avisar=False)
        # un proyecto nuevo nace ordenado: Red, Base y Catálogos
        try:
            self.ordenar_capas()
        except Exception:  # noqa: BLE001
            silenciado()
            pass

    def proyecto_ejemplo(self):
        """Abre un proyecto nuevo con el ejemplo de 6 ha ya dibujado."""
        from qgis.core import QgsCoordinateReferenceSystem, QgsProject

        from ..core import ejemplo as plan
        from ..gis import ejemplo as ejemplo_mod

        if not _confirmar(
            self.panel,
            tr("Proyecto de ejemplo"),
            tr("Se creará un proyecto nuevo con un fundo de 6 ha dividido en 4 subunidades "
               "de 1,5 ha, cada una en su propio turno, con el reservorio, la bomba, la "
               "matriz y el goteo ya dibujados.\n\nEl proyecto que tiene abierto se "
               "cerrará (QGIS le preguntará si quiere guardarlo). ¿Continuar?"),
        ):
            return
        carpeta = QFileDialog.getExistingDirectory(
            self.panel, tr("Carpeta donde guardar el proyecto de ejemplo"))
        if not carpeta:
            return
        sobrescribir = False
        if os.path.exists(os.path.join(carpeta, ejemplo_mod.NOMBRE_GPKG)):
            if not _confirmar(self.panel, tr("Proyecto de ejemplo"),
                              tr("Ya hay un proyecto de ejemplo en esa carpeta. ¿Reemplazarlo?")):
                return
            sobrescribir = True
        if self.iface is not None and not self.iface.newProject(True):
            return          # el usuario canceló al cerrar el proyecto anterior
        proyecto = QgsProject.instance()
        proyecto.setCrs(QgsCoordinateReferenceSystem(f"EPSG:{plan.EPSG}"))
        with self._espera(tr("Dibujando el proyecto de ejemplo…")):
            res = ejemplo_mod.construir(carpeta, sobrescribir=sobrescribir)
        if not res.ok:
            self.panel.mensajes(res.mensajes)
            self.panel.mensaje(tr("No se pudo crear el proyecto de ejemplo."), "error")
            return
        self._poner_capas_del_proyecto(res.ruta, plan.EPSG, res.nodos, res.tramos)
        ruta_qgz = os.path.join(carpeta, "ejemplo_6ha.qgz")
        guardado = proyecto.write(ruta_qgz)
        try:
            self.canvas.setExtent(res.sectores.extent().buffered(80.0))
            self.canvas.refresh()
        except RuntimeError:
            silenciado()
        if guardado:
            self.panel.mensaje(tr("Proyecto de ejemplo guardado en {ruta}.").format(ruta=ruta_qgz), "ok")
        else:
            self.panel.mensaje(tr("El ejemplo está dibujado pero no se pudo guardar el proyecto; "
                                  "guárdelo con Ctrl+S."), "aviso")
        self.panel.mensaje(
            tr("Siguiente paso: pulse F9 (Calcular) para ver los 4 turnos; luego Verificación → "
               "Subunidades y Salidas → Memoria."), "info")


    @paso_deshacible("Sanear la topología")
    def sanear_topologia(self):
        if not self._asegurar_capas():
            return
        # primero, las tuberías que tienen un nodo encima sin estar partidas en
        # él: en el mapa parecen unidas y en EPANET no lo están
        from ..gis import topologia as topo_mod

        partidos = topo_mod.partir_en_nodos_encima(self.capa_nodos, self.capa_tramos,
                                                   constructor.TOL_SNAP)
        if partidos.ids:
            self.panel.mensajes(partidos.mensajes, "ok")
            self.panel.mensaje(
                tr("Se partieron {len_partidos_ids} tubería(s) en los nodos que tenían encima ({partidos_tramos_cr} tramos nuevos).").format(len_partidos_ids=len(partidos.ids), partidos_tramos_cr=partidos.tramos_creados), "ok")
        elif partidos.mensajes:
            self.panel.mensajes(partidos.mensajes, "aviso")
        stats = constructor.reconstruir_topologia(self.capa_nodos, self.capa_tramos)
        if stats["ids_nodos"] or stats["ids_tramos"]:
            self.panel.mensaje(
                tr("Se asignó id a {stats_ids_nodos} nodo(s) y {stats_ids_tramos} tramo(s) que no lo tenían.").format(stats_ids_nodos=stats['ids_nodos'], stats_ids_tramos=stats['ids_tramos']),
                "aviso",
            )
        self.panel.mensaje(
            tr("Topología: {stats_asignados}/{stats_tramos} tramos conectados, {stats_nodos_creado} nodos creados").format(stats_asignados=stats['asignados'], stats_tramos=stats['tramos'], stats_nodos_creado=stats['nodos_creados'])
            + (tr(" ({stats_nodos_recrea} vueltos a poner con el nombre al que apuntaban sus tramos)").format(stats_nodos_recrea=stats['nodos_recreados']) if stats.get("nodos_recreados") else "")
            + tr(", {stats_sin_resolver} sin resolver.").format(stats_sin_resolver=stats['sin_resolver']),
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
        self.panel.mensajes(cat_msgs, "info")
        avisos = form_mod.configurar_todas(
            self.capa_nodos,
            self.capa_tramos,
            self._buscar_capa_sectores(),
            self.panel.catalogo_tuberias,
            {c.name(): c for c in cat_capas},
        )
        self.panel.mensajes(avisos, "aviso")
        self.panel.mensaje(
            tr("Formularios configurados: nombres legibles, unidades, desplegables y "
            "resultados en solo lectura. Guarde el proyecto para conservarlo."),
            "ok",
        )


    @paso_deshacible("Cotas del DEM")
    def muestrear_cotas(self):
        if not self._asegurar_capas():
            return
        dem = self.panel.dem_seleccionado()
        if dem is None:
            self.panel.mensaje(tr("Seleccione un MDE en la pestaña Proyecto."), "error")
            return
        n, sin_dato = dem_mod.actualizar_cotas(self.capa_nodos, dem)
        self.panel.mensaje(
            tr("Cotas actualizadas en {n} nodos").format(n=n)
            + (tr("; {sin_dato} fuera del MDE.").format(sin_dato=sin_dato) if sin_dato else "."),
            "aviso" if sin_dato else "ok",
        )


    # ------------------------------------------------------------------
    # herramientas de dibujo
    # ------------------------------------------------------------------

    def autoprueba(self):
        """Corre la autoprueba del plugin en este QGIS y enseña el informe."""
        from qgis.PyQt.QtWidgets import QProgressDialog

        from .. import autoprueba as auto_mod
        from ..gui.dialogo_autoprueba import DialogoAutoprueba

        try:
            from qgis.utils import iface
        except ImportError:                       # pragma: no cover
            iface = None
        avance = QProgressDialog(tr("Autoprueba del plugin…"), tr("Cancelar"), 0, 100, self.panel)
        avance.setWindowTitle(tr("AGROFT Riego"))
        avance.setMinimumDuration(0)
        cancelado = {"si": False}

        def progreso(i, total, nombre):
            avance.setMaximum(total)
            avance.setValue(i)
            avance.setLabelText(tr("Autoprueba: {nombre}…").format(nombre=nombre) if nombre else tr("Autoprueba terminada"))
            from qgis.PyQt.QtWidgets import QApplication

            QApplication.processEvents()
            if avance.wasCanceled():
                cancelado["si"] = True
            return not cancelado["si"]

        informe = auto_mod.ejecutar(iface, progreso)
        avance.close()
        self.panel.mensaje(
            tr("Autoprueba: todo pasó.") if not informe.fallos else
            tr("Autoprueba: {informe_fallos} paso(s) fallaron; el informe dice cuáles.").format(informe_fallos=informe.fallos),
            "ok" if not informe.fallos else "error")
        DialogoAutoprueba(self.panel, informe).exec()

    def _muestreador(self):
        dem = self.panel.dem_seleccionado()
        if hasattr(self, "_localizar_capas"):
            self._localizar_capas()
        if dem is None or not vivo(self.capa_nodos):
            return None
        return dem_mod.MuestreadorDEM(dem, self.capa_nodos.crs())
