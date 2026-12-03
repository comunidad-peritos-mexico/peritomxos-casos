"""Administración de casos: clientes, abogados, agenda, notas de seguimiento,
honorarios, tablero y avance del caso.

Se apoya en las tablas de modelo.py (expedientes, indicios, bitácora) y añade las
tablas administrativas. Compatible en campos con el sistema web «Casos Forenses»
de la Comunidad (folio, especialidad, materia, prioridad, fechas clave, honorarios).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .integridad import ResultadoHash
from .modelo import Base, ErrorExpediente, ahora

ESQUEMA_ADMIN = """
CREATE TABLE IF NOT EXISTS clientes (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'persona',
    telefono TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    notas TEXT NOT NULL DEFAULT '',
    creado_en TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS abogados (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    cedula TEXT NOT NULL DEFAULT '',
    despacho TEXT NOT NULL DEFAULT '',
    telefono TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    notas TEXT NOT NULL DEFAULT '',
    creado_en TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notas (
    id INTEGER PRIMARY KEY,
    expediente_id INTEGER NOT NULL REFERENCES expedientes(id),
    fecha_hora TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'nota',
    texto TEXT NOT NULL,
    usuario TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS eventos (
    id INTEGER PRIMARY KEY,
    expediente_id INTEGER REFERENCES expedientes(id),
    fecha TEXT NOT NULL,
    hora TEXT NOT NULL DEFAULT '',
    tipo TEXT NOT NULL DEFAULT 'otro',
    lugar TEXT NOT NULL DEFAULT '',
    nota TEXT NOT NULL DEFAULT '',
    completado INTEGER NOT NULL DEFAULT 0,
    creado_en TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pagos (
    id INTEGER PRIMARY KEY,
    expediente_id INTEGER NOT NULL REFERENCES expedientes(id),
    fecha TEXT NOT NULL,
    monto REAL NOT NULL,
    concepto TEXT NOT NULL DEFAULT '',
    forma TEXT NOT NULL DEFAULT '',
    registrado_en TEXT NOT NULL,
    usuario TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS notas_sin_cambios BEFORE UPDATE ON notas
BEGIN SELECT RAISE(ABORT, 'las notas de seguimiento no se modifican: agregue una nota nueva'); END;
CREATE TRIGGER IF NOT EXISTS notas_sin_borrar BEFORE DELETE ON notas
BEGIN SELECT RAISE(ABORT, 'las notas de seguimiento no se borran'); END;
CREATE TRIGGER IF NOT EXISTS pagos_sin_cambios BEFORE UPDATE ON pagos
BEGIN SELECT RAISE(ABORT, 'los pagos no se modifican: registre un ajuste'); END;
CREATE TRIGGER IF NOT EXISTS pagos_sin_borrar BEFORE DELETE ON pagos
BEGIN SELECT RAISE(ABORT, 'los pagos no se borran: registre un ajuste'); END;
"""

# Columnas administrativas que se agregan a «expedientes» (compatibles con Casos Forenses)
COLUMNAS_CASO = {
    "titulo": "TEXT NOT NULL DEFAULT ''",
    "especialidad": "TEXT NOT NULL DEFAULT 'Informática forense'",
    "prioridad": "TEXT NOT NULL DEFAULT 'media'",
    "cliente_id": "INTEGER REFERENCES clientes(id)",
    "abogado_id": "INTEGER REFERENCES abogados(id)",
    "contraparte": "TEXT NOT NULL DEFAULT ''",
    "fecha_contratacion": "TEXT NOT NULL DEFAULT ''",
    "fecha_aceptacion_cargo": "TEXT NOT NULL DEFAULT ''",
    "fecha_limite": "TEXT NOT NULL DEFAULT ''",
    "fecha_entrega": "TEXT NOT NULL DEFAULT ''",
    "fecha_audiencia": "TEXT NOT NULL DEFAULT ''",
    "honorarios": "REAL NOT NULL DEFAULT 0",
    "cancelado": "INTEGER NOT NULL DEFAULT 0",
}
CAMPOS_ADMIN_EDITABLES = tuple(COLUMNAS_CASO)

PRIORIDADES = {"alta": "Alta", "media": "Media", "baja": "Baja"}
MATERIAS = ("Penal", "Civil", "Familiar", "Laboral", "Mercantil", "Administrativa", "Informática forense", "Otra")
TIPOS_EVENTO = {"audiencia": "Audiencia", "entrega": "Entrega", "plazo": "Plazo", "reunion": "Reunión",
                "diligencia": "Diligencia", "otro": "Otro"}
TIPOS_NOTA = {"nota": "Nota", "llamada": "Llamada", "correo": "Correo", "acuerdo": "Acuerdo", "estado": "Cambio de estado"}
TIPOS_DISPOSITIVO = ("Teléfono celular", "Memoria USB", "Disco duro", "Unidad SSD", "Computadora portátil",
                     "Computadora de escritorio", "Tarjeta de memoria", "Tableta", "DVR / NVR (videovigilancia)",
                     "Imagen forense (archivo)", "Disco óptico (CD/DVD)", "Correo electrónico / archivos", "Otro")

# Avance del caso (pasos visibles en la ficha)
PASOS = (("recibido", "Recibido"), ("cargo", "Cargo aceptado"), ("analisis", "Análisis"),
         ("dictamen", "Dictamen"), ("entregado", "Entregado"))
ORDEN_ESTADOS = ("recibido", "en_analisis", "dictaminado", "entregado", "concluido")
ACTIVOS = ("recibido", "en_analisis", "dictaminado")


def preparar(base: Base) -> None:
    """Crea las tablas administrativas y agrega las columnas que falten (idempotente)."""
    base.con.executescript(ESQUEMA_ADMIN)
    existentes = {r["name"] for r in base.con.execute("PRAGMA table_info(expedientes)")}
    for col, tipo in COLUMNAS_CASO.items():
        if col not in existentes:
            base.con.execute(f"ALTER TABLE expedientes ADD COLUMN {col} {tipo}")
    if "hash_no_aplica" not in {r["name"] for r in base.con.execute("PRAGMA table_info(indicios)")}:
        base.con.execute("ALTER TABLE indicios ADD COLUMN hash_no_aplica TEXT NOT NULL DEFAULT ''")
    base.con.commit()


def hoy() -> date:
    return date.today()


def a_fecha(texto: str) -> date | None:
    try:
        return date.fromisoformat(texto[:10]) if texto else None
    except ValueError:
        return None


@dataclass
class Tablero:
    activos: int
    vencen_semana: int
    vencidos: int
    audiencias_proximas: int
    por_cobrar: float


class Administracion:
    """Operaciones administrativas sobre una Base ya abierta."""

    def __init__(self, base: Base):
        self.base = base
        preparar(base)

    @property
    def con(self):
        return self.base.con

    # ------------------------------------------------------------- folios y casos
    def siguiente_folio(self, prefijo: str = "PF") -> str:
        anio = hoy().year
        patron = f"{prefijo}-{anio}-%"
        n = self.con.execute("SELECT COUNT(*) FROM expedientes WHERE folio_interno LIKE ?", (patron,)).fetchone()[0]
        while True:
            n += 1
            folio = f"{prefijo}-{anio}-{n:03d}"
            if not self.con.execute("SELECT 1 FROM expedientes WHERE folio_interno = ?", (folio,)).fetchone():
                return folio

    def nuevo_caso(self, titulo: str, folio: str = "", **datos: Any) -> int:
        """Alta rápida: solo el título es obligatorio; el folio se sugiere si viene vacío."""
        if not titulo.strip():
            raise ErrorExpediente("Escriba un título para el caso (p. ej. «Peritaje de teléfono celular»).")
        admin = {k: datos.pop(k) for k in list(datos) if k in CAMPOS_ADMIN_EDITABLES}
        eid = self.base.crear_expediente(folio.strip() or self.siguiente_folio(), **datos)
        self.actualizar_caso(eid, titulo=titulo.strip(), **admin)
        return eid

    def actualizar_caso(self, eid: int, **cambios: Any) -> list[str]:
        """Actualiza campos administrativos y/o del expediente; todo cambio queda en la bitácora."""
        admin = {k: cambios.pop(k) for k in list(cambios) if k in CAMPOS_ADMIN_EDITABLES}
        hechos = self.base.actualizar_expediente(eid, **cambios) if cambios else []
        if admin:
            if "prioridad" in admin and admin["prioridad"] not in PRIORIDADES:
                raise ErrorExpediente(f"Prioridad no válida: {admin['prioridad']}")
            if "honorarios" in admin:
                try:
                    admin["honorarios"] = round(float(admin["honorarios"] or 0), 2)
                except (TypeError, ValueError):
                    raise ErrorExpediente("Los honorarios deben ser un número.") from None
                if admin["honorarios"] < 0:
                    raise ErrorExpediente("Los honorarios no pueden ser negativos.")
            for clave in ("fecha_contratacion", "fecha_aceptacion_cargo", "fecha_limite", "fecha_entrega", "fecha_audiencia"):
                if clave in admin and admin[clave] and a_fecha(str(admin[clave])) is None:
                    raise ErrorExpediente(f"Fecha no válida en {clave}: use AAAA-MM-DD.")
            actual = self.caso(eid)
            modificados = {k: v for k, v in admin.items() if actual.get(k) != v and not (actual.get(k) in (None, "") and v in (None, ""))}
            if modificados:
                with self.con:
                    self.con.execute(
                        f"UPDATE expedientes SET {', '.join(f'{k} = ?' for k in modificados)}, actualizado_en = ? WHERE id = ?",
                        (*modificados.values(), ahora(), eid))
                    for k, v in modificados.items():
                        self.base.registrar(eid, "CAMPO_MODIFICADO", f"{k}: «{actual.get(k) or ''}» → «{v if v is not None else ''}»")
                hechos += list(modificados)
        return hechos

    def caso(self, eid: int) -> dict[str, Any]:
        fila = self.con.execute(
            "SELECT e.*, c.nombre AS cliente, a.nombre AS abogado FROM expedientes e "
            "LEFT JOIN clientes c ON c.id = e.cliente_id LEFT JOIN abogados a ON a.id = e.abogado_id WHERE e.id = ?",
            (eid,)).fetchone()
        if not fila:
            raise ErrorExpediente(f"No existe el caso {eid}.")
        return dict(fila)

    def casos(self, buscar: str = "", filtro: str = "activos") -> list[dict[str, Any]]:
        """filtro: 'activos' | 'todos' | 'vencen' | un estado concreto."""
        sql = ("SELECT e.*, c.nombre AS cliente, a.nombre AS abogado FROM expedientes e "
               "LEFT JOIN clientes c ON c.id = e.cliente_id LEFT JOIN abogados a ON a.id = e.abogado_id WHERE 1=1")
        args: list[Any] = []
        if buscar.strip():
            sql += (" AND (e.folio_interno LIKE ? OR e.titulo LIKE ? OR e.numero LIKE ? OR e.carpeta_investigacion LIKE ?"
                    " OR e.autoridad LIKE ? OR c.nombre LIKE ? OR a.nombre LIKE ?)")
            args += [f"%{buscar.strip()}%"] * 7
        if filtro == "activos":
            sql += f" AND e.cancelado = 0 AND e.estado IN ({','.join('?' * len(ACTIVOS))})"
            args += list(ACTIVOS)
        elif filtro == "vencen":
            sql += (f" AND e.cancelado = 0 AND e.estado IN ({','.join('?' * len(ACTIVOS))})"
                    " AND e.fecha_limite != '' AND e.fecha_limite <= ?")
            args += [*ACTIVOS, (hoy() + timedelta(days=7)).isoformat()]
        elif filtro == "cancelados":
            sql += " AND e.cancelado = 1"
        elif filtro and filtro != "todos":
            sql += " AND e.estado = ?"
            args.append(filtro)
        sql += (" ORDER BY CASE WHEN e.fecha_limite = '' THEN 1 ELSE 0 END, e.fecha_limite,"
                " CASE e.prioridad WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END, e.actualizado_en DESC")
        return [dict(r) for r in self.con.execute(sql, args)]

    def cambiar_estado(self, eid: int, estado: str, nota: str = "") -> None:
        anterior = self.caso(eid)["estado"]
        self.base.actualizar_expediente(eid, estado=estado)
        if estado == "entregado" and not self.caso(eid)["fecha_entrega"]:
            self.actualizar_caso(eid, fecha_entrega=hoy().isoformat())
        from .modelo import ESTADOS_TEXTO
        self.agregar_nota(eid, f"Estado: {ESTADOS_TEXTO.get(anterior, anterior)} → {ESTADOS_TEXTO.get(estado, estado)}"
                          + (f". {nota}" if nota.strip() else ""), "estado")

    def aceptar_cargo(self, eid: int, fecha: str = "") -> None:
        self.actualizar_caso(eid, fecha_aceptacion_cargo=fecha or hoy().isoformat())
        self.agregar_nota(eid, f"Aceptación y protesta del cargo: {fecha or hoy().isoformat()}", "acuerdo")

    # ------------------------------------------------------------- avance
    def avance(self, eid: int) -> list[tuple[str, str, str]]:
        """Pasos del caso: (clave, texto, estado) con estado 'hecho' | 'actual' | 'pendiente'."""
        c = self.caso(eid)
        idx = ORDEN_ESTADOS.index(c["estado"]) if c["estado"] in ORDEN_ESTADOS else 0
        # recibido(0) → en_analisis(1) → dictaminado(2) → entregado(3) → concluido(4)
        hechos = {
            "recibido": True,
            "cargo": bool(c["fecha_aceptacion_cargo"]) or idx >= 2,
            "analisis": idx >= 2,          # el análisis concluye al dictaminar
            "dictamen": idx >= 2,
            "entregado": idx >= 3,
        }
        resultado, actual_marcado = [], False
        for clave, texto in PASOS:
            if hechos[clave]:
                resultado.append((clave, texto, "hecho"))
            elif not actual_marcado:
                resultado.append((clave, texto, "actual"))
                actual_marcado = True
            else:
                resultado.append((clave, texto, "pendiente"))
        return resultado

    # ------------------------------------------------------------- notas de seguimiento
    def agregar_nota(self, eid: int, texto: str, tipo: str = "nota") -> int:
        if not texto.strip():
            raise ErrorExpediente("La nota está vacía.")
        if tipo not in TIPOS_NOTA:
            raise ErrorExpediente(f"Tipo de nota no válido: {tipo}")
        self.base.expediente(eid)
        with self.con:
            cur = self.con.execute("INSERT INTO notas (expediente_id, fecha_hora, tipo, texto, usuario) VALUES (?, ?, ?, ?, ?)",
                                   (eid, ahora(), tipo, texto.strip(), self.base.usuario()))
            self.base.registrar(eid, "NOTA", f"[{TIPOS_NOTA[tipo]}] {texto.strip()[:300]}")
            self.con.execute("UPDATE expedientes SET actualizado_en = ? WHERE id = ?", (ahora(), eid))
        return int(cur.lastrowid)

    def notas(self, eid: int) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute("SELECT * FROM notas WHERE expediente_id = ? ORDER BY id DESC", (eid,))]

    # ------------------------------------------------------------- catálogos
    def guardar_cliente(self, nombre: str, cid: int | None = None, **datos: Any) -> int:
        return self._guardar("clientes", ("tipo", "telefono", "email", "notas"), nombre, cid, datos)

    def guardar_abogado(self, nombre: str, aid: int | None = None, **datos: Any) -> int:
        return self._guardar("abogados", ("cedula", "despacho", "telefono", "email", "notas"), nombre, aid, datos)

    def _guardar(self, tabla: str, campos: tuple[str, ...], nombre: str, rid: int | None, datos: dict[str, Any]) -> int:
        if not nombre.strip():
            raise ErrorExpediente("El nombre es obligatorio.")
        valores = {k: str(datos.get(k, "")).strip() for k in campos}
        with self.con:
            if rid:
                self.con.execute(f"UPDATE {tabla} SET nombre = ?, {', '.join(f'{k} = ?' for k in valores)} WHERE id = ?",
                                 (nombre.strip(), *valores.values(), rid))
                return rid
            cur = self.con.execute(
                f"INSERT INTO {tabla} (nombre, {', '.join(valores)}, creado_en) VALUES (?, {', '.join('?' * len(valores))}, ?)",
                (nombre.strip(), *valores.values(), ahora()))
            return int(cur.lastrowid)

    def clientes(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM expedientes e WHERE e.cliente_id = c.id) AS casos FROM clientes c ORDER BY nombre")]

    def abogados(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(
            "SELECT a.*, (SELECT COUNT(*) FROM expedientes e WHERE e.abogado_id = a.id) AS casos FROM abogados a ORDER BY nombre")]

    # ------------------------------------------------------------- agenda
    def agendar(self, fecha: str, tipo: str = "otro", eid: int | None = None, hora: str = "", lugar: str = "", nota: str = "") -> int:
        if a_fecha(fecha) is None:
            raise ErrorExpediente("Indique la fecha del evento (AAAA-MM-DD).")
        if tipo not in TIPOS_EVENTO:
            raise ErrorExpediente(f"Tipo de evento no válido: {tipo}")
        with self.con:
            cur = self.con.execute(
                "INSERT INTO eventos (expediente_id, fecha, hora, tipo, lugar, nota, creado_en) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (eid, fecha, hora.strip(), tipo, lugar.strip(), nota.strip(), ahora()))
            if eid:
                self.base.registrar(eid, "AGENDA", f"{TIPOS_EVENTO[tipo]} {fecha} {hora} {lugar}".strip())
                if tipo == "audiencia":
                    self.con.execute("UPDATE expedientes SET fecha_audiencia = ? WHERE id = ?", (fecha, eid))
        return int(cur.lastrowid)

    def completar_evento(self, evento_id: int, completado: bool = True) -> None:
        with self.con:
            self.con.execute("UPDATE eventos SET completado = ? WHERE id = ?", (int(completado), evento_id))

    def agenda(self, desde: date | None = None, dias: int = 60, incluir_completados: bool = False,
               eid: int | None = None) -> list[dict[str, Any]]:
        """Eventos de la agenda más las fechas límite de los casos activos."""
        desde = desde or hoy() - timedelta(days=1)
        hasta = desde + timedelta(days=dias)
        sql = ("SELECT ev.*, e.folio_interno, e.titulo FROM eventos ev LEFT JOIN expedientes e ON e.id = ev.expediente_id"
               " WHERE ev.fecha BETWEEN ? AND ?")
        args: list[Any] = [desde.isoformat(), hasta.isoformat()]
        if not incluir_completados:
            sql += " AND ev.completado = 0"
        if eid:
            sql += " AND ev.expediente_id = ?"
            args.append(eid)
        eventos = [dict(r) | {"origen": "evento"} for r in self.con.execute(sql, args)]
        sql2 = (f"SELECT id, folio_interno, titulo, fecha_limite FROM expedientes WHERE cancelado = 0 AND fecha_limite != ''"
                f" AND estado IN ({','.join('?' * len(ACTIVOS))}) AND fecha_limite <= ?")
        args2: list[Any] = [*ACTIVOS, hasta.isoformat()]
        if eid:
            sql2 += " AND id = ?"
            args2.append(eid)
        for c in self.con.execute(sql2, args2):
            eventos.append({"id": None, "expediente_id": c["id"], "fecha": c["fecha_limite"], "hora": "", "tipo": "plazo",
                            "lugar": "", "nota": "Fecha límite de entrega", "completado": 0, "origen": "limite",
                            "folio_interno": c["folio_interno"], "titulo": c["titulo"]})
        return sorted(eventos, key=lambda e: (e["fecha"], e["hora"] or "99:99"))

    # ------------------------------------------------------------- honorarios
    def registrar_pago(self, eid: int, monto: float, concepto: str = "", forma: str = "", fecha: str = "") -> int:
        try:
            monto = round(float(monto), 2)
        except (TypeError, ValueError):
            raise ErrorExpediente("El monto debe ser un número.") from None
        if monto == 0:
            raise ErrorExpediente("El monto no puede ser cero (use un monto negativo para un ajuste).")
        fecha = fecha or hoy().isoformat()
        if a_fecha(fecha) is None:
            raise ErrorExpediente("Fecha de pago no válida (AAAA-MM-DD).")
        with self.con:
            cur = self.con.execute(
                "INSERT INTO pagos (expediente_id, fecha, monto, concepto, forma, registrado_en, usuario) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (eid, fecha, monto, concepto.strip(), forma.strip(), ahora(), self.base.usuario()))
            self.base.registrar(eid, "PAGO", f"{fecha} ${monto:,.2f} {concepto.strip()} {forma.strip()}".strip())
        return int(cur.lastrowid)

    def pagos(self, eid: int) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute("SELECT * FROM pagos WHERE expediente_id = ? ORDER BY fecha, id", (eid,))]

    def saldo(self, eid: int) -> tuple[float, float, float]:
        """(honorarios, pagado, saldo)."""
        c = self.caso(eid)
        pagado = self.con.execute("SELECT COALESCE(SUM(monto), 0) FROM pagos WHERE expediente_id = ?", (eid,)).fetchone()[0]
        return float(c["honorarios"] or 0), round(float(pagado), 2), round(float(c["honorarios"] or 0) - float(pagado), 2)

    def cobranza(self) -> list[dict[str, Any]]:
        filas = []
        for c in self.con.execute("SELECT id FROM expedientes WHERE honorarios > 0 AND cancelado = 0 ORDER BY folio_interno"):
            caso = self.caso(c["id"])
            h, p, s = self.saldo(c["id"])
            filas.append({"id": c["id"], "folio": caso["folio_interno"], "titulo": caso["titulo"], "cliente": caso["cliente"] or "",
                          "honorarios": h, "pagado": p, "saldo": s, "estado": caso["estado"]})
        return filas

    # ------------------------------------------------------------- tablero
    def tablero(self) -> Tablero:
        h = hoy()
        activos = self.casos(filtro="activos")
        vencen = [c for c in activos if (f := a_fecha(c["fecha_limite"])) and h <= f <= h + timedelta(days=7)]
        vencidos = [c for c in activos if (f := a_fecha(c["fecha_limite"])) and f < h]
        audiencias = [e for e in self.agenda(desde=h, dias=30) if e["tipo"] == "audiencia"]
        por_cobrar = round(sum(max(f["saldo"], 0) for f in self.cobranza()), 2)
        return Tablero(len(activos), len(vencen), len(vencidos), len(audiencias), por_cobrar)

    # ------------------------------------------------------------- recibir evidencia (flujo guiado)
    def recibir_evidencia(self, eid: int, entrega_nombre: str, entrega_institucion: str = "",
                          resultado_hash: ResultadoHash | None = None, observaciones: str = "",
                          fecha_hora: str = "", **dispositivo: Any) -> int:
        """Registra en un solo paso: indicio + movimiento «entrega» + «recepción» por el perito + hash.

        Equivale a llenar el Registro de Cadena de Custodia (Anexo 11, Apéndice A) al recibir.
        """
        if not entrega_nombre.strip():
            raise ErrorExpediente("Indique quién entrega la evidencia (CNPP art. 227).")
        dispositivo.setdefault("documentacion", "fotografico")
        dispositivo.setdefault("inicio", "aportacion")
        perito = self.base.perito()
        fh = fecha_hora or ahora()
        iid = self.base.agregar_indicio(eid, **dispositivo)
        self.base.registrar_movimiento(iid, "entrega", entrega_nombre, entrega_institucion, "", "Entrega de la evidencia al perito",
                                       observaciones, fh)
        self.base.registrar_movimiento(iid, "recepcion", perito["nombre"] or self.base.usuario(), perito["institucion"],
                                       perito["cargo"] or "Perito", "Recepción para análisis", "", fh)
        if resultado_hash is not None:
            self.base.registrar_hash(iid, "recepcion", resultado_hash, "PeritoMXOS Expedientes (hashlib)")
        if self.caso(eid)["estado"] == "recibido":
            self.base.actualizar_expediente(eid, estado="en_analisis")
        return iid

    def resumen_evidencias(self, eid: int) -> list[dict[str, Any]]:
        filas = []
        for ind in self.base.indicios(eid):
            hs = self.base.hashes(ind["id"])
            movs = self.base.movimientos(ind["id"])
            filas.append({**ind, "num_hashes": len(hs), "sha256": hs[0]["sha256"] if hs else "",
                          "integridad": self.base.comparar_integridad(ind["id"]),
                          "ultimo_movimiento": movs[-1] if movs else None})
        return filas


def dias_restantes(fecha_limite: str) -> int | None:
    f = a_fecha(fecha_limite)
    return (f - hoy()).days if f else None


def texto_dias(fecha_limite: str) -> str:
    d = dias_restantes(fecha_limite)
    if d is None:
        return "—"
    if d < 0:
        return f"Vencido hace {-d} d"
    if d == 0:
        return "Hoy"
    if d == 1:
        return "Mañana"
    return f"En {d} días"


def moneda(valor: float) -> str:
    return f"${valor:,.2f}"


def fecha_corta(texto: str) -> str:
    f = a_fecha(texto)
    if not f:
        return "—"
    meses = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
    return f"{f.day:02d} {meses[f.month - 1]} {f.year}"


__all__ = ["Administracion", "Tablero", "preparar", "PRIORIDADES", "MATERIAS", "TIPOS_EVENTO", "TIPOS_NOTA",
           "TIPOS_DISPOSITIVO", "PASOS", "texto_dias", "moneda", "fecha_corta", "dias_restantes"]


# ================================================================== datos faltantes
# Fuente única de qué datos se consideran necesarios en cada sección del caso.
# (clave, etiqueta). Claves compuestas: «cliente_o_autoridad», «orden_o_consentimiento».
RECOMENDADOS: dict[str, tuple[tuple[str, str], ...]] = {
    "Resumen": (("titulo", "Título"), ("cliente_o_autoridad", "Cliente o autoridad"), ("numero", "Expediente"),
                ("materia", "Materia"), ("fecha_aceptacion_cargo", "Aceptación del cargo"),
                ("fecha_limite", "Fecha límite"), ("objetivo", "Descripción"), ("preguntas", "Planteamiento")),
    "Dictamen": (("resultados", "Resultados"), ("interpretacion", "Interpretación"),
                 ("conclusiones", "Conclusiones"), ("limitaciones", "Limitaciones")),
    "Legalidad": (("fundamento", "Fundamento"), ("orden_o_consentimiento", "Orden judicial o consentimiento")),
    "Honorarios": (("honorarios", "Honorarios pactados"),),
}
PERFIL_RECOMENDADO = (("nombre", "Nombre completo"), ("cedula", "Cédula profesional"),
                      ("especialidad", "Especialidad"), ("institucion", "Institución / agrupación"))


def _vacio(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (int, float)) and v == 0)


def aplica(seccion: str, clave: str, caso: dict[str, Any]) -> bool:
    """Si un dato es exigible en este caso (evita marcar lo que no corresponde)."""
    if seccion == "Legalidad":
        return caso.get("tipo_acto") in ("sin_control", "con_control")
    if seccion == "Honorarios":
        return bool(caso.get("cliente_id"))  # solo casos particulares con cliente
    if seccion == "Dictamen":
        return caso.get("estado") != "recibido"  # se exige cuando ya hay análisis
    return True


def esta_vacio(clave: str, caso: dict[str, Any]) -> bool:
    if clave == "cliente_o_autoridad":
        return not caso.get("cliente_id") and _vacio(caso.get("autoridad"))
    if clave == "orden_o_consentimiento":
        return _vacio(caso.get("orden_judicial")) and _vacio(caso.get("consentimiento"))
    return _vacio(caso.get(clave))


def faltantes(caso: dict[str, Any]) -> dict[str, list[str]]:
    """{sección: [etiquetas de datos que faltan]} solo con secciones exigibles."""
    salida: dict[str, list[str]] = {}
    for seccion, campos in RECOMENDADOS.items():
        faltan = [et for clave, et in campos if aplica(seccion, clave, caso) and esta_vacio(clave, caso)]
        if faltan:
            salida[seccion] = faltan
    return salida


def faltantes_perfil(perito: dict[str, Any]) -> list[str]:
    return [et for clave, et in PERFIL_RECOMENDADO if _vacio(perito.get(clave))]



# ================================================================== pasos de una evidencia (lenguaje claro)
def pasos_evidencia(base: Base, indicio_id: int, estado_caso: str) -> list[dict[str, Any]]:
    """Los 4 pasos de una evidencia con su estado: 'hecho' | 'pendiente' | 'futuro' | 'atencion'."""
    ind = base.indicio(indicio_id)
    movs = base.movimientos(indicio_id)
    hs = base.hashes(indicio_id)
    iniciales = [h for h in hs if h["momento"] in ("recepcion", "adquisicion")]
    finales = [h for h in hs if h["momento"] in ("verificacion", "final")]
    cerrando = estado_caso in ("dictaminado", "entregado", "concluido")
    entregado = estado_caso in ("entregado", "concluido")
    pasos = []
    recibido = any(m["tipo"] == "recepcion" for m in movs)
    pasos.append({"clave": "recepcion", "titulo": "Recibida",
                  "estado": "hecho" if recibido else "pendiente",
                  "texto": "Entrega y recepción registradas (cadena de custodia)." if recibido else
                  "Registre quién le entregó la evidencia y su recepción."})
    if ind.get("hash_no_aplica"):
        pasos.append({"clave": "copia", "titulo": "Copia forense y huella digital", "estado": "hecho",
                      "texto": f"No aplica: {ind['hash_no_aplica']}"})
    elif iniciales:
        h = iniciales[0]
        pasos.append({"clave": "copia", "titulo": "Copia forense y huella digital", "estado": "hecho",
                      "texto": f"Huella digital de «{Path(h['archivo']).name}»: SHA-256 {h['sha256'][:16]}…"})
    else:
        pasos.append({"clave": "copia", "titulo": "Copia forense y huella digital", "estado": "pendiente",
                      "texto": "Cuando haga la extracción del teléfono o la imagen del disco (Guymager, ADB…), elija el "
                               "archivo resultante y se calcula su huella digital (hash). Si recibió un archivo, elíjalo."})
    if ind.get("hash_no_aplica"):
        pasos.append({"clave": "verificacion", "titulo": "Verificación final", "estado": "hecho",
                      "texto": "No aplica (sin copia digital)."})
    elif finales:
        ok = iniciales and finales[-1]["sha256"] == iniciales[0]["sha256"]
        pasos.append({"clave": "verificacion", "titulo": "Verificación final", "estado": "hecho" if ok else "atencion",
                      "texto": "La huella coincide: la copia no cambió." if ok else
                      "¡La huella NO coincide con la original! Anote la circunstancia en un movimiento de custodia."})
    else:
        pasos.append({"clave": "verificacion", "titulo": "Verificación final",
                      "estado": "pendiente" if cerrando and iniciales else "futuro",
                      "texto": "Al terminar el análisis, vuelva a calcular la huella de la copia para demostrar que no cambió."})
    salida = any(m["tipo"] == "salida_definitiva" for m in movs)
    pasos.append({"clave": "devolucion", "titulo": "Devolución", "estado": "hecho" if salida else
                  ("pendiente" if entregado else "futuro"),
                  "texto": "Salida definitiva registrada." if salida else
                  "Al entregar el caso, registre la devolución o el destino final de la evidencia."})
    return pasos
