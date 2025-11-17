"""Action panel for workflow buttons."""

from __future__ import annotations

from textual import on
from textual.containers import Vertical
from textual.widgets import Button, Label


class ActionPanel(Vertical):
    """Panel with action buttons for workflow."""

    def __init__(self, **kwargs) -> None:
        """Initialize action panel."""
        super().__init__(**kwargs)
        self._selected_device_id: str | None = None
        self._selected_case_id: str | None = None

    def compose(self):
        """Compose action panel."""
        yield Label("Actions", classes="panel-title")
        yield Button("New Case", id="btn_new_case", variant="primary")
        yield Button("Select Case", id="btn_select_case", variant="default")
        yield Button("Image Device", id="btn_image", variant="primary", disabled=True)
        yield Button("Analyze Device", id="btn_analyze", variant="primary", disabled=True)
        yield Button("Create Sandbox", id="btn_sandbox", variant="default", disabled=True)
        yield Button("View Log", id="btn_view_log", variant="default")
        yield Button("Configuration", id="btn_config", variant="default")

    def set_selected_device(self, device_id: str | None) -> None:
        """Update selected device and enable/disable buttons."""
        self._selected_device_id = device_id
        has_device = device_id is not None
        has_case = self._selected_case_id is not None
        
        self.query_one("#btn_image", Button).disabled = not (has_device and has_case)
        self.query_one("#btn_analyze", Button).disabled = not (has_device and has_case)
        self.query_one("#btn_sandbox", Button).disabled = not (has_device and has_case)

    def set_selected_case(self, case_id: str | None) -> None:
        """Update selected case and enable/disable buttons."""
        self._selected_case_id = case_id
        has_device = self._selected_device_id is not None
        has_case = case_id is not None
        
        self.query_one("#btn_image", Button).disabled = not (has_device and has_case)
        self.query_one("#btn_analyze", Button).disabled = not (has_device and has_case)
        self.query_one("#btn_sandbox", Button).disabled = not (has_device and has_case)

