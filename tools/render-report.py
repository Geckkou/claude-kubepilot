#!/usr/bin/env python3
"""
tools/render-report.py
Preenche reports/template.md com os dados reais e salva em reports/markdown/.
Substitui o preenchimento manual pelo orquestrador — zero tokens Claude.

Uso:
  python3 tools/render-report.py '<JSON>'          # JSON inline
  python3 tools/render-report.py -                 # lê JSON do stdin
  python3 tools/render-report.py /path/to/file.json  # lê de arquivo

Recomendado quando o JSON contém logs com newlines:
  python3 tools/render-report.py /tmp/k8s-report.json

JSON de entrada esperado:
{
  "namespace":    "payment-service",
  "cluster":      "arn:aws:eks:...",
  "kube_context": "eks-prod",
  "duration":     "~12 min",

  "env_validator": {
    "k8s_version": "v1.29.0",
    "nodes_ready":  3,
    "nodes_total":  3
  },

  "pod_inspector":   { "summary": {...}, "detailed": {...} },
  "log_collector":   { "summary": {...}, "detailed": {...} },
  "resource_auditor":{ "summary": {...}, "detailed": {...} },
  "network_prober":  { "summary": {...}, "detailed": {...} },

  "diagnostics": {
    "root_cause":     "...",
    "pattern":        "OOMKilled",
    "confidence":     "Alto",
    "confidence_pct": 90,
    "evidence":       ["..."],
    "timeline":       [{"time": "...", "event": "..."}],
    "blast_radius":   ["..."]
  },

  "triage": {
    "severity":            "P1",
    "environment":         "PRODUÇÃO",
    "impact_level":        "TOTAL",
    "pods_failing_pct":    100,
    "blast_radius_level":  "Baixo",
    "severity_rationale":  "...",
    "triage_rules_applied":["..."]
  },

  "solution": {
    "impact":             "...",
    "immediate_actions":  [{"priority": 1, "action": "...", "command": "kubectl ..."}],
    "preventive_actions": [{"action": "...", "rationale": "..."}]
  }
}

Saída: caminho do arquivo gerado (stdout)
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR   = Path(__file__).resolve().parent.parent
TEMPLATE_FILE = PROJECT_DIR / "reports" / "template.md"
MARKDOWN_DIR  = PROJECT_DIR / "reports" / "markdown"
AUDIT_LOG_DIR = Path("/tmp")


# ─── Helpers de formatação ────────────────────────────────────────────────────

def fmt_list(items: list, indent: str = "- ") -> str:
    if not items:
        return "_Nenhum_"
    return "\n".join(f"{indent}{i}" for i in items)


def fmt_timeline(timeline: list[dict]) -> str:
    if not timeline:
        return "| — | Sem eventos registrados |"
    return "\n".join(
        f"| {e.get('time', '—')} | {e.get('event', '')} |"
        for e in timeline
    )


def fmt_immediate_actions(actions: list[dict]) -> str:
    if not actions:
        return "_Sem ações imediatas registradas._"
    lines = []
    for a in sorted(actions, key=lambda x: x.get("priority", 99)):
        lines.append(f"**{a.get('priority', '?')}. {a.get('action', '')}**")
        cmd = a.get("command", "")
        if cmd:
            lines.append(f"```bash\n{cmd}\n```")
    return "\n\n".join(lines)


def fmt_preventive_actions(actions: list[dict]) -> str:
    if not actions:
        return "_Sem ações preventivas registradas._"
    lines = []
    for a in actions:
        lines.append(f"- **{a.get('action', '')}**")
        rationale = a.get("rationale", "")
        if rationale:
            lines.append(f"  _{rationale}_")
    return "\n".join(lines)


def fmt_detailed_pods(detailed: dict) -> str:
    failing = detailed.get("pods_failing", [])
    if not failing:
        return "_Nenhum pod com falha detectado._"
    lines = []
    for p in failing:
        lines.append(f"**{p.get('name', '?')}** — {p.get('status', '?')}")
        lines.append(f"  - Restarts: {p.get('restarts', 0)} | Exit code: {p.get('exit_code', '—')} | Node: {p.get('node', '—')}")
        lines.append(f"  - Image: `{p.get('image', '—')}`")
        events = p.get("events", [])
        if events:
            lines.append(f"  - Events: {'; '.join(str(e) for e in events[:3])}")
    return "\n".join(lines)


def fmt_detailed_logs(detailed: dict) -> str:
    logs = detailed.get("logs", [])
    if not logs:
        return "_Nenhum log coletado._"
    lines = []
    for log in logs:
        tag = "(anterior)" if log.get("is_previous") else "(atual)"
        lines.append(f"**{log.get('pod', '?')}** {tag}")
        errors = log.get("error_lines", [])
        if errors:
            lines.append("```")
            lines.extend(str(e) for e in errors[:10])
            lines.append("```")
        stack = log.get("stack_trace")
        if stack:
            lines.append(f"<details><summary>Stack trace</summary>\n\n```\n{stack}\n```\n</details>")
    return "\n\n".join(lines)


def fmt_detailed_resources(detailed: dict) -> str:
    lines = []
    oom = detailed.get("oom_risk", [])
    if oom:
        lines.append("**OOM Risk:**")
        for r in oom:
            if isinstance(r, dict):
                lines.append(f"  - `{r.get('pod', r)}` — uso: {r.get('memory_usage', '?')} / limit: {r.get('memory_limit', '?')}")
            else:
                lines.append(f"  - `{r}`")
    no_limits = detailed.get("pods_without_limits", [])
    if no_limits:
        lines.append(f"**Pods sem limits:** {', '.join(str(p) for p in no_limits)}")
    pvc = detailed.get("pvc_unbound", [])
    if pvc:
        lines.append(f"**PVCs não vinculados:** {', '.join(str(p) for p in pvc)}")
    pressure = detailed.get("node_pressure", [])
    if pressure:
        lines.append(f"**Node pressure:** {', '.join(str(p) for p in pressure)}")
    return "\n".join(lines) if lines else "_Sem anomalias de recursos detectadas._"


def fmt_detailed_network(detailed: dict) -> str:
    lines = []
    no_ep = detailed.get("services_no_endpoints", [])
    if no_ep:
        lines.append("**Services sem endpoints:**")
        for s in no_ep:
            if isinstance(s, dict):
                lines.append(f"  - `{s.get('name', s)}` — {s.get('reason', '')}")
            else:
                lines.append(f"  - `{s}`")
    dns = detailed.get("dns_issues", [])
    if dns:
        lines.append(f"**DNS issues:** {', '.join(str(d) for d in dns)}")
    ingress = detailed.get("ingress_issues", [])
    if ingress:
        lines.append(f"**Ingress issues:** {', '.join(str(i) for i in ingress)}")
    coredns = detailed.get("coredns_status", "ok")
    lines.append(f"**CoreDNS:** {coredns}")
    return "\n".join(lines) if lines else "_Sem anomalias de rede detectadas._"


def fmt_triage_rules(rules: list) -> str:
    if not rules:
        return "_Regras não registradas._"
    return "\n".join(f"- {r}" for r in rules)


def fmt_command_errors(data: dict) -> str:
    """Consolida command_errors de todos os agentes de coleta.

    Cada agente pode incluir command_errors em seu detailed.
    Se nenhum erro ocorreu, retorna mensagem positiva.
    """
    agents = {
        "pod-inspector":   data.get("pod_inspector",    {}).get("detailed", {}),
        "log-collector":   data.get("log_collector",    {}).get("detailed", {}),
        "resource-auditor":data.get("resource_auditor", {}).get("detailed", {}),
        "network-prober":  data.get("network_prober",   {}).get("detailed", {}),
        "env-validator":   data.get("env_validator",    {}),
    }

    lines = []
    for agent, detail in agents.items():
        errors = detail.get("command_errors", [])
        for err in errors:
            if isinstance(err, dict):
                msg = err.get("error", str(err))
                pod = err.get("pod", "")
                target = f" (pod: `{pod}`)" if pod else ""
                lines.append(f"- **{agent}**{target}: `{msg}`")
            elif err:
                lines.append(f"- **{agent}**: `{err}`")

    if not lines:
        return "_Todos os comandos kubectl executaram com sucesso._"
    return (
        "> ⚠️ Os dados abaixo podem estar incompletos nas seções afetadas.\n\n"
        + "\n".join(lines)
    )


def load_audit_log() -> str:
    date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    log_file = AUDIT_LOG_DIR / f"k8s-skill-audit-{date_str}.log"
    if log_file.exists():
        return log_file.read_text(encoding="utf-8").strip()
    return "Nenhum log de auditoria encontrado para hoje."


# ─── Renderiza o template ─────────────────────────────────────────────────────

def render(data: dict) -> str:
    template = TEMPLATE_FILE.read_text(encoding="utf-8")

    ns        = data.get("namespace", "unknown")
    cluster   = data.get("cluster", "—")
    ctx       = data.get("kube_context", "—")
    duration  = data.get("duration", "—")
    now_utc   = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    env       = data.get("env_validator", {})
    pod_d     = data.get("pod_inspector",    {}).get("detailed", {})
    log_d     = data.get("log_collector",    {}).get("detailed", {})
    res_d     = data.get("resource_auditor", {}).get("detailed", {})
    net_d     = data.get("network_prober",   {}).get("detailed", {})
    pod_s     = data.get("pod_inspector",    {}).get("summary",  {})
    diag      = data.get("diagnostics", {})
    triage    = data.get("triage", {})
    solution  = data.get("solution", {})

    severity = triage.get("severity", "—")

    # Resumo executivo gerado automaticamente
    executive_summary = (
        f"{severity} detectado no namespace `{ns}`. "
        f"Padrão identificado: **{diag.get('pattern', '—')}** "
        f"com confiança **{diag.get('confidence', '—')}** ({diag.get('confidence_pct', 0)}%). "
        f"{solution.get('impact', '')}"
    )

    replacements = {
        "{{ severity }}":           severity,
        "{{ namespace }}":          ns,
        "{{ cluster }}":            cluster,
        "{{ datetime_utc }}":       now_utc,
        "{{ duration }}":           duration,
        "{{ kube_context }}":       ctx,
        "{{ executive_summary }}":  executive_summary,
        "{{ affected_pods }}":      str(pod_s.get("pods_failing", "—")),
        "{{ total_pods }}":         str(pod_s.get("pods_total", "—")),
        "{{ impact }}":             solution.get("impact", "—"),
        "{{ k8s_version }}":        env.get("k8s_version", "—"),
        "{{ nodes_ready }}":        str(env.get("nodes_ready", "—")),
        "{{ nodes_total }}":        str(env.get("nodes_total", "—")),
        "{{ timeline_rows }}":      fmt_timeline(diag.get("timeline", [])),
        "{{ pod_inspector_output }}":    fmt_detailed_pods(pod_d),
        "{{ log_collector_output }}":    fmt_detailed_logs(log_d),
        "{{ resource_auditor_output }}": fmt_detailed_resources(res_d),
        "{{ network_prober_output }}":   fmt_detailed_network(net_d),
        "{{ environment }}":        triage.get("environment", "—"),
        "{{ impact_level }}":       triage.get("impact_level", "—"),
        "{{ pods_failing_pct }}":   str(triage.get("pods_failing_pct", "—")),
        "{{ blast_radius_level }}": triage.get("blast_radius_level", "—"),
        "{{ severity_rationale }}": triage.get("severity_rationale", "—"),
        "{{ triage_rules_applied }}": fmt_triage_rules(triage.get("triage_rules_applied", [])),
        "{{ pattern }}":            diag.get("pattern", "—"),
        "{{ confidence_level }}":   diag.get("confidence", "—"),
        "{{ confidence_pct }}":     str(diag.get("confidence_pct", "—")),
        "{{ root_cause_description }}": diag.get("root_cause", "—"),
        "{{ evidence_list }}":      fmt_list(diag.get("evidence", [])),
        "{{ blast_radius }}":       fmt_list(diag.get("blast_radius", [])),
        "{{ immediate_actions }}":  fmt_immediate_actions(solution.get("immediate_actions", [])),
        "{{ preventive_actions }}": fmt_preventive_actions(solution.get("preventive_actions", [])),
        "{{ command_errors_section }}": fmt_command_errors(data),
        "{{ audit_log }}":          load_audit_log(),
    }

    for placeholder, value in replacements.items():
        template = template.replace(placeholder, str(value))

    return template


# ─── Salva o relatório ────────────────────────────────────────────────────────

def save(content: str, namespace: str) -> Path:
    MARKDOWN_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    filename = MARKDOWN_DIR / f"{date_str}-{namespace}.md"
    filename.write_text(content, encoding="utf-8")
    return filename


# ─── Entry point ─────────────────────────────────────────────────────────────

def main() -> None:
    if len(sys.argv) < 2:
        print("Uso: python3 tools/render-report.py '<JSON>'", file=sys.stderr)
        print("     python3 tools/render-report.py -  (lê stdin)", file=sys.stderr)
        sys.exit(1)

    arg = sys.argv[1]
    if arg == "-":
        raw = sys.stdin.read()
    else:
        # Se o argumento for um path de arquivo existente, lê o arquivo.
        # Isso evita problemas com caracteres de controle em logs quando o
        # JSON é passado inline na linha de comando.
        p = Path(arg)
        raw = p.read_text(encoding="utf-8") if p.exists() else arg

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"render-report: JSON inválido — {e}", file=sys.stderr)
        print("Dica: se o JSON contém logs com newlines, salve-o em um arquivo e passe o path:", file=sys.stderr)
        print("  python3 tools/render-report.py /tmp/report.json", file=sys.stderr)
        sys.exit(1)

    content   = render(data)
    namespace = data.get("namespace", "unknown")
    output    = save(content, namespace)

    print(f"Relatório salvo em: reports/markdown/{output.name}")
    print(str(output))


if __name__ == "__main__":
    main()
