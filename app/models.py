from datetime import datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Contact(BaseModel):
    id: str | None = None
    filename: str
    original_name: str
    upload_date: str = ""
    text_content: str = ""
    page_count: int = 0
    word_count: int = 0
    extraction_limitations: list[str] = Field(default_factory=list)
    status: str = "uploaded"  # uploaded, analyzing, analyzed, error

    def model_post_init(self, context, /):
        if not self.upload_date:
            self.upload_date = datetime.now().isoformat()


# Provider-owned fields are required, even where the answer may be null.
Text = Annotated[str, Field(min_length=1, pattern=r"\S")]
Category = Literal[
    "legal_compliance",
    "enforceability",
    "financial",
    "liability",
    "termination",
    "confidentiality",
    "intellectual_property",
    "dispute_resolution",
    "contractual_ambiguity",
    "missing_protection",
    "shariah_concern",
    "commercial_imbalance",
    "other",
]


class Structured(BaseModel, extra="forbid"):
    pass


class DocumentValidation(Structured):
    is_contract: bool | None
    document_status: Literal["complete", "incomplete", "insufficient", "non_contract"]
    limitations: list[Text]


class Party(Structured):
    name: Text | None
    role: Text | None
    obligations: list[Text]


class ContractDetails(Structured):
    effective_date: Text | None
    expiry_date: Text | None
    duration: Text | None
    contract_value: Text | None
    currency: Text | None
    governing_law: Text | None
    jurisdiction: Text | None
    dispute_resolution: Text | None


class ClauseAnalysis(Structured):
    clause_id: str = Field(pattern=r"^C[0-9]{3,}$")
    clause_number: Text | None
    clause_title: Text
    clause_text: Text
    explanation: Text
    is_standard: bool | None
    affected_parties: list[Text]


class RiskFlag(Structured):
    risk_id: str = Field(pattern=r"^R[0-9]{3,}$")
    risk_title: Text
    risk_category: Category
    risk_level: RiskLevel
    severity_reason: Text
    description: Text
    affected_parties: list[Text]
    clause_references: list[Text]
    supporting_text: Text | None
    legal_basis: Text | None
    legal_reference_status: str = Field(pattern="^unverified$")
    potential_consequences: Text
    recommendation: Text
    requires_legal_review: bool


class MissingProtection(Structured):
    title: Text
    importance: RiskLevel
    explanation: Text
    recommendation: Text


class AnalysisPayload(Structured):
    document_validation: DocumentValidation
    summary: Text | None
    contract_type: Text | None
    parties: list[Party]
    contract_details: ContractDetails
    key_clauses: list[ClauseAnalysis]
    risk_flags: list[RiskFlag]
    missing_protections: list[MissingProtection]
    overall_risk_level: Literal["low", "medium", "high", "critical", "undetermined"]
    overall_risk_reason: Text
    recommendations: list[Text]
    analysis_limitations: list[Text]
    disclaimer: Text


class AnalysisResult(AnalysisPayload):
    id: str | None = None
    contract_id: str
    analysis_date: str = Field(default_factory=lambda: datetime.now().isoformat())
    schema_version: int = 2
