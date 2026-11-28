"""Fill preparation (rule DATA-FILLS-001)."""
from __future__ import annotations

import pandas as pd

FILL_COLUMNS_REQUIRED = ["patient_id", "fill_date", "days_supply", "quantity"]


def normalize_fills(fills: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in FILL_COLUMNS_REQUIRED if c not in fills]
    if missing:
        raise ValueError(f"fills missing required columns {missing}")
    f = fills.copy()
    f["patient_id"] = f["patient_id"].astype(str)
    f["fill_date"] = pd.to_datetime(f["fill_date"]).dt.date
    f["days_supply"] = pd.to_numeric(f["days_supply"], errors="coerce").fillna(0).astype(int)
    f["quantity"] = pd.to_numeric(f["quantity"], errors="coerce").fillna(0.0)
    for col in ["ndc", "gpi14", "pharmacy_id", "source_type", "drug_name", "written_date"]:
        if col not in f:
            f[col] = ""
        f[col] = f[col].fillna("").astype(str).str.strip()
    f["ndc"] = f["ndc"].str.replace("-", "", regex=False).str.zfill(11).where(f["ndc"] != "", "")
    f["source_type"] = f["source_type"].str.upper()
    f = f[f["days_supply"] > 0]
    f = f.reset_index(drop=True)
    f["fill_id"] = f.index
    return f


def exact_dedupe(f: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    keys = [k for k in keys if k in f]
    order = [c for c in ["fill_number", "updated_at"] if c in f]
    if order:
        f = f.sort_values(order, ascending=False, kind="stable")
    return f.drop_duplicates(subset=keys, keep="first").sort_values("fill_id")


def dedupe_py_p2(f: pd.DataFrame, mode: str, min_days_supply: int, drug_key_col: str) -> pd.DataFrame:
    """Drop fills reported twice under source types PY and P2.

    keep_p2_3d: a PY row within 3 days of a matching P2 row is dropped.
    keep_py_2d: a P2 row within 2 days of a matching PY row is dropped.
    Matching: same patient, drug key, quantity, days supply, pharmacy. Fills under
    `min_days_supply` are never collapsed.
    """
    window, keep, drop = {"keep_p2_3d": (3, "P2", "PY"), "keep_py_2d": (2, "PY", "P2")}[mode]
    keys = ["patient_id", drug_key_col, "quantity", "days_supply", "pharmacy_id"]
    elig = f[(f["days_supply"] >= min_days_supply) & f["source_type"].isin(["PY", "P2"])]
    a = elig[elig["source_type"] == drop][keys + ["fill_id", "fill_date"]]
    b = elig[elig["source_type"] == keep][keys + ["fill_date"]]
    if a.empty or b.empty:
        return f
    m = a.merge(b, on=keys, suffixes=("", "_keep"))
    gap = (pd.to_datetime(m["fill_date"]) - pd.to_datetime(m["fill_date_keep"])).dt.days.abs()
    dropped = set(m.loc[gap <= window, "fill_id"])
    return f[~f["fill_id"].isin(dropped)]


def attach_roles(f: pd.DataFrame, drug_ref: pd.DataFrame, drug_key_col: str) -> pd.DataFrame:
    """One row per (fill, ingredient, role)."""
    ref = drug_ref[["drug_key", "ingredient", "ingredient_name", "role", "strength_mg", "product_key", "description"]]
    out = f.merge(ref, left_on=drug_key_col, right_on="drug_key", how="inner")
    out["drug_label"] = out["drug_name"].where(out["drug_name"] != "", out["description"])
    with pd.option_context("mode.chained_assignment", None):
        out["daily_mg"] = out["strength_mg"] * out["quantity"] / out["days_supply"]
    return out


def apply_min_days_supply(fr: pd.DataFrame, by_role: dict[str, int]) -> pd.DataFrame:
    if not by_role:
        return fr
    mask = pd.Series(False, index=fr.index)
    for role, minimum in by_role.items():
        mask |= (fr["role"] == role) & (fr["days_supply"] < int(minimum))
    return fr[~mask]


def year_slice(fr: pd.DataFrame, year: int) -> pd.DataFrame:
    d = pd.to_datetime(fr["fill_date"])
    return fr[d.dt.year == year]
