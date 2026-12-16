"""Un escritor mínimo de DXF (AutoCAD R12, AC1009), sin dependencias.

R12 es el DXF que abre cualquier versión de AutoCAD, BricsCAD, ZWCAD,
LibreCAD o QCAD, y es texto plano: capas con color, polilíneas, textos,
círculos, sólidos y bloques insertados. Es todo lo que hace falta para pasar
la red al plano. Las coordenadas van tal cual (las del proyecto, en metros).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

Punto = Tuple[float, float]

#: centrado del texto: horizontal (72) y vertical (73) de R12
ALINEACION = {
    "izquierda": (0, 0), "centro": (1, 2), "abajo_centro": (1, 1), "arriba_centro": (1, 3),
    "izquierda_medio": (0, 2), "derecha_medio": (2, 2),
}


def nombre_capa(texto: str) -> str:
    """Un nombre de capa válido en R12: mayúsculas, sin tildes ni espacios,
    31 caracteres como mucho."""
    tabla = str.maketrans("ÁÉÍÓÚÜÑáéíóúüñ", "AEIOUUNaeiouun")
    t = re.sub(r"[^A-Za-z0-9_\-$]", "_", (texto or "0").translate(tabla)).upper()
    return (t or "0")[:31]


def _num(v: float) -> str:
    """Número sin notación científica ni ceros de más."""
    if not math.isfinite(v):
        v = 0.0
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


@dataclass
class Capa:
    nombre: str
    color: int = 7            # índice de color de AutoCAD (ACI)


@dataclass
class Bloque:
    nombre: str
    entidades: List[str] = field(default_factory=list)


class Dxf:
    """Se le van añadiendo capas, bloques y entidades; `texto()` da el DXF."""

    def __init__(self):
        self.capas: Dict[str, Capa] = {"0": Capa("0", 7)}
        self.bloques: Dict[str, Bloque] = {}
        self.entidades: List[str] = []
        self.cuenta: Dict[str, int] = {}
        self._xs: List[float] = []
        self._ys: List[float] = []

    # --- tablas ---------------------------------------------------------
    def capa(self, nombre: str, color: int = 7) -> str:
        n = nombre_capa(nombre)
        if n not in self.capas:
            self.capas[n] = Capa(n, max(1, min(255, int(color))))
        return n

    def bloque(self, nombre: str) -> Bloque:
        n = nombre_capa(nombre)
        if n not in self.bloques:
            self.bloques[n] = Bloque(n)
        return self.bloques[n]

    # --- entidades (en el dibujo o dentro de un bloque) -----------------
    def _poner(self, codigo: List[str], capa: str, en: Optional[Bloque]) -> None:
        texto = "\n".join(codigo)
        if en is not None:
            en.entidades.append(texto)
        else:
            self.entidades.append(texto)
            self.cuenta[capa] = self.cuenta.get(capa, 0) + 1

    def _extension(self, puntos: Iterable[Punto]) -> None:
        for x, y in puntos:
            self._xs.append(x)
            self._ys.append(y)

    def polilinea(self, puntos: Sequence[Punto], capa: str = "0", cerrada: bool = False,
                  ancho: float = 0.0, en: Optional[Bloque] = None) -> None:
        pts = [(float(x), float(y)) for x, y in puntos]
        if len(pts) < 2:
            return
        cod = ["0", "POLYLINE", "8", capa, "66", "1", "70", "1" if cerrada else "0",
               "10", "0", "20", "0", "30", "0"]
        if ancho > 0:
            cod += ["40", _num(ancho), "41", _num(ancho)]
        for x, y in pts:
            cod += ["0", "VERTEX", "8", capa, "10", _num(x), "20", _num(y), "30", "0"]
        cod += ["0", "SEQEND", "8", capa]
        self._poner(cod, capa, en)
        if en is None:
            self._extension(pts)

    def linea(self, a: Punto, b: Punto, capa: str = "0", en: Optional[Bloque] = None) -> None:
        cod = ["0", "LINE", "8", capa, "10", _num(a[0]), "20", _num(a[1]), "30", "0",
               "11", _num(b[0]), "21", _num(b[1]), "31", "0"]
        self._poner(cod, capa, en)
        if en is None:
            self._extension((a, b))

    def circulo(self, c: Punto, r: float, capa: str = "0", en: Optional[Bloque] = None) -> None:
        cod = ["0", "CIRCLE", "8", capa, "10", _num(c[0]), "20", _num(c[1]), "30", "0",
               "40", _num(r)]
        self._poner(cod, capa, en)
        if en is None:
            self._extension((c,))

    def solido(self, puntos: Sequence[Punto], capa: str = "0", en: Optional[Bloque] = None) -> None:
        """Triángulo o cuadrilátero relleno (en R12, el 4.º vértice va antes del 3.º)."""
        p = list(puntos)
        if len(p) == 3:
            p.append(p[2])
        a, b, c, dd = p[0], p[1], p[3], p[2]
        cod = ["0", "SOLID", "8", capa]
        for k, (x, y) in enumerate((a, b, c, dd)):
            cod += [str(10 + k), _num(x), str(20 + k), _num(y), str(30 + k), "0"]
        self._poner(cod, capa, en)

    def texto(self, punto: Punto, texto: str, altura: float, capa: str = "0",
              angulo: float = 0.0, alinear: str = "centro", en: Optional[Bloque] = None) -> None:
        if not texto:
            return
        h, v = ALINEACION.get(alinear, (1, 2))
        x, y = _num(punto[0]), _num(punto[1])
        cod = ["0", "TEXT", "8", capa, "10", x, "20", y, "30", "0", "40", _num(altura),
               "1", str(texto).replace("\n", " "), "50", _num(angulo % 360.0)]
        if (h, v) != (0, 0):
            cod += ["72", str(h), "11", x, "21", y, "31", "0", "73", str(v)]
        self._poner(cod, capa, en)
        if en is None:
            self._extension((punto,))

    def insertar(self, bloque: str, punto: Punto, capa: str = "0", escala: float = 1.0,
                 angulo: float = 0.0) -> None:
        n = nombre_capa(bloque)
        cod = ["0", "INSERT", "8", capa, "2", n, "10", _num(punto[0]), "20", _num(punto[1]),
               "30", "0", "41", _num(escala), "42", _num(escala), "43", _num(escala),
               "50", _num(angulo % 360.0)]
        self._poner(cod, capa, None)
        self._extension((punto,))

    # --- salida -----------------------------------------------------------
    def texto_dxf(self) -> str:
        xs, ys = (self._xs or [0.0]), (self._ys or [0.0])
        s: List[str] = []
        s += ["0", "SECTION", "2", "HEADER",
              "9", "$ACADVER", "1", "AC1009",
              "9", "$DWGCODEPAGE", "3", "ANSI_1252",
              "9", "$INSBASE", "10", "0", "20", "0", "30", "0",
              "9", "$EXTMIN", "10", _num(min(xs)), "20", _num(min(ys)), "30", "0",
              "9", "$EXTMAX", "10", _num(max(xs)), "20", _num(max(ys)), "30", "0",
              "0", "ENDSEC"]
        s += ["0", "SECTION", "2", "TABLES",
              "0", "TABLE", "2", "LTYPE", "70", "1",
              "0", "LTYPE", "2", "CONTINUOUS", "70", "0", "3", "Solid line", "72", "65",
              "73", "0", "40", "0.0",
              "0", "ENDTAB",
              "0", "TABLE", "2", "LAYER", "70", str(len(self.capas))]
        for c in self.capas.values():
            s += ["0", "LAYER", "2", c.nombre, "70", "0", "62", str(c.color), "6", "CONTINUOUS"]
        s += ["0", "ENDTAB",
              "0", "TABLE", "2", "STYLE", "70", "1",
              "0", "STYLE", "2", "STANDARD", "70", "0", "40", "0.0", "41", "1.0", "50", "0.0",
              "71", "0", "42", "2.5", "3", "txt", "4", "",
              "0", "ENDTAB",
              "0", "ENDSEC"]
        s += ["0", "SECTION", "2", "BLOCKS"]
        for b in self.bloques.values():
            s += ["0", "BLOCK", "8", "0", "2", b.nombre, "70", "0", "10", "0", "20", "0", "30", "0",
                  "3", b.nombre, "1", ""]
            for e in b.entidades:
                s += e.split("\n")
            s += ["0", "ENDBLK", "8", "0"]
        s += ["0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
        for e in self.entidades:
            s += e.split("\n")
        s += ["0", "ENDSEC", "0", "EOF"]
        return "\r\n".join(s) + "\r\n"

    def guardar(self, ruta: str) -> None:
        with open(ruta, "w", encoding="cp1252", errors="replace", newline="") as fh:
            fh.write(self.texto_dxf())
