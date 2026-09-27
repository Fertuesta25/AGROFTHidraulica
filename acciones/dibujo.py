"""Herramientas de dibujo del mapa y su autoensamblado.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from ..compat import vivo
from ..core.red import TipoNodo
from ..gis import capas as capas_mod
from ..gis import constructor
from ..gis import resultados as res_mod
from ..gis.deshacer import escritura
from ..gui import generadores as gen_mod
from ..gui.dialogo_elementos import DialogoTanque, DialogoValvula
from ..gui.generadores import (
    generar_bomba,
    generar_lateral,
    generar_portalateral,
    generar_tuberia,
)
from ..gui.herramientas import (
    HerramientaBomba,
    HerramientaEmisor,
    HerramientaFuente,
    HerramientaLateral,
    HerramientaPolilinea,
    HerramientaPortalateral,
    HerramientaPunto,
    HerramientaTanque,
    HerramientaTuberia,
    HerramientaValvula,
)
from .comun import _tabla_telescopica, paso_deshacible


class AccionesDibujo:


    # --- autoensamblado ------------------------------------------------

    def _capas_enganchables(self):
        return [
            c
            for c in (self.capa_nodos, self.capa_tramos, self._buscar_capa_sectores())
            if vivo(c)
        ]


    def _soltar(self):
        """Deja la barra sin ninguna herramienta marcada.

        Se llama cuando una herramienta no llega a activarse —faltan las capas,
        falta la curva de la bomba—: si no, el botón se quedaría hundido
        sugiriendo que el plugin está esperando un clic que nadie va a atender.
        """
        self._clave_activa = None
        if self.barra is not None:
            self.barra.marcar(None)


    def _usar_herramienta(self, herramienta):
        """Activa la herramienta y, con ella, el autoensamblado.

        Se enciende el del proyecto —para que también enganchen las herramientas
        de digitalización de QGIS— y se le da a la herramienta el enganche propio
        del plugin, que funciona pase lo que pase con la configuración.
        """
        self._avisar_crs()
        self._avisar_escala()
        self._activar_enganche()
        self._refrescar_enganche_local(herramienta)
        self.canvas.setMapTool(herramienta)
        if self.barra is not None:
            self.barra.marcar(self._clave_activa)


    def _tras_dibujar(self, funcion):
        """Envuelve el callback de una herramienta para releer el enganche.

        Sin esto, el segundo lateral no se engancharía al nodo que acaba de
        crear el primero: el índice del plugin seguiría siendo el de antes.
        """

        funcion = self._en_crs_red(funcion)

        def envoltura(*args):
            try:
                return funcion(*args)
            finally:
                self._refrescar_enganche_local()

        return envoltura


    def _refrescar_enganche_local(self, herramienta=None):
        """Relee la geometría de las capas para el enganche propio."""
        capas = self._capas_enganchables()
        try:
            self.enganche_local.refrescar(capas)
        except Exception as exc:  # noqa: BLE001 - nunca impide dibujar
            self.panel.mensaje(
                f"No se pudo preparar el enganche del plugin ({type(exc).__name__}).",
                "aviso",
            )
        destino = herramienta if herramienta is not None else self.herramienta
        if destino is not None:
            destino.enganche_local = self.enganche_local
            if vivo(self.panel):
                destino.tolerancia_px = self.panel.tolerancia_enganche()


    def _activar_enganche(self):
        if not vivo(self.panel) or not self.panel.enganche_pedido():
            self.enganche.restaurar()
            return
        capas = self._capas_enganchables()
        if not capas:
            return
        tolerancia = self.panel.tolerancia_enganche()
        primera_vez = not self.enganche.activo
        avisos = self.enganche.activar(
            capas, tolerancia, todas_las_capas=self.panel.enganche_a_todas()
        )
        if avisos:
            self.panel.mensajes(avisos)
            return
        if primera_vez and not self._enganche_avisado:
            self.panel.mensaje(self.enganche.descripcion(capas, tolerancia))
            self._enganche_avisado = True


    def _al_cambiar_herramienta(self, nueva=None, _vieja=None):
        """Devuelve el autoensamblado del proyecto al salir de una herramienta nuestra.

        Se compara por clase y no por identidad: la señal entrega el puntero de
        C++ y no siempre vuelve envuelto en el mismo objeto de Python.
        """
        if isinstance(nueva, (HerramientaPolilinea, HerramientaPunto)):
            return
        self.enganche.restaurar()
        self._clave_activa = None
        if self.barra is not None:
            self.barra.marcar(None)


    def comprobar_enganche(self):
        """Activa el autoensamblado y dice cómo quedó. Para cuando no engancha."""
        if not self._asegurar_capas():
            return
        capas = self._capas_enganchables()
        if not capas:
            self.panel.mensaje("No hay capas del plugin a las que engancharse.", "error")
            return
        avisos = self.enganche.activar(
            capas,
            self.panel.tolerancia_enganche(),
            todas_las_capas=self.panel.enganche_a_todas(),
        )
        self.panel.mensajes(avisos, "aviso")
        self.panel.mensaje(self.enganche.estado().replace("\n", "<br>"), "ok")
        self.panel.mensaje(
            "Lo de arriba es el autoensamblado del proyecto, el que ve el resto "
            "de QGIS. Las herramientas del plugin no dependen de él: enganchan "
            "con un índice propio sobre "
            + ", ".join(c.name() for c in capas)
            + ", que se relee tras cada dibujo. Así que si esta lista sale "
            "apagada, el dibujo sigue enganchando igual.",
            "info",
        )
        if not self.panel.enganche_de_qgis():
            self.panel.mensaje(
                "El autoensamblado de QGIS no se consulta (casilla «Usar también "
                "el autoensamblado de QGIS», apagada desde la 0.8.2): al "
                "construir su índice, QGIS 4.0 cierra en seco si el proyecto "
                "guarda una capa que ya no existe.",
                "info",
            )
        self.panel.alternar_mensajes(True)


    def activar_lateral(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaLateral(
            self.canvas, self.panel.config_lateral, self._tras_dibujar(self._crear_lateral)
        )
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Dibujar el lateral")
    def _crear_lateral(self, coords):
        cfg = self._con_sector(self.panel.config_lateral(), coords)
        res = generar_lateral(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            cfg,
            self.panel.catalogo_tuberias,
            self.panel.leer_parametros(),
            muestreador_dem=self._muestreador(),
        )
        self.panel.mensajes(res.mensajes, "info")
        self.panel.mensaje(
            f"Lateral: {res.nodos_creados} nodos, {res.tramos_creados} tramos.", "ok"
        )


    def activar_portalateral(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaPortalateral(
            self.canvas, self.panel.config_portalateral,
            self._tras_dibujar(self._crear_portalateral),
        )
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Dibujar el portalateral")
    def _crear_portalateral(self, coords):
        cfg = self._con_sector(self.panel.config_portalateral(), coords)
        res = generar_portalateral(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            cfg,
            self.panel.catalogo_tuberias,
            self.panel.leer_parametros(),
            muestreador_dem=self._muestreador(),
        )
        self.panel.mensajes(res.mensajes, "info")
        informe = res.informe_dimensionado
        if informe is not None and getattr(informe, "ok", False):
            self.panel.mostrar_resumen(_tabla_telescopica(informe))


    def activar_tuberia(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaTuberia(
            self.canvas, self.panel.config_tuberia, self._tras_dibujar(self._crear_tuberia)
        )
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Dibujar la tubería")
    def _crear_tuberia(self, coords):
        res = generar_tuberia(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            self.panel.config_tuberia(),
            muestreador_dem=self._muestreador(),
        )
        self.panel.mensajes(res.mensajes, "ok" if res.tramos_creados else "error")


    def activar_emisor(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaEmisor(self.canvas, self._tras_dibujar(self._colocar_emisor))
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Colocar el emisor")
    def _colocar_emisor(self, x, y):
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        emisor = self.panel.cmb_emisor.currentData()
        capa = self.capa_nodos
        f = QgsFeature(capa.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        f["id"] = constructor.siguiente_id_disponible(capa, "E")
        f["tipo"] = TipoNodo.EMISOR.value
        f["emisor"] = emisor.nombre
        f["q_nom_lh"] = emisor.q_nom_lh
        f["p_req"] = emisor.p_nom_mca
        m = self._muestreador()
        f["cota"] = round(m.cota(QgsPointXY(x, y)) or 0.0, 3) if m else 0.0
        escritura(capa).addFeatures([f])
        capa.triggerRepaint()
        self.panel.mensaje(f"Emisor {f['id']} colocado.", "ok")


    def activar_fuente(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        self.herramienta = HerramientaFuente(self.canvas, self._tras_dibujar(self._colocar_fuente))
        self._usar_herramienta(self.herramienta)


    # --- tanque y válvula ---------------------------------------------

    def activar_tanque(self):
        """Pide los niveles una vez y deja el ratón colocando tanques."""
        if not self._asegurar_capas():
            self._soltar()
            return
        if not self._asegurar_campos_tanque():
            self._soltar()
            return
        dialogo = DialogoTanque(self.panel, self._tanque_por_defecto)
        if not dialogo.exec():
            self._soltar()
            return
        self._tanque_por_defecto = dialogo.tanque()
        self._nombre_tanque = dialogo.nombre()
        problemas = self._tanque_por_defecto.problemas()
        if problemas:
            self.panel.mensaje("Tanque: " + "; ".join(problemas) + ".", "aviso")
        self.herramienta = HerramientaTanque(
            self.canvas, self._tras_dibujar(self._colocar_tanque)
        )
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Colocar el tanque")
    def _colocar_tanque(self, x, y):
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        capa = self.capa_nodos
        m = self._muestreador()
        cota = round(m.cota(QgsPointXY(x, y)) or 0.0, 3) if m else 0.0
        t = self._tanque_por_defecto
        f = QgsFeature(capa.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        f["id"] = constructor.siguiente_id_disponible(capa, "TQ")
        f["tipo"] = TipoNodo.TANQUE.value
        # la cota del nodo es la del FONDO del tanque, y los niveles se miden
        # desde ahí: es el convenio de EPANET y el que espera el .INP
        f["cota"] = cota
        f["niv_ini"] = round(t.nivel_inicial, 3)
        f["niv_min"] = round(t.nivel_min, 3)
        f["niv_max"] = round(t.nivel_max, 3)
        f["diam_tq"] = round(t.diametro, 3)
        f["vol_min"] = round(t.volumen_min, 3)
        f["etiqueta"] = self._nombre_tanque or "tanque"
        escritura(capa).addFeatures([f])
        capa.triggerRepaint()
        self.panel.mensaje(
            f"Tanque {f['id']}: fondo en {cota:.2f} m.s.n.m., agua a "
            f"{cota + t.nivel_inicial:.2f} m.s.n.m., {t.volumen_util_m3():.1f} m³ "
            "útiles. En el cálculo estacionario se comporta como una carga fija en "
            "su nivel inicial, que es lo que hace EPANET en un solo periodo.",
            "ok",
        )


    def _asegurar_campos_tanque(self) -> bool:
        campos = ("niv_ini", "niv_min", "niv_max", "diam_tq", "vol_min")
        faltan = [c for c in campos if self.capa_nodos.fields().indexOf(c) < 0]
        if not faltan:
            return True
        self.panel.mensaje(
            "La capa de nodos de este proyecto es anterior al tanque y le faltan "
            f"los campos {', '.join(faltan)}. Vuelva a crear las capas del proyecto "
            "o añádalos a mano.",
            "error",
        )
        return False


    def activar_valvula(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        if not self._asegurar_campos_valvula():
            self._soltar()
            return
        cfg = self._config_valvula
        dialogo = DialogoValvula(
            self.panel,
            tipo=cfg.tipo_valvula,
            consigna=cfg.consigna,
            diametro_mm=cfg.diametro_mm,
        )
        if not dialogo.exec():
            self._soltar()
            return
        self._config_valvula = gen_mod.ConfigValvula(
            tipo_valvula=dialogo.tipo(),
            consigna=dialogo.consigna(),
            diametro_mm=dialogo.diametro_mm(),
            k_local=dialogo.k_local(),
            curva=dialogo.curva(),
            nombre=dialogo.nombre(),
            subunidad=self.panel.subunidad() if hasattr(self.panel, "subunidad") else "",
        )
        self.herramienta = HerramientaValvula(
            self.canvas,
            lambda: self._config_valvula,
            self._tras_dibujar(self._dibujar_valvula),
        )
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Colocar la válvula")
    def _dibujar_valvula(self, coords):
        res = gen_mod.generar_valvula(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            self._config_valvula,
            self._muestreador(),
            self._tolerancia_mapa(),
        )
        self.panel.mensajes(res.mensajes, "ok" if res.tramos_creados else "error")


    def _asegurar_campos_valvula(self) -> bool:
        campos = ("valvula", "consigna", "diam_val", "curva_val")
        faltan = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
        if not faltan:
            return True
        self.panel.mensaje(
            "La capa de tramos de este proyecto es anterior a la válvula y le "
            f"faltan los campos {', '.join(faltan)}. Vuelva a crear las capas del "
            "proyecto o añádalos a mano.",
            "error",
        )
        return False


    @paso_deshacible("Colocar la fuente")
    def _colocar_fuente(self, x, y):
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        capa = self.capa_nodos
        m = self._muestreador()
        cota = round(m.cota(QgsPointXY(x, y)) or 0.0, 3) if m else 0.0
        f = QgsFeature(capa.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        f["id"] = constructor.siguiente_id_disponible(capa, "R")
        f["tipo"] = TipoNodo.RESERVORIO.value
        f["cota"] = cota
        f["carga_fija"] = cota
        f["etiqueta"] = "reservorio"
        escritura(capa).addFeatures([f])
        capa.triggerRepaint()
        self.panel.mensaje(
            f"Reservorio {f['id']} colocado con el espejo de agua en "
            f"{cota:.2f} m.s.n.m. Si el nivel real es otro, edite «carga_fija»: "
            "esa cota es la que empuja toda la red.",
            "ok",
        )


    def activar_bomba(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        curva = self.panel.curva_bomba()
        problemas = curva.problemas()
        if problemas:
            self.panel.mensaje(problemas[0], "error")
            self._soltar()
            return
        if not self._asegurar_campos_bomba():
            self._soltar()
            return
        self.herramienta = HerramientaBomba(
            self.canvas, self.panel.config_bomba, self._tras_dibujar(self._crear_bomba)
        )
        self._usar_herramienta(self.herramienta)


    def _asegurar_campos_emisores(self) -> None:
        """Añade `q_pct` y `estado_em` a un `red_nodos` anterior a la 0.22.

        Como el desglose: sin ellos el cálculo funciona igual y solo falta la
        capa «Estado de los emisores», así que se intenta, se avisa una vez y
        se sigue.
        """
        campos = ("q_pct", "estado_em")
        try:
            faltan = [c for c in campos if self.capa_nodos.fields().indexOf(c) < 0]
            if not faltan:
                return
            capas_mod.agregar_campos_faltantes(self.capa_nodos, "nodos")
            siguen = [c for c in campos if self.capa_nodos.fields().indexOf(c) < 0]
        except (AttributeError, RuntimeError):
            return
        if siguen:
            self.panel.mensaje(
                f"No se pudieron añadir a «{self.capa_nodos.name()}» los campos "
                f"{', '.join(siguen)}: el cálculo funciona igual, pero no habrá mapa "
                "del estado de los emisores.",
                "aviso",
            )
            return
        self.panel.mensaje(
            f"Se añadieron a «{self.capa_nodos.name()}» los campos {', '.join(faltan)}: "
            "desde la 0.22 cada emisor guarda qué parte de su caudal nominal entrega "
            "y si trabaja dentro de su banda de presión.",
            "aviso",
        )

    def _asegurar_campos_desglose(self) -> None:
        """Añade `hf_c_m` y `hf_l_m` a un `red_tramos` anterior a la 0.9.0.

        No es obligatorio: `volcar_resultados` salta los campos que no existen,
        así que sin ellos el cálculo funciona igual y solo falta el desglose. Por
        eso aquí no se devuelve nada ni se bloquea nada; se intenta y, si no se
        puede, se dice una vez y se sigue.
        """
        campos = ("hf_c_m", "hf_l_m")
        try:
            faltan = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
            if not faltan:
                return
            capas_mod.agregar_campos_faltantes(self.capa_tramos, "tramos")
            siguen = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
        except (AttributeError, RuntimeError):
            return          # no es una capa que se pueda migrar; el cálculo sigue
        if siguen:
            self.panel.mensaje(
                f"No se pudieron añadir a «{self.capa_tramos.name()}» los campos "
                f"{', '.join(siguen)}: el cálculo funciona igual, pero la pestaña "
                "Resultados no podrá separar la pérdida por fricción de la de "
                "accesorios.",
                "aviso",
            )
            return
        self.panel.mensaje(
            f"Se añadieron a «{self.capa_tramos.name()}» los campos "
            f"{', '.join(faltan)}: desde la 0.9.0 la pérdida de carga se guarda "
            "separada en fricción y accesorios.",
            "aviso",
        )


    def _asegurar_campos_bomba(self) -> bool:
        """Añade a `red_tramos` los campos de la bomba si el proyecto es anterior.

        Sin ellos la curva se escribiría en el vacío: `add_tramo` solo rellena
        los campos que la capa tiene, así que la bomba quedaría dibujada pero
        sin curva y el cálculo la ignoraría.
        """
        campos = ("curva", "vel_bomba", "efic_bomba")
        faltan = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
        if not faltan:
            return True
        capas_mod.agregar_campos_faltantes(self.capa_tramos, "tramos")
        siguen = [c for c in campos if self.capa_tramos.fields().indexOf(c) < 0]
        if siguen:
            self.panel.mensaje(
                f"A la capa «{self.capa_tramos.name()}» le faltan los campos "
                f"{', '.join(siguen)} y no se pudieron añadir. Cree las capas de "
                "nuevo con «Crear capas del proyecto…» o añádalos a mano.",
                "error",
            )
            return False
        self.panel.mensaje(
            f"Se añadieron a «{self.capa_tramos.name()}» los campos de la bomba "
            f"({', '.join(faltan)}): el proyecto se hizo con una versión anterior.",
            "aviso",
        )
        return True


    @paso_deshacible("Colocar la bomba")
    def _crear_bomba(self, coords):
        res = generar_bomba(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            self.panel.config_bomba(),
            muestreador_dem=self._muestreador(),
        )
        self.panel.mensajes(res.mensajes, "ok" if res.tramos_creados else "error")
        if res.tramos_creados:
            res_mod.estilo_diametros(self.capa_tramos)
