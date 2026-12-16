"""Salida de la memoria de cálculo a PDF, ODT o HTML.

Todo con lo que ya trae Qt: `QTextDocument` entiende el HTML de
`core.memoria`, `QPdfWriter` (de QtGui, sin depender de QtPrintSupport) lo
pagina en A4 y `QTextDocumentWriter` lo guarda como ODT, que Word y LibreOffice
abren y dejan editar.
"""

from __future__ import annotations

import os

from qgis.PyQt.QtCore import QMarginsF, QSizeF
from qgis.PyQt.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument, \
    QTextDocumentWriter

from ..compat import buscar_enum
from ..core.i18n import tr

FORMATOS = {
    ".pdf": "PDF",
    ".odt": "ODT (Word, LibreOffice)",
    ".html": "HTML",
}


def filtro_dialogo() -> str:
    return ";;".join(
        [
            "PDF (*.pdf)",
            "Documento ODT, se abre en Word (*.odt)",
            "Página HTML (*.html)",
        ]
    )


def _documento(html: str) -> QTextDocument:
    doc = QTextDocument()
    doc.setHtml(html)
    return doc


def a_pdf(html: str, ruta: str) -> None:
    doc = _documento(html)
    pdf = QPdfWriter(ruta)
    # a 96 ppp, la misma resolución con la que QTextDocument maqueta las
    # letras: con otra, el texto sale escalado (a 150 ppp, al 64 %)
    pdf.setResolution(96)
    a4 = QPageSize(buscar_enum(QPageSize, "A4"))
    retrato = buscar_enum(QPageLayout, "Portrait")
    milimetro = buscar_enum(QPageLayout, "Millimeter")
    pdf.setPageLayout(QPageLayout(a4, retrato, QMarginsF(18, 15, 15, 15), milimetro))
    pdf.setTitle(tr("Memoria de cálculo hidráulico"))
    pdf.setCreator("AGROFT Riego")
    # el documento se pagina con el tamaño útil de la página, en puntos del
    # propio escritor; sin esto QTextDocument usa su ancho por defecto y la
    # tabla sale diminuta en una esquina de la hoja
    rect = pdf.pageLayout().paintRectPixels(pdf.resolution())
    doc.setPageSize(QSizeF(rect.width(), rect.height()))
    imprimir = getattr(doc, "print_", None) or doc.print
    imprimir(pdf)


def a_odt(html: str, ruta: str) -> bool:
    escritor = QTextDocumentWriter(ruta)
    escritor.setFormat(b"odf")
    return bool(escritor.write(_documento(html)))


def a_html(html: str, ruta: str) -> None:
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(html)


def exportar(html: str, ruta: str) -> str:
    """Escribe según la extensión. Devuelve la ruta final (con extensión)."""
    base, ext = os.path.splitext(ruta)
    ext = ext.lower()
    if ext not in FORMATOS:
        ext = ".pdf"
        ruta = base + ext
    if ext == ".pdf":
        a_pdf(html, ruta)
    elif ext == ".odt":
        if not a_odt(html, ruta):
            raise OSError(f"No se pudo escribir {ruta}")
    else:
        a_html(html, ruta)
    return ruta
