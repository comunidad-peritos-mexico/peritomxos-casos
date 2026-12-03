# Registro de cambios — PeritoMXOS Casos

## v0.1.0 — 2026-12-02 (primera publicación)
- Tablero de inicio: casos activos, vencimientos de la semana, audiencias y saldo por cobrar.
- Casos con folio automático, avance visible (Recibido → Cargo aceptado → Análisis → Dictamen → Entregado),
  clientes, abogados, agenda, notas de seguimiento y honorarios con pagos.
- Marcado de datos faltantes en cada campo y pestaña; columna «Datos» en la lista de casos.
- «Recibir evidencia» guiado en 3 pasos y pasos por evidencia: recepción, copia forense con huella digital,
  verificación final y devolución.
- Cadena de custodia (CNPP art. 227) y Registro de Cadena de Custodia con campos del Anexo 11.
- Bitácora encadenada por SHA-256 (detecta alteraciones); movimientos, huellas, notas y pagos de solo agregar.
- Avisos de legalidad del acto (CNPP arts. 251, 252, 274 y 291).
- Reporte del caso en PDF para el expediente físico, con el estilo de los documentos de la Comunidad.
- Exportación JSON y CSV; borrador de dictamen.
- Instaladores: paquete .deb (Debian/Ubuntu/PeritoMXOS) y paquete universal para pipx (cualquier Linux con Python 3.10+).
