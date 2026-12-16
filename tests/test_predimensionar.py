"""Predimensionar por velocidad, eligiendo qué tuberías se tocan.

    python3 tests/test_predimensionar.py

En goteo los laterales son manguera de 16 o 17 mm elegida de antemano: se
dejan como están y se dimensiona la conducción y los portalaterales. En
aspersión el lateral es tubería de verdad y sí se dimensiona.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import dimensionado as dim        # noqa: E402
from agroft_hidraulica.core.catalogo import (                 # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import (                      # noqa: E402
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

CAT = catalogo_por_defecto()
EMISORES = catalogo_emisores_por_defecto()
MANGUERA = min(CAT.por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.6))


def red_goteo(emisor="Gotero AC 2 L/h", n_lat=6, n_em=40):
    """Conducción, un portalateral y laterales de manguera ya elegida."""
    em = EMISORES.buscar(emisor) if emisor else next(
        e for e in EMISORES.emisores if e.tipo == "aspersor")
    r = Red(parametros=ParametrosProyecto())
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=140))
    r.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 0, 100, 100))
    r.add_tramo(Tramo("M1", TipoTramo.MATRIZ, "F", "H", 100.0))
    ant = "H"
    for s in range(1, n_lat + 1):
        sid = f"S{s}"
        r.add_nodo(Nodo(sid, TipoNodo.UNION, 3 * s, 100, 100))
        r.add_tramo(Tramo(f"P{s}", TipoTramo.PORTALATERAL, ant, sid, 3.0))
        ant = sid
        prev = sid
        for e in range(1, n_em + 1):
            eid = f"E{s}_{e}"
            r.add_nodo(Nodo(eid, TipoNodo.EMISOR, 3 * s, 100 + e, 100, emisor=em))
            r.add_tramo(Tramo(f"L{s}_{e}", TipoTramo.LATERAL, prev, eid, 1.0, tuberia=MANGUERA))
            prev = eid
    return r


class TestNucleo(unittest.TestCase):

    def test_sin_tipos_dimensiona_todo(self):
        r = red_goteo()
        dim.dimensionar_red_por_velocidad(r, CAT)
        self.assertIsNotNone(r.tramos["M1"].tuberia)
        self.assertIsNot(r.tramos["L1_1"].tuberia, MANGUERA, "sin elegir, el lateral también cambia")

    def test_goteo_deja_la_manguera(self):
        r = red_goteo()
        dim.dimensionar_red_por_velocidad(r, CAT, tipos=dim.tipos_de(["conduccion", "portalateral"]))
        self.assertIs(r.tramos["L1_1"].tuberia, MANGUERA)
        self.assertIsNotNone(r.tramos["L1_1"].velocidad, "el lateral no se toca pero lleva su velocidad")
        self.assertIsNotNone(r.tramos["M1"].tuberia)
        self.assertIsNotNone(r.tramos["P1"].tuberia)

    def test_solo_conduccion(self):
        r = red_goteo()
        dim.dimensionar_red_por_velocidad(r, CAT, tipos=dim.tipos_de(["conduccion"]))
        self.assertIsNotNone(r.tramos["M1"].tuberia)
        self.assertIsNone(r.tramos["P1"].tuberia)

    def test_material_y_clase_por_tipo(self):
        r = red_goteo()
        dim.dimensionar_red_por_velocidad(
            r, CAT,
            material_por_tipo={"matriz": "PE 100", "portalateral": "PVC"},
            tipos=dim.tipos_de(["conduccion", "portalateral"]),
            pn_por_tipo={"matriz": 10.0, "portalateral": 10.0},
        )
        m, p = r.tramos["M1"].tuberia, r.tramos["P1"].tuberia
        self.assertEqual((m.material, m.pn_bar), ("PE 100", 10.0))
        self.assertEqual((p.material, p.pn_bar), ("PVC", 10.0))
        for t in (m, p):
            q = r.tramos["M1"].caudal_m3s if t is m else r.tramos["P1"].caudal_m3s
            self.assertLessEqual(t.velocidad(q), r.parametros.v_max + 1e-9)

    def test_grupos(self):
        self.assertEqual(dim.tipos_de(["conduccion"]), {"matriz", "secundaria", "impulsion"})
        self.assertEqual(dim.tipos_de(["lateral", "portalateral"]), {"lateral", "portalateral"})


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestEnElPlugin(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica
        from agroft_hidraulica.acciones import analisis

        cls.Plugin = AgroftHidraulica
        cls.analisis = analisis

    def setUp(self):
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.vistos = []
        prueba = self

        class Dialogo:
            elegir = None

            def __init__(self, _padre, cuantos, materiales, marcados, sistema):
                prueba.vistos.append((dict(cuantos), dict(materiales), list(marcados), sistema))

            def exec(self):
                return 1

            def grupos(self):
                return Dialogo.elegir if Dialogo.elegir is not None else prueba.vistos[-1][2]

        self.Dialogo = Dialogo
        self._orig = (self.analisis.DialogoPredimensionar, self.analisis.res_mod.volcar_resultados)
        self.analisis.DialogoPredimensionar = Dialogo
        self.analisis.res_mod.volcar_resultados = lambda *a, **k: (0, 0)

    def tearDown(self):
        self.analisis.DialogoPredimensionar, self.analisis.res_mod.volcar_resultados = self._orig
        self.plugin.unload()

    def correr(self, red):
        self.plugin._construir_red_laxa = lambda: red
        self.plugin.predimensionar()
        return red

    def test_en_goteo_los_laterales_salen_sin_marcar(self):
        red = self.correr(red_goteo())
        cuantos, materiales, marcados, sistema = self.vistos[-1]
        self.assertEqual(sistema, "goteo")
        self.assertEqual(marcados, ["conduccion", "portalateral"])
        self.assertEqual(cuantos, {"conduccion": 1, "portalateral": 6, "lateral": 240})
        self.assertIn("PE riego", materiales["lateral"])
        self.assertIs(red.tramos["L1_1"].tuberia, MANGUERA)
        self.assertIn("conducción y los portalaterales", self.plugin.panel.log.toPlainText())

    def test_en_aspersion_los_laterales_salen_marcados(self):
        self.correr(red_goteo(emisor=None, n_em=5))
        self.assertEqual(self.vistos[-1][3], "aspersión")
        self.assertIn("lateral", self.vistos[-1][2])

    def test_recuerda_lo_elegido_y_lo_guarda_en_el_proyecto(self):
        self.Dialogo.elegir = ["conduccion"]
        self.correr(red_goteo())
        self.Dialogo.elegir = None
        self.correr(red_goteo())
        self.assertEqual(self.vistos[-1][2], ["conduccion"])
        from agroft_hidraulica.core import estado as est

        self.assertEqual(
            est.de_texto(est.a_texto(self.plugin.estado_del_diseno()))["grupos_predimensionar"],
            ["conduccion"],
        )

    def test_dice_cuantos_tramos_cambiaron_y_si_no_cambio_ninguno(self):
        red = red_goteo()
        self.correr(red)
        log = self.plugin.panel.log.toPlainText()
        self.assertIn("7 de 7 tramos cambiaron de diámetro", log)
        self.plugin.panel.limpiar_mensajes()
        self.correr(red)          # la misma red, ya dimensionada
        self.assertIn("no cambió ninguno", self.plugin.panel.log.toPlainText())

    def test_un_fallo_se_dice_en_el_panel(self):
        def revienta():
            raise ValueError("catálogo raro")

        self.plugin.predimensionar = revienta
        self.plugin.despachar("dimensionar")          # no se propaga
        log = self.plugin.panel.log.toPlainText()
        self.assertIn("Falló «Predimensionar por velocidad»", log)
        self.assertIn("catálogo raro", log)

    def test_la_agronomia_manda_sobre_los_emisores(self):
        from agroft_hidraulica.core.agronomia import DatosAgronomicos, Sistema

        self.plugin._datos_agronomia = DatosAgronomicos(sistema=Sistema.ASPERSION)
        self.correr(red_goteo())
        self.assertEqual(self.vistos[-1][3], "aspersión")


class TestProcesos(unittest.TestCase):

    def test_el_nucleo_respeta_los_grupos(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import dobles_qgis

        dobles_qgis.instalar()
        from agroft_hidraulica.procesos import nucleo

        r = red_goteo()
        nucleo.dimensionar(r, ["conduccion", "portalateral"])
        self.assertIs(r.tramos["L1_1"].tuberia, MANGUERA)
        self.assertIsNotNone(r.tramos["P1"].tuberia)
        self.assertEqual([c for c, _t in nucleo.GRUPOS_PREDIMENSIONAR],
                         ["conduccion", "portalateral", "lateral"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
