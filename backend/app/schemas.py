from typing import Optional

from pydantic import BaseModel, Field


class SettingsIn(BaseModel):
    provider: Optional[str] = None
    model: Optional[str] = None
    workspace_root: Optional[str] = None
    vision_model: Optional[str] = None  # "" = operator provider default vision model
    operator_provider: Optional[str] = None  # "" = same as chat provider
    operator_mode: Optional[str] = None  # ask | auto
    operator_max_steps: Optional[int] = Field(default=None, ge=1, le=100)
    tts_voice: Optional[str] = None      # edge-tts voice id (allowlisted)
    speech_lang: Optional[str] = None    # en-IN | ta-IN (mic recognition)
    brain_autostart: Optional[bool] = None  # start downloaded brain on boot (default on)
    brain_engine: Optional[str] = None  # cpu | gpu (Vulkan build + offload)
    weather_city: Optional[str] = None  # v0.6.0 weather city ("" = ask Sir)


class TestProviderIn(BaseModel):
    provider: Optional[str] = None  # default: chat provider
    model: Optional[str] = None


class ChatIn(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: Optional[int] = None


class MemoryIn(BaseModel):
    key: str = Field(min_length=1)
    value: str


class ProjectIn(BaseModel):
    name: str = Field(min_length=1)
    path: str = Field(min_length=1)
    description: Optional[str] = ""


class ProjectAskIn(BaseModel):
    question: str = Field(min_length=1)


class AgentRunIn(BaseModel):
    input: str = Field(min_length=1)
    url: Optional[str] = None
    path: Optional[str] = None


class TaskIn(BaseModel):
    title: str = Field(min_length=1)
    description: Optional[str] = ""
    agent: Optional[str] = "general"


class AutomationIn(BaseModel):
    name: str = Field(min_length=1)
    description: Optional[str] = ""
    schedule_minutes: int = Field(ge=1)
    action_type: str = "status_check"
    payload: Optional[str] = ""


class AutomationPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    schedule_minutes: Optional[int] = Field(default=None, ge=1)
    action_type: Optional[str] = None
    payload: Optional[str] = None
    enabled: Optional[bool] = None


class ResearchIn(BaseModel):
    query: Optional[str] = None
    url: Optional[str] = None


class BrowserFetchIn(BaseModel):
    url: str = Field(min_length=1)


class OperatorActionIn(BaseModel):
    action: str = Field(min_length=1)
    params: dict = Field(default_factory=dict)
    approved: bool = False


class BrainModelIn(BaseModel):
    model_id: str = Field(min_length=1, max_length=64)
    # Download endpoint only: start automatically when download finishes
    # (same as POST /api/brain/download-and-start).
    start_after: bool = False


class OperatorRunIn(BaseModel):
    goal: str = Field(min_length=1)
    mode: Optional[str] = None  # ask | auto (default from settings)
    max_steps: Optional[int] = Field(default=None, ge=1, le=100)
    demo: bool = False


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    voice: Optional[str] = None  # allowlisted edge-tts voice id
