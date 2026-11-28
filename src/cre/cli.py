"""Command line: cre run | impact | extract | parity | notes | draft-rule."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from .config import ROOT, load_config
from .engine import run
from .parity import impact_report, parity_report
from .runlog import write_run
from .sources import FileSource
from .sources.files import read_table as _read
from .valuesets import load_drug_ref, load_dx


def _ids(s: str | None) -> list[int]:
    return [int(x) for x in s.split(",") if x.strip()] if s else []


def _source(a):
    if a.source == "replica":
        from .sources.replica import ReplicaSource, Scope
        scope = Scope(affiliate_ids=_ids(a.affiliates), excluded_org_ids=_ids(a.exclude_orgs),
                      dx_include_deleted=a.dx_include_deleted)
        return ReplicaSource(scope=scope, ndc_gpi_map=a.ndc_gpi_map)
    missing = [f"--{n}" for n in ("patients", "fills", "dx") if not getattr(a, n)]
    if missing:
        sys.exit(f"--source files needs {' '.join(missing)}")
    return FileSource(a.patients, a.fills, a.dx, a.data_status)


def _load_inputs(a):
    if getattr(a, "_inputs", None) is None:  # load once; impact reuses the same pull for both profiles
        a._inputs = _source(a).load(date.fromisoformat(a.run_date), a.year)
    return a._inputs


def _profile(name: str) -> Path:
    p = Path(name)
    return p if p.exists() else ROOT / "profiles" / f"{name}.yaml"


def _execute(profile: str, a):
    cfg = load_config(_profile(profile))
    dx_sets = load_dx(cfg.p("EXCL-DX-001", "valueset_source"))
    drug_ref = load_drug_ref(cfg.p("DATA-FILLS-001", "drug_reference"))
    i = _load_inputs(a)
    res = run(cfg, dx_sets, drug_ref, i.patients, i.fills, i.dx,
              date.fromisoformat(a.run_date), a.year, i.data_status)
    return cfg, res


def cmd_run(a):
    cfg, res = _execute(a.profile, a)
    run_dir = write_run(res, cfg, Path(a.out), _load_inputs(a).provenance)
    print(json.dumps({"run_dir": str(run_dir), **res.stats}, indent=2, default=str))


def cmd_extract(a):
    """Snapshot the replica inputs to Parquet so a run can be reproduced and audited later."""
    i = _load_inputs(a)
    out = Path(a.out)
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} is not empty; extracts are never overwritten")
    out.mkdir(parents=True, exist_ok=True)
    for name, df in i.tables().items():
        if df is not None:
            df.to_parquet(out / f"{name}.parquet", index=False)
    (out / "provenance.json").write_text(json.dumps(i.provenance, indent=2, default=str))
    print(json.dumps({k: v.get("rows") for k, v in i.provenance.items()}, indent=2))


def cmd_impact(a):
    _, base = _execute(a.base, a)
    _, new = _execute(a.new, a)
    rep = impact_report(base.patients, new.patients, base.call_list, new.call_list)
    rep.to_csv(a.out, index=False)
    print(rep.to_string(index=False))


def cmd_parity(a):
    rep, summary = parity_report(_read(a.engine), _read(a.domo))
    rep.to_csv(a.out, index=False)
    print(json.dumps(summary, indent=2))
    print(rep.drop(columns=["sample_patient_ids"]).to_string(index=False))


def cmd_notes(a):
    from .llm.notes import build_notes
    run_dir = Path(a.run)
    insights = [json.loads(line) for line in open(run_dir / "insights.jsonl")]
    call = pd.read_csv(run_dir / "call_list.csv", dtype=str)
    notes = build_notes(call, insights, use_claude=a.use_claude)
    out = run_dir / ("notes_claude.csv" if a.use_claude else "notes.csv")
    if out.exists():
        sys.exit(f"{out} exists; runs are append-only")
    notes.to_csv(out, index=False)
    print(f"{len(notes)} notes written to {out}")


def cmd_draft_rule(a):
    from .llm.authoring import draft_rule
    path = draft_rule(a.request, out_dir=Path(a.out))
    print(f"Draft written to {path} (status: proposed; requires pharmacist review before merge)")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cre", description="Scriptology Clinical Rules Engine")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def inputs(p):
        p.add_argument("--source", choices=["files", "replica"], default="files",
                       help="files: CSV/Parquet extracts; replica: read-only AWS read replica (CRE_DB_* settings)")
        p.add_argument("--patients")
        p.add_argument("--fills")
        p.add_argument("--dx")
        p.add_argument("--data-status")
        p.add_argument("--affiliates", help="replica: comma-separated organization_affiliate_id list (default all)")
        p.add_argument("--exclude-orgs", help="replica: comma-separated organization_id list to leave out")
        p.add_argument("--dx-include-deleted", action="store_true", help="replica: keep soft-deleted conditions (Domo parity)")
        p.add_argument("--ndc-gpi-map", help="replica: licensed NDC->GPI14 CSV, needed for the domo_gpi drug reference")
        p.add_argument("--run-date", default=str(date.today()))
        p.add_argument("--year", type=int, default=date.today().year)

    p = sub.add_parser("run", help="run a profile and append the result to run history")
    p.add_argument("--profile", default="domo_parity")
    p.add_argument("--out", default=str(ROOT / "runs"))
    inputs(p)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("impact", help="size the effect of one profile against another")
    p.add_argument("--base", default="domo_parity")
    p.add_argument("--new", default="v1_1_agreed")
    p.add_argument("--out", default="impact.csv")
    inputs(p)
    p.set_defaults(func=cmd_impact)

    p = sub.add_parser("extract", help="snapshot inputs (usually from the replica) to Parquet")
    p.add_argument("--out", required=True)
    inputs(p)
    p.set_defaults(func=cmd_extract, source="replica")

    p = sub.add_parser("parity", help="compare engine output with a Domo Azure.AllMeasure.CY.Stars export")
    p.add_argument("--engine", required=True)
    p.add_argument("--domo", required=True)
    p.add_argument("--out", default="parity.csv")
    p.set_defaults(func=cmd_parity)

    p = sub.add_parser("notes", help="pharmacist notes for a run's call list")
    p.add_argument("--run", required=True)
    p.add_argument("--use-claude", action="store_true")
    p.set_defaults(func=cmd_notes)

    p = sub.add_parser("draft-rule", help="Claude drafts a rule change for pharmacist review")
    p.add_argument("request")
    p.add_argument("--out", default=str(ROOT / "drafts"))
    p.set_defaults(func=cmd_draft_rule)

    a = ap.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
