# USB Forensics Workbench - Review Guide

## Quick Start

### Launch the Application
```bash
# Activate virtual environment
source venv/bin/activate

# Run the application
python -m usb_fw.app

# Or use Makefile
make run
```

### Exit the Application
- Press `q` or `Ctrl+C` to quit
- Type `quit` or `exit` in the command console

## Key Features to Review

### 1. User Interface
- **Device Panel** (top-left): Shows detected USB devices
- **Sessions Panel** (top-right): Shows sandbox sessions
- **Log Panel** (bottom-left): Shows evidence log entries
- **Console** (bottom): Command input area

### 2. Basic Commands

#### Case Management
```
new case <case-id>          # Create a new case
use case <case-id>          # Set current case
list cases                  # List all cases
case show <case-id>         # Show case details
```

#### Device Management
```
list devices                # List USB devices
select dev <device-id>      # Select a device
```

#### Evidence Logging
```
log note <text>            # Add a note to evidence log
log show [tail=N]          # Show evidence log entries
```

#### Macros
```
macro list                 # List available macros
macro show <macro-name>    # Show macro details
macro run <macro> <params> # Execute a macro
```

#### Imaging
```
image dev <id> to case <case-id> [label=<name>] [hash=sha256,md5]
image verify all case <case-id>
```

#### Sandbox
```
sandbox list               # List sandbox sessions
sandbox create <target> <id> case <case-id>
sandbox exec <session-id> <command>
```

### 3. Available Macros

1. **quick_image**: Image a USB device and hash it
   ```
   macro run quick_image dev=<device-id> case=<case-id> [label=<name>]
   ```

2. **quick_triage**: Image device then create sandbox
   ```
   macro run quick_triage dev=<device-id> case=<case-id>
   ```

3. **hash_verify_all**: Verify all image hashes in a case
   ```
   macro run hash_verify_all case=<case-id>
   ```

4. **sandbox_triage_image**: Create sandbox for an image
   ```
   macro run sandbox_triage_image image=<image-id> case=<case-id>
   ```

5. **case_export_bundle**: Export case as portable bundle
   ```
   macro run case_export_bundle case=<case-id> output=<path>
   ```

### 4. Testing Checklist

#### Basic Functionality
- [ ] Application launches without errors
- [ ] UI panels display correctly
- [ ] USB devices are detected (if any connected)
- [ ] Commands can be entered in console
- [ ] Help command works (`help`)

#### Case Management
- [ ] Create a new case
- [ ] List cases
- [ ] Switch between cases
- [ ] Show case details

#### Evidence Logging
- [ ] Add notes to evidence log
- [ ] View evidence log entries
- [ ] Verify timestamps are correct

#### Macros
- [ ] List available macros
- [ ] Show macro details
- [ ] Test macro parameter validation

#### Error Handling
- [ ] Invalid commands show helpful errors
- [ ] Missing parameters are caught
- [ ] Non-existent resources handled gracefully

### 5. Keyboard Shortcuts

- `Tab`: Navigate between panels
- `Enter`: Execute command
- `q` or `Ctrl+C`: Quit application
- Arrow keys: Navigate lists/tables

### 6. Configuration

Configuration is managed via:
- `usb_fw/config.py` - Default settings
- `.env` file - Environment-specific overrides
- Environment variables - Runtime overrides

### 7. Data Locations

- **Base Directory**: `~/.usb_forensics/` (default)
- **Cases**: `~/.usb_forensics/cases/<case-id>/`
- **Database**: `~/.usb_forensics/usb_forensics.db`
- **Evidence Logs**: `~/.usb_forensics/cases/<case-id>/logs/evidence.jsonl`

### 8. Troubleshooting

**Application won't start:**
- Check virtual environment is activated
- Verify all dependencies installed: `pip install -e .`
- Check Python version: `python --version` (requires 3.11+)

**USB devices not detected:**
- Ensure devices are connected
- Check macOS permissions for disk access
- Verify `diskutil` command works: `diskutil list`

**Commands not working:**
- Check case is selected: `use case <case-id>`
- Verify command syntax: `help`
- Check evidence log for errors: `log show`

### 9. Sample Workflow

```bash
# 1. Launch application
python -m usb_fw.app

# 2. Create a case
new case REVIEW-001

# 3. Set as current case
use case REVIEW-001

# 4. List USB devices
list devices

# 5. Select a device (if available)
select dev <device-id>

# 6. Add initial notes
log note Review session started
log note Testing application features

# 7. View evidence log
log show

# 8. Review macros
macro list
macro show quick_image

# 9. Exit
q
```

## Notes for Review

- The application uses a full-screen TUI (Textual)
- All commands are case-insensitive
- Evidence logs are written in JSONL format
- Case data persists between sessions
- Macros can be customized via database

