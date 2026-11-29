"""Imágenes del documento: dibujo nítido, modos de ajuste e imágenes libres.

Modos de ajuste (como en Google Docs / Word):

- "linea"     En línea con el texto: la imagen es un carácter más del texto
              (se alinea con la alineación del párrafo).
- "izquierda" / "derecha"  Texto alrededor: la imagen flota contra el borde
              izquierdo o derecho y el texto la rodea. Es un carácter de
              imagen con posición flotante (QTextFrameFormat.FloatLeft/Right),
              que Qt guarda en el HTML como <img style="float: ...">.
- "detras" / "delante"     Libre: la imagen no es parte del texto; vive en
              coordenadas de la hoja (como las formas y el lápiz) y se pinta
              detrás o delante del texto. Se guarda aparte en el .cdoc.

ManejadorImagenes reemplaza el dibujante de imágenes de Qt por dos motivos:
1. Nitidez: Qt achica las imágenes en pantalla sin suavizado (vecino más
   cercano), así una captura reducida queda ilegible aunque el PDF salga
   bien. Acá se escalan con suavizado y se cachean.
2. Aire alrededor de las imágenes con texto alrededor: Qt ignora los
   márgenes de esos marcos y el texto queda pegado. El manejador reserva
   ESPACIO_AJUSTE px del lado del texto y abajo, y dibuja la imagen sin ese
   espacio. El tamaño guardado en el formato es siempre el de la imagen
   visible.
"""

from collections import OrderedDict
from dataclasses import dataclass

from PySide6.QtCore import QBuffer, QIODevice, QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import (
    QColor, QImage, QPagedPaintDevice, QPainter, QPen, QPixmap, QPyTextObject,
    QTextDocument, QTextFormat, QTextFrameFormat, QTransform,
)

ESPACIO_AJUSTE = 12  # px de aire entre una imagen con texto alrededor y el texto

MODOS = ("linea", "izquierda", "derecha", "detras", "delante")
MODOS_TEXTO = ("linea", "izquierda", "derecha")
MODOS_LIBRES = ("detras", "delante")
POSICION_FLOTANTE = {
    "izquierda": QTextFrameFormat.Position.FloatLeft,
    "derecha": QTextFrameFormat.Position.FloatRight,
}

# ----------------------------------------------------------------------
# Escalado suave con caché
# ----------------------------------------------------------------------

_CACHE: "OrderedDict[tuple, QPixmap]" = OrderedDict()
_CACHE_MAXIMO = 96


def a_qimage(recurso) -> QImage | None:
    if isinstance(recurso, QImage):
        return None if recurso.isNull() else recurso
    if isinstance(recurso, QPixmap):
        return None if recurso.isNull() else recurso.toImage()
    if isinstance(recurso, (bytes, bytearray)):
        imagen = QImage.fromData(bytes(recurso))
        return None if imagen.isNull() else imagen
    return None


def pixmap_suave(clave: str, imagen: QImage, ancho: float, alto: float,
                 escala_dispositivo: float = 1.0) -> QPixmap:
    """La imagen escalada con suavizado al tamaño en pantalla (en píxeles
    físicos, para que en pantallas HiDPI también se vea nítida)."""
    w = max(1, round(ancho * escala_dispositivo))
    h = max(1, round(alto * escala_dispositivo))
    llave = (clave, imagen.cacheKey(), w, h)
    pixmap = _CACHE.get(llave)
    if pixmap is None:
        if (w, h) == (imagen.width(), imagen.height()):
            escalada = imagen
        else:
            escalada = imagen.scaled(
                w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        pixmap = QPixmap.fromImage(escalada)
        pixmap.setDevicePixelRatio(escala_dispositivo)
        _CACHE[llave] = pixmap
        while len(_CACHE) > _CACHE_MAXIMO:
            _CACHE.popitem(last=False)
    else:
        _CACHE.move_to_end(llave)
    return pixmap


def dibujar_imagen(painter: QPainter, rect: QRectF, imagen: QImage | None,
                   clave: str = "", opacidad: float = 1.0) -> None:
    """Dibuja `imagen` en `rect`. En pantalla usa la versión suavizada y
    cacheada; en PDF/impresora la original (el PDF la embebe completa)."""
    painter.save()
    if opacidad < 1.0:
        painter.setOpacity(opacidad)
    if imagen is None:
        painter.setPen(QPen(QColor("#9a9a9a"), 1, Qt.PenStyle.DashLine))
        painter.setBrush(QColor("#eeeeee"))
        painter.drawRect(rect)
        painter.restore()
        return
    dispositivo = painter.device()
    if isinstance(dispositivo, QPagedPaintDevice):
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(rect, imagen)
    else:
        transformacion = painter.worldTransform()
        escala = dispositivo.devicePixelRatioF() if dispositivo else 1.0
        escala *= max(abs(transformacion.m11()), abs(transformacion.m22()), 1e-6)
        pixmap = pixmap_suave(clave, imagen, rect.width(), rect.height(), escala)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(rect, pixmap, QRectF(pixmap.rect()))
    painter.restore()


# ----------------------------------------------------------------------
# Manejador de objetos de imagen del documento
# ----------------------------------------------------------------------

def marco_de(documento: QTextDocument, formato):
    """QTextFrame de una imagen flotante, o None. (objectForFormat devuelve
    en PySide un QTextObject genérico, que no sirve para medir el marco.)"""
    if not formato.hasProperty(QTextFormat.Property.ObjectIndex):
        return None
    indice = formato.objectIndex()
    pendientes = list(documento.rootFrame().childFrames())
    while pendientes:
        marco = pendientes.pop()
        if marco.objectIndex() == indice:
            return marco
        pendientes.extend(marco.childFrames())
    return None


def posicion_flotante(documento: QTextDocument, formato) -> QTextFrameFormat.Position | None:
    """FloatLeft/FloatRight si el carácter de imagen es flotante, si no None."""
    marco = marco_de(documento, formato)
    if marco is None:
        return None
    posicion = marco.frameFormat().position()
    if posicion == QTextFrameFormat.Position.InFlow:
        return None
    return posicion


def modo_de_formato(documento: QTextDocument, formato) -> str:
    posicion = posicion_flotante(documento, formato)
    if posicion == QTextFrameFormat.Position.FloatLeft:
        return "izquierda"
    if posicion == QTextFrameFormat.Position.FloatRight:
        return "derecha"
    return "linea"


def tamano_formato(documento: QTextDocument, formato) -> QSizeF:
    """Tamaño visible de la imagen (sin el aire del modo texto alrededor)."""
    imagen_fmt = formato.toImageFormat()
    ancho, alto = imagen_fmt.width(), imagen_fmt.height()
    if ancho <= 0 or alto <= 0:
        imagen = a_qimage(documento.resource(
            QTextDocument.ResourceType.ImageResource, QUrl(imagen_fmt.name())))
        if imagen is None:
            return QSizeF(ancho or 16, alto or 16)
        if ancho <= 0 and alto <= 0:
            ancho, alto = imagen.width(), imagen.height()
        elif ancho <= 0:
            ancho = alto * imagen.width() / max(imagen.height(), 1)
        else:
            alto = ancho * imagen.height() / max(imagen.width(), 1)
    return QSizeF(ancho, alto)


class ManejadorImagenes(QPyTextObject):
    """Dibuja los caracteres de imagen del documento (ver docstring)."""

    def _escala(self, documento) -> float:
        dispositivo = documento.documentLayout().paintDevice()
        if dispositivo is None:
            return 1.0
        return dispositivo.logicalDpiY() / 96.0

    def intrinsicSize(self, documento, _posicion, formato):
        escala = self._escala(documento)
        tamano = tamano_formato(documento, formato) * escala
        if posicion_flotante(documento, formato) is not None:
            espacio = ESPACIO_AJUSTE * escala
            tamano += QSizeF(espacio, espacio)
        return tamano

    def drawObject(self, painter, rect, documento, _posicion, formato):
        nombre = formato.toImageFormat().name()
        imagen = a_qimage(documento.resource(
            QTextDocument.ResourceType.ImageResource, QUrl(nombre)))
        destino = QRectF(rect)
        posicion = posicion_flotante(documento, formato)
        if posicion is not None:
            espacio = ESPACIO_AJUSTE * self._escala(documento)
            if posicion == QTextFrameFormat.Position.FloatRight:
                destino.adjust(espacio, 0, 0, -espacio)
            else:
                destino.adjust(0, 0, -espacio, -espacio)
        dibujar_imagen(painter, destino, imagen, nombre)


def instalar_manejador(documento: QTextDocument) -> ManejadorImagenes:
    """Registra el manejador en el layout del documento (hay que hacerlo
    también en los clones que se usan para exportar)."""
    layout = documento.documentLayout()
    manejador = ManejadorImagenes(layout)
    layout.registerHandler(QTextFormat.ObjectTypes.ImageObject, manejador)
    return manejador


# ----------------------------------------------------------------------
# Imágenes libres (detrás / delante del texto)
# ----------------------------------------------------------------------

@dataclass
class ImagenLibre:
    nombre: str      # recurso (img://…)
    x: float         # coords de la hoja (viewport del editor)
    y: float
    ancho: float
    alto: float
    delante: bool = True

    def rect(self) -> QRectF:
        return QRectF(self.x, self.y, self.ancho, self.alto)

    @property
    def modo(self) -> str:
        return "delante" if self.delante else "detras"

    def a_dict(self) -> dict:
        return {"nombre": self.nombre, "x": self.x, "y": self.y,
                "ancho": self.ancho, "alto": self.alto,
                "delante": self.delante}

    @staticmethod
    def desde_dict(d: dict) -> "ImagenLibre":
        return ImagenLibre(d["nombre"], float(d["x"]), float(d["y"]),
                           float(d["ancho"]), float(d["alto"]),
                           bool(d.get("delante", True)))


class ModeloImagenesLibres:
    """Imágenes libres de una hoja (en orden de apilado: la última, arriba)."""

    def __init__(self):
        self.imagenes: list[ImagenLibre] = []

    def hay(self) -> bool:
        return bool(self.imagenes)

    def nombres(self) -> set[str]:
        return {i.nombre for i in self.imagenes}

    def a_lista(self) -> list[dict]:
        return [i.a_dict() for i in self.imagenes]

    def cargar_lista(self, datos: list[dict]) -> None:
        self.imagenes = [ImagenLibre.desde_dict(d) for d in datos]

    def capa(self, delante: bool) -> list[ImagenLibre]:
        return [i for i in self.imagenes if i.delante == delante]


# ----------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------

def png_de(imagen: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    imagen.save(buffer, "PNG")
    datos = bytes(buffer.data())
    buffer.close()
    return datos


def rotar_png(datos: bytes, grados: int = 90) -> bytes:
    imagen = QImage.fromData(datos)
    return png_de(imagen.transformed(QTransform().rotate(grados),
                                     Qt.TransformationMode.SmoothTransformation))


def texto_medida(ancho: float, alto: float, px_por_mm: float) -> str:
    """'8,2 × 5,1 cm' para la etiqueta que acompaña la redimensión."""
    def cm(px):
        return f"{px / px_por_mm / 10:.1f}".replace(".", ",")
    return f"{cm(ancho)} × {cm(alto)} cm"
