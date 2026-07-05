#!/usr/bin/env python3
"""Creador de Documentos — editor minimalista con exportación a PDF y DOCX.

Uso:  python3 main.py [archivo.cdoc]
"""

import sys

from PySide6.QtWidgets import QApplication

from core import documento
from ui.ventana import VentanaPrincipal


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Creador de Documentos")

    ventana = VentanaPrincipal()

    if len(sys.argv) > 1 and sys.argv[1].endswith(documento.EXTENSION):
        ventana.abrir_archivo(sys.argv[1])
    else:
        ventana.ofrecer_recuperacion()

    ventana.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
