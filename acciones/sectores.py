"""Subunidades de riego, dividir un fundo en subunidades, líneas y plantas del cultivo.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from ..core.registro import silenciado

from dataclasses import replace

import math

from qgis.core import QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer

from ..compat import vivo
from ..core import sectorizar as sec_mod
from ..core import siembra as siembra_nucleo
from ..gis import capas as capas_mod
from ..gis import resultados as res_mod
from ..gis import sectores as sectores_mod
from ..gis import sectorizar as sectorizar_mod
from ..gis import siembra as siembra_mod
from ..gui.dialogo_sectorizar import DialogoSectorizar, DialogoTrazaCarretera
from ..gui.dialogo_siembra import DialogoSiembra
from ..gui.herramientas import (
    HerramientaLineaReferencia,
    HerramientaSector,
)
from .comun import paso_deshacible
from ..core.i18n import tr


class AccionesSectores:


    # ------------------------------------------------------------------
    # subunidades de riego
    # ------------------------------------------------------------------

    def _buscar_capa_sectores(self):
        if vivo(self.capa_sectores):
            return self.capa_sectores
        self.capa_sectores = capas_mod.buscar_capa_sectores()
        return self.capa_sectores


    def crear_capa_sectores(self):
        """Añade la capa de subunidades al GeoPackage de la red."""
        if not self._asegurar_capas():
            return
        ruta = capas_mod.ruta_gpkg_de(self.capa_nodos)
        if ruta is None:
            self.panel.mensaje(
                tr("Las capas de la red no vienen de un GeoPackage, así que no sé "
                "dónde crear la de subunidades. Use «Crear capas del proyecto…» o "
                "cree usted una capa de polígonos llamada «riego_sectores»."),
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
                    tr("No hay capa de subunidades en el proyecto. Use «Crear capa»."),
                    "aviso",
                )
            else:
                self.panel.mensaje(
                    tr("{len_filas} subunidad(es) en «{capa_name}».").format(len_filas=len(filas), capa_name=capa.name()), "ok"
                )


    def activar_sector(self):
        if self._buscar_capa_sectores() is None:
            self.panel.mensaje(
                tr("No hay capa de subunidades: pulse «Crear capa» antes de dibujar."),
                "error",
            )
            self._soltar()
            return
        if hasattr(self.panel, "recargar_capas_referencia"):
            self.panel.recargar_capas_referencia()
        if self._probar_qgis(tr("Subunidad de riego"), self._tras_dibujar(self._crear_sector),
                             tipo="poligono", capa=self._buscar_capa_sectores()):
            return
        self.herramienta = HerramientaSector(
            self.canvas, self._tras_dibujar(self._crear_sector), **self._opciones_sector())
        self._usar_herramienta(self.herramienta)


    # --- copiar y ordenar -----------------------------------------------

    def _origen_de_la_red(self, crs_destino):
        """La fuente de la red, en el SRC de las subunidades; None si no hay."""
        capa = self.capa_nodos if vivo(self.capa_nodos) else None
        if capa is None:
            return None
        try:
            for f in capa.getFeatures():
                if str(f["tipo"] or "") in ("reservorio", "bombeo", "fuente", "tanque"):
                    p = f.geometry().asPoint()
                    ct = sectores_mod.transformacion(capa.crs(), crs_destino)
                    p = sectores_mod.transformar_punto(QgsPointXY(p.x(), p.y()), ct)
                    return (p.x(), p.y())
        except Exception:  # noqa: BLE001
            silenciado()
            return None
        return None

    def _capas_de_poligonos(self):
        from ..gui.panel import _geometria_es

        propia = self._buscar_capa_sectores()
        return [c for c in QgsProject.instance().mapLayers().values()
                if c is not propia and _geometria_es(c, "Polygon")]

    @paso_deshacible("Copiar subunidades de otra capa")
    def copiar_sectores(self):
        from ..gui.dialogo_sectores import DialogoCopiarSectores

        destino = self._buscar_capa_sectores()
        if destino is None:
            self.panel.mensaje(
                tr("No hay capa de subunidades: créela con «Crear capas del proyecto» o "
                "«Crear capa de subunidades» antes de copiar."),
                "error",
            )
            return
        capas = self._capas_de_poligonos()
        if not capas:
            self.panel.mensaje(tr("No hay ninguna otra capa de polígonos en el proyecto."), "error")
            return
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dialogo = DialogoCopiarSectores(padre, capas, destino.featureCount())
        if not dialogo.exec():
            return
        op = dialogo.opciones()
        if op["capa"] is None:
            return
        with self._espera(tr("Copiando las subunidades…")):
            n, msgs = sectores_mod.copiar_de(
                op["capa"], destino, op["solo_seleccion"], op["campo_nombre"],
                op["campo_cultivo"], op["modo"], op["campo_orden"], op["descendente"],
                op["angulo"], self._origen_de_la_red(destino.crs()), op["prefijo"],
                op["separar_partes"], op["reemplazar"], op["retiro"],
            )
        self.panel.mensajes(msgs, "ok" if n else "error")
        if n:
            self.recargar_sectores(avisar=False)

    @paso_deshacible("Ordenar y numerar subunidades")
    def ordenar_sectores(self):
        from ..gui.dialogo_sectores import DialogoOrdenarSectores

        capa = self._buscar_capa_sectores()
        if capa is None or capa.featureCount() == 0:
            self.panel.mensaje(tr("No hay subunidades que ordenar."), "error")
            return
        campos = [f.name() for f in capa.fields()]
        try:
            elegidos = capa.selectedFeatureCount()
        except Exception:  # noqa: BLE001
            elegidos = 0
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dialogo = DialogoOrdenarSectores(padre, campos, capa.featureCount(), elegidos)
        if not dialogo.exec():
            return
        op = dialogo.opciones()
        solo = set(capa.selectedFeatureIds()) if op["solo_seleccion"] else None
        _fids, msgs = sectores_mod.ordenar_capa(
            capa, op["modo"], op["campo"], op["descendente"], op["angulo"],
            self._origen_de_la_red(capa.crs()), op["renombrar"], op["prefijo"],
            op["inicio"], op["cambiar_id"], solo,
        )
        if op["cambiar_id"] and getattr(self, "plan_turnos", None) is not None:
            msgs.append(tr("Los ids cambiaron: vuelva a repartir los turnos."))
        self.panel.mensajes(msgs, "ok" if _fids else "error")
        self.recargar_sectores(avisar=False)

    # --- sectorizar -----------------------------------------------------

    def activar_sectorizar(self):
        """Deja el ratón esperando la línea de referencia del reparto."""
        from ..gis import lotes as lotes_mod

        lotes = lotes_mod.buscar_lotes()
        hay_lotes = lotes is not None and lotes.featureCount() > 0
        if hay_lotes and self._buscar_capa_sectores() is None:
            self.crear_capa_sectores()
        if self._buscar_capa_sectores() is None:
            self.panel.mensaje(
                tr("No hay fundos ni capa de subunidades: dibuje primero el fundo con "
                "«Dibujar fundo» (o cópielo de otra capa)."),
                "error",
            )
            self._soltar()
            return
        self.panel.mensaje(
            tr("Dividir el fundo en subunidades: dibuje con dos clics la línea que marca "
            "la dirección de la rejilla (las líneas de siembra, el camino) empezando "
            "DENTRO del fundo que quiere partir. Dos clics en el mismo punto: la dirección "
            "sale de las líneas de siembra o del lado más largo del fundo."),
            "info",
        )
        self.herramienta = HerramientaLineaReferencia(
            self.canvas, self._tras_dibujar(self._sectorizar_con_linea)
        )
        self._usar_herramienta(self.herramienta)


    def _sectorizar_con_linea(self, coords):
        """La línea ya está dibujada: elegir el fundo, preguntar y partir.

        El fundo es el que contiene el PRIMER clic. Podría pedirse seleccionado
        en la tabla, pero entonces sectorizar serían dos gestos en dos sitios
        distintos; así es uno solo y se ve lo que se está haciendo.
        """
        from ..gis import lotes as lotes_mod

        capa = self._buscar_capa_sectores()
        if capa is None or len(coords) < 2:
            return
        ida = sectores_mod.transformacion(self._crs_red(), capa.crs())
        punto = sectores_mod.transformar_punto(QgsPointXY(*coords[0]), ida)
        # con capa de lotes, se parte el lote donde empieza la línea, y el lote
        # se queda: los sectores van a su capa con el nombre del lote
        capa_lotes = lotes_mod.buscar_lotes()
        lote = lotes_mod.elemento_en(capa_lotes, QgsPointXY(*coords[0]), self._crs_red())
        if lote is not None:
            self._sectorizar_lote(capa, capa_lotes, lote, coords, ida)
            return
        if capa_lotes is not None and capa_lotes.featureCount() > 0:
            self.panel.mensaje(
                tr("La línea no empieza dentro de ningún fundo: se parte la subunidad que "
                "haya debajo."), "aviso")
        feature = sectores_mod.sector_en(capa, punto)
        if feature is None:
            # en coordenadas de la capa y como tuplas: `sector_del_trazo` mide
            # el punto medio del trazo, y un QgsPointXY no se deja indexar
            feature = sectores_mod.sector_del_trazo(
                capa, sectores_mod.transformar_puntos(coords, ida)
            )
        if feature is None:
            self.panel.mensaje(
                tr("El primer clic no cayó dentro de ninguna subunidad. Empiece la línea "
                "dentro del fundo que quiere partir."),
                "error",
            )
            return

        area_ha = 0.0
        try:
            area_ha = sectorizar_mod.area_real_ha(feature.geometry(), capa.crs())
        except (AttributeError, RuntimeError):
            pass
        self._abrir_dividir(dict(capa=capa, feature=feature, coords=list(coords), ida=ida,
                                 geometria=None, lote="", anteriores=[], area_ha=area_ha))


    def _sectorizar_lote(self, capa, capa_lotes, lote, coords, ida):
        """Partir un fundo de la capa de fundos: sus subunidades llevan su nombre."""
        from ..gis import lotes as lotes_mod

        sectores_mod.asegurar_campo_lote(capa)
        nombre = lotes_mod.nombre_de(lote)
        geometria = lotes_mod.geometria_en(lote, capa_lotes.crs(), capa.crs())
        if geometria is None:
            self.panel.mensaje(tr("El fundo {nombre} no tiene geometría.").format(nombre=nombre), "error")
            return
        anteriores = lotes_mod.sectores_del_lote(capa, nombre)
        self._abrir_dividir(dict(capa=capa, feature=lote, coords=list(coords), ida=ida,
                                 geometria=geometria, lote=nombre, anteriores=anteriores,
                                 area_ha=sectorizar_mod.area_real_ha(geometria, capa.crs())))

    # --- la ventana, que puede salir a dibujar carreteras y volver (0.92.1) ---

    def _abrir_dividir(self, ctx):
        """Crea la ventana de dividir el fundo y la muestra."""
        extras = self._extras_dividir(ctx["capa"], ctx["feature"], ctx["geometria"],
                                      ctx["coords"])
        azimut = self._azimut_inicial(ctx["coords"], extras["direcciones"])
        dialogo = DialogoSectorizar(
            self.panel, ctx["area_ha"], self._opciones_sectorizar, azimut=azimut,
            lote=ctx["lote"], sectores_del_lote=len(ctx["anteriores"]),
            previa=self._previa_sectorizado(ctx["capa"], ctx["feature"], ctx["coords"],
                                            ctx["ida"], ctx["geometria"], ctx["lote"], ctx),
            pedir_capa=self._traza_de_capa,
            **extras)
        ctx["dialogo"] = dialogo
        self._mostrar_dividir(ctx)

    def _mostrar_dividir(self, ctx):
        """Abre (o vuelve a abrir) la ventana y hace lo que se pida al cerrarla."""
        dialogo = ctx["dialogo"]
        dialogo._refrescar()
        codigo = dialogo.exec()
        if codigo == dialogo.DIBUJAR:
            self._dibujar_carretera(ctx)
            return
        self._borrar_previa()
        if not codigo:
            return
        self._opciones_sectorizar = dialogo.opciones()
        # la dirección definitiva puede venir corregida a mano en la ventana,
        # así que la línea se rehace con ella conservando el punto de arranque
        coords = sec_mod.linea_con_azimut(ctx["coords"], dialogo.azimut())
        carreteras = dialogo.trazas_carreteras()
        lote = ctx["lote"]
        plan = {
            "capa": ctx["capa"],
            "feature": ctx["feature"],
            "coords": list(coords),
            "ct": ctx["ida"],
            "borrar": False if lote else dialogo.borrar_original(),
            "guardar_calles": dialogo.guardar_calles(),
            "ancho_carretera": dialogo.ancho_carretera(),
            "carreteras": carreteras or None,
            "disenar": dialogo.disenar_despues(),
            "azimut": dialogo.azimut(),
        }
        if lote:
            plan.update(geometria=ctx["geometria"], lote=lote,
                        reemplazar=ctx["anteriores"] if dialogo.borrar_original() else [])
        self._ejecutar_sectorizado(plan)

    def _dibujar_carretera(self, ctx):
        """Sale de la ventana a dibujar una carretera y vuelve a ella al terminar."""
        estado = {"hecho": False}

        def volver():
            if estado["hecho"]:
                return
            estado["hecho"] = True
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(0, lambda: self._mostrar_dividir(ctx))

        def dibujada(traza):
            if len(traza) >= 2:
                ctx["dialogo"].carreteras.append(list(traza))
            else:
                self.panel.mensaje(tr("La carretera necesita al menos dos puntos."), "aviso")
            if self._otra_carretera(len(ctx["dialogo"].carreteras)):
                estado["hecho"] = True
                self._dibujar_carretera(ctx)
                return
            self._soltar()
            volver()

        self.panel.mensaje(
            tr("Trace la carretera: clic en cada vértice y clic derecho para terminar. "
            "Esc vuelve a la ventana sin ella."), "info")
        herramienta = HerramientaLineaReferencia(self.canvas, self._tras_dibujar(dibujada))
        herramienta.max_puntos = 0          # la carretera puede tener codos
        herramienta.cancelada.connect(lambda: (self._soltar(), volver()))
        self.herramienta = herramienta
        self._usar_herramienta(herramienta)

    # --- lo que la ventana de dividir el fundo propone (0.92) -------------

    def _direcciones_para(self, capa, feature, geometria, coords):
        """[(texto, azimut)]: la línea dibujada, el lado más largo y la siembra."""
        az_linea = sec_mod.azimut_de(tuple(coords[0]), tuple(coords[-1]))
        # dos clics en el mismo punto: no hay línea, la dirección sale sola
        salida = [] if linea_corta(coords) else [(tr("la línea dibujada"), az_linea)]
        try:
            g = QgsGeometry(geometria if geometria is not None else feature.geometry())
            hacia_red = sectores_mod.transformacion(capa.crs(), self._crs_red())
            if hacia_red is not None:
                g.transform(hacia_red)
            pts = []
            partes = g.asMultiPolygon() if g.isMultipart() else [g.asPolygon()]
            for anillos in partes:
                if anillos:
                    pts.extend([(p.x(), p.y()) for p in anillos[0]] + [None])
            lados = [(math.dist(a, b), a, b) for a, b in zip(pts, pts[1:])
                     if a is not None and b is not None]
            if lados:
                _d, a, b = max(lados)
                az = sec_mod.azimut_de(a, b) % 180.0
                # en el mismo sentido que la línea, para no darle la vuelta
                if abs(((az - az_linea + 90.0) % 180.0) - 90.0) > 90.0:
                    az = (az + 180.0) % 360.0
                salida.append((tr("el lado más largo del fundo"), az))
                # las filas no siempre van por el lado largo: en un fundo ancho
                # cruzan de un lado corto al otro
                salida.append((tr("perpendicular al lado más largo"), (az + 90.0) % 360.0))
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        siembra = self._azimut_de_siembra(capa, feature, geometria)
        if siembra is not None:
            salida.append((tr("las líneas de siembra"), siembra))
        return salida

    @staticmethod
    def _azimut_inicial(coords, direcciones) -> float:
        """El de la línea; sin línea (dos clics en el mismo punto), la siembra o el
        lado más largo."""
        if not linea_corta(coords) or not direcciones:
            return sec_mod.azimut_de(tuple(coords[0]), tuple(coords[-1]))
        siembra = [az for texto, az in direcciones if "siembra" in texto]
        return siembra[0] if siembra else direcciones[0][1]

    def _fuente_de_la_red(self):
        """Dónde está la fuente (reservorio, tanque o bombeo), en el CRS de la red."""
        if not self._localizar_capas():
            return None
        try:
            for f in self.capa_nodos.getFeatures():
                if str(f["tipo"]) in ("reservorio", "fuente", "bombeo", "tanque"):
                    p = f.geometry().asPoint()
                    return (p.x(), p.y())
        except Exception:  # noqa: BLE001
            silenciado()
            return None
        return None

    def _agronomia_para_dividir(self):
        res = getattr(self, "res_agronomia", None)
        if res is None or not getattr(res, "ok", False):
            return None
        return {"turnos": int(res.turnos), "caudal_ha": float(res.caudal_ha)}

    def _largo_lateral_max(self):
        """(m, texto): lo más largo que puede ser un lateral con el emisor del panel,
        su separación y la manguera más gruesa de las finas, cumpliendo su parte de
        la tolerancia de presión. (0, motivo) si no se puede calcular."""
        from ..core import dimensionado as dim_mod

        try:
            cp = self.panel.config_portalateral()
            cl = cp.config_lateral
        except Exception:  # noqa: BLE001
            return 0.0, ""
        if cl is None or cl.emisor is None or not cl.separacion:
            return 0.0, tr("Sin emisor elegido en el panel: no se calcula el largo del lateral.")
        catalogo = self.panel.catalogo_tuberias
        tuberia = cl.tuberia
        if tuberia is None:
            finos = [t for t in catalogo.filtrar(cl.material, cl.pn_bar) if t.di_mm <= 17.6]
            if not finos:
                finos = list(catalogo.filtrar(cl.material, cl.pn_bar))
            tuberia = max(finos, key=lambda t: t.di_mm) if finos else None
        if tuberia is None:
            return 0.0, tr("No hay tubería de lateral en el catálogo.")
        try:
            n, largo = dim_mod.longitud_maxima_lateral(
                cl.emisor, cl.separacion, tuberia, 0.0, self.panel.leer_parametros())
        except Exception as exc:  # noqa: BLE001
            return 0.0, tr("No se pudo calcular el largo del lateral: {exc}").format(exc=exc)
        if n <= 0:
            return 0.0, tr("Ni un emisor cumple con esa manguera.")
        texto = (tr("Calculado con {cl_emisor_nombre} cada {cl_separacion:g} m en {tuberia_etiqueta} (DI {tuberia_di_mm:g} mm), en terreno plano: hasta {n} emisores, {largo:.0f} m, con su parte de la tolerancia de presión.").format(cl_emisor_nombre=cl.emisor.nombre, cl_separacion=cl.separacion, tuberia_etiqueta=tuberia.etiqueta(), tuberia_di_mm=tuberia.di_mm, n=n, largo=largo))
        return float(largo), texto

    def _extras_dividir(self, capa, feature, geometria, coords):
        """Lo que la ventana de dividir el fundo necesita además de la geometría."""
        largo, info = self._largo_lateral_max()
        agro = self._agronomia_para_dividir()
        return dict(
            agronomia=agro,
            largo_lateral=largo,
            info_lateral=info,
            direcciones=self._direcciones_para(capa, feature, geometria, coords),
            hay_fuente=self._fuente_de_la_red() is not None,
            proponer=agro is not None and getattr(self, "_opciones_sectorizar", None) is None,
        )

    # --- vista previa (0.90.2) -------------------------------------------

    def _previa_sectorizado(self, capa, feature, coords, ida, geometria=None, lote="",
                            ctx=None):
        """La función que la ventana llama al cambiar algo: calcula el reparto sin
        escribirlo, lo dibuja en el mapa y devuelve el resumen. Con `ctx`, las
        carreteras que ya tiene la ventana entran en la vista previa (0.92.1)."""

        fuente = self._fuente_de_la_red()

        def previa(opciones, azimut):
            linea = sec_mod.linea_con_azimut(coords, azimut)
            dialogo = (ctx or {}).get("dialogo")
            carreteras = dialogo.trazas_carreteras() if dialogo is not None else []
            plan = sectorizar_mod.calcular(
                capa, feature, linea, opciones, ct=ida, geometria=geometria, lote=lote,
                fuente=fuente, carreteras=carreteras or None,
                ancho_carretera=dialogo.ancho_carretera() if carreteras else 0.0)
            self._dibujar_previa(capa, plan)
            if not plan.ok:
                return tr("<b>Vista previa:</b> ") + (" ".join(plan.mensajes)
                                                  or tr("no sale ningún reparto."))
            texto = tr("<b>Vista previa:</b> ") + plan.resumen()
            avisos = [m for m in plan.mensajes
                      if "no se fundieron" in m or "tiras" in m or "veces más largas" in m
                      or "largo máximo" in m or "no caben" in m or "No hay fuente" in m]
            if avisos:
                texto += "<br><span style='color:#b45309'>" + " ".join(avisos) + "</span>"
            return texto

        return previa

    def _dibujar_previa(self, capa, plan):
        """Las subunidades y las calles de la vista previa, como bandas en el mapa."""
        self._borrar_previa()
        try:
            from qgis.PyQt.QtGui import QColor
            from qgis.gui import QgsRubberBand

            from ..gui.herramientas import GEOM_POLIGONO
        except ImportError:  # pragma: no cover
            return
        bandas = []
        #: un color por turno, los mismos que la capa de turnos y la presentación
        from ..core.presentacion import COLORES_TURNO

        colores = [tuple(int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
                   for c in COLORES_TURNO]
        for pieza in plan.piezas:
            banda = QgsRubberBand(self.canvas, GEOM_POLIGONO)
            banda.setToGeometry(pieza.geometria, capa)
            if pieza.turno:
                r, g, b = colores[(pieza.turno - 1) % len(colores)]
                banda.setColor(QColor(r, g, b, 230))
                banda.setFillColor(QColor(r, g, b, 170))
            else:
                banda.setColor(QColor(217, 105, 42, 220))
                banda.setFillColor(QColor(217, 105, 42, 50))
            banda.setWidth(2)
            bandas.append(banda)
        for calle in plan.calles:
            banda = QgsRubberBand(self.canvas, GEOM_POLIGONO)
            banda.setToGeometry(calle.geometria, capa)
            banda.setColor(QColor(90, 90, 90, 200))
            banda.setFillColor(QColor(150, 150, 150, 90))
            banda.setWidth(1)
            bandas.append(banda)
        self._bandas_previa = bandas

    def _borrar_previa(self):
        for banda in getattr(self, "_bandas_previa", None) or []:
            try:
                banda.reset()
                self.canvas.scene().removeItem(banda)
            except (AttributeError, RuntimeError):
                pass
        self._bandas_previa = []

    def _otra_carretera(self, cuantas: int) -> bool:
        """¿Dibujar otra carretera antes de partir?"""
        from qgis.PyQt.QtWidgets import QMessageBox

        si = QMessageBox.question(
            self.panel, tr("Carreteras"),
            tr("Lleva {cuantas} carretera(s). ¿Dibujar otra?").format(cuantas=cuantas))
        return si in (getattr(QMessageBox, "Yes", None),
                      getattr(getattr(QMessageBox, "StandardButton", object), "Yes", None))


    def _traza_de_capa(self):
        """La línea de una capa ya cargada, para usarla como carretera."""
        capas = [
            c for c in QgsProject.instance().mapLayers().values()
            if isinstance(c, QgsVectorLayer) and c.geometryType() == capas_mod.GEOM_LINEA
        ]
        if not capas:
            self.panel.mensaje(
                tr("No hay ninguna capa de líneas cargada de la que tomar la "
                "carretera. Cárguela, o elija «dibujarla ahora»."),
                "error",
            )
            return None
        dialogo = DialogoTrazaCarretera(self.panel, capas)
        if not dialogo.exec():
            return None
        trazas = dialogo.trazas()
        if not trazas:
            self.panel.mensaje(
                tr("Esa capa no tiene ninguna línea seleccionada ni dibujada."), "error"
            )
            return None
        # de la capa de vías a la de la red, que es en la que vienen los trazos
        hacia_red = sectores_mod.transformacion(dialogo.capa().crs(), self._crs_red())
        return [sectores_mod.transformar_puntos(t, hacia_red) for t in trazas]


    @paso_deshacible("Dividir el fundo en subunidades")
    def _ejecutar_sectorizado(self, plan):
        with self._espera(tr("Partiendo el fundo…")):
            res = sectorizar_mod.sectorizar(
                plan["capa"],
                plan["feature"],
                plan["coords"],
                self._opciones_sectorizar,
                ct=plan["ct"],
                borrar_original=plan["borrar"],
                carretera=plan.get("carretera"),
                ancho_carretera=(plan["ancho_carretera"]
                                 if plan.get("carretera") or plan.get("carreteras") else 0.0),
                geometria=plan.get("geometria"),
                lote=plan.get("lote", ""),
                reemplazar=plan.get("reemplazar") or (),
                carreteras=plan.get("carreteras"),
                fuente=self._fuente_de_la_red(),
            )
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        if not res.ok:
            return
        if res.calles and plan["guardar_calles"]:
            self._guardar_calles(plan["capa"], res, plan.get("lote", ""))
        self.recargar_sectores(avisar=False)
        self._refrescar_enganche_local()
        if plan.get("disenar"):
            # el diseño usa la dirección del reparto, no la que adivinaría
            if not hasattr(self, "_azimutes_reparto"):
                self._azimutes_reparto = {}
            for ident in res.ids:
                self._azimutes_reparto[ident] = plan.get("azimut")
            fids = []
            try:
                for f in plan["capa"].getFeatures():
                    if sectores_mod.etiqueta_de(f) in res.ids:
                        fids.append(f.id())
            except (AttributeError, RuntimeError):
                fids = []
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(0, lambda: self.diseno_automatico(preseleccion=fids))
            return
        self.panel.mensaje(
            tr("Revise el reparto y ajuste a mano lo que haga falta: la rejilla no "
            "sabe dónde está el río."),
            "info",
        )


    # ------------------------------------------------------------------
    # líneas y plantas del cultivo
    # ------------------------------------------------------------------

    def activar_sector_siembra(self):
        """Dibujar una subunidad y sembrarla en el mismo gesto.

        Es la herramienta de la subunidad (engancha a la red, a las subunidades, a
        las líneas y plantas y a la capa de referencia, y sigue los bordes). Al
        cerrar el polígono se guarda como subunidad y se abre la ventana del marco
        de plantación con él marcado. La dirección de las líneas es la del
        primer lado dibujado, y se puede corregir en la ventana.
        """
        if self._buscar_capa_sectores() is None:
            self.panel.mensaje(
                tr("No hay capa de subunidades: pulse «Crear capa» antes de dibujar."),
                "error",
            )
            self._soltar()
            return
        if hasattr(self.panel, "recargar_capas_referencia"):
            self.panel.recargar_capas_referencia()
        self.panel.mensaje(
            tr("Subunidad con líneas y plantas: dibuje el lindero empezando por un lado "
            "paralelo a las líneas de siembra (una calle, el borde de la plantación). "
            "Al cerrarlo se siembra."),
            "info",
        )
        self.herramienta = HerramientaSector(
            self.canvas, self._tras_dibujar(self._sector_y_siembra), **self._opciones_sector())
        self._usar_herramienta(self.herramienta)

    # --- diseñar los portalaterales de una subunidad ----------------------

    def _azimut_del_sector(self, capa, feature, poligono) -> float:
        """Rumbo de las líneas de siembra dentro de la subunidad, o de su lado más largo."""
        from ..core import diseno_subunidad as dis_mod

        # la subunidad salió de dividir el fundo: su dirección es la del reparto
        try:
            del_reparto = (getattr(self, "_azimutes_reparto", None) or {}).get(
                sectores_mod.etiqueta_de(feature))
        except (AttributeError, KeyError, RuntimeError):
            del_reparto = None
        if del_reparto is not None:
            return float(del_reparto) % 180.0
        rumbo = self._azimut_de_siembra(capa, feature)
        if rumbo is not None:
            return rumbo
        ang = dis_mod.angulo_del_lado_mas_largo(poligono)
        return (90.0 - math.degrees(ang)) % 180.0

    def _azimut_de_siembra(self, capa, feature, geometria=None):
        """Mediana del rumbo de las líneas de siembra sobre el polígono, o None."""
        import statistics

        from ..core import geometria as geo

        try:
            lineas = next((c for c in self._capas_de_siembra()
                           if c.name() == capas_mod.CAPA_LINEAS_SIEMBRA), None)
        except Exception:  # noqa: BLE001
            lineas = None
        if lineas is not None:
            try:
                hacia_lineas = sectores_mod.transformacion(capa.crs(), lineas.crs())
                g = QgsGeometry(geometria if geometria is not None else feature.geometry())
                if hacia_lineas is not None:
                    g.transform(hacia_lineas)
                from qgis.core import QgsFeatureRequest

                rumbos = []
                for f in lineas.getFeatures(QgsFeatureRequest().setFilterRect(g.boundingBox())):
                    lg = f.geometry()
                    if lg is None or lg.isEmpty() or not lg.intersects(g):
                        continue
                    pts = lg.asMultiPolyline()[0] if lg.isMultipart() else lg.asPolyline()
                    if len(pts) >= 2:
                        az = geo.azimut_norte((pts[0].x(), pts[0].y()),
                                              (pts[-1].x(), pts[-1].y())) % 180.0
                        rumbos.append(az)
                    if len(rumbos) >= 50:
                        break
                if rumbos:
                    return statistics.median(rumbos)
            except Exception:  # noqa: BLE001 - se cae al lado más largo
                silenciado()
                pass
        return None


    def disenar_subunidades(self):
        """Propone los portalaterales de una subunidad y el área que riega cada uno, y lo dibuja."""
        from ..core import diseno_subunidad as dis_mod
        from ..core import geometria as geo
        from ..gui.dialogo_diseno import DialogoDiseno

        if not self._asegurar_capas():
            return
        capa = self._buscar_capa_sectores()
        filas = sectores_mod.listar(capa) if capa is not None else []
        if not filas:
            self.panel.mensaje(tr("No hay subunidades: dibuje o copie primero las subunidades de riego."),
                               "aviso")
            return
        hacia_red = sectores_mod.transformacion(capa.crs(), self._crs_red())

        def leer(fid):
            feature = sectores_mod.por_fid(capa, fid)
            if feature is None:
                return None, None, 0.0
            return (feature, sectores_mod.poligono_de(feature, None, hacia_red),
                    sectores_mod.retiro_de(feature))

        cp = self.panel.config_portalateral()
        cl = cp.config_lateral
        if cl is None or cl.emisor is None:
            self.panel.mensaje(tr("Elija el emisor del lateral en el panel Diseño."), "aviso")
            return
        catalogo = self.panel.catalogo_tuberias
        laterales = catalogo.filtrar(cl.material, cl.pn_bar)
        if cl.tuberia is not None:
            tope = cl.tuberia.di_mm
        else:
            # en goteo el lateral es manguera fina; un aspersor de 1 m³/h no
            # cabe en ella: en aspersión no se pone tope al diámetro
            es_aspersion = getattr(cl.emisor, "tipo", "") == "aspersor"
            finos = [] if es_aspersion else [t.di_mm for t in laterales if t.di_mm <= 17.6]
            tope = max(finos) if finos else None
        muestreador = self._muestreador()

        def cota(x, y):
            return muestreador.cota(QgsPointXY(x, y)) if muestreador is not None else None

        def azimut_de(fid):
            feature, poligono, _r = leer(fid)
            if poligono is None:
                return 0.0
            return self._azimut_del_sector(capa, feature, poligono)

        def calcular(fid, azimut, max_di, max_franjas, max_sub):
            _f, poligono, retiro = leer(fid)
            if poligono is None or not poligono.valido():
                return None, [], tr("La subunidad no tiene un polígono válido.")
            crit = dis_mod.Criterio(
                emisor=cl.emisor, sep_emisor=cl.separacion, sep_lineas=cp.separacion_laterales,
                parametros=self.panel.leer_parametros(), catalogo=catalogo,
                laterales_por_linea=cp.laterales_por_linea, entre_laterales=cp.entre_laterales,
                conexion=getattr(cl, "conexion", "on_line"), material_lateral=cl.material,
                pn_lateral=cl.pn_bar, tuberia_lateral=None, material_porta=cp.material,
                pn_porta=cp.pn_bar, max_diametros=cp.max_diametros, lateral_max_di_mm=max_di,
                retiro=max(retiro, cp.retiro_borde), max_subunidades=max_sub,
                cota=cota if muestreador is not None else None,
            )
            opciones = dis_mod.proponer(poligono, geo.angulo_desde_azimut(azimut), crit,
                                        max_franjas=max_franjas)
            aviso = "" if any(o.cumple for o in opciones) else (
                tr("Ninguna opción cumple: suba el tope del lateral, permita más franjas o "
                "revise el emisor y la tolerancia."))
            return poligono, opciones, aviso

        eleccion = self.panel.sector_elegido()
        inicial = eleccion if isinstance(eleccion, int) else filas[0][0]
        resumen = (
            tr("Del panel Diseño: emisor {cl_emisor_nombre} cada {cl_separacion:g} m, líneas cada {cp_separacion_late:g} m, lateral de {cl_material}, portalateral telescópico de {cp_material}.").format(cl_emisor_nombre=cl.emisor.nombre, cl_separacion=cl.separacion, cp_separacion_late=cp.separacion_laterales, cl_material=cl.material, cp_material=cp.material)
            + (tr(" Con el modelo de elevación.") if muestreador is not None else tr(" Sin modelo "
               "de elevación: terreno plano."))
        )
        dialogo = DialogoDiseno(self.panel, filas, inicial, azimut_de, laterales, tope,
                                calcular, resumen, self.panel.moneda(),
                                puede_trazar=getattr(self, "canvas", None) is not None)

        def dibujar():
            op = dialogo.elegida()
            if op is None:
                return
            fid = dialogo.sector()
            _f, poligono, retiro = leer(fid)
            nombre = dict(filas).get(fid, "")
            self._dibujar_diseno(op, poligono, retiro, nombre,
                                 geo.angulo_desde_azimut(dialogo.azimut()))

        self._abrir_diseno(dialogo, dibujar)

    def _abrir_diseno(self, dialogo, dibujar):
        """Abre la ventana del diseño; si se pide trazar la dirección, va y vuelve.

        La ventana es modal y no se puede ocultar a medio `exec()` sin cerrarla,
        así que «Trazar en el mapa…» la cierra con un código propio, se traza la
        línea con la herramienta de siempre y se vuelve a abrir el MISMO objeto,
        que conserva la subunidad, el tope y lo demás.
        """
        resultado = dialogo.exec()
        if resultado == dialogo.TRAZAR:
            self._trazar_direccion(dialogo, dibujar)
        elif resultado:
            dibujar()

    def _trazar_direccion(self, dialogo, dibujar):
        from qgis.PyQt.QtCore import QTimer

        estado = {"hecho": False}
        herramienta = None

        def volver(azimut=None):
            if estado["hecho"]:
                return
            estado["hecho"] = True
            try:
                self.canvas.unsetMapTool(herramienta)
            except (AttributeError, RuntimeError, TypeError):
                pass
            self._soltar()
            if azimut is not None:
                dialogo.poner_azimut(azimut)
                self.panel.mensaje(
                    tr("Dirección de los laterales: {azimut_180_0:.4f}° desde el norte.").format(azimut_180_0=azimut % 180.0), "info")
            # fuera del evento del ratón: abrir una ventana modal dentro de él
            # deja la herramienta a medio soltar
            QTimer.singleShot(0, lambda: self._abrir_diseno(dialogo, dibujar))

        def capturada(coords):
            if len(coords) < 2:
                volver()
                return
            volver(sec_mod.azimut_de(tuple(coords[0]), tuple(coords[-1])))

        herramienta = HerramientaLineaReferencia(self.canvas, self._tras_dibujar(capturada))
        herramienta.cancelada.connect(lambda: volver())
        try:
            # otra herramienta elegida a medio trazo: la ventana vuelve igual
            herramienta.deactivated.connect(lambda: volver())
        except (AttributeError, TypeError):
            pass
        self.panel.mensaje(
            tr("Trace con dos clics la dirección de los laterales: una calle, un camino, un "
            "dren o un lindero. Mayús ajusta a múltiplos de 15°; Esc vuelve sin cambiar."),
            "info")
        self.herramienta = herramienta
        self._usar_herramienta(herramienta)


    @paso_deshacible("Diseñar subunidades")
    def _dibujar_diseno(self, op, poligono, retiro, nombre, angulo):
        nodos, tramos, avisos = self._dibujar_opcion(op, poligono, retiro, nombre, angulo)
        self.panel.mensaje(
            tr("Subunidad «{nombre}»: {op_nombre_lower}, {op_n_subunidades} área(s) regada(s) por portalateral, {len_op_trazos} portalateral(es); se crearon {nodos} nodos y {tramos} tramos. Conecte cada hidrante a la red con una tubería y calcule. Un solo Ctrl+Z lo deshace.").format(nombre=nombre, op_nombre_lower=op.nombre.lower(), op_n_subunidades=op.n_subunidades, len_op_trazos=len(op.trazos()), nodos=nodos, tramos=tramos),
            "ok" if not avisos else "aviso")
        if avisos:
            self.panel.mensajes(avisos, "aviso")
        try:
            self._refrescar_enganche_local()
        except Exception:  # noqa: BLE001
            silenciado()
            pass

    def _dibujar_opcion(self, op, poligono, retiro, nombre, angulo):
        """Dibuja los portalaterales y laterales de una opción: (nodos, tramos, avisos)."""
        from dataclasses import replace

        from ..core import diseno_subunidad as dis_mod
        from ..gui.generadores import generar_portalateral

        self._asegurar_campos_lateral()
        cp = self.panel.config_portalateral()
        cl = replace(cp.config_lateral, tuberia=op.lateral_tuberia, subunidad=nombre)
        muestreador = self._muestreador()
        parametros = self.panel.leer_parametros()
        nodos = tramos = 0
        avisos = []
        for su in op.subunidades:
            for rama in su.ramas:
                lados, largo = dis_mod.lados_de(rama, angulo)
                cfg = replace(cp, lados=lados, largo_lateral=largo, sector=poligono,
                              retiro_borde=max(retiro, cp.retiro_borde), subunidad=nombre,
                              config_lateral=cl, telescopico=True, dh_admisible=None)
                cabecera, previos = self._cabecera_en_la_red(rama.trazo[0])
                res = generar_portalateral(
                    self.capa_nodos, self.capa_tramos, rama.trazo, cfg, self.panel.catalogo_tuberias,
                    parametros, muestreador_dem=muestreador, nodo_cabecera=cabecera)
                nodos += res.nodos_creados
                tramos += res.tramos_creados
                if not res.tramos_creados:
                    avisos.extend(res.mensajes[:2])
        return nodos, tramos, avisos


    def _opciones_sector(self) -> dict:
        """Longitud por lado y ajuste del azimut, leídos del panel al dibujar."""
        panel = self.panel
        return {
            "obtener_longitud": getattr(panel, "longitud_lado_sector", None),
            "obtener_azimut": getattr(panel, "azimut_sector", None),
        }

    @paso_deshacible("Subunidad con líneas y plantas")
    def _sector_y_siembra(self, coords):
        """El polígono ya está dibujado: guardarlo como subunidad y sembrarla."""
        sid = self._crear_sector(coords)
        capa = self._buscar_capa_sectores()
        if sid is None or capa is None:
            return
        nuevo = next((f for f in capa.getFeatures() if str(f["id"]) == sid), None)
        if nuevo is None:
            return
        # el primer lado que no sea de largo cero da la dirección de las líneas
        referencia = None
        for a, b in zip(coords, coords[1:] + coords[:1]):
            if abs(a[0] - b[0]) + abs(a[1] - b[1]) > 1e-6:
                referencia = [tuple(a), tuple(b)]
                break
        if referencia is None:
            return
        ida = sectores_mod.transformacion(self._crs_red(), capa.crs())
        self._sembrar_en(capa, referencia, ida, nuevo)

    def activar_siembra(self):
        """Deja el ratón esperando la línea que marca la dirección de siembra."""
        if self._buscar_capa_sectores() is None:
            self.panel.mensaje(
                tr("No hay capa de subunidades: dibuje primero el lindero con "
                "«Dibujar subunidad de riego»."),
                "error",
            )
            self._soltar()
            return
        self.panel.mensaje(
            tr("Marco de plantación: dibuje con dos clics la dirección de las "
            "líneas de siembra, empezando DENTRO de una de las subunidades que "
            "quiere sembrar. Las demás se marcan en la ventana."),
            "info",
        )
        self.herramienta = HerramientaLineaReferencia(
            self.canvas, self._tras_dibujar(self._sembrar_con_linea)
        )
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Líneas y plantas del cultivo")
    def _sembrar_con_linea(self, coords):
        """La dirección ya está dibujada: elegir las subunidades, preguntar y sembrar."""
        capa = self._buscar_capa_sectores()
        if capa is None or len(coords) < 2:
            return
        ida = sectores_mod.transformacion(self._crs_red(), capa.crs())
        punto = sectores_mod.transformar_punto(QgsPointXY(*coords[0]), ida)
        bajo_el_clic = sectores_mod.sector_en(capa, punto)
        if bajo_el_clic is None:
            bajo_el_clic = sectores_mod.sector_del_trazo(
                capa, sectores_mod.transformar_puntos(coords, ida)
            )
        self._sembrar_en(capa, coords, ida, bajo_el_clic)

    def _sembrar_en(self, capa, coords, ida, bajo_el_clic):
        """Pregunta el marco y siembra, con `bajo_el_clic` ya marcado en la lista."""
        elegibles, features = self._sectores_elegibles(capa, coords, ida, bajo_el_clic)
        if not elegibles:
            self.panel.mensaje(
                tr("La capa de subunidades no tiene ningún polígono que sembrar."),
                "error",
            )
            return
        if bajo_el_clic is None:
            self.panel.mensaje(
                tr("El trazo no cayó sobre ninguna subunidad, así que no hay ninguna "
                "marcada: elíjalas en la ventana."),
                "aviso",
            )

        cultivo = siembra_mod.texto_de(bajo_el_clic, "cultivo") if bajo_el_clic is not None else ""
        azimut = sec_mod.azimut_de(tuple(coords[0]), tuple(coords[-1]))
        dialogo = DialogoSiembra(
            self.panel,
            sectores=elegibles,
            opciones=self._opciones_siembra or self._siembra_de_agronomia(cultivo),
            azimut=azimut,
            cultivo=cultivo,
            retiro=0.0,
        )
        if not dialogo.exec():
            return
        # si no quedó ninguno marcado, `sembrar` lo dice: no hace falta un
        # segundo guardián aquí que diría lo mismo o, peor, se callaría
        elegidos = [features[n] for n in dialogo.elegidos() if n in features]
        self._opciones_siembra = dialogo.opciones()
        coords = sec_mod.linea_con_azimut(coords, dialogo.azimut())

        with self._espera(tr("Trazando el marco de plantación…")):
            res = siembra_mod.sembrar(
                elegidos,
                list(coords),
                self._opciones_siembra,
                ct=ida,
                retiro=dialogo.retiro(),
                continua=dialogo.continua(),
            )
        self.panel.mensajes(res.mensajes, "aviso" if res.mensajes else "ok")
        if not res.lineas:
            return
        self._escribir_siembra(capa, res, dialogo)


    def _sectores_elegibles(self, capa, coords, ct, bajo_el_clic):
        """Todas las subunidades de la capa, con su marco ya medido.

        El marco de cada uno se mide aquí, una sola vez y en el sistema de la
        línea de referencia, para que la ventana pueda enseñar la cuenta cada
        vez que se toca una separación sin volver a mirar la geometría: con
        veinte subunidades eso se notaría al teclear.
        """
        origen, angulo = siembra_mod.sistema_de(coords, ct)
        marcado = bajo_el_clic.id() if bajo_el_clic is not None else None
        elegibles, features = [], {}
        for f in capa.getFeatures():
            nombre = siembra_mod.nombre_de(f)
            if not nombre or nombre in features:
                continue
            geometria = f.geometry()
            if geometria is None or geometria.isEmpty():
                continue
            marco = None
            try:
                contorno = sectorizar_mod._vertices(geometria)
                if len(contorno) >= 3:
                    marco = sec_mod.marco_de(contorno, origen, angulo)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                marco = None
            elegibles.append(
                siembra_nucleo.SectorElegible(
                    nombre=nombre,
                    area_ha=geometria.area() / 10_000.0,
                    cultivo=siembra_mod.texto_de(f, "cultivo"),
                    retiro=siembra_mod.retiro_de(f),
                    marco=marco,
                    elegido=marcado is not None and f.id() == marcado,
                )
            )
            features[nombre] = f
        elegibles.sort(key=lambda s: s.nombre)
        return elegibles, features


    def _siembra_de_agronomia(self, cultivo: str):
        """El marco que ya tenga puesto en el diseño agronómico.

        Teclear el marco dos veces es la forma más segura de que un día no
        coincidan, y es el mismo dato en los dos sitios. La distancia al borde
        arranca en media separación, que es lo que se replantea en campo cuando
        nadie ha dicho otra cosa.
        """
        datos = self._datos_agronomia
        if datos is None:
            return None
        return siembra_nucleo.Opciones(
            sep_plantas=datos.marco_plantas,
            sep_lineas=datos.marco_filas,
            primera_linea=datos.marco_filas / 2.0,
            primera_planta=datos.marco_plantas / 2.0,
            cultivo=cultivo or datos.cultivo,
        )


    def _escribir_siembra(self, capa_sectores, res, dialogo):
        """Crea las dos capas si hacen falta y vuelca en ellas lo trazado."""
        ruta = ""
        try:
            ruta = capa_sectores.source().split("|", 1)[0]
        except (AttributeError, RuntimeError):
            pass
        if not ruta:
            self.panel.mensaje(
                tr("No se pudo localizar el GeoPackage: el marco no se guardó."), "error"
            )
            return
        epsg = 32718
        try:
            epsg = capa_sectores.crs().postgisSrid() or epsg
        except (AttributeError, RuntimeError):
            pass
        capa_lineas, capa_plantas, msgs = capas_mod.asegurar_capas_de_siembra(ruta, epsg)
        self.panel.mensajes(msgs)

        siembra_mod.escribir(
            capa_lineas if dialogo.dibujar_lineas() else None,
            capa_plantas if dialogo.dibujar_plantas() else None,
            res,
            self._opciones_siembra,
        )
        extra = [c for c in (capa_lineas, capa_plantas) if c is not None]
        if extra:
            capas_mod.registrar(None, None, None, extra=extra)
        self.panel.mensaje(
            siembra_nucleo.resumen(
                res.plantas_escritas or res.plantas,
                res.lineas_escritas or len(res.lineas),
                res.area_ha,
                self._opciones_siembra,
                sectores=len(res.sectores),
            ),
            "ok",
        )
        # la densidad que manda en el caudal es la contada, no la del marco
        if res.plantas:
            self._devolver_a_agronomia(res)


    def _devolver_a_agronomia(self, res):
        """Lleva el marco dibujado y la densidad REAL al diseño agronómico.

        La densidad del marco es una división; la contada sale de haber
        recortado el marco contra el lindero, así que incluye lo que se pierde
        en los bordes y en las esquinas. En un fundo irregular la diferencia con
        la teórica pasa del diez por ciento, y es el número que multiplica al
        caudal por planta.
        """
        self._densidad_sembrada = res.densidad
        datos = self._datos_agronomia
        if datos is None:
            return
        opciones = self._opciones_siembra
        self._datos_agronomia = replace(
            datos,
            marco_plantas=opciones.sep_plantas,
            marco_filas=opciones.sep_lineas,
            cultivo=opciones.cultivo or datos.cultivo,
            densidad_real=res.densidad,
        )
        self.panel.mensaje(
            tr("El diseño agronómico pasa a contar con {res_densidad:,.0f} plantas/ha, las que de verdad caben en la subunidad.").format(res_densidad=res.densidad)
            .replace(",", " "),
            "info",
        )


    def _guardar_calles(self, capa_sectores, res, lote: str = ""):
        """Escribe las calles en riego_calles, creándola si hace falta."""
        ruta = ""
        try:
            ruta = capa_sectores.source().split("|", 1)[0]
        except (AttributeError, RuntimeError):
            pass
        if not ruta:
            self.panel.mensaje(
                tr("No se pudo localizar el GeoPackage: las calles no se guardaron."),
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
        cuantas, errores = sectorizar_mod.escribir_calles(capa_calles, res.calles, lote)
        self.panel.mensajes(errores, "aviso")
        if cuantas:
            capas_mod.registrar(None, None, None, extra=[capa_calles])
            self.panel.mensaje(
                tr("{cuantas} calles guardadas en «{capas_mod_capa_cal}» ({res_area_calles_ha:.2f} ha; los cruces cuentan una vez).").format(cuantas=cuantas, capas_mod_capa_cal=capas_mod.CAPA_CALLES, res_area_calles_ha=res.area_calles_ha),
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


    @paso_deshacible("Dibujar la subunidad")
    def _crear_sector(self, coords):
        capa = self._buscar_capa_sectores()
        if capa is None:
            return
        from ..gis import lotes as lotes_mod

        ct = sectores_mod.transformacion(self._crs_red(), capa.crs())
        lote = ""
        capa_lotes = lotes_mod.buscar_lotes()
        if capa_lotes is not None and len(coords) >= 3:
            sectores_mod.asegurar_campo_lote(capa)
            pts = [sectores_mod.transformar_punto(QgsPointXY(*p), ct) for p in coords]
            lote = lotes_mod.que_contiene(capa_lotes, QgsGeometry.fromPolygonXY([pts]),
                                          capa.crs())
        sid, msgs = sectores_mod.crear_sector(
            capa,
            coords,
            nombre=self.panel.nombre_sector_nuevo(),
            retiro=self.panel.spn_retiro.value(),
            ct=ct,
            sin_solapes=self.panel.sin_solapes() if hasattr(self.panel, "sin_solapes") else False,
            lote=lote,
        )
        self.panel.mensajes(msgs, "ok" if sid else "error")
        if sid is None:
            return None
        self.recargar_sectores(avisar=False)
        # dejar seleccionada la subunidad recién dibujada
        for fid, etiqueta in sectores_mod.listar(capa):
            f = capa.getFeature(fid)
            if f.isValid() and str(f["id"]) == sid:
                indice = self.panel.cmb_sector.findData(int(fid))
                if indice >= 0:
                    self.panel.cmb_sector.setCurrentIndex(indice)
                break
        return sid


    def _con_sector(self, cfg, coords):
        """Añade a la configuración la subunidad que corresponde al trazo.

        El retiro guardado en la propia subunidad manda sobre el del panel cuando
        este está en cero: así cada parcela recuerda su calle o su cerco.
        """
        poligono, retiro = self._sector_para(coords)
        if poligono is None:
            return replace(cfg, sector=None)
        # lo dibujado queda marcado con su sector: de ahí salen el resumen por
        # sector, el metrado y los turnos
        extra = {}
        if not getattr(cfg, "subunidad", "") and poligono.nombre:
            extra["subunidad"] = poligono.nombre
        lateral = getattr(cfg, "config_lateral", None)
        if lateral is not None and not lateral.subunidad and poligono.nombre:
            extra["config_lateral"] = replace(lateral, subunidad=poligono.nombre)
        if retiro > 0 and cfg.retiro_borde <= 0:
            self.panel.mensaje(
                tr("Retiro de {retiro:.1f} m tomado de la subunidad «{poligono_nombre}».").format(retiro=retiro, poligono_nombre=poligono.nombre)
            )
            return replace(cfg, sector=poligono, retiro_borde=retiro, **extra)
        return replace(cfg, sector=poligono, **extra)


    def _sector_para(self, coords, avisar: bool = True):
        """(polígono, retiro) de la subunidad que corresponde al trazo, según el combo.

        `avisar=False` para la vista previa, que pregunta a cada movimiento del
        ratón y no puede llenar el panel de mensajes."""
        eleccion = self.panel.sector_elegido()
        if eleccion is None:
            return None, 0.0
        capa = self._buscar_capa_sectores()
        if capa is None:
            if eleccion == "auto":
                return None, 0.0
            if avisar:
                self.panel.mensaje(tr("No encuentro la capa de subunidades."), "aviso")
            return None, 0.0
        # el trazo viene en el CRS de la red; el sector puede estar en otro
        hacia_capa = sectores_mod.transformacion(self._crs_red(), capa.crs())
        hacia_red = sectores_mod.transformacion(capa.crs(), self._crs_red())
        coords_capa = sectores_mod.transformar_puntos(coords, hacia_capa)

        if eleccion == "auto":
            feature = sectores_mod.sector_del_trazo(capa, coords_capa)
            if feature is None:
                if not avisar:
                    return None, 0.0
                self.panel.mensaje(
                    tr("El trazo no cae sobre ninguna subunidad: se usa el largo fijo. "
                    "Dibuje la subunidad primero o elíjala en la lista."),
                    "aviso",
                )
                return None, 0.0
        else:
            feature = sectores_mod.por_fid(capa, eleccion)
            if feature is None:
                # el fid cambia al guardar una capa en edición: se vuelve a leer la
                # lista y la subunidad se reconoce por su nombre (0.138.0)
                self.recargar_sectores(avisar=False)
                eleccion = self.panel.sector_elegido()
                if isinstance(eleccion, int):
                    feature = sectores_mod.por_fid(capa, eleccion)
            if feature is None:
                if avisar:
                    self.panel.mensaje(tr("La subunidad elegida ya no está en la capa."), "aviso")
                return None, 0.0
        punto = QgsPointXY(*coords_capa[0]) if coords_capa else None
        return (
            sectores_mod.poligono_de(feature, punto, hacia_red),
            sectores_mod.retiro_de(feature),
        )


def linea_corta(coords, minimo: float = 1.0) -> bool:
    """¿Dos clics casi en el mismo punto? Entonces no marcan dirección."""
    if len(coords) < 2:
        return True
    return math.dist(tuple(coords[0]), tuple(coords[-1])) < minimo
