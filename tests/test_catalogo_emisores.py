"""Añadir y modificar emisores: datos, ecuación escrita a mano y curva.

    python3 tests/test_catalogo_emisores.py

Lo de core se prueba sin Qt; el diálogo y la acción del plugin, sobre PyQt
real con el entorno simulado de `test_ciclo_vida`. La puesta al día de los
emisores dibujados, sobre los dobles de las capas.
"""

from __future__ import annotations

import os
import sys
import unittest
from dataclasses import replace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import catalogo as cat            # noqa: E402
from agroft_hidraulica.core.catalogo import (                 # noqa: E402
    CatalogoEmisores,
    catalogo_emisores_por_defecto,
)

NC = catalogo_emisores_por_defecto().buscar("Gotero NC 4 L/h")
AC = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")


class TestLeerEcuacion(unittest.TestCase):

    def test_formas_de_escribirla(self):
        casos = {
            "q = 0.68·H^0.5": (0.68, 0.5),
            "0,68*h^0,5": (0.68, 0.5),
            "q=2.1 P**0.48": (2.1, 0.48),
            "Q = 1.2·H^(0.46)": (1.2, 0.46),
            "Q(H) = 0.95·√H": (0.95, 0.5),
            "H^0.5*0.7": (0.7, 0.5),
            "2.0": (2.0, 0.0),
            "3.1·H": (3.1, 1.0),
            "q = 1.5e-1 × h ^ 0.55": (0.15, 0.55),
        }
        for texto, (k, x) in casos.items():
            kk, xx, error = cat.leer_ecuacion(texto)
            self.assertEqual(error, "", texto)
            self.assertAlmostEqual(kk, k, places=9, msg=texto)
            self.assertAlmostEqual(xx, x, places=9, msg=texto)

    def test_lo_que_no_es_una_ecuacion(self):
        for texto in ("", "q = abc", "q = -1*H^0.5", "q = 1*H^3", "q = 0*H^0.5"):
            k, x, error = cat.leer_ecuacion(texto)
            self.assertIsNone(k, texto)
            self.assertTrue(error, texto)

    def test_unidades_de_la_ficha(self):
        # q = 2 L/h · P[bar]^0.5  →  con H en m: 2 / 10.1972^0.5
        k = cat.k_en_unidades_del_plugin(2.0, 0.5, "bar", "L/h")
        self.assertAlmostEqual(k * 10.1972 ** 0.5, 2.0, places=9)
        # el mismo emisor da lo mismo con P = 1 bar que con H = 10.1972 m
        k = cat.k_en_unidades_del_plugin(0.002, 0.48, "kPa", "m3/h")
        self.assertAlmostEqual(k * 101.972 ** 0.48, 0.002 * 1000 * 1000 ** 0.48, places=6)
        self.assertEqual(cat.k_en_unidades_del_plugin(3.0, 0.0, "psi", "L/h"), 3.0)


class TestAjuste(unittest.TestCase):

    def test_recupera_la_ecuacion_de_sus_puntos(self):
        pares = [(h, 0.9 * h ** 0.47) for h in (5, 8, 12, 20, 30)]
        k, x, r2 = cat.ajustar_ecuacion(pares)
        self.assertAlmostEqual(k, 0.9, places=6)
        self.assertAlmostEqual(x, 0.47, places=6)
        self.assertAlmostEqual(r2, 1.0, places=9)

    def test_sin_puntos_no_hay_ajuste(self):
        self.assertIsNone(cat.ajustar_ecuacion([(10, 2)]))
        self.assertIsNone(cat.ajustar_ecuacion([(0, 2), (10, 0)]))


class TestProblemas(unittest.TestCase):

    def test_un_emisor_bien(self):
        self.assertEqual(cat.problemas_emisor(NC), ([], []))

    def test_errores_que_impiden_guardar(self):
        errores, _ = cat.problemas_emisor(replace(NC, nombre=" "))
        self.assertIn("Falta el nombre.", errores)
        errores, _ = cat.problemas_emisor(NC, [NC.nombre])
        self.assertTrue(any("Ya hay otro" in e for e in errores))
        errores, _ = cat.problemas_emisor(replace(NC, q_nom_lh=0.0, k=0.0))
        self.assertEqual(len(errores), 2)

    def test_avisos(self):
        _, avisos = cat.problemas_emisor(replace(NC, k=NC.k * 1.3))
        self.assertTrue(any("La ecuación da" in a for a in avisos))
        _, avisos = cat.problemas_emisor(replace(NC, p_min_mca=12.0))
        self.assertTrue(any("no está entre" in a for a in avisos))
        # el autocompensante no se compara con k·H^x: entrega el nominal
        self.assertEqual(cat.problemas_emisor(replace(AC, k=99.0))[1], [])


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestActualizarDibujados(unittest.TestCase):
    """Lo cambiado en el catálogo llega a los emisores ya dibujados."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cv._preparar_entorno()

    def setUp(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dobles_qgis import CAMPOS_NODOS, Capa, Feature, Geometria, PuntoXY

        self.nodos = Capa(CAMPOS_NODOS, "red_nodos")
        for nid, emisor, q in (("E1", NC.nombre, 4.0), ("E2", NC.nombre, 12.0),
                               ("E3", AC.nombre, 1.6), ("U1", None, None)):
            f = Feature(self.nodos.fields())
            f.setGeometry(Geometria.fromPointXY(PuntoXY(0, 0)))
            f["id"], f["tipo"] = nid, "emisor" if emisor else "union"
            f["emisor"], f["q_nom_lh"], f["p_req"] = emisor, q, 10.0
            self.nodos.dataProvider().addFeatures([f])
        self.antes = catalogo_emisores_por_defecto()

    def _por_id(self):
        return {f["id"]: f for f in self.nodos.features}

    def test_renombrar(self):
        from agroft_hidraulica.gis import edicion as ed

        despues = CatalogoEmisores("x", [replace(e, nombre="Netafim 4") if e.nombre == NC.nombre
                                         else e for e in self.antes.emisores])
        n = ed.actualizar_emisores(self.nodos, self.antes, despues, {NC.nombre: "Netafim 4"})
        self.assertEqual(n, 2)
        f = self._por_id()
        self.assertEqual((f["E1"]["emisor"], f["E2"]["emisor"]), ("Netafim 4", "Netafim 4"))
        self.assertEqual(f["E3"]["emisor"], AC.nombre)

    def test_nuevo_caudal_conserva_la_agrupacion(self):
        """E2 agrupa tres emisores: con 4.4 L/h por emisor pasa a 13.2."""
        from agroft_hidraulica.gis import edicion as ed

        despues = CatalogoEmisores("x", [replace(e, q_nom_lh=4.4, p_nom_mca=12.0)
                                         if e.nombre == NC.nombre else e
                                         for e in self.antes.emisores])
        n = ed.actualizar_emisores(self.nodos, self.antes, despues)
        self.assertEqual(n, 2)
        f = self._por_id()
        self.assertAlmostEqual(f["E1"]["q_nom_lh"], 4.4)
        self.assertAlmostEqual(f["E2"]["q_nom_lh"], 13.2)
        self.assertEqual(f["E2"]["p_req"], 12.0)
        self.assertAlmostEqual(f["E3"]["q_nom_lh"], 1.6)

    def test_sin_cambios_no_toca_nada(self):
        from agroft_hidraulica.gis import edicion as ed

        self.assertEqual(ed.actualizar_emisores(self.nodos, self.antes, self.antes), 0)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestDialogo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.Proyecto.instance().entradas.clear()
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.panel = self.plugin.panel

    def tearDown(self):
        self.plugin.unload()

    def _dialogo(self, nombre=NC.nombre, **kw):
        from agroft_hidraulica.gui.dialogo_catalogo_emisores import DialogoCatalogoEmisores

        return DialogoCatalogoEmisores(None, self.panel.catalogo_emisores, nombre, **kw)

    def test_abre_en_el_emisor_pedido(self):
        d = self._dialogo()
        self.assertEqual(d.actual().nombre, NC.nombre)
        self.assertEqual(d.txt_nombre.text(), NC.nombre)
        self.assertFalse(d.hubo_cambios())
        self.assertEqual(self._dialogo(pestana="curva").pestanas.currentIndex(), 1)

    def test_nuevo_emisor_con_la_ecuacion_de_la_ficha(self):
        d = self._dialogo()
        d.nuevo()
        d.txt_nombre.setText("Gotero X 2.2")
        d._al_cambiar()
        d.escribir_ecuacion("q = 0,70·P^0,46", presion="bar", caudal="L/h")
        k = 0.70 / 10.1972 ** 0.46
        self.assertAlmostEqual(d.spn_k.value(), k, places=5)
        self.assertAlmostEqual(d.spn_x.value(), 0.46, places=4)
        d.spn_p_nom.setValue(10.0)
        d.caudal_con_ecuacion()
        self.assertAlmostEqual(d.spn_q_nom.value(), k * 10 ** 0.46, places=3)
        d._aceptar()
        self.assertEqual(d.result(), 1)
        e = d.catalogo_nuevo().buscar("Gotero X 2.2")
        self.assertIsNotNone(e)
        self.assertAlmostEqual(e.x, 0.46, places=4)
        self.assertEqual(len(d.catalogo_nuevo().emisores),
                         len(self.panel.catalogo_emisores.emisores) + 1)

    def test_separaciones_de_fabrica(self):
        """0.94: se ven y se editan; las de Rivulis vienen de su ficha."""
        d = self._dialogo("Rivulis Hydro PC 1.6 L/h")
        self.assertEqual(d.txt_separaciones.text(), "0.15 0.2 0.3 0.4 0.5 0.6 0.75 1")
        d.txt_separaciones.setText("0,30; 0.50")
        d._al_cambiar()
        d._aceptar()
        e = d.catalogo_nuevo().buscar("Rivulis Hydro PC 1.6 L/h")
        self.assertEqual(e.separaciones_m, (0.3, 0.5))

    def test_ecuacion_mal_escrita_no_cambia_el_emisor(self):
        d = self._dialogo()
        d.escribir_ecuacion("q = cualquier cosa")
        self.assertIn("No entendí", d.lbl_ecuacion.text())
        self.assertFalse(d.hubo_cambios())

    def test_tocar_k_reescribe_la_ecuacion(self):
        d = self._dialogo()
        d.spn_x.setValue(0.55)
        self.assertIn("H^0.55", d.txt_ecuacion.text())
        self.assertAlmostEqual(d.actual().x, 0.55)

    def test_curva_pegada_en_bar_y_ajuste(self):
        d = self._dialogo(pestana="curva")
        d.cmb_u_presion_curva.setCurrentText("bar")
        d.pegar("P\tq\n0,5\t2,9\n1,0\t4,05\n1,5\t4,9\n2,0\t5,6")
        pares = d.pares()
        self.assertAlmostEqual(pares[0][0], 0.5 * 10.1972, places=3)
        self.assertTrue(d.actual().tiene_curva)
        self.assertTrue(d.ajustar_a_curva())
        self.assertIn("R²", d.lbl_ecuacion.text())
        self.assertTrue(0.4 < d.actual().x < 0.55)
        d.grafico.resize(300, 200)
        d.grafico.grab()

    def test_renombrar_y_duplicar(self):
        d = self._dialogo()
        d.txt_nombre.setText("Netafim 4")
        d._al_cambiar()
        copia = d.duplicar()
        self.assertEqual(copia.nombre, "Netafim 4 copia")
        self.assertEqual(d.renombres(), {NC.nombre: "Netafim 4"})

    def test_nombre_repetido_no_se_guarda(self):
        d = self._dialogo()
        d.txt_nombre.setText(AC.nombre)
        d._al_cambiar()
        d._aceptar()
        self.assertNotEqual(d.result(), 1)
        self.assertIn("Ya hay otro", d.lbl_info.text())

    def test_no_quita_uno_en_uso(self):
        d = self._dialogo(en_uso={NC.nombre: 12})
        n = len(d.emisores)
        self.assertFalse(d.quitar())
        self.assertIn("12 emisor(es)", d.lbl_info.text())
        d.lista.setCurrentRow(0)
        self.assertTrue(d.quitar())
        self.assertEqual(len(d.emisores), n - 1)
        self.assertEqual(len(d.quitados), 1)

    def test_la_accion_del_plugin_pone_al_dia_lo_dibujado(self):
        """El panel guarda el catálogo y el plugin renombra en la capa."""
        from agroft_hidraulica.gis import edicion as ed

        llamadas = {}

        def falso_editar(nombre="", pestana="datos", en_uso=None):
            llamadas["pestana"], llamadas["en_uso"] = pestana, en_uso
            self.panel.catalogo_emisores = CatalogoEmisores("x", [AC])
            return {NC.nombre: "Netafim 4"}

        capa = type("Capa", (), {})()
        self.plugin.capa_nodos = self.plugin.capa_tramos = capa
        self.plugin._emisores_en_uso = lambda: {NC.nombre: 3}
        self.panel.editar_catalogo_emisores = falso_editar
        original = ed.actualizar_emisores
        vistos = []
        ed.actualizar_emisores = lambda *a: vistos.append(a) or 3
        try:
            self.plugin.despachar("curva_emisor")
        finally:
            ed.actualizar_emisores = original
            self.plugin.capa_nodos = self.plugin.capa_tramos = None
        self.assertEqual(llamadas, {"pestana": "curva", "en_uso": {NC.nombre: 3}})
        self.assertEqual(vistos[0][3], {NC.nombre: "Netafim 4"})

    def test_panel_guarda_y_conserva_lo_elegido(self):
        from agroft_hidraulica.gui.dialogo_catalogo_emisores import DialogoCatalogoEmisores

        p = self.panel
        i = next(k for k in range(p.cmb_emisor.count())
                 if p.cmb_emisor.itemData(k).nombre == NC.nombre)
        p.cmb_emisor.setCurrentIndex(i)
        d = DialogoCatalogoEmisores(None, p.catalogo_emisores, NC.nombre)
        d.txt_nombre.setText("Netafim 4")
        d.spn_q_nom.setValue(4.2)
        d._al_cambiar()
        d.nuevo()
        renombres = p.aplicar_catalogo_emisores(d)
        self.assertEqual(renombres, {NC.nombre: "Netafim 4"})
        self.assertEqual(p.cmb_emisor.currentData().nombre, "Netafim 4")
        self.assertIsNotNone(p.catalogo_emisores.buscar("Emisor nuevo"))
        # y se guarda en el proyecto
        self.assertIn("Netafim 4", p.estado().get("catalogo_emisores", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
