# Clara BillPay Mexico (SPEI) — Deterministic Review Engine & Smart Bulk V3

Offline Python 3.9+ application (zero external dependencies, zero LLM dependency) built for the **Product Lead: Payments Mexico** business case.

## Architecture (Clean Separation by User)
1. **Internal Analytics Engine (`review` — Option F / Annex 1):** Single-command deterministic CLI that reads any folder of the 8 standard BillPay CSV files (including unseen companies) and outputs `company_review.csv` with the exact 5 columns defined in Annex 1.
2. **Customer-Facing End-to-End Feature (`Smart Bulk V3` — Option A Stages 1 & 2):** Single-tenant AP reconciliation workbench styled with Clara's live BillPay Design System (`#011131` sidebar, `#A4EB71` accent, `#0853B6` primary CTAs, `SAT connected` pill):
   - Pre-flight UUID validation & duplicate/already-settled hard block (without blocking valid rows)
   - Deterministic matching waterfall: `1-to-1` -> **Multi-Invoice (`1->N` subset-sum, FIFO)** -> **Partial Payment** -> Rounding Tolerance (`<= MXN 0.05`)
   - Automated **T+1 `PROV_A` Matcher Retry** (neutralizing `PROV_A`'s next-day statement delay)
   - **1-Click Desktop ERP Reconciliation Export** (UTF-8 BOM CSV for CONTPAQi / Aspel / SAP B1)
   - Proactive **SAT/ERP Disconnect Banner** (`AUTH_EXPIRED` / `AUTH_REVOKED`)

## Quick Start (100% Offline, Python 3.9+)

### 1. Generate `company_review.csv` (Official Annex 1 Command)
```bash
python3 -m billpay_app review --data-dir /path/to/8_csv_folder --out company_review.csv
```

### 2. Launch Interactive Clara-Native Web UI (`Smart Bulk V3` + Internal Ops Triage)
```bash
python3 -m billpay_app serve --data-dir /path/to/8_csv_folder --port 8765
# Open http://127.0.0.1:8765
```

### 3. Run `Smart Bulk V3` & Desktop ERP Export via CLI
```bash
python3 -m billpay_app bulk-v3 --data-dir /path/to/8_csv_folder --company CMP-10767 --export erp_reconciliation.csv
```

### 4. Run Automated Test Suite
```bash
python3 -m unittest discover -s tests -v
```
