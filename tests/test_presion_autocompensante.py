"""Presión exigida a un emisor autocompensante para la ADT y el margen.

    python3 tests/test_presion_autocompensante.py

Caso real (uva, 48 ha): goteros autocompensantes que regulan desde 7 m, con
nominal 15 m. El cálculo por turnos daba 7.5 m en el gotero más desfavorable y
la revisión de subunidades decía que todas cumplían, pero el margen salía
−7.46 m y la ADT pedía 15 m en ese gotero. Ahora se le exige el mínimo de
compensación más un margen (2 m por omisión), sin pasar de la nominal.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import adt as A                       # noqa: E402
from agroft_hidraulica.core import turnos as T                    # noqa: E402
from agroft_hidraulica.core.catalogo import Emisor                # noqa: E402
from agroft_hidraulica.core.red import Nodo, ParametrosProyecto, TipoNodo  # noqa: E402

AC = Emisor("Gotero AC 1.6 L/h", "gotero", k=1.6, x=0.0, q_nom_lh=1.6, p_nom_mca=15.0,
            p_min_mca=7.0, p_max_mca=40.0)
NO_PC = Emisor("Gotero 2 L/h", "gotero", k=0.52, x=0.5, q_nom_lh=2.0, p_nom_mca=15.0,
               p_min_mca=8.0, p_max_mca=30.0)


def nodo(emisor, p_req=None, presion=7.5):
    n = Nodo("E1", TipoNodo.EMISOR, 0.0, 0.0, 100.0, emisor=emisor)
    n.presion_requerida = p_req
    n.presion = presion
    return n


class TestPresionRequerida(unittest.TestCase):

    def test_autocompensante_minimo_mas_margen(self):
        self.assertAlmostEqual(A.presion_requerida(nodo(AC), 2.0), 9.0)
        # el campo p_req con la nominal (como lo deja el dibujo) no cuenta
        self.assertAlmostEqual(A.presion_requerida(nodo(AC, 15.0), 2.0), 9.0)
        self.assertAlmostEqual(A.presion_requerida(nodo(AC), 0.0), 7.0)

    def test_nunca_mas_que_la_nominal(self):
        self.assertAlmostEqual(A.presion_requerida(nodo(AC), 20.0), 15.0)

    def test_la_escrita_a_mano_manda(self):
        self.assertAlmostEqual(A.presion_requerida(nodo(AC, 12.0), 2.0), 12.0)

    def test_no_compensante_la_nominal(self):
        self.assertAlmostEqual(A.presion_requerida(nodo(NO_PC), 2.0), 15.0)

    def test_sin_margen_la_nominal(self):
        self.assertAlmostEqual(A.presion_requerida(nodo(AC), None), 15.0)

    def test_parametro_por_omision(self):
        self.assertAlmostEqual(ParametrosProyecto().margen_autocompensante, 2.0)


class TestCaudalDeLosTurnos(unittest.TestCase):

    def test_iguales_y_distintos(self):
        plan = T.planificar([T.SectorRiego(id=f"S{i}", caudal_ls=10.0) for i in range(4)],
                            asignacion={"S0": 1, "S1": 2, "S2": 3, "S3": 4})
        self.assertIn("Los 4 turnos llevan el mismo caudal, 10.0 L/s",
                      T.texto_caudal_turnos(plan))
        plan = T.planificar([T.SectorRiego(id="a", caudal_ls=10.0),
                             T.SectorRiego(id="b", caudal_ls=12.0)],
                            asignacion={"a": 1, "b": 2})
        self.assertIn("El turno de más caudal es T2 con 12.0 L/s", T.texto_caudal_turnos(plan))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestReajusteDeConsignas(unittest.TestCase):
    """Las reductoras de las subunidades se llevan a la consigna con el margen."""

    def red_con_prv(self, consigna):
        from agroft_hidraulica.core import reguladoras as reg
        from agroft_hidraulica.core import solver
        from agroft_hidraulica.tests.test_subunidades_costos import AC as AC2, subunidad

        red = subunidad(AC2, carga=125.0)
        solver.resolver(red)
        from agroft_hidraulica.core import subunidades as su_mod

        res = reg.proponer(red, su_mod.evaluar(red))
        r = res.reguladoras[0]
        r.consigna = consigna
        copia = reg.con_reguladoras(red, [r])
        solver.resolver(copia)
        return copia, AC2

    def test_sube_la_consigna_hasta_el_margen(self):
        from agroft_hidraulica.core import reguladoras as reg
        from agroft_hidraulica.core import solver
        from agroft_hidraulica.core import subunidades as su_mod

        red, emisor = self.red_con_prv(consigna=emisor_min() + 0.3)
        subs = su_mod.evaluar(red)
        su = subs[0]
        self.assertTrue(su.autocompensante)
        objetivo = emisor.p_min_mca + 2.0
        self.assertAlmostEqual(su.p_min - su.holgura, objetivo)
        cambios = reg.reajustar(red, subs)
        self.assertEqual(len(cambios), 1)
        c = cambios[0]
        self.assertGreater(c.despues, c.antes)
        # sin redondear al medio metro: la necesaria, al centímetro hacia arriba
        self.assertLess(c.despues - (su.p_entrada_necesaria or 0.0), 0.01)
        self.assertGreaterEqual(c.despues, su.p_entrada_necesaria - 1e-9)
        self.assertFalse(c.no_alcanza)
        # con la consigna nueva, el emisor más desfavorable queda en el mínimo + 2 m
        red.tramos[c.valvula].consigna = c.despues
        red.limpiar_resultados()
        solver.resolver(red)
        subs = su_mod.evaluar(red)
        self.assertGreaterEqual(subs[0].p_min, objetivo - 0.05)
        self.assertLess(subs[0].p_min, objetivo + 0.1)
        # y ya no pide más reajustes
        self.assertEqual(reg.reajustar(red, subs), [])
        textos = reg.texto_reajustes(cambios, 2.0)
        self.assertIn("más 2 m", textos[0])

    def test_margen_cero_y_valvula_que_no_alcanza(self):
        from agroft_hidraulica.core import reguladoras as reg
        from agroft_hidraulica.core import subunidades as su_mod

        red, emisor = self.red_con_prv(consigna=emisor_min() + 0.3)
        red.parametros.margen_autocompensante = 0.0
        subs = su_mod.evaluar(red)
        self.assertAlmostEqual(subs[0].p_min - subs[0].holgura, emisor.p_min_mca)
        # la que llega a la válvula, menor que la consigna: se avisa
        subs[0].p_entrada_necesaria += 500.0
        c = reg.reajustar(red, subs)[0]
        self.assertTrue(c.no_alcanza)
        self.assertIn("no llega ni la consigna", " ".join(reg.texto_reajustes([c], 0.0)))

    def test_la_adt_no_depende_de_la_consigna(self):
        """Lo que rebaja la reductora es presión de sobra: no entra en la ADT."""
        baja, _e = self.red_con_prv(consigna=emisor_min() + 0.3)
        alta, _e = self.red_con_prv(consigna=emisor_min() + 6.0)
        a, b = A.calcular_adt(baja, incluir_cabezal=False), A.calcular_adt(alta, incluir_cabezal=False)
        self.assertAlmostEqual(a.adt, b.adt, delta=0.05)
        self.assertTrue(any("reductora" in m for m in a.mensajes + b.mensajes))

    def test_la_perdida_dentro_del_lateral_entra(self):
        n = nodo(AC, presion=12.0)
        n.presion_min_lat = 9.5
        self.assertAlmostEqual(A._presion_minima(n), 9.5)
        n.presion_min_lat = None
        self.assertAlmostEqual(A._presion_minima(n), 12.0)


def emisor_min():
    from agroft_hidraulica.tests.test_subunidades_costos import AC as AC2
    return AC2.p_min_mca
