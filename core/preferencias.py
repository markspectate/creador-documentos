"""Preferencias de la aplicación.

JSON plano en ~/.config/creador-documentos/config.json. Hoy guarda qué
grupos de la barra están ocultos ("barra_ocultas"); cualquier preferencia
nueva se suma como otra clave del mismo dict.
"""

import json
import os

RUTA = os.path.join(
    os.path.expanduser("~"), ".config", "creador-documentos", "config.json"
)


def cargar() -> dict:
    try:
        with open(RUTA, encoding="utf-8") as archivo:
            return json.load(archivo)
    except (OSError, ValueError):
        return {}


def guardar(datos: dict) -> None:
    os.makedirs(os.path.dirname(RUTA), exist_ok=True)
    with open(RUTA, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2)
