"""Perfil de la conducción: turnos, red parada, golpe de ariete, clase y ventosas.

    python3 tests/test_perfil_conduccion.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import ariete as ar                  # noqa: E402
from agroft_hidraulica.core import perfil as pf                  # noqa: E402
from agroft_hidraulica.core import presiones as pres             # noqa: E402
from agroft_hidraulica.core import solver                        # noqa: E402
from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo  # noqa: E402


def perfil_completo(proteccion="ninguna"):
    red = red_bombeo()
    solver.resolver(red)
    tramos, inicio = pf.ruta_hasta_nodo(red, "H")
    p = pf.perfil_de_ruta(red, tramos, inicio, titulo="prueba")
    esc = next(e for e in ar.analizar(red, proteccion=proteccion) if e.es_parada)
    m = red.nodos["M"]
    pf.completar(p, red, [(1, red), (2, red)], pres.cargas_estaticas(red), esc,
                 [("I2", m.x + 100, m.y, "ventosa", "DN 80")], turno_critico=2)
    return red, p, esc


class TestCompletar(unittest.TestCase):

    def test_ruta_hasta_un_nodo(self):
        red = red_bombeo()
        tramos, inicio = pf.ruta_hasta_nodo(red, "H")
        self.assertEqual(inicio, "W")
        self.assertEqual(tramos, ["P", "I1", "I2"])
        self.assertIsNone(pf.ruta_hasta_nodo(red, "W"))

    def test_series(self):
        red, p, esc = perfil_completo()
        self.assertEqual(sorted(p.lineas_turno), ["T1", "T2"])
        self.assertEqual(p.turno_critico, "T2")
        self.assertEqual(len(p.estatica), len(p.puntos))
        # la estática con la bomba en cierre va por encima de la de marcha
        h_marcha = p.puntos[-1].piezometrica
        self.assertGreater(p.estatica[-1][1], h_marcha)
        # la clase: cota + PN en cada tubería (no en la bomba)
        self.assertEqual(len(p.limite_pn), 2)
        self.assertAlmostEqual(p.limite_pn[0][1], p.puntos[1].cota + pres.pn_mca(red.tramos["I1"]))
        # la envolvente del golpe: la depresión no pasa del vacío bajo el terreno
        self.assertTrue(p.ariete_max and p.ariete_min)
        for (s, z) in p.ariete_min:
            self.assertGreaterEqual(z, pf._cota_en(p, s) - 10.0 - 1e-6)
        self.assertIn("parada de la bomba", p.ariete_texto)
        # la caída de carga cuenta lo que da la bomba: ya no sale negativa
        self.assertGreater(p.altura_bombas, 0)
        self.assertGreater(p.perdida_total, 0)
        # la ventosa a 100 m del inicio de I2
        v = p.accesorios[0]
        self.assertEqual(v.tipo, "ventosa")
        self.assertAlmostEqual(v.s, p.tramos[1].s_fin + 100.0, delta=1.0)
        # el eje alcanza todo lo que se dibuja, y menos si se apaga
        z0, z1 = p.rango_z()
        self.assertGreaterEqual(z1, max(z for _s, z in p.ariete_max))
        self.assertLess(p.rango_z(capas={"turnos"})[1], z1)

    def test_con_calderin_la_envolvente_se_achica(self):
        _r, sin, _e = perfil_completo()
        _r, con, esc = perfil_completo("calderin")
        self.assertTrue(esc.con_calderin)
        bajo_sin = min(z for _s, z in sin.ariete_min)
        bajo_con = min(z for _s, z in con.ariete_min)
        self.assertGreater(bajo_con, bajo_sin)
        self.assertIn("calderin", con.ariete_texto)


class TestDibujo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:                                   # pragma: no cover
            import test_ciclo_vida as cv
        if cv.QT is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, _P, _I = cv._preparar_entorno()

    def test_un_perfil_por_turno_con_desplegable(self):
        """Con varias opciones hay desplegable y al elegir cambia el perfil (0.118.0)."""
        from agroft_hidraulica.gui import perfil as gp

        _r, todos, _e = perfil_completo()
        _r, uno, _e = perfil_completo()
        uno.lineas_turno = {}
        uno.titulo = "T1: W → H"
        d = gp.DialogoPerfil(None, uno, [("★ T1 · 1500 m", uno), ("Todos los turnos", todos)], 0)
        self.assertEqual(d.cmb_perfil.count(), 2)
        self.assertIs(d.lienzo.perfil, uno)
        self.assertNotIn("turnos", d.casillas)
        self.assertFalse(d.casillas_turno)
        d.cmb_perfil.setCurrentIndex(1)
        self.assertIs(d.lienzo.perfil, todos)
        self.assertIn("turnos", d.casillas)
        # tras recalcular se conserva el turno elegido
        d.cmb_perfil.setCurrentIndex(0)
        d.poner_opciones([("Todos los turnos", todos), ("★ T1 · 1500 m · variador 54.7 Hz", uno)])
        self.assertEqual(d.cmb_perfil.currentIndex(), 1)
        self.assertIs(d.lienzo.perfil, uno)

    def test_los_turnos_se_encienden_y_apagan(self):
        from agroft_hidraulica.gui import perfil as gp

        _r, p, _e = perfil_completo()
        if len(p.lineas_turno) < 2:
            p.lineas_turno = {"T1": list(next(iter(p.lineas_turno.values()))),
                              "T2": [(s, z - 3.0) for s, z in next(iter(p.lineas_turno.values()))]}
        d = gp.DialogoPerfil(None, p)
        self.assertEqual(sorted(d.casillas_turno), sorted(p.lineas_turno))
        primero = sorted(p.lineas_turno)[0]
        d.casillas_turno[primero].setChecked(False)
        self.assertIn(primero, d.lienzo.turnos_ocultos)
        self.assertNotIn(primero, [n for _i, n, _s in d.lienzo._turnos_visibles()])
        ruta = os.path.join(tempfile.mkdtemp(), "perfil.png")
        self.assertTrue(gp.imagen(p, ruta, 800, 300))
        d.casillas_turno[primero].setChecked(True)
        self.assertNotIn(primero, d.lienzo.turnos_ocultos)

    def test_franjas_saltos_y_lectura(self):
        """La tubería de cada trecho, lo que quitan las válvulas y la lectura en
        un punto (0.119.0)."""
        red = red_bombeo(cabezal=True)
        solver.resolver(red)
        tramos, inicio = pf.ruta_hasta_nodo(red, "H")
        p = pf.perfil_de_ruta(red, tramos, inicio)
        franjas = p.franjas()
        self.assertEqual(len(franjas), 1)          # los dos tramos son el mismo tubo
        self.assertAlmostEqual(franjas[0][0], 0.0)
        self.assertAlmostEqual(franjas[0][1], p.largo)
        self.assertIn("PVC", franjas[0][2])
        saltos = p.saltos()
        self.assertEqual([r for _s, r, _a, _b in saltos], ["bomba", "Cabezal de riego"])
        self.assertGreater(saltos[0][3], saltos[0][2])      # la bomba sube
        self.assertLess(saltos[1][3], saltos[1][2])         # el cabezal quita
        d = p.en(p.largo / 2)
        self.assertAlmostEqual(d["s"], p.largo / 2)
        self.assertAlmostEqual(d["presion"], d["carga"] - 100.0, places=6)
        self.assertIn("PVC", d["rotulo"])
        self.assertGreater(d["caudal_ls"], 0)
        self.assertIsNone(pf.Perfil().en(10.0))

    def test_el_sombreado_asienta_sobre_el_terreno(self):
        """El borde de abajo de la franja de presión es el terreno dibujado (el
        del MDE), no la recta entre nodos (0.119.1)."""
        from agroft_hidraulica.gui import perfil as gp

        _r, p, _e = perfil_completo()
        p.terreno = [(0.0, 100.0), (400.0, 109.0), (900.0, 97.0), (p.largo, 100.0)]
        lienzo = gp.LienzoPerfil(p)
        suelo = lienzo._suelo(0.0, p.largo)
        self.assertEqual(suelo[0], (0.0, 100.0))
        self.assertIn((400.0, 109.0), suelo)
        self.assertIn((900.0, 97.0), suelo)
        # recortado a un trecho, los extremos se interpolan sobre el terreno
        trozo = lienzo._suelo(200.0, 650.0)
        self.assertAlmostEqual(trozo[0][1], 104.5)
        self.assertAlmostEqual(trozo[-1][1], 103.0)
        # sin MDE, las cotas de los nodos
        p.terreno = []
        sin_mde = lienzo._suelo(0.0, p.largo)
        self.assertAlmostEqual(sin_mde[0][1], p.puntos[0].cota)
        self.assertAlmostEqual(sin_mde[-1][1], p.puntos[-1].cota)

    def test_guardar_imagen_y_rotulos_junto_a_su_ventosa(self):
        """El perfil sale a un PNG, y el DN de una ventosa va junto a ella o no
        va (0.121.0)."""
        from agroft_hidraulica.gui import perfil as gp

        red = red_bombeo()
        solver.resolver(red)
        tramos, inicio = pf.ruta_hasta_nodo(red, "H")
        p = pf.perfil_de_ruta(red, tramos, inicio)
        b = red.nodos["B"]
        juntas = [("I1", b.x + d, b.y, "ventosa", "DN 80", "combinada") for d in (100, 104, 108)]
        pf.completar(p, red, [], None, None, juntas)
        self.assertEqual([a.clase for a in p.accesorios], ["combinada"] * 3)
        d = gp.DialogoPerfil(None, p)
        d.resize(900, 600)
        ruta = os.path.join(tempfile.mkdtemp(), "perfil.png")
        self.assertTrue(d.imagen(ruta))
        self.assertGreater(os.path.getsize(ruta), 2000)
        # tres ventosas a 4 m una de otra: no caben tres rótulos sin pisarse
        rotulos = [o for o in d.lienzo._ocupado if abs(o.height() - 11.0) < 0.01]
        self.assertLessEqual(len(rotulos), 3)
        for i, a in enumerate(rotulos):
            for otro in rotulos[i + 1:]:
                self.assertFalse(a.intersects(otro))

    def test_la_lectura_del_raton_y_el_resumen(self):
        from agroft_hidraulica.gui import perfil as gp

        _r, p, _e = perfil_completo()
        lienzo = gp.LienzoPerfil(p)
        lienzo.resize(900, 500)
        lienzo._s_cursor = p.largo / 3
        ruta = os.path.join(tempfile.mkdtemp(), "perfil.png")
        self.assertTrue(lienzo.grab().save(ruta, "PNG"))
        self.assertIsNone(lienzo._s_de(1.0))               # fuera del gráfico
        marco = lienzo._marco()
        self.assertAlmostEqual(lienzo._s_de(marco.center().x()), p.largo / 2, delta=2.0)
        html = gp.resumen_html(p)
        for trozo in ("Recorrido:", "En marcha:", "Parada y golpe:", "tubería:"):
            self.assertIn(trozo, html)

    def test_dibuja_y_apaga_capas(self):
        from agroft_hidraulica.gui import perfil as gp

        _r, p, _e = perfil_completo()
        d = gp.DialogoPerfil(None, p)
        claves = [c for c, _t in d.lienzo.disponibles()]
        self.assertEqual(claves, ["turnos", "estatica", "ariete", "pn", "accesorios"])
        d.casillas["ariete"].setChecked(False)
        self.assertNotIn("ariete", d.lienzo.capas)
        ruta = os.path.join(tempfile.mkdtemp(), "perfil.png")
        self.assertTrue(gp.imagen(p, ruta, 800, 300))
        # la leyenda va debajo del gráfico, en filas, y le quita alto al marco
        lienzo = gp.LienzoPerfil(p)
        lienzo.resize(800, 300)
        cajas = lienzo._cajas_leyenda()
        self.assertEqual(cajas[0][1], "terreno")
        self.assertGreater(lienzo._alto_leyenda(), 0)
        self.assertLess(lienzo._marco().height(), 300 - 18 - 42)
        self.assertGreater(os.path.getsize(ruta), 1000)
        self.assertIn("turno crítico", gp.resumen_html(p))
        self.assertIn("red parada", gp.resumen_html(p))


    def test_la_accion_del_plugin(self):
        from agroft_hidraulica.acciones import analisis as modulo
        from agroft_hidraulica.plugin import AgroftHidraulica
        try:
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:                                   # pragma: no cover
            import test_ciclo_vida as cv

        _app, _P, Iface = cv._preparar_entorno()
        p = AgroftHidraulica(Iface())
        p.initGui()
        vistos, ventanas = [], []

        class Falso:
            def __init__(self, _padre, perfil, opciones=None, inicial=0):
                vistos.append(perfil)
                self.opciones, self.inicial = opciones, inicial
                ventanas.append(self)

            def exec(self):
                return 0

        original = modulo.gui_perfil.DialogoPerfil
        modulo.gui_perfil.DialogoPerfil = Falso
        try:
            p.red = None
            p.perfil_conduccion()
            self.assertIn("Calcule primero", p.panel.log.toPlainText())
            red = red_bombeo()
            solver.resolver(red)
            p.red, p.res_solver = red, solver.calcular_metricas(red)
            p._composicion_turnos = None
            p._terreno_de = lambda *a: None
            p.perfil_conduccion()
            self.assertEqual(len(vistos), 1)
            perfil = vistos[0]
            self.assertIn("→ H", perfil.titulo)
            self.assertTrue(perfil.estatica)
            self.assertTrue(perfil.ariete_max)
            self.assertTrue(any("Ventosas y purgas" in a for a in perfil.avisos))
            self.assertEqual(p.DESPACHO["perfil_conduccion"], "perfil_conduccion")
            # con turnos: un perfil por turno, el crítico primero elegido, y el
            # de todos los turnos al final (0.118.0)
            from agroft_hidraulica.core import turnos as tu
            r1, r2 = red_bombeo(), red_bombeo(q=0.05)
            solver.resolver(r1)
            solver.resolver(r2)
            p._redes_turnos = [(1, r1), (2, r2)]
            p._adt_turnos = []
            p._composicion_turnos = tu.Composicion(
                turnos=2, turno_critico=2,
                critico=tu.ResultadoTurno(numero=2, nodo_critico="H"))
            p.perfil_conduccion()
            ventana = ventanas[-1]
            etiquetas = [e for e, _p in ventana.opciones]
            self.assertEqual(len(etiquetas), 3)
            self.assertTrue(etiquetas[0].startswith("T1"))
            self.assertTrue(etiquetas[1].startswith("★ T2"))
            self.assertIn("Todos los turnos", etiquetas[2])
            self.assertEqual(ventana.inicial, 1)
            de_un_turno = ventana.opciones[0][1]
            self.assertFalse(de_un_turno.lineas_turno)
            self.assertTrue(de_un_turno.con_resultados)
            self.assertEqual(sorted(ventana.opciones[2][1].lineas_turno), ["T1", "T2"])
        finally:
            modulo.gui_perfil.DialogoPerfil = original
            p.unload()


if __name__ == "__main__":
    unittest.main(verbosity=2)
