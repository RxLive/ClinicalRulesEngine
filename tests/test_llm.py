"""Claude layer: guardrails, fact check, provider switch, authoring validation (no network)."""
from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from cre.llm import authoring, client, notes

INSIGHTS = [
    {"patient_id": "1", "insight_type": "adherence_gap", "measure": "MAD", "pdc": 0.674, "adr": 38,
     "next_fill_due": "2026-04-09", "overdue": True, "medications": "Metformin", "fast_channel": False},
    {"patient_id": "1", "insight_type": "cob_risk", "measure": "COB", "tier": "active", "overlap_days": 16,
     "medications": "Oxycodone, Alprazolam"},
]
CALL = pd.DataFrame([{"patient_id": "1", "rx_id": "RX1", "rankScore": 14, "consReasons": "x", "dataConfidence": "LOW_CONFIDENCE"}])


class FakeClient:
    def __init__(self, text):
        self.messages = SimpleNamespace(create=lambda **kw: SimpleNamespace(content=[SimpleNamespace(text=text)]))


def test_template_note_contents():
    n = notes.template_note(INSIGHTS, "LOW_CONFIDENCE")
    assert "PDC 67.4%" in n and "38 gap days" in n and "COB Active: 16 overlap days" in n
    assert n.startswith("DATA WARNING")


def test_claude_notes_blocked_without_phi_flag(monkeypatch):
    monkeypatch.delenv("CRE_ALLOW_PHI_TO_LLM", raising=False)
    with pytest.raises(PermissionError):
        notes.build_notes(CALL, INSIGHTS, use_claude=True)


def test_claude_rewrite_rejected_when_it_invents_numbers(monkeypatch):
    monkeypatch.setenv("CRE_ALLOW_PHI_TO_LLM", "true")
    monkeypatch.setattr(notes, "complete", lambda *a, **k: "MAD: PDC 55%, call within 3 days")
    out = notes.build_notes(CALL, INSIGHTS, use_claude=True)
    assert out.loc[0, "note_source"].startswith("template (claude rewrite rejected")


def test_claude_rewrite_kept_when_faithful(monkeypatch):
    monkeypatch.setenv("CRE_ALLOW_PHI_TO_LLM", "true")
    monkeypatch.setattr(notes, "complete", lambda *a, **k: "MAD: metformin, PDC 67.4%, 38 gap days, overdue.\nCOB Active: 16 overlap days.")
    out = notes.build_notes(CALL, INSIGHTS, use_claude=True)
    assert out.loc[0, "note_source"] == "claude"


def test_bedrock_requires_model_id(monkeypatch):
    monkeypatch.setenv("CRE_LLM_PROVIDER", "bedrock")
    monkeypatch.delenv("CRE_LLM_MODEL", raising=False)
    with pytest.raises(client.LLMConfigError):
        client.get_client()


def test_bedrock_client_constructs(monkeypatch):
    monkeypatch.setenv("CRE_LLM_PROVIDER", "bedrock")
    monkeypatch.setenv("CRE_LLM_MODEL", "example-bedrock-model-id")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    import anthropic
    assert isinstance(client.get_client(), anthropic.AnthropicBedrock)


def test_draft_rule_valid_and_invalid(tmp_path):
    good = """```yaml
rule_id: COB-002
version: "0.1.0"
family: Safety flag
title: test
clinical_rationale: x
trigger_logic: x
data_dependencies: []
severity_weight: x
output_action: x
exclusions: x
owner: {clinical: TBD}
citations: [x]
parameters: {}
change_summary: x
tests: []
```"""
    p = authoring.draft_rule("buprenorphine in COB", tmp_path, client=FakeClient(good))
    assert p.name.startswith("COB-002_") and "status: proposed" in p.read_text()
    p2 = authoring.draft_rule("anything", tmp_path, client=FakeClient("not: [valid"))
    assert p2.name.startswith("invalid_draft_")
