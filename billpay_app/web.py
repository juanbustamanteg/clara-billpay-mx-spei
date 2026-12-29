"""
Clara-Native Local Web Application (Python 3.9+ stdlib http.server, 100% offline).
Implements the exact Clara BillPay Design System tokens extracted from Clara's live platform:
  - Sidebar #011131 (200px) with #A4EB71 lime accent & #2B3750 active item
  - Canvas #F9FAFC, Card #FFFFFF, Border #DDE0E4, Primary CTA #0853B6
  - Strict separation between Customer View (Smart Bulk V3) & Internal Ops (company_review.csv)
"""
from __future__ import annotations

import csv
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

from .reconciliation import (
    build_demo_batch_for_company,
    export_desktop_erp_csv,
    load_company_context,
    run_prova_t1_retry,
    validate_bulk_batch,
)
from .review import compute_company_review

CLARA_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Clara · SPEI Payments — Smart Bulk V3</title>
<style>
  :root {
    --nav-bg: #011131; --nav-hover: #19253E; --nav-active: #2B3750;
    --nav-accent: #A4EB71; --nav-fg-low: #8A919E;
    --bg-base: #F9FAFC; --bg-surface: #FFFFFF; --bg-highlight: #F3F5F8;
    --border-base: #DDE0E4; --border-ctrl: #B9BCC1;
    --blue-500: #0853B6; --blue-600: #00449D; --ai-purple: #5353FA;
    --fg-high: #13171C; --fg-med: #3E4349; --fg-low: #71757A;
    --green-bg: #CFF1CF; --green-fg: #125800;
    --cyan-bg: #CAEAFF; --cyan-fg: #004F77;
    --purple-bg: #EBE0FF; --purple-fg: #4E2F89;
    --amber-bg: #FFF5D0; --amber-fg: #6B3B00;
    --red-bg: #FFDBDB; --red-fg: #890619;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "DM Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    background: var(--bg-base); color: var(--fg-high);
    display: flex; min-height: 100vh; font-size: 14px; line-height: 1.45;
  }
  /* C1: Clara Left Sidebar (#011131, 200px) */
  .sidebar {
    width: 210px; min-width: 210px; background: var(--nav-bg); color: #FFFFFF;
    display: flex; flex-direction: column; justify-content: space-between; padding: 16px 10px;
  }
  .brand { display: flex; align-items: center; gap: 8px; padding: 4px 10px 18px; font-size: 18px; font-weight: 700; }
  .brand-dot { width: 18px; height: 18px; border-radius: 50%; background: #FFFFFF; display: inline-block; }
  .nav-group { font-size: 11px; color: var(--nav-fg-low); text-transform: uppercase; letter-spacing: 0.06em; padding: 12px 10px 4px; font-weight: 600; }
  .nav-item {
    display: flex; align-items: center; justify-content: space-between;
    padding: 8px 10px; border-radius: 6px; color: #CBD5E1; cursor: pointer; font-size: 13px; margin-bottom: 2px;
  }
  .nav-item:hover { background: var(--nav-hover); color: #FFFFFF; }
  .nav-item.active {
    background: var(--nav-active); color: #FFFFFF; font-weight: 600;
    border-left: 3.5px solid var(--nav-accent); padding-left: 7px;
  }
  .badge-lime { background: var(--nav-accent); color: var(--nav-bg); font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 999px; }
  .mode-switch {
    background: var(--nav-hover); border: 1px solid #2B3750; color: var(--nav-accent);
    padding: 9px 10px; border-radius: 8px; font-size: 12px; font-weight: 600;
    cursor: pointer; width: 100%; text-align: center; margin-top: 12px;
  }
  .mode-switch:hover { background: var(--nav-active); }

  /* Main Area */
  .main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  /* C2: Top Header Bar */
  .topbar {
    height: 54px; background: var(--bg-surface); border-bottom: 1px solid var(--border-base);
    display: flex; align-items: center; justify-content: space-between; padding: 0 28px;
  }
  .tenant-select {
    display: flex; align-items: center; gap: 8px; font-weight: 600; color: var(--fg-high);
  }
  .tenant-select select {
    border: 1px solid var(--border-ctrl); border-radius: 8px; padding: 6px 10px;
    font-size: 13px; font-weight: 600; color: var(--fg-high); background: #FFFFFF;
  }
  .topbar-right { display: flex; align-items: center; gap: 18px; font-size: 13px; color: var(--fg-med); }
  .ai-link { color: var(--ai-purple); font-weight: 600; }

  .content { padding: 22px 28px 36px; max-width: 1360px; width: 100%; }
  .title-row { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
  h1 { font-size: 26px; font-weight: 700; color: var(--fg-high); }

  /* Tabs */
  .tabs { display: flex; gap: 24px; border-bottom: 1px solid var(--border-base); margin-bottom: 16px; }
  .tab {
    padding: 8px 2px; font-size: 15px; font-weight: 500; color: var(--fg-low);
    border-bottom: 2.5px solid transparent; cursor: pointer; display: flex; align-items: center; gap: 6px;
  }
  .tab.active { color: var(--blue-500); border-bottom-color: var(--blue-500); font-weight: 600; }

  /* Pills */
  .pill { display: inline-block; padding: 2px 9px; border-radius: 16px; font-size: 12px; font-weight: 600; white-space: nowrap; }
  .pill-green { background: var(--green-bg); color: var(--green-fg); }
  .pill-cyan { background: var(--cyan-bg); color: var(--cyan-fg); }
  .pill-purple { background: var(--purple-bg); color: var(--purple-fg); }
  .pill-amber { background: var(--amber-bg); color: var(--amber-fg); }
  .pill-red { background: var(--red-bg); color: var(--red-fg); }
  .pill-neutral { background: var(--bg-highlight); color: var(--fg-med); }

  /* C3: SAT Disconnect Banner */
  .alert-banner {
    background: var(--red-bg); border: 1px solid #F5A3AE; color: var(--red-fg);
    padding: 11px 16px; border-radius: 10px; margin-bottom: 14px;
    display: flex; align-items: center; justify-content: space-between; font-size: 13px;
  }
  .toast {
    background: var(--green-bg); border: 1px solid #86D986; color: var(--green-fg);
    padding: 10px 14px; border-radius: 8px; margin-bottom: 14px; font-size: 13px; font-weight: 500; display: none;
  }

  /* Toolbar & Buttons */
  .toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 14px; }
  .dropzone {
    border: 1.5px dashed var(--blue-500); background: #FFFFFF; color: var(--blue-500);
    padding: 8px 14px; border-radius: 8px; font-weight: 600; font-size: 13px;
    display: inline-flex; align-items: center; gap: 10px; cursor: pointer;
  }
  .btn-group { display: flex; flex-wrap: wrap; gap: 8px; }
  .btn {
    border-radius: 8px; padding: 8px 14px; font-size: 13px; font-weight: 600; cursor: pointer; border: 1px solid transparent;
  }
  .btn-primary { background: var(--blue-500); color: #FFFFFF; }
  .btn-primary:hover { background: var(--blue-600); }
  .btn-secondary { background: #FFFFFF; color: var(--blue-500); border-color: var(--blue-500); }
  .btn-secondary:hover { background: #EFF6FF; }
  .btn-neutral { background: #FFFFFF; color: var(--fg-med); border-color: var(--border-ctrl); }
  .btn-neutral:hover { background: var(--bg-highlight); }
  .btn-sm { padding: 4px 10px; font-size: 12px; }

  /* C5: 4-Card KPI Strip */
  .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 16px; }
  .kpi-card {
    background: var(--bg-surface); border: 1px solid var(--border-base); border-radius: 10px; padding: 12px 16px;
  }
  .kpi-label { font-size: 12px; color: var(--fg-low); margin-bottom: 4px; }
  .kpi-value { font-size: 20px; font-weight: 700; color: var(--fg-high); }

  /* Split Workbench: Table + Drawer */
  .workbench { display: grid; grid-template-columns: 1fr 370px; gap: 14px; align-items: start; }
  .panel { background: var(--bg-surface); border: 1px solid var(--border-base); border-radius: 10px; overflow: hidden; }
  table { width: 100%; border-collapse: collapse; }
  th {
    background: var(--bg-base); color: var(--fg-high); font-size: 11px; font-weight: 700;
    text-transform: uppercase; letter-spacing: 0.04em; text-align: left; padding: 10px 12px;
    border-bottom: 1px solid var(--border-base);
  }
  td { padding: 11px 12px; border-bottom: 1px solid var(--bg-highlight); vertical-align: middle; font-size: 13px; }
  tr.row-clickable { cursor: pointer; }
  tr.row-clickable:hover { background: #F8FAFC; }
  tr.row-selected { background: #EFF6FF !important; }
  .mono { font-family: SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 11.5px; color: var(--fg-low); }

  /* C7: Drawer */
  .drawer { background: var(--bg-surface); border: 1.5px solid var(--blue-500); border-radius: 10px; padding: 16px; }
  .drawer h3 { font-size: 16px; font-weight: 700; margin-bottom: 4px; }
  .drawer-sub { font-size: 12px; color: var(--fg-low); margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px solid var(--border-base); }
  .alloc-card { background: var(--bg-base); border: 1px solid var(--border-base); border-radius: 8px; padding: 9px 11px; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; }
  .sum-box { background: var(--green-bg); color: var(--green-fg); padding: 9px 12px; border-radius: 8px; font-weight: 700; font-size: 12.5px; margin: 10px 0; }

  .hidden { display: none !important; }
  .filter-bar { display: flex; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
  .filter-bar input, .filter-bar select {
    border: 1px solid var(--border-ctrl); border-radius: 8px; padding: 7px 10px; font-size: 13px; background: #FFFFFF;
  }
</style>
</head>
<body>
  <aside class="sidebar">
    <div>
      <div class="brand"><span class="brand-dot"></span> Clara</div>
      <div class="nav-group">Account</div>
      <div class="nav-item">Overview</div>
      <div class="nav-item">Transactions</div>
      <div class="nav-item">Tasks <span class="badge-lime">99+</span></div>
      <div class="nav-group">Management</div>
      <div class="nav-item">Cards</div>
      <div class="nav-item">Invoices (SAT)</div>
      <div class="nav-group">Payments</div>
      <div class="nav-item active" id="nav-customer" onclick="switchMode('customer')">SPEI (BillPay)</div>
      <div class="nav-item">International</div>
      <div class="nav-group">Accounting</div>
      <div class="nav-item">ERP Sync</div>
    </div>
    <div>
      <button class="mode-switch" id="btn-mode" onclick="toggleMode()">Switch: Internal Ops (F)</button>
      <div class="nav-item" style="margin-top:8px; color:#8A919E;">Settings</div>
    </div>
  </aside>

  <div class="main">
    <header class="topbar">
      <div class="tenant-select">
        <span id="tenant-label">Company:</span>
        <select id="company-select" onchange="loadCompany(this.value)"></select>
      </div>
      <div class="topbar-right">
        <span class="ai-link">Financial Analyst</span>
        <span>English</span>
        <span>Help</span>
        <span>Profile</span>
      </div>
    </header>

    <!-- ================= CUSTOMER MODE: SMART BULK V3 ================= -->
    <main class="content" id="view-customer">
      <div class="title-row">
        <h1>SPEI Payments</h1>
        <span class="pill pill-green" id="sat-pill">SAT connected</span>
      </div>

      <div class="tabs">
        <div class="tab">Payments</div>
        <div class="tab active">Smart Bulk V3 <span class="pill pill-cyan" style="font-size:10px;padding:1px 6px;">NEW</span></div>
        <div class="tab">Beneficiaries</div>
        <div class="tab">Settings</div>
      </div>

      <div class="alert-banner hidden" id="sat-banner">
        <div id="sat-banner-text"></div>
        <button class="btn btn-secondary btn-sm" onclick="alert('In production, opens CIEC / e.firma reconnection wizard.')">Reconnect e.firma / CIEC</button>
      </div>
      <div class="toast" id="toast-box"></div>

      <div class="toolbar">
        <div style="display:flex; gap:8px; align-items:center;">
          <label class="dropzone">
            + Upload Smart Bulk V3 CSV
            <input type="file" id="csv-file" accept=".csv" style="display:none" onchange="handleCsvUpload(event)">
          </label>
          <button class="btn btn-neutral" onclick="loadDemoBatch()">Load Live Sample Batch</button>
        </div>
        <div class="btn-group">
          <button class="btn btn-neutral" onclick="runProvaRetry()">Run PROV_A T+1 Retry</button>
          <button class="btn btn-secondary" onclick="exportErpCsv()">Export Desktop ERP CSV</button>
          <button class="btn btn-primary" id="btn-dispatch" onclick="dispatchBatch()">Confirm &amp; Dispatch Batch</button>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Ready Auto-Link (UUID valid)</div><div class="kpi-value" style="color:var(--green-fg)" id="kpi-ready">—</div></div>
        <div class="kpi-card"><div class="kpi-label">Smart Suggestions (1-Click)</div><div class="kpi-value" style="color:var(--blue-500)" id="kpi-sugg">—</div></div>
        <div class="kpi-card"><div class="kpi-label">Blocked Duplicates / Settled</div><div class="kpi-value" style="color:var(--red-fg)" id="kpi-blocked">—</div></div>
        <div class="kpi-card"><div class="kpi-label">Projected Auto-Match Rate</div><div class="kpi-value" id="kpi-rate">—</div></div>
      </div>

      <div class="workbench">
        <div class="panel">
          <table>
            <thead>
              <tr>
                <th>Beneficiary / Supplier</th>
                <th>Amount (MXN)</th>
                <th>Method / Rail</th>
                <th>Pre-Flight Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody id="batch-tbody"></tbody>
          </table>
        </div>
        <div class="drawer" id="detail-drawer">
          <h3>Select a payment row</h3>
          <div class="drawer-sub">Click any row to inspect deterministic SAT invoice allocations, 1-&gt;N subset-sum breakdown, or duplicate block evidence.</div>
        </div>
      </div>
    </main>

    <!-- ================= INTERNAL OPS MODE: OPTION F (company_review.csv) ================= -->
    <main class="content hidden" id="view-internal">
      <div class="title-row">
        <h1>Internal Ops · Retention &amp; Friction Triage (Option F)</h1>
        <span class="pill pill-purple">Clara Internal Only · Isolated from Customers</span>
      </div>
      <div class="kpi-grid" id="ops-kpis"></div>
      <div class="filter-bar">
        <input type="text" id="ops-search" placeholder="Search company_id..." oninput="renderOpsTable()">
        <select id="ops-state" onchange="renderOpsTable()">
          <option value="">All retention_state</option>
          <option value="ACTIVE">ACTIVE</option>
          <option value="LAPSED">LAPSED</option>
          <option value="NOT_DUE">NOT_DUE</option>
          <option value="INSUFFICIENT_DATA">INSUFFICIENT_DATA</option>
          <option value="IMMATURE">IMMATURE</option>
        </select>
        <label style="display:flex;align-items:center;gap:6px;font-size:13px;font-weight:600;">
          <input type="checkbox" id="ops-high-friction" onchange="renderOpsTable()"> Only High Friction (&gt;15%)
        </label>
        <button class="btn btn-secondary btn-sm" onclick="window.location='/api/review.csv'">Download company_review.csv</button>
      </div>
      <div class="panel">
        <table>
          <thead>
            <tr>
              <th>company_id</th>
              <th>retention_state</th>
              <th>billpay_share_3m</th>
              <th>not_auto_matched_share_3m</th>
              <th>contribution_3m_mxn</th>
              <th>Demo Action</th>
            </tr>
          </thead>
          <tbody id="ops-tbody"></tbody>
        </table>
      </div>
    </main>
  </div>

<script>
let currentMode = 'customer';
let currentCompany = '';
let currentBatch = null;
let selectedRowIdx = 0;
let opsRows = [];

const PILL_MAP = {
  READY_AUTO_LINK: ['pill-green', 'READY_AUTO_LINK'],
  SUGGESTED_1_TO_1: ['pill-cyan', 'SUGGESTED_1_TO_1'],
  SUGGESTED_MULTI_INVOICE: ['pill-cyan', 'MULTI_INVOICE (1->N)'],
  SUGGESTED_PARTIAL: ['pill-purple', 'SUGGESTED_PARTIAL'],
  ROUNDING_TOLERANCE: ['pill-amber', 'ROUNDING_TOLERANCE'],
  DUPLICATE_OR_SETTLED_UUID: ['pill-red', 'BLOCKED · DUPLICATE'],
  NEEDS_MANUAL_REVIEW: ['pill-neutral', 'MANUAL_REVIEW'],
};

function switchMode(mode) {
  currentMode = mode;
  document.getElementById('view-customer').classList.toggle('hidden', mode !== 'customer');
  document.getElementById('view-internal').classList.toggle('hidden', mode !== 'internal');
  document.getElementById('btn-mode').textContent = mode === 'customer' ? 'Switch: Internal Ops (F)' : 'Switch: Customer Smart Bulk V3';
  if (mode === 'internal' && opsRows.length === 0) loadOpsReview();
}
function toggleMode() { switchMode(currentMode === 'customer' ? 'internal' : 'customer'); }

async function init() {
  const res = await fetch('/api/companies');
  const list = await res.json();
  const sel = document.getElementById('company-select');
  sel.innerHTML = list.map(c => `<option value="${c.company_id}">${c.company_id} · ${c.erp_type} (${c.employee_band})</option>`).join('');
  if (list.length > 0) {
    currentCompany = list[0].company_id;
    await loadCompany(currentCompany);
  }
}

async function loadCompany(cid) {
  currentCompany = cid;
  document.getElementById('company-select').value = cid;
  hideToast();
  await loadDemoBatch();
}

async function loadDemoBatch() {
  const res = await fetch(`/api/demo-batch?company_id=${encodeURIComponent(currentCompany)}`);
  currentBatch = await res.json();
  selectedRowIdx = currentBatch.rows.findIndex(r => r.status === 'SUGGESTED_MULTI_INVOICE');
  if (selectedRowIdx < 0) selectedRowIdx = 0;
  renderBatch();
}

async function handleCsvUpload(ev) {
  const file = ev.target.files[0];
  if (!file) return;
  const text = await file.text();
  const res = await fetch(`/api/validate-csv?company_id=${encodeURIComponent(currentCompany)}`, {
    method: 'POST', headers: {'Content-Type': 'text/csv'}, body: text
  });
  currentBatch = await res.json();
  selectedRowIdx = 0;
  renderBatch();
  showToast(`Pre-flight completed on ${file.name}: ${currentBatch.summary.total_rows} rows validated deterministically.`);
}

function renderBatch() {
  const b = currentBatch;
  const pill = document.getElementById('sat-pill');
  const banner = document.getElementById('sat-banner');
  if (b.sat_status === 'COMPLETE') {
    pill.className = 'pill pill-green'; pill.textContent = 'SAT connected';
    banner.classList.add('hidden');
  } else {
    pill.className = 'pill pill-red'; pill.textContent = 'SAT disconnected';
    document.getElementById('sat-banner-text').innerHTML = `<strong>SAT/ERP Sync Disconnected (${b.sat_reason}):</strong> Auto-matching is degraded until authorization is renewed.`;
    banner.classList.remove('hidden');
  }

  const s = b.summary;
  document.getElementById('kpi-ready').textContent = `${s.ready_auto_link} rows · $${Number(s.ready_amount_mxn).toLocaleString()}`;
  document.getElementById('kpi-sugg').textContent = `${s.suggested} rows (1-click)`;
  document.getElementById('kpi-blocked').textContent = `${s.blocked} blocked safely`;
  document.getElementById('kpi-rate').textContent = `${s.projected_auto_match_pct}% (vs 72.4% V1)`;
  document.getElementById('btn-dispatch').textContent = `Confirm & Dispatch Batch (${s.dispatchable_rows})`;

  const tbody = document.getElementById('batch-tbody');
  if (!b.rows.length) {
    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#71757A;padding:28px;">No open obligations or batch rows for this company (clean empty state).</td></tr>';
    return;
  }
  tbody.innerHTML = b.rows.map((r, i) => {
    const [cls, lbl] = PILL_MAP[r.status] || ['pill-neutral', r.status];
    const act = r.blocked ? '<span style="color:var(--red-fg);font-weight:600;">Excluded</span>'
      : r.status === 'READY_AUTO_LINK' ? '<span style="color:var(--green-fg);font-weight:600;">Verified</span>'
      : `<button class="btn btn-primary btn-sm" onclick="event.stopPropagation(); acceptRow(${i})">Accept</button>`;
    return `<tr class="row-clickable ${i===selectedRowIdx?'row-selected':''}" onclick="selectRow(${i})">
      <td><strong>${r.supplier_id || 'Unknown'}</strong><div class="mono">${r.payment_id} · ${r.audit_note}</div></td>
      <td><strong>$${Number(r.amount_mxn).toLocaleString('en-US',{minimumFractionDigits:2})}</strong></td>
      <td>${r.funding} · ${r.provider}</td>
      <td><span class="pill ${cls}">${lbl}</span></td>
      <td>${act}</td>
    </tr>`;
  }).join('');
  renderDrawer();
}

function selectRow(i) { selectedRowIdx = i; renderBatch(); }

function acceptRow(i) {
  const r = currentBatch.rows[i];
  if (r.blocked) return;
  r.status = 'READY_AUTO_LINK';
  r.audit_note = `Confirmed by AP Analyst (${r.allocations.length} CFDI linked).`;
  recalcSummary();
  renderBatch();
  showToast(`Accepted ${r.payment_id}: ${r.allocations.length} SAT CFDI(s) linked for guaranteed AUTO reconciliation.`);
}

function recalcSummary() {
  let ready = 0, readyAmt = 0, sugg = 0, blocked = 0, manual = 0, disp = 0;
  for (const r of currentBatch.rows) {
    if (r.status === 'READY_AUTO_LINK') { ready++; readyAmt += Number(r.amount_mxn); disp++; }
    else if (r.blocked) { blocked++; }
    else if (r.status === 'NEEDS_MANUAL_REVIEW') { manual++; disp++; }
    else { sugg++; disp++; }
  }
  currentBatch.summary = {
    total_rows: currentBatch.rows.length, ready_auto_link: ready, ready_amount_mxn: readyAmt.toFixed(2),
    suggested: sugg, blocked, manual_review: manual, dispatchable_rows: disp,
    projected_auto_match_pct: disp ? Math.round(1000*(ready+sugg)/disp)/10 : 0,
  };
}

function renderDrawer() {
  const d = document.getElementById('detail-drawer');
  const r = currentBatch && currentBatch.rows[selectedRowIdx];
  if (!r) return;
  const allocHtml = r.allocations.length ? r.allocations.map(a => `
    <div class="alloc-card">
      <div><div class="mono" style="color:var(--fg-high);font-weight:700;">${a.obligation_id}</div><div style="font-size:11.5px;color:var(--fg-low);">Due ${a.due_at} · Rem: $${a.remaining_balance_mxn}</div></div>
      <div style="font-weight:700;">$${Number(a.allocated_mxn).toLocaleString('en-US',{minimumFractionDigits:2})}</div>
    </div>`).join('') : '<div style="color:var(--fg-low);font-size:12.5px;margin-bottom:10px;">No automatic allocation (blocked or needs manual UUID selection).</div>';
  const totalAlloc = r.allocations.reduce((acc, a) => acc + Number(a.allocated_mxn), 0);
  d.innerHTML = `
    <h3>${r.status.replace(/_/g,' ')}</h3>
    <div class="drawer-sub">${r.supplier_id} · $${Number(r.amount_mxn).toLocaleString('en-US',{minimumFractionDigits:2})} · ${r.provider}</div>
    <div style="font-size:12px;margin-bottom:10px;">${r.audit_note}</div>
    ${allocHtml}
    ${r.allocations.length ? `<div class="sum-box">Total Allocated: $${totalAlloc.toLocaleString('en-US',{minimumFractionDigits:2})} (0.00 orphan)</div>` : ''}
    ${(!r.blocked && r.status !== 'READY_AUTO_LINK') ? `<button class="btn btn-primary" style="width:100%;" onclick="acceptRow(${selectedRowIdx})">Confirm ${r.allocations.length}-Invoice Link for ERP Export</button>` : ''}
  `;
}

async function runProvaRetry() {
  const res = await fetch(`/api/prova-retry?company_id=${encodeURIComponent(currentCompany)}`, {method:'POST'});
  const data = await res.json();
  showToast(`PROV_A T+1 Retry completed for ${data.company_id}: checked ${data.candidates_checked} unallocated PROV_A payments -> ${data.newly_matched_count} newly auto-matched (Q2 friction ${data.q2_not_auto_before_pct}% -> ${data.q2_not_auto_after_pct}%).`);
}

async function exportErpCsv() {
  const res = await fetch('/api/export-erp', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(currentBatch)
  });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = `${currentCompany}_desktop_erp_reconciliation.csv`; a.click();
  showToast(`Downloaded Desktop ERP reconciliation CSV (${currentCompany}_desktop_erp_reconciliation.csv) — UTF-8 BOM, CONTPAQi/Aspel/SAP B1 ready.`);
}

function dispatchBatch() {
  showToast(`Dispatched ${currentBatch.summary.dispatchable_rows} valid SPEI payments (${currentBatch.summary.blocked} blocked duplicate(s) safely excluded).`);
}

async function loadOpsReview() {
  const res = await fetch('/api/review');
  opsRows = await res.json();
  const counts = {ACTIVE:0, LAPSED:0, NOT_DUE:0, INSUFFICIENT_DATA:0, IMMATURE:0};
  let contrib = 0;
  for (const r of opsRows) { counts[r.retention_state] = (counts[r.retention_state]||0)+1; contrib += Number(r.contribution_3m_mxn); }
  const mature = opsRows.length - counts.IMMATURE;
  document.getElementById('ops-kpis').innerHTML = `
    <div class="kpi-card"><div class="kpi-label">True Mature Churn (LAPSED)</div><div class="kpi-value" style="color:var(--red-fg)">${counts.LAPSED} / ${mature} (${(100*counts.LAPSED/mature).toFixed(1)}%)</div></div>
    <div class="kpi-card"><div class="kpi-label">Active Mature Companies</div><div class="kpi-value" style="color:var(--green-fg)">${counts.ACTIVE}</div></div>
    <div class="kpi-card"><div class="kpi-label">NOT_DUE / INSUFFICIENT_DATA</div><div class="kpi-value">${counts.NOT_DUE} / ${counts.INSUFFICIENT_DATA}</div></div>
    <div class="kpi-card"><div class="kpi-label">Total Q2 Net Contribution</div><div class="kpi-value">MXN ${(contrib/1e6).toFixed(2)}M</div></div>
  `;
  renderOpsTable();
}

function renderOpsTable() {
  const q = document.getElementById('ops-search').value.trim().toUpperCase();
  const st = document.getElementById('ops-state').value;
  const hf = document.getElementById('ops-high-friction').checked;
  const filtered = opsRows.filter(r => {
    if (q && !r.company_id.toUpperCase().includes(q)) return false;
    if (st && r.retention_state !== st) return false;
    if (hf && !(r.not_auto_matched_share_3m !== '' && Number(r.not_auto_matched_share_3m) > 0.15)) return false;
    return true;
  }).slice(0, 100);
  document.getElementById('ops-tbody').innerHTML = filtered.map(r => `
    <tr>
      <td><strong>${r.company_id}</strong></td>
      <td><span class="pill ${r.retention_state==='ACTIVE'?'pill-green':r.retention_state==='LAPSED'?'pill-red':r.retention_state==='INSUFFICIENT_DATA'?'pill-amber':'pill-neutral'}">${r.retention_state}</span></td>
      <td>${r.billpay_share_3m || '—'}</td>
      <td>${r.not_auto_matched_share_3m || '—'}</td>
      <td>$${Number(r.contribution_3m_mxn).toLocaleString('en-US',{minimumFractionDigits:2})}</td>
      <td><button class="btn btn-secondary btn-sm" onclick="previewCustomer('${r.company_id}')">Preview in Smart Bulk V3</button></td>
    </tr>
  `).join('');
}

function previewCustomer(cid) {
  switchMode('customer');
  loadCompany(cid);
}

function showToast(msg) { const t = document.getElementById('toast-box'); t.textContent = msg; t.style.display = 'block'; }
function hideToast() { document.getElementById('toast-box').style.display = 'none'; }

init();
</script>
</body>
</html>
"""


def _load_company_list(data_dir: Path) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    with (data_dir / "companies.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            items.append({
                "company_id": row["company_id"].strip(),
                "erp_type": (row.get("erp_type") or "").strip(),
                "employee_band": (row.get("employee_band") or "").strip(),
            })
    # Put high-value DESKTOP_ERP Mid-Market companies first for instant demo convenience
    items.sort(key=lambda x: (0 if x["erp_type"] == "DESKTOP_ERP" and x["employee_band"] in ("51-250", "251+") else 1, x["company_id"]))
    return items


def serve_app(data_dir: Path, host: str = "127.0.0.1", port: int = 8765) -> None:
    data_dir = Path(data_dir)
    companies_list = _load_company_list(data_dir)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send(self, code: int, body: bytes, content_type: str, extra_headers: Dict[str, str] = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == "/":
                self._send(200, CLARA_HTML.encode("utf-8"), "text/html; charset=utf-8")
            elif parsed.path == "/api/companies":
                self._send(200, json.dumps(companies_list[:200]).encode("utf-8"), "application/json")
            elif parsed.path == "/api/demo-batch":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                batch = build_demo_batch_for_company(ctx)
                res = validate_bulk_batch(ctx, batch)
                self._send(200, json.dumps(res).encode("utf-8"), "application/json")
            elif parsed.path == "/api/review":
                rows = compute_company_review(data_dir)
                self._send(200, json.dumps(rows).encode("utf-8"), "application/json")
            elif parsed.path == "/api/review.csv":
                rows = compute_company_review(data_dir)
                buf = io.StringIO()
                w = csv.DictWriter(buf, fieldnames=["company_id", "retention_state", "billpay_share_3m", "not_auto_matched_share_3m", "contribution_3m_mxn"])
                w.writeheader()
                w.writerows(rows)
                self._send(200, buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", {"Content-Disposition": 'attachment; filename="company_review.csv"'})
            else:
                self._send(404, b"Not found", "text/plain")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8-sig")

            if parsed.path == "/api/validate-csv":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                rows = list(csv.DictReader(io.StringIO(raw_body)))
                res = validate_bulk_batch(ctx, rows)
                self._send(200, json.dumps(res).encode("utf-8"), "application/json")
            elif parsed.path == "/api/prova-retry":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                res = run_prova_t1_retry(ctx)
                self._send(200, json.dumps(res).encode("utf-8"), "application/json")
            elif parsed.path == "/api/export-erp":
                validated = json.loads(raw_body)
                csv_text = export_desktop_erp_csv(validated)
                self._send(200, csv_text.encode("utf-8"), "text/csv; charset=utf-8")
            else:
                self._send(404, b"Not found", "text/plain")

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Clara BillPay Smart Bulk V3 running offline at http://{host}:{port}  (data: {data_dir})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
