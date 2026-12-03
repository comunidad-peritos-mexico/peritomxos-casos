#!/usr/bin/env python3
"""Abre PeritoMXOS Casos con datos de DEMOSTRACIÓN (sintéticos) en una carpeta temporal.

Uso: python3 herramientas/demo.py [--captura salida.png]
No toca ~/Expedientes ni la base de datos real del usuario.
"""
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="peritomxos-demo-"))
os.environ["XDG_DATA_HOME"] = str(tmp / "datos")
os.environ["PERITOMXOS_EXPEDIENTES"] = str(tmp / "Expedientes")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from peritomxos_expedientes import modelo  # noqa: E402
from peritomxos_expedientes.administracion import Administracion  # noqa: E402
from peritomxos_expedientes.app import VentanaPrincipal  # noqa: E402
from peritomxos_expedientes.integridad import hash_archivo  # noqa: E402

app = QApplication(sys.argv)
base = modelo.abrir()
base.guardar_perito({"nombre": "Daniel Demostración", "cedula": "0000000", "especialidad": "Informática forense",
                     "certificaciones": "EC1204 (dato sintético)", "institucion": "Laboratorio de demostración",
                     "cargo": "Perito"})
adm = Administracion(base)
h = date.today()


def d(n: int) -> str:
    return (h + timedelta(days=n)).isoformat()


c1 = adm.guardar_cliente("Despacho Jurídico Ejemplo", tipo="empresa", telefono="664 000 0000")
c2 = adm.guardar_cliente("María Ejemplo Pérez", tipo="persona")
a1 = adm.guardar_abogado("Lic. Juan Ramos (sintético)", despacho="Ramos y Asociados")

e1 = adm.nuevo_caso("Peritaje de teléfono celular", cliente_id=c1, abogado_id=a1, autoridad="Juzgado de Control (sintético)",
                    numero="EXP-0001/2026", materia="Penal", prioridad="alta", fecha_limite=d(3), honorarios=18000,
                    fecha_contratacion=d(-10), preguntas="¿Existen conversaciones con el número X?\n¿En qué fechas?")
adm.aceptar_cargo(e1, d(-8))
evidencia = tmp / "Expedientes" / base.expediente(e1)["folio_interno"] / "Imágenes forenses" / "celular-extraccion.zip"
evidencia.write_bytes(os.urandom(1_500_000))
adm.recibir_evidencia(e1, "Lic. Juan Ramos (sintético)", "Ramos y Asociados", hash_archivo(evidencia),
                      tipo="Teléfono celular", marca="Marca demo", modelo="Modelo X", imei="350000000000000",
                      estado_original="Apagado, sin funda")
adm.registrar_pago(e1, 9000, "Anticipo", "Transferencia", d(-9))
adm.agregar_nota(e1, "Se solicitó al abogado el consentimiento firmado del titular.", "llamada")
adm.agendar(d(6), "audiencia", e1, "10:00", "Sala 3, Ciudad Judicial")

e2 = adm.nuevo_caso("Autenticidad de correos laborales", cliente_id=c2, materia="Laboral", prioridad="media",
                    fecha_limite=d(12), honorarios=12000)
adm.agendar(d(2), "reunion", e2, "17:00", "Oficina", "Entrega de documentación")
adm.recibir_evidencia(e2, "María Ejemplo Pérez", "Particular", None, tipo="Correo electrónico / archivos",
                      descripcion="Memoria con correos exportados (sin hash todavía)")
adm.nuevo_caso("Videovigilancia de comercio", autoridad="Fiscalía (sintética)", materia="Penal", prioridad="baja",
               fecha_limite=d(-1))
e4 = adm.nuevo_caso("Recuperación de memoria USB", cliente_id=c2, materia="Civil", honorarios=6000)
adm.cambiar_estado(e4, "dictaminado")
adm.cambiar_estado(e4, "entregado")
adm.registrar_pago(e4, 6000, "Finiquito", "Efectivo")

# ---------------------------------------------------------------- caso COMPLETO (todo capturado, listo para imprimir)
def caso_completo(adm, base, tmp, d):
    c = adm.guardar_cliente("Comercializadora del Noroeste S.A. de C.V. (sintético)", tipo="empresa",
                            telefono="664 222 3344", email="juridico@noroeste-ejemplo.mx",
                            notas="Representante legal: Lic. Ana López (dato sintético).")
    a = adm.guardar_abogado("Lic. Ana López Ruiz (sintético)", despacho="López Ruiz Abogados", cedula="9876543",
                            telefono="664 555 6677", email="alopez@lopezruiz-ejemplo.mx")
    eid = adm.nuevo_caso(
        "Autenticidad de mensajes de WhatsApp", cliente_id=c, abogado_id=a, autoridad="Juzgado Tercero de lo Laboral (sintético)",
        numero="LAB-0456/2026", carpeta_investigacion="No aplica (juicio laboral)", materia="Laboral",
        especialidad="Informática forense", prioridad="alta", contraparte="Trabajador demandante (sintético)",
        fecha_contratacion=d(-30), fecha_limite=d(-2), honorarios=25000, tipo_acto="con_control",
        fundamento="Orden de juez laboral para el desahogo de la prueba pericial",
        orden_judicial="Auto de admisión de prueba LAB-0456/2026 (sintético)",
        consentimiento="Consentimiento por escrito del titular del teléfono (sintético)",
        objetivo="Determinar la autenticidad e integridad de las conversaciones de WhatsApp exhibidas por la parte "
                 "actora, contenidas en el teléfono del titular.",
        preguntas="¿Las conversaciones exhibidas existen en el teléfono examinado?\n"
                  "¿Presentan indicios de edición o manipulación?\n¿En qué fechas y horas se enviaron?")
    adm.aceptar_cargo(eid, d(-28))
    adm.agendar(d(-27), "diligencia", eid, "09:30", "Laboratorio", "Recepción del teléfono y extracción")
    copia = tmp / "Expedientes" / base.expediente(eid)["folio_interno"] / "Imágenes forenses" / "extraccion-whatsapp.zip"
    copia.write_bytes(os.urandom(800_000))
    iid = adm.recibir_evidencia(eid, "Lic. Ana López Ruiz (sintético)", "López Ruiz Abogados", None,
                                tipo="Teléfono celular", marca="Marca demo", modelo="Modelo Pro", serie="SN-DEMO-778899",
                                imei="351111111111111", estado_original="Encendido, en modo avión, con funda azul",
                                embalaje="bolsa", descripcion="Teléfono negro de 128 GB con funda azul; pantalla sin daños.",
                                observaciones="Bolsa sellada con cinta de evidencia y firmas íntegras.")
    base.registrar_hash(iid, "adquisicion", hash_archivo(copia), "Extracción lógica (herramienta de demostración)")
    base.registrar_movimiento(iid, "acceso", "Daniel Demostración", "Laboratorio de demostración", "Perito",
                              "Análisis de la extracción en estación forense")
    adm.agregar_nota(eid, "Se realizó la extracción lógica con el teléfono en modo avión.", "nota")
    adm.actualizar_caso(eid,
        resultados="Se localizaron 3 conversaciones coincidentes con las exhibidas, con marcas de tiempo del 2 al 5 de "
                   "octubre de 2026 (UTC-7), en la base de datos msgstore.db.",
        interpretacion="Los registros no muestran discrepancias entre la base de datos y las capturas exhibidas; no se "
                       "hallaron indicios de edición en los mensajes analizados.",
        conclusiones="1. Sí, las conversaciones existen en el teléfono examinado.\n2. No se encontraron indicios de edición "
                     "o manipulación.\n3. Se enviaron entre el 2 y el 5 de octubre de 2026 (fechas y horas en el anexo).",
        limitaciones="Los mensajes eliminados antes de la extracción no pudieron recuperarse en su totalidad.")
    adm.cambiar_estado(eid, "dictaminado")
    base.registrar_hash(iid, "final", hash_archivo(copia), "Verificación final")
    adm.registrar_pago(eid, 12500, "Anticipo (50 %)", "Transferencia", d(-29))
    adm.registrar_pago(eid, 12500, "Finiquito", "Transferencia", d(-1))
    adm.cambiar_estado(eid, "entregado", "Dictamen entregado en el juzgado.")
    base.registrar_movimiento(iid, "salida_definitiva", "Daniel Demostración", "Laboratorio de demostración", "Perito",
                              "Devolución del teléfono al abogado con acuse de recibo")
    adm.agendar(d(5), "audiencia", eid, "11:00", "Juzgado Tercero de lo Laboral", "Ratificación del dictamen")
    return eid


e5 = caso_completo(adm, base, tmp, d)

v = VentanaPrincipal(adm)
v.resize(1366, 800)
v.show()

if "--captura" in sys.argv:
    salida = Path(sys.argv[sys.argv.index("--captura") + 1])

    def guardar(nombre: str) -> None:
        app.processEvents()
        v.grab().save(str(salida.with_name(f"{salida.stem}-{nombre}{salida.suffix}")))

    def capturar() -> None:
        v.ir(0)
        guardar("1-inicio")
        v.ir(1)
        guardar("2-casos")
        v.abrir_caso(e1)
        guardar("3-ficha-resumen")
        v.ficha.pest.setCurrentIndex(2)
        v.ficha.t_evid.selectRow(0)
        guardar("4-ficha-evidencias")
        v.ficha.pest.setCurrentIndex(4)
        guardar("5-ficha-honorarios")
        v.ir(2)
        guardar("6-agenda")
        v.abrir_caso(e2, pestana=5)
        guardar("7-legal-e2")
        v.ficha.pest.setCurrentIndex(2)
        guardar("8-evid-e2")
        print("bitácora e1:", base.verificar_bitacora(e1).motivo)
        app.quit()

    QTimer.singleShot(600, capturar)
sys.exit(app.exec())
