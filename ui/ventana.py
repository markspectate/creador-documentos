"""Ventana principal: menú, barra de herramientas y el cuaderno de hojas.

El documento es una lista de hojas independientes (EditorTexto), apiladas
en una grilla de 1 columna (o 2 con el botón ◫, estilo cuaderno abierto)
dentro de un QScrollArea. Scrollear hasta el final agrega hojas nuevas; al
llenarse una hoja (escribiendo, pegando o insertando), lo que no entra
sigue en la siguiente, en cascada; Ctrl+Z lo deshace en todas a la vez.

La barra tiene solo lo pedido: estilo de párrafo (título/subtítulos),
fuente, tamaño, negrita/cursiva/subrayado, alineación, listas, sangría,
imagen, fórmula, resaltador y lápiz; todo opera sobre la hoja con foco.
Cada herramienta vive en su módulo; acá solo se cablean.
"""

import os
import shutil

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import (
    QAction, QActionGroup, QIcon, QImage, QKeySequence, QShortcut,
    QTextCharFormat, QTextCursor, QTextDocument, QTextImageFormat,
    QTextListFormat,
)
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QScrollArea, QStackedWidget,
    QToolBar, QToolButton, QMenu, QVBoxLayout, QWidget,
)

from core import documento, fuentes, pdf_importar, preferencias
from core.editor import EditorTexto, PX_POR_MM
from exportadores import EXPORTADORES
from exportadores import formulator as puente_formulator
from formulas import latex as motor_latex
from herramientas import formas as motor_formas
from herramientas import hoja as motor_hoja
from herramientas import resaltador
from herramientas.lapiz import (
    COLORES_LAPIZ, COLORES_RESALTADOR, GROSOR_LAPIZ, GROSOR_RESALTADOR,
)
from herramientas.lupa import FACTOR_POR_DEFECTO, FACTORES, Lupa
from ui.dialogos import DialogoCodigo, DialogoFormula, DialogoImagen
from ui.paleta import PaletaFlotante

ESTILO_BARRA = """
QToolBar { font-size: 16px; spacing: 5px; padding: 3px; }
QToolButton { font-size: 17px; padding: 5px 9px; }
QComboBox { font-size: 15px; padding: 4px 8px; }
"""

# nombre -> (nivel de título, tamaño en pt, negrita)
ESTILOS_PARRAFO = {
    "Normal": (0, fuentes.TAMANO_POR_DEFECTO, False),
    "Título": (1, 22, True),
    "Subtítulo": (2, 16, True),
    "Subtítulo 2": (3, 13, True),
}


class VentanaPrincipal(QMainWindow):

    def __init__(self):
        super().__init__()
        self.ruta_actual: str | None = None
        self.preferencias = preferencias.cargar()

        # Estado compartido por todas las hojas
        self.paginas: list[EditorTexto] = []
        self.modelo_hoja = motor_hoja.ModeloHoja(PX_POR_MM)
        self.color_lapiz = COLORES_LAPIZ["Negro"]
        self.grosor_lapiz = GROSOR_LAPIZ
        self.color_forma = motor_formas.COLORES_FORMA["Negro"]
        self.columnas = 1
        # setHtml dispara contentsChanged: sin este guardia, la carga de
        # un archivo intercalaría hojas en blanco entre las guardadas.
        self._cargando = False
        # Desborde en curso entre hojas (para deshacerlo de una vez):
        # {"pasos": {hoja: pasos de deshacer}, "creadas": [...], "origen",
        #  "listo"}, o None. _profundidad_flujo > 0 durante la cascada.
        self._flujo: dict | None = None
        self._profundidad_flujo = 0

        # Cuaderno: grilla de hojas dentro de un área con scroll
        self.contenedor = QWidget()
        self.contenedor.setStyleSheet("background: #888;")
        self.grilla = QGridLayout(self.contenedor)
        self.grilla.setContentsMargins(0, 12, 0, 24)
        self.grilla.setSpacing(18)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QScrollArea.Shape.NoFrame)
        self.area.setWidget(self.contenedor)
        self.area.verticalScrollBar().valueChanged.connect(
            self._quiza_agregar_pagina
        )

        # Vista general: miniaturas de todas las hojas (se arma al abrirla).
        self.vista_general = QScrollArea()
        self.vista_general.setWidgetResizable(True)
        self.vista_general.setFrameShape(QScrollArea.Shape.NoFrame)
        QShortcut(QKeySequence("Escape"), self.vista_general,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
                  activated=lambda: self.accion_vista_general.setChecked(False))

        self.pila_central = QStackedWidget()
        self.pila_central.addWidget(self.area)
        self.pila_central.addWidget(self.vista_general)

        # Barra de búsqueda (Ctrl+F), oculta hasta que se pide.
        self._crear_barra_busqueda()
        central = QWidget()
        columna_central = QVBoxLayout(central)
        columna_central.setContentsMargins(0, 0, 0, 0)
        columna_central.setSpacing(0)
        columna_central.addWidget(self.barra_busqueda)
        columna_central.addWidget(self.pila_central)
        self.setCentralWidget(central)

        # Lupa de aumento: el eventFilter de las hojas la mueve. Se crea
        # antes que la barra porque el menú del 🔍 lee su factor.
        self.lupa = Lupa(self)
        factor_guardado = self.preferencias.get("lupa_factor", FACTOR_POR_DEFECTO)
        if factor_guardado in FACTORES:
            self.lupa.factor = factor_guardado

        self._crear_menu()
        self._crear_barra()

        # Paleta flotante: se crea después de la barra porque espeja
        # algunas de sus acciones (negrita, lápiz, etc.).
        self.paleta = PaletaFlotante(self)
        self.accion_paleta.setChecked(not self.paleta.isHidden())
        self.accion_paleta.toggled.connect(self.paleta.alternar)

        self._editor_con_foco: EditorTexto | None = None
        self._asegurar_paginas()
        self._reordenar_grilla()

        # Copia de recuperación cada 2 minutos si hay cambios sin guardar.
        self._temporizador_respaldo = QTimer(self)
        self._temporizador_respaldo.timeout.connect(self._guardar_respaldo)
        self._temporizador_respaldo.start(120_000)

        self.resize(900, 950)
        self._actualizar_titulo()
        self.statusBar().showMessage("Listo", 3000)

    # ==================================================================
    # Búsqueda (Ctrl+F)
    # ==================================================================

    def _crear_barra_busqueda(self) -> None:
        self.barra_busqueda = QWidget()
        self.barra_busqueda.setStyleSheet(
            "background: #e8e8e8; border-bottom: 1px solid #c0c0c0;"
        )
        fila = QHBoxLayout(self.barra_busqueda)
        fila.setContentsMargins(8, 4, 8, 4)
        fila.setSpacing(6)

        self.campo_busqueda = QLineEdit()
        self.campo_busqueda.setPlaceholderText("Buscar en el cuaderno…")
        self.campo_busqueda.setFixedWidth(280)
        self.campo_busqueda.textChanged.connect(self._busqueda_cambio)
        self.campo_busqueda.returnPressed.connect(lambda: self._buscar(True))
        self.campo_busqueda.installEventFilter(self)  # Esc la cierra

        self.etiqueta_busqueda = QLabel("")
        self.etiqueta_busqueda.setStyleSheet("color: #666; border: none;")

        def boton(texto, ayuda, funcion):
            b = QToolButton()
            b.setText(texto)
            b.setToolTip(ayuda)
            b.setStyleSheet("border: none; padding: 2px 6px;")
            b.clicked.connect(funcion)
            fila.addWidget(b)
            return b

        fila.addWidget(self.campo_busqueda)
        boton("▲", "Anterior (Shift+Enter)", lambda: self._buscar(False))
        boton("▼", "Siguiente (Enter)", lambda: self._buscar(True))
        fila.addWidget(self.etiqueta_busqueda)
        fila.addStretch()
        boton("✕", "Cerrar (Esc)", self._ocultar_busqueda)
        self.barra_busqueda.hide()

    def _mostrar_busqueda(self) -> None:
        self.barra_busqueda.show()
        self.campo_busqueda.setFocus()
        self.campo_busqueda.selectAll()

    def _ocultar_busqueda(self) -> None:
        self.barra_busqueda.hide()
        self._editor_activo().setFocus()

    def _busqueda_cambio(self) -> None:
        """Con cada letra: actualiza el total y salta a la primera
        coincidencia desde la hoja activa."""
        texto = self.campo_busqueda.text()
        if not texto:
            self.etiqueta_busqueda.setText("")
            return
        total = sum(self._contar_en(p, texto) for p in self.paginas)
        self.etiqueta_busqueda.setText(
            f"{total} coincidencia{'s' if total != 1 else ''}"
        )
        if total:
            self._buscar(True, desde_el_principio=True)

    @staticmethod
    def _contar_en(pagina, texto: str) -> int:
        documento_qt = pagina.document()
        total = 0
        cursor = documento_qt.find(texto, 0)
        while not cursor.isNull():
            total += 1
            cursor = documento_qt.find(texto, cursor)
        return total

    def _buscar(self, hacia_adelante: bool,
                desde_el_principio: bool = False) -> None:
        """Busca en todas las hojas, empezando por la activa, con vuelta
        al principio al llegar al final."""
        texto = self.campo_busqueda.text()
        if not texto:
            return
        bandera = (QTextDocument.FindFlag(0) if hacia_adelante
                   else QTextDocument.FindFlag.FindBackward)
        activa = self.paginas.index(self._editor_activo())
        paso = 1 if hacia_adelante else -1

        for offset in range(len(self.paginas) + 1):
            indice = (activa + paso * offset) % len(self.paginas)
            pagina = self.paginas[indice]
            documento_qt = pagina.document()
            if offset == 0 and not desde_el_principio:
                seleccion = pagina.textCursor()
                desde = (seleccion.selectionEnd() if hacia_adelante
                         else seleccion.selectionStart())
            elif desde_el_principio and offset == 0:
                desde = 0 if hacia_adelante else documento_qt.characterCount() - 1
            else:
                desde = 0 if hacia_adelante else documento_qt.characterCount() - 1
            encontrado = documento_qt.find(texto, desde, bandera)
            if encontrado.isNull():
                continue
            pagina.setTextCursor(encontrado)
            self._editor_con_foco = pagina
            # Lleva el scroll hasta la coincidencia.
            rect = pagina.cursorRect(encontrado)
            punto = pagina.viewport().mapTo(self.contenedor, rect.center())
            self.area.ensureVisible(punto.x(), punto.y(), 80, 160)
            return
        self.statusBar().showMessage("Sin coincidencias", 3000)

    # ==================================================================
    # Respaldo y recuperación
    # ==================================================================

    def _guardar_respaldo(self) -> None:
        """Escribe la copia de recuperación. Nunca molesta: si falla,
        falla en silencio (es solo una red de seguridad)."""
        if not self._modificado():
            return
        try:
            os.makedirs(os.path.dirname(documento.RUTA_RECUPERACION),
                        exist_ok=True)
            documento.guardar(documento.RUTA_RECUPERACION,
                              self.paginas, self.modelo_hoja)
        except Exception:
            pass

    def ofrecer_recuperacion(self) -> None:
        """Si quedó una copia de recuperación (la sesión anterior terminó
        mal), ofrece abrirla. La llama main.py al arrancar."""
        if not os.path.exists(documento.RUTA_RECUPERACION):
            return
        respuesta = QMessageBox.question(
            self, "Recuperar trabajo",
            "Quedó una copia de respaldo de la sesión anterior (parece que "
            "no se cerró bien). ¿Recuperarla?",
        )
        if respuesta == QMessageBox.StandardButton.Yes:
            self.abrir_archivo(documento.RUTA_RECUPERACION)
            self.ruta_actual = None  # que el usuario elija dónde guardarla
            self.paginas[0].document().setModified(True)
            self._actualizar_titulo()
        else:
            documento.borrar_recuperacion()

    # ==================================================================
    # Hojas del cuaderno
    # ==================================================================

    def _agregar_pagina(self) -> EditorTexto:
        pagina = EditorTexto()
        pagina.hoja = self.modelo_hoja
        pagina.trazos.color = self.color_lapiz
        pagina.trazos.grosor = self.grosor_lapiz
        pagina.aplicar_hoja()
        pagina.usar_pagina_negra(self.accion_fondo.isChecked())
        pagina.activar_lapiz(self.boton_lapiz.isChecked())
        pagina.installEventFilter(self)
        # Los movimientos del mouse llegan al viewport, no al QTextEdit:
        # la lupa los sigue desde ahí.
        pagina.viewport().installEventFilter(self)

        pagina.imagen_doble_clic.connect(self._imagen_doble_clic)
        pagina.pedir_tamano_imagen.connect(self._tamano_imagen)
        pagina.forma_texto_doble_clic.connect(self._editar_forma_texto)
        pagina.cursorPositionChanged.connect(self._sincronizar_barra)
        pagina.flujo_activo = True
        pagina.desborde.connect(self._recibir_desborde)
        pagina.deshacer_grupo = self._deshacer_grupo
        pagina.sangria_cambiada.connect(self._aplicar_hoja)
        pagina.gestionar_hoja.connect(self._gestionar_hoja)
        pagina.document().modificationChanged.connect(
            lambda _: self._actualizar_titulo()
        )
        pagina.document().contentsChanged.connect(self._asegurar_paginas)
        pagina.document().contentsChanged.connect(
            lambda: None if self._cargando else pagina.programar_revision()
        )

        self.paginas.append(pagina)
        # Hojas que agrega un desborde en curso (también las del final que
        # suma _asegurar_paginas): si se deshace, se quitan.
        if self._flujo is not None and not self._flujo["listo"]:
            self._flujo["creadas"].append(pagina)
        fila, columna = divmod(len(self.paginas) - 1, self.columnas)
        self.grilla.addWidget(pagina, fila, columna + 1)
        return pagina

    def _vaciar_paginas(self) -> None:
        self.lupa.soltar()  # que no siga apuntando a una hoja destruida
        for pagina in self.paginas:
            self.grilla.removeWidget(pagina)
            pagina.deleteLater()
        self.paginas = []
        self._editor_con_foco = None

    def _reordenar_grilla(self) -> None:
        """Reacomoda las hojas en 1 o 2 columnas, centradas, y renumera."""
        while self.grilla.count():
            self.grilla.takeAt(0)
        for indice, pagina in enumerate(self.paginas):
            fila, columna = divmod(indice, self.columnas)
            self.grilla.addWidget(pagina, fila, columna + 1)
            pagina.numero = indice + 1
            pagina.viewport().update()
            pagina.show()
        for columna in range(4):
            self.grilla.setColumnStretch(columna, 0)
        self.grilla.setColumnStretch(0, 1)
        self.grilla.setColumnStretch(self.columnas + 1, 1)

    def _asegurar_paginas(self) -> None:
        """Garantiza el mínimo de hojas, una vacía al final para seguir
        escribiendo y, con dos columnas, cantidad par (hojas enfrentadas)."""
        if self._cargando:
            return
        cambio = False
        while len(self.paginas) < self.columnas:
            self._agregar_pagina()
            cambio = True
        if not documento.pagina_vacia(self.paginas[-1]):
            self._agregar_pagina()
            cambio = True
        if self.columnas == 2 and len(self.paginas) % 2:
            self._agregar_pagina()
            cambio = True
        if cambio:
            self._reordenar_grilla()

    def _quiza_agregar_pagina(self, valor: int) -> None:
        """Scrollear hasta el fondo genera hojas nuevas (cuaderno infinito)."""
        barra = self.area.verticalScrollBar()
        if barra.maximum() == 0 or valor < barra.maximum():
            return
        for _ in range(self.columnas):
            self._agregar_pagina()
        self._reordenar_grilla()

    # ------------------------------------------------------------------
    # Desborde: lo que no entra en una hoja sigue en la siguiente
    # ------------------------------------------------------------------

    def _pagina_para_desborde(self, indice: int) -> tuple[EditorTexto, bool]:
        """Hoja que recibe lo que desborda de la hoja `indice`: la
        siguiente, salvo que tenga dibujos, formas, imágenes libres o una
        página de PDF de fondo (quedarían desacomodados si su texto baja);
        en ese caso, o si no
        hay siguiente, se intercala una hoja nueva. Devuelve (hoja, creada)."""
        if indice + 1 < len(self.paginas):
            siguiente = self.paginas[indice + 1]
            if not (siguiente.trazos.hay_trazos() or siguiente.formas.hay_formas()
                    or siguiente.imagenes_libres.hay()
                    or siguiente.fondo_pdf is not None):
                return siguiente, False
        self._cargando = True
        try:
            nueva = self._agregar_pagina()
            self.paginas.insert(indice + 1, self.paginas.pop())
        finally:
            self._cargando = False
        self._reordenar_grilla()
        return nueva, True

    def _recibir_desborde(self, paquete, desplazamiento: int) -> None:
        """Una hoja cortó lo que no le entra: va al principio de la
        siguiente (que puede desbordar a su vez, en cascada). Si el cursor
        estaba en lo cortado, sigue escribiendo allá."""
        origen = self.sender()
        if origen not in self.paginas:
            return
        nueva = self._profundidad_flujo == 0
        if nueva:
            self._flujo = {"pasos": {}, "creadas": [], "origen": origen,
                           "listo": False}
        flujo = self._flujo
        flujo["pasos"][origen] = None
        destino, _creada = self._pagina_para_desborde(self.paginas.index(origen))
        flujo["pasos"][destino] = None
        if desplazamiento >= 0:
            destino.setFocus()
            self._editor_con_foco = destino
        self._profundidad_flujo += 1
        try:
            destino.recibir_al_principio(paquete, desplazamiento)
        finally:
            self._profundidad_flujo -= 1
        if nueva:
            # Al terminar la operación (bloques de edición cerrados) se
            # anota cuántos pasos de deshacer tiene cada hoja tocada.
            QTimer.singleShot(0, lambda f=flujo: self._cerrar_flujo(f))

    def _cerrar_flujo(self, flujo: dict) -> None:
        for pagina in list(flujo["pasos"]):
            if pagina in self.paginas:
                flujo["pasos"][pagina] = pagina.document().availableUndoSteps()
        flujo["listo"] = True
        # Lleva la vista hasta donde quedó el cursor.
        pagina = self._editor_con_foco
        if pagina in self.paginas:
            self.contenedor.layout().activate()
            rect = pagina.cursorRect()
            punto = pagina.viewport().mapTo(self.contenedor, rect.center())
            self.area.ensureVisible(punto.x(), punto.y(), 80, 160)

    def _deshacer_grupo(self, pagina: EditorTexto) -> bool:
        """Ctrl+Z justo después de un desborde: se deshace en todas las
        hojas que tocó (y se quitan las hojas que creó, ya vacías). False
        si el último paso de `pagina` no es ese desborde."""
        flujo = self._flujo
        if flujo is None or not flujo["listo"] or pagina not in flujo["pasos"]:
            return False
        vivas = {p: n for p, n in flujo["pasos"].items() if p in self.paginas}
        if any(p.document().availableUndoSteps() != n for p, n in vivas.items()):
            self._flujo = None  # después hubo otras ediciones
            return False
        self._flujo = None
        for p in vivas:
            p.deshacer_local()
        self._cargando = True
        try:
            for p in flujo["creadas"]:
                if p in self.paginas and documento.pagina_vacia(p):
                    self.grilla.removeWidget(p)
                    self.paginas.remove(p)
                    p.deleteLater()
        finally:
            self._cargando = False
        self._asegurar_paginas()
        self._reordenar_grilla()
        origen = flujo["origen"]
        if origen in self.paginas:
            origen.setFocus()
            self._editor_con_foco = origen
        return True

    def _gestionar_hoja(self, accion: str) -> None:
        """Clic derecho en una hoja: insertar antes/después, duplicar o
        eliminar. La hoja que emitió la señal es la afectada."""
        pagina = self.sender()
        indice = self.paginas.index(pagina)

        if accion == "eliminar" and not documento.pagina_vacia(pagina):
            respuesta = QMessageBox.question(
                self, "Eliminar hoja",
                f"La hoja {indice + 1} tiene contenido. ¿Eliminarla igual?",
            )
            if respuesta != QMessageBox.StandardButton.Yes:
                return

        # Sin auto-agregado de hojas mientras se reacomoda la lista.
        self._cargando = True
        try:
            if accion in ("antes", "despues"):
                self._agregar_pagina()  # queda al final; se muda a su lugar
                destino = indice + (1 if accion == "despues" else 0)
                self.paginas.insert(destino, self.paginas.pop())
            elif accion == "duplicar":
                nueva = self._agregar_pagina()
                self._copiar_hoja(pagina, nueva)
                self.paginas.insert(indice + 1, self.paginas.pop())
            elif accion == "eliminar":
                self.lupa.soltar()
                self.grilla.removeWidget(pagina)
                self.paginas.remove(pagina)
                if self._editor_con_foco is pagina:
                    self._editor_con_foco = None
                pagina.deleteLater()
        finally:
            self._cargando = False

        self._asegurar_paginas()
        self._reordenar_grilla()
        self.paginas[0].document().setModified(True)
        self._actualizar_titulo()

    def _copiar_hoja(self, origen: EditorTexto, destino: EditorTexto) -> None:
        destino.conversion_inline = False
        try:
            for nombre, datos in origen.recursos.items():
                destino.registrar_recurso(nombre, datos)
            destino.setHtml(origen.toHtml())
            destino.trazos.cargar_lista(origen.trazos.a_lista())
            destino.formas.cargar_lista(origen.formas.a_lista())
            destino.fijar_fondo(origen.fondo_pdf)
            destino.imagenes_libres.cargar_lista(origen.imagenes_libres.a_lista())
        finally:
            destino.conversion_inline = True

    def eventFilter(self, objeto, evento):
        if evento.type() == QEvent.Type.FocusIn and objeto in self.paginas:
            self._editor_con_foco = objeto
        if (objeto is self.campo_busqueda
                and evento.type() == QEvent.Type.KeyPress
                and evento.key() == Qt.Key.Key_Escape):
            self._ocultar_busqueda()
            return True
        # La lupa sigue al mouse sobre cualquier hoja (y se esconde al
        # salir de ella). Los eventos no se consumen: la hoja los recibe
        # igual, así se puede dibujar con la lupa activa.
        if (evento.type() == QEvent.Type.MouseMove
                and self.boton_lupa.isChecked()
                and objeto.parent() in self.paginas):
            self.lupa.seguir(
                objeto.parent(), evento.position().toPoint(),
                self.mapFromGlobal(evento.globalPosition().toPoint()),
            )
        elif (evento.type() == QEvent.Type.Leave
                and not self.lupa.isHidden()
                and objeto.parent() in self.paginas):
            self.lupa.soltar()
        return super().eventFilter(objeto, evento)

    def _editor_activo(self) -> EditorTexto:
        """Hoja a la que van el formato y las inserciones: la que tiene
        (o tuvo por última vez) el foco."""
        if self._editor_con_foco in self.paginas:
            return self._editor_con_foco
        return self.paginas[0]

    def _alternar_dos_paginas(self, activo: bool) -> None:
        self.columnas = 2 if activo else 1
        self._asegurar_paginas()
        self._reordenar_grilla()
        if activo:
            necesario = self.paginas[0].width() * 2 + 120
            if self.width() < necesario:
                self.resize(necesario, self.height())

    def _alternar_vista_general(self, activa: bool) -> None:
        """Miniaturas de todas las hojas; clic en una para ir a esa hoja."""
        if not activa:
            self.pila_central.setCurrentIndex(0)
            return
        contenido = QWidget()
        contenido.setStyleSheet("background: #888;")
        grilla = QGridLayout(contenido)
        grilla.setContentsMargins(20, 20, 20, 20)
        grilla.setSpacing(14)
        por_fila = 4
        for indice, pagina in enumerate(self.paginas):
            miniatura = pagina.grab().scaled(
                180, 270, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            boton = QToolButton()
            boton.setIcon(QIcon(miniatura))
            boton.setIconSize(miniatura.size())
            boton.setToolTip(f"Hoja {indice + 1}")
            boton.setStyleSheet("border: 1px solid #555; padding: 0;")
            boton.clicked.connect(lambda _=False, i=indice: self._ir_a_hoja(i))
            fila, columna = divmod(indice, por_fila)
            grilla.addWidget(boton, fila, columna + 1)
        grilla.setColumnStretch(0, 1)
        grilla.setColumnStretch(por_fila + 1, 1)
        self.vista_general.setWidget(contenido)
        self.pila_central.setCurrentIndex(1)

    def _ir_a_hoja(self, indice: int) -> None:
        self.accion_vista_general.setChecked(False)
        pagina = self.paginas[min(indice, len(self.paginas) - 1)]
        self.area.ensureWidgetVisible(pagina, 50, 50)
        pagina.setFocus()
        self._editor_con_foco = pagina

    def _modificado(self) -> bool:
        return any(p.document().isModified() for p in self.paginas)

    def _marcar_guardado(self) -> None:
        for pagina in self.paginas:
            pagina.document().setModified(False)
        self._actualizar_titulo()

    # ==================================================================
    # Menú
    # ==================================================================

    def _crear_menu(self) -> None:
        menu_archivo = self.menuBar().addMenu("&Archivo")

        def accion(texto, atajo, funcion):
            a = QAction(texto, self)
            if atajo:
                a.setShortcut(QKeySequence(atajo))
            a.triggered.connect(funcion)
            menu_archivo.addAction(a)
            return a

        accion("&Nuevo", "Ctrl+N", self.nuevo)
        accion("&Abrir…", "Ctrl+O", self.abrir)
        accion("Abrir &PDF para anotar…", "Ctrl+Shift+O",
               lambda: self.abrir_pdf())
        accion("&Guardar", "Ctrl+S", self.guardar)
        accion("Guardar &como…", "Ctrl+Shift+S", self.guardar_como)
        menu_archivo.addSeparator()
        for exportador in EXPORTADORES:
            a = QAction(f"Exportar a {exportador.nombre}…", self)
            a.triggered.connect(
                lambda _=False, e=exportador: self.exportar(e)
            )
            menu_archivo.addAction(a)
        a_formulator = QAction("Exportar y agregar a &Formulator…", self)
        a_formulator.triggered.connect(self._exportar_a_formulator)
        menu_archivo.addAction(a_formulator)
        menu_archivo.addSeparator()
        accion("&Salir", "Ctrl+Q", self.close)

        menu_edicion = self.menuBar().addMenu("&Edición")
        deshacer = QAction("Deshacer", self, shortcut=QKeySequence.StandardKey.Undo)
        deshacer.triggered.connect(lambda: self._editor_activo().deshacer())
        rehacer = QAction("Rehacer", self, shortcut=QKeySequence.StandardKey.Redo)
        rehacer.triggered.connect(lambda: self._editor_activo().rehacer())
        menu_edicion.addAction(deshacer)
        menu_edicion.addAction(rehacer)
        menu_edicion.addSeparator()
        buscar = QAction("&Buscar…", self, shortcut=QKeySequence("Ctrl+F"))
        buscar.triggered.connect(self._mostrar_busqueda)
        menu_edicion.addAction(buscar)

    # ==================================================================
    # Barra de herramientas
    # ==================================================================

    def _crear_barra(self) -> None:
        barra = QToolBar("Formato")
        barra.setMovable(False)
        barra.setStyleSheet(ESTILO_BARRA)
        self.addToolBar(barra)

        # clave -> (etiqueta del menú ⚙, acciones de la barra que agrupa).
        # Cada grupo se puede ocultar desde el ⚙ para despejar la barra.
        self.secciones_barra: dict[str, tuple[str, list[QAction]]] = {}

        # --- Estilo de párrafo -----------------------------------------
        self.combo_estilo = QComboBox()
        self.combo_estilo.addItems(ESTILOS_PARRAFO.keys())
        self.combo_estilo.activated.connect(
            lambda i: self._aplicar_estilo(self.combo_estilo.itemText(i))
        )
        accion_estilo = barra.addWidget(self.combo_estilo)
        self.secciones_barra["estilo"] = ("Estilo de párrafo", [accion_estilo])

        # --- Fuente y tamaño -------------------------------------------
        self.combo_fuente = QComboBox()
        self.combo_fuente.addItems(fuentes.FUENTES)
        self.combo_fuente.activated.connect(
            lambda i: self._formato_caracter(
                fontFamilies=[self.combo_fuente.itemText(i)]
            )
        )
        accion_fuente = barra.addWidget(self.combo_fuente)

        self.combo_tamano = QComboBox()
        self.combo_tamano.setEditable(True)
        self.combo_tamano.addItems([str(t) for t in fuentes.TAMANOS])
        self.combo_tamano.setFixedWidth(72)
        self.combo_tamano.setCurrentText(str(fuentes.TAMANO_POR_DEFECTO))
        self.combo_tamano.activated.connect(self._tamano_elegido)
        self.combo_tamano.lineEdit().returnPressed.connect(
            lambda: self._tamano_elegido(-1)
        )
        accion_tamano = barra.addWidget(self.combo_tamano)
        self.secciones_barra["fuente"] = ("Fuente y tamaño", [
            accion_fuente, accion_tamano, barra.addSeparator(),
        ])

        # --- Negrita / cursiva / subrayado -----------------------------
        self.accion_negrita = self._accion_alternable(
            barra, "N", "Negrita (Ctrl+B)", "Ctrl+B", self._alternar_negrita
        )
        self.accion_cursiva = self._accion_alternable(
            barra, "C", "Cursiva (Ctrl+I)", "Ctrl+I", self._alternar_cursiva
        )
        self.accion_subrayado = self._accion_alternable(
            barra, "S", "Subrayado (Ctrl+U)", "Ctrl+U", self._alternar_subrayado
        )
        self.secciones_barra["formato"] = ("Negrita, cursiva y subrayado", [
            self.accion_negrita, self.accion_cursiva, self.accion_subrayado,
            barra.addSeparator(),
        ])

        # --- Alineación -------------------------------------------------
        grupo = QActionGroup(self)
        self.acciones_alineacion = {}
        for simbolo, ayuda, alineacion in (
            ("⯇", "Alinear a la izquierda", Qt.AlignmentFlag.AlignLeft),
            ("☰", "Centrar", Qt.AlignmentFlag.AlignHCenter),
            ("⯈", "Alinear a la derecha", Qt.AlignmentFlag.AlignRight),
            ("≡", "Justificar", Qt.AlignmentFlag.AlignJustify),
        ):
            a = QAction(simbolo, self, checkable=True, toolTip=ayuda)
            a.triggered.connect(
                lambda _, al=alineacion: self._editor_activo().setAlignment(al)
            )
            grupo.addAction(a)
            barra.addAction(a)
            self.acciones_alineacion[alineacion] = a
        self.secciones_barra["alineacion"] = ("Alineación", [
            *self.acciones_alineacion.values(), barra.addSeparator(),
        ])

        # --- Listas y sangría --------------------------------------------
        a_vinetas = QAction("•≡", self, toolTip="Lista con viñetas")
        a_vinetas.triggered.connect(
            lambda: self._alternar_lista(QTextListFormat.Style.ListDisc)
        )
        a_numerada = QAction("1≡", self, toolTip="Lista numerada")
        a_numerada.triggered.connect(
            lambda: self._alternar_lista(QTextListFormat.Style.ListDecimal)
        )
        a_sangria_mas = QAction("⇥", self, toolTip="Aumentar sangría")
        a_sangria_mas.triggered.connect(lambda: self._cambiar_sangria(+1))
        a_sangria_menos = QAction("⇤", self, toolTip="Disminuir sangría")
        a_sangria_menos.triggered.connect(lambda: self._cambiar_sangria(-1))
        barra.addActions([a_vinetas, a_numerada, a_sangria_menos, a_sangria_mas])
        self.secciones_barra["listas"] = ("Listas y sangría", [
            a_vinetas, a_numerada, a_sangria_menos, a_sangria_mas,
            barra.addSeparator(),
        ])

        # --- Imagen y fórmula --------------------------------------------
        a_imagen = QAction("🖼", self, toolTip="Insertar imagen (también podés pegar con Ctrl+V)")
        a_imagen.triggered.connect(self._insertar_imagen)
        a_formula = QAction("∑", self, toolTip=(
            "Insertar fórmula LaTeX — atajo: escribí {{fórmula}} directamente "
            "en el texto y se convierte al cerrar las llaves"
        ))
        a_formula.triggered.connect(lambda: self._insertar_formula())
        a_codigo = QAction("</>", self, toolTip=(
            "Insertar bloque de código con colores (SQL, Python, C++ o "
            "JavaScript) — atajo: escribí ```python, el código y ``` para "
            "cerrar, directo en la hoja"
        ))
        a_codigo.triggered.connect(self._insertar_codigo)
        barra.addActions([a_imagen, a_formula, a_codigo])
        self.secciones_barra["insertar"] = ("Imagen, fórmula y código", [
            a_imagen, a_formula, a_codigo, barra.addSeparator(),
        ])

        # --- Formas ---------------------------------------------------------
        boton_formas = QToolButton()
        boton_formas.setText("△")
        boton_formas.setToolTip(
            "Insertar forma flotante (se arrastra a cualquier parte de la "
            "hoja; Supr la borra)"
        )
        boton_formas.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_formas = QMenu(boton_formas)
        for etiqueta in motor_formas.CATALOGO:
            a = menu_formas.addAction(etiqueta)
            a.triggered.connect(lambda _, e=etiqueta: self._insertar_forma(e))
        menu_formas.addSeparator()
        grupo_color_forma = QActionGroup(self)
        for nombre, color in motor_formas.COLORES_FORMA.items():
            a = menu_formas.addAction(nombre)
            a.setCheckable(True)
            a.setChecked(nombre == "Negro")
            a.triggered.connect(
                lambda _, c=color: setattr(self, "color_forma", c)
            )
            grupo_color_forma.addAction(a)
        boton_formas.setMenu(menu_formas)
        accion_formas = barra.addWidget(boton_formas)
        self.secciones_barra["formas"] = ("Formas", [
            accion_formas, barra.addSeparator(),
        ])

        # --- Resaltador ----------------------------------------------------
        boton_resaltador = QToolButton()
        boton_resaltador.setText("🖍")
        boton_resaltador.setToolTip("Resaltar la selección")
        boton_resaltador.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        menu_resaltador = QMenu(boton_resaltador)
        for nombre, color in resaltador.COLORES_RESALTADO.items():
            a = menu_resaltador.addAction(nombre)
            a.triggered.connect(
                lambda _, c=color: resaltador.aplicar_resaltado(self._editor_activo(), c)
            )
        a_quitar = menu_resaltador.addAction("Quitar resaltado")
        a_quitar.triggered.connect(
            lambda: resaltador.aplicar_resaltado(self._editor_activo(), None)
        )
        boton_resaltador.setMenu(menu_resaltador)
        boton_resaltador.clicked.connect(
            lambda: resaltador.aplicar_resaltado(
                self._editor_activo(), resaltador.COLORES_RESALTADO["Amarillo"]
            )
        )
        accion_resaltador = barra.addWidget(boton_resaltador)
        self.secciones_barra["resaltador"] = ("Resaltador", [accion_resaltador])

        # --- Lápiz ----------------------------------------------------------
        self.boton_lapiz = QToolButton()
        self.boton_lapiz.setText("✏")
        self.boton_lapiz.setToolTip(
            "Lápiz: dibujar a mano alzada sobre la hoja. En el menú están "
            "los colores y el modo resaltador (trazo grueso translúcido, "
            "ideal para marcar un PDF importado)."
        )
        self.boton_lapiz.setCheckable(True)
        self.boton_lapiz.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.boton_lapiz.toggled.connect(self._alternar_lapiz)

        menu_lapiz = QMenu(self.boton_lapiz)
        grupo_color = QActionGroup(self)
        for nombre, color in COLORES_LAPIZ.items():
            a = menu_lapiz.addAction(nombre)
            a.setCheckable(True)
            a.setChecked(nombre == "Negro")
            a.triggered.connect(lambda _, c=color: self._color_lapiz(c))
            grupo_color.addAction(a)
        menu_lapiz.addSeparator()
        for nombre, color in COLORES_RESALTADOR.items():
            a = menu_lapiz.addAction(nombre)
            a.setCheckable(True)
            a.triggered.connect(
                lambda _, c=color: self._color_lapiz(c, GROSOR_RESALTADOR)
            )
            grupo_color.addAction(a)
        menu_lapiz.addSeparator()
        menu_lapiz.addAction("Deshacer último trazo",
                             lambda: self._editor_activo().trazos.deshacer_trazo())
        menu_lapiz.addAction("Borrar todos los trazos", self._borrar_trazos)
        self.boton_lapiz.setMenu(menu_lapiz)
        accion_lapiz = barra.addWidget(self.boton_lapiz)
        self.secciones_barra["lapiz"] = ("Lápiz", [
            accion_lapiz, barra.addSeparator(),
        ])

        # --- Lupa -----------------------------------------------------------
        self.boton_lupa = QToolButton()
        self.boton_lupa.setText("🔍")
        self.boton_lupa.setToolTip(
            "Lupa: ventanita de aumento que sigue al mouse sobre la hoja "
            "(ideal para PDF escaneados con letra chica). Se puede escribir "
            "y subrayar con la lupa activa; la flecha elige el aumento."
        )
        self.boton_lupa.setCheckable(True)
        self.boton_lupa.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.boton_lupa.toggled.connect(self._alternar_lupa)
        menu_lupa = QMenu(self.boton_lupa)
        grupo_factor = QActionGroup(self)
        for factor in FACTORES:
            a = menu_lupa.addAction(f"{factor}× de aumento")
            a.setCheckable(True)
            a.setChecked(factor == self.lupa.factor)
            a.triggered.connect(lambda _, f=factor: self._factor_lupa(f))
            grupo_factor.addAction(a)
        self.boton_lupa.setMenu(menu_lupa)
        accion_lupa = barra.addWidget(self.boton_lupa)
        self.secciones_barra["lupa"] = ("Lupa", [
            accion_lupa, barra.addSeparator(),
        ])

        # --- Tipo de hoja ---------------------------------------------------
        boton_hoja = QToolButton()
        boton_hoja.setText("▤")
        boton_hoja.setToolTip(
            "Tipo de hoja: lisa, rayada o cuadriculada, con margen de "
            "cuaderno opcional (se exporta al PDF)"
        )
        boton_hoja.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_hoja = QMenu(boton_hoja)
        grupo_hoja = QActionGroup(self)
        self.acciones_tipo_hoja = {}
        for nombre, tipo in motor_hoja.TIPOS.items():
            a = menu_hoja.addAction(nombre)
            a.setCheckable(True)
            a.triggered.connect(lambda _, t=tipo: self._elegir_tipo_hoja(t))
            grupo_hoja.addAction(a)
            self.acciones_tipo_hoja[tipo] = a
        menu_hoja.addSeparator()
        self.accion_margen = menu_hoja.addAction("Margen de cuaderno")
        self.accion_margen.setCheckable(True)
        self.accion_margen.setToolTip(
            "Franja izquierda donde no se escribe; la sangría se ajusta "
            "arrastrando la línea (o la flechita de arriba)"
        )
        self.accion_margen.triggered.connect(self._alternar_margen_cuaderno)
        boton_hoja.setMenu(menu_hoja)
        accion_hoja = barra.addWidget(boton_hoja)
        self.secciones_barra["hoja"] = ("Tipo de hoja", [accion_hoja])
        self._sincronizar_hoja()

        # --- Fondo de página ------------------------------------------------
        self.accion_fondo = QAction("🌓", self, checkable=True)
        self.accion_fondo.setToolTip(
            "Alternar fondo de página: blanco / negro (solo en pantalla; "
            "el PDF y el Word salen siempre en blanco)"
        )
        self.accion_fondo.toggled.connect(self._alternar_fondo)
        barra.addAction(self.accion_fondo)
        self.secciones_barra["fondo"] = ("Fondo de página", [self.accion_fondo])

        # --- Dos páginas ------------------------------------------------
        self.accion_dos_paginas = QAction("◫", self, checkable=True)
        self.accion_dos_paginas.setToolTip(
            "Ver el cuaderno abierto: dos hojas por fila"
        )
        self.accion_dos_paginas.toggled.connect(self._alternar_dos_paginas)
        barra.addAction(self.accion_dos_paginas)
        self.secciones_barra["dos_paginas"] = (
            "Cuaderno abierto (dos hojas)", [self.accion_dos_paginas]
        )

        # --- Vista general ------------------------------------------------
        self.accion_vista_general = QAction("⊞", self, checkable=True)
        self.accion_vista_general.setToolTip(
            "Vista general: miniaturas de todo el cuaderno "
            "(clic en una hoja para ir; Esc vuelve)"
        )
        self.accion_vista_general.toggled.connect(self._alternar_vista_general)
        barra.addAction(self.accion_vista_general)
        self.secciones_barra["vista_general"] = (
            "Vista general", [self.accion_vista_general]
        )

        # --- Paleta flotante ----------------------------------------------
        self.accion_paleta = QAction("🎛", self, checkable=True)
        self.accion_paleta.setToolTip(
            "Paleta flotante: accesos rápidos grandes que se arrastran por "
            "toda la ventana (el botón redondo elige las funciones)"
        )
        barra.addAction(self.accion_paleta)
        self.secciones_barra["paleta"] = (
            "Paleta flotante", [self.accion_paleta]
        )

        # --- Personalizar la barra (el ⚙ no se puede ocultar) ------------
        boton_config = QToolButton()
        boton_config.setText("⚙")
        boton_config.setToolTip(
            "Elegir qué grupos se ven en la barra (lo destildado se oculta)"
        )
        boton_config.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_config = QMenu(boton_config)
        ocultas = set(self.preferencias.get("barra_ocultas", []))
        for clave, (etiqueta, _) in self.secciones_barra.items():
            a = menu_config.addAction(etiqueta)
            a.setCheckable(True)
            a.setChecked(clave not in ocultas)
            a.toggled.connect(
                lambda visible, c=clave: self._alternar_seccion(c, visible)
            )
        boton_config.setMenu(menu_config)
        barra.addWidget(boton_config)

        # Aplica lo guardado en sesiones anteriores.
        for clave in ocultas:
            if clave in self.secciones_barra:
                for accion in self.secciones_barra[clave][1]:
                    accion.setVisible(False)

    def _alternar_seccion(self, clave: str, visible: bool) -> None:
        """Muestra u oculta un grupo de la barra y lo recuerda en el
        config (~/.config/creador-documentos/config.json). Los atajos de
        teclado (Ctrl+B, etc.) siguen funcionando aunque el grupo esté
        oculto."""
        for accion in self.secciones_barra[clave][1]:
            accion.setVisible(visible)
        ocultas = set(self.preferencias.get("barra_ocultas", []))
        (ocultas.discard if visible else ocultas.add)(clave)
        self.preferencias["barra_ocultas"] = sorted(ocultas)
        preferencias.guardar(self.preferencias)

    def _accion_alternable(self, barra, texto, ayuda, atajo, funcion) -> QAction:
        a = QAction(texto, self, checkable=True, toolTip=ayuda)
        a.setShortcut(QKeySequence(atajo))
        a.triggered.connect(funcion)
        barra.addAction(a)
        return a

    def _alternar_lapiz(self, activo: bool) -> None:
        for pagina in self.paginas:
            pagina.activar_lapiz(activo)

    def _color_lapiz(self, color: str, grosor: int = GROSOR_LAPIZ) -> None:
        """Color (y grosor: fino = lápiz, grueso = resaltador) para los
        próximos trazos, en todas las hojas."""
        self.color_lapiz = color
        self.grosor_lapiz = grosor
        for pagina in self.paginas:
            pagina.trazos.color = color
            pagina.trazos.grosor = grosor

    def _alternar_lupa(self, activa: bool) -> None:
        if not activa:
            self.lupa.soltar()
        else:
            self.statusBar().showMessage(
                "Lupa activa: pasá el mouse por la hoja para ampliar esa "
                "zona (la cruz del centro es el cursor).", 5000
            )

    def _factor_lupa(self, factor: int) -> None:
        self.lupa.factor = factor
        self.lupa.refrescar()
        self.preferencias["lupa_factor"] = factor
        preferencias.guardar(self.preferencias)

    def _alternar_fondo(self, negra: bool) -> None:
        for pagina in self.paginas:
            pagina.usar_pagina_negra(negra)

    def _elegir_tipo_hoja(self, tipo: str) -> None:
        self.modelo_hoja.tipo = tipo
        self._aplicar_hoja()
        # El tipo se guarda en el .cdoc: cuenta como cambio del documento
        # (activar el margen ya lo marca solo, porque mueve el texto).
        self.paginas[0].document().setModified(True)

    def _alternar_margen_cuaderno(self, activo: bool) -> None:
        self.modelo_hoja.margen_cuaderno = activo
        self._aplicar_hoja()

    def _aplicar_hoja(self) -> None:
        for pagina in self.paginas:
            pagina.aplicar_hoja()

    def _sincronizar_hoja(self) -> None:
        """Refleja en el menú de hoja el estado del modelo (tras abrir/nuevo)."""
        self.acciones_tipo_hoja[self.modelo_hoja.tipo].setChecked(True)
        self.accion_margen.setChecked(self.modelo_hoja.margen_cuaderno)

    # ==================================================================
    # Formato de texto
    # ==================================================================

    def _formato_caracter(self, **propiedades) -> None:
        formato = QTextCharFormat()
        for nombre, valor in propiedades.items():
            getattr(formato, f"set{nombre[0].upper()}{nombre[1:]}")(valor)
        editor = self._editor_activo()
        editor.mergeCurrentCharFormat(formato)
        editor.setFocus()

    def _alternar_negrita(self, activada: bool) -> None:
        peso = 700 if activada else 400
        self._formato_caracter(fontWeight=peso)

    def _alternar_cursiva(self, activada: bool) -> None:
        self._formato_caracter(fontItalic=activada)

    def _alternar_subrayado(self, activada: bool) -> None:
        self._formato_caracter(fontUnderline=activada)

    def _tamano_elegido(self, _indice: int) -> None:
        try:
            tamano = float(self.combo_tamano.currentText())
        except ValueError:
            return
        if tamano > 0:
            self._formato_caracter(fontPointSize=tamano)

    def _aplicar_estilo(self, nombre: str) -> None:
        nivel, tamano, negrita = ESTILOS_PARRAFO[nombre]
        editor = self._editor_activo()
        cursor = editor.textCursor()
        cursor.beginEditBlock()

        formato_bloque = cursor.blockFormat()
        formato_bloque.setHeadingLevel(nivel)
        cursor.setBlockFormat(formato_bloque)

        formato = QTextCharFormat()
        formato.setFontPointSize(tamano)
        formato.setFontWeight(700 if negrita else 400)

        seleccion = QTextCursor(cursor)
        seleccion.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        seleccion.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                               QTextCursor.MoveMode.KeepAnchor)
        seleccion.mergeCharFormat(formato)
        cursor.endEditBlock()

        editor.mergeCurrentCharFormat(formato)
        editor.setFocus()

    def _alternar_lista(self, estilo) -> None:
        editor = self._editor_activo()
        cursor = editor.textCursor()
        lista = cursor.block().textList()
        if lista is not None and lista.format().style() == estilo:
            lista.remove(cursor.block())
            formato = cursor.blockFormat()
            formato.setIndent(0)
            cursor.setBlockFormat(formato)
        else:
            cursor.createList(estilo)
        editor.setFocus()

    def _cambiar_sangria(self, delta: int) -> None:
        editor = self._editor_activo()
        cursor = editor.textCursor()
        formato = cursor.blockFormat()
        formato.setIndent(max(0, formato.indent() + delta))
        cursor.setBlockFormat(formato)
        editor.setFocus()

    def _sincronizar_barra(self) -> None:
        """Refleja en la barra el formato del texto bajo el cursor."""
        editor = self._editor_activo()
        formato = editor.currentCharFormat()

        self.accion_negrita.setChecked(formato.fontWeight() > 500)
        self.accion_cursiva.setChecked(formato.fontItalic())
        self.accion_subrayado.setChecked(formato.fontUnderline())

        familias = formato.fontFamilies()
        if familias and familias[0] in fuentes.FUENTES:
            self.combo_fuente.setCurrentText(familias[0])
        if formato.fontPointSize():
            self.combo_tamano.setCurrentText(f"{formato.fontPointSize():g}")

        alineacion = editor.alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask
        for valor, accion in self.acciones_alineacion.items():
            accion.setChecked(alineacion == valor)

        nivel = editor.textCursor().blockFormat().headingLevel()
        for nombre, (n, _, _) in ESTILOS_PARRAFO.items():
            if n == nivel:
                self.combo_estilo.setCurrentText(nombre)
                break

    # ==================================================================
    # Imágenes y fórmulas
    # ==================================================================

    def _insertar_imagen(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Insertar imagen", os.path.expanduser("~"),
            "Imágenes (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
        )
        if not ruta:
            return
        imagen = QImage(ruta)
        if imagen.isNull():
            QMessageBox.warning(self, "Imagen", "No se pudo leer la imagen.")
            return
        self._editor_activo().insertar_imagen(imagen)

    def _insertar_forma(self, etiqueta: str) -> None:
        tipo, ancho, alto = motor_formas.CATALOGO[etiqueta]
        texto = ""
        if tipo == "texto":
            texto, aceptado = QInputDialog.getMultiLineText(
                self, "Cuadro de texto", "Texto (flotante, se arrastra):"
            )
            if not aceptado or not texto.strip():
                return
        pagina = self._editor_activo()
        pagina.insertar_forma(tipo, ancho, alto, self.color_forma, texto)
        pagina.setFocus()
        self.statusBar().showMessage(
            "Arrastrá la forma adonde quieras; Supr la borra.", 4000
        )

    def _editar_forma_texto(self, forma) -> None:
        pagina = self.sender()
        texto, aceptado = QInputDialog.getMultiLineText(
            self, "Cuadro de texto", "Texto:", forma.texto
        )
        if not aceptado:
            return
        if texto.strip():
            forma.texto = texto
        else:
            pagina.formas.quitar(forma)  # vaciarlo lo elimina
            if pagina._forma_seleccionada is forma:
                pagina._forma_seleccionada = None
        pagina.document().setModified(True)
        pagina.viewport().update()

    def _insertar_formula(self, latex_inicial: str = "",
                          reemplazar_en: int | None = None,
                          pagina: EditorTexto | None = None) -> None:
        dialogo = DialogoFormula(latex_inicial, self)
        if dialogo.exec() != DialogoFormula.DialogCode.Accepted or not dialogo.png:
            return

        editor = pagina if pagina is not None else self._editor_activo()
        cursor = editor.textCursor()
        if reemplazar_en is not None:
            cursor.setPosition(reemplazar_en - 1)
            cursor.setPosition(reemplazar_en, QTextCursor.MoveMode.KeepAnchor)
        editor.insertar_formula(dialogo.latex(), dialogo.png, cursor)

    def _insertar_codigo(self) -> None:
        dialogo = DialogoCodigo(self)
        if dialogo.exec() != DialogoCodigo.DialogCode.Accepted:
            return
        editor = self._editor_activo()
        editor.insertar_codigo(dialogo.codigo(), dialogo.lenguaje())
        editor.setFocus()

    def _imagen_doble_clic(self, posicion: int, formato: QTextImageFormat) -> None:
        pagina = self.sender()
        latex = motor_latex.latex_de_recurso(formato.name())
        if latex is not None:
            self._insertar_formula(latex, reemplazar_en=posicion, pagina=pagina)
            return

        self._tamano_imagen(pagina)

    def _tamano_imagen(self, pagina: EditorTexto | None = None) -> None:
        """Diálogo de tamaño exacto para la imagen seleccionada de la hoja."""
        if not isinstance(pagina, EditorTexto):
            pagina = self.sender()
        tamano = pagina.tamano_imagen_seleccionada()
        if tamano is None:
            return
        dialogo = DialogoImagen(*tamano, self)
        if dialogo.exec() == DialogoImagen.DialogCode.Accepted:
            pagina.aplicar_tamano_seleccion(*dialogo.tamano())

    def _borrar_trazos(self) -> None:
        if any(p.trazos.hay_trazos() for p in self.paginas):
            respuesta = QMessageBox.question(
                self, "Lápiz", "¿Borrar los trazos del lápiz de todas las hojas?"
            )
            if respuesta == QMessageBox.StandardButton.Yes:
                for pagina in self.paginas:
                    pagina.trazos.borrar_todo()

    # ==================================================================
    # Archivo
    # ==================================================================

    def _actualizar_titulo(self) -> None:
        nombre = os.path.basename(self.ruta_actual) if self.ruta_actual else "Sin título"
        modificado = "*" if self._modificado() else ""
        self.setWindowTitle(f"{nombre}{modificado} — Creador de Documentos")

    def _confirmar_descarte(self) -> bool:
        """True si se puede descartar el cuaderno actual."""
        if not self._modificado():
            return True
        respuesta = QMessageBox.question(
            self, "Cambios sin guardar",
            "El documento tiene cambios sin guardar. ¿Guardarlos?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
        )
        if respuesta == QMessageBox.StandardButton.Save:
            return self.guardar()
        return respuesta == QMessageBox.StandardButton.Discard

    def nuevo(self) -> None:
        if not self._confirmar_descarte():
            return
        self._vaciar_paginas()
        self.modelo_hoja.cargar_dict({})
        self._sincronizar_hoja()
        self._asegurar_paginas()
        self._reordenar_grilla()
        self.ruta_actual = None
        self._marcar_guardado()

    def abrir(self) -> None:
        if not self._confirmar_descarte():
            return
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Abrir documento", os.path.expanduser("~"),
            f"Documento (*{documento.EXTENSION})",
        )
        if not ruta:
            return
        try:
            self.abrir_archivo(ruta)
        except Exception as error:
            QMessageBox.critical(self, "Abrir", f"No se pudo abrir el archivo:\n{error}")

    def abrir_archivo(self, ruta: str) -> None:
        """Carga un .cdoc (v2 nativo o v1 migrado) y arma las hojas."""
        datos = documento.cargar(ruta)
        self._vaciar_paginas()
        self.modelo_hoja.cargar_dict(datos["hoja"])
        self._cargando = True
        try:
            for datos_pagina in datos["paginas"]:
                pagina = self._agregar_pagina()
                # Sin conversión {{...}} durante la carga: si el documento
                # guardado tiene ese texto literal, debe quedar tal cual.
                pagina.conversion_inline = False
                try:
                    # Los recursos van antes de setHtml para que las etiquetas
                    # <img src="img://..."> encuentren sus imágenes.
                    for nombre, contenido in datos_pagina["recursos"].items():
                        pagina.registrar_recurso(nombre, contenido)
                    pagina.setHtml(datos_pagina["html"])
                    # Tamaños en px (pegados de la web) a pt, sin dejar un
                    # paso de deshacer que vuelva a los px.
                    pagina.document().setUndoRedoEnabled(False)
                    pagina.pasar_px_a_pt()
                    pagina.document().setUndoRedoEnabled(True)
                    pagina.trazos.cargar_lista(datos_pagina["trazos"])
                    pagina.formas.cargar_lista(datos_pagina["formas"])
                    pagina.fijar_fondo(datos_pagina.get("fondo"))
                    pagina.imagenes_libres.cargar_lista(datos_pagina.get("imagenes", []))
                finally:
                    pagina.conversion_inline = True
        finally:
            self._cargando = False
        self._aplicar_hoja()
        self._sincronizar_hoja()
        self._asegurar_paginas()
        self._reordenar_grilla()
        self.ruta_actual = ruta
        self._marcar_guardado()
        # Una hoja que ya venía pasada (guardada así, o de otra versión)
        # reparte lo que no entra en las siguientes; si algo se mueve, el
        # documento queda como modificado.
        for pagina in self.paginas:
            pagina.programar_revision()

    def abrir_pdf(self, ruta: str | None = None) -> None:
        """Importa un PDF: cada página queda como fondo de una hoja, lista
        para anotar encima (lápiz, resaltador, formas, texto). Se guarda
        como .cdoc para seguir después, o se exporta a PDF ya anotado."""
        if not self._confirmar_descarte():
            return
        if ruta is None:
            ruta, _ = QFileDialog.getOpenFileName(
                self, "Abrir PDF para anotar", os.path.expanduser("~"),
                "PDF (*.pdf)",
            )
            if not ruta:
                return
        try:
            fondos = pdf_importar.importar(ruta)
        except Exception as error:
            QMessageBox.critical(self, "Abrir PDF",
                                 f"No se pudo abrir el PDF:\n{error}")
            return

        self._vaciar_paginas()
        self.modelo_hoja.cargar_dict({})
        self._sincronizar_hoja()
        self._cargando = True
        try:
            for datos in fondos:
                self._agregar_pagina().fijar_fondo(datos)
        finally:
            self._cargando = False
        self._asegurar_paginas()
        self._reordenar_grilla()
        # El cuaderno nuevo (PDF + anotaciones) es un documento propio:
        # se guarda como .cdoc, no pisa el PDF original.
        self.ruta_actual = None
        self.paginas[0].document().setModified(True)
        self._actualizar_titulo()
        self.statusBar().showMessage(
            f"{len(fondos)} página{'s' if len(fondos) != 1 else ''} de "
            f"{os.path.basename(ruta)}: anotá encima con el lápiz ✏, el "
            "resaltador (menú del ✏) o las formas △, y exportá a PDF.",
            10000,
        )

    def guardar(self) -> bool:
        if self.ruta_actual is None:
            return self.guardar_como()
        try:
            # Copia de respaldo del archivo anterior (misma ruta + "~").
            if os.path.exists(self.ruta_actual):
                try:
                    shutil.copy2(self.ruta_actual, self.ruta_actual + "~")
                except OSError:
                    pass
            documento.guardar(self.ruta_actual, self.paginas, self.modelo_hoja)
        except Exception as error:
            QMessageBox.critical(self, "Guardar", f"No se pudo guardar:\n{error}")
            return False
        documento.borrar_recuperacion()  # lo guardado ya está a salvo
        self._marcar_guardado()
        self.statusBar().showMessage("Guardado", 3000)
        return True

    def guardar_como(self) -> bool:
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Guardar documento", os.path.expanduser("~"),
            f"Documento (*{documento.EXTENSION})",
        )
        if not ruta:
            return False
        if not ruta.endswith(documento.EXTENSION):
            ruta += documento.EXTENSION
        self.ruta_actual = ruta
        return self.guardar()

    def exportar(self, exportador) -> None:
        sugerido = os.path.expanduser("~")
        if self.ruta_actual:
            base = os.path.splitext(self.ruta_actual)[0]
            sugerido = base + exportador.extension
        ruta, _ = QFileDialog.getSaveFileName(
            self, f"Exportar a {exportador.nombre}", sugerido, exportador.filtro
        )
        if not ruta:
            return
        if not ruta.endswith(exportador.extension):
            ruta += exportador.extension
        try:
            aviso = exportador.exportar(
                documento.paginas_con_contenido(self.paginas), ruta
            )
        except Exception as error:
            QMessageBox.critical(
                self, "Exportar", f"No se pudo exportar:\n{error}"
            )
            return
        mensaje = f"Exportado a {ruta}"
        if aviso:
            QMessageBox.information(self, "Exportar", f"{mensaje}\n\n{aviso}")
        self.statusBar().showMessage(mensaje, 5000)

    def _exportar_a_formulator(self) -> None:
        """Exporta el cuaderno a PDF y lo suma a la biblioteca de
        Formulator, en la materia y carpeta que se elijan."""
        biblioteca = puente_formulator.cargar_biblioteca()
        materia, aceptado = QInputDialog.getItem(
            self, "Formulator", "Materia (podés escribir una nueva):",
            puente_formulator.materias(biblioteca) or ["General"], 0, True,
        )
        if not aceptado or not materia.strip():
            return
        materia = materia.strip()
        carpeta, aceptado = QInputDialog.getItem(
            self, "Formulator", "Carpeta (podés escribir una nueva):",
            puente_formulator.carpetas(biblioteca, materia) or ["Cuadernos"],
            0, True,
        )
        if not aceptado or not carpeta.strip():
            return
        carpeta = carpeta.strip()

        sugerido = os.path.expanduser("~/cuaderno.pdf")
        if self.ruta_actual:
            sugerido = os.path.splitext(self.ruta_actual)[0] + ".pdf"
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Guardar el PDF para Formulator", sugerido, "PDF (*.pdf)"
        )
        if not ruta:
            return
        if not ruta.endswith(".pdf"):
            ruta += ".pdf"

        exportador_pdf = next(e for e in EXPORTADORES if e.nombre == "PDF")
        try:
            exportador_pdf.exportar(
                documento.paginas_con_contenido(self.paginas), ruta
            )
            nombre = os.path.splitext(os.path.basename(ruta))[0]
            puente_formulator.agregar_paper(biblioteca, materia, carpeta,
                                            nombre, ruta)
            puente_formulator.guardar_biblioteca(biblioteca)
        except Exception as error:
            QMessageBox.critical(self, "Formulator",
                                 f"No se pudo exportar:\n{error}")
            return
        QMessageBox.information(
            self, "Formulator",
            f"Listo: «{nombre}» quedó en {materia} › {carpeta}.\n\n"
            "Si Formulator está abierto, cerralo y volvé a abrirlo para "
            "que lo muestre (y para que no pise el cambio al salir).",
        )

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        paleta = getattr(self, "paleta", None)
        if paleta is not None:
            paleta.asegurar_dentro()

    def closeEvent(self, evento) -> None:
        if self._confirmar_descarte():
            # Cierre normal: el usuario ya decidió guardar o descartar.
            documento.borrar_recuperacion()
            evento.accept()
        else:
            evento.ignore()
