"""El panel Resultados: llenarlo tras cada cálculo y atender lo que pide.

Tras calcular se llenan el resumen (cifras y tabla por sector), la tabla de
emisores y la de tramos; tras la ADT, la pestaña Bomba; tras repartir turnos,
la de turnos. El panel pide ir a un elemento, seleccionar varios o usar una
bomba del catálogo, y eso se atiende aquí.

También vive aquí el enlazado de los mensajes: los ids de la red que salen en
un mensaje («presión bajo el mínimo en E812») se vuelven enlaces que llevan al
elemento.
"""

from __future__ import annotations

from ..core.registro import silenciado

import re
from datetime import datetime

from ..compat import vivo
from ..core import tablas as tb
from ..core.red import TipoTramo
from ..gis.deshacer import escritura
from .comun import paso_deshacible
from ..core.i18n import tr

#: Lo que puede ser un id en un mensaje: letras, cifras, guion y subrayado.
_PALABRA = re.compile(r"[A-Za-z0-9_\-]+")
_ETIQUETA = re.compile(r"(<[^>]*>)")


class AccionesVistaResultados:
    """Mixin del plugin. Usa `self.panel`, las capas y los resultados."""

    # ------------------------------------------------------------------
    # el panel en la ventana
    # ------------------------------------------------------------------

    def ver_radio_mojado(self):
        """Análisis ▸ Radio de mojado: muestra u oculta el círculo de cada aspersor."""
        from ..gis import radio_mojado as rm

        if rm.ocultar():
            self.panel.mensaje(tr("Radio de mojado oculto. Vuelva a pedirlo para verlo."), "info")
            return
        if not self._asegurar_capas():
            return
        try:
            emisores = self.panel.catalogo_emisores.emisores
        except (AttributeError, RuntimeError):
            emisores = []
        _capa, msgs, nivel = rm.mostrar(self.capa_nodos, emisores)
        self.panel.mensajes(msgs, nivel)

    def _dock_resultados(self):
        dock = getattr(self.panel, "dock_resultados", None) if vivo(self.panel) else None
        return dock if vivo(dock) else None

    def _enlazar_variador(self, dock):
        """La casilla del variador de la página Bomba y la de la herramienta Bomba
        son la misma opción: marcar una marca la otra."""
        origen = getattr(self.panel, "chk_variador", None)
        copia = getattr(dock, "chk_variador", None)
        if origen is None or copia is None:
            return
        copia.setChecked(origen.isChecked())

        def copiar(destino, valor):
            if destino.isChecked() != valor:
                destino.blockSignals(True)
                destino.setChecked(valor)
                destino.blockSignals(False)

        def desde_panel(valor):
            copiar(copia, valor)

        def desde_pagina(valor):
            copiar(origen, valor)
            # que se guarde con el proyecto como la del panel
            try:
                origen.toggled.emit(valor)
            except Exception:  # noqa: BLE001
                silenciado()
                pass
            if vivo(self.panel):
                self.panel.mensaje(
                    (tr("Variador activado") if valor else tr("Variador desactivado"))
                    + tr(": vuelva a calcular los turnos para que las presiones, la bomba y "
                    "el golpe de ariete salgan con él."), "info")

        def recalcular(valor):
            # al marcar o desmarcar a mano con turnos ya calculados, se ofrece
            # rehacerlos: así el perfil, los diagramas y la bomba quedan al día
            # (0.118.0). No al cargar un proyecto, que también mueve la casilla.
            try:
                a_mano = any(getattr(c, "hasFocus", lambda: False)()
                             or getattr(c, "underMouse", lambda: False)()
                             for c in (origen, copia))
                if not a_mano or not getattr(self, "_redes_turnos", None):
                    return
                if getattr(self, "_tarea_calculo", None) is not None:
                    return
                from qgis.PyQt.QtWidgets import QMessageBox

                botones = getattr(QMessageBox, "StandardButton", QMessageBox)
                padre = self.iface.mainWindow() if hasattr(self.iface, "mainWindow") \
                    else self.panel
                respuesta = QMessageBox.question(
                    padre, tr("Variador de frecuencia"),
                    (tr("Con variador, cada turno gira a la velocidad justa para su ADT.")
                     if valor else tr("Sin variador, la bomba gira a velocidad fija en todos "
                     "los turnos."))
                    + tr("\n\n¿Recalcular ahora los turnos? Se actualizan las presiones, la "
                    "bomba, el perfil de la conducción y los diagramas que estén abiertos."),
                    botones.Yes | botones.No, botones.Yes)
                if respuesta != botones.Yes:
                    return
                motor = "calcular_epanet" if "EPANET" in str(
                    getattr(self, "_etiqueta_motor", "") or "").upper() else "calcular_interno"
                self.despachar(motor)
            except Exception:  # noqa: BLE001 - la pregunta no puede romper la casilla
                silenciado()

        origen.toggled.connect(desde_panel)
        copia.toggled.connect(desde_pagina)
        origen.toggled.connect(recalcular)

    def _montar_resultados(self):
        """Conecta las páginas de resultados (viven en el panel desde la 0.85)."""
        dock = self._dock_resultados()
        if dock is None:
            return
        dock.irA.connect(self.ir_a_elementos)
        dock.seleccionar.connect(self.seleccionar_elementos)
        dock.pedirAccion.connect(self.despachar)
        dock.usarBomba.connect(self.usar_bomba_sugerida)
        self._enlazar_variador(dock)
        self.panel.irA.connect(self.ir_a_elementos)
        self.panel.enlazar = self.enlazar_ids

    def _desmontar_resultados(self):
        """Nada que quitar: las páginas se van con el panel."""

    def alternar_resultados(self, visible=None):
        """«Panel de resultados» (Ctrl+F9): el panel, en la pestaña Cálculo."""
        if not vivo(self.panel):
            return
        en_calculo = (not self.panel.isHidden()
                      and self.panel.pagina_actual() in ("resumen", "emisores", "tramos",
                                                         "subunidades", "turnos", "bomba"))
        if visible is None:
            visible = not en_calculo
        if visible:
            self.alternar_panel(True)
            self.panel.ir_a_pagina("resumen" if not en_calculo else self.panel.pagina_actual())
        else:
            self.alternar_panel(False)

    # ------------------------------------------------------------------
    # llenar
    # ------------------------------------------------------------------

    def _publicar_calculo(self, red, etiqueta: str):
        dock = self._dock_resultados()
        self._recordar_ids(red)
        if dock is None or red is None:
            return
        try:
            sector_tramo, sector_nodo = self._sectores_de_capas()
        except Exception:  # noqa: BLE001  sin sectores las tablas salen igual
            sector_tramo, sector_nodo = {}, {}
        cabecera = tr("{etiqueta} · calculado a las {datetime_now:%H:%M}").format(etiqueta=etiqueta, datetime_now=datetime.now())
        dock.poner_calculo(
            cabecera,
            tb.tarjetas(red, getattr(self, "_composicion_turnos", None)),
            tb.resumen_sectores(red, sector_nodo),
            tb.filas_emisores(red, sector_nodo),
            tb.filas_tramos(red, sector_tramo),
        )

    def _publicar_turnos(self):
        dock = self._dock_resultados()
        if dock is None:
            return
        dock.poner_turnos(
            tb.filas_turnos(self.plan_turnos, self._adt_turnos, self._turno_diseno)
        )
        try:
            dock.poner_valvulas(tb.filas_valvulas(getattr(self, "_redes_turnos", None) or []))
        except Exception:  # noqa: BLE001  la tabla de válvulas es un extra
            silenciado()
            pass

    def _publicar_bomba(self):
        dock = self._dock_resultados()
        r = self.res_adt
        if dock is None or r is None:
            return
        titulo = tr("ADT {r_adt:.1f} m con {r_caudal_ls:.2f} L/s").format(r_adt=r.adt, r_caudal_ls=r.caudal_ls)
        if self._adt_turnos and self._turno_diseno is not None:
            titulo += tr(" · turno T{turno_diseno} (diseño)").format(turno_diseno=self._turno_diseno)
        sistemas = []
        for s in self._sistemas_de_bombeo():
            sistemas.append((s.etiqueta, tb.curva_de_sistema(s.h_estatica_m, s.adt_m, s.caudal_m3s)))
        bombas, punto, info_punto, aviso = [], None, "", ""
        elegida = getattr(self, "_punto_bomba", None)
        if elegida is not None:
            curva, velocidad, pf = elegida
            q_max = curva.q_max() * velocidad
            pts = []
            for i in range(31):
                q = q_max * i / 30
                h = curva.carga(q, velocidad)
                if h is None or h < 0:
                    break
                pts.append((q * 1000.0, h))
            bombas.append((curva.nombre or "bomba", pts))
            punto = (pf.caudal_ls, pf.altura_m)
            info = []
            if getattr(pf, "eficiencia", 0):
                info.append(f"η {pf.eficiencia * 100:.0f} %")
            if getattr(pf, "potencia_eje_kw", 0):
                info.append(f"{pf.potencia_eje_kw:.1f} kW")
            if getattr(pf, "caudal_diseno_m3s", 0):
                exceso = pf.caudal_m3s / pf.caudal_diseno_m3s - 1.0
                if abs(exceso) >= 0.02:
                    info.append(tr("{exceso_100:+.0f} % de caudal").format(exceso_100=exceso * 100))
            info_punto = " · ".join(info)
            aviso = " ".join(m for m in (getattr(pf, "mensajes", None) or []) if m)
        npsh_d, npsh_r, npsh_texto, npsh_nivel = [], [], "", "ok"
        res_npsh = getattr(self, "_npsh", None)
        linea = getattr(self, "_linea_succion", None)
        if linea is not None:
            from ..core import succion as suc_mod

            q_max = max([q / 1000.0 for pts in (b[1] for b in bombas) for q, _h in pts]
                        + [s.caudal_m3s * 1.6 for s in self._sistemas_de_bombeo()] + [0.0])
            curva, vel = (elegida[0], elegida[1]) if elegida is not None else (None, 1.0)
            npsh_d, npsh_r = suc_mod.curvas_npsh(linea, q_max, curva, vel)
        if res_npsh is not None and res_npsh.peor is not None:
            p = res_npsh.peor
            if res_npsh.hay_npshr:
                npsh_texto = (
                    tr("<b>NPSH</b>: disponible {p_npsh_d:.2f} m, requerido {p_npsh_r:.2f} m, margen {p_margen:.2f} m en {p_etiqueta} ({p_caudal_m3s_1000:.2f} L/s).").format(p_npsh_d=p.npsh_d, p_npsh_r=p.npsh_r, p_margen=p.margen, p_etiqueta=p.etiqueta, p_caudal_m3s_1000=p.caudal_m3s * 1000)
                )
            else:
                npsh_texto = (
                    tr("<b>NPSH disponible</b> {p_npsh_d:.2f} m en {p_etiqueta}. La curva de la bomba no trae el NPSH requerido.").format(p_npsh_d=p.npsh_d, p_etiqueta=p.etiqueta)
                )
            npsh_nivel = res_npsh.veredicto
        curso = []
        try:
            from ..core import adt as adt_mod

            redes = dict(getattr(self, "_redes_turnos", None) or [])
            red_dis = (redes.get(self._turno_diseno)
                       if self._adt_turnos and self._turno_diseno is not None else self.red)
            if red_dis is not None:
                curso = tb.filas_adt_curso(adt_mod.formato_curso(red_dis, r), r)
        except Exception:  # noqa: BLE001  el desglose del curso es un extra
            curso = []
        dock.poner_bomba(
            titulo,
            tb.filas_adt(r),
            filas_curso=curso,
            bombas=bombas,
            sistemas=sistemas,
            punto=punto,
            candidatas=tb.filas_candidatas(self._bombas_sugeridas),
            npsh_d=npsh_d,
            npsh_r=npsh_r,
            npsh_texto=npsh_texto,
            npsh_nivel=npsh_nivel,
            diseno=(r.caudal_ls, r.adt),
            destacado=(f"T{self._turno_diseno}"
                       if self._adt_turnos and self._turno_diseno is not None else ""),
            info_punto=info_punto,
            potencia_texto=(
                tr("Potencia al eje {r_potencia_eje_kw:.1f} kW ({r_potencia_hp:.1f} HP) · motor {r_potencia_motor_k:.1f} kW · energía anual {r_energia_kwh_anio:,.0f} kWh").format(r_potencia_eje_kw=r.potencia_eje_kw, r_potencia_hp=r.potencia_hp, r_potencia_motor_k=r.potencia_motor_kw, r_energia_kwh_anio=r.energia_kwh_anio).replace(",", " ")
                if getattr(r, "potencia_eje_kw", 0) else ""),
            aviso_texto=aviso,
        )

    # ------------------------------------------------------------------
    # ir al mapa
    # ------------------------------------------------------------------

    def _seleccionar_ids(self, nodos, tramos):
        """Selecciona por id en las dos capas. Devuelve la caja que ocupan."""
        if not self._asegurar_capas():
            return None
        caja = None
        for capa, ids in ((self.capa_nodos, nodos), (self.capa_tramos, tramos)):
            if not vivo(capa):
                continue
            objetivo = {str(i) for i in ids}
            fids = [f.id() for f in _solo_ids(capa) if str(f["id"]) in objetivo] if objetivo else []
            capa.selectByIds(fids)
            if not fids:
                continue
            propia = capa.boundingBoxOfSelected()
            # la caja sale en el SRC de la capa y el lienzo la quiere en el del
            # mapa: si difieren, sin esto el mapa iría a otra parte
            try:
                propia = self.canvas.mapSettings().layerExtentToOutputExtent(capa, propia)
            except (AttributeError, RuntimeError, TypeError):
                pass
            caja = propia if caja is None else caja.combineExtentWith(propia) or caja
        return caja

    def ir_a_elementos(self, nodos=(), tramos=()):
        """Selecciona los elementos y acerca el mapa a ellos."""
        caja = self._seleccionar_ids(nodos, tramos)
        if caja is not None and not caja.isEmpty():
            caja.grow(max(caja.width(), caja.height(), 10.0) * 0.25)
            self.canvas.setExtent(caja)
            self.canvas.refresh()
        elif caja is not None:
            # un solo nodo: la caja es un punto, se centra sin cambiar la escala
            try:
                self.canvas.setCenter(caja.center())
                self.canvas.refresh()
            except (AttributeError, RuntimeError):
                pass

    def seleccionar_elementos(self, nodos=(), tramos=()):
        self.ir_a_elementos(nodos, tramos)
        n = len(nodos) + len(tramos)
        if vivo(self.panel):
            self.panel.mensaje(f"{n} elemento{'s' if n != 1 else ''} seleccionado{'s' if n != 1 else ''} en el mapa.")

    # ------------------------------------------------------------------
    # usar una bomba del catálogo
    # ------------------------------------------------------------------

    def usar_bomba_sugerida(self, indice: int):
        candidatas = self._bombas_sugeridas or []
        if not 0 <= indice < len(candidatas):
            return
        curva = candidatas[indice].curva
        self.panel.poner_curva_bomba(curva)
        if self._contar_bombas_dibujadas() == 0:
            # no hay bomba en el mapa: se inserta entre la fuente y la primera
            # tubería, con el cabezal, y se vuelve a calcular con ella
            if self._insertar_bomba_elegida(curva, curva.nombre, True):
                self._recalcular_con_la_bomba()
            return
        escritas = self._poner_curva_en_el_mapa(curva)
        if self.red is not None and escritas == 1:
            for t in self.red.bombas():
                t.bomba = curva
        nombre = curva.nombre or tr("la bomba elegida")
        if escritas == 1:
            self.panel.mensaje(
                tr("Curva de {nombre} puesta en la bomba del mapa. Se vuelve a calcular la red con ella y después la ADT con su punto de funcionamiento.").format(nombre=nombre),
                "ok",
            )
            self._recalcular_con_la_bomba()
            return
        elif escritas == 0:
            self.panel.mensaje(
                tr("Curva de {nombre} puesta en el panel Diseño: no hay ninguna bomba dibujada. Dibújela con Elementos → Bomba y llevará esta curva.").format(nombre=nombre),
                "info",
            )
        else:
            self.panel.mensaje(
                tr("Hay {escritas} bombas dibujadas y no sé a cuál ponerle la curva de {nombre}: queda en el panel Diseño. Cópiela al campo «curva» de la que corresponda.").format(escritas=escritas, nombre=nombre),
                "aviso",
            )
        if self.res_adt is not None:
            self.calcular_adt()

    def _contar_bombas_dibujadas(self) -> int:
        if not self._asegurar_capas():
            return -1
        try:
            return sum(1 for f in self.capa_tramos.getFeatures()
                       if str(f["tipo"]) == TipoTramo.BOMBA.value)
        except Exception:  # noqa: BLE001
            return -1

    def _poner_curva_en_el_mapa(self, curva) -> int:
        """Escribe la curva en la bomba dibujada si hay una sola. Cuántas hay."""
        if not self._asegurar_capas():
            return 0
        capa = self.capa_tramos
        try:
            bombas = [f for f in capa.getFeatures() if str(f["tipo"]) == TipoTramo.BOMBA.value]
        except Exception:  # noqa: BLE001
            silenciado()
            return 0
        if len(bombas) == 1:
            self._escribir_curva(capa, bombas[0].id(), curva)
        return len(bombas)

    @paso_deshacible("Usar la bomba del catálogo")
    def _escribir_curva(self, capa, fid, curva):
        campos = capa.fields()
        cambios = {}
        for nombre, valor in (("curva", curva.a_texto(3, 2)), ("etiqueta", curva.nombre)):
            i = campos.indexOf(nombre)
            if i >= 0 and valor:
                cambios[i] = valor
        if cambios:
            escritura(capa).changeAttributeValues({fid: cambios})

    # ------------------------------------------------------------------
    # enlaces en los mensajes
    # ------------------------------------------------------------------

    def _recordar_ids(self, red):
        if red is None:
            return
        self._ids_red = (set(red.nodos), set(red.tramos))

    def enlazar_ids(self, texto: str) -> str:
        """Convierte en enlace cada id de la red que aparezca en el texto."""
        nodos, tramos = getattr(self, "_ids_red", (set(), set()))
        if not nodos and not tramos:
            return texto

        def cambiar(m):
            palabra = m.group(0)
            if palabra in nodos:
                return f'<a href="agroft:n:{palabra}">{palabra}</a>'
            if palabra in tramos:
                return f'<a href="agroft:t:{palabra}">{palabra}</a>'
            return palabra

        trozos = _ETIQUETA.split(texto)
        dentro_de_enlace = False
        for i, trozo in enumerate(trozos):
            if i % 2 == 1:
                minuscula = trozo.lower()
                if minuscula.startswith("<a "):
                    dentro_de_enlace = True
                elif minuscula.startswith("</a"):
                    dentro_de_enlace = False
                continue
            if not dentro_de_enlace:
                trozos[i] = _PALABRA.sub(cambiar, trozo)
        return "".join(trozos)


def _solo_ids(capa):
    """Los elementos de la capa con solo el campo id y sin geometría.

    Buscar por id en una capa de 50 000 nodos leyendo la geometría y todos los
    campos era una pausa en cada doble clic.
    """
    try:
        from qgis.core import QgsFeatureRequest

        from ..compat import buscar_enum

        peticion = QgsFeatureRequest()
        sin_geometria = buscar_enum(QgsFeatureRequest, "NoGeometry")
        if sin_geometria is None:
            from qgis.core import Qgis

            sin_geometria = Qgis.FeatureRequestFlag.NoGeometry
        peticion.setFlags(sin_geometria)
        peticion.setSubsetOfAttributes(["id"], capa.fields())
        return capa.getFeatures(peticion)
    except Exception:  # noqa: BLE001  una capa o un QGIS que no lo admite
        return capa.getFeatures()
