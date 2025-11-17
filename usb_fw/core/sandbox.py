"""Sandbox session management."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from usb_fw.core.models import SandboxSession
from usb_fw.infra.containers import ContainerBackend, get_container_backend
from usb_fw.infra.db import (
    create_sandbox_session,
    get_image,
    get_last_image_for_case,
    get_last_sandbox_for_case,
    get_sandbox_session,
    update_sandbox_session,
)
from usb_fw.core.logging_utils import get_evidence_logger


class SandboxError(Exception):
    """Sandbox operation error."""

    pass


def create_sandbox_for_image(case_id: str, image_id: str) -> SandboxSession:
    """Create sandbox session for an image."""
    image = get_image(image_id)
    if not image:
        raise SandboxError(f"Image {image_id} not found")

    if image.case_id != case_id:
        raise SandboxError(f"Image {image_id} does not belong to case {case_id}")

    from usb_fw.config import get_settings

    settings = get_settings()
    case_dir = settings.resolved_cases_dir() / case_id
    image_path = case_dir / image.image_path

    backend: ContainerBackend = get_container_backend()
    sandbox_info = backend.create_sandbox(case_id, image_path, None)

    session = SandboxSession(
        id=sandbox_info.sandbox_id,
        case_id=case_id,
        image_id=image_id,
        container_id=sandbox_info.container_id,
        status="running",
        created_at=datetime.utcnow(),
    )
    create_sandbox_session(session)
    update_sandbox_session(session.id, status="running", container_id=sandbox_info.container_id)

    # Log evidence
    evidence_logger = get_evidence_logger(case_id)
    evidence_logger.log(
        action="sandbox_created",
        actor="system",
        image_id=image_id,
        parameters={"sandbox_id": session.id, "container_id": sandbox_info.container_id},
    )

    return session


def create_sandbox_for_device(case_id: str, device_usb_id: str) -> SandboxSession:
    """Create sandbox session for a device (creates sandbox, device should be imaged separately)."""
    backend: ContainerBackend = get_container_backend()
    sandbox_info = backend.create_sandbox(case_id, None, None)

    session = SandboxSession(
        id=sandbox_info.sandbox_id,
        case_id=case_id,
        device_usb_id=device_usb_id,
        container_id=sandbox_info.container_id,
        status="running",
        created_at=datetime.utcnow(),
    )
    create_sandbox_session(session)
    update_sandbox_session(session.id, status="running", container_id=sandbox_info.container_id)

    # Log evidence
    evidence_logger = get_evidence_logger(case_id)
    evidence_logger.log(
        action="sandbox_created",
        actor="system",
        device_id=device_usb_id,
        parameters={"sandbox_id": session.id, "container_id": sandbox_info.container_id},
    )

    return session


def exec_tool(session_id: str, command: list[str]) -> str:
    """Execute command in sandbox session."""
    session = get_sandbox_session(session_id)
    if not session:
        raise SandboxError(f"Sandbox session {session_id} not found")

    backend: ContainerBackend = get_container_backend()
    result = backend.exec_in_sandbox(session_id, command)

    # Log evidence
    evidence_logger = get_evidence_logger(session.case_id)
    evidence_logger.log(
        action="sandbox_command_executed",
        actor="user",
        parameters={"sandbox_id": session_id, "command": " ".join(command), "exit_code": result.exit_code},
    )

    if not result.success:
        return f"Error (exit {result.exit_code}): {result.stderr}"
    return result.stdout


def stop_sandbox(session_id: str) -> None:
    """Stop sandbox session."""
    session = get_sandbox_session(session_id)
    if not session:
        raise SandboxError(f"Sandbox session {session_id} not found")

    backend: ContainerBackend = get_container_backend()
    backend.stop_sandbox(session_id)
    update_sandbox_session(session_id, status="stopped")

    # Log evidence
    evidence_logger = get_evidence_logger(session.case_id)
    evidence_logger.log(
        action="sandbox_stopped",
        actor="user",
        parameters={"sandbox_id": session_id},
    )

