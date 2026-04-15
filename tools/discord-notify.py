#!/usr/bin/env python3
"""
tools/discord-notify.py
Envia embed de alerta para o canal Discord.
Uso: python3 tools/discord-notify.py '<JSON do solution-advisor>'

Apenas stdlib — sem dependências externas.
"""

import json
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DISCORD_DIR = PROJECT_DIR / "reports" / "discord"


# ─── Carrega webhook URL de múltiplas fontes ──────────────────────────────────

def load_webhook_url() -> str:
    # 1. Variável já no ambiente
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

def send_discord(advisor_json: str) -> None:
    webhook = load_webhook_url()
    if not webhook:
        print("Discord: DISCORD_WEBHOOK_URL não encontrada.")
        print("  → Adicione ao arquivo .env: DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...")
        sys.exit(1)

    try:
        data = json.loads(advisor_json)
    except json.JSONDecodeError as e:
        print(f"Discord: JSON inválido — {e}")
        sys.exit(1)

    severity   = data.get("severity", "P3")
    what       = data.get("what_happened", "Incidente detectado")
    impact     = data.get("impact", "")
    action     = data.get("recommended_action", "")
    confidence = data.get("confidence_level", "")
    namespace  = data.get("namespace", "n/a")
    ts         = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    date_str   = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    color_map = {"P1": 14959682, "P2": 15695127}
    emoji_map = {"P1": "🔴",     "P2": "🟡"}
    color = color_map.get(severity, 3643476)
    emoji = emoji_map.get(severity, "🔵")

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
    ns_slug = namespace.replace("/", "-").replace(":", "-")
    payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        webhook,
        data=payload_bytes,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = resp.status
    except urllib.error.HTTPError as e:
        status = e.code
    except urllib.error.URLError as e:
        print(f"Discord: erro de rede — {e.reason}")
        _save_payload(payload, date_str, ns_slug, "failed")
        sys.exit(1)

    if status == 204:
        saved = _save_payload(payload, date_str, ns_slug, "sent")
        print(f"Discord: notificação enviada ({severity})")
        print(f"Discord: payload salvo em reports/discord/{saved.name}")
    else:
        saved = _save_payload(payload, date_str, ns_slug, "failed")
        print(f"Discord: falha HTTP {status} — payload salvo em reports/discord/{saved.name}")


def _save_payload(payload: dict, date_str: str, ns_slug: str, status: str) -> Path:
    filename = DISCORD_DIR / f"{date_str}-{ns_slug}-{status}.json"
    filename.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    return filename


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python3 tools/discord-notify.py '<JSON do solution-advisor>'")
        sys.exit(1)
    send_discord(sys.argv[1])
