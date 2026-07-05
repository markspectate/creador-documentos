"""Herramienta resaltador: fondo de color sobre el texto seleccionado."""

from PySide6.QtGui import QBrush, QColor, QTextCharFormat
from PySide6.QtWidgets import QTextEdit

# Tonos de marcador: fuertes pero claros, para que el texto negro se lea.
COLORES_RESALTADO = {
    "Amarillo": "#ffee55",
    "Verde": "#aaf0aa",
    "Rosa": "#ffb6e1",
    "Azul": "#8fd3ff",
    "Rojo": "#ff9d9d",
    "Violeta": "#d9aaff",
    "Naranja": "#ffc266",
    "Verde oscuro": "#66cc77",
}


def aplicar_resaltado(editor: QTextEdit, color: str | None) -> None:
    """Aplica el color de fondo a la selección. Con `color=None` lo quita."""
    formato = QTextCharFormat()
    if color is None:
        formato.setBackground(QBrush())  # sin pincel = sin fondo
    else:
        formato.setBackground(QColor(color))
    editor.textCursor().mergeCharFormat(formato)
