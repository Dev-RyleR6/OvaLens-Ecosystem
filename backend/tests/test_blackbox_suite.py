"""Automated tests for the OvaLens black-box runner and minimal HTML scorecard."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from blackbox_report import BlackBoxCaseResult, render_html_scorecard  # noqa: E402
import run_blackbox_suite  # noqa: E402


def test_html_scorecard_renders_safely_and_filters_unsafe_image_uris(tmp_path: Path):
    out_file = tmp_path / "scorecard.html"
    cases = [
        BlackBoxCaseResult(
            test_id="S01",
            section="SECURITY",
            module="Unauth guard",
            scenario="Check <script>alert(1)</script> escaping",
            expected="401 Unauthorized",
            actual="Observed </script><img src=x> safely serialized",
            status="PASS",
            duration_ms=12.4,
            evidence=["GET /api/v1/batches -> 401"],
            image_data_uri="data:image/jpeg;base64,/9j/4AAQ",
            image_caption="Valid JPEG proof",
        ),
        BlackBoxCaseResult(
            test_id="E06",
            section="EDGE",
            module="Fertile sort",
            scenario="Day 10 physical fertile egg",
            expected="Servo routes to fertile tray",
            actual="Pending live demo",
            status="MANUAL",
            duration_ms=0.0,
            image_data_uri="javascript:alert(1)",
        ),
    ]

    result_path = render_html_scorecard(
        cases,
        mode="in-process TestClient",
        base_url="http://localhost:8000",
        edge_url="http://localhost:8008",
        total_ms=45.6,
        output_path=out_file,
    )
    html_text = result_path.read_text(encoding="utf-8")

    assert "OvaLens Black-Box Verification Scorecard" in html_text
    assert "</script><img" not in html_text
    assert "<\\/script><img" in html_text
    assert '"image_data_uri": "data:image/jpeg;base64,/9j/4AAQ"' in html_text
    assert "javascript:alert(1)" not in html_text


def test_blackbox_suite_section_and_case_parsers():
    assert run_blackbox_suite._parse_sections("all") == {"edge", "web", "security"}
    assert run_blackbox_suite._parse_sections("web,security") == {"web", "security"}
    assert run_blackbox_suite._parse_case_selection("w01, s12") == {"W01", "S12"}
    with pytest.raises(ValueError):
        run_blackbox_suite._parse_sections("unknown")


def test_blackbox_suite_cli_smoke_strict(tmp_path: Path):
    html_out = tmp_path / "smoke.html"
    json_out = tmp_path / "smoke.json"
    exit_code = run_blackbox_suite.main(
        [
            "--in-process",
            "--case",
            "S01,S12",
            "--output",
            str(html_out),
            "--json-output",
            str(json_out),
            "--no-open",
            "--strict",
        ]
    )
    assert exit_code == 0
    assert html_out.is_file()
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert [row["test_id"] for row in payload] == ["S01", "S12"]
    assert all(row["status"] == "PASS" for row in payload)
