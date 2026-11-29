"""Prueba de imágenes (modos de ajuste, arrastre, manijas, deshacer) y del
desborde entre hojas (pegar, tipear, insertar), sin abrir ventanas.

Ejecutar:  QT_QPA_PLATFORM=offscreen .venv/bin/python tests/prueba_imagenes_desborde.py
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import documento as modulo_documento
from core import preferencias
preferencias.RUTA = os.path.join(tempfile.mkdtemp(prefix="creador-prefs-"),
                                 "config.json")
modulo_documento.RUTA_RECUPERACION = os.path.join(
    os.path.dirname(preferencias.RUTA), "recuperacion.cdoc")

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QTextFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core import documento
from core.editor import ALTO_CONTENIDO, ANCHO_CONTENIDO, MARGEN_DOCUMENTO
from herramientas import imagenes as motor_imagenes
from herramientas.lapiz import Trazo
from ui.ventana import VentanaPrincipal

PARRAFOS = [f"Párrafo {i:03d}: texto de relleno para llenar varias hojas "
            "del cuaderno sin que se pierda nada en el camino." for i in range(120)]


def procesar(app):
    for _ in range(3):
        app.processEvents()


def texto_total(ventana) -> str:
    return "\n".join(p.toPlainText() for p in ventana.paginas)


def imagen_prueba(ancho=300, alto=200, color="#3366cc") -> QImage:
    imagen = QImage(ancho, alto, QImage.Format.Format_RGB32)
    imagen.fill(QColor(color))
    return imagen


def nueva_ventana(app) -> VentanaPrincipal:
    ventana = VentanaPrincipal()
    ventana.show()
    ventana.paleta.hide()
    pagina = ventana.paginas[0]
    pagina.setFocus()
    ventana._editor_con_foco = pagina
    procesar(app)
    return ventana


def main() -> None:
    app = QApplication(sys.argv)

    # --- Pegar texto largo: sigue en las hojas siguientes -------------------
    ventana = nueva_ventana(app)
    hoja1 = ventana.paginas[0]
    hoja1.textCursor().insertText("Encabezado propio de la hoja 1")
    procesar(app)
    mime = QMimeData()
    mime.setText("\n" + "\n".join(PARRAFOS))
    hoja1.insertFromMimeData(mime)
    procesar(app)
    con_texto = [p for p in ventana.paginas if p.toPlainText().strip()]
    assert len(con_texto) >= 3, f"el pegado no siguió en otras hojas: {len(con_texto)}"
    assert not any(p.desborda() for p in ventana.paginas), "quedó una hoja desbordada"
    total = texto_total(ventana)
    for parrafo in (PARRAFOS[0], PARRAFOS[60], PARRAFOS[-1]):
        assert parrafo in total.replace("\n", " ") or parrafo in total, \
            f"se perdió texto: {parrafo[:14]}"
    indices = [total.index(f"Párrafo {i:03d}") for i in (0, 30, 60, 90, 119)]
    assert indices == sorted(indices), "el texto pegado quedó desordenado"
    assert ventana._editor_con_foco is con_texto[-1], \
        "el cursor no siguió hasta la última hoja del pegado"
    print(f"OK  pegar texto largo reparte en {len(con_texto)} hojas, en orden y sin perder nada")

    # Un solo Ctrl+Z (desde la hoja donde quedó el cursor) lo deshace todo
    procesar(app)
    ventana._editor_con_foco.deshacer()
    procesar(app)
    assert hoja1.toPlainText() == "Encabezado propio de la hoja 1", \
        f"Ctrl+Z no restauró la hoja 1: {hoja1.toPlainText()[:60]!r}"
    assert all(documento.pagina_vacia(p) for p in ventana.paginas[1:]), \
        "Ctrl+Z dejó texto en las otras hojas"
    # (puede quedar una hoja en blanco extra al final: la que agrega el
    # cuaderno infinito cuando la vista bajó hasta el fondo)
    assert len(ventana.paginas) <= 3, \
        f"Ctrl+Z no quitó las hojas creadas por el pegado: {len(ventana.paginas)}"
    print("OK  un Ctrl+Z deshace el pegado en todas las hojas y quita las creadas")

    # --- Pegar en el medio: lo que estaba después baja a la hoja siguiente --
    hoja1.selectAll()
    mime = QMimeData()
    mime.setText("\n".join(PARRAFOS[:30]) + "\nFINAL DE LA HOJA")
    hoja1.insertFromMimeData(mime)
    procesar(app)
    cursor = hoja1.textCursor()
    cursor.setPosition(0)
    hoja1.setTextCursor(cursor)
    mime = QMimeData()
    mime.setText("\n".join(f"Insertado {i}" for i in range(12)) + "\n")
    hoja1.insertFromMimeData(mime)
    procesar(app)
    assert "Insertado 0" in hoja1.toPlainText()
    assert "FINAL DE LA HOJA" not in hoja1.toPlainText(), \
        "el final de la hoja no bajó a la siguiente"
    assert "FINAL DE LA HOJA" in ventana.paginas[1].toPlainText()
    assert not hoja1.desborda()
    print("OK  pegar en el medio empuja el final de la hoja a la siguiente")

    # --- Tipear en una hoja llena empuja la última línea --------------------
    hoja2 = ventana.paginas[1]
    primera_hoja2 = hoja2.toPlainText().splitlines()[0]
    cursor = hoja1.textCursor()
    cursor.setPosition(0)
    hoja1.setTextCursor(cursor)
    ultima_hoja1 = hoja1.toPlainText().splitlines()[-1]
    QTest.keyClick(hoja1, Qt.Key.Key_Return)
    procesar(app)
    assert not hoja1.desborda()
    # El corte es por renglón: el final del último párrafo (o el párrafo
    # entero) pasa al principio de la hoja 2.
    lineas2 = hoja2.toPlainText().splitlines()
    assert lineas2[0] and ultima_hoja1.endswith(lineas2[0]), \
        f"la línea que no entró no pasó al principio de la hoja 2: {lineas2[0]!r}"
    assert lineas2[1] == primera_hoja2
    resto1 = hoja1.toPlainText().splitlines()[-1]
    assert (resto1 + " " + lineas2[0]).replace("  ", " ").strip() == ultima_hoja1 \
        or lineas2[0] == ultima_hoja1, "el párrafo partido perdió texto"
    print("OK  tipear en una hoja llena manda la última línea a la siguiente")

    # --- Hoja siguiente con dibujos: se intercala una hoja nueva ------------
    hoja2.trazos.trazos.append(Trazo("#000000", 2.0, [(50.0, 50.0), (90.0, 90.0)]))
    cantidad = len(ventana.paginas)
    cursor = hoja1.textCursor()
    cursor.setPosition(0)
    hoja1.setTextCursor(cursor)
    QTest.keyClick(hoja1, Qt.Key.Key_Return)
    procesar(app)
    assert len(ventana.paginas) == cantidad + 1, "no se intercaló una hoja"
    assert ventana.paginas[2] is hoja2, "la hoja con dibujos se movió de lugar"
    assert ventana.paginas[1].toPlainText().strip(), "la hoja intercalada quedó vacía"
    print("OK  si la hoja siguiente tiene dibujos, se intercala una hoja nueva")
    ventana._marcar_guardado()
    ventana.close()

    # --- Insertar una imagen que no entra: pasa a la hoja siguiente ---------
    ventana = nueva_ventana(app)
    hoja1 = ventana.paginas[0]
    mime = QMimeData()
    mime.setText("\n".join(PARRAFOS[:24]))
    hoja1.insertFromMimeData(mime)
    procesar(app)
    nombre = hoja1.insertar_imagen(imagen_prueba(500, 400))
    procesar(app)
    assert not hoja1.desborda()
    hoja2 = ventana.paginas[1]
    assert nombre not in hoja1.toHtml(), "la imagen se quedó en la hoja llena"
    assert nombre in hoja2.toHtml(), "la imagen no pasó a la hoja 2"
    assert nombre in hoja2.recursos, "la hoja 2 no registró el recurso de la imagen"
    print("OK  una imagen que no entra pasa a la hoja siguiente (con su recurso)")
    ventana._marcar_guardado()
    ventana.close()

    # --- Modos de ajuste --------------------------------------------------
    ventana = nueva_ventana(app)
    hoja = ventana.paginas[0]
    manejador = hoja.document().documentLayout().handlerForObject(
        QTextFormat.ObjectTypes.ImageObject)
    assert isinstance(manejador, motor_imagenes.ManejadorImagenes), \
        "las imágenes no usan el dibujante suavizado"
    hoja.textCursor().insertText("Inicio ")
    nombre = hoja.insertar_imagen(imagen_prueba(160, 120))
    hoja.textCursor().insertText(" " + " ".join(PARRAFOS[:4]))
    procesar(app)
    posicion = 7
    hoja._seleccionar_texto(posicion)
    procesar(app)
    assert hoja.barra_imagen.isVisible(), "no apareció la barrita de la imagen"
    assert hoja.modo_imagen_seleccionada() == "linea"
    rect = hoja._rect_seleccion()
    assert (round(rect.width()), round(rect.height())) == (160, 120)

    # Texto alrededor (derecha) desde la barrita
    hoja.barra_imagen.botones["derecha"].click()
    procesar(app)
    assert hoja.modo_imagen_seleccionada() == "derecha", "no pasó a texto alrededor"
    rect = hoja._rect_seleccion()
    assert abs(rect.right() - (MARGEN_DOCUMENTO + ANCHO_CONTENIDO)) <= 1, \
        f"la imagen no quedó contra el margen derecho: {rect}"
    assert '<img src="%s"' % nombre in hoja.toHtml() and "float: right" in hoja.toHtml()
    # El texto la rodea con aire: ninguna línea a su altura la pisa.
    bloque = hoja.document().findBlock(posicion)
    layout = bloque.layout()
    y0 = hoja.document().documentLayout().blockBoundingRect(bloque).y()
    for i in range(layout.lineCount()):
        linea = layout.lineAt(i)
        if y0 + linea.y() < rect.bottom() and y0 + linea.y() + linea.height() > rect.top():
            fin_linea = linea.x() + linea.naturalTextWidth() + MARGEN_DOCUMENTO
            assert fin_linea <= rect.left() - motor_imagenes.ESPACIO_AJUSTE + 2, \
                "el texto pisa la imagen o no le deja aire"
    print("OK  texto alrededor: la imagen flota a la derecha y el texto la rodea con aire")

    # Delante del texto: sale del texto y queda donde se veía
    rect_antes = hoja._rect_seleccion()
    hoja.cambiar_modo_imagen("delante")
    assert hoja.modo_imagen_seleccionada() == "delante"
    assert nombre not in hoja.toHtml(), "la imagen libre siguió en el texto"
    libre = hoja.imagenes_libres.imagenes[0]
    assert libre.rect() == rect_antes, "la imagen libre no quedó donde se veía"

    # Ctrl+Z vuelve a texto alrededor; Ctrl+Shift+Z la vuelve a soltar
    hoja.deshacer()
    assert not hoja.imagenes_libres.hay(), "deshacer no sacó la imagen libre"
    assert "float: right" in hoja.toHtml(), "deshacer no devolvió la imagen al texto"
    hoja.rehacer()
    assert hoja.imagenes_libres.hay() and nombre not in hoja.toHtml(), \
        "rehacer no volvió a soltar la imagen"
    print("OK  delante del texto: queda donde estaba; Ctrl+Z / rehacer van y vuelven")

    # Arrastrarla con el mouse a cualquier punto de la hoja
    libre = hoja.imagenes_libres.imagenes[0]
    hoja._deseleccionar()
    centro = libre.rect().center().toPoint()
    destino = QPoint(160, 700)
    QTest.mousePress(hoja.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, centro)
    QTest.mouseMove(hoja.viewport(), centro + QPoint(5, 5))
    QTest.mouseMove(hoja.viewport(), destino)
    QTest.mouseRelease(hoja.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, destino)
    procesar(app)
    nuevo_centro = libre.rect().center()
    assert abs(nuevo_centro.x() - destino.x()) <= 1 and abs(nuevo_centro.y() - destino.y()) <= 1, \
        f"la imagen libre no siguió al mouse: {nuevo_centro}"
    hoja.deshacer()
    restaurada = hoja.imagenes_libres.imagenes[0]
    assert abs(restaurada.rect().center().x() - centro.x()) <= 1, \
        "Ctrl+Z no devolvió la imagen a su lugar"
    hoja.rehacer()
    print("OK  la imagen libre se arrastra a cualquier punto; Ctrl+Z la devuelve")

    # Manija de esquina sobre la libre: proporción fija
    libre = hoja.imagenes_libres.imagenes[0]
    hoja._seleccionar_libre(libre)
    r = libre.rect()
    esquina = r.bottomRight().toPoint()
    QTest.mousePress(hoja.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, esquina)
    QTest.mouseMove(hoja.viewport(), QPoint(round(r.left() + 240), round(r.top() + 180)))
    QTest.mouseRelease(hoja.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier,
                       QPoint(round(r.left() + 240), round(r.top() + 180)))
    assert (round(libre.ancho), round(libre.alto)) == (240, 180), \
        f"la manija no redimensionó la libre: {libre.ancho}x{libre.alto}"
    print("OK  las manijas redimensionan también las imágenes libres")

    # Detrás del texto y de vuelta en línea
    hoja.cambiar_modo_imagen("detras")
    assert not hoja.imagenes_libres.imagenes[0].delante
    hoja.cambiar_modo_imagen("linea")
    assert not hoja.imagenes_libres.hay() and nombre in hoja.toHtml()
    assert hoja.modo_imagen_seleccionada() == "linea"
    print("OK  detrás del texto y de vuelta en línea")

    # --- Arrastrar una imagen en línea a otra posición del texto ----------
    texto = hoja.toPlainText()
    posicion = next(i for i, c in enumerate(texto) if c == "￼")
    hoja._seleccionar_texto(posicion)
    rect = hoja._rect_seleccion()
    c_destino = hoja.textCursor()
    destino_texto = texto.index("Párrafo 002")
    c_destino.setPosition(destino_texto)
    r_dest = hoja.cursorRect(c_destino)
    hoja._deseleccionar()
    origen_pt = rect.center().toPoint()
    destino_pt = QPoint(r_dest.left() + 1, r_dest.center().y())
    QTest.mousePress(hoja.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, origen_pt)
    QTest.mouseMove(hoja.viewport(), origen_pt + QPoint(6, 6))
    QTest.mouseMove(hoja.viewport(), destino_pt)
    QTest.mouseRelease(hoja.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, destino_pt)
    procesar(app)
    nuevo_texto = hoja.toPlainText()
    nueva_pos = nuevo_texto.index("￼")
    assert nuevo_texto[nueva_pos + 1:].startswith("Párrafo 002"), \
        f"la imagen no cayó delante de 'Párrafo 002': {nuevo_texto[nueva_pos-5:nueva_pos+15]!r}"
    print("OK  arrastrar una imagen en línea la mueve a otra posición del texto")

    # --- Rotar y tamaño original ------------------------------------------
    hoja._seleccionar_texto(nueva_pos)
    tamano = hoja.tamano_imagen_seleccionada()
    hoja.rotar_imagen()
    assert hoja.tamano_imagen_seleccionada() == (tamano[1], tamano[0]), "rotar no giró"
    hoja.tamano_original_imagen()
    assert hoja.tamano_imagen_seleccionada() == (120, 160), \
        f"tamaño original inesperado: {hoja.tamano_imagen_seleccionada()}"
    print("OK  rotar 90° y tamaño original")

    # --- Guardar / abrir con imágenes flotantes y libres; PDF y DOCX ------
    hoja.cambiar_modo_imagen("izquierda")
    assert "float: left" in hoja.toHtml()
    fin = hoja.textCursor()
    fin.movePosition(fin.MoveOperation.End)
    hoja.setTextCursor(fin)
    segunda = hoja.insertar_imagen(imagen_prueba(80, 80, "#cc3333"))
    pos_segunda = hoja.toPlainText().rindex("￼")
    hoja._seleccionar_texto(pos_segunda)
    hoja.cambiar_modo_imagen("delante")
    procesar(app)
    carpeta = tempfile.mkdtemp(prefix="creador-img-")
    ruta = os.path.join(carpeta, "imagenes.cdoc")
    documento.guardar(ruta, ventana.paginas, ventana.modelo_hoja)
    ventana._marcar_guardado()
    ventana.abrir_archivo(ruta)
    procesar(app)
    hoja = ventana.paginas[0]
    assert "float: left" in hoja.toHtml(), "no se guardó el modo texto alrededor"
    assert [i.nombre for i in hoja.imagenes_libres.imagenes] == [segunda], \
        "no se guardó la imagen libre"
    assert segunda in hoja.recursos, "la imagen libre perdió su recurso al guardar"
    from exportadores import EXPORTADORES
    for exportador in EXPORTADORES:
        destino_exp = os.path.join(carpeta, "salida" + exportador.extension)
        exportador.exportar(documento.paginas_con_contenido(ventana.paginas), destino_exp)
        assert os.path.getsize(destino_exp) > 1000, f"{exportador.nombre} vacío"
    print("OK  guardar/abrir conserva modos e imágenes libres; PDF y DOCX exportan")

    # --- Nitidez: el dibujo en pantalla está suavizado ----------------------
    rayas = QImage(1200, 400, QImage.Format.Format_RGB32)
    for x in range(1200):
        color = QColor("black") if x % 2 else QColor("white")
        for y in range(400):
            rayas.setPixelColor(x, y, color)
    pixmap = motor_imagenes.pixmap_suave("rayas", rayas, 300, 100)
    muestra = pixmap.toImage().pixelColor(150, 50)
    assert 60 < muestra.red() < 200, \
        f"la reducción no está suavizada (sale {muestra.name()}, debería ser gris)"
    print("OK  las imágenes reducidas se ven suavizadas (no pixeladas)")

    ventana._marcar_guardado()
    ventana._marcar_guardado()
    ventana.close()
    print("\nTodo en orden.")


if __name__ == "__main__":
    main()
