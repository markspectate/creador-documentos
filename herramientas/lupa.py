"""Herramienta lupa: ventanita de aumento que sigue al mouse.

Pensada para leer (y anotar con precisión) PDF escaneados con letra
chica: muestra la zona de la hoja bajo el cursor ampliada 2×, 3× o 4×.

La lupa es transparente al mouse (WA_TransparentForMouseEvents), así que
no interfiere: se puede escribir, subrayar con el lápiz o resaltar
mientras está activa, y va mostrando ampliado lo que se está haciendo.
La ventana principal la mueve desde su eventFilter con cada movimiento
del mouse sobre una hoja.

El contenido no es una captura estirada: la hoja se re-renderiza con el
painter escalado, así el texto sale nítido y el fondo de un PDF
importado aprovecha su resolución doble (core/pdf_importar.py). El
render se hace UNA vez por movimiento, a un pixmap propio, en seguir():
renderizar otro widget dentro del propio paintEvent no funciona cuando
a la lupa la pintan vía render()/grab() (render anidado).
"""

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

FACTORES = (2, 3, 4)
FACTOR_POR_DEFECTO = 2

ANCHO_LUPA = 360
ALTO_LUPA = 250
SEPARACION = 24  # distancia entre el cursor y el borde de la lupa, en px

COLOR_BORDE = "#1a73e8"
COLOR_FUERA = "#888888"   # lo que cae fuera de la hoja (fondo del cuaderno)
COLOR_CRUZ = "#809a9a9a"  # marquita en el centro: dónde está el cursor


class Lupa(QWidget):
    """Ventanita flotante con la zona bajo el cursor ampliada."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.factor = FACTOR_POR_DEFECTO
        self._pagina = None      # hoja bajo el cursor (EditorTexto)
        self._punto = QPoint()   # cursor en coords del viewport de la hoja
        self._pixmap: QPixmap | None = None  # zona ya ampliada, lista
        self.setFixedSize(ANCHO_LUPA, ALTO_LUPA)
        self.hide()

    def seguir(self, pagina, punto_viewport: QPoint,
               punto_ventana: QPoint) -> None:
        """Actualiza la zona ampliada y acomoda la lupa cerca del cursor:
        arriba a la derecha, o del lado donde haya lugar en la ventana."""
        self._pagina = pagina
        self._punto = punto_viewport
        self._pixmap = self._renderizar()

        ventana = self.parentWidget()
        x = punto_ventana.x() + SEPARACION
        y = punto_ventana.y() - self.height() - SEPARACION
        if x + self.width() > ventana.width():
            x = punto_ventana.x() - self.width() - SEPARACION
        if y < 0:
            y = punto_ventana.y() + SEPARACION
        self.move(max(0, x), max(0, min(y, ventana.height() - self.height())))
        self.show()
        self.raise_()
        self.update()

    def refrescar(self) -> None:
        """Re-renderiza con el factor actual (tras cambiar el aumento)."""
        if self._pagina is not None:
            self._pixmap = self._renderizar()
        self.update()

    def soltar(self) -> None:
        """Suelta la hoja seguida y se oculta. Llamarla antes de eliminar
        hojas: si no, el próximo render usaría un editor ya destruido."""
        self._pagina = None
        self._pixmap = None
        self.hide()

    def _renderizar(self) -> QPixmap:
        """Pinta la región de la hoja centrada en el cursor, ampliada, en
        un pixmap del tamaño de la lupa."""
        pixmap = QPixmap(self.size())
        pixmap.fill(QColor(COLOR_FUERA))

        # Región de la hoja que entra en la lupa, centrada en el cursor.
        ancho = self.width() / self.factor
        alto = self.height() / self.factor
        origen = QRect(
            round(self._punto.x() - ancho / 2),
            round(self._punto.y() - alto / 2),
            round(ancho), round(alto),
        )

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # Re-renderiza la hoja con el painter escalado (texto vectorial
        # nítido), corrida para que la región arranque en la esquina. La
        # región se limita con el clip del painter: pasar una sourceRegion
        # a render() no pinta nada cuando el widget vive dentro de la
        # ventana (visto en Qt 6 en Windows), el clip sí funciona.
        painter.scale(self.factor, self.factor)
        painter.translate(-origen.x(), -origen.y())
        painter.setClipRect(origen)
        self._pagina.viewport().render(painter, QPoint(0, 0))
        painter.end()
        return pixmap

    def paintEvent(self, _evento) -> None:
        painter = QPainter(self)
        if self._pixmap is not None:
            painter.drawPixmap(0, 0, self._pixmap)
            # Marquita en el centro: ahí está el cursor (útil para apuntar
            # el lápiz o el resaltador mientras se mira la lupa).
            painter.setPen(QPen(QColor(COLOR_CRUZ), 1))
            cx, cy = self.width() // 2, self.height() // 2
            painter.drawLine(cx - 5, cy, cx + 5, cy)
            painter.drawLine(cx, cy - 5, cx, cy + 5)
        else:
            painter.fillRect(self.rect(), QColor(COLOR_FUERA))
        painter.setPen(QPen(QColor(COLOR_BORDE), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self.rect().adjusted(1, 1, -1, -1))
