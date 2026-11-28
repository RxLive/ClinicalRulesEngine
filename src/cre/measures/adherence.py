"""ADH-MAD-001, ADH-MAH-001, ADH-MAC-001 (Star D08, D09, D10)."""
from __future__ import annotations

from ..coverage import adherence
from . import Context, fill_tuples, meds_dispensed

MEASURES = [
    # rule_id, column prefix, role, patient-exclusion role, label
    ("ADH-MAD-001", "d08", "MAD", "MAD_EXCL_PT", "MAD"),
    ("ADH-MAH-001", "d09", "MAH", None, "MAH"),
    ("ADH-MAC-001", "d10", "MAC", None, "MAC"),
]


def _sacval_excluded(ctx: Context, pid: str, mah_rows, excl_rows) -> bool:
    if ctx.cfg.p("ADH-MAH-001", "sacval_rule") != "cms_timeline" or excl_rows.empty:
        return False
    last_sacval = excl_rows["fill_date"].max()
    last_rasa = mah_rows["fill_date"].max() if not mah_rows.empty else None
    # switched back: an ACE-I/ARB fill after the latest sacubitril/valsartan fill keeps the patient
    return not (last_rasa is not None and last_rasa > last_sacval)


def evaluate(ctx: Context, prior_year: bool = False) -> dict[str, dict]:
    out: dict[str, dict] = {}
    run_date = ctx.year_end if prior_year else ctx.run_date
    for rule_id, k, role, excl_role, label in MEASURES:
        p = ctx.cfg.params[rule_id]
        roles = [role] + ([excl_role] if excl_role else []) + (["MAH_EXCL"] if k == "d09" else [])
        fr = ctx.fills("ADH", roles, prior_year)
        for pid, g in fr.groupby("patient_id"):
            if pid not in ctx.patients.index:
                continue
            rows = g[g["role"] == role]
            if rows.empty:
                continue
            age = ctx.age(pid, rule_id)
            if age is None or age < p["min_age"]:
                continue
            if excl_role and (g["role"] == excl_role).any():
                continue
            if k == "d09" and _sacval_excluded(ctx, pid, rows, g[g["role"] == "MAH_EXCL"]):
                continue
            if ctx.excluded_by_dx(pid, "ADH"):
                continue
            s = adherence(fill_tuples(rows), run_date, ctx.year_end)
            failed = s.fill_count >= p["fail_min_fills"] and s.adr_raw < 0
            rec = out.setdefault(pid, {})
            if prior_year:
                rec[f"pyFail{label}"] = int(s.fill_count >= p["fail_min_fills"] and s.pdc < p["pass_pdc"])
                rec[f"py{k}Pdc"] = round(s.pdc, 4)
                continue
            adr_for_reason = s.adr if p["reason_adr"] == "clamped" else s.adr_raw
            reason = s.pdc < p["outreach_pdc"] and adr_for_reason >= 0 and s.fill_count >= p["reason_min_fills"]
            fast = p["fast_channel_adr_lt"] is not None and reason and s.adr < p["fast_channel_adr_lt"]
            rec.update({
                f"{k}MedsDispensed": meds_dispensed(rows), f"{k}FillCount": s.fill_count,
                f"{k}FirstFill": s.first_fill, f"{k}LastDayCovered": s.last_day_covered,
                f"{k}daysInMeasure": s.days_in_window, f"{k}daysUncoveredInWindow": s.days_uncovered,
                f"{k}Pdc": round(s.pdc, 4), f"{k}Adr": s.adr, f"{k}AdrRaw": s.adr_signed,
                f"{k}FailDate": s.fail_date, f"Next {k.upper()} Fill Due": s.next_fill_due,
                f"Next Fill {k.upper()} Overdue": int(s.next_fill_overdue),
                f"ytdFail{k.upper()}": int(failed), f"consReason{k.upper()}": int(reason),
                f"{k}FastChannel": int(fast),
            })
            if reason:
                ctx.add_insight(pid, rule_id, "adherence_gap", label, pdc=round(s.pdc, 4), adr=s.adr,
                                fill_count=s.fill_count, next_fill_due=str(s.next_fill_due),
                                overdue=bool(s.next_fill_overdue), fail_date=str(s.fail_date),
                                medications=meds_dispensed(rows), fast_channel=bool(fast))
            elif failed:
                ctx.add_insight(pid, rule_id, "measure_failed", label, pdc=round(s.pdc, 4), adr=s.adr)
    return out
