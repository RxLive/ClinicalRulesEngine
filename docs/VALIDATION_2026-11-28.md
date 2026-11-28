# Validation against real Domo data, Nov 28, 2026

**Question:** does the CRE engine (profile `domo_parity`) reproduce what Domo computes, on real patients?

**Answer:** yes, for every measure tested. 29 real patients across five measures were reproduced exactly, field by field, once three Domo behaviors that no document recorded were built in. The comparison also found three Domo defects that affect who is called.

## How it was run

- **Source.** Domo connector, read-only. The connector returns at most 100 rows per query, so this is a sample-based patient-level comparison. A full-population run of `cre parity` must run inside the secured environment.
- **Inputs, as Domo saw them.** Each Domo output was compared with engine output built from the same inputs:
  - **MAD, MAC, SPC** (Nov 10 run): run date Nov 10.
  - **MAH, SUPD, COB, Poly-ACH** (Oct 3 run): fills limited to `created_at` before Oct 3, run date Oct 3. `created_at` survived the September database dedupe, which makes as-of reconstruction possible.
- **Two input paths.**
  - Flow 179's qualifying-dispense datasets (fills with GPI and Domo flags).
  - The raw Surescripts table (`sure_scripts_patient_medications_azure_deduped_filtered`), mapped through Domo's own Medispan and ms_gpiStars tables. This exercises the full chain: exact dedupe, NDC to GPI, flags, PY/P2 dedupe, coverage.
- **Data handling.** Minimum necessary only: internal patient ID, fill dates, drug codes, quantities, age, sex, ICD-10 codes. No names, DOBs or contact details. Patient-level rows stayed in the session workspace and are not in this repository or the project.

## Results

| Measure | Patients | Input path | Fields compared | Result |
| --- | --- | --- | --- | --- |
| MAD (D08) | 7 | flow 179 dispenses | fill count, last covered day, days in window, uncovered days, PDC, raw ADR, fail date | 7 of 7 exact |
| COB | 8 | flow 179 dispenses | opioid and BZD fill counts and days supply, overlap days, denominator, numerator | 8 of 8 exact |
| Poly-ACH | 4 | raw Surescripts, end to end | fill count, overlap days, denominator, numerator | 4 of 4 exact |
| SPC | 7 | raw Surescripts statin fills | statin needed, fill count, last covered day, PDC, ADR, fail date | 7 of 7 exact (see defect 2) |
| SUPD | 3 | from the above fills | diabetes fills, statin fills, chase flag | 3 of 3 exact |

The sample covered:
- PY/P2 pairs collapsed at 0, 1, 2 and 3 days apart, and kept at 4 days.
- Fills under 10 days, which are never collapsed.
- Fills with a blank pharmacy ID.
- Combination therapy across several GPIs.
- An excluded product (atropine eye drops).
- Coverage running into 2027.
- Low-dose statins: a rosuvastatin 5 mg half tablet and pravastatin 20 mg.

MAH and MAC run the same code path as MAD and were not sampled separately.

## Domo behaviors found and now built in (parity profile)

1. **Adherence ADR is stored clamped at 0.** In the Nov 10 output no `d08Adr`, `d09Adr` or `d10Adr` value is negative. Flow 177's reason test is `Pdc < 0.9 AND Adr >= 0`, so it passes for patients who have already failed.
2. **SPC ADR is truncated toward zero and not clamped.** −167.8 is stored as −167, and the minimum in the Nov 10 output is −207. The adherence flows round instead: −54.6 is stored as −55.
3. **Fail date** = later of last covered day and run date, plus signed ADR. This matched all 12 patients that have a fail date. For failed patients it is the date the 80% line was crossed.

## Domo defects that change who gets called

| # | Defect | Size (Nov 10 output, all statuses and organizations) | Engine |
| --- | --- | --- | --- |
| 1 | Clamped ADR gives failed patients an adherence reason (and +3 extra-reason points), contrary to the rule logic document | Patients with PDC < 90%, 2+ fills and negative raw ADR: MAD 17,043, MAH 8,463, MAC 20,001. Consistent with the Oct 3 sizing, where 2,260 MAD reasons in the default cohorts compared with 1,387 not-failed targets | Parity reproduces it; `v1_1_agreed` sets `reason_adr: raw` |
| 2 | SPC "statin needed" is decided per non-qualifying fill, not per patient | 129 patients flagged; 36 of them have moderate/high-intensity statin fills, 15 at PDC ≥ 90%. Also produces the 239 duplicate rows (3,911 rows, 3,672 patients) | Decided per patient in every profile |
| 3 | Poly-ACH groups by GPI08, so one drug in two GPI08 groups counts as two anticholinergics | Seen in the sample (promethazine solution + promethazine-DM met the numerator alone); not yet sized | `v1_1_agreed` uses PQA ingredient grouping |

Defect 1 is shown by the formula (D2) and the stored values. The final reason strings could not be read because `Azure.AllMeasure.CY.Stars` is archived. Press Start on it in Domo to confirm directly.

## Still open

- `overlap_through` (COB/Poly-ACH overlap to Dec 31 or to the run date): no sampled patient had supply straddling the run date. Pick a patient whose supply crosses Oct 3 to settle it.
- More flow 179 outputs are archived than reported on Nov 27, including the CY qualifying dispenses for Poly-ACH and SPC. Restart them before the next Domo run, or downstream flows may fail.
- Full-population parity: run `cre parity` on complete extracts in the secured environment.
