"""Pérdidas en las subunidades y redimensionar la terciaria ya dibujada.

    python3 tests/test_terciaria.py

Lo de core se prueba sin Qt sobre la subunidad de `test_subunidades_costos`;
el diálogo y la herramienta, sobre PyQt real con el entorno simulado de
`test_ciclo_vida`.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
    from agroft_hidraulica.tests import test_subunidades_costos as tsc  # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402
    import test_subunidades_costos as tsc                     # noqa: E402

from agroft_hidraulica.core import solver                     # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod      # noqa: E402
from agroft_hidraulica.core import tablas as tb               # noqa: E402
from agroft_hidraulica.core import terciaria as ter           # noqa: E402
from agroft_hidraulica.core.catalogo import catalogo_por_defecto  # noqa: E402
from agroft_hidraulica.core.red import Nodo, TipoNodo, TipoTramo, Tramo  # noqa: E402

CAT = catalogo_por_defecto()


def calculada(**kw):
    red = tsc.subunidad(**kw)
    solver.resolver(red)
    return red


class TestPerdidasEnSubunidades(unittest.TestCase):

    def test_siempre_da_las_perdidas(self):
        red = calculada(n_lat=6, n_em=60, carga=111.0, pendiente=0.01)
        s = su_mod.evaluar(red)[0]
        self.assertEqual(s.estado, su_mod.CUMPLE)
        porta = sum(abs(red.tramos[f"TPP{i}"].hf) for i in range(6))
        self.assertAlmostEqual(s.hf_portalateral, porta, places=9)
        self.assertAlmostEqual(s.dz_portalateral, 0.0)
        # el lateral peor: el que más pierde, hasta su emisor más alejado
        lat = [sum(abs(red.tramos[f"TE{i}_{j}"].hf) for j in range(60)) for i in range(6)]
        self.assertAlmostEqual(s.hf_lateral, max(lat), places=9)
        self.assertAlmostEqual(s.dz_lateral, 0.01 * 59.5, places=6)
        self.assertTrue(s.lateral_critico.startswith("P"))
        self.assertTrue(any("Lateral más desfavorable" in n for n in s.notas))

    def test_tabla_y_html(self):
        red = calculada(n_em=30, carga=111.0)
        subs = su_mod.evaluar(red)
        fila = tb.filas_subunidades(subs)[0]
        self.assertIsNotNone(fila["hf_lat"])
        self.assertIsNotNone(fila["hf_port"])
        claves = {c.clave for c in tb.COLUMNAS_SUBUNIDADES}
        self.assertTrue({"hf_lat", "dz_lat", "hf_port", "dz_port"} <= claves)
        self.assertIn("hf portalateral (m)", su_mod.tabla_html(subs))

    def test_sin_calcular_no_inventa(self):
        s = su_mod.evaluar(tsc.subunidad(n_em=5))[0]
        self.assertIsNone(s.hf_lateral)
        self.assertIsNone(s.hf_portalateral)


class TestExtraer(unittest.TestCase):

    def test_desde_cualquier_tramo(self):
        red = calculada(n_lat=6, n_em=10)
        for tid in ("TPP0", "TPP3", "TPP5"):
            t, error = ter.extraer(red, tid)
            self.assertEqual(error, "")
            self.assertEqual(t.cabecera, "H")
            self.assertEqual(t.tramos, [f"TPP{i}" for i in range(6)])
        # caudal: 10 emisores por salida
        q1 = tsc.NC.q_nom_m3s * 10
        self.assertAlmostEqual(t.segmentos[0].caudal_m3s, 6 * q1)
        self.assertAlmostEqual(t.segmentos[-1].caudal_m3s, q1)
        self.assertEqual(t.n_emisores, 60)
        self.assertEqual(t.emisor.nombre, tsc.NC.nombre)
        self.assertAlmostEqual(t.longitud, 24.0)

    def test_no_es_portalateral(self):
        red = calculada(n_lat=2, n_em=3)
        t, error = ter.extraer(red, "M")
        self.assertIsNone(t)
        self.assertIn("no portalateral", error)
        self.assertIsNone(ter.extraer(red, "nada")[0])

    def test_se_bifurca(self):
        red = calculada(n_lat=4, n_em=5)
        red.add_nodo(Nodo("R1", TipoNodo.UNION, 8, 96, 100))
        red.add_tramo(Tramo("TR1", TipoTramo.PORTALATERAL, "P1", "R1", 4,
                            tuberia=tsc.pvc('1 1/2"')))
        red.add_nodo(Nodo("RE", TipoNodo.EMISOR, 8, 95, 100, emisor=tsc.NC))
        red.add_tramo(Tramo("TRE", TipoTramo.LATERAL, "R1", "RE", 1, tuberia=tsc.MANGUERA))
        t, _ = ter.extraer(red, "TPP0")
        self.assertEqual(t.tramos, ["TPP0", "TPP1"])
        self.assertIn("TR1", t.ramas)
        self.assertTrue(any("se bifurca" in a for a in t.avisos))
        # el caudal de la rama cuenta aguas arriba
        q = tsc.NC.q_nom_m3s
        self.assertAlmostEqual(t.segmentos[0].caudal_m3s, (4 * 5 + 1) * q)

    def test_carga_admisible_es_la_parte_del_portalateral(self):
        red = calculada(n_lat=3, n_em=5)
        t, _ = ter.extraer(red, "TPP1")
        adm = ter.carga_admisible(t, red.parametros)
        self.assertAlmostEqual(adm, 0.45 * 0.2 * tsc.NC.p_nom_mca)


class TestRedimensionar(unittest.TestCase):

    def setUp(self):
        self.red = calculada(n_lat=8, n_em=60)
        self.t, _ = ter.extraer(self.red, "TPP0")
        self.p = self.red.parametros

    def test_telescopico_y_unico_cumplen(self):
        for telescopico in (True, False):
            res = ter.proponer(self.t, CAT, 1.5, self.p, material="PVC", pn_bar=10.0,
                               telescopico=telescopico)
            self.assertTrue(res.ok, res.mensajes)
            self.assertLessEqual(res.dh_total, 1.5 + 1e-9)
            if not telescopico:
                self.assertEqual(res.n_diametros, 1)

    def test_telescopico_no_crece_aguas_abajo(self):
        res = ter.proponer(self.t, CAT, 0.6, self.p, material="PVC", pn_bar=10.0)
        self.assertTrue(res.ok, res.mensajes)
        dis = [tub.di_mm for _s, tub in res.asignacion]
        self.assertEqual(dis, sorted(dis, reverse=True))

    def test_evaluar_una_eleccion_a_mano(self):
        chica = min(CAT.filtrar("PVC", 10.0), key=lambda t: t.di_mm)
        res = ter.evaluar(self.t, [chica] * len(self.t.segmentos), 0.0001, self.p)
        self.assertFalse(res.ok)
        self.assertTrue(any("admisibles" in m or "Velocidad" in m for m in res.mensajes))
        actual = ter.evaluar(self.t, self.t.actuales, 50.0, self.p)
        self.assertTrue(actual.ok)
        self.assertEqual(ter.cambios(self.t, self.t.actuales), {})

    def test_cambios_solo_lo_distinto(self):
        otra = next(t for t in CAT.filtrar("PVC", 10.0) if t.nominal == '2"')
        nuevas = list(self.t.actuales)
        nuevas[0] = otra
        self.assertEqual(list(ter.cambios(self.t, nuevas)), ["TPP0"])


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestInterfaz(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.Proyecto.instance().entradas.clear()
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.panel = self.plugin.panel

    def tearDown(self):
        self.plugin.unload()

    def _dialogo(self, **kw):
        from agroft_hidraulica.gui.dialogo_terciaria import DialogoTerciaria

        red = calculada(**({"n_lat": 8, "n_em": 60} | kw))
        t, _ = ter.extraer(red, "TPP3")
        return DialogoTerciaria(None, t, CAT, red.parametros), t

    def test_abre_con_lo_que_tiene(self):
        d, t = self._dialogo()
        self.assertEqual(d.tabla.rowCount(), len(t.tramos))
        self.assertEqual([x.nominal for x in d.tuberias()], ['1 1/2"'] * 8)
        self.assertFalse(d.btn_ok.isEnabled())       # nada que aplicar todavía
        self.assertEqual(d.material(), "PVC")
        self.assertIn("m admisibles", d.lbl_resumen.text())

    def test_telescopico_y_a_mano(self):
        d, t = self._dialogo()
        d.spn_adm.setValue(0.6)
        self.assertTrue(d.proponer(True))
        self.assertTrue(d.resultado.ok, d.lbl_resumen.text())
        self.assertTrue(d.btn_ok.isEnabled())
        propuesto = d.tuberias()
        # cambiar una fila a mano: el último tramo, a la mayor de la lista
        combo = d._combos[-1]
        combo.setCurrentIndex(combo.count() - 1)
        self.assertNotEqual(d.tuberias()[-1], propuesto[-1])
        self.assertIn("crece aguas abajo", d.lbl_resumen.text())
        self.assertIn(t.tramos[-1], d.cambios())

    def test_unico(self):
        d, _t = self._dialogo()
        d.spn_adm.setValue(1.5)
        self.assertTrue(d.proponer(False))
        self.assertEqual(len({x.nominal for x in d.tuberias()}), 1)

    def test_imposible_lo_dice(self):
        """Un portalateral cuesta arriba: el desnivel ya se come la carga."""
        from agroft_hidraulica.gui.dialogo_terciaria import DialogoTerciaria

        red = calculada(n_lat=8, n_em=60)
        for i in range(8):
            red.nodos[f"P{i}"].cota += 0.5 * (i + 1)
        t, _ = ter.extraer(red, "TPP3")
        d = DialogoTerciaria(None, t, CAT, red.parametros)
        d.spn_adm.setValue(1.0)
        self.assertFalse(d.proponer(True))
        self.assertIn("desnivel", d.lbl_resumen.text())

    def test_herramienta_en_la_barra(self):
        from agroft_hidraulica.gui.herramientas import HerramientaSenalar

        self.assertEqual(self.plugin.DESPACHO["terciaria"], "activar_terciaria")
        capa = type("C", (), {})()
        self.plugin._asegurar_capas = lambda: True
        self.plugin.capa_nodos = self.plugin.capa_tramos = capa
        try:
            self.plugin.despachar("terciaria")
            self.assertIsInstance(self.plugin.herramienta, HerramientaSenalar)
        finally:
            self.plugin.capa_nodos = self.plugin.capa_tramos = None

    def test_aplicar_escribe_en_la_capa(self):
        """El clic arma la terciaria, abre el diálogo y escribe lo que cambia."""
        from agroft_hidraulica.acciones import edicion as ed_acc

        red = calculada(n_lat=4, n_em=20)
        otra = next(t for t in CAT.filtrar("PVC", 10.0) if t.nominal == '2"')
        escritos = []

        class Falso:
            def __init__(self, _padre, terciaria, *_a, **_k):
                self.t = terciaria
                self.resultado = None

            def exec(self):
                return True

            def cambios(self):
                return {tid: otra for tid in self.t.tramos[:2]}

        p = self.plugin
        p._construir_red_laxa = lambda: red
        p._tramo_en = lambda x, y: (None, "TPP2")
        p.capa_tramos = object()
        original_d, original_w = ed_acc.DialogoTerciaria, ed_acc.res_mod.escribir_tuberias
        ed_acc.DialogoTerciaria = Falso
        ed_acc.res_mod.escribir_tuberias = lambda capa, cambios: escritos.append(cambios) or len(cambios)
        try:
            p._al_señalar_terciaria(0.0, 0.0)
        finally:
            ed_acc.DialogoTerciaria = original_d
            ed_acc.res_mod.escribir_tuberias = original_w
            p.capa_tramos = None
        self.assertEqual(list(escritos[0]), ["TPP0", "TPP1"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
