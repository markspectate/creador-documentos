# Creador de Documentos

Editor de documentos minimalista (PySide6/Qt) con exportación a PDF y
Word (DOCX). Solo las funciones necesarias, sin interfaz invadida.

El documento es un **cuaderno de hojas A4 independientes**: lo que se
escribe en una hoja no se mueve a las demás. Scrollear hasta el fondo
agrega hojas nuevas; cuando una hoja se llena escribiendo, el cursor
salta solo a la siguiente. Una hoja del editor = una página del PDF.

## Instalación

**Windows 10/11:** guía paso a paso para principiantes en
[INSTALACION_WINDOWS.md](INSTALACION_WINDOWS.md).

**Linux / macOS:**

```bash
git clone https://github.com/markspectate/creador-documentos.git
cd creador-documentos
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Uso

```bash
cd creador-documentos
.venv/bin/python main.py [archivo.cdoc]
```

En Windows: `.venv\Scripts\python main.py` (o el `.bat` del paso 6 de la guía).

## Funciones

| Función | Cómo |
|---|---|
| Título / subtítulos | Combo de estilo de párrafo (primero de la barra) |
| Fuentes | Arial, Times New Roman, Calibri, Cambria y Latin Modern (la de arXiv) |
| Negrita / cursiva / subrayado | Ctrl+B / Ctrl+I / Ctrl+U |
| Alineación, listas, sangría | Botones de la barra |
| Imágenes | Botón 🖼, pegar con Ctrl+V o arrastrar el archivo |
| Seleccionar / mover imagen | Un clic la selecciona; arrastrarla la mueve (o Ctrl+X/Ctrl+V) |
| Redimensionar imagen | Arrastrar las manijas del marco (esquinas mantienen proporción); doble clic para tamaño exacto |
| Fondo de página | Botón 🌓: blanco o negro (solo en pantalla; exporta siempre en blanco) |
| Tipo de hoja | Botón ▤: lisa, rayada o cuadriculada, más margen de cuaderno opcional (línea vertical roja; en la franja izquierda no se escribe ni se dibuja). La sangría se ajusta arrastrando la línea o la flechita de arriba. Se exporta al PDF, no al DOCX |
| Cuaderno abierto | Botón ◫: dos hojas por fila (1‑2 arriba, 3‑4 abajo, …), todas editables e independientes |
| Hojas nuevas | Se agregan solas: al escribir en la última hoja y al scrollear hasta el fondo |
| Personalizar la barra | Botón ⚙ (al final de la barra): tildá/destildá grupos enteros (fuente, listas, imagen…) para dejar solo lo que usás. Se recuerda entre sesiones (`~/.config/creador-documentos/config.json`); los atajos de teclado siguen andando aunque el grupo esté oculto |
| Hoja llena | Al tipear en una hoja llena, el cursor (y lo tipeado) siguen en la hoja siguiente; un pegado que no entra se rechaza con aviso; si un cambio de formato desborda la hoja, aparece un triángulo rojo (eso no sale en el PDF) |
| Fórmulas LaTeX | Botón ∑ (el código va entre llaves `{{ }}`, con vista previa y plantillas) o escribir `{{fórmula}}` directo en el texto; doble clic para reeditar |
| Bloques de código | Botón `</>` (SQL, Python, C++ o JavaScript) o, estilo Obsidian, escribir directo en la hoja una línea <code>```python</code> (o sql, cpp, js), el código y una línea <code>```</code>: se convierte al cerrar el cerco (Ctrl+Z lo revierte). Colores clásicos del tema claro de VS Code, horneados como formato de texto: se guardan en el `.cdoc` y salen en el PDF y el DOCX |
| Formas | Botón △: cuadrado, rectángulo, triángulo, flecha, línea o **cuadro de texto** flotantes (no anclados al texto): se insertan en el centro y se arrastran a cualquier parte de la hoja. Clic en el contorno selecciona (manijas para redimensionar o mover extremos), flechas del teclado la mueven fino, Supr la borra; doble clic en un cuadro de texto lo reedita. Colores negro/rojo/azul en el mismo menú. Se exportan al PDF, no al DOCX |
| Gestión de hojas | Clic derecho sobre una hoja: insertar antes/después, duplicar, eliminar. Cada hoja muestra su número abajo (solo en pantalla) |
| Buscar | Ctrl+F: busca en todas las hojas, muestra el total y salta a cada coincidencia (Enter/▼ siguiente, ▲ anterior, Esc cierra) |
| Vista general | Botón ⊞: miniaturas de todo el cuaderno; clic en una hoja para ir, Esc vuelve |
| Respaldo | Copia de recuperación automática cada 2 min (`~/.cache/creador-documentos/`); si la sesión termina mal, al abrir se ofrece recuperarla. Al guardar queda además un `.cdoc~` con la versión anterior |
| Formulator | Archivo → «Exportar y agregar a Formulator…»: genera el PDF y lo suma a la biblioteca (elegís materia y carpeta; se crean si no existen) |
| Resaltador | Botón 🖍 (clic = amarillo; flecha = más colores / quitar) |
| Paleta flotante | Botón 🎛: columna de accesos grandes (por defecto los tres resaltadores y el lápiz) que se arrastra por TODA la ventana, dentro y fuera de la hoja — clic corto usa la función, mantener y mover la arrastra (aunque el mouse esté sobre un botón). El botón redondo de abajo agrega/quita funciones (resaltados, lápiz, negrita/cursiva/subrayado, fórmula, imagen, deshacer/rehacer). Funciones, posición y visibilidad se recuerdan entre sesiones |
| Lápiz | Botón ✏ (alternar); flecha = color, deshacer trazo, borrar todo |
| Guardar / abrir | Formato propio `.cdoc` (Ctrl+S / Ctrl+O), editable después |
| Exportar | Archivo → Exportar a PDF / Word |
| **Anotar un PDF** | Archivo → «Abrir PDF para anotar…» (Ctrl+Shift+O): cada página del PDF queda como fondo de una hoja y encima se puede subrayar y marcar con el lápiz ✏ y su **modo resaltador** (en el menú del lápiz: trazo grueso translúcido amarillo/verde/rosa), agregar formas y flechas △, cuadros de texto y hasta escribir. Se guarda como `.cdoc` (sin pisar el PDF original) y con «Exportar a PDF» sale el PDF ya anotado |
| **Lupa** | Botón 🔍: ventanita de aumento (2×, 3× o 4×, en el menú del botón) que sigue al mouse sobre la hoja — ideal para PDF escaneados con letra chica. Es transparente al mouse: se puede escribir, subrayar o resaltar con la lupa activa (la cruz del centro marca dónde está el cursor). El aumento se recuerda entre sesiones |

**Nota:** los trazos del lápiz y las páginas de PDF importadas se
exportan al PDF pero no al DOCX (limitación de python-docx; el programa
avisa al exportar).

**Formato nativo:** `.cdoc` versión 2 (JSON con una entrada por hoja:
HTML de Qt, imágenes en base64, trazos del lápiz, formas y el fondo de
PDF si la hoja viene de un PDF importado, más el tipo de hoja).
Los `.cdoc` viejos (versión 1, hoja continua) se migran solos al abrirlos:
el contenido se reparte en hojas por donde caían los saltos de página.

## Estructura del código

```
main.py            Punto de entrada
core/
  editor.py        Una hoja del cuaderno (QTextEdit extendido): imágenes,
                   fórmulas, tipo de hoja, lápiz, desborde
  documento.py     Formato nativo .cdoc v2 (guardar/cargar + migración v1)
  pdf_importar.py  Render de un PDF a fondos de hoja para anotar (QtPdf)
  preferencias.py  Config de la app (~/.config/creador-documentos/config.json)
  fuentes.py       Fuentes disponibles
ui/
  ventana.py       Ventana principal: menú, barra y la grilla de hojas
  paleta.py        Paleta flotante de accesos rápidos (arrastrable)
  dialogos.py      Diálogos de tamaño de imagen y de fórmula
herramientas/      Una herramienta por módulo (agregar acá las nuevas)
  codigo.py        Bloques de código coloreados (Pygments, paleta VS Code)
  formas.py        Formas flotantes (rectángulo/triángulo/flecha/línea)
  hoja.py          Tipos de hoja (rayada/cuadriculada/margen de cuaderno)
  lapiz.py         Modelo de trazos a mano alzada (el editor los pinta)
  lupa.py          Lupa de aumento que sigue al mouse (la mueve la ventana)
  resaltador.py    Fondo de color en la selección
exportadores/      Un formato por módulo
  base.py          Interfaz común
  pdf.py           Una página A4 por hoja + patrón + trazos + formas
  docx_.py         Traducción bloque a bloque a python-docx
  formulator.py    Puente con la biblioteca de Formulator
formulas/
  latex.py         Render LaTeX → PNG (matplotlib mathtext, fuente Computer Modern)
tests/
  prueba_humo.py          Flujo completo sin abrir ventanas (QT_QPA_PLATFORM=offscreen)
  prueba_interaccion.py   Clics, doble clic y lápiz con mouse simulado (QTest)
```

### Cómo extender

- **Nuevo formato de exportación:** crear `exportadores/<formato>.py` con una
  clase que herede de `base.Exportador` y sumarla a `EXPORTADORES` en
  `exportadores/__init__.py`. El menú Archivo se arma solo.
- **Nueva herramienta:** crear `herramientas/<nombre>.py` y agregar su botón
  en `ui/ventana.py` (`_crear_barra`).

## Dependencias

Aisladas en `.venv` (PySide6, python-docx, matplotlib, pygments). El sistema
solo aporta las fuentes (Liberation, Carlito y Latin Modern, ya instaladas).
