# Creador de Documentos

Editor de documentos minimalista (PySide6/Qt) con exportación a PDF y
Word (DOCX). Solo las funciones necesarias, sin interfaz invadida.

El documento es un **cuaderno de hojas A4**: una hoja del editor = una
página del PDF. Scrollear hasta el fondo agrega hojas nuevas. Cuando lo
que escribís, pegás o insertás no entra en una hoja, lo que sobra sigue
al principio de la hoja siguiente (en cascada, las que hagan falta), como
en Word; un solo Ctrl+Z lo deshace en todas.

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
| Imágenes | Botón 🖼, pegar con Ctrl+V o arrastrar el archivo. Se ven nítidas aunque estén achicadas (escalado suave) |
| Seleccionar imagen | Un clic: marco con 8 manijas y una barrita debajo (también en el clic derecho) |
| Modo de ajuste | En la barrita: **en línea** con el texto, **texto alrededor** (imagen a la izquierda o a la derecha, el texto la rodea con aire), **detrás del texto** o **delante del texto** (estas dos se mueven libres por toda la hoja) |
| Mover imagen | Arrastrarla: en línea cae donde marca la rayita azul; con texto alrededor se ancla a la línea donde la soltás y flota del lado más cercano; libre, a cualquier punto. Flechas del teclado para ajustar fino las libres (Shift = de a 10 px) |
| Redimensionar imagen | Manijas: las esquinas mantienen la proporción (Shift = libre), los bordes estiran. Vista previa con la medida en cm. Doble clic o ⤢ para tamaño exacto, 1:1 para tamaño original |
| Alinear / rotar / borrar | En línea: izquierda, centro o derecha. ⟳ rota 90°. ✕ o Supr borra. Todo se deshace con Ctrl+Z |
| Fondo de página | Botón 🌓: blanco o negro (solo en pantalla; exporta siempre en blanco) |
| Tipo de hoja | Botón ▤: lisa, rayada o cuadriculada, más margen de cuaderno opcional (línea vertical roja; en la franja izquierda no se escribe ni se dibuja). La sangría se ajusta arrastrando la línea o la flechita de arriba. Se exporta al PDF, no al DOCX |
| Cuaderno abierto | Botón ◫: dos hojas por fila (1‑2 arriba, 3‑4 abajo, …), todas editables e independientes |
| Hojas nuevas | Se agregan solas: al escribir en la última hoja y al scrollear hasta el fondo |
| Personalizar la barra | Botón ⚙ (al final de la barra): tildá/destildá grupos enteros (fuente, listas, imagen…) para dejar solo lo que usás. Se recuerda entre sesiones (`~/.config/creador-documentos/config.json`); los atajos de teclado siguen andando aunque el grupo esté oculto |
| Hoja llena | Lo que no entra (al tipear, pegar, insertar una imagen o código, agrandar algo) pasa al principio de la hoja siguiente, renglón por renglón, y el cursor lo acompaña. Si la hoja siguiente tiene dibujos, formas, imágenes libres o una página de PDF importada, se intercala una hoja nueva para no desacomodarlos. Un Ctrl+Z deshace todo el movimiento. Al abrir un `.cdoc` que tenga una hoja pasada (guardado con una versión anterior), lo que sobra se reparte igual. El triángulo rojo queda solo para lo que no se puede partir (una imagen más alta que la hoja): en el PDF ocupa el margen de abajo y se corta en el borde del papel |
| Fórmulas LaTeX | Botón ∑ (el código va entre llaves `{{ }}`, con vista previa y plantillas) o escribir `{{fórmula}}` directo en el texto; doble clic para reeditar |
| Bloques de código | Botón `</>` (SQL, Python, C++ o JavaScript) o, estilo Obsidian, escribir directo en la hoja una línea <code>```python</code> (o sql, cpp, js), el código y una línea <code>```</code>: se convierte al cerrar el cerco (Ctrl+Z lo revierte). Colores clásicos del tema claro de VS Code, horneados como formato de texto: se guardan en el `.cdoc` y salen en el PDF y el DOCX |
| Formas | Botón △: cuadrado, rectángulo, triángulo, flecha, línea o **cuadro de texto** flotantes (no anclados al texto): se insertan en el centro y se arrastran a cualquier parte de la hoja. Clic en el contorno selecciona (manijas para redimensionar o mover extremos), flechas del teclado la mueven fino, Supr la borra; doble clic en un cuadro de texto lo reedita (letra Arial de 10 pt, igual en pantalla y en el PDF). Colores negro/rojo/azul en el mismo menú. Se pueden dibujar también sobre el margen de la hoja, y así salen en el PDF. Se exportan al PDF, no al DOCX |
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

**Nota:** los trazos del lápiz, las formas y las páginas de PDF
importadas se exportan al PDF pero no al DOCX (limitación de python-docx;
el programa avisa al exportar). Las imágenes detrás/delante del texto van
al DOCX en línea, al final de su hoja; las de texto alrededor, en línea en
su lugar.

**Formato nativo:** `.cdoc` versión 2 (JSON con una entrada por hoja:
HTML de Qt, imágenes en base64, trazos del lápiz, formas, imágenes libres
y el fondo de PDF si la hoja viene de un PDF importado, más el tipo de
hoja). Las imágenes con texto alrededor viajan en el propio HTML
(`<img style="float: …">`).
Los `.cdoc` viejos (versión 1, hoja continua) se migran solos al abrirlos:
el contenido se reparte en hojas por donde caían los saltos de página.

## Estructura del código

```
main.py            Punto de entrada
core/
  editor.py        Una hoja del cuaderno (QTextEdit extendido): imágenes,
                   fórmulas, tipo de hoja, lápiz, desborde a la hoja siguiente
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
  imagenes.py      Dibujo nítido de imágenes, modos de ajuste, imágenes libres
  barra_imagen.py  Barrita flotante de la imagen seleccionada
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
  prueba_imagenes_desborde.py  Modos de imagen, arrastres, deshacer y desborde entre hojas
  prueba_pdf.py           Exporta un cuaderno sintético y mide el PDF con QtPdf
                          (tamaño de letra px/pt, cuadro de texto, formas en el
                          margen, hoja pasada al abrir)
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

## Equipo donde se desarrolló y probó

El programa **no está hecho a medida de ningún hardware**: no usa la GPU ni
depende de la potencia del equipo, y las imágenes se adaptan solas a la
densidad de la pantalla (`devicePixelRatio` / `logicalDpi`). Igual, esta es
la máquina donde se desarrolló y probó todo, como referencia si algo se ve
distinto en otra:

| Componente | Detalle | Por qué importa |
|---|---|---|
| Equipo | Acer Predator Helios Neo 16 (PHN16-72) | — |
| Pantalla | 16" 1920×1200 (16:10), 165 Hz, ~98 ppp | La hoja A4 se dibuja con medidas fijas a 96 dpi (794 px de ancho, renglón de 606 px); a ~98 ppp se ve casi en tamaño real. En pantallas más chicas o de menos resolución la hoja ocupa proporcionalmente más |
| Escala del escritorio | 100 % (GNOME, factor de texto 1.0) | Con escala 125 %/150 % o pantallas HiDPI, Qt agranda la interfaz; las imágenes se redibujan nítidas, pero el resto conviene revisarlo |
| Sistema | Ubuntu 24.04 LTS, kernel 7.0, GNOME en **X11** | No se probó en Wayland ni en macOS; en Windows 10 se probó la instalación (ver `INSTALACION_WINDOWS.md`) |
| Procesador | Intel Core i9-14900HX (32 hilos) | La app usa un solo hilo; cualquier equipo moderno alcanza |
| Memoria | 16 GB RAM | Un `.cdoc` con muchas imágenes o un PDF importado de muchas páginas es lo que más memoria pide |
| Gráficos | Intel UHD (Raptor Lake) + NVIDIA RTX 4060 Laptop 8 GB | Sin uso: Qt dibuja todo por software (QPainter) |
| Python / librerías | Python 3.12.3 · PySide6 / Qt 6.11.1 · python-docx 1.2.0 · matplotlib 3.11.0 · Pygments 2.20.0 | Versiones con las que pasan las pruebas de `tests/` |
