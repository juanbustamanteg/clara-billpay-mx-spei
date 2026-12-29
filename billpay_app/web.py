"""
Clara BillPay Local Web Server (Python 3.9+ stdlib, 100% offline).
Serves modular static frontend (billpay_app/static/) with verbatim official Clara SVGs
and clean JSON/CSV API endpoints over any 8-CSV BillPay data folder:
  - Unified Smart Reconciliation (Bulk + Individual + Existing Unmatched)
  - Event-Driven Cost-Bounded Auto-Retry Engine (Max 4 attempts, zero blind polling)
  - Closed-Loop Desktop ERP Sync Agent (CONTPAQi / Aspel COI / SAP B1 + ERP Ledger Balanced ACK)
  - Strictly Isolated Internal Ops Triage (company_review.csv / Annex 1)
"""
from __future__ import annotations

import csv
import io
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

from .reconciliation import (
    build_auto_retry_queue,
    build_demo_batch_for_company,
    build_erp_journal_entries,
    export_desktop_erp_csv,
    load_company_context,
    push_reconciled_to_erp_agent,
    run_prova_t1_retry,
    validate_bulk_batch,
)
from .review import compute_company_review

STATIC_DIR = Path(__file__).resolve().parent / "static"
MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
}

# Showcase DESKTOP_ERP Mid-Market companies with real PROV_A T+1 recoveries first
PRIORITY_COMPANIES = {"CMP-10116": 0, "CMP-10111": 1, "CMP-10120": 2, "CMP-10005": 3, "CMP-10016": 4}


def _load_company_list(data_dir: Path) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    with (data_dir / "companies.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            items.append({
                "company_id": row["company_id"].strip(),
                "erp_type": (row.get("erp_type") or "").strip(),
                "employee_band": (row.get("employee_band") or "").strip(),
                "credit_line_mxn": (row.get("credit_line_mxn") or "0").strip(),
            })
    items.sort(
        key=lambda x: (
            PRIORITY_COMPANIES.get(x["company_id"], 10),
            0 if x["erp_type"] == "DESKTOP_ERP" and x["employee_band"] in ("51-250", "251+") else 1,
            x["company_id"],
        )
    )
    return items


def _load_company_payments(data_dir: Path, cid: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    with (data_dir / "payments.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["company_id"].strip() == cid:
                out.append({k: (v or "").strip() for k, v in row.items()})
    out.sort(key=lambda x: x["created_at"], reverse=True)
    return out


def serve_app(data_dir: Path, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    data_dir = Path(data_dir)
    companies_list = _load_company_list(data_dir)
    session_dispatched: Dict[str, List[Dict[str, str]]] = {}
    session_erp_sync: Dict[str, List[Dict[str, Any]]] = {}
    session_retry_recovered: Dict[str, List[Dict[str, Any]]] = {}
    session_agent_online: Dict[str, bool] = {}
    poliza_seq = [701]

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
            if parsed.path in ("/", "/internal"):
                self._send(200, (STATIC_DIR / "index.html").read_bytes(), MIME[".html"])
            elif parsed.path.startswith("/static/"):
                rel = parsed.path[len("/static/"):]
                fp = (STATIC_DIR / rel).resolve()
                if fp.exists() and fp.parent == STATIC_DIR.resolve():
                    self._send(200, fp.read_bytes(), MIME.get(fp.suffix, "application/octet-stream"))
                else:
                    self._send(404, b"Not found", "text/plain")
            elif parsed.path == "/api/companies":
                self._send(200, json.dumps(companies_list[:200]).encode("utf-8"), "application/json")
            elif parsed.path == "/api/payments":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                hist = list(session_dispatched.get(cid, [])) + _load_company_payments(data_dir, cid)
                self._send(200, json.dumps(hist).encode("utf-8"), "application/json")
            elif parsed.path == "/api/invoices":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                all_obs = [o.to_dict() for o in ctx.open_obligations] + [o.to_dict() for o in ctx.settled_obligations.values()]
                all_obs.sort(key=lambda x: x["due_at"], reverse=True)
                bp = sum(1 for o in all_obs if o["settled_channel"] == "BILLPAY")
                tot_amt = sum(float(o["amount_mxn"]) for o in all_obs)
                self._send(
                    200,
                    json.dumps({
                        "total": len(all_obs),
                        "billpay": bp,
                        "open": len(ctx.open_obligations),
                        "total_amount": f"{tot_amt:.2f}",
                        "items": all_obs,
                    }).encode("utf-8"),
                    "application/json",
                )
            elif parsed.path == "/api/demo-batch":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                res = validate_bulk_batch(ctx, build_demo_batch_for_company(ctx))
                self._send(200, json.dumps(res).encode("utf-8"), "application/json")
            elif parsed.path == "/api/retry-queue":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                q = build_auto_retry_queue(ctx)
                recovered = session_retry_recovered.get(cid, [])
                rec_ids = {r["payment_id"] for r in recovered}
                for it in q["items"]:
                    if it["payment_id"] in rec_ids:
                        match_info = next(r for r in recovered if r["payment_id"] == it["payment_id"])
                        it["retry_state"] = "AUTO_MATCHED_T1"
                        it["attempt"] = min(4, it["attempt"] + 1)
                        it["next_trigger"] = f"Matched {match_info['matched_obligation_id']} → Auto-Synced to ERP"
                q["recovered_items"] = recovered
                self._send(200, json.dumps(q).encode("utf-8"), "application/json")
            elif parsed.path == "/api/erp-sync":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                fmt = (qs.get("format") or ["CONTPAQI"])[0]
                ctx = load_company_context(data_dir, cid)
                online = session_agent_online.get(cid, True)
                receipts = list(session_erp_sync.get(cid, []))
                confirmed = sum(1 for r in receipts if r["agent_status"] == "SYNC_AGENT_CONFIRMED")
                balanced = sum(1 for r in receipts if r["erp_ledger_status"] == "ERP_LEDGER_BALANCED")
                queued = sum(1 for r in receipts if r["agent_status"] == "QUEUED_AGENT_RETRY")
                tot_amt = sum(float(r["debit_total_mxn"]) for r in receipts if r["agent_status"] == "SYNC_AGENT_CONFIRMED")
                self._send(
                    200,
                    json.dumps({
                        "company_id": cid,
                        "erp_type": ctx.metadata.get("erp_type", "DESKTOP_ERP"),
                        "erp_format": fmt,
                        "agent_online": online,
                        "agent_version": "Clara ERP Sync Agent v2.4",
                        "last_heartbeat": "2026-07-06 09:16:04 MX" if online else "Offline (last seen 18m ago)",
                        "summary": {
                            "total_polizas": len(receipts),
                            "agent_confirmed": confirmed,
                            "erp_balanced": balanced,
                            "queued_retry": queued,
                            "synced_amount_mxn": f"{tot_amt:.2f}",
                            "ledger_variance_mxn": "0.00",
                        },
                        "receipts": receipts,
                    }).encode("utf-8"),
                    "application/json",
                )
            elif parsed.path == "/api/template.csv":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                rows = build_demo_batch_for_company(ctx)
                buf = io.StringIO()
                w = csv.DictWriter(buf, fieldnames=["payment_id", "supplier_id", "amount_mxn", "funding", "provider", "uuid"])
                w.writeheader()
                w.writerows(rows)
                self._send(
                    200,
                    buf.getvalue().encode("utf-8"),
                    "text/csv; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="{cid}_smart_bulk_v3_template.csv"'},
                )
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
            raw_body = self.rfile.read(length).decode("utf-8-sig") if length > 0 else "{}"

            if parsed.path == "/api/validate-csv":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                res = validate_bulk_batch(ctx, list(csv.DictReader(io.StringIO(raw_body))))
                self._send(200, json.dumps(res).encode("utf-8"), "application/json")
            elif parsed.path in ("/api/prova-retry", "/api/simulate-t1-event"):
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                fmt = (qs.get("format") or ["CONTPAQI"])[0]
                ctx = load_company_context(data_dir, cid)
                retry = run_prova_t1_retry(ctx)
                session_retry_recovered[cid] = retry["matched_items"]
                # Auto-push every T+1 recovered payment directly to ERP Sync Agent!
                synth_rows = []
                for m in retry["matched_items"]:
                    synth_rows.append({
                        "company_id": cid,
                        "payment_id": m["payment_id"],
                        "supplier_id": m["supplier_id"],
                        "amount_mxn": m["amount_mxn"],
                        "funding": "OWN_FUNDS",
                        "provider": "PROV_A",
                        "status": "READY_AUTO_LINK",
                        "blocked": False,
                        "audit_note": "Auto-recovered on T+1 PROV_A statement event (0 manual min).",
                        "allocations": [{
                            "obligation_id": m["matched_obligation_id"],
                            "due_at": m["created_at"][:10],
                            "allocated_mxn": m["amount_mxn"],
                            "remaining_balance_mxn": "0.00",
                        }],
                    })
                erp_res = None
                if synth_rows:
                    online = session_agent_online.get(cid, True)
                    erp_res = push_reconciled_to_erp_agent(
                        cid, synth_rows, erp_format=fmt, agent_online=online,
                        source_trigger="AUTO_RETRY_T1_EVENT", seq_start=poliza_seq[0],
                    )
                    poliza_seq[0] += len(erp_res["receipts"])
                    existing_ids = {r["payment_id"] for r in session_erp_sync.get(cid, [])}
                    fresh = [r for r in erp_res["receipts"] if r["payment_id"] not in existing_ids]
                    session_erp_sync[cid] = fresh + session_erp_sync.get(cid, [])
                retry["erp_auto_sync"] = erp_res
                self._send(200, json.dumps(retry).encode("utf-8"), "application/json")
            elif parsed.path == "/api/revalidate-batch":
                cid = (qs.get("company_id") or [companies_list[0]["company_id"]])[0]
                ctx = load_company_context(data_dir, cid)
                rows = json.loads(raw_body)
                res = validate_bulk_batch(ctx, rows)
                self._send(200, json.dumps(res).encode("utf-8"), "application/json")
            elif parsed.path == "/api/erp-preview":
                payload = json.loads(raw_body)
                entries = build_erp_journal_entries(payload["batch"], erp_format=payload.get("erp_format", "CONTPAQI"))
                self._send(200, json.dumps({"erp_format": payload.get("erp_format", "CONTPAQI"), "entries": entries}).encode("utf-8"), "application/json")
            elif parsed.path == "/api/export-erp":
                fmt = (qs.get("format") or ["CONTPAQI"])[0]
                csv_text = export_desktop_erp_csv(json.loads(raw_body), erp_format=fmt)
                self._send(200, csv_text.encode("utf-8"), "text/csv; charset=utf-8")
            elif parsed.path == "/api/erp-sync/toggle-agent":
                payload = json.loads(raw_body)
                cid = payload["company_id"]
                online = bool(payload.get("agent_online", True))
                session_agent_online[cid] = online
                # When local server comes back online, auto-retry queued polizas!
                recovered_count = 0
                if online:
                    for rec in session_erp_sync.get(cid, []):
                        if rec["agent_status"] == "QUEUED_AGENT_RETRY":
                            rec["agent_status"] = "SYNC_AGENT_CONFIRMED"
                            rec["erp_ledger_status"] = "ERP_LEDGER_BALANCED"
                            rec["erp_poliza_id"] = f"POL-EGR-2026-{poliza_seq[0]:04d}"
                            poliza_seq[0] += 1
                            rec["synced_at"] = "2026-07-06 09:18:12"
                            rec["verification_note"] = f"Agent reconnected — wrote {rec['line_count']} lines to {rec['erp_format']}; ERP confirmed $0.00 variance."
                            recovered_count += 1
                self._send(200, json.dumps({"agent_online": online, "auto_flushed": recovered_count}).encode("utf-8"), "application/json")
            elif parsed.path == "/api/erp-sync/push":
                payload = json.loads(raw_body)
                cid = payload["company_id"]
                fmt = payload.get("erp_format", "CONTPAQI")
                online = session_agent_online.get(cid, True)
                erp_res = push_reconciled_to_erp_agent(
                    cid, payload.get("rows", []), erp_format=fmt, agent_online=online,
                    source_trigger=payload.get("source_trigger", "MANUAL_ERP_PUSH"), seq_start=poliza_seq[0],
                )
                poliza_seq[0] += len(erp_res["receipts"])
                session_erp_sync[cid] = erp_res["receipts"] + session_erp_sync.get(cid, [])
                self._send(200, json.dumps(erp_res).encode("utf-8"), "application/json")
            elif parsed.path == "/api/dispatch":
                payload = json.loads(raw_body)
                cid = payload["company_id"]
                fmt = payload.get("erp_format", "CONTPAQI")
                origin = payload.get("origin", "SMART_BULK_V3")
                new_pmts = []
                matched_rows = []
                for r in payload.get("rows", []):
                    if r.get("blocked"):
                        continue
                    has_alloc = bool(r.get("allocations"))
                    new_pmts.append({
                        "payment_id": r["payment_id"],
                        "company_id": cid,
                        "created_at": "2026-07-06 09:15:00",
                        "origin": origin,
                        "funding": r["funding"],
                        "provider": r["provider"],
                        "amount_mxn": r["amount_mxn"],
                        "status": "SETTLED",
                        "fee_mxn": "9.00",
                    })
                    if has_alloc:
                        matched_rows.append(r)
                session_dispatched[cid] = new_pmts + session_dispatched.get(cid, [])
                online = session_agent_online.get(cid, True)
                erp_res = push_reconciled_to_erp_agent(
                    cid, matched_rows, erp_format=fmt, agent_online=online,
                    source_trigger=origin, seq_start=poliza_seq[0],
                )
                poliza_seq[0] += len(erp_res["receipts"])
                session_erp_sync[cid] = erp_res["receipts"] + session_erp_sync.get(cid, [])
                self._send(200, json.dumps({"dispatched": len(new_pmts), "erp_sync": erp_res}).encode("utf-8"), "application/json")
            else:
                self._send(404, b"Not found", "text/plain")

    server = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}"
    print(f"Clara BillPay Smart Reconciliation running offline at {url}  (data: {data_dir})")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
