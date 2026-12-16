"""Radio de mojado: el círculo de cada aspersor, por el nombre del modelo.

    python3 tests/test_radio_mojado.py
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core.catalogo import Emisor, catalogo_emisores_por_defecto  # noqa: E402
from agroft_hidraulica.gis import radio_mojado as rm                      # noqa: E402

VYR = Emisor(nombre="VYR-802 AG boquilla 4 mm", tipo="aspersor", k=180.0, x=0.49,
             q_nom_lh=1030, p_nom_mca=30.6, p_min_mca=15.3, p_max_mca=40.8, radio_m=12.0)
GOTERO = Emisor(nombre="Gotero 2 L/h", tipo="gotero", k=0.6, x=0.5, q_nom_lh=2.0,
                p_nom_mca=10.0, p_min_mca=5, p_max_mca=20)


class TestRadios(unittest.TestCase):

    def test_solo_los_que_mojan_un_circulo(self):
        r = rm.radios_del_catalogo([VYR, GOTERO])
        self.assertEqual(r, {"VYR-802 AG boquilla 4 mm": 12.0})
        # el catálogo de fábrica trae aspersores y microaspersores con radio
        r = rm.radios_del_catalogo(catalogo_emisores_por_defecto().emisores)
        self.assertTrue(r)
        self.assertTrue(all(v > 0 for v in r.values()))

    def test_expresion(self):
        r = {"VYR-802 AG boquilla 4 mm": 12.0, "Rain Bird 5'": 9.5}
        e = rm.expresion_radio(r)
        self.assertTrue(e.startswith("CASE WHEN "))      # QGIS no tiene «CASE x WHEN»
        self.assertIn('WHEN trim("emisor") = \'VYR-802 AG boquilla 4 mm\' THEN 12', e)
        self.assertIn("= 'Rain Bird 5''' THEN 9.5", e)     # comilla escapada
        self.assertTrue(e.endswith("ELSE 0 END"))
        g = rm.expresion_geometria(r)
        self.assertIn("buffer($geometry,", g)
        self.assertIn("NULL", g)
        self.assertEqual(rm.expresion_radio({}), "0")
        self.assertEqual(rm.filtro(), "\"tipo\" = 'emisor'")

    def test_contar(self):
        r = {"A": 12.0}
        self.assertEqual(rm.contar(["A", "A ", "B", "", None], r), (2, 3, ["B"]))


class TestEnQgis(unittest.TestCase):
    """La expresión tiene que ser válida para QGIS y dar el círculo del radio."""

    def setUp(self):
        try:
            from qgis.core import QgsExpression, QgsExpressionContext  # noqa: F401
            # otras pruebas cargan un qgis de mentira, sin motor de expresiones
            if not hasattr(QgsExpressionContext(), "setFeature"):
                raise ImportError
        except (ImportError, TypeError):
            self.skipTest("sin QGIS")

    def test_circulo(self):
        from qgis.core import (QgsExpression, QgsExpressionContext, QgsFeature, QgsFields,
                               QgsGeometry, QgsPointXY)
        from agroft_hidraulica.compat import crear_campo

        campos = QgsFields()
        campos.append(crear_campo("emisor", "str"))
        f = QgsFeature(campos)
        f.setAttribute("emisor", "VYR-802 AG boquilla 4 mm")
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0, 0)))
        ctx = QgsExpressionContext()
        ctx.setFeature(f)
        ex = QgsExpression(rm.expresion_geometria({"VYR-802 AG boquilla 4 mm": 12.0}))
        self.assertFalse(ex.hasParserError(), ex.parserErrorString())
        g = ex.evaluate(ctx)
        self.assertAlmostEqual(g.area(), 3.14159 * 144, delta=3.0)
        f.setAttribute("emisor", "Gotero")
        ctx.setFeature(f)
        self.assertIsNone(ex.evaluate(ctx))


if __name__ == "__main__":
    unittest.main()
