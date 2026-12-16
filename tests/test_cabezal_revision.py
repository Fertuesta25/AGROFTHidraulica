"""Revisar el cabezal: pérdida por equipo, costo, filtros de arena y la GPV al día.

    python3 tests/test_cabezal_revision.py
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import cabezal as C                    # noqa: E402
from agroft_hidraulica.core.solver import perdida_gpv              # noqa: E402


class TestFiltrosArena(unittest.TestCase):

    def test_no_pasa_de_la_velocidad_y_al_menos_dos(self):
        ops = C.filtros_arena(61.2)
        self.assertTrue(ops)
        for o in ops:
            self.assertLessEqual(o.velocidad_m_h, C.V_ARENA_MAX + 1e-9)
            self.assertGreaterEqual(o.tanques, 2)
        # 220 m3/h: con 48" (1.167 m2) bastan 4 tanques (3 darían 63 m/h)
        d48 = next(o for o in ops if o.diametro_pulg == 48)
        self.assertEqual(d48.tanques, 4)
        # los de 20" necesitarían más de 8: no se ofrecen
        self.assertNotIn(20, [o.diametro_pulg for o in ops])

    def test_caudal_chico_y_cero(self):
        self.assertEqual(C.filtros_arena(2.0)[0].tanques, 2)
        self.assertEqual(C.filtros_arena(0.0), [])


class TestRevisar(unittest.TestCase):

    def test_totales_costo_y_consejos(self):
        eq = C.por_defecto()
        r = C.revisar(eq, 61.2, 40.0, horas_anio=1200, eficiencia=0.63, tarifa=0.3,
                      succion_m=0.3)
        self.assertAlmostEqual(r.limpio, 8.0)
        self.assertAlmostEqual(r.sucio, 13.0)
        # 9.81·0.0612/0.63 kW por metro, por 1200 h
        self.assertAlmostEqual(r.kwh_por_metro, 9.80665 * 0.0612 / 0.63 * 1200, places=3)
        self.assertAlmostEqual(r.costo_anual, r.kwh_por_metro * 0.3 * 13.3, places=3)
        texto = " ".join(r.consejos)
        self.assertIn("bomba inyectora", texto)
        self.assertIn("caudal de referencia", texto)
        self.assertIn("antes de lavarlo", texto)
        html = C.revision_html(r, "S/")
        self.assertIn("13.3", html)
        self.assertIn("filtros de arena", html)

    def test_avisa_si_la_red_no_esta_al_dia(self):
        curva_vieja = [(0, 0), (61.16, 26.43), (97.85, 47.0)]
        r = C.revisar(C.por_defecto(), 61.16, 40.0, 1000, 0.6, 0.0, 0.31, curva_vieja)
        self.assertAlmostEqual(r.en_la_red, 26.43, places=2)
        self.assertIn("no están al día", r.consejos[0])
        curva_buena = C.curva_de_perdida(C.por_defecto(), 61.16, 40.0)
        r = C.revisar(C.por_defecto(), 61.16, 40.0, 1000, 0.6, 0.0, 0.0, curva_buena)
        self.assertFalse(any("al día" in c for c in r.consejos))

    def test_inyectora_sin_consejo(self):
        eq = [C.Equipo("fertirriego", "fertirriego", True, 0.0, 0.0, 0.0, C.BOMBA_INYECTORA)]
        r = C.revisar(eq, 30.0, 30.0, 1000, 0.6, 0.3)
        self.assertEqual(r.sucio, 0.0)
        self.assertFalse(any("inyectora" in c for c in r.consejos))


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

    def _plugin(self):
        p = self.Plugin(self.Iface())
        p.initGui()
        return p

    def test_sincroniza_la_gpv_con_el_panel(self):
        from agroft_hidraulica.gis import insertar_bomba as ib
        from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo

        p = self._plugin()
        escrito = {}
        orig = ib._cambiar
        ib._cambiar = lambda capa, tid, valores: escrito.update({tid: valores}) or True
        try:
            red = red_bombeo(cabezal=True)
            p.res_adt = None
            self.assertTrue(p._sincronizar_cabezal(red))
            t = red.tramos["CAB1"]
            self.assertIn("CAB1", escrito)
            q = 120.0 / max(C.FRACCIONES_CURVA)
            self.assertGreater(perdida_gpv(t.curva_valvula, q), 12.0)
            self.assertIn("no estaba al día", p.panel.log.toPlainText())
            # ya al día: no vuelve a escribir
            escrito.clear()
            self.assertFalse(p._sincronizar_cabezal(red))
            self.assertEqual(escrito, {})
        finally:
            ib._cambiar = orig
            p.unload()

    def test_sin_cabezal_en_la_red_no_hace_nada(self):
        from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo

        p = self._plugin()
        try:
            self.assertFalse(p._sincronizar_cabezal(red_bombeo()))
        finally:
            p.unload()

    def test_revisar_cabezal(self):
        from agroft_hidraulica.core import solver
        from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo

        p = self._plugin()
        try:
            self.assertEqual(p.DESPACHO["revisar_cabezal"], "revisar_cabezal")
            p.red, p._composicion_turnos, p.res_adt, p.plan_turnos = None, None, None, None
            if hasattr(p.panel, "spn_q_bomba"):
                p.panel.spn_q_bomba.setValue(0)
            p.revisar_cabezal()
            self.assertIn("Calcule primero", p.panel.log.toPlainText())
            red = red_bombeo(cabezal=True)
            solver.resolver(red)
            p.red = red
            p.panel.spn_q_bomba.setValue(61.2)
            p.revisar_cabezal()
            log = p.panel.log.toPlainText()
            self.assertIn("Cabezal a 61.2 L/s", log)
            self.assertIn("pestaña Costos", log)
        finally:
            p.unload()


if __name__ == "__main__":
    unittest.main(verbosity=2)
