# Contributing

## Ground rules

- **No PHI in the repo.** Tests use synthetic patients only. Never commit extracts, run folders, Parquet files or `.env`. CI rejects these paths.
- **No licensed content in the repo.** PQA, NCQA and Medispan derived files live in `valuesets/generated/` (git-ignored) or S3.
- **Rules change by pull request, with pharmacist sign-off.** Code reviewers check the code; a licensed pharmacist approves clinical behaviour.
- **Every behaviour change is a parameter.** Defaults reproduce Domo. A fix is switched on in a profile with the decision reference, so its impact can be sized with `cre impact` before it ships.

## Local setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[replica,claude,dev]"
ruff check . && pytest
```

## Changing a rule

1. Edit `rules/<RULE>.yaml`: bump `version`, update `known_deviations` and `citations`.
2. Add or change the parameter in the profile that should use it, citing the decision.
3. Add a test in `tests/test_rules.py` with synthetic patients.
4. Run `python tools/render_rule_index.py` (CI checks `docs/RULE_LIBRARY.md` is current).
5. Inside the secured environment, run `cre impact` on a replica pull and attach the counts (no patient-level rows) to the PR.
6. Request pharmacist review.

## Changing replica SQL

- Keep the SQL portable (CTEs, window functions, `CASE`, `COALESCE`; no backticks or MySQL-only date functions) so `tests/test_replica.py` can run it on SQLite.
- Add the column to the SQLite schema in that test and assert the mapping.
- Queries must stay read-only; `assert_read_only` will reject anything else.
