"""Diseño agronómico y ficha técnica de la bomba.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from ..core.registro import silenciado

from qgis.core import QgsProject

from ..compat import vivo
from ..core import agronomia as agro_mod
from ..core import npsh as npsh_mod
from ..gis import almacen as almacen_mod
from ..gui.dialogo_agronomia import DialogoAgronomia
from ..gui.dialogo_bomba import DialogoBomba
from ..core.i18n import tr


class AccionesAgronomia:


    # ------------------------------------------------------------------
    # diseño agronómico
    # ------------------------------------------------------------------

    def abrir_agronomia(self):
        """Del cultivo al caudal del emisor, y de ahí a los parámetros de dibujo."""
        areas = self._areas_del_proyecto()
        dialogo = DialogoAgronomia(
            self.panel,
            catalogo_emisores=self.panel.catalogo_emisores,
            latitud=self._latitud_sugerida(),
            altitud=self._altitud_sugerida(),
            area_ha=areas.get("fundo") or areas.get("subunidades") or 1.0,
            datos=self._datos_agronomia,
            clima=self._clima_agronomia,
            areas=areas,
        )
        dialogo.longitud_sugerida = self._lonlat_sugerido()[0]
        dialogo.ver_estaciones = self._ver_estaciones
        self._mostrar_agronomia(dialogo)

    def _mostrar_agronomia(self, dialogo):
        """Abre la ventana; si pide un punto de NASA POWER en el mapa, va y vuelve.

        Como el diseño de portalaterales: la ventana es modal, así que se cierra con
        su código, se hace clic en el mapa y se vuelve a abrir el MISMO objeto,
        ya con el clima de ese punto.
        """
        codigo = dialogo.exec()
        if codigo and codigo == getattr(dialogo, "PUNTO", None):
            self._datos_agronomia = dialogo.datos()
            self._clima_agronomia = dialogo.estado_clima()
            self._elegir_punto_clima(dialogo)
            return
        aceptado = bool(codigo)
        # lo tecleado se guarda aunque se cancele: volver a poner el clima, el
        # cultivo y el marco desde cero cada vez es lo que hace que una ventana
        # de veinte campos se abra una sola vez
        self._datos_agronomia = dialogo.datos()
        self._clima_agronomia = dialogo.estado_clima()
        if not aceptado:
            return
        res = dialogo.resultado
        if res is None or not res.ok:
            self.panel.mensajes(res.mensajes if res else [], "error")
            # el marco, el emisor y los laterales no dependen del clima: van al
            # dibujo aunque el cálculo del agua no haya salido (0.138.0)
            aplicar = getattr(dialogo, "aplicar_al_dibujo", None)
            if aplicar is not None and aplicar() and \
                    isinstance(self._datos_agronomia, agro_mod.DatosAgronomicos):
                self._aplicar_parametros(agro_mod.geometria_de_dibujo(self._datos_agronomia),
                                         dialogo.emisor_del_catalogo())
                self.panel.mensaje(
                    tr("Se llevó al dibujo el marco, el emisor y los laterales; el cálculo del "
                       "agua (dosis, tiempo de riego, turnos) espera a que esté completo."),
                    "aviso")
            return
        self.res_agronomia = res
        self.panel.mensajes(dialogo.informe(), "aviso" if res.alertas else "ok")
        if not dialogo.aplicar_al_dibujo():
            return
        self._aplicar_agronomia(res, dialogo.emisor_del_catalogo())

    def traer_agronomia(self):
        """El botón del panel: vuelve a poner en el dibujo lo del diseño agronómico."""
        datos = getattr(self, "_datos_agronomia", None)
        if datos is None:
            self.panel.mensaje(
                tr("Todavía no hay diseño agronómico en este proyecto: ábralo en "
                   "Agronomía ▸ Diseño agronómico."), "aviso")
            return
        res = getattr(self, "res_agronomia", None)
        parametros = (agro_mod.parametros_de_dibujo(res) if res is not None and res.ok
                      else agro_mod.geometria_de_dibujo(datos))
        self._aplicar_parametros(parametros, None)


    def _elegir_punto_clima(self, dialogo):
        """Un clic en el mapa: sus coordenadas geográficas y la cota del MDE."""
        from qgis.PyQt.QtCore import QTimer

        from ..gui.herramientas import HerramientaElegirPunto

        estado = {"hecho": False}
        herramienta = HerramientaElegirPunto(
            self.canvas, tr("Clima de NASA POWER: clic en el punto. Esc vuelve sin descargar."))

        def volver(punto=None):
            if estado["hecho"]:
                return
            estado["hecho"] = True
            try:
                self.canvas.unsetMapTool(herramienta)
            except (AttributeError, RuntimeError, TypeError):
                pass
            if self.herramienta is herramienta:
                self.herramienta = None
            self._soltar()

            def reabrir():
                if punto is not None:
                    dialogo.descargar_nasa(*punto)
                self._mostrar_agronomia(dialogo)

            # fuera del evento del ratón: una ventana modal dentro de él deja la
            # herramienta a medio soltar
            QTimer.singleShot(0, reabrir)

        def colocado(x, y):
            lon, lat = self._a_geograficas(x, y)
            if lon is None:
                self.panel.mensaje(tr("No se pudo pasar el punto a coordenadas geográficas: "
                                   "revise el CRS del proyecto."), "error")
                volver()
                return
            volver((lat, lon, self._cota_en_lienzo(x, y)))

        herramienta.colocado.connect(colocado)
        herramienta.cancelada.connect(lambda: volver())
        try:
            herramienta.deactivated.connect(lambda: volver())
        except (AttributeError, TypeError):
            pass
        self.panel.mensaje(tr("Haga clic en el mapa donde quiere el clima de NASA POWER; "
                           "Esc vuelve a la ventana sin descargar."), "info")
        self.herramienta = herramienta
        self.canvas.setMapTool(herramienta)

    def _ver_estaciones(self, estaciones):
        """Capa de puntos (en memoria) con las estaciones de la biblioteca."""
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

        from ..compat import crear_campo

        nombre = tr("Estaciones CLIMWAT")
        for previa in QgsProject.instance().mapLayersByName(nombre):
            QgsProject.instance().removeMapLayer(previa.id())
        capa = QgsVectorLayer("Point?crs=EPSG:4326", nombre, "memory")
        prov = capa.dataProvider()
        prov.addAttributes([crear_campo("nombre", "str", 64),
                            crear_campo("altitud", "double", 10, 1),
                            crear_campo("dist_km", "double", 10, 1),
                            crear_campo("archivo", "str", 254)])
        capa.updateFields()
        nuevos = []
        for e in estaciones:
            if e.latitud is None or e.longitud is None:
                continue
            f = QgsFeature(capa.fields())
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(e.longitud, e.latitud)))
            f["nombre"], f["altitud"] = e.nombre, e.altitud
            f["dist_km"] = None if e.distancia_km is None else round(e.distancia_km, 1)
            f["archivo"] = e.ruta
            nuevos.append(f)
        prov.addFeatures(nuevos)
        capa.updateExtents()
        try:
            from qgis.core import QgsMarkerSymbol, QgsSingleSymbolRenderer, QgsVectorLayerSimpleLabeling

            from ..gis import etiquetas as etq

            simbolo = QgsMarkerSymbol.createSimple(
                {"name": "triangle", "color": "37,99,235", "size": "3.2",
                 "outline_color": "255,255,255"})
            capa.setRenderer(QgsSingleSymbolRenderer(simbolo))
            capa.setLabeling(QgsVectorLayerSimpleLabeling(etq.ajustes('"nombre"', tamano=9.0)))
            capa.setLabelsEnabled(True)
        except Exception:  # noqa: BLE001 - la simbología es un adorno
            silenciado()
            pass
        QgsProject.instance().addMapLayer(capa)
        self.panel.mensaje(tr("Capa «{nombre}» con {len_nuevos} estación(es).").format(nombre=nombre, len_nuevos=len(nuevos)), "ok")
        return capa

    def _a_geograficas(self, x, y):
        """(lon, lat) en WGS84 de un punto del lienzo."""
        try:
            from qgis.core import (
                QgsCoordinateReferenceSystem,
                QgsCoordinateTransform,
                QgsPointXY,
            )

            origen = self.canvas.mapSettings().destinationCrs()
            destino = QgsCoordinateReferenceSystem("EPSG:4326")
            p = QgsPointXY(x, y)
            if origen.isValid() and origen != destino:
                p = QgsCoordinateTransform(origen, destino, QgsProject.instance()).transform(p)
            return p.x(), p.y()
        except Exception:  # noqa: BLE001
            return None, None

    def _cota_en_lienzo(self, x, y):
        """La cota del MDE elegido en el panel, si lo hay."""
        try:
            from qgis.core import QgsPointXY

            from ..gis import dem as dem_mod

            dem = self.panel.dem_seleccionado() if hasattr(self.panel, "dem_seleccionado") else None
            if dem is None:
                return None
            # en el CRS del lienzo, que es el del clic: no hace falta que las
            # capas de la red estén cargadas para saber la cota de un punto
            m = dem_mod.MuestreadorDEM(dem, self.canvas.mapSettings().destinationCrs())
            cota = m.cota(QgsPointXY(x, y))
            return round(cota, 0) if cota is not None else None
        except Exception:  # noqa: BLE001 - la cota es una ayuda
            silenciado()
            return None

    def _lonlat_sugerido(self):
        """(lon, lat) del centro de la vista, para proponer el punto del clima."""
        try:
            centro = self.canvas.extent().center()
            lon, lat = self._a_geograficas(centro.x(), centro.y())
            if lon is not None:
                return round(lon, 4), round(lat, 4)
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        return -76.0, -6.5

    def _aplicar_agronomia(self, res, emisor):
        """Lleva el resultado a la pestaña Dibujo del panel."""
        self._aplicar_parametros(agro_mod.parametros_de_dibujo(res), emisor)

    def _emisor_de_los_datos(self):
        """El emisor que nombran los datos agronómicos, buscado en el catálogo del panel."""
        nombre = getattr(getattr(self, "_datos_agronomia", None), "emisor", "") or ""
        if not nombre:
            return None
        for i in range(self.panel.cmb_emisor.count()):
            e = self.panel.cmb_emisor.itemData(i)
            if getattr(e, "nombre", None) == nombre:
                return e
        return None

    def _aplicar_parametros(self, parametros, emisor):
        """Pone en el panel de dibujo el marco, los laterales y el emisor."""
        if emisor is None:
            emisor = self._emisor_de_los_datos()
        cambios = []
        if vivo(self.panel.spn_sep_emisor) and parametros["separacion_emisores"] > 0:
            self.panel.spn_sep_emisor.setValue(parametros["separacion_emisores"])
            cambios.append(tr("separación entre emisores {parametros_separac:g} m").format(parametros_separac=parametros['separacion_emisores']))
        if vivo(self.panel.spn_sep_lateral) and parametros["separacion_laterales"] > 0:
            self.panel.spn_sep_lateral.setValue(parametros["separacion_laterales"])
            cambios.append(tr("entre laterales {parametros_separac:g} m").format(parametros_separac=parametros['separacion_laterales']))
        por_linea = int(parametros.get("laterales_por_linea", 1) or 1)
        if vivo(getattr(self.panel, "spn_lat_por_linea", None)) and \
                self.panel.spn_lat_por_linea.value() != por_linea:
            self.panel.spn_lat_por_linea.setValue(por_linea)
            cambios.append(tr("{por_linea} lateral(es) por línea").format(por_linea=por_linea))
        if por_linea > 1 and vivo(getattr(self.panel, "spn_entre_laterales", None)):
            self.panel.spn_entre_laterales.setValue(parametros["entre_laterales"])
            cambios.append(tr("a {parametros_entre_l:g} m entre ellos").format(parametros_entre_l=parametros['entre_laterales']))
        if emisor is not None:
            indice = self.panel.cmb_emisor.findData(emisor)
            if indice < 0:
                indice = next((i for i in range(self.panel.cmb_emisor.count())
                               if getattr(self.panel.cmb_emisor.itemData(i), "nombre", None)
                               == emisor.nombre), -1)
            if indice >= 0:
                self.panel.cmb_emisor.setCurrentIndex(indice)
                cambios.append(f"emisor «{emisor.nombre}»")
        else:
            self.panel.mensaje(
                tr("El cálculo pide {parametros_q_emiso:g} L/h por emisor y en el catálogo no hay ninguno con ese caudal. Elija uno a mano o cárguelo en el catálogo de emisores.").format(parametros_q_emiso=parametros['q_emisor']),
                "aviso",
            )
        if cambios:
            self.panel.mensaje(
                tr("Parámetros de dibujo actualizados: ") + ", ".join(cambios) + ".", "ok"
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


    def _resumen_agronomia(self, compacto: bool = False):
        """El diseño aceptado en bloques, con el emisor del catálogo, la tubería
        lateral del panel y las subunidades dibujadas. [] sin diseño."""
        res = getattr(self, "res_agronomia", None)
        if res is None or not getattr(res, "ok", False) or getattr(res, "datos", None) is None:
            return []
        d = res.datos
        emisor = None
        try:
            catalogo = getattr(self.panel, "catalogo_emisores", None)
            nombre = d.emisor if d.sistema.es_localizado else d.aspersor
            emisor = catalogo.buscar(nombre) if catalogo is not None and nombre else None
        except Exception:  # noqa: BLE001
            emisor = None
        lateral = ""
        try:
            tub = self.panel.cmb_diam_lateral.currentData()
            if tub is not None:
                lateral = tub.etiqueta()
            else:
                # diámetro automático: al menos el material
                material = self.panel.cmb_mat_lateral.currentText().strip()
                lateral = tr("{material} (diámetro según el cálculo)").format(material=material) if material else ""
        except (AttributeError, RuntimeError):
            lateral = ""
        subunidades = 0
        try:
            capa = self._buscar_capa_sectores() if hasattr(self, "_buscar_capa_sectores") else None
            if capa is not None and vivo(capa):
                subunidades = max(0, int(capa.featureCount()))
        except Exception:  # noqa: BLE001
            subunidades = 0
        return agro_mod.resumen(res, emisor=emisor, lateral=lateral,
                                subunidades=subunidades, compacto=compacto)

    def _areas_del_proyecto(self) -> dict:
        """{"fundo": ha, "subunidades": ha} de las capas que hay y tienen área."""
        from ..gis import lotes as lotes_mod

        areas = {}
        for clave, capa in (("fundo", lotes_mod.buscar_lotes()),
                            ("subunidades", self._buscar_capa_sectores())):
            ha = area_capa_ha(capa)
            if ha > 0:
                areas[clave] = ha
        return areas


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
        # la succión de la ventana arranca con la del proyecto: dos números
        # distintos para lo mismo acababan en dos NPSH distintos
        try:
            linea = self._succion_del_panel()
            dialogo.spn_succion.setValue(linea.altura_eje_m)
            dialogo.spn_temp.setValue(linea.temperatura_c)
            q = self.panel.spn_q_bomba.value() / 1000.0
            dialogo.spn_hf_succion.setValue(linea.perdida(q))
        except (AttributeError, RuntimeError):
            pass
        if not dialogo.exec():
            return
        curva = dialogo.curva()
        if curva is None:
            return
        self.panel.poner_curva_bomba(curva)
        partes = [tr("Curva de «{curva_nombre_or_la}» con {len_curva_puntos} punto(s)").format(curva_nombre_or_la=curva.nombre or 'la bomba', len_curva_puntos=len(curva.puntos))]
        bep = curva.bep()
        if bep is not None:
            partes.append(
                tr("mejor eficiencia {bep_1_100:.0f}% a {bep_0_1000:.2f} L/s").format(bep_1_100=bep[1] * 100, bep_0_1000=bep[0] * 1000)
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
        if hasattr(self, "_localizar_capas"):
            self._localizar_capas()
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


def area_capa_ha(capa) -> float:
    """Superficie de todos los polígonos de la capa, en hectáreas; 0 sin capa.

    Elipsoidal cuando el proyecto tiene elipsoide: una capa en grados (EPSG:4326)
    o en Web Mercator daría con el área plana un número sin sentido o inflado."""
    if not vivo(capa):
        return 0.0
    medidor = None
    try:
        from qgis.core import QgsDistanceArea, QgsProject

        medidor = QgsDistanceArea()
        medidor.setSourceCrs(capa.crs(), QgsProject.instance().transformContext())
        elipsoide = QgsProject.instance().ellipsoid()
        medidor.setEllipsoid(elipsoide if elipsoide and elipsoide != "NONE" else "EPSG:7030")
    except Exception:  # noqa: BLE001  sin QgsDistanceArea (pruebas): área plana
        medidor = None
    total = 0.0
    try:
        for f in capa.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            total += medidor.measureArea(g) if medidor is not None else g.area()
    except (AttributeError, RuntimeError):
        return 0.0
    return round(total / 10000.0, 3) if total > 0 else 0.0
