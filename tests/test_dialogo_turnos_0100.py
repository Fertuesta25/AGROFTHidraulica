"""0.100: la ventana de turnos reacciona al número, al caudal y a la jornada,
y toma la jornada del diseño agronómico."""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv      # noqa: E402
except ImportError:                                              # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                                 # noqa: E402


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class VentanaTurnos(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, _p, _i = cv._preparar_entorno()
        from agroft_hidraulica.core import turnos as nucleo
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        cls.nucleo, cls.Dialogo = nucleo, DialogoTurnos

    def sectores(self, n=9, turnos=None):
        return [self.nucleo.SectorRiego(id=f"S{i}", nombre=f"S{i}", area_ha=0.66,
                                        caudal_ls=3.4, tiempo_h=1.8,
                                        turno=(turnos[i - 1] if turnos else 0))
                for i in range(1, n + 1)]

    def test_cambiar_el_numero_fijado_rehace(self):
        d = self.Dialogo(None, self.sectores(turnos=list(range(1, 10))), jornada=18.0)
        try:
            self.assertEqual(len(d.plan.turnos), 9)          # los de la capa
            d.chk_fijar.setChecked(True)
            self.assertEqual(d.spn_turnos.value(), 9)         # parte de los de ahora
            self.assertEqual(len(d.plan.turnos), 9)
            d.spn_turnos.setValue(4)
            self.assertEqual(len(d.plan.turnos), 4)
            self.assertEqual(d.tabla_crono.rowCount(), 4)
            d.chk_fijar.setChecked(False)                     # vuelve al automático
            self.assertEqual(len(d.plan.turnos), 1)           # sin límite de caudal
        finally:
            d.deleteLater()

    def test_el_caudal_disponible_rehace(self):
        d = self.Dialogo(None, self.sectores(), caudal_max=0.0, jornada=18.0)
        try:
            self.assertEqual(len(d.plan.turnos), 1)
            d.spn_caudal.setValue(7.0)
            self.assertEqual(len(d.plan.turnos), 5)
        finally:
            d.deleteLater()

    def test_jornada_del_diseno_agronomico(self):
        agro = {"jornada": 18.0, "turnos": 9, "tiempo": 1.8, "intervalo": 1.0}
        d = self.Dialogo(None, self.sectores(), caudal_max=3.5, jornada=18.0, agronomia=agro)
        try:
            self.assertIn("Diseño agronómico: 18 h de jornada, 9 turno(s) de 1.80 h",
                          d.lbl_origen.text())
            self.assertEqual(d.spn_turnos.value(), 9)
            d.spn_jornada.setValue(8.0)
            self.assertIn("Aquí la jornada es 8 h", d.lbl_origen.text())
        finally:
            d.deleteLater()

    def test_sin_diseno(self):
        d = self.Dialogo(None, self.sectores(), jornada=8.0)
        try:
            self.assertIn("Sin diseño agronómico", d.lbl_origen.text())
        finally:
            d.deleteLater()

    def test_aviso_si_no_coincide_con_el_diseno(self):
        agro = {"jornada": 18.0, "turnos": 9, "tiempo": 1.8}
        d = self.Dialogo(None, self.sectores(), caudal_max=7.0, jornada=18.0, agronomia=agro)
        try:
            self.assertEqual(len(d.plan.turnos), 5)
            self.assertIn("El diseño agronómico pide 9 turno(s)", d.lbl_resumen.text())
        finally:
            d.deleteLater()

    def test_seguir_el_orden_rehace(self):
        d = self.Dialogo(None, self.sectores(), caudal_max=7.0, jornada=18.0)
        try:
            antes = d.plan
            d.chk_en_orden.setChecked(True)
            self.assertIsNot(d.plan, antes)
        finally:
            d.deleteLater()


if __name__ == "__main__":
    unittest.main()


class TurnosFijadosEnLaAgronomia(unittest.TestCase):
    """0.101: el diseño agronómico admite turnos fijados."""

    def datos(self, **kw):
        from agroft_hidraulica.core import agronomia as ag

        base = dict(marco_plantas=1.5, marco_filas=3.5, q_emisor=1.6, n_emisores=6,
                    laterales_por_fila=2, eto=3.68, kc=1.0, jornada=18.0,
                    area_total_ha=5.95, diametro_mojado=0.8)
        base.update(kw)
        return ag, ag.DatosAgronomicos(**base)

    def test_sin_fijar_los_que_caben(self):
        ag, d = self.datos()
        r = ag.calcular(d)
        self.assertEqual(r.turnos, r.turnos_que_caben)

    def test_fijados(self):
        ag, d = self.datos()
        libre = ag.calcular(d)
        d.turnos_fijos = 4
        r = ag.calcular(d)
        self.assertEqual(r.turnos, 4)
        self.assertEqual(r.turnos_que_caben, libre.turnos)
        self.assertAlmostEqual(r.area_por_turno, 5.95 / 4)
        self.assertIn(("Turnos que caben en la jornada", str(libre.turnos), ""), r.filas())
        self.assertFalse(any("turnos fijados" in a for a in r.alertas))

    def test_fijar_mas_de_los_que_caben_avisa(self):
        ag, d = self.datos(turnos_fijos=40)
        r = ag.calcular(d)
        self.assertTrue(any("Los 40 turnos fijados" in a for a in r.alertas))


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class AplicarLlevaLosTurnos(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, _p, _i = cv._preparar_entorno()

    def plugin(self):
        from agroft_hidraulica.acciones.analisis import AccionesAnalisis
        from agroft_hidraulica.core import agronomia as ag

        class Panel:
            def __init__(self):
                self.msgs = []

            def mensaje(self, texto, tipo="info"):
                self.msgs.append((texto, tipo))

        class P(AccionesAnalisis):
            pass

        p = P.__new__(P)
        p.panel = Panel()
        p._datos_agronomia = ag.DatosAgronomicos(
            marco_plantas=1.5, marco_filas=3.5, q_emisor=1.6, n_emisores=6,
            laterales_por_fila=2, eto=3.68, kc=1.0, jornada=18.0, area_total_ha=5.95,
            diametro_mojado=0.8)
        p.res_agronomia = ag.calcular(p._datos_agronomia)
        p.refrescar_estado = lambda: None
        return p

    class Dialogo:
        def __init__(self, jornada=18.0, por_lote=False):
            from qgis.PyQt.QtWidgets import QDoubleSpinBox
            self.spn_jornada = QDoubleSpinBox()
            self.spn_jornada.setRange(1, 24)
            self.spn_jornada.setValue(jornada)
            self._lote = por_lote

        def por_lote(self):
            return self._lote

    class Plan:
        def __init__(self, n):
            self.turnos = list(range(n))

    def test_lleva_el_numero(self):
        p = self.plugin()
        caben = p.res_agronomia.turnos
        self.assertTrue(p._turnos_a_la_agronomia(self.Dialogo(), self.Plan(4)))
        self.assertEqual(p._datos_agronomia.turnos_fijos, 4)
        self.assertEqual(p.res_agronomia.turnos, 4)
        self.assertIn(f"4 turnos (eran {caben})", p.panel.msgs[-1][0])
        # volver a los que caben suelta el número
        self.assertTrue(p._turnos_a_la_agronomia(self.Dialogo(), self.Plan(caben)))
        self.assertEqual(p._datos_agronomia.turnos_fijos, 0)

    def test_lleva_la_jornada(self):
        p = self.plugin()
        self.assertTrue(p._turnos_a_la_agronomia(self.Dialogo(jornada=12.0),
                                                 self.Plan(p.res_agronomia.turnos)))
        self.assertEqual(p._datos_agronomia.jornada, 12.0)

    def test_igual_no_toca_nada(self):
        p = self.plugin()
        antes = p.res_agronomia
        self.assertFalse(p._turnos_a_la_agronomia(self.Dialogo(), self.Plan(antes.turnos)))
        self.assertIs(p.res_agronomia, antes)

    def test_por_fundo_no_toca(self):
        p = self.plugin()
        self.assertFalse(p._turnos_a_la_agronomia(self.Dialogo(por_lote=True), self.Plan(4)))


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TurnosEnLaVentanaAgronomica(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, _p, _i = cv._preparar_entorno()

    def test_fijados_se_ven_y_se_guardan(self):
        from agroft_hidraulica.core import agronomia as ag
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        d = DialogoAgronomia(None, datos=ag.DatosAgronomicos(turnos_fijos=4))
        try:
            self.assertTrue(d.chk_turnos_fijos.isChecked())
            self.assertEqual(d.spn_turnos_fijos.value(), 4)
            self.assertEqual(d.datos().turnos_fijos, 4)
            d.chk_turnos_fijos.setChecked(False)
            self.assertEqual(d.datos().turnos_fijos, 0)
        finally:
            d.deleteLater()
