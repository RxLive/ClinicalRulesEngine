"""Convert a CSV export of Domo's ms_gpiStars dataset (bfd28742) into the engine's drug reference.

Usage:
    python tools/build_drug_ref_domo.py ms_gpiStars.csv [--out valuesets/generated/drug_ref_domo.csv]

Export from Domo: Data Center > ms_gpiStars > Export > CSV (1,902 rows, drug reference only, no PHI).
Fills must carry a gpi14 column (Medispan NDC->GPI) when the domo_gpi reference is used.
"""
from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

# ms_gpiStars flag -> engine role; COB/ACH roles require incl=1 and excl=0
DIRECT = {
    "inclDispD08": "MAD", "exclPtD08": "MAD_EXCL_PT",
    "inclDispD09": "MAH", "exclDispD09": "MAH_EXCL",
    "inclDispD10": "MAC",
    "supdDm": "SUPD_DM", "supdStatin": "SUPD_STATIN", "supdExclPt": "SUPD_EXCL_PT",
    "spcStatin": "SPC_STATIN", "spcExclPt": "SPC_EXCL_PT",
}
PAIRED = {"COB_OPIOID": ("inclDispCobOpioid", "exclDispCobOpioid"),
          "COB_BZD": ("inclDispCobBzd", "exclDispCobBzd"),
          "ACH": ("inclDispAch", "exclDispAch")}


def flag(row: dict, col: str) -> bool:
    try:
        return float(row.get(col) or 0) >= 1
    except ValueError:
        return False


def strength_mg(name: str) -> str:
    m = re.search(r"([\d.]+)\s*MG(?!\s*/\s*(?:HR|ACTUAT))", name.upper())
    return m.group(1) if m else ""


def convert(src: Path, out: Path) -> int:
    n = 0
    with open(src, newline="", encoding="utf-8-sig") as fh, open(out, "w", newline="") as oh:
        w = csv.writer(oh)
        w.writerow(["drug_key", "key_type", "ingredient", "ingredient_name", "role", "description", "strength_mg", "value_set_subgroup"])
        for row in csv.DictReader(fh):
            gpi14 = (row.get("gpi14") or "").strip()
            name = (row.get("gpi14Name") or "").strip()
            if not gpi14:
                continue
            ingredient_group = gpi14[:8]                       # Domo uses GPI08 as the ingredient
            ingredient_name = re.split(r"\s", name.upper())[0] if name else ingredient_group
            roles = [r for c, r in DIRECT.items() if flag(row, c)]
            roles += [r for r, (i, e) in PAIRED.items() if flag(row, i) and not flag(row, e)]
            for role in roles:
                w.writerow([gpi14, "gpi14", ingredient_group, ingredient_name, role, name, strength_mg(name), ""])
                n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "valuesets" / "generated" / "drug_ref_domo.csv")
    a = ap.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    print(f"{convert(a.src, a.out)} drug-role rows written to {a.out}")


if __name__ == "__main__":
    main()
