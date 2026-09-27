"""Edición topológica, revisión de la red y perfil longitudinal.

Igual que `test_edicion`, se trabaja sobre dobles de las capas que aplican de
verdad los cambios: lo que se comprueba es cómo quedan los atributos y la
geometría, no que se haya llamado a un método.

    python3 tests/test_topologia.py
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                       # noqa: E402
    CAMPOS_NODOS,
    CAMPOS_TRAMOS,
    Capa,
    instalar,
    instalar_pyqt,
)

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from test_edicion import (                                      # noqa: E402
    _nodo,
    _tramo,
    lateral,
    punto,
    red_de,
)

from agroft_hidraulica.core import geometria as geo             # noqa: E402
from agroft_hidraulica.core import perfil as perfil_mod         # noqa: E402
from agroft_hidraulica.core import revision as rev              # noqa: E402
from agroft_hidraulica.core.red import TipoNodo, TipoTramo      # noqa: E402
from agroft_hidraulica.gis import topologia as topo             # noqa: E402


# ---------------------------------------------------------------------------
# Andamiaje: un portalateral con dos laterales colgando
# ---------------------------------------------------------------------------


def subunidad(largo_porta=40.0, paso=10.0, emisores=3, sep=5.0):
    """Portalateral sobre el eje X con laterales hacia +Y cada `paso` metros."""
    nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
    _nodo(nodos, "F1", 0.0, 0.0, TipoNodo.RESERVORIO, None, carga_fija=130.0)
    anterior, x = "F1", 0.0
    salidas = []
    i = 0
    while x + paso <= largo_porta + 1e-9:
        i += 1
        nuevo, x_nuevo = f"P{i}", x + paso
        _nodo(nodos, nuevo, x_nuevo, 0.0, TipoNodo.UNION, None)
        _tramo(
            tramos, f"M{i}", anterior, nuevo, [(x, 0.0), (x_nuevo, 0.0)],
            tipo=TipoTramo.PORTALATERAL,
        )
        salidas.append((nuevo, x_nuevo))
        anterior, x = nuevo, x_nuevo
    # un lateral colgando de la primera salida
    origen, x0 = salidas[0]
    previo, y = origen, 0.0
    for k in range(1, emisores + 1):
        nid = f"E{k}"
        _nodo(nodos, nid, x0, y + sep)
        _tramo(tramos, f"L{k}", previo, nid, [(x0, y), (x0, y + sep)])
        previo, y = nid, y + sep
    return nodos, tramos


class TestCadenaDe(unittest.TestCase):
    def test_desde_un_tramo_se_llega_al_lateral_entero(self):
        nodos, tramos = subunidad()
        red = red_de(nodos, tramos)
        self.assertEqual(topo.cadena_de(red, "L2"), ["L1", "L2", "L3"])

    def test_la_cadena_se_para_en_el_portalateral(self):
        """El nodo del que cuelga tiene tres tuberías: ahí termina el lateral."""
        nodos, tramos = subunidad()
        red = red_de(nodos, tramos)
        self.assertNotIn("M1", topo.cadena_de(red, "L1"))
        self.assertNotIn("M2", topo.cadena_de(red, "L1"))

    def test_el_portalateral_no_arrastra_a_los_laterales(self):
        nodos, tramos = subunidad()
        red = red_de(nodos, tramos)
        cadena = topo.cadena_de(red, "M2")
        self.assertTrue(all(t.startswith("M") for t in cadena), cadena)

    def test_un_tramo_que_no_existe_da_cadena_vacia(self):
        nodos, tramos = subunidad()
        self.assertEqual(topo.cadena_de(red_de(nodos, tramos), "NADA"), [])


class TestInvertir(unittest.TestCase):
    def test_intercambia_extremos_y_da_la_vuelta_al_dibujo(self):
        nodos, tramos = lateral(3)
        antes = _rasgos(tramos, "T2")
        res = topo.invertir_tramos(tramos, ["T2"])
        self.assertTrue(res.ok, res.mensajes)
        despues = _rasgos(tramos, "T2")
        self.assertEqual(despues["nodo_ini"], antes["nodo_fin"])
        self.assertEqual(despues["nodo_fin"], antes["nodo_ini"])
        self.assertEqual(despues["pts"], list(reversed(antes["pts"])))

    def test_invertir_dos_veces_deja_el_tramo_como_estaba(self):
        nodos, tramos = lateral(3)
        antes = _rasgos(tramos, "T2")
        topo.invertir_tramos(tramos, ["T2"])
        topo.invertir_tramos(tramos, ["T2"])
        self.assertEqual(_rasgos(tramos, "T2"), antes)

    def test_no_toca_la_longitud(self):
        nodos, tramos = lateral(3)
        antes = _rasgos(tramos, "T2")["longitud"]
        topo.invertir_tramos(tramos, ["T2"])
        self.assertAlmostEqual(_rasgos(tramos, "T2")["longitud"], antes)

    def test_un_tramo_inexistente_no_rompe_los_demas(self):
        nodos, tramos = lateral(3)
        res = topo.invertir_tramos(tramos, ["T1", "FANTASMA"])
        self.assertTrue(res.ok)
        self.assertEqual(res.tramos_modificados, 1)


class TestPartir(unittest.TestCase):
    def test_parte_en_dos_y_crea_el_nodo(self):
        nodos, tramos = lateral(2, sep=10.0)
        res = topo.partir_tramo(nodos, tramos, "T1", (4.0, 0.0))
        self.assertTrue(res.ok, res.mensajes)
        self.assertEqual(res.nodos_creados, 1)
        self.assertEqual(res.tramos_creados, 1)
        nid, primero, segundo = res.ids
        self.assertAlmostEqual(_rasgos(tramos, primero)["longitud"], 4.0, places=6)
        self.assertAlmostEqual(_rasgos(tramos, segundo)["longitud"], 6.0, places=6)
        self.assertEqual(_rasgos(tramos, primero)["nodo_fin"], nid)
        self.assertEqual(_rasgos(tramos, segundo)["nodo_ini"], nid)

    def test_la_suma_de_las_dos_mitades_es_el_original(self):
        nodos, tramos = lateral(2, sep=10.0)
        antes = _rasgos(tramos, "T1")["longitud"]
        res = topo.partir_tramo(nodos, tramos, "T1", (2.5, 0.0))
        total = sum(_rasgos(tramos, t)["longitud"] for t in res.ids[1:])
        self.assertAlmostEqual(total, antes, places=6)

    def test_la_red_partida_sigue_conectada(self):
        nodos, tramos = lateral(3, sep=10.0)
        topo.partir_tramo(nodos, tramos, "T2", (14.0, 0.0))
        red = red_de(nodos, tramos)
        self.assertEqual(rev._conectividad(red), [], "la red quedó partida")

    def test_el_nodo_nuevo_cae_sobre_la_linea(self):
        """Aunque se pinche a un lado: el nodo se proyecta sobre la tubería."""
        nodos, tramos = lateral(2, sep=10.0)
        res = topo.partir_tramo(nodos, tramos, "T1", (4.0, 3.0))
        x, y = punto(nodos, res.ids[0])
        self.assertAlmostEqual(y, 0.0, places=9)
        self.assertAlmostEqual(x, 4.0, places=9)

    def test_interpola_la_cota_entre_los_extremos(self):
        nodos, tramos = lateral(2, sep=10.0)
        for f in nodos.getFeatures():
            if f["id"] == "E1":
                nodos.dataProvider().changeAttributeValues(
                    {f.id(): {nodos.fields().indexOf("cota"): 110.0}}
                )
        res = topo.partir_tramo(nodos, tramos, "T1", (2.5, 0.0))
        cota = _atributo(nodos, res.ids[0], "cota")
        self.assertAlmostEqual(cota, 102.5, places=3)

    def test_se_niega_si_el_punto_cae_en_un_extremo(self):
        nodos, tramos = lateral(2, sep=10.0)
        res = topo.partir_tramo(nodos, tramos, "T1", (0.001, 0.0))
        self.assertFalse(res.ok)
        self.assertIn("extremo", " ".join(res.mensajes))

    def test_se_niega_a_partir_una_bomba(self):
        nodos, tramos = lateral(2, sep=10.0)
        _nodo(nodos, "W1", -5.0, 0.0, TipoNodo.BOMBEO, None)
        _tramo(tramos, "BB1", "W1", "F1", [(-5.0, 0.0), (0.0, 0.0)], tipo=TipoTramo.BOMBA)
        res = topo.partir_tramo(nodos, tramos, "BB1", (-2.5, 0.0))
        self.assertFalse(res.ok)
        self.assertIn("bomba", " ".join(res.mensajes).lower())

    def test_respeta_la_traza_con_codo(self):
        """Partir una tubería quebrada conserva el quiebre en la mitad que toca."""
        nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
        _nodo(nodos, "F1", 0.0, 0.0, TipoNodo.RESERVORIO, None, carga_fija=130.0)
        _nodo(nodos, "N2", 10.0, 10.0, TipoNodo.UNION, None)
        _tramo(tramos, "C1", "F1", "N2", [(0, 0), (10, 0), (10, 10)], tipo=TipoTramo.MATRIZ)
        res = topo.partir_tramo(nodos, tramos, "C1", (10.0, 4.0))
        self.assertTrue(res.ok, res.mensajes)
        primera = _rasgos(tramos, res.ids[1])["pts"]
        self.assertEqual(primera[:2], [(0.0, 0.0), (10.0, 0.0)], "se perdió el codo")
        self.assertAlmostEqual(_rasgos(tramos, res.ids[1])["longitud"], 14.0, places=6)


class TestCorteSugerido(unittest.TestCase):
    """El enganche de «Partir tramo».

    No puede ser el enganche general del plugin: ahí manda el vértice, así que
    el clic se iría al nodo del extremo y partir en un extremo no parte nada.
    Este solo mira puntos que estén sobre la misma tubería que se va a partir.
    """

    def _escena(self):
        """Un portalateral de 0 a 100 con un codo, cruzado por un lateral."""
        nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
        _nodo(nodos, "P0", 0.0, 0.0, TipoNodo.UNION, None)
        _nodo(nodos, "P1", 100.0, 0.0, TipoNodo.UNION, None)
        porta = _tramo(
            tramos, "M1", "P0", "P1",
            [(0.0, 0.0), (60.0, 0.0), (100.0, 20.0)],
            tipo=TipoTramo.PORTALATERAL,
        )
        # un lateral que cruza el portalateral en x = 30
        _nodo(nodos, "A", 30.0, -25.0, TipoNodo.UNION, None)
        _nodo(nodos, "B", 30.0, 25.0, TipoNodo.UNION, None)
        _tramo(tramos, "L9", "A", "B", [(30.0, -25.0), (30.0, 25.0)])
        return nodos, tramos, porta

    def test_engancha_al_cruce_con_otra_tuberia(self):
        """Sin nodo en el cruce las dos líneas se ven tocarse pero no lo están."""
        nodos, tramos, porta = self._escena()
        c = topo.corte_sugerido(tramos, nodos, porta, (28.0, 1.5), 5.0)
        self.assertEqual(c.razon, "cruce")
        self.assertEqual(c.con, "L9")
        self.assertAlmostEqual(c.x, 30.0, places=6)
        self.assertAlmostEqual(c.y, 0.0, places=6)

    def test_engancha_al_codo_de_la_propia_tuberia(self):
        nodos, tramos, porta = self._escena()
        c = topo.corte_sugerido(tramos, nodos, porta, (58.0, 1.0), 5.0)
        self.assertEqual(c.razon, "vertice")
        self.assertAlmostEqual(c.x, 60.0, places=6)
        self.assertAlmostEqual(c.y, 0.0, places=6)

    def test_engancha_a_un_nodo_suelto_que_quedo_encima(self):
        """Cortar justo ahí es lo que lo conecta; a un palmo, no conecta nada."""
        nodos, tramos, porta = self._escena()
        _nodo(nodos, "H1", 45.0, 0.4, TipoNodo.HIDRANTE, None)
        c = topo.corte_sugerido(tramos, nodos, porta, (44.0, 1.0), 5.0)
        self.assertEqual(c.razon, "nodo")
        self.assertEqual(c.con, "H1")
        self.assertAlmostEqual(c.x, 45.0, places=6)
        self.assertAlmostEqual(c.y, 0.0, places=6)

    def test_lejos_de_todo_corta_donde_se_pincho(self):
        nodos, tramos, porta = self._escena()
        c = topo.corte_sugerido(tramos, nodos, porta, (15.0, 2.0), 5.0)
        self.assertEqual(c.razon, "libre")
        self.assertFalse(c.enganchado)
        self.assertAlmostEqual(c.x, 15.0, places=6)
        self.assertAlmostEqual(c.y, 0.0, places=6)

    def test_no_ofrece_sus_propios_extremos_aunque_haya_un_nodo_encima(self):
        """El nodo P0 es el arranque del portalateral y está sobre él.

        Si el enganche lo ofreciera, el clic se iría allí y `partir_tramo`
        contestaría «el punto cae sobre un extremo»: partir ahí no parte nada.
        """
        nodos, tramos, porta = self._escena()
        c = topo.corte_sugerido(tramos, nodos, porta, (0.6, 0.3), 5.0)
        self.assertEqual(c.razon, "libre")
        self.assertGreater(c.x, 0.05)

    def test_un_cruce_pegado_al_extremo_tampoco_se_ofrece(self):
        """Este es el que de verdad prueba el guardián de la abscisa.

        Los nodos propios ya se descartan por su id y los codos por su índice,
        así que ninguno de los dos llega a medir la abscisa. Un cruce sí: aquí
        cae a 3 cm del arranque, dentro del mínimo, y aceptarlo dejaría el corte
        en un punto donde `partir_tramo` se niega a partir.
        """
        nodos, tramos, porta = self._escena()
        _nodo(nodos, "C", 0.03, -8.0, TipoNodo.UNION, None)
        _nodo(nodos, "D", 0.03, 8.0, TipoNodo.UNION, None)
        _tramo(tramos, "L8", "C", "D", [(0.03, -8.0), (0.03, 8.0)])
        c = topo.corte_sugerido(tramos, nodos, porta, (0.5, 0.2), 5.0)
        self.assertNotEqual(c.razon, "cruce")
        res = topo.partir_tramo(nodos, tramos, "M1", c.punto)
        self.assertTrue(res.ok, res.mensajes)

    def test_gana_el_candidato_mas_cercano_al_clic(self):
        nodos, tramos, porta = self._escena()
        # el codo está en x=60 y hay un nodo suelto en x=50: se pincha en x=52
        _nodo(nodos, "H1", 50.0, 0.0, TipoNodo.HIDRANTE, None)
        c = topo.corte_sugerido(tramos, nodos, porta, (52.0, 0.5), 12.0)
        self.assertEqual(c.razon, "nodo")
        self.assertAlmostEqual(c.x, 50.0, places=6)

    def test_una_tolerancia_nula_no_engancha_a_nada(self):
        nodos, tramos, porta = self._escena()
        c = topo.corte_sugerido(tramos, nodos, porta, (29.0, 0.0), 0.0)
        self.assertEqual(c.razon, "libre")

    def test_partir_por_el_cruce_deja_el_nodo_justo_en_el_cruce(self):
        """De punta a punta: el enganche vale si el nodo acaba donde debía."""
        nodos, tramos, porta = self._escena()
        c = topo.corte_sugerido(tramos, nodos, porta, (28.0, 1.5), 5.0)
        res = topo.partir_tramo(nodos, tramos, "M1", c.punto)
        self.assertTrue(res.ok, res.mensajes)
        nuevo = [f for f in nodos.getFeatures() if str(f["id"]) == res.ids[0]]
        self.assertEqual(len(nuevo), 1)
        p = nuevo[0].geometry().asPoint()
        self.assertAlmostEqual(p.x(), 30.0, places=6)
        self.assertAlmostEqual(p.y(), 0.0, places=6)

    def test_la_explicacion_nombra_con_que_se_engancho(self):
        nodos, tramos, porta = self._escena()
        c = topo.corte_sugerido(tramos, nodos, porta, (28.0, 1.5), 5.0)
        self.assertIn("L9", c.explicacion())


class TestUnir(unittest.TestCase):
    def test_funde_los_dos_tramos_y_borra_el_nodo(self):
        nodos, tramos = lateral(2, sep=10.0)
        _volver_union(nodos, "E1")
        red = red_de(nodos, tramos)
        res = topo.unir_en_nodo(nodos, tramos, red, "E1")
        self.assertTrue(res.ok, res.mensajes)
        self.assertIsNone(punto(nodos, "E1"))
        fundido = _rasgos(tramos, "T1")
        self.assertAlmostEqual(fundido["longitud"], 20.0, places=6)
        self.assertEqual(fundido["nodo_ini"], "F1")
        self.assertEqual(fundido["nodo_fin"], "E2")

    def test_partir_y_unir_devuelve_la_red_al_punto_de_partida(self):
        nodos, tramos = lateral(2, sep=10.0)
        antes = _rasgos(tramos, "T1")["longitud"]
        res = topo.partir_tramo(nodos, tramos, "T1", (3.0, 0.0))
        red = red_de(nodos, tramos)
        topo.unir_en_nodo(nodos, tramos, red, res.ids[0])
        self.assertAlmostEqual(_rasgos(tramos, "T1")["longitud"], antes, places=6)
        self.assertIsNone(punto(nodos, res.ids[0]))

    def test_se_niega_en_un_emisor(self):
        """Fundir ahí borraría el emisor, y con él su caudal."""
        nodos, tramos = lateral(2, sep=10.0)
        red = red_de(nodos, tramos)
        res = topo.unir_en_nodo(nodos, tramos, red, "E1")
        self.assertFalse(res.ok)
        self.assertIn("caudal", " ".join(res.mensajes))
        self.assertIsNotNone(punto(nodos, "E1"), "el emisor no debía borrarse")

    def test_se_niega_en_la_fuente(self):
        nodos, tramos = lateral(2, sep=10.0)
        red = red_de(nodos, tramos)
        res = topo.unir_en_nodo(nodos, tramos, red, "F1")
        self.assertFalse(res.ok)
        self.assertIn("fuente", " ".join(res.mensajes))

    def test_se_niega_en_un_cruce(self):
        nodos, tramos = subunidad()
        red = red_de(nodos, tramos)
        res = topo.unir_en_nodo(nodos, tramos, red, "P1")
        self.assertFalse(res.ok)
        self.assertIn("3", " ".join(res.mensajes))

    def test_avisa_si_los_diametros_no_coinciden(self):
        nodos, tramos = lateral(2, sep=10.0)
        _volver_union(nodos, "E1")
        for f in tramos.getFeatures():
            if f["id"] == "T2":
                tramos.dataProvider().changeAttributeValues(
                    {f.id(): {tramos.fields().indexOf("di_mm"): 63.0}}
                )
        red = red_de(nodos, tramos)
        res = topo.unir_en_nodo(nodos, tramos, red, "E1")
        self.assertTrue(res.ok)
        self.assertIn("diámetro", " ".join(res.mensajes))


class TestRepetir(unittest.TestCase):
    def test_crea_las_copias_colgadas_del_portalateral(self):
        nodos, tramos = subunidad(largo_porta=40.0, paso=10.0, emisores=3, sep=5.0)
        red = red_de(nodos, tramos)
        res = topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 2, 10.0)
        self.assertTrue(res.ok, res.mensajes)
        self.assertEqual(res.tramos_creados, 6, "3 tramos por copia")
        nueva = red_de(nodos, tramos)
        self.assertEqual(rev._conectividad(nueva), [], "alguna copia quedó suelta")

    def test_si_ya_hay_salida_en_el_punto_se_cuelga_de_ella(self):
        """El portalateral ya tenía nodos cada 10 m: no hay que partir nada."""
        nodos, tramos = subunidad(largo_porta=40.0, paso=10.0)
        red = red_de(nodos, tramos)
        res = topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 2, 10.0)
        self.assertEqual(res.nodos_creados, 2 * 3, "se crearon nodos de más")
        self.assertEqual(len([t for t in tramos.getFeatures() if t["tipo"] == "portalateral"]), 4)

    def test_las_copias_van_a_su_espaciamiento(self):
        nodos, tramos = subunidad()
        red = red_de(nodos, tramos)
        topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 2, 10.0)
        xs = sorted({round(x, 3) for x, y in _emisores(nodos) if abs(y - 5.0) < 1e-6})
        self.assertEqual(xs, [10.0, 20.0, 30.0])

    def test_las_copias_conservan_el_emisor_y_su_caudal(self):
        nodos, tramos = subunidad()
        red = red_de(nodos, tramos)
        topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 1, 10.0)
        caudales = {
            _atributo_de(f, "q_nom_lh")
            for f in nodos.getFeatures()
            if f["tipo"] == TipoNodo.EMISOR.value
        }
        self.assertEqual(len(caudales), 1, f"las copias cambiaron de caudal: {caudales}")

    def test_no_copia_los_resultados_del_calculo(self):
        nodos, tramos = subunidad()
        for f in nodos.getFeatures():
            if f["id"] == "E1":
                nodos.dataProvider().changeAttributeValues(
                    {f.id(): {nodos.fields().indexOf("presion"): 12.5}}
                )
        red = red_de(nodos, tramos)
        topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 1, 10.0)
        con_presion = [f["id"] for f in nodos.getFeatures() if f["presion"]]
        self.assertEqual(con_presion, ["E1"], "la copia arrastró la presión del original")

    def test_cada_copia_parte_el_portalateral_donde_le_toca(self):
        """Con el portalateral de una sola pieza, cada copia tiene que partirlo."""
        nodos, tramos = subunidad(largo_porta=40.0, paso=40.0)
        red = red_de(nodos, tramos)
        antes = len(list(tramos.getFeatures()))
        res = topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 2, -10.0)
        self.assertTrue(res.ok, res.mensajes)
        # 2 copias x 3 tramos + 2 particiones del portalateral
        self.assertEqual(len(list(tramos.getFeatures())), antes + 8)
        porta = sorted(
            round(float(t["longitud"]), 3)
            for t in tramos.getFeatures()
            if t["tipo"] == "portalateral"
        )
        self.assertEqual(porta, [10.0, 10.0, 20.0], "el portalateral no se partió bien")

    def test_el_sentido_negativo_repite_hacia_atras(self):
        """El lateral cuelga de P1 (x=10); con -10 la copia va a x=0."""
        nodos, tramos = subunidad()
        red = red_de(nodos, tramos)
        res = topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 1, -10.0)
        self.assertTrue(res.ok, res.mensajes)
        xs = {round(x, 3) for x, y in _emisores(nodos) if abs(y - 5.0) < 1e-6}
        self.assertEqual(xs, {0.0, 10.0})

    def test_recorta_al_sector(self):
        nodos, tramos = subunidad(emisores=4, sep=5.0)
        red = red_de(nodos, tramos)
        # una franja que solo deja pasar 12 m hacia +Y
        sector = geo.Poligono(exterior=[(-5, -5), (60, -5), (60, 12), (-5, 12)])
        res = topo.repetir_cadena(
            nodos, tramos, red, ["L1", "L2", "L3", "L4"], 1, 10.0, poligono=sector
        )
        self.assertTrue(res.ok, res.mensajes)
        ys = [y for x, y in _emisores(nodos) if abs(x - 20.0) < 1e-6]
        self.assertTrue(max(ys) <= 12.0 + 1e-6, ys)
        self.assertLess(len(ys), 4, "no se recortó nada")

    def test_se_niega_con_una_seleccion_rota(self):
        nodos, tramos = subunidad()
        red = red_de(nodos, tramos)
        res = topo.repetir_cadena(nodos, tramos, red, ["L1", "L3"], 1, 10.0)
        self.assertFalse(res.ok)
        self.assertIn("continuo", " ".join(res.mensajes))

    def test_para_cuando_se_acaba_el_portalateral(self):
        nodos, tramos = subunidad(largo_porta=40.0, paso=10.0)
        red = red_de(nodos, tramos)
        res = topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 10, 10.0)
        self.assertTrue(res.ok)
        self.assertIn("fuera del portalateral", " ".join(res.mensajes))


class TestClavePrimaria(unittest.TestCase):
    """El `fid` del GeoPackage no se copia nunca.

    Es la clave primaria de la capa y QGIS la expone como un campo más.
    Duplicar un elemento arrastrándola hace que el proveedor rechace la
    inserción con «UNIQUE constraint failed: red_tramos.fid», que fue
    exactamente lo que pasaba al partir un tramo y al repetir un lateral.
    """

    def test_partir_no_repite_el_fid(self):
        nodos, tramos = lateral(2, sep=10.0)
        res = topo.partir_tramo(nodos, tramos, "T1", (4.0, 0.0))
        self.assertTrue(res.ok, res.mensajes)
        self.assertEqual(_fids_unicos(tramos), None)
        self.assertEqual(_fids_unicos(nodos), None)

    def test_repetir_no_repite_el_fid(self):
        nodos, tramos = subunidad(largo_porta=40.0, paso=40.0)
        red = red_de(nodos, tramos)
        res = topo.repetir_cadena(nodos, tramos, red, ["L1", "L2", "L3"], 2, -10.0)
        self.assertTrue(res.ok, res.mensajes)
        self.assertEqual(_fids_unicos(tramos), None)
        self.assertEqual(_fids_unicos(nodos), None)

    def test_la_copia_no_hereda_la_clave_del_original(self):
        nodos, tramos = lateral(3, sep=10.0)
        original = next(f for f in tramos.getFeatures() if f["id"] == "T1")
        copia = topo._copiar(original, tramos.fields(), "T99")
        self.assertIsNone(copia["fid"], "la copia se llevó el fid del original")
        self.assertEqual(copia["nodo_ini"], original["nodo_ini"])

    def test_el_proveedor_asigna_una_clave_nueva(self):
        nodos, tramos = lateral(2, sep=10.0)
        antes = {f["fid"] for f in tramos.getFeatures()}
        topo.partir_tramo(nodos, tramos, "T1", (4.0, 0.0))
        despues = {f["fid"] for f in tramos.getFeatures()}
        self.assertEqual(len(despues), len(antes) + 1)
        self.assertTrue(all(v is not None for v in despues))


def _fids_unicos(capa):
    """None si no hay repetidos; si los hay, el primero que se repite."""
    vistos = set()
    for f in capa.getFeatures():
        clave = f["fid"]
        if clave in vistos:
            return clave
        vistos.add(clave)
    return None


class TestBuscarElementos(unittest.TestCase):
    def test_encuentra_el_tramo_bajo_el_punto(self):
        nodos, tramos = lateral(3, sep=10.0)
        f = topo.tramo_bajo(tramos, (15.0, 0.4), 1.0)
        self.assertIsNotNone(f)
        self.assertEqual(f["id"], "T2")

    def test_no_devuelve_nada_fuera_de_la_tolerancia(self):
        nodos, tramos = lateral(3, sep=10.0)
        self.assertIsNone(topo.tramo_bajo(tramos, (15.0, 40.0), 1.0))

    def test_encuentra_el_nodo_bajo_el_punto(self):
        nodos, tramos = lateral(3, sep=10.0)
        f = topo.nodo_bajo(nodos, (20.2, 0.1), 1.0)
        self.assertEqual(f["id"], "E2")

    def test_gana_el_tramo_mas_cercano_aunque_su_caja_este_lejos(self):
        """Una diagonal larga tiene una caja envolvente enorme: hay que medir."""
        nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
        _nodo(nodos, "F1", 0.0, 0.0, TipoNodo.RESERVORIO, None, carga_fija=130.0)
        _nodo(nodos, "N2", 100.0, 100.0, TipoNodo.UNION, None)
        _nodo(nodos, "N3", 100.0, 0.0, TipoNodo.UNION, None)
        _tramo(tramos, "D1", "F1", "N2", [(0, 0), (100, 100)], tipo=TipoTramo.MATRIZ)
        _tramo(tramos, "H1", "F1", "N3", [(0, 0), (100, 0)], tipo=TipoTramo.MATRIZ)
        f = topo.tramo_bajo(tramos, (60.0, 1.0), 3.0)
        self.assertEqual(f["id"], "H1")

    def test_si_el_indice_no_da_candidatos_se_recorre_la_capa(self):
        """Un índice que no devuelve nada dejaba el clic cayendo en el vacío.

        Ocurría sin dar error de ninguna clase: sin candidatos no hay elemento,
        y el usuario solo veía que la herramienta no respondía. Con pocas
        geometrías, recorrerlas todas no cuesta nada y no puede fallar.
        """
        nodos, tramos = lateral(3, sep=10.0)

        class IndiceMudo:
            def nearestNeighbor(self, *_a):
                return []

        original = topo._indice
        topo._indice = lambda _capa: IndiceMudo()
        try:
            f = topo.tramo_bajo(tramos, (15.0, 0.4), 1.0)
            self.assertIsNotNone(f, "sin índice no encontró la tubería que tenía debajo")
            self.assertEqual(f["id"], "T2")
        finally:
            topo._indice = original

    def test_la_distancia_al_mas_cercano_se_puede_preguntar_sin_tolerancia(self):
        """Es lo que convierte «no hay nada aquí» en un diagnóstico."""
        nodos, tramos = lateral(3, sep=10.0)
        f, d = topo.mas_cercano_con_distancia(tramos, (15.0, 400.0), linea=True)
        self.assertIsNotNone(f)
        self.assertAlmostEqual(d, 400.0, places=6)


class TestNumerador(unittest.TestCase):
    def test_no_repite_identificadores_ya_usados(self):
        nodos, tramos = lateral(3)
        num = topo.Numerador(nodos, tramos)
        self.assertNotIn(num.nuevo("E"), {"E1", "E2", "E3"})
        self.assertNotIn(num.nuevo("T"), {"T1", "T2", "T3"})

    def test_no_repite_dentro_de_la_misma_tanda(self):
        nodos, tramos = lateral(3)
        num = topo.Numerador(nodos, tramos)
        entregados = [num.nuevo("E") for _ in range(20)]
        self.assertEqual(len(set(entregados)), 20)


class TestGradiente(unittest.TestCase):
    """El aviso de gradiente hidráulico excesivo.

    Existe porque el control de velocidad no basta: la velocidad crece con D⁻²
    y el gradiente con D⁻⁵, así que una tubería demasiado estrecha para su papel
    puede ir a velocidad correcta y estar perdiendo cien metros por kilómetro.
    """

    def _red(self, tipo, j):
        """Una red de un tramo al que se le pone a mano el gradiente."""
        from agroft_hidraulica.core.red import Nodo, Red, Tramo

        red = Red()
        red.add_nodo(Nodo("F1", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=130))
        red.add_nodo(Nodo("N1", TipoNodo.UNION, 72, 0, 100))
        t = Tramo("C1", tipo, "F1", "N1", 72.0)
        t.grad_hidraulico = j
        t.velocidad = 1.24
        red.add_tramo(t)
        return red

    def test_una_matriz_a_cien_por_kilometro_se_avisa(self):
        problemas = rev.gradientes(self._red(TipoTramo.MATRIZ, 100.0))
        self.assertEqual([p.clave for p in problemas], ["gradiente_alto"])
        self.assertEqual(problemas[0].tramos, ["C1"])
        self.assertFalse(problemas[0].bloquea, "es un aviso, no impide calcular")

    def test_un_lateral_al_mismo_gradiente_no_se_avisa(self):
        """En un lateral de 16 mm, cien metros por kilómetro es lo normal."""
        self.assertEqual(rev.gradientes(self._red(TipoTramo.LATERAL, 100.0)), [])

    def test_un_lateral_desbocado_si_se_avisa(self):
        self.assertEqual(len(rev.gradientes(self._red(TipoTramo.LATERAL, 200.0))), 1)

    def test_el_umbral_depende_del_tipo_de_tramo(self):
        for tipo, dentro, fuera in (
            (TipoTramo.LATERAL, 140.0, 160.0),
            (TipoTramo.PORTALATERAL, 70.0, 90.0),
            (TipoTramo.MATRIZ, 25.0, 35.0),
        ):
            with self.subTest(tipo=tipo):
                self.assertEqual(rev.gradientes(self._red(tipo, dentro)), [])
                self.assertEqual(len(rev.gradientes(self._red(tipo, fuera))), 1)

    def test_sin_calcular_no_hay_gradiente_que_revisar(self):
        """Sin caudal no hay gradiente: no es un problema, es que no se sabe."""
        self.assertEqual(rev.gradientes(self._red(TipoTramo.MATRIZ, None)), [])

    def test_el_detalle_da_el_peor_con_su_diametro_y_su_velocidad(self):
        red = self._red(TipoTramo.MATRIZ, 100.0)
        from agroft_hidraulica.core.catalogo import catalogo_por_defecto

        red.tramos["C1"].tuberia = min(
            catalogo_por_defecto().por_material("PE riego"), key=lambda t: abs(t.di_mm - 21.0)
        )
        detalle = rev.gradientes(red)[0].detalle
        self.assertIn("C1", detalle)
        self.assertIn("100", detalle)
        self.assertIn("30", detalle)
        self.assertIn("1.24", detalle)

    def test_una_bomba_no_tiene_gradiente(self):
        """Aporta carga en vez de perderla: el gradiente ahí no significa nada."""
        self.assertEqual(rev.gradientes(self._red(TipoTramo.BOMBA, 500.0)), [])

    def test_los_limites_se_pueden_cambiar(self):
        red = self._red(TipoTramo.MATRIZ, 100.0)
        self.assertEqual(rev.gradientes(red, {TipoTramo.MATRIZ.value: 200.0}), [])

    def test_revisar_incluye_el_aviso(self):
        """Y no solo `gradientes()` por su cuenta."""
        red = self._red(TipoTramo.MATRIZ, 100.0)
        self.assertIn("gradiente_alto", [p.clave for p in rev.revisar(red)])


class TestRevision(unittest.TestCase):
    def test_una_red_sana_no_tiene_problemas(self):
        nodos, tramos = lateral(4)
        self.assertEqual(rev.revisar(red_de(nodos, tramos)), [])

    def test_detecta_la_falta_de_fuente(self):
        nodos, tramos = lateral(3)
        _volver_union(nodos, "F1")
        problemas = rev.revisar(red_de(nodos, tramos))
        self.assertEqual([p.clave for p in problemas], ["sin_fuente"])
        self.assertTrue(problemas[0].bloquea)

    def test_detecta_la_red_partida_y_nombra_a_los_culpables(self):
        nodos, tramos = lateral(3)
        _nodo(nodos, "X1", 500.0, 500.0, TipoNodo.UNION, None)
        _nodo(nodos, "X2", 510.0, 500.0)
        _tramo(tramos, "Z1", "X1", "X2", [(500, 500), (510, 500)])
        problemas = {p.clave: p for p in rev.revisar(red_de(nodos, tramos))}
        self.assertIn("red_partida", problemas)
        self.assertEqual(set(problemas["red_partida"].nodos), {"X1", "X2"})

    def test_los_errores_van_antes_que_los_avisos(self):
        nodos, tramos = lateral(3)
        _volver_union(nodos, "F1")
        _nodo(nodos, "S1", 900.0, 0.0, TipoNodo.UNION, None)
        problemas = rev.revisar(red_de(nodos, tramos))
        gravedades = [p.gravedad for p in problemas]
        self.assertEqual(gravedades, sorted(gravedades, key=lambda g: g != rev.ERROR))

    def test_detecta_nodos_pisados(self):
        nodos, tramos = lateral(3)
        red = red_de(nodos, tramos)
        posiciones = {n.id: (n.x, n.y) for n in red.nodos.values()}
        posiciones["E3"] = posiciones["E2"]
        problemas = {p.clave for p in rev.revisar(red, posiciones=posiciones)}
        self.assertIn("nodos_pisados", problemas)

    def test_detecta_la_longitud_que_no_coincide_con_el_dibujo(self):
        nodos, tramos = lateral(3, sep=10.0)
        red = red_de(nodos, tramos)
        problemas = {
            p.clave for p in rev.revisar(red, longitudes={"T2": 25.0})
        }
        self.assertIn("longitud_discrepante", problemas)

    def test_no_avisa_por_una_diferencia_de_milimetros(self):
        nodos, tramos = lateral(3, sep=10.0)
        red = red_de(nodos, tramos)
        problemas = {p.clave for p in rev.revisar(red, longitudes={"T2": 10.004})}
        self.assertNotIn("longitud_discrepante", problemas)

    def test_detecta_tuberias_duplicadas(self):
        nodos, tramos = lateral(3, sep=10.0)
        _tramo(tramos, "T99", "F1", "E1", [(0, 0), (10, 0)])
        problemas = {p.clave for p in rev.revisar(red_de(nodos, tramos))}
        self.assertIn("tramo_duplicado", problemas)

    def test_el_resumen_distingue_errores_de_avisos(self):
        self.assertIn("no tiene problemas", rev.resumen([]))
        texto = rev.resumen(
            [rev.Problema(rev.ERROR, "a", "A"), rev.Problema(rev.AVISO, "b", "B")]
        )
        self.assertIn("impiden calcular", texto)
        self.assertIn("aviso", texto)


class TestPerfil(unittest.TestCase):
    def _red_con_resultados(self):
        nodos, tramos = lateral(4, sep=10.0)
        red = red_de(nodos, tramos)
        for i, nid in enumerate(["F1", "E1", "E2", "E3", "E4"]):
            red.nodos[nid].cota = 100.0 + i
            red.nodos[nid].carga = 130.0 - i * 0.5
            red.nodos[nid].presion = red.nodos[nid].carga - red.nodos[nid].cota
        return red

    def test_la_ruta_va_desde_la_fuente(self):
        red = self._red_con_resultados()
        ruta = perfil_mod.ruta_desde_fuente(red, "T3")
        self.assertEqual(ruta, (["T1", "T2", "T3"], "F1"))

    def test_las_abscisas_se_acumulan(self):
        red = self._red_con_resultados()
        p = perfil_mod.perfil_hasta(red, "T4")
        self.assertEqual([round(x.s, 3) for x in p.puntos], [0.0, 10.0, 20.0, 30.0, 40.0])
        self.assertAlmostEqual(p.largo, 40.0)

    def test_encuentra_la_presion_minima(self):
        red = self._red_con_resultados()
        p = perfil_mod.perfil_hasta(red, "T4")
        self.assertEqual(p.presion_minima.nodo, "E4")
        self.assertAlmostEqual(p.presion_minima.presion, 128.0 - 104.0)

    def test_el_desnivel_es_la_diferencia_de_cotas(self):
        red = self._red_con_resultados()
        self.assertAlmostEqual(perfil_mod.perfil_hasta(red, "T4").desnivel, 4.0)

    def test_la_perdida_total_es_la_caida_de_carga(self):
        red = self._red_con_resultados()
        self.assertAlmostEqual(perfil_mod.perfil_hasta(red, "T4").perdida_total, 2.0)

    def test_sin_resultados_avisa_pero_dibuja_el_terreno(self):
        nodos, tramos = lateral(3, sep=10.0)
        p = perfil_mod.perfil_hasta(red_de(nodos, tramos), "T3")
        self.assertFalse(p.vacio)
        self.assertFalse(p.con_resultados)
        self.assertTrue(any("resultados" in a for a in p.avisos))

    def test_la_bomba_no_suma_distancia(self):
        nodos, tramos = lateral(2, sep=10.0)
        _nodo(nodos, "W1", -5.0, 0.0, TipoNodo.BOMBEO, None, carga_fija=100.0)
        _tramo(tramos, "BB1", "W1", "F1", [(-5, 0), (0, 0)], tipo=TipoTramo.BOMBA)
        _volver_union(nodos, "F1")
        red = red_de(nodos, tramos)
        p = perfil_mod.perfil_hasta(red, "T2")
        salto = [t for t in p.tramos if t.es_bomba]
        self.assertEqual(len(salto), 1)
        self.assertAlmostEqual(salto[0].s_ini, salto[0].s_fin)

    def test_la_tabla_lleva_cabecera_y_una_fila_por_nodo(self):
        red = self._red_con_resultados()
        filas = perfil_mod.perfil_hasta(red, "T4").a_filas()
        self.assertEqual(filas[0][0], "s_m")
        self.assertEqual(len(filas), 6)

    def test_el_rango_vertical_abarca_terreno_y_piezometrica(self):
        red = self._red_con_resultados()
        p = perfil_mod.perfil_hasta(red, "T4")
        lo, hi = p.rango_z()
        self.assertLess(lo, 100.0)
        self.assertGreater(hi, 130.0)

    def test_la_traza_se_orienta_segun_como_se_llega(self):
        """Un tramo dibujado al revés no debe invertir el recorrido."""
        red = self._red_con_resultados()
        geometrias = {
            "T1": [(0.0, 0.0), (10.0, 0.0)],
            "T2": [(20.0, 0.0), (10.0, 0.0)],     # dibujado al revés
        }
        traza = perfil_mod.coordenadas_ruta(red, ["T1", "T2"], "F1", geometrias)
        self.assertEqual(traza[0], (0.0, 0.0))
        self.assertEqual(traza[-1], (20.0, 0.0))


# ---------------------------------------------------------------------------
# utilidades de las pruebas
# ---------------------------------------------------------------------------


def _rasgos(capa, tid):
    for f in capa.getFeatures():
        if f["id"] == tid:
            g = f.geometry()
            pts = [(p.x(), p.y()) for p in g.asPolyline()]
            return {
                "nodo_ini": f["nodo_ini"],
                "nodo_fin": f["nodo_fin"],
                "longitud": float(f["longitud"] or 0.0),
                "pts": pts,
            }
    return {}


def _atributo(capa, nid, campo):
    for f in capa.getFeatures():
        if f["id"] == nid:
            return f[campo]
    return None


def _atributo_de(f, campo):
    valor = f[campo]
    return None if valor is None else round(float(valor), 6)


def _emisores(capa):
    salida = []
    for f in capa.getFeatures():
        if f["tipo"] != TipoNodo.EMISOR.value:
            continue
        p = f.geometry().asPoint()
        salida.append((p.x(), p.y()))
    return salida


def _volver_union(capa, nid):
    """Convierte un nodo en una unión sin consumo ni carga fija."""
    campos = capa.fields()
    for f in capa.getFeatures():
        if f["id"] != nid:
            continue
        capa.dataProvider().changeAttributeValues(
            {
                f.id(): {
                    campos.indexOf("tipo"): TipoNodo.UNION.value,
                    campos.indexOf("emisor"): "",
                    campos.indexOf("q_nom_lh"): 0.0,
                    campos.indexOf("carga_fija"): None,
                }
            }
        )
        return


if __name__ == "__main__":
    unittest.main(verbosity=2)
