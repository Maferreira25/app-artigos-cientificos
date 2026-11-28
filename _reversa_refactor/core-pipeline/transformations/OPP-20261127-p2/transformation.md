---
schema_version: 1
id: OPP-20261127-p2
verb: decouple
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
  - chg: CHG-003
    file: src/domain_fallbacks.py, src/export_renderers/markdown_utils.py, src/agents/literature_review_agent.py, src/agents/defense_validator_agent.py, src/orchestrator.py, src/improver.py, tests/test_p2_refactors.py
    purpose: "Isolamento de fallbacks temáticos, remoção de whitelist fixa, retry guiado nos Gates e logs com modelos reais"
approval:
  by: user
  at: "2026-11-27T22:45:26-03:00"
reversible_via:
  - CHG-003.diff
---

Fase P2 aplicada e validada com `pytest -q` (52 testes passando em 15.93s).
