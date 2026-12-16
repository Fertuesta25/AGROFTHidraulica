"""Clima mensual de NASA POWER para cualquier punto.

Puro Python: aquí se arma la consulta y se lee la respuesta; la descarga la
hace `gis.descargas`, que usa la red de QGIS (y con ella su proxy).

**Qué se pide.** Datos de la comunidad agroclimática (AG). Sin periodo, la
climatología que NASA tiene precalculada (al escribir esto, 2001-2025); con un
periodo, la serie mensual de esos años (desde 1981), que aquí se promedia mes a
mes. Son las variables que necesita Penman-Monteith:

* T2M_MAX_AVG, T2M_MIN_AVG: el PROMEDIO de las máximas y de las mínimas
  diarias a 2 m (°C). Ojo: T2M_MAX y T2M_MIN, sin «_AVG», son la máxima y la
  mínima absolutas del mes; con ellas la amplitud térmica sale inflada y la
  ETo también (la 0.50.0 las usaba por error);
* RH2M: humedad relativa media a 2 m (%);
* WS2M: viento a 2 m (m/s), justo la altura de FAO-56;
* ALLSKY_SFC_SW_DWN: radiación solar en superficie (MJ/m²·día);
* PRECTOTCORR: lluvia corregida (mm/día), que aquí se pasa a mm/mes.

**Lo que hay que saber.** No es una estación sino una celda de reanálisis de
medio grado (unos 50 km). La respuesta dice a qué altitud está la celda; si es
muy distinta de la del sitio (en la costa al pie de los Andes pasa), las
temperaturas y la humedad son las de la celda, no las del campo, y se avisa.
"""

from __future__ import annotations

from typing import Dict, Optional
from urllib.parse import urlencode

from . import clima_importar as ci

URL_BASE = "https://power.larc.nasa.gov/api/temporal/climatology/point"
URL_MENSUAL = "https://power.larc.nasa.gov/api/temporal/monthly/point"
#: el primer año de la serie mensual
PRIMER_ANIO = 1981
#: variable de NASA POWER -> columna del clima
VARIABLES = {
    "T2M_MAX_AVG": ci.T_MAX,
    "T2M_MIN_AVG": ci.T_MIN,
    "RH2M": ci.HR,
    "WS2M": ci.VIENTO,
    "ALLSKY_SFC_SW_DWN": ci.RAD,
    "PRECTOTCORR": ci.LLUVIA,
}
MESES_POWER = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
               "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
DIAS_MES = (31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
#: diferencia de altitud entre la celda y el sitio a partir de la cual se avisa
AVISO_ALTITUD_M = 300.0


def _consulta(latitud: float, longitud: float) -> Dict[str, str]:
    if not -90.0 <= latitud <= 90.0 or not -180.0 <= longitud <= 180.0:
        raise ValueError(f"Coordenadas fuera de rango: {latitud}, {longitud}.")
    return {
        "parameters": ",".join(VARIABLES),
        "community": "AG",
        "longitude": f"{longitud:.4f}",
        "latitude": f"{latitud:.4f}",
        "format": "JSON",
    }


def url_climatologia(latitud: float, longitud: float) -> str:
    """La consulta de la climatología mensual de un punto (grados, WGS84)."""
    return URL_BASE + "?" + urlencode(_consulta(latitud, longitud), safe=",")


def url_mensual(latitud: float, longitud: float, inicio: int, fin: int) -> str:
    """La serie mensual de `inicio` a `fin` (años, ambos incluidos)."""
    if inicio > fin:
        inicio, fin = fin, inicio
    if inicio < PRIMER_ANIO:
        raise ValueError(f"NASA POWER tiene datos mensuales desde {PRIMER_ANIO}.")
    consulta = _consulta(latitud, longitud)
    consulta["start"], consulta["end"] = str(int(inicio)), str(int(fin))
    return URL_MENSUAL + "?" + urlencode(consulta, safe=",")


def url(latitud: float, longitud: float, inicio: Optional[int] = None,
        fin: Optional[int] = None) -> str:
    """Climatología precalculada, o la serie de un periodo si se da."""
    if inicio and fin:
        return url_mensual(latitud, longitud, inicio, fin)
    return url_climatologia(latitud, longitud)


def leer_respuesta(datos: Dict, altitud_sitio: Optional[float] = None) -> ci.TablaClima:
    """La respuesta JSON de NASA POWER como una tabla de doce meses."""
    tabla = ci.TablaClima(fuente="NASA POWER", unidad_viento=ci.VIENTO_MS)
    if not isinstance(datos, dict):
        tabla.avisos.append("La respuesta de NASA POWER no se entiende.")
        return tabla
    parametros = ((datos.get("properties") or {}).get("parameter")) or {}
    if not parametros:
        errores = datos.get("errors") or datos.get("messages") or []
        if isinstance(errores, (str, dict)):
            errores = [errores]
        detalle = " ".join(str(e) for e in errores)
        tabla.avisos.append(("NASA POWER no devolvió datos. " + detalle).strip())
        return tabla
    relleno = float((datos.get("header") or {}).get("fill_value", -999.0))
    anios = set()
    for variable, columna in VARIABLES.items():
        serie = parametros.get(variable) or {}
        por_mes: Dict[int, list] = {}
        for clave, valor in serie.items():
            mes = _mes_de_clave(str(clave))
            if mes is None:
                continue                      # ANN o «AAAA13»: el anual
            try:
                valor = float(valor)
            except (TypeError, ValueError):
                continue
            if valor <= relleno + 1e-9 or valor == -999.0:
                continue
            por_mes.setdefault(mes, []).append(valor)
            if len(str(clave)) == 6:
                anios.add(str(clave)[:4])
        for mes, valores in por_mes.items():
            valor = sum(valores) / len(valores)
            if columna == ci.LLUVIA:
                valor = valor * DIAS_MES[mes]          # mm/día -> mm/mes
            tabla.valores[(mes, columna)] = round(valor, 2)
    tabla.columnas = [c for c in (ci.T_MAX, ci.T_MIN, ci.HR, ci.VIENTO, ci.RAD, ci.LLUVIA)
                      if any(k[1] == c for k in tabla.valores)]

    coords = (datos.get("geometry") or {}).get("coordinates") or []
    if len(coords) >= 2:
        tabla.longitud, tabla.latitud = float(coords[0]), float(coords[1])
    cabecera = datos.get("header") or {}
    if anios:
        periodo = f"{min(anios)}-{max(anios)}"
    else:
        periodo = _periodo(cabecera.get("range") or "")
    if periodo:
        tabla.fuente += f" ({periodo})"
        tabla.avisos.append(f"Promedio de {periodo}.")
    if len(coords) >= 3 and coords[2] is not None:
        celda = float(coords[2])
        if altitud_sitio is not None and abs(celda - altitud_sitio) >= AVISO_ALTITUD_M:
            tabla.avisos.append(
                f"La celda de NASA POWER (unos 50 km) está a {celda:.0f} m y el sitio a "
                f"{altitud_sitio:.0f} m: las temperaturas y la humedad son las de la "
                "celda. Compárelas con una estación cercana antes de diseñar con ellas.")
        else:
            tabla.avisos.append(f"Altitud de la celda: {celda:.0f} m.")
    if tabla.meses < 12:
        tabla.avisos.append(f"Solo llegaron {tabla.meses} meses.")
    return tabla


def _mes_de_clave(clave: str) -> Optional[int]:
    """0..11 de «JAN» o de «201503»; None para el anual («ANN», «201513»)."""
    if clave in MESES_POWER:
        return MESES_POWER.index(clave)
    if len(clave) == 6 and clave.isdigit():
        mes = int(clave[4:])
        return mes - 1 if 1 <= mes <= 12 else None
    return None


def _periodo(rango: str) -> str:
    """«... (January 2001 - December 2025)» -> «2001-2025»."""
    import re

    anios = re.findall(r"(?:19|20)\d\d", rango or "")
    if len(anios) >= 2:
        return f"{anios[0]}-{anios[-1]}"
    return ""
