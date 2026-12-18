# -*- coding: utf-8 -*-
"""Del diseño agronómico al dibujo, aunque falte la ETo; y la subunidad que
cambia de fid al guardar la capa (0.138.0)."""
from __future__ import annotations

import os
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import agronomia as ag                 # noqa: E402
from agroft_hidraulica.tests import test_ciclo_vida as cv          # noqa: E402


def _datos(**k):
    base = dict(marco_plantas=9.0, marco_filas=7.8, q_emisor=8.0, emisor="Gotero NC 8 L/h",
                n_emisores=10, laterales_por_fila=2, entre_laterales=1.0)
    base.update(k)
    return replace(ag.DatosAgronomicos(), **base)


class TestGeometriaDeDibujo(unittest.TestCase):

    def test_sin_eto_tambien_sale(self):
        d = _datos(eto=0.0)
        self.assertFalse(ag.calcular(d).ok, "sin ETo el cálculo del agua no sale")
        g = ag.geometria_de_dibujo(d)
        self.assertEqual(g["separacion_laterales"], 7.8)
        self.assertEqual(g["laterales_por_linea"], 2)
        self.assertEqual(g["entre_laterales"], 1.0)
        self.assertEqual(g["q_emisor"], 8.0)
        self.assertAlmostEqual(g["separacion_emisores"], 1.8)

    def test_coincide_con_el_calculo_completo(self):
        for d in (_datos(), _datos(laterales_por_fila=1, n_emisores=6),
                  _datos(separacion_emisores=0.5), _datos(n_emisores=7)):
            with self.subTest(d=(d.laterales_por_fila, d.n_emisores, d.separacion_emisores)):
                r = ag.calcular(replace(d, eto=5.0))
                self.assertTrue(r.ok)
                self.assertEqual(ag.geometria_de_dibujo(d), ag.parametros_de_dibujo(r))

    def test_aspersion(self):
        d = replace(ag.DatosAgronomicos(), sistema=ag.Sistema.ASPERSION, marco_aspersores=12.0,
                    marco_lateral=18.0, q_aspersor=1500.0)
        g = ag.geometria_de_dibujo(d)
        self.assertEqual((g["separacion_emisores"], g["separacion_laterales"]), (12.0, 18.0))


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6")
class TestTraerAlPanel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def _plugin(self):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        return plugin

    def test_el_boton_lleva_marco_laterales_y_emisor(self):
        plugin = self._plugin()
        try:
            pn = plugin.panel
            nombre = next(pn.cmb_emisor.itemData(i).nombre for i in range(pn.cmb_emisor.count())
                          if getattr(pn.cmb_emisor.itemData(i), "nombre", "") != pn.cmb_emisor.currentData().nombre)
            plugin._datos_agronomia = _datos(emisor=nombre)
            plugin.res_agronomia = None
            pn.traerAgronomia.emit()
            self.assertAlmostEqual(pn.spn_sep_lateral.value(), 7.8)
            self.assertEqual(pn.spn_lat_por_linea.value(), 2)
            self.assertAlmostEqual(pn.spn_entre_laterales.value(), 1.0)
            self.assertAlmostEqual(pn.spn_sep_emisor.value(), 1.8)
            self.assertEqual(pn.cmb_emisor.currentData().nombre, nombre)
        finally:
            plugin.unload()

    def test_sin_diseno_agronomico_avisa(self):
        plugin = self._plugin()
        try:
            plugin._datos_agronomia = None
            antes = plugin.panel.spn_sep_lateral.value()
            plugin.panel.traerAgronomia.emit()
            self.assertEqual(plugin.panel.spn_sep_lateral.value(), antes)
        finally:
            plugin.unload()

    def test_la_subunidad_se_reconoce_por_su_nombre_si_cambia_el_fid(self):
        plugin = self._plugin()
        try:
            pn = plugin.panel
            pn.recargar_sectores([(-21, "S1"), (-22, "S2")])
            pn.cmb_sector.setCurrentIndex(pn.cmb_sector.findText("S2"))
            pn.recargar_sectores([(1, "S1"), (2, "S2")])      # ya guardadas
            self.assertEqual(pn.sector_elegido(), 2)
            self.assertEqual(pn.cmb_sector.currentText(), "S2")
        finally:
            plugin.unload()


if __name__ == "__main__":
    unittest.main()
