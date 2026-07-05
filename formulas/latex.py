"""Renderizado de fórmulas LaTeX a imágenes PNG.

Usa el motor mathtext de matplotlib con el set de fuentes Computer Modern
(el mismo aspecto que los papers de arXiv). No necesita un proceso LaTeX
externo, así que el render es instantáneo y sirve para la vista previa en
vivo del diálogo de fórmulas.

mathtext cubre la matemática inline habitual (fracciones, integrales,
subíndices, letras griegas, matrices simples). No soporta entornos como
\\begin{align}; si algún día hace falta, se puede agregar acá un renderer
alternativo vía pdflatex sin tocar el resto del programa.

El código LaTeX original se guarda codificado en el nombre del recurso de
imagen (formula://<base64>), de modo que sobrevive al guardado del .cdoc y
permite reeditar la fórmula con doble clic.
"""

import base64
import io

import matplotlib

matplotlib.use("Agg")
from matplotlib import rcParams
from matplotlib.figure import Figure

rcParams["mathtext.fontset"] = "cm"

DPI_RENDER = 300
DPI_PANTALLA = 96
PREFIJO_RECURSO = "formula://"


def limpiar(latex: str) -> str:
    """Quita los envoltorios opcionales: dobles llaves {{...}} y signos $."""
    latex = latex.strip()
    if latex.startswith("{{") and latex.endswith("}}"):
        latex = latex[2:-2]
    return latex.strip().strip("$").strip()


def renderizar(latex: str, tamano_pt: int = 12) -> bytes:
    """Devuelve un PNG transparente con la fórmula. Lanza ValueError si el
    código LaTeX no es válido para mathtext. Acepta el código pelado, entre
    $...$ o entre dobles llaves {{...}}."""
    latex = limpiar(latex)
    if not latex:
        raise ValueError("La fórmula está vacía.")

    figura = Figure(figsize=(0.1, 0.1))
    figura.text(0, 0, f"${latex}$", fontsize=tamano_pt)
    buffer = io.BytesIO()
    try:
        figura.savefig(buffer, format="png", dpi=DPI_RENDER,
                       transparent=True, bbox_inches="tight", pad_inches=0.02)
    except Exception as error:
        raise ValueError(f"LaTeX inválido: {error}") from error
    return buffer.getvalue()


def nombre_recurso(latex: str) -> str:
    """Codifica el código LaTeX dentro del nombre del recurso de imagen."""
    codificado = base64.urlsafe_b64encode(limpiar(latex).encode()).decode()
    return f"{PREFIJO_RECURSO}{codificado}.png"


def latex_de_recurso(nombre: str) -> str | None:
    """Recupera el código LaTeX desde un nombre de recurso, si lo es."""
    if not nombre.startswith(PREFIJO_RECURSO):
        return None
    codificado = nombre[len(PREFIJO_RECURSO):].removesuffix(".png")
    try:
        return base64.urlsafe_b64decode(codificado.encode()).decode()
    except Exception:
        return None


def escala_pantalla() -> float:
    """Factor para mostrar la imagen renderizada a 300 dpi en tamaño natural."""
    return DPI_PANTALLA / DPI_RENDER
