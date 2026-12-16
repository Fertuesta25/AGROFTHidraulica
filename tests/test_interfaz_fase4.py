"""Fase 4 de la interfaz (0.86): ventanas que no bloquean el mapa, la ayuda «?»
de cada pestaña y nombres para el lector de pantalla."""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402


class TextosDeAyuda(unittest.TestCase):
    def test_cada_pestana_tiene_ayuda_y_cita_acciones_que_existen(self):
        if cv.QT is None:
            self.skipTest("sin Qt")
        cv._preparar_entorno()
        from agroft_hidraulica.gui import ayuda, barra
        from agroft_hidraulica.gui.panel import ETAPAS_PANEL

        for etapa, _t, _i in ETAPAS_PANEL:
            self.assertIn(etapa, ayuda.AYUDA, etapa)
            for clave in ayuda.AYUDA[etapa][3]:
                self.assertIn(clave, barra.POR_CLAVE, f"{etapa}: {clave}")
        titulos = {c: a.titulo for c, a in barra.POR_CLAVE.items()}
        texto = ayuda.html("calculo", titulos, barra.ATAJOS)
        self.assertIn("Calcular con EPANET", texto)
        self.assertIn("(F9)", texto)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class Panel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.panel = self.plugin.panel

    def tearDown(self):
        self.plugin.unload()

    def test_la_ayuda_sigue_a_la_pestana(self):
        self.panel.ir_a_pagina("calculo")
        self.panel.btn_ayuda.click()
        v = self.panel._ventana_ayuda
        self.assertFalse(v.isModal())
        self.assertIn("Cálculo", v.windowTitle())
        self.assertIn("Verifique la red", v.texto.toPlainText())
        self.panel.ir_a_pagina("salidas")
        self.assertIn("Salidas", v.windowTitle())

    def test_botones_sin_texto_tienen_nombre(self):
        from qgis.PyQt.QtWidgets import QAbstractButton

        raices = [self.panel, self.plugin.barra.barra]
        sin_nombre = []
        for raiz in raices:
            for b in raiz.findChildren(QAbstractButton):
                if b.text().strip() or b.isHidden() or b.objectName().startswith("qt_"):
                    continue
                if not (b.accessibleName() or b.toolTip()):
                    sin_nombre.append(b.objectName() or f"{type(b).__name__} en "
                                      f"{type(b.parentWidget()).__name__}")
        # los botones internos de Qt (flechas de las pestañas) no son nuestros
        sin_nombre = [n for n in sin_nombre if n not in ("ScrollLeftButton", "ScrollRightButton",
                                                         "QToolButton")]
        self.assertEqual(sin_nombre, [])

    def test_las_pestanas_sin_texto_conservan_su_nombre_accesible(self):
        barra = self.panel.tabs.tabBar()
        if not hasattr(barra, "accessibleTabName"):
            self.skipTest("Qt sin accessibleTabName")
        self.panel.ir_a_pagina("estado")
        self.assertEqual(self.panel.tabs.tabText(4), "")
        self.assertIn("Cálculo", barra.accessibleTabName(4))

    def test_los_botones_de_etapa_tienen_nombre_accesible(self):
        b = self.plugin.barra._desplegables["verificacion"]
        self.assertEqual(b.accessibleName(), "5. Verificación")

    def test_tab_recorre_la_pagina_de_arriba_abajo(self):
        """Caso real: con el portalateral, Tab iba de la capa de referencia (abajo)
        al espaciamiento del portalateral (arriba), porque los grupos se crean en
        otro orden del que se ven."""
        from qgis.PyQt.QtCore import QPoint
        from qgis.PyQt.QtWidgets import QApplication

        from agroft_hidraulica.gui.accesible import enfocables

        p = self.panel
        p.setFloating(True)
        p.resize(520, 900)
        p.show()
        for clave in ("portalateral", "lateral", "tuberia"):
            with self.subTest(herramienta=clave):
                p.mostrar_herramienta(clave)
                for _ in range(3):
                    QApplication.processEvents()
                p.ordenar_tabulacion()
                pagina = p.tabs.currentWidget()
                visibles = set(map(id, enfocables(pagina)))
                cadena, w = [], p.btn_ayuda.nextInFocusChain()
                for _ in range(500):
                    if w is p.btn_log:
                        break
                    if id(w) in visibles:
                        cadena.append(w)
                    w = w.nextInFocusChain()
                self.assertGreater(len(cadena), 5)
                ys = [w.mapTo(pagina, QPoint(0, 0)).y() for w in cadena]
                saltos = [(a, b) for a, b in zip(ys, ys[1:]) if b < a - 8]
                self.assertEqual(saltos, [], "Tab salta hacia arriba")

    def test_navegar_vistas_con_las_flechas(self):
        d = self.panel.presentacion
        d.vistaElegida.disconnect()    # solo el selector: sin aplicar en el proyecto
        vistas = [("diseno", "Diseño"), ("res:a", "Resultados · Presión"),
                  ("turno:b", "Turno 1 · presión")]
        d.poner_vistas(vistas)
        pedidas = []
        d.vistaElegida.connect(pedidas.append)
        d.btn_vista_sig.click()
        d.btn_vista_sig.click()
        d.btn_vista_sig.click()        # da la vuelta
        d.btn_vista_ant.click()
        self.assertEqual(pedidas, ["res:a", "turno:b", "diseno", "turno:b"])
        d.poner_vistas(vistas[:2])     # la elegida ya no está: vuelve a la primera
        self.assertEqual(d.vista(), "diseno")

    def test_ordenar_capas_esta_en_proyecto(self):
        from agroft_hidraulica.gui import barra

        self.assertEqual(barra.ETAPA_DE["ordenar_capas"], "proyecto")
        self.assertEqual(self.Plugin.DESPACHO["ordenar_capas"], "ordenar_capas")

    def test_el_perfil_y_la_revision_no_bloquean(self):
        from qgis.PyQt.QtWidgets import QDialog

        d = self.plugin._ventana_no_modal(QDialog())
        self.assertFalse(d.isModal())
        self.assertTrue(d.isVisible())
        self.assertIn(d, self.plugin._ventanas_sueltas)
        self.plugin._cerrar_ventanas_sueltas()
        self.assertEqual(self.plugin._ventanas_sueltas, [])

    def test_un_doble_sin_show_se_abre_como_antes(self):
        vistos = []

        class Doble:
            def exec(self):
                vistos.append(1)
                return 0

        self.plugin._ventana_no_modal(Doble())
        self.assertEqual(vistos, [1])


if __name__ == "__main__":
    unittest.main()
