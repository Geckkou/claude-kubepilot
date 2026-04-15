#!/usr/bin/env python3
"""
tools/read-history.py
Substitui o agente history-reader — sem consumir tokens Claude.

Lê memory/history.md e memory/runbooks.md localmente, filtra por namespace
e retorna o mesmo JSON que o agente produziria.

Uso: python3 tools/read-history.py <namespace>
     Saída: JSON em stdout
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

PROJECT_DIR   = Path(__file__).resolve().parent.parent
HISTORY_FILE  = PROJECT_DIR / "memory" / "history.md"
RUNBOOKS_FILE = PROJECT_DIR / "memory" / "runbooks.md"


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

    return incidents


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
    if not RUNBOOKS_FILE.exists():
        return []
    content = RUNBOOKS_FILE.read_text(encoding="utf-8")
    # Extrai linhas como "RB-001 · OOMKilled"
    return re.findall(r"(RB-\d+\s*·\s*[^\n*]+?)(?:\s*\*|$)", content, re.MULTILINE)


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
    incidents = parse_history(namespace)
    recurrent = detect_recurrent(incidents)
    runbooks  = parse_runbooks()

    result = {
        "namespace_has_history": len(incidents) > 0,
        "previous_incidents":    incidents,
        "recurrent_patterns":    recurrent,
        "known_runbooks":        runbooks,
        "investigator_hint":     build_hint(namespace, incidents, recurrent),
    }

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
