import contextlib
import io
import json
import os
import tempfile
import unittest
from model_card_compliance_auditor import ModelCardAuditor
from model_card_compliance_auditor.cli import main


class TestModelCardComplianceAuditor(unittest.TestCase):
    def _complete_card(self):
        return {
            "model_name": "sentinel-llm-8b",
            "architecture": "Transformer decoder with grouped-query attention (8B params).",
            "intended_use": "Customer support triage and ticket drafting under agent supervision.",
            "training_data": "Permissively licensed corpora and audited internal support logs.",
            "evaluation": "Benchmark scores: MMLU 74.2%, TruthfulQA 69.0%, Toxicity <0.3%.",
            "limitations": "English-only; not suitable for autonomous legal or medical advice.",
            "risks_and_mitigations": "Guardrail classifier and canary injection defense applied.",
            "human_oversight": "Human agent must review and send every drafted reply.",
            "license": "MIT",
        }

    def test_complete_eu_ai_act_card_passes_with_grade_a(self):
        rep = ModelCardAuditor().audit_dict(self._complete_card(), framework="eu_ai_act")
        self.assertTrue(rep.compliant)
        self.assertEqual(rep.score, 100.0)
        self.assertEqual(rep.grade, "A")
        self.assertEqual(rep.gaps, [])

    def test_flags_placeholder_tbd_and_missing_fields(self):
        card = self._complete_card()
        card["training_data"] = "TBD"
        del card["risks_and_mitigations"]
        rep = ModelCardAuditor().audit_dict(card, framework="eu_ai_act")
        self.assertFalse(rep.compliant)
        statuses = {g.field_id: g.status for g in rep.gaps}
        self.assertEqual(statuses["training_data"], "placeholder")
        self.assertEqual(statuses["risks_and_mitigations"], "missing")

    def test_high_risk_tier_requires_compute_and_incident_contact(self):
        rep = ModelCardAuditor().audit_dict(self._complete_card(), framework="eu_ai_act", risk_tier="high_risk")
        gap_ids = {g.field_id for g in rep.gaps}
        self.assertEqual(gap_ids, {"compute_energy", "incident_contact"})
        self.assertLess(rep.score, 100.0)

    def test_nist_ai_rmf_and_combined_frameworks(self):
        auditor = ModelCardAuditor()
        nist_rep = auditor.audit_dict(self._complete_card(), framework="nist_ai_rmf")
        self.assertTrue(nist_rep.compliant)
        self.assertEqual(nist_rep.score, 100.0)

        comb_rep = auditor.audit_dict(self._complete_card(), framework="combined")
        self.assertTrue(comb_rep.compliant)
        self.assertGreater(len(comb_rep.passed_requirements), 10)

    def test_parses_markdown_model_card(self):
        md = """# vision-guard-v1
- **License**: Apache-2.0

## Architecture
Convolutional vision backbone paired with cross-attention projection layer.

## Intended Use
Document OCR classification for enterprise invoice ingestion pipelines.

## Training Data
Public synthetic invoice datasets and anonymized consented receipts.

## Evaluation
F1=0.96 on held-out multilingual invoice validation split.

## Limitations
Degrades on handwritten cursive scans below 150 DPI resolution.

## Risks and Mitigations
Strict tenant isolation and PII masking prior to storage.

## Human Oversight
Low-confidence predictions (<0.85) route automatically to manual review queue.
"""
        rep = ModelCardAuditor().audit_markdown(md, framework="eu_ai_act")
        self.assertTrue(rep.compliant)
        self.assertEqual(rep.model_name, "vision-guard-v1")
        self.assertEqual(rep.score, 100.0)

    def test_cli_demo_and_markdown_file(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["grade"], "A")

        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write("# stub-model\n## Limitations\nTBD\n")
            path = fh.name
        try:
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main(["--file", path])
            self.assertEqual(rc2, 1)
            self.assertFalse(json.loads(buf2.getvalue())["compliant"])
        finally:
            os.remove(path)
