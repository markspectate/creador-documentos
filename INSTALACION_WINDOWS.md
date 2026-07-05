# Instalar el Creador de Documentos en Windows 10 (paso a paso)

Esta guía está pensada para alguien que **no usa la terminal habitualmente**.
Cada paso dice qué escribir, qué va a pasar y cómo saber si salió bien.
El proceso completo lleva unos 10-15 minutos, la mayoría de descarga.

**Qué vamos a hacer:** instalar Python (el lenguaje en el que está hecho el
programa), descargar el proyecto desde GitHub, instalar las piezas que el
programa necesita, y dejarlo listo para abrirse con doble clic.

---

## Paso 0 — Abrir PowerShell

PowerShell es la terminal de Windows: una ventana donde escribís órdenes
en texto y las ejecutás con **Enter**.

1. Apretá la tecla **Windows** (o clic en Inicio).
2. Escribí `powershell`.
3. Clic en **Windows PowerShell** (el común, no hace falta "administrador").

Se abre una ventana azul/negra con algo como `PS C:\Users\TuNombre>`.
Eso se llama *prompt*: indica que está esperando una orden.

> **Para pegar** un comando copiado: clic derecho dentro de la ventana
> (o Ctrl+V en versiones recientes). Después apretá **Enter** para ejecutarlo.
> Los comandos de esta guía van **uno por vez, en orden**.

---

## Paso 1 — Instalar Python

Escribí esto y apretá Enter:

```powershell
winget install -e --id Python.Python.3.12
```

- Si te pregunta si aceptás los términos, escribí `Y` y Enter.
- Vas a ver una barra de progreso; espera a que diga que terminó.

> **Si `winget` no existe** (Windows 10 sin actualizar dice "winget no se
> reconoce..."): descargá Python desde <https://www.python.org/downloads/>,
> abrí el instalador y **antes de apretar Install, tildá la casilla
> "Add python.exe to PATH"** (abajo del todo). Sin esa casilla, la terminal
> no va a encontrar Python.

Ahora **cerrá la ventana de PowerShell y abrí una nueva** (paso 0 de nuevo).
Esto es necesario: la terminal solo "ve" los programas instalados al abrirse.

Comprobá que quedó bien:

```powershell
python --version
```

Tiene que responder algo como `Python 3.12.6`. 

> **Si en vez de eso se abre la Tienda de Windows:** instalá Python 3.12
> desde ahí mismo (botón "Obtener"); también sirve. Después cerrá y abrí
> PowerShell y repetí la comprobación.

---

## Paso 2 — Descargar el proyecto

Vamos a instalar Git (el programa que descarga proyectos de GitHub) y
clonar el repositorio en tu carpeta de usuario:

```powershell
winget install -e --id Git.Git
```

De nuevo: **cerrá PowerShell y abrí una ventana nueva.** Después:

```powershell
cd ~
git clone https://github.com/markspectate/creador-documentos.git
```

- `cd ~` te lleva a tu carpeta personal (`C:\Users\TuNombre`).
- `git clone ...` descarga el proyecto a una carpeta nueva llamada
  `creador-documentos`. Vas a ver unas líneas de progreso y vuelve al prompt.

> **Alternativa sin Git:** en la página del proyecto en GitHub, botón verde
> **Code → Download ZIP**, descomprimí el ZIP y acordate de en qué carpeta
> quedó. En los pasos siguientes, entrá a esa carpeta en lugar de
> `~\creador-documentos`.

Entrá a la carpeta del proyecto:

```powershell
cd ~\creador-documentos
```

El prompt ahora termina en `...\creador-documentos>`. Todos los comandos
que siguen se ejecutan **desde adentro de esta carpeta**.

---

## Paso 3 — Crear el "entorno virtual"

Un entorno virtual es una cajita aislada donde se instalan las piezas que
necesita este programa, sin tocar ni ensuciar el resto de tu Windows.

```powershell
python -m venv .venv
```

Tarda unos segundos y **no muestra nada** cuando termina — eso es normal.
Crea una carpeta oculta llamada `.venv` dentro del proyecto.

---

## Paso 4 — Instalar las piezas que usa el programa

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

Esto descarga e instala PySide6 (la interfaz gráfica), python-docx (la
exportación a Word) y matplotlib (las fórmulas). Son unos cientos de MB:
**puede tardar varios minutos**. Vas a ver muchas líneas de descarga;
al final tiene que decir `Successfully installed ...`.

> Fijate que el comando empieza con `.venv\Scripts\python`: le estamos
> pidiendo al Python *de la cajita* que instale ahí adentro. Por eso no
> hace falta "activar" el entorno ni tocar permisos de PowerShell, aunque
> otros tutoriales lo hagan.

---

## Paso 5 — Abrir el programa

```powershell
.venv\Scripts\python main.py
```

Se abre la ventana del Creador de Documentos con la primera hoja en
blanco. ¡Eso es todo! (La ventana de PowerShell queda ocupada mientras el
programa está abierto; al cerrarlo vuelve el prompt.)

---

## Paso 6 (opcional) — Abrirlo con doble clic, sin terminal

Para no tener que abrir PowerShell cada vez, creá un lanzador. Copiá y
pegá este bloque completo en PowerShell (desde la carpeta del proyecto)
y apretá Enter:

```powershell
Set-Content -Path "Creador de Documentos.bat" -Value "@echo off`r`nstart """" ""%~dp0.venv\Scripts\pythonw.exe"" ""%~dp0main.py""" -Encoding ascii
```

Eso crea un archivo **Creador de Documentos.bat** dentro de la carpeta del
proyecto. Doble clic sobre él = se abre el programa, sin ventana negra.
Si querés tenerlo en el Escritorio: clic derecho sobre el `.bat` →
**Enviar a → Escritorio (crear acceso directo)**.

---

## Problemas frecuentes

| Síntoma | Solución |
|---|---|
| `python no se reconoce como un comando...` | Cerrá y abrí PowerShell. Si sigue, reinstalá Python desde python.org tildando **Add python.exe to PATH** |
| Al escribir `python` se abre la Tienda de Windows | Instalá Python desde la Tienda (sirve igual) o desde python.org con la casilla de PATH |
| `git no se reconoce como un comando...` | Cerrá y abrí PowerShell después de instalar Git, o usá la alternativa del ZIP |
| La instalación del paso 4 falla a mitad de camino | Suele ser un corte de internet: repetí el mismo comando, retoma donde quedó |
| Las fórmulas o la fuente "Latin Modern Roman" se ven distintas | Esa fuente no viene con Windows; el programa usa una parecida. Todo lo demás (Arial, Times, Calibri, Cambria) se ve con las fuentes reales de Windows |
| Quiero actualizar a la última versión | En PowerShell: `cd ~\creador-documentos` y después `git pull` |

## Qué se instaló y dónde (por si querés desinstalar)

- El proyecto y su entorno virtual: carpeta `creador-documentos` en tu
  carpeta de usuario. **Borrarla desinstala todo lo del programa.**
- Tus documentos `.cdoc`: donde vos los guardes.
- La configuración del programa: carpeta `.config\creador-documentos` en tu
  carpeta de usuario (ocupa unos KB).
- Python y Git quedan instalados en Windows (sirven para otras cosas; se
  quitan desde Configuración → Aplicaciones si no los querés).
