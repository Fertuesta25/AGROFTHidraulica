"""Exportar a AutoCAD: el escritor DXF R12 y las capas de la red.

    python3 tests/test_exportar_cad.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.core import exportar_cad as cad          # noqa: E402
from agroft_hidraulica.core import solver                       # noqa: E402
from agroft_hidraulica.core.dxf import Dxf, nombre_capa         # noqa: E402
from test_adt_reductoras import red_dos_reductoras              # noqa: E402


def pares(texto: str):
    """El DXF como lista de (código, valor)."""
    lineas = texto.split("\r\n")
    if lineas and lineas[-1] == "":
        lineas.pop()
    assert len(lineas) % 2 == 0, "códigos y valores deben ir de a dos"
    return [(int(lineas[i].strip()), lineas[i + 1]) for i in range(0, len(lineas), 2)]


class TestDxf(unittest.TestCase):

    def test_estructura(self):
        d = Dxf()
        c = d.capa("Riego matriz", 5)
        self.assertEqual(c, "RIEGO_MATRIZ")
        b = d.bloque("VALVULA")
        d.linea((0, 0), (1, 0), en=b)
        d.polilinea([(0, 0), (10, 0), (10, 5)], c, cerrada=True)
        d.texto((5, 2), "Ø110 PN6", 1.5, c, 30.0)
        d.insertar("VALVULA", (3, 3), c, 2.0, 45.0)
        d.circulo((1, 1), 0.5, c)
        p = pares(d.texto_dxf())
        valores = [v for _c, v in p]
        self.assertEqual(p[-1], (0, "EOF"))
        self.assertEqual(valores.count("SECTION"), 4)
        self.assertIn("AC1009", valores)
        self.assertIn("RIEGO_MATRIZ", valores)
        self.assertIn("VERTEX", valores)
        self.assertEqual(valores.count("SEQEND"), 1)
        self.assertIn("Ø110 PN6", valores)
        self.assertEqual(d.cuenta["RIEGO_MATRIZ"], 4)
        # la extensión del dibujo
        i = valores.index("$EXTMAX")
        self.assertEqual(p[i + 1], (10, "10"))

    def test_nombre_capa(self):
        self.assertEqual(nombre_capa("Subunidades T1 ñandú"), "SUBUNIDADES_T1_NANDU")
        self.assertEqual(len(nombre_capa("x" * 50)), 31)

    def test_guardar_en_cp1252(self):
        d = Dxf()
        d.texto((0, 0), "Válvula Ø63", 1.0)
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "a.dxf")
            d.guardar(ruta)
            crudo = open(ruta, "rb").read()
        self.assertIn("Válvula Ø63".encode("cp1252"), crudo)


class TestExportarRed(unittest.TestCase):

    def setUp(self):
        self.red = red_dos_reductoras()
        self.red.tramos["VAA"].subunidad = "S1"
        self.red.tramos["VAB"].subunidad = "S2"
        solver.resolver(self.red)
        anillo = [(0, 40), (30, 40), (30, 60), (0, 60)]
        self.poligonos = [("S1", "S1", "1", anillo), ("S2", "S2", "", [(x + 300, y) for x, y in anillo])]

    def test_capas_por_tipo(self):
        op = cad.OpcionesCad(emisores=True, curvas=True)
        curvas = {100.0: [[(0, 0), (10, 10), (20, 20), (30, 30), (40, 40), (50, 50), (60, 60)]],
                  101.0: [[(0, 5), (10, 15)]]}
        dxf, resumen = cad.construir(self.red, op, None, self.poligonos, curvas,
                                     turno_de={1: "T2"})
        capas = resumen.capas
        for nombre in ("RIEGO_MATRIZ", "RIEGO_LATERAL", "RIEGO_VALVULAS", "RIEGO_FUENTE",
                       "RIEGO_EMISORES", "RIEGO_SUBUNIDADES_T1", "RIEGO_SUBUNIDADES_T2",
                       "RIEGO_CURVAS_MAESTRAS", "RIEGO_CURVAS", "RIEGO_TXT_CURVAS"):
            self.assertIn(nombre, capas, nombre)
        self.assertEqual(capas["RIEGO_VALVULAS"], 2)
        self.assertEqual(capas["RIEGO_EMISORES"], 40)
        valores = [v for _c, v in pares(dxf.texto_dxf())]
        self.assertIn("S1", valores)                             # nombre de la válvula
        self.assertTrue(any(v.startswith("Ø") for v in valores))   # diámetros rotulados

    def test_solo_un_turno(self):
        op = cad.OpcionesCad()
        solo = {"M", "CA", "VAA"} | {f"TEA{j}" for j in range(20)}
        _dxf, resumen = cad.construir(self.red, op, None, self.poligonos, None,
                                      solo_tramos=solo, solo_poligonos={0})
        self.assertEqual(resumen.capas["RIEGO_VALVULAS"], 1)
        self.assertEqual(resumen.capas["RIEGO_LATERAL"], 1)       # 20 tramos, una tirada
        self.assertNotIn("RIEGO_SUBUNIDADES_T2", resumen.capas)

    def test_tiradas_continuas(self):
        """Los 20 tramos de cada lateral y el portalateral partido salen como una
        polilínea por tirada, con un solo rótulo."""
        tiradas = cad.cadenas(self.red, lambda t: [(self.red.nodos[t.nodo_ini].x, self.red.nodos[t.nodo_ini].y),
                                                   (self.red.nodos[t.nodo_fin].x, self.red.nodos[t.nodo_fin].y)])
        laterales = [p for tipo, _e, p in tiradas if tipo == cad.TipoTramo.LATERAL]
        self.assertEqual(len(laterales), 2)
        self.assertEqual(sorted(len(p) for p in laterales), [21, 21])
        for lat in laterales:                        # en orden, sin idas y vueltas
            xs = [x for x, _y in lat]
            self.assertTrue(xs == sorted(xs) or xs == sorted(xs, reverse=True), xs)

    def test_nombre_diametro(self):
        t = self.red.tramos["M"]
        self.assertTrue(cad.nombre_diametro(t).startswith("Ø"))
        self.assertEqual(cad.nombre_diametro(self.red.tramos["VAA"]), "")


if __name__ == "__main__":
    unittest.main()
