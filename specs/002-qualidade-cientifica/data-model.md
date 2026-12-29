# Dados propostos para a auditoria

Estender DocumentoAcademicoState em src/schemas.py com modelos Pydantic v2 opcionais na leitura de históricos. Na reavaliação, campo ausente significa pendente. Salvar no diretório local da execução em Markdown com cabeçalho YAML e identificadores estáveis. Evitar nomes pessoais de vítimas e dados sigilosos.

| Entidade | Campos mínimos e regras |
|---|---|
| Pesquisa | id, versão, problema, hipótese, recorte, data de corte, método solicitado, método executado, justificativa, bases, consultas, exclusões e limitações. |
| Fonte | id, tipo, autores, ano, título, URL ou chave local, data da consulta, versão, localizador e estado. Norma exige dispositivo e vigência. Julgado exige tribunal, processo, relator, data, tema quando houver, origem MCP e arquivo local. |
| Amostra | id, pesquisa, origem, consulta, intervalo, unidade, filtros, registros encontrados, duplicados, exclusões, ids incluídos e N. N deve coincidir com o total de ids únicos elegíveis. Conservar razões de exclusão. |
| Resultado | id, tipo próprio ou secundário, indicador, população, período, unidade, numerador, denominador quando aplicável, regra de cálculo, valor, fonte e amostra se próprio. Registrar arredondamento. |
| Proposição | id, seção, trecho, classe, centralidade, referências com localizador, resultados associados, ressalvas e estado. Separar texto normativo, leitura judicial, inferência e proposta do autor. |
| Contribuição | questão, conhecimento anterior, lacuna, incremento, objeção mais forte, resposta, casos contrastantes, condição de revisão e limites. Relacionar proposições por id. |
| Parecer | versão do artefato, etapa, critério, cobertura, nota, falhas, evidências, correção pedida e decisão. Preservar tentativas anteriores. |

Fonte descoberta → recuperada → identidade conferida → conteúdo conferido para a proposição. A validação de conteúdo é por vínculo. Uma obra pode sustentar uma proposição e contradizer outra.

Execução em pesquisa → método definido → redação → revisão → renderização temporária → homologação. Qualquer etapa pode retornar pendência. Alterações de fonte, texto ou arquivo invalidam os pareceres dependentes. A revalidação deve ocorrer antes de nova liberação.