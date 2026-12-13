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


class GatewayRequest(BaseModel):
    messages: list[dict]
    model: Optional[str] = None
    org_id: Optional[str] = None