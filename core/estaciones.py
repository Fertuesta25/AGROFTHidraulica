"""Biblioteca de estaciones de CLIMWAT y comparación de fuentes de clima.

Puro Python.

**La biblioteca** es una carpeta con los archivos que exporta CLIMWAT 2.0 para
CROPWAT (.pen o .pem de clima, y su .cli o .cro de lluvia al lado). De cada
archivo de clima basta la cabecera para saber dónde está la estación:
«"Location 9","LA-MOLINA",251,-12.08,"N.L.",-76.95," 01"». Se ordenan por
distancia al punto del proyecto y se dice cuánto cambia la altitud, que en
relieve fuerte pesa tanto como la distancia.

**La comparación** pone lado a lado la ETo y la lluvia de varias fuentes para
el mismo sitio, calculando la ETo de cada una con el MISMO método, para que
las diferencias sean de los datos y no del cálculo.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from . import clima_importar as ci
from . import eto as eto_mod


@dataclass
class Estacion:
    nombre: str
    ruta: str
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    altitud: Optional[float] = None
    #: «plugin» para las que vienen con el plugin, «suya» para las de su carpeta
    origen: str = ""
    #: avisos de datos dudosos (viento imposible, humedad fuera de rango…)
    dudas: List[str] = field(default_factory=list)
    #: rellenadas por `ordenar`
    distancia_km: Optional[float] = None
    desnivel_m: Optional[float] = None
    tiene_lluvia: bool = False


def leer_estacion(ruta: str) -> Optional[Estacion]:
    """La estación de un archivo de clima de CLIMWAT, o None si no lo es."""
    try:
        texto = ci._leer_texto_de(ruta)
    except (OSError, ValueError):
        return None
    if not ci.es_cropwat(texto):
        return None
    tabla = ci.leer_cropwat(texto)
    if ci.T_MAX not in tabla.columnas:
        return None                     # es uno de lluvia
    nombre = tabla.fuente.split("·", 1)[-1].strip() if "·" in tabla.fuente else \
        os.path.splitext(os.path.basename(ruta))[0]
    return Estacion(nombre=nombre, ruta=ruta, latitud=tabla.latitud,
                    longitud=tabla.longitud, altitud=tabla.altitud,
                    tiene_lluvia=ci._hermano(ruta, ci.EXT_LLUVIA_CROPWAT) is not None,
                    dudas=ci.dudas(tabla))


def buscar(carpeta: str) -> List[Estacion]:
    """Las estaciones de una carpeta (y sus subcarpetas)."""
    salida: List[Estacion] = []
    if not carpeta or not os.path.isdir(carpeta):
        return salida
    for raiz, _dirs, archivos in os.walk(carpeta):
        for nombre in sorted(archivos):
            if os.path.splitext(nombre)[1].lower() in ci.EXT_CLIMA_CROPWAT:
                e = leer_estacion(os.path.join(raiz, nombre))
                if e is not None:
                    salida.append(e)
    return salida


#: las estaciones de CLIMWAT 2.0 de Perú que trae el plugin
CARPETA_DEL_PLUGIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                  "datos", "climwat_peru")


def biblioteca(carpeta_propia: str = "", con_las_del_plugin: bool = True) -> List[Estacion]:
    """Las del plugin y las de la carpeta del usuario; si se repite un nombre, la suya."""
    propias = buscar(carpeta_propia) if carpeta_propia else []
    for e in propias:
        e.origen = "suya"
    nombres = {e.nombre.upper() for e in propias}
    del_plugin = []
    if con_las_del_plugin and os.path.normcase(os.path.abspath(carpeta_propia or "")) != \
            os.path.normcase(os.path.abspath(CARPETA_DEL_PLUGIN)):
        for e in buscar(CARPETA_DEL_PLUGIN):
            if e.nombre.upper() not in nombres:
                e.origen = "plugin"
                del_plugin.append(e)
    return propias + del_plugin


def distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia sobre la esfera (haversine), en km."""
    r = 6371.0
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = f2 - f1, math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def ordenar(estaciones: Sequence[Estacion], latitud: float, longitud: float,
            altitud: Optional[float] = None) -> List[Estacion]:
    """Las estaciones de la más cercana a la más lejana, con distancia y desnivel."""
    for e in estaciones:
        if e.latitud is not None and e.longitud is not None:
            e.distancia_km = distancia_km(latitud, longitud, e.latitud, e.longitud)
        if altitud is not None and e.altitud is not None:
            e.desnivel_m = e.altitud - altitud
    return sorted(estaciones, key=lambda e: (e.distancia_km is None,
                                             e.distancia_km or 0.0, e.nombre))


# ---------------------------------------------------------------------------
# Comparar fuentes
# ---------------------------------------------------------------------------


@dataclass
class Fuente:
    """Una columna de la comparación: su nombre, su tabla y lo que sale de ella."""

    nombre: str
    tabla: ci.TablaClima
    eto: List[Optional[float]] = field(default_factory=list)      # mm/día
    lluvia: List[Optional[float]] = field(default_factory=list)   # mm/mes
    como: str = ""         # «calculada (Penman-Monteith)» o «la del archivo»

    def media_eto(self) -> Optional[float]:
        valores = [v for v in self.eto if v is not None]
        return sum(valores) / len(valores) if len(valores) == 12 else None

    def lluvia_anual(self) -> Optional[float]:
        valores = [v for v in self.lluvia if v is not None]
        return sum(valores) if len(valores) == 12 else None


def serie_de_tabla(tabla: ci.TablaClima, metodo: str, latitud: float,
                   altitud: float) -> eto_mod.SerieMensual:
    """La tabla leída como serie mensual, con el viento en m/s."""
    factor = ci.FACTOR_VIENTO.get(tabla.unidad_viento, 1.0)
    serie = eto_mod.SerieMensual(metodo=metodo, latitud=latitud, altitud=altitud)
    for i, mes in enumerate(serie.meses):
        mes.t_max = tabla.valor(i, ci.T_MAX)
        mes.t_min = tabla.valor(i, ci.T_MIN)
        mes.hr_media = tabla.valor(i, ci.HR)
        v = tabla.valor(i, ci.VIENTO)
        mes.viento = None if v is None else v * factor
        mes.insolacion = tabla.valor(i, ci.SOL)
        mes.rs = tabla.valor(i, ci.RAD)
        mes.eto = tabla.valor(i, ci.ETO)
        mes.precipitacion = tabla.valor(i, ci.LLUVIA)
    return serie


def fuente(nombre: str, tabla: ci.TablaClima, metodo: str, latitud: float,
           altitud: float) -> Fuente:
    """Calcula la ETo de `tabla` con `metodo`; si no se puede, usa la que traiga.

    La latitud y la altitud son las del SITIO, no las de la fuente: lo que se
    quiere saber es qué ETo saldría allí con cada juego de datos.
    """
    f = Fuente(nombre=nombre, tabla=tabla)
    f.lluvia = [tabla.valor(i, ci.LLUVIA) for i in range(12)]
    if metodo != "manual" and {ci.T_MAX, ci.T_MIN} <= set(tabla.columnas):
        usar = metodo
        tiene_radiacion = ci.RAD in tabla.columnas or ci.SOL in tabla.columnas
        if metodo in eto_mod.METODOS_PENMAN and not tiene_radiacion:
            usar = "hargreaves"
        f.eto = serie_de_tabla(tabla, usar, latitud, altitud).eto_mensual()
        if None not in f.eto:
            f.como = {"hargreaves": "Hargreaves", "penman": "Penman-Monteith FAO-56",
                      eto_mod.PENMAN_CROPWAT: "Penman-Monteith como CROPWAT"}.get(usar, usar)
            return f
    f.eto = [tabla.valor(i, ci.ETO) for i in range(12)]
    f.como = "la del archivo" if None not in f.eto else "sin ETo"
    return f


def resumen(fuentes: Sequence[Fuente]) -> List[str]:
    """Frases que dicen cuánto se separan las fuentes, mes a mes."""
    validas = [f for f in fuentes if f.media_eto() is not None]
    if len(validas) < 2:
        return []
    textos = []
    medias = [(f.media_eto(), f.nombre) for f in validas]
    alta, baja = max(medias), min(medias)
    if baja[0] > 0:
        textos.append(f"La ETo media va de {baja[0]:.2f} mm/d ({baja[1]}) a {alta[0]:.2f} "
                      f"({alta[1]}): {100 * (alta[0] - baja[0]) / baja[0]:.0f} % de diferencia.")
    peor_mes, peor = None, 0.0
    for i in range(12):
        vals = [f.eto[i] for f in validas if f.eto[i] is not None]
        if len(vals) >= 2 and min(vals) > 0:
            dif = (max(vals) - min(vals)) / min(vals)
            if dif > peor:
                peor_mes, peor = i, dif
    if peor_mes is not None and peor > 0.15:
        textos.append(f"El mes en que más se separan es {eto_mod.MESES[peor_mes]} "
                      f"({100 * peor:.0f} %).")
    return textos
