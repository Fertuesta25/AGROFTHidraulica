"""Lo que solo se puede comprobar con QGIS de verdad: el plano y el MDE.

    python3 tests/test_qgis_real.py

Los dobles de `dobles_qgis` no saben armar una composición de impresión ni
leer un GeoTIFF. Si hay un Python con QGIS instalado (variable
AGROFT_PYTHON_QGIS, o el python3 del sistema en Linux con python3-qgis), se
lanza `tests/qgis_real/comprobar.py` con él; si no, la prueba se salta.
"""

import os
import shutil
import subprocess
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))


def _python_con_qgis():
    candidatos = [os.environ.get("AGROFT_PYTHON_QGIS", "")]
    candidatos += [shutil.which(n) or "" for n in ("python3.12", "python3.13", "python3")]
    candidatos += ["/usr/bin/python3"]
    for exe in candidatos:
        if not exe or not os.path.exists(exe):
            continue
        try:
            r = subprocess.run([exe, "-c", "import qgis.core"], capture_output=True, timeout=60,
                               env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            return exe
    return None


PYTHON = _python_con_qgis()


@unittest.skipIf(PYTHON is None, "No hay un Python con QGIS instalado")
class TestQgisReal(unittest.TestCase):

    def test_plano_y_mde(self):
        r = subprocess.run([PYTHON, os.path.join(AQUI, "qgis_real", "comprobar.py")],
                           capture_output=True, text=True, timeout=600,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                                "PYTHONPATH": ""})
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("todo cuadra", r.stdout)

    def test_sectores(self):
        r = subprocess.run([PYTHON, os.path.join(AQUI, "qgis_real", "comprobar_sectores.py")],
                           capture_output=True, text=True, timeout=600,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                                "PYTHONPATH": ""})
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("todo cuadra", r.stdout)

    def test_salir_de_qgis(self):
        r = subprocess.run([PYTHON, os.path.join(AQUI, "qgis_real", "comprobar_salida.py")],
                           capture_output=True, text=True, timeout=600,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                                "PYTHONPATH": ""})
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("todo cuadra", r.stdout)

    def test_deshacer_escrituras_grandes(self):
        r = subprocess.run([PYTHON, os.path.join(AQUI, "qgis_real", "comprobar_deshacer.py")],
                           capture_output=True, text=True, timeout=600,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                                "PYTHONPATH": ""})
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("todo cuadra", r.stdout)

    def test_lotes(self):
        r = subprocess.run([PYTHON, os.path.join(AQUI, "qgis_real", "comprobar_lotes.py")],
                           capture_output=True, text=True, timeout=300,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                                "PYTHONPATH": ""})
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("todo cuadra", r.stdout)

    def test_autoprueba(self):
        r = subprocess.run([PYTHON, os.path.join(AQUI, "qgis_real", "comprobar_autoprueba.py")],
                           capture_output=True, text=True, timeout=600,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                                "PYTHONPATH": ""})
        self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
        self.assertIn("todo cuadra", r.stdout)


if __name__ == "__main__":
    unittest.main()
