"""0.99: tuberías que van juntas por la misma zanja no son conexiones que faltan."""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import revision as rev                 # noqa: E402
from agroft_hidraulica.core import zanja as z                       # noqa: E402
from agroft_hidraulica.core.red import Nodo, Red, TipoNodo, TipoTramo, Tramo  # noqa: E402


class FaltaConexion(unittest.TestCase):

    def test_casos(self):
        casos = [
            # (debajo, tipo del nodo, tramos del nodo, rumbo debajo, esperado)
            ("matriz", "union", [], 0.0, True),                                  # suelto
            ("matriz", "hidrante", [("portalateral", "ini", 90.0)], 0.0, True),
            ("matriz", "union", [("portalateral", "ini", 90.0)], 0.0, True),     # cabecera
            ("matriz", "union", [("matriz", "fin", 90.0)], 0.0, True),           # llega de través
            ("matriz", "emisor", [("lateral", "fin", 90.0)], 0.0, False),        # fin de lateral
            ("matriz", "union", [("portalateral", "fin", 0.0), ("lateral", "ini", 90.0),
                                 ("portalateral", "ini", 0.0)], 0.0, False),     # paso del porta
            ("matriz", "union", [("matriz", "fin", 2.0), ("matriz", "ini", 178.0)], 0.0,
             False),                                                             # otra matriz al lado
            ("portalateral", "union", [("lateral", "ini", 90.0)], 0.0, True),    # arranque de lateral
            ("portalateral", "union", [("lateral", "fin", 90.0)], 0.0, False),
            ("lateral", "union", [("lateral", "ini", 90.0)], 0.0, False),
        ]
        for abajo, tipo, tramos, rumbo, esperado in casos:
            with self.subTest(abajo=abajo, tipo=tipo, tramos=tramos):
                self.assertEqual(z.falta_conexion(abajo, tipo, tramos, rumbo), esperado)

    def test_rumbo(self):
        self.assertAlmostEqual(z.rumbo((0, 0), (1, 1)), 45.0)
        self.assertAlmostEqual(z.rumbo((0, 0), (-1, 0)), 0.0)
        self.assertIsNone(z.rumbo((1, 1), (1, 1)))


class NodosPisados(unittest.TestCase):

    def red(self):
        r = Red()
        r.add_nodo(Nodo("P01", TipoNodo.HIDRANTE, 0, 0, 100))
        r.add_nodo(Nodo("P1", TipoNodo.UNION, 10, 0, 100))
        r.add_nodo(Nodo("E1", TipoNodo.EMISOR, 10, 60, 100))
        r.add_nodo(Nodo("Q61", TipoNodo.UNION, 10, -60, 100))
        r.add_nodo(Nodo("E61", TipoNodo.EMISOR, 10, 0, 100))
        r.add_tramo(Tramo("M1", TipoTramo.PORTALATERAL, "P01", "P1", 10))
        r.add_tramo(Tramo("L1", TipoTramo.LATERAL, "P1", "E1", 60))
        r.add_tramo(Tramo("L61", TipoTramo.LATERAL, "Q61", "E61", 60))
        return r

    def posiciones(self, r):
        return {n.id: (n.x, n.y) for n in r.nodos.values()}

    def test_fin_de_lateral_vecino_no_es_nodo_pisado(self):
        r = self.red()
        probs = rev._geometria(r, self.posiciones(r), 0.05)
        self.assertEqual(probs, [])

    def test_un_nodo_suelto_encima_si(self):
        r = self.red()
        r.add_nodo(Nodo("X", TipoNodo.UNION, 10, 0, 100))
        probs = rev._geometria(r, self.posiciones(r), 0.05)
        self.assertEqual(len(probs), 1)
        self.assertIn("X", probs[0].nodos)

    def test_lateral_sin_enganchar_al_portalateral_si(self):
        r = self.red()
        r.add_nodo(Nodo("Z", TipoNodo.UNION, 10.0, 0.01, 100))
        r.add_nodo(Nodo("EZ", TipoNodo.EMISOR, 10, 30, 100))
        r.add_tramo(Tramo("LZ", TipoTramo.LATERAL, "Z", "EZ", 30))
        probs = rev._geometria(r, self.posiciones(r), 0.05)
        self.assertEqual(len(probs), 1)
        self.assertIn("Z", probs[0].nodos)
        self.assertIn("P1", probs[0].nodos)


if __name__ == "__main__":
    unittest.main()
