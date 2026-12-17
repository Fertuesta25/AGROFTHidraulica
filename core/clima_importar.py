"""Traer el clima mensual de CROPWAT, de Excel o de un CSV.

Puro Python: no importa nada de QGIS (el .xlsx se lee con zipfile y xml).

**Qué se reconoce.** Una tabla de doce meses, con o sin la fila de títulos,
con o sin la de unidades, con o sin la columna de los meses y con la fila del
promedio o sin ella. Los títulos se reconocen en inglés (los de CROPWAT:
«Min Temp», «Max Temp», «Humidity», «Wind», «Sun», «Rad», «ETo», «Rain»,
«Eff rain») y en castellano («T mín», «T máx», «HR», «Viento», «Insolación»,
«Lluvia», «Precipitación», «Kc»). Los números pueden traer coma decimal.

**Unidades.** El viento puede venir en m/s, km/día (lo de CROPWAT) o km/h; la
insolación en horas o en % del día. Si la tabla trae la fila de unidades, se
toman de ahí; si no, el viento se adivina por su tamaño: nadie mide 173 m/s.

**Sin títulos.** Si son siete u ocho números por fila se toma el orden de la
pantalla «Monthly ETo Penman-Monteith» de CROPWAT (mín, máx, humedad, viento,
sol, radiación, ETo); si no, el de las columnas que se ven en la tabla.

**Archivos de CLIMWAT y CROPWAT.** CLIMWAT 2.0 exporta por estación dos
archivos de texto que lee CROPWAT. El de clima (.pen o .pem) trae una
cabecera entre comillas (estación, altitud, latitud, longitud) y doce filas
con T máx, T mín, humedad (%), viento (km/día), insolación (h), radiación
(MJ/m²·día) y ETo (mm/día). El de lluvia (.cli o .cro) trae doce filas con
ETo (mm/día), lluvia y lluvia efectiva (mm/mes). Al abrir uno se busca el otro
con el mismo nombre al lado y se juntan.

**Climate Engine.** Su CSV trae una fila de títulos como «(mm) Precipitation
(TerraClimate), -79.2135E,-7.6989N ,Jan 1958 to Dec 1958» y luego una fila por
fecha. Se suma cada mes (por si la serie es diaria) y se promedian los años: la
lluvia queda en mm/mes y la ETo, que viene como total del mes, en mm/día.
"""

from __future__ import annotations

import html
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .unidades import leer_numero

# columnas canónicas
T_MAX, T_MIN, HR, VIENTO, SOL, RAD, ETO, LLUVIA, LLUVIA_EF, KC = (
    "tmax", "tmin", "hr", "viento", "sol", "rad", "eto", "lluvia", "lluvia_ef", "kc")

#: Orden de la pantalla de Penman-Monteith de CROPWAT, sin la columna del mes.
ORDEN_CROPWAT = (T_MIN, T_MAX, HR, VIENTO, SOL, RAD, ETO)

VIENTO_MS, VIENTO_KMDIA, VIENTO_KMH = "m/s", "km/día", "km/h"
#: A m/s, que es lo que pide Penman-Monteith.
FACTOR_VIENTO = {VIENTO_MS: 1.0, VIENTO_KMDIA: 1.0 / 86.4, VIENTO_KMH: 1.0 / 3.6}

MESES_TEXTO = (
    ("ene", "jan"), ("feb",), ("mar",), ("abr", "apr"), ("may",), ("jun",),
    ("jul",), ("ago", "aug"), ("set", "sep"), ("oct",), ("nov",), ("dic", "dec"),
)


def _llano(texto: str) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.strip().lower())


def columna_de(titulo: str) -> Optional[str]:
    """La columna canónica de un título, o None si no se reconoce."""
    t = _llano(titulo)
    if not t:
        return None
    if "eff" in t or "efectiva" in t:
        return LLUVIA_EF
    if t.startswith("kc"):
        return KC
    if "eto" in t or "evapotransp" in t:
        return ETO
    if "min" in t and ("temp" in t or t.startswith("t")):
        return T_MIN
    if "max" in t and ("temp" in t or t.startswith("t")):
        return T_MAX
    if "humid" in t or t.startswith("hr") or "humedad" in t:
        return HR
    if "wind" in t or "viento" in t:
        return VIENTO
    if "sun" in t or "insol" in t or "sol" in t:
        return SOL
    if t.startswith("rad"):
        return RAD
    if "rain" in t or "lluvia" in t or "precip" in t:
        return LLUVIA
    return None


def mes_de(texto: str) -> Optional[int]:
    """Índice 0..11 del mes escrito, en inglés o castellano, o del número."""
    t = _llano(texto)
    if not t:
        return None
    for i, prefijos in enumerate(MESES_TEXTO):
        if any(t.startswith(p) for p in prefijos):
            return i
    try:
        n = int(float(t.replace(",", ".")))
        if 1 <= n <= 12 and re.fullmatch(r"\d{1,2}(\.0+)?", t.replace(",", ".")):
            return n - 1
    except ValueError:
        pass
    return None


def _numero(texto) -> Optional[float]:
    if texto is None:
        return None
    if isinstance(texto, (int, float)):
        return float(texto)
    try:
        return leer_numero(str(texto))
    except ValueError:
        return None


@dataclass
class TablaClima:
    """Los doce meses leídos, por columna canónica."""

    valores: Dict[Tuple[int, str], float] = field(default_factory=dict)
    columnas: List[str] = field(default_factory=list)
    unidad_viento: str = VIENTO_MS
    sol_en_porcentaje: bool = False
    latitud: Optional[float] = None
    altitud: Optional[float] = None
    longitud: Optional[float] = None
    #: De dónde salió: «CLIMWAT · LA-MOLINA», «Climate Engine · TerraClimate»…
    fuente: str = ""
    avisos: List[str] = field(default_factory=list)

    def valor(self, mes: int, columna: str) -> Optional[float]:
        return self.valores.get((mes, columna))

    @property
    def meses(self) -> int:
        return len({m for m, _c in self.valores})

    def metodo_sugerido(self) -> str:
        tiene = set(self.columnas)
        if {T_MAX, T_MIN, HR, VIENTO} <= tiene and (SOL in tiene or RAD in tiene):
            return "penman"
        if {T_MAX, T_MIN} <= tiene:
            return "hargreaves"
        return "manual"


def filas_de_texto(texto: str) -> List[List[str]]:
    """Filas y celdas de un texto pegado: tabulador, punto y coma o espacios."""
    filas = []
    for linea in (texto or "").splitlines():
        if not linea.strip():
            continue
        if "\t" in linea:
            celdas = linea.split("\t")
        elif ";" in linea:
            celdas = linea.split(";")
        elif linea.count(",") >= 2 and not re.search(r"\d,\d", linea):
            celdas = linea.split(",")
        else:
            # columnas separadas por dos o más espacios: así se copian las
            # tablas de texto; un solo espacio separa palabras de un título
            celdas = re.split(r"\s{2,}", linea.strip())
            if len(celdas) == 1:
                celdas = linea.split()
        filas.append([c.strip() for c in celdas])
    return filas


def _unidad_viento(texto: str) -> Optional[str]:
    t = _llano(texto).replace(" ", "")
    if "km/d" in t or "kmd" in t or "km/dia" in t or "km/day" in t:
        return VIENTO_KMDIA
    if "km/h" in t:
        return VIENTO_KMH
    if "m/s" in t:
        return VIENTO_MS
    return None


def leer(filas: Sequence[Sequence], columnas_vistas: Sequence[str] = ()) -> TablaClima:
    """Interpreta filas (de texto pegado o de una hoja de cálculo)."""
    tabla = TablaClima()
    filas = [[("" if c is None else c) for c in f] for f in filas if any(
        str(c).strip() for c in f if c is not None)]
    texto_entero = " ".join(str(c) for f in filas for c in f)
    m = re.search(r"latitud[e]?\s*[:=]?\s*(-?[\d.,]+)\s*°?\s*([NSns])?", _llano(texto_entero))
    if m:
        lat = _numero(m.group(1))
        if lat is not None:
            tabla.latitud = -abs(lat) if (m.group(2) or "").lower() == "s" else lat
    m = re.search(r"altitud[e]?\s*[:=]?\s*([\d.,]+)", _llano(texto_entero))
    if m:
        tabla.altitud = _numero(m.group(1))

    # --- la fila de títulos y la de unidades ----------------------------------
    cabecera: Optional[List[Optional[str]]] = None
    i_cab = -1
    for i, f in enumerate(filas):
        reconocidas = [columna_de(str(c)) for c in f]
        if sum(1 for r in reconocidas if r) >= 2:
            cabecera, i_cab = reconocidas, i
            break
    if cabecera is not None:
        for f in filas[i_cab:i_cab + 3]:
            for c, celda in zip(cabecera, f):
                if c == VIENTO and _unidad_viento(str(celda)):
                    tabla.unidad_viento = _unidad_viento(str(celda))
                if c == SOL and "%" in str(celda):
                    tabla.sol_en_porcentaje = True

    # --- las filas de datos ---------------------------------------------------
    datos: List[Tuple[Optional[int], List[Optional[float]], List]] = []
    con_columna_mes = False
    for i, f in enumerate(filas):
        if i <= i_cab:
            continue
        primera = str(f[0]) if f else ""
        mes = mes_de(primera)
        if _llano(primera).startswith(("average", "promedio", "total", "media", "suma")):
            continue
        numeros = [_numero(c) for c in f]
        if mes is not None and not re.fullmatch(r"\s*\d+([.,]\d+)?\s*", primera):
            cuerpo = numeros[1:]
            celdas = f[1:]
            con_columna_mes = True
        else:
            mes = None
            cuerpo = numeros
            celdas = f
        if sum(1 for n in cuerpo if n is not None) == 0:
            continue
        datos.append((mes, cuerpo, celdas))
    if not datos:
        tabla.avisos.append("No se encontró ninguna fila con números.")
        return tabla
    if all(mes is None for mes, _c, _x in datos):
        datos = [(k, c, x) for k, (_m, c, x) in enumerate(datos[:12])]
    datos = [(m, c, x) for m, c, x in datos if m is not None]

    # --- qué columna es cada número -------------------------------------------
    if cabecera is not None:
        nombres = list(cabecera)
        # la columna del mes se quitó de los datos: se quita también del título
        if nombres and nombres[0] is None and (
                con_columna_mes or len(nombres) > max(len(c) for _m, c, _x in datos)):
            nombres = nombres[1:]
    else:
        ancho = max(len(c) for _m, c, _x in datos)
        if ancho in (7, 8):
            nombres = list(ORDEN_CROPWAT) + [None] * (ancho - 7)
            tabla.avisos.append("Sin títulos: se tomó el orden de CROPWAT (mín, máx, "
                                "humedad, viento, sol, radiación, ETo).")
        else:
            nombres = [columna_de(c) for c in columnas_vistas][:ancho]
            tabla.avisos.append("Sin títulos: se tomó el orden de las columnas de la tabla.")
    for mes, cuerpo, _celdas in datos:
        for nombre, valor in zip(nombres, cuerpo):
            if nombre is not None and valor is not None:
                tabla.valores[(mes, nombre)] = valor
    tabla.columnas = [n for n in dict.fromkeys(nombres) if n is not None
                      and any(k[1] == n for k in tabla.valores)]

    # --- el viento por su tamaño, si no dijo la unidad -------------------------
    vientos = [v for (m, c), v in tabla.valores.items() if c == VIENTO]
    if vientos and cabecera is not None and not any(
            _unidad_viento(str(c)) for f in filas[i_cab:i_cab + 3] for c in f):
        tabla.unidad_viento = VIENTO_KMDIA if max(vientos) > 30 else VIENTO_MS
    elif vientos and cabecera is None:
        tabla.unidad_viento = VIENTO_KMDIA if max(vientos) > 30 else VIENTO_MS
    if tabla.meses < 12:
        tabla.avisos.append(f"Solo se encontraron {tabla.meses} meses.")
    return tabla


def sol_en_horas(tabla: TablaClima, latitud: float) -> None:
    """Pasa la insolación de % del día a horas, con N de FAO-56 (ec. 34)."""
    if not tabla.sol_en_porcentaje:
        return
    from .eto import DIA_MEDIO, horas_de_sol

    for (mes, col), v in list(tabla.valores.items()):
        if col == SOL:
            tabla.valores[(mes, col)] = round(v / 100.0 * horas_de_sol(latitud, DIA_MEDIO[mes]), 2)
    tabla.sol_en_porcentaje = False


def leer_texto(texto: str, columnas_vistas: Sequence[str] = ()) -> TablaClima:
    return leer(filas_de_texto(texto), columnas_vistas)


# ---------------------------------------------------------------------------
# .xlsx sin dependencias
# ---------------------------------------------------------------------------

# Sin analizador de XML: el .xlsx se lee con expresiones regulares sobre las
# pocas etiquetas que hacen falta (celdas, filas, hojas y textos compartidos).
# Así no hay entidades externas ni expansiones que procesar (0.135.1), y lo
# que no se entiende simplemente no se lee.

def _etiquetas(xml: str, nombre: str):
    """[(atributos, contenido)] de cada <nombre ...> del texto, con o sin prefijo."""
    patron = re.compile(
        r"<(?:\w+:)?" + nombre + r"\b([^>]*?)(?:/>|>(.*?)</(?:\w+:)?" + nombre + r"\s*>)",
        re.DOTALL)
    return [(m.group(1) or "", m.group(2) or "") for m in patron.finditer(xml)]


def _atributos(texto: str) -> Dict[str, str]:
    """{nombre local: valor}; «r:id» queda también como «r:id»."""
    salida: Dict[str, str] = {}
    for m in re.finditer(r'([\w:.-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', texto):
        valor = html.unescape(m.group(2) if m.group(2) is not None else m.group(3))
        salida[m.group(1)] = valor
        salida.setdefault(m.group(1).split(":")[-1], valor)
    return salida


def _textos(xml: str) -> str:
    return "".join(html.unescape(c) for _a, c in _etiquetas(xml, "t"))


def _xml(z: zipfile.ZipFile, ruta: str) -> str:
    return z.read(ruta).decode("utf-8", errors="replace")


def _col_indice(ref: str) -> int:
    letras = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letras:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def hojas_xlsx(ruta: str) -> List[Tuple[str, List[List]]]:
    """[(nombre de la hoja, filas)] de un .xlsx, con valores (no fórmulas)."""
    with zipfile.ZipFile(ruta) as z:
        nombres = z.namelist()
        compartidas: List[str] = []
        if "xl/sharedStrings.xml" in nombres:
            compartidas = [_textos(c) for _a, c in _etiquetas(_xml(z, "xl/sharedStrings.xml"), "si")]
        libro = _xml(z, "xl/workbook.xml")
        rels = _xml(z, "xl/_rels/workbook.xml.rels")
        destino = {}
        for a, _c in _etiquetas(rels, "Relationship"):
            at = _atributos(a)
            destino[at.get("Id")] = at.get("Target", "")
        salida = []
        for a, _c in _etiquetas(libro, "sheet"):
            at = _atributos(a)
            rid = next((v for k, v in at.items() if ":" in k and k.split(":")[-1] == "id"), None)
            ruta_hoja = (destino.get(rid) or "").lstrip("/")
            if not ruta_hoja.startswith("xl/"):
                ruta_hoja = "xl/" + ruta_hoja
            if ruta_hoja not in nombres:
                continue
            filas: List[List] = []
            for _af, contenido_fila in _etiquetas(_xml(z, ruta_hoja), "row"):
                celdas: Dict[int, object] = {}
                for ac, contenido in _etiquetas(contenido_fila, "c"):
                    atc = _atributos(ac)
                    tipo = atc.get("t")
                    v = _etiquetas(contenido, "v")
                    valor = html.unescape(v[0][1]) if v else None
                    if tipo == "inlineStr":
                        texto = _textos(contenido)
                    elif valor is None:
                        continue
                    elif tipo == "s":
                        texto = compartidas[int(valor)]
                    elif tipo in ("str", "b", "e"):
                        texto = valor
                    else:
                        try:
                            texto = float(valor)
                        except (TypeError, ValueError):
                            texto = valor
                    celdas[_col_indice(atc.get("r", "A1"))] = texto
                if celdas:
                    filas.append([celdas.get(i, "") for i in range(max(celdas) + 1)])
            salida.append((at.get("name", ""), filas))
        return salida


# ---------------------------------------------------------------------------
# CLIMWAT / CROPWAT: .pen, .pem, .cli, .cro
# ---------------------------------------------------------------------------

EXT_CLIMA_CROPWAT = (".pen", ".pem")
EXT_LLUVIA_CROPWAT = (".cli", ".cro")
#: Orden de las columnas del archivo de clima de CROPWAT (no el de su pantalla).
ORDEN_PEN = (T_MAX, T_MIN, HR, VIENTO, SOL, RAD, ETO)
ORDEN_CLI = (ETO, LLUVIA, LLUVIA_EF)


def _campos_cabecera(linea: str) -> List[str]:
    """Los campos de la cabecera: «"Location 9","LA-MOLINA",251,-12.08,...»."""
    return [c.strip().strip('"').strip() for c in re.findall(r'"[^"]*"|[^,]+', linea)]


def _filas_numericas(lineas: Sequence[str], ancho: int) -> List[List[float]]:
    filas = []
    for linea in lineas:
        numeros = []
        for trozo in linea.replace("\t", " ").split():
            # CLIMWAT escribe a veces el separador de miles: «1.296.0» es 1296.0
            if re.fullmatch(r"-?\d{1,3}(\.\d{3})+\.\d+", trozo):
                partes = trozo.rsplit(".", 1)
                trozo = partes[0].replace(".", "") + "." + partes[1]
            n = _numero(trozo)
            if n is None:
                break
            numeros.append(n)
        if len(numeros) >= ancho:
            filas.append(numeros[:ancho])
    return filas


def _lineas_utiles(texto: str) -> List[str]:
    return [lin for lin in (texto or "").replace("\ufeff", "").splitlines() if lin.strip()]


def es_cropwat(texto: str) -> bool:
    """¿Cabecera entre comillas y doce filas de números, como los de CROPWAT?"""
    lineas = _lineas_utiles(texto)
    return (len(lineas) >= 13 and lineas[0].lstrip().startswith('"')
            and len(_filas_numericas(lineas[1:], 3)) >= 12)


def leer_cropwat(texto: str) -> TablaClima:
    """Un archivo de clima (7 columnas) o de lluvia (3 columnas) de CROPWAT."""
    lineas = _lineas_utiles(texto)
    tabla = TablaClima()
    if not lineas:
        tabla.avisos.append("El archivo está vacío.")
        return tabla
    cabecera = _campos_cabecera(lineas[0])
    clima = _filas_numericas(lineas[1:], 7)
    if len(clima) >= 12:
        orden, filas = ORDEN_PEN, clima[:12]
        # "Location 9","LA-MOLINA",251,-12.08,"N.L.",-76.95," 01"
        nombre = cabecera[1] if len(cabecera) > 1 else ""
        numeros = [_numero(c) for c in cabecera[2:]]
        if len(numeros) >= 2 and numeros[0] is not None:
            tabla.altitud = numeros[0]
        if len(numeros) >= 2 and numeros[1] is not None:
            lat = numeros[1]
            rotulo = cabecera[4].upper() if len(cabecera) > 4 else ""
            # el número manda; el rótulo solo si el número vino sin signo
            if lat > 0 and rotulo.startswith("S"):
                lat = -lat
            tabla.latitud = lat
        if len(numeros) >= 4 and numeros[3] is not None:
            tabla.longitud = numeros[3]
        tabla.unidad_viento = VIENTO_KMDIA
    else:
        orden, filas = ORDEN_CLI, _filas_numericas(lineas[1:], 3)[:12]
        nombre = cabecera[0] if cabecera else ""
    for mes, fila in enumerate(filas):
        for columna, valor in zip(orden, fila):
            tabla.valores[(mes, columna)] = valor
    tabla.columnas = [c for c in orden if any(k[1] == c for k in tabla.valores)]
    tabla.fuente = f"CLIMWAT · {nombre}" if nombre else "CLIMWAT"
    tabla.avisos.extend(dudas(tabla))
    if tabla.meses < 12:
        tabla.avisos.append(f"Solo se encontraron {tabla.meses} meses.")
    return tabla


#: por encima de esto, un viento medio mensual a 2 m es casi seguro un error
VIENTO_DUDOSO_MS = 10.0


def dudas(tabla: TablaClima) -> List[str]:
    """Valores que no pueden ser de un promedio mensual: mejor decirlo que diseñar con ellos.

    Pasa en la base de CLIMWAT: Cajamarca trae entre 1296 y 2678 km/día de
    viento (15 a 31 m/s), y su propia ETo sale de 6 mm/d en invierno por eso.
    """
    textos = []
    factor = FACTOR_VIENTO.get(tabla.unidad_viento, 1.0)
    vientos = [v * factor for (m, c), v in tabla.valores.items() if c == VIENTO]
    if vientos and max(vientos) > VIENTO_DUDOSO_MS:
        textos.append(f"Ojo: el viento llega a {max(vientos):.0f} m/s de media mensual, un "
                      "valor que no es creíble; la ETo con Penman-Monteith saldrá muy alta. "
                      "Cámbielo por el de una estación vecina o use Hargreaves.")
    hrs = [v for (m, c), v in tabla.valores.items() if c == HR]
    if hrs and (max(hrs) > 100 or min(hrs) < 5):
        textos.append("Ojo: hay humedades fuera de 5-100 %.")
    for m in range(12):
        tx, tn = tabla.valores.get((m, T_MAX)), tabla.valores.get((m, T_MIN))
        if tx is not None and tn is not None and tx < tn:
            textos.append("Ojo: en algún mes la T máx es menor que la mínima.")
            break
    return textos


def juntar(base: TablaClima, otra: TablaClima, columnas: Sequence[str]) -> None:
    """Pone en `base` las `columnas` de `otra` que a `base` le falten."""
    for (mes, col), valor in otra.valores.items():
        if col in columnas and (mes, col) not in base.valores:
            base.valores[(mes, col)] = valor
    for col in columnas:
        if col not in base.columnas and any(k[1] == col for k in base.valores):
            base.columnas.append(col)


def _hermano(ruta: str, extensiones: Sequence[str]) -> Optional[str]:
    """El archivo con el mismo nombre y otra extensión, si está al lado."""
    import os

    raiz, _ext = os.path.splitext(ruta)
    carpeta = os.path.dirname(ruta) or "."
    base = os.path.basename(raiz).lower()
    try:
        nombres = os.listdir(carpeta)
    except OSError:
        return None
    for n in nombres:
        r, e = os.path.splitext(n)
        if r.lower() == base and e.lower() in extensiones:
            return os.path.join(carpeta, n)
    return None


def _leer_texto_de(ruta: str) -> str:
    for codificacion in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            with open(ruta, encoding=codificacion) as fh:
                return fh.read()
        except UnicodeDecodeError:
            continue
    raise ValueError("No se pudo leer el archivo como texto.")


def leer_cropwat_archivo(ruta: str) -> TablaClima:
    """El archivo de CLIMWAT y, si está al lado, su pareja (clima o lluvia)."""
    import os

    tabla = leer_cropwat(_leer_texto_de(ruta))
    es_clima = ETO in tabla.columnas and T_MAX in tabla.columnas
    pareja = _hermano(ruta, EXT_LLUVIA_CROPWAT if es_clima else EXT_CLIMA_CROPWAT)
    if pareja:
        otra = leer_cropwat(_leer_texto_de(pareja))
        if es_clima:
            juntar(tabla, otra, (LLUVIA, LLUVIA_EF))
        else:
            juntar(otra, tabla, (LLUVIA, LLUVIA_EF))
            tabla = otra
        tabla.avisos.append(f"Se juntó con {os.path.basename(pareja)}.")
    elif es_clima:
        tabla.avisos.append("No está al lado el archivo de lluvia (.cli o .cro) de la "
                            "estación: la lluvia queda como estaba.")
    else:
        tabla.avisos.append("No está al lado el archivo de clima (.pen o .pem): solo se "
                            "leyó la lluvia y la ETo.")
    return tabla


# ---------------------------------------------------------------------------
# Climate Engine
# ---------------------------------------------------------------------------

#: (patrón en el título, columna, se suma en el mes)
_VARIABLES_CE = (
    (r"precip", LLUVIA, True),
    (r"reference et|evapotransp|\bpet\b|\beto\b", ETO, True),
    (r"max(imum)? temp|tmax|tmmx", T_MAX, False),
    (r"min(imum)? temp|tmin|tmmn", T_MIN, False),
    (r"relative humidity|\brh\b", HR, False),
    (r"wind", VIENTO, False),
)
_DIAS_MES = (31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def es_climate_engine(texto: str) -> bool:
    cab = _llano(_lineas_utiles(texto)[0]) if _lineas_utiles(texto) else ""
    return bool(re.search(r"\(\s*[^)]*\)\s*[a-z].*\(.*\)", cab)) and bool(
        re.search(r"-?\d+(\.\d+)?\s*e\s*,\s*-?\d+(\.\d+)?\s*n", cab))


def _celdas_ce(linea: str, separador: str) -> List[str]:
    """Las celdas de una fila, con las comillas bien entendidas (y vacías incluidas)."""
    import csv

    try:
        fila = next(csv.reader([linea], delimiter=separador, quotechar='"'))
    except (csv.Error, StopIteration):
        fila = linea.split(separador)
    return [c.strip() for c in fila]


def leer_climate_engine(texto: str) -> TablaClima:
    """Promedio mensual de una serie de Climate Engine (mensual o diaria)."""
    lineas = _lineas_utiles(texto)
    tabla = TablaClima(fuente="Climate Engine")
    if len(lineas) < 2:
        tabla.avisos.append("El archivo no trae datos.")
        return tabla
    separador = ";" if lineas[0].count(";") >= lineas[0].count("\t") and ";" in lineas[0] \
        else ("\t" if "\t" in lineas[0] else ",")
    titulos = _celdas_ce(lineas[0], separador)
    columnas: List[Tuple[int, str, bool]] = []
    ignoradas, conjuntos = [], []
    for i, t in enumerate(titulos):
        if i == 0 or not t:
            continue
        llano = _llano(t)
        for patron, col, suma in _VARIABLES_CE:
            if re.search(patron, llano):
                columnas.append((i, col, suma))
                break
        else:
            ignoradas.append(t.split(",")[0])
        m = re.search(r"\)\s*[^(]*\(([^)]+)\)", t)
        if m and m.group(1) not in conjuntos:
            conjuntos.append(m.group(1))
        m = re.search(r"(-?\d+(?:\.\d+)?)\s*E\s*,\s*(-?\d+(?:\.\d+)?)\s*N", t, re.I)
        if m and tabla.latitud is None:
            tabla.longitud, tabla.latitud = float(m.group(1)), float(m.group(2))
        if "temp" in llano and ("(k)" in llano or "kelvin" in llano):
            tabla.avisos.append("Hay temperaturas en kelvin: expórtelas en °C.")
    if conjuntos:
        tabla.fuente += " · " + ", ".join(conjuntos)
    if not columnas:
        tabla.avisos.append("No se reconoció ninguna variable: se esperaba precipitación, "
                            "ET de referencia, temperaturas, humedad o viento.")
        return tabla

    # (año, mes) -> columna -> [valores]
    por_mes: Dict[Tuple[int, int], Dict[str, List[float]]] = {}
    for linea in lineas[1:]:
        celdas = _celdas_ce(linea, separador)
        m = re.match(r"(\d{4})[-/](\d{1,2})", celdas[0] if celdas else "")
        if not m:
            continue
        clave = (int(m.group(1)), int(m.group(2)) - 1)
        if not 0 <= clave[1] <= 11:
            continue
        for i, col, _suma in columnas:
            if i < len(celdas):
                v = _numero(celdas[i])
                if v is not None and v > -9000:          # -9999: sin dato
                    por_mes.setdefault(clave, {}).setdefault(col, []).append(v)
    if not por_mes:
        tabla.avisos.append("No se encontró ninguna fila con fecha.")
        return tabla
    suma_de = {col: suma for _i, col, suma in columnas}
    anuales: Dict[Tuple[int, str], List[float]] = {}
    for (anio, mes), datos in por_mes.items():
        for col, valores in datos.items():
            v = sum(valores) if suma_de[col] else sum(valores) / len(valores)
            anuales.setdefault((mes, col), []).append(v)
    for (mes, col), valores in anuales.items():
        media = sum(valores) / len(valores)
        if col == ETO:
            media /= _DIAS_MES[mes]               # total del mes -> mm/día
        tabla.valores[(mes, col)] = round(media, 2)
    tabla.columnas = [c for c in (T_MAX, T_MIN, HR, VIENTO, ETO, LLUVIA)
                      if any(k[1] == c for k in tabla.valores)]
    anios = sorted({a for a, _m in por_mes})
    tabla.avisos.append(f"Promedio de {anios[0]} a {anios[-1]} ({len(anios)} años).")
    if ignoradas:
        tabla.avisos.append("No se usó: " + ", ".join(ignoradas) + ".")
    if VIENTO in tabla.columnas:
        tabla.unidad_viento = VIENTO_MS
    if tabla.meses < 12:
        tabla.avisos.append(f"Solo hay datos de {tabla.meses} meses.")
    return tabla


def leer_archivo(ruta: str, columnas_vistas: Sequence[str] = ()) -> TablaClima:
    """Un .xlsx (la primera hoja con una tabla de clima), .csv o .txt, un archivo
    de CLIMWAT (.pen, .pem, .cli, .cro) o el CSV de Climate Engine."""
    minus = ruta.lower()
    if minus.endswith(EXT_CLIMA_CROPWAT + EXT_LLUVIA_CROPWAT):
        return leer_cropwat_archivo(ruta)
    if minus.endswith((".xlsx", ".xlsm")):
        mejor = None
        for nombre, filas in hojas_xlsx(ruta):
            tabla = leer(filas, columnas_vistas)
            if tabla.meses >= 12 and len(tabla.columnas) >= 1:
                tabla.avisos.insert(0, f"Hoja «{nombre}».")
                return tabla
            if mejor is None or tabla.meses > mejor.meses:
                mejor = tabla
        return mejor or TablaClima(avisos=["El libro no tiene hojas con datos."])
    if minus.endswith(".xls"):
        raise ValueError("Los .xls antiguos no se pueden leer: guárdelo como .xlsx, o copie "
                         "la tabla y péguela.")
    texto = _leer_texto_de(ruta)
    if es_climate_engine(texto):
        return leer_climate_engine(texto)
    if es_cropwat(texto):
        return leer_cropwat_archivo(ruta)
    return leer_texto(texto, columnas_vistas)
