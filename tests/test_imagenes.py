# -*- coding: utf-8 -*-
"""Pruebas de imagen del perfil y de los diagramas (0.127.0).

Hasta aquí las pruebas de estas ventanas solo miraban que pintar no fallara.
Un sombreado desalineado o una leyenda que desaparece pasaban sin aviso. Aquí
cada escena de `escenas_imagen` se dibuja de verdad y se le piden propiedades:
que no salga en blanco, que lleve los colores de lo que representa, que las
variantes se distingan entre sí y que dos pasadas den exactamente lo mismo, que
es lo que permite comparar el dibujo antes y después de tocar el código.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.tests import escenas_imagen as ei            # noqa: E402


class Base(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = ei.preparar()
        if cls.app is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        if type(cls.app).__name__ == "QgsApplication":
            raise unittest.SkipTest("Pruebas de imagen: solo fuera de QGIS (pantalla falsa).")
        cls.escenas = ei.escenas()
        cls._hechas = {}

    @classmethod
    def img(cls, nombre):
        if nombre not in cls._hechas:
            cls._hechas[nombre] = cls.escenas[nombre]()
        return cls._hechas[nombre]


class TestTodasLasEscenas(Base):

    def test_hay_escenas_de_las_tres_ventanas(self):
        nombres = list(self.escenas)
        for familia in ("perfil", "lateral", "subunidad", "matriz"):
            self.assertTrue(any(n.startswith(familia) for n in nombres), familia)
        self.assertGreaterEqual(len(nombres), 30)

    def test_ninguna_sale_en_blanco_ni_tapada(self):
        for nombre in self.escenas:
            with self.subTest(escena=nombre):
                img = self.img(nombre)
                self.assertGreater(img.width(), 500)
                t = ei.tinta(img, 3)
                if nombre == "matriz_vacia":       # solo el título y «Sin datos.»
                    self.assertGreater(ei.tinta(img, 1), 0.0005)
                    self.assertLess(t, 0.05)
                    continue
                self.assertGreater(t, 0.01, "casi en blanco")
                self.assertLess(t, 0.95, "todo tapado")
                self.assertGreater(ei.colores(img, 3), 8)

    def test_dos_pasadas_dan_lo_mismo(self):
        """Sin esto no se podría comparar el dibujo antes y después de un cambio."""
        for nombre in self.escenas:
            with self.subTest(escena=nombre):
                self.assertEqual(ei.diferencia(self.img(nombre), self.escenas[nombre]()), 0)

    def test_comparar_avisa_de_un_pixel(self):
        from qgis.PyQt.QtGui import QColor
        a = self.img("perfil")
        b = a.copy()
        self.assertEqual(ei.diferencia(a, b), 0)
        b.setPixelColor(40, 40, QColor(1, 2, 3))
        self.assertEqual(ei.diferencia(a, b), 1)
        self.assertEqual(ei.diferencia(a, a.copy(0, 0, 10, 10)), -1)


class TestPerfil(Base):

    def test_el_mde_cambia_el_dibujo(self):
        self.assertGreater(ei.diferencia(self.img("perfil"), self.img("perfil_sin_mde")), 500)

    def test_la_proteccion_cambia_la_envolvente(self):
        self.assertGreater(ei.diferencia(self.img("perfil"), self.img("perfil_calderin")), 200)

    def test_la_purga_va_en_su_color(self):
        img = self.img("perfil_accesorios")
        naranja = ei.cuantos_de(img, (0xb4, 0x48, 0x0f), 30)
        self.assertGreater(naranja, 20)
        self.assertLess(ei.cuantos_de(self.img("perfil"), (0xb4, 0x48, 0x0f), 30), 5)

    def test_la_valvula_de_alivio_se_dibuja_y_se_nombra_en_la_leyenda(self):
        from agroft_hidraulica.gui import perfil as gp
        rojo = (gp.ALIVIO.red(), gp.ALIVIO.green(), gp.ALIVIO.blue())
        con, sin = self.img("perfil_alivio"), self.img("perfil_accesorios")
        self.assertGreater(ei.cuantos_de(con, rojo, 20) - ei.cuantos_de(sin, rojo, 20), 40)
        self.assertGreater(ei.diferencia(con, sin), 150)

    @staticmethod
    def _huecos(img) -> int:
        """Píxeles en blanco entre la piezométrica y el terreno, en la parte
        del perfil donde el MDE baja de la recta entre nodos."""
        from qgis.PyQt.QtGui import QColor
        from agroft_hidraulica.gui import perfil as gp

        def cerca(c, ref, tol=28):
            return (abs(c.red() - ref.red()) <= tol and abs(c.green() - ref.green()) <= tol
                    and abs(c.blue() - ref.blue()) <= tol)

        huecos = columnas = 0
        for x in range(int(img.width() * 0.62), int(img.width() * 0.80), 7):
            columna = [QColor(img.pixel(x, y)) for y in range(img.height())]
            azul = [y for y, c in enumerate(columna) if cerca(c, gp.PIEZO)]
            suelo = [y for y, c in enumerate(columna) if cerca(c, gp.TERRENO)]
            if not azul or not suelo or min(azul) >= max(suelo):
                continue
            columnas += 1
            huecos += sum(1 for y in range(min(azul), max(suelo))
                          if columna[y] in (gp.FONDO, gp.REJILLA))
        assert columnas >= 10, "no se encontraron la piezométrica y el terreno"
        return huecos

    def test_la_franja_de_presion_asienta_en_el_terreno(self):
        """Entre la piezométrica y el terreno no queda una banda sin pintar: el
        fallo de la 0.119.0, cuando el sombreado iba por la recta entre nodos y
        no por el terreno del MDE."""
        self.assertEqual(self._huecos(self.img("perfil_accesorios")), 0)

    def test_y_la_prueba_lo_veria_si_volviera(self):
        """La misma medida, con el sombreado puesto adrede como estaba mal."""
        from agroft_hidraulica.gui import perfil as gp
        bueno = gp.LienzoPerfil._suelo

        def por_los_nodos(lienzo, s0, s1):
            terreno, lienzo.perfil.terreno = lienzo.perfil.terreno, []
            try:
                return bueno(lienzo, s0, s1)
            finally:
                lienzo.perfil.terreno = terreno

        gp.LienzoPerfil._suelo = por_los_nodos
        try:
            malo = ei.perfil(juntas=True)
        finally:
            gp.LienzoPerfil._suelo = bueno
        self.assertGreater(self._huecos(malo), 20)


class TestSubunidad(Base):

    def test_cada_tema_se_distingue(self):
        temas = [n for n in self.escenas if n.startswith("subunidad_")
                 and "laterales" not in n]
        self.assertGreaterEqual(len(temas), 4)
        for i, a in enumerate(temas):
            for b in temas[i + 1:]:
                with self.subTest(a=a, b=b):
                    self.assertGreater(ei.diferencia(self.img(a), self.img(b)), 300)

    def test_mas_laterales_mas_dibujo(self):
        pocos = self.img("subunidad_presentacion_3_laterales")
        muchos = self.img("subunidad_presentacion_14_laterales")
        self.assertGreater(ei.diferencia(pocos, muchos), 1000)

    def test_lateral_y_portalateral_llenan_sus_dos_mitades(self):
        img = self.img("lateral_portalateral")
        mitad = img.height() // 2
        arriba = ei.tinta(img.copy(0, 0, img.width(), mitad), 3)
        abajo = ei.tinta(img.copy(0, mitad, img.width(), mitad), 3)
        self.assertGreater(arriba, 0.01)
        self.assertGreater(abajo, 0.01)


class TestMatriz(Base):

    def test_lleva_la_bomba_las_cargas_y_la_matriz(self):
        from agroft_hidraulica.gui import diagrama_matriz as gmz
        for nombre in ("matriz_plano", "matriz_3d"):
            with self.subTest(escena=nombre):
                img = self.img(nombre)
                for color, minimo in ((gmz.ROJO, 300), (gmz.AZUL_MATRIZ, 300),
                                      (gmz.MORADO, 100)):
                    rgb = (color.red(), color.green(), color.blue())
                    self.assertGreater(ei.cuantos_de(img, rgb, 14, 1), minimo, rgb)

    def test_el_plano_y_el_3d_no_son_lo_mismo(self):
        self.assertGreater(ei.diferencia(self.img("matriz_plano"), self.img("matriz_3d")), 1000)

    def test_el_color_por_cota_se_nota(self):
        self.assertGreater(
            ei.diferencia(self.img("matriz_3d"), self.img("matriz_3d_terreno")), 500)

    def test_las_tres_subunidades_del_turno_tienen_su_valvula(self):
        from agroft_hidraulica.gui import diagrama_matriz as gmz
        v = gmz.VALVULA
        img = self.img("matriz_3d")
        self.assertGreater(ei.cuantos_de(img, (v.red(), v.green(), v.blue()), 14, 1), 60)


if __name__ == "__main__":
    unittest.main()
