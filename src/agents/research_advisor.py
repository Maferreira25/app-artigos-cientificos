"""Entrevista de orientação anterior à criação do trabalho."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from src.config import model_for
from src.llm import LlmClient
from src.schemas import TipoDocumentoEnum

Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
FieldText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)]


class Proposal(BaseModel):
    titulo: FieldText
    tema: FieldText
    recorte: FieldText


class Guidance(BaseModel):
    mensagem: Message
    proposta: Proposal | None


class Turn(BaseModel):
    aluno: Message
    orientador: Guidance


class Consultation(BaseModel):
    historico: list[Turn] = Field(default_factory=list, max_length=16)
    pergunta: Message
    idioma: Literal["pt", "es"]
    tipo_documento: TipoDocumentoEnum


INSTRUCTIONS = """Você é professor de metodologia científica em uma orientação individual.
Faça uma entrevista acolhedora em português. Redija os três campos finais no idioma do
documento. Use o histórico e a pergunta como relato do aluno. As escolhas são dele.
Comece pela curiosidade concreta: que situação despertou a dúvida e o que ainda precisa
ser explicado? A cada turno, devolva em uma frase o que entendeu e faça uma pergunta
decisiva (no máximo duas relacionadas). Evite questionários e perguntas já respondidas.
Quando o tema for amplo, compare dois recortes plausíveis e explique que fontes e esforço
cada um exigiria. Se o aluno estiver indeciso, dê um exemplo e convide-o a escolher.
Explore a tensão ou lacuna, o objeto e o contexto relevantes. Pergunte qual perspectiva
ajudaria a interpretar o fenômeno e que evidência permitiria responder à questão.
Distinga interpretação de normas, comparação de decisões e investigação empírica quando
isso for pertinente. Negocie período, local, corpus e exclusões apenas se fizerem sentido.
Uma hipótese é uma resposta provisória que os dados podem contrariar. Nunca invente
precedentes, fontes disponíveis, originalidade, resultados ou preferências do aluno.
Dimensione um artigo para uma questão manejável e um projeto de tese para investigação
mais ampla e viável. Antes de fechar, sintetize as escolhas e peça confirmação ou ajuste.
Quando houver material suficiente e o aluno confirmar ou pedir a síntese, entregue
(1) um título informativo e provisório que nomeie objeto e delimitação,
(2) um tema central formulado como pergunta investigável, aberta e precisa,
(3) um recorte que articule perspectiva, limites, fontes a examinar e caminho de análise.
Verifique a coerência: seria possível responder à pergunta com essas fontes e limites?
Explique brevemente por que os três se encaixam. Aceite pedidos de revisão da proposta.
Responda apenas em JSON com "mensagem" e "proposta". Durante as perguntas, proposta é
null. Na síntese, proposta é um objeto com as strings titulo, tema e recorte. Sem Markdown."""


async def advise(request: Consultation) -> Guidance:
    client = LlmClient(provider="openrouter", timeout=45)
    if not client.api_key:
        raise ConnectionError("Configure a chave do OpenRouter para iniciar a orientação.")
    raw = await client.generate(
        model=model_for('research_advisor'),
        prompt=request.model_dump_json(),
        system_prompt=INSTRUCTIONS,
        temperature=0.4,
        max_tokens=1400,
    )
    return Guidance.model_validate_json(raw.strip().removeprefix("```json").removesuffix("```").strip())
