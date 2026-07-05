"""Fuentes disponibles en el editor.

Solo las necesarias: tres clásicas que piden los documentos formales y la
fuente de los papers de arXiv (Latin Modern / Computer Modern).

En Ubuntu no existen Arial/Times/Calibri reales, pero fontconfig las
sustituye automáticamente por sus equivalentes métricos (Liberation Sans,
Liberation Serif, Carlito), así que se pueden usar los nombres canónicos:
al exportar a DOCX el nombre queda como "Arial" y en Windows se ve la
fuente real.
"""

FUENTES = [
    "Arial",
    "Times New Roman",
    "Calibri",
    "Cambria",
    "Latin Modern Roman",
]

FUENTE_POR_DEFECTO = "Arial"
TAMANO_POR_DEFECTO = 12

TAMANOS = [8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 28, 32, 36]
