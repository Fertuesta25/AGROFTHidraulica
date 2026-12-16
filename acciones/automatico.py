"""Diseño automático de portalaterales, laterales y matriz.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.

Con las subunidades dibujadas y la fuente puesta, diseña de una vez las
subunidades marcadas (la mejor opción de «Diseñar subunidades», con el
hidrante del lado de la fuente) y la matriz que las une a la fuente por los
linderos (`core.diseno_automatico`), con su diámetro económico por turnos.
"""

from __future__ import annotations

from ..core.registro import silenciado

from qgis.core import QgsPointXY

from ..core.red import TipoNodo, TipoTramo
from ..gis import sectores as sectores_mod
from .comun import paso_deshacible
from ..core.i18n import tr

TIPOS_FUENTE = (TipoNodo.RESERVORIO.value, TipoNodo.BOMBEO.value, TipoNodo.TANQUE.value)


def _turno_unico(feature) -> int:
    """El turno de la subunidad si es uno solo («T2»); 0 si no tiene o tiene varios."""
    from ..gis import turnos as turnos_gis

    if feature is None:
        return 0
    try:
        if turnos_gis.CAMPO_TURNO not in sectores_mod.nombres_campos(feature):
            return 0
        valor = str(feature[turnos_gis.CAMPO_TURNO] or "")
    except (KeyError, RuntimeError):
        return 0
    partes = [t for t in valor.replace(";", ",").split(",") if t.strip()]
    return turnos_gis._turno_de(feature) if len(partes) == 1 else 0


class AccionesAutomatico:

    def _fuentes_dibujadas(self):
        """[(id, texto, (x, y))] de las fuentes de la capa de nodos."""
        salida = []
        for f in self.capa_nodos.getFeatures():
            if str(f["tipo"] or "") in TIPOS_FUENTE:
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue
                p = g.asPoint()
                salida.append((str(f["id"]), f"{f['id']} ({f['tipo']})", (p.x(), p.y())))
        return salida

    def _hay_bombeo(self) -> bool:
        try:
            for f in self.capa_tramos.getFeatures():
                if str(f["tipo"] or "") == TipoTramo.BOMBA.value:
                    return True
            return any(str(f["tipo"] or "") == TipoNodo.BOMBEO.value
                       for f in self.capa_nodos.getFeatures())
        except (KeyError, RuntimeError):
            return False

    def diseno_automatico(self, preseleccion=None):
        """Diseña las subunidades marcadas y la matriz que las une a la fuente.

        `preseleccion`: las subunidades que vienen marcadas (las que acaba de
        crear «Dividir el fundo», 0.92.1); sin ella, las seleccionadas en el mapa."""
        from ..gis import edicion as edicion_mod
        from ..gui.dialogo_diseno_automatico import DialogoDisenoAutomatico, FilaSubunidad

        if not self._asegurar_capas():
            return
        capa = self._buscar_capa_sectores()
        filas = sectores_mod.listar(capa) if capa is not None else []
        if not filas:
            self.panel.mensaje(tr("No hay subunidades: dibuje o copie primero las subunidades de "
                               "riego."), "aviso")
            return
        fuentes = self._fuentes_dibujadas()
        if not fuentes:
            self.panel.mensaje(tr("No hay fuente: ponga primero la fuente (reservorio, pozo o "
                               "tanque) con la herramienta Fuente."), "aviso")
            return
        cp = self.panel.config_portalateral()
        cl = cp.config_lateral
        if cl is None or cl.emisor is None:
            self.panel.mensaje(tr("Elija el emisor del lateral en el panel Diseño."), "aviso")
            return
        hacia_red = sectores_mod.transformacion(capa.crs(), self._crs_red())
        indice = edicion_mod.IndiceEmisores(self.capa_nodos)
        filas_dlg, poligonos = [], {}
        for fid, nombre in filas:
            feature = sectores_mod.por_fid(capa, fid)
            poligono = sectores_mod.poligono_de(feature, None, hacia_red) if feature else None
            if poligono is None or not poligono.valido():
                continue
            poligonos[fid] = (feature, poligono, nombre)
            geom, _n = self._geometria_de(capa, fid)
            filas_dlg.append(FilaSubunidad(fid, nombre, len(indice.dentro(geom)) if geom else 0,
                                           turno=_turno_unico(feature)))
        catalogo = self.panel.catalogo_tuberias
        materiales = []
        for material in catalogo.materiales():
            if material.upper().startswith("PE RIEGO"):
                continue
            for pn in catalogo.presiones(material):
                materiales.append((material, pn, f"{material} PN {pn:g} bar"))
        try:
            seleccionadas = (list(preseleccion) if preseleccion
                             else list(capa.selectedFeatureIds()))
        except (AttributeError, RuntimeError):
            seleccionadas = []
        resumen = (tr("Del panel Diseño: emisor {cl_emisor_nombre} cada {cl_separacion:g} m, líneas cada {cp_separacion_late:g} m, lateral de {cl_material}, portalateral telescópico de {cp_material}.").format(cl_emisor_nombre=cl.emisor.nombre, cl_separacion=cl.separacion, cp_separacion_late=cp.separacion_laterales, cl_material=cl.material, cp_material=cp.material))
        dialogo = DialogoDisenoAutomatico(
            self.panel, filas_dlg, [(nid, texto) for nid, texto, _p in fuentes], materiales,
            resumen, seleccionadas, bombeado=self._hay_bombeo())
        if not dialogo.exec():
            return
        op = dialogo.opciones()
        if not op.subunidades:
            self.panel.mensaje(tr("No marcó ninguna subunidad."), "aviso")
            return
        fuente = next(p for nid, _t, p in fuentes if nid == op.fuente)
        self._ejecutar_automatico(op, fuente, poligonos, capa)

    @paso_deshacible("Diseño automático")
    def _ejecutar_automatico(self, op, fuente, poligonos, capa):
        from ..core import diseno_automatico as da
        from ..core import diseno_subunidad as dis_mod
        from ..core import geometria as geo
        from ..gui.generadores import ConfigTuberia, generar_tuberia

        cp = self.panel.config_portalateral()
        cl = cp.config_lateral
        catalogo = self.panel.catalogo_tuberias
        parametros = self.panel.leer_parametros()
        laterales = catalogo.filtrar(cl.material, cl.pn_bar)
        if cl.tuberia is not None:
            tope = cl.tuberia.di_mm
        else:
            # en goteo el lateral es manguera fina; un aspersor de 1 m³/h no
            # cabe en ella: en aspersión no se pone tope al diámetro
            es_aspersion = getattr(cl.emisor, "tipo", "") == "aspersor"
            finos = [] if es_aspersion else [t.di_mm for t in laterales if t.di_mm <= 17.6]
            tope = max(finos) if finos else None
        muestreador = self._muestreador()

        def cota(x, y):
            return muestreador.cota(QgsPointXY(x, y)) if muestreador is not None else None

        hidrantes, informe, avisos = [], [], []
        turnos_hidrante = []
        with self._espera(tr("Diseñando {len_op_subunidades} subunidad(es)…").format(len_op_subunidades=len(op.subunidades))):
            for fid in op.subunidades:
                if fid not in poligonos:
                    continue
                feature, poligono, nombre = poligonos[fid]
                retiro = sectores_mod.retiro_de(feature)
                crit = dis_mod.Criterio(
                    emisor=cl.emisor, sep_emisor=cl.separacion,
                    sep_lineas=cp.separacion_laterales, parametros=parametros,
                    catalogo=catalogo, laterales_por_linea=cp.laterales_por_linea,
                    entre_laterales=cp.entre_laterales,
                    conexion=getattr(cl, "conexion", "on_line"), material_lateral=cl.material,
                    pn_lateral=cl.pn_bar, tuberia_lateral=None, material_porta=cp.material,
                    pn_porta=cp.pn_bar, max_diametros=cp.max_diametros,
                    lateral_max_di_mm=tope, retiro=max(retiro, cp.retiro_borde),
                    max_subunidades=op.max_subunidades,
                    cota=cota if muestreador is not None else None, hacia=fuente)
                azimut = self._azimut_del_sector(capa, feature, poligono)
                angulo = geo.angulo_desde_azimut(azimut)
                opciones = dis_mod.proponer(poligono, angulo, crit, max_franjas=op.max_franjas)
                if not opciones:
                    avisos.append(tr("«{nombre}»: no salió ninguna opción de diseño.").format(nombre=nombre))
                    continue
                elegida = opciones[0]
                nodos, tramos, av = self._dibujar_opcion(elegida, poligono, retiro, nombre,
                                                         angulo)
                avisos.extend(f"«{nombre}»: {a}" for a in av)
                turno = _turno_unico(feature) if op.turnos_de_la_capa else 0
                for su in elegida.subunidades:
                    hidrantes.append((su.cabecera, su.caudal_lh / 3600.0))
                    turnos_hidrante.append(turno)
                informe.append(
                    tr("«{nombre}»: {elegida_nombre_low}, {elegida_n_subunida} portalateral(es), lateral de {elegida_lateral_tu}").format(nombre=nombre, elegida_nombre_low=elegida.nombre.lower(), elegida_n_subunida=elegida.n_subunidades, elegida_lateral_tu=elegida.lateral_tuberia.nominal if elegida.lateral_tuberia else '?')
                    + ("" if elegida.cumple else tr(" (NO cumple la tolerancia de caudal)")))
                if not elegida.cumple:
                    avisos.append(tr("«{nombre}»: la mejor opción no cumple la tolerancia de caudal; revísela con «Diseñar subunidades…».").format(nombre=nombre))

        if not hidrantes:
            self.panel.mensajes([tr("No se diseñó ninguna subunidad.")] + avisos, "error")
            return

        # la matriz, por los linderos de todas las subunidades de la capa
        anillos = [a for _f, pol, _n in poligonos.values() for a in pol.anillos()]
        with self._espera(tr("Trazando la matriz por los linderos…")):
            res = da.disenar_matriz(
                anillos, fuente, hidrantes, catalogo, parametros,
                caudal_max_ls=op.caudal_max_ls, material=op.material, pn_bar=op.pn_bar,
                bombeado=op.bombeado,
                turnos_dados=turnos_hidrante if op.turnos_de_la_capa else None)
        creados = 0
        for t in res.tramos:                      # padres primero: las uniones se reusan
            if len(t.puntos) < 2 or t.largo <= 0.01:
                continue
            r = generar_tuberia(
                self.capa_nodos, self.capa_tramos, t.puntos,
                ConfigTuberia(tipo=TipoTramo.MATRIZ, material=op.material, pn_bar=op.pn_bar,
                              tuberia=t.tuberia, prefijo_tramo="C"),
                muestreador_dem=muestreador, tolerancia=0.05)
            creados += r.tramos_creados
            if not r.tramos_creados:
                avisos.extend(r.mensajes[:1])

        diametros = {}
        for t in res.tramos:
            if t.tuberia is not None:
                diametros[t.tuberia.nominal] = diametros.get(t.tuberia.nominal, 0.0) + t.largo
        detalle = " + ".join(f'{n}/{l:.0f} m' for n, l in sorted(
            diametros.items(), key=lambda kv: -kv[1]))
        turnos = len(res.turnos)
        criterio = (tr("económico (tubería + energía por turno)") if res.criterio == "económico"
                    else tr("por velocidad máxima"))
        mensajes = informe + [
            tr("Matriz: {res_largo:.0f} m por los linderos en {creados} tramo(s): {detalle}, para {sum_q_for__p_q_in:.2f} L/s en {len_hidrantes} hidrante(s). Diámetros {criterio}, con {turnos} turno(s)").format(res_largo=res.largo, creados=creados, detalle=detalle, sum_q_for__p_q_in=sum(q for _p, q in hidrantes), len_hidrantes=len(hidrantes), criterio=criterio, turnos=turnos)
            + (tr(" ({res_turnos_dados} del campo «turno» de las subunidades)").format(res_turnos_dados=res.turnos_dados)
               if res.turnos_dados else "")
            + (tr(" de hasta {op_caudal_max_ls:g} L/s.").format(op_caudal_max_ls=op.caudal_max_ls) if op.caudal_max_ls > 0 else "."),
            tr("Revise el trazado, calcule con EPANET y, si hace falta, ajuste. Un solo Ctrl+Z "
            "deshace todo el diseño."),
        ]
        if res.criterio != "económico" and op.bombeado:
            mensajes.append(tr("El catálogo no tiene precios para esa tubería: se dimensionó por "
                            "velocidad. Cargue los costos para el diámetro económico."))
        self.panel.mensajes(mensajes, "ok" if not (avisos or res.mensajes) else "aviso")
        if avisos or res.mensajes:
            self.panel.mensajes(res.mensajes + avisos[:12], "aviso")
        try:
            self._refrescar_enganche_local()
        except Exception:  # noqa: BLE001
            silenciado()
            pass
