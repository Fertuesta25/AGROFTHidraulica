"""Los parámetros del diseño se guardan en el proyecto y vuelven al abrirlo.

    python3 tests/test_estado_proyecto.py

Primero el formato (`core/estado.py`), sin Qt. Después el viaje completo con
el plugin sobre PyQt real: cambiar algo en el panel, «guardar», abrir el
proyecto con otra instancia del plugin y encontrarlo igual.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import estado as est                       # noqa: E402
from core import sectorizar as sec_mod               # noqa: E402
from core.agronomia import DatosAgronomicos, Sistema, Suelo  # noqa: E402
from core.red import Tanque                          # noqa: E402

# el mismo módulo que carga pytest, no una copia: el entorno simulado de Qt se
# prepara una sola vez, y el plugin ya importado habla con ese `QgsProject`
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    import test_ciclo_vida as cv                              # noqa: E402


class TestFormato(unittest.TestCase):

    def test_ida_y_vuelta_de_una_dataclass_anidada(self):
        d = DatosAgronomicos(sistema=Sistema.MICROASPERSION, eto=6.2, n_emisores=2,
                             suelo=Suelo(nombre="franco", capacidad_campo=28.0))
        texto = json.dumps(est.a_dict(d))
        vuelta = est.de_dict(DatosAgronomicos, json.loads(texto))
        self.assertEqual(vuelta, d)
        self.assertIs(vuelta.sistema, Sistema.MICROASPERSION)
        self.assertIsInstance(vuelta.suelo, Suelo)

    def test_campos_desconocidos_y_tipos_malos_no_rompen(self):
        vuelta = est.de_dict(Tanque, {"nivel_inicial": 4, "diametro": "grande",
                                      "campo_de_otra_version": 1, "nivel_max": True})
        self.assertEqual(vuelta.nivel_inicial, 4.0)
        self.assertIsInstance(vuelta.nivel_inicial, float)
        self.assertEqual(vuelta.diametro, Tanque().diametro)
        self.assertEqual(vuelta.nivel_max, Tanque().nivel_max)

    def test_enumerado_desconocido_toma_el_de_omision(self):
        vuelta = est.de_dict(DatosAgronomicos, {"sistema": "riego_por_nubes"})
        self.assertIs(vuelta.sistema, DatosAgronomicos().sistema)

    def test_opciones_de_sectorizar(self):
        op = sec_mod.Opciones(numero=12, calle_paralela=6.0, prefijo="S")
        self.assertEqual(est.de_dict(sec_mod.Opciones, est.a_dict(op)), op)

    def test_texto_estable_y_con_version(self):
        a = est.a_texto({"b": 1, "a": 2})
        self.assertEqual(a, est.a_texto({"a": 2, "b": 1}))
        self.assertEqual(json.loads(a)["version"], est.VERSION)

    def test_textos_que_no_son_estado(self):
        for malo in (None, "", "{roto", "[1, 2]", "42"):
            with self.subTest(malo=malo):
                self.assertEqual(est.de_texto(malo), {})

    def test_una_version_futura_no_se_aplica(self):
        self.assertEqual(est.de_texto(json.dumps({"version": est.VERSION + 1, "x": 1})), {})
        self.assertEqual(est.de_texto(json.dumps({"version": est.VERSION, "x": 1}))["x"], 1)

    def test_celdas_del_clima(self):
        clima = {"metodo": "hargreaves", "latitud": -8.4,
                 "celdas": {(0, "T máx (°C)"): "31.2", (11, "Kc"): "0.9"}}
        texto = json.dumps(est.clima_a_dict(clima))
        self.assertEqual(est.clima_de_dict(json.loads(texto)), clima)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestProyecto(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        if RAIZ not in sys.path:
            sys.path.insert(0, os.path.dirname(RAIZ))
        sys.path.insert(0, os.path.dirname(RAIZ))
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.proyecto = self.Proyecto.instance()
        self.proyecto.entradas.clear()
        self.plugins = []

    def tearDown(self):
        for p in self.plugins:
            p.unload()
        self.proyecto.entradas.clear()

    def nuevo(self):
        p = self.Plugin(self.Iface())
        p.initGui()
        self.plugins.append(p)
        return p

    def esperar(self, ms):
        import time

        fin = time.monotonic() + ms / 1000.0
        while time.monotonic() < fin:
            self.app.processEvents()
            time.sleep(0.01)

    def texto_guardado(self):
        return self.proyecto.entradas.get((est.AMBITO, est.CLAVE))

    def abrir(self, plugin):
        """Lo que hace QGIS al abrir un proyecto: limpiar y leer."""
        self.proyecto.cleared.emit()
        self.proyecto.readProject.emit(None)

    def elegir(self, combo, texto_parcial):
        for i in range(combo.count()):
            if texto_parcial in combo.itemText(i):
                combo.setCurrentIndex(i)
                return combo.itemText(i)
        self.fail(f"no hay «{texto_parcial}» en el desplegable")

    # ------------------------------------------------------------------

    def test_abrir_el_plugin_no_ensucia_el_proyecto(self):
        antes = self.proyecto.escrituras
        self.nuevo()
        self.assertEqual(self.proyecto.escrituras, antes)
        self.assertIsNone(self.texto_guardado())

    def test_un_cambio_se_escribe_tras_la_espera(self):
        p = self.nuevo()
        p.panel.spn_vmax.setValue(1.3)
        self.assertIsNone(self.texto_guardado(), "no debe escribir en cada tecla")
        self.esperar(600)
        datos = est.de_texto(self.texto_guardado())
        self.assertAlmostEqual(datos["panel"]["controles"]["v_max"], 1.3)

    def test_guardar_sin_cambios_no_vuelve_a_escribir(self):
        p = self.nuevo()
        p.panel.spn_vmax.setValue(1.4)
        self.assertTrue(p._guardar_estado_en_proyecto())
        antes = self.proyecto.escrituras
        self.proyecto.writeProject.emit(None)
        self.assertEqual(self.proyecto.escrituras, antes)

    def test_el_panel_vuelve_igual_al_abrir_el_proyecto(self):
        p = self.nuevo()
        pn = p.panel
        pn.spn_vmax.setValue(1.25)
        pn.cmb_demanda.setCurrentIndex(pn.cmb_demanda.findData("PDA"))
        emisor = self.elegir(pn.cmb_emisor, "Microaspersor")
        pn.spn_sep_emisor.setValue(3.5)
        pn.chk_primero_mitad.setChecked(False)
        self.elegir(pn.cmb_mat_tuberia, "PE")
        material = pn.cmb_mat_tuberia.currentText()
        pn.cmb_pn_tuberia.setCurrentIndex(0)
        pn_elegida = pn.cmb_pn_tuberia.currentData()
        pn.cmb_diam_tuberia.setCurrentIndex(pn.cmb_diam_tuberia.count() - 1)
        self.assertNotIn("Automático", pn.cmb_diam_tuberia.currentText())
        diametro = pn.cmb_diam_tuberia.currentText()
        pn.cmb_modo_bomba.setCurrentIndex(pn.cmb_modo_bomba.findData("3p"))
        pn.txt_puntos_bomba.setText("0,60; 8,50; 14,30")
        pn.chk_hidrociclon.setChecked(True)
        pn.spn_margen.setValue(7.5)
        pn.cmb_margen_modo.setCurrentIndex(pn.cmb_margen_modo.findData("m"))
        p._guardar_estado_en_proyecto()
        p.unload()
        self.plugins.remove(p)

        # otra sesión de QGIS abre el mismo proyecto
        q = self.nuevo()
        self.abrir(q)
        qn = q.panel
        self.assertAlmostEqual(qn.spn_vmax.value(), 1.25)
        self.assertEqual(qn.cmb_demanda.currentData(), "PDA")
        self.assertEqual(qn.cmb_emisor.currentText(), emisor)
        self.assertAlmostEqual(qn.spn_sep_emisor.value(), 3.5)
        self.assertFalse(qn.chk_primero_mitad.isChecked())
        self.assertEqual(qn.cmb_mat_tuberia.currentText(), material)
        self.assertEqual(qn.cmb_pn_tuberia.currentData(), pn_elegida)
        self.assertEqual(qn.cmb_diam_tuberia.currentText(), diametro)
        self.assertEqual(qn.cmb_modo_bomba.currentData(), "3p")
        self.assertEqual(qn.txt_puntos_bomba.text(), "0,60; 8,50; 14,30")
        self.assertTrue(qn.txt_puntos_bomba.isEnabled())
        self.assertTrue(qn.chk_hidrociclon.isChecked())
        self.assertAlmostEqual(q.panel.leer_parametros().margen_seguridad, 7.5)
        self.assertEqual(q.panel.leer_parametros().margen_seguridad_modo, "m")
        self.assertEqual(qn.spn_margen.suffix(), " m")

    def test_margen_por_omision_y_proyectos_viejos(self):
        """Un proyecto nuevo: 5 % de la ADT. Uno de antes de la 0.82.12 (sin el
        modo guardado) sigue con su margen en metros."""
        p = self.nuevo()
        prm = p.panel.leer_parametros()
        self.assertEqual((prm.margen_seguridad, prm.margen_seguridad_modo), (5.0, "pct"))
        self.assertEqual(p.panel.spn_margen.suffix(), " %")
        estado = p.panel.estado()
        estado["controles"].pop("adt_margen_modo")
        estado["controles"]["adt_margen"] = 4.0
        p.panel.aplicar_estado(estado)
        prm = p.panel.leer_parametros()
        self.assertEqual((prm.margen_seguridad, prm.margen_seguridad_modo), (4.0, "m"))

    def test_leer_no_marca_el_proyecto_con_cambios(self):
        p = self.nuevo()
        p.panel.spn_vmax.setValue(1.1)
        p._guardar_estado_en_proyecto()
        antes = self.proyecto.escrituras
        self.abrir(p)
        self.esperar(600)
        self.proyecto.writeProject.emit(None)
        self.assertEqual(self.proyecto.escrituras, antes)

    def test_abrir_un_proyecto_sin_la_entrada_no_lo_ensucia(self):
        """Un proyecto de antes de la 0.24 se abre sin quedar con cambios,
        aunque al cargar sus capas se rehaga la lista de MDE."""
        p = self.nuevo()
        antes = self.proyecto.escrituras
        self.proyecto.cleared.emit()
        self.proyecto.layersAdded.emit([])
        self.proyecto.readProject.emit(None)
        self.esperar(600)
        self.proyecto.writeProject.emit(None)
        self.assertEqual(self.proyecto.escrituras, antes)
        self.assertIsNone(self.texto_guardado())
        # y el primer cambio de verdad sí se escribe
        p.panel.spn_vmax.setValue(1.7)
        self.esperar(600)
        self.assertIsNotNone(self.texto_guardado())

    def test_los_materiales_vuelven_con_su_nombre(self):
        """Los desplegables de material no llevan dato: se reponían al primero.

        Pasaba al abrir o cerrar cualquier proyecto: la conducción y el
        portalateral se quedaban en «PE riego», que no llega a los diámetros de
        una conducción, y el predimensionado salía de cualquier material.
        """
        p = self.nuevo()
        self.assertEqual(p.panel.cmb_mat_tuberia.currentText(), "PVC")
        self.proyecto.cleared.emit()
        self.assertEqual(p.panel.cmb_mat_tuberia.currentText(), "PVC")
        self.assertEqual(p.panel.cmb_mat_porta.currentText(), "PVC")
        self.elegir(p.panel.cmb_mat_tuberia, "PE 100")
        p._guardar_estado_en_proyecto()
        q = self.nuevo()
        self.abrir(q)
        self.assertEqual(q.panel.cmb_mat_tuberia.currentText(), "PE 100")

    def test_cerrar_el_proyecto_devuelve_los_valores_de_uno_nuevo(self):
        p = self.nuevo()
        por_omision = p.panel.spn_vmax.value()
        p.panel.spn_vmax.setValue(2.4)
        p._tiempo_cierre_valvula = 30.0
        self.proyecto.cleared.emit()
        self.assertAlmostEqual(p.panel.spn_vmax.value(), por_omision)
        self.assertIsNone(p._tiempo_cierre_valvula)

    def test_un_proyecto_sin_la_entrada_no_hereda_el_anterior(self):
        p = self.nuevo()
        por_omision = p.panel.spn_sep_lateral.value()
        p.panel.spn_sep_lateral.setValue(12.0)
        self.proyecto.entradas.clear()
        self.proyecto.readProject.emit(None)     # sin `cleared` antes
        self.assertAlmostEqual(p.panel.spn_sep_lateral.value(), por_omision)

    def test_lo_que_recuerda_el_plugin_tambien_viaja(self):
        from agroft_hidraulica.core.red import TipoValvula
        from agroft_hidraulica.core import agronomia as ag

        p = self.nuevo()
        p._datos_agronomia = ag.DatosAgronomicos(eto=5.8, kc=0.85, q_emisor=2.0,
                                                  n_emisores=6, cultivo="palma")
        p.res_agronomia = ag.calcular(p._datos_agronomia)
        p._clima_agronomia = {"metodo": "manual", "latitud": -8.4, "altitud": 150.0,
                              "lluvia_efectiva": True, "celdas": {(6, "ETo"): "4.9"}}
        p._config_valvula.tipo_valvula = TipoValvula.PRV
        p._config_valvula.consigna = 25.0
        p._tanque_por_defecto = Tanque(nivel_inicial=2.2, diametro=8.0)
        p._nombre_tanque = "cabecera"
        p._tiempo_cierre_valvula = 12.0
        p._desperdicio_metrado = 3.0
        p._opciones_sectorizar.numero = 14
        p._guardar_estado_en_proyecto()
        p.unload()
        self.plugins.remove(p)

        q = self.nuevo()
        self.abrir(q)
        self.assertEqual(q._datos_agronomia.cultivo, "palma")
        self.assertEqual(q._datos_agronomia.n_emisores, 6)
        self.assertIsNotNone(q.res_agronomia, "la agronomía aceptada se recalcula")
        self.assertEqual(q._parametros_del_proyecto().emisores_por_planta, 6)
        self.assertEqual(q._clima_agronomia["celdas"], {(6, "ETo"): "4.9"})
        self.assertIs(q._config_valvula.tipo_valvula, TipoValvula.PRV)
        self.assertAlmostEqual(q._config_valvula.consigna, 25.0)
        self.assertAlmostEqual(q._tanque_por_defecto.diametro, 8.0)
        self.assertEqual(q._nombre_tanque, "cabecera")
        self.assertAlmostEqual(q._tiempo_cierre_valvula, 12.0)
        self.assertAlmostEqual(q._desperdicio_metrado, 3.0)
        self.assertEqual(q._opciones_sectorizar.numero, 14)

    def test_una_agronomia_sin_aceptar_no_manda(self):
        from agroft_hidraulica.core import agronomia as ag

        p = self.nuevo()
        p._datos_agronomia = ag.DatosAgronomicos(n_emisores=6)
        p.res_agronomia = None
        p._guardar_estado_en_proyecto()
        q = self.nuevo()
        self.abrir(q)
        self.assertIsNotNone(q._datos_agronomia)
        self.assertIsNone(q.res_agronomia)

    def test_un_catalogo_cargado_viaja_con_el_proyecto(self):
        from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto

        p = self.nuevo()
        cat = catalogo_emisores_por_defecto()
        import dataclasses

        cat.emisores = [cat.emisores[0],
                        dataclasses.replace(cat.emisores[1], nombre="Gotero de la casa")]
        p.panel.catalogo_emisores = cat
        p.panel._recargar_emisores()
        p.panel.cmb_emisor.setCurrentIndex(1)
        p._guardar_estado_en_proyecto()
        self.assertIn("catalogo_emisores", est.de_texto(self.texto_guardado())["panel"])

        q = self.nuevo()
        self.abrir(q)
        self.assertEqual(len(q.panel.catalogo_emisores.emisores), 2)
        self.assertEqual(q.panel.cmb_emisor.currentData().nombre, "Gotero de la casa")
        # y al cerrar vuelve el de fábrica
        self.proyecto.cleared.emit()
        self.assertGreater(len(q.panel.catalogo_emisores.emisores), 2)

    def test_el_catalogo_de_fabrica_no_se_guarda(self):
        p = self.nuevo()
        p.panel.spn_vmax.setValue(1.6)
        p._guardar_estado_en_proyecto()
        panel = est.de_texto(self.texto_guardado())["panel"]
        self.assertNotIn("catalogo_emisores", panel)
        self.assertNotIn("catalogo_tuberias", panel)

    def test_un_valor_que_ya_no_existe_se_avisa_sin_romper(self):
        p = self.nuevo()
        p.panel.spn_vmax.setValue(1.2)
        p._guardar_estado_en_proyecto()
        datos = est.de_texto(self.texto_guardado())
        datos["panel"]["controles"]["tuberia_diametro"] = {"t": "Tubería que no existe"}
        datos["panel"]["controles"]["v_max"] = "rápido"
        self.proyecto.entradas[(est.AMBITO, est.CLAVE)] = est.a_texto(datos)
        p.panel.limpiar_mensajes()
        self.abrir(p)
        log = p.panel.log.toPlainText()
        self.assertIn("tuberia_diametro", log)
        self.assertIn("v_max", log)

    def test_la_curva_de_la_ficha_conserva_rendimiento_y_npsh(self):
        from agroft_hidraulica.core.bomba import CurvaBomba

        p = self.nuevo()
        curva = CurvaBomba(puntos=[(0.0, 50.0), (0.008, 42.0), (0.014, 30.0)],
                           nombre="Ficha", rendimientos=[(0.008, 0.68)],
                           npshr=[(0.008, 2.5)])
        p.panel.poner_curva_bomba(curva)
        p._guardar_estado_en_proyecto()
        q = self.nuevo()
        self.abrir(q)
        vuelta = q.panel.curva_bomba()
        self.assertEqual(vuelta.nombre, "Ficha")
        self.assertTrue(vuelta.rendimientos)
        self.assertTrue(vuelta.npshr)

    def test_una_accion_de_la_barra_tambien_se_guarda(self):
        """Los diálogos (metrado, tanque, válvula…) no pasan por el panel."""
        p = self.nuevo()
        p.exportar_metrado = lambda: setattr(p, "_desperdicio_metrado", 4.0)
        p.despachar("metrado")
        self.esperar(600)
        datos = est.de_texto(self.texto_guardado())
        self.assertAlmostEqual(datos["desperdicio_metrado"], 4.0)

    def test_unload_desconecta_el_ciclo_del_proyecto(self):
        base = self.proyecto.receivers(self.proyecto.readProject)
        p = self.nuevo()
        self.assertEqual(self.proyecto.receivers(self.proyecto.readProject), base + 1)
        p.unload()
        self.plugins.remove(p)
        self.assertEqual(self.proyecto.receivers(self.proyecto.readProject), base)
        self.proyecto.cleared.emit()           # no debe tocar widgets destruidos
        self.proyecto.readProject.emit(None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
