"""Edición de lo dibujado: emisores de un sector, longitud, repetir, borrar, invertir, partir y unir.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from qgis.core import QgsPointXY
from qgis.PyQt.QtGui import QColor

from ..compat import vivo
from ..core.red import TipoNodo
from ..gis import edicion as edicion_mod
from ..gis import sectores as sectores_mod
from ..gis import topologia as topo_mod
from ..gui.dialogos import (
    DialogoEmisores,
    DialogoLongitud,
    DialogoRepetir,
)
from ..gui.generadores import (
    generar_lateral,
)
from .comun import _confirmar, paso_deshacible


class AccionesEdicion:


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


    @paso_deshacible("Cambiar los emisores del sector")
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


    @paso_deshacible("Unir los tramos")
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
