# Fluxograma — `pipeline-core` (`executar_pipeline_completo`)

```mermaid
flowchart TD
    A["Início: titulo, tema, tipo_documento"] --> B["Gate 1: EpistemicAgent"]
    B --> C{"Gate 1 >= threshold?"}
    C -- "Não (tentativa 0)" --> B2["Retry guiado por diretrizes"] --> B
    C -- "Não (esgotou)" --> FAIL["REPROVADO_GATE_1"]
    C -- "Sim" --> D["Gate 2: LiteratureReviewAgent (Web + MCP + RAG)"]
    D --> E{"Gate 2 >= threshold?"}
    E -- "Sim" --> F["Gate 3: MethodologyAgent"]
    F --> G{"Gate 3 >= threshold?"}
    G -- "Sim" --> H["Gate 4: SectionalWriterAgent"]
    H --> I{"Gate 4 >= threshold?"}
    I -- "Sim" --> J["Gate 5: DefenseValidatorAgent"]
    J --> K{"Gate 5 >= threshold?"}
    K -- "Sim" --> L["Gate 6: Homologação Final"]
    L --> M{"Gate 6 aprovado?"}
    M -- "Sim" --> OK["HOMOLOGADO_SUCESSO"]
    M -- "Não" --> FAIL6["REPROVADO_GATE_6"]
```
