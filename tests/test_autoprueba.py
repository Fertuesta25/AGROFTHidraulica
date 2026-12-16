"""La autoprueba: el informe y la acción que la lanza.

    python3 tests/test_autoprueba.py

La autoprueba de verdad corre en QGIS (`tests/qgis_real/comprobar_autoprueba.py`);
aquí se comprueba el informe y que la barra la lance y enseñe el resultado.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestAutoprueba(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()

    def tearDown(self):
        self.plugin.unload()

    def _informe(self, falla=True):
        from agroft_hidraulica import autoprueba as a

        inf = a.Informe(cabecera=["QGIS 4.2.2 · Qt 6.11"])
        inf.pasos.append(a.Paso("dibujar", a.OK, "616 nodos", 0.1))
        inf.pasos.append(a.Paso("EPANET", a.OMITIDO, "omitido: sin motor", 0.0))
        if falla:
            inf.pasos.append(a.Paso("diálogos", a.FALLA, "Traceback...\nAttributeError: x", 0.2))
        return inf

    def test_texto_del_informe(self):
        inf = self._informe()
        texto = inf.texto()
        self.assertEqual(inf.fallos, 1)
        self.assertIn("QGIS 4.2.2", texto)
        self.assertIn("AttributeError: x", texto)
        self.assertIn("1 paso(s) fallaron", texto)
        self.assertIn("Todo pasó.", self._informe(falla=False).texto())

    def test_avisos_de_api_obsoleta(self):
        """0.107: los DeprecationWarning que salen de archivos del plugin se cuentan."""
        import warnings

        from agroft_hidraulica import autoprueba as a

        carpeta = os.path.dirname(os.path.abspath(a.__file__))
        propio = warnings.WarningMessage("x() is deprecated: use y()", DeprecationWarning,
                                         os.path.join(carpeta, "gis", "plano.py"), 284)
        ajeno = warnings.WarningMessage("otra cosa", DeprecationWarning, "/usr/lib/x.py", 1)
        otro = warnings.WarningMessage("no es obsoleto", UserWarning,
                                       os.path.join(carpeta, "gis", "plano.py"), 3)
        self.assertEqual(a._paso_obsoletos([ajeno, otro]).estado, a.OK)
        paso = a._paso_obsoletos([propio, propio, ajeno])
        self.assertEqual(paso.estado, a.AVISO)
        self.assertIn("1 uso(s)", paso.detalle)
        self.assertIn("plano.py:284", paso.detalle)
        inf = self._informe(falla=False)
        inf.pasos.append(paso)
        self.assertIn("plano.py:284", inf.texto())
        self.assertEqual(inf.fallos, 0)

    def test_la_barra_la_lanza_y_muestra_el_informe(self):
        from agroft_hidraulica import autoprueba as a
        from agroft_hidraulica.gui import dialogo_autoprueba as dlg

        vistos = []
        original_e, original_d = a.ejecutar, dlg.DialogoAutoprueba.exec
        a.ejecutar = lambda iface=None, progreso=None: (
            progreso(0, 2, "dibujar"), progreso(2, 2, ""), self._informe())[-1]
        dlg.DialogoAutoprueba.exec = lambda d: vistos.append(d.texto.toPlainText()) or 1
        try:
            self.plugin.despachar("autoprueba")
        finally:
            a.ejecutar, dlg.DialogoAutoprueba.exec = original_e, original_d
        self.assertIn("diálogos", vistos[0])
        self.assertIn("fallaron", self.plugin.panel.log.toPlainText())

    def test_copiar(self):
        from agroft_hidraulica.gui.dialogo_autoprueba import DialogoAutoprueba
        from qgis.PyQt.QtWidgets import QApplication

        d = DialogoAutoprueba(None, self._informe())
        d.copiar()
        self.assertIn("AttributeError", QApplication.clipboard().text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
