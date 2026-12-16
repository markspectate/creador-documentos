"""Prueba de la exportación a PDF: abre un cuaderno sintético, lo exporta y
lee el PDF con QtPdf para medir lo que salió de verdad.

- Texto en px y en pt: mismo tamaño en el PDF.
- Cuadro de texto flotante: tamaño de letra correcto.
- Formas fuera del área de texto (en el margen de la hoja): no se recortan.
- .cdoc con una hoja pasada: al abrirlo se reparte y no se pierde el final.

Cada caso se repite con hoja lisa y con cuadriculada + margen de cuaderno.
Todo el contenido es sintético (se arma acá, en una carpeta temporal).

Ejecutar:  QT_QPA_PLATFORM=offscreen .venv/bin/python tests/prueba_pdf.py
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import documento as modulo_documento
from core import preferencias
preferencias.RUTA = os.path.join(tempfile.mkdtemp(prefix="creador-prefs-"),
                                 "config.json")
modulo_documento.RUTA_RECUPERACION = os.path.join(
    os.path.dirname(preferencias.RUTA), "recuperacion.cdoc")

from PySide6.QtCore import QSize
from PySide6.QtGui import QTextCursor, QTextFormat
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

from core import documento
from core.editor import ANCHO_CONTENIDO, MARGEN_DOCUMENTO
from exportadores.pdf import MARGEN_MM, ExportadorPDF
from ui.ventana import VentanaPrincipal

PT_POR_MM = 72 / 25.4
PT_POR_PX = 160 * PT_POR_MM / ANCHO_CONTENIDO  # px del editor -> pt del PDF
ESCALA_RENDER = 2  # píxeles de la imagen renderizada por pt

# Punta de la flecha en coords del editor: dentro del margen visual de la
# hoja (se puede dibujar ahí en pantalla), fuera del área de texto.
PUNTA = (4.0, 4.0)

RENGLONES = [f"Renglón {i:03d}: relleno sintético para pasarse de la hoja."
             for i in range(150)] + ["ULTIMORENGLON"]

CONFIGURACIONES = {
    "hoja lisa": {"tipo": "lisa", "margen_cuaderno": False},
    "cuadriculada + margen de cuaderno": {
        "tipo": "cuadriculada", "margen_cuaderno": True, "sangria_mm": 20},
}


def armar_cdoc(ruta: str, hoja: dict) -> None:
    """Hoja 1: texto en px y en pt, un cuadro de texto y una flecha que
    sale del área de texto. Hoja 2: más renglones de los que entran."""
    marcas = ('<p><span style="font-size:16px">MARCAPX</span></p>'
              '<p><span style="font-size:12pt">MARCAPT</span></p>')
    formas = [
        {"tipo": "texto", "x1": 120, "y1": 300, "x2": 290, "y2": 360,
         "color": "#000000", "texto": "CUADROTEXTO"},
        {"tipo": "flecha", "x1": 80, "y1": 80, "x2": PUNTA[0], "y2": PUNTA[1],
         "color": "#000000", "texto": ""},
    ]
    pasada = "".join(f"<p>{r}</p>" for r in RENGLONES)
    datos = {"version": 2, "hoja": hoja, "paginas": [
        {"html": f"<html><body>{marcas}</body></html>", "recursos": {},
         "trazos": [], "formas": formas},
        {"html": f"<html><body>{pasada}</body></html>", "recursos": {},
         "trazos": [], "formas": []},
    ]}
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False)


def alto_de(pdf: QPdfDocument, marca: str) -> float | None:
    """Alto (pt) de la caja del texto `marca` en el PDF, o None si no está."""
    for pagina in range(pdf.pageCount()):
        texto = pdf.getAllText(pagina).text()
        indice = texto.find(marca)
        if indice >= 0:
            seleccion = pdf.getSelectionAtIndex(pagina, indice, len(marca))
            return seleccion.boundingRectangle().height()
    return None


def hay_tinta_en_la_punta(pdf: QPdfDocument) -> bool:
    """Renderiza la página 1 y busca píxeles oscuros alrededor de la punta
    de la flecha (el patrón de hoja es gris claro y no cuenta)."""
    tamano = pdf.pagePointSize(0)
    imagen = pdf.render(0, QSize(round(tamano.width() * ESCALA_RENDER),
                                 round(tamano.height() * ESCALA_RENDER)))
    origen = MARGEN_MM * PT_POR_MM  # esquina del área de texto, en pt
    cx = (origen + (PUNTA[0] - MARGEN_DOCUMENTO) * PT_POR_PX) * ESCALA_RENDER
    cy = (origen + (PUNTA[1] - MARGEN_DOCUMENTO) * PT_POR_PX) * ESCALA_RENDER
    radio = 6
    for x in range(round(cx) - radio, round(cx) + radio + 1):
        for y in range(round(cy) - radio, round(cy) + radio + 1):
            # El fondo del render es transparente (negro con alfa 0).
            color = imagen.pixelColor(x, y)
            if color.alpha() > 128 and color.lightness() < 90:
                return True
    return False


def texto_completo(pdf: QPdfDocument) -> str:
    return "\n".join(pdf.getAllText(p).text() for p in range(pdf.pageCount()))


def probar(app, nombre: str, hoja: dict, carpeta: str) -> list[str]:
    fallas = []

    def comprobar(condicion: bool, mensaje: str) -> None:
        print(f"{'OK ' if condicion else 'MAL'} [{nombre}] {mensaje}")
        if not condicion:
            fallas.append(f"[{nombre}] {mensaje}")

    ruta_cdoc = os.path.join(carpeta, f"{hoja['tipo']}.cdoc")
    armar_cdoc(ruta_cdoc, hoja)

    ventana = VentanaPrincipal()
    ventana.show()
    ventana.paleta.hide()
    ventana.abrir_archivo(ruta_cdoc)
    # El reparto de lo que no entra es diferido y en cascada.
    for _ in range(50):
        app.processEvents()

    # Al abrir, los px pasan a pt: se vuelve a poner MARCAPX en px para
    # probar que el PDF dibuja bien el texto en px de verdad.
    primera = ventana.paginas[0]
    inicio = primera.toPlainText().index("MARCAPX")
    cursor = QTextCursor(primera.document())
    cursor.setPosition(inicio)
    cursor.setPosition(inicio + len("MARCAPX"), QTextCursor.MoveMode.KeepAnchor)
    formato = cursor.charFormat()
    formato.clearProperty(QTextFormat.Property.FontPointSize)
    formato.setProperty(QTextFormat.Property.FontPixelSize, 16)
    cursor.setCharFormat(formato)
    cursor.setPosition(inicio + 1)
    en_px = cursor.charFormat()
    assert (en_px.intProperty(QTextFormat.Property.FontPixelSize) == 16
            and not en_px.hasProperty(QTextFormat.Property.FontPointSize)), \
        "MARCAPX no quedó en px antes de exportar"

    ruta_pdf = os.path.join(carpeta, f"{hoja['tipo']}.pdf")
    ExportadorPDF().exportar(documento.paginas_con_contenido(ventana.paginas),
                             ruta_pdf)
    ventana._marcar_guardado()
    ventana.close()

    pdf = QPdfDocument()
    pdf.load(ruta_pdf)
    assert pdf.status() == QPdfDocument.Status.Ready, "no se pudo leer el PDF"

    alto_px = alto_de(pdf, "MARCAPX")
    alto_pt = alto_de(pdf, "MARCAPT")
    comprobar(alto_px is not None and alto_pt is not None
              and 0.8 < alto_px / alto_pt < 1.25,
              f"texto de 16px y de 12pt con alto parecido "
              f"(16px: {alto_px or 0:.1f} pt, 12pt: {alto_pt or 0:.1f} pt)")

    alto_cuadro = alto_de(pdf, "CUADROTEXTO")
    comprobar(alto_cuadro is not None and alto_cuadro < 15,
              f"cuadro de texto de menos de 15 pt de alto "
              f"({alto_cuadro if alto_cuadro is not None else 'no está'}"
              f"{' pt' if alto_cuadro is not None else ''})")

    comprobar(hay_tinta_en_la_punta(pdf),
              "la flecha que sale del área de texto llega entera al PDF")

    comprobar("ULTIMORENGLON" in texto_completo(pdf),
              f"el último renglón de la hoja pasada está en el PDF "
              f"({pdf.pageCount()} páginas)")
    pdf.close()
    return fallas


def main() -> None:
    app = QApplication(sys.argv)
    carpeta = tempfile.mkdtemp(prefix="creador-pdf-")
    fallas = []
    for nombre, hoja in CONFIGURACIONES.items():
        fallas += probar(app, nombre, hoja, carpeta)
    if fallas:
        print(f"\n{len(fallas)} comprobaciones fallaron.")
        sys.exit(1)
    print("\nTodo en orden.")


if __name__ == "__main__":
    main()
