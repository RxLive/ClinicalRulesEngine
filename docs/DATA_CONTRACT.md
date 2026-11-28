# Input data contract (phase 1)

All inputs are CSV or Parquet files, one per table, or the same tables read from the AWS read replica (`--source replica`, mapping in READ_REPLICA.md). Extra columns are ignored. Dates are ISO `YYYY-MM-DD`.

## patients (required)

One row per patient, attributes from the most recent consult (today: "Updated Azure Base Population For STARS Query", Domo 099ac0b8).

| Column | Required | Notes |
| --- | --- | --- |
| patient_id | yes | MRL patient ID |
| dob | yes | age is computed per measure (run date or Dec 31) |
| gender | yes | `M`/`F` (SPC age band) |
| patient_status | yes | `active`, `inactive`, ... (SPC evaluates active only; call list is active only) |
| organization, affiliate, office | yes | used for the cohort filter on the call list |
| rx_id | yes | required for the MRL upload |
| ehr_account_number | no | partner reporting |
| stop_status | no | latest consult stop status: `deceased`, `do_not_call`, `opt_out`, `ltc`, `no_longer_eligible` |

## fills (required)

Surescripts medication history (`sure_scripts_patient_medications`), prior year and current year.

| Column | Required | Notes |
| --- | --- | --- |
| patient_id, fill_date, days_supply, quantity | yes | |
| ndc | yes for `pqa_ndc` | 11 digits; dashes removed |
| gpi14 | yes for `domo_gpi` | Medispan GPI14 per NDC (licensed) |
| drug_name | no | shown in notes |
| pharmacy_id, source_type | recommended | PY/P2 double-report removal needs both |
| written_date, fill_number, updated_at | recommended | exact-duplicate removal (Domo flow 239 keys) |

## diagnoses (required)

| Column | Required | Notes |
| --- | --- | --- |
| patient_id | yes | |
| code | yes | ICD-10-CM with dot (`I25.10`). Any date; dates are not used in phase 1 (Nov 13 decision 5) |

Today's source: "Azure Stars Diagnosis Exclusion Table (Full Pop)" (Domo 402de45f), which omits Collaborative Health Systems patients upstream (open item L3).

## data_status (optional)

Surescripts pull outcome per patient (`sure_scripts_patient_file_patients`, or the monthly errors export).

| Column | Notes |
| --- | --- |
| patient_id | |
| last_status | `success` or `failed` |
| last_success_date | date of last successful pull |

Without it, every patient's `dataConfidence` is `UNKNOWN`.

## Value sets (built once per spec year)

| File | Built by | From |
| --- | --- | --- |
| valuesets/generated/drug_ref_pqa.csv | tools/build_valuesets.py | PQA ADH and SUPD YOS2026, COB and Poly YOS2025 workbooks |
| valuesets/generated/dx_valuesets.csv | tools/build_valuesets.py | same PQA workbooks + NCQA HEDIS MY2026 value set directory |
| valuesets/generated/drug_ref_domo.csv | tools/build_drug_ref_domo.py | CSV export of Domo ms_gpiStars (bfd28742) |
| valuesets/domo/dx_valuesets_domo.csv | in repo | Domo-specific code rules recovered Nov 27, 2026 |

`valuesets/generated/` is git-ignored: PQA and NCQA content is licensed and must stay inside the organization's controlled environment.

## Outputs (per run, `runs/<run_id>/`)

| File | Content |
| --- | --- |
| manifest.json | run ID, engine version, profile, rule versions, ruleset hash, input file SHA-256, counts |
| patient_results.csv | one row per patient with any measure activity; Domo `Azure.AllMeasure.CY.Stars` column names where they exist |
| call_list.csv | cohort-filtered, active, ranked outreach list (MRL upload source) |
| insights.jsonl | structured findings (`adherence_gap`, `missing_statin`, `cob_risk`, `polyach_overlap`, `measure_failed`, `prior_year_failure`, `physician_prompt_document_exclusion`) with rule ID and version |
| notes.csv | pharmacist notes (template, or Claude rewrite that passed the fact check) |

`runs/run_index.jsonl` lists every run. Runs are never overwritten.
