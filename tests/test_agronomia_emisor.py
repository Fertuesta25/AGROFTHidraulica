"""Diseño agronómico ▸ Sistema y operación: el emisor se elige del catálogo (0.90)."""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class EmisorDelCatalogo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.core import agronomia as ag
        from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        cls.ag, cls.Dialogo = ag, DialogoAgronomia
        cls.catalogo = catalogo_emisores_por_defecto()

    def setUp(self):
        self.d = self.Dialogo(None, catalogo_emisores=self.catalogo)

    def tearDown(self):
        self.d.deleteLater()

    def elegir(self, nombre):
        for i in range(self.d.cmb_emisor.count()):
            e = self.d.cmb_emisor.itemData(i)
            if e is not None and e.nombre == nombre:
                self.d.cmb_emisor.setCurrentIndex(i)
                return e
        self.fail(f"{nombre} no está en el desplegable")

    def nombres(self):
        return [self.d.cmb_emisor.itemData(i).nombre for i in range(1, self.d.cmb_emisor.count())]

    def test_en_goteo_solo_goteros(self):
        tipos = {self.catalogo.buscar(n).tipo for n in self.nombres()}
        self.assertEqual(tipos, {"gotero"})
        self.assertIn("Rivulis Hydro PC 1.6 L/h", self.nombres())
        self.assertIsNone(self.d.cmb_emisor.itemData(0), "la primera opción es a mano")

    def test_elegir_pone_el_caudal_y_pasa_al_dibujo(self):
        e = self.elegir("Rivulis Hydro PC 1.6 L/h")
        self.assertAlmostEqual(self.d.spn_q.value(), 1.6)
        self.assertEqual(self.d.datos().emisor, e.nombre)
        self.assertIs(self.d.emisor_del_catalogo(), e)

    def test_teclear_otro_caudal_vuelve_a_mano(self):
        self.elegir("Gotero AC 4 L/h")
        self.d.spn_q.setValue(3.3)
        self.assertIsNone(self.d.emisor_elegido())
        self.assertEqual(self.d.datos().emisor, "")

    def test_microaspersion_lista_microaspersores_y_pone_el_mojado(self):
        i = self.d.cmb_sistema.findData(self.ag.Sistema.MICROASPERSION.value)
        self.d.cmb_sistema.setCurrentIndex(i)
        tipos = {self.catalogo.buscar(n).tipo for n in self.nombres()}
        self.assertEqual(tipos, {"microaspersor"})
        e = self.elegir("Microaspersor 50 L/h")
        self.assertAlmostEqual(self.d.spn_q.value(), 50.0)
        self.assertAlmostEqual(self.d.spn_dm.value(), 2 * e.radio_m)

    def test_cambiar_de_sistema_suelta_el_emisor_que_no_vale(self):
        self.elegir("Gotero AC 2 L/h")
        i = self.d.cmb_sistema.findData(self.ag.Sistema.MICROASPERSION.value)
        self.d.cmb_sistema.setCurrentIndex(i)
        self.assertIsNone(self.d.emisor_elegido())

    def test_se_recuerda_al_volver_a_abrir(self):
        self.elegir("Rivulis Hydro PC 1.6 L/h")
        datos = self.d.datos()
        from agroft_hidraulica.core import estado as est

        datos = est.de_dict(self.ag.DatosAgronomicos, est.a_dict(datos))
        otra = self.Dialogo(None, catalogo_emisores=self.catalogo, datos=datos)
        try:
            self.assertEqual(otra.emisor_elegido_nombre(), "Rivulis Hydro PC 1.6 L/h")
            self.assertAlmostEqual(otra.spn_q.value(), 1.6)
        finally:
            otra.deleteLater()

    def test_sin_elegir_se_recomienda_como_antes(self):
        """Sin emisor elegido manda la recomendación por caudal de siempre."""
        from unittest import mock

        self.assertIsNone(self.d.emisor_elegido())
        falso = object()
        with mock.patch.object(self.ag, "emisor_recomendado", return_value=falso):
            self.d.resultado = object()
            self.assertIs(self.d.emisor_del_catalogo(), falso)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class SuperficieARegar(unittest.TestCase):
    """0.90: la superficie sale del fundo de entrada, o de las subunidades, o a mano."""

    @classmethod
    def setUpClass(cls):
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.core import agronomia as ag
        from agroft_hidraulica.core import estado as est
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        cls.ag, cls.est, cls.Dialogo = ag, est, DialogoAgronomia

    def abrir(self, areas, datos=None):
        d = self.Dialogo(None, areas=areas, datos=datos)
        self.addCleanup(d.deleteLater)
        return d

    def test_de_entrada_el_fundo(self):
        d = self.abrir({"fundo": 48.6, "subunidades": 48.0})
        self.assertEqual(d.origen_area(), "fundo")
        self.assertAlmostEqual(d.spn_area.value(), 48.6)
        self.assertEqual(d.datos().area_origen, "fundo")

    def test_sin_fundo_las_subunidades_y_sin_nada_a_mano(self):
        self.assertEqual(self.abrir({"subunidades": 12.0}).origen_area(), "subunidades")
        d = self.abrir({})
        self.assertEqual(d.origen_area(), "mano")
        self.assertEqual(d.cmb_area.count(), 1)

    def test_elegir_subunidades_y_teclear_pasa_a_mano(self):
        d = self.abrir({"fundo": 48.6, "subunidades": 48.0})
        d.cmb_area.setCurrentIndex(d.cmb_area.findData("subunidades"))
        self.assertAlmostEqual(d.spn_area.value(), 48.0)
        d.spn_area.setValue(30.0)
        self.assertEqual(d.origen_area(), "mano")
        self.assertAlmostEqual(d.datos().area_total_ha, 30.0)

    def test_al_reabrir_se_vuelve_a_medir_la_capa(self):
        d = self.abrir({"fundo": 48.6})
        datos = self.est.de_dict(self.ag.DatosAgronomicos, self.est.a_dict(d.datos()))
        # el fundo se redibujó: la superficie es la nueva, no la guardada
        otra = self.abrir({"fundo": 50.2}, datos)
        self.assertEqual(otra.origen_area(), "fundo")
        self.assertAlmostEqual(otra.spn_area.value(), 50.2)

    def test_a_mano_se_respeta(self):
        d = self.abrir({"fundo": 48.6})
        d.spn_area.setValue(20.0)
        datos = self.est.de_dict(self.ag.DatosAgronomicos, self.est.a_dict(d.datos()))
        otra = self.abrir({"fundo": 48.6}, datos)
        self.assertEqual(otra.origen_area(), "mano")
        self.assertAlmostEqual(otra.spn_area.value(), 20.0)

    def test_disenos_viejos(self):
        viejo = self.ag.DatosAgronomicos(area_total_ha=1.0)        # el 1 ha por omisión
        self.assertEqual(self.abrir({"fundo": 48.6}, viejo).origen_area(), "fundo")
        tecleado = self.ag.DatosAgronomicos(area_total_ha=35.0)
        otra = self.abrir({"fundo": 48.6}, tecleado)
        self.assertEqual(otra.origen_area(), "mano")
        self.assertAlmostEqual(otra.spn_area.value(), 35.0)
        de_capa = self.ag.DatosAgronomicos(area_total_ha=48.0)
        self.assertEqual(self.abrir({"fundo": 48.6, "subunidades": 48.0},
                                    de_capa).origen_area(), "subunidades")


if __name__ == "__main__":
    unittest.main()
