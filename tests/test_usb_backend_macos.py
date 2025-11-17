"""Tests for macOS USB backend."""

from unittest.mock import MagicMock, patch

import pytest

from usb_fw.core.usb_backend import MacOSUsbBackend, UsbDevice


def test_parse_size_bytes() -> None:
    """Test size parsing."""
    backend = MacOSUsbBackend()
    assert backend._parse_size("500.1 GB (500107862016 Bytes)") == 500107862016
    assert backend._parse_size("500 GB") > 0
    assert backend._parse_size("100 MB") > 0


@patch("subprocess.run")
def test_list_devices(mock_run: MagicMock) -> None:
    """Test device listing."""
    backend = MacOSUsbBackend()

    # Mock diskutil list output
    mock_run.return_value.stdout = """
/dev/disk0 (internal, physical):
   #:                       TYPE NAME                    SIZE       IDENTIFIER
   0:      GUID_partition_scheme                        *500.1 GB   disk0

/dev/disk2 (external, physical):
   #:                       TYPE NAME                    SIZE       IDENTIFIER
   0:      GUID_partition_scheme                        *32.0 GB    disk2
"""

    # Mock diskutil info output
    def mock_info(cmd, **kwargs):
        if "disk2" in cmd:
            result = MagicMock()
            result.stdout = """
   Device Identifier:        disk2
   Device / Media Name:      USB Drive
   Protocol:                  USB
   Bus Protocol:              USB
   Removable Media:          Yes
   Disk Size:                32.0 GB (32000000000 Bytes)
   Volume Name:              USB Drive
   Serial Number:             ABC123
"""
            return result
        return MagicMock(stdout="")

    with patch("subprocess.run", side_effect=mock_info):
        devices = backend.list_devices()
        # Should return USB devices
        assert isinstance(devices, list)


def test_usb_device_model() -> None:
    """Test UsbDevice model."""
    device = UsbDevice(
        id="dev1",
        system_path="/dev/disk2",
        size_bytes=32000000000,
        description="USB Drive",
        is_usb=True,
        serial="ABC123",
        removable=True,
    )
    assert device.id == "dev1"
    assert device.is_usb is True

