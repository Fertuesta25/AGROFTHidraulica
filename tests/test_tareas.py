"""Lanzar un trabajo: en segundo plano si hay gestor, en el acto si no.

    python3 tests/test_tareas.py
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from gis import tareas  # noqa: E402


class TestSinGestor(unittest.TestCase):
    """Sin QGIS no hay gestor de tareas: se trabaja en el acto."""

    def test_no_hay_gestor_fuera_de_qgis(self):
        self.assertFalse(tareas.hay_gestor())

    def test_entrega_el_resultado(self):
        vistos = []
        devuelta = tareas.lanzar("x", lambda: 42, lambda r, e: vistos.append((r, e)))
        self.assertIsNone(devuelta)
        self.assertEqual(vistos, [(42, None)])

    def test_entrega_el_error_en_vez_de_lanzarlo(self):
        vistos = []

        def roto():
            raise ValueError("mal")

        tareas.lanzar("x", roto, lambda r, e: vistos.append((r, e)))
        self.assertIsNone(vistos[0][0])
        self.assertIsInstance(vistos[0][1], ValueError)

    def test_sincrono_obliga_a_hacerlo_en_el_acto(self):
        vistos = []
        tareas.lanzar("x", lambda: 1, lambda r, e: vistos.append(r), sincrono=True)
        self.assertEqual(vistos, [1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
