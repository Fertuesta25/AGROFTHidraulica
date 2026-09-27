"""Sectores de riego, sectorizar un lote, líneas y plantas del cultivo.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from dataclasses import replace

from qgis.core import QgsPointXY, QgsProject, QgsVectorLayer

from ..compat import vivo
from ..core import sectorizar as sec_mod
from ..core import siembra as siembra_nucleo
from ..gis import capas as capas_mod
from ..gis import resultados as res_mod
from ..gis import sectores as sectores_mod
from ..gis import sectorizar as sectorizar_mod
from ..gis import siembra as siembra_mod
from ..gui import dialogo_sectorizar as dlg_sec
from ..gui.dialogo_sectorizar import DialogoSectorizar, DialogoTrazaCarretera
from ..gui.dialogo_siembra import DialogoSiembra
from ..gui.herramientas import (
    HerramientaLineaReferencia,
    HerramientaSector,
)
from .comun import paso_deshacible


class AccionesSectores:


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
            # en coordenadas de la capa y como tuplas: `sector_del_trazo` mide
            # el punto medio del trazo, y un QgsPointXY no se deja indexar
            feature = sectores_mod.sector_del_trazo(
                capa, sectores_mod.transformar_puntos(coords, ida)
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


    @paso_deshacible("Sectorizar el lote")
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


    # ------------------------------------------------------------------
    # líneas y plantas del cultivo
    # ------------------------------------------------------------------

    def activar_siembra(self):
        """Deja el ratón esperando la línea que marca la dirección de siembra."""
        if self._buscar_capa_sectores() is None:
            self.panel.mensaje(
                "No hay capa de sectores: dibuje primero el lindero con "
                "«Dibujar sector de riego».",
                "error",
            )
            self._soltar()
            return
        self.panel.mensaje(
            "Marco de plantación: dibuje con dos clics la dirección de las "
            "líneas de siembra, empezando DENTRO de uno de los sectores que "
            "quiere sembrar. Los demás se marcan en la ventana.",
            "info",
        )
        self.herramienta = HerramientaLineaReferencia(
            self.canvas, self._tras_dibujar(self._sembrar_con_linea)
        )
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Líneas y plantas del cultivo")
    def _sembrar_con_linea(self, coords):
        """La dirección ya está dibujada: elegir los sectores, preguntar y sembrar."""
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

        elegibles, features = self._sectores_elegibles(capa, coords, ida, bajo_el_clic)
        if not elegibles:
            self.panel.mensaje(
                "La capa de sectores no tiene ningún polígono que sembrar.",
                "error",
            )
            return
        if bajo_el_clic is None:
            self.panel.mensaje(
                "El trazo no cayó sobre ningún sector, así que no hay ninguno "
                "marcado: elíjalos en la ventana.",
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

        with self._espera("Trazando el marco de plantación…"):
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
        """Todos los sectores de la capa, con su marco ya medido.

        El marco de cada uno se mide aquí, una sola vez y en el sistema de la
        línea de referencia, para que la ventana pueda enseñar la cuenta cada
        vez que se toca una separación sin volver a mirar la geometría: con
        veinte sectores eso se notaría al teclear.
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
                "No se pudo localizar el GeoPackage: el marco no se guardó.", "error"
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
        en los bordes y en las esquinas. En un lote irregular la diferencia con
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
            f"El diseño agronómico pasa a contar con {res.densidad:,.0f} "
            "plantas/ha, las que de verdad caben en el sector."
            .replace(",", " "),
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


    @paso_deshacible("Dibujar el sector")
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
