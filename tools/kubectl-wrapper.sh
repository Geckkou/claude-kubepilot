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

select_context() {
  local contexts=() ctx_files=() ctx_groups=()

  echo ""
  echo "Carregando clusters de: config/clusters.conf"
  echo ""

  # Itera sobre cada grupo declarado no clusters.conf
  for entry in "${CLUSTER_GROUPS[@]}"; do
    local group_name="${entry%%|*}"
    local group_dir="${entry##*|}"

    if [ ! -d "$group_dir" ]; then
      echo "  [aviso] Pasta não encontrada: $group_dir — pulando."
      continue
    fi

    # Coleta todos os kubeconfigs válidos dentro da pasta do grupo
    while IFS= read -r -d '' f; do
      grep -q "kind: Config" "$f" 2>/dev/null || continue
      while IFS= read -r ctx; do
        [ -z "$ctx" ] && continue
        contexts+=("$ctx")
        ctx_files+=("$f")
        ctx_groups+=("$group_name")
      done < <(KUBECONFIG="$f" kubectl config get-contexts -o name 2>/dev/null)
    done < <(find "$group_dir" -type f -print0 2>/dev/null)
  done

  [ ${#contexts[@]} -eq 0 ] && { echo "Nenhum contexto encontrado. Verifique config/clusters.conf."; exit 1; }

  # Exibe menu agrupado por cluster
  echo "Clusters disponíveis:"
  echo "══════════════════════════════════════════════════════════════════════"
  local prev_group=""
  for i in "${!contexts[@]}"; do
    if [ "${ctx_groups[$i]}" != "$prev_group" ]; then
      echo ""
      echo "  ▸ ${ctx_groups[$i]}"
      prev_group="${ctx_groups[$i]}"
    fi
    # Extrai nome curto do arquivo kubeconfig para exibição
    local cfg_name
    cfg_name=$(basename "${ctx_files[$i]}")
    printf "      [%d] %s\n" "$((i+1))" "${contexts[$i]}"
  done
  echo ""
  echo "══════════════════════════════════════════════════════════════════════"
  echo ""
  read -rp "Qual contexto usar? [1-${#contexts[@]}]: " choice

  if ! [[ "$choice" =~ ^[0-9]+$ ]] || [ "$choice" -lt 1 ] || [ "$choice" -gt "${#contexts[@]}" ]; then
    echo "Opção inválida."; exit 1
  fi

  local sel_ctx="${contexts[$((choice-1))]}"
  local sel_cfg="${ctx_files[$((choice-1))]}"
  local sel_group="${ctx_groups[$((choice-1))]}"
  export KUBECONFIG="$sel_cfg"
  kubectl config use-context "$sel_ctx" > /dev/null

  echo ""
  echo "Grupo    : $sel_group"
  echo "Contexto : $sel_ctx"
  echo "Config   : $sel_cfg"
  echo ""
  echo "Validando acesso ao cluster..."
  kubectl get nodes --request-timeout=10s > /dev/null 2>&1 \
    || { echo "Falha ao conectar — verifique credenciais AWS (aws sso login --profile <profile>)."; exit 1; }

  local n; n=$(kubectl get nodes --no-headers 2>/dev/null | wc -l | tr -d ' ')
  echo "Cluster ok — $n node(s) encontrado(s)."

  log_audit "CONTEXT_SELECTED group='$sel_group' ctx=$sel_ctx cfg=$sel_cfg nodes=$n"
  echo "export KUBECONFIG='$sel_cfg'" > /tmp/k8s-skill-context.sh
  echo "export K8S_SELECTED_CONTEXT='$sel_ctx'" >> /tmp/k8s-skill-context.sh
  echo "export K8S_SELECTED_GROUP='$sel_group'" >> /tmp/k8s-skill-context.sh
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
  --select-context) select_context ;;
  --audit-log) cat "$AUDIT_LOG" 2>/dev/null || echo "Nenhum log encontrado." ;;
  --json) shift; run_kubectl_json "$@" ;;
  "") echo "Uso: kubectl-wrapper.sh --select-context | --audit-log | --json <cmd> | <cmd kubectl>"; exit 1 ;;
  *) run_kubectl "$@" ;;
esac
