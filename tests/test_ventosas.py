"""Ventosas y purgas de la conducción, y los avisos en la barra de QGIS.

    python3 tests/test_ventosas.py
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import memoria as mem              # noqa: E402
from agroft_hidraulica.core import metrado as metrado_mod      # noqa: E402
from agroft_hidraulica.core import ventosas as ven             # noqa: E402
from agroft_hidraulica.core.red import (                       # noqa: E402
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)


def terreno(d, puntos=((0, 100), (400, 110), (900, 95), (2000, 120))):
    for (a, za), (b, zb) in zip(puntos, puntos[1:]):
        if a <= d <= b:
            return za + (zb - za) * (d - a) / (b - a)
    return puntos[-1][1]


def red_lineal(largo=2000.0, final="ciego"):
    r = Red()
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=140))
    r.add_nodo(Nodo("A", TipoNodo.UNION, largo, 0, terreno(largo)))
    r.add_tramo(Tramo("M1", TipoTramo.MATRIZ, "F", "A", largo))
    if final != "ciego":
        r.add_nodo(Nodo("H", TipoNodo.HIDRANTE, largo, 10, terreno(largo)))
        r.add_tramo(Tramo("P1", TipoTramo.PORTALATERAL, "A", "H", 10))
    return r


def perfil_ruidoso(largo=2000, ruido=0.2):
    return {"M1": [(d, terreno(d) + ruido * math.sin(d), d, 0.0) for d in range(0, int(largo) + 1, 5)]}


class TestPerfil(unittest.TestCase):

    def resultado(self, **kw):
        return ven.ubicar(red_lineal(**kw), perfil_ruidoso())

    def test_alto_bajo_y_final(self):
        a = self.resultado().accesorios
        altos = [x for x in a if x.motivo == "punto alto"]
        bajos = [x for x in a if x.motivo == "punto bajo"]
        self.assertEqual(len(altos), 1)
        self.assertAlmostEqual(altos[0].distancia_m, 400, delta=15)
        self.assertEqual(len(bajos), 1)
        self.assertAlmostEqual(bajos[0].distancia_m, 900, delta=15)
        self.assertIn("final de la línea", [x.motivo for x in a])
        self.assertIn("punto alto al final", [x.motivo for x in a])

    def test_el_ruido_del_mde_no_siembra_ventosas(self):
        """Medio metro de ruido no puede dar una ventosa cada pocos metros."""
        a = self.resultado().accesorios
        self.assertLess(len(a), 10)
        ventosas = sorted(x.distancia_m for x in a if x.tipo == ven.VENTOSA)
        self.assertTrue(all(b - a >= 49 for a, b in zip(ventosas, ventosas[1:])))

    def test_ningun_tramo_queda_largo_sin_ventosa(self):
        a = self.resultado().accesorios
        marcas = sorted([0.0, 2000.0] + [x.distancia_m for x in a if x.tipo == ven.VENTOSA])
        self.assertLessEqual(max(b - a for a, b in zip(marcas, marcas[1:])), 500.0 + 1)

    def test_si_sigue_la_red_no_hay_purga_de_final(self):
        a = self.resultado(final="sigue").accesorios
        self.assertNotIn("final de la línea", [x.motivo for x in a])

    def test_cambio_de_pendiente(self):
        """Subida que se suaviza sin llegar a ser un máximo: el aire se queda ahí."""
        r = red_lineal(400)
        per = {"M1": [(d, terreno(d, ((0, 100), (200, 110), (400, 111))), d, 0.0)
                      for d in range(0, 401, 5)]}
        a = ven.ubicar(r, per).accesorios
        self.assertIn("la subida se suaviza", [x.motivo for x in a])

    def test_tras_la_bomba(self):
        r = Red()
        r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=100))
        r.add_nodo(Nodo("B", TipoNodo.UNION, 5, 0, 100))
        r.add_nodo(Nodo("A", TipoNodo.UNION, 300, 0, 100))
        r.add_tramo(Tramo("BO", TipoTramo.BOMBA, "F", "B", 5))
        r.add_tramo(Tramo("I1", TipoTramo.IMPULSION, "B", "A", 295))
        a = ven.ubicar(r).accesorios
        self.assertIn("a la salida de la bomba", [x.motivo for x in a])

    def test_tramo_dibujado_al_reves(self):
        r = Red()
        r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=140))
        r.add_nodo(Nodo("A", TipoNodo.UNION, 2000, 0, terreno(2000)))
        r.add_tramo(Tramo("M1", TipoTramo.MATRIZ, "A", "F", 2000))   # al revés
        per = {"M1": [(2000 - d, terreno(d), d, 0.0) for d in range(2000, -1, -5)]}
        alto = [x for x in ven.ubicar(r, per).accesorios if x.motivo == "punto alto"]
        self.assertEqual(len(alto), 1)
        self.assertAlmostEqual(alto[0].x, 400, delta=15)

    def test_sin_conduccion(self):
        r = Red()
        r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=140))
        res = ven.ubicar(r)
        self.assertEqual(res.accesorios, [])
        self.assertIn("No hay tubería de conducción", res.mensajes[0])

    def test_ramas_comparten_lo_comun_una_vez(self):
        r = red_lineal(1000, final="sigue")
        r.add_nodo(Nodo("B", TipoNodo.UNION, 1000, 400, 100))
        r.add_tramo(Tramo("S1", TipoTramo.SECUNDARIA, "A", "B", 400))
        r.add_nodo(Nodo("C", TipoNodo.UNION, 1000, -400, 100))
        r.add_tramo(Tramo("S2", TipoTramo.SECUNDARIA, "A", "C", 400))
        res = ven.ubicar(r, {"M1": perfil_ruidoso(1000)["M1"]})
        self.assertEqual(res.recorridos, 2)
        altos = [x for x in res.accesorios if x.motivo == "punto alto"]
        self.assertEqual(len(altos), 1)

    def test_clase_segun_el_sitio_awwa_m51(self):
        """La figura de la AWWA M51: cada sitio pide su clase de válvula de aire
        (0.120.0)."""
        # bomba, bajada, punto bajo, subida que se suaviza, tramo horizontal,
        # subida, punto alto, bajada larga, punto bajo y subida larga al depósito
        cotas = [(0, 100), (150, 99), (300, 97), (500, 106), (700, 110), (1300, 110),
                 (1500, 122), (1700, 130), (2600, 100), (3600, 118), (3700, 126)]
        perfil = [(float(d), float(z), float(d), 0.0, "M1") for d, z in cotas]
        res = ven.analizar_perfil(perfil, ven.Criterios(), tras_bomba=True)
        por_motivo = {}
        for a in res:
            if a.tipo == ven.VENTOSA:
                por_motivo.setdefault(a.motivo.split(" (")[0], []).append(a)
        self.assertEqual(por_motivo["a la salida de la bomba"][0].clase,
                         ven.ADMISION_EXPULSION)
        self.assertEqual(por_motivo["punto alto"][0].clase, ven.COMBINADA)
        self.assertEqual(por_motivo["inicio de tramo horizontal"][0].clase, ven.COMBINADA)
        self.assertEqual(por_motivo["fin de tramo horizontal"][0].clase, ven.COMBINADA)
        self.assertEqual(por_motivo["la subida se suaviza"][0].clase, ven.ADMISION_EXPULSION)
        self.assertEqual(por_motivo["tramo horizontal largo"][0].clase, ven.EXPULSORA)
        self.assertEqual(por_motivo["bajada larga"][0].clase, ven.EXPULSORA)
        self.assertEqual(por_motivo["subida larga"][0].clase, ven.ADMISION_EXPULSION)
        # las purgas no tienen clase
        self.assertTrue(all(a.clase == "" for a in res if a.tipo == ven.PURGA))

    def test_simbolo_descripcion_y_aire(self):
        def v(clase, antigolpe=False):
            return ven.Accesorio(ven.VENTOSA, "x", 0, 0, 0, "M1", 0, clase=clase,
                                 antigolpe=antigolpe)
        self.assertEqual(v(ven.EXPULSORA).simbolo, "○")
        self.assertEqual(v(ven.ADMISION_EXPULSION).simbolo, "●")
        self.assertEqual(v(ven.COMBINADA).simbolo, "◐")
        self.assertEqual(v("").simbolo, "◐")                  # sin clase, combinada
        self.assertIn("expulsora", v(ven.EXPULSORA).descripcion)
        self.assertTrue(v(ven.COMBINADA, True).descripcion.endswith("anti-golpe"))
        # la expulsora no deja entrar aire: no cuenta en el golpe de ariete
        self.assertFalse(v(ven.EXPULSORA).admite_aire)
        self.assertTrue(v(ven.ADMISION_EXPULSION).admite_aire)
        self.assertTrue(v(ven.COMBINADA).admite_aire)
        purga = ven.Accesorio(ven.PURGA, "punto bajo", 0, 0, 0, "M1", 0)
        self.assertEqual(purga.simbolo, "⧗")
        self.assertFalse(purga.admite_aire)
        html = ven.tabla_html(ven.ResultadoVentosas(accesorios=[v(ven.EXPULSORA), purga]))
        self.assertIn("AWWA M51", html)
        self.assertIn("○", html)

    def test_metrado_y_memoria(self):
        r = red_lineal()
        res = ven.ubicar(r, perfil_ruidoso())
        m = metrado_mod.calcular(r, ventosas=res, accesorios=False)
        desc = {p.descripcion: p.cantidad for p in m.partidas}
        ventosas = sum(n for d, n in desc.items() if d.startswith("Ventosa"))
        self.assertEqual(ventosas, res.cuantas(ven.VENTOSA))
        self.assertEqual(desc["Válvula de purga"], res.cuantas(ven.PURGA))
        html = mem.componer(mem.DatosMemoria(red=r, ventosas=res))
        self.assertIn("Ventosas y purgas", html)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestEnElPlugin(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def test_los_nombres_caben_en_el_campo_de_la_capa(self):
        """En la 0.120.0 «Ventosa combinada (triple efecto) anti-golpe» no cabía
        en el campo de 40 y la capa del mapa salía vacía (0.120.4)."""
        from agroft_hidraulica.gis import capas as capas_mod

        largo = {n: w for n, _t, w, _d in capas_mod.CAMPOS_VENTOSAS}
        for clase in (ven.EXPULSORA, ven.ADMISION_EXPULSION, ven.COMBINADA):
            for antigolpe in (False, True):
                a = ven.Accesorio(ven.VENTOSA, "x", 0, 0, 0, "M1", 0, clase=clase,
                                  antigolpe=antigolpe)
                self.assertLessEqual(len(a.descripcion), largo["accesorio"], a.descripcion)
        purga = ven.Accesorio(ven.PURGA, "punto bajo", 0, 0, 0, "M1", 0)
        self.assertLessEqual(len(purga.descripcion), largo["accesorio"])
        for motivo in list(ven.CLASE_POR_MOTIVO) + ["punto bajo", "final de la línea"]:
            self.assertLessEqual(len(motivo + " (más de 10000 m sin ventosa)"), largo["motivo"])

    def setUp(self):
        self.barra = []
        prueba = self

        class Barra:
            def pushMessage(self, titulo, texto, nivel, duracion):
                prueba.barra.append((texto, duracion))

        iface = self.Iface()
        iface.messageBar = lambda: Barra()
        self.plugin = self.Plugin(iface)
        self.plugin.initGui()

    def tearDown(self):
        self.plugin.unload()

    def test_ubicar_desde_la_barra(self):
        from dobles_qgis import CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY

        red = red_lineal()
        tramos = Capa(CAMPOS_TRAMOS)
        f = Feature(tramos.fields())
        f["id"], f["tipo"] = "M1", "matriz"
        f.setGeometry(Geometria.fromPolylineXY([PuntoXY(0, 0), PuntoXY(2000, 0)]))
        tramos.dataProvider().addFeatures([f])

        class MDE:
            def cota(self, p):
                return terreno(p.x())

        self.plugin.capa_tramos = tramos
        self.plugin._red_para_informe = lambda: red
        self.plugin._muestreador = lambda: MDE()
        self.plugin.despachar("ventosas")
        res = self.plugin._ventosas
        self.assertIsNotNone(res)
        self.assertEqual(len([a for a in res.accesorios if a.motivo == "punto alto"]), 1)
        self.assertIn("Ventosas y purgas", self.plugin.panel.dock_resultados.verificaciones.toPlainText())
        capas = [c for c in self.Proyecto.instance().mapLayers().values()
                 if getattr(c, "name", lambda: "")() == "Ventosas y purgas"]
        self.assertTrue(capas)

    def test_un_error_sale_en_la_barra_de_qgis(self):
        self.plugin.panel.mensaje("No encontré las capas de la red.", "error")
        self.assertEqual(self.barra[-1][0], "No encontré las capas de la red.")

    def test_un_aviso_solo_si_el_panel_no_se_ve(self):
        p = self.plugin.panel
        p.hide()
        p.mensaje("Velocidad alta en <b>T1</b>.", "aviso")
        self.assertEqual(self.barra[-1][0], "Velocidad alta en T1.")
        n = len(self.barra)
        p.mensaje("Todo bien.", "ok")
        p.mensaje("Info.", "info")
        self.assertEqual(len(self.barra), n)

    def test_una_lista_de_avisos_es_un_solo_mensaje(self):
        self.plugin.panel.hide()
        self.plugin.panel.mensajes(["uno", "dos", "tres"], "aviso")
        self.assertEqual(self.barra, [("uno (y 2 más en Mensajes)", 7)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
