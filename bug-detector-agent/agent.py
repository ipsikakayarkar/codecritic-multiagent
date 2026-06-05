"""
Bug Detector Agent
Stage 2 of the Code Review Pipeline.

Receives a Code Analyzer AnalysisReport (JSON) and applies judgment:
severity, risk classification, and real-world consequence descriptions.

Loop: Perceive → Reason → Act → Observe → Repeat (with self-correction on invalid output)
"""

import json
import os
import sys
import anthropic
from pydantic import ValidationError
from dotenv import load_dotenv

load_dotenv()  # loads ANTHROPIC_API_KEY from .env if present

from models import AnalysisReport, BugReport
from prompts import SYSTEM_PROMPT, CORRECTION_PROMPT


class AgentError(Exception):
    pass


def _call_llm(client: anthropic.Anthropic, user_message: str) -> str:
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )
    return message.content[0].text


def _call_llm_with_correction(
    client: anthropic.Anthropic, original_message: str, previous_output: str, error: str
) -> str:
    correction = CORRECTION_PROMPT.format(error=error, previous_output=previous_output)
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": original_message},
            {"role": "assistant", "content": previous_output},
            {"role": "user", "content": correction},
        ],
    )
    return message.content[0].text


def detect_bugs(analysis_report: AnalysisReport, max_retries: int = 2) -> BugReport:
    """
    Core agent function. Takes a validated AnalysisReport, calls the LLM,
    validates output, self-corrects on failure, returns a BugReport.
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("\nERROR: ANTHROPIC_API_KEY is not set.")
        print("Fix: add it to bug-detector-agent/.env  →  ANTHROPIC_API_KEY=sk-ant-...")
        sys.exit(1)
    client = anthropic.Anthropic(api_key=api_key)

    user_message = (
        f"Here is the Code Analyzer report for {analysis_report.file}. "
        f"Apply your judgment and produce the bug report.\n\n"
        f"{analysis_report.model_dump_json(indent=2)}"
    )

    raw_output = _call_llm(client, user_message)

    for attempt in range(max_retries + 1):
        try:
            # Strip markdown fences if the LLM adds them despite the prompt
            cleaned = raw_output.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("```")[1]
                if cleaned.startswith("json"):
                    cleaned = cleaned[4:]
                cleaned = cleaned.strip()

            report = BugReport.model_validate_json(cleaned)
            return report

        except (ValidationError, json.JSONDecodeError) as e:
            if attempt == max_retries:
                raise AgentError(
                    f"Bug Detector could not produce valid output after {max_retries + 1} attempts. "
                    f"Last error: {e}"
                ) from e

            print(f"  [retry {attempt + 1}/{max_retries}] Validation failed: {e}")
            raw_output = _call_llm_with_correction(
                client, user_message, raw_output, str(e)
            )

    raise AgentError("Unreachable")


def run_from_file(analysis_json_path: str) -> BugReport:
    """Load an analysis report from disk and run the bug detector."""
    with open(analysis_json_path) as f:
        data = json.load(f)
    report = AnalysisReport.model_validate(data)
    return detect_bugs(report)


def run_from_dict(analysis_dict: dict) -> BugReport:
    """Accept an analysis report as a Python dict and run the bug detector."""
    report = AnalysisReport.model_validate(analysis_dict)
    return detect_bugs(report)


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        path = sys.argv[1]
        print(f"Loading analysis report from: {path}")
        bug_report = run_from_file(path)
    else:
        print("No file argument — running with built-in OrderService sample...")
        sample_report = {
            "file": "OrderService.java",
            "language": "java",
            "summary": "Service class handling order CRUD operations",
            "complexity_score": 7,
            "functions": [
                {
                    "name": "processOrder",
                    "lines": [12, 45],
                    "complexity": "high",
                    "issues": [
                        "deeply nested conditionals",
                        "raw type usage - Map without generics",
                        "unchecked casts from Object to double and int",
                        "magic number 1.08",
                    ],
                },
                {
                    "name": "deleteAll",
                    "lines": [47, 49],
                    "complexity": "low",
                    "issues": [
                        "no authorization or permission check before delete",
                        "bulk delete with no filtering",
                    ],
                },
                {
                    "name": "findOrder",
                    "lines": [51, 53],
                    "complexity": "low",
                    "issues": ["Optional.get() called without isPresent() check"],
                },
            ],
            "code_smells": [
                "god method - processOrder does validation, calculation, persistence",
                "magic numbers",
                "raw types instead of generics",
                "no input validation layer",
            ],
            "patterns_detected": [
                "repository pattern",
                "service layer",
                "field injection via @Autowired",
            ],
            "metrics": {
                "total_lines": 180,
                "function_count": 6,
                "max_nesting_depth": 5,
                "comment_ratio": 0.08,
            },
        }
        bug_report = run_from_dict(sample_report)

    output = bug_report.model_dump_json(indent=2)
    print("\n" + "=" * 60)
    print("BUG DETECTOR REPORT")
    print("=" * 60)
    print(output)

    out_path = f"sample_reports/{bug_report.file.replace('/', '_')}_bugs.json"
    with open(out_path, "w") as f:
        f.write(output)
    print(f"\nReport saved to: {out_path}")
