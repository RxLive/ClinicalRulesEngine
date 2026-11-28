"""Input sources. Each returns the same four tables defined in docs/DATA_CONTRACT.md.

- FileSource: CSV/Parquet extracts (tests, synthetic demo, offline parity work)
- ReplicaSource: read-only queries against the RxLive MySQL read replica in AWS
"""
from __future__ import annotations

from .base import Inputs, frame_fingerprint
from .files import FileSource

__all__ = ["Inputs", "FileSource", "frame_fingerprint", "ReplicaSource"]


def __getattr__(name):  # lazy: SQLAlchemy/boto3 are optional extras
    if name == "ReplicaSource":
        from .replica import ReplicaSource
        return ReplicaSource
    raise AttributeError(name)
