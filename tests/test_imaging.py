"""Tests for imaging functionality."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from usb_fw.core.imaging import ImagingError, compute_hash
from usb_fw.core.usb_backend import UsbDevice


def test_compute_hash(tmp_path: Path) -> None:
    """Test hash computation."""
    test_file = tmp_path / "test.bin"
    test_file.write_bytes(b"test data" * 1000)

    sha256_hash = compute_hash(test_file, "sha256")
    assert len(sha256_hash) == 64  # SHA-256 hex length
    assert isinstance(sha256_hash, str)

    md5_hash = compute_hash(test_file, "md5")
    assert len(md5_hash) == 32  # MD5 hex length


@patch("usb_fw.core.imaging.get_case")
def test_image_device_missing_case(mock_get_case: MagicMock) -> None:
    """Test imaging fails when case doesn't exist."""
    mock_get_case.return_value = None

    device = UsbDevice(
        id="dev1",
        system_path="/dev/disk2",
        size_bytes=1000,
        description="Test Device",
        is_usb=True,
    )

    with pytest.raises(ImagingError):
        from usb_fw.core.imaging import image_device

        image_device(device, "nonexistent_case")


def test_imaging_error() -> None:
    """Test ImagingError exception."""
    error = ImagingError("Test error")
    assert str(error) == "Test error"

