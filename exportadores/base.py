"""Interfaz común de los exportadores."""


class Exportador:
    nombre = ""     # texto del menú, ej. "PDF"
    extension = ""  # ej. ".pdf"
    filtro = ""     # filtro del diálogo de archivo, ej. "PDF (*.pdf)"

    def exportar(self, paginas: list, ruta: str) -> str | None:
        """Exporta el cuaderno a `ruta`.

        `paginas` es la lista de hojas (EditorTexto), una por página; cada
        una trae su documento, sus recursos de imagen, sus trazos del
        lápiz y el modelo de hoja compartido (`.hoja`).

        Devuelve None si salió todo bien, o un texto de aviso si la
        exportación se completó con alguna limitación que el usuario
        debería conocer."""
        raise NotImplementedError
