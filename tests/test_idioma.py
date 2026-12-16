# -*- coding: utf-8 -*-
"""Idiomas del plugin: español e inglés (0.131.0)."""
from __future__ import annotations

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import i18n                             # noqa: E402


class TestElegir(unittest.TestCase):

    def test_sigue_a_qgis(self):
        for codigo in ("es", "es_PE", "es-ES", "ES_es"):
            self.assertEqual(i18n.elegir(codigo), "es", codigo)
        for codigo in ("en", "en_US", "pt_BR", "fr", "de_DE", "C"):
            self.assertEqual(i18n.elegir(codigo), "en", codigo)

    def test_sin_dato_espanol(self):
        self.assertEqual(i18n.elegir(""), "es")
        self.assertEqual(i18n.elegir(None), "es")

    def test_la_preferencia_manda(self):
        self.assertEqual(i18n.elegir("es_PE", "en"), "en")
        self.assertEqual(i18n.elegir("en_US", "es"), "es")
        self.assertEqual(i18n.elegir("en_US", "klingon"), "en")


class TestTr(unittest.TestCase):

    def tearDown(self):
        i18n.fijar_idioma("es")

    def test_en_espanol_no_toca_nada(self):
        i18n.fijar_idioma("es")
        for texto in ("Calcular ADT", "Aceptar", "lo que sea", ""):
            self.assertEqual(i18n.tr(texto), texto)

    def test_en_ingles_traduce_lo_que_hay(self):
        i18n.fijar_idioma("en")
        self.assertEqual(i18n.tr("Calcular ADT"), "Calculate TDH")
        self.assertEqual(i18n.tr("Cancelar"), "Cancel")

    def test_lo_que_falta_sale_en_espanol(self):
        i18n.fijar_idioma("en")
        self.assertEqual(i18n.tr("Frase que nadie tradujo todavía"),
                         "Frase que nadie tradujo todavía")
        self.assertEqual(i18n.tr(None), None)
        self.assertEqual(i18n.tr(12), 12)

    def test_un_idioma_desconocido_es_espanol(self):
        self.assertEqual(i18n.fijar_idioma("fr"), "es")


class TestCatalogo(unittest.TestCase):
    """Cada traducción conserva lo que el código espera encontrar en el texto."""

    @classmethod
    def setUpClass(cls):
        with open(i18n.ruta_catalogo(), encoding="utf-8") as fh:
            cls.cat = json.load(fh)

    def test_es_un_diccionario_de_textos(self):
        self.assertGreater(len(self.cat), 700)
        for es, en in self.cat.items():
            self.assertIsInstance(es, str)
            self.assertIsInstance(en, str)
            self.assertTrue(en.strip() or not es.strip(), es)

    def test_los_marcadores_de_formato_son_los_mismos(self):
        for es, en in self.cat.items():
            self.assertEqual(sorted(re.findall(r"\{[^{}]*\}", es)),
                             sorted(re.findall(r"\{[^{}]*\}", en)), es)

    def test_las_etiquetas_html_son_las_mismas(self):
        for es, en in self.cat.items():
            self.assertEqual(sorted(re.findall(r"</?\w+[^>]*>", es)),
                             sorted(re.findall(r"</?\w+[^>]*>", en)), es)

    def test_espacios_de_borde_y_puntuacion_final(self):
        for es, en in self.cat.items():
            self.assertEqual(es[:1] == " ", en[:1] == " ", es)
            self.assertEqual(es[-1:] == " ", en[-1:] == " ", es)
            self.assertEqual(es.endswith(":"), en.endswith(":"), es)
            self.assertEqual(es.endswith("…"), en.endswith("…"), es)

    def test_los_aceleradores_de_menu(self):
        for es, en in self.cat.items():
            if "&" in es and "&nbsp;" not in es:
                self.assertEqual(es.count("&"), en.count("&"), es)

    def test_no_se_traducen_nombres_de_capas_ni_campos(self):
        for nombre in ("red_nodos", "red_tramos", "riego_sectores", "riego_lotes",
                       "riego_subunidades", "nodo_ini", "nodo_fin", "consigna", "ventosa",
                       "purga", "matriz", "lateral", "portalateral", "valvula", "bomba"):
            self.assertNotIn(nombre, self.cat, nombre)

    def test_toda_la_barra_y_los_menus_estan_traducidos(self):
        from agroft_hidraulica.tests import test_ciclo_vida as cv
        if cv.QT is None:
            self.skipTest("Se necesita PyQt5 o PyQt6")
        cv._preparar_entorno()
        from agroft_hidraulica.gui import barra
        faltan = []
        for a in barra.ACCIONES:
            for texto in (a.titulo, a.ayuda):
                if texto and texto not in self.cat and re.search(r"[a-záéíóúñ]{3,}", texto):
                    faltan.append(texto)
        for _e, titulo, _c in barra.ETAPAS:
            if titulo not in self.cat:
                faltan.append(titulo)
        for texto, _i in barra.BOTONES_ETAPA.values():
            if texto not in self.cat:
                faltan.append(texto)
        self.assertEqual(faltan, [])


class TestInterfazEnIngles(unittest.TestCase):
    """El panel, la barra y los parámetros, con el plugin en inglés."""

    @classmethod
    def setUpClass(cls):
        from agroft_hidraulica.tests import test_ciclo_vida as cv
        if cv.QT is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.gui import idioma as idioma_mod
        from agroft_hidraulica.plugin import AgroftHidraulica
        cls.idioma_mod = idioma_mod
        cls.antes = os.environ.get(idioma_mod.VARIABLE)
        os.environ[idioma_mod.VARIABLE] = "en"
        cls.plugin = AgroftHidraulica(cls.Iface())
        cls.plugin.initGui()
        cls.panel = cls.plugin.panel

    @classmethod
    def tearDownClass(cls):
        try:
            cls.plugin.unload()
        finally:
            if cls.antes is None:
                os.environ.pop(cls.idioma_mod.VARIABLE, None)
            else:
                os.environ[cls.idioma_mod.VARIABLE] = cls.antes
            i18n.fijar_idioma("es")

    def test_arranca_en_ingles(self):
        self.assertEqual(i18n.idioma(), "en")

    def test_los_menus_y_las_acciones(self):
        b = self.plugin.barra
        self.assertEqual(b.acciones["adt"].text(), "Calculate TDH")
        self.assertEqual(b.acciones["alivio"].text(), "Relief valve: where and at what setting…")
        self.assertIn("Solves with the installed EPANET engine.",
                      b.acciones["calcular_epanet"].toolTip())
        titulos = [m.title() for m in b._menus_etapa.values()]
        self.assertIn("&5. Checks", titulos)
        self.assertNotIn("&5. Verificación", titulos)

    def test_el_panel(self):
        p = self.panel
        p.tabs.setCurrentIndex(0)
        self.assertEqual(p.tabs.tabText(0), "Status")
        self.assertEqual(p.chk_avanzado.text(), "Advanced")
        self.assertIn("Messages", p.btn_log.text())
        textos = {b.text() for b in p.dock_resultados._botones_verificaciones}
        self.assertIn("Check network", textos)
        self.assertIn("Relief valve…", textos)

    def test_los_parametros_con_su_rotulo(self):
        from agroft_hidraulica.gui import modo
        p = self.panel
        self.assertEqual(modo.etiqueta_de(p.txt_alivios).text(), "Relief valves:")
        self.assertEqual(modo.etiqueta_de(p.spn_vmax).text(), "Maximum velocity:")
        self.assertTrue(p.spn_vmax.toolTip() == "" or "velocidad" not in p.spn_vmax.toolTip())
        d = p.dialogo_parametros
        self.assertEqual(d.lista.item(5).text(), "Water hammer and air valves")
        self.assertEqual(d.windowTitle(), "Project settings")

    def test_los_desplegables_se_traducen_por_su_dato_no_por_su_texto(self):
        p = self.panel
        combo = p.cmb_proteccion_ariete
        self.assertEqual(combo.itemText(0), "None")
        self.assertEqual(combo.itemData(0), "ninguna")            # el dato no cambia
        # un material del catálogo es su propio texto: no se toca
        self.assertIn("PVC", [p.cmb_mat_tuberia.itemText(i)
                              for i in range(p.cmb_mat_tuberia.count())])

    def test_los_parametros_que_se_leen_son_los_mismos(self):
        prm = self.panel.leer_parametros()
        self.assertEqual(prm.proteccion_ariete, "ninguna")
        self.assertEqual(prm.valvulas_alivio, "")

    def test_el_estado_del_proyecto(self):
        self.plugin.refrescar_estado()
        html = self.panel.lbl_estado.text()
        self.assertIn("Project layers", html)
        self.assertIn("there are no network layers yet", html)
        self.assertNotIn("Capas del proyecto", html)
        self.assertEqual(self.panel.btn_siguiente.text(), "Create project layers…")

    def test_el_selector_guarda_la_preferencia(self):
        d = self.panel.dialogo_parametros
        self.assertEqual(d.cmb_idioma.count(), 3)
        guardados = []
        original = self.idioma_mod.guardar_preferencia
        self.idioma_mod.guardar_preferencia = guardados.append
        try:
            d.cmb_idioma.setCurrentIndex(d.cmb_idioma.findData("es"))
            self.assertIn("QGIS", d.lbl_idioma.text())           # pide reiniciar
            d.cmb_idioma.setCurrentIndex(d.cmb_idioma.findData("en"))
            self.assertEqual(d.lbl_idioma.text(), "")            # ya está en inglés
            d.cmb_idioma.setCurrentIndex(d.cmb_idioma.findData(""))
        finally:
            self.idioma_mod.guardar_preferencia = original
        self.assertEqual(guardados, ["es", "en", ""])

    def test_traducir_otra_vez_no_cambia_nada(self):
        self.panel.traducir_interfaz()
        self.assertEqual(self.panel.traducir_interfaz(), 0)

    # --- 0.132.0: los diálogos, las tablas y lo que se pinta ------------------

    def test_la_tabla_del_clima_encuentra_sus_columnas(self):
        """Las columnas del clima se buscan por su título: traducido el título,
        la búsqueda tiene que seguir dando con ellas."""
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia
        from agroft_hidraulica.tests.test_clima_importar import CROPWAT
        d = DialogoAgronomia(None)
        try:
            d.pegar_clima(CROPWAT)
            titulos = [d.tabla.horizontalHeaderItem(c).text()
                       for c in range(d.tabla.columnCount())]
            self.assertIn("Wind (km/day)", titulos)
            self.assertIn("T min (°C)", titulos)
            self.assertNotIn("T mín (°C)", titulos)
            self.assertAlmostEqual(d._celda(0, "T mín (°C)"), 20.6)
            self.assertAlmostEqual(d.viento_ms(0), 173 / 86.4, places=3)
            self.idioma_mod.traducir(d)                  # el vigía, al abrirse
            self.assertAlmostEqual(d._celda(0, "T mín (°C)"), 20.6)
            serie = d.serie_clima()
            self.assertIsNotNone(serie.meses[0].t_min)
            self.assertIsNotNone(serie.meses[0].t_max)
        finally:
            d.deleteLater()

    def test_las_cabeceras_de_las_tablas_de_resultados(self):
        from agroft_hidraulica.core import tablas as tb
        from agroft_hidraulica.gui import dock_resultados as dr
        columnas = [c for c in tb.COLUMNAS_TRAMOS][:6] if hasattr(tb, "COLUMNAS_TRAMOS") else None
        if columnas is None:
            columnas = [tb.Columna("id", "Tramo"), tb.Columna("tipo", "Tipo")]
        modelo = dr.ModeloFilas(columnas)
        vistos = [modelo.headerData(i, dr.HORIZONTAL) for i in range(len(columnas))]
        for columna, visto in zip(columnas, vistos):
            self.assertEqual(visto, i18n.tr(columna.titulo))
        self.assertTrue(any(v != c.titulo for v, c in zip(vistos, columnas)), vistos)

    def test_un_dialogo_sale_en_ingles_sin_esperar_al_vigia(self):
        """Los textos van traducidos desde que se crean: lo que un diálogo
        escribe después (al marcar una casilla) ya no depende del repaso."""
        from agroft_hidraulica.gui.dialogo_elementos import DialogoTanque
        d = DialogoTanque(None)
        try:
            from PyQt6.QtWidgets import QLabel
        except ImportError:
            from PyQt5.QtWidgets import QLabel
        try:
            textos = [w.text() for w in d.findChildren(QLabel) if w.text()]
            self.assertTrue(textos)
            for texto in textos:
                self.assertFalse(i18n.traducido(texto), texto)
        finally:
            d.deleteLater()

    # --- 0.133.0: informes y tablas -------------------------------------------

    def test_una_parada_se_reconoce_en_ingles(self):
        """La maniobra es un dato: se queda en español y se enseña traducida."""
        from agroft_hidraulica.core import ariete as ar
        from agroft_hidraulica.tests import test_transitorio as tt
        red, e = tt.caso()
        self.assertTrue(e.es_parada)
        self.assertTrue(e.maniobra.startswith("parada de la bomba"))
        self.assertTrue(e.ver_maniobra().startswith("stop of pump"), e.ver_maniobra())
        html = ar.tabla_html(ar.analizar(red)) if hasattr(ar, "tabla_html") else ""
        if html:
            self.assertIn("Manoeuvre", html)
            self.assertNotIn("Maniobra", html)

    def test_las_celdas_de_texto_se_ven_traducidas_y_el_dato_no_cambia(self):
        from agroft_hidraulica.core import tablas as tb
        from agroft_hidraulica.gui import dock_resultados as dr
        modelo = dr.ModeloFilas([tb.Columna("estado", "Estado"), tb.Columna("p", "P (m)", 1)])
        modelo.filas = [{"estado": "cumple", "p": 12.0}]
        self.assertEqual(modelo.data(modelo.index(0, 0)), "complies")
        self.assertEqual(modelo.data(modelo.index(0, 1)), "12.0")
        self.assertEqual(modelo.filas[0]["estado"], "cumple")

    def test_la_revision_de_la_red_habla_ingles(self):
        from agroft_hidraulica.core import revision
        from agroft_hidraulica.core.red import Red
        hallazgos = revision.revisar(Red())
        textos = " ".join(str(getattr(h, "titulo", h)) for h in hallazgos)
        self.assertIn("The network has no source", textos)


class TestEnvueltos(unittest.TestCase):
    """tr() en el código de la interfaz: que no se cuele donde no debe."""

    RAIZ = os.path.join(os.path.dirname(__file__), "..", "gui")

    def _fuentes(self):
        for nombre in sorted(os.listdir(self.RAIZ)):
            if nombre.endswith(".py"):
                with open(os.path.join(self.RAIZ, nombre), encoding="utf-8") as fh:
                    yield nombre, fh.read()

    def test_quien_usa_tr_lo_importa(self):
        for nombre, fuente in self._fuentes():
            if re.search(r"(?<![\w.])tr\(", fuente) and nombre != "idioma.py":
                self.assertRegex(fuente, r"(?m)^from \.\.core\.i18n import .*\btr\b", nombre)

    def test_no_hay_tr_dobles(self):
        for nombre, fuente in self._fuentes():
            self.assertNotIn("tr(tr(", fuente, nombre)

    def test_las_busquedas_van_con_el_texto_en_espanol(self):
        """Lo que se compara o se busca no se traduce: se compara la clave."""
        for nombre, fuente in self._fuentes():
            for patron in (r"findText\(tr\(", r"setCurrentText\(tr\(", r"==\s*tr\(",
                           r"self\._celda\(i, tr\(", r"\.get\(tr\("):
                self.assertIsNone(re.search(patron, fuente), f"{nombre}: {patron}")


if __name__ == "__main__":
    unittest.main()
