# Reading from the AWS read replica

The engine reads the four input tables straight from the RxLive MySQL/MariaDB read replica. SQL lives in `sql/mysql/`, one file per table. The queries are portable: they run on MySQL 8 / MariaDB 10.4+ and on SQLite, so `tests/test_replica.py` runs them unchanged against a synthetic copy of the schema.

```bash
pip install -e ".[replica]"
export CRE_DB_SECRET_ID=arn:aws:secretsmanager:...:secret:cre/replica-readonly
cre extract --out extracts/2026-11-28 --run-date 2026-11-28 --year 2026      # snapshot to Parquet (optional)
cre run --source replica --profile v1_1_agreed --run-date 2026-11-28 --year 2026
cre run --source replica --profile domo_parity --ndc-gpi-map <licensed ndc_gpi.csv> --run-date 2026-11-28 --year 2026
```

## Table mapping

| Contract table | Replica source | Rule it reproduces |
| --- | --- | --- |
| patients | `consultations` (highest non-deleted consult ID per patient) + `patient_info` + `organizations` + `organization_affiliates` + `organization_offices` | Domo base population query 099ac0b8 |
| fills | `sure_scripts_patient_medications`, `last_fill_date` from Jan 1 of the prior year to the run date | Domo flows 239/179 input (`stars.MY26.medDisp`) |
| diagnoses | `fhir_patient_condition` + `fhir_codeable_concepts` (`resourceable_type = 3`, `type = 'code_icd10'`) | Domo 402de45f |
| data_status | `sure_scripts_patient_file_patients`, latest pull per patient | DATA-CONF-001 |

Column notes:
- `fill_date` = `last_fill_date`, the field Domo filters on (investigation log D7).
- `source_type` = `source_qualifier` (PY = PBM/payer claim, P2 = pharmacy dispensing record). `pharmacy_id` = `pharmacy_ncpdpid`.
- `ndc` is set only when `drug_product_code_qualifier = 'ND'`; other codes are kept in `drug_product_code` and never treated as NDCs.
- Stop status comes from the latest consult's `current_status_id`: 277 deceased, 271 do-not-call, 285 opt-out, 291 LTC, 283/292/293 no longer eligible.

## Open items for engineering (marked `TODO(eng)` in the SQL)

1. **gender**: confirm the column on `patient_info` (SPC age bands need it).
2. **rx_id**: confirm where the patient-level MRL ID lives. The query uses `organizations.rx_id` as a placeholder.
3. **Surescripts success**: confirm that "response received, no Surescripts error" matches the monthly errors export.
4. **Separate Surescripts database**: Laravel has a `surescript_connection`. If those tables are in another schema on the replica, set `CRE_SURESCRIPTS_DB_*`; fills and data_status then use that connection. If they are in a different database from `consultations`, the population CTE in `fills.sql` must be replaced by a patient-ID list.
5. **Excluded organizations**: Domo hard-codes about 45 organization IDs plus patient 89. Pass them with `--exclude-orgs` until the list is agreed and moved into the POP-STARS-001 rule.
6. **NDC → GPI14**: the replica has no Medispan data. The `domo_parity` profile (GPI drug keys) needs a licensed crosswalk via `--ndc-gpi-map`. The `v1_1_agreed` profile uses PQA NDC value sets and does not.
7. **Diagnosis soft deletes**: Domo keeps soft-deleted conditions. The engine drops them by default; use `--dx-include-deleted` for strict parity runs.
8. **Indexes and load**: `fhir_codeable_concepts` has about 1.5 billion rows. The diagnosis query is driven from the population and uses the `(resourceable_type, resourceable_id)` index. Check the plan with `EXPLAIN` on the replica and set `CRE_DB_STATEMENT_TIMEOUT_S`.

## Safety

- Use a dedicated database user with `SELECT` grants only on the tables above.
- Every statement passes `assert_read_only` (single SELECT/WITH, no write or locking keywords), and MySQL sessions start with `SET SESSION TRANSACTION READ ONLY`.
- Credentials come from Secrets Manager or the environment, never from the repo. TLS uses the RDS CA bundle (`CRE_DB_SSL_CA`, set in the Docker image).
- Pulled data is PHI. Extracts and runs are written only to the secured environment (the `runs/` and `extracts/` folders are git-ignored; in AWS they go to an encrypted S3 bucket).
