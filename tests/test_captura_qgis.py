# -*- coding: utf-8 -*-
"""Dibujar la tubería con la digitalización de QGIS (0.137.0)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.tests import test_ciclo_vida as cv      # noqa: E402


class _Punto:
    def __init__(self, x, y):
        self._x, self._y = x, y

    def x(self):
        return self._x

    def y(self):
        return self._y


class _Geom:
    """Lo justo de QgsGeometry que lee `captura_qgis.vertices`."""

    def __init__(self, puntos, multi=False, vacia=False):
        self.puntos = [_Punto(*p) for p in puntos]
        self.multi = multi
        self.vacia = vacia
        self.enderezada = False

    def isEmpty(self):
        return self.vacia

    def convertToStraightSegment(self):
        self.enderezada = True

    def isMultipart(self):
        return self.multi

    def asPolyline(self):
        return self.puntos

    def asMultiPolyline(self):
        return [self.puntos]

    def asPolygon(self):
        return [self.puntos]

    def asMultiPolygon(self):
        return [[self.puntos]]

    def asPoint(self):
        return self.puntos[0]

    def clone(self):
        return self


def replace_cfg(cfg, **k):
    from dataclasses import replace

    return replace(cfg, **k)


class _Elemento:
    def __init__(self, geom):
        self._g = geom

    def geometry(self):
        return self._g


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6")
class TestCapturaQgis(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.gui import captura_qgis

        cls.mod = captura_qgis

    def test_vertices_de_una_linea(self):
        g = _Geom([(0, 0), (10, 0), (10, 5)])
        self.assertEqual(self.mod.vertices(g), [(0, 0), (10, 0), (10, 5)])
        self.assertTrue(g.enderezada, "los arcos se pasan a tramos rectos")

    def test_vertices_repetidos_y_lineas_que_no_lo_son(self):
        self.assertEqual(self.mod.vertices(_Geom([(0, 0), (0, 0), (5, 0)])), [(0, 0), (5, 0)])
        self.assertEqual(self.mod.vertices(_Geom([(1, 1), (1, 1)])), [])
        self.assertEqual(self.mod.vertices(_Geom([], vacia=True)), [])
        self.assertEqual(self.mod.vertices(None), [])

    def test_multilinea_toma_la_primera_parte(self):
        self.assertEqual(self.mod.vertices(_Geom([(0, 0), (3, 4)], multi=True)), [(0, 0), (3, 4)])

    def test_vertices_de_un_poligono_sin_cerrar_el_anillo(self):
        g = _Geom([(0, 0), (10, 0), (10, 10), (0, 0)])
        self.assertEqual(self.mod.vertices(g, poligono=True), [(0, 0), (10, 0), (10, 10)])
        self.assertEqual(self.mod.vertices(_Geom([(0, 0), (1, 0), (0, 0)]), poligono=True), [])

    def test_poligono_y_punto(self):
        pol = self.mod.CapturaPoligonoQgis(None, None, object(), "Subunidad")
        anillos = []
        pol.capturada.connect(anillos.append)
        pol.digitizingCompleted.emit(_Elemento(_Geom([(0, 0), (5, 0), (5, 5), (0, 0)])))
        self.assertEqual(anillos, [[(0, 0), (5, 0), (5, 5)]])
        pun = self.mod.CapturaPuntoQgis(None, None, object(), "Emisor")
        puestos = []
        pun.colocado.connect(lambda x, y: puestos.append((x, y)))
        pun.digitizingCompleted.emit(_Elemento(_Geom([(3, 4)])))
        self.assertEqual(puestos, [(3.0, 4.0)])

    def test_bomba_y_valvula_terminan_solas_al_segundo_clic(self):
        t = self.mod.CapturaLineaQgis(None, None, object(), "Bomba", max_puntos=2)
        recibido = []
        t.capturada.connect(recibido.append)
        t.curva = _Geom([(0, 0), (8, 0)])
        antes = self.mod.QgsGeometry
        self.mod.QgsGeometry = lambda c: c
        try:
            t.cadCanvasReleaseEvent(None)
            self.assertEqual(recibido, [])
            t.cadCanvasReleaseEvent(None)
        finally:
            self.mod.QgsGeometry = antes
        self.assertEqual(recibido, [[(0, 0), (8, 0)]])
        self.assertTrue(getattr(t, "parado", False), "la captura de QGIS queda limpia")

    def test_teclas_propias(self):
        pulsadas = []
        h = self.mod._tecla("Key_H")
        t = self.mod.CapturaLineaQgis(None, None, object(), "Portalateral",
                                      teclas={h: lambda: pulsadas.append(1)})

        class Tecla:
            def key(self):
                return h

            def accept(self):
                pass

        t.keyPressEvent(Tecla())
        self.assertEqual(pulsadas, [1])

    def test_resumenes_mientras_se_dibuja(self):
        from agroft_hidraulica.acciones import dibujo
        from agroft_hidraulica.gui.generadores import ConfigLateral, ConfigPortalateral

        class Emisor:
            q_nom_lh = 2.0

        cfg = ConfigPortalateral(separacion_laterales=10.0, lados="ambos", hidrante="centro")
        texto = dibujo.resumen_portalateral(cfg, [(0, 0), (50, 0)])
        self.assertIn("50.0 m", texto)
        self.assertIn("5 salidas", texto)
        self.assertIn("10 laterales", texto)
        self.assertIn("al centro", texto)
        auto = dibujo.resumen_portalateral(replace_cfg(cfg, lados="auto", laterales_por_linea=2),
                                           [(0, 0), (50, 0)])
        self.assertIn("hasta 20 laterales", auto)
        lat = dibujo.resumen_lateral(ConfigLateral(emisor=Emisor(), separacion=0.5), [(0, 0), (30, 0)])
        self.assertIn("60 emisores", lat)
        self.assertIn("0.12 m3/h", lat)
        t = self.mod.CapturaLineaQgis(None, None, object(), "Tubería")
        self.assertEqual(t.texto_resumen([(0, 0), (3, 4)]), "Tubería: 5.0 m")
        p = self.mod.CapturaPoligonoQgis(None, None, object(), "Subunidad")
        self.assertIn("1.000 ha", p.texto_resumen([(0, 0), (100, 0), (100, 100), (0, 100)]))

    def test_la_vista_previa_se_pide_al_mover_y_se_borra_al_terminar(self):
        pedidas = []

        def vista(coords):
            pedidas.append(list(coords))
            return [((0, 0), (0, 10))], (0, 0)

        t = self.mod.CapturaLineaQgis(None, None, object(), "Portalateral", vista_previa=vista)
        t.mostrar_atajos = False
        t.vertices = 1
        t.curva = _Geom([(0, 0)])
        t.captureCurve = lambda: type("C", (), {"points": lambda self: [_Punto(0, 0)]})()

        class Mov:
            def mapPoint(self):
                return _Punto(20, 0)

            def pos(self):
                return None

        t.cadCanvasMoveEvent(Mov())
        self.assertEqual(pedidas, [[(0, 0), (20, 0)]])
        self.assertEqual(t.ultima_vista, ([((0, 0), (0, 10))], (0, 0)))
        t.vertices = 0
        t._borrar_previa()
        self.assertEqual(t.ultima_vista, ([], None))

    def test_entrega_los_vertices_como_la_herramienta_propia(self):
        t = self.mod.CapturaLineaQgis(None, None, object(), "Tubería")
        recibido, cancelado = [], []
        t.capturada.connect(recibido.append)
        t.cancelada.connect(lambda: cancelado.append(1))
        t.digitizingCompleted.emit(_Elemento(_Geom([(0, 0), (100, 0), (100, 50)])))
        self.assertEqual(recibido, [[(0, 0), (100, 0), (100, 50)]])
        t.digitizingCompleted.emit(_Elemento(_Geom([(2, 2)])))
        self.assertEqual(cancelado, [1])

    def test_esc_sin_nada_dibujado_suelta_la_herramienta(self):
        t = self.mod.CapturaLineaQgis(None, None, object(), "Tubería")
        salidas = []
        t.salir.connect(lambda: salidas.append(1))

        class Tecla:
            def __init__(self, k):
                self.k = k

            def key(self):
                return self.k

            def accept(self):
                pass

        esc = self.mod._tecla("Key_Escape")
        t.vertices = 2                      # algo a medias: Esc es de QGIS
        t.keyPressEvent(Tecla(esc))
        self.assertEqual(salidas, [])
        t.vertices = 0
        t.keyPressEvent(Tecla(esc))
        self.assertEqual(salidas, [1])


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6")
class TestActivarTuberia(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def _plugin(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa

        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        plugin.capa_nodos = Capa(CAMPOS_NODOS, "red_nodos")
        plugin.capa_tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
        return plugin

    def test_apagado_usa_la_herramienta_del_plugin(self):
        from agroft_hidraulica.gui.captura_qgis import CapturaLineaQgis
        from agroft_hidraulica.gui.herramientas import HerramientaTuberia

        plugin = self._plugin()
        try:
            self.assertTrue(plugin.panel.digitalizacion_qgis(), "desde la 0.139.0 es lo normal")
            plugin.panel.chk_digitalizacion_qgis.setChecked(False)
            plugin.activar_tuberia()
            self.assertIsInstance(plugin.herramienta, HerramientaTuberia)
            self.assertNotIsInstance(plugin.herramienta, CapturaLineaQgis)
        finally:
            plugin.unload()

    def test_encendido_usa_la_digitalizacion_de_qgis_y_dibuja_igual(self):
        from agroft_hidraulica.gui.captura_qgis import CapturaLineaQgis

        plugin = self._plugin()
        try:
            plugin.panel.chk_digitalizacion_qgis.setChecked(True)
            dibujados = []
            plugin._crear_tuberia = lambda coords: dibujados.append(coords)
            plugin.activar_tuberia()
            t = plugin.herramienta
            self.assertIsInstance(t, CapturaLineaQgis)
            self.assertIs(t.capa, plugin.capa_tramos)
            self.assertTrue(plugin.capa_tramos.isEditable(), "QGIS solo digitaliza en edición")
            self.assertIs(t.enganche_local, plugin.enganche_local)
            t.digitizingCompleted.emit(_Elemento(_Geom([(0, 0), (50, 0)])))
            self.assertEqual(len(dibujados), 1)
            self.assertEqual([tuple(map(float, p)) for p in dibujados[0]],
                             [(0.0, 0.0), (50.0, 0.0)])
        finally:
            plugin.unload()

    def test_marcar_la_casilla_con_la_tuberia_en_uso_cambia_de_herramienta(self):
        from agroft_hidraulica.gui.captura_qgis import CapturaLineaQgis
        from agroft_hidraulica.gui.herramientas import HerramientaTuberia

        plugin = self._plugin()
        try:
            plugin.panel.chk_digitalizacion_qgis.setChecked(False)
            plugin.despachar("tuberia")
            self.assertIsInstance(plugin.herramienta, HerramientaTuberia)
            plugin.panel.chk_digitalizacion_qgis.setChecked(True)
            self.assertIsInstance(plugin.herramienta, CapturaLineaQgis)
            plugin.panel.chk_digitalizacion_qgis.setChecked(False)
            self.assertIsInstance(plugin.herramienta, HerramientaTuberia)
        finally:
            plugin.unload()

    def test_la_ayuda_cambia_con_la_casilla(self):
        plugin = self._plugin()
        try:
            pn = plugin.panel
            pn.chk_digitalizacion_qgis.setChecked(False)
            propia = pn.lbl_ayuda_replanteo.text()
            pn.chk_digitalizacion_qgis.setChecked(True)
            self.assertIn("Digitalización avanzada", pn.lbl_ayuda_replanteo.text())
            self.assertFalse(pn.spn_longitud_fija.isEnabled())
            pn.chk_digitalizacion_qgis.setChecked(False)
            self.assertEqual(pn.lbl_ayuda_replanteo.text(), propia)
            self.assertTrue(pn.spn_longitud_fija.isEnabled())
        finally:
            plugin.unload()

    def test_sin_herramienta_la_casilla_no_activa_nada(self):
        plugin = self._plugin()
        try:
            plugin.panel.chk_digitalizacion_qgis.setChecked(False)
            plugin.panel.chk_digitalizacion_qgis.setChecked(True)
            self.assertIsNone(plugin.herramienta)
        finally:
            plugin.unload()

    def test_todas_las_herramientas_de_dibujo_la_usan(self):
        from agroft_hidraulica.gui import captura_qgis as cq

        casos = {
            "activar_lateral": cq.CapturaLineaQgis,
            "activar_portalateral": cq.CapturaLineaQgis,
            "activar_tuberia": cq.CapturaLineaQgis,
            "activar_emisor": cq.CapturaPuntoQgis,
            "activar_fuente": cq.CapturaPuntoQgis,
        }
        for metodo, clase in casos.items():
            with self.subTest(herramienta=metodo):
                plugin = self._plugin()
                try:
                    plugin.panel.chk_digitalizacion_qgis.setChecked(True)
                    getattr(plugin, metodo)()
                    self.assertIs(type(plugin.herramienta), clase)
                    esperada = plugin.capa_nodos if clase is cq.CapturaPuntoQgis \
                        else plugin.capa_tramos
                    self.assertIs(plugin.herramienta.capa, esperada)
                    self.assertTrue(esperada.isEditable())
                finally:
                    plugin.unload()

    def test_la_subunidad_se_dibuja_como_poligono_en_su_capa(self):
        from agroft_hidraulica.gui import captura_qgis as cq
        from dobles_qgis import Capa

        plugin = self._plugin()
        try:
            sectores = Capa(["id", "nombre"], "riego_sectores")
            plugin._buscar_capa_sectores = lambda *a, **k: sectores
            plugin.panel.chk_digitalizacion_qgis.setChecked(True)
            plugin.activar_sector()
            self.assertIs(type(plugin.herramienta), cq.CapturaPoligonoQgis)
            self.assertIs(plugin.herramienta.capa, sectores)
        finally:
            plugin.unload()

    def test_la_casilla_esta_en_todas_las_paginas_de_dibujo(self):
        plugin = self._plugin()
        try:
            for clave in ("tuberia", "lateral", "portalateral", "bomba", "emisor", "fuente",
                          "tanque", "valvula", "sector", "lote"):
                self.assertIn("g_digitalizacion", plugin.panel.PAGINAS[clave], clave)
        finally:
            plugin.unload()

    def test_la_opcion_se_guarda_con_el_panel(self):
        plugin = self._plugin()
        try:
            self.assertIn("tuberia_digitalizacion_qgis", plugin.panel._persistentes)
        finally:
            plugin.unload()


if __name__ == "__main__":
    unittest.main()
