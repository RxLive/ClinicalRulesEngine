"""Append-only run history: every run is kept, nothing is overwritten."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import __version__
from .config import EffectiveConfig
from .engine import RunResult


def file_fingerprint(path: Path) -> dict:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return {"path": str(path), "sha256": h.hexdigest(), "bytes": path.stat().st_size}


def write_run(result: RunResult, cfg: EffectiveConfig, out_root: Path, inputs: dict) -> Path:
    """`inputs` maps table name to a file path, or to a ready fingerprint dict (replica pulls)."""
    stamp = result.run_started.replace(":", "").replace("-", "").replace("+0000", "Z")
    run_id = f"{stamp}_{cfg.profile_id}_{cfg.ruleset_hash}"
    run_dir = Path(out_root) / run_id
    if run_dir.exists():
        raise FileExistsError(f"Run {run_id} already exists; runs are append-only")
    run_dir.mkdir(parents=True)
    manifest = {
        "run_id": run_id, "engine_version": __version__, "run_started_utc": result.run_started,
        "run_date": str(result.run_date), "measurement_year": result.year, **cfg.manifest(),
        "inputs": {k: (v if isinstance(v, dict) else file_fingerprint(Path(v))) for k, v in inputs.items() if v},
        "stats": result.stats,
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    result.patients.to_csv(run_dir / "patient_results.csv", index=False)
    result.call_list.to_csv(run_dir / "call_list.csv", index=False)
    with open(run_dir / "insights.jsonl", "w") as fh:
        for ins in result.insights:
            fh.write(json.dumps({"run_id": run_id, **ins}, default=str) + "\n")
    with open(Path(out_root) / "run_index.jsonl", "a") as fh:
        fh.write(json.dumps({"run_id": run_id, "run_date": str(result.run_date), "profile_id": cfg.profile_id,
                             "ruleset_hash": cfg.ruleset_hash, "call_list": result.stats.get("call_list")}) + "\n")
    return run_dir
