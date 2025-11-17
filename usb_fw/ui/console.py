"""Command console panel."""

from __future__ import annotations

from textual.widgets import Input


class Console(Input):
    """Command console input."""

    def __init__(self, **kwargs) -> None:
        """Initialize console."""
        if "id" not in kwargs:
            kwargs["id"] = "console"
        if "placeholder" not in kwargs:
            kwargs["placeholder"] = "Enter command (type 'help' for commands, 'q' to quit)"
        super().__init__(**kwargs)

