"""Bomba con variador de velocidad y curvas de otros fabricantes.

    python3 tests/test_variador.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import bomba as B                      # noqa: E402
from agroft_hidraulica.core import variador as V                   # noqa: E402

#: una bomba de 60 L/s a 75 m, con su rendimiento
CURVA = B.CurvaBomba(
    puntos=[(0.0, 95.0), (0.03, 90.0), (0.06, 75.0), (0.08, 55.0)], nombre="P",
    rendimientos=[(0.02, 0.55), (0.04, 0.72), (0.06, 0.76), (0.08, 0.70)],
    potencia_kw=75.0, rendimiento_max=0.76)


class TestVariador(unittest.TestCase):

    def test_velocidad_justa(self):
        n = V.velocidad_para(CURVA, 0.06, 65.0)
        self.assertLess(n, 1.0)
        self.assertAlmostEqual(CURVA.carga(0.06, n), 65.0, places=3)
        self.assertEqual(V.velocidad_para(CURVA, 0.06, 90.0), 1.0)     # no llega
        self.assertEqual(V.velocidad_para(CURVA, 0.01, 5.0), V.N_MIN)  # sobra aun al mínimo

    def test_ahorra_lo_que_quitan_las_reductoras(self):
        turnos = [V.TurnoBombeo("T1", 0.0612, 58.7, 600.0),
                  V.TurnoBombeo("T2", 0.0612, 70.5, 600.0)]
        res = V.analizar(CURVA, turnos, tarifa=0.5, costo_variador=10000.0)
        self.assertEqual(len(res.filas), 2)
        t1, t2 = res.filas
        self.assertLess(t1.velocidad, t2.velocidad)
        self.assertAlmostEqual(t1.h_variador_m, 58.7, places=2)
        self.assertGreater(t1.ahorro_kwh, t2.ahorro_kwh)
        self.assertGreater(res.ahorro_kwh, 0)
        self.assertAlmostEqual(res.ahorro_anual, res.ahorro_kwh * 0.5)
        self.assertAlmostEqual(res.retorno_anios, 10000.0 / res.ahorro_anual)
        # a velocidad fija: la altura de la curva con ese caudal
        self.assertAlmostEqual(t1.h_fija_m, CURVA.carga(0.0612), places=6)
        html = V.texto(res, "S/")
        self.assertIn("Bomba con variador", html)
        self.assertIn("se paga en", html)

    def test_lo_que_no_llega_se_dice(self):
        res = V.analizar(CURVA, [V.TurnoBombeo("T3", 0.0612, 95.0, 600.0)], tarifa=0.5)
        self.assertGreater(res.filas[0].falta_m, 0)
        self.assertEqual(res.filas[0].velocidad, 1.0)
        self.assertTrue(any("falta bomba" in m for m in res.mensajes))

    def test_sin_rendimientos_supone_y_avisa(self):
        sin = B.CurvaBomba(puntos=CURVA.puntos, nombre="S")
        res = V.analizar(sin, [V.TurnoBombeo("T1", 0.06, 60.0, 100.0)], 0.5,
                         eficiencia_bomba=0.7)
        self.assertAlmostEqual(res.filas[0].eta_fija, 0.7)
        self.assertTrue(any("no trae rendimientos" in m for m in res.mensajes))

    def test_sin_curva(self):
        res = V.analizar(B.CurvaBomba(), [V.TurnoBombeo("T1", 0.06, 60.0, 100.0)], 0.5)
        self.assertFalse(res.filas)
        self.assertIn("no tiene curva", res.mensajes[0])


class TestCSV(unittest.TestCase):

    def test_punto_y_coma_con_coma_decimal(self):
        texto = ("Marca;Modelo;Q (L/s);Altura (m);Eficiencia (%);kW\n"
                 "Hidrostal;H-100;0;80;;55\nHidrostal;H-100;30;75,5;68;55\n"
                 "Hidrostal;H-100;60;62;74;55\nHidrostal;H-100;80;45;70;55\n"
                 "X;suelta;10;20;;\n")
        curvas, avisos = B.curvas_desde_csv(texto)
        self.assertEqual(len(curvas), 1)
        c = curvas[0]
        self.assertEqual(c.nombre, "H-100")
        self.assertEqual(c.ficha, "Hidrostal H-100")
        self.assertAlmostEqual(c.carga(0.03), 75.5)
        self.assertAlmostEqual(c.potencia_kw, 55.0)
        self.assertAlmostEqual(c.rendimiento(0.06), 0.74)
        self.assertFalse(c.de_fabrica)
        self.assertTrue(any("un solo punto" in a for a in avisos))

    def test_coma_y_faltan_columnas(self):
        curvas, _a = B.curvas_desde_csv("modelo,q_ls,h_m\nA,0,30\nA,10,25\nA,20,15\n")
        self.assertEqual(len(curvas), 1)
        curvas, avisos = B.curvas_desde_csv("nombre,caudal\nA,1\n")
        self.assertEqual(curvas, [])
        self.assertIn("h_m", avisos[0])
        self.assertEqual(B.curvas_desde_csv("")[0], [])


class TestPlugin(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:                                   # pragma: no cover
            import test_ciclo_vida as cv
        if cv.QT is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, _P, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica
        cls.Plugin = AgroftHidraulica

    def test_importar_y_entrar_en_la_seleccion(self):
        from agroft_hidraulica.gis import almacen as A

        p = self.Plugin(self.Iface())
        p.initGui()
        guardado = {}
        orig = (A.cargar_bombas, A.guardar_bombas)
        A.cargar_bombas = lambda: (B.CatalogoBombas(bombas=list(guardado.get("b", []))), [])
        A.guardar_bombas = lambda cat: (guardado.__setitem__("b", cat.bombas), (True, "ok"))[1]
        try:
            ruta = os.path.join(tempfile.mkdtemp(), "bombas.csv")
            with open(ruta, "w", encoding="utf-8") as fh:
                fh.write("modelo;q_ls;h_m;kw\nMIA-1;0;80;30\nMIA-1;20;70;30\nMIA-1;40;50;30\n")
            self.assertEqual(p._importar_bombas_de(ruta), 1)
            curvas, etiqueta = p._curvas_para_elegir()
            self.assertIn("MIA-1", [c.nombre for c in curvas])
            self.assertIn("1 curva(s) suyas", etiqueta)
            self.assertIn("importadas a su catálogo", p.panel.log.toPlainText())
            self.assertEqual(p.DESPACHO["variador"], "analizar_variador")
            self.assertEqual(p.DESPACHO["importar_bombas"], "importar_bombas_csv")
        finally:
            A.cargar_bombas, A.guardar_bombas = orig
            p.unload()

    def test_turnos_de_bombeo_sin_turnos(self):
        from agroft_hidraulica.core import solver
        from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo

        p = self.Plugin(self.Iface())
        p.initGui()
        try:
            red = red_bombeo()
            solver.resolver(red)
            p.red, p._composicion_turnos = red, None
            p._parametros_adt = lambda *a: {}
            turnos = p._turnos_de_bombeo(red, red.tramos["P"], p.panel.leer_parametros())
            self.assertEqual(len(turnos), 1)
            self.assertGreater(turnos[0].h_fija_m, 0)
            self.assertGreater(turnos[0].horas_anio, 0)
        finally:
            p.unload()


if __name__ == "__main__":
    unittest.main(verbosity=2)
