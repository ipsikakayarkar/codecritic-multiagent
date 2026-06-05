from pydantic import BaseModel
from typing import Literal


# ── Input: what Code Analyzer produces ──────────────────────────────────────

class FunctionAnalysis(BaseModel):
    name: str
    lines: list[int]
    complexity: str
    issues: list[str]

class Metrics(BaseModel):
    total_lines: int
    function_count: int
    max_nesting_depth: int
    comment_ratio: float = 0.0

class AnalysisReport(BaseModel):
    file: str
    language: str
    summary: str
    complexity_score: int
    functions: list[FunctionAnalysis]
    code_smells: list[str]
    patterns_detected: list[str] = []
    metrics: Metrics


# ── Output: what Bug Detector produces ──────────────────────────────────────

SeverityLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
BugCategory = Literal[
    "security",
    "runtime_error",
    "data_integrity",
    "maintainability",
    "performance",
    "concurrency",
]

class SourceEvidence(BaseModel):
    function: str | None = None
    lines: list[int] | None = None
    analyzer_flag: str

class Bug(BaseModel):
    id: str
    severity: SeverityLevel
    category: BugCategory
    title: str
    detail: str
    source_evidence: SourceEvidence

class BugReport(BaseModel):
    file: str
    language: str
    analyzed_by: str = "bug-detector-agent"
    total_bugs: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    bugs: list[Bug]
