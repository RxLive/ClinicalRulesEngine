"""Synthetic fixtures. No real NDCs, patients or licensed value-set content."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cre.config import load_config  # noqa: E402
from cre.engine import run  # noqa: E402
from cre.valuesets import DxValueSets, prepare_drug_ref  # noqa: E402

# drug_key, ingredient, roles, description (strength parsed from description)
DRUGS = [
    ("99999000001", "METFORMIN", ["MAD", "SUPD_DM"], "METFORMIN 500 MG TABLET", 500),
    ("99999000002", "INSULIN-GLARGINE", ["MAD_EXCL_PT", "SUPD_DM"], "INSULIN GLARGINE 100 U/ML", None),
    ("99999000003", "LISINOPRIL", ["MAH"], "LISINOPRIL 10 MG TABLET", 10),
    ("99999000004", "VALSARTAN/SACUBITRIL", ["MAH_EXCL"], "SACUBITRIL 24 MG / VALSARTAN 26 MG TABLET", 24),
    ("99999000005", "ATORVASTATIN", ["MAC", "SPC_STATIN", "SUPD_STATIN"], "ATORVASTATIN 10 MG TABLET", 10),
    ("99999000006", "PITAVASTATIN", ["MAC", "SPC_STATIN", "SUPD_STATIN"], "PITAVASTATIN 1 MG TABLET", 1),
    ("99999000007", "OXYCODONE", ["COB_OPIOID"], "OXYCODONE 5 MG TABLET", 5),
    ("99999000008", "ALPRAZOLAM", ["COB_BZD"], "ALPRAZOLAM 0.5 MG TABLET", 0.5),
    ("99999000009", "OXYBUTYNIN", ["ACH"], "OXYBUTYNIN 5 MG TABLET", 5),
    ("99999000010", "AMITRIPTYLINE", ["ACH"], "AMITRIPTYLINE 25 MG TABLET", 25),
    ("99999000011", "DOXEPIN", ["ACH"], "DOXEPIN 3 MG TABLET", 3),
    ("99999000012", "EVOLOCUMAB", ["LIPID_NONSTATIN"], "EVOLOCUMAB 140 MG/ML", 140),
    ("99999000013", "CLOMIPHENE", ["SUPD_EXCL_PT", "SPC_EXCL_PT"], "CLOMIPHENE 50 MG TABLET", 50),
]
NDC = {d[1]: d[0] for d in DRUGS}

DX = [
    ("ESRD", "N18.6", "exact"), ("CIRRHOSIS", "K74.60", "exact"), ("PCOS", "E28.2", "exact"),
    ("RHABDOMYOLYSIS_MYOPATHY", "G72.0", "exact"), ("RHABDOMYOLYSIS_MYOPATHY", "M62.82", "exact"),
    ("PREGNANCY", "O09.90", "exact"), ("LACTATION", "O92.70", "exact"), ("PREDIABETES", "R73.03", "exact"),
    ("CANCER", "C50.911", "exact"), ("SICKLE_CELL_DISEASE", "D57.1", "exact"), ("PALLIATIVE_CARE", "Z51.5", "exact"),
    ("SEIZURE_DISORDER", "G40.909", "exact"),
    ("DOMO_COB_CANCER_PREFIX", "C", "prefix"), ("DOMO_SICKLE_CELL_PREFIX", "D57", "prefix"),
    ("I25_PREFIX", "I25", "prefix"), ("HEDIS_ASCVD", "I63.9", "exact"), ("HEDIS_ASCVD", "I25.10", "exact"),
    ("HEDIS_IVD", "I25.10", "exact"), ("HEDIS_MI", "I21.9", "exact"), ("HEDIS_OLD_MI", "I25.2", "exact"),
]


@pytest.fixture
def drug_ref():
    rows = [{"drug_key": k, "key_type": "ndc", "ingredient": ing, "ingredient_name": ing, "role": r,
             "description": desc, "strength_mg": s} for k, ing, roles, desc, s in DRUGS for r in roles]
    return prepare_drug_ref(pd.DataFrame(rows))


@pytest.fixture
def dx_sets():
    return DxValueSets.from_frame(pd.DataFrame(DX, columns=["group", "code", "match"]))


def patient(pid, dob="1950-06-01", gender="F", status="active", org="United Healthcare",
            aff="UHC STARs", stop=""):
    return {"patient_id": pid, "dob": dob, "gender": gender, "patient_status": status,
            "organization": org, "affiliate": aff, "office": "", "rx_id": f"RX{pid}", "stop_status": stop}


def fill(pid, drug, d, ds=30, qty=30, src="PY", pharm="PH1"):
    return {"patient_id": pid, "fill_date": d, "days_supply": ds, "quantity": qty, "ndc": NDC[drug],
            "gpi14": NDC[drug], "drug_name": drug.title(), "pharmacy_id": pharm, "source_type": src}


@pytest.fixture
def engine(drug_ref, dx_sets):
    def _run(profile, patients, fills, dx=(), run_date=date(2026, 11, 27), year=2026, data_status=None):
        cfg = load_config(ROOT / "profiles" / f"{profile}.yaml")
        dxdf = pd.DataFrame(list(dx), columns=["patient_id", "code"]) if dx else pd.DataFrame(columns=["patient_id", "code"])
        res = run(cfg, dx_sets, drug_ref, pd.DataFrame(patients), pd.DataFrame(fills), dxdf, run_date, year, data_status)
        res.by_pid = res.patients.set_index("patient_id") if not res.patients.empty else res.patients
        return res
    return _run
