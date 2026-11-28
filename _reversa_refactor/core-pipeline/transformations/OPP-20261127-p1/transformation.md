---
schema_version: 1
id: OPP-20261127-p1
verb: modularize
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
  - chg: CHG-002
    file: src/utils/tex_env.py, src/export_renderers/*, src/exporter.py, src/importer.py, src/web_jobs.py, src/web_history.py, src/web.py
    purpose: "Desacoplamento TeX env, modularização de exporter.py e extração de jobs/histórico de web.py"
approval:
  by: user
  at: "2026-11-27T22:22:15-03:00"
reversible_via:
  - CHG-002.diff
---

Fase P1 aplicada e validada com `pytest -q` (49 testes passando em 14.61s).
