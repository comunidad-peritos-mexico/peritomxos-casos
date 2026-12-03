"""Integridad: cálculo de hashes de archivos y bitácora encadenada.

- SHA-256 y SHA-512 son los algoritmos principales. MD5 y SHA-1 se calculan solo
  por compatibilidad con formatos oficiales (Anexo 11, Apéndice C) y herramientas
  antiguas; tienen colisiones conocidas y no deben usarse solos.
- Cada registro de la bitácora incluye el hash del registro anterior. Si alguien
  modifica o borra un registro, la cadena deja de verificar. Esto DETECTA
  alteraciones; no las impide ni hace la bitácora «inalterable».
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping

BLOQUE = 4 * 1024 * 1024  # 4 MiB
ALGORITMOS = ("md5", "sha1", "sha256", "sha512")
GENESIS = "0" * 64


@dataclass(frozen=True)
class ResultadoHash:
    archivo: str
    tamano: int
    md5: str
    sha1: str
    sha256: str
    sha512: str


def hash_archivo(ruta: str | Path, avance: Callable[[int, int], None] | None = None) -> ResultadoHash:
    """Calcula MD5, SHA-1, SHA-256 y SHA-512 leyendo el archivo una sola vez.

    Solo LEE el archivo (modo 'rb'); nunca lo modifica. `avance(leidos, total)`
    permite mostrar una barra de progreso en archivos grandes (imágenes forenses).
    """
    ruta = Path(ruta)
    total = ruta.stat().st_size
    hs = {a: hashlib.new(a) for a in ALGORITMOS}
    leidos = 0
    with ruta.open("rb") as f:
        while bloque := f.read(BLOQUE):
            for h in hs.values():
                h.update(bloque)
            leidos += len(bloque)
            if avance:
                avance(leidos, total)
    return ResultadoHash(str(ruta), total, *(hs[a].hexdigest() for a in ALGORITMOS))


def hash_bytes(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def forma_canonica(registro: Mapping[str, object]) -> bytes:
    """Representación estable de un registro para encadenarlo (JSON ordenado, UTF-8)."""
    return json.dumps(registro, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def hash_encadenado(hash_anterior: str, registro: Mapping[str, object]) -> str:
    return hashlib.sha256(hash_anterior.encode("ascii") + forma_canonica(registro)).hexdigest()


@dataclass(frozen=True)
class ResultadoCadena:
    valida: bool
    registros: int
    primer_error: int | None  # id del primer registro que no verifica
    motivo: str


def verificar_cadena(filas: Iterable[Mapping[str, object]], campos: tuple[str, ...]) -> ResultadoCadena:
    """Verifica una cadena de registros ordenados por id.

    Cada fila debe tener 'id', 'hash_anterior', 'hash_registro' y los `campos`
    que se encadenaron.
    """
    anterior = GENESIS
    n = 0
    for fila in filas:
        n += 1
        if fila["hash_anterior"] != anterior:
            return ResultadoCadena(False, n, int(fila["id"]), "el registro no enlaza con el anterior (¿se borró o reordenó un registro?)")
        esperado = hash_encadenado(anterior, {c: fila[c] for c in campos})
        if fila["hash_registro"] != esperado:
            return ResultadoCadena(False, n, int(fila["id"]), "el contenido del registro fue modificado")
        anterior = str(fila["hash_registro"])
    return ResultadoCadena(True, n, None, "cadena íntegra")
