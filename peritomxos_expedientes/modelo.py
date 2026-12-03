"""Modelo de datos y reglas de PeritoMXOS Expedientes (sin interfaz gráfica).

Fundamento (ver docs/MARCO-NORMATIVO.md de PeritoMXOS):
  - CNPP art. 227 y 228: cadena de custodia y responsables → registro de cada
    persona que tiene contacto con el indicio; las alteraciones se anotan, no se ocultan.
  - CNPP art. 251, 252 y 291: legalidad del acto de investigación; la extracción
    de contenido de dispositivos requiere orden judicial o consentimiento del titular.
  - CNPP art. 273: acceso del perito a los indicios (movimiento «acceso»).
  - CNPP art. 274: peritaje irreproducible → registro de notificación a la defensa.
  - CNPP art. 369: título oficial / idoneidad del perito.
  - Anexo 11 «Evidencia Digital», Apéndice A: campos del Registro de Cadena de Custodia.

Reglas de integridad de los datos:
  - Movimientos de custodia, hashes y bitácora son de SOLO AGREGAR: la base de datos
    rechaza modificarlos o borrarlos (disparadores). Una corrección es un registro nuevo.
  - La bitácora de cada expediente está encadenada por SHA-256 (ver integridad.py).
"""
from __future__ import annotations

import getpass
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .integridad import GENESIS, ResultadoCadena, ResultadoHash, hash_encadenado, verificar_cadena

# ------------------------------------------------------------------ catálogos
ESTADOS = ("recibido", "en_analisis", "dictaminado", "entregado", "concluido")
ESTADOS_TEXTO = {
    "recibido": "Recibido", "en_analisis": "En análisis", "dictaminado": "Dictaminado",
    "entregado": "Entregado", "concluido": "Concluido",
}
TIPOS_ACTO = {
    "sin_control": "Sin control judicial (CNPP art. 251)",
    "con_control": "Con control judicial (CNPP art. 252)",
    "particular": "Peritaje particular / otra materia",
}
INICIO_CC = {"localizacion": "Localización", "descubrimiento": "Descubrimiento", "aportacion": "Aportación"}
DOCUMENTACION = ("escrito", "fotografico", "otro")
RECOLECCION = ("manual", "instrumental")
EMBALAJE = ("bolsa", "caja", "recipiente")
TRASLADO = ("terrestre", "aereo")
MOMENTOS_HASH = {
    "recepcion": "Recepción del indicio",
    "adquisicion": "Adquisición (imagen forense)",
    "verificacion": "Verificación de la copia de trabajo",
    "final": "Verificación final (al concluir)",
}
TIPOS_MOVIMIENTO = {
    "entrega": "Entrega", "recepcion": "Recepción", "acceso": "Acceso del perito (CNPP 273)",
    "salida_temporal": "Salida temporal", "reingreso": "Reingreso", "salida_definitiva": "Salida definitiva",
}
SUBCARPETAS = ("Evidencias originales", "Copias de trabajo", "Imágenes forenses", "Cadena de custodia",
               "Metadatos", "Fotografías", "Videograbaciones", "Registros técnicos", "Dictámenes")

CAMPOS_BITACORA = ("expediente_id", "fecha_hora", "usuario", "accion", "detalle")


class ErrorExpediente(Exception):
    """Error de validación con mensaje para el usuario."""


def ahora() -> str:
    """Fecha y hora local con zona horaria, en formato ISO 8601 (24 h)."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def dir_datos() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    return base / "peritomxos-expedientes"


def dir_expedientes() -> Path:
    return Path(os.environ.get("PERITOMXOS_EXPEDIENTES", Path.home() / "Expedientes"))


ESQUEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS perito (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    nombre TEXT NOT NULL DEFAULT '',
    cedula TEXT NOT NULL DEFAULT '',
    especialidad TEXT NOT NULL DEFAULT 'Informática forense',
    certificaciones TEXT NOT NULL DEFAULT '',
    institucion TEXT NOT NULL DEFAULT '',
    cargo TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS expedientes (
    id INTEGER PRIMARY KEY,
    folio_interno TEXT NOT NULL UNIQUE,
    numero TEXT NOT NULL DEFAULT '',
    carpeta_investigacion TEXT NOT NULL DEFAULT '',
    autoridad TEXT NOT NULL DEFAULT '',
    materia TEXT NOT NULL DEFAULT 'Informática forense',
    fecha_solicitud TEXT NOT NULL DEFAULT '',
    objetivo TEXT NOT NULL DEFAULT '',
    preguntas TEXT NOT NULL DEFAULT '',
    tipo_acto TEXT NOT NULL DEFAULT 'sin_control' CHECK (tipo_acto IN ('sin_control','con_control','particular')),
    fundamento TEXT NOT NULL DEFAULT '',
    orden_judicial TEXT NOT NULL DEFAULT '',
    consentimiento TEXT NOT NULL DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'recibido' CHECK (estado IN ('recibido','en_analisis','dictaminado','entregado','concluido')),
    resultados TEXT NOT NULL DEFAULT '',
    interpretacion TEXT NOT NULL DEFAULT '',
    conclusiones TEXT NOT NULL DEFAULT '',
    limitaciones TEXT NOT NULL DEFAULT '',
    observaciones TEXT NOT NULL DEFAULT '',
    carpeta TEXT NOT NULL DEFAULT '',
    creado_en TEXT NOT NULL,
    actualizado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS indicios (
    id INTEGER PRIMARY KEY,
    expediente_id INTEGER NOT NULL REFERENCES expedientes(id),
    identificador TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT '',
    descripcion TEXT NOT NULL DEFAULT '',
    marca TEXT NOT NULL DEFAULT '',
    modelo TEXT NOT NULL DEFAULT '',
    serie TEXT NOT NULL DEFAULT '',
    imei TEXT NOT NULL DEFAULT '',
    estado_original TEXT NOT NULL DEFAULT '',
    inicio TEXT NOT NULL DEFAULT 'aportacion' CHECK (inicio IN ('localizacion','descubrimiento','aportacion')),
    origen TEXT NOT NULL DEFAULT '',
    direccion_electronica TEXT NOT NULL DEFAULT '',
    lugar TEXT NOT NULL DEFAULT '',
    fecha_hora_recoleccion TEXT NOT NULL DEFAULT '',
    documentacion TEXT NOT NULL DEFAULT '',
    recoleccion TEXT NOT NULL DEFAULT '',
    embalaje TEXT NOT NULL DEFAULT '',
    traslado TEXT NOT NULL DEFAULT '',
    irreproducible INTEGER NOT NULL DEFAULT 0,
    hash_no_aplica TEXT NOT NULL DEFAULT '',
    notificacion_defensa TEXT NOT NULL DEFAULT '',
    creado_en TEXT NOT NULL,
    UNIQUE (expediente_id, identificador)
);

CREATE TABLE IF NOT EXISTS hashes (
    id INTEGER PRIMARY KEY,
    indicio_id INTEGER NOT NULL REFERENCES indicios(id),
    momento TEXT NOT NULL CHECK (momento IN ('recepcion','adquisicion','verificacion','final')),
    archivo TEXT NOT NULL,
    tamano INTEGER NOT NULL,
    md5 TEXT NOT NULL, sha1 TEXT NOT NULL, sha256 TEXT NOT NULL, sha512 TEXT NOT NULL,
    herramienta TEXT NOT NULL DEFAULT '',
    calculado_en TEXT NOT NULL,
    usuario TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS movimientos (
    id INTEGER PRIMARY KEY,
    indicio_id INTEGER NOT NULL REFERENCES indicios(id),
    fecha_hora TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('entrega','recepcion','acceso','salida_temporal','reingreso','salida_definitiva')),
    nombre TEXT NOT NULL,
    institucion TEXT NOT NULL DEFAULT '',
    cargo TEXT NOT NULL DEFAULT '',
    proposito TEXT NOT NULL DEFAULT '',
    observaciones TEXT NOT NULL DEFAULT '',
    registrado_en TEXT NOT NULL,
    usuario TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bitacora (
    id INTEGER PRIMARY KEY,
    expediente_id INTEGER NOT NULL REFERENCES expedientes(id),
    fecha_hora TEXT NOT NULL,
    usuario TEXT NOT NULL,
    accion TEXT NOT NULL,
    detalle TEXT NOT NULL DEFAULT '',
    hash_anterior TEXT NOT NULL,
    hash_registro TEXT NOT NULL
);

-- Solo agregar: hashes, movimientos y bitácora no se modifican ni se borran
CREATE TRIGGER IF NOT EXISTS hashes_sin_cambios BEFORE UPDATE ON hashes
BEGIN SELECT RAISE(ABORT, 'los hashes registrados no se modifican'); END;
CREATE TRIGGER IF NOT EXISTS hashes_sin_borrar BEFORE DELETE ON hashes
BEGIN SELECT RAISE(ABORT, 'los hashes registrados no se borran'); END;
CREATE TRIGGER IF NOT EXISTS movimientos_sin_cambios BEFORE UPDATE ON movimientos
BEGIN SELECT RAISE(ABORT, 'los movimientos de custodia no se modifican: registre una corrección'); END;
CREATE TRIGGER IF NOT EXISTS movimientos_sin_borrar BEFORE DELETE ON movimientos
BEGIN SELECT RAISE(ABORT, 'los movimientos de custodia no se borran'); END;
CREATE TRIGGER IF NOT EXISTS bitacora_sin_cambios BEFORE UPDATE ON bitacora
BEGIN SELECT RAISE(ABORT, 'la bitácora no se modifica'); END;
CREATE TRIGGER IF NOT EXISTS bitacora_sin_borrar BEFORE DELETE ON bitacora
BEGIN SELECT RAISE(ABORT, 'la bitácora no se borra'); END;
CREATE TRIGGER IF NOT EXISTS indicios_sin_borrar BEFORE DELETE ON indicios
BEGIN SELECT RAISE(ABORT, 'los indicios no se borran: anote la circunstancia en observaciones'); END;
CREATE TRIGGER IF NOT EXISTS expedientes_sin_borrar BEFORE DELETE ON expedientes
BEGIN SELECT RAISE(ABORT, 'los expedientes no se borran'); END;

CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
INSERT OR IGNORE INTO meta VALUES ('version_esquema', '1');
INSERT OR IGNORE INTO perito (id) VALUES (1);
"""

CAMPOS_EXPEDIENTE_EDITABLES = (
    "numero", "carpeta_investigacion", "autoridad", "materia", "fecha_solicitud", "objetivo", "preguntas",
    "tipo_acto", "fundamento", "orden_judicial", "consentimiento", "estado", "resultados", "interpretacion",
    "conclusiones", "limitaciones", "observaciones",
)
CAMPOS_INDICIO = (
    "tipo", "descripcion", "marca", "modelo", "serie", "imei", "estado_original", "inicio", "origen",
    "direccion_electronica", "lugar", "fecha_hora_recoleccion", "documentacion", "recoleccion", "embalaje",
    "traslado", "irreproducible", "notificacion_defensa",
)
CAMPOS_PERITO = ("nombre", "cedula", "especialidad", "certificaciones", "institucion", "cargo")


@dataclass
class Aviso:
    nivel: str  # 'error' | 'advertencia' | 'info'
    texto: str


@dataclass
class EtapaVerificacion:
    clave: str
    nombre: str
    estado: str  # 'hecho' | 'pendiente' | 'atencion'
    detalle: str = ""


class Base:
    """Acceso a la base de datos de expedientes."""

    def __init__(self, ruta: str | Path | None = None, carpeta_expedientes: str | Path | None = None):
        self.ruta = Path(ruta) if ruta else dir_datos() / "expedientes.db"
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.carpeta_expedientes = Path(carpeta_expedientes) if carpeta_expedientes else dir_expedientes()
        self.con = sqlite3.connect(self.ruta)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(ESQUEMA)
        self.con.execute("PRAGMA journal_mode = WAL")
        self.con.commit()
        try:
            os.chmod(self.ruta, 0o600)  # datos de expedientes: solo el usuario
        except OSError:
            pass

    def cerrar(self) -> None:
        self.con.close()

    # ------------------------------------------------------------- usuario y perito
    @staticmethod
    def usuario() -> str:
        return getpass.getuser()

    def perito(self) -> dict[str, Any]:
        return dict(self.con.execute("SELECT * FROM perito WHERE id = 1").fetchone())

    def guardar_perito(self, datos: dict[str, Any]) -> None:
        valores = {k: str(datos.get(k, "")).strip() for k in CAMPOS_PERITO}
        self.con.execute(
            f"UPDATE perito SET {', '.join(f'{k} = ?' for k in valores)} WHERE id = 1", tuple(valores.values()))
        self.con.commit()

    # ------------------------------------------------------------- bitácora
    def registrar(self, expediente_id: int, accion: str, detalle: str = "") -> int:
        ultimo = self.con.execute(
            "SELECT hash_registro FROM bitacora WHERE expediente_id = ? ORDER BY id DESC LIMIT 1",
            (expediente_id,)).fetchone()
        anterior = ultimo["hash_registro"] if ultimo else GENESIS
        registro = {"expediente_id": expediente_id, "fecha_hora": ahora(), "usuario": self.usuario(),
                    "accion": accion, "detalle": detalle}
        h = hash_encadenado(anterior, registro)
        cur = self.con.execute(
            "INSERT INTO bitacora (expediente_id, fecha_hora, usuario, accion, detalle, hash_anterior, hash_registro)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (expediente_id, registro["fecha_hora"], registro["usuario"], accion, detalle, anterior, h))
        return int(cur.lastrowid)

    def bitacora(self, expediente_id: int) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(
            "SELECT * FROM bitacora WHERE expediente_id = ? ORDER BY id", (expediente_id,))]

    def verificar_bitacora(self, expediente_id: int) -> ResultadoCadena:
        return verificar_cadena(self.bitacora(expediente_id), CAMPOS_BITACORA)

    # ------------------------------------------------------------- expedientes
    def crear_expediente(self, folio_interno: str, **datos: Any) -> int:
        folio = folio_interno.strip()
        if not folio:
            raise ErrorExpediente("El folio interno es obligatorio.")
        if not re.fullmatch(r"[\w.\-/ ]{1,60}", folio):
            raise ErrorExpediente("El folio interno solo admite letras, números, espacios, «-», «.», «_» y «/».")
        if ".." in folio or folio.startswith(("/", ".")):
            raise ErrorExpediente("El folio interno no puede contener «..» ni empezar con «/» o «.».")
        if self.con.execute("SELECT 1 FROM expedientes WHERE folio_interno = ?", (folio,)).fetchone():
            raise ErrorExpediente(f"Ya existe un expediente con el folio «{folio}».")
        desconocidos = set(datos) - set(CAMPOS_EXPEDIENTE_EDITABLES)
        if desconocidos:
            raise ErrorExpediente(f"Campos desconocidos: {', '.join(sorted(desconocidos))}")
        self._validar_valores_expediente(datos)
        momento = ahora()
        carpeta = self._crear_carpeta(folio)
        campos = {k: str(v).strip() for k, v in datos.items()}
        columnas = ["folio_interno", "carpeta", "creado_en", "actualizado_en", *campos]
        valores = [folio, str(carpeta), momento, momento, *campos.values()]
        with self.con:
            cur = self.con.execute(
                f"INSERT INTO expedientes ({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))})", valores)
            eid = int(cur.lastrowid)
            self.registrar(eid, "EXPEDIENTE_CREADO", f"folio={folio}; carpeta={carpeta}")
        return eid

    def _crear_carpeta(self, folio: str) -> Path:
        nombre = re.sub(r"[^\w.\- ]", "_", folio).strip() or "expediente"
        carpeta = self.carpeta_expedientes / nombre
        for sub in SUBCARPETAS:
            (carpeta / sub).mkdir(parents=True, exist_ok=True)
        return carpeta

    @staticmethod
    def _validar_valores_expediente(datos: dict[str, Any]) -> None:
        if "estado" in datos and datos["estado"] not in ESTADOS:
            raise ErrorExpediente(f"Estado no válido: {datos['estado']}")
        if "tipo_acto" in datos and datos["tipo_acto"] not in TIPOS_ACTO:
            raise ErrorExpediente(f"Tipo de acto no válido: {datos['tipo_acto']}")

    def actualizar_expediente(self, expediente_id: int, **cambios: Any) -> list[str]:
        """Actualiza campos y registra en la bitácora qué cambió (valor anterior → nuevo)."""
        actual = self.expediente(expediente_id)
        desconocidos = set(cambios) - set(CAMPOS_EXPEDIENTE_EDITABLES)
        if desconocidos:
            raise ErrorExpediente(f"Campos no editables: {', '.join(sorted(desconocidos))}")
        self._validar_valores_expediente(cambios)
        modificados = {k: str(v).strip() for k, v in cambios.items() if str(v).strip() != actual[k]}
        if not modificados:
            return []
        with self.con:
            self.con.execute(
                f"UPDATE expedientes SET {', '.join(f'{k} = ?' for k in modificados)}, actualizado_en = ? WHERE id = ?",
                (*modificados.values(), ahora(), expediente_id))
            for k, v in modificados.items():
                anterior = actual[k] if len(actual[k]) <= 200 else actual[k][:200] + "…"
                nuevo = v if len(v) <= 200 else v[:200] + "…"
                self.registrar(expediente_id, "CAMPO_MODIFICADO", f"{k}: «{anterior}» → «{nuevo}»")
        return list(modificados)

    def expediente(self, expediente_id: int) -> dict[str, Any]:
        fila = self.con.execute("SELECT * FROM expedientes WHERE id = ?", (expediente_id,)).fetchone()
        if not fila:
            raise ErrorExpediente(f"No existe el expediente {expediente_id}.")
        return dict(fila)

    def expedientes(self, buscar: str = "", estado: str = "") -> list[dict[str, Any]]:
        sql = "SELECT * FROM expedientes WHERE 1=1"
        args: list[Any] = []
        if buscar.strip():
            sql += (" AND (folio_interno LIKE ? OR numero LIKE ? OR carpeta_investigacion LIKE ?"
                    " OR autoridad LIKE ? OR objetivo LIKE ?)")
            args += [f"%{buscar.strip()}%"] * 5
        if estado:
            sql += " AND estado = ?"
            args.append(estado)
        sql += " ORDER BY actualizado_en DESC"
        return [dict(r) for r in self.con.execute(sql, args)]

    # ------------------------------------------------------------- indicios
    def siguiente_identificador(self, expediente_id: int) -> str:
        """Identificador único y sucesivo dentro del expediente (Anexo 11, D.a): I-001, I-002…"""
        n = self.con.execute("SELECT COUNT(*) FROM indicios WHERE expediente_id = ?", (expediente_id,)).fetchone()[0]
        return f"I-{n + 1:03d}"

    def agregar_indicio(self, expediente_id: int, **datos: Any) -> int:
        self.expediente(expediente_id)
        desconocidos = set(datos) - set(CAMPOS_INDICIO)
        if desconocidos:
            raise ErrorExpediente(f"Campos desconocidos: {', '.join(sorted(desconocidos))}")
        if datos.get("inicio", "aportacion") not in INICIO_CC:
            raise ErrorExpediente("El inicio de la cadena debe ser localización, descubrimiento o aportación.")
        if not str(datos.get("descripcion", "")).strip() and not str(datos.get("tipo", "")).strip():
            raise ErrorExpediente("Indique al menos el tipo o la descripción del indicio.")
        campos = {k: (int(bool(v)) if k == "irreproducible" else str(v).strip()) for k, v in datos.items()}
        ident = self.siguiente_identificador(expediente_id)
        columnas = ["expediente_id", "identificador", "creado_en", *campos]
        with self.con:
            cur = self.con.execute(
                f"INSERT INTO indicios ({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))})",
                (expediente_id, ident, ahora(), *campos.values()))
            iid = int(cur.lastrowid)
            resumen = "; ".join(f"{k}={campos[k]}" for k in ("tipo", "marca", "modelo", "serie", "imei") if campos.get(k))
            self.registrar(expediente_id, "INDICIO_REGISTRADO", f"{ident}: {resumen}")
            self.con.execute("UPDATE expedientes SET actualizado_en = ? WHERE id = ?", (ahora(), expediente_id))
        return iid

    def indicio(self, indicio_id: int) -> dict[str, Any]:
        fila = self.con.execute("SELECT * FROM indicios WHERE id = ?", (indicio_id,)).fetchone()
        if not fila:
            raise ErrorExpediente(f"No existe el indicio {indicio_id}.")
        return dict(fila)

    def indicios(self, expediente_id: int) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(
            "SELECT * FROM indicios WHERE expediente_id = ? ORDER BY id", (expediente_id,))]

    def marcar_hash_no_aplica(self, indicio_id: int, motivo: str) -> None:
        """La evidencia no tiene copia digital que «huellar» (p. ej. documento impreso). Queda en la bitácora."""
        ind = self.indicio(indicio_id)
        motivo = motivo.strip()
        if not motivo:
            raise ErrorExpediente("Explique por qué no aplica la huella digital (p. ej. «documento impreso»).")
        with self.con:
            self.con.execute("UPDATE indicios SET hash_no_aplica = ? WHERE id = ?", (motivo, indicio_id))
            self.registrar(ind["expediente_id"], "HASH_NO_APLICA", f"{ind['identificador']}: {motivo}")

    def registrar_notificacion_defensa(self, indicio_id: int, texto: str) -> None:
        """CNPP art. 274: deja constancia de la notificación a la defensa (peritaje irreproducible)."""
        ind = self.indicio(indicio_id)
        texto = texto.strip()
        if not texto:
            raise ErrorExpediente("Describa la notificación a la defensa (fecha, medio, a quién).")
        with self.con:
            self.con.execute("UPDATE indicios SET irreproducible = 1, notificacion_defensa = ? WHERE id = ?",
                             (texto, indicio_id))
            self.registrar(ind["expediente_id"], "NOTIFICACION_DEFENSA", f"{ind['identificador']}: {texto}")

    # ------------------------------------------------------------- hashes
    def registrar_hash(self, indicio_id: int, momento: str, resultado: ResultadoHash, herramienta: str = "") -> int:
        if momento not in MOMENTOS_HASH:
            raise ErrorExpediente(f"Momento de hash no válido: {momento}")
        ind = self.indicio(indicio_id)
        with self.con:
            cur = self.con.execute(
                "INSERT INTO hashes (indicio_id, momento, archivo, tamano, md5, sha1, sha256, sha512, herramienta,"
                " calculado_en, usuario) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (indicio_id, momento, resultado.archivo, resultado.tamano, resultado.md5, resultado.sha1,
                 resultado.sha256, resultado.sha512, herramienta, ahora(), self.usuario()))
            self.registrar(ind["expediente_id"], "HASH_CALCULADO",
                           f"{ind['identificador']} [{momento}] {Path(resultado.archivo).name} "
                           f"({resultado.tamano} bytes) SHA-256={resultado.sha256}")
        return int(cur.lastrowid)

    def hashes(self, indicio_id: int) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(
            "SELECT * FROM hashes WHERE indicio_id = ? ORDER BY id", (indicio_id,))]

    def comparar_integridad(self, indicio_id: int) -> Aviso:
        """Compara el primer SHA-256 registrado con el último (p. ej. recepción vs. final)."""
        hs = self.hashes(indicio_id)
        if len(hs) < 2:
            return Aviso("info", "Se necesitan al menos dos cálculos de hash para comparar.")
        primero, ultimo = hs[0], hs[-1]
        if primero["sha256"] == ultimo["sha256"] and primero["sha512"] == ultimo["sha512"]:
            return Aviso("info", f"Íntegro: el SHA-256 y SHA-512 de «{MOMENTOS_HASH[ultimo['momento']]}» coinciden "
                                 f"con «{MOMENTOS_HASH[primero['momento']]}».")
        return Aviso("error", f"NO coincide: el hash de «{MOMENTOS_HASH[ultimo['momento']]}» es distinto al de "
                              f"«{MOMENTOS_HASH[primero['momento']]}». Anote la circunstancia (CNPP art. 228).")

    # ------------------------------------------------------------- cadena de custodia
    def registrar_movimiento(self, indicio_id: int, tipo: str, nombre: str, institucion: str = "", cargo: str = "",
                             proposito: str = "", observaciones: str = "", fecha_hora: str = "") -> int:
        if tipo not in TIPOS_MOVIMIENTO:
            raise ErrorExpediente(f"Tipo de movimiento no válido: {tipo}")
        if not nombre.strip():
            raise ErrorExpediente("El nombre de la persona es obligatorio (CNPP art. 227).")
        ind = self.indicio(indicio_id)
        fh = fecha_hora.strip() or ahora()
        with self.con:
            cur = self.con.execute(
                "INSERT INTO movimientos (indicio_id, fecha_hora, tipo, nombre, institucion, cargo, proposito,"
                " observaciones, registrado_en, usuario) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (indicio_id, fh, tipo, nombre.strip(), institucion.strip(), cargo.strip(), proposito.strip(),
                 observaciones.strip(), ahora(), self.usuario()))
            detalle = f"{ind['identificador']} {TIPOS_MOVIMIENTO[tipo]} · {nombre.strip()} ({institucion.strip()}) · {fh}"
            if observaciones.strip():
                detalle += f" · OBSERVACIONES: {observaciones.strip()}"
            self.registrar(ind["expediente_id"], "CUSTODIA", detalle)
        return int(cur.lastrowid)

    def movimientos(self, indicio_id: int) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(
            "SELECT * FROM movimientos WHERE indicio_id = ? ORDER BY fecha_hora, id", (indicio_id,))]

    # ------------------------------------------------------------- reglas
    def avisos_legalidad(self, expediente_id: int) -> list[Aviso]:
        """Comprueba el fundamento del acto de investigación (CNPP 251, 252, 291)."""
        e = self.expediente(expediente_id)
        avisos: list[Aviso] = []
        if not e["preguntas"].strip():
            avisos.append(Aviso("advertencia", "Falta el planteamiento del problema (preguntas textuales de la autoridad)."))
        if e["tipo_acto"] == "con_control" and not e["orden_judicial"].strip():
            avisos.append(Aviso("error", "Acto con control judicial (CNPP art. 252) sin número de orden judicial registrado."))
        if e["tipo_acto"] == "sin_control" and not e["consentimiento"].strip() and not e["orden_judicial"].strip():
            avisos.append(Aviso("advertencia",
                                "Para EXTRAER CONTENIDO de un dispositivo (comunicaciones, archivos, nube) se requiere "
                                "orden judicial (CNPP art. 291) o consentimiento por escrito del titular. "
                                "Registre uno de los dos antes de la extracción."))
        for ind in self.indicios(expediente_id):
            if ind["irreproducible"] and not ind["notificacion_defensa"].strip():
                avisos.append(Aviso("error", f"{ind['identificador']}: peritaje irreproducible sin constancia de "
                                             "notificación a la defensa (CNPP art. 274)."))
        perito = self.perito()
        if not perito["nombre"] or not perito["cedula"]:
            avisos.append(Aviso("advertencia", "Complete el perfil del perito: nombre y cédula (CNPP art. 369)."))
        return avisos

    def puede_extraer_contenido(self, expediente_id: int) -> bool:
        e = self.expediente(expediente_id)
        return bool(e["orden_judicial"].strip() or e["consentimiento"].strip())

    def lista_verificacion(self, expediente_id: int) -> list[EtapaVerificacion]:
        """Etapas del Anexo 11 (A–H) con su estado según lo registrado. No declara «cumplimiento»."""
        e = self.expediente(expediente_id)
        inds = self.indicios(expediente_id)
        etapas: list[EtapaVerificacion] = []

        def etapa(clave: str, nombre: str, hecho: bool, detalle: str = "", atencion: bool = False) -> None:
            estado = "atencion" if atencion else ("hecho" if hecho else "pendiente")
            etapas.append(EtapaVerificacion(clave, nombre, estado, detalle))

        etapa("A", "Evaluación inicial y legalidad", bool(e["preguntas"].strip()) and
              not any(a.nivel == "error" for a in self.avisos_legalidad(expediente_id)),
              TIPOS_ACTO[e["tipo_acto"]],
              atencion=any(a.nivel == "error" for a in self.avisos_legalidad(expediente_id)))
        etapa("C", "Inicio de cadena (localización/descubrimiento/aportación)", bool(inds),
              f"{len(inds)} indicio(s) registrado(s)")
        sin_doc = [i["identificador"] for i in inds if not i["documentacion"]]
        etapa("D", "Procesamiento: identificación, documentación, embalaje", bool(inds) and not sin_doc,
              ("Sin documentación: " + ", ".join(sin_doc)) if sin_doc else "")
        sin_mov = [i["identificador"] for i in inds if not self.movimientos(i["id"])]
        etapa("E", "Traslado / continuidad y trazabilidad", bool(inds) and not sin_mov,
              ("Sin movimientos de custodia: " + ", ".join(sin_mov)) if sin_mov else "")
        sin_hash = [i["identificador"] for i in inds if not self.hashes(i["id"]) and not i.get("hash_no_aplica")]
        no_coinciden = [i["identificador"] for i in inds if self.comparar_integridad(i["id"]).nivel == "error"]
        etapa("F", "Análisis con hash de integridad", bool(inds) and not sin_hash and not no_coinciden,
              ("Hash distinto: " + ", ".join(no_coinciden)) if no_coinciden else
              (("Sin hash: " + ", ".join(sin_hash)) if sin_hash else ""), atencion=bool(no_coinciden))
        etapa("F2", "Dictamen: conclusiones por cada pregunta", bool(e["conclusiones"].strip()))
        definitivos = [i for i in inds if any(m["tipo"] == "salida_definitiva" for m in self.movimientos(i["id"]))]
        etapa("G", "Almacenamiento / salida definitiva", bool(inds) and len(definitivos) == len(inds),
              f"{len(definitivos)} de {len(inds)} con salida definitiva")
        cadena = self.verificar_bitacora(expediente_id)
        etapa("B", "Bitácora encadenada íntegra", cadena.valida, cadena.motivo, atencion=not cadena.valida)
        return etapas


def abrir(ruta: str | Path | None = None, carpeta_expedientes: str | Path | None = None) -> Base:
    return Base(ruta, carpeta_expedientes)


def filas_a_texto(filas: Iterable[dict[str, Any]]) -> str:
    return "\n".join(", ".join(f"{k}={v}" for k, v in f.items()) for f in filas)
