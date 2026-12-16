"""Mejoras de la 0.82.42: convenio K, niples, locales en laterales, tabla de válvulas."""

import unittest
from types import SimpleNamespace

from agroft_hidraulica.core import agronomia as ag
from agroft_hidraulica.core import tablas as tb
from agroft_hidraulica.core.catalogo import Tuberia
from agroft_hidraulica.core.red import (Nodo, ParametrosProyecto, Red, TipoNodo, TipoTramo,
                                        TipoValvula, Tramo, factor_locales)

TUB = Tuberia("PVC", "C-5", "90 mm", 90.0, 85.6, 5.0, 150.0, 0.0015)


def _uva(**kw):
    d = dict(sistema=ag.Sistema.GOTEO, eto=4.776, kc=1.0, marco_plantas=1.5, marco_filas=3.5,
             metodo_kl=ag.MANUAL, kl_manual=1.0, ce_agua=0.672, ce_extracto_max=2.5,
             eficiencia_aplicacion=0.9, cu=0.9, q_emisor=1.6, n_emisores=6,
             diametro_mojado=0.8, laterales_por_fila=2, entre_laterales=0.4, jornada=16.0,
             area_total_ha=48.0)
    d.update(kw)
    return ag.DatosAgronomicos(**d)


class ConvenioK(unittest.TestCase):
    def test_como_la_hoja_cuando_manda_el_lavado(self):
        r = ag.calcular(_uva(convenio_eficiencia="cu_k"))
        self.assertAlmostEqual(r.coef_k, 0.1344, places=4)
        self.assertAlmostEqual(r.necesidades_totales, 4.776 / (0.9 * (1 - 0.1344)), places=4)

    def test_cuando_mandan_las_perdidas(self):
        # Ea 0.8: 1 − Ea = 0.20 > LR 0.134 → K = 0.20, el lavado va dentro
        r = ag.calcular(_uva(convenio_eficiencia="cu_k", eficiencia_aplicacion=0.8))
        self.assertAlmostEqual(r.coef_k, 0.20, places=6)
        self.assertAlmostEqual(r.necesidades_totales, 4.776 / (0.9 * 0.8), places=4)
        # el convenio «ea» suma los dos: da más
        r_ea = ag.calcular(_uva(convenio_eficiencia="ea", eficiencia_aplicacion=0.8))
        self.assertGreater(r_ea.necesidades_totales, r.necesidades_totales)
        self.assertIn("Coeficiente K", " ".join(f[0] for f in r.filas()))


class Niples(unittest.TestCase):
    def test_solo_conduccion_corta(self):
        t = Tramo("Q-Q1", TipoTramo.MATRIZ, "a", "b", 1.0, tuberia=TUB)
        self.assertTrue(t.es_niple)
        self.assertFalse(Tramo("x", TipoTramo.MATRIZ, "a", "b", 1.5, tuberia=TUB).es_niple)
        self.assertFalse(Tramo("l", TipoTramo.LATERAL, "a", "b", 0.5, tuberia=TUB).es_niple)

    def test_la_tabla_no_lo_marca_como_velocidad_alta(self):
        red = Red()
        red.add_nodo(Nodo("a", TipoNodo.UNION, 0, 0))
        red.add_nodo(Nodo("b", TipoNodo.UNION, 1, 0))
        red.add_nodo(Nodo("c", TipoNodo.UNION, 101, 0))
        red.add_tramo(Tramo("N", TipoTramo.MATRIZ, "a", "b", 1.0, tuberia=TUB))
        red.add_tramo(Tramo("L", TipoTramo.MATRIZ, "b", "c", 100.0, tuberia=TUB))
        for t in red.tramos.values():
            t.caudal_m3s, t.velocidad = 0.0153, 2.66
        estados = {f["id"]: f["estado"] for f in tb.filas_tramos(red)}
        self.assertEqual(estados["L"], "velocidad alta")
        self.assertIn("niple", estados["N"])


class LocalesEnLaterales(unittest.TestCase):
    def test_factor_por_tipo(self):
        p = ParametrosProyecto(incluir_perdidas_locales=True, factor_perdidas_locales=0.10)
        lat = SimpleNamespace(tipo=TipoTramo.LATERAL)
        mat = SimpleNamespace(tipo=TipoTramo.MATRIZ)
        self.assertEqual(factor_locales(p, lat), 0.10)       # −1: el mismo
        p.factor_locales_lateral = 0.0
        self.assertEqual(factor_locales(p, lat), 0.0)
        self.assertEqual(factor_locales(p, mat), 0.10)
        p.incluir_perdidas_locales = False
        self.assertEqual(factor_locales(p, mat), 0.0)

    def test_el_inp_lo_aplica(self):
        from agroft_hidraulica.core.inp import longitud_equivalente
        p = ParametrosProyecto(incluir_perdidas_locales=True, factor_perdidas_locales=0.10,
                               factor_locales_lateral=0.0)
        lat = Tramo("l", TipoTramo.LATERAL, "a", "b", 10.0, tuberia=TUB)
        mat = Tramo("m", TipoTramo.MATRIZ, "a", "b", 10.0, tuberia=TUB)
        self.assertAlmostEqual(longitud_equivalente(lat, p), 10.0)
        self.assertAlmostEqual(longitud_equivalente(mat, p), 11.0)


class TablaValvulas(unittest.TestCase):
    def test_presiones_y_lo_que_quita(self):
        red = Red()
        red.add_nodo(Nodo("U", TipoNodo.UNION, 0, 0, cota=425.24))
        red.add_nodo(Nodo("U1", TipoNodo.UNION, 1, 0, cota=425.24))
        va = Tramo("VA24", TipoTramo.VALVULA, "U", "U1", 1.0, tuberia=TUB, subunidad="S24",
                   valvula=TipoValvula.PRV, consigna=14.04,
                   curva_valvula=[(0.0, 0.0), (7.64, 1.497), (9.0, 2.071)])
        va.caudal_m3s = 0.007644
        red.add_tramo(va)
        red.nodos["U"].presion, red.nodos["U1"].presion = 29.37, 14.04
        f = tb.filas_valvulas([(3, red)])[0]
        self.assertEqual((f["subunidad"], f["turno"]), ("S24", "T3"))
        self.assertAlmostEqual(f["propia"], 1.4986, places=3)
        self.assertAlmostEqual(f["quita"], 29.37 - 14.04 - f["propia"], places=6)
        self.assertEqual(f["estado"], "regula")


if __name__ == "__main__":
    unittest.main()
