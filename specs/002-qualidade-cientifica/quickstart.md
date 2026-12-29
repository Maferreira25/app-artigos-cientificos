# Validação técnica e comparação independente

## 1. Preparação

Na raiz do projeto, com ambiente virtual configurado, dependências de desenvolvimento e de documentos instaladas, executar a linha de base local. Para a nova suíte usar respostas simuladas, sem chamadas remuneradas nem dependência da rede.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_reviewer_gates.py tests/test_source_integrity.py tests/test_planalto_and_quality_guards.py tests/test_orchestrator.py tests/test_export_validation.py tests/test_sanitizer_and_abnt_nbr6022.py
~~~

Os arquivos acima já existem. Os cenários seguintes são especificações para ampliar os testes durante a implementação. Rodar o mesmo comando antes e depois e registrar os resultados separadamente.

## 2. Casos de aceitação

| Entrada controlada | Resultado exigido |
|---|---|
| MCP vazio, DataJud indisponível e texto metodológico extenso | Em modo automático, pesquisa documental se houver fontes e pergunta compatível. Em modo empírico obrigatório, MET-01. |
| Só há indicador agregado do DataJud ou trecho de busca | Sem alegação de análise própria de acórdãos. Exigir documento original, período, unidade e origem. |
| 12 registros simulados, dois duplicados e dois excluídos distintos, três positivos entre oito incluídos | N igual a 8 e proporção de 37,5%. Rejeitar o mesmo percentual atribuído a outro indicador. |
| Estudo de protocolo ou associação observacional | Impedir atribuição de resultado concluído ao protocolo ou de efeito causal sem desenho adequado. |
| Oliveira (2023) com apenas obras de 2025, dois homônimos ou citação narrativa em corpus local | FON-01 até que a obra correta e o trecho sejam identificados. |
| Fonte jurídica fora da data de corte ou troca entre as leis 15.383 e 15.384 | JUR-01. Validar com textos oficiais versionados por revisor jurídico. |
| Afirmação absoluta sobre fiança, ação penal da ameaça ou competência de monitoração | Exigir confronto com hipóteses e exceções legais validadas. Se discutir retratação, verificar o Tema 1.167 do STJ. |
| Capítulos quase iguais ou paráfrase da tese sem objeção | ARG-01, com indicação do argumento repetido e da tarefa ainda não cumprida. |
| Uma falha crítica em artigo longo com pontuação de 99 | Rascunho bloqueado, com seção e correção indicadas. |
| Autor fictício, marcador curricular, selo Qualis genérico, título duplicado, referência perdida ou alteração após aprovação | EXP-01 ou reabertura de etapa. Conferir DOCX reaberto e PDF quando solicitado. Aceitar autoria anônima sem inventar credenciais. |

No piloto real, testar CLI e painel, recuperar fontes oficiais, conferir a seleção bibliográfica, reabrir os arquivos, inspecionar páginas, notas, palavras-chave e numeração e confrontar com [parecer](contracts/parecer.md). Não apresentar dados simulados no manuscrito.

## 3. Protocolo de avaliação humana

1. Registrar previamente pergunta, data de corte comum, versões, regras, orçamento de tentativas e identidade do coordenador. Reservar o artigo comparador fora do corpus. Usar a primeira saída homologada dentro do limite e registrar todas as tentativas. Não selecionar a melhor por nota posterior.
2. Comparar o DOCX inicial, o ODT de Marisya e o piloto. Criar cópias com códigos aleatórios, sem autoria, metadados ou indicação de origem. Alternar a ordem entre três pareceristas independentes com competência jurídica, metodológica e editorial. Preservar notas e referências. Fazer leitura de mérito em formato uniforme e avaliar diagramação separadamente nas cópias anonimizadas. Registrar eventuais quebras de cegamento.
3. Julgar cada texto conforme a pergunta que se propõe a responder. O piloto é mais delimitado. Não penalizar a ausência de assuntos periféricos nem premiar tamanho. A auditoria de normas considera o recorte declarado e não exige antecipar reformas posteriores.
4. Cada avaliador dá notas de 0 a 10 e registra uma evidência textual e uma objeção por dimensão. Zero indica ausência ou contradição, 5 indica desenvolvimento parcial, 8 significa sustentação verificável com limitações identificadas e 10 exige contribuição excepcional demonstrada. Calcular a soma de nota vezes peso dividida por 100, sem arredondar no meio.
5. Para diferenças superiores a dois pontos no mesmo critério, registrar a discordância e solicitar fundamentação independente antes de revelar autoria. Confirmar falhas jurídicas com fonte oficial. Conservar notas iniciais e revisões motivadas.

| Dimensão | Peso em % | Sistema inicial | Marisya |
|---|---:|---:|---:|
| Problema e objetivos | 8 | 7 | 8 |
| Teoria | 12 | 4,5 | 7,5 |
| Legislação | 12 | 5,5 | 7,5 |
| Jurisprudência | 10 | 3 | 4,5 |
| Método | 16 | 2 | 6,5 |
| Originalidade | 10 | 4 | 7 |
| Relevância | 10 | 5 | 8,5 |
| Argumentação | 8 | 4 | 7 |
| Estrutura | 5 | 4,5 | 7 |
| Redação | 5 | 5,5 | 7 |
| Normatização | 4 | 3,5 | 6,5 |
| Média histórica recalculada | 100 | 4,24 | 7,00 |

As notas históricas vieram do parecer inicial e não devem ser exibidas aos avaliadores. Fornecer ficha em branco com critérios e pesos. A média das três notas ponderadas da nova rodada determina o resultado.

## 4. Decisão

Exigir simultaneamente média do piloto de pelo menos 8,5, vantagem de pelo menos 0,5 ponto sobre a média contemporânea do ODT, preferência fundamentada de ao menos dois dos três avaliadores e média de pelo menos 8 em método, teoria, legislação, jurisprudência, originalidade e relevância. Exigir ausência de erro jurídico decisivo, citação inexistente ou sem suporte, método declarado sem execução e dado irreplicável apresentado como próprio. Nenhuma etapa interna abaixo de 85/100.

Se as condições falharem, identificar a primeira causa, corrigir e registrar nova rodada. Um êxito vale para esse manuscrito. Para avaliar repetibilidade, gerar mais duas versões independentes com os mesmos limites e testar dois temas jurídicos inéditos com comparadores próprios. Publicar internamente a taxa de aprovação por tentativa, tempo, custo e falhas, sem generalizar a partir de um único piloto.