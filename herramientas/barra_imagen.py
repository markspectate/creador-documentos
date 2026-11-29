"""Barrita flotante que aparece debajo de la imagen seleccionada.

Como la de Google Docs: modo de ajuste (en línea, texto alrededor a la
izquierda/derecha, detrás o delante del texto), alineación (solo en
línea), rotar, tamaño original, tamaño exacto y borrar. Estilo sobrio: gris
plano, íconos sueltos sin recuadro, el modo activo apenas sombreado.

Los botones no toman el foco, así la imagen sigue seleccionada en la hoja.
"""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton

LADO_ICONO = 20
COLOR_LINEA = QColor("#5a5a5a")
COLOR_IMAGEN = QColor("#2f2f2f")
COLOR_IMAGEN_CLARA = QColor("#b4b4b4")

ESTILO = """
QFrame#barraImagen { background: #d9d9d9; border: 1px solid #a6a6a6; }
QToolButton { border: none; background: transparent; padding: 3px;
              color: #2f2f2f; font-size: 14px; }
QToolButton:checked { background: #bdbdbd; }
QFrame#separador { background: #a6a6a6; }
"""

AYUDAS = {
    "linea": "En línea con el texto",
    "izquierda": "Texto alrededor (imagen a la izquierda)",
    "derecha": "Texto alrededor (imagen a la derecha)",
    "detras": "Detrás del texto (se mueve libre por la hoja)",
    "delante": "Delante del texto (se mueve libre por la hoja)",
    "alinear_izquierda": "Alinear a la izquierda",
    "alinear_centro": "Centrar",
    "alinear_derecha": "Alinear a la derecha",
    "rotar": "Rotar 90°",
    "original": "Tamaño original",
    "tamano": "Tamaño exacto…",
    "borrar": "Borrar imagen (Supr)",
}


def _icono(dibujo) -> QIcon:
    pixmap = QPixmap(LADO_ICONO * 2, LADO_ICONO * 2)  # 2x: nítido en HiDPI
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(2, 2)
    dibujo(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def _lineas(painter, filas, x0=2.0, x1=18.0):
    painter.setPen(QPen(COLOR_LINEA, 1.4, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap))
    for fila in filas:
        if isinstance(fila, tuple):
            y, a, b = fila
        else:
            y, a, b = fila, x0, x1
        painter.drawLine(QPointF(a, y), QPointF(b, y))


def _caja(painter, rect, color=COLOR_IMAGEN):
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawRect(QRectF(*rect))


def _dibujo_modo(modo):
    def dibujar(p):
        if modo == "linea":
            _lineas(p, [3, (10, 13, 18), 17])
            _lineas(p, [(10, 2, 4)])
            _caja(p, (5.5, 7, 6, 6))
        elif modo == "izquierda":
            _caja(p, (2, 3, 7, 7))
            _lineas(p, [(4, 11, 18), (8, 11, 18), 13, 17])
        elif modo == "derecha":
            _caja(p, (11, 3, 7, 7))
            _lineas(p, [(4, 2, 9), (8, 2, 9), 13, 17])
        elif modo == "detras":
            _caja(p, (5, 4, 10, 12), COLOR_IMAGEN_CLARA)
            _lineas(p, [4, 8, 12, 16])
        elif modo == "delante":
            _lineas(p, [4, 8, 12, 16])
            _caja(p, (5, 5, 10, 10))
    return dibujar


def _dibujo_alineacion(lado):
    def dibujar(p):
        x = {"alinear_izquierda": 2, "alinear_centro": 6, "alinear_derecha": 10}[lado]
        _caja(p, (x, 3, 8, 8))
        _lineas(p, [14, 17])
    return dibujar


class BarraImagen(QFrame):
    accion = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("barraImagen")
        self.setStyleSheet(ESTILO)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        fila = QHBoxLayout(self)
        fila.setContentsMargins(3, 2, 3, 2)
        fila.setSpacing(1)
        self.botones: dict[str, QToolButton] = {}

        def boton(clave, icono=None, texto=None, alternable=False):
            b = QToolButton(self)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setToolTip(AYUDAS[clave])
            b.setAutoRaise(True)
            if icono is not None:
                b.setIcon(icono)
                b.setIconSize(QSize(LADO_ICONO, LADO_ICONO))
            else:
                b.setText(texto)
            b.setCheckable(alternable)
            b.clicked.connect(lambda _=False, c=clave: self.accion.emit(c))
            fila.addWidget(b)
            self.botones[clave] = b
            return b

        def separador():
            s = QFrame(self)
            s.setObjectName("separador")
            s.setFixedSize(1, 18)
            fila.addWidget(s)
            return s

        for modo in ("linea", "izquierda", "derecha", "detras", "delante"):
            boton(modo, _icono(_dibujo_modo(modo)), alternable=True)
        self._sep_alineacion = separador()
        for lado in ("alinear_izquierda", "alinear_centro", "alinear_derecha"):
            boton(lado, _icono(_dibujo_alineacion(lado)), alternable=True)
        self._sep_herramientas = separador()
        boton("rotar", texto="⟳")
        boton("original", texto="1:1")
        boton("tamano", texto="⤢")
        boton("borrar", texto="✕")
        self.hide()

    def actualizar(self, modo: str, alineacion: str | None,
                   es_formula: bool = False) -> None:
        """Marca el modo activo; la alineación solo se ve en línea. Las
        fórmulas solo admiten alineación y tamaño."""
        for m in ("linea", "izquierda", "derecha", "detras", "delante"):
            self.botones[m].setChecked(m == modo)
            self.botones[m].setVisible(not es_formula)
        en_linea = modo == "linea"
        self._sep_alineacion.setVisible(en_linea and not es_formula)
        for lado in ("alinear_izquierda", "alinear_centro", "alinear_derecha"):
            self.botones[lado].setVisible(en_linea)
            self.botones[lado].setChecked(lado == alineacion)
        for clave in ("rotar", "original"):
            self.botones[clave].setVisible(not es_formula)
        self.adjustSize()
