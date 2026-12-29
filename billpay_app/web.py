"""
Pixel-faithful Clara BillPay Local Web App (Python 3.9+ stdlib, 100% offline).
Replicates Clara's live design system:
  - 4-point Clara star SVG mark, line SVG icons, accordion sidebar (#011131, 200px)
  - Clean white canvas (#FFFFFF), borderless Facturas-style 4-KPI strip
  - Sentence-case Clara status pills (zero ALL_CAPS_SNAKE_CASE in customer UI)
  - Full-width table + smooth slide-over detail drawer (220ms cubic-bezier)
  - Working Payments tab (real historical SPEI payments) + Smart Bulk V3 tab + isolated Internal Ops (Option F)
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

CLARA_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Clara · SPEI Payments — Smart Bulk V3</title>
<style>
  :root {
    --nav-bg: #011131; --nav-hover: #19253E; --nav-active: #2B3750;
    --nav-accent: #A4EB71; --nav-fg-low: #8A919E;
    --bg-base: #FFFFFF; --bg-subtle: #F9FAFC; --bg-highlight: #F3F5F8;
    --border-base: #DDE0E4; --border-ctrl: #B9BCC1;
    --blue-500: #0853B6; --blue-600: #00449D; --ai-purple: #5353FA;
    --fg-high: #13171C; --fg-med: #3E4349; --fg-low: #71757A;
    --green-bg: #CFF1CF; --green-fg: #125800;
    --cyan-bg: #CAEAFF; --cyan-fg: #004F77;
    --purple-bg: #EBE0FF; --purple-fg: #4E2F89;
    --amber-bg: #FFF5D0; --amber-fg: #6B3B00;
    --red-bg: #FFDBDB; --red-fg: #890619;
    --ease: cubic-bezier(0.22, 1, 0.36, 1);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "DM Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    background: var(--bg-base); color: var(--fg-high);
    display: flex; min-height: 100vh; font-size: 14px; line-height: 1.45;
    -webkit-font-smoothing: antialiased;
  }

  /* ===== CLARA LEFT SIDEBAR (#011131, 200px) ===== */
  .sidebar {
    width: 204px; min-width: 204px; background: var(--nav-bg); color: #FFFFFF;
    display: flex; flex-direction: column; justify-content: space-between;
    padding: 14px 0 12px; user-select: none;
  }
  .sidebar-top { display: flex; align-items: center; justify-content: space-between; padding: 2px 16px 18px; }
  .clara-star { width: 22px; height: 22px; color: #FFFFFF; }
  .collapse-ic { color: #8A919E; width: 16px; height: 16px; }
  .nav-section {
    display: flex; align-items: center; justify-content: space-between;
    padding: 9px 16px; color: #E2E8F0; font-size: 13.5px; font-weight: 500;
    cursor: pointer; transition: background 150ms ease, color 150ms ease;
  }
  .nav-section:hover { background: var(--nav-hover); color: #FFFFFF; }
  .nav-section-left { display: flex; align-items: center; gap: 10px; }
  .nav-ic { width: 16px; height: 16px; stroke: currentColor; fill: none; stroke-width: 1.7; opacity: 0.85; }
  .chev { width: 13px; height: 13px; stroke: #8A919E; fill: none; stroke-width: 1.8; transition: transform 180ms var(--ease); }
  .nav-sub {
    display: flex; align-items: center; justify-content: space-between;
    padding: 8px 16px 8px 42px; font-size: 13px; color: #CBD5E1;
    cursor: pointer; transition: background 150ms ease, color 150ms ease; position: relative;
  }
  .nav-sub:hover { background: var(--nav-hover); color: #FFFFFF; }
  .nav-sub.active { background: var(--nav-active); color: #FFFFFF; font-weight: 600; }
  .nav-sub.active::before {
    content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--nav-accent);
  }
  .badge-lime { background: var(--nav-accent); color: var(--nav-bg); font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 999px; }
  .sidebar-bottom { border-top: 1px solid rgba(255,255,255,0.08); padding-top: 8px; }

  /* ===== MAIN SHELL & TOPBAR ===== */
  .main { flex: 1; display: flex; flex-direction: column; min-width: 0; background: #FFFFFF; }
  .topbar {
    height: 54px; background: #FFFFFF; border-bottom: 1px solid var(--border-base);
    display: flex; align-items: center; justify-content: space-between; padding: 0 32px;
  }
  .company-picker {
    display: inline-flex; align-items: center; gap: 7px; padding: 6px 10px; border-radius: 8px;
    transition: background 150ms ease;
  }
  .company-picker:hover { background: var(--bg-highlight); }
  .company-picker select {
    border: none; background: transparent; font-family: inherit; font-size: 14px; font-weight: 500;
    color: var(--fg-high); cursor: pointer; outline: none; padding-right: 4px;
  }
  .topbar-right { display: flex; align-items: center; gap: 22px; font-size: 13.5px; color: var(--fg-med); }
  .topbar-link { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; transition: opacity 150ms ease; }
  .topbar-link:hover { opacity: 0.75; }
  .ai-link { color: var(--ai-purple); font-weight: 500; }

  /* ===== CONTENT AREA ===== */
  .content {
    padding: 26px 36px 48px; max-width: 1320px; width: 100%;
    animation: fadeIn 200ms var(--ease);
  }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: translateY(0); } }
  .page-header { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }
  h1 { font-size: 28px; font-weight: 600; color: var(--fg-high); letter-spacing: -0.02em; }

  /* Level-1 Underline Tabs */
  .tabs { display: flex; gap: 26px; border-bottom: 1px solid var(--border-base); margin-bottom: 22px; }
  .tab {
    padding: 10px 2px; font-size: 15px; font-weight: 500; color: var(--fg-low);
    border-bottom: 2.5px solid transparent; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
    transition: color 160ms ease, border-color 180ms var(--ease);
  }
  .tab:hover { color: var(--fg-high); }
  .tab.active { color: var(--blue-500); border-bottom-color: var(--blue-500); font-weight: 600; }

  /* Level-2 Sub-tabs (Clara style) */
  .subtabs { display: flex; gap: 20px; margin-bottom: 14px; border-bottom: 1px solid var(--bg-highlight); }
  .subtab {
    padding: 7px 2px 9px; font-size: 13.5px; font-weight: 500; color: var(--fg-low);
    border-bottom: 2px solid transparent; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
    transition: color 150ms ease, border-color 180ms var(--ease);
  }
  .subtab:hover { color: var(--fg-high); }
  .subtab.active { color: var(--blue-500); border-bottom-color: var(--blue-500); }
  .count-chip {
    background: var(--cyan-bg); color: var(--cyan-fg); font-size: 11.5px; font-weight: 600;
    padding: 1px 6px; border-radius: 10px; transition: transform 180ms var(--ease);
  }

  /* Borderless Clara Facturas-Style KPI Strip */
  .kpi-strip { display: flex; gap: 44px; flex-wrap: wrap; margin-bottom: 22px; padding-bottom: 4px; }
  .kpi-item-label { font-size: 12.5px; color: var(--fg-low); margin-bottom: 3px; }
  .kpi-item-val { font-size: 21px; font-weight: 600; color: var(--fg-high); letter-spacing: -0.01em; transition: color 200ms ease; }

  /* Toolbar */
  .toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 18px; }
  .toolbar-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .toolbar-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .search-input {
    height: 40px; border: 1px solid var(--border-ctrl); border-radius: 8px; padding: 0 12px 0 34px;
    font-size: 14px; color: var(--fg-high); width: 250px; outline: none;
    background: #FFFFFF url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='15' height='15' viewBox='0 0 24 24' fill='none' stroke='%2371757A' stroke-width='2'%3E%3Ccircle cx='11' cy='11' r='8'/%3E%3Cpath d='m21 21-4.3-4.3'/%3E%3C/svg%3E") no-repeat 11px center;
    transition: border-color 150ms ease, box-shadow 150ms ease;
  }
  .search-input:focus { border-color: var(--blue-500); box-shadow: 0 0 0 3px rgba(8,83,182,0.12); }

  .btn {
    height: 40px; border-radius: 8px; padding: 0 15px; font-family: inherit; font-size: 14px; font-weight: 500;
    cursor: pointer; display: inline-flex; align-items: center; gap: 7px; border: 1px solid transparent;
    transition: background 150ms ease, border-color 150ms ease, transform 100ms ease, box-shadow 150ms ease;
  }
  .btn:active { transform: scale(0.98); }
  .btn-primary { background: var(--blue-500); color: #FFFFFF; }
  .btn-primary:hover { background: var(--blue-600); }
  .btn-secondary { background: #FFFFFF; color: var(--blue-500); border-color: var(--blue-500); }
  .btn-secondary:hover { background: #F0F6FF; }
  .btn-ghost { background: #FFFFFF; color: var(--fg-med); border-color: var(--border-ctrl); }
  .btn-ghost:hover { background: var(--bg-highlight); }
  .btn-sm { height: 30px; padding: 0 11px; font-size: 12.5px; border-radius: 6px; }

  /* Pills (Exact Clara Soft Pastels) */
  .pill { display: inline-flex; align-items: center; padding: 2px 10px; border-radius: 16px; font-size: 12.5px; font-weight: 500; white-space: nowrap; transition: all 180ms ease; }
  .pill-green { background: var(--green-bg); color: var(--green-fg); }
  .pill-cyan { background: var(--cyan-bg); color: var(--cyan-fg); }
  .pill-purple { background: var(--purple-bg); color: var(--purple-fg); }
  .pill-amber { background: var(--amber-bg); color: var(--amber-fg); }
  .pill-red { background: var(--red-bg); color: var(--red-fg); }
  .pill-neutral { background: var(--bg-highlight); color: var(--fg-med); }

  /* Alert Banner & Toast */
  .alert-banner {
    background: var(--red-bg); color: var(--red-fg); padding: 11px 16px; border-radius: 8px;
    margin-bottom: 16px; display: flex; align-items: center; justify-content: space-between; font-size: 13.5px;
    animation: slideDown 220ms var(--ease);
  }
  .toast {
    position: fixed; top: 68px; right: 32px; z-index: 90;
    background: #011131; color: #FFFFFF; padding: 12px 18px; border-radius: 10px;
    box-shadow: 0 10px 24px rgba(1,17,49,0.22); font-size: 13.5px; max-width: 460px;
    opacity: 0; transform: translateY(-10px); pointer-events: none;
    transition: opacity 220ms var(--ease), transform 220ms var(--ease);
    display: flex; align-items: center; gap: 10px;
  }
  .toast.show { opacity: 1; transform: translateY(0); pointer-events: auto; }
  .toast-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--nav-accent); flex-shrink: 0; }
  @keyframes slideDown { from { opacity: 0; transform: translateY(-6px); } to { opacity: 1; transform: translateY(0); } }

  /* Full-Width Clean Clara Table */
  table { width: 100%; border-collapse: collapse; }
  th {
    font-size: 11.5px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em;
    color: var(--fg-high); text-align: left; padding: 12px 14px;
    border-bottom: 1px solid var(--border-base); background: #FFFFFF;
  }
  td {
    padding: 14px 14px; border-bottom: 1px solid var(--bg-highlight);
    vertical-align: middle; font-size: 14px; color: var(--fg-med);
    transition: background 140ms ease;
  }
  tr.row-click { cursor: pointer; }
  tr.row-click:hover td { background: var(--bg-subtle); }
  tr.row-flash td { background: #ECFDF5 !important; }
  .cell-primary { color: var(--fg-high); font-weight: 500; }
  .cell-sub { font-size: 12px; color: var(--fg-low); margin-top: 2px; }
  .amount { text-align: right; font-variant-numeric: tabular-nums; color: var(--fg-high); font-weight: 500; }

  /* Slide-Over Detail Drawer (Smooth 220ms Transition) */
  .drawer-backdrop {
    position: fixed; inset: 0; background: rgba(1, 17, 49, 0.28); z-index: 60;
    opacity: 0; pointer-events: none; transition: opacity 220ms var(--ease);
  }
  .drawer-backdrop.open { opacity: 1; pointer-events: auto; }
  .slide-drawer {
    position: fixed; top: 0; right: 0; bottom: 0; width: 440px; max-width: 92vw;
    background: #FFFFFF; z-index: 70; padding: 26px 28px; overflow-y: auto;
    box-shadow: -8px 0 32px rgba(1, 17, 49, 0.14);
    transform: translateX(100%); transition: transform 240ms var(--ease);
    display: flex; flex-direction: column; justify-content: space-between;
  }
  .slide-drawer.open { transform: translateX(0); }
  .drawer-head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 16px; }
  .drawer-close {
    width: 32px; height: 32px; border-radius: 8px; border: none; background: transparent;
    color: var(--fg-low); font-size: 20px; cursor: pointer; transition: background 140ms ease;
  }
  .drawer-close:hover { background: var(--bg-highlight); color: var(--fg-high); }
  .drawer-amt { font-size: 28px; font-weight: 600; color: var(--fg-high); margin: 10px 0 4px; letter-spacing: -0.02em; }
  .kv-row { display: flex; justify-content: space-between; padding: 9px 0; border-bottom: 1px solid var(--bg-highlight); font-size: 13.5px; }
  .kv-k { color: var(--fg-low); }
  .kv-v { color: var(--fg-high); font-weight: 500; text-align: right; }
  .alloc-card {
    background: var(--bg-subtle); border: 1px solid var(--border-base); border-radius: 10px;
    padding: 11px 14px; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center;
  }
  .sum-banner {
    background: var(--green-bg); color: var(--green-fg); border-radius: 8px;
    padding: 10px 14px; font-size: 13px; font-weight: 600; margin: 12px 0;
  }
  .hidden { display: none !important; }
</style>
</head>
<body>
  <!-- ===== C1: CLARA LEFT SIDEBAR ===== -->
  <aside class="sidebar">
    <div>
      <div class="sidebar-top">
        <!-- Clara 4-point star SVG -->
        <svg class="clara-star" viewBox="0 0 28 28" fill="currentColor">
          <path d="M14 2C14.7 9.5 18.5 13.3 26 14C18.5 14.7 14.7 18.5 14 26C13.3 18.5 9.5 14.7 2 14C9.5 13.3 13.3 9.5 14 2Z"/>
        </svg>
        <svg class="collapse-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M11 17l-5-5 5-5M18 17V7"/></svg>
      </div>

      <div class="nav-section"><span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M3 21h18M5 21V7l7-4 7 4v14"/></svg>Account</span><svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></div>
      <div class="nav-section"><span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/></svg>Management</span><svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></div>
      <div class="nav-section"><span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/></svg>Digital account</span><svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></div>

      <div class="nav-section" style="color:#FFFFFF;"><span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M4 12h16M14 6l6 6-6 6"/></svg>Payments</span><svg class="chev" style="transform:rotate(180deg);" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></div>
      <div class="nav-sub active" id="nav-spei" onclick="switchWorkspace('customer')">SPEI</div>
      <div class="nav-sub">International</div>
      <div class="nav-sub">Services</div>

      <div class="nav-section"><span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>Accounting</span><svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></div>
      <div class="nav-section"><span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M12 2l3 7h7l-5.5 4.2L18.5 21 12 16.8 5.5 21l2-7.8L2 9h7z"/></svg>Benefits</span><svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></div>
    </div>

    <div class="sidebar-bottom">
      <div class="nav-section" id="nav-internal" onclick="switchWorkspace('internal')">
        <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M12 20V10M18 20V4M6 20v-4"/></svg>Internal Ops (F)</span>
        <span class="badge-lime">Ops</span>
      </div>
      <div class="nav-section"><span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33"/></svg>Settings</span><svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></div>
    </div>
  </aside>

  <!-- ===== MAIN AREA ===== -->
  <div class="main">
    <header class="topbar">
      <div class="company-picker">
        <svg class="nav-ic" style="color:#71757A;" viewBox="0 0 24 24"><path d="M3 21h18M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16"/></svg>
        <select id="company-select" onchange="loadCompany(this.value)"></select>
      </div>
      <div class="topbar-right">
        <span class="topbar-link ai-link"><svg class="nav-ic" style="color:#5353FA;" viewBox="0 0 24 24"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/></svg>Financial Analyst</span>
        <span class="topbar-link"><svg class="nav-ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10"/></svg>English</span>
        <span class="topbar-link"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3z"/></svg>Help</span>
        <span class="topbar-link"><svg class="nav-ic" viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M20 21a8 8 0 1 0-16 0"/></svg>My profile</span>
      </div>
    </header>

    <!-- Toast Notification -->
    <div class="toast" id="toast"><span class="toast-dot"></span><span id="toast-msg"></span></div>

    <!-- ================= CUSTOMER WORKSPACE: SPEI PAYMENTS ================= -->
    <main class="content" id="view-customer">
      <div class="page-header">
        <h1>SPEI Payments</h1>
        <span class="pill pill-green" id="sat-pill">SAT connected</span>
      </div>

      <div class="tabs">
        <div class="tab" id="tab-payments" onclick="switchSpeiTab('payments')">Payments</div>
        <div class="tab active" id="tab-bulkv3" onclick="switchSpeiTab('bulkv3')">Smart Bulk V3 <span class="count-chip">New</span></div>
        <div class="tab">Beneficiaries</div>
        <div class="tab">Settings</div>
      </div>

      <div class="alert-banner hidden" id="sat-banner">
        <span id="sat-banner-text"></span>
        <button class="btn btn-secondary btn-sm" onclick="showToast('In production, opens Clara SAT e.firma / CIEC reconnection flow.')">Reconnect SAT</button>
      </div>

      <!-- TAB: SMART BULK V3 -->
      <section id="panel-bulkv3">
        <div class="kpi-strip">
          <div><div class="kpi-item-label">Ready to auto-match</div><div class="kpi-item-val" id="kpi-ready">—</div></div>
          <div><div class="kpi-item-label">Smart suggestions</div><div class="kpi-item-val" style="color:var(--blue-500)" id="kpi-sugg">—</div></div>
          <div><div class="kpi-item-label">Blocked duplicates</div><div class="kpi-item-val" style="color:var(--red-fg)" id="kpi-blocked">—</div></div>
          <div><div class="kpi-item-label">Projected auto-match rate</div><div class="kpi-item-val" style="color:var(--green-fg)" id="kpi-rate">—</div></div>
        </div>

        <div class="toolbar">
          <div class="toolbar-left">
            <label class="btn btn-ghost" style="cursor:pointer;">
              <svg class="nav-ic" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/></svg>
              Upload bulk CSV
              <input type="file" accept=".csv" style="display:none" onchange="handleCsvUpload(event)">
            </label>
            <button class="btn btn-ghost" onclick="runProvaRetry()">Run Provider A T+1 Retry</button>
          </div>
          <div class="toolbar-right">
            <button class="btn btn-secondary" onclick="exportErpCsv()">
              <svg class="nav-ic" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>
              Export for ERP
            </button>
            <button class="btn btn-primary" id="btn-dispatch" onclick="dispatchBatch()">
              <svg class="nav-ic" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>
              Confirm &amp; send batch
            </button>
          </div>
        </div>

        <div class="subtabs">
          <div class="subtab active" id="st-all" onclick="setSubFilter('all')">All rows <span class="count-chip" id="cnt-all">0</span></div>
          <div class="subtab" id="st-review" onclick="setSubFilter('review')">Needs confirmation <span class="count-chip" id="cnt-review">0</span></div>
          <div class="subtab" id="st-ready" onclick="setSubFilter('ready')">Auto-matched <span class="count-chip" id="cnt-ready">0</span></div>
          <div class="subtab" id="st-blocked" onclick="setSubFilter('blocked')">Blocked <span class="count-chip" id="cnt-blocked">0</span></div>
        </div>

        <table>
          <thead>
            <tr>
              <th>Beneficiary</th>
              <th style="text-align:right;">Amount</th>
              <th>Method</th>
              <th>Reconciliation Status</th>
              <th style="text-align:right;">Action</th>
            </tr>
          </thead>
          <tbody id="batch-tbody"></tbody>
        </table>
      </section>

      <!-- TAB: PAYMENTS HISTORY (REAL HISTORICAL SPEI PAYMENTS) -->
      <section id="panel-payments" class="hidden">
        <div class="toolbar">
          <input class="search-input" type="text" id="hist-search" placeholder="Search payment or origin..." oninput="renderHistory()">
          <button class="btn btn-primary" onclick="switchSpeiTab('bulkv3')">+ New Smart Bulk V3 batch</button>
        </div>
        <table>
          <thead>
            <tr>
              <th>Payment ID</th>
              <th style="text-align:right;">Amount</th>
              <th>Date</th>
              <th>Origin</th>
              <th>Method</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody id="hist-tbody"></tbody>
        </table>
      </section>
    </main>

    <!-- ================= INTERNAL OPS WORKSPACE: OPTION F ================= -->
    <main class="content hidden" id="view-internal">
      <div class="page-header">
        <h1>Retention &amp; Friction Triage</h1>
        <span class="pill pill-purple">Clara Internal Only · Option F</span>
      </div>
      <div class="kpi-strip" id="ops-kpis"></div>
      <div class="toolbar">
        <div class="toolbar-left">
          <input class="search-input" type="text" id="ops-search" placeholder="Search company ID..." oninput="renderOpsTable()">
          <select id="ops-state" class="btn btn-ghost" onchange="renderOpsTable()">
            <option value="">All retention states</option>
            <option value="ACTIVE">Active</option>
            <option value="LAPSED">Lapsed (True churn)</option>
            <option value="NOT_DUE">Not due (Seasonal)</option>
            <option value="INSUFFICIENT_DATA">Insufficient data</option>
            <option value="IMMATURE">Immature (&lt;6 mo)</option>
          </select>
          <label style="display:inline-flex;align-items:center;gap:6px;font-size:13.5px;color:var(--fg-med);cursor:pointer;">
            <input type="checkbox" id="ops-hf" onchange="renderOpsTable()"> High friction (&gt;15%)
          </label>
        </div>
        <button class="btn btn-secondary" onclick="window.location='/api/review.csv'">Download company_review.csv</button>
      </div>
      <table>
        <thead>
          <tr>
            <th>Company</th>
            <th>Retention State</th>
            <th style="text-align:right;">BillPay Share (Q2)</th>
            <th style="text-align:right;">Not Auto-Matched (Q2)</th>
            <th style="text-align:right;">Q2 Contribution (MXN)</th>
            <th style="text-align:right;">Customer View</th>
          </tr>
        </thead>
        <tbody id="ops-tbody"></tbody>
      </table>
    </main>
  </div>

  <!-- ===== SMOOTH SLIDE-OVER DETAIL DRAWER ===== -->
  <div class="drawer-backdrop" id="drawer-bg" onclick="closeDrawer()"></div>
  <aside class="slide-drawer" id="slide-drawer">
    <div id="drawer-body"></div>
    <div id="drawer-footer" style="margin-top:20px;"></div>
  </aside>

<script>
let workspace = 'customer';
let speiTab = 'bulkv3';
let subFilter = 'all';
let currentCompany = '';
let currentBatch = null;
let histPayments = [];
let opsRows = [];
let toastTimer = null;

function pillForStatus(r) {
  const n = r.allocations ? r.allocations.length : 0;
  const map = {
    READY_AUTO_LINK: ['pill-green', 'Auto-matched'],
    SUGGESTED_1_TO_1: ['pill-cyan', 'Suggested match'],
    SUGGESTED_MULTI_INVOICE: ['pill-cyan', `Multi-invoice (${n})`],
    SUGGESTED_PARTIAL: ['pill-purple', 'Partial match'],
    ROUNDING_TOLERANCE: ['pill-amber', 'Rounding check'],
    DUPLICATE_OR_SETTLED_UUID: ['pill-red', 'Duplicate blocked'],
    NEEDS_MANUAL_REVIEW: ['pill-neutral', 'Needs review'],
  };
  return map[r.status] || ['pill-neutral', r.status];
}
function humanMethod(f, p) {
  const fund = f === 'CREDIT_LINE' ? 'Credit line' : 'Digital account';
  const prov = p === 'PROV_A' ? 'Provider A' : 'Provider B';
  return `${fund} · ${prov}`;
}
function fmtMxn(v) { return '$' + Number(v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }

function showToast(msg) {
  const el = document.getElementById('toast');
  document.getElementById('toast-msg').textContent = msg;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 4800);
}

function switchWorkspace(mode) {
  workspace = mode;
  closeDrawer();
  document.getElementById('view-customer').classList.toggle('hidden', mode !== 'customer');
  document.getElementById('view-internal').classList.toggle('hidden', mode !== 'internal');
  document.getElementById('nav-spei').classList.toggle('active', mode === 'customer');
  if (mode === 'internal' && opsRows.length === 0) loadOpsReview();
}

function switchSpeiTab(tab) {
  speiTab = tab;
  closeDrawer();
  document.getElementById('tab-payments').classList.toggle('active', tab === 'payments');
  document.getElementById('tab-bulkv3').classList.toggle('active', tab === 'bulkv3');
  document.getElementById('panel-payments').classList.toggle('hidden', tab !== 'payments');
  document.getElementById('panel-bulkv3').classList.toggle('hidden', tab !== 'bulkv3');
  if (tab === 'payments') loadHistory();
}

function setSubFilter(f) {
  subFilter = f;
  ['all','review','ready','blocked'].forEach(k => document.getElementById('st-'+k).classList.toggle('active', k === f));
  renderBatch();
}

async function init() {
  const res = await fetch('/api/companies');
  const list = await res.json();
  const sel = document.getElementById('company-select');
  sel.innerHTML = list.map(c => `<option value="${c.company_id}">${c.company_id} · ${c.erp_type.replace('_',' ')} (${c.employee_band})</option>`).join('');
  if (list.length) { currentCompany = list[0].company_id; await loadCompany(currentCompany); }
}

async function loadCompany(cid) {
  currentCompany = cid;
  document.getElementById('company-select').value = cid;
  closeDrawer();
  const res = await fetch(`/api/demo-batch?company_id=${encodeURIComponent(cid)}`);
  currentBatch = await res.json();
  renderBatch();
  if (speiTab === 'payments') loadHistory();
}

async function handleCsvUpload(ev) {
  const file = ev.target.files[0];
  if (!file) return;
  const text = await file.text();
  const res = await fetch(`/api/validate-csv?company_id=${encodeURIComponent(currentCompany)}`, {
    method: 'POST', headers: {'Content-Type': 'text/csv'}, body: text
  });
  currentBatch = await res.json();
  setSubFilter('all');
  showToast(`Pre-flight validated ${currentBatch.summary.total_rows} rows from ${file.name}.`);
}

function renderBatch(flashIdx = -1) {
  const b = currentBatch;
  const pill = document.getElementById('sat-pill');
  const banner = document.getElementById('sat-banner');
  if (b.sat_status === 'COMPLETE') {
    pill.className = 'pill pill-green'; pill.textContent = 'SAT connected';
    banner.classList.add('hidden');
  } else {
    pill.className = 'pill pill-red'; pill.textContent = 'SAT disconnected';
    document.getElementById('sat-banner-text').innerHTML = `<strong>SAT connection paused (${b.sat_reason}):</strong> Auto-matching is degraded until authorization is renewed.`;
    banner.classList.remove('hidden');
  }

  const s = b.summary;
  document.getElementById('kpi-ready').textContent = `${s.ready_auto_link} · ${fmtMxn(s.ready_amount_mxn)}`;
  document.getElementById('kpi-sugg').textContent = `${s.suggested} to confirm`;
  document.getElementById('kpi-blocked').textContent = `${s.blocked} excluded`;
  document.getElementById('kpi-rate').textContent = `${s.projected_auto_match_pct}%`;
  document.getElementById('btn-dispatch').innerHTML = `<svg class="nav-ic" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>Confirm &amp; send (${s.dispatchable_rows})`;

  document.getElementById('cnt-all').textContent = b.rows.length;
  document.getElementById('cnt-review').textContent = s.suggested + s.manual_review;
  document.getElementById('cnt-ready').textContent = s.ready_auto_link;
  document.getElementById('cnt-blocked').textContent = s.blocked;

  const visible = b.rows.map((r, idx) => ({r, idx})).filter(({r}) => {
    if (subFilter === 'ready') return r.status === 'READY_AUTO_LINK';
    if (subFilter === 'blocked') return r.blocked;
    if (subFilter === 'review') return !r.blocked && r.status !== 'READY_AUTO_LINK';
    return true;
  });

  const tbody = document.getElementById('batch-tbody');
  if (!visible.length) {
    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#71757A;padding:36px;">No rows in this view.</td></tr>';
    return;
  }
  tbody.innerHTML = visible.map(({r, idx}) => {
    const [cls, lbl] = pillForStatus(r);
    const act = r.blocked ? '<span style="color:var(--red-fg);font-size:13px;font-weight:500;">Excluded</span>'
      : r.status === 'READY_AUTO_LINK' ? '<span style="color:var(--green-fg);font-size:13px;font-weight:500;">Verified</span>'
      : `<button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); acceptRow(${idx})">Confirm</button>`;
    return `<tr class="row-click ${idx===flashIdx?'row-flash':''}" onclick="openDrawer(${idx})">
      <td><div class="cell-primary">${r.supplier_id}</div><div class="cell-sub">${r.payment_id} · ${r.audit_note}</div></td>
      <td class="amount">${fmtMxn(r.amount_mxn)}</td>
      <td>${humanMethod(r.funding, r.provider)}</td>
      <td><span class="pill ${cls}">${lbl}</span></td>
      <td style="text-align:right;">${act}</td>
    </tr>`;
  }).join('');
}

function openDrawer(idx) {
  const r = currentBatch.rows[idx];
  if (!r) return;
  const [cls, lbl] = pillForStatus(r);
  const totalAlloc = r.allocations.reduce((a, x) => a + Number(x.allocated_mxn), 0);
  const allocCards = r.allocations.length ? r.allocations.map(a => `
    <div class="alloc-card">
      <div><div class="cell-primary">${a.obligation_id}</div><div class="cell-sub">Due ${a.due_at} · Remaining ${fmtMxn(a.remaining_balance_mxn)}</div></div>
      <div class="amount">${fmtMxn(a.allocated_mxn)}</div>
    </div>`).join('') : '<div style="color:var(--fg-low);font-size:13px;margin:12px 0;">No open invoice linked (blocked duplicate or requires manual UUID).</div>';

  document.getElementById('drawer-body').innerHTML = `
    <div class="drawer-head">
      <span class="pill ${cls}">${lbl}</span>
      <button class="drawer-close" onclick="closeDrawer()">&times;</button>
    </div>
    <div class="drawer-amt">${fmtMxn(r.amount_mxn)}</div>
    <div style="color:var(--fg-low);font-size:13.5px;margin-bottom:16px;">${r.supplier_id} · ${r.payment_id}</div>
    <div class="kv-row"><span class="kv-k">Payment method</span><span class="kv-v">${humanMethod(r.funding, r.provider)}</span></div>
    <div class="kv-row"><span class="kv-k">Validation note</span><span class="kv-v" style="max-width:240px;">${r.audit_note}</span></div>
    <div style="font-size:12px;font-weight:600;text-transform:uppercase;color:var(--fg-low);margin:18px 0 8px;">Matched SAT Invoices (${r.allocations.length})</div>
    ${allocCards}
    ${r.allocations.length ? `<div class="sum-banner">Allocated ${fmtMxn(totalAlloc)} · $0.00 unallocated</div>` : ''}
  `;
  document.getElementById('drawer-footer').innerHTML = (!r.blocked && r.status !== 'READY_AUTO_LINK')
    ? `<button class="btn btn-primary" style="width:100%;justify-content:center;" onclick="acceptRow(${idx}); closeDrawer();">Confirm invoice link</button>`
    : `<button class="btn btn-ghost" style="width:100%;justify-content:center;" onclick="closeDrawer()">Close</button>`;

  document.getElementById('drawer-bg').classList.add('open');
  document.getElementById('slide-drawer').classList.add('open');
}
function closeDrawer() {
  document.getElementById('drawer-bg').classList.remove('open');
  document.getElementById('slide-drawer').classList.remove('open');
}

function acceptRow(idx) {
  const r = currentBatch.rows[idx];
  if (r.blocked) return;
  r.status = 'READY_AUTO_LINK';
  r.audit_note = `Confirmed (${r.allocations.length} SAT invoice${r.allocations.length>1?'s':''} linked).`;
  recalcSummary();
  renderBatch(idx);
  setTimeout(() => renderBatch(-1), 650);
  showToast(`Confirmed ${r.payment_id}: linked to ${r.allocations.length} SAT invoice(s) for auto-reconciliation.`);
}

function recalcSummary() {
  let ready=0, readyAmt=0, sugg=0, blocked=0, manual=0, disp=0;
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

async function runProvaRetry() {
  const res = await fetch(`/api/prova-retry?company_id=${encodeURIComponent(currentCompany)}`, {method:'POST'});
  const d = await res.json();
  showToast(`Provider A T+1 retry checked ${d.candidates_checked} payments: ${d.newly_matched_count} newly matched (Q2 friction ${d.q2_not_auto_before_pct}% -> ${d.q2_not_auto_after_pct}%).`);
}

async function exportErpCsv() {
  const res = await fetch('/api/export-erp', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(currentBatch)});
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = `${currentCompany}_erp_reconciliation.csv`; a.click();
  showToast(`Exported ${currentCompany}_erp_reconciliation.csv (UTF-8 BOM, ready for CONTPAQi / Aspel / SAP B1).`);
}

function dispatchBatch() {
  showToast(`Sent ${currentBatch.summary.dispatchable_rows} SPEI payments (${currentBatch.summary.blocked} blocked duplicate safely excluded).`);
}

async function loadHistory() {
  const res = await fetch(`/api/payments?company_id=${encodeURIComponent(currentCompany)}`);
  histPayments = await res.json();
  renderHistory();
}
function renderHistory() {
  const q = (document.getElementById('hist-search').value || '').toUpperCase();
  const rows = histPayments.filter(p => !q || p.payment_id.includes(q) || p.origin.includes(q)).slice(0, 50);
  document.getElementById('hist-tbody').innerHTML = rows.map(p => `
    <tr>
      <td class="cell-primary">${p.payment_id}</td>
      <td class="amount">${fmtMxn(p.amount_mxn)}</td>
      <td>${p.created_at.slice(0,10)}</td>
      <td>${p.origin.replace(/_/g,' ')}</td>
      <td>${humanMethod(p.funding, p.provider)}</td>
      <td><span class="pill ${p.status==='SETTLED'?'pill-green':'pill-red'}">${p.status==='SETTLED'?'Paid':'Rejected'}</span></td>
    </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;color:#71757A;padding:30px;">No historical payments.</td></tr>';
}

async function loadOpsReview() {
  const res = await fetch('/api/review');
  opsRows = await res.json();
  const c = {ACTIVE:0, LAPSED:0, NOT_DUE:0, INSUFFICIENT_DATA:0, IMMATURE:0};
  let contrib = 0;
  for (const r of opsRows) { c[r.retention_state]=(c[r.retention_state]||0)+1; contrib += Number(r.contribution_3m_mxn); }
  const mat = opsRows.length - c.IMMATURE;
  document.getElementById('ops-kpis').innerHTML = `
    <div><div class="kpi-item-label">True mature churn</div><div class="kpi-item-val" style="color:var(--red-fg)">${c.LAPSED} / ${mat} (${(100*c.LAPSED/mat).toFixed(1)}%)</div></div>
    <div><div class="kpi-item-label">Active mature</div><div class="kpi-item-val" style="color:var(--green-fg)">${c.ACTIVE}</div></div>
    <div><div class="kpi-item-label">Not due / Disconnected</div><div class="kpi-item-val">${c.NOT_DUE} / ${c.INSUFFICIENT_DATA}</div></div>
    <div><div class="kpi-item-label">Q2 net contribution</div><div class="kpi-item-val">MXN ${(contrib/1e6).toFixed(2)}M</div></div>
  `;
  renderOpsTable();
}

function renderOpsTable() {
  const q = document.getElementById('ops-search').value.trim().toUpperCase();
  const st = document.getElementById('ops-state').value;
  const hf = document.getElementById('ops-hf').checked;
  const list = opsRows.filter(r => (!q || r.company_id.toUpperCase().includes(q)) && (!st || r.retention_state===st) && (!hf || (r.not_auto_matched_share_3m!=='' && Number(r.not_auto_matched_share_3m)>0.15))).slice(0, 100);
  document.getElementById('ops-tbody').innerHTML = list.map(r => `
    <tr class="row-click" onclick="switchWorkspace('customer'); loadCompany('${r.company_id}')">
      <td class="cell-primary">${r.company_id}</td>
      <td><span class="pill ${r.retention_state==='ACTIVE'?'pill-green':r.retention_state==='LAPSED'?'pill-red':r.retention_state==='INSUFFICIENT_DATA'?'pill-amber':'pill-neutral'}">${r.retention_state.replace(/_/g,' ')}</span></td>
      <td class="amount">${r.billpay_share_3m ? (Number(r.billpay_share_3m)*100).toFixed(1)+'%' : '—'}</td>
      <td class="amount">${r.not_auto_matched_share_3m ? (Number(r.not_auto_matched_share_3m)*100).toFixed(1)+'%' : '—'}</td>
      <td class="amount">${fmtMxn(r.contribution_3m_mxn)}</td>
      <td style="text-align:right;"><button class="btn btn-secondary btn-sm">Open in Smart Bulk V3</button></td>
    </tr>`).join('');
}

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
    items.sort(key=lambda x: (0 if x["erp_type"] == "DESKTOP_ERP" and x["employee_band"] in ("51-250", "251+") else 1, x["company_id"]))
    return items


def _load_company_payments(data_dir: Path, cid: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    with (data_dir / "payments.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["company_id"].strip() == cid:
                out.append({k: (v or "").strip() for k, v in row.items()})
    out.sort(key=lambda x: x["created_at"], reverse=True)
    return out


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
            elif parsed.path == "/api/payments":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                self._send(200, json.dumps(_load_company_payments(data_dir, cid)).encode("utf-8"), "application/json")
            elif parsed.path == "/api/demo-batch":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                res = validate_bulk_batch(ctx, build_demo_batch_for_company(ctx))
                self._send(200, json.dumps(res).encode("utf-8"), "application/json")
            elif parsed.path == "/api/review":
                self._send(200, json.dumps(compute_company_review(data_dir)).encode("utf-8"), "application/json")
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
                res = validate_bulk_batch(ctx, list(csv.DictReader(io.StringIO(raw_body))))
                self._send(200, json.dumps(res).encode("utf-8"), "application/json")
            elif parsed.path == "/api/prova-retry":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                self._send(200, json.dumps(run_prova_t1_retry(ctx)).encode("utf-8"), "application/json")
            elif parsed.path == "/api/export-erp":
                csv_text = export_desktop_erp_csv(json.loads(raw_body))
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
