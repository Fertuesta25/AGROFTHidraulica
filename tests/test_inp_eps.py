"""Todos los turnos en un .INP de período extendido (0.110.0)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import inp as inp_mod                       # noqa: E402
from agroft_hidraulica.core import inp_eps                              # noqa: E402
from agroft_hidraulica.core import inp_niveles as niv                   # noqa: E402
from agroft_hidraulica.core.red import ModoEmisor, Nodo, TipoNodo, TipoTramo, Tramo  # noqa: E402
from agroft_hidraulica.core.turnos import Plan, SectorRiego, Turno      # noqa: E402
from agroft_hidraulica.tests.test_subunidades_costos import (           # noqa: E402
    AC, MANGUERA, NC, pvc, subunidad)


def dos_subunidades(emisor=AC, compartido=False):
    """Dos subunidades: A cuelga de H y B de H2 (o también de H si `compartido`)."""
    red = subunidad(emisor, n_lat=2, n_em=10)
    cab = "H"
    if not compartido:
        red.add_nodo(Nodo("H2", TipoNodo.HIDRANTE, 0, 200, 100))
        red.add_tramo(Tramo("M2", TipoTramo.MATRIZ, "F", "H2", 100, tuberia=pvc('3"')))
        cab = "H2"
    anterior = cab
    for i in range(2):
        pn = f"Q{i}"
        red.add_nodo(Nodo(pn, TipoNodo.UNION, -(i + 1) * 4, 200, 100))
        t = Tramo("TQ" + pn, TipoTramo.PORTALATERAL, anterior, pn, 4, tuberia=pvc('1 1/2"'))
        t.subunidad = "B" if compartido else ""
        red.add_tramo(t)
        anterior = previo = pn
        for j in range(10):
            e = f"G{i}_{j}"
            red.add_nodo(Nodo(e, TipoNodo.EMISOR, -(i + 1) * 4, 200 + j, 100, emisor=emisor))
            red.add_tramo(Tramo("T" + e, TipoTramo.LATERAL, previo, e, 1.0, tuberia=MANGUERA))
            previo = e
    if compartido:
        for tid, t in red.tramos.items():
            if t.tipo == TipoTramo.PORTALATERAL and tid.startswith("TPP"):
                t.subunidad = "A"
    mapa = {}
    for nid in red.nodos:
        if nid.startswith(("P", "E")):
            mapa[nid] = "A"
        elif nid.startswith(("Q", "G")):
            mapa[nid] = "B"
    plan = Plan(turnos=[Turno(1, ["A"], 0.1, 1.0, 2.0, inicio_h=6.0, fin_h=8.0),
                        Turno(2, ["B"], 0.1, 1.0, 2.0, inicio_h=8.0, fin_h=10.0)],
                sectores=[SectorRiego("A"), SectorRiego("B")], hora_inicio=6.0)
    return red, plan, mapa


class TestPrograma(unittest.TestCase):
    def test_patrones_y_tiempos(self):
        red, plan, mapa = dos_subunidades()
        prog = inp_eps.programa(red, plan, mapa)
        self.assertEqual(prog.duracion_min, 240)
        self.assertEqual(prog.paso_patron_min, 120)        # un paso por turno
        self.assertEqual(prog.patrones["TURNO1"], [1.0, 0.0, 0.0])
        self.assertEqual(prog.patrones["TURNO2"], [0.0, 1.0, 0.0])
        self.assertEqual(prog.demandas["E0_0"][0][1], "TURNO1")
        self.assertEqual(prog.demandas["G0_0"][0][1], "TURNO2")
        self.assertIn("2 turnos desde las 6:00", prog.avisos[0])

    def test_matriz_reducida(self):
        red, plan, mapa = dos_subunidades()
        r, _ = niv.reducir(red, niv.MATRIZ, calculado=False)
        prog = inp_eps.programa(r, plan, mapa)
        self.assertEqual(set(prog.demandas), {"H", "H2"})
        (qa, pa), = prog.demandas["H"]
        self.assertEqual(pa, "TURNO1")
        self.assertAlmostEqual(qa, 20 * AC.q_nom_m3s * 1000)

    def test_hidrante_compartido_por_dos_turnos(self):
        red, plan, mapa = dos_subunidades(compartido=True)
        r, _ = niv.reducir(red, niv.MATRIZ, calculado=False)
        prog = inp_eps.programa(r, plan, mapa)
        self.assertEqual(sorted(p for _q, p in prog.demandas["H"]), ["TURNO1", "TURNO2"])
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "x.inp")
            inp_mod.escribir_inp(r, ruta, eps=prog)
            texto = open(ruta, encoding="utf8").read()
        dem = texto.split("[DEMANDS]")[1].split("[")[0]
        self.assertIn("TURNO1", dem)
        self.assertIn("TURNO2", dem)

    def test_escribe_tiempos_y_patrones(self):
        red, plan, mapa = dos_subunidades()
        r, _ = niv.reducir(red, niv.PORTALATERALES, calculado=False)
        prog = inp_eps.programa(r, plan, mapa)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "x.inp")
            avisos = inp_mod.escribir_inp(r, ruta, eps=prog)
            texto = open(ruta, encoding="utf8").read()
        tiempos = texto.split("[TIMES]")[1].split("[")[0]
        self.assertIn("Duration           2:00", tiempos)   # hasta el último turno, no el final
        self.assertIn("Pattern Timestep   2:00", tiempos)
        self.assertIn("Start ClockTime    6:00:00", tiempos)
        self.assertIn(" TURNO1          1 0 0", texto)
        self.assertTrue(any("Período extendido" in a for a in avisos))
        # sin período extendido, como siempre
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "y.inp")
            inp_mod.escribir_inp(r, ruta)
            self.assertIn("Duration           0", open(ruta, encoding="utf8").read())

    def test_emisores_sin_patron_van_con_controles(self):
        red, plan, mapa = dos_subunidades(emisor=NC)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        prog = inp_eps.programa(red, plan, mapa)
        self.assertFalse(any(n.startswith(("E", "G")) for n in prog.demandas))
        acciones = {(t, a, m) for t, a, m in prog.controles}
        self.assertIn(("TPP0", "abrir", 0), acciones)
        self.assertIn(("TPP0", "cerrar", 120), acciones)
        self.assertIn(("TQQ0", "cerrar", 0), acciones)
        self.assertIn(("TQQ0", "abrir", 120), acciones)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "x.inp")
            inp_mod.escribir_inp(red, ruta, eps=prog)
            texto = open(ruta, encoding="utf8").read()
        ctrl = texto.split("[CONTROLS]")[1].split("[")[0]
        self.assertIn("LINK TQQ0 OPEN AT TIME 2:00", ctrl)
        self.assertIn("LINK TPP0 CLOSED AT TIME 2:00", ctrl)

    def test_bomba_parada_entre_turnos(self):
        """Sin consumo EPANET no equilibra la bomba: en el hueco se para."""
        from agroft_hidraulica.core.bomba import CurvaBomba

        red, plan, mapa = dos_subunidades()
        m = red.tramos["M"]
        m.tipo = TipoTramo.BOMBA
        m.bomba = CurvaBomba([(0.0, 60.0), (0.002, 55.0), (0.004, 40.0)])
        red.nodos["F"].carga_fija = 100.0
        plan.turnos[1].inicio_h, plan.turnos[1].fin_h = 9.0, 11.0      # hora libre de 8 a 9
        prog = inp_eps.programa(red, plan, mapa)
        self.assertEqual(prog.paso_patron_min, 60)
        self.assertIn(("M", "cerrar", 120), prog.controles)
        self.assertIn(("M", "abrir", 180), prog.controles)
        self.assertEqual(prog.duracion_calculo_min, 240)
        self.assertTrue(any("sin riego" in a for a in prog.avisos))

    def test_redondeo_al_minuto(self):
        red, plan, mapa = dos_subunidades()
        plan.turnos[0].fin_h = plan.turnos[1].inicio_h = 6.0 + 201.16 / 60
        plan.turnos[1].fin_h = 6.0 + 2 * 201.16 / 60
        plan.turnos[0].duracion_h = plan.turnos[1].duracion_h = 201.16 / 60
        prog = inp_eps.programa(red, plan, mapa)
        self.assertEqual(prog.paso_patron_min, 201)
        # cuatro turnos seguidos como los de la uva: 0, 201, 402, 603, 804
        plan.turnos += [Turno(3, [], 0.1, 1.0, 201.16 / 60, inicio_h=6.0 + 2 * 201.16 / 60,
                              fin_h=6.0 + 3 * 201.16 / 60),
                        Turno(4, [], 0.1, 1.0, 201.16 / 60, inicio_h=6.0 + 3 * 201.16 / 60,
                              fin_h=6.0 + 4 * 201.16 / 60)]
        prog = inp_eps.programa(red, plan, mapa)
        self.assertEqual(prog.paso_patron_min, 201)
        self.assertEqual(prog.duracion_min, 804)
        self.assertTrue(any("redondearon" in a for a in prog.avisos))

    def test_nombre(self):
        try:
            from agroft_hidraulica.gui.dialogo_exportar_inp import TODOS, nombre_sugerido
        except Exception:  # noqa: BLE001
            self.skipTest("sin Qt")
        self.assertEqual(nombre_sugerido("red", niv.MATRIZ, TODOS), "red_matriz_turnos.inp")


if __name__ == "__main__":
    unittest.main()
