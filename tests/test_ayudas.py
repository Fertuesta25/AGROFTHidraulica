# -*- coding: utf-8 -*-
"""Ayudas emergentes de los controles (0.116.0)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

try:
    from agroft_hidraulica.gui import ayudas
except Exception:  # noqa: BLE001  sin QGIS ni sus dobles
    ayudas = None


@unittest.skipIf(ayudas is None, "sin la interfaz")
class TestAyudas(unittest.TestCase):

    def test_las_ayudas_dicen_algo(self):
        for texto, ayuda in ayudas.AYUDAS.items():
            self.assertGreater(len(ayuda), 20, texto)
            self.assertNotEqual(texto, ayuda)

    def test_las_de_la_barra(self):
        barra = ayudas._de_la_barra()
        if not barra:
            self.skipTest("sin QGIS no se puede cargar la barra")
        self.assertIn("Verificar red", barra)


if __name__ == "__main__":
    unittest.main()
