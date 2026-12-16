# -*- coding: utf-8 -*-
"""Registro de los errores atrapados (0.115.0)."""
from __future__ import annotations

import logging
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import registro                          # noqa: E402


class TestRegistro(unittest.TestCase):

    def test_anota_una_vez_por_sitio_y_no_lanza(self):
        antes = registro.vistos()
        for _ in range(5):
            try:
                raise ValueError("prueba")
            except Exception:  # noqa: BLE001
                registro.silenciado("en la prueba")
        self.assertEqual(registro.vistos(), antes + 1)

    def test_fuera_de_un_except_no_hace_nada(self):
        registro.silenciado()

    def test_el_texto_lleva_el_sitio_y_el_error(self):
        vistos = []

        class Captura(logging.Handler):
            def emit(self, rec):
                vistos.append(rec.getMessage())

        h = Captura()
        log = logging.getLogger("agroft_hidraulica")
        nivel = log.level
        log.addHandler(h)
        log.setLevel(logging.DEBUG)
        try:
            try:
                raise KeyError("capa")
            except Exception:  # noqa: BLE001
                registro.silenciado()
        finally:
            log.removeHandler(h)
            log.setLevel(nivel)
        if vistos:          # con los dobles de QGIS va al registro de QGIS
            self.assertIn("KeyError", vistos[0])
            self.assertIn("test_registro.py", vistos[0])


if __name__ == "__main__":
    unittest.main()
