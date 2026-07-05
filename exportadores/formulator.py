"""Puente con Formulator (~/Proyectos-Python/herramientas/formulator).

Exporta el cuaderno a PDF y lo suma a la biblioteca de Formulator
(~/.config/formulator/biblioteca.json), creando la materia o la carpeta
si hacen falta. No es un Exportador registrado porque necesita diálogos
propios (elegir materia y carpeta); la ventana arma el flujo y este
módulo solo toca la biblioteca.

Ojo: si Formulator está abierto mientras se agrega el paper, al cerrar
puede pisar el archivo con su copia en memoria; conviene reabrirlo.
"""

import json
import os

RUTA_BIBLIOTECA = os.path.join(
    os.path.expanduser("~"), ".config", "formulator", "biblioteca.json"
)


def cargar_biblioteca() -> dict:
    try:
        with open(RUTA_BIBLIOTECA, encoding="utf-8") as archivo:
            return json.load(archivo)
    except (OSError, ValueError):
        return {"materias": []}


def guardar_biblioteca(biblioteca: dict) -> None:
    os.makedirs(os.path.dirname(RUTA_BIBLIOTECA), exist_ok=True)
    with open(RUTA_BIBLIOTECA, "w", encoding="utf-8") as archivo:
        json.dump(biblioteca, archivo, ensure_ascii=False, indent=2)


def materias(biblioteca: dict) -> list[str]:
    return [m.get("nombre", "") for m in biblioteca.get("materias", [])]


def carpetas(biblioteca: dict, materia: str) -> list[str]:
    for m in biblioteca.get("materias", []):
        if m.get("nombre") == materia:
            return [c.get("nombre", "") for c in m.get("carpetas", [])]
    return []


def agregar_paper(biblioteca: dict, materia: str, carpeta: str,
                  nombre: str, ruta: str) -> None:
    """Suma el PDF a materia > carpeta (creándolas si no existen). Si la
    carpeta ya tiene un paper con esa ruta, solo le actualiza el nombre."""
    biblioteca.setdefault("materias", [])
    for m in biblioteca["materias"]:
        if m.get("nombre") == materia:
            break
    else:
        m = {"nombre": materia, "expandida": True, "carpetas": []}
        biblioteca["materias"].append(m)

    m.setdefault("carpetas", [])
    for c in m["carpetas"]:
        if c.get("nombre") == carpeta:
            break
    else:
        c = {"nombre": carpeta, "expandida": True, "papers": []}
        m["carpetas"].append(c)

    c.setdefault("papers", [])
    for paper in c["papers"]:
        if paper.get("ruta") == ruta:
            paper["nombre"] = nombre
            return
    c["papers"].append({"nombre": nombre, "ruta": ruta})
