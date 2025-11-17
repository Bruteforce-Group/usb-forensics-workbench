"""Device list panel."""

from __future__ import annotations

from textual import on
from textual.widgets import DataTable

from usb_fw.core.usb_backend import UsbDevice


class DevicePanel(DataTable):
    """Panel showing USB devices."""

    def __init__(self, **kwargs) -> None:
        """Initialize device panel."""
        super().__init__(**kwargs)
        self.add_columns("DevID", "Description", "Size", "FS", "Status")
        self.cursor_type = "row"
        self._devices: dict[str, UsbDevice] = {}

    def update_devices(self, devices: list[UsbDevice]) -> None:
        """Update device list."""
        self.clear()
        self._devices = {}
        for device in devices:
            self._devices[device.id] = device
            size_gb = device.size_bytes / (1024**3)
            fs_str = ", ".join(device.filesystems) if device.filesystems else "N/A"
            status = "New"  # Default status
            self.add_row(
                device.id,
                device.description[:40],  # Truncate long descriptions
                f"{size_gb:.2f} GB",
                fs_str,
                status,
                key=device.id,
            )

    def get_selected_device(self, row_key: str | None = None) -> UsbDevice | None:
        """Get currently selected device."""
        if row_key is None:
            # Try to get from cursor_row if available
            try:
                if hasattr(self, 'cursor_row') and self.cursor_row is not None:
                    # Get row data and extract device ID from first column
                    row_data = self.get_row_at(self.cursor_row)
                    if row_data:
                        row_key = str(row_data[0])
                    else:
                        return None
                else:
                    return None
            except (AttributeError, IndexError, TypeError):
                return None
        return self._devices.get(row_key)

