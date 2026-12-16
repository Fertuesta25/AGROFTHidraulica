"""Memoria de cálculo: qué secciones salen, y que Qt la escriba en PDF y ODT.

    python3 tests/test_memoria.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dobles_qgis as D                                      # noqa: E402

D.instalar()
D.instalar_pyqt()

from agroft_hidraulica.core import adt as adt_mod            # noqa: E402
from agroft_hidraulica.core import memoria as mem            # noqa: E402
from agroft_hidraulica.core import metrado as met            # noqa: E402
from agroft_hidraulica.core import solver as solver_mod      # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba          # noqa: E402
from agroft_hidraulica.core.catalogo import Tuberia          # noqa: E402
from agroft_hidraulica.core.red import (                     # noqa: E402
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

try:
    from qgis.PyQt.QtWidgets import QApplication
    HAY_QT = True
except ImportError:
    HAY_QT = False

PVC = Tuberia("PVC", "C-10", "110 mm", 110.0, 99.4, 10.0, 150.0, 0.0015,
              espesor_mm=5.3, costo=25.0)


def red_bombeo() -> Red:
    red = Red(parametros=ParametrosProyecto(nombre="Lote 7"))
    red.parametros.incluir_perdidas_locales = False
    red.add_nodo(Nodo("W", TipoNodo.BOMBEO, 0, 0, 100.0, carga_fija=100.0))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 2, 0, 100.0))
    red.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 802, 0, 95.0, demanda_m3s=0.012))
    red.add_tramo(Tramo("P", TipoTramo.BOMBA, "W", "B", 2.0,
                        bomba=CurvaBomba.de_un_punto(0.012, 50.0)))
    red.add_tramo(Tramo("I", TipoTramo.IMPULSION, "B", "H", 800.0, tuberia=PVC))
    return red


class TestSecciones(unittest.TestCase):

    def test_sin_calcular_solo_lo_que_hay(self):
        html = mem.componer(mem.DatosMemoria(red=red_bombeo()))
        self.assertIn("Criterios de diseño", html)
        self.assertIn("Descripción de la red", html)
        self.assertIn("Metrado", html)
        self.assertNotIn("Resultados hidráulicos", html)
        self.assertNotIn("Golpe de ariete", html)
        self.assertNotIn("Diseño agronómico", html)
        self.assertIn("Lote 7", html, "sin nombre de proyecto se usa el de los parámetros")

    def test_calculada_trae_hidraulica_verificaciones_y_bombeo(self):
        red = red_bombeo()
        rs = solver_mod.resolver(red)
        html = mem.componer(mem.DatosMemoria(
            red=red, res_solver=rs, res_adt=adt_mod.calcular_adt(red),
            motor="solver interno",
        ))
        for seccion in ("Resultados hidráulicos", "Altura dinámica total",
                        "Verificación de la presión nominal", "Golpe de ariete",
                        "Metrado"):
            self.assertIn(seccion, html)
        self.assertIn("parada de la bomba P", html)
        self.assertIn("PVC C-10 110 mm", html)

    def test_los_tramos_van_en_orden_natural(self):
        """Visto en la memoria de un proyecto real: M1, M10, M11… M2."""
        red = Red(parametros=ParametrosProyecto(nombre="Orden"))
        red.parametros.incluir_perdidas_locales = False
        red.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 0, 100.0, carga_fija=130.0))
        anterior = "R"
        for i in range(1, 12):
            red.add_nodo(Nodo(f"N{i}", TipoNodo.HIDRANTE, 10 * i, 0, 100.0,
                              demanda_m3s=0.001))
            red.add_tramo(Tramo(f"M{i}", TipoTramo.MATRIZ, anterior, f"N{i}", 10.0,
                                tuberia=PVC))
            anterior = f"N{i}"
        solver_mod.resolver(red)
        html = mem.componer(mem.DatosMemoria(red=red))
        posiciones = [html.index(f">M{i}<") for i in (1, 2, 9, 10, 11)]
        self.assertEqual(posiciones, sorted(posiciones))

    def test_las_secciones_se_numeran_seguidas(self):
        red = red_bombeo()
        solver_mod.resolver(red)
        html = mem.componer(mem.DatosMemoria(red=red))
        numeros = [int(p.split(".")[0]) for p in html.split("<h2>")[1:]]
        self.assertEqual(numeros, list(range(1, len(numeros) + 1)))

    def test_el_texto_del_usuario_se_escapa(self):
        html = mem.componer(mem.DatosMemoria(red=red_bombeo(), proyecto="A<b>&C",
                                             avisos=["x < y"]))
        self.assertIn("A&lt;b&gt;&amp;C", html)
        self.assertIn("x &lt; y", html)

    def test_usa_el_metrado_que_se_le_pase(self):
        red = red_bombeo()
        m = met.calcular(red, desperdicio_pct=10)
        html = mem.componer(mem.DatosMemoria(red=red, metrado=m, moneda="S/"))
        self.assertIn("880.0", html)           # 800 m + 10 %
        self.assertIn("S/", html)

    def test_las_tablas_ajenas_llevan_marco(self):
        red = red_bombeo()
        solver_mod.resolver(red)
        html = mem.componer(mem.DatosMemoria(red=red))
        self.assertNotIn("<table cellspacing='0' cellpadding='3'>", html)


@unittest.skipUnless(HAY_QT, "se necesita PyQt5 o PyQt6")
class TestArchivos(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])
        from agroft_hidraulica.gui import exportar
        cls.ex = exportar
        red = red_bombeo()
        solver_mod.resolver(red)
        cls.html = mem.componer(mem.DatosMemoria(red=red, proyecto="Neshuya"))
        cls.dir = tempfile.mkdtemp()

    def test_pdf(self):
        ruta = self.ex.exportar(self.html, os.path.join(self.dir, "m.pdf"))
        with open(ruta, "rb") as fh:
            self.assertEqual(fh.read(5), b"%PDF-")
        self.assertGreater(os.path.getsize(ruta), 5000)

    def test_odt_lleva_el_texto(self):
        ruta = self.ex.exportar(self.html, os.path.join(self.dir, "m.odt"))
        with zipfile.ZipFile(ruta) as z:
            contenido = z.read("content.xml").decode("utf-8")
        self.assertIn("Neshuya", contenido)
        self.assertIn("Golpe de ariete", contenido)

    def test_html(self):
        ruta = self.ex.exportar(self.html, os.path.join(self.dir, "m.html"))
        with open(ruta, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), self.html)

    def test_extension_desconocida_sale_en_pdf(self):
        ruta = self.ex.exportar(self.html, os.path.join(self.dir, "m.doc"))
        self.assertTrue(ruta.endswith("m.pdf"))
        self.assertTrue(os.path.isfile(ruta))


if __name__ == "__main__":
    unittest.main(verbosity=2)
