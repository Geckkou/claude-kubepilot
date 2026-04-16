#!/usr/bin/env python3
"""
tools/discord-notify.py
Envia embed de alerta para o canal Discord.

Transporte: curl (nativo em macOS e Linux).
  - Usa Keychain/proxy do sistema automaticamente em macOS
  - Usa /etc/ssl/certs + http_proxy em Linux sem configuração extra
  - Sem dependências externas além de curl (já exigido pelo kubectl-wrapper.sh)

Uso:
  python3 tools/discord-notify.py '<JSON>'
  python3 tools/discord-notify.py /path/to/report.json
  python3 tools/discord-notify.py -   (lê stdin)
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DISCORD_DIR = PROJECT_DIR / "reports" / "discord"


# ─── Carrega webhook URL de múltiplas fontes ──────────────────────────────────

def load_webhook_url() -> str:
    """Busca a URL em cascata: env var → .env → ~/.zshrc → ~/.zprofile.

    ⚠️  Se você atualizou o .env mas ainda vê 403/404, a variável de ambiente
    da sua shell pode estar com uma URL antiga e ter prioridade sobre o .env.
    Diagnóstico: echo $DISCORD_WEBHOOK_URL
    Solução rápida: env -u DISCORD_WEBHOOK_URL python3 tools/discord-notify.py ...
    Solução permanente: atualize export DISCORD_WEBHOOK_URL= no ~/.zshrc e source ~/.zshrc
    """
    # 1. Variável de ambiente
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if url:
        return url

    # 2. Arquivo .env na raiz do projeto
    env_file = PROJECT_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith("DISCORD_WEBHOOK_URL="):
                url = line.split("=", 1)[1].strip().strip('"').strip("'")
                if url:
                    print("Discord: URL carregada de .env")
                    return url

    # 3. ~/.zshrc e ~/.zprofile
    for rc_file in [Path.home() / ".zshrc", Path.home() / ".zprofile"]:
        if rc_file.exists():
            for line in rc_file.read_text().splitlines():
                m = re.match(r'^export DISCORD_WEBHOOK_URL=["\']?([^"\']+)["\']?', line)
                if m:
                    url = m.group(1).strip()
                    if url:
                        print(f"Discord: URL carregada de {rc_file.name}")
                        return url

    return ""


# ─── Monta e envia o embed ────────────────────────────────────────────────────

def send_discord(raw_json: str) -> None:
    webhook = load_webhook_url()
    if not webhook:
        print("Discord: DISCORD_WEBHOOK_URL não encontrada.")
        print("  → Adicione ao .env: DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...")
        sys.exit(1)

    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as e:
        print(f"Discord: JSON inválido — {e}")
        sys.exit(1)

    # Aceita dois formatos:
    # 1. JSON completo do relatório (ETAPA 5): namespace na raiz, campos em data["solution"]
    # 2. JSON direto do solution-advisor: campos na raiz
    if "solution" in data:
        sol       = data["solution"]
        namespace = data.get("namespace", "n/a")
    else:
        sol       = data
        namespace = data.get("namespace", "n/a")

    severity   = sol.get("severity",           data.get("triage", {}).get("severity", "P3"))
    what       = sol.get("what_happened",      "Incidente detectado")
    impact     = sol.get("impact",             "")
    action     = sol.get("recommended_action", "")
    confidence = sol.get("confidence_level",   "")
    ts         = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    date_str   = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    color = {"P1": 14959682, "P2": 15695127}.get(severity, 3643476)
    emoji = {"P1": "🔴",     "P2": "🟡"}.get(severity, "🔵")

    payload = {
        "username": "K8s-Bot",
        "embeds": [{
            "title": f"{emoji} {severity} · {what}",
            "description": (
                f"**O que aconteceu:** {what}\n"
                f"**Impacto:** {impact}\n"
                f"**Ação recomendada:** `{action}`"
            ),
            "color": color,
            "fields": [
                {"name": "Namespace", "value": namespace,  "inline": True},
                {"name": "Confiança", "value": confidence, "inline": True},
                {"name": "Gerado em", "value": ts,         "inline": True},
            ],
            "footer": {"text": "K8s Troubleshoot Skill"},
        }],
    }

    DISCORD_DIR.mkdir(parents=True, exist_ok=True)
    ns_slug       = namespace.replace("/", "-").replace(":", "-")
    payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    status = _send_via_curl(webhook, payload_bytes)

    if status == 204:
        saved = _save_payload(payload, date_str, ns_slug, "sent")
        print(f"Discord: notificação enviada ({severity})")
        print(f"Discord: payload salvo em reports/discord/{saved.name}")
    else:
        saved = _save_payload(payload, date_str, ns_slug, "failed")
        print(f"Discord: falha HTTP {status} — payload salvo em reports/discord/{saved.name}")


# ─── Transporte via curl ──────────────────────────────────────────────────────

def _send_via_curl(webhook: str, payload_bytes: bytes) -> int:
    """Envia o payload via curl lendo de stdin (--data-binary @-).

    Funciona em macOS (Keychain + proxy nativo) e Linux (system certs + http_proxy)
    sem nenhuma configuração extra. Sem arquivo temporário — payload vai direto
    pelo pipe para stdin do curl.
    """
    try:
        result = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
             "-H", "Content-Type: application/json",
             "--data-binary", "@-",
             webhook],
            input=payload_bytes,
            capture_output=True,
            timeout=15,
        )
        code = result.stdout.decode().strip()
        return int(code) if code.isdigit() else 0
    except FileNotFoundError:
        print("Discord: curl não encontrado — instale com: brew install curl (macOS) ou apt install curl (Linux)")
        return 0
    except subprocess.TimeoutExpired:
        print("Discord: timeout ao enviar (15s)")
        return 0
    except Exception as e:
        print(f"Discord: erro ao chamar curl — {e}")
        return 0


# ─── Salva payload ────────────────────────────────────────────────────────────

def _save_payload(payload: dict, date_str: str, ns_slug: str, status: str) -> Path:
    filename = DISCORD_DIR / f"{date_str}-{ns_slug}-{status}.json"
    filename.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return filename


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python3 tools/discord-notify.py '<JSON>'")
        print("     python3 tools/discord-notify.py /path/to/report.json")
        print("     python3 tools/discord-notify.py -  (lê stdin)")
        sys.exit(1)

    arg = sys.argv[1]
    if arg == "-":
        raw = sys.stdin.read()
    else:
        p = Path(arg)
        raw = p.read_text(encoding="utf-8") if p.exists() else arg

    send_discord(raw)
