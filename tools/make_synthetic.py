"""Generate a seeded synthetic STARS population (fake patients, real PQA NDCs) for demos and load tests.

Usage: python tools/make_synthetic.py --n 20000 --out synthetic/
Requires valuesets/generated/drug_ref_pqa.csv. Output contains no real patient data.
"""
from __future__ import annotations

import argparse
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
WANT = {  # ingredient -> (role, preferred strength mg, days supply options)
    "METFORMIN": ("MAD", 500, [30, 90]), "INSULIN-GLARGINE": ("MAD_EXCL_PT", None, [30]),
    "LISINOPRIL": ("MAH", 10, [30, 90]), "LOSARTAN": ("MAH", 50, [30, 90]),
    "VALSARTAN/SACUBITRIL": ("MAH_EXCL", None, [30]),
    "ATORVASTATIN": ("MAC", 20, [30, 90]), "ROSUVASTATIN": ("MAC", 10, [30, 90]), "PITAVASTATIN": ("MAC", 1, [30]),
    "OXYCODONE": ("COB_OPIOID", 5, [2, 5, 10, 30]), "HYDROCODONE": ("COB_OPIOID", None, [3, 10, 30]),
    "BUPRENORPHINE": ("COB_OPIOID", None, [28]),
    "ALPRAZOLAM": ("COB_BZD", 0.5, [2, 15, 30]), "LORAZEPAM": ("COB_BZD", 1, [10, 30]),
    "OXYBUTYNIN": ("ACH", 5, [30]), "AMITRIPTYLINE": ("ACH", 25, [30]), "DOXEPIN": ("ACH", 3, [30]),
    "EVOLOCUMAB": ("LIPID_NONSTATIN", None, [28]),
}


def pick_ndcs(ref: pd.DataFrame) -> dict[str, tuple[str, str]]:
    out = {}
    for ing, (role, strength, _) in WANT.items():
        cand = ref[(ref["ingredient"] == ing) & (ref["role"] == role)]
        if strength is not None:
            s = cand[pd.to_numeric(cand["strength_mg"], errors="coerce") == strength]
            cand = s if not s.empty else cand
        if ing == "BUPRENORPHINE":
            cand = cand[cand["description"].str.contains("PATCH", na=False)]
        if cand.empty:
            raise SystemExit(f"No NDC for {ing}")
        r = cand.iloc[0]
        out[ing] = (r["drug_key"], r["description"])
    return out


def series(rng, pid, ing, ndc, desc, start: date, end: date, ds_opts, adherence: float, n_max=14):
    rows, d = [], start
    ds = rng.choice(ds_opts)
    for _ in range(n_max):
        if d > end:
            break
        rows.append({"patient_id": pid, "fill_date": d.isoformat(), "days_supply": ds, "quantity": ds,
                     "ndc": ndc, "gpi14": ndc, "drug_name": desc.title(), "pharmacy_id": f"PH{rng.randint(1, 40)}",
                     "source_type": "PY"})
        late = 0 if rng.random() < adherence else rng.randint(5, 45)
        d = d + timedelta(days=ds + late - rng.randint(0, 3))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--run-date", default="2026-11-27")
    ap.add_argument("--out", type=Path, default=ROOT / "synthetic")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    ref = pd.read_csv(ROOT / "valuesets" / "generated" / "drug_ref_pqa.csv", dtype=str)
    ndcs = pick_ndcs(ref)
    run_date = date.fromisoformat(a.run_date)
    pats, fills, dx, status = [], [], [], []
    cohorts = [("United Healthcare", "UHC STARs", 0.6), ("Collaborative Health Systems", "Aetna Medicare Advantage", 0.1),
               ("SCAN", "SCAN General", 0.3)]
    for i in range(a.n):
        pid = str(100000 + i)
        age = rng.randint(30, 92)
        org, aff = rng.choices([(o, f) for o, f, _ in cohorts], [w for *_, w in cohorts])[0]
        pats.append({"patient_id": pid, "dob": date(2026 - age, rng.randint(1, 12), rng.randint(1, 28)).isoformat(),
                     "gender": rng.choice("MF"), "patient_status": "active" if rng.random() < 0.9 else "inactive",
                     "organization": org, "affiliate": aff, "office": "", "rx_id": f"RX{pid}",
                     "stop_status": rng.choices(["", "deceased", "do_not_call", "opt_out", "ltc"], [96, 0.5, 1, 1, 1.5])[0]})
        adh = rng.uniform(0.55, 1.0)
        for year in (2025, 2026):
            start, end = date(year, rng.randint(1, 3), rng.randint(1, 28)), min(date(year, 12, 31), run_date)
            if rng.random() < 0.30:
                fills += series(rng, pid, "METFORMIN", *ndcs["METFORMIN"], start, end, [30, 90], adh)
                dx.append((pid, "E11.9"))
                if rng.random() < 0.15:
                    fills += series(rng, pid, "INSULIN-GLARGINE", *ndcs["INSULIN-GLARGINE"], start, end, [30], adh, 3)
            if rng.random() < 0.45:
                ing = rng.choice(["LISINOPRIL", "LOSARTAN"])
                fills += series(rng, pid, ing, *ndcs[ing], start, end, [30, 90], adh)
                if rng.random() < 0.04:
                    fills += series(rng, pid, "VALSARTAN/SACUBITRIL", *ndcs["VALSARTAN/SACUBITRIL"],
                                    start + timedelta(days=60), end, [30], adh, 4)
            if rng.random() < 0.40:
                ing = rng.choices(["ATORVASTATIN", "ROSUVASTATIN", "PITAVASTATIN"], [60, 35, 5])[0]
                fills += series(rng, pid, ing, *ndcs[ing], start, end, [30, 90], adh)
            if rng.random() < 0.03:
                fills += series(rng, pid, "EVOLOCUMAB", *ndcs["EVOLOCUMAB"], start, end, [28], adh, 6)
            if rng.random() < 0.10:
                op = rng.choice(["OXYCODONE", "HYDROCODONE", "BUPRENORPHINE"])
                s2 = date(year, rng.randint(1, 11), rng.randint(1, 28))
                fills += series(rng, pid, op, *ndcs[op], s2, end, WANT[op][2], 0.5, rng.randint(1, 4))
                if rng.random() < 0.4:
                    bz = rng.choice(["ALPRAZOLAM", "LORAZEPAM"])
                    fills += series(rng, pid, bz, *ndcs[bz], s2 + timedelta(days=rng.randint(-20, 20)), end, WANT[bz][2], 0.5, rng.randint(1, 4))
            if age >= 65 and rng.random() < 0.12:
                a1, a2 = rng.sample(["OXYBUTYNIN", "AMITRIPTYLINE", "DOXEPIN"], 2)
                s3 = date(year, rng.randint(1, 10), rng.randint(1, 28))
                fills += series(rng, pid, a1, *ndcs[a1], s3, end, [30], 0.7, rng.randint(1, 5))
                if rng.random() < 0.5:
                    fills += series(rng, pid, a2, *ndcs[a2], s3 + timedelta(days=rng.randint(0, 40)), end, [30], 0.7, rng.randint(1, 4))
        for code, p in [("I25.10", 0.06), ("I63.9", 0.03), ("N18.6", 0.02), ("R73.03", 0.05), ("C50.911", 0.03),
                        ("G40.909", 0.02), ("CODER", 0.005), ("K74.60", 0.01), ("O09.90", 0.002)]:
            if rng.random() < p:
                dx.append((pid, code))
        r = rng.random()
        status.append({"patient_id": pid, "last_status": "failed" if r < 0.05 else "success",
                       "last_success_date": (run_date - timedelta(days=rng.choice([5, 20, 40, 90]))).isoformat()})
    f = pd.DataFrame(fills)
    dup = f.sample(frac=0.04, random_state=a.seed).copy()          # PY/P2 double reporting
    dup["source_type"] = "P2"
    dup["fill_date"] = (pd.to_datetime(dup["fill_date"]) + pd.to_timedelta([rng.randint(0, 2) for _ in range(len(dup))], unit="D")).dt.date.astype(str)
    f = pd.concat([f, dup], ignore_index=True)
    a.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(pats).to_csv(a.out / "patients.csv", index=False)
    f.to_csv(a.out / "fills.csv", index=False)
    pd.DataFrame(dx, columns=["patient_id", "code"]).to_csv(a.out / "diagnoses.csv", index=False)
    pd.DataFrame(status).to_csv(a.out / "data_status.csv", index=False)
    print(f"{len(pats)} patients, {len(f)} fills, {len(dx)} diagnoses -> {a.out}")


if __name__ == "__main__":
    main()
