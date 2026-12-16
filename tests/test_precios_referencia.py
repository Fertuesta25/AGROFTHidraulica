"""Precios referenciales de PVC: los publicados, el resto por peso."""

import unittest

from agroft_hidraulica.core import precios_referencia as ref
from agroft_hidraulica.core.catalogo import catalogo_por_defecto


class PreciosReferencia(unittest.TestCase):
    def setUp(self):
        self.cat = catalogo_por_defecto()

    def _tubo(self, de, clase, material="PVC"):
        return next(t for t in self.cat.tuberias
                    if t.material == material and t.de_mm == de and t.clase == clase)

    def test_soles_por_kilo_en_su_rango(self):
        self.assertTrue(8.8 < ref.soles_por_kilo() < 9.5)

    def test_el_publicado_se_respeta(self):
        self.assertAlmostEqual(ref.precio(self._tubo(110.0, "C-10")), round(150.70 / 6, 2))
        self.assertTrue(ref.es_cotizado(self._tubo(110.0, "C-10")))
        self.assertFalse(ref.es_cotizado(self._tubo(110.0, "C-5")))

    def test_el_estimado_sale_del_peso(self):
        p = ref.precio(self._tubo(250.0, "C-5"))
        self.assertAlmostEqual(p, 44.273 / 6 * ref.soles_por_kilo(), delta=0.01)

    def test_sube_con_la_clase_y_con_el_diametro(self):
        pvc = [t for t in self.cat.tuberias if t.material == "PVC"]
        for de in {t.de_mm for t in pvc}:
            fila = sorted((t for t in pvc if t.de_mm == de), key=lambda t: -t.di_mm)
            precios = [ref.precio(t) for t in fila]
            self.assertEqual(precios, sorted(precios), de)
        for clase in ref.CLASES:
            col = sorted((t for t in pvc if t.clase == clase), key=lambda t: t.de_mm)
            precios = [ref.precio(t) for t in col]
            self.assertEqual(precios, sorted(precios), clase)

    def test_fuera_de_la_tabla_usa_la_geometria(self):
        t = self._tubo(63.0, "C-10")
        de_tabla = ref.peso_por_metro(63.0, t.di_mm, "C-10")
        de_geometria = ref.peso_por_metro(63.0, t.di_mm, None)
        self.assertAlmostEqual(de_geometria / de_tabla, 1.0, delta=0.06)
        chico = next(t for t in self.cat.tuberias if t.material == "PVC" and t.de_mm < 63)
        self.assertGreater(ref.precio(chico), 0)

    def test_solo_pvc(self):
        otro = next(t for t in self.cat.tuberias if t.material != "PVC")
        self.assertIsNone(ref.precio(otro))
        puestos = ref.precios(self.cat)
        self.assertEqual(len(puestos), sum(1 for t in self.cat.tuberias if t.material == "PVC"))
        self.assertTrue(all(p > 0 for p in puestos.values()))

    def test_factor(self):
        i = next(iter(ref.precios(self.cat)))
        self.assertAlmostEqual(ref.precios(self.cat, 2.0)[i], 2 * ref.precios(self.cat)[i], delta=0.011)

    def test_nota_sin_porcentaje(self):
        self.assertNotIn("%", ref.nota(58, 6))


if __name__ == "__main__":
    unittest.main()
