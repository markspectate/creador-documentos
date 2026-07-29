"""Importación de PDF para anotar.

Cada página del PDF se renderiza a una imagen (con QtPdf, que viene con
PySide6) y queda como FONDO de una hoja del cuaderno: encima se puede
escribir, dibujar con el lápiz, marcar con el resaltador y agregar formas,
con las mismas herramientas de siempre. El fondo se guarda en el .cdoc y
sale en la exportación a PDF, así que el flujo es:

    Abrir PDF para anotar… -> marcar/subrayar -> Exportar a PDF

El render se hace al doble del tamaño de la hoja para que se vea nítido
tanto en pantalla como en el PDF exportado.
"""

from PySide6.QtCore import QBuffer, QIODevice, QSize
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtPdf import QPdfDocument

from core.editor import ALTO_CONTENIDO, ANCHO_CONTENIDO

ESCALA_RENDER = 2  # nitidez: se renderiza al doble y se dibuja achicado


def _tamano_en_hoja(ancho: float, alto: float) -> tuple[float, float]:
    """Tamaño con el que una página de `ancho`×`alto` (en puntos) entra
    entera en el área de contenido de la hoja, manteniendo la proporción."""
    escala = min(ANCHO_CONTENIDO / ancho, ALTO_CONTENIDO / alto)
    return ancho * escala, alto * escala


def importar(ruta: str) -> list[bytes]:
    """Renderiza cada página del PDF y devuelve una lista de PNG (bytes),
    uno por página, listos para usar como fondo de hoja."""
    doc = QPdfDocument()
    estado = doc.load(ruta)
    if estado != QPdfDocument.Error.None_:
        raise ValueError(
            f"No se pudo leer el PDF ({estado.name}). "
            "Si está protegido con contraseña, quitásela primero."
        )

    paginas: list[bytes] = []
    for numero in range(doc.pageCount()):
        tamano = doc.pagePointSize(numero)
        ancho, alto = _tamano_en_hoja(tamano.width(), tamano.height())
        render = doc.render(
            numero,
            QSize(round(ancho * ESCALA_RENDER), round(alto * ESCALA_RENDER)),
        )
        if render.isNull():
            raise ValueError(f"No se pudo renderizar la página {numero + 1}.")

        # QtPdf deja transparente lo que la página no pinta: se compone
        # sobre blanco para que el fondo se vea igual en pantalla (incluso
        # con página negra) y en el PDF exportado.
        imagen = QImage(render.size(), QImage.Format.Format_RGB32)
        imagen.fill(QColor("white"))
        painter = QPainter(imagen)
        painter.drawImage(0, 0, render)
        painter.end()

        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        imagen.save(buffer, "PNG")
        paginas.append(bytes(buffer.data()))
        buffer.close()

    doc.close()
    return paginas
