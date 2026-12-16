"""0.94: el gotero trae su separación y los emisores por planta salen de ella."""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import agronomia as ag                    # noqa: E402
from agroft_hidraulica.core import estado as est                      # noqa: E402
from agroft_hidraulica.core.catalogo import (                         # noqa: E402
    CatalogoEmisores, RIVULIS_SEPARACIONES, catalogo_emisores_por_defecto,
    normalizar_separaciones)

try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv         # noqa: E402
except ImportError:                                                   # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                                      # noqa: E402


def calc(dialogo):
    """El cálculo con una ETo cualquiera: la ventana de prueba no tiene clima."""
    from dataclasses import replace
    return ag.calcular(replace(dialogo.datos(), eto=5.0))


class SeparacionEnElCatalogo(unittest.TestCase):

    def test_rivulis_trae_las_de_su_ficha(self):
        e = catalogo_emisores_por_defecto().buscar("Rivulis Hydro PC 1.6 L/h")
        self.assertEqual(e.separaciones_m, RIVULIS_SEPARACIONES)
        self.assertEqual(e.separacion_cercana(0.52), 0.5)
        self.assertEqual(e.separacion_cercana(5.0), 1.0)

    def test_gotero_de_boton_no_tiene(self):
        e = catalogo_emisores_por_defecto().buscar("Gotero AC 4 L/h")
        self.assertEqual(e.separaciones_m, ())
        self.assertEqual(e.separacion_cercana(0.5), 0.0)

    def test_texto_y_lista(self):
        self.assertEqual(normalizar_separaciones("0.20, 0.30; 0,50 1"), (0.2, 0.3, 0.5, 1.0))
        self.assertEqual(normalizar_separaciones([0.5, "0.3", 0, "x", 0.5]), (0.3, 0.5))

    def test_ida_y_vuelta_json(self):
        c = catalogo_emisores_por_defecto()
        otra = CatalogoEmisores.from_json(c.to_json())
        self.assertEqual(otra.to_json(), c.to_json())

    def test_catalogo_viejo_las_toma_de_fabrica(self):
        import json
        c = json.loads(catalogo_emisores_por_defecto().to_json())
        for e in c["emisores"]:
            e.pop("separaciones_m")
        viejo = CatalogoEmisores.from_json(json.dumps(c))
        self.assertEqual(viejo.buscar("Rivulis Hydro PCND 1.6 L/h").separaciones_m,
                         RIVULIS_SEPARACIONES)
        self.assertEqual(viejo.buscar("Gotero AC 4 L/h").separaciones_m, ())

    def test_vaciada_a_proposito_se_respeta(self):
        import json
        c = json.loads(catalogo_emisores_por_defecto().to_json())
        for e in c["emisores"]:
            e["separaciones_m"] = []
        otra = CatalogoEmisores.from_json(json.dumps(c))
        self.assertEqual(otra.buscar("Rivulis Hydro PC 1.6 L/h").separaciones_m, ())


class EmisoresPorPlantaDeLaSeparacion(unittest.TestCase):

    def datos(self, **kw):
        base = dict(marco_plantas=2.0, marco_filas=3.0, q_emisor=1.6, diametro_mojado=0.8)
        base.update(kw)
        return ag.DatosAgronomicos(**base)

    def test_entero(self):
        r = ag.calcular(self.datos(separacion_emisores=0.5))
        self.assertAlmostEqual(r.emisores_por_planta, 4.0)
        self.assertAlmostEqual(r.caudal_planta, 6.4)
        self.assertAlmostEqual(r.separacion_emisores, 0.5)

    def test_fraccionario_en_una_linea_continua(self):
        r = ag.calcular(self.datos(separacion_emisores=0.3))
        self.assertAlmostEqual(r.emisores_por_planta, 2.0 / 0.3)
        self.assertAlmostEqual(r.caudal_planta, 1.6 * 2.0 / 0.3)
        # el caudal por hectárea es el de la línea: q / s por metro de lateral
        metros_ha = 10000.0 / 3.0
        self.assertAlmostEqual(r.caudal_ha, metros_ha * 1.6 / 0.3 / 3600.0, places=6)
        self.assertEqual(ag.formato_emisores(r.emisores_por_planta), "6.67")
        self.assertIn(("Emisores por planta", "6.67", ""), r.filas())

    def test_dos_laterales_cuentan_doble(self):
        r = ag.calcular(self.datos(separacion_emisores=0.5, laterales_por_fila=2))
        self.assertAlmostEqual(r.emisores_por_planta, 8.0)

    def test_sin_separacion_como_antes(self):
        r = ag.calcular(self.datos(n_emisores=4))
        self.assertEqual(r.emisores_por_planta, 4)
        self.assertAlmostEqual(r.separacion_emisores, 0.5)

    def test_mojado_sin_redondear(self):
        a = ag.area_mojada(2.0, 2.0 / 0.9, 1, 0.5)
        self.assertAlmostEqual(a, min((2.0 / 0.9) * 3.141592653589793 * 0.0625, 0.5 * 2.0))

    def test_lo_de_ahora_conserva_la_separacion(self):
        ops = ag.opciones_humedecido(self.datos(separacion_emisores=0.3))
        self.assertAlmostEqual(ops[0].n_emisores, 2.0 / 0.3)
        self.assertAlmostEqual(ops[0].separacion_emisores, 0.3)

    def test_se_guarda(self):
        d = est.de_dict(ag.DatosAgronomicos, est.a_dict(self.datos(separacion_emisores=0.4)))
        self.assertAlmostEqual(d.separacion_emisores, 0.4)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class SeparacionEnLaVentana(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        cls.Dialogo = DialogoAgronomia
        cls.catalogo = catalogo_emisores_por_defecto()

    def setUp(self):
        self.d = self.Dialogo(None, catalogo_emisores=self.catalogo)
        self.d.spn_sp.setValue(2.0)
        self.d.spn_sf.setValue(3.0)

    def tearDown(self):
        self.d.deleteLater()

    def elegir(self, nombre):
        for i in range(self.d.cmb_emisor.count()):
            e = self.d.cmb_emisor.itemData(i)
            if e is not None and e.nombre == nombre:
                self.d.cmb_emisor.setCurrentIndex(i)
                return e
        self.fail(nombre)

    def test_de_entrada_a_mano_como_antes(self):
        self.assertEqual(self.d.modo_n(), "mano")
        self.assertEqual(self.d.datos().separacion_emisores, 0.0)

    def test_elegir_linea_arrastra_la_separacion_y_cuenta(self):
        self.d.spn_n.setValue(4)                     # 2 m / 4 = 0.50 m
        self.elegir("Rivulis Hydro PC 1.6 L/h")
        self.assertEqual(self.d.modo_n(), "separacion")
        self.assertAlmostEqual(self.d.spn_sep.value(), 0.5)
        self.assertAlmostEqual(self.d.cmb_sep_fabrica.currentData(), 0.5)
        self.assertAlmostEqual(calc(self.d).emisores_por_planta, 4.0)
        self.assertIn("<b>4</b>", self.d.lbl_n.text())

    def test_otra_de_fabrica(self):
        self.elegir("Rivulis Hydro PC 1.6 L/h")
        self.d.cmb_sep_fabrica.setCurrentIndex(self.d.cmb_sep_fabrica.findData(0.3))
        self.assertAlmostEqual(self.d.spn_sep.value(), 0.3)
        self.assertAlmostEqual(calc(self.d).emisores_por_planta, 2.0 / 0.3)
        self.assertAlmostEqual(calc(self.d).caudal_planta, 1.6 * 2.0 / 0.3)
        self.assertIn("6.67", self.d.lbl_n.text())
        p = ag.parametros_de_dibujo(calc(self.d))
        self.assertAlmostEqual(p["separacion_emisores"], 0.3)

    def test_teclear_una_que_no_es_de_fabrica(self):
        self.elegir("Rivulis Hydro PC 1.6 L/h")
        self.d.spn_sep.setValue(0.45)
        self.assertEqual(self.d.cmb_sep_fabrica.currentIndex(), 0)
        self.assertEqual(self.d.emisor_elegido_nombre(), "Rivulis Hydro PC 1.6 L/h")

    def test_gotero_de_boton_no_cambia_el_modo(self):
        self.d.spn_n.setValue(2)
        self.elegir("Gotero AC 4 L/h")
        self.assertEqual(self.d.modo_n(), "mano")
        self.assertFalse(self.d.cmb_sep_fabrica.isEnabled())
        self.assertAlmostEqual(self.d.spn_sep.value(), 1.0)   # 2 m / 2

    def test_pasar_a_mano_conserva_la_cuenta(self):
        self.elegir("Rivulis Hydro PC 1.6 L/h")
        self.d.cmb_sep_fabrica.setCurrentIndex(self.d.cmb_sep_fabrica.findData(0.3))
        self.d.cmb_modo_n.setCurrentIndex(self.d.cmb_modo_n.findData("mano"))
        self.assertEqual(self.d.spn_n.value(), 7)
        self.assertEqual(self.d.datos().separacion_emisores, 0.0)

    def test_se_recuerda_al_reabrir(self):
        self.elegir("Rivulis Hydro PC 1.6 L/h")
        self.d.cmb_sep_fabrica.setCurrentIndex(self.d.cmb_sep_fabrica.findData(0.4))
        datos = est.de_dict(ag.DatosAgronomicos, est.a_dict(self.d.datos()))
        otra = self.Dialogo(None, catalogo_emisores=self.catalogo, datos=datos)
        try:
            self.assertEqual(otra.modo_n(), "separacion")
            self.assertAlmostEqual(otra.spn_sep.value(), 0.4)
            self.assertAlmostEqual(otra.cmb_sep_fabrica.currentData(), 0.4)
            self.assertAlmostEqual(calc(otra).emisores_por_planta, 5.0)
        finally:
            otra.deleteLater()

    def test_diseno_viejo_con_linea_de_fabrica(self):
        """Antes de la 0.94: 6 por planta a 1.5 m con dos laterales = 0.50 m."""
        viejo = ag.DatosAgronomicos(marco_plantas=1.5, marco_filas=3.0, n_emisores=6,
                                    laterales_por_fila=2, q_emisor=1.6,
                                    emisor="Rivulis Hydro PC 1.6 L/h")
        otra = self.Dialogo(None, catalogo_emisores=self.catalogo, datos=viejo)
        try:
            self.assertEqual(otra.modo_n(), "separacion")
            self.assertAlmostEqual(otra.spn_sep.value(), 0.5)
            self.assertAlmostEqual(calc(otra).caudal_ha, ag.calcular(
                ag.DatosAgronomicos(**{**viejo.__dict__, "eto": 5.0})).caudal_ha)
        finally:
            otra.deleteLater()

    def test_diseno_viejo_de_boton_sigue_a_mano(self):
        viejo = ag.DatosAgronomicos(marco_plantas=9.0, n_emisores=4, q_emisor=4.0,
                                    emisor="Gotero AC 4 L/h")
        otra = self.Dialogo(None, catalogo_emisores=self.catalogo, datos=viejo)
        try:
            self.assertEqual(otra.modo_n(), "mano")
            self.assertEqual(otra.spn_n.value(), 4)
        finally:
            otra.deleteLater()

    def test_opcion_de_mojar_con_separacion(self):
        self.elegir("Rivulis Hydro PC 1.6 L/h")
        from dataclasses import replace
        ops = ag.opciones_humedecido(replace(self.d.datos(), eto=5.0))
        dos = [o for o in ops if o.laterales_por_fila == 2]
        self.d.aplicar_opcion(dos[0])
        self.assertEqual(self.d.spn_lat_fila.value(), 2)
        self.assertAlmostEqual(calc(self.d).emisores_por_planta, dos[0].n_emisores, places=2)


if __name__ == "__main__":
    unittest.main()
