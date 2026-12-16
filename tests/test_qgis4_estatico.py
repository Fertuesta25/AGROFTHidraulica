"""Lo que QGIS 4 (Qt 6) ya no tiene, buscado en el código.

    python3 tests/test_qgis4_estatico.py

La batería corre con PyQt6 cuando está, pero con dobles de QGIS; y con QGIS
3.34 real, que es Qt 5. Lo que Qt 6 o QGIS 4 quitaron puede pasar las dos y
fallar en el QGIS del usuario. Aquí se busca en el código fuente lo que se sabe
que ya no existe; lo que solo existe en una de las dos versiones tiene que ir
por `compat` o con una alternativa al lado.
"""

from __future__ import annotations

import os
import re
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: (patrón, por qué). Ninguno puede aparecer fuera de `compat.py`,
#: `diagnostico.py` y las pruebas.
PROHIBIDOS = [
    (r"\.exec_\(", "exec_() no existe en PyQt6: use exec()"),
    (r"\bQVariant\b", "QVariant no existe en PyQt6; los tipos de campo van por compat.crear_campo"),
    (r"\bQRegExp\b", "QRegExp se quitó en Qt 6: QRegularExpression"),
    (r"\bQDesktopWidget\b|\.desktop\(\)", "QDesktopWidget se quitó en Qt 6: QScreen"),
    (r"\.setMargin\(", "setMargin se quitó en Qt 6: setContentsMargins"),
    (r"writeAsVectorFormat\(", "writeAsVectorFormat se quitó en QGIS 4: V3"),
    (r"\bQgsMapLayerRegistry\b", "QgsMapLayerRegistry no existe desde QGIS 3"),
    (r"from qgis\.PyQt\.QtWidgets import[^\n]*\bQAction\b",
     "QAction está en QtGui en Qt 6: impórtela de compat"),
]
EXCEPTUADOS = {"compat.py", "diagnostico.py"}


def fuentes():
    for carpeta, subcarpetas, archivos in os.walk(RAIZ):
        subcarpetas[:] = [d for d in subcarpetas if d not in ("tests", "__pycache__", ".git")]
        for a in archivos:
            if a.endswith(".py") and a not in EXCEPTUADOS:
                yield os.path.join(carpeta, a)


class TestQgis4(unittest.TestCase):

    def test_nada_de_lo_que_qt6_y_qgis4_quitaron(self):
        hallazgos = []
        for ruta in fuentes():
            with open(ruta, encoding="utf-8") as fh:
                for n, linea in enumerate(fh, 1):
                    codigo = linea.split("#", 1)[0]
                    for patron, motivo in PROHIBIDOS:
                        if re.search(patron, codigo):
                            hallazgos.append(f"{os.path.relpath(ruta, RAIZ)}:{n}: {motivo}")
        self.assertEqual(hallazgos, [], "\n".join(hallazgos))

    def test_los_enumerados_sin_clase_llevan_alternativa(self):
        """`Qt.AlignLeft` y compañía solo valen en Qt 5; en Qt 6 van con su clase.

        Se aceptan si la misma línea (o la anterior) mira antes con getattr o
        hasattr, que es como se hace donde no se usa compat.
        """
        patron = re.compile(r"\bQt\.(?!PenStyle|ToolButtonStyle|AlignmentFlag)[A-Z][A-Za-z]+\b")
        hallazgos = []
        for ruta in fuentes():
            with open(ruta, encoding="utf-8") as fh:
                lineas = fh.readlines()
            for n, linea in enumerate(lineas, 1):
                codigo = linea.split("#", 1)[0]
                if '"' in codigo and patron.search(codigo.split('"')[0]) is None:
                    continue
                if patron.search(codigo):
                    contexto = lineas[max(0, n - 3):n]
                    if not any("getattr" in c or "hasattr" in c for c in contexto):
                        hallazgos.append(f"{os.path.relpath(ruta, RAIZ)}:{n}: {codigo.strip()}")
        self.assertEqual(hallazgos, [], "\n".join(hallazgos))


if __name__ == "__main__":
    unittest.main(verbosity=2)
