"""0.106: la bomba de la red recupera del catálogo su NPSH requerido y su rendimiento."""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import bomba as bm                       # noqa: E402
from agroft_hidraulica.core import bombas_hidrostal as hid           # noqa: E402

NOMBRE = "Hidrostal 40-125 Ø125 3460 rpm"


def de_catalogo():
    return [c for c in hid.curvas() if c.nombre == NOMBRE][0]


def como_en_la_capa(curva):
    """Lo que guarda la capa: la H-Q en texto y el nombre en «etiqueta»."""
    return bm.CurvaBomba.desde_texto(curva.a_texto(), nombre=curva.nombre)


class Completar(unittest.TestCase):

    def test_la_capa_pierde_el_npsh(self):
        capa = como_en_la_capa(de_catalogo())
        self.assertEqual(capa.npshr, [])
        self.assertEqual(capa.rendimientos, [])

    def test_lo_recupera_del_catalogo(self):
        cat = de_catalogo()
        c = bm.completar_desde_catalogo(como_en_la_capa(cat), hid.curvas())
        self.assertEqual(c.npshr, cat.npshr)
        self.assertEqual(c.rendimientos, cat.rendimientos)
        self.assertEqual((c.rpm, c.marca), (3460.0, "Hidrostal"))
        self.assertGreater(c.npsh_requerido(0.0105), 2.5)

    def test_si_cambio_la_curva_no_se_completa(self):
        cat = de_catalogo()
        otra = bm.CurvaBomba(puntos=[(q, h * 1.2) for q, h in cat.puntos], nombre=NOMBRE)
        self.assertEqual(bm.completar_desde_catalogo(otra, hid.curvas()).npshr, [])

    def test_sin_nombre_o_completa_no_se_toca(self):
        cat = de_catalogo()
        self.assertIs(bm.completar_desde_catalogo(cat, hid.curvas()), cat)
        sin = bm.CurvaBomba(puntos=list(cat.puntos))
        self.assertIs(bm.completar_desde_catalogo(sin, hid.curvas()), sin)
        self.assertIsNone(bm.completar_desde_catalogo(None, hid.curvas()))

    def test_lo_que_trae_se_respeta(self):
        cat = de_catalogo()
        capa = como_en_la_capa(cat)
        capa.npshr = [(0.005, 9.9), (0.01, 9.9)]
        c = bm.completar_desde_catalogo(capa, hid.curvas())
        self.assertEqual(c.npshr, [(0.005, 9.9), (0.01, 9.9)])
        self.assertEqual(c.rendimientos, cat.rendimientos)


if __name__ == "__main__":
    unittest.main()
