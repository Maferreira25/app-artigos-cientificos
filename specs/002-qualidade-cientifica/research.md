# Diagnóstico e decisões de projeto

Inspeção estática em 24/12/2026 na árvore local com alterações prévias. Não há registro suficiente para vincular a versão exata do gerador ao DOCX analisado. Os mecanismos abaixo explicam riscos observáveis e serão confirmados com testes de reprodução.

| Evidência local | Decisão e justificativa | Alternativa descartada |
|---|---|---|
| src/agents/methodology_agent.py, definir_metodologia, pede abordagem híbrida mesmo após falha do MCP. A síntese DataJud chega ao modelo, mas amostra_coletada recebe o retorno MCP. | Separar as proveniências antes da síntese e decidir o método pela evidência verificável. | Pedir mais cautela ao modelo ainda permite que invente desenho ou amostra. |
| src/agents/chief_academic_reviewer.py, avaliar_gate_3_metodologico, aceita texto de 80 caracteres e bonifica dicionário não vazio. | Validar campos e reprodução antes da pontuação. | Aumentar a contagem mínima só incentiva verbosidade. |
| src/empirical_researcher.py recupera trechos de busca. src/agents/sectional_writer_agent.py já confronta percentuais na seção 3. | Validar documento original, população, indicador, período, base e unidade em todas as seções. | A presença do mesmo número em outro contexto não prova correspondência. |
| src/agents/defense_validator_agent.py, auditar_citacoes_contra_corpus, captura ano e testa primeiro sobrenome no texto agregado no caminho web. O relatório de banca descreve verificação Crossref. | Resolver obra e trecho individualmente, inclusive no corpus local. Distinguir DOI detectado, metadados confirmados e conteúdo conferido. | Contar padrões de DOI não comprova consulta. |
| src/agents/chief_academic_reviewer.py, etapa 5, pondera erros por capítulos. src/orchestrator.py recebe diretrizes que nem todas as etapas aproveitam. | Tornar falhas críticas eliminatórias e dirigir a correção ao estágio de origem. | Diluir erros pelo tamanho do artigo ou repetir geração sem novos insumos. |
| src/exporter.py insere identificação e qualificação genérica. src/export_validation.py possui validação de PDF. | Validar o artefato efetivamente entregue, inclusive DOCX, em área temporária. | Aprovar somente o Markdown deixa escapar erros do renderizador. |

## Escopo da comparação

O DOCX tem 12 referências e o ODT tem 25. A diferença orienta a investigação sobre diversidade e cobertura, sem criar cotas. O ganho desejado está na contribuição demonstrável, precisão das exceções, qualidade da prova e utilidade dos critérios de decisão.

O artigo de referência permanece fora de prompts, exemplos de redação, recuperação e ajuste. Antes do piloto, conferir se o acervo local contém cópias ou derivados do ODT e excluí-los do índice usado nessa avaliação. Não excluir arquivos originais.