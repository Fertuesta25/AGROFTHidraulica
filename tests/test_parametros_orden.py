"""«Parámetros del proyecto» y el panel Diseño, reorganizados (0.81.0).

    python3 tests/test_parametros_orden.py
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

try:
    from agroft_hidraulica.tests.test_panel_diseno import Base   # noqa: E402
except ImportError:                                             # pragma: no cover
    from test_panel_diseno import Base                          # noqa: E402


def _dentro(w, raiz) -> bool:
    while w is not None:
        if w is raiz:
            return True
        w = w.parentWidget()
    return False


class TestSecciones(Base):

    def seccion_de(self, w):
        from agroft_hidraulica.gui.dialogo_parametros import SECCIONES

        for titulo, grupos in SECCIONES:
            if any(_dentro(w, getattr(self.panel, g)) for g in grupos):
                return titulo
        return None

    def test_cada_control_en_su_seccion(self):
        p = self.panel
        esperado = {
            "Modelo hidráulico": (p.cmb_modo, p.cmb_demanda, p.spn_p_servicio, p.cmb_metodo,
                                  p.chk_locales, p.spn_locales),
            "Criterios de diseño": (p.spn_vmax, p.spn_v_lavado, p.spn_tol_q, p.spn_reparto,
                                    p.spn_margen_pc, p.chk_reajustar_consignas),
            "Bombeo y ADT": (p.spn_nivel_dinamico, p.spn_ef_bomba, p.spn_margen),
            "Ariete y ventosas": (p.cmb_proteccion_ariete, p.spn_p_min_transitorio,
                                           p.spn_ven_tolerancia),
            "Costos y energía": (p.spn_tarifa, p.spn_horas_dia),
        }
        for titulo, controles in esperado.items():
            for w in controles:
                with self.subTest(control=w.objectName() or type(w).__name__, titulo=titulo):
                    self.assertEqual(self.seccion_de(w), titulo)

    def test_lo_que_se_guarda_sigue_en_el_dialogo(self):
        """Mover los controles de grupo no cambia lo que se guarda en el proyecto."""
        claves = self.panel.dialogo_parametros.claves()
        for c in ("v_max", "margen_autocompensante", "reajustar_consignas", "proteccion_ariete",
                  "adt_margen"):
            with self.subTest(clave=c):
                self.assertIn(c, claves)

    def test_cada_seccion_explica_y_se_desplaza(self):
        from qgis.PyQt.QtWidgets import QScrollArea

        from agroft_hidraulica.gui.dialogo_parametros import EXPLICACIONES, SECCIONES

        d = self.panel.dialogo_parametros
        self.assertEqual(d.lista.count(), len(SECCIONES))
        for i, (titulo, _g) in enumerate(SECCIONES):
            with self.subTest(titulo=titulo):
                self.assertIn(titulo, EXPLICACIONES)
                self.assertIsInstance(d.paginas.widget(i), QScrollArea)

    def test_abrir_por_titulo(self):
        d = self.panel.dialogo_parametros
        d.exec = lambda: 0
        d.abrir("Ariete y ventosas")
        self.assertEqual(d.lista.item(d.lista.currentRow()).text(),
                         "Ariete y ventosas")
        d.abrir("no existe")
        self.assertEqual(d.lista.currentRow(), 0)


class TestPanelDiseno(Base):

    def test_lateral_y_portalateral_separan_la_tuberia(self):
        p = self.panel
        self.assertTrue(_dentro(p.cmb_mat_lateral, p.g_tub_lateral))
        self.assertTrue(_dentro(p.cmb_diam_lateral, p.g_tub_lateral))
        self.assertTrue(_dentro(p.cmb_emisor, p.g_lateral))
        self.assertTrue(_dentro(p.cmb_mat_porta, p.g_tub_porta))
        self.assertTrue(_dentro(p.spn_dh_adm, p.g_tub_porta))
        self.assertTrue(_dentro(p.spn_sep_lateral, p.g_portalateral))
        p.mostrar_herramienta("portalateral")
        self.assertTrue(p.g_tub_lateral.isHidden(), "plegada con el portalateral")
        self.assertFalse(p.g_tub_porta.isHidden())
        p.mostrar_herramienta("lateral")
        self.assertFalse(p.g_tub_lateral.isHidden())
        # el emisor solo enseña el emisor
        p.mostrar_herramienta("emisor")
        self.assertTrue(p.g_tub_lateral.isHidden())

    def test_config_igual_que_antes(self):
        cl = self.panel.config_lateral()
        cp = self.panel.config_portalateral()
        self.assertEqual(cl.material, self.panel.cmb_mat_lateral.currentText())
        self.assertEqual(cp.material, self.panel.cmb_mat_porta.currentText())


if __name__ == "__main__":
    unittest.main(verbosity=2)
