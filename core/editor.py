"""Editor de una hoja del cuaderno.

Cada EditorTexto es UNA hoja A4 independiente, de tamaño fijo y sin scroll
propio: la ventana las apila en una grilla (1 o 2 columnas) dentro de un
QScrollArea. El texto no fluye de una hoja a otra; cuando lo tipeado ya no
entra, el editor lo rechaza y emite `continuar_en_siguiente` para que la
ventana siga escribiendo en la hoja siguiente.

Subclase de QTextEdit que agrega:
- Pegado de imágenes desde el portapapeles (Ctrl+V) y arrastre de archivos.
- Registro de recursos de imagen (necesario para guardar/exportar).
- Selección de imágenes con un clic: aparece un marco con manijas para
  redimensionar arrastrando (las esquinas mantienen la proporción, los
  bordes estiran libre). La imagen seleccionada se puede mover arrastrando
  o borrar con Supr. El doble clic abre el diálogo de tamaño exacto (o el
  editor de fórmula si es una fórmula).
- Pintado de los trazos del lápiz y captura del mouse cuando está activo.
- Fondo de página conmutable entre blanco y negro (solo en pantalla; la
  exportación siempre sale texto negro sobre fondo blanco).
- Tipo de hoja (herramientas/hoja.py): rayada/cuadriculada y margen de
  cuaderno con sangría arrastrable; el patrón se pinta detrás del texto
  y también sale en el PDF.
- Aviso de desborde: si el contenido supera el alto de la hoja por un
  cambio de formato (agrandar la letra, estirar una imagen), se marca
  con un triángulo rojo abajo a la derecha; lo que no entra no sale en
  el PDF.

El ancho y alto del contenido son fijos (ANCHO_CONTENIDO × ALTO_CONTENIDO)
para que coincidan con el área útil de una hoja A4 con márgenes de 2,5 cm;
así cada hoja en pantalla se corresponde con una página del PDF exportado,
incluidos los trazos del lápiz.
"""

import uuid

from PySide6.QtCore import (
    QBuffer, QIODevice, QPoint, QPointF, QRect, QRectF, Qt, QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QImage, QKeySequence, QPainter, QPen, QPolygonF, QTextCursor,
    QTextDocument, QTextImageFormat,
)
from PySide6.QtWidgets import QTextEdit

from core import fuentes
from formulas import latex as motor_latex
from herramientas import codigo as motor_codigo
from herramientas import formas as motor_formas
from herramientas import hoja as motor_hoja
from herramientas.lapiz import ModeloTrazos, cursor_lapiz, dibujar_trazo

# A4 a 96 dpi: 794 px de ancho; márgenes de 2,5 cm ≈ 94 px por lado.
ANCHO_CONTENIDO = 606
MARGEN_DOCUMENTO = 24  # margen visual interno del widget, en px

# Área útil de la hoja A4 con márgenes de 2,5 cm: 160 × 247 mm. El alto
# en píxeles del editor sale de mantener esa proporción sobre el ancho.
ALTO_CONTENIDO = ANCHO_CONTENIDO * 247 / 160
PX_POR_MM = ANCHO_CONTENIDO / 160

# Tamaño total del widget de una hoja (contenido + margen visual).
ANCHO_PAGINA = ANCHO_CONTENIDO + 2 * MARGEN_DOCUMENTO
ALTO_PAGINA = round(ALTO_CONTENIDO + 2 * MARGEN_DOCUMENTO)

COLOR_DESBORDE = "#d84a4a"  # triángulo de aviso cuando el contenido no entra

ZONA_AGARRE_MARGEN = 5  # px a cada lado de la línea de margen para arrastrarla

EXTENSIONES_IMAGEN = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp")

# El fondo va transparente: lo pinta paintEvent (color de página + patrón
# de la hoja) antes de que QTextEdit dibuje el texto encima.
ESTILO_PAGINA_BLANCA = "QTextEdit { background: transparent; color: #000000; }"
ESTILO_PAGINA_NEGRA = "QTextEdit { background: transparent; color: #ffffff; }"
COLOR_FONDO_BLANCO = "#ffffff"
COLOR_FONDO_NEGRO = "#000000"

# Manijas de redimensión de imágenes
TAMANO_MANIJA = 9          # lado del cuadradito, en px
TAMANO_MINIMO_IMAGEN = 20  # ancho/alto mínimo al redimensionar
COLOR_MARCO = "#1a73e8"

CURSORES_MANIJA = {
    "tl": Qt.CursorShape.SizeFDiagCursor, "br": Qt.CursorShape.SizeFDiagCursor,
    "tr": Qt.CursorShape.SizeBDiagCursor, "bl": Qt.CursorShape.SizeBDiagCursor,
    "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
    "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
}
ESQUINAS = ("tl", "tr", "bl", "br")


def rect_fondo_pdf(imagen: QImage) -> QRectF:
    """Rectángulo (en coords del contenido de la hoja: (0,0) = esquina del
    área útil) donde se dibuja la imagen de fondo de un PDF importado:
    entra entera, mantiene la proporción y queda centrada horizontalmente,
    pegada arriba. Lo usan el paintEvent y el exportador PDF, así el fondo
    cae en el mismo lugar en pantalla y en el archivo."""
    escala = min(ANCHO_CONTENIDO / imagen.width(),
                 ALTO_CONTENIDO / imagen.height())
    ancho = imagen.width() * escala
    alto = imagen.height() * escala
    return QRectF((ANCHO_CONTENIDO - ancho) / 2, 0, ancho, alto)


class EditorTexto(QTextEdit):
    """Una hoja del cuaderno."""

    imagen_doble_clic = Signal(int, QTextImageFormat)  # posición tras la imagen, formato
    # lo tipeado no entró en la hoja: seguir en la siguiente con este texto
    continuar_en_siguiente = Signal(str)
    # un pegado/imagen no entra en la hoja (se rechazó entero)
    contenido_no_cabe = Signal()
    # se soltó la línea de margen: las demás hojas deben reacomodarse
    sangria_cambiada = Signal()
    # clic derecho > gestión de hojas: "antes"|"despues"|"duplicar"|"eliminar"
    gestionar_hoja = Signal(str)
    # doble clic sobre un cuadro de texto flotante: editarlo
    forma_texto_doble_clic = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        # nombre de recurso -> bytes PNG (se serializa al guardar)
        self.recursos: dict[str, bytes] = {}
        self.trazos = ModeloTrazos(al_cambiar=lambda: self.viewport().update())
        self._lapiz_activo = False
        self._trazo_en_curso = None
        # posición del carácter de la imagen seleccionada (las manijas se
        # dibujan mientras esté seleccionada), o None
        self._imagen_seleccionada: int | None = None
        # estado del arrastre de una manija: dict con manija, rect inicial,
        # proporción y tamaño tentativo, o None
        self._redimension: dict | None = None

        self.setAcceptRichText(True)
        self.setLineWrapMode(QTextEdit.LineWrapMode.FixedPixelWidth)
        self.setLineWrapColumnOrWidth(ANCHO_CONTENIDO)
        self.document().setDocumentMargin(MARGEN_DOCUMENTO)
        # Una hoja exacta, sin scroll propio: scrollea la ventana.
        self.setFixedSize(ANCHO_PAGINA, ALTO_PAGINA)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._pagina_negra = False
        self.usar_pagina_negra(False)

        # Tipo de hoja (lisa/rayada/cuadriculada + margen de cuaderno)
        self.hoja = motor_hoja.ModeloHoja(PX_POR_MM)
        self._arrastrando_sangria = False

        # Número de hoja dentro del cuaderno (lo actualiza la ventana)
        self.numero = 1

        # Fondo de la hoja: una página de un PDF importado para anotar
        # (bytes PNG que van al .cdoc, y su QImage ya decodificada).
        self.fondo_pdf: bytes | None = None
        self.imagen_fondo: QImage | None = None

        # Formas flotantes (viven en coords de la hoja, como el lápiz)
        self.formas = motor_formas.ModeloFormas()
        self._forma_seleccionada: motor_formas.Forma | None = None
        # arrastre en curso: {"modo": "mover"|"manija", ...} o None
        self._arrastre_forma: dict | None = None

        # Saltos de página: (revisión del documento, posiciones y en el doc)
        self._saltos_cache: tuple[int, list[float]] = (-1, [])
        # Al editar, los saltos se mueven: hay que repintar todo el viewport,
        # no solo la región que Qt considera cambiada.
        self.document().contentsChanged.connect(
            lambda: self.viewport().update()
        )

        fuente = self.font()
        fuente.setFamily(fuentes.FUENTE_POR_DEFECTO)
        fuente.setPointSize(fuentes.TAMANO_POR_DEFECTO)
        self.setFont(fuente)

        self.verticalScrollBar().valueChanged.connect(
            lambda _: self.viewport().update()
        )
        self.viewport().setMouseTracking(True)
        self.selectionChanged.connect(self._verificar_seleccion_imagen)

        # Conversión automática de {{formula}} escrita en el texto.
        self.conversion_inline = True
        self._convirtiendo_formulas = False
        self._pausa_conversion = False
        # códigos cuya conversión el usuario deshizo: no se reconvierten
        self._formulas_vetadas: set[str] = set()
        self._cercos_vetados: set[str] = set()
        self._numero_bloque_anterior = 0
        self.cursorPositionChanged.connect(self._al_mover_cursor)

        # La configuración de arriba (márgenes, etc.) deja el documento
        # "modificado" sin que el usuario haya escrito nada: sin esto,
        # cada hoja en blanco que el cuaderno agrega solo (al scrollear o
        # al llenarse la anterior) marcaría cambios sin guardar.
        self.document().setModified(False)

    # ------------------------------------------------------------------
    # Apariencia
    # ------------------------------------------------------------------

    def usar_pagina_negra(self, negra: bool) -> None:
        """Página negra con texto blanco, o blanca con texto negro.
        Es solo visual: no toca el formato del texto ni la exportación."""
        self._pagina_negra = negra
        self.setStyleSheet(ESTILO_PAGINA_NEGRA if negra else ESTILO_PAGINA_BLANCA)

    def fijar_fondo(self, datos: bytes | None) -> None:
        """Pone (o quita, con None) la página de PDF que hace de fondo."""
        self.fondo_pdf = datos or None
        self.imagen_fondo = QImage.fromData(datos) if datos else None
        self.viewport().update()

    def _pintar_fondo_pdf(self, painter: QPainter) -> None:
        """Página del PDF importado, debajo del patrón de hoja y del texto."""
        if self.imagen_fondo is None:
            return
        rect = rect_fondo_pdf(self.imagen_fondo).translated(
            MARGEN_DOCUMENTO, MARGEN_DOCUMENTO
        )
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(rect, self.imagen_fondo)

    # ------------------------------------------------------------------
    # Tipo de hoja
    # ------------------------------------------------------------------

    def aplicar_hoja(self) -> None:
        """Aplica el estado del modelo de hoja: si el margen de cuaderno
        está activo, corre todo el texto a la derecha de la línea (en la
        franja no se puede escribir) y repinta.

        Ojo: setDocumentMargin funciona por dentro como margen del marco
        raíz, así que los márgenes que se fijan acá lo REEMPLAZAN (no se
        suman). Por eso siempre incluyen MARGEN_DOCUMENTO."""
        raiz = self.document().rootFrame()
        formato = raiz.frameFormat()
        margen = float(MARGEN_DOCUMENTO)
        if self.hoja.margen_cuaderno:
            margen += self.hoja.sangria
        if formato.leftMargin() != margen:
            formato.setLeftMargin(margen)
            raiz.setFrameFormat(formato)
            # Con el documento vacío el layout no se refresca solo y el
            # cursor quedaría dentro de la franja hasta la primera tecla.
            self.document().markContentsDirty(0, self.document().characterCount())
        self.viewport().update()

    def _x_linea_margen(self) -> float:
        """Posición x de la línea de margen, en coords del viewport."""
        return (MARGEN_DOCUMENTO + self.hoja.sangria
                - self.horizontalScrollBar().value())

    def _sobre_linea_margen(self, punto) -> bool:
        return (self.hoja.margen_cuaderno
                and abs(punto.x() - self._x_linea_margen()) <= ZONA_AGARRE_MARGEN)

    def _pintar_hoja(self, painter: QPainter) -> None:
        """Patrón de la hoja (rayas/cuadrícula/línea de margen) detrás del
        texto. El editor es exactamente una hoja, así que es un solo
        patrón anclado en la esquina del área de contenido."""
        if self.hoja.es_lisa():
            return
        motor_hoja.dibujar_pagina(
            painter, self.hoja,
            ancla_x=MARGEN_DOCUMENTO, ancla_y=MARGEN_DOCUMENTO,
            izquierda=0, derecha=self.viewport().width(),
            arriba=0, abajo=self.viewport().height(),
            oscuro=self._pagina_negra,
        )

    def _pintar_asa_sangria(self, painter: QPainter) -> None:
        """Flechita fija arriba del todo, sobre la línea de margen: es el
        asa para arrastrarla (la línea también se puede agarrar directo)."""
        if not self.hoja.margen_cuaderno:
            return
        x = self._x_linea_margen()
        color = QColor(motor_hoja.COLOR_MARGEN_OSCURO if self._pagina_negra
                       else motor_hoja.COLOR_MARGEN_CLARO)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([
            QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x, 9),
        ]))

    # ------------------------------------------------------------------
    # Formas flotantes
    # ------------------------------------------------------------------

    def insertar_forma(self, tipo: str, ancho: float, alto: float,
                       color: str, texto: str = "") -> motor_formas.Forma:
        """Agrega una forma en el centro de la hoja, ya seleccionada para
        arrastrarla adonde haga falta."""
        cx = MARGEN_DOCUMENTO + ANCHO_CONTENIDO / 2
        cy = MARGEN_DOCUMENTO + ALTO_CONTENIDO / 2
        forma = motor_formas.Forma(
            tipo, cx - ancho / 2, cy - alto / 2,
            cx + ancho / 2, cy + alto / 2, color, texto,
        )
        self.formas.formas.append(forma)
        self._forma_seleccionada = forma
        self.document().setModified(True)
        self.viewport().update()
        return forma

    def _forma_bajo(self, punto: QPointF) -> motor_formas.Forma | None:
        """Forma cuyo contorno pasa por `punto` (la de más arriba gana)."""
        for forma in reversed(self.formas.formas):
            if forma.contiene(punto):
                return forma
        return None

    def _manija_forma_bajo(self, punto: QPointF) -> str | None:
        if self._forma_seleccionada is None:
            return None
        for nombre, centro in self._forma_seleccionada.manijas().items():
            if (abs(punto.x() - centro.x()) <= TAMANO_MANIJA
                    and abs(punto.y() - centro.y()) <= TAMANO_MANIJA):
                return nombre
        return None

    def _quitar_forma_seleccionada(self) -> None:
        if self._forma_seleccionada is None:
            return
        self.formas.quitar(self._forma_seleccionada)
        self._forma_seleccionada = None
        self.document().setModified(True)
        self.viewport().update()

    def _pintar_formas(self, painter: QPainter) -> None:
        if not self.formas.formas:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for forma in self.formas.formas:
            motor_formas.dibujar_forma(painter, forma)
        if self._forma_seleccionada is not None:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            if self._forma_seleccionada.tipo == "texto":
                # El cuadro de texto no tiene borde propio: al seleccionarlo
                # se marca su caja con una línea punteada.
                painter.setPen(QPen(QColor(COLOR_MARCO), 1, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(self._forma_seleccionada.caja())
            painter.setPen(QPen(QColor(COLOR_MARCO), 1))
            painter.setBrush(QColor("white"))
            m = TAMANO_MANIJA
            for centro in self._forma_seleccionada.manijas().values():
                painter.drawRect(QRectF(centro.x() - m / 2,
                                        centro.y() - m / 2, m, m))

    # ------------------------------------------------------------------
    # Desborde y paginado auxiliar
    # ------------------------------------------------------------------

    def desborda(self) -> bool:
        """True si el contenido supera el alto de la hoja (puede pasar por
        cambios de formato: agrandar la letra, estirar una imagen)."""
        return self.document().size().height() > ALTO_CONTENIDO + 2 * MARGEN_DOCUMENTO + 1

    def contextMenuEvent(self, evento) -> None:
        """Menú estándar de edición + gestión de hojas del cuaderno."""
        menu = self.createStandardContextMenu(evento.pos())
        menu.addSeparator()
        menu.addAction("Insertar hoja antes",
                       lambda: self.gestionar_hoja.emit("antes"))
        menu.addAction("Insertar hoja después",
                       lambda: self.gestionar_hoja.emit("despues"))
        menu.addAction("Duplicar hoja",
                       lambda: self.gestionar_hoja.emit("duplicar"))
        menu.addAction("Eliminar hoja",
                       lambda: self.gestionar_hoja.emit("eliminar"))
        menu.exec(evento.globalPos())
        menu.deleteLater()

    def _pintar_numero(self, painter: QPainter) -> None:
        """Número de hoja, chiquito y centrado abajo (solo en pantalla)."""
        color = QColor("#5f5f5f" if self._pagina_negra else "#bdbdbd")
        painter.setPen(color)
        fuente = painter.font()
        fuente.setPointSize(7)
        painter.setFont(fuente)
        painter.drawText(
            QRect(0, self.viewport().height() - 16, self.viewport().width(), 12),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            str(self.numero),
        )

    def _pintar_aviso_desborde(self, painter: QPainter) -> None:
        """Triángulo rojo abajo a la derecha cuando el contenido no entra
        en la hoja (lo que no entra no sale en el PDF)."""
        if not self.desborda():
            return
        ancho = self.viewport().width()
        alto = self.viewport().height()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(COLOR_DESBORDE))
        painter.drawPolygon(QPolygonF([
            QPointF(ancho - 3, alto - 15), QPointF(ancho - 3, alto - 3),
            QPointF(ancho - 15, alto - 3),
        ]))

    def _posiciones_saltos(self) -> list[float]:
        """Coordenadas y (del documento) donde el contenido cruza de una
        hoja a la siguiente. En el modelo de hojas independientes el
        contenido no debería superar una hoja, pero la migración de los
        .cdoc viejos (una hoja continua) usa esto para repartir el
        documento en páginas. Simula la paginación de Qt: una línea que
        cruza el borde inferior pasa entera a la página siguiente."""
        revision = self.document().revision()
        if self._saltos_cache[0] == revision:
            return self._saltos_cache[1]

        saltos: list[float] = []
        limite = ALTO_CONTENIDO  # fondo de la página en curso, coords de hoja
        desplazamiento = 0.0     # espacio extra que insertaría la paginación
        layout_doc = self.document().documentLayout()
        bloque = self.document().firstBlock()
        while bloque.isValid():
            rect_bloque = layout_doc.blockBoundingRect(bloque)
            layout = bloque.layout()
            for i in range(layout.lineCount()):
                linea = layout.lineAt(i)
                y_linea = rect_bloque.y() + linea.y()
                alto = linea.height()
                tope = y_linea - MARGEN_DOCUMENTO + desplazamiento
                while tope + alto > limite:
                    if tope >= limite:
                        # El corte cae en espacio en blanco antes de la línea.
                        saltos.append(limite - desplazamiento + MARGEN_DOCUMENTO)
                    elif tope > limite - ALTO_CONTENIDO:
                        # La línea cruza el borde: pasa entera a la página
                        # siguiente. El corte va justo arriba de ella.
                        saltos.append(y_linea)
                        desplazamiento += limite - tope
                        tope = limite
                    else:
                        # Ya empieza al tope de la hoja y aun así no entra
                        # (imagen más alta que una página): el corte la
                        # atraviesa donde caiga.
                        saltos.append(limite - desplazamiento + MARGEN_DOCUMENTO)
                    limite += ALTO_CONTENIDO
            bloque = bloque.next()

        self._saltos_cache = (revision, saltos)
        return saltos

    # ------------------------------------------------------------------
    # Imágenes
    # ------------------------------------------------------------------

    def insertar_imagen(self, imagen: QImage, nombre: str | None = None) -> str:
        """Inserta una imagen en la posición del cursor y la registra como
        recurso del documento. Devuelve el nombre del recurso."""
        if imagen.isNull():
            raise ValueError("La imagen está vacía o no se pudo leer.")

        if nombre is None:
            nombre = f"img://{uuid.uuid4().hex}.png"

        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        imagen.save(buffer, "PNG")
        datos = bytes(buffer.data())
        buffer.close()

        self.registrar_recurso(nombre, datos)

        formato = QTextImageFormat()
        formato.setName(nombre)
        ancho, alto = imagen.width(), imagen.height()
        disponible = ANCHO_CONTENIDO - (
            self.hoja.sangria if self.hoja.margen_cuaderno else 0
        )
        if ancho > disponible:
            alto = int(alto * disponible / ancho)
            ancho = int(disponible)
        if alto > ALTO_CONTENIDO - 20:  # más alta que la hoja: se achica
            ancho = int(ancho * (ALTO_CONTENIDO - 20) / alto)
            alto = int(ALTO_CONTENIDO - 20)
        formato.setWidth(ancho)
        formato.setHeight(alto)
        desbordaba = self.desborda()
        self.textCursor().insertImage(formato)
        if not desbordaba and self.desborda():
            self.undo()
            self.contenido_no_cabe.emit()
        return nombre

    def registrar_recurso(self, nombre: str, datos: bytes) -> None:
        """Asocia bytes PNG a un nombre de recurso del documento."""
        imagen = QImage.fromData(datos)
        self.recursos[nombre] = datos
        self.document().addResource(
            QTextDocument.ResourceType.ImageResource, QUrl(nombre), imagen
        )

    def imagen_de_recurso(self, nombre: str) -> bytes | None:
        return self.recursos.get(nombre)

    def limpiar_recursos_huerfanos(self) -> None:
        """Elimina del registro las imágenes que ya no están en el documento.
        Muta el dict en el lugar: la vista de dos páginas lo comparte."""
        html = self.toHtml()
        for nombre in [n for n in self.recursos if n not in html]:
            del self.recursos[nombre]

    # ------------------------------------------------------------------
    # Fórmulas
    # ------------------------------------------------------------------

    def insertar_formula(self, latex: str, png: bytes,
                         cursor: QTextCursor | None = None) -> None:
        """Inserta una fórmula renderizada. El código LaTeX queda codificado
        en el nombre del recurso, así el doble clic permite reeditarla."""
        nombre = motor_latex.nombre_recurso(latex)
        self.registrar_recurso(nombre, png)
        imagen = QImage.fromData(png)
        escala = motor_latex.escala_pantalla()
        formato = QTextImageFormat()
        formato.setName(nombre)
        formato.setWidth(imagen.width() * escala)
        formato.setHeight(imagen.height() * escala)
        (cursor if cursor is not None else self.textCursor()).insertImage(formato)

    def keyPressEvent(self, evento) -> None:
        # Con una forma seleccionada, el teclado la maneja a ella.
        if self._forma_seleccionada is not None:
            tecla = evento.key()
            if tecla in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                self._quitar_forma_seleccionada()
                return
            if tecla == Qt.Key.Key_Escape:
                self._forma_seleccionada = None
                self.viewport().update()
                return
            flechas = {Qt.Key.Key_Left: (-2, 0), Qt.Key.Key_Right: (2, 0),
                       Qt.Key.Key_Up: (0, -2), Qt.Key.Key_Down: (0, 2)}
            if tecla in flechas:
                self._forma_seleccionada.mover(*flechas[tecla])
                self.document().setModified(True)
                self.viewport().update()
                return
            # Cualquier otra tecla vuelve al texto.
            self._forma_seleccionada = None
            self.viewport().update()

        if evento.matches(QKeySequence.StandardKey.Undo):
            self.deshacer()
            return
        if self._pausa_conversion and evento.text() and evento.text().isprintable():
            self._pausa_conversion = False
            self._numero_bloque_anterior = self.textCursor().blockNumber()
        desbordaba = self.desborda()
        super().keyPressEvent(evento)

        # La hoja se llenó con esta tecla: se saca lo recién tipeado y se
        # sigue en la hoja siguiente (lo ya escrito no se mueve). Si la
        # hoja ya desbordaba por un cambio de formato, no se toca nada.
        if desbordaba or not self.desborda():
            return
        texto = evento.text()
        if evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.textCursor().deletePreviousChar()
            self.continuar_en_siguiente.emit("")
        elif texto and texto.isprintable():
            self.textCursor().deletePreviousChar()
            self.continuar_en_siguiente.emit(texto)

    def deshacer(self) -> None:
        """Deshacer que no re-convierte un {{...}} recién restaurado.

        El código restaurado queda vetado: no se vuelve a convertir solo
        en esta sesión (siempre se puede insertar con el botón ∑)."""
        self._pausa_conversion = True
        self.undo()
        bloque = self.textCursor().block()
        for _, _, codigo in self._formulas_en(bloque.text()):
            self._formulas_vetadas.add(codigo)
        cerco = self._buscar_cerco()
        if cerco is not None:
            self._cercos_vetados.add(cerco[2])

    def _al_mover_cursor(self) -> None:
        """Convierte los {{formula}} completos que el cursor ya no está
        editando. Se dispara con cada movimiento del cursor, así funciona
        igual al tipear la última llave, al pegar o al salir de las llaves
        (y con cualquier método de entrada del sistema)."""
        if self._convirtiendo_formulas or not self.conversion_inline:
            return
        actual = self.textCursor().blockNumber()
        anterior = self._numero_bloque_anterior
        self._numero_bloque_anterior = actual
        if self._pausa_conversion:
            return
        for numero in {actual, anterior}:
            self._convertir_formulas_en_bloque(numero)
        self._convertir_cercos()

    @staticmethod
    def _formulas_en(texto: str) -> list[tuple[int, int, str]]:
        """Encuentra los {{...}} completos en `texto`, tolerando llaves
        anidadas del propio LaTeX (ej: {{x^{2}}}). Devuelve
        [(inicio, fin, código)] con fin exclusivo."""
        resultados = []
        i = 0
        while True:
            inicio = texto.find("{{", i)
            if inicio < 0:
                break
            cierre = None
            j = inicio + 2
            while True:
                fin = texto.find("}}", j)
                if fin < 0:
                    break
                codigo = texto[inicio + 2:fin]
                if codigo.count("{") == codigo.count("}"):
                    cierre = (inicio, fin + 2, codigo.strip())
                    break
                j = fin + 1
            if cierre is None:
                i = inicio + 2
                continue
            if cierre[2]:
                resultados.append(cierre)
            i = cierre[1]
        return resultados

    def _convertir_formulas_en_bloque(self, numero_bloque: int) -> None:
        bloque = self.document().findBlockByNumber(numero_bloque)
        if not bloque.isValid():
            return
        texto = bloque.text()
        if "{{" not in texto:
            return

        caret = self.textCursor().position()
        base = bloque.position()
        listas = []
        for inicio, fin, codigo in self._formulas_en(texto):
            if base + inicio < caret < base + fin:
                continue  # el cursor sigue adentro: todavía se está editando
            if codigo in self._formulas_vetadas:
                continue  # el usuario deshizo esta conversión a propósito
            try:
                png = motor_latex.renderizar(codigo)
            except ValueError:
                continue  # no es LaTeX válido: se deja como texto
            listas.append((base + inicio, base + fin, codigo, png))
        if not listas:
            return

        self._convirtiendo_formulas = True
        try:
            cursor = QTextCursor(self.document())
            cursor.beginEditBlock()
            # De atrás hacia adelante para no invalidar las posiciones.
            for inicio, fin, codigo, png in reversed(listas):
                cursor.setPosition(inicio)
                cursor.setPosition(fin, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
                self.insertar_formula(codigo, png, cursor)
            cursor.endEditBlock()
        finally:
            self._convirtiendo_formulas = False

    # ------------------------------------------------------------------
    # Bloques de código (```lenguaje ... ```)
    # ------------------------------------------------------------------

    def insertar_codigo(self, codigo: str, lenguaje: str) -> None:
        """Inserta un bloque de código coloreado en el cursor (botón </>).
        Si no entra en la hoja, se rechaza entero como un pegado."""
        desbordaba = self.desborda()
        motor_codigo.insertar_codigo(self.textCursor(), codigo, lenguaje)
        if not desbordaba and self.desborda():
            self.undo()
            self.contenido_no_cabe.emit()

    def _buscar_cerco(self) -> tuple[int, int, str, str] | None:
        """Primer cerco ```lenguaje ... ``` completo cuyo interior no está
        editando el cursor. Devuelve (inicio, fin, código, lenguaje) con
        posiciones del documento (fin = final de la línea de cierre)."""
        caret = self.textCursor().position()
        apertura: tuple | None = None  # (bloque de apertura, lenguaje)
        bloque = self.document().firstBlock()
        while bloque.isValid():
            texto = bloque.text().strip()
            if apertura is None:
                lenguaje = motor_codigo.lenguaje_de_cerco(texto)
                if lenguaje is not None:
                    apertura = (bloque, lenguaje)
            elif texto == "```":
                bloque_apertura, lenguaje = apertura
                apertura = None
                # Con el cursor entre la apertura y el cierre (incluida la
                # línea ```lenguaje, que puede estar a medio escribir) el
                # cerco todavía se está editando.
                if not (bloque_apertura.position() <= caret < bloque.position()):
                    lineas = []
                    linea = bloque_apertura.next()
                    while linea.isValid() and linea.position() < bloque.position():
                        lineas.append(linea.text())
                        linea = linea.next()
                    codigo = "\n".join(lineas)
                    if codigo.strip() and codigo not in self._cercos_vetados:
                        return (bloque_apertura.position(),
                                bloque.position() + bloque.length() - 1,
                                codigo, lenguaje)
            bloque = bloque.next()
        return None

    def _convertir_cercos(self) -> None:
        """Convierte un cerco completo en su bloque de código coloreado
        (uno por movimiento de cursor alcanza: el siguiente movimiento
        agarra el próximo). La conversión es un solo paso de deshacer."""
        datos = self._buscar_cerco()
        if datos is None:
            return
        inicio, fin, codigo, lenguaje = datos
        self._convirtiendo_formulas = True
        try:
            cursor = QTextCursor(self.document())
            cursor.beginEditBlock()
            cursor.setPosition(inicio)
            cursor.setPosition(fin, QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
            motor_codigo.insertar_codigo(cursor, codigo, lenguaje)
            cursor.endEditBlock()
        finally:
            self._convirtiendo_formulas = False

    # ------------------------------------------------------------------

    def _imagen_bajo(self, punto) -> tuple[int, QTextImageFormat] | None:
        """Si `punto` (coords del viewport) cae sobre una imagen, devuelve
        (posición del carácter de la imagen, formato)."""
        punto_doc = QPointF(
            punto.x() + self.horizontalScrollBar().value(),
            punto.y() + self.verticalScrollBar().value(),
        )
        golpe = self.document().documentLayout().hitTest(
            punto_doc, Qt.HitTestAccuracy.ExactHit
        )
        if golpe < 0:
            return None

        # El carácter de la imagen puede estar en `golpe` o justo antes.
        for posicion_char in (golpe, golpe - 1):
            if posicion_char < 0:
                continue
            cursor = QTextCursor(self.document())
            cursor.setPosition(posicion_char + 1)
            formato = cursor.charFormat()
            if not formato.isImageFormat():
                continue
            # Verifica que el clic cayó dentro del rectángulo de la imagen.
            inicio = QTextCursor(self.document())
            inicio.setPosition(posicion_char)
            fin = QTextCursor(self.document())
            fin.setPosition(posicion_char + 1)
            r_inicio = self.cursorRect(inicio)
            r_fin = self.cursorRect(fin)
            if (r_inicio.left() - 2 <= punto.x() <= r_fin.right() + 2
                    and r_inicio.top() - 2 <= punto.y() <= r_inicio.bottom() + 2):
                return posicion_char, formato.toImageFormat()
        return None

    def redimensionar_imagen(self, posicion: int, formato: QTextImageFormat,
                             ancho: float, alto: float) -> None:
        """Aplica nuevo tamaño a la imagen cuyo carácter termina en `posicion`."""
        cursor = QTextCursor(self.document())
        cursor.setPosition(posicion - 1)
        cursor.setPosition(posicion, QTextCursor.MoveMode.KeepAnchor)
        nuevo = QTextImageFormat(formato)
        nuevo.setWidth(ancho)
        nuevo.setHeight(alto)
        cursor.setCharFormat(nuevo)

    # ------------------------------------------------------------------
    # Manijas de redimensión (marco estilo Google Docs)
    # ------------------------------------------------------------------

    def _formato_imagen_en(self, posicion_char: int) -> QTextImageFormat | None:
        cursor = QTextCursor(self.document())
        cursor.setPosition(posicion_char + 1)
        formato = cursor.charFormat()
        return formato.toImageFormat() if formato.isImageFormat() else None

    def _rect_imagen_seleccionada(self) -> QRect | None:
        """Rectángulo de la imagen seleccionada, en coords del viewport."""
        if self._imagen_seleccionada is None:
            return None
        formato = self._formato_imagen_en(self._imagen_seleccionada)
        if formato is None:
            return None
        inicio = QTextCursor(self.document())
        inicio.setPosition(self._imagen_seleccionada)
        r = self.cursorRect(inicio)
        ancho = int(formato.width()) or 100
        alto = int(formato.height()) or 100
        # La imagen apoya sobre la línea de base, alineada a la izquierda.
        return QRect(r.left(), r.bottom() - alto, ancho, alto)

    @staticmethod
    def _manijas(rect: QRect) -> dict[str, QRect]:
        m = TAMANO_MANIJA

        def caja(x, y):
            return QRect(x - m // 2, y - m // 2, m, m)

        cx, cy = rect.center().x(), rect.center().y()
        return {
            "tl": caja(rect.left(), rect.top()),
            "t": caja(cx, rect.top()),
            "tr": caja(rect.right(), rect.top()),
            "r": caja(rect.right(), cy),
            "br": caja(rect.right(), rect.bottom()),
            "b": caja(cx, rect.bottom()),
            "bl": caja(rect.left(), rect.bottom()),
            "l": caja(rect.left(), cy),
        }

    def _manija_bajo(self, punto: QPoint) -> str | None:
        rect = self._rect_imagen_seleccionada()
        if rect is None:
            return None
        for nombre, caja in self._manijas(rect).items():
            if caja.adjusted(-2, -2, 2, 2).contains(punto):
                return nombre
        return None

    def _verificar_seleccion_imagen(self) -> None:
        """Quita el marco si la selección dejó de ser la imagen."""
        if self._imagen_seleccionada is None:
            return
        sel = self.textCursor()
        if not (sel.selectionStart() == self._imagen_seleccionada
                and sel.selectionEnd() == self._imagen_seleccionada + 1):
            self._imagen_seleccionada = None
            self._redimension = None
            self.viewport().update()

    def _iniciar_redimension(self, manija: str) -> None:
        rect = self._rect_imagen_seleccionada()
        if rect is None:
            return
        self._redimension = {
            "manija": manija,
            "rect": rect,
            "proporcion": rect.width() / max(rect.height(), 1),
            "nuevo": (rect.width(), rect.height()),
        }

    def _actualizar_redimension(self, punto: QPoint) -> None:
        datos = self._redimension
        rect, manija = datos["rect"], datos["manija"]

        # El punto de anclaje es el lado/esquina opuesto a la manija.
        ancla_x = rect.left() if manija in ("tr", "r", "br") else rect.right()
        ancla_y = rect.top() if manija in ("bl", "b", "br") else rect.bottom()

        ancho, alto = rect.width(), rect.height()
        if manija not in ("t", "b"):
            ancho = abs(punto.x() - ancla_x)
        if manija not in ("l", "r"):
            alto = abs(punto.y() - ancla_y)

        ancho = max(TAMANO_MINIMO_IMAGEN, min(ancho, ANCHO_CONTENIDO))
        alto = max(TAMANO_MINIMO_IMAGEN, alto)
        if manija in ESQUINAS:  # esquinas: proporción fija, manda el ancho
            alto = max(TAMANO_MINIMO_IMAGEN, round(ancho / datos["proporcion"]))

        datos["nuevo"] = (ancho, alto)
        self.viewport().update()

    def _terminar_redimension(self) -> None:
        datos = self._redimension
        self._redimension = None
        posicion = self._imagen_seleccionada
        if datos is None or posicion is None:
            return
        formato = self._formato_imagen_en(posicion)
        if formato is not None:
            ancho, alto = datos["nuevo"]
            self.redimensionar_imagen(posicion + 1, formato, ancho, alto)
            # Vuelve a seleccionar la imagen para que el marco siga visible.
            cursor = QTextCursor(self.document())
            cursor.setPosition(posicion)
            cursor.setPosition(posicion + 1, QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(cursor)
        self.viewport().update()

    def _pintar_marco_imagen(self, painter: QPainter) -> None:
        rect = self._rect_imagen_seleccionada()
        if rect is None:
            return
        color = QColor(COLOR_MARCO)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        if self._redimension is not None:
            ancho, alto = self._redimension["nuevo"]
            vista_previa = QRect(rect.left(), rect.bottom() - alto, ancho, alto)
            pen = QPen(color, 1, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(vista_previa)
            return

        painter.setPen(QPen(color, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
        painter.setPen(QPen(color, 1))
        painter.setBrush(QColor("white"))
        for caja in self._manijas(rect).values():
            painter.drawRect(caja)

    # ------------------------------------------------------------------
    # Lápiz
    # ------------------------------------------------------------------

    def activar_lapiz(self, activo: bool) -> None:
        self._lapiz_activo = activo
        self._trazo_en_curso = None
        if activo:
            self.viewport().setCursor(cursor_lapiz())
        else:
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)

    def _a_coords_documento(self, pos) -> tuple[float, float]:
        x = pos.x() + self.horizontalScrollBar().value()
        # En la franja del margen de cuaderno tampoco se dibuja: los
        # puntos del trazo se frenan en la línea.
        if self.hoja.margen_cuaderno:
            x = max(x, MARGEN_DOCUMENTO + self.hoja.sangria)
        return (x, pos.y() + self.verticalScrollBar().value())

    def paintEvent(self, evento) -> None:
        # Fondo y patrón de hoja, debajo del texto (el stylesheet deja el
        # fondo del QTextEdit transparente para que esto se vea).
        painter = QPainter(self.viewport())
        painter.fillRect(
            evento.rect(),
            QColor(COLOR_FONDO_NEGRO if self._pagina_negra else COLOR_FONDO_BLANCO),
        )
        self._pintar_fondo_pdf(painter)
        self._pintar_hoja(painter)
        painter.end()

        super().paintEvent(evento)

        painter = QPainter(self.viewport())
        if self.trazos.trazos:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            for trazo in self.trazos.trazos:
                dibujar_trazo(painter, trazo)
        self._pintar_formas(painter)
        if self._imagen_seleccionada is not None:
            self._pintar_marco_imagen(painter)
        self._pintar_asa_sangria(painter)
        self._pintar_numero(painter)
        self._pintar_aviso_desborde(painter)
        painter.end()

    # ------------------------------------------------------------------
    # Mouse
    # ------------------------------------------------------------------

    def mousePressEvent(self, evento) -> None:
        if self._lapiz_activo and evento.button() == Qt.MouseButton.LeftButton:
            self._trazo_en_curso = self.trazos.nuevo_trazo()
            self._trazo_en_curso.puntos.append(
                self._a_coords_documento(evento.position())
            )
            self.viewport().update()
            return

        if evento.button() == Qt.MouseButton.LeftButton:
            punto = evento.position().toPoint()

            # ¿Agarró la línea del margen de cuaderno? Empieza el arrastre
            # de la sangría (el texto se reacomoda al soltar).
            if self._sobre_linea_margen(evento.position()):
                self._arrastrando_sangria = True
                return

            # ¿Manija de la forma seleccionada? Redimensiona / mueve extremo.
            manija_forma = self._manija_forma_bajo(evento.position())
            if manija_forma is not None:
                self._arrastre_forma = {"modo": "manija", "manija": manija_forma}
                return

            # ¿Clic sobre el contorno de una forma? La selecciona y empieza
            # a moverla; un clic fuera la deselecciona (y sigue como clic
            # normal de texto).
            forma = self._forma_bajo(evento.position())
            if forma is not None:
                self._forma_seleccionada = forma
                self._arrastre_forma = {
                    "modo": "mover",
                    "x": evento.position().x(), "y": evento.position().y(),
                }
                self.viewport().update()
                return
            if self._forma_seleccionada is not None:
                self._forma_seleccionada = None
                self.viewport().update()

            # ¿Clic sobre una manija del marco? Empieza la redimensión.
            manija = self._manija_bajo(punto)
            if manija is not None:
                self._iniciar_redimension(manija)
                return

            golpe = self._imagen_bajo(punto)
            if golpe is not None:
                posicion_char, _ = golpe
                seleccion = self.textCursor()
                ya_seleccionada = (
                    seleccion.hasSelection()
                    and seleccion.selectionStart() == posicion_char
                    and seleccion.selectionEnd() == posicion_char + 1
                )
                if not ya_seleccionada:
                    # Primer clic: selecciona la imagen y muestra el marco
                    # con manijas (lista para arrastrar, cortar o borrar).
                    cursor = QTextCursor(self.document())
                    cursor.setPosition(posicion_char)
                    cursor.setPosition(posicion_char + 1,
                                       QTextCursor.MoveMode.KeepAnchor)
                    self.setTextCursor(cursor)
                    self._imagen_seleccionada = posicion_char
                    self.viewport().update()
                    return
                # Si ya estaba seleccionada, el clic sigue su curso normal:
                # QTextEdit inicia el arrastre de la selección.
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento) -> None:
        if self._trazo_en_curso is not None:
            self._trazo_en_curso.puntos.append(
                self._a_coords_documento(evento.position())
            )
            self.viewport().update()
            return
        if self._redimension is not None:
            self._actualizar_redimension(evento.position().toPoint())
            return
        if self._arrastrando_sangria:
            x_doc = evento.position().x() + self.horizontalScrollBar().value()
            self.hoja.fijar_sangria(x_doc - MARGEN_DOCUMENTO)
            self.viewport().update()
            return
        if self._arrastre_forma is not None and self._forma_seleccionada is not None:
            datos = self._arrastre_forma
            punto = evento.position()
            if datos["modo"] == "manija":
                self._forma_seleccionada.mover_manija(
                    datos["manija"], punto.x(), punto.y()
                )
            else:
                self._forma_seleccionada.mover(punto.x() - datos["x"],
                                               punto.y() - datos["y"])
                datos["x"], datos["y"] = punto.x(), punto.y()
            self.viewport().update()
            return
        # Sin botones apretados: cursor según lo que haya bajo el mouse.
        if not self._lapiz_activo:
            punto = evento.position()
            cursor_mouse = Qt.CursorShape.IBeamCursor
            manija_forma = self._manija_forma_bajo(punto)
            if self._sobre_linea_margen(punto):
                cursor_mouse = Qt.CursorShape.SizeHorCursor
            elif manija_forma is not None:
                cursor_mouse = CURSORES_MANIJA.get(
                    manija_forma, Qt.CursorShape.CrossCursor
                )
            elif self._forma_bajo(punto) is not None:
                cursor_mouse = Qt.CursorShape.SizeAllCursor
            elif self._imagen_seleccionada is not None:
                manija = self._manija_bajo(punto.toPoint())
                if manija is not None:
                    cursor_mouse = CURSORES_MANIJA[manija]
            self.viewport().setCursor(cursor_mouse)
        super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento) -> None:
        if self._trazo_en_curso is not None:
            self._trazo_en_curso = None
            # los trazos se guardan en el .cdoc: cuentan como cambio
            self.document().setModified(True)
            return
        if self._redimension is not None:
            self._terminar_redimension()
            return
        if self._arrastrando_sangria:
            self._arrastrando_sangria = False
            self.aplicar_hoja()  # recién acá se reacomoda el texto
            self.sangria_cambiada.emit()  # las demás hojas hacen lo mismo
            return
        if self._arrastre_forma is not None:
            self._arrastre_forma = None
            if self._forma_seleccionada is not None:
                self._forma_seleccionada.normalizar()
            self.document().setModified(True)
            return
        super().mouseReleaseEvent(evento)

    def mouseDoubleClickEvent(self, evento) -> None:
        if self._lapiz_activo:
            return
        forma = self._forma_bajo(evento.position())
        if forma is not None and forma.tipo == "texto":
            self.forma_texto_doble_clic.emit(forma)
            return
        golpe = self._imagen_bajo(evento.position().toPoint())
        if golpe is not None:
            posicion_char, formato = golpe
            self.imagen_doble_clic.emit(posicion_char + 1, formato)
            return
        super().mouseDoubleClickEvent(evento)

    # ------------------------------------------------------------------
    # Portapapeles y arrastre
    # ------------------------------------------------------------------

    def canInsertFromMimeData(self, source) -> bool:
        return source.hasImage() or source.hasUrls() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:
        if source.hasImage():
            self.insertar_imagen(QImage(source.imageData()))
            return
        if source.hasUrls():
            urls_imagen = [
                u for u in source.urls()
                if u.isLocalFile() and u.toLocalFile().lower().endswith(EXTENSIONES_IMAGEN)
            ]
            if urls_imagen:
                for url in urls_imagen:
                    self.insertar_imagen(QImage(url.toLocalFile()))
                return
        desbordaba = self.desborda()
        super().insertFromMimeData(source)
        # Un pegado que no entra en la hoja se rechaza entero (el pegado
        # es un solo paso de deshacer, así que undo lo revierte exacto).
        if not desbordaba and self.desborda():
            self.undo()
            self.contenido_no_cabe.emit()
