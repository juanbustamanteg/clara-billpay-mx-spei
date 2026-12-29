/* Clara BillPay Smart Reconciliation + Auto-Retry + Closed-Loop ERP Sync Frontend */
let currentCompany = "";
let currentBatch = null;
let currentHistory = [];
let currentInvoices = [];
let currentRetryQueue = null;
let currentErpSync = null;
let opsRows = [];
let batchFilter = "all";
let selectedRowIndices = new Set();
let activeRowIdx = null;
let opsPage = 1;
let toastTimer = null;

const fmtMoney = (v) => "$" + Number(v || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function showToast(msg) {
  const el = document.getElementById("toast");
  document.getElementById("toast-msg").textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 5200);
}

function toggleGroup(id) { document.getElementById(id).classList.toggle("open"); }

function switchWorkspace(ws) {
  ["customer", "invoices", "erpsync", "internal"].forEach((w) => {
    document.getElementById("view-" + w).classList.toggle("hidden", w !== ws);
  });
  ["nav-spei", "nav-invoices", "nav-erpsync", "nav-internal"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.classList.remove("active");
  });
  if (ws === "customer") document.getElementById("nav-spei").classList.add("active");
  if (ws === "invoices") { document.getElementById("nav-invoices").classList.add("active"); loadInvoices(); }
  if (ws === "erpsync") { document.getElementById("nav-erpsync").classList.add("active"); loadErpSync(); }
  if (ws === "internal") { document.getElementById("nav-internal").classList.add("active"); loadOpsReview(); }
}

function switchSpeiTab(tab) {
  ["payments", "bulkv3", "retry"].forEach((t) => {
    document.getElementById("tab-" + t).classList.toggle("active", t === tab);
    document.getElementById("panel-" + t).classList.toggle("hidden", t !== tab);
  });
  if (tab === "payments") loadHistory();
  if (tab === "retry") loadRetryQueue();
}

function setBatchFilter(f) {
  batchFilter = f;
  ["all", "ready", "suggested", "blocked"].forEach((k) => {
    document.getElementById("st-" + k).classList.toggle("active", k === f);
  });
  renderBatchTable();
}

function statusPill(st) {
  const map = {
    READY_AUTO_LINK: ["pill-green", "Ready auto-link"],
    SUGGESTED_1_TO_1: ["pill-blue", "Suggested 1-to-1"],
    SUGGESTED_MULTI_INVOICE: ["pill-blue", "Multi-invoice 1->N"],
    SUGGESTED_PARTIAL: ["pill-purple", "Partial payment"],
    ROUNDING_TOLERANCE: ["pill-amber", "Rounding <=$0.05"],
    DUPLICATE_OR_SETTLED_UUID: ["pill-red", "Blocked duplicate"],
    NEEDS_MANUAL_REVIEW: ["pill-neutral", "Manual review"],
    SETTLED: ["pill-green", "Paid"],
    PROCESSING: ["pill-purple", "In progress"],
    PENDING: ["pill-neutral", "Pending"],
    FAILED: ["pill-red", "Failed"],
    SCHEDULED_EVENT_RETRY: ["pill-blue", "Scheduled · Event Retry"],
    PARKED_MANUAL_QUEUE: ["pill-amber", "Parked (Cap 4/4) · Manual"],
    AUTO_MATCHED_T1: ["pill-green", "Auto-Matched (T+1)"],
    SYNC_AGENT_CONFIRMED: ["pill-green", "Agent Confirmed"],
    QUEUED_AGENT_RETRY: ["pill-amber", "Queued · Agent Retry"],
    ERP_LEDGER_BALANCED: ["pill-green", "ERP Confirmed · $0.00 Var"],
    PENDING_LOCAL_SERVER: ["pill-neutral", "Awaiting Local ERP"],
    ACTIVE: ["pill-green", "Active"],
    LAPSED: ["pill-red", "Lapsed"],
    NOT_DUE: ["pill-blue", "Not due"],
    INSUFFICIENT_DATA: ["pill-amber", "Insufficient data"],
    IMMATURE: ["pill-neutral", "Immature"],
  };
  const [cls, lbl] = map[st] || ["pill-neutral", st];
  return `<span class="pill ${cls}">${lbl}</span>`;
}

async function init() {
  if (window.mountClaraIcons) window.mountClaraIcons();
  const res = await fetch("/api/companies");
  const comps = await res.json();
  const sel = document.getElementById("company-select");
  sel.innerHTML = comps.map((c) => `<option value="${c.company_id}">${c.company_id} · ${c.erp_type} (${c.employee_band})</option>`).join("");
  if (comps.length) {
    currentCompany = comps[0].company_id;
    await loadCompany(currentCompany);
  }
  if (window.location.pathname === "/internal") {
    switchWorkspace("internal");
  }
}

async function loadCompany(cid) {
  currentCompany = cid;
  selectedRowIndices.clear();
  document.getElementById("company-select").value = cid;
  closeAllOverlays();
  const [batchRes, invRes, retryRes, erpRes] = await Promise.all([
    fetch(`/api/demo-batch?company_id=${encodeURIComponent(cid)}`),
    fetch(`/api/invoices?company_id=${encodeURIComponent(cid)}`),
    fetch(`/api/retry-queue?company_id=${encodeURIComponent(cid)}`),
    fetch(`/api/erp-sync?company_id=${encodeURIComponent(cid)}`),
  ]);
  currentBatch = await batchRes.json();
  currentInvoices = (await invRes.json()).items || [];
  currentRetryQueue = await retryRes.json();
  currentErpSync = await erpRes.json();
  renderAll();
  renderRetryQueue();
  renderErpSync();
}

function updateBatchSummary() {
  const rows = currentBatch.rows;
  let ready = 0, readyAmt = 0, sug = 0, blk = 0, man = 0;
  rows.forEach((r) => {
    if (r.status === "READY_AUTO_LINK") { ready++; readyAmt += Number(r.amount_mxn); }
    else if (r.blocked) blk++;
    else if (r.status === "NEEDS_MANUAL_REVIEW") man++;
    else sug++;
  });
  const disp = rows.length - blk;
  const pct = disp > 0 ? Math.round((1000 * (ready + sug)) / disp) / 10 : 0;
  currentBatch.summary = {
    total_rows: rows.length,
    ready_auto_link: ready,
    ready_amount_mxn: readyAmt.toFixed(2),
    suggested: sug,
    blocked: blk,
    manual_review: man,
    dispatchable_rows: disp,
    projected_auto_match_pct: pct,
  };
}

function renderAll() {
  const b = currentBatch;
  const s = b.summary;
  const pill = document.getElementById("sat-pill");
  const banner = document.getElementById("sat-banner");
  if (b.sat_status === "COMPLETE") {
    pill.className = "pill pill-green"; pill.textContent = "SAT connected";
    banner.classList.add("hidden");
  } else {
    pill.className = "pill pill-red"; pill.textContent = "SAT disconnected";
    banner.classList.remove("hidden");
    document.getElementById("sat-banner-title").textContent = `SAT / ERP Connection Disconnected (${b.sat_reason || "AUTH_EXPIRED"})`;
  }
  document.getElementById("modal-credit-line").textContent = fmtMoney(b.credit_line_mxn);
  document.getElementById("btn-dispatch").innerHTML = `<span class="ic" data-ic="plus"></span>Send &amp; Auto-Sync (${s.dispatchable_rows})`;
  if (window.mountClaraIcons) window.mountClaraIcons();

  document.getElementById("batch-kpis").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Ready auto-link</div><div class="kpi-val">${fmtMoney(s.ready_amount_mxn)}</div><div class="kpi-sub">${s.ready_auto_link} payments verified against SAT</div></div>
    <div class="kpi-card"><div class="kpi-label">Smart suggestions</div><div class="kpi-val">${s.suggested}</div><div class="kpi-sub">Bulk or individual 1-click confirm</div></div>
    <div class="kpi-card"><div class="kpi-label">Blocked duplicates</div><div class="kpi-val">${s.blocked}</div><div class="kpi-sub">Excluded without stalling batch</div></div>
    <div class="kpi-card"><div class="kpi-label">Projected auto-match</div><div class="kpi-val">${s.projected_auto_match_pct}%</div><div class="kpi-sub">vs 72.4% legacy PROV_A baseline</div></div>
  `;

  // Live Credit Utilization, Fees & Friction Impact Strip
  const dispRows = b.rows.filter((r) => !r.blocked);
  const creditAmt = dispRows.filter((r) => r.funding === "CREDIT_LINE").reduce((a, r) => a + Number(r.amount_mxn), 0);
  const ownAmt = dispRows.filter((r) => r.funding !== "CREDIT_LINE").reduce((a, r) => a + Number(r.amount_mxn), 0);
  const creditLine = Math.max(Number(b.credit_line_mxn || 0), 1);
  const utilPct = Math.min(100, Math.round((creditAmt / creditLine) * 1000) / 10);
  const speiFees = dispRows.length * 9;
  const finFee = creditAmt * 0.02;
  const q2Before = b.q2_settled_count ? Math.round((1000 * b.q2_not_auto_count) / b.q2_settled_count) / 10 : 0;
  const q2After = b.q2_settled_count ? Math.round((1000 * b.q2_not_auto_count) / (b.q2_settled_count + dispRows.length)) / 10 : 0;
  document.getElementById("credit-strip").innerHTML = `
    <div class="credit-bar-wrap">
      <span><strong>Credit line:</strong> ${fmtMoney(creditAmt)} / ${fmtMoney(b.credit_line_mxn)} (${utilPct}%)</span>
      <span class="credit-bar"><span class="credit-bar-fill" style="width:${utilPct}%;"></span></span>
    </div>
    <div><strong>Digital account:</strong> ${fmtMoney(ownAmt)} · <strong>Est. fees:</strong> ${fmtMoney(finFee)} (2% credit) + ${fmtMoney(speiFees)} SPEI</div>
    <div><strong>Q2 Friction impact:</strong> ${q2Before}% &rarr; <span style="color:var(--green-fg);font-weight:600;">${q2After}%</span></div>
  `;

  document.getElementById("cnt-all").textContent = s.total_rows;
  document.getElementById("cnt-ready").textContent = s.ready_auto_link;
  document.getElementById("cnt-suggested").textContent = s.suggested + s.manual_review;
  document.getElementById("cnt-blocked").textContent = s.blocked;
  renderBatchTable();
}

function updateBulkBar() {
  const bar = document.getElementById("bulk-action-bar");
  const n = selectedRowIndices.size;
  document.getElementById("bulk-sel-count").textContent = n;
  bar.classList.toggle("hidden", n === 0);
}

function toggleRowSelect(idx, checked, ev) {
  ev.stopPropagation();
  if (checked) selectedRowIndices.add(idx);
  else selectedRowIndices.delete(idx);
  updateBulkBar();
}

function toggleSelectAll(checked) {
  selectedRowIndices.clear();
  if (checked && currentBatch) {
    currentBatch.rows.forEach((r, i) => { if (!r.blocked) selectedRowIndices.add(i); });
  }
  updateBulkBar();
  renderBatchTable();
}

function clearSelection() {
  selectedRowIndices.clear();
  const chkAll = document.getElementById("chk-all");
  if (chkAll) chkAll.checked = false;
  updateBulkBar();
  renderBatchTable();
}

function bulkAcceptSelected() {
  let count = 0;
  selectedRowIndices.forEach((idx) => {
    const r = currentBatch.rows[idx];
    if (r && !r.blocked && r.status !== "READY_AUTO_LINK") {
      r.status = "READY_AUTO_LINK";
      r.audit_note = "Confirmed in bulk by AP Analyst — queued for ERP Auto-Sync.";
      count++;
    }
  });
  updateBatchSummary();
  clearSelection();
  renderAll();
  showToast(`Bulk action applied: ${count} payment(s) confirmed for Auto-Link & ERP Sync.`);
}

function bulkSwitchFunding(newFunding) {
  let count = 0;
  selectedRowIndices.forEach((idx) => {
    const r = currentBatch.rows[idx];
    if (r && !r.blocked) {
      r.funding = newFunding;
      r.provider = newFunding === "CREDIT_LINE" ? "PROV_B" : "PROV_A";
      count++;
    }
  });
  clearSelection();
  renderAll();
  showToast(`Bulk funding updated: ${count} payment(s) switched to ${newFunding === "CREDIT_LINE" ? "Credit line · PROV_B" : "Digital account · PROV_A"}.`);
}

async function bulkPushErp() {
  const rows = [];
  selectedRowIndices.forEach((idx) => {
    const r = currentBatch.rows[idx];
    if (r && !r.blocked && r.allocations && r.allocations.length) rows.push(r);
  });
  if (!rows.length) { showToast("Select at least 1 matched payment to push to ERP."); return; }
  const fmt = document.getElementById("erp-sync-format").value || "CONTPAQI";
  const res = await fetch("/api/erp-sync/push", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company_id: currentCompany, erp_format: fmt, rows, source_trigger: "BULK_MANUAL_PUSH" }),
  });
  const data = await res.json();
  clearSelection();
  await loadErpSync();
  showToast(`ERP Sync Agent confirmed ${data.polizas_pushed} poliza(s) in ${fmt} · ERP verified $${data.total_variance_mxn} variance.`);
}

function renderBatchTable() {
  const q = (document.getElementById("batch-search").value || "").toLowerCase();
  const rows = currentBatch.rows.map((r, i) => ({ ...r, _idx: i })).filter((r) => {
    if (batchFilter === "ready" && r.status !== "READY_AUTO_LINK") return false;
    if (batchFilter === "suggested" && (r.status === "READY_AUTO_LINK" || r.blocked)) return false;
    if (batchFilter === "blocked" && !r.blocked) return false;
    if (q && !(r.supplier_id.toLowerCase().includes(q) || r.payment_id.toLowerCase().includes(q) || r.audit_note.toLowerCase().includes(q))) return false;
    return true;
  });
  document.getElementById("batch-footer-count").textContent = `${rows.length} payments`;
  document.getElementById("batch-tbody").innerHTML = rows.map((r) => `
    <tr class="${activeRowIdx === r._idx ? "selected" : ""}" onclick="openRowDrawer(${r._idx})">
      <td class="chk-col" onclick="event.stopPropagation()">
        <input type="checkbox" class="row-chk" ${selectedRowIndices.has(r._idx) ? "checked" : ""} ${r.blocked ? "disabled" : ""} onchange="toggleRowSelect(${r._idx}, this.checked, event)">
      </td>
      <td>
        <div class="cell-primary">${esc(r.supplier_id)}</div>
        <div class="cell-sub">${esc(r.payment_id)} · ${esc(r.audit_note)}</div>
      </td>
      <td class="amount">${fmtMoney(r.amount_mxn)}</td>
      <td onclick="event.stopPropagation()">
        <select class="inline-select" ${r.blocked ? "disabled" : ""} onchange="changeRowFunding(${r._idx}, this.value)">
          <option value="CREDIT_LINE" ${r.funding === "CREDIT_LINE" ? "selected" : ""}>Credit line · PROV_B</option>
          <option value="OWN_FUNDS" ${r.funding !== "CREDIT_LINE" ? "selected" : ""}>Digital acct · PROV_A</option>
        </select>
      </td>
      <td>${statusPill(r.status)}</td>
      <td><span class="type-cell"><span class="ic" data-ic="supplier"></span>Supplier</span></td>
      <td style="text-align:right;">
        <button class="icon-btn" title="Individual split &amp; action" onclick="event.stopPropagation(); openRowDrawer(${r._idx})"><span class="ic" data-ic="dots"></span></button>
      </td>
    </tr>
  `).join("") || `<tr><td colspan="7" style="text-align:center;color:var(--colors-fg-low);padding:32px;">No payments match this filter.</td></tr>`;
  if (window.mountClaraIcons) window.mountClaraIcons();
}

function changeRowFunding(idx, newFunding) {
  const r = currentBatch.rows[idx];
  r.funding = newFunding;
  r.provider = newFunding === "CREDIT_LINE" ? "PROV_B" : "PROV_A";
  renderAll();
  showToast(`${r.payment_id} switched to ${newFunding === "CREDIT_LINE" ? "Credit line (PROV_B · T+0)" : "Digital account (PROV_A · T+1 Auto-Retry)"}.`);
}

function openRowDrawer(idx) {
  activeRowIdx = idx;
  renderBatchTable();
  const r = currentBatch.rows[idx];
  const openObs = r.supplier_open_obligations || [];
  const existingMap = {};
  (r.allocations || []).forEach((a) => { existingMap[a.obligation_id] = Number(a.allocated_mxn); });

  let splitHtml = "";
  if (!r.blocked && openObs.length > 0) {
    splitHtml = `<div style="margin:14px 0 8px;font-size:13px;font-weight:600;color:var(--colors-fg-high);">Individual SAT CFDI Split Editor (${openObs.length} open)</div>` +
      openObs.map((ob) => {
        const checked = existingMap[ob.obligation_id] !== undefined;
        const val = checked ? existingMap[ob.obligation_id].toFixed(2) : Number(ob.amount_mxn).toFixed(2);
        return `
          <div class="split-row">
            <label style="display:flex;align-items:center;gap:8px;cursor:pointer;flex:1;">
              <input type="checkbox" class="split-chk" data-oid="${esc(ob.obligation_id)}" data-due="${esc(ob.due_at)}" data-orig="${ob.amount_mxn}" ${checked ? "checked" : ""} onchange="recalcSplitBar(${idx})">
              <div><div style="font-weight:600;color:var(--colors-fg-high);font-size:13px;">${esc(ob.obligation_id)}</div><div class="cell-sub">Due ${esc(ob.due_at)} · CFDI ${fmtMoney(ob.amount_mxn)}</div></div>
            </label>
            <input type="number" step="0.01" class="split-input" data-oid="${esc(ob.obligation_id)}" value="${val}" ${checked ? "" : "disabled"} oninput="recalcSplitBar(${idx})">
          </div>`;
      }).join("") +
      `<div class="sum-banner" id="split-balance-bar"></div>`;
  } else if (r.allocations && r.allocations.length) {
    splitHtml = `<div style="margin:14px 0 8px;font-size:13px;font-weight:600;color:var(--colors-fg-high);">Matched SAT CFDIs (${r.allocations.length})</div>` +
      r.allocations.map((a) => `
        <div class="alloc-card">
          <div><div style="font-weight:600;color:var(--colors-fg-high);">${esc(a.obligation_id)}</div><div class="cell-sub">Due ${esc(a.due_at)} · Rem: ${fmtMoney(a.remaining_balance_mxn)}</div></div>
          <div style="font-weight:600;color:var(--colors-fg-high);">${fmtMoney(a.allocated_mxn)}</div>
        </div>`).join("");
  }

  document.getElementById("drawer-body").innerHTML = `
    <div class="drawer-top">
      <div class="drawer-title">Individual Payment Action</div>
      <button class="icon-btn" onclick="closeAllOverlays()"><span class="ic" data-ic="close"></span></button>
    </div>
    <div>${statusPill(r.status)}</div>
    <div class="drawer-amt">${fmtMoney(r.amount_mxn)}</div>
    <div class="cell-sub" style="margin-bottom:14px;">${esc(r.audit_note)}</div>
    <div class="kv-row"><span class="kv-k">Beneficiary</span><span class="kv-v">${esc(r.supplier_id)}</span></div>
    <div class="kv-row"><span class="kv-k">Payment ID</span><span class="kv-v">${esc(r.payment_id)}</span></div>
    <div class="kv-row"><span class="kv-k">Method / Rail</span><span class="kv-v">${r.funding === "CREDIT_LINE" ? "Credit line (PROV_B · T+0)" : "Digital acct (PROV_A · T+1 Auto-Retry)"}</span></div>
    ${splitHtml}
  `;
  if (!r.blocked && openObs.length > 0) recalcSplitBar(idx);

  document.getElementById("drawer-footer").innerHTML = r.blocked
    ? `<button class="btn btn-secondary" style="width:100%" onclick="closeAllOverlays()">Close (safely excluded)</button>`
    : `<div style="display:flex;flex-direction:column;gap:8px;">
         <button class="btn btn-primary" style="width:100%" onclick="applyCustomSplit(${idx})">Apply Individual Link &amp; Confirm</button>
         <button class="btn btn-secondary" style="width:100%" onclick="pushSingleRowToErp(${idx})">Push This Payment to ERP Agent Now</button>
       </div>`;
  if (window.mountClaraIcons) window.mountClaraIcons();
  document.getElementById("backdrop").classList.add("open");
  document.getElementById("slide-drawer").classList.add("open");
}

function recalcSplitBar(idx) {
  const r = currentBatch.rows[idx];
  const target = Number(r.amount_mxn);
  let sum = 0, cnt = 0;
  document.querySelectorAll(".split-chk").forEach((chk) => {
    const inp = document.querySelector(`.split-input[data-oid="${chk.dataset.oid}"]`);
    if (inp) inp.disabled = !chk.checked;
    if (chk.checked && inp) { sum += Number(inp.value || 0); cnt++; }
  });
  const diff = Math.round((target - sum) * 100) / 100;
  const bar = document.getElementById("split-balance-bar");
  if (!bar) return;
  if (cnt > 0 && Math.abs(diff) <= 0.05) {
    bar.style.background = "var(--green-bg)"; bar.style.color = "var(--green-fg)";
    bar.textContent = `Allocated: ${fmtMoney(sum)} across ${cnt} CFDI(s) · $0.00 unallocated`;
  } else {
    bar.style.background = "var(--amber-bg)"; bar.style.color = "var(--amber-fg)";
    bar.textContent = `Allocated: ${fmtMoney(sum)} · Remaining unallocated: ${fmtMoney(diff)}`;
  }
}

function applyCustomSplit(idx) {
  const r = currentBatch.rows[idx];
  const chks = document.querySelectorAll(".split-chk");
  if (chks.length > 0) {
    const newAllocs = [];
    chks.forEach((chk) => {
      if (!chk.checked) return;
      const inp = document.querySelector(`.split-input[data-oid="${chk.dataset.oid}"]`);
      const alloc = Number(inp ? inp.value : 0);
      const orig = Number(chk.dataset.orig);
      newAllocs.push({
        obligation_id: chk.dataset.oid,
        due_at: chk.dataset.due,
        obligation_amount_mxn: orig.toFixed(2),
        allocated_mxn: alloc.toFixed(2),
        remaining_balance_mxn: Math.max(0, orig - alloc).toFixed(2),
      });
    });
    if (newAllocs.length > 0) r.allocations = newAllocs;
  }
  r.status = "READY_AUTO_LINK";
  r.audit_note = `Individually confirmed across ${r.allocations.length} SAT CFDI(s) — ready for ERP Auto-Sync.`;
  updateBatchSummary();
  closeAllOverlays();
  renderAll();
  showToast(`Confirmed ${r.payment_id} (${r.allocations.length} CFDI linked).`);
}

async function pushSingleRowToErp(idx) {
  applyCustomSplit(idx);
  const r = currentBatch.rows[idx];
  const fmt = document.getElementById("erp-sync-format").value || "CONTPAQI";
  const res = await fetch("/api/erp-sync/push", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company_id: currentCompany, erp_format: fmt, rows: [r], source_trigger: "INDIVIDUAL_ERP_PUSH" }),
  });
  const data = await res.json();
  await loadErpSync();
  switchWorkspace("erpsync");
  showToast(`Sync Agent confirmed ${r.payment_id} in ${fmt} · ERP verified $${data.total_variance_mxn} variance.`);
}

/* ===== AUTO-RETRY QUEUE (COST-BOUNDED, EVENT-DRIVEN) ===== */
async function loadRetryQueue() {
  const res = await fetch(`/api/retry-queue?company_id=${encodeURIComponent(currentCompany)}`);
  currentRetryQueue = await res.json();
  renderRetryQueue();
}

function renderRetryQueue() {
  if (!currentRetryQueue) return;
  const q = currentRetryQueue;
  const s = q.summary;
  const rec = (q.recovered_items || []).length;
  document.getElementById("retry-tab-count").textContent = s.total_pending;
  document.getElementById("retry-kpis").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Scheduled event retries</div><div class="kpi-val">${s.scheduled_count}</div><div class="kpi-sub">Awaiting PROV_A T+1 or SAT delta</div></div>
    <div class="kpi-card"><div class="kpi-label">Parked (Cap 4/4 reached)</div><div class="kpi-val">${s.parked_manual_count}</div><div class="kpi-sub">Stopped automatically to save Clara compute</div></div>
    <div class="kpi-card"><div class="kpi-label">Auto-recovered &amp; synced</div><div class="kpi-val">${rec}</div><div class="kpi-sub">0 manual minutes · Pushed to ERP Sync</div></div>
    <div class="kpi-card"><div class="kpi-label">Q2 not auto-matched</div><div class="kpi-val">${s.q2_not_auto_pct}%</div><div class="kpi-sub">Live friction baseline for ${esc(currentCompany)}</div></div>
  `;
  document.getElementById("retry-footer-count").textContent = `${q.items.length} PROV_A payments tracked`;
  document.getElementById("retry-tbody").innerHTML = q.items.map((it) => `
    <tr>
      <td><div class="cell-primary">${esc(it.payment_id)}</div><div class="cell-sub">${esc(it.created_at)} · ${esc(it.provider)}</div></td>
      <td class="amount">${fmtMoney(it.amount_mxn)}</td>
      <td><span class="pill pill-neutral">Attempt ${it.attempt} / ${it.max_attempts}</span></td>
      <td>${statusPill(it.retry_state)}</td>
      <td><div class="cell-primary" style="font-size:13px;">${esc(it.next_trigger)}</div><div class="cell-sub">${esc(it.reason)}</div></td>
    </tr>
  `).join("") || `<tr><td colspan="5" style="text-align:center;color:var(--colors-fg-low);padding:32px;">No pending PROV_A T+1 payments for this company (0% retry backlog).</td></tr>`;
}

async function simulateT1Event() {
  const fmt = document.getElementById("erp-sync-format").value || "CONTPAQI";
  const res = await fetch(`/api/simulate-t1-event?company_id=${encodeURIComponent(currentCompany)}&format=${encodeURIComponent(fmt)}`, { method: "POST" });
  const d = await res.json();
  await loadRetryQueue();
  await loadErpSync();
  if (d.newly_matched_count > 0) {
    showToast(`T+1 Statement Event fired: auto-matched ${d.newly_matched_count} PROV_A payment(s) (${d.q2_not_auto_before_pct}% -> ${d.q2_not_auto_after_pct}%) & auto-synced to ${fmt}!`);
  } else {
    showToast(`T+1 Event checked ${d.candidates_checked} candidates (0 new exact matches). Try CMP-10116 or CMP-10111 for live recoveries.`);
  }
}

/* ===== ACCOUNTING -> ERP SYNC (CLOSED-LOOP TWO-WAY CONFIRMATION) ===== */
async function loadErpSync() {
  const fmt = document.getElementById("erp-sync-format").value || "CONTPAQI";
  const res = await fetch(`/api/erp-sync?company_id=${encodeURIComponent(currentCompany)}&format=${encodeURIComponent(fmt)}`);
  currentErpSync = await res.json();
  renderErpSync();
}

function renderErpSync() {
  if (!currentErpSync) return;
  const d = currentErpSync;
  const s = d.summary;
  document.getElementById("erp-nav-badge").textContent = s.agent_confirmed;

  const pill = document.getElementById("erp-agent-pill");
  const topPill = document.getElementById("agent-top-pill");
  const toggleBtn = document.getElementById("btn-toggle-agent");
  if (d.agent_online) {
    pill.className = "pill pill-green";
    pill.innerHTML = `<span class="agent-dot online"></span>Sync Agent Connected (${esc(d.erp_format)})`;
    topPill.className = "pill pill-blue";
    topPill.textContent = `ERP Sync Agent · Connected`;
    toggleBtn.textContent = "Simulate Local Server Offline";
  } else {
    pill.className = "pill pill-red";
    pill.innerHTML = `<span class="agent-dot offline"></span>Local ERP Server Offline (Auto-Queueing)`;
    topPill.className = "pill pill-amber";
    topPill.textContent = `ERP Sync Agent · Offline Queue`;
    toggleBtn.textContent = "Reconnect Local ERP Server";
  }

  document.getElementById("erp-confirmed-banner").classList.toggle("hidden", s.erp_balanced === 0);
  if (s.erp_balanced > 0) {
    document.getElementById("erp-banner-title").textContent = `Closed-Loop Verified: ERP Sync Agent confirmed ${s.agent_confirmed} poliza(s) & ${d.erp_format} confirmed $0.00 ledger variance`;
  }
  document.getElementById("erp-heartbeat-label").textContent = `${d.agent_version} · Last heartbeat: ${d.last_heartbeat}`;

  document.getElementById("erp-kpis").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Sync Agent confirmed</div><div class="kpi-val">${s.agent_confirmed}</div><div class="kpi-sub">Polizas written automatically</div></div>
    <div class="kpi-card"><div class="kpi-label">ERP ledger balanced</div><div class="kpi-val">${s.erp_balanced}</div><div class="kpi-sub">Verified $0.00 variance by ERP</div></div>
    <div class="kpi-card"><div class="kpi-label">Queued (Agent Retry)</div><div class="kpi-val">${s.queued_retry}</div><div class="kpi-sub">Auto-flushes when server online</div></div>
    <div class="kpi-card"><div class="kpi-label">Closed in ERP (MXN)</div><div class="kpi-val">${fmtMoney(s.synced_amount_mxn)}</div><div class="kpi-sub">Zero manual CSV upload needed</div></div>
  `;
  document.getElementById("erp-footer-count").textContent = `${d.receipts.length} polizas tracked`;
  document.getElementById("erp-sync-tbody").innerHTML = d.receipts.map((rec, i) => `
    <tr onclick="openPolizaDrawer(${i})">
      <td><div class="cell-primary">${esc(rec.erp_poliza_id)}</div><div class="cell-sub">${esc(rec.payment_id)} · ${esc(rec.supplier_id)}</div></td>
      <td><div class="cell-primary" style="font-size:13px;">${esc(rec.cfdi_uuids.join(", "))}</div><div class="cell-sub">${esc(rec.source_trigger)} · ${esc(rec.synced_at)}</div></td>
      <td class="amount">${fmtMoney(rec.debit_total_mxn)}<div class="cell-sub">Cr ${fmtMoney(rec.credit_total_mxn)}</div></td>
      <td>${statusPill(rec.agent_status)}</td>
      <td>${statusPill(rec.erp_ledger_status)}</td>
      <td style="text-align:right;"><button class="icon-btn" onclick="event.stopPropagation(); openPolizaDrawer(${i})"><span class="ic" data-ic="dots"></span></button></td>
    </tr>
  `).join("") || `<tr><td colspan="6" style="text-align:center;color:var(--colors-fg-low);padding:36px;">No polizas synced yet for ${esc(currentCompany)}. Send a Single or Bulk payment (or simulate a T+1 Event) to watch the Sync Agent confirm &amp; verify ledger balance automatically.</td></tr>`;
  if (window.mountClaraIcons) window.mountClaraIcons();
}

function openPolizaDrawer(i) {
  const rec = currentErpSync.receipts[i];
  document.getElementById("drawer-body").innerHTML = `
    <div class="drawer-top">
      <div class="drawer-title">ERP Ledger Confirmation</div>
      <button class="icon-btn" onclick="closeAllOverlays()"><span class="ic" data-ic="close"></span></button>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">${statusPill(rec.agent_status)} ${statusPill(rec.erp_ledger_status)}</div>
    <div class="drawer-amt">${fmtMoney(rec.debit_total_mxn)}</div>
    <div class="sum-banner">${esc(rec.verification_note)}</div>
    <div class="kv-row"><span class="kv-k">ERP Poliza ID</span><span class="kv-v" style="font-weight:600;">${esc(rec.erp_poliza_id)}</span></div>
    <div class="kv-row"><span class="kv-k">Target ERP</span><span class="kv-v">${esc(rec.erp_format)}</span></div>
    <div class="kv-row"><span class="kv-k">Ledger Variance</span><span class="kv-v" style="color:var(--green-fg);font-weight:600;">$${esc(rec.variance_mxn)} MXN</span></div>
    <div style="margin:14px 0 8px;font-size:13px;font-weight:600;color:var(--colors-fg-high);">Double-Entry Lines Written (${rec.line_count})</div>
    ${rec.lines.map((l) => `
      <div class="alloc-card">
        <div><div style="font-weight:600;font-size:12.5px;">${esc(l.account_code)}</div><div class="cell-sub">CFDI ${esc(l.obligation_uuid)}</div></div>
        <div style="text-align:right;font-size:12.5px;font-weight:600;">${Number(l.debit_mxn) > 0 ? "Dr " + fmtMoney(l.debit_mxn) : "Cr " + fmtMoney(l.credit_mxn)}</div>
      </div>
    `).join("")}
  `;
  document.getElementById("drawer-footer").innerHTML = `<button class="btn btn-secondary" style="width:100%" onclick="closeAllOverlays()">Close</button>`;
  if (window.mountClaraIcons) window.mountClaraIcons();
  document.getElementById("backdrop").classList.add("open");
  document.getElementById("slide-drawer").classList.add("open");
}

async function toggleErpAgent() {
  const nextOnline = !(currentErpSync && currentErpSync.agent_online);
  const res = await fetch("/api/erp-sync/toggle-agent", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company_id: currentCompany, agent_online: nextOnline }),
  });
  const d = await res.json();
  await loadErpSync();
  if (nextOnline) {
    showToast(`Local ERP server reconnected — Sync Agent auto-flushed ${d.auto_flushed} queued poliza(s) with $0.00 variance.`);
  } else {
    showToast("Local ERP server simulated OFFLINE — new polizas will queue safely for automatic Agent retry.");
  }
}

/* ===== SINGLE PAYMENT MODAL (INDIVIDUAL FLOW) ===== */
function openSingleModal(preselectUuid = null) {
  const openObs = (currentInvoices || []).filter((o) => !o.settled_at);
  const sel = document.getElementById("single-invoice-sel");
  sel.innerHTML = openObs.slice(0, 40).map((o) =>
    `<option value="${esc(o.obligation_id)}" data-sup="${esc(o.supplier_id)}" data-amt="${o.amount_mxn}" ${o.obligation_id === preselectUuid ? "selected" : ""}>${esc(o.supplier_id)} · ${esc(o.obligation_id)} (${fmtMoney(o.amount_mxn)} · Due ${esc(o.due_at)})</option>`
  ).join("") || `<option value="">No open SAT invoices</option>`;
  onSingleInvoicePick();
  document.getElementById("backdrop").classList.add("open");
  document.getElementById("modal-single").classList.add("open");
}

function onSingleInvoicePick() {
  const sel = document.getElementById("single-invoice-sel");
  const opt = sel.options[sel.selectedIndex];
  if (opt && opt.dataset.amt) document.getElementById("single-amount").value = Number(opt.dataset.amt).toFixed(2);
}

function _buildSingleRowFromModal() {
  const sel = document.getElementById("single-invoice-sel");
  const opt = sel.options[sel.selectedIndex];
  const funding = document.getElementById("single-funding").value;
  const amt = Number(document.getElementById("single-amount").value || 0).toFixed(2);
  return {
    payment_id: "SINGLE-" + String(Math.floor(1000 + Math.random() * 8999)),
    company_id: currentCompany,
    supplier_id: opt ? opt.dataset.sup : "SUP-001",
    amount_mxn: amt,
    funding,
    provider: funding === "CREDIT_LINE" ? "PROV_B" : "PROV_A",
    input_uuid: opt ? opt.value : "",
    status: "READY_AUTO_LINK",
    blocked: false,
    audit_note: "Individual SPEI payment linked to SAT CFDI pre-flight.",
    allocations: opt && opt.value ? [{
      obligation_id: opt.value,
      due_at: "2026-07-06",
      obligation_amount_mxn: amt,
      allocated_mxn: amt,
      remaining_balance_mxn: "0.00",
    }] : [],
    supplier_open_obligations: [],
  };
}

function addSingleToQueue() {
  const row = _buildSingleRowFromModal();
  currentBatch.rows.unshift(row);
  updateBatchSummary();
  closeAllOverlays();
  switchWorkspace("customer");
  switchSpeiTab("bulkv3");
  renderAll();
  showToast(`Added individual payment ${row.payment_id} (${fmtMoney(row.amount_mxn)}) to Smart Reconciliation queue.`);
}

async function paySingleNow() {
  const row = _buildSingleRowFromModal();
  const fmt = document.getElementById("erp-sync-format").value || "CONTPAQI";
  const res = await fetch("/api/dispatch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company_id: currentCompany, erp_format: fmt, origin: "SINGLE_SMART", rows: [row] }),
  });
  const data = await res.json();
  closeAllOverlays();
  await loadErpSync();
  switchWorkspace("erpsync");
  showToast(`Individual payment ${row.payment_id} sent — ERP Sync Agent confirmed update & ${fmt} verified $${data.erp_sync.total_variance_mxn} variance.`);
}

/* ===== BULK UPLOAD, CONFIRM & FALLBACK MODALS ===== */
function openUploadModal() {
  document.getElementById("backdrop").classList.add("open");
  document.getElementById("modal-upload").classList.add("open");
}

function openConfirmModal() {
  const s = currentBatch.summary;
  const fmt = document.getElementById("erp-sync-format").value || "CONTPAQI";
  const dispAmt = currentBatch.rows.filter((r) => !r.blocked).reduce((a, r) => a + Number(r.amount_mxn), 0);
  document.getElementById("confirm-summary").innerHTML = `
    <div class="kv-row"><span class="kv-k">Dispatchable SPEI payments</span><span class="kv-v" style="font-weight:600;">${s.dispatchable_rows} payments</span></div>
    <div class="kv-row"><span class="kv-k">Total batch amount</span><span class="kv-v" style="font-weight:600;">${fmtMoney(dispAmt)}</span></div>
    <div class="kv-row"><span class="kv-k">Blocked duplicates excluded</span><span class="kv-v" style="color:var(--red-fg);">${s.blocked} safely isolated</span></div>
    <div class="kv-row"><span class="kv-k">Post-match ERP Auto-Sync</span><span class="kv-v" style="color:var(--green-fg);font-weight:600;">Automatic push to ${esc(fmt)} Agent</span></div>
  `;
  document.getElementById("backdrop").classList.add("open");
  document.getElementById("modal-confirm").classList.add("open");
}

async function executeDispatch() {
  const s = currentBatch.summary;
  const fmt = document.getElementById("erp-sync-format").value || "CONTPAQI";
  const res = await fetch("/api/dispatch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company_id: currentCompany, erp_format: fmt, origin: "SMART_BULK_V3", rows: currentBatch.rows }),
  });
  const data = await res.json();
  closeAllOverlays();
  await loadErpSync();
  switchWorkspace("erpsync");
  const erp = data.erp_sync;
  if (erp && erp.agent_online) {
    showToast(`Sent ${data.dispatched} payments (${s.blocked} duplicate blocked) — Sync Agent confirmed ${erp.polizas_pushed} polizas & ${fmt} verified $${erp.total_variance_mxn} variance!`);
  } else {
    showToast(`Sent ${data.dispatched} payments — Local ERP server offline; ${erp.polizas_pushed} polizas queued for automatic Agent retry.`);
  }
}

async function openErpModal() {
  document.getElementById("backdrop").classList.add("open");
  document.getElementById("modal-erp").classList.add("open");
  await refreshErpPreview();
}

async function refreshErpPreview() {
  const fmt = document.getElementById("erp-format-select").value;
  const res = await fetch("/api/erp-preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ erp_format: fmt, batch: currentBatch }),
  });
  const data = await res.json();
  document.getElementById("erp-preview-tbody").innerHTML = data.entries.map((e) => `
    <tr>
      <td><strong>${esc(e.poliza_ref)}</strong></td>
      <td>${esc(e.account_code)}</td>
      <td style="font-family:monospace;font-size:11.5px;">${esc(e.obligation_uuid)}</td>
      <td style="text-align:right;font-variant-numeric:tabular-nums;">${Number(e.debit_mxn) > 0 ? fmtMoney(e.debit_mxn) : "—"}</td>
      <td style="text-align:right;font-variant-numeric:tabular-nums;">${Number(e.credit_mxn) > 0 ? fmtMoney(e.credit_mxn) : "—"}</td>
    </tr>
  `).join("") || `<tr><td colspan="5" style="text-align:center;padding:18px;color:var(--colors-fg-low);">No matched rows ready for fallback export.</td></tr>`;
}

async function exportErpCsv() {
  const fmt = document.getElementById("erp-format-select").value;
  const res = await fetch(`/api/export-erp?format=${encodeURIComponent(fmt)}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(currentBatch),
  });
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${currentCompany}_${fmt.toLowerCase()}_fallback_poliza.csv`;
  a.click();
  closeAllOverlays();
  showToast(`Downloaded offline ${fmt} fallback CSV.`);
}

function closeAllOverlays() {
  activeRowIdx = null;
  document.getElementById("backdrop").classList.remove("open");
  document.getElementById("slide-drawer").classList.remove("open");
  ["modal-single", "modal-upload", "modal-confirm", "modal-erp"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.classList.remove("open");
  });
  if (currentBatch) renderBatchTable();
}

async function handleCsvUpload(ev) {
  const file = ev.target.files[0];
  if (!file) return;
  const text = await file.text();
  const res = await fetch(`/api/validate-csv?company_id=${encodeURIComponent(currentCompany)}`, { method: "POST", body: text });
  currentBatch = await res.json();
  closeAllOverlays();
  renderAll();
  showToast(`Pre-flight completed on ${file.name}: ${currentBatch.summary.projected_auto_match_pct}% auto-match projected.`);
}

function downloadTemplate() { window.location = `/api/template.csv?company_id=${encodeURIComponent(currentCompany)}`; }

async function loadHistory() {
  const res = await fetch(`/api/payments?company_id=${encodeURIComponent(currentCompany)}`);
  currentHistory = await res.json();
  renderHistory();
}

function renderHistory() {
  const q = (document.getElementById("hist-search").value || "").toLowerCase();
  const rows = currentHistory.filter((r) => !q || r.payment_id.toLowerCase().includes(q) || r.origin.toLowerCase().includes(q)).slice(0, 50);
  document.getElementById("hist-footer-count").textContent = `${currentHistory.length} payments`;
  document.getElementById("hist-tbody").innerHTML = rows.map((r) => `
    <tr>
      <td><div class="cell-primary">${esc(r.payment_id)}</div><div class="cell-sub">${esc(r.provider)}</div></td>
      <td class="amount">${fmtMoney(r.amount_mxn)}</td>
      <td>${esc(r.created_at.slice(0, 10))}</td>
      <td>${esc(r.origin)}</td>
      <td>${r.funding === "CREDIT_LINE" ? "Credit line" : "Digital account"}</td>
      <td>${statusPill(r.status)}</td>
      <td style="text-align:right;"><span class="ic" data-ic="dots"></span></td>
    </tr>
  `).join("");
  if (window.mountClaraIcons) window.mountClaraIcons();
}

async function loadInvoices() {
  const res = await fetch(`/api/invoices?company_id=${encodeURIComponent(currentCompany)}`);
  const d = await res.json();
  currentInvoices = d.items || [];
  document.getElementById("inv-kpis").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Total SAT invoices</div><div class="kpi-val">${d.total}</div><div class="kpi-sub">Synced from SAT</div></div>
    <div class="kpi-card"><div class="kpi-label">Paid via BillPay</div><div class="kpi-val">${d.billpay}</div><div class="kpi-sub">Tracked settlement channel</div></div>
    <div class="kpi-card"><div class="kpi-label">Open obligations</div><div class="kpi-val">${d.open}</div><div class="kpi-sub">Available for Single or Bulk pay</div></div>
    <div class="kpi-card"><div class="kpi-label">Total volume</div><div class="kpi-val">${fmtMoney(d.total_amount)}</div><div class="kpi-sub">MXN</div></div>
  `;
  document.getElementById("inv-footer-count").textContent = `${d.total} invoices`;
  document.getElementById("inv-tbody").innerHTML = d.items.slice(0, 50).map((o) => `
    <tr>
      <td><div class="cell-primary">${esc(o.supplier_id)}</div><div class="cell-sub">${esc(o.obligation_id)}</div></td>
      <td>${esc(o.due_at)}</td>
      <td class="amount">${fmtMoney(o.amount_mxn)}</td>
      <td>${o.settled_at ? '<span class="pill pill-green">Paid</span>' : '<span class="pill pill-neutral">Open</span>'}</td>
      <td>${esc(o.settled_channel || "—")}</td>
      <td style="text-align:right;">
        ${o.settled_at ? "" : `<button class="btn btn-secondary" style="height:30px;padding:0 12px;font-size:12.5px;" onclick="openSingleModal('${esc(o.obligation_id)}')">Pay Single</button>`}
      </td>
    </tr>
  `).join("");
}

async function loadOpsReview() {
  if (!opsRows.length) {
    const res = await fetch("/api/review");
    opsRows = await res.json();
  }
  const counts = {};
  let contrib = 0, hf = 0;
  opsRows.forEach((r) => {
    counts[r.retention_state] = (counts[r.retention_state] || 0) + 1;
    contrib += Number(r.contribution_3m_mxn || 0);
    if (r.not_auto_matched_share_3m !== "" && Number(r.not_auto_matched_share_3m) > 0.15) hf++;
  });
  document.getElementById("ops-kpis").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Active / Immature</div><div class="kpi-val">${counts.ACTIVE || 0} / ${counts.IMMATURE || 0}</div><div class="kpi-sub">Annex 1 exact classification</div></div>
    <div class="kpi-card"><div class="kpi-label">True Lapsed (Churn)</div><div class="kpi-val">${counts.LAPSED || 0}</div><div class="kpi-sub">26.7% mature (vs 50.4% raw)</div></div>
    <div class="kpi-card"><div class="kpi-label">High Friction (&gt;15%)</div><div class="kpi-val">${hf}</div><div class="kpi-sub">Priority Smart Reconciliation targets</div></div>
    <div class="kpi-card"><div class="kpi-label">Q2 Net Contribution</div><div class="kpi-val">${fmtMoney(contrib)}</div><div class="kpi-sub">MXN across ${opsRows.length} companies</div></div>
  `;
  renderOpsTable();
}

function renderOpsTable() {
  const q = (document.getElementById("ops-search").value || "").toLowerCase();
  const st = document.getElementById("ops-state").value;
  const onlyHf = document.getElementById("ops-hf").checked;
  const filtered = opsRows.filter((r) => {
    if (q && !r.company_id.toLowerCase().includes(q)) return false;
    if (st && r.retention_state !== st) return false;
    if (onlyHf && !(r.not_auto_matched_share_3m !== "" && Number(r.not_auto_matched_share_3m) > 0.15)) return false;
    return true;
  });
  const totalPages = Math.max(1, Math.ceil(filtered.length / 25));
  if (opsPage > totalPages) opsPage = totalPages;
  if (opsPage < 1) opsPage = 1;
  const slice = filtered.slice((opsPage - 1) * 25, opsPage * 25);
  document.getElementById("ops-footer-count").textContent = `${filtered.length} companies`;
  document.getElementById("ops-page-label").textContent = `Page ${opsPage} of ${totalPages}`;
  document.getElementById("ops-prev").disabled = opsPage <= 1;
  document.getElementById("ops-next").disabled = opsPage >= totalPages;
  document.getElementById("ops-tbody").innerHTML = slice.map((r) => `
    <tr>
      <td><div class="cell-primary">${esc(r.company_id)}</div></td>
      <td>${statusPill(r.retention_state)}</td>
      <td class="amount">${r.billpay_share_3m === "" ? "—" : (Number(r.billpay_share_3m) * 100).toFixed(1) + "%"}</td>
      <td class="amount">${r.not_auto_matched_share_3m === "" ? "—" : (Number(r.not_auto_matched_share_3m) * 100).toFixed(1) + "%"}</td>
      <td class="amount">${fmtMoney(r.contribution_3m_mxn)}</td>
      <td style="text-align:right;"><button class="btn btn-secondary" style="height:30px;padding:0 12px;font-size:12.5px;" onclick="previewAsCustomer('${esc(r.company_id)}')">Preview as customer</button></td>
    </tr>
  `).join("");
}

function previewAsCustomer(cid) {
  switchWorkspace("customer");
  switchSpeiTab("bulkv3");
  loadCompany(cid);
  showToast(`Switched to single-tenant customer view for ${cid}.`);
}

window.addEventListener("DOMContentLoaded", init);
