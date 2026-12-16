"""Diseño automático de las subunidades de un sector.

    python3 tests/test_diseno_subunidad.py

El cálculo es Python puro; el dibujo de la opción elegida se comprueba con el
generador de siempre sobre los dobles de las capas, y el diálogo y la acción
sobre PyQt real con el entorno simulado de `test_ciclo_vida`.
"""

from __future__ import annotations

import math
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

from agroft_hidraulica.core import diseno_subunidad as dis    # noqa: E402
from agroft_hidraulica.core import geometria as geo           # noqa: E402
from agroft_hidraulica.core.catalogo import (                 # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import ParametrosProyecto     # noqa: E402

CAT = catalogo_por_defecto()
NC2 = catalogo_emisores_por_defecto().buscar("Gotero NC 2 L/h")
AC = catalogo_emisores_por_defecto().buscar("Rivulis Hydro PC 1.6 L/h")
LOTE = geo.Poligono(exterior=[(0, 0), (300, 0), (300, 200), (0, 200)], nombre="Lote 1")


def criterio(emisor=NC2, **kw):
    base = dict(emisor=emisor, sep_emisor=0.5, sep_lineas=4.0, parametros=ParametrosProyecto(),
                catalogo=CAT, material_porta="PVC", pn_porta=10.0, lateral_max_di_mm=17.0)
    base.update(kw)
    return dis.Criterio(**base)


class TestProponer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.ops = dis.proponer(LOTE, 0.0, criterio())

    def test_la_mejor_cumple_y_cubre(self):
        mejor = self.ops[0]
        self.assertTrue(mejor.cumple)
        self.assertGreater(mejor.cobertura_pct, 95.0)
        self.assertTrue(mejor.lateral.cumple)
        self.assertLessEqual(mejor.lateral_tuberia.di_mm, 17.0 + 1e-9)

    def test_por_el_centro_acorta_los_laterales(self):
        centro = [o for o in self.ops if o.posicion.startswith("por el centro")]
        borde = [o for o in self.ops if o.posicion.startswith("por el borde")]
        self.assertTrue(centro and borde)
        f = min(o.n_franjas for o in centro)
        o = next(x for x in centro if x.n_franjas == f)
        self.assertAlmostEqual(o.lateral_max, 300.0 / f / 2.0, delta=1.0)
        # con el lateral partido en franjas, todos cumplen su parte
        for op in self.ops:
            if op.cumple:
                self.assertLessEqual(op.lateral.dh_total, op.lateral.dh_admisible + 1e-9)

    def test_alimentar_por_el_centro_baja_el_portalateral(self):
        ext = next(o for o in self.ops if o.alimentacion == dis.EXTREMO and o.cumple)
        cen = next(o for o in self.ops if o.alimentacion == dis.CENTRO
                   and o.posicion == ext.posicion)
        self.assertLess(max(t.di_mm for s in cen.subunidades for r in s.ramas for t in r.tuberias),
                        max(t.di_mm for s in ext.subunidades for r in s.ramas for t in r.tuberias)
                        + 1e-9)

    def test_ordenadas(self):
        cumplen = [o.cumple for o in self.ops]
        self.assertEqual(cumplen, sorted(cumplen, reverse=True))

    def test_un_lateral_corto_no_necesita_partir(self):
        chico = geo.Poligono(exterior=[(0, 0), (40, 0), (40, 60), (0, 60)])
        ops = dis.proponer(chico, 0.0, criterio())
        self.assertTrue(ops[0].cumple)
        self.assertEqual(ops[0].n_franjas, 1)

    def test_el_autocompensante_admite_laterales_largos(self):
        ops = dis.proponer(LOTE, 0.0, criterio(emisor=AC, sep_emisor=0.3,
                                               material_lateral=dis.Criterio.__dataclass_fields__
                                               ["material_lateral"].default))
        self.assertTrue(ops[0].cumple)
        self.assertGreater(ops[0].lateral_max, 70.0)

    def test_girado(self):
        """El mismo lote girado 30°, con las filas a 30°: lo mismo."""
        ang = math.radians(30)
        giro = [(x * math.cos(ang) - y * math.sin(ang), x * math.sin(ang) + y * math.cos(ang))
                for x, y in LOTE.exterior]
        ops = dis.proponer(geo.Poligono(exterior=giro), ang, criterio())
        self.assertEqual(ops[0].n_franjas, self.ops[0].n_franjas)
        self.assertAlmostEqual(ops[0].lateral_max, self.ops[0].lateral_max, delta=1.0)

    def test_lados_de_la_rama(self):
        rama = dis.Rama(trazo=[(10, 0), (10, 100)], maximos=(50.0, 0.0))
        # portalateral hacia +y; las líneas van hacia +x: queda a la derecha
        self.assertEqual(dis.lados_de(rama, 0.0), ("der", 50.0))
        rama = dis.Rama(trazo=[(10, 100), (10, 0)], maximos=(50.0, 0.0))
        self.assertEqual(dis.lados_de(rama, 0.0), ("izq", 50.0))
        rama = dis.Rama(trazo=[(10, 0), (10, 100)], maximos=(25.0, 25.0))
        self.assertEqual(dis.lados_de(rama, 0.0), ("ambos", 25.0))


class TestDibujarLaOpcion(unittest.TestCase):
    """Lo que dibuja el generador con la opción elegida es lo que se evaluó."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cv._preparar_entorno()

    def test_laterales_dentro_de_su_franja(self):
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa

        from agroft_hidraulica.gui.generadores import (
            ConfigLateral,
            ConfigPortalateral,
            generar_portalateral,
        )

        lote = geo.Poligono(exterior=[(0, 0), (120, 0), (120, 40), (0, 40)], nombre="Chico")
        ops = dis.proponer(lote, 0.0, criterio(sep_emisor=1.0))
        op = next(o for o in ops if o.cumple and o.n_franjas >= 2)
        nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
        cl = ConfigLateral(emisor=NC2, separacion=1.0, tuberia=op.lateral_tuberia)
        base = ConfigPortalateral(separacion_laterales=4.0, config_lateral=cl, material="PVC",
                                  pn_bar=10.0, telescopico=True, sector=lote)
        for su in op.subunidades:
            for rama in su.ramas:
                lados, largo = dis.lados_de(rama, 0.0)
                cfg = replace(base, lados=lados, largo_lateral=largo)
                generar_portalateral(nodos, tramos, rama.trazo, cfg, CAT, ParametrosProyecto())
        emisores = [f for f in nodos.features if f["tipo"] == "emisor"]
        self.assertAlmostEqual(len(emisores), op.n_emisores, delta=0.02 * op.n_emisores)
        largos = [f["longitud"] for f in tramos.features if f["tipo"] == "lateral"]
        self.assertTrue(largos)
        # ningún lateral invade la franja vecina
        self.assertLessEqual(max(f.geometry().asPoint().x() for f in emisores), 120.0)
        franja = 120.0 / op.n_franjas
        self.assertLessEqual(max(largos), franja + 1e-6)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestDialogo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()

    def tearDown(self):
        self.plugin.unload()

    def test_dialogo_calcula_y_elige(self):
        from agroft_hidraulica.gui.dialogo_diseno import DialogoDiseno

        def calcular(fid, az, max_di, franjas, sub):
            crit = criterio(lateral_max_di_mm=max_di, max_subunidades=sub)
            return LOTE, dis.proponer(LOTE, geo.angulo_desde_azimut(az), crit,
                                      max_franjas=franjas), ""

        laterales = CAT.filtrar("PE riego")
        d = DialogoDiseno(None, [(1, "Lote 1")], 1, lambda fid: 90.0, laterales, 17.0, calcular)
        self.assertAlmostEqual(d.spn_azimut.value(), 90.0)
        self.assertTrue(d.calcular())
        self.assertGreater(d.tabla.rowCount(), 1)
        self.assertIs(d.elegida(), d.opciones[0])
        self.assertTrue(d.btn_ok.isEnabled())
        self.assertIn("franja", d.lbl_detalle.text())
        # el hidrante solo al centro deja las opciones con dos ramas
        todas = len(d.opciones)
        d.cmb_hidrante.setCurrentIndex(d.cmb_hidrante.findData("centro"))
        self.assertTrue(0 < len(d.opciones) < todas)
        self.assertTrue(all(o.alimentacion == "centro" for o in d.opciones))
        self.assertEqual(d.tabla.rowCount(), len(d.opciones))
        d.cmb_hidrante.setCurrentIndex(0)
        self.assertEqual(len(d.opciones), todas)

    def test_direccion_trazada(self):
        from agroft_hidraulica.gui.dialogo_diseno import DialogoDiseno

        def calcular(fid, az, max_di, franjas, sub):
            crit = criterio(lateral_max_di_mm=max_di, max_subunidades=sub)
            return LOTE, dis.proponer(LOTE, geo.angulo_desde_azimut(az), crit,
                                      max_franjas=franjas), ""

        laterales = CAT.filtrar("PE riego")
        d = DialogoDiseno(None, [(1, "Lote 1")], 1, lambda fid: 90.0, laterales, 17.0, calcular)
        self.assertTrue(d.btn_trazar.isHidden())
        self.assertIn("portalateral a 0.0", d.lbl_porta.text())
        d = DialogoDiseno(None, [(1, "Lote 1")], 1, lambda fid: 90.0, laterales, 17.0, calcular,
                          puede_trazar=True)
        self.assertFalse(d.btn_trazar.isHidden())
        self.assertTrue(d.calcular())
        # trazada de vuelta (237.2°) es la misma línea que 57.2°
        d.poner_azimut(237.2)
        self.assertAlmostEqual(d.spn_azimut.value(), 57.2)
        self.assertIn("147.2", d.lbl_porta.text())
        # lo trazado conserva todos sus decimales, hasta el cálculo
        recibido = []
        d._calcular = lambda fid, az, *a: recibido.append(az) or calcular(fid, az, *a)
        d.poner_azimut(57.234567891)
        self.assertEqual(d.azimut(), 57.234567891)
        self.assertAlmostEqual(d.spn_azimut.value(), 57.2346)
        d.calcular()
        self.assertEqual(recibido, [57.234567891])
        # lo escrito a mano manda
        d.spn_azimut.setValue(60.5)
        self.assertEqual(d.azimut(), 60.5)
        d.poner_azimut(57.2)
        # las opciones eran para la dirección de antes
        self.assertEqual(d.tabla.rowCount(), 0)
        self.assertFalse(d.btn_ok.isEnabled())
        d.btn_trazar.click()
        self.assertEqual(d.result(), d.TRAZAR)

    def test_campo_azimut(self):
        from agroft_hidraulica.gui.campo_azimut import CampoAzimut
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        c = CampoAzimut(360.0)
        avisos = []
        c.valueChanged.connect(lambda v: avisos.append(v))
        c.poner(-0.00001)                     # justo antes del norte: 0, no 360
        self.assertEqual(c.value(), 0.0)
        c.poner(400.123456)
        self.assertAlmostEqual(c.exacto(), 40.123456)
        n = len(avisos)
        c.poner(40.12345601)                  # mismo número a la vista, otro exacto
        self.assertEqual(len(avisos), n + 1)
        d = DialogoSectorizar(None, 2.0, None, azimut=37.123456789)
        self.assertEqual(d.azimut(), 37.123456789)

    def _falso(self, resultados):
        class Falso:
            TRAZAR = 2

            def __init__(self):
                self.resultados = list(resultados)
                self.azimut = None
                self.abierto = 0

            def exec(self):
                self.abierto += 1
                return self.resultados.pop(0)

            def poner_azimut(self, az):
                self.azimut = az % 180.0

        return Falso()

    def _esperar(self):
        for _ in range(5):
            self.app.processEvents()

    def test_trazar_y_volver(self):
        p = self.plugin
        d = self._falso([2, 1])
        dibujado = []
        p._abrir_diseno(d, lambda: dibujado.append(True))
        self.assertEqual(d.abierto, 1)
        herramienta = p.herramienta
        herramienta.capturada.emit([(0.0, 0.0), (10.0, 10.0)])
        self._esperar()
        self.assertAlmostEqual(d.azimut, 45.0)
        self.assertEqual(d.abierto, 2)
        self.assertEqual(dibujado, [True])
        self.assertIn("45.0", p.panel.log.toPlainText())

    def test_esc_vuelve_sin_cambiar(self):
        p = self.plugin
        d = self._falso([2, 0])
        dibujado = []
        p._abrir_diseno(d, lambda: dibujado.append(True))
        p.herramienta.cancelada.emit()
        self._esperar()
        self.assertIsNone(d.azimut)
        self.assertEqual(d.abierto, 2)
        self.assertEqual(dibujado, [])

    def test_en_la_barra(self):
        self.assertEqual(self.plugin.DESPACHO["disenar_subunidades"], "disenar_subunidades")
        self.plugin._buscar_capa_sectores = lambda: None
        self.plugin._asegurar_capas = lambda: True
        self.plugin.despachar("disenar_subunidades")
        self.assertIn("No hay subunidades", self.plugin.panel.log.toPlainText())


if __name__ == "__main__":
    unittest.main(verbosity=2)
