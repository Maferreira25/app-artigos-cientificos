# Domínio e Regras de Negócio — `app-artigos-cientificos`

> Gerado pelo **Detective** (Reversa) | Escala de confiança: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA

---

## 1. Glossário do Domínio

| Termo | Significado no Sistema | Confiança |
|---|---|---|
| **Quality Gate (1 a 6)** | Etapa eliminatória avaliada pelo `ChiefAcademicReviewer` antes de avançar o manuscrito | 🟢 CONFIRMADO |
| **Limiar (`threshold`)** | Nota mínima global (padrão `85.0/100`) para aprovar um Gate | 🟢 CONFIRMADO |
| **MCP (`JurisprudenciaIA`)** | Servidor remoto JSON-RPC 2.0 que fornece precedentes reais do STF/STJ, jurimetria e linhas do tempo | 🟢 CONFIRMADO |
| **Corpus RAG** | Repositório local em Markdown + YAML Frontmatter (`corpus/`) usado para grounding e auditoria anti-alucinação | 🟢 CONFIRMADO |
| **Vazamento (`Tool Leakage`)** | Presença residual de logs, marcadores de API (`[J1 - STF]`), ou ementas cruas no texto acadêmico final | 🟢 CONFIRMADO |
| **Banca Sintética** | Simulação adversarial (`DefenseValidatorAgent`) que confronta a tese com `analisar_tese_juridica` e verifica citações | 🟢 CONFIRMADO |
| **Dossiê da Banca** | Relatório Markdown/PDF/DOCX (`Dossie_Banca_Doutorado_*`) comparando notas pré e pós-intervenção no fluxo `improve` | 🟢 CONFIRMADO |

---

## 2. Regras de Negócio Extraídas

| ID | Regra | Localização no Código | Confiança |
|---|---|---|---|
| **RN-01** | `autorizacao_avanco` nunca pode ser `True` se `status_decisao == REJEITADO_EXIGE_REFATORACAO` ou se `score_global < 85.0` sem aprovação formal | `src/schemas.py:65-74` | 🟢 CONFIRMADO |
| **RN-02** | `APROVADO` exige `score_global >= 90.0` e zero diretrizes de refatoração; entre `threshold` e `89.99` resulta em `APROVADO_COM_RESSALVAS_MENORES` | `src/agents/chief_academic_reviewer.py:36-44` | 🟢 CONFIRMADO |
| **RN-03** | Cada seção no Gate 4 deve ter `>= 150` caracteres, zero termos proibidos de vazamento, `<= 15%` de linhas em bullets e iniciar pela Seção 1 (`Introdução`) | `src/agents/chief_academic_reviewer.py:175-209` | 🟢 CONFIRMADO |
| **RN-04** | Citações a processos (`REsp`, `AREsp`, `RE`, `ADI`, `ADC`, `ADPF`, `RMS`, `HC`) só passam no Gate 5 se existirem no `RagStore` ou em `state.precedentes_mcp` | `src/agents/defense_validator_agent.py:22-45` | 🟢 CONFIRMADO |
| **RN-05** | Gate 6 só homologa se todos os Gates 1–5 tiverem `autorizacao_avanco == True` e se o texto consolidado estiver livre de vazamentos | `src/agents/chief_academic_reviewer.py:260-291` | 🟢 CONFIRMADO |
| **RN-06** | Em erro MCP `-32602` ou ferramenta desconhecida, o cliente faz fallback automático para `pesquisar_jurisprudencia` | `src/mcp_client.py:61-69` | 🟢 CONFIRMADO |
| **RN-07** | Em erro HTTP `402` do OpenRouter (limite de créditos/tokens), `LlmClient` reduz `max_tokens` para `afford - 50` (piso `350`) e retenta | `src/llm.py:62-71` | 🟢 CONFIRMADO |
| **RN-08** | No fluxo `improve`, seções com menos de `50` caracteres (títulos isolados) são preservadas sem envio ao LLM | `src/improver.py:169-172` | 🟢 CONFIRMADO |
| **RN-09** | Ordenação canônica ABNT NBR 6022 força `1. Introdução` → `2. Marco/Referencial` → `3. Metodologia/Análise` → `4. Considerações/Conclusão` | `src/export_renderers/markdown_utils.py:34-51` | 🟢 CONFIRMADO |
| **RN-10** | Em Windows, se o arquivo `.pdf`/`.docx` alvo estiver bloqueado por leitor aberto, o exportador grava em `_abnt_justificado` ou `_atualizado` | `src/export_renderers/markdown_utils.py:18-31` | 🟢 CONFIRMADO |
| **RN-11** | O orquestrador executa até `max_gate_retries` (padrão `1`) retentativa guiada pelas diretrizes do Revisor antes de reprovar o pipeline | `src/orchestrator.py:55-96` | 🟢 CONFIRMADO |
| **RN-12** | Uploads web são restritos a `.md`, `.txt`, `.markdown`, `.docx`, `.pdf` e máximo de `25 MB` | `src/web.py:92-110` | 🟢 CONFIRMADO |

---

## 3. Decisões de Validação Humana (🟢 Confirmado na Revisão)
- 🟢 **Persistência de Jobs Web:** Como o sistema roda localmente, `JOBS_STORE` (`src/web_jobs.py`) deve evoluir para persistência em disco (SQLite/arquivo) com limpeza automática de jobs antigos (`questions.md#pergunta-5`).
- 🟢 **Autenticação na Interface Web:** Uso estritamente pessoal e local (`127.0.0.1`); a ausência de login/autenticação na interface FastAPI (`src/web.py`) é intencional e aceita (`questions.md#pergunta-6`).
