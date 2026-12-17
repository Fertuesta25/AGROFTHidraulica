"""Un escritor de .xlsx mínimo, sin dependencias.

QGIS no trae openpyxl en todas sus instalaciones, y el metrado tiene que salir
en un libro que se abra en Excel o LibreOffice sin pasos intermedios. Un .xlsx
es un zip con unos pocos XML; para tablas de texto y números basta con esto.

Los textos van como «inlineStr», así que no hace falta la tabla de cadenas
compartidas. La primera fila de cada hoja se escribe en negrita y queda fija al
desplazarse.
"""

from __future__ import annotations

import re
import zipfile
from typing import List, Sequence, Tuple

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
{hojas}
</Types>"""

_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="3">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""



def escape(texto: str, extra=None) -> str:
    """Escapa &, < y > (y lo que se pida en `extra`) para el XML del libro."""
    texto = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for buscado, puesto in (extra or {}).items():
        texto = texto.replace(buscado, puesto)
    return texto

def _col(i: int) -> str:
    """0 → A, 25 → Z, 26 → AA."""
    letras = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        letras = chr(65 + r) + letras
    return letras


def _nombre_hoja(nombre: str, usados: set) -> str:
    limpio = re.sub(r"[\[\]\*\?/\\:]", "_", nombre)[:31] or "Hoja"
    base, n = limpio, 2
    while limpio.lower() in usados:
        sufijo = f" ({n})"
        limpio = base[: 31 - len(sufijo)] + sufijo
        n += 1
    usados.add(limpio.lower())
    return limpio


def _celda(ref: str, valor, cabecera: bool) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, bool):
        valor = "sí" if valor else ""
        if not valor:
            return ""
    if isinstance(valor, float) and (valor != valor or valor in (float("inf"), float("-inf"))):
        valor = ""
        return ""
    if isinstance(valor, (int, float)) and not cabecera:
        estilo = ' s="2"' if isinstance(valor, float) else ""
        return f'<c r="{ref}"{estilo}><v>{valor!r}</v></c>'
    estilo = ' s="1"' if cabecera else ""
    texto = escape(str(valor))
    return f'<c r="{ref}" t="inlineStr"{estilo}><is><t xml:space="preserve">{texto}</t></is></c>'


def _hoja(filas: Sequence[Sequence]) -> str:
    ancho = max((len(f) for f in filas), default=0)
    anchos = []
    for j in range(ancho):
        largo = max((len(str(f[j])) for f in filas if j < len(f) and f[j] is not None),
                    default=8)
        anchos.append(min(60, max(8, largo + 2)))
    cols = "".join(
        f'<col min="{j + 1}" max="{j + 1}" width="{w}" customWidth="1"/>'
        for j, w in enumerate(anchos)
    )
    filas_xml = []
    for i, fila in enumerate(filas):
        celdas = "".join(_celda(f"{_col(j)}{i + 1}", v, i == 0) for j, v in enumerate(fila))
        filas_xml.append(f'<row r="{i + 1}">{celdas}</row>')
    congelar = (
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
        'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        if len(filas) > 1 else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{congelar}"
        + (f"<cols>{cols}</cols>" if cols else "")
        + f"<sheetData>{''.join(filas_xml)}</sheetData></worksheet>"
    )


def escribir(ruta: str, hojas: List[Tuple[str, Sequence[Sequence]]]) -> None:
    """Escribe el libro. `hojas` es [(nombre, filas), ...]."""
    if not hojas:
        hojas = [("Hoja1", [])]
    usados: set = set()
    nombres = [_nombre_hoja(n, usados) for n, _ in hojas]
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            _CONTENT_TYPES.format(hojas="\n".join(
                f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.'
                'spreadsheetml.worksheet+xml"/>'
                for i in range(len(hojas))
            )),
        )
        z.writestr("_rels/.rels", _RELS)
        z.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            "<sheets>"
            + "".join(
                f'<sheet name="{escape(n, {chr(34): "&quot;"})}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
                for i, n in enumerate(nombres)
            )
            + "</sheets></workbook>",
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{i + 1}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{i + 1}.xml"/>'
                for i in range(len(hojas))
            )
            + f'<Relationship Id="rId{len(hojas) + 1}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/></Relationships>',
        )
        z.writestr("xl/styles.xml", _STYLES)
        for i, (_n, filas) in enumerate(hojas):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", _hoja(filas))
