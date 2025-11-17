"""Background agent that watches logs for errors and auto-fixes common issues."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import logging

logger = logging.getLogger(__name__)


class ErrorPattern:
    """Pattern for detecting and fixing errors."""

    def __init__(
        self,
        pattern: str,
        error_type: str,
        fix_function: str | None = None,
        fix_code: str | None = None,
        description: str = "",
    ) -> None:
        """Initialize error pattern."""
        self.pattern = re.compile(pattern, re.IGNORECASE | re.MULTILINE)
        self.error_type = error_type
        self.fix_function = fix_function
        self.fix_code = fix_code
        self.description = description


class ErrorAgent:
    """Agent that watches logs and auto-fixes errors."""

    def __init__(
        self, 
        log_file: Path, 
        codebase_path: Path | None = None,
        evidence_logger: Any = None,
    ) -> None:
        """Initialize error agent."""
        self.log_file = log_file
        self.codebase_path = codebase_path or Path.cwd()
        self.last_position = 0
        self.error_patterns = self._load_error_patterns()
        self.fixed_errors: list[dict[str, Any]] = []
        self.processed_error_hashes: set[str] = set()  # Track processed errors to avoid duplicates
        self.evidence_logger = evidence_logger  # For logging to UI

    def _load_error_patterns(self) -> list[ErrorPattern]:
        """Load error detection patterns."""
        patterns = [
            # TypeError: query_one() got unexpected keyword argument
            ErrorPattern(
                r"TypeError:.*query_one\(\)\s+got\s+an\s+unexpected\s+keyword\s+argument\s+['\"]([^'\"]+)['\"]",
                "unexpected_keyword_argument",
                fix_function="remove_unexpected_keyword",
                description="Remove unexpected keyword argument from query_one()",
            ),
            # AttributeError: object has no attribute
            ErrorPattern(
                r"AttributeError:\s+['\"]([^'\"]+)['\"]\s+object\s+has\s+no\s+attribute\s+['\"]([^'\"]+)['\"]",
                "missing_attribute",
                fix_function="fix_missing_attribute",
                description="Fix missing attribute error",
            ),
            # ImportError: cannot import name
            ErrorPattern(
                r"ImportError:\s+cannot\s+import\s+name\s+['\"]([^'\"]+)['\"]",
                "import_error",
                fix_function="fix_import_error",
                description="Fix import error",
            ),
            # NameError: name is not defined
            ErrorPattern(
                r"NameError:\s+name\s+['\"]([^'\"]+)['\"]\s+is\s+not\s+defined",
                "undefined_name",
                fix_function="fix_undefined_name",
                description="Fix undefined name error",
            ),
            # File path in traceback
            ErrorPattern(
                r'File\s+"([^"]+\.py)",\s+line\s+(\d+)',
                "file_location",
                description="Extract file and line number from error",
            ),
        ]
        return patterns

    def watch_logs(self, check_interval: float = 1.0) -> None:
        """Watch log file for new errors."""
        logger.info(f"Error agent started watching: {self.log_file}")
        self._log_to_ui("Error agent started - watching for errors and auto-fixing")
        
        if not self.log_file.exists():
            logger.warning(f"Log file does not exist: {self.log_file}")
            self._log_to_ui(f"Warning: Log file does not exist: {self.log_file}")
            return

        # Get initial file size
        self.last_position = self.log_file.stat().st_size

        while True:
            try:
                self._check_for_errors()
                time.sleep(check_interval)
            except KeyboardInterrupt:
                logger.info("Error agent stopped")
                break
            except Exception as e:
                logger.exception(f"Error in error agent: {e}")
                time.sleep(check_interval)

    def _check_for_errors(self) -> None:
        """Check log file for new errors."""
        if not self.log_file.exists():
            return

        try:
            with open(self.log_file, "r", encoding="utf-8") as f:
                f.seek(self.last_position)
                new_content = f.read()
                self.last_position = f.tell()

            if new_content:
                self._analyze_content(new_content)
        except Exception as e:
            logger.debug(f"Error reading log file: {e}")

    def _analyze_content(self, content: str) -> None:
        """Analyze log content for errors."""
        lines = content.split("\n")
        
        # Look for ERROR level entries
        error_block: list[str] = []
        in_error = False
        
        for line in lines:
            if "ERROR" in line or "Exception" in line or "Traceback" in line:
                in_error = True
                error_block = [line]
            elif in_error:
                error_block.append(line)
                # Check if this is the end of the traceback
                if line.strip() == "" and len(error_block) > 3:
                    # Process error block
                    self._process_error_block("\n".join(error_block))
                    error_block = []
                    in_error = False
                elif not line.startswith(" ") and not line.startswith("File") and "Traceback" not in line and line.strip():
                    # End of traceback
                    if len(error_block) > 1:
                        self._process_error_block("\n".join(error_block))
                    error_block = []
                    in_error = False

        # Process any remaining error block
        if error_block:
            self._process_error_block("\n".join(error_block))

    def _process_error_block(self, error_text: str) -> None:
        """Process an error block and attempt to fix it."""
        # Create hash of error to avoid reprocessing
        import hashlib
        error_hash = hashlib.md5(error_text.encode()).hexdigest()
        
        if error_hash in self.processed_error_hashes:
            # Already processed this error
            return
        
        self.processed_error_hashes.add(error_hash)
        logger.debug(f"Processing new error block (hash: {error_hash[:8]}...):\n{error_text[:200]}...")
        
        # Match against patterns
        pattern_matched = False
        for pattern in self.error_patterns:
            match = pattern.pattern.search(error_text)
            if match:
                pattern_matched = True
                logger.info(f"🔍 Detected error pattern: {pattern.error_type}")
                logger.info(f"   Description: {pattern.description}")
                
                # Extract file and line info
                file_match = re.search(r'File\s+"([^"]+\.py)",\s+line\s+(\d+)', error_text)
                file_path = None
                line_num = None
                
                if file_match:
                    file_path = file_match.group(1)
                    line_num = int(file_match.group(2))
                    logger.info(f"   📍 Location: {file_path}:{line_num}")
                
                # Attempt to fix
                if pattern.fix_function:
                    logger.info(f"   🔧 Attempting auto-fix...")
                    self._log_to_ui(f"🔧 Error agent: Attempting to fix {pattern.error_type} at {file_path}:{line_num}")
                    fix_result = self._apply_fix(pattern, match, error_text, file_path, line_num)
                    if fix_result:
                        logger.info(f"   ✅ Auto-fixed error: {pattern.error_type}")
                        logger.info(f"   📝 Fix details: {fix_result}")
                        fix_msg = f"✅ Error agent: Auto-fixed {pattern.error_type} in {file_path}:{line_num}"
                        if fix_result.get("keyword"):
                            fix_msg += f" (removed '{fix_result['keyword']}' parameter)"
                        self._log_to_ui(fix_msg)
                        self.fixed_errors.append({
                            "type": pattern.error_type,
                            "file": file_path,
                            "line": line_num,
                            "fix": fix_result,
                            "timestamp": time.time(),
                        })
                    else:
                        logger.warning(f"   ⚠️  Could not auto-fix: {pattern.error_type}")
                        self._log_to_ui(f"⚠️  Error agent: Could not auto-fix {pattern.error_type}")
                else:
                    logger.info(f"   ℹ️  No auto-fix available for: {pattern.error_type}")
                    self._log_to_ui(f"ℹ️  Error agent: Detected {pattern.error_type} but no auto-fix available")
                break  # Only process first matching pattern
        
        if not pattern_matched:
            # Extract error type for logging
            error_type_match = re.search(r'(\w+Error):\s*(.+)', error_text)
            if error_type_match:
                error_type = error_type_match.group(1)
                error_msg = error_type_match.group(2)[:100]
                logger.debug(f"   ⚠️  Error detected but no matching pattern: {error_type} - {error_msg}")
                self._log_to_ui(f"⚠️  Error agent: Detected {error_type} but no auto-fix pattern available")
            else:
                logger.debug(f"   ⚠️  Error detected but no matching pattern (unknown error type)")
                self._log_to_ui("⚠️  Error agent: Detected error but no matching pattern")
    
    def _log_to_ui(self, message: str) -> None:
        """Log message to evidence logger (UI) if available."""
        if self.evidence_logger:
            try:
                self.evidence_logger.log(
                    action="error_agent_note",
                    actor="error_agent",
                    parameters={"note": message},
                )
            except Exception:
                # Ignore errors - evidence logger might not be ready
                pass

    def _apply_fix(
        self,
        pattern: ErrorPattern,
        match: re.Match[str],
        error_text: str,
        file_path: str | None,
        line_num: int | None,
    ) -> dict[str, Any] | None:
        """Apply fix for detected error."""
        try:
            if pattern.error_type == "unexpected_keyword_argument":
                return self._fix_unexpected_keyword(match, file_path, line_num, error_text)
            elif pattern.error_type == "missing_attribute":
                return self._fix_missing_attribute(match, file_path, line_num, error_text)
            elif pattern.error_type == "import_error":
                return self._fix_import_error(match, file_path, line_num, error_text)
            elif pattern.error_type == "undefined_name":
                return self._fix_undefined_name(match, file_path, line_num, error_text)
        except Exception as e:
            logger.exception(f"Error applying fix: {e}")
        return None

    def _fix_unexpected_keyword(
        self,
        match: re.Match[str],
        file_path: str | None,
        line_num: int | None,
        error_text: str,
    ) -> dict[str, Any] | None:
        """Fix unexpected keyword argument error."""
        if not file_path or not line_num:
            return None

        keyword = match.group(1)
        full_path = self.codebase_path / file_path
        
        if not full_path.exists():
            logger.warning(f"File not found: {full_path}")
            return None

        try:
            with open(full_path, "r", encoding="utf-8") as f:
                lines = f.readlines()

            if line_num > len(lines):
                logger.warning(f"Line number {line_num} out of range")
                return None

            # Find the line with query_one and remove the keyword
            target_line = lines[line_num - 1]
            
            # Pattern: query_one(..., keyword=value) or query_one(..., keyword=value, ...)
            pattern = rf"(\bquery_one\s*\([^)]*),\s*{re.escape(keyword)}\s*=\s*[^,)]+"
            replacement = r"\1"
            
            new_line = re.sub(pattern, replacement, target_line)
            
            if new_line != target_line:
                lines[line_num - 1] = new_line
                
                with open(full_path, "w", encoding="utf-8") as f:
                    f.writelines(lines)
                
                logger.info(f"Fixed: Removed '{keyword}' parameter from query_one() in {file_path}:{line_num}")
                return {
                    "action": "removed_keyword",
                    "keyword": keyword,
                    "file": file_path,
                    "line": line_num,
                }
        except Exception as e:
            logger.exception(f"Error fixing unexpected keyword: {e}")
        
        return None

    def _fix_missing_attribute(
        self,
        match: re.Match[str],
        file_path: str | None,
        line_num: int | None,
        error_text: str,
    ) -> dict[str, Any] | None:
        """Fix missing attribute error."""
        # This is more complex - would need to understand context
        logger.info(f"Missing attribute fix not yet implemented: {match.groups()}")
        return None

    def _fix_import_error(
        self,
        match: re.Match[str],
        file_path: str | None,
        line_num: int | None,
        error_text: str,
    ) -> dict[str, Any] | None:
        """Fix import error."""
        # This would need to check imports and fix them
        logger.info(f"Import error fix not yet implemented: {match.groups()}")
        return None

    def _fix_undefined_name(
        self,
        match: re.Match[str],
        file_path: str | None,
        line_num: int | None,
        error_text: str,
    ) -> dict[str, Any] | None:
        """Fix undefined name error."""
        # This would need to add imports or fix variable names
        logger.info(f"Undefined name fix not yet implemented: {match.groups()}")
        return None

    def get_fixed_errors(self) -> list[dict[str, Any]]:
        """Get list of fixed errors."""
        return self.fixed_errors.copy()


def start_error_agent(log_file: Path, codebase_path: Path | None = None, check_interval: float = 1.0) -> None:
    """Start error agent in background."""
    agent = ErrorAgent(log_file, codebase_path)
    agent.watch_logs(check_interval)

