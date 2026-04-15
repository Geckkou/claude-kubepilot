#!/bin/bash
# =============================================================================
# tools/save-report.sh
# Salva o relatório Markdown na pasta correta: reports/markdown/
# Uso: bash tools/save-report.sh "<namespace>" "<conteudo_do_relatorio>"
#      bash tools/save-report.sh "<namespace>" - (lê stdin)
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$SCRIPT_DIR/.."
MARKDOWN_DIR="$PROJECT_DIR/reports/markdown"

mkdir -p "$MARKDOWN_DIR"

if [ "${1:-}" = "" ]; then
  echo "Uso: bash tools/save-report.sh <namespace> <conteudo>"
  echo "     bash tools/save-report.sh <namespace> -   (lê stdin)"
  exit 1
fi

NAMESPACE="$1"
DATE_PREFIX=$(date '+%Y-%m-%d')
FILENAME="${DATE_PREFIX}-${NAMESPACE}.md"
OUTPUT_PATH="$MARKDOWN_DIR/$FILENAME"

# Recebe conteúdo via argumento ou stdin
if [ "${2:-}" = "-" ]; then
  cat > "$OUTPUT_PATH"
else
  echo "${2:-}" > "$OUTPUT_PATH"
fi

echo "Relatório salvo em: reports/markdown/$FILENAME"
echo "$OUTPUT_PATH"
