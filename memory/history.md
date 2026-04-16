# Histórico de Incidentes

Registro de incidentes investigados pelo K8s Troubleshoot Skill.
Atualizado automaticamente após cada execução com resolução confirmada.

---

## Formato de entrada

```
## YYYY-MM-DD · <namespace> · <padrão>
**Cluster:** <contexto>
**Severidade:** P1 | P2 | P3
**Causa raiz:** <descrição>
**Resolução:** <ação tomada pelo usuário>
**Duração do incidente:** <estimativa>
```

---

<!-- Entradas de incidentes serão adicionadas abaixo -->

## 2026-04-14 ·  · 
**Cluster:** 
**Severidade:** 
**Confiança:** 
**Causa raiz:** 
**Resolução aplicada:** 
**Relatório:** 

## 2026-04-10 · app-hes-dev · CreateContainerError
**Cluster:** eks-dev
**Severidade:** P2
**Confiança:** Alto
**Causa raiz:** UTF-8 inválido no secret hes-pre-secret campo FB_PRIVATE_KEY
**Resolução aplicada:** kubectl delete secret hes-pre-secret -n app-hes-dev && recriar com valor correto
**Relatório:** reports/markdown/2026-04-10-app-hes-dev.md

## 2026-04-12 · app-hes-dev · CreateContainerError
**Cluster:** eks-dev
**Severidade:** P2
**Confiança:** Alto
**Causa raiz:** Secret recriado com encoding incorreto novamente
**Resolução aplicada:** Corrigido encoding no pipeline de CI antes de aplicar o secret
**Relatório:** reports/markdown/2026-04-12-app-hes-dev.md

## 2026-04-15 · app-gestora-dev · Misconfiguration
**Cluster:** eks-produtos-verdes-desenv-root
**Severidade:** P3
**Confiança:** Alto
**Causa raiz:** Chave GESTORA_CHAVE_CLIENTE ausente no Secret tradutor-gestora-secret
**Resolução aplicada:** kubectl patch secret tradutor-gestora-secret -n app-gestora-dev --type=json para adicionar a chave ausente, seguido de kubectl rollout restart
**Duração:** 11 min
**Relatório:** reports/markdown/2026-04-15-app-gestora-dev.md
