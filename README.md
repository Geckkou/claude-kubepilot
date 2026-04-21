# claude-ekspilot

Agente autônomo de troubleshooting para clusters **EKS (AWS)** construído com Claude Code. Investiga problemas de forma autônoma via subagentes especializados, coleta dados em paralelo, classifica severidade com critérios determinísticos, gera relatório Markdown e notifica o Discord. Cada investigação alimenta uma memória persistente que acelera diagnósticos futuros.

---

## Início rápido

### Instalação como skill global (recomendado)

Clone uma vez e copie para o diretório de skills do Claude Code.
O comando `/ekspilot` fica disponível em **qualquer diretório** a partir daí.

```bash
# 1. Clone o repositório
git clone https://github.com/Geckkou/claude-ekspilot.git

# 2. Instale como skill global
cp -r claude-ekspilot ~/.claude/skills/ekspilot

# 3. Configure as credenciais
cp ~/.claude/skills/ekspilot/.env.example ~/.claude/skills/ekspilot/.env
# edite .env e adicione DISCORD_WEBHOOK_URL

# 4. Declare seus clusters
# edite ~/.claude/skills/ekspilot/config/clusters.conf
# (veja a seção Configuração abaixo)

# 5. Use de qualquer diretório
/ekspilot <seu-namespace>
```

### Modo projeto (sem instalação global)

```bash
git clone https://github.com/Geckkou/claude-ekspilot.git
cd claude-ekspilot
cp .env.example .env        # configure o webhook
# edite config/clusters.conf
claude "Faça troubleshoot do namespace <seu-namespace>"
```

> `ANTHROPIC_API_KEY` não é necessária — o Claude Code gerencia internamente.

---

## Ambiente

| Item | Valor |
|------|-------|
| Execução | Claude Code — local (macOS / Linux) |
| Cluster | EKS (AWS) — Node Groups EC2, sem Fargate |
| kubectl | kubeconfig local, seleção interativa por execução |
| Auto-remediation | Desativada — somente recomendações |
| Relatórios | `reports/markdown/` — Markdown por investigação |
| Discord | `reports/discord/` — embeds enviados e falhados |

---

## Como usar

```bash
claude "Faça troubleshoot do namespace <seu-namespace>"
claude "Investigue os pods com problema no namespace <seu-namespace>"
claude "O deployment <nome-do-deployment> está com CrashLoopBackOff no namespace <seu-namespace>"
```

O skill conduz todas as etapas automaticamente. A única interação necessária é escolher o cluster no menu inicial.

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
  "EKS Cluster A (desenv/prod)|/home/user/.kube/cluster-a"
  "EKS Cluster B (des/prod)|/home/user/.kube/cluster-b"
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
├─ ETAPA 0    kubectl-wrapper.sh --list-contexts   (lista contextos em JSON)
│             └─ Usuário escolhe o número no chat
│             kubectl-wrapper.sh --use-context <N>  (aplica e valida)
│
├─ ETAPA 0.5  read-history.py <namespace>           (script local, zero tokens)
│             └─ lê memory/history.md e runbooks.md
│             └─ retorna histórico filtrado + padrões recorrentes + estimativa de duração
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
│             └─ envia embed via curl e salva payload em reports/discord/
│
└─ ETAPA 6    update-runbook.py      (script local, zero tokens)
              └─ persiste incidente em memory/history.md (com duration_minutes)
              └─ cria runbook novo se padrão for inédito
```

---

## Agentes (`.claude/agents/`)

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
| `read-history.py` | Python | ✅ Ativo | Filtra histórico por namespace, estima duração por média ponderada, retorna `relevant_runbook_ids` |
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
1. Registra o incidente em `memory/history.md` (com namespace, padrão, causa raiz, resolução e duração real)
2. Se o padrão for inédito, cria automaticamente um `RB-XXX` em `memory/runbooks.md`

Na próxima investigação do mesmo namespace, o `read-history.py`:
- Filtra os incidentes anteriores por namespace (cap de 10 mais recentes)
- Detecta padrões recorrentes (`Counter`)
- Retorna `relevant_runbook_ids` pré-filtrados e estimativa de duração por média ponderada
- Injeta o contexto no `diagnostics-engine`, que eleva a confiança em +15% quando o padrão se repete

> `memory/history.md` e `memory/runbooks.md` estão no `.gitignore` — contêm dados de ambiente (namespaces, clusters, causas raiz) que são específicos de cada instalação. A pasta `memory/` é mantida no repositório via `.gitkeep` para preservar a estrutura após o clone.

---

## Estrutura de arquivos

```
claude-ekspilot/               ← copiado inteiro para ~/.claude/skills/ekspilot/
├── SKILL.md                     # Entrypoint global da skill (/ekspilot <namespace>)
├── CLAUDE.md                    # Orquestrador — modo projeto (claude "..." na pasta)
├── README.md                    # Este arquivo
├── .env                         # Credenciais locais (não versionar)
├── .env.example                 # Modelo de variáveis
├── config/
│   ├── clusters.conf            # Clusters EKS declarados (não versionar)
│   └── settings.yaml            # Configurações gerais
├── .claude/
│   └── agents/                  # Subagentes descobertos automaticamente pelo Claude Code
│       ├── env-validator.md         # ✅ ativo — ETAPA 1
│       ├── pod-inspector.md         # ✅ ativo — ETAPA 2a (solo, dono dos eventos)
│       ├── log-collector.md         # ✅ ativo — ETAPA 2b
│       ├── resource-auditor.md      # ✅ ativo — ETAPA 2b
│       ├── network-prober.md        # ✅ ativo — ETAPA 2b
│       ├── diagnostics-engine.md    # ✅ ativo — ETAPA 3 (recebe apenas summaries)
│       ├── context-classifier.md    # ✅ ativo — ETAPA 4 (triagem P1/P2/P3)
│       ├── solution-advisor.md      # ✅ ativo — ETAPA 4
│       └── history-reader.md        # 📁 legado — substituído por tools/read-history.py
├── tools/
│   ├── kubectl-wrapper.sh       # ✅ ativo — guardrails, --json, --list-contexts/--use-context
│   ├── read-history.py          # ✅ ativo — ETAPA 0.5 (zero tokens)
│   ├── render-report.py         # ✅ ativo — ETAPA 5 (zero tokens)
│   ├── discord-notify.py        # ✅ ativo — ETAPA 5 (curl como transporte)
│   └── update-runbook.py        # ✅ ativo — ETAPA 6 (zero tokens)
├── reports/
│   ├── template.md              # ✅ ativo — template das 9 seções
│   ├── markdown/                # Relatórios gerados (YYYY-MM-DD-<namespace>.md)
│   └── discord/                 # Embeds enviados (-sent.json) e falhados (-failed.json)
└── memory/
    ├── .gitkeep                 # mantém a pasta no repo — conteúdo é gitignored
    ├── runbooks.md              # 🔒 gitignored — catálogo RB-001…N (local, gerado automaticamente)
    └── history.md               # 🔒 gitignored — histórico de incidentes por namespace (local)
```

---

## Segurança

Comandos bloqueados pelo `kubectl-wrapper.sh` (modo somente-leitura):

```
delete  apply  edit  patch  replace  create
scale   rollout undo  rollout restart
drain   cordon  taint  exec
```

Todo comando executado é registrado em `/tmp/k8s-skill-audit-YYYYMMDD.log` e incluído na seção 9 do relatório.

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
| OT-08 | Duration estimate: `read-history.py` retorna `estimated_duration` com média ponderada do histórico (recentes pesam mais) ou fallback por tabela de padrões. `update-runbook.py` persiste `duration_minutes` real | — |
| OT-09 | Remoção dos scripts bash legados (`discord-notify.sh`, `update-runbook.sh`, `save-report.sh`) | — |
| OT-10 | `read-history.py`: cap de `MAX_INCIDENTS=10` mais recentes + `relevant_runbook_ids` filtra runbooks pelo padrão do namespace. `diagnostics-engine` usa IDs pré-filtrados como hint rápido | ~1–3K/execução |
| OT-11 | Todos os agentes usam flag `--json`; erros populam `command_errors[]` no output; `render-report.py` consolida e exibe na seção 8 do relatório | — |

---

## Desenvolvimento

Para contribuir ou modificar a skill, use um **symlink** em vez de `cp -r`. Assim qualquer edição no repositório é refletida imediatamente no comando `/ekspilot` — sem precisar copiar nada.

```bash
# 1. Clone o repositório em qualquer lugar
git clone https://github.com/Geckkou/claude-ekspilot.git ~/projetos/claude-ekspilot

# 2. Crie o symlink para ~/.claude/skills/
ln -s ~/projetos/claude-ekspilot ~/.claude/skills/ekspilot

# 3. Configure localmente
cp ~/projetos/claude-ekspilot/.env.example ~/projetos/claude-ekspilot/.env
# edite .env e config/clusters.conf
```

**Fluxo:**
```
edita em ~/projetos/claude-ekspilot/   ← git, branches, commits normais
              ↓ symlink (automático)
~/.claude/skills/ekspilot/             ← skill ativa no Claude Code
              ↓ testa com
/ekspilot <namespace>                  ← valida imediatamente
              ↓
git commit + push                      ← versiona quando validado
```

> **Branches:** use `develop` para trabalho em andamento e `staging` para versão estável.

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
