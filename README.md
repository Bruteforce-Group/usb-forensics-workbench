# USB Forensics Workbench

A cross-platform (macOS-first) USB Forensics Workbench for DFIR analysts. This tool provides a full-screen terminal-based interface for detecting, imaging, analyzing, and managing USB devices in a forensically sound manner.

## Overview

USB Forensics Workbench is designed for **read-only forensic workflows**. It ensures that evidence devices are never mounted read-write and never written to, maintaining chain-of-custody integrity throughout the analysis process.

### Key Features

- **USB Device Detection**: Automatic detection of USB storage devices with real-time monitoring
- **Safe Disk Imaging**: Create forensic images using `dd` with progress tracking and hash verification
- **Case Management**: Organize evidence by case with SQLite database tracking
- **Containerized Sandboxes**: Isolated analysis environments using Docker
- **Macro System**: Reusable workflows for common DFIR tasks
- **Agentic Commands**: Natural language command processing via LLM integration
- **Chain-of-Custody Logging**: Comprehensive evidence logging in JSONL format
- **Case Import/Export**: Portable case bundles for sharing and archival

## Installation

### Prerequisites

- Python 3.11 or higher
- Docker (for sandbox functionality)
- macOS (primary platform; Linux/Windows support planned)

### Setup

1. **Clone or download the repository**

2. **Create a Python virtual environment**:
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # On macOS/Linux
   # or
   venv\Scripts\activate  # On Windows
   ```

3. **Install the package**:
   ```bash
   pip install -e .
   ```

4. **Build the sandbox Docker image**:
   ```bash
   docker build -f Dockerfile.sandbox -t usb-fw-sandbox:latest .
   ```

5. **Configure environment**:
   ```bash
   cp .env.example .env
   # Edit .env with your preferences
   ```

## Configuration

Configuration is managed through environment variables and a `.env` file. See `.env.example` for available options.

### Key Settings

- `USB_FW_BASE_DIR`: Base directory for cases and database (default: `~/.usb_forensics`)
- `USB_FW_DOCKER_SANDBOX_IMAGE`: Docker image name for sandboxes (default: `usb-fw-sandbox:latest`)
- `USB_FW_LLM_ENABLED`: Enable LLM agentic commands (default: `false`)
- `USB_FW_LLM_PROVIDER`: LLM provider (`none`, `openai`, `http`)
- `OPENAI_API_KEY`: Required if using OpenAI provider

## Running

### Basic Usage

```bash
python -m usb_fw.app
```

Or use the installed script:
```bash
usb-fw
```

### Permissions

On macOS, you may need elevated permissions to access raw disk devices:
```bash
sudo python -m usb_fw.app
```

**Note**: The application only reads from devices; it never writes to evidence devices.

## Quick Start

1. **Start the application**:
   ```bash
   python -m usb_fw.app
   ```

2. **Create a case**:
   ```
   new case Incident2025-01
   use case Incident2025-01
   ```

3. **Insert a USB device** - The application will detect it and show a dialog with options:
   - **Ignore**: Ignore the device for this session
   - **Trust**: Whitelist the device
   - **Analyze**: Run quick triage macro
   - **Image**: Create a forensic image
   - **Sandbox**: Create a sandbox session

4. **Run a macro**:
   ```
   macro run quick_triage dev=dev1 case=Incident2025-01
   ```

5. **Inspect case directory**:
   ```bash
   ls ~/.usb_forensics/cases/Incident2025-01/
   # images/ - Forensic images
   # logs/evidence.jsonl - Chain-of-custody log
   # sandbox/ - Sandbox workspace
   ```

## Commands

### Case Management
- `new case <case-id> [display_name="..."]` - Create new case
- `use case <case-id>` - Set current case
- `list cases` - List all cases
- `case show <case-id>` - Show case details
- `case export <case-id> to <path>` - Export case bundle
- `case import <path>` - Import case bundle

### Device & Imaging
- `list devices` - List USB devices
- `select dev <id>` - Select device
- `image dev <id> to case <case-id> [label=<name>] [hash=sha256,md5]` - Image device

### Sandbox
- `sandbox create dev <id> case <case-id>` - Create sandbox for device
- `sandbox create image <image-id> case <case-id>` - Create sandbox for image
- `sandbox create last_image_for_case <case-id> case <case-id>` - Create sandbox for last image
- `sandbox list` - List sandbox sessions
- `sandbox stop <session-id>` - Stop sandbox
- `sandbox exec <session-id> <command...>` - Execute command in sandbox

### Macros
- `macro list` - List available macros
- `macro show <name>` - Show macro details
- `macro run <name> key=value ...` - Run macro

### Agent (LLM)
- `agent: <natural language command>` - Use LLM to plan actions

### Logging
- `log note <text...>` - Add note to evidence log
- `log show [case <case-id>] [tail=<N>]` - Show evidence log

## Default Macros

The application includes several default macros:

- **quick_image**: Image a device and hash it
- **quick_triage**: Image device and create sandbox
- **hash_verify_all**: Verify all image hashes in a case
- **sandbox_triage_image**: Create sandbox and run basic triage
- **case_export_bundle**: Export case as portable bundle

## LLM Usage and Privacy

LLM integration is **disabled by default** for privacy and security. When enabled:

- **Never sends raw evidence** (disk images, file contents) to remote LLMs by default
- Only sends metadata: case IDs, device descriptions, operation summaries
- Use `USB_FW_LLM_ALLOW_REMOTE_EVIDENCE=false` (default) to prevent accidental data leakage
- For local LLMs (HTTP provider), configure `USB_FW_LLM_BASE_URL` to point to your local server

**Important**: Review your LLM provider's privacy policy before enabling. Evidence data should remain local unless explicitly configured otherwise.

## Project Structure

```
usb_forensic_workbench/
├── usb_fw/
│   ├── app.py              # Main TUI application
│   ├── config.py           # Configuration management
│   ├── ui/                 # Textual UI components
│   ├── core/               # Core functionality
│   │   ├── models.py       # Data models
│   │   ├── usb_backend.py  # USB device detection
│   │   ├── imaging.py       # Disk imaging
│   │   ├── sandbox.py      # Sandbox management
│   │   ├── commands.py     # Command parser/dispatcher
│   │   ├── macros.py       # Macro system
│   │   ├── agent.py        # LLM agent planner
│   │   ├── llm.py          # LLM providers
│   │   └── logging_utils.py # Evidence logging
│   └── infra/              # Infrastructure
│       ├── db.py           # Database operations
│       └── containers.py  # Container backend
├── tests/                  # Test suite
├── Dockerfile.sandbox      # Sandbox container image
├── pyproject.toml         # Project configuration
└── README.md              # This file
```

## Development

### Running Tests

```bash
pytest
```

### Code Formatting

```bash
black usb_fw/ tests/
ruff check usb_fw/ tests/
```

### Type Checking

```bash
mypy usb_fw/
```

## Security Considerations

- **Read-only operations**: The application never writes to evidence devices
- **No auto-mounting**: USB devices are not automatically mounted read-write
- **Chain-of-custody**: All operations are logged with timestamps and metadata
- **Isolated sandboxes**: Analysis runs in isolated Docker containers
- **Secure defaults**: LLM integration disabled by default

## Limitations (Version 1)

- macOS-focused implementation (Linux/Windows backends stubbed)
- Basic USB device detection (polling-based)
- Limited sandbox tooling (basic Docker integration)
- LLM agent provides planning only (no direct execution of complex workflows)

## License

MIT License

## Contributing

Contributions welcome! Please ensure:
- Code follows existing style (Black formatting)
- Tests pass
- Type hints are included
- Documentation is updated

## Disclaimer

This tool is designed for legitimate digital forensics and incident response purposes. Users are responsible for ensuring compliance with applicable laws and regulations. The authors assume no liability for misuse of this software.

