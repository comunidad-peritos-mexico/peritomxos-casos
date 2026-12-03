"""Reporte del caso en PDF para el expediente físico (ReportLab).

Diseño inspirado en los documentos oficiales de la Comunidad de Peritos en Informática
Forense México: papel crema, encabezado institucional con escudo y folio,
etiquetas en mayúsculas, valores en letra tipo máquina de escribir, recuadros con borde
lateral, sello del estado del caso y huella del reporte al pie de cada hoja.

Contenido: datos completos del caso, cliente, abogado, autoridad, perito, fechas clave,
planteamiento, legalidad, evidencias (pasos, huellas y cadena de custodia), seguimiento,
agenda, hoja de control y firma. Honorarios solo si se piden.

La huella (SHA-256) de los datos del reporte aparece al pie de cada hoja y queda
registrada en la bitácora del caso junto con el SHA-256 del archivo PDF.
Dependencias: python3-reportlab, python3-pil (repositorios oficiales de Ubuntu).
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

from . import __version__
from .administracion import (PRIORIDADES, TIPOS_EVENTO, TIPOS_NOTA, Administracion, faltantes, fecha_corta, moneda,
                             pasos_evidencia, texto_dias)
from .modelo import ESTADOS_TEXTO, INICIO_CC, MOMENTOS_HASH, TIPOS_ACTO, TIPOS_MOVIMIENTO, Base

# ------------------------------------------------------------------ paleta (estilo documentos de la Comunidad)
MARINO = colors.HexColor("#1E2B45")
GUINDA = colors.HexColor("#9E1B32")
ORO = colors.HexColor("#C8A24A")
CREMA = colors.HexColor("#FBF8F1")
BEIGE = colors.HexColor("#F6F0E3")
GRIS = colors.HexColor("#7A8594")
TEXTO = colors.HexColor("#2A2F36")
LINEA = colors.HexColor("#E3D9C4")
VERDE = colors.HexColor("#1F7A4D")
AMBAR = colors.HexColor("#A66F00")
GRIS_PASO = colors.HexColor("#A3ACB6")

ANCHO, ALTO = letter

RAIZ_PROYECTO = Path(__file__).resolve().parents[3]
LOGOS = {
    "peritomxos": [Path("/usr/share/pixmaps/peritomxos-logo.png"), RAIZ_PROYECTO / "themes/marca/peritomxos-logo-256.png"],
    "comunidad": [Path("/usr/share/pixmaps/comunidad-peritos-logo.png"), RAIZ_PROYECTO / "themes/marca/comunidad-logo-256.png"],
}


def _logo(nombre: str) -> Path | None:
    return next((p for p in LOGOS[nombre] if p.is_file()), None)


def _marca_agua(origen: Path | None) -> Path | None:
    """Escudo atenuado para el fondo (requiere Pillow; si no está, no hay marca de agua)."""
    if origen is None:
        return None
    try:
        from PIL import Image as PILImage
        img = PILImage.open(origen).convert("RGBA")
        alfa = img.getchannel("A").point(lambda a: int(a * 0.07))
        img.putalpha(alfa)
        destino = Path(tempfile.gettempdir()) / f"peritomxos-marca-agua-{origen.stat().st_size}.png"
        img.save(destino)
        return destino
    except Exception:  # noqa: BLE001 — la marca de agua es decorativa
        return None


def _fuentes() -> tuple[str, str]:
    base = Path("/usr/share/fonts/truetype/noto")
    try:
        for nombre, archivo in (("Noto", "NotoSans-Regular.ttf"), ("Noto-B", "NotoSans-Bold.ttf")):
            if nombre not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(nombre, str(base / archivo)))
        return "Noto", "Noto-B"
    except Exception:  # noqa: BLE001
        return "Helvetica", "Helvetica-Bold"


NORMAL, NEGRITA = _fuentes()


def _fuente_simbolos() -> str:
    """DejaVu Sans para ✔ ● ○ ☐ (Noto Sans no trae esos símbolos)."""
    try:
        if "Simbolos" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("Simbolos", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
        return "Simbolos"
    except Exception:  # noqa: BLE001
        return NEGRITA


SIMBOLOS = _fuente_simbolos()


def _sim(caracter: str) -> str:
    return f"<font name='{SIMBOLOS}'>{caracter}</font>"
MAQUINA, MAQUINA_B = "Courier", "Courier-Bold"  # valores tipo máquina de escribir, como el nombramiento


def _estilo(nombre: str, **kw: Any) -> ParagraphStyle:
    base = dict(fontName=NORMAL, fontSize=8.8, leading=12.2, textColor=TEXTO)
    base.update(kw)
    return ParagraphStyle(nombre, **base)


E = {
    "normal": _estilo("normal"),
    "chico": _estilo("chico", fontSize=7.2, leading=9.4, textColor=GRIS),
    "etiqueta": _estilo("etiqueta", fontName=NEGRITA, fontSize=6.6, leading=8.4, textColor=GRIS),
    "valor": _estilo("valor", fontName=MAQUINA, fontSize=8.8, leading=11),
    "rojo": _estilo("rojo", fontName=NEGRITA, fontSize=7.6, leading=10, textColor=GUINDA),
    "titulo": _estilo("titulo", fontName=NEGRITA, fontSize=21, leading=25, textColor=MARINO),
    "seccion": _estilo("seccion", fontName=NEGRITA, fontSize=8.6, leading=11, textColor=MARINO),
    "seccion_c": _estilo("seccion_c", fontName=NEGRITA, fontSize=7.8, leading=10, textColor=GUINDA, alignment=TA_CENTER),
    "chip": _estilo("chip", fontName=NEGRITA, fontSize=7.4, leading=9, textColor=colors.white),
    "fuerte": _estilo("fuerte", fontName=NEGRITA, fontSize=9.4, leading=12, textColor=MARINO),
    "mono": _estilo("mono", fontName=MAQUINA, fontSize=6.9, leading=8.6),
}


def _txt(texto: Any) -> str:
    t = "" if texto is None else str(texto)
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


def _p(texto: Any, estilo: str = "normal", vacio: str = "—") -> Paragraph:
    t = _txt(texto)
    for simbolo in ("→", "✔", "●", "○", "☐"):  # glifos que no trae Noto Sans
        t = t.replace(simbolo, _sim(simbolo))
    return Paragraph(t or vacio, E[estilo])


def _versalitas(texto: str) -> str:
    """Etiquetas en mayúsculas (estilo de los documentos de la Comunidad)."""
    return texto.upper()


def _seccion(titulo: str) -> list[Any]:
    return [CondPageBreak(28 * mm), Spacer(1, 5 * mm), Paragraph(_versalitas(titulo), E["seccion"]), Spacer(1, 1.6 * mm)]


def _rejilla(pares: list[tuple[str, Any]], columnas: int = 2) -> Table:
    """Pares etiqueta/valor en columnas: ETIQUETA en mayúsculas grises, valor tipo máquina de escribir."""
    celdas = [[Paragraph(_versalitas(e), E["etiqueta"]), _p(v, "valor")] for e, v in pares]
    filas = []
    for i in range(0, len(celdas), columnas):
        grupo = celdas[i:i + columnas] + [[_p("", "valor", ""), _p("", "valor", "")]] * (columnas - len(celdas[i:i + columnas]))
        filas.append([Table([[g[0]], [g[1]]], style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                                       ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6)]) for g in grupo])
    t = Table(filas, colWidths=[f"{100 / columnas}%"] * columnas)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4 * mm), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    return t


def _recuadro(contenido: list[Any], titulo: str = "", color_borde: colors.Color = GUINDA) -> Table:
    """Recuadro beige con borde lateral (como «Otorgamiento del nombramiento»)."""
    filas = []
    if titulo:
        filas.append([Paragraph(_versalitas(titulo), E["seccion_c"])])
    filas += [[c] for c in contenido]
    t = Table(filas, colWidths=["100%"])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), BEIGE), ("LINEBEFORE", (0, 0), (0, -1), 2.2, color_borde),
                           ("BOX", (0, 0), (-1, -1), 0.4, LINEA), ("LEFTPADDING", (0, 0), (-1, -1), 5 * mm),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 5 * mm), ("TOPPADDING", (0, 0), (-1, 0), 3 * mm),
                           ("BOTTOMPADDING", (0, -1), (-1, -1), 3 * mm), ("TOPPADDING", (0, 1), (-1, -1), 1.2 * mm)]))
    return t


def _chips(chips: list[tuple[str, colors.Color]]) -> Table:
    anchos = [pdfmetrics.stringWidth(texto, NEGRITA, 7.4) + 5.6 * mm for texto, _ in chips]
    t = Table([[_p(texto, "chip") for texto, _ in chips]], colWidths=anchos, hAlign="LEFT")
    estilo = [("LEFTPADDING", (0, 0), (-1, -1), 2.6 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 2.6 * mm),
              ("TOPPADDING", (0, 0), (-1, -1), 1.1 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5 * mm),
              ("LINEAFTER", (0, 0), (-2, 0), 2.5, CREMA)]
    estilo += [("BACKGROUND", (i, 0), (i, 0), color) for i, (_, color) in enumerate(chips)]
    t.setStyle(TableStyle(estilo))
    return t


def _tabla(encabezados: list[str], filas: list[list[Any]], anchos: list[str]) -> Table:
    """Tabla sobria: encabezado en versalitas con línea dorada, filas con línea fina."""
    datos = [[Paragraph(_versalitas(h), E["etiqueta"]) for h in encabezados]] + [
        [c if isinstance(c, Flowable) else _p(c) for c in fila] for fila in filas]
    t = Table(datos, colWidths=anchos, repeatRows=1)
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1.1, ORO), ("LINEBELOW", (0, 1), (-1, -1), 0.35, LINEA),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 1.5 * mm),
                           ("TOPPADDING", (0, 0), (-1, -1), 1.4 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4 * mm)]))
    return t


class Sello(Flowable):
    """Sello rotado con el estado del caso (como «APROBADO» en el nombramiento)."""

    def __init__(self, texto: str, color: colors.Color = GUINDA):
        super().__init__()
        self.texto, self.color = texto.upper(), color
        self.width, self.height = 46 * mm, 16 * mm

    def draw(self) -> None:
        c = self.canv
        c.saveState()
        c.translate(self.width / 2, self.height / 2)
        c.rotate(8)
        c.setStrokeColor(self.color)
        c.setFillColor(self.color)
        c.setLineWidth(1.6)
        ancho = pdfmetrics.stringWidth(self.texto, MAQUINA_B, 11) + 9 * mm
        c.roundRect(-ancho / 2, -5 * mm, ancho, 10 * mm, 1.5 * mm, stroke=1, fill=0)
        c.setLineWidth(0.5)
        c.roundRect(-ancho / 2 + 1 * mm, -4 * mm, ancho - 2 * mm, 8 * mm, 1 * mm, stroke=1, fill=0)
        c.setFont(MAQUINA_B, 11)
        c.drawCentredString(0, -1.4 * mm, self.texto)
        c.restoreState()



COLOR_ESTADO = {"recibido": GRIS, "en_analisis": AMBAR, "dictaminado": MARINO, "entregado": VERDE, "concluido": VERDE}
COLOR_PASO = {"hecho": VERDE, "pendiente": AMBAR, "atencion": GUINDA, "futuro": GRIS_PASO}
MARCA_PASO = {"hecho": "✔", "pendiente": "●", "atencion": "!", "futuro": "○"}


# ------------------------------------------------------------------ documento
def generar_reporte(base: Base, expediente_id: int, destino: str | Path, incluir_honorarios: bool = False) -> tuple[Path, str]:
    """Genera el PDF y lo registra en la bitácora. Devuelve (ruta, huella SHA-256 de los datos del reporte)."""
    adm = Administracion(base)
    c, perito = adm.caso(expediente_id), base.perito()
    cliente = next((x for x in adm.clientes() if x["id"] == c.get("cliente_id")), None)
    abogado = next((x for x in adm.abogados() if x["id"] == c.get("abogado_id")), None)
    impreso = datetime.now().astimezone()
    destino = Path(destino)
    datos_huella = {"caso": c, "cliente": cliente, "abogado": abogado, "perito": perito,
                    "indicios": [{**i, "hashes": base.hashes(i["id"]), "movimientos": base.movimientos(i["id"])}
                                 for i in base.indicios(expediente_id)],
                    "notas": adm.notas(expediente_id), "honorarios": incluir_honorarios,
                    "impreso": impreso.isoformat(timespec="seconds")}
    huella = hashlib.sha256(json.dumps(datos_huella, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    folio = c["folio_interno"]
    logo_com = _logo("comunidad")
    agua = _marca_agua(logo_com)
    estado_txt = "Cancelado" if c.get("cancelado") else ESTADOS_TEXTO.get(c["estado"], c["estado"])

    # ---------------------------------------------------------- fondo de cada hoja
    def fondo(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFillColor(CREMA)
        canvas.rect(0, 0, ANCHO, ALTO, stroke=0, fill=1)
        x0 = 18 * mm
        if agua:
            canvas.drawImage(str(agua), (x0 + ANCHO - 14 * mm) / 2 - 45 * mm, ALTO / 2 - 52 * mm, 90 * mm, 104 * mm,
                             mask="auto", preserveAspectRatio=True)
        # encabezado institucional
        y = ALTO - 16 * mm
        x = x0
        if logo_com:
            canvas.drawImage(str(logo_com), x, y - 7 * mm, 11 * mm, 13 * mm, mask="auto", preserveAspectRatio=True)
            x += 14 * mm
        canvas.setFillColor(MARINO)
        texto = canvas.beginText(x, y + 1.5 * mm)
        texto.setFont(NEGRITA, 8.2)
        texto.setCharSpace(0.9)
        texto.textLine("COMUNIDAD DE PERITOS EN")
        texto.textLine("INFORMÁTICA FORENSE MÉXICO")
        canvas.drawText(texto)
        canvas.setFont(NORMAL, 6.6)
        canvas.setFillColor(GRIS)
        canvas.drawString(x, y - 6.5 * mm, "Reporte del caso · documento para el expediente físico")
        canvas.setFillColor(GUINDA)
        canvas.setFont(MAQUINA, 7)
        canvas.drawRightString(ANCHO - 14 * mm, y + 2 * mm, "N.º de folio")
        canvas.setFont(MAQUINA_B, 8.4)
        canvas.drawRightString(ANCHO - 14 * mm, y - 1.8 * mm, folio)
        canvas.setStrokeColor(ORO)
        canvas.setLineWidth(1.1)
        canvas.line(x0, ALTO - 27 * mm, ANCHO - 14 * mm, ALTO - 27 * mm)
        # pie
        canvas.setStrokeColor(LINEA)
        canvas.setLineWidth(0.5)
        canvas.line(x0, 13 * mm, ANCHO - 14 * mm, 13 * mm)
        canvas.setFillColor(GRIS)
        canvas.setFont(MAQUINA, 6)
        canvas.drawString(x0, 9 * mm, impreso.strftime("Impreso %d/%m/%Y %H:%M") +
                          f" · {(perito['nombre'] or base.usuario())[:40]} · PeritoMXOS Casos {__version__}")
        canvas.drawString(x0, 6 * mm, f"Huella SHA-256: {huella}")
        canvas.setFont(MAQUINA_B, 6.4)
        canvas.drawRightString(ANCHO - 14 * mm, 9 * mm, f"Página {doc.page}")
        canvas.restoreState()

    doc = BaseDocTemplate(str(destino), pagesize=letter, title=f"Reporte del caso {folio}",
                          author=perito["nombre"] or "PeritoMXOS", creator=f"PeritoMXOS Casos {__version__}",
                          subject=c["titulo"])
    marco = Frame(18 * mm, 17 * mm, ANCHO - 32 * mm, ALTO - 47 * mm, id="contenido", leftPadding=0, rightPadding=0)
    doc.addPageTemplates([PageTemplate(id="hoja", frames=[marco], onPage=fondo)])

    h: list[Any] = []
    # ---------- título
    h += [Paragraph(_versalitas("Reporte del caso"), E["rojo"]), Spacer(1, 1.5 * mm), _p(c["titulo"] or "Sin título", "titulo"),
          Spacer(1, 1.5 * mm),
          _chips([(c.get("materia") or "—", MARINO), (estado_txt, GUINDA if c.get("cancelado") else COLOR_ESTADO.get(c["estado"], GRIS)),
                  (f"Prioridad {PRIORIDADES.get(c.get('prioridad', ''), '')}", ORO)]), Spacer(1, 5 * mm)]
    # ---------- datos generales
    limite = fecha_corta(c.get("fecha_limite", ""))
    if c.get("fecha_limite") and c["estado"] in ("recibido", "en_analisis", "dictaminado"):
        limite += f" ({texto_dias(c['fecha_limite'])})"
    h.append(_rejilla([
        ("Folio interno", folio), ("Expediente", c["numero"]), ("Carpeta de investigación", c["carpeta_investigacion"]),
        ("Autoridad / juzgado", c["autoridad"]), ("Especialidad", c.get("especialidad", "")),
        ("Contraparte", c.get("contraparte", "")), ("Contratación", fecha_corta(c.get("fecha_contratacion", ""))),
        ("Aceptación del cargo", fecha_corta(c.get("fecha_aceptacion_cargo", ""))), ("Fecha límite", limite),
        ("Audiencia", fecha_corta(c.get("fecha_audiencia", ""))), ("Entrega", fecha_corta(c.get("fecha_entrega", ""))),
        ("Estado", estado_txt)]))

    # ---------- partes del caso (cada persona en su recuadro, sin partirse entre hojas)
    def recuadro_persona(titulo: str, filas: list[tuple[str, Any]], notas: str = "") -> Any:
        contenido: list[Any] = [_rejilla(filas, 2)]
        if notas:
            contenido.append(_p(notas, "chico"))
        return KeepTogether([Spacer(1, 2.5 * mm), _recuadro(contenido, titulo)])

    h += _seccion("Partes del caso")
    h.append(recuadro_persona("Cliente", [("Nombre", cliente["nombre"] if cliente else "Sin cliente asignado"),
                                          ("Tipo", (cliente or {}).get("tipo", "").capitalize()),
                                          ("Teléfono", (cliente or {}).get("telefono", "")),
                                          ("Correo electrónico", (cliente or {}).get("email", ""))],
                              (cliente or {}).get("notas", "")))
    h.append(recuadro_persona("Abogado", [("Nombre", abogado["nombre"] if abogado else "Sin abogado asignado"),
                                          ("Despacho", (abogado or {}).get("despacho", "")),
                                          ("Cédula profesional", (abogado or {}).get("cedula", "")),
                                          ("Teléfono", (abogado or {}).get("telefono", "")),
                                          ("Correo electrónico", (abogado or {}).get("email", ""))],
                              (abogado or {}).get("notas", "")))
    h.append(recuadro_persona("Perito responsable", [("Nombre", perito["nombre"]), ("Cédula profesional", perito["cedula"]),
                                                     ("Especialidad", perito["especialidad"]),
                                                     ("Certificaciones", perito["certificaciones"]),
                                                     ("Institución", perito["institucion"]), ("Cargo", perito["cargo"])]))

    # ---------- planteamiento
    h += _seccion("Planteamiento del problema")
    preguntas = [q.strip() for q in c["preguntas"].splitlines() if q.strip()]
    for i, q in enumerate(preguntas, 1):
        h.append(Paragraph(f"<font color='#9E1B32'><b>{i}.</b></font> {_txt(q)}", E["normal"]))
    if not preguntas:
        h.append(_p("Sin preguntas registradas."))
    if c["objetivo"].strip():
        h += [Spacer(1, 2 * mm), Paragraph(_versalitas("Descripción"), E["etiqueta"]), _p(c["objetivo"])]

    # ---------- legalidad
    h += _seccion("Legalidad del acto de investigación")
    h.append(_rejilla([("Tipo de acto", TIPOS_ACTO[c["tipo_acto"]]), ("Fundamento", c["fundamento"]),
                       ("Orden judicial", c["orden_judicial"]), ("Consentimiento del titular", c["consentimiento"])]))
    for a in base.avisos_legalidad(expediente_id):
        if a.nivel == "error":
            h.append(Paragraph(f"<font color='#9E1B32'><b>Atención:</b></font> {_txt(a.texto)}", E["normal"]))

    # ---------- evidencias
    h += _seccion("Evidencias y cadena de custodia")
    inds = base.indicios(expediente_id)
    if not inds:
        h.append(_p("Sin evidencias registradas."))
    for ind in inds:
        pasos = pasos_evidencia(base, ind["id"], c["estado"])
        linea_pasos = "   ".join(f"<font color='{COLOR_PASO[x['estado']].hexval().replace('0x', '#')}'>"
                                  f"{_sim(MARCA_PASO[x['estado']])} {_txt(x['titulo'])}</font>" for x in pasos)
        contenido: list[Any] = [
            Paragraph(f"<font color='#9E1B32'>{_txt(ind['identificador'])}</font>  ·  {_txt(ind['tipo'])}", E["fuerte"]),
            _rejilla([("Marca / modelo", " ".join(x for x in (ind["marca"], ind["modelo"]) if x)),
                      ("Serie / IMEI", " ".join(x for x in (ind["serie"], ind["imei"]) if x)),
                      ("Estado al recibir", ind["estado_original"]), ("Inicio de la cadena", INICIO_CC.get(ind["inicio"], "")),
                      ("Embalaje", ind["embalaje"].capitalize()),
                      ("Peritaje irreproducible", ("Sí — " + (ind["notificacion_defensa"] or "notificación PENDIENTE"))
                       if ind["irreproducible"] else "No")], 3),
        ]
        if ind["descripcion"].strip():
            contenido.append(_p(ind["descripcion"], "chico"))
        contenido.append(Paragraph(linea_pasos, E["chico"]))
        h += [Spacer(1, 1.5 * mm), _recuadro(contenido, color_borde=MARINO), Spacer(1, 1.5 * mm)]
        if ind.get("hash_no_aplica"):
            h.append(_p(f"Huella digital: no aplica — {ind['hash_no_aplica']}", "chico"))
        hs = base.hashes(ind["id"])
        if hs:
            h += [_tabla(["Huella digital", "Archivo", "SHA-256"],
                         [[f"{MOMENTOS_HASH[x['momento']]}\n{x['calculado_en'][:16].replace('T', ' ')}",
                           f"{Path(x['archivo']).name}\n{x['tamano']:,} bytes", _p(x["sha256"], "mono")] for x in hs],
                         ["27%", "25%", "48%"]), Spacer(1, 1.5 * mm)]
        movs = base.movimientos(ind["id"])
        if movs:
            h += [_tabla(["Fecha y movimiento", "Persona", "Propósito / observaciones"],
                         [[f"{m['fecha_hora'][:16].replace('T', ' ')}\n{TIPOS_MOVIMIENTO[m['tipo']]}",
                           f"{m['nombre']}\n{' · '.join(x for x in (m['institucion'], m['cargo']) if x)}",
                           m["proposito"] + (f"\nObservaciones: {m['observaciones']}" if m["observaciones"] else "")]
                          for m in movs], ["27%", "35%", "38%"]), Spacer(1, 3 * mm)]

    # ---------- seguimiento y agenda
    notas = list(reversed(adm.notas(expediente_id)))
    h += _seccion("Seguimiento")
    h.append(_tabla(["Fecha", "Tipo", "Nota"], [[n["fecha_hora"][:16].replace("T", " "), TIPOS_NOTA.get(n["tipo"], n["tipo"]),
                                                n["texto"]] for n in notas], ["20%", "15%", "65%"])
             if notas else _p("Sin notas registradas."))
    eventos = adm.agenda(dias=3650, incluir_completados=True, eid=expediente_id)
    if eventos:
        h += _seccion("Agenda")
        h.append(_tabla(["Fecha", "Evento", "Lugar / nota"],
                        [[f"{fecha_corta(e['fecha'])} {e['hora']}", TIPOS_EVENTO.get(e["tipo"], e["tipo"]) + (" ✔" if e["completado"] else ""),
                          " · ".join(x for x in (e["lugar"], e["nota"]) if x)] for e in eventos], ["24%", "18%", "58%"]))

    # ---------- honorarios (opcional)
    if incluir_honorarios:
        hon, pag, sal = adm.saldo(expediente_id)
        h += _seccion("Honorarios")
        h.append(_rejilla([("Pactados", moneda(hon)), ("Pagado", moneda(pag)), ("Saldo", moneda(sal))], 3))
        pagos = adm.pagos(expediente_id)
        if pagos:
            h.append(_tabla(["Fecha", "Concepto", "Forma de pago", "Monto"],
                            [[fecha_corta(x["fecha"]), x["concepto"], x["forma"], moneda(x["monto"])] for x in pagos],
                            ["20%", "40%", "20%", "20%"]))

    # ---------- hoja de control
    h += _seccion("Hoja de control")
    falt = faltantes(c)
    filas_control = ([Paragraph(f"<font color='#A66F00'>{_sim('☐')}  <b>{_txt(sec)}:</b> {_txt(campo)}</font>", E["normal"])
                      for sec, campos in falt.items() for campo in campos]
                     or [Paragraph(f"<font color='#1F7A4D'>{_sim('✔')} Sin datos pendientes de captura.</font>", E["normal"])])
    cad = base.verificar_bitacora(expediente_id)
    filas_control.append(_p(f"Bitácora electrónica del caso: {cad.registros} registros — {cad.motivo}.", "chico"))
    sello = Sello(estado_txt, GUINDA if c.get("cancelado") or c["estado"] == "recibido" else COLOR_ESTADO.get(c["estado"], GUINDA))
    resumen = Paragraph(f"Al momento de imprimir, el caso <b>{_txt(folio)}</b> se encuentra en estado <b>{_txt(estado_txt)}</b> "
                        f"con <b>{len(inds)}</b> evidencia(s) registrada(s).", E["normal"])
    t_resumen = Table([[resumen, sello]], colWidths=["68%", "32%"])
    t_resumen.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    h += [_recuadro(filas_control + [Spacer(1, 1 * mm), t_resumen])]

    # ---------- firma
    firma = Table([[_p("", vacio=""), _p("", vacio="")],
                   [Paragraph(f"<b>{_txt(perito['nombre'] or 'Perito')}</b>", _estilo("f", alignment=TA_CENTER)), ""],
                   [Paragraph(_txt(f"Cédula profesional {perito['cedula']}" if perito["cedula"] else "Perito responsable"),
                              _estilo("fc", fontSize=7.2, textColor=GRIS, alignment=TA_CENTER)), ""]],
                  colWidths=["55%", "45%"], rowHeights=[16 * mm, None, None])
    firma.setStyle(TableStyle([("LINEBELOW", (0, 0), (0, 0), 0.8, MARINO), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
    h.append(KeepTogether([Spacer(1, 8 * mm), firma, Spacer(1, 5 * mm),
                           _p("Documento generado con PeritoMXOS Casos. Estructura basada en el Anexo 11 «Evidencia Digital», "
                              "la Guía Nacional de Cadena de Custodia y el CNPP (arts. 227 y 228). La herramienta no certifica "
                              "cumplimiento normativo: el contenido es responsabilidad del perito que lo firma.", "chico")]))

    doc.build(h)
    with base.con:
        base.registrar(expediente_id, "REPORTE_IMPRESO",
                       f"PDF {destino.name} · {'con' if incluir_honorarios else 'sin'} honorarios · huella del reporte SHA-256={huella}")
    from .exportar import _registrar  # registra además el SHA-256 del archivo PDF
    _registrar(base, expediente_id, destino, "PDF reporte del caso")
    return destino, huella
