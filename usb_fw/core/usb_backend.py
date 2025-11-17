"""USB device detection backend (macOS implementation)."""

from __future__ import annotations

import re
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol

from usb_fw.core.models import Device


@dataclass
class UsbDevice:
    """USB device representation."""

    id: str  # short ID for UI
    system_path: str  # e.g., /dev/disk3 or /dev/rdisk3
    size_bytes: int
    description: str
    is_usb: bool
    serial: str | None = None
    removable: bool = True
    filesystems: list[str] | None = None


@dataclass
class UsbEvent:
    """USB device event."""

    type: str  # "added", "removed", "changed"
    device: UsbDevice


class UsbBackend(Protocol):
    """Protocol for USB backend implementations."""

    def list_devices(self) -> list[UsbDevice]:
        """List current USB devices."""
        ...

    def watch_devices(self, callback: Callable[[UsbEvent], None]) -> None:
        """Start watching for device changes."""
        ...

    def stop_watch(self) -> None:
        """Stop watching for device changes."""
        ...


class MacOSUsbBackend:
    """macOS USB backend using diskutil."""

    def __init__(self) -> None:
        """Initialize macOS USB backend."""
        self._watching = False
        self._watch_thread: threading.Thread | None = None
        self._callback: Callable[[UsbEvent], None] | None = None
        self._known_devices: dict[str, UsbDevice] = {}

    def list_devices(self) -> list[UsbDevice]:
        """List current USB storage devices."""
        try:
            result = subprocess.run(
                ["diskutil", "list", "-plist"],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            return self._parse_diskutil_list(result.stdout)
        except (subprocess.SubprocessError, TimeoutError) as e:
            # Log error in production
            return []

    def _parse_diskutil_list(self, output: str) -> list[UsbDevice]:
        """Parse diskutil list output."""
        devices = []
        try:
            # Use diskutil info to get detailed info for each disk
            list_result = subprocess.run(
                ["diskutil", "list"],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            lines = list_result.stdout.split("\n")
            disk_ids = []
            for line in lines:
                # Match lines like "/dev/disk2 (external, physical):"
                match = re.search(r"/dev/disk(\d+)", line)
                if match and "external" in line.lower():
                    disk_id = match.group(1)
                    disk_ids.append(f"/dev/disk{disk_id}")

            for disk_path in disk_ids:
                device = self._get_device_info(disk_path)
                if device and device.is_usb:
                    devices.append(device)
        except (subprocess.SubprocessError, TimeoutError):
            pass
        return devices

    def _get_device_info(self, disk_path: str) -> UsbDevice | None:
        """Get detailed device info using diskutil info."""
        try:
            result = subprocess.run(
                ["diskutil", "info", disk_path],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            return self._parse_diskutil_info(disk_path, result.stdout)
        except (subprocess.SubprocessError, TimeoutError):
            return None

    def _parse_diskutil_info(self, disk_path: str, output: str) -> UsbDevice | None:
        """Parse diskutil info output."""
        lines = output.split("\n")
        info: dict[str, str] = {}
        for line in lines:
            if ":" in line:
                key, value = line.split(":", 1)
                info[key.strip()] = value.strip()

        # Check if USB
        protocol = info.get("Protocol", "").lower()
        bus_protocol = info.get("Bus Protocol", "").lower()
        is_usb = "usb" in protocol or "usb" in bus_protocol

        if not is_usb:
            return None

        # Extract information
        device_id = disk_path.replace("/dev/disk", "dev").replace("/dev/rdisk", "dev")
        size_str = info.get("Disk Size", "0")
        size_bytes = self._parse_size(size_str)

        description = info.get("Device / Media Name", info.get("Volume Name", disk_path))
        serial = info.get("Serial Number", None)
        removable = info.get("Removable Media", "No").lower() == "yes"

        # Get filesystems
        filesystems: list[str] | None = None
        volume_name = info.get("Volume Name")
        if volume_name and volume_name != "Not applicable (no file system)":
            filesystems = [volume_name]

        return UsbDevice(
            id=device_id,
            system_path=disk_path,
            size_bytes=size_bytes,
            description=description or disk_path,
            is_usb=True,
            serial=serial,
            removable=removable,
            filesystems=filesystems,
        )

    def _parse_size(self, size_str: str) -> int:
        """Parse size string to bytes."""
        # Format: "500.1 GB (500107862016 Bytes)" or "500 GB"
        match = re.search(r"\((\d+)\s+Bytes\)", size_str)
        if match:
            return int(match.group(1))
        # Try parsing GB/MB/KB
        match = re.search(r"([\d.]+)\s*(GB|MB|KB)", size_str, re.IGNORECASE)
        if match:
            value = float(match.group(1))
            unit = match.group(2).upper()
            multipliers = {"KB": 1024, "MB": 1024**2, "GB": 1024**3}
            return int(value * multipliers.get(unit, 1))
        return 0

    def watch_devices(self, callback: Callable[[UsbEvent], None]) -> None:
        """Start watching for device changes."""
        if self._watching:
            return
        self._watching = True
        self._callback = callback
        self._known_devices = {dev.id: dev for dev in self.list_devices()}
        self._watch_thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._watch_thread.start()

    def _watch_loop(self) -> None:
        """Watch loop running in background thread."""
        while self._watching:
            try:
                current_devices = {dev.id: dev for dev in self.list_devices()}
                # Check for added devices
                for dev_id, device in current_devices.items():
                    if dev_id not in self._known_devices:
                        if self._callback:
                            self._callback(UsbEvent(type="added", device=device))
                # Check for removed devices
                for dev_id, device in list(self._known_devices.items()):
                    if dev_id not in current_devices:
                        if self._callback:
                            self._callback(UsbEvent(type="removed", device=device))
                self._known_devices = current_devices
            except Exception:
                pass  # Log in production
            time.sleep(3)  # Poll every 3 seconds

    def stop_watch(self) -> None:
        """Stop watching for device changes."""
        self._watching = False
        if self._watch_thread:
            self._watch_thread.join(timeout=5)
        self._watch_thread = None
        self._callback = None


def get_usb_backend() -> UsbBackend:
    """Get appropriate USB backend for current platform."""
    import platform

    system = platform.system()
    if system == "Darwin":
        return MacOSUsbBackend()
    # Stubs for other platforms
    raise NotImplementedError(f"USB backend not implemented for {system}")

