#!/bin/bash
# =============================================================================
# tools/update-runbook.sh
# Persiste o incidente no histórico e atualiza runbooks com padrões novos
#
# Uso: bash tools/update-runbook.sh '<JSON>'
#
# JSON esperado:
# {
#   "namespace":    "payment-service",
#   "cluster":      "arn:aws:eks:...",
#   "severity":     "P1",
#   "pattern":      "OOMKilled",
#   "root_cause":   "Memory limit de 256Mi insuficiente após deploy v2.4.1",
#   "confidence":   "Alto",
#   "resolution":   "kubectl set resources deployment payment-service ...",
#   "report_file":  "reports/2026-04-14-payment-service.md"
# }
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$SCRIPT_DIR/.."
HISTORY_FILE="$PROJECT_DIR/memory/history.md"
RUNBOOKS_FILE="$PROJECT_DIR/memory/runbooks.md"

# ─── Parseia o JSON de entrada ───────────────────────────────────────────────
parse_field() {
  local json="$1" field="$2"
  echo "$json" | grep -o "\"$field\":\"[^\"]*\"" | cut -d'"' -f4 || true
}

# ─── Adiciona entrada no histórico ───────────────────────────────────────────
append_history() {
  local json="$1"
  local namespace severity pattern root_cause confidence resolution report_file cluster ts

  namespace=$(parse_field "$json" "namespace")
  cluster=$(parse_field "$json" "cluster")
  severity=$(parse_field "$json" "severity")
  pattern=$(parse_field "$json" "pattern")
  root_cause=$(parse_field "$json" "root_cause")
  confidence=$(parse_field "$json" "confidence")
  resolution=$(parse_field "$json" "resolution")
  report_file=$(parse_field "$json" "report_file")
  ts=$(date '+%Y-%m-%d')

  cat >> "$HISTORY_FILE" <<EOF

## $ts · $namespace · $pattern
**Cluster:** $cluster
**Severidade:** $severity
**Confiança:** $confidence
**Causa raiz:** $root_cause
**Resolução aplicada:** $resolution
**Relatório:** $report_file
EOF

  echo "Memória: incidente registrado em memory/history.md"
}

# ─── Verifica se o padrão já existe nos runbooks ─────────────────────────────
pattern_exists_in_runbooks() {
  local pattern="$1"
  grep -qi "## RB-[0-9]* · $pattern" "$RUNBOOKS_FILE" 2>/dev/null
}

# ─── Gera número do próximo runbook ──────────────────────────────────────────
next_runbook_id() {
  local last
  last=$(grep -oE '## RB-[0-9]+' "$RUNBOOKS_FILE" 2>/dev/null | grep -oE '[0-9]+' | sort -n | tail -1 || echo "0")
  printf "%03d" "$((last + 1))"
}

# ─── Adiciona runbook novo se padrão inédito ─────────────────────────────────
maybe_add_runbook() {
  local json="$1"
  local pattern root_cause resolution namespace

  pattern=$(parse_field "$json" "pattern")
  root_cause=$(parse_field "$json" "root_cause")
  resolution=$(parse_field "$json" "resolution")
  namespace=$(parse_field "$json" "namespace")

  if pattern_exists_in_runbooks "$pattern"; then
    echo "Memória: padrão '$pattern' já existe nos runbooks — nenhuma adição."
    return
  fi

  local rb_id
  rb_id=$(next_runbook_id)

  cat >> "$RUNBOOKS_FILE" <<EOF

---

## RB-$rb_id · $pattern *(gerado automaticamente)*

**Descrição:** Detectado em namespace \`$namespace\` em $(date '+%Y-%m-%d').

**Causa raiz identificada:**
$root_cause

**Diagnóstico sugerido:**
\`\`\`bash
bash tools/kubectl-wrapper.sh describe pod <pod> -n $namespace
bash tools/kubectl-wrapper.sh logs <pod> -n $namespace --previous --tail=100
\`\`\`

**Resolução aplicada:**
\`\`\`bash
$resolution
\`\`\`

**Fonte:** gerado automaticamente pelo diagnostics-engine com base em incidente real.
EOF

  echo "Memória: novo runbook RB-$rb_id adicionado para padrão '$pattern'."
}

# ─── Entry point ─────────────────────────────────────────────────────────────
if [ "${1:-}" = "" ]; then
  echo "Uso: bash tools/update-runbook.sh '<JSON do incidente>'"
  exit 1
fi

append_history "$1"
maybe_add_runbook "$1"

echo "Memória: atualização concluída."
