"""0.98: borrar la red de una subunidad con un clic en el polígono."""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_optimizacion as top   # noqa: E402
except ImportError:                                               # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_optimizacion as top                               # noqa: E402

from agroft_hidraulica.core import subunidades as su_mod         # noqa: E402
from agroft_hidraulica.core.geometria import Poligono            # noqa: E402
from agroft_hidraulica.core.red import Nodo, Red, TipoNodo, TipoTramo, Tramo  # noqa: E402


def caja(x0, y0, x1, y1):
    return Poligono([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]).contiene


def red_dos():
    """F — M — J; J — S1 — H1 (subunidad a, en x 700..720); J — S2 — H2 (b, en 300..320)."""
    r = Red()
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=118))
    r.add_nodo(Nodo("J", TipoNodo.UNION, 300, 0, 100))
    r.add_nodo(Nodo("H1", TipoNodo.HIDRANTE, 700, 0, 100))
    r.add_nodo(Nodo("H2", TipoNodo.HIDRANTE, 300, 20, 100))
    r.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "J", 300))
    r.add_tramo(Tramo("S1", TipoTramo.SECUNDARIA, "J", "H1", 400))
    r.add_tramo(Tramo("S2", TipoTramo.SECUNDARIA, "J", "H2", 20))
    top.subunidad_en(r, "H1", 700, 0, "a", n_lat=4, n_em=10)
    top.subunidad_en(r, "H2", 300, 20, "b", n_lat=3, n_em=5)
    return r


class RedDePoligono(unittest.TestCase):

    def test_se_va_toda_la_subunidad_y_nada_mas(self):
        r = red_dos()
        res = su_mod.red_de_poligono(r, caja(690, -5, 730, 20))
        self.assertEqual(res.portalaterales, 1)
        self.assertEqual(res.laterales, 4)
        self.assertEqual(res.emisores, 40)
        self.assertAlmostEqual(res.largo_portalateral, 16.0)
        self.assertTrue(all(t.startswith("Ta") for t in res.tramos))
        self.assertEqual(len(res.tramos), 4 + 40)
        # la cabecera, donde llega la secundaria, se queda
        self.assertNotIn("H1", res.nodos)
        self.assertEqual(len(res.nodos), 4 + 40)
        self.assertFalse(any(n.startswith("b") for n in res.nodos))

    def test_fuera_de_toda_subunidad_no_hay_nada(self):
        res = su_mod.red_de_poligono(red_dos(), caja(-50, -50, -10, -10))
        self.assertTrue(res.vacia)
        self.assertEqual(res.nodos, [])

    def test_el_campo_subunidad_manda(self):
        r = red_dos()
        for t in r.tramos.values():
            if t.id.startswith("Tb"):
                t.subunidad = "S07"
        # el polígono no la toca, pero se llama como su campo
        res = su_mod.red_de_poligono(r, caja(-50, -50, -10, -10), "S07")
        self.assertEqual(res.laterales, 3)
        # y con otro nombre, aunque la toque, no es suya
        res = su_mod.red_de_poligono(r, caja(290, 15, 330, 40), "S08")
        self.assertTrue(res.vacia)

    def test_portalateral_por_la_calle_se_va_con_sus_laterales(self):
        """El polígono deja fuera el primer tramo del portalateral (va por la
        calle): como casi todo el largo está dentro, se borra entero."""
        r = red_dos()
        res = su_mod.red_de_poligono(r, caja(706, -5, 730, 20))
        self.assertIn("TaP0", res.tramos)
        self.assertEqual(res.laterales, 4)

    def test_el_hidrante_se_queda_aunque_no_llegue_nada(self):
        r = red_dos()
        del r.tramos["S1"]          # la secundaria aún sin dibujar
        res = su_mod.red_de_poligono(r, caja(690, -5, 730, 20))
        self.assertEqual(res.laterales, 4)
        self.assertNotIn("H1", res.nodos)

    def test_red_sin_fuente(self):
        r = Red()
        r.add_nodo(Nodo("A", TipoNodo.UNION, 0, 0, 100))
        r.add_nodo(Nodo("B", TipoNodo.UNION, 10, 0, 100))
        r.add_nodo(Nodo("C", TipoNodo.EMISOR, 10, 5, 100))
        r.add_tramo(Tramo("P", TipoTramo.PORTALATERAL, "A", "B", 10))
        r.add_tramo(Tramo("L", TipoTramo.LATERAL, "B", "C", 5))
        res = su_mod.red_de_poligono(r, caja(-1, -1, 20, 20))
        self.assertEqual(sorted(res.tramos), ["L", "P"])
        self.assertEqual(sorted(res.nodos), ["A", "B", "C"])


if __name__ == "__main__":
    unittest.main()
