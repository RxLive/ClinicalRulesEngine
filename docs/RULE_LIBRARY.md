# Rule library index

Generated from rules/*.yaml by tools/render_rule_index.py. Do not edit by hand.

| Rule ID | Version | Family | Title | Domo lineage | Next review |
| --- | --- | --- | --- | --- | --- |
| ACH-001 | 1.0.0 | Quality measure (display) / Safety flag | Polypharmacy, concurrent anticholinergic medications in older adults (Poly-ACH) | flow 83 (CY); flow 91 (PY) | 2027-01-15 |
| ADH-MAC-001 | 1.0.0 | Quality measure (Star D10) | Medication adherence, cholesterol (statins) (MAC) | flow 134 (CY); flow 88 (PY) | 2027-01-15 |
| ADH-MAD-001 | 1.0.0 | Quality measure (Star D08) | Medication adherence, diabetes medications (MAD) | flow 181 (CY); flow 86 (PY); flow 177 (reason, rank) | 2027-01-15 |
| ADH-MAH-001 | 1.0.0 | Quality measure (Star D09) | Medication adherence, hypertension (RAS antagonists) (MAH) | flow 135 (CY); flow 87 (PY) | 2027-01-15 |
| COB-001 | 1.0.0 | Quality measure (display) / Safety flag | Concurrent use of opioids and benzodiazepines (COB) | flow 80 (CY); flow 90 (PY) | 2027-01-15 |
| DATA-CONF-001 | 1.0.0 | Data quality | Surescripts data confidence per patient | notes script --ss-errors-file handling (off-platform) | 2027-01-15 |
| DATA-FILLS-001 | 1.0.0 | Data preparation | Pharmacy fill preparation (dedupe, window, drug mapping) | flow 239 (exact dedupe); flow 179 (drug mapping, year split, PY/P2 dedupe) | 2027-01-15 |
| EXCL-DX-001 | 1.0.0 | Quality measure (exclusions) | Diagnosis exclusions by measure | flow 176 (5 outputs); Azure Stars Diagnosis Exclusion Table (402de45f) | 2027-01-15 |
| POP-STARS-001 | 1.0.0 | Quality measure (population) | STARS base population, age and status | Updated Azure Base Population For STARS Query (099ac0b8, manual) | 2027-01-15 |
| PYF-001 | 1.0.0 | Quality measure (context) | Prior-year failures | flow 243 PYFailure (frozen May 8, 2026) | 2027-01-15 |
| SCORE-RANK-001 | 1.0.0 | Risk tier / prioritization | Reasons for consult and STARS rank score | flow 177 expression tile addConsReasonsNotesAndRankScores.CY | 2027-01-15 |
| SPC-001 | 1.0.0 | Quality measure (Star C19 / HEDIS SPC) | Statin therapy for patients with cardiovascular disease (SPC) | flow 97 (CY); flow 99 (PY) | 2027-01-15 |
| SUPD-001 | 1.0.0 | Quality measure (Star D12) | Statin use in persons with diabetes (SUPD) | flow 79 (CY); flow 89 (PY) | 2027-01-15 |
| SUPD-PROMPT-001 | 0.1.0 | Quality measure (Star D12 support) | Non-statin lipid therapy, prompt physician to document statin exclusion |  | 2027-01-15 |

## Profiles and what each one changes

### DEMO-BASELINE-PQA-DRUGS (demo)

DEMO ONLY. Domo parity rules, but drug roles from the PQA value sets instead of the Domo GPI table, so the synthetic demo can run before the ms_gpiStars export is loaded. Do not use for parity testing or outreach.

- `DATA-FILLS-001.drug_reference` = `pqa_ndc`

### DOMO-PARITY-2026-11 (reference)

Reproduces the Domo STARS engine as reverse-engineered on Nov 27, 2026, including known defects, so the new engine can be compared with Domo output patient by patient before any fix is switched on. Every rule runs on its default (Domo) parameters.


### STARS-V1.1-AGREED (draft-pending-clinical-signoff)

Domo parity plus every change agreed with Sarah Yandell and Erika Horstmann on Nov 13, 2026 (and the earlier email thread). Items still open are set to the proposed default and marked OPEN; they must be confirmed before this profile is used for outreach.

- `POP-STARS-001.remove_stop_statuses` = `['deceased', 'do_not_call', 'opt_out']`
- `POP-STARS-001.age_anchor_by_measure` = `{'SUPD-001': 'dec31', 'SPC-001': 'dec31'}`
- `DATA-FILLS-001.fills_start` = `2025-01-01`
- `DATA-FILLS-001.drug_reference` = `pqa_ndc`
- `DATA-FILLS-001.min_days_supply_by_role` = `{'COB_OPIOID': 3, 'COB_BZD': 3}`
- `EXCL-DX-001.valueset_source` = `pqa`
- `EXCL-DX-001.groups_by_measure` = `{'ADH': ['ESRD'], 'SUPD': ['ESRD', 'CIRRHOSIS', 'PCOS', 'RHABDOMYOLYSIS_MYOPATHY', 'PREGNANCY', 'LACTATION'], 'SPC': ['ESRD', 'CIRRHOSIS', 'RHABDOMYOLYSIS_MYOPATHY'], 'COB': ['CANCER', 'SICKLE_CELL_DISEASE', 'PALLIATIVE_CARE'], 'ACH': []}`
- `EXCL-DX-001.spc_exclusion_count_eq_1_bug` = `False`
- `EXCL-DX-001.supd_prediabetes_rule` = `exclude_unless_diabetes`
- `ADH-MAD-001.fast_channel_adr_lt` = `10`
- `ADH-MAD-001.reason_adr` = `raw`
- `ADH-MAH-001.fast_channel_adr_lt` = `10`
- `ADH-MAH-001.sacval_rule` = `cms_timeline`
- `ADH-MAH-001.reason_adr` = `raw`
- `ADH-MAC-001.fast_channel_adr_lt` = `10`
- `ADH-MAC-001.reason_adr` = `raw`
- `SPC-001.population` = `hedis_ascvd`
- `SPC-001.adherence_reason` = `False`
- `SPC-001.statin_min_daily_mg` = `{'ATORVASTATIN': 10, 'ROSUVASTATIN': 5, 'SIMVASTATIN': 20, 'PRAVASTATIN': 40, 'LOVASTATIN': 40, 'FLUVASTATIN': 80, 'PITAVASTATIN': 2}`
- `SUPD-PROMPT-001.enabled` = `True`
- `COB-001.tiers` = `{'enabled': True, 'reason_tiers': ['active', 'overlap_no_entry'], 'points': {'active': 3, 'overlap_no_entry': 2, 'monitored_two_drugs': 2, 'monitored_one_drug': 1}, 'late_overlap_bonus': {'min_days': 21, 'max_days': 29, 'points': 1}}`
- `ACH-001.doxepin_max_excluded_daily_mg` = `6`
- `ACH-001.tiers` = `{'enabled': True, 'reason_tiers': ['active', 'overlap_no_entry'], 'points': {'active': 3, 'overlap_no_entry': 2, 'monitored_two_drugs': 2, 'monitored_one_drug': 1}, 'late_overlap_bonus': {'min_days': 21, 'max_days': 29, 'points': 1}}`
- `PYF-001.include_spc` = `True`
- OPEN: Q2 in-between group tier and Q3 point values (proposed values used)
- OPEN: Q6 faster channel owner
- OPEN: Q8 scope of the 2-day rule (applied to overlap math and labels)
- OPEN: Q9 SPC sex rule and MI codes (MI codes not included)
- OPEN: Q10 physician-prompt delivery
- OPEN: L1 which PY/P2 dedupe rule is intended (Domo split kept)
- OPEN: Hospice source (none)
- OPEN: Adherence points basis: Domo awards 8 points when PDC < 90% and not failed even without a reason (ADR < 0); switch SCORE-RANK-001 adherence_points_basis to reasons?
- OPEN: Tiered COB/Poly-ACH give a reason when overlap >= 30 but the numerator is not met (Domo gives none); confirm
- OPEN: Poly-CNS rebuild (not in phase 1)

## Known deviations from CMS/PQA/HEDIS (by rule)

- **ACH-001**: Seizure exclusion applied (PQA applies it to Poly-CNS only).
- **ACH-001**: Low-dose doxepin counted.
- **ACH-001**: Combination products counted as one ingredient group.
- **ACH-001**: Ingredient = GPI08, so the same drug in two GPI08 groups counts as two anticholinergics (real case Nov 28: promethazine solution 41400020 and promethazine-DM syrup 43995702 met the numerator alone). PQA ingredient grouping (v1.1 drug reference) fixes this.
- **ADH-MAD-001**: Domo clamps ADR at 0, so failed patients (raw ADR < 0, 2+ fills) still get the adherence reason (Nov 10 output: 17,043 MAD / 8,463 MAH / 20,001 MAC across all statuses). Fixed in v1.1 (reason_adr: raw).
- **ADH-MAD-001**: Treatment period ends at run date, no 91-day minimum, no IP/SNF adjustment, no enrollment check.
- **ADH-MAD-001**: Overlap shifted within one drug key only (CMS: by generic ingredient).
- **ADH-MAH-001**: Domo clamps ADR at 0, so failed patients (raw ADR < 0, 2+ fills) still get the adherence reason (Nov 10 output: 17,043 MAD / 8,463 MAH / 20,001 MAC across all statuses). Fixed in v1.1 (reason_adr: raw).
- **ADH-MAH-001**: Sacubitril/valsartan patients kept (40 wrongly targeted per Nov 13). Fixed in v1.1.
- **ADH-MAH-001**: Sparsentan counted as RAS antagonist in the Domo GPI table.
- **COB-001**: Buprenorphine pain products missing; sublingual sufentanil included (Domo GPI table). PQA drug reference fixes both.
- **COB-001**: Entry rule not required before reason.
- **COB-001**: No minimum days supply (2-day rule agreed Nov 13).
- **DATA-FILLS-001**: Verified on real fills Nov 28: keep_p2_3d collapses PY/P2 pairs 0 to 3 days apart and keeps pairs 4 days apart; fills under 10 days are never collapsed; a blank pharmacy ID prevents a match.
- **DATA-FILLS-001**: Two different PY/P2 rules (open question L1, unresolved).
- **DATA-FILLS-001**: All Surescripts fills counted regardless of payer (CMS counts plan-paid Part D claims).
- **EXCL-DX-001**: COB matches any code starting 'C' (43 patients excluded via non-ICD entries such as CODER).
- **EXCL-DX-001**: Seizure exclusion applied to Poly-ACH (PQA: Poly-CNS only).
- **EXCL-DX-001**: SUPD missing pregnancy, lactation, prediabetes.
- **EXCL-DX-001**: SPC keeps patients with 2+ exclusion codes.
- **EXCL-DX-001**: Collaborative Health Systems diagnoses not loaded upstream (L3).
- **POP-STARS-001**: Age on run date for SUPD/SPC (spec: Dec 31). Fixed in profile v1.1.
- **POP-STARS-001**: Deceased / do-not-call / opt-out kept. Fixed in profile v1.1.
- **POP-STARS-001**: No hospice exclusion (no data source). Open.
- **PYF-001**: Domo output frozen since May 8, 2026; this engine recomputes every run.
- **SCORE-RANK-001**: Domo awards adherence points when PDC < 90% and the measure is not failed, even when ADR < 0 and no reason is given (e.g. a single early fill). Kept for parity; 'reasons' basis ties points to reasons.
- **SPC-001**: Population is any I25 code (HEDIS: ASCVD/IVD lists plus events).
- **SPC-001**: Patients with 2+ exclusion codes kept (47 per Nov 13).
- **SPC-001**: Pitavastatin 1 mg accepted as moderate intensity.
- **SPC-001**: Domo decides 'statin needed' per non-qualifying fill, not per patient: a patient with one low-intensity fill and later moderate/high-intensity fills gets both a statin-gap row and an adherence row. Nov 10: 36 of 129 'statin needed' patients had qualifying statins (15 at PDC >= 90%); 239 duplicate rows. The engine decides per patient in every profile, so parity runs will show these as expected mismatches.
- **SPC-001**: SPC ADR is truncated toward zero and not clamped (adherence flows round and clamp). Verified Nov 28.
- **SUPD-001**: No 90-day start rule (first diabetes fill at least 90 days before year end).
- **SUPD-001**: No hospice, pregnancy, lactation, prediabetes exclusions in Domo.
- **SUPD-PROMPT-001**: New rule; not in Domo. Requires PQA drug reference (bempedoic/PCSK9 absent from ms_gpiStars).
