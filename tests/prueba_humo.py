"""Prueba de humo: ejercita el flujo completo sin abrir ventanas.

Ejecutar:  QT_QPA_PLATFORM=offscreen .venv/bin/python tests/prueba_humo.py
"""

import base64
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Config y recuperación aparte: que las pruebas no toquen los del usuario.
from core import documento as modulo_documento
from core import preferencias
preferencias.RUTA = os.path.join(tempfile.mkdtemp(prefix="creador-prefs-"),
                                 "config.json")
modulo_documento.RUTA_RECUPERACION = os.path.join(
    os.path.dirname(preferencias.RUTA), "recuperacion.cdoc")

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage, QTextImageFormat
from PySide6.QtWidgets import QApplication

from core import documento
from formulas import latex as motor_latex
from herramientas import hoja as motor_hoja
from herramientas import resaltador
from herramientas.lapiz import Trazo
from ui import paleta as modulo_paleta
from ui.ventana import VentanaPrincipal


def main() -> None:
    app = QApplication(sys.argv)
    ventana = VentanaPrincipal()
    pagina = ventana.paginas[0]
    ventana._editor_con_foco = pagina
    cursor = pagina.textCursor()

    # Paleta flotante: funciones por defecto, reconfiguración, límite de
    # arrastre y persistencia en el config
    assert ventana.paleta.funciones == modulo_paleta.POR_DEFECTO
    ventana.paleta._alternar("negrita", True)
    ventana.paleta._alternar("resaltar_rosa", False)
    assert ventana.paleta.funciones == [
        "resaltar_amarillo", "resaltar_verde", "lapiz", "negrita"]
    ventana.paleta._mover_a(QPoint(30, 5000))
    assert ventana.paleta.pos().y() + ventana.paleta.height() <= ventana.height(), \
        "la paleta se salió de la ventana"
    guardado = preferencias.cargar()["paleta"]
    assert guardado["funciones"] == ventana.paleta.funciones
    print("OK  paleta flotante: funciones, arrastre acotado y persistencia")

    # Título y texto con formato en la hoja 1
    cursor.insertText("Informe de prueba")
    ventana._aplicar_estilo("Título")
    cursor.movePosition(cursor.MoveOperation.End)
    cursor.insertBlock()
    ventana._aplicar_estilo("Normal")
    cursor.insertText("Texto normal con ")
    ventana._alternar_negrita(True)
    cursor = pagina.textCursor()
    cursor.insertText("negrita")
    ventana._alternar_negrita(False)
    cursor = pagina.textCursor()
    cursor.insertText(" y resaltado.")

    # Resaltar la palabra "resaltado"
    cursor.movePosition(cursor.MoveOperation.PreviousWord)
    cursor.movePosition(cursor.MoveOperation.PreviousWord)
    cursor.movePosition(cursor.MoveOperation.NextWord,
                        cursor.MoveMode.KeepAnchor)
    pagina.setTextCursor(cursor)
    resaltador.aplicar_resaltado(pagina, resaltador.COLORES_RESALTADO["Amarillo"])

    # Imagen sintética
    cursor.movePosition(cursor.MoveOperation.End)
    pagina.setTextCursor(cursor)
    imagen = QImage(300, 150, QImage.Format.Format_RGB32)
    imagen.fill(QColor("#4488cc"))
    pagina.insertar_imagen(imagen)

    # Fórmula
    png = motor_latex.renderizar(r"\frac{x^2+1}{\sqrt{2\pi}}")
    nombre = motor_latex.nombre_recurso(r"\frac{x^2+1}{\sqrt{2\pi}}")
    pagina.registrar_recurso(nombre, png)
    formato = QTextImageFormat()
    formato.setName(nombre)
    img_formula = QImage.fromData(png)
    escala = motor_latex.escala_pantalla()
    formato.setWidth(img_formula.width() * escala)
    formato.setHeight(img_formula.height() * escala)
    pagina.textCursor().insertImage(formato)

    # Trazo del lápiz en la hoja 1
    pagina.trazos.trazos.append(
        Trazo(color="#d11111", grosor=2,
              puntos=[(50, 60), (120, 80), (200, 65), (260, 90)])
    )

    # Forma flotante: un rectángulo y una flecha en la hoja 1
    pagina.insertar_forma("rectangulo", 120, 80, "#000000")
    flecha = pagina.insertar_forma("flecha", 150, 0, "#d11111")
    flecha.mover(60, 130)
    assert len(pagina.formas.formas) == 2

    # Escribir en la hoja 1 agregó sola una hoja 2 vacía; se le pone texto
    assert len(ventana.paginas) >= 2, "no se generó la hoja siguiente"
    ventana.paginas[1].textCursor().insertText("Contenido de la segunda hoja")
    # Texto con tamaño en px (como el pegado de la web): en Word, 16,5 pt
    cursor_px = ventana.paginas[1].textCursor()
    cursor_px.insertBlock()
    cursor_px.insertHtml('<span style="font-size:22px">Texto de 22px</span>')

    # Bloque de código coloreado en la hoja 2 (persiste en el .cdoc)
    from herramientas import codigo as motor_codigo
    hoja2 = ventana.paginas[1]
    fin2 = hoja2.textCursor()
    fin2.movePosition(fin2.MoveOperation.End)
    hoja2.setTextCursor(fin2)
    hoja2.insertar_codigo("SELECT nombre FROM tabla -- comentario", "sql")

    def formato_en(pagina, fragmento_texto, desplazamiento=1):
        posicion = pagina.toPlainText().index(fragmento_texto)
        c = pagina.textCursor()
        c.setPosition(posicion + desplazamiento)
        return c.charFormat()

    formato_kw = formato_en(hoja2, "SELECT")
    assert formato_kw.foreground().color().name() == "#0000ff", \
        f"SELECT no quedó azul: {formato_kw.foreground().color().name()}"
    assert formato_kw.fontFixedPitch(), "el código no quedó monoespaciado"
    formato_com = formato_en(hoja2, "-- comentario")
    assert formato_com.foreground().color().name() == "#008000", \
        "el comentario SQL no quedó verde"
    assert "segunda hoja" not in ventana.paginas[0].toPlainText(), \
        "las hojas no son independientes"

    carpeta = tempfile.mkdtemp(prefix="creador-doc-")

    # Guardar y recargar el formato nativo (v2, con tipo de hoja)
    ventana.modelo_hoja.tipo = motor_hoja.TIPO_CUADRICULADA
    ventana.modelo_hoja.margen_cuaderno = True
    ventana.modelo_hoja.fijar_sangria(80)
    ventana._aplicar_hoja()
    ruta_cdoc = os.path.join(carpeta, "prueba.cdoc")
    documento.guardar(ruta_cdoc, ventana.paginas, ventana.modelo_hoja)
    textos_antes = [p.toPlainText() for p in documento.paginas_con_contenido(ventana.paginas)]
    ventana.modelo_hoja.cargar_dict({})
    ventana.abrir_archivo(ruta_cdoc)
    textos_despues = [p.toPlainText() for p in documento.paginas_con_contenido(ventana.paginas)]
    assert textos_despues == textos_antes, \
        f"el texto cambió tras recargar: {textos_despues} != {textos_antes}"
    assert ventana.paginas[0].trazos.hay_trazos(), "se perdieron los trazos al recargar"
    assert ventana.paginas[0].recursos, "se perdieron los recursos de imagen al recargar"
    # Los colores del código sobreviven el guardar/recargar (van en el HTML)
    hoja2_recargada = ventana.paginas[1]
    formato_kw = formato_en(hoja2_recargada, "SELECT")
    assert formato_kw.foreground().color().name() == "#0000ff", \
        "el color del código se perdió al recargar"
    # (el flag fixedPitch no viaja en el HTML; la lista de familias sí,
    # y es la que decide la fuente en pantalla y en las exportaciones)
    assert formato_kw.fontFamilies() == motor_codigo.FUENTES_MONO, \
        "la fuente monoespaciada se perdió al recargar"
    bloque_codigo = hoja2_recargada.document().findBlock(
        hoja2_recargada.toPlainText().index("SELECT"))
    assert bloque_codigo.blockFormat().background().color().name() == \
        motor_codigo.FONDO_BLOQUE, "el fondo gris del bloque se perdió al recargar"
    formas = ventana.paginas[0].formas.formas
    assert len(formas) == 2, f"se perdieron formas al recargar: {len(formas)}"
    assert {f.tipo for f in formas} == {"rectangulo", "flecha"}
    assert ventana.modelo_hoja.tipo == motor_hoja.TIPO_CUADRICULADA
    assert ventana.modelo_hoja.margen_cuaderno and abs(ventana.modelo_hoja.sangria - 80) < 1
    print(f"OK  guardar/cargar .cdoc v2    ({ruta_cdoc})")

    # Exportar con cada exportador registrado
    from exportadores import EXPORTADORES
    paginas = documento.paginas_con_contenido(ventana.paginas)
    for exportador in EXPORTADORES:
        ruta = os.path.join(carpeta, "prueba" + exportador.extension)
        aviso = exportador.exportar(paginas, ruta)
        tamano = os.path.getsize(ruta)
        assert tamano > 1000, f"{ruta} quedó casi vacío ({tamano} bytes)"
        nota = f" — aviso: {aviso}" if aviso else ""
        print(f"OK  exportar {exportador.nombre:<12} ({ruta}, {tamano} bytes){nota}")

    # Verificar el contenido del DOCX (dos hojas → salto de página en medio)
    from docx import Document
    docx = Document(os.path.join(carpeta, "prueba.docx"))
    textos = [p.text for p in docx.paragraphs]
    assert "Informe de prueba" in textos, f"falta el título en el DOCX: {textos}"
    assert any("segunda hoja" in t for t in textos), "falta la hoja 2 en el DOCX"
    estilos = [p.style.name for p in docx.paragraphs]
    assert "Heading 1" in estilos, f"el título no quedó como Heading 1: {estilos}"
    imagenes = docx.inline_shapes
    assert len(imagenes) == 2, f"se esperaban 2 imágenes en el DOCX, hay {len(imagenes)}"
    runs_px = [r for p in docx.paragraphs for r in p.runs if "Texto de 22px" in r.text]
    assert runs_px, "falta el texto de 22px en el DOCX"
    tamano_px = runs_px[0].font.size
    assert tamano_px is not None and tamano_px.pt == 16.5, \
        f"el texto de 22px quedó en {tamano_px.pt if tamano_px else None} pt (debería ser 16,5)"
    print("OK  contenido del DOCX verificado (título, Heading 1, 2 imágenes, 2 hojas, 22px → 16,5 pt)")

    # Reedición de fórmula: el LaTeX se recupera del nombre del recurso
    assert motor_latex.latex_de_recurso(nombre) == r"\frac{x^2+1}{\sqrt{2\pi}}"
    print("OK  el código LaTeX se recupera para reeditar la fórmula")

    # Abrir PDF para anotar: el PDF recién exportado se reimporta, cada
    # página queda de fondo, se anota con el resaltador y sobrevive al
    # guardar/recargar y a la reexportación a PDF.
    from herramientas.lapiz import COLORES_RESALTADOR, GROSOR_RESALTADOR
    ventana.abrir_pdf(os.path.join(carpeta, "prueba.pdf"))
    anotadas = documento.paginas_con_contenido(ventana.paginas)
    assert len(anotadas) == 2, f"el PDF tenía 2 páginas, se importaron {len(anotadas)}"
    assert all(p.fondo_pdf for p in anotadas), "alguna hoja quedó sin fondo"
    assert ventana._modificado(), "el PDF importado debería contar como sin guardar"
    ventana._color_lapiz(COLORES_RESALTADOR["Resaltador amarillo"],
                         GROSOR_RESALTADOR)
    trazo = ventana.paginas[0].trazos.nuevo_trazo()
    trazo.puntos.extend([(60, 100), (300, 100)])
    assert trazo.color == "#66ffee55" and trazo.grosor == GROSOR_RESALTADOR
    ruta_anotado = os.path.join(carpeta, "anotado.cdoc")
    documento.guardar(ruta_anotado, ventana.paginas, ventana.modelo_hoja)
    ventana.abrir_archivo(ruta_anotado)
    assert ventana.paginas[0].fondo_pdf, "se perdió el fondo al recargar"
    assert ventana.paginas[0].trazos.hay_trazos(), \
        "se perdió el resaltado al recargar"
    ruta_pdf_anotado = os.path.join(carpeta, "anotado.pdf")
    exportador_pdf = next(e for e in EXPORTADORES if e.nombre == "PDF")
    exportador_pdf.exportar(
        documento.paginas_con_contenido(ventana.paginas), ruta_pdf_anotado)
    assert os.path.getsize(ruta_pdf_anotado) > 10_000, \
        "el PDF anotado quedó demasiado chico: ¿faltan los fondos?"
    print(f"OK  abrir PDF para anotar: 2 páginas de fondo, resaltado, "
          f"recarga y reexportación ({ruta_pdf_anotado})")

    # Lupa: aparece al mover el mouse sobre una hoja, pinta la zona
    # ampliada, cambia de aumento y se oculta al salir de la hoja.
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    pagina_lupa = ventana.paginas[0]
    ventana.boton_lupa.setChecked(True)
    movimiento = QMouseEvent(
        QEvent.Type.MouseMove, QPointF(300, 300), QPointF(500, 500),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(pagina_lupa.viewport(), movimiento)
    # (isHidden y no isVisible: la ventana entera está oculta en la prueba)
    assert not ventana.lupa.isHidden(), "la lupa no apareció al mover el mouse"
    imagen_lupa = ventana.lupa.grab().toImage()
    from herramientas.lupa import COLOR_FUERA
    gris = QColor(COLOR_FUERA).rgb()
    # Puntos lejos de la cruz del centro y del borde azul: si todos son
    # grises, el render de la hoja no pintó nada.
    assert any(imagen_lupa.pixel(x, y) != gris
               for x, y in ((40, 40), (120, 200), (320, 60), (250, 190))), \
        "la lupa quedó vacía (todo gris): no renderizó la hoja"
    ventana._factor_lupa(3)
    assert ventana.lupa.factor == 3
    assert preferencias.cargar()["lupa_factor"] == 3, \
        "el aumento de la lupa no se recordó en el config"
    QApplication.sendEvent(pagina_lupa.viewport(), QEvent(QEvent.Type.Leave))
    assert ventana.lupa.isHidden(), "la lupa no se ocultó al salir"
    ventana.boton_lupa.setChecked(False)
    print("OK  lupa: sigue al mouse, amplía, recuerda el aumento y se oculta")

    # Migración v1 -> v2: un .cdoc viejo (hoja continua larga) se reparte
    from core.editor import EditorTexto
    continuo = EditorTexto()
    c = continuo.textCursor()
    for i in range(150):
        c.insertText(f"Línea {i} del documento viejo, para ocupar varias hojas.")
        c.insertBlock()
    ruta_v1 = os.path.join(carpeta, "viejo.cdoc")
    with open(ruta_v1, "w", encoding="utf-8") as archivo:
        json.dump({
            "version": 1,
            "html": continuo.toHtml(),
            "recursos": {},
            "trazos": [{"color": "#d11111", "grosor": 2,
                        "puntos": [[100, 1200], [200, 1250]]}],
        }, archivo)
    ventana.abrir_archivo(ruta_v1)
    con_contenido = documento.paginas_con_contenido(ventana.paginas)
    assert len(con_contenido) >= 3, \
        f"150 líneas deberían ocupar varias hojas, hay {len(con_contenido)}"
    texto_total = "\n".join(p.toPlainText() for p in con_contenido)
    assert "Línea 0 " in texto_total and "Línea 149 " in texto_total, \
        "se perdió texto en la migración"
    assert not any(p.desborda() for p in con_contenido), \
        "alguna hoja migrada quedó desbordada"
    assert any(p.trazos.hay_trazos() for p in con_contenido), \
        "se perdió el trazo en la migración"
    print(f"OK  migración v1→v2: {len(con_contenido)} hojas, texto y trazos completos")

    print("\nTodo en orden.")


if __name__ == "__main__":
    main()
