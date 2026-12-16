"""Exportación a DOCX (Word) con python-docx.

Recorre el documento de Qt bloque por bloque y fragmento por fragmento,
traduciendo cada formato a su equivalente de Word: títulos a estilos
Heading, listas a List Bullet/Number, resaltado al subrayador de Word,
imágenes y fórmulas como imágenes incrustadas.

Limitación conocida: los trazos del lápiz no se incluyen (Word no tiene un
equivalente de dibujo libre superpuesto que python-docx pueda escribir).
El exportador lo avisa al terminar.
"""

import io

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX
from docx.shared import Inches, Pt, RGBColor
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QTextFormat, QTextListFormat

from core import fuentes
from exportadores.base import Exportador

ALINEACIONES = {
    Qt.AlignmentFlag.AlignLeft: WD_ALIGN_PARAGRAPH.LEFT,
    Qt.AlignmentFlag.AlignHCenter: WD_ALIGN_PARAGRAPH.CENTER,
    Qt.AlignmentFlag.AlignRight: WD_ALIGN_PARAGRAPH.RIGHT,
    Qt.AlignmentFlag.AlignJustify: WD_ALIGN_PARAGRAPH.JUSTIFY,
}

RESALTADOS = {
    "#ffee55": WD_COLOR_INDEX.YELLOW,
    "#aaf0aa": WD_COLOR_INDEX.BRIGHT_GREEN,
    "#ffb6e1": WD_COLOR_INDEX.PINK,
    "#8fd3ff": WD_COLOR_INDEX.TURQUOISE,
    "#ff9d9d": WD_COLOR_INDEX.RED,
    "#d9aaff": WD_COLOR_INDEX.VIOLET,
    "#ffc266": WD_COLOR_INDEX.DARK_YELLOW,
    "#66cc77": WD_COLOR_INDEX.GREEN,
}

LISTAS_NUMERADAS = {
    QTextListFormat.Style.ListDecimal,
    QTextListFormat.Style.ListLowerAlpha,
    QTextListFormat.Style.ListUpperAlpha,
    QTextListFormat.Style.ListLowerRoman,
    QTextListFormat.Style.ListUpperRoman,
}

# Ancho de un nivel de sangría de Qt (indentWidth = 40 px a 96 dpi).
PULGADAS_POR_NIVEL = 40 / 96
DPI_PANTALLA = 96

# Salto de linea suave (Shift+Enter) de Qt: U+2028.
SALTO_SUAVE = chr(0x2028)


class ExportadorDOCX(Exportador):
    nombre = "Word (DOCX)"
    extension = ".docx"
    filtro = "Documento de Word (*.docx)"

    def exportar(self, paginas, ruta: str) -> str | None:
        docx = Document()

        normal = docx.styles["Normal"]
        normal.font.name = fuentes.FUENTE_POR_DEFECTO
        normal.font.size = Pt(fuentes.TAMANO_POR_DEFECTO)

        for numero, pagina in enumerate(paginas):
            if numero > 0:
                salto = docx.add_paragraph()
                salto.add_run().add_break(WD_BREAK.PAGE)
            bloque = pagina.document().begin()
            while bloque.isValid():
                self._exportar_bloque(docx, pagina, bloque)
                bloque = bloque.next()
            # Las imágenes libres (detrás/delante del texto) van en línea
            # al final de su hoja: python-docx no escribe imágenes flotantes.
            for imagen in pagina.imagenes_libres.imagenes:
                datos = pagina.imagen_de_recurso(imagen.nombre)
                if datos is not None:
                    docx.add_paragraph().add_run().add_picture(
                        io.BytesIO(datos),
                        width=Inches(imagen.ancho / DPI_PANTALLA))

        docx.save(ruta)

        avisos = []
        if any(p.trazos.hay_trazos() for p in paginas):
            avisos.append("los trazos del lápiz")
        if any(p.formas.hay_formas() for p in paginas):
            avisos.append("las formas")
        if any(p.fondo_pdf is not None for p in paginas):
            avisos.append("las páginas de PDF importadas")
        if any(p.imagenes_libres.hay() for p in paginas):
            avisos.append("la posición de las imágenes detrás/delante del "
                          "texto (van en línea al final de su hoja)")
        if not paginas[0].hoja.es_lisa():
            avisos.append("el tipo de hoja (rayas/cuadrícula/margen)")
        if avisos:
            return (f"{' y '.join(avisos).capitalize()} no se incluyen en el "
                    "DOCX (sí se incluyen en el PDF).")
        return None

    # ------------------------------------------------------------------

    def _exportar_bloque(self, docx, editor, bloque) -> None:
        formato_bloque = bloque.blockFormat()
        nivel_titulo = formato_bloque.headingLevel()
        lista = bloque.textList()

        if nivel_titulo:
            parrafo = docx.add_paragraph(style=f"Heading {min(nivel_titulo, 3)}")
        elif lista is not None:
            estilo_lista = lista.format().style()
            numerada = estilo_lista in LISTAS_NUMERADAS
            parrafo = docx.add_paragraph(
                style="List Number" if numerada else "List Bullet"
            )
        else:
            parrafo = docx.add_paragraph()

        alineacion = formato_bloque.alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask
        if alineacion in ALINEACIONES:
            parrafo.alignment = ALINEACIONES[alineacion]

        if formato_bloque.indent() and lista is None:
            parrafo.paragraph_format.left_indent = Inches(
                formato_bloque.indent() * PULGADAS_POR_NIVEL
            )
        if formato_bloque.textIndent():
            parrafo.paragraph_format.first_line_indent = Inches(
                formato_bloque.textIndent() / DPI_PANTALLA
            )

        iterador = bloque.begin()
        while not iterador.atEnd():
            fragmento = iterador.fragment()
            if fragmento.isValid():
                self._exportar_fragmento(parrafo, editor, fragmento, nivel_titulo)
            iterador += 1

    def _exportar_fragmento(self, parrafo, editor, fragmento, nivel_titulo) -> None:
        formato = fragmento.charFormat()

        if formato.isImageFormat():
            self._exportar_imagen(parrafo, editor, formato.toImageFormat())
            return

        texto = fragmento.text()
        for indice, parte in enumerate(texto.split(SALTO_SUAVE)):
            run = parrafo.add_run(parte)
            if indice:
                run.add_break()

            run.bold = formato.fontWeight() > QFont.Weight.Medium
            run.italic = formato.fontItalic()
            run.underline = formato.fontUnderline()

            familias = formato.fontFamilies()
            if familias:
                run.font.name = familias[0]
            # Texto con tamaño en px (pegado de la web): va primero porque
            # es el que Qt usa para dibujar. Al reabrir un .cdoc el fragmento
            # trae además los pt del <body>, así que fontPointSize() no da 0.
            # El editor diagrama a 96 dpi: 1 px = 0,75 pt.
            tamano_px = formato.intProperty(QTextFormat.Property.FontPixelSize)
            if tamano_px:
                run.font.size = Pt(tamano_px * 72 / 96)
            elif formato.fontPointSize():
                run.font.size = Pt(formato.fontPointSize())

            if formato.hasProperty(QTextFormat.Property.ForegroundBrush):
                color = formato.foreground().color()
                run.font.color.rgb = RGBColor(color.red(), color.green(), color.blue())
            elif nivel_titulo:
                # Evita el azul que Word aplica por defecto a los Heading.
                run.font.color.rgb = RGBColor(0, 0, 0)

            if formato.background().style() != Qt.BrushStyle.NoBrush:
                nombre_color = formato.background().color().name().lower()
                run.font.highlight_color = RESALTADOS.get(
                    nombre_color, WD_COLOR_INDEX.YELLOW
                )

    def _exportar_imagen(self, parrafo, editor, formato_imagen) -> None:
        datos = editor.imagen_de_recurso(formato_imagen.name())
        if datos is None:
            return
        run = parrafo.add_run()
        ancho_px = formato_imagen.width()
        if ancho_px > 0:
            run.add_picture(io.BytesIO(datos), width=Inches(ancho_px / DPI_PANTALLA))
        else:
            run.add_picture(io.BytesIO(datos))
