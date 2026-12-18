"""Edición de lo dibujado: emisores de una subunidad, longitud, repetir, borrar, invertir, partir y unir.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from qgis.core import QgsPointXY
from qgis.PyQt.QtGui import QColor

from ..compat import vivo
from ..core import laterales as lat_mod
from ..core import subunidades as su_mod
from ..core import terciaria as ter_mod
from ..core.red import TipoNodo, TipoTramo
from ..gis import edicion as edicion_mod
from ..gis import sectores as sectores_mod
from ..gis import resultados as res_mod
from ..gis import topologia as topo_mod
from ..gui.dialogo_laterales import DialogoLaterales
from ..gui.dialogo_terciaria import DialogoTerciaria
from ..gui.dialogos import (
    DialogoEmisores,
    DialogoLongitud,
    DialogoRepetir,
)
from ..gui.generadores import (
    generar_lateral,
)
from .comun import _confirmar, paso_deshacible
from ..core.i18n import tr


class AccionesEdicion:


    def _geometria_de(self, capa, fid):
        """La geometría de una subunidad en el SRC de los nodos, y su nombre."""
        feature = sectores_mod.por_fid(capa, fid) if capa else None
        if feature is None:
            return None, ""
        geometria = feature.geometry()
        ct = sectores_mod.transformacion(capa.crs(), self.capa_nodos.crs())
        if ct is not None and geometria is not None:
            from qgis.core import QgsGeometry

            try:
                geometria = QgsGeometry(geometria)
                geometria.transform(ct)
            except Exception:  # noqa: BLE001
                geometria = feature.geometry()
        return geometria, sectores_mod.etiqueta_de(feature)

    def _geometria_ambito(self, ambito):
        """Geometría de la subunidad elegida, o None para «toda la red»."""
        if ambito == DialogoEmisores.TODA_LA_RED:
            return None, tr("toda la red")
        if ambito == DialogoEmisores.SELECCION:
            return None, tr("la selección")
        geometria, nombre = self._geometria_de(self._buscar_capa_sectores(), ambito)
        if geometria is None:
            return None, tr("toda la red")
        return geometria, f"la subunidad «{nombre}»"

    def _donde(self, ambito) -> str:
        if isinstance(ambito, tuple):
            capa = self._buscar_capa_sectores()
            nombres = [self._geometria_de(capa, fid)[1] for fid in ambito]
            muestra = ", ".join(n for n in nombres[:6] if n)
            return (f"{len(ambito)} subunidades ({muestra}"
                    + ("…" if len(nombres) > 6 else "") + ")")
        return self._geometria_ambito(ambito)[1]

    def _emisores_de(self, ambito, indice=None, por_subunidad=None):
        """fid de los emisores del ámbito. Con `indice` (un IndiceEmisores) y
        `por_subunidad` (un dict de recuerdo), contar muchas veces es barato."""
        if ambito == DialogoEmisores.SELECCION:
            return [
                f.id()
                for f in self.capa_nodos.getSelectedFeatures()
                if f["tipo"] == TipoNodo.EMISOR.value
            ]
        indice = indice or edicion_mod.IndiceEmisores(self.capa_nodos)
        if ambito == DialogoEmisores.TODA_LA_RED:
            return indice.todos
        capa = self._buscar_capa_sectores()
        recuerdo = por_subunidad if por_subunidad is not None else {}

        def de(fid):
            if fid not in recuerdo:
                geometria = self._geometria_de(capa, fid)[0]
                recuerdo[fid] = indice.dentro(geometria) if geometria is not None else []
            return recuerdo[fid]

        fids = ambito if isinstance(ambito, tuple) else (ambito,)
        vistos, salida = set(), []
        for fid in fids:
            for e in de(fid):
                if e not in vistos:
                    vistos.add(e)
                    salida.append(e)
        return salida

    @paso_deshacible("Configurar emisores")
    def cambiar_emisores(self):
        """Configurar los emisores de lo dibujado: tipo de riego, modelo o caudal,
        en una o varias subunidades, la selección o todo el proyecto."""
        if not self._asegurar_capas():
            return
        capa = self._buscar_capa_sectores()
        sectores = sectores_mod.listar(capa) if capa is not None else []
        try:
            seleccionadas = list(capa.selectedFeatureIds()) if capa is not None else []
        except (AttributeError, RuntimeError):
            seleccionadas = []
        catalogo = self.panel.catalogo_emisores
        # el índice de emisores se arma una vez y cada subunidad se busca una vez:
        # el diálogo recuenta a cada casilla que se marca
        with self._espera(tr("Leyendo los emisores dibujados…")):
            indice = edicion_mod.IndiceEmisores(self.capa_nodos)
        por_subunidad = {}
        cache = {}

        def emisores(ambito):
            if ambito == DialogoEmisores.SELECCION:
                return self._emisores_de(ambito)
            if ambito not in cache:
                cache[ambito] = self._emisores_de(ambito, indice, por_subunidad)
            return cache[ambito]

        dialogo = DialogoEmisores(
            self.panel,
            catalogo.emisores,
            sectores,
            lambda ambito: len(emisores(ambito)),
            seleccionadas=seleccionadas,
            tipos=lambda ambito: edicion_mod.tipos_de(self.capa_nodos, emisores(ambito),
                                                      catalogo),
        )
        if not dialogo.exec():
            return
        ambito = dialogo.ambito()
        donde = self._donde(ambito)
        fids = emisores(ambito)
        with self._espera(tr("Cambiando {len_fids} emisor(es) en {donde}…").format(len_fids=len(fids), donde=donde)):
            res = edicion_mod.cambiar_emisores(
                self.capa_nodos,
                fids,
                catalogo,
                emisor=dialogo.emisor(),
                q_nom_lh=dialogo.caudal(),
            )
        if res.ok:
            res.mensajes.insert(0, tr("Emisores de {donde}:").format(donde=donde))
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")


    def _emisores_en_uso(self) -> dict:
        """{nombre del emisor: cuántos nodos de la capa lo usan}."""
        cuenta = {}
        capa = self.capa_nodos if vivo(self.capa_nodos) else None
        if capa is None or capa.fields().indexOf("emisor") < 0:
            return cuenta
        try:
            for f in capa.getFeatures():
                nombre = str(f["emisor"] or "").strip()
                if nombre and nombre != "NULL":
                    cuenta[nombre] = cuenta.get(nombre, 0) + 1
        except (RuntimeError, KeyError):
            pass
        return cuenta


    @paso_deshacible("Editar el catálogo de emisores")
    def editar_catalogo_emisores(self, pestana: str = "datos"):
        """Añadir, modificar o quitar emisores, y llevarlo a los ya dibujados.

        Se puede editar el catálogo sin red dibujada: entonces no hay capa que
        poner al día y no se pide crearla.
        """
        if not (vivo(self.capa_nodos) and vivo(self.capa_tramos)):
            from ..gis import capas as capas_mod

            n, t = capas_mod.buscar_capas()
            if n and t:
                self.capa_nodos, self.capa_tramos = n, t
        antes = self.panel.catalogo_emisores
        renombres = self.panel.editar_catalogo_emisores(
            pestana=pestana, en_uso=self._emisores_en_uso())
        if renombres is None or not vivo(self.capa_nodos):
            return
        n = edicion_mod.actualizar_emisores(
            self.capa_nodos, antes, self.panel.catalogo_emisores, renombres)
        if n:
            self.panel.mensaje(
                tr("{n} emisor(es) dibujados tomaron el nombre, el caudal o la presión nominal nuevos (un solo Ctrl+Z lo deshace).").format(n=n), "ok")


    def editar_curva_emisor(self):
        self.editar_catalogo_emisores("curva")


    @paso_deshacible("Ajustar la longitud")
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
                tr("Seleccione en «red_tramos» el tramo que quiere ajustar (o varios "
                "consecutivos) y vuelva a pulsar."),
                "error",
            )
            return
        cadena = red.cadena(ids)
        if cadena is None:
            self.panel.mensaje(
                tr("Los {len_ids} tramo(s) seleccionados no forman un tramo continuo colgado de la fuente. Seleccione tramos consecutivos y compruebe la topología con «Sanear topología».").format(len_ids=len(ids)),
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

        with self._espera(tr("Ajustando la geometría…")):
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
            self.panel.mensaje(tr("No se pudo reconstruir la traza del lateral."), "error")
            return
        cadena = red.cadena(ids_tramos)
        inicio = cadena[1] if cadena else None
        with self._espera(tr("Rehaciendo los emisores del lateral…")):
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
            tr("Lateral rehecho: se borraron {n_nodos} nodo(s) y {n_tramos} tramo(s), y se crearon {nuevo_nodos_creado} nodo(s) y {nuevo_tramos_cread} tramo(s).").format(n_nodos=n_nodos, n_tramos=n_tramos, nuevo_nodos_creado=nuevo.nodos_creados, nuevo_tramos_cread=nuevo.tramos_creados),
            "ok",
        )


    # --- repetir ------------------------------------------------------

    @paso_deshacible("Repetir el lateral")
    def repetir_lateral(self):
        """Copia el lateral seleccionado N veces a lo largo del portalateral."""
        red = self._construir_red_laxa()
        if red is None:
            return
        ids = self._tramos_seleccionados()
        if not ids:
            self.panel.mensaje(
                tr("Seleccione en «red_tramos» el lateral que quiere repetir —o un "
                "tramo suyo— y vuelva a pulsar."),
                "error",
            )
            return
        if len(ids) == 1:
            ids = topo_mod.cadena_de(red, ids[0])
        cadena = red.cadena(ids)
        if cadena is None:
            self.panel.mensaje(
                tr("Los tramos seleccionados no forman un lateral continuo colgado de "
                "la fuente. Compruebe la topología con «Sanear topología»."),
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
        with self._espera(tr("Repitiendo el lateral {dialogo_copias} vez(ces)…").format(dialogo_copias=dialogo.copias())):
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
        """Polígono de la subunidad que contiene al nodo, y su retiro. (None, 0) si no hay.

        El punto viene en el CRS de la red y la capa de subunidades puede estar en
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


    @paso_deshacible("Borrar el lateral")
    def _al_señalar_borrar(self, x, y):
        red = self._construir_red_laxa()
        if red is None:
            return
        _f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        orden = topo_mod.cadena_de(red, tid)
        if not orden:
            self.panel.mensaje(tr("El tramo {tid} no está en la red construida.").format(tid=tid), "error")
            return
        largo = edicion_mod.longitud_de(self.capa_tramos, orden)
        cadena = red.cadena(orden)
        nodos = topo_mod._recorrer(red, orden, cadena[1]) if cadena else []
        cuelga = red.aguas_abajo(cadena[2]) if cadena else []
        aviso = ""
        if cuelga:
            aviso = (
                tr("\n\nATENCIÓN: del extremo cuelgan {len_cuelga} nodo(s) más, que quedarían desconectados de la fuente.").format(len_cuelga=len(cuelga))
            )
        if not _confirmar(
            self.panel,
            tr("Borrar el lateral"),
            tr("Se borrarán {len_orden} tramo(s) ({largo:.1f} m) y {max_0_len_nodos_1} nodo(s), incluidos sus emisores.\n\nEmpieza en {cadena_1_if_cadena} y termina en {cadena_2_if_cadena}.{aviso}").format(len_orden=len(orden), largo=largo, max_0_len_nodos_1=max(0, len(nodos) - 1), cadena_1_if_cadena=cadena[1] if cadena else '?', cadena_2_if_cadena=cadena[2] if cadena else '?', aviso=aviso),
        ):
            return
        with self._espera(tr("Borrando el lateral…")):
            n_nodos, n_tramos = edicion_mod.borrar_cadena(
                self.capa_nodos, self.capa_tramos, red, orden
            )
        self.panel.mensaje(
            tr("Lateral borrado: {n_tramos} tramo(s) y {n_nodos} nodo(s).").format(n_tramos=n_tramos, n_nodos=n_nodos), "ok"
        )
        self._invalidar_red_señalada()


    # --- borrar la red de una subunidad ----------------------------------

    def activar_vaciar_subunidad(self):
        if self._buscar_capa_sectores() is None:
            self.panel.mensaje(tr("Hace falta la capa de subunidades: la herramienta se usa "
                               "con un clic dentro de una subunidad."), "error")
            self._soltar()
            return
        self._vaciar_cache = {}
        self._vaciar_indice = None
        self._señalar(
            "vaciar_subunidad",
            tr("Borrar la red de una subunidad: clic dentro del polígono. Se borran sus "
            "portalaterales, sus laterales, sus emisores y su válvula de entrada; la "
            "secundaria y el polígono se quedan."),
            "aspa",
            QColor(217, 43, 43, 220),
        )

    def _red_de_subunidad_en(self, x, y, red):
        """(etiqueta, RedDeSubunidad) de la subunidad bajo (x, y), en el CRS de la
        red; (None, None) si no hay subunidad ahí. Se guarda por polígono mientras
        la herramienta está activa: el resaltado lo pregunta a cada movimiento."""
        from qgis.core import QgsSpatialIndex

        capa = self._buscar_capa_sectores()
        if capa is None or red is None:
            return None, None
        if getattr(self, "_vaciar_indice", None) is None:
            self._vaciar_indice = QgsSpatialIndex(capa.getFeatures())
            self._vaciar_cache = {}
        ida = sectores_mod.transformacion(self._crs_red(), capa.crs())
        punto = sectores_mod.transformar_punto(QgsPointXY(x, y), ida)
        feature = sectores_mod.sector_en(capa, punto, self._vaciar_indice)
        if feature is None:
            return None, None
        cache = getattr(self, "_vaciar_cache", None)
        if cache is None:
            cache = self._vaciar_cache = {}
        if feature.id() not in cache:
            vuelta = sectores_mod.transformacion(capa.crs(), self._crs_red())
            poligono = sectores_mod.poligono_de(feature, punto, vuelta)
            etiqueta = sectores_mod.etiqueta_de(feature)
            if poligono is None:
                cache[feature.id()] = (etiqueta, su_mod.RedDeSubunidad())
            else:
                cache[feature.id()] = (etiqueta, su_mod.red_de_poligono(
                    red, poligono.contiene, etiqueta))
        return cache[feature.id()]

    def _resaltar_vaciar_subunidad(self, x, y):
        _et, res = self._red_de_subunidad_en(x, y, self._red_en_cache())
        if res is None or res.vacia:
            return None
        return self._geometria_de(res.tramos)

    @paso_deshacible("Borrar la red de la subunidad")
    def _al_señalar_vaciar_subunidad(self, x, y):
        red = self._red_para_señalar()
        if red is None:
            return
        etiqueta, res = self._red_de_subunidad_en(x, y, red)
        if etiqueta is None:
            self.panel.mensaje(tr("El clic no cayó dentro de ninguna subunidad."), "aviso")
            return
        if res.vacia:
            self.panel.mensaje(tr("La subunidad {etiqueta} no tiene portalaterales ni laterales dibujados.").format(etiqueta=etiqueta), "aviso")
            return
        partes = []
        if res.portalaterales:
            partes.append(f"{res.portalaterales} portalateral(es) "
                          f"({res.largo_portalateral:,.1f} m)")
        if res.laterales:
            partes.append(f"{res.laterales} lateral(es) ({res.largo_lateral:,.1f} m)")
        if getattr(res, "valvulas", 0):
            partes.append(tr("{n} válvula(s) de entrada").format(n=res.valvulas))
        if not _confirmar(
            self.panel,
            tr("Borrar la red de la subunidad"),
            tr("En la subunidad {etiqueta} se borrarán {y_join_partes}: {len_res_tramos} tramo(s) y {len_res_nodos} nodo(s), con {res_emisores:,} emisor(es).\n\nEl polígono y la secundaria se quedan. Se deshace con Ctrl+Z.").format(etiqueta=etiqueta, y_join_partes=' y '.join(partes), len_res_tramos=len(res.tramos), len_res_nodos=len(res.nodos), res_emisores=res.emisores),
        ):
            return
        with self._espera(tr("Borrando la red de la subunidad…")):
            n_nodos, n_tramos = edicion_mod.borrar_ids(
                self.capa_nodos, self.capa_tramos, res.tramos, res.nodos)
        self.panel.mensaje(
            tr("Subunidad {etiqueta}: borrados {n_tramos} tramo(s) y {n_nodos} nodo(s). Puede volver a trazarla o usar el diseño automático.").format(etiqueta=etiqueta, n_tramos=n_tramos, n_nodos=n_nodos), "ok")
        self._vaciar_cache = {}
        self._invalidar_red_señalada()


    # --- diámetro de los laterales ---------------------------------------

    def activar_diametro_laterales(self):
        self._señalar(
            "laterales",
            "Cambiar diámetro de laterales: clic en cualquier tramo de un lateral.",
            "circulo",
            QColor(138, 90, 18, 230),
        )


    def _resaltar_laterales(self, x, y):
        """El lateral sobre el que se va a decidir."""
        f = self._tramo_bajo_cursor(x, y)
        red = self._red_en_cache()
        if f is None or red is None:
            return None
        t = red.tramos.get(str(f["id"]))
        if t is None or t.tipo != TipoTramo.LATERAL:
            return None
        return self._geometria_de(topo_mod.cadena_de(red, str(f["id"])))


    @paso_deshacible("Cambiar el diámetro de los laterales")
    def _al_señalar_laterales(self, x, y):
        red = self._red_para_señalar()
        if red is None:
            return
        _f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        propio, error = lat_mod.alcance(red, tid, lat_mod.LATERAL)
        if not propio:
            self.panel.mensaje(error, "aviso")
            return
        try:
            cfg = self.panel.config_lateral()
            conexion, material = cfg.conexion, cfg.material
        except Exception:  # noqa: BLE001
            conexion, material = "on_line", ""
        dialogo = DialogoLaterales(self.panel, red, tid, self.panel.catalogo_tuberias,
                                   red.parametros, conexion=conexion, material=material)
        if not dialogo.exec():
            return
        cambios = dialogo.cambios()
        ev = dialogo.evaluacion()
        n = res_mod.escribir_tuberias(self.capa_tramos, cambios)
        detalle = (tr(" Cumplen {ev_cumplen} de {ev_total} laterales.").format(ev_cumplen=ev.cumplen, ev_total=ev.total) if ev is not None else "")
        self.panel.mensaje(
            tr("{ev_tuberia_etiquet} puesta en {n} tramo(s) de {len_dialogo_latera} lateral(es).{detalle} Vuelva a calcular la red. Ctrl+Z lo deshace.").format(ev_tuberia_etiquet=ev.tuberia.etiqueta() if ev else 'Tubería nueva', n=n, len_dialogo_latera=len(dialogo.laterales), detalle=detalle),
            "ok" if ev is None or ev.todos_cumplen else "aviso",
        )
        self._poner_tuberias_en_cache(red, cambios)


    # --- redimensionar la terciaria -------------------------------------

    def activar_terciaria(self):
        self._señalar(
            "terciaria",
            "Redimensionar terciaria: clic en cualquier tramo del portalateral.",
            "circulo",
            QColor(138, 90, 18, 230),
        )


    def _resaltar_terciaria(self, x, y):
        """El camino de portalateral que se va a redimensionar."""
        f = self._tramo_bajo_cursor(x, y)
        red = self._red_en_cache()
        if f is None or red is None:
            return None
        ter, _error = ter_mod.extraer(red, str(f["id"]), padre=self._arbol_señalado(red),
                                      solo_camino=True)
        return self._geometria_de(ter.tramos) if ter is not None else None


    @paso_deshacible("Redimensionar la terciaria")
    def _al_señalar_terciaria(self, x, y):
        red = self._red_para_señalar()
        if red is None:
            return
        _f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        ter, error = ter_mod.extraer(red, tid)
        if ter is None:
            self.panel.mensaje(error, "aviso")
            return
        try:
            material = self.panel.config_portalateral().material
        except Exception:  # noqa: BLE001
            material = ""
        if any(t is not None for t in ter.actuales):
            material = ""          # manda el material que ya tiene
        dialogo = DialogoTerciaria(self.panel, ter, self.panel.catalogo_tuberias,
                                   red.parametros, material=material)
        if not dialogo.exec():
            return
        cambios = dialogo.cambios()
        n = res_mod.escribir_tuberias(self.capa_tramos, cambios)
        res = dialogo.resultado
        detalle = ""
        if res is not None and res.asignacion:
            detalle = (tr(" hf = {res_hf_total:.2f} m, Δp = {res_dh_total:.2f} m de {res_dh_admisible:.2f} m admisibles.").format(res_hf_total=res.hf_total, res_dh_total=res.dh_total, res_dh_admisible=res.dh_admisible))
        self.panel.mensaje(
            tr("Terciaria desde {ter_cabecera}: tubería nueva en {n} tramo(s).{detalle} Vuelva a calcular la red. Ctrl+Z lo deshace.").format(ter_cabecera=ter.cabecera, n=n, detalle=detalle),
            "ok" if res is None or res.ok else "aviso",
        )
        self._poner_tuberias_en_cache(red, cambios)


    # --- invertir ------------------------------------------------------

    def activar_invertir(self):
        self._señalar(
            "invertir",
            "Invertir sentido: clic en el tramo que está al revés.",
            "doble_triangulo",
            QColor(224, 138, 30, 230),
        )


    @paso_deshacible("Invertir el tramo")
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


    @paso_deshacible("Partir el tramo")
    def _al_señalar_partir(self, x, y):
        if not self._asegurar_capas():
            return
        f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        corte = topo_mod.corte_sugerido(
            self.capa_tramos, self.capa_nodos, f, (x, y), self._tolerancia_mapa()
        )
        # si el corte cae sobre un nodo suelto, se parte en ESE nodo: crear
        # otro encima lo dejaría igual de desconectado
        res = topo_mod.partir_tramo(
            self.capa_nodos, self.capa_tramos, tid, corte.punto,
            nodo_existente=corte.con if corte.razon == "nodo" else None,
        )
        if res.ok and corte.enganchado:
            res.mensajes.append(tr("Cortado {corte_explicacion}.").format(corte_explicacion=corte.explicacion()))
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


    @paso_deshacible("Unir los tramos")
    def _al_señalar_unir(self, x, y):
        red = self._construir_red_laxa()
        if red is None:
            return
        f = topo_mod.nodo_bajo(self.capa_nodos, (x, y), self._tolerancia_mapa())
        if f is None:
            self.panel.mensaje(
                tr("No hay ningún nodo bajo el clic. Acérquese un poco más."), "aviso"
            )
            return
        res = topo_mod.unir_en_nodo(
            self.capa_nodos, self.capa_tramos, red, str(f["id"])
        )
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        self._invalidar_red_señalada()
