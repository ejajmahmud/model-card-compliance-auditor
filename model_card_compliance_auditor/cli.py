"""CLI for Model Card Compliance Auditor."""
import argparse
import json
from typing import List, Optional
from .core import ModelCardAuditor

_DEMO_CARD = {
    "model_name": "enterprise-assistant-v2",
    "architecture": "Decoder-only transformer, 14B parameters, 64k context window.",
    "intended_use": "Internal engineering Q&A and runbook summarization with human review.",
    "training_data": "Filtered open-source docs and licensed synthetic instruction sets.",
    "evaluation": "Evaluated on MMLU (78.4%), GSM8K (84.1%), and red-team safety suite.",
    "limitations": "Not validated for medical, legal, or autonomous financial execution.",
    "risks_and_mitigations": "Prompt injection guardrails and PII vaulting enforced on egress.",
    "human_oversight": "Mandatory engineer approval before deploying generated code.",
    "license": "Apache-2.0",
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit JSON or Markdown AI model cards for compliance")
    parser.add_argument("--file", help="Path to JSON or Markdown (.md) model card")
    parser.add_argument("--framework", choices=["eu_ai_act", "nist_ai_rmf", "combined"], default="eu_ai_act")
    parser.add_argument("--risk-tier", choices=["standard", "high_risk", "systemic"], default="standard")
    parser.add_argument("--pass-threshold", type=float, default=80.0)
    args = parser.parse_args(argv)

    auditor = ModelCardAuditor(pass_threshold=args.pass_threshold)
    if args.file:
        with open(args.file, "r", encoding="utf-8") as fh:
            raw = fh.read()
        if args.file.lower().endswith(".json"):
            report = auditor.audit_dict(json.loads(raw), framework=args.framework, risk_tier=args.risk_tier)
        else:
            report = auditor.audit_markdown(raw, framework=args.framework, risk_tier=args.risk_tier)
    else:
        report = auditor.audit_dict(_DEMO_CARD, framework=args.framework, risk_tier=args.risk_tier)

    print(json.dumps({
        "modelName": report.model_name,
        "framework": report.framework,
        "riskTier": report.risk_tier,
        "compliant": report.compliant,
        "score": report.score,
        "grade": report.grade,
        "passedRequirements": report.passed_requirements,
        "gaps": [
            {"fieldId": g.field_id, "status": g.status, "remediation": g.remediation}
            for g in report.gaps
        ],
    }, indent=2))
    return 0 if report.compliant else 1


if __name__ == "__main__":
    raise SystemExit(main())
