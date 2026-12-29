"""
Deterministic Annex 1 (Page 8) company_review.csv engine.
Zero external dependencies (Python 3.9+ stdlib only) and zero LLM dependency.
Reads any folder containing the 8 standard BillPay CSV files and writes
company_review.csv with the exact 5 required columns.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

# Official Annex 1 Cutoffs ("Now" = 2026-07-06 09:00:00 Mexico City)
IMMATURE_CUTOFF = datetime(2026, 1, 8, 0, 0, 0)
ACTIVE_START = datetime(2026, 5, 1, 0, 0, 0)
ACTIVE_END = datetime(2026, 7, 5, 23, 59, 59)

Q2_START_DATE = date(2026, 4, 1)
Q2_END_DATE = date(2026, 6, 30)
Q2_START_DT = datetime(2026, 4, 1, 0, 0, 0)
Q2_END_DT = datetime(2026, 6, 30, 23, 59, 59)
Q2_MONTHS = {"2026-04", "2026-05", "2026-06"}
Q2_DAY_COUNT = (Q2_END_DATE - Q2_START_DATE).days + 1  # 91 days inclusive

REVIEW_COLUMNS = [
    "company_id",
    "retention_state",
    "billpay_share_3m",
    "not_auto_matched_share_3m",
    "contribution_3m_mxn",
]


def _parse_dt(val: str) -> Optional[datetime]:
    s = (val or "").strip()
    if not s:
        return None
    if len(s) == 10:
        return datetime.strptime(s, "%Y-%m-%d")
    return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")


def _parse_date(val: str) -> Optional[date]:
    s = (val or "").strip()
    if not s:
        return None
    return date.fromisoformat(s[:10])


def _fmt_share(numerator: Decimal, denominator: Decimal) -> str:
    if denominator <= 0:
        return ""
    val = (numerator / denominator).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    return f"{val:.3f}"


def _fmt_amount(val: Decimal) -> str:
    return f"{val.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


def compute_company_review(data_dir: Path) -> List[Dict[str, str]]:
    """Compute the exact 5 Annex 1 columns for every company in companies.csv."""
    data_dir = Path(data_dir)

    # 1. Load companies
    companies: List[Tuple[str, datetime]] = []
    with (data_dir / "companies.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            cid = row["company_id"].strip()
            act = _parse_dt(row["activated_at"])
            assert act is not None, f"Missing activated_at for {cid}"
            companies.append((cid, act))

    # 2. Load AUTO-allocated payment_ids (deduplicated by payment_id)
    auto_payment_ids: Set[str] = set()
    with (data_dir / "payment_allocations.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("method") or "").strip().upper() == "AUTO":
                auto_payment_ids.add(row["payment_id"].strip())

    # 3. Scan payments: ACTIVE flag + Q2 settled payments for not_auto_matched_share_3m
    active_companies: Set[str] = set()
    q2_settled_total: Dict[str, int] = defaultdict(int)
    q2_not_auto: Dict[str, int] = defaultdict(int)
    with (data_dir / "payments.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("status") or "").strip().upper() != "SETTLED":
                continue
            cid = row["company_id"].strip()
            pid = row["payment_id"].strip()
            created = _parse_dt(row["created_at"])
            if created is None:
                continue
            if ACTIVE_START <= created <= ACTIVE_END:
                active_companies.add(cid)
            if Q2_START_DT <= created <= Q2_END_DT:
                q2_settled_total[cid] += 1
                if pid not in auto_payment_ids:
                    q2_not_auto[cid] += 1

    # 4. Scan data_coverage: exact day-by-day union of COMPLETE days across Q2 (91 days)
    covered_q2_days: Dict[str, Set[int]] = defaultdict(set)
    with (data_dir / "data_coverage.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("status") or "").strip().upper() != "COMPLETE":
                continue
            cid = row["company_id"].strip()
            p_start = _parse_date(row["period_start"])
            p_end = _parse_date(row["period_end"])
            if p_start is None or p_end is None:
                continue
            s = max(p_start, Q2_START_DATE)
            e = min(p_end, Q2_END_DATE)
            if s <= e:
                s_idx = (s - Q2_START_DATE).days
                e_idx = (e - Q2_START_DATE).days
                covered_q2_days[cid].update(range(s_idx, e_idx + 1))

    # 5. Scan obligations: Q2 due months (for NOT_DUE) + Q2 billpay_share_3m
    q2_due_months: Dict[str, Set[str]] = defaultdict(set)
    q2_billpay_amt: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    q2_known_amt: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    with (data_dir / "obligations.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            due_d = _parse_date(row["due_at"])
            if due_d is None or not (Q2_START_DATE <= due_d <= Q2_END_DATE):
                continue
            cid = row["company_id"].strip()
            q2_due_months[cid].add(f"{due_d.year:04d}-{due_d.month:02d}")
            ch = (row.get("settled_channel") or "").strip().upper()
            if ch in ("BILLPAY", "OUTSIDE"):
                amt = Decimal((row.get("amount_mxn") or "0").strip())
                q2_known_amt[cid] += amt
                if ch == "BILLPAY":
                    q2_billpay_amt[cid] += amt

    # 6. Scan monthly_economics: Q2 contribution_3m_mxn
    q2_contrib: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    with (data_dir / "monthly_economics.csv").open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            mo = (row.get("month") or "").strip()
            if mo in Q2_MONTHS:
                cid = row["company_id"].strip()
                q2_contrib[cid] += Decimal((row.get("contribution_mxn") or "0").strip())

    # 7. Assemble exact 5 columns in strict Annex 1 priority order
    results: List[Dict[str, str]] = []
    for cid, activated_at in companies:
        if activated_at >= IMMATURE_CUTOFF:
            state = "IMMATURE"
        elif cid in active_companies:
            state = "ACTIVE"
        elif len(covered_q2_days[cid]) < Q2_DAY_COUNT:
            state = "INSUFFICIENT_DATA"
        elif len(q2_due_months[cid]) < 2:
            state = "NOT_DUE"
        else:
            state = "LAPSED"

        bp_share = _fmt_share(q2_billpay_amt[cid], q2_known_amt[cid])
        nam_share = _fmt_share(Decimal(q2_not_auto[cid]), Decimal(q2_settled_total[cid]))
        contrib = _fmt_amount(q2_contrib[cid])

        results.append({
            "company_id": cid,
            "retention_state": state,
            "billpay_share_3m": bp_share,
            "not_auto_matched_share_3m": nam_share,
            "contribution_3m_mxn": contrib,
        })

    return results


def write_company_review(data_dir: Path, out_path: Path) -> List[Dict[str, str]]:
    """Compute and write company_review.csv with exact Annex 1 formatting."""
    rows = compute_company_review(data_dir)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=REVIEW_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return rows
