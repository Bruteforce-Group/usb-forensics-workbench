"""Evidence log panel."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from textual import on
from textual.message import Message
from textual.widgets import RichLog


class ProgressUpdateMessage(Message):
    """Message for updating progress bar."""

    def __init__(self, operation_id: str, progress: dict[str, Any]) -> None:
        """Initialize progress update message."""
        super().__init__()
        self.operation_id = operation_id
        self.progress = progress


class LogPanel(RichLog):
    """Panel showing evidence log entries with progress bars."""

    def __init__(self, **kwargs) -> None:
        """Initialize log panel."""
        if "id" not in kwargs:
            kwargs["id"] = "log_panel"
        if "markup" not in kwargs:
            kwargs["markup"] = True
        if "wrap" not in kwargs:
            kwargs["wrap"] = True
        super().__init__(**kwargs)
        self._current_case_id: str | None = None
        self._last_entry_count: int = 0
        self._progress_trackers: dict[str, dict[str, Any]] = {}
        self._auto_update_task: asyncio.Task | None = None

    def on_mount(self) -> None:
        """Start auto-update task on mount."""
        self._start_auto_update()

    def on_unmount(self) -> None:
        """Stop auto-update task on unmount."""
        self._stop_auto_update()

    def _start_auto_update(self) -> None:
        """Start periodic auto-update task."""
        if self._auto_update_task is None or self._auto_update_task.done():
            self._auto_update_task = asyncio.create_task(self._auto_update_loop())

    def _stop_auto_update(self) -> None:
        """Stop auto-update task."""
        if self._auto_update_task and not self._auto_update_task.done():
            self._auto_update_task.cancel()

    async def _auto_update_loop(self) -> None:
        """Periodically check for new log entries."""
        while True:
            try:
                await asyncio.sleep(1.0)  # Check every second
                if self._current_case_id:
                    self._check_for_new_entries()
            except asyncio.CancelledError:
                break
            except Exception:
                # Ignore errors in update loop
                pass

    def _check_for_new_entries(self) -> None:
        """Check for new evidence log entries and update display."""
        if not self._current_case_id:
            return
        try:
            from usb_fw.core.logging_utils import get_evidence_logger

            evidence_logger = get_evidence_logger(self._current_case_id)
            entries = evidence_logger.get_recent_entries(limit=200)
            current_count = len(entries)

            # If new entries, refresh display
            if current_count != self._last_entry_count:
                self._last_entry_count = current_count
                self._refresh_display()
        except Exception:
            # Ignore errors
            pass

    def _refresh_display(self) -> None:
        """Refresh the entire log display."""
        if not self._current_case_id:
            return
        try:
            from usb_fw.core.logging_utils import get_evidence_logger

            evidence_logger = get_evidence_logger(self._current_case_id)
            entries = evidence_logger.get_recent_entries(limit=200)
            
            # Clear and rebuild
            self.clear()
            for entry in entries:
                self.add_entry(entry)
            
            # Add any active progress bars
            for operation_id, progress_info in self._progress_trackers.items():
                self._render_progress_bar(operation_id, progress_info)
        except Exception:
            # Ignore errors
            pass

    def add_entry(self, entry: dict) -> None:
        """Add evidence log entry."""
        timestamp = entry.get("timestamp_local", "")[:19]  # Truncate to seconds
        action = entry.get("action", "unknown")
        actor = entry.get("actor", "system")
        params = entry.get("parameters", {})
        operation_id = entry.get("operation_id")

        # Format entry
        if action == "note":
            self.write(f"[dim]{timestamp}[/dim] [cyan]NOTE[/cyan]: {params.get('note', '')}")
        elif "imaging" in action.lower():
            if "started" in action.lower():
                self.write(f"[dim]{timestamp}[/dim] [yellow]IMAGING[/yellow]: Started imaging {params.get('device_path', 'device')}")
            elif "completed" in action.lower():
                self.write(f"[dim]{timestamp}[/dim] [green]IMAGING[/green]: Completed - {params.get('image_path', 'image')}")
            elif "failed" in action.lower():
                self.write(f"[dim]{timestamp}[/dim] [red]IMAGING[/red]: Failed - {params.get('error', 'unknown error')}")
            else:
                self.write(f"[dim]{timestamp}[/dim] [yellow]IMAGING[/yellow]: {action}")
        elif "sandbox" in action.lower():
            self.write(f"[dim]{timestamp}[/dim] [green]SANDBOX[/green]: {action}")
        elif "error_agent" in action.lower():
            note = params.get("note", "")
            if "✅" in note or "Auto-fixed" in note:
                self.write(f"[dim]{timestamp}[/dim] [green]ERROR AGENT[/green]: {note}")
            elif "⚠️" in note or "Warning" in note:
                self.write(f"[dim]{timestamp}[/dim] [yellow]ERROR AGENT[/yellow]: {note}")
            elif "🔧" in note or "Attempting" in note:
                self.write(f"[dim]{timestamp}[/dim] [cyan]ERROR AGENT[/cyan]: {note}")
            else:
                self.write(f"[dim]{timestamp}[/dim] [blue]ERROR AGENT[/blue]: {note}")
        elif "hash" in action.lower():
            if "started" in action.lower():
                self.write(f"[dim]{timestamp}[/dim] [blue]HASH[/blue]: Computing {params.get('algorithm', 'hash')}...")
            elif "completed" in action.lower():
                self.write(f"[dim]{timestamp}[/dim] [green]HASH[/green]: {params.get('algorithm', 'hash').upper()} = {params.get('hash_value', '')[:16]}...")
            else:
                self.write(f"[dim]{timestamp}[/dim] [blue]HASH[/blue]: {action}")
        else:
            self.write(f"[dim]{timestamp}[/dim] [white]{action}[/white]")

    def update_from_case(self, case_id: str | None, limit: int = 100) -> None:
        """Update log entries from case."""
        self._current_case_id = case_id
        if not case_id:
            self.clear()
            self._last_entry_count = 0
            return
        from usb_fw.core.logging_utils import get_evidence_logger

        evidence_logger = get_evidence_logger(case_id)
        entries = evidence_logger.get_recent_entries(limit=limit)
        self._last_entry_count = len(entries)
        self.clear()
        for entry in entries:
            self.add_entry(entry)
        
        # Start auto-update if not already running
        self._start_auto_update()

    def update_progress(self, operation_id: str, progress: dict[str, Any]) -> None:
        """Update progress bar for an operation."""
        self._progress_trackers[operation_id] = progress
        self._render_progress_bar(operation_id, progress)

    def complete_progress(self, operation_id: str) -> None:
        """Remove progress bar when operation completes."""
        if operation_id in self._progress_trackers:
            del self._progress_trackers[operation_id]
            # Refresh display to remove progress bar
            self._refresh_display()

    def _render_progress_bar(self, operation_id: str, progress: dict[str, Any]) -> None:
        """Render a progress bar for an operation."""
        try:
            percentage = progress.get("percentage", 0.0)
            bytes_read = progress.get("bytes_read", 0)
            total_bytes = progress.get("total_bytes", 0)
            status = progress.get("status", "running")
            operation_type = progress.get("type", "operation")

            # Format bytes
            def format_bytes(b: int) -> str:
                if b == 0:
                    return "0 B"
                for unit in ["B", "KB", "MB", "GB", "TB"]:
                    if b < 1024.0:
                        return f"{b:.1f} {unit}"
                    b /= 1024.0
                return f"{b:.1f} PB"

            bytes_str = f"{format_bytes(bytes_read)} / {format_bytes(total_bytes)}" if total_bytes > 0 else format_bytes(bytes_read)
            
            # Create progress bar (40 chars wide to fit in panel)
            bar_width = 40
            filled = max(0, min(bar_width, int(bar_width * percentage / 100)))
            bar = "█" * filled + "░" * (bar_width - filled)
            
            # Color and status text based on status
            if status == "completed" or status == "success":
                color = "green"
                status_text = "COMPLETED"
            elif status == "error" or status == "failed":
                color = "red"
                status_text = "FAILED"
            elif status == "hashing":
                color = "blue"
                status_text = "HASHING"
            else:
                color = "yellow"
                status_text = "RUNNING"
            
            # Write progress line - append to end, auto-refresh will handle cleanup
            progress_line = f"[dim]{datetime.now().strftime('%H:%M:%S')}[/dim] [{color}]{operation_type.upper()}[/{color}] [{status_text}]: [{color}]{bar}[/{color}] {percentage:.1f}% ({bytes_str})"
            
            # Append progress line
            self.write(progress_line)
            
            # If completed, remove from trackers after a delay
            if status in ("completed", "success", "error", "failed"):
                # Schedule removal after 5 seconds using set_timer
                def remove_later() -> None:
                    self._remove_progress_after_delay(operation_id)
                self.set_timer(5.0, remove_later)
        except Exception:
            # Ignore errors in progress rendering
            pass
    
    def _remove_progress_after_delay(self, operation_id: str) -> None:
        """Remove progress tracker after delay."""
        if operation_id in self._progress_trackers:
            del self._progress_trackers[operation_id]
            self._refresh_display()

    @on(ProgressUpdateMessage)
    def on_progress_update(self, event: ProgressUpdateMessage) -> None:
        """Handle progress update message."""
        self.update_progress(event.operation_id, event.progress)

