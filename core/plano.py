"""El plano del proyecto: papel, escala, dónde va cada cosa y qué dice.

Puro Python: no importa nada de QGIS. `gis.plano` toma esto y arma la
composición de impresión de QGIS.

La lámina lleva, de izquierda a derecha y de arriba abajo:

* el **mapa** de la red, a una escala normalizada (1:500, 1:1000, 1:2500…)
  que deja toda la red dentro con un margen;
* a la derecha, una columna con la **leyenda**, el **cuadro de tuberías**
  (longitud por material, clase y diámetro), el **norte** y la **escala
  gráfica**;
* abajo, si se pide, el **perfil longitudinal** desde la fuente hasta el nodo
  crítico, con el terreno y la línea piezométrica;
* abajo a la derecha, el **cajetín**: proyecto, contenido, autor, fecha,
  escala y número de lámina.
"""

from __future__ import annotations

import datetime as _dt
import html
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

#: Papel en apaisado, mm.
PAPELES: Dict[str, Tuple[float, float]] = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
}

#: Escalas normalizadas de los planos de riego.
ESCALAS = (100, 200, 250, 500, 750, 1000, 1250, 1500, 2000, 2500, 3000, 4000, 5000,
           7500, 10000, 12500, 15000, 20000, 25000, 50000, 100000)

MARGEN = 10.0            # mm al borde del papel
SEPARACION = 4.0         # mm entre bloques


@dataclass(frozen=True)
class Caja:
    x: float
    y: float
    ancho: float
    alto: float


def escala_para(ancho_m: float, alto_m: float, caja: Caja, holgura: float = 1.06) -> int:
    """La escala normalizada más grande (el mayor detalle) en la que cabe la red."""
    ancho_m, alto_m = max(ancho_m, 1.0), max(alto_m, 1.0)
    for e in ESCALAS:
        if (ancho_m * holgura * 1000.0 / e <= caja.ancho
                and alto_m * holgura * 1000.0 / e <= caja.alto):
            return e
    return ESCALAS[-1]


#: Del papel más chico al más grande, para elegir el que haga falta.
ORDEN_PAPELES = ("A4", "A3", "A2", "A1", "A0")
AUTOMATICO = "auto"


def elegir_papel(ancho_m: float, alto_m: float, lado_subunidad_m: float = 0.0,
                 con_perfil: bool = False, bloque_mm: float = 45.0,
                 con_agronomia: bool = False, filas_agronomia: int = 0,
                 cuadros: Tuple[int, int] = (0, 0), cols=None,
                 reserva: float = 0.0, minimo: str = "A4") -> Tuple[str, int]:
    """(papel, escala): la hoja más chica en la que el plano se lee impreso.

    Cabe toda la red, y además la subunidad típica (`lado_subunidad_m`, el
    lado de un cuadrado de su área) mide en el papel al menos `bloque_mm`,
    que es lo que ocupa su bloque de rótulos (turno, área, caudal y
    laterales). Así los rótulos, que tienen tamaño fijo en el papel, no se
    salen de la subunidad ni se montan entre sí. Si ni en A0 cabe, A0 a la
    escala que entre toda la red: habrá que partir el plano en láminas.

    `cuadros`: los renglones de la programación de riego y del diseño
    hidráulico; si caben bajo el mapa de esa hoja, el mapa se mide sin la
    franja que ocupan (si no, van en otra hoja y no cuentan).
    `minimo`: el papel más chico que se acepta (con membrete, A3).
    """
    desde = ORDEN_PAPELES.index(minimo) if minimo in ORDEN_PAPELES else 0
    for papel in ORDEN_PAPELES[desde:]:
        franja = 0.0
        if any(cuadros):
            ub = ubicar_cuadros(papel, con_perfil, con_agronomia, cuadros, cols, reserva)
            franja = ub.alto if ub.en_franja else 0.0
        cajas = disposicion(papel, con_perfil, con_agronomia, franja)
        if (con_agronomia and filas_agronomia
                and not cabe_cuadro(filas_agronomia, cajas["agronomia"].alto)):
            # el cuadro agronómico tampoco se lee con letra más chica que la mínima
            continue
        caja = cajas["mapa"]
        e = escala_para(ancho_m, alto_m, caja)
        if lado_subunidad_m <= 0 or lado_subunidad_m * 1000.0 / e >= bloque_mm:
            return papel, e
    caja = disposicion("A0", con_perfil, con_agronomia)["mapa"]
    return "A0", escala_para(ancho_m, alto_m, caja)


#: Grosor de las tuberías en el plano de obra, mm: el diámetro mayor va con el
#: máximo y el menor con el mínimo; los demás, en proporción a su diámetro interior.
ANCHO_MAX = 1.2
ANCHO_MIN = 0.35
#: Colores bien distintos entre sí y legibles en blanco, del diámetro mayor al menor.
PALETA_DIAMETROS = ("#0b3d91", "#d62828", "#7b2cbf", "#f77f00", "#2a9d8f", "#c2185b",
                    "#6d4c41", "#1982c4", "#e9c46a", "#5c940d", "#ff595e", "#3d405b")


@dataclass(frozen=True)
class ClaseDiametro:
    material: str
    clase: str
    nominal: str
    di_mm: float
    color: str
    ancho_mm: float
    #: diámetro exterior, mm: el que va en los rótulos («110» del PVC de 4")
    de_mm: float = 0.0

    @property
    def etiqueta(self) -> str:
        d = f"{self.de_mm:g}" if self.de_mm > 0 else self.nominal
        return " ".join(x for x in (f"Ø {d}", self.material, self.clase) if x)

    @property
    def filtro(self) -> str:
        def lit(v):
            return "'" + str(v).replace("'", "''") + "'"
        return (f"\"tipo\" <> 'lateral' AND \"material\" = {lit(self.material)} AND "
                f"\"clase\" = {lit(self.clase)} AND \"nominal\" = {lit(self.nominal)}")


def clases_de_diametro(tuberias: Sequence[Tuple[str, str, str, float]],
                       exteriores: Dict[Tuple[str, str, str], float] = None) -> List[ClaseDiametro]:
    """Grosor y color de cada tubería (material, clase, nominal, DI) del plano.

    Del diámetro mayor al menor: el grosor en proporción al diámetro interior,
    entre `ANCHO_MIN` y `ANCHO_MAX`, y un color distinto para cada uno, de modo
    que en la leyenda se lea qué diámetro es cada línea. `exteriores`:
    (material, clase, nominal) → diámetro exterior, para rotularlo en mm.
    """
    vistos: Dict[Tuple[str, str, str], float] = {}
    for material, clase, nominal, di in tuberias:
        clave = (str(material or ""), str(clase or ""), str(nominal or ""))
        if not clave[2]:
            continue
        vistos[clave] = max(vistos.get(clave, 0.0), float(di or 0.0))
    orden = sorted(vistos.items(), key=lambda kv: (-kv[1], kv[0]))
    if not orden:
        return []
    dmax, dmin = orden[0][1], orden[-1][1]
    salida = []
    for i, ((material, clase, nominal), di) in enumerate(orden):
        t = 1.0 if dmax <= dmin else (di - dmin) / (dmax - dmin)
        ancho = round(ANCHO_MIN + t * (ANCHO_MAX - ANCHO_MIN), 2)
        de = (exteriores or {}).get((material, clase, nominal), 0.0)
        salida.append(ClaseDiametro(material, clase, nominal, di,
                                    PALETA_DIAMETROS[i % len(PALETA_DIAMETROS)], ancho, de))
    return salida


def segmento_redondo(ancho_mm: float, escala: int, segmentos: int = 4) -> float:
    """Metros por segmento de la escala gráfica: 1, 2, 2.5 o 5 por potencia de 10,
    de modo que la barra entera quepa en `ancho_mm`."""
    import math

    if escala <= 0 or ancho_mm <= 0:
        return 0.0
    bruto = ancho_mm * 0.8 / segmentos * escala / 1000.0
    potencia = 10 ** math.floor(math.log10(bruto))
    for f in (5, 2.5, 2, 1):
        if f * potencia <= bruto:
            return f * potencia
    return potencia


def disposicion(papel: str = "A3", con_perfil: bool = True,
                con_agronomia: bool = False, franja_mm: float = 0.0,
                membrete: bool = False) -> Dict[str, Caja]:
    """Dónde va cada bloque, en mm desde la esquina superior izquierda.

    Con `con_agronomia`, el cuadro del diseño agronómico va en una columna
    entre el mapa y la de la leyenda, a la altura del mapa.
    Con `franja_mm`, bajo el mapa (y sobre el perfil) queda una franja de ese
    alto para los cuadros de programación de riego y diseño hidráulico.
    Con `membrete`, el cajetín es el membrete académico (institución, curso,
    docente, integrantes), más alto, y la leyenda se acorta para dejarle sitio."""
    ancho, alto = PAPELES.get(papel, PAPELES["A3"])
    columna = max(70.0, min(130.0, ancho * 0.22))
    perfil = alto * 0.26 if con_perfil else 0.0
    cajetin_alto = (max(88.0, min(150.0, alto * 0.30)) if membrete
                    else max(30.0, min(48.0, alto * 0.13)))
    agro = max(62.0, min(110.0, ancho * 0.17)) if con_agronomia else 0.0

    x_col = ancho - MARGEN - columna
    mapa_ancho = x_col - SEPARACION - MARGEN - (agro + SEPARACION if agro else 0.0)
    titulo_alto = 12.0
    franja = max(0.0, franja_mm or 0.0)
    mapa_alto = (alto - 2 * MARGEN - titulo_alto - (perfil + SEPARACION if perfil else 0.0)
                 - (franja + SEPARACION if franja else 0.0))
    cajas = {
        "titulo": Caja(MARGEN, MARGEN, mapa_ancho, titulo_alto - 2.0),
        "mapa": Caja(MARGEN, MARGEN + titulo_alto, mapa_ancho, mapa_alto),
        "cajetin": Caja(x_col, alto - MARGEN - cajetin_alto, columna, cajetin_alto),
    }
    y = MARGEN
    cajas["norte"] = Caja(x_col + columna - 16.0, y, 14.0, 18.0)
    cajas["leyenda"] = Caja(x_col, y, columna - 20.0,
                            (alto - 2 * MARGEN) * (0.28 if membrete else 0.36))
    y += cajas["leyenda"].alto + SEPARACION
    libre = cajas["cajetin"].y - SEPARACION - y
    # bajo la escala gráfica, una línea con el sistema de referencia
    cajas["cuadro"] = Caja(x_col, y, columna, max(20.0, libre - 22.0 - SEPARACION))
    cajas["escala_grafica"] = Caja(x_col, cajas["cajetin"].y - SEPARACION - 20.0, columna, 12.0)
    cajas["referencia"] = Caja(x_col, cajas["cajetin"].y - SEPARACION - 7.0, columna, 6.0)
    if perfil:
        cajas["perfil"] = Caja(MARGEN, alto - MARGEN - perfil, mapa_ancho, perfil)
    if franja:
        cajas["cuadros"] = Caja(MARGEN, cajas["mapa"].y + mapa_alto + SEPARACION, mapa_ancho,
                                franja)
    if agro:
        # la columna agronómica baja hasta donde termina la franja de cuadros
        abajo = cajas["mapa"].y + mapa_alto + (franja + SEPARACION if franja else 0.0)
        cajas["agronomia"] = Caja(x_col - SEPARACION - agro, MARGEN, agro, abajo - MARGEN)
    return cajas


def ubicar_cuadros(papel: str, con_perfil: bool, con_agronomia: bool,
                   renglones: Tuple[int, int], cols=None, reserva: float = 0.0):
    """Si los cuadros de programación y diseño hidráulico caben bajo el mapa de
    esa hoja (`core.cuadros_plano.ubicar`), o van en una hoja aparte.
    `reserva`: la parte del ancho que se guarda para el plano de turnos."""
    from . import cuadros_plano as cp

    rp, rd = renglones
    caja = disposicion(papel, con_perfil, con_agronomia)["mapa"]
    ancho = caja.ancho * (1.0 - reserva) - (SEPARACION if reserva else 0.0)
    return cp.ubicar(rp, rd, ancho, caja.alto, cols)


#: la parte de la franja de cuadros que se lleva el plano pequeño de turnos
RESERVA_TURNOS = 0.26


def repartir_franja(caja: Caja, con_turnos: bool) -> Tuple[Caja, Optional[Caja]]:
    """(cuadros, plano de turnos): el plano a la derecha de la franja."""
    if not con_turnos:
        return caja, None
    ancho_t = caja.ancho * RESERVA_TURNOS
    tablas = Caja(caja.x, caja.y, caja.ancho - ancho_t - SEPARACION, caja.alto)
    return tablas, Caja(caja.x + tablas.ancho + SEPARACION, caja.y, ancho_t, caja.alto)


def letra_para(filas: int, alto_mm: float, minimo: float = 5.0, maximo: float = 7.5) -> float:
    """El cuerpo de letra (pt) con que `filas` renglones caben en `alto_mm`.

    Un renglón de tabla mide la letra (1 pt = 0.353 mm) con su interlineado
    y el relleno de la celda: 0.52 mm por punto más 0.6 mm."""
    if filas <= 0:
        return maximo
    pt = (alto_mm / filas - 0.6) / 0.52
    return round(max(minimo, min(maximo, pt)), 1)


def filas_cuadro(secciones) -> int:
    """Renglones del cuadro agronómico: el título, uno por bloque y sus filas."""
    return 1 + sum(1 + len(s.filas) for s in secciones)


def cabe_cuadro(filas: int, alto_mm: float, minimo: float = 5.0) -> bool:
    return filas * (minimo * 0.52 + 0.6) <= alto_mm


#: Reparto del ancho del cuadro agronómico: concepto, valor y unidad, %.
ANCHOS_CUADRO = (62, 20, 18)
#: Ancho medio de un carácter, en eme (sans serif): lo que se usa para que el
#: concepto más largo quepa en su columna sin partirse en dos renglones.
ANCHO_LETRA_EM = 0.52


def letra_por_ancho(secciones, ancho_mm: float) -> float:
    """El cuerpo (pt) con que el concepto más largo cabe en un renglón."""
    largo = max((len(c) for s in secciones for c, _v, _u in s.filas), default=0)
    if largo <= 0:
        return 99.0
    util = ancho_mm * ANCHOS_CUADRO[0] / 100.0 - 1.5   # menos el relleno de la celda
    return util / (largo * ANCHO_LETRA_EM * 0.3528)


def cuadro_agronomia_html(secciones, caja: Caja) -> str:
    """El cuadro del diseño agronómico, con la letra que le deja caber: ni más
    alta de lo que da la columna ni más ancha de lo que cabe un concepto en su
    renglón (un concepto partido en dos duplica la fila y el cuadro se sale)."""
    from . import agronomia as agro_mod

    pt = min(letra_para(filas_cuadro(secciones), caja.alto),
             max(5.0, round(letra_por_ancho(secciones, caja.ancho), 1)))
    titulo = (f"<div style='font-family:sans-serif;font-size:{pt + 1.5:g}pt;"
              f"font-weight:bold;margin-bottom:1px'>Cuadro de diseño agronómico</div>")
    return titulo + agro_mod.resumen_html(secciones, letra_pt=pt, bordes=True,
                                          anchos=ANCHOS_CUADRO)


def cuadro_tuberias(red) -> List[Tuple[str, str, float]]:
    """(tubería, tipo, longitud en m) por material, clase y diámetro."""
    suma: Dict[Tuple[str, str], float] = {}
    for t in red.tramos.values():
        if t.tuberia is None or not t.es_tuberia:
            continue
        clave = (t.tuberia.etiqueta(), getattr(t.tipo, "value", str(t.tipo)))
        suma[clave] = suma.get(clave, 0.0) + (t.longitud or 0.0)
    orden = {"impulsion": 0, "matriz": 1, "secundaria": 2, "portalateral": 3, "lateral": 4}
    filas = [(tub, tipo, largo) for (tub, tipo), largo in suma.items()]
    filas.sort(key=lambda f: (orden.get(f[1], 9), f[0]))
    return filas


#: Lo que significa cada rótulo del plano, para el pie del cuadro.
CLAVE_ROTULOS = (
    ("160/5-160m", "tramo de tubería: diámetro (mm) / clase - longitud"),
    ("V-1 ▽ 15", "válvula y presión aguas abajo (m)"),
    ("◯ 7.62 l/s", "caudal de la subunidad"),
    ("▭ T-I", "turno de riego"),
    ("1.5 has", "área de la subunidad"),
    ("→ detalle", "lateral: emisor diámetro/clase/caudal (L/h)/separación, largo"),
)


def clave_html() -> str:
    celda = "padding:0 3px;font-family:sans-serif;font-size:6.5pt"
    filas = "".join(f"<tr><td style='{celda}'><b>{html.escape(a)}</b></td>"
                    f"<td style='{celda}'>{html.escape(b)}</td></tr>" for a, b in CLAVE_ROTULOS)
    return f"<table style='border-collapse:collapse' width='100%'>{filas}</table>"


def filas_que_caben(alto_mm: float, con_clave: bool = False) -> int:
    """Cuántas tuberías caben en el cuadro de ese alto (renglón de 7 pt, con el
    encabezado y el total; la clave de rótulos ocupa unos 30 mm)."""
    util = alto_mm - (30.0 if con_clave else 0.0)
    return max(3, int(util / 4.0) - 2)


def cuadro_html(filas: Sequence[Tuple[str, str, float]], max_filas: int = 18,
                con_clave: bool = False) -> str:
    estilo = "font-family:sans-serif;font-size:7pt;border-collapse:collapse"
    celda = "border:0.5px solid #555;padding:1px 3px"
    partes = [clave_html() + "<br/>" if con_clave else "",
              f"<table style='{estilo}' width='100%'>",
              f"<tr><th style='{celda}'>Tubería</th><th style='{celda}'>Uso</th>"
              f"<th style='{celda}'>L (m)</th></tr>"]
    for tub, tipo, largo in list(filas)[:max_filas]:
        partes.append(f"<tr><td style='{celda}'>{html.escape(tub)}</td>"
                      f"<td style='{celda}'>{html.escape(tipo)}</td>"
                      f"<td style='{celda}' align='right'>{largo:,.0f}</td></tr>")
    if len(filas) > max_filas:
        resto = sum(f[2] for f in list(filas)[max_filas:])
        partes.append(f"<tr><td style='{celda}' colspan='2'>otras {len(filas) - max_filas}"
                      f"</td><td style='{celda}' align='right'>{resto:,.0f}</td></tr>")
    total = sum(f[2] for f in filas)
    partes.append(f"<tr><td style='{celda}' colspan='2'><b>Total</b></td>"
                  f"<td style='{celda}' align='right'><b>{total:,.0f}</b></td></tr></table>")
    return "".join(partes)


def cajetin_html(proyecto: str, contenido: str, autor: str, escala: int,
                 lamina: str = "1 de 1", fecha: str = "") -> str:
    fecha = fecha or _dt.date.today().strftime("%d/%m/%Y")
    celda = "border:0.5px solid #333;padding:2px 4px;font-family:sans-serif"
    e = html.escape
    escala_txt = f"{escala:,}".replace(",", " ")
    return (
        f"<table style='border-collapse:collapse' width='100%'>"
        f"<tr><td colspan='2' style='{celda};font-size:10pt'><b>{e(proyecto)}</b></td></tr>"
        f"<tr><td colspan='2' style='{celda};font-size:8pt'>{e(contenido)}</td></tr>"
        f"<tr><td style='{celda};font-size:7pt'>Proyectista: {e(autor)}</td>"
        f"<td style='{celda};font-size:7pt'>Fecha: {e(fecha)}</td></tr>"
        f"<tr><td style='{celda};font-size:7pt'>Escala 1:{escala_txt}</td>"
        f"<td style='{celda};font-size:7pt'>Lámina {e(lamina)}</td></tr>"
        f"<tr><td colspan='2' style='{celda};font-size:6pt;color:#555'>"
        "Diseño hidráulico con AGROFT Riego</td></tr></table>"
    )


# ---------------------------------------------------------------------------
# Membrete académico
# ---------------------------------------------------------------------------


@dataclass
class Membrete:
    """El cajetín de una lámina de curso: institución, curso, docente e integrantes."""

    institucion: str = ""
    escuela: str = ""
    programa: str = ""
    curso: str = ""
    docente: str = ""
    integrantes: List[str] = field(default_factory=list)
    titulo_plano: str = "PLANO DEL PROYECTO"
    logo: str = ""

    @property
    def vacio(self) -> bool:
        return not any((self.institucion, self.escuela, self.programa, self.curso,
                        self.docente, self.integrantes))

    def a_dict(self) -> dict:
        return {"institucion": self.institucion, "escuela": self.escuela,
                "programa": self.programa, "curso": self.curso, "docente": self.docente,
                "integrantes": list(self.integrantes), "titulo_plano": self.titulo_plano,
                "logo": self.logo}

    @classmethod
    def de_dict(cls, d) -> "Membrete":
        d = d if isinstance(d, dict) else {}
        integrantes = d.get("integrantes") or []
        if isinstance(integrantes, str):
            integrantes = [x for x in integrantes.splitlines()]
        return cls(
            institucion=str(d.get("institucion") or ""), escuela=str(d.get("escuela") or ""),
            programa=str(d.get("programa") or ""), curso=str(d.get("curso") or ""),
            docente=str(d.get("docente") or ""),
            integrantes=[str(x).strip() for x in integrantes if str(x).strip()],
            titulo_plano=str(d.get("titulo_plano") or "PLANO DEL PROYECTO"),
            logo=str(d.get("logo") or ""))


#: alto de cada parte del membrete, en fracción del cajetín
PARTES_MEMBRETE = (0.27, 0.31, 0.42)


def partes_membrete(caja: Caja) -> List[Caja]:
    """Las tres cajas del membrete, de arriba abajo, separadas 1.5 mm."""
    sep = 1.5
    util = caja.alto - 2 * sep
    y = caja.y
    salida = []
    for f in PARTES_MEMBRETE:
        h = util * f
        salida.append(Caja(caja.x, y, caja.ancho, h))
        y += h + sep
    return salida


def membrete_html(m: Membrete, proyecto: str, contenido: str, escala: int, lamina: str,
                  ancho_mm: float, fecha: str = "",
                  altos: Optional[Sequence[float]] = None) -> Tuple[str, str, str]:
    """El HTML de las tres partes: encabezado (sin el logo, que va aparte),
    curso y título del plano, e integrantes con fecha, escala y lámina.
    `altos`: el alto de las dos primeras partes (mm), para centrar el texto en
    vertical: la etiqueta HTML de QGIS lo deja arriba."""
    e = html.escape
    k = max(0.9, min(1.5, ancho_mm / 80.0))
    fuente = "font-family:sans-serif;"
    fecha = fecha or _dt.date.today().strftime("%d/%m/%Y")
    escala_txt = f"1:{escala:,}".replace(",", " ") if escala else ""

    def bloque(lineas, alto, ancho_texto):
        """Líneas centradas, con el relleno de arriba que las centra en `alto`."""
        usado = 0.0
        for pt_, texto, _neg in lineas:
            por_linea = max(1, int(ancho_texto / (pt_ * 0.3528 * 0.58)))
            usado += pt_ * 0.3528 * 1.3 * max(1, -(-len(texto) // por_linea))
        relleno = max(0.0, ((alto or 0.0) - usado) / 2.0 - 0.5)
        partes = []
        for i, (pt_, texto, negrita) in enumerate(lineas):
            arriba = f"margin-top:{relleno:.1f}mm;" if i == 0 and relleno > 0 else "margin-top:0;"
            peso = "font-weight:bold;" if negrita else ""
            partes.append(f"<p align='center' style='{fuente}font-size:{pt_:.1f}pt;{peso}"
                          f"{arriba}margin-bottom:0'>{e(texto)}</p>")
        return "".join(partes)

    altos = list(altos or (0.0, 0.0))
    cab_l = []
    if m.institucion:
        cab_l.append((8.6 * k, m.institucion.upper(), True))
    for t in (m.escuela, m.programa):
        if t:
            cab_l.append((6.6 * k, t.upper(), False))
    if proyecto:
        cab_l.append((7.6 * k, proyecto.upper(), True))
    ancho_cab = ancho_mm - (altos[0] if m.logo else 0.0) - 3.0
    cab = bloque(cab_l, altos[0], ancho_cab)

    med_l = []
    if m.curso:
        med_l.append((7.2 * k, m.curso.upper(), False))
    if m.docente:
        med_l.append((6.4 * k, f"Docente: {m.docente}", False))
    med_l.append((11.0 * k, (m.titulo_plano or "PLANO DEL PROYECTO").upper(), True))
    if contenido:
        med_l.append((7.0 * k, f"({contenido.upper()})", True))
    centro = bloque(med_l, altos[1], ancho_mm - 3.0)

    celda = f"border:0.6px solid #222;padding:2px 4px;{fuente}vertical-align:top;"
    rotulo = f"font-size:{5.8 * k:.1f}pt;"
    valor = f"font-size:{6.6 * k:.1f}pt;"
    nombres = m.integrantes or []
    mitad = (len(nombres) + 1) // 2
    col1 = "<br/>".join(e(x) for x in nombres[:mitad])
    col2 = "<br/>".join(e(x) for x in nombres[mitad:])
    pie = (f"<table cellspacing='0' width='100%' style='border-collapse:collapse'>"
           f"<tr><td colspan='3' style='{celda}{rotulo}'>INTEGRANTES:<br/>"
           f"<table width='100%' cellspacing='0'><tr>"
           f"<td style='{fuente}{valor}'>{col1}</td><td style='{fuente}{valor}'>{col2}</td>"
           f"</tr></table></td></tr>"
           f"<tr><td style='{celda}{rotulo}'>FECHA:<br/><span style='{valor}'>{e(fecha)}</span></td>"
           f"<td style='{celda}{rotulo}'>ESCALA:<br/><span style='{valor}'>{e(escala_txt)}</span></td>"
           f"<td style='{celda}{rotulo}'>LÁMINA:<br/><span style='{valor}'>{e(lamina)}</span></td>"
           f"</tr></table>")
    return cab, centro, pie
