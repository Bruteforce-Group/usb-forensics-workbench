"""Case selection panel."""

from __future__ import annotations

from textual import on
from textual.widgets import DataTable

from usb_fw.core.models import Case


class CasePanel(DataTable):
    """Panel showing cases for selection."""

    def __init__(self, **kwargs) -> None:
        """Initialize case panel."""
        super().__init__(**kwargs)
        self.add_columns("Case ID", "Status", "Created")
        self.cursor_type = "row"
        self._cases: dict[str, Case] = {}

    def update_cases(self, cases: list[Case], current_case_id: str | None = None) -> None:
        """Update case list."""
        self.clear()
        self._cases = {}
        for case in cases:
            self._cases[case.id] = case
            marker = " *" if case.id == current_case_id else ""
            created_str = case.created_at.strftime("%Y-%m-%d") if hasattr(case.created_at, 'strftime') else str(case.created_at)[:10]
            self.add_row(
                case.id + marker,
                case.status,
                created_str,
                key=case.id,
            )

    def get_selected_case(self, row_key: str | None = None) -> Case | None:
        """Get currently selected case."""
        if row_key is None:
            # Try to get from cursor_row if available
            try:
                if hasattr(self, 'cursor_row') and self.cursor_row is not None:
                    # Get row data and extract case ID from first column
                    row_data = self.get_row_at(self.cursor_row)
                    if row_data:
                        case_id_display = str(row_data[0])
                        # Remove * marker if present
                        row_key = case_id_display.replace(" *", "").strip()
                    else:
                        return None
                else:
                    return None
            except (AttributeError, IndexError, TypeError):
                return None
        return self._cases.get(row_key)

