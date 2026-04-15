#!/bin/bash
# =============================================================================
# tools/discord-notify.sh
# Envia embed de alerta para o canal Discord
# Uso: bash tools/discord-notify.sh '<JSON do solution-advisor>'
# =============================================================================
set -euo pipefail

# Localiza o projeto relativo ao próprio script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$SCRIPT_DIR/.."

# Carrega DISCORD_WEBHOOK_URL de múltiplas fontes (em ordem de prioridade)
load_webhook_url() {
  # 1. Já está no ambiente — ok
  [ -n "${DISCORD_WEBHOOK_URL:-}" ] && return

  # 2. Arquivo .env na raiz do projeto
  local env_file="$PROJECT_DIR/.env"
  if [ -f "$env_file" ]; then
    local val
    val=$(grep -E '^DISCORD_WEBHOOK_URL=' "$env_file" | cut -d'=' -f2- | tr -d '"' | tr -d "'")
    [ -n "$val" ] && { export DISCORD_WEBHOOK_URL="$val"; echo "Discord: URL carregada de .env"; return; }
  fi

  # 3. ~/.zshrc (usuários macOS que definem vars só no zsh)
  if [ -f "$HOME/.zshrc" ]; then
    local val
    val=$(grep -E '^export DISCORD_WEBHOOK_URL=' "$HOME/.zshrc" | tail -1 | cut -d'=' -f2- | tr -d '"' | tr -d "'")
    [ -n "$val" ] && { export DISCORD_WEBHOOK_URL="$val"; echo "Discord: URL carregada de ~/.zshrc"; return; }
  fi

  # 4. ~/.zprofile
  if [ -f "$HOME/.zprofile" ]; then
    local val
    val=$(grep -E '^export DISCORD_WEBHOOK_URL=' "$HOME/.zprofile" | tail -1 | cut -d'=' -f2- | tr -d '"' | tr -d "'")
    [ -n "$val" ] && { export DISCORD_WEBHOOK_URL="$val"; echo "Discord: URL carregada de ~/.zprofile"; return; }
  fi
}

send_discord() {
  local advisor_json="$1"

  load_webhook_url
  local webhook="${DISCORD_WEBHOOK_URL:-}"

  if [ -z "$webhook" ]; then
    echo "Discord: DISCORD_WEBHOOK_URL não encontrada."
    echo "  → Adicione ao arquivo .env do projeto: DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/..."
    exit 1
  fi

  # Extrai campos do JSON do solution-advisor
  local severity what impact action confidence namespace ts date_prefix
  severity=$(echo "$advisor_json"    | grep -o '"severity":"[^"]*"'           | cut -d'"' -f4)
  what=$(echo "$advisor_json"        | grep -o '"what_happened":"[^"]*"'      | cut -d'"' -f4)
  impact=$(echo "$advisor_json"      | grep -o '"impact":"[^"]*"'             | cut -d'"' -f4)
  action=$(echo "$advisor_json"      | grep -o '"recommended_action":"[^"]*"' | cut -d'"' -f4)
  confidence=$(echo "$advisor_json"  | grep -o '"confidence_level":"[^"]*"'   | cut -d'"' -f4)
  namespace=$(echo "$advisor_json"   | grep -o '"namespace":"[^"]*"'          | cut -d'"' -f4)
  ts=$(date '+%Y-%m-%dT%H:%M:%SZ')
  date_prefix=$(date '+%Y-%m-%d')

  # Pasta de destino dos embeds
  local discord_dir="$PROJECT_DIR/reports/discord"
  mkdir -p "$discord_dir"

  # Cor por severidade
  local color
  case "$severity" in
    P1) color=14959682 ;;  # vermelho
    P2) color=15695127 ;;  # âmbar
    *)  color=3643476  ;;  # azul
  esac

  # Emoji por severidade
  local emoji
  case "$severity" in P1) emoji="🔴" ;; P2) emoji="🟡" ;; *) emoji="🔵" ;; esac

  local payload
  payload=$(cat <<EOF
{
  "username": "K8s-Bot",
  "embeds": [{
    "title": "$emoji $severity · $what",
    "description": "**O que aconteceu:** $what\n**Impacto:** $impact\n**Ação recomendada:** \`$action\`",
    "color": $color,
    "fields": [
      { "name": "Namespace",   "value": "${namespace:-n/a}", "inline": true },
      { "name": "Confiança",   "value": "$confidence",       "inline": true },
      { "name": "Gerado em",   "value": "$ts",               "inline": true }
    ],
    "footer": { "text": "K8s Troubleshoot Skill" }
  }]
}
EOF
)

  local http_code
  http_code=$(curl -s -o /dev/null -w "%{http_code}" \
    -H "Content-Type: application/json" \
    -d "$payload" "$webhook")

  local ns_slug="${namespace:-unknown}"
  if [ "$http_code" -eq 204 ]; then
    local sent_file="$discord_dir/${date_prefix}-${ns_slug}-sent.json"
    echo "$payload" > "$sent_file"
    echo "Discord: notificação enviada ($severity)"
    echo "Discord: payload salvo em reports/discord/$(basename "$sent_file")"
  else
    local failed_file="$discord_dir/${date_prefix}-${ns_slug}-failed.json"
    echo "$payload" > "$failed_file"
    echo "Discord: falha HTTP $http_code — payload salvo em reports/discord/$(basename "$failed_file")"
  fi
}

# Entry point para chamada direta
if [ "${1:-}" != "" ]; then
  send_discord "$1"
else
  echo "Uso: bash tools/discord-notify.sh '<JSON do solution-advisor>'"
  exit 1
fi
