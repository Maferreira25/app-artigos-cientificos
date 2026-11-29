# Perguntas para Validação — app-artigos-cientificos

> Gerado pelo Revisor em 2026-11-28
> Todas as 6 perguntas foram respondidas por Maferreira via chat.

---

## Pergunta 1

**Contexto:** Módulo `agents` — `ChiefAcademicReviewer` em `src/agents/chief_academic_reviewer.py`
**Spec afetada:** [`_reversa_sdd/agents/design.md`], [`_reversa_sdd/agents/tasks.md`]
**Pergunta:** As rubricas de pontuação dos Quality Gates 1–6 atribuem notas fixas binárias (aprovado vs. reprovado). Essa modelagem é intencional para garantir determinismo ou deve evoluir para uma rubrica contínua baseada em avaliação semântica?
**Impacto:** Se for intencional, o comportamento atual passa a constar como 🟢 regra de negócio; se precisar evoluir, entra como requisito de refatoração nas specs.

✅ Respondida
**Resposta:** Aplicar notas contínuas; se ficar abaixo de `85.0` (8,5), devolver para as 6 etapas melhorarem incrementalmente (sem refazer do zero).

---

## Pergunta 2

**Contexto:** Módulo `pipeline-core` — `AcademicPaperImprover.aprimorar_paper` em `src/improver.py:128-136`
**Spec afetada:** [`_reversa_sdd/pipeline-core/design.md`], [`_reversa_sdd/pipeline-core/tasks.md`]
**Pergunta:** O método registra o precedente fixo `REsp 1.845.234/SP` e menciona um endpoint fixo no Dossiê mesmo quando o MCP falha ou está offline. Esse precedente deve ser removido quando o MCP retornar precedentes reais, ou deve ser substituído pelo catálogo `domain_fallbacks.py`?
**Impacto:** Define se a spec deve exigir a remoção desse hardcode ou documentá-lo como fallback temporário.

✅ Respondida
**Resposta:** Esse precedente fixo é apenas um resquício de teste/protótipo e deve ser removido quando o MCP responder com precedentes reais.

---

## Pergunta 3

**Contexto:** Módulo `clients-and-rag` — `RagStore.verificar_citacao_no_corpus` em `src/rag_store.py:98-102`
**Spec afetada:** [`_reversa_sdd/clients-and-rag/tasks.md`]
**Pergunta:** A busca sequencial em todos os arquivos `.md` de `corpus/` atende ao volume esperado do projeto, ou há previsão de crescimento para milhares de documentos exigindo cache/índice em memória?
**Impacto:** Se o volume for pequeno/moderado, a spec marca o O(N) como aceito 🟢; caso contrário, define requisito não funcional de indexação.

✅ Respondida
**Resposta:** O acervo não deve usar banco local na máquina; deve ser definido usando **Supabase Storage** (`SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY`) e **Qdrant Cloud** (`QDRANT_URL` / `QDRANT_API_KEY`) como vector store RAG. Credenciais fornecidas pelo stakeholder para configuração no `.env` durante o ciclo forward.

---

## Pergunta 4

**Contexto:** Módulo `export-and-import` — `PdfRenderer` fallback nativo em `src/export_renderers/pdf_renderer.py:66,79`
**Spec afetada:** [`_reversa_sdd/export-and-import/tasks.md`]
**Pergunta:** O motor PDF 1.4 nativo (usado quando ReportLab e Pandoc/LaTeX não estão disponíveis) codifica em `cp1252` (`WinAnsiEncoding`). Ele precisa suportar caracteres Unicode fora do `cp1252` (como símbolos matemáticos/gregos) ou o suporte a português/latim (`cp1252`) é suficiente como fallback?
**Impacto:** Define se a limitação a `cp1252` é aceita como regra de fallback 🟢 ou se exige evolução para fontes TrueType embutidas.

✅ Respondida
**Resposta:** O sistema rodará localmente (portátil entre notebooks com todas as bibliotecas instaladas localmente) e deve suportar geração de artigos em **Português e Espanhol** (caracteres latinos atendidos por `cp1252` e renderizadores locais).

---

## Pergunta 5

**Contexto:** Módulo `web-and-cli` — `JOBS_STORE` em `src/web_jobs.py:17`
**Spec afetada:** [`_reversa_sdd/web-and-cli/design.md`], [`_reversa_sdd/web-and-cli/tasks.md`]
**Pergunta:** O `JOBS_STORE` mantém jobs apenas em memória, sem TTL nem persistência em disco. Para o uso pretendido, isso é suficiente ou é necessário definir política de retenção/limpeza e persistência (ex: SQLite/arquivo)?
**Impacto:** Define se a volatilidade em memória é um comportamento aceito 🟢 ou uma lacuna a corrigir na arquitetura web.

✅ Respondida
**Resposta:** Como o sistema rodará localmente, deve guardar os jobs em disco (ex.: SQLite/arquivo) e limpar jobs antigos automaticamente.

---

## Pergunta 6

**Contexto:** Módulo `web-and-cli` — `src/web.py`
**Spec afetada:** [`_reversa_sdd/web-and-cli/design.md`], [`_reversa_sdd/domain.md`]
**Pergunta:** A interface web FastAPI não possui autenticação HTTP. O sistema continuará sendo executado exclusivamente em ambiente local (`127.0.0.1`) ou há planos de exposição em rede/multi-usuário que exijam login/token?
**Impacto:** Define se a ausência de autenticação é uma restrição intencional de escopo local 🟢 ou um requisito de segurança pendente.

✅ Respondida
**Resposta:** Uso estritamente pessoal e local.
