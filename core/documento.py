"""Formato nativo de guardado (.cdoc).

PDF y DOCX son exportaciones de solo ida; este formato guarda el cuaderno
completo y editable. Es un JSON plano, fácil de versionar y de migrar.

Versión 2 (hojas independientes):
    {"version": 2, "hoja": {...}, "paginas": [
        {"html": ..., "recursos": {nombre: base64}, "trazos": [...],
         "formas": [...], "imagenes": [...],
         "fondo": base64 opcional (página de PDF importada)},
        ...
    ]}

La versión 1 (una hoja continua) se migra al cargar: el contenido se
reparte en hojas usando los mismos saltos de página que calculaba el
editor continuo, y cada trazo del lápiz se asigna a la hoja donde empieza.
"""

import base64
import json
import os

EXTENSION = ".cdoc"
VERSION = 2

# Copia de recuperación: la ventana la escribe cada tanto mientras haya
# cambios sin guardar y la borra al guardar o cerrar bien. Si al arrancar
# existe, la sesión anterior terminó mal y se ofrece recuperarla.
RUTA_RECUPERACION = os.path.join(
    os.path.expanduser("~"), ".cache", "creador-documentos",
    "recuperacion" + EXTENSION,
)


def borrar_recuperacion() -> None:
    try:
        os.remove(RUTA_RECUPERACION)
    except OSError:
        pass


def pagina_vacia(editor) -> bool:
    """True si la hoja no tiene texto, ni imágenes, ni trazos, ni formas,
    ni una página de PDF de fondo."""
    return (editor.document().characterCount() <= 1
            and not editor.trazos.hay_trazos()
            and not editor.formas.hay_formas()
            and editor.fondo_pdf is None
            and not editor.imagenes_libres.hay())


def paginas_con_contenido(paginas: list) -> list:
    """Recorta las hojas vacías del final (deja al menos una)."""
    fin = len(paginas)
    while fin > 1 and pagina_vacia(paginas[fin - 1]):
        fin -= 1
    return paginas[:fin]


def guardar(ruta: str, paginas: list, hoja) -> None:
    """Guarda las hojas (lista de EditorTexto) y el modelo de hoja."""
    datos_paginas = []
    for pagina in paginas_con_contenido(paginas):
        pagina.limpiar_recursos_huerfanos()
        datos_pagina = {
            "html": pagina.toHtml(),
            "recursos": {
                nombre: base64.b64encode(contenido).decode()
                for nombre, contenido in pagina.recursos.items()
            },
            "trazos": pagina.trazos.a_lista(),
            "formas": pagina.formas.a_lista(),
            "imagenes": pagina.imagenes_libres.a_lista(),
        }
        # Página de PDF de fondo: solo si la hay (clave opcional, así los
        # .cdoc sin PDF quedan idénticos a los de versiones anteriores).
        if pagina.fondo_pdf is not None:
            datos_pagina["fondo"] = base64.b64encode(pagina.fondo_pdf).decode()
        datos_paginas.append(datos_pagina)
    datos = {"version": VERSION, "hoja": hoja.a_dict(), "paginas": datos_paginas}
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False)


def cargar(ruta: str) -> dict:
    """Lee un .cdoc y devuelve datos en formato v2 (migrando si es v1):
    {"hoja": {...}, "paginas": [{"html", "recursos" (bytes), "trazos"}]}.
    La ventana construye los editores a partir de esto."""
    with open(ruta, encoding="utf-8") as archivo:
        datos = json.load(archivo)

    if datos.get("version", 1) < 2:
        return _migrar_v1(datos)

    return {
        "hoja": datos.get("hoja") or {},
        "paginas": [
            {
                "html": p["html"],
                "recursos": {
                    nombre: base64.b64decode(contenido)
                    for nombre, contenido in p.get("recursos", {}).items()
                },
                "trazos": p.get("trazos", []),
                "formas": p.get("formas", []),
                "imagenes": p.get("imagenes", []),
                "fondo": (base64.b64decode(p["fondo"])
                          if p.get("fondo") else None),
            }
            for p in datos.get("paginas", [])
        ] or [{"html": "", "recursos": {}, "trazos": [], "formas": [],
               "imagenes": [], "fondo": None}],
    }


def _migrar_v1(datos: dict) -> dict:
    """Reparte un documento continuo (v1) en hojas independientes."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QTextCursor

    from core.editor import EditorTexto, MARGEN_DOCUMENTO

    recursos = {
        nombre: base64.b64decode(contenido)
        for nombre, contenido in datos.get("recursos", {}).items()
    }

    editor = EditorTexto()
    editor.conversion_inline = False
    for nombre, contenido in recursos.items():
        editor.registrar_recurso(nombre, contenido)
    editor.setHtml(datos.get("html", ""))

    documento = editor.document()
    layout = documento.documentLayout()
    saltos = editor._posiciones_saltos()

    # Posición de carácter donde empieza cada hoja nueva.
    cortes = [0]
    for y in saltos:
        posicion = layout.hitTest(QPointF(0, y + 1), Qt.HitTestAccuracy.FuzzyHit)
        if posicion > cortes[-1]:
            cortes.append(posicion)
    cortes.append(documento.characterCount() - 1)

    # HTML de cada hoja, vía fragmentos (conservan formato e imágenes).
    paginas = []
    tops = [float(MARGEN_DOCUMENTO)] + saltos
    for i in range(len(cortes) - 1):
        cursor = QTextCursor(documento)
        cursor.setPosition(cortes[i])
        cursor.setPosition(cortes[i + 1], QTextCursor.MoveMode.KeepAnchor)
        html = cursor.selection().toHtml()
        paginas.append({
            "html": html,
            "recursos": {n: d for n, d in recursos.items() if n in html},
            "trazos": [],
            "formas": [],  # la v1 no tenía formas
            "imagenes": [],  # ni imágenes libres
        })

    # Cada trazo va a la hoja donde empieza, en coordenadas de esa hoja.
    for trazo in datos.get("trazos", []):
        if not trazo.get("puntos"):
            continue
        y0 = trazo["puntos"][0][1]
        indice = 0
        for i, top in enumerate(tops):
            if y0 >= top:
                indice = i
        if indice >= len(paginas):
            indice = len(paginas) - 1
        desplazado = dict(trazo)
        desplazado["puntos"] = [
            (x, y - tops[indice] + MARGEN_DOCUMENTO) for x, y in trazo["puntos"]
        ]
        paginas[indice]["trazos"].append(desplazado)

    editor.deleteLater()
    return {"hoja": datos.get("hoja") or {}, "paginas": paginas}
