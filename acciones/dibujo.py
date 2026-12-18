"""Herramientas de dibujo del mapa y su autoensamblado.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from ..core.registro import silenciado

from qgis.core import QgsProject

from ..compat import vivo
from ..core.red import TipoNodo
from ..gis import capas as capas_mod
from ..gis import constructor
from ..gis import resultados as res_mod
from ..gis import topologia as topo_mod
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


def resumen_portalateral(cfg, coords, vista=None) -> str:
    """«Portalateral 48.0 m · 6 salidas · 12 laterales · hidrante al centro».

    Con la `vista` previa (la planificación contra la subunidad) los números
    son los exactos. Sin ella, y con los laterales en automático, el número es
    el máximo: los que caen fuera de la subunidad los descarta el generador.
    """
    from ..core import geometria as geo

    largo = geo.longitud(list(coords)) if len(coords) > 1 else 0.0
    hidrante = {"final": tr("al final"), "centro": tr("al centro")}.get(
        getattr(cfg, "hidrante", "inicio"), tr("al inicio"))
    if vista is not None and (vista.laterales or vista.salidas):
        return tr("Portalateral {largo:.1f} m · {n} salidas · {cuantos} · hidrante {hidrante}").format(
            largo=largo, n=vista.salidas,
            cuantos=tr("{n} laterales").format(n=len(vista.laterales)), hidrante=hidrante)
    sep = getattr(cfg, "separacion_laterales", 0.0) or 1.0
    n = geo.n_puntos_espaciados(largo, sep)
    por_linea = max(1, int(getattr(cfg, "laterales_por_linea", 1) or 1))
    lados = getattr(cfg, "lados", "ambos")
    laterales = n * por_linea * (1 if lados in ("izq", "der") else 2)
    cuantos = (tr("hasta {n} laterales").format(n=laterales) if lados == "auto"
               else tr("{n} laterales").format(n=laterales))
    return tr("Portalateral {largo:.1f} m · {n} salidas · {cuantos} · hidrante {hidrante}").format(
        largo=largo, n=n, cuantos=cuantos, hidrante=hidrante)


def resumen_lateral(cfg, coords) -> str:
    """«Lateral 30.0 m · 60 emisores · 0.10 m3/h»."""
    from ..core import geometria as geo

    largo = geo.longitud(list(coords)) if len(coords) > 1 else 0.0
    n = geo.n_puntos_espaciados(largo, getattr(cfg, "separacion", 1.0) or 1.0)
    emisor = getattr(cfg, "emisor", None)
    q = n * emisor.q_nom_lh / 1000.0 if emisor is not None else 0.0
    return tr("Lateral {largo:.1f} m · {n} emisores · {q:.2f} m3/h").format(largo=largo, n=n, q=q)


def _tecla_h():
    """La tecla H (cambia el hidrante del portalateral), en Qt5 o Qt6."""
    from qgis.PyQt.QtCore import Qt

    return getattr(getattr(Qt, "Key", Qt), "Key_H")
from ..core.i18n import tr


class AccionesDibujo:


    # --- autoensamblado ------------------------------------------------

    def _capas_enganchables(self):
        """Las del plugin, que enganchan siempre: red, subunidades y fundos."""
        from ..gis import lotes as lotes_mod

        return [
            c
            for c in (self.capa_nodos, self.capa_tramos, self._buscar_capa_sectores(),
                      lotes_mod.buscar_lotes())
            if vivo(c)
        ]

    #: con «todas las capas visibles», como mucho estas (las de más arriba)
    MAX_CAPAS_VISIBLES = 12

    def _capas_visibles(self):
        """Las capas vectoriales encendidas en el mapa que no son del plugin."""
        try:
            raiz = QgsProject.instance().layerTreeRoot()
            capas = list(QgsProject.instance().mapLayers().values())
        except Exception:  # noqa: BLE001
            silenciado()
            return []
        propias = {id(c) for c in self._capas_enganchables()}
        salida = []
        for capa in capas:
            try:
                if id(capa) in propias or not hasattr(capa, "geometryType"):
                    continue
                if capa.name() in capas_mod.CAPAS_CATALOGO or capas_mod._es_vista_derivada(capa):
                    continue
                nodo = raiz.findLayer(capa.id()) if raiz is not None else None
                if nodo is not None and not nodo.isVisible():
                    continue
                if capa.geometryType() not in (capas_mod.GEOM_PUNTO, capas_mod.GEOM_LINEA,
                                               capas_mod.GEOM_POLIGONO):
                    continue
            except Exception:  # noqa: BLE001 - una capa rara no estorba
                silenciado()
                continue
            salida.append(capa)
        return salida[: self.MAX_CAPAS_VISIBLES]

    def _enganchar_a_todo(self) -> bool:
        """Todas las capas visibles: lo pide el panel, o la herramienta (fundo)."""
        if getattr(self.herramienta, "enganchar_todo", False):
            return True
        return bool(vivo(self.panel) and getattr(self.panel, "enganche_a_todas",
                                                  lambda: False)())

    def _capas_de_siembra(self):
        """Las líneas y las plantas del cultivo, si están en el proyecto y se piden.

        No entran con las de la red porque pueden ser decenas de miles de
        plantas: se leen, como la capa de referencia, solo alrededor de lo que
        se ve en el mapa.
        """
        if not vivo(self.panel) or not getattr(self.panel, "enganche_a_siembra", lambda: False)():
            return []
        nombres = (capas_mod.CAPA_LINEAS_SIEMBRA, capas_mod.CAPA_PLANTAS)
        try:
            capas = QgsProject.instance().mapLayers().values()
        except Exception:  # noqa: BLE001
            silenciado()
            return []
        return [c for c in capas if vivo(c) and c.name() in nombres]

    def _capas_extra_de_enganche(self):
        """Lo que se engancha leyendo solo la zona visible: siembra y referencia."""
        extras = list(self._capas_de_siembra())
        referencia = (self.panel.capa_referencia_sector()
                      if vivo(self.panel) and hasattr(self.panel, "capa_referencia_sector")
                      else None)
        if referencia is not None and referencia not in extras:
            extras.append(referencia)
        if self._enganchar_a_todo():
            extras += [c for c in self._capas_visibles() if c not in extras]
        return extras


    def _soltar(self):
        """Deja la barra sin ninguna herramienta marcada.

        Se llama cuando una herramienta no llega a activarse —faltan las capas,
        falta la curva de la bomba—: si no, el botón se quedaría hundido
        sugiriendo que el plugin está esperando un clic que nadie va a atender.

        También suelta la herramienta que hubiera de antes: al cancelar el
        diálogo del tanque con la bomba puesta, el botón se apagaba pero la
        bomba seguía en el mapa y el siguiente clic ponía una bomba.
        """
        if getattr(self, "herramienta", None) is not None and hasattr(self, "soltar_herramienta"):
            self.soltar_herramienta()   # vuelve aquí con la herramienta ya en None
            return
        self._clave_activa = None
        self._marcar_herramienta(None)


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
        try:
            herramienta.mostrar_atajos = bool(self.panel.atajos_junto_al_cursor())
        except (AttributeError, RuntimeError):
            pass
        salir = getattr(herramienta, "salir", None)
        if salir is not None:
            from qgis.PyQt.QtCore import QTimer

            # fuera del evento de teclado: soltar la herramienta dentro de él la
            # destruiría mientras todavía lo está atendiendo
            salir.connect(lambda: QTimer.singleShot(0, self.terminar_herramienta))
        self.canvas.setMapTool(herramienta)
        self._marcar_herramienta(self._clave_activa)
        # las capas que se leen solo alrededor de la vista (siembra, referencia)
        # hay que volver a leerlas al mover el mapa
        if not getattr(self, "_extension_conectada", False):
            try:
                self.canvas.extentsChanged.connect(self._al_mover_el_mapa)
                self._extension_conectada = True
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _al_mover_el_mapa(self, *_a):
        if self.herramienta is None or not vivo(self.panel):
            return
        if self._capas_extra_de_enganche():
            self._refrescar_enganche_local()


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
        """Relee la geometría de las capas para el enganche propio.

        La capa de referencia del panel (linderos, fundos, caminos) entra solo
        en lo que se ve del mapa, ampliado: puede ser un catastro entero.
        """
        capas = self._capas_enganchables()
        extras, extension, crs = [c for c in self._capas_extra_de_enganche()
                                  if c not in capas], None, None
        if extras:
            try:
                extension = self.canvas.extent()
                extension.scale(3.0)
                crs = self.canvas.mapSettings().destinationCrs()
            except (AttributeError, RuntimeError, TypeError):
                extension = crs = None
        try:
            self.enganche_local.centros = bool(self.panel.enganche_a_centros())
        except AttributeError:
            pass
        try:
            self.enganche_local.refrescar(capas, extras, extension, crs)
        except Exception as exc:  # noqa: BLE001 - nunca impide dibujar
            self.panel.mensaje(
                tr("No se pudo preparar el enganche del plugin ({type_exc___name}).").format(type_exc___name=type(exc).__name__),
                "aviso",
            )
        destino = herramienta if herramienta is not None else self.herramienta
        if destino is not None:
            destino.enganche_local = self.enganche_local
            if vivo(self.panel):
                destino.tolerancia_px = self.panel.tolerancia_enganche()
                if hasattr(destino, "seguir_borde") and hasattr(self.panel, "seguir_borde"):
                    destino.seguir_borde = self.panel.seguir_borde()


    def _activar_enganche(self):
        if not vivo(self.panel) or not self.panel.enganche_pedido():
            self.enganche.restaurar()
            return
        capas = self._capas_enganchables()
        if not capas:
            return
        # en el autoensamblado de QGIS (el de sus propias herramientas de
        # edición) entran también las capas del cultivo
        capas = capas + [c for c in self._capas_de_siembra() if c not in capas]
        todas = bool(self.panel.enganche_a_todas())
        if self._digitalizar_con_qgis():
            # con la digitalización de QGIS no hay enganche propio detrás: la capa
            # de referencia del panel entra en el de QGIS, y el fundo, que se
            # calca de lo que haya, engancha a todas las capas visibles
            referencia = (self.panel.capa_referencia_sector()
                          if hasattr(self.panel, "capa_referencia_sector") else None)
            if vivo(referencia) and referencia not in capas:
                capas.append(referencia)
            todas = todas or getattr(self, "_clave_activa", None) == "lote"
        tolerancia = self.panel.tolerancia_enganche()
        primera_vez = not self.enganche.activo
        avisos = self.enganche.activar(
            capas, tolerancia, todas_las_capas=todas,
            centros=self.panel.enganche_a_centros(),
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
        from ..gui.captura_qgis import CLASES as CAPTURAS_QGIS

        if isinstance(nueva, (HerramientaPolilinea, HerramientaPunto) + CAPTURAS_QGIS):
            return
        self.enganche.restaurar()
        self._clave_activa = None
        self._marcar_herramienta(None)


    def comprobar_enganche(self):
        """Activa el autoensamblado y dice cómo quedó. Para cuando no engancha."""
        if not self._asegurar_capas():
            return
        capas = self._capas_enganchables()
        if not capas:
            self.panel.mensaje(tr("No hay capas del plugin a las que engancharse."), "error")
            return
        avisos = self.enganche.activar(
            capas,
            self.panel.tolerancia_enganche(),
            todas_las_capas=self.panel.enganche_a_todas(),
        )
        self.panel.mensajes(avisos, "aviso")
        self.panel.mensaje(self.enganche.estado().replace("\n", "<br>"), "ok")
        self.panel.mensaje(
            tr("Lo de arriba es el autoensamblado del proyecto, el que ve el resto "
            "de QGIS. Las herramientas del plugin no dependen de él: enganchan "
            "con un índice propio sobre ")
            + ", ".join(c.name() for c in capas)
            + tr(", que se relee tras cada dibujo. Así que si esta lista sale "
            "apagada, el dibujo sigue enganchando igual."),
            "info",
        )
        if not self.panel.enganche_de_qgis():
            self.panel.mensaje(
                tr("El autoensamblado de QGIS no se consulta (casilla «Usar también "
                "el autoensamblado de QGIS», apagada desde la 0.8.2): al "
                "construir su índice, QGIS 4.0 cierra en seco si el proyecto "
                "guarda una capa que ya no existe."),
                "info",
            )
        self.panel.alternar_mensajes(True)


    def activar_lateral(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        if self._probar_qgis(tr("Lateral de riego"), self._tras_dibujar(self._crear_lateral),
                             resumen=self._resumen_lateral):
            return
        self.herramienta = HerramientaLateral(
            self.canvas, self.panel.config_lateral, self._tras_dibujar(self._crear_lateral)
        )
        self._usar_herramienta(self.herramienta)


    def _asegurar_campos_lateral(self) -> None:
        """`n_emis` y `f_salidas`, de la 0.29: sin ellos el lateral equivalente
        perdería su factor de Christiansen al guardarse."""
        pares = ((self.capa_nodos, "nodos", "n_emis"), (self.capa_tramos, "tramos", "f_salidas"))
        for capa, cuales, campo in pares:
            try:
                if capa.fields().indexOf(campo) < 0:
                    capas_mod.agregar_campos_faltantes(capa, cuales)
            except (AttributeError, RuntimeError):
                continue

    @paso_deshacible("Dibujar el lateral")
    def _crear_lateral(self, coords):
        self._asegurar_campos_lateral()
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
            tr("Lateral: {res_nodos_creados} nodos, {res_tramos_creados} tramos.").format(res_nodos_creados=res.nodos_creados, res_tramos_creados=res.tramos_creados), "ok"
        )


    def activar_portalateral(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        cambiar = getattr(self.panel, "siguiente_hidrante", None)
        if self._probar_qgis(tr("Portalateral"), self._tras_dibujar(self._crear_portalateral),
                             teclas={_tecla_h(): cambiar} if cambiar else None,
                             resumen=self._resumen_portalateral,
                             vista_previa=self._vista_portalateral):
            return
        self.herramienta = HerramientaPortalateral(
            self.canvas, self.panel.config_portalateral,
            self._tras_dibujar(self._crear_portalateral),
            al_cambiar_hidrante=getattr(self.panel, "siguiente_hidrante", None),
        )
        self._usar_herramienta(self.herramienta)


    @paso_deshacible("Dibujar el portalateral")
    def _crear_portalateral(self, coords):
        self._asegurar_campos_lateral()
        cfg = self._con_sector(self.panel.config_portalateral(), coords)
        # el hidrante va donde lo pida el panel: al inicio, al final o al centro
        # del trazo; si ahí ya hay red (un nodo o una tubería), cuelga de ella
        punto = gen_mod.punto_del_hidrante(coords, cfg) if coords else None
        cabecera, previos = self._cabecera_en_la_red(punto) if punto else (None, [])
        res = generar_portalateral(
            self.capa_nodos,
            self.capa_tramos,
            coords,
            cfg,
            self.panel.catalogo_tuberias,
            self.panel.leer_parametros(),
            muestreador_dem=self._muestreador(),
            nodo_cabecera=cabecera,
        )
        self.panel.mensajes(previos + res.mensajes, "info")
        if res.ids_tramos and self.panel.entrada_portalateral() == "prv":
            self._reductora_del_portalateral(res, cfg, cabecera)
        informes = [i for i in (res.informes or [res.informe_dimensionado])
                    if i is not None and getattr(i, "ok", False)]
        if informes:
            # sin traer el panel Resultados al frente: se está dibujando, y
            # taparía el panel Diseño a cada portalateral
            html = "".join(
                (f"<h4>Rama {k}</h4>" if len(informes) > 1 else "") + _tabla_telescopica(i)
                for k, i in enumerate(informes, start=1))
            self.panel.mostrar_resumen(html, traer=False)
            self.panel.mensaje(
                tr("El dimensionado del portalateral está en el panel Resultados, "
                "pestaña Resumen."),
                "info",
            )


    def _reductora_del_portalateral(self, res, cfg, cabecera) -> None:
        """La PRV a la entrada del portalateral recién dibujado (0.141.0)."""
        from ..core.red import TipoNodo
        from ..gis import prv_entrada

        hidrante = cabecera
        if not hidrante:
            nuevos = set(res.ids_nodos)
            hidrante = next((str(f["id"]) for f in self.capa_nodos.getFeatures()
                             if str(f["id"]) in nuevos
                             and str(f["tipo"]) == TipoNodo.HIDRANTE.value), None)
        if not hidrante:
            self.panel.mensaje(tr("No encontré el hidrante del portalateral: no se puso la "
                                  "reductora."), "aviso")
            return
        asegurar = getattr(self, "_asegurar_campos_valvula", None)
        if asegurar is not None and not asegurar():
            return
        sector = getattr(cfg, "subunidad", "") or getattr(getattr(cfg, "sector", None),
                                                          "nombre", "") or ""
        centro = getattr(cfg, "hidrante", "inicio") == gen_mod.HIDRANTE_CENTRO \
            and len(res.informes or []) > 1
        try:
            red, _avisos = constructor.construir_red(
                self.capa_nodos, self.capa_tramos, self.panel.catalogo_emisores,
                self.panel.leer_parametros(), catalogo_tuberias=self.panel.catalogo_tuberias)
        except Exception as exc:  # noqa: BLE001 - el portalateral ya está dibujado
            self.panel.mensaje(tr("No se pudo leer la red para la reductora ({exc}).").format(
                exc=exc), "aviso")
            return
        r = prv_entrada.poner(self.capa_nodos, self.capa_tramos, red, hidrante,
                              list(res.ids_tramos), sector, centro)
        self.panel.mensajes(r.mensajes, "aviso")
        if r.valvula:
            self.panel.mensaje(
                tr("Reductora {v} a la entrada de {s}, con consigna {c:.2f} m (la presión que "
                   "necesita la entrada de la subunidad).").format(
                    v=r.valvula, s=sector or hidrante, c=r.consigna), "ok")

    def _cabecera_en_la_red(self, punto):
        """(id del nodo, mensajes) donde arranca el portalateral, si toca la red.

        Si el primer clic cayó sobre un nodo, el portalateral cuelga de él; si
        cayó a media tubería (por ejemplo, enganchado al centro de un tramo),
        la tubería se parte allí. Lejos de la red devuelve None y el
        portalateral lleva su propio hidrante de cabecera, como siempre.
        """
        try:
            tol = max(0.01, self._tolerancia_mapa(3.0))
        except Exception:  # noqa: BLE001
            tol = 0.05
        r = topo_mod.nodo_para_conectar(
            self.capa_nodos, self.capa_tramos, (punto[0], punto[1]), tol
        )
        if not r.ok or not r.ids:
            return None, list(r.mensajes)
        return r.ids[0], list(r.mensajes)


    def activar_tuberia(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        if self._probar_qgis(tr("Tubería de conducción"), self._tras_dibujar(self._crear_tuberia)):
            return
        self.herramienta = HerramientaTuberia(
            self.canvas, self.panel.config_tuberia, self._tras_dibujar(self._crear_tuberia)
        )
        self._usar_herramienta(self.herramienta)

    #: las herramientas que se rehacen al marcar o desmarcar la casilla; el tanque
    #: y la válvula piden antes sus datos en una ventana: cambian la próxima vez
    _REHACER_AL_CAMBIAR = {
        "tuberia": "activar_tuberia", "lateral": "activar_lateral",
        "portalateral": "activar_portalateral", "bomba": "activar_bomba",
        "emisor": "activar_emisor", "fuente": "activar_fuente",
        "sector": "activar_sector", "lote": "activar_lote",
    }

    def _cambio_digitalizacion(self, *_a):
        """Marcar o desmarcar la casilla con una herramienta en uso la cambia ya."""
        metodo = self._REHACER_AL_CAMBIAR.get(getattr(self, "_clave_activa", None))
        if metodo and self.herramienta is not None:
            getattr(self, metodo)()

    def _probar_qgis(self, ayuda, al_capturar, tipo="linea", capa=None, max_puntos=0,
                     teclas=None, resumen=None, vista_previa=None) -> bool:
        """Si el panel lo pide, activa la herramienta de QGIS y devuelve True.

        False si no se pidió o si QGIS no la pudo crear: entonces la acción
        sigue con su herramienta propia.
        """
        if not self._digitalizar_con_qgis():
            return False
        herramienta = self._captura_qgis(ayuda, al_capturar, tipo=tipo, capa=capa,
                                         max_puntos=max_puntos, teclas=teclas, resumen=resumen,
                                         vista_previa=vista_previa)
        if herramienta is None:
            return False
        self.herramienta = herramienta
        self._usar_herramienta(herramienta)
        return True

    def _recordar_guardar(self, herramienta=None) -> None:
        """Al soltar una herramienta de QGIS, si quedaron capas con cambios sin
        guardar, lo dice en la barra de mensajes con un botón para guardarlas.

        Con la digitalización de QGIS las capas quedan en edición: si QGIS se
        cerrara sin guardar, se perdería lo dibujado desde la última vez.
        """
        from ..gui.captura_qgis import CLASES as CAPTURAS_QGIS

        if herramienta is not None and not isinstance(herramienta, CAPTURAS_QGIS):
            return
        try:
            capas = [c for c in self._capas_enganchables()
                     if c.isEditable() and c.isModified()]
        except (AttributeError, RuntimeError):
            return
        if not capas:
            return
        try:
            from qgis.core import Qgis
            from qgis.PyQt.QtWidgets import QPushButton

            barra = self.iface.messageBar()
            aviso = barra.createMessage(
                "AGROFT Riego",
                tr("Hay cambios sin guardar en {capas}.").format(
                    capas=", ".join(c.name() for c in capas)))
            boton = QPushButton(tr("Guardar ahora"))
            boton.clicked.connect(lambda: self._guardar_ediciones(capas, barra, aviso))
            aviso.layout().addWidget(boton)
            barra.pushWidget(aviso, Qgis.MessageLevel.Warning, 20)
        except Exception:  # noqa: BLE001 - un aviso que no sale no impide nada
            self.panel.mensaje(
                tr("Hay cambios sin guardar en las capas de la red: guárdelos con "
                   "«Guardar ediciones» de QGIS."), "aviso")

    def _guardar_ediciones(self, capas, barra=None, aviso=None) -> None:
        """Guarda las capas y deja la edición abierta, como el botón de QGIS."""
        fallos = []
        for capa in capas:
            if not vivo(capa) or not capa.isEditable():
                continue
            if not capa.commitChanges(False):
                fallos.append(f"{capa.name()}: {'; '.join(capa.commitErrors()[:2])}")
        if barra is not None and aviso is not None:
            try:
                barra.popWidget(aviso)
            except (RuntimeError, TypeError):
                pass
        if fallos:
            self.panel.mensajes([tr("No se pudo guardar ") + f for f in fallos], "error")
        else:
            self.panel.mensaje(tr("Cambios guardados."), "ok")
            self.recargar_sectores(avisar=False)

    def _resumen_portalateral(self, coords) -> str:
        """Lo que se lee al dibujar el portalateral con QGIS: largo, salidas,
        laterales e hidrante, como con la herramienta del plugin. Con la vista
        previa ya calculada para estos mismos vértices, los números son los
        exactos: los laterales que caben en la subunidad."""
        vista = None
        guardada = getattr(self, "_ultima_vista", None)
        if guardada is not None and guardada[0] == tuple(map(tuple, coords)):
            vista = guardada[1]
        return resumen_portalateral(self.panel.config_portalateral(), coords, vista)

    def _vista_portalateral(self, coords):
        """La vista previa del portalateral: (laterales, hidrante) en el CRS del
        lienzo, sacados de la misma planificación que usa el generador."""
        from dataclasses import replace

        from ..gui.generadores import vista_portalateral

        if len(coords) < 2:
            self._ultima_vista = None
            return [], None
        red = [self._del_lienzo(x, y) for x, y in coords]
        cfg = self.panel.config_portalateral()
        clave = (self.panel.sector_elegido(), tuple(round(v, 1) for v in red[0]))
        cache = getattr(self, "_sector_vista", None)
        if cache is None or cache[0] != clave:
            try:
                poligono, retiro = self._sector_para(red, avisar=False)
            except Exception:  # noqa: BLE001 - la vista previa nunca tumba el dibujo
                poligono, retiro = None, 0.0
            cache = (clave, poligono, retiro)
            self._sector_vista = cache
        _clave, poligono, retiro = cache
        if poligono is not None:
            extra = {"retiro_borde": retiro} if retiro > 0 and cfg.retiro_borde <= 0 else {}
            cfg = replace(cfg, sector=poligono, **extra)
        else:
            cfg = replace(cfg, sector=None)
        vista = vista_portalateral(red, cfg)
        self._ultima_vista = (tuple(map(tuple, coords)), vista)
        laterales = self._al_lienzo([list(seg) for seg in vista.laterales])
        hidrante = None
        if vista.hidrante is not None:
            hidrante = self._al_lienzo([[vista.hidrante]])[0][0]
        return laterales, hidrante

    def _resumen_lateral(self, coords) -> str:
        return resumen_lateral(self.panel.config_lateral(), coords)

    def _digitalizar_con_qgis(self) -> bool:
        """¿Pidió el panel dibujar con la digitalización de QGIS?"""
        try:
            return bool(self.panel.digitalizacion_qgis())
        except (AttributeError, RuntimeError):
            return False

    def _captura_qgis(self, ayuda, al_capturar, tipo="linea", capa=None, max_puntos=0,
                      teclas=None, resumen=None, vista_previa=None):
        """La herramienta de captura de QGIS, o None si no se puede.

        Las líneas se digitalizan sobre red_tramos y los puntos sobre
        red_nodos, salvo que se diga otra `capa` (las subunidades y los
        fundos). QGIS solo digitaliza sobre una capa en edición: se pone en
        edición, como pasa de todos modos al escribir el dibujo. Si algo
        falla, se vuelve a la herramienta propia y se dice por qué.
        """
        from ..gui import captura_qgis as cq

        if capa is None:
            capa = self.capa_nodos if tipo == cq.PUNTO else self.capa_tramos
        try:
            if not capa.isEditable():
                capa.startEditing()
            dock = self.iface.cadDockWidget()
            if tipo == cq.PUNTO:
                herramienta = cq.CapturaPuntoQgis(self.canvas, dock, capa, ayuda, teclas=teclas)
            else:
                clase = cq.CapturaPoligonoQgis if tipo == cq.POLIGONO else cq.CapturaLineaQgis
                herramienta = clase(self.canvas, dock, capa, ayuda, max_puntos=max_puntos,
                                    teclas=teclas, resumen=resumen, vista_previa=vista_previa)
        except Exception as exc:  # noqa: BLE001 - la propia siempre funciona
            self.panel.mensaje(
                tr("No se pudo usar la digitalización de QGIS ({exc}); se dibuja con la "
                   "herramienta del plugin.").format(exc=exc), "aviso")
            return None
        if tipo == cq.PUNTO:
            herramienta.colocado.connect(al_capturar)
        else:
            herramienta.capturada.connect(al_capturar)
        try:
            self.iface.setActiveLayer(capa)
        except (AttributeError, RuntimeError):
            pass
        if not getattr(self, "_aviso_cad_dado", False):
            self.panel.mensaje(
                tr("Dibujando con la digitalización de QGIS: use el panel de digitalización "
                   "avanzada (distancia d, ángulo a, X/Y), el trazado (T) y el autoensamblado "
                   "del proyecto. Clic derecho termina el trazo."), "info")
            self._aviso_cad_dado = True
        return herramienta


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
        if self._probar_qgis(tr("Emisor"), self._tras_dibujar(self._colocar_emisor), tipo="punto"):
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
        self.panel.mensaje(tr("Emisor {f_id} colocado.").format(f_id=f['id']), "ok")


    def activar_fuente(self):
        if not self._asegurar_capas():
            self._soltar()
            return
        if self._probar_qgis(tr("Reservorio"), self._tras_dibujar(self._colocar_fuente), tipo="punto"):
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
            self.panel.mensaje(tr("Tanque: ") + "; ".join(problemas) + ".", "aviso")
        if self._probar_qgis(tr("Tanque"), self._tras_dibujar(self._colocar_tanque), tipo="punto"):
            return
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
            tr("Tanque {f_id}: fondo en {cota:.2f} m.s.n.m., agua a {cota_t_nivel_inici:.2f} m.s.n.m., {t_volumen_util_m3:.1f} m³ útiles. En el cálculo estacionario se comporta como una carga fija en su nivel inicial, que es lo que hace EPANET en un solo periodo.").format(f_id=f['id'], cota=cota, cota_t_nivel_inici=cota + t.nivel_inicial, t_volumen_util_m3=t.volumen_util_m3()),
            "ok",
        )


    def _asegurar_campos_tanque(self) -> bool:
        campos = ("niv_ini", "niv_min", "niv_max", "diam_tq", "vol_min")
        faltan = [c for c in campos if self.capa_nodos.fields().indexOf(c) < 0]
        if not faltan:
            return True
        self.panel.mensaje(
            tr("La capa de nodos de este proyecto es anterior al tanque y le faltan los campos {join_faltan}. Vuelva a crear las capas del proyecto o añádalos a mano.").format(join_faltan=', '.join(faltan)),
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
        if self._probar_qgis(tr("Válvula"), self._tras_dibujar(self._dibujar_valvula), max_puntos=2):
            return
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
            tr("La capa de tramos de este proyecto es anterior a la válvula y le faltan los campos {join_faltan}. Vuelva a crear las capas del proyecto o añádalos a mano.").format(join_faltan=', '.join(faltan)),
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
            tr("Reservorio {f_id} colocado con el espejo de agua en {cota:.2f} m.s.n.m. Si el nivel real es otro, edite «carga_fija»: esa cota es la que empuja toda la red.").format(f_id=f['id'], cota=cota),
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
        if self._probar_qgis(tr("Bomba"), self._tras_dibujar(self._crear_bomba), max_puntos=2):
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
                tr("No se pudieron añadir a «{capa_nodos_name}» los campos {join_siguen}: el cálculo funciona igual, pero no habrá mapa del estado de los emisores.").format(capa_nodos_name=self.capa_nodos.name(), join_siguen=', '.join(siguen)),
                "aviso",
            )
            return
        self.panel.mensaje(
            tr("Se añadieron a «{capa_nodos_name}» los campos {join_faltan}: desde la 0.22 cada emisor guarda qué parte de su caudal nominal entrega y si trabaja dentro de su banda de presión.").format(capa_nodos_name=self.capa_nodos.name(), join_faltan=', '.join(faltan)),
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
                tr("No se pudieron añadir a «{capa_tramos_name}» los campos {join_siguen}: el cálculo funciona igual, pero la pestaña Resultados no podrá separar la pérdida por fricción de la de accesorios.").format(capa_tramos_name=self.capa_tramos.name(), join_siguen=', '.join(siguen)),
                "aviso",
            )
            return
        self.panel.mensaje(
            tr("Se añadieron a «{capa_tramos_name}» los campos {join_faltan}: desde la 0.9.0 la pérdida de carga se guarda separada en fricción y accesorios.").format(capa_tramos_name=self.capa_tramos.name(), join_faltan=', '.join(faltan)),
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
                tr("A la capa «{capa_tramos_name}» le faltan los campos {join_siguen} y no se pudieron añadir. Cree las capas de nuevo con «Crear capas del proyecto…» o añádalos a mano.").format(capa_tramos_name=self.capa_tramos.name(), join_siguen=', '.join(siguen)),
                "error",
            )
            return False
        self.panel.mensaje(
            tr("Se añadieron a «{capa_tramos_name}» los campos de la bomba ({join_faltan}): el proyecto se hizo con una versión anterior.").format(capa_tramos_name=self.capa_tramos.name(), join_faltan=', '.join(faltan)),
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
