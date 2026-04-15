#!/usr/bin/env python3
"""
tools/read-history.py
Substitui o agente history-reader — sem consumir tokens Claude.

Lê memory/history.md e memory/runbooks.md localmente, filtra por namespace
e retorna o mesmo JSON que o agente produziria.

Uso: python3 tools/read-history.py <namespace>
     Saída: JSON em stdout

OT-10: pré-filtragem antes de enviar ao diagnostics-engine
  - previous_incidents limitados a MAX_INCIDENTS mais recentes
  - known_runbooks mantém lista completa de títulos (compacta)
  - relevant_runbook_ids: apenas os IDs cujos padrões aparecem no histórico
    do namespace → diagnostics-engine recebe hint sem precisar varrer tudo
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

PROJECT_DIR   = Path(__file__).resolve().parent.parent
HISTORY_FILE  = PROJECT_DIR / "memory" / "history.md"
RUNBOOKS_FILE = PROJECT_DIR / "memory" / "runbooks.md"

MAX_INCIDENTS = 10   # máximo de incidentes passados enviados ao diagnostics-engine


# ─── Parseia history.md ───────────────────────────────────────────────────────

def parse_history(namespace: str) -> list[dict]:
    """Retorna apenas os incidentes do namespace alvo."""
    if not HISTORY_FILE.exists():
        return []

    content = HISTORY_FILE.read_text(encoding="utf-8")

    # Cada entrada começa com: ## YYYY-MM-DD · <namespace> · <pattern>
    blocks = re.split(r"\n(?=## \d{4}-\d{2}-\d{2} ·)", content)
    incidents = []

    for block in blocks:
        header = re.match(r"## (\d{4}-\d{2}-\d{2}) · ([^·\n]+) · ([^\n]*)", block)
        if not header:
            continue

        date       = header.group(1).strip()
        ns         = header.group(2).strip()
        pattern    = header.group(3).strip()

        # Filtra pelo namespace exato
        if ns != namespace:
            continue

        def field(label: str) -> str:
            m = re.search(rf"\*\*{label}:\*\*\s*(.+)", block)
            return m.group(1).strip() if m else ""

        incidents.append({
            "date":       date,
            "pattern":    pattern or "Inconclusivo",
            "root_cause": field("Causa raiz"),
            "resolution": field("Resolução aplicada"),
            "severity":   field("Severidade"),
            "confidence": field("Confiança"),
        })

    # Retorna os mais recentes primeiro, limitado a MAX_INCIDENTS
    incidents.sort(key=lambda x: x["date"], reverse=True)
    return incidents[:MAX_INCIDENTS]


# ─── Detecta padrões recorrentes ─────────────────────────────────────────────

def detect_recurrent(incidents: list[dict]) -> list[dict]:
    counter = Counter(i["pattern"] for i in incidents if i["pattern"])
    recurrent = []
    for pattern, count in counter.most_common():
        if count < 2:
            continue
        last_seen = max(
            i["date"] for i in incidents if i["pattern"] == pattern
        )
        recurrent.append({
            "pattern":     pattern,
            "occurrences": count,
            "last_seen":   last_seen,
        })
    return recurrent


# ─── Parseia runbooks.md ──────────────────────────────────────────────────────

def parse_runbooks() -> list[str]:
    """Retorna lista compacta de todos os runbooks: ['RB-001 · OOMKilled', ...]."""
    if not RUNBOOKS_FILE.exists():
        return []
    content = RUNBOOKS_FILE.read_text(encoding="utf-8")
    # Cada seção começa com: ## RB-001 · <Padrão>
    return re.findall(r"##\s+(RB-\d+\s*·\s*[^\n]+)", content)


def relevant_runbook_ids(incidents: list[dict], all_runbooks: list[str]) -> list[str]:
    """Retorna apenas os IDs de runbooks cujos padrões aparecem no histórico do namespace.

    Ex: se o namespace teve OOMKilled, retorna ["RB-001"] em vez de todos os 10+.
    O diagnostics-engine usa isso como dica rápida sem varrer a lista inteira.
    """
    # Padrões vistos neste namespace (sem duplicata)
    namespace_patterns = {i["pattern"].lower() for i in incidents if i["pattern"]}

    matched = []
    for entry in all_runbooks:
        # entry: "RB-001 · OOMKilled"
        m = re.match(r"(RB-\d+)\s*·\s*(.+)", entry)
        if not m:
            continue
        rb_id    = m.group(1)
        rb_label = m.group(2).strip().lower()
        # Verifica se algum padrão do namespace está contido no nome do runbook
        if any(pat in rb_label or rb_label in pat for pat in namespace_patterns):
            matched.append(rb_id)

    return matched


# ─── Monta investigator_hint ──────────────────────────────────────────────────

def build_hint(namespace: str, incidents: list[dict], recurrent: list[dict]) -> str:
    n = len(incidents)
    if n == 0:
        return f"Namespace {namespace} sem histórico anterior. Investigando sem viés."

    most_common = recurrent[0]["pattern"] if recurrent else incidents[-1]["pattern"]
    hint = f"Namespace {namespace} teve {n} incidente(s) anterior(es). "
    hint += f"Padrão mais comum: {most_common}. "

    if recurrent:
        hint += f"Verificar {most_common} primeiro (ocorreu {recurrent[0]['occurrences']}x)."
    else:
        hint += f"Último padrão: {incidents[-1]['pattern']} em {incidents[-1]['date']}."

    return hint


# ─── Entry point ─────────────────────────────────────────────────────────────

def main() -> None:
    if len(sys.argv) < 2:
        print("Uso: python3 tools/read-history.py <namespace>", file=sys.stderr)
        sys.exit(1)

    namespace = sys.argv[1].strip()
    incidents = parse_history(namespace)   # já limitado a MAX_INCIDENTS, mais recentes primeiro
    recurrent = detect_recurrent(incidents)
    runbooks  = parse_runbooks()
    rel_ids   = relevant_runbook_ids(incidents, runbooks)

    result = {
        "namespace_has_history":  len(incidents) > 0,
        "previous_incidents":     incidents,           # ≤ MAX_INCIDENTS entradas
        "recurrent_patterns":     recurrent,
        "known_runbooks":         runbooks,            # lista completa compacta (títulos)
        "relevant_runbook_ids":   rel_ids,             # subset: só os que batem com padrões do namespace
        "investigator_hint":      build_hint(namespace, incidents, recurrent),
    }

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
