"""Days-covered arithmetic shared by every measure."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np


def shifted_intervals(fills: Iterable[tuple[date, int, str]]) -> list[tuple[int, int]]:
    """(fill_date, days_supply, shift_key) -> covered (start, end) ordinals.

    Early refills of the same shift key start the day after the previous supply ends,
    so overlapping supply of one product never double counts.
    """
    by_key: dict[str, list[tuple[int, int]]] = {}
    for d, ds, key in fills:
        by_key.setdefault(key, []).append((d.toordinal(), int(ds)))
    out: list[tuple[int, int]] = []
    for items in by_key.values():
        items.sort()
        prev_end = None
        for start, ds in items:
            if prev_end is not None and start <= prev_end:
                start = prev_end + 1
            end = start + ds - 1
            out.append((start, end))
            prev_end = end
    return out


def mask(intervals: list[tuple[int, int]], lo: date, hi: date) -> np.ndarray:
    lo_o, hi_o = lo.toordinal(), hi.toordinal()
    m = np.zeros(max(hi_o - lo_o + 1, 0), dtype=bool)
    for s, e in intervals:
        s2, e2 = max(s, lo_o), min(e, hi_o)
        if s2 <= e2:
            m[s2 - lo_o:e2 - lo_o + 1] = True
    return m


@dataclass
class AdherenceStats:
    fill_count: int
    first_fill: date
    last_day_covered: date
    days_in_window: int
    days_uncovered: int
    pdc: float
    days_to_year_end: int
    adr_raw: float
    adr_signed: int                # rounded per measure, may be negative
    adr: int                       # clamped at 0, as Domo stores it
    fail_date: date | None
    next_fill_due: date
    next_fill_overdue: bool


def round_half_up(x: float) -> int:
    return int(np.floor(x + 0.5))


def adherence(fills: list[tuple[date, int, str]], run_date: date, year_end: date, adr_rounding: str = "round") -> AdherenceStats:
    """PDC/ADR as Domo computes them (rule logic doc, 'Core calculations')."""
    first = min(d for d, _, _ in fills)
    iv = shifted_intervals(fills)
    window_end = min(run_date, year_end)
    m = mask(iv, first, window_end)
    days_in_window = len(m)
    covered = int(m.sum())
    uncovered = days_in_window - covered
    last_cov = date.fromordinal(max(e for _, e in iv))
    days_to_year_end = (year_end - first).days + 1
    adr_raw = 0.2 * days_to_year_end - uncovered
    # Domo rounds ADR in the adherence flows (181/135/134) and truncates it in SPC (flow 97); verified Nov 28.
    adr_signed = round_half_up(adr_raw) if adr_rounding == "round" else int(adr_raw)
    adr = max(adr_signed, 0)                      # Domo stores the adherence Adr column clamped at 0
    # Domo fail date (verified on 12 real patients, Nov 28): later of last covered day and run date, plus
    # signed ADR. For failed patients this is the date the 80% line was crossed.
    fail_date = max(last_cov, run_date) + timedelta(days=adr_signed)
    due = last_cov + timedelta(days=1)
    return AdherenceStats(
        fill_count=len(fills), first_fill=first, last_day_covered=last_cov,
        days_in_window=days_in_window, days_uncovered=uncovered,
        pdc=covered / days_in_window if days_in_window else 0.0,
        days_to_year_end=days_to_year_end, adr_raw=adr_raw, adr_signed=adr_signed, adr=adr,
        fail_date=fail_date, next_fill_due=due, next_fill_overdue=run_date > due,
    )
