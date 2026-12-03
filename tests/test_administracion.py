"""Pruebas de la administración de casos (datos sintéticos)."""
import sqlite3
from datetime import date, timedelta

import pytest

from peritomxos_expedientes import modelo
from peritomxos_expedientes.administracion import Administracion, texto_dias
from peritomxos_expedientes.integridad import hash_archivo
from peritomxos_expedientes.modelo import ErrorExpediente


@pytest.fixture
def adm(tmp_path):
    b = modelo.abrir(tmp_path / "p.db", tmp_path / "Expedientes")
    b.guardar_perito({"nombre": "Perito Sintético", "institucion": "Laboratorio", "cargo": "Perito"})
    yield Administracion(b)
    b.cerrar()


def test_alta_rapida_con_folio_automatico(adm):
    anio = date.today().year
    a = adm.nuevo_caso("Peritaje de celular")
    b = adm.nuevo_caso("Correos laborales", materia="Laboral", prioridad="alta")
    assert adm.caso(a)["folio_interno"] == f"PF-{anio}-001"
    assert adm.caso(b)["folio_interno"] == f"PF-{anio}-002"
    assert adm.caso(b)["prioridad"] == "alta" and adm.caso(b)["materia"] == "Laboral"
    with pytest.raises(ErrorExpediente):
        adm.nuevo_caso("   ")


def test_cliente_y_abogado(adm):
    c = adm.guardar_cliente("Empresa sintética", tipo="empresa", telefono="000")
    a = adm.guardar_abogado("Lic. Sintético", despacho="Despacho X")
    eid = adm.nuevo_caso("Caso", cliente_id=c, abogado_id=a)
    caso = adm.caso(eid)
    assert caso["cliente"] == "Empresa sintética" and caso["abogado"] == "Lic. Sintético"
    assert adm.clientes()[0]["casos"] == 1
    assert adm.casos("Sintético")  # búsqueda por cliente o abogado


def test_cambios_administrativos_en_bitacora(adm):
    eid = adm.nuevo_caso("Caso", honorarios=0)
    adm.actualizar_caso(eid, honorarios=15000, fecha_limite="2030-01-31")
    detalles = [b["detalle"] for b in adm.base.bitacora(eid)]
    assert any("honorarios" in d and "15000" in d for d in detalles)
    assert adm.base.verificar_bitacora(eid).valida
    with pytest.raises(ErrorExpediente):
        adm.actualizar_caso(eid, fecha_limite="31/01/2030")
    with pytest.raises(ErrorExpediente):
        adm.actualizar_caso(eid, honorarios=-5)


def test_tablero_vencimientos_y_cobro(adm):
    h = date.today()
    adm.nuevo_caso("Vence pronto", fecha_limite=(h + timedelta(days=3)).isoformat(), honorarios=10000)
    adm.nuevo_caso("Vencido", fecha_limite=(h - timedelta(days=2)).isoformat())
    e3 = adm.nuevo_caso("Lejano", fecha_limite=(h + timedelta(days=40)).isoformat(), honorarios=5000)
    adm.registrar_pago(e3, 2000, "Anticipo")
    adm.agendar((h + timedelta(days=5)).isoformat(), "audiencia", e3, "10:00", "Juzgado 1")
    t = adm.tablero()
    assert t.activos == 3 and t.vencen_semana == 1 and t.vencidos == 1 and t.audiencias_proximas == 1
    assert t.por_cobrar == 13000
    assert adm.caso(e3)["fecha_audiencia"] == (h + timedelta(days=5)).isoformat()
    assert [c["titulo"] for c in adm.casos(filtro="vencen")] == ["Vencido", "Vence pronto"]


def test_pagos_solo_agregar_y_saldo(adm):
    eid = adm.nuevo_caso("Caso", honorarios=8000)
    adm.registrar_pago(eid, 3000, "Anticipo", "Transferencia")
    adm.registrar_pago(eid, -500, "Ajuste")
    assert adm.saldo(eid) == (8000.0, 2500.0, 5500.0)
    with pytest.raises(sqlite3.IntegrityError):
        adm.con.execute("DELETE FROM pagos")
    with pytest.raises(ErrorExpediente):
        adm.registrar_pago(eid, 0)


def test_notas_solo_agregar(adm):
    eid = adm.nuevo_caso("Caso")
    adm.agregar_nota(eid, "Llamé al abogado", "llamada")
    assert adm.notas(eid)[0]["tipo"] == "llamada"
    with pytest.raises(sqlite3.IntegrityError):
        adm.con.execute("UPDATE notas SET texto = 'x'")


def test_avance_del_caso(adm):
    eid = adm.nuevo_caso("Caso")
    assert [e for _, _, e in adm.avance(eid)] == ["hecho", "actual", "pendiente", "pendiente", "pendiente"]
    adm.aceptar_cargo(eid)
    assert [e for _, _, e in adm.avance(eid)][:3] == ["hecho", "hecho", "actual"]
    adm.cambiar_estado(eid, "dictaminado")
    adm.cambiar_estado(eid, "entregado")
    assert all(e == "hecho" for _, _, e in adm.avance(eid))
    assert adm.caso(eid)["fecha_entrega"] == date.today().isoformat()


def test_recibir_evidencia_flujo_completo(adm, tmp_path):
    archivo = tmp_path / "usb.dd"
    archivo.write_bytes(b"x" * 50_000)
    eid = adm.nuevo_caso("Caso con evidencia")
    iid = adm.recibir_evidencia(eid, "Lic. Entregador", "Fiscalía sintética", hash_archivo(archivo),
                                tipo="Memoria USB", marca="Marca", serie="S1")
    movs = adm.base.movimientos(iid)
    assert [m["tipo"] for m in movs] == ["entrega", "recepcion"]
    assert movs[1]["nombre"] == "Perito Sintético"
    assert adm.base.hashes(iid)[0]["momento"] == "recepcion"
    assert adm.caso(eid)["estado"] == "en_analisis"
    assert adm.base.indicio(iid)["documentacion"] == "fotografico"
    assert adm.base.verificar_bitacora(eid).valida
    with pytest.raises(ErrorExpediente):
        adm.recibir_evidencia(eid, " ", tipo="USB")


def test_agenda_incluye_fechas_limite(adm):
    h = date.today()
    eid = adm.nuevo_caso("Caso", fecha_limite=(h + timedelta(days=2)).isoformat())
    adm.agendar((h + timedelta(days=1)).isoformat(), "reunion", eid)
    tipos = [(e["tipo"], e["origen"]) for e in adm.agenda()]
    assert tipos == [("reunion", "evento"), ("plazo", "limite")]


def test_texto_dias():
    h = date.today()
    assert texto_dias(h.isoformat()) == "Hoy"
    assert texto_dias((h + timedelta(days=1)).isoformat()) == "Mañana"
    assert texto_dias((h - timedelta(days=3)).isoformat()) == "Vencido hace 3 d"
    assert texto_dias("") == "—"


def test_datos_faltantes(adm):
    from peritomxos_expedientes.administracion import faltantes, faltantes_perfil
    eid = adm.nuevo_caso("Caso incompleto", tipo_acto="con_control")
    f = faltantes(adm.caso(eid))
    assert "Cliente o autoridad" in f["Resumen"] and "Fecha límite" in f["Resumen"]
    assert "Orden judicial o consentimiento" in f["Legalidad"]
    assert "Dictamen" not in f and "Honorarios" not in f   # aún no exigibles
    c = adm.guardar_cliente("Cliente")
    adm.actualizar_caso(eid, cliente_id=c, orden_judicial="123/2026", fundamento="CNPP 252")
    f = faltantes(adm.caso(eid))
    assert "Cliente o autoridad" not in f["Resumen"] and "Legalidad" not in f
    assert f["Honorarios"] == ["Honorarios pactados"]       # ya tiene cliente
    adm.cambiar_estado(eid, "en_analisis")
    assert "Conclusiones" in faltantes(adm.caso(eid))["Dictamen"]
    assert faltantes_perfil(adm.base.perito()) == ["Cédula profesional", "Especialidad"] or \
        "Cédula profesional" in faltantes_perfil(adm.base.perito())


def test_pasos_de_evidencia(adm, tmp_path):
    from peritomxos_expedientes.administracion import pasos_evidencia
    eid = adm.nuevo_caso("Caso")
    iid = adm.recibir_evidencia(eid, "Entregador", tipo="Teléfono celular")
    est = lambda: [p["estado"] for p in pasos_evidencia(adm.base, iid, adm.caso(eid)["estado"])]  # noqa: E731
    assert est() == ["hecho", "pendiente", "futuro", "futuro"]
    copia = tmp_path / "extraccion.zip"
    copia.write_bytes(b"datos")
    adm.base.registrar_hash(iid, "adquisicion", hash_archivo(copia))
    adm.cambiar_estado(eid, "dictaminado")
    assert est() == ["hecho", "hecho", "pendiente", "futuro"]
    adm.base.registrar_hash(iid, "final", hash_archivo(copia))
    adm.cambiar_estado(eid, "entregado")
    assert est() == ["hecho", "hecho", "hecho", "pendiente"]
    adm.base.registrar_movimiento(iid, "salida_definitiva", "Perito", proposito="Devolución")
    assert est() == ["hecho"] * 4
    otro = adm.recibir_evidencia(eid, "X", tipo="Documento impreso")
    adm.base.marcar_hash_no_aplica(otro, "Documento impreso sin copia digital")
    assert [p["estado"] for p in pasos_evidencia(adm.base, otro, "en_analisis")][1:3] == ["hecho", "hecho"]


def test_reporte_para_expediente_fisico(adm, tmp_path):
    import shutil
    import subprocess
    from peritomxos_expedientes.reporte import generar_reporte
    c = adm.guardar_cliente("Cliente sintético", tipo="empresa", telefono="000-111", email="cliente@ejemplo.mx")
    a = adm.guardar_abogado("Abogado sintético", despacho="Despacho X", cedula="7654321")
    eid = adm.nuevo_caso("Caso para archivo", cliente_id=c, abogado_id=a, honorarios=9999, preguntas="¿P1?")
    adm.registrar_pago(eid, 1234, "Anticipo")
    adm.recibir_evidencia(eid, "Entregador", tipo="Memoria USB", serie="S-1")
    adm.agregar_nota(eid, "Nota de seguimiento")
    ruta, huella = generar_reporte(adm.base, eid, tmp_path / "reporte.pdf")
    assert ruta.read_bytes()[:5] == b"%PDF-" and len(huella) == 64
    acciones = [b["accion"] for b in adm.base.bitacora(eid)]
    assert "REPORTE_IMPRESO" in acciones and "EXPORTACION" in acciones
    assert adm.base.verificar_bitacora(eid).valida
    if shutil.which("pdftotext"):
        texto = subprocess.run(["pdftotext", str(ruta), "-"], capture_output=True, text=True).stdout
        for dato in ("Caso para archivo", "Cliente sintético", "cliente@ejemplo.mx", "Abogado sintético", "7654321",
                     "S-1", "Nota de seguimiento", huella):
            assert dato in texto, dato
        assert "9,999" not in texto and "1,234" not in texto          # sin honorarios por omisión
        con = generar_reporte(adm.base, eid, tmp_path / "con.pdf", incluir_honorarios=True)[0]
        texto2 = subprocess.run(["pdftotext", str(con), "-"], capture_output=True, text=True).stdout
        assert "9,999.00" in texto2 and "1,234.00" in texto2
