#!/usr/bin/env bash
# =============================================================================
# construir-deb.sh — Genera el paquete instalable dist/peritomxos-casos_<versión>_all.deb
#
# Uso:  herramientas/construir-deb.sh
# No requiere root. Resultado: dist/*.deb + dist/SHA256SUMS
# Instalación (en el equipo destino):  sudo apt install ./peritomxos-casos_<versión>_all.deb
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="$(python3 -I -c 'import re,sys; print(re.search(r"__version__ = \"([^\"]+)\"", open("peritomxos_expedientes/__init__.py").read()).group(1))')"
PAQ="peritomxos-casos"
RAIZ="$(mktemp -d)"
trap 'rm -rf -- "$RAIZ"' EXIT
D="$RAIZ/$PAQ"

install -d "$D/DEBIAN" "$D/usr/bin" "$D/usr/lib/$PAQ/peritomxos_expedientes" "$D/usr/share/applications" \
           "$D/usr/share/doc/$PAQ"
install -m 0644 peritomxos_expedientes/*.py "$D/usr/lib/$PAQ/peritomxos_expedientes/"
install -m 0644 datos/org.peritomxos.Expedientes.desktop "$D/usr/share/applications/"
sed -i "s/^Exec=.*/Exec=$PAQ/" "$D/usr/share/applications/org.peritomxos.Expedientes.desktop"
install -m 0644 LICENSE "$D/usr/share/doc/$PAQ/copyright"
install -m 0644 README.md "$D/usr/share/doc/$PAQ/README.md"

cat > "$D/usr/bin/$PAQ" <<'LANZADOR'
#!/bin/sh
# PeritoMXOS Casos — lanzador. Se ejecuta como usuario normal (nunca como root).
exec /usr/bin/python3 -I -c 'import sys; sys.path.insert(0, "/usr/lib/peritomxos-casos"); from peritomxos_expedientes.app import main; sys.exit(main())' "$@"
LANZADOR
chmod 0755 "$D/usr/bin/$PAQ"

TAM=$(du -sk --exclude=DEBIAN "$D" | cut -f1)
cat > "$D/DEBIAN/control" <<CONTROL
Package: $PAQ
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Installed-Size: $TAM
Depends: python3 (>= 3.12), python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets, python3-reportlab, python3-pil, fonts-noto-core | fonts-dejavu-core
Recommends: fonts-dejavu-core, poppler-utils
Maintainer: Comunidad de Peritos en Informática Forense México <https://www.informaticoforense.mx/>
Homepage: https://www.informaticoforense.mx/
Description: Administración de casos periciales con cadena de custodia digital
 PeritoMXOS Casos: tablero de casos, agenda, clientes, abogados y honorarios,
 con recepción guiada de evidencias, huellas digitales (SHA-256/SHA-512),
 Registro de Cadena de Custodia (Anexo 11), bitácora encadenada y reporte del
 caso en PDF para el expediente físico. Funciona sin conexión; los datos se
 guardan solo en el equipo del perito.
 .
 Comunidad de Peritos en Informática Forense México. Todos los derechos reservados.
CONTROL

chmod -R u=rwX,go=rX "$D"
chmod 0755 "$D/usr/bin/$PAQ"
mkdir -p dist
SALIDA="dist/${PAQ}_${VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$D" "$SALIDA" >/dev/null
(cd dist && sha256sum "$(basename "$SALIDA")" > SHA256SUMS)
echo "Paquete: $SALIDA ($(du -h "$SALIDA" | cut -f1))"
cat dist/SHA256SUMS
