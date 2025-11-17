"""Core data models for cases, devices, images, operations, and macros."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class Case(BaseModel):
    """Case model."""

    id: str
    display_name: str | None = None
    description: str | None = None
    status: str = "open"  # open, closed, archived
    created_at: datetime
    updated_at: datetime
    root_path: str | None = None


class Device(BaseModel):
    """Device model."""

    id: str
    usb_id: str
    serial: str | None = None
    description: str
    first_seen_at: datetime
    last_seen_at: datetime
    notes: str | None = None


class Image(BaseModel):
    """Image model."""

    id: str
    case_id: str
    device_usb_id: str
    image_path: str
    created_at: datetime
    size_bytes: int
    hash_sha256: str | None = None
    hash_md5: str | None = None
    label: str | None = None


class Operation(BaseModel):
    """Operation model."""

    id: str
    case_id: str | None = None
    device_usb_id: str | None = None
    image_id: str | None = None
    type: str  # imaging, hashing, sandbox_start, sandbox_stop, macro_run, agent_plan, etc.
    started_at: datetime
    completed_at: datetime | None = None
    status: str = "pending"  # pending, running, success, error
    details_json: str | None = None
    correlation_id: str | None = None


class Macro(BaseModel):
    """Macro model."""

    name: str
    description: str
    parameters: list[MacroParameter]
    steps: list[str]
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MacroParameter(BaseModel):
    """Macro parameter definition."""

    name: str
    description: str
    required: bool = True
    default: str | None = None


class SandboxSession(BaseModel):
    """Sandbox session model."""

    id: str
    case_id: str
    device_usb_id: str | None = None
    image_id: str | None = None
    container_id: str | None = None
    status: str = "creating"  # creating, running, stopped, error
    created_at: datetime
    notes: str | None = None


class SandboxInfo(BaseModel):
    """Sandbox container information."""

    sandbox_id: str
    container_id: str
    case_id: str
    status: str


class SandboxStatus(BaseModel):
    """Sandbox status information."""

    sandbox_id: str
    container_id: str | None
    status: str
    running: bool


class ExecResult(BaseModel):
    """Execution result from sandbox command."""

    exit_code: int
    stdout: str
    stderr: str
    success: bool = Field(default_factory=lambda: False)

    def __init__(self, **data: Any) -> None:
        super().__init__(**data)
        if "success" not in data:
            self.success = self.exit_code == 0

