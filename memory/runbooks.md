# Runbook Library — EKS Node Groups EC2

Catálogo dos problemas mais comuns. Atualizado automaticamente pelo feedback loop.

---

## RB-001 · OOMKilled

**Descrição:** Pod encerrado pelo kernel por exceder o memory limit configurado.

**Evidências:**
- `exit code 137` no describe do pod
- Status `OOMKilled` nos events
- Restarts crescentes

**Diagnóstico:**
```bash
kubectl describe pod <nome> -n <namespace> | grep -A5 "Last State"
kubectl top pods -n <namespace>
```

**Recomendação:**
1. Aumentar o `memory limit` no deployment
2. Investigar vazamento de memória na aplicação
3. Considerar HPA para distribuir carga

---

## RB-002 · CrashLoopBackOff

**Descrição:** Pod reiniciando repetidamente — a aplicação inicia e encerra com erro.

**Evidências:**
- Status `CrashLoopBackOff`
- Restarts > 3 em curto período
- Stack trace nos logs

**Diagnóstico:**
```bash
kubectl logs <pod> -n <namespace> --previous
kubectl describe pod <pod> -n <namespace>
```

**Recomendação:**
1. Analisar logs do container anterior (`--previous`)
2. Verificar variáveis de ambiente e secrets montados
3. Checar se a imagem está correta e funcional

---

## RB-003 · ImagePullBackOff

**Descrição:** Kubernetes não consegue fazer pull da imagem do container.

**Evidências:**
- Status `ImagePullBackOff` ou `ErrImagePull`
- Events com `Failed to pull image`

**Diagnóstico:**
```bash
kubectl describe pod <pod> -n <namespace> | grep -A10 Events
kubectl get secrets -n <namespace> | grep registry
```

**Recomendação:**
1. Verificar se a tag da imagem existe no registry
2. Checar validade do `imagePullSecret` (ECR token expira a cada 12h)
3. Renovar credencial: `kubectl create secret docker-registry ecr-credentials ...`

---

## RB-004 · Pending — sem node disponível

**Descrição:** Pod aguardando alocação em node — nenhum node satisfaz os requisitos.

**Evidências:**
- Status `Pending` por mais de 2 minutos
- Events com `0/N nodes are available`

**Diagnóstico:**
```bash
kubectl describe pod <pod> -n <namespace> | grep -A20 Events
kubectl describe nodes | grep -A5 "Allocated resources"
```

**Recomendação:**
1. Verificar resource requests vs capacidade dos nodes
2. Checar se o Node Group tem Auto Scaling configurado
3. Verificar taints/tolerations nos nodes

---

## RB-005 · Pods Evicted

**Descrição:** Pods removidos pelo kubelet por pressão de recursos no node.

**Evidências:**
- Status `Evicted`
- Events com `Evicted` e razão (DiskPressure, MemoryPressure)

**Diagnóstico:**
```bash
kubectl get pods -n <namespace> | grep Evicted
kubectl describe nodes | grep -E "MemoryPressure|DiskPressure|DiskUsage"
```

**Recomendação:**
1. Limpar pods evicted: `kubectl delete pods --field-selector=status.phase=Failed -n <namespace>`
2. Investigar node com pressão
3. Revisar limites de disco/memória dos pods

---

## RB-006 · Service sem Endpoints

**Descrição:** Service existe mas não roteia tráfego — nenhum pod bate com o selector.

**Evidências:**
- `kubectl get endpoints` retorna `<none>`
- Erros de connection refused nos logs dos pods clientes

**Diagnóstico:**
```bash
kubectl get endpoints <service> -n <namespace>
kubectl describe service <service> -n <namespace>
kubectl get pods -n <namespace> --show-labels
```

**Recomendação:**
1. Comparar labels do service selector com labels dos pods
2. Corrigir labels no deployment ou no service spec

---

## RB-007 · ConfigMap ou Secret ausente

**Descrição:** Pod não inicia pois referencia um ConfigMap ou Secret que não existe.

**Evidências:**
- Events: `configmap "xyz" not found` ou `secret "xyz" not found`
- Status `CreateContainerConfigError`

**Diagnóstico:**
```bash
kubectl describe pod <pod> -n <namespace> | grep -A5 "Error\|Warning"
kubectl get configmaps,secrets -n <namespace>
```

**Recomendação:**
1. Criar o ConfigMap/Secret ausente
2. Verificar se está no namespace correto

---

## RB-008 · Liveness/Readiness Probe falhando

**Descrição:** Probe configurada incorretamente causa restart ou remoção do tráfego.

**Evidências:**
- Events: `Liveness probe failed` ou `Readiness probe failed`
- Restarts periódicos sem crash real da aplicação

**Diagnóstico:**
```bash
kubectl describe pod <pod> -n <namespace> | grep -A10 "Liveness\|Readiness"
```

**Recomendação:**
1. Ajustar `initialDelaySeconds` e `timeoutSeconds`
2. Verificar se o endpoint do health check está correto

---

## RB-009 · Node NotReady

**Descrição:** Um ou mais nodes do Node Group EC2 estão fora de operação.

**Evidências:**
- `kubectl get nodes` com status `NotReady`
- Pods sendo realocados para outros nodes

**Diagnóstico:**
```bash
kubectl describe node <nome> | grep -A20 "Conditions"
kubectl get events --field-selector reason=NodeNotReady
```

**Recomendação:**
1. Verificar instância EC2 no console AWS
2. Checar se o Node Group Auto Scaling está substituindo o node
3. Se necessário: `kubectl drain <node> --ignore-daemonsets`

---

## RB-010 · CoreDNS degradado

**Descrição:** Pods do CoreDNS com problema causando falhas de DNS em todo o cluster.

**Evidências:**
- Erros de `dial tcp: lookup <service>: no such host` nos logs
- CoreDNS pods em CrashLoopBackOff no kube-system

**Diagnóstico:**
```bash
kubectl get pods -n kube-system | grep coredns
kubectl logs -n kube-system -l k8s-app=kube-dns --tail=50
```

**Recomendação:**
1. Reiniciar os pods CoreDNS: `kubectl rollout restart deployment coredns -n kube-system`
2. Verificar ConfigMap do CoreDNS: `kubectl get configmap coredns -n kube-system -o yaml`

---

## RB-011 · Misconfiguration *(gerado automaticamente)*

**Descrição:** Detectado em namespace `app-gestora-dev` em 2026-04-15.

**Causa raiz identificada:**
Chave GESTORA_CHAVE_CLIENTE ausente no Secret tradutor-gestora-secret

**Diagnóstico sugerido:**
```bash
bash tools/kubectl-wrapper.sh describe pod <pod> -n app-gestora-dev
bash tools/kubectl-wrapper.sh logs <pod> -n app-gestora-dev --previous --tail=100
```

**Resolução aplicada:**
```bash
kubectl patch secret tradutor-gestora-secret -n app-gestora-dev --type=json para adicionar a chave ausente, seguido de kubectl rollout restart
```

**Fonte:** gerado automaticamente pelo diagnostics-engine com base em incidente real.
