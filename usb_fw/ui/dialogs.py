"""Modal dialogs for user interaction."""

from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import Container, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label


class NewDeviceDialog(ModalScreen[str]):
    """Dialog for new USB device detection."""

    def __init__(self, device_info: dict) -> None:
        """Initialize dialog with device info."""
        super().__init__()
        self.device_info = device_info

    def compose(self) -> ComposeResult:
        """Compose dialog."""
        with Container(classes="dialog"):
            with Vertical():
                yield Label("New USB Device Detected", classes="dialog-title")
                yield Label(f"DevID: {self.device_info.get('id', 'N/A')}")
                yield Label(f"Size: {self.device_info.get('size', 'N/A')}")
                yield Label(f"Description: {self.device_info.get('description', 'N/A')}")
                yield Label(f"Serial: {self.device_info.get('serial', 'N/A')}")
                with Horizontal():
                    yield Button("Ignore", id="ignore", variant="default")
                    yield Button("Trust", id="trust", variant="default")
                    yield Button("Analyze", id="analyze", variant="primary")
                    yield Button("Image", id="image", variant="primary")
                    yield Button("Sandbox", id="sandbox", variant="primary")
                    yield Button("Cancel", id="cancel", variant="default")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press."""
        self.dismiss(event.button.id)


class NewCaseDialog(ModalScreen[str]):
    """Dialog for creating a new case."""

    def compose(self) -> ComposeResult:
        """Compose dialog."""
        with Container(classes="dialog"):
            with Vertical():
                yield Label("Create New Case", classes="dialog-title")
                yield Input(placeholder="Case ID (e.g., CASE-001)", id="case_id_input")
                with Horizontal():
                    yield Button("Create", id="create", variant="primary")
                    yield Button("Cancel", id="cancel", variant="default")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press."""
        if event.button.id == "create":
            case_input = self.query_one("#case_id_input", Input)
            case_id = case_input.value.strip()
            if case_id:
                self.dismiss(case_id)
            else:
                self.notify("Case ID is required", severity="error")
        else:
            self.dismiss(None)

    def on_mount(self) -> None:
        """Focus input on mount."""
        self.query_one("#case_id_input", Input).focus()


class SelectCaseDialog(ModalScreen[str]):
    """Dialog for selecting a case."""
    
    # Prevent accidental dismissal with Escape
    AUTO_FOCUS = "#case_table"

    def __init__(self, cases: list[tuple[str, str]]) -> None:
        """Initialize with list of cases."""
        super().__init__()
        self.cases = cases

    def compose(self) -> ComposeResult:
        """Compose dialog."""
        from textual.widgets import DataTable
        with Container(classes="dialog"):
            with Vertical():
                yield Label("Select Case", classes="dialog-title")
                case_table = DataTable(id="case_table")
                case_table.add_columns("Case ID", "Status")
                case_table.cursor_type = "row"
                for case_id, status in self.cases:
                    case_table.add_row(case_id, status, key=case_id)
                yield case_table
                with Horizontal():
                    yield Button("Select", id="select", variant="primary")
                    yield Button("Cancel", id="cancel", variant="default")
    
    def on_mount(self) -> None:
        """Focus case table on mount."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            case_table = self.query_one("#case_table", DataTable)
            case_table.focus()
            logger.debug(f"SelectCaseDialog mounted, table has {case_table.row_count} rows")
        except Exception as e:
            logger.exception(f"Error mounting SelectCaseDialog: {e}")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
    
    @on(DataTable.RowSelected, "#case_table")
    def on_case_row_selected(self, event: DataTable.RowSelected) -> None:
        """Handle case row selection in dialog."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.debug(f"Case row selected in dialog: cursor_row={event.cursor_row}")
            # Store the selected row for when Select button is pressed
            # The cursor_row is already set, so get_row_at will work
        except Exception as e:
            logger.debug(f"Error in row selection handler: {e}")
    
    def action_dismiss(self) -> None:
        """Override dismiss to add logging."""
        import logging
        logger = logging.getLogger(__name__)
        logger.debug("SelectCaseDialog being dismissed")
        super().dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            if event.button.id == "select":
                case_table = self.query_one("#case_table", DataTable)
                try:
                    # Get the row data at cursor position
                    if hasattr(case_table, 'cursor_row') and case_table.cursor_row is not None:
                        cursor_row = case_table.cursor_row
                        logger.debug(f"Getting case from cursor_row: {cursor_row}, row_count: {case_table.row_count}")
                        
                        # Validate cursor_row is within bounds
                        if cursor_row < 0 or cursor_row >= case_table.row_count:
                            logger.warning(f"cursor_row {cursor_row} out of bounds (0-{case_table.row_count-1})")
                            self.notify("Please select a case", severity="error")
                            return
                        
                        row_data = case_table.get_row_at(cursor_row)
                        if row_data:
                            # First column is the case ID
                            case_id = str(row_data[0])
                            logger.debug(f"Selected case ID: {case_id}")
                            self.dismiss(case_id)
                        else:
                            logger.warning("No row data at cursor position")
                            self.notify("Please select a case", severity="error")
                    else:
                        logger.warning("No cursor_row available")
                        self.notify("Please select a case", severity="error")
                except Exception as e:
                    logger.exception(f"Error getting selected case: {e}")
                    import traceback
                    logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
                    self.notify(f"Error selecting case: {e}", severity="error")
                    # Don't dismiss on error - let user try again or cancel
            else:
                # Cancel button or other
                logger.debug("Dialog cancelled")
                self.dismiss(None)
        except Exception as e:
            logger.exception(f"Fatal error in dialog button handler: {e}")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            # Dismiss with None to prevent app crash
            try:
                self.dismiss(None)
            except Exception:
                pass


class BuildSandboxDialog(ModalScreen[bool]):
    """Dialog for confirming sandbox image build."""
    
    AUTO_FOCUS = "#build"

    def __init__(self, image_name: str) -> None:
        """Initialize dialog with image name."""
        super().__init__()
        self.image_name = image_name

    def compose(self) -> ComposeResult:
        """Compose dialog."""
        with Container(classes="dialog"):
            with Vertical():
                yield Label("Sandbox Image Not Found", classes="dialog-title")
                yield Label(f"The Docker image '{self.image_name}' is not available.")
                yield Label("")
                yield Label("Would you like to build it now?")
                yield Label("")
                yield Label(f"This will run: docker build -f Dockerfile.sandbox -t {self.image_name} .")
                yield Label("")
                yield Label("This may take a few minutes.", classes="dim")
                with Horizontal():
                    yield Button("Build", id="build", variant="primary")
                    yield Button("Cancel", id="cancel", variant="default")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press."""
        if event.button.id == "build":
            self.dismiss(True)
        else:
            self.dismiss(False)
