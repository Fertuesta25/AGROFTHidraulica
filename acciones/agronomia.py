"""Diseño agronómico y ficha técnica de la bomba.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from qgis.core import QgsProject

from ..compat import vivo
from ..core import agronomia as agro_mod
from ..core import npsh as npsh_mod
from ..gis import almacen as almacen_mod
from ..gui.dialogo_agronomia import DialogoAgronomia
from ..gui.dialogo_bomba import DialogoBomba


class AccionesAgronomia:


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
            datos=self._datos_agronomia,
            clima=self._clima_agronomia,
        )
        aceptado = bool(dialogo.exec())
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
