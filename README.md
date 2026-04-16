# K8s Troubleshoot Skill

Automação de troubleshooting para clusters **EKS (AWS)** usando Claude Code com arquitetura de subagentes. Investiga problemas de forma autônoma, coleta dados em paralelo, classifica severidade com critérios determinísticos, gera relatório Markdown e notifica o Discord.

---

## Início rápido

```bash
# 1. Clone e entre no projeto
cd "/Users/alexandreasr/Documents/Claude Skills/k8s-troubleshoot-skill"

# 2. Configure as credenciais
cp .env.example .env
# edite .env e adicione DISCORD_WEBHOOK_URL

# 3. Declare os clusters em config/clusters.conf
# (veja a seção Configuração abaixo)

# 4. Rode
claude "Faça troubleshoot do namespace <seu-namespace>"
```

---

## Configuração

### Credenciais (`.env`)
```bash
DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..."
```
O `discord-notify.py` busca a URL em cascata: **variável de ambiente → `.env` → `~/.zshrc` → `~/.zprofile`**.

> ⚠️ **Conflito de URL (403/404 mesmo com `.env` correto):** a variável de ambiente da shell tem prioridade e pode estar com uma URL antiga. Verifique com:
> ```bash
> echo $DISCORD_WEBHOOK_URL   # se diferente do .env, é o problema
> ```
> Solução rápida: `env -u DISCORD_WEBHOOK_URL python3 tools/discord-notify.py ...`
> Solução permanente: atualize `export DISCORD_WEBHOOK_URL=` no `~/.zshrc` com a URL nova e execute `source ~/.zshrc`.

### Clusters (`config/clusters.conf`)
```bash
CLUSTER_GROUPS=(
  "Nome amigável|/caminho/absoluto/para/pasta/kubeconfig"
  "EKS Produtos Verdes (desenv/prod)|/Users/you/kubeconfig/cpq"
  "EKS GOVC (des/prod)|/Users/you/kubeconfig/govc"
)
```
Cada pasta pode conter múltiplos arquivos kubeconfig. O menu de seleção agrupa por cluster. Para adicionar um novo cluster, basta inserir uma linha — nenhum outro arquivo precisa ser alterado.

> `config/clusters.conf` está no `.gitignore`. Cada desenvolvedor mantém o seu localmente.

---

## Arquitetura

### Fluxo de execução

```
Usuário → claude "Faça troubleshoot do namespace X"
│
├─ ETAPA 0    kubectl-wrapper.sh --select-context   (menu interativo)
│
├─ ETAPA 0.5  read-history.py <namespace>           (script local, zero tokens)
│             └─ lê memory/history.md e runbooks.md
│             └─ retorna histórico filtrado + padrões recorrentes
│
├─ ETAPA 1    env-validator          (agente Claude)
│             └─ valida cluster, nodes, namespace
│
├─ ETAPA 2a   pod-inspector          (solo — output alimenta ETAPA 2b)
│             └─ captura pods + limits via describe (uma única chamada por pod)
│
├─ ETAPA 2b   coleta paralela        (3 agentes simultâneos)
│             ├─ log-collector       → recebe pods_failing do pod-inspector
│             ├─ resource-auditor    → recebe pods_with_limits do pod-inspector
│             └─ network-prober      → independente
│
├─ ETAPA 3    diagnostics-engine     (agente Claude)
│             └─ recebe APENAS os summaries (~300 tokens vs ~8K antes)
│             └─ usa history_context para elevar confiança em padrões recorrentes
│
├─ ETAPA 4    context-classifier     (agente Claude) → severidade P1/P2/P3
│             solution-advisor       (agente Claude) → recomendações
│
├─ ETAPA 5    render-report.py       (script local, zero tokens)
│             └─ preenche template com os detaileds + outputs dos agentes
│             └─ salva em reports/markdown/YYYY-MM-DD-<namespace>.md
│             discord-notify.py      (script local)
│             └─ envia embed e salva payload em reports/discord/
│
└─ ETAPA 6    update-runbook.py      (script local, zero tokens)
              └─ persiste incidente em memory/history.md
              └─ cria runbook novo se padrão for inédito
```

---

## Agentes (`agents/`)

Todos os arquivos `.md` são mantidos no repositório. Legados servem como documentação do contrato de saída — úteis para entender a evolução do projeto.

| Arquivo | Status | Função |
|---------|--------|--------|
| `env-validator.md` | ✅ Ativo | Valida conectividade com o cluster, nodes e namespace |
| `pod-inspector.md` | ✅ Ativo | Inspeciona pods com falha, captura eventos e exit codes. Retorna `summary` + `detailed`. Único dono dos eventos do namespace |
| `log-collector.md` | ✅ Ativo | Coleta logs e stack traces dos pods com problema. Retorna `summary` + `detailed` |
| `resource-auditor.md` | ✅ Ativo | Audita CPU/mem/PVC/HPA/nodes. Retorna `summary` + `detailed` |
| `network-prober.md` | ✅ Ativo | Testa DNS, services, endpoints e ingress. Retorna `summary` + `detailed` |
| `diagnostics-engine.md` | ✅ Ativo | Correlaciona summaries + histórico → identifica causa raiz |
| `context-classifier.md` | ✅ Ativo | Triagem determinística P1/P2/P3 por regras explícitas |
| `solution-advisor.md` | ✅ Ativo | Gera recomendações e comandos prontos baseados no triage |
| `history-reader.md` | 📁 Legado | Substituído por `tools/read-history.py` (zero tokens). Mantido como documentação do contrato de saída |

---

## Scripts (`tools/`)

| Arquivo | Linguagem | Status | Função |
|---------|-----------|--------|--------|
| `kubectl-wrapper.sh` | Bash | ✅ Ativo | Wrapper seguro com guardrails, auditoria, flag `--json` e menu de seleção via `--list-contexts` / `--use-context` |
| `read-history.py` | Python | ✅ Ativo | Substitui `history-reader.md` — filtra histórico por namespace, estima duração, retorna `relevant_runbook_ids` |
| `render-report.py` | Python | ✅ Ativo | Preenche o template de relatório e salva em `reports/markdown/` — zero tokens |
| `discord-notify.py` | Python | ✅ Ativo | Constrói payload Discord e envia via `curl` (SSL + proxy nativos). Salva em `reports/discord/` |
| `update-runbook.py` | Python | ✅ Ativo | Persiste incidente em `memory/history.md` (com `duration_minutes`) e cria runbooks novos |

---

## Configuração (`config/`)

| Arquivo | Status | Função |
|---------|--------|--------|
| `clusters.conf` | ✅ Ativo | Declara grupos de clusters EKS e paths de kubeconfig. Gitignored — cada desenvolvedor mantém o seu |
| `settings.yaml` | 📋 Referência | Documenta parâmetros do projeto. **Não é lido por nenhum script em runtime** — serve como spec de configuração |

---

## Triagem de severidade

A classificação é **determinística** — baseada em regras explícitas, nunca em julgamento do modelo.

| Severidade | Critérios |
|------------|-----------|
| **P1** 🔴 | PRODUÇÃO + impacto total \| OOMKilled/CrashLoop acima do threshold \| CoreDNS degradado \| blast radius alto |
| **P2** 🟡 | PRODUÇÃO + impacto parcial \| NÃO-PRODUÇÃO + impacto total \| node pressure \| PVC unbound |
| **P3** 🔵 | NÃO-PRODUÇÃO + impacto baixo \| misconfiguration isolada \| probe failures sem indisponibilidade |

Detecção de ambiente pelo nome do namespace:
- `*prod*`, `*prd*` → **PRODUÇÃO**
- `*des*`, `*dev*`, `*hml*`, `*staging*`, `*stg*`, `*qa*` → **NÃO-PRODUÇÃO**
- Ambíguo → assume **PRODUÇÃO** (conservador)

---

## Memória e aprendizado

A cada investigação concluída o `update-runbook.py`:
1. Registra o incidente em `memory/history.md`
2. Se o padrão for inédito, cria automaticamente um `RB-XXX` em `memory/runbooks.md`

Na próxima investigação do mesmo namespace, o `read-history.py`:
- Filtra os incidentes anteriores por namespace
- Detecta padrões recorrentes (`Counter`)
- Injeta o contexto no `diagnostics-engine`, que eleva a confiança em +15% quando o padrão se repete

---

## Estrutura de arquivos

```
k8s-troubleshoot-skill/
├── CLAUDE.md                    # Orquestrador — instruções para o Claude Code
├── README.md                    # Este arquivo
├── PROJECT.md                   # Visão técnica detalhada e histórico de decisões
├── .env                         # Credenciais locais (não versionar)
├── .env.example                 # Modelo de variáveis
├── config/
│   ├── clusters.conf            # Clusters EKS declarados (não versionar)
│   └── settings.yaml            # Configurações gerais
├── agents/
│   ├── env-validator.md         # ✅ ativo — ETAPA 1
│   ├── pod-inspector.md         # ✅ ativo — ETAPA 2a (solo, dono dos eventos)
│   ├── log-collector.md         # ✅ ativo — ETAPA 2b
│   ├── resource-auditor.md      # ✅ ativo — ETAPA 2b
│   ├── network-prober.md        # ✅ ativo — ETAPA 2b
│   ├── diagnostics-engine.md    # ✅ ativo — ETAPA 3 (recebe apenas summaries)
│   ├── context-classifier.md    # ✅ ativo — ETAPA 4 (triagem P1/P2/P3)
│   ├── solution-advisor.md      # ✅ ativo — ETAPA 4
│   └── history-reader.md        # 📁 legado — substituído por tools/read-history.py
├── tools/
│   ├── kubectl-wrapper.sh       # ✅ ativo — guardrails, --json, --list-contexts/--use-context
│   ├── read-history.py          # ✅ ativo — ETAPA 0.5 (zero tokens)
│   ├── render-report.py         # ✅ ativo — ETAPA 5 (zero tokens)
│   ├── discord-notify.py        # ✅ ativo — ETAPA 5 (curl como transporte)
│   └── update-runbook.py        # ✅ ativo — ETAPA 6 (zero tokens)
├── config/
│   ├── clusters.conf            # ✅ ativo — grupos de clusters (gitignored, local)
│   └── settings.yaml            # 📋 referência — não lido em runtime
├── reports/
│   ├── template.md              # ✅ ativo — template das 9 seções
│   ├── markdown/                # Relatórios gerados (YYYY-MM-DD-<namespace>.md)
│   └── discord/                 # Embeds enviados (-sent.json) e falhados (-failed.json)
└── memory/
    ├── runbooks.md              # ✅ ativo — catálogo RB-001…N (atualizado automaticamente)
    └── history.md               # ✅ ativo — histórico de incidentes por namespace
```

---

## Segurança

Comandos bloqueados pelo `kubectl-wrapper.sh` (modo somente-leitura):

```
delete  apply  edit  patch  replace  create
scale   rollout undo  rollout restart
drain   cordon  taint  exec
```

Todo comando executado é registrado em `/tmp/k8s-skill-audit-YYYYMMDD.log` e incluído na seção 8 do relatório.

---

## Otimizações implementadas

| # | Otimização | Tokens economizados |
|---|------------|-------------------|
| OT-01 | `history-reader` substituído por script Python local | ~1–2K/execução |
| OT-02 | Agentes de coleta retornam `summary` + `detailed`; `diagnostics-engine` recebe apenas summaries | ~5–10K/execução |
| OT-03 | `render-report.py` preenche o template sem LLM | ~2–3K/execução |
| OT-04 | ETAPA 2 dividida em 2a+2b: pod-inspector solo alimenta os demais com dados reais. Elimina `get pods -o json` duplicado no resource-auditor e `pods_failing: []` vazio no log-collector | ~2–3K/execução |
| OT-05 | Coleta de ConfigMaps/Secrets removida do resource-auditor (dados não usados no diagnóstico) | ~0.5K/execução |
| OT-06 | `get events` deduplicado: pod-inspector é único dono; network-prober filtra `namespace_events` recebido. CoreDNS via label selector (sem grep em shell) | ~1K/execução |
| OT-07 | `kubectl-wrapper.sh --json <cmd>`: saída estruturada `{status, exit_code, command, output}` — detecção de falha sem parsear stderr | — |
| OT-11 | Todos os agentes usam flag `--json`; erros populam `command_errors[]` no output; `render-report.py` consolida e exibe na seção 8 do relatório | — |
| OT-10 | `read-history.py`: cap de `MAX_INCIDENTS=10` mais recentes + `relevant_runbook_ids` filtra runbooks pelo padrão do namespace. `diagnostics-engine` usa IDs pré-filtrados como hint rápido | ~1–3K/execução |
| OT-08 | Duration estimate: `read-history.py` retorna `estimated_duration` com média ponderada do histórico (recentes pesam mais) ou fallback por tabela de padrões. `update-runbook.py` persiste `duration_minutes` real. `CLAUDE.md` exibe estimativa na ETAPA 0.5 e alimenta o loop com dado real | — |

**Pendentes (backlog):**
- ~~OT-04: Consolidar kubectl duplicado~~ → **implementado** (ETAPA 2a+2b)
- ~~OT-05: Remover ConfigMaps/Secrets do resource-auditor~~ → **implementado**
- ~~OT-06: Deduplicar events entre pod-inspector e network-prober~~ → **implementado**
- ~~OT-07: kubectl-wrapper retornar JSON estruturado~~ → **implementado** (flag `--json`)
- ~~OT-11: Validação estruturada de saída dos comandos kubectl~~ → **implementado** (`--json` + `command_errors[]`)
- ~~OT-10: Pré-filtrar histórico por namespace antes de enviar ao diagnostics-engine~~ → **implementado** (cap MAX_INCIDENTS + `relevant_runbook_ids`)
- ~~OT-08: Duration estimate baseado em histórico real~~ → **implementado** (média ponderada + fallback por padrão + duração real persistida)
- OT-09: Remover scripts bash legados (aguardando confirmação)

---

## Requisitos

- **Claude Code** (claude CLI)
- **Python 3.10+** — apenas stdlib, sem dependências externas
- **kubectl** configurado e acessível no PATH
- **AWS CLI** com perfil SSO configurado para os clusters EKS
- **curl** — usado pelo `kubectl-wrapper.sh` e pelo `discord-notify.py` como transporte HTTP

> O `discord-notify.py` usa `curl` como transporte único para envio ao Discord. Isso resolve SSL e proxy automaticamente em macOS (Keychain nativo) e Linux (`/etc/ssl/certs` + variáveis `http_proxy`) sem nenhuma dependência Python extra.

---

### ⚠️ macOS + certificados corporativos (Zscaler, Cisco Umbrella, proxies SSL)

Se sua empresa usa inspeção SSL (proxy transparente) e o `curl` falhar com erro de certificado:
```
curl: (60) SSL certificate problem: unable to get local issuer certificate
```

O certificado raiz corporativo precisa estar instalado no **Keychain do macOS**. Contate o time de infra/segurança para obtê-lo e instale via:
```bash
sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain <cert-raiz>.pem
```
Após instalado, o `curl` — e qualquer outro cliente que use o Keychain — passa a reconhecê-lo automaticamente.

Após instalado no Keychain, o `truststore` o detecta automaticamente sem nenhuma mudança no código.
