"""SCORE-RANK-001: reasons for consult and rank score."""
from __future__ import annotations

import math

from .config import EffectiveConfig

REASON_ORDER = [("consReasonD08", "d08"), ("consReasonD09", "d09"), ("consReasonD10", "d10"),
                ("consReasonSPC", "SPC"), ("consReasonSUPD", "SUPD"), ("consReasonCOB", "COB"),
                ("consReasonACH", "ACH")]


def _on(row: dict, col: str) -> bool:
    v = row.get(col)
    return v is not None and not (isinstance(v, float) and math.isnan(v)) and int(v) == 1


def score(row: dict, cfg: EffectiveConfig) -> dict:
    p = cfg.params["SCORE-RANK-001"]
    labels = p["reason_labels"]
    reasons = [labels[key] for col, key in REASON_ORDER if _on(row, col)]
    if p["adherence_points_basis"] == "domo_formula":
        def below(k, fail_col):
            v = row.get(f"{k}Pdc")
            return v is not None and not (isinstance(v, float) and math.isnan(v)) and v < 0.9 and not _on(row, fail_col)
        spc_adh = cfg.p("SPC-001", "adherence_reason") and below("spc", "ytdFailSpcAdh") and not _on(row, "spcStatinNeeded")
        adh_hit = below("d08", "ytdFailD08") or below("d09", "ytdFailD09") or below("d10", "ytdFailD10") or spc_adh
    else:
        adh_hit = any(_on(row, c) for c in ("consReasonD08", "consReasonD09", "consReasonD10", "spcAdhReason"))
    adh = p["adherence_points"] if adh_hit else 0
    statin = p["statin_points"] if (_on(row, "supdChaseFlag") or (_on(row, "spcStatinNeeded") and _on(row, "consReasonSPC"))) else 0
    tiers_on = cfg.p("COB-001", "tiers")["enabled"] or cfg.p("ACH-001", "tiers")["enabled"]
    if tiers_on:
        overlap = max(int(row.get("cobTierPoints") or 0), int(row.get("achTierPoints") or 0))
    else:
        overlap = p["overlap_points"] if (_on(row, "consReasonCOB") or _on(row, "consReasonACH")) else 0
    extra = p["extra_reason_points"] * max(len(reasons) - 1, 0)
    adrs = [row.get(f"{k}Adr") for col, k in REASON_ORDER[:3] if _on(row, col)]
    adrs = [a for a in adrs if a is not None and not (isinstance(a, float) and math.isnan(a))]
    return {
        "consReasons": ", ".join(reasons), "reasonCount": len(reasons),
        "AdhCYRankScore": adh, "StatinCYRankScore": statin, "OverlapCYRankScore": overlap,
        "ExtraReasonRankScore": extra, "rankScore": adh + statin + overlap + extra,
        "minAdherenceAdr": min(adrs) if adrs else None,
    }
