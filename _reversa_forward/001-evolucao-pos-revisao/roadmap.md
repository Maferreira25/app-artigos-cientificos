# Roadmap: Evolução Pós-Revisão (Qualidade Contínua, Acervo em Nuvem, Bilíngue PT/ES e Persistência Local)

> Identificador: `001-evolucao-pos-revisao`
> Data: `2026-11-28`
> Requirements: `_reversa_forward/001-evolucao-pos-revisao/requirements.md`
> Confidência: 🟢 CONFIRMADO, 🟡 INFERIDO, 🔴 LACUNA

## 1. Resumo da abordagem

A evolução atua como um delta cirúrgico sobre os cinco módulos extraídos em `_reversa_sdd/`. No `agents` (`ChiefAcademicReviewer`), substituímos as notas fixas binárias por rubrica contínua (`0.0–100.0`) e no `pipeline-core` (`AcademicPipelineOrchestrator`) adicionamos um loop de melhoria incremental (até `3` ciclos) quando o score ficar abaixo de `85.0`, além de remover o precedente fixo `REsp 1.845.234/SP` em `AcademicPaperImprover` quando o MCP retornar precedentes reais. No `clients-and-rag` (`RagStore` e `PipelineConfig`), substituímos a persistência local em `corpus/` por armazenamento remoto no **Supabase Storage** + busca vetorial no **Qdrant Cloud** (sem banco local). No `agents` / `export-and-import` / `web-and-cli`, adicionamos `idioma` (`pt`/`es`), opção de tradução PT↔ES, e persistência de `JOBS_STORE` em SQLite local com retenção automática dos últimos `50` jobs.

## 2. Princípios aplicados

> Nenhum arquivo `.reversa/principles.md` está ativo no projeto; aplicam-se as invariantes confirmadas de `_reversa_sdd/domain.md` (anti-alucinação no Gate 5, limiar `85.0`, proteção contra path traversal e uso estritamente local).

| Princípio / Invariante | Como a feature se relaciona | Status |
|---|---|---|
| Anti-alucinação jurisprudencial (`RN-04`) | Mantida; auditoria de citações passa a consultar o acervo remoto (Supabase + Qdrant) | respeita |
| Limiar de qualidade `85.0` (`RN-01`, `RN-02`) | Reforçada com pontuação contínua e até 3 ciclos de melhoria incremental | respeita |
| Uso estritamente local (`127.0.0.1`) | Mantido; sem autenticação HTTP e com dependências portáteis | respeita |

## 3. Decisões técnicas

| ID | Decisão | Justificativa | Alternativas descartadas | Confidência |
|----|---------|----------------|--------------------------|-------------|
| D-01 | Rubrica contínua híbrida (métricas estruturais + densidade semântica/LLM com fallback determinístico) em `ChiefAcademicReviewer` | Garante variação contínua `0.0–100.0` e mantém funcionamento offline sem LLM | Manter notas fixas binárias; depender 100% de LLM sem fallback | 🟢 |
| D-02 | Loop global de melhoria incremental (máx. `3` ciclos) no `AcademicPipelineOrchestrator` preservando `DocumentoAcademicoState` | Atende ao requisito de não refazer do zero quando `< 85.0` e evita loop infinito | Recriar o estado do zero a cada reprovação; retries ilimitados | 🟢 |
| D-03 | Remover `REsp 1.845.234/SP` em `AcademicPaperImprover` quando `precedentes_mcp_raw` trouxer resultados reais; usar `domain_fallbacks.py` apenas em falha offline | Elimina dado artificial de protótipo mantendo resiliência offline | Manter hardcode fixo; falhar sem fallback quando offline | 🟢 |
| D-04 | Migrar `RagStore` para **Supabase Storage** (objetos `.md`) + **Qdrant Cloud** (vetores/payloads) via HTTP (`httpx`) ou SDKs leves, configurados em `.env` | Atende à regra de zero banco local usando as credenciais fornecidas | Persistência em `corpus/` local; banco SQLite vetorial local | 🟢 |
| D-05 | Suporte a `idioma` (`pt` \| `es`) em `DocumentoAcademicoState`, prompts dos agentes, rótulos ABNT e rota `/api/translate` | Atende ao seletor de idioma e tradução PT↔ES com `cp1252`/UTF-8 íntegros | Tradução apenas pós-exportação; detecção implícita sem seletor | 🟢 |
| D-06 | Persistir `JOBS_STORE` em SQLite local (`data/jobs.db` ou `output/jobs.db`) via `sqlite3` padrão do Python com poda automática para os últimos `50` jobs | Zero dependência externa, portátil entre notebooks e sobrevive a reinícios | Dicionário em memória; JSON único com lock manual | 🟢 |

## 4. Premissas

> Nenhuma premissa aberta: todas as `[DÚVIDA]` foram resolvidas em `/reversa-clarify`.

## 5. Delta arquitetural

| Componente | Arquivo de origem no legado | Tipo de mudança | Resumo |
|---|---|---|---|
| `agents` (`ChiefAcademicReviewer`) | `_reversa_sdd/agents/design.md` | regra-alterada | Pontuação contínua `0.0–100.0` nos Gates 1–6 |
| `agents` (Especialistas + `SectionalWriterAgent`) | `_reversa_sdd/agents/design.md` | contrato-alterado | Suporte a `idioma` (`pt`/`es`) e melhoria incremental orientada por diretrizes |
| `pipeline-core` (`AcademicPipelineOrchestrator`) | `_reversa_sdd/pipeline-core/design.md` | regra-alterada | Ciclo de melhoria incremental (máx. 3x) se score `< 85.0` |
| `pipeline-core` (`AcademicPaperImprover`) | `_reversa_sdd/pipeline-core/design.md` | regra-alterada | Remoção do hardcode `REsp 1.845.234/SP` quando MCP responder |
| `pipeline-core` (`DocumentoAcademicoState`, `PipelineConfig`) | `_reversa_sdd/pipeline-core/design.md` | contrato-alterado | Campo `idioma` (`pt`/`es`) e variáveis `SUPABASE_*`, `QDRANT_*`, `MAX_JOB_HISTORY=50` |
| `clients-and-rag` (`RagStore`) | `_reversa_sdd/clients-and-rag/design.md` | contrato-alterado | Backend remoto Supabase Storage + Qdrant Cloud sem armazenamento local |
| `export-and-import` (`AcademicExporter`, `markdown_utils`) | `_reversa_sdd/export-and-import/design.md` | regra-alterada | Títulos pré-textuais/seções e tradução compatíveis com PT e ES |
| `web-and-cli` (`web.py`, `web_jobs.py`, `cli.py`, `index.html`) | `_reversa_sdd/web-and-cli/design.md` | contrato-alterado | Persistência SQLite de jobs (máx. 50), seletor `pt`/`es` e endpoint `/api/translate` |

## 6. Delta no modelo de dados

- Resumo das mudanças: Adição de `idioma` (`pt` | `es`) em `DocumentoAcademicoState` e `GeneratePaperRequest`; variáveis de ambiente `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `QDRANT_URL`, `QDRANT_API_KEY` em `PipelineConfig`; tabela SQLite `jobs` para persistência local com poda para os últimos 50 registros; coleção Qdrant + bucket Supabase para o acervo RAG.
- Detalhe completo em: `_reversa_forward/001-evolucao-pos-revisao/data-delta.md`

## 7. Delta de contratos externos

| Contrato | Tipo | Arquivo de detalhe |
|---|---|---|
| API Web Local (`web.py`) | HTTP | `_reversa_forward/001-evolucao-pos-revisao/interfaces/web-api-delta.md` |

## 8. Plano de migração

1. Configurar `.env` local (e atualizar `.env.example` sem segredos) com `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`.
2. Atualizar `pyproject.toml` caso novos clientes/dependências portáteis sejam adicionados (ou usar `httpx` já presente para Supabase REST + Qdrant REST).
3. Na primeira execução com Qdrant/Supabase, garantir criação idempotente da coleção no Qdrant e do bucket no Supabase Storage (sem migrar banco local, pois não haverá banco local).
4. Inicializar o arquivo SQLite local de jobs automaticamente no `ensure_directories()` / startup da aplicação.

## 9. Riscos e mitigações

| Risco | Impacto | Probabilidade | Mitigação |
|---|---|---|---|
| Indisponibilidade de rede ao acessar Supabase/Qdrant em ambiente local | alto | médio | Mensagem de erro explícita na configuração/conexão e mocks em testes automatizados (`httpx.MockTransport`) |
| Custo de tokens LLM no loop de até 3 ciclos de melhoria incremental | médio | médio | Limite rígido de `3` ciclos e reaproveitamento do estado existente (refinar apenas seções apontadas em `diretrizes_refatoracao`) |
| Quebra de layout/acentuação na exportação PDF em Espanhol (`ñ`, `¿`, `¡`) | médio | baixo | Garantir encoding `cp1252` no fallback nativo e UTF-8 no ReportLab/Pandoc, validado por testes automatizados |

## 10. Critério de pronto

- [ ] Todas as ações do `actions.md` marcadas `[X]`
- [ ] Suíte `pytest` existente + novos testes passando 100%
- [ ] `cross-check.md` (se executado) sem CRITICAL nem HIGH
- [ ] `regression-watch.md` gerado
- [ ] Re-extração reversa ou `/reversa-sync` executado

## 11. Histórico de alterações

| Data | Alteração | Autor |
|---|---|---|
| 2026-11-28 | Versão inicial gerada por `/reversa-plan` | reversa |
