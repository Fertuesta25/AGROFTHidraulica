"""Dónde va el hidrante del portalateral: al inicio, al final o al centro del trazo.

    python3 tests/test_hidrante_portalateral.py

Con los mismos dobles de capa que `test_generadores`: se comprueba sobre lo que
de verdad se escribe (nodos, tramos, quién cuelga de quién).
"""

from __future__ import annotations

import os
import sys
import unittest
from dataclasses import replace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dobles_qgis as D                                         # noqa: E402

D.instalar()
D.instalar_pyqt()

import test_generadores as tg                                   # noqa: E402

from agroft_hidraulica.core import geometria as geo            # noqa: E402
from agroft_hidraulica.gui import generadores as gen            # noqa: E402

TRAZO = [(0.0, 50.0), (100.0, 50.0)]


def generar(hidrante, trazo=TRAZO, **kw):
    cfg = replace(tg._cfg(sector=tg.CUADRADO, **kw), hidrante=hidrante)
    return tg._generar(cfg, trazo)


def hidrantes(nodos):
    return [f for f in nodos.features if f["tipo"] == "hidrante"]


def portalaterales(tramos):
    return [f for f in tramos.features if f["tipo"] == "portalateral"]


def punto(f):
    p = f.geometry().asPoint()
    return (p.x(), p.y())


class TestHidrante(unittest.TestCase):

    def test_al_inicio_como_siempre(self):
        nodos, tramos, _res = generar("inicio")
        (h,) = hidrantes(nodos)
        self.assertEqual(punto(h), (0.0, 50.0))
        self.assertEqual(portalaterales(tramos)[0]["nodo_ini"], h["id"])

    def test_al_final(self):
        nodos, tramos, res = generar("final")
        (h,) = hidrantes(nodos)
        self.assertEqual(punto(h), (100.0, 50.0))
        cabecera = [t for t in portalaterales(tramos) if t["nodo_ini"] == h["id"]]
        self.assertEqual(len(cabecera), 1)
        # los mismos emisores que con el hidrante al inicio
        inicio = generar("inicio")[0]
        self.assertEqual(len(tg._emisores(nodos)), len(tg._emisores(inicio)))
        self.assertIn("al final", res.mensajes[0])

    def test_al_final_conserva_el_lado(self):
        """«Solo a la izquierda» se mide en el sentido en que se dibujó."""
        izq_inicio = tg._puntos(tg._emisores(generar("inicio", lados="izq")[0]))
        izq_final = tg._puntos(tg._emisores(generar("final", lados="izq")[0]))
        self.assertTrue(all(y > 50 for _x, y in izq_inicio))
        self.assertTrue(all(y > 50 for _x, y in izq_final))

    def test_al_centro_dos_ramas_del_mismo_hidrante(self):
        nodos, tramos, res = generar("centro")
        (h,) = hidrantes(nodos)
        self.assertAlmostEqual(punto(h)[0], 50.0)
        salen = [t for t in portalaterales(tramos) if t["nodo_ini"] == h["id"]]
        self.assertEqual(len(salen), 2, "del hidrante tienen que salir dos ramas")
        self.assertEqual(len(res.informes), 2)
        self.assertIn("dos ramas", " ".join(res.mensajes))
        inicio = generar("inicio")[0]
        self.assertEqual(len(tg._emisores(nodos)), len(tg._emisores(inicio)))
        # las salidas siguen en la misma rejilla (líneas cada 10 m desde 5 m)
        xs = sorted(punto(f)[0] for f in nodos.features if f["tipo"] == "union")
        self.assertTrue(all(abs((x - 5.0) % 10.0) < 1e-6 or abs((x - 5.0) % 10.0 - 10) < 1e-6
                            for x in xs), xs)

    def test_al_centro_lleva_la_mitad_del_caudal_por_rama(self):
        _n, tramos, _res = generar("centro")
        _n2, tramos_inicio, _r2 = generar("inicio")
        q = lambda t: float(str(t["etiqueta"]).split()[0])  # noqa: E731
        max_centro = max(q(t) for t in portalaterales(tramos))
        max_inicio = max(q(t) for t in portalaterales(tramos_inicio))
        self.assertAlmostEqual(max_centro, max_inicio / 2.0, delta=0.05 * max_inicio)

    def test_al_centro_en_un_trazo_corto_va_al_inicio(self):
        nodos, _t, res = generar("centro", trazo=[(0.0, 50.0), (15.0, 50.0)])
        (h,) = hidrantes(nodos)
        self.assertEqual(punto(h), (0.0, 50.0))
        self.assertIn("muy corto", res.mensajes[0])

    def test_punto_del_hidrante(self):
        cfg = tg._cfg()
        self.assertEqual(gen.punto_del_hidrante(TRAZO, replace(cfg, hidrante="final")),
                         (100.0, 50.0))
        self.assertEqual(gen.punto_del_hidrante(TRAZO, replace(cfg, hidrante="centro")),
                         (50.0, 50.0))
        # corta en el múltiplo de la separación más cercano a la mitad
        self.assertAlmostEqual(gen.corte_al_centro([(0, 0), (73, 0)], cfg), 40.0)

    def test_partir_en(self):
        antes, despues = geo.partir_en([(0, 0), (10, 0), (10, 10)], 15.0)
        self.assertEqual(antes[-1], despues[0])
        self.assertEqual(despues[0], (10.0, 5.0))
        self.assertAlmostEqual(geo.longitud(antes) + geo.longitud(despues), 20.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
