"""Verificar, perfil, predimensionar, turnos, cálculo, resultados, etiquetas, ADT e INP.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from ..core.registro import silenciado

import functools
from dataclasses import replace

from qgis.core import QgsPointXY
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QFileDialog

from ..compat import vivo
from ..core import adt as adt_mod
from ..core import bomba as bomba_mod
from ..core import cache_turnos as cache_mod
from ..core import cabezal as cabezal_mod
from ..core import comparar as comparar_mod
from ..core import epanet as epanet_mod
from ..core import inp as inp_mod
from ..core import perfil as perfil_mod
from ..core import revision as revision_mod
from ..core import solver as solver_mod
from ..core import turnos as turnos_mod
from ..core import dimensionado as dim_mod
from ..core.dimensionado import dimensionar_red_por_velocidad
from ..gui.dialogo_predimensionar import DialogoPredimensionar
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
from ..gis import capas as capas_mod
from .comun import _confirmar, paso_deshacible
from ..core.i18n import tr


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
            catalogo_tuberias=self.panel.catalogo_tuberias,
        )
        self.panel.mensajes(avisos)
        con_resultados = self._traer_resultados(red)
        with self._espera(tr("Revisando la red…")):
            problemas = revision_mod.revisar(
                red,
                posiciones=self._posiciones_nodos(),
                longitudes=self._longitudes_dibujadas(),
                tolerancia=max(0.01, self._tolerancia_mapa(1.0)),
                encima=self._nodos_encima(),
                turnos=(self._turnos_calculados() or None) if con_resultados else None,
            )
        self._avisar_escala()
        if not con_resultados:
            self.panel.mensaje(
                tr("La revisión del gradiente hidráulico necesita un cálculo: sin "
                "caudal no hay gradiente. Calcule y vuelva a verificar."),
                "info",
            )
        resumen = revision_mod.resumen(problemas)
        self._anotar_verificacion(len(problemas))
        self.panel.mensaje(resumen, "ok" if not problemas else "aviso")
        if not problemas:
            return
        anterior = getattr(self, "_dialogo_revision", None)
        if vivo(anterior):
            try:
                anterior.close()
            except RuntimeError:
                pass
        self._dialogo_revision = self._ventana_no_modal(
            DialogoRevision(self.panel, problemas, resumen, self._ir_al_problema))


    def _nodos_encima(self):
        """(nodo, tramo) de los nodos dibujados sobre una tubería sin partir."""
        from ..gis import topologia as topo_mod

        try:
            return [(e.nodo, e.tramo) for e in topo_mod.nodos_sobre_tramos(
                self.capa_nodos, self.capa_tramos, constructor.TOL_SNAP)]
        except Exception:  # noqa: BLE001 - un diagnóstico no tumba la revisión
            silenciado()
            return []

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
        self._traer_presiones(red, anterior)
        return traidos

    def _traer_presiones(self, red, anterior) -> int:
        """La presión de trabajo de cada nodo, para comparar las clases en marcha.

        Sin esto la revisión solo veía la presión con la red parada y callaba
        que una tubería pasa su clase también regando (caso real: la uva, con
        C-5 de 51 m a 62-66 m junto a la bomba). Con turnos vale la mayor de
        todos ellos; si no, la del último cálculo. Solo en nodos con la misma
        cota: si el nodo cambió, su presión de antes ya no es suya.
        """
        fuentes = [r for _n, r in (getattr(self, "_redes_turnos", None) or []) if r is not None]
        if not fuentes:
            fuentes = [anterior]
        puestos = 0
        for nid, n in red.nodos.items():
            mayor = None
            for r in fuentes:
                viejo = r.nodos.get(nid)
                if viejo is None or viejo.presion is None:
                    continue
                if abs((viejo.cota or 0.0) - (n.cota or 0.0)) > 0.01:
                    continue
                if mayor is None or viejo.presion > mayor:
                    mayor = viejo.presion
            if mayor is not None and n.presion is None:
                n.presion = mayor
                puestos += 1
        return puestos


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
        self.ir_a_elementos(problema.nodos, problema.tramos)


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
        self._completar_perfil(p, red)
        self._ventana_no_modal(gui_perfil.DialogoPerfil(self.panel, p))

    def _completar_perfil(self, perfil, red, turno=None):
        """Turnos, red parada, golpe de ariete, clase y ventosas sobre el perfil.

        Con `turno` (su número), `red` es la de ese turno y el perfil lleva solo
        su línea piezométrica y su golpe de ariete (0.118.0)."""
        from ..core import ariete as ariete_mod
        from ..core import presiones as pres_mod

        comp = getattr(self, "_composicion_turnos", None)
        redes = (getattr(self, "_redes_turnos", None) or ()) if comp is not None else ()
        if turno is not None:
            redes = ()
        if hasattr(self, "_alivios_al_dia"):
            self._alivios_al_dia()
        try:
            estaticas = pres_mod.cargas_estaticas(
                red, pres_mod.velocidades_de_cierre(
                    [(f"T{n}", r) for n, r in redes]) or None)
        except Exception:  # noqa: BLE001 - sin la estática el perfil sirve igual
            estaticas = None
        escenario = None
        try:
            red.parametros.proteccion_ariete = getattr(
                self.panel.leer_parametros(), "proteccion_ariete", "ninguna")
            red.parametros.presion_min_transitorio = getattr(
                self.panel.leer_parametros(), "presion_min_transitorio", 2.0)
            escenario = next((e for e in self._escenarios_de_ariete(red, self._tiempo_cierre())
                              if e.es_parada), None)
        except Exception:  # noqa: BLE001
            escenario = None
        accesorios = []
        ventosas = getattr(self, "_ventosas", None)
        for a in getattr(ventosas, "accesorios", None) or ():
            accesorios.append((a.tramo, a.x, a.y, a.tipo, getattr(a, "dn", "") or "",
                               getattr(a, "clase", "") or ""))
        if escenario is not None and escenario.con_calderin and escenario.tramos:
            t0 = red.tramos.get(escenario.tramos[0])
            if t0 is not None and t0.nodo_ini in red.nodos:
                n0 = red.nodos[t0.nodo_ini]
                # el simulado (el más chico que sirve en todos los turnos), si
                # se simuló; si no, el de la columna rígida, y se dice
                info = getattr(self, "_transitorio_info", None) or {}
                litros = info.get("calderin_l")
                rotulo = (tr("calderín {litros:.0f} L (simulado)").format(litros=litros) if litros
                          else tr("calderín (sin simular)"))
                accesorios.append((t0.id, n0.x, n0.y, "calderin", rotulo))
        try:
            from ..core import alivio as al_mod

            en_ruta = {tp.id for tp in perfil.tramos}
            for v in al_mod.del_proyecto(red):
                tocan = [t.id for t in red.tuberias() if v.nodo in (t.nodo_ini, t.nodo_fin)]
                tid = next((t for t in tocan if t in en_ruta), None)
                if tid is not None:
                    accesorios.append((tid, v.x, v.y, "alivio", f"alivio {v.tarado:g} m"))
        except Exception:  # noqa: BLE001 - sin ellas el perfil sirve igual
            silenciado()
        perfil_mod.completar(perfil, red, redes, estaticas, escenario, accesorios,
                             comp.turno_critico if comp is not None and turno is None
                             else None)
        # la envolvente simulada, si la hay, manda sobre la estimada
        sim = getattr(self, "_transitorio", None)
        if turno is not None:
            sim = (getattr(self, "_transitorios", None) or {}).get(f"T{turno}")
        if sim is not None and sim.puntos and sim.tramos:
            inicio = next((tp.s_ini for tp in perfil.tramos if tp.id == sim.tramos[0]), None)
            if inicio is not None:
                fin = perfil.largo
                perfil.ariete_max = [(inicio + e.s, e.h_max) for e in sim.puntos
                                     if inicio + e.s <= fin + 1e-6]
                perfil.ariete_min = [(inicio + e.s, e.h_min) for e in sim.puntos
                                     if inicio + e.s <= fin + 1e-6]
                perfil.ariete_texto = (f"simulado, {sim.proteccion or 'sin protección'}")
        if ventosas is None:
            perfil.avisos.append(tr("Para ver las ventosas y purgas en el perfil, ubíquelas con "
                                 "«Ventosas y purgas»."))

    def perfil_conduccion(self):
        """El perfil de la conducción: uno por turno (de la fuente a su emisor más
        exigente) y el de todos los turnos sobre la ruta del crítico."""
        red = self.red
        if red is None or not any(n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(tr("Calcule primero la red: el perfil de la conducción dibuja "
                               "las presiones de cada turno."), "error")
            return
        opciones, inicial = self._perfiles_conduccion(red)
        if not opciones:
            self.panel.mensaje(tr("No encuentro el camino de la fuente al punto crítico: use la "
                               "herramienta Perfil y haga clic en el tramo."), "aviso")
            return
        anterior = getattr(self, "_dialogo_perfil_conduccion", None)
        if vivo(anterior):
            try:
                anterior.close()
            except (RuntimeError, AttributeError):
                pass
        ventana = gui_perfil.DialogoPerfil(self.panel, opciones[inicial][1], opciones, inicial)
        self._dialogo_perfil_conduccion = ventana
        self._ventana_no_modal(ventana)

    def _nota_variador(self) -> str:
        """«T1 54.7 Hz, 1614 rpm; T2 …» de los turnos calculados con variador
        (vacío sin variador o sin turnos)."""
        partes = []
        for numero, _r in sorted(getattr(self, "_redes_turnos", None) or (),
                                 key=lambda nr: nr[0]):
            texto = self._texto_variador(numero)
            if texto:
                partes.append(f"T{numero} " + texto.replace(" · variador ", ""))
        return "; ".join(partes)

    def _texto_variador(self, numero) -> str:
        """« · variador 54.7 Hz, 1614 rpm» del turno, si se calculó con él.

        El giro es el del ajuste del cálculo o, si los turnos se repusieron del
        archivo sin volver a calcular, el que lleva la bomba en la red del turno."""
        if not self._con_variador():
            return ""
        try:
            from ..core import bomba_transitorio as bt

            aj = dict(getattr(self, "_ajustes_variador", None) or []).get(f"T{numero}")
            velocidad = aj.velocidad if aj is not None and aj.velocidad else 0.0
            rpm = 0.0
            for n, r in getattr(self, "_redes_turnos", None) or ():
                if n != numero:
                    continue
                bombas = [t for t in r.bombas() if t.bomba is not None]
                if bombas:
                    rpm = bt.rpm_de(bombas[0].bomba)
                    velocidad = velocidad or (bombas[0].velocidad_bomba or 0.0)
                break
            if not velocidad:
                return ""
            frecuencia = float(getattr(self.panel.leer_parametros(), "frecuencia_red", 60.0)
                               or 60.0)
        except Exception:  # noqa: BLE001 - el rótulo no puede tumbar el perfil
            silenciado()
            return ""
        texto = f" · variador {frecuencia * velocidad:.1f} Hz"
        if rpm:
            texto += f", {rpm * velocidad:.0f} rpm"
        return texto

    def _perfiles_conduccion(self, red):
        """([(etiqueta, perfil)], índice inicial): cada turno por su camino y
        todos juntos sobre la ruta crítica. El inicial es el turno crítico."""
        comp = getattr(self, "_composicion_turnos", None)
        redes = list(getattr(self, "_redes_turnos", None) or ()) if comp is not None else []
        adts = dict(getattr(self, "_adt_turnos", None) or [])
        opciones, inicial = [], 0

        # -- todos los turnos, sobre la ruta del crítico (el de siempre)
        destino, motivo = None, ""
        if comp is not None and comp.critico is not None:
            destino = comp.critico.nodo_adt or comp.critico.nodo_critico
            motivo = tr("turno crítico T{comp_turno_critico}").format(comp_turno_critico=comp.turno_critico)
        if not destino and getattr(self, "res_solver", None) is not None:
            destino, motivo = self.res_solver.nodo_critico, tr("presión mínima")
        ruta = perfil_mod.ruta_hasta_nodo(red, destino) if destino else None
        general = None
        if ruta is not None:
            tramos, inicio = ruta
            general = perfil_mod.perfil_de_ruta(
                red, tramos, inicio, self._terreno_de(red, tramos, inicio),
                titulo=f"{inicio} → {destino} ({motivo})")
            if general.vacio:
                general = None
            else:
                self._completar_perfil(general, red)

        # -- un perfil por turno, por su propio camino
        for numero, r in sorted(redes, key=lambda nr: nr[0]):
            try:
                a = adts.get(numero)
                nodo = getattr(a, "nodo_critico", "") if a is not None else ""
                if not nodo or nodo not in r.nodos:
                    nodo = solver_mod.calcular_metricas(r).nodo_critico
                ruta_t = perfil_mod.ruta_hasta_nodo(r, nodo) if nodo else None
                if ruta_t is None:
                    continue
                tramos, inicio = ruta_t
                critico = comp is not None and numero == comp.turno_critico
                p = perfil_mod.perfil_de_ruta(
                    r, tramos, inicio, self._terreno_de(r, tramos, inicio),
                    titulo=f"T{numero}: {inicio} → {nodo}" + self._texto_variador(numero))
                if p.vacio:
                    continue
                self._completar_perfil(p, r, turno=numero)
                etiqueta = (f"{'★ ' if critico else ''}T{numero} · {p.largo:.0f} m"
                            + self._texto_variador(numero))
                if critico:
                    inicial = len(opciones)
                opciones.append((etiqueta, p))
            except Exception:  # noqa: BLE001 - un turno que no sale no quita los demás
                silenciado()
                continue
        if general is not None:
            if opciones:
                opciones.append((tr("Todos los turnos (ruta del crítico)"), general))
            else:
                opciones.append((tr("La red calculada"), general))
        return opciones, inicial

    def _refrescar_ventanas_de_resultados(self):
        """Tras recalcular (o simular el ariete): el perfil de la conducción y el
        diagrama de presiones que estén abiertos se rehacen con lo nuevo."""
        ventana = getattr(self, "_dialogo_perfil_conduccion", None)
        try:
            if vivo(ventana) and ventana.isVisible() and self.red is not None:
                opciones, inicial = self._perfiles_conduccion(self.red)
                if opciones:
                    ventana.poner_opciones(opciones, inicial)
        except Exception:  # noqa: BLE001 - refrescar es un extra del cálculo
            silenciado()
        diagrama = getattr(self, "_dialogo_diagrama", None)
        try:
            if vivo(diagrama) and diagrama.isVisible():
                geometria = diagrama.geometry()
                self.ver_diagrama_presiones()
                nuevo = getattr(self, "_dialogo_diagrama", None)
                if vivo(nuevo) and nuevo is not diagrama:
                    nuevo.setGeometry(geometria)
        except Exception:  # noqa: BLE001
            silenciado()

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
            silenciado()
            return None


    @paso_deshacible("Predimensionar los diámetros")
    def predimensionar(self):
        red = self._construir_red_laxa()
        if red is None:
            return
        cuantos = {g: 0 for g in dim_mod.GRUPOS_TUBERIA}
        for t in red.tramos.values():
            for g, tipos in dim_mod.GRUPOS_TUBERIA.items():
                if t.tipo.value in tipos:
                    cuantos[g] += 1
        materiales, material_por_tipo, pn_por_tipo = self._materiales_por_grupo()
        sistema = self._sistema_de_riego(red)
        marcados = self._grupos_predimensionar
        if marcados is None:
            marcados = ["conduccion", "portalateral"] + (["lateral"] if sistema == "aspersión" else [])
        # de la ventana principal y no del panel: con el panel Resultados
        # delante, el panel Diseño está oculto y el diálogo podía no verse
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dialogo = DialogoPredimensionar(padre, cuantos, materiales, marcados, sistema)
        if not dialogo.exec():
            return
        grupos = dialogo.grupos()
        self._grupos_predimensionar = grupos
        if not grupos:
            self.panel.mensaje(tr("No se eligió ninguna tubería: nada que dimensionar."), "aviso")
            return
        tipos = dim_mod.tipos_de(grupos)
        n = sum(cuantos[g] for g in grupos)
        antes = {tid: _firma(t.tuberia) for tid, t in red.tramos.items()}
        sin_caudal: list = []
        with self._espera(tr("Dimensionando {n} tramos…").format(n=n)):
            por_turnos = self._caudales_de_diseno_por_turnos(red)
            avisos = dimensionar_red_por_velocidad(
                red, self.panel.catalogo_tuberias, material_por_tipo, tipos, pn_por_tipo,
                sin_caudal=sin_caudal,
                caudales=por_turnos.caudales if por_turnos is not None else None,
            )
            res_mod.volcar_resultados(self.capa_nodos, self.capa_tramos, red)
        cambiados = [tid for tid, t in red.tramos.items() if _firma(t.tuberia) != antes[tid]]
        self.panel.mensajes(avisos)
        if por_turnos is not None:
            self.panel.mensaje(
                tr("Con los {len_por_turnos_por} turnos: cada tramo se dimensionó con el mayor caudal que lleva en algún turno (el de más caudal es T{por_turnos_turno_m}, {por_turnos_caudal:.1f} L/s), no con los {por_turnos_simulta:.1f} L/s de todas las subunidades a la vez.").format(len_por_turnos_por=len(por_turnos.por_turno_ls), por_turnos_turno_m=por_turnos.turno_max, por_turnos_caudal=por_turnos.caudal_max_ls, por_turnos_simulta=por_turnos.simultaneo_ls),
                "info")
        elif "conduccion" in grupos and self._hay_turnos_en_la_capa():
            self.panel.mensaje(
                tr("La conducción se dimensionó con todas las subunidades abiertas a la vez: "
                "las subunidades tienen turno en la capa, pero no hay turnos repartidos en "
                "esta sesión. Abra «Turnos de riego», lea los turnos de la capa y vuelva a "
                "predimensionar para usar el caudal de un turno."),
                "aviso")
        n_bien = n - len(sin_caudal)
        nombres = {"conduccion": tr("la conducción"), "portalateral": tr("los portalaterales"),
                   "lateral": tr("los laterales")}
        lista = [nombres[g] for g in grupos]
        texto = lista[0] if len(lista) == 1 else ", ".join(lista[:-1]) + " y " + lista[-1]
        if cambiados:
            muestra = ", ".join(cambiados[:6]) + (tr(" y {len_cambiados_6} más").format(len_cambiados_6=len(cambiados) - 6) if len(cambiados) > 6 else "")
            self.panel.mensaje(
                tr("Predimensionado por velocidad de {texto}: {len_cambiados} de {n} tramos cambiaron de diámetro ({muestra}). Ctrl+Z lo deshace.").format(texto=texto, len_cambiados=len(cambiados), n=n, muestra=muestra),
                "ok",
            )
        elif sin_caudal:
            self.panel.mensaje(
                tr("Predimensionado por velocidad de {texto}: no cambió ningún diámetro, pero {len_sin_caudal} de {n} tramos quedaron sin dimensionar porque no les llega agua de la fuente.").format(texto=texto, len_sin_caudal=len(sin_caudal), n=n),
                "aviso",
            )
        else:
            self.panel.mensaje(
                tr("Predimensionado por velocidad de {texto}: los {n_bien} tramos ya tenían el diámetro que pide la velocidad máxima, no cambió ninguno.").format(texto=texto, n_bien=n_bien),
                "ok",
            )
        self.panel.mostrar_resumen(res_mod.resumen_html(red))

    def agrandar_conduccion(self):
        """Agranda la conducción hasta que todas las subunidades lleguen a su presión.

        Con la bomba que hay: solo sube diámetros, el más rentable cada vez, en
        el camino de las subunidades que no llegan en su turno
        (`core.matriz_presion`). Muestra la propuesta, la aplica si se acepta y
        vuelve a calcular para confirmarla.
        """
        from ..core import matriz_presion as mp

        red = self.red
        subunidades = getattr(self, "_subunidades", None)
        if red is None or not subunidades or not any(
                n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(
                tr("Calcule primero la red con EPANET (por turnos, si los hay): la propuesta "
                "parte de lo que le falta a cada subunidad en su turno."), "error")
            return
        if getattr(self, "_composicion_turnos", None) is not None:
            redes = getattr(self, "_redes_turnos", None) or [(0, red)]
        else:
            redes = [(0, red)]
        with self._espera(tr("Buscando los tramos que más rinde agrandar…")):
            res = mp.dimensionar(red, subunidades, redes, self.panel.catalogo_tuberias)
        self._presion_conduccion = res
        self.panel.mostrar_resumen(mp.tabla_html(res), "verificaciones")
        if not res.cambios:
            self.panel.mensajes(res.mensajes, "aviso" if res.pendientes else "ok")
            return
        lista = ", ".join(f"{c.tramo} {c.antes.nominal}→{c.despues.nominal}"
                          for c in res.cambios[:10])
        if len(res.cambios) > 10:
            lista += tr(" y {len_res_cambios_10} más").format(len_res_cambios_10=len(res.cambios) - 10)
        texto = "\n\n".join(res.mensajes) + tr("\n\nTramos: {lista}.\n\n").format(lista=lista) + (
            tr("¿Los cambio en la capa de tramos y vuelvo a calcular? Los diámetros de "
            "antes quedan en la pestaña Verificaciones."))
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        if not _confirmar(padre, tr("Agrandar la conducción por presión"), texto):
            self.panel.mensajes(res.mensajes, "info")
            return
        self._aplicar_presion_conduccion(res)

    @paso_deshacible("Agrandar la conducción por presión")
    def _aplicar_presion_conduccion(self, res):
        if not self._asegurar_capas():
            return
        n = res_mod.escribir_tuberias(self.capa_tramos, {c.tramo: c.despues
                                                          for c in res.cambios})
        self.panel.mensajes(res.mensajes, "ok" if not res.pendientes else "aviso")
        self.panel.mensaje(
            tr("Conducción agrandada en {n} tramo(s): ").format(n=n)
            + ", ".join(f"{c.tramo} {c.antes.nominal}→{c.despues.nominal}"
                        for c in res.cambios[:12])
            + tr(". Recalculando para confirmarlo…"), "info")
        try:
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(0, lambda: self.correr_analisis("epanet"))
        except Exception:  # noqa: BLE001 - sin bucle de eventos, en el momento
            self.correr_analisis("epanet")

    # ------------------------------------------------------------------
    # variador de velocidad y curvas de otros fabricantes
    # ------------------------------------------------------------------

    def analizar_variador(self):
        """Energía de la bomba a velocidad fija y con variador, turno por turno."""
        from qgis.PyQt.QtWidgets import QInputDialog

        from ..core import variador as var_mod

        red = self.red
        bombas = [t for t in (red.tramos.values() if red is not None else ())
                  if t.es_bomba and t.bomba is not None and not t.bomba.vacia]
        if red is None or not bombas:
            self.panel.mensaje(
                tr("Calcule primero la red con la bomba dibujada y su curva: el variador se "
                "compara con lo que da esa bomba en cada turno."), "error")
            return
        bomba = bombas[0]
        parametros = self.panel.leer_parametros()
        turnos = self._turnos_de_bombeo(red, bomba, parametros)
        if not turnos:
            self.panel.mensaje(tr("No hay turnos con ADT: calcule la ADT primero."), "error")
            return
        moneda = self.panel.moneda() if hasattr(self.panel, "moneda") else ""
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        costo, ok = QInputDialog.getDouble(
            padre, tr("Variador de velocidad"),
            tr("Costo del variador instalado (0 si no lo sabe; solo sirve para el tiempo de retorno){en_moneda_if_moned}:").format(en_moneda_if_moned=' en ' + moneda if moneda else ''),
            getattr(self, "_costo_variador", 0.0) or 0.0, 0.0, 1e9, 0)
        if not ok:
            return
        self._costo_variador = costo
        res = var_mod.analizar(bomba.bomba, turnos, parametros.tarifa_energia,
                               parametros.eficiencia_bomba, parametros.eficiencia_motor,
                               costo)
        self._variador = res
        self.panel.mostrar_resumen(var_mod.texto(res, moneda), "costos")
        if res.filas:
            texto = (tr("Con variador la bomba {bomba_id} gastaría {res_ahorro_kwh:,.0f} kWh menos al año ({res_ahorro_pct:.0f} por ciento)").format(bomba_id=bomba.id, res_ahorro_kwh=res.ahorro_kwh, res_ahorro_pct=res.ahorro_pct).replace(",", " "))
            if parametros.tarifa_energia > 0:
                texto += f", unos {res.ahorro_anual:,.0f} {moneda}".replace(",", " ").rstrip()
            if res.retorno_anios is not None:
                texto += tr("; el variador se paga en {res_retorno_anios:.1f} años").format(res_retorno_anios=res.retorno_anios)
            self.panel.mensaje(texto + tr(". El detalle está en la pestaña Costos."), "ok")
        self.panel.mensajes(res.mensajes, "aviso")

    def escenario_variador(self):
        """La bomba a velocidad fija y con variador, turno por turno: rpm, Hz y
        presiones de trabajo (0.117.0). Trabaja sobre copias: no toca el cálculo."""
        import copy

        from ..core import variador as var_mod

        red = self.red
        bombas = [t for t in (red.tramos.values() if red is not None else ())
                  if t.es_bomba and t.bomba is not None and not t.bomba.vacia]
        if red is None or not bombas or not any(
                n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(
                tr("Calcule primero la red con la bomba dibujada y su curva: el escenario "
                "parte de los turnos calculados."), "error")
            return
        bomba = bombas[0]
        parametros = self.panel.leer_parametros()
        redes = (getattr(self, "_redes_turnos", None) or []) \
            if getattr(self, "_composicion_turnos", None) is not None else []
        casos = [(f"T{n}", r) for n, r in redes] or [("la red", red)]

        def adt_de(r):
            try:
                return adt_mod.calcular_adt(r, **self._parametros_adt())
            except Exception:  # noqa: BLE001 - sin datos de bombeo, sin ajuste
                silenciado()
                return None

        def resolver(r):
            try:
                if r.es_ramificada():
                    solver_mod.resolver(r)
                    return True
                if not epanet_mod.simular(r).ok:
                    return False
                solver_mod.calcular_metricas(r)
                return True
            except Exception:  # noqa: BLE001 - un turno que no sale no tumba los demás
                silenciado()
                return False

        with self._espera(tr("Escenario con variador ({len_casos} caso(s))…").format(len_casos=len(casos))):
            copias = [(nombre, copy.deepcopy(r)) for nombre, r in casos]
            res = var_mod.escenario(
                copias, bomba.id, adt_de, resolver,
                frecuencia=getattr(parametros, "frecuencia_red", 60.0),
                eta_bomba=parametros.eficiencia_bomba)
        self._escenario_variador = res
        self.panel.mostrar_resumen(var_mod.texto_escenario(res), "verificaciones")
        if not res.filas:
            self.panel.mensajes(res.mensajes, "aviso")
            return
        giros = "; ".join(
            f"{f.nombre} {f.hz:.1f} Hz" + (f" ({f.rpm:.0f} rpm)" if f.rpm else "")
            for f in res.filas)
        peor_fija = max((f.fija.p_max or 0.0) for f in res.filas)
        peor_var = max((f.variador.p_max or 0.0) for f in res.filas)
        sobre = sum(f.variador.sobre_pn for f in res.filas)
        self.panel.mensaje(
            tr("Con variador: {giros}. La presión máxima de la red pasa de {peor_fija:.1f} a {peor_var:.1f} m").format(giros=giros, peor_fija=peor_fija, peor_var=peor_var)
            + (tr("; aún quedan tramos sobre su clase en algún turno ({sobre})").format(sobre=sobre) if sobre else "")
            + tr(". El detalle está en Verificaciones."), "aviso" if sobre else "ok")

    def _turnos_de_bombeo(self, red, bomba, parametros):
        """Caudal, ADT, altura a velocidad fija y horas al año de cada turno."""
        from ..core import adt as adt_mod
        from ..core import variador as var_mod

        dias = parametros.dias_riego_anio
        plan = getattr(self, "plan_turnos", None)
        redes = (getattr(self, "_redes_turnos", None) or []) \
            if getattr(self, "_composicion_turnos", None) is not None else []
        salida = []
        if redes and plan is not None:
            ciclo = max(1, int(getattr(plan, "dias", 1) or 1))
            horas = {t.numero: t.duracion_h / ciclo * dias for t in plan.turnos}
            adts = dict(getattr(self, "_adt_turnos", None) or [])
            if not adts:
                adts = dict(adt_mod.adt_por_turno(redes, **self._parametros_adt()))
            for numero, r in redes:
                a = adts.get(numero)
                if a is None:
                    continue
                t = r.tramos.get(bomba.id)
                h_fija = -(t.hf or 0.0) if t is not None and t.hf is not None else None
                # con variador la red del turno ya está a otro giro: la carga a
                # velocidad fija es la de antes del ajuste
                aj = dict(getattr(self, "_ajustes_variador", None) or []).get(f"T{numero}")
                if aj is not None and aj.h_fija is not None:
                    h_fija = aj.h_fija
                salida.append(var_mod.TurnoBombeo(f"T{numero}", a.caudal_m3s, a.adt,
                                                  horas.get(numero, 0.0), h_fija))
            return salida
        a = self.res_adt
        if a is None:
            try:
                a = adt_mod.calcular_adt(red, **self._parametros_adt())
            except Exception:  # noqa: BLE001
                silenciado()
                return []
        h_fija = -(bomba.hf or 0.0) if bomba.hf is not None else None
        return [var_mod.TurnoBombeo("la red", a.caudal_m3s, a.adt,
                                    parametros.horas_riego_dia * dias, h_fija)]

    def importar_bombas_csv(self):
        """Curvas de otros fabricantes desde un CSV, a su catálogo de bombas."""
        from qgis.PyQt.QtWidgets import QFileDialog

        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        ruta, _f = QFileDialog.getOpenFileName(
            padre, tr("Curvas de bombas (CSV)"), "", "CSV (*.csv *.txt)")
        if not ruta:
            return
        self._importar_bombas_de(ruta)

    def _importar_bombas_de(self, ruta: str) -> int:
        try:
            with open(ruta, encoding="utf-8-sig") as fh:
                texto = fh.read()
        except UnicodeDecodeError:
            with open(ruta, encoding="latin-1") as fh:
                texto = fh.read()
        except OSError as exc:
            self.panel.mensaje(tr("No se pudo leer {ruta}: {exc}").format(ruta=ruta, exc=exc), "error")
            return 0
        curvas, avisos = bomba_mod.curvas_desde_csv(texto)
        if not curvas:
            self.panel.mensajes(avisos or [tr("No salió ninguna curva del archivo.")], "error")
            return 0
        catalogo, avisos_cat = almacen_mod.cargar_bombas()
        nombres = {c.nombre.strip().lower() for c in curvas}
        catalogo.bombas = [b for b in catalogo.bombas
                           if b.nombre.strip().lower() not in nombres] + curvas
        ok, msg = almacen_mod.guardar_bombas(catalogo)
        self.catalogo_bombas = None            # se vuelve a leer con las nuevas
        self.panel.mensajes(avisos_cat + avisos[:10], "aviso")
        if not ok:
            self.panel.mensaje(msg, "error")
            return 0
        self.panel.mensaje(
            tr("{len_curvas} curva(s) importadas a su catálogo de bombas (").format(len_curvas=len(curvas))
            + ", ".join(c.nombre for c in curvas[:6])
            + (tr(" y {len_curvas_6} más").format(len_curvas_6=len(curvas) - 6) if len(curvas) > 6 else "")
            + tr("). Entran en la selección de bombas de la ADT junto a las Pedrollo."), "ok")
        return len(curvas)

    # ------------------------------------------------------------------
    # el cabezal
    # ------------------------------------------------------------------

    def _tramo_cabezal(self, red):
        return next((t for t in red.tramos.values() if cabezal_mod.es_tramo_cabezal(t)), None)

    def _sincronizar_cabezal(self, red) -> bool:
        """La válvula del cabezal en la red, al día con el cabezal del panel.

        «Insertar bomba» pone el cabezal en la red como una GPV con la curva de
        pérdida de los equipos de ese momento. Si después se cambian los equipos
        en el panel, la red seguía con la curva vieja: un caso real perdía
        26.4 m en la red con un cabezal que en el panel perdía 13.3 m. Se pone
        al día antes de cada cálculo, al mismo caudal de diseño con que se hizo.
        True si la cambió.
        """
        from ..gis.insertar_bomba import _cambiar

        t = self._tramo_cabezal(red)
        if t is None or not t.curva_valvula:
            return False
        curva = sorted(t.curva_valvula)
        q_diseno = curva[4][0] if len(curva) == len(cabezal_mod.FRACCIONES_CURVA) + 1 \
            else max(q for q, _h in curva) / max(cabezal_mod.FRACCIONES_CURVA)
        if q_diseno <= 0:
            return False
        try:
            equipos = self.panel.cabezal()
        except (AttributeError, RuntimeError):
            return False
        try:
            succion = self._succion_del_panel()
        except Exception:  # noqa: BLE001
            succion = None
        aguas_abajo = self._aguas_abajo_del_cabezal()
        nueva = cabezal_mod.curva_de_perdida(equipos, q_diseno, aguas_abajo, succion)
        if not nueva:
            return False
        from ..core.solver import perdida_gpv

        antes, despues = perdida_gpv(curva, q_diseno), perdida_gpv(nueva, q_diseno)
        if abs(antes - despues) <= 0.3:
            return False
        if not _cambiar(self.capa_tramos, t.id, {"curva_val": cabezal_mod.curva_a_texto(nueva)}):
            return False
        t.curva_valvula = nueva
        self.panel.mensaje(
            tr("El cabezal en la red ({t_id}) no estaba al día con el del panel: perdía {antes:.1f} m a {q_diseno:.1f} L/s y ahora {despues:.1f} m (filtros sucios y succión). Se actualizó su curva antes de calcular.").format(t_id=t.id, antes=antes, q_diseno=q_diseno, despues=despues), "aviso")
        return True

    def _aguas_abajo_del_cabezal(self) -> float:
        """La presión que necesita la red después del cabezal (para el venturi)."""
        r = getattr(self, "res_adt", None)
        if r is None:
            return 30.0

        def valor(concepto):
            return sum(c.valor for c in r.componentes if c.concepto == concepto)

        return (valor("Pérdida en la red") + max(0.0, valor("Desnivel geométrico"))
                + valor("Presión de operación")) or 30.0

    def _revision_del_cabezal(self):
        """La revisión del cabezal al caudal de diseño, o None sin caudal."""
        parametros = self.panel.leer_parametros()
        comp = getattr(self, "_composicion_turnos", None)
        q = 0.0
        if comp is not None:
            q = comp.caudal_max_turno_ls
        elif getattr(self, "res_adt", None) is not None:
            q = self.res_adt.caudal_ls
        elif hasattr(self.panel, "spn_q_bomba"):
            q = self.panel.spn_q_bomba.value()
        if q < 0.1:
            return None
        plan = getattr(self, "plan_turnos", None)
        if plan is not None and plan.turnos:
            ciclo = max(1, int(getattr(plan, "dias", 1) or 1))
            horas = sum(t.duracion_h for t in plan.turnos) / ciclo * parametros.dias_riego_anio
        else:
            horas = parametros.horas_riego_dia * parametros.dias_riego_anio
        try:
            succion = self._succion_del_panel()
            h_succion = succion.perdida(q / 1000.0) if succion is not None else 0.0
        except Exception:  # noqa: BLE001
            h_succion = 0.0
        t = self._tramo_cabezal(self.red) if getattr(self, "red", None) is not None else None
        return cabezal_mod.revisar(
            self.panel.cabezal(), q, self._aguas_abajo_del_cabezal(), horas,
            parametros.eficiencia_bomba * parametros.eficiencia_motor,
            parametros.tarifa_energia, h_succion,
            t.curva_valvula if t is not None else None)

    def revisar_cabezal(self):
        """Lo que pierde cada equipo del cabezal, lo que cuesta y la batería de arena."""
        r = self._revision_del_cabezal()
        if r is None:
            self.panel.mensaje(tr("Calcule primero la red: el cabezal se revisa al caudal de "
                               "diseño."), "error")
            return
        moneda = self.panel.moneda() if hasattr(self.panel, "moneda") else ""
        self.panel.mostrar_resumen(cabezal_mod.revision_html(r, moneda), "costos")
        self.panel.mensaje(
            tr("Cabezal a {r_q_ls:.1f} L/s: {r_limpio_r_succion:.1f} m limpio y {r_sucio_r_succion:.1f} m sucio; cada metro cuesta {r_kwh_por_metro:,.0f} kWh al año. El detalle está en la pestaña Costos.").format(r_q_ls=r.q_ls, r_limpio_r_succion=r.limpio + r.succion, r_sucio_r_succion=r.sucio + r.succion, r_kwh_por_metro=r.kwh_por_metro).replace(",", " "), "ok")
        self.panel.mensajes(r.consejos, "info")

    def _materiales_por_grupo(self):
        """Material y clase de cada grupo, los que están elegidos en el panel.

        Antes se buscaba «PE» para los laterales y «PVC» para lo demás, y con
        los catálogos de la ISO 4427 («PE 80», «PE riego») el PE no aparecía y
        el diámetro podía salir de cualquier material.
        """
        p = self.panel
        pares = {
            "conduccion": (p.cmb_mat_tuberia, p.cmb_pn_tuberia),
            "portalateral": (p.cmb_mat_porta, p.cmb_pn_porta),
            "lateral": (p.cmb_mat_lateral, p.cmb_pn_lateral),
        }
        materiales, material_por_tipo, pn_por_tipo = {}, {}, {}
        for grupo, (cmb_mat, cmb_pn) in pares.items():
            mat = cmb_mat.currentText() if vivo(cmb_mat) else ""
            pn = cmb_pn.currentData() if vivo(cmb_pn) else None
            materiales[grupo] = f"{mat} PN {pn:g}" if (mat and pn) else mat
            for tipo in dim_mod.GRUPOS_TUBERIA[grupo]:
                material_por_tipo[tipo] = mat or None
                pn_por_tipo[tipo] = pn
        return materiales, material_por_tipo, pn_por_tipo

    def _sistema_de_riego(self, red=None) -> str:
        """«goteo», «microaspersión» o «aspersión»: de la agronomía o de los emisores."""
        datos = getattr(self, "_datos_agronomia", None)
        sistema = getattr(getattr(datos, "sistema", None), "value", None)
        nombres = {"goteo": "goteo", "microaspersion": "microaspersión", "aspersion": "aspersión"}
        if sistema in nombres:
            return nombres[sistema]
        cuenta = {}
        for n in (red.emisores() if red is not None else []):
            tipo = (getattr(n.emisor, "tipo", "") or "").lower()
            cuenta[tipo] = cuenta.get(tipo, 0) + 1
        if not cuenta:
            return ""
        mayor = max(cuenta, key=cuenta.get)
        return {"gotero": "goteo", "microaspersor": "microaspersión",
                "aspersor": "aspersión"}.get(mayor, "")


    # ------------------------------------------------------------------
    # turnos de riego
    # ------------------------------------------------------------------

    @paso_deshacible("Asignar los turnos")
    def abrir_turnos(self):
        """Reparte las subunidades en turnos y, si se pide, calcula cada uno."""
        red = self._construir_red()
        if red is None:
            return
        capa = self._buscar_capa_sectores()
        if capa is None:
            self.panel.mensaje(
                tr("No hay capa de subunidades. Dibuje las subunidades de riego antes de "
                "repartir turnos: un turno junta varias subunidades que se riegan a la vez."),
                "error",
            )
            return

        with self._espera(tr("Repartiendo los emisores entre subunidades y portalaterales…")):
            (sectores, mapa, fuera, subunidades, mapa_su, sueltos,
             formas) = self._leer_unidades_de_riego(red, capa)
        if not sectores and len(subunidades) < 2:
            self.panel.mensaje(
                tr("No hay qué repartir en turnos: dibuje las subunidades de riego, o los "
                "portalaterales con sus laterales en la red."),
                "error",
            )
            return

        # exigencia y ramal de cada unidad, para agrupar por presión o por ramal
        for lista in (sectores, subunidades):
            try:
                turnos_mod.caracterizar(red, lista)
            except Exception:  # noqa: BLE001  sin eso se agrupa solo por caudal
                silenciado()
                pass
        abierto = getattr(self, "_dialogo_turnos", None)
        if vivo(abierto) and hasattr(abierto, "isVisible") and abierto.isVisible():
            # ya hay un reparto en curso: se trae al frente en vez de abrir otro
            abierto.raise_()
            abierto.activateWindow()
            return
        dialogo = DialogoTurnos(
            self.panel,
            sectores,
            caudal_max=self._caudal_disponible(red),
            jornada=self._jornada(),
            tiempo_cambio=self._tiempo_de_cambio(),
            emisores_sin_sector=fuera,
            dias=self._dias_del_ciclo(),
            subunidades=subunidades,
            subunidades_sueltas=sueltos,
            curva_bomba=self._curva_para_turnos(),
            agronomia=self._agronomia_para_turnos(),
        )
        contexto = (red, capa, mapa, mapa_su, subunidades, formas)
        aceptado = getattr(dialogo, "accepted", None)
        if aceptado is None or not hasattr(dialogo, "show"):
            # sin señales (los dobles de las pruebas): como antes, modal
            if dialogo.exec():
                self._aplicar_reparto_turnos(dialogo, contexto)
            return
        # no modal (0.86): se puede mirar el mapa, las subunidades y sus
        # caudales mientras se reparte; «Aceptar» sigue desde aquí
        aceptado.connect(lambda d=dialogo, c=contexto: self._aplicar_reparto_turnos(d, c))
        self._dialogo_turnos = self._ventana_no_modal(dialogo)

    def _aplicar_reparto_turnos(self, dialogo, contexto):
        """Lo que sigue al «Aceptar» del diálogo de turnos."""
        if getattr(self, "_descargado", False):
            return
        red, capa, mapa, mapa_su, subunidades, formas = contexto
        plan = dialogo.plan
        if plan is None:
            return
        # con la ventana abierta se puede seguir editando la red: si cambió,
        # se reparte sobre la red de ahora, no sobre la de cuando se abrió
        if hasattr(dialogo, "show"):
            actual = self._construir_red()
            if actual is None:
                return
            try:
                cambio = cache_mod.huella(actual) != cache_mod.huella(red)
            except Exception:  # noqa: BLE001
                cambio = False
            if cambio:
                with self._espera(tr("La red cambió: repartiendo de nuevo los emisores…")):
                    (_s, mapa, _f, subunidades, mapa_su, _su,
                     formas) = self._leer_unidades_de_riego(actual, capa)
                red = actual
                self.panel.mensaje(
                    tr("La red cambió con la ventana de turnos abierta: el reparto se aplica "
                    "a la red de ahora."), "info")
        por_subunidad = getattr(dialogo, "unidad", lambda: "sector")() == "subunidad"
        if por_subunidad:
            mapa = mapa_su
        self.plan_turnos = plan
        self._mapa_turnos = dict(mapa)
        # se guarda en el proyecto: al abrirlo otra vez, el cálculo lo rehace
        self._guardar_turnos()
        self._turnos_a_la_agronomia(dialogo, plan)
        # un reparto nuevo deja sin valor la ADT de los turnos anteriores
        self._redes_turnos = []
        self._adt_turnos = []

        if capa is not None:
            cuantos, msgs = turnos_gis.escribir_turnos(
                capa, dialogo.asignacion(),
                turnos_gis.turnos_por_sector(plan) if por_subunidad else None)
            self.panel.mensajes(msgs, "ok" if cuantos else "aviso")
        if por_subunidad:
            # el área regada por cada portalateral lleva su turno y se pinta por él
            capa_su = self._escribir_subunidades(subunidades, formas, plan.asignacion())
            if capa_su is not None and dialogo.pintar_por_turno():
                if turnos_gis.estilo_turnos(capa_su, len(plan.turnos)):
                    self.panel.mensaje(
                        tr("Área regada por portalateral pintada por turno ({len_plan_turnos}).").format(len_plan_turnos=len(plan.turnos)), "ok")
        elif capa is not None and dialogo.pintar_por_turno():
            if turnos_gis.estilo_turnos(capa, len(plan.turnos)):
                self.panel.mensaje(
                    tr("Capa de subunidades pintada por turno ({len_plan_turnos}).").format(len_plan_turnos=len(plan.turnos)), "ok"
                )

        self.panel.mensajes(plan.mensajes)
        if plan.alertas:
            self.panel.mensajes(plan.alertas, "aviso")

        resultados = []
        if dialogo.calcular_por_turno():
            # se guarda con qué se calculó: al recalcular la red, los turnos se
            # rehacen con ella en vez de quedarse con la red de antes
            self._mapa_turnos = dict(mapa)
            resultados = self._calcular_por_turno(red, plan, mapa)
        self.resultados_turnos = resultados
        self.panel.mostrar_resumen(turnos_mod.informe_html(plan, resultados), "turnos")
        self._publicar_turnos()


    def _ventana_no_modal(self, ventana):
        """Abre una ventana sin bloquear el mapa (perfil, revisión, turnos).

        Se guarda una referencia (si no, Python la recoge y se cierra sola) y se
        borra al cerrarla. Un doble de prueba sin `show` se abre como antes.
        """
        if not hasattr(ventana, "show"):
            ventana.exec()
            return ventana
        try:
            from ..compat import qt

            ventana.setModal(False)
            ventana.setAttribute(qt("WA_DeleteOnClose"), True)
        except (AttributeError, RuntimeError, TypeError):
            pass
        vivas = [v for v in getattr(self, "_ventanas_sueltas", []) if vivo(v)]
        vivas.append(ventana)
        self._ventanas_sueltas = vivas
        ventana.show()
        try:
            ventana.raise_()
            ventana.activateWindow()
        except (AttributeError, RuntimeError):
            pass
        return ventana

    def _cerrar_ventanas_sueltas(self):
        """Al descargar el plugin: cierra perfiles, revisión, turnos y diagrama."""
        ventanas = list(getattr(self, "_ventanas_sueltas", []))
        ventanas.append(getattr(self, "_dialogo_diagrama", None))
        for v in ventanas:
            if v is not None and vivo(v):
                try:
                    v.close()
                except RuntimeError:
                    pass
        self._ventanas_sueltas = []
        self._dialogo_diagrama = None

    def _completar_bomba(self, curva):
        """La curva con el rendimiento y el NPSH requerido de su catálogo, si la
        capa o el panel los perdieron (ver `core.bomba.completar_desde_catalogo`)."""
        if curva is None:
            return curva
        try:
            catalogo = self._curvas_para_elegir()[0]
        except Exception:  # noqa: BLE001  sin catálogo, la curva como está
            return curva
        return bomba_mod.completar_desde_catalogo(curva, catalogo)

    def _curva_para_turnos(self):
        """La curva de la bomba del panel, si trae rendimientos; si no, None."""
        try:
            curva = self._completar_bomba(self.panel.curva_bomba())
        except (AttributeError, RuntimeError):
            return None
        return curva if curva is not None and getattr(curva, "rendimientos", None) else None

    def exportar_programa_riego(self):
        """Calcular ▸ Programa de riego: el reparto de turnos en Excel."""
        from qgis.PyQt.QtWidgets import QFileDialog

        from ..core import xlsx as xlsx_mod

        plan = getattr(self, "plan_turnos", None)
        if plan is None and getattr(self, "_turnos_guardados", None):
            # guardados en el proyecto: se rehacen con las capas de ahora
            red = self._construir_red_laxa()
            if red is not None:
                vigentes = self._turnos_vigentes(red)
                plan = vigentes[0] if vigentes else None
        if plan is None or not plan.turnos:
            self.panel.mensaje(
                tr("Todavía no hay turnos: repártalos con Cálculo ▸ Turnos de riego."), "aviso")
            return
        titulo = self._datos_del_proyecto()[0] if hasattr(self, "_datos_del_proyecto") else ""
        hojas = turnos_mod.programa_de_riego(plan, getattr(self, "resultados_turnos", None),
                                             titulo)
        sugerido = (self._nombre_sugerido("programa_riego", ".xlsx")
                    if hasattr(self, "_nombre_sugerido") else "programa_riego.xlsx")
        ruta, _f = QFileDialog.getSaveFileName(self.panel, tr("Guardar el programa de riego"),
                                               sugerido, tr("Libro de Excel (*.xlsx)"))
        if not ruta:
            return
        if not ruta.lower().endswith(".xlsx"):
            ruta += ".xlsx"
        try:
            xlsx_mod.escribir(ruta, hojas)
        except OSError as exc:
            self.panel.mensaje(tr("No se pudo guardar el programa: {exc}").format(exc=exc), "error")
            return
        from datetime import datetime

        self._programa_guardado = datetime.now()
        self._guardar_extras()
        self.panel.mensaje(
            tr("Programa de riego guardado en {ruta}: {len_plan_turnos} turnos, {len_plan_sectores} {plan_palabra}.").format(ruta=ruta, len_plan_turnos=len(plan.turnos), len_plan_sectores=len(plan.sectores), plan_palabra=plan.palabra()), "ok")

    def _capa_subunidades(self):
        """riego_subunidades: la del proyecto o nueva en el GeoPackage de la red."""
        from ..gis import subunidades_capa as su_capa

        capa = su_capa.buscar()
        if capa is not None:
            return capa
        ruta = capas_mod.ruta_gpkg_de(self.capa_nodos) if self.capa_nodos is not None else None
        if ruta is None:
            self.panel.mensaje(
                tr("Las capas de la red no vienen de un GeoPackage: no sé dónde guardar la "
                "capa del área regada por portalateral."), "aviso")
            return None
        epsg = self.capa_nodos.crs().postgisSrid() or 32718
        capa, msgs = capas_mod.asegurar_capa_subunidades(ruta, epsg)
        self.panel.mensajes(msgs)
        if capa is not None:
            su_capa.estilo(capa)
            capas_mod.registrar(None, None, None, extra=[capa])
        return capa

    def _escribir_subunidades(self, unidades, formas, turnos=None):
        from ..gis import subunidades_capa as su_capa

        capa = self._capa_subunidades()
        if capa is None:
            return None
        n, msgs = su_capa.escribir(capa, unidades, formas, turnos)
        self.panel.mensajes(msgs, "ok" if n else "aviso")
        return capa

    @paso_deshacible("Área regada por portalateral")
    def generar_subunidades(self):
        """Fundo y subunidades de riego ▸ Área regada por portalateral, desde la red."""
        from ..gis import lotes as lotes_mod
        from ..gis import subunidades_capa as su_capa

        red = self._construir_red()
        if red is None:
            return
        capa = self._buscar_capa_sectores()
        with self._espera(tr("Dibujando el área regada por cada portalateral…")):
            formas = su_capa.poligonos(red, capa, self._crs_red(),
                                       self.panel.config_portalateral().separacion_laterales)
            unidades, _mapa, sueltos = turnos_gis.leer_subunidades(
                red, capa, self._crs_red(), capa_lotes=lotes_mod.buscar_lotes(), formas=formas)
        if not unidades:
            self.panel.mensaje(
                tr("La red no tiene portalaterales con laterales: dibújelos para calcular el área que riega cada uno."),
                "aviso")
            return
        plan = getattr(self, "plan_turnos", None)
        turnos = plan.asignacion() if plan is not None and getattr(
            plan, "unidad", "") == "subunidad" else None
        capa_su = self._escribir_subunidades(unidades, formas, turnos)
        if capa_su is not None:
            su_capa.estilo(capa_su)
        if sueltos:
            self.panel.mensaje(
                tr("{len_sueltos} emisor(es) cuelgan de la conducción, fuera del área de todo portalateral.").format(len_sueltos=len(sueltos)), "aviso")

    def _calcular_por_turno(self, red, plan, mapa, avisar_critico: bool = True):
        """Un cálculo por turno con la red recortada a las subunidades que riegan."""
        exclusivos = turnos_mod.nodos_exclusivos(red, mapa)
        resultados = []
        redes = []
        self._ajustes_variador = []
        for turno in plan.turnos:
            # lo que riega a la misma hora (turnos de otros fundos) va abierto
            # también: comparten la tubería que tengan en común
            abiertos = list(turno.sectores)
            for otro in plan.turnos:
                if otro.numero in plan.simultaneos(turno.numero):
                    abiertos += otro.sectores
            recorte = turnos_mod.podar(red, abiertos, exclusivos)
            with self._espera(
                tr("Calculando el turno {turno_numero} de {len_plan_turnos} ({len_recorte_nodos} nodos)…").format(turno_numero=turno.numero, len_plan_turnos=len(plan.turnos), len_recorte_nodos=len(recorte.nodos))
            ):
                res = self._resolver_recorte(recorte, turno.numero)
            if res is None:
                continue
            resultados.append(res)
            redes.append((turno.numero, recorte))

        if not redes:
            self.panel.mensaje(
                tr("Ningún turno se pudo calcular. Revise la red con «Verificar red»."),
                "error",
            )
            return resultados

        if self._ajustes_variador:
            from ..core import variador as var_mod
            self.panel.mensaje(
                tr("Con variador, la bomba gira en cada turno lo justo para su ADT: ")
                + var_mod.texto_ajustes(self._ajustes_variador) + ".", "ok")

        # la ADT se calcula después sobre estas mismas redes: el turno que
        # más le pide a la bomba es el que manda el equipo
        self._redes_turnos = redes
        self._adt_turnos = []
        # al lado del GeoPackage: al reabrir el proyecto se reponen sin calcular
        self._guardar_cache_turnos(red, plan, redes, resultados)

        with self._espera(tr("Preparando las capas de cada turno…")):
            creadas, msgs = grupo_mod.publicar_turnos(
                self.capa_nodos, self.capa_tramos, redes
            )
        self.panel.mensajes(msgs, "ok" if creadas else "aviso")

        critico = turnos_mod.turno_critico(resultados)
        if critico is not None and avisar_critico:
            self.panel.mensaje(
                turnos_mod.texto_critico(critico, resultados),
                "ok" if (critico.presion_min or 0.0) > 0 else "aviso",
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
                [tr("Turno {numero}: {e}").format(numero=numero, e=e) for e in errores[:3]], "error"
            )
            return None
        ramificada = recorte.es_ramificada()

        def resolver(r):
            """Una pasada del cálculo; (métricas, motor) o None si no se pudo."""
            if ramificada:
                try:
                    return solver_mod.resolver(r), "interno"
                except solver_mod.RedNoRamificada as exc:
                    self.panel.mensaje(tr("Turno {numero}: {exc}").format(numero=numero, exc=exc), "error")
                    return None
            simulacion = epanet_mod.simular(r)
            if not simulacion.ok:
                self.panel.mensajes(
                    [tr("Turno {numero}: {m}").format(numero=numero, m=m) for m in simulacion.mensajes], "error"
                )
                return None
            return solver_mod.calcular_metricas(r), simulacion.motor

        hecho = resolver(recorte)
        if hecho is None:
            return None
        res, motor = hecho
        if self._con_variador():
            ajustado = self._ajustar_variador(recorte, numero, resolver)
            if ajustado is not None:
                res, motor = ajustado
        resultado = turnos_mod.ResultadoTurno(
            numero=numero,
            presion_min=res.presion_min,
            nodo_critico=res.nodo_critico,
            velocidad_max=turnos_mod.velocidad_max_tuberias(recorte),
            convergio=getattr(res, "convergio", True),
            motor=motor,
        )
        self._exigencia_del_turno(recorte, resultado)
        return resultado

    # ------------------------------------------------------------------
    # resultados por turno guardados junto al GeoPackage
    # ------------------------------------------------------------------

    def _ruta_cache_turnos(self):
        from ..gis import capas as capas_mod

        ruta = capas_mod.ruta_gpkg_de(self.capa_tramos) if self.capa_tramos is not None else None
        return cache_mod.ruta_para(ruta) if ruta else None

    def _ruta_extras(self):
        from ..core import cache_extras
        from ..gis import capas as capas_mod

        ruta = capas_mod.ruta_gpkg_de(self.capa_tramos) if self.capa_tramos is not None else None
        return cache_extras.ruta_para(ruta) if ruta else None

    def _guardar_extras(self):
        """Ventosas y golpe de ariete simulado, al lado del GeoPackage (0.121.0)."""
        from ..core import cache_extras

        try:
            ruta = self._ruta_extras()
            if not ruta or self.red is None:
                return
            estado = {
                "verificacion": getattr(self, "_verificacion", None),
                "presiones": getattr(self, "_presiones_revisadas", None),
                "tiempo_cierre": getattr(self, "_tiempo_cierre_valvula", None),
                "programa": getattr(self, "_programa_guardado", None),
                "memoria": getattr(self, "_memoria_guardada", None),
            }
            datos = cache_extras.a_dict(
                cache_mod.huella(self.red), getattr(self, "_ventosas", None),
                getattr(self, "_transitorios", None), getattr(self, "_transitorio_info", None),
                estado)
            cache_extras.guardar(ruta, datos)
        except Exception:  # noqa: BLE001  guardar es un extra
            silenciado()

    def _restaurar_extras(self, red) -> None:
        """Repone las ventosas y la simulación del ariete guardadas, si son de
        esta red; con variador, los giros de cada turno salen de su bomba."""
        from ..core import cache_extras

        # las válvulas de alivio viven en los parámetros del proyecto: su capa
        # se vuelve a dibujar con la red repuesta
        try:
            if hasattr(self, "_alivios_al_dia") and red is self.red:
                self._alivios_al_dia()
        except Exception:  # noqa: BLE001
            silenciado()

        try:
            if self._con_variador() and not getattr(self, "_ajustes_variador", None):
                from ..core import variador as var_mod

                ajustes = []
                for numero, r in getattr(self, "_redes_turnos", None) or ():
                    bombas = [t for t in r.bombas() if t.bomba is not None]
                    if bombas and bombas[0].velocidad_bomba:
                        b = bombas[0]
                        ajustes.append((f"T{numero}", var_mod.AjusteTurno(
                            velocidad=b.velocidad_bomba,
                            h_ajustada=-b.hf if b.hf is not None else None)))
                self._ajustes_variador = ajustes
        except Exception:  # noqa: BLE001
            silenciado()
        try:
            ruta = self._ruta_extras()
            datos = cache_extras.cargar(ruta, cache_mod.huella(red)) if ruta else None
            if datos is None:
                return
            # lo revisado en la sesión anterior (0.121.1)
            estado = cache_extras.estado_de(datos)
            if "verificacion" in estado and getattr(self, "_verificacion", None) is None:
                self._verificacion = estado["verificacion"]
            if "programa" in estado and getattr(self, "_programa_guardado", None) is None:
                self._programa_guardado = estado["programa"]
            if "memoria" in estado and getattr(self, "_memoria_guardada", None) is None:
                self._memoria_guardada = estado["memoria"]
            if "tiempo_cierre" in estado and not getattr(self, "_tiempo_cierre_valvula", None):
                self._tiempo_cierre_valvula = estado["tiempo_cierre"]
            if "presiones" in estado and getattr(self, "_presiones_revisadas", None) is None:
                self._presiones_revisadas = estado["presiones"]
                # y su informe, rehecho con la red repuesta, sin traerlo al frente
                try:
                    self._informe_presiones(red, self._tiempo_cierre(), avisar=False)
                    self._presiones_revisadas = estado["presiones"]
                except Exception:  # noqa: BLE001  el informe es un extra
                    silenciado()
            ventosas = cache_extras.ventosas_de(datos)
            if ventosas is not None and getattr(self, "_ventosas", None) is None:
                self._ventosas = ventosas
                try:
                    from ..gis import ventosas as ven_gis

                    c = ven_gis.capa(ventosas, ven_gis.epsg_de(self.capa_tramos))
                    if c is not None:
                        ven_gis.publicar(c)
                except Exception:  # noqa: BLE001  la capa es un extra
                    silenciado()
            transitorios = cache_extras.transitorios_de(datos)
            if transitorios and not getattr(self, "_transitorios", None):
                info = cache_extras.info_de(datos) or {}
                self._transitorios = transitorios
                self._transitorio_info = info or None
                peor = info.get("peor")
                self._transitorio = transitorios.get(peor) or next(iter(transitorios.values()))
        except Exception:  # noqa: BLE001  reponer es un extra
            silenciado()

    def _guardar_cache_turnos(self, red, plan, redes, resultados):
        try:
            ruta = self._ruta_cache_turnos()
            if not ruta or plan is None:
                return
            motores = sorted({getattr(r, "motor", "") for r in resultados or () if r is not None} - {""})
            externos = [m for m in motores if m != "interno"]
            etiqueta = ("EPANET · " + ", ".join(externos)) if externos else tr("solver interno")
            datos = cache_mod.a_dict(cache_mod.huella(red), plan.asignacion(), etiqueta,
                                     redes, resultados)
            cache_mod.guardar(ruta, datos)
        except Exception as exc:  # noqa: BLE001  guardar es un extra: el cálculo vale igual
            self.panel.mensaje(tr("No se pudieron guardar los resultados de los turnos: {exc}").format(exc=exc), "aviso")

    def restaurar_turnos(self, avisar: bool = True) -> bool:
        """Repone el último cálculo por turnos sin volver a calcular.

        Solo si la red y el reparto son los mismos con que se calculó
        (`cache_turnos.huella`). Rehace las capas de cada turno, el resumen, la
        ADT y la pestaña Bomba. Devuelve si repuso algo.
        """
        if getattr(self, "_redes_turnos", None) or self._tarea_calculo is not None:
            return False
        # al abrir un proyecto sin red (uno que no es de riego) no hay nada que
        # recuperar ni de qué avisar: se busca sin mensaje
        if not vivo(self.panel) or not self._localizar_capas():
            return False
        ruta = self._ruta_cache_turnos()
        datos = cache_mod.cargar(ruta) if ruta else None
        if datos is None:
            self._limpiar_turnos_vacios()
            return False
        with self._espera(tr("Recuperando los resultados de los turnos…")):
            red = self._construir_red_laxa()
            if red is None:
                return False
            vigentes = self._turnos_vigentes(red)
            if vigentes is None:
                self._limpiar_turnos_vacios()
                return False
            plan, mapa = vigentes
            sirve, motivo = cache_mod.vale_para(datos, cache_mod.huella(red), plan.asignacion())
            if not sirve:
                self._limpiar_turnos_vacios()
                if avisar:
                    self.panel.mensaje(
                        tr("Los resultados guardados de los turnos no se usan: {motivo}. Vuelva a calcular para tenerlos.").format(motivo=motivo), "info")
                return False
            exclusivos = turnos_mod.nodos_exclusivos(red, mapa)
            por_numero = {t.get("numero"): t for t in datos.get("turnos") or []}
            redes, resultados = [], []
            for turno in plan.turnos:
                abiertos = list(turno.sectores)
                for otro in plan.turnos:
                    if otro.numero in plan.simultaneos(turno.numero):
                        abiertos += otro.sectores
                guardado = por_numero.get(turno.numero)
                if guardado is None:
                    return False
                recorte = turnos_mod.podar(red, abiertos, exclusivos)
                cache_mod.aplicar(recorte, guardado)
                redes.append((turno.numero, recorte))
                res = cache_mod.resultado_de(guardado, turnos_mod.ResultadoTurno)
                if res is None:
                    m = solver_mod.calcular_metricas(recorte)
                    res = turnos_mod.ResultadoTurno(
                        numero=turno.numero, presion_min=m.presion_min,
                        nodo_critico=m.nodo_critico,
                        velocidad_max=turnos_mod.velocidad_max_tuberias(recorte))
                    self._exigencia_del_turno(recorte, res)
                resultados.append(res)
            if not cache_mod.completo(datos, redes):
                self._limpiar_turnos_vacios()
                return False
            self.red = red
            self._redes_turnos = redes
            self._adt_turnos = []
            self.resultados_turnos = resultados
            simultaneo = sum(t.caudal_ls for t in plan.turnos)
            comp = turnos_mod.componer(red, redes, resultados, plan, simultaneo)
            self.res_solver = solver_mod.calcular_metricas(red)
            self.res_solver.caudal_total_m3s = comp.caudal_max_turno_ls / 1000.0
            self._composicion_turnos = comp
            grupo_mod.publicar_turnos(self.capa_nodos, self.capa_tramos, redes)
            self._restaurar_extras(red)
        fecha = str(datos.get("fecha") or "").replace("T", " ")[:16]
        etiqueta = (tr("{datos_get_etiqueta} · por turnos (crítico T{comp_turno_critico})").format(datos_get_etiqueta=datos.get('etiqueta') or 'cálculo guardado', comp_turno_critico=comp.turno_critico))
        self._etiqueta_motor = etiqueta
        try:
            from datetime import datetime
            self._calculo_hecho = (datetime.fromisoformat(datos.get("fecha")), etiqueta)
        except (TypeError, ValueError):
            self._anotar_calculo(etiqueta)
        try:
            self.panel.mostrar_resumen(
                self._cabecera_turnos(comp)
                + res_mod.resumen_html(red, self.res_solver, self.res_adt, etiqueta))
            self._publicar_calculo(red, etiqueta + tr(" · guardado el {fecha}").format(fecha=fecha))
            self.panel.mostrar_resumen(turnos_mod.informe_html(plan, resultados), "turnos")
            self._publicar_turnos()
            self.calcular_adt()
        except Exception:  # noqa: BLE001  el resumen no impide usar los turnos repuestos
            silenciado()
            pass
        self.refrescar_estado()
        if avisar:
            self.panel.mensaje(
                tr("Resultados de los {len_redes} turnos recuperados del cálculo del {fecha}: la red no cambió, no hace falta volver a calcular.").format(len_redes=len(redes), fecha=fecha), "ok")
        refrescar_pres = getattr(self, "_pres_tras_calculo", None)
        if refrescar_pres is not None:
            refrescar_pres()
        return True

    def _restaurar_turnos_seguro(self):
        """Para el temporizador de abrir el proyecto: nada de esto puede romper la apertura."""
        try:
            self.restaurar_turnos()
        except Exception as exc:  # noqa: BLE001
            try:
                self.panel.mensaje(tr("No se pudieron recuperar los turnos guardados: {exc}").format(exc=exc), "aviso")
            except Exception:  # noqa: BLE001
                silenciado()
                pass

    def _limpiar_turnos_vacios(self):
        """Quita el grupo «Turnos de riego» si quedó con capas en memoria vacías.

        Son vistas en memoria: el proyecto las guarda pero vuelven sin elementos,
        y un grupo de capas vacías confunde (parece que el turno no tiene red).
        """
        grupo = grupo_mod.buscar_grupo(grupo_mod.NOMBRE_GRUPO_TURNOS)
        if grupo is None:
            return
        capas = [n.layer() for n in grupo.findLayers()]
        try:
            vacias = bool(capas) and all(c is not None and c.providerType() == "memory"
                                         and c.featureCount() == 0 for c in capas)
        except (RuntimeError, AttributeError):
            vacias = False
        if vacias:
            grupo_mod.quitar_grupo(grupo_mod.NOMBRE_GRUPO_TURNOS)
            self.panel.mensaje(
                tr("Se quitó el grupo «Turnos de riego»: sus capas vuelven vacías al abrir el "
                "proyecto. Calcule por turnos para rehacerlas."), "info")

    def _con_variador(self) -> bool:
        """Diseño ▸ Bomba ▸ «Con variador»: cada turno a la velocidad justa."""
        chk = getattr(self.panel, "chk_variador", None)
        try:
            return bool(chk is not None and chk.isChecked())
        except RuntimeError:
            return False

    def _ajustar_variador(self, recorte, numero: int, resolver):
        """Con variador: la bomba del turno gira lo justo para su ADT.

        Devuelve (métricas, motor) del último cálculo, o None si no hubo nada
        que ajustar (sin bomba con curva, sin ADT). El ajuste queda en
        `_ajustes_variador` para el informe y para la energía.
        """
        from ..core import variador as var_mod

        bombas = [t for t in recorte.bombas() if t.bomba is not None and not t.bomba.vacia]
        if not bombas:
            return None
        ultimo = {}

        def adt_de(r):
            try:
                return adt_mod.calcular_adt(r, **self._parametros_adt())
            except Exception:  # noqa: BLE001 - sin datos de bombeo, sin ajuste
                silenciado()
                return None

        def otra_vez(r):
            hecho = resolver(r)
            if hecho is not None:
                ultimo["res"] = hecho
            return hecho is not None

        aj = var_mod.ajustar_al_turno(recorte, bombas[0].id, adt_de, otra_vez)
        if not hasattr(self, "_ajustes_variador") or self._ajustes_variador is None:
            self._ajustes_variador = []
        self._ajustes_variador = [x for x in self._ajustes_variador if x[0] != f"T{numero}"]
        self._ajustes_variador.append((f"T{numero}", aj))
        if aj.aviso:
            self.panel.mensaje(tr("Turno {numero}, variador: {aj_aviso}.").format(numero=numero, aj_aviso=aj.aviso), "aviso")
        return ultimo.get("res")

    def _exigencia_del_turno(self, recorte, resultado):
        """Caudal, margen de presión y ADT del turno: con eso se elige el crítico.

        El crítico es el que más le pide al cabezal (caudal por ADT), no el de
        menor presión a secas: un emisor que pide menos presión puede quedar
        más bajo sin ser el que manda.
        """
        resultado.caudal_ls = 1000.0 * sum(
            (n.caudal_emitido_m3s or 0.0) for n in recorte.nodos.values() if n.es_consumo)
        try:
            resultado.margen_min, resultado.nodo_margen = adt_mod.margen_minimo(recorte)
        except Exception:  # noqa: BLE001 - sin margen, se compara la presión
            silenciado()
            pass
        try:
            a = adt_mod.calcular_adt(recorte, **self._parametros_adt())
        except Exception:  # noqa: BLE001 - sin datos de bombeo, sin ADT
            silenciado()
            return
        if a.adt and a.adt > 0 and a.caudal_m3s and a.caudal_m3s > 0:
            resultado.adt, resultado.nodo_adt = a.adt, a.nodo_critico or ""
            resultado.caudal_ls = a.caudal_ls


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


    def _dias_del_ciclo(self) -> int:
        """El intervalo entre riegos del diseño agronómico, en días enteros."""
        datos = getattr(self, "_datos_agronomia", None)
        try:
            return max(1, int(round(float(getattr(datos, "intervalo", 1) or 1))))
        except (TypeError, ValueError):
            return 1

    def _turnos_a_la_agronomia(self, dialogo, plan) -> bool:
        """El diseño agronómico toma los turnos (y la jornada) del reparto aplicado.

        Si el reparto tiene tantos turnos como caben en la jornada, el diseño
        vuelve a «los que quepan»; si no, se quedan fijados. Con turnos por
        fundo no se toca: cada fundo tiene los suyos y el diseño es uno solo."""
        from dataclasses import replace as _replace

        from ..core import agronomia as agro_mod

        datos = getattr(self, "_datos_agronomia", None)
        res = getattr(self, "res_agronomia", None)
        if datos is None or res is None or not getattr(res, "ok", False) or plan is None:
            return False
        try:
            if dialogo.por_lote():
                return False
        except (AttributeError, RuntimeError):
            pass
        n = len(plan.turnos)
        try:
            jornada = float(dialogo.spn_jornada.value())
        except (AttributeError, RuntimeError):
            jornada = float(datos.jornada)
        if n <= 0:
            return False
        nuevos = _replace(datos, jornada=jornada)
        caben = agro_mod.calcular(_replace(nuevos, turnos_fijos=0))
        nuevos.turnos_fijos = 0 if caben.turnos == n else n
        if (nuevos.turnos_fijos == int(getattr(datos, "turnos_fijos", 0) or 0)
                and abs(jornada - float(datos.jornada)) <= 0.05):
            return False
        r = agro_mod.calcular(nuevos)
        if not r.ok:
            return False
        cambios = []
        if r.turnos != res.turnos:
            cambios.append(f"{r.turnos} turnos (eran {res.turnos})")
        if abs(jornada - float(datos.jornada)) > 0.05:
            cambios.append(tr("jornada de {jornada:g} h (era {float_datos_jornad:g} h)").format(jornada=jornada, float_datos_jornad=float(datos.jornada)))
        self._datos_agronomia = nuevos
        self.res_agronomia = r
        if cambios:
            self.panel.mensaje(
                tr("Diseño agronómico actualizado con el reparto: ") + ", ".join(cambios)
                + tr(". Superficie por turno {r_area_por_turno:.2f} ha, caudal del turno {r_caudal_por_turno:.2f} L/s.").format(r_area_por_turno=r.area_por_turno, r_caudal_por_turno=r.caudal_por_turno), "ok")
        for a in r.alertas:
            if "turnos fijados" in a:
                self.panel.mensaje(a, "aviso")
        try:
            self.refrescar_estado()
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        return True

    def _agronomia_para_turnos(self) -> dict:
        """Jornada, turnos, horas por turno e intervalo del diseño agronómico
        aceptado; vacío si no lo hay."""
        res = getattr(self, "res_agronomia", None)
        datos = getattr(res, "datos", None) if res is not None else None
        if res is None or not getattr(res, "ok", False) or datos is None:
            return {}
        return {"jornada": float(getattr(datos, "jornada", 0) or 0),
                "turnos": int(getattr(res, "turnos", 0) or 0),
                "tiempo": float(getattr(res, "tiempo_riego", 0) or 0),
                "intervalo": float(getattr(datos, "intervalo", 0) or 0)}

    def _jornada(self) -> float:
        """La del diseño agronómico aceptado; si no hay, la de los parámetros."""
        jornada = self._agronomia_para_turnos().get("jornada", 0.0)
        if jornada and jornada > 0:
            return float(jornada)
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
        try:
            self._sincronizar_cabezal(red)
        except Exception as exc:  # noqa: BLE001 - el cálculo sigue con la de antes
            self.panel.mensaje(tr("No se pudo poner al día el cabezal en la red: {exc}").format(exc=exc), "aviso")
        # con turnos, la red con todas las subunidades abiertas no se riega
        # nunca: simularla era tiempo perdido (y la mitad del cálculo)
        if self._turnos_vigentes(red) is not None and self._calcular_solo_turnos(red, motor):
            return
        self._correr_red_entera(red, motor)

    def _calcular_solo_turnos(self, red, motor: str) -> bool:
        """Calcula los turnos sin simular antes la red entera. False si no pudo
        (y entonces se calcula la red entera, como antes de la 0.76.0)."""
        if motor == "interno" and not red.es_ramificada():
            self.panel.mensaje(
                tr("La red tiene mallas: el solver interno no la resuelve. "
                "Use el botón de EPANET."), "error")
            return True
        plan = getattr(self, "plan_turnos", None)
        n_turnos = len(plan.turnos) if plan is not None else 0
        self.panel.mensaje(
            tr("Con {n_turnos} turnos se calcula turno por turno; la red con todas las subunidades abiertas a la vez, que no se riega nunca, ya no se simula.").format(n_turnos=n_turnos), "info")
        adt_despues = getattr(self, "_adt_tras_calculo", False)
        self._adt_tras_calculo = False
        self._composicion_turnos = None
        comp = self._componer_por_turnos(red)
        if comp is None:
            self.panel.mensaje(
                tr("No se pudieron calcular los turnos: se calcula la red entera."), "aviso")
            self._adt_tras_calculo = adt_despues
            return False
        if motor == "interno":
            etiqueta = tr("solver interno")
        else:
            info = epanet_mod.detectar_motor()
            version = epanet_mod.version_del_motor(info.clase)
            etiqueta = (f"EPANET {version} · " if version else "EPANET · ") + \
                f"{info.clase} · {red.modelo_demanda_efectivo()}"
        motores = sorted({getattr(r, "motor", "") for r in self.resultados_turnos or ()} - {""})
        if motores and motores != [motor]:
            etiqueta += tr(" (turnos: ") + ", ".join(motores) + ")"
        self._cerrar_analisis(red, etiqueta, comp=comp)
        if adt_despues:
            self.calcular_adt()
        return True

    def _correr_red_entera(self, red, motor: str):
        n = len(red.nodos)
        if motor == "interno":
            if not red.es_ramificada():
                self.panel.mensaje(
                    tr("La red tiene mallas: el solver interno no la resuelve. "
                    "Use el botón de EPANET."),
                    "error",
                )
                return
            try:
                with self._espera(tr("Calculando {n} nodos con el solver interno…").format(n=n)):
                    self.res_solver = solver_mod.resolver(red)
            except solver_mod.RedNoRamificada as exc:
                self.panel.mensaje(str(exc), "error")
                return
            if self._turnos_vigentes(red) is not None:
                self.panel.mensaje(
                    tr("Solver interno: la red entera, con todas las subunidades abiertas a la vez, pide {res_solver_caudal:.1f} L/s. Con turnos no es una condición de operación: se calcula turno por turno.").format(res_solver_caudal=self.res_solver.caudal_total_m3s * 1000.0),
                    "info")
            else:
                self.panel.mensajes(self.res_solver.mensajes)
                self.panel.mensaje(
                    tr("Solver interno: {res_solver_iteraci} iteraciones, presión mínima {res_solver_presion:.2f} m en {res_solver_nodo_cr}.").format(res_solver_iteraci=self.res_solver.iteraciones, res_solver_presion=self.res_solver.presion_min, res_solver_nodo_cr=self.res_solver.nodo_critico),
                    "ok" if self.res_solver.convergio else "aviso",
                )
                self._avisar_divergencia(self.res_solver)
        else:
            info = epanet_mod.detectar_motor()
            if red.modelo_demanda_efectivo() == "PDA" and info.clase == "cli":
                self.panel.mensaje(
                    tr("El modelo PDA necesita EPANET 2.2 o posterior. Si su ejecutable "
                    "es anterior, ignorará la opción y calculará por demanda (DDA)."),
                    "aviso",
                )
            if self._tarea_calculo is not None:
                self.panel.mensaje(
                    tr("Ya hay un cálculo con EPANET en curso: espere a que termine "
                    "(se ve en la barra de tareas de QGIS, abajo a la derecha)."),
                    "aviso",
                )
                return
            aviso = tr("Calculando {n} nodos con EPANET ({info_clase})…").format(n=n, info_clase=info.clase)
            if info.clase == "wntr":
                aviso += (
                    tr(" La primera vez puede tardar bastante: wntr arrastra pandas y "
                    "scipy.")
                )
            terminar = functools.partial(self._al_terminar_epanet, red)
            descripcion = tr("AGROFT Riego: EPANET, {n} nodos").format(n=n)
            if tareas_mod.hay_gestor():
                self.panel.mensaje(
                    aviso + tr(" Corre en segundo plano: puede seguir usando QGIS."), "info"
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

        self._cerrar_analisis(red, tr("solver interno"))


    def _al_terminar_epanet(self, red, resultado, error=None):
        """Lo que sigue al cálculo con EPANET, ya en el hilo de la interfaz."""
        self._tarea_calculo = None
        # se lee y se apaga aquí: si el cálculo falla, no queda pendiente para el siguiente
        adt_despues = getattr(self, "_adt_tras_calculo", False)
        self._adt_tras_calculo = False
        if self._descargado or not vivo(self.panel):
            return
        if error is not None:
            self.panel.mensaje(tr("El cálculo con EPANET se interrumpió: {error}").format(error=error), "error")
            return
        if red is not self.red:
            # mientras corría se lanzó otro análisis: este ya no es el vigente
            return
        por_turnos = self._turnos_vigentes(red) is not None
        if not por_turnos or not resultado.ok:
            self.panel.mensajes(resultado.mensajes)
        if not resultado.ok:
            self.panel.mensaje(
                tr("EPANET ({resultado_motor}) no completó la simulación.").format(resultado_motor=resultado.motor), "error"
            )
            return
        # las mismas métricas que el solver interno, para que los dos
        # informes sean comparables
        self.res_solver = solver_mod.calcular_metricas(red)
        version = epanet_mod.version_del_motor(resultado.motor)
        if por_turnos:
            # lo que valga lo dicen los turnos (en _cerrar_analisis)
            self.panel.mensaje(
                tr("Simulación con {resultado_motor}").format(resultado_motor=resultado.motor)
                + (f" (EPANET {version})" if version else "")
                + tr(": la red entera, con todas las subunidades abiertas a la vez, pide {res_solver_caudal:.1f} L/s. Con turnos no es una condición de operación: se calcula turno por turno.").format(res_solver_caudal=self.res_solver.caudal_total_m3s * 1000.0), "info")
        else:
            self.panel.mensajes(self.res_solver.mensajes)
            self._avisar_divergencia(self.res_solver)
            self.panel.mensaje(
                tr("Simulación con {resultado_motor}").format(resultado_motor=resultado.motor)
                + (f" (EPANET {version})" if version else "")
                + tr(": presión mínima {res_solver_presion:.2f} m en {res_solver_nodo_cr}.").format(res_solver_presion=self.res_solver.presion_min, res_solver_nodo_cr=self.res_solver.nodo_critico),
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
        if adt_despues:
            # se acaba de insertar la bomba: la ADT dice dónde trabaja
            self.calcular_adt()


    # ------------------------------------------------------------------
    # DDA contra PDA
    # ------------------------------------------------------------------

    def comparar_modelos(self):
        """La red en DDA y en PDA, con lo que deja de entregar por subunidad."""
        info = epanet_mod.detectar_motor()
        if not info.disponible:
            self.panel.mensaje(
                tr("Comparar DDA y PDA necesita EPANET: el solver interno ya calcula "
                "siempre dependiente de la presión. ") + info.detalle,
                "error",
            )
            return
        if self._tarea_calculo is not None:
            self.panel.mensaje(
                tr("Ya hay un cálculo con EPANET en curso: espere a que termine."), "aviso"
            )
            return
        self._guardar_ediciones_pendientes(tr("antes de comparar"))
        red = self._construir_red()
        if red is None:
            return
        _tramos, sector_nodo = self._sectores_de_capas()
        vigentes = self._turnos_vigentes(red)
        if vigentes is not None:
            # con turnos, cada turno con sus subunidades: todo abierto pediría la
            # suma de los turnos a una bomba hecha para uno
            plan, mapa = vigentes
            trabajo = functools.partial(
                comparar_mod.comparar_por_turnos, red, epanet_mod.simular, sector_nodo,
                plan, mapa)
        else:
            trabajo = functools.partial(
                comparar_mod.comparar, red, epanet_mod.simular, sector_nodo
            )
        # si el proyecto se cierra mientras corre, el resultado ya no es suyo
        self._proyecto_de_la_comparacion = getattr(self, "_generacion_proyecto", 0)
        aviso = (tr("Calculando los {len_vigentes_0_tur} turnos dos veces, en DDA y en PDA…").format(len_vigentes_0_tur=len(vigentes[0].turnos))
                 if vigentes is not None else
                 tr("Calculando {len_red_nodos} nodos dos veces, en DDA y en PDA…").format(len_red_nodos=len(red.nodos)))
        descripcion = tr("AGROFT Riego: DDA contra PDA")
        if tareas_mod.hay_gestor():
            self.panel.mensaje(aviso + tr(" Corre en segundo plano."), "info")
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
            self.panel.mensaje(tr("La comparación se interrumpió: {error}").format(error=error), "error")
            return
        if getattr(self, "_proyecto_de_la_comparacion", 0) != getattr(
            self, "_generacion_proyecto", 0
        ):
            return
        if not resultado.ok:
            self.panel.mensajes(resultado.mensajes, "error")
            return
        self._comparacion = resultado
        por_turnos = hasattr(resultado, "por_turno")
        titulo = tr("<h3>DDA contra PDA, por turno</h3>") if por_turnos else tr("<h3>DDA contra PDA</h3>")
        nota = "" if por_turnos else (
            tr("<p><small>Sin turnos repartidos: se comparó la red con todas las subunidades "
            "abiertas a la vez.</small></p>"))
        self.panel.mostrar_resumen(titulo + comparar_mod.tabla_html(resultado) + nota,
                                   "verificaciones")
        self.panel.mensajes(resultado.mensajes, "ok" if resultado.holgada else "aviso")

    def _hay_turnos_en_la_capa(self) -> bool:
        """¿Alguna subunidad de la capa tiene algo en el campo «turno»?"""
        try:
            capa = self._buscar_capa_sectores()
            if capa is None or capa.fields().indexOf(turnos_gis.CAMPO_TURNO) < 0:
                return False
            return any(str(f[turnos_gis.CAMPO_TURNO] or "").strip() not in ("", "NULL")
                       for f in capa.getFeatures())
        except Exception:  # noqa: BLE001
            silenciado()
            return False

    def _leer_unidades_de_riego(self, red, capa):
        """Lo que reparte *Turnos de riego*, con los turnos que ya traen las capas.

        (sectores, mapa, fuera, subunidades, mapa_su, sueltos, formas).
        """
        from ..gis import lotes as lotes_mod
        from ..gis import subunidades_capa as su_capa

        capa_lotes = lotes_mod.buscar_lotes()
        sectores, mapa, fuera = turnos_gis.leer_sectores(
            capa, red, self._crs_red(), tiempo_h=self._tiempo_de_riego(),
            capa_lotes=capa_lotes,
        )
        try:
            formas = su_capa.poligonos(red, capa, self._crs_red(),
                                       self.panel.config_portalateral().separacion_laterales)
        except Exception:  # noqa: BLE001 - sin formas, el área se estima
            formas = {}
        subunidades, mapa_su, sueltos = turnos_gis.leer_subunidades(
            red, capa, self._crs_red(), tiempo_h=self._tiempo_de_riego(),
            capa_lotes=capa_lotes, formas=formas,
        )
        # los turnos que ya estén en las capas (quizá editados a mano en QGIS)
        try:
            turnos_gis.leer_turnos_de_unidades(subunidades, su_capa.buscar(), capa)
        except Exception:  # noqa: BLE001 - sin ellos, se reparte como siempre
            silenciado()
            pass
        return sectores, mapa, fuera, subunidades, mapa_su, sueltos, formas

    def _turnos_de_la_capa(self, red):
        """Rehace los turnos sin diálogo: los guardados en el proyecto o, si no
        hay, los del campo «turno» de las capas.

        Los turnos repartidos se guardan en el proyecto (desde la 0.74.0) con
        su horario y sus opciones; al abrirlo de nuevo, el primer cálculo los
        rehace con las subunidades de las capas. Si una unidad no está en lo
        guardado (se dibujó después), toma el turno de su campo. Sin nada
        guardado se leen los de la capa, como desde la 0.69.3. Devuelve
        (plan, mapa) o None.
        """
        guardados = getattr(self, "_turnos_guardados", None) or None
        if guardados is None and not self._hay_turnos_en_la_capa():
            return None
        capa = self._buscar_capa_sectores()
        if capa is None:
            return None
        try:
            with self._espera(tr("Leyendo los turnos del proyecto…")):
                (sectores, mapa, fuera, subunidades, mapa_su, sueltos,
                 _formas) = self._leer_unidades_de_riego(red, capa)
        except Exception as exc:  # noqa: BLE001
            self.panel.mensaje(tr("No se pudieron leer los turnos ({exc}).").format(exc=exc), "aviso")
            return None
        unidad = (guardados or {}).get("unidad")
        if unidad not in ("sector", "subunidad"):
            unidad = "subunidad" if len(subunidades) > 1 else "sector"
        if unidad == "subunidad":
            lista, mapa_u, sin = subunidades, mapa_su, sueltos
        else:
            lista, mapa_u, sin = sectores, mapa, fuera
        de_la_capa = {u.id: int(getattr(u, "turno", 0) or 0) for u in lista}
        origen = tr("del campo «turno» de la capa")
        asignacion = dict(de_la_capa)
        if guardados:
            guardada = {str(k): int(v) for k, v in (guardados.get("asignacion") or {}).items()
                        if isinstance(v, (int, float)) and not isinstance(v, bool)}
            casan = [u for u in de_la_capa if u in guardada]
            if guardada and len(casan) >= 0.98 * len(de_la_capa):
                # lo guardado rellena; lo que el campo «turno» tenga escrito manda,
                # porque es lo que el usuario puede haber editado a mano en QGIS
                a_mano = sum(1 for u in casan if de_la_capa[u] > 0
                             and de_la_capa[u] != guardada[u])
                for u in casan:
                    if de_la_capa[u] <= 0:
                        asignacion[u] = guardada[u]
                origen = tr("guardados en el proyecto") + (
                    tr(" ({a_mano} cambiados a mano en el campo «turno»)").format(a_mano=a_mano) if a_mano else "")
            elif guardada:
                self.panel.mensaje(
                    tr("Los turnos guardados en el proyecto son de otras subunidades (casan {len_casan} de {len_de_la_capa}): se usan los del campo «turno».").format(len_casan=len(casan), len_de_la_capa=len(de_la_capa)),
                    "aviso")
        con = sum(1 for n in asignacion.values() if n > 0)
        if not con or len(set(n for n in asignacion.values() if n > 0)) < 2:
            return None
        opciones = guardados or {}

        def numero(clave, defecto):
            v = opciones.get(clave)
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) \
                else defecto

        plan = turnos_mod.planificar(
            lista, asignacion=asignacion,
            caudal_max=numero("caudal_max", self._caudal_disponible(red)),
            jornada=numero("jornada", self._jornada()),
            hora_inicio=numero("hora_inicio", 5.0),
            tiempo_cambio=numero("tiempo_cambio", self._tiempo_de_cambio()),
            emisores_sin_sector=sin,
            dias=int(numero("dias", self._dias_del_ciclo())),
            por_lote=bool(opciones.get("por_lote", False)),
            unidad=unidad)
        if len(plan.turnos) < 2:
            return None
        self.plan_turnos, self._mapa_turnos = plan, dict(mapa_u)
        self._redes_turnos, self._adt_turnos = [], []
        self._guardar_turnos()
        self.panel.mensaje(
            tr("Turnos {origen}: {con} de {len_asignacion} unidades en {len_plan_turnos} turnos. Los resultados son por turnos; «Turnos de riego» los cambia.").format(origen=origen, con=con, len_asignacion=len(asignacion), len_plan_turnos=len(plan.turnos)), "info")
        return plan, self._mapa_turnos

    def _guardar_turnos(self):
        """Lo que hay que guardar en el proyecto para rehacer el reparto."""
        plan = getattr(self, "plan_turnos", None)
        if plan is None:
            return
        self._turnos_guardados = turnos_mod.a_guardar(plan)
        programar = getattr(self, "_programar_guardado", None)
        if programar is not None:
            programar()

    def _caudales_de_diseno_por_turnos(self, red):
        """El caudal de diseño por tramo con los turnos vigentes; None sin turnos."""
        vigentes = self._turnos_vigentes(red)
        if vigentes is None:
            return None
        plan, mapa = vigentes
        try:
            return turnos_mod.caudales_por_turnos(red, plan, mapa)
        except Exception as exc:  # noqa: BLE001
            self.panel.mensaje(tr("No se pudieron usar los turnos para el caudal de diseño ({exc}); se usó la red entera.").format(exc=exc), "aviso")
            return None

    def _turnos_vigentes(self, red, leer_capa: bool = True):
        """(plan, mapa) si hay turnos repartidos que casan con la red; si no, None."""
        plan = getattr(self, "plan_turnos", None)
        mapa = getattr(self, "_mapa_turnos", None)
        if plan is None and leer_capa:
            leidos = self._turnos_de_la_capa(red)
            if leidos is not None:
                plan, mapa = leidos
        if plan is None or not mapa or len(getattr(plan, "turnos", []) or []) < 2:
            return None
        faltan = [n for n in mapa if n not in red.nodos]
        if len(faltan) > 0.02 * len(mapa):
            return None
        return plan, mapa

    def _componer_por_turnos(self, red):
        """Calcula los turnos y pone sus resultados en la red. None sin turnos."""
        vigentes = self._turnos_vigentes(red)
        if vigentes is None:
            return None
        plan, mapa = vigentes
        simultaneo = sum((n.caudal_emitido_m3s or 0.0) for n in red.nodos.values()
                         if n.es_consumo) * 1000.0
        if simultaneo <= 0:
            # sin simular la red entera: la suma de los turnos (cada unidad, una vez)
            simultaneo = sum(t.caudal_ls for t in plan.turnos)
        self.panel.mensaje(
            tr("Calculando los {len_plan_turnos} turnos: los resultados son los de cada turno.").format(len_plan_turnos=len(plan.turnos)),
            "info")
        # el turno crítico lo dice el mensaje de abajo, una sola vez
        resultados = self._calcular_por_turno(red, plan, mapa, avisar_critico=False)
        redes = getattr(self, "_redes_turnos", None) or []
        if not redes:
            return None
        self.resultados_turnos = resultados
        comp = turnos_mod.componer(red, redes, resultados, plan, simultaneo)
        self.res_solver = solver_mod.calcular_metricas(red)
        # la tarjeta de caudal: el del turno que más lleva, no la suma de todos
        self.res_solver.caudal_total_m3s = comp.caudal_max_turno_ls / 1000.0
        self._composicion_turnos = comp
        self.panel.mensajes(self.res_solver.mensajes)
        texto = (
            tr("Resultados por turnos ({comp_turnos}): cada subunidad con la presión y el caudal de su turno; la conducción, con el turno que más caudal le hace pasar.").format(comp_turnos=comp.turnos))
        if comp.critico is not None:
            texto += " " + turnos_mod.texto_critico(comp.critico, resultados)
        texto += (tr(" {turnos_mod_texto_c}; todas a la vez serían {comp_caudal_simult:.1f} L/s, que no se riega nunca.").format(turnos_mod_texto_c=turnos_mod.texto_caudal_turnos(plan), comp_caudal_simult=comp.caudal_simultaneo_ls))
        if comp.sin_turno:
            texto += tr(" {comp_sin_turno} emisor(es) sin turno: no riegan y quedan sin resultado.").format(comp_sin_turno=comp.sin_turno)
        self.panel.mensaje(
            texto, "ok" if comp.presion_min is not None and comp.presion_min > 0 else "aviso")
        return comp

    def _cabecera_turnos(self, comp) -> str:
        """El aviso de arriba del resumen cuando los resultados son por turnos."""
        if comp is None:
            return ""
        # una tabla de una celda: el QTextBrowser no pinta borde ni fondo en un <div>
        partes = ['<table width="100%" cellspacing="0" cellpadding="6" border="1" '
                  'style="border-color:#fca5a5;margin-bottom:6px"><tr>'
                  '<td style="background-color:#fef2f2;color:#1f2937">',
                  tr("<b>Resultados por turnos ({comp_turnos})</b>: cada subunidad con su turno; la conducción, con el de más caudal.<br>").format(comp_turnos=comp.turnos)]
        if comp.critico is not None:
            todos = getattr(self, "resultados_turnos", None) or [comp.critico]
            partes.append('<span style="color:#b91c1c">★ '
                          + turnos_mod._escapar_html_critico(comp.critico, todos)
                          + "</span><br>")
        plan = getattr(self, "plan_turnos", None)
        caudal = (turnos_mod.texto_caudal_turnos(plan) if plan is not None else
                  tr("El turno de más caudal es T{comp_turno_caudal} con {comp_caudal_max_tu:.1f} L/s").format(comp_turno_caudal=comp.turno_caudal_max, comp_caudal_max_tu=comp.caudal_max_turno_ls))
        partes.append(tr("{caudal} (todas a la vez serían {comp_caudal_simult:.1f} L/s).</td></tr></table>").format(caudal=caudal, comp_caudal_simult=comp.caudal_simultaneo_ls))
        return "".join(partes)

    def _cerrar_analisis(self, red, etiqueta: str, comp=None):
        """Avisos, resultados en las capas y resumen: igual para los dos motores.

        Con turnos repartidos, los resultados que se publican son los de los
        turnos (`_componer_por_turnos`), no los de la red con todo abierto.
        `comp`, si los turnos ya se calcularon (`_calcular_solo_turnos`).
        """
        # la simulación del golpe y el variador eran de la red de antes
        self._transitorio = None
        self._transitorios = {}
        self._transitorio_info = None
        self._variador = None
        self._escenario_variador = None
        self._clases = None
        from datetime import datetime

        self._calculado_a = datetime.now()
        if comp is None:
            self._composicion_turnos = None
            comp = self._componer_por_turnos(red)
        if comp is not None:
            etiqueta += tr(" · por turnos (crítico T{comp_turno_critico})").format(comp_turno_critico=comp.turno_critico)
        self._avisar_gradiente(red)
        self._avisar_valvulas(red)
        self._avisar_presiones(red)
        self._asegurar_campos_desglose()
        self._asegurar_campos_emisores()
        with self._espera(tr("Escribiendo resultados en las capas…")):
            res_mod.volcar_resultados(self.capa_nodos, self.capa_tramos, red)
        # las capas de diseño conservan su simbología —diámetros y tipos de
        # nodo— y los resultados van a su propio grupo
        self.publicar_resultados(avisar=False)
        self._etiqueta_motor = etiqueta
        self._anotar_calculo(etiqueta)
        self.refrescar_estado()
        self._transitorios = {}
        self._guardar_extras()
        self._refrescar_ventanas_de_resultados()
        self.panel.mostrar_resumen(
            self._cabecera_turnos(comp)
            + res_mod.resumen_html(red, self.res_solver, self.res_adt, etiqueta)
        )
        self._avisar_perdidas(red)
        self._publicar_calculo(red, etiqueta)
        if comp is None:
            self._rehacer_turnos(red)
        else:
            try:
                self.panel.mostrar_resumen(
                    turnos_mod.informe_html(self.plan_turnos, self.resultados_turnos), "turnos")
                self._publicar_turnos()
            except Exception:  # noqa: BLE001 - el informe no tumba el cálculo
                silenciado()
                pass
        subunidades = None
        try:
            subunidades = self._evaluar_subunidades(red)
        except Exception as exc:  # noqa: BLE001  una revisión no tumba el cálculo
            self.panel.mensaje(tr("No se pudieron revisar las subunidades: {exc}").format(exc=exc), "aviso")
        # el análisis de costos era de la red anterior
        self._economia = None
        try:
            self._reajustar_consignas(
                red, subunidades, "interno" if etiqueta.startswith(("solver interno", "internal solver")) else "epanet")
        except Exception as exc:  # noqa: BLE001  el reajuste no tumba el cálculo
            self.panel.mensaje(tr("No se pudieron reajustar las consignas: {exc}").format(exc=exc), "aviso")
        if hasattr(self, "_avisar_memoria_vieja"):
            self._avisar_memoria_vieja()
        if comp is not None and getattr(self, "_redes_turnos", None):
            # con turnos, la ADT y la pestaña Bomba salen del mismo cálculo:
            # antes había que pedir «Calcular ADT» aparte
            try:
                self.calcular_adt()
            except Exception as exc:  # noqa: BLE001  la ADT no tumba el cálculo
                self.panel.mensaje(tr("No se pudo calcular la ADT de los turnos: {exc}").format(exc=exc), "aviso")
        refrescar_pres = getattr(self, "_pres_tras_calculo", None)
        if refrescar_pres is not None:
            refrescar_pres()


    def _rehacer_turnos(self, red):
        """Si los turnos se calcularon antes, se rehacen con la red de ahora.

        Las redes de cada turno son copias de la red del momento en que se
        calcularon. Hasta la 0.59.6 se quedaban así: tras cambiar la bomba o
        editar la red, la ADT y las reguladoras seguían usando la bomba vieja
        (un caso real daba 74 m en los hidrantes en vez de 31).
        """
        plan = getattr(self, "plan_turnos", None)
        mapa = getattr(self, "_mapa_turnos", None)
        if not getattr(self, "_redes_turnos", None) or plan is None:
            return
        faltan = [n for n in (mapa or {}) if n not in red.nodos]
        if not mapa or len(faltan) > 0.02 * len(mapa):
            # la red cambió de forma: el reparto de antes ya no casa con ella
            self._redes_turnos = []
            self._adt_turnos = []
            self.panel.mensaje(
                tr("La red cambió desde que se calcularon los turnos y su reparto ya no "
                "casa con ella: vuelva a calcularlos con «Turnos de riego…». Hasta "
                "entonces la ADT y las reguladoras usan la red entera."), "aviso")
            return
        self.panel.mensaje(
            tr("Se vuelven a calcular los {len_plan_turnos} turnos con la red de ahora.").format(len_plan_turnos=len(plan.turnos)),
            "info")
        self.resultados_turnos = self._calcular_por_turno(red, plan, mapa)
        try:
            self.panel.mostrar_resumen(
                turnos_mod.informe_html(plan, self.resultados_turnos), "turnos")
            self._publicar_turnos()
        except Exception:  # noqa: BLE001 - el informe no tumba el cálculo
            silenciado()
            pass

    def _avisar_perdidas(self, red):
        """Una línea con el reparto de pérdidas hasta el emisor con menos presión."""
        from ..core import perdidas as perdidas_mod

        try:
            critico = getattr(self.res_solver, "nodo_critico", None)
            frase = perdidas_mod.resumir(red, critico).frase()
        except Exception:  # noqa: BLE001
            silenciado()
            return
        if frase:
            self.panel.mensaje(frase + tr(" El detalle está en el resumen."), "info", barra=False)

    def publicar_resultados(self, avisar: bool = True):
        """Rehace el grupo «Resultados» con una capa por magnitud."""
        if not self._asegurar_capas():
            return
        self._guardar_ediciones_pendientes(tr("para publicar los resultados"))
        with self._espera(tr("Preparando las capas de resultados…")):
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
            with self._espera(tr("Aplicando las etiquetas…")):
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
            tr("Se cerraron {quitadas} capa(s) de resultados. Los datos siguen en «red_nodos» y «red_tramos».").format(quitadas=quitadas)
            if quitadas
            else tr("No había ningún grupo de resultados abierto."),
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
                tr(" Su motor es EPANET ") + version + tr("; la 2.3 reduce este sesgo diez "
                "veces (consola de Python de QGIS: import pip; "
                "pip.main(['install', 'owa-epanet'])).")
            )
        self.panel.mensaje(
            tr("El modo PDA de EPANET sobrestima el caudal hasta un {x100_peor:.1f} % en los emisores con más presión: por encima de la presión requerida ({p_req:.1f} m) el motor sigue sumando un caudal fijo por metro de carga, que con emisores de pocos litros por hora pesa. Es un artefacto numérico, no un resultado. Donde importa —los emisores con poca presión— el sesgo es nulo. El solver interno no lo tiene.").format(x100_peor=100 * peor, p_req=p_req) + sugerencia,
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
            tr("{res_emisores_bajo} de {res_emisores_total} emisores ({pct:.0f} %) trabajan por debajo de su presión mínima ({res_presion_min_re:.1f} m). EPANET calcula por demanda: les entrega igualmente el caudal nominal, y por eso el CU sale 100 % — es el supuesto de partida, no un resultado. El solver interno recorta el caudal cuando falta presión, así que da presiones algo más altas y un CU realista. Para juzgar la uniformidad use el solver interno; para el cálculo hidráulico formal, EPANET. Y en el fondo los dos dicen lo mismo: falta presión en la subunidad.").format(res_emisores_bajo=res.emisores_bajo_minimo, res_emisores_total=res.emisores_totales, pct=pct, res_presion_min_re=res.presion_min_requerida),
            "aviso",
        )


    def calcular_adt(self):
        """ADT de la red, o del turno más exigente si se calcularon turnos.

        Con riego por turnos la bomba nunca ve la red entera: ve un turno cada
        vez. Si los turnos están calculados, la ADT de diseño es la del turno
        que más potencia pide, y la selección de bomba se comprueba contra la
        curva de todos.
        """
        p = self.panel
        self._linea_succion = self._succion_del_panel()
        parametros = self._parametros_adt(self._linea_succion)
        redes = getattr(self, "_redes_turnos", None) or []
        cabecera = ""
        self._adt_turnos = []
        if redes:
            lista = adt_mod.adt_por_turno(redes, **parametros)
            diseno = adt_mod.turno_de_diseno(lista)
            if diseno is not None:
                numero, self.res_adt = diseno
                self._adt_turnos = lista
                self._turno_diseno = numero
                cabecera = (
                    tr("TURNO DE DISEÑO: T{numero}, el que más potencia le pide a la bomba ({res_adt_caudal_ls:.2f} L/s a {res_adt_adt:.2f} m).\nSi cambió la red desde que calculó los turnos, vuelva a calcularlos.\n\n").format(numero=numero, res_adt_caudal_ls=self.res_adt.caudal_ls, res_adt_adt=self.res_adt.adt)
                )
                p.mensaje(
                    tr("ADT del turno más exigente, T{numero}: {res_adt_adt:.2f} m con {res_adt_caudal_ls:.2f} L/s.").format(numero=numero, res_adt_adt=self.res_adt.adt, res_adt_caudal_ls=self.res_adt.caudal_ls),
                    "ok",
                )
        if not self._adt_turnos:
            if self.red is None:
                p.mensaje(tr("Corra primero el análisis hidráulico."), "error")
                return
            self.res_adt = adt_mod.calcular_adt(self.red, **parametros)
        p.mensajes(self.res_adt.mensajes)
        texto = cabecera + self.res_adt.resumen_texto()
        if self._adt_turnos:
            texto += "\n" + adt_mod.texto_turnos(self._adt_turnos, self._turno_diseno)
            ajustes = getattr(self, "_ajustes_variador", None) or []
            if ajustes and self._con_variador():
                from ..core import variador as var_mod
                texto += (tr("\nCON VARIADOR: la bomba gira en cada turno lo justo para su ADT "
                          "(las presiones de los turnos ya están calculadas así):\n  ")
                          + var_mod.texto_ajustes(ajustes) + "\n")
        # la misma ADT ordenada como en la hoja de cálculo del curso
        try:
            if self._adt_turnos and self._turno_diseno is not None:
                red_dis = dict(redes).get(self._turno_diseno)
                titulo = tr("turno T{turno_diseno}").format(turno_diseno=self._turno_diseno)
            else:
                red_dis, titulo = self.red, ""
            if red_dis is not None:
                texto += adt_mod.texto_formato_curso(red_dis, self.res_adt, titulo)
        except Exception:  # noqa: BLE001  una vista más no tumba la ADT
            silenciado()
            pass
        self._punto_bomba = None
        texto += self._informe_bomba() + self._informe_npsh() + self._sugerir_bombas()
        p.mostrar_adt(texto)
        self._publicar_bomba()
        self._publicar_turnos()

    def _parametros_adt(self, succion=None):
        """Los datos de bombeo del panel para `adt.calcular_adt`."""
        p = self.panel
        return dict(
            nivel_dinamico=p.spn_nivel_dinamico.value(),
            hf_impulsion=p.spn_hf_impulsion.value(),
            filtros=p.filtros_cabezal(),
            cabezal=p.cabezal(),
            succion=succion if succion is not None else self._succion_del_panel(),
        )

    def _succion_del_panel(self):
        """La línea de succión con la altitud de la fuente y el método del proyecto."""
        p = self.panel
        metodo = p.leer_parametros().metodo_perdida
        linea = p.linea_succion(altitud=self._altitud_de_la_fuente(), metodo=metodo)
        if p.succion_a_mano():
            linea.perdida_fija = p.spn_hf_succion.value()
        return linea

    def _altitud_de_la_fuente(self) -> float:
        """Cota de la fuente de la red calculada; si no, la que sugieren las capas."""
        red = getattr(self, "red", None)
        if red is not None:
            fuentes = red.fuentes()
            if fuentes and fuentes[0].cota:
                return max(0.0, float(fuentes[0].cota))
        try:
            return self._altitud_sugerida()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return 0.0

    def _informe_npsh(self) -> str:
        """NPSH disponible y requerido en el punto de funcionamiento de cada turno.

        La bomba no cavita en el punto de diseño sino en el turno más holgado,
        donde da más caudal del previsto y la succión pierde más.
        """
        from ..core import succion as suc_mod

        linea = getattr(self, "_linea_succion", None)
        self._npsh = None
        if linea is None or self.res_adt is None:
            return ""
        elegida = getattr(self, "_punto_bomba", None)
        puntos = []
        curva = velocidad = None
        if elegida is not None:
            curva, velocidad, _pf = elegida
            eficiencia = self.red.parametros.eficiencia_bomba if self.red else 0.7
            for s in self._sistemas_de_bombeo():
                pf = bomba_mod.punto_de_funcionamiento(
                    curva, adt=s.adt_m, q_diseno_m3s=s.caudal_m3s,
                    h_estatica=s.h_estatica_m, velocidad=velocidad, eficiencia=eficiencia,
                )
                if pf.caudal_m3s > 0:
                    puntos.append((s.etiqueta, pf.caudal_m3s))
        if not puntos:
            puntos = [(s.etiqueta, s.caudal_m3s) for s in self._sistemas_de_bombeo()]
        res = suc_mod.evaluar(linea, puntos, curva, velocidad or 1.0)
        self._npsh = res
        nivel = {"cavita": "error", "justo": "aviso"}.get(res.veredicto, "info")
        self.panel.mensajes(res.mensajes, nivel)
        return "\n" + suc_mod.texto(res)

    def _sistemas_de_bombeo(self):
        """Las curvas resistentes que tiene que vencer la bomba: una por turno."""
        if self._adt_turnos:
            return [
                bomba_mod.Sistema(f"T{n}", r.adt, r.caudal_m3s, r.h_estatica)
                for n, r in self._adt_turnos
            ]
        r = self.res_adt
        return [bomba_mod.Sistema("la red", r.adt, r.caudal_m3s, r.h_estatica)]

    def _curvas_para_elegir(self):
        """(curvas, nombre del catálogo): las de fábrica y las importadas."""
        curvas = list(almacen_mod.catalogos_de_fabrica())
        propias = []
        try:
            catalogo, _avisos = almacen_mod.cargar_bombas()
            propias = [c for c in catalogo.bombas if len(c.puntos) >= 2 and not c.de_fabrica]
        except Exception:  # noqa: BLE001 - sin las suyas quedan las de fábrica
            propias = []
        nombres = {c.nombre.strip().lower() for c in propias}
        curvas = [c for c in curvas if c.nombre.strip().lower() not in nombres] + propias
        etiqueta = tr("Pedrollo serie F e Hidrostal ISO 2858, 60 Hz, y motobombas") + (
            f", y {len(propias)} curva(s) suyas" if propias else "")
        return curvas, etiqueta

    def _sugerir_bombas(self) -> str:
        """Las electrobombas del catálogo (y las importadas) que cumplen en todos los turnos."""
        if self.res_adt is None or self.res_adt.adt <= 0 or self.res_adt.caudal_m3s <= 0:
            return ""
        try:
            curvas, etiqueta = self._curvas_para_elegir()
            candidatas = bomba_mod.seleccionar_bombas(curvas, self._sistemas_de_bombeo())
        except Exception as exc:  # noqa: BLE001  una sugerencia no tumba la ADT
            return tr("\n  (No se pudo buscar en el catálogo: {exc})").format(exc=exc)
        self._bombas_sugeridas = candidatas
        return "\n" + bomba_mod.texto_seleccion(candidatas, etiqueta)


    # ------------------------------------------------------------------
    # elegir la bomba e insertarla en la red
    # ------------------------------------------------------------------

    def _opciones_de_bomba(self):
        """Las bombas para elegir: catálogo que sirve, a medida y la del panel."""
        from ..gui.dialogo_insertar_bomba import OpcionBomba

        r = self.res_adt
        opciones = []
        try:
            curvas, _etiqueta = self._curvas_para_elegir()
            candidatas = bomba_mod.seleccionar_bombas(curvas, self._sistemas_de_bombeo())
        except Exception:  # noqa: BLE001 - sin catálogo quedan las otras
            candidatas = []
        for c in candidatas:
            peor = min(c.puntos, key=lambda p: p[1].desvio_caudal)[1]
            fabrica = c.curva.de_fabrica
            if c.curva.regulable:
                origen = tr("Motobomba")
                nota = (c.curva.ficha + ". " + bomba_mod.nota_motobomba(c)
                        + tr(" La red se calcula con ese giro; se cambia en la bomba, campo "
                        "«vel_bomba»."))
            else:
                origen = (bomba_mod.marca_de(c.curva) if fabrica
                          else (c.curva.ficha or tr("Suya")))
                nota = ((tr("Del catálogo {c_curva_fuente}. ").format(c_curva_fuente=c.curva.fuente) if fabrica else
                         tr("De las curvas que importó. ")) + tr("Compruebe el NPSH en la ficha."))
                if not c.curva.potencia_kw:
                    eje = bomba_mod.potencia_para_ordenar(c)
                    if eje < 1e8:
                        nota += (tr(" Es de eje libre: pide unos {eje_1_1:.1f} kW al eje; el motor lo elige usted.").format(eje_1_1=eje / 1.1))
            opciones.append(OpcionBomba(
                c.curva.nombre, c.curva, origen,
                peor.caudal_ls, peor.altura_m, c.peor_desvio, c.curva.potencia_kw or 0.0,
                nota, velocidad=c.velocidad))

        def punto(curva, velocidad=1.0):
            pf = bomba_mod.punto_de_funcionamiento(
                curva, r.adt, r.caudal_m3s, r.h_estatica, velocidad)
            return pf.caudal_ls, pf.altura_m, pf.desvio_caudal

        medida = bomba_mod.CurvaBomba.de_un_punto(
            r.caudal_m3s, r.adt, nombre=f"A medida {r.caudal_ls:.1f} L/s a {r.adt:.1f} m")
        q, h, d = punto(medida)
        opciones.append(OpcionBomba(
            medida.nombre, medida, tr("a medida"), q, h, d, 0.0,
            tr("Una bomba que pasa justo por el punto de diseño, con la regla de EPANET para "
            "una curva de un punto (cierre a 1.33 veces la altura y caudal máximo al "
            "doble). Sirve para ver las presiones antes de tener el modelo elegido.")))
        try:
            del_panel = self.panel.curva_bomba()
        except (AttributeError, RuntimeError):
            del_panel = None
        if del_panel is not None and not del_panel.vacia and not del_panel.problemas():
            vel = self.panel.spn_vel_bomba.value()
            q, h, d = punto(del_panel, vel)
            opciones.append(OpcionBomba(
                del_panel.nombre or tr("Curva del panel"), del_panel, "panel", q, h, d,
                getattr(del_panel, "potencia_kw", 0.0) or 0.0,
                tr("La curva que está en el panel Diseño ▸ Bomba.")))
        return opciones

    def insertar_bomba(self):
        """Calcular ▸ Elegir e insertar bomba: de la ADT a la bomba en la red."""
        from ..gis import insertar_bomba as insertar_mod
        from ..gui.dialogo_insertar_bomba import DialogoInsertarBomba

        if self.res_adt is None:
            if self.red is None:
                self.panel.mensaje(
                    tr("Calcule primero la red con EPANET: la bomba se elige por la ADT, y la "
                    "ADT sale del cálculo."), "error")
                return
            self.calcular_adt()
        r = self.res_adt
        if r is None or r.adt <= 0 or r.caudal_m3s <= 0:
            self.panel.mensaje(tr("La ADT no dio un punto de diseño: no hay bomba que elegir."),
                               "error")
            return
        red = self._construir_red_laxa()
        if red is None:
            return
        donde = insertar_mod.lugar(red)
        if donde.error:
            self.panel.mensaje(donde.error, "error")
            return
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dialogo = DialogoInsertarBomba(padre, self._opciones_de_bomba(), r.caudal_ls, r.adt,
                                       donde.bomba, donde.cabezal)
        if not dialogo.exec():
            return
        op = dialogo.elegida()
        if op is None:
            return
        if self._insertar_bomba_elegida(op.curva, op.nombre, dialogo.con_cabezal(),
                                        getattr(op, "velocidad", 1.0)) \
                and dialogo.calcular():
            self._recalcular_con_la_bomba()

    def _curva_del_cabezal(self):
        """La pérdida del cabezal y la succión contra el caudal, para la GPV."""
        from ..core import cabezal as cabezal_mod

        r = self.res_adt
        if r is None or r.caudal_m3s <= 0:
            return None

        def valor(concepto):
            return sum(c.valor for c in r.componentes if c.concepto == concepto)

        aguas_abajo = (valor("Pérdida en la red") + max(0.0, valor("Desnivel geométrico"))
                       + valor("Presión de operación"))
        try:
            equipos = self.panel.cabezal()
        except (AttributeError, RuntimeError):
            equipos = cabezal_mod.por_defecto()
        succion = getattr(self, "_linea_succion", None)
        if succion is None:
            try:
                succion = self._succion_del_panel()
            except Exception:  # noqa: BLE001
                succion = None
        return cabezal_mod.curva_de_perdida(equipos, r.caudal_ls, aguas_abajo, succion)

    @paso_deshacible("Insertar la bomba")
    def _insertar_bomba_elegida(self, curva, nombre: str = "", con_cabezal: bool = True,
                                velocidad: float = 1.0) -> bool:
        from ..gis import insertar_bomba as insertar_mod

        if not self._asegurar_capas() or not self._asegurar_campos_bomba():
            return False
        if con_cabezal and not self._asegurar_campos_valvula():
            con_cabezal = False
        red = self._construir_red_laxa()
        if red is None:
            return False
        try:
            eficiencia = self.panel.spn_efic_bomba.value()
        except (AttributeError, RuntimeError):
            eficiencia = 0.0
        res = insertar_mod.insertar(
            self.capa_nodos, self.capa_tramos, red, curva, velocidad or 1.0, eficiencia,
            nombre or getattr(curva, "nombre", ""),
            self._curva_del_cabezal() if con_cabezal else None)
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        if not res.ok:
            return False
        try:
            self.panel.poner_curva_bomba(curva)
            self.panel.spn_vel_bomba.setValue(float(velocidad or 1.0))
        except (AttributeError, RuntimeError):
            pass
        res_mod.estilo_diametros(self.capa_tramos)
        # la red y la ADT eran de antes de la bomba
        self._punto_bomba = None
        return True

    def _recalcular_con_la_bomba(self):
        """EPANET con la bomba puesta y, al terminar, la ADT con su punto."""
        self._adt_tras_calculo = True
        self.correr_analisis("epanet")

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
        origen = tr("la bomba dibujada")
        if curva is None:
            curva = self.panel.curva_bomba()
            velocidad = self.panel.spn_vel_bomba.value()
            eficiencia = self.panel.spn_efic_bomba.value()
            origen = tr("la curva del panel (no hay ninguna bomba dibujada)")
        # la capa guarda solo la H-Q: el NPSH requerido y el rendimiento, del
        # catálogo de donde salió la bomba
        curva = self._completar_bomba(curva)
        if curva.vacia or curva.problemas():
            return ""
        if not eficiencia:
            eficiencia = self.red.parametros.eficiencia_bomba
        if self._con_variador():
            # el turno de diseño, al giro que le dio el variador
            aj = dict(getattr(self, "_ajustes_variador", None) or []).get(
                f"T{getattr(self, '_turno_diseno', '')}")
            if aj is not None:
                velocidad = aj.velocidad
        pf = adt_mod.analizar_bomba(self.res_adt, curva, velocidad or 1.0, eficiencia)
        self.panel.mensajes(pf.mensajes, "aviso")
        aviso = "" if self._con_variador() else bomba_mod.aviso_velocidad_reducida(
            curva, velocidad or 1.0, self.res_adt.adt, self.res_adt.caudal_m3s,
            self.res_adt.h_estatica)
        if aviso:
            self.panel.mensaje(aviso, "error")
        # si la curva viene de un catálogo con la potencia del motor impresa, se
        # comprueba que el punto quepa. Es un aviso de un solo sentido: se
        # calcula con el mejor rendimiento de la bomba, así que si aun así no
        # cabe, seguro que no cabe
        corto = bomba_mod.motor_suficiente(curva, pf.caudal_m3s, pf.altura_m)
        if corto:
            self.panel.mensaje(corto, "error")
        # para el gráfico del panel Resultados
        self._punto_bomba = (curva, velocidad or 1.0, pf)
        return "\n" + tr("  (curva tomada de {origen})\n").format(origen=origen) + adt_mod.informe_bomba(
            self.res_adt, pf, curva, velocidad or 1.0
        )


    def exportar_inp(self):
        """El .INP de la red entera, hasta los portalaterales o solo la matriz, con
        todas las subunidades abiertas o las de un turno."""
        from ..core import inp_eps
        from ..core import inp_niveles as niv
        from ..gui.dialogo_exportar_inp import TODOS, DialogoExportarInp, nombre_sugerido

        red = self._construir_red()
        if red is None:
            return
        # los caudales calculados, si la red calculada es la misma que la dibujada
        calculada = getattr(self, "red", None)
        hay_calculo = False
        if calculada is not None and calculada is not red:
            emitidos = {nid: n.caudal_emitido_m3s for nid, n in calculada.nodos.items()
                        if n.es_consumo and n.caudal_emitido_m3s is not None}
            consumos = [nid for nid, n in red.nodos.items() if n.es_consumo]
            if consumos and all(nid in emitidos for nid in consumos):
                for nid in consumos:
                    red.nodos[nid].caudal_emitido_m3s = emitidos[nid]
                hay_calculo = True
        vigentes = self._turnos_vigentes(red)
        turnos = [(t.numero, tr("Turno {t_numero} ({len_t_sectores} unidades, {t_caudal_ls:.2f} L/s)").format(t_numero=t.numero, len_t_sectores=len(t.sectores), t_caudal_ls=t.caudal_ls)) for t in vigentes[0].turnos] \
            if vigentes is not None else []
        previas = getattr(self, "_opciones_inp", None) or {}
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dlg = DialogoExportarInp(padre, previas.get("nivel", niv.COMPLETA), turnos,
                                 previas.get("turno", 0), hay_calculo,
                                 previas.get("calculado", True), len(red.nodos))
        if not dlg.exec():
            return
        op = dlg.opciones()
        self._opciones_inp = op
        avisos = []
        if op["turno"] > 0 and vigentes is not None:
            plan, mapa = vigentes
            turno = next((t for t in plan.turnos if t.numero == op["turno"]), None)
            if turno is not None:
                abiertos = list(turno.sectores)
                for otro in plan.turnos:
                    if otro.numero in plan.simultaneos(turno.numero):
                        abiertos += otro.sectores
                red = turnos_mod.podar(red, abiertos, turnos_mod.nodos_exclusivos(red, mapa))
                avisos.append(tr("Turno {turno_numero}: solo sus {len_turno_sectores} unidades abiertas, como en el cálculo por turnos.").format(turno_numero=turno.numero, len_turno_sectores=len(turno.sectores)))
        try:
            red, mas = niv.reducir(red, op["nivel"], op["calculado"])
        except Exception as exc:  # noqa: BLE001  sin reducir, la red completa
            mas = [tr("No se pudo reducir la red ({exc}): el .INP sale con la red completa.").format(exc=exc)]
        avisos += mas
        eps = None
        if op["turno"] == TODOS and vigentes is not None:
            plan, mapa = vigentes
            eps = inp_eps.programa(red, plan, mapa)
        ruta, _ = QFileDialog.getSaveFileName(
            self.panel, tr("Guardar .INP"), nombre_sugerido("red", op["nivel"], op["turno"]),
            "EPANET (*.inp)"
        )
        if not ruta:
            return
        titulo = f"{red.parametros.nombre} - {niv.etiqueta(op['nivel'])}" + (
            tr(" - todos los turnos (periodo extendido)") if op["turno"] == TODOS else
            tr(" - turno {op_turno}").format(op_turno=op['turno']) if op["turno"] else "")
        avisos += inp_mod.escribir_inp(red, ruta, titulo=titulo, eps=eps)
        self.panel.mensajes(avisos)
        self.panel.mensaje(tr("Archivo escrito: {ruta}").format(ruta=ruta), "ok")


    def comprobar_motor(self):
        """Vuelve a buscar el motor, olvidando lo detectado antes."""
        epanet_mod.limpiar_cache_motor()
        info = epanet_mod.detectar_motor()
        self._detectar_motor()
        if info.disponible:
            version = epanet_mod.version_del_motor(info.clase)
            self.panel.mensaje(
                tr("Motor encontrado: {info_detalle}").format(info_detalle=info.detalle)
                + (f" — EPANET {version}" if version else ""),
                "ok",
            )
        else:
            self.panel.mensaje(info.detalle, "aviso")
            self.ayuda_motor()

    def ayuda_motor(self):
        """Para qué sirve EPANET y cómo instalarlo, con el comando para copiar."""
        from ..gui.dialogo_motor import DialogoMotor

        def comprobar() -> str:
            epanet_mod.limpiar_cache_motor()
            self._detectar_motor()
            info = epanet_mod.detectar_motor()
            if info.disponible:
                return tr("Motor encontrado: {info_detalle}").format(info_detalle=info.detalle)
            return tr("Todavía no se encuentra. Si ya lo instaló, reinicie QGIS y vuelva a comprobar.")

        info = epanet_mod.detectar_motor()
        estado = (tr("Motor encontrado: {info_detalle}").format(info_detalle=info.detalle)
                  if info.disponible else None)
        DialogoMotor(self.panel, estado or "", comprobar).exec()


    def _detectar_motor(self):
        """Comprobación barata: no importa el motor, solo mira si está instalado."""
        try:
            info = epanet_mod.detectar_motor()
        except Exception as exc:  # noqa: BLE001
            self.panel.lbl_motor.setText(tr("No se pudo comprobar el motor: {exc}").format(exc=exc))
            return
        boton = getattr(self.panel, "btn_ayuda_motor", None)
        if boton is not None:
            boton.setVisible(not info.disponible)
        if not info.disponible:
            from ..core import motor_ayuda

            self.panel.lbl_motor.setText(motor_ayuda.resumen_sin_motor())
            self.panel.lbl_motor.setToolTip(info.detalle)
            return
        version = epanet_mod.version_del_motor(info.clase)
        self.panel.lbl_motor.setText(
            tr("Motor EPANET: {info_detalle}").format(info_detalle=info.detalle) + (tr(" — versión {version}").format(version=version) if version else "")
        )


def _firma(tuberia):
    """Lo que distingue una tubería de otra al comparar antes y después."""
    if tuberia is None:
        return None
    return (tuberia.material, tuberia.clase, round(tuberia.di_mm, 2))
