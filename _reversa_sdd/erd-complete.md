# ERD Completo (Entidades em Memória e Markdown/YAML) — `app-artigos-cientificos`

> Nota: O sistema não usa banco relacional; o modelo abaixo representa os schemas Pydantic (`src/schemas.py`) e documentos do `RagStore` (`corpus/*.md`).

```mermaid
erDiagram
    DOCUMENTO_ACADEMICO_STATE {
        string titulo
        string tema
        string tipo_documento
        string problema_pesquisa
        string hipotese
        string marco_teorico
        string desenho_metodologico
        string gate_atual
        string status_geral
        bool refatoracao_pendente
    }
    PRECEDENTE_JUDICIAL {
        string tribunal
        string processo
        string relator
        string data_julgamento
        string ementa
    }
    ARTIGO_PESQUISADO_WEB {
        string titulo
        string autores
        string ano
        string periodico_ou_repositorio
        string doi_ou_url
        string fonte_pesquisa
    }
    PARECER_REVISAO_GERAL {
        string gate_avaliado
        string agente_submetido
        string status_decisao
        float score_global
        string diagnostico_critico
        bool autorizacao_avanco
    }
    SCORES_POR_CRITERIO {
        float rigor_conceitual
        float coerencia_estrutural
        float ineditismo
        float fidelidade_metodologica
    }
    DIRETRIZ_REFATORACAO {
        string topico_ou_paragrafo
        string problema_identificado
        string instrucao_correcao
    }

    DOCUMENTO_ACADEMICO_STATE ||--o{ PRECEDENTE_JUDICIAL : "precedentes_mcp"
    DOCUMENTO_ACADEMICO_STATE ||--o{ ARTIGO_PESQUISADO_WEB : "artigos_pesquisados_web"
    DOCUMENTO_ACADEMICO_STATE ||--o{ PARECER_REVISAO_GERAL : "pareceres_gates"
    PARECER_REVISAO_GERAL ||--|| SCORES_POR_CRITERIO : "scores_por_criterio"
    PARECER_REVISAO_GERAL ||--o{ DIRETRIZ_REFATORACAO : "diretrizes_refatoracao"
```
