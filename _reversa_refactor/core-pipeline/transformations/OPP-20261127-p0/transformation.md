---
schema_version: 1
id: OPP-20261127-p0
verb: standardize
state: applied
safety_net:
  kind: existing
  green_before: true
  green_after: true
preservation:
  method: tests
  evidence:
    - safety-net/pytest-after.txt
change_set:
  - chg: CHG-001
    file: pyproject.toml, src/config.py, src/cli.py, src/web.py, src/agents/epistemic_agent.py, src/rag_store.py, src/web_researcher.py, src/importer.py, src/orchestrator.py, src/improver.py, tests/test_epistemic_agent_and_config.py
    purpose: "Aplicação da Fase P0 (pytest pythonpath, remoção de efeitos colaterais no import, correção do EpistemicAgent e logging estruturado)"
approval:
  by: user
  at: "2026-11-27T22:12:29-03:00"
reversible_via:
  - CHG-001.diff
---

Fase P0 aplicada e validada com `pytest -q` (49 testes passando em 17.89s).
