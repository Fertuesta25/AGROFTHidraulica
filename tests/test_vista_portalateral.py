"""La vista previa del portalateral sale igual que lo que genera (0.140.0).

    python3 tests/test_vista_portalateral.py

Mientras se dibuja con la digitalización de QGIS, el plugin pinta los
laterales que van saliendo y el hidrante. La vista previa usa la misma
planificación que el generador: aquí se comprueba que el número de laterales,
las salidas y el hidrante coinciden, con el hidrante al inicio, al centro y al
final y con la subunidad recortando.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, instalar, instalar_pyqt  # noqa: E402

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import geometria as geo            # noqa: E402
from agroft_hidraulica.core.catalogo import (                  # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import ParametrosProyecto     # noqa: E402
from agroft_hidraulica.gui.generadores import (                # noqa: E402
    ConfigLateral,
    ConfigPortalateral,
    generar_portalateral,
    vista_portalateral,
)

#: una subunidad con una esquina cortada: los laterales no miden todos lo mismo
SUBUNIDAD = geo.Poligono(exterior=[(0, 0), (100, 0), (100, 60), (30, 100), (0, 100)],
                         nombre="S1")


def _cfg(hidrante="inicio", lados="auto", por_linea=2, sector=SUBUNIDAD):
    cl = ConfigLateral(emisor=catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h"),
                       separacion=1.0, equivalente=True)
    return ConfigPortalateral(separacion_laterales=7.8, lados=lados, largo_lateral=200.0,
                              config_lateral=cl, material="PVC", telescopico=False,
                              sector=sector, hidrante=hidrante, laterales_por_linea=por_linea,
                              entre_laterales=1.0)


def _generar(trazo, cfg):
    nodos, tramos = Capa(CAMPOS_NODOS, "n"), Capa(CAMPOS_TRAMOS, "t")
    generar_portalateral(nodos, tramos, trazo, cfg, catalogo_por_defecto(), ParametrosProyecto())
    laterales = [f for f in tramos.features if f["tipo"] == "lateral"]
    hidrantes = [f.geometry().asPoint() for f in nodos.features if f["tipo"] == "hidrante"]
    return laterales, hidrantes


class TestVistaComoElGenerador(unittest.TestCase):

    def test_mismos_laterales_e_hidrante(self):
        for hidrante in ("inicio", "centro", "final"):
            for lados in ("auto", "ambos"):
                for trazo in ([(-5, 50), (105, 50)], [(5, 50), (95, 50)]):
                    with self.subTest(hidrante=hidrante, lados=lados, trazo=trazo[0]):
                        cfg = _cfg(hidrante, lados)
                        vista = vista_portalateral(trazo, cfg)
                        laterales, hidrantes = _generar(trazo, cfg)
                        self.assertEqual(len(vista.laterales), len(laterales))
                        self.assertEqual(len(hidrantes), 1)
                        self.assertAlmostEqual(vista.hidrante[0], hidrantes[0].x(), places=6)
                        self.assertAlmostEqual(vista.hidrante[1], hidrantes[0].y(), places=6)
                        largo_vista = sum(geo.longitud(s) for s in vista.laterales)
                        largo_gen = sum(f["longitud"] or 0.0 for f in laterales)
                        # el lateral generado acaba en su último emisor: medio
                        # metro antes, como mucho, que el alcance de la vista
                        self.assertLess(abs(largo_vista - largo_gen), 0.6 * len(laterales) + 0.01)

    def test_los_laterales_no_salen_de_la_subunidad(self):
        vista = vista_portalateral([(0, 99.6), (25, 99.6)], _cfg(por_linea=1))
        self.assertTrue(vista.laterales)
        for inicio, fin in vista.laterales:
            self.assertGreaterEqual(fin[1], -0.01)
            self.assertLessEqual(fin[1], 100.01)
            self.assertLess(fin[1], inicio[1], "pegado al lindero de arriba: todos hacia adentro")

    def test_sin_subunidad_largo_fijo_a_los_dos_lados(self):
        cfg = _cfg(lados="auto", por_linea=1, sector=None)
        cfg.largo_lateral = 20.0
        vista = vista_portalateral([(0, 0), (40, 0)], cfg)
        self.assertEqual(len(vista.laterales), 2 * vista.salidas)
        for seg in vista.laterales:
            self.assertAlmostEqual(geo.longitud(seg), 20.0)

    def test_trazo_vacio(self):
        self.assertEqual(vista_portalateral([(0, 0)], _cfg()).laterales, [])
        self.assertIsNone(vista_portalateral([], _cfg()).hidrante)


if __name__ == "__main__":
    unittest.main()
