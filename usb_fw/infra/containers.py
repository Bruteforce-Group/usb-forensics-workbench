"""Container backend for sandbox sessions."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Protocol

from usb_fw.config import get_settings
from usb_fw.core.models import ExecResult, SandboxInfo, SandboxStatus


class ContainerBackend(Protocol):
    """Protocol for container backend implementations."""

    def create_sandbox(self, case_id: str, image_path: Path | None, device_path: str | None) -> SandboxInfo:
        """Create a sandbox container."""
        ...

    def start_sandbox(self, sandbox_id: str) -> None:
        """Start a sandbox container."""
        ...

    def stop_sandbox(self, sandbox_id: str) -> None:
        """Stop a sandbox container."""
        ...

    def exec_in_sandbox(self, sandbox_id: str, command: list[str]) -> ExecResult:
        """Execute command in sandbox."""
        ...

    def get_status(self, sandbox_id: str) -> SandboxStatus:
        """Get sandbox status."""
        ...


class DockerBackend:
    """Docker-based container backend."""

    def __init__(self) -> None:
        """Initialize Docker backend."""
        self.settings = get_settings()
        self.docker_binary = self.settings.docker_binary
        self.sandbox_image = self.settings.docker_sandbox_image

    def _run_docker(self, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        """Run docker command."""
        cmd = [self.docker_binary] + args
        return subprocess.run(cmd, capture_output=True, text=True, check=check, timeout=60)

    def create_sandbox(self, case_id: str, image_path: Path | None, device_path: str | None) -> SandboxInfo:
        """Create a sandbox container."""
        import uuid
        import time
        import logging
        
        logger = logging.getLogger(__name__)
        
        # Check if Docker image exists
        try:
            check_cmd = ["images", "-q", self.sandbox_image]
            check_result = self._run_docker(check_cmd, check=False)
            if not check_result.stdout.strip():
                error_msg = f"Docker image '{self.sandbox_image}' not found. Please build it first:\n  docker build -f Dockerfile.sandbox -t {self.sandbox_image} ."
                logger.error(error_msg)
                raise RuntimeError(error_msg)
        except RuntimeError:
            raise
        except Exception as e:
            logger.warning(f"Could not verify Docker image exists: {e}")
        
        sandbox_id = f"sandbox_{case_id}_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        case_dir = self.settings.resolved_cases_dir() / case_id
        sandbox_dir = case_dir / "sandbox"
        sandbox_dir.mkdir(parents=True, exist_ok=True)

        # Build docker run command
        cmd = [
            "run",
            "--rm",
            "-d",
            "--name",
            sandbox_id,
            "-v",
            f"{case_dir}:/case:ro",
            "-v",
            f"{sandbox_dir}:/workspace:rw",
            self.sandbox_image,
            "sleep",
            "infinity",
        ]

        logger.info(f"Creating sandbox container: {' '.join([self.docker_binary] + cmd)}")
        try:
            result = self._run_docker(cmd)
            container_id = result.stdout.strip()
            logger.info(f"Sandbox created successfully: {sandbox_id} (container: {container_id})")
        except subprocess.CalledProcessError as e:
            error_msg = f"Failed to create sandbox container: {e.stderr if e.stderr else str(e)}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        return SandboxInfo(
            sandbox_id=sandbox_id,
            container_id=container_id,
            case_id=case_id,
            status="running",
        )

    def start_sandbox(self, sandbox_id: str) -> None:
        """Start a sandbox container."""
        self._run_docker(["start", sandbox_id])

    def stop_sandbox(self, sandbox_id: str) -> None:
        """Stop a sandbox container."""
        self._run_docker(["stop", sandbox_id], check=False)

    def exec_in_sandbox(self, sandbox_id: str, command: list[str]) -> ExecResult:
        """Execute command in sandbox."""
        cmd = ["exec", sandbox_id] + command
        try:
            result = self._run_docker(cmd)
            return ExecResult(
                exit_code=0,
                stdout=result.stdout,
                stderr=result.stderr,
                success=True,
            )
        except subprocess.CalledProcessError as e:
            return ExecResult(
                exit_code=e.returncode,
                stdout=e.stdout or "",
                stderr=e.stderr or "",
                success=False,
            )

    def get_status(self, sandbox_id: str) -> SandboxStatus:
        """Get sandbox status."""
        try:
            result = self._run_docker(["ps", "-a", "--filter", f"name={sandbox_id}", "--format", "{{.Status}}"])
            status_line = result.stdout.strip()
            running = "Up" in status_line or "running" in status_line.lower()
            container_id_result = self._run_docker(["ps", "-a", "--filter", f"name={sandbox_id}", "--format", "{{.ID}}"])
            container_id = container_id_result.stdout.strip() or None
            return SandboxStatus(
                sandbox_id=sandbox_id,
                container_id=container_id,
                status="running" if running else "stopped",
                running=running,
            )
        except subprocess.CalledProcessError:
            return SandboxStatus(
                sandbox_id=sandbox_id,
                container_id=None,
                status="error",
                running=False,
            )


def check_sandbox_image_exists(image_name: str | None = None) -> bool:
    """Check if sandbox Docker image exists."""
    from usb_fw.config import get_settings
    
    settings = get_settings()
    image_name = image_name or settings.docker_sandbox_image
    
    try:
        backend = DockerBackend()
        check_cmd = ["images", "-q", image_name]
        check_result = backend._run_docker(check_cmd, check=False)
        return bool(check_result.stdout.strip())
    except Exception:
        return False


def build_sandbox_image(image_name: str | None = None) -> tuple[bool, str]:
    """Build the sandbox Docker image.
    
    Returns:
        Tuple of (success: bool, message: str)
    """
    import subprocess
    import logging
    from pathlib import Path
    from usb_fw.config import get_settings
    
    logger = logging.getLogger(__name__)
    settings = get_settings()
    image_name = image_name or settings.docker_sandbox_image
    dockerfile_path = Path(__file__).parent.parent.parent / "Dockerfile.sandbox"
    
    if not dockerfile_path.exists():
        error_msg = f"Dockerfile.sandbox not found at {dockerfile_path}"
        logger.error(error_msg)
        return False, error_msg
    
    try:
        logger.info(f"Building Docker image: {image_name}")
        cmd = [
            settings.docker_binary,
            "build",
            "-f",
            str(dockerfile_path),
            "-t",
            image_name,
            ".",
        ]
        
        # Run docker build with output streaming
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        
        # Collect output
        output_lines = []
        for line in process.stdout:
            output_lines.append(line)
            logger.debug(f"Docker build: {line.rstrip()}")
        
        process.wait()
        
        if process.returncode == 0:
            success_msg = f"Successfully built Docker image: {image_name}"
            logger.info(success_msg)
            return True, success_msg
        else:
            error_output = "".join(output_lines)
            error_msg = f"Failed to build Docker image. Exit code: {process.returncode}\n{error_output}"
            logger.error(error_msg)
            return False, error_msg
            
    except Exception as e:
        error_msg = f"Error building Docker image: {e}"
        logger.exception(error_msg)
        return False, error_msg


def get_container_backend() -> ContainerBackend:
    """Get container backend."""
    return DockerBackend()

