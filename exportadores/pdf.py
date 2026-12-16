"""Exportación a PDF.

Una hoja del cuaderno = una página A4 con márgenes de 2,5 cm. Cada página
lleva su patrón de hoja (rayas/cuadrícula/margen de cuaderno) de borde a
borde, el texto de esa hoja y sus trazos del lápiz encima. Como el editor
usa el mismo ancho de contenido que la hoja (core.editor.ANCHO_CONTENIDO),
lo que se ve en pantalla cae en el PDF donde se dibujó: el texto se
diagrama en unidades del editor (como en pantalla, así los renglones
cortan igual y los tamaños en px valen lo mismo que en pt) y solo el
painter escala a la resolución de la impresora. Texto, formas, trazos e
imágenes libres se recortan al papel, no al área de texto: en pantalla se
puede dibujar sobre el margen.
"""

from PySide6.QtCore import QMarginsF, QRectF, QUrl
from PySide6.QtGui import (
    QAbstractTextDocumentLayout, QColor, QImage, QPageLayout, QPageSize,
    QPainter, QPalette, QTextDocument,
)
from PySide6.QtPrintSupport import QPrinter

from core.editor import ANCHO_CONTENIDO, MARGEN_DOCUMENTO, rect_fondo_pdf
from exportadores.base import Exportador
from herramientas import hoja as motor_hoja
from herramientas import imagenes as motor_imagenes
from herramientas.formas import dibujar_forma
from herramientas.lapiz import dibujar_trazo

MARGEN_MM = 25


class ExportadorPDF(Exportador):
    nombre = "PDF"
    extension = ".pdf"
    filtro = "PDF (*.pdf)"

    def exportar(self, paginas, ruta: str) -> str | None:
        impresora = QPrinter(QPrinter.PrinterMode.HighResolution)
        impresora.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        impresora.setOutputFileName(ruta)
        impresora.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        impresora.setPageMargins(
            QMarginsF(MARGEN_MM, MARGEN_MM, MARGEN_MM, MARGEN_MM),
            QPageLayout.Unit.Millimeter,
        )

        painter = QPainter()
        if not painter.begin(impresora):
            raise OSError(f"No se pudo escribir en {ruta}")

        rect_pagina = impresora.pageLayout().paintRectPixels(impresora.resolution())
        rect_papel = impresora.pageLayout().fullRectPixels(impresora.resolution())
        ancho_dev = float(rect_pagina.width())
        escala = ancho_dev / ANCHO_CONTENIDO

        # Extensión del papel completo (con márgenes) en unidades del
        # editor, para dibujar el patrón de borde a borde.
        papel_izq = (rect_papel.left() - rect_pagina.left()) / escala
        papel_der = (rect_papel.right() - rect_pagina.left()) / escala
        papel_arr = (rect_papel.top() - rect_pagina.top()) / escala
        papel_aba = (rect_papel.bottom() - rect_pagina.top()) / escala
        papel = QRectF(papel_izq, papel_arr,
                       papel_der - papel_izq, papel_aba - papel_arr)

        hoja = paginas[0].hoja
        sangria = hoja.sangria if hoja.margen_cuaderno else 0.0
        hubo_desborde = False

        for numero, pagina in enumerate(paginas):
            if numero > 0:
                impresora.newPage()
            hubo_desborde = hubo_desborde or pagina.desborda()

            # Página de PDF importada de fondo, en el mismo lugar que en
            # pantalla (rect_fondo_pdf da coords del contenido de la hoja).
            if pagina.imagen_fondo is not None:
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.scale(escala, escala)
                painter.drawImage(rect_fondo_pdf(pagina.imagen_fondo),
                                  pagina.imagen_fondo)
                painter.restore()

            if not hoja.es_lisa():
                painter.save()
                painter.scale(escala, escala)
                motor_hoja.dibujar_pagina(
                    painter, hoja,
                    ancla_x=0.0, ancla_y=0.0,
                    izquierda=papel_izq, derecha=papel_der,
                    arriba=papel_arr, abajo=papel_aba,
                )
                painter.restore()

            # Imágenes detrás del texto (en coords del editor, como el lápiz).
            imagenes_libres = pagina.imagenes_libres
            if imagenes_libres.capa(False):
                self._dibujar_libres(painter, pagina, False, escala, papel)

            # clone() no copia los recursos agregados con addResource, así
            # que las imágenes hay que volver a registrarlas en la copia.
            usados = pagina.recursos_usados()
            documento = pagina.document().clone()
            for nombre, datos in usados.items():
                documento.addResource(
                    QTextDocument.ResourceType.ImageResource,
                    QUrl(nombre),
                    QImage.fromData(datos),
                )
            # Margen de cuaderno: en vez de márgenes de marco, el clon va sin
            # márgenes, más angosto y desplazado por la sangría.
            raiz = documento.rootFrame()
            formato_raiz = raiz.frameFormat()
            formato_raiz.setLeftMargin(0)
            formato_raiz.setRightMargin(0)
            formato_raiz.setTopMargin(0)
            formato_raiz.setBottomMargin(0)
            raiz.setFrameFormat(formato_raiz)
            documento.setDocumentMargin(0)
            # Diagramado con los dpi de la pantalla, como en el editor: con
            # los de la impresora los px no escalan (16px saldría a ~1 pt).
            documento.documentLayout().setPaintDevice(pagina.viewport())
            # Mismo dibujante que en pantalla (aire alrededor de las
            # imágenes con texto alrededor).
            motor_imagenes.instalar_manejador(documento)
            documento.setTextWidth(ANCHO_CONTENIDO - sangria)

            painter.save()
            painter.scale(escala, escala)
            painter.setClipRect(papel)
            painter.translate(sangria, 0)
            # Contexto con texto negro explícito: sin esto, con un tema
            # oscuro del sistema el PDF saldría con letras blancas.
            contexto = QAbstractTextDocumentLayout.PaintContext()
            contexto.palette.setColor(QPalette.ColorRole.Text, QColor("black"))
            documento.documentLayout().draw(painter, contexto)
            painter.restore()

            if imagenes_libres.capa(True):
                self._dibujar_libres(painter, pagina, True, escala, papel)

            if pagina.trazos.trazos or pagina.formas.formas:
                painter.save()
                painter.scale(escala, escala)
                painter.setClipRect(papel)
                # De coordenadas del editor (con margen visual interno) a
                # coordenadas del contenido de la hoja.
                painter.translate(-MARGEN_DOCUMENTO, -MARGEN_DOCUMENTO)
                for trazo in pagina.trazos.trazos:
                    dibujar_trazo(painter, trazo)
                for forma in pagina.formas.formas:
                    dibujar_forma(painter, forma)
                painter.restore()

        painter.end()
        if hubo_desborde:
            return ("Alguna hoja tiene algo más alto que la hoja entera "
                    "(triángulo rojo): en el PDF se corta en el borde del papel.")
        return None

    @staticmethod
    def _dibujar_libres(painter, pagina, delante: bool, escala: float,
                        papel: QRectF) -> None:
        painter.save()
        painter.scale(escala, escala)
        painter.setClipRect(papel)
        painter.translate(-MARGEN_DOCUMENTO, -MARGEN_DOCUMENTO)
        for imagen in pagina.imagenes_libres.capa(delante):
            datos = pagina.imagen_de_recurso(imagen.nombre)
            motor_imagenes.dibujar_imagen(
                painter, imagen.rect(),
                motor_imagenes.a_qimage(datos) if datos else None, imagen.nombre)
        painter.restore()
