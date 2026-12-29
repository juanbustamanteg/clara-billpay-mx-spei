# Clara BillPay Mexico (SPEI) — Deterministic Review Engine & Smart Reconciliation

100% offline **Python 3.9+** application (**zero external dependencies**, zero `pip install`, zero `npm`, zero paid APIs/LLMs) built for the **Product Lead: Payments Mexico (SPEI)** business case.

---

## Architecture (Strict Tenant & User Separation)
1. **Internal Analytics Engine (`review` — Option F / Annex 1):**
   Single-command deterministic CLI that reads **any** folder containing the 8 standard BillPay CSV files (including unseen companies) and outputs `company_review.csv` with the exact 5 Annex 1 columns, formatting, and priority rules.
2. **Customer-Facing End-to-End Feature (`Smart Reconciliation` — Option A + Option B Closed-Loop):**
   Single-tenant AP payment, reconciliation, and ERP accounting workbench built with Clara's live BillPay Design System (`#011131` sidebar, `#A4EB71` lime accent, `#0853B6` primary CTAs, verbatim Clara SVG icons):
   - **Unified Bulk + Individual Flows:** Pay individual SAT invoices (`Single payment` / `Invoices (SAT) → Pay Single`), upload Bulk CSVs (`Smart Bulk V3`), or resolve unmatched payments in one inbox.
   - **Bulk AND Individual Manual Controls:** Multi-select checkboxes + floating **Bulk Action Bar** (`Accept Selected`, `Switch Funding in Bulk`, `Push Selected to ERP`) alongside an **Individual Interactive SAT Split Editor Drawer** (`1→N`, partial, manual CFDI pick).
   - **Cost-Bounded Event-Driven Auto-Retry Engine (`Auto-Retry Queue`):** Zero blind polling — wakes **only** on `PROV_A` T+1 statement arrival or SAT CFDI delta, capped at **4 attempts** (`T+0 → T+1 PROV_A Statement → T+3d SAT Delta → T+7d Final Sweep → Dead-Letter Manual Queue`) to protect Clara compute.
   - **Closed-Loop ERP Sync Agent & Two-Way Ledger Verification (`Accounting → ERP Sync`):** Automatically pushes balanced double-entry *pólizas* to **CONTPAQi / Aspel COI / SAP B1** via the Desktop Sync Agent — confirming both **(1) Sync Agent ACK (`POL-EGR-2026-XXXX`)** and **(2) ERP Ledger Balanced (`SUM(Debit) == SUM(Credit)`, `$0.00` variance)**. Includes offline local server queuing + discrete `Offline CSV Fallback`.

---

## Quick Start (Zero Dependencies · Python 3.9+)

> **Tip:** Point `--data-dir` to any folder containing the 8 standard BillPay CSV files (or place them in `./data` inside this repo and omit `--data-dir`).

### 1. Run the Automated Test Suite
```bash
python3 -m unittest discover -s tests -v
```

### 2. Generate `company_review.csv` (Official Annex 1 Command)
```bash
python3 -m billpay_app review --data-dir /path/to/8_csv_folder --out company_review.csv
```

### 3. Launch the Interactive Clara-Native Web UI
```bash
python3 -m billpay_app serve --data-dir /path/to/8_csv_folder --port 8765 --open
```

### 4. Run Smart Bulk Pre-Flight & Desktop ERP *Póliza* Export via CLI
```bash
python3 -m billpay_app bulk-v3 \
  --data-dir /path/to/8_csv_folder \
  --company CMP-10116 \
  --erp-profile CONTPAQI \
  --export erp_poliza_contpaqi.csv
```

---

## 3-Minute Evaluator Walkthrough (Closed-Loop Happy Path)

Once `serve` is running at `http://127.0.0.1:8765` (defaults to **`CMP-10116 · DESKTOP_ERP · 51-250`**):

1. **Unified Bulk + Individual Actions (`Payments → SPEI → Smart Reconciliation`):**
   - Select multiple rows with checkboxes → use the dark **Bulk Action Bar** to **Accept Selected** or **Switch Funding in Bulk** (`Credit · PROV_B` ↔ `Digital · PROV_A`) and watch the live **Credit Line & Fee Strip** recalculate.
   - Click any row to open the **Individual SAT Split Editor Drawer** (`1→N`, partial, `$0.00 unallocated`), or click **`+ Single payment`** / **`Management → Invoices (SAT) → Pay Single`** to test individual payments.
   - Click **`+ Bulk CSV`** to upload `samples/smart_bulk_v3_demo_batch.csv` (or download a fresh company template).
2. **Closed-Loop ERP Sync & Two-Way Ledger Verification (`Send & Auto-Sync` → `Accounting → ERP Sync`):**
   - Click **`Send & Auto-Sync`** → confirm in modal → you land directly in **`Accounting → ERP Sync`**, where the **Clara ERP Sync Agent** confirms every *póliza* (`POL-EGR-2026-XXXX`) AND the **ERP confirms `$0.00` ledger variance (`SUM(Debit) == SUM(Credit)`)** — zero manual CSV upload!
   - Click **`Simulate Local Server Offline`** to see how the Sync Agent queues *pólizas* safely and auto-flushes on reconnect (with `Offline CSV Fallback` only as a secondary escape hatch).
3. **Cost-Bounded Event-Driven Auto-Retry (`Auto-Retry Queue` tab):**
   - Inspect the **4-attempt capped event-driven policy** (zero blind polling) on `CMP-10116`'s real pending `PROV_A` payments.
   - Click **`Demo: Simulate T+1 Statement Arrival`** to watch real `PROV_A` payments recover automatically (`33.3% → 25.0%` Q2 friction) AND auto-sync straight into `Accounting → ERP Sync`.
4. **Edge Cases & Strictly Isolated Internal Ops (`Option F`):**
   - Switch company to **`CMP-10016`** to trigger the red **`SAT disconnected (AUTH_EXPIRED)`** pill and reconnect banner.
   - Note that the customer UI at `/` has **zero internal controls** (pure single-tenant BillPay). Clara's internal Annex 1 triage tool (`company_review.csv`) runs via CLI (`python3 -m billpay_app review ...`) or separately at **`http://127.0.0.1:8765/internal`**.

---

## Technical & Product Documentation (`docs/`)
All supporting product, strategy, engineering, and design artifacts referenced in the One-Page Executive Memo are bundled in `docs/`:
- `docs/BillPay-Mexico-One-Page-Memo-Juan-Bustamante.pdf` — Official 1-Page Executive Decision Memo (December 29, 2026)
- `docs/02-PRD-Smart-Bulk-V3-End-to-End-Reconciliation.docx` — Full PRD (v1.3) including Alpha→Beta→Pilot→GA rollout, PMM/CARE/CS/Ops enablement playbook, and BPMN 4-Swimlane diagram
- `docs/03-PRD-Company-Review-Deterministic-Engine.docx` — Deterministic Annex 1 (`company_review.csv`) contract & pipeline spec
- `docs/05-Engineering-Capacity-Allocation-72-Weeks-BillPay-MX.docx` — Line-item breakdown of all 72 engineering weeks (79% Backend/ERP Infra vs. 21% UI/QA)
- `docs/01-Phase2-Strategy-Roadmap-and-Market-Fit-BillPay-MX.pdf` — 24-week dependency-locked Gantt, financial model vs. Option C, and CPO trade-off defense
- `docs/fig_roadmap_24w_gantt.png` — High-resolution 24-week visual Gantt chart (renders inline on GitHub)
- `docs/fig_smart_bulk_v3_e2e_swimlane.png` — High-resolution BPMN 4-Swimlane architecture diagram (renders inline on GitHub)
- `docs/04-UI-UX-Design-Spec-Smart-Bulk-V3-Clara-BillPay.pdf` — Clara Design System tokens, component library, and 8 edge-case UI states
- `docs/Smart-Bulk-V3-E2E-Walkthrough-BillPay-MX.pptx` — 10-slide Keynote-grade E2E visual walkthrough
- `docs/03-Executive-Problem-Synthesis-and-Prototype-Decision-BillPay-MX.pdf` — Phase 1 forensic discovery synthesis & SQLite metrics

