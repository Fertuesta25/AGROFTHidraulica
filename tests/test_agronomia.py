"""Diseño agronómico y evapotranspiración de referencia.

Núcleo puro: no hace falta QGIS. Las de ETo se contrastan contra dos
implementaciones independientes cuando están instaladas —`refet` para
Penman-Monteith y la radiación extraterrestre, `pyet` para Hargreaves— y, si no
lo están, contra los valores que esas mismas bibliotecas dieron al escribirlas.

    python3 tests/test_agronomia.py
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import agronomia as ag           # noqa: E402
from agroft_hidraulica.core import eto as E                   # noqa: E402


def palma(**cambios) -> ag.DatosAgronomicos:
    """Palma aceitera en Ucayali: marco 9 x 7.8, goteo."""
    base = dict(
        sistema=ag.Sistema.GOTEO,
        eto=4.1,
        kc=0.95,
        precipitacion_efectiva=1.8,
        marco_plantas=9.0,
        marco_filas=7.8,
        area_sombreada=0.65,
        metodo_kl=ag.PROMEDIO_CENTRAL,
        eficiencia_aplicacion=0.90,
        cu=0.90,
        convenio_eficiencia="cu_ea",
        ce_agua=0.5,
        ce_extracto_max=4.0,
        q_emisor=8.0,
        n_emisores=6,
        diametro_mojado=1.4,
        intervalo=1.0,
        jornada=18.0,
        area_total_ha=50.0,
    )
    base.update(cambios)
    return ag.DatosAgronomicos(**base)


# ---------------------------------------------------------------------------
# Evapotranspiración
# ---------------------------------------------------------------------------


class TestRadiacion(unittest.TestCase):
    def test_ra_coincide_con_refet(self):
        """La radiación extraterrestre no admite interpretaciones."""
        try:
            import numpy as np
            from refet import calcs
        except ImportError:
            self.skipTest("refet no está instalado")
        for lat in (-15.0, -8.8, 0.0, 20.0, 40.0):
            for doy in (15, 105, 196, 288):
                referencia = float(
                    np.asarray(
                        calcs.ra_daily(np.array([math.radians(lat)]), np.array([doy]),
                                       method="asce")
                    ).ravel()[0]
                )
                self.assertAlmostEqual(
                    E.radiacion_extraterrestre(lat, doy), referencia, places=6,
                    msg=f"lat {lat}, día {doy}",
                )

    def test_ra_maxima_en_el_solsticio_de_verano_de_cada_hemisferio(self):
        norte = [E.radiacion_extraterrestre(40, d) for d in range(1, 366, 5)]
        sur = [E.radiacion_extraterrestre(-40, d) for d in range(1, 366, 5)]
        dia_norte = 1 + 5 * norte.index(max(norte))
        dia_sur = 1 + 5 * sur.index(max(sur))
        self.assertTrue(150 < dia_norte < 200, dia_norte)
        self.assertTrue(dia_sur < 30 or dia_sur > 340, dia_sur)

    def test_en_el_ecuador_hay_doce_horas_de_sol(self):
        for doy in (1, 100, 200, 300):
            self.assertAlmostEqual(E.horas_de_sol(0.0, doy), 12.0, places=3)

    def test_la_insolacion_no_pasa_de_la_maxima(self):
        """Aunque se escriban más horas de sol de las que tiene el día."""
        rs = E.radiacion_solar(-8.8, 258, insolacion_h=30.0)
        ra = E.radiacion_extraterrestre(-8.8, 258)
        self.assertAlmostEqual(rs, 0.75 * ra, places=6)


class TestPenmanMonteith(unittest.TestCase):
    CASOS = [
        # (lat, alt, doy, tmax, tmin, hrmax, hrmin, u2, rs, esperado)
        (-8.8, 220, 258, 31.5, 21.0, 95, 60, 1.2, 18.5, 4.066),
        (-6.5, 350, 228, 32.0, 20.5, 90, 55, 1.8, 20.0, 4.587),
        (-12.1, 240, 15, 28.0, 19.0, 92, 65, 2.0, 21.0, 4.365),
        (-15.5, 3825, 200, 16.0, -2.0, 70, 30, 2.5, 22.0, 3.530),
        (37.4, 10, 196, 36.0, 19.0, 80, 30, 2.2, 29.0, 7.439),
    ]

    def test_coincide_con_refet(self):
        for lat, alt, doy, tmax, tmin, hrmax, hrmin, u2, rs, esperado in self.CASOS:
            mio = E.penman_monteith(
                tmax, tmin, lat, doy, altitud_m=alt, viento_2m=u2,
                hr_max=hrmax, hr_min=hrmin, rs_mj=rs,
            )
            self.assertAlmostEqual(mio, esperado, places=2, msg=f"lat {lat}")

    def test_contra_refet_si_esta_instalado(self):
        try:
            import numpy as np
            import refet
        except ImportError:
            self.skipTest("refet no está instalado")
        for lat, alt, doy, tmax, tmin, hrmax, hrmin, u2, rs, _e in self.CASOS:
            ea = E.presion_vapor_real(tmax, tmin, hrmax, hrmin)
            referencia = float(
                refet.Daily(
                    tmin=np.array([tmin]), tmax=np.array([tmax]), ea=np.array([ea]),
                    rs=np.array([rs]), uz=np.array([u2]), zw=2.0, elev=alt,
                    lat=lat, doy=np.array([doy]), method="asce",
                ).eto()[0]
            )
            mio = E.penman_monteith(
                tmax, tmin, lat, doy, altitud_m=alt, viento_2m=u2,
                hr_max=hrmax, hr_min=hrmin, rs_mj=rs,
            )
            self.assertAlmostEqual(mio, referencia, places=2, msg=f"lat {lat}")

    def test_la_presion_atmosferica_es_la_de_la_fao(self):
        """La FAO-56 usa su propia simplificada, no la atmósfera estándar."""
        self.assertAlmostEqual(E.presion_atmosferica_kpa(0.0), 101.3, places=1)
        self.assertAlmostEqual(E.presion_atmosferica_kpa(1800.0), 81.8, places=1)

    def test_la_constante_psicrometrica_al_nivel_del_mar(self):
        self.assertAlmostEqual(E.constante_psicrometrica(0.0), 0.0674, places=4)

    def test_la_pendiente_de_la_curva_de_vapor(self):
        """La tabla 2.4 de la FAO-56 da 0.145 kPa/°C a 20 °C."""
        self.assertAlmostEqual(E.pendiente_curva_vapor(20.0), 0.145, places=3)
        self.assertAlmostEqual(E.pendiente_curva_vapor(30.0), 0.243, places=3)

    def test_mas_viento_evapora_mas(self):
        argumentos = dict(
            t_max=30.0, t_min=18.0, latitud_grados=-8.0, dia=200,
            hr_media=70.0, rs_mj=20.0,
        )
        flojo = E.penman_monteith(viento_2m=0.5, **argumentos)
        fuerte = E.penman_monteith(viento_2m=4.0, **argumentos)
        self.assertGreater(fuerte, flojo)

    def test_el_viento_se_corrige_a_dos_metros(self):
        self.assertAlmostEqual(E.viento_a_2m(3.0, 2.0), 3.0, places=9)
        self.assertLess(E.viento_a_2m(3.0, 10.0), 3.0)

    def test_variante_cropwat_da_menos_eto(self):
        """e°(Tmed) < (e°(Tmáx) + e°(Tmín))/2: menos déficit de vapor y menos ETo."""
        args = dict(t_max=28.4, t_min=17.3, latitud_grados=-12.08, dia=17, altitud_m=251,
                    viento_2m=2.0, hr_media=83.7, insolacion_h=5.12)
        fao = E.penman_monteith(**args)
        cropwat = E.penman_monteith(como_cropwat=True, **args)
        self.assertLess(cropwat, fao)
        # enero en La Molina: CLIMWAT da 3.40 mm/d
        self.assertAlmostEqual(cropwat, 3.40, delta=0.25)

    def test_sin_amplitud_termica_y_al_nivel_del_mar_la_variante_no_cambia_nada(self):
        args = dict(t_max=20.0, t_min=20.0, latitud_grados=-12.0, dia=100, altitud_m=0,
                    viento_2m=2.0, hr_media=70.0, insolacion_h=6.0)
        self.assertAlmostEqual(E.penman_monteith(**args),
                               E.penman_monteith(como_cropwat=True, **args))

    def test_sin_radiacion_ni_insolacion_avisa(self):
        with self.assertRaises(ValueError):
            E.penman_monteith(30.0, 18.0, -8.0, 200, hr_media=70.0)


class TestHargreaves(unittest.TestCase):
    def test_valores_de_referencia(self):
        casos = [(-8.8, 258, 31.5, 21.0, 4.884), (40.0, 196, 36.0, 19.0, 7.151)]
        for lat, doy, tmax, tmin, esperado in casos:
            self.assertAlmostEqual(E.hargreaves(tmax, tmin, lat, doy), esperado, places=2)

    def test_se_acerca_a_pyet_dentro_del_uno_por_ciento(self):
        """`pyet` usa calor latente variable; la FAO-56 lo fija en 2.45."""
        try:
            import pandas as pd
            import pyet
        except ImportError:
            self.skipTest("pyet no está instalado")
        for lat, doy, tmax, tmin in ((-8.8, 258, 31.5, 21.0), (40, 196, 36.0, 19.0)):
            idx = pd.DatetimeIndex([pd.Timestamp("2001-01-01") + pd.Timedelta(days=doy - 1)])
            tx, tn = pd.Series([tmax], index=idx), pd.Series([tmin], index=idx)
            referencia = float(
                pyet.hargreaves(tmean=(tx + tn) / 2, tmax=tx, tmin=tn,
                                lat=math.radians(lat)).iloc[0]
            )
            mio = E.hargreaves(tmax, tmin, lat, doy)
            self.assertLess(abs(mio - referencia) / referencia, 0.01)

    def test_sin_amplitud_termica_da_cero(self):
        self.assertAlmostEqual(E.hargreaves(25.0, 25.0, -8.0, 200), 0.0, places=9)

    def test_ordena_las_temperaturas_si_vienen_al_reves(self):
        self.assertAlmostEqual(
            E.hargreaves(20.0, 30.0, -8.0, 200), E.hargreaves(30.0, 20.0, -8.0, 200)
        )


class TestSerieMensual(unittest.TestCase):
    def _serie(self, metodo="manual"):
        serie = E.SerieMensual(metodo=metodo, latitud=-8.8, altitud=220.0)
        for i, mes in enumerate(serie.meses):
            mes.eto = 3.5 + 0.1 * i
            mes.t_max, mes.t_min = 31.0 + 0.1 * i, 21.0
            mes.hr_media, mes.insolacion, mes.viento = 80.0, 5.5, 1.2
            mes.kc = 0.95
        return serie

    def test_el_mes_punta_es_el_de_mayor_etc(self):
        serie = self._serie()
        serie.meses[3].kc = 1.4
        self.assertEqual(serie.mes_punta(), 3)

    def test_la_etc_es_la_eto_por_el_kc(self):
        serie = self._serie()
        self.assertAlmostEqual(serie.etc_mensual()[0], 3.5 * 0.95, places=9)

    def test_en_modo_manual_no_calcula_nada(self):
        serie = self._serie()
        serie.meses[5].eto = None
        self.assertIsNone(serie.eto_mensual()[5])

    def test_hargreaves_rellena_los_doce_meses(self):
        serie = self._serie("hargreaves")
        self.assertTrue(all(v and v > 0 for v in serie.eto_mensual()))

    def test_penman_avisa_si_falta_la_radiacion(self):
        serie = self._serie("penman")
        serie.meses[2].insolacion = None
        serie.meses[2].rs = None
        self.assertIsNone(serie.eto_mensual()[2])
        self.assertTrue(any("radiación" in a for a in serie.avisos))

    def test_el_flujo_de_calor_del_suelo_usa_los_meses_vecinos(self):
        """G mensual sale de la temperatura del mes anterior y el siguiente."""
        serie = self._serie("penman")
        for i, mes in enumerate(serie.meses):
            mes.t_max, mes.t_min = 20.0 + i, 10.0 + i
        # subida constante de 1 °C al mes: G = 0.07·(T+1 − T−1) = 0.14
        self.assertAlmostEqual(serie._flujo_suelo(6), 0.14, places=9)

    def test_el_mes_de_diseno_es_el_de_mayor_necesidad_neta(self):
        """En clima húmedo no coincide con el de mayor ETc, y manda el neto.

        Con el clima de Ucayali la ETo sube en septiembre, pero ese mes llueve
        200 mm: el mes que de verdad exige riego es agosto, con 95 mm.
        """
        serie = E.SerieMensual(metodo="manual", latitud=-8.8, altitud=220.0)
        eto = [4.0, 3.9, 3.9, 3.8, 3.7, 3.6, 3.8, 4.1, 4.3, 4.2, 4.1, 4.0]
        lluvia = [230, 220, 240, 190, 140, 100, 90, 95, 130, 200, 230, 250]
        for i, mes in enumerate(serie.meses):
            mes.eto, mes.kc, mes.precipitacion = eto[i], 0.95, lluvia[i]
        self.assertEqual(E.MESES[serie.mes_punta(neta=False)], "Septiembre")
        self.assertEqual(E.MESES[serie.mes_punta()], "Agosto")

    def test_sin_lluvia_el_mes_de_diseno_vuelve_a_ser_el_de_mayor_etc(self):
        serie = E.SerieMensual(metodo="manual")
        for i, mes in enumerate(serie.meses):
            mes.eto, mes.kc = 3.0 + 0.1 * i, 1.0
        self.assertEqual(serie.mes_punta(), 11)

    def test_el_kl_puede_cambiar_el_mes_de_diseno(self):
        """Escala la ETc pero no la lluvia, así que entra en la elección.

        Marzo tiene más ETc que julio, pero también más lluvia. Con Kl = 1 manda
        marzo; al localizar el riego, la ETc baja un 40% y la lluvia no, así que
        el mes que más riego pide pasa a ser julio.
        """
        serie = E.SerieMensual(metodo="manual")
        for mes in serie.meses:
            mes.eto, mes.kc, mes.precipitacion_efectiva = 1.0, 1.0, 0.0
        serie.meses[2].eto, serie.meses[2].precipitacion_efectiva = 10.0, 5.0 * 30.4
        serie.meses[6].eto, serie.meses[6].precipitacion_efectiva = 6.0, 2.0 * 30.4
        self.assertEqual(serie.mes_punta(kl=1.0), 2)
        self.assertEqual(serie.mes_punta(kl=0.6), 6)

    def test_la_necesidad_neta_nunca_es_negativa(self):
        serie = E.SerieMensual(metodo="manual")
        for mes in serie.meses:
            mes.eto, mes.kc, mes.precipitacion = 2.0, 1.0, 400.0
        self.assertTrue(all(v == 0.0 for v in serie.necesidad_neta_mensual()))

    def test_el_resumen_avisa_de_que_el_mes_de_la_eto_maxima_es_otro(self):
        serie = E.SerieMensual(metodo="manual")
        eto = [4.0, 3.9, 3.9, 3.8, 3.7, 3.6, 3.8, 4.1, 4.3, 4.2, 4.1, 4.0]
        lluvia = [230, 220, 240, 190, 140, 100, 90, 95, 130, 200, 230, 250]
        for i, mes in enumerate(serie.meses):
            mes.eto, mes.kc, mes.precipitacion = eto[i], 0.95, lluvia[i]
        self.assertIn("Septiembre", serie.resumen())
        self.assertIn("Agosto", serie.resumen())

    def test_la_lluvia_efectiva_escrita_a_mano_manda(self):
        serie = E.SerieMensual(metodo="manual")
        for mes in serie.meses:
            mes.eto, mes.kc, mes.precipitacion = 5.0, 1.0, 300.0
            mes.precipitacion_efectiva = 30.4      # 1 mm/día
        self.assertAlmostEqual(serie.necesidad_neta_mensual()[0], 4.0, places=6)

    def test_la_lluvia_efectiva_no_pasa_de_la_lluvia(self):
        for lluvia in (0.0, 30.0, 120.0, 300.0):
            self.assertLessEqual(E.precipitacion_efectiva_usda(lluvia), lluvia + 1e-9)

    def test_la_lluvia_efectiva_crece_con_la_lluvia(self):
        valores = [E.precipitacion_efectiva_usda(p) for p in (0, 50, 100, 200, 300)]
        self.assertEqual(valores, sorted(valores))


# ---------------------------------------------------------------------------
# Diseño agronómico
# ---------------------------------------------------------------------------


class TestCoeficienteLocalizacion(unittest.TestCase):
    def test_las_cuatro_formulas(self):
        kl = ag.coeficientes_localizacion(0.65)
        self.assertAlmostEqual(kl["keller"], 0.65 + 0.15 * 0.35, places=9)
        self.assertAlmostEqual(kl["freeman"], 0.65 + 0.5 * 0.35, places=9)
        self.assertAlmostEqual(kl["decroix"], 0.75, places=9)
        self.assertAlmostEqual(kl["hoare"], 0.65 + 0.5 * 0.65 * 0.35, places=9)

    def test_con_el_suelo_totalmente_cubierto_kl_vale_uno(self):
        for clave, valor in ag.coeficientes_localizacion(1.0).items():
            self.assertAlmostEqual(valor, 1.0, places=9, msg=clave)

    def test_pizarro_descarta_el_mayor_y_el_menor(self):
        valores = sorted(ag.coeficientes_localizacion(0.65).values())
        esperado = (valores[1] + valores[2]) / 2.0
        self.assertAlmostEqual(ag.kl_pizarro(0.65), esperado, places=9)

    def test_pizarro_queda_entre_el_menor_y_el_mayor(self):
        for p in (0.2, 0.4, 0.6, 0.8):
            valores = ag.coeficientes_localizacion(p).values()
            self.assertTrue(min(valores) <= ag.kl_pizarro(p) <= max(valores))

    def test_el_kl_a_mano_manda(self):
        self.assertAlmostEqual(ag.kl_elegido(ag.MANUAL, 0.65, 0.5), 0.5, places=9)


class TestLavado(unittest.TestCase):
    def test_agua_dulce_no_pide_lavado(self):
        self.assertEqual(ag.fraccion_lavado(0.0, 4.0, ag.Sistema.GOTEO), 0.0)

    def test_el_localizado_lava_mejor_que_la_aspersion(self):
        goteo = ag.fraccion_lavado(1.0, 4.0, ag.Sistema.GOTEO)
        aspersion = ag.fraccion_lavado(1.0, 4.0, ag.Sistema.ASPERSION)
        self.assertAlmostEqual(goteo, 1.0 / 8.0, places=9)
        self.assertAlmostEqual(aspersion, 1.0 / 19.0, places=9)
        self.assertGreater(goteo, aspersion)

    def test_agua_muy_salina_no_dispara_la_fraccion_por_encima_del_90(self):
        self.assertLessEqual(ag.fraccion_lavado(20.0, 1.0, ag.Sistema.GOTEO), 0.9)


class TestGoteo(unittest.TestCase):
    def test_la_cadena_de_calculo(self):
        d = palma()
        r = ag.calcular(d)
        self.assertTrue(r.ok)
        self.assertAlmostEqual(r.etc, 4.1 * 0.95, places=6)
        self.assertAlmostEqual(r.etc_localizada, r.etc * r.kl, places=6)
        self.assertAlmostEqual(r.necesidades_netas, r.etc_localizada - 1.8, places=6)
        esperado = r.necesidades_netas / (0.9 * 0.9 * (1 - r.fraccion_lavado))
        self.assertAlmostEqual(r.necesidades_totales, esperado, places=6)

    def test_una_milimetro_es_un_litro_por_metro_cuadrado(self):
        d = palma(precipitacion_efectiva=0.0, ce_agua=0.0, eficiencia_aplicacion=1.0,
                  cu=1.0, convenio_eficiencia="ea")
        r = ag.calcular(d)
        self.assertAlmostEqual(
            r.dosis_diaria_planta, r.necesidades_totales * 9.0 * 7.8, places=6
        )

    def test_el_tiempo_de_riego_sale_de_la_dosis_y_del_caudal(self):
        d = palma()
        r = ag.calcular(d)
        self.assertAlmostEqual(r.tiempo_riego, r.dosis_por_riego / (6 * 8.0), places=6)

    def test_doblar_el_intervalo_dobla_el_tiempo_de_riego(self):
        uno = ag.calcular(palma(intervalo=1.0))
        dos = ag.calcular(palma(intervalo=2.0))
        self.assertAlmostEqual(dos.tiempo_riego, 2 * uno.tiempo_riego, places=6)

    def test_el_caudal_por_hectarea_no_depende_del_intervalo(self):
        """El caudal instantáneo lo fijan los emisores, no cada cuánto se riega."""
        uno = ag.calcular(palma(intervalo=1.0))
        tres = ag.calcular(palma(intervalo=3.0))
        self.assertAlmostEqual(uno.caudal_ha, tres.caudal_ha, places=9)

    def test_el_caudal_por_hectarea_cuadra_con_las_plantas(self):
        d = palma()
        r = ag.calcular(d)
        esperado = d.plantas_por_ha * 6 * 8.0 / 3600.0
        self.assertAlmostEqual(r.caudal_ha, esperado, places=9)

    def test_los_dos_convenios_de_eficiencia_dan_distinto(self):
        solo_ea = ag.calcular(palma(convenio_eficiencia="ea"))
        con_cu = ag.calcular(palma(convenio_eficiencia="cu_ea"))
        self.assertGreater(con_cu.necesidades_totales, solo_ea.necesidades_totales)
        self.assertAlmostEqual(
            con_cu.necesidades_totales, solo_ea.necesidades_totales / 0.9, places=6
        )

    def test_la_referencia_del_area_humedecida_cambia_el_resultado(self):
        marco = ag.calcular(palma(referencia_humedecido="marco", diametro_mojado=2.0))
        sombra = ag.calcular(palma(referencia_humedecido="sombreada", diametro_mojado=2.0))
        self.assertGreater(sombra.porcentaje_humedecido, marco.porcentaje_humedecido)
        # sobre la copa (15 m²) basta un lateral; sobre el marco (23 m²) no hay
        # emisores que valgan: la franja de 2 m por 9 m son 18 m²
        self.assertGreater(sombra.emisores_minimos, 0)
        self.assertEqual(marco.emisores_minimos, 0)

    def test_emisores_juntos_mojan_una_franja_no_la_suma_de_circulos(self):
        # 40 emisores de 1.2 m en 9 m: los círculos sumarían 45 m²; la franja, 10.8
        self.assertAlmostEqual(ag.area_mojada(9.0, 40, 1, 1.2), 1.2 * 9.0)
        # separados más que su diámetro, sí suman
        self.assertAlmostEqual(ag.area_mojada(9.0, 4, 1, 1.2), 4 * 3.14159265 * 0.36, places=4)
        # dos laterales a 2 m: dos franjas; a 0.5 m se pisan
        self.assertAlmostEqual(ag.area_mojada(9.0, 80, 2, 1.2, 2.0), 2 * 10.8)
        self.assertAlmostEqual(ag.area_mojada(9.0, 80, 2, 1.2, 0.5), (1.2 + 0.5) * 9.0)

    def test_con_dos_laterales_los_emisores_son_pares(self):
        r = ag.calcular(palma(laterales_por_fila=2, n_emisores=5, entre_laterales=2.0))
        self.assertEqual(r.caudal_planta, 6 * palma().q_emisor)
        self.assertAlmostEqual(r.separacion_emisores, 9.0 / 3)
        p = ag.parametros_de_dibujo(r)
        self.assertEqual((p["laterales_por_linea"], p["entre_laterales"]), (2, 2.0))

    def test_opciones_para_mojar_mas(self):
        d = palma(n_emisores=4, diametro_mojado=1.2)
        ops = ag.opciones_humedecido(d)
        titulos = [o.titulo for o in ops]
        self.assertEqual(titulos[0], "Lo de ahora")
        self.assertFalse(ops[0].cumple)
        uno = [o for o in ops if o.titulo.startswith("Un lateral")][0]
        dos = [o for o in ops if o.titulo.startswith("Dos laterales")][0]
        # en 9 x 7.8 con bulbos de 1.2 m un lateral no llega (10.8 de 23.2 m²)
        self.assertFalse(uno.cumple)
        self.assertIn("no llega", uno.titulo)
        # dos laterales tampoco: 21.6 m²; el emisor más ancho sí
        self.assertFalse(dos.cumple)
        ancho = [o for o in ops if o.titulo.startswith("Emisor que moje")][0]
        self.assertTrue(ancho.cumple)
        self.assertGreater(ancho.diametro_mojado, 1.2)
        # con bulbos de 2 m, dos laterales sí llegan y piden más lateral por hectárea
        ops2 = ag.opciones_humedecido(palma(n_emisores=4, diametro_mojado=2.0))
        dos2 = [o for o in ops2 if o.titulo.startswith("Dos laterales")][0]
        self.assertTrue(dos2.cumple)
        self.assertAlmostEqual(dos2.lateral_m_ha, 2 * 10000 / 7.8)
        self.assertEqual(dos2.n_emisores % 2, 0)

    def test_si_ya_cumple_no_propone_bulbo_menor_ni_titulos_falsos(self):
        # el caso del proyecto de prueba: 2 emisores a 1.5 m con bulbo de 1.4 m
        base = palma(n_emisores=2, diametro_mojado=1.4)
        d = type(base)(**{**base.__dict__, "marco_plantas": 1.5, "marco_filas": 3.5})
        ops = ag.opciones_humedecido(d)
        self.assertTrue(ops[0].cumple)
        for o in ops:
            self.assertGreaterEqual(o.diametro_mojado, 1.4 - 1e-9, o.titulo)
            if "más emisores" in o.titulo:
                self.assertGreater(o.n_emisores, ops[0].n_emisores, o.titulo)
        self.assertFalse(any(o.titulo.startswith("Emisor que moje") for o in ops))

    def test_sin_riego_localizado_no_hay_opciones(self):
        self.assertEqual(ag.opciones_humedecido(
            ag.DatosAgronomicos(sistema=ag.Sistema.ASPERSION)), [])

    def test_avisa_si_no_se_humedece_lo_suficiente(self):
        r = ag.calcular(palma(n_emisores=2, diametro_mojado=0.8))
        self.assertTrue(any("humedece" in a for a in r.alertas))

    def test_avisa_si_el_riego_no_cabe_en_la_jornada(self):
        r = ag.calcular(palma(q_emisor=0.5, n_emisores=1, jornada=8.0))
        self.assertTrue(any("jornada" in a for a in r.alertas), r.alertas)

    def test_los_turnos_reparten_la_superficie(self):
        r = ag.calcular(palma(area_total_ha=48.0))
        self.assertAlmostEqual(r.area_por_turno * r.turnos, 48.0, places=6)
        self.assertAlmostEqual(r.caudal_por_turno * r.turnos, r.caudal_total, places=6)

    def test_el_turno_pide_menos_caudal_que_regar_todo_a_la_vez(self):
        r = ag.calcular(palma(area_total_ha=50.0))
        if r.turnos > 1:
            self.assertLess(r.caudal_por_turno, r.caudal_total)

    def test_el_intervalo_maximo_sale_del_agua_util(self):
        suelo = ag.Suelo(capacidad_campo=32, punto_marchitez=18,
                         profundidad_raices=0.8, agotamiento=0.35)
        r = ag.calcular(palma(suelo=suelo))
        # en riego localizado solo cuenta el suelo mojado: LFA × P
        p = min(1.0, r.porcentaje_humedecido / 100.0)
        self.assertAlmostEqual(
            r.intervalo_maximo, suelo.lamina_neta_maxima() * p / r.necesidades_netas, places=6
        )

    def test_intervalo_maximo_de_la_uva_como_la_hoja_de_calculo(self):
        """Uva 48 ha (Excel v9): LFA 38.9 mm × P 34.3 % / Nn 4.776 = 2.79 días."""
        d = ag.DatosAgronomicos(
            sistema=ag.Sistema.GOTEO, eto=4.776, kc=1.0, marco_plantas=1.5, marco_filas=3.5,
            metodo_kl=ag.MANUAL, kl_manual=1.0, ce_agua=0.672, ce_extracto_max=2.5,
            eficiencia_aplicacion=0.9, q_emisor=1.6, n_emisores=6, diametro_mojado=0.8,
            laterales_por_fila=2, entre_laterales=0.4, intervalo=1.0, jornada=16.0,
            area_total_ha=48.0,
            suelo=ag.Suelo(capacidad_campo=20.48, punto_marchitez=8.32,
                           profundidad_raices=0.8, agotamiento=0.4))
        r = ag.calcular(d)
        self.assertAlmostEqual(r.porcentaje_humedecido, 34.29, places=1)
        self.assertAlmostEqual(r.intervalo_maximo, 2.79, places=2)
        self.assertAlmostEqual(r.necesidades_totales, 6.131, places=3)
        self.assertEqual(r.turnos, 4)

    def test_avisa_si_el_intervalo_pasa_del_que_aguanta_el_suelo(self):
        suelo = ag.Suelo(capacidad_campo=24, punto_marchitez=20,
                         profundidad_raices=0.3, agotamiento=0.3)
        r = ag.calcular(palma(suelo=suelo, intervalo=20.0))
        self.assertTrue(any("suelo" in a for a in r.alertas), r.alertas)

    def test_sin_eto_no_calcula(self):
        r = ag.calcular(palma(eto=0.0))
        self.assertFalse(r.ok)


class TestAspersion(unittest.TestCase):
    def _datos(self, **cambios):
        base = dict(
            sistema=ag.Sistema.ASPERSION, eto=5.0, kc=1.0,
            marco_aspersores=12.0, marco_lateral=12.0, q_aspersor=1440.0,
            eficiencia_aplicacion=0.75, convenio_eficiencia="ea",
            intervalo=3.0, jornada=20.0, area_total_ha=20.0, tiempo_cambio=0.5,
        )
        base.update(cambios)
        return ag.DatosAgronomicos(**base)

    def test_la_pluviometria_es_caudal_entre_marco(self):
        r = ag.calcular(self._datos())
        self.assertAlmostEqual(r.pluviometria, 1440.0 / 144.0, places=9)

    def test_no_se_aplica_coeficiente_de_localizacion(self):
        r = ag.calcular(self._datos())
        self.assertAlmostEqual(r.kl, 1.0, places=9)
        self.assertAlmostEqual(r.etc_localizada, r.etc, places=9)

    def test_el_tiempo_sale_de_la_lamina_y_la_pluviometria(self):
        r = ag.calcular(self._datos())
        self.assertAlmostEqual(r.tiempo_riego, r.lamina_por_riego / r.pluviometria, places=6)

    def test_avisa_si_la_pluviometria_pasa_de_la_infiltracion(self):
        suelo = ag.Suelo(infiltracion_basica=6.0)
        r = ag.calcular(self._datos(suelo=suelo))
        self.assertTrue(any("infiltración" in a for a in r.alertas), r.alertas)

    def test_no_avisa_si_el_suelo_infiltra_de_sobra(self):
        suelo = ag.Suelo(infiltracion_basica=40.0)
        r = ag.calcular(self._datos(suelo=suelo))
        self.assertFalse(any("infiltración" in a for a in r.alertas))

    def test_el_tiempo_de_cambio_de_postura_resta_turnos(self):
        sin_cambio = ag.calcular(self._datos(tiempo_cambio=0.0))
        con_cambio = ag.calcular(self._datos(tiempo_cambio=2.0))
        self.assertGreaterEqual(sin_cambio.turnos, con_cambio.turnos)


class TestPuenteConElDibujo(unittest.TestCase):
    def test_la_separacion_entre_emisores_reparte_el_marco(self):
        r = ag.calcular(palma(n_emisores=6, marco_plantas=9.0))
        self.assertAlmostEqual(r.separacion_emisores, 1.5, places=6)
        self.assertAlmostEqual(r.separacion_laterales, 7.8, places=6)

    def test_los_parametros_de_dibujo_son_los_tres(self):
        p = ag.parametros_de_dibujo(ag.calcular(palma()))
        self.assertEqual(
            set(p), {"q_emisor", "separacion_emisores", "separacion_laterales",
                     "laterales_por_linea", "entre_laterales"}
        )

    def test_en_aspersion_la_separacion_es_el_marco_de_aspersores(self):
        r = ag.calcular(
            ag.DatosAgronomicos(sistema=ag.Sistema.ASPERSION, eto=5.0,
                                marco_aspersores=15.0, marco_lateral=18.0)
        )
        self.assertAlmostEqual(r.separacion_emisores, 15.0, places=6)
        self.assertAlmostEqual(r.separacion_laterales, 18.0, places=6)

    def test_busca_el_emisor_mas_parecido_del_catalogo(self):
        from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto

        catalogo = catalogo_emisores_por_defecto()
        r = ag.calcular(palma(q_emisor=catalogo.emisores[0].q_nom_lh))
        self.assertIsNotNone(ag.emisor_recomendado(catalogo, r))

    def test_no_encaja_un_emisor_que_no_se_le_parece(self):
        """Mejor que elija el usuario a que el plugin ponga cualquier cosa."""
        from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto

        r = ag.calcular(palma(q_emisor=0.13))
        self.assertIsNone(ag.emisor_recomendado(catalogo_emisores_por_defecto(), r))


class TestComprobarContraLaRed(unittest.TestCase):
    """Lo que el cálculo hidráulico aporta al diseño agronómico."""

    def test_si_cuadran_lo_dice(self):
        r = ag.calcular(palma())
        necesario = r.caudal_ha * 10.0
        mensajes = ag.comprobar_contra_red(r, necesario, 10.0)
        self.assertIn("cuadran", mensajes[0])

    def test_avisa_si_la_red_entrega_de_menos(self):
        r = ag.calcular(palma())
        mensajes = ag.comprobar_contra_red(r, r.caudal_ha * 10.0 * 0.7, 10.0)
        self.assertIn("falta", mensajes[0])
        self.assertIn("30%", mensajes[0])

    def test_avisa_si_la_red_entrega_de_mas(self):
        r = ag.calcular(palma())
        mensajes = ag.comprobar_contra_red(r, r.caudal_ha * 10.0 * 1.4, 10.0)
        self.assertIn("sobra", mensajes[0])

    def test_sin_datos_no_dice_nada(self):
        self.assertEqual(ag.comprobar_contra_red(ag.calcular(palma()), 0.0, 10.0), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
