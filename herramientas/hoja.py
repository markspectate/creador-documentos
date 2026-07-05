"""Tipos de hoja: lisa, rayada, cuadriculada y margen de cuaderno.

El patrón se dibuja detrás del texto en el editor y también en el PDF
exportado (la gracia es poder armar cuadernos). El margen de cuaderno es
independiente del patrón: agrega una línea vertical a la izquierda estilo
cuaderno escolar y corre el texto a su derecha (en la franja no se puede
escribir ni dibujar). La sangría de esa línea se ajusta arrastrándola (o
arrastrando la flechita de arriba); el editor es quien maneja ese mouse.

El patrón se ancla a la esquina superior izquierda del área de contenido
de cada página, así cada hoja del PDF sale igual y en pantalla el patrón
se reinicia en cada salto de página.
"""

import math

from PySide6.QtCore import QLineF
from PySide6.QtGui import QColor, QPainter, QPen

TIPO_LISA = "lisa"
TIPO_RAYADA = "rayada"
TIPO_CUADRICULADA = "cuadriculada"

# nombre visible -> identificador (lo usa el menú de la ventana)
TIPOS = {
    "Lisa": TIPO_LISA,
    "Rayada": TIPO_RAYADA,
    "Cuadriculada": TIPO_CUADRICULADA,
}

PASO_RAYA_MM = 8         # separación de renglones
PASO_CUADRICULA_MM = 5   # lado del cuadradito
SANGRIA_POR_DEFECTO_MM = 20
SANGRIA_MINIMA_MM = 5
SANGRIA_MAXIMA_MM = 60

COLOR_PATRON_CLARO = "#d4d4d4"   # rayas/cuadrícula sobre página blanca
COLOR_PATRON_OSCURO = "#3c3c3c"  # ídem sobre página negra
COLOR_MARGEN_CLARO = "#e08a8a"   # línea de margen (rojo suave de cuaderno)
COLOR_MARGEN_OSCURO = "#7e4646"


class ModeloHoja:
    """Estado del tipo de hoja del documento.

    Las distancias internas están en píxeles del editor; `px_por_mm` es la
    escala del área de contenido (el .cdoc guarda la sangría en mm para no
    depender de ella)."""

    def __init__(self, px_por_mm: float):
        self.px_por_mm = px_por_mm
        self.tipo = TIPO_LISA
        self.margen_cuaderno = False
        self.sangria = SANGRIA_POR_DEFECTO_MM * px_por_mm

    def es_lisa(self) -> bool:
        """True si no hay nada que dibujar."""
        return self.tipo == TIPO_LISA and not self.margen_cuaderno

    def paso_px(self) -> float:
        """Separación del patrón, o 0 si la hoja no lleva rayas."""
        if self.tipo == TIPO_RAYADA:
            return PASO_RAYA_MM * self.px_por_mm
        if self.tipo == TIPO_CUADRICULADA:
            return PASO_CUADRICULA_MM * self.px_por_mm
        return 0.0

    def fijar_sangria(self, px: float) -> None:
        minimo = SANGRIA_MINIMA_MM * self.px_por_mm
        maximo = SANGRIA_MAXIMA_MM * self.px_por_mm
        self.sangria = max(minimo, min(px, maximo))

    def a_dict(self) -> dict:
        return {
            "tipo": self.tipo,
            "margen_cuaderno": self.margen_cuaderno,
            "sangria_mm": self.sangria / self.px_por_mm,
        }

    def cargar_dict(self, datos: dict) -> None:
        tipo = datos.get("tipo", TIPO_LISA)
        self.tipo = tipo if tipo in TIPOS.values() else TIPO_LISA
        self.margen_cuaderno = bool(datos.get("margen_cuaderno", False))
        self.fijar_sangria(
            datos.get("sangria_mm", SANGRIA_POR_DEFECTO_MM) * self.px_por_mm
        )


def dibujar_pagina(painter: QPainter, modelo: ModeloHoja,
                   ancla_x: float, ancla_y: float,
                   izquierda: float, derecha: float,
                   arriba: float, abajo: float,
                   oscuro: bool = False) -> None:
    """Dibuja el patrón de una página en el rectángulo
    [izquierda..derecha] × [arriba..abajo], anclado en (ancla_x, ancla_y)
    (la esquina superior izquierda del área de contenido). Las coordenadas
    van en píxeles del editor; para el PDF se escala el painter antes."""
    paso = modelo.paso_px()
    if paso > 0:
        color = QColor(COLOR_PATRON_OSCURO if oscuro else COLOR_PATRON_CLARO)
        painter.setPen(QPen(color, 1))
        k = math.floor((arriba - ancla_y) / paso) + 1
        y = ancla_y + k * paso
        while y < abajo:
            painter.drawLine(QLineF(izquierda, y, derecha, y))
            y += paso
        if modelo.tipo == TIPO_CUADRICULADA:
            k = math.floor((izquierda - ancla_x) / paso) + 1
            x = ancla_x + k * paso
            while x < derecha:
                painter.drawLine(QLineF(x, arriba, x, abajo))
                x += paso

    if modelo.margen_cuaderno:
        color = QColor(COLOR_MARGEN_OSCURO if oscuro else COLOR_MARGEN_CLARO)
        painter.setPen(QPen(color, 1.2))
        x = ancla_x + modelo.sangria
        painter.drawLine(QLineF(x, arriba, x, abajo))
