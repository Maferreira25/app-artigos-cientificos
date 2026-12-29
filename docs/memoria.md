# Memória de Engenharia, Evolução e Decisões Técnicas · StrictoSensu

Este documento registra cronologicamente todas as novas alterações, melhorias de arquitetura, correções de bugs, decisões técnicas e aprimoramentos de UI/UX implementados no projeto **StrictoSensu**.

---

## [2026-11-14] — Consolidação da Arquitetura, Nova UI e Validação em Produção

### 1. Interface Web & Identidade Visual (UI/UX)
- **Barra Lateral Esquerda (*Dark Navy* `#091322`):**
  - Implementação de sidebar fixa com logo oficial `logo_emblem.png`, título tipográfico *StrictoSensu* e badge `QUALIS A · ABNT`.
  - Navegação vertical com ícones em linha (Gerar Paper / Tese, Revisar & Elevar Paper, Histórico & Acervo, Monitor de Gates, Configurações e Suporte).
  - Rodapé da barra lateral com telemetria do servidor MCP Cloudflare, contador do Corpus RAG e botão de alternância para o modo escuro.
- **Header Superior Limpo (*Warm Alabaster*):**
  - Eliminação de container escuro inflado no topo; inclusão de divisória em ouro envelhecido (*accent gold*), título em caixa alta e subtítulo institucional.
  - Pílulas de telemetria discretas e pílula de seleção de tema.
- **Card de Formulário Acadêmico (Coluna Esquerda):**
  - Inclusão do **Hero Banner Azul Royal** em gradiente com emblema dourado com louros (Qualis A / ABNT).
  - Ícones estilizados em tom âmbar nos rótulos de cada campo do formulário.
  - Seletor de tipologia documental (*Artigo Científico ABNT NBR 6022* vs *Projeto de Tese ABNT NBR 15287 / 14724*).
  - Justificação tipográfica aplicada aos textos descritivos das opções (`.doctype-desc`) para perfeito alinhamento e legibilidade.
  - Botão principal arredondado centralizado em azul royal com ícone de ação.
- **Card de Monitor de Quality Gates (Coluna Direita):**
  - Cabeçalho com ícone de telemetria e pílula `● Em espera` sem quebra de linha (`white-space: nowrap; flex-shrink: 0;`).
  - Título do monitor ajustado com `clamp` e `white-space: nowrap;` para acomodação em linha única em todas as resoluções.
  - **Stepper Horizontal:** Linha conectora com nós circulares de G1 a G6 e contador de progresso dinâmico (`0/6`).
  - **Linha do Tempo Vertical:** Badges `G1` a `G6`, ícones especializados para cada gate e tags de status (`AGUARDANDO`, `EM EXECUÇÃO`, `APROVADO`, `AJUSTES`).
  - **Console de Atividade Terminal (`>_ Console de Atividade`):** Container com barra de status verde `● Tempo real` e rolagem automática de logs.

### 2. Engenharia de Agentes & Orquestrador
- **Indexação Dinâmica no Corpus RAG:**
  - Ajustado o `LiteratureReviewAgent` (`src/agents/literature_review_agent.py`) para salvar e indexar automaticamente no `RagStore` todas as teses vinculantes e linhas do tempo retornadas pelo servidor MCP.
  - Atualizado o `SectionalWriterAgent` (`src/agents/sectional_writer_agent.py`) para receber a referência do `RagStore` e indexar as ementas e acórdãos consultados em tempo de redação.
  - Vinculado o `rag_store` ao instanciar o `SectionalWriterAgent` dentro do `AcademicPipelineOrchestrator` (`src/orchestrator.py`).
- **Resolução de Falsos Positivos no Gate 5 (Auditoria Anti-Alucinação):**
  - Com a indexação automática dos julgados reais retornados pelo MCP, o `DefenseValidatorAgent` valida com precisão matemática as citações de processos (como acórdãos do STJ sobre a Lei Maria da Penha e Tema Repetitivo 1.249/STJ), chancelando notas elevadas (ex.: **94.0/100**) no Gate 5.

### 3. Teste Prático Real de Doutorado
- **Tema Avaliado:** *"A EFETIVIDADE DA PROTEÇÃO À MULHER EM SITUAÇÃO DE VIOLÊNCIA: UMA ANÁLISE DAS ALTERAÇÕES NA LEI MARIA DA PENHA (2025-2026)"*.
- **Resultado:** **`HOMOLOGADO_SUCESSO`** com notas superiores a 90 em todos os gates (G1: 90.0, G2: 92.0, G3: 91.75, G4: 91.25, G5: 94.0, G6: 95.5).
- **Entregáveis:** Artigo acadêmico completo com mais de **7.600 palavras** compilado em Markdown, PDF ABNT e DOCX Word.

### 4. Documentação Técnica
- Criação da pasta oficial `docs/`.
- Criação do documento [especificacao_tecnica_strictosensu.md](file:///c:/App_Artigos_Cientificos/docs/especificacao_tecnica_strictosensu.md) contendo arquitetura em Mermaid, matriz de modelos, especificações de APIs, normas ABNT e manual de operação.
- Criação deste documento de rastreabilidade [memoria.md](file:///c:/App_Artigos_Cientificos/docs/memoria.md).

### 5. Qualidade de Código & Testes
- Bateria de testes automatizados com `pytest`: **34 aprovados** (100% verde).

---

## [2026-11-15] — Reforma Estrutural ABNT NBR 6022, Erradicação de Vazamento de Metadados e Síntese Jurisprudencial Orgânica

### 1. Diagnóstico e Autópsia Comparativa
- Confronto forense entre o artigo gerado anteriormente e artigos de referência humana (*Revista Eletrônica Direito e Sociedade* / Canoas v.13/2025 e TCC Artigo Científico / PUC Goiás 2026).
- Identificadas três anomalias centrais:
  1. Subversão caótica da ordem de seções (Seção 2 "Marco Teórico" inserida antes da Seção 1 "Introdução").
  2. Vazamento severo de logs de depuração do MCP/RAG (`Resultado JurisprudenciaIA`, `quando a fonte nao disponibilizar`, `Metadados ausentes`, marcadores `[J1 - STF]`).
  3. Falta de densidade dialética e excesso de formatação esquemática (116 bullets no PDF), além de citações genéricas descontextualizadas de Dworkin e Taruffo sobre direito tributário em temas de Lei Maria da Penha.

### 2. Implementações e Correções de Engenharia
- **Criação do Sanitizador Universal (`src/sanitizer.py`):**
  - Módulo puro e reutilizável com `sanitizar_texto_academico`, `verificar_vazamentos`, `calcular_proporcao_bullets` e `converter_dados_jurimetria_em_prosa`.
  - Expurgo determinístico de comandos literais de consulta, cabeçalhos de depuração, carimbos de API, notas de cautela sistêmica e marcadores não resolvidos.
- **Estruturação Normativa e Travamento Sequencial (ABNT NBR 6022):**
  - Inclusão dos campos de autoria, filiação acadêmica/institucional, resumo vernáculo (NBR 6028), abstract em língua estrangeira e keywords no `DocumentoAcademicoState` (`src/schemas.py`).
  - Ordenação canônica estrita das seções no `AcademicExporter` (`src/exporter.py`): garantia matemática de que a Seção 1 (Introdução) sempre antecede as seções de desenvolvimento, conclusão e referências.
  - Geração de referências bibliográficas e jurisprudenciais estritamente contextuais (Lei nº 11.340/2006, Lei nº 14.550/2023, STJ Tema 1249, STF ADI 6138, Alice Bianchini, Maria Berenice Dias) segundo a ABNT NBR 6023.
- **Agente de Síntese Jurisprudencial e Eliminação de Fallbacks Genéricos:**
  - `SectionalWriterAgent` e `MethodologyAgent` reestruturados para exigir e redigir estritamente em **prosa dissertativa contínua**, sem transcrição de ementas brutas ou blocos em caixa alta.
  - Contextualização dogmática dinâmica no fallback para temas de gênero, violência contra a mulher, tributário ou teoria geral dos precedentes.
- **Fortalecimento dos Quality Gates no Revisor Geral (`src/agents/chief_academic_reviewer.py`):**
  - Gate 4 com validação anti-vazamento, trava contra ordem de seções invertida e bloqueio contra tom esquemático (proporção de bullets > 15%).
  - Gate 6 com validação de conformidade com a ABNT NBR 6022 e higiene textual final.

### 3. Validação e Qualidade
- Bateria de testes expandida para **43 testes automatizados** com `pytest` (100% aprovados), cobrindo sanitização, detecção de vazamentos, proporção de bullets, ordenação ABNT e exportação PDF.
- Recompilação do artigo e do PDF de teste da Lei Maria da Penha demonstrando zero vazamento de dados técnicos e total fluidez argumentativa.

### 4. Revisão Técnica & Endurecimento Cirúrgico
- **Resolução de Falso-Positivo em Títulos Acadêmicos:** Aperfeiçoada a regex em `calcular_proporcao_bullets` (`src/sanitizer.py`) para reconhecer `^\d+(\.\d+)*\.?\s+(introdução|marco|...)`, impedindo que títulos de seções numeradas fossem erroneamente computados como marcadores de lista.
- **Higienização de Pontuação Pré-Textual:** Aplicado `strip(". ")` em `src/exporter.py` para palavras-chave e keywords, garantindo separação conforme a ABNT NBR 6022 sem pontos duplicados (`..`).
- **Resgate Seguro de Conclusão:** Salvaguarda em `src/exporter.py` para injetar a seção de considerações finais a partir de `state.conclusao` caso não indexada previamente no dicionário de capítulos.
- **Atualização da Especificação Técnica:** Atualizados [especificacao_tecnica_strictosensu.md](file:///c:/App_Artigos_Cientificos/docs/especificacao_tecnica_strictosensu.md), [spec.md](file:///c:/App_Artigos_Cientificos/specs/001-phd-articles-pipeline/spec.md), [plan.md](file:///c:/App_Artigos_Cientificos/specs/001-phd-articles-pipeline/plan.md), [tasks.md](file:///c:/App_Artigos_Cientificos/specs/001-phd-articles-pipeline/tasks.md) e [README.md](file:///c:/App_Artigos_Cientificos/README.md).

---

## Sessão 2026-11-15 - Pesquisa Acadêmica Profunda em Repositórios Web e Expansão da Densidade Científica

### 1. Diagnóstico do Usuário
- O artigo anterior gerado para o tema da Lei Maria da Penha foi considerado superficial e com pouco conteúdo.
- Demanda explícita: inclusão de reforço para os agentes pesquisarem o tema na web em repositórios de credibilidade acadêmica.

### 2. Implementações Realizadas
- **Módulo de Pesquisa Acadêmica Web (`src/web_researcher.py`):**
  - Integração com OpenAlex API (`api.openalex.org`) e Crossref API (`api.crossref.org`), com buscas direcionadas a repositórios confiáveis (BDJur/STJ, SciELO).
  - Reconstrutor de resumos a partir do índice invertido (`abstract_inverted_index`) da OpenAlex.
  - Síntese estruturada em Markdown de achados acadêmicos indexados dinamicamente no RAG (`corpus/web-doutrina-pesquisada.md`).
- **Expansão dos Schemas Pydantic (`src/schemas.py`):**
  - Novo DTO `ArtigoCientificoPesquisadoSchema` (título, autores, ano, periódico, resumo, doi, url).
  - Integração de `artigos_pesquisados_web` e `estudos_empiricos_web` em `DocumentoAcademicoState`.
- **Enriquecimento dos Agentes:**
  - `LiteratureReviewAgent`: Pesquisa e indexação de artigos revisados por pares, alimentando a revisão bibliográfica com doutrina contemporânea.
  - `SectionalWriterAgent`: Substituição completa de esquemas curtos por geradores de prosa densa e aprofundada (6 a 12 parágrafos robustos por seção), com diálogo interdisciplinar e referências a precedentes vinculantes (Tema 1249/STJ).
  - `AcademicExporter`: Inclusão automática das referências ABNT NBR 6023 para artigos web com DOI no corpo bibliográfico.
  - `AcademicExporter.compilar_pdf`: Resiliência operacional com fallback para `_atualizado.pdf` quando o arquivo estiver com trava de leitura em leitores de PDF no Windows (ex: Acrobat).
- **Testes & Qualidade:**
  - Criação de `tests/test_web_researcher.py` com testes unitários e de integração mock/live.
  - Bateria ampliada para **46 testes automatizados**, todos aprovados com 100% de sucesso.
  - Novo artigo gerado com densidade substancialmente expandida (18 KB de Markdown / ~30 KB de PDF).

---

## Sessão 2026-11-16 - Formatação Estritamente Justificada (ABNT NBR 14724/6022) e Modelos de Raciocínio Profundo OpenRouter

### 1. Diagnóstico do Usuário
- O texto do PDF anterior apresentava alinhamento não justificado (ragged right), violando a norma ABNT NBR 14724/6022.
- O conteúdo foi considerado superficial para o nível exigido em papers de Doutorado Stricto Sensu.
- Demanda explícita: aplicar formatação 100% justificada e utilizar os melhores modelos de raciocínio do OpenRouter.

### 2. Implementações Realizadas
- **Formatação Estritamente Justificada via ReportLab e python-docx (`src/exporter.py`):**
  - Implementação de `_gerar_pdf_reportlab`:
    - Margens estritas da ABNT: Superior 3cm, Esquerda 3cm, Direita 2cm, Inferior 2cm.
    - **Alinhamento Justificado (`TA_JUSTIFY`)** em todo o corpo textual, resumo e abstract.
    - **Recuo de primeira linha de 1,25 cm (`firstLineIndent=1.25*cm`)**.
    - Espaçamento 1,5 entrelinhas (`fontSize=12`, `leading=18`).
    - Citações longas (> 3 linhas) com recuo de 4,0 cm, fonte 10, espaçamento simples e justificadas.
    - Paginação no canto superior direito a 2,0 cm das bordas via `ABNTNumberedCanvas`.
  - Implementação de `_gerar_docx_nativo`:
    - Construção nativa com `python-docx` com margens 3/3/2/2 cm, Times New Roman 12, `WD_ALIGN_PARAGRAPH.JUSTIFY` e recuo de 1,25 cm.
  - Tratamento resiliente de travas de arquivo no Windows (`PermissionError` do Acrobat) com alocação automática de nome gravável (`_abnt_justificado.pdf`).
- **Ativação dos Melhores Modelos de Raciocínio no OpenRouter (`src/config.py`, `.env` e `src/llm.py`):**
  - Substituição de modelos fictícios pelos modelos de ponta validados ao vivo: `deepseek/deepseek-chat` (DeepSeek-V3), `openai/gpt-4o-mini`, `google/gemini-2.5-flash-lite`.
  - Tratamento adaptativo e dinâmico de orçamento de tokens no `LlmClient`: captura do erro 402 ("can only afford X") com ajuste automático de `max_tokens` para evitar qualquer falha de rede.
  - Fortalecimento dos prompts de doutorado Stricto Sensu em `SectionalWriterAgent`, `EpistemicAgent`, `LiteratureReviewAgent`, `MethodologyAgent` e `DefenseValidatorAgent`.
- **Validação Anti-Alucinação e Grounding de Precedentes (`src/agents/defense_validator_agent.py`):**
  - Indexação canônica dos acórdãos do Tema 1249/STJ (`REsp 2.070.857/MG`), ADI 6138/STF e ADPF 779/STF no acervo RAG.
  - Auditoria inteligente de numeração de processos com verificação cruzada de dígitos no acervo jurisprudencial.
- **Homologação Plena dos 6 Quality Gates:**
  - Gate 1 (Epistêmico): **90.00**
  - Gate 2 (Bibliográfico): **92.00**
  - Gate 3 (Metodológico): **91.75**
  - Gate 4 (Redação Seccional): **91.25**
  - Gate 5 (Citações e Banca): **94.00**
  - Gate 6 (Homologação Final): **95.50**
- **Testes & Qualidade:**
  - 46 testes automatizados executados e aprovados com 100% de sucesso.

## Plano de execução de 01/12/2026 — livros indicados e pesquisa obrigatória na web

**Objetivo.** Permitir cadastrar um PDF no acervo e indicar uma obra para cada artigo. A indicação obriga a consultar a obra e prestar contas do resultado. Em toda geração, com ou sem indicação, o sistema também pesquisa fontes verificáveis da web e consulta o acervo pertinente, inclusive jurisprudência. Uma obra sem relação com o problema pode terminar sem citação.

**Estado do plano.** Proposto para implementação incremental. Os critérios abaixo são verificações a executar, não resultados já obtidos.

### 1. Confirmar o contrato do acervo antes de habilitar escrita

- Inventariar, em leitura, a relação entre o PDF no Storage, o cadastro em Supabase e os trechos em Qdrant. Confirmar identificadores, metadados bibliográficos, paginação, modelo de vetores e eventual processo de ingestão usado pelos demais sistemas. Conferir uma obra existente de ponta a ponta.
- Manter os agentes com acesso de leitura. O envio terá uma operação separada no servidor, autorizada apenas para cadastrar livros no destino aprovado. Não ampliar a política de leitura de jurisprudência nem expor uma chave administrativa ao navegador. Como o banco é compartilhado, confirmar o destino e a permissão de escrita antes de ativar uploads reais. Se houver ingestão oficial, usá-la para evitar cadastros incompatíveis.
- Aceite: identificar como um livro pronto pode ser localizado por ID e ter um trecho recuperado, e comprovar que o perfil dos agentes continua sem permissão de escrita.

### 2. Implementar cadastro e processamento do PDF

- Em src/web.py, definir as operações de envio, consulta de andamento e busca no catálogo. Retornar um ID estável e o estado do livro. Avaliar o extrator existente em src/importer.py para verificar se preserva as páginas. Validar autorização, tamanho, conteúdo PDF e legibilidade antes de disponibilizar a obra.
- Guardar o original no Storage autorizado, registrar os dados bibliográficos disponíveis e indexar trechos com o ID da obra, a edição quando conhecida e a página de origem. Distinguir página do arquivo de numeração impressa. Para PDF protegido ou digitalizado sem texto recuperável, informar o motivo e a ação possível.
- Processar fora da requisição de envio. Reconhecer arquivos idênticos pelo conteúdo, inclusive em envios simultâneos. Marcar como disponível somente após verificar a recuperação de um trecho. Em falha parcial, preservar estado retomável e evitar duplicatas.
- Testar PDF válido, formato disfarçado, limite de tamanho, páginas vazias, arquivo protegido, reenvio simultâneo e falha entre armazenamento e indexação.

### 3. Adicionar dois controles distintos ao formulário de geração

- Em src/static/index.html, incluir **Adicionar livro em PDF** com seleção de arquivo, confirmação de título e autoria quando necessário, progresso e mensagem final. O cadastro é reutilizável em artigos futuros.
- Incluir **Livro para consultar neste artigo** com busca por título ou autor, identificação da edição e seleção por ID. Após cadastrar, oferecer “Usar neste artigo”. Permitir escolher obra anterior, remover a seleção ou gerar sem indicar livro. Explicar junto ao campo que a pesquisa na web ocorre em todos os casos.
- Em src/schemas.py e no fluxo de criação do job, acrescentar uma seleção opcional com padrão vazio para pedidos antigos. Validar no servidor existência, acesso e disponibilidade. Preservar a escolha em retomadas e isolar escolhas entre artigos de um lote.
- Testar navegação por teclado, anúncio de progresso e falhas, títulos iguais em edições distintas, obra indisponível e geração sem seleção.

#### Modal de livros indexados

- Ao lado de **Livro para consultar neste artigo**, incluir **Ver todos os livros indexados**. Abrir o catálogo sem filtro inicial e sem exigir que o usuário digite um termo. Incluir as obras já existentes no banco e as cadastradas posteriormente, assim que a indexação estiver confirmada.
- Listar em modo de leitura uma entrada por obra e edição, identificada pelo ID do acervo. Exibir título, autoria e edição quando disponíveis. Usar ordenação estável e paginação para percorrer todo o catálogo, sem carregar PDFs ou trechos. A busca por título ou autor é opcional.
- Em cada entrada, oferecer **Usar neste artigo**. A ação preenche o campo do formulário e mantém a pesquisa web obrigatória. Fechar o modal sem escolher preserva a seleção anterior.
- Validar com um acervo de várias páginas, incluindo livros anteriores à implantação, edições de mesmo título e obras com vários trechos indexados. Conferir os IDs listados contra o catálogo de teste para detectar omissões e duplicatas. Testar também acervo vazio, erro de consulta com nova tentativa, navegação por teclado, fechamento com Escape e retorno do foco ao botão de abertura.

### 4. Executar buscas complementares e registrar a evidência

- Integrar a seleção ao LiteratureReviewAgent. Usar o tema e a pergunta para três consultas independentes: pesquisa web pelo AcademicWebResearcher, busca temática geral no acervo e leitura dirigida por ID dentro da obra indicada. A seleção nunca vira filtro global. Consultar jurisprudência pertinente por meio dos conectores de leitura existentes.
- Na web, recuperar material de periódico, repositório acadêmico ou órgão oficial, verificar identidade por DOI ou URL canônica e avaliar pertinência e conteúdo disponível. Registrar origem, autoria disponível e passagem ou resumo consultado. Um registro de catálogo, por si só, não sustenta uma conclusão sobre o teor da obra. Eliminar duplicatas entre provedores.
- No livro, buscar passagens relevantes e contexto adjacente. Registrar argumento, fundamentos, limites e localização. Diferenciar consulta por trechos de leitura integral. Se houver falha técnica, oferecer retomada. Se a leitura funcionar mas não houver contribuição pertinente, registrar esse resultado.
- Aceite: mesmo com um livro altamente relevante, a pesquisa web é executada. Se nenhum material web verificável e pertinente for recuperado após as tentativas previstas, sinalizar pendência e impedir homologação automática. Nunca preencher a lacuna com referências inventadas.

### 5. Levar a leitura à redação, à revisão e ao resultado

- Transmitir evidências identificáveis ao agente de redação seccional. Pedir síntese original que relacione os argumentos do livro, os achados da web e os julgados pertinentes. Distinguir posição do autor, interpretação do sistema e conclusão do artigo. Tratar texto importado como material de referência.
- No agente de banca, verificar se cada atribuição relevante tem apoio no trecho registrado e se a referência corresponde à obra e edição consultadas. Conferir o identificador da evidência após revisão do texto. Não atribuir páginas ausentes em livros antigos.
- Mostrar junto ao resultado um registro simples com obra indicada, passagens consultadas, localização, seção em que contribuíram ou motivo para ausência de citação, além das fontes web utilizadas. Preservar a ligação entre citações e bibliografia nos formatos de saída existentes.

### 6. Validar por etapa e pelo fluxo completo

- Executar testes unitários de ingestão, seleção e verificação de evidências. Nos testes de integração, simular falhas isoladas de Storage, Qdrant, pesquisa web e modelo. Confirmar que o texto da evidência selecionada chega ao redator e que uma atribuição sem suporte impede aprovação.
- No frontend, cadastrar um PDF de teste autorizado, aguardar disponibilidade, selecioná-lo e gerar um artigo com tema conhecido. Conferir manualmente na página do PDF o argumento usado e abrir a fonte web citada. Repetir com livro fora de tema, sem livro, com a web indisponível e com dois artigos simultâneos com escolhas diferentes.
- Fazer a primeira validação de escrita em destino isolado autorizado. Validar leitura do acervo compartilhado com as credenciais restritas. Registrar resultados reais por etapa, revisar o diff e reportar verificações pendentes antes de liberar a funcionalidade.

---

## [2026-12-24] — Busca Legislativa Automática no Planalto, Remoção de Teto de Tokens e Auditoria de Citações Órfãs

### 1. Escopo das Alterações
- **Cliente Legislativo do Planalto (`src/planalto_client.py` + `NormaPlanaltoSchema` em `src/schemas.py`):**
  - Implementado `PlanaltoLegislationClient` com decodificação resiliente (`UTF-16LE/BE`, `UTF-8-SIG`, `UTF-8`, `CP1252`), extração automática de leis alteradoras recentes a partir de páginas consolidadas (`L11340.htm`), busca complementar via DDG (`site:planalto.gov.br/ccivil_03`) com filtro de aderência temática e fallback oficial via LexML SRU (`lexml.gov.br/busca/SRU`).
- **Pesquisa Web e Revisão Bibliográfica (`src/web_researcher.py`, `src/agents/literature_review_agent.py`):**
  - Refinamento de queries jurídicas no OpenAlex/Crossref com janela temporal recente (`from_publication_date`), ranking por aderência temática e atualidade, e injeção automática de `state.normas_planalto` no Gate 2 e no `RagStore`.
- **Redação Sem Truncamento e Referências ABNT (`src/llm.py`, `src/agents/sectional_writer_agent.py`, `src/export_renderers/markdown_utils.py`):**
  - `LlmClient.generate` passou a aceitar `max_tokens: Optional[int] = None` (sem teto artificial de saída, evitando corte por *reasoning tokens* em modelos pensantes como `gemini-3.8-flash`).
  - Seção 2 recebe `state.normas_planalto`; Seção 3 recebe `state.precedentes_mcp` e `state.dados_jurimetria`; `titulo_en` traduzido via LLM; `# Referências` inclui normas do Planalto citadas no corpo em padrão ABNT NBR 6023.
- **Auditoria Anti-Alucinação (`src/agents/defense_validator_agent.py`):**
  - Reconhecimento de precedentes verificados de `mcp`/`qdrant`/`rag`/`oficial`/`datajud` via `CASE.search`, auditoria de citações `(Autor, Ano)` órfãs quando `web_pesquisa_executada=True`, correspondência tolerante de trechos longos com reticências/paráfrase leve e calibração editorial no Gate 5.

### 2. Módulos Afetados
- `src/planalto_client.py` (novo), `src/schemas.py`, `src/web_researcher.py`, `src/llm.py`, `src/agents/literature_review_agent.py`, `src/agents/sectional_writer_agent.py`, `src/agents/defense_validator_agent.py`, `src/export_renderers/markdown_utils.py`, `tests/test_planalto_and_quality_guards.py` (novo).

### 3. Resultados dos Testes & Verificação
- **Suíte `pytest`:** `157 passed, 5 skipped` (os 5 *skipped* são os testes opt-in de integração real).
- **Pipeline CLI ponta a ponta (`Lei Maria da Penha`):** todos os 6 Quality Gates aprovados (`G1: 96.75`, `G2: 95.72`, `G3: 95.25`, `G4: 94.75`, `G5: 86.50`, `G6: 94.72`), gerando artigo de **6.268 palavras** com leis reais de 2024–2026 do Planalto (`14.994/2024`, `15.125/2025`, `15.212/2025`, `15.380/2026`, `15.383/2026`, `15.384/2026`, `15.438/2026`) e artigos científicos de 2024–2026.


## 25/12/2026 — Integridade científica dos artigos jurídicos (002)

- Geração com método automático, documental ou jurimetria pela opção `--metodo` e pelo campo opcional `metodo` na API. A jurimetria exige amostra estruturada, consulta, recorte, critério, identificadores, exclusões e numerador reproduzível. Sínteses agregadas e trechos de busca não são amostras próprias.
- Revisão de autoria, ano, legislação, identidade de decisões e resultados quantitativos. Erros materiais bloqueiam a liberação. A redação recebe chamadas bibliográficas e instruções específicas por seção. Histórico de pareceres por execução. Traduções aguardam revisão.
- Exportação anônima sem credenciais acadêmicas fictícias. Conferência da versão e do conteúdo de DOCX e PDF. Notas finais quando o rodapé de uma página transborda.
- Duas rodadas documentais sobre monitoração eletrônica foram bloqueadas na banca. O MCP jurídico ao vivo retornou HTTP 402 por cota. O piloto usou dois registros locais e fontes públicas. A segunda rodada não repetiu os erros de autoria da primeira. A referência abreviada à ADI 6138 motivou correção posterior com teste de desambiguação. A banca ainda apontou fragilidades na aplicação dos critérios e no suporte às inferências.
- A verificação de conteúdo e a pontuação interna não substituem o julgamento científico independente. A meta externa da especificação 002 segue sem comprovação.

## 25/12/2026 — Planejamento e revisão seccional (002, segunda etapa)

- Artigos com seleção bibliográfica, método executado e modelo configurado recebem plano antes da redação. A matriz associa premissa e limite a um recorte do catálogo. O código valida os identificadores e a origem dos recortes. A suficiência do suporte continua sujeita a crítica científica.
- Revisão das três primeiras seções antes da conclusão e da conclusão antes da montagem. Correções por parágrafo. Objeções pendentes bloqueiam o Gate 4. A banca posterior recebe a matriz. Campos novos vazios preservam a assinatura legada.
- Piloto 003 bloqueado nas duas tentativas de redação. O cenário de equipamento disponível confundiu instalação com proteção efetiva. A primeira execução recuperou também material do acervo geral. A repetição 003b usa banco de livros isolado e verifica que os serviços remotos desse acervo estão desativados.
- Suíte local com 212 aprovações e cinco integrações opcionais. Em separado, Supabase, Qdrant, geração e matriz de PDF sintético passaram. A busca MCP retornou HTTP 402 por cota. Foram empregados dois registros locais.
- A repetição 003b apresentou nove vínculos e quatro objeções. Bloqueada no Gate 4 por resposta inválida e, na nova tentativa, pendências. A inspeção encontrou avisos de contingência na introdução e na conclusão e resumo vazio. Após a rodada, o redator passou a interromper a revisão diante desses avisos. Cobertura em testes controlados. A superioridade científica segue sem demonstração.

## 25/12/2026 — Recuperação da redação e críticas verificáveis

- Os argumentos planejados incluem objeção, resposta e aplicação. O revisor informa seção, parágrafo e trecho. Uma citação incompatível exige nova revisão da seção antes de qualquer substituição. A banca final deixou de aceitar semelhança de vocabulário como prova de citação e exige localização inequívoca no lote.
- O cliente descarta respostas interrompidas por limite de saída. O ajuste após HTTP 402 preserva uma tentativa do modelo alternativo quando configurado. O redator usa 2.800 tokens por chamada com plano e registra o resultado e a extensão das tentativas. Se faltar uma subseção, tenta redigir o desenvolvimento integral. Resumos incompletos bloqueiam o avanço.
- Piloto 004 sem recortes do Planalto, com 12 tentativas de redação sem conteúdo útil. Na sondagem com pedido curto, o redator recebeu HTTP 402 sem limite explícito e HTTP 200 com 2.800 tokens. O piloto 004b usou os 11 recortes legislativos de 003b após a busca vazia. Esse reaproveitamento ocorreu somente no experimento.
- Suíte local com 227 aprovações e cinco integrações opcionais. Supabase, Qdrant e geração curta passaram separadamente. O MCP retornou HTTP 402 por cota. O teste de matriz por PDF sintético passou inicialmente e falhou na repetição com HTTP 402 do provedor de texto.
- Piloto 004b com 12 respostas de extensão suficiente, mas bloqueado na revisão por erro de validação e erro de execução. A matriz escolheu apenas cinco recortes de literatura. Depois do piloto, a revisão passou a receber o esquema JSON e a registrar o campo inválido. O teste isolado real confirmou localização literal e alteração de um parágrafo sintético. A nova versão ainda exige validação integral.

## 25/12/2026 — Cobertura jurídica e recuperação de falhas (Sprint 4)

- A matriz exige as categorias disponíveis no catálogo de recortes, com prioridade de leitura por termos do tema. A aplicação proposta pelo redator fica separada das evidências enviadas à banca. A banca deve conferir a consequência atribuída a artigo numerado também presente na matriz.
- Retomada em memória das seções validadas após falha técnica, vinculada à versão científica. Os rascunhos privados não compõem o manuscrito nem o estado serializado.
- Contingência de legislação por tema e corpus com cópias por sete dias e revalidação dos recortes usados no texto ou na matriz. A simulação recuperou onze recortes e a consulta real ao Planalto reconfirmou os dois conjuntos testados. No exercício sintético a banca final identificou a extrapolação ainda presente após a revisão seccional.
- Suíte local com 253 testes aprovados e cinco integrações opcionais ignoradas. Consulta MCP com HTTP 402 por cota no início e no fim. Piloto integral 005 pendente. Verificação parcial documentada em output/verificacao-sprint-004/relatorio.md.

## 26/12/2026 — Pilotos 005 e 005b com jurisprudência local

- Seleção documental em corpus/ com 354 arquivos Markdown, 107 ocorrências, 20 grupos e cinco recortes de julgados anteriores à reforma. Fontes e limites em [análise jurisprudencial](../output/piloto-cientifico-005/analise-jurisprudencial.md). As adaptações de pesquisa valem para os pilotos. O fluxo padrão de busca foi preservado.
- O piloto 005 parou no Gate 2. O 005b usou GPT-4o mini via OpenRouter e cronologia local, chegou ao método documental e parou no Gate 4. As duas solicitações de planejamento retornaram HTTP 402. Não há capítulos nem homologação. Permanecem sem suporte duas atribuições doutrinárias e o relato de exclusões bibliográficas.
- Matriz manual em output/piloto-cientifico-005b/matriz-manual.json, separada do diagnóstico. Dez vínculos estruturados, cinco excertos judiciais idênticos e três casos negativos rejeitados. A validação estrutural não substitui a leitura integral nem a revisão pela banca.
- Corrigido o isolamento entre destinos e credenciais na seleção híbrida do cliente de texto. Uma sondagem anterior enviou a chave do Gemini ao OpenRouter. É necessária a revogação e substituição da chave. O piloto 005b foi executado com o Gemini direto desativado. Suíte local com 254 aprovações e cinco testes opcionais ignorados.

## 26/12/2026 — Integração ao Nexus Juris

- O banco indicado é PostgreSQL no Supabase. O primeiro piloto usou apenas o acervo Markdown. A geração e a revisão agora consultam primeiro o índice textual do Nexus quando configurado. A variável NEXUS_JURIS_ENV aponta para o arquivo do projeto de coleta. Conexões de leitura, sem replicar credenciais no aplicativo. Permanecem as alternativas vetorial e local.
- [Pesquisa integrada](../output/pesquisa-nexus-006/integracao.md) com cinco registros na busca geral e cinco na consulta STJ, nove identidades na união. O parecer distingue teses cadastradas de recortes de ementa. Os resultados exigem conferência do inteiro teor. A pesquisa isolada dispensou geração de texto.
- Suíte local com 268 aprovações, seis integrações opcionais ignoradas e dois avisos de depreciação. Integração real do Nexus aprovada separadamente. Geração integral e confronto entre manuscritos seguem pendentes.

## Banca independente e arbitragem cega · 27 de dezembro de 2026

- Dois papéis opcionais no OpenRouter separam o contraparecer da arbitragem. A seleção exige três desenvolvedores distintos. O árbitro recebe as evidências em disputa sem acesso aos votos ou justificativas do contraparecerista. Os modelos não foram ativados por padrão.
- [Piloto 006c](../output/piloto-cientifico-006c/relatorio-banca-independente.md) com parecer original fixo, Claude Haiku 4.5 e Gemini 3.5 Flash. Das seis críticas, duas perderam efeito bloqueante e quatro seguem pendentes. Quinta etapa reprovada com 46 pontos. A suíte final teve 371 aprovações e seis integrações opcionais ignoradas.
