#!/bin/bash
# =============================================================================
# tools/kubectl-wrapper.sh
# Wrapper seguro para o K8s Troubleshoot Skill
# EKS / Node Groups EC2 — somente leitura
# =============================================================================
set -euo pipefail

AUDIT_LOG="/tmp/k8s-skill-audit-$(date +%Y%m%d).log"

# Localiza o clusters.conf relativo ao próprio script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLUSTERS_CONF="$SCRIPT_DIR/../config/clusters.conf"

if [ ! -f "$CLUSTERS_CONF" ]; then
  echo "Erro: $CLUSTERS_CONF não encontrado."
  exit 1
fi

source "$CLUSTERS_CONF"

# Carrega contexto salvo por --use-context (se KUBECONFIG não estiver já definido)
if [ -z "${KUBECONFIG:-}" ] && [ -f /tmp/k8s-skill-context.sh ]; then
  source /tmp/k8s-skill-context.sh
fi

BLOCKED_COMMANDS=("delete" "apply" "edit" "patch" "replace" "create"
                  "scale" "rollout undo" "rollout restart" "drain"
                  "cordon" "taint" "exec")

log_audit() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$AUDIT_LOG"; }

is_blocked() {
  local cmd="$*"
  for b in "${BLOCKED_COMMANDS[@]}"; do
    if echo "$cmd" | grep -qE "(^|\s)kubectl\s+$b(\s|$)"; then return 0; fi
  done
  return 1
}

# -----------------------------------------------------------------------------
# Função interna: enumera todos os contextos disponíveis nas pastas declaradas
# em clusters.conf e preenche os arrays globais CONTEXTS, CTX_FILES, CTX_GROUPS.
# Usada por --list-contexts e --use-context para não duplicar a lógica de busca.
# -----------------------------------------------------------------------------
enumerate_contexts() {
  CONTEXTS=(); CTX_FILES=(); CTX_GROUPS=()

  for entry in "${CLUSTER_GROUPS[@]}"; do
    local group_name="${entry%%|*}"
    local group_dir="${entry##*|}"

    if [ ! -d "$group_dir" ]; then
      echo "[aviso] Pasta não encontrada: $group_dir — pulando." >&2
      continue
    fi

    while IFS= read -r -d '' f; do
      grep -q "kind: Config" "$f" 2>/dev/null || continue
      while IFS= read -r ctx; do
        [ -z "$ctx" ] && continue
        CONTEXTS+=("$ctx")
        CTX_FILES+=("$f")
        CTX_GROUPS+=("$group_name")
      done < <(KUBECONFIG="$f" kubectl config get-contexts -o name 2>/dev/null)
    done < <(find "$group_dir" -type f -print0 2>/dev/null)
  done

  if [ ${#CONTEXTS[@]} -eq 0 ]; then
    echo "Nenhum contexto encontrado. Verifique config/clusters.conf." >&2
    exit 1
  fi
}

# -----------------------------------------------------------------------------
# --list-contexts
# Emite JSON com todos os contextos disponíveis, agrupados.
# Não faz prompt — projetado para ser chamado pelo orquestrador Claude Code,
# que apresenta a lista ao usuário e obtém a resposta via chat.
#
# Saída: { "total": N, "contexts": [ { "index", "name", "group", "file" }, ... ] }
# -----------------------------------------------------------------------------
list_contexts() {
  enumerate_contexts

  python3 - "${CONTEXTS[@]}" "${CTX_FILES[@]}" "${CTX_GROUPS[@]}" \
            "${#CONTEXTS[@]}" << 'PYEOF'
import json, sys

args  = sys.argv[1:]
n     = int(args[-1])
names  = args[:n]
files  = args[n:2*n]
groups = args[2*n:3*n]

contexts = [
    {"index": i + 1, "name": names[i], "group": groups[i], "file": files[i]}
    for i in range(n)
]
print(json.dumps({"total": n, "contexts": contexts}, ensure_ascii=False, indent=2))
PYEOF
}

# -----------------------------------------------------------------------------
# --use-context <N>
# Aplica o contexto de índice N (1-based), valida conectividade e salva em
# /tmp/k8s-skill-context.sh para uso nas etapas seguintes.
#
# Saída: { "status": "ok|error", "context", "group", "file", "nodes", "message" }
# -----------------------------------------------------------------------------
use_context() {
  local choice="${1:-}"

  enumerate_contexts
  local total=${#CONTEXTS[@]}

  if ! [[ "$choice" =~ ^[0-9]+$ ]] || [ "$choice" -lt 1 ] || [ "$choice" -gt "$total" ]; then
    python3 -c "import json,sys; print(json.dumps({'status':'error','message':f'Índice inválido: {sys.argv[1]} (1-{sys.argv[2]})'}))" \
      "$choice" "$total"
    exit 1
  fi

  local idx=$(( choice - 1 ))
  local sel_ctx="${CONTEXTS[$idx]}"
  local sel_cfg="${CTX_FILES[$idx]}"
  local sel_group="${CTX_GROUPS[$idx]}"

  export KUBECONFIG="$sel_cfg"
  kubectl config use-context "$sel_ctx" > /dev/null 2>&1

  local nodes_out exit_code=0
  nodes_out=$(kubectl get nodes --no-headers --request-timeout=10s 2>&1) || exit_code=$?

  if [ "$exit_code" -ne 0 ]; then
    python3 -c "
import json,sys
print(json.dumps({'status':'error','context':sys.argv[1],'group':sys.argv[2],
                  'message':'Falha ao conectar — verifique credenciais AWS (aws sso login). Erro: '+sys.argv[3]}))" \
      "$sel_ctx" "$sel_group" "$nodes_out"
    exit 1
  fi

  local n; n=$(echo "$nodes_out" | wc -l | tr -d ' ')

  log_audit "CONTEXT_SELECTED group='$sel_group' ctx=$sel_ctx cfg=$sel_cfg nodes=$n"
  {
    echo "export KUBECONFIG='$sel_cfg'"
    echo "export K8S_SELECTED_CONTEXT='$sel_ctx'"
    echo "export K8S_SELECTED_GROUP='$sel_group'"
  } > /tmp/k8s-skill-context.sh

  python3 -c "
import json,sys
print(json.dumps({'status':'ok','context':sys.argv[1],'group':sys.argv[2],
                  'file':sys.argv[3],'nodes':int(sys.argv[4])}))" \
    "$sel_ctx" "$sel_group" "$sel_cfg" "$n"
}

# --select-context mantido como fallback para uso direto no terminal
select_context() {
  enumerate_contexts
  local total=${#CONTEXTS[@]}

  echo ""
  echo "Clusters disponíveis:"
  echo "══════════════════════════════════════════════════════════════════════"
  local prev_group=""
  for i in "${!CONTEXTS[@]}"; do
    if [ "${CTX_GROUPS[$i]}" != "$prev_group" ]; then
      echo ""; echo "  ▸ ${CTX_GROUPS[$i]}"; prev_group="${CTX_GROUPS[$i]}"
    fi
    printf "      [%d] %s\n" "$((i+1))" "${CONTEXTS[$i]}"
  done
  echo ""; echo "══════════════════════════════════════════════════════════════════════"; echo ""
  read -rp "Qual contexto usar? [1-$total]: " choice
  use_context "$choice"
}

run_kubectl() {
  local full_cmd="kubectl $*"
  if is_blocked "$full_cmd"; then
    echo "BLOQUEADO: '$full_cmd' não permitido no modo somente-leitura."
    log_audit "BLOCKED cmd='$full_cmd'"; exit 1
  fi
  log_audit "EXEC cmd='kubectl --request-timeout=30s $*'"
  kubectl --request-timeout=30s "$@" 2>&1
  log_audit "RESULT exit_code=$?"
}

# -----------------------------------------------------------------------------
# --json <cmd>: mesmo que run_kubectl mas envolve o output em JSON estruturado.
# Retorna:
#   { "status": "ok|error|blocked", "exit_code": N,
#     "command": "kubectl ...", "output": "<texto>" }
# Útil quando o agente precisa detectar falha programaticamente sem parsear stderr.
# -----------------------------------------------------------------------------
run_kubectl_json() {
  local full_cmd="kubectl $*"

  if is_blocked "$full_cmd"; then
    log_audit "BLOCKED cmd='$full_cmd'"
    python3 -c "
import json, sys
print(json.dumps({
  'status':    'blocked',
  'exit_code': 1,
  'command':   sys.argv[1],
  'output':    'BLOQUEADO: comando nao permitido no modo somente-leitura'
}))" "$full_cmd"
    return 1
  fi

  log_audit "EXEC cmd='kubectl --request-timeout=30s $*' (json-mode)"

  local output exit_code=0
  output=$(kubectl --request-timeout=30s "$@" 2>&1) || exit_code=$?

  log_audit "RESULT exit_code=$exit_code"

  python3 -c "
import json, sys
status = 'ok' if int(sys.argv[1]) == 0 else 'error'
print(json.dumps({
  'status':    status,
  'exit_code': int(sys.argv[1]),
  'command':   sys.argv[2],
  'output':    sys.argv[3]
}))" "$exit_code" "$full_cmd" "$output"
}

case "${1:-}" in
  --list-contexts)  list_contexts ;;
  --use-context)    use_context "${2:-}" ;;
  --select-context) select_context ;;          # fallback interativo (terminal direto)
  --audit-log)      cat "$AUDIT_LOG" 2>/dev/null || echo "Nenhum log encontrado." ;;
  --json)           shift; run_kubectl_json "$@" ;;
  "")               echo "Uso: kubectl-wrapper.sh --list-contexts | --use-context <N> | --select-context | --audit-log | --json <cmd> | <cmd kubectl>"; exit 1 ;;
  *)                run_kubectl "$@" ;;
esac
