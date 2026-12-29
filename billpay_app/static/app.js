/* Clara BillPay Smart Bulk V3 & Internal Ops Frontend Controller */
let workspace = 'customer';
let speiTab = 'bulkv3';
let subFilter = 'all';
let currentCompany = '';
let companiesMap = {};
let currentBatch = null;
let histPayments = [];
let opsRows = [];
let opsPage = 1;
let toastTimer = null;

function hydrateIcons() {
  document.querySelectorAll('[data-ic]').forEach(el => {
    const key = el.getAttribute('data-ic');
    if (window.CLARA_ICONS && window.CLARA_ICONS[key]) {
      el.innerHTML = window.CLARA_ICONS[key];
    }
  });
}

function toggleGroup(id) { document.getElementById(id).classList.toggle('open'); }
function fmtMxn(v) { return '$' + Number(v || 0).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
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

function closeAllOverlays() {
  document.getElementById('backdrop').classList.remove('open');
  document.getElementById('slide-drawer').classList.remove('open');
  document.getElementById('modal-upload').classList.remove('open');
  document.getElementById('modal-confirm').classList.remove('open');
  document.getElementById('modal-erp').classList.remove('open');
}

function switchWorkspace(mode) {
  workspace = mode;
  closeAllOverlays();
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
  closeAllOverlays();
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
  hydrateIcons();
  const res = await fetch('/api/companies');
  const list = await res.json();
  const sel = document.getElementById('company-select');
  list.forEach(c => { companiesMap[c.company_id] = c; });
  sel.innerHTML = list.map(c => `<option value="${c.company_id}">${c.company_id} · ${c.erp_type.replace('_',' ')} (${c.employee_band})</option>`).join('');
  if (list.length) { currentCompany = list[0].company_id; await loadCompany(currentCompany); }
}

async function loadCompany(cid) {
  currentCompany = cid;
  document.getElementById('company-select').value = cid;
  closeAllOverlays();
  const res = await fetch(`/api/demo-batch?company_id=${encodeURIComponent(cid)}`);
  currentBatch = await res.json();
  renderBatch();
  if (speiTab === 'payments') loadHistory();
  if (workspace === 'invoices') loadInvoices();
}

function openUploadModal() {
  const c = companiesMap[currentCompany] || {};
  document.getElementById('modal-credit-line').textContent = c.credit_line_mxn ? fmtMxn(c.credit_line_mxn) + ' MXN' : '—';
  document.getElementById('backdrop').classList.add('open');
  document.getElementById('modal-upload').classList.add('open');
}

function downloadTemplate() {
  window.location = `/api/template.csv?company_id=${encodeURIComponent(currentCompany)}`;
  showToast(`Downloaded Smart Bulk V3 template pre-populated with open SAT invoices for ${currentCompany}.`);
}

async function handleCsvUpload(ev) {
  const file = ev.target.files[0];
  if (!file) return;
  const text = await file.text();
  const res = await fetch(`/api/validate-csv?company_id=${encodeURIComponent(currentCompany)}`, {
    method: 'POST', headers: {'Content-Type': 'text/csv'}, body: text
  });
  currentBatch = await res.json();
  closeAllOverlays();
  switchSpeiTab('bulkv3');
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
  document.getElementById('btn-dispatch').innerHTML = `<span class="ic">${window.CLARA_ICONS.plus}</span>Confirm &amp; send (${s.dispatchable_rows})`;

  document.getElementById('cnt-all').textContent = b.rows.length;
  document.getElementById('cnt-review').textContent = s.suggested + s.manual_review;
  document.getElementById('cnt-ready').textContent = s.ready_auto_link;
  document.getElementById('cnt-blocked').textContent = s.blocked;

  // Live Credit Line Utilization, Fee Preview & Friction Impact Strip
  const activeRows = b.rows.filter(r => !r.blocked);
  const creditAmt = activeRows.filter(r => r.funding === 'CREDIT_LINE').reduce((a, r) => a + Number(r.amount_mxn), 0);
  const creditLine = Number(b.credit_line_mxn || 0);
  const utilPct = creditLine > 0 ? Math.min(100, (100 * creditAmt / creditLine)) : 0;
  const finFee = creditAmt * 0.02;
  const speiFee = activeRows.length * 9;
  const q2Before = b.q2_settled_count > 0 ? (100 * b.q2_not_auto_count / b.q2_settled_count) : 0;
  const q2After = (b.q2_settled_count + activeRows.length) > 0 ? (100 * b.q2_not_auto_count / (b.q2_settled_count + activeRows.length)) : 0;
  document.getElementById('credit-strip').innerHTML = `
    <div class="credit-bar-wrap">
      <span><strong>Credit line impact:</strong> ${fmtMxn(creditAmt)} / ${fmtMxn(creditLine)} (${utilPct.toFixed(1)}%)</span>
      <div class="credit-bar"><div class="credit-bar-fill" style="width:${utilPct.toFixed(1)}%"></div></div>
    </div>
    <div><strong>Fees:</strong> Financing (2%) ${fmtMxn(finFee)} · SPEI ($9/tx) ${fmtMxn(speiFee)}</div>
    <div><strong>Q2 friction impact:</strong> ${q2Before.toFixed(1)}% &rarr; <span style="color:var(--green-fg);font-weight:600;">${q2After.toFixed(1)}%</span></div>
  `;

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
      : r.status === 'READY_AUTO_LINK' ? `<button class="icon-btn" onclick="event.stopPropagation(); openDrawer(${idx})"><span class="ic">${window.CLARA_ICONS.dots}</span></button>`
      : `<button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); acceptRow(${idx})">Confirm</button>`;
    return `<tr class="row-click ${idx===flashIdx?'row-flash':''}" onclick="openDrawer(${idx})">
      <td><div class="cell-primary">${r.supplier_id}</div><div class="cell-sub">${r.payment_id} · ${r.audit_note}</div></td>
      <td class="amount">${fmtMxn(r.amount_mxn)}</td>
      <td>
        <select class="inline-select" onclick="event.stopPropagation()" onchange="changeRowFunding(${idx}, this.value)" ${r.blocked?'disabled':''}>
          <option value="CREDIT_LINE" ${r.funding==='CREDIT_LINE'?'selected':''}>Credit line · Provider B</option>
          <option value="OWN_FUNDS" ${r.funding==='OWN_FUNDS'?'selected':''}>Digital account · Provider A</option>
        </select>
      </td>
      <td><span class="pill ${cls}">${lbl}</span></td>
      <td><span class="type-cell"><span class="ic" style="color:var(--colors-fg-low);">${window.CLARA_ICONS.supplier}</span>Supplier</span></td>
      <td style="text-align:right;">${act}</td>
    </tr>`;
  }).join('');
}

function changeRowFunding(idx, newFunding) {
  const r = currentBatch.rows[idx];
  r.funding = newFunding;
  r.provider = newFunding === 'CREDIT_LINE' ? 'PROV_B' : 'PROV_A';
  renderBatch(idx);
  setTimeout(() => renderBatch(-1), 450);
  showToast(`Switched ${r.payment_id} to ${humanMethod(r.funding, r.provider)} — credit utilization & fees updated live.`);
}

let drawerRowIdx = -1;

function openDrawer(idx) {
  drawerRowIdx = idx;
  const r = currentBatch.rows[idx];
  if (!r) return;
  const [cls, lbl] = pillForStatus(r);
  const allocMap = {};
  (r.allocations || []).forEach(a => { allocMap[a.obligation_id] = Number(a.allocated_mxn); });
  const pool = (r.supplier_open_obligations && r.supplier_open_obligations.length)
    ? r.supplier_open_obligations
    : (r.allocations || []).map(a => ({obligation_id: a.obligation_id, due_at: a.due_at, amount_mxn: a.obligation_amount_mxn || a.allocated_mxn}));

  const editorHtml = r.blocked
    ? '<div style="color:var(--red-fg);font-size:13.5px;margin:12px 0;">Blocked duplicate / already-settled UUID — excluded to prevent double payment.</div>'
    : pool.map((o, j) => {
        const checked = allocMap[o.obligation_id] !== undefined;
        const val = checked ? allocMap[o.obligation_id].toFixed(2) : '0.00';
        return `<div class="split-row">
          <label style="display:flex;align-items:center;gap:8px;cursor:pointer;">
            <input type="checkbox" class="split-chk" data-oid="${o.obligation_id}" data-due="${o.due_at}" data-obamt="${o.amount_mxn}" ${checked?'checked':''} onchange="toggleSplitRow(this, ${j})">
            <div><div class="cell-primary">${o.obligation_id}</div><div class="cell-sub">Due ${o.due_at} · Open ${fmtMxn(o.amount_mxn)}</div></div>
          </label>
          <input type="number" step="0.01" min="0" class="split-input" id="split-val-${j}" value="${val}" ${checked?'':'disabled'} oninput="updateSplitBalance()">
        </div>`;
      }).join('');

  document.getElementById('drawer-body').innerHTML = `
    <div class="drawer-top">
      <div class="drawer-title">Payment reconciliation detail</div>
      <button class="icon-btn" onclick="closeAllOverlays()"><span class="ic">${window.CLARA_ICONS.close}</span></button>
    </div>
    <span class="pill ${cls}">${lbl}</span>
    <div class="drawer-amt">${fmtMxn(r.amount_mxn)}</div>
    <div style="color:var(--colors-fg-low);font-size:14px;margin-bottom:16px;">${r.supplier_id} · ${r.payment_id}</div>
    <div class="kv-row"><span class="kv-k">Payment method</span><span class="kv-v">${humanMethod(r.funding, r.provider)}</span></div>
    <div class="kv-row"><span class="kv-k">Pre-flight note</span><span class="kv-v" style="max-width:230px;">${r.audit_note}</span></div>
    <div style="font-size:12px;font-weight:600;text-transform:uppercase;color:var(--colors-fg-low);margin:18px 0 8px;">Interactive SAT Invoice Split Editor (${pool.length} open)</div>
    ${editorHtml}
    ${!r.blocked ? '<div class="sum-banner" id="split-balance-banner">Calculating...</div>' : ''}
  `;
  document.getElementById('drawer-footer').innerHTML = !r.blocked
    ? `<button class="btn btn-primary" style="width:100%;justify-content:center;" onclick="saveCustomSplit()">Save &amp; confirm invoice split</button>`
    : `<button class="btn btn-ghost" style="width:100%;justify-content:center;" onclick="closeAllOverlays()">Close</button>`;

  document.getElementById('backdrop').classList.add('open');
  document.getElementById('slide-drawer').classList.add('open');
  if (!r.blocked) updateSplitBalance();
}

function toggleSplitRow(chk, j) {
  const inp = document.getElementById('split-val-' + j);
  inp.disabled = !chk.checked;
  inp.value = chk.checked ? Number(chk.getAttribute('data-obamt')).toFixed(2) : '0.00';
  updateSplitBalance();
}

function updateSplitBalance() {
  const r = currentBatch.rows[drawerRowIdx];
  const target = Number(r.amount_mxn);
  let sum = 0;
  document.querySelectorAll('.split-chk').forEach((chk, j) => {
    if (chk.checked) sum += Number(document.getElementById('split-val-' + j).value || 0);
  });
  const rem = target - sum;
  const el = document.getElementById('split-balance-banner');
  if (!el) return;
  el.style.background = Math.abs(rem) <= 0.05 ? 'var(--green-bg)' : 'var(--amber-bg)';
  el.style.color = Math.abs(rem) <= 0.05 ? 'var(--green-fg)' : 'var(--amber-fg)';
  el.textContent = `Allocated ${fmtMxn(sum)} of ${fmtMxn(target)} · ${fmtMxn(Math.abs(rem))} ${rem >= -0.05 ? 'unallocated' : 'over-allocated'}`;
}

function saveCustomSplit() {
  const r = currentBatch.rows[drawerRowIdx];
  const newAllocs = [];
  document.querySelectorAll('.split-chk').forEach((chk, j) => {
    if (!chk.checked) return;
    const allocAmt = Number(document.getElementById('split-val-' + j).value || 0);
    if (allocAmt <= 0) return;
    const obAmt = Number(chk.getAttribute('data-obamt'));
    newAllocs.push({
      obligation_id: chk.getAttribute('data-oid'),
      due_at: chk.getAttribute('data-due'),
      obligation_amount_mxn: obAmt.toFixed(2),
      allocated_mxn: allocAmt.toFixed(2),
      remaining_balance_mxn: Math.max(0, obAmt - allocAmt).toFixed(2),
    });
  });
  if (!newAllocs.length) { showToast('Select at least one SAT invoice to allocate.'); return; }
  r.allocations = newAllocs;
  r.status = 'READY_AUTO_LINK';
  r.audit_note = `Custom split confirmed (${newAllocs.length} SAT invoice${newAllocs.length>1?'s':''} linked).`;
  recalcSummary();
  closeAllOverlays();
  renderBatch(drawerRowIdx);
  setTimeout(() => renderBatch(-1), 650);
  showToast(`Saved custom split for ${r.payment_id} (${newAllocs.length} invoice(s) linked).`);
}

function openHistoryDrawer(p) {
  document.getElementById('drawer-body').innerHTML = `
    <div class="drawer-top">
      <div class="drawer-title">Payment detail</div>
      <button class="icon-btn" onclick="closeAllOverlays()"><span class="ic">${window.CLARA_ICONS.close}</span></button>
    </div>
    <span class="pill ${p.status==='SETTLED'?'pill-green':'pill-red'}">${p.status==='SETTLED'?'Paid':'Rejected'}</span>
    <div class="drawer-amt">${fmtMxn(p.amount_mxn)}</div>
    <div style="color:var(--colors-fg-low);font-size:14px;margin-bottom:18px;">${p.payment_id}</div>
    <div class="kv-row"><span class="kv-k">Created at</span><span class="kv-v">${p.created_at}</span></div>
    <div class="kv-row"><span class="kv-k">Origin</span><span class="kv-v">${p.origin.replace(/_/g,' ')}</span></div>
    <div class="kv-row"><span class="kv-k">Payment method</span><span class="kv-v">${humanMethod(p.funding, p.provider)}</span></div>
    <div class="kv-row"><span class="kv-k">SPEI Fee</span><span class="kv-v">${fmtMxn(p.fee_mxn)}</span></div>
  `;
  document.getElementById('drawer-footer').innerHTML = `<button class="btn btn-ghost" style="width:100%;justify-content:center;" onclick="closeAllOverlays()">Close</button>`;
  document.getElementById('backdrop').classList.add('open');
  document.getElementById('slide-drawer').classList.add('open');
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

function openConfirmModal() {
  const s = currentBatch.summary;
  const totalDisp = currentBatch.rows.filter(r => !r.blocked).reduce((a, r) => a + Number(r.amount_mxn), 0);
  document.getElementById('confirm-summary').innerHTML = `
    <div class="kv-row"><span class="kv-k">Payments to send</span><span class="kv-v" style="font-weight:600;">${s.dispatchable_rows} SPEI transfers</span></div>
    <div class="kv-row"><span class="kv-k">Total dispatch amount</span><span class="kv-v" style="font-weight:600;">${fmtMxn(totalDisp)} MXN</span></div>
    <div class="kv-row"><span class="kv-k">Duplicates blocked</span><span class="kv-v" style="color:var(--red-fg);">${s.blocked} excluded safely</span></div>
    <div class="kv-row"><span class="kv-k">Projected auto-match rate</span><span class="kv-v" style="color:var(--green-fg);font-weight:600;">${s.projected_auto_match_pct}% (vs 72.4% legacy V1)</span></div>
  `;
  document.getElementById('backdrop').classList.add('open');
  document.getElementById('modal-confirm').classList.add('open');
}

async function executeDispatch() {
  const res = await fetch('/api/dispatch', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(currentBatch)
  });
  const d = await res.json();
  closeAllOverlays();
  showToast(`Dispatched ${d.dispatched} SPEI payments — now live in the Payments tab (${currentBatch.summary.blocked} blocked duplicate excluded).`);
}

async function runProvaRetry() {
  const res = await fetch(`/api/prova-retry?company_id=${encodeURIComponent(currentCompany)}`, {method:'POST'});
  const d = await res.json();
  showToast(`Provider A T+1 retry checked ${d.candidates_checked} payments: ${d.newly_matched_count} newly matched (${d.q2_not_auto_before_pct}% -> ${d.q2_not_auto_after_pct}%).`);
}

async function openErpModal() {
  document.getElementById('backdrop').classList.add('open');
  document.getElementById('modal-erp').classList.add('open');
  await refreshErpPreview();
}

async function refreshErpPreview() {
  const fmt = document.getElementById('erp-format-select').value;
  const res = await fetch('/api/erp-preview', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({batch: currentBatch, erp_format: fmt})
  });
  const d = await res.json();
  document.getElementById('erp-preview-tbody').innerHTML = d.entries.map(e => `
    <tr>
      <td><strong>${e.poliza_ref}</strong></td>
      <td>${e.account_code}</td>
      <td>${e.obligation_uuid}</td>
      <td style="text-align:right;font-variant-numeric:tabular-nums;">${Number(e.debit_mxn)>0 ? fmtMxn(e.debit_mxn) : '—'}</td>
      <td style="text-align:right;font-variant-numeric:tabular-nums;">${Number(e.credit_mxn)>0 ? fmtMxn(e.credit_mxn) : '—'}</td>
    </tr>`).join('') || '<tr><td colspan="5" style="text-align:center;color:#71757A;padding:18px;">No allocated rows to export.</td></tr>';
}

async function exportErpCsv() {
  const sel = document.getElementById('erp-format-select');
  const fmt = sel ? sel.value : 'CONTPAQI';
  const res = await fetch(`/api/export-erp?format=${encodeURIComponent(fmt)}`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(currentBatch)});
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = `${currentCompany}_${fmt.toLowerCase()}_poliza.csv`; a.click();
  closeAllOverlays();
  showToast(`Exported ${currentCompany}_${fmt.toLowerCase()}_poliza.csv (UTF-8 BOM double-entry poliza ready).`);
}

async function loadHistory() {
  const res = await fetch(`/api/payments?company_id=${encodeURIComponent(currentCompany)}`);
  histPayments = await res.json();
  renderHistory();
}
function renderHistory() {
  const q = (document.getElementById('hist-search').value || '').toUpperCase();
  const rows = histPayments.filter(p => !q || p.payment_id.includes(q) || p.origin.includes(q)).slice(0, 50);
  document.getElementById('hist-footer-count').textContent = `1 to ${rows.length} of ${histPayments.length} payments`;
  document.getElementById('hist-tbody').innerHTML = rows.map((p, i) => `
    <tr class="row-click" onclick="openHistoryDrawer(histPayments[${i}])">
      <td class="cell-primary">${p.payment_id}</td>
      <td class="amount">${fmtMxn(p.amount_mxn)}</td>
      <td>${p.created_at.slice(0,10)}</td>
      <td>${p.origin.replace(/_/g,' ')}</td>
      <td>${humanMethod(p.funding, p.provider)}</td>
      <td><span class="pill ${p.status==='SETTLED'?'pill-green':'pill-red'}">${p.status==='SETTLED'?'Paid':'Rejected'}</span></td>
      <td style="text-align:right;"><span class="ic" style="color:var(--colors-fg-low);">${window.CLARA_ICONS.dots}</span></td>
    </tr>`).join('') || '<tr><td colspan="7" style="text-align:center;color:#71757A;padding:30px;">No historical payments.</td></tr>';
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
