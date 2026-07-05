"""Bloques de código con colores (estilo Obsidian).

Se insertan con el botón </> de la barra o escribiendo un cerco al estilo
Markdown directamente en la hoja:

    ```python
    def hola():
        return 42
    ```

Al completar la línea del cierre, el bloque se convierte solo en código
coloreado. Los colores se aplican como formato de texto común (quedan
"horneados"): se guardan en el .cdoc y salen en el PDF y el DOCX sin
lógica extra.

La paleta es la clásica del tema claro de VS Code —el esquema más visto
hoy—: palabras clave azules, strings bordó, comentarios verdes, números
verde oscuro, funciones marrón.
"""

from pygments import lex
from pygments.lexers import get_lexer_by_name
from pygments.token import Token
from PySide6.QtGui import QColor, QTextBlockFormat, QTextCharFormat, QTextCursor

# Etiqueta visible -> nombre de lexer de Pygments (menú del botón </>)
LENGUAJES = {
    "SQL": "sql",
    "Python": "python",
    "C++": "cpp",
    "JavaScript": "javascript",
}

# Alias aceptados después de ``` (como en Markdown/Obsidian)
ALIAS = {
    "sql": "sql",
    "python": "python", "py": "python",
    "cpp": "cpp", "c++": "cpp",
    "javascript": "javascript", "js": "javascript",
}

FONDO_BLOQUE = "#f6f8fa"   # gris suave, como los bloques de GitHub/Obsidian
COLOR_BASE = "#24292f"     # texto sin categoría (identificadores, etc.)
TAMANO_CODIGO = 10         # pt: un poco menor que el texto normal
# Qt usa la primera familia disponible: Consolas en Windows, DejaVu/Liberation
# en Linux. La lista entera viaja en el .cdoc, así que el mismo documento
# elige bien en cada sistema.
FUENTES_MONO = ["Consolas", "DejaVu Sans Mono", "Liberation Mono", "monospace"]

# Colores por tipo de token (tema claro de VS Code). La búsqueda sube por
# los padres del token: Token.Keyword.Constant hereda el de Token.Keyword.
COLORES = {
    Token.Keyword: "#0000ff",
    Token.Operator.Word: "#0000ff",       # and / or / not / in
    Token.String: "#a31515",
    Token.Comment: "#008000",
    Token.Number: "#098658",
    Token.Name.Function: "#795e26",
    Token.Name.Decorator: "#795e26",
    Token.Name.Class: "#267f99",
    Token.Name.Builtin: "#267f99",
    Token.Name.Exception: "#267f99",
}


def lenguaje_de_cerco(linea: str) -> str | None:
    """Si `linea` abre un cerco de código (```python, ```js, …) devuelve
    el nombre del lexer; si no, None."""
    linea = linea.strip()
    if not linea.startswith("```"):
        return None
    return ALIAS.get(linea[3:].strip().lower())


def _color_de(token) -> str:
    while token is not None:
        if token in COLORES:
            return COLORES[token]
        token = token.parent
    return COLOR_BASE


def insertar_codigo(cursor: QTextCursor, codigo: str, lenguaje: str) -> None:
    """Inserta `codigo` coloreado donde está `cursor`: bloques con fondo
    gris y fuente monoespaciada, un bloque por línea. Si el código queda
    al final del documento, agrega un párrafo normal después para poder
    seguir escribiendo fuera del bloque."""
    lexer = get_lexer_by_name(lenguaje)

    formato_bloque = QTextBlockFormat()
    formato_bloque.setBackground(QColor(FONDO_BLOQUE))

    base = QTextCharFormat()
    base.setFontFamilies(FUENTES_MONO)
    base.setFontFixedPitch(True)
    base.setFontPointSize(TAMANO_CODIGO)
    base.setForeground(QColor(COLOR_BASE))

    # Pygments agrega siempre un salto de línea final que no está en el
    # código original: se recorta para no dejar un renglón gris vacío.
    piezas = list(lex(codigo, lexer))
    if piezas and piezas[-1][1].endswith("\n"):
        tipo, texto = piezas[-1]
        piezas[-1] = (tipo, texto[:-1])

    cursor.beginEditBlock()
    if cursor.block().text():
        cursor.insertBlock()
    cursor.setBlockFormat(formato_bloque)
    cursor.setCharFormat(base)
    for tipo, texto in piezas:
        if not texto:
            continue
        formato = QTextCharFormat(base)
        formato.setForeground(QColor(_color_de(tipo)))
        cursor.insertText(texto, formato)
    if cursor.atEnd():
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
    cursor.endEditBlock()
