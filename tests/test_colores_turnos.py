"""0.102: colores sólidos y vivos para los turnos, los mismos en todas partes."""

from __future__ import annotations

import colorsys
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dobles_qgis import instalar, instalar_pyqt                       # noqa: E402

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import presentacion as pres               # noqa: E402
from agroft_hidraulica.gis import turnos as tg                         # noqa: E402


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


class Colores(unittest.TestCase):

    def test_una_sola_paleta(self):
        self.assertIs(tg.COLORES_TURNO, pres.COLORES_TURNO)

    def test_vivos_y_distintos(self):
        self.assertEqual(len(set(pres.COLORES_TURNO)), len(pres.COLORES_TURNO))
        for c in pres.COLORES_TURNO:
            _h, l, s = colorsys.rgb_to_hls(*rgb(c))
            with self.subTest(color=c):
                self.assertGreater(s, 0.4, "apagado")
                self.assertLess(l, 0.8, "pálido")
        self.assertNotIn(pres.GRIS_MATRIZ, pres.COLORES_TURNO)

    def test_borde_mas_oscuro_y_relleno_solido(self):
        self.assertEqual(tg._oscuro("#e6194b"), "138,15,45,255")
        self.assertTrue(tg._con_alfa("#e6194b", 255).endswith(",255"))


if __name__ == "__main__":
    unittest.main()
