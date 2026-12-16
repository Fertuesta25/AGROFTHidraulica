"""Predios o lotes, turnos por subunidades y por predio: núcleo, ventanas y acciones.

    python3 tests/test_lotes.py

Lo que toca geometría de verdad (crear, sectorizar un predio, ubicar las
subunidades en sus sectores) corre contra QGIS en
`tests/qgis_real/comprobar_lotes.py`; aquí, el reparto de turnos en Python puro
y las ventanas con PyQt real y el entorno simulado.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import turnos as t                # noqa: E402


def sectores(lotes=("A", "A", "A", "B", "B", "B"), caudal=5.0, horas=3.0):
    return [t.SectorRiego(f"S{i}", area_ha=2.0, caudal_ls=caudal, tiempo_h=horas, lote=lote)
            for i, lote in enumerate(lotes, start=1)]


class TestTurnosPorLote(unittest.TestCase):

    def test_cada_lote_sus_turnos_y_su_reloj(self):
        plan = t.planificar(sectores(), caudal_max=10.0, jornada=20.0, por_lote=True)
        self.assertTrue(plan.por_lote)
        self.assertEqual([x.numero for x in plan.turnos], [1, 2, 3, 4])
        self.assertEqual([x.lote for x in plan.turnos], ["A", "A", "B", "B"])
        por_id = {s.id: s.lote for s in plan.sectores}
        for turno in plan.turnos:
            self.assertEqual({por_id[s] for s in turno.sectores}, {turno.lote})
        # los dos lotes arrancan a la misma hora
        primeros = [x for x in plan.turnos if x.numero in (1, 3)]
        self.assertEqual({x.inicio_h for x in primeros}, {5.0})
        self.assertEqual(plan.filas()[2][0], "B · T3")
        self.assertIn("2 fundos", plan.resumen())
        self.assertTrue(plan.mensajes[0].startswith("Turnos por fundo"))

    def test_todo_el_predio_junto(self):
        plan = t.planificar(sectores(), caudal_max=10.0, jornada=20.0)
        self.assertFalse(plan.por_lote)
        self.assertEqual(len(plan.turnos), 3)
        self.assertEqual(plan.filas()[0][0], "T1")

    def test_un_solo_lote_es_el_reparto_de_siempre(self):
        plan = t.planificar(sectores(("A",) * 4), caudal_max=10.0, por_lote=True)
        self.assertFalse(plan.por_lote)

    def test_la_tabla_a_mano_se_respeta_por_lote(self):
        s = sectores()
        plan = t.planificar(s, caudal_max=10.0, por_lote=True,
                            asignacion={"S1": 1, "S2": 1, "S3": 1, "S4": 2, "S5": 2, "S6": 0})
        self.assertEqual([x.sectores for x in plan.turnos], [["S1", "S2", "S3"], ["S4", "S5"]])
        self.assertTrue(any(a.startswith("Fundo B:") and "sin turno" in a for a in plan.alertas))
        self.assertTrue(any("Fundo A:" in a and "más caudal" in a for a in plan.alertas))

    def test_sectores_sin_lote(self):
        plan = t.planificar(sectores(("A", "A", "", "")), caudal_max=10.0, por_lote=True)
        self.assertEqual({x.lote for x in plan.turnos}, {"A", ""})
        self.assertTrue(any(m.startswith("Fundo sin fundo") for m in plan.mensajes))

    def test_no_cabe_en_un_lote(self):
        plan = t.planificar(sectores(("A",) * 4 + ("B",), horas=8.0), caudal_max=5.0,
                            jornada=20.0, por_lote=True)
        self.assertFalse(plan.cabe)
        self.assertTrue(any(a.startswith("Fundo A:") for a in plan.alertas))
        self.assertFalse(any(a.startswith("Fundo B:") for a in plan.alertas))

    def test_turnos_que_riegan_a_la_vez(self):
        plan = t.planificar(sectores(), caudal_max=10.0, jornada=20.0, por_lote=True)
        self.assertEqual(plan.simultaneos(1), [3])
        self.assertEqual(plan.simultaneos(4), [2])
        self.assertEqual(plan.pico_simultaneo(), (20.0, [1, 3]))
        self.assertTrue(any("20.00 L/s a la vez" in m for m in plan.mensajes))
        junto = t.planificar(sectores(), caudal_max=10.0, jornada=20.0)
        self.assertEqual([junto.simultaneos(x.numero) for x in junto.turnos], [[], [], []])
        self.assertEqual(junto.pico_simultaneo()[0], 10.0)

    def test_programa_de_riego(self):
        subs = [t.SectorRiego(f"SU-H{i}", nombre=f"S{1 + i // 3}-{i % 3 + 1}", caudal_ls=5.0,
                              tiempo_h=3.0, sector=f"S{1 + i // 3}", lote="A" if i < 3 else "B")
                for i in range(6)]
        plan = t.planificar(subs, caudal_max=10.0, jornada=20.0, por_lote=True,
                            unidad="subunidad")
        res = [t.ResultadoTurno(numero=1, presion_min=12.5, nodo_critico="E9")]
        hojas = dict(t.programa_de_riego(plan, res, "Fundo"))
        self.assertEqual(list(hojas), ["Programa", "Válvulas", "Resumen"])
        programa = hojas["Programa"]
        self.assertIn("Hidrantes", programa[0])
        self.assertIn("P mín (m)", programa[0])
        self.assertEqual(len(programa), len(plan.turnos) + 1)
        primera = dict(zip(programa[0], programa[1]))
        self.assertEqual(primera["Inicio"], "05:00")
        self.assertIn("H0", primera["Hidrantes"])
        self.assertEqual(primera["P mín (m)"], 12.5)
        valvulas = hojas["Válvulas"]
        self.assertEqual(len(valvulas), 7)
        self.assertTrue(all(f[4].startswith("T") for f in valvulas[1:]))
        self.assertIn("Fundo", hojas["Resumen"][0][0])

    def test_subunidades_de_varios_sectores_en_un_turno(self):
        subs = [t.SectorRiego(f"SU-{i}", nombre=f"{sec}-{k}", caudal_ls=4.0, tiempo_h=3.0,
                              sector=sec)
                for i, (sec, k) in enumerate((("S1", 1), ("S1", 2), ("S1", 3), ("S2", 1)),
                                             start=1)]
        plan = t.planificar(subs, caudal_max=8.0, jornada=20.0, unidad="subunidad")
        self.assertEqual(plan.unidad, "subunidad")
        self.assertEqual(len(plan.turnos), 2)
        sector_de = {s.id: s.sector for s in subs}
        mezcla = [x for x in plan.turnos if len({sector_de[u] for u in x.sectores}) > 1]
        self.assertTrue(mezcla, "ningún turno junta subunidades de dos sectores")
        self.assertIn("S1-1", plan.filas()[0][1] + plan.filas()[1][1])

    def test_textos_por_subunidad(self):
        subs = [t.SectorRiego("SU-1", caudal_ls=20.0, tiempo_h=3.0)]
        plan = t.planificar(subs, caudal_max=8.0, unidad="subunidad",
                            emisores_sin_sector=["E9"])
        self.assertTrue(any("partirlos" in a for a in plan.alertas))
        self.assertTrue(any("ningún portalateral" in m for m in plan.mensajes))


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestVentanas(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()

    def test_turnos_con_predios(self):
        from agroft_hidraulica.gui.dialogo_turnos import COL_TURNO, DialogoTurnos

        d = DialogoTurnos(None, sectores(), caudal_max=10.0, jornada=20.0)
        self.assertEqual(d.unidad(), "sector")
        self.assertFalse(d.chk_por_lote.isHidden())
        self.assertTrue(d.por_lote())
        self.assertEqual(d.tabla.item(3, 2).text(), "B")
        self.assertTrue(d.plan.por_lote)
        self.assertIn("B · T3", d.tabla_crono.item(2, 0).text())
        d.chk_por_lote.setChecked(False)
        self.assertFalse(d.plan.por_lote)
        self.assertEqual(len(d.plan.turnos), 3)
        d.chk_por_lote.setChecked(True)
        d.tabla.item(0, COL_TURNO).setText("2")
        self.assertEqual(d.plan.turno_de("S1"), d.plan.turno_de("S3"))

    def test_turnos_por_subunidades(self):
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        subs = [t.SectorRiego(f"SU-{i}", nombre=f"S{1 + (i - 1) // 2}-{2 - i % 2}",
                              caudal_ls=4.0, tiempo_h=3.0, sector=f"S{1 + (i - 1) // 2}")
                for i in range(1, 7)]
        d = DialogoTurnos(None, sectores(("",) * 3), caudal_max=8.0, jornada=20.0,
                          subunidades=subs, subunidades_sueltas=["E1"])
        self.assertEqual(d.unidad(), "subunidad")
        self.assertEqual(d.plan.unidad, "subunidad")
        self.assertEqual(d.tabla.rowCount(), 6)
        self.assertEqual(d.tabla.item(0, 1).text(), "S1")
        self.assertIn("Área regada por portalateral", d.chk_color.text())
        self.assertTrue(d.pintar_por_turno())
        self.assertTrue(any("ningún portalateral" in m for m in d.plan.mensajes))
        d.cmb_unidad.setCurrentIndex(d.cmb_unidad.findData("sector"))
        self.assertEqual(d.tabla.rowCount(), 3)
        self.assertEqual(d.plan.unidad, "sector")
        self.assertIn("subunidades", d.chk_color.text())

    def test_turnos_sin_lotes_no_muestra_la_casilla(self):
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        d = DialogoTurnos(None, sectores(("",) * 3), caudal_max=10.0)
        self.assertTrue(d.chk_por_lote.isHidden())
        self.assertFalse(d.por_lote())

    def test_sectorizar_un_lote(self):
        from agroft_hidraulica.gui.dialogo_sectorizar import DialogoSectorizar

        d = DialogoSectorizar(None, 4.0, None, azimut=30.0, lote="L1", sectores_del_lote=3)
        self.assertIn("fundo L1", d.windowTitle())
        self.assertIn("no se toca", d.lbl_lote.text())
        self.assertIn("3 subunidades", d.chk_borrar.text())
        self.assertTrue(d.borrar_original())
        self.assertEqual(d.txt_prefijo.placeholderText(), "L1-S")
        sin = DialogoSectorizar(None, 4.0, None, azimut=30.0, lote="L2", sectores_del_lote=0)
        self.assertTrue(sin.chk_borrar.isHidden())
        viejo = DialogoSectorizar(None, 4.0, None, azimut=30.0)
        self.assertIn("Borrar el fundo original", viejo.chk_borrar.text())

    def test_copiar_predios(self):
        from agroft_hidraulica.gui.dialogo_lotes import DialogoCopiarLotes

        class Campo:
            def __init__(self, n):
                self.n = n

            def name(self):
                return self.n

        class Capa:
            def fields(self):
                return [Campo("NOMBRE_PREDIO"), Campo("CULTIVO")]

            def name(self):
                return "catastro"

            def featureCount(self):
                return 3

            def selectedFeatureCount(self):
                return 0

        d = DialogoCopiarLotes(None, [Capa()], hay_lotes=0)
        self.assertTrue(d.chk_reemplazar.isHidden())
        self.assertEqual(d.cmb_nombre.currentData(), "NOMBRE_PREDIO")
        self.assertEqual(d.cmb_cultivo.currentData(), "CULTIVO")
        self.assertIn("3 polígono", d.lbl_info.text())
        self.assertFalse(d.opciones()["reemplazar"])
        con = DialogoCopiarLotes(None, [Capa()], hay_lotes=2)
        self.assertIn("2 fundos", con.chk_reemplazar.text())


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestAcciones(unittest.TestCase):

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

    def test_en_la_barra(self):
        for clave, metodo in (("lote", "activar_lote"), ("copiar_lotes", "copiar_lotes")):
            self.assertEqual(self.plugin.DESPACHO[clave], metodo)
        self.assertNotIn("predio", self.plugin.DESPACHO)

    def test_la_capa_de_predios_engancha_siempre(self):
        from agroft_hidraulica.gis import lotes as lotes_mod

        p = self.plugin
        centinela = object()
        original = lotes_mod.buscar_lotes
        lotes_mod.buscar_lotes = lambda: centinela
        try:
            self.assertIn(centinela, p._capas_enganchables())
        finally:
            lotes_mod.buscar_lotes = original

    def test_todas_las_capas_visibles(self):
        p = self.plugin
        otra = object()
        p._capas_visibles = lambda: [otra]
        p.herramienta = None
        self.assertNotIn(otra, p._capas_extra_de_enganche())
        # al dibujar el predio, la herramienta lo pide
        p.herramienta = type("H", (), {"enganchar_todo": True})()
        self.assertIn(otra, p._capas_extra_de_enganche())
        # o se pide en el panel, con la casilla de siempre
        p.herramienta = None
        p.panel.chk_enganche_todas.setChecked(True)
        self.assertIn(otra, p._capas_extra_de_enganche())
        p.panel.chk_enganche_todas.setChecked(False)

    def test_dibujar_predio_engancha_a_todo(self):
        p = self.plugin
        p._capa_lotes = lambda crear=True: object()
        usadas = []
        p._usar_herramienta = lambda h: usadas.append(h)
        p.activar_lote()
        self.assertTrue(usadas and getattr(usadas[0], "enganchar_todo", False))

    def test_hidrante_del_portalateral(self):
        from agroft_hidraulica.compat import TECLA_H
        from agroft_hidraulica.gui.herramientas import HerramientaPortalateral

        panel = self.plugin.panel
        self.assertEqual(panel.config_portalateral().hidrante, "inicio")
        self.assertEqual(panel.siguiente_hidrante(), "centro")
        self.assertEqual(panel.config_portalateral().hidrante, "centro")
        h = HerramientaPortalateral(self.plugin.canvas, panel.config_portalateral,
                                    lambda c: None, al_cambiar_hidrante=panel.siguiente_hidrante)
        self.assertIn("al centro", h.mensaje_estado(30.0))

        class Tecla:
            def key(self):
                return TECLA_H

        h.keyPressEvent(Tecla())
        self.assertEqual(panel.config_portalateral().hidrante, "final")
        self.assertIn("al final", h.mensaje_estado(30.0))
        panel.siguiente_hidrante()
        self.assertEqual(panel.config_portalateral().hidrante, "inicio")

    def test_el_hidrante_al_centro_busca_la_red_en_el_centro(self):
        from agroft_hidraulica.acciones import dibujo as dib
        from agroft_hidraulica.gui.generadores import ResultadoGeneracion

        p = self.plugin
        p.panel.cmb_hidrante.setCurrentIndex(p.panel.cmb_hidrante.findData("centro"))
        buscados, llamadas = [], []
        p._cabecera_en_la_red = lambda punto: (buscados.append(punto) or ("N7", []))
        original = dib.generar_portalateral
        dib.generar_portalateral = lambda *a, **k: (llamadas.append(k) or ResultadoGeneracion())
        try:
            p._crear_portalateral([(0.0, 0.0), (100.0, 0.0)])
        finally:
            dib.generar_portalateral = original
            p.panel.cmb_hidrante.setCurrentIndex(0)
        self.assertEqual(len(buscados), 1)
        self.assertAlmostEqual(buscados[0][0], 50.0, delta=p.panel.config_portalateral()
                               .separacion_laterales)
        self.assertEqual(llamadas[0]["nodo_cabecera"], "N7")

    def test_el_calculo_abre_los_turnos_simultaneos(self):
        from agroft_hidraulica.acciones import analisis as an

        p = self.plugin
        plan = t.planificar(sectores(), caudal_max=10.0, jornada=20.0, por_lote=True)
        abiertos = []
        original_p, original_e = an.turnos_mod.podar, an.turnos_mod.nodos_exclusivos
        recorte = type("R", (), {"nodos": {}})()
        an.turnos_mod.podar = lambda red, activos, excl: (abiertos.append(sorted(activos))
                                                          or recorte)
        an.turnos_mod.nodos_exclusivos = lambda red, mapa: {}
        p._resolver_recorte = lambda recorte, numero: None
        try:
            p._calcular_por_turno(object(), plan, {})
        finally:
            an.turnos_mod.podar, an.turnos_mod.nodos_exclusivos = original_p, original_e
        t1 = next(x for x in plan.turnos if x.numero == 1)
        t3 = next(x for x in plan.turnos if x.numero == 3)
        self.assertEqual(abiertos[0], sorted(t1.sectores + t3.sectores))

    def test_exportar_programa(self):
        import tempfile
        import zipfile
        from unittest import mock

        from qgis.PyQt import QtWidgets

        p = self.plugin
        p.plan_turnos = None
        p.despachar("programa_riego")
        self.assertIn("Todavía no hay turnos", p.panel.log.toPlainText())
        p.plan_turnos = t.planificar(sectores(), caudal_max=10.0, jornada=20.0)
        ruta = os.path.join(tempfile.mkdtemp(), "programa")
        with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                               return_value=(ruta, "")):
            p.despachar("programa_riego")
        self.assertTrue(os.path.exists(ruta + ".xlsx"))
        with zipfile.ZipFile(ruta + ".xlsx") as z:
            self.assertIn("xl/worksheets/sheet2.xml", z.namelist())
        self.assertIn("Programa de riego guardado", p.panel.log.toPlainText())

    def test_revisar_sin_sectores(self):
        p = self.plugin
        p._buscar_capa_sectores = lambda: None
        p.despachar("revisar_predios")
        self.assertIn("No hay capa de subunidades", p.panel.log.toPlainText())

    def test_teclas_junto_al_cursor(self):
        from qgis.PyQt.QtCore import QPoint

        from agroft_hidraulica.gui.herramientas import (
            HerramientaLineaReferencia,
            HerramientaPortalateral,
            HerramientaTuberia,
        )

        panel = self.plugin.panel
        h = HerramientaPortalateral(self.plugin.canvas, panel.config_portalateral,
                                    lambda c: None, al_cambiar_hidrante=panel.siguiente_hidrante)
        h._refrescar_ayuda_cursor(QPoint(10, 10), 0.0)
        self.assertIn("hidrante al inicio", h._ayuda_cursor.texto())
        self.assertIn("H: cambia el hidrante", h._ayuda_cursor.texto())
        h.deactivate()
        self.assertIsNone(h._ayuda_cursor)
        # apagado desde el panel
        panel.chk_atajos.setChecked(False)
        usadas = []
        original = self.plugin.canvas.setMapTool
        self.plugin.canvas.setMapTool = lambda herr: usadas.append(herr)
        try:
            self.plugin._usar_herramienta(h)
        finally:
            self.plugin.canvas.setMapTool = original
            panel.chk_atajos.setChecked(True)
        self.assertFalse(h.mostrar_atajos)
        h._refrescar_ayuda_cursor(QPoint(10, 10), 0.0)
        self.assertIsNone(h._ayuda_cursor)
        # la línea de referencia dice su azimut; la tubería tiene su propio cuadro
        r = HerramientaLineaReferencia(self.plugin.canvas, lambda c: None)
        self.assertIn("Mayús", r.atajos())
        t = HerramientaTuberia(self.plugin.canvas, panel.config_tuberia, lambda c: None)
        t._refrescar_ayuda_cursor(QPoint(10, 10), 0.0)
        self.assertIsNone(t._ayuda_cursor)

    def test_esc_en_el_portalateral(self):
        from qgis.core import QgsPointXY

        from agroft_hidraulica.compat import TECLA_ESC
        from agroft_hidraulica.gui.herramientas import HerramientaPortalateral

        p = self.plugin
        h = HerramientaPortalateral(p.canvas, p.panel.config_portalateral, lambda c: None)
        terminadas = []
        p.terminar_herramienta = lambda: terminadas.append(1)
        original = p.canvas.setMapTool
        p.canvas.setMapTool = lambda herr: None
        try:
            p._usar_herramienta(h)
        finally:
            p.canvas.setMapTool = original

        class Tecla:
            def key(self):
                return TECLA_ESC

            def text(self):
                return ""

        h.agregar_vertice(QgsPointXY(0, 0))
        h.agregar_vertice(QgsPointXY(10, 0))
        h.keyPressEvent(Tecla())             # el primero borra lo dibujado
        self.assertEqual(h.puntos, [])
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual(terminadas, [])
        h.keyPressEvent(Tecla())             # el segundo suelta la herramienta
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual(terminadas, [1])

    def test_cancelar_el_tanque_suelta_la_bomba(self):
        """Visto en QGIS 4: con la bomba puesta, cancelar el diálogo del tanque
        apagaba el botón pero la bomba seguía atendiendo los clics del mapa."""
        p = self.plugin
        anterior = object()
        p.herramienta = anterior
        soltadas = []
        original = p.soltar_herramienta

        def soltar():
            soltadas.append(p.herramienta)
            original()

        p.soltar_herramienta = soltar
        p._asegurar_capas = lambda: False      # la activación falla: llama a _soltar
        p.activar_tanque()
        self.assertEqual(soltadas, [anterior])
        self.assertIsNone(p.herramienta)

    def test_sin_geopackage_lo_dice(self):
        p = self.plugin
        p._asegurar_capas = lambda: False
        p.despachar("lote")
        self.assertIn("GeoPackage", p.panel.log.toPlainText())


if __name__ == "__main__":
    unittest.main(verbosity=2)
