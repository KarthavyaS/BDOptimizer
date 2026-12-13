from typing import Any, Optional

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str
    password: str
    org_name: str = "My Org"


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class BusinessCreate(BaseModel):
    name: str
    config: dict = Field(default_factory=dict)


class BusinessOut(BaseModel):
    id: str
    org_id: str
    name: str
    config: dict = Field(default_factory=dict)


class ImportOut(BaseModel):
    id: str
    business_id: Optional[str] = None
    filename: str
    status: str
    row_count: int = 0
    source_kind: str = "csv"
    parsed_text: Optional[str] = None
    profile: dict = Field(default_factory=dict)
    error: Optional[str] = None


class KnowledgeGraphOut(BaseModel):
    id: Optional[str] = None
    business_id: str
    version: int = 0
    graph: dict = Field(default_factory=dict)


class AnalyzeRequest(BaseModel):
    business_id: Optional[str] = None
    request: str


class AnalyzeOut(BaseModel):
    id: str
    result: dict


class RulePropose(BaseModel):
    business_id: Optional[str] = None
    name: str
    description: Optional[str] = None
    condition: dict = Field(default_factory=dict)
    action: dict = Field(default_factory=dict)


class RuleOut(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    condition: dict = Field(default_factory=dict)
    action: dict = Field(default_factory=dict)
    status: str
    version: int


class OptimizationRunCreate(BaseModel):
    business_id: Optional[str] = None
    scenario_id: Optional[str] = None
    input: dict = Field(default_factory=dict)


class OptimizationRunOut(BaseModel):
    id: str
    status: str
    result: Optional[dict] = None
    error: Optional[str] = None


class ScenarioCreate(BaseModel):
    business_id: Optional[str] = None
    name: str
    plan: dict = Field(default_factory=dict)


class ScenarioOut(BaseModel):
    id: str
    name: str
    plan: dict = Field(default_factory=dict)


class ScenarioCompareRequest(BaseModel):
    scenario_ids: list[str]


class ReplanRequest(BaseModel):
    run_id: str
    changes: dict = Field(default_factory=dict)


class ExtractRequest(BaseModel):
    raw_text: str
    source_kind: str = "text"
    today: Optional[str] = None
    machines: Optional[list[dict]] = None
    business_id: Optional[str] = None


class ExtractOut(BaseModel):
    source_kind: str
    raw_preview: str
    extracted_at: str
    jobs: list[dict] = Field(default_factory=list)
    machines: list[dict] = Field(default_factory=list)
    disruptions: list[dict] = Field(default_factory=list)
    rules: list[dict] = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)
    source_metadata: dict = Field(default_factory=dict)


class ReleaseCreate(BaseModel):
    business_id: Optional[str] = None
    scenario_id: Optional[str] = None
    run_id: Optional[str] = None
    schedule_version: int = 1
    approver: str
    approver_role: Optional[str] = None
    metrics: dict = Field(default_factory=dict)
    notes: Optional[str] = None


class ReleaseOut(BaseModel):
    id: str
    scenario_id: Optional[str] = None
    run_id: Optional[str] = None
    schedule_version: int
    approver: str
    approver_role: Optional[str] = None
    metrics: dict = Field(default_factory=dict)
    notes: Optional[str] = None
    released_at: Optional[str] = None


class GatewayRequest(BaseModel):
    messages: list[dict]
    model: Optional[str] = None
    org_id: Optional[str] = None