# Máquinas de Estado — `app-artigos-cientificos`

> Gerado pelo **Detective** (Reversa) | 🟢 CONFIRMADO

## 1. Ciclo de Vida do Documento (`DocumentoAcademicoState.status_geral`)

```mermaid
stateDiagram-v2
    [*] --> EM_ANDAMENTO
    EM_ANDAMENTO --> RETRYING: Gate 1..5 reprovado (tentativa < max_gate_retries)
    RETRYING --> EM_ANDAMENTO: Reexecução guiada por diretrizes
    EM_ANDAMENTO --> REPROVADO_GATE_1: Gate 1 reprovado após retries
    EM_ANDAMENTO --> REPROVADO_GATE_2: Gate 2 reprovado após retries
    EM_ANDAMENTO --> REPROVADO_GATE_3: Gate 3 reprovado após retries
    EM_ANDAMENTO --> REPROVADO_GATE_4: Gate 4 reprovado após retries
    EM_ANDAMENTO --> REPROVADO_GATE_5: Gate 5 reprovado após retries
    EM_ANDAMENTO --> REPROVADO_GATE_6: Gate 6 reprovado
    EM_ANDAMENTO --> HOMOLOGADO_SUCESSO: Gate 6 aprovado
    EM_ANDAMENTO --> EXIGE_AJUSTES: Fluxo improve com Gate 6 reprovado
```

## 2. Ciclo de Vida de Jobs Web (`JOBS_STORE[job_id]["status"]`)

```mermaid
stateDiagram-v2
    [*] --> QUEUED: POST /api/generate ou /api/improve
    QUEUED --> RUNNING: BackgroundTask iniciada
    RUNNING --> COMPLETED: Pipeline ou Improver finalizado sem exceção
    RUNNING --> FAILED: Exceção não tratada
```
