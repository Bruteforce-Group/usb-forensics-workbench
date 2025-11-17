"""Command parser and dispatcher for console commands."""

from __future__ import annotations

import re
import shutil
import tarfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from usb_fw.config import get_settings
from usb_fw.core.agent import AgentContext, plan_actions
from usb_fw.core.imaging import ImagingError, image_device, verify_image_hashes
from usb_fw.core.logging_utils import get_evidence_logger
from usb_fw.core.macros import MacroError, run_macro, seed_default_macros
from usb_fw.core.models import Case, Device, Operation
from usb_fw.core.sandbox import SandboxError, create_sandbox_for_device, create_sandbox_for_image, exec_tool, stop_sandbox
from usb_fw.core.usb_backend import UsbDevice, get_usb_backend
from usb_fw.infra.db import (
    create_case,
    create_device,
    create_operation,
    get_case,
    get_device,
    get_image,
    get_last_image_for_case,
    get_last_sandbox_for_case,
    get_macro,
    get_sandbox_session,
    link_device_to_case,
    list_cases,
    list_images_for_case,
    list_sandbox_sessions,
    update_operation,
)


class CommandError(Exception):
    """Command execution error."""

    pass


class CommandDispatcher:
    """Command dispatcher for parsing and executing commands."""

    def __init__(self, progress_callback: Callable[[str, dict], None] | None = None) -> None:
        """Initialize command dispatcher."""
        self.current_case_id: str | None = None
        self.selected_device_id: str | None = None
        self.selected_image_id: str | None = None
        self.usb_backend = get_usb_backend()
        self.progress_callback = progress_callback
        # Seed default macros on startup
        seed_default_macros()

    def dispatch(self, command: str) -> str:
        """Dispatch a command and return result message."""
        command = command.strip()
        if not command:
            return ""

        # Handle agent commands
        if command.startswith("agent:"):
            return self._handle_agent_command(command[6:].strip())

        # Parse command
        parts = command.split()
        if not parts:
            return "Empty command"

        # Normalize all parts to lowercase for case-insensitive matching
        parts_lower = [p.lower() for p in parts]
        cmd_name = parts_lower[0]

        try:
            if cmd_name == "new" and len(parts_lower) > 1 and parts_lower[1] == "case":
                return self._cmd_new_case(parts[2:])  # Use original parts for values
            elif cmd_name == "use" and len(parts_lower) > 1 and parts_lower[1] == "case":
                return self._cmd_use_case(parts[2:])
            elif cmd_name == "list" and len(parts_lower) > 1 and parts_lower[1] == "cases":
                return self._cmd_list_cases()
            elif cmd_name == "case":
                return self._cmd_case(parts[1:])
            elif cmd_name == "list" and len(parts_lower) > 1 and parts_lower[1] == "devices":
                return self._cmd_list_devices()
            elif cmd_name == "select" and len(parts_lower) > 1 and parts_lower[1] == "dev":
                return self._cmd_select_device(parts[2:])
            elif cmd_name == "image":
                return self._cmd_image(parts[1:])
            elif cmd_name == "sandbox":
                return self._cmd_sandbox(parts[1:])
            elif cmd_name == "macro":
                return self._cmd_macro(parts[1:])
            elif cmd_name == "log":
                return self._cmd_log(parts[1:])
            elif cmd_name == "help" or cmd_name == "?":
                return self._cmd_help()
            elif cmd_name == "quit" or cmd_name == "exit" or cmd_name == "q":
                return "quit"
            else:
                return f"Unknown command: {cmd_name}. Type 'help' for available commands."
        except CommandError as e:
            return f"Error: {str(e)}"
        except Exception as e:
            return f"Unexpected error: {str(e)}"

    def _handle_agent_command(self, natural_command: str) -> str:
        """Handle agent command."""
        ctx = AgentContext(
            current_case_id=self.current_case_id,
            selected_device_id=self.selected_device_id,
            selected_image_id=self.selected_image_id,
        )
        actions = plan_actions(natural_command, ctx)

        results = []
        for action in actions:
            if action.type == "command" and action.command:
                result = self.dispatch(action.command)
                results.append(result)
            elif action.type == "macro" and action.macro_name:
                try:
                    run_macro(action.macro_name, action.macro_args or {}, self.dispatch)
                    results.append(f"Macro '{action.macro_name}' executed")
                except MacroError as e:
                    results.append(f"Macro error: {str(e)}")

        # Log agent plan
        if self.current_case_id:
            evidence_logger = get_evidence_logger(self.current_case_id)
            evidence_logger.log(
                action="agent_plan",
                actor="agent",
                parameters={"command": natural_command, "actions_count": len(actions)},
            )

        return "\n".join(results) if results else "No actions planned"

    def _cmd_new_case(self, args: list[str]) -> str:
        """Create new case."""
        if not args:
            raise CommandError("Case ID required")
        case_id = args[0]
        display_name = None
        # Parse display_name="..." if present
        for arg in args[1:]:
            if arg.startswith('display_name="') and arg.endswith('"'):
                display_name = arg[14:-1]

        if get_case(case_id):
            raise CommandError(f"Case {case_id} already exists")

        now = datetime.utcnow()
        case = Case(
            id=case_id,
            display_name=display_name,
            description=None,
            status="open",
            created_at=now,
            updated_at=now,
            root_path=str(get_settings().resolved_cases_dir() / case_id),
        )
        create_case(case)

        # Create case directories
        case_dir = get_settings().resolved_cases_dir() / case_id
        (case_dir / "images").mkdir(parents=True, exist_ok=True)
        (case_dir / "artifacts").mkdir(parents=True, exist_ok=True)
        (case_dir / "sandbox").mkdir(parents=True, exist_ok=True)
        (case_dir / "logs").mkdir(parents=True, exist_ok=True)
        (case_dir / "meta").mkdir(parents=True, exist_ok=True)

        # Log evidence
        evidence_logger = get_evidence_logger(case_id)
        evidence_logger.log(action="case_created", actor="user", parameters={"case_id": case_id})

        return f"Case '{case_id}' created"

    def _cmd_use_case(self, args: list[str]) -> str:
        """Set current case."""
        if not args:
            raise CommandError("Case ID required")
        case_id = args[0]
        if not get_case(case_id):
            raise CommandError(f"Case {case_id} not found")
        self.current_case_id = case_id
        return f"Using case: {case_id}"

    def _cmd_list_cases(self) -> str:
        """List all cases."""
        cases = list_cases()
        if not cases:
            return "No cases found"
        lines = ["Cases:"]
        for case in cases:
            marker = " *" if case.id == self.current_case_id else ""
            lines.append(f"  {case.id}{marker} - {case.display_name or case.id} ({case.status})")
        return "\n".join(lines)

    def _cmd_case(self, args: list[str]) -> str:
        """Case subcommands."""
        if not args:
            raise CommandError("Case subcommand required")
        subcmd = args[0].lower()

        if subcmd == "show":
            if len(args) < 2:
                raise CommandError("Case ID required")
            case = get_case(args[1])
            if not case:
                return f"Case {args[1]} not found"
            return f"Case: {case.id}\n  Display Name: {case.display_name or 'N/A'}\n  Status: {case.status}\n  Created: {case.created_at}"

        elif subcmd == "export":
            if len(args) < 4 or args[2].lower() != "to":
                raise CommandError("Usage: case export <case-id> to <path>")
            case_id = args[1]
            export_path = args[3]
            return self._export_case(case_id, export_path)

        elif subcmd == "import":
            if len(args) < 2:
                raise CommandError("Usage: case import <path>")
            import_path = args[1]
            return self._import_case(import_path)

        else:
            raise CommandError(f"Unknown case subcommand: {subcmd}")

    def _cmd_list_devices(self) -> str:
        """List USB devices."""
        devices = self.usb_backend.list_devices()
        if not devices:
            return "No USB devices found"
        lines = ["USB Devices:"]
        for dev in devices:
            marker = " *" if dev.id == self.selected_device_id else ""
            size_gb = dev.size_bytes / (1024**3)
            lines.append(f"  {dev.id}{marker} - {dev.description} ({size_gb:.2f} GB)")
        return "\n".join(lines)

    def _cmd_select_device(self, args: list[str]) -> str:
        """Select device."""
        if not args:
            raise CommandError("Device ID required")
        device_id = args[0]
        devices = self.usb_backend.list_devices()
        if not any(d.id == device_id for d in devices):
            raise CommandError(f"Device {device_id} not found")
        self.selected_device_id = device_id
        return f"Selected device: {device_id}"

    def _cmd_image(self, args: list[str]) -> str:
        """Image command."""
        if not args:
            raise CommandError("Usage: image dev <id> to case <case-id> [label=<name>] [hash=sha256,md5] OR image verify all case <case-id>")

        subcmd = args[0].lower() if args[0] else ""

        if subcmd == "dev":
            # Parse: dev <id> to case <case-id> [label=...] [hash=...]
            if len(args) < 5 or args[2].lower() != "to" or args[3].lower() != "case":
                raise CommandError("Usage: image dev <id> to case <case-id> [label=<name>] [hash=sha256,md5]")

            device_id = args[1]
            case_id = args[4]
            label = None
            hash_algorithms = ["sha256"]

            for arg in args[5:]:
                if arg.startswith("label="):
                    label = arg[6:]
                elif arg.startswith("hash="):
                    hash_algorithms = arg[5:].split(",")

            # Get device
            devices = self.usb_backend.list_devices()
            device = next((d for d in devices if d.id == device_id), None)
            if not device:
                raise CommandError(f"Device {device_id} not found")

            # Create progress callback wrapper
            def progress_wrapper(progress: ImagingProgress) -> None:
                """Wrap ImagingProgress into dict for callback."""
                if self.progress_callback:
                    operation_id = f"img_{case_id}_{device_id}"
                    self.progress_callback(operation_id, {
                        "percentage": progress.percentage,
                        "bytes_read": progress.bytes_read,
                        "total_bytes": progress.total_bytes,
                        "status": progress.status,
                        "type": "imaging",
                    })

            # Image device
            try:
                import logging
                logger = logging.getLogger(__name__)
                logger.info(f"Calling image_device for device {device_id}, case {case_id}")
                logger.debug(f"Device path: {device.system_path}, size: {device.size_bytes}")
                
                image = image_device(
                    device, 
                    case_id, 
                    label=label, 
                    hash_algorithms=hash_algorithms,
                    progress_callback=progress_wrapper
                )
                logger.info(f"Image device call completed, image ID: {image.id}")
                return f"Imaging device {device_id} to case {case_id}... (Image ID: {image.id})"
            except ImagingError as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"ImagingError: {e}")
                raise CommandError(str(e))
            except Exception as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.exception(f"Unexpected error during imaging: {e}")
                import traceback
                logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
                raise CommandError(f"Imaging failed: {e}")

        elif subcmd == "verify":
            # Parse: verify all case <case-id>
            if len(args) < 4 or args[1].lower() != "all" or args[2].lower() != "case":
                raise CommandError("Usage: image verify all case <case-id>")

            case_id = args[3]
            if not get_case(case_id):
                raise CommandError(f"Case {case_id} not found")

            results = verify_image_hashes(case_id)
            if not results:
                return f"No images found in case {case_id}"

            lines = [f"Hash verification for case {case_id}:"]
            for result in results:
                status = result.get("status", "unknown")
                image_id = result.get("image_id", "unknown")
                sha256_match = result.get("sha256_match")
                md5_match = result.get("md5_match")

                if status == "verified":
                    lines.append(f"  {image_id}: ✓ Verified")
                elif status == "mismatch":
                    lines.append(f"  {image_id}: ✗ Mismatch")
                    if sha256_match is False:
                        lines.append(f"    SHA-256 mismatch")
                    if md5_match is False:
                        lines.append(f"    MD5 mismatch")
                else:
                    lines.append(f"  {image_id}: {status}")

            return "\n".join(lines)

        else:
            raise CommandError(f"Unknown image subcommand: {subcmd}. Use 'dev' or 'verify'")

    def _cmd_sandbox(self, args: list[str]) -> str:
        """Sandbox commands."""
        if not args:
            raise CommandError("Sandbox subcommand required")
        subcmd = args[0].lower() if args[0] else ""

        if subcmd == "create":
            return self._cmd_sandbox_create(args[1:])
        elif subcmd == "list":
            return self._cmd_sandbox_list()
        elif subcmd == "stop":
            if len(args) < 2:
                raise CommandError("Session ID required")
            stop_sandbox(args[1])
            return f"Sandbox {args[1]} stopped"
        elif subcmd == "exec":
            return self._cmd_sandbox_exec(args[1:])
        else:
            raise CommandError(f"Unknown sandbox subcommand: {subcmd}")

    def _cmd_sandbox_create(self, args: list[str]) -> str:
        """Create sandbox."""
        if len(args) < 4 or args[2].lower() != "case":
            raise CommandError("Usage: sandbox create <dev|image|last_image_for_case> <id> case <case-id>")

        target_type = args[0].lower()
        target_id = args[1]
        case_id = args[3]

        # Check if sandbox image exists
        from usb_fw.infra.containers import check_sandbox_image_exists
        from usb_fw.config import get_settings
        
        settings = get_settings()
        if not check_sandbox_image_exists():
            raise CommandError(
                f"Sandbox Docker image '{settings.docker_sandbox_image}' not found. "
                f"Please build it first:\n  docker build -f Dockerfile.sandbox -t {settings.docker_sandbox_image} ."
            )

        if target_type == "dev":
            create_sandbox_for_device(case_id, target_id)
            return f"Sandbox created for device {target_id} in case {case_id}"
        elif target_type == "image":
            create_sandbox_for_image(case_id, target_id)
            return f"Sandbox created for image {target_id} in case {case_id}"
        elif target_type == "last_image_for_case":
            image = get_last_image_for_case(case_id)
            if not image:
                raise CommandError(f"No images found for case {case_id}")
            create_sandbox_for_image(case_id, image.id)
            return f"Sandbox created for last image in case {case_id}"
        else:
            raise CommandError(f"Unknown target type: {target_type}")

    def _cmd_sandbox_list(self) -> str:
        """List sandbox sessions."""
        sessions = list_sandbox_sessions()
        if not sessions:
            return "No sandbox sessions"
        lines = ["Sandbox Sessions:"]
        for session in sessions:
            lines.append(f"  {session.id} - Case: {session.case_id} ({session.status})")
        return "\n".join(lines)

    def _cmd_sandbox_exec(self, args: list[str]) -> str:
        """Execute command in sandbox."""
        if len(args) < 2:
            raise CommandError("Usage: sandbox exec <session-id|last_sandbox_for_case> <case-id> <command...>")

        session_id_or_special = args[0]
        if session_id_or_special.lower() == "last_sandbox_for_case":
            if len(args) < 3:
                raise CommandError("Usage: sandbox exec last_sandbox_for_case <case-id> <command...>")
            case_id = args[1]
            session = get_last_sandbox_for_case(case_id)
            if not session:
                raise CommandError(f"No sandbox found for case {case_id}")
            session_id = session.id
            command = args[2:]
        else:
            session_id = session_id_or_special
            command = args[1:]

        if not command:
            raise CommandError("Command required")

        result = exec_tool(session_id, command)
        return result

    def _cmd_macro(self, args: list[str]) -> str:
        """Macro commands."""
        if not args:
            raise CommandError("Macro subcommand required")
        subcmd = args[0].lower() if args[0] else ""

        if subcmd == "list":
            from usb_fw.core.macros import list_macros

            macros = list_macros()
            if not macros:
                return "No macros defined"
            lines = ["Macros:"]
            for macro in macros:
                lines.append(f"  {macro.name}: {macro.description}")
            return "\n".join(lines)

        elif subcmd == "show":
            if len(args) < 2:
                raise CommandError("Macro name required")
            macro = get_macro(args[1])
            if not macro:
                return f"Macro '{args[1]}' not found"
            lines = [f"Macro: {macro.name}", f"Description: {macro.description}", "Parameters:"]
            for param in macro.parameters:
                req = "required" if param.required else "optional"
                lines.append(f"  {param.name}: {param.description} ({req})")
            lines.append("Steps:")
            for step in macro.steps:
                lines.append(f"  {step}")
            return "\n".join(lines)

        elif subcmd == "run":
            if len(args) < 2:
                raise CommandError("Macro name required")
            macro_name = args[1]
            # Parse key=value arguments
            macro_args = {}
            for arg in args[2:]:
                if "=" in arg:
                    key, value = arg.split("=", 1)
                    macro_args[key] = value
            try:
                run_macro(macro_name, macro_args, self.dispatch)
                return f"Macro '{macro_name}' executed"
            except MacroError as e:
                raise CommandError(str(e))

        else:
            raise CommandError(f"Unknown macro subcommand: {subcmd}")

    def _cmd_help(self) -> str:
        """Show help message."""
        help_text = """[bold]Available Commands[/bold]

[bold cyan]Case Management[/bold cyan]
  [green]new case[/green] <case-id>
    Create a new case
  [green]use case[/green] <case-id>
    Set current case
  [green]list cases[/green]
    List all cases
  [green]case show[/green] <case-id>
    Show case details
  [green]case export[/green] <case-id> to <path>
    Export case bundle

[bold cyan]Device Management[/bold cyan]
  [green]list devices[/green]
    List USB devices
  [green]select dev[/green] <device-id>
    Select a device

[bold cyan]Evidence Logging[/bold cyan]
  [green]log note[/green] <text>
    Add a note to evidence log
  [green]log show[/green] [tail=N]
    Show evidence log entries

[bold cyan]Imaging[/bold cyan]
  [green]image dev[/green] <id> to case <case-id> [label=<name>] [hash=sha256,md5]
    Image a USB device
  [green]image verify[/green] all case <case-id>
    Verify all image hashes

[bold cyan]Sandbox[/bold cyan]
  [green]sandbox list[/green]
    List sandbox sessions
  [green]sandbox create[/green] <target> <id> case <case-id>
    Create sandbox (target: dev/image/last_image_for_case)
  [green]sandbox exec[/green] <session-id> <command>
    Execute command in sandbox
  [green]sandbox stop[/green] <session-id>
    Stop sandbox session

[bold cyan]Macros[/bold cyan]
  [green]macro list[/green]
    List available macros
  [green]macro show[/green] <macro-name>
    Show macro details
  [green]macro run[/green] <macro> <params>
    Execute a macro
    Example: macro run quick_image dev=dev5 case=TEST-001

[bold cyan]Other[/bold cyan]
  [green]help[/green], [green]?[/green]
    Show this help message
  [green]quit[/green], [green]exit[/green], [green]q[/green]
    Exit application

[dim]For more information, see REVIEW_GUIDE.md[/dim]"""
        return help_text.strip()

    def _cmd_log(self, args: list[str]) -> str:
        """Log commands."""
        if not args:
            raise CommandError("Log subcommand required")
        subcmd = args[0].lower() if args[0] else ""

        if subcmd == "note":
            if not self.current_case_id:
                raise CommandError("No case selected. Use 'use case <case-id>' first")
            note_text = " ".join(args[1:])
            evidence_logger = get_evidence_logger(self.current_case_id)
            evidence_logger.log(action="note", actor="user", parameters={"note": note_text})
            return f"Note logged: {note_text}"

        elif subcmd == "show":
            case_id = self.current_case_id
            tail = 50
            # Parse optional filters
            i = 1
            while i < len(args):
                if args[i] == "case" and i + 1 < len(args):
                    case_id = args[i + 1]
                    i += 2
                elif args[i].startswith("tail="):
                    tail = int(args[i][5:])
                    i += 1
                else:
                    i += 1

            if not case_id:
                raise CommandError("No case specified or selected")
            evidence_logger = get_evidence_logger(case_id)
            entries = evidence_logger.get_recent_entries(limit=tail)
            if not entries:
                return "No log entries"
            lines = ["Evidence Log:"]
            for entry in entries[-tail:]:
                lines.append(f"  [{entry['timestamp_local']}] {entry['action']} - {entry.get('parameters', {})}")
            return "\n".join(lines)

        else:
            raise CommandError(f"Unknown log subcommand: {subcmd}")

    def _export_case(self, case_id: str, export_path: str) -> str:
        """Export case as bundle."""
        case = get_case(case_id)
        if not case:
            raise CommandError(f"Case {case_id} not found")

        case_dir = get_settings().resolved_cases_dir() / case_id
        if not case_dir.exists():
            raise CommandError(f"Case directory not found: {case_dir}")

        export_path_obj = Path(export_path).expanduser()
        if export_path_obj.suffix != ".tar.gz":
            export_path_obj = Path(str(export_path_obj) + ".tar.gz")

        # Create manifest
        images = list_images_for_case(case_id)
        manifest = {
            "case_id": case.id,
            "display_name": case.display_name,
            "description": case.description,
            "status": case.status,
            "created_at": case.created_at.isoformat(),
            "images": [
                {
                    "id": img.id,
                    "image_path": img.image_path,
                    "size_bytes": img.size_bytes,
                    "hash_sha256": img.hash_sha256,
                    "hash_md5": img.hash_md5,
                    "label": img.label,
                }
                for img in images
            ],
        }

        # Write manifest
        meta_dir = case_dir / "meta"
        meta_dir.mkdir(exist_ok=True)
        import json

        with open(meta_dir / "case_manifest.json", "w") as f:
            json.dump(manifest, f, indent=2)

        # Create tar.gz
        with tarfile.open(export_path_obj, "w:gz") as tar:
            tar.add(case_dir, arcname=case_id)

        # Log
        operation_id = f"export_{case_id}_{datetime.utcnow().isoformat()}"
        operation = Operation(
            id=operation_id,
            case_id=case_id,
            type="case_export",
            started_at=datetime.utcnow(),
            completed_at=datetime.utcnow(),
            status="success",
            details_json=json.dumps({"export_path": str(export_path_obj)}),
        )
        create_operation(operation)

        evidence_logger = get_evidence_logger(case_id)
        evidence_logger.log(
            action="case_export",
            actor="user",
            operation_id=operation_id,
            parameters={"export_path": str(export_path_obj)},
        )

        return f"Case {case_id} exported to {export_path_obj}"

    def _import_case(self, import_path: str) -> str:
        """Import case from bundle."""
        import_path_obj = Path(import_path).expanduser()
        if not import_path_obj.exists():
            raise CommandError(f"Import file not found: {import_path}")

        # Extract to temp location first
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            with tarfile.open(import_path_obj, "r:gz") as tar:
                tar.extractall(tmpdir)

            # Find case directory
            tmp_path = Path(tmpdir)
            case_dirs = [d for d in tmp_path.iterdir() if d.is_dir()]
            if not case_dirs:
                raise CommandError("No case directory found in bundle")
            extracted_case_dir = case_dirs[0]
            case_id = extracted_case_dir.name

            # Load manifest
            manifest_path = extracted_case_dir / "meta" / "case_manifest.json"
            if not manifest_path.exists():
                raise CommandError("Case manifest not found")

            import json

            with open(manifest_path) as f:
                manifest = json.load(f)

            # Check for conflicts
            existing_case = get_case(case_id)
            if existing_case:
                case_id = f"{case_id}_imported_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"

            # Copy to cases directory
            settings = get_settings()
            target_case_dir = settings.resolved_cases_dir() / case_id
            shutil.copytree(extracted_case_dir, target_case_dir)

            # Create case record
            case = Case(
                id=case_id,
                display_name=manifest.get("display_name"),
                description=manifest.get("description"),
                status=manifest.get("status", "open"),
                created_at=datetime.fromisoformat(manifest["created_at"]),
                updated_at=datetime.utcnow(),
                root_path=str(target_case_dir),
            )
            create_case(case)

            # Verify hashes
            verify_image_hashes(case_id)

            # Log
            operation_id = f"import_{case_id}_{datetime.utcnow().isoformat()}"
            operation = Operation(
                id=operation_id,
                case_id=case_id,
                type="case_import",
                started_at=datetime.utcnow(),
                completed_at=datetime.utcnow(),
                status="success",
                details_json=json.dumps({"import_path": str(import_path_obj)}),
            )
            create_operation(operation)

            evidence_logger = get_evidence_logger(case_id)
            evidence_logger.log(
                action="case_import",
                actor="user",
                operation_id=operation_id,
                parameters={"import_path": str(import_path_obj)},
            )

            return f"Case {case_id} imported from {import_path_obj}"


def get_settings() -> Any:
    """Get settings (avoid circular import)."""
    from usb_fw.config import get_settings

    return get_settings()

