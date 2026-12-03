"""PeritoMXOS Casos — interfaz gráfica (PySide6).

Administración práctica de casos periciales (tablero, casos con avance, agenda,
clientes, abogados, honorarios) con el rigor forense integrado en «Recibir
evidencia» (Registro de Cadena de Custodia, hashes, bitácora encadenada).

Se ejecuta como usuario normal. Solo LEE los archivos de evidencia para calcular
su hash; nunca los modifica. Los datos quedan únicamente en este equipo.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QDate, QSize, QThread, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressDialog, QPushButton, QSplitter,
    QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget, QWizard,
    QWizardPage,
)

from . import __version__, exportar
from .administracion import (
    MATERIAS, PRIORIDADES, TIPOS_DISPOSITIVO, TIPOS_EVENTO, TIPOS_NOTA, Administracion, fecha_corta, moneda,
    texto_dias, dias_restantes, faltantes, faltantes_perfil, pasos_evidencia,
)
from .integridad import ResultadoHash, hash_archivo
from .modelo import (
    EMBALAJE, ESTADOS_TEXTO, INICIO_CC, MOMENTOS_HASH, TIPOS_ACTO, TIPOS_MOVIMIENTO, ErrorExpediente, abrir,
)

NOMBRE = "PeritoMXOS Casos"
FECHA_VACIA = QDate(2000, 1, 1)


# ================================================================== tema (claro/oscuro)
def tema() -> dict[str, str]:
    oscuro = QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
    if oscuro:  # PeritoMXOS usa esquema oscuro: tonos aclarados para contraste
        return {"verde": "#2FB872", "rojo": "#F0485A", "ambar": "#E0B84C", "azul": "#33A9E6", "gris": "#A7B8C9",
                "tarjeta": "rgba(255,255,255,0.06)", "borde": "rgba(255,255,255,0.14)", "oro": "#D4AF37"}
    return {"verde": "#168B50", "rojo": "#B3121F", "ambar": "#8A6400", "azul": "#0077B3", "gris": "#5B6B7B",
            "tarjeta": "rgba(0,0,0,0.04)", "borde": "rgba(0,0,0,0.12)", "oro": "#9A7A10"}


def color_estado(estado: str) -> str:
    t = tema()
    return {"recibido": t["gris"], "en_analisis": t["ambar"], "dictaminado": t["azul"],
            "entregado": t["verde"], "concluido": t["verde"]}.get(estado, t["gris"])


def color_prioridad(p: str) -> str:
    t = tema()
    return {"alta": t["rojo"], "media": t["ambar"], "baja": t["gris"]}.get(p, t["gris"])


# ================================================================== utilidades de widgets
def combo(opciones: dict[str, str] | tuple[str, ...], valor: Any = "") -> QComboBox:
    c = QComboBox()
    items = opciones.items() if isinstance(opciones, dict) else [(o, o) for o in opciones]
    for clave, texto in items:
        c.addItem(texto, clave)
    fijar_combo(c, valor)
    return c


def fijar_combo(c: QComboBox, valor: Any) -> None:
    i = c.findData(valor)
    c.setCurrentIndex(i if i >= 0 else 0)


def texto_largo(valor: str = "", alto: int = 70, ayuda: str = "") -> QPlainTextEdit:
    t = QPlainTextEdit(valor)
    t.setMinimumHeight(alto)
    t.setPlaceholderText(ayuda)
    return t


class CampoFecha(QDateEdit):
    """Fecha con calendario y opción vacía («—»)."""

    def __init__(self, valor: str = ""):
        super().__init__()
        self.setCalendarPopup(True)
        self.setDisplayFormat("dd/MM/yyyy")
        self.setMinimumDate(FECHA_VACIA)
        self.setSpecialValueText("—")
        self.fijar(valor)

    def fijar(self, valor: str) -> None:
        d = QDate.fromString(valor[:10], "yyyy-MM-dd") if valor else QDate()
        self.setDate(d if d.isValid() else FECHA_VACIA)

    def valor(self) -> str:
        return "" if self.date() == FECHA_VACIA else self.date().toString("yyyy-MM-dd")


def tabla(columnas: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(columnas))
    t.setHorizontalHeaderLabels(columnas)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setStretchLastSection(True)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    return t


def llenar(t: QTableWidget, filas: list[list[Any]], datos: list[Any] | None = None,
           colores: dict[tuple[int, int], str] | None = None) -> None:
    t.setRowCount(0)
    for r, fila in enumerate(filas):
        t.insertRow(r)
        for c, v in enumerate(fila):
            item = QTableWidgetItem(str(v))
            if c == 0 and datos is not None:
                item.setData(Qt.ItemDataRole.UserRole, datos[r])
            if colores and (r, c) in colores:
                item.setForeground(QColor(colores[(r, c)]))
            t.setItem(r, c, item)
    t.resizeColumnsToContents()
    t.horizontalHeader().setStretchLastSection(True)


def dato_seleccionado(t: QTableWidget) -> Any:
    filas = t.selectionModel().selectedRows()
    return t.item(filas[0].row(), 0).data(Qt.ItemDataRole.UserRole) if filas else None


def boton(texto: str, icono: str = "", funcion: Callable[[], Any] | None = None, principal: bool = False) -> QPushButton:
    b = QPushButton(QIcon.fromTheme(icono) if icono else QIcon(), texto)
    if funcion:
        b.clicked.connect(funcion)
    if principal:
        b.setDefault(True)
        f = b.font()
        f.setBold(True)
        b.setFont(f)
    return b


def etiqueta(texto: str = "", tam: int | None = None, negrita: bool = False, color: str = "") -> QLabel:
    l = QLabel(texto)
    l.setWordWrap(True)
    f = l.font()
    if tam:
        f.setPointSize(tam)
    f.setBold(negrita)
    l.setFont(f)
    if color:
        l.setStyleSheet(f"color: {color};")
    return l


def chip(texto: str, color: str) -> QLabel:
    l = QLabel(texto)
    l.setStyleSheet(f"color: {color}; border: 1px solid {color}; border-radius: 9px; padding: 1px 8px;")
    return l


class Tarjeta(QFrame):
    def __init__(self, titulo: str):
        super().__init__()
        t = tema()
        self.setStyleSheet(f"Tarjeta {{ background: {t['tarjeta']}; border: 1px solid {t['borde']}; border-radius: 10px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 10, 14, 10)
        self.titulo = etiqueta(titulo, color=t["gris"])
        self.valor = etiqueta("0", tam=22, negrita=True)
        v.addWidget(self.titulo)
        v.addWidget(self.valor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

    def fijar(self, texto: str, color: str = "") -> None:
        self.valor.setText(texto)
        self.valor.setStyleSheet(f"color: {color};" if color else "")


def vaciar(layout: QHBoxLayout) -> None:
    """Quita los widgets de un layout de inmediato (sin esperar a deleteLater, evita que se encimen)."""
    while layout.count():
        w = layout.takeAt(0).widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()


def vaciar_rejilla(rejilla: QGridLayout) -> None:
    while rejilla.count():
        w = rejilla.takeAt(0).widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()


def abrir_carpeta(ruta: str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(ruta))


# ================================================================== hilo de hash
class HiloHash(QThread):
    avance = Signal(int)
    terminado = Signal(object)
    fallo = Signal(str)

    def __init__(self, ruta: str):
        super().__init__()
        self.ruta = ruta

    def run(self) -> None:
        try:
            self.terminado.emit(hash_archivo(self.ruta, lambda l, t: self.avance.emit(int(l * 1000 / max(t, 1)))))
        except OSError as e:
            self.fallo.emit(str(e))


def calcular_hash_con_progreso(padre: QWidget, ruta: str, al_terminar: Callable[[ResultadoHash], None]) -> None:
    progreso = QProgressDialog("Calculando SHA-256, SHA-512, SHA-1 y MD5 (solo lectura del archivo)…", None, 0, 1000, padre)
    progreso.setWindowTitle(NOMBRE)
    progreso.setWindowModality(Qt.WindowModality.WindowModal)
    progreso.setMinimumDuration(0)
    hilo = HiloHash(ruta)
    padre._hilo_hash = hilo  # conservar referencia mientras corre
    hilo.avance.connect(progreso.setValue)

    def listo(r: ResultadoHash) -> None:
        progreso.close()
        al_terminar(r)

    def fallo(msg: str) -> None:
        progreso.close()
        QMessageBox.warning(padre, NOMBRE, f"No se pudo leer el archivo:\n{msg}")

    hilo.terminado.connect(listo)
    hilo.fallo.connect(fallo)
    hilo.start()


# ================================================================== marcado de datos faltantes
class Pendientes:
    """Marca en vivo los campos vacíos: etiqueta «● falta» y borde de color en campos de texto.

    `al_cambiar(lista)` recibe las etiquetas que faltan, para contadores y avisos.
    """

    def __init__(self, al_cambiar: Callable[[list[str]], None] | None = None):
        self.items: list[dict[str, Any]] = []
        self.al_cambiar = al_cambiar
        self._activo = True

    def vigilar(self, forma: QFormLayout | None, widgets: list[QWidget], texto: str,
                vacio: Callable[[], bool] | None = None, aplica: Callable[[], bool] | None = None) -> None:
        etiquetas = []
        for w in widgets:
            l = forma.labelForField(w) if forma is not None else None
            if isinstance(l, QLabel):
                etiquetas.append((l, l.text()))
            for senal in ("textChanged", "currentIndexChanged", "dateChanged", "valueChanged", "toggled"):
                if hasattr(w, senal) and not (isinstance(w, QComboBox) and senal == "textChanged"):
                    getattr(w, senal).connect(self.actualizar)
                    break
        if vacio is None:
            vacio = lambda: all(_vacio_widget(w) for w in widgets)  # noqa: E731
        self.items.append({"widgets": widgets, "texto": texto, "vacio": vacio, "aplica": aplica or (lambda: True),
                           "etiquetas": etiquetas})

    def pausar(self) -> None:
        self._activo = False

    def reanudar(self) -> None:
        self._activo = True
        self.actualizar()

    def actualizar(self, *_: Any) -> list[str]:
        if not self._activo:
            return []
        color = tema()["ambar"]
        faltan = []
        for it in self.items:
            falta = it["aplica"]() and it["vacio"]()
            if falta:
                faltan.append(it["texto"])
            for l, original in it["etiquetas"]:
                l.setText(f"{original}  ● falta" if falta else original)
                l.setStyleSheet(f"color: {color}; font-weight: bold;" if falta else "")
            for w in it["widgets"]:
                if isinstance(w, (QLineEdit, QPlainTextEdit)):
                    w.setStyleSheet(f"border: 2px solid {color}; border-radius: 4px;" if falta else "")
        if self.al_cambiar:
            self.al_cambiar(faltan)
        return faltan


def _vacio_widget(w: QWidget) -> bool:
    v = valor(w)
    return v is None or v == "" or v == 0 or (isinstance(v, str) and not v.strip())


def aviso_faltantes(l: QLabel, faltan: list[str]) -> None:
    t = tema()
    if faltan:
        l.setText(f"Faltan {len(faltan)} dato(s): " + ", ".join(faltan))
        l.setStyleSheet(f"color: {t['ambar']}; font-weight: bold;")
    else:
        l.setText("✔ Datos completos")
        l.setStyleSheet(f"color: {t['verde']};")


# ================================================================== diálogos
class Dialogo(QDialog):
    def __init__(self, padre: QWidget, titulo: str, nota: str = "", ancho: int = 520):
        super().__init__(padre)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(ancho)
        caja = QVBoxLayout(self)
        if nota:
            caja.addWidget(etiqueta(nota, color=tema()["gris"]))
        self.forma = QFormLayout()
        caja.addLayout(self.forma)
        botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        botones.button(QDialogButtonBox.StandardButton.Ok).setText("Guardar")
        botones.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        caja.addWidget(botones)

    def fila(self, texto: str, w: QWidget) -> QWidget:
        self.forma.addRow(texto, w)
        return w


def valor(w: QWidget) -> Any:
    if isinstance(w, CampoFecha):
        return w.valor()
    if isinstance(w, QComboBox):
        return w.currentData()
    if isinstance(w, QPlainTextEdit):
        return w.toPlainText()
    if isinstance(w, QCheckBox):
        return w.isChecked()
    if isinstance(w, QDoubleSpinBox):
        return w.value()
    return w.text()


def combo_catalogo(filas: list[dict[str, Any]], seleccion: Any = None, vacio: str = "— Sin asignar —") -> QComboBox:
    c = QComboBox()
    c.addItem(vacio, None)
    for f in filas:
        c.addItem(f["nombre"], f["id"])
    fijar_combo(c, seleccion)
    return c


class AsistenteEvidencia(QWizard):
    """«Recibir evidencia» en 3 pasos: dispositivo → entrega → hash."""

    def __init__(self, padre: QWidget, identificador: str):
        super().__init__(padre)
        self.setWindowTitle(f"Recibir evidencia — {identificador}")
        self.setMinimumSize(620, 460)
        self.setButtonText(QWizard.WizardButton.NextButton, "Siguiente")
        self.setButtonText(QWizard.WizardButton.BackButton, "Atrás")
        self.setButtonText(QWizard.WizardButton.FinishButton, "Registrar")
        self.setButtonText(QWizard.WizardButton.CancelButton, "Cancelar")

        p1 = QWizardPage()
        p1.setTitle("1. ¿Qué se recibe?")
        p1.setSubTitle("Datos del dispositivo o archivo. Se le asigna el identificador " + identificador + ".")
        f1 = QFormLayout(p1)
        self.tipo = QComboBox()
        self.tipo.setEditable(True)
        self.tipo.addItems(TIPOS_DISPOSITIVO)
        self.marca, self.modelo, self.serie, self.imei = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.descripcion = texto_largo(alto=50, ayuda="Color, capacidad, daños visibles, accesorios…")
        self.estado = QLineEdit()
        self.estado.setPlaceholderText("Encendido / apagado, con o sin batería, embalaje íntegro…")
        for t, w in (("Tipo", self.tipo), ("Marca", self.marca), ("Modelo", self.modelo), ("Número de serie", self.serie),
                     ("IMEI (teléfonos)", self.imei), ("Descripción", self.descripcion), ("Estado al recibir", self.estado)):
            f1.addRow(t, w)
        self.p1 = Pendientes()
        self.p1.vigilar(f1, [self.marca, self.modelo, self.serie, self.imei], "Identificación del dispositivo")
        self.p1.vigilar(f1, [self.estado], "Estado al recibir")

        p2 = QWizardPage()
        p2.setTitle("2. ¿Quién la entrega?")
        p2.setSubTitle("Queda registrada la entrega y su recepción por usted (cadena de custodia, CNPP art. 227).")
        f2 = QFormLayout(p2)
        self.entrega = QLineEdit()
        self.entrega.setPlaceholderText("Nombre de quien entrega")
        self.institucion = QLineEdit()
        self.institucion.setPlaceholderText("Fiscalía, despacho, empresa, particular…")
        self.inicio = combo(INICIO_CC, "aportacion")
        self.embalaje = combo({k: k.capitalize() for k in EMBALAJE}, "bolsa")
        self.observaciones = texto_largo(alto=50, ayuda="Sellos, etiquetas, cualquier alteración del embalaje")
        self.irreproducible = QCheckBox("El análisis no podrá repetirse (memoria RAM, nube, sitio web…)")
        for t, w in (("Entrega", self.entrega), ("Institución", self.institucion), ("Inicio de la cadena", self.inicio),
                     ("Embalaje", self.embalaje), ("Observaciones", self.observaciones), ("", self.irreproducible)):
            f2.addRow(t, w)
        self.p2 = Pendientes()
        self.p2.vigilar(f2, [self.entrega], "Quién entrega")
        self.p2.vigilar(f2, [self.institucion], "Institución")
        self.p1.actualizar()
        self.p2.actualizar()

        p3 = QWizardPage()
        p3.setTitle("3. Huella digital (hash)")
        p3.setSubTitle("Opcional: si la evidencia es un archivo o imagen forense, se calcula su hash ahora. "
                       "Puede hacerlo después desde la pestaña Evidencias.")
        v3 = QVBoxLayout(p3)
        fila = QHBoxLayout()
        self.archivo = QLineEdit()
        self.archivo.setPlaceholderText("Sin archivo (solo registro del dispositivo)")
        self.archivo.setReadOnly(True)
        elegir = boton("Elegir archivo…", "document-open", self._elegir)
        fila.addWidget(self.archivo)
        fila.addWidget(elegir)
        v3.addLayout(fila)
        v3.addWidget(etiqueta("El archivo solo se lee; nunca se modifica. Se calculan SHA-256 y SHA-512 "
                              "(y MD5/SHA-1 por compatibilidad con formatos oficiales).", color=tema()["gris"]))
        v3.addStretch()
        for p in (p1, p2, p3):
            self.addPage(p)

    def _elegir(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Archivo de la evidencia")
        if ruta:
            self.archivo.setText(ruta)

    def validateCurrentPage(self) -> bool:  # noqa: N802 (API de Qt)
        if self.currentId() == 1 and not self.entrega.text().strip():
            QMessageBox.information(self, NOMBRE, "Escriba el nombre de quien entrega la evidencia.")
            return False
        return super().validateCurrentPage()

    def datos(self) -> dict[str, Any]:
        return {"tipo": self.tipo.currentText(), "marca": self.marca.text(), "modelo": self.modelo.text(),
                "serie": self.serie.text(), "imei": self.imei.text(), "descripcion": self.descripcion.toPlainText(),
                "estado_original": self.estado.text(), "inicio": self.inicio.currentData(),
                "embalaje": self.embalaje.currentData(), "irreproducible": self.irreproducible.isChecked()}


# ================================================================== qué falta, en lenguaje claro
def _lista(detalle: str) -> str:
    return detalle.split(": ", 1)[1] if ": " in detalle else detalle


def pasos_por_hacer(etapas: list[Any], estado_caso: str) -> list[tuple[str, str, int]]:
    """Traduce la lista de verificación (Anexo 11) a instrucciones: (texto, estado, pestaña).

    estado: 'hecho' | 'pendiente' | 'atencion' | 'futuro'. Pestañas: 2 Evidencias, 3 Dictamen, 5 Legalidad.
    """
    salida: list[tuple[str, str, int]] = []
    cerrando = estado_caso in ("entregado", "concluido")
    for et in etapas:
        k, hecho = et.clave, et.estado == "hecho"
        if k == "A":
            salida.append(("Legalidad del acto revisada" if hecho else
                           "Revise los datos de legalidad del acto (esta pestaña, arriba)",
                           "hecho" if hecho else ("atencion" if et.estado == "atencion" else "pendiente"), 5))
        elif k == "C":
            salida.append((f"Evidencia registrada ({et.detalle})" if hecho else
                           "Registre la evidencia recibida → pestaña Evidencias, botón «Recibir evidencia»",
                           "hecho" if hecho else "pendiente", 2))
        elif k == "D" and not hecho and et.detalle:
            salida.append((f"Documente (foto o escrito) la evidencia {_lista(et.detalle)} → pestaña Evidencias", "pendiente", 2))
        elif k == "E" and not hecho and et.detalle:
            salida.append((f"Registre la entrega y recepción de {_lista(et.detalle)} → pestaña Evidencias, "
                           "botón «Movimiento de custodia»", "pendiente", 2))
        elif k == "F" and not hecho and et.detalle:
            if et.estado == "atencion":
                salida.append((f"¡El hash NO coincide en {_lista(et.detalle)}! Revise y anote la circunstancia "
                               "→ pestaña Evidencias", "atencion", 2))
            else:
                salida.append((f"Falta la copia forense y su huella digital de {_lista(et.detalle)} → pestaña "
                               "Evidencias, botón «Elegir archivo de la copia»", "pendiente", 2))
        elif k in ("D", "E", "F") and hecho:
            salida.append(({"D": "Evidencias documentadas", "E": "Cadena de custodia registrada",
                            "F": "Huella digital (hash) de las copias registrada"}[k], "hecho", 2))
        elif k == "F2":
            if hecho:
                salida.append(("Conclusiones del dictamen redactadas", "hecho", 3))
            elif estado_caso != "recibido":
                salida.append(("Escriba las conclusiones → pestaña Dictamen", "pendiente", 3))
            else:
                salida.append(("Más adelante: redactar las conclusiones del dictamen", "futuro", 3))
        elif k == "G":
            if hecho:
                salida.append(("Salida definitiva de las evidencias registrada", "hecho", 2))
            elif cerrando:
                salida.append(("Registre la salida definitiva (devolución o entrega) de cada evidencia → pestaña "
                               "Evidencias, «Movimiento de custodia»", "pendiente", 2))
            else:
                salida.append(("Al concluir: registrar la salida definitiva de las evidencias", "futuro", 2))
        elif k == "B":
            salida.append(("Bitácora íntegra: nadie ha alterado los registros" if hecho else
                           f"¡La bitácora fue alterada! {et.detalle}", "hecho" if hecho else "atencion", 5))
    return salida


def etiqueta_lista(texto: str, color: str) -> QListWidgetItem:
    it = QListWidgetItem(texto)
    it.setForeground(QColor(color))
    f = it.font()
    f.setBold(True)
    it.setFont(f)
    it.setFlags(Qt.ItemFlag.ItemIsEnabled)
    return it


# ================================================================== páginas
class PaginaInicio(QWidget):
    def __init__(self, v: "VentanaPrincipal"):
        super().__init__()
        self.v = v
        lay = QVBoxLayout(self)
        self.saludo = etiqueta(tam=16, negrita=True)
        lay.addWidget(self.saludo)
        fila_perfil = QHBoxLayout()
        self.aviso_perfil = etiqueta()
        self.b_perfil = boton("Completar perfil", "user-identity", lambda: v.ir(6))
        fila_perfil.addWidget(self.aviso_perfil, 1)
        fila_perfil.addWidget(self.b_perfil)
        lay.addLayout(fila_perfil)
        rejilla = QGridLayout()
        self.t_activos = Tarjeta("Casos activos")
        self.t_vencen = Tarjeta("Vencen esta semana")
        self.t_audiencias = Tarjeta("Audiencias (30 días)")
        self.t_cobrar = Tarjeta("Por cobrar")
        for i, t in enumerate((self.t_activos, self.t_vencen, self.t_audiencias, self.t_cobrar)):
            rejilla.addWidget(t, 0, i)
        lay.addLayout(rejilla)
        fila = QHBoxLayout()
        fila.addWidget(boton("Nuevo caso", "document-new", v.nuevo_caso, principal=True))
        fila.addWidget(boton("Ver casos", "folder", lambda: v.ir(1)))
        fila.addStretch()
        lay.addLayout(fila)
        divisor = QSplitter(Qt.Orientation.Horizontal)
        g1 = QGroupBox("Atender primero (fechas límite)")
        l1 = QVBoxLayout(g1)
        self.urgentes = tabla(["Folio", "Caso", "Cliente", "Fecha límite", "Faltan"])
        self.urgentes.doubleClicked.connect(lambda: v.abrir_caso(dato_seleccionado(self.urgentes)))
        l1.addWidget(self.urgentes)
        g2 = QGroupBox("Próximos eventos")
        l2 = QVBoxLayout(g2)
        self.eventos = tabla(["Fecha", "Hora", "Evento", "Caso"])
        self.eventos.doubleClicked.connect(lambda: v.abrir_caso(dato_seleccionado(self.eventos)))
        l2.addWidget(self.eventos)
        divisor.addWidget(g1)
        divisor.addWidget(g2)
        divisor.setSizes([620, 420])
        lay.addWidget(divisor, 1)

    def recargar(self) -> None:
        t, a = tema(), self.v.adm
        perito = a.base.perito()["nombre"]
        self.saludo.setText(f"Hola{', ' + perito.split()[0] if perito else ''}. Esto es lo que requiere atención.")
        falta_perfil = faltantes_perfil(a.base.perito())
        self.aviso_perfil.setVisible(bool(falta_perfil))
        self.b_perfil.setVisible(bool(falta_perfil))
        if falta_perfil:
            self.aviso_perfil.setText("Su perfil de perito está incompleto (aparece en el Registro de Cadena de Custodia y "
                                      "en el dictamen). Falta: " + ", ".join(falta_perfil))
            self.aviso_perfil.setStyleSheet(f"color: {t['ambar']}; font-weight: bold;")
        tb = a.tablero()
        self.t_activos.fijar(str(tb.activos))
        self.t_vencen.fijar(str(tb.vencen_semana) + (f"  (+{tb.vencidos} vencidos)" if tb.vencidos else ""),
                            t["rojo"] if tb.vencen_semana or tb.vencidos else "")
        self.t_audiencias.fijar(str(tb.audiencias_proximas))
        self.t_cobrar.fijar(moneda(tb.por_cobrar), t["oro"] if tb.por_cobrar else "")
        casos = [c for c in a.casos(filtro="activos") if c["fecha_limite"]][:12]
        colores = {(r, 4): t["rojo"] for r, c in enumerate(casos) if (dias_restantes(c["fecha_limite"]) or 99) <= 7}
        llenar(self.urgentes, [[c["folio_interno"], c["titulo"], c["cliente"] or c["autoridad"],
                                fecha_corta(c["fecha_limite"]), texto_dias(c["fecha_limite"])] for c in casos],
               [c["id"] for c in casos], colores)
        evs = [e for e in a.agenda(dias=30) if e["origen"] == "evento"][:12]
        llenar(self.eventos, [[fecha_corta(e["fecha"]), e["hora"] or "—", TIPOS_EVENTO.get(e["tipo"], e["tipo"]),
                               e["folio_interno"] or "—"] for e in evs], [e["expediente_id"] for e in evs])


class PaginaCasos(QWidget):
    FILTROS = {"activos": "Activos", "vencen": "Vencen en 7 días (y vencidos)", "todos": "Todos",
               **{k: v for k, v in ESTADOS_TEXTO.items()}, "cancelados": "Cancelados"}

    def __init__(self, v: "VentanaPrincipal"):
        super().__init__()
        self.v = v
        lay = QVBoxLayout(self)
        lay.addWidget(etiqueta("Casos", tam=16, negrita=True))
        fila = QHBoxLayout()
        self.buscar = QLineEdit()
        self.buscar.setPlaceholderText("Buscar por folio, título, cliente, abogado o expediente")
        self.buscar.textChanged.connect(self.recargar)
        self.filtro = combo(self.FILTROS, "activos")
        self.filtro.currentIndexChanged.connect(self.recargar)
        fila.addWidget(self.buscar, 3)
        fila.addWidget(self.filtro, 1)
        fila.addWidget(boton("Nuevo caso", "document-new", v.nuevo_caso, principal=True))
        lay.addLayout(fila)
        self.tabla = tabla(["Folio", "Caso", "Cliente / autoridad", "Materia", "Prioridad", "Fecha límite", "Estado",
                            "Datos"])
        self.tabla.doubleClicked.connect(lambda: v.abrir_caso(dato_seleccionado(self.tabla)))
        lay.addWidget(self.tabla)
        lay.addWidget(etiqueta("Doble clic para abrir el caso. «Datos» indica cuántos datos faltan por capturar.",
                               color=tema()["gris"]))

    def recargar(self) -> None:
        casos = self.v.adm.casos(self.buscar.text(), self.filtro.currentData())
        colores: dict[tuple[int, int], str] = {}
        faltas = [sum(len(x) for x in faltantes(c).values()) for c in casos]
        for r, c in enumerate(casos):
            colores[(r, 7)] = tema()["ambar"] if faltas[r] else tema()["verde"]
            colores[(r, 4)] = color_prioridad(c["prioridad"])
            colores[(r, 6)] = color_estado(c["estado"])
            d = dias_restantes(c["fecha_limite"])
            if d is not None and d <= 7 and c["estado"] in ("recibido", "en_analisis", "dictaminado"):
                colores[(r, 5)] = tema()["rojo"]
        llenar(self.tabla, [[c["folio_interno"], c["titulo"], c["cliente"] or c["autoridad"], c["materia"],
                             PRIORIDADES.get(c["prioridad"], c["prioridad"]),
                             f"{fecha_corta(c['fecha_limite'])}  ({texto_dias(c['fecha_limite'])})" if c["fecha_limite"] else "—",
                             "Cancelado" if c["cancelado"] else ESTADOS_TEXTO[c["estado"]],
                             f"Faltan {faltas[r]}" if faltas[r] else "✔ Completos"] for r, c in enumerate(casos)],
               [c["id"] for c in casos], colores)


class PaginaFicha(QWidget):
    """Ficha del caso: encabezado, avance, acciones y pestañas."""

    def __init__(self, v: "VentanaPrincipal"):
        super().__init__()
        self.v = v
        self.eid: int | None = None
        lay = QVBoxLayout(self)
        cab = QHBoxLayout()
        volver = QToolButton()
        volver.setIcon(QIcon.fromTheme("go-previous"))
        volver.setText("Casos")
        volver.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        volver.clicked.connect(lambda: v.ir(1))
        cab.addWidget(volver)
        self.titulo = etiqueta(tam=15, negrita=True)
        cab.addWidget(self.titulo, 1)
        self.chips = QHBoxLayout()
        cab.addLayout(self.chips)
        lay.addLayout(cab)
        self.subtitulo = etiqueta(color=tema()["gris"])
        lay.addWidget(self.subtitulo)
        self.pasos = QHBoxLayout()
        lay.addLayout(self.pasos)
        acciones = QHBoxLayout()
        acciones.addWidget(boton("Recibir evidencia", "go-down", self.recibir_evidencia, principal=True))
        acciones.addWidget(boton("Agregar nota", "document-edit", self.agregar_nota))
        acciones.addWidget(boton("Agendar", "appointment-new", self.agendar))
        acciones.addWidget(boton("Registrar pago", "wallet-open", self.registrar_pago))
        self.b_estado = boton("Cambiar estado", "view-refresh")
        menu = QMenu(self)
        menu.addAction("Aceptación del cargo (hoy)", self.aceptar_cargo)
        menu.addSeparator()
        for clave, texto in ESTADOS_TEXTO.items():
            menu.addAction(texto, lambda c=clave: self.cambiar_estado(c))
        menu.addSeparator()
        menu.addAction("Cancelar caso…", self.cancelar)
        self.b_estado.setMenu(menu)
        acciones.addWidget(self.b_estado)
        imprimir = boton("Imprimir reporte", "document-print")
        m_imp = QMenu(self)
        m_imp.addAction("Abrir reporte para imprimir", lambda: self.reporte(False, abrir=True))
        m_imp.addAction("Abrir reporte con honorarios", lambda: self.reporte(True, abrir=True))
        m_imp.addSeparator()
        m_imp.addAction("Guardar reporte como…", lambda: self.reporte(False, abrir=False))
        imprimir.setMenu(m_imp)
        imprimir.setToolTip("Reporte completo del caso para el expediente físico (sin honorarios)")
        acciones.addWidget(imprimir)
        mas = boton("Más", "application-menu")
        menu2 = QMenu(self)
        menu2.addAction("Generar borrador de dictamen (PDF)…", lambda: v.exportar(self.eid, "pdf_dictamen"))
        menu2.addAction("Registro de Cadena de Custodia (PDF)…", lambda: v.exportar(self.eid, "pdf_custodia"))
        menu2.addAction("Cadena de custodia (CSV)…", lambda: v.exportar(self.eid, "csv"))
        menu2.addAction("Expediente completo (JSON)…", lambda: v.exportar(self.eid, "json"))
        menu2.addSeparator()
        menu2.addAction("Abrir carpeta del caso", lambda: abrir_carpeta(v.adm.caso(self.eid)["carpeta"]))
        mas.setMenu(menu2)
        acciones.addWidget(mas)
        acciones.addStretch()
        lay.addLayout(acciones)

        self.pest = QTabWidget()
        self.pest.addTab(self._resumen(), "Resumen")
        self.pest.addTab(self._seguimiento(), "Seguimiento")
        self.pest.addTab(self._evidencias(), "Evidencias")
        self.pest.addTab(self._dictamen(), "Dictamen")
        self.pest.addTab(self._cobro(), "Honorarios")
        self.pest.addTab(self._legal(), "Legalidad y bitácora")
        lay.addWidget(self.pest)
        self.cliente.currentIndexChanged.connect(self.p_cobro.actualizar)

    # ------------------------------------------------------------- pestañas
    def _resumen(self) -> QWidget:
        w = QWidget()
        vv = QVBoxLayout(w)
        self.aviso_resumen = etiqueta()
        vv.addWidget(self.aviso_resumen)
        h = QHBoxLayout()
        vv.addLayout(h)
        izq, der = QFormLayout(), QFormLayout()
        self.r: dict[str, QWidget] = {
            "titulo": QLineEdit(), "autoridad": QLineEdit(), "numero": QLineEdit(), "carpeta_investigacion": QLineEdit(),
            "materia": combo(MATERIAS), "especialidad": QLineEdit(), "prioridad": combo(PRIORIDADES),
            "contraparte": QLineEdit(),
            "fecha_contratacion": CampoFecha(), "fecha_aceptacion_cargo": CampoFecha(), "fecha_limite": CampoFecha(),
            "fecha_audiencia": CampoFecha(), "fecha_entrega": CampoFecha(),
            "objetivo": texto_largo(alto=60, ayuda="De qué trata el caso, antecedentes"),
            "preguntas": texto_largo(alto=80, ayuda="Lo que se pide determinar: una pregunta por línea"),
        }
        self.cliente = QComboBox()
        self.abogado = QComboBox()
        for t, k in (("Título", "titulo"), ("Autoridad / juzgado", "autoridad"), ("Expediente", "numero"),
                     ("Carpeta de investigación", "carpeta_investigacion"), ("Materia", "materia"),
                     ("Especialidad", "especialidad"), ("Prioridad", "prioridad"), ("Contraparte", "contraparte")):
            izq.addRow(t, self.r[k])
        izq.insertRow(1, "Cliente", self.cliente)
        izq.insertRow(2, "Abogado", self.abogado)
        for t, k in (("Contratación", "fecha_contratacion"), ("Aceptación del cargo", "fecha_aceptacion_cargo"),
                     ("Fecha límite", "fecha_limite"), ("Audiencia", "fecha_audiencia"), ("Entrega", "fecha_entrega"),
                     ("Descripción", "objetivo"), ("Planteamiento", "preguntas")):
            der.addRow(t, self.r[k])
        caja_izq, caja_der = QWidget(), QWidget()
        caja_izq.setLayout(izq)
        caja_der.setLayout(der)
        h.addWidget(caja_izq, 1)
        col = QVBoxLayout()
        col.addWidget(caja_der)
        col.addWidget(boton("Guardar cambios", "document-save", self.guardar_resumen, principal=True),
                      alignment=Qt.AlignmentFlag.AlignRight)
        h.addLayout(col, 1)
        self.p_resumen = Pendientes(lambda f: self._contador(0, "Resumen", f, self.aviso_resumen))
        self.p_resumen.vigilar(izq, [self.r["titulo"]], "Título")
        self.p_resumen.vigilar(izq, [self.cliente, self.r["autoridad"]], "Cliente o autoridad",
                               lambda: self.cliente.currentData() is None and not self.r["autoridad"].text().strip())
        self.p_resumen.vigilar(izq, [self.r["numero"]], "Expediente")
        for k, t in (("fecha_aceptacion_cargo", "Aceptación del cargo"), ("fecha_limite", "Fecha límite"),
                     ("objetivo", "Descripción"), ("preguntas", "Planteamiento")):
            self.p_resumen.vigilar(der, [self.r[k]], t)
        return w

    def _contador(self, indice: int, nombre: str, faltan: list[str], aviso: QLabel) -> None:
        self._marcar_pestana(indice, nombre, len(faltan))
        aviso_faltantes(aviso, faltan)

    def _marcar_pestana(self, indice: int, nombre: str, pendientes: int) -> None:
        """Pestaña con datos por llenar: «● Nombre (n)» en dorado; completa: texto normal."""
        barra = self.pest.tabBar()
        if pendientes:
            self.pest.setTabText(indice, f"● {nombre} ({pendientes})")
            barra.setTabTextColor(indice, QColor(tema()["ambar"]))
            self.pest.setTabToolTip(indice, f"Faltan {pendientes} dato(s) por capturar en esta pestaña")
        else:
            self.pest.setTabText(indice, nombre)
            barra.setTabTextColor(indice, self.pest.palette().color(QPalette.ColorRole.WindowText))
            self.pest.setTabToolTip(indice, "")

    def _seguimiento(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        fila = QHBoxLayout()
        fila.addWidget(boton("Agregar nota", "document-edit", self.agregar_nota))
        fila.addWidget(boton("Agendar", "appointment-new", self.agendar))
        fila.addStretch()
        v.addLayout(fila)
        divisor = QSplitter(Qt.Orientation.Vertical)
        g1 = QGroupBox("Notas y acontecimientos")
        l1 = QVBoxLayout(g1)
        self.l_notas = QListWidget()
        self.l_notas.setWordWrap(True)
        l1.addWidget(self.l_notas)
        g2 = QGroupBox("Agenda del caso")
        l2 = QVBoxLayout(g2)
        self.t_agenda = tabla(["Fecha", "Hora", "Evento", "Lugar", "Nota"])
        l2.addWidget(self.t_agenda)
        divisor.addWidget(g1)
        divisor.addWidget(g2)
        v.addWidget(divisor)
        return w

    def _evidencias(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        fila = QHBoxLayout()
        fila.addWidget(boton("Recibir evidencia", "go-down", self.recibir_evidencia, principal=True))
        fila.addWidget(boton("Movimiento de custodia…", "go-next", lambda: self.movimiento("acceso")))
        mas = boton("Más", "application-menu")
        m = QMenu(self)
        m.addAction("Peritaje irreproducible: notificación a la defensa…", self.notificacion)
        m.addAction("Esta evidencia no tiene copia digital (no aplica huella)…", self.no_aplica)
        mas.setMenu(m)
        fila.addWidget(mas)
        fila.addStretch()
        v.addLayout(fila)
        self.aviso_evid = etiqueta()
        v.addWidget(self.aviso_evid)
        divisor = QSplitter(Qt.Orientation.Vertical)
        self.t_evid = tabla(["ID", "Evidencia", "Serie / IMEI", "Siguiente paso"])
        self.t_evid.itemSelectionChanged.connect(self.detalle_evidencia)
        divisor.addWidget(self.t_evid)
        abajo = QWidget()
        va = QVBoxLayout(abajo)
        self.g_pasos = QGroupBox("Pasos de la evidencia seleccionada")
        self.l_pasos = QGridLayout(self.g_pasos)
        va.addWidget(self.g_pasos)
        detalle = QTabWidget()
        self.t_hashes = tabla(["Momento", "Fecha y hora", "Archivo", "SHA-256"])
        self.t_movs = tabla(["Fecha y hora", "Movimiento", "Nombre", "Institución", "Observaciones"])
        detalle.addTab(self.t_movs, "Detalle: cadena de custodia")
        detalle.addTab(self.t_hashes, "Detalle: huellas digitales (hash)")
        va.addWidget(detalle)
        divisor.addWidget(abajo)
        divisor.setSizes([150, 450])
        v.addWidget(divisor)
        return w

    def _dictamen(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(etiqueta("Conclusiones técnicas y puntuales a cada pregunta, sin calificaciones jurídicas. "
                             "Incluya también los hallazgos que no favorecen a quien solicita.", color=tema()["gris"]))
        self.aviso_dictamen = etiqueta()
        v.addWidget(self.aviso_dictamen)
        f = QFormLayout()
        self.dic = {"resultados": texto_largo(alto=80, ayuda="Hallazgos con ruta, fecha, hora y zona horaria"),
                    "interpretacion": texto_largo(alto=80, ayuda="Qué significan técnicamente"),
                    "conclusiones": texto_largo(alto=80, ayuda="Respuesta a cada pregunta"),
                    "limitaciones": texto_largo(alto=50, ayuda="Lo que no se pudo examinar y por qué")}
        for t, k in (("Resultados", "resultados"), ("Interpretación", "interpretacion"),
                     ("Conclusiones", "conclusiones"), ("Limitaciones", "limitaciones")):
            f.addRow(t, self.dic[k])
        v.addLayout(f)
        self.p_dictamen = Pendientes(lambda fl: self._contador(3, "Dictamen", fl, self.aviso_dictamen))
        for k, t in (("resultados", "Resultados"), ("interpretacion", "Interpretación"),
                     ("conclusiones", "Conclusiones"), ("limitaciones", "Limitaciones")):
            self.p_dictamen.vigilar(f, [self.dic[k]], t, aplica=lambda: getattr(self, "_estado", "recibido") != "recibido")
        fila = QHBoxLayout()
        fila.addWidget(boton("Guardar", "document-save", self.guardar_dictamen, principal=True))
        fila.addWidget(boton("Generar borrador de dictamen (PDF)…", "application-pdf",
                             lambda: self.v.exportar(self.eid, "pdf_dictamen")))
        fila.addStretch()
        v.addLayout(fila)
        return w

    def _cobro(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        fila = QHBoxLayout()
        fila.addWidget(QLabel("Honorarios pactados:"))
        self.honorarios = QDoubleSpinBox()
        self.honorarios.setMaximum(99_999_999)
        self.honorarios.setPrefix("$ ")
        self.honorarios.setGroupSeparatorShown(True)
        fila.addWidget(self.honorarios)
        fila.addWidget(boton("Guardar", "document-save", self.guardar_honorarios))
        fila.addSpacing(20)
        self.l_saldo = etiqueta(negrita=True)
        fila.addWidget(self.l_saldo, 1)
        fila.addWidget(boton("Registrar pago", "wallet-open", self.registrar_pago, principal=True))
        v.addLayout(fila)
        self.aviso_cobro = etiqueta()
        v.addWidget(self.aviso_cobro)
        self.p_cobro = Pendientes(lambda fl: self._contador(4, "Honorarios", fl, self.aviso_cobro))
        self.p_cobro.vigilar(None, [self.honorarios], "Honorarios pactados",
                             aplica=lambda: self.cliente.currentData() is not None)
        self.t_pagos = tabla(["Fecha", "Monto", "Concepto", "Forma de pago"])
        v.addWidget(self.t_pagos)
        v.addWidget(etiqueta("Los pagos no se borran ni se modifican: para corregir, registre un ajuste con monto negativo.",
                             color=tema()["gris"]))
        return w

    def _legal(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        f = QFormLayout()
        self.lg = {"tipo_acto": combo(TIPOS_ACTO), "fundamento": QLineEdit(), "orden_judicial": QLineEdit(),
                   "consentimiento": QLineEdit()}
        self.lg["fundamento"].setPlaceholderText("Artículo y fracción, p. ej. CNPP art. 251 fr. VII")
        self.lg["orden_judicial"].setPlaceholderText("Número, juez y fecha")
        self.lg["consentimiento"].setPlaceholderText("Titular, fecha y documento firmado")
        for t, k in (("Tipo de acto", "tipo_acto"), ("Fundamento", "fundamento"), ("Orden judicial", "orden_judicial"),
                     ("Consentimiento del titular", "consentimiento")):
            f.addRow(t, self.lg[k])
        v.addLayout(f)
        self.aviso_legal = etiqueta()
        v.addWidget(self.aviso_legal)
        exigible = lambda: self.lg["tipo_acto"].currentData() in ("sin_control", "con_control")  # noqa: E731
        self.p_legal = Pendientes(lambda fl: self._contador(5, "Legalidad y bitácora", fl, self.aviso_legal))
        self.p_legal.vigilar(f, [self.lg["fundamento"]], "Fundamento", aplica=exigible)
        self.p_legal.vigilar(f, [self.lg["orden_judicial"], self.lg["consentimiento"]], "Orden judicial o consentimiento",
                             lambda: not self.lg["orden_judicial"].text().strip() and not self.lg["consentimiento"].text().strip(),
                             aplica=exigible)
        self.lg["tipo_acto"].currentIndexChanged.connect(self.p_legal.actualizar)
        fila = QHBoxLayout()
        fila.addWidget(boton("Guardar", "document-save", self.guardar_legal))
        fila.addWidget(boton("Verificar bitácora", "security-high", self.verificar_bitacora))
        fila.addStretch()
        v.addLayout(fila)
        divisor = QSplitter(Qt.Orientation.Vertical)
        self.l_avisos = QListWidget()
        self.l_avisos.setWordWrap(True)
        self.l_avisos.itemDoubleClicked.connect(
            lambda it: self.pest.setCurrentIndex(it.data(Qt.ItemDataRole.UserRole))
            if it.data(Qt.ItemDataRole.UserRole) is not None else None)
        divisor.addWidget(self.l_avisos)
        self.t_bit = tabla(["#", "Fecha y hora", "Usuario", "Acción", "Detalle"])
        divisor.addWidget(self.t_bit)
        v.addWidget(divisor)
        return w

    # ------------------------------------------------------------- carga
    def cargar(self, eid: int) -> None:
        self.eid = eid
        self.refrescar()

    def refrescar(self) -> None:
        a, t = self.v.adm, tema()
        c = a.caso(self.eid)
        self.titulo.setText(f"{c['folio_interno']} · {c['titulo'] or 'Sin título'}")
        vaciar(self.chips)
        self.chips.addWidget(chip("Cancelado" if c["cancelado"] else ESTADOS_TEXTO[c["estado"]],
                                  t["rojo"] if c["cancelado"] else color_estado(c["estado"])))
        self.chips.addWidget(chip(f"Prioridad {PRIORIDADES.get(c['prioridad'], '')}", color_prioridad(c["prioridad"])))
        partes = [x for x in (c["cliente"], c["abogado"] and f"Abogado: {c['abogado']}", c["autoridad"]) if x]
        if c["fecha_limite"]:
            partes.append(f"Fecha límite {fecha_corta(c['fecha_limite'])} ({texto_dias(c['fecha_limite'])})")
        self.subtitulo.setText("  ·  ".join(partes) or "Complete los datos del caso en la pestaña Resumen.")
        vaciar(self.pasos)
        for i, (_, texto, estado) in enumerate(a.avance(self.eid)):
            color = {"hecho": t["verde"], "actual": t["azul"], "pendiente": t["gris"]}[estado]
            marca = {"hecho": "✔", "actual": "●", "pendiente": "○"}[estado]
            l = QLabel(f"{marca} {texto}")
            l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            peso = "font-weight: bold;" if estado == "actual" else ""
            l.setStyleSheet(f"color: {color}; border: 1px solid {color}; border-radius: 6px; padding: 4px; {peso}")
            self.pasos.addWidget(l, 1)
        self._estado = c["estado"]
        grupos = (self.p_resumen, self.p_dictamen, self.p_cobro, self.p_legal)
        for g in grupos:
            g.pausar()
        # Resumen
        self.cliente.clear()
        self.abogado.clear()
        for cmb, filas, sel in ((self.cliente, a.clientes(), c["cliente_id"]), (self.abogado, a.abogados(), c["abogado_id"])):
            cmb.addItem("— Sin asignar —", None)
            for f in filas:
                cmb.addItem(f["nombre"], f["id"])
            fijar_combo(cmb, sel)
        for k, w in self.r.items():
            self._poner(w, c[k])
        for k, w in self.dic.items():
            self._poner(w, c[k])
        for k, w in self.lg.items():
            self._poner(w, c[k])
        self.honorarios.setValue(float(c["honorarios"] or 0))
        for g in grupos:
            g.reanudar()
        self.cargar_seguimiento()
        self.cargar_evidencias()
        self.cargar_cobro()
        self.cargar_legal()

    @staticmethod
    def _poner(w: QWidget, v: Any) -> None:
        v = "" if v is None else v
        if isinstance(w, CampoFecha):
            w.fijar(str(v))
        elif isinstance(w, QComboBox):
            fijar_combo(w, v)
        elif isinstance(w, QPlainTextEdit):
            w.setPlainText(str(v))
        else:
            w.setText(str(v))

    def cargar_seguimiento(self) -> None:
        self.l_notas.clear()
        for n in self.v.adm.notas(self.eid):
            self.l_notas.addItem(QListWidgetItem(f"{n['fecha_hora'][:16].replace('T', ' ')}  ·  "
                                                 f"{TIPOS_NOTA.get(n['tipo'], n['tipo'])}\n{n['texto']}"))
        if not self.l_notas.count():
            self.l_notas.addItem("Sin notas todavía. Use «Agregar nota» para llevar el seguimiento del caso.")
        evs = self.v.adm.agenda(dias=3650, incluir_completados=True, eid=self.eid)
        llenar(self.t_agenda, [[fecha_corta(e["fecha"]), e["hora"] or "—", TIPOS_EVENTO.get(e["tipo"], e["tipo"]),
                                e["lugar"], e["nota"]] for e in evs])

    def cargar_evidencias(self) -> None:
        t = tema()
        b = self.v.adm.base
        filas, colores = [], {}
        inds = b.indicios(self.eid)
        for r, ind in enumerate(inds):
            pasos = pasos_evidencia(b, ind["id"], self._estado)
            siguiente = next((p for p in pasos if p["estado"] in ("atencion", "pendiente")), None)
            if siguiente:
                texto, color = f"{'⚠' if siguiente['estado'] == 'atencion' else '●'} {siguiente['titulo']}", \
                    t["rojo"] if siguiente["estado"] == "atencion" else t["ambar"]
            else:
                futuro = next((p for p in pasos if p["estado"] == "futuro"), None)
                texto, color = (f"○ Después: {futuro['titulo']}", t["gris"]) if futuro else ("✔ Completa", t["verde"])
            colores[(r, 3)] = color
            filas.append([ind["identificador"], " ".join(x for x in (ind["tipo"], ind["marca"], ind["modelo"]) if x),
                          " ".join(x for x in (ind["serie"], ind["imei"]) if x) or "—", texto])
        llenar(self.t_evid, filas, [i["id"] for i in inds], colores)
        evid = inds
        por_hacer = [x for x, est, pest in pasos_por_hacer(self.v.adm.base.lista_verificacion(self.eid), self._estado)
                     if pest == 2 and est in ("pendiente", "atencion")]
        self._marcar_pestana(2, "Evidencias", len(por_hacer))
        if por_hacer:
            self.aviso_evid.setText("Falta: " + " · ".join(x.replace(" → pestaña Evidencias, ", " → ")
                                                          .replace(" → pestaña Evidencias", "") for x in por_hacer))
            self.aviso_evid.setStyleSheet(f"color: {t['ambar']}; font-weight: bold;")
        else:
            self.aviso_evid.setText("✔ Evidencias con registro, documentación, cadena de custodia y hash" if evid else "")
            self.aviso_evid.setStyleSheet(f"color: {t['verde']};")
        self.t_hashes.setRowCount(0)
        self.t_movs.setRowCount(0)
        if inds:
            self.t_evid.selectRow(0)
        else:
            self.detalle_evidencia()

    def detalle_evidencia(self) -> None:
        iid = dato_seleccionado(self.t_evid)
        vaciar_rejilla(self.l_pasos)
        if iid is None:
            self.g_pasos.setTitle("Seleccione una evidencia para ver sus pasos")
            return
        b, t = self.v.adm.base, tema()
        ind = b.indicio(iid)
        self.g_pasos.setTitle(f"Pasos de {ind['identificador']} · {ind['tipo']}")
        acciones = {
            "recepcion": ("Registrar recepción…", lambda: self.movimiento("recepcion")),
            "copia": ("Elegir archivo de la copia…", lambda: self.huella("adquisicion")),
            "verificacion": ("Verificar ahora…", lambda: self.huella("final")),
            "devolucion": ("Registrar devolución…", lambda: self.movimiento("salida_definitiva")),
        }
        for r, paso in enumerate(pasos_evidencia(b, iid, self._estado)):
            color = {"hecho": t["verde"], "pendiente": t["ambar"], "atencion": t["rojo"], "futuro": t["gris"]}[paso["estado"]]
            marca = {"hecho": "✔", "pendiente": "●", "atencion": "⚠", "futuro": "○"}[paso["estado"]]
            titulo = etiqueta(f"{marca}  {r + 1}. {paso['titulo']}", negrita=paso["estado"] in ("pendiente", "atencion"),
                              color=color)
            texto = etiqueta(paso["texto"], color=color if paso["estado"] != "hecho" else t["gris"])
            self.l_pasos.addWidget(titulo, r, 0)
            self.l_pasos.addWidget(texto, r, 1)
            if paso["estado"] != "hecho" or paso["clave"] == "verificacion":
                etiqueta_boton, fn = acciones[paso["clave"]]
                b_accion = boton(etiqueta_boton, "", fn, principal=paso["estado"] in ("pendiente", "atencion"))
                b_accion.setEnabled(paso["estado"] != "futuro" or paso["clave"] in ("verificacion", "devolucion"))
                self.l_pasos.addWidget(b_accion, r, 2)
        self.l_pasos.setColumnStretch(1, 1)
        llenar(self.t_hashes, [[MOMENTOS_HASH[h["momento"]], h["calculado_en"][:19].replace("T", " "),
                                Path(h["archivo"]).name, h["sha256"]] for h in b.hashes(iid)])
        llenar(self.t_movs, [[m["fecha_hora"][:19].replace("T", " "), TIPOS_MOVIMIENTO[m["tipo"]], m["nombre"],
                              m["institucion"], m["observaciones"]] for m in b.movimientos(iid)])

    def cargar_cobro(self) -> None:
        h, p, s = self.v.adm.saldo(self.eid)
        t = tema()
        self.l_saldo.setText(f"Pagado {moneda(p)}  ·  Saldo {moneda(s)}")
        self.l_saldo.setStyleSheet(f"color: {t['oro'] if s > 0 else t['verde']};")
        pagos = self.v.adm.pagos(self.eid)
        llenar(self.t_pagos, [[fecha_corta(x["fecha"]), moneda(x["monto"]), x["concepto"], x["forma"]] for x in pagos])

    def cargar_legal(self) -> None:
        t, b = tema(), self.v.adm.base
        self.l_avisos.clear()
        avisos = b.avisos_legalidad(self.eid)
        for a in avisos or []:
            it = QListWidgetItem(("⛔ " if a.nivel == "error" else "⚠ ") + a.texto)
            it.setForeground(QColor(t["rojo"] if a.nivel == "error" else t["ambar"]))
            self.l_avisos.addItem(it)
        self.l_avisos.addItem(etiqueta_lista("Qué falta en el caso (doble clic para ir a la pestaña):", t["gris"]))
        for texto, estado, pestana in pasos_por_hacer(b.lista_verificacion(self.eid), self._estado):
            marca = {"hecho": "✔ ", "pendiente": "● ", "atencion": "⚠ ", "futuro": "○ "}[estado]
            color = {"hecho": t["verde"], "pendiente": t["ambar"], "atencion": t["rojo"], "futuro": t["gris"]}[estado]
            it = QListWidgetItem(marca + texto)
            it.setForeground(QColor(color))
            it.setData(Qt.ItemDataRole.UserRole, pestana)
            self.l_avisos.addItem(it)
        llenar(self.t_bit, [[x["id"], x["fecha_hora"][:19].replace("T", " "), x["usuario"], x["accion"], x["detalle"]]
                            for x in b.bitacora(self.eid)])

    # ------------------------------------------------------------- acciones
    def _ok(self, f: Callable[[], Any]) -> Any:
        r = self.v.accion(f)
        if r is not None:
            self.refrescar()
            self.v.recargar_listas()
        return r

    def guardar_resumen(self) -> None:
        cambios = {k: valor(w) for k, w in self.r.items()}
        cambios["cliente_id"] = self.cliente.currentData()
        cambios["abogado_id"] = self.abogado.currentData()
        hechos = self._ok(lambda: self.v.adm.actualizar_caso(self.eid, **cambios))
        if hechos is not None:
            self.v.statusBar().showMessage("Guardado" if hechos else "Sin cambios", 4000)

    def guardar_dictamen(self) -> None:
        self._ok(lambda: self.v.adm.actualizar_caso(self.eid, **{k: valor(w) for k, w in self.dic.items()}))

    def guardar_legal(self) -> None:
        self._ok(lambda: self.v.adm.actualizar_caso(self.eid, **{k: valor(w) for k, w in self.lg.items()}))

    def guardar_honorarios(self) -> None:
        self._ok(lambda: self.v.adm.actualizar_caso(self.eid, honorarios=self.honorarios.value()))

    def agregar_nota(self) -> None:
        d = Dialogo(self, "Agregar nota")
        tipo = d.fila("Tipo", combo(TIPOS_NOTA, "nota"))
        texto = d.fila("Nota", texto_largo(alto=100, ayuda="Llamada con el abogado, acuerdo del juzgado, avance…"))
        if d.exec():
            self._ok(lambda: self.v.adm.agregar_nota(self.eid, texto.toPlainText(), tipo.currentData()))

    def agendar(self) -> None:
        self.v.agendar(self.eid)

    def registrar_pago(self) -> None:
        d = Dialogo(self, "Registrar pago")
        monto = QDoubleSpinBox()
        monto.setRange(-99_999_999, 99_999_999)
        monto.setPrefix("$ ")
        monto.setGroupSeparatorShown(True)
        d.fila("Monto", monto)
        fecha = d.fila("Fecha", CampoFecha(QDate.currentDate().toString("yyyy-MM-dd")))
        concepto = d.fila("Concepto", QLineEdit())
        concepto.setPlaceholderText("Anticipo, finiquito, ajuste…")
        forma = d.fila("Forma de pago", combo(("Transferencia", "Efectivo", "Depósito", "Tarjeta", "Otro")))
        if d.exec():
            self._ok(lambda: self.v.adm.registrar_pago(self.eid, monto.value(), concepto.text(), forma.currentData(),
                                                       fecha.valor()))

    def aceptar_cargo(self) -> None:
        self._ok(lambda: self.v.adm.aceptar_cargo(self.eid))

    def cambiar_estado(self, estado: str) -> None:
        self._ok(lambda: self.v.adm.cambiar_estado(self.eid, estado))

    def cancelar(self) -> None:
        if QMessageBox.question(self, NOMBRE, "¿Marcar este caso como cancelado? Se conserva todo su historial.") \
                == QMessageBox.StandardButton.Yes:
            def f():
                self.v.adm.actualizar_caso(self.eid, cancelado=1)
                self.v.adm.agregar_nota(self.eid, "Caso cancelado", "estado")
                return True
            self._ok(f)

    def recibir_evidencia(self) -> None:
        a = self.v.adm
        asis = AsistenteEvidencia(self, a.base.siguiente_identificador(self.eid))
        if not asis.exec():
            return
        datos, archivo = asis.datos(), asis.archivo.text()

        def registrar(r: ResultadoHash | None) -> None:
            iid = self._ok(lambda: a.recibir_evidencia(self.eid, asis.entrega.text(), asis.institucion.text(), r,
                                                       asis.observaciones.toPlainText(), **datos))
            if iid:
                self.pest.setCurrentIndex(2)
                texto = f"Evidencia {a.base.indicio(iid)['identificador']} registrada con su cadena de custodia."
                if r:
                    texto += f"\n\nSHA-256:\n{r.sha256}"
                QMessageBox.information(self, NOMBRE, texto)

        if archivo:
            calcular_hash_con_progreso(self, archivo, registrar)
        else:
            registrar(None)

    def _evidencia(self) -> int | None:
        iid = dato_seleccionado(self.t_evid)
        if iid is None:
            self.pest.setCurrentIndex(2)
            QMessageBox.information(self, NOMBRE, "Seleccione primero una evidencia en la pestaña Evidencias.")
        return iid

    def huella(self, momento: str) -> None:
        """Huella digital (hash) del archivo de la copia: inicial (adquisición) o verificación final."""
        iid = self._evidencia()
        if iid is None:
            return
        b = self.v.adm.base
        titulo = ("Archivo de la copia forense (extracción o imagen)" if momento == "adquisicion"
                  else "Vuelva a elegir el MISMO archivo de la copia para verificarlo")
        ruta, _ = QFileDialog.getOpenFileName(self, titulo, b.expediente(self.eid)["carpeta"])
        if not ruta:
            return
        if momento == "final" and not b.hashes(iid):
            momento = "adquisicion"

        def listo(r: ResultadoHash) -> None:
            if self._ok(lambda: b.registrar_hash(iid, momento, r, "PeritoMXOS Casos (hashlib)")):
                if momento == "adquisicion":
                    QMessageBox.information(self, NOMBRE, f"Huella digital registrada para «{Path(ruta).name}».\n\n"
                                            f"SHA-256:\n{r.sha256}\n\nAl terminar el análisis use «Verificar ahora» "
                                            "para demostrar que la copia no cambió.")
                else:
                    aviso = b.comparar_integridad(iid)
                    (QMessageBox.information if aviso.nivel != "error" else QMessageBox.critical)(self, NOMBRE, aviso.texto)
        calcular_hash_con_progreso(self, ruta, listo)

    def movimiento(self, tipo_inicial: str = "acceso") -> None:
        iid = self._evidencia()
        if iid is None:
            return
        b = self.v.adm.base
        perito = b.perito()
        d = Dialogo(self, f"Movimiento de custodia — {b.indicio(iid)['identificador']}",
                    "Toda persona que tenga contacto con la evidencia deja constancia (CNPP art. 227).")
        tipo = d.fila("Movimiento", combo(TIPOS_MOVIMIENTO, tipo_inicial))
        nombre = d.fila("Nombre", QLineEdit(perito["nombre"]))
        inst = d.fila("Institución", QLineEdit(perito["institucion"]))
        cargo = d.fila("Cargo", QLineEdit(perito["cargo"]))
        prop = d.fila("Propósito", QLineEdit("Devolución al término del peritaje" if tipo_inicial == "salida_definitiva" else ""))
        obs = d.fila("Observaciones", texto_largo(alto=50, ayuda="Alteraciones del embalaje o del contenido"))
        if d.exec():
            self._ok(lambda: b.registrar_movimiento(iid, tipo.currentData(), nombre.text(), inst.text(), cargo.text(),
                                                    prop.text(), obs.toPlainText()))

    def no_aplica(self) -> None:
        iid = self._evidencia()
        if iid is None:
            return
        d = Dialogo(self, "Sin copia digital", "Use esta opción solo si la evidencia no tiene una copia digital que se "
                    "pueda «huellar» (por ejemplo, un documento impreso). Queda registrado en la bitácora.")
        motivo = d.fila("Motivo", QLineEdit())
        motivo.setPlaceholderText("Documento impreso, sin contenido digital")
        if d.exec():
            self._ok(lambda: self.v.adm.base.marcar_hash_no_aplica(iid, motivo.text()))

    def notificacion(self) -> None:
        iid = self._evidencia()
        if iid is None:
            return
        b = self.v.adm.base
        d = Dialogo(self, "Peritaje irreproducible — notificación a la defensa",
                    "CNPP art. 274: el Ministerio Público notifica a la defensa para que su perito examine en "
                    "conjunto o presencie el peritaje.")
        texto = d.fila("Constancia", texto_largo(b.indicio(iid)["notificacion_defensa"], ayuda="Fecha, oficio, a quién"))
        if d.exec():
            self._ok(lambda: b.registrar_notificacion_defensa(iid, texto.toPlainText()))

    # ------------------------------------------------------------- reporte impreso
    def reporte(self, honorarios: bool, abrir: bool) -> None:
        """Reporte del caso para el expediente físico. Se guarda en la carpeta del caso y se abre en el
        visor de PDF del sistema, desde donde se imprime."""
        from .reporte import generar_reporte
        c = self.v.adm.caso(self.eid)
        nombre = f"Reporte-{c['folio_interno'].replace('/', '_')}-{QDate.currentDate().toString('yyyyMMdd')}" \
                 f"{'-honorarios' if honorarios else ''}.pdf"
        destino = Path(c["carpeta"]) / "Registros técnicos" / nombre
        if not abrir:
            ruta, _ = QFileDialog.getSaveFileName(self, "Guardar reporte del caso", str(destino), "PDF (*.pdf)")
            if not ruta:
                return
            destino = Path(ruta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        hecho = self._ok(lambda: generar_reporte(self.v.adm.base, self.eid, destino, honorarios))
        if hecho:
            ruta, huella = hecho
            self.v.statusBar().showMessage(f"Reporte guardado en {ruta} · huella {huella[:16]}…", 10000)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta)))

    def verificar_bitacora(self) -> None:
        r = self.v.adm.base.verificar_bitacora(self.eid)
        (QMessageBox.information if r.valida else QMessageBox.critical)(
            self, NOMBRE, f"{r.registros} registros — {r.motivo}" + ("" if r.valida else f"\nRegistro #{r.primer_error}"))


class PaginaAgenda(QWidget):
    def __init__(self, v: "VentanaPrincipal"):
        super().__init__()
        self.v = v
        lay = QVBoxLayout(self)
        lay.addWidget(etiqueta("Agenda", tam=16, negrita=True))
        fila = QHBoxLayout()
        self.completados = QCheckBox("Mostrar completados")
        self.completados.toggled.connect(self.recargar)
        fila.addWidget(boton("Agendar", "appointment-new", lambda: v.agendar(None), principal=True))
        fila.addWidget(boton("Marcar como completado", "dialog-ok", self.completar))
        fila.addWidget(self.completados)
        fila.addStretch()
        lay.addLayout(fila)
        self.tabla = tabla(["Fecha", "Hora", "Evento", "Caso", "Lugar", "Nota"])
        self.tabla.doubleClicked.connect(self.abrir)
        lay.addWidget(self.tabla)
        lay.addWidget(etiqueta("Incluye las fechas límite de los casos activos. Doble clic para abrir el caso.",
                               color=tema()["gris"]))
        self._filas: list[dict[str, Any]] = []

    def recargar(self) -> None:
        t = tema()
        self._filas = self.v.adm.agenda(dias=180, incluir_completados=self.completados.isChecked())
        colores = {}
        for r, e in enumerate(self._filas):
            d = dias_restantes(e["fecha"])
            if e["origen"] == "limite" or (d is not None and d <= 2):
                colores[(r, 0)] = t["rojo"] if (d is not None and d <= 2) else t["ambar"]
        llenar(self.tabla, [[fecha_corta(e["fecha"]), e["hora"] or "—", TIPOS_EVENTO.get(e["tipo"], e["tipo"]) +
                             (" ✔" if e["completado"] else ""), f"{e['folio_interno'] or ''} {e['titulo'] or ''}".strip() or "—",
                             e["lugar"], e["nota"]] for e in self._filas], list(range(len(self._filas))), colores)

    def _actual(self) -> dict[str, Any] | None:
        i = dato_seleccionado(self.tabla)
        return self._filas[i] if i is not None else None

    def completar(self) -> None:
        e = self._actual()
        if e and e["id"]:
            self.v.accion(lambda: self.v.adm.completar_evento(e["id"], True))
            self.v.recargar_listas()
        elif e:
            QMessageBox.information(self, NOMBRE, "Las fechas límite se cierran al cambiar el estado del caso.")

    def abrir(self) -> None:
        e = self._actual()
        if e and e["expediente_id"]:
            self.v.abrir_caso(e["expediente_id"])


class PaginaCatalogo(QWidget):
    def __init__(self, v: "VentanaPrincipal", tipo: str):
        super().__init__()
        self.v, self.tipo = v, tipo
        lay = QVBoxLayout(self)
        lay.addWidget(etiqueta("Clientes" if tipo == "clientes" else "Abogados", tam=16, negrita=True))
        fila = QHBoxLayout()
        fila.addWidget(boton("Agregar", "list-add", lambda: self.editar(None), principal=True))
        fila.addWidget(boton("Editar", "document-edit", lambda: self.editar(dato_seleccionado(self.tabla))))
        fila.addStretch()
        lay.addLayout(fila)
        cols = (["Nombre", "Tipo", "Teléfono", "Correo", "Casos"] if tipo == "clientes"
                else ["Nombre", "Despacho", "Cédula", "Teléfono", "Correo", "Casos"])
        self.tabla = tabla(cols)
        self.tabla.doubleClicked.connect(lambda: self.editar(dato_seleccionado(self.tabla)))
        lay.addWidget(self.tabla)
        self._filas: dict[int, dict[str, Any]] = {}

    def recargar(self) -> None:
        filas = self.v.adm.clientes() if self.tipo == "clientes" else self.v.adm.abogados()
        self._filas = {f["id"]: f for f in filas}
        if self.tipo == "clientes":
            datos = [[f["nombre"], f["tipo"].capitalize(), f["telefono"], f["email"], f["casos"]] for f in filas]
        else:
            datos = [[f["nombre"], f["despacho"], f["cedula"], f["telefono"], f["email"], f["casos"]] for f in filas]
        llenar(self.tabla, datos, [f["id"] for f in filas])

    def editar(self, rid: int | None) -> None:
        f = self._filas.get(rid, {}) if rid else {}
        d = Dialogo(self, ("Cliente" if self.tipo == "clientes" else "Abogado"))
        nombre = d.fila("Nombre", QLineEdit(f.get("nombre", "")))
        campos: dict[str, QWidget] = {}
        if self.tipo == "clientes":
            campos["tipo"] = d.fila("Tipo", combo({"persona": "Persona", "empresa": "Empresa",
                                                   "institucion": "Institución pública"}, f.get("tipo", "persona")))
        else:
            campos["despacho"] = d.fila("Despacho", QLineEdit(f.get("despacho", "")))
            campos["cedula"] = d.fila("Cédula", QLineEdit(f.get("cedula", "")))
        campos["telefono"] = d.fila("Teléfono", QLineEdit(f.get("telefono", "")))
        campos["email"] = d.fila("Correo", QLineEdit(f.get("email", "")))
        campos["notas"] = d.fila("Notas", texto_largo(f.get("notas", ""), alto=50))
        if d.exec():
            datos = {k: valor(w) for k, w in campos.items()}
            fn = self.v.adm.guardar_cliente if self.tipo == "clientes" else self.v.adm.guardar_abogado
            if self.v.accion(lambda: fn(nombre.text(), rid, **datos)) is not None:
                self.v.recargar_listas()


class PaginaHonorarios(QWidget):
    def __init__(self, v: "VentanaPrincipal"):
        super().__init__()
        self.v = v
        lay = QVBoxLayout(self)
        lay.addWidget(etiqueta("Honorarios", tam=16, negrita=True))
        self.total = etiqueta(tam=13, negrita=True)
        lay.addWidget(self.total)
        self.tabla = tabla(["Folio", "Caso", "Cliente", "Honorarios", "Pagado", "Saldo", "Estado"])
        self.tabla.doubleClicked.connect(lambda: v.abrir_caso(dato_seleccionado(self.tabla), pestana=4))
        lay.addWidget(self.tabla)
        lay.addWidget(etiqueta("Doble clic para ver los pagos del caso.", color=tema()["gris"]))

    def recargar(self) -> None:
        t = tema()
        filas = self.v.adm.cobranza()
        colores = {(r, 5): (t["oro"] if f["saldo"] > 0 else t["verde"]) for r, f in enumerate(filas)}
        llenar(self.tabla, [[f["folio"], f["titulo"], f["cliente"], moneda(f["honorarios"]), moneda(f["pagado"]),
                             moneda(f["saldo"]), ESTADOS_TEXTO.get(f["estado"], f["estado"])] for f in filas],
               [f["id"] for f in filas], colores)
        self.total.setText(f"Total por cobrar: {moneda(sum(max(f['saldo'], 0) for f in filas))}  ·  "
                           f"Cobrado: {moneda(sum(f['pagado'] for f in filas))}")


class PaginaPerfil(QWidget):
    def __init__(self, v: "VentanaPrincipal"):
        super().__init__()
        self.v = v
        lay = QVBoxLayout(self)
        lay.addWidget(etiqueta("Mi perfil de perito", tam=16, negrita=True))
        lay.addWidget(etiqueta("Aparece en el Registro de Cadena de Custodia y en los dictámenes (CNPP art. 369).",
                               color=tema()["gris"]))
        f = QFormLayout()
        self.w = {k: QLineEdit() for k in ("nombre", "cedula", "especialidad", "certificaciones", "institucion", "cargo")}
        self.w["certificaciones"].setPlaceholderText("EC1204 (CONOCER), folio…")
        for t, k in (("Nombre completo", "nombre"), ("Cédula profesional", "cedula"), ("Especialidad", "especialidad"),
                     ("Certificaciones", "certificaciones"), ("Institución / agrupación", "institucion"), ("Cargo", "cargo")):
            f.addRow(t, self.w[k])
        self.aviso = etiqueta()
        lay.addWidget(self.aviso)
        lay.addLayout(f)
        self.pend = Pendientes(lambda fl: aviso_faltantes(self.aviso, fl))
        for t, k in (("Nombre completo", "nombre"), ("Cédula profesional", "cedula"), ("Especialidad", "especialidad"),
                     ("Institución / agrupación", "institucion")):
            self.pend.vigilar(f, [self.w[k]], t)
        lay.addWidget(boton("Guardar", "document-save", self.guardar, principal=True), alignment=Qt.AlignmentFlag.AlignLeft)
        lay.addSpacing(20)
        self.info = etiqueta(color=tema()["gris"])
        lay.addWidget(self.info)
        lay.addStretch()

    def recargar(self) -> None:
        p = self.v.adm.base.perito()
        self.pend.pausar()
        for k, w in self.w.items():
            w.setText(p[k])
        self.pend.reanudar()
        self.info.setText(f"Datos: {self.v.adm.base.ruta}\nCarpetas de casos: {self.v.adm.base.carpeta_expedientes}\n"
                          "Todo se guarda solo en este equipo. Sin telemetría ni conexiones externas.")

    def guardar(self) -> None:
        if self.v.accion(lambda: self.v.adm.base.guardar_perito({k: w.text() for k, w in self.w.items()}) or True):
            self.v.statusBar().showMessage("Perfil guardado", 4000)
            self.v.recargar_listas()


# ================================================================== ventana principal
class VentanaPrincipal(QMainWindow):
    SECCIONES = (("Inicio", "go-home"), ("Casos", "folder"), ("Agenda", "view-calendar"), ("Clientes", "user-group-new"),
                 ("Abogados", "user-identity"), ("Honorarios", "wallet-open"), ("Mi perfil", "preferences-system"))

    def __init__(self, adm: Administracion):
        super().__init__()
        self.adm = adm
        self.setWindowTitle(f"{NOMBRE} {__version__}")
        self.setWindowIcon(QIcon.fromTheme("peritomxos-expedientes", QIcon.fromTheme("folder-documents")))
        self.resize(1366, 800)
        cuerpo = QWidget()
        h = QHBoxLayout(cuerpo)
        h.setContentsMargins(0, 0, 0, 0)
        self.nav = QListWidget()
        self.nav.setFixedWidth(190)
        self.nav.setSpacing(3)
        self.nav.setIconSize(QSize(22, 22))
        f = self.nav.font()
        f.setPointSize(f.pointSize() + 1)
        self.nav.setFont(f)
        for texto, icono in self.SECCIONES:
            self.nav.addItem(QListWidgetItem(QIcon.fromTheme(icono), texto))
        self.nav.currentRowChanged.connect(self._seccion)
        h.addWidget(self.nav)
        self.pila = QStackedWidget()
        self.inicio = PaginaInicio(self)
        self.lista = PaginaCasos(self)
        self.agenda_p = PaginaAgenda(self)
        self.clientes_p = PaginaCatalogo(self, "clientes")
        self.abogados_p = PaginaCatalogo(self, "abogados")
        self.honorarios_p = PaginaHonorarios(self)
        self.perfil = PaginaPerfil(self)
        self.ficha = PaginaFicha(self)
        for p in (self.inicio, self.lista, self.agenda_p, self.clientes_p, self.abogados_p, self.honorarios_p,
                  self.perfil, self.ficha):
            self.pila.addWidget(p)
        h.addWidget(self.pila, 1)
        self.setCentralWidget(cuerpo)
        menu = self.menuBar().addMenu("&Archivo")
        for texto, fn, atajo in (("Nuevo caso…", self.nuevo_caso, "Ctrl+N"), ("Buscar caso", self._buscar, "Ctrl+F"),
                                 ("Salir", self.close, "Ctrl+Q")):
            a = QAction(texto, self)
            a.setShortcut(atajo)
            a.triggered.connect(fn)
            menu.addAction(a)
        ayuda = self.menuBar().addMenu("A&yuda")
        a = QAction("Acerca de", self)
        a.triggered.connect(self.acerca_de)
        ayuda.addAction(a)
        self.nav.setCurrentRow(0)

    # ------------------------------------------------------------- navegación
    def _seccion(self, i: int) -> None:
        if i < 0:
            return
        self.pila.setCurrentIndex(i)
        pagina = self.pila.currentWidget()
        if hasattr(pagina, "recargar"):
            pagina.recargar()

    def ir(self, i: int) -> None:
        self.nav.setCurrentRow(i)
        self._seccion(i)

    def _buscar(self) -> None:
        self.ir(1)
        self.lista.buscar.setFocus()

    def abrir_caso(self, eid: int | None, pestana: int = 0) -> None:
        if eid is None:
            return
        self.ficha.cargar(eid)
        self.ficha.pest.setCurrentIndex(pestana)
        self.nav.blockSignals(True)
        self.nav.setCurrentRow(1)
        self.nav.blockSignals(False)
        self.pila.setCurrentWidget(self.ficha)

    def recargar_listas(self) -> None:
        pagina = self.pila.currentWidget()
        if pagina is not self.ficha and hasattr(pagina, "recargar"):
            pagina.recargar()

    # ------------------------------------------------------------- acciones comunes
    def accion(self, f: Callable[[], Any]) -> Any:
        try:
            return f()
        except ErrorExpediente as e:
            QMessageBox.warning(self, NOMBRE, str(e))
        except Exception as e:  # noqa: BLE001 — se muestra, nunca se oculta
            QMessageBox.critical(self, NOMBRE, f"Error inesperado:\n{e}")
        return None

    def nuevo_caso(self) -> None:
        d = Dialogo(self, "Nuevo caso", "Solo el título es obligatorio. Lo demás se completa después en la ficha del caso.")
        titulo = d.fila("Título *", QLineEdit())
        titulo.setPlaceholderText("Peritaje de teléfono celular")
        cliente = d.fila("Cliente", combo_catalogo(self.adm.clientes()))
        autoridad = d.fila("Autoridad / juzgado", QLineEdit())
        numero = d.fila("Expediente", QLineEdit())
        materia = d.fila("Materia", combo(MATERIAS, "Penal"))
        limite = d.fila("Fecha límite", CampoFecha())
        prioridad = d.fila("Prioridad", combo(PRIORIDADES, "media"))
        folio = d.fila("Folio", QLineEdit(self.adm.siguiente_folio()))
        if not d.exec():
            return
        eid = self.accion(lambda: self.adm.nuevo_caso(
            titulo.text(), folio.text(), cliente_id=cliente.currentData(), autoridad=autoridad.text(),
            numero=numero.text(), materia=materia.currentData(), fecha_limite=limite.valor(),
            prioridad=prioridad.currentData(), fecha_contratacion=QDate.currentDate().toString("yyyy-MM-dd")))
        if eid:
            self.abrir_caso(eid)

    def agendar(self, eid: int | None) -> None:
        d = Dialogo(self, "Agendar")
        caso = d.fila("Caso", combo_catalogo([{"id": c["id"], "nombre": f"{c['folio_interno']} · {c['titulo']}"}
                                              for c in self.adm.casos(filtro="activos")], eid, "— Sin caso —"))
        tipo = d.fila("Tipo", combo(TIPOS_EVENTO, "audiencia"))
        fecha = d.fila("Fecha", CampoFecha(QDate.currentDate().toString("yyyy-MM-dd")))
        hora = d.fila("Hora", QLineEdit())
        hora.setPlaceholderText("10:00")
        lugar = d.fila("Lugar", QLineEdit())
        nota = d.fila("Nota", QLineEdit())
        if d.exec() and self.accion(lambda: self.adm.agendar(fecha.valor(), tipo.currentData(), caso.currentData(),
                                                             hora.text(), lugar.text(), nota.text())):
            if self.pila.currentWidget() is self.ficha:
                self.ficha.refrescar()
            self.recargar_listas()

    def exportar(self, eid: int | None, tipo: str) -> None:
        if eid is None:
            return
        c = self.adm.caso(eid)
        nombres = {"pdf_custodia": ("Registro-Cadena-Custodia", "pdf", "PDF (*.pdf)"),
                   "pdf_dictamen": ("Dictamen-borrador", "pdf", "PDF (*.pdf)"),
                   "csv": ("Cadena-Custodia", "csv", "CSV (*.csv)"), "json": ("Expediente", "json", "JSON (*.json)")}
        base_nombre, ext, filtro = nombres[tipo]
        carpeta = Path(c["carpeta"]) / {"pdf_dictamen": "Dictámenes", "pdf_reporte": "Registros técnicos"}.get(
            tipo, "Cadena de custodia")
        sugerido = carpeta / f"{base_nombre}-{c['folio_interno'].replace('/', '_')}.{ext}"
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar como", str(sugerido), filtro)
        if not ruta:
            return
        b = self.adm.base
        funciones = {"pdf_custodia": lambda: exportar.exportar_pdf(b, eid, ruta, "custodia"),
                     "pdf_dictamen": lambda: exportar.exportar_pdf(b, eid, ruta, "dictamen"),
                     "csv": lambda: exportar.exportar_csv_custodia(b, eid, ruta),
                     "json": lambda: exportar.exportar_json(b, eid, ruta)}
        hecho = self.accion(funciones[tipo])
        if hecho:
            self.ficha.refrescar()
            self.statusBar().showMessage(f"Guardado y registrado en la bitácora: {hecho}", 8000)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(hecho)))

    def acerca_de(self) -> None:
        QMessageBox.about(self, NOMBRE, f"<h3>{NOMBRE} {__version__}</h3>"
                          "<p>Administración de casos periciales y cadena de custodia de evidencia digital.</p>"
                          "<p>Comunidad de Peritos en Informática Forense México<br>"
                          "<a href='https://www.informaticoforense.mx/'>www.informaticoforense.mx</a></p>"
                          "<p>Los datos se guardan solo en este equipo. Sin telemetría ni conexiones externas.</p>")


def instalar_menu() -> int:
    """Agrega «PeritoMXOS Casos» al menú de aplicaciones del usuario (instalación con pipx)."""
    destino = Path.home() / ".local/share/applications/org.peritomxos.Expedientes.desktop"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("[Desktop Entry]\nType=Application\nName=PeritoMXOS Casos\n"
                       "GenericName=Administración de casos periciales\n"
                       "Comment=Casos, agenda, clientes, honorarios, evidencias y cadena de custodia\n"
                       "Exec=peritomxos-casos\nIcon=peritomxos-expedientes\nTerminal=false\n"
                       "Categories=Office;X-PeritoMXOS;X-PeritoMXOS-Expedientes;\nStartupWMClass=peritomxos-expedientes\n",
                       encoding="utf-8")
    print(f"Listo: PeritoMXOS Casos aparece en el menú de aplicaciones ({destino}).")
    return 0


def main() -> int:
    if "--instalar-menu" in sys.argv:
        return instalar_menu()
    if "--version" in sys.argv:
        print(f"{NOMBRE} {__version__}")
        return 0
    app = QApplication(sys.argv)
    app.setApplicationName("peritomxos-expedientes")
    app.setApplicationDisplayName(NOMBRE)
    app.setDesktopFileName("org.peritomxos.Expedientes")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        QMessageBox.warning(None, NOMBRE, "No ejecute esta aplicación como administrador (root). Ábrala con su usuario.")
        return 1
    base = abrir()
    ventana = VentanaPrincipal(Administracion(base))
    ventana.show()
    codigo = app.exec()
    base.cerrar()
    return codigo


if __name__ == "__main__":
    sys.exit(main())
