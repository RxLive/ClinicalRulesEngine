"""Build engine value sets from the licensed PQA and NCQA HEDIS workbooks.

Usage:
    python tools/build_valuesets.py --pqa-dir <folder with PQA xlsx> --hedis <HEDIS VSD xlsx> [--out valuesets/generated]

Outputs (valuesets/generated/, git-ignored because the content is PQA/NCQA licensed):
    drug_ref_pqa.csv   one row per (NDC, ingredient, role) with parsed strength
    dx_valuesets.csv   one row per (group, code); PQA ICD-10 sets and HEDIS SPC sets

The PQA workbooks state that use is subject to PQA licensing terms; keep generated files
inside the organization's controlled environment.
"""
from __future__ import annotations

import argparse
import csv
import glob
import re
from pathlib import Path

import openpyxl

# (workbook pattern, sheet) -> roles assigned to every NDC on that sheet
PQA_DRUG_SHEETS: list[tuple[str, str, list[str]]] = [
    ("*ADH*", "NDC Diabetes", ["MAD"]),
    ("*ADH*", "NDC Insulins", ["MAD_EXCL_PT"]),
    ("*ADH*", "NDC RASA", ["MAH"]),
    ("*ADH*", "NDC Sacubitril_Valsartan", ["MAH_EXCL"]),
    ("*ADH*", "NDC Statins", ["MAC", "SPC_STATIN"]),
    ("*SUPD*", "NDC Antidiabetics", ["SUPD_DM"]),
    ("*SUPD*", "NDC Statins", ["SUPD_STATIN"]),
    ("*SUPD*", "NDC Fertility", ["SUPD_EXCL_PT", "SPC_EXCL_PT"]),
    ("*SUPD*", "NDC Bempedoic Acid", ["LIPID_NONSTATIN"]),
    ("*SUPD*", "NDC PCSK9 Inhibitor", ["LIPID_NONSTATIN"]),
    ("*COB*", "NDC Opioids", ["COB_OPIOID"]),
    ("*COB*", "NDC Benzodiazepines", ["COB_BZD"]),
    ("*Poly*", "NDC Anticholinergics", ["ACH"]),
]
PQA_DX_WORKBOOKS = ["*ADH*", "*SUPD*", "*COB*", "*Poly*"]
HEDIS_GROUPS = {"ASCVD": "HEDIS_ASCVD", "IVD": "HEDIS_IVD", "MI": "HEDIS_MI",
                "Old Myocardial Infarction": "HEDIS_OLD_MI"}

_STRENGTH_UNIT = r"([\d.]+)\s*MG(?!\s*/\s*(?:HR|H\b|ACTUAT|DOSE|SPRAY))"


def clean(v) -> str:
    return "" if v is None else str(v).strip()


def parse_strength_mg(description: str, ingredient: str) -> str:
    """Strength in mg (per unit; mg/mL counts per mL) for the named ingredient, '' if unknown."""
    desc = description.upper()
    names = [ingredient.upper()]
    # value_set_item spellings that differ from the description (e.g. VALSARTAN/SACUBITRIL)
    names += [p for p in re.split(r"[/\- ]", ingredient.upper()) if len(p) > 3]
    for name in names:
        m = re.search(re.escape(name) + r"[A-Z ,()\-]*?\s" + _STRENGTH_UNIT, desc)
        if m:
            return m.group(1)
    # single-ingredient products: first strength in the description
    if desc.count(" MG") == 1 or "/" not in desc.split(" MG")[0]:
        m = re.search(_STRENGTH_UNIT, desc)
        if m:
            return m.group(1)
    return ""


def find_one(folder: Path, pattern: str) -> Path:
    hits = sorted(glob.glob(str(folder / pattern)))
    if not hits:
        raise SystemExit(f"No workbook matching {pattern} in {folder}")
    return Path(hits[0])


def build_drugs(pqa_dir: Path, out: Path) -> int:
    rows = 0
    with open(out / "drug_ref_pqa.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["drug_key", "key_type", "ingredient", "ingredient_name", "role", "description", "strength_mg", "value_set_subgroup"])
        seen: set[tuple] = set()
        for pattern, sheet, roles in PQA_DRUG_SHEETS:
            ws = openpyxl.load_workbook(find_one(pqa_dir, pattern), read_only=True)[sheet]
            header = [clean(c) for c in next(ws.iter_rows(max_row=1, values_only=True))]
            idx = {h: i for i, h in enumerate(header)}
            for r in ws.iter_rows(min_row=2, values_only=True):
                code = clean(r[idx["code"]])
                if not code:
                    continue
                ingredient = clean(r[idx["value_set_item"]])
                desc = clean(r[idx["description"]])
                strength = parse_strength_mg(desc, ingredient)
                for role in roles:
                    key = (code, ingredient, role)
                    if key in seen:
                        continue
                    seen.add(key)
                    w.writerow([code, "ndc", ingredient, ingredient, role, desc, strength, clean(r[idx["value_set_subgroup"]])])
                    rows += 1
    return rows


def build_dx(pqa_dir: Path, hedis: Path | None, out: Path) -> int:
    rows = 0
    seen: set[tuple] = set()
    with open(out / "dx_valuesets.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["group", "code", "match", "source", "description"])
        for pattern in PQA_DX_WORKBOOKS:
            path = find_one(pqa_dir, pattern)
            ws = openpyxl.load_workbook(path, read_only=True)["ICD-10 Value Sets"]
            for r in ws.iter_rows(min_row=2, values_only=True):
                group, code = clean(r[0]), clean(r[4])
                if not group or not code or (group, code) in seen:
                    continue
                seen.add((group, code))
                w.writerow([group, code, "exact", f"PQA {path.name.split('_Value')[0]}", clean(r[5])])
                rows += 1
        if hedis:
            ws = openpyxl.load_workbook(hedis, read_only=True)["Value Sets to Codes"]
            for r in ws.iter_rows(min_row=2, values_only=True):
                vs, code, system = clean(r[0]), clean(r[2]), clean(r[4])
                if vs in HEDIS_GROUPS and system == "ICD10CM":
                    group = HEDIS_GROUPS[vs]
                    if (group, code) in seen:
                        continue
                    seen.add((group, code))
                    w.writerow([group, code, "exact", "NCQA HEDIS MY2026 public comment VSD", clean(r[3])])
                    rows += 1
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pqa-dir", required=True, type=Path)
    ap.add_argument("--hedis", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "valuesets" / "generated")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    print(f"drug_ref_pqa.csv: {build_drugs(a.pqa_dir, a.out)} rows")
    print(f"dx_valuesets.csv: {build_dx(a.pqa_dir, a.hedis, a.out)} rows")


if __name__ == "__main__":
    main()
