# Contrato de saída proposto

Manter os comandos, estados de falha existentes e respostas anteriores da CLI e do painel web. Acrescentar relatório local parecer-cientifico.md por execução e um campo opcional com seu caminho relativo nos resultados. Não criar serviço externo.

O relatório identifica execução, versão, estado, métodos solicitado e aplicado, justificativa, seis pareceres, cobertura por tipo (itens validados sobre itens detectados), limitações, caminho do manuscrito e pendências. Cada pendência informa código, etapa, gravidade, seção, trecho, fonte, motivo e ação de correção. Um denominador zero fica como não aplicável com justificativa ou pendente quando falta cobertura obrigatória.

| Código | Comportamento esperado |
|---|---|
| MET-01 | Jurimetria obrigatória sem corpus reproduzível impede a etapa 3. Em modo automático registrar a adoção documental quando cabível. |
| FON-01 | Obra ambígua, ano divergente ou citação sem fonte exige correção antes da liberação. |
| JUR-01 | Ausência de fonte primária decisiva, vigência incompatível ou exceção omitida bloqueia a conclusão afetada. |
| DAD-01 | Indicador sem suporte, base trocada ou cálculo irreplicável exige remoção ou recomputação. |
| ARG-01 | Contribuição indistinguível da literatura ou objeção não enfrentada devolve o capítulo ao redator. |
| EXP-01 | Identidade fictícia, referências perdidas ou arquivo divergente impedem a entrega como versão final. |

Exemplo de devolutiva ao pesquisador — FON-01, seção 2.3, “Oliveira (2023)”. Há duas obras de 2025 no corpus. Recuperar e conferir a obra de 2023 ou retirar a afirmação. Não modificar automaticamente o ano.

A banca só pode anunciar consulta externa com registro de origem, data e resultado. Falha de serviço gera pendência explícita. A versão bloqueada permanece identificada como rascunho, sem indicação de aprovação.