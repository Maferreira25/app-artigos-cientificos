# Diagrama C4 — Componentes (Nível 3)

```mermaid
flowchart LR
    ORCH["AcademicPipelineOrchestrator"] --> REV["ChiefAcademicReviewer\n(Gates 1-6)"]
    ORCH --> EP["EpistemicAgent\n(Gate 1)"]
    ORCH --> LIT["LiteratureReviewAgent\n(Gate 2)"]
    ORCH --> MET["MethodologyAgent\n(Gate 3)"]
    ORCH --> WRI["SectionalWriterAgent\n(Gate 4)"]
    ORCH --> DEF["DefenseValidatorAgent\n(Gate 5)"]
    EP --> MCP["JurisprudenciaMcpClient"]
    LIT --> MCP
    LIT --> WEB["AcademicWebResearcher"]
    LIT --> RAG["RagStore"]
    MET --> MCP
    MET --> SAN["Sanitizer"]
    WRI --> SAN
    DEF --> RAG
    DEF --> MCP
```
