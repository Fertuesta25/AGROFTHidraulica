"""Metrado: tuberías, elementos, accesorios por topología y el libro .xlsx.

    python3 tests/test_metrado.py
"""

from __future__ import annotations

import csv
import os
import sys
import tempfile
import math
import unittest
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from core import metrado as met             # noqa: E402
from core import xlsx                       # noqa: E402
from core.bomba import CurvaBomba           # noqa: E402
from core.catalogo import Emisor, Tuberia   # noqa: E402
from core.red import (                      # noqa: E402
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    TipoValvula,
    Tramo,
)

try:
    import openpyxl
    HAY_OPENPYXL = True
except ImportError:
    HAY_OPENPYXL = False

MATRIZ = Tuberia("PVC", "C-7.5", "90 mm", 90.0, 84.4, 7.5, 150.0, 0.0015, costo=12.0)
PORTA = Tuberia("PVC", "C-5", "63 mm", 63.0, 59.4, 5.0, 150.0, 0.0015, costo=6.0)
LATERAL = Tuberia("PE riego", "PN-2.5", "16 mm", 16.0, 13.6, 2.5, 140.0, 0.007, costo=0.8)
GOTERO = Emisor("Gotero 2 L/h", "gotero", 2.0, 0.0, 2.0, 10.0, 7.0, 35.0, costo=0.15)


def red_tipo() -> Red:
    """Bomba → matriz en L (codo) → portalateral con dos laterales de 3 goteros.

    W(pozo) -P- B ─M1─ C ─M2─ H ─PL1─ Q1 ─PL2─ Q2
                  (esquina a 90°)       │         │
                                        L1…       L2…
    """
    red = Red(parametros=ParametrosProyecto())
    red.add_nodo(Nodo("W", TipoNodo.BOMBEO, 0, 0, 100, carga_fija=98))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 2, 0, 100))
    red.add_nodo(Nodo("C", TipoNodo.UNION, 102, 0, 100))       # esquina
    red.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 102, 100, 100))
    red.add_nodo(Nodo("Q1", TipoNodo.UNION, 102, 110, 100))
    red.add_nodo(Nodo("Q2", TipoNodo.UNION, 102, 120, 100))
    red.add_tramo(Tramo("P", TipoTramo.BOMBA, "W", "B", 2,
                        bomba=CurvaBomba.de_un_punto(0.005, 30, nombre="F 50/200")))
    red.add_tramo(Tramo("M1", TipoTramo.MATRIZ, "B", "C", 100, tuberia=MATRIZ))
    red.add_tramo(Tramo("M2", TipoTramo.MATRIZ, "C", "H", 100, tuberia=MATRIZ))
    red.add_tramo(Tramo("PL1", TipoTramo.PORTALATERAL, "H", "Q1", 10, tuberia=PORTA))
    red.add_tramo(Tramo("PL2", TipoTramo.PORTALATERAL, "Q1", "Q2", 10, tuberia=PORTA))
    for q in ("Q1", "Q2"):
        ant = q
        y = 110 if q == "Q1" else 120
        for i in range(1, 4):
            nid = f"{q}E{i}"
            red.add_nodo(Nodo(nid, TipoNodo.EMISOR, 102 + i * 1.0, y, 100, emisor=GOTERO))
            red.add_tramo(Tramo(f"{q}L{i}", TipoTramo.LATERAL, ant, nid, 1.0,
                                tuberia=LATERAL))
            ant = nid
    return red


def cantidades(m, categoria):
    return {p.descripcion: p.cantidad for p in m.totales() if p.categoria == categoria}


class TestTuberias(unittest.TestCase):

    def test_metros_por_clase_y_diametro(self):
        tub = cantidades(met.calcular(red_tipo()), "Tubería")
        self.assertAlmostEqual(tub["PVC C-7.5 90 mm"], 200.0)
        self.assertAlmostEqual(tub["PVC C-5 63 mm"], 20.0)
        self.assertAlmostEqual(tub["PE riego PN-2.5 16 mm"], 6.0)

    def test_la_bomba_no_suma_metros(self):
        tub = cantidades(met.calcular(red_tipo()), "Tubería")
        self.assertAlmostEqual(sum(tub.values()), 226.0)

    def test_el_desperdicio_mayora_solo_la_tuberia(self):
        m = met.calcular(red_tipo(), desperdicio_pct=5)
        self.assertAlmostEqual(cantidades(m, "Tubería")["PVC C-7.5 90 mm"], 210.0)
        self.assertEqual(cantidades(m, "Emisor")["Gotero 2 L/h"], 6)
        self.assertTrue(any("5 %" in n for n in m.notas))

    def test_costo(self):
        m = met.calcular(red_tipo(), accesorios=False, valvula_subunidad="")
        esperado = 200 * 12.0 + 20 * 6.0 + 6 * 0.8 + 6 * 0.15
        self.assertAlmostEqual(m.total, esperado)

    def test_un_tramo_sin_tubo_se_avisa(self):
        red = red_tipo()
        red.tramos["M2"].tuberia = None
        m = met.calcular(red)
        self.assertTrue(any("M2" in n for n in m.notas))


class TestElementos(unittest.TestCase):

    def test_emisores_bomba_e_hidrante(self):
        m = met.calcular(red_tipo())
        self.assertEqual(cantidades(m, "Emisor"), {"Gotero 2 L/h": 6})
        self.assertEqual(cantidades(m, "Bomba"), {"Bomba F 50/200": 1})
        self.assertEqual(sum(cantidades(m, "Hidrante").values()), 1)

    def test_valvula_por_tipo_y_diametro(self):
        red = red_tipo()
        red.add_nodo(Nodo("V2", TipoNodo.UNION, 102, 101, 100))
        red.add_tramo(Tramo("V", TipoTramo.VALVULA, "H", "V2", 0.0,
                            valvula=TipoValvula.PRV, consigna=20, diametro_valvula=63))
        val = cantidades(met.calcular(red, valvula_subunidad=""), "Válvula")
        self.assertEqual(val, {"PRV (Válvula Reductora de Presión) Ø 63 mm": 1})

    def test_una_valvula_por_subunidad(self):
        red = red_tipo()
        m = met.calcular(red)
        val = {k: v for k, v in cantidades(m, "Válvula").items() if "subunidad" in k}
        from agroft_hidraulica.core import subunidades as sub_mod

        self.assertEqual(sum(val.values()), len(sub_mod.identificar(red)))
        self.assertTrue(all(k.startswith("Válvula hidráulica de subunidad") for k in val))
        self.assertTrue(any("abre y cierra cada turno" in n for n in m.notas))
        manual = cantidades(met.calcular(red, valvula_subunidad="manual"), "Válvula")
        self.assertTrue(any(k.startswith("Válvula manual") for k in manual))

    def test_no_se_cuenta_si_ya_hay_una_valvula_a_la_entrada(self):
        red = red_tipo()
        from agroft_hidraulica.core import subunidades as sub_mod

        antes = len(sub_mod.identificar(red))
        su = sub_mod.identificar(red)[0]
        padre = red.arbol()
        llega = red.tramos[padre[su.cabecera][1]]
        llega.tipo = TipoTramo.VALVULA
        llega.valvula = TipoValvula.PRV
        val = cantidades(met.calcular(red), "Válvula")
        de_subunidad = sum(v for k, v in val.items() if "subunidad" in k)
        self.assertEqual(de_subunidad, antes - 1)


class TestAccesorios(unittest.TestCase):

    def setUp(self):
        self.acc = cantidades(met.calcular(red_tipo()), "Accesorio")

    def test_codo_en_la_esquina_de_la_matriz(self):
        self.assertEqual(self.acc.get("Codo 90° PVC 90 mm"), 1)

    def test_reduccion_de_matriz_a_portalateral(self):
        self.assertEqual(self.acc.get("Reducción PVC 90 mm × 63 mm"), 1)

    def test_conector_por_lateral_y_no_tee(self):
        self.assertEqual(self.acc.get("Conector inicial de lateral 16 mm"), 2)
        self.assertNotIn("Tee PVC 63 mm", self.acc)

    def test_final_de_linea_por_lateral(self):
        self.assertEqual(self.acc.get("Final de línea 16 mm"), 2)

    def test_tapon_al_final_del_portalateral(self):
        self.assertEqual(self.acc.get("Tapón PVC 63 mm"), None,
                         "Q2 tiene su lateral: no es un extremo ciego")

    def test_los_goteros_en_linea_no_llevan_pieza(self):
        self.assertFalse(any("16 mm" in d and "Codo" in d for d in self.acc))

    def test_tee_y_reduccion(self):
        red = red_tipo()
        red.add_nodo(Nodo("X", TipoNodo.UNION, 52, -50, 100))
        red.add_tramo(Tramo("R", TipoTramo.SECUNDARIA, "X", "B", 70, tuberia=PORTA))
        # B ahora tiene P (bomba), M1 y R: dos tuberías → quiebre, no tee
        red.add_nodo(Nodo("Y", TipoNodo.UNION, 52, 0, 100))
        red.tramos["M1"].nodo_fin = "Y"
        red.tramos["M1"].longitud = 50
        red.add_tramo(Tramo("M1b", TipoTramo.MATRIZ, "Y", "C", 50, tuberia=MATRIZ))
        red.add_nodo(Nodo("Z", TipoNodo.UNION, 52, 30, 100))
        red.add_tramo(Tramo("S", TipoTramo.SECUNDARIA, "Y", "Z", 30, tuberia=PORTA))
        acc = cantidades(met.calcular(red), "Accesorio")
        # la derivación S es de 63 mm: la tee es reductora
        self.assertEqual(acc.get("Tee reductora PVC 90 mm × 63 mm"), 1)
        self.assertEqual(acc.get("Tapón PVC 63 mm"), 2)       # Z y X, ciegos

    def test_se_pueden_omitir(self):
        m = met.calcular(red_tipo(), accesorios=False, valvula_subunidad="")
        self.assertEqual(cantidades(m, "Accesorio"), {})
        self.assertFalse(any(p.estimado for p in m.partidas))

    def test_quedan_marcados_como_estimados(self):
        m = met.calcular(red_tipo())
        self.assertTrue(all(p.estimado for p in m.por_categoria("Accesorio")))
        self.assertIn("*", met.tabla_html(m))


class TestPiezasYQuiebres(unittest.TestCase):

    def test_tubos_de_pvc_sin_union(self):
        m = met.calcular(red_tipo())
        piezas = cantidades(m, "Pieza")
        self.assertEqual(piezas.get("Tubos de 6 m de PVC C-7.5 90 mm"), math.ceil(200 / 6))
        acc = cantidades(m, "Accesorio")
        self.assertFalse(any(d.startswith("Unión PVC") for d in acc))

    def test_rollos_y_uniones_del_lateral(self):
        red = red_tipo()
        # un lateral de 3 tramos de 200 m: 600 m con rollos de 400, una unión
        for i in range(1, 4):
            red.tramos[f"Q1L{i}"].longitud = 200.0
        m = met.calcular(red)
        nombre = f"Unión {LATERAL.material} {LATERAL.nominal}"
        self.assertEqual(cantidades(m, "Accesorio").get(nombre), 1)
        rollos = [d for d in cantidades(m, "Pieza") if d.startswith("Rollos de 400 m")]
        self.assertTrue(rollos)

    def test_el_desperdicio_entra_en_las_piezas(self):
        m = met.calcular(red_tipo(), desperdicio_pct=10.0)
        self.assertEqual(cantidades(m, "Pieza").get("Tubos de 6 m de PVC C-7.5 90 mm"),
                         math.ceil(220 / 6 - 1e-9))

    def test_codos_dentro_de_un_tramo(self):
        quiebre = {"M2": [(52, 0), (52, 50), (100, 50), (100, 100)]}
        acc = cantidades(met.calcular(red_tipo(), vertices=quiebre), "Accesorio")
        sin = cantidades(met.calcular(red_tipo()), "Accesorio")
        self.assertEqual(acc.get("Codo 90° PVC 90 mm", 0) - sin.get("Codo 90° PVC 90 mm", 0), 2)

    def test_pieza_comercial(self):
        from agroft_hidraulica.core.catalogo import catalogo_por_defecto

        cat = catalogo_por_defecto()
        pe = next(t for t in cat.filtrar("PE 100") if t.nominal == "160 mm")
        self.assertEqual(met.pieza_comercial(pe), ("tira", 12.0))
        hydro = next(t for t in cat.filtrar("Rivulis Hydro PC") if t.nominal == "17 mm")
        self.assertEqual(met.pieza_comercial(hydro), ("rollo", 350.0))


class TestSectores(unittest.TestCase):

    def test_se_parte_por_sector(self):
        red = red_tipo()
        st = {"PL1": "S1", "PL2": "S1", "M1": "", "M2": None}
        st.update({f"Q1L{i}": "S1" for i in range(1, 4)})
        st.update({f"Q2L{i}": "S2" for i in range(1, 4)})
        sn = {f"Q1E{i}": "S1" for i in range(1, 4)}
        sn.update({f"Q2E{i}": "S2" for i in range(1, 4)})
        m = met.calcular(red, sector_tramo=st, sector_nodo=sn)
        self.assertEqual(m.sectores(), [met.SIN_SECTOR, "S1", "S2"])
        s2 = [p for p in m.partidas if p.sector == "S2" and p.categoria == "Emisor"]
        self.assertEqual(s2[0].cantidad, 3)
        sin = [p for p in m.partidas if p.sector == met.SIN_SECTOR
               and p.descripcion == "PVC C-7.5 90 mm"]
        self.assertAlmostEqual(sin[0].cantidad, 200.0)

    def test_sectores_desde_atributos_ignora_nulos(self):
        self.assertEqual(
            met.sectores_desde_atributos([("a", "S1"), ("b", None), ("c", "NULL"),
                                          ("", "S2"), (7, 3)]),
            {"a": "S1", "7": "3"},
        )

    def test_filas_por_sector_llevan_la_columna(self):
        m = met.calcular(red_tipo(), sector_nodo={"Q1E1": "S1"})
        filas = m.filas(por_sector=True)
        self.assertEqual(filas[0][0], "Subunidad")
        self.assertEqual(met.calcular(red_tipo()).filas()[0][0], "Categoría")


class TestArchivos(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.m = met.calcular(red_tipo(), sector_nodo={"Q1E1": "S1"})

    def test_csv_con_coma_decimal(self):
        ruta = os.path.join(self.dir, "m.csv")
        met.escribir_csv(self.m, ruta)
        with open(ruta, encoding="utf-8-sig") as fh:
            filas = list(csv.reader(fh, delimiter=";"))
        self.assertEqual(filas[0][0], "Subunidad")
        self.assertTrue(any("200,00" in f for fila in filas for f in fila))

    def test_xlsx_es_un_zip_valido(self):
        ruta = os.path.join(self.dir, "m.xlsx")
        met.escribir_xlsx(self.m, ruta)
        with zipfile.ZipFile(ruta) as z:
            self.assertIsNone(z.testzip())
            nombres = z.namelist()
        self.assertIn("xl/worksheets/sheet1.xml", nombres)
        self.assertIn("xl/worksheets/sheet2.xml", nombres)

    @unittest.skipUnless(HAY_OPENPYXL, "openpyxl no está instalado")
    def test_xlsx_lo_abre_openpyxl_con_numeros_de_verdad(self):
        ruta = os.path.join(self.dir, "m.xlsx")
        met.escribir_xlsx(self.m, ruta)
        libro = openpyxl.load_workbook(ruta)
        self.assertEqual(libro.sheetnames[:2], ["Metrado", "Por subunidad"])
        hoja = libro["Metrado"]
        self.assertEqual(hoja["A1"].value, "Categoría")
        self.assertTrue(hoja["A1"].font.b)
        numeros = [c.value for c in hoja["D"][1:] if c.value is not None]
        self.assertTrue(numeros and all(isinstance(v, (int, float)) for v in numeros))
        self.assertIn(200.0, numeros)

    @unittest.skipUnless(HAY_OPENPYXL, "openpyxl no está instalado")
    def test_xlsx_escapa_texto_y_nombres_de_hoja(self):
        ruta = os.path.join(self.dir, "x.xlsx")
        xlsx.escribir(ruta, [("a/b:c", [["<&>\"'"], [1.5]]), ("a/b:c", [["x"]])])
        libro = openpyxl.load_workbook(ruta)
        self.assertEqual(libro.sheetnames, ["a_b_c", "a_b_c (2)"])
        self.assertEqual(libro["a_b_c"]["A1"].value, "<&>\"'")
        self.assertEqual(libro["a_b_c"]["A2"].value, 1.5)

    def test_columnas_de_excel(self):
        self.assertEqual([xlsx._col(i) for i in (0, 25, 26, 27, 701, 702)],
                         ["A", "Z", "AA", "AB", "ZZ", "AAA"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
