#!/usr/bin/env bash
# Ejecuta PeritoMXOS Expedientes desde el código, sin instalar nada en el sistema.
# Usa el entorno aislado de PeritoMXOS (.venv) si existe; si no, el Python del sistema.
#   ./ejecutar-local.sh          → app con TUS datos (~/.local/share/peritomxos-expedientes, ~/Expedientes)
#   ./ejecutar-local.sh --demo   → expediente de demostración en carpeta temporal
set -euo pipefail
cd "$(dirname "$0")"
PY=python3
VENV="$(realpath -m ../../.venv)"
[[ -x $VENV/bin/python ]] && PY="$VENV/bin/python"
if [[ ${1-} == --demo ]]; then exec "$PY" -I herramientas/demo.py; fi
exec "$PY" -I -c 'import sys; sys.path.insert(0, "."); from peritomxos_expedientes.app import main; sys.exit(main())'
