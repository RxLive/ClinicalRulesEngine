"""Run the rule library over one population for one measurement year."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import pandas as pd

from . import prep
from .config import EffectiveConfig
from .measures import Context, adherence, overlap, statins
from .scoring import score
from .valuesets import DxValueSets

MEASURE_COLUMNS = ["patient_id", "fill_id", "fill_date", "days_supply", "shift_key", "role", "ingredient",
                   "ingredient_name", "daily_mg", "drug_label"]
ID_COLUMNS = ["organization", "affiliate", "office", "patient_status", "patient_id", "rx_id",
              "ehr_account_number", "age", "gender"]


@dataclass
class RunResult:
    run_started: str
    run_date: date
    year: int
    patients: pd.DataFrame          # one row per evaluated patient (Domo AllMeasure shape)
    insights: list[dict]
    call_list: pd.DataFrame
    stats: dict = field(default_factory=dict)


def _age(dob: pd.Series, anchor: date) -> pd.Series:
    d = pd.to_datetime(dob, errors="coerce")
    a = anchor.year - d.dt.year - ((d.dt.month > anchor.month) | ((d.dt.month == anchor.month) & (d.dt.day > anchor.day))).astype(int)
    return a.astype("Int64")


def prepare_patients(patients: pd.DataFrame, cfg: EffectiveConfig, run_date: date, year: int) -> tuple[pd.DataFrame, dict]:
    p = cfg.params["POP-STARS-001"]
    df = patients.copy()
    df["patient_id"] = df["patient_id"].astype(str)
    for c in ["gender", "patient_status", "organization", "affiliate", "office", "rx_id", "ehr_account_number", "stop_status"]:
        if c not in df:
            df[c] = ""
        df[c] = df[c].fillna("").astype(str)
    removed = df["stop_status"].str.lower().isin([s.lower() for s in p["remove_stop_statuses"]])
    stats = {"population_in": len(df), "removed_stop_status": int(removed.sum())}
    df = df[~removed].drop_duplicates("patient_id")
    df["age_run"] = _age(df["dob"], run_date)
    df["age_dec31"] = _age(df["dob"], date(year, 12, 31))
    df["age"] = df["age_run"]
    df = df.set_index("patient_id", drop=False)
    df["age_run"] = df["age_run"].astype(object).where(df["age_run"].notna(), None)
    df["age_dec31"] = df["age_dec31"].astype(object).where(df["age_dec31"].notna(), None)
    return df, stats


def prepare_fills(fills: pd.DataFrame, drug_ref: pd.DataFrame, cfg: EffectiveConfig) -> tuple[dict, dict, dict]:
    p = cfg.params["DATA-FILLS-001"]
    key_col = "gpi14" if p["drug_reference"] == "domo_gpi" else "ndc"
    f = prep.normalize_fills(fills)
    n0 = len(f)
    f = f[pd.to_datetime(f["fill_date"]) >= pd.Timestamp(p["fills_start"])]
    f = prep.exact_dedupe(f, p["exact_dedupe_keys"])
    stats = {"fills_in": n0, "fills_after_window_and_exact_dedupe": len(f)}
    by_mode = {}
    for mode in sorted(set(p["py_p2_mode_by_measure"].values())):
        fm = prep.dedupe_py_p2(f, mode, p["py_p2_min_days_supply"], key_col)
        fr = prep.attach_roles(fm, drug_ref, key_col)
        fr["shift_key"] = fr["drug_key"] if key_col == "gpi14" else fr["product_key"]
        fr = prep.apply_min_days_supply(fr, p["min_days_supply_by_role"])
        by_mode[mode] = fr[MEASURE_COLUMNS].reset_index(drop=True)
        stats[f"fills_after_py_p2_{mode}"] = len(fm)
    return by_mode, stats, {"drug_key": key_col}


def data_confidence(pids, fills_my: pd.DataFrame, data_status: pd.DataFrame | None, run_date: date, cfg) -> dict[str, str]:
    if data_status is None:
        return {pid: "UNKNOWN" for pid in pids}
    stale = cfg.p("DATA-CONF-001", "stale_after_days")
    ds = data_status.copy()
    ds["patient_id"] = ds["patient_id"].astype(str)
    ds = ds.set_index("patient_id")
    has_fills = set(fills_my["patient_id"])
    out = {}
    for pid in pids:
        status = str(ds.at[pid, "last_status"]).lower() if pid in ds.index else ""
        last_ok = pd.to_datetime(ds.at[pid, "last_success_date"], errors="coerce") if pid in ds.index else pd.NaT
        if pid not in has_fills and status != "success":
            out[pid] = "NO_DATA"
        elif status == "failed" or pd.isna(last_ok) or (pd.Timestamp(run_date) - last_ok).days > stale:
            out[pid] = "LOW_CONFIDENCE"
        else:
            out[pid] = "HIGH_CONFIDENCE"
    return out


def run(cfg: EffectiveConfig, dx_sets: DxValueSets, drug_ref: pd.DataFrame, patients: pd.DataFrame,
        fills: pd.DataFrame, diagnoses: pd.DataFrame, run_date: date, year: int,
        data_status: pd.DataFrame | None = None) -> RunResult:
    started = datetime.now(UTC).isoformat(timespec="seconds")
    pats, pstats = prepare_patients(patients, cfg, run_date, year)
    by_mode, fstats, _ = prepare_fills(fills, drug_ref, cfg)
    my = {m: prep.year_slice(fr, year) for m, fr in by_mode.items()}
    py = {m: prep.year_slice(fr, year - 1) for m, fr in by_mode.items()}
    dx = diagnoses.copy()
    dx["patient_id"] = dx["patient_id"].astype(str)
    dx_codes = dx.groupby("patient_id")["code"].apply(lambda s: {str(c).strip().upper() for c in s}).to_dict()
    ctx = Context(cfg, dx_sets, pats, dx_codes, my, py, run_date, year)

    rows: dict[str, dict] = {}
    pyf: dict[str, dict] = {}

    def merge(target, part):
        for pid, rec in part.items():
            target.setdefault(pid, {}).update(rec)

    merge(rows, adherence.evaluate(ctx))
    merge(rows, statins.evaluate_supd(ctx))
    merge(rows, statins.evaluate_supd_prompt(ctx))
    merge(rows, statins.evaluate_spc(ctx))
    merge(rows, overlap.evaluate_cob(ctx))
    merge(rows, overlap.evaluate_ach(ctx))
    # PYF-001: prior-year failures (context only); insights recorded separately
    cy_insights = list(ctx.insights)
    ctx.insights = []
    merge(pyf, adherence.evaluate(ctx, prior_year=True))
    merge(pyf, statins.evaluate_supd(ctx, prior_year=True))
    if cfg.p("PYF-001", "include_spc"):
        merge(pyf, statins.evaluate_spc(ctx, prior_year=True))
    merge(pyf, overlap.evaluate_cob(ctx, prior_year=True))
    merge(pyf, overlap.evaluate_ach(ctx, prior_year=True))
    ctx.insights = cy_insights
    for pid, rec in pyf.items():
        failed = sorted(k.replace("pyFail", "") for k, v in rec.items() if k.startswith("pyFail") and v == 1)
        if failed and pid in pats.index:
            rows.setdefault(pid, {})["priorYearFailures"] = ", ".join(failed)
            ctx.add_insight(pid, "PYF-001", "prior_year_failure", ",".join(failed), measures=failed, year=year - 1)

    any_fill_my = pd.concat(list(my.values()))[["patient_id"]].drop_duplicates()
    conf = data_confidence(list(rows), any_fill_my, data_status, run_date, cfg)
    suppress = cfg.p("DATA-CONF-001", "suppress_adherence_when_no_data")
    records = []
    for pid, rec in rows.items():
        if suppress and conf[pid] == "NO_DATA":
            for k in ("consReasonD08", "consReasonD09", "consReasonD10"):
                rec[k] = 0
        rec["dataConfidence"] = conf[pid]
        rec.update(score(rec, cfg))
        base = pats.loc[pid, ID_COLUMNS].to_dict()
        records.append({**base, **rec})
    out = pd.DataFrame(records)
    if out.empty:
        out = pd.DataFrame(columns=ID_COLUMNS + ["rankScore", "consReasons", "minAdherenceAdr"])
    out = out.sort_values(["rankScore", "minAdherenceAdr"], ascending=[False, True], na_position="last").reset_index(drop=True)

    for ins in ctx.insights:
        ins["data_confidence"] = conf.get(ins["patient_id"], "UNKNOWN")

    call = call_list(out, cfg)
    stats = {**pstats, **fstats, "patients_with_any_measure": len(out), "call_list": len(call),
             "insights": len(ctx.insights)}
    for col in [c for c in out.columns if c.startswith("consReason") and c != "consReasons"]:
        stats[f"count_{col}"] = int(out[col].fillna(0).astype(int).sum())
    return RunResult(started, run_date, year, out, ctx.insights, call, stats)


def call_list(out: pd.DataFrame, cfg: EffectiveConfig) -> pd.DataFrame:
    p = cfg.params["POP-STARS-001"]
    if out.empty:
        return out
    org, aff = out["organization"].str.lower(), out["affiliate"].str.lower()
    keep = pd.Series(False, index=out.index)
    for c in p["cohort_filter"]:
        keep |= (org.str.contains(c["organization_contains"].lower(), regex=False)
                 & aff.str.contains(c["affiliate_contains"].lower(), regex=False))
    if p["call_list_active_only"]:
        keep &= out["patient_status"].str.lower() == "active"
    prompt = out["supdPromptFlag"].fillna(0).astype(int) == 1 if "supdPromptFlag" in out else False
    keep &= (out["rankScore"] > 0) | prompt
    return out[keep].reset_index(drop=True)
