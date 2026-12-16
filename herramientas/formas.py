"""Formas geométricas flotantes: rectángulos, triángulos, flechas y líneas.

A diferencia de las imágenes (ancladas al texto), las formas viven en
coordenadas de la hoja, como los trazos del lápiz: se insertan en el
centro y se arrastran a cualquier parte, encima o alrededor del texto.
Son contornos sin relleno, así el texto de abajo sigue leyéndose.

El editor es quien maneja el mouse: clic cerca del contorno selecciona
(aparecen manijas), arrastrar el contorno mueve, arrastrar una manija
redimensiona (o mueve un extremo, en flechas y líneas) y Supr borra.
"""

import math
from dataclasses import dataclass

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QAbstractTextDocumentLayout, QColor, QFont, QImage, QPainter, QPalette,
    QPen, QPolygonF, QTextDocument,
)

from core import fuentes

# etiqueta del menú -> (tipo interno, ancho y alto al insertar)
CATALOGO = {
    "Cuadrado": ("rectangulo", 110, 110),
    "Rectángulo": ("rectangulo", 170, 100),
    "Triángulo": ("triangulo", 140, 110),
    "Flecha": ("flecha", 150, 0),
    "Línea": ("linea", 150, 0),
    "Cuadro de texto": ("texto", 170, 60),
}

TAMANO_LETRA_TEXTO = 10  # pt del cuadro de texto flotante

COLORES_FORMA = {
    "Negro": "#000000",
    "Rojo": "#d11111",
    "Azul": "#1133cc",
}

GROSOR_FORMA = 2
TOLERANCIA = 6.0    # distancia al contorno que cuenta como "clic encima"
LARGO_PUNTA = 12.0  # lado de la punta de la flecha


@dataclass
class Forma:
    tipo: str  # "rectangulo" | "triangulo" | "flecha" | "linea" | "texto"
    x1: float
    y1: float
    x2: float
    y2: float
    color: str = "#000000"
    texto: str = ""  # solo para tipo "texto"

    # Para rectángulo/triángulo/texto (x1,y1)-(x2,y2) es la caja; para
    # flecha y línea son los extremos (el orden importa: la punta va en p2).

    def a_dict(self) -> dict:
        return {"tipo": self.tipo, "x1": self.x1, "y1": self.y1,
                "x2": self.x2, "y2": self.y2, "color": self.color,
                "texto": self.texto}

    @staticmethod
    def desde_dict(d: dict) -> "Forma":
        return Forma(d["tipo"], d["x1"], d["y1"], d["x2"], d["y2"],
                     d.get("color", "#000000"), d.get("texto", ""))

    def es_segmento(self) -> bool:
        return self.tipo in ("flecha", "linea")

    def caja(self) -> QRectF:
        return QRectF(QPointF(self.x1, self.y1),
                      QPointF(self.x2, self.y2)).normalized()

    def _lados(self) -> list[QLineF]:
        """Segmentos que componen el contorno (para dibujo y hit-test)."""
        if self.es_segmento():
            return [QLineF(self.x1, self.y1, self.x2, self.y2)]
        r = self.caja()
        if self.tipo == "triangulo":
            apice = QPointF(r.center().x(), r.top())
            izq = QPointF(r.left(), r.bottom())
            der = QPointF(r.right(), r.bottom())
            return [QLineF(apice, izq), QLineF(izq, der), QLineF(der, apice)]
        return [
            QLineF(r.topLeft(), r.topRight()),
            QLineF(r.topRight(), r.bottomRight()),
            QLineF(r.bottomRight(), r.bottomLeft()),
            QLineF(r.bottomLeft(), r.topLeft()),
        ]

    def contiene(self, punto: QPointF) -> bool:
        """True si el punto cae sobre el contorno (con tolerancia). El
        cuadro de texto se agarra desde cualquier punto de su caja."""
        if self.tipo == "texto":
            return self.caja().adjusted(-TOLERANCIA, -TOLERANCIA,
                                        TOLERANCIA, TOLERANCIA).contains(punto)
        return any(_distancia_a_segmento(punto, lado) <= TOLERANCIA
                   for lado in self._lados())

    def manijas(self) -> dict[str, QPointF]:
        if self.es_segmento():
            return {"p1": QPointF(self.x1, self.y1),
                    "p2": QPointF(self.x2, self.y2)}
        r = self.caja()
        return {"tl": r.topLeft(), "tr": r.topRight(),
                "bl": r.bottomLeft(), "br": r.bottomRight()}

    def mover(self, dx: float, dy: float) -> None:
        self.x1 += dx
        self.y1 += dy
        self.x2 += dx
        self.y2 += dy

    def mover_manija(self, nombre: str, x: float, y: float) -> None:
        """Lleva la manija `nombre` a (x, y). Para las cajas se asume el
        almacenamiento normalizado (x1<=x2, y1<=y2); normalizar() vuelve
        a ordenar al soltar por si el arrastre las dio vuelta."""
        if nombre in ("p1", "tl"):
            self.x1, self.y1 = x, y
        elif nombre in ("p2", "br"):
            self.x2, self.y2 = x, y
        elif nombre == "tr":
            self.x2, self.y1 = x, y
        elif nombre == "bl":
            self.x1, self.y2 = x, y

    def normalizar(self) -> None:
        if not self.es_segmento():
            self.x1, self.x2 = min(self.x1, self.x2), max(self.x1, self.x2)
            self.y1, self.y2 = min(self.y1, self.y2), max(self.y1, self.y2)


class ModeloFormas:
    """Colección de formas de una hoja."""

    def __init__(self):
        self.formas: list[Forma] = []

    def hay_formas(self) -> bool:
        return bool(self.formas)

    def quitar(self, forma: Forma) -> None:
        if forma in self.formas:
            self.formas.remove(forma)

    def a_lista(self) -> list[dict]:
        return [f.a_dict() for f in self.formas]

    def cargar_lista(self, datos: list[dict]) -> None:
        self.formas = [Forma.desde_dict(d) for d in datos]


_DISPOSITIVO_96_DPI = None


def _dispositivo_96_dpi() -> QImage:
    """Imagen de 96 dpi para diagramar el cuadro de texto siempre igual,
    pinte sobre la pantalla o sobre la impresora (el painter escala)."""
    global _DISPOSITIVO_96_DPI
    if _DISPOSITIVO_96_DPI is None:
        _DISPOSITIVO_96_DPI = QImage(1, 1, QImage.Format.Format_ARGB32)
        puntos_por_metro = round(96 / 0.0254)
        _DISPOSITIVO_96_DPI.setDotsPerMeterX(puntos_por_metro)
        _DISPOSITIVO_96_DPI.setDotsPerMeterY(puntos_por_metro)
    return _DISPOSITIVO_96_DPI


def _dibujar_texto(painter: QPainter, forma: Forma) -> None:
    """Mismo código para pantalla y PDF: fuente fija del editor y
    diagramado a 96 dpi, así los renglones cortan igual en los dos."""
    documento = QTextDocument()
    documento.setDocumentMargin(0)
    documento.documentLayout().setPaintDevice(_dispositivo_96_dpi())
    fuente = QFont(fuentes.FUENTE_POR_DEFECTO)
    fuente.setPointSizeF(TAMANO_LETRA_TEXTO)
    documento.setDefaultFont(fuente)
    documento.setPlainText(forma.texto)
    caja = forma.caja()
    documento.setTextWidth(caja.width())
    contexto = QAbstractTextDocumentLayout.PaintContext()
    contexto.palette.setColor(QPalette.ColorRole.Text, QColor(forma.color))
    painter.save()
    painter.translate(caja.topLeft())
    documento.documentLayout().draw(painter, contexto)
    painter.restore()


def dibujar_forma(painter: QPainter, forma: Forma) -> None:
    if forma.tipo == "texto":
        _dibujar_texto(painter, forma)
        return
    painter.setPen(QPen(QColor(forma.color), GROSOR_FORMA,
                        Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if forma.tipo == "rectangulo":
        painter.drawRect(forma.caja())
        return
    if forma.tipo == "triangulo":
        r = forma.caja()
        painter.drawPolygon(QPolygonF([
            QPointF(r.center().x(), r.top()),
            QPointF(r.left(), r.bottom()),
            QPointF(r.right(), r.bottom()),
        ]))
        return
    painter.drawLine(QLineF(forma.x1, forma.y1, forma.x2, forma.y2))
    if forma.tipo == "flecha":
        angulo = math.atan2(forma.y2 - forma.y1, forma.x2 - forma.x1)
        for desvio in (math.pi * 5 / 6, -math.pi * 5 / 6):
            painter.drawLine(QLineF(
                forma.x2, forma.y2,
                forma.x2 + LARGO_PUNTA * math.cos(angulo + desvio),
                forma.y2 + LARGO_PUNTA * math.sin(angulo + desvio),
            ))


def _distancia_a_segmento(p: QPointF, s: QLineF) -> float:
    vx, vy = s.dx(), s.dy()
    largo2 = vx * vx + vy * vy
    if largo2 == 0:
        return math.hypot(p.x() - s.x1(), p.y() - s.y1())
    t = ((p.x() - s.x1()) * vx + (p.y() - s.y1()) * vy) / largo2
    t = max(0.0, min(1.0, t))
    return math.hypot(p.x() - (s.x1() + t * vx), p.y() - (s.y1() + t * vy))
