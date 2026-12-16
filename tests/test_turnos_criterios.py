"""0.108: agrupar los turnos por presión parecida, por ramal o repartidos entre ramales."""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import turnos as tn                    # noqa: E402
from agroft_hidraulica.core.red import Nodo, Red, TipoNodo, TipoTramo, Tramo  # noqa: E402

try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv       # noqa: E402
except ImportError:                                               # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                                  # noqa: E402


def red_en_t():
    """Como el «Proyecto_ejemplo»: R → C0 → P01, de donde salen la matriz oeste
    (C2, C3… con P02…P05) y la este (C9 → P06, C7… con P07…P10). De cada
    hidrante, un portalateral con un emisor; S1 cuelga de P01. Las del este
    están 8 m más altas."""
    r = Red()
    r.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 200, 0, carga_fija=50))
    r.add_nodo(Nodo("P01", TipoNodo.HIDRANTE, 0, 0, 0))
    r.add_tramo(Tramo("C0", TipoTramo.MATRIZ, "R", "P01", 200))
    previo = "P01"
    for i in range(2, 6):
        r.add_nodo(Nodo(f"P0{i}", TipoNodo.HIDRANTE, 0, -100 * (i - 1), 0))
        r.add_tramo(Tramo(f"C{i}", TipoTramo.MATRIZ, previo, f"P0{i}", 100))
        previo = f"P0{i}"
    r.add_nodo(Nodo("P06", TipoNodo.HIDRANTE, 100, 0, 8))
    r.add_tramo(Tramo("C9", TipoTramo.MATRIZ, "P01", "P06", 100))
    previo = "P06"
    for i in range(7, 11):
        nid = f"P{i:02d}"
        r.add_nodo(Nodo(nid, TipoNodo.HIDRANTE, 100, -100 * (i - 6), 8))
        r.add_tramo(Tramo(f"E{i}", TipoTramo.MATRIZ, previo, nid, 100))
        previo = nid
    sectores = []
    for i in range(1, 11):
        h = f"P{i:02d}"
        x, y, z = r.nodos[h].x, r.nodos[h].y, r.nodos[h].cota
        r.add_nodo(Nodo(f"U{i}", TipoNodo.UNION, x + 1, y, z))
        r.add_nodo(Nodo(f"G{i}", TipoNodo.EMISOR, x + 20, y, z))
        r.add_tramo(Tramo(f"M{i}", TipoTramo.PORTALATERAL, h, f"U{i}", 1))
        r.add_tramo(Tramo(f"L{i}", TipoTramo.LATERAL, f"U{i}", f"G{i}", 19))
        sectores.append(tn.SectorRiego(id=f"S{i}", nombre=f"S{i}", caudal_ls=3.4,
                                       tiempo_h=1.8, emisores=[f"G{i}"], orden=i))
    return r, sectores


class Caracterizar(unittest.TestCase):

    def test_exigencia_y_ramal(self):
        r, ss = red_en_t()
        self.assertEqual(tn.caracterizar(r, ss), 10)
        por = {s.id: s for s in ss}
        self.assertEqual(por["S1"].ramal, tn.TRONCO)
        self.assertEqual({por[f"S{i}"].ramal for i in range(2, 6)}, {"C2"})
        self.assertEqual({por[f"S{i}"].ramal for i in range(6, 11)}, {"C9"})
        self.assertAlmostEqual(por["S1"].exigencia, 0.015 * 200)
        self.assertAlmostEqual(por["S5"].exigencia, 0.015 * 600)
        self.assertAlmostEqual(por["S10"].exigencia, 8 + 0.015 * 700)
        self.assertTrue(tn.hay_ramales(ss))

    def test_conduccion_sin_division_no_tiene_ramales(self):
        r, ss = red_en_t()
        ss = [s for s in ss if s.id in ("S1", "S2", "S3")]
        tn.caracterizar(r, ss)
        self.assertFalse(tn.hay_ramales(ss))
        self.assertEqual({s.ramal for s in ss}, {tn.TRONCO})


class Criterios(unittest.TestCase):

    def plan(self, criterio, n=5):
        r, ss = red_en_t()
        tn.caracterizar(r, ss)
        plan = tn.planificar(ss, turnos_fijos=n, jornada=18.0, criterio=criterio)
        return plan, {s.id: s for s in ss}

    def test_todos_con_el_mismo_numero_y_todas_las_unidades(self):
        for c in tn.CRITERIOS_REPARTO:
            with self.subTest(criterio=c):
                plan, _ = self.plan(c)
                self.assertEqual(len(plan.turnos), 5)
                self.assertEqual(sorted(x for t in plan.turnos for x in t.sectores),
                                 sorted(f"S{i}" for i in range(1, 11)))
                caudales = [t.caudal_ls for t in plan.turnos]
                self.assertAlmostEqual(max(caudales), 6.8)

    def test_presion_parecida(self):
        plan, por = self.plan(tn.CRITERIO_PRESION)
        rango = max(max(por[x].exigencia for x in t.sectores)
                    - min(por[x].exigencia for x in t.sectores) for t in plan.turnos)
        base, _ = self.plan(tn.CRITERIO_CAUDAL)
        rango_base = max(max(por[x].exigencia for x in t.sectores)
                         - min(por[x].exigencia for x in t.sectores) for t in base.turnos)
        self.assertLess(rango, rango_base)
        self.assertLessEqual(rango, 3.5 + 1e-9)       # el par 9 m y 12.5 m, el único que cruza

    def test_un_turno_por_ramal(self):
        plan, por = self.plan(tn.CRITERIO_POR_RAMAL)
        mezclados = [t for t in plan.turnos
                     if len({por[x].ramal for x in t.sectores} - {tn.TRONCO}) > 1]
        self.assertLessEqual(len(mezclados), 1)

    def test_repartir_entre_ramales(self):
        plan, por = self.plan(tn.CRITERIO_ENTRE_RAMALES)
        for t in plan.turnos:
            ramales = [por[x].ramal for x in t.sectores if por[x].ramal != tn.TRONCO]
            with self.subTest(turno=t.numero):
                self.assertEqual(len(ramales), len(set(ramales)), "dos del mismo ramal")

    def test_sin_turnos_fijos_mismo_numero_que_por_caudal(self):
        r, ss = red_en_t()
        tn.caracterizar(r, ss)
        n = len(tn.planificar(ss, caudal_max=7.0).turnos)
        for c in tn.CRITERIOS_REPARTO:
            self.assertEqual(len(tn.planificar(ss, caudal_max=7.0, criterio=c).turnos), n)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class EnLaVentana(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, _p, _i = cv._preparar_entorno()

    def test_combo_y_columnas(self):
        from agroft_hidraulica.gui.dialogo_turnos import COL_TURNO, COLUMNAS, DialogoTurnos

        r, ss = red_en_t()
        tn.caracterizar(r, ss)
        d = DialogoTurnos(None, ss, caudal_max=7.0, jornada=18.0)
        try:
            self.assertEqual(COLUMNAS[COL_TURNO], "Turno")
            self.assertEqual(d.tabla.item(9, 6).text(), "C9")
            d.cmb_criterio.setCurrentIndex(d.cmb_criterio.findData(tn.CRITERIO_PRESION))
            self.assertIn("Presión parecida", d.lbl_resumen.text())
            d.cmb_criterio.setCurrentIndex(d.cmb_criterio.findData(tn.CRITERIO_ENTRE_RAMALES))
            self.assertIn("Repartir entre ramales", d.lbl_resumen.text())
            d.chk_en_orden.setChecked(True)
            self.assertFalse(d.cmb_criterio.isEnabled())
        finally:
            d.deleteLater()

    def test_sin_ramales_se_desactivan(self):
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        r, ss = red_en_t()
        ss = ss[:3]
        tn.caracterizar(r, ss)
        d = DialogoTurnos(None, ss, caudal_max=7.0, jornada=18.0)
        try:
            i = d.cmb_criterio.findData(tn.CRITERIO_POR_RAMAL)
            self.assertFalse(d.cmb_criterio.model().item(i).isEnabled())
        finally:
            d.deleteLater()


if __name__ == "__main__":
    unittest.main()
