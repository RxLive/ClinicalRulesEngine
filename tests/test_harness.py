"""Parity report, impact report and append-only run history."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from conftest import ROOT, fill, patient

from cre.config import load_config
from cre.parity import impact_report, parity_report
from cre.runlog import write_run


def _small(engine, profile="domo_parity"):
    pats = [patient("1"), patient("2")]
    fills = [fill("1", "METFORMIN", "2026-02-01"), fill("1", "METFORMIN", "2026-03-10"),
             fill("2", "LISINOPRIL", "2026-02-01"), fill("2", "LISINOPRIL", "2026-03-20")]
    return engine(profile, pats, fills, run_date=date(2026, 4, 30))


def test_parity_detects_differences(engine):
    r = _small(engine)
    domo = r.patients.copy()
    domo["d08Pdc"] = domo["d08Pdc"] * 100            # Domo exports PDC as a percentage: tolerated
    domo.loc[domo["patient_id"] == "2", "d09Adr"] += 5
    domo = pd.concat([domo, domo.iloc[[0]]])          # duplicate row, as Domo's SPC branch produces
    rep, summary = parity_report(r.patients, domo)
    rep = rep.set_index("column")
    assert rep.loc["d08Pdc", "mismatches"] == 0
    assert rep.loc["d09Adr", "mismatches"] == 1 and rep.loc["d09Adr", "sample_patient_ids"] == "2"
    assert summary["domo_duplicate_patient_rows"] == 1 and summary["in_both"] == 2


def test_impact_report_counts(engine):
    a, b = _small(engine), _small(engine, "v1_1_agreed")
    rep = impact_report(a.patients, b.patients, a.call_list, b.call_list).set_index("item")
    assert rep.loc["consReasonD08", "base"] == 1


def test_run_history_is_append_only(engine, tmp_path):
    r = _small(engine)
    cfg = load_config(ROOT / "profiles" / "domo_parity.yaml")
    src = tmp_path / "in.csv"
    src.write_text("x\n")
    d = write_run(r, cfg, tmp_path, {"patients": src})
    assert (d / "manifest.json").exists() and (d / "insights.jsonl").exists()
    assert "rule_versions" in (d / "manifest.json").read_text()
    with pytest.raises(FileExistsError):
        write_run(r, cfg, tmp_path, {"patients": src})
    assert len((tmp_path / "run_index.jsonl").read_text().splitlines()) == 1
