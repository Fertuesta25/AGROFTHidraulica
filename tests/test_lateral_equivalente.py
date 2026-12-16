"""El lateral equivalente: un tramo por lateral con el factor de Christiansen.

    python3 tests/test_lateral_equivalente.py

Se contrasta contra el mismo lateral con un nodo por emisor: con demanda fija
la presión al final tiene que coincidir exactamente, y con emisores que
dependen de la presión, dentro de unos centímetros. La presión mínima del
lateral (a mitad de camino cuando baja) sale del perfil analítico.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.core import emisores as em               # noqa: E402
from agroft_hidraulica.core import epanet as ep_mod             # noqa: E402
from agroft_hidraulica.core import hidraulica as hyd            # noqa: E402
from agroft_hidraulica.core import metrado as metrado_mod       # noqa: E402
from agroft_hidraulica.core import solver                       # noqa: E402
from agroft_hidraulica.core import tablas as tb                 # noqa: E402
from agroft_hidraulica.core.catalogo import (                   # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import (                        # noqa: E402
    ModoEmisor,
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

NC = catalogo_emisores_por_defecto().buscar("Gotero NC 2 L/h")
TUBO = min(catalogo_por_defecto().por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.6))
POS = [0.5 + i for i in range(100)]
HAY_MOTOR = ep_mod.detectar_motor().disponible


def detallado(modo, pendiente, metodo="DW"):
    r = Red()
    r.parametros.modo_emisor = modo
    r.parametros.metodo_perdida = metodo
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=115))
    ant, prev = "F", 0.0
    for i, s in enumerate(POS):
        nid = f"E{i}"
        r.add_nodo(Nodo(nid, TipoNodo.EMISOR, s, 0, 100 + pendiente * s, emisor=NC))
        r.add_tramo(Tramo("T" + nid, TipoTramo.LATERAL, ant, nid, s - prev, tuberia=TUBO))
        ant, prev = nid, s
    return r


def equivalente(modo, pendiente, metodo="DW"):
    r = Red()
    r.parametros.modo_emisor = modo
    r.parametros.metodo_perdida = metodo
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=115))
    r.add_nodo(Nodo("E", TipoNodo.EMISOR, POS[-1], 0, 100 + pendiente * POS[-1],
                    emisor=NC.escalado(NC.q_nom_lh * len(POS)), n_emisores=len(POS)))
    r.add_tramo(Tramo("T", TipoTramo.LATERAL, "F", "E", POS[-1], tuberia=TUBO,
                      factor_salidas=hyd.factor_salidas_metodo(
                          POS, POS[-1], NC.q_nom_m3s * len(POS), TUBO.di_m, metodo,
                          TUBO.c_hw, TUBO.rug_mm)))
    return r


def presiones(r):
    return [n.presion for n in r.nodos.values() if n.es_consumo]


class TestFactor(unittest.TestCase):

    def test_coincide_con_la_formula_cerrada(self):
        """Primer emisor a media separación: Christiansen con Jensen-Fratini."""
        for n in (5, 20, 100):
            pos = [0.5 + i for i in range(n)]
            self.assertAlmostEqual(hyd.factor_salidas(pos, pos[-1]),
                                   hyd.factor_christiansen(n), places=4)

    def test_casos_limite(self):
        self.assertEqual(hyd.factor_salidas([]), 1.0)
        self.assertAlmostEqual(hyd.factor_salidas([10.0]), 1.0)
        self.assertLess(hyd.factor_salidas([1, 2, 3, 4]), 1.0)

    def test_longitud_hidraulica(self):
        t = Tramo("T", TipoTramo.LATERAL, "a", "b", 100.0, factor_salidas=0.36)
        self.assertAlmostEqual(t.longitud_hidraulica, 36.0)
        self.assertEqual(Tramo("U", TipoTramo.LATERAL, "a", "b", 100.0).longitud_hidraulica, 100.0)


class TestContraElDetalle(unittest.TestCase):

    def test_demanda_fija_exacta(self):
        # con los dos métodos: Darcy-Weisbach (el de por omisión) y Hazen-Williams
        for metodo in ("DW", "HW"):
          for pend in (0.0, 0.01, -0.01):
            with self.subTest(metodo=metodo, pendiente=pend):
                d = detallado(ModoEmisor.DEMANDA_FIJA, pend, metodo)
                e = equivalente(ModoEmisor.DEMANDA_FIJA, pend, metodo)
                solver.resolver(d)
                solver.resolver(e)
                self.assertAlmostEqual(e.nodos["E"].presion, d.nodos["E99"].presion, delta=0.005)
                self.assertAlmostEqual(e.nodos["E"].presion_min_lat, min(presiones(d)), delta=0.03)
                self.assertAlmostEqual(e.nodos["E"].presion_max_lat, max(presiones(d)), delta=0.05)

    def test_emisores_por_presion(self):
        # Con emisores por presión el lateral equivalente supone salida uniforme
        # y F calculado con el caudal nominal. Con Hazen-Williams queda a 2 cm
        # de la presión final del detalle; con Darcy-Weisbach, a 4-5 cm en
        # laterales cuya presión varía 0.4-1.8 m. El caudal total coincide igual
        # con los dos métodos (2.4 % en el peor caso, cuesta arriba).
        for metodo, tolerancia in (("HW", 0.03), ("DW", 0.06)):
          for pend in (0.0, 0.01, -0.01):
            with self.subTest(metodo=metodo, pendiente=pend):
                d = detallado(ModoEmisor.EMISOR_PRESION, pend, metodo)
                e = equivalente(ModoEmisor.EMISOR_PRESION, pend, metodo)
                solver.resolver(d)
                solver.resolver(e)
                self.assertAlmostEqual(e.nodos["E"].presion, d.nodos["E99"].presion,
                                       delta=tolerancia)
                q_d = sum(n.caudal_emitido_lh for n in d.nodos.values() if n.es_consumo)
                self.assertAlmostEqual(e.nodos["E"].caudal_emitido_lh / q_d, 1.0, delta=0.03)

    def test_cuesta_abajo_la_minima_queda_a_mitad(self):
        e = equivalente(ModoEmisor.DEMANDA_FIJA, -0.01)
        res = solver.resolver(e)
        n = e.nodos["E"]
        self.assertLess(n.presion_min_lat, n.presion - 0.3)
        self.assertAlmostEqual(res.presion_min, n.presion_min_lat)

    @unittest.skipUnless(HAY_MOTOR, "sin motor EPANET")
    def test_con_epanet(self):
        e = equivalente(ModoEmisor.DEMANDA_FIJA, 0.0)
        i = equivalente(ModoEmisor.DEMANDA_FIJA, 0.0)
        r = ep_mod.simular(e)
        self.assertTrue(r.ok, r.mensajes)
        solver.calcular_metricas(e)
        solver.resolver(i)
        self.assertAlmostEqual(e.nodos["E"].presion, i.nodos["E"].presion, delta=0.02)
        self.assertIsNotNone(e.nodos["E"].presion_min_lat)


class TestUnoEsVarios(unittest.TestCase):
    """El nodo equivalente cuenta como sus 100 emisores en todo lo demás."""

    @classmethod
    def setUpClass(cls):
        cls.red = equivalente(ModoEmisor.EMISOR_PRESION, 0.0)
        solver.resolver(cls.red)

    def test_porcentaje_y_caudal_de_un_emisor(self):
        n = self.red.nodos["E"]
        self.assertAlmostEqual(em.caudal_por_emisor_lh(n), n.caudal_emitido_lh / 100)
        fila = tb.filas_emisores(self.red)[0]
        self.assertEqual(fila["n"], 100)
        self.assertAlmostEqual(fila["q_lh"], n.caudal_emitido_lh / 100)
        self.assertAlmostEqual(fila["pct"], 100 * em.caudal_por_emisor_lh(n) / NC.q_nom_lh, delta=0.01)

    def test_cuenta_y_uniformidad(self):
        self.assertEqual(tb.resumen_sectores(self.red)[0]["emisores"], 100)
        u = em.uniformidad_emision(self.red)
        self.assertEqual(u.emisores, 100)
        self.assertAlmostEqual(u.q_med_lh, em.caudal_por_emisor_lh(self.red.nodos["E"]))

    def test_metrado_cuenta_los_emisores(self):
        m = metrado_mod.calcular(self.red, accesorios=False)
        emisores = [p for p in m.partidas if p.categoria == "Emisor"]
        self.assertEqual(sum(p.cantidad for p in emisores), 100)


class TestGenerador(unittest.TestCase):

    def test_un_tramo_por_lateral_con_su_factor(self):
        import test_generadores as tg
        from agroft_hidraulica.core.red import ParametrosProyecto
        from agroft_hidraulica.gui.generadores import ConfigLateral, generar_lateral

        nodos, tramos = tg._capas()
        cfg = ConfigLateral(emisor=NC, separacion=1.0, equivalente=True, tuberia=TUBO)
        res = generar_lateral(nodos, tramos, [(0, 0), (60, 0), (60, 40)], cfg,
                              catalogo_por_defecto(), ParametrosProyecto())
        emis = [f for f in nodos.features if f["tipo"] == "emisor"]
        self.assertEqual(len(emis), 1)
        self.assertEqual(emis[0]["n_emis"], 100)
        self.assertAlmostEqual(emis[0]["q_nom_lh"], 200.0)
        lat = [f for f in tramos.features if f["tipo"] == "lateral"]
        self.assertEqual(len(lat), 1)
        # por omisión Darcy-Weisbach: F con la fórmula real, no con un exponente fijo
        self.assertAlmostEqual(lat[0]["f_salidas"], hyd.factor_salidas_metodo(
            POS, POS[-1], NC.q_nom_m3s * len(POS), TUBO.di_m, "DW", TUBO.c_hw, TUBO.rug_mm),
            places=4)
        # sigue el dibujo, con su codo, hasta el último emisor
        self.assertAlmostEqual(lat[0]["longitud"], 99.5, places=2)
        self.assertEqual(len(lat[0].geometry().asPolyline()), 3)
        self.assertTrue(any("equivalente" in m for m in res.mensajes))

    def test_el_constructor_lo_lee(self):
        import test_generadores as tg
        from agroft_hidraulica.core.red import ParametrosProyecto
        from agroft_hidraulica.gis import constructor
        from agroft_hidraulica.gui.generadores import ConfigLateral, generar_lateral

        nodos, tramos = tg._capas()
        cfg = ConfigLateral(emisor=NC, separacion=1.0, equivalente=True, tuberia=TUBO)
        generar_lateral(nodos, tramos, [(0, 0), (100, 0)], cfg,
                        catalogo_por_defecto(), ParametrosProyecto())
        red, _a = constructor.construir_red(nodos, tramos, catalogo_emisores_por_defecto(),
                                            ParametrosProyecto())
        t = next(t for t in red.tramos.values() if t.tipo == TipoTramo.LATERAL)
        n = next(n for n in red.nodos.values() if n.tipo == TipoNodo.EMISOR)
        self.assertLess(t.factor_salidas, 0.5)
        self.assertEqual(n.n_emisores, 100)

    def test_agrupados_de_antes_se_cuentan_por_su_caudal(self):
        """Un proyecto anterior sin `n_emis`: el grupo se deduce del caudal."""
        import test_generadores as tg
        from agroft_hidraulica.core.red import ParametrosProyecto
        from agroft_hidraulica.gis import constructor
        from agroft_hidraulica.gui.generadores import ConfigLateral, generar_lateral

        nodos, tramos = tg._capas()
        cfg = ConfigLateral(emisor=NC, separacion=1.0, agrupar_cada=5, tuberia=TUBO)
        generar_lateral(nodos, tramos, [(0, 0), (20, 0)], cfg,
                        catalogo_por_defecto(), ParametrosProyecto())
        for f in nodos.features:
            f["n_emis"] = None
        red, _a = constructor.construir_red(nodos, tramos, catalogo_emisores_por_defecto(),
                                            ParametrosProyecto())
        grupos = [n.n_emisores for n in red.nodos.values() if n.tipo == TipoNodo.EMISOR]
        self.assertEqual(grupos, [5, 5, 5, 5])


if __name__ == "__main__":
    unittest.main(verbosity=2)
