from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OwnerSettings(Base):
    __tablename__ = "owner_settings"

    id = Column(Integer, primary_key=True, default=1)
    owner_name = Column(String(64), nullable=False, default="Owner")
    language_code = Column(String(2), nullable=False, default="en")
    emergency_stop = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class PermissionRecord(Base):
    __tablename__ = "permissions"

    permission_key = Column(String(64), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False)
    safety_locked = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class AgentRecord(Base):
    __tablename__ = "agents"

    agent_id = Column(String(32), primary_key=True)
    code = Column(String(16), unique=True, nullable=False)
    display_name_en = Column(String(64), nullable=False)
    display_name_hi = Column(String(64), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    requires_gate = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class TaskRecord(Base):
    __tablename__ = "tasks"

    task_id = Column(String(64), primary_key=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False, default="")
    agent_id = Column(String(32), nullable=False)
    priority = Column(String(16), nullable=False, default="MEDIUM")
    status = Column(String(32), nullable=False, default="NEEDS_APPROVAL")
    approval_note = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class PromptQueueRecord(Base):
    __tablename__ = "queued_prompts"

    prompt_id = Column(String(64), primary_key=True)
    text = Column(Text, nullable=False)
    language_code = Column(String(2), nullable=False, default="en")
    model_slot_id = Column(String(64), nullable=False, default="gemini_primary")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class MemoryRecord(Base):
    __tablename__ = "memory_entries"

    memory_id = Column(String(64), primary_key=True)
    content = Column(Text, nullable=False)
    tag = Column(String(32), nullable=False, default="DIRECTIVE")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AuditLogRecord(Base):
    """Append-only immutable audit log table."""

    __tablename__ = "audit_logs"

    log_id = Column(String(64), primary_key=True)
    severity = Column(String(16), nullable=False)
    actor = Column(String(32), nullable=False)
    message_en = Column(Text, nullable=False)
    message_hi = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class BrainConversationRecord(Base):
    """Phase 16.1 Cloud Brain conversation thread."""

    __tablename__ = "brain_conversations"

    id = Column(String(64), primary_key=True)
    title = Column(String(160), nullable=False, default="New Conversation")
    system_prompt = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class BrainMessageRecord(Base):
    """Phase 16.1 Cloud Brain persisted chat message."""

    __tablename__ = "brain_messages"

    id = Column(String(64), primary_key=True)
    conversation_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    provider = Column(String(32), nullable=False, default="")
    model = Column(String(80), nullable=False, default="")
    latency_ms = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class BrainProviderLogRecord(Base):
    """Phase 16.1 Cloud Brain per-provider call and failover telemetry."""

    __tablename__ = "brain_provider_logs"

    id = Column(String(64), primary_key=True)
    provider = Column(String(32), nullable=False)
    model = Column(String(80), nullable=False, default="")
    status = Column(String(24), nullable=False)
    latency_ms = Column(Integer, nullable=False, default=0)
    error = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class BrainSettingRecord(Base):
    """Phase 16.1 Cloud Brain server-side non-secret settings."""

    __tablename__ = "brain_settings"

    key = Column(String(64), primary_key=True)
    value = Column(Text, nullable=False, default="")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class ExecutionTaskRecord(Base):
    """Phase 16.5 Digital Hands structured task plan."""

    __tablename__ = "execution_tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False, default="")
    status = Column(String(24), nullable=False, default="PLANNED")
    plan_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class ExecutionProposalRecord(Base):
    """Phase 16.5 Digital Hands approval-gated action proposal."""

    __tablename__ = "execution_proposals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    action = Column(String(64), nullable=False)
    payload_json = Column(Text, nullable=False)
    payload_sha256 = Column(String(64), nullable=False, default="")
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    result_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class ExecutionAuditRecord(Base):
    """Phase 16.5 Digital Hands append-only audit event."""

    __tablename__ = "execution_audit"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event = Column(String(48), nullable=False)
    proposal_id = Column(Integer, nullable=True, index=True)
    details_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


