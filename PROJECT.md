# K8s Troubleshoot Skill — Documento de Contexto

## Visão geral

Automação de troubleshooting para clusters EKS utilizando Claude Code com
arquitetura de subagentes. O skill investiga problemas de forma autônoma, coleta
dados do cluster em paralelo, correlaciona evidências, identifica a causa raiz,
classifica a severidade com critérios determinísticos e gera relatório Markdown
+ notificação no Discord. Cada investigação alimenta uma memória persistente
que acelera diagnósticos futuros.

---

## Ambiente

| Item | Valor |
|------|-------|
| Execução | Claude Code — local (macOS) |
| Cluster | EKS (AWS) — Node Groups EC2, sem Fargate |
| kubectl | kubeconfig local, seleção interativa por execução |
| Auto-remediation | Desativada — somente recomendações |
| Relatórios | `reports/markdown/` — Markdown por investigação |
| Discord | `reports/discord/` — embeds enviados e falhados |

---

## Configuração inicial

### 1. Credenciais Discord
Crie o arquivo `.env` na raiz do projeto:
```bash
DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..."
```
O skill busca a URL em cascata: variável de ambiente → `.env` → `~/.zshrc` → `~/.zprofile`.

### 2. Clusters disponíveis
Edite `config/clusters.conf` para declarar os clusters EKS:
```bash
CLUSTER_GROUPS=(
  "Nome amigável do cluster|/caminho/para/pasta/kubeconfig"
  "EKS Produção|/Users/you/.kube/prod"
)
```
Cada pasta pode conter múltiplos arquivos kubeconfig. O menu de seleção agrupa por cluster.

> `ANTHROPIC_API_KEY` não é necessária — o Claude Code gerencia internamente.

---

## Estrutura de arquivos

```
k8s-troubleshoot-skill/
├── CLAUDE.md                        # Orquestrador — lido pelo Claude Code
├── .env                             # Webhook Discord (não versionar)
├── .env.example                     # Modelo de variáveis
├── config/
│   ├── clusters.conf                # Clusters EKS declarados (editar aqui)
│   └── settings.yaml                # Configurações gerais do skill
├── agents/
│   ├── env-validator.md             # Valida conectividade com o cluster
│   ├── history-reader.md            # Consulta memória antes de investigar
│   ├── pod-inspector.md             # Inspeciona pods e eventos
│   ├── log-collector.md             # Coleta logs e stack traces
│   ├── resource-auditor.md          # Audita recursos CPU/mem/PVC
│   ├── network-prober.md            # Testa DNS, services e rede
│   ├── diagnostics-engine.md        # Correlaciona dados + usa histórico
│   ├── context-classifier.md        # Triagem P1/P2/P3 com regras explícitas
│   └── solution-advisor.md          # Recomendações com comandos prontos
├── tools/
│   ├── kubectl-wrapper.sh           # Wrapper seguro com auditoria e guardrails
│   ├── save-report.sh               # Salva relatório em reports/markdown/
│   ├── discord-notify.sh            # Envia embed e salva em reports/discord/
│   └── update-runbook.sh            # Persiste incidente na memória
├── reports/
│   ├── template.md                  # Template das 8 seções
│   ├── markdown/                    # Relatórios gerados por investigação
│   └── discord/                     # Payloads Discord (sent + failed)
└── memory/
    ├── runbooks.md                  # Catálogo de padrões (RB-001…N)
    └── history.md                   # Histórico de incidentes por namespace
```

---

## Fluxo de execução

```
Usuário invoca o skill
        │
        ▼
[ETAPA 0]   Seleção interativa de kubeconfig (menu por cluster)
        │
        ├──────────────────────────────────┐
        ▼                                  ▼
[ETAPA 0.5] history-reader            [ETAPA 1] env-validator
            (consulta memória)                   (valida cluster/namespace)
        │                                  │
        └──────────────┬───────────────────┘
                       ▼
[ETAPA 2]   Coleta paralela (4 subagentes simultâneos)
              ├── pod-inspector
              ├── log-collector
              ├── resource-auditor
              └── network-prober
                       │
                       ▼
[ETAPA 3]   diagnostics-engine
            (correlaciona dados + contexto histórico)
                       │
                       ▼
[ETAPA 4]   context-classifier → severidade P1/P2/P3 (determinística)
                       │
                       ▼
            solution-advisor → recomendações + comandos prontos
                       │
                       ▼
[ETAPA 5]   Outputs
              ├── save-report.sh   → reports/markdown/YYYY-MM-DD-<ns>.md
              └── discord-notify.sh → reports/discord/YYYY-MM-DD-<ns>-sent.json
                       │
                       ▼
[ETAPA 6]   update-runbook.sh
              ├── Registra incidente em memory/history.md
              └── Adiciona runbook em memory/runbooks.md (se padrão inédito)
```

---

## Triagem de severidade (context-classifier)

A classificação P1/P2/P3 é **determinística e auditável** — baseada em regras explícitas, não em julgamento do modelo.

| Severidade | Critério principal |
|---|---|
| **P1** | PRODUÇÃO + impacto total, OOMKilled/CrashLoop > threshold, CoreDNS degradado, blast radius alto |
| **P2** | PRODUÇÃO + impacto parcial, NÃO-PRODUÇÃO + impacto total, node pressure, PVC unbound |
| **P3** | NÃO-PRODUÇÃO + impacto parcial/baixo, misconfiguration isolada, probe failures |

O namespace define o ambiente: `*prod*`/`*prd*` → PRODUÇÃO; `*des*`/`*dev*`/`*hml*`/`*staging*` → NÃO-PRODUÇÃO. Ambíguo → assume PRODUÇÃO (conservador).

---

## Memória e aprendizado

A cada investigação concluída:
- O incidente é registrado em `memory/history.md` com namespace, padrão, causa raiz e resolução
- Se o padrão for inédito, um novo runbook `RB-XXX` é criado automaticamente em `memory/runbooks.md`
- Na próxima investigação do mesmo namespace, o `history-reader` injeta o contexto histórico no `diagnostics-engine`, que eleva a confiança em +15% quando o padrão se repete

---

## Segurança

- Comandos bloqueados pelo `kubectl-wrapper.sh`: `delete`, `apply`, `edit`, `patch`, `replace`, `create`, `scale`, `rollout undo`, `rollout restart`, `drain`, `cordon`, `taint`, `exec`
- Todo comando executado é registrado no log de auditoria (seção 8 do relatório)
- Sem Fargate — checagens focadas em Node Groups EC2
- Modo somente-recomendação ativo em todos os agentes

---

## Como usar

```bash
cd "/Users/alexandreasr/Documents/Claude Skills/k8s-troubleshoot-skill"

claude "Faça troubleshoot do namespace payment-service"
claude "Investigue os pods com problema no namespace prod"
claude "O deployment api-gateway está com CrashLoopBackOff no namespace staging"
```

O skill conduz todas as etapas automaticamente. A única interação necessária é escolher o cluster no menu inicial.

---

## Para adicionar um novo cluster

Edite `config/clusters.conf` e adicione uma linha ao array `CLUSTER_GROUPS`:
```bash
"Nome do Cluster|/caminho/para/kubeconfigs"
```
Nenhum outro arquivo precisa ser alterado.
