"""Claude drafts a rule (new or changed) in the Section 4 template for pharmacist review.

Drafts land in drafts/ with status: proposed. Nothing is merged into rules/ automatically;
a pharmacist reviews the draft, the tests are added, and the change goes through code review.
No patient data is sent.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import yaml

from ..config import REQUIRED_TEMPLATE_FIELDS, ROOT, load_rules
from .client import complete

SYSTEM = (
    "You are a senior clinical pharmacist and clinical informaticist maintaining Scriptology Health's "
    "STARS rules library. Draft exactly one rule as a YAML document using the same fields as the example. "
    "Cite the regulatory or clinical source for every threshold and say plainly when something is a "
    "clinical judgment call rather than a sourced standard. Add a `change_summary` field (what changed "
    "from the prior version and why), a `status: proposed` field, and a `tests` list of synthetic patient "
    "cases (inputs and expected result) that a developer can turn into unit tests. Flag data feasibility "
    "risks. Output only the YAML document."
)


def _context(request: str) -> str:
    rules = load_rules()
    example = (ROOT / "rules" / "COB-001.yaml").read_text()
    words = {w.upper() for w in re.findall(r"[A-Za-z]{3,}", request)}
    related = [rid for rid, d in rules.items()
               if words & set(re.findall(r"[A-Z]{3,}", (d.get("title", "") + " " + rid).upper()))]
    related_docs = "\n---\n".join(yaml.safe_dump(rules[r], sort_keys=False) for r in related[:3])
    return (f"Existing rule IDs: {', '.join(sorted(rules))}\n\nExample rule (format to follow):\n{example}\n\n"
            f"Related existing rules:\n{related_docs or '(none matched)'}\n\nChange request:\n{request}")


def draft_rule(request: str, out_dir: Path, client=None) -> Path:
    text = complete(SYSTEM, _context(request), max_tokens=4000, client=client)
    text = re.sub(r"^```(?:yaml)?\s*|\s*```$", "", text.strip())
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    try:
        doc = yaml.safe_load(text)
        missing = [f for f in REQUIRED_TEMPLATE_FIELDS if f not in doc]
        if missing:
            raise ValueError(f"missing fields {missing}")
        doc["status"] = "proposed"
        path = out_dir / f"{doc['rule_id']}_{stamp}.yaml"
        path.write_text(yaml.safe_dump(doc, sort_keys=False))
    except Exception as exc:
        path = out_dir / f"invalid_draft_{stamp}.txt"
        path.write_text(f"# Draft failed validation: {exc}\n{text}")
    return path
