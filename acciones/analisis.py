"""Verificar, perfil, predimensionar, turnos, cálculo, resultados, etiquetas, ADT e INP.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

import functools
from dataclasses import replace

from qgis.core import QgsPointXY
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QFileDialog

from ..compat import vivo
from ..core import adt as adt_mod
from ..core import bomba as bomba_mod
from ..core import comparar as comparar_mod
from ..core import epanet as epanet_mod
from ..core import inp as inp_mod
from ..core import perfil as perfil_mod
from ..core import revision as revision_mod
from ..core import solver as solver_mod
from ..core import turnos as turnos_mod
from ..core.dimensionado import dimensionar_red_por_velocidad
from ..gis import almacen as almacen_mod
from ..gis import constructor
from ..gis import grupo_resultados as grupo_mod
from ..gis import resultados as res_mod
from ..gis import tareas as tareas_mod
from ..gis import turnos as turnos_gis
from ..gui import perfil as gui_perfil
from ..gui.dialogo_etiquetas import DialogoEtiquetas
from ..gui.dialogo_turnos import DialogoTurnos
from ..gui.dialogos import (
    DialogoRevision,
)
from .comun import paso_deshacible


class AccionesAnalisis:


    # ------------------------------------------------------------------
    # verificar y perfil
    # ------------------------------------------------------------------

    def verificar_red(self):
        """Lista los problemas de la red y deja saltar de uno a otro."""
        if not self._asegurar_capas():
            return
        red, avisos = constructor.construir_red(
            self.capa_nodos,
            self.capa_tramos,
            self.panel.catalogo_emisores,
            self.panel.leer_parametros(),
        )
        self.panel.mensajes(avisos)
        con_resultados = self._traer_resultados(red)
        with self._espera("Revisando la red…"):
            problemas = revision_mod.revisar(
                red,
                posiciones=self._posiciones_nodos(),
                longitudes=self._longitudes_dibujadas(),
                tolerancia=max(0.01, self._tolerancia_mapa(1.0)),
            )
        self._avisar_escala()
        if not con_resultados:
            self.panel.mensaje(
                "La revisión del gradiente hidráulico necesita un cálculo: sin "
                "caudal no hay gradiente. Calcule y vuelva a verificar.",
                "info",
            )
        resumen = revision_mod.resumen(problemas)
        self.panel.mensaje(resumen, "ok" if not problemas else "aviso")
        if not problemas:
            return
        DialogoRevision(self.panel, problemas, resumen, self._ir_al_problema).exec()


    def _traer_resultados(self, red) -> int:
        """Copia al modelo nuevo los resultados del último cálculo. Cuántos.

        Solo para los tramos que siguen siendo el mismo: mismo id y mismo
        diámetro. Si el usuario cambió una tubería y no ha vuelto a calcular,
        ese tramo se queda sin resultados y no se le revisa el gradiente, que es
        mejor que revisarlo con números de antes y darle un veredicto sobre un
        diseño que ya no existe.
        """
        anterior = getattr(self, "red", None)
        if anterior is None:
            return 0
        traidos = 0
        for tid, t in red.tramos.items():
            viejo = anterior.tramos.get(tid)
            if viejo is None or viejo.grad_hidraulico is None:
                continue
            di_nuevo = t.tuberia.di_mm if t.tuberia else None
            di_viejo = viejo.tuberia.di_mm if viejo.tuberia else None
            if di_nuevo != di_viejo:
                continue
            t.caudal_m3s, t.velocidad = viejo.caudal_m3s, viejo.velocidad
            t.hf, t.hf_continua, t.hf_local_m = viejo.hf, viejo.hf_continua, viejo.hf_local_m
            t.grad_hidraulico = viejo.grad_hidraulico
            traidos += 1
        return traidos


    def _avisar_gradiente(self, red):
        """Tras calcular, avisa de las tuberías que pierden demasiado por metro."""
        for problema in revision_mod.gradientes(red):
            self.panel.mensaje(f"{problema.titulo}. {problema.detalle}", "aviso")


    def _avisar_valvulas(self, red):
        """Lo que el solver interno no sabe de las válvulas que hay dibujadas."""
        for problema in revision_mod.valvulas(red):
            self.panel.mensaje(
                f"{problema.titulo}. {problema.detalle}",
                "error" if problema.bloquea else "aviso",
            )


    def _posiciones_nodos(self):
        salida = {}
        for f in self.capa_nodos.getFeatures():
            g = f.geometry()
            if f["id"] and g is not None and not g.isEmpty():
                p = g.asPoint()
                salida[str(f["id"])] = (p.x(), p.y())
        return salida


    def _longitudes_dibujadas(self):
        salida = {}
        for f in self.capa_tramos.getFeatures():
            if not f["id"]:
                continue
            g = f.geometry()
            if g is not None and not g.isEmpty():
                salida[str(f["id"])] = g.length()
        return salida


    def _ir_al_problema(self, problema):
        """Selecciona los elementos del problema y acerca el mapa a ellos."""
        capas = ((self.capa_nodos, problema.nodos), (self.capa_tramos, problema.tramos))
        caja = None
        for capa, ids in capas:
            if not vivo(capa):
                continue
            objetivo = set(ids)
            fids = [f.id() for f in capa.getFeatures() if str(f["id"]) in objetivo]
            capa.selectByIds(fids)
            if not fids:
                continue
            propia = capa.boundingBoxOfSelected()
            caja = propia if caja is None else caja.combineExtentWith(propia) or caja
        if caja is not None and not caja.isEmpty():
            caja.grow(max(caja.width(), caja.height(), 10.0) * 0.25)
            self.canvas.setExtent(caja)
            self.canvas.refresh()


    def activar_perfil(self):
        self._señalar(
            "perfil",
            "Perfil longitudinal: clic en el tramo hasta donde quiere ver el perfil.",
            "triangulo",
            QColor(30, 111, 217, 230),
        )


    def _al_señalar_perfil(self, x, y):
        red = self._construir_red_laxa()
        if red is None:
            return
        _f, tid = self._tramo_en(x, y)
        if tid is None:
            return
        # La red se acaba de reconstruir desde las capas, y eso lee el modelo
        # pero no los resultados: sin esto el perfil sale siempre sin línea
        # piezométrica, aunque se venga de calcular.
        res_mod.leer_resultados(self.capa_nodos, self.capa_tramos, red)
        ruta = perfil_mod.ruta_desde_fuente(red, tid)
        terreno = None
        if ruta is not None:
            terreno = self._terreno_de(red, ruta[0], ruta[1])
        p = perfil_mod.perfil_hasta(red, tid, terreno)
        if p.vacio:
            self.panel.mensajes(p.avisos, "error")
            return
        gui_perfil.DialogoPerfil(self.panel, p).exec()


    def _terreno_de(self, red, orden, inicio):
        """Perfil fino del MDE a lo largo de la ruta, si hay MDE cargado."""
        muestreador = self._muestreador()
        if muestreador is None:
            return None
        geometrias = {}
        objetivo = set(orden)
        for f in self.capa_tramos.getFeatures():
            tid = str(f["id"])
            if tid not in objetivo:
                continue
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            partes = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
            if partes and partes[0]:
                geometrias[tid] = [(pt.x(), pt.y()) for pt in partes[0]]
        traza = perfil_mod.coordenadas_ruta(red, orden, inicio, geometrias)
        if len(traza) < 2:
            return None
        try:
            return muestreador.perfil([QgsPointXY(*p) for p in traza], paso=5.0)
        except Exception:  # noqa: BLE001 - el perfil sin terreno sigue sirviendo
            return None


    @paso_deshacible("Predimensionar los diámetros")
    def predimensionar(self):
        red = self._construir_red_laxa()
        if red is None:
            return
        with self._espera(f"Dimensionando {len(red.tramos)} tramos…"):
            avisos = dimensionar_red_por_velocidad(red, self.panel.catalogo_tuberias)
            res_mod.volcar_resultados(self.capa_nodos, self.capa_tramos, red)
        self.panel.mensajes(avisos)
        self.panel.mensaje("Predimensionamiento por velocidad aplicado.", "ok")
        self.panel.mostrar_resumen(res_mod.resumen_html(red))


    # ------------------------------------------------------------------
    # turnos de riego
    # ------------------------------------------------------------------

    @paso_deshacible("Asignar los turnos")
    def abrir_turnos(self):
        """Reparte los sectores en turnos y, si se pide, calcula cada uno."""
        red = self._construir_red()
        if red is None:
            return
        capa = self._buscar_capa_sectores()
        if capa is None:
            self.panel.mensaje(
                "No hay capa de sectores. Dibuje los sectores de riego antes de "
                "repartir turnos: un turno es un grupo de sectores.",
                "error",
            )
            return

        with self._espera("Repartiendo los emisores entre los sectores…"):
            sectores, mapa, fuera = turnos_gis.leer_sectores(
                capa, red, self._crs_red(), tiempo_h=self._tiempo_de_riego()
            )
        if not sectores:
            self.panel.mensaje("La capa de sectores está vacía.", "error")
            return

        dialogo = DialogoTurnos(
            self.panel,
            sectores,
            caudal_max=self._caudal_disponible(red),
            jornada=self._jornada(),
            tiempo_cambio=self._tiempo_de_cambio(),
            emisores_sin_sector=fuera,
        )
        if not dialogo.exec():
            return
        plan = dialogo.plan
        if plan is None:
            return
        self.plan_turnos = plan

        cuantos, msgs = turnos_gis.escribir_turnos(capa, dialogo.asignacion())
        self.panel.mensajes(msgs, "ok" if cuantos else "aviso")
        if dialogo.pintar_por_turno():
            if turnos_gis.estilo_turnos(capa, len(plan.turnos)):
                self.panel.mensaje(
                    f"Capa de sectores pintada por turno ({len(plan.turnos)}).", "ok"
                )

        self.panel.mensajes(plan.mensajes)
        if plan.alertas:
            self.panel.mensajes(plan.alertas, "aviso")

        resultados = []
        if dialogo.calcular_por_turno():
            resultados = self._calcular_por_turno(red, plan, mapa)
        self.resultados_turnos = resultados
        self.panel.mostrar_resumen(turnos_mod.informe_html(plan, resultados))


    def _calcular_por_turno(self, red, plan, mapa):
        """Un cálculo por turno con la red recortada a los sectores que riegan."""
        exclusivos = turnos_mod.nodos_exclusivos(red, mapa)
        resultados = []
        redes = []
        for turno in plan.turnos:
            recorte = turnos_mod.podar(red, turno.sectores, exclusivos)
            with self._espera(
                f"Calculando el turno {turno.numero} de {len(plan.turnos)} "
                f"({len(recorte.nodos)} nodos)…"
            ):
                res = self._resolver_recorte(recorte, turno.numero)
            if res is None:
                continue
            resultados.append(res)
            redes.append((turno.numero, recorte))

        if not redes:
            self.panel.mensaje(
                "Ningún turno se pudo calcular. Revise la red con «Verificar red».",
                "error",
            )
            return resultados

        with self._espera("Preparando las capas de cada turno…"):
            creadas, msgs = grupo_mod.publicar_turnos(
                self.capa_nodos, self.capa_tramos, redes
            )
        self.panel.mensajes(msgs, "ok" if creadas else "aviso")

        con_presion = [r for r in resultados if r.presion_min is not None]
        if con_presion:
            peor = min(con_presion, key=lambda r: r.presion_min)
            self.panel.mensaje(
                f"Turno más desfavorable: T{peor.numero}, presión mínima "
                f"{peor.presion_min:.2f} m en {peor.nodo_critico}.",
                "ok" if peor.presion_min > 0 else "aviso",
            )
        return resultados


    def _resolver_recorte(self, recorte, numero: int):
        """Resuelve la red de un turno. Interno si es ramificada, si no EPANET.

        Se elige por turno y no de una vez: recortar puede dejar ramificada una
        red que entera tenía mallas, y entonces el solver interno vale y se
        ahorra arrancar EPANET.
        """
        errores = recorte.validar()
        if errores:
            self.panel.mensajes(
                [f"Turno {numero}: {e}" for e in errores[:3]], "error"
            )
            return None
        if recorte.es_ramificada():
            try:
                res = solver_mod.resolver(recorte)
            except solver_mod.RedNoRamificada as exc:
                self.panel.mensaje(f"Turno {numero}: {exc}", "error")
                return None
            motor = "interno"
        else:
            simulacion = epanet_mod.simular(recorte)
            if not simulacion.ok:
                self.panel.mensajes(
                    [f"Turno {numero}: {m}" for m in simulacion.mensajes], "error"
                )
                return None
            res = solver_mod.calcular_metricas(recorte)
            motor = simulacion.motor
        velocidades = [
            t.velocidad for t in recorte.tramos.values() if t.velocidad is not None
        ]
        return turnos_mod.ResultadoTurno(
            numero=numero,
            presion_min=res.presion_min,
            nodo_critico=res.nodo_critico,
            velocidad_max=max(velocidades) if velocidades else None,
            convergio=getattr(res, "convergio", True),
            motor=motor,
        )


    def _tiempo_de_riego(self) -> float:
        """Horas de riego por aplicación, del diseño agronómico si lo hubo."""
        res = self.res_agronomia
        if res is not None and getattr(res, "tiempo_riego", 0) > 0:
            return float(res.tiempo_riego)
        return 2.0


    def _tiempo_de_cambio(self) -> float:
        """En riego localizado no hay cambio de postura; en aspersión, sí."""
        res = self.res_agronomia
        if res is not None and not res.sistema.es_localizado:
            return 0.5
        return 0.0


    def _jornada(self) -> float:
        parametros = self.panel.leer_parametros()
        horas = getattr(parametros, "horas_riego_dia", 0.0)
        return float(horas) if horas and horas > 0 else 20.0


    def _caudal_disponible(self, red) -> float:
        """Sugerencia de caudal para el diálogo, en L/s.

        Si hay una bomba con curva de rendimiento, su punto de mejor eficiencia,
        que es donde conviene hacerla trabajar; si no, cero, que en el diálogo
        significa «sin límite». No se inventa un valor a partir del caudal de la
        red: eso daría un turno único y escondería la pregunta que el diálogo
        está haciendo.
        """
        for tramo in red.bombas():
            curva = tramo.bomba
            if curva is None:
                continue
            try:
                punto = curva.bep(tramo.velocidad_bomba or 1.0)
            except (AttributeError, TypeError, ValueError):
                punto = None
            if punto and punto[0] > 0:
                return float(punto[0]) * 1000.0
        return 0.0


    def correr_analisis(self, motor: str):
        self._guardar_ediciones_pendientes("antes de calcular")
        red = self._construir_red()
        if red is None:
            return
        self.red = red

        n = len(red.nodos)
        if motor == "interno":
            if not red.es_ramificada():
                self.panel.mensaje(
                    "La red tiene mallas: el solver interno no la resuelve. "
                    "Use el botón de EPANET.",
                    "error",
                )
                return
            try:
                with self._espera(f"Calculando {n} nodos con el solver interno…"):
                    self.res_solver = solver_mod.resolver(red)
            except solver_mod.RedNoRamificada as exc:
                self.panel.mensaje(str(exc), "error")
                return
            self.panel.mensajes(self.res_solver.mensajes)
            self.panel.mensaje(
                f"Solver interno: {self.res_solver.iteraciones} iteraciones, "
                f"presión mínima {self.res_solver.presion_min:.2f} m en "
                f"{self.res_solver.nodo_critico}.",
                "ok" if self.res_solver.convergio else "aviso",
            )
            self._avisar_divergencia(self.res_solver)
        else:
            info = epanet_mod.detectar_motor()
            if red.modelo_demanda_efectivo() == "PDA" and info.clase == "cli":
                self.panel.mensaje(
                    "El modelo PDA necesita EPANET 2.2 o posterior. Si su ejecutable "
                    "es anterior, ignorará la opción y calculará por demanda (DDA).",
                    "aviso",
                )
            if self._tarea_calculo is not None:
                self.panel.mensaje(
                    "Ya hay un cálculo con EPANET en curso: espere a que termine "
                    "(se ve en la barra de tareas de QGIS, abajo a la derecha).",
                    "aviso",
                )
                return
            aviso = f"Calculando {n} nodos con EPANET ({info.clase})…"
            if info.clase == "wntr":
                aviso += (
                    " La primera vez puede tardar bastante: wntr arrastra pandas y "
                    "scipy."
                )
            terminar = functools.partial(self._al_terminar_epanet, red)
            descripcion = f"AGROFT Hidráulica: EPANET, {n} nodos"
            if tareas_mod.hay_gestor():
                self.panel.mensaje(
                    aviso + " Corre en segundo plano: puede seguir usando QGIS.", "info"
                )
                self._tarea_calculo = tareas_mod.lanzar(
                    descripcion, functools.partial(epanet_mod.simular, red), terminar
                )
            else:
                with self._espera(aviso):
                    tareas_mod.lanzar(
                        descripcion, functools.partial(epanet_mod.simular, red), terminar
                    )
            return

        self._cerrar_analisis(red, "solver interno")


    def _al_terminar_epanet(self, red, resultado, error=None):
        """Lo que sigue al cálculo con EPANET, ya en el hilo de la interfaz."""
        self._tarea_calculo = None
        if self._descargado or not vivo(self.panel):
            return
        if error is not None:
            self.panel.mensaje(f"El cálculo con EPANET se interrumpió: {error}", "error")
            return
        if red is not self.red:
            # mientras corría se lanzó otro análisis: este ya no es el vigente
            return
        self.panel.mensajes(resultado.mensajes)
        if not resultado.ok:
            self.panel.mensaje(
                f"EPANET ({resultado.motor}) no completó la simulación.", "error"
            )
            return
        # las mismas métricas que el solver interno, para que los dos
        # informes sean comparables
        self.res_solver = solver_mod.calcular_metricas(red)
        self.panel.mensajes(self.res_solver.mensajes)
        self._avisar_divergencia(self.res_solver)
        version = epanet_mod.version_del_motor(resultado.motor)
        self.panel.mensaje(
            f"Simulación con {resultado.motor}"
            + (f" (EPANET {version})" if version else "")
            + f": presión mínima {self.res_solver.presion_min:.2f} m en "
            f"{self.res_solver.nodo_critico}.",
            "ok",
        )
        if red.modelo_demanda_efectivo() == "PDA":
            self._avisar_sesgo_pda(red, version)
        etiqueta = f"EPANET · {resultado.motor} · {red.modelo_demanda_efectivo()}"
        if version:
            etiqueta = (
                f"EPANET {version} · {resultado.motor} · "
                f"{red.modelo_demanda_efectivo()}"
            )
        self._cerrar_analisis(red, etiqueta)


    # ------------------------------------------------------------------
    # DDA contra PDA
    # ------------------------------------------------------------------

    def comparar_modelos(self):
        """La red en DDA y en PDA, con lo que deja de entregar por sector."""
        info = epanet_mod.detectar_motor()
        if not info.disponible:
            self.panel.mensaje(
                "Comparar DDA y PDA necesita EPANET: el solver interno ya calcula "
                "siempre dependiente de la presión. " + info.detalle,
                "error",
            )
            return
        if self._tarea_calculo is not None:
            self.panel.mensaje(
                "Ya hay un cálculo con EPANET en curso: espere a que termine.", "aviso"
            )
            return
        self._guardar_ediciones_pendientes("antes de comparar")
        red = self._construir_red()
        if red is None:
            return
        _tramos, sector_nodo = self._sectores_de_capas()
        trabajo = functools.partial(
            comparar_mod.comparar, red, epanet_mod.simular, sector_nodo
        )
        aviso = f"Calculando {len(red.nodos)} nodos dos veces, en DDA y en PDA…"
        descripcion = "AGROFT Hidráulica: DDA contra PDA"
        if tareas_mod.hay_gestor():
            self.panel.mensaje(aviso + " Corre en segundo plano.", "info")
            self._tarea_calculo = tareas_mod.lanzar(
                descripcion, trabajo, self._al_terminar_comparacion
            )
        else:
            with self._espera(aviso):
                tareas_mod.lanzar(descripcion, trabajo, self._al_terminar_comparacion)

    def _al_terminar_comparacion(self, resultado, error=None):
        self._tarea_calculo = None
        if self._descargado or not vivo(self.panel):
            return
        if error is not None:
            self.panel.mensaje(f"La comparación se interrumpió: {error}", "error")
            return
        if not resultado.ok:
            self.panel.mensajes(resultado.mensajes, "error")
            return
        self._comparacion = resultado
        self.panel.mostrar_resumen(
            "<h3>DDA contra PDA</h3>" + comparar_mod.tabla_html(resultado)
        )
        self.panel.mensajes(resultado.mensajes, "ok" if resultado.holgada else "aviso")

    def _cerrar_analisis(self, red, etiqueta: str):
        """Avisos, resultados en las capas y resumen: igual para los dos motores."""
        self._avisar_gradiente(red)
        self._avisar_valvulas(red)
        self._avisar_presiones(red)
        self._asegurar_campos_desglose()
        self._asegurar_campos_emisores()
        with self._espera("Escribiendo resultados en las capas…"):
            res_mod.volcar_resultados(self.capa_nodos, self.capa_tramos, red)
        # las capas de diseño conservan su simbología —diámetros y tipos de
        # nodo— y los resultados van a su propio grupo
        self.publicar_resultados(avisar=False)
        self._etiqueta_motor = etiqueta
        self.panel.mostrar_resumen(
            res_mod.resumen_html(red, self.res_solver, self.res_adt, etiqueta)
        )


    def publicar_resultados(self, avisar: bool = True):
        """Rehace el grupo «Resultados» con una capa por magnitud."""
        if not self._asegurar_capas():
            return
        self._guardar_ediciones_pendientes("para publicar los resultados")
        with self._espera("Preparando las capas de resultados…"):
            creadas, mensajes = grupo_mod.publicar(
                self.capa_nodos, self.capa_tramos, etiquetas=self.opciones_etiquetas()
            )
        if creadas:
            self.panel.mensajes(mensajes, "ok")
        elif avisar or mensajes:
            self.panel.mensajes(mensajes, "aviso")


    # ------------------------------------------------------------------
    # etiquetas y sentido del flujo
    # ------------------------------------------------------------------

    def opciones_etiquetas(self):
        """Las preferencias de etiquetado, leídas del perfil la primera vez."""
        if self._opciones_etiquetas is None:
            self._opciones_etiquetas = almacen_mod.cargar_etiquetas()
        return self._opciones_etiquetas


    def alternar_flechas(self, activas: bool):
        """La casilla del panel: enciende o apaga las flechas al momento.

        Es lo que más se enciende y se apaga de todo esto, así que no puede
        costar abrir una ventana.
        """
        actuales = self.opciones_etiquetas()
        if bool(activas) == bool(actuales.flechas):
            return
        self._aplicar_etiquetas(replace(actuales, flechas=bool(activas)))


    def configurar_etiquetas(self):
        """Elige qué se escribe sobre la red y si se ven las flechas de sentido.

        Se aplica sobre el grupo «Resultados» que ya esté publicado, sin
        rehacerlo: rehacerlo pierde lo que el usuario tenga encendido. Si no hay
        grupo, se publica, que es lo que quiere quien acaba de pedir etiquetas.
        """
        dialogo = DialogoEtiquetas(self.panel, self.opciones_etiquetas())
        if not dialogo.exec():
            return
        opciones = dialogo.opciones()
        fallos = opciones.problemas()
        if fallos:
            self.panel.mensajes(fallos, "error")
            return
        self._aplicar_etiquetas(opciones)


    def _aplicar_etiquetas(self, opciones):
        """Guarda las preferencias, las refleja en el panel y las aplica.

        Lo comparten la ventana y la casilla de las flechas, para que las dos
        puertas hagan exactamente lo mismo.
        """
        self._opciones_etiquetas = opciones
        if vivo(self.panel):
            self.panel.mostrar_etiquetas(opciones)
        ok, mensaje = almacen_mod.guardar_etiquetas(opciones)
        if grupo_mod.buscar_grupo() is None:
            self.publicar_resultados()
        else:
            with self._espera("Aplicando las etiquetas…"):
                tocadas, mensajes = grupo_mod.aplicar_etiquetas(
                    opciones, self.capa_tramos
                )
            self.panel.mensajes(mensajes, "ok" if tocadas else "aviso")
        if not ok:
            self.panel.mensaje(mensaje, "aviso")


    def quitar_resultados(self):
        """Cierra el grupo «Resultados». No borra ningún dato."""
        quitadas = grupo_mod.quitar_grupo()
        self.panel.mensaje(
            f"Se cerraron {quitadas} capa(s) de resultados. Los datos siguen en "
            "«red_nodos» y «red_tramos»."
            if quitadas
            else "No había ningún grupo de resultados abierto.",
            "ok" if quitadas else "aviso",
        )


    def _avisar_sesgo_pda(self, red, version: str = ""):
        """Cuantifica el artefacto numérico del modo PDA de EPANET.

        Por encima de la presión requerida, EPANET 2.2 sigue sumando un caudal
        proporcional a la presión con una pendiente interna fija. Con caudales
        de riego por goteo eso puede ser un porcentaje apreciable, así que se
        mide sobre la red concreta en vez de callarlo.
        """
        p_req = red.presion_requerida_pda()
        peor = 0.0
        for n in red.emisores():
            if n.emisor is None or n.presion is None:
                continue
            peor = max(
                peor, inp_mod.sesgo_pda(n.emisor.q_nom_m3s, n.presion, p_req, version)
            )
        if peor < 0.01:
            return
        sugerencia = ""
        if version and version.split(".")[:2] < ["2", "3"]:
            sugerencia = (
                " Su motor es EPANET " + version + "; la 2.3 reduce este sesgo diez "
                "veces (consola de Python de QGIS: import pip; "
                "pip.main(['install', 'owa-epanet']))."
            )
        self.panel.mensaje(
            f"El modo PDA de EPANET sobrestima el caudal hasta un {100 * peor:.1f} % "
            f"en los emisores con más presión: por encima de la presión requerida "
            f"({p_req:.1f} m) el motor sigue sumando un caudal fijo por metro de "
            "carga, que con emisores de pocos litros por hora pesa. Es un artefacto "
            "numérico, no un resultado. Donde importa —los emisores con poca "
            "presión— el sesgo es nulo. El solver interno no lo tiene." + sugerencia,
            "aviso",
        )


    def _avisar_divergencia(self, res):
        """Explica por qué EPANET puede no coincidir con el solver interno.

        Los dos coinciden mientras los emisores trabajen dentro de su banda. En
        cuanto quedan por debajo de su presión mínima, EPANET (análisis por
        demanda) sigue entregando el caudal nominal y el solver interno lo
        recorta: ahí es donde se separan, y conviene decirlo antes de que el
        usuario compare dos cifras que no son comparables.
        """
        if not res.emisores_bajo_minimo:
            return
        pct = 100.0 * res.emisores_bajo_minimo / max(res.emisores_totales, 1)
        self.panel.mensaje(
            f"{res.emisores_bajo_minimo} de {res.emisores_totales} emisores "
            f"({pct:.0f} %) trabajan por debajo de su presión mínima "
            f"({res.presion_min_requerida:.1f} m). EPANET calcula por demanda: les "
            "entrega igualmente el caudal nominal, y por eso el CU sale 100 % — es "
            "el supuesto de partida, no un resultado. El solver interno recorta el "
            "caudal cuando falta presión, así que da presiones algo más altas y un "
            "CU realista. Para juzgar la uniformidad use el solver interno; para el "
            "cálculo hidráulico formal, EPANET. Y en el fondo los dos dicen lo "
            "mismo: falta presión en la subunidad.",
            "aviso",
        )


    def calcular_adt(self):
        if self.red is None:
            self.panel.mensaje("Corra primero el análisis hidráulico.", "error")
            return
        p = self.panel
        self.res_adt = adt_mod.calcular_adt(
            self.red,
            nivel_dinamico=p.spn_nivel_dinamico.value(),
            hf_succion=p.spn_hf_succion.value(),
            hf_impulsion=p.spn_hf_impulsion.value(),
            filtros=p.filtros_cabezal(),
        )
        p.mensajes(self.res_adt.mensajes)
        p.mostrar_adt(self.res_adt.resumen_texto() + self._informe_bomba())


    def _informe_bomba(self) -> str:
        """Punto de funcionamiento, si hay una curva con la que cruzar la ADT.

        Se prefiere la bomba dibujada en la red; si no hay ninguna, sirve la
        curva del panel, que es lo normal cuando aún se está eligiendo el equipo.
        """
        if self.red is None or self.res_adt is None:
            return ""
        curva = velocidad = eficiencia = None
        for t in self.red.bombas():
            if t.bomba is not None and not t.bomba.vacia:
                curva, velocidad = t.bomba, t.velocidad_bomba
                eficiencia = t.eficiencia_bomba
                break
        origen = "la bomba dibujada"
        if curva is None:
            curva = self.panel.curva_bomba()
            velocidad = self.panel.spn_vel_bomba.value()
            eficiencia = self.panel.spn_efic_bomba.value()
            origen = "la curva del panel (no hay ninguna bomba dibujada)"
        if curva.vacia or curva.problemas():
            return ""
        if not eficiencia:
            eficiencia = self.red.parametros.eficiencia_bomba
        pf = adt_mod.analizar_bomba(self.res_adt, curva, velocidad or 1.0, eficiencia)
        self.panel.mensajes(pf.mensajes, "aviso")
        # si la curva viene de un catálogo con la potencia del motor impresa, se
        # comprueba que el punto quepa. Es un aviso de un solo sentido: se
        # calcula con el mejor rendimiento de la bomba, así que si aun así no
        # cabe, seguro que no cabe
        corto = bomba_mod.motor_suficiente(curva, pf.caudal_m3s, pf.altura_m)
        if corto:
            self.panel.mensaje(corto, "error")
        return "\n" + f"  (curva tomada de {origen})\n" + adt_mod.informe_bomba(
            self.res_adt, pf, curva, velocidad or 1.0
        )


    def exportar_inp(self):
        red = self._construir_red()
        if red is None:
            return
        ruta, _ = QFileDialog.getSaveFileName(
            self.panel, "Guardar .INP", "red.inp", "EPANET (*.inp)"
        )
        if not ruta:
            return
        avisos = inp_mod.escribir_inp(red, ruta)
        self.panel.mensajes(avisos)
        self.panel.mensaje(f"Archivo escrito: {ruta}", "ok")


    def comprobar_motor(self):
        """Vuelve a buscar el motor, olvidando lo detectado antes."""
        epanet_mod.limpiar_cache_motor()
        info = epanet_mod.detectar_motor()
        self._detectar_motor()
        if info.disponible:
            version = epanet_mod.version_del_motor(info.clase)
            self.panel.mensaje(
                f"Motor encontrado: {info.detalle}"
                + (f" — EPANET {version}" if version else ""),
                "ok",
            )
        else:
            self.panel.mensaje(info.detalle, "aviso")
            self.panel.mensaje(epanet_mod.instrucciones_instalacion(), "info")


    def _detectar_motor(self):
        """Comprobación barata: no importa el motor, solo mira si está instalado."""
        try:
            info = epanet_mod.detectar_motor()
        except Exception as exc:  # noqa: BLE001
            self.panel.lbl_motor.setText(f"No se pudo comprobar el motor: {exc}")
            return
        if not info.disponible:
            self.panel.lbl_motor.setText(info.detalle)
            return
        version = epanet_mod.version_del_motor(info.clase)
        self.panel.lbl_motor.setText(
            f"Motor EPANET: {info.detalle}" + (f" — versión {version}" if version else "")
        )
