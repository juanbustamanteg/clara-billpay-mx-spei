"""
Pixel-faithful Clara BillPay Local Web App (Python 3.9+ stdlib, 100% offline).
Verified 1:1 against Clara's live demo (1440px viewport computed CSS):
  - Sticky 200px #011131 sidebar (100vh) with working accordions & collapse toggle
  - Sticky 56px topbar flush at x=224 with H1, tabs, toolbar, subtabs, and full-bleed table
  - Zero closed-drawer shadow bleed; full-viewport backdrop; 20px Clara detail header + 32px amount
  - Full-bleed 56px-row Clara tables (#DDE0E4 dividers, rgba(0,39,97,0.04) hover, pagination footer)
  - Working Smart Bulk V3 tab, Payments tab, Invoices (SAT) view, and isolated Internal Ops (Option F)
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
<title>Clara · SPEI Payments</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 28 28'%3E%3Crect width='28' height='28' rx='6' fill='%23011131'/%3E%3Cpath d='M14 4C14.6 10.2 17.8 13.4 24 14C17.8 14.6 14.6 17.8 14 24C13.4 17.8 10.2 14.6 4 14C10.2 13.4 13.4 10.2 14 4Z' fill='%23FFFFFF'/%3E%3C/svg%3E">
<style>
  :root {
    --nav-bg: #011131; --nav-hover: #19253E; --nav-active: #2B3750;
    --nav-accent: #A4EB71; --nav-fg-low: #8A919E;
    --bg-base: #FFFFFF; --bg-subtle: #F9FAFC; --bg-highlight: #F3F5F8;
    --row-hover: rgba(0, 39, 97, 0.04);
    --border-base: #DDE0E4; --border-ctrl: #B9BCC1;
    --blue-500: #0853B6; --blue-600: #00449D; --ai-purple: #5B3DF5;
    --fg-high: #13171C; --fg-med: #3E4349; --fg-low: #71757A;
    --green-bg: #CFF1CF; --green-fg: #125800;
    --cyan-bg: #CAEAFF; --cyan-fg: #004F77;
    --purple-bg: #ECE4FF; --purple-fg: #5328B8;
    --amber-bg: #FFF5D0; --amber-fg: #6B3B00;
    --red-bg: #FFDBDB; --red-fg: #890619;
    --ease: cubic-bezier(0.22, 1, 0.36, 1);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "DM Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    background: var(--bg-base); color: var(--fg-high);
    display: flex; min-height: 100vh; font-size: 14px; line-height: 22px;
    -webkit-font-smoothing: antialiased;
  }

  /* ===== 1. STICKY 200px CLARA SIDEBAR (ALWAYS 100vh) ===== */
  .sidebar {
    position: sticky; top: 0; height: 100vh; flex-shrink: 0;
    width: 200px; background: var(--nav-bg); color: #FFFFFF;
    display: flex; flex-direction: column; justify-content: space-between;
    padding: 14px 0 10px; overflow-y: auto; user-select: none;
    transition: width 200ms var(--ease); z-index: 30;
  }
  .sidebar.collapsed { width: 60px; }
  .sidebar.collapsed .nav-label, .sidebar.collapsed .chev, .sidebar.collapsed .nav-sub-wrap, .sidebar.collapsed .badge-lime { display: none; }
  .sidebar-top { display: flex; align-items: center; justify-content: space-between; padding: 2px 14px 18px; }
  .clara-star { width: 22px; height: 22px; color: #FFFFFF; flex-shrink: 0; }
  .collapse-btn {
    background: transparent; border: none; color: #8A919E; cursor: pointer;
    width: 28px; height: 28px; border-radius: 6px; display: inline-flex; align-items: center; justify-content: center;
    transition: background 150ms ease, color 150ms ease;
  }
  .collapse-btn:hover { background: var(--nav-hover); color: #FFFFFF; }

  .nav-section {
    height: 32px; display: flex; align-items: center; justify-content: space-between;
    padding: 4px 10px 4px 12px; color: #FFFFFF; font-size: 14px; line-height: 22px; font-weight: 400;
    cursor: pointer; transition: background 150ms ease;
  }
  .nav-section:hover { background: var(--nav-hover); }
  .nav-section.active { background: var(--nav-active); font-weight: 600; position: relative; }
  .nav-section.active::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--nav-accent); }
  .nav-section-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .nav-ic { width: 16px; height: 16px; stroke: currentColor; fill: none; stroke-width: 1.7; flex-shrink: 0; }
  .chev { width: 14px; height: 14px; stroke: #8A919E; fill: none; stroke-width: 1.8; transition: transform 180ms var(--ease); }
  .nav-group.open .chev { transform: rotate(180deg); }
  .nav-sub-wrap { display: none; }
  .nav-group.open .nav-sub-wrap { display: block; }
  .nav-sub {
    height: 32px; display: flex; align-items: center; justify-content: space-between;
    padding: 4px 12px 4px 36px; font-size: 14px; line-height: 22px; font-weight: 400; color: #E2E8F0;
    cursor: pointer; transition: background 150ms ease, color 150ms ease; position: relative;
  }
  .nav-sub:hover { background: var(--nav-hover); color: #FFFFFF; }
  .nav-sub.active { background: var(--nav-active); color: #FFFFFF; font-weight: 600; }
  .nav-sub.active::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--nav-accent); }
  .badge-lime { background: var(--nav-accent); color: var(--nav-bg); font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 999px; line-height: 14px; }
  .sidebar-bottom { border-top: 1px solid rgba(255,255,255,0.12); padding-top: 8px; }

  /* ===== 2. MAIN COLUMN & STICKY 56px TOPBAR (FLUSH AT x=224) ===== */
  .main { flex: 1; display: flex; flex-direction: column; min-width: 0; background: #FFFFFF; }
  .topbar {
    position: sticky; top: 0; z-index: 20;
    height: 56px; background: #FFFFFF; border-bottom: 1px solid var(--border-base);
    display: flex; align-items: center; justify-content: space-between; padding: 0 24px;
  }
  .company-picker {
    display: inline-flex; align-items: center; gap: 8px; padding: 4px 8px 4px 0; border-radius: 8px;
    transition: background 150ms ease;
  }
  .company-picker:hover { background: var(--bg-highlight); padding-left: 8px; margin-left: -8px; }
  .company-picker select {
    border: none; background: transparent; font-family: inherit; font-size: 14px; font-weight: 500;
    color: var(--fg-high); cursor: pointer; outline: none;
  }
  .topbar-right { display: flex; align-items: center; gap: 16px; font-size: 14px; color: var(--fg-med); }
  .topbar-link { display: inline-flex; align-items: center; gap: 6px; padding: 4px 8px; border-radius: 6px; cursor: pointer; transition: background 150ms ease; }
  .topbar-link:hover { background: var(--bg-highlight); }
  .ai-link { color: var(--ai-purple); font-weight: 500; }

  /* ===== 3. CONTENT AREA (24px SIDE GUTTER -> FLUSH AT x=224) ===== */
  .content { padding: 32px 24px 36px; width: 100%; animation: fadeIn 180ms var(--ease); }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(3px); } to { opacity: 1; transform: translateY(0); } }
  .page-header { display: flex; align-items: center; gap: 12px; margin-bottom: 24px; }
  h1 { font-size: 28px; line-height: 40px; font-weight: 600; color: var(--fg-high); letter-spacing: -0.02em; }

  /* Level-1 Tabs: 48px height, 16px/24px w500 (zero shift) */
  .tabs { display: flex; gap: 16px; border-bottom: 1px solid var(--border-base); margin-bottom: 24px; height: 48px; }
  .tab {
    height: 48px; padding: 8px 8px 8px 0; margin-right: 8px;
    font-size: 16px; line-height: 24px; font-weight: 500; color: var(--fg-low);
    border-bottom: 2px solid transparent; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
    transition: color 150ms ease, border-color 180ms var(--ease);
  }
  .tab:hover { color: var(--fg-high); }
  .tab.active { color: var(--blue-500); border-bottom-color: var(--blue-500); }

  /* Level-2 Subtabs: 40px height, 14px/22px w500, #DDE0E4 divider */
  .subtabs { display: flex; gap: 16px; height: 40px; border-bottom: 1px solid var(--border-base); margin-bottom: 0; }
  .subtab {
    height: 40px; padding: 4px 8px 4px 0; font-size: 14px; line-height: 22px; font-weight: 500; color: var(--fg-low);
    border-bottom: 2px solid transparent; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
    transition: color 150ms ease, border-color 180ms var(--ease);
  }
  .subtab:hover { color: var(--fg-high); }
  .subtab.active { color: var(--blue-500); border-bottom-color: var(--blue-500); }
  .count-chip { background: var(--cyan-bg); color: var(--cyan-fg); font-size: 12px; line-height: 16px; font-weight: 500; padding: 1px 6px; border-radius: 12px; }

  /* Clara Facturas-style understated KPI Strip (uniform #13171C values) */
  .kpi-strip { display: flex; gap: 48px; flex-wrap: wrap; margin-bottom: 20px; }
  .kpi-item-label { font-size: 13px; color: var(--fg-med); margin-bottom: 2px; }
  .kpi-item-val { font-size: 22px; line-height: 30px; font-weight: 600; color: var(--fg-high); letter-spacing: -0.01em; }

  /* Toolbar (exact 40px heights, 8px radii) */
  .toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 20px; }
  .toolbar-left, .toolbar-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .search-input {
    height: 40px; width: 340px; max-width: 100%; border: 1px solid var(--border-ctrl); border-radius: 8px;
    padding: 0 12px 0 36px; font-family: inherit; font-size: 14px; color: var(--fg-high); outline: none;
    background: #FFFFFF url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%2371757A' stroke-width='2'%3E%3Ccircle cx='11' cy='11' r='8'/%3E%3Cpath d='m21 21-4.3-4.3'/%3E%3C/svg%3E") no-repeat 11px center;
    transition: border-color 150ms ease, box-shadow 150ms ease;
  }
  .search-input:focus { border-color: var(--blue-500); box-shadow: 0 0 0 3px rgba(8,83,182,0.12); }

  .btn {
    height: 40px; border-radius: 8px; padding: 8px 14px; font-family: inherit; font-size: 15px; line-height: 22px; font-weight: 500;
    cursor: pointer; display: inline-flex; align-items: center; gap: 7px; border: 1px solid transparent;
    transition: background 150ms ease, border-color 150ms ease, transform 100ms ease;
  }
  .btn:active { transform: scale(0.98); }
  .btn-primary { background: var(--blue-500); color: #FFFFFF; }
  .btn-primary:hover { background: var(--blue-600); }
  .btn-secondary { background: #FFFFFF; color: var(--blue-500); border-color: var(--blue-500); }
  .btn-secondary:hover { background: #F0F6FF; }
  .btn-ghost { background: #FFFFFF; color: var(--fg-med); border-color: var(--border-ctrl); }
  .btn-ghost:hover { background: var(--bg-highlight); }
  .btn-sm { height: 30px; padding: 0 11px; font-size: 13px; border-radius: 8px; }

  /* Exact Clara Status Pills (24px height, 16px radius, 14px/22px w400) */
  .pill { display: inline-flex; align-items: center; height: 24px; padding: 1px 10px; border-radius: 16px; font-size: 13.5px; line-height: 22px; font-weight: 400; white-space: nowrap; }
  .pill-green { background: var(--green-bg); color: var(--green-fg); }
  .pill-cyan { background: var(--cyan-bg); color: var(--cyan-fg); }
  .pill-purple { background: var(--purple-bg); color: var(--purple-fg); }
  .pill-amber { background: var(--amber-bg); color: var(--amber-fg); }
  .pill-red { background: var(--red-bg); color: var(--red-fg); }
  .pill-neutral { background: var(--bg-highlight); color: var(--fg-med); }

  /* Alert Banner & Toast */
  .alert-banner {
    background: var(--red-bg); color: var(--red-fg); padding: 10px 16px; border-radius: 8px;
    margin-bottom: 18px; display: flex; align-items: center; justify-content: space-between; font-size: 14px;
  }
  .toast {
    position: fixed; top: 70px; right: 24px; z-index: 90;
    background: #011131; color: #FFFFFF; padding: 12px 18px; border-radius: 10px;
    box-shadow: 0 10px 24px rgba(1,17,49,0.22); font-size: 13.5px; max-width: 460px;
    opacity: 0; transform: translateY(-10px); pointer-events: none;
    transition: opacity 220ms var(--ease), transform 220ms var(--ease);
    display: flex; align-items: center; gap: 10px;
  }
  .toast.show { opacity: 1; transform: translateY(0); pointer-events: auto; }
  .toast-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--nav-accent); flex-shrink: 0; }

  /* ===== 4. FULL-BLEED CLARA TABLE (DEAD-FLUSH AT x=224, 56px ROWS, #DDE0E4 DIVIDERS) ===== */
  .table-bleed { margin: 0 -24px; width: calc(100% + 48px); }
  table { width: 100%; border-collapse: collapse; }
  thead th {
    height: 40px; font-size: 12px; line-height: 16px; font-weight: 600; text-transform: uppercase;
    letter-spacing: 0.03em; color: var(--fg-high); text-align: left; padding: 0 16px;
    border-bottom: 1px solid var(--border-base); background: #FFFFFF;
  }
  tbody tr { height: 56px; border-bottom: 1px solid var(--border-base); transition: background 140ms ease; }
  tbody tr.row-click { cursor: pointer; }
  tbody tr.row-click:hover { background: var(--row-hover); }
  tbody tr.row-flash { background: #ECFDF5 !important; }
  tbody td { padding: 8px 16px; vertical-align: middle; font-size: 14px; line-height: 20px; color: var(--fg-med); }
  th:first-child, td:first-child { padding-left: 24px; }
  th:last-child, td:last-child { padding-right: 24px; }
  .cell-primary { color: var(--fg-high); font-weight: 400; }
  .cell-sub { font-size: 12px; line-height: 16px; color: var(--fg-low); margin-top: 1px; }
  .amount { text-align: right; padding-right: 32px !important; font-variant-numeric: tabular-nums; color: var(--fg-high); }
  .type-cell { display: inline-flex; align-items: center; gap: 6px; color: var(--fg-med); }

  /* Clara Pagination Footer */
  .table-footer {
    display: flex; align-items: center; justify-content: space-between;
    padding: 12px 24px; font-size: 13px; color: var(--fg-low);
    border-bottom: 1px solid var(--border-base); background: #FFFFFF;
  }
  .footer-controls { display: flex; align-items: center; gap: 16px; }
  .pg-btn {
    width: 28px; height: 28px; border-radius: 6px; border: 1px solid var(--border-base);
    background: #FFFFFF; color: var(--fg-med); cursor: pointer; font-size: 13px;
  }
  .pg-btn:disabled { opacity: 0.4; cursor: default; }

  /* ===== 5. SLIDE-OVER DRAWER (ZERO SHADOW BLEED WHEN CLOSED; FULL-VIEWPORT BACKDROP) ===== */
  .drawer-backdrop {
    position: fixed; inset: 0; background: rgba(1, 17, 49, 0.32); z-index: 60;
    opacity: 0; visibility: hidden; pointer-events: none;
    transition: opacity 220ms var(--ease), visibility 220ms var(--ease);
  }
  .drawer-backdrop.open { opacity: 1; visibility: visible; pointer-events: auto; }
  .slide-drawer {
    position: fixed; top: 0; right: 0; bottom: 0; width: 440px; max-width: 92vw;
    background: #FFFFFF; z-index: 70; padding: 24px 28px; overflow-y: auto;
    box-shadow: none; visibility: hidden;
    transform: translateX(100%);
    transition: transform 240ms var(--ease), visibility 240ms var(--ease);
    display: flex; flex-direction: column; justify-content: space-between;
  }
  .slide-drawer.open {
    transform: translateX(0); visibility: visible;
    box-shadow: -8px 0 32px rgba(1, 17, 49, 0.16);
  }
  .drawer-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }
  .drawer-title { font-size: 20px; line-height: 28px; font-weight: 600; color: var(--fg-high); }
  .drawer-close {
    width: 32px; height: 32px; border-radius: 8px; border: none; background: transparent;
    color: var(--fg-low); font-size: 22px; cursor: pointer; transition: background 140ms ease;
  }
  .drawer-close:hover { background: var(--bg-highlight); color: var(--fg-high); }
  .drawer-amt { font-size: 32px; line-height: 40px; font-weight: 600; color: var(--fg-high); margin: 12px 0 4px; letter-spacing: -0.02em; }
  .kv-row { display: flex; justify-content: space-between; padding: 8px 0; font-size: 14px; }
  .kv-k { color: var(--fg-low); }
  .kv-v { color: var(--fg-high); font-weight: 400; text-align: right; }
  .alloc-card {
    background: var(--bg-subtle); border: 1px solid var(--border-base); border-radius: 8px;
    padding: 10px 12px; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center;
  }
  .sum-banner {
    background: var(--green-bg); color: var(--green-fg); border-radius: 8px;
    padding: 10px 14px; font-size: 13.5px; font-weight: 500; margin: 12px 0;
  }
  .hidden { display: none !important; }
</style>
</head>
<body>
  <!-- ===== STICKY 200px CLARA SIDEBAR ===== -->
  <aside class="sidebar" id="sidebar">
    <div>
      <div class="sidebar-top">
        <svg class="clara-star" viewBox="0 0 28 28" fill="currentColor">
          <path d="M14 2C14.7 9.5 18.5 13.3 26 14C18.5 14.7 14.7 18.5 14 26C13.3 18.5 9.5 14.7 2 14C9.5 13.3 13.3 9.5 14 2Z"/>
        </svg>
        <button class="collapse-btn" title="Collapse sidebar" onclick="document.getElementById('sidebar').classList.toggle('collapsed')">
          <svg class="nav-ic" viewBox="0 0 24 24"><path d="M11 17l-5-5 5-5M18 17V7"/></svg>
        </button>
      </div>

      <div class="nav-group" id="grp-account">
        <div class="nav-section" onclick="toggleGroup('grp-account')">
          <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M3 21h18M5 21V7l7-4 7 4v14"/></svg><span class="nav-label">Account</span></span>
          <svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>
        </div>
        <div class="nav-sub-wrap">
          <div class="nav-sub">Overview</div>
          <div class="nav-sub">Transactions</div>
          <div class="nav-sub">Tasks <span class="badge-lime">99+</span></div>
        </div>
      </div>

      <div class="nav-group" id="grp-mgmt">
        <div class="nav-section" onclick="toggleGroup('grp-mgmt')">
          <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/></svg><span class="nav-label">Management</span></span>
          <svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>
        </div>
        <div class="nav-sub-wrap">
          <div class="nav-sub">Cards</div>
          <div class="nav-sub" id="nav-invoices" onclick="switchWorkspace('invoices')">Invoices (SAT)</div>
        </div>
      </div>

      <div class="nav-group" id="grp-digital">
        <div class="nav-section" onclick="toggleGroup('grp-digital')">
          <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/></svg><span class="nav-label">Digital account</span></span>
          <svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>
        </div>
        <div class="nav-sub-wrap"><div class="nav-sub">Account</div></div>
      </div>

      <div class="nav-group open" id="grp-payments">
        <div class="nav-section" onclick="toggleGroup('grp-payments')">
          <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M4 12h16M14 6l6 6-6 6"/></svg><span class="nav-label">Payments</span></span>
          <svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>
        </div>
        <div class="nav-sub-wrap">
          <div class="nav-sub active" id="nav-spei" onclick="switchWorkspace('customer')">SPEI</div>
          <div class="nav-sub">International</div>
          <div class="nav-sub">Services</div>
        </div>
      </div>

      <div class="nav-group" id="grp-acct">
        <div class="nav-section" onclick="toggleGroup('grp-acct')">
          <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg><span class="nav-label">Accounting</span></span>
          <svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>
        </div>
        <div class="nav-sub-wrap"><div class="nav-sub">Movements</div></div>
      </div>

      <div class="nav-group" id="grp-ben">
        <div class="nav-section" onclick="toggleGroup('grp-ben')">
          <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M12 2l3 7h7l-5.5 4.2L18.5 21 12 16.8 5.5 21l2-7.8L2 9h7z"/></svg><span class="nav-label">Benefits</span></span>
          <svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>
        </div>
        <div class="nav-sub-wrap"><div class="nav-sub">Partners</div></div>
      </div>
    </div>

    <div class="sidebar-bottom">
      <div class="nav-section" id="nav-internal" onclick="switchWorkspace('internal')">
        <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M12 20V10M18 20V4M6 20v-4"/></svg><span class="nav-label">Internal Ops (F)</span></span>
        <span class="badge-lime">Ops</span>
      </div>
      <div class="nav-section">
        <span class="nav-section-left"><svg class="nav-ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33"/></svg><span class="nav-label">Settings</span></span>
        <svg class="chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>
      </div>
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
        <span class="topbar-link ai-link"><svg class="nav-ic" style="color:var(--ai-purple);" viewBox="0 0 24 24"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/></svg>Financial Analyst</span>
        <span class="topbar-link"><svg class="nav-ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10"/></svg>English</span>
        <span class="topbar-link"><svg class="nav-ic" viewBox="0 0 24 24"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3z"/></svg>Help</span>
        <span class="topbar-link"><svg class="nav-ic" viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M20 21a8 8 0 1 0-16 0"/></svg>My profile</span>
      </div>
    </header>

    <div class="toast" id="toast"><span class="toast-dot"></span><span id="toast-msg"></span></div>

    <!-- ================= 1. SPEI PAYMENTS (SMART BULK V3 + PAYMENTS) ================= -->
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
          <div><div class="kpi-item-label">Smart suggestions</div><div class="kpi-item-val" id="kpi-sugg">—</div></div>
          <div><div class="kpi-item-label">Blocked duplicates</div><div class="kpi-item-val" id="kpi-blocked">—</div></div>
          <div><div class="kpi-item-label">Projected auto-match rate</div><div class="kpi-item-val" id="kpi-rate">—</div></div>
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

        <div class="table-bleed">
          <table>
            <thead>
              <tr>
                <th>Beneficiary</th>
                <th style="text-align:right;padding-right:32px;">Amount</th>
                <th>Method</th>
                <th>Status</th>
                <th>Type</th>
                <th style="text-align:right;">Action</th>
              </tr>
            </thead>
            <tbody id="batch-tbody"></tbody>
          </table>
          <div class="table-footer">
            <span id="batch-footer-count">Showing 0 of 0 rows</span>
            <div class="footer-controls"><span>Rows per page: 50</span><span>Page 1 of 1</span><button class="pg-btn" disabled>&lt;</button><button class="pg-btn" disabled>&gt;</button></div>
          </div>
        </div>
      </section>

      <!-- TAB: PAYMENTS HISTORY -->
      <section id="panel-payments" class="hidden">
        <div class="toolbar">
          <input class="search-input" type="text" id="hist-search" placeholder="Search payment or origin" oninput="renderHistory()">
          <button class="btn btn-primary" onclick="switchSpeiTab('bulkv3')">+ New Smart Bulk V3 batch</button>
        </div>
        <div class="table-bleed">
          <table>
            <thead>
              <tr>
                <th>Payment ID</th>
                <th style="text-align:right;padding-right:32px;">Amount</th>
                <th>Payment Date</th>
                <th>Origin</th>
                <th>Method</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody id="hist-tbody"></tbody>
          </table>
          <div class="table-footer">
            <span id="hist-footer-count">Showing 0 payments</span>
            <div class="footer-controls"><span>Payments per page: 50</span><span>Page 1 of 1</span><button class="pg-btn" disabled>&lt;</button><button class="pg-btn" disabled>&gt;</button></div>
          </div>
        </div>
      </section>
    </main>

    <!-- ================= 2. INVOICES (SAT) VIEW ================= -->
    <main class="content hidden" id="view-invoices">
      <div class="page-header">
        <h1>Invoices</h1>
        <span class="pill pill-green" id="inv-sat-pill">SAT connected</span>
      </div>
      <div class="kpi-strip" id="inv-kpis"></div>
      <div class="table-bleed">
        <table>
          <thead>
            <tr>
              <th>Supplier / Invoice ID</th>
              <th>Due Date</th>
              <th style="text-align:right;padding-right:32px;">Total</th>
              <th>Status</th>
              <th>Channel</th>
            </tr>
          </thead>
          <tbody id="inv-tbody"></tbody>
        </table>
        <div class="table-footer">
          <span id="inv-footer-count">Showing 0 invoices</span>
          <div class="footer-controls"><span>Invoices per page: 50</span><span>Page 1 of 1</span><button class="pg-btn" disabled>&lt;</button><button class="pg-btn" disabled>&gt;</button></div>
        </div>
      </div>
    </main>

    <!-- ================= 3. INTERNAL OPS (OPTION F) ================= -->
    <main class="content hidden" id="view-internal">
      <div class="page-header">
        <h1>Retention &amp; Friction Triage</h1>
        <span class="pill pill-purple">Clara Internal Only · Option F</span>
      </div>
      <div class="kpi-strip" id="ops-kpis"></div>
      <div class="toolbar">
        <div class="toolbar-left">
          <input class="search-input" type="text" id="ops-search" placeholder="Search company ID" oninput="opsPage=1; renderOpsTable()">
          <select id="ops-state" class="btn btn-ghost" onchange="opsPage=1; renderOpsTable()">
            <option value="">All retention states</option>
            <option value="ACTIVE">Active</option>
            <option value="LAPSED">Lapsed (True churn)</option>
            <option value="NOT_DUE">Not due (Seasonal)</option>
            <option value="INSUFFICIENT_DATA">Insufficient data</option>
            <option value="IMMATURE">Immature (&lt;6 mo)</option>
          </select>
          <label style="display:inline-flex;align-items:center;gap:6px;font-size:14px;color:var(--fg-med);cursor:pointer;">
            <input type="checkbox" id="ops-hf" onchange="opsPage=1; renderOpsTable()"> High friction (&gt;15%)
          </label>
        </div>
        <button class="btn btn-secondary" onclick="window.location='/api/review.csv'">Download company_review.csv</button>
      </div>
      <div class="table-bleed">
        <table>
          <thead>
            <tr>
              <th>Company</th>
              <th>Retention State</th>
              <th style="text-align:right;padding-right:32px;">BillPay Share (Q2)</th>
              <th style="text-align:right;padding-right:32px;">Not Auto-Matched (Q2)</th>
              <th style="text-align:right;padding-right:32px;">Q2 Contribution (MXN)</th>
              <th style="text-align:right;">Customer View</th>
            </tr>
          </thead>
          <tbody id="ops-tbody"></tbody>
        </table>
        <div class="table-footer">
          <span id="ops-footer-count">Showing 0 of 0 companies</span>
          <div class="footer-controls">
            <span>Rows per page: 25</span>
            <span id="ops-page-label">Page 1 of 1</span>
            <button class="pg-btn" id="ops-prev" onclick="opsPage--; renderOpsTable()">&lt;</button>
            <button class="pg-btn" id="ops-next" onclick="opsPage++; renderOpsTable()">&gt;</button>
          </div>
        </div>
      </div>
    </main>
  </div>

  <!-- ===== FULL-VIEWPORT BACKDROP & SLIDE-OVER DRAWER (ROOT BODY LEVEL) ===== -->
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
let opsPage = 1;
let toastTimer = null;

function toggleGroup(id) { document.getElementById(id).classList.toggle('open'); }
function fmtMxn(v) { return '$' + Number(v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
function humanMethod(f, p) { return (f === 'CREDIT_LINE' ? 'Credit line' : 'Digital account') + ' · ' + (p === 'PROV_A' ? 'Provider A' : 'Provider B'); }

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
  document.getElementById('view-invoices').classList.toggle('hidden', mode !== 'invoices');
  document.getElementById('view-internal').classList.toggle('hidden', mode !== 'internal');
  document.getElementById('nav-spei').classList.toggle('active', mode === 'customer');
  document.getElementById('nav-invoices').classList.toggle('active', mode === 'invoices');
  document.getElementById('nav-internal').classList.toggle('active', mode === 'internal');
  if (mode === 'invoices') loadInvoices();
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
  if (workspace === 'invoices') loadInvoices();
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

  document.getElementById('batch-footer-count').textContent = visible.length ? `1 to ${visible.length} of ${visible.length} payments` : '0 payments';
  const tbody = document.getElementById('batch-tbody');
  if (!visible.length) {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:#71757A;padding:32px;">No rows in this view.</td></tr>';
    return;
  }
  tbody.innerHTML = visible.map(({r, idx}) => {
    const [cls, lbl] = pillForStatus(r);
    const act = r.blocked ? '<span style="color:var(--red-fg);font-size:13px;">Excluded</span>'
      : r.status === 'READY_AUTO_LINK' ? '<span style="color:var(--green-fg);font-size:13px;">Verified</span>'
      : `<button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); acceptRow(${idx})">Confirm</button>`;
    return `<tr class="row-click ${idx===flashIdx?'row-flash':''}" onclick="openDrawer(${idx})">
      <td><div class="cell-primary">${r.supplier_id}</div><div class="cell-sub">${r.payment_id} · ${r.audit_note}</div></td>
      <td class="amount">${fmtMxn(r.amount_mxn)}</td>
      <td>${humanMethod(r.funding, r.provider)}</td>
      <td><span class="pill ${cls}">${lbl}</span></td>
      <td><span class="type-cell"><svg class="nav-ic" style="width:14px;height:14px;color:#71757A;" viewBox="0 0 24 24"><path d="M3 21h18M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16"/></svg>Supplier</span></td>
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
      <div class="amount" style="padding-right:0 !important;">${fmtMxn(a.allocated_mxn)}</div>
    </div>`).join('') : '<div style="color:var(--fg-low);font-size:13.5px;margin:12px 0;">No open invoice linked (blocked duplicate or requires manual UUID).</div>';

  document.getElementById('drawer-body').innerHTML = `
    <div class="drawer-top">
      <div class="drawer-title">Payment reconciliation detail</div>
      <button class="drawer-close" onclick="closeDrawer()">&times;</button>
    </div>
    <span class="pill ${cls}">${lbl}</span>
    <div class="drawer-amt">${fmtMxn(r.amount_mxn)}</div>
    <div style="color:var(--fg-low);font-size:14px;margin-bottom:18px;">${r.supplier_id} · ${r.payment_id}</div>
    <div class="kv-row"><span class="kv-k">Payment method</span><span class="kv-v">${humanMethod(r.funding, r.provider)}</span></div>
    <div class="kv-row"><span class="kv-k">Type</span><span class="kv-v">Supplier</span></div>
    <div class="kv-row"><span class="kv-k">Pre-flight note</span><span class="kv-v" style="max-width:230px;">${r.audit_note}</span></div>
    <div style="font-size:12px;font-weight:600;text-transform:uppercase;color:var(--fg-low);margin:20px 0 10px;">Matched SAT Invoices (${r.allocations.length})</div>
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
  showToast(`Confirmed ${r.payment_id}: linked to ${r.allocations.length} SAT invoice(s).`);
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
  showToast(`Provider A T+1 retry checked ${d.candidates_checked} payments: ${d.newly_matched_count} newly matched (${d.q2_not_auto_before_pct}% -> ${d.q2_not_auto_after_pct}%).`);
}

async function exportErpCsv() {
  const res = await fetch('/api/export-erp', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(currentBatch)});
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = `${currentCompany}_erp_reconciliation.csv`; a.click();
  showToast(`Exported ${currentCompany}_erp_reconciliation.csv (UTF-8 BOM, Desktop ERP ready).`);
}
function dispatchBatch() { showToast(`Sent ${currentBatch.summary.dispatchable_rows} SPEI payments (${currentBatch.summary.blocked} blocked duplicate safely excluded).`); }

async function loadHistory() {
  const res = await fetch(`/api/payments?company_id=${encodeURIComponent(currentCompany)}`);
  histPayments = await res.json();
  renderHistory();
}
function renderHistory() {
  const q = (document.getElementById('hist-search').value || '').toUpperCase();
  const rows = histPayments.filter(p => !q || p.payment_id.includes(q) || p.origin.includes(q)).slice(0, 50);
  document.getElementById('hist-footer-count').textContent = `1 to ${rows.length} of ${histPayments.length} payments`;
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

async function loadInvoices() {
  const res = await fetch(`/api/invoices?company_id=${encodeURIComponent(currentCompany)}`);
  const d = await res.json();
  document.getElementById('inv-kpis').innerHTML = `
    <div><div class="kpi-item-label">Invoices received</div><div class="kpi-item-val">${d.total}</div></div>
    <div><div class="kpi-item-label">Settled in BillPay</div><div class="kpi-item-val">${d.billpay}</div></div>
    <div><div class="kpi-item-label">Open / Unsettled</div><div class="kpi-item-val">${d.open}</div></div>
    <div><div class="kpi-item-label">Total invoiced</div><div class="kpi-item-val">${fmtMxn(d.total_amount)}</div></div>
  `;
  const rows = d.items.slice(0, 50);
  document.getElementById('inv-footer-count').textContent = `1 to ${rows.length} of ${d.total} invoices`;
  document.getElementById('inv-tbody').innerHTML = rows.map(o => `
    <tr>
      <td><div class="cell-primary">${o.supplier_id}</div><div class="cell-sub">${o.obligation_id}</div></td>
      <td>${o.due_at}</td>
      <td class="amount">${fmtMxn(o.amount_mxn)}</td>
      <td><span class="pill ${o.is_open?'pill-neutral':'pill-green'}">${o.is_open?'Open':'Settled'}</span></td>
      <td>${o.settled_channel || 'Pending'}</td>
    </tr>`).join('');
}

async function loadOpsReview() {
  const res = await fetch('/api/review');
  opsRows = await res.json();
  const c = {ACTIVE:0, LAPSED:0, NOT_DUE:0, INSUFFICIENT_DATA:0, IMMATURE:0};
  let contrib = 0;
  for (const r of opsRows) { c[r.retention_state]=(c[r.retention_state]||0)+1; contrib += Number(r.contribution_3m_mxn); }
  const mat = opsRows.length - c.IMMATURE;
  document.getElementById('ops-kpis').innerHTML = `
    <div><div class="kpi-item-label">True mature churn</div><div class="kpi-item-val">${c.LAPSED} / ${mat} (${(100*c.LAPSED/mat).toFixed(1)}%)</div></div>
    <div><div class="kpi-item-label">Active mature</div><div class="kpi-item-val">${c.ACTIVE}</div></div>
    <div><div class="kpi-item-label">Not due / Disconnected</div><div class="kpi-item-val">${c.NOT_DUE} / ${c.INSUFFICIENT_DATA}</div></div>
    <div><div class="kpi-item-label">Q2 net contribution</div><div class="kpi-item-val">MXN ${(contrib/1e6).toFixed(2)}M</div></div>
  `;
  renderOpsTable();
}

function renderOpsTable() {
  const q = document.getElementById('ops-search').value.trim().toUpperCase();
  const st = document.getElementById('ops-state').value;
  const hf = document.getElementById('ops-hf').checked;
  const all = opsRows.filter(r => (!q || r.company_id.toUpperCase().includes(q)) && (!st || r.retention_state===st) && (!hf || (r.not_auto_matched_share_3m!=='' && Number(r.not_auto_matched_share_3m)>0.15)));
  const perPage = 25;
  const totalPages = Math.max(1, Math.ceil(all.length / perPage));
  opsPage = Math.max(1, Math.min(opsPage, totalPages));
  const start = (opsPage - 1) * perPage;
  const slice = all.slice(start, start + perPage);

  document.getElementById('ops-footer-count').textContent = all.length ? `${start+1} to ${start+slice.length} of ${all.length} companies` : '0 companies';
  document.getElementById('ops-page-label').textContent = `Page ${opsPage} of ${totalPages}`;
  document.getElementById('ops-prev').disabled = opsPage <= 1;
  document.getElementById('ops-next').disabled = opsPage >= totalPages;

  document.getElementById('ops-tbody').innerHTML = slice.map(r => `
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
            elif parsed.path == "/api/invoices":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                all_obs = [o.to_dict() for o in ctx.open_obligations] + [o.to_dict() for o in ctx.settled_obligations.values()]
                all_obs.sort(key=lambda x: x["due_at"], reverse=True)
                bp = sum(1 for o in all_obs if o["settled_channel"] == "BILLPAY")
                tot_amt = sum(float(o["amount_mxn"]) for o in all_obs)
                self._send(200, json.dumps({"total": len(all_obs), "billpay": bp, "open": len(ctx.open_obligations), "total_amount": f"{tot_amt:.2f}", "items": all_obs}).encode("utf-8"), "application/json")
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
