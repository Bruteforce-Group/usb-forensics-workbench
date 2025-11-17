"""Safe disk imaging and hashing for DFIR."""

from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from usb_fw.config import get_settings
from usb_fw.core.models import Image, Operation
from usb_fw.core.usb_backend import UsbDevice
from usb_fw.core.logging_utils import get_evidence_logger
from usb_fw.infra.db import (
    create_image,
    create_operation,
    get_case,
    update_operation,
)


class ImagingError(Exception):
    """Imaging operation error."""

    pass


class ImagingProgress:
    """Imaging progress information."""

    def __init__(self) -> None:
        """Initialize progress tracker."""
        self.bytes_read: int = 0
        self.total_bytes: int = 0
        self.percentage: float = 0.0
        self.status: str = "running"
        self.error: str | None = None


def image_device(
    device: UsbDevice,
    case_id: str,
    label: str | None = None,
    hash_algorithms: list[str] | None = None,
    progress_callback: Callable[[ImagingProgress], None] | None = None,
) -> Image:
    """Image a USB device safely."""
    if hash_algorithms is None:
        hash_algorithms = ["sha256"]

    # Verify case exists
    case = get_case(case_id)
    if not case:
        raise ImagingError(f"Case {case_id} not found")

    # Ensure case directories exist
    settings = get_settings()
    case_dir = settings.resolved_cases_dir() / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    images_dir = case_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    # Generate image filename
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    image_filename = f"{case_id}_{device.id}_{timestamp}.dd"
    image_path = images_dir / image_filename

    # Use raw device path for reading
    raw_device_path = device.system_path.replace("/dev/disk", "/dev/rdisk")

    # Create operation record with unique ID
    import uuid
    operation_id = f"img_{case_id}_{device.id}_{timestamp}_{uuid.uuid4().hex[:8]}"
    operation = Operation(
        id=operation_id,
        case_id=case_id,
        device_usb_id=device.id,
        type="imaging",
        started_at=datetime.utcnow(),
        status="running",
    )
    create_operation(operation)

    # Log evidence
    evidence_logger = get_evidence_logger(case_id)
    evidence_logger.log(
        action="imaging_started",
        actor="system",
        device_id=device.id,
        operation_id=operation_id,
        parameters={"image_path": str(image_path), "device_path": raw_device_path},
    )

    # Run dd in background
    progress = ImagingProgress()
    progress.total_bytes = device.size_bytes

    def run_imaging() -> None:
        """Run imaging in background thread."""
        try:
            import logging
            import os
            import platform
            logger = logging.getLogger(__name__)
            
            # On macOS, raw device access requires root privileges
            # Check if we're on macOS and if we have permissions
            use_sudo = False
            if platform.system() == "Darwin":  # macOS
                # Check if we're already root
                if os.geteuid() != 0:
                    # Not root - we'll need sudo
                    # First, try without sudo to see if permissions are granted
                    # (user might have Full Disk Access granted)
                    use_sudo = False  # Try without first
                    logger.info("macOS detected - checking device access permissions")
                else:
                    logger.info("Running as root - no sudo needed")
            
            # Build dd command
            cmd = [
                "dd",
                f"if={raw_device_path}",
                f"of={image_path}",
                "bs=4m",
                "conv=noerror,sync",
                "status=progress",
            ]
            
            logger.info(f"Running dd command: {' '.join(cmd)}")
            logger.debug(f"Device path: {raw_device_path}, Image path: {image_path}")

            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

            # Collect stderr lines for error reporting
            stderr_lines = []
            
            # Parse progress from stderr
            for line in process.stderr:
                stderr_lines.append(line)
                if "bytes" in line.lower():
                    # Try to extract bytes read
                    import re

                    match = re.search(r"(\d+)\s+bytes", line)
                    if match:
                        progress.bytes_read = int(match.group(1))
                        if progress.total_bytes > 0:
                            progress.percentage = (progress.bytes_read / progress.total_bytes) * 100
                        if progress_callback:
                            progress_callback(progress)

            process.wait()

            if process.returncode != 0:
                # Capture full error message
                stderr_output = "".join(stderr_lines)
                error_msg = f"dd failed with exit code {process.returncode}"
                if stderr_output:
                    error_msg += f"\nError output: {stderr_output}"
                
                # Check if it's a permission denied error on macOS
                if "permission denied" in stderr_output.lower() and platform.system() == "Darwin":
                    logger.error("Permission denied - raw device access requires administrator privileges on macOS")
                    error_msg = (
                        f"Permission denied accessing {raw_device_path}.\n\n"
                        f"On macOS, raw device access requires administrator privileges.\n\n"
                        f"Options:\n"
                        f"1. Run the app with sudo: sudo python -m usb_fw.app\n"
                        f"   (You'll need to quit and restart the app)\n"
                        f"2. Grant Full Disk Access in System Preferences:\n"
                        f"   System Preferences > Security & Privacy > Privacy > Full Disk Access\n"
                        f"   Add Terminal.app (or your Python interpreter) and restart the app\n"
                        f"3. Use sudo manually in terminal:\n"
                        f"   sudo dd if={raw_device_path} of={image_path} bs=4m conv=noerror,sync\n\n"
                        f"Original error: {stderr_output.strip()}"
                    )
                    raise ImagingError(error_msg)
                else:
                    # Other error (not permission denied)
                    logger.error(f"dd command failed: {error_msg}")
                    logger.debug(f"Full command: {' '.join(cmd)}")
                    
                    progress.status = "error"
                    progress.error = error_msg
                    if progress_callback:
                        progress_callback(progress)
                    raise ImagingError(error_msg)

            # Get actual image size
            image_size = image_path.stat().st_size

            # Compute hashes with progress updates
            hash_sha256 = None
            hash_md5 = None

            if "sha256" in hash_algorithms:
                if progress_callback:
                    progress.status = "hashing"
                    progress_callback(progress)
                hash_sha256 = compute_hash(image_path, "sha256")
                if progress_callback:
                    progress.status = "running"
                    progress_callback(progress)
            if "md5" in hash_algorithms:
                if progress_callback:
                    progress.status = "hashing"
                    progress_callback(progress)
                hash_md5 = compute_hash(image_path, "md5")
                if progress_callback:
                    progress.status = "running"
                    progress_callback(progress)

            # Create image record
            # Use operation_id as image_id to ensure consistency with placeholder and operation tracking
            image = Image(
                id=operation_id,  # Use operation_id (includes UUID) to match placeholder
                case_id=case_id,
                device_usb_id=device.id,
                image_path=str(image_path.relative_to(case_dir)),
                created_at=datetime.utcnow(),
                size_bytes=image_size,
                hash_sha256=hash_sha256,
                hash_md5=hash_md5,
                label=label,
            )
            create_image(image)

            # Update operation
            update_operation(
                operation_id,
                status="success",
                completed_at=datetime.utcnow(),
                details_json=f'{{"image_id": "{image.id}", "size_bytes": {image_size}}}',
            )

            # Log evidence
            evidence_logger.log(
                action="imaging_completed",
                actor="system",
                device_id=device.id,
                image_id=image.id,
                operation_id=operation_id,
                parameters={
                    "image_id": image.id,
                    "size_bytes": image_size,
                    "hash_sha256": hash_sha256,
                    "hash_md5": hash_md5,
                },
            )

            if hash_sha256:
                evidence_logger.log(
                    action="hash_computed",
                    actor="system",
                    image_id=image.id,
                    operation_id=operation_id,
                    parameters={"algorithm": "sha256", "hash": hash_sha256},
                )

            progress.status = "completed"
            progress.percentage = 100.0
            if progress_callback:
                progress_callback(progress)

        except Exception as e:
            progress.status = "error"
            progress.error = str(e)
            update_operation(
                operation_id,
                status="error",
                completed_at=datetime.utcnow(),
                details_json=json.dumps({"error": str(e)}),
            )
            evidence_logger.log(
                action="imaging_failed",
                actor="system",
                device_id=device.id,
                operation_id=operation_id,
                parameters={"error": str(e)},
            )
            if progress_callback:
                progress_callback(progress)

    thread = threading.Thread(target=run_imaging, daemon=True)
    thread.start()

    # Wait a bit to check for immediate errors
    thread.join(timeout=1)
    if progress.status == "error":
        raise ImagingError(progress.error or "Imaging failed")

    # Return placeholder image (will be updated by background thread)
    return Image(
        id=operation_id,
        case_id=case_id,
        device_usb_id=device.id,
        image_path=str(image_path.relative_to(case_dir)),
        created_at=datetime.utcnow(),
        size_bytes=0,
        hash_sha256=None,
        hash_md5=None,
        label=label,
    )


def compute_hash(image_path: Path, algorithm: str) -> str:
    """Compute hash of image file."""
    hash_obj = hashlib.new(algorithm)
    with open(image_path, "rb") as f:
        while chunk := f.read(1024 * 1024):  # 1MB chunks
            hash_obj.update(chunk)
    return hash_obj.hexdigest()


def verify_image_hashes(case_id: str) -> list[dict[str, Any]]:
    """Verify hashes of all images in a case."""
    from usb_fw.config import get_settings
    from usb_fw.infra.db import list_images_for_case

    images = list_images_for_case(case_id)
    results = []
    evidence_logger = get_evidence_logger(case_id)

    for image in images:
        case_dir = get_settings().resolved_cases_dir() / case_id
        image_path = case_dir / image.image_path

        if not image_path.exists():
            results.append({"image_id": image.id, "status": "error", "error": "File not found"})
            continue

        # Recompute hashes
        hash_sha256 = compute_hash(image_path, "sha256")
        hash_md5 = compute_hash(image_path, "md5")

        # Compare
        sha256_match = image.hash_sha256 == hash_sha256 if image.hash_sha256 else None
        md5_match = image.hash_md5 == hash_md5 if image.hash_md5 else None

        result = {
            "image_id": image.id,
            "sha256_match": sha256_match,
            "md5_match": md5_match,
            "recomputed_sha256": hash_sha256,
            "recomputed_md5": hash_md5,
        }

        if sha256_match is False or md5_match is False:
            result["status"] = "mismatch"
            evidence_logger.log(
                action="hash_verification_failed",
                actor="system",
                image_id=image.id,
                parameters=result,
            )
        else:
            result["status"] = "verified"
            evidence_logger.log(
                action="hash_verified",
                actor="system",
                image_id=image.id,
                parameters=result,
            )

        results.append(result)

    return results

