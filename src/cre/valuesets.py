"""Drug reference and diagnosis value sets."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .config import ROOT

GENERATED = ROOT / "valuesets" / "generated"
DOMO_DIR = ROOT / "valuesets" / "domo"
DIABETES_PREFIXES = ("E08", "E09", "E10", "E11", "E13")


def _norm_code(c: str) -> str:
    return str(c).strip().upper()


@dataclass
class DxValueSets:
    exact: dict[str, set[str]]
    prefix: dict[str, tuple[str, ...]]

    @classmethod
    def from_frame(cls, df: pd.DataFrame) -> DxValueSets:
        exact: dict[str, set[str]] = {}
        prefix: dict[str, list[str]] = {}
        for g, code, match in df[["group", "code", "match"]].itertuples(index=False):
            if str(match).strip() == "prefix":
                prefix.setdefault(g, []).append(_norm_code(code))
            else:
                exact.setdefault(g, set()).add(_norm_code(code))
        return cls(exact, {g: tuple(v) for g, v in prefix.items()})

    def groups(self) -> set[str]:
        return set(self.exact) | set(self.prefix)

    def matching_codes(self, codes: set[str], groups: list[str]) -> set[str]:
        """Codes from `codes` that fall in any of `groups`."""
        hits: set[str] = set()
        for g in groups:
            if g not in self.exact and g not in self.prefix:
                raise KeyError(f"Diagnosis value set group {g} is not loaded")
            hits |= codes & self.exact.get(g, set())
            pre = self.prefix.get(g)
            if pre:
                hits |= {c for c in codes if c.startswith(pre)}
        return hits


def load_dx(source: str, generated: Path = GENERATED, domo_dir: Path = DOMO_DIR) -> DxValueSets:
    """source=pqa: PQA + HEDIS groups. source=domo: same, with Domo-specific groups overlaid."""
    path = generated / "dx_valuesets.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run tools/build_valuesets.py first")
    df = pd.read_csv(path, dtype=str)
    if source == "domo":
        domo = pd.read_csv(domo_dir / "dx_valuesets_domo.csv", dtype=str)
        df = pd.concat([df[~df["group"].isin(domo["group"].unique())], domo], ignore_index=True)
    elif source != "pqa":
        raise ValueError(f"Unknown valueset_source {source}")
    return DxValueSets.from_frame(df)


def load_drug_ref(kind: str, generated: Path = GENERATED) -> pd.DataFrame:
    name = {"pqa_ndc": "drug_ref_pqa.csv", "domo_gpi": "drug_ref_domo.csv"}[kind]
    path = generated / name
    if not path.exists():
        hint = "tools/build_valuesets.py" if kind == "pqa_ndc" else "tools/build_drug_ref_domo.py with an ms_gpiStars export"
        raise FileNotFoundError(f"{path} missing; run {hint}")
    return prepare_drug_ref(pd.read_csv(path, dtype=str))


def prepare_drug_ref(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["drug_key"] = df["drug_key"].str.strip()
    if "ingredient_name" not in df:
        df["ingredient_name"] = df["ingredient"]
    df["strength_mg"] = pd.to_numeric(df.get("strength_mg"), errors="coerce")
    desc = df.get("description", pd.Series("", index=df.index)).fillna("")
    # products that differ only by package share a description; used as the early-refill shift key
    df["product_key"] = desc.str.replace(r"\s*\[.*?\]\s*", " ", regex=True).str.strip().str.upper()
    df.loc[df["product_key"] == "", "product_key"] = df["drug_key"]
    return df
