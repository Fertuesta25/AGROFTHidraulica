"""La barra por familias, el panel Diseño y «Parámetros del proyecto».

    python3 tests/test_panel_diseno.py

Sobre PyQt real y el entorno simulado de `test_ciclo_vida`.
"""

from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class Base(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica
        from agroft_hidraulica.gui import barra as barra_mod

        cls.Plugin = AgroftHidraulica
        cls.barra_mod = barra_mod

    def setUp(self):
        self.proyecto = self.Proyecto.instance()
        self.proyecto.entradas.clear()
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.panel = self.plugin.panel

    def tearDown(self):
        self.plugin.unload()


class TestBarra(Base):

    def test_la_disposicion_pone_cada_suelta_una_vez(self):
        sueltas = [p for p in self.barra_mod.DISPOSICION if isinstance(p, str) and p != "|"]
        self.assertEqual(len(sueltas), len(set(sueltas)))
        self.assertLessEqual(set(sueltas), set(self.barra_mod.POR_CLAVE))

    def test_cada_etapa_tiene_su_boton_en_orden(self):
        en_barra = [p[1] for p in self.barra_mod.DISPOSICION if isinstance(p, tuple)]
        self.assertEqual(en_barra, [e for e, _t, _c in self.barra_mod.ETAPAS])

    def test_la_accion_inicial_de_cada_boton_es_de_su_etapa(self):
        for etapa, (_t, inicial) in self.barra_mod.BOTONES_ETAPA.items():
            if inicial is not None:
                self.assertEqual(self.barra_mod.POR_CLAVE[inicial].grupo, etapa)

    def test_la_barra_es_corta(self):
        """Doce accesos como mucho: el panel, siete etapas y tres de dibujo."""
        self.assertLessEqual(len(self.barra_mod.DISPOSICION) - self.barra_mod.DISPOSICION.count("|"), 12)

    def test_el_boton_muestra_la_herramienta_en_curso(self):
        b = self.plugin.barra
        boton = b._desplegables["elementos"]
        self.assertEqual(b.ultima("elementos"), "bomba")
        self.assertEqual(boton.text(), "Elementos")
        b.marcar("valvula")
        self.assertEqual(b.ultima("elementos"), "valvula")
        self.assertTrue(b.acciones["valvula"].isChecked())
        self.assertTrue(boton.isChecked(), "hundido mientras la herramienta está activa")
        b.marcar(None)
        self.assertFalse(boton.isChecked())
        self.assertEqual(b.ultima("elementos"), "valvula", "recuerda la última")
        self.assertEqual(boton.text(), "Elementos")

    def test_elegir_en_el_menu_cambia_el_boton(self):
        b = self.plugin.barra
        menu = b._desplegables["trazado"].menu()
        menu.triggered.emit(b.acciones["siembra"])
        self.assertEqual(b.ultima("trazado"), "siembra")
        self.assertIn("Líneas y plantas", b._desplegables["trazado"].toolTip())

    def test_el_menu_de_la_barra_es_el_del_menu_principal(self):
        b = self.plugin.barra
        self.assertIs(b._desplegables["calculo"].menu(), b._menus_etapa["calculo"])

    def test_trazado_repite_la_ultima_y_conserva_su_nombre(self):
        b = self.plugin.barra
        pedidas = []
        b.pedida.connect(pedidas.append)
        boton = b._desplegables["trazado"]
        self.assertEqual(boton.text(), "Trazado")
        boton.click()
        self.assertEqual(pedidas, ["sector"])
        boton.menu().triggered.emit(b.acciones["partir"])
        pedidas.clear()
        boton.click()
        self.assertEqual(pedidas, ["partir"])
        self.assertEqual(boton.text(), "Trazado")

    def test_calculo_verificacion_y_salidas_abren_su_menu(self):
        b = self.plugin.barra
        for etapa in ("calculo", "verificacion", "salidas", "proyecto"):
            boton = b._desplegables[etapa]
            self.assertIsNone(b.ultima(etapa), etapa)
            self.assertFalse(boton.isCheckable(), etapa)
            self.assertEqual(boton.popupMode(), self.barra_mod._modo_menu(boton), etapa)

    def test_por_omision_solo_iconos(self):
        b = self.plugin.barra
        estilo = self.barra_mod._estilo_solo_icono()
        for boton in b._desplegables.values():
            self.assertEqual(boton.toolButtonStyle(), estilo)
        self.assertIn("Trazado", b._desplegables["trazado"].toolTip())

    def test_proyecto_solo_abre_su_menu(self):
        b = self.plugin.barra
        boton = b._desplegables["proyecto"]
        self.assertIsNone(b.ultima("proyecto"))
        self.assertFalse(boton.isCheckable())

    def test_nombres_de_las_etapas_se_pueden_quitar(self):
        b = self.plugin.barra
        b.mostrar_nombres(False)
        from agroft_hidraulica.gui.barra import _estilo_solo_icono
        self.assertEqual(b._desplegables["salidas"].toolButtonStyle(), _estilo_solo_icono())
        b.mostrar_nombres(True)
        self.assertNotEqual(b._desplegables["salidas"].toolButtonStyle(), _estilo_solo_icono())

    def test_el_buscador_va_al_final_de_la_barra(self):
        b = self.plugin.barra
        self.assertIs(b.barra.actions()[-1], b._accion_buscar)

    def test_parametros_esta_en_el_menu_proyecto(self):
        spec = self.barra_mod.POR_CLAVE["parametros"]
        self.assertEqual(spec.grupo, "proyecto")
        self.assertEqual(self.Plugin.DESPACHO["parametros"], "abrir_parametros")


class TestPanelDiseno(Base):

    def visibles(self):
        nombres = {id(getattr(self.panel, n)): n for n in self.panel._nombres_de_grupos()}
        return [nombres[id(w)] for w in self.panel._grupos_en_pagina if id(w) in nombres]

    def test_sin_herramienta_enseña_el_estado(self):
        self.assertIsNone(self.panel.herramienta_mostrada)
        self.assertEqual(self.visibles(), list(self.panel.PAGINA_ESTADO))
        self.assertTrue(self.panel.btn_terminar.isHidden())

    def test_cada_herramienta_enseña_sus_grupos(self):
        for clave, grupos in self.panel.PAGINAS.items():
            with self.subTest(clave=clave):
                self.panel.mostrar_herramienta(clave)
                self.assertEqual(self.visibles(), list(grupos))
                self.assertFalse(self.panel.btn_terminar.isHidden())
                plegados = self.panel.PLEGADOS.get(clave, ())
                for n in self.panel._nombres_de_grupos():
                    g = getattr(self.panel, n)
                    self.assertEqual(g.isHidden(), n not in grupos or n in plegados, n)

    def test_la_capa_de_referencia_en_todas_las_de_dibujo(self):
        """Caso real: al trazar la matriz sobre el plano del CAD («RED
        PRINCIPAL») no había dónde elegir la capa de referencia: solo salía con
        la subunidad, aunque valía para todas las herramientas."""
        for clave in ("tuberia", "portalateral", "lateral", "sector", "lote"):
            with self.subTest(clave=clave):
                self.panel.mostrar_herramienta(clave)
                self.assertIn("g_referencia", self.visibles())
        self.panel.mostrar_herramienta("bomba")
        self.assertNotIn("g_referencia", self.visibles())
        # el selector ya no va dentro del dibujo de la subunidad
        self.assertIs(self.panel.cmb_ref_sector.parentWidget(), self.panel.g_referencia)

    def test_con_el_fundo_el_boton_copia_fundos(self):
        """Caso real: con «Dibujar fundo», «Copiar de otra capa…» abría la
        ventana de copiar subunidades. El grupo es el mismo para los dos."""
        pedidas = []
        self.panel.pedirAccion.connect(pedidas.append)
        self.panel.mostrar_herramienta("lote")
        self.assertEqual(self.panel.g_dibujo_sector.title(), "Dibujo del fundo")
        self.assertIn("fundos", self.panel.btn_copiar_poligonos.text())
        self.assertTrue(self.panel.btn_ordenar_poligonos.isHidden())
        self.panel.btn_copiar_poligonos.click()
        self.assertEqual(pedidas, ["copiar_lotes"])
        # y con la subunidad vuelve a copiar subunidades
        self.panel.mostrar_herramienta("sector")
        self.assertEqual(self.panel.g_dibujo_sector.title(), "Dibujo de la subunidad")
        self.assertFalse(self.panel.btn_ordenar_poligonos.isHidden())
        self.panel.btn_copiar_poligonos.click()
        self.assertEqual(pedidas, ["copiar_lotes", "copiar_sectores"])

    def test_el_lateral_va_plegado_con_el_portalateral(self):
        self.panel.mostrar_herramienta("portalateral")
        boton = self.panel._pliegues["g_lateral"]
        self.assertTrue(self.panel.g_lateral.isHidden())
        self.assertIn("▸", boton.text())
        boton.setChecked(True)
        self.assertFalse(self.panel.g_lateral.isHidden())
        self.assertIn("▾", boton.text())
        # con el lateral, el mismo grupo va abierto y sin botón
        self.panel.mostrar_herramienta("lateral")
        self.assertFalse(self.panel.g_lateral.isHidden())
        self.assertTrue(boton.isHidden())
        # y al volver se acuerda de que se abrió
        self.panel.mostrar_herramienta("portalateral")
        self.assertFalse(self.panel.g_lateral.isHidden())

    def test_ningun_grupo_queda_como_ventana_suelta(self):
        for n in self.panel._nombres_de_grupos():
            with self.subTest(grupo=n):
                self.assertIsNotNone(getattr(self.panel, n).parentWidget())

    def test_una_herramienta_sin_opciones_enseña_su_ayuda(self):
        self.panel.mostrar_herramienta("partir")
        self.assertEqual(self.visibles(), [])
        self.assertIn("inserta un nodo", self.panel.lbl_ayuda_herramienta.text())

    def test_la_herramienta_del_plugin_mueve_el_panel(self):
        self.plugin._clave_activa = "lateral"
        self.plugin._marcar_herramienta("lateral")
        self.assertEqual(self.panel.herramienta_mostrada, "lateral")
        self.assertEqual(self.panel.pagina_actual(), "trazado")
        self.plugin._soltar()
        self.assertIsNone(self.panel.herramienta_mostrada)

    def test_terminar_suelta_la_herramienta(self):
        llamadas = []
        self.plugin.soltar_herramienta = lambda: llamadas.append(1)
        self.panel.btn_terminar.click()
        self.assertEqual(llamadas, [1])

    def test_los_botones_del_panel_piden_a_la_barra(self):
        pedidas = []
        self.plugin.verificar_red = lambda: pedidas.append("verificar")
        self.panel.mostrar_estado([], ("verificar", "Verificar red", "x"))
        self.panel.btn_siguiente.click()
        self.assertEqual(pedidas, ["verificar"])

    def test_por_omision_darcy_weisbach_y_sin_perdidas_locales(self):
        p = self.panel.leer_parametros()
        self.assertEqual(p.metodo_perdida, "DW")
        self.assertFalse(p.incluir_perdidas_locales)
        self.assertEqual(self.panel.cmb_metodo.currentText(), "Darcy-Weisbach")
        # el porcentaje de locales solo se edita con las locales activadas
        self.assertFalse(self.panel.spn_locales.isEnabled())
        self.panel.chk_locales.setChecked(True)
        self.assertTrue(self.panel.spn_locales.isEnabled())
        self.panel.chk_locales.setChecked(False)

    def test_los_controles_siguen_siendo_del_panel(self):
        """El diálogo aloja los controles, pero se leen igual que antes."""
        self.panel.spn_vmax.setValue(1.35)
        self.assertAlmostEqual(self.panel.leer_parametros().v_max, 1.35)
        self.assertIn("v_max", self.panel.dialogo_parametros.claves())
        self.assertIn("adt_margen", self.panel.dialogo_parametros.claves())
        self.assertNotIn("lateral_separacion", self.panel.dialogo_parametros.claves())

    def test_resumen_y_adt_van_a_su_pestana_de_etapa(self):
        dock = self.panel.dock_resultados
        self.panel.mostrar_resumen("<p>hola</p>")
        self.assertEqual(self.panel.pagina_actual(), "resumen")
        self.assertIn("hola", dock.resumen.toPlainText())
        self.panel.mostrar_resumen("<p>metrado</p>", "informes")
        self.assertIn("metrado", dock.informe.toPlainText())
        self.assertEqual(self.panel.pagina_actual(), "informes")
        self.panel.mostrar_adt("ADT 40 m")
        self.assertEqual(self.panel.pagina_actual(), "bomba")
        self.panel.mostrar_resumen("<p>v</p>", "verificaciones")
        self.assertEqual(self.panel.pagina_actual(), "verificaciones")

    def test_estado_y_seis_pestanas_por_etapa(self):
        tabs = self.panel.tabs
        nombres = ["Estado", "Agronomía", "Trazado", "Elementos", "Cálculo", "Verificación",
                   "Salidas"]
        self.assertEqual(tabs.count(), 7)
        self.assertEqual(self.panel.pagina_actual(), "estado", "se abre en Estado")
        for i, nombre in enumerate(nombres):
            tabs.setCurrentIndex(i)
            textos = [tabs.tabText(j) for j in range(tabs.count())]
            self.assertEqual(textos, ["" if j != i else nombre for j in range(7)])
            self.assertIn(nombre, tabs.tabToolTip(i))
        salidas = [self.panel.tabs_salidas.tabText(i)
                   for i in range(self.panel.tabs_salidas.count())]
        self.assertEqual(salidas, ["Presentación", "Costos", "Informes"])

    def test_la_bomba_lleva_su_pagina_a_elementos(self):
        self.panel.mostrar_herramienta("bomba")
        self.assertEqual(self.panel.pagina_actual(), "elementos")
        self.assertTrue(self.panel.g_elementos_sin.isHidden())
        self.assertIn("g_bomba", self.visibles())
        self.panel.mostrar_herramienta(None)
        self.assertFalse(self.panel.g_elementos_sin.isHidden())
        self.panel.mostrar_herramienta("lateral")
        self.assertEqual(self.panel.pagina_actual(), "trazado")

    def test_una_herramienta_de_otra_etapa_no_cambia_la_pestana(self):
        self.panel.ir_a_pagina("verificaciones")
        self.panel.mostrar_herramienta("perfil")
        self.assertEqual(self.panel.pagina_actual(), "verificaciones")

    def test_estado_y_siguiente_paso_en_su_pestana(self):
        self.assertNotIn("g_siguiente", self.panel._nombres_de_grupos())
        self.panel.ir_a_pagina("estado")
        self.assertEqual(self.panel.pagina_actual(), "estado")
        pagina = self.panel.tabs.currentWidget()
        self.assertTrue(pagina.isAncestorOf(self.panel.g_siguiente))
        self.assertTrue(pagina.isAncestorOf(self.panel.g_estado))
        self.assertFalse(self.panel.g_estado.isHidden())
        caja = self.panel.g_estado.parentWidget().layout()
        self.assertLess(caja.indexOf(self.panel.g_estado), caja.indexOf(self.panel.g_siguiente),
                        "el siguiente paso va debajo de la lista")

    def test_agronomia_sin_y_con_resultado(self):
        self.panel.mostrar_agronomia(None)
        self.assertTrue(self.panel.tabla_agronomia.isHidden())
        from agroft_hidraulica.core import agronomia as ag

        class Res:
            ok = True

            def filas(self):
                return [("Necesidades netas", "5.20", "mm/día")]

        self.panel.mostrar_agronomia(Res())
        self.assertFalse(self.panel.tabla_agronomia.isHidden())
        self.assertIn("5.20", self.panel.tabla_agronomia.toPlainText())
        # 0.95: un diseño de verdad sale en bloques, como el cuadro del plano
        r = ag.calcular(ag.DatosAgronomicos(cultivo="Palto"))
        self.panel.mostrar_agronomia(r)
        texto = self.panel.tabla_agronomia.toPlainText()
        for bloque in ("Proyecto y cultivo", "Necesidades de agua", "Características agronómicas",
                       "Operación", "Velocidad de aplicación", "Palto"):
            self.assertIn(bloque, texto)


class TestDialogoParametros(Base):

    def test_cancelar_devuelve_lo_que_habia(self):
        d = self.panel.dialogo_parametros
        self.panel.spn_vmax.setValue(1.5)
        d.recordar()
        self.panel.spn_vmax.setValue(2.2)
        self.panel.chk_hidrociclon.setChecked(True)
        d.reject()
        self.assertAlmostEqual(self.panel.spn_vmax.value(), 1.5)
        self.assertFalse(self.panel.chk_hidrociclon.isChecked())

    def test_aceptar_conserva_y_se_guarda_en_el_proyecto(self):
        d = self.panel.dialogo_parametros
        d.recordar()
        self.panel.spn_vmax.setValue(1.25)
        d.accept()
        self.assertTrue(self.plugin._guardar_estado_en_proyecto())
        self.assertAlmostEqual(self.panel.spn_vmax.value(), 1.25)

    def test_restaurar_solo_toca_lo_del_dialogo(self):
        d = self.panel.dialogo_parametros
        omision = self.panel.spn_vmax.value()
        self.panel.spn_vmax.setValue(2.5)
        self.panel.spn_sep_emisor.setValue(0.3)
        d.restaurar_por_omision()
        self.assertAlmostEqual(self.panel.spn_vmax.value(), omision)
        self.assertAlmostEqual(self.panel.spn_sep_emisor.value(), 0.3)

    def test_abrir_desde_la_barra(self):
        abiertos = []
        self.panel.dialogo_parametros.exec = lambda: abiertos.append(1) or 0
        self.plugin.despachar("parametros")
        self.assertEqual(abiertos, [1])


class TestEstadoDelProyecto(Base):

    def filas(self):
        filas, siguiente = self.plugin.estado_del_proyecto()
        return {t: (n, d) for n, t, d, *_a in filas}, siguiente

    def test_sin_capas_lo_primero_es_crearlas(self):
        filas, siguiente = self.filas()
        self.assertEqual(filas["Capas del proyecto"][0], "pendiente")
        self.assertEqual(siguiente[0], "crear_capas")

    def test_verificada_con_avisos(self):
        self.plugin._anotar_verificacion(3)
        filas, _s = self.filas()
        self.assertIn("Verificada con 3 avisos", filas)
        self.assertEqual(filas["Verificada con 3 avisos"][0], "aviso")

    def test_tras_calcular_sigue_la_adt_y_luego_la_memoria(self):
        self.plugin._anotar_calculo("EPANET · epyt · PDA")
        filas, siguiente = self.filas()
        self.assertEqual(filas["Calculada"][0], "ok")
        # sin capas, lo primero sigue siendo crearlas
        self.assertEqual(siguiente[0], "crear_capas")

    def test_el_orden_de_los_pasos(self):
        self.plugin.estado_del_proyecto  # noqa: B018
        import agroft_hidraulica.acciones.tablero as tab

        class CapaFalsa:
            def __init__(self, n):
                self.n = n

            def featureCount(self):
                return self.n

            def source(self):
                return "/datos/red.gpkg|layername=red_nodos"

            def name(self):
                return "mde"

        original = tab.capas_mod.buscar_capas
        tab.capas_mod.buscar_capas = lambda: (CapaFalsa(10), CapaFalsa(9))
        self.plugin._buscar_capa_sectores = lambda: CapaFalsa(2)
        try:
            _f, siguiente = self.filas()
            self.assertEqual(siguiente[0], "verificar")
            self.plugin._anotar_verificacion(0)
            self.assertEqual(self.filas()[1][0], "calcular_epanet")
            self.plugin._anotar_calculo("interno")
            self.assertEqual(self.filas()[1][0], "adt")

            class Adt:
                adt = 41.8
                caudal_m3s = 0.0186

            self.plugin.res_adt = Adt()
            self.assertEqual(self.filas()[1][0], "presiones")
            self.plugin._anotar_presiones(0)
            filas, siguiente = self.filas()
            # con más de un sector, antes de la memoria van los turnos
            self.assertEqual(siguiente[0], "turnos")

            class Plan:
                turnos = [1, 2]

                def palabra(self):
                    return "subunidades"

            self.plugin.plan_turnos = Plan()
            filas, siguiente = self.filas()
            self.assertEqual(siguiente[0], "memoria")
            self.assertEqual(filas["Turnos de riego"], ("ok", "2 turno(s) de subunidades"))
            self.assertEqual(filas["Programa de riego"][0], "pendiente")
            self.assertEqual(filas["ADT y bomba"], ("ok", "41.8 m con 18.6 L/s"))
            self.assertEqual(filas["Red dibujada"], ("ok", "10 nodos, 9 tramos"))
            self.assertEqual(filas["2 subunidades de riego"][0], "ok")
        finally:
            tab.capas_mod.buscar_capas = original

    def test_sin_subunidades_se_ofrece_copiarlas(self):
        """Caso real: con el fundo listo, «Subunidades de riego» solo llevaba a
        dividir el fundo; quien ya las tiene en otra capa no veía cómo traerlas."""
        import agroft_hidraulica.acciones.tablero as tab
        from agroft_hidraulica.gis import lotes as lotes_mod

        class CapaFalsa:
            def __init__(self, n):
                self.n = n

            def featureCount(self):
                return self.n

            def source(self):
                return "/datos/red.gpkg|layername=red_nodos"

        original, original_lotes = tab.capas_mod.buscar_capas, lotes_mod.buscar_lotes
        tab.capas_mod.buscar_capas = lambda: (CapaFalsa(0), CapaFalsa(0))
        self.plugin._buscar_capa_sectores = lambda: CapaFalsa(0)
        try:
            for n_fundos, principal in ((1, "sectorizar"), (0, "sector")):
                with self.subTest(fundos=n_fundos):
                    lotes_mod.buscar_lotes = lambda n=n_fundos: CapaFalsa(n)
                    filas, siguiente = self.plugin.estado_del_proyecto()
                    sub = [f for f in filas if f[1] == "Subunidades de riego"][0]
                    claves = [c for _t, c in sub[4]]
                    self.assertIn("copiar_sectores", claves)
                    self.assertIn("sector", claves)
                    self.assertEqual("sectorizar" in claves, bool(n_fundos))
                    self.assertEqual(siguiente[0], principal)
                    self.assertEqual(siguiente[3][0], "copiar_sectores")
        finally:
            tab.capas_mod.buscar_capas = original
            lotes_mod.buscar_lotes = original_lotes

    def test_las_opciones_y_el_segundo_boton_en_el_panel(self):
        pedidas = []
        self.panel.pedirAccion.connect(pedidas.append)
        self.panel.mostrar_estado(
            [("pendiente", "Subunidades de riego", "ninguna", "sectorizar",
              (("dividir el fundo", "sectorizar"), ("copiar de otra capa", "copiar_sectores")))],
            ("sectorizar", "Dividir el fundo en subunidades", "Parta el fundo.",
             ("copiar_sectores", "Copiar subunidades de otra capa…")))
        html = self.panel.lbl_estado.text()
        self.assertIn('href="copiar_sectores"', html)
        self.assertIn("copiar de otra capa", html)
        self.assertFalse(self.panel.btn_alternativa.isHidden())
        self.assertEqual(self.panel.btn_alternativa.text(), "Copiar subunidades de otra capa…")
        self.panel.btn_alternativa.click()
        self.panel.lbl_estado.linkActivated.emit("copiar_sectores")
        self.assertEqual(pedidas, ["copiar_sectores", "copiar_sectores"])
        # sin segundo paso, el botón se va
        self.panel.mostrar_estado([], ("verificar", "Verificar red", "x"))
        self.assertTrue(self.panel.btn_alternativa.isHidden())

    def test_el_panel_pinta_la_lista(self):
        self.plugin._anotar_verificacion(2)
        self.plugin.refrescar_estado()
        texto = self.panel.lbl_estado.text()
        self.assertIn("Verificada con 2 avisos", texto)
        self.assertIn("Capas del proyecto", texto)
        self.assertIn('href="verificar"', texto)

    def test_un_clic_en_el_paso_lo_abre(self):
        pedidas = []
        self.panel.pedirAccion.connect(pedidas.append)
        self.panel.mostrar_estado([("pendiente", "Turnos de riego", "", "turnos")], None)
        self.assertIn('href="turnos"', self.panel.lbl_estado.text())
        self.panel.lbl_estado.linkActivated.emit("turnos")
        self.assertEqual(pedidas, ["turnos"])

    def test_cerrar_el_proyecto_olvida_lo_calculado(self):
        self.plugin._anotar_calculo("interno")
        self.plugin._anotar_verificacion(1)
        self.plugin.res_adt = object()
        self.proyecto.cleared.emit()
        self.assertIsNone(self.plugin._calculo_hecho)
        self.assertIsNone(self.plugin._verificacion)
        self.assertIsNone(self.plugin.res_adt)
        self.assertNotIn("Calculada", self.panel.lbl_estado.text())


    def test_cerrar_el_proyecto_suelta_la_herramienta(self):
        sueltas = []
        self.plugin.herramienta = object()
        self.plugin.soltar_herramienta = lambda: (sueltas.append(1),
                                                  setattr(self.plugin, "herramienta", None))
        self.proyecto.cleared.emit()
        self.assertEqual(sueltas, [1])

    def test_una_comparacion_del_proyecto_anterior_se_descarta(self):
        class Resultado:
            ok = True
            mensajes = []
            holgada = True

        self.plugin._proyecto_de_la_comparacion = self.plugin._generacion_proyecto
        self.proyecto.cleared.emit()
        self.plugin._al_terminar_comparacion(Resultado())
        self.assertIsNone(self.plugin._comparacion)

    def test_los_nombres_no_rompen_la_lista(self):
        self.panel.mostrar_estado([("ok", "Modelo de elevación", "MDE <5m> & otros")], None)
        self.assertIn("MDE &lt;5m&gt; &amp; otros", self.panel.lbl_estado.text())


class TestModoBasicoAvanzado(Base):
    """0.126.0: en básico se ve lo esencial; ocultar no es desactivar."""

    def setUp(self):
        super().setUp()
        from agroft_hidraulica.gui import modo
        self.modo = modo
        self.panel.aplicar_modo(False, guardar=False)

    def _botones(self):
        d = self.panel.dock_resultados
        return {b.property("accion"): b for b in d._botones_verificaciones}

    def test_por_omision_es_basico(self):
        class Sin:
            def value(self, *a, **k):
                raise RuntimeError
        self.assertFalse(self.modo.leer(Sin()))

    def test_basico_oculta_los_controles_con_su_rotulo(self):
        for nombre in self.modo.CONTROLES_AVANZADOS:
            w = getattr(self.panel, nombre)
            self.assertTrue(w.isHidden(), nombre)
            rotulo = self.modo.etiqueta_de(w)
            if rotulo is not None:
                self.assertTrue(rotulo.isHidden(), nombre)
        self.assertFalse(self.panel.spn_vmax.isHidden())
        self.assertFalse(self.panel.cmb_proteccion_ariete.isHidden())

    def test_avanzado_los_ensena(self):
        self.panel.aplicar_modo(True, guardar=False)
        for nombre in self.modo.CONTROLES_AVANZADOS:
            w = getattr(self.panel, nombre)
            self.assertFalse(w.isHidden(), nombre)
            rotulo = self.modo.etiqueta_de(w)
            if rotulo is not None:
                self.assertFalse(rotulo.isHidden(), nombre)

    def test_todos_los_nombres_existen_y_la_mayoria_lleva_rotulo(self):
        con = sum(1 for n in self.modo.CONTROLES_AVANZADOS
                  if self.modo.etiqueta_de(getattr(self.panel, n)) is not None)
        self.assertGreaterEqual(con, len(self.modo.CONTROLES_AVANZADOS) - 3)

    def test_botones_de_verificaciones(self):
        b = self._botones()
        self.assertLessEqual(set(self.modo.ACCIONES_AVANZADAS), set(b))
        for clave in self.modo.ACCIONES_AVANZADAS:
            self.assertTrue(b[clave].isHidden(), clave)
        for clave in ("verificar", "presiones", "ventosas"):
            self.assertFalse(b[clave].isHidden(), clave)
        # sin huecos: los visibles ocupan la rejilla seguidos
        rejilla = self.panel.dock_resultados._rejilla_verificaciones
        visibles = [x for x in b.values() if not x.isHidden()]
        puestos = sorted(rejilla.getItemPosition(rejilla.indexOf(x))[:2] for x in visibles)
        self.assertEqual(puestos, [(i // 3, i % 3) for i in range(len(visibles))])
        self.panel.aplicar_modo(True, guardar=False)
        self.assertTrue(all(not x.isHidden() for x in self._botones().values()))

    def test_oculto_sigue_valiendo_y_se_avisa(self):
        d = self.panel.dialogo_parametros
        self.panel.aplicar_modo()
        self.assertTrue(d.lbl_ocultos.isHidden())
        self.panel.aplicar_modo(True, guardar=False)
        self.panel.spn_temp_agua.setValue(28.0)
        self.panel.aplicar_modo(False, guardar=False)
        self.assertAlmostEqual(self.panel.leer_parametros().temperatura_agua, 28.0)
        self.assertFalse(d.lbl_ocultos.isHidden())
        self.assertIn("1 ajuste avanzado", d.lbl_ocultos.text())
        self.panel.aplicar_modo(True, guardar=False)
        self.assertTrue(d.lbl_ocultos.isHidden())

    def test_las_dos_casillas_van_juntas(self):
        d = self.panel.dialogo_parametros
        d.chk_avanzado.setChecked(True)
        self.assertTrue(self.panel.chk_avanzado.isChecked())
        self.assertTrue(self.panel.modo_avanzado())
        self.panel.chk_avanzado.setChecked(False)
        self.assertFalse(d.chk_avanzado.isChecked())
        self.assertTrue(self.panel.spn_inercia_grupo.isHidden())

    def test_las_valvulas_de_alivio_van_a_los_parametros_y_al_proyecto(self):
        self.panel.txt_alivios.setText("  M=45; N2=38 ")
        self.assertEqual(self.panel.leer_parametros().valvulas_alivio, "M=45; N2=38")
        self.assertIn("valvulas_alivio", self.panel._persistentes)
        self.assertFalse(self.panel.txt_alivios.isHidden())      # no es de especialista
        self.assertIn("alivio", self._botones())
        self.assertIn("alivio", self.barra_mod.POR_CLAVE)
        self.assertTrue(hasattr(self.plugin, "proponer_alivio"))

    def test_las_acciones_avanzadas_siguen_en_la_barra(self):
        for clave in self.modo.ACCIONES_AVANZADAS:
            self.assertIn(clave, self.barra_mod.POR_CLAVE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
