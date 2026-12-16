"""Lo que los generadores escriben en las capas: laterales, sectores y bombas.

Sustituye las clases de `qgis.core` que usa el generador por equivalentes
mínimas —punto, geometría, feature, capa— para poder comprobar sobre la
geometría real qué se crea y dónde cae, sin arrancar QGIS.

Lo que se verifica es lo que el usuario ve en el mapa: que ningún emisor quede
fuera del lindero del sector, que el lado se decida solo cuando el portalateral
va por el borde, que el caudal del portalateral corresponda a los emisores que
de verdad se crearon, y que la bomba quede como un tramo entre su succión y su
impulsión con la curva escrita en el atributo.

    python3 tests/test_generadores.py
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                      # noqa: E402
    CAMPOS_NODOS,
    CAMPOS_TRAMOS,
    Capa,
    instalar,
)

instalar()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import geometria as geo            # noqa: E402
from agroft_hidraulica.core.catalogo import (                  # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import ParametrosProyecto      # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba            # noqa: E402
from agroft_hidraulica.gui.generadores import (                # noqa: E402
    ConfigBomba,
    ConfigLateral,
    ConfigPortalateral,
    generar_bomba,
    generar_lateral,
    generar_portalateral,
)

CUADRADO = geo.Poligono(
    exterior=[(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)],
    nombre="S1",
)
# Parcela que se estrecha: el lado norte mide la mitad que el sur.
TRAPECIO = geo.Poligono(
    exterior=[(0.0, 0.0), (100.0, 0.0), (100.0, 40.0), (0.0, 80.0)],
    nombre="Trapecio",
)


def _capas():
    return Capa(CAMPOS_NODOS), Capa(CAMPOS_TRAMOS)


def _cfg(
    sector=None,
    lados="auto",
    largo=200.0,
    retiro=0.0,
    sep_lat=10.0,
    sep_emisor=2.0,
    emisor="Gotero AC 1.6 L/h",
):
    cl = ConfigLateral(
        emisor=catalogo_emisores_por_defecto().buscar(emisor),
        separacion=sep_emisor,
        primero_a_mitad=True,
    )
    return ConfigPortalateral(
        separacion_laterales=sep_lat,
        lados=lados,
        largo_lateral=largo,
        config_lateral=cl,
        material="PVC",
        telescopico=False,
        sector=sector,
        retiro_borde=retiro,
    )


def _generar(cfg, trazo):
    nodos, tramos = _capas()
    res = generar_portalateral(
        nodos, tramos, trazo, cfg, catalogo_por_defecto(), ParametrosProyecto()
    )
    return nodos, tramos, res


def _emisores(capa_nodos):
    return [f for f in capa_nodos.features if f["tipo"] == "emisor"]


def _puntos(features):
    return [(f.geometry().asPoint().x(), f.geometry().asPoint().y()) for f in features]


class TestSectorRecortaLaterales(unittest.TestCase):
    # --- lado automático ---------------------------------------------------

    def test_portalateral_por_el_borde_solo_riega_hacia_adentro(self):
        """El caso de campo: el portalateral va por la calle, en el lindero sur."""
        cfg = _cfg(sector=CUADRADO)
        nodos, _tramos, res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        pts = _puntos(_emisores(nodos))
        self.assertTrue(pts, "no se generó ningún emisor")
        self.assertTrue(all(y > 0 for _x, y in pts), "hay emisores fuera del sector")
        self.assertTrue(all(CUADRADO.contiene(p) for p in pts))
        self.assertIn("solo hacia", " ".join(res.mensajes))

    def test_portalateral_por_el_medio_riega_a_los_dos_lados(self):
        cfg = _cfg(sector=CUADRADO)
        nodos, _t, _res = _generar(cfg, [(0.0, 50.0), (100.0, 50.0)])
        pts = _puntos(_emisores(nodos))
        self.assertTrue(any(y > 50 for _x, y in pts))
        self.assertTrue(any(y < 50 for _x, y in pts))
        self.assertTrue(all(CUADRADO.contiene(p) for p in pts))

    def test_el_lado_depende_del_sentido_del_trazo(self):
        """Dibujar el mismo lindero al revés no debe cambiar el resultado."""
        ida = _puntos(_emisores(_generar(_cfg(sector=CUADRADO), [(0.0, 0.0), (100.0, 0.0)])[0]))
        vuelta = _puntos(_emisores(_generar(_cfg(sector=CUADRADO), [(100.0, 0.0), (0.0, 0.0)])[0]))
        self.assertTrue(all(y > 0 for _x, y in vuelta))
        self.assertEqual(len(ida), len(vuelta))

    # --- largo recortado ---------------------------------------------------

    def test_el_largo_maximo_manda_si_el_sector_es_mas_grande(self):
        cfg = _cfg(sector=CUADRADO, largo=30.0)
        nodos, _t, _res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        ys = [y for _x, y in _puntos(_emisores(nodos))]
        self.assertLessEqual(max(ys), 30.0 + 1e-6)
        self.assertGreater(max(ys), 28.0)

    def test_los_laterales_se_acortan_en_la_parte_estrecha(self):
        cfg = _cfg(sector=TRAPECIO, sep_lat=20.0)
        nodos, _t, res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        pts = _puntos(_emisores(nodos))
        self.assertTrue(all(TRAPECIO.contiene(p) for p in pts))
        # el lateral de la izquierda llega mucho más lejos que el de la derecha
        izquierda = max(y for x, y in pts if x < 20)
        derecha = max(y for x, y in pts if x > 80)
        self.assertGreater(izquierda, derecha + 20.0)
        self.assertIn("ajustados a la subunidad", " ".join(res.mensajes))

    def test_el_retiro_deja_libre_el_borde(self):
        retiro = 8.0
        cfg = _cfg(sector=CUADRADO, retiro=retiro)
        nodos, _t, _res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        ys = [y for _x, y in _puntos(_emisores(nodos))]
        self.assertLessEqual(max(ys), 100.0 - retiro + 1e-6)

    def test_sin_sector_todos_los_laterales_miden_igual(self):
        cfg = _cfg(sector=None, lados="ambos", largo=40.0)
        nodos, _t, _res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        ys = sorted({round(abs(y), 3) for _x, y in _puntos(_emisores(nodos))})
        self.assertAlmostEqual(max(ys), 39.0, places=3)   # 20 emisores cada 2 m
        self.assertEqual(len(_emisores(nodos)), 10 * 2 * 20)

    # --- coherencia hidráulica --------------------------------------------

    def test_el_caudal_del_portalateral_cuadra_con_los_emisores_creados(self):
        """El tramo de cabecera debe llevar exactamente lo que consumen los emisores.

        Se usa un microaspersor y no un gotero para que el caudal no se pierda
        en los dos decimales con que se rotula el tramo.
        """
        cfg = _cfg(
            sector=TRAPECIO, sep_lat=20.0, sep_emisor=5.0, emisor="Microaspersor 70 L/h"
        )
        nodos, tramos, _res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        emisores = _emisores(nodos)
        self.assertGreater(len(emisores), 20)
        q_total = sum(float(f["q_nom_lh"]) for f in emisores) / 3600.0 / 1000.0
        cabecera = [f for f in tramos.features if f["tipo"] == "portalateral"][0]
        q_cabecera = float(str(cabecera["etiqueta"]).split()[0]) / 1000.0
        self.assertAlmostEqual(q_cabecera, q_total, delta=6e-6)

    def test_los_laterales_comparten_diametro(self):
        """Un mosaico de diámetros sería imposible de comprar."""
        cfg = _cfg(sector=TRAPECIO, sep_lat=20.0)
        _n, tramos, _res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        diametros = {f["di_mm"] for f in tramos.features if f["tipo"] == "lateral"}
        self.assertEqual(len(diametros), 1)

    def test_las_salidas_sin_riego_se_omiten(self):
        """Un triángulo deja sin laterales el extremo en punta."""
        triangulo = geo.Poligono(
            exterior=[(0.0, 0.0), (100.0, 0.0), (0.0, 20.0)], nombre="Triángulo"
        )
        cfg = _cfg(sector=triangulo, sep_lat=10.0, sep_emisor=5.0)
        nodos, tramos, res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        salidas = [f for f in tramos.features if f["tipo"] == "portalateral"]
        self.assertLess(len(salidas), 10)
        self.assertTrue(all(triangulo.contiene(p) for p in _puntos(_emisores(nodos))))
        self.assertIn("se omitieron", " ".join(res.mensajes))

    # --- lateral suelto ----------------------------------------------------

    def test_el_lateral_dibujado_a_mano_se_corta_en_el_lindero(self):
        nodos, tramos = _capas()
        cfg = ConfigLateral(
            emisor=catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h"),
            separacion=2.0,
            sector=CUADRADO,
        )
        res = generar_lateral(
            nodos, tramos, [(50.0, 10.0), (50.0, 300.0)], cfg,
            catalogo_por_defecto(), ParametrosProyecto(),
        )
        ys = [y for _x, y in _puntos(_emisores(nodos))]
        self.assertLessEqual(max(ys), 100.0)
        self.assertIn("recortado a la subunidad", " ".join(res.mensajes))

    def test_un_lateral_fuera_del_sector_no_se_genera(self):
        nodos, tramos = _capas()
        cfg = ConfigLateral(
            emisor=catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h"),
            separacion=2.0,
            sector=CUADRADO,
        )
        res = generar_lateral(
            nodos, tramos, [(200.0, 200.0), (300.0, 200.0)], cfg,
            catalogo_por_defecto(), ParametrosProyecto(),
        )
        self.assertEqual(_emisores(nodos), [])
        self.assertIn("fuera de la subunidad", " ".join(res.mensajes))


class TestGenerarValvula(unittest.TestCase):
    """La válvula es un tramo, no un nodo: se dibuja con dos clics."""

    def _cfg(self, **kw):
        from agroft_hidraulica.core.red import TipoValvula
        from agroft_hidraulica.gui.generadores import ConfigValvula

        base = dict(
            tipo_valvula=TipoValvula.PRV,
            consigna=20.0,
            diametro_mm=80.0,
            nombre="reguladora S3",
        )
        base.update(kw)
        return ConfigValvula(**base)

    def _generar(self, cfg=None, coords=((0.0, 0.0), (3.0, 0.0))):
        from agroft_hidraulica.gui.generadores import generar_valvula

        nodos, tramos = _capas()
        res = generar_valvula(nodos, tramos, list(coords), cfg or self._cfg())
        return nodos, tramos, res

    def test_crea_el_tramo_entre_dos_nodos(self):
        nodos, tramos, res = self._generar()
        self.assertEqual(res.tramos_creados, 1, res.mensajes)
        self.assertEqual(len(nodos.features), 2)
        t = tramos.features[0]
        self.assertEqual(t["tipo"], "valvula")
        self.assertNotEqual(t["nodo_ini"], t["nodo_fin"])

    def test_escribe_el_tipo_la_consigna_y_el_diametro(self):
        _n, tramos, _r = self._generar()
        t = tramos.features[0]
        self.assertEqual(t["valvula"], "PRV")
        self.assertAlmostEqual(t["consigna"], 20.0)
        self.assertAlmostEqual(t["diam_val"], 80.0)
        self.assertEqual(t["etiqueta"], "reguladora S3")

    def test_no_le_pone_diametro_de_tuberia(self):
        """Una válvula no es un tubo: darle di_mm haría que la validación la
        tratara como tal y que el .INP la mandara a [PIPES]."""
        _n, tramos, _r = self._generar()
        self.assertIn(tramos.features[0]["di_mm"], (None, "", 0, 0.0))

    def test_sin_tipo_no_dibuja_nada(self):
        nodos, tramos, res = self._generar(self._cfg(tipo_valvula=None))
        self.assertEqual(res.tramos_creados, 0)
        self.assertEqual(tramos.features, [])
        self.assertIn("tipo de válvula", " ".join(res.mensajes))

    def test_un_solo_clic_no_basta(self):
        _n, tramos, res = self._generar(coords=[(0.0, 0.0)])
        self.assertEqual(res.tramos_creados, 0)
        self.assertIn("dos clics", " ".join(res.mensajes))

    def test_se_engancha_a_los_nodos_que_ya_estan(self):
        """Dibujarla sobre una tubería existente no debe duplicar sus nodos."""
        from agroft_hidraulica.gui.generadores import generar_tuberia, ConfigTuberia

        nodos, tramos = _capas()
        generar_tuberia(nodos, tramos, [(0.0, 0.0), (3.0, 0.0)], ConfigTuberia())
        antes = len(nodos.features)
        from agroft_hidraulica.gui.generadores import generar_valvula

        res = generar_valvula(nodos, tramos, [(0.0, 0.0), (3.0, 0.0)], self._cfg())
        self.assertEqual(res.tramos_creados, 1, res.mensajes)
        self.assertEqual(len(nodos.features), antes, "duplicó los nodos")

    def test_los_dos_clics_en_el_mismo_sitio_no_valen(self):
        _n, tramos, res = self._generar(coords=[(0.0, 0.0), (0.001, 0.0)])
        self.assertEqual(res.tramos_creados, 0)
        self.assertIn("mismo nodo", " ".join(res.mensajes))


class TestGenerarBomba(unittest.TestCase):
    def _cfg(self, curva=None, **kw):
        return ConfigBomba(
            curva=curva if curva is not None else CurvaBomba.de_un_punto(0.005, 40.0, "B1"),
            nombre="B1",
            **kw,
        )

    def test_crea_el_tramo_entre_succion_e_impulsion(self):
        nodos, tramos = _capas()
        res = generar_bomba(nodos, tramos, [(0.0, 0.0), (3.0, 0.0)], self._cfg())
        self.assertEqual(res.tramos_creados, 1)
        self.assertEqual(len(nodos.features), 2)
        t = tramos.features[0]
        self.assertEqual(t["tipo"], "bomba")
        self.assertEqual(t["nodo_ini"], nodos.features[0]["id"])
        self.assertEqual(t["nodo_fin"], nodos.features[1]["id"])

    def test_la_curva_queda_escrita_y_se_puede_releer(self):
        nodos, tramos = _capas()
        curva = CurvaBomba.desde_texto("0,52; 5,45; 12,20", "B-1")
        generar_bomba(nodos, tramos, [(0.0, 0.0), (3.0, 0.0)], self._cfg(curva))
        releida = CurvaBomba.desde_texto(tramos.features[0]["curva"])
        for q_ls, h in ((0.0, 52.0), (5.0, 45.0), (12.0, 20.0)):
            self.assertAlmostEqual(releida.carga(q_ls / 1000.0), h, places=6)

    def test_el_nodo_de_succion_es_de_bombeo_con_su_nivel(self):
        nodos, tramos = _capas()
        generar_bomba(
            nodos, tramos, [(0.0, 0.0), (3.0, 0.0)], self._cfg(profundidad_nivel=12.0)
        )
        succion = nodos.features[0]
        self.assertEqual(succion["tipo"], "bombeo")
        self.assertAlmostEqual(float(succion["carga_fija"]), -12.0, places=3)

    def test_engancha_a_un_nodo_que_ya_existe(self):
        nodos, tramos = _capas()
        generar_bomba(nodos, tramos, [(0.0, 0.0), (3.0, 0.0)], self._cfg())
        generar_bomba(nodos, tramos, [(3.0, 0.0), (9.0, 0.0)], self._cfg())
        self.assertEqual(len(nodos.features), 3, "duplicó el nodo de impulsión")
        self.assertEqual(tramos.features[1]["nodo_ini"], nodos.features[1]["id"])

    def test_sin_curva_no_dibuja_nada(self):
        nodos, tramos = _capas()
        res = generar_bomba(nodos, tramos, [(0.0, 0.0), (3.0, 0.0)], self._cfg(CurvaBomba()))
        self.assertEqual(res.tramos_creados, 0)
        self.assertEqual(nodos.features, [])
        self.assertIn("curva", " ".join(res.mensajes))

    def test_una_curva_creciente_se_rechaza_antes_de_dibujar(self):
        nodos, tramos = _capas()
        mala = CurvaBomba.desde_texto("0,20; 5,45")
        res = generar_bomba(nodos, tramos, [(0.0, 0.0), (3.0, 0.0)], self._cfg(mala))
        self.assertEqual(res.tramos_creados, 0)
        self.assertIn("decreciente", " ".join(res.mensajes))

    def test_un_solo_clic_no_basta(self):
        nodos, tramos = _capas()
        res = generar_bomba(nodos, tramos, [(0.0, 0.0)], self._cfg())
        self.assertEqual(res.tramos_creados, 0)
        self.assertIn("dos clics", " ".join(res.mensajes))


class TestGeometriaDePoligonos(unittest.TestCase):
    def test_area_y_pertenencia(self):
        self.assertAlmostEqual(CUADRADO.area(), 10000.0)
        self.assertTrue(CUADRADO.contiene((50.0, 50.0)))
        self.assertFalse(CUADRADO.contiene((150.0, 50.0)))
        self.assertTrue(CUADRADO.contiene((0.0, 50.0)), "el borde cuenta como dentro")

    def test_alcance_desde_el_borde_hacia_adentro_y_hacia_afuera(self):
        self.assertAlmostEqual(
            geo.alcance_dentro((50.0, 0.0), math.pi / 2, CUADRADO, 200.0), 100.0, places=6
        )
        self.assertEqual(
            geo.alcance_dentro((50.0, 0.0), -math.pi / 2, CUADRADO, 200.0), 0.0
        )

    def test_el_hueco_detiene_el_lateral(self):
        con_hueco = geo.Poligono(
            exterior=CUADRADO.exterior,
            huecos=[[(40.0, 40.0), (60.0, 40.0), (60.0, 60.0), (40.0, 60.0)]],
        )
        self.assertAlmostEqual(
            geo.alcance_dentro((50.0, 0.0), math.pi / 2, con_hueco, 200.0), 40.0, places=6
        )

    def test_recorte_de_polilinea(self):
        self.assertEqual(
            geo.recortar_al_poligono([(10.0, 50.0), (200.0, 50.0)], CUADRADO),
            [(10.0, 50.0), (100.0, 50.0)],
        )
        self.assertEqual(geo.recortar_al_poligono([(-10.0, 50.0), (-5.0, 50.0)], CUADRADO), [])




class TestVariosLateralesPorLinea(unittest.TestCase):
    """Doble línea de goteo y más: varios laterales por línea de cultivo."""

    def _xs(self, cfg):
        nodos, tramos, res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        xs = sorted({round(x, 3) for x, _y in _puntos(_emisores(nodos))})
        return xs, res

    def test_uno_por_linea_como_siempre(self):
        xs, _res = self._xs(_cfg(sector=CUADRADO))
        self.assertEqual(xs[:3], [5.0, 15.0, 25.0])

    def test_dos_por_linea_centrados(self):
        cfg = _cfg(sector=CUADRADO)
        cfg.laterales_por_linea, cfg.entre_laterales = 2, 2.0
        xs, res = self._xs(cfg)
        self.assertEqual(xs[:4], [4.0, 6.0, 14.0, 16.0])
        self.assertEqual(len(xs), 20)
        self.assertIn("2 laterales por línea", " ".join(res.mensajes))

    def test_tres_por_linea(self):
        cfg = _cfg(sector=CUADRADO)
        cfg.laterales_por_linea, cfg.entre_laterales = 3, 1.5
        xs, _res = self._xs(cfg)
        self.assertEqual(xs[:3], [3.5, 5.0, 6.5])
        self.assertEqual(len(xs), 30)

    def test_si_se_juntan_con_la_linea_vecina_avisa(self):
        cfg = _cfg(sector=CUADRADO)
        cfg.laterales_por_linea, cfg.entre_laterales = 3, 6.0
        nodos, _t, res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        self.assertEqual(_emisores(nodos), [])
        self.assertIn("se juntarían", " ".join(res.mensajes))

    def test_cada_lateral_tiene_su_salida(self):
        cfg = _cfg(sector=CUADRADO)
        cfg.laterales_por_linea, cfg.entre_laterales = 2, 2.0
        nodos, tramos, _res = _generar(cfg, [(0.0, 0.0), (100.0, 0.0)])
        porta = [f for f in tramos.features if f["tipo"] == "portalateral"]
        self.assertEqual(len(porta), 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
