"""La ficha técnica de la bomba: unidades, rendimiento, BEP, NPSH y catálogo.

Todo lo que se prueba aquí es núcleo puro —no hace falta QGIS— salvo el
almacén, que se prueba contra una carpeta temporal.

    python3 tests/test_ficha_bomba.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import npsh as np_mod                # noqa: E402
from agroft_hidraulica.core import unidades as uni               # noqa: E402
from agroft_hidraulica.core.bomba import (                       # noqa: E402
    CatalogoBombas,
    CurvaBomba,
)


def curva_de_ficha() -> CurvaBomba:
    """Una ficha verosímil: 5 puntos con rendimiento y NPSHr."""
    return CurvaBomba(
        nombre="Ejemplo 4/12",
        puntos=[(0.0, 52.0), (0.003, 49.0), (0.006, 43.0), (0.009, 33.0), (0.012, 18.0)],
        rendimientos=[(0.003, 0.48), (0.006, 0.71), (0.009, 0.66), (0.012, 0.50)],
        npshr=[(0.003, 1.2), (0.006, 1.8), (0.009, 2.9), (0.012, 4.6)],
    )


# ---------------------------------------------------------------------------


class TestUnidades(unittest.TestCase):
    def test_el_caudal_pasa_a_metros_cubicos_por_segundo(self):
        self.assertAlmostEqual(uni.a_si(36.0, "m³/h", uni.CAUDAL), 0.01, places=9)
        self.assertAlmostEqual(uni.a_si(10.0, "L/s", uni.CAUDAL), 0.01, places=9)

    def test_ida_y_vuelta_no_pierde_nada(self):
        for unidad in uni.nombres(uni.CAUDAL):
            valor = uni.desde_si(0.0125, unidad, uni.CAUDAL)
            self.assertAlmostEqual(uni.a_si(valor, unidad, uni.CAUDAL), 0.0125, places=12)

    def test_un_bar_son_diez_metros_y_pico(self):
        self.assertAlmostEqual(uni.a_si(1.0, "bar", uni.ALTURA), 10.194, places=2)

    def test_la_presion_usa_la_misma_gravedad_que_el_resto_del_plugin(self):
        """Si no, un bar valdría distinto aquí y en el cálculo hidráulico."""
        from agroft_hidraulica.core import hidraulica

        esperado = 1.0e5 / (1000.0 * getattr(hidraulica, "G", 9.81))
        self.assertAlmostEqual(uni.a_si(1.0, "bar", uni.ALTURA), esperado, places=9)

    def test_un_galon_por_minuto(self):
        self.assertAlmostEqual(
            uni.convertir(100.0, "gpm (US)", "m³/h", uni.CAUDAL), 22.7125, places=3
        )

    def test_lee_la_coma_decimal(self):
        self.assertAlmostEqual(uni.leer_numero("12,5"), 12.5)
        self.assertAlmostEqual(uni.leer_numero("12.5"), 12.5)
        self.assertAlmostEqual(uni.leer_numero(" 1 234,56 "), 1234.56)
        self.assertAlmostEqual(uni.leer_numero("1,234.56"), 1234.56)

    def test_rechaza_lo_que_no_es_numero(self):
        for texto in ("", "  ", "abc", "1,2,3,4x"):
            with self.assertRaises(ValueError):
                uni.leer_numero(texto)


class TestRendimientoYBep(unittest.TestCase):
    def test_interpola_el_rendimiento(self):
        c = curva_de_ficha()
        self.assertAlmostEqual(c.rendimiento(0.0045), (0.48 + 0.71) / 2, places=6)

    def test_fuera_del_rango_devuelve_el_extremo(self):
        """Extrapolar el rendimiento de una ficha sería inventarlo."""
        c = curva_de_ficha()
        self.assertAlmostEqual(c.rendimiento(0.0), 0.48)
        self.assertAlmostEqual(c.rendimiento(1.0), 0.50)

    def test_sin_datos_el_rendimiento_es_cero(self):
        self.assertEqual(CurvaBomba(puntos=[(0.0, 30.0), (0.01, 10.0)]).rendimiento(0.005), 0.0)

    def test_el_bep_no_es_solo_el_punto_mas_alto(self):
        """El máximo real cae entre dos puntos tabulados."""
        c = curva_de_ficha()
        q, e = c.bep()
        self.assertGreater(e, 0.71, "no se afinó con la parábola")
        self.assertTrue(0.006 < q < 0.009, q)

    def test_el_bep_de_una_ficha_simetrica_cae_en_el_punto_central(self):
        c = CurvaBomba(
            puntos=[(0.0, 30.0), (0.01, 10.0)],
            rendimientos=[(0.004, 0.60), (0.006, 0.70), (0.008, 0.60)],
        )
        q, e = c.bep()
        self.assertAlmostEqual(q, 0.006, places=6)
        self.assertAlmostEqual(e, 0.70, places=6)

    def test_la_ventana_es_el_70_120_del_caudal_del_bep(self):
        c = curva_de_ficha()
        q_bep, _ = c.bep()
        lo, hi = c.ventana_bep()
        self.assertAlmostEqual(lo, 0.70 * q_bep, places=9)
        self.assertAlmostEqual(hi, 1.20 * q_bep, places=9)

    def test_sin_rendimiento_no_hay_bep_ni_ventana(self):
        c = CurvaBomba(puntos=[(0.0, 30.0), (0.01, 10.0)])
        self.assertIsNone(c.bep())
        self.assertIsNone(c.ventana_bep())

    def test_con_variador_el_bep_se_desplaza_con_la_velocidad(self):
        """Puntos homólogos: el rendimiento se conserva y el caudal escala con n."""
        c = curva_de_ficha()
        q1, e1 = c.bep(1.0)
        q2, e2 = c.bep(0.8)
        self.assertAlmostEqual(q2, 0.8 * q1, places=9)
        self.assertAlmostEqual(e2, e1, places=9)


class TestNpshRequerido(unittest.TestCase):
    def test_interpola(self):
        c = curva_de_ficha()
        self.assertAlmostEqual(c.npsh_requerido(0.0075), (1.8 + 2.9) / 2, places=6)

    def test_escala_con_el_cuadrado_de_la_velocidad(self):
        c = curva_de_ficha()
        base = c.npsh_requerido(0.006, 1.0)
        self.assertAlmostEqual(c.npsh_requerido(0.006 * 0.8, 0.8), 0.64 * base, places=9)

    def test_sin_datos_devuelve_cero(self):
        self.assertEqual(CurvaBomba(puntos=[(0.0, 30.0)]).npsh_requerido(0.005), 0.0)


class TestNpshDisponible(unittest.TestCase):
    def test_al_nivel_del_mar_son_10_33_metros(self):
        self.assertAlmostEqual(np_mod.presion_atmosferica_mca(0.0), 10.33, places=2)

    def test_la_atmosfera_baja_con_la_altitud(self):
        for z, esperado in ((1000, 9.16), (2400, 7.71), (3400, 6.79)):
            self.assertAlmostEqual(np_mod.presion_atmosferica_mca(z), esperado, places=2)

    def test_la_presion_de_vapor_a_20_grados(self):
        self.assertAlmostEqual(np_mod.presion_vapor_kpa(20.0), 2.338, places=2)
        self.assertAlmostEqual(np_mod.presion_vapor_mca(20.0), 0.238, places=2)

    def test_el_balance_resta_aspiracion_y_perdidas(self):
        d = np_mod.npsh_disponible(
            altura_succion_m=3.0, perdida_succion_m=0.5, altitud_m=0.0, temperatura_c=20.0
        )
        self.assertAlmostEqual(d, 10.329 - 0.238 - 3.0 - 0.5, places=2)

    def test_la_bomba_ahogada_suma_en_vez_de_restar(self):
        arriba = np_mod.npsh_disponible(altura_succion_m=2.0)
        ahogada = np_mod.npsh_disponible(altura_succion_m=-2.0)
        self.assertAlmostEqual(ahogada - arriba, 4.0, places=6)

    def test_avisa_cuando_cavita(self):
        res = np_mod.comprobar(5.0, altura_succion_m=6.0, altitud_m=0.0)
        self.assertEqual(res.veredicto, "cavita")
        self.assertIn("CAVITA", res.mensajes[0])

    def test_avisa_cuando_el_margen_es_justo(self):
        res = np_mod.comprobar(3.0, altura_succion_m=6.6, altitud_m=0.0)
        self.assertEqual(res.veredicto, "justo", res.npsh_disponible)

    def test_sin_npshr_no_inventa_un_veredicto(self):
        res = np_mod.comprobar(0.0, altura_succion_m=3.0)
        self.assertEqual(res.veredicto, "sin_dato")
        self.assertFalse(res.hay_dato)

    def test_la_altitud_de_verdad_cambia_el_resultado(self):
        """La misma bomba y la misma succión: al nivel del mar pasa, en la sierra no."""
        bajo = np_mod.comprobar(3.0, altura_succion_m=5.0, altitud_m=0.0)
        alto = np_mod.comprobar(3.0, altura_succion_m=5.0, altitud_m=3400.0)
        self.assertEqual(bajo.veredicto, "ok")
        self.assertEqual(alto.veredicto, "cavita")

    def test_el_agua_caliente_descuenta_mas(self):
        fria = np_mod.npsh_disponible(temperatura_c=10.0)
        caliente = np_mod.npsh_disponible(temperatura_c=40.0)
        self.assertGreater(fria - caliente, 0.5)

    def test_la_altura_maxima_de_aspiracion_es_coherente(self):
        z = np_mod.altura_maxima_de_aspiracion(3.5, 0.8, 200.0, 30.0, margen_m=0.0)
        res = np_mod.comprobar(3.5, altura_succion_m=z, perdida_succion_m=0.8,
                               altitud_m=200.0, temperatura_c=30.0)
        self.assertAlmostEqual(res.margen, 0.0, places=6)

    def test_el_desglose_explica_cada_termino(self):
        res = np_mod.comprobar(2.0, altura_succion_m=3.0, perdida_succion_m=0.4)
        self.assertEqual(len(res.desglose()), 5)
        self.assertIn("atmosférica", res.desglose()[0])


class TestSerializacion(unittest.TestCase):
    def test_ida_y_vuelta_conserva_las_tres_series(self):
        c = curva_de_ficha()
        vuelta = CurvaBomba.from_dict(c.to_dict())
        self.assertEqual(vuelta.nombre, c.nombre)
        self.assertEqual(len(vuelta.puntos), len(c.puntos))
        self.assertEqual(len(vuelta.rendimientos), len(c.rendimientos))
        self.assertEqual(len(vuelta.npshr), len(c.npshr))
        self.assertAlmostEqual(vuelta.rendimiento(0.006), 0.71, places=6)
        self.assertAlmostEqual(vuelta.npsh_requerido(0.009), 2.9, places=6)

    def test_lee_las_curvas_guardadas_por_versiones_anteriores(self):
        """La 0.6 solo guardaba puntos_ls_m: no puede romperse al abrirlas."""
        viejo = {"nombre": "vieja", "puntos_ls_m": [[0, 40], [5, 30], [10, 12]]}
        c = CurvaBomba.from_dict(viejo)
        self.assertEqual(len(c.puntos), 3)
        self.assertEqual(c.rendimientos, [])
        self.assertIsNone(c.bep())

    def test_el_catalogo_va_y_vuelve_por_json(self):
        cat = CatalogoBombas(bombas=[curva_de_ficha()])
        vuelta = CatalogoBombas.from_json(cat.to_json())
        self.assertEqual(len(vuelta.bombas), 1)
        self.assertAlmostEqual(vuelta.bombas[0].bep()[1], curva_de_ficha().bep()[1], places=9)


class TestAlmacen(unittest.TestCase):
    """El catálogo que sobrevive entre proyectos."""

    def setUp(self):
        from agroft_hidraulica.gis import almacen

        self.almacen = almacen
        self.temporal = tempfile.mkdtemp()
        self._original = almacen.carpeta_datos
        almacen.carpeta_datos = lambda: self.temporal

    def tearDown(self):
        self.almacen.carpeta_datos = self._original

    def test_guarda_y_vuelve_a_leer(self):
        cat = CatalogoBombas()
        ok, _ = self.almacen.anadir_bomba(cat, curva_de_ficha())
        self.assertTrue(ok)
        leido, avisos = self.almacen.cargar_bombas()
        self.assertEqual(avisos, [])
        self.assertEqual(len(leido.bombas), 1)
        self.assertEqual(leido.bombas[0].nombre, "Ejemplo 4/12")

    def test_guardar_dos_veces_la_misma_no_la_duplica(self):
        cat = CatalogoBombas()
        self.almacen.anadir_bomba(cat, curva_de_ficha())
        otra = curva_de_ficha()
        otra.puntos = [(0.0, 60.0), (0.01, 20.0)]
        ok, mensaje = self.almacen.anadir_bomba(cat, otra)
        self.assertTrue(ok)
        self.assertIn("actualizada", mensaje)
        leido, _ = self.almacen.cargar_bombas()
        self.assertEqual(len(leido.bombas), 1)
        self.assertAlmostEqual(leido.bombas[0].h0(), 60.0, places=6)

    def test_se_niega_a_guardar_una_bomba_sin_nombre(self):
        c = curva_de_ficha()
        c.nombre = "   "
        ok, mensaje = self.almacen.anadir_bomba(CatalogoBombas(), c)
        self.assertFalse(ok)
        self.assertIn("nombre", mensaje)

    # --- las que trae el plugin ---------------------------------------

    def test_las_de_fabrica_no_se_escriben_en_el_archivo_del_usuario(self):
        """Copiarlas congelaría la transcripción en el perfil de cada uno.

        Si se guardaran, una corrección de un número del catálogo no llegaría
        nunca a quien ya lo tuviera guardado: el archivo del usuario ganaría
        siempre. Por eso se añaden desde el código en cada arranque.
        """
        cat = self.almacen.con_las_de_fabrica(CatalogoBombas())
        self.assertEqual(len(cat.bombas), 470)     # 63 Pedrollo, 406 Hidrostal y la motobomba
        self.almacen.anadir_bomba(cat, curva_de_ficha())
        leido, _avisos = self.almacen.cargar_bombas()
        self.assertEqual(
            [b.nombre for b in leido.bombas], ["Ejemplo 4/12"],
            "se coló una bomba de fábrica en el archivo del usuario",
        )

    def test_no_deja_guardar_una_de_fabrica_tal_cual(self):
        cat = self.almacen.con_las_de_fabrica(CatalogoBombas())
        pedrollo = cat.buscar("F 32/160C")
        ok, mensaje = self.almacen.anadir_bomba(cat, pedrollo)
        self.assertFalse(ok)
        self.assertIn("ya viene con el plugin", mensaje)

    def test_no_deja_pisar_el_nombre_de_una_de_fabrica(self):
        cat = self.almacen.con_las_de_fabrica(CatalogoBombas())
        mia = curva_de_ficha()
        mia.nombre = "F 32/160C"
        ok, mensaje = self.almacen.anadir_bomba(cat, mia)
        self.assertFalse(ok)
        self.assertIn("otro", mensaje)

    def test_no_deja_borrar_una_de_fabrica(self):
        cat = self.almacen.con_las_de_fabrica(CatalogoBombas())
        ok, mensaje = self.almacen.quitar_bomba(cat, "F 50/200A")
        self.assertFalse(ok)
        self.assertIn("viene con el plugin", mensaje)

    def test_la_del_usuario_manda_sobre_la_de_fabrica_del_mismo_nombre(self):
        """Quien teclee su propia F 32/160C, de otra frecuencia, gana."""
        mia = curva_de_ficha()
        mia.nombre = "F 32/160C"
        cat = self.almacen.con_las_de_fabrica(CatalogoBombas(bombas=[mia]))
        elegida = cat.buscar("F 32/160C")
        self.assertFalse(elegida.de_fabrica)
        self.assertAlmostEqual(elegida.h0(), 52.0, places=6)
        self.assertEqual(len(cat.bombas), len(self.almacen.catalogos_de_fabrica()),
                         "se duplicó el nombre")

    def test_un_archivo_corrupto_no_impide_seguir(self):
        with open(os.path.join(self.temporal, "bombas.json"), "w", encoding="utf-8") as fh:
            fh.write("{esto no es json")
        catalogo, avisos = self.almacen.cargar_bombas()
        self.assertEqual(catalogo.bombas, [])
        self.assertTrue(avisos)

    def test_quitar_una_bomba(self):
        cat = CatalogoBombas()
        self.almacen.anadir_bomba(cat, curva_de_ficha())
        ok, _ = self.almacen.quitar_bomba(cat, "Ejemplo 4/12")
        self.assertTrue(ok)
        leido, _ = self.almacen.cargar_bombas()
        self.assertEqual(leido.bombas, [])


class TestPegado(unittest.TestCase):
    """Lo que llega del portapapeles al pegar una ficha."""

    def setUp(self):
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        from dobles_qgis import instalar, instalar_pyqt

        instalar()
        instalar_pyqt()
        from agroft_hidraulica.gui import dialogo_bomba

        self.leer = dialogo_bomba.leer_tabla_pegada

    def test_tabuladores_de_excel(self):
        filas = self.leer("0\t52\t\t\n5\t45\t68\t1.8\n")
        self.assertEqual(filas[0][:2], ["0", "52"])
        self.assertEqual(filas[1], ["5", "45", "68", "1.8"])

    def test_espacios_de_un_pdf(self):
        filas = self.leer("0   52\n5   45   68   1.8")
        self.assertEqual(filas[1], ["5", "45", "68", "1.8"])

    def test_punto_y_coma_de_un_csv(self):
        self.assertEqual(self.leer("5;45;68;1,8")[0], ["5", "45", "68", "1,8"])

    def test_las_lineas_vacias_se_ignoran(self):
        self.assertEqual(len(self.leer("0 52\n\n\n5 45\n")), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
