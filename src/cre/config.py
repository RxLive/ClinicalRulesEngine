"""Load the rule library and a profile into one effective configuration."""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_TEMPLATE_FIELDS = [
    "rule_id", "version", "family", "clinical_rationale", "trigger_logic", "data_dependencies",
    "severity_weight", "output_action", "exclusions", "owner", "citations", "parameters",
]


class ConfigError(ValueError):
    pass


@dataclass
class EffectiveConfig:
    profile_id: str
    rules: dict[str, dict]                     # full rule documents
    params: dict[str, dict]                    # effective parameters per rule_id
    overrides: dict[str, dict] = field(default_factory=dict)
    ruleset_hash: str = ""

    def p(self, rule_id: str, key: str):
        return self.params[rule_id][key]

    def version(self, rule_id: str) -> str:
        return str(self.rules[rule_id]["version"])

    def manifest(self) -> dict:
        return {
            "profile_id": self.profile_id,
            "ruleset_hash": self.ruleset_hash,
            "rule_versions": {r: self.version(r) for r in sorted(self.rules)},
            "overrides": self.overrides,
        }


def load_rules(rules_dir: Path | None = None) -> dict[str, dict]:
    rules_dir = rules_dir or ROOT / "rules"
    rules: dict[str, dict] = {}
    for path in sorted(rules_dir.glob("*.yaml")):
        doc = yaml.safe_load(path.read_text())
        missing = [f for f in REQUIRED_TEMPLATE_FIELDS if f not in doc]
        if missing:
            raise ConfigError(f"{path.name}: missing template fields {missing}")
        if doc["rule_id"] != path.stem:
            raise ConfigError(f"{path.name}: rule_id {doc['rule_id']} does not match file name")
        rules[doc["rule_id"]] = doc
    if not rules:
        raise ConfigError(f"No rules found in {rules_dir}")
    return rules


def load_config(profile_path: Path | str, rules_dir: Path | None = None) -> EffectiveConfig:
    profile_path = Path(profile_path)
    rules = load_rules(rules_dir)
    profile = yaml.safe_load(profile_path.read_text())
    overrides = profile.get("overrides") or {}
    params = {rid: copy.deepcopy(doc["parameters"] or {}) for rid, doc in rules.items()}
    for rid, ov in overrides.items():
        if rid not in params:
            raise ConfigError(f"Profile overrides unknown rule {rid}")
        unknown = set(ov) - set(params[rid])
        if unknown:
            raise ConfigError(f"Profile overrides unknown parameters on {rid}: {sorted(unknown)}")
        params[rid].update(copy.deepcopy(ov))
    h = hashlib.sha256()
    for rid in sorted(rules):
        h.update(json.dumps(rules[rid], sort_keys=True, default=str).encode())
    h.update(json.dumps(profile, sort_keys=True, default=str).encode())
    return EffectiveConfig(profile.get("profile_id", profile_path.stem), rules, params, overrides, h.hexdigest()[:16])
