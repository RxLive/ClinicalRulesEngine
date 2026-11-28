"""CSV/Parquet extracts."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..runlog import file_fingerprint
from .base import Inputs


def read_table(path) -> pd.DataFrame | None:
    if not path:
        return None
    path = Path(path)
    return pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path, dtype=str)


class FileSource:
    def __init__(self, patients, fills, dx, data_status=None):
        self.paths = {"patients": patients, "fills": fills, "dx": dx, "data_status": data_status}

    def load(self, run_date=None, year=None) -> Inputs:
        t = {k: read_table(v) for k, v in self.paths.items()}
        prov = {k: {"source": "file", **file_fingerprint(Path(v))} for k, v in self.paths.items() if v}
        return Inputs(t["patients"], t["fills"], t["dx"], t["data_status"], prov)
