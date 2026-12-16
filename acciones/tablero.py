"""El panel Diseño: qué herramienta enseña y cómo va el proyecto.

Sin herramienta activa, el panel enseña una lista del estado del proyecto
(capas, MDE, subunidades, red, verificación, cálculo, ADT, presiones) y un botón
con el paso que sigue. La lista se arma aquí porque es el plugin quien sabe
qué se ha hecho; el panel solo la pinta.

Se refresca al terminar cada acción de la barra, al soltar una herramienta,
al cambiar las capas del proyecto y al terminar un cálculo en segundo plano.
"""

from __future__ import annotations

from datetime import datetime

from ..core.registro import silenciado

from ..core.i18n import tr
from ..compat import vivo
from ..gis import capas as capas_mod


def _cuando(momento, corto: bool = False) -> str:
    """«a las 08:16» si es de hoy; «el 10/12 a las 08:16» si se repuso de otro día."""
    try:
        if momento.date() == datetime.now().date():
            return (tr("las {hora}") if corto else tr("a las {hora}")).format(
                hora=f"{momento:%H:%M}")
        return (tr("el {dia} a las {hora}") if not corto else tr("el {dia}")).format(
            dia=f"{momento:%d/%m}", hora=f"{momento:%H:%M}")
    except (AttributeError, TypeError, ValueError):
        return ""


class AccionesTablero:
    """Mixin del plugin. Usa `self.panel`, las capas y lo que se ha calculado."""

    # ------------------------------------------------------------------
    # herramienta activa
    # ------------------------------------------------------------------

    def _marcar_herramienta(self, clave):
        """La barra y el panel Diseño siguen a la herramienta activa."""
        if self.barra is not None:
            self.barra.marcar(clave)
        if vivo(self.panel):
            try:
                self.panel.mostrar_herramienta(clave)
            except RuntimeError:
                return
            if clave is None:
                self.refrescar_estado()

    def terminar_herramienta(self):
        """El botón «Terminar» del panel: como elegir la mano de QGIS."""
        self.soltar_herramienta()
        try:
            accion = self.iface.actionPan()
            if accion is not None:
                accion.trigger()
        except (AttributeError, RuntimeError):
            pass

    def abrir_parametros(self):
        if vivo(self.panel):
            self.panel.abrir_parametros()

    # ------------------------------------------------------------------
    # estado del proyecto
    # ------------------------------------------------------------------

    def _anotar_calculo(self, etiqueta: str):
        self._calculo_hecho = (datetime.now(), etiqueta)

    def _anotar_verificacion(self, problemas: int):
        self._verificacion = (datetime.now(), int(problemas))
        self._guardar_estado_del_proyecto()

    def _anotar_presiones(self, malas: int):
        self._presiones_revisadas = (datetime.now(), int(malas))
        self._guardar_estado_del_proyecto()

    def _guardar_estado_del_proyecto(self):
        """Lo revisado queda junto al GeoPackage, para la próxima sesión (0.121.1)."""
        guardar = getattr(self, "_guardar_extras", None)
        if guardar is not None:
            try:
                guardar()
            except Exception:  # noqa: BLE001  guardar es un extra
                silenciado()

    def _olvidar_resultados(self):
        """Proyecto cerrado: lo calculado era del anterior."""
        self.red = self.res_solver = self.res_adt = None
        self._calculo_hecho = None
        self._verificacion = None
        self._presiones_revisadas = None
        self._redes_turnos = []
        self._adt_turnos = []
        self._turno_diseno = None
        self._bombas_sugeridas = []
        self.capa_nodos = self.capa_tramos = self.capa_sectores = None
        self._comparacion = None
        self.plan_turnos = None
        self.resultados_turnos = []
        self._etiqueta_motor = ""
        self.res_agronomia = None
        # lo que termine en segundo plano después de esto era del anterior
        self._generacion_proyecto = getattr(self, "_generacion_proyecto", 0) + 1
        self._punto_bomba = None
        self._ventosas = None
        self._transitorio = None
        self._transitorios = {}
        self._programa_guardado = None
        self._memoria_guardada = None
        self._memoria_avisada = None
        self._calculado_a = None
        self._transitorio_info = None
        self._variador = None
        self._escenario_variador = None
        self._clases = None
        self._subunidades = None
        self._economia = None
        self._lavado = None
        self._reguladoras = None
        self._npsh = None
        self._linea_succion = None
        self._ids_red = (set(), set())
        dock = self._dock_resultados() if hasattr(self, "_dock_resultados") else None
        if dock is not None:
            dock.limpiar()

    def estado_del_proyecto(self):
        """(filas, siguiente) para `panel.mostrar_estado`.

        Cada fila es (nivel, título, detalle, acción): la acción es la clave de
        la barra que hace ese paso, y el panel la pone como enlace en el título.
        """
        filas = []
        siguiente = None

        def fila(nivel, titulo, detalle="", accion=None, opciones=()):
            filas.append((nivel, titulo, detalle, accion, tuple(opciones)))

        def pendiente(clave, boton, explicacion, alternativa=None):
            nonlocal siguiente
            if siguiente is None:
                siguiente = (clave, boton, explicacion, alternativa)

        nodos, tramos = self.capa_nodos, self.capa_tramos
        if not (vivo(nodos) and vivo(tramos)):
            try:
                nodos, tramos = capas_mod.buscar_capas()
            except Exception:  # noqa: BLE001  el estado nunca puede fallar
                nodos = tramos = None
        hay_capas = bool(nodos) and bool(tramos)
        if hay_capas:
            fila("ok", "Capas del proyecto", _nombre_fuente(nodos))
        else:
            fila("pendiente", "Capas del proyecto", "todavía no hay capas de la red",
                 "crear_capas")
            pendiente("crear_capas", "Crear capas del proyecto…",
                      "Cree el GeoPackage con los nodos, los tramos y las subunidades.")

        dem = self.panel.dem_seleccionado() if vivo(self.panel) else None
        if dem is not None:
            fila("ok", "Modelo de elevación", dem.name())
        else:
            fila("pendiente", "Modelo de elevación",
                 "elíjalo abajo: sin él las cotas quedan en 0")

        try:
            from ..gis import lotes as lotes_mod

            n_pred = _contar(lotes_mod.buscar_lotes())
        except Exception:  # noqa: BLE001  el estado nunca puede fallar
            n_pred = 0
        if n_pred:
            fila("ok", (tr("{n} fundos") if n_pred != 1 else tr("{n} fundo")).format(n=n_pred),
                 "", "lote")
        else:
            fila("pendiente", "Fundo", "opcional: la base para dividir en subunidades", "lote")

        sectores = self._buscar_capa_sectores() if hay_capas else None
        n_sec = _contar(sectores)
        if n_sec:
            fila("ok", (tr("{n} subunidades de riego") if n_sec != 1
                        else tr("{n} subunidad de riego")).format(n=n_sec), "",
                 "revisar_predios")
        else:
            # tres formas de tenerlas: partir el fundo, dibujarlas o traerlas
            # de otra capa (el plano del topógrafo, un shapefile)
            opciones = ([("dividir el fundo", "sectorizar")] if n_pred else []) + [
                ("dibujar", "sector"), ("copiar de otra capa", "copiar_sectores")]
            fila("pendiente", "Subunidades de riego", "ninguna",
                 "sectorizar" if n_pred else "sector", opciones)
            if hay_capas:
                copiar = ("copiar_sectores", "Copiar subunidades de otra capa…")
                if n_pred:
                    pendiente("sectorizar", "Dividir el fundo en subunidades",
                              "Parta el fundo en subunidades con una línea de referencia, "
                              "o tráigalas de otra capa si ya las tiene dibujadas.", copiar)
                else:
                    pendiente("sector", "Dibujar subunidad de riego",
                              "Dibuje el lindero de la subunidad (o antes el fundo): "
                              "recorta los laterales. Si ya las tiene en otra capa, "
                              "tráigalas.", copiar)

        n_nodos, n_tramos = _contar(nodos), _contar(tramos)
        if n_tramos:
            fila("ok", "Red dibujada", tr("{nodos} nodos, {tramos} tramos").format(
                nodos=_miles(n_nodos), tramos=_miles(n_tramos)))
        else:
            fila("pendiente", "Red dibujada", "sin tramos", "portalateral")
            if hay_capas:
                pendiente("portalateral", "Dibujar portalateral",
                          "Dibuje el portalateral: coloca los laterales y sus emisores.")

        verif = getattr(self, "_verificacion", None)
        if verif is None:
            fila("pendiente", "Verificación", "sin verificar", "verificar")
            if n_tramos:
                pendiente("verificar", "Verificar red",
                          "Revise la red antes de calcular: cada problema se localiza en el mapa.")
        elif verif[1]:
            fila("aviso", (tr("Verificada con {n} avisos") if verif[1] != 1
                           else tr("Verificada con {n} aviso")).format(n=verif[1]),
                 _cuando(verif[0]), "verificar")
        else:
            fila("ok", "Verificada sin problemas", _cuando(verif[0]), "verificar")

        calculo = getattr(self, "_calculo_hecho", None)
        if calculo is None:
            fila("pendiente", "Cálculo hidráulico", "sin calcular", "calcular_epanet")
            if n_tramos:
                pendiente("calcular_epanet", "Calcular con EPANET",
                          "Calcule la red: presiones, caudales y el estado de cada emisor.")
        else:
            fila("ok", "Calculada", f"{_cuando(calculo[0])} · {calculo[1]}", "calcular_epanet")

        if self.res_adt is not None:
            detalle = ""
            try:
                detalle = tr("{adt:.1f} m con {q:.1f} L/s").format(
                    adt=self.res_adt.adt, q=self.res_adt.caudal_m3s * 1000)
            except (AttributeError, TypeError):
                pass
            fila("ok", "ADT y bomba", detalle, "adt")
        else:
            fila("pendiente", "ADT y bomba", "pendiente", "adt")
            if calculo is not None:
                pendiente("adt", "Calcular ADT",
                          "Calcule la ADT del turno más exigente y elija la bomba.")

        pres = getattr(self, "_presiones_revisadas", None)
        if pres is None:
            fila("pendiente", "Presión nominal y golpe de ariete", "pendiente", "presiones")
            if calculo is not None:
                pendiente("presiones", "Presión nominal y golpe de ariete…",
                          "Compare cada tubería con su clase y estime el golpe de ariete.")
        elif pres[1]:
            fila("aviso", "Presión nominal y golpe de ariete",
                 (tr("{n} tuberías pasan su clase") if pres[1] != 1
                  else tr("{n} tubería pasan su clase")).format(n=pres[1]), "presiones")
        else:
            fila("ok", "Presión nominal y golpe de ariete", "todas en su clase", "presiones")

        plan = getattr(self, "plan_turnos", None)
        if plan is not None and getattr(plan, "turnos", None):
            fila("ok", "Turnos de riego",
                 tr("{n} turno(s) de {que}").format(n=len(plan.turnos), que=tr(plan.palabra()))
                 if hasattr(plan, "palabra")
                 else tr("{n} turno(s)").format(n=len(plan.turnos)), "turnos")
            programa = getattr(self, "_programa_guardado", None)
            fila("ok" if programa else "pendiente", "Programa de riego",
                 tr("guardado {cuando}").format(cuando=_cuando(programa)) if programa
                 else "para el operador",
                 "programa_riego")
        elif getattr(self, "_turnos_guardados", None):
            g = self._turnos_guardados
            n = len(set((g.get("asignacion") or {}).values()) - {0})
            fila("ok", "Turnos de riego",
                 tr("{n} turno(s) guardados en el proyecto: se rehacen al calcular").format(n=n),
                 "turnos")
        else:
            fila("pendiente", "Turnos de riego",
                 "reparta las subunidades", "turnos")
            if calculo is not None and n_sec > 1:
                pendiente("turnos", "Turnos de riego…",
                          "Reparta las subunidades en turnos que quepan en el caudal y la "
                          "jornada; la red se calcula turno por turno.")
        memoria = getattr(self, "_memoria_guardada", None)
        vieja = bool(getattr(self, "memoria_desactualizada", lambda: False)())
        if vieja:
            fila("pendiente", "Metrado y memoria",
                 tr("la memoria guardada {cuando} es de antes del último cálculo").format(
                     cuando=_cuando(memoria)),
                 "actualizar_memoria")
            pendiente("actualizar_memoria", "Actualizar la memoria",
                      "Se volvió a calcular después de guardar la memoria: reescríbala "
                      "con los resultados nuevos.")
        else:
            fila("ok" if memoria else "pendiente", "Metrado y memoria",
                 tr("memoria {cuando}").format(cuando=_cuando(memoria)) if memoria
                 else "al final", "memoria")

        if siguiente is None and calculo is not None:
            siguiente = ("memoria", "Memoria de cálculo…",
                         "Todo revisado: saque la memoria de cálculo y el metrado.")
        return filas, siguiente

    def refrescar_estado(self):
        if not vivo(self.panel) or getattr(self, "_descargado", False):
            return
        try:
            filas, siguiente = self.estado_del_proyecto()
            self.panel.mostrar_estado(filas, siguiente)
            secciones = (self._resumen_agronomia()
                         if hasattr(self, "_resumen_agronomia") else None)
            self.panel.mostrar_agronomia(getattr(self, "res_agronomia", None), secciones)
        except RuntimeError:
            pass


def _contar(capa) -> int:
    if not vivo(capa) or capa is None:
        return 0
    try:
        n = capa.featureCount()
    except (AttributeError, RuntimeError):
        return 0
    return int(n) if isinstance(n, int) and n > 0 else 0


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _nombre_fuente(capa) -> str:
    try:
        ruta = capa.source().split("|")[0]
    except (AttributeError, RuntimeError):
        return ""
    import os

    return os.path.basename(ruta)
