"""Render docs/RULE_LIBRARY.md from rules/*.yaml and profiles/*.yaml (run after any rule change)."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
rules = [yaml.safe_load(p.read_text()) for p in sorted((ROOT / "rules").glob("*.yaml"))]
profiles = [yaml.safe_load(p.read_text()) for p in sorted((ROOT / "profiles").glob("*.yaml"))]
L = ["# Rule library index", "", "Generated from rules/*.yaml by tools/render_rule_index.py. Do not edit by hand.", "",
     "| Rule ID | Version | Family | Title | Domo lineage | Next review |", "| --- | --- | --- | --- | --- | --- |"]
for r in rules:
    L.append(f"| {r['rule_id']} | {r['version']} | {r['family']} | {r.get('title', '')} | {'; '.join(r.get('domo_lineage') or [])} | {r['owner'].get('next_review', '')} |")
L += ["", "## Profiles and what each one changes", ""]
for p in profiles:
    L.append(f"### {p['profile_id']} ({p.get('status', '')})")
    L.append("")
    L.append(" ".join(str(p.get("description", "")).split()))
    L.append("")
    for rid, ov in (p.get("overrides") or {}).items():
        for k, v in ov.items():
            L.append(f"- `{rid}.{k}` = `{v}`")
    for item in p.get("open_items") or []:
        L.append(f"- OPEN: {item}")
    L.append("")
L += ["## Known deviations from CMS/PQA/HEDIS (by rule)", ""]
for r in rules:
    for d in r.get("known_deviations") or []:
        L.append(f"- **{r['rule_id']}**: {d}")
(ROOT / "docs" / "RULE_LIBRARY.md").write_text("\n".join(L) + "\n")
print("docs/RULE_LIBRARY.md written")
