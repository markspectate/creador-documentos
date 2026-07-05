"""Diálogos auxiliares: tamaño de imagen, fórmulas LaTeX y bloques de código."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox,
    QVBoxLayout,
)

from formulas import latex as motor_latex
from herramientas import codigo as motor_codigo


class DialogoImagen(QDialog):
    """Cambia el tamaño de una imagen manteniendo (opcionalmente) la proporción."""

    def __init__(self, ancho_actual: int, alto_actual: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tamaño de imagen")
        self._proporcion = ancho_actual / alto_actual if alto_actual else 1.0
        self._sincronizando = False

        self.spin_ancho = QSpinBox(minimum=10, maximum=2000, value=ancho_actual)
        self.spin_alto = QSpinBox(minimum=10, maximum=2000, value=alto_actual)
        self.spin_ancho.setSuffix(" px")
        self.spin_alto.setSuffix(" px")
        self.check_proporcion = QCheckBox("Mantener proporción")
        self.check_proporcion.setChecked(True)

        self.spin_ancho.valueChanged.connect(self._ancho_cambio)
        self.spin_alto.valueChanged.connect(self._alto_cambio)

        formulario = QFormLayout()
        formulario.addRow("Ancho:", self.spin_ancho)
        formulario.addRow("Alto:", self.spin_alto)
        formulario.addRow(self.check_proporcion)

        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(formulario)
        layout.addWidget(botones)

    def _ancho_cambio(self, valor: int) -> None:
        if self.check_proporcion.isChecked() and not self._sincronizando:
            self._sincronizando = True
            self.spin_alto.setValue(round(valor / self._proporcion))
            self._sincronizando = False

    def _alto_cambio(self, valor: int) -> None:
        if self.check_proporcion.isChecked() and not self._sincronizando:
            self._sincronizando = True
            self.spin_ancho.setValue(round(valor * self._proporcion))
            self._sincronizando = False

    def tamano(self) -> tuple[int, int]:
        return self.spin_ancho.value(), self.spin_alto.value()


PLANTILLAS_FORMULA = [
    ("a/b", r"\frac{a}{b}"),
    ("√x", r"\sqrt{x}"),
    ("xⁿ", r"x^{n}"),
    ("xᵢ", r"x_{i}"),
    ("Σ", r"\sum_{i=1}^{n}"),
    ("∫", r"\int_{a}^{b}"),
    ("π", r"\pi"),
]


class DialogoFormula(QDialog):
    """Editor de fórmulas LaTeX con vista previa en vivo.

    El campo de texto aparece entre llaves dobles {{ }} para dejar claro
    dónde va el código. Las mismas llaves sirven de atajo en el documento:
    escribir {{x^2}} en el texto la convierte sola al cerrar las llaves.
    """

    def __init__(self, latex_inicial: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Insertar fórmula")
        self.setMinimumWidth(480)
        self.png: bytes | None = None

        instrucciones = QLabel(
            "Escribí el código LaTeX <b>entre las llaves</b>; "
            "la vista previa se actualiza sola."
        )
        instrucciones.setWordWrap(True)

        self.entrada = QLineEdit(latex_inicial)
        self.entrada.setPlaceholderText(r"escribí acá, ej:  \frac{x^2+1}{2}")
        self.entrada.setStyleSheet("font-family: monospace; font-size: 15px; padding: 5px;")
        self.entrada.textChanged.connect(self._actualizar_vista_previa)

        estilo_llave = "font-size: 26px; font-weight: bold; color: #1a73e8;"
        llave_abre = QLabel("{{")
        llave_abre.setStyleSheet(estilo_llave)
        llave_cierra = QLabel("}}")
        llave_cierra.setStyleSheet(estilo_llave)

        fila_entrada = QHBoxLayout()
        fila_entrada.addWidget(llave_abre)
        fila_entrada.addWidget(self.entrada, stretch=1)
        fila_entrada.addWidget(llave_cierra)

        # Botones de plantillas: insertan el fragmento donde está el cursor.
        fila_plantillas = QHBoxLayout()
        for etiqueta, fragmento in PLANTILLAS_FORMULA:
            boton = QPushButton(etiqueta)
            boton.setFixedWidth(52)
            boton.setToolTip(fragmento)
            boton.clicked.connect(
                lambda _, f=fragmento: self._insertar_plantilla(f)
            )
            fila_plantillas.addWidget(boton)
        fila_plantillas.addStretch()

        self.vista_previa = QLabel("La fórmula se va a ver acá.")
        self.vista_previa.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vista_previa.setMinimumHeight(90)
        self.vista_previa.setStyleSheet(
            "background: white; color: #555; border: 1px solid #bbb; padding: 6px;"
        )

        atajo = QLabel(
            "Atajo: también podés escribir <code>{{fórmula}}</code> directamente "
            "en el documento y se convierte sola al cerrar las llaves."
        )
        atajo.setWordWrap(True)
        atajo.setStyleSheet("color: #666; font-size: 12px;")

        self.botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.botones.accepted.connect(self.accept)
        self.botones.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(instrucciones)
        layout.addLayout(fila_entrada)
        layout.addLayout(fila_plantillas)
        layout.addWidget(self.vista_previa)
        layout.addWidget(atajo)
        layout.addWidget(self.botones)

        self._actualizar_vista_previa(self.entrada.text())
        self.entrada.setFocus()

    def _insertar_plantilla(self, fragmento: str) -> None:
        self.entrada.insert(fragmento)
        self.entrada.setFocus()

    def _actualizar_vista_previa(self, texto: str) -> None:
        boton_ok = self.botones.button(QDialogButtonBox.StandardButton.Ok)
        if not motor_latex.limpiar(texto):
            self.png = None
            self.vista_previa.setText("La fórmula se va a ver acá.")
            boton_ok.setEnabled(False)
            return
        try:
            self.png = motor_latex.renderizar(texto)
        except ValueError:
            self.png = None
            self.vista_previa.setText("⚠ Fórmula incompleta o inválida")
            boton_ok.setEnabled(False)
            return

        imagen = QImage.fromData(self.png)
        escala = motor_latex.escala_pantalla() * 1.6  # vista previa algo más grande
        pixmap = QPixmap.fromImage(imagen).scaled(
            round(imagen.width() * escala),
            round(imagen.height() * escala),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.vista_previa.setPixmap(pixmap)
        boton_ok.setEnabled(True)

    def latex(self) -> str:
        # Tolera que el usuario escriba las llaves o los $ por su cuenta.
        return motor_latex.limpiar(self.entrada.text())


class DialogoCodigo(QDialog):
    """Pegar o escribir código y elegir el lenguaje (botón </>)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Insertar código")
        self.setMinimumSize(520, 380)

        self.combo_lenguaje = QComboBox()
        self.combo_lenguaje.addItems(motor_codigo.LENGUAJES.keys())

        fila_lenguaje = QHBoxLayout()
        fila_lenguaje.addWidget(QLabel("Lenguaje:"))
        fila_lenguaje.addWidget(self.combo_lenguaje)
        fila_lenguaje.addStretch()

        self.entrada = QPlainTextEdit()
        self.entrada.setPlaceholderText("Pegá o escribí el código acá…")
        self.entrada.setStyleSheet(
            "font-family: 'Consolas', 'DejaVu Sans Mono', monospace;"
            "font-size: 13px;"
        )
        self.entrada.setTabStopDistance(
            4 * self.entrada.fontMetrics().horizontalAdvance(" ")
        )

        atajo = QLabel(
            "Atajo: también podés escribir el bloque directo en la hoja, "
            "estilo Obsidian — una línea <code>```python</code> (o sql, cpp, "
            "js), el código, y una línea <code>```</code> para cerrar."
        )
        atajo.setWordWrap(True)
        atajo.setStyleSheet("color: #666; font-size: 12px;")

        self.botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.botones.accepted.connect(self.accept)
        self.botones.rejected.connect(self.reject)
        self.botones.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
        self.entrada.textChanged.connect(lambda: self.botones.button(
            QDialogButtonBox.StandardButton.Ok
        ).setEnabled(bool(self.entrada.toPlainText().strip())))

        layout = QVBoxLayout(self)
        layout.addLayout(fila_lenguaje)
        layout.addWidget(self.entrada)
        layout.addWidget(atajo)
        layout.addWidget(self.botones)
        self.entrada.setFocus()

    def codigo(self) -> str:
        return self.entrada.toPlainText().rstrip()

    def lenguaje(self) -> str:
        return motor_codigo.LENGUAJES[self.combo_lenguaje.currentText()]
