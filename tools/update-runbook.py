#!/usr/bin/env python3
"""
tools/update-runbook.py
Persiste o incidente no histórico e atualiza runbooks com padrões novos.

Uso: python3 tools/update-runbook.py '<JSON>'

JSON esperado:
{
  "namespace":        "payment-service",
  "cluster":          "arn:aws:eks:...",
  "severity":         "P1",
  "pattern":          "OOMKilled",
  "root_cause":       "Memory limit de 256Mi insuficiente após deploy v2.4.1",
  "confidence":       "Alto",
  "resolution":       "kubectl set resources deployment payment-service ...",
  "report_file":      "reports/markdown/2026-04-14-payment-service.md",
  "duration_minutes": 14
}

Campo "duration_minutes" é opcional. Quando presente, é persistido no histórico
e alimenta o cálculo de estimativa em investigações futuras do mesmo namespace.


Apenas stdlib — sem dependências externas.
"""

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR  = Path(__file__).resolve().parent.parent
HISTORY_FILE = PROJECT_DIR / "memory" / "history.md"
RUNBOOKS_FILE = PROJECT_DIR / "memory" / "runbooks.md"


# ─── Parseia entrada ─────────────────────────────────────────────────────────

def load_input(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"update-runbook: JSON inválido — {e}")
        sys.exit(1)


# ─── Registra incidente no histórico ─────────────────────────────────────────

def append_history(data: dict) -> None:
    namespace        = data.get("namespace",        "desconhecido")
    cluster          = data.get("cluster",          "")
    severity         = data.get("severity",         "")
    pattern          = data.get("pattern",          "Inconclusivo")
    root_cause       = data.get("root_cause",       "")
    confidence       = data.get("confidence",       "")
    resolution       = data.get("resolution",       "")
    report_file      = data.get("report_file",      "")
    duration_minutes = data.get("duration_minutes", None)
    date_str         = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    duration_line = (
        f"**Duração:** {duration_minutes} min\n" if duration_minutes is not None else ""
    )

    entry = (
        f"\n## {date_str} · {namespace} · {pattern}\n"
        f"**Cluster:** {cluster}\n"
        f"**Severidade:** {severity}\n"
        f"**Confiança:** {confidence}\n"
        f"**Causa raiz:** {root_cause}\n"
        f"**Resolução aplicada:** {resolution}\n"
        f"{duration_line}"
        f"**Relatório:** {report_file}\n"
    )

    with HISTORY_FILE.open("a", encoding="utf-8") as f:
        f.write(entry)

    print("Memória: incidente registrado em memory/history.md")


# ─── Verifica se padrão já existe nos runbooks ───────────────────────────────

def pattern_exists(pattern: str) -> bool:
    if not RUNBOOKS_FILE.exists():
        return False
    content = RUNBOOKS_FILE.read_text(encoding="utf-8")
    return bool(re.search(rf"##\s+RB-\d+\s+·\s+{re.escape(pattern)}", content, re.IGNORECASE))


def next_runbook_id() -> str:
    if not RUNBOOKS_FILE.exists():
        return "001"
    content = RUNBOOKS_FILE.read_text(encoding="utf-8")
    ids = re.findall(r"##\s+RB-(\d+)", content)
    last = max((int(i) for i in ids), default=0)
    return f"{last + 1:03d}"


# ─── Adiciona runbook novo se padrão inédito ─────────────────────────────────

def maybe_add_runbook(data: dict) -> None:
    pattern    = data.get("pattern",    "Inconclusivo")
    root_cause = data.get("root_cause", "")
    resolution = data.get("resolution", "")
    namespace  = data.get("namespace",  "")
    date_str   = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if pattern_exists(pattern):
        print(f"Memória: padrão '{pattern}' já existe nos runbooks — nenhuma adição.")
        return

    rb_id = next_runbook_id()

    entry = (
        f"\n---\n\n"
        f"## RB-{rb_id} · {pattern} *(gerado automaticamente)*\n\n"
        f"**Descrição:** Detectado em namespace `{namespace}` em {date_str}.\n\n"
        f"**Causa raiz identificada:**\n"
        f"{root_cause}\n\n"
        f"**Diagnóstico sugerido:**\n"
        f"```bash\n"
        f"bash tools/kubectl-wrapper.sh describe pod <pod> -n {namespace}\n"
        f"bash tools/kubectl-wrapper.sh logs <pod> -n {namespace} --previous --tail=100\n"
        f"```\n\n"
        f"**Resolução aplicada:**\n"
        f"```bash\n"
        f"{resolution}\n"
        f"```\n\n"
        f"**Fonte:** gerado automaticamente pelo diagnostics-engine com base em incidente real.\n"
    )

    with RUNBOOKS_FILE.open("a", encoding="utf-8") as f:
        f.write(entry)

    print(f"Memória: novo runbook RB-{rb_id} adicionado para padrão '{pattern}'.")


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python3 tools/update-runbook.py '<JSON do incidente>'")
        sys.exit(1)

    data = load_input(sys.argv[1])
    append_history(data)
    maybe_add_runbook(data)
    print("Memória: atualização concluída.")
