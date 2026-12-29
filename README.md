# Clara BillPay Mexico (SPEI) — Smart Reconciliation, ERP Sync & Annex 1 Engine

> **Product Lead: Payments Mexico (SPEI) — Final Business Case Submission**  
> **Author:** Juan Bustamante · **Date:** December 29, 2026  
> **Runtime:** 100% Offline **Python 3.9+ standard library** (**zero external packages**, zero `pip install`, zero `npm`, zero paid APIs/LLMs).

---

## Executive Summary (TL;DR)

| Finding / Metric | Audited Value | Strategic Implication |
|---|---|---|
| **True Mature Churn** | **`26.7%`** (`240/900`) | Dashboard's `50.4%` alarm exaggerates churn ~2× (`214` accounts never left: `94` active 31–65d, `90` seasonal, `30` silent SAT disconnects). |
| **Root Cause (Desktop ERP Pain)** | **`78.8%` churn** at `>15%` errors | Nearly **3× higher churn** than spreadsheets (`27.8%`) at identical error rates due to manual month-end *póliza* re-entry in CONTPAQi/Aspel. |
| **Revenue at Stake** | **`MXN 4.63M/yr`** active leak | Plus **`MXN 8.37M/yr`** in high-volume Desktop ERP accounts (`99.4%` of Q2 gross margin comes from credit). |
| **2-Quarter Bet (`64/72` eng-w + `8w` Gate)** | **`MXN 2.27M` → `+58% ROI`** | **`7.6-month` payback** (`79%` heavy backend & ERP infra vs. `21%` UI) vs. **`-113% ROI`** on Collections Pilot (Option C). |

---

## What Is Inside This Repository

1. **Official Annex 1 Deterministic Engine (`billpay_app/review.py`):**
   - Single-command CLI reading **any** folder containing the 8 standard BillPay CSV files (including unseen companies) and writing `company_review.csv` with the exact 5 Annex 1 columns, formatting, and priority rules (`0` mismatches across all `6,000` cells on the official 1,200-company dataset).
2. **End-to-End Customer Product (`Smart Reconciliation` + `Desktop ERP Sync` — `billpay_app/reconciliation.py` & `billpay_app/static/`):**
   - **Pure single-tenant Clara BillPay UI at `/`** (built with Clara's live CSS tokens `#011131`, `#A4EB71`, `#0853B6` and verbatim Clara SVG icons — zero internal/ops controls exposed to customers):
     - **Unified Bulk + Individual Payments:** Pay individual open SAT CFDIs (`Single payment` / `Invoices (SAT) → Pay Single`) or upload Bulk CSVs (`Smart Bulk V3`).
     - **Bulk AND Individual Manual Controls:** Multi-select checkboxes + floating **Bulk Action Bar** (`Accept Selected`, `Switch Credit/Digital in Bulk`, `Push Selected to ERP`) + **Individual Interactive SAT Split Editor Drawer** (`1→N`, partial, `$0.00 unallocated` live bar).
     - **Cost-Bounded Event-Driven Auto-Retry Engine (`Auto-Retry Queue`):** Zero blind polling — wakes **only** on `PROV_A` T+1 statement arrival or SAT CFDI delta, capped at **4 attempts** (`T+0 → T+1 PROV_A → T+3d SAT → T+7d Final Sweep → Dead-Letter Manual Queue`).
     - **Closed-Loop ERP Sync Agent & Two-Way Ledger Verification (`Accounting → ERP Sync`):** Automatically posts balanced double-entry *pólizas* to **CONTPAQi / Aspel COI / SAP B1** — confirming both **(1) Sync Agent ACK (`POL-EGR-2026-XXXX`)** and **(2) ERP Ledger Balanced (`SUM(Debit) == SUM(Credit)`, `$0.00` variance)**. Includes offline local server auto-queueing & discrete `Offline CSV Fallback`.
   - **Strictly Isolated Internal Ops Triage (Option F):** Accessible only via CLI (`review`) or separate internal route **`/internal`** (completely hidden from customer `/`).
3. **Complete Product & Strategy Documentation Pack (`docs/`):** All PRDs, 72-week engineering breakdown, 24-week roadmap, Clara UI Design System, discovery synthesis, and the 10-slide Keynote walkthrough deck.

---

## Quick Start (60 Seconds · Zero Dependencies)

> **Data Confidentiality Note:** None of Clara's original 8 CSV files are stored in this repository (`.gitignore` excludes `data/`). Point `--data-dir` to your local folder containing the 8 standard CSVs (or place them in `./data` and omit `--data-dir`).

### 1. Run the Automated Test Suite (`6/6` tests — runs immediately with no external data)
```bash
python3 -m unittest discover -s tests -v
```

### 2. Generate Official Annex 1 `company_review.csv` (Works on Any Unseen 8-CSV Folder)
```bash
python3 -m billpay_app review --data-dir /path/to/8_csv_folder --out company_review.csv
```

### 3. Launch the Interactive Clara-Native Web Prototype (`Smart Reconciliation` + `ERP Sync`)
```bash
python3 -m billpay_app serve --data-dir /path/to/8_csv_folder --port 8765 --open
```
*(Or open `http://127.0.0.1:8765` in any browser.)*

### 4. Run Pre-Flight Reconciliation & Double-Entry ERP *Póliza* Export via CLI
```bash
python3 -m billpay_app bulk-v3 \
  --data-dir /path/to/8_csv_folder \
  --company CMP-10116 \
  --erp-profile CONTPAQI \
  --export erp_poliza_contpaqi.csv
```
Supported `--erp-profile` values: `CONTPAQI`, `ASPEL_COI`, `SAP_B1`.

---

## 3-Minute Evaluator Walkthrough (Live Web UI)

Once `serve` is running at `http://127.0.0.1:8765` (defaults to **`CMP-10116 · DESKTOP_ERP · 51-250`**):

1. **Bulk & Individual Reconciliation (`Payments → SPEI → Smart Reconciliation`):**
   - Check 2+ rows → use the dark **Bulk Action Bar** (`Accept Selected`, `Switch to Credit · PROV_B`, `Switch to Digital · PROV_A`) and watch the **Live Credit Line & Fee Strip** recalculate.
   - Click any row to open the **Individual SAT Split Editor Drawer** (`1→N` / partial custom split with `$0.00 unallocated` check).
   - Click **`+ Bulk CSV`** to upload [`samples/smart_bulk_v3_demo_batch.csv`](samples/smart_bulk_v3_demo_batch.csv) (or click **`+ Single payment`** / **`Management → Invoices (SAT) → Pay Single`** for individual payments).
2. **Closed-Loop ERP Sync & Two-Way Ledger Verification (`Send & Auto-Sync` → `Accounting → ERP Sync`):**
   - Click **`Send & Auto-Sync`** → confirm → lands in **`Accounting → ERP Sync`** showing **Sync Agent Confirmed (`POL-EGR-2026-XXXX`)** AND **ERP Confirmed · `$0.00` Variance** (`SUM(Debit) == SUM(Credit)`).
   - Toggle **`Simulate Local Server Offline`** to test automatic Agent queueing and auto-flush on reconnect (with `Offline CSV Fallback` only as a secondary escape hatch).
3. **Cost-Bounded Event-Driven Auto-Retry (`Auto-Retry Queue` tab):**
   - Inspect the **4-attempt capped, zero-polling policy** on `CMP-10116`'s real unallocated `PROV_A` payments.
   - Click **`Demo: Simulate T+1 Statement Arrival`** to watch real `PROV_A` payments recover live (`33.3% → 25.0%` Q2 friction) and auto-sync straight to `Accounting → ERP Sync`.
4. **Defensive Edge Cases & Isolated Internal Tool:**
   - Switch company dropdown to **`CMP-10016`** to trigger the red **`SAT disconnected (AUTH_EXPIRED)`** pill and reconnect banner.
   - Open **`http://127.0.0.1:8765/internal`** directly in a separate tab to inspect Clara's strictly isolated Internal Ops (`Option F` / `company_review.csv`) triage view.

---

## Documentation & Strategy Pack (`docs/`)

| Document | Description | Link |
|---|---|---|
| **One-Page Executive Memo** | Official 1-page decision memo (Dec 29, 2026) with visual mini-dashboard & ROI summary | [BillPay-Mexico-One-Page-Memo-Juan-Bustamante.pdf](docs/BillPay-Mexico-One-Page-Memo-Juan-Bustamante.pdf) |
| **PRD 1: Smart Reconciliation (v1.3)** | Full PRD covering Bulk+Single, 4-attempt Auto-Retry, ERP Sync Agent, Alpha→GA rollout, PMM/CARE/CS/Ops enablement & BPMN | [02-PRD-Smart-Bulk-V3-End-to-End-Reconciliation.docx](docs/02-PRD-Smart-Bulk-V3-End-to-End-Reconciliation.docx) |
| **PRD 2: Annex 1 Engine** | Exact 5-column deterministic `company_review.csv` contract & pipeline spec | [03-PRD-Company-Review-Deterministic-Engine.docx](docs/03-PRD-Company-Review-Deterministic-Engine.docx) |
| **72-Week Engineering Allocation** | Line-item capacity breakdown proving 79% heavy Backend/ERP Infra vs. 21% UI/QA | [05-Engineering-Capacity-Allocation-72-Weeks-BillPay-MX.docx](docs/05-Engineering-Capacity-Allocation-72-Weeks-BillPay-MX.docx) |
| **24-Week Roadmap & Financial Model** | Dependency-locked Gantt, Option A+B+F vs. Option C model, and 6-point CPO defense | [01-Phase2-Strategy-Roadmap-and-Market-Fit-BillPay-MX.pdf](docs/01-Phase2-Strategy-Roadmap-and-Market-Fit-BillPay-MX.pdf) |
| **E2E Keynote Walkthrough (10 Slides)** | Visual prototype walkthrough deck with Retina captures, Alpha→GA & 72w allocation | [Smart-Bulk-V3-E2E-Walkthrough-BillPay-MX.pptx](docs/Smart-Bulk-V3-E2E-Walkthrough-BillPay-MX.pptx) |
| **Clara UI/UX Design Spec** | Live Clara CSS tokens, 10-component catalog, and all 8 edge-case UI states | [04-UI-UX-Design-Spec-Smart-Bulk-V3-Clara-BillPay.pdf](docs/04-UI-UX-Design-Spec-Smart-Bulk-V3-Clara-BillPay.pdf) |
| **Phase 1 Forensic Discovery Synthesis** | Complete SQLite audit (`151,706` rows), statistical tests (`p=0.66`/`p=0.27`), and unit economics | [03-Executive-Problem-Synthesis-and-Prototype-Decision-BillPay-MX.pdf](docs/03-Executive-Problem-Synthesis-and-Prototype-Decision-BillPay-MX.pdf) |

### Visual Architecture & 24-Week Roadmap

![24-Week Execution Roadmap Gantt](docs/fig_roadmap_24w_gantt.png)

![End-to-End BPMN 4-Swimlane Architecture](docs/fig_smart_bulk_v3_e2e_swimlane.png)

---

## Repository Structure

```text
billpay-mx-app/
├── billpay_app/
│   ├── __main__.py          # Offline CLI: review | bulk-v3 | serve
│   ├── review.py            # Deterministic Annex 1 company_review.csv engine
│   ├── reconciliation.py    # Pre-flight matcher, 4-attempt Auto-Retry & ERP Sync Agent
│   ├── web.py               # Offline stdlib HTTP server (/ customer UI, /internal ops)
│   └── static/              # Clara-native HTML/CSS/JS + 25 verbatim Clara SVGs
├── samples/
│   └── smart_bulk_v3_demo_batch.csv   # Ready-to-upload CSV sample for evaluator testing
├── tests/
│   └── test_billpay_app.py  # 6 automated unit & integration tests (Annex 1 + E2E)
├── docs/                    # Full PRDs, Roadmap, Gantt, BPMN, 72w Allocation & Keynote PPTX
└── README.md
```
