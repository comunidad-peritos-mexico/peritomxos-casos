# PeritoMXOS Casos

Administración práctica de **casos periciales** con **cadena de custodia de evidencia digital** para Linux.
Proyecto de la **Comunidad de Peritos en Informática Forense México** — https://www.informaticoforense.mx/
Forma parte de PeritoMXOS 1.0 AZTECA, y funciona en cualquier Linux con Python 3.12+ y PySide6.

## Qué hace
**Administración del día a día**
- Inicio con tablero: casos activos, los que vencen esta semana, audiencias y lo pendiente de cobro.
- Alta de caso en un paso (solo el título es obligatorio; folio automático PF-AAAA-NNN).
- Ficha del caso con avance visible: Recibido → Cargo aceptado → Análisis → Dictamen → Entregado.
- Notas de seguimiento, agenda (audiencias, entregas, plazos), clientes, abogados y honorarios con pagos y saldo.
- Campos compatibles con el sistema web «Casos Forenses» de la Comunidad.

**Rigor forense integrado**
- «Recibir evidencia» guiado en 3 pasos: registra el indicio, su entrega y recepción, y su hash.
- Expedientes con folio, autoridad, carpeta de investigación y **planteamiento del problema**.
- **Legalidad del acto de investigación** (CNPP arts. 251, 252 y 291): avisa si falta orden judicial
  o consentimiento antes de extraer contenido.
- Indicios con los campos del **Registro de Cadena de Custodia** (Anexo 11 «Evidencia Digital»,
  Apéndice A) e identificador único y sucesivo.
- **Hashes** SHA-256 y SHA-512 (más MD5 y SHA-1 por compatibilidad), leyendo el archivo sin modificarlo,
  con comparación de integridad.
- **Continuidad y trazabilidad**: cada persona que tiene contacto con el indicio (CNPP art. 227).
- **Peritaje irreproducible** con constancia de notificación a la defensa (CNPP art. 274).
- **Bitácora encadenada** por SHA-256: detecta registros modificados o borrados.
- Exporta **Registro de Cadena de Custodia (PDF/CSV)**, **borrador de dictamen (PDF)** y expediente
  completo (JSON); cada exportación queda en la bitácora con su SHA-256.

## Principios
- Datos solo en el equipo: `~/.local/share/peritomxos-expedientes/expedientes.db` (permisos 600)
  y carpetas de caso en `~/Expedientes/`. Sin telemetría ni conexiones externas.
- Se ejecuta como usuario normal (se niega a correr como root).
- Movimientos, hashes y bitácora son de **solo agregar**: la base de datos rechaza modificarlos o borrarlos.
- La herramienta **no certifica cumplimiento** de ninguna norma; apoya al perito, que es el responsable.
- La bitácora encadenada **detecta** alteraciones; no las impide.

## Instalación

Requisitos: **Ubuntu 26.04 LTS** o **PeritoMXOS 1.0** (probado en Ubuntu 26.04 con PySide6 6.10).

```bash
wget https://github.com/comunidad-peritos-mexico/peritomxos-casos/releases/download/v0.1.0/peritomxos-casos_0.1.0_all.deb
wget https://github.com/comunidad-peritos-mexico/peritomxos-casos/releases/download/v0.1.0/SHA256SUMS
sha256sum -c SHA256SUMS
sudo apt install ./peritomxos-casos_0.1.0_all.deb
```

Abrir: menú de aplicaciones → **PeritoMXOS Casos**, o en la terminal:

```bash
peritomxos-casos
```

Desinstalar (sus casos se conservan en `~/Expedientes` y `~/.local/share/peritomxos-expedientes`):

```bash
sudo apt remove peritomxos-casos
```

Versiones publicadas y sus cambios: sección **Releases** de este repositorio. La versión instalada
se ve en *Ayuda → Acerca de*.

## Desarrollo y pruebas
```bash
./ejecutar-local.sh --demo     # demostración con datos sintéticos (carpeta temporal)
QT_QPA_PLATFORM=offscreen python3 -m pytest
herramientas/construir-deb.sh  # genera dist/peritomxos-casos_<versión>_all.deb
```

## Licencia
**Todos los derechos reservados** — Comunidad de Peritos en Informática Forense México.
Se permite descargar, instalar y usar el programa sin costo; no se permite copiar, modificar ni
redistribuir el código sin autorización escrita. Ver [LICENSE](LICENSE).

## Marco normativo
CNPP (última reforma DOF 28-11-2025) arts. 227, 228, 251, 252, 273, 274, 291, 369, 370, 380–383;
NMX-I-27037-NYCE-2015 (idéntica a ISO/IEC 27037:2012); Guía Nacional de Cadena de Custodia;
Anexo 11 «Evidencia Digital» del Protocolo Nacional Homologado de Gestión de Incidentes Cibernéticos.
Verifique siempre la vigencia en las fuentes oficiales.
