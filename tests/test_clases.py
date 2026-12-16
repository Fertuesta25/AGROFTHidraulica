# -*- coding: utf-8 -*-
"""La clase de tubería que pide cada tramo (0.122.0)."""
from __future__ import annotations

import dataclasses
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import clases as cl                     # noqa: E402
from agroft_hidraulica.core import solver                           # noqa: E402
from agroft_hidraulica.core import transitorio as tr                # noqa: E402
from agroft_hidraulica.core.catalogo import catalogo_por_defecto    # noqa: E402
from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo  # noqa: E402
from agroft_hidraulica.tests.test_transitorio import caso           # noqa: E402

CATALOGO = catalogo_por_defecto()


def de_catalogo(clase="C-5", nominal='10"'):
    return next(t for t in CATALOGO.tuberias
                if t.material == "PVC" and t.clase == clase and t.nominal == nominal)


def red_en(clase="C-5", h=60.0):
    """El bombeo de prueba con la conducción en PVC de esa clase."""
    red = red_bombeo(h=h)
    for t in red.tuberias():
        t.tuberia = de_catalogo(clase)
    solver.resolver(red)
    return red


class TestProponer(unittest.TestCase):

    def test_todo_en_su_clase(self):
        red = red_en("C-10", h=40.0)
        res = cl.proponer([("T1", red)], CATALOGO)
        self.assertEqual(res.cambios, [])
        self.assertEqual(res.revisados, 2)
        self.assertIn("Ninguna tubería", cl.tabla_html(res))

    def test_sube_a_la_clase_mas_baja_que_aguanta(self):
        red = red_en("C-5", h=60.0)           # 60 m contra 51 m de la C-5
        res = cl.proponer([("T1", red)], CATALOGO)
        self.assertTrue(res.cambios)
        c = res.cambios[0]
        self.assertEqual(c.actual.clase, "C-5")
        self.assertEqual(c.propuesta.clase, "C-7.5")       # no la C-10: basta la 7.5
        self.assertEqual(c.propuesta.nominal, c.actual.nominal)
        self.assertGreater(c.exceso, 0.0)
        self.assertIn("marcha T1", c.motivo)
        self.assertGreater(c.perdida_seccion_pct, 0.0)     # la pared va hacia dentro
        self.assertEqual(set(res.tuberias()), {x.tramo for x in res.con_solucion})

    def test_manda_el_turno_que_mas_carga(self):
        suave, fuerte = red_en("C-5", h=40.0), red_en("C-5", h=60.0)
        res = cl.proponer([("T1", suave), ("T2", fuerte)], CATALOGO)
        self.assertTrue(all("T2" in c.motivo for c in res.cambios))
        self.assertEqual(cl.proponer([("T1", suave)], CATALOGO).cambios, [])

    def test_la_red_parada_pide_mas(self):
        red = red_en("C-5", h=45.0)
        marcha = cl.proponer([("T1", red)], CATALOGO, cl.MARCHA, red_parada=red)
        parada = cl.proponer([("T1", red)], CATALOGO, cl.PARADA, red_parada=red)
        self.assertGreaterEqual(len(parada.cambios), len(marcha.cambios))
        for c in parada.cambios:
            self.assertGreater(c.p_pedida, c.actual.pn_bar * cl.BAR_A_MCA)

    def test_el_golpe_de_ariete_simulado(self):
        red, e = caso(h=40.0)
        for t in red.tuberias():
            t.tuberia = de_catalogo("C-5")
        sim = tr.simular(red, e)
        mapa = cl.ariete_por_tramo([(red, sim)])
        self.assertEqual(set(mapa), set(sim.tramos))
        self.assertAlmostEqual(max(mapa.values()), sim.p_max.p_max, delta=0.5)
        res = cl.proponer([("T1", red)], CATALOGO, cl.ARIETE, red_parada=red,
                          ariete={tid: 70.0 for tid in mapa})
        self.assertTrue(all(c.motivo == "golpe de ariete" for c in res.cambios))
        self.assertTrue(all(c.propuesta.pn_bar * cl.BAR_A_MCA >= 70.0 for c in res.con_solucion))
        sin = cl.proponer([("T1", red)], CATALOGO, cl.ARIETE, red_parada=red)
        self.assertTrue(any("Simular el ariete" in m for m in sin.mensajes))

    def test_si_el_catalogo_no_llega_se_dice(self):
        red = red_en("C-5", h=60.0)
        res = cl.proponer([("T1", red)], CATALOGO, margen=500.0)
        self.assertTrue(res.sin_solucion)
        self.assertFalse(res.con_solucion)
        self.assertIn("cualquier clase del catálogo", cl.tabla_html(res))

    def test_precios_cargados_despues_de_calcular(self):
        """La red se calculó sin precios y luego se cargan: la diferencia es
        contra el precio de hoy de la tubería que hay, no contra cero."""
        from agroft_hidraulica.core import precios_referencia as ref
        from agroft_hidraulica.core.catalogo import CatalogoTuberias
        red = red_en("C-5", h=60.0)
        puestos = ref.precios(CATALOGO)
        con = CatalogoTuberias(nombre="con precios", tuberias=[
            dataclasses.replace(t, costo=puestos.get(i, t.costo))
            for i, t in enumerate(CATALOGO.tuberias)])
        res = cl.proponer([("T1", red)], con)
        self.assertTrue(res.cambios)
        for c in res.con_solucion:
            self.assertGreater(c.actual.costo, 0)
            self.assertAlmostEqual(
                c.costo_extra, (c.propuesta.costo - c.actual.costo) * c.longitud, delta=0.01)
            self.assertLess(c.costo_extra, c.propuesta.costo * c.longitud)

    def test_costo_de_mas_y_resumen(self):
        red = red_en("C-5", h=60.0)
        barata, cara = de_catalogo("C-5"), de_catalogo("C-7.5")
        catalogo = dataclasses.replace(CATALOGO, tuberias=[
            dataclasses.replace(barata, costo=10.0), dataclasses.replace(cara, costo=14.0)])
        for t in red.tuberias():
            t.tuberia = catalogo.tuberias[0]
        res = cl.proponer([("T1", red)], catalogo)
        self.assertFalse(res.sin_precio)
        self.assertAlmostEqual(res.costo_extra, 4.0 * res.longitud)
        grupos = res.grupos()
        self.assertEqual(len(grupos), 1)
        self.assertEqual(grupos[0][2], len(res.con_solucion))
        html = cl.tabla_html(res, "S/")
        for trozo in ("Propuesta", "C-7.5", "Costo de más", "S/", "volver a calcular"):
            self.assertIn(trozo, html)
        # sin precios en el catálogo, se avisa
        self.assertTrue(cl.proponer([("T1", red_en("C-5", 60.0))], CATALOGO).sin_precio)


if __name__ == "__main__":
    unittest.main()
