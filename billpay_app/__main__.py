"""
Single-command offline CLI for Clara BillPay Mexico:
  1. Generate official Annex 1 company_review.csv:
       python3 -m billpay_app review --data-dir <csv_folder> --out company_review.csv
  2. Run Smart Bulk V3 pre-flight & Desktop ERP export via CLI:
       python3 -m billpay_app bulk-v3 --data-dir <csv_folder> --company CMP-10001 --export erp.csv
  3. Launch Clara-native interactive Web UI offline:
       python3 -m billpay_app serve --data-dir <csv_folder> --port 8765
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from .reconciliation import (
    build_demo_batch_for_company,
    export_desktop_erp_csv,
    load_company_context,
    run_prova_t1_retry,
    validate_bulk_batch,
)
from .review import write_company_review
from .web import serve_app


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="billpay_app",
        description="Clara BillPay Mexico — Deterministic Annex 1 Engine & Smart Bulk V3 Prototype",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rev = sub.add_parser("review", help="Generate Annex 1 company_review.csv from 8 CSV files")
    p_rev.add_argument("--data-dir", required=True, type=Path, help="Folder containing the 8 BillPay CSV files")
    p_rev.add_argument("--out", default=Path("company_review.csv"), type=Path, help="Output CSV path")

    p_b3 = sub.add_parser("bulk-v3", help="Run Smart Bulk V3 pre-flight validation, PROV_A retry & ERP export")
    p_b3.add_argument("--data-dir", required=True, type=Path, help="Folder containing the 8 BillPay CSV files")
    p_b3.add_argument("--company", required=True, help="Target company_id (single-tenant isolation)")
    p_b3.add_argument("--batch", type=Path, help="Optional Smart Bulk V3 CSV batch (auto-synthesizes demo batch if omitted)")
    p_b3.add_argument("--export", type=Path, help="Optional output path for Desktop ERP reconciliation CSV")

    p_srv = sub.add_parser("serve", help="Launch offline Clara-native Smart Bulk V3 + Internal Ops Web UI")
    p_srv.add_argument("--data-dir", required=True, type=Path, help="Folder containing the 8 BillPay CSV files")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", default=8765, type=int)

    args = parser.parse_args()

    if args.cmd == "review":
        rows = write_company_review(args.data_dir, args.out)
        counts = Counter(r["retention_state"] for r in rows)
        print(f"Wrote {len(rows)} companies to {args.out}")
        for st in ("ACTIVE", "LAPSED", "NOT_DUE", "INSUFFICIENT_DATA", "IMMATURE"):
            print(f"  {st:20s}: {counts[st]}")

    elif args.cmd == "bulk-v3":
        ctx = load_company_context(args.data_dir, args.company)
        if args.batch:
            with args.batch.open("r", encoding="utf-8-sig", newline="") as f:
                batch_rows = list(csv.DictReader(f))
        else:
            batch_rows = build_demo_batch_for_company(ctx)
        res = validate_bulk_batch(ctx, batch_rows)
        retry = run_prova_t1_retry(ctx)
        print(json.dumps({"preflight": res["summary"], "prova_t1_retry": retry}, indent=2))
        if args.export:
            args.export.parent.mkdir(parents=True, exist_ok=True)
            args.export.write_text(export_desktop_erp_csv(res), encoding="utf-8")
            print(f"Exported Desktop ERP CSV to {args.export}")

    elif args.cmd == "serve":
        serve_app(args.data_dir, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
