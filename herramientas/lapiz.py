"""Herramienta lápiz: dibujo a mano alzada sobre el documento.

Los trazos se guardan en coordenadas del documento (no de la pantalla),
así acompañan al texto cuando se hace scroll y se pueden volcar al PDF.

El modelo de trazos no es un widget: el propio editor pinta los trazos en
su paintEvent y captura el mouse cuando el lápiz está activo. (Antes había
un widget superpuesto al viewport, pero producía parpadeos en los bordes
de las imágenes.)
"""

from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QPixmap

COLORES_LAPIZ = {
    "Negro": "#000000",
    "Rojo": "#d11111",
    "Azul": "#1133cc",
}
GROSOR_LAPIZ = 2

# Modo resaltador del lápiz: trazo grueso y semitransparente (#AARRGGBB),
# pensado para marcar sobre una página de PDF importada, aunque sirve
# igual sobre cualquier hoja. Se serializa como un trazo más.
COLORES_RESALTADOR = {
    "Resaltador amarillo": "#66ffee55",
    "Resaltador verde": "#6644cc66",
    "Resaltador rosa": "#66ff69c0",
}
GROSOR_RESALTADOR = 14


@dataclass
class Trazo:
    color: str = "#000000"
    grosor: int = GROSOR_LAPIZ
    puntos: list = field(default_factory=list)  # [(x, y) en coords del documento]

    def a_dict(self) -> dict:
        return {"color": self.color, "grosor": self.grosor, "puntos": self.puntos}

    @staticmethod
    def desde_dict(d: dict) -> "Trazo":
        return Trazo(d["color"], d["grosor"], [tuple(p) for p in d["puntos"]])


class ModeloTrazos:
    """Colección de trazos del documento actual."""

    def __init__(self, al_cambiar=None):
        self.trazos: list[Trazo] = []
        self.color = COLORES_LAPIZ["Negro"]
        self.grosor = GROSOR_LAPIZ  # el modo resaltador lo engrosa
        # callback para repintar la vista cuando cambia el modelo
        self._al_cambiar = al_cambiar or (lambda: None)

    def nuevo_trazo(self) -> Trazo:
        trazo = Trazo(color=self.color, grosor=self.grosor)
        self.trazos.append(trazo)
        return trazo

    def deshacer_trazo(self) -> None:
        if self.trazos:
            self.trazos.pop()
            self._al_cambiar()

    def borrar_todo(self) -> None:
        self.trazos.clear()
        self._al_cambiar()

    def hay_trazos(self) -> bool:
        return bool(self.trazos)

    def a_lista(self) -> list[dict]:
        return [t.a_dict() for t in self.trazos]

    def cargar_lista(self, datos: list[dict]) -> None:
        self.trazos = [Trazo.desde_dict(d) for d in datos]
        self._al_cambiar()


def cursor_lapiz() -> QCursor:
    """Cursor con forma de lápiz dibujado a mano (no depende de temas)."""
    pix = QPixmap(24, 24)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#5a3d1b"), 1))
    p.setBrush(QColor("#f2c14e"))
    p.drawPolygon([QPoint(2, 22), QPoint(5, 14), QPoint(16, 3),
                   QPoint(21, 8), QPoint(10, 19), QPoint(2, 22)])
    p.setBrush(QColor("#333333"))
    p.drawPolygon([QPoint(2, 22), QPoint(4, 16), QPoint(8, 20), QPoint(2, 22)])
    p.end()
    return QCursor(pix, 2, 22)


def dibujar_trazo(painter: QPainter, trazo: Trazo,
                  escala: float = 1.0, desplazamiento_y: float = 0.0) -> None:
    """Pinta un trazo. Con `escala` ≠ 1 sirve también para el exportador PDF."""
    if not trazo.puntos:
        return
    pen = QPen(QColor(trazo.color), max(trazo.grosor * escala, 1.0))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)

    camino = QPainterPath()
    x0, y0 = trazo.puntos[0]
    camino.moveTo(x0 * escala, y0 * escala - desplazamiento_y)
    if len(trazo.puntos) == 1:
        camino.lineTo(x0 * escala + 0.5, y0 * escala - desplazamiento_y)
    for x, y in trazo.puntos[1:]:
        camino.lineTo(x * escala, y * escala - desplazamiento_y)
    painter.drawPath(camino)
