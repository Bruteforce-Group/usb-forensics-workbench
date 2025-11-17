"""Sandbox sessions panel."""

from __future__ import annotations

from textual.widgets import DataTable

from usb_fw.core.models import SandboxSession


class SessionsPanel(DataTable):
    """Panel showing sandbox sessions."""

    def __init__(self, **kwargs) -> None:
        """Initialize sessions panel."""
        super().__init__(**kwargs)
        self.add_columns("SessionID", "CaseID", "Target", "ContainerState")
        self.cursor_type = "row"
        self._sessions: dict[str, SandboxSession] = {}

    def update_sessions(self, sessions: list[SandboxSession]) -> None:
        """Update sessions list."""
        self.clear()
        self._sessions = {}
        for session in sessions:
            self._sessions[session.id] = session
            target = session.device_usb_id or session.image_id or "N/A"
            self.add_row(
                session.id[:12] + "...",  # Truncate long IDs
                session.case_id,
                target,
                session.status,
                key=session.id,
            )

    def get_selected_session(self, row_key: str | None = None) -> SandboxSession | None:
        """Get currently selected session."""
        if row_key is None:
            # Try to get from cursor_row if available
            try:
                if hasattr(self, 'cursor_row') and self.cursor_row is not None:
                    # Get row data and extract session ID from first column
                    row_data = self.get_row_at(self.cursor_row)
                    if row_data:
                        # First column contains truncated session ID, need to find full ID
                        # The key stored is the full session ID
                        # We need to match by finding the session with matching prefix
                        truncated_id = str(row_data[0])
                        for session_id, session in self._sessions.items():
                            if session_id.startswith(truncated_id.replace("...", "")):
                                row_key = session_id
                                break
                        else:
                            return None
                    else:
                        return None
                else:
                    return None
            except (AttributeError, IndexError, TypeError):
                return None
        return self._sessions.get(row_key)

