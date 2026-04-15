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

# Duração típica por padrão (minutos) — usado quando não há histórico com duration_minutes
PATTERN_DURATION_DEFAULTS: dict[str, int] = {
    "OOMKilled":                      8,
    "CrashLoopBackOff":              12,
    "ImagePullBackOff":               5,
    "ErrImagePull":                   5,
    "Pending":                        6,
    "Evicted":                        7,
    "Service sem Endpoints":         10,
    "Network failure":               10,
    "ConfigMap ou Secret ausente":    6,
    "CreateContainerError":           8,
    "Liveness/Readiness":             8,
    "Node NotReady":                 15,
    "CoreDNS degradado":             10,
    "Resource starvation":           12,
    "Bad deploy":                    10,
    "Inconclusivo":                  20,
}
DEFAULT_DURATION_MINUTES = 12   # fallback genérico quando padrão não está na tabela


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

        # Extrai duration_minutes se presente na entrada
        dur_match = re.search(r"\*\*Duração:\*\*\s*(\d+)\s*min", block)
        duration_minutes = int(dur_match.group(1)) if dur_match else None

        incidents.append({
            "date":             date,
            "pattern":          pattern or "Inconclusivo",
            "root_cause":       field("Causa raiz"),
            "resolution":       field("Resolução aplicada"),
            "severity":         field("Severidade"),
            "confidence":       field("Confiança"),
            "duration_minutes": duration_minutes,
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


# ─── Estimativa de duração ───────────────────────────────────────────────────

def estimate_duration(incidents: list[dict], recurrent: list[dict]) -> dict:
    """Estima a duração da investigação em minutos.

    Estratégia (em ordem de prioridade):
    1. Média ponderada das entradas com duration_minutes no histórico do namespace
       — incidentes mais recentes têm peso maior (posição 1 = peso N, posição 2 = N-1, ...)
    2. Fallback: tabela estática PATTERN_DURATION_DEFAULTS pelo padrão mais recorrente
    3. Fallback genérico: DEFAULT_DURATION_MINUTES

    Retorna:
      { "minutes": N, "label": "~N min", "basis": "historical_avg|pattern_default|generic" }
    """
    # 1. Tenta média ponderada do histórico
    entries_with_duration = [
        i for i in incidents if i.get("duration_minutes") is not None
    ]
    if entries_with_duration:
        n = len(entries_with_duration)
        # mais recentes primeiro (incidents já está ordenado desc por date)
        weights = list(range(n, 0, -1))
        weighted_sum = sum(
            e["duration_minutes"] * w
            for e, w in zip(entries_with_duration, weights)
        )
        avg = round(weighted_sum / sum(weights))
        return {"minutes": avg, "label": f"~{avg} min", "basis": "historical_avg"}

    # 2. Fallback por padrão mais recorrente (ou mais recente)
    top_pattern = (
        recurrent[0]["pattern"] if recurrent
        else (incidents[0]["pattern"] if incidents else "")
    )
    if top_pattern:
        for key, minutes in PATTERN_DURATION_DEFAULTS.items():
            if key.lower() in top_pattern.lower() or top_pattern.lower() in key.lower():
                return {"minutes": minutes, "label": f"~{minutes} min", "basis": "pattern_default"}

    # 3. Fallback genérico
    return {
        "minutes": DEFAULT_DURATION_MINUTES,
        "label":   f"~{DEFAULT_DURATION_MINUTES} min",
        "basis":   "generic",
    }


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

    namespace  = sys.argv[1].strip()
    incidents  = parse_history(namespace)   # já limitado a MAX_INCIDENTS, mais recentes primeiro
    recurrent  = detect_recurrent(incidents)
    runbooks   = parse_runbooks()
    rel_ids    = relevant_runbook_ids(incidents, runbooks)
    duration   = estimate_duration(incidents, recurrent)

    result = {
        "namespace_has_history":  len(incidents) > 0,
        "previous_incidents":     incidents,           # ≤ MAX_INCIDENTS entradas
        "recurrent_patterns":     recurrent,
        "known_runbooks":         runbooks,            # lista completa compacta (títulos)
        "relevant_runbook_ids":   rel_ids,             # subset: só os que batem com padrões do namespace
        "estimated_duration":     duration,            # { minutes, label, basis }
        "investigator_hint":      build_hint(namespace, incidents, recurrent),
    }

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
