"""Elementos ▸ Catálogo de bombas (0.88): ver, duplicar, editar, quitar, exportar."""

from __future__ import annotations

import dataclasses
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class Catalogo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica
        from agroft_hidraulica.gis import almacen

        cls.Plugin, cls.almacen = AgroftHidraulica, almacen

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        ruta = os.path.join(self.tmp.name, "bombas.json")
        self.parche = mock.patch.object(self.almacen, "ruta_bombas", lambda: ruta)
        self.parche.start()
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.pag = self.plugin.panel.catalogo_bombas_pagina

    def tearDown(self):
        self.plugin.unload()
        self.parche.stop()
        self.tmp.cleanup()

    def elegir(self, nombre):
        for r in range(self.pag.tabla.rowCount()):
            if self.pag.tabla.item(r, 0).text() == nombre:
                self.pag.tabla.selectRow(r)
                return
        self.fail(f"{nombre} no está en la tabla")

    def test_se_ven_las_de_fabrica_y_se_filtran(self):
        total = self.pag.tabla.rowCount()
        self.assertGreaterEqual(total, 63)
        self.pag.txt_filtro.setText("F 80")
        self.assertLess(self.pag.tabla.rowCount(), total)
        self.assertTrue(all("F 80" in self.pag.tabla.item(r, 0).text()
                            for r in range(self.pag.tabla.rowCount())))
        self.elegir("F 80/250A")
        self.assertEqual(self.pag.tabla.item(self.pag.tabla.currentRow(), 2).text(), "fábrica")
        self.assertFalse(self.pag.btn_quitar.isEnabled(), "las de fábrica no se quitan")
        self.assertIn("copia", self.pag.btn_editar.text())
        self.assertTrue(self.pag.grafico.bombas)

    def test_abrir_un_proyecto_sin_red_no_avisa(self):
        """0.89.1: al abrir un proyecto que no es de riego no sale «No encontré las capas»."""
        dichos = []
        with mock.patch.object(self.plugin.panel, "mensaje",
                               lambda texto, *a, **k: dichos.append(texto)):
            self.assertFalse(self.plugin.restaurar_turnos())
            self.plugin._restaurar_turnos_seguro()
        self.assertFalse([t for t in dichos if "No encontré" in t], dichos)

    def test_marca_en_columna_y_desplegable(self):
        """0.89: la columna Marca y el desplegable que deja ver una sola."""
        marcas = [self.pag.cmb_marca.itemData(i) for i in range(self.pag.cmb_marca.count())]
        for m in ("Hidrostal", "Pedrollo", "Honda"):
            self.assertIn(m, marcas)
        self.pag.elegir_marca("Hidrostal")
        n = self.pag.tabla.rowCount()
        self.assertEqual(n, 406)
        self.assertTrue(all(self.pag.tabla.item(r, 1).text() == "Hidrostal" for r in range(n)))
        self.pag.txt_filtro.setText("65-200")
        self.assertEqual(self.pag.tabla.rowCount(), 16)   # 4 impulsores, 2 velocidades, 2 cajas
        self.pag.txt_filtro.setText("")
        self.pag.elegir_marca("")
        self.assertGreater(self.pag.tabla.rowCount(), n)

    def test_editar_una_hidrostal_conserva_rendimiento_y_marca(self):
        from agroft_hidraulica.gui.dialogo_bomba import DialogoBomba

        cat = self.plugin._catalogo_bombas_al_dia()
        original = cat.buscar("Hidrostal 32-125 Ø146 3430 rpm")
        dialogo = DialogoBomba(None, curva=original, catalogo=cat)
        try:
            self.assertEqual(dialogo.txt_marca.text(), "Hidrostal")
            c = dialogo.curva()
            self.assertEqual(c.marca, "Hidrostal")
            self.assertEqual(len(c.rendimientos), len(original.rendimientos))
            # sin tocar nada sigue siendo la de fábrica, con su H-Q de 12 puntos
            self.assertEqual(c.fuente, original.fuente)
            self.assertEqual(len(c.puntos), len(original.puntos))
            grupos = [dialogo.cmb_catalogo.itemText(i) for i in range(dialogo.cmb_catalogo.count())
                      if dialogo.cmb_catalogo.itemData(i) is None]
            self.assertIn("— Con el plugin · Hidrostal —", grupos)
        finally:
            dialogo.deleteLater()

    def test_exportar_lleva_la_marca(self):
        from agroft_hidraulica.acciones.catalogo_bombas import texto_csv
        from agroft_hidraulica.core import bomba as b

        c = b.CurvaBomba(puntos=[(0, 30), (0.01, 20)], nombre="A", marca="KSB")
        texto = texto_csv([c])
        self.assertTrue(texto.startswith("modelo;q_ls;h_m;eficiencia;kw;marca"))
        vuelta, _ = b.curvas_desde_csv(texto)
        self.assertEqual(vuelta[0].marca, "KSB")

    def test_duplicar_editar_y_quitar_una_suya(self):
        self.elegir("F 80/250A")
        self.pag.btn_duplicar.click()
        suya = self.plugin.catalogo_bombas.buscar("F 80/250A (copia)")
        self.assertIsNotNone(suya)
        self.assertFalse(suya.de_fabrica)
        self.assertEqual(self.pag.elegida_nombre(), "F 80/250A (copia)")
        self.assertTrue(self.pag.btn_quitar.isEnabled())
        # guardada en disco: otro arranque la ve
        propias, _a = self.almacen.cargar_bombas()
        self.assertEqual([b.nombre for b in propias.bombas], ["F 80/250A (copia)"])

        # editar: la ventana devuelve la curva recortada y con otro nombre
        recortada = dataclasses.replace(
            suya, nombre="F 80/250A recortada",
            puntos=[(q, h * 0.9) for q, h in suya.puntos])
        self.plugin._editar_en_ventana = lambda curva: recortada
        self.pag.btn_editar.click()
        propias, _a = self.almacen.cargar_bombas()
        self.assertEqual([b.nombre for b in propias.bombas], ["F 80/250A recortada"],
                         "el nombre viejo se reemplaza, no se duplica")

        from qgis.PyQt.QtWidgets import QMessageBox

        si = getattr(QMessageBox, "Yes", None) or QMessageBox.StandardButton.Yes
        with mock.patch.object(QMessageBox, "question", lambda *a, **k: si):
            self.elegir("F 80/250A recortada")
            self.pag.btn_quitar.click()
        propias, _a = self.almacen.cargar_bombas()
        self.assertEqual(propias.bombas, [])

    def test_editar_una_de_fabrica_crea_una_copia(self):
        vistas = []
        self.plugin._editar_en_ventana = lambda curva: vistas.append(curva) or curva
        self.elegir("F 65/200A")
        self.pag.btn_editar.click()
        self.assertEqual(vistas[0].nombre, "F 65/200A (copia)")
        self.assertFalse(vistas[0].de_fabrica)
        self.assertIsNotNone(self.plugin.catalogo_bombas.buscar("F 65/200A"),
                             "la de fábrica sigue")

    def test_exportar_y_volver_a_importar(self):
        from agroft_hidraulica.core import bomba as bomba_mod

        self.elegir("F 50/200A")
        self.pag.btn_duplicar.click()
        ruta = os.path.join(self.tmp.name, "mias.csv")
        self.assertEqual(self.plugin._cat_exportar(ruta), ruta)
        with open(ruta, encoding="utf-8-sig") as fh:
            curvas, avisos = bomba_mod.curvas_desde_csv(fh.read())
        self.assertEqual([c.nombre for c in curvas], ["F 50/200A (copia)"], avisos)
        original = self.plugin.catalogo_bombas.buscar("F 50/200A (copia)")
        self.assertEqual(len(curvas[0].puntos), len(original.puntos))
        for (q1, h1), (q2, h2) in zip(sorted(curvas[0].puntos), sorted(original.puntos)):
            self.assertAlmostEqual(q1, q2, places=6)
            self.assertAlmostEqual(h1, h2, places=2)

    def test_usar_al_dibujar_la_pone_en_el_panel(self):
        self.elegir("F 80/250A")
        self.pag.btn_usar.click()
        self.assertEqual(self.plugin.panel.txt_nombre_bomba.text(), "F 80/250A")


if __name__ == "__main__":
    unittest.main()
