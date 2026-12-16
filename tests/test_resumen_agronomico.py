"""0.95: el diseño agronómico en bloques, en el panel, la memoria y el plano."""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import agronomia as ag      # noqa: E402
from agroft_hidraulica.core import plano                # noqa: E402
from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto  # noqa: E402


def palto():
    """El palto del panel de la foto: 4 × 6 m, microaspersor de 20 L/h que moja 4.5 m."""
    return ag.DatosAgronomicos(
        sistema=ag.Sistema.MICROASPERSION, eto=4.17, kc=0.75, cultivo="Palto var. Hass",
        marco_plantas=4.0, marco_filas=6.0, q_emisor=20.0, n_emisores=1,
        diametro_mojado=4.5, intervalo=1.0, jornada=16.0, area_total_ha=20.0,
        suelo=ag.Suelo(nombre="Franco arenoso", capacidad_campo=21.0, punto_marchitez=9.0,
                       profundidad_raices=0.4, agotamiento=0.15))


def fila(secciones, concepto, unidad=None):
    for s in secciones:
        for c, v, u in s.filas:
            if c == concepto and (unidad is None or u == unidad):
                return v
    raise AssertionError(f"no está «{concepto}»")


class Resumen(unittest.TestCase):

    def setUp(self):
        self.r = ag.calcular(palto())
        self.s = ag.resumen(self.r, subunidades=18)

    def test_bloques_en_orden(self):
        self.assertEqual([x.titulo for x in self.s],
                         ["Proyecto y cultivo", "Necesidades de agua (mes de diseño)", "Suelo",
                          "Características agronómicas", "Operación"])

    def test_cifras_del_panel_de_la_foto(self):
        """Las que no dependen del Kl ni de la eficiencia salen como en el panel."""
        self.assertEqual(fila(self.s, "Superficie por planta"), "24.00")
        self.assertEqual(fila(self.s, "Evapotranspiración del cultivo (ETc)"), "3.13")
        self.assertEqual(fila(self.s, "Área mojada por emisor"), "15.90")
        self.assertEqual(fila(self.s, "Solape entre bulbos"), "22")
        self.assertEqual(fila(self.s, "Velocidad de aplicación", "mm/h"), "0.83")
        self.assertEqual(fila(self.s, "Velocidad de aplicación", "m³/ha·h"), "8.33")
        self.assertEqual(fila(self.s, "Lámina fácilmente aprovechable"), "7.2")
        self.assertEqual(fila(self.s, "Número de subunidades"), "18")
        self.assertEqual(fila(self.s, "Tipo de suelo"), "Franco arenoso")
        self.assertEqual(fila(self.s, "Cultivo"), "Palto var. Hass")

    def test_tiempo_total_por_dia(self):
        esperado = f"{self.r.tiempo_riego * self.r.turnos:,.2f}"
        self.assertEqual(fila(self.s, "Tiempo total de riego por día"), esperado)

    def test_emisor_del_catalogo_y_lateral(self):
        e = catalogo_emisores_por_defecto().buscar("Microaspersor 50 L/h")
        s = ag.resumen(self.r, emisor=e, lateral="PE riego 16 mm")
        self.assertEqual(s[-1].titulo, "Emisor seleccionado")
        self.assertEqual(fila(s, "Emisor"), "Microaspersor 50 L/h")
        self.assertEqual(fila(s, "Exponente del emisor (x)"), "0.5")
        self.assertEqual(fila(s, "Lateral de riego"), "PE riego 16 mm")

    def test_sin_suelo_no_hay_bloque(self):
        d = palto()
        d.suelo = ag.Suelo()
        self.assertNotIn("Suelo", [x.titulo for x in ag.resumen(ag.calcular(d))])

    def test_compacto_es_mas_corto(self):
        largo = sum(len(x.filas) for x in self.s)
        corto = sum(len(x.filas) for x in ag.resumen(self.r, subunidades=18, compacto=True))
        self.assertLess(corto, largo)

    def test_aspersion(self):
        d = ag.DatosAgronomicos(sistema=ag.Sistema.ASPERSION, q_aspersor=1500.0)
        s = ag.resumen(ag.calcular(d))
        self.assertEqual(fila(s, "Caudal del aspersor"), "1500")
        self.assertEqual(fila(s, "Velocidad de aplicación", "mm/h"),
                         f"{ag.calcular(d).pluviometria:,.2f}")

    def test_sin_resultado(self):
        self.assertEqual(ag.resumen(None), [])
        self.assertEqual(ag.resumen(ag.calcular(ag.DatosAgronomicos(eto=0))), [])

    def test_solape(self):
        self.assertAlmostEqual(ag.solape_bulbos(4.5, 4.0), 100 * (2 - 4 / 2.25))
        self.assertEqual(ag.solape_bulbos(1.0, 3.0), 0.0)

    def test_html(self):
        h = ag.resumen_html(self.s, letra_pt=6.0, bordes=True)
        self.assertIn("Proyecto y cultivo", h)
        self.assertIn("font-size:6pt", h)
        self.assertEqual(h.count("<tr>"), sum(1 + len(x.filas) for x in self.s))


class Plano(unittest.TestCase):

    def test_la_columna_achica_el_mapa(self):
        sin = plano.disposicion("A3", True)
        con = plano.disposicion("A3", True, con_agronomia=True)
        self.assertNotIn("agronomia", sin)
        caja = con["agronomia"]
        self.assertLess(con["mapa"].ancho, sin["mapa"].ancho)
        # entre el mapa y la columna de la leyenda, a la altura del mapa
        self.assertGreater(caja.x, con["mapa"].x + con["mapa"].ancho)
        self.assertLess(caja.x + caja.ancho, con["leyenda"].x)
        self.assertAlmostEqual(caja.y + caja.alto, con["mapa"].y + con["mapa"].alto)
        self.assertEqual(con["perfil"].ancho, con["mapa"].ancho)

    def test_papel_automatico_lo_tiene_en_cuenta(self):
        sin = plano.elegir_papel(800, 600, 0, True)
        con = plano.elegir_papel(800, 600, 0, True, con_agronomia=True)
        self.assertGreaterEqual(plano.ORDEN_PAPELES.index(con[0]) * 10**6 + con[1],
                                plano.ORDEN_PAPELES.index(sin[0]) * 10**6 + sin[1])

    def test_papel_automatico_sube_si_el_cuadro_no_cabe(self):
        s = ag.resumen(ag.calcular(palto()), subunidades=18, compacto=True)
        filas = plano.filas_cuadro(s)
        # con perfil, en A4 la columna se queda en 131 mm
        self.assertFalse(plano.cabe_cuadro(filas, plano.disposicion("A4", True, True)
                                           ["agronomia"].alto))
        papel, _e = plano.elegir_papel(100, 100, 0, True, con_agronomia=True,
                                       filas_agronomia=filas)
        self.assertEqual(papel, "A3")
        self.assertEqual(plano.elegir_papel(100, 100, 0, True, con_agronomia=True)[0], "A4")

    def test_letra_que_cabe(self):
        self.assertEqual(plano.letra_para(10, 200), 7.5)
        self.assertEqual(plano.letra_para(200, 100), 5.0)
        pt = plano.letra_para(50, 200)
        self.assertLess(5.0, pt)
        self.assertLessEqual(50 * (pt * 0.52 + 0.6), 200 + 1e-6)

    def test_la_letra_no_parte_los_conceptos(self):
        s = ag.resumen(ag.calcular(palto()), compacto=True)
        caja = plano.disposicion("A3", False, True)["agronomia"]
        h = plano.cuadro_agronomia_html(s, caja)
        import re
        pt = float(re.search(r"font-size:([0-9.]+)pt;'?", h.split("<table")[1]).group(1))
        self.assertLessEqual(pt, plano.letra_por_ancho(s, caja.ancho) + 0.05)
        self.assertGreaterEqual(pt, 5.0)

    def test_cuadro(self):
        s = ag.resumen(ag.calcular(palto()), compacto=True)
        h = plano.cuadro_agronomia_html(s, plano.disposicion("A3", True, True)["agronomia"])
        self.assertIn("Cuadro de diseño agronómico", h)
        self.assertIn("Palto var. Hass", h)


try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    cv = None


@unittest.skipIf(cv is None or cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class VentanaDelPlano(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, _p, _i = cv._preparar_entorno()
        from agroft_hidraulica.gui.dialogo_plano import DialogoPlano

        cls.Dialogo = DialogoPlano

    def test_sin_diseno_la_casilla_no_se_puede_marcar(self):
        d = self.Dialogo(None, hay_agronomia=False)
        self.assertFalse(d.chk_agronomia.isEnabled())
        self.assertFalse(d.opciones()["agronomia"])

    def test_con_diseno_va_marcada(self):
        d = self.Dialogo(None, hay_agronomia=True)
        self.assertTrue(d.opciones()["agronomia"])
        d.chk_agronomia.setChecked(False)
        self.assertFalse(d.opciones()["agronomia"])


if __name__ == "__main__":
    unittest.main()
