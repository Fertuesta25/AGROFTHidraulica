"""Diseño automático: subunidades, matriz por los linderos y sus diámetros.

    python3 tests/test_diseno_automatico.py

El trazado y el dimensionado son Python puro; el flujo completo (diseñar las
subunidades, trazar la matriz y dibujarla) se prueba con el plugin sobre los
dobles de las capas, en el entorno simulado de `test_ciclo_vida`.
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

from agroft_hidraulica.core import diseno_automatico as da    # noqa: E402
from agroft_hidraulica.core import geometria as geo           # noqa: E402
from agroft_hidraulica.core.catalogo import (                 # noqa: E402
    CatalogoTuberias,
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import ParametrosProyecto     # noqa: E402

CAT = catalogo_por_defecto()


def cuadro(x, y, w=100.0, h=100.0):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


# cuatro subunidades de 100 × 100 m, separadas por calles de 5 m
CUADROS = [cuadro(0, 0), cuadro(105, 0), cuadro(0, 105), cuadro(105, 105)]
HIDRANTES = [((50, 2), 5.0), ((155, 2), 5.0), ((50, 107), 5.0), ((155, 107), 5.0)]
FUENTE = (-30.0, 0.0)


def dentro_estricto(p, anillo, margen=0.5):
    """¿p está dentro del polígono y a más de `margen` de su borde?"""
    if not geo.punto_en_anillo(p, anillo):
        return False
    cerrado = list(anillo) + [anillo[0]]
    return min(da._proyectar(p, a, b)[1] for a, b in zip(cerrado, cerrado[1:])) > margen


class TestGrafo(unittest.TestCase):

    def test_lado_compartido_es_una_sola_isla(self):
        g = da.grafo_de_linderos([cuadro(0, 0), cuadro(100, 0)])
        self.assertEqual(len(g.componentes()), 1)
        self.assertEqual(len(g.puntos), 6)           # el lado común no se duplica
        self.assertEqual(g.puentes, set())

    def test_union_en_t_parte_el_lado(self):
        """Un cuadro chico apoyado a media altura del lado de uno grande."""
        g = da.grafo_de_linderos([cuadro(0, 0, 100, 100), cuadro(100, 30, 40, 40)])
        self.assertEqual(len(g.componentes()), 1)
        n = g.nodo((100, 30))
        self.assertIn(g.nodo((100, 0)), g.ady[n])     # el lado (100,0)-(100,100) se partió ahí

    def test_islas_separadas_por_calles_se_unen(self):
        g = da.grafo_de_linderos(CUADROS)
        self.assertEqual(len(g.componentes()), 1)
        # se cruza la calle por todos lados, no solo por un puente por isla
        self.assertGreater(len(g.puentes), 3)
        for a, b in g.puentes:
            self.assertLessEqual(da._dist(g.puntos[a], g.puntos[b]), 10.0 + 1e-6)

    def test_cruza_la_calle_de_frente(self):
        """Caso de la prueba visual: con un solo puente por isla, para llegar a la
        subunidad de enfrente la matriz daba la vuelta (943 m en vez de 383)."""
        g = da.grafo_de_linderos([cuadro(0, 0), cuadro(105, 0)])
        a, b = g.conectar((0.0, 50.0)), g.conectar((205.0, 50.0))
        dist, _p = g.dijkstra([a])
        # por la calle, cruzando a la altura que haga falta: 100 + 5 + 100 por los
        # lados de abajo o de arriba, no 300 rodeando
        self.assertLessEqual(dist[b], 50 + 100 + 5 + 100 + 50 + 1e-6)

    def test_conectar_parte_la_arista_mas_cercana(self):
        g = da.grafo_de_linderos([cuadro(0, 0)])
        n = g.conectar((50, 3))
        pie = g.nodo((50, 0))
        self.assertIn(pie, g.ady[n])
        self.assertAlmostEqual(g.ady[n][pie], 3.0)
        self.assertEqual(len(g.componentes()), 1)


class TestMatriz(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.res = da.disenar_matriz(CUADROS, FUENTE, HIDRANTES, CAT, ParametrosProyecto(),
                                    caudal_max_ls=10.0, material="PVC", pn_bar=10.0)

    def test_llega_a_todos(self):
        r = self.res
        self.assertEqual(r.sin_camino, [])
        raiz = [t for t in r.tramos if t.padre is None]
        self.assertEqual(len(raiz), 1)
        self.assertEqual(len(raiz[0].aguas_abajo), 4)
        self.assertEqual(raiz[0].puntos[0], FUENTE)
        finales = {t.puntos[-1] for t in r.tramos}
        for p, _q in HIDRANTES:
            self.assertIn(p, finales)                  # cada hidrante en su punto exacto

    def test_va_por_los_linderos(self):
        """Ningún trozo cruza una subunidad, salvo el enganche corto a cada hidrante."""
        for t in self.res.tramos:
            for a, b in zip(t.puntos, t.puntos[1:]):
                medio = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                if da._dist(a, b) <= 3.0:
                    continue                           # el enganche de 2 m al hidrante
                for anillo in CUADROS:
                    self.assertFalse(dentro_estricto(medio, anillo), (a, b))

    def test_mas_corto_que_ir_a_cada_uno(self):
        estrella = sum(da._dist(FUENTE, p) for p, _q in HIDRANTES)
        self.assertLess(self.res.largo, 1.5 * estrella)

    def test_turnos_y_caudal_de_diseno(self):
        r = self.res
        self.assertEqual(len(r.turnos), 2)              # 4 × 5 L/s con 10 disponibles
        raiz = next(t for t in r.tramos if t.padre is None)
        self.assertAlmostEqual(raiz.caudal_ls, 10.0)
        self.assertEqual(sorted(raiz.caudales_turno), [10.0, 10.0])
        for t in r.tramos:
            self.assertLessEqual(t.velocidad, ParametrosProyecto().v_max + 1e-9)
            # el de diseño es el mayor de los turnos, y ninguno pasa de 10 L/s
            self.assertAlmostEqual(t.caudal_ls, max(t.caudales_turno))
            self.assertLessEqual(t.caudal_ls, 10.0 + 1e-9)
            self.assertAlmostEqual(sum(t.caudales_turno), 5.0 * len(t.aguas_abajo))

    def test_aguas_abajo_no_crece(self):
        r = self.res
        for t in r.tramos:
            if t.padre is not None:
                self.assertLessEqual(t.tuberia.di_mm, r.tramos[t.padre].tuberia.di_mm)
        self.assertEqual(r.criterio, "velocidad")        # el catálogo de fábrica no tiene precios

    def test_turnos_de_la_capa(self):
        """Hidrantes con el turno de su subunidad: T1 los de abajo, T2 los de arriba;
        el último sin turno se reparte aparte."""
        r = da.disenar_matriz(CUADROS, FUENTE, HIDRANTES, CAT, ParametrosProyecto(),
                              material="PVC", pn_bar=10.0, turnos_dados=[1, 1, 2, 0])
        self.assertEqual(r.turnos_dados, 2)
        self.assertEqual(len(r.turnos), 3)
        self.assertEqual([len(g) for g in r.turnos], [2, 1, 1])
        raiz = next(t for t in r.tramos if t.padre is None)
        self.assertAlmostEqual(raiz.caudal_ls, 10.0)           # el turno 1, con dos de 5
        self.assertIn("sin turno", " ".join(r.mensajes))

    def test_sin_limite_un_solo_turno(self):
        r = da.disenar_matriz(CUADROS, FUENTE, HIDRANTES, CAT, ParametrosProyecto(),
                              material="PVC", pn_bar=10.0)
        self.assertEqual(len(r.turnos), 1)
        raiz = next(t for t in r.tramos if t.padre is None)
        self.assertAlmostEqual(raiz.caudal_ls, 20.0)


class TestEconomico(unittest.TestCase):
    """Con precios y bombeo, el diámetro de menor costo anual (tubería + energía)."""

    def _catalogo(self):
        pvc = [replace(t, costo=round(0.004 * t.di_mm ** 1.6, 2))
               for t in CAT.filtrar("PVC", 10.0)]
        return CatalogoTuberias("con precios", pvc)

    def test_energia_cara_pide_tubo_mas_grande(self):
        cat = self._catalogo()
        barata = replace(ParametrosProyecto(), tarifa_energia=0.01)
        cara = replace(ParametrosProyecto(), tarifa_energia=3.0)
        a = da.disenar_matriz(CUADROS, FUENTE, HIDRANTES, cat, barata, material="PVC",
                              pn_bar=10.0)
        b = da.disenar_matriz(CUADROS, FUENTE, HIDRANTES, cat, cara, material="PVC",
                              pn_bar=10.0)
        self.assertEqual(a.criterio, "económico")
        di_a = sum(t.tuberia.di_mm * t.largo for t in a.tramos)
        di_b = sum(t.tuberia.di_mm * t.largo for t in b.tramos)
        self.assertGreater(di_b, di_a)
        # sin bombeo, la energía no cuenta: por velocidad
        c = da.disenar_matriz(CUADROS, FUENTE, HIDRANTES, cat, cara, material="PVC",
                              pn_bar=10.0, bombeado=False)
        self.assertEqual(c.criterio, "velocidad")


class TestHidranteHaciaLaFuente(unittest.TestCase):

    def test_el_hidrante_va_del_lado_de_la_fuente(self):
        from agroft_hidraulica.core import diseno_subunidad as dis

        lote = geo.Poligono(exterior=cuadro(0, 0, 120, 60))
        nc2 = catalogo_emisores_por_defecto().buscar("Gotero NC 2 L/h")
        base = dict(emisor=nc2, sep_emisor=0.5, sep_lineas=4.0, parametros=ParametrosProyecto(),
                    catalogo=CAT, material_porta="PVC", pn_porta=10.0, lateral_max_di_mm=17.0)
        for fuente in ((60, -50), (60, 120)):
            ops = dis.proponer(lote, 0.0, dis.Criterio(**base, hacia=fuente))
            extremo = next(o for o in ops if o.alimentacion == dis.EXTREMO)
            cab = extremo.subunidades[0].cabecera
            otro = extremo.subunidades[0].ramas[0].trazo[-1]
            self.assertLess(geo.distancia(cab, fuente), geo.distancia(otro, fuente))
            # y cada hidrante sabe cuánto caudal lleva: el de la matriz
            q = sum(su.caudal_lh for su in extremo.subunidades)
            self.assertGreater(q, 0)
            self.assertAlmostEqual(
                q, sum(su.n_emisores for su in extremo.subunidades) * nc2.q_nom_lh, delta=1e-6)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestFlujoCompleto(unittest.TestCase):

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

    def test_en_la_barra_y_sin_datos(self):
        p = self.plugin
        self.assertEqual(p.DESPACHO["diseno_automatico"], "diseno_automatico")
        p._buscar_capa_sectores = lambda: None
        p._asegurar_capas = lambda: True
        p.despachar("diseno_automatico")
        self.assertIn("No hay subunidades", p.panel.log.toPlainText())

    def test_disena_subunidades_y_matriz(self):
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY

        from agroft_hidraulica.gui.dialogo_diseno_automatico import OpcionesAutomatico

        p = self.plugin
        p.capa_nodos = Capa(CAMPOS_NODOS, "red_nodos", tipo_geom=0)
        p.capa_tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
        f = Feature(p.capa_nodos.fields())
        f.setGeometry(Geometria.fromPointXY(PuntoXY(*FUENTE)))
        f["id"], f["tipo"], f["carga_fija"] = "F1", "reservorio", 140.0
        p.capa_nodos.dataProvider().addFeatures([f])
        p._asegurar_capas = lambda: True
        p._muestreador = lambda: None
        poligonos = {i + 1: (None, geo.Poligono(exterior=c, nombre=f"S0{i + 1}"), f"S0{i + 1}")
                     for i, c in enumerate(CUADROS)}
        op = OpcionesAutomatico(subunidades=[1, 2, 3, 4], fuente="F1", material="PVC",
                                pn_bar=10.0, caudal_max_ls=0.0, bombeado=False)
        p._ejecutar_automatico(op, FUENTE, poligonos, None)
        log = p.panel.log.toPlainText()
        self.assertIn("Matriz:", log)
        tramos = list(p.capa_tramos.getFeatures())
        matriz = [t for t in tramos if t["tipo"] == "matriz"]
        porta = [t for t in tramos if t["tipo"] == "portalateral"]
        laterales = [t for t in tramos if t["tipo"] == "lateral"]
        self.assertTrue(matriz and porta and laterales)
        # la red queda unida: de la fuente se llega a todos los emisores
        from agroft_hidraulica.gis import constructor

        red, _avisos = constructor.construir_red(
            p.capa_nodos, p.capa_tramos, catalogo_emisores_por_defecto())
        alcanzados = set(red.arbol())
        emisores = [n for n in red.nodos.values() if n.tipo.value == "emisor"]
        self.assertTrue(emisores)
        self.assertTrue(all(e.id in alcanzados for e in emisores))
        self.assertEqual(red.validar(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
