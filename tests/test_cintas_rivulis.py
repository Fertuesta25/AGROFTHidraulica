"""0.96: las cintas Rivulis T-Tape y Ro-Drip, de sus fichas."""

from __future__ import annotations

import json
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import cintas_rivulis as cr                       # noqa: E402
from agroft_hidraulica.core import metrado                                     # noqa: E402
from agroft_hidraulica.core.catalogo import (                                  # noqa: E402
    BAR_A_MCA, FABRICA, CatalogoEmisores, CatalogoTuberias, catalogo_emisores_por_defecto,
    catalogo_por_defecto)


class Fichas(unittest.TestCase):

    def test_todas_las_filas(self):
        """265 filas: las 231 de la T-Tape (sin las mangueras de cabecera) y las 34
        de la Ro-Drip con sus rollos cortos."""
        marcas = [p[0] for p in cr.PRODUCTOS]
        self.assertEqual(marcas.count("T-Tape"), 231)
        self.assertEqual(marcas.count("Ro-Drip"), 34)

    def test_el_codigo_dice_lo_mismo_que_las_columnas(self):
        """508-20-500: 16 mm, 8 mil, 20 cm y 500 L/h por 100 m."""
        for marca, codigo, d, mil, _mm, cm, q, _l, _r in cr.PRODUCTOS:
            with self.subTest(codigo=codigo):
                s, sep, q100 = codigo.split("-")
                self.assertEqual(int(s[-2:]), mil)
                self.assertEqual({"5": 16, "7": 22, "9": 29, "11": 35}[s[:-2]], d)
                self.assertAlmostEqual(float(sep), cm)
                self.assertAlmostEqual(q * 100 / (cm / 100), float(q100), delta=0.06 * float(q100))

    def test_ajuste_reproduce_la_tabla(self):
        for marca, tabla in cr.CAUDAL_SEGUN_PRESION.items():
            for q, valores in tabla.items():
                k, x = cr.ajuste_kx(valores)
                for p, esperado in zip(cr.PRESIONES_TABLA_BAR, valores):
                    with self.subTest(marca=marca, q=q, p=p):
                        self.assertAlmostEqual(k * (p * BAR_A_MCA) ** x, esperado, delta=0.02 * esperado)
                self.assertTrue(0.4 < x < 0.7)

    def test_caudal_que_la_tabla_no_trae(self):
        k, x = cr.kx_de("T-Tape", 4.0)          # fuera de la tabla: el de 2 L/h
        self.assertAlmostEqual(x, cr.ajuste_kx(cr.CAUDAL_SEGUN_PRESION["T-Tape"][2.0])[1])
        self.assertAlmostEqual(k * (0.55 * BAR_A_MCA) ** x, 4.0)
        _k, x = cr.kx_de("T-Tape", 1.5)          # entre 1.25 y 2.00
        x1 = cr.ajuste_kx(cr.CAUDAL_SEGUN_PRESION["T-Tape"][1.25])[1]
        x2 = cr.ajuste_kx(cr.CAUDAL_SEGUN_PRESION["T-Tape"][2.0])[1]
        self.assertAlmostEqual(x, x1 + (x2 - x1) * (0.25 / 0.75))


class EnElCatalogo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.emis = catalogo_emisores_por_defecto()
        cls.tubs = catalogo_por_defecto()

    def test_gotero_de_una_serie(self):
        e = self.emis.buscar("Rivulis T-Tape 508 (16 mm) 0.75 L/h")
        self.assertIsNotNone(e)
        self.assertEqual(e.tipo, "gotero")
        self.assertFalse(e.autocompensante)
        self.assertAlmostEqual(e.caudal_lh(0.55 * BAR_A_MCA), 0.75, delta=0.01)
        self.assertAlmostEqual(e.caudal_lh(1.0 * BAR_A_MCA), 1.00, delta=0.02)
        self.assertAlmostEqual(e.p_max_mca, 1.24 * BAR_A_MCA, places=1)
        self.assertAlmostEqual(e.p_min_mca, 0.30 * BAR_A_MCA, places=1)
        self.assertEqual(e.separaciones_m, (0.1, 0.15, 0.2, 0.25, 0.3, 0.4))

    def test_ro_drip(self):
        e = self.emis.buscar("Rivulis Ro-Drip 508 (16 mm) 1 L/h")
        self.assertEqual(e.separaciones_m, (0.2, 0.4))
        self.assertAlmostEqual(e.p_max_mca, 1.05 * BAR_A_MCA, places=1)

    def test_cuantos(self):
        cintas = [e for e in self.emis.emisores
                  if e.nombre.startswith(("Rivulis T-Tape", "Rivulis Ro-Drip"))]
        self.assertEqual(len(cintas), 125)
        self.assertTrue(all(e.p_max_mca > e.p_nom_mca * 0.99 for e in cintas))

    def test_cinta_como_lateral(self):
        t = [x for x in self.tubs.por_material("Rivulis T-Tape")
             if x.nominal == "16 mm" and x.clase == "8 mil"][0]
        self.assertEqual(t.di_mm, 16.0)
        self.assertAlmostEqual(t.de_mm, 16.4)
        self.assertEqual(t.pn_bar, 1.24)
        self.assertEqual(metrado.pieza_comercial(t), ("rollo", 2300.0))

    def test_catalogo_viejo_recibe_las_cintas(self):
        viejo = json.loads(self.emis.to_json())
        viejo.pop("fabrica")
        viejo["emisores"] = [e for e in viejo["emisores"]
                             if not e["nombre"].startswith(("Rivulis T-Tape", "Rivulis Ro-Drip"))]
        cat = CatalogoEmisores.from_json(json.dumps(viejo))
        self.assertIsNotNone(cat.buscar("Rivulis T-Tape 508 (16 mm) 0.75 L/h"))
        tv = json.loads(self.tubs.to_json())
        tv.pop("fabrica")
        tv["tuberias"] = [t for t in tv["tuberias"] if "Tape" not in t["material"]]
        self.assertTrue(CatalogoTuberias.from_json(json.dumps(tv)).por_material("Rivulis T-Tape"))

    def test_catalogo_al_dia_respeta_lo_borrado(self):
        d = json.loads(self.emis.to_json())
        self.assertEqual(d["fabrica"], FABRICA)
        d["emisores"] = [e for e in d["emisores"] if "T-Tape" not in e["nombre"]]
        cat = CatalogoEmisores.from_json(json.dumps(d))
        self.assertIsNone(cat.buscar("Rivulis T-Tape 508 (16 mm) 0.75 L/h"))

    def test_ida_y_vuelta(self):
        self.assertEqual(CatalogoEmisores.from_json(self.emis.to_json()).to_json(),
                         self.emis.to_json())
        self.assertEqual(CatalogoTuberias.from_json(self.tubs.to_json()).to_json(),
                         self.tubs.to_json())


if __name__ == "__main__":
    unittest.main()
