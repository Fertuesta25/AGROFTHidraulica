"""La memoria de cálculo con lo nuevo (cabezal, variador, transitorio) y al día.

    python3 tests/test_memoria_al_dia.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import cabezal as C                    # noqa: E402
from agroft_hidraulica.core import memoria as mem                  # noqa: E402
from agroft_hidraulica.core import transitorio as tr               # noqa: E402
from agroft_hidraulica.core import variador as V                   # noqa: E402
from agroft_hidraulica.tests.test_transitorio import caso          # noqa: E402
from agroft_hidraulica.tests.test_variador import CURVA            # noqa: E402


class TestSecciones(unittest.TestCase):

    def test_cabezal_variador_y_transitorio(self):
        red, e = caso()
        res_tr = tr.simular(red, e, e.calderin, con_calderin=True)
        red.parametros.proteccion_ariete = "calderin"
        cab = C.revisar(C.por_defecto(), 61.2, 40.0, 1200, 0.63, 0.3, 0.3)
        var = V.analizar(CURVA, [V.TurnoBombeo("T1", 0.05, 60.0, 1000.0)], 0.3)
        html = mem.componer(mem.DatosMemoria(
            red=red, cabezal=cab, variador=var, transitorio=res_tr,
            transitorio_turnos=[("T1", 1500, 3.0, 40.0, 0, 200.0),
                                ("T2", 1500, 2.5, 42.0, 0, 150.0)],
            transitorio_peor="T2", transitorio_calderin_l=900.0, pn_min=100.0,
            reajuste_consignas=True, moneda="S/"))
        for texto in ("Cabezal de riego", "Al caudal de diseño, 61.2 L/s",
                      "Batería de filtros de arena", "Bomba con variador de velocidad",
                      "Transitorio simulado", "El detalle es el del peor, T2",
                      "Calderín antiariete de unos 900 L", "calderín antiariete;",
                      "se reajustan tras cada cálculo",
                      "la simulación del transitorio va después"):
            self.assertIn(texto, html)
        self.assertNotIn("no un análisis de transitorios", html)
        # las tablas de los otros módulos con el marco de la memoria
        self.assertNotIn("<table border='1' cellspacing='0' cellpadding='3'>", html)

    def test_sin_lo_nuevo_sale_como_antes(self):
        red, _e = caso()
        html = mem.componer(mem.DatosMemoria(red=red))
        for texto in ("Cabezal de riego", "variador", "Transitorio simulado",
                      "Consignas de las reguladoras"):
            self.assertNotIn(texto, html)
        self.assertIn("Protección antiariete", html)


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

    def test_desactualizada_aviso_y_actualizar(self):
        from agroft_hidraulica.core import solver
        from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo

        p = self.Plugin(self.Iface())
        p.initGui()
        try:
            self.assertEqual(p.DESPACHO["actualizar_memoria"], "actualizar_memoria")
            red = red_bombeo(cabezal=True)
            solver.resolver(red)
            p.red = red
            p.panel.spn_q_bomba.setValue(61.2)
            ruta = os.path.join(tempfile.mkdtemp(), "memoria.html")
            self.assertTrue(p._escribir_memoria(p.componer_memoria(), ruta))
            self.assertEqual(p._ruta_memoria, ruta)
            self.assertFalse(p.memoria_desactualizada())
            with open(ruta, encoding="utf-8") as fh:
                self.assertIn("Cabezal de riego", fh.read())
            # se vuelve a calcular
            p._calculado_a = p._memoria_guardada + timedelta(microseconds=1)
            self.assertTrue(p.memoria_desactualizada())
            filas, _siguiente = p.estado_del_proyecto()
            self.assertIn("es de antes del último cálculo", str(filas))
            p._avisar_memoria_vieja()
            p._avisar_memoria_vieja()
            self.assertEqual(p.panel.log.toPlainText().count("es de antes de este cálculo"), 1)
            os.remove(ruta)
            p.actualizar_memoria()
            self.assertTrue(os.path.exists(ruta))
            self.assertFalse(p.memoria_desactualizada())
            # la ruta viaja con el proyecto
            self.assertEqual(p._estado_del_plugin()["ruta_memoria"], ruta)
            p._aplicar_estado_del_plugin({"ruta_memoria": ruta})
            self.assertEqual(p._ruta_memoria, ruta)
            p._aplicar_estado_del_plugin({})
            self.assertIsNone(p._ruta_memoria)
        finally:
            p.unload()

    def test_actualizar_sin_ruta_pregunta_donde(self):
        p = self.Plugin(self.Iface())
        p.initGui()
        llamadas = []
        try:
            p._ruta_memoria = None
            p.exportar_memoria = lambda: llamadas.append(1)
            p.actualizar_memoria()
            self.assertEqual(llamadas, [1])
        finally:
            p.unload()

    def test_calcular_marca_la_hora_y_borra_lo_de_antes(self):
        from agroft_hidraulica.core import solver
        from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo

        p = self.Plugin(self.Iface())
        p.initGui()
        try:
            p._variador = object()
            p._transitorio_info = {"peor": "T1"}
            antes = datetime.now()
            red = red_bombeo()
            solver.resolver(red)
            try:
                p._cerrar_analisis(red, "solver interno")
            except Exception:  # noqa: BLE001 - sin capas el resto puede fallar
                pass
            self.assertIsNone(p._variador)
            self.assertIsNone(p._transitorio_info)
            self.assertGreaterEqual(p._calculado_a, antes)
        finally:
            p.unload()


if __name__ == "__main__":
    unittest.main(verbosity=2)
