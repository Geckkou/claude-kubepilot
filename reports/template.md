# K8s Incident Report
**Severidade:** {{ severity }} | **Namespace:** {{ namespace }} | **Cluster:** {{ cluster }}
**Data:** {{ datetime_utc }} | **Duração:** {{ duration }} | **Contexto:** {{ kube_context }}

---

## 1. Resumo executivo

{{ executive_summary }}

**Pods afetados:** {{ affected_pods }} / {{ total_pods }}
**Impacto:** {{ impact }}

---

## 2. Ambiente validado

| Item | Valor |
|------|-------|
| Versão Kubernetes | {{ k8s_version }} |
| Nodes disponíveis | {{ nodes_ready }} / {{ nodes_total }} |
| Kubeconfig context | {{ kube_context }} |
| Provider | EKS — Node Groups EC2 |

---

## 3. Timeline de eventos

| Hora (UTC) | Evento |
|------------|--------|
{{ timeline_rows }}

---

## 4. Diagnóstico detalhado

### 4.1 Pods
{{ pod_inspector_output }}

### 4.2 Logs
{{ log_collector_output }}

### 4.3 Recursos
{{ resource_auditor_output }}

### 4.4 Rede
{{ network_prober_output }}

---

## 5. Triagem de severidade

| Critério | Valor |
|----------|-------|
| Severidade | **{{ severity }}** |
| Ambiente | {{ environment }} |
| Nível de impacto | {{ impact_level }} ({{ pods_failing_pct }}% dos pods) |
| Blast radius | {{ blast_radius_level }} |

**Justificativa:**
{{ severity_rationale }}

**Regras aplicadas:**
{{ triage_rules_applied }}

---

## 6. Causa raiz identificada

**Padrão:** {{ pattern }}
**Confiança:** {{ confidence_level }} ({{ confidence_pct }}%)

{{ root_cause_description }}

**Evidências:**
{{ evidence_list }}

**Blast radius (o que mais pode ser afetado):**
{{ blast_radius }}

---

## 7. Ações recomendadas

### Imediatas
{{ immediate_actions }}

### Preventivas
{{ preventive_actions }}

---

## 8. Erros de coleta (comandos kubectl com falha)

{{ command_errors_section }}

---

## 9. Log de auditoria — comandos executados

```
{{ audit_log }}
```

---

*Gerado por K8s Troubleshoot Skill · {{ datetime_utc }}*
