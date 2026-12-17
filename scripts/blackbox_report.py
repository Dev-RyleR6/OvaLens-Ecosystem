"""Self-contained minimal HTML scorecard renderer for OvaLens black-box testing."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import html
import json
from pathlib import Path
from typing import Iterable, List, Optional


@dataclass
class BlackBoxCaseResult:
    """Structured outcome for one black-box test scenario."""

    test_id: str
    section: str  # "EDGE", "WEB", or "SECURITY"
    module: str
    scenario: str
    expected: str
    actual: str
    status: str  # "PASS", "FAIL", "MANUAL", "SKIPPED", "READY", "RUNNING"
    duration_ms: float = 0.0
    evidence: List[str] = field(default_factory=list)
    image_data_uri: Optional[str] = None
    image_caption: Optional[str] = None

    def sanitized_dict(self) -> dict:
        payload = asdict(self)
        uri = payload.get("image_data_uri") or ""
        if uri and not (
            uri.startswith("data:image/jpeg;base64,")
            or uri.startswith("data:image/png;base64,")
        ):
            payload["image_data_uri"] = None
        return payload


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>OvaLens Black-Box Verification Scorecard</title>
  <style>
    :root {
      --bg: #f8fafc;
      --surface: #ffffff;
      --surface-muted: #f1f5f9;
      --border: #e2e8f0;
      --text: #0f172a;
      --muted: #64748b;
      --maroon: #800000;
      --maroon-soft: #fdf2f2;
      --green: #357a38;
      --green-bg: #ecfdf5;
      --green-border: #bbf7d0;
      --red: #dc2626;
      --red-bg: #fef2f2;
      --red-border: #fecaca;
      --amber: #92400e;
      --amber-bg: #fffbeb;
      --amber-border: #fde68a;
      --slate-pill-bg: #f1f5f9;
      --slate-pill-text: #475569;
      --radius: 10px;
      --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
    }

    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: var(--font-sans);
      font-size: 14px;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }

    .topbar {
      height: 4px;
      background: var(--maroon);
      width: 100%;
    }

    .container {
      max-width: 1120px;
      margin: 0 auto;
      padding: 28px 20px 64px;
    }

    header.hero {
      display: flex;
      flex-wrap: wrap;
      align-items: flex-start;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 24px;
    }

    .brand-eyebrow {
      font-size: 11px;
      font-weight: 600;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--maroon);
      margin-bottom: 4px;
    }

    h1 {
      margin: 0 0 6px;
      font-size: 24px;
      font-weight: 700;
      letter-spacing: -0.02em;
    }

    .meta {
      display: flex;
      flex-wrap: wrap;
      gap: 14px;
      color: var(--muted);
      font-size: 12.5px;
    }

    .meta code {
      font-family: var(--font-mono);
      background: var(--surface-muted);
      padding: 1px 6px;
      border-radius: 5px;
      color: var(--text);
    }

    .actions {
      display: flex;
      gap: 8px;
      align-items: center;
    }

    button.btn {
      appearance: none;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      padding: 8px 13px;
      border-radius: 8px;
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
      transition: background 0.15s ease, border-color 0.15s ease;
    }
    button.btn:hover { background: var(--surface-muted); }
    button.btn-primary {
      background: var(--maroon);
      border-color: var(--maroon);
      color: #ffffff;
    }
    button.btn-primary:hover { background: #640000; border-color: #640000; }
    button.btn-danger-outline {
      border-color: var(--red-border);
      color: var(--red);
      background: var(--surface);
    }
    button.btn-danger-outline:hover {
      background: var(--red-bg);
      border-color: var(--red);
    }

    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 18px;
    }
    @media (max-width: 720px) {
      .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }

    .kpi-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 14px 16px;
    }

    .kpi-label {
      font-size: 12px;
      color: var(--muted);
      font-weight: 500;
      margin-bottom: 4px;
    }

    .kpi-value {
      font-size: 26px;
      font-weight: 700;
      font-variant-numeric: tabular-nums;
      letter-spacing: -0.02em;
    }

    .kpi-value.pass { color: var(--green); }
    .kpi-value.fail { color: var(--red); }
    .kpi-value.manual { color: var(--amber); }

    .progress-wrap {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 10px 14px;
      margin-bottom: 20px;
      display: flex;
      align-items: center;
      gap: 14px;
    }

    .progress-track {
      flex: 1;
      height: 8px;
      background: var(--surface-muted);
      border-radius: 999px;
      overflow: hidden;
      display: flex;
    }
    .bar-pass { background: var(--green); transition: width 0.25s ease; }
    .bar-fail { background: var(--red); transition: width 0.25s ease; }
    .bar-manual { background: #f59e0b; transition: width 0.25s ease; }

    .progress-caption {
      font-size: 12.5px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
    }

    .toolbar {
      position: sticky;
      top: 0;
      z-index: 10;
      background: rgba(248, 250, 252, 0.94);
      backdrop-filter: blur(8px);
      padding: 10px 0 14px;
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
    }

    .pills {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }

    .pill {
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      padding: 6px 11px;
      border-radius: 999px;
      font-size: 12.5px;
      font-weight: 500;
      cursor: pointer;
    }
    .pill.active {
      background: var(--text);
      border-color: var(--text);
      color: #ffffff;
    }

    .search-wrap {
      display: flex;
      gap: 8px;
      align-items: center;
    }

    input.search {
      width: 230px;
      padding: 7px 11px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--surface);
      font-size: 13px;
      color: var(--text);
    }
    input.search:focus {
      outline: 2px solid rgba(128, 0, 0, 0.18);
      border-color: var(--maroon);
    }

    section.group {
      margin-top: 22px;
    }

    .group-header {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      margin-bottom: 10px;
      padding: 0 2px;
    }

    .group-title {
      font-size: 15px;
      font-weight: 700;
      letter-spacing: -0.01em;
    }

    .group-count {
      font-size: 12px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
    }

    .card-list {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      overflow: hidden;
    }

    .case-item + .case-item {
      border-top: 1px solid var(--border);
    }

    .case-row {
      display: grid;
      grid-template-columns: 70px 175px 1fr 78px 110px auto 24px;
      gap: 12px;
      align-items: center;
      padding: 11px 14px;
      cursor: pointer;
      transition: background 0.12s ease;
    }
    .case-row:hover { background: #f8fafc; }

    @media (max-width: 780px) {
      .case-row {
        grid-template-columns: 64px 1fr 96px auto 20px;
      }
      .case-module, .case-duration { display: none; }
    }

    .test-id {
      font-family: var(--font-mono);
      font-size: 12px;
      font-weight: 700;
      background: var(--surface-muted);
      color: var(--text);
      padding: 3px 8px;
      border-radius: 6px;
      text-align: center;
      border: 1px solid var(--border);
    }

    .case-module {
      font-weight: 600;
      font-size: 13px;
      color: var(--text);
    }

    .case-scenario {
      color: #334155;
      font-size: 13px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .case-duration {
      font-family: var(--font-mono);
      font-size: 11.5px;
      color: var(--muted);
      text-align: right;
      font-variant-numeric: tabular-nums;
    }

    .badge {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 11.5px;
      font-weight: 600;
      padding: 3px 10px;
      border-radius: 999px;
      border: 1px solid transparent;
      text-transform: uppercase;
      letter-spacing: 0.03em;
    }
    .badge-PASS { background: var(--green-bg); color: var(--green); border-color: var(--green-border); }
    .badge-FAIL { background: var(--red-bg); color: var(--red); border-color: var(--red-border); }
    .badge-MANUAL { background: var(--amber-bg); color: var(--amber); border-color: var(--amber-border); }
    .badge-SKIPPED { background: var(--slate-pill-bg); color: var(--slate-pill-text); border-color: var(--border); }
    .badge-READY { background: #f8fafc; color: var(--muted); border-color: var(--border); }
    .badge-RUNNING { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; animation: pulse 1.2s ease-in-out infinite; }
    @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.55; } }

    .run-btn {
      appearance: none;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      padding: 4px 10px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
      transition: background 0.12s ease, border-color 0.12s ease, color 0.12s ease;
    }
    .run-btn:hover:not(:disabled) {
      border-color: var(--maroon);
      color: var(--maroon);
      background: var(--maroon-soft);
    }
    .run-btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .group-header-right { display: flex; align-items: center; gap: 10px; }

    .chevron {
      color: var(--muted);
      font-size: 12px;
      text-align: center;
      transition: transform 0.15s ease;
    }
    .case-item.open .chevron { transform: rotate(90deg); }

    .case-detail {
      display: none;
      padding: 0 16px 16px 16px;
      background: #fcfdff;
      border-top: 1px solid var(--border);
    }
    .case-item.open .case-detail { display: block; }

    .detail-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
      margin-top: 12px;
    }
    @media (max-width: 720px) {
      .detail-grid { grid-template-columns: 1fr; }
    }

    .detail-box {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
    }
    .detail-box h4 {
      margin: 0 0 4px;
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
    }
    .detail-box p {
      margin: 0;
      font-size: 13px;
      color: var(--text);
    }

    .evidence-pre {
      margin: 12px 0 0;
      padding: 10px 12px;
      background: #0f172a;
      color: #e2e8f0;
      border-radius: 8px;
      font-family: var(--font-mono);
      font-size: 12px;
      line-height: 1.5;
      overflow-x: auto;
      white-space: pre-wrap;
    }

    .visual-box {
      margin-top: 12px;
      display: inline-flex;
      flex-direction: column;
      gap: 4px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px;
    }
    .visual-box img {
      max-width: 340px;
      max-height: 220px;
      border-radius: 6px;
      object-fit: contain;
      background: #0f172a;
    }
    .visual-caption {
      font-size: 11.5px;
      color: var(--muted);
    }

    .manual-bar {
      margin-top: 12px;
      padding-top: 10px;
      border-top: 1px dashed var(--border);
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }
    .manual-bar label {
      font-size: 12px;
      color: var(--muted);
      font-weight: 500;
    }
    .manual-btn {
      border: 1px solid var(--border);
      background: var(--surface);
      padding: 4px 10px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }
    .manual-btn.selected-pass { background: var(--green); border-color: var(--green); color: #fff; }
    .manual-btn.selected-fail { background: var(--red); border-color: var(--red); color: #fff; }
    .manual-btn.selected-manual { background: #f59e0b; border-color: #f59e0b; color: #fff; }

    .remarks-input {
      flex: 1;
      min-width: 220px;
      padding: 5px 9px;
      border: 1px solid var(--border);
      border-radius: 6px;
      font-size: 12.5px;
      font-family: var(--font-sans);
    }

    @media print {
      body { background: #ffffff; }
      .toolbar, .actions, .manual-btn, .chevron, .run-btn { display: none !important; }
      .container { padding: 12px 0; max-width: 100%; }
      .case-detail { display: block !important; }
      .case-scenario { white-space: normal; }
      .evidence-pre { background: #f8fafc; color: #0f172a; border: 1px solid #cbd5e1; }
      .case-item { break-inside: avoid; }
    }
  </style>
</head>
<body>
  <div class="topbar"></div>
  <div class="container">
    <header class="hero">
      <div>
        <div class="brand-eyebrow">Foundation University &middot; OvaLens QA</div>
        <h1>Black-Box Verification Scorecard</h1>
        <div class="meta" id="run-meta"></div>
      </div>
      <div class="actions">
        __INTERACTIVE_ACTIONS__
        <button class="btn" id="toggle-all-btn" type="button">Expand All</button>
        <button class="btn" id="reset-manual-btn" type="button">Reset Manual Checks</button>
        <button class="btn" onclick="window.print()" type="button">Print / Save PDF</button>
      </div>
    </header>
    <div id="status-banner" style="display:none;margin:-10px 0 16px;padding:10px 14px;border-radius:8px;border:1px solid var(--border);background:var(--surface);font-size:13px;color:var(--text);"></div>

    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">Total Scenarios</div><div class="kpi-value" id="kpi-total">0</div></div>
      <div class="kpi-card"><div class="kpi-label">Passed</div><div class="kpi-value pass" id="kpi-pass">0</div></div>
      <div class="kpi-card"><div class="kpi-label">Failed</div><div class="kpi-value fail" id="kpi-fail">0</div></div>
      <div class="kpi-card"><div class="kpi-label">Pending Manual / Hardware</div><div class="kpi-value manual" id="kpi-manual">0</div></div>
    </div>

    <div class="progress-wrap">
      <div class="progress-track">
        <div class="bar-pass" id="bar-pass" style="width:0%"></div>
        <div class="bar-fail" id="bar-fail" style="width:0%"></div>
        <div class="bar-manual" id="bar-manual" style="width:0%"></div>
      </div>
      <div class="progress-caption" id="progress-caption">0% verified</div>
    </div>

    <div class="toolbar">
      <div class="pills" id="filter-pills"></div>
      <div class="search-wrap">
        <input class="search" id="search-input" type="search" placeholder="Search ID, module, or proof..." />
      </div>
    </div>

    <div id="sections-root"></div>
  </div>

  <script id="report-data" type="application/json">__REPORT_JSON__</script>
  <script>
    const DATA = JSON.parse(document.getElementById("report-data").textContent);
    const STORAGE_KEY = "ovalens_bb_manual_" + DATA.meta.run_tag;
    const SECTION_META = {
      EDGE: "Desktop Sorting Station (E01–E22)",
      WEB: "Web Dashboard & Backend API (W01–W22)",
      SECURITY: "Cybersecurity & Access Control (S01–S12)"
    };

    let activeFilter = "ALL";
    let searchQuery = "";
    let expandAll = false;
    const openedIds = new Set();
    let isRunning = false;
    let activeStream = null;
    const IS_LIVE_UI = Boolean(DATA.meta && DATA.meta.interactive && window.location.protocol.startsWith("http"));
    let overrides = {};
    try { overrides = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}"); } catch (_) {}

    function showBanner(msg, isError = false) {
      const el = document.getElementById("status-banner");
      if (!el) return;
      el.style.display = "block";
      el.style.borderColor = isError ? "var(--red-border)" : "var(--green-border)";
      el.style.background = isError ? "var(--red-bg)" : "var(--green-bg)";
      el.style.color = isError ? "var(--red)" : "var(--green)";
      el.textContent = msg;
    }

    function saveOverrides() {
      try { localStorage.setItem(STORAGE_KEY, JSON.stringify(overrides)); } catch (_) {}
    }

    function effectiveStatus(item) {
      return (overrides[item.test_id] && overrides[item.test_id].status) || item.status;
    }

    function effectiveRemark(item) {
      return (overrides[item.test_id] && overrides[item.test_id].remark) || "";
    }

    function esc(str) {
      return String(str ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function renderMeta() {
      const m = DATA.meta;
      document.getElementById("run-meta").innerHTML = [
        `<span>Generated: <code>${esc(m.generated_at)}</code></span>`,
        `<span>Mode: <code>${esc(m.mode)}</code></span>`,
        `<span>Backend: <code>${esc(m.base_url)}</code></span>`,
        `<span>Edge: <code>${esc(m.edge_url || "offline / local WAL")}</code></span>`,
        `<span>Runtime: <code>${esc(m.total_ms.toFixed(0))} ms</code></span>`
      ].join("");
    }

    function updateKPIs() {
      const cases = DATA.cases;
      let pass = 0, fail = 0, manual = 0, skipped = 0;
      for (const c of cases) {
        const st = effectiveStatus(c);
        if (st === "PASS") pass++;
        else if (st === "FAIL") fail++;
        else if (st === "MANUAL") manual++;
        else skipped++;
      }
      const total = cases.length || 1;
      document.getElementById("kpi-total").textContent = cases.length;
      document.getElementById("kpi-pass").textContent = pass;
      document.getElementById("kpi-fail").textContent = fail;
      document.getElementById("kpi-manual").textContent = manual + skipped;
      document.getElementById("bar-pass").style.width = `${(pass / total) * 100}%`;
      document.getElementById("bar-fail").style.width = `${(fail / total) * 100}%`;
      document.getElementById("bar-manual").style.width = `${((manual + skipped) / total) * 100}%`;
      const autoDenominator = pass + fail;
      const pct = autoDenominator ? Math.round((pass / autoDenominator) * 100) : 0;
      document.getElementById("progress-caption").textContent = `${pass}/${autoDenominator} executed pass (${pct}%)`;
    }

    function renderPills() {
      const pills = [
        ["ALL", `All (${DATA.cases.length})`],
        ["EDGE", "Desktop (E01–E22)"],
        ["WEB", "Web (W01–W22)"],
        ["SECURITY", "Security (S01–S12)"],
        ["FAIL", "Failed"],
        ["MANUAL", "Manual / Hardware"]
      ];
      const host = document.getElementById("filter-pills");
      host.innerHTML = pills.map(([id, label]) =>
        `<button class="pill ${activeFilter === id ? "active" : ""}" data-filter="${id}" type="button">${esc(label)}</button>`
      ).join("");
      host.querySelectorAll(".pill").forEach(btn => {
        btn.addEventListener("click", () => {
          activeFilter = btn.dataset.filter;
          renderPills();
          renderCases();
        });
      });
    }

    function matches(item) {
      const st = effectiveStatus(item);
      if (activeFilter === "EDGE" || activeFilter === "WEB" || activeFilter === "SECURITY") {
        if (item.section !== activeFilter) return false;
      } else if (activeFilter === "FAIL") {
        if (st !== "FAIL") return false;
      } else if (activeFilter === "MANUAL") {
        if (st !== "MANUAL" && item.status !== "MANUAL") return false;
      }
      if (!searchQuery) return true;
      const hay = `${item.test_id} ${item.module} ${item.scenario} ${item.expected} ${item.actual} ${(item.evidence || []).join(" ")}`.toLowerCase();
      return hay.includes(searchQuery.toLowerCase());
    }

    function renderCases() {
      const root = document.getElementById("sections-root");
      const order = ["EDGE", "WEB", "SECURITY"];
      const htmlParts = [];

      for (const sec of order) {
        const rows = DATA.cases.filter(c => c.section === sec && matches(c));
        if (!rows.length) continue;
        const passCount = rows.filter(r => effectiveStatus(r) === "PASS").length;
        const secBtn = IS_LIVE_UI
          ? `<button class="run-btn" type="button" data-run-section="${esc(sec)}" ${isRunning ? "disabled" : ""}>&#9654; Run Section</button>`
          : "";
        htmlParts.push(`
          <section class="group">
            <div class="group-header">
              <div class="group-title">${esc(SECTION_META[sec] || sec)}</div>
              <div class="group-header-right">
                <div class="group-count">${passCount}/${rows.length} passed</div>
                ${secBtn}
              </div>
            </div>
            <div class="card-list">
              ${rows.map(renderRow).join("")}
            </div>
          </section>
        `);
      }

      root.innerHTML = htmlParts.join("") || `<div class="kpi-card" style="text-align:center;color:var(--muted);">No matching test cases.</div>`;

      root.querySelectorAll(".case-row").forEach(row => {
        row.addEventListener("click", () => {
          const item = row.closest(".case-item");
          item.classList.toggle("open");
          const id = item.dataset.id;
          if (item.classList.contains("open")) openedIds.add(id);
          else openedIds.delete(id);
        });
      });

      root.querySelectorAll("[data-run-case]").forEach(btn => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          triggerRun({ caseIds: [btn.dataset.runCase], openOnComplete: true });
        });
      });

      root.querySelectorAll("[data-run-section]").forEach(btn => {
        btn.addEventListener("click", () => {
          triggerRun({ section: btn.dataset.runSection, openOnComplete: false });
        });
      });

      root.querySelectorAll("[data-set-status]").forEach(btn => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const id = btn.dataset.caseId;
          const next = btn.dataset.setStatus;
          overrides[id] = { ...(overrides[id] || {}), status: next };
          saveOverrides();
          updateKPIs();
          renderCases();
        });
      });

      root.querySelectorAll(".remarks-input").forEach(inp => {
        inp.addEventListener("click", e => e.stopPropagation());
        inp.addEventListener("input", () => {
          const id = inp.dataset.caseId;
          overrides[id] = { ...(overrides[id] || {}), remark: inp.value };
          saveOverrides();
        });
      });
    }

    function renderRow(item) {
      const st = effectiveStatus(item);
      const remark = effectiveRemark(item);
      const isOpen = expandAll || st === "FAIL" || openedIds.has(item.test_id);
      const evidenceText = (item.evidence && item.evidence.length)
        ? `<pre class="evidence-pre">${esc(item.evidence.join("\\n"))}</pre>`
        : "";
      const visualHtml = item.image_data_uri
        ? `<div class="visual-box"><img src="${esc(item.image_data_uri)}" alt="${esc(item.test_id)} visual proof" /><div class="visual-caption">${esc(item.image_caption || "Captured visual evidence")}</div></div>`
        : "";
      const manualControls = item.status === "MANUAL"
        ? `
          <div class="manual-bar">
            <label>Live Evaluator Sign-Off:</label>
            <button type="button" class="manual-btn ${st === "PASS" ? "selected-pass" : ""}" data-case-id="${esc(item.test_id)}" data-set-status="PASS">Mark Pass</button>
            <button type="button" class="manual-btn ${st === "FAIL" ? "selected-fail" : ""}" data-case-id="${esc(item.test_id)}" data-set-status="FAIL">Mark Fail</button>
            <button type="button" class="manual-btn ${st === "MANUAL" ? "selected-manual" : ""}" data-case-id="${esc(item.test_id)}" data-set-status="MANUAL">Pending</button>
            <input type="text" class="remarks-input" data-case-id="${esc(item.test_id)}" value="${esc(remark)}" placeholder="Evaluator remarks / observation..." />
          </div>
        `
        : `
          <div class="manual-bar">
            <label>Evaluator Remarks:</label>
            <input type="text" class="remarks-input" data-case-id="${esc(item.test_id)}" value="${esc(remark)}" placeholder="Optional remarks..." />
          </div>
        `;
      const runCell = IS_LIVE_UI
        ? `<div><button class="run-btn" type="button" data-run-case="${esc(item.test_id)}" ${isRunning ? "disabled" : ""}>${st === "RUNNING" ? "Running..." : "&#9654; Run"}</button></div>`
        : `<div></div>`;

      return `
        <div class="case-item ${isOpen ? "open" : ""}" data-id="${esc(item.test_id)}">
          <div class="case-row">
            <div class="test-id">${esc(item.test_id)}</div>
            <div class="case-module">${esc(item.module)}</div>
            <div class="case-scenario" title="${esc(item.scenario)}">${esc(item.scenario)}</div>
            <div class="case-duration">${item.duration_ms ? `${item.duration_ms.toFixed(0)} ms` : "—"}</div>
            <div><span class="badge badge-${esc(st)}">${esc(st)}</span></div>
            ${runCell}
            <div class="chevron">&#9654;</div>
          </div>
          <div class="case-detail">
            <div class="detail-grid">
              <div class="detail-box"><h4>Expected Behavior</h4><p>${esc(item.expected)}</p></div>
              <div class="detail-box"><h4>Observed Result</h4><p>${esc(item.actual)}</p></div>
            </div>
            ${evidenceText}
            ${visualHtml}
            ${manualControls}
          </div>
        </div>
      `;
    }

    function triggerRun({ caseIds = null, section = null, openOnComplete = false } = {}) {
      if (!IS_LIVE_UI || isRunning) return;
      isRunning = true;
      const runAllBtn = document.getElementById("run-all-btn");
      if (runAllBtn) runAllBtn.disabled = true;

      const targetIds = new Set(
        caseIds
          ? caseIds
          : DATA.cases.filter(c => !section || c.section === section).map(c => c.test_id)
      );

      for (const c of DATA.cases) {
        if (targetIds.has(c.test_id)) {
          c.status = "RUNNING";
          c.actual = "Executing test scenario...";
          if (openOnComplete) openedIds.add(c.test_id);
        }
      }
      updateKPIs();
      renderCases();

      const params = new URLSearchParams();
      if (caseIds && caseIds.length) params.set("cases", caseIds.join(","));
      else if (section) params.set("section", section.toLowerCase());
      else params.set("section", "all");

      if (activeStream) {
        try { activeStream.close(); } catch (_) {}
      }
      const es = new EventSource(`/api/stream?${params.toString()}`);
      activeStream = es;

      const finishStream = () => {
        isRunning = false;
        if (runAllBtn) runAllBtn.disabled = false;
        try { es.close(); } catch (_) {}
        activeStream = null;
        renderMeta();
        updateKPIs();
        renderCases();
      };

      es.addEventListener("case", (ev) => {
        const updated = JSON.parse(ev.data);
        const idx = DATA.cases.findIndex(c => c.test_id === updated.test_id);
        if (idx >= 0) DATA.cases[idx] = updated;
        else DATA.cases.push(updated);
        if (openOnComplete || updated.status === "FAIL") openedIds.add(updated.test_id);
        updateKPIs();
        renderCases();
      });

      es.addEventListener("done", (ev) => {
        try {
          const meta = JSON.parse(ev.data);
          if (meta && typeof meta.total_ms === "number") DATA.meta.total_ms = meta.total_ms;
          if (meta && meta.generated_at) DATA.meta.generated_at = meta.generated_at;
        } catch (_) {}
        finishStream();
      });

      es.onerror = () => {
        for (const c of DATA.cases) {
          if (c.status === "RUNNING") {
            c.status = "FAIL";
            c.actual = "Connection to local test runner closed unexpectedly.";
          }
        }
        finishStream();
      };
    }

    const runAllEl = document.getElementById("run-all-btn");
    if (runAllEl) {
      runAllEl.addEventListener("click", () => triggerRun({ openOnComplete: false }));
    }

    const purgeEl = document.getElementById("purge-data-btn");
    if (purgeEl) {
      purgeEl.addEventListener("click", async () => {
        if (isRunning) return;
        purgeEl.disabled = true;
        try {
          const res = await fetch("/api/purge", { method: "POST" });
          const body = await res.json();
          if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
          const d = body.deleted || {};
          showBanner(
            `Deleted QA test data — batches: ${d.batches || 0}, sessions: ${d.sessions || 0}, scans: ${d.scans || 0}, scan images: ${d.scan_images || 0}, devices: ${d.devices || 0}, models: ${d.models || 0}, users: ${d.users || 0}, backups: ${d.backups || 0}.`
          );
        } catch (err) {
          showBanner(`Failed to delete test data: ${err.message}`, true);
        } finally {
          purgeEl.disabled = false;
        }
      });
    }

    document.getElementById("search-input").addEventListener("input", (e) => {
      searchQuery = e.target.value.trim();
      renderCases();
    });

    document.getElementById("toggle-all-btn").addEventListener("click", (e) => {
      expandAll = !expandAll;
      e.target.textContent = expandAll ? "Collapse All" : "Expand All";
      renderCases();
    });

    document.getElementById("reset-manual-btn").addEventListener("click", () => {
      overrides = {};
      saveOverrides();
      updateKPIs();
      renderCases();
    });

    renderMeta();
    updateKPIs();
    renderPills();
    renderCases();
  </script>
</body>
</html>
"""


def render_html_scorecard(
    cases: Iterable[BlackBoxCaseResult],
    *,
    mode: str,
    base_url: str,
    edge_url: Optional[str],
    total_ms: float,
    output_path: Optional[Path] = None,
    interactive: bool = False,
) -> str:
    """Render a minimal single-file HTML scorecard and optionally write it to output_path."""
    case_list = [c.sanitized_dict() for c in cases]
    now = datetime.now(timezone.utc).astimezone()
    payload = {
        "meta": {
            "generated_at": now.strftime("%Y-%m-%d %H:%M:%S %Z"),
            "run_tag": "latest",
            "mode": mode,
            "base_url": base_url,
            "edge_url": edge_url,
            "total_ms": round(total_ms, 2),
            "interactive": interactive,
        },
        "cases": case_list,
    }
    raw_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    interactive_buttons = (
        '<button class="btn btn-primary" id="run-all-btn" type="button">&#9654; Run All</button>\n'
        '        <button class="btn btn-danger-outline" id="purge-data-btn" type="button">Delete Test Data</button>'
        if interactive
        else ""
    )
    html_text = (
        _HTML_TEMPLATE
        .replace("__INTERACTIVE_ACTIONS__", interactive_buttons)
        .replace("__REPORT_JSON__", raw_json)
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html_text, encoding="utf-8")
    return html_text
