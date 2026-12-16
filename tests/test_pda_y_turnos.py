"""PDA con la presión de cada emisor, ADT por turno y selección de bomba.

    python3 tests/test_pda_y_turnos.py

El PDA por emisor se contrasta con el solver interno, que ya resolvía cada
emisor con su propia ley: los dos tienen que dar lo mismo en una red
ramificada. La selección de bomba se comprueba contra el catálogo Pedrollo.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from core import adt as adt_mod                        # noqa: E402
from core import bomba as bomba_mod                    # noqa: E402
from core import bombas_pedrollo                       # noqa: E402
from core import epanet as ep_mod                      # noqa: E402
from core import memoria as mem                        # noqa: E402
from core import solver as solver_mod                  # noqa: E402
from core.catalogo import catalogo_emisores_por_defecto, catalogo_por_defecto  # noqa: E402
from core.red import (                                 # noqa: E402
    ModoEmisor,
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

CAT = catalogo_emisores_por_defecto()
AC = CAT.buscar("Gotero AC 2 L/h")                     # autocompensante, mínimo 7 m
AC_ALTO = AC.__class__(**{**AC.__dict__, "nombre": "AC 12 m", "p_min_mca": 12.0})
MICRO = next(e for e in CAT.emisores if e.tipo == "microaspersor")   # mínimo 10 m
LATERAL = min(catalogo_por_defecto().por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.6))
HAY_MOTOR = ep_mod.detectar_motor().disponible


def dos_laterales(carga, em_a=AC, em_b=MICRO, n=20, modelo="PDA"):
    r = Red(parametros=ParametrosProyecto())
    r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    r.parametros.modelo_demanda = modelo
    r.parametros.incluir_perdidas_locales = False
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=carga))
    for lado, em in (("A", em_a), ("B", em_b)):
        ant = "F"
        for i in range(1, n + 1):
            nid = f"{lado}{i}"
            r.add_nodo(Nodo(nid, TipoNodo.EMISOR, i, 0 if lado == "A" else 5, 100, emisor=em))
            r.add_tramo(Tramo("T" + nid, TipoTramo.LATERAL, ant, nid, 1.0, tuberia=LATERAL))
            ant = nid
    return r


class TestPdaPorEmisor(unittest.TestCase):

    def test_detecta_minimos_distintos(self):
        self.assertEqual(ep_mod.presiones_minimas_distintas(dos_laterales(120)), [7.0, 10.0])
        self.assertEqual(ep_mod.presiones_minimas_distintas(dos_laterales(120, em_b=AC)), [])

    def test_ley_de_cada_consumo(self):
        n = Nodo("E", TipoNodo.EMISOR, 0, 0, 0, emisor=AC)
        self.assertAlmostEqual(ep_mod._caudal_segun_presion(n, 15, 7) * 3.6e6, 2.0)
        self.assertAlmostEqual(ep_mod._caudal_segun_presion(n, 3.5, 7) * 3.6e6,
                               2.0 * (3.5 / 7) ** 0.5)
        self.assertEqual(ep_mod._caudal_segun_presion(n, -1, 7), 0.0)
        h = Nodo("H", TipoNodo.HIDRANTE, 0, 0, 0, demanda_m3s=0.01, presion_requerida=20)
        self.assertAlmostEqual(ep_mod._caudal_segun_presion(h, 5, 7), 0.01 * 0.5)
        self.assertAlmostEqual(ep_mod._caudal_segun_presion(h, 25, 7), 0.01)

    @unittest.skipUnless(HAY_MOTOR, "sin motor EPANET")
    def test_coincide_con_el_solver_interno(self):
        for carga in (130.0, 110.0, 104.0):
            with self.subTest(carga=carga):
                e = dos_laterales(carga)
                res = ep_mod.simular(e)
                self.assertTrue(res.ok, res.mensajes)
                self.assertTrue(any("presión mínima de cada emisor" in m for m in res.mensajes))
                i = dos_laterales(carga)
                solver_mod.resolver(i)
                for nid, n in e.nodos.items():
                    if n.es_consumo:
                        self.assertAlmostEqual(n.caudal_emitido_lh,
                                               i.nodos[nid].caudal_emitido_lh, delta=0.01)
                        self.assertAlmostEqual(n.presion, i.nodos[nid].presion, delta=0.01)

    @unittest.skipUnless(HAY_MOTOR, "sin motor EPANET")
    def test_cada_autocompensante_con_su_minimo(self):
        """Con una presión de 9 m, el de 7 m regula y el de 12 m ya no."""
        red = dos_laterales(109.3, em_a=AC, em_b=AC_ALTO, n=1)
        self.assertTrue(ep_mod.simular(red).ok)
        self.assertAlmostEqual(red.nodos["A1"].caudal_emitido_lh, 2.0, places=3)
        self.assertLess(red.nodos["B1"].caudal_emitido_lh, 1.9)

    @unittest.skipUnless(HAY_MOTOR, "sin motor EPANET")
    def test_con_un_solo_minimo_usa_el_pda_de_epanet(self):
        res = ep_mod.simular(dos_laterales(120, em_b=AC))
        self.assertTrue(res.ok)
        self.assertFalse(any("presión mínima de cada emisor" in m for m in res.mensajes))

    @unittest.skipUnless(HAY_MOTOR, "sin motor EPANET")
    def test_en_dda_no_se_itera(self):
        res = ep_mod.simular(dos_laterales(120, modelo="DDA"))
        self.assertFalse(any("presión mínima de cada emisor" in m for m in res.mensajes))


def turno(carga, n=20):
    red = dos_laterales(carga, em_b=AC, n=n, modelo="auto")
    solver_mod.resolver(red)
    return red


class TestAdtPorTurno(unittest.TestCase):

    def test_manda_el_de_mayor_potencia(self):
        lista = adt_mod.adt_por_turno([(1, turno(120, n=10)), (2, turno(120, n=30))])
        self.assertEqual(len(lista), 2)
        numero, res = adt_mod.turno_de_diseno(lista)
        self.assertEqual(numero, 2)
        self.assertEqual(res.caudal_m3s, max(r.caudal_m3s for _n, r in lista))

    def test_sin_turnos_no_hay_diseno(self):
        self.assertIsNone(adt_mod.turno_de_diseno([]))

    def test_el_texto_marca_el_de_diseno(self):
        lista = adt_mod.adt_por_turno([(1, turno(120, n=10)), (2, turno(120, n=30))])
        texto = adt_mod.texto_turnos(lista, 2)
        self.assertIn("T2", texto)
        self.assertIn("<- diseño", texto)
        self.assertIn("hasta", texto)

    def test_la_memoria_lleva_la_tabla(self):
        lista = adt_mod.adt_por_turno([(1, turno(120, n=10)), (2, turno(120, n=30))])
        red = turno(120, n=30)
        html = mem.componer(mem.DatosMemoria(
            red=red, res_adt=lista[1][1], adt_turnos=lista, turno_diseno=2))
        self.assertIn("ADT por turno", html)
        self.assertIn("T2 (diseño)", html)


class TestSeleccionDeBomba(unittest.TestCase):

    def sistemas(self):
        return [bomba_mod.Sistema("T1", 40.0, 0.008, 25.0),
                bomba_mod.Sistema("T2", 35.0, 0.010, 22.0)]

    def test_todas_cumplen_en_todos_los_turnos(self):
        candidatas = bomba_mod.seleccionar_bombas(bombas_pedrollo.curvas(), self.sistemas())
        self.assertTrue(candidatas)
        for c in candidatas:
            self.assertGreaterEqual(c.peor_desvio, bomba_mod.TOLERANCIA_CORTA)
            self.assertLessEqual(c.mayor_desvio, bomba_mod.TOLERANCIA_HOLGADA)
            self.assertEqual([e for e, _pf in c.puntos], ["T1", "T2"])
            for _e, pf in c.puntos:
                self.assertIsNone(bomba_mod.motor_suficiente(c.curva, pf.caudal_m3s,
                                                             pf.altura_m))

    def test_ordenadas_por_potencia(self):
        candidatas = bomba_mod.seleccionar_bombas(bombas_pedrollo.curvas(), self.sistemas())
        potencias = [c.curva.potencia_kw for c in candidatas]
        self.assertEqual(potencias, sorted(potencias))

    def test_un_imposible_no_da_ninguna_y_lo_explica(self):
        imposible = [bomba_mod.Sistema("T1", 400.0, 0.5, 300.0)]
        self.assertEqual(bomba_mod.seleccionar_bombas(bombas_pedrollo.curvas(), imposible), [])
        self.assertIn("Ninguna", bomba_mod.texto_seleccion([]))

    def test_texto(self):
        texto = bomba_mod.texto_seleccion(
            bomba_mod.seleccionar_bombas(bombas_pedrollo.curvas(), self.sistemas()), "Pedrollo")
        self.assertIn("BOMBAS QUE SIRVEN (Pedrollo)", texto)
        self.assertIn("F ", texto)


if __name__ == "__main__":
    unittest.main(verbosity=2)
