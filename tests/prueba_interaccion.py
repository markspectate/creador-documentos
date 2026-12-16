"""Prueba de interacción con mouse simulado (QTest), sin abrir ventanas.

Ejecutar:  QT_QPA_PLATFORM=offscreen .venv/bin/python tests/prueba_interaccion.py
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Config y recuperación aparte: que las pruebas no toquen los del usuario.
import tempfile
from core import documento as modulo_documento
from core import preferencias
preferencias.RUTA = os.path.join(tempfile.mkdtemp(prefix="creador-prefs-"),
                                 "config.json")
modulo_documento.RUTA_RECUPERACION = os.path.join(
    os.path.dirname(preferencias.RUTA), "recuperacion.cdoc")

from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QTextCursor, QTextFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core import documento
from ui.ventana import VentanaPrincipal


def _alto_renglon(pagina, texto: str) -> float:
    bloque = pagina.document().findBlock(pagina.toPlainText().index(texto))
    return bloque.layout().lineAt(0).height()


def _formato_de(pagina, texto: str):
    cursor = QTextCursor(pagina.document())
    cursor.setPosition(pagina.toPlainText().index(texto) + 1)
    return cursor.charFormat()


def probar_tamanos_px(app) -> None:
    """Texto con tamaño en px (pegado de la web): se pasa a pt al abrir y
    al pegar, así el combo de tamaño y los estilos lo pueden cambiar."""
    carpeta = tempfile.mkdtemp(prefix="creador-px-")
    ruta = os.path.join(carpeta, "px.cdoc")
    # El <body> como lo escribe la app al guardar: con él, el texto en px
    # queda con pt y px a la vez al abrir (el caso que fallaba).
    html = ('<html><body style=" font-family:\'Arial\'; font-size:12pt; '
            'font-weight:400; font-style:normal;"><p>Renglón normal</p>'
            '<p><span style="font-size:16px">Texto de 16px</span></p>'
            '</body></html>')
    ruta_estilo = os.path.join(carpeta, "px-estilo.cdoc")
    for destino in (ruta, ruta_estilo):
        with open(destino, "w", encoding="utf-8") as archivo:
            json.dump({"version": 2, "hoja": {}, "paginas": [
                {"html": html, "recursos": {}, "trazos": [], "formas": []}]},
                archivo, ensure_ascii=False)

    ventana = VentanaPrincipal()
    ventana.show()
    ventana.paleta.hide()
    ventana.abrir_archivo(ruta)
    for _ in range(5):
        app.processEvents()
    assert not ventana._modificado(), \
        "abrir un .cdoc con px lo marcó como modificado sin mover nada"
    print("OK  abrir un .cdoc con texto en px no lo marca como modificado")

    # Elegir 24 en el combo: el renglón crece en el momento
    pagina = ventana.paginas[0]
    alto_antes = _alto_renglon(pagina, "Texto de 16px")
    cursor = pagina.textCursor()
    cursor.setPosition(pagina.toPlainText().index("Texto de 16px"))
    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                        QTextCursor.MoveMode.KeepAnchor)
    pagina.setTextCursor(cursor)
    ventana._editor_con_foco = pagina
    ventana.combo_tamano.setCurrentText("24")
    ventana._tamano_elegido(0)
    app.processEvents()
    alto_despues = _alto_renglon(pagina, "Texto de 16px")
    assert alto_despues > alto_antes * 1.4, \
        f"elegir 24 no cambió el renglón en pantalla ({alto_antes} → {alto_despues})"
    # ... y queda igual al guardar y reabrir
    documento.guardar(ruta, ventana.paginas, ventana.modelo_hoja)
    ventana.abrir_archivo(ruta)
    for _ in range(5):
        app.processEvents()
    alto_reabierto = _alto_renglon(ventana.paginas[0], "Texto de 16px")
    assert abs(alto_reabierto - alto_despues) < 1, \
        f"al reabrir cambió el tamaño ({alto_despues} → {alto_reabierto})"
    print(f"OK  texto de 16px de un .cdoc: elegir 24 lo agranda en el momento "
          f"({alto_antes:g} → {alto_despues:g} px) y se mantiene al reabrir")

    # Pegar un texto de 22px: queda en 16,5 pt y un Ctrl+Z lo saca
    pagina = ventana.paginas[0]
    cursor = pagina.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    pagina.setTextCursor(cursor)
    texto_antes = pagina.toPlainText()
    mime = QMimeData()
    mime.setHtml('<p><span style="font-size:22px">Pegado de 22px</span></p>')
    pagina.insertFromMimeData(mime)
    app.processEvents()
    formato = _formato_de(pagina, "Pegado de 22px")
    px = formato.intProperty(QTextFormat.Property.FontPixelSize)
    assert not px and formato.fontPointSize() == 16.5, \
        f"el pegado de 22px quedó con px={px}, pt={formato.fontPointSize()}"
    pagina.deshacer()
    app.processEvents()
    assert pagina.toPlainText() == texto_antes, \
        f"un Ctrl+Z no sacó el pegado: {pagina.toPlainText()!r}"
    print("OK  pegar texto de 22px lo deja en 16,5 pt y un Ctrl+Z lo saca")

    # Aplicar el estilo "Título" al texto de 16px: crece en el momento
    ventana.abrir_archivo(ruta_estilo)
    for _ in range(5):
        app.processEvents()
    pagina = ventana.paginas[0]
    alto_antes = _alto_renglon(pagina, "Texto de 16px")
    cursor = pagina.textCursor()
    cursor.setPosition(pagina.toPlainText().index("Texto de 16px") + 1)
    pagina.setTextCursor(cursor)
    ventana._editor_con_foco = pagina
    ventana._aplicar_estilo("Título")
    app.processEvents()
    alto_despues = _alto_renglon(pagina, "Texto de 16px")
    assert alto_despues > alto_antes * 1.4, \
        f"el estilo Título no cambió el renglón en pantalla ({alto_antes} → {alto_despues})"
    print(f"OK  estilo Título sobre texto de 16px de un .cdoc: crece en el momento "
          f"({alto_antes:g} → {alto_despues:g} px)")

    ventana._marcar_guardado()
    ventana.close()


def main() -> None:
    app = QApplication(sys.argv)
    ventana = VentanaPrincipal()
    ventana.show()
    editor = ventana.paginas[0]  # la hoja 1 del cuaderno
    ventana._editor_con_foco = editor

    cursor = editor.textCursor()
    cursor.insertText("Antes ")
    imagen = QImage(200, 100, QImage.Format.Format_RGB32)
    imagen.fill(QColor("#cc4444"))
    editor.insertar_imagen(imagen)
    cursor = editor.textCursor()
    cursor.insertText(" después")
    app.processEvents()

    # Centro de la imagen en coordenadas del viewport: el carácter de la
    # imagen está en la posición 6 ("Antes " tiene 6 caracteres).
    pos_img = 6
    c1 = editor.textCursor()
    c1.setPosition(pos_img)
    c2 = editor.textCursor()
    c2.setPosition(pos_img + 1)
    r1, r2 = editor.cursorRect(c1), editor.cursorRect(c2)
    centro = QPoint((r1.left() + r2.left()) // 2, (r1.top() + r1.bottom()) // 2)

    # --- Un clic selecciona la imagen ---------------------------------
    QTest.mouseClick(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, centro)
    sel = editor.textCursor()
    assert sel.hasSelection() and (sel.selectionStart(), sel.selectionEnd()) == (pos_img, pos_img + 1), \
        f"el clic no seleccionó la imagen: {sel.selectionStart()}-{sel.selectionEnd()}"
    print("OK  un clic selecciona la imagen (lista para arrastrar/borrar)")

    # --- Doble clic emite la señal para redimensionar ------------------
    # Se desconecta el manejador real para que no abra el diálogo modal.
    editor.imagen_doble_clic.disconnect(ventana._imagen_doble_clic)
    recibido = []
    editor.imagen_doble_clic.connect(lambda pos, fmt: recibido.append((pos, fmt)))
    QTest.mouseDClick(editor.viewport(), Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier, centro)
    assert recibido, "el doble clic sobre la imagen no emitió la señal"
    posicion, formato = recibido[0]
    assert posicion == pos_img + 1
    print("OK  doble clic sobre la imagen emite la señal de edición")

    # --- Redimensionar cambia el formato --------------------------------
    editor.redimensionar_imagen(posicion, formato, 120, 60)
    c = editor.textCursor()
    c.setPosition(pos_img + 1)
    nuevo = c.charFormat().toImageFormat()
    assert (nuevo.width(), nuevo.height()) == (120, 60), \
        f"el tamaño no cambió: {nuevo.width()}x{nuevo.height()}"
    print("OK  redimensionar la imagen cambia su tamaño")

    # --- Manijas: arrastrar la esquina redimensiona con proporción fija ---
    # Deselecciona (un clic sobre una imagen ya seleccionada inicia el
    # arrastre para moverla, no la re-selecciona).
    c_limpio = editor.textCursor()
    c_limpio.clearSelection()
    editor.setTextCursor(c_limpio)
    # La imagen ahora mide 120x60: recalcular su centro antes del clic.
    r1, r2 = editor.cursorRect(c1), editor.cursorRect(c2)
    centro = QPoint((r1.left() + r2.left()) // 2, (r1.top() + r1.bottom()) // 2)
    QTest.mouseClick(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, centro)
    rect = editor._rect_seleccion()
    assert rect is not None, "la imagen seleccionada no tiene marco"
    assert (rect.width(), rect.height()) == (120, 60), \
        f"rect inesperado: {rect.width()}x{rect.height()}"
    esquina = rect.bottomRight().toPoint()
    destino = QPoint(round(rect.left()) + 180, round(rect.top()) + 90)
    QTest.mousePress(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, esquina)
    assert editor._redimension is not None, "el clic en la manija no inició la redimensión"
    QTest.mouseMove(editor.viewport(), destino)
    QTest.mouseRelease(editor.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, destino)
    c = editor.textCursor()
    c.setPosition(pos_img + 1)
    fmt = c.charFormat().toImageFormat()
    assert (fmt.width(), fmt.height()) == (180, 90), \
        f"la manija no redimensionó bien: {fmt.width()}x{fmt.height()}"
    sel = editor.textCursor()
    assert (sel.selectionStart(), sel.selectionEnd()) == (pos_img, pos_img + 1), \
        "la imagen perdió la selección tras redimensionar"
    print("OK  arrastrar la manija de esquina redimensiona manteniendo proporción")

    # Deselecciona antes de la prueba siguiente.
    c_fin = editor.textCursor()
    c_fin.clearSelection()
    editor.setTextCursor(c_fin)

    # --- Clic en texto normal NO selecciona la imagen -------------------
    c_texto = editor.textCursor()
    c_texto.setPosition(2)
    r_texto = editor.cursorRect(c_texto)
    QTest.mouseClick(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier,
                     QPoint(r_texto.left(), r_texto.center().y()))
    assert not editor.textCursor().hasSelection(), \
        "un clic sobre texto común no debería seleccionar nada"
    print("OK  el clic sobre texto normal se comporta como siempre")

    # --- Lápiz: arrastrar dibuja un trazo --------------------------------
    editor.activar_lapiz(True)
    QTest.mousePress(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, QPoint(100, 200))
    QTest.mouseMove(editor.viewport(), QPoint(150, 230))
    QTest.mouseMove(editor.viewport(), QPoint(200, 210))
    QTest.mouseRelease(editor.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, QPoint(200, 210))
    editor.activar_lapiz(False)
    assert editor.trazos.hay_trazos(), "el arrastre con lápiz no dejó trazo"
    assert len(editor.trazos.trazos[0].puntos) >= 2, "el trazo quedó sin recorrido"
    print("OK  el lápiz dibuja trazos con el arrastre del mouse")

    # --- Atajo {{formula}}: se convierte al cerrar las llaves -------------
    from formulas import latex as motor_latex
    fin = editor.textCursor()
    fin.movePosition(fin.MoveOperation.End)
    editor.setTextCursor(fin)
    QTest.keyClicks(editor, " {{x^2+1}}")
    fmt = editor.textCursor().charFormat()
    assert fmt.isImageFormat(), "el atajo {{...}} no insertó la fórmula"
    latex = motor_latex.latex_de_recurso(fmt.toImageFormat().name())
    assert latex == "x^2+1", f"el código guardado no coincide: {latex!r}"
    print("OK  escribir {{x^2+1}} en el texto inserta la fórmula renderizada")

    # Ctrl+Z la devuelve a texto en un solo paso y no la reconvierte
    editor.deshacer()
    assert "{{x^2+1}}" in editor.toPlainText(), "Ctrl+Z no restauró el texto literal"
    QTest.keyClicks(editor, " hola")
    assert "{{x^2+1}}" in editor.toPlainText(), \
        "la fórmula deshecha se reconvirtió sola al seguir escribiendo"
    print("OK  Ctrl+Z deshace la conversión y no se reconvierte sola")

    # Caso del usuario: escribe las llaves vacías primero, vuelve adentro,
    # escribe la fórmula y recién al SALIR de las llaves se convierte.
    QTest.keyClicks(editor, " {{ }}")
    assert "{{ }}" in editor.toPlainText(), \
        "las llaves vacías no deberían convertirse"
    medio = editor.textCursor()
    medio.movePosition(medio.MoveOperation.PreviousCharacter,
                       medio.MoveMode.MoveAnchor, 3)  # adentro de las llaves
    editor.setTextCursor(medio)
    QTest.keyClicks(editor, "a+b")
    assert "a+b" in editor.toPlainText(), \
        "no debería convertirse mientras el cursor está adentro"
    afuera = editor.textCursor()
    afuera.movePosition(afuera.MoveOperation.EndOfBlock)
    editor.setTextCursor(afuera)
    assert "a+b" not in editor.toPlainText(), \
        "no se convirtió al salir de las llaves"
    print("OK  llaves primero, fórmula después: convierte al salir de las llaves")

    # LaTeX inválido queda como texto, sin romper nada
    QTest.keyClicks(editor, " {{\\noexiste{}}")
    assert "noexiste" in editor.toPlainText(), "el LaTeX inválido no debería convertirse"
    print("OK  el LaTeX inválido se deja como texto sin convertir")

    # --- Fondo blanco/negro ----------------------------------------------
    # El fondo lo pinta paintEvent, así que se verifica el píxel renderizado.
    def color_fondo():
        imagen = editor.viewport().grab().toImage()
        # esquina inferior derecha: lejos del texto y de las líneas de hoja
        return imagen.pixelColor(imagen.width() - 3, imagen.height() - 3).name()

    ventana.accion_fondo.setChecked(True)
    assert color_fondo() == "#000000", "no cambió a fondo negro"
    ventana.accion_fondo.setChecked(False)
    assert color_fondo() == "#ffffff", "no volvió a fondo blanco"
    print("OK  el fondo alterna entre blanco y negro")

    # --- Tipo de hoja ------------------------------------------------------
    editor.hoja.tipo = "rayada"
    editor.hoja.margen_cuaderno = True
    editor.aplicar_hoja()
    imagen = editor.viewport().grab().toImage()
    colores = {imagen.pixelColor(x, imagen.height() - 40).name()
               for x in range(imagen.width())}
    assert "#d4d4d4" in colores or any(c != "#ffffff" for c in colores), \
        "no se ven las rayas de la hoja"
    x_margen = round(editor._x_linea_margen())
    cerca = {imagen.pixelColor(x, imagen.height() - 40).name()
             for x in range(x_margen - 2, x_margen + 3)}
    assert any(c != "#ffffff" and c != "#d4d4d4" for c in cerca), \
        f"no se ve la línea del margen de cuaderno: {cerca}"
    from core.editor import MARGEN_DOCUMENTO
    assert (editor.document().rootFrame().frameFormat().leftMargin()
            == MARGEN_DOCUMENTO + editor.hoja.sangria), \
        "el texto no se corrió a la derecha de la línea de margen"
    # Y la posición REAL del texto en el layout debe coincidir con la línea
    # (setDocumentMargin es margen del marco raíz: reemplaza, no suma).
    bloque = editor.document().firstBlock()
    x_texto = editor.document().documentLayout().blockBoundingRect(bloque).x()
    assert abs(x_texto - (MARGEN_DOCUMENTO + editor.hoja.sangria)) < 1, \
        f"el texto quedó en x={x_texto}, la línea en x={MARGEN_DOCUMENTO + editor.hoja.sangria}"

    # Arrastrar la línea del margen mueve la sangría
    sangria_antes = editor.hoja.sangria
    desde = QPoint(x_margen, 200)
    hasta = QPoint(x_margen + 40, 200)
    QTest.mousePress(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, desde)
    assert editor._arrastrando_sangria, "el clic sobre la línea no inició el arrastre"
    QTest.mouseMove(editor.viewport(), hasta)
    QTest.mouseRelease(editor.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, hasta)
    assert abs(editor.hoja.sangria - (sangria_antes + 40)) <= 2, \
        f"la sangría no siguió al arrastre: {editor.hoja.sangria}"
    editor.hoja.cargar_dict({})
    editor.aplicar_hoja()
    print("OK  hoja rayada con margen de cuaderno; la línea se arrastra")

    # --- Hojas independientes ---------------------------------------------
    # Escribir en la hoja 1 generó sola una hoja 2 vacía e independiente.
    assert len(ventana.paginas) >= 2, "no se generó la hoja siguiente"
    hoja2 = ventana.paginas[1]
    hoja2.textCursor().insertText("solo en la hoja dos")
    assert "solo en la hoja dos" not in editor.toPlainText(), \
        "lo escrito en la hoja 2 apareció en la hoja 1"
    print("OK  las hojas son independientes (hoja 2 no toca a la hoja 1)")

    # --- Cuaderno abierto: dos hojas por fila -------------------------------
    ventana.accion_dos_paginas.setChecked(True)
    assert ventana.columnas == 2
    assert len(ventana.paginas) % 2 == 0, "con dos columnas debería haber cantidad par"
    posiciones = [
        ventana.grilla.getItemPosition(ventana.grilla.indexOf(p))[:2]
        for p in ventana.paginas[:4]
    ]
    assert posiciones == [(0, 1), (0, 2), (1, 1), (1, 2)], \
        f"la grilla no quedó 2×2: {posiciones}"
    ventana.accion_dos_paginas.setChecked(False)
    assert ventana.columnas == 1
    print("OK  el botón ◫ arma la grilla de dos hojas por fila (1|2, 3|4)")

    # --- Hoja llena: el cursor sigue solo en la siguiente -------------------
    hoja3 = ventana.paginas[2]
    hoja3.setFocus()
    ventana._editor_con_foco = hoja3
    fin3 = hoja3.textCursor()
    fin3.movePosition(fin3.MoveOperation.End)
    hoja3.setTextCursor(fin3)
    cantidad_antes = len(ventana.paginas)
    for _ in range(80):  # 80 renglones no entran en una hoja
        QTest.keyClick(hoja3, Qt.Key.Key_Return)
        QTest.keyClicks(hoja3, "r")
        if ventana._editor_con_foco is not hoja3:
            break
    else:
        raise AssertionError("la hoja llena nunca pasó el cursor a la siguiente")
    assert not hoja3.desborda(), "la hoja 3 quedó desbordada"
    hoja4 = ventana._editor_con_foco
    assert hoja4 is ventana.paginas[3], "el cursor no siguió en la hoja 4"
    QTest.keyClicks(hoja4, "continuacion")
    assert "continuacion" in hoja4.toPlainText()
    assert "continuacion" not in hoja3.toPlainText()
    assert len(ventana.paginas) > cantidad_antes - 1, "no se generaron hojas nuevas"
    print("OK  al llenarse la hoja, el cursor salta solo a la siguiente")

    # --- Formas flotantes ----------------------------------------------------
    ventana._editor_con_foco = editor
    ventana._insertar_forma("Rectángulo")
    assert len(editor.formas.formas) == 1, "no se insertó la forma"
    forma = editor.formas.formas[0]
    assert editor._forma_seleccionada is forma, "la forma no quedó seleccionada"
    x_antes, y_antes = forma.x1, forma.y1

    # Arrastrar el borde superior la mueve a cualquier parte de la hoja
    borde = QPoint(round((forma.x1 + forma.x2) / 2), round(forma.y1))
    destino = QPoint(borde.x() - 150, borde.y() - 200)
    QTest.mousePress(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, borde)
    assert editor._arrastre_forma is not None, "el clic en el borde no agarró la forma"
    QTest.mouseMove(editor.viewport(), destino)
    QTest.mouseRelease(editor.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, destino)
    assert abs(forma.x1 - (x_antes - 150)) <= 2 and abs(forma.y1 - (y_antes - 200)) <= 2, \
        f"la forma no siguió al arrastre: ({forma.x1}, {forma.y1})"

    # Arrastrar una manija redimensiona
    ancho_antes = forma.x2 - forma.x1
    esquina = QPoint(round(forma.x2), round(forma.y2))
    QTest.mousePress(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, esquina)
    QTest.mouseMove(editor.viewport(), QPoint(esquina.x() + 40, esquina.y() + 30))
    QTest.mouseRelease(editor.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier,
                       QPoint(esquina.x() + 40, esquina.y() + 30))
    assert abs((forma.x2 - forma.x1) - (ancho_antes + 40)) <= 2, \
        "la manija no redimensionó la forma"

    # Supr la borra
    QTest.keyClick(editor, Qt.Key.Key_Delete)
    assert not editor.formas.formas, "Supr no borró la forma seleccionada"
    print("OK  formas: se insertan, se arrastran libres, se redimensionan y Supr borra")

    # --- Gestión de hojas ----------------------------------------------------
    cantidad = len(ventana.paginas)
    editor.gestionar_hoja.emit("despues")
    assert len(ventana.paginas) == cantidad + 1
    assert modulo_documento.pagina_vacia(ventana.paginas[1]), \
        "la hoja insertada después no quedó en la posición 2"
    assert ventana.paginas[0].numero == 1 and ventana.paginas[1].numero == 2

    editor.gestionar_hoja.emit("duplicar")
    duplicada = ventana.paginas[1]
    assert editor.toPlainText() == duplicada.toPlainText(), \
        "la hoja duplicada no copió el texto"
    assert len(duplicada.formas.formas) == len(editor.formas.formas)

    hoja_vacia = ventana.paginas[2]
    assert modulo_documento.pagina_vacia(hoja_vacia)
    hoja_vacia.gestionar_hoja.emit("eliminar")  # vacía: borra sin preguntar
    assert hoja_vacia not in ventana.paginas, "no se eliminó la hoja"
    assert [p.numero for p in ventana.paginas] == list(range(1, len(ventana.paginas) + 1))
    print("OK  gestión de hojas: insertar, duplicar y eliminar renumeran bien")

    # --- Búsqueda Ctrl+F -------------------------------------------------
    objetivo = ventana.paginas[-1]
    fin_busq = objetivo.textCursor()
    fin_busq.movePosition(fin_busq.MoveOperation.End)
    fin_busq.insertText("palabraunica")
    ventana._mostrar_busqueda()
    assert ventana.barra_busqueda.isVisible()
    ventana.campo_busqueda.setText("palabraunica")
    assert "1 coincidencia" in ventana.etiqueta_busqueda.text(), \
        ventana.etiqueta_busqueda.text()
    assert ventana._editor_activo() is objetivo, \
        "la búsqueda no saltó a la hoja de la coincidencia"
    assert objetivo.textCursor().selectedText() == "palabraunica"
    ventana._ocultar_busqueda()
    assert not ventana.barra_busqueda.isVisible()
    print("OK  Ctrl+F encuentra en cualquier hoja y salta a la coincidencia")

    # --- Cuadro de texto flotante ---------------------------------------
    ventana._editor_con_foco = editor
    caja = editor.insertar_forma("texto", 170, 60, "#000000", "etiqueta libre")
    assert caja.texto == "etiqueta libre"
    centro_caja = QPoint(round((caja.x1 + caja.x2) / 2),
                         round((caja.y1 + caja.y2) / 2))
    x_c = caja.x1
    QTest.mousePress(editor.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, centro_caja)
    QTest.mouseMove(editor.viewport(),
                    QPoint(centro_caja.x() + 80, centro_caja.y() - 60))
    QTest.mouseRelease(editor.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier,
                       QPoint(centro_caja.x() + 80, centro_caja.y() - 60))
    assert abs(caja.x1 - (x_c + 80)) <= 2, "el cuadro de texto no se arrastró"
    QTest.keyClick(editor, Qt.Key.Key_Delete)
    assert caja not in editor.formas.formas
    print("OK  el cuadro de texto flotante se arrastra desde cualquier punto")

    # --- Respaldo automático ----------------------------------------------
    editor.textCursor().insertText("cambio para respaldar ")
    ventana._guardar_respaldo()
    assert os.path.exists(modulo_documento.RUTA_RECUPERACION), \
        "no se escribió la copia de recuperación"
    modulo_documento.borrar_recuperacion()
    print("OK  el respaldo automático escribe la copia de recuperación")

    # --- Vista general -------------------------------------------------------
    ventana.accion_vista_general.setChecked(True)
    assert ventana.pila_central.currentIndex() == 1, "no se abrió la vista general"
    ventana._ir_a_hoja(0)
    assert ventana.pila_central.currentIndex() == 0, "el clic no volvió al cuaderno"
    assert ventana._editor_activo() is ventana.paginas[0]
    print("OK  la vista general muestra miniaturas y el clic vuelve a la hoja")

    # --- Puente con Formulator (biblioteca temporal) --------------------------
    from exportadores import formulator as puente
    puente.RUTA_BIBLIOTECA = os.path.join(
        os.path.dirname(preferencias.RUTA), "biblioteca.json")
    biblioteca = puente.cargar_biblioteca()
    puente.agregar_paper(biblioteca, "Estadística", "Cuadernos",
                         "mi cuaderno", "/tmp/x.pdf")
    puente.guardar_biblioteca(biblioteca)
    releida = puente.cargar_biblioteca()
    assert puente.materias(releida) == ["Estadística"]
    assert puente.carpetas(releida, "Estadística") == ["Cuadernos"]
    papers = releida["materias"][0]["carpetas"][0]["papers"]
    assert papers == [{"nombre": "mi cuaderno", "ruta": "/tmp/x.pdf"}]
    puente.agregar_paper(releida, "Estadística", "Cuadernos",
                         "renombrado", "/tmp/x.pdf")
    assert len(releida["materias"][0]["carpetas"][0]["papers"]) == 1, \
        "la misma ruta no debería duplicarse"
    print("OK  puente Formulator: crea materia/carpeta y no duplica papers")

    # --- Personalizar la barra (⚙) ------------------------------------------
    import json
    _, acciones_fuente = ventana.secciones_barra["fuente"]
    assert all(a.isVisible() for a in acciones_fuente)
    ventana._alternar_seccion("fuente", False)
    ventana._alternar_seccion("listas", False)
    assert not any(a.isVisible() for a in acciones_fuente), \
        "el grupo Fuente sigue visible tras ocultarlo"
    with open(preferencias.RUTA, encoding="utf-8") as archivo:
        guardado = json.load(archivo)
    assert set(guardado["barra_ocultas"]) == {"fuente", "listas"}, guardado

    # Una ventana nueva arranca con esos grupos ocultos
    ventana2 = VentanaPrincipal()
    assert not any(a.isVisible() for a in ventana2.secciones_barra["fuente"][1]), \
        "la ventana nueva no respetó el config guardado"
    assert all(a.isVisible() for a in ventana2.secciones_barra["formato"][1])
    ventana2.close()

    ventana._alternar_seccion("fuente", True)
    ventana._alternar_seccion("listas", True)
    assert all(a.isVisible() for a in acciones_fuente)
    print("OK  ⚙ oculta/muestra grupos de la barra y lo recuerda entre sesiones")

    # --- Bloques de código ```lenguaje ... ``` -----------------------------
    from herramientas import codigo as motor_codigo
    hoja_codigo = ventana.paginas[-1]
    hoja_codigo.setFocus()
    ventana._editor_con_foco = hoja_codigo
    fin_cod = hoja_codigo.textCursor()
    fin_cod.movePosition(fin_cod.MoveOperation.End)
    hoja_codigo.setTextCursor(fin_cod)

    QTest.keyClicks(hoja_codigo, "```python")
    QTest.keyClick(hoja_codigo, Qt.Key.Key_Return)
    QTest.keyClicks(hoja_codigo, "if x:")
    QTest.keyClick(hoja_codigo, Qt.Key.Key_Return)
    QTest.keyClicks(hoja_codigo, "    y = 1  # nota")
    QTest.keyClick(hoja_codigo, Qt.Key.Key_Return)
    assert "```python" in hoja_codigo.toPlainText(), \
        "el cerco se convirtió antes de cerrarse"
    QTest.keyClicks(hoja_codigo, "```")

    texto_hoja = hoja_codigo.toPlainText()
    assert "```" not in texto_hoja, "el cerco no se convirtió al cerrarse"
    assert "if x:" in texto_hoja and "y = 1" in texto_hoja

    def formato_en(pagina, fragmento):
        c = pagina.textCursor()
        c.setPosition(pagina.toPlainText().index(fragmento) + 1)
        return c.charFormat()

    assert formato_en(hoja_codigo, "if x").foreground().color().name() == "#0000ff", \
        "el if no quedó azul"
    assert formato_en(hoja_codigo, "# nota").foreground().color().name() == "#008000", \
        "el comentario no quedó verde"
    assert formato_en(hoja_codigo, "if x").fontFamilies() == motor_codigo.FUENTES_MONO
    bloque_cod = hoja_codigo.document().findBlock(texto_hoja.index("if x"))
    assert bloque_cod.blockFormat().background().color().name() == \
        motor_codigo.FONDO_BLOQUE, "el bloque no tiene fondo gris"

    # Ctrl+Z devuelve el texto con los cercos y no se reconvierte solo
    hoja_codigo.deshacer()
    assert "```python" in hoja_codigo.toPlainText(), \
        "deshacer no restauró el cerco literal"
    QTest.keyClicks(hoja_codigo, "z")
    assert "```python" in hoja_codigo.toPlainText(), \
        "el cerco deshecho se reconvirtió solo"
    print("OK  ```python ... ``` se convierte en bloque coloreado; Ctrl+Z lo revierte")

    # --- Paleta flotante -------------------------------------------------
    from herramientas import resaltador
    paleta = ventana.paleta
    assert paleta.isVisible(), "la paleta no arrancó visible"
    boton_amarillo = paleta._columna.itemAt(0).widget()

    # Clic corto sobre el primer botón (amarillo): resalta la selección
    ventana._editor_con_foco = editor
    sel = editor.textCursor()
    sel.setPosition(0)
    sel.setPosition(5, sel.MoveMode.KeepAnchor)
    editor.setTextCursor(sel)
    QTest.mouseClick(boton_amarillo, Qt.MouseButton.LeftButton)
    color_sel = editor.textCursor().charFormat().background().color().name()
    assert color_sel == resaltador.COLORES_RESALTADO["Amarillo"].lower(), \
        f"el clic en la paleta no resaltó: {color_sel}"

    # Arrastrar desde el mismo botón mueve la paleta y cancela el clic
    resaltador.aplicar_resaltado(editor, None)  # limpia para poder verificar
    pos_antes = paleta.pos()
    centro_boton = boton_amarillo.rect().center()
    QTest.mousePress(boton_amarillo, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, centro_boton)
    QTest.mouseMove(boton_amarillo, centro_boton + QPoint(60, 40))
    QTest.mouseRelease(boton_amarillo, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier,
                       centro_boton + QPoint(60, 40))
    assert paleta.pos() == pos_antes + QPoint(60, 40), \
        f"la paleta no siguió al arrastre: {paleta.pos()}"
    assert (editor.textCursor().charFormat().background().style()
            == Qt.BrushStyle.NoBrush), "el arrastre disparó el clic del botón"
    guardado_paleta = json.loads(open(preferencias.RUTA, encoding="utf-8").read())["paleta"]
    assert guardado_paleta["pos"] == [paleta.pos().x(), paleta.pos().y()], \
        "la posición no se guardó tras el arrastre"

    # El botón 🎛 de la barra la oculta y la vuelve a mostrar
    ventana.accion_paleta.setChecked(False)
    assert paleta.isHidden(), "🎛 no ocultó la paleta"
    ventana.accion_paleta.setChecked(True)
    assert paleta.isVisible(), "🎛 no volvió a mostrar la paleta"
    print("OK  paleta flotante: clic aplica, arrastre mueve sin clic, 🎛 alterna")

    probar_tamanos_px(app)

    print("\nTodo en orden.")


if __name__ == "__main__":
    main()
