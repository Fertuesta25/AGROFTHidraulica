"""La reductora (PRV) a la entrada del portalateral (0.141.0).

    python3 tests/test_prv_entrada.py

Al dibujar un portalateral se pone su reductora con la consigna que necesita
la entrada de la subunidad. Se comprueba con la red calculada: a la salida de
la válvula queda justo la consigna, y el emisor más desfavorecido recibe su
presión mínima más el margen del proyecto.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                      # noqa: E402
    CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY, instalar, instalar_pyqt,
)

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import geometria as geo            # noqa: E402
from agroft_hidraulica.core import solver                      # noqa: E402
from agroft_hidraulica.core.catalogo import (                  # noqa: E402
    catalogo_emisores_por_defecto, catalogo_por_defecto,
)
from agroft_hidraulica.core.red import ParametrosProyecto     # noqa: E402
from agroft_hidraulica.gis import constructor, prv_entrada     # noqa: E402
from agroft_hidraulica.gui.generadores import (                # noqa: E402
    ConfigLateral, ConfigPortalateral, ConfigTuberia, generar_portalateral,
    generar_tuberia, punto_del_hidrante,
)

S1 = geo.Poligono(exterior=[(0, 0), (100, 0), (100, 100), (0, 100)], nombre="S1")
TRAZO = [(0, 50), (100, 50)]
EMISORES, CATALOGO = catalogo_emisores_por_defecto(), catalogo_por_defecto()


def _escenario(hidrante: str, alimentacion: str):
    """Reservorio, la tubería que llega (o ninguna, o una que sigue) y el portalateral."""
    nodos, tramos = Capa(CAMPOS_NODOS, "n"), Capa(CAMPOS_TRAMOS, "t")
    f = Feature(nodos.fields())
    f.setGeometry(Geometria.fromPointXY(PuntoXY(50, -50)))
    f["id"], f["tipo"], f["cota"], f["carga_fija"] = "R1", "reservorio", 100.0, 140.0
    nodos.dataProvider().addFeatures([f])
    cl = ConfigLateral(emisor=EMISORES.buscar("Gotero AC 1.6 L/h"), separacion=0.5,
                       equivalente=True)
    cfg = ConfigPortalateral(separacion_laterales=5.0, lados="ambos", largo_lateral=200,
                             config_lateral=cl, material="PVC", sector=S1, hidrante=hidrante,
                             subunidad="S1")
    ph = punto_del_hidrante(TRAZO, cfg)
    cabecera = None
    if alimentacion != "ninguna":
        tubo = next(x for x in CATALOGO.filtrar("PVC", 10.0) if x.nominal == '2"')
        generar_tuberia(nodos, tramos, [(50, -50), (ph[0], -10), ph], ConfigTuberia(tuberia=tubo))
        if alimentacion == "sigue":
            generar_tuberia(nodos, tramos, [ph, (ph[0], 150)], ConfigTuberia(tuberia=tubo))
        cabecera = next(str(n["id"]) for n in nodos.features
                        if geo.longitud([(n.geometry().asPoint().x(), n.geometry().asPoint().y()),
                                         ph]) < 1e-6)
    res = generar_portalateral(nodos, tramos, TRAZO, cfg, CATALOGO, ParametrosProyecto(),
                               nodo_cabecera=cabecera)
    hid = cabecera or next(str(n["id"]) for n in nodos.features
                           if str(n["id"]) in res.ids_nodos and n["tipo"] == "hidrante")
    return nodos, tramos, res, hid, cfg


def _poner(nodos, tramos, res, hid, cfg):
    red, _ = constructor.construir_red(nodos, tramos, EMISORES, ParametrosProyecto(),
                                       catalogo_tuberias=CATALOGO)
    centro = cfg.hidrante == "centro" and len(res.informes) > 1
    return prv_entrada.poner(nodos, tramos, red, hid, list(res.ids_tramos), "S1", centro)


def _calcular(nodos, tramos):
    red, _ = constructor.construir_red(nodos, tramos, EMISORES, ParametrosProyecto(),
                                       catalogo_tuberias=CATALOGO)
    solver.resolver(red)
    return red


class TestReductoraALaEntrada(unittest.TestCase):

    def test_una_sola_valvula_y_la_consigna_llega(self):
        for hidrante in ("inicio", "centro", "final"):
            for alimentacion in ("llega", "sigue"):
                with self.subTest(hidrante=hidrante, alimentacion=alimentacion):
                    nodos, tramos, res, hid, cfg = _escenario(hidrante, alimentacion)
                    r = _poner(nodos, tramos, res, hid, cfg)
                    self.assertIsNotNone(r.valvula, r.mensajes)
                    valvulas = [t for t in tramos.features if t["tipo"] == "valvula"]
                    self.assertEqual(len(valvulas), 1, "una sola reductora por subunidad")
                    self.assertFalse([n for n in nodos.features if n["tipo"] == "hidrante"],
                                     "la válvula sustituye al hidrante")
                    self.assertEqual(valvulas[0]["valvula"], "PRV")
                    self.assertAlmostEqual(valvulas[0]["consigna"], r.consigna, places=2)
                    red = _calcular(nodos, tramos)
                    v = red.tramos[r.valvula]
                    # a la salida de la válvula, la consigna; la red de abajo, servida
                    self.assertAlmostEqual(red.nodos[v.nodo_fin].presion, r.consigna, places=1)
                    emisores = [n.presion for n in red.nodos.values()
                                if n.es_consumo and n.presion is not None]
                    self.assertTrue(emisores)
                    minimo = EMISORES.buscar("Gotero AC 1.6 L/h").p_min_mca
                    self.assertGreaterEqual(min(emisores), minimo - 0.05)
                    self.assertLess(min(emisores), minimo + 3.0, "sin presión de más")

    def test_sin_tuberia_que_llegue_tambien(self):
        for hidrante in ("inicio", "centro", "final"):
            with self.subTest(hidrante=hidrante):
                nodos, tramos, res, hid, cfg = _escenario(hidrante, "ninguna")
                r = _poner(nodos, tramos, res, hid, cfg)
                self.assertIsNotNone(r.valvula, r.mensajes)
                v = next(t for t in tramos.features if t["tipo"] == "valvula")
                if hidrante == "centro":
                    # la válvula llega al hidrante desde una toma, afuera
                    self.assertEqual(str(v["nodo_fin"]), hid)
                else:
                    # la válvula arranca en el punto donde se engancha lo que llegue
                    self.assertEqual(str(v["nodo_ini"]), hid)

    def test_dos_ramas_siempre_una_valvula_antes(self):
        """Aunque quien llama no diga que es al centro: las dos ramas quedan detrás
        de la reductora y, con la red parada, ningún lateral pasa de la consigna."""
        from agroft_hidraulica.core import presiones as pres

        for alimentacion in ("llega", "ninguna", "sigue"):
            with self.subTest(alimentacion=alimentacion):
                nodos, tramos, res, hid, cfg = _escenario("centro", alimentacion)
                red, _ = constructor.construir_red(nodos, tramos, EMISORES, ParametrosProyecto(),
                                                   catalogo_tuberias=CATALOGO)
                r = prv_entrada.poner(nodos, tramos, red, hid, list(res.ids_tramos), "S1",
                                      centro=False)
                self.assertIsNotNone(r.valvula, r.mensajes)
                if alimentacion == "ninguna":
                    continue          # sin fuente aguas arriba no hay carga que repartir
                red = _calcular(nodos, tramos)
                cargas = pres.cargas_estaticas(red)
                for t in red.tramos.values():
                    if t.tipo.value != "lateral":
                        continue
                    n = red.nodos[t.nodo_ini]
                    self.assertLessEqual(cargas[t.nodo_ini] - n.cota, r.consigna + 1.0, t.id)

    def test_por_el_lindero_la_toma_queda_afuera(self):
        """Portalateral por el borde de arriba, laterales solo hacia adentro: la
        válvula sale hacia arriba, fuera de la subunidad, y las ramas siguen rectas."""
        nodos, tramos = Capa(CAMPOS_NODOS, "n"), Capa(CAMPOS_TRAMOS, "t")
        cl = ConfigLateral(emisor=EMISORES.buscar("Gotero AC 1.6 L/h"), separacion=0.5,
                           equivalente=True)
        cfg = ConfigPortalateral(separacion_laterales=5.0, lados="auto", largo_lateral=200,
                                 config_lateral=cl, material="PVC", sector=S1,
                                 hidrante="centro", subunidad="S1")
        res = generar_portalateral(nodos, tramos, [(0, 100), (100, 100)], cfg, CATALOGO,
                                   ParametrosProyecto())
        hid = next(str(n["id"]) for n in nodos.features
                   if str(n["id"]) in res.ids_nodos and n["tipo"] == "hidrante")
        antes = {str(t["id"]): t.geometry().asPolyline() for t in tramos.features
                 if t["tipo"] == "portalateral"}
        r = _poner(nodos, tramos, res, hid, cfg)
        v = next(t for t in tramos.features if t["id"] == r.valvula)
        toma = next(n for n in nodos.features if str(n["id"]) == str(v["nodo_ini"]))
        self.assertGreater(toma.geometry().asPoint().y(), 100.0, "la toma, afuera")
        for t in tramos.features:
            if str(t["id"]) in antes:
                self.assertEqual([(p.x(), p.y()) for p in t.geometry().asPolyline()],
                                 [(p.x(), p.y()) for p in antes[str(t["id"])]],
                                 "las ramas no se mueven")

    def test_con_el_hidrante_al_centro_la_valvula_va_antes_de_las_ramas(self):
        nodos, tramos, res, hid, cfg = _escenario("centro", "sigue")
        r = _poner(nodos, tramos, res, hid, cfg)
        v = next(t for t in tramos.features if t["id"] == r.valvula)
        salida = str(v["nodo_fin"])
        ramas = [t for t in tramos.features if t["tipo"] == "portalateral"
                 and salida in (str(t["nodo_ini"]), str(t["nodo_fin"]))]
        self.assertEqual(len(ramas), 2, "las dos ramas cuelgan de la salida de la válvula")
        nodo_salida = next(n for n in nodos.features if str(n["id"]) == salida)
        self.assertEqual(nodo_salida["tipo"], "union", "con la reductora no queda hidrante")


class TestBorrarLaSubunidad(unittest.TestCase):
    """«Borrar la red de una subunidad» se lleva también su reductora."""

    def test_se_va_la_valvula_y_se_queda_la_secundaria(self):
        from agroft_hidraulica.core import subunidades as su_mod

        for hidrante, alimentacion in (("centro", "ninguna"), ("centro", "llega"),
                                       ("inicio", "llega"), ("centro", "sigue")):
            with self.subTest(hidrante=hidrante, alimentacion=alimentacion):
                nodos, tramos, res, hid, cfg = _escenario(hidrante, alimentacion)
                r = _poner(nodos, tramos, res, hid, cfg)
                red, _ = constructor.construir_red(nodos, tramos, EMISORES, ParametrosProyecto(),
                                                   catalogo_tuberias=CATALOGO)
                b = su_mod.red_de_poligono(red, lambda p: S1.contiene(p), "S1")
                self.assertIn(r.valvula, b.tramos)
                self.assertEqual(b.valvulas, 1)
                quedan = {t for t in red.tramos if t not in set(b.tramos)}
                tipos = {red.tramos[t].tipo.value for t in quedan}
                self.assertNotIn("valvula", tipos)
                self.assertNotIn("portalateral", tipos)
                self.assertNotIn("lateral", tipos)
                if alimentacion != "ninguna":
                    self.assertIn("matriz", tipos, "la secundaria se queda")
                # ningún nodo suelto: lo que queda está unido a algo
                usados = {n for t in quedan for n in (red.tramos[t].nodo_ini, red.tramos[t].nodo_fin)}
                sueltos = [n for n in red.nodos if n not in usados and n not in set(b.nodos)
                           and red.nodos[n].tipo.value not in ("reservorio",)]
                self.assertEqual(sueltos, [])


class TestAlDibujar(unittest.TestCase):
    """De punta a punta: dibujar el portalateral desde el plugin pone la reductora,
    salvo con «Solo hidrante»."""

    @classmethod
    def setUpClass(cls):
        from agroft_hidraulica.tests import test_ciclo_vida as cv
        if cv.QT is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def _dibujar(self, entrada):
        plugin = self.Plugin(self.Iface())
        plugin.initGui()
        try:
            nodos, tramos, _res, _hid, _cfg = _escenario("inicio", "ninguna")
            # se parte de la red sin el portalateral: solo el reservorio
            for f in list(tramos.features):
                tramos.features.remove(f)
            for f in [n for n in nodos.features if n["id"] != "R1"]:
                nodos.features.remove(f)
            plugin.capa_nodos, plugin.capa_tramos = nodos, tramos
            pn = plugin.panel
            pn.cmb_entrada_porta.setCurrentIndex(pn.cmb_entrada_porta.findData(entrada))
            pn.cmb_sector.setCurrentIndex(pn.cmb_sector.findData(None))
            pn.spn_largo_lateral.setValue(20.0)
            plugin._crear_portalateral([(0.0, 50.0), (40.0, 50.0)])
            return [t for t in tramos.features if t["tipo"] == "valvula"]
        finally:
            plugin.unload()

    def test_con_reductora(self):
        valvulas = self._dibujar("prv")
        self.assertEqual(len(valvulas), 1)
        self.assertEqual(valvulas[0]["valvula"], "PRV")
        self.assertGreater(valvulas[0]["consigna"], 0)

    def test_solo_hidrante(self):
        self.assertEqual(self._dibujar(""), [])


if __name__ == "__main__":
    unittest.main()
