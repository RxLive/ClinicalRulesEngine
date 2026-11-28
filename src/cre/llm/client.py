"""One Claude client for the Anthropic API today and AWS Bedrock later.

Environment:
    CRE_LLM_PROVIDER      anthropic (default) | bedrock
    CRE_LLM_MODEL         model ID; required for bedrock (use the Bedrock model ID or inference
                          profile ARN enabled in your AWS account), default claude-sonnet-5-5 for anthropic
    ANTHROPIC_API_KEY     for provider=anthropic
    AWS_REGION + standard AWS credentials (role, profile or keys) for provider=bedrock
    CRE_ALLOW_PHI_TO_LLM  must be "true" before any patient-level content is sent. Set it only
                          where a BAA covers the provider (e.g. Bedrock in Scriptology's AWS account).
"""
from __future__ import annotations

import os


class LLMConfigError(RuntimeError):
    pass


def phi_allowed() -> bool:
    return os.environ.get("CRE_ALLOW_PHI_TO_LLM", "").strip().lower() == "true"


def get_client():
    import anthropic

    provider = os.environ.get("CRE_LLM_PROVIDER", "anthropic").lower()
    if provider == "bedrock":
        if not os.environ.get("CRE_LLM_MODEL"):
            raise LLMConfigError("Set CRE_LLM_MODEL to the Bedrock model ID or inference profile")
        return anthropic.AnthropicBedrock(aws_region=os.environ.get("AWS_REGION", "us-east-1"))
    if provider == "anthropic":
        return anthropic.Anthropic()
    raise LLMConfigError(f"Unknown CRE_LLM_PROVIDER {provider}")


def model() -> str:
    return os.environ.get("CRE_LLM_MODEL", "claude-sonnet-5-5")


def complete(system: str, user: str, max_tokens: int = 1500, client=None) -> str:
    client = client or get_client()
    msg = client.messages.create(model=model(), max_tokens=max_tokens, system=system,
                                 messages=[{"role": "user", "content": user}])
    return "".join(getattr(b, "text", "") for b in msg.content)
