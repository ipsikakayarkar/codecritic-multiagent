"""
Tests for the Bug Detector Agent.
Run: python test_agent.py
"""

import json
import os
import unittest
from unittest.mock import MagicMock, patch

from models import AnalysisReport, BugReport
from agent import detect_bugs, run_from_dict, AgentError


# ── Fixtures ─────────────────────────────────────────────────────────────────

ORDER_SERVICE_REPORT = {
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
    "patterns_detected": ["repository pattern", "service layer", "field injection via @Autowired"],
    "metrics": {
        "total_lines": 180,
        "function_count": 6,
        "max_nesting_depth": 5,
        "comment_ratio": 0.08,
    },
}

CLEAN_REPORT = {
    "file": "HelloWorld.java",
    "language": "java",
    "summary": "Simple hello world class",
    "complexity_score": 1,
    "functions": [
        {"name": "main", "lines": [3, 5], "complexity": "low", "issues": []}
    ],
    "code_smells": [],
    "patterns_detected": [],
    "metrics": {
        "total_lines": 6,
        "function_count": 1,
        "max_nesting_depth": 1,
        "comment_ratio": 0.0,
    },
}

MOCK_BUG_REPORT_JSON = json.dumps({
    "file": "OrderService.java",
    "language": "java",
    "analyzed_by": "bug-detector-agent",
    "total_bugs": 5,
    "critical_count": 1,
    "high_count": 2,
    "medium_count": 1,
    "low_count": 1,
    "bugs": [
        {
            "id": "BUG-001",
            "severity": "CRITICAL",
            "category": "security",
            "title": "Unauthenticated bulk delete endpoint",
            "detail": "deleteAll() performs bulk deletion with no authorization check. Any caller can wipe the entire orders table.",
            "source_evidence": {
                "function": "deleteAll",
                "lines": [47, 49],
                "analyzer_flag": "no authorization or permission check before delete",
            },
        },
        {
            "id": "BUG-002",
            "severity": "HIGH",
            "category": "runtime_error",
            "title": "NoSuchElementException on missing order",
            "detail": "findOrder() calls Optional.get() directly. Throws NoSuchElementException when order ID doesn't exist.",
            "source_evidence": {
                "function": "findOrder",
                "lines": [51, 53],
                "analyzer_flag": "Optional.get() called without isPresent() check",
            },
        },
        {
            "id": "BUG-003",
            "severity": "HIGH",
            "category": "data_integrity",
            "title": "Floating-point currency calculation",
            "detail": "Using double for price arithmetic causes rounding errors. $19.99 * 3 * 1.08 could produce $64.7676000000001.",
            "source_evidence": {
                "function": "processOrder",
                "lines": [12, 45],
                "analyzer_flag": "unchecked casts from Object to double and int",
            },
        },
        {
            "id": "BUG-004",
            "severity": "MEDIUM",
            "category": "runtime_error",
            "title": "ClassCastException on malformed input",
            "detail": "Raw casts from Object to double/int will throw ClassCastException if a caller passes wrong types.",
            "source_evidence": {
                "function": "processOrder",
                "lines": [12, 45],
                "analyzer_flag": "raw type usage - Map without generics",
            },
        },
        {
            "id": "BUG-005",
            "severity": "LOW",
            "category": "maintainability",
            "title": "Hardcoded tax multiplier",
            "detail": "Magic number 1.08 embeds a tax rate directly in code. When rates change, this must be hunted down manually.",
            "source_evidence": {
                "function": "processOrder",
                "lines": [12, 45],
                "analyzer_flag": "magic number 1.08",
            },
        },
    ],
})

MOCK_CLEAN_BUG_REPORT_JSON = json.dumps({
    "file": "HelloWorld.java",
    "language": "java",
    "analyzed_by": "bug-detector-agent",
    "total_bugs": 0,
    "critical_count": 0,
    "high_count": 0,
    "medium_count": 0,
    "low_count": 0,
    "bugs": [],
})


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestModels(unittest.TestCase):

    def test_analysis_report_validates_correctly(self):
        report = AnalysisReport.model_validate(ORDER_SERVICE_REPORT)
        self.assertEqual(report.file, "OrderService.java")
        self.assertEqual(len(report.functions), 3)

    def test_bug_report_validates_correctly(self):
        report = BugReport.model_validate_json(MOCK_BUG_REPORT_JSON)
        self.assertEqual(report.total_bugs, 5)
        self.assertEqual(report.critical_count, 1)
        self.assertEqual(report.bugs[0].severity, "CRITICAL")
        self.assertEqual(report.bugs[0].category, "security")

    def test_bug_report_counts_match_bugs_list(self):
        report = BugReport.model_validate_json(MOCK_BUG_REPORT_JSON)
        actual_critical = sum(1 for b in report.bugs if b.severity == "CRITICAL")
        actual_high = sum(1 for b in report.bugs if b.severity == "HIGH")
        self.assertEqual(report.critical_count, actual_critical)
        self.assertEqual(report.high_count, actual_high)


class TestBugDetectorAgent(unittest.TestCase):

    @patch("agent.anthropic.Anthropic")
    def test_detects_bugs_from_order_service(self, mock_anthropic_class):
        mock_client = MagicMock()
        mock_anthropic_class.return_value = mock_client
        mock_client.messages.create.return_value = MagicMock(
            content=[MagicMock(text=MOCK_BUG_REPORT_JSON)]
        )

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            report = AnalysisReport.model_validate(ORDER_SERVICE_REPORT)
            result = detect_bugs(report)

        self.assertIsInstance(result, BugReport)
        self.assertEqual(result.total_bugs, 5)
        self.assertEqual(result.critical_count, 1)
        self.assertIn("deleteAll", result.bugs[0].source_evidence.function)

    @patch("agent.anthropic.Anthropic")
    def test_clean_code_returns_zero_bugs(self, mock_anthropic_class):
        mock_client = MagicMock()
        mock_anthropic_class.return_value = mock_client
        mock_client.messages.create.return_value = MagicMock(
            content=[MagicMock(text=MOCK_CLEAN_BUG_REPORT_JSON)]
        )

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            result = run_from_dict(CLEAN_REPORT)

        self.assertEqual(result.total_bugs, 0)
        self.assertEqual(result.bugs, [])

    @patch("agent.anthropic.Anthropic")
    def test_self_corrects_on_invalid_json(self, mock_anthropic_class):
        mock_client = MagicMock()
        mock_anthropic_class.return_value = mock_client
        # First call returns garbage, second call (correction) returns valid JSON
        mock_client.messages.create.side_effect = [
            MagicMock(content=[MagicMock(text="```json\n{invalid json```")]),
            MagicMock(content=[MagicMock(text=MOCK_CLEAN_BUG_REPORT_JSON)]),
        ]

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            result = run_from_dict(CLEAN_REPORT)

        self.assertEqual(mock_client.messages.create.call_count, 2)
        self.assertIsInstance(result, BugReport)

    @patch("agent.anthropic.Anthropic")
    def test_raises_agent_error_after_max_retries(self, mock_anthropic_class):
        mock_client = MagicMock()
        mock_anthropic_class.return_value = mock_client
        mock_client.messages.create.return_value = MagicMock(
            content=[MagicMock(text="not json at all")]
        )

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            report = AnalysisReport.model_validate(ORDER_SERVICE_REPORT)
            with self.assertRaises(AgentError):
                detect_bugs(report, max_retries=1)

    @patch("agent.anthropic.Anthropic")
    def test_strips_markdown_fences(self, mock_anthropic_class):
        mock_client = MagicMock()
        mock_anthropic_class.return_value = mock_client
        wrapped = f"```json\n{MOCK_BUG_REPORT_JSON}\n```"
        mock_client.messages.create.return_value = MagicMock(
            content=[MagicMock(text=wrapped)]
        )

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            result = run_from_dict(ORDER_SERVICE_REPORT)

        self.assertEqual(result.total_bugs, 5)

    def test_severity_ordering(self):
        report = BugReport.model_validate_json(MOCK_BUG_REPORT_JSON)
        severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
        levels = [severity_order[b.severity] for b in report.bugs]
        self.assertEqual(levels, sorted(levels), "Bugs should be in severity order")


if __name__ == "__main__":
    unittest.main(verbosity=2)
