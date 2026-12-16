"""La línea de succión y el NPSH en el punto de funcionamiento.

    python3 tests/test_succion.py
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import adt as adt_mod             # noqa: E402
from agroft_hidraulica.core import hidraulica as hyd          # noqa: E402
from agroft_hidraulica.core import memoria as mem             # noqa: E402
from agroft_hidraulica.core import npsh as npsh_mod           # noqa: E402
from agroft_hidraulica.core import succion as suc             # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba           # noqa: E402


def curva(npshr=((0.004, 2.0), (0.010, 3.0), (0.016, 5.0))):
    return CurvaBomba(puntos=[(0.0, 50.0), (0.010, 42.0), (0.018, 25.0)],
                      nombre="Prueba", npshr=list(npshr))


class TestLinea(unittest.TestCase):

    def test_perdida_continua_y_local(self):
        l = suc.LineaSuccion(di_mm=100, longitud_m=6, material="PVC",
                             accesorios={"valvula_pie": 1, "codo_90": 1, "reduccion": 1})
        q = 0.010
        v = q / (math.pi * 0.1 ** 2 / 4)
        self.assertAlmostEqual(l.velocidad(q), v)
        self.assertAlmostEqual(l.k_total(), 3.6)
        self.assertAlmostEqual(l.perdida_local(q), 3.6 * v * v / (2 * hyd.G))
        self.assertAlmostEqual(l.perdida_continua(q), hyd.hf(q, 6, 0.1, "HW", 150.0, 0.0015))
        self.assertAlmostEqual(l.perdida(q), l.perdida_continua(q) + l.perdida_local(q))

    def test_crece_con_el_cuadrado_del_caudal(self):
        l = suc.LineaSuccion(longitud_m=0)            # solo accesorios
        self.assertAlmostEqual(l.perdida(0.02) / l.perdida(0.01), 4.0, places=6)

    def test_sin_valvula_de_pie_entra_por_borde(self):
        con = suc.LineaSuccion(accesorios={"valvula_pie": 1})
        sin = suc.LineaSuccion(accesorios={"entrada": 1})
        self.assertLess(sin.perdida(0.01), con.perdida(0.01))

    def test_perdida_a_mano(self):
        l = suc.LineaSuccion(perdida_fija=0.8)
        self.assertEqual(l.perdida(0.001), 0.8)
        self.assertEqual(l.perdida(0.05), 0.8)
        self.assertEqual(l.detalle(0.01), "tecleada a mano")

    def test_npsh_disponible(self):
        l = suc.LineaSuccion(altura_eje_m=2.0, temperatura_c=20, altitud_m=0)
        q = 0.01
        esperado = (npsh_mod.presion_atmosferica_mca(0) - npsh_mod.presion_vapor_mca(20)
                    - 2.0 - l.perdida(q))
        self.assertAlmostEqual(l.npsh_disponible(q), esperado)
        self.assertLess(l.npsh_disponible(0.02), l.npsh_disponible(0.01))
        ahogada = suc.LineaSuccion(altura_eje_m=-1.5)
        self.assertGreater(ahogada.npsh_disponible(q), l.npsh_disponible(q))

    def test_la_altitud_cuenta(self):
        costa = suc.LineaSuccion(altitud_m=0)
        sierra = suc.LineaSuccion(altitud_m=3000)
        self.assertGreater(costa.npsh_disponible(0.01) - sierra.npsh_disponible(0.01), 3.0)

    def test_avisos(self):
        self.assertTrue(any("m/s" in a for a in suc.LineaSuccion(di_mm=50).avisos(0.010)))
        self.assertTrue(any("sumergible" in a for a in suc.LineaSuccion(altura_eje_m=7).avisos(0.01)))
        self.assertEqual(suc.LineaSuccion(di_mm=125).avisos(0.010), [])


class TestEvaluar(unittest.TestCase):

    def test_sin_npshr_da_el_disponible_y_lo_dice(self):
        r = suc.evaluar(suc.LineaSuccion(), [("la red", 0.01)], CurvaBomba(puntos=[(0, 40), (0.02, 20)]))
        self.assertEqual(r.veredicto, "sin_dato")
        self.assertIn("no trae el NPSH requerido", " ".join(r.mensajes))

    def test_manda_el_punto_de_mas_caudal(self):
        r = suc.evaluar(suc.LineaSuccion(), [("T1", 0.006), ("T2", 0.014)], curva())
        self.assertEqual(r.peor.etiqueta, "T2")
        self.assertEqual(r.veredicto, "ok")

    def test_cavita_si_se_sube_la_bomba(self):
        r = suc.evaluar(suc.LineaSuccion(altura_eje_m=6.5, longitud_m=20, di_mm=80),
                        [("T1", 0.015)], curva())
        self.assertEqual(r.veredicto, "cavita")
        self.assertIn("cavita", " ".join(r.mensajes))

    def test_justo(self):
        l = suc.LineaSuccion(altura_eje_m=0.0)
        q = 0.015
        base = l.npsh_disponible(q)
        r = suc.evaluar(l, [("T", q)], curva(((0.0, base - 0.3), (0.02, base - 0.3))))
        self.assertEqual(r.veredicto, "justo")

    def test_curvas_para_el_grafico(self):
        d, r = suc.curvas_npsh(suc.LineaSuccion(), 0.02, curva())
        self.assertEqual(len(d), 25)
        self.assertTrue(all(b[1] <= a[1] + 1e-9 for a, b in zip(d, d[1:])))
        self.assertTrue(r)
        self.assertEqual(suc.curvas_npsh(suc.LineaSuccion(), 0.02)[1], [])

    def test_texto(self):
        r = suc.evaluar(suc.LineaSuccion(), [("T1", 0.01)], curva())
        t = suc.texto(r)
        self.assertIn("SUCCIÓN Y NPSH", t)
        self.assertIn("T1", t)


class TestADT(unittest.TestCase):

    def test_la_perdida_de_succion_sale_del_caudal_de_cada_red(self):
        from agroft_hidraulica.tests.test_resultados import red_calculada

        l = suc.LineaSuccion(di_mm=20, longitud_m=5)       # fina, para que se note
        chica = red_calculada(n=10)
        grande = red_calculada(n=30)
        r1 = adt_mod.calcular_adt(chica, succion=l)
        r2 = adt_mod.calcular_adt(grande, succion=l)
        c1 = next(c for c in r1.componentes if c.concepto == "Pérdida en succión")
        c2 = next(c for c in r2.componentes if c.concepto == "Pérdida en succión")
        self.assertAlmostEqual(c1.valor, l.perdida(r1.caudal_m3s))
        self.assertGreater(c2.valor, c1.valor)
        self.assertFalse(c1.estatica)
        self.assertIn("DI 20 mm", c1.detalle)

    def test_sin_linea_vale_la_perdida_a_mano(self):
        from agroft_hidraulica.tests.test_resultados import red_calculada

        r = adt_mod.calcular_adt(red_calculada(), hf_succion=0.7)
        c = next(c for c in r.componentes if c.concepto == "Pérdida en succión")
        self.assertEqual(c.valor, 0.7)

    def test_la_memoria_lleva_la_seccion(self):
        from agroft_hidraulica.tests.test_resultados import red_calculada

        r = suc.evaluar(suc.LineaSuccion(), [("T1", 0.01)], curva())
        html = mem.componer(mem.DatosMemoria(red=red_calculada(), npsh=r))
        self.assertIn("Succión y NPSH", html)
        self.assertIn("NPSHd", html)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestEnElPlugin(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        from agroft_hidraulica.tests.test_resultados import red_calculada

        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.plugin.red = red_calculada()
        self.plugin._sectores_de_capas = lambda: ({}, {})

    def tearDown(self):
        self.plugin.unload()

    def test_calcular_adt_comprueba_el_npsh(self):
        p = self.plugin.panel
        p.poner_curva_bomba(curva())
        self.plugin.calcular_adt()
        res = self.plugin._npsh
        self.assertIsNotNone(res)
        self.assertTrue(res.hay_npshr)
        self.assertIn("SUCCIÓN Y NPSH", p.salida_adt.toPlainText())
        dock = p.dock_resultados
        self.assertIn("NPSH", dock.lbl_npsh.text())
        self.assertTrue(dock.grafico.npsh_d)
        self.assertTrue(dock.grafico.npsh_r)
        comp = [c.concepto for c in self.plugin.res_adt.componentes]
        self.assertIn("Pérdida en succión", comp)

    def test_a_mano_usa_el_valor_tecleado(self):
        p = self.plugin.panel
        p.cmb_modo_succion.setCurrentIndex(p.cmb_modo_succion.findData("mano"))
        p.spn_hf_succion.setValue(1.25)
        self.assertFalse(p.spn_suc_di.isEnabled())
        self.plugin.calcular_adt()
        c = next(c for c in self.plugin.res_adt.componentes if c.concepto == "Pérdida en succión")
        self.assertAlmostEqual(c.valor, 1.25)

    def test_subir_la_bomba_avisa_de_cavitacion(self):
        p = self.plugin.panel
        p.poner_curva_bomba(curva(((0.0, 7.5), (0.02, 8.0))))
        p.spn_suc_eje.setValue(4.0)
        self.plugin.calcular_adt()
        self.assertEqual(self.plugin._npsh.veredicto, "cavita")
        self.assertIn("cavita", p.log.toPlainText())

    def test_los_datos_de_succion_se_guardan_en_el_proyecto(self):
        p = self.plugin.panel
        p.spn_suc_di.setValue(150)
        p.spn_suc_eje.setValue(-1.0)
        controles = p.estado()["controles"]
        self.assertEqual(controles["succion_di"], 150)
        self.assertEqual(controles["succion_eje"], -1.0)
        self.assertIn("succion_di", p.dialogo_parametros.claves())


if __name__ == "__main__":
    unittest.main(verbosity=2)
