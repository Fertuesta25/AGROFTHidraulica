"""Diagrama de presiones del lateral y del portalateral críticos.

    python3 tests/test_diagrama_presiones.py
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.core import diagrama_presiones as dp     # noqa: E402
from agroft_hidraulica.core import solver                       # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod        # noqa: E402
from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto  # noqa: E402
from agroft_hidraulica.core.red import ModoEmisor, TipoNodo     # noqa: E402

from test_hidrante_compartido import NC, red_hidrante            # noqa: E402
from test_lateral_equivalente import detallado, equivalente      # noqa: E402

AC = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")



def _ARGB32():
    """El formato de imagen con Qt5 y con Qt6 (en Qt6 va dentro de QImage.Format)."""
    from qgis.PyQt.QtGui import QImage
    return getattr(QImage, "Format_ARGB32", None) or QImage.Format.Format_ARGB32

class TestDetallado(unittest.TestCase):
    """Laterales de 20 emisores, 3 por portalateral, a cada lado del hidrante."""

    def setUp(self):
        self.red = red_hidrante(n_lat=3, n_em=20)
        self.red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver.resolver(self.red)
        self.d = dp.calcular(self.red)

    def test_elige_el_emisor_de_menor_presion(self):
        minima = min(n.presion for n in self.red.nodos.values()
                     if n.tipo == TipoNodo.EMISOR)
        lat = self.d.lateral
        self.assertAlmostEqual(lat.minimo.presion, minima, places=6)
        # se muestra la subunidad (y su válvula si la tiene), no el id interno
        self.assertIn(self.d.subunidad, ("S05", "S06"))

    def test_lateral(self):
        lat = self.d.lateral
        self.assertEqual(len(lat.puntos), 21)              # entrada + 20 emisores
        self.assertEqual(lat.n_salidas, 20)
        self.assertEqual(len(lat.q_tramos), 20)
        # n·q, (n−1)·q … q: cada tramo lleva lo de los emisores que quedan
        qs = [p.q_salida for p in lat.puntos[1:]]
        for i, q in enumerate(lat.q_tramos):
            self.assertAlmostEqual(q, sum(qs[i:]), places=3)
        self.assertGreater(lat.p_entrada, lat.p_final)
        # en llano lo que se pierde de presión es la pérdida de carga
        self.assertAlmostEqual(lat.p_entrada - lat.p_final, lat.hf, places=3)
        self.assertAlmostEqual(lat.dz, 0.0)
        self.assertEqual(lat.emisor, NC.nombre)
        self.assertFalse(lat.autocompensante)
        self.assertAlmostEqual(lat.largo, 19.5)

    def test_portalateral(self):
        pl = self.d.portalateral
        self.assertEqual(pl.unidad_q, "L/s")
        self.assertEqual(pl.entrada, "H")
        self.assertEqual(len(pl.puntos), 4)                # cabecera + 3 salidas
        self.assertEqual(pl.n_salidas, 3)
        self.assertIsNone(pl.puntos[0].q_salida)            # de H no sale ningún lateral
        q_lat = [p.q_salida for p in pl.puntos[1:]]
        self.assertAlmostEqual(pl.q_tramos[0], sum(q_lat), places=5)
        self.assertAlmostEqual(pl.q_tramos[-1], q_lat[-1], places=5)
        self.assertAlmostEqual(pl.largo, 12.0)
        self.assertGreater(pl.p_entrada, pl.p_final)
        # su entrada es la del lateral crítico o está antes
        self.assertIn(self.d.lateral.entrada, [p.nodo for p in pl.puntos])

    def test_otra_subunidad(self):
        otra = "SU-H-S06" if self.d.subunidad == "S05" else "SU-H-S05"
        d = dp.calcular(self.red, otra)
        self.assertEqual(d.subunidad, otra[-3:])
        self.assertFalse(d.lateral.vacio)

    def test_texto(self):
        texto = dp.resumen_texto(self.d.lateral)
        self.assertIn("P₀/γ", texto)
        self.assertIn("Pₙ/γ", texto)
        self.assertIn("L/h", texto)
        self.assertIn("L/s", dp.resumen_texto(self.d.portalateral))

    def test_filas(self):
        filas = self.d.lateral.filas()
        self.assertEqual(len(filas), 21)
        self.assertIsNone(filas[0][4])                     # a la entrada no llega tramo


class TestEquivalente(unittest.TestCase):
    """Caso real (uva, 48 ha): cada lateral es un tramo de 200 goteros. Se
    despliega en sus emisores y tiene que parecerse al lateral detallado."""

    def test_se_despliega_como_el_detallado(self):
        for pendiente in (0.0, -0.02):
            det = detallado(ModoEmisor.EMISOR_PRESION, pendiente)
            eq = equivalente(ModoEmisor.EMISOR_PRESION, pendiente)
            solver.resolver(det)
            solver.resolver(eq)
            a = dp.calcular(det).lateral
            b = dp.calcular(eq).lateral
            self.assertEqual(len(b.puntos), 101)
            self.assertEqual(b.n_salidas, 100)
            for p, q in zip(a.puntos[1:], b.puntos[1:]):
                self.assertAlmostEqual(p.presion, q.presion, delta=0.15)
            # el equivalente reparte el caudal con la presión del final: un 2-3 por ciento
            self.assertAlmostEqual(b.q_tramos[0], a.q_tramos[0], delta=0.03 * a.q_tramos[0])
            self.assertAlmostEqual(min(b.caudales), min(a.caudales), delta=0.05)

    def test_cuesta_abajo_gana_presion(self):
        """Caso real (uva, 48 ha): laterales cuesta abajo, 7.55 m a la entrada y
        12.38 m al final. La mínima es la entrada, y no se repite como «mínima»."""
        eq = equivalente(ModoEmisor.EMISOR_PRESION, -0.06)
        solver.resolver(eq)
        lat = dp.calcular(eq).lateral
        self.assertLess(lat.p_entrada, lat.p_final)
        self.assertIs(lat.minimo, lat.puntos[0])
        texto = dp.resumen_texto(lat)
        self.assertIn("gana", texto)
        self.assertNotIn("mínima", texto)
        self.assertAlmostEqual(lat.p_final - lat.p_entrada, -lat.dz - lat.hf, delta=0.05)

    def test_sin_portalateral(self):
        eq = equivalente(ModoEmisor.EMISOR_PRESION, 0.0)
        solver.resolver(eq)
        d = dp.calcular(eq)
        self.assertTrue(d.portalateral.vacio)
        self.assertIn("no hay portalateral", " ".join(d.portalateral.notas))


class TestAutocompensante(unittest.TestCase):

    def test_la_presion_baja_y_el_caudal_no(self):
        red = red_hidrante(n_lat=2, n_em=150, carga=125.0)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        for n in red.nodos.values():
            if n.tipo == TipoNodo.EMISOR:
                n.emisor = AC
        solver.resolver(red)
        lat = dp.calcular(red).lateral
        self.assertTrue(lat.autocompensante)
        self.assertGreater(lat.p_entrada - lat.p_final, 0.5)
        self.assertGreater(lat.minimo.presion, AC.p_min_mca)
        self.assertAlmostEqual(min(lat.caudales), max(lat.caudales), places=6)
        self.assertIn("autocompensante", " ".join(lat.notas))


class TestSuperficie(unittest.TestCase):
    """La subunidad como en la figura de los textos: Ho, hol, hm, hmín y qmáx,
    qm, qmín sobre el portalateral y sus laterales."""

    def setUp(self):
        self.red = red_hidrante(n_lat=6, n_em=30)
        self.red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        for n in self.red.nodos.values():          # algo de pendiente, para que varíe
            n.cota = 100 + 0.02 * n.x
        solver.resolver(self.red)
        self.d = dp.calcular(self.red)
        self.s = self.d.superficie

    def test_los_laterales_del_portalateral(self):
        s = self.s
        self.assertEqual(len(s.laterales), 6)
        self.assertEqual([l.u for l in s.laterales], [4.0, 8.0, 12.0, 16.0, 20.0, 24.0])
        self.assertEqual(len({l.lado for l in s.laterales}), 1)
        self.assertEqual(s.ho, self.d.portalateral.p_entrada)
        self.assertEqual(s.notas, [])

    def test_valores_de_la_figura(self):
        s = self.s
        emis = [n for n in self.red.nodos.values() if n.tipo == TipoNodo.EMISOR
                and n.id.startswith("EA" if self.d.subunidad.endswith("S05") else "EB")]
        presiones = [n.presion for n in emis]
        self.assertAlmostEqual(s.p_min.presion, min(presiones), places=6)
        self.assertAlmostEqual(s.p_max.presion, max(presiones), places=6)
        self.assertAlmostEqual(s.hm, sum(presiones) / len(presiones), places=6)
        caudales = [n.caudal_emitido_lh for n in emis]
        self.assertAlmostEqual(s.q_max.q, max(caudales), places=4)
        self.assertAlmostEqual(s.q_min.q, min(caudales), places=4)
        self.assertAlmostEqual(s.qm, sum(caudales) / len(caudales), places=4)
        # hol: el lateral cuya entrada está a la presión media de las entradas
        entradas = [l.diagrama.p_entrada for l in s.laterales]
        media = sum(entradas) / len(entradas)
        self.assertEqual(s.hol, min(range(6), key=lambda i: abs(entradas[i] - media)))
        texto = dp.texto_superficie(s)
        for clave in ("Ho =", "hol =", "hm =", "hmín =", "qmáx =", "qm =", "qmín ="):
            self.assertIn(clave, texto)

    def test_dos_lados_del_portalateral(self):
        """Un lateral a cada lado de cada salida: cada uno a su lado."""
        from agroft_hidraulica.core.red import Nodo, TipoTramo, Tramo
        from test_hidrante_compartido import MANGUERA
        red = red_hidrante(n_lat=3, n_em=10)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        for i in range(3):
            previo = f"PA{i}"
            for j in range(10):
                e = f"EZ{i}_{j}"
                y = red.nodos[previo].y
                red.add_nodo(Nodo(e, TipoNodo.EMISOR, -(j + 0.5), y, 100, emisor=NC))
                red.add_tramo(Tramo(f"T{e}", TipoTramo.LATERAL, previo, e, 1.0 if j else 0.5,
                                    tuberia=MANGUERA, subunidad="S05"))
                previo = e
        solver.resolver(red)
        s = dp.calcular(red, "SU-H-S05").superficie
        self.assertEqual(len(s.laterales), 6)
        self.assertEqual(sorted(l.lado for l in s.laterales), [-1, -1, -1, 1, 1, 1])

    def test_autocompensante(self):
        red = red_hidrante(n_lat=2, n_em=150, carga=125.0)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        for n in red.nodos.values():
            if n.tipo == TipoNodo.EMISOR:
                n.emisor = AC
        solver.resolver(red)
        s = dp.calcular(red).superficie
        self.assertTrue(s.autocompensante)
        self.assertAlmostEqual(s.q_max.q, s.q_min.q, places=6)
        self.assertIn("qmáx = qm = qmín", " ".join(s.notas))


class TestTuberias(unittest.TestCase):
    """Largo y diámetro del lateral y del portalateral en los diagramas."""

    def test_un_diametro(self):
        from test_hidrante_compartido import MANGUERA, pvc
        red = red_hidrante(n_lat=3, n_em=20)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver.resolver(red)
        d = dp.calcular(red)
        lat, pl = d.lateral, d.portalateral
        self.assertEqual(len(lat.tuberias), 1)            # 20 tramos, un mismo diámetro
        t = lat.tuberias[0]
        self.assertEqual((t.desde, t.hasta), (0.0, 19.5))
        self.assertEqual(t.nominal, MANGUERA.nominal)
        self.assertAlmostEqual(t.di_mm, MANGUERA.di_mm)
        self.assertIn(f"DI {MANGUERA.di_mm:.1f} mm", lat.texto_tuberias())
        self.assertIn("L = 19.5 m", lat.texto_tuberias())
        self.assertTrue(dp.resumen_texto(lat).startswith(lat.texto_tuberias()))
        self.assertEqual(pl.tuberias[0].nominal, pvc('1 1/2"').nominal)
        self.assertAlmostEqual(pl.tuberias[0].largo, 12.0)
        texto = dp.texto_superficie(d.superficie)
        self.assertIn("Portalateral:", texto)
        self.assertIn("laterales:", texto)

    def test_telescopico(self):
        from test_hidrante_compartido import pvc
        red = red_hidrante(n_lat=4, n_em=10)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        for k in (2, 3):
            red.tramos[f"TPA{k}"].tuberia = pvc('1"')
            red.tramos[f"TPB{k}"].tuberia = pvc('1"')
        solver.resolver(red)
        pl = dp.calcular(red).portalateral
        self.assertEqual([t.nominal for t in pl.tuberias], ['1 1/2"', '1"'])
        self.assertEqual([(t.desde, t.hasta) for t in pl.tuberias], [(0.0, 8.0), (8.0, 16.0)])
        self.assertIn("2 diámetros", pl.texto_tuberias())
        # en el dibujo, el DN en mm (el catálogo da pulgadas), «Ø50», y el largo
        self.assertEqual([t.de_mm for t in pl.tuberias], [50.0, 32.0])
        self.assertEqual(pl.etiqueta_tuberias(), "Ø50/8.0 m + Ø32/8.0 m")
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp
        self.assertEqual(gui_dp._tubo_corto(pl), "Ø50/8.0 m + Ø32/8.0 m")
        self.assertEqual(gui_dp._nombre_diametro(pl.tuberias[0]), "Ø50")
        # en el dibujo, como fracción: nominal arriba, largo abajo
        from qgis.PyQt.QtGui import QImage, QPainter
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from qgis.PyQt.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        escritos = []
        original = gui_dp._fraccion
        gui_dp._fraccion = lambda p, cx, cy, a, b, color=None: (
            escritos.append((a, b)), original(p, cx, cy, a, b, color))[1]
        try:
            img = QImage(1200, 500, _ARGB32())
            pintor = QPainter(img)
            gui_dp.LienzoDiagrama.pintar(gui_dp._Sin(pl, "Portalateral"), pintor, 1200, 500)
            pintor.end()
        finally:
            gui_dp._fraccion = original
        self.assertEqual(escritos, [("Ø50", "8.0 m"), ("Ø32", "8.0 m")])

    def test_equivalente(self):
        eq = equivalente(ModoEmisor.EMISOR_PRESION, 0.0)
        solver.resolver(eq)
        lat = dp.calcular(eq).lateral
        self.assertEqual(len(lat.tuberias), 1)
        self.assertAlmostEqual(lat.tuberias[0].largo, lat.largo)


class TestSubunidadLegible(unittest.TestCase):
    """5 laterales resaltados y 4 transparentes, hol y hm en el mismo lateral, y
    las curvas de nivel cada 1 m."""

    def _red(self, n_lat=20, pendiente=True):
        red = red_hidrante(n_lat=n_lat, n_em=60, carga=112.0)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        if pendiente:
            for n in red.nodos.values():   # plano: sube 5 cm/m por el lateral y 4 por el portalateral
                n.cota = 100 + 0.05 * abs(n.x) + 0.04 * abs(n.y - 100)
        solver.resolver(red)
        return red

    def test_cinco_resaltados_y_cuatro_transparentes(self):
        s = dp.calcular(self._red()).superficie
        fuertes, suaves = dp.laterales_resaltados(s)
        self.assertEqual(len(fuertes), 5)
        self.assertEqual(len(suaves), 4)
        self.assertFalse(set(fuertes) & set(suaves))
        for imprescindible in (0, len(s.laterales) - 1, s.hol, s.p_min.lateral):
            self.assertIn(imprescindible, fuertes)

    def test_pocos_laterales(self):
        s = dp.calcular(self._red(n_lat=4)).superficie
        fuertes, suaves = dp.laterales_resaltados(s)
        self.assertEqual(sorted(fuertes + suaves), [0, 1, 2, 3])
        self.assertEqual(suaves, [])

    def test_hm_en_el_lateral_de_hol(self):
        s = dp.calcular(self._red()).superficie
        self.assertEqual(s.p_hm.lateral, s.hol)
        del_medio = [pt.presion for pt in s.laterales[s.hol].diagrama.puntos[1:]]
        self.assertAlmostEqual(s.p_hm.presion, min(del_medio, key=lambda p: abs(p - s.hm)))

    def test_curvas_de_nivel_sobre_el_plano(self):
        s = dp.calcular(self._red()).superficie
        c = dp.curvas_de_nivel(s)
        self.assertEqual(c.intervalo, 1.0)
        self.assertEqual(sorted(c.niveles), [101.0, 102.0, 103.0, 104.0, 105.0, 106.0])
        for nivel, segmentos in c.niveles.items():
            for extremo in (q for seg in segmentos for q in seg):
                u, v = extremo
                self.assertAlmostEqual(100 + 0.05 * abs(v) + 0.04 * u, nivel, delta=0.02)

    def test_terreno_llano_y_casi_llano(self):
        self.assertIsNone(dp.curvas_de_nivel(dp.calcular(self._red(pendiente=False)).superficie))
        red = self._red(n_lat=6, pendiente=False)
        for n in red.nodos.values():
            n.cota = 100 + 0.01 * abs(n.x)          # 60 cm en todo el lateral
        solver.resolver(red)
        c = dp.curvas_de_nivel(dp.calcular(red).superficie)
        self.assertLess(c.intervalo, 1.0)
        self.assertGreaterEqual(len(c.niveles), 2)


class TestMalla(unittest.TestCase):
    """La superficie de presiones como malla, para los temas con rampa."""

    def setUp(self):
        self.red = red_hidrante(n_lat=12, n_em=40)
        self.red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        for n in self.red.nodos.values():
            n.cota = 100 + 0.03 * abs(n.x)
        solver.resolver(self.red)
        self.s = dp.calcular(self.red).superficie

    def test_celdas_sobre_la_superficie(self):
        celdas = dp.malla_presiones(self.s, columnas=10)
        self.assertEqual(len(celdas), (12 - 1) * 10)
        # las esquinas de la primera columna son las entradas de los laterales
        entradas = {round(l.u, 6): l.diagrama.p_entrada for l in self.s.laterales}
        for c in celdas:
            for u, v, z in c.esquinas:
                if abs(v) < 1e-9:
                    self.assertAlmostEqual(z, entradas[round(u, 6)], places=6)
        presiones = [pt.presion for l in self.s.laterales for pt in l.diagrama.puntos]
        for c in celdas:
            self.assertGreaterEqual(c.presion, min(presiones) - 1e-9)
            self.assertLessEqual(c.presion, max(presiones) + 1e-9)

    def test_muchos_laterales_se_reparten(self):
        celdas = dp.malla_presiones(self.s, filas_max=4, columnas=5)
        us = sorted({u for c in celdas for u, _v, _z in c.esquinas})
        self.assertEqual(len(us), 4)
        self.assertEqual(us[0], self.s.laterales[0].u)
        self.assertEqual(us[-1], self.s.laterales[-1].u)

    def test_rampas_y_temas(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from dobles_qgis import instalar_pyqt
        instalar_pyqt()
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp
        from qgis.PyQt.QtGui import QColor
        for clave, (_nombre, paradas) in gui_dp.RAMPAS.items():
            self.assertEqual(gui_dp.color_rampa(clave, 0.0).name(), QColor(paradas[0]).name())
            self.assertEqual(gui_dp.color_rampa(clave, 1.0).name(), QColor(paradas[-1]).name())
        self.assertEqual(gui_dp.TEMAS[0][0], gui_dp.TEMA_PRESENTACION)
        self.assertIn(gui_dp.TEMA_LINEAS, [t for t, _n in gui_dp.TEMAS])
        self.assertGreaterEqual(len(gui_dp.TEMAS), 5)


class TestSinCalculo(unittest.TestCase):

    def test_pide_calcular(self):
        d = dp.calcular(red_hidrante())
        self.assertIsNone(d.lateral)
        self.assertIn("Calcule", d.mensaje)

    def test_ordena_las_criticas_primero(self):
        red = red_hidrante()
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver.resolver(red)
        subs = su_mod.identificar(red)
        orden = dp.criticas_primero(red, subs)
        self.assertEqual(orden[0].nombre, dp.calcular(red).subunidad)


class TestNombreVisible(unittest.TestCase):
    """«S24-V24»: la subunidad y la válvula que la alimenta."""

    def test_formas(self):
        self.assertEqual(su_mod.nombre_visible("S24", "VA24"), "S24-V24")
        self.assertEqual(su_mod.nombre_visible("S01", "VA1"), "S01-V01")
        self.assertEqual(su_mod.nombre_visible("S05", ""), "S05")
        self.assertEqual(su_mod.nombre_visible("", "V7", "SU-N3"), "V7")
        self.assertEqual(su_mod.nombre_visible("", "PRV_N3", "SU-N3"), "SU-N3")


class TestDiametroEnMm(unittest.TestCase):
    """El diámetro en mm: DN si el catálogo da pulgadas; el resto, como está."""

    def test_formas(self):
        t = dp.TramoTuberia(0.0, 10.0, "PVC", '4"', "C-5", 104.6, 110.0)
        self.assertEqual(t.diametro, "Ø110")
        self.assertEqual(t.nombre, "PVC Ø110 C-5")
        self.assertEqual(t.etiqueta, "Ø110/10.0 m")
        pe = dp.TramoTuberia(0.0, 99.8, "PE riego", "16 mm", "", 13.8, 16.0)
        self.assertEqual(pe.diametro, "16 mm")
        viejo = dp.TramoTuberia(0.0, 5.0, "PVC", '2"', "", 54.2)      # sin DE: pulgadas
        self.assertEqual(viejo.diametro, '2"')

    def test_leyenda(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from dobles_qgis import instalar_pyqt
        instalar_pyqt()
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp
        t = dp.TramoTuberia(72.0, 152.0, "PVC", '3"', "C-5", 85.6, 90.0)
        self.assertEqual(gui_dp._leyenda_tramo(t), "Ø90/5-80m")
        t = dp.TramoTuberia(0.0, 41.4, "PVC", '4"', "C-7.5", 102.0, 110.0)
        self.assertEqual(gui_dp._leyenda_tramo(t), "Ø110/7.5-41.4m")


class TestPresentacion(unittest.TestCase):
    """El tema «Presentación»: el que se abre por omisión, sin malla ni leyenda «Donde»."""

    def test_por_omision_y_pinta(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from dobles_qgis import instalar_pyqt
        instalar_pyqt()
        from qgis.PyQt.QtGui import QImage, QPainter
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp
        red = red_hidrante(n_lat=6, n_em=30)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver.resolver(red)
        sup = dp.calcular(red).superficie
        lienzo = gui_dp._SinSuperficie(sup, "S")
        self.assertEqual(lienzo.tema, gui_dp.TEMA_PRESENTACION)
        img = QImage(1000, 560, _ARGB32())
        pintor = QPainter(img)
        try:
            gui_dp.LienzoSubunidad.pintar(lienzo, pintor, 1000, 560)
        finally:
            pintor.end()
        self.assertEqual(lienzo._rango_malla[0], min(q.presion for l in sup.laterales
                                                     for q in l.diagrama.puntos))
        # los rótulos en caja no se pisan
        cajas = lienzo._ocupado
        for i, a in enumerate(cajas):
            for b in cajas[i + 1:]:
                self.assertFalse(a.intersects(b), (a, b))


class TestVentana(unittest.TestCase):
    """La ventana con las dos gráficas, sin QGIS (Qt en pantalla falsa)."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from dobles_qgis import instalar, instalar_pyqt
        instalar()
        instalar_pyqt()
        from qgis.PyQt.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None and type(app).__name__ == "QgsApplication":
            # dentro de QGIS abierto estas ventanas se pintan en la pantalla real
            # y, al borrarlas, pueden tumbarlo: solo en la pantalla falsa
            raise unittest.SkipTest("Pruebas de ventanas: solo fuera de QGIS (pantalla falsa).")
        cls.app = app or QApplication([])

    def test_dibuja_cambia_de_subunidad_y_guarda(self):
        import tempfile
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp

        red = red_hidrante(n_lat=3, n_em=20)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver.resolver(red)
        d = gui_dp.dialogo(None, red, su_mod.identificar(red))
        d.show()
        self.app.processEvents()
        self.assertEqual(d.cmb.count(), 2)
        self.assertTrue(d.cmb.itemText(0).startswith("★ "))
        self.assertIn("P₀/γ", d.lbl_lat.text())
        primera = d.diagramas.subunidad
        d.cmb.setCurrentIndex(1)
        self.app.processEvents()
        self.assertNotEqual(d.diagramas.subunidad, primera)
        # cuatro pestañas; copiar y guardar toman la abierta
        self.assertEqual(d.pestanas.count(), 4)
        self.assertEqual([d.pestanas.tabText(i) for i in range(4)],
                         ["Lateral crítico", "Portalateral", "Subunidad", "Red matriz"])
        self.assertEqual(d.visible, dp.LATERAL)
        d.copiar()
        texto = self.app.clipboard().text()
        self.assertTrue(texto.startswith("Lateral"))
        self.assertNotIn("Portalateral", texto)
        self.assertIn("DI ", texto.splitlines()[1])              # la tubería, bajo el título
        d.pestanas.setCurrentIndex(1)
        self.assertEqual(d.visible, dp.PORTALATERAL)
        d.copiar()
        self.assertTrue(self.app.clipboard().text().startswith("Portalateral"))
        d.pestanas.setCurrentIndex(2)
        self.app.processEvents()
        self.assertEqual(d.visible, gui_dp.SUBUNIDAD)
        self.assertIn("hm =", d.lbl_su.text())
        d.copiar()
        texto = self.app.clipboard().text()
        self.assertTrue(texto.startswith("Subunidad"))
        self.assertEqual(len(texto.splitlines()), 2 + 3)        # 3 laterales
        from qgis.PyQt.QtGui import QImage
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "d.png")
            self.assertTrue(gui_dp.imagen(d.diagramas, ruta))
            self.assertGreater(os.path.getsize(ruta), 5000)
            una = os.path.join(carpeta, "pl.png")
            self.assertTrue(gui_dp.imagen(d.diagramas, una, alto_cada=400,
                                          cual=dp.PORTALATERAL))
            self.assertEqual(QImage(una).height(), 400)
            self.assertEqual(QImage(ruta).height(), 1040)
            sub = os.path.join(carpeta, "su.png")
            self.assertTrue(gui_dp.imagen(d.diagramas, sub, cual=gui_dp.SUBUNIDAD))
            self.assertEqual(QImage(sub).height(), 520)
        d.close()
        d.deleteLater()

    def test_pestana_red_matriz(self):
        """La línea de cargas de la matriz: se pinta, se copia y se guarda."""
        import tempfile
        from agroft_hidraulica.core import adt as adt_mod
        from agroft_hidraulica.core import diagrama_matriz as dm
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp
        from test_adt_reductoras import red_dos_reductoras
        from qgis.PyQt.QtGui import QImage
        from agroft_hidraulica.gui import diagrama_matriz as gmz3

        red = red_dos_reductoras()
        red.tramos["VAA"].subunidad = "S1"
        red.tramos["VAB"].subunidad = "S2"
        solver.resolver(red)
        dg = dm.calcular(red, adt_mod.calcular_adt(red), turno="T1")
        polis = [("S1", "S1", "1", [(20, 45), (45, 45), (45, 60), (20, 60)]),
                 ("S2", "S2", "1", [(300, 45), (325, 45), (325, 60), (300, 60)]),
                 ("S3", "S3", "2", [(100, 0), (150, 0), (150, 20), (100, 20)])]
        xs = [0.0, 100.0, 200.0, 330.0]
        ys = [0.0, 30.0, 60.0]
        z = [[100.0 + x / 30.0 for x in xs] for _y in ys]
        curvas = dm.curvas_de_nivel(xs, ys, z, 1.0)
        datos = gui_dp.DatosMatriz([("★ T1", dg), ("T2", dm.calcular(red_dos_reductoras()))],
                                   polis, curvas)
        datos.rejilla = (xs, ys, [list(f) for f in z])
        d = gui_dp.dialogo(None, red, su_mod.identificar(red), datos)
        d.show()
        d.pestanas.setCurrentIndex(3)
        d.cmb_vista.setCurrentIndex(1)
        self.app.processEvents()
        self.assertEqual(d.lienzo_mz.vista, gmz3.TERRENO_3D)
        self.assertTrue(d.cmb_color.isEnabled())
        d.cmb_color.setCurrentIndex(d.cmb_color.findData("viridis"))
        self.app.processEvents()
        self.assertEqual(d.lienzo_mz.color, "viridis")
        d.cmb_color.setCurrentIndex(0)
        d.cmb_vista.setCurrentIndex(0)
        self.app.processEvents()
        self.assertEqual(d.visible, gui_dp.MATRIZ)
        self.assertEqual(d.cmb_turno.count(), 2)
        self.assertIn("ADT", d.lbl_mz.text())
        # solo las subunidades del turno
        self.assertEqual([n for n, _a, _r in datos.dibujo(dg)[0]], ["S1", "S2"])
        d.copiar()
        texto = self.app.clipboard().text()
        self.assertTrue(texto.startswith("Red matriz turno T1"))
        self.assertIn("Composición de la ADT", texto)
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "m.png")
            self.assertTrue(gui_dp.imagen_matriz(dg, *datos.dibujo(dg), ruta, titulo="x"))
            self.assertEqual(QImage(ruta).height(), 1150)
            self.assertGreater(os.path.getsize(ruta), 5000)
            # sobre el terreno en 3D, con una rejilla
            rej = (xs, ys, [list(f) for f in z])
            r3 = os.path.join(carpeta, "m3.png")
            self.assertTrue(gui_dp.imagen_matriz(dg, *datos.dibujo(dg), r3, titulo="x",
                                                 rejilla=rej, vista=gmz3.TERRENO_3D))
            self.assertGreater(os.path.getsize(r3), 5000)
            # malla de colores por cota, en 3D y en el plano
            for vista in (gmz3.TERRENO_3D, gmz3.PLANO):
                rm = os.path.join(carpeta, f"mm_{vista}.png")
                self.assertTrue(gui_dp.imagen_matriz(dg, *datos.dibujo(dg), rm, titulo="x",
                                                     rejilla=rej, vista=vista, color="terreno"))
                self.assertGreater(os.path.getsize(rm), 5000)
        # esquinas: la derivación J (tres tramos) sí; los nudos rectos no
        from agroft_hidraulica.gui import diagrama_matriz as gmz
        grados = {}
        for t in dg.activos:
            grados[t.a] = grados.get(t.a, 0) + 1
            grados[t.b] = grados.get(t.b, 0) + 1
        self.assertIn("J", gmz.esquinas_de(dg, grados))
        self.assertEqual(gmz.numero_valvula("S05-V05"), "V05")
        self.assertEqual(gmz.numero_valvula("VA3"), "VA3")
        # el turno sin caudal: sin dibujo y con su aviso
        d.cmb_turno.setCurrentIndex(1)
        self.app.processEvents()
        self.assertIn("calcule los turnos", d.lbl_mz.text())
        d.close()
        d.deleteLater()
        # sin datos de matriz la pestaña existe y lo dice
        d2 = gui_dp.dialogo(None, red, su_mod.identificar(red))
        d2.pestanas.setCurrentIndex(3)
        self.assertIn("No hay una red matriz", d2.lbl_mz.text())
        self.assertEqual(d2._filas_texto(), "")
        d2.close()
        d2.deleteLater()

    def test_hmax_y_caudal_iguales(self):
        """Autocompensante cuesta abajo: Hmáx lejos de la entrada (con su punto de
        referencia) y «qmáx = qm = qmín» en la leyenda, fuera del dibujo."""
        import tempfile
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp

        red = red_hidrante(n_lat=8, n_em=60, carga=118.0)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        for n in red.nodos.values():
            n.cota = 105 - 0.06 * abs(n.x)
            if n.tipo == TipoNodo.EMISOR:
                n.emisor = AC
        solver.resolver(red)
        d = dp.calcular(red)
        s = d.superficie
        self.assertGreater(s.p_max.presion, s.ho + 0.01)
        self.assertTrue(gui_dp._caudales_iguales(s))
        llamadas = []
        original = gui_dp.LienzoSubunidad._referencia
        # la imagen se pinta sin widget, con la copia de los métodos en _SinSuperficie
        gui_dp._SinSuperficie._referencia = staticmethod(
            lambda p, a, b, c: llamadas.append(c) or original(p, a, b, c))
        try:
            with tempfile.TemporaryDirectory() as carpeta:
                self.assertTrue(gui_dp.imagen(d, os.path.join(carpeta, "s.png"),
                                              cual=gui_dp.SUBUNIDAD, tema=gui_dp.TEMA_LINEAS))
        finally:
            gui_dp._SinSuperficie._referencia = staticmethod(original)
        from agroft_hidraulica.gui import lienzo as L
        self.assertIn(L.MORADO, llamadas)                     # Hmáx con su referencia
        self.assertIn(L.AZUL, llamadas)                       # y hmín

    def test_rotulos_de_la_subunidad_sin_solaparse(self):
        """Los rótulos (presiones, caudales, cotas de las curvas y tuberías) no se
        pisan entre sí ni invaden la leyenda de la derecha."""
        from qgis.PyQt.QtGui import QImage, QPainter
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp

        red = red_hidrante(n_lat=20, n_em=60, carga=118.0)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        for n in red.nodos.values():
            n.cota = 105 - 0.06 * abs(n.x) + 0.01 * abs(n.y - 100)
            if n.tipo == TipoNodo.EMISOR:
                n.emisor = AC
        solver.resolver(red)
        sup = dp.calcular(red).superficie
        for ancho, alto in ((1100, 520), (800, 420)):
            lienzo = gui_dp._SinSuperficie(sup, "Subunidad", gui_dp.TEMA_LINEAS)
            img = QImage(ancho, alto, _ARGB32())
            pintor = QPainter(img)
            gui_dp.LienzoSubunidad.pintar(lienzo, pintor, ancho, alto)
            pintor.end()
            cajas = lienzo._ocupado
            self.assertGreaterEqual(len(cajas), 6)       # Ho, hol, hm, hmín, Hmáx, qm, …
            for i, a in enumerate(cajas):
                self.assertLessEqual(a.right(), lienzo._leyenda_x)
                for b in cajas[i + 1:]:
                    self.assertFalse(a.intersects(b), (a, b))

    def test_la_subunidad_no_rotula_la_tuberia(self):
        """El diámetro y el largo están en el lateral y el portalateral; en la
        perspectiva estorbaban."""
        from qgis.PyQt.QtGui import QImage, QPainter
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp

        red = red_hidrante(n_lat=6, n_em=30)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver.resolver(red)
        sup = dp.calcular(red).superficie
        llamadas = []
        original = gui_dp._fraccion
        gui_dp._fraccion = lambda *a, **k: llamadas.append(a) or original(*a, **k)
        try:
            img = QImage(1100, 520, _ARGB32())
            pintor = QPainter(img)
            gui_dp.LienzoSubunidad.pintar(gui_dp._SinSuperficie(sup, "S", gui_dp.TEMA_LINEAS),
                                          pintor, 1100, 520)
            pintor.end()
        finally:
            gui_dp._fraccion = original
        self.assertEqual(llamadas, [])

    def test_temas_de_la_subunidad(self):
        """El tema se elige en la pestaña; con malla se pinta y la imagen sale."""
        import tempfile
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp
        from qgis.PyQt.QtGui import QImage, QPainter

        red = red_hidrante(n_lat=10, n_em=30)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver.resolver(red)
        d = gui_dp.dialogo(None, red, su_mod.identificar(red))
        d.show()
        self.app.processEvents()
        self.assertEqual(d.cmb_tema.count(), len(gui_dp.TEMAS))
        d.cmb_tema.setCurrentIndex(d.cmb_tema.findData("viridis"))
        self.assertEqual(d.lienzo_su.tema, "viridis")
        d.pestanas.setCurrentIndex(2)
        self.app.processEvents()
        self.assertIsNotNone(d.lienzo_su._rango_malla)
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "m.png")
            self.assertTrue(gui_dp.imagen(d.diagramas, ruta, cual=gui_dp.SUBUNIDAD,
                                          tema="espectral"))
            self.assertGreater(os.path.getsize(ruta), 5000)
        # con malla, los rótulos tampoco se pisan
        lienzo = gui_dp._SinSuperficie(d.diagramas.superficie, "S", "magma")
        img = QImage(1100, 520, _ARGB32())
        pintor = QPainter(img)
        gui_dp.LienzoSubunidad.pintar(lienzo, pintor, 1100, 520)
        pintor.end()
        for i, a in enumerate(lienzo._ocupado):
            for b in lienzo._ocupado[i + 1:]:
                self.assertFalse(a.intersects(b))
        d.close()
        d.deleteLater()

    def test_sin_portalateral_no_se_cae(self):
        from agroft_hidraulica.gui import diagrama_presiones as gui_dp

        eq = equivalente(ModoEmisor.EMISOR_PRESION, -0.02)
        solver.resolver(eq)
        d = gui_dp.dialogo(None, eq, su_mod.identificar(eq))
        d.show()
        self.app.processEvents()
        self.assertIn("no hay portalateral", d.lbl_pl.text())
        d.close()
        d.deleteLater()

    def test_el_boton_esta_en_el_resumen(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        def leer(*partes):
            with open(os.path.join(raiz, *partes), encoding="utf-8") as fh:
                return fh.read()

        self.assertIn('"diagrama_presiones", self.pedirAccion', leer("gui", "dock_resultados.py"))
        self.assertIn('"diagrama_presiones": "ver_diagrama_presiones"', leer("plugin.py"))
        self.assertIn("def ver_diagrama_presiones(self)", leer("acciones", "informes.py"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
