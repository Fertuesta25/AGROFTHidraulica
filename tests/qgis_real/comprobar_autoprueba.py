"""La autoprueba del plugin, corrida en QGIS de verdad (sin interfaz).

Lo lanza `tests/test_qgis_real.py`. Termina con 0 si todo pasa.
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))))

from qgis.core import QgsApplication, QgsProject  # noqa: E402

app = QgsApplication([], True)
app.initQgis()

from agroft_hidraulica import autoprueba  # noqa: E402

antes = len(QgsProject.instance().mapLayers())
informe = autoprueba.ejecutar()
print(informe.texto())
despues = len(QgsProject.instance().mapLayers())
if despues != antes:
    print(f"quedaron {despues - antes} capas en el proyecto")
    sys.exit(1)
print("todo cuadra" if not informe.fallos else "")
sys.exit(1 if informe.fallos else 0)
