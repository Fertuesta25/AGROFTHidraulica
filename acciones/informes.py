"""Presión nominal, golpe de ariete, metrado y memoria de cálculo."""

from __future__ import annotations

from ..core.registro import silenciado

import math

import os
from typing import Dict, Tuple

from qgis.core import QgsProject
from qgis.PyQt.QtWidgets import QFileDialog, QInputDialog

from ..core import ariete as ariete_mod
from ..core.hidraulica import G as hyd_G
from ..core import memoria as memoria_mod
from ..core import metrado as metrado_mod
from ..core import presiones as pres_mod
from ..core import revision as revision_mod
from ..core.i18n import tr as traducir


class AccionesInformes:
    """Mixin del plugin. Usa `self.panel`, `self.red`, las capas y los resultados."""

    #: Tiempo de cierre de válvula que se propone la primera vez, s.
    TIEMPO_CIERRE_INICIAL = 10.0

    # ------------------------------------------------------------------
    # avisos tras calcular
    # ------------------------------------------------------------------

    def _turnos_calculados(self, red=None):
        """[(«T1», red del turno)] si la red se calculó por turnos; si no, []."""
        if red is not None and red is not self.red:
            return []
        if getattr(self, "_composicion_turnos", None) is None:
            return []
        return [(f"T{n}", r) for n, r in (getattr(self, "_redes_turnos", None) or ())
                if r is not None]

    def _escenarios_de_ariete(self, red, tiempo):
        """La estimación del golpe de ariete: con turnos, la peor de cada
        maniobra entre los turnos; la red entera no es un estado real."""
        turnos = self._turnos_calculados(red)
        if not turnos:
            return ariete_mod.analizar(red, tiempo)
        return ariete_mod.peor_de_los_turnos(
            [(et, ariete_mod.analizar(r, tiempo)) for et, r in turnos])

    def _nota_calderin_simulado(self):
        """Lo que dio «Simular el ariete» para el calderín, si se pasó."""
        info = getattr(self, "_transitorio_info", None) or {}
        litros = info.get("calderin_l")
        if not litros:
            return ""
        return (traducir("Calderín simulado («Simular el ariete», peor caso {info_get_peor}): unos {litros:.0f} L. Es el que vale; el de la tabla es el predimensionado por columna rígida, del lado seguro.").format(info_get_peor=info.get('peor', ''), litros=litros))

    def _avisar_presiones(self, red):
        """Presión nominal y golpe de ariete, dicho solo si hay algo que decir."""
        if hasattr(self, "_alivios_al_dia") and red is self.red:
            self._alivios_al_dia()
        for problema in revision_mod.presion_nominal(red, self._turnos_calculados(red) or None):
            self.panel.mensaje(f"{problema.titulo}. {problema.detalle}", "aviso")
        try:
            escenarios = self._escenarios_de_ariete(red, self._tiempo_cierre())
        except Exception as exc:  # noqa: BLE001  un aviso no puede tumbar el cálculo
            self.panel.mensaje(traducir("No se pudo estimar el golpe de ariete: {exc}").format(exc=exc), "aviso")
            return
        for texto in ariete_mod.mensajes(escenarios):
            self.panel.mensaje(texto, "aviso")
        for texto in ariete_mod.mensajes_proteccion(escenarios):
            self.panel.mensaje(texto, "info")

    def comparar_protecciones(self):
        """Más ventosas, tanque unidireccional y volante de inercia, simulados
        turno por turno y comparados con la línea sin protección (0.113.0)."""
        from ..core import proteccion_ariete as pa
        from ..gis import tareas as tareas_mod

        red = getattr(self, "red", None)
        if red is None or not any(n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(traducir("Calcule primero la red: la simulación parte de las "
                               "presiones y caudales en marcha."), "error")
            return
        if getattr(self, "_tarea_protecciones", None) is not None:
            self.panel.mensaje(traducir("Ya se están comparando las protecciones: espere a que termine."),
                               "aviso")
            return
        casos_red = [("la red", red)]
        if getattr(self, "_composicion_turnos", None) is not None and getattr(
                self, "_redes_turnos", None):
            casos_red = [(f"T{n}", r) for n, r in self._redes_turnos]
        # sobre copias (0.121.0): corre en segundo plano, y si entretanto se
        # recalcula no pueden tocarse las mismas redes
        import copy
        casos_red = [(et, copy.deepcopy(r)) for et, r in casos_red]
        ventosas = [(a.tramo, a.x, a.y) for a in
                    (getattr(getattr(self, "_ventosas", None), "accesorios", None) or ())
                    if a.tipo == "ventosa" and getattr(a, "admite_aire", True)]
        parametros = self.panel.leer_parametros()
        criterio = getattr(parametros, "presion_min_transitorio", 2.0) or 2.0
        casos = []
        potencia, rpm = 0.0, 0.0
        for etiqueta, r in casos_red:
            r.parametros.subunidades_cierran = getattr(parametros, "subunidades_cierran", False)
            r.parametros.temperatura_agua = getattr(parametros, "temperatura_agua", 20.0)
            r.parametros.inercia_grupo = getattr(parametros, "inercia_grupo", 0.0)
            r.parametros.presion_cierre_subunidad = getattr(
                parametros, "presion_cierre_subunidad", 3.0)
            try:
                esc = next((e for e in ariete_mod.analizar(r, self._tiempo_cierre())
                            if e.es_parada), None)
            except Exception as exc:  # noqa: BLE001
                self.panel.mensaje(traducir("No se pudo analizar {etiqueta}: {exc}").format(etiqueta=etiqueta, exc=exc), "aviso")
                continue
            if esc is None:
                continue
            casos.append(pa.Caso(etiqueta, r, esc, ventosas))
            bomba = next((t for t in r.tramos.values() if t.es_bomba and t.bomba is not None), None)
            if bomba is not None:
                q = abs(bomba.caudal_m3s or 0.0)
                h = esc.altura_bomba or 0.0
                eta = bomba.eficiencia_bomba or getattr(r.parametros, "eficiencia_bomba", 0.7) or 0.7
                kw = hyd_G * q * h / eta
                if kw > potencia:
                    potencia = kw
                    rpm0 = getattr(bomba.bomba, "rpm", 0.0) or 0.0
                    if not rpm0:
                        import re

                        m = re.search(r"(\d{3,4})\s*rpm", bomba.bomba.nombre or "", re.I)
                        rpm0 = float(m.group(1)) if m else 0.0
                    rpm = rpm0 * (bomba.velocidad_bomba or 1.0)
        if not casos:
            self.panel.mensaje(traducir("No hay una bomba con su conducción que simular."), "error")
            return
        trabajo = lambda: pa.comparar(casos, criterio, potencia, rpm)  # noqa: E731
        if getattr(parametros, "subunidades_cierran", False):
            nota_sub = (traducir("<p>Subunidades que se cierran al bajar de {getattr_parametros:g} m: la línea no se vacía por ellas tras la parada.</p>").format(getattr_parametros=getattr(parametros, 'presion_cierre_subunidad', 3.0)))
        else:
            nota_sub = (traducir("<p>Subunidades abiertas: siguen descargando tras la parada y vacían "
                        "la línea. Si tienen válvula que cierra sin presión o goteros "
                        "antidrenantes, márquelo en Parámetros ▸ Ariete y ventosas.</p>"))

        def al_terminar(resultado, error=None):
            self._tarea_protecciones = None
            if error is not None:
                self.panel.mensaje(traducir("La comparación se interrumpió: {error}").format(error=error), "error")
                return
            self._protecciones = resultado
            self.panel.mostrar_resumen(
                traducir("<h3>Protecciones contra el golpe de ariete</h3>") + nota_sub
                + pa.tabla_html(resultado),
                "verificaciones")
            mejores = [o.nombre.lower() for o in resultado.opciones[1:] if o.cumple]
            self.panel.mensaje(
                (traducir("Cumplen: ") + ", ".join(mejores) + ".") if mejores else
                traducir("Ninguna de las tres cumple sola el criterio: mire la tabla."),
                "ok" if mejores else "aviso")

        self.panel.mensaje(traducir("Comparando protecciones en {len_casos} turno(s); corre en segundo plano y tarda un par de minutos.").format(len_casos=len(casos)), "info")
        if tareas_mod.hay_gestor():
            self._tarea_protecciones = tareas_mod.lanzar(
                traducir("AGROFT Riego: protecciones contra el ariete"), trabajo, al_terminar)
        else:
            with self._espera(traducir("Comparando protecciones…")):
                tareas_mod.lanzar(traducir("AGROFT Riego: protecciones contra el ariete"),
                                  trabajo, al_terminar)

    def simular_ariete(self):
        """El transitorio de la parada de la bomba, simulado por características.

        Con turnos se simula cada turno (cada uno lleva el agua por su camino y
        con su caudal) y se presenta el peor; sin turnos, la red calculada.
        """
        from ..core import transitorio as tr_mod
        from ..gis import tareas as tareas_mod

        red = getattr(self, "red", None)
        if red is None or not any(n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(traducir("Calcule primero la red: la simulación parte de las "
                               "presiones y caudales en marcha."), "error")
            return
        comp = getattr(self, "_composicion_turnos", None)
        casos = [("la red", red)]
        if comp is not None and getattr(self, "_redes_turnos", None):
            casos = [(f"T{n}", r) for n, r in self._redes_turnos]
        # sobre copias (0.121.0): corre en segundo plano, y si entretanto se
        # recalcula no pueden tocarse las mismas redes
        import copy
        casos = [(et, copy.deepcopy(r)) for et, r in casos]
        parametros = self.panel.leer_parametros()
        prot = getattr(parametros, "proteccion_ariete", "ninguna") or "ninguna"
        con_ventosas = prot in ("ventosas", "calderin_ventosas")
        con_calderin = prot in ("calderin", "calderin_ventosas")
        ventosas = [(a.tramo, a.x, a.y) for a in
                    (getattr(getattr(self, "_ventosas", None), "accesorios", None) or ())
                    if a.tipo == "ventosa" and getattr(a, "admite_aire", True)]
        if con_ventosas and not ventosas:
            self.panel.mensaje(traducir("La protección incluye ventosas pero no están ubicadas: se "
                               "simula solo la de la salida de la bomba. Ubíquelas con "
                               "«Ventosas y purgas» y repita."), "aviso")
        if getattr(self, "_tarea_ariete", None) is not None:
            self.panel.mensaje(traducir("Ya se está simulando el golpe de ariete: espere a que termine."),
                               "aviso")
            return
        t_cierre = self._tiempo_cierre()

        def trabajo():
            # en segundo plano (0.115.0): aquí no se toca el panel ni el proyecto
            hechos, avisos = [], []
            escenarios = []
            for etiqueta, r in casos:
                r.parametros.proteccion_ariete = prot
                r.parametros.presion_min_transitorio = getattr(
                    parametros, "presion_min_transitorio", 2.0)
                r.parametros.subunidades_cierran = getattr(parametros, "subunidades_cierran",
                                                           False)
                r.parametros.temperatura_agua = getattr(parametros, "temperatura_agua", 20.0)
                r.parametros.inercia_grupo = getattr(parametros, "inercia_grupo", 0.0)
                r.parametros.presion_cierre_subunidad = getattr(
                    parametros, "presion_cierre_subunidad", 3.0)
                try:
                    esc = next((e for e in ariete_mod.analizar(r, t_cierre)
                                if e.es_parada), None)
                except Exception as exc:  # noqa: BLE001 - un turno no tumba los demás
                    avisos.append(traducir("No se pudo analizar {etiqueta}: {exc}").format(etiqueta=etiqueta, exc=exc))
                    continue
                if esc is not None:
                    escenarios.append((etiqueta, r, esc))
            # un solo calderín para todos los turnos: el más chico que sirve en
            # todos, simulado, partiendo del mayor que pide alguno por columna rígida
            calderin, calderin_rigido, simulados = None, None, None
            if con_calderin:
                con = [e.calderin for _et, _r, e in escenarios if e.calderin is not None]
                calderin_rigido = max(con, key=lambda c: c.volumen_total_m3) if con else None
                calderin = calderin_rigido
                if calderin is not None:
                    hallado = tr_mod.calderin_para_todos(
                        [(r, e) for _et, r, e in escenarios], calderin,
                        getattr(parametros, "presion_min_transitorio", 2.0), ventosas,
                        con_ventosas)
                    if hallado is not None:
                        calderin, simulados = hallado
            for k, (etiqueta, r, esc) in enumerate(escenarios):
                if calderin is not None:
                    esc.calderin = calderin
                try:
                    if simulados is not None:
                        res = simulados[k]
                    else:
                        res = tr_mod.simular(r, esc, calderin, ventosas,
                                             con_ventosas=con_ventosas,
                                             con_calderin=con_calderin)
                except Exception as exc:  # noqa: BLE001 - un turno no tumba los demás
                    avisos.append(traducir("No se pudo simular {etiqueta}: {exc}").format(etiqueta=etiqueta, exc=exc))
                    continue
                if res.puntos:
                    hechos.append((etiqueta, esc, res))
            return hechos, avisos, calderin, calderin_rigido, simulados

        def al_terminar(resultado, error=None):
            self._tarea_ariete = None
            if error is not None:
                self.panel.mensaje(traducir("La simulación del golpe de ariete se interrumpió: {error}").format(error=error),
                                   "error")
                return
            hechos, avisos, calderin, calderin_rigido, simulados = resultado
            for texto in avisos:
                self.panel.mensaje(texto, "aviso")
            if not hechos:
                self.panel.mensaje(traducir("No hay bomba con conducción que simular: el transitorio es "
                                   "el de la parada de una bomba."), "aviso")
                return
            # el peor: el de menor presión; a igualdad, el que más se separa o más sube
            etiqueta, esc, res = min(hechos, key=lambda h: (round(h[2].p_min.p_min, 1),
                                                            -len(h[2].separacion),
                                                            -h[2].p_max.p_max))
            necesario = calderin.litros if (calderin is not None and simulados is not None) \
                else None
            self._transitorio = res
            # la envolvente de cada turno, para su perfil (0.118.0)
            self._transitorios = {et: rr for et, _e, rr in hechos}
            # para la memoria de cálculo: el resumen turno por turno
            self._transitorio_info = {
                "turnos": [(et, e.largo, rr.p_min.p_min, rr.p_max.p_max, len(rr.separacion),
                            rr.calderin_min_l) for et, e, rr in hechos],
                "peor": etiqueta, "pn_min": esc.pn_min, "calderin_l": necesario,
            }
            filas = "".join(
                f"<tr><td>{et}</td><td align='right'>{e.largo:.0f}</td>"
                f"<td align='right'>{rr.p_min.p_min:.1f}</td>"
                f"<td align='right'>{rr.p_max.p_max:.1f}</td>"
                f"<td align='right'>{len(rr.separacion)}</td>"
                f"<td align='right'>{'' if rr.calderin_min_l is None else f'{rr.calderin_min_l:.0f}'}"
                "</td></tr>" for et, e, rr in hechos)
            resumen = ("" if len(hechos) == 1 else
                       traducir("<h3>Golpe de ariete simulado, turno por turno</h3>"
                       "<table border='1' cellspacing='0' cellpadding='3'><tr><th>Turno</th>"
                       "<th>Conducción (m)</th><th>P mín (m)</th><th>P máx (m)</th>"
                       "<th>Puntos con separación</th><th>Agua que le queda al calderín (L)</th>"
                       "</tr>") + filas + traducir("</table><p>El detalle es el del peor, <b>{etiqueta}</b>; su envolvente va al perfil de la conducción.</p>").format(etiqueta=etiqueta))
            extra = ""
            if necesario is not None:
                extra = (traducir("<p><b>Calderín: unos {necesario:.0f} L</b>, el más chico con el que, simulado, ningún turno lo vacía ni baja de {getattr_parametros:g} m. Por columna rígida salían {calderin_rigido_li:.0f} L (el mayor de los turnos); la simulación cuenta además lo que siguen sacando las derivaciones mientras la bomba se para. Las cifras de arriba son con ese volumen.</p>").format(necesario=necesario, getattr_parametros=getattr(parametros, 'presion_min_transitorio', 2.0), calderin_rigido_li=calderin_rigido.litros))
            elif con_calderin and calderin_rigido is not None:
                extra = ("<p style='color:#b45309'>Ni con cuatro veces el calderín de la columna "
                         "rígida se cumple en todos los turnos: revise la protección.</p>")
            self.panel.mostrar_resumen(resumen + extra + tr_mod.texto(res, esc.pn_min),
                                       "verificaciones")
            pmin, pmax = res.p_min, res.p_max
            vacio = [et for et, _e, rr in hechos if rr.calderin_min_l is not None
                     and rr.calderin_min_l < 0]
            nivel = "aviso" if (res.separacion or vacio or (esc.pn_min and
                                                            pmax.p_max > esc.pn_min)) else "ok"
            self.panel.mensaje(
                traducir("Golpe de ariete simulado (peor caso {etiqueta}, protección: {res_proteccion_or}): presión mínima {pmin_p_min:.1f} m a {pmin_s:.0f} m de la bomba, máxima {pmax_p_max:.1f} m").format(etiqueta=etiqueta, res_proteccion_or=res.proteccion or 'ninguna', pmin_p_min=pmin.p_min, pmin_s=pmin.s, pmax_p_max=pmax.p_max)
                + (traducir("; separación de columna en {len_res_separacion} punto(s)").format(len_res_separacion=len(res.separacion))
                   if res.separacion else traducir("; sin separación de columna"))
                + (traducir("; calderín de unos {necesario:.0f} L").format(necesario=necesario) if necesario else "")
                + (traducir("; el calderín se vacía en {join_vacio}").format(join_vacio=', '.join(vacio)) if vacio else "")
                + traducir(". El detalle está en Verificaciones y la envolvente en el perfil de la "
                "conducción."), nivel)
            if hasattr(self, "_guardar_extras"):
                self._guardar_extras()
            if hasattr(self, "_refrescar_ventanas_de_resultados"):
                self._refrescar_ventanas_de_resultados()

        if tareas_mod.hay_gestor():
            self.panel.mensaje(traducir("Simulando el golpe de ariete ({len_casos} caso(s)) en segundo plano: puede seguir trabajando; el resultado llega a Verificaciones.").format(len_casos=len(casos)), "info")
            self._tarea_ariete = tareas_mod.lanzar(
                traducir("AGROFT Riego: golpe de ariete simulado"), trabajo, al_terminar)
        else:
            with self._espera(traducir("Simulando el golpe de ariete ({len_casos} caso(s))…").format(len_casos=len(casos))):
                tareas_mod.lanzar(traducir("AGROFT Riego: golpe de ariete simulado"),
                                  trabajo, al_terminar)

    def _tiempo_cierre(self) -> float:
        return getattr(self, "_tiempo_cierre_valvula", None) or self.TIEMPO_CIERRE_INICIAL

    # ------------------------------------------------------------------
    # presión nominal y golpe de ariete
    # ------------------------------------------------------------------

    def ubicar_ventosas(self):
        """Ventosas en los puntos altos y purgas en los bajos de la conducción."""
        from ..core import ventosas as ven_mod
        from ..gis import ventosas as ven_gis

        red = self._red_para_informe()
        if red is None:
            return
        muestreador = self._muestreador()
        with self._espera(traducir("Leyendo el perfil de la conducción…")):
            perfiles = ven_gis.perfiles(self.capa_tramos, red, muestreador)
        criterios = (self.panel.criterios_ventosas()
                     if hasattr(self.panel, "criterios_ventosas") else None)
        prot = getattr(self.panel.leer_parametros(), "proteccion_ariete", "ninguna") \
            if hasattr(self.panel, "leer_parametros") else "ninguna"
        res = ven_mod.ubicar(red, perfiles, criterios,
                             antigolpe=prot in ("ventosas", "calderin_ventosas"))
        self._ventosas = res
        if muestreador is None and res.recorridos:
            res.mensajes.append(
                traducir("Sin modelo de elevación: el perfil sale de las cotas de los nodos, "
                "así que un punto alto a mitad de un tramo largo no se ve. Elija el "
                "MDE en el panel Diseño y vuelva a ubicarlas.")
            )
        self.panel.mensajes(res.mensajes, "aviso" if muestreador is None else "ok")
        if res.accesorios:
            c = ven_gis.capa(res, ven_gis.epsg_de(self.capa_tramos))
            if c is not None and ven_gis.publicar(c):
                self.panel.mensaje(
                    traducir("Capa «{c_name}» en el mapa, con la simbología de la AWWA M51: ○ expulsora, ● admisión y expulsión, ◐ combinada, y la purga con su símbolo de válvula. Van también al metrado y a la memoria de cálculo.").format(c_name=c.name()),
                    "info",
                )
        if hasattr(self, "_guardar_extras"):
            self._guardar_extras()
        if hasattr(self, "_refrescar_ventanas_de_resultados"):
            self._refrescar_ventanas_de_resultados()
        self.panel.mostrar_resumen(ven_mod.tabla_html(res), "verificaciones")

    def ver_diagrama_presiones(self):
        """Presión y caudal a lo largo del lateral y del portalateral críticos."""
        from ..core import diagrama_presiones as dp
        from ..core import subunidades as su_mod
        from ..gui import diagrama_presiones as gui_dp

        red = self.red
        if red is None or not any(n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(traducir("Calcule primero la red: el diagrama necesita sus presiones."),
                               "error")
            return
        subunidades = su_mod.identificar(red)
        if not subunidades or dp.calcular(red, subunidades=subunidades).lateral is None:
            self.panel.mensaje(
                traducir("No hay un lateral calculado que dibujar: la red no tiene subunidades "
                "(portalaterales y laterales) con presiones."), "aviso")
            return
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        anterior = getattr(self, "_dialogo_diagrama", None)
        if anterior is not None:
            try:
                anterior.close()
            except RuntimeError:
                pass
        try:
            matriz = self._datos_matriz(red)
        except Exception as exc:  # noqa: BLE001 - la pestaña de la matriz no tumba las demás
            matriz = None
            self.panel.mensaje(traducir("No se pudo preparar el diagrama de la red matriz ({exc}).").format(exc=exc),
                               "aviso")
        # no modal: se puede seguir mirando el mapa con la ventana abierta
        self._dialogo_diagrama = gui_dp.dialogo(padre, red, subunidades, matriz)
        self._dialogo_diagrama.show()

    def _datos_matriz(self, red):
        """Lo de la pestaña «Red matriz»: un diagrama por turno (el crítico
        primero, con ★), las subunidades y las curvas de nivel del terreno."""
        from ..core import adt as adt_mod
        from ..core import diagrama_matriz as dm
        from ..gui import diagrama_presiones as gui_dp

        geometrias = self._geometrias_tramos()

        comp = getattr(self, "_composicion_turnos", None)
        redes = list(getattr(self, "_redes_turnos", None) or []) if comp is not None else []
        adts = dict(getattr(self, "_adt_turnos", None) or [])

        def adt_de(r, n=None):
            if n is not None and n in adts:
                return adts[n]
            if n is None and getattr(self, "res_adt", None) is not None and not adts:
                return self.res_adt
            try:
                return adt_mod.calcular_adt(r, **self._parametros_adt(
                    getattr(self, "_linea_succion", None)))
            except Exception:  # noqa: BLE001
                silenciado()
                return None

        opciones = []
        if redes:
            critico = getattr(self, "_turno_diseno", None) if adts else None
            if critico is None:
                critico = getattr(comp, "turno_critico", None)
            orden = sorted(redes, key=lambda nr: (nr[0] != critico, nr[0]))
            for n, r in orden:
                d = dm.calcular(r, adt_de(r, n), geometrias, turno=f"T{n}")
                etiqueta = f"{'★ ' if n == critico else ''}T{n}: {d.q_ls * 3.6:.1f} m³/h"
                if d.adt is not None:
                    etiqueta += traducir(", ADT {d_adt:.1f} m").format(d_adt=d.adt)
                if hasattr(self, "_texto_variador"):
                    etiqueta += self._texto_variador(n).replace(" · ", ", ")
                opciones.append((etiqueta, d))
        else:
            d = dm.calcular(red, adt_de(red), geometrias)
            opciones.append((f"La red calculada: {d.q_ls * 3.6:.1f} m³/h", d))

        poligonos, geoms, _fids = self._poligonos_subunidades()
        curvas, rejilla = self._curvas_matriz(red, opciones, poligonos, geoms)
        return gui_dp.DatosMatriz(opciones, poligonos, curvas, rejilla)

    def _geometrias_tramos(self):
        """id del tramo → los vértices de su traza en la capa de tramos."""
        geometrias = {}
        capa_t = getattr(self, "capa_tramos", None)
        if capa_t is not None:
            for f in capa_t.getFeatures():
                g = f.geometry()
                if not f["id"] or g is None or g.isEmpty():
                    continue
                pts = [(v.x(), v.y()) for v in g.vertices()]
                if len(pts) >= 2:
                    geometrias[str(f["id"])] = pts
        return geometrias

    def _poligonos_subunidades(self):
        """Las subunidades de la capa: (id, nombre, turno, anillo) por parte, las
        geometrías enteras y el fid de la entidad de cada parte."""
        poligonos, geoms, fids = [], [], []
        capa_s = self._buscar_capa_sectores() if hasattr(self, "_buscar_capa_sectores") else None
        if capa_s is not None:
            nombres = [c.name() for c in capa_s.fields()]
            for f in capa_s.getFeatures():
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue
                geoms.append(g)
                partes = g.asMultiPolygon() if g.isMultipart() else [g.asPolygon()]
                for parte in partes:
                    if not parte or len(parte[0]) < 3:
                        continue
                    anillo = [(q.x(), q.y()) for q in parte[0]]
                    poligonos.append((
                        str(f["id"] or "") if "id" in nombres else "",
                        str(f["nombre"] or "") if "nombre" in nombres else "",
                        str(f["turno"] or "") if "turno" in nombres else "",
                        anillo))
                    fids.append(f.id())
        return poligonos, geoms, fids

    def exportar_autocad(self):
        """La red a un DXF de AutoCAD, con una capa por cada cosa, de toda la
        red, de un turno o de lo seleccionado en el mapa."""
        from qgis.core import QgsProject

        from ..core import diagrama_matriz as dm
        from ..core import exportar_cad as cad
        from ..core.red import TipoNodo
        from ..gui import dialogo_cad

        red = getattr(self, "red", None)
        if red is None and hasattr(self, "_construir_red"):
            red = self._construir_red()
        if red is None or not red.tramos:
            self.panel.mensaje(traducir("No hay red que exportar: dibuje o calcule la red primero."), "error")
            return
        geometrias = self._geometrias_tramos()
        poligonos, geoms, fids = self._poligonos_subunidades()
        comp = getattr(self, "_composicion_turnos", None)
        redes = list(getattr(self, "_redes_turnos", None) or []) if comp is not None else []

        # el turno de cada subunidad: por las válvulas que riegan en cada turno
        turno_de = {}
        for n, r in redes:
            try:
                activos = dm.activos_en(dm.calcular(r), poligonos)
            except Exception:  # noqa: BLE001
                silenciado()
                continue
            for k, si in enumerate(activos):
                if si:
                    turno_de.setdefault(k, f"T{n}")

        cuentas = {
            "tuberias": sum(1 for t in red.tramos.values() if t.tipo in cad.CAPAS_TUBERIA),
            "valvulas": sum(1 for t in red.tramos.values() if t.es_valvula or t.es_bomba),
            "subunidades": len(poligonos),
            "emisores": sum(1 for nd in red.nodos.values() if nd.tipo == TipoNodo.EMISOR),
        }
        xs = [nd.x for nd in red.nodos.values()]
        ys = [nd.y for nd in red.nodos.values()]
        lado = max(max(xs) - min(xs), max(ys) - min(ys)) if xs else 100.0
        sugerida = cad.OpcionesCad(altura_texto=round(max(0.5, lado / 500.0), 1),
                                   simbolo=round(max(0.5, lado / 300.0), 1))
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dlg = dialogo_cad.DialogoCad(
            padre, [(str(n), traducir("Turno T{n}").format(n=n)) for n, _r in sorted(redes, key=lambda nr: nr[0])],
            dialogo_cad.ruta_por_omision(QgsProject.instance().fileName()), cuentas, sugerida,
            hay_curvas=True, hay_subunidades=bool(poligonos))
        if not dlg.exec():
            return
        opciones = dlg.opciones()

        solo_tramos = solo_nodos = solo_pol = None
        if dlg.turno:
            r_t = dict(redes).get(int(dlg.turno))
            if r_t is not None:
                solo_tramos = {t.id for t in r_t.tramos.values()
                               if abs(t.caudal_m3s or 0.0) > dm.Q_MIN}
                solo_nodos = set(r_t.nodos)
                solo_pol = {k for k, tu in turno_de.items() if tu == f"T{dlg.turno}"}
        if dlg.solo_seleccion:
            sel_t = {str(f["id"]) for f in self.capa_tramos.selectedFeatures()} \
                if getattr(self, "capa_tramos", None) is not None else set()
            sel_n = {str(f["id"]) for f in self.capa_nodos.selectedFeatures()} \
                if getattr(self, "capa_nodos", None) is not None else set()
            capa_s = self._buscar_capa_sectores() if hasattr(self, "_buscar_capa_sectores") else None
            sel_f = set(capa_s.selectedFeatureIds()) if capa_s is not None else set()
            sel_p = {k for k, fid in enumerate(fids) if fid in sel_f}
            if not (sel_t or sel_n or sel_p):
                self.panel.mensaje(traducir("No hay nada seleccionado en el mapa: seleccione tramos, "
                                   "nudos o subunidades, o quite «Solo lo seleccionado»."), "aviso")
                return
            # los nudos de los tramos elegidos también van (emisores, fuente)
            for t in red.tramos.values():
                if t.id in sel_t:
                    sel_n.update((t.nodo_ini, t.nodo_fin))
            solo_tramos = sel_t if solo_tramos is None else solo_tramos & sel_t
            solo_nodos = sel_n if solo_nodos is None else solo_nodos & sel_n
            solo_pol = sel_p if solo_pol is None else solo_pol & sel_p

        curvas = {}
        if opciones.curvas:
            with self._espera(traducir("Calculando las curvas de nivel…")) if hasattr(self, "_espera") \
                    else _nada():
                curvas, _rej = self._curvas_matriz(red, [], poligonos, geoms)
        dxf, resumen = cad.construir(red, opciones, geometrias, poligonos, curvas,
                                     solo_tramos, solo_nodos, solo_pol, turno_de)
        try:
            dxf.guardar(dlg.ruta)
        except OSError as exc:
            self.panel.mensaje(traducir("No se pudo escribir {dlg_ruta}: {exc}").format(dlg_ruta=dlg.ruta, exc=exc), "error")
            return
        self.panel.mensaje(traducir("DXF escrito: {dlg_ruta}. Capas: {resumen_texto}.").format(dlg_ruta=dlg.ruta, resumen_texto=resumen.texto()), "ok")

    def _curvas_matriz(self, red, opciones, poligonos, geoms):
        """Curvas de nivel cada metro: del MDE elegido en el panel o, sin él, de
        las cotas de los nudos de la red. Solo dentro de las subunidades.
        Devuelve (curvas, rejilla entera para el terreno en 3D)."""
        from qgis.core import QgsGeometry, QgsPointXY

        from ..core import diagrama_matriz as dm

        xs = [x for _e, d in opciones for t in d.tramos for x, _y in t.puntos]
        ys = [y for _e, d in opciones for t in d.tramos for _x, y in t.puntos]
        for *_c, anillo in poligonos:
            xs += [x for x, _y in anillo]
            ys += [y for _x, y in anillo]
        if not xs:                      # sin matriz ni subunidades: la red entera
            xs = [m.x for m in red.nodos.values() if m.x is not None]
            ys = [m.y for m in red.nodos.values() if m.y is not None]
        if not xs:
            return {}, None
        margen = 0.03 * max(max(xs) - min(xs), max(ys) - min(ys))
        caja = (min(xs) - margen, min(ys) - margen, max(xs) + margen, max(ys) + margen)
        n = 120
        dem = None
        try:
            dem = self.panel.dem_seleccionado()
        except Exception:  # noqa: BLE001
            dem = None
        if dem is not None:
            prov = dem.dataProvider()
            gx = [caja[0] + (caja[2] - caja[0]) * i / (n - 1) for i in range(n)]
            ny = max(2, int(round(n * (caja[3] - caja[1]) / max(1e-9, caja[2] - caja[0]))))
            gy = [caja[1] + (caja[3] - caja[1]) * j / (ny - 1) for j in range(ny)]
            z = []
            for y in gy:
                fila = []
                for x in gx:
                    v, ok = prov.sample(QgsPointXY(x, y), 1)
                    fila.append(float(v) if ok and v == v else None)
                z.append(fila)
        else:
            nodos = [(m.x, m.y, float(m.cota)) for m in red.nodos.values()
                     if m.cota is not None and m.x is not None and m.y is not None]
            if len(nodos) < 3:
                return {}, None
            paso = max(1, len(nodos) // 4000)
            gx, gy, z = dm.rejilla_idw(nodos[::paso], caja, n=n)
        rejilla = (gx, gy, [list(f) for f in z])
        if geoms:
            zona = QgsGeometry.unaryUnion(geoms)
            if zona is not None and not zona.isEmpty():
                zona = zona.buffer(5.0, 4)
                for j, y in enumerate(gy):
                    for i, x in enumerate(gx):
                        if not zona.contains(QgsGeometry.fromPointXY(QgsPointXY(x, y))):
                            z[j][i] = None
        return dm.curvas_de_nivel(gx, gy, z, 1.0), rejilla

    def verificar_presiones(self):
        red = self.red
        if red is None or not any(n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(
                traducir("Calcule primero la red: el golpe de ariete necesita las velocidades y "
                "las presiones de trabajo."),
                "error",
            )
            return
        valor, ok = QInputDialog.getDouble(
            self.panel,
            traducir("Golpe de ariete"),
            traducir("Tiempo de cierre de las válvulas (s).\n"
            "La parada de la bomba no se pregunta: sale de Mendiluce."),
            self._tiempo_cierre(),
            0.1,
            3600.0,
            1,
        )
        if not ok:
            return
        self._tiempo_cierre_valvula = valor
        self._informe_presiones(red, valor)

    def _informe_presiones(self, red, valor: float, avisar: bool = True):
        """Presión nominal y golpe de ariete de `red`, al panel. Con
        `avisar=False` (al reponer lo de la sesión anterior) no trae la pestaña
        al frente ni repite los avisos."""
        if hasattr(self, "_alivios_al_dia") and red is self.red:
            self._alivios_al_dia()
        turnos = self._turnos_calculados(red)
        filas = pres_mod.verificar_pn(red, turnos=turnos or None)
        escenarios = self._escenarios_de_ariete(red, valor)
        self._escenarios_ariete = escenarios

        malas = [f for f in filas if f.excede_trabajo or f.excede_estatica]
        if avisar:
            self._anotar_presiones(len(malas))
        partes = [traducir("<h3>Presión nominal</h3>")]
        if turnos:
            partes.append(traducir("<p><small>La presión de trabajo de cada tubería es la mayor que le "
                          "toca en cualquiera de los turnos.</small></p>"))
        if not filas:
            partes.append(traducir("<p>Ninguna tubería tiene clase conocida.</p>"))
        elif malas:
            partes.append(traducir("<p><b>{len_malas} de {len_filas} tuberías pasan su presión nominal.</b></p>").format(len_malas=len(malas), len_filas=len(filas)))
            partes.append(pres_mod.tabla_html(filas, solo_problemas=True))
        else:
            partes.append(traducir("<p>Las {len_filas} tuberías con clase conocida trabajan dentro de su presión nominal. Las más cargadas:</p>").format(len_filas=len(filas)))
            partes.append(pres_mod.tabla_html(sorted(filas, key=lambda f: -f.uso_pct)[:10]))
        nota_parada = pres_mod.nota_variador(red, turnos) if turnos else ""
        if nota_parada:
            partes.append(f"<p><small>{nota_parada}</small></p>")
        alivios = pres_mod.alivios_de(red)
        if alivios:
            partes.append(traducir("<p><small>Red parada con válvula de alivio en ")
                          + ", ".join(f"{n} (tarada a {t:g} m)" for n, t in alivios.items())
                          + ".</small></p>")
        for malo in pres_mod.alivios_mal_escritos(red):
            partes.append(traducir("<p style='color:#b45309'>Válvula de alivio sin usar: «{malo}». Va como nudo=tarado y el nudo tiene que existir.</p>").format(malo=malo))
        partes.append(traducir("<h3>Golpe de ariete</h3>"))
        partes.append(ariete_mod.tabla_html(escenarios))
        if turnos:
            partes.append(traducir("<p><small>Con turnos, cada maniobra es la del turno que peor la "
                          "deja; entre paréntesis, cuál.</small></p>"))
        simulado = self._nota_calderin_simulado()
        if simulado:
            partes.append(f"<p><b>{simulado}</b></p>")
        self.panel.mostrar_resumen("".join(partes), "verificaciones", avisar)
        if not avisar:
            return

        for problema in revision_mod.presion_nominal(red, turnos or None):
            self.panel.mensaje(f"{problema.titulo}. {problema.detalle}", "aviso")
        textos = ariete_mod.mensajes(escenarios)
        for t in textos:
            self.panel.mensaje(t, "aviso")
        for t in ariete_mod.mensajes_proteccion(escenarios):
            self.panel.mensaje(t, "info")
        if simulado:
            self.panel.mensaje(simulado, "info")
        if nota_parada:
            self.panel.mensaje(nota_parada, "info")
        if not malas and not textos:
            self.panel.mensaje(
                traducir("Presiones y golpe de ariete dentro de la clase de las tuberías."), "ok"
            )

    # ------------------------------------------------------------------
    # metrado
    # ------------------------------------------------------------------

    def _sectores_de_capas(self) -> Tuple[Dict[str, str], Dict[str, str]]:
        """{id: subunidad} de tramos y de nodos.

        Manda el campo `subunidad` de cada elemento. Lo que no lo tiene (todo
        lo dibujado antes de la 0.39.2, que no lo llenaba, o lo dibujado sin
        subunidad elegida) se ubica por su posición en la capa de subunidades: el
        nodo por su punto y el tramo por su punto medio. Sin esto, una red
        dibujada dentro de sus subunidades salía entera «(sin subunidad)».
        """
        from ..gis import sectores as sectores_mod

        faltan_t: Dict[str, Tuple[float, float]] = {}
        faltan_n: Dict[str, Tuple[float, float]] = {}

        def leer(capa, faltan, linea):
            salida = {}
            try:
                for f in capa.getFeatures():
                    ident = f["id"]
                    if ident in (None, ""):
                        continue
                    sub = f["subunidad"] if capa.fields().indexOf("subunidad") >= 0 else None
                    if sub not in (None, "") and str(sub).upper() != "NULL":
                        salida[str(ident)] = str(sub)
                        continue
                    punto = _punto_de(f.geometry(), linea)
                    if punto is not None:
                        faltan[str(ident)] = punto
            except Exception:  # noqa: BLE001  capa sin el campo, o que no es capa
                return salida
            return salida

        sector_tramo = leer(self.capa_tramos, faltan_t, True)
        sector_nodo = leer(self.capa_nodos, faltan_n, False)
        if faltan_t or faltan_n:
            try:
                capa = self._buscar_capa_sectores()
                crs = self._crs_red()
                if capa is not None:
                    loc = sectores_mod.LocalizadorSectores(capa, crs)
                    if not loc.vacio:
                        for destino, faltan in ((sector_tramo, faltan_t), (sector_nodo, faltan_n)):
                            for ident, (x, y) in faltan.items():
                                nombre = loc.sector(x, y)
                                if nombre:
                                    destino[ident] = nombre
            except Exception:  # noqa: BLE001  sin sectores las tablas salen igual
                silenciado()
                pass
        return sector_tramo, sector_nodo

    def _red_para_informe(self):
        """La red calculada si la hay; si no, la del dibujo sin calcular."""
        if self.red is not None:
            return self.red
        return self._construir_red_laxa()

    def _calcular_metrado(self, red, desperdicio: float = 0.0):
        if hasattr(self, "_precios_al_dia"):
            self._precios_al_dia()
            try:                       # y la red del informe, si es otra copia
                from ..core.catalogo import precios_al_dia
                precios_al_dia(red, self.panel.catalogo_tuberias)
            except Exception:  # noqa: BLE001
                silenciado()
        sector_tramo, sector_nodo = self._sectores_de_capas()
        valvula = getattr(self.panel, "valvula_subunidad", lambda: "hidráulica")()
        return metrado_mod.calcular(red, sector_tramo, sector_nodo, desperdicio,
                                    ventosas=getattr(self, "_ventosas", None),
                                    vertices=self._quiebres_de_tramos(),
                                    valvula_subunidad=valvula)

    def _quiebres_de_tramos(self) -> Dict[str, list]:
        """{tramo: puntos} de los tramos que no son laterales y tienen quiebres.

        Para contar los codos que hay dentro de un tramo: una matriz dibujada
        con varios vértices es un solo tramo entre dos nodos.
        """
        salida: Dict[str, list] = {}
        try:
            for f in self.capa_tramos.getFeatures():
                if str(f["tipo"] or "") == "lateral":
                    continue
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue
                partes = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
                puntos = [(p.x(), p.y()) for parte in partes for p in parte]
                if len(puntos) >= 3:
                    salida[str(f["id"])] = puntos
        except Exception:  # noqa: BLE001 - sin geometría, sin esos codos
            silenciado()
            return {}
        return salida

    def exportar_metrado(self):
        red = self._red_para_informe()
        if red is None:
            return
        desperdicio, ok = QInputDialog.getDouble(
            self.panel,
            traducir("Metrado de materiales"),
            traducir("Porcentaje que se suma a la tubería por empalmes, cortes y desperdicio:"),
            getattr(self, "_desperdicio_metrado", 0.0),
            0.0,
            50.0,
            1,
        )
        if not ok:
            return
        self._desperdicio_metrado = desperdicio
        m = self._calcular_metrado(red, desperdicio)
        self._metrado = m
        self.panel.mostrar_resumen("<h3>Metrado</h3>" + metrado_mod.tabla_html(m), "informes")

        ruta, filtro = QFileDialog.getSaveFileName(
            self.panel,
            traducir("Guardar el metrado"),
            self._nombre_sugerido("metrado", ".xlsx"),
            traducir("Libro de Excel (*.xlsx);;CSV para Excel en español (*.csv)"),
        )
        if not ruta:
            return
        if not os.path.splitext(ruta)[1]:
            ruta += ".csv" if "csv" in (filtro or "").lower() else ".xlsx"
        try:
            if ruta.lower().endswith(".csv"):
                metrado_mod.escribir_csv(m, ruta)
            else:
                metrado_mod.escribir_xlsx(m, ruta)
        except OSError as exc:
            self.panel.mensaje(traducir("No se pudo guardar el metrado: {exc}").format(exc=exc), "error")
            return
        self.panel.mensaje(traducir("Metrado guardado en {ruta}").format(ruta=ruta), "ok")

    # ------------------------------------------------------------------
    # memoria de cálculo
    # ------------------------------------------------------------------

    def _datos_del_proyecto(self) -> Tuple[str, str]:
        """Título y autor tal como están en Proyecto › Propiedades › Metadatos."""
        titulo = autor = ""
        try:
            proyecto = QgsProject.instance()
            titulo = proyecto.title() or ""
            if not titulo:
                titulo = proyecto.baseName() or ""
            autor = proyecto.metadata().author() or ""
        except Exception:  # noqa: BLE001  QGIS sin proyecto abierto, o un doble
            silenciado()
            pass
        return titulo, autor

    def _nombre_sugerido(self, prefijo: str, extension: str) -> str:
        titulo, _autor = self._datos_del_proyecto()
        base = f"{prefijo}_{titulo}" if titulo else prefijo
        base = "".join(c if c.isalnum() or c in "-_ " else "_" for c in base).strip()
        carpeta = ""
        try:
            carpeta = QgsProject.instance().homePath() or ""
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        return os.path.join(carpeta, base + extension) if carpeta else base + extension

    def componer_memoria(self) -> str:
        """El HTML de la memoria con todo lo que el plugin tiene a mano."""
        if hasattr(self, "_alivios_al_dia"):
            self._alivios_al_dia()
        if hasattr(self, "_precios_al_dia"):
            self._precios_al_dia()
        red = self._red_para_informe()
        if red is None:
            return ""
        titulo, autor = self._datos_del_proyecto()
        avisos = []
        try:
            avisos = [
                f"{p.titulo}." for p in revision_mod.revisar(
                    red, turnos=self._turnos_calculados(red) or None) if not p.bloquea
            ]
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        tr = getattr(self, "_transitorio", None)
        info = (getattr(self, "_transitorio_info", None) or {}) if tr is not None else {}
        datos = memoria_mod.DatosMemoria(
            red=red,
            proyecto=titulo,
            autor=autor,
            motor=getattr(self, "_etiqueta_motor", "") or "",
            res_solver=self.res_solver if red is self.red else None,
            # la ADT de los turnos vale aunque la red entera no esté calculada:
            # sale de las redes de cada turno
            res_adt=(self.res_adt if red is self.red or getattr(self, "_adt_turnos", None)
                     else None),
            res_agronomia=self.res_agronomia,
            resumen_agronomia=(self._resumen_agronomia()
                               if hasattr(self, "_resumen_agronomia") else ()),
            plan_turnos=self.plan_turnos,
            redes_turnos=self._turnos_calculados(red),
            resultados_turnos=getattr(self, "resultados_turnos", None) or (),
            tiempo_cierre=self._tiempo_cierre(),
            comparacion=getattr(self, "_comparacion", None),
            adt_turnos=getattr(self, "_adt_turnos", None) or (),
            turno_diseno=getattr(self, "_turno_diseno", None),
            bombas_sugeridas=getattr(self, "_bombas_sugeridas", None) or (),
            npsh=getattr(self, "_npsh", None),
            ventosas=getattr(self, "_ventosas", None),
            subunidades=getattr(self, "_subunidades", None) if red is self.red else None,
            economia=getattr(self, "_economia", None) if red is self.red else None,
            lavado=getattr(self, "_lavado", None) if red is self.red else None,
            reguladoras=getattr(self, "_reguladoras", None) if red is self.red else None,
            cabezal=self._revision_del_cabezal_o_nada() if red is self.red else None,
            variador=getattr(self, "_variador", None) if red is self.red else None,
            escenario_variador=(getattr(self, "_escenario_variador", None)
                                if red is self.red else None),
            nota_variador=self._nota_variador() if red is self.red else "",
            clases=getattr(self, "_clases", None) if red is self.red else None,
            transitorio=tr if red is self.red else None,
            transitorio_turnos=info.get("turnos", ()) if red is self.red else (),
            transitorio_peor=info.get("peor", ""),
            transitorio_calderin_l=info.get("calderin_l"),
            pn_min=info.get("pn_min"),
            reajuste_consignas=self._reajuste_activo(),
            moneda=self.panel.moneda() if hasattr(self.panel, "moneda") else "",
            metrado=self._calcular_metrado(red, getattr(self, "_desperdicio_metrado", 0.0)),
            avisos=avisos,
        )
        return memoria_mod.componer(datos)

    # ------------------------------------------------------------------
    # plano
    # ------------------------------------------------------------------

    def plano_del_proyecto(self):
        """Composición de impresión con la planta, los rótulos de obra, el perfil
        y el cajetín, en la hoja que haga falta para que se lea impresa."""
        from ..core import plano as plano_mod
        from ..gis import capas as capas_mod
        from ..gis import plano as plano_gis
        from ..gui.dialogo_plano import DialogoPlano

        if not self._asegurar_capas():
            return
        red = self._red_para_informe()
        titulo, autor = self._datos_del_proyecto()
        previas = getattr(self, "_opciones_plano", None) or {}
        hay_resultados = red is not None and any(
            n.presion is not None for n in red.nodos.values())
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dialogo = DialogoPlano(
            padre, previas.get("titulo") or titulo, previas.get("autor") or autor,
            previas.get("papel", plano_mod.AUTOMATICO), previas.get("perfil", True),
            hay_resultados, previas.get("lamina", "1 de 1"), previas.get("rotulos", True),
            hay_agronomia=bool(self._resumen_agronomia()) if hasattr(
                self, "_resumen_agronomia") else False,
            con_agronomia=previas.get("agronomia", True),
            hay_turnos=bool(getattr(getattr(self, "plan_turnos", None), "turnos", None)),
            con_programacion=previas.get("programacion", True),
            con_diseno=previas.get("diseno", True),
            compacto=previas.get("compacto", True),
            con_mapa_turnos=previas.get("mapa_turnos", True),
            membrete=self._membrete_guardado(),
            con_membrete=previas.get("membrete", not self._membrete_guardado().vacio),
        )
        if not dialogo.exec():
            return
        op = dialogo.opciones()
        self._opciones_plano = op
        membrete = dialogo.membrete() if hasattr(dialogo, "membrete") else None
        if membrete is not None:
            self._guardar_membrete(membrete)
        if not op.get("membrete"):
            membrete = None

        proyecto = QgsProject.instance()
        sectores = self._buscar_capa_sectores() if hasattr(self, "_buscar_capa_sectores") else None
        capas_mapa = [c for c in (self.capa_tramos, self.capa_nodos, sectores) if c is not None]
        extras = [c for c in proyecto.mapLayers().values()
                  if c.name() in (capas_mod.CAPA_VENTOSAS, capas_mod.CAPA_REGULADORAS)]

        # la hoja y la escala, antes que los rótulos: se colocan con ella
        con_perfil = bool(op["perfil"] and red is not None)
        agronomia = (self._resumen_agronomia(compacto=True)
                     if op.get("agronomia") and hasattr(self, "_resumen_agronomia") else [])
        con_agro = bool(agronomia)
        caja = plano_gis.extension(capas_mapa, proyecto)
        subunidades = self._subunidades_del_plano() if op.get("rotulos") else []
        cuadros = self._cuadros_del_plano(op)
        renglones, cols, reserva = (0, 0), None, 0.0
        if cuadros:
            from ..core import cuadros_plano as cp

            compacto = cuadros["compacto"]
            renglones = cp.renglones(cuadros.get("programacion"), cuadros.get("diseno") or [],
                                     compacto)
            cols = cp.columnas(cuadros.get("diseno") or [], compacto)
            reserva = plano_mod.RESERVA_TURNOS if cuadros.get("mapa_turnos") else 0.0
        papel, escala = op["papel"], 0
        if caja is not None and not proyecto.crs().isGeographic():
            if papel == plano_mod.AUTOMATICO:
                lados = sorted(math.sqrt(s.area_ha * 1e4) for s in subunidades if s.area_ha > 0)
                lado = lados[len(lados) // 2] if lados else 0.0
                papel, escala = plano_mod.elegir_papel(caja.width(), caja.height(), lado,
                                                       con_perfil, con_agronomia=con_agro,
                                                       filas_agronomia=plano_mod.filas_cuadro(
                                                           agronomia), cuadros=renglones,
                                                       cols=cols, reserva=reserva,
                                                       minimo="A3" if membrete is not None and not membrete.vacio else "A4")
            else:
                franja = 0.0
                if cuadros:
                    ub = plano_mod.ubicar_cuadros(papel, con_perfil, con_agro, renglones, cols,
                                                  reserva)
                    franja = ub.alto if ub.en_franja else 0.0
                escala = plano_mod.escala_para(caja.width(), caja.height(),
                                               plano_mod.disposicion(papel, con_perfil,
                                                                     con_agro, franja)["mapa"])
        if papel == plano_mod.AUTOMATICO:
            papel = "A3"
        if cuadros:
            cuadros["ubicacion"] = plano_mod.ubicar_cuadros(papel, con_perfil, con_agro,
                                                            renglones, cols, reserva)
        franja_final = (cuadros["ubicacion"].alto
                        if cuadros and cuadros["ubicacion"].en_franja else 0.0)

        imagen = ""
        if con_perfil:
            imagen = self._imagen_perfil_critico(
                red, plano_mod.disposicion(papel, True, con_agro, franja_final)["perfil"])
            if not imagen:
                self.panel.mensaje(traducir("No se pudo dibujar el perfil: el plano sale sin él."),
                                   "aviso")

        capas_rotulos = []
        if op.get("rotulos") and red is not None and escala:
            capas_rotulos = self._rotulos_del_plano(red, subunidades, escala)
        fundo = None
        try:
            from ..gis import lotes as lotes_mod
            fundo = lotes_mod.buscar_lotes()
        except Exception:  # noqa: BLE001
            fundo = None
        # sin foto ni capas de resultados: el plano de obra lleva la red y sus rótulos
        visibles = (capas_rotulos + extras
                    + [c for c in (self.capa_nodos, self.capa_tramos, sectores, fundo)
                       if c is not None]) if capas_rotulos else None

        nombre = f"AGROFT · {op['titulo']}"
        with self._espera(traducir("Armando el plano…")):
            layout = plano_gis.crear(
                nombre, capas_mapa, capas_mapa + extras, op["titulo"], op["autor"],
                red=red, papel=papel, imagen_perfil=imagen, lamina=op["lamina"],
                escala=escala, capas_visibles=visibles, con_clave=bool(capas_rotulos),
                estilos=plano_gis.estilos_de_obra(self.capa_tramos, self.capa_nodos, sectores,
                                                  getattr(self.panel, "catalogo_tuberias", None))
                if capas_rotulos and hasattr(plano_gis, "estilos_de_obra") else None,
                agronomia=agronomia,
                cuadros=cuadros,
                membrete=membrete,
            )
        try:
            self.iface.openLayoutDesigner(layout)
        except (AttributeError, RuntimeError):
            pass
        escala_txt = f"1:{escala:,}".replace(",", " ") if escala else ""
        self.panel.mensaje(
            traducir("Plano «{nombre}» en {papel} a escala {escala_txt}, en el Administrador de composiciones del proyecto: se abrió en el diseñador para retocarlo y exportarlo a PDF.").format(nombre=nombre, papel=papel, escala_txt=escala_txt)
            + (traducir(" Los rótulos están en las capas «Plano · rótulos» y «Plano · flechas»: si "
               "alguno se monta con otro, edite la capa y mueva el punto; al volver a armar "
               "el plano se rehacen.") if capas_rotulos else "")
            + (traducir(" La imagen del perfil quedó en {imagen}.").format(imagen=imagen) if imagen else "")
            + (self._texto_cuadros_plano(cuadros) if cuadros else ""),
            "ok",
        )

    def _cuadros_del_plano(self, op: dict):
        """{"programacion", "diseno"} para el plano, según lo pedido; None sin nada."""
        from ..core import cuadros_plano as cp

        prog = None
        if op.get("programacion"):
            plan = getattr(self, "plan_turnos", None)
            cultivo, emisor_txt = "", ""
            res = getattr(self, "res_agronomia", None)
            d = getattr(res, "datos", None) if res is not None and getattr(res, "ok", False) \
                else None
            if d is not None:
                cultivo = d.cultivo or ""
                try:
                    nombre = d.emisor if d.sistema.es_localizado else d.aspersor
                except AttributeError:
                    nombre = getattr(d, "emisor", "")
                catalogo = getattr(self.panel, "catalogo_emisores", None)
                try:
                    emisor = catalogo.buscar(nombre) if catalogo is not None and nombre else None
                except Exception:  # noqa: BLE001
                    emisor = None
                emisor_txt = cp.texto_emisor(emisor, nombre or "")
            if not emisor_txt:
                emisor_txt = self._emisor_de_la_red()
            prog = cp.programacion(plan, cultivo, emisor_txt)
            if prog is not None and hasattr(self, "_nota_variador"):
                try:
                    prog.variador = self._nota_variador()
                except Exception:  # noqa: BLE001  la nota no impide el plano
                    silenciado()
        filas = []
        if op.get("diseno") and self.red is not None and any(
                n.presion is not None for n in self.red.nodos.values()):
            subunidades = getattr(self, "_subunidades", None)
            if not subunidades:
                try:
                    subunidades = self._evaluar_subunidades(self.red, avisar=False)
                except Exception:  # noqa: BLE001  sin revisión, sin cuadro
                    subunidades = None
            try:
                filas = cp.diseno_hidraulico(self.red, subunidades or [],
                                             getattr(self, "plan_turnos", None))
            except Exception as exc:  # noqa: BLE001  el cuadro no tumba el plano
                self.panel.mensaje(traducir("No se pudo armar el cuadro de diseño hidráulico: {exc}").format(exc=exc),
                                   "aviso")
                filas = []
        if prog is None and not filas:
            return None
        salida = {"programacion": prog, "diseno": filas, "compacto": op.get("compacto", True)}
        if prog is not None and op.get("mapa_turnos"):
            capa = self._buscar_capa_sectores() if hasattr(self, "_buscar_capa_sectores") else None
            if capa is not None and "turno" in capa.fields().names():
                lista = [(t.numero, cp.rango_nombres(cp.nombres_limpios(
                    [u.nombre for u in t.unidades])) + f" · {t.caudal_ls:.2f} L/s")
                    for t in prog.turnos]
                salida["mapa_turnos"] = {"capa": capa, "tramos": self.capa_tramos,
                                         "turnos": lista}
        return salida

    def _emisor_de_la_red(self) -> str:
        """El emisor más usado en la red, con su ficha del catálogo: para el
        cuadro cuando el diseño agronómico no nombra uno."""
        from collections import Counter

        from ..core import cuadros_plano as cp

        red = getattr(self, "red", None)
        if red is None:
            return ""
        cuenta = Counter(n.emisor.nombre for n in red.emisores() if n.emisor is not None)
        if not cuenta:
            return ""
        nombre = cuenta.most_common(1)[0][0]
        emisor = None
        try:
            catalogo = getattr(self.panel, "catalogo_emisores", None)
            emisor = catalogo.buscar(nombre) if catalogo is not None else None
        except Exception:  # noqa: BLE001
            emisor = None
        return cp.texto_emisor(emisor, nombre)

    CLAVE_MEMBRETE = "plano/membrete"

    def _membrete_guardado(self):
        """El membrete guardado en el proyecto (vacío si no hay)."""
        import json

        from ..core.plano import Membrete

        try:
            texto, ok = QgsProject.instance().readEntry("agroft_hidraulica", self.CLAVE_MEMBRETE, "")
            return Membrete.de_dict(json.loads(texto)) if ok and texto else Membrete()
        except Exception:  # noqa: BLE001
            return Membrete()

    def _guardar_membrete(self, membrete) -> None:
        """En el proyecto: vuelve al abrirlo después de guardarlo (Ctrl+S)."""
        import json

        try:
            QgsProject.instance().writeEntry("agroft_hidraulica", self.CLAVE_MEMBRETE,
                                             json.dumps(membrete.a_dict(), ensure_ascii=False))
        except Exception:  # noqa: BLE001
            silenciado()
            pass

    @staticmethod
    def _texto_cuadros_plano(cuadros: dict) -> str:
        ub = cuadros.get("ubicacion")
        if ub is None:
            return ""
        if ub.en_franja:
            return (traducir(" Los cuadros de programación y diseño hidráulico van bajo el mapa, con letra de {ub_letra:g} pt.").format(ub_letra=ub.letra))
        return (traducir(" Los cuadros de programación y diseño hidráulico no cabían bajo el mapa "
                "con letra legible: van en hoja(s) más de la misma composición."))

    def _subunidades_del_plano(self):
        """Las subunidades de la capa con su turno, su área y el punto donde va su
        bloque de rótulos (el más alejado del borde, dentro del polígono)."""
        from ..core import rotulos_plano as rp

        salida = []
        capa_s = self._buscar_capa_sectores() if hasattr(self, "_buscar_capa_sectores") else None
        if capa_s is None:
            return salida
        nombres = [c.name() for c in capa_s.fields()]
        for f in capa_s.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            try:
                centro = g.poleOfInaccessibility(0.5)[0].asPoint()
            except Exception:  # noqa: BLE001
                centro = g.pointOnSurface().asPoint()
            partes = g.asMultiPolygon() if g.isMultipart() else [g.asPolygon()]
            anillo = [(q.x(), q.y()) for q in partes[0][0]] if partes and partes[0] else []
            salida.append(rp.SubunidadPlano(
                str(f["nombre"] or "") if "nombre" in nombres else "",
                str(f["turno"] or "") if "turno" in nombres and f["turno"] is not None else "",
                g.area() / 1e4, (centro.x(), centro.y()), anillo))
        return salida

    def _rotulos_del_plano(self, red, subunidades, escala: int):
        """Calcula los rótulos de obra y los deja en sus capas. Devuelve las capas."""
        from ..core import rotulos_plano as rp
        from ..gis import rotulos_plano as rp_gis

        presiones, caudales = self._presiones_de_valvulas(red)
        geoms = self._geometrias_tramos()

        def traza(t):
            pts = geoms.get(t.id)
            if pts:
                return pts
            a, b = red.nodos.get(t.nodo_ini), red.nodos.get(t.nodo_fin)
            return [(a.x, a.y), (b.x, b.y)] if a is not None and b is not None else []

        res = rp.construir(red, traza, subunidades, escala / 1000.0, presiones, caudales)
        c_rot, c_gui, msgs = rp_gis.escribir(self.capa_tramos, res)
        self.panel.mensajes(msgs + res.avisos, "info" if c_rot is not None else "error")
        return [c for c in (c_rot, c_gui) if c is not None]

    def _presiones_de_valvulas(self, red):
        """({válvula: presión aguas abajo}, {subunidad: caudal L/s}), cada una del
        turno en que riega; sin turnos, de la red calculada entera."""
        from ..core.red import TipoTramo

        presiones, caudales = {}, {}
        redes = [r for _t, r, *_x in (getattr(self, "_redes_turnos", None) or [])]
        for t in red.tramos.values():
            if t.tipo != TipoTramo.VALVULA or not t.subunidad:
                continue
            for r in redes + [red]:
                tv = r.tramos.get(t.id)
                n = r.nodos.get(t.nodo_fin)
                if tv is None or n is None or n.presion is None:
                    continue
                if abs(tv.caudal_m3s or 0.0) > 1e-7 or r is red:
                    presiones[t.id] = n.presion
                    if abs(tv.caudal_m3s or 0.0) > 1e-7:
                        caudales[t.subunidad] = caudales.get(t.subunidad, 0.0) \
                            + abs(tv.caudal_m3s) * 1000.0
                    break
        return presiones, caudales

    def _imagen_perfil_critico(self, red, caja) -> str:
        """PNG del perfil desde la fuente hasta el nodo crítico. Ruta o ""."""
        from ..core import adt as adt_mod
        from ..core import perfil as perfil_mod
        from ..gis import plano as plano_gis
        from ..gui import perfil as gui_perfil

        critico = getattr(self.res_adt, "nodo_critico", "") if self.res_adt is not None else ""
        if not critico or critico not in red.nodos:
            nodo = adt_mod._nodo_critico(red)
            critico = nodo.id if nodo is not None else ""
        enlace = red.arbol().get(critico) if critico else None
        if not enlace:
            return ""
        tid = enlace[1]
        ruta = perfil_mod.ruta_desde_fuente(red, tid)
        terreno = None
        if ruta is not None and hasattr(self, "_terreno_de"):
            try:
                terreno = self._terreno_de(red, ruta[0], ruta[1])
            except Exception:  # noqa: BLE001  sin MDE, el terreno sale de los nodos
                terreno = None
        p = perfil_mod.perfil_hasta(red, tid, terreno)
        if p.vacio:
            return ""
        destino = plano_gis.ruta_imagen()
        ok = gui_perfil.imagen(p, destino, int(caja.ancho * 4), int(caja.alto * 4))
        return destino if ok else ""

    def _reajuste_activo(self):
        chk = getattr(self.panel, "chk_reajustar_consignas", None)
        try:
            return bool(chk.isChecked()) if chk is not None else None
        except RuntimeError:
            return None

    def _revision_del_cabezal_o_nada(self):
        try:
            return self._revision_del_cabezal()
        except Exception:  # noqa: BLE001 - la memoria sale sin esa sección
            silenciado()
            return None

    def exportar_memoria(self):
        from ..gui import exportar as exportar_mod

        if self.red is None:
            self.panel.mensaje(
                traducir("La red no está calculada: la memoria saldrá sin resultados hidráulicos, "
                "golpe de ariete ni ADT. Calcule antes para tenerla completa."),
                "aviso",
            )
        html = self.componer_memoria()
        if not html:
            return
        previa = getattr(self, "_ruta_memoria", None)
        ruta, _filtro = QFileDialog.getSaveFileName(
            self.panel,
            traducir("Guardar la memoria de cálculo"),
            previa or self._nombre_sugerido("memoria", ".pdf"),
            exportar_mod.filtro_dialogo(),
        )
        if not ruta:
            return
        self._escribir_memoria(html, ruta)

    def _escribir_memoria(self, html: str, ruta: str) -> bool:
        from datetime import datetime

        from ..gui import exportar as exportar_mod

        try:
            with self._espera(traducir("Escribiendo la memoria de cálculo…")):
                final = exportar_mod.exportar(html, ruta)
        except OSError as exc:
            self.panel.mensaje(traducir("No se pudo guardar la memoria: {exc}").format(exc=exc), "error")
            return False
        self.panel.mensaje(traducir("Memoria de cálculo guardada en {final}").format(final=final), "ok")
        self._memoria_guardada = datetime.now()
        if hasattr(self, "_guardar_extras"):
            self._guardar_extras()
        if final != getattr(self, "_ruta_memoria", None):
            self._ruta_memoria = final
            programar = getattr(self, "_programar_guardado", None)
            if programar is not None:
                programar()
        return True

    def memoria_desactualizada(self) -> bool:
        """¿Se guardó una memoria y después se volvió a calcular?"""
        guardada = getattr(self, "_memoria_guardada", None)
        calculado = getattr(self, "_calculado_a", None)
        return bool(guardada and calculado and calculado > guardada)

    def actualizar_memoria(self):
        """Reescribe la memoria donde se guardó la última vez, con lo de ahora."""
        import os

        ruta = getattr(self, "_ruta_memoria", None)
        if not ruta or not os.path.isdir(os.path.dirname(os.path.abspath(ruta))):
            self.exportar_memoria()
            return
        if self.red is None:
            self.panel.mensaje(traducir("Calcule primero la red: la memoria se actualiza con los "
                               "resultados del último cálculo."), "error")
            return
        html = self.componer_memoria()
        if html:
            self._escribir_memoria(html, ruta)

    def _avisar_memoria_vieja(self):
        """Tras un cálculo: la memoria guardada ya no es la de estos resultados."""
        ruta = getattr(self, "_ruta_memoria", None)
        guardada = getattr(self, "_memoria_guardada", None)
        # una vez por memoria: el reajuste de consignas recalcula hasta dos veces
        if ruta and guardada and getattr(self, "_memoria_avisada", None) != guardada:
            self._memoria_avisada = guardada
            self.panel.mensaje(
                traducir("La memoria guardada en {ruta} es de antes de este cálculo. «Actualizar la memoria» (Análisis) la reescribe con los resultados nuevos.").format(ruta=ruta), "info")


def _punto_de(geometria, linea: bool):
    """El punto del elemento: el del nodo, o la mitad del tramo."""
    try:
        if geometria is None or geometria.isEmpty():
            return None
        if linea:
            medio = geometria.interpolate(geometria.length() / 2.0)
            p = medio.asPoint()
        else:
            p = geometria.asPoint()
        return (p.x(), p.y())
    except Exception:  # noqa: BLE001
        silenciado()
        return None


class _nada:
    """Un `with` que no hace nada (cuando no hay barra de espera)."""

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False
