from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from .db import Base


def utcnow():
    return datetime.now(timezone.utc)


class Setting(Base):
    __tablename__ = "settings"
    key = Column(String, primary_key=True)
    value = Column(Text, nullable=False, default="")


class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(Integer, primary_key=True)
    title = Column(String, default="New conversation")
    created_at = Column(DateTime(timezone=True), default=utcnow)
    messages = relationship("Message", back_populates="conversation",
                            cascade="all, delete-orphan", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False)
    role = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    conversation = relationship("Conversation", back_populates="messages")


class Memory(Base):
    __tablename__ = "memories"
    id = Column(Integer, primary_key=True)
    key = Column(String, nullable=False)
    value = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    path = Column(String, nullable=False)
    description = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Task(Base):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True)
    title = Column(String, nullable=False)
    description = Column(Text, default="")
    agent = Column(String, default="general")
    status = Column(String, default="Pending")
    progress = Column(Integer, default=0)
    steps_json = Column(Text, default="[]")
    result = Column(Text, default="")
    payload_json = Column(Text, default="{}")  # internal: url/path/pending action
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Automation(Base):
    __tablename__ = "automations"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    description = Column(Text, default="")
    schedule_minutes = Column(Integer, nullable=False, default=60)
    action_type = Column(String, nullable=False, default="status_check")
    payload = Column(Text, default="")
    enabled = Column(Boolean, default=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    next_run_at = Column(DateTime(timezone=True), nullable=True)
    run_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    action = Column(String, nullable=False)
    detail = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class OperatorRun(Base):
    """One autonomous computer-operator run (agent loop)."""
    __tablename__ = "operator_runs"
    id = Column(Integer, primary_key=True)
    goal = Column(Text, nullable=False)
    mode = Column(String, default="ask")  # ask | auto
    # running | waiting_approval | paused | completed | failed | stopped
    status = Column(String, default="running")
    max_steps = Column(Integer, default=25)
    step_count = Column(Integer, default=0)
    summary = Column(Text, default="")
    error = Column(Text, default="")
    provider = Column(String, default="")
    model = Column(String, default="")
    demo = Column(Boolean, default=False)
    pending_step_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    steps = relationship("OperatorStep", back_populates="run",
                         cascade="all, delete-orphan", order_by="OperatorStep.idx")


class OperatorStep(Base):
    """One planned/executed step inside an OperatorRun."""
    __tablename__ = "operator_steps"
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey("operator_runs.id"), nullable=False)
    idx = Column(Integer, nullable=False)
    thought = Column(Text, default="")
    action = Column(String, nullable=False)
    params_json = Column(Text, default="{}")
    risk = Column(String, default="safe")  # safe | risky
    risk_reason = Column(Text, default="")
    # proposed | waiting_approval | executed | rejected | error | skipped
    status = Column(String, default="proposed")
    result = Column(Text, default="")
    screenshot_b64 = Column(Text, nullable=True)  # post-action thumbnail (jpeg b64)
    # Per-step timing + spoken-style narration (v0.5.1). planning_ms is
    # the screenshot->plan (vision) time; duration_ms is execution only
    # (approval waiting is NOT counted, so Ask mode does not look slow).
    # action may be "click+type_text+press_key" for a batched step, with
    # params_json = {"actions": [{action, params}, ...]}.
    duration_ms = Column(Integer, nullable=True)
    planning_ms = Column(Integer, nullable=True)
    narration = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)
    run = relationship("OperatorRun", back_populates="steps")


class OperatorActionLog(Base):
    """Audit log for manual operator actions and run steps."""
    __tablename__ = "operator_action_logs"
    id = Column(Integer, primary_key=True)
    action = Column(String, nullable=False)
    params_json = Column(Text, default="{}")  # secrets redacted before storing
    risk = Column(String, default="safe")
    status = Column(String, default="executed")  # executed|needs_approval|blocked|error
    result = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Reminder(Base):
    """v0.6.0 reminder/timer. New table: create_all() adds it to
    existing databases in place, no migration of old rows needed.
    status: pending -> due (scheduler) -> announced via
    GET /api/reminders/due (announced_at set) ; cancelled by Sir."""
    __tablename__ = "reminders"
    id = Column(Integer, primary_key=True)
    text = Column(Text, nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, default="pending")
    created_at = Column(DateTime(timezone=True), default=utcnow)
    announced_at = Column(DateTime(timezone=True), nullable=True)
    # v0.6.0 Call Me: optionally phone Sir when this reminder is due
    # (only when Call Me auto-triggers are enabled + guards pass).
    call_on_due = Column(Boolean, default=False)


class CallMeActivity(Base):
    """v0.6.0 Call Me (agentring) call/message activity. Transcripts
    are stored here; the API key never is."""
    __tablename__ = "callme_activity"
    id = Column(Integer, primary_key=True)
    kind = Column(String, default="call")  # call | message
    state = Column(String, default="pending")  # pending|done|failed
    reason = Column(Text, default="")
    transcript = Column(Text, default="")
    detail = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)
    finished_at = Column(DateTime(timezone=True), nullable=True)
