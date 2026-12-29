"""
Comprehensive offline unit & integration test suite (Python 3.9+ stdlib unittest).
Covers PRD 2 (Annex 1 company_review.csv exact contract + unseen companies)
and PRD 1 (Smart Bulk V3 AC1-AC4 + all 8 edge cases).
"""
from __future__ import annotations

import csv
import io
import re
import tempfile
import unittest
from collections import Counter
from decimal import Decimal
from pathlib import Path

from billpay_app.reconciliation import (
    build_auto_retry_queue,
    export_desktop_erp_csv,
    load_company_context,
    push_reconciled_to_erp_agent,
    run_prova_t1_retry,
    validate_bulk_batch,
)
from billpay_app.review import REVIEW_COLUMNS, compute_company_review, write_company_review

OFFICIAL_DATA_DIR = Path(__file__).resolve().parents[3] / "fuentes" / "data"


def _write_csv(path: Path, fieldnames, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def _create_synthetic_unseen_dataset(root: Path) -> None:
    """Create a brand-new unseen 6-company folder testing every Annex 1 & Smart Bulk V3 edge case."""
    _write_csv(root / "companies.csv",
        ["company_id", "activated_at", "acquisition_channel", "offer_code", "offer_ends_at",
         "industry", "state", "employee_band", "finance_team_size", "erp_type",
         "has_own_funds_account", "credit_line_mxn", "analytics_consent"],
        [
            # 1. IMMATURE (activated exactly at cutoff 2026-01-08 00:00:00) — overrides ACTIVE
            {"company_id": "UNSEEN-01", "activated_at": "2026-01-08 00:00:00", "erp_type": "DESKTOP_ERP", "employee_band": "51-250"},
            # 2. ACTIVE (settled payment in May-Jul, even with disconnected coverage) — overrides INSUFFICIENT_DATA
            {"company_id": "UNSEEN-02", "activated_at": "2025-06-01 10:00:00", "erp_type": "DESKTOP_ERP", "employee_band": "51-250"},
            # 3. INSUFFICIENT_DATA (fragmented COMPLETE missing 1 single day: 2026-05-16)
            {"company_id": "UNSEEN-03", "activated_at": "2025-03-01 10:00:00", "erp_type": "CLOUD_ERP", "employee_band": "51-250"},
            # 4. NOT_DUE (only 1 month of Q2 has obligations)
            {"company_id": "UNSEEN-04", "activated_at": "2025-03-01 10:00:00", "erp_type": "SPREADSHEET", "employee_band": "11-50"},
            # 5. LAPSED (complete Q2 coverage, 2 months due, 0 May-Jul payments)
            {"company_id": "UNSEEN-05", "activated_at": "2025-03-01 10:00:00", "erp_type": "DESKTOP_ERP", "employee_band": "251+"},
            # 6. EMPTY company (0 obligations, 0 payments, 0 economics -> tests empty "" cells)
            {"company_id": "UNSEEN-06", "activated_at": "2025-02-01 00:00:00", "erp_type": "NONE", "employee_band": "1-10"},
        ]
    )

    _write_csv(root / "data_coverage.csv",
        ["company_id", "source", "period_start", "period_end", "status", "reason"],
        [
            {"company_id": "UNSEEN-01", "source": "SAT_SYNC", "period_start": "2026-01-08", "period_end": "2026-07-05", "status": "COMPLETE", "reason": ""},
            {"company_id": "UNSEEN-02", "source": "SAT_SYNC", "period_start": "2026-04-01", "period_end": "2026-05-01", "status": "DISCONNECTED", "reason": "AUTH_EXPIRED"},
            # Fragmented COMPLETE missing 2026-05-16 (90 of 91 days)
            {"company_id": "UNSEEN-03", "source": "SAT_SYNC", "period_start": "2026-04-01", "period_end": "2026-05-15", "status": "COMPLETE", "reason": ""},
            {"company_id": "UNSEEN-03", "source": "SAT_SYNC", "period_start": "2026-05-17", "period_end": "2026-06-30", "status": "COMPLETE", "reason": ""},
            {"company_id": "UNSEEN-04", "source": "SAT_SYNC", "period_start": "2026-01-01", "period_end": "2026-07-05", "status": "COMPLETE", "reason": ""},
            {"company_id": "UNSEEN-05", "source": "SAT_SYNC", "period_start": "2026-01-01", "period_end": "2026-07-05", "status": "COMPLETE", "reason": ""},
            {"company_id": "UNSEEN-06", "source": "SAT_SYNC", "period_start": "2026-01-01", "period_end": "2026-07-05", "status": "COMPLETE", "reason": ""},
        ]
    )

    _write_csv(root / "obligations.csv",
        ["obligation_id", "company_id", "obligation_type", "supplier_id", "source", "issued_at",
         "due_at", "due_source", "amount_mxn", "settled_at", "settled_channel", "channel_source"],
        [
            # UNSEEN-02: open obligations for Smart Bulk V3 tests (1-to-1, 1->3 multi-invoice, partial, rounding, settled)
            {"obligation_id": "UUID-OPEN-1", "company_id": "UNSEEN-02", "obligation_type": "SUPPLIER_INVOICE", "supplier_id": "SUP-A", "due_at": "2026-06-10", "amount_mxn": "10000.00", "settled_at": "", "settled_channel": ""},
            {"obligation_id": "UUID-OPEN-2", "company_id": "UNSEEN-02", "obligation_type": "SUPPLIER_INVOICE", "supplier_id": "SUP-A", "due_at": "2026-06-12", "amount_mxn": "15000.00", "settled_at": "", "settled_channel": ""},
            {"obligation_id": "UUID-OPEN-3", "company_id": "UNSEEN-02", "obligation_type": "SUPPLIER_INVOICE", "supplier_id": "SUP-A", "due_at": "2026-06-14", "amount_mxn": "5000.00", "settled_at": "", "settled_channel": ""},
            {"obligation_id": "UUID-OPEN-4", "company_id": "UNSEEN-02", "obligation_type": "SUPPLIER_INVOICE", "supplier_id": "SUP-B", "due_at": "2026-06-15", "amount_mxn": "20000.00", "settled_at": "", "settled_channel": ""},
            {"obligation_id": "UUID-OPEN-5", "company_id": "UNSEEN-02", "obligation_type": "SUPPLIER_INVOICE", "supplier_id": "SUP-C", "due_at": "2026-06-18", "amount_mxn": "12159.98", "settled_at": "", "settled_channel": ""},
            {"obligation_id": "UUID-OPEN-RETRY", "company_id": "UNSEEN-02", "obligation_type": "SUPPLIER_INVOICE", "supplier_id": "SUP-R", "due_at": "2026-06-20", "amount_mxn": "7777.00", "settled_at": "", "settled_channel": ""},
            {"obligation_id": "UUID-SETTLED-1", "company_id": "UNSEEN-02", "obligation_type": "SUPPLIER_INVOICE", "supplier_id": "SUP-D", "due_at": "2026-05-10", "amount_mxn": "9500.00", "settled_at": "2026-05-09 10:00:00", "settled_channel": "BILLPAY"},
            {"obligation_id": "UUID-OUTSIDE-1", "company_id": "UNSEEN-02", "obligation_type": "SUPPLIER_INVOICE", "supplier_id": "SUP-D", "due_at": "2026-05-12", "amount_mxn": "500.00", "settled_at": "2026-05-12 10:00:00", "settled_channel": "OUTSIDE"},
            # UNSEEN-04: only 1 month due in Q2 -> NOT_DUE
            {"obligation_id": "OBL-04-1", "company_id": "UNSEEN-04", "supplier_id": "SUP-X", "due_at": "2026-05-15", "amount_mxn": "1000.00", "settled_at": "", "settled_channel": ""},
            # UNSEEN-05: 2 months due in Q2 -> LAPSED
            {"obligation_id": "OBL-05-1", "company_id": "UNSEEN-05", "supplier_id": "SUP-X", "due_at": "2026-04-15", "amount_mxn": "1000.00", "settled_at": "2026-04-16 09:00:00", "settled_channel": "OUTSIDE"},
            {"obligation_id": "OBL-05-2", "company_id": "UNSEEN-05", "supplier_id": "SUP-X", "due_at": "2026-06-15", "amount_mxn": "1000.00", "settled_at": "2026-06-16 09:00:00", "settled_channel": "OUTSIDE"},
        ]
    )

    _write_csv(root / "payments.csv",
        ["payment_id", "company_id", "created_at", "origin", "batch_id", "funding", "provider", "amount_mxn", "status", "fee_mxn"],
        [
            {"payment_id": "P-01", "company_id": "UNSEEN-01", "created_at": "2026-06-01 10:00:00", "origin": "SINGLE", "funding": "CREDIT_LINE", "provider": "PROV_B", "amount_mxn": "1000.00", "status": "SETTLED", "fee_mxn": "9.00"},
            {"payment_id": "P-02A", "company_id": "UNSEEN-02", "created_at": "2026-05-09 09:00:00", "origin": "BULK_FILE", "funding": "CREDIT_LINE", "provider": "PROV_B", "amount_mxn": "9500.00", "status": "SETTLED", "fee_mxn": "9.00"},
            {"payment_id": "P-02B", "company_id": "UNSEEN-02", "created_at": "2026-06-20 09:00:00", "origin": "BULK_FILE", "funding": "OWN_FUNDS", "provider": "PROV_A", "amount_mxn": "7777.00", "status": "SETTLED", "fee_mxn": "9.00"},
        ]
    )

    _write_csv(root / "payment_allocations.csv",
        ["allocation_id", "payment_id", "obligation_id", "allocated_mxn", "method", "allocated_at"],
        [
            # Multi-row AUTO allocation on P-02A (verifies deduplication by payment_id)
            {"allocation_id": "A-1", "payment_id": "P-02A", "obligation_id": "UUID-SETTLED-1", "allocated_mxn": "5000.00", "method": "AUTO", "allocated_at": "2026-05-09 09:01:00"},
            {"allocation_id": "A-2", "payment_id": "P-02A", "obligation_id": "UUID-SETTLED-1", "allocated_mxn": "4500.00", "method": "AUTO", "allocated_at": "2026-05-09 09:01:00"},
        ]
    )

    _write_csv(root / "monthly_economics.csv",
        ["company_id", "month", "settled_payments", "credit_funded_mxn", "payment_fee_revenue_mxn",
         "financing_fee_revenue_mxn", "cost_of_funds_mxn", "provider_cost_mxn", "support_contacts",
         "support_cost_mxn", "contribution_mxn"],
        [
            {"company_id": "UNSEEN-02", "month": "2026-04", "contribution_mxn": "100.10"},
            {"company_id": "UNSEEN-02", "month": "2026-05", "contribution_mxn": "200.25"},
            {"company_id": "UNSEEN-02", "month": "2026-06", "contribution_mxn": "300.00"},
            {"company_id": "UNSEEN-05", "month": "2026-04", "contribution_mxn": "-120.00"},
        ]
    )
    _write_csv(root / "matching_sessions.csv", ["session_id", "company_id", "started_at", "minutes", "payments_linked"], [])
    _write_csv(root / "dashboard_snapshot.csv", ["cohort_month", "tenure_period", "cohort_size", "companies_with_payment", "retention_pct", "metric_version"], [])


class TestCompanyReviewEngine(unittest.TestCase):
    def test_official_1200_companies_parity(self):
        if not OFFICIAL_DATA_DIR.exists():
            self.skipTest("Official data dir not present")
        rows = compute_company_review(OFFICIAL_DATA_DIR)
        self.assertEqual(len(rows), 1200)
        counts = Counter(r["retention_state"] for r in rows)
        self.assertEqual(counts["ACTIVE"], 540)
        self.assertEqual(counts["IMMATURE"], 300)
        self.assertEqual(counts["LAPSED"], 240)
        self.assertEqual(counts["NOT_DUE"], 90)
        self.assertEqual(counts["INSUFFICIENT_DATA"], 30)
        total_contrib = sum(Decimal(r["contribution_3m_mxn"]) for r in rows)
        self.assertEqual(total_contrib, Decimal("7791420.78"))

    def test_unseen_folder_priority_coverage_and_formatting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_synthetic_unseen_dataset(root)
            out_csv = root / "company_review.csv"
            rows = write_company_review(root, out_csv)
            by_id = {r["company_id"]: r for r in rows}

            # Strict priority rules
            self.assertEqual(by_id["UNSEEN-01"]["retention_state"], "IMMATURE")
            self.assertEqual(by_id["UNSEEN-02"]["retention_state"], "ACTIVE")
            self.assertEqual(by_id["UNSEEN-03"]["retention_state"], "INSUFFICIENT_DATA")
            self.assertEqual(by_id["UNSEEN-04"]["retention_state"], "NOT_DUE")
            self.assertEqual(by_id["UNSEEN-05"]["retention_state"], "LAPSED")
            self.assertEqual(by_id["UNSEEN-06"]["retention_state"], "NOT_DUE")

            # Exact metric math & empty "" cells on zero denominator
            self.assertEqual(by_id["UNSEEN-02"]["billpay_share_3m"], "0.950")
            self.assertEqual(by_id["UNSEEN-02"]["not_auto_matched_share_3m"], "0.500")
            self.assertEqual(by_id["UNSEEN-02"]["contribution_3m_mxn"], "600.35")
            self.assertEqual(by_id["UNSEEN-05"]["contribution_3m_mxn"], "-120.00")
            self.assertEqual(by_id["UNSEEN-06"]["billpay_share_3m"], "")
            self.assertEqual(by_id["UNSEEN-06"]["not_auto_matched_share_3m"], "")
            self.assertEqual(by_id["UNSEEN-06"]["contribution_3m_mxn"], "0.00")

            # Formatting regex audit on written CSV
            with out_csv.open("r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                self.assertEqual(reader.fieldnames, REVIEW_COLUMNS)
                for r in reader:
                    if r["billpay_share_3m"] != "":
                        self.assertRegex(r["billpay_share_3m"], r"^\d+\.\d{3}$")
                    if r["not_auto_matched_share_3m"] != "":
                        self.assertRegex(r["not_auto_matched_share_3m"], r"^\d+\.\d{3}$")
                    self.assertRegex(r["contribution_3m_mxn"], r"^-?\d+\.\d{2}$")
                    self.assertNotIn(",", r["contribution_3m_mxn"])


class TestSmartBulkV3Reconciliation(unittest.TestCase):
    def test_ac1_to_ac4_and_all_edge_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_synthetic_unseen_dataset(root)
            ctx = load_company_context(root, "UNSEEN-02")

            # Edge Case 7: SAT disconnected detection
            self.assertEqual(ctx.sat_status, "DISCONNECTED")
            self.assertEqual(ctx.sat_reason, "AUTH_EXPIRED")

            batch = [
                # AC2: Multi-invoice 1->3 ($30,000 = $10K + $15K + $5K for SUP-A)
                {"payment_id": "B-1", "supplier_id": "SUP-A", "amount_mxn": "30000.00", "funding": "OWN_FUNDS", "provider": "PROV_A", "uuid": ""},
                # AC3: Partial payment ($12,000 of $20,000 for SUP-B -> $8,000 remaining)
                {"payment_id": "B-2", "supplier_id": "SUP-B", "amount_mxn": "12000.00", "funding": "CREDIT_LINE", "provider": "PROV_B", "uuid": ""},
                # Edge Case 5: Rounding tolerance (+$0.02 vs $12,159.98 for SUP-C)
                {"payment_id": "B-3", "supplier_id": "SUP-C", "amount_mxn": "12160.00", "funding": "CREDIT_LINE", "provider": "PROV_B", "uuid": ""},
                # AC1 / Edge Case 4: Already-settled UUID hard block (does NOT block B-1..B-3)
                {"payment_id": "B-4", "supplier_id": "SUP-D", "amount_mxn": "9500.00", "funding": "OWN_FUNDS", "provider": "PROV_A", "uuid": "UUID-SETTLED-1"},
            ]
            res = validate_bulk_batch(ctx, batch)
            by_pid = {r["payment_id"]: r for r in res["rows"]}

            self.assertEqual(by_pid["B-1"]["status"], "SUGGESTED_MULTI_INVOICE")
            self.assertEqual(len(by_pid["B-1"]["allocations"]), 3)
            self.assertEqual(by_pid["B-2"]["status"], "SUGGESTED_PARTIAL")
            self.assertEqual(by_pid["B-2"]["allocations"][0]["remaining_balance_mxn"], "8000.00")
            self.assertEqual(by_pid["B-3"]["status"], "ROUNDING_TOLERANCE")
            self.assertEqual(by_pid["B-4"]["status"], "DUPLICATE_OR_SETTLED_UUID")
            self.assertTrue(by_pid["B-4"]["blocked"])
            self.assertEqual(res["summary"]["dispatchable_rows"], 3)

            # AC3 (PRD 1): PROV_A T+1 Retry matches P-02B ($7,777.00 -> UUID-OPEN-RETRY)
            retry = run_prova_t1_retry(ctx)
            self.assertEqual(retry["newly_matched_count"], 1)
            self.assertEqual(retry["q2_not_auto_before_pct"], 50.0)
            self.assertEqual(retry["q2_not_auto_after_pct"], 0.0)

            # AC4: Desktop ERP Export (UTF-8 BOM double-entry poliza for CONTPAQi / Aspel / SAP B1)
            for fmt in ("CONTPAQI", "ASPEL_COI", "SAP_B1"):
                erp_csv = export_desktop_erp_csv(res, erp_format=fmt)
                self.assertTrue(erp_csv.startswith("\ufeff"))
                erp_rows = list(csv.DictReader(io.StringIO(erp_csv.lstrip("\ufeff"))))
                # 5 allocations x 2 double-entry lines (Debit AP + Credit Funding) = 10 rows
                self.assertEqual(len(erp_rows), 10)
                self.assertNotIn("B-4", {r["payment_id"] for r in erp_rows})
                tot_debit = sum(Decimal(r["debit_mxn"]) for r in erp_rows)
                tot_credit = sum(Decimal(r["credit_mxn"]) for r in erp_rows)
                self.assertEqual(tot_debit, tot_credit)
                b1_debit = sum(Decimal(r["debit_mxn"]) for r in erp_rows if r["payment_id"] == "B-1")
                self.assertEqual(b1_debit, Decimal("30000.00"))

    def test_empty_unseen_company_graceful_handling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_synthetic_unseen_dataset(root)
            ctx = load_company_context(root, "UNSEEN-06")
            res = validate_bulk_batch(ctx, [])
            self.assertEqual(res["summary"]["total_rows"], 0)

    def test_sample_csv_exists_and_cli_erp_profiles(self):
        sample_csv = Path(__file__).resolve().parents[1] / "samples" / "smart_bulk_v3_demo_batch.csv"
        self.assertTrue(sample_csv.exists(), "samples/smart_bulk_v3_demo_batch.csv must exist for evaluator upload tests")
        with sample_csv.open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 5)
        self.assertEqual(
            list(rows[0].keys()),
            ["payment_id", "supplier_id", "amount_mxn", "funding", "provider", "uuid"],
        )

    def test_cost_bounded_auto_retry_and_closed_loop_erp_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_synthetic_unseen_dataset(root)
            ctx = load_company_context(root, "UNSEEN-02")

            # 1. Event-driven cost-bounded Auto-Retry Queue (max 4 attempts)
            q = build_auto_retry_queue(ctx)
            self.assertEqual(q["policy"]["max_attempts"], 4)
            self.assertEqual(q["summary"]["total_pending"], 1)
            self.assertEqual(q["items"][0]["payment_id"], "P-02B")
            self.assertEqual(q["items"][0]["retry_state"], "SCHEDULED_EVENT_RETRY")

            # 2. Closed-loop ERP Sync Agent confirmation + ERP Ledger Balanced ($0.00 variance)
            batch = [
                {"payment_id": "S-1", "supplier_id": "SUP-A", "amount_mxn": "30000.00", "funding": "CREDIT_LINE", "provider": "PROV_B", "uuid": ""},
            ]
            res = validate_bulk_batch(ctx, batch)
            erp_ok = push_reconciled_to_erp_agent("UNSEEN-02", res["rows"], erp_format="CONTPAQI", agent_online=True)
            self.assertTrue(erp_ok["all_balanced"])
            self.assertEqual(erp_ok["total_variance_mxn"], "0.00")
            self.assertEqual(erp_ok["receipts"][0]["agent_status"], "SYNC_AGENT_CONFIRMED")
            self.assertEqual(erp_ok["receipts"][0]["erp_ledger_status"], "ERP_LEDGER_BALANCED")
            self.assertTrue(erp_ok["receipts"][0]["erp_poliza_id"].startswith("POL-EGR-2026-"))

            # 3. Offline local ERP server queues safely for Agent retry
            erp_off = push_reconciled_to_erp_agent("UNSEEN-02", res["rows"], erp_format="ASPEL_COI", agent_online=False)
            self.assertEqual(erp_off["receipts"][0]["agent_status"], "QUEUED_AGENT_RETRY")
            self.assertEqual(erp_off["receipts"][0]["erp_ledger_status"], "PENDING_LOCAL_SERVER")


if __name__ == "__main__":
    unittest.main()
