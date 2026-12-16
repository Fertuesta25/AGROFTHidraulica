"""Cuadros de programación de riego y diseño hidráulico del plano (0.109.0)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import cuadros_plano as cp                 # noqa: E402
from agroft_hidraulica.core import plano as plano_mod                  # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod               # noqa: E402
from agroft_hidraulica.core import hidraulica as hyd                   # noqa: E402
from agroft_hidraulica.core.turnos import Plan, SectorRiego, Turno     # noqa: E402
from agroft_hidraulica.tests.test_subunidades_costos import AC, subunidad  # noqa: E402
from agroft_hidraulica.core import solver                              # noqa: E402


def plan_poster():
    """Tres turnos como el póster: 20 ha, 14.61 h en total."""
    sectores = [SectorRiego(f"S{i}", f"{i}", area_ha=a, caudal_ls=q)
                for i, a, q in ((1, 3.5, 9.6), (2, 3.3, 9.0), (3, 3.4, 9.3), (4, 3.2, 8.8),
                                (5, 3.3, 9.1), (6, 3.3, 9.0))]
    turnos = [Turno(1, ["S1", "S2"], 18.6, 6.8, 4.87), Turno(2, ["S3", "S4"], 18.1, 6.6, 4.87),
              Turno(3, ["S5", "S6"], 18.1, 6.6, 4.87)]
    return Plan(turnos=turnos, sectores=sectores, jornada=20)


class TestProgramacion(unittest.TestCase):
    def test_turnos_y_totales(self):
        prog = cp.programacion(plan_poster(), "Palto", "Supernet LR")
        self.assertEqual(len(prog.turnos), 3)
        self.assertEqual([u.nombre for u in prog.turnos[0].unidades], ["1", "2"])
        self.assertAlmostEqual(prog.area_ha, 20.0)
        self.assertAlmostEqual(prog.horas, 14.61)
        t = prog.turnos[0]
        self.assertAlmostEqual(t.velocidad, 18.6 * 3.6 / 6.8)
        self.assertAlmostEqual(t.volumen_m3, 18.6 * 3.6 * 4.87)
        self.assertAlmostEqual(prog.volumen_m3, sum(x.volumen_m3 for x in prog.turnos))
        self.assertEqual(prog.filas, 6)

    def test_sin_turnos(self):
        self.assertIsNone(cp.programacion(None))
        self.assertIsNone(cp.programacion(Plan()))

    def test_html(self):
        prog = cp.programacion(plan_poster(), "Palto", "Supernet LR")
        h = cp.programacion_html(prog, 6.0)
        self.assertIn("Programación de riego", h)
        self.assertIn("rowspan='6'", h)                   # cultivo y emisor en todo el cuadro
        self.assertIn("<b>III</b>", h)
        self.assertIn("Total del proyecto", h)
        self.assertIn("m³/ha·día", h)
        # un trozo sin el total
        h2 = cp.programacion_html(prog, 6.0, turnos=prog.turnos[:1], con_total=False)
        self.assertNotIn("Total del proyecto", h2)
        self.assertIn("rowspan='2'", h2)

    def test_total_alineado(self):
        """La fila del total ocupa las 14 columnas del cuadro, ni una más."""
        import re

        h = cp.programacion_html(cp.programacion(plan_poster(), "Palto", "x"), 6.0)
        i = h.index("Total del proyecto")
        total = h[h.rindex("<tr>", 0, i):h.index("</tr>", i)]
        cols = sum(int(m) if m else 1 for m in re.findall(r"<td(?: colspan='(\d+)')?", total))
        self.assertEqual(cols, 14)

    def test_ciclo_de_varios_dias(self):
        plan = plan_poster()
        plan.dias = 2
        h = cp.programacion_html(cp.programacion(plan), 6.0)
        self.assertIn("por riego", h)
        self.assertNotIn("m³/ha·día", h)

    def test_nombres_escapados(self):
        plan = plan_poster()
        plan.sectores[0].nombre = "A<B"
        h = cp.programacion_html(cp.programacion(plan, "Uva & vid"), 6.0)
        self.assertIn("A&lt;B", h)
        self.assertIn("Uva &amp; vid", h)

    def test_texto_emisor(self):
        self.assertIn("autocompensado", cp.texto_emisor(AC))
        self.assertIn("L/h", cp.texto_emisor(AC))
        self.assertEqual(cp.texto_emisor(None, "X"), "X")


class TestDiseno(unittest.TestCase):
    def setUp(self):
        self.red = subunidad(AC, n_lat=6, n_em=60)
        solver.resolver(self.red)
        self.subs = su_mod.evaluar(self.red)

    def test_fila(self):
        filas = cp.diseno_hidraulico(self.red, self.subs)
        self.assertEqual(len(filas), 1)
        f = filas[0]
        su = self.subs[0]
        self.assertAlmostEqual(f.largo_lateral, max(l.longitud for l in su.laterales))
        self.assertGreater(f.largo_portalateral, 0)
        m = hyd.exponente_caudal(self.red.parametros.metodo_perdida)
        self.assertAlmostEqual(f.f_lateral, hyd.factor_christiansen(60, m))
        self.assertAlmostEqual(f.f_portalateral, hyd.factor_christiansen(6, m))
        self.assertAlmostEqual(f.q_lateral_ls, 60 * su.q_med_lh / 3600)
        self.assertAlmostEqual(f.q_portalateral_ls, su.n_emisores * su.q_med_lh / 3600)
        self.assertEqual(f.hf_lateral, su.hf_lateral)
        self.assertEqual(f.p_valvula, su.p_entrada)
        self.assertEqual(f.h_min, su.p_min)
        self.assertIsNotNone(f.p_lateral)
        self.assertEqual(f.turno, "")

    def test_turno_del_plan(self):
        su = self.subs[0]
        plan = Plan(turnos=[Turno(2, [su.id], 1.0, 2.0, 3.0)],
                    sectores=[SectorRiego(su.id, "x", area_ha=2.0)])
        f = cp.diseno_hidraulico(self.red, self.subs, plan)[0]
        self.assertEqual(f.turno, "II")
        self.assertAlmostEqual(f.area_ha, 2.0)

    def test_html(self):
        h = cp.diseno_html(cp.diseno_hidraulico(self.red, self.subs), 6.0)
        self.assertIn("Diseño hidráulico", h)
        self.assertIn("F de Christiansen", h)
        self.assertIn("P válvula", h)

    def test_vacio(self):
        self.assertEqual(cp.diseno_hidraulico(self.red, []), [])
        self.assertEqual(cp.diseno_hidraulico(self.red, None), [])


class TestUbicacion(unittest.TestCase):
    def test_romanos(self):
        self.assertEqual([cp._romano(n) for n in (1, 4, 9, 14)], ["I", "IV", "IX", "XIV"])

    def test_pocos_caben_bajo_el_mapa_grande(self):
        ub = plano_mod.ubicar_cuadros("A1", False, False, (7, 6))
        self.assertTrue(ub.en_franja)
        self.assertGreaterEqual(ub.letra, cp.LETRA_MIN)
        cajas = plano_mod.disposicion("A1", False, False, ub.alto)
        self.assertIn("cuadros", cajas)
        mapa, cu = cajas["mapa"], cajas["cuadros"]
        self.assertAlmostEqual(cu.y, mapa.y + mapa.alto + plano_mod.SEPARACION)
        self.assertLessEqual(cu.y + cu.alto, plano_mod.PAPELES["A1"][1] - plano_mod.MARGEN + 1e-6)

    def test_muchos_van_aparte(self):
        ub = plano_mod.ubicar_cuadros("A4", True, False, (60, 60))
        self.assertFalse(ub.en_franja)

    def test_franja_con_perfil_y_agronomia(self):
        sin = plano_mod.disposicion("A2", True, True)
        con = plano_mod.disposicion("A2", True, True, 40.0)
        self.assertAlmostEqual(sin["mapa"].alto - con["mapa"].alto, 40.0 + plano_mod.SEPARACION)
        # la columna agronómica baja hasta el fondo de la franja
        self.assertAlmostEqual(con["agronomia"].y + con["agronomia"].alto,
                               con["cuadros"].y + con["cuadros"].alto)
        self.assertLessEqual(con["cuadros"].y + con["cuadros"].alto, con["perfil"].y)

    def test_elegir_papel_con_cuadros(self):
        papel, e = plano_mod.elegir_papel(500, 300, cuadros=(7, 6))
        papel0, e0 = plano_mod.elegir_papel(500, 300)
        self.assertEqual(papel, papel0)
        self.assertGreaterEqual(e, e0)

    def test_partir_en_hojas(self):
        prog = cp.programacion(plan_poster())
        filas = [cp.FilaDiseno("I", f"S{i}", *([1.0] * 14)) for i in range(120)]
        hojas = cp.partir_en_hojas(prog, filas, 180.0, 6.5)
        self.assertGreater(len(hojas), 1)
        self.assertEqual(hojas[0][0][0], "programacion")
        n = sum(len(t) for h in hojas for c, t in h if c == "diseno")
        self.assertEqual(n, 120)
        renglon = 6.5 * cp.MM_POR_PT + cp.RELLENO_MM
        for h in hojas:
            alto = sum(cp.alto_mm(max(5, len(t) + 1) if c == "programacion" else len(t), 6.5)
                       for c, t in h)
            self.assertLessEqual(alto, 180.0 + len(h) * 2 + renglon)


if __name__ == "__main__":
    unittest.main()


class TestCompactos(unittest.TestCase):
    def test_nombres(self):
        self.assertEqual(cp.nombres_limpios(["S01-1", "S02-1"]), ["S01", "S02"])
        self.assertEqual(cp.nombres_limpios(["P1-1", "P1-2"]), ["P1-1", "P1-2"])
        self.assertEqual(cp.rango_nombres(["S03", "S01", "S02"]), "S01 a S03")
        self.assertEqual(cp.rango_nombres(["S01", "S05"]), "S01, S05")
        self.assertEqual(cp.rango_nombres(["S7"]), "S7")

    def test_programacion_compacta(self):
        prog = cp.programacion(plan_poster(), "Palto", "Supernet LR")
        h = cp.programacion_compacta_html(prog, 6.0)
        self.assertEqual(h.count("<b>I</b>") + h.count("<b>II</b>") + h.count("<b>III</b>"), 3)
        self.assertIn("1 a 2", h)                         # nombres numéricos
        self.assertIn("3.30–3.50", h)                     # áreas de válvula distintas
        self.assertIn("<b>Cultivo:</b> Palto", h)
        self.assertIn("Total del proyecto", h)
        rp, _rd = cp.renglones(prog, [], compacto=True)
        self.assertEqual(rp, 5)

    def test_diseno_compacto(self):
        filas = [cp.FilaDiseno("I" if i < 6 else "II", f"S{i + 1:02d}-V{i + 1:02d}", 1.5, 99.75,
                               148.95, 0.365, 0.366, 0.089, 1.7, 7.64, 0.5 + i / 10, 1.6,
                               12.0, 28.04, 14 + i / 10, 15 + i / 10) for i in range(12)]
        comunes, variables = cp.columnas_comunes(filas)
        self.assertIn("lateral de 99.8 m", comunes)
        self.assertEqual([v[0] for v in variables],
                         ["hf_portalateral", "p_lateral", "p_valvula"])
        self.assertEqual(cp.partes_diseno(filas), 2)
        h = cp.diseno_compacto_html(filas, 6.0)
        self.assertIn("Comunes a todas:", h)
        self.assertIn(">S01<", h)
        self.assertNotIn("S01-V01", h)
        self.assertEqual(cp.renglones(None, filas, True), (0, 7))
        self.assertEqual(cp.columnas(filas, True), (cp.COLUMNAS_PROG_COMPACTA, 11))
        # el compacto cabe donde el completo no
        ub_c = cp.ubicar(0, 7, 400, 300, cp.columnas(filas, True))
        self.assertTrue(ub_c.en_franja)

    def test_hojas_compactas(self):
        prog = cp.programacion(plan_poster())
        filas = [cp.FilaDiseno("I", f"S{i}", *([1.0] * 14)) for i in range(120)]
        hojas = cp.partir_en_hojas(prog, filas, 180.0, 6.5, compacto=True)
        largas = cp.partir_en_hojas(prog, filas, 180.0, 6.5, compacto=False)
        self.assertLess(len(hojas), len(largas))
        self.assertEqual(sum(len(t) for h in hojas for c, t in h if c == "diseno"), 120)


class TestMembrete(unittest.TestCase):
    def test_ida_y_vuelta(self):
        m = plano_mod.Membrete(institucion="U", curso="Riego", integrantes=["A", "B"])
        self.assertFalse(m.vacio)
        self.assertEqual(plano_mod.Membrete.de_dict(m.a_dict()), m)
        self.assertTrue(plano_mod.Membrete().vacio)
        self.assertEqual(plano_mod.Membrete.de_dict({"integrantes": "A\nB\n"}).integrantes,
                         ["A", "B"])

    def test_html(self):
        m = plano_mod.Membrete(institucion="Universidad X", escuela="Posgrado",
                               curso="Riego localizado", docente="Dr. Y",
                               integrantes=["Uno", "Dos", "Tres"])
        cab, centro, pie = plano_mod.membrete_html(m, "Uva 48 ha", "Red de riego: planta",
                                                   1000, "1 de 2", 92.0)
        self.assertIn("UNIVERSIDAD X", cab)
        self.assertIn("UVA 48 HA", cab)
        self.assertIn("Docente: Dr. Y", centro)
        self.assertIn("PLANO DEL PROYECTO", centro)
        self.assertIn("INTEGRANTES", pie)
        self.assertIn("1:1 000", pie)
        self.assertIn("1 de 2", pie)

    def test_disposicion(self):
        simple = plano_mod.disposicion("A3", True, False)
        con = plano_mod.disposicion("A3", True, False, membrete=True)
        self.assertGreater(con["cajetin"].alto, simple["cajetin"].alto)
        self.assertLess(con["leyenda"].alto, simple["leyenda"].alto)
        self.assertGreater(con["cuadro"].alto, 15)
        partes = plano_mod.partes_membrete(con["cajetin"])
        self.assertAlmostEqual(partes[-1].y + partes[-1].alto,
                               con["cajetin"].y + con["cajetin"].alto, places=6)
        t, m = plano_mod.repartir_franja(plano_mod.Caja(10, 10, 400, 60), True)
        self.assertAlmostEqual(t.ancho + m.ancho + plano_mod.SEPARACION, 400)
