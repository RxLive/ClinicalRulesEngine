"""Measure evaluators. Each returns {patient_id: {column: value}} plus insight dicts."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from ..config import EffectiveConfig
from ..valuesets import DxValueSets


@dataclass
class Context:
    cfg: EffectiveConfig
    dx_sets: DxValueSets
    patients: pd.DataFrame                 # indexed by patient_id
    dx_codes: dict[str, set[str]]          # patient_id -> ICD-10 codes (any date)
    fills_by_mode: dict[str, pd.DataFrame] # dedupe mode -> role rows, measurement year
    fills_by_mode_py: dict[str, pd.DataFrame]
    run_date: date
    year: int
    insights: list[dict] = field(default_factory=list)

    @property
    def year_end(self) -> date:
        return date(self.year, 12, 31)

    @property
    def year_start(self) -> date:
        return date(self.year, 1, 1)

    def age(self, pid: str, rule_id: str) -> int | None:
        pop = self.cfg.params["POP-STARS-001"]
        anchor = pop["age_anchor_by_measure"].get(rule_id, pop["age_anchor_default"])
        return self.patients.at[pid, "age_dec31" if anchor == "dec31" else "age_run"]

    def fills(self, measure_group: str, roles: list[str], prior_year: bool = False) -> pd.DataFrame:
        modes = self.cfg.p("DATA-FILLS-001", "py_p2_mode_by_measure")
        mode = modes["PY"] if prior_year else modes[measure_group]
        src = (self.fills_by_mode_py if prior_year else self.fills_by_mode)[mode]
        return src[src["role"].isin(roles)]

    def excluded_by_dx(self, pid: str, measure_group: str) -> set[str]:
        groups = self.cfg.p("EXCL-DX-001", "groups_by_measure").get(measure_group, [])
        return self.dx_sets.matching_codes(self.dx_codes.get(pid, set()), groups) if groups else set()

    def add_insight(self, pid: str, rule_id: str, insight_type: str, measure: str, **data) -> None:
        self.insights.append({
            "patient_id": pid, "rule_id": rule_id, "rule_version": self.cfg.version(rule_id),
            "insight_type": insight_type, "measure": measure, **data,
        })


def fill_tuples(df: pd.DataFrame) -> list[tuple]:
    """Unique fills (a combination product can appear once per ingredient)."""
    seen, out = set(), []
    for fid, d, ds, key in zip(df["fill_id"].values, df["fill_date"].values, df["days_supply"].values, df["shift_key"].values):
        if fid not in seen:
            seen.add(fid)
            out.append((d, ds, key))
    return out


def meds_dispensed(df: pd.DataFrame) -> str:
    return ", ".join(sorted({str(x) for x in df["drug_label"].values if isinstance(x, str) and x}))
