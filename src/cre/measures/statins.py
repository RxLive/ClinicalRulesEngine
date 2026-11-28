"""SUPD-001, SUPD-PROMPT-001 (Star D12) and SPC-001 (Star C19)."""
from __future__ import annotations

from ..coverage import adherence
from ..valuesets import DIABETES_PREFIXES
from . import Context, fill_tuples, meds_dispensed


def _has_diabetes_code(codes: set[str]) -> bool:
    return any(c.startswith(DIABETES_PREFIXES) for c in codes)


def _supd_dx_excluded(ctx: Context, pid: str) -> bool:
    if ctx.excluded_by_dx(pid, "SUPD"):
        return True
    if ctx.cfg.p("EXCL-DX-001", "supd_prediabetes_rule") == "exclude_unless_diabetes":
        codes = ctx.dx_codes.get(pid, set())
        if ctx.dx_sets.matching_codes(codes, ["PREDIABETES"]) and not _has_diabetes_code(codes):
            return True
    return False


def evaluate_supd(ctx: Context, prior_year: bool = False) -> dict[str, dict]:
    p = ctx.cfg.params["SUPD-001"]
    out: dict[str, dict] = {}
    fr = ctx.fills("SUPD", ["SUPD_DM", "SUPD_STATIN", "SUPD_EXCL_PT"], prior_year)
    for pid, g in fr.groupby("patient_id"):
        if pid not in ctx.patients.index:
            continue
        dm = g[g["role"] == "SUPD_DM"]
        if dm.empty:
            continue
        age = ctx.age(pid, "SUPD-001")
        if age is None or not p["min_age"] <= age <= p["max_age"]:
            continue
        if (g["role"] == "SUPD_EXCL_PT").any() or _supd_dx_excluded(ctx, pid):
            continue
        dm_n = dm["fill_id"].nunique()
        st_n = g.loc[g["role"] == "SUPD_STATIN", "fill_id"].nunique()
        chase = int(dm_n >= p["chase_min_dm_fills"] and st_n == 0)
        if prior_year:
            out[pid] = {"pyFailSUPD": chase}
            continue
        out[pid] = {"supdMedsDispensed": meds_dispensed(g), "supdDmFillCount": dm_n,
                    "supdStatinFillCount": st_n, "supdChaseFlag": chase, "consReasonSUPD": chase}
        if chase:
            ctx.add_insight(pid, "SUPD-001", "missing_statin", "SUPD", diabetes_fills=dm_n,
                            medications=meds_dispensed(dm))
    return out


def evaluate_supd_prompt(ctx: Context) -> dict[str, dict]:
    if not ctx.cfg.p("SUPD-PROMPT-001", "enabled"):
        return {}
    out: dict[str, dict] = {}
    fr = ctx.fills("SUPD", ["LIPID_NONSTATIN", "SUPD_STATIN", "SUPD_DM"])
    suggested = sorted(ctx.dx_sets.exact.get("RHABDOMYOLYSIS_MYOPATHY", set()))
    for pid, g in fr.groupby("patient_id"):
        if pid not in ctx.patients.index or not (g["role"] == "LIPID_NONSTATIN").any():
            continue
        if (g["role"] == "SUPD_STATIN").any() or _supd_dx_excluded(ctx, pid):
            continue
        if not (_has_diabetes_code(ctx.dx_codes.get(pid, set())) or (g["role"] == "SUPD_DM").any()):
            continue
        out[pid] = {"supdPromptFlag": 1}
        ctx.add_insight(pid, "SUPD-PROMPT-001", "physician_prompt_document_exclusion", "SUPD",
                        nonstatin_lipid_therapy=meds_dispensed(g[g["role"] == "LIPID_NONSTATIN"]),
                        suggested_exclusion_codes=suggested)
    return out


def _spc_population(ctx: Context, pid: str) -> set[str]:
    p = ctx.cfg.params["SPC-001"]
    groups = ["I25_PREFIX"] if p["population"] == "i25_prefix" else ["HEDIS_ASCVD", "HEDIS_IVD"]
    if p["population"] == "hedis_ascvd" and p["include_mi_codes"]:
        groups += ["HEDIS_MI", "HEDIS_OLD_MI"]
    return ctx.dx_sets.matching_codes(ctx.dx_codes.get(pid, set()), groups)


def evaluate_spc(ctx: Context, prior_year: bool = False) -> dict[str, dict]:
    p = ctx.cfg.params["SPC-001"]
    bug = ctx.cfg.p("EXCL-DX-001", "spc_exclusion_count_eq_1_bug")
    thresholds = {k.upper(): v for k, v in p["statin_min_daily_mg"].items()}
    run_date = ctx.year_end if prior_year else ctx.run_date
    fr = ctx.fills("SPC", ["SPC_STATIN", "SPC_EXCL_PT"], prior_year)
    excl_any_year = set(ctx.fills("SPC", ["SPC_EXCL_PT"], True)["patient_id"]) | set(fr.loc[fr["role"] == "SPC_EXCL_PT", "patient_id"])
    by_pid = dict(tuple(fr.groupby("patient_id")))
    out: dict[str, dict] = {}
    for pid in ctx.patients.index:
        pop_codes = _spc_population(ctx, pid)
        if not pop_codes:
            continue
        pat = ctx.patients.loc[pid]
        if p["active_patients_only"] and str(pat["patient_status"]).lower() != "active":
            continue
        age = ctx.age(pid, "SPC-001")
        lo, hi = p["female_age"] if str(pat["gender"]).upper().startswith("F") else p["male_age"]
        if age is None or not lo <= age <= hi:
            continue
        n_excl = len(ctx.excluded_by_dx(pid, "SPC"))
        if (n_excl == 1) if bug else (n_excl >= 1):
            continue
        if pid in excl_any_year:
            continue
        g = by_pid.get(pid)
        statins = g[g["role"] == "SPC_STATIN"] if g is not None else None
        if statins is not None and not statins.empty:
            thr = statins["ingredient_name"].str.upper().map(lambda n: next((v for k, v in thresholds.items() if k in n), None))
            statins = statins[(thr.notna()) & (statins["daily_mg"] >= thr)]
        needed = int(statins is None or statins.empty)
        rec: dict = {"spcQualifyingDiags": ", ".join(sorted(pop_codes)), "spcStatinNeeded": needed}
        reason_adh = False
        if not needed:
            s = adherence(fill_tuples(statins), run_date, ctx.year_end, adr_rounding="trunc")
            failed = s.fill_count >= 2 and s.adr_raw < 0
            if prior_year:
                out[pid] = {"pyFailSPC": int(s.fill_count >= 2 and s.pdc < 0.80)}
                continue
            # SPC adr is not clamped in Domo (min -207, Nov 10)
            reason_adh = bool(p["adherence_reason"] and s.pdc < 0.90 and s.adr_raw >= 0)
            rec.update({"spcMedsDispensed": meds_dispensed(statins), "spcFillCount": s.fill_count,
                        "spcLastDayCovered": s.last_day_covered, "spcPdc": round(s.pdc, 4),
                        "spcAdr": s.adr_signed, "spcFailDate": s.fail_date, "ytdFailSpcAdh": int(failed)})
        elif prior_year:
            out[pid] = {"pyFailSPC": 1}
            continue
        rec["spcAdhReason"] = int(reason_adh)
        rec["consReasonSPC"] = int(bool(needed) or reason_adh)
        out[pid] = rec
        if needed:
            ctx.add_insight(pid, "SPC-001", "missing_statin", "SPC", qualifying_diagnoses=sorted(pop_codes))
        elif reason_adh:
            ctx.add_insight(pid, "SPC-001", "adherence_gap", "SPC", pdc=rec["spcPdc"], adr=rec["spcAdr"],
                            medications=rec["spcMedsDispensed"])
    return out
