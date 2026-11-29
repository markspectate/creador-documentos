"""Paleta flotante: accesos rápidos grandes, arrastrable por toda la ventana.

Es hija directa de la ventana principal, fuera de todo layout: flota por
encima del cuaderno y también de los márgenes grises. Se mueve presionando
y arrastrando desde cualquier punto —incluso sobre un botón: si el mouse se
desplaza más que el umbral de arrastre, el clic se cancela y la paleta se
mueve (mismo criterio que las formas flotantes)—. El botón redondo de abajo
agrega o quita funciones. Las funciones elegidas, la posición y la
visibilidad persisten en el config (clave "paleta").
"""

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtWidgets import (
    QApplication, QMenu, QToolButton, QVBoxLayout, QWidget,
)

from core import preferencias
from herramientas import resaltador

LADO = 52  # lado de cada botón, en px (íconos grandes a propósito)
POR_DEFECTO = ["resaltar_amarillo", "resaltar_verde", "resaltar_rosa", "lapiz"]

# Mismo estilo sobrio del resto: gris sólido, borde de 1 px, esquinas rectas.
# El color del texto va explícito: con un tema oscuro del sistema, los
# botones heredan texto claro y los íconos se perderían sobre el gris.
ESTILO = """
PaletaFlotante { background: #d9d9d9; border: 1px solid #808080; }
QToolButton {
    border: none; background: transparent;
    font-size: 30px; color: #1a1a1a;
}
QToolButton:pressed { background: #c4c4c4; color: #1a1a1a; }
QToolButton:checked {
    background: #b9b9b9; border: 1px solid #808080; color: #1a1a1a;
}
"""


def _catalogo(ventana) -> dict:
    """clave -> (etiqueta del menú redondo, función que arma el botón)."""

    def base() -> QToolButton:
        b = QToolButton()
        b.setFixedSize(LADO, LADO)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return b

    def simple(texto, ayuda, funcion):
        def armar():
            b = base()
            b.setText(texto)
            b.setToolTip(ayuda)
            b.clicked.connect(lambda: funcion())
            return b
        return armar

    def espejo(accion, estilo=""):
        """Botón que refleja una acción de la barra (estado incluido)."""
        def armar():
            b = base()
            b.setDefaultAction(accion)
            if estilo:
                b.setStyleSheet(estilo)
            return b
        return armar

    def resaltar(color):
        resaltador.aplicar_resaltado(ventana._editor_activo(), color)

    entradas = {}

    for nombre, color in resaltador.COLORES_RESALTADO.items():
        def armar(nombre=nombre, color=color):
            b = base()
            b.setToolTip(f"Resaltar la selección: {nombre.lower()}")
            b.setStyleSheet(
                f"QToolButton {{ background: {color}; "
                "border: 1px solid #808080; }"
                "QToolButton:pressed { border: 2px solid #444; }"
            )
            b.clicked.connect(lambda: resaltar(color))
            return b
        clave = "resaltar_" + nombre.lower().replace(" ", "_")
        entradas[clave] = (f"Resaltar: {nombre}", armar)

    def armar_quitar():
        b = base()
        b.setText("✕")
        b.setToolTip("Quitar el resaltado de la selección")
        b.setStyleSheet(
            "QToolButton { background: white; border: 1px solid #808080; }"
            "QToolButton:pressed { border: 2px solid #444; }"
        )
        b.clicked.connect(lambda: resaltar(None))
        return b
    entradas["quitar_resaltado"] = ("Quitar resaltado", armar_quitar)

    def armar_lapiz():
        b = base()
        b.setText("✏")
        b.setToolTip("Lápiz: dibujar a mano alzada sobre la hoja")
        b.setCheckable(True)
        b.setChecked(ventana.boton_lapiz.isChecked())
        b.clicked.connect(ventana.boton_lapiz.setChecked)
        ventana.boton_lapiz.toggled.connect(b.setChecked)
        return b
    entradas["lapiz"] = ("Lápiz", armar_lapiz)

    entradas["negrita"] = ("Negrita", espejo(
        ventana.accion_negrita, "QToolButton { font-weight: bold; }"))
    entradas["cursiva"] = ("Cursiva", espejo(
        ventana.accion_cursiva, "QToolButton { font-style: italic; }"))
    entradas["subrayado"] = ("Subrayado", espejo(
        ventana.accion_subrayado,
        "QToolButton { text-decoration: underline; }"))
    entradas["formula"] = ("Fórmula", simple(
        "∑", "Insertar fórmula LaTeX", ventana._insertar_formula))
    entradas["codigo"] = ("Código", simple(
        "</>", "Insertar bloque de código con colores",
        ventana._insertar_codigo))
    entradas["imagen"] = ("Imagen", simple(
        "🖼", "Insertar imagen", ventana._insertar_imagen))
    entradas["deshacer"] = ("Deshacer", simple(
        "↶", "Deshacer", lambda: ventana._editor_activo().deshacer()))
    entradas["rehacer"] = ("Rehacer", simple(
        "↷", "Rehacer", lambda: ventana._editor_activo().rehacer()))
    return entradas


class PaletaFlotante(QWidget):

    def __init__(self, ventana):
        super().__init__(ventana)
        self.ventana = ventana
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(ESTILO)

        self._entradas = _catalogo(ventana)
        config = ventana.preferencias.get("paleta", {})
        self.funciones = [c for c in config.get("funciones", POR_DEFECTO)
                          if c in self._entradas]

        self._columna = QVBoxLayout(self)
        self._columna.setContentsMargins(6, 6, 6, 6)
        self._columna.setSpacing(4)
        self._inicio_global: QPoint | None = None
        self._arrastrando = False
        self.installEventFilter(self)
        self._armar()

        x, y = config.get("pos", (16, 100))
        self.move(int(x), int(y))
        if not config.get("visible", True):
            self.hide()

    # ------------------------------------------------------------------
    # Botones
    # ------------------------------------------------------------------

    def _armar(self) -> None:
        """(Re)crea la columna de botones según self.funciones."""
        while self._columna.count():
            item = self._columna.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for clave in self.funciones:
            boton = self._entradas[clave][1]()
            boton.installEventFilter(self)
            self._columna.addWidget(boton, 0, Qt.AlignmentFlag.AlignHCenter)
            # Un widget creado con el padre ya visible queda oculto hasta
            # show(); oculto, el layout lo excluye del tamaño y la paleta
            # colapsaría al reconfigurarla.
            boton.show()
        self._columna.addSpacing(8)
        boton_redondo = self._boton_redondo()
        self._columna.addWidget(boton_redondo, 0,
                                Qt.AlignmentFlag.AlignHCenter)
        boton_redondo.show()
        self.adjustSize()

    def _boton_redondo(self) -> QToolButton:
        """El círculo de abajo: elegir qué funciones lleva la paleta."""
        lado = 32
        boton = QToolButton()
        boton.setFixedSize(lado, lado)
        boton.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        boton.setToolTip("Agregar o quitar funciones de la paleta")
        boton.setStyleSheet(
            "QToolButton { background: #d9d9d9; border: 1px solid #555; "
            f"border-radius: {lado // 2}px; }}"
            "QToolButton:pressed { background: #c4c4c4; }"
        )
        boton.clicked.connect(self._menu_funciones)
        boton.installEventFilter(self)
        return boton

    def _menu_funciones(self) -> None:
        menu = QMenu(self)
        for clave, (etiqueta, _) in self._entradas.items():
            a = menu.addAction(etiqueta)
            a.setCheckable(True)
            a.setChecked(clave in self.funciones)
            a.toggled.connect(
                lambda activo, c=clave: self._alternar(c, activo)
            )
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _alternar(self, clave: str, activo: bool) -> None:
        if activo and clave not in self.funciones:
            self.funciones.append(clave)
        elif not activo and clave in self.funciones:
            self.funciones.remove(clave)
        self._armar()
        self.asegurar_dentro()
        self._guardar()

    def alternar(self, visible: bool) -> None:
        """Muestra u oculta la paleta (acción 🎛 de la barra)."""
        self.setVisible(visible)
        if visible:
            self.raise_()
            self.asegurar_dentro()
        self._guardar()

    # ------------------------------------------------------------------
    # Arrastre
    # ------------------------------------------------------------------

    def eventFilter(self, objeto, evento):
        """Arrastre desde cualquier punto de la paleta, botones incluidos:
        pasado el umbral, el clic se cancela y solo se mueve la paleta."""
        tipo = evento.type()
        if (tipo == QEvent.Type.MouseButtonPress
                and evento.button() == Qt.MouseButton.LeftButton):
            self._inicio_global = evento.globalPosition().toPoint()
            self._inicio_pos = self.pos()
            self._arrastrando = False
        elif (tipo == QEvent.Type.MouseMove
                and evento.buttons() & Qt.MouseButton.LeftButton
                and self._inicio_global is not None):
            delta = evento.globalPosition().toPoint() - self._inicio_global
            if (not self._arrastrando
                    and delta.manhattanLength()
                    < QApplication.startDragDistance()):
                return False
            self._arrastrando = True
            if isinstance(objeto, QToolButton):
                objeto.setDown(False)
            self._mover_a(self._inicio_pos + delta)
            return True
        elif tipo == QEvent.Type.MouseButtonRelease:
            arrastro = self._arrastrando
            self._arrastrando = False
            self._inicio_global = None
            if arrastro:
                self._guardar()
                return True  # que el botón de abajo no reciba el clic
        return super().eventFilter(objeto, evento)

    def _mover_a(self, punto: QPoint) -> None:
        """Mueve la paleta manteniéndola dentro de la ventana."""
        limite = self.parentWidget().rect()
        x = max(0, min(punto.x(), limite.width() - self.width()))
        y = max(0, min(punto.y(), limite.height() - self.height()))
        self.move(x, y)

    def asegurar_dentro(self) -> None:
        """La reacomoda si un cambio de tamaño de la ventana la dejó afuera."""
        self._mover_a(self.pos())

    # ------------------------------------------------------------------
    # Persistencia
    # ------------------------------------------------------------------

    def _guardar(self) -> None:
        self.ventana.preferencias["paleta"] = {
            "funciones": self.funciones,
            "pos": [self.pos().x(), self.pos().y()],
            "visible": not self.isHidden(),
        }
        preferencias.guardar(self.ventana.preferencias)
