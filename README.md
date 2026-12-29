# Clara BillPay Mexico (SPEI) — Deterministic Review Engine & Smart Bulk V3

100% offline **Python 3.9+** application (**zero external dependencies**, zero `pip install`, zero `npm`, zero paid APIs/LLMs) built for the **Product Lead: Payments Mexico (SPEI)** business case.

---

## Architecture (Strict Tenant & User Separation)
1. **Internal Analytics Engine (`review` — Option F / Annex 1):**
   Single-command deterministic CLI that reads **any** folder containing the 8 standard BillPay CSV files (including unseen companies) and outputs `company_review.csv` with the exact 5 Annex 1 columns, formatting, and priority rules.
2. **Customer-Facing End-to-End Feature (`Smart Bulk V3` — Option A Stages 1 & 2):**
   Single-tenant AP reconciliation workbench built with Clara's live BillPay Design System (`#011131` sidebar, `#A4EB71` lime accent, `#0853B6` primary CTAs, verbatim Clara SVG icons):
   - **Pre-flight UUID validation & hard duplicate/settled block** (isolates blocked rows without stalling valid payments)
   - **Deterministic matching waterfall:** `1-to-1` → **Multi-Invoice (`1→N` subset-sum, FIFO)** → **Partial Payment** → **Rounding Tolerance (`≤ MXN 0.05`)** → Manual Review
   - **Interactive SAT Invoice Split Editor Drawer:** toggle open CFDIs per supplier, edit custom MXN allocations, and verify `$0.00 unallocated` balance live
   - **Inline Funding Switcher + Live Credit/Fee & Friction Strip:** switch rows between `Credit line · Provider B` and `Digital account · Provider A` and see live credit line utilization, 2% financing & `$9 MXN` SPEI fees, and Q2 friction impact
   - **Automated `PROV_A` T+1 Matcher Retry:** idempotent next-day retry neutralizing `PROV_A`'s T+1 statement delay
   - **Mexican Desktop ERP Double-Entry *Póliza* Preview & Export:** `CONTPAQi`, `Aspel COI`, and `SAP Business One` layouts (`SUM(Debit) == SUM(Credit)`, UTF-8 BOM CSV)
   - **Live Dispatch Persistence:** confirming a batch persists live SPEI records directly into the `Payments` tab
   - **Proactive SAT/ERP Disconnect Banner:** flags `AUTH_EXPIRED` / `AUTH_REVOKED` companies immediately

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

### 3. Launch the Interactive Clara-Native Web UI (`Smart Bulk V3` + `Internal Ops`)
```bash
python3 -m billpay_app serve --data-dir /path/to/8_csv_folder --port 8765 --open
```
*(Or open `http://127.0.0.1:8765` manually in any browser.)*

### 4. Run `Smart Bulk V3` & Desktop ERP *Póliza* Export via CLI
```bash
python3 -m billpay_app bulk-v3 \
  --data-dir /path/to/8_csv_folder \
  --company CMP-10005 \
  --batch samples/smart_bulk_v3_demo_batch.csv \
  --erp-profile CONTPAQI \
  --export erp_poliza_contpaqi.csv
```
Supported `--erp-profile` values: `CONTPAQI`, `ASPEL_COI`, `SAP_B1`.

---

## 3-Minute Evaluator Walkthrough (Recommended Demo Path)

Once `serve` is running at `http://127.0.0.1:8765`:

1. **Pre-Flight Workbench & Live Credit/Fee Strip (`CMP-10005 · DESKTOP_ERP · 251+`):**
   - Loads automatically with a 5-row realistic batch (`READY_AUTO_LINK`, `MULTI_INVOICE 1→N`, `SUGGESTED_PARTIAL`, `ROUNDING_TOLERANCE`, and `BLOCKED · DUPLICATE`).
   - Toggle any row's **Method / Rail** dropdown (`Credit line · PROV_B` ↔ `Digital account · PROV_A`) and watch the **Live Credit Line Utilization & Fee Strip** recalculate immediately.
2. **Test Real CSV Upload (Drag & Drop):**
   - Click **`+ New bulk batch`** → upload `samples/smart_bulk_v3_demo_batch.csv` (or click **`Download V3 template`** to generate a live CSV for the active company).
3. **Interactive SAT Invoice Split Editor:**
   - Click **`Inspect / Edit`** on `SUP-34476` (`MULTI_INVOICE 1→N`).
   - Check/uncheck open SAT CFDIs, edit MXN amounts, verify the live `$0.00 unallocated` bar, and click **`Apply Split & Confirm`**.
4. **Mexican Desktop ERP Double-Entry *Póliza* Preview & Export:**
   - Click **`Export ERP Poliza`** → switch between **CONTPAQi**, **Aspel COI**, and **SAP Business One** → verify `SUM(Debit) == SUM(Credit)` with CFDI UUIDs → download UTF-8 BOM CSV.
5. **Live Dispatch Persistence + `PROV_A` T+1 Retry:**
   - Click **`Confirm & Send Batch`** → confirm in modal → switch to the **`Payments`** tab to see the newly dispatched `SMART_BULK_V3` rows persisted live (with the duplicate safely excluded).
   - Click **`Run PROV_A T+1 Retry`** to see before/after Q2 auto-match friction reduction.
6. **Edge Cases & Isolated Internal Ops (Option F):**
   - In the top company selector, switch to **`CMP-10016`** (`SAT_SYNC / AUTH_EXPIRED`) to trigger the red **`SAT disconnected`** pill and proactive reconnect banner.
   - Click **`Internal Ops (F)`** at the bottom of the left sidebar to inspect `company_review.csv` (all 5 Annex 1 columns), filter high-friction Mid-Market accounts (`>15%`), or download `company_review.csv`.
