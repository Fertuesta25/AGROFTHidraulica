# -*- coding: utf-8 -*-
"""El proyecto de ejemplo de 6 ha y el aviso de EPANET opcional (0.136.0)."""
from __future__ import annotations

import ast
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import ejemplo as plan                  # noqa: E402
from agroft_hidraulica.core import i18n                             # noqa: E402
from agroft_hidraulica.core import motor_ayuda as ayuda             # noqa: E402

RAIZ = os.path.join(os.path.dirname(__file__), "..")


class TestTrazadoDelEjemplo(unittest.TestCase):

    def setUp(self):
        self.t = plan.trazado()

    def test_seis_hectareas_en_cuatro_subunidades_de_una_y_media(self):
        self.assertAlmostEqual(self.t.area_ha, 6.0)
        self.assertEqual(len(self.t.subunidades), 4)
        for s in self.t.subunidades:
            self.assertAlmostEqual(s.area_ha, 1.5, msg=s.id)
        self.assertAlmostEqual(sum(s.area_ha for s in self.t.subunidades), self.t.area_ha)

    def test_cada_subunidad_es_un_turno(self):
        turnos = self.t.turnos()
        self.assertEqual(sorted(turnos.values()), [1, 2, 3, 4])
        self.assertEqual(sorted(turnos), ["S1", "S2", "S3", "S4"])

    def test_las_subunidades_cubren_el_fundo_sin_pisarse(self):
        xs = [p[0] for p in self.t.fundo]
        ys = [p[1] for p in self.t.fundo]
        for s in self.t.subunidades:
            for x, y in s.anillo:
                self.assertTrue(min(xs) <= x <= max(xs) and min(ys) <= y <= max(ys), s.id)
        centros = {(round(sum(p[0] for p in s.anillo) / 4), round(sum(p[1] for p in s.anillo) / 4))
                   for s in self.t.subunidades}
        self.assertEqual(len(centros), 4)

    def test_el_hidrante_esta_en_el_portalateral_y_al_final_de_la_secundaria(self):
        for s in self.t.subunidades:
            (x0, y0), (x1, y1) = s.portalateral
            hx, hy = s.hidrante
            self.assertEqual(y0, hy)
            self.assertEqual(y1, hy)
            self.assertTrue(x0 < hx < x1, s.id)
            self.assertEqual(s.secundaria[-1], s.hidrante)
            # la secundaria arranca en un nodo de la matriz
            nodos_matriz = {p for trazo in self.t.matriz for p in trazo}
            self.assertIn(s.secundaria[0], nodos_matriz, s.id)

    def test_el_hidrante_cae_donde_lo_pone_el_generador(self):
        """`centro_del_portalateral` repite `corte_al_centro` de los generadores."""
        sep = plan.SEPARACION_LATERALES
        for s in self.t.subunidades:
            (x0, _y), (x1, _y1) = s.portalateral
            largo = x1 - x0
            esperado = x0 + min(max(sep * round(largo / 2.0 / sep), sep), largo - sep)
            self.assertAlmostEqual(s.hidrante[0], esperado)

    def test_los_laterales_caben_en_su_subunidad(self):
        largo = plan.largo_lateral()
        for s in self.t.subunidades:
            ys = [p[1] for p in s.anillo]
            self.assertLessEqual(s.hidrante[1] + largo, max(ys))
            self.assertGreaterEqual(s.hidrante[1] - largo, min(ys))

    def test_la_bomba_sale_del_reservorio_y_llega_a_la_matriz(self):
        self.assertEqual(self.t.bomba[0], self.t.reservorio)
        self.assertEqual(self.t.bomba[-1], self.t.matriz[0][0])

    def test_terreno_inclinado(self):
        self.assertEqual(plan.cota((plan.X0, plan.Y0)), plan.COTA_BASE)
        self.assertGreater(plan.cota((plan.X0, plan.Y0 + 100)), plan.cota((plan.X0, plan.Y0)))
        self.assertGreater(plan.cota((plan.X0 + 100, plan.Y0)), plan.cota((plan.X0, plan.Y0)))

        class P:
            def __init__(self, x, y):
                self._x, self._y = x, y

            def x(self):
                return self._x

            def y(self):
                return self._y

        t = plan.Terreno()
        self.assertAlmostEqual(t.pendiente_pct(P(plan.X0, plan.Y0), P(plan.X0, plan.Y0 + 100)),
                               100 * plan.PENDIENTE_NORTE, places=6)
        self.assertEqual(t.cotas([P(plan.X0, plan.Y0)]), [plan.COTA_BASE])

    def test_el_gotero_y_las_tuberias_estan_en_el_catalogo(self):
        from agroft_hidraulica.core.catalogo import (
            catalogo_emisores_por_defecto,
            catalogo_por_defecto,
        )

        self.assertIsNotNone(catalogo_emisores_por_defecto().buscar(plan.EMISOR))
        nominales = {t.nominal for t in catalogo_por_defecto().filtrar("PVC", plan.PN_TUBERIAS)}
        self.assertIn(plan.MATRIZ, nominales)
        self.assertIn(plan.SECUNDARIA, nominales)

    def test_la_curva_de_la_bomba_se_lee(self):
        from agroft_hidraulica.core.bomba import CurvaBomba

        curva = CurvaBomba.desde_texto(plan.CURVA_BOMBA)
        self.assertFalse(curva.vacia)
        self.assertEqual(curva.problemas(), [])


class TestAyudaDelMotor(unittest.TestCase):

    def tearDown(self):
        i18n.fijar_idioma("es")

    def test_el_comando_instala_epyt_con_pip(self):
        for sistema in ("windows", "otro"):
            c = ayuda.comando(sistema)
            self.assertIn("pip install", c)
            self.assertTrue(c.endswith("epyt"), c)

    def test_dice_donde_ejecutarlo(self):
        self.assertIn("OSGeo4W", ayuda.donde_ejecutar("windows"))
        self.assertIn("terminal", ayuda.donde_ejecutar("otro"))

    def test_el_texto_dice_que_es_opcional_y_para_que_sirve(self):
        texto = ayuda.html("windows")
        self.assertIn("sin instalar nada", texto)
        for punto in ayuda.cuando_conviene():
            self.assertIn(punto, texto)
        self.assertIn("opcional", ayuda.resumen_sin_motor())

    def test_en_ingles(self):
        i18n.fijar_idioma("en")
        self.assertIn("without installing anything", ayuda.html("windows"))
        self.assertIn("optional", ayuda.resumen_sin_motor())
        for punto in ayuda.cuando_conviene():
            self.assertTrue(punto.isascii(), punto)

    def test_el_plugin_no_instala_nada_por_su_cuenta(self):
        """El escaneo del repositorio bloquea subprocess: el comando solo se muestra."""
        for ruta in ("core/motor_ayuda.py", "gui/dialogo_motor.py", "gis/ejemplo.py",
                     "core/ejemplo.py"):
            with open(os.path.join(RAIZ, ruta), encoding="utf-8") as fh:
                arbol = ast.parse(fh.read())
            for nodo in ast.walk(arbol):
                if isinstance(nodo, ast.Import):
                    nombres = [a.name for a in nodo.names]
                elif isinstance(nodo, ast.ImportFrom):
                    nombres = [nodo.module or ""]
                else:
                    continue
                for n in nombres:
                    self.assertNotIn(n.split(".")[0], ("subprocess", "pip"), ruta)

    def test_las_instrucciones_de_epanet_usan_la_ayuda(self):
        from agroft_hidraulica.core import epanet

        texto = epanet.instrucciones_instalacion()
        self.assertIn(ayuda.comando(), texto)


class TestDialogoYBarra(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from agroft_hidraulica.tests import test_ciclo_vida as cv
        if cv.QT is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()

    def test_el_dialogo_copia_el_comando(self):
        from agroft_hidraulica.gui.dialogo_motor import DialogoMotor

        llamadas = []

        def comprobar():
            llamadas.append(1)
            return "Motor encontrado: prueba"

        d = DialogoMotor(None, "", comprobar)
        try:
            self.assertEqual(d.txt_comando.text(), ayuda.comando())
            self.assertTrue(d.txt_comando.isReadOnly())
            d.copiar()
            self.assertEqual(self.app.clipboard().text(), ayuda.comando())
            self.assertTrue(d.lbl_copiado.text())
            d.comprobar()
            self.assertEqual(llamadas, [1])
            self.assertEqual(d.lbl_estado.text(), "Motor encontrado: prueba")
        finally:
            d.deleteLater()

    def test_sin_comprobacion_el_boton_queda_apagado(self):
        from agroft_hidraulica.gui.dialogo_motor import DialogoMotor

        d = DialogoMotor(None)
        try:
            self.assertFalse(d.btn_comprobar.isEnabled())
            self.assertEqual(d.lbl_estado.text(), ayuda.resumen_sin_motor())
        finally:
            d.deleteLater()

    def test_las_acciones_nuevas_estan_en_el_menu_proyecto(self):
        from agroft_hidraulica.gui import barra

        claves = {a.clave for a in barra.ACCIONES}
        self.assertIn("proyecto_ejemplo", claves)
        self.assertIn("ayuda_motor", claves)
        proyecto = next(e for e in barra.ETAPAS if e[0] == "proyecto")[2]
        self.assertIn("proyecto_ejemplo", proyecto)
        self.assertIn("ayuda_motor", proyecto)

    def test_el_plugin_las_atiende(self):
        from agroft_hidraulica.plugin import AgroftHidraulica

        self.assertTrue(callable(getattr(AgroftHidraulica, "proyecto_ejemplo", None)))
        self.assertTrue(callable(getattr(AgroftHidraulica, "ayuda_motor", None)))


class TestYaNoEsExperimental(unittest.TestCase):

    def test_metadata(self):
        import configparser

        cp = configparser.ConfigParser(interpolation=None)
        cp.read(os.path.join(RAIZ, "metadata.txt"), encoding="utf-8")
        self.assertEqual(cp["general"]["experimental"].strip(), "False")


if __name__ == "__main__":
    unittest.main()
