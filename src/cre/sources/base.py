"""Shared input container and fingerprinting."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import pandas as pd


@dataclass
class Inputs:
    patients: pd.DataFrame
    fills: pd.DataFrame
    dx: pd.DataFrame
    data_status: pd.DataFrame | None = None
    provenance: dict[str, dict] = field(default_factory=dict)  # table -> fingerprint, written to the run manifest

    def tables(self) -> dict[str, pd.DataFrame | None]:
        return {"patients": self.patients, "fills": self.fills, "dx": self.dx, "data_status": self.data_status}


def frame_fingerprint(df: pd.DataFrame, **extra) -> dict:
    """Order-independent SHA-256 of a frame's content, so two pulls of the same data hash the same."""
    cols = sorted(df.columns)
    body = df[cols].astype(str).sort_values(cols, kind="stable").to_csv(index=False).encode()
    return {"sha256": hashlib.sha256(body).hexdigest(), "rows": int(len(df)), "columns": cols, **extra}


def to_contract_strings(df: pd.DataFrame) -> pd.DataFrame:
    """Render every value the way a CSV extract would (ISO dates, None for NULL), so the engine
    sees identical input whether it came from a file or the replica."""
    out = df.copy()
    for c in out.columns:
        out[c] = out[c].map(_cell)
    return out


def _cell(v):
    if v is None:
        return None
    if isinstance(v, float):
        if v != v:  # NaN
            return None
        return str(int(v)) if v.is_integer() else str(v)
    if hasattr(v, "isoformat"):
        s = v.isoformat()
        return s[:10] if len(s) >= 10 and s[4] == "-" and (len(s) == 10 or "T00:00:00" in s or " 00:00:00" in s) else s
    if isinstance(v, bytes):
        return v.decode()
    return str(v)
