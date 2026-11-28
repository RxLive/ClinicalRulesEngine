# Architecture and AWS target

## Stack

| Layer | Choice | Why |
| --- | --- | --- |
| Language | Python 3.11+ | pandas fits the measure math (PDC, overlap, ranking); the team's existing automation (rxlive_Operations) is Python |
| Rules | YAML documents in `rules/`, one per rule, Section 4 template + parameters | reviewable by pharmacists, diffable, versioned |
| Behavior switches | profiles in `profiles/` | Domo parity and agreed fixes run side by side |
| Data access | SQLAlchemy 2 + PyMySQL, read-only, SQL in `sql/mysql/` | runs against the RDS/Aurora read replica; SQL testable on SQLite |
| Credentials | AWS Secrets Manager | no secrets in code or images |
| Packaging | `pyproject.toml`, Docker image (`python:3.12-slim`, non-root) | same artifact in CI, ECS and local |
| Quality | ruff, pytest, GitHub Actions | CI blocks licensed content and run output from being committed |
| Claude layer | Anthropic SDK, AWS Bedrock provider | notes and rule drafting only; never decides inclusion or ranking |

## Target deployment (phase 2)

```
EventBridge Scheduler (daily)
  -> Step Functions
       1. ECS Fargate task: cre extract  (private subnet, SG allowed to the replica on 3306)
       2. ECS Fargate task: cre run --profile <approved profile>
       3. ECS Fargate task: cre notes --use-claude   (Bedrock, only once PHI approval exists)
       4. Lambda: publish call list to MRL consult API (replaces the manual CSV upload)
  -> S3 (SSE-KMS, versioned, object lock): extracts/, runs/, value sets
  -> CloudWatch logs and alarms (row-count drift, parity drift, task failure)
```

- **Network**: tasks run in the VPC that can reach the read replica. No public IPs. VPC endpoints for S3, Secrets Manager, Bedrock and CloudWatch Logs.
- **IAM**: a task role with `secretsmanager:GetSecretValue` on the replica secret, S3 read/write on the CRE bucket prefixes, `bedrock:InvokeModel` on the approved model only.
- **Value sets**: the licensed PQA/NCQA/Medispan files are built once per spec year with `tools/`, stored in S3, and synced into `valuesets/generated/` when the task starts. They are never in the image or the repo.
- **Run history**: each run folder (manifest with rule versions, ruleset hash and input fingerprints; patient results; call list; insights) is written to S3 with object lock, so any outreach list can be traced to the exact rules and data that produced it.

## Code layout

```
src/cre/
  sources/      FileSource (CSV/Parquet), ReplicaSource (read replica), fingerprints
  config.py     loads rules + profile into an EffectiveConfig
  prep.py       fill normalisation, dedupe, drug roles
  coverage.py   PDC / ADR / fail-date maths
  measures/     adherence (MAD/MAH/MAC), statins (SPC/SUPD), overlap (COB/Poly-ACH)
  scoring.py    rank score and tiers
  engine.py     orchestration -> RunResult
  runlog.py     append-only run folders
  parity.py     Domo parity and profile impact reports
  llm/          Claude client (Anthropic/Bedrock), notes, rule drafting
sql/mysql/      replica queries (portable SQL)
```

## Next engineering steps

1. Resolve the `TODO(eng)` items in `docs/READ_REPLICA.md` against the live replica schema.
2. Create the read-only DB user and Secrets Manager secret; run `cre extract` from a bastion or Fargate task.
3. Full-population parity: `cre run --source replica --profile domo_parity` vs a fresh `Azure.AllMeasure.CY.Stars` export, then `cre parity`.
4. Infrastructure as code (Terraform or CDK) for the deployment above.
5. MRL consult API publisher.
