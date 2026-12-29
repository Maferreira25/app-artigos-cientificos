# Plano para superar o artigo de Marisya em qualidade científica

24/12/2026 · Git main · Planejamento 002-qualidade-cientifica · [Escopo](spec.md)

## Resultado esperado

Produzir um artigo jurídico em que um parecerista consiga verificar a tese, reproduzir os resultados alegados e aplicar os critérios propostos a um caso novo. O piloto compara três textos anonimizados, o DOCX original, o ODT de Marisya e a nova versão. Meta proposta de 8,5/10 ou mais, vantagem mínima de 0,5 sobre Marisya na mesma rodada e nenhum erro crítico. O [protocolo](quickstart.md) fixa os critérios antes da geração.

O primeiro investimento deve impedir declarações de pesquisa sem prova. O diferencial científico virá de responder a uma questão jurídica delimitada e demonstrar onde a solução proposta muda a análise de um caso.

## Artigo piloto

**Título de trabalho** — Medidas protetivas autônomas e devido processo legal na Lei Maria da Penha. Critérios para concessão, execução e revisão da monitoração eletrônica.

**Pergunta** — Quais fundamentos justificam impor, deixar de impor, manter ou rever a monitoração diante de risco atual, contraditório diferido e limitações operacionais?

**Hipótese a testar** — A distinção entre risco que justifica proteção, adequação da tecnologia e condições concretas de execução permite decisões mais bem fundamentadas. A hipótese perde força se o modelo apenas repetir a legislação, ignorar exceções vinculantes ou produzir a mesma justificativa para situações materialmente diferentes. Efeito sobre revitimização exige evidência própria adequada.

**Contribuição a demonstrar** — Construir uma matriz de decisão e confrontá-la com soluções já existentes. Se a literatura já fizer o mesmo, reformular a questão antes de escrever. O quadro abaixo especifica o que pesquisar e deixa aberta a conclusão jurídica.

| Caso hipotético | Variação controlada | O que o artigo precisa resolver |
|---|---|---|
| A e B | Mesmo risco, município sede de comarca ou fora da sede | Competência, intervenção urgente, prazo e controle posterior |
| C e D | Mesmo contexto, com ou sem descumprimento anterior | Diferença entre prioridade, imposição e afastamento motivado da medida |
| E e F | Mesmo risco, equipamento disponível ou indisponível | Proteção imediata possível, limites da resposta estatal e prova da insuficiência |
| G e H | Mesma medida, risco persistente ou alteração documentada | Quem participa da revisão, quais fatos importam e como fundamentar a decisão |

Cada resposta deve distinguir comando expresso, interpretação jurisprudencial, posição doutrinária e proposta autoral. Incluir um caso difícil em que a matriz precise ser revista. Casos hipotéticos não entram na amostra empírica.

### Roteiro editorial

1. Formular a lacuna, a hipótese e a objeção mais forte. Delimitar o que o artigo não pretende provar.
2. Documentar bases, consultas, data de corte, seleção, exclusões e limitações. Distinguir literatura empírica externa de dados próprios.
3. Reconstruir a evolução normativa pertinente e verificar em fontes primárias os arts. 12-D, 19 e 22 da Lei Maria da Penha, as Leis 14.550/2023, 15.125/2025 e 15.383/2026 e o Tema 1.249 do STJ. Atualizar antes da redação. Se abordar execução cível, conferir também a Lei 15.412/2026.
4. Confrontar proteção insuficiente e excesso, tutela inibitória e garantias processuais. Citar passagens verificadas de correntes divergentes. Explicar por que uma objeção procede ou falha.
5. Aplicar a matriz aos casos, explicitar custos e limites somente com fontes adequadas. Separar disponibilidade do dispositivo, resposta operacional e desfecho para a mulher.
6. Concluir com resposta, contribuição incremental e limites. Redigir resumo e abstract por último. Fiança, retratação e vicaricídio ficam como testes de precisão do sistema, salvo pertinência demonstrada ao recorte.

## Execução priorizada

Estimativas em dias úteis de uma pessoa, sujeitas ao acesso às fontes e à complexidade das integrações. Reservar revisão jurídica independente nos marcos 2, 3 e 5.

| Ordem | Esforço | Trabalho e responsáveis sugeridos | Critério de saída |
|---|---:|---|---|
| 0 · Reproduzir | 1–2 | Engenharia e editor preservam originais, registram configuração, versões, consultas, custo e tempo. Criam casos de teste mínimos a partir dos erros do parecer. | Há um teste que reproduz cada defeito crítico ou registro explícito de que ele já foi corrigido na árvore atual. |
| 1 · Integridade do método | 3–5 | Engenharia separa amostras, indicadores externos e pesquisa documental. Propaga o método comprovado a todas as seções e à tradução. | Coleta vazia não produz alegações empíricas. N e cálculos próprios são reproduzíveis. |
| 2 · Prova jurídica e bibliográfica | 4–6 | Pesquisa jurídica e engenharia vinculam cada afirmação decisiva ao trecho original e validam exceções, vigência, autoria e escopo. | Todas as proposições decisivas têm suporte conferido. Nenhuma citação órfã ou ambígua. |
| 3 · Contribuição e redação | 3–5 | Editor e pesquisador elaboram quadro do estado da arte, objeções, matriz e casos. A banca tenta refutar a tese sem consultar a justificativa do redator. | Cada seção responde a uma pergunta distinta. O parecer identifica o ganho frente à literatura e um limite real. |
| 4 · Entrega | 2–3 | Engenharia valida identidade, títulos, referências e conteúdo depois da renderização. Editor confere visualmente a versão de submissão. | DOCX e demais formatos solicitados mantêm a mesma tese, números e referências da versão homologada. |
| 5 · Piloto | 2–3 | Coordenação congela protocolo, gera o piloto, registra tentativas e organiza avaliação cega. | Relatório com notas individuais, divergências, falhas, custo e decisão de liberar ou revisar. |

Total estimado de 15 a 24 dias úteis, além da espera por fontes e pareceristas. Os marcos 1 e 2 precedem a redação definitiva. Se o piloto falhar, corrigir a etapa responsável e repetir a avaliação com identificação de nova versão. Preservar resultados negativos.

## Contexto técnico e integração

Manter Python 3.11+, Pydantic v2, clientes MCP, armazenamento local em Markdown/YAML, fluxo de estados atual, CLI, painel web e pytest. Não há necessidade de novo banco, serviço ou migração de orquestrador para executar o piloto. [Diagnóstico](research.md) · [Modelo de dados](data-model.md) · [Relatório de saída](contracts/parecer.md).

| Etapa constitucional | Mudança proposta no projeto |
|---|---|
| 1 · Epistêmica | src/agents/epistemic_agent.py e research_advisor.py devem confrontar a lacuna com trabalhos próximos, apontar o que mudaria a conclusão e devolver temas excessivamente amplos. |
| 2 · Bibliográfica | src/agents/literature_review_agent.py, src/evidence.py e src/planalto_client.py devem preservar o histórico da busca, seleção e exclusões, posições doutrinárias e versões oficiais. Julgados via JurisprudênciaIA MCP com metadados locais. Trecho de buscador é pista para recuperação. |
| 3 · Metodológica | src/agents/methodology_agent.py, src/empirical_researcher.py, src/mcp_datajud.py e src/schemas.py devem preservar origens distintas e métricas recomputáveis. Sem amostra própria, admitir método documental se compatível com a pergunta. Se o objetivo exigir mensuração, interromper e explicar o que falta. |
| 4 · Redação | src/agents/sectional_writer_agent.py deve receber pergunta, fontes, objeção e entrega por seção. Consolidar subtítulos repetidos, comparar argumentos e manter apenas parágrafos que acrescentem fundamento, prova, objeção ou consequência. |
| 5 · Banca | src/agents/defense_validator_agent.py deve resolver citações narrativas e parentéticas por obra, cotejar afirmações e fontes, testar exceções e registrar consultas reais. Divergências relevantes seguem para revisão humana. |
| 6 · Homologação | src/agents/chief_academic_reviewer.py e src/orchestrator.py devem bloquear erros críticos independentemente da média. src/exporter.py e src/export_validation.py devem conferir o arquivo temporário antes da liberação. Revalidar após revisão, tradução e reexportação. |

### Governança e riscos

Manter mínimo de 85/100 nas seis etapas, aprovação formal pelo supervisor, trilha local, verificação cruzada na banca e perfis editoriais ABNT/APA. Remover bônus automáticos de extensão como substituto de rigor. O controle de formato deve respeitar o periódico escolhido e preservar a cadeia de compilação prevista pelo projeto. Registrar as implementações futuras em docs/memoria.md.

Antes do desenho, os principais riscos eram aprovação sem corpus, confiança excessiva em autor-data e falhas introduzidas na exportação. Após o desenho, cada risco tem verificação e devolutiva previstas. A conformidade operacional ainda deve ser testada. Integração indisponível gera pendência ou redução explícita de escopo compatível com a pergunta. Evitar repetição automática sem insumo novo. Conservar o limite de tentativas e enviar instruções de correção à etapa que originou o defeito.

## Primeira entrega verificável

Executar os testes de coleta vazia, dicionário sem registros e citação de ano errado antes de alterar prompts. Em seguida, gerar um rascunho documental sem chamadas externas com fontes locais de teste. Inspecionar se método, resultados e resumo concordam e se falhas aparecem no parecer. Só então avançar para a matriz jurídica e a geração real.