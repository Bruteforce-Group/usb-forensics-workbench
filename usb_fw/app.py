"""Main application entry point."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.message import Message
from textual.widgets import Button, DataTable, Footer, Header

from usb_fw.config import get_settings
from usb_fw.core.commands import CommandDispatcher
from usb_fw.core.logging_utils import setup_logging
from usb_fw.core.usb_backend import UsbEvent, get_usb_backend
from usb_fw.core.logging_utils import get_evidence_logger
from usb_fw.infra.db import (
    create_case,
    create_device,
    get_case,
    link_device_to_case,
    list_cases,
    list_sandbox_sessions,
)
from usb_fw.core.models import Device
from usb_fw.core.usb_backend import UsbDevice
from usb_fw.ui.action_panel import ActionPanel
from usb_fw.ui.case_panel import CasePanel
from usb_fw.ui.console import Console
from usb_fw.ui.device_panel import DevicePanel
from usb_fw.ui.config_screen import ConfigScreen
from usb_fw.ui.dialogs import NewCaseDialog, NewDeviceDialog, SelectCaseDialog
from usb_fw.ui.layout import MainLayout
from usb_fw.ui.log_panel import LogPanel
from usb_fw.ui.sessions_panel import SessionsPanel


class DeviceAddedMessage(Message):
    """Message for device added event."""

    def __init__(self, device: UsbDevice) -> None:
        """Initialize message."""
        super().__init__()
        self.device = device


class USBForensicsApp(App):
    """USB Forensics Workbench application."""

    CSS = """
    Screen {
        background: $surface;
    }
    
    #case_panel {
        height: 20%;
        border: solid $primary;
    }
    
    #device_panel {
        height: 40%;
        border: solid $primary;
    }
    
    #sessions_panel {
        height: 40%;
        border: solid $primary;
    }
    
    #action_panel {
        width: 25;
        border: solid $primary;
    }
    
    #log_panel {
        border: solid $primary;
    }
    
    #console {
        border: solid $primary;
        height: 3;
    }
    
    .dialog {
        width: 60;
        height: auto;
        border: solid $primary;
        background: $surface;
        padding: 1;
    }
    
    .dialog-title {
        text-style: bold;
        margin-bottom: 1;
    }
    
    /* Configuration screen styles */
    #config_scroll {
        height: 1fr;
        scrollbar-gutter: stable;
    }
    
    .section-title {
        text-style: bold;
        margin-top: 1;
        margin-bottom: 1;
        color: $accent;
    }
    
    .config-row {
        height: 3;
        margin: 1;
        layout: horizontal;
    }
    
    .config-label {
        width: 30;
        margin-right: 1;
    }
    
    .readonly-value {
        color: $text-muted;
        margin: 1;
    }
    
    .panel-title {
        text-style: bold;
        margin: 1;
    }
    
    #action_panel Button {
        width: 100%;
        margin: 1;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit", priority=True),
        Binding("ctrl+c", "quit", "Quit", priority=True),
    ]

    def __init__(self) -> None:
        """Initialize application."""
        super().__init__()
        self._error_agent: Any = None
        # Create progress callback that posts messages to log panel
        def progress_callback(operation_id: str, progress: dict) -> None:
            """Callback to update log panel with progress."""
            try:
                import logging
                logger = logging.getLogger(__name__)
                logger.debug(f"Progress callback: {operation_id}, progress: {progress}")
                from usb_fw.ui.log_panel import ProgressUpdateMessage
                # Use call_from_thread to safely post message from background thread
                self.call_from_thread(self.post_message, ProgressUpdateMessage(operation_id, progress))
            except Exception as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.exception(f"Error in progress callback: {e}")
                # Don't fail silently - log the error
        
        self.dispatcher = CommandDispatcher(progress_callback=progress_callback)
        self.usb_backend = get_usb_backend()
        self._operations_in_progress = 0

    def compose(self) -> ComposeResult:
        """Compose application UI."""
        yield MainLayout()

    def on_mount(self) -> None:
        """Called when app is mounted."""
        import logging
        import threading
        from pathlib import Path
        logger = logging.getLogger(__name__)
        try:
            logger.debug("App mounting...")
            # Initialize logging
            setup_logging()
            logger.debug("Logging initialized")
            
            # Start error agent if enabled (dev mode only)
            settings = get_settings()
            if settings.env == "dev":
                try:
                    from usb_fw.core.error_agent import ErrorAgent
                    log_file = settings.base_dir.expanduser() / "logs" / "usb_fw.log"
                    codebase_path = Path(__file__).parent.parent.parent
                    
                    # Get evidence logger for UI logging (use current case if available)
                    evidence_logger = None
                    if self.dispatcher.current_case_id:
                        evidence_logger = get_evidence_logger(self.dispatcher.current_case_id)
                    
                    self._error_agent = ErrorAgent(log_file, codebase_path, evidence_logger)
                    # Start agent in background thread
                    agent_thread = threading.Thread(
                        target=self._error_agent.watch_logs,
                        args=(1.0,),
                        daemon=True,
                        name="ErrorAgent"
                    )
                    agent_thread.start()
                    logger.info("Error agent started - watching for errors and auto-fixing")
                    
                    # Log to UI if case is selected
                    if evidence_logger:
                        evidence_logger.log(
                            action="error_agent_started",
                            actor="system",
                            parameters={"note": "Error agent started - watching for errors and auto-fixing"},
                        )
                except Exception as e:
                    logger.warning(f"Could not start error agent: {e}")

            # Start USB device watching
            logger.debug("Starting USB device watcher")
            self.usb_backend.watch_devices(self._on_usb_event)

            # Initial case list
            logger.debug("Updating initial UI state")
            self._update_case_list()

            # Initial device list
            self._update_device_list()

            # Initial sessions list
            self._update_sessions_list()

            # Set focus to console
            self.query_one(Console).focus()
            logger.info("Application mounted successfully")
        except Exception as e:
            # Log error with full traceback
            logger.exception("Error during app mount")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Initialization error: {e}", severity="error")
            raise  # Re-raise to trigger exception hook

    def _update_device_list(self) -> None:
        """Update device panel with current devices."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.debug("Updating device list")
            devices = self.usb_backend.list_devices()
            logger.debug(f"Found {len(devices)} devices")
            device_panel = self.query_one(DevicePanel)
            device_panel.update_devices(devices)
            logger.debug("Device list updated successfully")
        except Exception as e:
            logger.exception("Error updating device list")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            # Don't crash, just log the error

    def _update_case_list(self) -> None:
        """Update case panel."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.debug("Updating case list")
            cases = list_cases()
            logger.debug(f"Found {len(cases)} cases, current: {self.dispatcher.current_case_id}")
            case_panel = self.query_one(CasePanel)
            case_panel.update_cases(cases, self.dispatcher.current_case_id)
            logger.debug("Case list updated successfully")
        except Exception as e:
            logger.exception("Error updating case list")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            # Don't crash, just log the error

    def _update_sessions_list(self) -> None:
        """Update sessions panel."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.debug("Updating sessions list")
            sessions = list_sandbox_sessions()
            logger.debug(f"Found {len(sessions)} sandbox sessions")
            sessions_panel = self.query_one(SessionsPanel)
            sessions_panel.update_sessions(sessions)
            logger.debug("Sessions list updated successfully")
        except Exception as e:
            logger.exception("Error updating sessions list")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            # Don't crash, just log the error

    def _on_usb_event(self, event: UsbEvent) -> None:
        """Handle USB device event."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.debug(f"USB event received: {event.type} - {event.device.id if event.device else 'None'}")
            if event.type == "added":
                # Schedule async handling via message
                self.post_message(DeviceAddedMessage(device=event.device))
            elif event.type == "removed":
                self._update_device_list()
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.exception("Error handling USB event")
            # Don't crash on USB event errors

    @on(DeviceAddedMessage)
    async def handle_device_added(self, message: DeviceAddedMessage) -> None:
        """Handle device added message."""
        await self._handle_new_device(message.device)

    async def _handle_new_device(self, device: UsbDevice) -> None:
        """Handle new device detection."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info(f"Handling new device: {device.id} - {device.description}")
            # Store device in DB
            now = datetime.utcnow()
            db_device = Device(
                id=device.id,
                usb_id=device.id,
                serial=device.serial,
                description=device.description,
                first_seen_at=now,
                last_seen_at=now,
            )
            create_device(db_device)

            # Show dialog
            device_info = {
                "id": device.id,
                "size": f"{device.size_bytes / (1024**3):.2f} GB",
                "description": device.description,
                "serial": device.serial or "N/A",
            }
            dialog = NewDeviceDialog(device_info)
            action = await self.push_screen(dialog)

            if not action:
                return

            case_id = self.dispatcher.current_case_id

            if action == "ignore":
                # Just log
                if case_id:
                    evidence_logger = get_evidence_logger(case_id)
                    evidence_logger.log(
                        action="device_ignored",
                        actor="user",
                        device_id=device.id,
                        parameters={"device_id": device.id},
                    )
            elif action == "trust":
                # Whitelist device (store in config/DB)
                if case_id:
                    link_device_to_case(case_id, device.id)
                    evidence_logger = get_evidence_logger(case_id)
                    evidence_logger.log(
                        action="device_trusted",
                        actor="user",
                        device_id=device.id,
                    )
            elif action == "analyze":
                # Run triage macro if case exists
                if case_id:
                    from usb_fw.core.macros import run_macro

                    try:
                        run_macro("quick_triage", {"dev": device.id, "case": case_id}, self.dispatcher.dispatch)
                    except Exception as e:
                        self.notify(f"Analysis failed: {e}", severity="error")
            elif action == "image":
                if not case_id:
                    self.notify("No case selected. Use 'use case <case-id>' first", severity="error")
                    return
                # Trigger imaging
                result = self.dispatcher.dispatch(f"image dev {device.id} to case {case_id} hash=sha256")
                self.notify(result)
            elif action == "sandbox":
                if not case_id:
                    self.notify("No case selected. Use 'use case <case-id>' first", severity="error")
                    return
                # Create sandbox
                result = self.dispatcher.dispatch(f"sandbox create dev {device.id} case {case_id}")
                self.notify(result)

            self._update_device_list()
        except Exception as e:
            logger.exception("Error handling USB event")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error handling device: {e}", severity="error")

    @on(Console.Submitted)
    def on_console_submitted(self, event: Console.Submitted) -> None:
        """Handle console command submission."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            command = event.value.strip()
            logger.debug(f"Console command received: {command}")
            if not command:
                return

            if command.lower() in ("q", "quit", "exit"):
                self.action_quit()
                return

            # Dispatch command
            result = self.dispatcher.dispatch(command)
            if result:
                if result == "quit":
                    self.action_quit()
                    return
                
                # Display help and long outputs in log panel instead of notification
                if command.lower() in ("help", "?") or len(result) > 200:
                    log_panel = self.query_one("#log_panel", LogPanel)
                    log_panel.clear()
                    # Write help text line by line - RichLog will handle wrapping
                    for line in result.split('\n'):
                        log_panel.write(line)
                    self.notify("Help displayed in log panel", timeout=2)
                else:
                    self.notify(result, timeout=5)

            # Update UI
            self._update_case_list()
            self._update_device_list()
            self._update_sessions_list()
            
            # Sync action panel state with dispatcher
            action_panel = self.query_one(ActionPanel)
            action_panel.set_selected_device(self.dispatcher.selected_device_id)
            action_panel.set_selected_case(self.dispatcher.current_case_id)

            # Update log if case is selected (but not if we just displayed help)
            if self.dispatcher.current_case_id and command.lower() not in ("help", "?"):
                log_panel = self.query_one("#log_panel", LogPanel)
                log_panel.update_from_case(self.dispatcher.current_case_id)

            # Clear console
            event.control.value = ""
            logger.debug("Console command completed successfully")
        except Exception as e:
            logger.exception("Error handling console command")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error executing command: {e}", severity="error")

    def action_quit(self) -> None:
        """Handle quit action."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info("Quit action triggered")
            if self._operations_in_progress > 0:
                logger.warning(f"Operations in progress: {self._operations_in_progress}")
                # Show confirmation
                self.notify("Operations in progress. Press 'q' again to force quit.", severity="warning")
                return

            logger.debug("Stopping USB backend")
            self.usb_backend.stop_watch()
            logger.info("Application exiting")
            self.exit()
        except Exception as e:
            logger.exception("Error during quit")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            # Force exit even if there's an error
            self.exit()

    # Mouse click handlers

    @on(DataTable.RowSelected, "#device_panel")
    def on_device_selected(self, event: DataTable.RowSelected) -> None:
        """Handle device row selection."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.debug(f"Device row selected: cursor_row={event.cursor_row}, row_key={event.row_key}")
            device_panel = self.query_one(DevicePanel)
            
            # Get the actual key using cursor_row from the event
            # Get the row data at the cursor position - first column is device ID
            try:
                row_data = device_panel.get_row_at(event.cursor_row)
                if row_data:
                    # First column is the device ID
                    row_key_str = str(row_data[0])
                    logger.debug(f"Extracted row_key from row data: {row_key_str}")
                else:
                    logger.warning("No row data at cursor position")
                    return
            except Exception as e:
                logger.warning(f"Failed to get row_key from cursor_row: {e}")
                return
            
            logger.debug(f"Looking up device with row_key: {row_key_str}")
            device = device_panel.get_selected_device(row_key=row_key_str)
            if device:
                logger.info(f"Device selected: {device.id}")
                self.dispatcher.selected_device_id = device.id
                action_panel = self.query_one(ActionPanel)
                action_panel.set_selected_device(device.id)
                self.notify(f"Selected device: {device.id}", timeout=2)
            else:
                logger.warning(f"Device not found for row_key: {row_key_str}")
                logger.debug(f"Available devices in panel: {list(device_panel._devices.keys())}")
        except Exception as e:
            logger.exception("Error handling device selection")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error selecting device: {e}", severity="error")

    @on(DataTable.RowSelected, "#case_panel")
    def on_case_selected(self, event: DataTable.RowSelected) -> None:
        """Handle case row selection."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.debug(f"Case row selected: cursor_row={event.cursor_row}, row_key={event.row_key}")
            case_panel = self.query_one(CasePanel)
            
            # Get the actual key using cursor_row from the event
            # The row_key in the event is a RowKey object, but we can get the actual key
            # by accessing the row data at cursor_row and using the key we stored
            try:
                # Get the row data at the cursor position
                # The first column contains the case ID (with optional * marker)
                row_data = case_panel.get_row_at(event.cursor_row)
                if row_data:
                    # First column is the case ID (may have * marker)
                    case_id_display = str(row_data[0])
                    # Remove the * marker if present
                    row_key_str = case_id_display.replace(" *", "").strip()
                    logger.debug(f"Extracted row_key from row data: {row_key_str}")
                else:
                    raise ValueError("No row data at cursor position")
            except Exception as e:
                logger.warning(f"Failed to get row_key from cursor_row: {e}")
                # Fallback: iterate through rows to find the one at cursor_row
                try:
                    for row_idx in range(case_panel.row_count):
                        if row_idx == event.cursor_row:
                            row_data = case_panel.get_row_at(row_idx)
                            if row_data:
                                case_id_display = str(row_data[0])
                                row_key_str = case_id_display.replace(" *", "").strip()
                                logger.debug(f"Found row_key via iteration: {row_key_str}")
                                break
                    else:
                        logger.error("Could not find row at cursor position")
                        return
                except Exception as fallback_e:
                    logger.error(f"Fallback method also failed: {fallback_e}")
                    return
            
            logger.debug(f"Looking up case with row_key: {row_key_str}")
            case = case_panel.get_selected_case(row_key=row_key_str)
            if case:
                logger.info(f"Case selected: {case.id}")
                self.dispatcher.current_case_id = case.id
                action_panel = self.query_one(ActionPanel)
                action_panel.set_selected_case(case.id)
                self._update_case_list()
                self._update_sessions_list()
                # Update log panel
                log_panel = self.query_one(LogPanel)
                log_panel.update_from_case(case.id)
                self.notify(f"Selected case: {case.id}", timeout=2)
            else:
                logger.warning(f"Case not found for row_key: {row_key_str}")
                logger.debug(f"Available cases in panel: {list(case_panel._cases.keys())}")
        except Exception as e:
            logger.exception("Error handling case selection")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error selecting case: {e}", severity="error")

    @on(Button.Pressed, "#btn_new_case")
    async def on_new_case_button(self, event: Button.Pressed) -> None:
        """Handle new case button."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info("New case button pressed")
            dialog = NewCaseDialog()
            case_id = await self.push_screen(dialog)
            if case_id:
                logger.debug(f"Creating case: {case_id}")
                result = self.dispatcher.dispatch(f"new case {case_id}")
                self.notify(result, timeout=3)
                self._update_case_list()
                # Auto-select the new case
                logger.debug(f"Selecting case: {case_id}")
                self.dispatcher.dispatch(f"use case {case_id}")
                self._update_case_list()
                action_panel = self.query_one(ActionPanel)
                action_panel.set_selected_case(case_id)
                logger.info(f"Case {case_id} created and selected successfully")
        except Exception as e:
            logger.exception("Error in new case button handler")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error creating case: {e}", severity="error")

    @on(Button.Pressed, "#btn_select_case")
    async def on_select_case_button(self, event: Button.Pressed) -> None:
        """Handle select case button."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info("Select case button pressed")
            cases = list_cases()
            if not cases:
                logger.warning("No cases available")
                self.notify("No cases available. Create a new case first.", severity="warning")
                return
            logger.debug(f"Found {len(cases)} cases for selection")
            case_list = [(case.id, case.status) for case in cases]
            logger.debug(f"Creating SelectCaseDialog with {len(case_list)} cases")
            dialog = SelectCaseDialog(case_list)
            logger.debug("Pushing dialog screen...")
            try:
                case_id = await self.push_screen(dialog)
                logger.debug(f"Dialog returned: {case_id} (type: {type(case_id)})")
            except Exception as dialog_error:
                logger.exception(f"Error during dialog interaction: {dialog_error}")
                import traceback
                logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
                self.notify(f"Error opening case selection dialog: {dialog_error}", severity="error")
                return
            
            if case_id:
                logger.debug(f"User selected case: {case_id}")
                result = self.dispatcher.dispatch(f"use case {case_id}")
                self.notify(result, timeout=2)
                self._update_case_list()
                action_panel = self.query_one(ActionPanel)
                action_panel.set_selected_case(case_id)
                logger.info(f"Case {case_id} selected successfully")
            else:
                logger.debug("User cancelled case selection")
        except Exception as e:
            logger.exception("Error in select case button handler")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error selecting case: {e}", severity="error")

    @on(Button.Pressed, "#btn_image")
    def on_image_button(self, event: Button.Pressed) -> None:
        """Handle image button."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info("Image button pressed")
            device_id = self.dispatcher.selected_device_id
            case_id = self.dispatcher.current_case_id
            logger.debug(f"Device ID: {device_id}, Case ID: {case_id}")
            if not device_id or not case_id:
                logger.warning("Missing device or case selection")
                self.notify("Please select both a device and a case", severity="error")
                return
            
            # Get device to verify it exists
            devices = self.usb_backend.list_devices()
            device = next((d for d in devices if d.id == device_id), None)
            if not device:
                logger.error(f"Device {device_id} not found")
                self.notify(f"Device {device_id} not found", severity="error")
                return
            
            logger.info(f"Starting imaging: device={device_id}, case={case_id}, device_path={device.system_path}")
            
            # Update log panel to show we're starting
            log_panel = self.query_one("#log_panel", LogPanel)
            log_panel.update_from_case(case_id)
            
            logger.debug(f"Dispatching command: 'image dev {device_id} to case {case_id} hash=sha256'")
            try:
                result = self.dispatcher.dispatch(f"image dev {device_id} to case {case_id} hash=sha256")
                logger.info(f"Imaging command result: {result}")
                if result.startswith("Error:") or result.startswith("Unexpected error:"):
                    logger.error(f"Imaging command failed: {result}")
                    self.notify(f"Imaging failed: {result}", severity="error")
                else:
                    self.notify(f"Imaging started: {result}", timeout=5)
                self._update_device_list()
                self._update_sessions_list()
                logger.info("Imaging command dispatched successfully")
            except Exception as dispatch_error:
                logger.exception(f"Exception during dispatch: {dispatch_error}")
                import traceback
                logger.error(f"Dispatch traceback:\n{''.join(traceback.format_exc())}")
                self.notify(f"Error dispatching imaging command: {dispatch_error}", severity="error")
        except Exception as e:
            logger.exception("Error in image button handler")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error imaging device: {e}", severity="error")

    @on(Button.Pressed, "#btn_analyze")
    def on_analyze_button(self, event: Button.Pressed) -> None:
        """Handle analyze button."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info("Analyze button pressed")
            device_id = self.dispatcher.selected_device_id
            case_id = self.dispatcher.current_case_id
            logger.debug(f"Device ID: {device_id}, Case ID: {case_id}")
            if not device_id or not case_id:
                logger.warning("Missing device or case selection")
                self.notify("Please select both a device and a case", severity="error")
                return
            logger.info(f"Starting analysis: device={device_id}, case={case_id}")
            from usb_fw.core.macros import run_macro
            run_macro("quick_triage", {"dev": device_id, "case": case_id}, self.dispatcher.dispatch)
            self.notify("Analysis started (quick_triage macro)", timeout=3)
            self._update_device_list()
            self._update_sessions_list()
            logger.info("Analysis macro started successfully")
        except Exception as e:
            logger.exception("Error in analyze button handler")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error analyzing device: {e}", severity="error")

    @on(Button.Pressed, "#btn_sandbox")
    async def on_sandbox_button(self, event: Button.Pressed) -> None:
        """Handle sandbox button."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info("Sandbox button pressed")
            device_id = self.dispatcher.selected_device_id
            case_id = self.dispatcher.current_case_id
            logger.debug(f"Device ID: {device_id}, Case ID: {case_id}")
            if not device_id or not case_id:
                logger.warning("Missing device or case selection")
                self.notify("Please select both a device and a case", severity="error")
                return
            
            # Check if sandbox image exists
            from usb_fw.infra.containers import check_sandbox_image_exists, build_sandbox_image
            from usb_fw.config import get_settings
            from usb_fw.ui.dialogs import BuildSandboxDialog
            
            settings = get_settings()
            if not check_sandbox_image_exists():
                logger.info(f"Sandbox image '{settings.docker_sandbox_image}' not found, prompting user")
                dialog = BuildSandboxDialog(settings.docker_sandbox_image)
                should_build = await self.push_screen(dialog)
                
                if should_build:
                    logger.info("User confirmed sandbox image build")
                    self.notify("Building sandbox image... This may take a few minutes.", timeout=5)
                    
                    # Build the image (this may take a while)
                    success, message = build_sandbox_image()
                    if success:
                        self.notify("Sandbox image built successfully!", timeout=3)
                        logger.info("Sandbox image built successfully")
                    else:
                        self.notify(f"Failed to build sandbox image: {message[:100]}", severity="error")
                        logger.error(f"Failed to build sandbox image: {message}")
                        return
                else:
                    logger.info("User cancelled sandbox image build")
                    self.notify("Sandbox creation cancelled", timeout=2)
                    return
            
            logger.info(f"Creating sandbox: device={device_id}, case={case_id}")
            result = self.dispatcher.dispatch(f"sandbox create dev {device_id} case {case_id}")
            self.notify(result, timeout=3)
            self._update_sessions_list()
            logger.info("Sandbox creation command dispatched successfully")
        except Exception as e:
            logger.exception("Error in sandbox button handler")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error creating sandbox: {e}", severity="error")

    @on(Button.Pressed, "#btn_view_log")
    def on_view_log_button(self, event: Button.Pressed) -> None:
        """Handle view log button."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info("View log button pressed")
            case_id = self.dispatcher.current_case_id
            logger.debug(f"Current case ID: {case_id}")
            if not case_id:
                logger.warning("No case selected")
                self.notify("Please select a case first", severity="error")
                return
            logger.debug(f"Updating log panel for case: {case_id}")
            log_panel = self.query_one(LogPanel)
            log_panel.update_from_case(case_id)
            self.notify("Log updated", timeout=2)
            logger.info("Log panel updated successfully")
        except Exception as e:
            logger.exception("Error in view log button handler")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error viewing log: {e}", severity="error")

    @on(Button.Pressed, "#btn_config")
    async def on_config_button(self, event: Button.Pressed) -> None:
        """Handle configuration button."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info("Configuration button pressed")
            config_screen = ConfigScreen()
            try:
                result = await self.push_screen(config_screen)
                logger.debug(f"Config screen returned: {result}")
                if result:
                    logger.info("Configuration saved")
                    self.notify("Configuration saved. Some changes may require restart.", timeout=3)
                else:
                    logger.debug("Configuration dialog cancelled")
                # App should continue running - don't exit
                logger.debug("Returning from config button handler - app should continue")
            except Exception as screen_error:
                logger.exception(f"Error during config screen interaction: {screen_error}")
                import traceback
                logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
                self.notify(f"Error in configuration screen: {screen_error}", severity="error")
                # Don't exit - continue running
        except Exception as e:
            logger.exception("Error in configuration button handler")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error opening configuration: {e}", severity="error")
            # Don't exit - continue running


def main() -> None:
    """Main entry point."""
    import sys
    import logging
    import traceback
    
    # Setup logging first
    from usb_fw.core.logging_utils import setup_logging
    setup_logging()
    
    logger = logging.getLogger(__name__)
    logger.info("="*80)
    logger.info("USB Forensics Workbench starting")
    logger.info("="*80)
    
    try:
        logger.debug("Creating application instance")
        app = USBForensicsApp()
        logger.debug("Running application")
        app.run()
        logger.info("Application exited normally")
    except KeyboardInterrupt:
        # User pressed Ctrl+C, exit gracefully
        logger.info("Application interrupted by user (Ctrl+C)")
    except Exception as e:
        # Log error with full traceback
        logger.critical("="*80)
        logger.critical("FATAL ERROR IN APPLICATION")
        logger.critical("="*80)
        logger.critical(f"Exception type: {type(e).__name__}")
        logger.critical(f"Exception message: {str(e)}")
        logger.critical("Full traceback:")
        logger.exception("Traceback details:")
        
        # Also print to stderr for immediate visibility
        print("\n" + "="*80, file=sys.stderr)
        print("FATAL ERROR", file=sys.stderr)
        print("="*80, file=sys.stderr)
        print(f"Exception: {type(e).__name__}: {e}", file=sys.stderr)
        print("\nFull traceback:", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        print("="*80, file=sys.stderr)
        
        # Get log file location
        from usb_fw.config import get_settings
        settings = get_settings()
        log_file = settings.base_dir.expanduser() / "logs" / "usb_fw.log"
        print(f"\nFull error details logged to: {log_file}", file=sys.stderr)
        print("="*80 + "\n", file=sys.stderr)
        
        sys.exit(1)


if __name__ == "__main__":
    main()

