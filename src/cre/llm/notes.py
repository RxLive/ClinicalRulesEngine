"""Pharmacist notes built from structured insights.

The template note is always produced and is the record of truth. With --use-claude, Claude
rewrites it for readability; the rewrite is kept only if it introduces no number or code that
is not in the source insights, otherwise the template is used.
"""
from __future__ import annotations

import json
import re

import pandas as pd

from .client import complete, phi_allowed

TIER_LABEL = {"active": "Active", "overlap_no_entry": "Overlap, entry rule not met",
              "monitored_two_drugs": "Monitored (both drugs, no overlap)",
              "monitored_one_drug": "Monitored (one drug)", "at_risk": "At risk"}

SYSTEM = (
    "You write short pre-call notes for Scriptology clinical pharmacists from structured rules-engine "
    "findings. Rules: use only facts in the findings; keep every number, date and code exactly as given; "
    "do not add clinical recommendations, diagnoses or drug suggestions that are not in the findings; "
    "never address the patient; plain text, at most 8 short lines, measure label first on each line."
)


def template_note(insights: list[dict], data_confidence: str | None = None) -> str:
    focus, monitored, other = [], [], []
    for i in insights:
        t, m = i["insight_type"], i.get("measure", "")
        if t == "adherence_gap":
            flags = (" OVERDUE" if i.get("overdue") else "") + (" (fast channel)" if i.get("fast_channel") else "")
            focus.append(f"{m}: {i.get('medications', '')}; PDC {i['pdc'] * 100:.1f}%, {i['adr']} gap days left, "
                         f"next fill due {i.get('next_fill_due')}{flags}")
        elif t == "missing_statin":
            what = "diabetes therapy" if m == "SUPD" else f"ASCVD diagnosis ({', '.join(i.get('qualifying_diagnoses', [])[:3])})"
            focus.append(f"{m}: {what}, no qualifying statin fill this year")
        elif t in ("cob_risk", "polyach_overlap"):
            label = TIER_LABEL.get(i.get("tier"), i.get("tier"))
            line = f"{m} {label}: {i.get('overlap_days', 0)} overlap days; {i.get('medications', '')}"
            (monitored if str(i.get("tier", "")).startswith("monitored") else focus).append(line)
        elif t == "physician_prompt_document_exclusion":
            other.append(f"Physician prompt (SUPD): on {i.get('nonstatin_lipid_therapy')} with no statin; ask prescriber "
                         f"to document a statin-intolerance code if applicable ({', '.join(i.get('suggested_exclusion_codes', [])[:4])})")
        elif t == "prior_year_failure":
            other.append(f"Prior-year failures ({i.get('year')}): {', '.join(i.get('measures', []))}")
    lines = []
    if data_confidence in ("LOW_CONFIDENCE", "NO_DATA"):
        lines.append(f"DATA WARNING: Surescripts history {data_confidence.replace('_', ' ').lower()}; confirm fills on the call.")
    if focus:
        lines.append("Counseling focus:")
        lines += [f"- {x}" for x in focus]
    if monitored:
        lines.append("Monitored:")
        lines += [f"- {x}" for x in monitored]
    lines += other
    return "\n".join(lines) if lines else "No current-year findings."


_NUM = re.compile(r"\d+(?:\.\d+)?")


def _safe(rewrite: str, source: str) -> bool:
    allowed = set(_NUM.findall(source))
    return bool(rewrite.strip()) and len(rewrite) <= 1500 and set(_NUM.findall(rewrite)) <= allowed


def build_notes(call_list: pd.DataFrame, insights: list[dict], use_claude: bool = False) -> pd.DataFrame:
    if use_claude and not phi_allowed():
        raise PermissionError("CRE_ALLOW_PHI_TO_LLM is not 'true'; Claude notes need a BAA-covered provider")
    by_pid: dict[str, list[dict]] = {}
    for i in insights:
        by_pid.setdefault(str(i["patient_id"]), []).append(i)
    out = []
    for _, row in call_list.iterrows():
        pid = str(row["patient_id"])
        ins = by_pid.get(pid, [])
        conf = row.get("dataConfidence")
        note, source = template_note(ins, conf), "template"
        if use_claude:
            payload = [{k: v for k, v in i.items() if k not in ("patient_id", "run_id")} for i in ins]
            src_text = json.dumps(payload, default=str) + "\n" + note
            try:
                rewrite = complete(SYSTEM, f"Findings (JSON):\n{json.dumps(payload, default=str)}\n\nDraft note:\n{note}")
                if _safe(rewrite, src_text):
                    note, source = rewrite.strip(), "claude"
                else:
                    source = "template (claude rewrite rejected by fact check)"
            except Exception as exc:  # network or quota: never block the call list
                source = f"template (claude error: {type(exc).__name__})"
        out.append({"patient_id": pid, "rx_id": row.get("rx_id"), "rankScore": row.get("rankScore"),
                    "consReasons": row.get("consReasons"), "note": note, "note_source": source})
    return pd.DataFrame(out)
