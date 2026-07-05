"""Registro de exportadores.

Para agregar un formato nuevo: crear un módulo con una clase que herede de
`base.Exportador` y sumarla a `EXPORTADORES`. El menú Archivo se genera a
partir de esta lista, sin tocar la interfaz.
"""

from exportadores.docx_ import ExportadorDOCX
from exportadores.pdf import ExportadorPDF

EXPORTADORES = [ExportadorPDF(), ExportadorDOCX()]
