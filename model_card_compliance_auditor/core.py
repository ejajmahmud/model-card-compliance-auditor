"""Core JSON/Markdown model card parser and EU AI Act / NIST AI RMF compliance auditor."""
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple


class ComplianceFramework(str, Enum):
    EU_AI_ACT = "eu_ai_act"
    NIST_AI_RMF = "nist_ai_rmf"
    COMBINED = "combined"


@dataclass(frozen=True)
class RequirementSpec:
    field_id: str
    label: str
    weight: float
    framework: str
    aliases: Tuple[str, ...]
    min_chars: int = 20
    high_risk_only: bool = False


@dataclass(frozen=True)
class ComplianceGap:
    field_id: str
    label: str
    status: str  # "missing" | "placeholder" | "insufficient"
    weight: float
    remediation: str


@dataclass
class ComplianceReport:
    model_name: str
    framework: str
    risk_tier: str
    compliant: bool
    score: float
    grade: str
    passed_requirements: List[str] = field(default_factory=list)
    gaps: List[ComplianceGap] = field(default_factory=list)
    extracted_fields: Dict[str, str] = field(default_factory=dict)


_EU_REQUIREMENTS: Tuple[RequirementSpec, ...] = (
    RequirementSpec("model_name", "Model Identifier & Version", 8.0, "eu_ai_act", ("model_name", "name", "model_id", "title"), min_chars=3),
    RequirementSpec("architecture", "Architecture & Parameters", 10.0, "eu_ai_act", ("architecture", "model_architecture", "technical_specs"), min_chars=15),
    RequirementSpec("intended_use", "Intended Purpose & Domain", 12.0, "eu_ai_act", ("intended_use", "intended_purpose", "use_cases"), min_chars=20),
    RequirementSpec("training_data", "Training Data Provenance", 14.0, "eu_ai_act", ("training_data", "data_provenance", "datasets"), min_chars=20),
    RequirementSpec("evaluation", "Evaluation & Benchmarks", 12.0, "eu_ai_act", ("evaluation", "benchmarks", "metrics", "testing"), min_chars=20),
    RequirementSpec("limitations", "Known Limitations & Out-of-Scope", 10.0, "eu_ai_act", ("limitations", "out_of_scope", "known_limitations"), min_chars=20),
    RequirementSpec("risks_and_mitigations", "Risk Assessment & Mitigations", 14.0, "eu_ai_act", ("risks_and_mitigations", "risks", "safety_mitigations"), min_chars=20),
    RequirementSpec("human_oversight", "Human Oversight Measures", 10.0, "eu_ai_act", ("human_oversight", "oversight", "hitl"), min_chars=15),
    RequirementSpec("license", "Licensing & Copyright Notice", 5.0, "eu_ai_act", ("license", "copyright", "licensing"), min_chars=3),
    RequirementSpec("compute_energy", "Training Compute & Energy", 5.0, "eu_ai_act", ("compute_energy", "compute", "energy_consumption", "flops"), min_chars=8, high_risk_only=True),
    RequirementSpec("incident_contact", "Post-Market Monitoring & Contact", 5.0, "eu_ai_act", ("incident_contact", "contact", "monitoring", "governance_contact"), min_chars=6, high_risk_only=True),
)

_NIST_REQUIREMENTS: Tuple[RequirementSpec, ...] = (
    RequirementSpec("model_name", "System Identity", 8.0, "nist_ai_rmf", ("model_name", "name", "system_name"), min_chars=3),
    RequirementSpec("govern_accountability", "GOVERN: Roles & Accountability", 16.0, "nist_ai_rmf", ("govern_accountability", "governance", "human_oversight", "owner", "incident_contact"), min_chars=15),
    RequirementSpec("map_context", "MAP: Context, Intended Use & Data", 22.0, "nist_ai_rmf", ("map_context", "intended_use", "training_data", "context_of_use"), min_chars=20),
    RequirementSpec("measure_metrics", "MEASURE: Validity, Bias & Robustness", 28.0, "nist_ai_rmf", ("measure_metrics", "evaluation", "benchmarks", "fairness_and_bias", "robustness"), min_chars=20),
    RequirementSpec("manage_risks", "MANAGE: Risks, Mitigations & Incident Plan", 26.0, "nist_ai_rmf", ("manage_risks", "risks_and_mitigations", "limitations", "incident_response"), min_chars=20),
)

_PLACEHOLDER_RE = re.compile(
    r"^(?:tbd|todo|n/?a|none|unknown|pending|coming\s+soon|placeholder|fill\s+me|\.+|-+)$",
    re.IGNORECASE,
)


def _normalize_key(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")


def _stringify_value(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, (int, float, bool)):
        return str(val)
    if isinstance(val, list):
        return "; ".join(_stringify_value(x) for x in val if _stringify_value(x))
    if isinstance(val, dict):
        return "; ".join(f"{k}: {_stringify_value(v)}" for k, v in val.items() if _stringify_value(v))
    return str(val).strip()


def _grade_for_score(score: float) -> str:
    if score >= 90.0:
        return "A"
    if score >= 80.0:
        return "B"
    if score >= 70.0:
        return "C"
    if score >= 60.0:
        return "D"
    return "F"


class ModelCardAuditor:
    """Parses JSON/Markdown model cards and audits compliance against EU AI Act & NIST AI RMF."""

    def __init__(self, pass_threshold: float = 80.0) -> None:
        self.pass_threshold = pass_threshold

    def parse_markdown(self, md_text: str) -> Dict[str, str]:
        """Extract normalized key->text pairs from Markdown headings and metadata bullets."""
        fields: Dict[str, str] = {}
        current_key: Optional[str] = None
        buf: List[str] = []

        def flush() -> None:
            if current_key and buf:
                body = "\n".join(buf).strip()
                if body:
                    fields[current_key] = body

        for raw in md_text.splitlines():
            line = raw.strip()
            m_head = re.match(r"^(#{1,4})\s+(.+)$", line)
            if m_head:
                flush()
                buf = []
                title = m_head.group(2).strip()
                if len(m_head.group(1)) == 1 and "model_name" not in fields:
                    fields["model_name"] = title
                current_key = _normalize_key(title)
                continue

            # Key-value bullet or table row like "- **License**: MIT" or "| License | MIT |"
            m_kv = re.match(r"^[-*]\s+\*\*([^*]+)\*\*\s*:\s*(.+)$", line)
            if m_kv:
                fields[_normalize_key(m_kv.group(1))] = m_kv.group(2).strip()
                continue
            m_plain_kv = re.match(r"^([A-Za-z][A-Za-z0-9 _/-]{2,30})\s*:\s+(.+)$", line)
            if m_plain_kv and current_key is None:
                fields[_normalize_key(m_plain_kv.group(1))] = m_plain_kv.group(2).strip()
                continue

            if current_key and line:
                buf.append(line)

        flush()
        return fields

    def _select_requirements(self, framework: ComplianceFramework, risk_tier: str) -> List[RequirementSpec]:
        is_high = risk_tier in {"high", "high_risk", "systemic"}
        specs: List[RequirementSpec] = []
        if framework in (ComplianceFramework.EU_AI_ACT, ComplianceFramework.COMBINED):
            specs.extend(r for r in _EU_REQUIREMENTS if (not r.high_risk_only or is_high))
        if framework in (ComplianceFramework.NIST_AI_RMF, ComplianceFramework.COMBINED):
            if framework == ComplianceFramework.COMBINED:
                specs.extend(r for r in _NIST_REQUIREMENTS if r.field_id != "model_name")
            else:
                specs.extend(_NIST_REQUIREMENTS)
        return specs

    def audit_dict(
        self,
        card_data: Dict[str, Any],
        framework: str = "eu_ai_act",
        risk_tier: str = "standard",
    ) -> ComplianceReport:
        """Audit a dictionary representation of a model/system card."""
        fw = ComplianceFramework(framework)
        norm_fields: Dict[str, str] = {}
        for k, v in card_data.items():
            text = _stringify_value(v)
            if text:
                norm_fields[_normalize_key(str(k))] = text
            if isinstance(v, dict):
                for sub_k, sub_v in v.items():
                    sub_txt = _stringify_value(sub_v)
                    if sub_txt:
                        norm_fields.setdefault(_normalize_key(str(sub_k)), sub_txt)

        specs = self._select_requirements(fw, risk_tier)
        total_weight = sum(s.weight for s in specs)
        earned_weight = 0.0
        passed: List[str] = []
        gaps: List[ComplianceGap] = []

        for spec in specs:
            matched_val = ""
            for alias in spec.aliases:
                if alias in norm_fields and norm_fields[alias]:
                    matched_val = norm_fields[alias]
                    break

            if not matched_val:
                gaps.append(ComplianceGap(
                    spec.field_id,
                    spec.label,
                    "missing",
                    spec.weight,
                    f"Add '{spec.field_id}' section covering {spec.label}.",
                ))
            elif _PLACEHOLDER_RE.match(matched_val.strip()):
                gaps.append(ComplianceGap(
                    spec.field_id,
                    spec.label,
                    "placeholder",
                    spec.weight,
                    f"Replace placeholder text ({matched_val!r}) in '{spec.field_id}' with concrete disclosures.",
                ))
            elif len(matched_val.strip()) < spec.min_chars:
                earned_weight += spec.weight * 0.4
                gaps.append(ComplianceGap(
                    spec.field_id,
                    spec.label,
                    "insufficient",
                    spec.weight,
                    f"Expand '{spec.field_id}' to >= {spec.min_chars} characters of substantive detail.",
                ))
            else:
                earned_weight += spec.weight
                passed.append(spec.field_id)

        score = round((earned_weight / total_weight) * 100.0, 2) if total_weight > 0 else 0.0
        grade = _grade_for_score(score)
        compliant = score >= self.pass_threshold and not any(g.status == "missing" and g.weight >= 12.0 for g in gaps)
        model_name = norm_fields.get("model_name") or norm_fields.get("name") or norm_fields.get("title") or "unknown-model"

        return ComplianceReport(
            model_name=model_name,
            framework=fw.value,
            risk_tier=risk_tier,
            compliant=compliant,
            score=score,
            grade=grade,
            passed_requirements=passed,
            gaps=gaps,
            extracted_fields=norm_fields,
        )

    def audit_markdown(
        self,
        md_text: str,
        framework: str = "eu_ai_act",
        risk_tier: str = "standard",
    ) -> ComplianceReport:
        """Parse a Markdown model card and run compliance audit."""
        fields = self.parse_markdown(md_text)
        return self.audit_dict(fields, framework=framework, risk_tier=risk_tier)
