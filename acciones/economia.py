"""Subunidades y costos: las dos revisiones de diseño que siguen al cálculo.

* «Subunidades y tolerancia de caudal» se hace sola al terminar cada cálculo
  y se puede repetir desde el menú Análisis: cambia con el reparto o la
  tolerancia sin tener que recalcular.
* «Costos y energía» necesita la red calculada; la ADT, para poner la energía
  total, y los turnos si los hay, para que cada uno cuente sus horas.
"""

from __future__ import annotations

from ..core.registro import silenciado
from ..compat import vivo
from ..core import economia as eco_mod
from ..core import subunidades as su_mod
from ..core import tablas as tb
from ..core.red import TipoNodo
from ..gis import resultados as res_mod
from .comun import paso_deshacible
from ..core.i18n import tr


class AccionesEconomia:
    """Mixin del plugin. Usa `self.panel`, `self.red` y lo que dejó la ADT."""

    # ------------------------------------------------------------------
    # subunidades
    # ------------------------------------------------------------------

    def _evaluar_subunidades(self, red, avisar: bool = True):
        """Evalúa las subunidades de la red calculada y las publica."""
        if red is None:
            return None
        try:
            _sector_tramo, sector_nodo = self._sectores_de_capas()
        except Exception:  # noqa: BLE001  sin capa de sectores sale igual
            sector_nodo = {}
        parametros = self.panel.leer_parametros() if vivo(self.panel) else red.parametros
        red.parametros.tolerancia_caudal = parametros.tolerancia_caudal
        red.parametros.reparto_lateral = getattr(parametros, "reparto_lateral", 0.55)
        red.parametros.margen_autocompensante = getattr(parametros, "margen_autocompensante",
                                                        2.0)
        subunidades = su_mod.evaluar(red, sector_nodo=sector_nodo)
        self._subunidades = subunidades
        if avisar and vivo(self.panel):
            r = su_mod.resumen(subunidades)
            self.panel.mensajes(su_mod.mensajes(subunidades),
                                "aviso" if r["no_cumplen"] else "ok")
        dock = self._dock_resultados() if hasattr(self, "_dock_resultados") else None
        if dock is not None:
            dock.poner_subunidades(tb.filas_subunidades(subunidades),
                                   self._texto_subunidades(subunidades, parametros))
        return subunidades

    def _texto_subunidades(self, subunidades, parametros) -> str:
        r = su_mod.resumen(subunidades)
        tol = parametros.tolerancia_caudal * 100
        reparto = getattr(parametros, "reparto_lateral", 0.55) * 100
        n = r["evaluadas"]
        cabecera = (
            f"<p>{n} subunidad{'es' if n != 1 else ''} evaluada{'s' if n != 1 else ''} "
            f"con una variación de caudal admisible del {tol:g} % y un reparto de "
            f"{reparto:.0f} % para el lateral y {100 - reparto:.0f} % para el portalateral. "
        )
        if r["no_cumplen"]:
            k = r["no_cumplen"]
            cabecera += f"<b>{k} no cumple{'n' if k != 1 else ''}.</b>"
        elif n:
            cabecera += tr("Todas cumplen.") if n != 1 else tr("Cumple.")
        cabecera += (
            tr("</p><p>hf es la pérdida de carga (fricción y locales) en el lateral más "
            "desfavorable y en el portalateral; Δz, su desnivel (+ sube). Se dan siempre, "
            "cumpla o no la subunidad. Para cambiar la tubería del portalateral, use "
            "Edición → Redimensionar terciaria.</p><p>Elija una fila para ver el detalle.</p>")
        )
        return cabecera

    def revisar_subunidades(self):
        if self.red is None:
            self.panel.mensaje(
                tr("Calcule primero la red: las subunidades se revisan con las presiones "
                "calculadas."),
                "error",
            )
            return
        self._evaluar_subunidades(self.red)
        dock = self._dock_resultados()
        if dock is not None:
            dock.ir_a("subunidades")

    # ------------------------------------------------------------------
    # lavado de laterales
    # ------------------------------------------------------------------

    def revisar_lavado(self):
        from ..core import lavado as lavado_mod

        if self.red is None:
            self.panel.mensaje(
                tr("Calcule primero la red: el lavado se compara con la presión que tiene "
                "la entrada de cada lateral regando."),
                "error",
            )
            return
        parametros = self.panel.leer_parametros()
        self.red.parametros.v_lavado = parametros.v_lavado
        try:
            _st, sector_nodo = self._sectores_de_capas()
        except Exception:  # noqa: BLE001
            sector_nodo = {}
        res = lavado_mod.analizar(self.red, getattr(self, "_subunidades", None), sector_nodo,
                                  v=parametros.v_lavado)
        self._lavado = res
        self.panel.mensajes(res.mensajes, "aviso" if res.malas else "ok")
        self.panel.mostrar_resumen(lavado_mod.tabla_html(res), "verificaciones")

    # ------------------------------------------------------------------
    # reguladoras
    # ------------------------------------------------------------------

    #: cálculos seguidos que puede lanzar el reajuste de consignas
    VUELTAS_REAJUSTE = 2

    def _reajustar_consignas(self, red, subunidades, motor: str) -> bool:
        """Lleva cada reductora de subunidad a la consigna que necesita y recalcula.

        La consigna buena deja el emisor más desfavorable de la subunidad en su
        mínimo de compensación más el margen del proyecto (2 m por omisión).
        Se hace después de cada cálculo si está marcado «Reajustar las
        consignas de las reductoras» (Parámetros del proyecto → Criterios de diseño), y se vuelve a calcular
        una vez con las consignas nuevas; si el segundo cálculo pide otro
        reajuste, otra más como mucho. True si lanzó un cálculo.
        """
        from ..core import reguladoras as reg_mod
        from ..gis.insertar_bomba import _cambiar

        chk = getattr(self.panel, "chk_reajustar_consignas", None)
        if chk is None or not chk.isChecked() or not subunidades:
            self._vueltas_reajuste = 0
            return False
        redes = (getattr(self, "_redes_turnos", None) or ()) \
            if getattr(self, "_composicion_turnos", None) is not None else ()
        reajustes = reg_mod.reajustar(red, subunidades, redes)
        if not reajustes:
            self._vueltas_reajuste = 0
            return False
        vueltas = getattr(self, "_vueltas_reajuste", 0)
        if vueltas >= self.VUELTAS_REAJUSTE:
            self._vueltas_reajuste = 0
            self.panel.mensaje(
                tr("Las consignas de {len_reajustes} reductora(s) siguen sin asentarse tras {vueltas} reajustes: revise esas subunidades a mano (").format(len_reajustes=len(reajustes), vueltas=vueltas)
                + ", ".join(r.valvula for r in reajustes[:8]) + ").", "aviso")
            return False
        escritas = [r for r in reajustes
                    if _cambiar(self.capa_tramos, r.valvula, {"consigna": r.despues})]
        if not escritas:
            return False
        try:
            self.capa_tramos.triggerRepaint()
        except (AttributeError, RuntimeError):
            pass
        margen = getattr(self.panel.leer_parametros(), "margen_autocompensante", 2.0)
        self.panel.mensajes(reg_mod.texto_reajustes(escritas, margen),
                            "aviso" if any(r.no_alcanza for r in escritas) else "ok")
        self._vueltas_reajuste = vueltas + 1
        self.panel.mensaje(tr("Recalculando con las consignas nuevas…"), "info")
        try:
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(0, lambda: self.correr_analisis(motor))
        except Exception:  # noqa: BLE001 - sin bucle de eventos, en el momento
            self.correr_analisis(motor)
        return True

    def proponer_reguladoras(self):
        from ..core import reguladoras as reg_mod
        from ..core import solver as solver_mod

        red = self.red
        if red is None:
            self.panel.mensaje(
                tr("Calcule primero la red: la consigna de cada reguladora sale de la "
                "presión que necesita su subunidad."),
                "error",
            )
            return
        subunidades = getattr(self, "_subunidades", None) or self._evaluar_subunidades(
            red, avisar=False)
        res = reg_mod.proponer(red, subunidades, getattr(self, "_redes_turnos", None) or ())
        if res.reguladoras:
            copia = reg_mod.con_reguladoras(red, res.reguladoras)
            try:
                with self._espera(tr("Calculando la red con las reguladoras…")):
                    if copia.es_ramificada():
                        solver_mod.resolver(copia)
                    else:
                        from ..core import epanet as epanet_mod

                        epanet_mod.simular(copia)
                from ..core import subunidades as su_mod

                reg_mod.comparar(res, subunidades, su_mod.evaluar(copia))
            except Exception as exc:  # noqa: BLE001  la propuesta vale sin la simulación
                res.mensajes.append(tr("No se pudo calcular la red con las válvulas: {exc}").format(exc=exc))
            self._publicar_reguladoras(res)
        self._reguladoras = res
        self.panel.mensajes(res.mensajes, "ok")
        self.panel.mostrar_resumen(reg_mod.tabla_html(res), "verificaciones")

    def ubicar_valvulas(self):
        """Pone en la red la válvula de la entrada de cada subunidad que se elija."""
        from ..gis import insertar_valvulas as iv
        from ..gui.dialogo_valvulas import DialogoValvulas, FilaValvula

        red = self.red
        if red is None:
            self.panel.mensaje(
                tr("Calcule primero la red: cada válvula se elige viendo la presión que "
                "le llega a su subunidad."), "error")
            return
        subunidades = getattr(self, "_subunidades", None) or self._evaluar_subunidades(
            red, avisar=False)
        if not subunidades:
            self.panel.mensaje(tr("La red no tiene subunidades a las que poner válvula."), "error")
            return
        propuestas = {r.subunidad: r for r in
                      (getattr(getattr(self, "_reguladoras", None), "reguladoras", None) or [])}
        filas = []
        for su in subunidades:
            r = propuestas.get(su.id)
            q = sum((red.nodos[n].caudal_emitido_m3s or 0.0) for n in su.nodos
                    if n in red.nodos and red.nodos[n].es_consumo) * 1000.0
            filas.append(FilaValvula(
                su.id, su.cabecera, su.sector or "",
                r.p_entrada_max if r is not None else su.p_entrada,
                su.p_entrada_necesaria, q, r.consigna if r is not None else None,
                autocompensante=getattr(su, "autocompensante", False)))
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        dialogo = DialogoValvulas(padre, filas)
        if not dialogo.exec():
            return
        elegidas = dialogo.elegidas()
        if not elegidas:
            self.panel.mensaje(tr("No se marcó ninguna subunidad: no se puso ninguna válvula."),
                               "info")
            return
        por_id = {su.id: su for su in subunidades}
        if self._ubicar_valvulas_elegidas([
                iv.Eleccion(f.subunidad, f.hidrante, list(por_id[f.subunidad].tramos),
                            f.sector, tipo, consigna)
                for f, tipo, consigna in elegidas]):
            self.correr_analisis("epanet")

    @paso_deshacible("Ubicar válvulas")
    def _ubicar_valvulas_elegidas(self, elecciones) -> bool:
        from ..gis import insertar_valvulas as iv

        if not self._asegurar_capas() or not self._asegurar_campos_valvula():
            return False
        red = self._construir_red_laxa()
        if red is None:
            return False
        res = iv.ubicar(self.capa_nodos, self.capa_tramos, red, elecciones)
        self.panel.mensajes(res.mensajes, "ok" if res.ok else "error")
        if res.ok:
            res_mod.estilo_diametros(self.capa_tramos)
        return res.ok

    def _publicar_reguladoras(self, res):
        from ..gis import capas as capas_mod
        from ..gis import ventosas as ven_gis

        if not self._asegurar_capas():
            return
        c = ven_gis.capa_reguladoras(res, ven_gis.epsg_de(self.capa_tramos))
        if c is not None and ven_gis.publicar(c, capas_mod.CAPA_REGULADORAS):
            self.panel.mensaje(
                tr("Capa «{c_name}» en el mapa: un rombo morado en la entrada de cada subunidad, con su diámetro y su consigna. Para ponerlas en el diseño use «Ubicar válvulas…»: elige el tipo y la consigna de cada una y las pone a la entrada de su subunidad.").format(c_name=c.name()),
                "info",
            )

    # ------------------------------------------------------------------
    # costos y energía
    # ------------------------------------------------------------------

    def _precios_al_dia(self) -> int:
        """Lleva los precios del catálogo a las redes ya calculadas (la entera
        y las de cada turno). Cuántos tramos cambiaron."""
        from ..core.catalogo import precios_al_dia

        if not vivo(self.panel):
            return 0
        catalogo = self.panel.catalogo_tuberias
        redes = [self.red] + [r for _n, r in (getattr(self, "_redes_turnos", None) or ())]
        cambiados, vistas = 0, set()
        for r in redes:
            if r is None or id(r) in vistas:
                continue
            vistas.add(id(r))
            try:
                cambiados += precios_al_dia(r, catalogo)
            except Exception:  # noqa: BLE001  un precio no puede tumbar un informe
                silenciado()
        return cambiados

    def _alivios_al_dia(self) -> str:
        """Lleva las válvulas de alivio de los parámetros a las redes ya
        calculadas, que guardan los parámetros de cuando se calcularon."""
        if not vivo(self.panel):
            return ""
        try:
            texto = self.panel.leer_parametros().valvulas_alivio
        except Exception:  # noqa: BLE001
            silenciado()
            return ""
        for r in [self.red] + [r for _n, r in (getattr(self, "_redes_turnos", None) or ())]:
            if r is not None:
                r.parametros.valvulas_alivio = texto
        if texto != getattr(self, "_alivios_publicados", None):
            self._publicar_alivios()
        return texto

    def _publicar_alivios(self) -> int:
        """La capa «Válvulas de alivio» al día con los parámetros: la crea, la
        rehace o la quita si ya no hay ninguna. Cuántas válvulas dibujó."""
        from ..core import alivio as al_mod
        from ..gis import capas as capas_mod

        red = self.red
        if red is None:
            return 0
        try:
            from ..gis import ventosas as ven_gis
        except Exception:  # noqa: BLE001  sin QGIS no hay capa que publicar
            return 0
        texto = red.parametros.valvulas_alivio
        try:
            comp = getattr(self, "_composicion_turnos", None)
            turnos = [(f"T{n}", r) for n, r in (getattr(self, "_redes_turnos", None) or ())
                      if r is not None] if comp is not None else []
            valvulas = al_mod.del_proyecto(red, turnos or None)
            if not valvulas:
                ven_gis.quitar_capa(capas_mod.CAPA_ALIVIOS)
                self._alivios_publicados = texto
                return 0
            capa = ven_gis.capa_alivios(valvulas, ven_gis.epsg_de(self.capa_tramos))
            if capa is None:
                return 0
            ven_gis.publicar(capa, capas_mod.CAPA_ALIVIOS)
            self._alivios_publicados = texto
            for v in valvulas:
                if al_mod.se_abre_regando(v):
                    self.panel.mensaje(
                        tr("La válvula de alivio de {v_nodo} está tarada a {v_tarado:g} m y la marcha llega ahí con {v_p_marcha:.1f} m: se abriría regando. Tárela a {al_mod_tarado_mini:g} m o más.").format(v_nodo=v.nodo, v_tarado=v.tarado, v_p_marcha=v.p_marcha, al_mod_tarado_mini=al_mod.tarado_minimo(v.p_marcha)), "aviso")
            return len(valvulas)
        except Exception:  # noqa: BLE001  la capa no puede tumbar una verificación
            silenciado()
            return 0

    def proponer_alivio(self):
        """Dónde poner una válvula de alivio y a cuánto, y lo que queda por
        subir de clase con ella (0.129.0)."""
        from qgis.PyQt.QtWidgets import QMessageBox

        from ..core import alivio as al_mod
        from ..core import clases as cl_mod
        from ..core import presiones as pres_mod

        self._precios_al_dia()
        red = self.red
        if red is None or not any(n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(tr("Calcule primero la red: el tarado de una válvula de alivio "
                               "sale de la presión de marcha de su nudo."), "error")
            return
        comp = getattr(self, "_composicion_turnos", None)
        turnos = [(f"T{n}", r) for n, r in (getattr(self, "_redes_turnos", None) or ())
                  if r is not None] if comp is not None else []
        redes = turnos or [("", red)]
        catalogo = self.panel.catalogo_tuberias
        moneda = self.panel.moneda() if hasattr(self.panel, "moneda") else ""
        with self._espera(tr("Buscando dónde poner la válvula de alivio…")):
            res = al_mod.proponer(red, turnos or None)
            ahorro, clases_con = None, None
            if res.valvulas:
                sin = cl_mod.proponer(redes, catalogo, cl_mod.PARADA,
                                      red_parada=al_mod._con(red, {}))
                clases_con = cl_mod.proponer(
                    redes, catalogo, cl_mod.PARADA,
                    red_parada=al_mod._con(red, {v.nodo: v.tarado for v in res.valvulas}))
                if not sin.sin_precio and sin.costo_extra > 0:
                    ahorro = sin.costo_extra - clases_con.costo_extra
        self._alivio = res
        nota = pres_mod.nota_variador(al_mod._con(red, {}), turnos) if turnos else ""
        html = al_mod.tabla_html(res, moneda, ahorro, nota.split(" A velocidad nominal")[0])
        if clases_con is not None and clases_con.cambios:
            html += tr("<p><b>Con las válvulas, lo que queda por subir de clase:</b></p>") \
                + cl_mod.tabla_html(clases_con, moneda)
        self.panel.mostrar_resumen(html, "verificaciones")
        for m in res.mensajes:
            self.panel.mensaje(m, "aviso" if not res.valvulas else "info")
        if not res.valvulas:
            return
        donde = ", ".join(f"{v.nodo} a {v.tarado:g} m" for v in res.valvulas)
        botones = getattr(QMessageBox, "StandardButton", QMessageBox)
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        respuesta = QMessageBox.question(
            padre, tr("Válvula de alivio"),
            tr("Válvula(s) de alivio propuesta(s): {donde}.\nTuberías sobre su clase con la red parada: {res_antes_tramos} → {res_despues_tramos}.\n\n¿Dejarlas en los parámetros del proyecto? Desde entonces las verificaciones cuentan con ellas. Se quitan borrando el texto en Parámetros del proyecto → Ariete y ventosas.").format(donde=donde, res_antes_tramos=res.antes.tramos, res_despues_tramos=res.despues.tramos),
            botones.Yes | botones.No, botones.No)
        if respuesta != botones.Yes:
            self.panel.mensaje(tr("Válvula de alivio propuesta ({donde}) en Verificaciones; no se cambió nada.").format(donde=donde), "info")
            return
        self.panel.txt_alivios.setText(res.texto)
        self._alivios_al_dia()
        if clases_con is not None:
            self._clases = clases_con
        self.panel.mensaje(
            tr("Válvula(s) de alivio en los parámetros: {donde}. Con la red parada quedan {res_despues_tramos} tubería(s) sobre su clase").format(donde=donde, res_despues_tramos=res.despues.tramos)
            + (tr(": «Subir de clase…» las propone.") if res.despues.tramos else "."), "ok")

    def editar_costos_tuberia(self):
        if vivo(self.panel) and self.panel.editar_costos_tuberia() and self.red is not None:
            self._precios_al_dia()
            self.panel.mensaje(
                tr("Precios nuevos: el metrado, «Costos y energía» y la memoria ya los "
                "usan, sin recalcular la red."),
                "info",
            )

    def _red_bombeada(self, red) -> bool:
        if red.bombas():
            return True
        if any(f.tipo == TipoNodo.BOMBEO for f in red.fuentes()):
            return True
        return self.res_adt is not None and getattr(self.res_adt, "adt", 0) > 0

    def _escenarios_economicos(self, red, parametros):
        """(escenarios, potencias): una red por turno con sus horas, o la red entera."""
        dias = parametros.dias_riego_anio
        redes = getattr(self, "_redes_turnos", None) or []
        plan = getattr(self, "plan_turnos", None)
        adts = dict(getattr(self, "_adt_turnos", None) or [])
        if redes and plan is not None:
            # con un ciclo de varios días cada turno riega una vez por ciclo
            ciclo = max(1, int(getattr(plan, "dias", 1) or 1))
            duracion = {t.numero: t.duracion_h / ciclo for t in plan.turnos}
            escenarios = [
                eco_mod.Escenario(r, duracion.get(n, 0.0) * dias, f"T{n}",
                                  getattr(adts.get(n), "nodo_critico", ""))
                for n, r in redes
            ]
            potencias = [(a.potencia_motor_kw, duracion.get(n, 0.0) * dias)
                         for n, a in adts.items()]
            return escenarios, potencias
        horas = parametros.horas_riego_dia * dias
        critico = getattr(self.res_adt, "nodo_critico", "") if self.res_adt is not None else ""
        escenarios = [eco_mod.Escenario(red, horas, "la red", critico)]
        potencias = [(self.res_adt.potencia_motor_kw, horas)] if self.res_adt is not None else []
        return escenarios, potencias

    def analizar_costos(self):
        self._precios_al_dia()
        red = self.red
        if red is None:
            self.panel.mensaje(
                tr("Calcule primero la red: el diámetro económico necesita el caudal de "
                "cada tramo."),
                "error",
            )
            return
        parametros = self.panel.leer_parametros()
        escenarios, potencias = self._escenarios_economicos(red, parametros)
        res = eco_mod.analizar(
            escenarios,
            self.panel.catalogo_tuberias,
            parametros,
            bombeado=self._red_bombeada(red),
            potencias=potencias,
            red_completa=red,
        )
        if self.res_adt is None and res.bombeado:
            res.mensajes.append(
                tr("Sin la ADT no se sabe la potencia de la bomba: la energía total sale en "
                "cero. Calcule la ADT y repita.")
            )
        self._economia = res
        nivel = "aviso" if res.longitud_sin_precio > 0 or not res.inversion else "ok"
        self.panel.mensajes(res.mensajes, nivel)
        self._publicar_economia()

    def _publicar_economia(self):
        dock = self._dock_resultados()
        res = getattr(self, "_economia", None)
        if dock is None or res is None:
            return
        moneda = self.panel.moneda() if vivo(self.panel) else ""
        m = f" {moneda}" if moneda else ""
        tarjetas = [
            tb.Tarjeta(tr("Inversión"), f"{res.inversion:,.0f}{m}",
                       tr("tubería {res_inversion_tube:,.0f} · emisores {res_inversion_emis:,.0f}").format(res_inversion_tube=res.inversion_tuberias, res_inversion_emis=res.inversion_emisores),
                       alerta=res.longitud_sin_precio > 0),
            tb.Tarjeta(tr("Energía al año"), f"{res.energia_kwh_anio:,.0f} kWh",
                       (f"{res.costo_energia_anio:,.0f}{m}, a {res.tarifa:g}{m} el kWh"
                        if res.energia_kwh_anio > 0 or not res.bombeado
                        else tr("sin ADT: calcúlela para tener la potencia")),
                       alerta=res.bombeado and res.energia_kwh_anio <= 0),
            tb.Tarjeta(tr("Costo anual equivalente"), f"{res.anual_equivalente:,.0f}{m}",
                       tr("CRF {res_crf:.3f}; energía en valor presente {res_valor_presente:,.0f}{m}").format(res_crf=res.crf, res_valor_presente=res.valor_presente_energia, m=m)),
            tb.Tarjeta(tr("Ahorro con diámetros económicos"),
                       tr("{res_ahorro_posible:,.0f}{m} al año").format(res_ahorro_posible=res.ahorro_posible, m=m) if res.bombeado else tr("no aplica"),
                       tr("{len_res_cambios} tramo(s)").format(len_res_cambios=len(res.cambios)) if res.bombeado else tr("red sin bombeo"),
                       alerta=bool(res.cambios)),
        ]
        dock.poner_costos(tarjetas, tb.filas_economico(res),
                          eco_mod.tabla_html(res, moneda), bool(res.cambios))
        dock.ir_a("costos")

    def _turnos_para_optimizar(self, red, parametros):
        """Un turno de optimización por escenario calculado, con sus holguras."""
        from ..core import optimizacion as opt_mod

        escenarios, _potencias = self._escenarios_economicos(red, parametros)
        turnos = []
        for esc in escenarios:
            esc.red.parametros.tolerancia_caudal = parametros.tolerancia_caudal
            esc.red.parametros.reparto_lateral = getattr(parametros, "reparto_lateral", 0.55)
            esc.red.parametros.margen_autocompensante = getattr(
                parametros, "margen_autocompensante", 2.0)
            turnos.append(opt_mod.Turno(esc.red, esc.horas_anio, esc.etiqueta,
                                        opt_mod.holguras_de(esc.red)))
        return turnos

    def proponer_clases(self):
        """La clase de tubería que pide cada tramo, con su costo, y aplicarla."""
        from qgis.PyQt.QtWidgets import QInputDialog, QMessageBox

        from ..core import clases as cl_mod

        self._precios_al_dia()
        self._alivios_al_dia()
        red = self.red
        if red is None or not any(n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(tr("Calcule primero la red: la clase se elige con las presiones "
                               "de trabajo de cada turno."), "error")
            return
        padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") else self.panel
        nombres = [texto for _c, texto in cl_mod.CRITERIOS]
        anterior = getattr(self, "_criterio_clases", cl_mod.PARADA)
        claves = [c for c, _t in cl_mod.CRITERIOS]
        elegido, ok = QInputDialog.getItem(
            padre, "Clase de tubería",
            "¿Qué presión tiene que aguantar cada tubería?",
            nombres, claves.index(anterior) if anterior in claves else 1, False)
        if not ok:
            return
        criterio = claves[nombres.index(elegido)] if elegido in nombres else cl_mod.PARADA
        self._criterio_clases = criterio

        comp = getattr(self, "_composicion_turnos", None)
        turnos = list(getattr(self, "_redes_turnos", None) or ()) if comp is not None else []
        redes = [(f"T{n}", r) for n, r in turnos] or [("", red)]
        ariete = None
        if criterio == cl_mod.ARIETE:
            sims = getattr(self, "_transitorios", None) or {}
            pares = [(r, sims.get(f"T{n}")) for n, r in turnos] if turnos else \
                [(red, getattr(self, "_transitorio", None))]
            ariete = cl_mod.ariete_por_tramo(pares)
        with self._espera(tr("Eligiendo la clase de cada tubería…")):
            res = cl_mod.proponer(redes, self.panel.catalogo_tuberias, criterio,
                                  red_parada=red, ariete=ariete)
        self._clases = res
        moneda = self.panel.moneda() if hasattr(self.panel, "moneda") else ""
        self.panel.mostrar_resumen(cl_mod.tabla_html(res, moneda), "verificaciones")
        if not res.cambios:
            self.panel.mensaje(tr("Ninguna tubería trabaja por encima de su clase con ese "
                               "criterio."), "ok")
            return
        if res.sin_solucion:
            self.panel.mensaje(
                tr("{len_res_sin_soluci} tramo(s) piden más de lo que aguanta cualquier clase del catálogo en su material y diámetro: mire el informe.").format(len_res_sin_soluci=len(res.sin_solucion)), "aviso")
        if not res.con_solucion:
            return
        costo = ("" if res.sin_precio else
                 tr("\nCosto de más en tubería: {cl_mod__dinero_res}.").format(cl_mod__dinero_res=cl_mod._dinero(res.costo_extra, moneda)))
        botones = getattr(QMessageBox, "StandardButton", QMessageBox)
        respuesta = QMessageBox.question(
            padre, tr("Clase de tubería"),
            tr("{len_res_con_soluci} tramo(s), {res_longitud:.0f} m, piden una clase mayor.").format(len_res_con_soluci=len(res.con_solucion), res_longitud=res.longitud)
            + costo + tr("\n\n¿Poner la clase propuesta en esos tramos? Se puede deshacer con "
            "Ctrl+Z. Después hay que volver a calcular: la pared más gruesa estrecha el paso."),
            botones.Yes | botones.No, botones.No)
        if respuesta == botones.Yes:
            self._aplicar_clases(res.tuberias())
        else:
            self.panel.mensaje(
                tr("Propuesta de clase para {len_res_con_soluci} tramo(s) en Verificaciones; no se cambió nada.").format(len_res_con_soluci=len(res.con_solucion)), "info")

    @paso_deshacible("Subir de clase")
    def _aplicar_clases(self, cambios):
        if not cambios or not self._asegurar_capas():
            return
        n = res_mod.escribir_tuberias(self.capa_tramos, cambios)
        self.panel.mensaje(
            tr("Clase subida en {n} tramo(s). Vuelva a calcular la red y la ADT. Ctrl+Z lo deshace.").format(n=n), "ok")

    def optimizar_diametros(self):
        """Diámetros de la conducción elegidos todos a la vez, y aplicarlos."""
        from ..core import optimizacion as opt_mod
        from ..gui.dialogo_optimizar import DialogoOptimizar

        self._precios_al_dia()

        red = self.red
        if red is None:
            self.panel.mensaje(
                tr("Calcule primero la red: la optimización parte de los caudales y de la "
                "presión que pide la entrada de cada subunidad."), "error")
            return
        parametros = self.panel.leer_parametros()
        turnos = self._turnos_para_optimizar(red, parametros)
        if not any(t.holguras for t in turnos):
            self.panel.mensaje(
                tr("No hay entradas de subunidad con presión calculada: no hay contra qué "
                "optimizar. Dibuje los portalaterales y laterales y calcule."), "aviso")
            return
        bombeado = self._red_bombeada(red)

        def calcular(tipos):
            return opt_mod.optimizar(turnos, self.panel.catalogo_tuberias, parametros,
                                     bombeado=bombeado, tipos=tipos)

        intro = (tr("{len_turnos} turno(s) calculado(s). ").format(len_turnos=len(turnos))
                 + (tr("Con bombeo: se minimiza la tubería más la energía.")
                    if bombeado else tr("Por gravedad: se minimiza la tubería con la presión "
                    "como restricción.")))
        dialogo = DialogoOptimizar(self.panel, calcular, intro, self.panel.moneda())
        dialogo.calcular()
        if not dialogo.exec():
            return
        self._aplicar_optimizados(dialogo.cambios())

    @paso_deshacible("Optimizar diámetros")
    def _aplicar_optimizados(self, cambios):
        if not cambios or not self._asegurar_capas():
            return
        n = res_mod.escribir_tuberias(self.capa_tramos, cambios)
        self.panel.mensaje(
            tr("Diámetros optimizados en {n} tramo(s). Vuelva a calcular la red y la ADT. Ctrl+Z lo deshace.").format(n=n), "ok")

    @paso_deshacible("Aplicar diámetros económicos")
    def aplicar_economicos(self):
        res = getattr(self, "_economia", None)
        if res is None or not res.cambios:
            self.panel.mensaje(tr("No hay diámetros económicos que aplicar: corra «Costos y energía»."),
                               "aviso")
            return
        if not self._asegurar_capas():
            return
        n = res_mod.escribir_tuberias(self.capa_tramos, res.cambios)
        self._economia = None
        self.panel.mensaje(
            tr("Diámetro económico puesto en {n} tramo(s). Vuelva a calcular la red y la ADT: las pérdidas cambian y con ellas la bomba. Ctrl+Z lo deshace.").format(n=n),
            "ok",
        )
        dock = self._dock_resultados()
        if dock is not None:
            dock.poner_costos([], [], tr("<p>Diámetros aplicados: recalcule la red, la ADT y "
                              "vuelva a pedir «Costos y energía».</p>"), False)
