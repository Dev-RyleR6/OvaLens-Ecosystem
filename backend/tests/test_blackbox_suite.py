"""Automated tests for the OvaLens black-box runner and minimal HTML scorecard."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import subprocess
import sys
import time

import pytest
import requests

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

    html_text = render_html_scorecard(
        cases,
        mode="in-process TestClient",
        base_url="http://localhost:8000",
        edge_url="http://localhost:8008",
        total_ms=45.6,
        output_path=out_file,
        interactive=True,
    )

    assert out_file.is_file()
    assert "OvaLens Black-Box Verification Scorecard" in html_text
    assert "</script><img" not in html_text
    assert "<\\/script><img" in html_text
    assert '"image_data_uri": "data:image/jpeg;base64,/9j/4AAQ"' in html_text
    assert "javascript:alert(1)" not in html_text
    assert '"interactive": true' in html_text
    assert "data-run-case" in html_text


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


def test_interactive_serve_streams_per_case_triggers(tmp_path: Path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    out_file = tmp_path / "live_scorecard.html"
    proc = subprocess.Popen(
        [
            sys.executable,
            str(SCRIPTS_DIR / "run_blackbox_suite.py"),
            "--serve",
            "--in-process",
            "--port",
            str(port),
            "--output",
            str(out_file),
            "--no-open",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 10.0
        index_resp = None
        while time.monotonic() < deadline:
            try:
                index_resp = requests.get(base + "/", timeout=1.0)
                if index_resp.status_code == 200:
                    break
            except Exception:
                time.sleep(0.15)
        assert index_resp is not None and index_resp.status_code == 200
        assert '"interactive": true' in index_resp.text
        assert "data-run-case" in index_resp.text

        stream_resp = requests.get(base + "/api/stream?cases=W08,S01", timeout=20.0)
        assert stream_resp.status_code == 200
        assert "text/event-stream" in stream_resp.headers.get("content-type", "")
        raw = stream_resp.text
        assert '"test_id": "W08"' in raw
        assert '"test_id": "S01"' in raw
        assert '"status": "PASS"' in raw
        assert "event: done" in raw
        assert out_file.is_file()

        purge_resp = requests.post(base + "/api/purge", timeout=10.0)
        assert purge_resp.status_code == 200
        assert purge_resp.json()["status"] == "ok"
        assert "batches" in purge_resp.json()["deleted"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_root_one_click_launcher_batch_auto_mode(tmp_path: Path):
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    import run_blackbox  # noqa: E402

    out_html = tmp_path / "one_click.html"
    exit_code = run_blackbox.main(
        [
            "--batch",
            "--case",
            "S01,S12",
            "--base-url",
            "http://127.0.0.1:59999",
            "--output",
            str(out_html),
            "--no-open",
            "--strict",
        ]
    )
    assert exit_code == 0
    assert out_html.is_file()

