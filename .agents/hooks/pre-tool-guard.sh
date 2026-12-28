#!/usr/bin/env bash
# Guarda previa a la edición de ficheros, válida para cualquier agente.
#
#   .agents/hooks/pre-tool-guard.sh <ruta>
#   echo '{"tool_input":{"file_path":"..."}}' | .agents/hooks/pre-tool-guard.sh
#
# Salida: 0 permite, 2 bloquea (motivo en stderr), 1 uso incorrecto.
# Adaptada de github.com/ndsrf/CalculatorApp.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

block() {
  echo "BLOQUEADO: $*" >&2
  exit 2
}

# Resuelve '.', '..' y barras dobles: 'src/../evals/x' no debe esquivar la comprobación.
normalize() {
  local part
  local -a parts=() out=()
  IFS='/' read -r -a parts <<<"$1"
  for part in "${parts[@]}"; do
    case "$part" in
      '' | '.') ;;
      '..') ((${#out[@]})) && unset 'out[${#out[@]}-1]' ;;
      *) out+=("$part") ;;
    esac
  done
  local IFS='/'
  printf '%s' "${out[*]}"
}

target="${1:-}"
if [[ -z "$target" ]]; then
  [[ -t 0 ]] && { echo "Uso: $0 <ruta>" >&2; exit 1; }
  target="$(sed -nE 's/.*"(file_path|path)"[[:space:]]*:[[:space:]]*"([^"]+)".*/\2/p' | head -n 1)"
  # Una herramienta que no edita ficheros no es asunto de esta guarda.
  [[ -z "$target" ]] && exit 0
fi
[[ "$target" == /* ]] || target="$PWD/$target"
target="/$(normalize "$target")"
rel="${target#"$ROOT/"}"

case "$rel" in
  backend/aip/evals/* | backend/tests/test_architecture.py | backend/tests/test_docs.py | \
    backend/tests/test_guard.py | scripts/test_gates.py | .agents/* | .github/workflows/*)
    [[ "${ALLOW_HARNESS_EDIT:-0}" == "1" ]] ||
      block "'$rel' define qué es correcto. No lo cambies para poner un control en verde: explica el fallo y pide a una persona que autorice con ALLOW_HARNESS_EDIT=1."
    ;;
  openspec/specs/*)
    folder="${rel#openspec/specs/}"
    folder="${folder%%/*}"
    grep -q "^## \`${folder}\`" "$ROOT/docs/feature-map.md" ||
      block "openspec/specs/${folder}/ no tiene sección en docs/feature-map.md. Acuerda antes la funcionalidad con una persona."
    ;;
esac
exit 0
