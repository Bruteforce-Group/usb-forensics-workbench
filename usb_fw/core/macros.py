"""Macro system for reusable workflows."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Callable

from usb_fw.core.models import Macro, MacroParameter, Operation
from usb_fw.infra.db import (
    create_macro,
    create_operation,
    get_macro,
    list_macros as db_list_macros,
)


class MacroError(Exception):
    """Macro execution error."""

    pass


def run_macro(name: str, args: dict[str, str], dispatcher: Callable[[str], None]) -> None:
    """Run a macro with given arguments."""
    macro = get_macro(name)
    if not macro:
        raise MacroError(f"Macro '{name}' not found")

    # Validate parameters
    provided_params = set(args.keys())
    required_params = {p.name for p in macro.parameters if p.required}
    missing_params = required_params - provided_params

    # Fill defaults
    for param in macro.parameters:
        if param.name not in args and param.default is not None:
            args[param.name] = param.default

    # Check if still missing required params
    provided_params = set(args.keys())
    missing_params = required_params - provided_params
    if missing_params:
        raise MacroError(f"Missing required parameters: {', '.join(missing_params)}")

    # Create operation for macro run with unique ID
    import uuid
    correlation_id = f"macro_{name}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
    operation = Operation(
        id=correlation_id,
        case_id=None,
        type="macro_run",
        started_at=datetime.utcnow(),
        status="running",
        correlation_id=correlation_id,
        details_json=json.dumps({"macro_name": name, "args": args}),
    )
    create_operation(operation)

    # Execute steps
    try:
        for step in macro.steps:
            try:
                # Format step with args
                step_text = step.format(**args)
                dispatcher(step_text)
            except KeyError as e:
                raise MacroError(f"Macro step references unknown parameter: {e}")

        # Update operation
        from usb_fw.infra.db import update_operation

        update_operation(
            correlation_id,
            status="success",
            completed_at=datetime.utcnow(),
        )
    except Exception as e:
        from usb_fw.infra.db import update_operation

        update_operation(
            correlation_id,
            status="error",
            completed_at=datetime.utcnow(),
            details_json=json.dumps({"error": str(e)}),
        )
        raise


def list_macros() -> list[Macro]:
    """List all macros."""
    return db_list_macros()


def seed_default_macros() -> None:
    """Seed default DFIR macros if they don't exist."""
    defaults = [
        Macro(
            name="quick_image",
            description="Image a USB device into a case and hash it with SHA-256",
            parameters=[
                MacroParameter(name="dev", description="Device ID", required=True),
                MacroParameter(name="case", description="Case ID", required=True),
                MacroParameter(name="label", description="Image label", required=False, default=""),
            ],
            steps=["image dev {dev} to case {case} hash=sha256 label={label}"],
        ),
        Macro(
            name="quick_triage",
            description="Image the device, then create a sandbox for quick triage",
            parameters=[
                MacroParameter(name="dev", description="Device ID", required=True),
                MacroParameter(name="case", description="Case ID", required=True),
            ],
            steps=[
                "image dev {dev} to case {case} hash=sha256",
                "sandbox create last_image_for_case {case} case {case}",
                'log note Quick triage macro run for device {dev} in case {case}',
            ],
        ),
        Macro(
            name="hash_verify_all",
            description="Recompute and verify hashes of all images in a case",
            parameters=[
                MacroParameter(name="case", description="Case ID", required=True),
            ],
            steps=["image verify all case {case}"],
        ),
        Macro(
            name="sandbox_triage_image",
            description="Create a sandbox for a specific image and run basic triage commands",
            parameters=[
                MacroParameter(name="case", description="Case ID", required=True),
                MacroParameter(name="image", description="Image ID or name", required=True),
            ],
            steps=[
                "sandbox create image {image} case {case}",
                'sandbox exec last_sandbox_for_case {case} "ls -lah /case/images"',
                'log note Basic sandbox triage for image {image} in case {case}',
            ],
        ),
        Macro(
            name="case_export_bundle",
            description="Export a case as a portable bundle",
            parameters=[
                MacroParameter(name="case", description="Case ID", required=True),
                MacroParameter(name="path", description="Export path", required=True),
            ],
            steps=[
                "case export {case} to {path}",
                'log note Case {case} exported to {path}',
            ],
        ),
    ]

    for macro in defaults:
        existing = get_macro(macro.name)
        if not existing:
            create_macro(macro)

