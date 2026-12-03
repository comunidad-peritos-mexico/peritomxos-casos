"""Exportación de expedientes: JSON (completo), CSV (cadena de custodia) y HTML/PDF.

El PDF se genera con QtGui (QTextDocument + QPdfWriter), sin dependencias extra.
Cada archivo exportado se registra en la bitácora con su SHA-256, para poder
acreditar después que el documento entregado es el mismo que se generó.
"""
from __future__ import annotations

import csv
import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from . import __version__
from .integridad import hash_archivo
from .modelo import ESTADOS_TEXTO, INICIO_CC, MOMENTOS_HASH, TIPOS_ACTO, TIPOS_MOVIMIENTO, Base

AVISO_LEGAL = ("Documento generado con PeritoMXOS Casos {v}. Estructura basada en el Anexo 11 «Evidencia "
               "Digital» (Protocolo Nacional Homologado de Gestión de Incidentes Cibernéticos), la Guía Nacional de "
               "Cadena de Custodia y el CNPP (arts. 227, 228). La herramienta no certifica cumplimiento normativo: "
               "el contenido es responsabilidad del perito que lo firma.")


def datos_completos(base: Base, expediente_id: int) -> dict[str, Any]:
    exp = base.expediente(expediente_id)
    indicios = []
    for ind in base.indicios(expediente_id):
        indicios.append({**ind, "hashes": base.hashes(ind["id"]), "movimientos": base.movimientos(ind["id"])})
    cadena = base.verificar_bitacora(expediente_id)
    return {
        "generado_por": f"PeritoMXOS Casos {__version__}",
        "generado_en": datetime.now().astimezone().isoformat(timespec="seconds"),
        "perito": base.perito(),
        "expediente": exp,
        "indicios": indicios,
        "bitacora": base.bitacora(expediente_id),
        "verificacion_bitacora": {"valida": cadena.valida, "registros": cadena.registros, "motivo": cadena.motivo},
    }


def _registrar(base: Base, expediente_id: int, ruta: Path, tipo: str) -> Path:
    h = hash_archivo(ruta)
    with base.con:
        base.registrar(expediente_id, "EXPORTACION", f"{tipo}: {ruta.name} ({h.tamano} bytes) SHA-256={h.sha256}")
    return ruta


def exportar_json(base: Base, expediente_id: int, destino: str | Path) -> Path:
    destino = Path(destino)
    destino.write_text(json.dumps(datos_completos(base, expediente_id), ensure_ascii=False, indent=2), encoding="utf-8")
    return _registrar(base, expediente_id, destino, "JSON")


def exportar_csv_custodia(base: Base, expediente_id: int, destino: str | Path) -> Path:
    """Una fila por movimiento de custodia (continuidad y trazabilidad)."""
    destino = Path(destino)
    exp = base.expediente(expediente_id)
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["folio", "indicio", "tipo_indicio", "sha256_inicial", "fecha_hora", "movimiento",
                    "nombre", "institucion", "cargo", "proposito", "observaciones"])
        for ind in base.indicios(expediente_id):
            hs = base.hashes(ind["id"])
            sha = hs[0]["sha256"] if hs else ""
            movs = base.movimientos(ind["id"]) or [None]
            for m in movs:
                w.writerow([exp["folio_interno"], ind["identificador"], ind["tipo"], sha,
                            *(["", "", "", "", "", "", ""] if m is None else
                              [m["fecha_hora"], TIPOS_MOVIMIENTO[m["tipo"]], m["nombre"], m["institucion"],
                               m["cargo"], m["proposito"], m["observaciones"]])])
    return _registrar(base, expediente_id, destino, "CSV cadena de custodia")


# ------------------------------------------------------------------ HTML / PDF
ESTILO = """
body { font-family: 'Noto Sans', sans-serif; font-size: 10pt; color: #111; }
h1 { font-size: 15pt; color: #071827; margin-bottom: 2px; }
h2 { font-size: 12pt; color: #071827; border-bottom: 2px solid #D4AF37; margin-top: 14px; }
h3 { font-size: 10.5pt; color: #132B40; margin-bottom: 2px; }
table { border-collapse: collapse; width: 100%; margin: 4px 0 8px 0; }
th, td { border: 1px solid #8a99a8; padding: 3px 5px; vertical-align: top; }
th { background: #e8edf2; text-align: left; width: 32%; }
.mono { font-family: 'DejaVu Sans Mono', monospace; font-size: 8pt; }
.aviso { color: #555; font-size: 8pt; margin-top: 16px; }
.alerta { color: #b00020; font-weight: bold; }
"""


def _e(v: Any) -> str:
    return html.escape(str(v if v is not None else "")).replace("\n", "<br>")


def _tabla(filas: list[tuple[str, Any]]) -> str:
    return "<table width='100%' cellspacing='0' cellpadding='4'>" + "".join(f"<tr><th>{_e(k)}</th><td>{_e(v)}</td></tr>" for k, v in filas) + "</table>"


def html_registro_custodia(base: Base, expediente_id: int) -> str:
    """Registro de Cadena de Custodia por indicio (campos del Anexo 11, Apéndice A)."""
    d = datos_completos(base, expediente_id)
    e, p = d["expediente"], d["perito"]
    partes = [f"<html><head><meta charset='utf-8'><style>{ESTILO}</style></head><body>",
              "<h1>Registro de Cadena de Custodia — Evidencia digital</h1>",
              _tabla([("Folio interno", e["folio_interno"]), ("Número de expediente", e["numero"]),
                      ("Carpeta de investigación", e["carpeta_investigacion"]),
                      ("Institución o unidad administrativa", e["autoridad"]),
                      ("Perito responsable", f"{p['nombre']} · Cédula {p['cedula']}")])]
    for ind in d["indicios"]:
        partes.append(f"<h2>Indicio {_e(ind['identificador'])} — {_e(ind['tipo'])}</h2>")
        partes.append("<h3>Datos de inicio e identidad</h3>")
        partes.append(_tabla([
            ("Inicio de la cadena", INICIO_CC.get(ind["inicio"], ind["inicio"])),
            ("Origen del indicio", ind["origen"]), ("Lugar de intervención", ind["lugar"]),
            ("Dirección electrónica, sistema o red", ind["direccion_electronica"]),
            ("Fecha y hora de recolección (24 h)", ind["fecha_hora_recoleccion"]),
            ("Descripción", ind["descripcion"]),
            ("Dispositivo (marca / modelo / serie / IMEI)",
             " / ".join(x for x in (ind["marca"], ind["modelo"], ind["serie"], ind["imei"]) if x)),
            ("Estado original", ind["estado_original"]),
            ("Documentación", ind["documentacion"]), ("Recolección", ind["recoleccion"]),
            ("Empaque / embalaje", ind["embalaje"]), ("Traslado", ind["traslado"]),
            ("Peritaje irreproducible (CNPP 274)",
             ("Sí — notificación: " + ind["notificacion_defensa"]) if ind["irreproducible"] else "No"),
        ]))
        partes.append("<h3>Hash del indicio digital</h3>")
        if ind["hashes"]:
            partes.append("<table width='100%' cellspacing='0' cellpadding='4'><tr><th>Momento</th><th>Archivo / tamaño</th><th>Valores</th></tr>" + "".join(
                f"<tr><td>{_e(MOMENTOS_HASH[h['momento']])}<br>{_e(h['calculado_en'])}</td>"
                f"<td>{_e(Path(h['archivo']).name)}<br>{h['tamano']} bytes</td>"
                f"<td class='mono'>SHA-256: {h['sha256']}<br>SHA-512: {h['sha512']}<br>"
                f"SHA-1: {h['sha1']}<br>MD5: {h['md5']}</td></tr>" for h in ind["hashes"]) + "</table>")
            cmp_ = base.comparar_integridad(ind["id"])
            clase = " class='alerta'" if cmp_.nivel == "error" else ""
            partes.append(f"<p{clase}>{_e(cmp_.texto)}</p>")
        else:
            partes.append("<p class='alerta'>Sin hash registrado.</p>")
        partes.append("<h3>Continuidad y trazabilidad</h3>")
        if ind["movimientos"]:
            partes.append("<table width='100%' cellspacing='0' cellpadding='4'><tr><th>Fecha y hora</th><th>Movimiento</th><th>Nombre, institución y cargo</th>"
                          "<th>Propósito / observaciones</th></tr>" + "".join(
                f"<tr><td>{_e(m['fecha_hora'])}</td><td>{_e(TIPOS_MOVIMIENTO[m['tipo']])}</td>"
                f"<td>{_e(m['nombre'])}<br>{_e(m['institucion'])}<br>{_e(m['cargo'])}</td>"
                f"<td>{_e(m['proposito'])}" + (f"<br><span class='alerta'>{_e(m['observaciones'])}</span>"
                                               if m["observaciones"] else "") + "</td></tr>"
                for m in ind["movimientos"]) + "</table>")
        else:
            partes.append("<p class='alerta'>Sin movimientos de custodia registrados.</p>")
    v = d["verificacion_bitacora"]
    partes.append(f"<p>Bitácora del expediente: {v['registros']} registros — {_e(v['motivo'])}.</p>")
    partes.append(f"<p class='aviso'>{_e(AVISO_LEGAL.format(v=__version__))}</p></body></html>")
    return "".join(partes)


def html_dictamen(base: Base, expediente_id: int) -> str:
    """Borrador de dictamen con la estructura recomendada (identificación → anexos)."""
    d = datos_completos(base, expediente_id)
    e, p = d["expediente"], d["perito"]
    preguntas = [q.strip() for q in e["preguntas"].splitlines() if q.strip()]
    s = [f"<html><head><meta charset='utf-8'><style>{ESTILO}</style></head><body>",
         "<h1>Dictamen pericial en informática forense</h1>",
         "<p><i>BORRADOR generado a partir del expediente: revíselo, complételo y fírmelo.</i></p>",
         "<h2>1. Datos de identificación</h2>",
         _tabla([("Expediente / carpeta de investigación", f"{e['numero']} · {e['carpeta_investigacion']}"),
                 ("Folio interno", e["folio_interno"]), ("Autoridad solicitante", e["autoridad"]),
                 ("Fecha de solicitud", e["fecha_solicitud"]), ("Materia", e["materia"]),
                 ("Perito", p["nombre"]), ("Cédula profesional", p["cedula"]),
                 ("Especialidad / certificaciones", f"{p['especialidad']} · {p['certificaciones']}"),
                 ("Fundamento del acto", f"{TIPOS_ACTO[e['tipo_acto']]} {e['fundamento']}"),
                 ("Orden judicial / consentimiento", f"{e['orden_judicial']} {e['consentimiento']}".strip())]),
         "<h2>2. Planteamiento del problema</h2>",
         "<ol>" + "".join(f"<li>{_e(q)}</li>" for q in preguntas) + "</ol>" if preguntas else "<p class='alerta'>Sin preguntas registradas.</p>",
         "<h2>3. Antecedentes</h2>", f"<p>{_e(e['objetivo'])}</p>",
         "<h2>4. Descripción de los indicios</h2>"]
    for ind in d["indicios"]:
        s.append(f"<h3>{_e(ind['identificador'])} — {_e(ind['tipo'])}</h3>")
        s.append(_tabla([("Descripción", ind["descripcion"]),
                         ("Marca / modelo / serie / IMEI", " / ".join(x for x in (ind["marca"], ind["modelo"], ind["serie"], ind["imei"]) if x)),
                         ("Estado original", ind["estado_original"])]))
    s += ["<h2>5. Método científico y fundamento técnico</h2>",
          "<p>NMX-I-27037-NYCE-2015 (idéntica a ISO/IEC 27037:2012): identificación, recopilación, adquisición y "
          "preservación de la evidencia digital. ISO/IEC 27042: análisis e interpretación. Principios de integridad, "
          "repetibilidad y reproducibilidad. [Complete con las normas y guías efectivamente aplicadas.]</p>",
          "<h2>6. Materiales y herramientas</h2><p>[Herramienta — versión — uso]</p>",
          "<h2>7. Procedimiento y verificación de integridad</h2>"]
    for ind in d["indicios"]:
        for h in ind["hashes"]:
            s.append(f"<p>{_e(ind['identificador'])} · {_e(MOMENTOS_HASH[h['momento']])} · {_e(h['calculado_en'])}"
                     f"<br><span class='mono'>SHA-256 {h['sha256']}</span></p>")
    s += ["<h2>8. Resultados</h2>", f"<p>{_e(e['resultados'])}</p>",
          "<h2>9. Interpretación y análisis</h2>", f"<p>{_e(e['interpretacion'])}</p>",
          "<h2>10. Conclusiones</h2>", f"<p>{_e(e['conclusiones'])}</p>",
          "<h2>11. Limitaciones</h2>", f"<p>{_e(e['limitaciones'])}</p>",
          "<h2>12. Anexos</h2><p>Registro de Cadena de Custodia, tabla de hashes y bitácora del expediente "
          f"({d['verificacion_bitacora']['registros']} registros, {_e(d['verificacion_bitacora']['motivo'])}).</p>",
          "<h2>13. Firma</h2><p><br><br>______________________________<br>"
          f"{_e(p['nombre'])}<br>Cédula profesional {_e(p['cedula'])}</p>",
          f"<p class='aviso'>{_e(AVISO_LEGAL.format(v=__version__))}</p></body></html>"]
    return "".join(s)


def exportar_pdf(base: Base, expediente_id: int, destino: str | Path, tipo: str = "custodia") -> Path:
    """Genera PDF. tipo: 'custodia' (Registro de CC) o 'dictamen' (borrador)."""
    from PySide6.QtGui import QGuiApplication, QPageLayout, QPageSize, QPdfWriter, QTextDocument
    from PySide6.QtCore import QMarginsF

    if QGuiApplication.instance() is None:  # uso desde pruebas o línea de órdenes
        import sys
        QGuiApplication(sys.argv[:1])
    destino = Path(destino)
    contenido = html_registro_custodia(base, expediente_id) if tipo == "custodia" else html_dictamen(base, expediente_id)
    escritor = QPdfWriter(str(destino))
    escritor.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
    escritor.setPageMargins(QMarginsF(18, 18, 18, 18), QPageLayout.Unit.Millimeter)
    escritor.setTitle(f"{'Registro de Cadena de Custodia' if tipo == 'custodia' else 'Dictamen'} — "
                      f"{base.expediente(expediente_id)['folio_interno']}")
    escritor.setCreator(f"PeritoMXOS Casos {__version__}")
    doc = QTextDocument()
    doc.setHtml(contenido)
    doc.print_(escritor)
    del escritor  # cierra y escribe el archivo
    return _registrar(base, expediente_id, destino, f"PDF {tipo}")
