"""0.97: el gotero del diseño agronómico se filtra por modelo y por texto."""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import agronomia as ag                       # noqa: E402
from agroft_hidraulica.core import estado as est                         # noqa: E402
from agroft_hidraulica.core.catalogo import (                            # noqa: E402
    catalogo_emisores_por_defecto, familia_emisor)

try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv            # noqa: E402
except ImportError:                                                      # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                                         # noqa: E402


class Familia(unittest.TestCase):

    def test_nombres(self):
        casos = {
            "Rivulis Hydro PC 1.6 L/h": "Rivulis Hydro PC",
            "Rivulis Hydro PCND 1.35 L/h": "Rivulis Hydro PCND",
            "Rivulis T-Tape 508 (16 mm) 1 L/h": "Rivulis T-Tape",
            "Rivulis Ro-Drip 708 (22 mm) 0.9 L/h": "Rivulis Ro-Drip",
            "Gotero AC 2.3 L/h": "Gotero AC",
            "Microaspersor 35 L/h": "Microaspersor",
            "Aspersor 1.8 m3/h": "Aspersor",
            "Mi gotero raro": "Mi gotero raro",
        }
        for nombre, familia in casos.items():
            with self.subTest(nombre=nombre):
                self.assertEqual(familia_emisor(nombre), familia)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class FiltroEnLaVentana(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, _p, _i = cv._preparar_entorno()
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        cls.Dialogo = DialogoAgronomia
        cls.catalogo = catalogo_emisores_por_defecto()

    def setUp(self):
        self.d = self.Dialogo(None, catalogo_emisores=self.catalogo)

    def tearDown(self):
        self.d.deleteLater()

    def nombres(self):
        return [self.d.cmb_emisor.itemData(i).nombre for i in range(1, self.d.cmb_emisor.count())]

    def familia(self, fam):
        self.d.cmb_familia.setCurrentIndex(self.d.cmb_familia.findData(fam))

    def test_modelos_de_goteo(self):
        fams = [self.d.cmb_familia.itemData(i) for i in range(self.d.cmb_familia.count())]
        self.assertEqual(fams[0], "")
        for fam in ("Gotero AC", "Gotero NC", "Rivulis Hydro PC", "Rivulis Hydro PCND",
                    "Rivulis T-Tape", "Rivulis Ro-Drip"):
            self.assertIn(fam, fams)
        self.assertNotIn("Microaspersor", fams)
        self.assertIn("(5)", self.d.cmb_familia.itemText(fams.index("Rivulis Hydro PC")))

    def test_filtrar_por_modelo(self):
        self.familia("Rivulis Ro-Drip")
        self.assertTrue(self.nombres())
        self.assertTrue(all(n.startswith("Rivulis Ro-Drip") for n in self.nombres()))
        self.assertIsNone(self.d.cmb_emisor.itemData(0), "a mano sigue primero")

    def test_buscar_texto(self):
        self.familia("Rivulis T-Tape")
        self.d.txt_buscar_emisor.setText("508 0.75")
        self.assertEqual(self.nombres(), ["Rivulis T-Tape 508 (16 mm) 0.75 L/h"])
        self.d.txt_buscar_emisor.setText("16 MM 2 l/h")
        self.assertTrue(all("(16 mm)" in n for n in self.nombres()))

    def test_filtrar_no_cambia_el_elegido(self):
        self.familia("Rivulis Hydro PC")
        i = self.nombres().index("Rivulis Hydro PC 1.6 L/h") + 1
        self.d.cmb_emisor.setCurrentIndex(i)
        self.familia("Rivulis T-Tape")
        self.assertEqual(self.d.emisor_elegido_nombre(), "Rivulis Hydro PC 1.6 L/h")
        self.assertIn("Rivulis Hydro PC 1.6 L/h", self.nombres())
        self.assertAlmostEqual(self.d.spn_q.value(), 1.6)

    def test_al_reabrir_va_al_modelo_del_guardado(self):
        datos = ag.DatosAgronomicos(emisor="Rivulis T-Tape 508 (16 mm) 1 L/h", q_emisor=1.0)
        datos = est.de_dict(ag.DatosAgronomicos, est.a_dict(datos))
        otra = self.Dialogo(None, catalogo_emisores=self.catalogo, datos=datos)
        try:
            self.assertEqual(otra.cmb_familia.currentData(), "Rivulis T-Tape")
            self.assertEqual(otra.emisor_elegido_nombre(), "Rivulis T-Tape 508 (16 mm) 1 L/h")
        finally:
            otra.deleteLater()

    def test_microaspersion_cambia_los_modelos(self):
        self.familia("Rivulis T-Tape")
        i = self.d.cmb_sistema.findData(ag.Sistema.MICROASPERSION.value)
        self.d.cmb_sistema.setCurrentIndex(i)
        self.assertEqual(self.d.cmb_familia.currentData(), "")
        fams = [self.d.cmb_familia.itemData(i) for i in range(self.d.cmb_familia.count())]
        self.assertEqual(fams, ["", "Microaspersor"])


if __name__ == "__main__":
    unittest.main()
