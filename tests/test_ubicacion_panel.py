# -*- coding: utf-8 -*-
"""El panel recuerda dónde estaba y se abre al tomar una herramienta de dibujo (0.141.0)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.tests import test_ciclo_vida as cv          # noqa: E402


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6")
class TestUbicacionPanel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def _plugin(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.capa_nodos = Capa(CAMPOS_NODOS, "red_nodos")
        plugin.capa_tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
        return plugin

    def test_tiene_nombre_para_que_qgis_lo_reconozca(self):
        plugin = self._plugin()
        try:
            self.assertEqual(plugin.panel.objectName(), "AgroftRiegoPanel")
        finally:
            plugin.unload()

    def test_dibujar_abre_el_panel(self):
        plugin = self._plugin()
        try:
            self.assertTrue(plugin.panel.isHidden())
            plugin.despachar("portalateral")
            self.assertFalse(plugin.panel.isHidden(), "al dibujar se abre el panel")
            plugin.alternar_panel(False)
            plugin.despachar("tuberia")
            self.assertFalse(plugin.panel.isHidden())
        finally:
            plugin.unload()

    def test_el_boton_trae_al_frente_un_panel_detras_de_otra_pestana(self):
        from agroft_hidraulica.tests.test_ciclo_vida import QtWidgets

        plugin = self._plugin()
        try:
            ventana = plugin.iface.mainWindow()
            otro = QtWidgets.QDockWidget("Otro panel", ventana)
            otro.setObjectName("OtroPanel")
            ventana.addDockWidget(ventana.dockWidgetArea(plugin.panel), otro)
            plugin.alternar_panel(True)
            ventana.tabifyDockWidget(plugin.panel, otro)
            ventana.show()
            otro.show()
            otro.raise_()
            self.app.processEvents()
            self.assertFalse(plugin._panel_al_frente(), "queda detrás de la otra pestaña")
            plugin.despachar("panel")
            self.app.processEvents()
            self.assertTrue(plugin._panel_al_frente(), "el botón lo trae al frente")
            self.assertFalse(plugin.panel.isHidden())
            plugin.despachar("panel")              # ya al frente: el botón lo cierra
            self.assertTrue(plugin.panel.isHidden())
            otro.deleteLater()
        finally:
            plugin.unload()

    def test_una_accion_sin_panel_no_lo_abre(self):
        plugin = self._plugin()
        try:
            plugin.despachar("enganche")
            self.assertTrue(plugin.panel.isHidden())
        finally:
            plugin.unload()

    def test_guarda_y_lee_el_lado(self):
        from agroft_hidraulica.gui import ubicacion_panel as up

        plugin = self._plugin()
        try:
            plugin.alternar_panel(True)
            up.guardar(plugin.iface.mainWindow(), plugin.panel)
            area, _pestanas, flotante, _geo = up.leer()
            self.assertFalse(flotante)
            self.assertEqual(up._area_numero(area),
                             up._area_numero(plugin.iface.mainWindow().dockWidgetArea(plugin.panel)))
        finally:
            plugin.unload()


if __name__ == "__main__":
    unittest.main()
