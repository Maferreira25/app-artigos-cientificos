"""Script direto para gerar artigo sem depender do CLI typer."""
import asyncio
import logging
import sys
from pathlib import Path

# Configurar logging verboso
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)

TITULO = "As Recentes Alterações Legislativas no Enfrentamento da Violência Doméstica: Análise das Inovações da Lei Maria da Penha"
TEMA = "Violência doméstica, Lei Maria da Penha e inovações legislativas"
IDIOMA = "pt"
THRESHOLD = 85.0


async def main():
    from src.config import config
    from src.orchestrator import AcademicPipelineOrchestrator
    from src.exporter import AcademicExporter

    config.ensure_directories()

    print("\n" + "="*70)
    print("PIPELINE AUTÔNOMO DE ARTIGOS ACADÊMICOS")
    print("="*70)
    print(f"Título : {TITULO}")
    print(f"Tema   : {TEMA}")
    print(f"Idioma : {IDIOMA.upper()}")
    print(f"Limiar : {THRESHOLD}/100")
    print("="*70 + "\n")

    orchestrator = AcademicPipelineOrchestrator(threshold=THRESHOLD)
    
    print("[1/3] Iniciando orquestração com IA real (OpenRouter)...")
    state = await orchestrator.executar_pipeline_completo(
        titulo=TITULO,
        tema=TEMA,
        idioma=IDIOMA,
    )

    print("\n[2/3] Quality Gates — Resultado:")
    print("-"*60)
    for gate_name, parecer in state.pareceres_gates.items():
        status = parecer.status_decisao.value
        score = parecer.score_global
        icone = "✅" if status == "APROVADO" else ("⚠️" if "RESSALVAS" in status else "❌")
        print(f"  {icone} {gate_name}: {status} (score={score:.1f})")
    
    print(f"\n  Ciclos de refinamento: {state.ciclos_refinamento}")
    print(f"  Erros registrados    : {len(state.erros)}")
    if state.erros:
        for e in state.erros[-3:]:
            print(f"    ⚠ {e}")

    print("\n[3/3] Exportando artigo...")
    exporter = AcademicExporter(output_dir=Path("output"))
    paths = exporter.exportar_tudo(state)

    print("\n" + "="*70)
    print("ARTIGO GERADO COM SUCESSO")
    print("="*70)
    for fmt, path in paths.items():
        print(f"  {fmt.upper():6s}: {path}")
    print("="*70 + "\n")

    return state, paths


if __name__ == "__main__":
    asyncio.run(main())
