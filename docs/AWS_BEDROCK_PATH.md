# Path to AWS and Bedrock

Phase 1 runs anywhere Python runs. Nothing in the engine is tied to a host, so the move to AWS is packaging and orchestration, not a rewrite.

## What stays the same

- The rule library (`rules/`), profiles (`profiles/`) and value sets are data in the repository. Every change goes through pull request review and pharmacist sign-off.
- The engine stays deterministic Python. Claude never decides who is included, excluded or ranked.
- The run history contract stays as it is: an append-only folder per run with a manifest. On AWS that becomes an S3 prefix per run.

## Suggested AWS layout

| Concern | Service | Notes |
| --- | --- | --- |
| Inputs | S3 (`s3://.../cre/inputs/<date>/`) | Extracts from the MRL Azure read replica: patients, fills, diagnoses, data_status. Parquet |
| Engine | ECS Fargate task or AWS Batch job running `cre run` | Container image built from this repo. 300,000 patients is about 12 minutes on one vCPU; shard by patient_id for parallel tasks if needed |
| Orchestration | Step Functions | extract → `cre run` → `cre notes` → checks → publish. Replaces Domo's manual base-population refresh and flow chain |
| Triggers | EventBridge | Schedule (e.g. weekly), plus an event when a Surescripts monthly file lands (target state: event-driven updates) |
| Run history | S3 (versioned, object lock optional) + Glue/Athena table over `patient_results` and `insights` | Gives the timestamped run history the team asked for, and outcomes tracking joins to consult data |
| Claude | Amazon Bedrock (Claude models) | `CRE_LLM_PROVIDER=bedrock`, `CRE_LLM_MODEL=<Bedrock model ID or inference profile ARN>`, IAM role with `bedrock:InvokeModel`. Set `CRE_ALLOW_PHI_TO_LLM=true` only after the BAA and data-handling review cover Bedrock in this account |
| Secrets | IAM roles; no API keys in the container | |
| Run QA | A Step Functions step that compares counts to the previous run and stops publishing on large swings | Would have caught the Nov 10 partial run |
| MRL hand-off | Lambda calling the consultation API with `call_list.csv` + `notes.csv` | Replaces the CSV export and manual overwrite |

## Claude roles on AWS

| Role | How | Patient data? |
| --- | --- | --- |
| Pharmacist notes | `cre notes --use-claude` (Bedrock) with fact check; template fallback | Yes: needs BAA coverage |
| Rule authoring | `cre draft-rule "<change request>"` → YAML draft in `drafts/` → pharmacist review → PR | No |
| Spec-year review | Claude compares new CMS/PQA/HEDIS documents with `rules/` and drafts changes | No |
| Run QA narrative | Claude summarizes `manifest.json` stats and the impact report for the weekly review | Counts only |
