# Scriptology Clinical Rules Engine: phase 1 (STARS)

Python 3.11+, pandas, SQLAlchemy and Docker, reading the RxLive AWS read replica. A deterministic rules engine that replaces the Domo STARS stratification chain (flows 239, 176, 179, the 14 step-02 flows, 177 and the off-platform notes script). Its rules live as versioned YAML in the project's rule template, and every behavior is covered by tests.

- **Domo parity first.** `profiles/domo_parity.yaml` reproduces Domo as reverse-engineered on Nov 27, 2026, defects included, so output can be compared with Domo patient by patient before anything changes.
- **Fixes are switches.** `profiles/v1_1_agreed.yaml` turns on every change agreed on Nov 13, 2026. Each override cites its decision, and open questions are listed in the profile.
- **Claude assists and never decides.** Claude writes pharmacist notes from structured findings, with a fact check and template fallback, and drafts rule changes for pharmacist review. Inclusion, exclusion and ranking are plain code. One setting switches between the Anthropic API and AWS Bedrock.

## Quick start

```bash
pip install -e ".[replica,claude,dev]"
python tools/build_valuesets.py --pqa-dir <folder with the 4 PQA xlsx> --hedis <2025-HEDIS-Public-Comment-VSD.xlsx>
python tools/build_drug_ref_domo.py <ms_gpiStars export.csv>          # needed for the parity profile
ruff check . && pytest                                                 # 45 tests, synthetic data only

# synthetic demo (fake patients, real PQA NDCs)
python tools/make_synthetic.py --n 20000 --out synthetic
cre run --profile v1_1_agreed --patients synthetic/patients.csv --fills synthetic/fills.csv \
        --dx synthetic/diagnoses.csv --data-status synthetic/data_status.csv --run-date 2026-11-27 --year 2026
cre impact --base demo_baseline_pqa_drugs --new v1_1_agreed  --patients ... --fills ... --dx ... --run-date 2026-11-27 --year 2026
cre notes --run runs/<run_id>

# real data: read-only from the AWS read replica (see docs/READ_REPLICA.md)
export CRE_DB_SECRET_ID=<Secrets Manager ARN>
cre run --source replica --profile v1_1_agreed --run-date 2026-11-28 --year 2026
```

Docker: `docker build -t cre . && docker run --rm --env-file .env cre run --source replica ...`

## Commands

| Command | What it does |
| --- | --- |
| `cre run` | `--source files` (CSV/Parquet) or `--source replica` (AWS read replica). Runs a profile and writes an append-only run folder: manifest (rule versions, input hashes), patient results, call list, insights |
| `cre extract` | Snapshots the replica inputs to Parquet with content fingerprints, for audit and reproducible reruns |
| `cre impact` | Runs two profiles on the same inputs and counts, per reason and tier, who enters or leaves. This replaces hand-sized queries like the Nov 13 counts |
| `cre parity` | Compares engine output with a Domo `Azure.AllMeasure.CY.Stars` export, column by column, with tolerances |
| `cre notes` | Writes pharmacist notes for the call list (`--use-claude` for a Claude rewrite; requires `CRE_ALLOW_PHI_TO_LLM=true`) |
| `cre draft-rule "<request>"` | Claude drafts a rule in the Section 4 template, with tests, into `drafts/` for pharmacist review |

## Layout

```
rules/        13 rule documents (Section 4 template + parameters; defaults = Domo behavior)
profiles/     domo_parity, v1_1_agreed, demo_baseline_pqa_drugs (demo only)
valuesets/    domo/ (Domo-specific code rules); generated/ (licensed, git-ignored)
src/cre/      config, valuesets, prep, coverage, measures/, scoring, engine, runlog, parity, cli, llm/, sources/
sql/mysql/    read-replica queries (portable SQL, tested on SQLite)
tools/        build_valuesets, build_drug_ref_domo, make_synthetic, render_rule_index
tests/        rule tests, Claude-layer guardrail tests, harness tests
docs/         RULE_LIBRARY (generated), DATA_CONTRACT, READ_REPLICA, ARCHITECTURE, AWS_BEDROCK_PATH, VALIDATION
.github/      CI (lint, tests, PHI/licensed-content guard, Docker build), PR template
```

## Changing a rule

1. Write the change request in plain language, or run `cre draft-rule` to have Claude draft it.
2. Edit the rule YAML: bump `version` and update `known_deviations` and `citations`. For a behavior that is switched on per profile, add the parameter and set it in the profile with the decision reference.
3. Add or adjust a test in `tests/test_rules.py` using synthetic patients.
4. Run `cre impact` on real extracts inside the secured environment and attach the counts to the review.
5. Get pharmacist sign-off and merge. Run `python tools/render_rule_index.py` to refresh docs/RULE_LIBRARY.md.

## Status and limits

- Reproduced Domo exactly on 29 real patients across MAD, COB, Poly-ACH, SPC and SUPD (docs/VALIDATION_2026-11-28.md). The replica SQL is tested on a synthetic SQLite copy of the schema; its `TODO(eng)` items need confirming on the live replica.
- Full-population parity is still to do. Parity against Domo needs the ms_gpiStars export and an `Azure.AllMeasure.CY.Stars` export run on the same inputs. The Domo output dataset is currently archived (press Start in Domo).
- Logic that could not be read from Domo directly and is implemented from the documented behavior: the exact PY/P2 cluster rule, whether COB/ACH overlap runs to Dec 31 or the run date (`overlap_through`), and SPC's treatment-period end. The parity run will confirm or correct these.
- Not in phase 1: Poly-CNS, hospice (no source), MTM/CMR and the other rule families, MRL API upload.
