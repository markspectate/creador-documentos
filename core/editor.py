"""Editor de una hoja del cuaderno.

Cada EditorTexto es UNA hoja A4 de tamaño fijo y sin scroll propio: la
ventana las apila en una grilla (1 o 2 columnas) dentro de un QScrollArea.

Desborde: cuando lo que se escribe, pega o inserta no entra en la hoja,
lo que sobra (desde la primera línea que cruza el borde inferior hasta el
final) se corta y se emite con `desborde`; la ventana lo pone al principio
de la hoja siguiente (que a su vez desborda en cascada si hace falta). El
corte va dentro del mismo paso de deshacer que la edición que lo provocó,
y la ventana agrupa los pasos de todas las hojas tocadas para que un solo
Ctrl+Z deshaga la operación completa.

Imágenes (herramientas/imagenes.py), con la versatilidad de Docs/Word:
- Un clic selecciona: marco con 8 manijas y una barrita flotante con el
  modo de ajuste (en línea, texto alrededor izq./der., detrás o delante
  del texto), alineación, rotar, tamaño original, tamaño exacto y borrar.
  Lo mismo está en el menú del clic derecho.
- Arrastrar la imagen la mueve: en línea, a otra posición del texto (una
  rayita azul marca dónde cae); con texto alrededor, se re-ancla en la
  línea donde se suelta y flota del lado más cercano; libre (detrás o
  delante), a cualquier punto de la hoja.
- Manijas: las esquinas mantienen la proporción (Shift = libre), los
  bordes estiran. Vista previa real con la medida en cm.
- Todo pasa por la pila de deshacer de la hoja. Las imágenes libres no son
  texto: cada cambio suyo deja una marca invisible en el documento (un
  cambio de formato del marco raíz) y se recuerdan las fotos antes/después
  del modelo para restaurarlas al deshacer/rehacer.

Además: fórmulas {{...}} y cercos de código, lápiz, formas flotantes, tipo
de hoja (rayada/cuadriculada/margen de cuaderno), fondo blanco/negro y
aviso de desborde (triángulo rojo) para lo que no se puede partir (una
imagen más alta que la hoja).

El ancho y alto del contenido son fijos (ANCHO_CONTENIDO × ALTO_CONTENIDO)
para que coincidan con el área útil de una hoja A4 con márgenes de 2,5 cm;
así cada hoja en pantalla se corresponde con una página del PDF exportado.
"""

import uuid

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QImage, QKeySequence, QPainter, QPen, QPolygonF, QTextCursor,
    QTextDocument, QTextFormat, QTextImageFormat,
)
from PySide6.QtWidgets import QApplication, QMenu, QTextEdit

from core import fuentes
from formulas import latex as motor_latex
from herramientas import codigo as motor_codigo
from herramientas import formas as motor_formas
from herramientas import hoja as motor_hoja
from herramientas import imagenes as motor_imagenes
from herramientas.barra_imagen import AYUDAS as AYUDAS_IMAGEN, BarraImagen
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

# Selección / redimensión de imágenes
TAMANO_MANIJA = 9          # lado del cuadradito, en px
TAMANO_MINIMO_IMAGEN = 20  # ancho/alto mínimo al redimensionar
COLOR_MARCO = "#1a73e8"
UMBRAL_ARRASTRE = 4        # px que hay que mover el mouse para arrastrar

CURSORES_MANIJA = {
    "tl": Qt.CursorShape.SizeFDiagCursor, "br": Qt.CursorShape.SizeFDiagCursor,
    "tr": Qt.CursorShape.SizeBDiagCursor, "bl": Qt.CursorShape.SizeBDiagCursor,
    "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
    "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
}
ESQUINAS = ("tl", "tr", "bl", "br")

# Propiedad del marco raíz que se toca para dejar un paso de deshacer
# cuando cambian las imágenes libres (no afecta el dibujo ni el HTML).
PROPIEDAD_MARCA = QTextFormat.Property.UserProperty + 7

ALINEACIONES_IMAGEN = {
    "alinear_izquierda": Qt.AlignmentFlag.AlignLeft,
    "alinear_centro": Qt.AlignmentFlag.AlignHCenter,
    "alinear_derecha": Qt.AlignmentFlag.AlignRight,
}

# Recursos de imagen de todas las hojas (nombre -> PNG). Cada hoja tiene
# su propio documento, pero una imagen puede pasar de una a otra (desborde,
# cortar y pegar, arrastrar): con este registro la hoja que la recibe la
# encuentra igual (ver loadResource).
_RECURSOS_GLOBALES: dict[str, bytes] = {}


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
    # pedido de tamaño exacto para la imagen seleccionada (barrita / libre)
    pedir_tamano_imagen = Signal()
    # lo que no entró en la hoja: ((fragmento, formato de bloque, formato
    # de carácter), posición del cursor dentro del fragmento o -1)
    desborde = Signal(object, int)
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

        # Imágenes: dibujante propio (nítido) e imágenes libres
        motor_imagenes.instalar_manejador(self.document())
        self.imagenes_libres = motor_imagenes.ModeloImagenesLibres()
        # imagen seleccionada: {"tipo": "texto", "pos": int} o
        # {"tipo": "libre", "img": ImagenLibre}, o None
        self._sel: dict | None = None
        self._presion: dict | None = None      # clic sobre imagen, sin mover aún
        self._arrastre_img: dict | None = None  # arrastre de imagen en curso
        self._redimension: dict | None = None   # arrastre de manija en curso
        self.barra_imagen = BarraImagen(self.viewport())
        self.barra_imagen.accion.connect(self._accion_barra)
        self._timer_barra = QTimer(self, singleShot=True, interval=0)
        self._timer_barra.timeout.connect(self._actualizar_barra_imagen)

        # Deshacer de las imágenes libres: paso de deshacer -> (antes, después)
        self._efectos: dict[int, tuple[list, list]] = {}
        self._marca = 0
        self.document().undoCommandAdded.connect(self._purgar_efectos)
        # La ventana engancha acá el deshacer agrupado entre hojas.
        self.deshacer_grupo = None

        # Desborde hacia la hoja siguiente: solo cuando la ventana lo
        # atiende (un editor suelto, como el de la migración, no corta).
        self.flujo_activo = False
        self._timer_desborde = QTimer(self, singleShot=True, interval=0)
        self._timer_desborde.timeout.connect(self._revisar_desborde)
        # Agrupado de lo tipeado en un solo paso de deshacer.
        self._corrida: tuple[int, int] | None = None
        self._en_tecla = False
        self._conversion_pendiente = False

        self.setAcceptRichText(True)
        self.setLineWrapMode(QTextEdit.LineWrapMode.FixedPixelWidth)
        # El ancho de envoltura incluye los márgenes del documento: así el
        # renglón mide ANCHO_CONTENIDO, igual que en el PDF.
        self.setFrameShape(QTextEdit.Shape.NoFrame)
        self.setLineWrapColumnOrWidth(ANCHO_PAGINA)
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
        # Al editar, los saltos y las imágenes se mueven: hay que repintar
        # todo el viewport y reubicar la barrita de la imagen.
        self.document().contentsChanged.connect(self._contenido_cambio)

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

    def _contenido_cambio(self) -> None:
        self.viewport().update()
        if self._sel is not None:
            self._timer_barra.start()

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
    # Desborde: lo que no entra pasa a la hoja siguiente
    # ------------------------------------------------------------------

    def _limite_inferior(self) -> float:
        """y (coords del documento) del borde inferior del área útil."""
        return MARGEN_DOCUMENTO + ALTO_CONTENIDO + 0.5

    def _inicio_de_linea(self, posicion: int) -> int:
        bloque = self.document().findBlock(posicion)
        layout = bloque.layout()
        if layout is None or layout.lineCount() == 0:
            return bloque.position()
        linea = layout.lineForTextPosition(posicion - bloque.position())
        if not linea.isValid():
            return bloque.position()
        return bloque.position() + linea.textStart()

    def _corte_bruto(self) -> int | None:
        """Posición donde empieza lo que no entra en la hoja: el inicio de
        la primera línea que cruza el borde inferior, o de la línea donde
        está anclada una imagen con texto alrededor que lo cruza. None si
        todo entra. (Los márgenes de párrafo sobrantes no cuentan.)"""
        documento = self.document()
        layout_doc = documento.documentLayout()
        limite = self._limite_inferior()
        candidatos = []
        bloque = documento.firstBlock()
        while bloque.isValid() and not candidatos:
            layout = bloque.layout()
            if layout is not None and layout.lineCount():
                y_bloque = layout_doc.blockBoundingRect(bloque).y()
                for i in range(layout.lineCount()):
                    linea = layout.lineAt(i)
                    if y_bloque + linea.y() + linea.height() > limite:
                        candidatos.append(bloque.position() + linea.textStart())
                        break
            bloque = bloque.next()
        for posicion, formato in self._imagenes_texto():
            if motor_imagenes.posicion_flotante(documento, formato) is None:
                continue
            marco = motor_imagenes.marco_de(documento, formato)
            if layout_doc.frameBoundingRect(marco).bottom() > limite:
                candidatos.append(self._inicio_de_linea(posicion))
        return min(candidatos) if candidatos else None

    def _posicion_corte(self) -> int | None:
        corte = self._corte_bruto()
        if corte is None or corte > 0:
            return corte
        # Lo primero de la hoja ya no entra solo (una imagen más alta que
        # la hoja): queda acá con el triángulo y lo demás pasa a la otra.
        documento = self.document()
        primero = documento.firstBlock()
        layout = primero.layout()
        if layout is not None and layout.lineCount() > 1:
            return primero.position() + layout.lineAt(1).textStart()
        siguiente = primero.next()
        return siguiente.position() if siguiente.isValid() else None

    def desborda(self) -> bool:
        """True si hay contenido que no entra en la hoja."""
        return self._corte_bruto() is not None

    def _reflujar_al_terminar(self, seguir_caret: bool) -> None:
        """Después de una edición propia (su bloque de edición ya cerrado,
        así Qt re-diagramó): si algo no entra, el corte se suma a ese
        mismo paso de deshacer."""
        if not self.flujo_activo or self._corte_bruto() is None:
            return
        cursor = QTextCursor(self.document())
        cursor.joinPreviousEditBlock()
        try:
            self._reflujar(seguir_caret)
        finally:
            cursor.endEditBlock()
        self._corrida = None

    def _reflujar(self, seguir_caret: bool) -> bool:
        """Corta lo que no entra y lo emite con `desborde`. El layout tiene
        que estar al día (no llamarlo con un bloque de edición abierto que
        tenga cambios; ver _reflujar_al_terminar)."""
        if not self.flujo_activo:
            return False
        corte = self._posicion_corte()
        if corte is None:
            return False
        documento = self.document()
        fin = documento.characterCount() - 1
        bloque = documento.findBlock(corte)
        en_inicio_de_bloque = bloque.position() == corte
        if corte >= fin and not en_inicio_de_bloque:
            return False

        cursor = QTextCursor(documento)
        cursor.setPosition(corte)
        cursor.setPosition(fin, QTextCursor.MoveMode.KeepAnchor)
        paquete = (cursor.selection(), bloque.blockFormat(), bloque.charFormat())

        caret = self.textCursor().position()
        desplazamiento = caret - corte if seguir_caret and caret >= corte else -1

        # Si el corte cae al principio de un párrafo, también se va el
        # salto de párrafo anterior (la hoja termina limpia).
        inicio = corte - 1 if en_inicio_de_bloque and corte > 0 else corte
        cursor.setPosition(inicio)
        cursor.setPosition(fin, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        if self._sel is not None and self._sel["tipo"] == "texto" \
                and self._sel["pos"] >= inicio:
            self._deseleccionar()
        self.desborde.emit(paquete, desplazamiento)
        return True

    def recibir_al_principio(self, paquete, desplazamiento: int) -> None:
        """Pone lo que desbordó de la hoja anterior al principio de esta
        (y desborda a su vez si ahora no entra). Con desplazamiento >= 0
        el cursor sigue escribiendo acá."""
        fragmento, formato_bloque, formato_caracter = paquete
        self._adoptar_recursos(fragmento.toHtml())
        documento = self.document()
        cursor = QTextCursor(documento)
        cursor.beginEditBlock()
        try:
            vacia = documento.characterCount() <= 1
            cursor.setPosition(0)
            if not vacia:
                cursor.insertBlock()
                cursor.setPosition(0)
            cursor.setBlockFormat(formato_bloque)
            cursor.setBlockCharFormat(formato_caracter)
            if not fragmento.isEmpty():
                cursor.insertFragment(fragmento)
            fin = cursor.position()
        finally:
            cursor.endEditBlock()
        if desplazamiento >= 0:
            caret = QTextCursor(documento)
            caret.setPosition(min(desplazamiento, fin))
            self.setTextCursor(caret)
        self._corrida = None
        self._reflujar_al_terminar(seguir_caret=desplazamiento >= 0)

    def programar_revision(self) -> None:
        """Revisión diferida del desborde (cambios de formato, fórmulas,
        etc.): las ediciones propias del editor ya cortan en el momento."""
        if self.flujo_activo:
            self._timer_desborde.start()

    def _revisar_desborde(self) -> None:
        documento = self.document()
        # Recién deshecho: se respeta el estado restaurado tal cual.
        if documento.availableRedoSteps() > 0 or self._corte_bruto() is None:
            return
        cursor = QTextCursor(documento)
        cursor.beginEditBlock()
        try:
            self._reflujar(seguir_caret=self.hasFocus())
        finally:
            cursor.endEditBlock()
        self._corrida = None

    def contextMenuEvent(self, evento) -> None:
        """Menú de imagen (si el clic cae en una) o de edición, más la
        gestión de hojas del cuaderno."""
        golpe = self._imagen_en(QPointF(evento.pos()))
        if golpe is not None:
            self._seleccionar(golpe)
            menu = self._menu_imagen()
        else:
            menu = self.createStandardContextMenu(evento.pos())
            # Deshacer/rehacer del menú estándar pasan por los propios
            # (agrupado entre hojas e imágenes libres).
            for accion in menu.actions():
                if accion.objectName() == "edit-undo":
                    accion.triggered.disconnect()
                    accion.triggered.connect(self.deshacer)
                elif accion.objectName() == "edit-redo":
                    accion.triggered.disconnect()
                    accion.triggered.connect(self.rehacer)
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
        """Triángulo rojo abajo a la derecha cuando hay contenido que no
        entra y no se puede partir (una imagen más alta que la hoja): en el
        PDF ocupa el margen de abajo y se corta en el borde del papel. Al
        abrir un .cdoc, lo que sí se puede partir se reparte solo."""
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
    # Recursos de imagen
    # ------------------------------------------------------------------

    def registrar_recurso(self, nombre: str, datos: bytes) -> None:
        """Asocia bytes PNG a un nombre de recurso del documento."""
        imagen = QImage.fromData(datos)
        self.recursos[nombre] = datos
        _RECURSOS_GLOBALES[nombre] = datos
        self.document().addResource(
            QTextDocument.ResourceType.ImageResource, QUrl(nombre), imagen
        )

    def imagen_de_recurso(self, nombre: str) -> bytes | None:
        datos = self.recursos.get(nombre)
        return datos if datos is not None else _RECURSOS_GLOBALES.get(nombre)

    def loadResource(self, tipo, nombre):
        """Una imagen que llegó de otra hoja (pegada, desbordada): se toma
        del registro global y queda registrada en esta."""
        clave = nombre.toString()
        if (tipo == QTextDocument.ResourceType.ImageResource
                and clave not in self.recursos and clave in _RECURSOS_GLOBALES):
            datos = _RECURSOS_GLOBALES[clave]
            self.recursos[clave] = datos
            return QImage.fromData(datos)
        return super().loadResource(tipo, nombre)

    def pasar_px_a_pt(self) -> None:
        """Convierte los tamaños de letra en px (texto pegado de la web) a
        pt: px × 72 / 96. Si quedan px, Qt los usa para dibujar por encima
        de los pt, y el combo de tamaño y los estilos (que cambian los pt)
        no harían nada en pantalla. Trabaja sobre los formatos, no sobre el
        HTML, para no tocar código pegado que diga "font-size". Las imágenes
        se saltean. El que llama decide el deshacer (bloque de edición o
        deshacer desactivado)."""
        px = QTextFormat.Property.FontPixelSize

        def a_pt(formato):
            tamano = formato.intProperty(px)
            formato.clearProperty(px)
            formato.setFontPointSize(tamano * 72 / 96)
            return formato

        documento = self.document()
        # Primero se junta qué cambiar: aplicar formatos mientras se
        # recorren los fragmentos invalida el recorrido.
        bloques, fragmentos = [], []
        bloque = documento.firstBlock()
        while bloque.isValid():
            if bloque.charFormat().hasProperty(px) or bloque.blockFormat().hasProperty(px):
                bloques.append(bloque.position())
            iterador = bloque.begin()
            while not iterador.atEnd():
                fragmento = iterador.fragment()
                formato = fragmento.charFormat()
                if formato.hasProperty(px) and not formato.isImageFormat():
                    fragmentos.append((fragmento.position(), fragmento.length(),
                                       a_pt(formato)))
                iterador += 1
            bloque = bloque.next()
        if not bloques and not fragmentos:
            return

        cursor = QTextCursor(documento)
        for posicion in bloques:
            cursor.setPosition(posicion)
            if cursor.blockCharFormat().hasProperty(px):
                cursor.setBlockCharFormat(a_pt(cursor.blockCharFormat()))
            if cursor.blockFormat().hasProperty(px):
                cursor.setBlockFormat(a_pt(cursor.blockFormat()))
        for posicion, largo, formato in fragmentos:
            cursor.setPosition(posicion)
            cursor.setPosition(posicion + largo, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(formato)

    def _adoptar_recursos(self, html: str | None = None) -> None:
        """Registra en esta hoja las imágenes de otras hojas que aparecen
        en `html` (por defecto, el de esta hoja)."""
        if html is None:
            html = self.toHtml()
        for nombre, datos in list(_RECURSOS_GLOBALES.items()):
            if nombre not in self.recursos and nombre in html:
                self.registrar_recurso(nombre, datos)

    def recursos_usados(self) -> dict[str, bytes]:
        """Imágenes que la hoja usa de verdad (texto + imágenes libres)."""
        html = self.toHtml()
        usados = {}
        for nombre in set(self.recursos) | set(_RECURSOS_GLOBALES):
            if nombre in html or nombre in self.imagenes_libres.nombres():
                datos = self.imagen_de_recurso(nombre)
                if datos is not None:
                    usados[nombre] = datos
        return usados

    def limpiar_recursos_huerfanos(self) -> None:
        """Deja en el registro exactamente las imágenes en uso. Muta el
        dict en el lugar."""
        usados = self.recursos_usados()
        for nombre in [n for n in self.recursos if n not in usados]:
            del self.recursos[nombre]
        for nombre, datos in usados.items():
            if nombre not in self.recursos:
                self.registrar_recurso(nombre, datos)

    # ------------------------------------------------------------------
    # Inserción de imágenes y fórmulas
    # ------------------------------------------------------------------

    def _disponible(self) -> float:
        """Ancho útil para texto (descontando el margen de cuaderno)."""
        return ANCHO_CONTENIDO - (self.hoja.sangria if self.hoja.margen_cuaderno else 0)

    def _ajustar_a_hoja(self, ancho: float, alto: float) -> tuple[int, int]:
        """Achica (manteniendo la proporción) lo que no entra en la hoja."""
        disponible = self._disponible()
        if ancho > disponible:
            alto = alto * disponible / ancho
            ancho = disponible
        tope = ALTO_CONTENIDO - 20
        if alto > tope:
            ancho = ancho * tope / alto
            alto = tope
        return max(1, int(ancho)), max(1, int(alto))

    def insertar_imagen(self, imagen: QImage, nombre: str | None = None) -> str:
        """Inserta una imagen en línea en la posición del cursor y la
        registra como recurso. Si no entra en lo que queda de la hoja, pasa
        a la siguiente. Devuelve el nombre del recurso."""
        if imagen.isNull():
            raise ValueError("La imagen está vacía o no se pudo leer.")
        if nombre is None:
            nombre = f"img://{uuid.uuid4().hex}.png"
        self.registrar_recurso(nombre, motor_imagenes.png_de(imagen))

        formato = QTextImageFormat()
        formato.setName(nombre)
        ancho, alto = self._ajustar_a_hoja(imagen.width(), imagen.height())
        formato.setWidth(ancho)
        formato.setHeight(alto)
        cursor = self.textCursor()
        cursor.beginEditBlock()
        try:
            cursor.insertImage(formato)
        finally:
            cursor.endEditBlock()
        self.setTextCursor(cursor)
        self._corrida = None
        self._reflujar_al_terminar(seguir_caret=True)
        return nombre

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

    # ------------------------------------------------------------------
    # Teclado y deshacer
    # ------------------------------------------------------------------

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

        if self._sel is not None and self._tecla_imagen(evento):
            return

        if evento.matches(QKeySequence.StandardKey.Undo):
            self.deshacer()
            return
        if evento.matches(QKeySequence.StandardKey.Redo):
            self.rehacer()
            return
        if self._pausa_conversion and evento.text() and evento.text().isprintable():
            self._pausa_conversion = False
            self._numero_bloque_anterior = self.textCursor().blockNumber()

        texto = evento.text()
        es_salto = evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        agrega = es_salto or evento.key() == Qt.Key.Key_Tab or (
            bool(texto) and texto.isprintable())
        if not agrega:
            super().keyPressEvent(evento)
            return

        # Lo que agrega texto va en un bloque de edición, para que un
        # eventual corte por desborde quede en el mismo paso de deshacer.
        # Las letras seguidas se suman al bloque anterior (como el
        # deshacer normal de Qt, que deshace la corrida entera).
        documento = self.document()
        caret = self.textCursor()
        sigue_corrida = (not es_salto and not caret.hasSelection()
                         and self._corrida == (caret.position(), documento.revision()))
        cursor = QTextCursor(documento)
        if sigue_corrida:
            cursor.joinPreviousEditBlock()
        else:
            cursor.beginEditBlock()
        self._en_tecla = True
        try:
            super().keyPressEvent(evento)
        finally:
            self._en_tecla = False
            cursor.endEditBlock()
        self._reflujar_al_terminar(seguir_caret=True)
        self._corrida = (self.textCursor().position(), documento.revision())
        if self._conversion_pendiente:
            # La conversión de {{...}} y cercos va como paso propio, así
            # Ctrl+Z la revierte sin borrar lo tipeado.
            self._conversion_pendiente = False
            self._al_mover_cursor()

    def deshacer(self) -> None:
        """Ctrl+Z. Si el último paso fue un desborde que tocó varias hojas,
        la ventana lo deshace en todas a la vez."""
        if self.deshacer_grupo is not None and self.deshacer_grupo(self):
            return
        self.deshacer_local()

    def deshacer_local(self) -> None:
        """Deshacer que no re-convierte un {{...}} recién restaurado y que
        restaura las imágenes libres.

        El código restaurado queda vetado: no se vuelve a convertir solo
        en esta sesión (siempre se puede insertar con el botón ∑)."""
        self._pausa_conversion = True
        self._corrida = None
        documento = self.document()
        antes = documento.availableUndoSteps()
        self.undo()
        despues = documento.availableUndoSteps()
        for paso in range(antes, despues, -1):
            if paso in self._efectos:
                self._restaurar_libres(self._efectos[paso][0])
        bloque = self.textCursor().block()
        for _, _, codigo in self._formulas_en(bloque.text()):
            self._formulas_vetadas.add(codigo)
        cerco = self._buscar_cerco()
        if cerco is not None:
            self._cercos_vetados.add(cerco[2])

    def rehacer(self) -> None:
        self._corrida = None
        documento = self.document()
        antes = documento.availableUndoSteps()
        self.redo()
        despues = documento.availableUndoSteps()
        for paso in range(antes + 1, despues + 1):
            if paso in self._efectos:
                self._restaurar_libres(self._efectos[paso][1])

    def _purgar_efectos(self) -> None:
        """Un paso nuevo descarta lo que se podía rehacer: las fotos de
        esos pasos ya no corresponden."""
        tope = self.document().availableUndoSteps()
        for paso in [p for p in self._efectos if p >= tope]:
            del self._efectos[paso]

    def _restaurar_libres(self, lista: list) -> None:
        self.imagenes_libres.cargar_lista(lista)
        if self._sel is not None and self._sel["tipo"] == "libre":
            self._deseleccionar()
        self.viewport().update()

    def _operacion_libres(self, cambio, antes: list | None = None) -> None:
        """Aplica `cambio(cursor)` (que modifica las imágenes libres y
        quizá el texto) como UN paso de deshacer."""
        if antes is None:
            antes = self.imagenes_libres.a_lista()
        documento = self.document()
        cursor = QTextCursor(documento)
        cursor.beginEditBlock()
        try:
            cambio(cursor)
            self._marca += 1
            raiz = documento.rootFrame()
            formato = raiz.frameFormat()
            formato.setProperty(PROPIEDAD_MARCA, self._marca)
            raiz.setFrameFormat(formato)
        finally:
            cursor.endEditBlock()
        self._reflujar_al_terminar(seguir_caret=False)
        self._efectos[documento.availableUndoSteps()] = (
            antes, self.imagenes_libres.a_lista())
        self._corrida = None
        documento.setModified(True)
        self.viewport().update()

    def _al_mover_cursor(self) -> None:
        """Convierte los {{formula}} completos que el cursor ya no está
        editando. Se dispara con cada movimiento del cursor, así funciona
        igual al tipear la última llave, al pegar o al salir de las llaves
        (y con cualquier método de entrada del sistema)."""
        if self._convirtiendo_formulas or not self.conversion_inline:
            return
        if self._en_tecla:
            # Se convierte después de la tecla, como paso de deshacer propio.
            self._conversion_pendiente = True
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
        Lo que no entre en la hoja sigue en la siguiente."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        try:
            motor_codigo.insertar_codigo(cursor, codigo, lenguaje)
        finally:
            cursor.endEditBlock()
        self.setTextCursor(cursor)
        self._corrida = None
        self._reflujar_al_terminar(seguir_caret=True)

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
    # Imágenes: geometría y selección
    # ------------------------------------------------------------------

    def _desplazamiento(self) -> QPointF:
        return QPointF(self.horizontalScrollBar().value(),
                       self.verticalScrollBar().value())

    def _imagenes_texto(self) -> list[tuple[int, QTextImageFormat]]:
        """(posición, formato) de cada carácter de imagen del documento."""
        resultado = []
        bloque = self.document().begin()
        while bloque.isValid():
            iterador = bloque.begin()
            while not iterador.atEnd():
                fragmento = iterador.fragment()
                if fragmento.isValid() and fragmento.charFormat().isImageFormat():
                    formato = fragmento.charFormat().toImageFormat()
                    for k in range(fragmento.length()):
                        resultado.append((fragmento.position() + k, formato))
                iterador += 1
            bloque = bloque.next()
        return resultado

    def _formato_imagen_en(self, posicion_char: int) -> QTextImageFormat | None:
        """Formato del carácter de imagen en esa posición (leído del
        fragmento: QTextCursor.charFormat() le borra el índice de objeto,
        que es lo que dice si la imagen es flotante)."""
        if posicion_char < 0 or posicion_char >= self.document().characterCount() - 1:
            return None
        iterador = self.document().findBlock(posicion_char).begin()
        while not iterador.atEnd():
            fragmento = iterador.fragment()
            inicio = fragmento.position()
            if fragmento.isValid() and inicio <= posicion_char < inicio + fragmento.length():
                formato = fragmento.charFormat()
                return formato.toImageFormat() if formato.isImageFormat() else None
            iterador += 1
        return None

    def _rect_imagen_texto(self, posicion: int,
                           formato: QTextImageFormat | None = None) -> QRectF | None:
        """Rectángulo visible de una imagen del texto, en coords del viewport."""
        if formato is None:
            formato = self._formato_imagen_en(posicion)
            if formato is None:
                return None
        documento = self.document()
        tamano = motor_imagenes.tamano_formato(documento, formato)
        desplazamiento = self._desplazamiento()
        flotante = motor_imagenes.posicion_flotante(documento, formato)
        if flotante is not None:
            marco = motor_imagenes.marco_de(documento, formato)
            r = documento.documentLayout().frameBoundingRect(marco)
            if flotante == motor_imagenes.POSICION_FLOTANTE["derecha"]:
                x = r.right() - tamano.width()
            else:
                x = r.left()
            return QRectF(x, r.top(), tamano.width(),
                          tamano.height()).translated(-desplazamiento)
        bloque = documento.findBlock(posicion)
        layout = bloque.layout()
        if layout is None or layout.lineCount() == 0:
            return None
        relativa = posicion - bloque.position()
        linea = layout.lineForTextPosition(relativa)
        if not linea.isValid():
            return None
        # Origen del layout del bloque en coords del documento.
        origen = (documento.documentLayout().blockBoundingRect(bloque).topLeft()
                  - layout.boundingRect().topLeft())
        x = origen.x() + linea.cursorToX(relativa)[0]
        base = origen.y() + linea.y() + linea.ascent()  # la imagen apoya en la base
        return QRectF(x, base - tamano.height(), tamano.width(),
                      tamano.height()).translated(-desplazamiento)

    def _imagen_en(self, punto: QPointF) -> dict | None:
        """Imagen bajo `punto` (viewport), de la capa de más arriba a la
        de más abajo. Las de detrás del texto se agarran donde no hay
        letras encima."""
        for imagen in reversed(self.imagenes_libres.capa(True)):
            if imagen.rect().contains(punto):
                return {"tipo": "libre", "img": imagen}
        for posicion, formato in reversed(self._imagenes_texto()):
            rect = self._rect_imagen_texto(posicion, formato)
            if rect is not None and rect.adjusted(-1, -1, 1, 1).contains(punto):
                return {"tipo": "texto", "pos": posicion}
        punto_doc = punto + self._desplazamiento()
        sobre_letra = self.document().documentLayout().hitTest(
            punto_doc, Qt.HitTestAccuracy.ExactHit) >= 0
        if not sobre_letra:
            for imagen in reversed(self.imagenes_libres.capa(False)):
                if imagen.rect().contains(punto):
                    return {"tipo": "libre", "img": imagen}
        return None

    def _rect_seleccion(self) -> QRectF | None:
        sel = self._sel
        if sel is None:
            return None
        if sel["tipo"] == "libre":
            if sel["img"] not in self.imagenes_libres.imagenes:
                return None
            return sel["img"].rect()
        return self._rect_imagen_texto(sel["pos"])

    def _formato_seleccion(self) -> QTextImageFormat | None:
        if self._sel is None or self._sel["tipo"] != "texto":
            return None
        return self._formato_imagen_en(self._sel["pos"])

    def _nombre_seleccion(self) -> str | None:
        if self._sel is None:
            return None
        if self._sel["tipo"] == "libre":
            return self._sel["img"].nombre
        formato = self._formato_seleccion()
        return formato.name() if formato is not None else None

    def modo_imagen_seleccionada(self) -> str | None:
        if self._sel is None:
            return None
        if self._sel["tipo"] == "libre":
            return self._sel["img"].modo
        formato = self._formato_seleccion()
        if formato is None:
            return None
        return motor_imagenes.modo_de_formato(self.document(), formato)

    def tamano_imagen_seleccionada(self) -> tuple[int, int] | None:
        rect = self._rect_seleccion()
        if rect is None:
            return None
        return round(rect.width()), round(rect.height())

    def _seleccionar(self, golpe: dict) -> None:
        if golpe["tipo"] == "texto":
            self._seleccionar_texto(golpe["pos"])
        else:
            self._seleccionar_libre(golpe["img"])

    def _seleccionar_texto(self, posicion: int) -> None:
        if self._formato_imagen_en(posicion) is None:
            self._deseleccionar()
            return
        self._forma_seleccionada = None
        self._sel = {"tipo": "texto", "pos": posicion}
        cursor = QTextCursor(self.document())
        cursor.setPosition(posicion)
        cursor.setPosition(posicion + 1, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        self._timer_barra.start()
        self.viewport().update()

    def _seleccionar_libre(self, imagen) -> None:
        self._forma_seleccionada = None
        self._sel = {"tipo": "libre", "img": imagen}
        cursor = self.textCursor()
        if cursor.hasSelection():
            cursor.clearSelection()
            self.setTextCursor(cursor)
        self._timer_barra.start()
        self.viewport().update()

    def _deseleccionar(self) -> None:
        self._sel = None
        self._presion = None
        self._arrastre_img = None
        self._redimension = None
        self.barra_imagen.hide()
        self.viewport().update()

    def _verificar_seleccion_imagen(self) -> None:
        """Quita el marco si la selección de texto dejó de ser la imagen."""
        if self._sel is None or self._sel["tipo"] != "texto":
            return
        seleccion = self.textCursor()
        posicion = self._sel["pos"]
        if not (seleccion.selectionStart() == posicion
                and seleccion.selectionEnd() == posicion + 1):
            self._deseleccionar()

    def focusOutEvent(self, evento) -> None:
        # Al pasar a otra hoja se suelta la imagen (no al abrir un menú o
        # un diálogo, que vuelven acá).
        if evento.reason() not in (Qt.FocusReason.PopupFocusReason,
                                   Qt.FocusReason.ActiveWindowFocusReason):
            if self._sel is not None:
                self._deseleccionar()
        super().focusOutEvent(evento)

    @staticmethod
    def _manijas(rect: QRectF) -> dict[str, QRectF]:
        m = TAMANO_MANIJA

        def caja(x, y):
            return QRectF(x - m / 2, y - m / 2, m, m)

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

    def _manija_bajo(self, punto: QPointF) -> str | None:
        rect = self._rect_seleccion()
        if rect is None:
            return None
        for nombre, caja in self._manijas(rect).items():
            if caja.adjusted(-3, -3, 3, 3).contains(punto):
                return nombre
        return None

    # ------------------------------------------------------------------
    # Barrita flotante y menú de la imagen
    # ------------------------------------------------------------------

    def _alineacion_seleccion(self) -> str | None:
        if self._sel is None or self._sel["tipo"] != "texto":
            return None
        bloque = self.document().findBlock(self._sel["pos"])
        alineacion = bloque.blockFormat().alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask
        for clave, valor in ALINEACIONES_IMAGEN.items():
            if alineacion == valor:
                return clave
        return "alinear_izquierda"

    def _es_formula_seleccion(self) -> bool:
        nombre = self._nombre_seleccion()
        return nombre is not None and motor_latex.latex_de_recurso(nombre) is not None

    def _actualizar_barra_imagen(self) -> None:
        rect = self._rect_seleccion()
        barra = self.barra_imagen
        if (rect is None or self._arrastre_img is not None
                or self._redimension is not None or self._lapiz_activo):
            barra.hide()
            if rect is None and self._sel is not None:
                self._sel = None
                self.viewport().update()
            return
        barra.actualizar(self.modo_imagen_seleccionada(),
                         self._alineacion_seleccion(), self._es_formula_seleccion())
        ancho_v, alto_v = self.viewport().width(), self.viewport().height()
        x = min(max(rect.left(), 4), ancho_v - barra.width() - 4)
        y = rect.bottom() + 10
        if y + barra.height() > alto_v - 4:
            y = rect.top() - barra.height() - 10
            if y < 4:
                y = min(rect.bottom() - barra.height() - 8, alto_v - barra.height() - 4)
        barra.move(int(x), int(y))
        barra.show()
        barra.raise_()

    def _accion_barra(self, clave: str) -> None:
        if clave in motor_imagenes.MODOS:
            self.cambiar_modo_imagen(clave)
        elif clave in ALINEACIONES_IMAGEN:
            self.alinear_imagen(clave)
        elif clave == "rotar":
            self.rotar_imagen()
        elif clave == "original":
            self.tamano_original_imagen()
        elif clave == "tamano":
            self.pedir_tamano_imagen.emit()
        elif clave == "borrar":
            self.borrar_imagen_seleccionada()
        self.setFocus()

    def _menu_imagen(self) -> QMenu:
        menu = QMenu(self)
        es_formula = self._es_formula_seleccion()
        modo = self.modo_imagen_seleccionada()
        if not es_formula:
            for clave in motor_imagenes.MODOS:
                accion = menu.addAction(AYUDAS_IMAGEN[clave])
                accion.setCheckable(True)
                accion.setChecked(clave == modo)
                accion.triggered.connect(
                    lambda _=False, c=clave: self._accion_barra(c))
            menu.addSeparator()
        if modo == "linea":
            alineacion = self._alineacion_seleccion()
            for clave in ALINEACIONES_IMAGEN:
                accion = menu.addAction(AYUDAS_IMAGEN[clave])
                accion.setCheckable(True)
                accion.setChecked(clave == alineacion)
                accion.triggered.connect(
                    lambda _=False, c=clave: self._accion_barra(c))
            menu.addSeparator()
        claves = ("tamano",) if es_formula else ("rotar", "original", "tamano")
        for clave in claves:
            menu.addAction(AYUDAS_IMAGEN[clave],
                           lambda c=clave: self._accion_barra(c))
        menu.addSeparator()
        menu.addAction("Cortar", self.cortar_imagen)
        menu.addAction("Copiar", self.copiar_imagen)
        menu.addAction("Borrar", self.borrar_imagen_seleccionada)
        return menu

    def _tecla_imagen(self, evento) -> bool:
        """Teclas con una imagen seleccionada. True si se consumió."""
        tecla = evento.key()
        if tecla == Qt.Key.Key_Escape:
            if self._sel["tipo"] == "texto":
                cursor = QTextCursor(self.document())
                cursor.setPosition(self._sel["pos"] + 1)
                self.setTextCursor(cursor)
            self._deseleccionar()
            return True
        if self._sel["tipo"] != "libre":
            return False  # Supr, Ctrl+X, etc.: los maneja la selección de texto
        if tecla in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.borrar_imagen_seleccionada()
            return True
        if evento.matches(QKeySequence.StandardKey.Copy):
            self.copiar_imagen()
            return True
        if evento.matches(QKeySequence.StandardKey.Cut):
            self.cortar_imagen()
            return True
        paso = 10 if evento.modifiers() & Qt.KeyboardModifier.ShiftModifier else 2
        flechas = {Qt.Key.Key_Left: (-paso, 0), Qt.Key.Key_Right: (paso, 0),
                   Qt.Key.Key_Up: (0, -paso), Qt.Key.Key_Down: (0, paso)}
        if tecla in flechas:
            imagen = self._sel["img"]
            dx, dy = flechas[tecla]

            def mover(_cursor):
                imagen.x += dx
                imagen.y += dy
            self._operacion_libres(mover)
            self._timer_barra.start()
            return True
        if evento.matches(QKeySequence.StandardKey.Undo) or \
                evento.matches(QKeySequence.StandardKey.Redo):
            return False
        # Cualquier otra tecla vuelve al texto.
        self._deseleccionar()
        return False

    # ------------------------------------------------------------------
    # Imágenes: operaciones
    # ------------------------------------------------------------------

    def _formato_nuevo(self, nombre: str, ancho: float, alto: float) -> QTextImageFormat:
        formato = QTextImageFormat()
        formato.setName(nombre)
        formato.setWidth(round(ancho))
        formato.setHeight(round(alto))
        return formato

    @staticmethod
    def _insertar_en(cursor: QTextCursor, posicion: int,
                     formato: QTextImageFormat, modo: str) -> None:
        cursor.setPosition(posicion)
        if modo in motor_imagenes.POSICION_FLOTANTE:
            cursor.insertImage(formato, motor_imagenes.POSICION_FLOTANTE[modo])
        else:
            cursor.insertImage(formato)

    def _mover_imagen_texto(self, origen: int, destino: int, modo: str,
                            formato: QTextImageFormat | None = None) -> int:
        """Mueve (o re-inserta con otro modo) la imagen del carácter
        `origen` a la posición `destino` (contada antes de quitarla), como
        un solo paso de deshacer. Devuelve su posición final."""
        if formato is None:
            formato = self._formato_imagen_en(origen)
        tamano = motor_imagenes.tamano_formato(self.document(), formato)
        nuevo = self._formato_nuevo(formato.name(), tamano.width(), tamano.height())
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        try:
            cursor.setPosition(origen)
            cursor.setPosition(origen + 1, QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
            final = destino - 1 if destino > origen else destino
            self._insertar_en(cursor, final, nuevo, modo)
        finally:
            cursor.endEditBlock()
        self._corrida = None
        self._reflujar_al_terminar(seguir_caret=False)
        return final

    def _ancla_para(self, y_doc: float) -> int:
        """Inicio de la línea que está a la altura `y_doc` (para anclar una
        imagen con texto alrededor donde se la suelta)."""
        x = MARGEN_DOCUMENTO + (self.hoja.sangria if self.hoja.margen_cuaderno else 0) + 2
        posicion = self.document().documentLayout().hitTest(
            QPointF(x, y_doc), Qt.HitTestAccuracy.FuzzyHit)
        return self._inicio_de_linea(max(posicion, 0))

    def _lado_para(self, rect: QRectF) -> str:
        centro = MARGEN_DOCUMENTO + ANCHO_CONTENIDO / 2
        return "izquierda" if rect.center().x() < centro else "derecha"

    def cambiar_modo_imagen(self, modo: str) -> None:
        sel = self._sel
        if sel is None or modo not in motor_imagenes.MODOS:
            return
        if sel["tipo"] == "texto":
            posicion = sel["pos"]
            formato = self._formato_imagen_en(posicion)
            if formato is None:
                return
            actual = motor_imagenes.modo_de_formato(self.document(), formato)
            if modo == actual:
                return
            if modo in motor_imagenes.MODOS_TEXTO:
                final = self._mover_imagen_texto(posicion, posicion, modo, formato)
                self._seleccionar_texto(final)
                return
            # De texto a libre: queda exactamente donde se veía.
            rect = self._rect_imagen_texto(posicion, formato)
            imagen = motor_imagenes.ImagenLibre(
                formato.name(), rect.x(), rect.y(), rect.width(), rect.height(),
                delante=(modo == "delante"))

            def a_libre(cursor):
                cursor.setPosition(posicion)
                cursor.setPosition(posicion + 1, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
                self.imagenes_libres.imagenes.append(imagen)
            self._operacion_libres(a_libre)
            self._seleccionar_libre(imagen)
            return

        imagen = sel["img"]
        if modo == imagen.modo:
            return
        if modo in motor_imagenes.MODOS_LIBRES:
            def cambiar_capa(_cursor):
                imagen.delante = modo == "delante"
                self.imagenes_libres.imagenes.remove(imagen)
                self.imagenes_libres.imagenes.append(imagen)
            self._operacion_libres(cambiar_capa)
            self._seleccionar_libre(imagen)
            return
        # De libre a texto: en línea donde está su esquina, o con texto
        # alrededor anclada a la línea de su borde superior.
        rect = imagen.rect()
        rect_doc = rect.translated(self._desplazamiento())
        if modo == "linea":
            destino = max(0, self.document().documentLayout().hitTest(
                rect_doc.topLeft(), Qt.HitTestAccuracy.FuzzyHit))
            ancho, alto = self._ajustar_a_hoja(rect.width(), rect.height())
        else:
            destino = self._ancla_para(rect_doc.top())
            ancho, alto = rect.width(), rect.height()
        formato = self._formato_nuevo(imagen.nombre, ancho, alto)

        def a_texto(cursor):
            self.imagenes_libres.imagenes.remove(imagen)
            self._insertar_en(cursor, destino, formato, modo)
        self._operacion_libres(a_texto)
        self._seleccionar_texto(destino)

    def alinear_imagen(self, clave: str) -> None:
        if self._sel is None or self._sel["tipo"] != "texto":
            return
        cursor = QTextCursor(self.document())
        cursor.setPosition(self._sel["pos"])
        formato = cursor.blockFormat()
        formato.setAlignment(ALINEACIONES_IMAGEN[clave])
        cursor.setBlockFormat(formato)
        self._corrida = None
        self._timer_barra.start()

    def aplicar_tamano_seleccion(self, ancho: float, alto: float) -> None:
        """Tamaño exacto (diálogo) para la imagen seleccionada."""
        if self._sel is None:
            return
        ancho = max(TAMANO_MINIMO_IMAGEN, ancho)
        alto = max(TAMANO_MINIMO_IMAGEN, alto)
        if self._sel["tipo"] == "texto":
            posicion = self._sel["pos"]
            formato = self._formato_imagen_en(posicion)
            if formato is not None:
                self.redimensionar_imagen(posicion + 1, formato, ancho, alto)
                self._seleccionar_texto(posicion)
            return
        imagen = self._sel["img"]

        def redimensionar(_cursor):
            imagen.ancho, imagen.alto = ancho, alto
        self._operacion_libres(redimensionar)
        self._timer_barra.start()

    def redimensionar_imagen(self, posicion: int, formato: QTextImageFormat,
                             ancho: float, alto: float) -> None:
        """Aplica nuevo tamaño a la imagen cuyo carácter termina en
        `posicion` (lo que deje de entrar pasa a la hoja siguiente)."""
        ancho = min(ancho, self._disponible())
        alto = min(alto, ALTO_CONTENIDO - 4)
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        try:
            cursor.setPosition(posicion - 1)
            cursor.setPosition(posicion, QTextCursor.MoveMode.KeepAnchor)
            nuevo = QTextImageFormat(formato)  # conserva si es flotante
            nuevo.setWidth(round(ancho))
            nuevo.setHeight(round(alto))
            cursor.setCharFormat(nuevo)
        finally:
            cursor.endEditBlock()
        self._corrida = None
        self._reflujar_al_terminar(seguir_caret=False)

    def rotar_imagen(self) -> None:
        nombre = self._nombre_seleccion()
        datos = self.imagen_de_recurso(nombre) if nombre else None
        if datos is None or self._es_formula_seleccion():
            return
        nombre_nuevo = f"img://{uuid.uuid4().hex}.png"
        self.registrar_recurso(nombre_nuevo, motor_imagenes.rotar_png(datos))
        if self._sel["tipo"] == "texto":
            posicion = self._sel["pos"]
            formato = self._formato_imagen_en(posicion)
            tamano = motor_imagenes.tamano_formato(self.document(), formato)
            ancho, alto = self._ajustar_a_hoja(tamano.height(), tamano.width())
            cursor = QTextCursor(self.document())
            cursor.beginEditBlock()
            try:
                cursor.setPosition(posicion)
                cursor.setPosition(posicion + 1, QTextCursor.MoveMode.KeepAnchor)
                nuevo = QTextImageFormat(formato)
                nuevo.setName(nombre_nuevo)
                nuevo.setWidth(ancho)
                nuevo.setHeight(alto)
                cursor.setCharFormat(nuevo)
            finally:
                cursor.endEditBlock()
            self._corrida = None
            self._reflujar_al_terminar(seguir_caret=False)
            self._seleccionar_texto(posicion)
            return
        imagen = self._sel["img"]

        def rotar(_cursor):
            centro = imagen.rect().center()
            imagen.nombre = nombre_nuevo
            imagen.ancho, imagen.alto = imagen.alto, imagen.ancho
            imagen.x = centro.x() - imagen.ancho / 2
            imagen.y = centro.y() - imagen.alto / 2
        self._operacion_libres(rotar)
        self._timer_barra.start()

    def tamano_original_imagen(self) -> None:
        nombre = self._nombre_seleccion()
        datos = self.imagen_de_recurso(nombre) if nombre else None
        if datos is None:
            return
        original = QImage.fromData(datos)
        ancho, alto = self._ajustar_a_hoja(original.width(), original.height())
        self.aplicar_tamano_seleccion(ancho, alto)

    def borrar_imagen_seleccionada(self) -> None:
        sel = self._sel
        if sel is None:
            return
        if sel["tipo"] == "texto":
            cursor = QTextCursor(self.document())
            cursor.setPosition(sel["pos"])
            cursor.setPosition(sel["pos"] + 1, QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
            self.setTextCursor(cursor)
            self._deseleccionar()
            return
        imagen = sel["img"]
        self._deseleccionar()
        self._operacion_libres(lambda _c: self.imagenes_libres.imagenes.remove(imagen))

    def copiar_imagen(self) -> None:
        nombre = self._nombre_seleccion()
        datos = self.imagen_de_recurso(nombre) if nombre else None
        if self._sel is not None and self._sel["tipo"] == "texto":
            self.copy()  # conserva fórmulas y formato al pegar en la app
        elif datos is not None:
            QApplication.clipboard().setImage(QImage.fromData(datos))

    def cortar_imagen(self) -> None:
        self.copiar_imagen()
        self.borrar_imagen_seleccionada()

    # ------------------------------------------------------------------
    # Imágenes: arrastre y redimensión con el mouse
    # ------------------------------------------------------------------

    def _actualizar_arrastre(self, punto: QPointF) -> None:
        datos = self._arrastre_img
        delta = punto - self._presion["punto"]
        rect = self._presion["rect"].translated(delta)
        datos["rect"] = rect
        sel = self._sel
        if sel["tipo"] == "libre":
            sel["img"].x, sel["img"].y = rect.x(), rect.y()
        else:
            formato = self._formato_imagen_en(sel["pos"])
            modo = motor_imagenes.modo_de_formato(self.document(), formato)
            punto_doc = punto + self._desplazamiento()
            if modo == "linea":
                datos["destino"] = max(0, self.document().documentLayout().hitTest(
                    punto_doc, Qt.HitTestAccuracy.FuzzyHit))
            else:
                datos["destino"] = self._ancla_para(
                    rect.translated(self._desplazamiento()).top())
                datos["lado"] = self._lado_para(rect)
            datos["modo"] = modo
        self.viewport().update()

    def _terminar_arrastre(self) -> None:
        datos = self._arrastre_img
        self._arrastre_img = None
        sel = self._sel
        if sel is None:
            return
        if sel["tipo"] == "libre":
            self._operacion_libres(lambda _c: None, antes=self._presion["antes"])
            self._timer_barra.start()
            return
        origen = sel["pos"]
        destino = datos.get("destino")
        if destino is None:
            self._timer_barra.start()
            return
        modo = datos["modo"]
        if modo == "linea":
            if destino in (origen, origen + 1):
                self._timer_barra.start()
                self.viewport().update()
                return
        else:
            modo = datos["lado"]
            actual = self._inicio_de_linea(origen)
            mismo_sitio = destino in (origen, actual) and modo == \
                motor_imagenes.modo_de_formato(self.document(), self._formato_imagen_en(origen))
            if mismo_sitio:
                self._timer_barra.start()
                self.viewport().update()
                return
        final = self._mover_imagen_texto(origen, destino, modo)
        self._seleccionar_texto(final)

    def _iniciar_redimension(self, manija: str) -> None:
        rect = self._rect_seleccion()
        if rect is None:
            return
        self._redimension = {
            "manija": manija,
            "rect": QRectF(rect),
            "nuevo": QRectF(rect),
            "antes": self.imagenes_libres.a_lista(),
        }
        self.barra_imagen.hide()

    def _actualizar_redimension(self, punto: QPointF, libre: bool) -> None:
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
        ancho = max(TAMANO_MINIMO_IMAGEN, ancho)
        alto = max(TAMANO_MINIMO_IMAGEN, alto)

        en_texto = self._sel is not None and self._sel["tipo"] == "texto"
        tope_ancho = self._disponible() if en_texto else 3 * ANCHO_PAGINA
        tope_alto = ALTO_CONTENIDO - 4 if en_texto else 3 * ALTO_PAGINA
        if manija in ESQUINAS and not libre:
            # Proporción fija: manda el lado que más se estiró.
            escala = max(ancho / rect.width(), alto / rect.height())
            escala = min(escala, tope_ancho / rect.width(), tope_alto / rect.height())
            escala = max(escala, TAMANO_MINIMO_IMAGEN / min(rect.width(), rect.height()))
            ancho, alto = rect.width() * escala, rect.height() * escala
        else:
            ancho, alto = min(ancho, tope_ancho), min(alto, tope_alto)

        x = ancla_x - ancho if manija in ("tl", "l", "bl") else ancla_x
        y = ancla_y - alto if manija in ("tl", "t", "tr") else ancla_y
        if manija in ("t", "b"):
            x = rect.left()
        if manija in ("l", "r"):
            y = rect.top()
        datos["nuevo"] = QRectF(x, y, ancho, alto)
        self.viewport().update()

    def _terminar_redimension(self) -> None:
        datos = self._redimension
        self._redimension = None
        sel = self._sel
        if datos is None or sel is None:
            return
        nuevo = datos["nuevo"]
        if sel["tipo"] == "texto":
            posicion = sel["pos"]
            formato = self._formato_imagen_en(posicion)
            if formato is not None:
                self.redimensionar_imagen(posicion + 1, formato,
                                          nuevo.width(), nuevo.height())
                self._seleccionar_texto(posicion)
        else:
            imagen = sel["img"]

            def redimensionar(_cursor):
                imagen.x, imagen.y = nuevo.x(), nuevo.y()
                imagen.ancho, imagen.alto = nuevo.width(), nuevo.height()
            self._operacion_libres(redimensionar, antes=datos["antes"])
        self._timer_barra.start()
        self.viewport().update()

    # ------------------------------------------------------------------
    # Imágenes: pintado
    # ------------------------------------------------------------------

    def _imagen_qt(self, nombre: str) -> QImage | None:
        return motor_imagenes.a_qimage(self.document().resource(
            QTextDocument.ResourceType.ImageResource, QUrl(nombre)))

    def _pintar_libres(self, painter: QPainter, delante: bool) -> None:
        for imagen in self.imagenes_libres.capa(delante):
            motor_imagenes.dibujar_imagen(painter, imagen.rect(),
                                          self._imagen_qt(imagen.nombre),
                                          imagen.nombre)

    def _pintar_seleccion_imagen(self, painter: QPainter) -> None:
        rect = self._rect_seleccion()
        if rect is None:
            return
        color = QColor(COLOR_MARCO)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        nombre = self._nombre_seleccion()

        if self._redimension is not None:
            nuevo = self._redimension["nuevo"]
            motor_imagenes.dibujar_imagen(painter, nuevo, self._imagen_qt(nombre),
                                          nombre, opacidad=0.75)
            painter.setPen(QPen(color, 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(nuevo)
            self._pintar_medida(painter, nuevo)
            return

        arrastre = self._arrastre_img
        if arrastre is not None and self._sel["tipo"] == "texto":
            fantasma = arrastre.get("rect", rect)
            motor_imagenes.dibujar_imagen(painter, fantasma, self._imagen_qt(nombre),
                                          nombre, opacidad=0.5)
            painter.setPen(QPen(color, 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(fantasma)
            self._pintar_destino(painter, arrastre)
            return

        painter.setPen(QPen(color, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
        if arrastre is not None:
            return
        painter.setPen(QPen(color, 1))
        painter.setBrush(QColor("white"))
        for caja in self._manijas(rect).values():
            painter.drawRect(caja)

    def _pintar_destino(self, painter: QPainter, arrastre: dict) -> None:
        """Rayita azul donde caerá la imagen al soltarla."""
        destino = arrastre.get("destino")
        if destino is None:
            return
        cursor = QTextCursor(self.document())
        cursor.setPosition(min(destino, self.document().characterCount() - 1))
        r = self.cursorRect(cursor)
        painter.setPen(QPen(QColor(COLOR_MARCO), 2))
        if arrastre.get("modo") == "linea":
            painter.drawLine(r.left(), r.top(), r.left(), r.bottom())
        else:
            # Ancla de una imagen con texto alrededor: raya en el borde
            # del lado donde va a flotar, a la altura de la línea.
            x_izq = MARGEN_DOCUMENTO + (self.hoja.sangria if self.hoja.margen_cuaderno else 0)
            x_der = MARGEN_DOCUMENTO + ANCHO_CONTENIDO
            x = x_izq if arrastre.get("lado") == "izquierda" else x_der
            painter.drawLine(int(x), r.top(), int(x), r.bottom() + 24)

    def _pintar_medida(self, painter: QPainter, rect: QRectF) -> None:
        texto = motor_imagenes.texto_medida(rect.width(), rect.height(), PX_POR_MM)
        fuente = painter.font()
        fuente.setPointSize(8)
        painter.setFont(fuente)
        metrica = painter.fontMetrics()
        ancho = metrica.horizontalAdvance(texto) + 10
        alto = metrica.height() + 4
        x = min(rect.right() - ancho, self.viewport().width() - ancho - 2)
        y = rect.bottom() + 6
        if y + alto > self.viewport().height():
            y = rect.bottom() - alto - 4
        caja = QRectF(max(x, 2), y, ancho, alto)
        painter.setPen(QPen(QColor("#a6a6a6"), 1))
        painter.setBrush(QColor("#d9d9d9"))
        painter.drawRect(caja)
        painter.setPen(QColor("#2f2f2f"))
        painter.drawText(caja, Qt.AlignmentFlag.AlignCenter, texto)

    # ------------------------------------------------------------------
    # Lápiz
    # ------------------------------------------------------------------

    def activar_lapiz(self, activo: bool) -> None:
        self._lapiz_activo = activo
        self._trazo_en_curso = None
        if activo:
            self._deseleccionar()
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
        # Fondo, patrón de hoja e imágenes de detrás, debajo del texto (el
        # stylesheet deja el fondo del QTextEdit transparente).
        painter = QPainter(self.viewport())
        painter.fillRect(
            evento.rect(),
            QColor(COLOR_FONDO_NEGRO if self._pagina_negra else COLOR_FONDO_BLANCO),
        )
        self._pintar_fondo_pdf(painter)
        self._pintar_hoja(painter)
        self._pintar_libres(painter, delante=False)
        painter.end()

        super().paintEvent(evento)

        painter = QPainter(self.viewport())
        self._pintar_libres(painter, delante=True)
        if self.trazos.trazos:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            for trazo in self.trazos.trazos:
                dibujar_trazo(painter, trazo)
        self._pintar_formas(painter)
        if self._sel is not None:
            self._pintar_seleccion_imagen(painter)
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
            punto = evento.position()

            # ¿Agarró la línea del margen de cuaderno? Empieza el arrastre
            # de la sangría (el texto se reacomoda al soltar).
            if self._sobre_linea_margen(punto):
                self._arrastrando_sangria = True
                return

            # ¿Manija de la forma seleccionada? Redimensiona / mueve extremo.
            manija_forma = self._manija_forma_bajo(punto)
            if manija_forma is not None:
                self._arrastre_forma = {"modo": "manija", "manija": manija_forma}
                return

            # ¿Manija de la imagen seleccionada? Empieza la redimensión.
            manija = self._manija_bajo(punto)
            if manija is not None:
                self._iniciar_redimension(manija)
                return

            # ¿Clic sobre el contorno de una forma? La selecciona y empieza
            # a moverla; un clic fuera la deselecciona.
            forma = self._forma_bajo(punto)
            if forma is not None:
                if self._sel is not None:
                    self._deseleccionar()
                self._forma_seleccionada = forma
                self._arrastre_forma = {"modo": "mover", "x": punto.x(), "y": punto.y()}
                self.viewport().update()
                return
            if self._forma_seleccionada is not None:
                self._forma_seleccionada = None
                self.viewport().update()

            # ¿Clic sobre una imagen? La selecciona; si después se mueve
            # el mouse, se arrastra.
            golpe = self._imagen_en(punto)
            if golpe is not None:
                self._seleccionar(golpe)
                self._presion = {
                    "punto": QPointF(punto),
                    "rect": self._rect_seleccion(),
                    "antes": self.imagenes_libres.a_lista(),
                }
                return
            if self._sel is not None:
                self._deseleccionar()
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento) -> None:
        punto = evento.position()
        if self._trazo_en_curso is not None:
            self._trazo_en_curso.puntos.append(self._a_coords_documento(punto))
            self.viewport().update()
            return
        if self._redimension is not None:
            libre = bool(evento.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._actualizar_redimension(punto, libre)
            return
        if self._presion is not None and evento.buttons() & Qt.MouseButton.LeftButton:
            if self._arrastre_img is None:
                delta = punto - self._presion["punto"]
                if abs(delta.x()) + abs(delta.y()) < UMBRAL_ARRASTRE \
                        or self._presion["rect"] is None:
                    return
                self._arrastre_img = {}
                self.barra_imagen.hide()
                self.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
            self._actualizar_arrastre(punto)
            return
        if self._arrastrando_sangria:
            x_doc = punto.x() + self.horizontalScrollBar().value()
            self.hoja.fijar_sangria(x_doc - MARGEN_DOCUMENTO)
            self.viewport().update()
            return
        if self._arrastre_forma is not None and self._forma_seleccionada is not None:
            datos = self._arrastre_forma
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
            cursor_mouse = Qt.CursorShape.IBeamCursor
            manija_forma = self._manija_forma_bajo(punto)
            manija = self._manija_bajo(punto)
            if self._sobre_linea_margen(punto):
                cursor_mouse = Qt.CursorShape.SizeHorCursor
            elif manija_forma is not None:
                cursor_mouse = CURSORES_MANIJA.get(
                    manija_forma, Qt.CursorShape.CrossCursor
                )
            elif manija is not None:
                cursor_mouse = CURSORES_MANIJA[manija]
            elif self._forma_bajo(punto) is not None:
                cursor_mouse = Qt.CursorShape.SizeAllCursor
            elif self._imagen_en(punto) is not None:
                cursor_mouse = Qt.CursorShape.SizeAllCursor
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
        if self._presion is not None:
            if self._arrastre_img is not None:
                self._terminar_arrastre()
            self._presion = None
            self._arrastre_img = None
            self._timer_barra.start()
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
        punto = evento.position()
        forma = self._forma_bajo(punto)
        if forma is not None and forma.tipo == "texto":
            self.forma_texto_doble_clic.emit(forma)
            return
        golpe = self._imagen_en(punto)
        if golpe is not None:
            self._presion = None
            self._seleccionar(golpe)
            if golpe["tipo"] == "texto":
                formato = self._formato_imagen_en(golpe["pos"])
                self.imagen_doble_clic.emit(golpe["pos"] + 1, formato)
            else:
                self.pedir_tamano_imagen.emit()
            return
        super().mouseDoubleClickEvent(evento)

    # ------------------------------------------------------------------
    # Portapapeles y arrastre de archivos
    # ------------------------------------------------------------------

    def canInsertFromMimeData(self, source) -> bool:
        return source.hasImage() or source.hasUrls() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:
        """Pegar / soltar. Lo que no entra en la hoja sigue en la siguiente
        (y en las que hagan falta); todo es un solo paso de deshacer."""
        if source.hasImage():
            self.insertar_imagen(QImage(source.imageData()))
            return
        urls_imagen = [
            u for u in source.urls()
            if u.isLocalFile() and u.toLocalFile().lower().endswith(EXTENSIONES_IMAGEN)
        ] if source.hasUrls() else []
        if urls_imagen:
            for url in urls_imagen:
                imagen = QImage(url.toLocalFile())
                if not imagen.isNull():
                    self.insertar_imagen(imagen)
            return
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        try:
            super().insertFromMimeData(source)
            self._adoptar_recursos()
            self.pasar_px_a_pt()
        finally:
            cursor.endEditBlock()
        self._corrida = None
        self._reflujar_al_terminar(seguir_caret=True)
