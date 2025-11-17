"""Main application layout."""

from __future__ import annotations

from textual.containers import Container, Horizontal, Vertical
from textual.widgets import Footer, Header

from usb_fw.ui.action_panel import ActionPanel
from usb_fw.ui.case_panel import CasePanel
from usb_fw.ui.console import Console
from usb_fw.ui.device_panel import DevicePanel
from usb_fw.ui.log_panel import LogPanel
from usb_fw.ui.sessions_panel import SessionsPanel


class MainLayout(Container):
    """Main application layout."""

    def compose(self) -> ComposeResult:
        """Compose main layout."""
        yield Header(show_clock=True)
        with Horizontal():
            with Vertical():
                yield CasePanel(id="case_panel")
                yield DevicePanel(id="device_panel")
                yield SessionsPanel(id="sessions_panel")
            with Vertical():
                yield ActionPanel(id="action_panel")
                yield LogPanel(id="log_panel")
        yield Console(id="console")
        yield Footer()

