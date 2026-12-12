import uuid
from typing import Any, Optional

from pydantic import BaseModel, Field


class DocumentInput(BaseModel):
    name: str
    content: str = ""
    type: str = "text"
    metadata: dict[str, Any] = Field(default_factory=dict)


class SchemaInfo(BaseModel):
    tables: list[dict[str, Any]] = Field(default_factory=list)
    columns: list[dict[str, Any]] = Field(default_factory=list)
    relationships: list[dict[str, Any]] = Field(default_factory=list)


class GraphEntity(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    type: str
    name: str
    attributes: dict[str, Any] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)


class GraphRelationship(BaseModel):
    source: str
    target: str
    type: str
    evidence: list[str] = Field(default_factory=list)


class IndexRequest(BaseModel):
    model_config = {"populate_by_name": True}

    business_id: Optional[str] = None
    org_id: Optional[str] = None
    documents: list[DocumentInput] = Field(default_factory=list)
    schema_info: Optional[SchemaInfo] = Field(default=None, alias="schema")


class IndexResult(BaseModel):
    business_id: Optional[str] = None
    graph_id: Optional[str] = None
    status: str = "completed"
    entities: list[GraphEntity] = Field(default_factory=list)
    relationships: list[GraphRelationship] = Field(default_factory=list)


class RetrieveRequest(BaseModel):
    business_id: Optional[str] = None
    query: str = ""
    limit: int = 20
    entity_types: list[str] = Field(default_factory=list)


class RetrieveResult(BaseModel):
    entities: list[GraphEntity] = Field(default_factory=list)
    relationships: list[GraphRelationship] = Field(default_factory=list)
    context: str = ""


class CanonicalEntity(BaseModel):
    entity_type: str
    id: str
    name: str
    attributes: dict[str, Any] = Field(default_factory=dict)
    source_entities: list[str] = Field(default_factory=list)


class MapRequest(BaseModel):
    extracted: dict[str, Any] = Field(default_factory=dict)


class MapResult(BaseModel):
    canonical: list[CanonicalEntity] = Field(default_factory=list)
    unmapped: list[dict[str, Any]] = Field(default_factory=list)
