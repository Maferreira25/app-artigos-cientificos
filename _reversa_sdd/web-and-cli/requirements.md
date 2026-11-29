# `web-and-cli`

> Contrato de requisitos da unit `web-and-cli` (`src/web.py`, `src/web_jobs.py`, `src/web_history.py`, `src/cli.py`, `src/static/index.html`). Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Visão Geral
Fornece as duas interfaces de interação com o usuário: linha de comando via Typer/Rich (`src/cli.py`) e aplicação web FastAPI + SPA HTML (`src/web.py`) com execução assíncrona de jobs e download de artefatos.

## Responsabilidades
- Expor comandos CLI `run`, `improve`, `web`, `corpus` e `test-mcp` garantindo inicialização de diretórios via `@app.callback()` (`src/cli.py`). 🟢
- Servir a SPA HTML e endpoints REST para geração, melhoria, status de jobs, histórico, preview e download (`src/web.py`). 🟢
- Gerenciar estado de jobs em execução e callbacks de progresso (`src/web_jobs.py`). 🟢
- Listar histórico de `output/` e garantir confinamento seguro contra path traversal (`src/web_history.py`). 🟢

## Regras de Negócio
- Uploads em `/api/improve` aceitam apenas `.md`, `.txt`, `.markdown`, `.docx`, `.pdf` até `25 MB`; texto colado exige `>= 30` caracteres. (`src/web.py:92-117`) 🟢
- `/api/preview/{filename}` e `/api/download/{filename}` confinam estritamente o caminho a `config.output_dir.resolve()`. (`src/web_history.py:13-24`) 🟢
- `/api/download/{filename}` compila `.pdf` ou `.docx` sob demanda a partir do `.md` correspondente caso ainda não exista. (`src/web.py:165-173`) 🟢

## Requisitos Funcionais

| ID | Requisito | Prioridade | Critério de Aceite |
|---|---|---|---|
| RF-01 | Iniciar geração/melhoria assíncrona retornando `job_id` e status `QUEUED` | Must | `POST /api/generate` e `POST /api/improve` retornam `job_id` válido |
| RF-02 | Consultar progresso em tempo real por Gate | Must | `GET /api/jobs/{job_id}` retorna `gates`, `logs` e `status` |
| RF-03 | Listar histórico e baixar `.md`/`.docx`/`.pdf` com proteção contra path traversal | Must | Tentativas com `..` retornam HTTP 400/404 |
| RF-04 | Executar pipeline e testes MCP pela CLI | Should | Comandos `run`, `improve`, `web`, `corpus`, `test-mcp` operacionais |

## Requisitos Não Funcionais

| Tipo | Requisito inferido | Evidência no código | Confiança |
|---|---|---|---|
| Segurança | Validação de extensão, limite 25 MB e confinamento `relative_to(out_root)` | `src/web.py:92-110`, `src/web_history.py:13-24` | 🟢 |
| Usabilidade | Escaping XSS (`escapeHtml`) e acessibilidade (`role="dialog"`, `aria-modal="true"`) na SPA | `src/static/index.html`, `tests/test_web_and_pdf.py:87-99` | 🟢 |

## Critérios de Aceitação

```gherkin
Dado um filename contendo "../.env" enviado para /api/download
Quando resolver_caminho_seguro_output validar o caminho
Então deve bloquear o acesso fora de output_dir com HTTPException 400 ou 404

Dado um upload vazio ou acima de 25 MB em POST /api/improve
Quando a requisição for processada
Então deve retornar HTTP 400 (vazio) ou HTTP 413 (excede 25 MB)
```

## Prioridade (MoSCoW)

| Requisito | MoSCoW | Justificativa |
|---|---|---|
| Endpoints `/api/generate`, `/api/improve`, `/api/jobs`, `/api/download` | Must | Fluxo completo da interface web |
| Proteção contra path traversal e validação de upload | Must | Segurança de filesystem local |
| Comandos CLI `run` e `improve` | Should | Alternativa em terminal |

## Rastreabilidade de Código

| Arquivo | Função / Classe | Cobertura |
|---|---|---|
| `src/web.py` | `app`, rotas REST e `_lifespan` | 🟢 |
| `src/web_jobs.py` | `JOBS_STORE`, `GeneratePaperRequest`, `executar_job_*` | 🟢 |
| `src/web_history.py` | `resolver_caminho_seguro_output`, `listar_historico_output` | 🟢 |
| `src/cli.py` | `app` (Typer) | 🟢 |
