"""One test per rule behavior, Domo parity first, then each agreed Nov 13 change."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from conftest import ROOT, fill, patient

from cre.config import ConfigError, load_config
from cre.coverage import adherence

D = date


# ---------- core arithmetic -------------------------------------------------------------
def test_worked_example_from_rule_logic_doc():
    """Oct 20 doc: fills Feb 1 and Mar 10 (30 days each), today Apr 30 -> PDC 67.4%, ADR 38, fail Jun 7."""
    s = adherence([(D(2026, 2, 1), 30, "x"), (D(2026, 3, 10), 30, "x")], D(2026, 4, 30), D(2026, 12, 31))
    assert s.days_in_window == 89 and s.days_uncovered == 29
    assert round(s.pdc, 3) == 0.674
    assert s.adr == 38
    assert s.fail_date == D(2026, 6, 7)


def test_early_refill_shifts_within_same_product():
    s = adherence([(D(2026, 1, 1), 30, "x"), (D(2026, 1, 20), 30, "x")], D(2026, 3, 1), D(2026, 12, 31))
    assert s.last_day_covered == D(2026, 3, 1)          # second fill starts Jan 31
    assert s.days_uncovered == 0


# ---------- adherence --------------------------------------------------------------------
def test_mad_reason_and_insulin_and_esrd_exclusion(engine):
    pats = [patient("1"), patient("2"), patient("3")]
    fills = [fill("1", "METFORMIN", "2026-02-01"), fill("1", "METFORMIN", "2026-03-10"),
             fill("2", "METFORMIN", "2026-02-01"), fill("2", "INSULIN-GLARGINE", "2026-02-01"),
             fill("3", "METFORMIN", "2026-02-01")]
    r = engine("domo_parity", pats, fills, dx=[("3", "N18.6")], run_date=D(2026, 4, 30))
    assert r.by_pid.loc["1", "consReasonD08"] == 1 and r.by_pid.loc["1", "d08Adr"] == 38
    assert "2" not in r.by_pid.index or pd.isna(r.by_pid.loc["2"].get("d08Pdc"))
    assert "3" not in r.by_pid.index or pd.isna(r.by_pid.loc["3"].get("d08Pdc"))


def test_mah_sacubitril_valsartan_parity_vs_cms_timeline(engine):
    pats = [patient("1"), patient("2")]
    fills = [fill("1", "LISINOPRIL", "2026-01-05"), fill("1", "VALSARTAN/SACUBITRIL", "2026-03-01"),
             fill("2", "VALSARTAN/SACUBITRIL", "2026-01-05"), fill("2", "LISINOPRIL", "2026-02-01")]
    parity = engine("domo_parity", pats, fills, run_date=D(2026, 3, 15))
    assert parity.by_pid.loc["1", "consReasonD09"] == 1          # Domo keeps the switched patient
    v11 = engine("v1_1_agreed", pats, fills, run_date=D(2026, 3, 15))
    assert "1" not in v11.by_pid.index                            # switched to sac/val: excluded
    assert v11.by_pid.loc["2", "d09FillCount"] == 1              # switched back to ACE-I: kept


# ---------- SUPD ----------------------------------------------------------------------------
def test_supd_chase_prediabetes_and_age_anchor(engine):
    pats = [patient("1", dob="1960-01-01"), patient("2", dob="1960-01-01"), patient("3", dob="1960-01-01"),
            patient("4", dob="1986-12-15")]                       # 39 on Nov 27, 40 on Dec 31
    two_dm = lambda pid: [fill(pid, "METFORMIN", "2026-02-01"), fill(pid, "METFORMIN", "2026-03-01")]
    fills = two_dm("1") + two_dm("2") + two_dm("3") + two_dm("4")
    dx = [("2", "R73.03"), ("3", "R73.03"), ("3", "E11.9")]
    parity = engine("domo_parity", pats, fills, dx=dx)
    assert parity.by_pid.loc["1", "supdChaseFlag"] == 1
    assert parity.by_pid.loc["2", "supdChaseFlag"] == 1           # Domo has no prediabetes exclusion
    assert pd.isna(parity.by_pid.loc["4"].get("supdChaseFlag"))   # age on run date: 39
    v11 = engine("v1_1_agreed", pats, fills, dx=dx)
    assert pd.isna(v11.by_pid.loc["2"].get("supdChaseFlag")) if "2" in v11.by_pid.index else True   # prediabetes only
    assert v11.by_pid.loc["3", "supdChaseFlag"] == 1              # prediabetes + diabetes stays
    assert v11.by_pid.loc["4", "supdChaseFlag"] == 1              # age on Dec 31: 40


def test_supd_prompt_rule_v11_only(engine):
    pats = [patient("1", dob="1960-01-01")]
    fills = [fill("1", "EVOLOCUMAB", "2026-02-01", ds=28, qty=2), fill("1", "METFORMIN", "2026-02-01")]
    assert "supdPromptFlag" not in engine("domo_parity", pats, fills).by_pid.columns
    v11 = engine("v1_1_agreed", pats, fills, dx=[("1", "E11.9")])
    assert v11.by_pid.loc["1", "supdPromptFlag"] == 1
    assert any(i["insight_type"] == "physician_prompt_document_exclusion" for i in v11.insights)


# ---------- SPC -----------------------------------------------------------------------------
def test_spc_population_intensity_and_exclusion_bug(engine):
    pats = [patient("1", dob="1955-01-01", gender="M"), patient("2", dob="1955-01-01", gender="M"),
            patient("3", dob="1955-01-01", gender="M")]
    fills = [fill("1", "PITAVASTATIN", "2026-02-01"), fill("1", "PITAVASTATIN", "2026-03-03")]
    dx = [("1", "I25.10"), ("2", "I25.10"), ("2", "N18.6"), ("2", "K74.60"), ("3", "I63.9")]
    parity = engine("domo_parity", pats, fills, dx=dx)
    assert parity.by_pid.loc["1", "spcStatinNeeded"] == 0         # pitavastatin 1 mg accepted
    assert parity.by_pid.loc["2", "spcStatinNeeded"] == 1         # 2 exclusion codes: kept (bug)
    assert "3" not in parity.by_pid.index or pd.isna(parity.by_pid.loc["3"].get("spcStatinNeeded"))  # I63.9 not I25
    v11 = engine("v1_1_agreed", pats, fills, dx=dx)
    assert v11.by_pid.loc["1", "spcStatinNeeded"] == 1            # 1 mg is not moderate intensity
    assert "2" not in v11.by_pid.index or pd.isna(v11.by_pid.loc["2"].get("spcStatinNeeded"))
    assert v11.by_pid.loc["3", "spcStatinNeeded"] == 1            # HEDIS ASCVD list


# ---------- COB -----------------------------------------------------------------------------
def _cob_fills(pid, month=10):
    return [fill(pid, "OXYCODONE", f"2026-{month:02d}-01", ds=10), fill(pid, "OXYCODONE", f"2026-{month:02d}-11", ds=10),
            fill(pid, "ALPRAZOLAM", f"2026-{month:02d}-05", ds=30)]


def test_cob_overlap_reason_and_tiers(engine):
    pats = [patient("1"), patient("2"), patient("3")]
    fills = _cob_fills("1") + [fill("2", "OXYCODONE", "2026-10-01", ds=10)] + \
        [fill("3", "OXYCODONE", "2026-10-01", ds=2), fill("3", "ALPRAZOLAM", "2026-10-01", ds=30)]
    parity = engine("domo_parity", pats, fills)
    assert parity.by_pid.loc["1", "cobDaysOfOverlap"] == 16 and parity.by_pid.loc["1", "consReasonCOB"] == 1
    assert parity.by_pid.loc["1", "OverlapCYRankScore"] == 3
    assert parity.by_pid.loc["3", "cobDaysOfOverlap"] == 2         # Domo counts a 2-day opioid fill
    v11 = engine("v1_1_agreed", pats, fills)
    assert v11.by_pid.loc["1", "cobTier"] == "active"              # 2 opioid fills, 20 days: entry rule met
    assert v11.by_pid.loc["2", "cobTier"] == "monitored_one_drug"
    assert v11.by_pid.loc["2", "consReasonCOB"] == 0 and v11.by_pid.loc["2", "rankScore"] == 1
    assert v11.by_pid.loc["3", "cobTier"] == "monitored_one_drug"  # 2-day rule drops the opioid fill


def test_cob_cancer_prefix_overmatch(engine):
    pats = [patient("1")]
    parity = engine("domo_parity", pats, _cob_fills("1"), dx=[("1", "CODER")])
    assert parity.by_pid.empty or "1" not in parity.by_pid.index or pd.isna(parity.by_pid.loc["1"].get("cobDaysOfOverlap"))
    v11 = engine("v1_1_agreed", pats, _cob_fills("1"), dx=[("1", "CODER")])
    assert v11.by_pid.loc["1", "cobDaysOfOverlap"] == 16


# ---------- Poly-ACH ------------------------------------------------------------------------
def test_ach_seizure_exclusion_and_doxepin(engine):
    pats = [patient("1", dob="1950-01-01"), patient("2", dob="1950-01-01")]
    fills = [fill("1", "OXYBUTYNIN", "2026-09-01"), fill("1", "AMITRIPTYLINE", "2026-09-10"),
             fill("2", "OXYBUTYNIN", "2026-09-01"), fill("2", "DOXEPIN", "2026-09-10", qty=30)]
    dx = [("1", "G40.909")]
    parity = engine("domo_parity", pats, fills, dx=dx)
    assert "1" not in parity.by_pid.index or pd.isna(parity.by_pid.loc["1"].get("achDaysOfOverlap"))
    assert parity.by_pid.loc["2", "achDaysOfOverlap"] == 21        # low-dose doxepin counted
    v11 = engine("v1_1_agreed", pats, fills, dx=dx)
    assert v11.by_pid.loc["1", "achDaysOfOverlap"] == 21           # seizure exclusion removed
    assert v11.by_pid.loc["2", "achDaysOfOverlap"] == 0            # doxepin 3 mg/day ignored


# ---------- dedupe, population, scoring --------------------------------------------------
def test_py_p2_dedupe_modes(engine):
    pats = [patient("1", dob="1950-01-01")]
    fills = [fill("1", "OXYCODONE", "2026-10-01", ds=15, src="PY"), fill("1", "OXYCODONE", "2026-10-03", ds=15, src="P2"),
             fill("1", "METFORMIN", "2026-10-01", src="PY"), fill("1", "METFORMIN", "2026-10-03", src="P2")]
    r = engine("domo_parity", pats, fills)
    assert r.by_pid.loc["1", "cobOpioidFillCount"] == 1            # keep_p2_3d
    assert r.by_pid.loc["1", "d08FillCount"] == 1                  # keep_py_2d


def test_stop_status_removed_and_call_list(engine):
    pats = [patient("1"), patient("2", stop="deceased"), patient("3", org="SCAN", aff="SCAN General"),
            patient("4", status="inactive")]
    fills = [fill(p, "METFORMIN", d) for p in "1234" for d in ("2026-02-01", "2026-03-10")]
    parity = engine("domo_parity", pats, fills, run_date=D(2026, 4, 30))
    assert "2" in parity.by_pid.index
    v11 = engine("v1_1_agreed", pats, fills, run_date=D(2026, 4, 30))
    assert "2" not in v11.by_pid.index and v11.stats["removed_stop_status"] == 1
    assert list(v11.call_list["patient_id"]) == ["1"]              # cohort filter + active only


def test_rank_score_parity(engine):
    pats = [patient("1", dob="1955-01-01")]
    fills = [fill("1", "METFORMIN", "2026-02-01"), fill("1", "METFORMIN", "2026-03-10")] + _cob_fills("1", month=4)
    r = engine("domo_parity", pats, fills, run_date=D(2026, 4, 30))
    row = r.by_pid.loc["1"]
    # adherence 8 + statin 5 (SUPD chase) + overlap 3 + 2 extra reasons x 3
    assert row["consReasons"].count(",") == 2
    assert (row["AdhCYRankScore"], row["StatinCYRankScore"], row["OverlapCYRankScore"]) == (8, 5, 3)
    assert row["rankScore"] == 22


def test_prior_year_failure(engine):
    pats = [patient("1")]
    fills = [fill("1", "METFORMIN", "2025-01-01"), fill("1", "METFORMIN", "2025-06-01"),
             fill("1", "METFORMIN", "2026-02-01")]
    r = engine("domo_parity", pats, fills)
    assert "MAD" in r.by_pid.loc["1", "priorYearFailures"]


def test_data_confidence(engine):
    pats = [patient("1"), patient("2")]
    fills = [fill("1", "METFORMIN", "2026-10-01"), fill("2", "METFORMIN", "2026-10-01")]
    ds = pd.DataFrame([{"patient_id": "1", "last_success_date": "2026-11-20", "last_status": "success"},
                       {"patient_id": "2", "last_success_date": "2026-06-01", "last_status": "failed"}])
    r = engine("domo_parity", pats, fills, data_status=ds)
    assert r.by_pid.loc["1", "dataConfidence"] == "HIGH_CONFIDENCE"
    assert r.by_pid.loc["2", "dataConfidence"] == "LOW_CONFIDENCE"


# ---------- config governance ------------------------------------------------------------
def test_profile_cannot_override_unknown_parameter(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("profile_id: BAD\noverrides:\n  COB-001: {not_a_param: 1}\n")
    with pytest.raises(ConfigError):
        load_config(bad)


def test_every_rule_has_template_fields_and_owner():
    cfg = load_config(ROOT / "profiles" / "domo_parity.yaml")
    assert len(cfg.rules) >= 13
    for rid, doc in cfg.rules.items():
        assert doc["owner"]["next_review"], rid


def test_domo_clamped_adr_flags_failed_patients(engine):
    """Verified on real Domo output Nov 28: Adr is stored clamped at 0, so 'Pdc < 0.9 AND Adr >= 0'
    gives a reason to failed patients and to single-fill patients with negative raw ADR."""
    pats = [patient("1"), patient("2")]
    fills = [fill("1", "METFORMIN", "2026-01-05"),                                        # 1 fill, raw ADR < 0
             fill("2", "METFORMIN", "2026-01-05"), fill("2", "METFORMIN", "2026-02-04")]  # failed
    d = engine("domo_parity", pats, fills).by_pid
    assert d.loc["1", "d08Adr"] == 0 and d.loc["1", "d08AdrRaw"] < 0
    assert d.loc["1", "consReasonD08"] == 1 and d.loc["1", "AdhCYRankScore"] == 8
    assert d.loc["2", "ytdFailD08"] == 1 and d.loc["2", "consReasonD08"] == 1 and d.loc["2", "AdhCYRankScore"] == 0
    v = engine("v1_1_agreed", pats, fills).by_pid
    assert v.loc["1", "consReasonD08"] == 0 and v.loc["2", "consReasonD08"] == 0


def test_spc_adr_truncated_and_domo_fail_date(engine):
    """Verified Nov 28 against Domo flow 97: SPC ADR is truncated toward zero (not clamped), and the fail
    date is max(last covered day, run date) + signed ADR. Dates mirror a real case; patient is synthetic."""
    pats = [patient("1", dob="1963-01-01", gender="F")]
    fills = [fill("1", "ATORVASTATIN", "2026-01-05", ds=28, qty=28), fill("1", "ATORVASTATIN", "2026-02-02", ds=28, qty=28),
             fill("1", "ATORVASTATIN", "2026-03-02", ds=7, qty=7), fill("1", "ATORVASTATIN", "2026-06-01", ds=7, qty=7)]
    r = engine("domo_parity", pats, fills, dx=[("1", "I25.10")], run_date=D(2026, 11, 10)).by_pid.loc["1"]
    assert r["spcPdc"] == 0.2258 and r["spcAdr"] == -167          # 0.2 * 361 - 240 = -167.8 -> -167
    assert str(r["spcFailDate"]) == "2026-05-27"
    assert r["spcStatinNeeded"] == 0


def test_spc_statin_needed_is_per_patient(engine):
    """Domo flags 'statin needed' per non-qualifying fill (36 of 129 flagged patients on Nov 10 had
    qualifying statins). The engine decides per patient: one qualifying fill clears the gap."""
    pats = [patient("1", dob="1955-01-01", gender="M")]
    fills = [fill("1", "PITAVASTATIN", "2026-01-15"), fill("1", "ATORVASTATIN", "2026-02-01"), fill("1", "ATORVASTATIN", "2026-03-03")]
    r = engine("v1_1_agreed", pats, fills, dx=[("1", "I25.10")], run_date=D(2026, 11, 10)).by_pid
    assert len(r.loc[["1"]]) == 1 and r.loc["1", "spcStatinNeeded"] == 0
