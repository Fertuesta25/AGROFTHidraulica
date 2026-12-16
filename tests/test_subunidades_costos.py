"""Subunidades con tolerancia de caudal, curva q-H del fabricante y costos.

    python3 tests/test_subunidades_costos.py

Lo de core se prueba sin Qt; los diálogos, las pestañas nuevas del panel
Resultados y lo que se guarda en el proyecto, sobre PyQt real con el entorno
simulado de `test_ciclo_vida`.
"""

from __future__ import annotations

import math
import os
import sys
import unittest
from dataclasses import replace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import dimensionado as dim        # noqa: E402
from agroft_hidraulica.core import economia as eco            # noqa: E402
from agroft_hidraulica.core import epanet as ep_mod           # noqa: E402
from agroft_hidraulica.core import memoria as memoria_mod     # noqa: E402
from agroft_hidraulica.core import solver                     # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod      # noqa: E402
from agroft_hidraulica.core import tablas as tb               # noqa: E402
from agroft_hidraulica.core.catalogo import (                 # noqa: E402
    CatalogoEmisores,
    CatalogoTuberias,
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
    leer_curva,
    problemas_curva,
)
from agroft_hidraulica.core.red import (                      # noqa: E402
    ModoEmisor,
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

EMI = catalogo_emisores_por_defecto()
NC = EMI.buscar("Gotero NC 2 L/h")
AC = EMI.buscar("Gotero AC 2 L/h")
CAT = catalogo_por_defecto()
MANGUERA = min(CAT.por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.8))
PVC = CAT.filtrar("PVC", 10.0)


def pvc(nominal):
    return next(t for t in PVC if t.nominal == nominal)


#: Una curva de autocompensante como las de catálogo: arranca hacia 0.5 m,
#: regula de 7 a 40 m y por encima vuelve a subir.
CURVA_AC = ((0.5, 0.3), (3.0, 1.2), (5.0, 1.8), (7.0, 1.97), (15.0, 2.0), (40.0, 2.05),
            (50.0, 2.3))


def subunidad(emisor=NC, n_lat=6, n_em=60, carga=118.0, pendiente=0.0, modo=None):
    """Hidrante, portalateral de n_lat salidas y laterales de n_em emisores a 1 m."""
    r = Red()
    r.parametros.modo_emisor = modo or ModoEmisor.EMISOR_PRESION
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=carga))
    r.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 0, 100, 100))
    r.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "H", 100, tuberia=pvc('3"')))
    anterior = "H"
    for i in range(n_lat):
        pn = f"P{i}"
        r.add_nodo(Nodo(pn, TipoNodo.UNION, (i + 1) * 4, 100, 100))
        r.add_tramo(Tramo("TP" + pn, TipoTramo.PORTALATERAL, anterior, pn, 4,
                          tuberia=pvc('1 1/2"')))
        anterior = previo = pn
        for j in range(n_em):
            e = f"E{i}_{j}"
            r.add_nodo(Nodo(e, TipoNodo.EMISOR, (i + 1) * 4, 100 + j + 0.5,
                            100 + pendiente * (j + 0.5), emisor=emisor))
            r.add_tramo(Tramo("T" + e, TipoTramo.LATERAL, previo, e, 1.0 if j else 0.5,
                              tuberia=MANGUERA))
            previo = e
    return r


# ---------------------------------------------------------------------------
# curva q-H
# ---------------------------------------------------------------------------


class TestCurva(unittest.TestCase):

    def setUp(self):
        self.e = replace(AC, curva=CURVA_AC)

    def test_interpola_entre_los_puntos(self):
        self.assertAlmostEqual(self.e.caudal_lh(4.0), 1.5)
        self.assertAlmostEqual(self.e.caudal_lh(15.0), 2.0)

    def test_bajo_el_primer_punto_es_un_orificio(self):
        self.assertAlmostEqual(self.e.caudal_lh(0.125), 0.3 * math.sqrt(0.25))
        self.assertEqual(self.e.caudal_lh(0.0), 0.0)

    def test_sobre_el_ultimo_sigue_su_exponente(self):
        x = math.log(2.3 / 2.05) / math.log(50 / 40)
        self.assertAlmostEqual(self.e.caudal_lh(60.0), 2.3 * (60 / 50) ** x)

    def test_sin_curva_manda_la_formula(self):
        self.assertEqual(AC.caudal_lh(3.0), AC.q_nom_lh * math.sqrt(3.0 / AC.p_min_mca))
        self.assertFalse(AC.tiene_curva)

    def test_exponente_local(self):
        self.assertLess(self.e.exponente_local(), 0.05)       # regula a 15 m
        self.assertGreater(self.e.exponente_local(2.0), 0.5)  # no ha arrancado
        self.assertEqual(NC.exponente_local(), NC.x)

    def test_rango_de_regulacion(self):
        lo, hi = self.e.rango_regulacion(0.05)
        self.assertTrue(5.0 < lo < 7.0, lo)
        self.assertTrue(40.0 < hi < 45.0, hi)
        self.assertIsNone(AC.rango_regulacion())

    def test_escalar_escala_la_curva(self):
        diez = self.e.escalado(20.0)
        self.assertAlmostEqual(diez.caudal_lh(15.0), 20.0)
        self.assertAlmostEqual(diez.caudal_lh(4.0), 15.0)

    def test_va_y_vuelve_por_json_e_inmutable(self):
        cat = CatalogoEmisores("x", [self.e])
        otra = CatalogoEmisores.from_json(cat.to_json()).emisores[0]
        self.assertEqual(otra, self.e)
        self.assertIsInstance(otra.curva, tuple)
        hash(otra)
        # un catálogo de antes, sin el campo, sigue leyéndose
        viejo = cat.to_json().replace('"curva"', '"_x"').replace('"_x": [', '"curva": [')
        self.assertEqual(CatalogoEmisores.from_json(viejo).emisores[0].curva, self.e.curva)

    def test_ordena_y_descarta_basura(self):
        e = replace(AC, curva=[(7, 1.97), ("x", 1), (3, 1.2), (-1, 2), (3, 1.25)])
        self.assertEqual(e.curva, ((3.0, 1.25), (7.0, 1.97)))

    def test_leer_lo_pegado(self):
        pares, avisos = leer_curva("Presión\tCaudal\n5\t1,8\n7;1.97\n10 2\n12,5\n")
        self.assertEqual(pares[:3], [(5.0, 1.8), (7.0, 1.97), (10.0, 2.0)])
        self.assertEqual(pares[3], (12.0, 5.0))      # «12,5» en una sola columna
        self.assertTrue(avisos)

    def test_avisa_columnas_al_reves(self):
        self.assertTrue(problemas_curva([(2.0, 15.0), (1.9, 40.0), (1.8, 60.0)], 2.0))
        self.assertEqual(problemas_curva(CURVA_AC, 2.0), [])

    def test_el_solver_usa_la_curva(self):
        """Bajo su arranque el autocompensante da lo de la curva, no la raíz."""
        red = subunidad(replace(AC, curva=CURVA_AC), n_lat=1, n_em=5, carga=102.0)
        solver.resolver(red)
        e = red.nodos["E0_4"]
        self.assertAlmostEqual(e.caudal_emitido_lh, replace(AC, curva=CURVA_AC).caudal_lh(e.presion),
                               places=3)
        self.assertLess(e.caudal_emitido_lh, AC.caudal_lh(e.presion) - 0.05)

    @unittest.skipUnless(ep_mod.detectar_motor().disponible, "sin motor EPANET")
    def test_epanet_y_el_solver_coinciden_con_curva(self):
        e = replace(AC, curva=CURVA_AC)
        a = subunidad(e, n_lat=2, n_em=20, carga=104.0)
        b = subunidad(e, n_lat=2, n_em=20, carga=104.0)
        solver.resolver(a)
        res = ep_mod.simular(b)
        self.assertTrue(res.ok, res.mensajes)
        self.assertTrue(any("curva del fabricante" in m for m in res.mensajes), res.mensajes)
        for nid, n in a.nodos.items():
            if n.tipo == TipoNodo.EMISOR:
                self.assertAlmostEqual(n.caudal_emitido_lh, b.nodos[nid].caudal_emitido_lh,
                                       delta=0.01)

    def test_con_curva_el_pda_lo_hace_el_plugin(self):
        red = subunidad(replace(AC, curva=CURVA_AC), n_lat=1, n_em=3)
        self.assertEqual(ep_mod.emisores_con_curva(red), [AC.nombre])
        self.assertEqual(ep_mod.emisores_con_curva(subunidad(AC, n_lat=1, n_em=3)), [])


# ---------------------------------------------------------------------------
# subunidades
# ---------------------------------------------------------------------------


class TestSubunidades(unittest.TestCase):

    def test_identifica_por_la_cabecera(self):
        red = subunidad(n_lat=3, n_em=4)
        subs = su_mod.identificar(red)
        self.assertEqual([s.id for s in subs], ["SU-H"])
        s = subs[0]
        self.assertEqual(len(s.laterales), 3)
        self.assertEqual(len(s.nodos), 1 + 3 + 12)
        self.assertNotIn("M", s.tramos)
        self.assertEqual(s.laterales[0].n_emisores, 4)
        self.assertAlmostEqual(s.laterales[0].longitud, 3.5)

    def test_dos_hidrantes_son_dos_subunidades(self):
        red = subunidad(n_lat=2, n_em=3)
        red.add_nodo(Nodo("H2", TipoNodo.HIDRANTE, 0, 200, 100))
        red.add_tramo(Tramo("M2", TipoTramo.MATRIZ, "H", "H2", 100, tuberia=pvc('3"')))
        red.add_nodo(Nodo("Q", TipoNodo.EMISOR, 0, 201, 100, emisor=NC))
        red.add_tramo(Tramo("L2", TipoTramo.LATERAL, "H2", "Q", 1, tuberia=MANGUERA))
        self.assertEqual([s.id for s in su_mod.identificar(red)], ["SU-H", "SU-H2"])

    def test_admisible_y_reparto(self):
        red = subunidad(n_em=20)
        solver.resolver(red)
        s = su_mod.evaluar(red)[0]
        self.assertAlmostEqual(s.dh_admisible, 0.10 / 0.5 * NC.p_nom_mca)     # regla del 20 %
        self.assertAlmostEqual(s.dh_adm_lateral, 0.55 * s.dh_admisible)
        self.assertAlmostEqual(s.dh_adm_portalateral, 0.45 * s.dh_admisible)
        red.parametros.reparto_lateral = 0.7
        s = su_mod.evaluar(red)[0]
        self.assertAlmostEqual(s.dh_adm_lateral, 0.7 * s.dh_admisible)

    def test_corta_cumple_y_larga_no(self):
        red = subunidad(n_em=60, carga=111.0)
        solver.resolver(red)
        s = su_mod.evaluar(red)[0]
        self.assertEqual(s.estado, su_mod.CUMPLE, s.notas)
        red = subunidad(n_em=200, carga=111.0)
        solver.resolver(red)
        s = su_mod.evaluar(red)[0]
        self.assertEqual(s.estado, su_mod.NO_CUMPLE)
        self.assertGreater(s.qvar_pct, 10.0)
        self.assertGreater(s.dh_lateral, s.dh_adm_lateral)
        self.assertTrue(any("admite" in n for n in s.notas), s.notas)
        self.assertLess(s.lateral_max_m, s.lateral_mas_largo)
        self.assertTrue(su_mod.mensajes([s])[0].startswith("1 de 1 subunidades no cumplen"))

    def test_la_variacion_de_caudal_sale_de_la_ley_del_emisor(self):
        """Con demanda fija los caudales son todos iguales; la revisión no se engaña."""
        red = subunidad(n_em=200, carga=111.0, modo=ModoEmisor.DEMANDA_FIJA)
        solver.resolver(red)
        s = su_mod.evaluar(red)[0]
        self.assertGreater(s.qvar_pct, 10.0)

    def test_presion_de_mas_avisa_pero_cumple(self):
        red = subunidad(n_em=150, carga=125.0)
        solver.resolver(red)
        s = su_mod.evaluar(red)[0]
        self.assertEqual(s.estado, su_mod.CUMPLE)
        self.assertTrue(any("subiría" in n for n in s.notas), s.notas)
        self.assertTrue(any("más que" in n for n in s.notas), s.notas)
        self.assertAlmostEqual(s.p_entrada - s.p_entrada_necesaria, s.p_media - NC.p_nom_mca)

    def test_autocompensante_bajo_su_minima(self):
        red = subunidad(AC, n_em=40, carga=105.0)
        solver.resolver(red)
        s = su_mod.evaluar(red)[0]
        self.assertEqual(s.estado, su_mod.NO_CUMPLE)
        self.assertLess(s.holgura, 0)
        self.assertAlmostEqual(s.p_entrada_necesaria, s.p_entrada - s.holgura)
        self.assertAlmostEqual(s.dh_admisible, AC.p_max_mca - AC.p_min_mca)

    def test_presion_de_diseno_escrita_en_el_nodo(self):
        """Un autocompensante con la presión de diseño escrita (12 m sobre un
        mínimo de 7.65): la entrada necesaria la deja en 12 m, aunque pase
        de la nominal de la ficha."""
        red = subunidad(AC, n_em=40, carga=130.0)
        diseno = AC.p_nom_mca + 1.8
        for n in red.nodos.values():
            if n.emisor is not None:
                n.presion_requerida = diseno
        solver.resolver(red)
        s = su_mod.evaluar(red)[0]
        self.assertAlmostEqual(s.holgura, s.p_min - diseno, places=6)
        self.assertIn("presión de diseño del emisor", s.referencia)
        # sin escribirla, la de siempre: mínimo más margen sin pasar de la nominal
        for n in red.nodos.values():
            if n.emisor is not None:
                n.presion_requerida = None
        s = su_mod.evaluar(red)[0]
        self.assertAlmostEqual(s.holgura, s.p_min - min(AC.p_nom_mca, AC.p_min_mca + 2.0),
                               places=6)

    def test_tabla_y_memoria(self):
        red = subunidad(n_em=200, carga=111.0)
        solver.resolver(red)
        subs = su_mod.evaluar(red, sector_nodo={n: "S1" for n in red.nodos})
        filas = tb.filas_subunidades(subs)
        self.assertEqual(filas[0]["sector"], "S1")
        self.assertTrue(filas[0]["problema"])
        self.assertIn("E", "".join(filas[0]["nodos"]))
        html = memoria_mod.componer(memoria_mod.DatosMemoria(red=red, subunidades=subs))
        self.assertIn("Subunidades y tolerancia de caudal", html)
        self.assertIn("SU-H", html)


class TestRepartoEnElDimensionado(unittest.TestCase):

    def test_el_lateral_solo_tiene_su_parte(self):
        r = dim.verificar_lateral(NC, 50, 1.0, MANGUERA)
        entero = dim.verificar_lateral(NC, 50, 1.0, MANGUERA, reparto_lateral=1.0)
        self.assertAlmostEqual(r.dh_admisible, 0.55 * entero.dh_admisible)

    def test_longitud_maxima_baja_con_el_reparto(self):
        n55, _ = dim.longitud_maxima_lateral(NC, 1.0, MANGUERA)
        n100, _ = dim.longitud_maxima_lateral(NC, 1.0, MANGUERA, reparto_lateral=1.0)
        self.assertLess(n55, n100)

    def test_con_curva_usa_el_exponente_de_la_curva(self):
        e = replace(AC, curva=CURVA_AC)
        r = dim.verificar_lateral(e, 50, 1.0, MANGUERA)
        # autocompensante: la admisible es su banda, repartida
        self.assertAlmostEqual(r.dh_admisible, 0.55 * (e.p_max_mca - e.p_min_mca))


# ---------------------------------------------------------------------------
# costos y energía
# ---------------------------------------------------------------------------


def catalogo_con_precios():
    return CatalogoTuberias("p", [
        replace(t, costo=round(0.004 * t.de_mm ** 1.6, 2)) if t.material == "PVC" else t
        for t in CAT.tuberias
    ])


def conduccion():
    r = Red()
    r.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
    r.add_nodo(Nodo("F", TipoNodo.BOMBEO, 0, 0, 100, carga_fija=150))
    r.add_nodo(Nodo("A", TipoNodo.UNION, 0, 500, 100))
    r.add_nodo(Nodo("B", TipoNodo.HIDRANTE, 0, 1500, 105, demanda_m3s=0.012,
                    presion_requerida=20))
    r.add_nodo(Nodo("C", TipoNodo.HIDRANTE, 300, 500, 100, demanda_m3s=0.004,
                    presion_requerida=20))
    r.add_tramo(Tramo("M1", TipoTramo.MATRIZ, "F", "A", 500, tuberia=pvc('6"')))
    r.add_tramo(Tramo("M2", TipoTramo.MATRIZ, "A", "B", 1000, tuberia=pvc('3"')))
    r.add_tramo(Tramo("S1", TipoTramo.SECUNDARIA, "A", "C", 300, tuberia=pvc('3"')))
    solver.resolver(r)
    return r


class TestEconomia(unittest.TestCase):

    def setUp(self):
        self.red = conduccion()
        self.cat = catalogo_con_precios()

    def analizar(self, **kw):
        return eco.analizar([eco.Escenario(self.red, 2400.0)], self.cat, self.red.parametros,
                            **kw)

    def test_crf(self):
        self.assertAlmostEqual(eco.crf(0.10, 20), 0.117459, places=5)
        self.assertAlmostEqual(eco.crf(0.0, 20), 0.05)

    def test_estrecho_en_la_ruta_sube_de_diametro(self):
        res = self.analizar(potencias=[(30.0, 2400.0)])
        por_id = {a.tramo: a for a in res.tramos}
        m2 = por_id["M2"]
        self.assertTrue(m2.cambia)
        self.assertGreater(m2.economica.di_mm, m2.actual.di_mm)
        self.assertEqual(m2.economica.material, "PVC")
        self.assertEqual(m2.economica.pn_bar, 10.0)
        self.assertAlmostEqual(m2.anual_economico, min(o.anual for o in m2.opciones))
        self.assertGreater(res.ahorro_posible, 0)
        self.assertIn("M2", res.cambios)

    def test_lo_que_no_esta_en_la_ruta_no_se_toca(self):
        res = self.analizar()
        s1 = next(a for a in res.tramos if a.tramo == "S1")
        self.assertFalse(s1.en_ruta)
        self.assertFalse(s1.cambia)
        self.assertEqual(s1.actual_opcion.kwh_anio, 0.0)

    def test_la_energia_es_la_de_la_perdida(self):
        res = self.analizar()
        m2 = next(a for a in res.tramos if a.tramo == "M2")
        t = self.red.tramos["M2"]
        p = self.red.parametros
        esperado = (9.80665 * t.caudal_m3s * t.hf / (p.eficiencia_bomba * p.eficiencia_motor)
                    * 2400.0)
        self.assertAlmostEqual(m2.actual_opcion.kwh_anio, esperado, delta=esperado * 0.01)

    def test_inversion_y_anual_equivalente(self):
        res = self.analizar(potencias=[(30.0, 2400.0)])
        esperado = sum(self.red.tramos[i].longitud * eco.precio_de(self.red.tramos[i].tuberia,
                                                                  self.cat)
                       for i in ("M1", "M2", "S1"))
        self.assertAlmostEqual(res.inversion_tuberias, esperado)
        self.assertAlmostEqual(res.energia_kwh_anio, 72000.0)
        self.assertAlmostEqual(res.anual_equivalente,
                               res.crf * res.inversion + 72000.0 * self.red.parametros.tarifa_energia)

    def test_sin_precios_lo_dice(self):
        res = eco.analizar([eco.Escenario(self.red, 2400.0)], CAT, self.red.parametros)
        self.assertEqual(res.inversion_tuberias, 0.0)
        self.assertGreater(res.longitud_sin_precio, 0)
        self.assertFalse(res.cambios)
        self.assertTrue(any("precio" in m for m in res.mensajes))

    def test_por_gravedad_no_aplica(self):
        res = self.analizar(bombeado=False)
        self.assertEqual(res.tramos, [])
        self.assertTrue(any("gravedad" in m or "no tiene bombeo" in m for m in res.mensajes))

    def test_turnos_cuentan_sus_horas(self):
        a = eco.analizar([eco.Escenario(self.red, 1000.0), eco.Escenario(self.red, 1400.0)],
                         self.cat, self.red.parametros)
        b = self.analizar()
        ka = next(x for x in a.tramos if x.tramo == "M2").actual_opcion.kwh_anio
        kb = next(x for x in b.tramos if x.tramo == "M2").actual_opcion.kwh_anio
        self.assertAlmostEqual(ka, kb)

    def test_tabla_y_html(self):
        res = self.analizar(potencias=[(30.0, 2400.0)])
        filas = tb.filas_economico(res)
        self.assertEqual(filas[0]["id"], "M2")
        html = eco.tabla_html(res, "S/")
        self.assertIn("Diámetros económicos", html)
        self.assertIn("S/", html)


# ---------------------------------------------------------------------------
# la interfaz
# ---------------------------------------------------------------------------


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
        self.dock = self.panel.dock_resultados

    def tearDown(self):
        self.plugin.unload()

    def test_dialogo_curva(self):
        from agroft_hidraulica.gui.dialogo_curva_emisor import DialogoCurvaEmisor

        d = DialogoCurvaEmisor(None, self.panel.catalogo_emisores, AC.nombre)
        d._pegar("H\tq\n" + "\n".join(f"{h}\t{q}" for h, q in CURVA_AC))
        self.assertEqual(len(d.pares()), len(CURVA_AC))
        self.assertIn("regula", d.lbl_info.text())
        d._usar_banda()
        d._aceptar()
        nuevo = d.catalogo_nuevo().buscar(AC.nombre)
        self.assertEqual(nuevo.curva, CURVA_AC)
        self.assertTrue(6.0 < nuevo.p_min_mca < 7.0)
        d.grafico.resize(300, 200)
        d.grafico.grab()          # pinta sin reventar

    def test_dialogo_costos_pega_por_nominal(self):
        from agroft_hidraulica.gui.dialogo_costos import DialogoCostos

        d = DialogoCostos(None, CAT)
        d.cmb_material.setCurrentText("PVC")
        d.cmb_clase.setCurrentIndex(d.cmb_clase.findData("C-10"))
        n = d.pegar('2"\t12,50\n3"; 21.3\n9"\t99')
        self.assertEqual(n, 2)
        nuevo = d.catalogo_nuevo()
        self.assertEqual(eco.precio_de(pvc('3"'), nuevo), 21.3)
        self.assertEqual(eco.precio_de(pvc('2"'), nuevo), 12.5)
        self.assertIn("9", d.lbl_info.text())

    def test_editar_costos_conserva_lo_elegido(self):
        from agroft_hidraulica.gui import dialogo_costos

        p = self.panel
        p.cmb_mat_tuberia.setCurrentText("PE 100")
        p.cmb_diam_tuberia.setCurrentIndex(3)
        antes = (p.cmb_mat_tuberia.currentText(), p.cmb_pn_tuberia.currentText(),
                 p.cmb_diam_tuberia.currentText())

        class Falso:
            def __init__(self, _padre, cat):
                self.cambiados = {0: 1.0}
                self.cat = cat

            def exec(self):
                return True

            def catalogo_nuevo(self):
                return CatalogoTuberias(self.cat.nombre, [replace(t, costo=3.0) for t in self.cat.tuberias])

        original = dialogo_costos.DialogoCostos
        dialogo_costos.DialogoCostos = Falso
        try:
            self.assertTrue(p.editar_costos_tuberia())
        finally:
            dialogo_costos.DialogoCostos = original
        self.assertEqual((p.cmb_mat_tuberia.currentText(), p.cmb_pn_tuberia.currentText(),
                          p.cmb_diam_tuberia.currentText()), antes)
        self.assertEqual(p.cmb_diam_tuberia.currentData().costo, 3.0)

    def test_parametros_nuevos_se_leen_y_se_guardan(self):
        p = self.panel
        p.spn_reparto.setValue(60)
        p.spn_tarifa.setValue(0.55)
        p.spn_horas_dia.setValue(12)
        p.spn_vida.setValue(15)
        p.txt_moneda.setText("USD")
        prm = p.leer_parametros()
        self.assertAlmostEqual(prm.reparto_lateral, 0.60)
        self.assertAlmostEqual(prm.tarifa_energia, 0.55)
        self.assertEqual(prm.vida_util_anios, 15)
        estado = p.estado()
        self.assertEqual(estado["controles"]["moneda"], "USD")
        self.assertEqual(estado["controles"]["reparto_lateral"], 60)
        from agroft_hidraulica.gui.dialogo_parametros import SECCIONES

        self.assertIn(("Costos y energía", ("g_costos",)), SECCIONES)

    def test_la_curva_se_guarda_en_el_proyecto(self):
        p = self.panel
        p.catalogo_emisores = CatalogoEmisores(
            p.catalogo_emisores.nombre,
            [replace(e, curva=CURVA_AC) if e.nombre == AC.nombre else e
             for e in p.catalogo_emisores.emisores])
        estado = p.estado()
        self.assertIn("catalogo_emisores", estado)
        p.catalogo_emisores = catalogo_emisores_por_defecto()
        p.aplicar_estado(estado)
        self.assertEqual(p.catalogo_emisores.buscar(AC.nombre).curva, CURVA_AC)

    def test_tras_calcular_se_revisan_las_subunidades(self):
        red = subunidad(n_em=200, carga=111.0)
        solver.resolver(red)
        self.plugin.red = red
        self.plugin._sectores_de_capas = lambda: ({}, {})
        self.plugin._evaluar_subunidades(red)
        self.assertEqual(self.dock.tabla_subunidades.modelo.rowCount(), 1)
        self.assertIn("SU-H", self.dock.detalle_subunidad.toPlainText())
        self.assertIn("no cumple", self.dock.detalle_subunidad.toPlainText())
        self.plugin.despachar("subunidades")
        self.assertEqual(self.panel.pagina_actual(), "subunidades")

    def test_costos_en_su_pestana_y_aplicar(self):
        red = conduccion()
        self.plugin.red = red
        self.panel.catalogo_tuberias = catalogo_con_precios()
        self.plugin.despachar("costos")
        self.assertEqual(self.panel.pagina_actual(), "costos")
        self.assertGreater(self.dock.tabla_economico.modelo.rowCount(), 0)
        self.assertTrue(self.dock.btn_aplicar_economicos.isEnabled())
        self.assertFalse(self.dock.tarjetas_costos[0].isHidden())
        escritos = {}
        from agroft_hidraulica.gis import resultados as res_mod

        original = res_mod.escribir_tuberias
        res_mod.escribir_tuberias = lambda capa, cambios: escritos.update(cambios) or len(cambios)
        self.plugin._asegurar_capas = lambda: True
        try:
            self.plugin.despachar("aplicar_economicos")
        finally:
            res_mod.escribir_tuberias = original
        self.assertIn("M2", escritos)
        self.assertIsNone(self.plugin._economia)
        self.assertFalse(self.dock.btn_aplicar_economicos.isEnabled())

    def test_sin_calcular_no_revienta(self):
        self.plugin.red = None
        self.plugin.despachar("costos")
        self.plugin.despachar("subunidades")
        self.assertEqual(self.dock.tabla_economico.modelo.rowCount(), 0)

    def test_cerrar_el_proyecto_olvida(self):
        self.plugin._subunidades = [1]
        self.plugin._economia = object()
        self.Proyecto.instance().cleared.emit()
        self.assertIsNone(self.plugin._subunidades)
        self.assertIsNone(self.plugin._economia)


if __name__ == "__main__":
    unittest.main()
