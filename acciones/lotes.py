"""Acciones de los fundos: crear su capa, dibujarlos y copiarlos.

El fundo es el nivel de arriba. Dividirlo lo parte en subunidades de riego sin
borrarlo. Ver `gis.lotes`.
"""

from __future__ import annotations

from ..core.registro import silenciado

from qgis.core import QgsProject

from ..compat import vivo
from ..gis import capas as capas_mod
from ..gis import lotes as lotes_mod
from ..gis import resultados as res_mod
from ..gis import sectores as sectores_mod
from ..gui.herramientas import HerramientaSector
from .comun import paso_deshacible
from ..core.i18n import tr


class AccionesLotes:

    def _capa_lotes(self, crear: bool = True):
        """La capa de fundos; con `crear`, nueva en el GeoPackage si falta."""
        lotes = lotes_mod.buscar_lotes()
        if lotes is not None or not crear:
            if lotes is not None and crear and not getattr(self, "_lotes_preparados", False):
                self._lotes_preparados = True
                self._preparar_capa_lotes(lotes)
            return lotes
        referencia = None
        for capa in (self.capa_nodos, self._buscar_capa_sectores()):
            if vivo(capa) and capas_mod.ruta_gpkg_de(capa):
                referencia = capa
                break
        if referencia is None and self._asegurar_capas():
            referencia = self.capa_nodos
        ruta = capas_mod.ruta_gpkg_de(referencia) if referencia is not None else None
        if ruta is None:
            self.panel.mensaje(
                tr("No sé en qué GeoPackage crear la capa de fundos: cree antes las capas "
                "del proyecto (Proyecto ▸ Crear capas del proyecto)."),
                "error")
            return None
        epsg = referencia.crs().postgisSrid() or 32718
        lotes, msgs = capas_mod.asegurar_capa_lotes(ruta, epsg)
        self.panel.mensajes(msgs)
        if lotes is not None:
            existentes = {c.name() for c in QgsProject.instance().mapLayers().values()}
            if lotes.name() not in existentes:
                res_mod.estilo_lotes(lotes)
                capas_mod.registrar(None, None, None, extra=[lotes])
            self._preparar_capa_lotes(lotes)
        return lotes

    def _preparar_capa_lotes(self, lotes):
        """Formulario legible y, si queda la capa riego_predio de la 0.43, sus polígonos."""
        from ..gis import formularios as form_mod

        try:
            self.panel.mensajes(form_mod.configurar(lotes, "lotes"))
        except Exception:  # noqa: BLE001 - un formulario nunca bloquea
            silenciado()
            pass
        viejo = capas_mod.buscar_capa_por_nombre("riego_predio")
        if viejo is None or lotes.featureCount() > 0 or viejo.featureCount() == 0:
            return
        n, msgs = sectores_mod.copiar_de(viejo, lotes, campo_nombre="nombre",
                                         prefijo=lotes_mod.PREFIJO, que="fundos")
        if n:
            self.panel.mensaje(
                tr("Se pasaron a riego_lotes los {n} polígono(s) de riego_predio, la capa de la 0.43 que ya no se usa: puede quitarla del proyecto.").format(n=n), "ok")

    def crear_capa_lotes(self):
        """Proyecto ▸ Crear capa de fundos."""
        lotes = self._capa_lotes()
        if lotes is not None:
            self.panel.mensaje(
                tr("Capa «{lotes_name}» lista: {lotes_featurecount} fundo(s). Dibuje uno con Trazado ▸ Dibujar fundo, o cópielos de otra capa.").format(lotes_name=lotes.name(), lotes_featurecount=lotes.featureCount()), "ok")

    def activar_lote(self):
        if self._capa_lotes() is None:
            self._soltar()
            return
        if hasattr(self.panel, "recargar_capas_referencia"):
            self.panel.recargar_capas_referencia()
        if self._probar_qgis(tr("Fundo"), self._tras_dibujar(self._crear_lote),
                             tipo="poligono", capa=self._capa_lotes(crear=False)):
            return
        self.panel.mensaje(
            tr("Dibuje el fundo: clic en cada vértice y clic derecho para cerrar. "
            "Teclee la longitud y use Mayús para el azimut, como en la subunidad."),
            "info")
        self.herramienta = HerramientaSector(
            self.canvas, self._tras_dibujar(self._crear_lote), **self._opciones_sector(),
            nombre=tr("Fundo"), corto=tr("Fundo"))
        # el fundo se calca de lo que haya: catastro, caminos, drenes, el plano
        # general; así que engancha a todas las capas visibles del mapa
        self.herramienta.enganchar_todo = True
        self._usar_herramienta(self.herramienta)

    @paso_deshacible("Dibujar el fundo")
    def _crear_lote(self, coords):
        capa = self._capa_lotes(crear=False)
        if capa is None:
            return None
        ct = sectores_mod.transformacion(self._crs_red(), capa.crs())
        ident, msgs = lotes_mod.crear(capa, coords, ct=ct)
        self.panel.mensajes(msgs, "ok" if ident else "error")
        return ident

    def revisar_predios(self):
        """Fundo y subunidades de riego ▸ Revisar fundos y subunidades."""
        from ..gis import revision_predios as rev

        capa = self._buscar_capa_sectores()
        if capa is None:
            self.panel.mensaje(tr("No hay capa de subunidades que revisar."), "aviso")
            return
        red = None
        if vivo(self.capa_nodos) and vivo(self.capa_tramos):
            try:
                red = self._red_para_informe()
            except Exception:  # noqa: BLE001 - sin red se revisan solo los polígonos
                red = None
        with self._espera(tr("Revisando fundos y subunidades…")):
            hallazgos = rev.revisar(lotes_mod.buscar_lotes(), capa, red, self._crs_red())
        self.panel.mostrar_resumen(rev.tabla_html(hallazgos), "verificaciones")
        malos = [t for n, t in hallazgos if n != rev.OK]
        if malos:
            self.panel.mensaje(tr("Revisión: {len_malos} cosa(s) que mirar; el detalle está en el panel Resultados, pestaña Informes.").format(len_malos=len(malos)), "aviso")
        else:
            self.panel.mensaje(hallazgos[0][1], "ok")

    @paso_deshacible("Separar subunidades con el mismo id")
    def separar_ids_repetidos(self):
        """Fundo y subunidades de riego ▸ Separar subunidades con el mismo id."""
        capa = self._buscar_capa_sectores()
        if capa is None:
            self.panel.mensaje(tr("No hay capa de subunidades."), "aviso")
            return
        n, msgs = sectores_mod.separar_ids_repetidos(capa)
        self.panel.mensajes(msgs, "ok" if n else "info")

    @paso_deshacible("Copiar fundos")
    def copiar_lotes(self):
        from ..gui.dialogo_lotes import DialogoCopiarLotes
        from ..gui.panel import _geometria_es

        lotes = self._capa_lotes()
        if lotes is None:
            return
        propias = {lotes.id()}
        sectores = self._buscar_capa_sectores()
        if sectores is not None:
            propias.add(sectores.id())
        capas = [c for c in QgsProject.instance().mapLayers().values()
                 if c.id() not in propias and _geometria_es(c, "Polygon")]
        if not capas:
            self.panel.mensaje(tr("No hay ninguna otra capa de polígonos en el proyecto."), "error")
            return
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dialogo = DialogoCopiarLotes(padre, capas, lotes.featureCount())
        if not dialogo.exec():
            return
        op = dialogo.opciones()
        if op["capa"] is None:
            return
        with self._espera(tr("Copiando los fundos…")):
            n, msgs = sectores_mod.copiar_de(
                op["capa"], lotes, op["solo_seleccion"], op["campo_nombre"],
                op["campo_cultivo"], "norte_sur", "", False, 0.0, None,
                lotes_mod.PREFIJO, op["separar_partes"], op["reemplazar"],
                que="fundos",
            )
        self.panel.mensajes(msgs, "ok" if n else "error")
