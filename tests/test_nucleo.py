"""Pruebas del núcleo de PeritoMXOS Expedientes (datos sintéticos, nunca expedientes reales)."""
import hashlib
import json
import sqlite3

import pytest

from peritomxos_expedientes import modelo
from peritomxos_expedientes.integridad import hash_archivo, verificar_cadena
from peritomxos_expedientes.modelo import CAMPOS_BITACORA, ErrorExpediente


@pytest.fixture
def base(tmp_path):
    b = modelo.abrir(tmp_path / "prueba.db", tmp_path / "Expedientes")
    yield b
    b.cerrar()


@pytest.fixture
def evidencia(tmp_path):
    archivo = tmp_path / "imagen-sintetica.dd"
    archivo.write_bytes(b"PeritoMXOS" * 100_000)
    return archivo


def test_hash_coincide_con_hashlib(evidencia):
    r = hash_archivo(evidencia)
    datos = evidencia.read_bytes()
    assert r.sha256 == hashlib.sha256(datos).hexdigest()
    assert r.sha512 == hashlib.sha512(datos).hexdigest()
    assert r.md5 == hashlib.md5(datos).hexdigest()
    assert r.sha1 == hashlib.sha1(datos).hexdigest()
    assert r.tamano == len(datos)


def test_hash_no_modifica_el_archivo(evidencia):
    antes = (evidencia.stat().st_mtime_ns, evidencia.read_bytes())
    hash_archivo(evidencia)
    assert (evidencia.stat().st_mtime_ns, evidencia.read_bytes()) == antes


def test_crear_expediente_crea_carpeta_y_bitacora(base, tmp_path):
    eid = base.crear_expediente("PMX-2026-001", autoridad="Fiscalía (sintética)", preguntas="¿Pregunta 1?")
    e = base.expediente(eid)
    for sub in modelo.SUBCARPETAS:
        assert (tmp_path / "Expedientes" / "PMX-2026-001" / sub).is_dir()
    bit = base.bitacora(eid)
    assert bit[0]["accion"] == "EXPEDIENTE_CREADO"
    assert e["estado"] == "recibido"


def test_folio_duplicado_y_vacio(base):
    base.crear_expediente("A-1")
    with pytest.raises(ErrorExpediente):
        base.crear_expediente("A-1")
    with pytest.raises(ErrorExpediente):
        base.crear_expediente("   ")
    with pytest.raises(ErrorExpediente):
        base.crear_expediente("../escape")


def test_identificadores_unicos_y_sucesivos(base):
    eid = base.crear_expediente("A-2")
    ids = [base.indicio(base.agregar_indicio(eid, tipo="USB"))["identificador"] for _ in range(3)]
    assert ids == ["I-001", "I-002", "I-003"]


def test_modificacion_queda_en_bitacora(base):
    eid = base.crear_expediente("A-3", estado="recibido")
    cambiados = base.actualizar_expediente(eid, estado="en_analisis", conclusiones="Conclusión sintética")
    assert set(cambiados) == {"estado", "conclusiones"}
    detalles = [b["detalle"] for b in base.bitacora(eid) if b["accion"] == "CAMPO_MODIFICADO"]
    assert any("estado: «recibido» → «en_analisis»" in d for d in detalles)
    assert base.actualizar_expediente(eid, estado="en_analisis") == []  # sin cambios, sin registro


def test_registros_de_solo_agregar(base, evidencia):
    eid = base.crear_expediente("A-4")
    iid = base.agregar_indicio(eid, tipo="Disco duro")
    base.registrar_movimiento(iid, "recepcion", "Perito sintético")
    base.registrar_hash(iid, "recepcion", hash_archivo(evidencia))
    for tabla in ("movimientos", "hashes", "bitacora"):
        with pytest.raises(sqlite3.IntegrityError):
            base.con.execute(f"UPDATE {tabla} SET id = id")
        with pytest.raises(sqlite3.IntegrityError):
            base.con.execute(f"DELETE FROM {tabla}")
    for tabla in ("indicios", "expedientes"):
        with pytest.raises(sqlite3.IntegrityError):
            base.con.execute(f"DELETE FROM {tabla}")


def test_bitacora_detecta_alteracion(base):
    eid = base.crear_expediente("A-5")
    base.agregar_indicio(eid, tipo="Celular")
    base.actualizar_expediente(eid, estado="en_analisis")
    assert base.verificar_bitacora(eid).valida
    filas = base.bitacora(eid)
    filas[1]["detalle"] = "texto alterado"
    r = verificar_cadena(filas, CAMPOS_BITACORA)
    assert not r.valida and r.primer_error == filas[1]["id"] and "modificado" in r.motivo
    r2 = verificar_cadena([filas[0], filas[2]], CAMPOS_BITACORA)  # registro eliminado
    assert not r2.valida and "anterior" in r2.motivo


def test_bitacoras_independientes_por_expediente(base):
    a = base.crear_expediente("A-6")
    b = base.crear_expediente("B-6")
    base.agregar_indicio(a, tipo="USB")
    base.agregar_indicio(b, tipo="USB")
    assert base.verificar_bitacora(a).valida and base.verificar_bitacora(b).valida


def test_integridad_coincide_y_no_coincide(base, evidencia, tmp_path):
    eid = base.crear_expediente("A-7")
    iid = base.agregar_indicio(eid, tipo="Imagen")
    base.registrar_hash(iid, "recepcion", hash_archivo(evidencia))
    base.registrar_hash(iid, "final", hash_archivo(evidencia))
    assert base.comparar_integridad(iid).nivel == "info"
    alterada = tmp_path / "alterada.dd"
    alterada.write_bytes(evidencia.read_bytes() + b"x")
    base.registrar_hash(iid, "final", hash_archivo(alterada))
    assert base.comparar_integridad(iid).nivel == "error"


def test_legalidad_cnpp(base):
    eid = base.crear_expediente("A-8", tipo_acto="con_control", preguntas="¿P?")
    niveles = [a.nivel for a in base.avisos_legalidad(eid)]
    assert "error" in niveles  # 252 sin orden judicial
    assert not base.puede_extraer_contenido(eid)
    base.actualizar_expediente(eid, orden_judicial="Orden sintética 123/2026")
    assert base.puede_extraer_contenido(eid)
    assert not any("orden judicial" in a.texto for a in base.avisos_legalidad(eid) if a.nivel == "error")


def test_irreproducible_exige_notificacion(base):
    eid = base.crear_expediente("A-9", preguntas="¿P?")
    iid = base.agregar_indicio(eid, tipo="Memoria RAM", irreproducible=True)
    assert any("274" in a.texto for a in base.avisos_legalidad(eid))
    base.registrar_notificacion_defensa(iid, "Notificado al defensor público (dato sintético)")
    assert not any("274" in a.texto for a in base.avisos_legalidad(eid))


def test_movimiento_exige_nombre_y_tipo(base):
    eid = base.crear_expediente("A-10")
    iid = base.agregar_indicio(eid, tipo="USB")
    with pytest.raises(ErrorExpediente):
        base.registrar_movimiento(iid, "recepcion", "  ")
    with pytest.raises(ErrorExpediente):
        base.registrar_movimiento(iid, "inventado", "Alguien")


def test_lista_verificacion(base, evidencia):
    eid = base.crear_expediente("A-11", preguntas="¿P?", orden_judicial="X")
    iid = base.agregar_indicio(eid, tipo="USB", documentacion="fotografico")
    base.registrar_movimiento(iid, "recepcion", "Perito")
    base.registrar_hash(iid, "recepcion", hash_archivo(evidencia))
    estados = {e.clave: e.estado for e in base.lista_verificacion(eid)}
    assert estados["C"] == "hecho" and estados["D"] == "hecho" and estados["E"] == "hecho"
    assert estados["F2"] == "pendiente" and estados["G"] == "pendiente" and estados["B"] == "hecho"


def test_exportaciones(base, evidencia, tmp_path):
    from peritomxos_expedientes import exportar
    base.guardar_perito({"nombre": "Perito Sintético", "cedula": "0000000"})
    eid = base.crear_expediente("A-12", preguntas="¿Pregunta uno?\n¿Pregunta dos?")
    iid = base.agregar_indicio(eid, tipo="USB", marca="Marca", serie="S/N-1")
    base.registrar_movimiento(iid, "recepcion", "Perito Sintético", "Laboratorio", "Perito")
    base.registrar_hash(iid, "recepcion", hash_archivo(evidencia))
    j = exportar.exportar_json(base, eid, tmp_path / "exp.json")
    datos = json.loads(j.read_text(encoding="utf-8"))
    assert datos["expediente"]["folio_interno"] == "A-12"
    assert datos["indicios"][0]["hashes"][0]["sha256"] == hash_archivo(evidencia).sha256
    c = exportar.exportar_csv_custodia(base, eid, tmp_path / "cc.csv")
    assert "Perito Sintético" in c.read_text(encoding="utf-8-sig")
    for tipo in ("custodia", "dictamen"):
        pdf = exportar.exportar_pdf(base, eid, tmp_path / f"{tipo}.pdf", tipo)
        assert pdf.read_bytes()[:5] == b"%PDF-" and pdf.stat().st_size > 1000
    exportaciones = [b for b in base.bitacora(eid) if b["accion"] == "EXPORTACION"]
    assert len(exportaciones) == 4
    assert all("SHA-256=" in b["detalle"] for b in exportaciones)
    assert base.verificar_bitacora(eid).valida
