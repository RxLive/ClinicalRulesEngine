"""COB-001 (opioid + benzodiazepine) and ACH-001 (Poly-ACH) overlap measures with tiers."""
from __future__ import annotations

import numpy as np

from ..coverage import mask, shifted_intervals
from . import Context, fill_tuples, meds_dispensed


def _window(ctx: Context, p: dict, prior_year: bool):
    end = ctx.year_end if (prior_year or p["overlap_through"] == "year_end") else min(ctx.run_date, ctx.year_end)
    return ctx.year_start, end


def _tier(p: dict, overlap: int, failed: bool, entry: bool, n_kinds: int) -> tuple[str, int]:
    """Active / Monitored tier and its points (Nov 13 decisions 2-3)."""
    t = p["tiers"]
    if failed:
        return "failed", 0
    if overlap >= p["reason_overlap_min"]:
        tier = "active" if entry else "overlap_no_entry"
        pts = t["points"][tier]
        b = t["late_overlap_bonus"]
        if b and b["min_days"] <= overlap <= b["max_days"]:
            pts += b["points"]
        return tier, pts
    if n_kinds >= 2:
        return "monitored_two_drugs", t["points"]["monitored_two_drugs"]
    if n_kinds == 1:
        return "monitored_one_drug", t["points"]["monitored_one_drug"]
    return "none", 0


def _reason(p: dict, overlap: int, tier: str) -> bool:
    if p["tiers"]["enabled"]:
        return tier in p["tiers"]["reason_tiers"]
    return p["reason_overlap_min"] <= overlap < p["fail_overlap_days"]       # Domo flow 177


def evaluate_cob(ctx: Context, prior_year: bool = False) -> dict[str, dict]:
    p = ctx.cfg.params["COB-001"]
    lo, hi = _window(ctx, p, prior_year)
    fr = ctx.fills("COB", ["COB_OPIOID", "COB_BZD"], prior_year)
    out: dict[str, dict] = {}
    for pid, g in fr.groupby("patient_id"):
        if pid not in ctx.patients.index:
            continue
        age = ctx.age(pid, "COB-001")
        if age is None or age < p["min_age"] or ctx.excluded_by_dx(pid, "COB"):
            continue
        op, bz = g[g["role"] == "COB_OPIOID"], g[g["role"] == "COB_BZD"]
        m_op = mask(shifted_intervals(fill_tuples(op)), lo, hi) if not op.empty else np.zeros(1, bool)
        m_bz = mask(shifted_intervals(fill_tuples(bz)), lo, hi) if not bz.empty else np.zeros(1, bool)
        overlap = int((m_op & m_bz).sum()) if not op.empty and not bz.empty else 0
        op_u, bz_u = op.drop_duplicates("fill_id"), bz.drop_duplicates("fill_id")
        denom = len(op_u) >= p["denom_min_opioid_fills"] and op_u["days_supply"].sum() >= p["denom_min_opioid_days"]
        num = len(bz_u) >= p["num_min_bzd_fills"] and bz_u["days_supply"].sum() >= p["num_min_bzd_days"]
        failed = overlap >= p["fail_overlap_days"] and num
        if prior_year:
            out[pid] = {"pyFailCOB": int(failed)}
            continue
        n_kinds = int(not op.empty) + int(not bz.empty)
        tier, pts = _tier(p, overlap, failed, denom, n_kinds) if p["tiers"]["enabled"] else ("", 0)
        reason = _reason(p, overlap, tier)
        out[pid] = {"cobMedsDispensed": meds_dispensed(g), "cobOpioidFillCount": len(op_u),
                    "cobBzdFillCount": len(bz_u), "cobOpioidDaysSupply": int(op_u["days_supply"].sum()),
                    "cobBzdDaysSupply": int(bz_u["days_supply"].sum()), "cobDaysOfOverlap": overlap,
                    "cobDenom": int(denom), "cobNum": int(num), "ytdFailCOB": int(failed),
                    "consReasonCOB": int(reason), "cobTier": tier, "cobTierPoints": pts}
        if reason or tier.startswith("monitored"):
            ctx.add_insight(pid, "COB-001", "cob_risk", "COB", tier=tier or "at_risk", overlap_days=overlap,
                            entry_rule_met=bool(denom), opioid_fills=len(op_u), benzodiazepine_fills=len(bz_u),
                            medications=meds_dispensed(g))
        elif failed:
            ctx.add_insight(pid, "COB-001", "measure_failed", "COB", overlap_days=overlap)
    return out


def evaluate_ach(ctx: Context, prior_year: bool = False) -> dict[str, dict]:
    p = ctx.cfg.params["ACH-001"]
    lo, hi = _window(ctx, p, prior_year)
    fr = ctx.fills("ACH", ["ACH"], prior_year)
    dox = p["doxepin_max_excluded_daily_mg"]
    if dox is not None:
        low_dox = fr["ingredient_name"].str.upper().str.contains("DOXEPIN", na=False) & (fr["daily_mg"] <= dox)
        fr = fr[~low_dox]
    out: dict[str, dict] = {}
    for pid, g in fr.groupby("patient_id"):
        if pid not in ctx.patients.index:
            continue
        age = ctx.age(pid, "ACH-001")
        if age is None or age < p["min_age"] or ctx.excluded_by_dx(pid, "ACH"):
            continue
        masks, counts = [], {}
        for ing, gi in g.groupby("ingredient"):
            masks.append(mask(shifted_intervals(fill_tuples(gi)), lo, hi))
            counts[ing] = gi["fill_id"].nunique()
        overlap = int((np.sum(masks, axis=0) >= 2).sum()) if len(masks) >= 2 else 0
        denom = any(c >= 2 for c in counts.values())
        num = sum(c >= 2 for c in counts.values()) >= 2
        failed = overlap >= p["fail_overlap_days"] and num
        if prior_year:
            out[pid] = {"pyFailACH": int(failed)}
            continue
        tier, pts = _tier(p, overlap, failed, denom, len(counts)) if p["tiers"]["enabled"] else ("", 0)
        reason = _reason(p, overlap, tier)
        out[pid] = {"achMedsDispensed": meds_dispensed(g), "achFillCount": g["fill_id"].nunique(),
                    "achDistinctIngredients": len(counts), "achDaysOfOverlap": overlap,
                    "achDenom": int(denom), "achNum": int(num), "ytdFailACH": int(failed),
                    "consReasonACH": int(reason), "achTier": tier, "achTierPoints": pts}
        if reason or tier.startswith("monitored"):
            ctx.add_insight(pid, "ACH-001", "polyach_overlap", "Poly-ACH", tier=tier or "at_risk",
                            overlap_days=overlap, distinct_ingredients=len(counts), entry_rule_met=bool(denom),
                            medications=meds_dispensed(g))
        elif failed:
            ctx.add_insight(pid, "ACH-001", "measure_failed", "Poly-ACH", overlap_days=overlap)
    return out
