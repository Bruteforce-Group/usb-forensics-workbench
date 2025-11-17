"""Evidence logging and application logging utilities."""

from __future__ import annotations

import json
import logging
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from usb_fw.config import get_settings


def setup_logging() -> None:
    """Configure Python logging with file handler and debug support."""
    settings = get_settings()
    
    # Determine log level - default to DEBUG in dev mode
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)
    if settings.env == "dev" and settings.log_level.upper() not in ("ERROR", "WARNING", "INFO"):
        log_level = logging.DEBUG
    
    # Create logs directory
    log_dir = settings.base_dir.expanduser() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    
    # Log file path with timestamp
    log_file = log_dir / "usb_fw.log"
    
    # Detailed format with module and line numbers
    detailed_format = "%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s"
    simple_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    
    # Use detailed format for DEBUG, simpler for others
    log_format = detailed_format if log_level == logging.DEBUG else simple_format
    
    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    # Remove existing handlers to avoid duplicates
    root_logger.handlers.clear()
    
    # Console handler with color support
    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(logging.Formatter(log_format, datefmt="%Y-%m-%d %H:%M:%S"))
    root_logger.addHandler(console_handler)
    
    # File handler for persistent logging
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)  # Always DEBUG to file
    file_handler.setFormatter(logging.Formatter(detailed_format, datefmt="%Y-%m-%d %H:%M:%S"))
    root_logger.addHandler(file_handler)
    
    # Log startup info
    logger = logging.getLogger(__name__)
    logger.info(f"Logging initialized - Level: {logging.getLevelName(log_level)}, File: {log_file}")
    logger.debug(f"Environment: {settings.env}, Base dir: {settings.base_dir}")
    
    # Set up exception hook for unhandled exceptions
    def exception_hook(exc_type, exc_value, exc_traceback):
        """Log unhandled exceptions."""
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        
        logger.critical(
            "Unhandled exception",
            exc_info=(exc_type, exc_value, exc_traceback)
        )
        
        # Also print to stderr for immediate visibility
        print("\n" + "="*80, file=sys.stderr)
        print("UNHANDLED EXCEPTION", file=sys.stderr)
        print("="*80, file=sys.stderr)
        traceback.print_exception(exc_type, exc_value, exc_traceback, file=sys.stderr)
        print("="*80, file=sys.stderr)
        print(f"Full traceback logged to: {log_file}", file=sys.stderr)
        print("="*80 + "\n", file=sys.stderr)
    
    sys.excepthook = exception_hook


class EvidenceLogger:
    """Evidence logger for chain-of-custody logging."""

    def __init__(self, case_id: str) -> None:
        """Initialize evidence logger for a case."""
        self.case_id = case_id
        settings = get_settings()
        case_dir = settings.resolved_cases_dir() / case_id
        case_dir.mkdir(parents=True, exist_ok=True)
        logs_dir = case_dir / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        self.evidence_log_path = logs_dir / "evidence.jsonl"

    def log(
        self,
        action: str,
        actor: str = "system",
        device_id: str | None = None,
        image_id: str | None = None,
        operation_id: str | None = None,
        correlation_id: str | None = None,
        parameters: dict[str, Any] | None = None,
    ) -> None:
        """Log an evidence entry."""
        now_utc = datetime.now(timezone.utc)
        now_local = datetime.now()

        entry = {
            "timestamp_utc": now_utc.isoformat(),
            "timestamp_local": now_local.isoformat(),
            "actor": actor,
            "case_id": self.case_id,
            "device_id": device_id,
            "image_id": image_id,
            "operation_id": operation_id,
            "correlation_id": correlation_id,
            "action": action,
            "parameters": parameters or {},
        }

        with open(self.evidence_log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def get_recent_entries(self, limit: int = 100) -> list[dict[str, Any]]:
        """Get recent evidence entries."""
        if not self.evidence_log_path.exists():
            return []
        entries = []
        try:
            with open(self.evidence_log_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
                for line in lines[-limit:]:
                    if line.strip():
                        entries.append(json.loads(line))
        except Exception:
            pass
        return entries


def get_evidence_logger(case_id: str) -> EvidenceLogger:
    """Get evidence logger for a case."""
    return EvidenceLogger(case_id)

