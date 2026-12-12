import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from packages.platform.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Organization(Base):
    __tablename__ = "organizations"
    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(255), nullable=False)
    slug = Column(String(255), unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)


class User(Base):
    __tablename__ = "users"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(50), default="member")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    organization = relationship("Organization")


class Business(Base):
    __tablename__ = "businesses"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    name = Column(String(255), nullable=False)
    config = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=_now)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)


class ImportRecord(Base):
    __tablename__ = "imports"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    business_id = Column(String(36), ForeignKey("businesses.id"), nullable=True)
    filename = Column(String(500), nullable=False)
    status = Column(String(50), default="pending")
    row_count = Column(Integer, default=0)
    content = Column(Text, nullable=True)
    graph_indexed = Column(Boolean, default=False)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class KnowledgeGraph(Base):
    __tablename__ = "knowledge_graphs"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    business_id = Column(String(36), ForeignKey("businesses.id"), nullable=False)
    version = Column(Integer, default=1)
    graph = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=_now)


class RequestAnalysis(Base):
    __tablename__ = "request_analyses"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    business_id = Column(String(36), ForeignKey("businesses.id"), nullable=True)
    request_text = Column(Text, nullable=False)
    result = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=_now)


class Rule(Base):
    __tablename__ = "rules"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    business_id = Column(String(36), ForeignKey("businesses.id"), nullable=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    condition = Column(JSON, default=dict)
    action = Column(JSON, default=dict)
    status = Column(String(50), default="proposed")
    version = Column(Integer, default=1)
    parent_id = Column(String(36), nullable=True)
    created_by = Column(String(36), nullable=True)
    approved_by = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)


class OptimizationRun(Base):
    __tablename__ = "optimization_runs"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    business_id = Column(String(36), ForeignKey("businesses.id"), nullable=True)
    scenario_id = Column(String(36), nullable=True)
    status = Column(String(50), default="queued")
    input = Column(JSON, default=dict)
    result = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=_now)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class Scenario(Base):
    __tablename__ = "scenarios"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    business_id = Column(String(36), ForeignKey("businesses.id"), nullable=True)
    name = Column(String(255), nullable=False)
    plan = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=_now)


class UsageRecord(Base):
    __tablename__ = "usage_records"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    provider = Column(String(100), nullable=False)
    model = Column(String(255), nullable=False)
    tokens_in = Column(Integer, default=0)
    tokens_out = Column(Integer, default=0)
    cost = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), default=_now)


class Release(Base):
    __tablename__ = "releases"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    business_id = Column(String(36), ForeignKey("businesses.id"), nullable=True)
    scenario_id = Column(String(36), nullable=True)
    run_id = Column(String(36), nullable=True)
    schedule_version = Column(Integer, default=1)
    approver = Column(String(255), nullable=True)
    approver_role = Column(String(50), nullable=True)
    metrics = Column(JSON, default=dict)
    notes = Column(Text, nullable=True)
    released_at = Column(DateTime(timezone=True), default=_now)
    created_at = Column(DateTime(timezone=True), default=_now)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(String(36), primary_key=True, default=_uuid)
    org_id = Column(String(36), nullable=True)
    user_id = Column(String(36), nullable=True)
    action = Column(String(255), nullable=False)
    resource_type = Column(String(100), nullable=True)
    resource_id = Column(String(36), nullable=True)
    details = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=_now)