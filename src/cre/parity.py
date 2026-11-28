"""Compare engine output with Domo (parity) and one profile with another (impact sizing).

Both reports contain counts and patient IDs only; run them inside the secured environment.
"""
from __future__ import annotations

import pandas as pd

NUMERIC_TOL = {"Pdc": 0.005, "Adr": 1.0}
PARITY_COLUMNS = [
    "d08FillCount", "d08Pdc", "d08Adr", "d09FillCount", "d09Pdc", "d09Adr", "d10FillCount", "d10Pdc", "d10Adr",
    "supdDmFillCount", "supdStatinFillCount", "supdChaseFlag",
    "spcFillCount", "spcPdc",
    "cobOpioidFillCount", "cobBzdFillCount", "cobDaysOfOverlap", "cobDenom", "cobNum",
    "achFillCount", "achDaysOfOverlap", "achDenom", "achNum",
    "rankScore",
]
REASON_COLUMNS = ["consReasonD08", "consReasonD09", "consReasonD10", "consReasonSPC", "consReasonSUPD",
                  "consReasonCOB", "consReasonACH"]


def _norm(series: pd.Series, col: str) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce")
    if col.endswith("Pdc"):
        s = s.where(s <= 1.0, s / 100.0)
    return s


def _reason_set(v) -> frozenset:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return frozenset()
    return frozenset(p.strip().lower() for p in str(v).split(",") if p.strip())


def parity_report(engine_df: pd.DataFrame, domo_df: pd.DataFrame, sample: int = 20) -> tuple[pd.DataFrame, dict]:
    e = engine_df.copy()
    d = domo_df.copy()
    e["patient_id"], d["patient_id"] = e["patient_id"].astype(str), d["patient_id"].astype(str)
    dups = int(d["patient_id"].duplicated().sum())
    d = d.drop_duplicates("patient_id")
    m = d.merge(e, on="patient_id", how="outer", suffixes=("_domo", "_engine"), indicator=True)
    rows = []
    for col in PARITY_COLUMNS:
        if f"{col}_domo" not in m or f"{col}_engine" not in m:
            continue
        a, b = _norm(m[f"{col}_domo"], col).fillna(0), _norm(m[f"{col}_engine"], col).fillna(0)
        tol = next((t for k, t in NUMERIC_TOL.items() if col.endswith(k)), 0)
        bad = (a - b).abs() > tol
        rows.append({"column": col, "domo_nonzero": int((a != 0).sum()), "engine_nonzero": int((b != 0).sum()),
                     "mismatches": int(bad.sum()), "sample_patient_ids": ";".join(m.loc[bad, "patient_id"].head(sample))})
    if "consReasons_domo" in m and "consReasons_engine" in m:
        bad = m["consReasons_domo"].map(_reason_set) != m["consReasons_engine"].map(_reason_set)
        rows.append({"column": "consReasons (as a set)", "domo_nonzero": int(m["consReasons_domo"].notna().sum()),
                     "engine_nonzero": int(m["consReasons_engine"].notna().sum()), "mismatches": int(bad.sum()),
                     "sample_patient_ids": ";".join(m.loc[bad, "patient_id"].head(sample))})
    summary = {"domo_rows": len(domo_df), "domo_duplicate_patient_rows": dups,
               "only_in_domo": int((m["_merge"] == "left_only").sum()),
               "only_in_engine": int((m["_merge"] == "right_only").sum()),
               "in_both": int((m["_merge"] == "both").sum())}
    return pd.DataFrame(rows), summary


def impact_report(base: pd.DataFrame, new: pd.DataFrame, base_call: pd.DataFrame, new_call: pd.DataFrame) -> pd.DataFrame:
    """Patients carrying each reason under each profile, and who enters or leaves."""
    rows = []
    b, n = base.set_index("patient_id"), new.set_index("patient_id")
    for col in REASON_COLUMNS:
        sb = set(b.index[b.get(col, pd.Series(dtype=float)).fillna(0).astype(int) == 1]) if col in b else set()
        sn = set(n.index[n.get(col, pd.Series(dtype=float)).fillna(0).astype(int) == 1]) if col in n else set()
        rows.append({"item": col, "base": len(sb), "new": len(sn), "added": len(sn - sb), "removed": len(sb - sn)})
    for tier_col in ("cobTier", "achTier"):
        if tier_col in n:
            for tier, cnt in n[tier_col].fillna("").value_counts().items():
                if tier:
                    rows.append({"item": f"{tier_col}={tier}", "base": None, "new": int(cnt), "added": None, "removed": None})
    cb, cn = set(base_call["patient_id"]), set(new_call["patient_id"])
    rows.append({"item": "call_list", "base": len(cb), "new": len(cn), "added": len(cn - cb), "removed": len(cb - cn)})
    return pd.DataFrame(rows)
